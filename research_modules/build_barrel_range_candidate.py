"""Build a candidate with street-specific likelihoods after repeated large bets."""

import argparse
from pathlib import Path


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    replace('from random import Random', 'from math import log2\nfrom random import Random')
    replace('        self.pressure = [[0.0]', '''        self.big_bets = [[0.0] * seats for _ in range(4)]
        self.pressure = [[0.0]''')
    replace('            self.size = size_bucket(size, max(bb, self.pot + due))', '''            reference = max(bb, self.pot + due)
            self.size = size_bucket(size, reference)
            if street and size * 2 >= reference:
                self.big_bets[street][seat] = max(self.big_bets[street][seat], size / reference)''')
    replace('def joint_equity(hole, board, ranges, rng, deadline, trials):', '''def barrel_evidence(line, profile, bettor, board, street):
    sizes = [line.big_bets[i][bettor] for i in range(1, street + 1)]
    if street < 2 or not sizes[-1] or sum(size > 0 for size in sizes) < 2:
        return ()
    evidence = []
    for i, size in enumerate(sizes, 1):
        if not size:
            continue
        public = board[:i + 2]
        bits = card_bits(public)
        rank = hand_rank(bits) if i == 3 else -1
        ranks = [card % 13 for card in public]
        aggression = profile.tendency(i)
        discount = max(0.18, min(0.62, 0.38 + 0.14 * log2(2 * size) - 0.9 * (aggression - 0.23)))
        evidence.append((bits, rank, ranks, discount))
    return evidence


def barrel_weight(pocket, evidence):
    weight = 1.0
    for bits, public_rank, ranks, discount in evidence:
        holding = bits | pocket
        quality = made_tier(hand_rank(holding), public_rank, ranks)
        if public_rank == -1 and quality < 0.62:
            # Give combining board and hole-card draws room in the betting range.
            flush = any(((holding >> shift) & RANK_MASK).bit_count() == 4 for shift in (0, 13, 26, 39))
            combined = (holding | holding >> 13 | holding >> 26 | holding >> 39) & RANK_MASK
            pairs = combined & (combined << 1)
            open_ended = bool(pairs & (pairs << 2) & 0x0ff0)
            quality += 0.24 * flush + 0.15 * open_ended
        weight *= 1 - discount * (1 - min(1.0, quality / 0.82))
    return 0.04 + 0.96 * weight


def joint_equity(hole, board, ranges, rng, deadline, trials, evidence=()):''')
    replace('            scale *= weight(STARTING[a][b], cutoff, force, quality)', '''            scale *= weight(STARTING[a][b], cutoff, force, quality)
            if evidence:
                scale *= barrel_weight(pocket, evidence)''')
    replace('def river_range(hole, board, opponent_range, rng, deadline):',
            'def river_range(hole, board, opponent_range, rng, deadline, evidence=()):')
    replace('        rows.append((share, tier, weight(grade, cutoff, force, tier)))', '''        scale = weight(grade, cutoff, force, tier)
        if evidence:
            scale *= barrel_weight(pocket, evidence)
        rows.append((share, tier, scale))''')
    replace('        rows = []\n        if river', '''        evidence = ()
        if call and len(opponents) == 1 and state.get('betting') != 'fixed_limit':
            bettor = self.line.aggressor
            if bettor == opponents[0]:
                evidence = barrel_evidence(self.line, self.profiles[bettor], bettor, board, street)
                if evidence:
                    # The explicit per-street likelihood takes the place of the additive pressure.
                    ranges[0] = ranges[0][0], 0.0
        rows = []
        if river''')
    replace('min(deadline - (0.00040 if sizing else 0.00008), perf_counter() + 0.00175))',
            'min(deadline - (0.00040 if sizing else 0.00008), perf_counter() + 0.00175), evidence)')
    replace('equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials)',
            'equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials, evidence)')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    if args.baseline.resolve() == args.candidate.resolve():
        parser.error('choose a separate path for the candidate')
    source = candidate_source(args.baseline.read_text(encoding='utf-8-sig'))
    compile(source, str(args.candidate), 'exec')
    args.candidate.write_text(source, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
