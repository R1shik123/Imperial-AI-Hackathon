"""Turn Imperial ladder replays (hands/*.json) into per-decision records.

Shared by the ML fold benchmark and the field profile. Research tooling only:
nothing here runs inside bot.py. Raw replays stay in the ignored hands/ folder.

    from replay_dataset import load_rounds
    for rnd in load_rounds('hands'):
        for hand in rnd['hands']:
            for d in hand['decisions']: ...
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from bot import CARDS, card_bits, hand_rank, made_tier  # noqa: E402

STREET = {'flop': 1, 'turn': 2, 'river': 3}
RANK = {r: i for i, r in enumerate('23456789TJQKA')}


def texture(board):
    """Paired, max suit count, longest run of ranks inside a 5-rank window, high rank."""
    if not board:
        return 0, 0, 0, 0
    ranks = [RANK[c[0]] for c in board]
    suits = [c[1] for c in board]
    distinct = set(ranks) | ({-1} if 12 in ranks else set())  # ace plays low
    run = max(sum(1 for r in distinct if lo <= r < lo + 5) for lo in range(-1, 9))
    return int(len(set(ranks)) < len(ranks)), max(suits.count(s) for s in set(suits)), run, max(ranks)


def shown_tier(cards, board):
    """bot.made_tier of a revealed holding on the full board it reached."""
    public = [CARDS[c] for c in board]
    bits = card_bits(public)
    rank = hand_rank(bits | card_bits(CARDS[c] for c in cards))
    return made_tier(rank, hand_rank(bits) if len(board) == 5 else -1, [c % 13 for c in public])


def parse_hand(hand, hero):
    n = len(hand['start_stacks'])
    stacks = hand['start_stacks']
    button = hand['button']
    contrib = [0] * n
    bets = [0] * n
    folded = {i for i, stack in enumerate(stacks) if stack == 0}
    checked = set()
    street, level, raises, board = 0, 0, 0, []
    last_frac = 0.0         # last raise increment / pot the raiser faced (bot's size_bucket input)
    aggressor = None        # last raiser on the current street
    pre_aggressor = None    # last preflop raiser
    vpip = set()
    pfr = set()
    big = [0] * n           # bitmask of postflop streets with a raise increment >= 0.5 x pot faced
    lines = [[] for _ in range(n)]  # per-seat list of (street, action, price)
    decisions = []
    awards = [0] * n
    order = lambda s: (s - button - 1) % n  # postflop acting order
    for ev in hand['events']:
        kind = ev[0]
        if kind == 'board':
            street = STREET[ev[1]]
            board = ev[2]
            bets = [0] * n
            checked.clear()
            level = raises = 0
            last_frac = 0.0
            aggressor = None
            continue
        if kind == 'post':
            seat, amt = ev[1], ev[2]
            bets[seat] += amt
            contrib[seat] += amt
            level = max(level, bets[seat])
            continue
        if kind == 'refund':
            seat, amt = ev[1:3]
            bets[seat] -= amt
            contrib[seat] -= amt
            level = max(bets)
            continue
        if kind == 'win':
            seat, amt = ev[1:3]
            awards[seat] += amt
            continue
        if kind != 'act':
            continue
        seat, action, amt = ev[1], ev[2], ev[3]
        stack = stacks[seat] - contrib[seat]
        due = min(stack, level - bets[seat])
        pot = sum(contrib)
        live = [s for s in range(n) if s not in folded]
        can_act = [s for s in live if contrib[s] < stacks[s]]
        decisions.append({
            'seat': seat, 'street': street, 'action': action, 'due': due, 'pot': pot,
            'raises': raises, 'level': level, 'invested_street': bets[seat],
            'n_live': len(live), 'in_position': all(order(s) <= order(seat) for s in can_act),
            'checked_before': seat in checked, 'stack': stack,
            'eff_stack': min(stack,
                             max((stacks[s] - contrib[s] for s in live if s != seat), default=0)),
            'aggressor': aggressor, 'pre_aggressor': pre_aggressor, 'bet_frac': last_frac,
            'board': list(board), 'texture': texture(board), 'hero': seat == hero,
        })
        if action == 'fold':
            folded.add(seat)
            lines[seat].append((street, 'fold', 0.0))
            continue
        if action == 'check':
            checked.add(seat)
            lines[seat].append((street, 'check', 0.0))
            continue
        if action == 'call':
            added = amt
        else:  # raise: amt is the new street total
            added = amt - bets[seat]
            increment = amt - level
            last_frac = increment / max(hand['bb'], pot + due)
            if street and last_frac >= 0.5:
                big[seat] |= 1 << street
            raises += 1
            aggressor = seat
            if not street:
                pre_aggressor = seat
                pfr.add(seat)
        if not street:
            vpip.add(seat)
        lines[seat].append((street, action, due / (pot + due) if due else 0.0))
        bets[seat] += added
        contrib[seat] += added
        level = max(level, bets[seat])
    if [award - paid for award, paid in zip(awards, contrib)] != hand['results'] or sum(awards) != sum(contrib):
        raise ValueError(f"Hand {hand['n']} results disagree with bets, refunds and payouts")
    shown = {int(s): hand['hole'][s] for s in hand['showdown'] if int(s) != hero}
    final_board = hand['board']
    tiers = {s: shown_tier(c, final_board) for s, c in shown.items() if len(final_board) >= 3}
    return {
        'n': hand['n'], 'decisions': decisions, 'results': hand['results'], 'hero': hero,
        'contrib': contrib, 'folded': folded, 'vpip': vpip, 'pfr': pfr, 'big': big,
        'lines': lines, 'shown': shown, 'tiers': tiers, 'board': final_board,
        'hero_hole': hand['hole'].get(str(hero)), 'seats': n,
    }


def load_rounds(folder='hands'):
    rounds = []
    for path in sorted(glob.glob(os.path.join(folder, '*.json'))):
        with open(path, encoding='utf-8-sig') as replay:
            data = json.load(replay)
        hero = data['seat']
        meta = data.get('round') or {}
        rounds.append({
            'ref': data['ref'], 'hero': hero, 'players': data['players'],
            'version': meta.get('version'), 'bb100': meta.get('bb100'),
            'practice': 'practice' in data['ref'],
            'hands': [parse_hand(h, hero) for h in data['hands']],
        })
    return rounds


if __name__ == '__main__':
    rs = load_rounds(sys.argv[1] if len(sys.argv) > 1 else 'hands')
    dec = [d for r in rs for h in r['hands'] for d in h['decisions']]
    facing = [d for d in dec if d['street'] and d['due'] > 0 and not d['hero']]
    print(len(rs), 'rounds', sum(len(r['hands']) for r in rs), 'hands', len(dec), 'decisions')
    print(len(facing), 'opponent postflop decisions facing a bet;',
          sum(d['action'] == 'fold' for d in facing) / len(facing), 'fold rate')
