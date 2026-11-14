"""Build a candidate for large heads-up turn calls with weak made hands."""

import argparse
from pathlib import Path


def candidate_source(source):
    anchor = "        if call:\n            price = call / (pot + call)"
    if source.count(anchor) != 1:
        raise ValueError('The postflop call branch has changed')
    insert = '''        if (call >= 20 * self.bb and street == 2 and len(opponents) == 1 and 0.30 <= tier < 0.75
                and state.get('betting') != 'fixed_limit'):
            opponent = opponents[0]
            flop_pressure = self.line.pressure[1][opponent]
            turn_pressure = self.line.pressure[2][opponent]
            price = call / (pot + call)
            if (self.line.aggressor == opponent and flop_pressure >= 0.75 and turn_pressure >= 0.75
                    and price >= 0.24):
                pocket = card_bits(hole)
                suited = board_mask | pocket
                has_flush_draw = any(((suited >> shift) & RANK_MASK).bit_count() == 4
                                     and pocket >> shift & RANK_MASK for shift in (0, 13, 26, 39))
                if not has_flush_draw:
                    opponent_profile = self.profiles[opponent]
                    aggression = 0.5 * (opponent_profile.tendency(1) + opponent_profile.tendency(2))
                    pressure = max(0.0, min(1.0, (0.44 - aggression) / 0.21))
                    if self.line.raise_count > 1:
                        extra = 0.17 + 0.15 * min(1.0, call / (58 * self.bb))
                    else:
                        extra = 0.12 + 0.14 * min(1.0, call / (82 * self.bb))
                    # Conservative two-case evaluation of a marginal bluff-catcher.
                    # This gives bluff-active profiles more room to retain calls.
                    if equity < price + extra * pressure:
                        return FOLD
'''
    return source.replace(anchor, insert + anchor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    if args.baseline.resolve() == args.candidate.resolve():
        parser.error('choose a separate path for the candidate')
    code = candidate_source(args.baseline.read_text(encoding='utf-8-sig'))
    compile(code, str(args.candidate), 'exec')
    args.candidate.write_text(code, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
