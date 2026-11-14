"""Create an isolated repeated-pressure candidate from the current bot source."""

import argparse
from pathlib import Path


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    replace('        self.late = [[0, 0, 0]', '        self.bigline = [0, 0, 0, 0]  # shows, weak by street\n        self.late = [[0, 0, 0]')
    replace('        self.pressure = [[0.0]', '        self.big_streets = [0] * seats\n        self.pressure = [[0.0]')
    replace('            self.size = size_bucket(size, max(bb, self.pot + due))', '''            reference_pot = max(bb, self.pot + due)
            self.size = size_bucket(size, reference_pot)
            if street and size * 2 >= reference_pot:
                self.big_streets[seat] |= 1 << street''')
    replace('        self.bb = 20', '        self.bb = 20\n        self.seat = None')
    replace('        self.policy_rng.seed(91 + info[\'seat\'])', '''        self.seat = info['seat']
        self.policy_rng.seed(91 + self.seat)''')
    replace('''                totals[2] += tier < 0.48''', '''                totals[2] += tier < 0.48
                big = line.big_streets[seat] & ((2 << street) - 1)
                if seat != self.seat and big & (1 << street) and big.bit_count() >= 2:
                    counts = self.profiles[seat].bigline
                    index = 2 * (street - 2)
                    counts[index] += 1
                    counts[index + 1] += tier < 0.48''')
    replace('''            if river and price >= 0.28 and tier < 0.75:
                margin += 0.04''', '''            surcharge = 0.04 if river and price >= 0.28 and tier < 0.75 else 0.0
            bettor = self.line.aggressor
            if (len(opponents) == 1 and bettor is not None and tier < 0.75 and street >= 2
                    and state.get('betting') != 'fixed_limit'):
                big = self.line.big_streets[bettor]
                if big & (1 << street) and big.bit_count() >= 2:
                    index = 2 * (street - 2)
                    shows, weak = self.profiles[bettor].bigline[index:index + 2]
                    pool_shows = sum(p.bigline[index] for i, p in enumerate(self.profiles) if i != bettor)
                    pool_weak = sum(p.bigline[index + 1] for i, p in enumerate(self.profiles) if i != bettor)
                    pool = posterior(pool_weak, pool_shows, 0.30, 12)
                    weakness = posterior(weak, shows, pool, 8)
                    extra = min(0.08, 0.035 * big.bit_count() * max(0.0, 1 - 2 * weakness))
                    surcharge = max(surcharge, extra)
            margin += surcharge''')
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
