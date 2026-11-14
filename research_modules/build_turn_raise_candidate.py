"""Build a heads-up turn counterraise range candidate."""

import argparse
from pathlib import Path


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one integration point: {old!r}')
        source = source.replace(old, new)

    replace('        self.pressure = [[0.0]', '''        self.counterraises = [0] * seats
        self.counterraise_sizes = [0.0] * seats
        self.pressure = [[0.0]''')
    replace('            self.aggressor = None\n            self.size = 1', '''            self.aggressor = None
            self.counterraise_sizes = [0.0] * len(self.bets)
            self.size = 1''')
    replace('''            self.size = size_bucket(size, max(bb, self.pot + due))
            self.raise_count += 1''', '''            reference = max(bb, self.pot + due)
            self.size = size_bucket(size, reference)
            if street and old_raises and size * 2 >= reference:
                self.counterraises[seat] |= 1 << street
                self.counterraise_sizes[seat] = size / reference
            self.raise_count += 1''')
    replace('''def joint_equity(hole, board, ranges, rng, deadline, trials):''', '''def joint_equity(hole, board, ranges, rng, deadline, trials, counterraise=0.0):''')
    replace('            scale *= weight(STARTING[a][b], cutoff, force, quality)', '''            scale *= weight(STARTING[a][b], cutoff, force, quality)
            if counterraise:
                # Large flop/turn counterraises skew toward made value. Retain a
                # draw branch and a broad component for mixed value/bluff lines.
                current = board_mask | pocket
                suited = tuple(((current >> shift) & RANK_MASK).bit_count() for shift in (0, 13, 26, 39))
                ranks_mask = (current | current >> 13 | current >> 26 | current >> 39) & RANK_MASK
                pairs = ranks_mask & (ranks_mask << 1)
                open_ended = bool(pairs & (pairs << 2) & 0x0ff0)
                draw = 4 in suited or open_ended
                strength = min(1.0, quality / 0.84) ** 3
                if draw:
                    strength = max(0.46, strength)
                scale *= 1 - counterraise * (1 - strength)''')
    replace('''            equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials)''', '''            reweight = 0.0
            bettor = self.line.aggressor
            if call >= 12 * self.bb and street == 2 and opponents == [bettor] and tier < 0.75:
                mask = self.line.counterraises[bettor]
                size = self.line.counterraise_sizes[bettor]
                if mask & (1 << street):
                    opponent = self.profiles[bettor]
                    tendency = 0.5 * (opponent.tendency(2) + opponent.tendency(1))
                    reweight = 0.48 + min(0.22, 0.20 * (size - 0.5)) + 0.17 * bool(mask & (1 << 1))
                    reweight = max(0.22, min(0.88, reweight - 1.45 * (tendency - 0.23)))
            equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials, reweight)''')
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
