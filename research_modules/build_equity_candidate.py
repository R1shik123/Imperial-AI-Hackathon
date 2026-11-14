"""Build an isolated candidate that reduces the variance of live equity sampling."""

import argparse
from pathlib import Path


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    replace('''    ranks = [card % 13 for card in board]
    board_rank = hand_rank(board_mask) if needed == 0 else -1
    numerator = denominator = 0.0''', '''    ranks = [card % 13 for card in board]
    board_rank = hand_rank(board_mask) if needed == 0 else -1
    # Hero's rank depends only on the runout and is reusable across holdings.
    hero_ranks = {}
    current_ranks = [{} for _ in ranges]
    numerator = denominator = 0.0''')
    replace('''        runout = board_mask | card_bits(cards[len(ranges) * 2:])
        scale = 1.0''', '''        runout = board_mask | card_bits(cards[len(ranges) * 2:])
        mine = hero_ranks.get(runout)
        if mine is None:
            mine = hand_rank(runout | hole_mask)
            hero_ranks[runout] = mine
        scale = 1.0''')
    replace('''            quality = made_tier(full if not needed else hand_rank(board_mask | pocket), board_rank, ranks) if force else 0.0
            if needed and force and quality < 0.60:
                suited = (board_mask | pocket)
                flush_draw = any(((suited >> shift) & RANK_MASK).bit_count() == 4 for shift in (0, 13, 26, 39))
                quality += 0.18 * flush_draw
            scale *= weight(STARTING[a][b], cutoff, force, quality)''', '''            scale_here = current_ranks[idx].get(pocket)
            if scale_here is None:
                quality = made_tier(full if not needed else hand_rank(board_mask | pocket), board_rank, ranks) if force else 0.0
                if needed and force and quality < 0.60:
                    suited = board_mask | pocket
                    flush_draw = any(((suited >> shift) & RANK_MASK).bit_count() == 4 for shift in (0, 13, 26, 39))
                    quality += 0.18 * flush_draw
                scale_here = weight(STARTING[a][b], cutoff, force, quality)
                current_ranks[idx][pocket] = scale_here
            scale *= scale_here''')
    replace('expected_share(hand_rank(runout | hole_mask), opponents)', 'expected_share(mine, opponents)')
    replace('''        allowance = 0.0027 if self.used < 3.8 else 0.0014 if self.used < 6.0 else 0.00070''', '''        # Use some of the observed round-bank headroom in expensive pots.
        # Keep the existing bank cutoffs to protect the end of a busy round.
        big_pot = state['pot'] >= 12 * self.bb and state['to_call'] >= 4 * self.bb
        allowance = (0.0044 if big_pot else 0.0027) if self.used < 4.3 else 0.0014 if self.used < 6.0 else 0.00070''')
    replace('''            sizing = not call and position and can_raise
            rows = river_range(hole, board, ranges[0], self.equity_rng,
                               min(deadline - (0.00040 if sizing else 0.00008), perf_counter() + 0.00175))''', '''            sizing = not call and position and can_raise
            scan_limit = 0.0037 if call >= 4 * self.bb else 0.00175
            rows = river_range(hole, board, ranges[0], self.equity_rng,
                               min(deadline - (0.00040 if sizing else 0.00008), perf_counter() + scan_limit))''')
    replace('''            trials = 88 if len(opponents) < 3 else 66''', '''            if pot >= 12 * self.bb and call >= 4 * self.bb:
                trials = 190 if len(opponents) < 3 else 120
            else:
                trials = 88 if len(opponents) < 3 else 66''')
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
