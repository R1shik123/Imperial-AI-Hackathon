"""Measure a sparring opponent against our bot on shared deals with swapped seats."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean, stdev

from bench import CandidatePlayer, LUCAS, VIKRAM
from engine import FixedHandsTable


ROOT = Path(__file__).resolve().parent
SUPPORT = {
    'tight': (LUCAS, VIKRAM, 'field/balanced.py', 'examples/tight_aggressive.py'),
    'pressure': (LUCAS, 'field/repeated_counterraise.py', 'field/overbet_bluffer.py', 'field/polar_river.py'),
}


def play(seats, seed, hands):
    players = [CandidatePlayer(str(path), timeout_ms=25 if label == 'reference' else 2000,
                               bank_ms=10000 if label == 'reference' else None, setup_timeout=35)
               for label, path in seats]
    try:
        table = FixedHandsTable(players, hands=hands, seed=seed,
                                config={'betting': 'no_limit', 'raise_cap': 0})
        result = table.play()
    finally:
        for player in players:
            player.close()
    if sum(result['chips']) or result['hands'] != hands:
        raise RuntimeError('The dealer did not complete the requested hands or balance the chips')
    rows = {}
    for i, ((label, path), player) in enumerate(zip(seats, players, strict=True)):
        if player.load_error or player.dead:
            raise RuntimeError(f'{path} failed: {player.load_error or "runner exited"}')
        if label in ('opponent', 'reference'):
            stats = player.stats
            if not stats.decisions:
                raise RuntimeError(f'{path} did not receive a decision')
            rows[label] = (result['chips'][i], player.evaluator,
                           Counter(timeouts=stats.timeouts, errors=stats.errors, bank_out=stats.bank_out,
                                   illegal=player.illegal_actions))
    return rows


def match(args):
    reference, opponent, field, seed, hands = args
    rng = Random(seed)
    seats = [('reference', reference), ('opponent', opponent),
             *((f'field-{i}', ROOT / file) for i, file in enumerate(SUPPORT[field]))]
    rng.shuffle(seats)
    shared_deal = rng.random()
    arm_one = play(seats, shared_deal, hands)
    first = next(i for i, (label, _) in enumerate(seats) if label == 'reference')
    second = next(i for i, (label, _) in enumerate(seats) if label == 'opponent')
    seats[first], seats[second] = seats[second], seats[first]
    arm_two = play(seats, shared_deal, hands)
    return arm_one, arm_two


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('opponent', type=Path)
    parser.add_argument('--field', choices=SUPPORT, default='pressure')
    parser.add_argument('--hands', type=int, default=800)
    parser.add_argument('--pairs', type=int, default=12)
    parser.add_argument('--seed', type=int, default=268153)
    parser.add_argument('--jobs', type=int, default=2)
    args = parser.parse_args()
    if not (1 <= args.hands <= 1000 and args.pairs > 0 and args.jobs > 0):
        parser.error('use 1–1,000 hands per leg and positive counts for pairs and jobs')
    paths = (args.reference.resolve(), args.opponent.resolve())
    for path in paths:
        if not path.is_file():
            parser.error(f'missing bot file {path}')
        print(f'{path.name} SHA-256 {sha256(path.read_bytes()).hexdigest()}', flush=True)
    tasks = [(*paths, args.field, args.seed + offset * 99991, args.hands) for offset in range(args.pairs)]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        pairs = list(pool.map(match, tasks))
    rates, health = {}, {}
    for label in ('reference', 'opponent'):
        rates[label] = [sum(arm[label][0] for arm in pair) * 5 / (2 * args.hands) for pair in pairs]
        health[label] = sum((arm[label][2] for pair in pairs for arm in pair), Counter())
        backends = sorted({arm[label][1] for pair in pairs for arm in pair if arm[label][1]})
        print(f'{label} {mean(rates[label]):+.1f} bb/100 | {", ".join(backends) or "built-in evaluator"}')
        print(', '.join(f'{health[label][c]} {c}' for c in ('timeouts', 'errors', 'bank_out', 'illegal')))
    gap = [a - b for a, b in zip(rates['opponent'], rates['reference'], strict=True)]
    print(f'Opponent minus reference {mean(gap):+.1f} bb/100 over {len(gap)} seat-swapped pairs')
    if len(gap) > 1:
        print(f'Paired standard error {stdev(gap) / len(gap)**0.5:.1f} bb/100')


if __name__ == '__main__':
    main()
