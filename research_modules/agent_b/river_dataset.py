"""Agent B: terminal heads-up river decisions from local full-information replays.

A decision row is created whenever exactly two players remain on the river and the actor faces a bet.
Calling closes the action, so the value of calling versus folding is exact from the dealt cards:
    gain_call = share * final_pot - call_amount
where share is 1 / 0.5 (split) / 0, final_pot is the pot after the call with any uncalled excess refunded.

In-round evidence about the bettor is built ONLY from earlier hands in the same round and ONLY from
information a bot sees: public actions plus hole cards revealed at showdown (hand reached the end with
2+ players). Name features never enter the model. Seat labels are kept only to group evidence.

Usage: python river_dataset.py <records_root> <out.jsonl>
"""
import glob, json, os, sys, collections as C

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'frozen'))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
from bot_009492e import CARDS, card_bits, hand_rank, made_tier  # frozen v6 tier definition
from engine.cards import evaluate, to_int

STREETS = {'flop': 1, 'turn': 2, 'river': 3}
RANK = {r: i for i, r in enumerate('23456789TJQKA')}


def board_feats(board):
    ranks = [RANK[c[0]] for c in board]
    suits = [c[1] for c in board]
    distinct = set(ranks) | ({-1} if 12 in ranks else set())
    run = max(sum(1 for r in distinct if lo <= r < lo + 5) for lo in range(-1, 9))
    return dict(paired=int(len(set(ranks)) < len(ranks)), flush3=int(max(suits.count(s) for s in set(suits)) >= 3),
                straight3=int(run >= 3), high=max(ranks))


def tier_of(hole, board):
    bm = card_bits([CARDS[c] for c in board])
    r = hand_rank(bm | card_bits([CARDS[c] for c in hole]))
    return made_tier(r, hand_rank(bm), [CARDS[c] % 13 for c in board]), r >> 20


class SeatEvidence:
    """Public in-round evidence about one seat, accumulated after each hand ends."""

    def __init__(self):
        self.c = C.Counter()

    def snapshot(self):
        return dict(self.c)


def parse_hand(h, seat_ev, hero, meta, rows):
    n = len(h['stacks'])
    contrib = [0] * n
    bets = [0] * n
    folded = set()
    street = 0
    board = []
    large = [[0] * 4 for _ in range(n)]  # large bet/raise by seat per street (>= 0.5 pot)
    aggr = [[0] * 4 for _ in range(n)]
    pre_aggr = None
    river_bet_by = None
    hand_rows = []
    for ev in h['events']:
        k = ev[0]
        if k == 'post':
            bets[ev[1]] += ev[2]; contrib[ev[1]] += ev[2]
        elif k == 'board':
            street = STREETS[ev[1]]; board = ev[2]; bets = [0] * n
        elif k == 'refund':
            bets[ev[1]] -= ev[2]; contrib[ev[1]] -= ev[2]
        elif k == 'act':
            s, a, amt = ev[1], ev[2], ev[3]
            pot = sum(contrib)
            live = [i for i in range(n) if i not in folded]
            to_call = max(bets) - bets[s]
            if street == 3 and len(live) == 2 and to_call > 0:
                bettor = next(i for i in live if i != s)
                rem = 2000 - contrib[s]
                call_amt = min(to_call, rem)
                excess = to_call - call_amt
                final_pot = pot - excess + call_amt
                tier, cat = tier_of(h['hole'][str(s)], board)
                sc_s = evaluate([to_int(c) for c in h['hole'][str(s)] + board])
                sc_b = evaluate([to_int(c) for c in h['hole'][str(bettor)] + board])
                share = 1.0 if sc_s > sc_b else 0.5 if sc_s == sc_b else 0.0
                btier, bcat = tier_of(h['hole'][str(bettor)], board)
                pot_before_bet = pot - (bets[bettor] - bets[s])  # pot the bettor faced, approx (excl. its own increment)
                row = dict(field=meta['field'], seats=n, round=meta['round'], rseed=meta['seed'], hand=h['n'],
                           actor=s, actor_is_hero=int(s == hero), bettor_is_hero=int(bettor == hero),
                           action=a, call_amt=call_amt, contrib_before=contrib[s], end_stack=h['end'][s], final_pot=final_pot, price=call_amt / final_pot,
                           bet_frac=(bets[bettor] - bets[s]) / max(1, pot_before_bet),
                           is_raise=int(bets[s] > 0), commit=call_amt / max(1, rem), allin=int(call_amt >= rem),
                           opp_allin=int(2000 - contrib[bettor] <= 0),
                           b_large_flop=large[bettor][1], b_large_turn=large[bettor][2],
                           b_aggr_flop=aggr[bettor][1], b_aggr_turn=aggr[bettor][2],
                           b_pre_aggr=int(pre_aggr == bettor), tier=tier, cat=cat,
                           share=share, gain_call=share * final_pot - call_amt,
                           bettor_tier=btier, bettor_cat=bcat,
                           ev_bettor=seat_ev[bettor].snapshot(), **board_feats(board))
                hand_rows.append((row, bettor))
            if a == 'fold':
                folded.add(s)
            elif a == 'call':
                bets[s] += amt; contrib[s] += amt
            elif a == 'raise':
                inc = amt - bets[s]
                pot_faced = sum(contrib) + (max(bets) - bets[s])
                if street >= 1 and amt - max(bets) >= 0.5 * max(1, pot_faced - (max(bets) - bets[s])):
                    large[s][street] = 1
                aggr[s][street] = 1
                if street == 0:
                    pre_aggr = s
                if street == 3:
                    river_bet_by = s
                contrib[s] += inc; bets[s] = amt
    # end of hand: update public evidence for every seat (earlier-hands-only for later rows)
    live = [i for i in range(n) if i not in folded]
    showdown = len(live) >= 2
    for i in range(n):
        e = seat_ev[i].c
        e['hands'] += 1
        for st in (1, 2, 3):
            e[f'aggr{st}'] += aggr[i][st]
            e[f'large{st}'] += large[i][st]
    if river_bet_by is not None:
        e = seat_ev[river_bet_by].c
        e['river_bets'] += 1
        if showdown and river_bet_by in live:
            t, cat = tier_of(h['hole'][str(river_bet_by)], h['board'])
            e['river_bet_shown'] += 1
            e['river_bet_shown_weak'] += int(t < 0.59)   # below top pair
            e['river_bet_shown_air'] += int(cat == 0 or t <= 0.11)
        elif not showdown:
            e['river_bet_uncalled'] += 1
    rows.extend(r for r, _ in hand_rows)


def main(root, out):
    rows = []
    files = sorted(glob.glob(os.path.join(root, '*', 'candidate', '*.json')))
    for f in files:
        d = json.load(open(f))
        field = os.path.basename(os.path.dirname(os.path.dirname(f)))
        meta = dict(field=field, round=d['round'] if isinstance(d['round'], int) else os.path.basename(f), seed=d['seed'])
        hero = d['seat']
        n = len(d['players'])
        seat_ev = [SeatEvidence() for _ in range(n)]
        for h in d['hands']:
            parse_hand(h, seat_ev, hero, meta, rows)
    with open(out, 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r) + '\n')
    print(f'{len(files)} rounds, {len(rows)} terminal HU river decisions -> {out}')
    hero = [r for r in rows if r['actor_is_hero']]
    print(f'hero decisions {len(hero)}: ' + str(C.Counter(r['action'] for r in hero)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
