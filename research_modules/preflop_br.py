"""Offline preflop best responses to the measured ladder field, compared with bot.py's choices.

Villain ranges come from the field's measured frequencies (range width) and, for 3-bets, from the
hands it actually showed down (shape). Equity is Monte Carlo with bot.hand_rank; postflop play is a
realization factor R (share of raw equity converted to chips), reported at two values so only
robust changes are recommended.

    python3 research_modules/preflop_br.py
"""
import glob
import json
import os
import random
import sys
from itertools import combinations

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import bot  # noqa: E402
from bot import CARDS, CARD_BITS, Profile, _PF_GRADES, _pf_class, choose_preflop, hand_rank  # noqa: E402

RANKS, SUITS = '23456789TJQKA', 'cdhs'
DECK = [r + s for r in RANKS for s in SUITS]
CLASS_COMBOS = {}
for a, b in combinations(DECK, 2):
    CLASS_COMBOS.setdefault(_pf_class(a, b), []).append((a, b))
CLASSES = sorted(CLASS_COMBOS, key=lambda c: -_PF_GRADES[c])


def top_range(share):
    """Classes in bot-grade order until `share` of all 1,326 combos is covered."""
    out, total = [], 0
    for c in CLASSES:
        if total >= share * 1326:
            break
        out.append((c, len(CLASS_COMBOS[c])))
        total += len(CLASS_COMBOS[c])
    return out


def shown_range(spot, action):
    """Empirical class weights from field showdowns after a preflop action (stronger than reality)."""
    sys.path.insert(0, os.path.dirname(__file__))
    from preflop_field import preflop_decisions
    counts = {}
    for path in glob.glob(os.path.join(os.path.dirname(__file__), '..', 'hands', '*.json')):
        data = json.load(open(path))
        for hand in data['hands']:
            for s, sp, a, _, _ in preflop_decisions(hand):
                if s != data['seat'] and sp == spot and a == action and str(s) in hand['showdown']:
                    c = _pf_class(*hand['hole'][str(s)])
                    counts[c] = counts.get(c, 0) + 1
    # per-class weight = observed count / combos of that class, times combos (i.e. the count itself)
    return list(counts.items())


def equity(cls, villain, rng, trials=1200):
    pool = [(c, w) for c, w in villain]
    total_w = sum(w for _, w in pool)
    won = 0.0
    for _ in range(trials):
        h1, h2 = rng.choice(CLASS_COMBOS[cls])
        used = {h1, h2}
        while True:
            x = rng.random() * total_w
            for c, w in pool:
                x -= w
                if x <= 0:
                    break
            v = [combo for combo in CLASS_COMBOS[c] if combo[0] not in used and combo[1] not in used]
            if v:
                v1, v2 = rng.choice(v)
                break
        rest = [d for d in DECK if d not in used and d != v1 and d != v2]
        board = rng.sample(rest, 5)
        bm = 0
        for d in board:
            bm |= CARD_BITS[CARDS[d]]
        mine = hand_rank(bm | CARD_BITS[CARDS[h1]] | CARD_BITS[CARDS[h2]])
        theirs = hand_rank(bm | CARD_BITS[CARDS[v1]] | CARD_BITS[CARDS[v2]])
        won += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    return won / trials


def bot_action(cls, seat, button, bets, folded, raises, n=8):
    a, b = CLASS_COMBOS[cls][0]
    to_call = max(bets) - bets[seat]
    state = {'hole_cards': [a, b], 'seat': seat, 'button': button, 'stacks': [2000 - x for x in bets],
             'bets': list(bets), 'folded': list(folded), 'big_blind': 20, 'to_call': to_call,
             'pot': sum(bets), 'legal_actions': ['fold', 'call', 'raise'],
             'min_raise_to': max(bets) * 2 - sorted(bets)[-2], 'max_raise_to': 2000, 'street': 'preflop',
             'history': [{'seat': s, 'street': 'preflop', 'action': 'raise', 'amount': amt} for s, amt in raises]}
    act = choose_preflop(state, [Profile() for _ in range(n)], random.Random(7))['action']
    return {'fold': 'fold', 'check': 'fold', 'call': 'call', 'raise': 'raise'}[act]


def main():
    rng = random.Random(2026)
    bb = 20
    # Measured field numbers (preflop_field.py): open 2.8 bb, 3-bet 9.0 bb, fold to 3-bet by opener
    # position EP .47 HJ .56 CO .64 BTN .72, 4-bet share .24/.18/.14/.08, open share EP .16 HJ .25 CO .34 BTN .51.
    three_bet = shown_range('vs_open', 'raise')   # field 3-bet range shape, from showdowns
    spots = [
        # name, our seat, opener seat, opener share, fold-to-3bet, 4bet share, we are in position?
        ('BTN vs CO open', 0, 7, 0.34, 0.64, 0.14, True),
        ('BTN vs HJ open', 0, 6, 0.25, 0.56, 0.18, True),
        ('BB vs BTN open', 2, 0, 0.51, 0.72, 0.08, False),
        ('BB vs CO open', 2, 7, 0.34, 0.64, 0.14, False),
        ('SB vs BTN open', 1, 0, 0.51, 0.72, 0.08, False),
    ]
    summary = []
    for name, me, opener, share, f3, g4, ip in spots:
        o = 2.8 * bb
        blind = {1: 10, 2: 20}.get(me, 0)
        dead = 30 - blind if me in (1, 2) else 30
        dead = dead - (10 if me == 2 else 0) * 0  # blinds other than ours stay as dead money
        opener_range = top_range(share)
        cont = top_range(share * (1 - f3))
        bets = [0] * 8
        bets[1], bets[2], bets[opener] = 10, 20, o
        if me in (1, 2):
            bets[me] = blind
        folded = [s not in (me, opener, 1, 2) for s in range(8)]
        print(f'\n[{name}] opener range top {share:.0%}, fold to 3-bet {f3:.2f}')
        rows = []
        for cls in CLASSES:
            eq_open = equity(cls, opener_range, rng, 700)
            eq_cont = equity(cls, cont, rng, 500)
            t = (3.0 if ip else 3.6) * o
            res = {}
            for R in (0.80, 0.95) if ip else (0.70, 0.85):
                call = R * eq_open * (2 * o + dead) - (o - blind)
                rr = f3 * (o + dead) + (1 - f3 - g4) * (R * eq_cont * (2 * t + dead) - (t - blind)) - g4 * (t - blind)
                best = max(('fold', 0.0), ('call', call), ('raise', rr), key=lambda kv: kv[1])
                res[R] = (best[0], call / bb, rr / bb)
            act = bot_action(cls, me, 0, bets, folded, [(opener, o)])
            rows.append((cls, act, res, len(CLASS_COMBOS[cls])))
        lo, hi = sorted(rows[0][2])
        diff = [(c, a, r[lo][0], r[hi][0], r[hi][1], r[hi][2], k) for c, a, r, k in rows
                if r[lo][0] == r[hi][0] and r[lo][0] != a]
        gain = 0.0
        for c, a, b_lo, b_hi, call_ev, rr_ev, k in diff:
            ev = {'fold': 0.0, 'call': call_ev, 'raise': rr_ev}
            gain += (ev[b_hi] - ev[a]) * k / 1326
        print(f'  robust disagreements with bot.py ({len(diff)} classes), EV gain per spot occurrence {gain:+.3f} bb:')
        for c, a, b_lo, b_hi, call_ev, rr_ev, k in sorted(diff, key=lambda x: -_PF_GRADES[x[0]]):
            print(f'    {c:4s} grade {_PF_GRADES[c]:5.1f}: bot {a:5s} -> {b_hi:5s} (call {call_ev:+.2f} bb, 3-bet {rr_ev:+.2f} bb)')
        summary.append((name, gain, len(diff)))

    # We opened and face a 3-bet: our opening range vs the field's shown 3-bet range
    print('\n[Facing a 3-bet after our open] villain range = field 3-bet hands shown at showdown (biased strong)')
    for name, me, threebettor, open_pos_threshold in (('CO open, BTN 3-bets', 7, 0, None), ('EP open, CO 3-bets', 3, 7, None),
                                                     ('BTN open, BB 3-bets', 0, 2, None)):
        o, t = 2.6 * bb, 9.0 * bb
        bets = [0] * 8
        bets[1], bets[2] = 10, 20
        bets[me], bets[threebettor] = o, t
        folded = [s not in (me, threebettor) for s in range(8)]
        dead = 30 - (bets[1] if threebettor == 1 or me == 1 else 0) - (20 if threebettor == 2 else 0)
        dead = max(10, dead)
        flips = []
        for cls in CLASSES:
            # only classes the bot opens from that seat
            st_bets = [0] * 8
            st_bets[1], st_bets[2] = 10, 20
            if bot_action(cls, me, 0, st_bets, [False] * 8, []) != 'raise':
                continue
            eq3 = equity(cls, three_bet, rng, 700)
            act = bot_action(cls, me, 0, bets, folded, [(me, o), (threebettor, t)])
            evs = {R: R * eq3 * (2 * t + dead) - (t - o) for R in (0.75, 0.9)}
            best = {R: 'call' if v > 0 else 'fold' for R, v in evs.items()}
            if best[0.75] == best[0.9] and best[0.9] != act and not (act == 'raise' and best[0.9] == 'call'):
                flips.append((cls, act, best[0.9], evs[0.9] / bb, eq3))
        print(f'  {name}: {len(flips)} robust changes')
        for cls, act, b, ev, eq3 in flips:
            print(f'    {cls:4s} grade {_PF_GRADES[cls]:5.1f} eq {eq3:.2f}: bot {act:5s} -> {b} ({ev:+.2f} bb vs folding)')
    print('\nSummary (EV gain per occurrence of each spot, bb):', summary)


if __name__ == '__main__':
    main()
