"""Summarize recorded Imperial training rounds by decision context."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rounds', nargs='+', type=Path, help='bench.py JSON files or directories containing them')
    parser.add_argument('--largest-losses', type=int, default=8)
    args = parser.parse_args()
    paths = sorted({file for path in args.rounds for file in (path.glob('*.json') if path.is_dir() else [path])})
    if not paths:
        parser.error('no round files found')
    decisions = defaultdict(Counter)
    results = defaultdict(lambda: [0, 0])
    losses = []
    health = Counter()
    for path in paths:
        round_data = json.loads(path.read_text(encoding='utf-8'))
        hero = round_data['seat']
        round_stats = round_data['round']['CANDIDATE']
        health.update({key: round_stats.get(key, 0) for key in ('timeouts', 'errors', 'bank_out', 'illegal')})
        for hand in round_data['hands']:
            delta = hand['end'][hero] - hand['stacks'][hero]
            position = (hero - hand['button']) % len(hand['end'])
            results[position][0] += delta
            results[position][1] += 1
            street, pot = 'preflop', 0
            bets = [0] * len(hand['end'])
            active = len(bets)
            line = []
            for kind, *event in hand['events']:
                if kind == 'board':
                    street = event[0]
                    bets = [0] * len(bets)
                elif kind in ('post', 'refund'):
                    seat, amount = event
                    change = amount if kind == 'post' else -amount
                    pot += change
                    bets[seat] += change
                elif kind == 'act':
                    seat, action, amount = event
                    if seat == hero:
                        to_call = max(bets) - bets[hero]
                        price = ('large' if to_call * 2 >= pot else 'small') if to_call else 'free'
                        decisions[street, 'HU' if active == 2 else 'multiway', price][action] += 1
                        line.append(f'{street} {action} {amount}' if amount else f'{street} {action}')
                    if action == 'fold':
                        active -= 1
                    elif action in ('raise', 'call'):
                        change = amount - bets[seat] if action == 'raise' else amount
                        bets[seat] += change
                        pot += change
            if delta < 0:
                losses.append((delta, path.name, hand['n'], ' / '.join(line)))
    print('Position clockwise from button | hands | chips')
    for position, (chips, hands) in sorted(results.items()):
        print(f'{position:2} {hands:8,d} {chips:+9,d}')
    total_chips = sum(v[0] for v in results.values())
    total_hands = sum(v[1] for v in results.values())
    print(f'Total: {total_hands:,} hands, {total_chips * 5 / total_hands:+.1f} bb/100; {dict(health)}')
    print('\nHero actions by street, active seats and price (large = at least half the current pot)')
    for key, counts in sorted(decisions.items()):
        print(' / '.join(key), dict(sorted(counts.items())))
    print('\nLargest losses (review queue)')
    for delta, file, hand, line in sorted(losses)[:args.largest_losses]:
        print(f'{delta:6d} chips | {file}, hand {hand} | {line}')


if __name__ == '__main__':
    main()
