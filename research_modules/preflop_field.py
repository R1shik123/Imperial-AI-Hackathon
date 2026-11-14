"""Preflop research from ladder replays: the field's preflop frequencies and sizes by position,
the strength of hands it shows down after each preflop action, and our own preflop results.

    python3 research_modules/preflop_field.py hands
"""
import collections
import glob
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from bot import _PF_GRADES, _pf_class  # noqa: E402

TOP = {'Gherkers', 'Attention Is All In', 'Resonance Qt', 'Equity Engine', 'The Market Makers'}


def pos_label(seat, button, n):
    k = (seat - button) % n
    return {0: 'BTN', 1: 'SB', 2: 'BB'}.get(k) or ('CO' if k == n - 1 else 'HJ' if k == n - 2 else 'EP')


POSITIONS = ('EP', 'HJ', 'CO', 'BTN', 'SB', 'BB')


def grade_bucket(g):
    return 'premium' if g >= 75 else 'strong' if g >= 55 else 'medium' if g >= 42 else 'speculative' if g >= 32 else 'trash'


BUCKETS = ('premium', 'strong', 'medium', 'speculative', 'trash')


def preflop_decisions(hand):
    """Yield (seat, spot, action, amount, info) for each preflop act."""
    n = len(hand['start_stacks'])
    bets = [0] * n
    raisers = []
    limpers = 0
    level = 0
    for ev in hand['events']:
        if ev[0] == 'board':
            break
        if ev[0] == 'post':
            bets[ev[1]] += ev[2]
            level = max(level, bets[ev[1]])
            continue
        if ev[0] != 'act':
            continue
        s, a, amt = ev[1], ev[2], ev[3]
        k = len(raisers)
        if k == 0:
            spot = 'unopened' if not limpers else 'limped'
        elif k == 1:
            spot = 'vs_open' if s != raisers[0] else 'other'
        elif k == 2:
            spot = 'vs_3bet' if s == raisers[0] else 'vs_3bet_cold'
        else:
            spot = 'vs_4bet' if s == raisers[1] else 'other'
        info = {'level': level, 'open_to': None, 'callers': 0}
        yield s, spot, a, amt, info
        if a == 'raise':
            raisers.append(s)
            bets[s] = amt
            level = max(level, amt)
        elif a == 'call':
            if not raisers:
                limpers += 1
            bets[s] += amt


def main(folder):
    freq = collections.defaultdict(collections.Counter)  # (group, spot, pos) -> action counts
    sizes = collections.defaultdict(list)                 # (group, kind, pos) -> bb sizes
    shown = collections.defaultdict(list)                 # (spot, action, pos) -> grades of shown villains
    hero_res = collections.defaultdict(lambda: [0, 0.0, 0.0])  # (spot, pos, bucket, action) -> n, sum, sumsq
    hero_hands = 0
    for path in sorted(glob.glob(os.path.join(folder, '*.json'))):
        data = json.load(open(path))
        hero, names = data['seat'], data['players']
        for hand in data['hands']:
            n = len(hand['start_stacks'])
            bb = hand['bb']
            hero_hands += 1
            hero_first = None
            for s, spot, a, amt, _ in preflop_decisions(hand):
                if spot == 'other':
                    continue
                group = 'us' if s == hero else 'top5' if names[s] in TOP else 'field'
                p = pos_label(s, hand['button'], n)
                freq[(group, spot, p)][a] += 1
                if a == 'raise':
                    kind = {'unopened': 'open', 'limped': 'iso', 'vs_open': '3bet', 'vs_3bet': '4bet',
                            'vs_3bet_cold': 'cold4bet', 'vs_4bet': '5bet'}[spot]
                    sizes[(group, kind, p)].append(amt / bb)
                if s != hero and str(s) in hand['showdown'] and str(s) in hand['hole']:
                    shown[(spot, a, p)].append(_PF_GRADES[_pf_class(*hand['hole'][str(s)])])
                if s == hero and hero_first is None and spot in ('unopened', 'limped', 'vs_open'):
                    hero_first = (spot, p, a)
                if s == hero and spot == 'vs_3bet':
                    hero_first = ('vs_3bet', p, a)  # the 3-bet response decides the hand's preflop value
            if hero_first and str(hero) in hand['hole']:
                g = _PF_GRADES[_pf_class(*hand['hole'][str(hero)])]
                key = hero_first[:2] + (grade_bucket(g), hero_first[2])
                r = hand['results'][hero] / bb
                acc = hero_res[key]
                acc[0] += 1
                acc[1] += r
                acc[2] += r * r

    def rates(group, spot, pos):
        c = freq[(group, spot, pos)]
        t = sum(c.values())
        return t, c['fold'] / t if t else float('nan'), c['call'] / t if t else float('nan'), \
            c['raise'] / t if t else float('nan')

    print('1. Preflop frequencies by position (fold / call / raise share of decisions)')
    for spot in ('unopened', 'vs_open', 'vs_3bet'):
        print(f'\n   [{spot}]      ' + '   '.join(f'{g:^24s}' for g in ('us', 'top5', 'field')))
        for p in POSITIONS:
            cells = []
            for g in ('us', 'top5', 'field'):
                t, f, c, r = rates(g, spot, p)
                cells.append(f'n={t:5d} {f:.2f}/{c:.2f}/{r:.2f}' if t else ' ' * 24)
            print(f'   {p:4s}           ' + '   '.join(cells))
    print('\n2. Raise sizes (median bb): open | 3-bet | 4-bet')
    for g in ('us', 'top5', 'field'):
        row = []
        for kind in ('open', '3bet', '4bet'):
            v = sorted(x for p in POSITIONS for x in sizes[(g, kind, p)])
            row.append(f'{kind} {v[len(v) // 2]:.1f} (n={len(v)})' if v else f'{kind} -')
        print(f'   {g:6s} ' + '  '.join(row))
    print('\n3. Field hands shown down after each preflop action (bot grade: median / 25th pct / share < 42)')
    for spot, a in (('unopened', 'raise'), ('vs_open', 'call'), ('vs_open', 'raise'), ('vs_3bet', 'call'),
                    ('vs_3bet', 'raise'), ('unopened', 'call')):
        for p in POSITIONS:
            v = sorted(shown[(spot, a, p)])
            if len(v) >= 30:
                print(f'   {spot:9s} {a:5s} {p:4s} n={len(v):4d} median {v[len(v) // 2]:5.1f}  '
                      f'p25 {v[len(v) // 4]:5.1f}  weak(<42) {sum(x < 42 for x in v) / len(v):.2f}')
    print(f'\n4. Our preflop results (bb per hand, whole-hand result), {hero_hands} hands')
    for spot in ('unopened', 'vs_open', 'vs_3bet'):
        for p in POSITIONS:
            for b in BUCKETS:
                cells = []
                for a in ('fold', 'call', 'raise'):
                    k, s1, s2 = hero_res[(spot, p, b, a)]
                    if k >= 15:
                        mean = s1 / k
                        se = math.sqrt(max(0.0, s2 / k - mean * mean) / k)
                        cells.append(f'{a} {mean:+6.2f}±{se:4.2f} (n={k:4d})')
                if cells:
                    print(f'   {spot:9s} {p:4s} {b:11s} ' + '  '.join(cells))
    return freq, sizes, shown, hero_res


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'hands')
