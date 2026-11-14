"""Create a candidate that tightens selected button cold calls."""

import argparse
from pathlib import Path


def candidate_source(source):
    anchor = '        if call and (grade >= threshold or small_pair or suited_multiway):'
    if source.count(anchor) != 1:
        raise ValueError('The heads-up preflop defense branch has changed')
    replacement = '''        if on_button and not callers and hand.endswith('o') and not wide and effective_bb >= 65:
            # Preserve steals, pocket-pair calls and the existing premium 3-bets.
            threshold += 6
''' + anchor
    return source.replace(anchor, replacement)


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
