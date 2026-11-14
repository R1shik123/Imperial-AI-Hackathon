"""Repeat the frozen v3 equity-sampler comparison in the Imperial bench."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean, stdev
import subprocess

import bench


ROOT = Path(__file__).resolve().parent
FROZEN = 'b3c4d316c7f0719177de7ee8c5f82c729d39e43e:field/v3.py'
CORRECTED = '88c6555fca47cdb88f280863fbb92452f80b32c7:bot.py'
OPPONENTS = ('fullhouse_lucas', 'v3', 'joca', 'shover', 'lag', 'nit', 'station')
LUCAS_SHA256 = 'ffa1ac5083482a96b240ce2a3dcff8f329333184f9006231d0c42bbbc877810a'
VARIANT_SHA256 = {
    'control': '3014382abf5d251170a5858a59052500955a59514aea0c1a1657acebabe213dd',
    'exact_river': '80d31bd32ab296f77a17ca54876b9d0842a62dd67982f16f431131d390935de5',
    'early_rejection': 'e0d36cba4f3f54fdee0c69ebbcad4efc50b00a646662c90123d5dba34c70ec12',
}


def git_source(ref):
    try:
        return subprocess.check_output(
            ['git', 'show', ref], cwd=ROOT, encoding='utf-8', stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError(f'Could not read {ref}. Fetch the repository history and retry.') from exc


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one match for {old.splitlines()[0]!r} in the pinned source.')
    return source.replace(old, new, 1)


def section(source, first, following):
    _, opening, tail = source.partition(first)
    body, closing, _ = tail.partition(following)
    if not opening or not closing:
        raise ValueError(f'Could not find the section from {first!r} to {following!r}.')
    return opening + body


def variant_sources():
    frozen = git_source(FROZEN)
    corrected = git_source(CORRECTED)

    # Give all arms separate, equally seeded streams for policy and equity.
    control = replace_once(frozen, 'self.rng = Random(73)',
                           'self.policy_rng = Random(73)\n        self.equity_rng = Random(530032)')
    control = replace_once(control, "self.rng.seed(73 + info['seat'])",
                           "self.policy_rng.seed(73 + info['seat'])\n"
                           "        self.equity_rng.seed(530032 + info['seat'])")
    control = replace_once(control, 'self.rng.random()', 'self.policy_rng.random()')
    if control.count('self.rng, self.started') != 2:
        raise ValueError('Expected two policy calls to the frozen equity estimator.')
    control = control.replace('self.rng, self.started', 'self.equity_rng, self.started')

    exact = replace_once(control, 'from random import Random',
                         'from itertools import chain, combinations\nfrom math import ceil\nfrom random import Random')
    holdings = section(corrected, 'RIVER_HOLDINGS =', 'def card_bits')
    exact = replace_once(exact, 'def card_bits', holdings + 'def card_bits')
    river_estimator = section(corrected, 'def holding_weight', 'def estimate_equity')
    exact_wrapper = """def exact_only(hole, board, ranges, rng, started=None):
    if len(board) == 5 and len(ranges) == 1:
        now = perf_counter()
        started = now if started is None else started
        cutoff, bias = ranges[0]
        return river_equity(card_bits(hole), board, cutoff, bias, rng,
                            min(now + 0.0036, started + 0.0042))
    return estimate_equity(hole, board, ranges, rng, started)


"""
    exact = replace_once(exact, 'class Agent:', river_estimator + '\n\n' + exact_wrapper + 'class Agent:')

    early = replace_once(control, 'from random import Random', 'from math import ceil\nfrom random import Random')
    weighting = section(corrected, 'def holding_weight', 'def river_equity')
    rejection = section(corrected, 'def estimate_equity', 'class Agent:')
    rejection = replace_once(rejection, 'def estimate_equity', 'def rejection_estimate')
    river_branch = section(rejection, '    if len(board) == 5 and len(ranges) == 1:', '    known = hole + board')
    rejection = replace_once(rejection, river_branch, '')
    rejection = replace_once(rejection, 'return equity / max(1, samples), wins / max(1, samples)',
                             'return (equity / samples, wins / samples) if samples else (None, None)')
    early_wrapper = """def rejection_only(hole, board, ranges, rng, started=None):
    if len(board) == 5:
        return estimate_equity(hole, board, ranges, rng, started)
    e, w = rejection_estimate(hole, board, ranges, rng, started)
    if e is None:
        return estimate_equity(hole, board, ranges, rng, started)
    return e, w


"""
    early = replace_once(early, 'class Agent:', weighting + rejection + '\n\n' + early_wrapper + 'class Agent:')

    variants = {'control': control, 'exact_river': exact, 'early_rejection': early}
    for name, entry_point in (('exact_river', 'exact_only'), ('early_rejection', 'rejection_only')):
        source = variants[name]
        if source.count('= estimate_equity(hole,') != 2:
            raise ValueError(f'Expected two policy calls to replace in the {name} variant.')
        variants[name] = source.replace('= estimate_equity(hole,', f'= {entry_point}(hole,')
    return variants


def generate_bots(output):
    sources = {name: source.encode('utf-8') for name, source in variant_sources().items()}
    for name, source in sources.items():
        actual = sha256(source).hexdigest()
        if actual != VARIANT_SHA256[name]:
            raise ValueError(f'Generated {name} has SHA-256 {actual}, which differs from the tested variant.')
    output.mkdir(parents=True, exist_ok=False)
    for name, source in sources.items():
        (output / f'{name}.py').write_bytes(source)


def run_seated(output, seats, start_seed, rounds, hands):
    results = {name: [] for name in VARIANT_SHA256}
    lineup = [str(ROOT / 'field' / f'{name}.py') for name in OPPONENTS[:seats - 1]]
    with ProcessPoolExecutor(1) as pool:
        for seed in range(start_seed, start_seed + rounds):
            order = list(results)
            Random(seed).shuffle(order)
            for name in order:
                task = (str(output / f'{name}.py'), seed, hands, 10, lineup, 2000, output / str(seats) / name)
                result = pool.submit(bench.one, task).result()
                results[name].append(result)
                score = bench.candidate_scores([result])[0]
                print(f'{seats} seats, seed {seed}, {name} {score:+.1f} bb/100', flush=True)

    control = bench.candidate_scores(results['control'])
    for name, rows in results.items():
        scores = bench.candidate_scores(rows)
        delta = [score - base for score, base in zip(scores, control, strict=True)]
        se = stdev(delta) / len(delta) ** 0.5 if len(delta) > 1 else float('nan')
        max_ms = max(row['CANDIDATE']['max_ms'] for row in rows)
        print(f'{seats} seats, {name}: {mean(scores):+.1f} bb/100, '
              f'paired difference {mean(delta):+.1f} (SE {se:.1f}), max decision {max_ms:.3f} ms')
        bench.print_health(rows, 'CANDIDATE')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start-seed', type=int, default=298031)
    parser.add_argument('--rounds', type=int, default=4)
    parser.add_argument('--seats', nargs='+', type=int, choices=(7, 8), default=(7, 8))
    parser.add_argument('--hands', type=int, default=1000, help='hands per round, up to the Imperial limit of 1,000')
    parser.add_argument('--output', type=Path, help='new directory for generated variants and replays')
    parser.add_argument('--generate-only', action='store_true', help='validate and write variants without running games')
    args = parser.parse_args()
    if args.rounds < 1 or not 1 <= args.hands <= 1000:
        parser.error('Use at least one round and 1–1,000 hands per round.')
    output = (args.output or ROOT / 'training-data' / f'equity-ablation-{args.start_seed}').resolve()
    try:
        if not args.generate_only:
            lucas = ROOT / 'training-data' / 'lucas_bot.py'
            if not lucas.is_file() or sha256(lucas.read_bytes()).hexdigest() != LUCAS_SHA256:
                raise ValueError('Download and verify the pinned Lucas bot using TRAINING.md.')
        generate_bots(output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    print(f'Generated and verified variants in {output}', flush=True)
    if not args.generate_only:
        for seats in dict.fromkeys(args.seats):
            run_seated(output, seats, args.start_seed, args.rounds, args.hands)


if __name__ == '__main__':
    main()
