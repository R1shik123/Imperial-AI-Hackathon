"""Build a standalone candidate that uses the field model for river sizing."""

import argparse
from pathlib import Path


KERNEL = Path(__file__).with_name('fold_kernel.py')


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    kernel = KERNEL.read_text(encoding='utf-8-sig').strip()
    replace('from itertools import combinations', 'import math\nfrom itertools import combinations')
    replace('def size_bucket(wager, pot):', kernel.removeprefix('import math\n').strip() + '''


def fold_texture(board):
    ranks = [card % 13 for card in board]
    distinct = set(ranks)
    paired = len(distinct) != len(ranks)
    if 12 in distinct:
        distinct.add(-1)
    run = max(sum(low <= rank < low + 5 for rank in distinct) for low in range(-1, 9))
    counts = [0] * 4
    for card in board:
        counts[card // 13] += 1
    return paired, max(counts), run, max(ranks)


def size_bucket(wager, pot):''')
    replace('        self.cutoff = [0.0] * seats', '''        self.committed = [0] * seats
        self.pre_aggressor = None
        self.last_fraction = 0.0
        self.cutoff = [0.0] * seats''')
    replace('            self.pot -= largest - matched', '''            refund = largest - matched
            self.pot -= refund
            self.committed[leader] -= refund
            self.last_fraction = 0.0''')
    replace('            self.size = size_bucket(size, max(bb, self.pot + due))', '''            reference = max(bb, self.pot + due)
            self.size = size_bucket(size, reference)
            self.last_fraction = size / reference''')
    replace('                self.cutoff[seat] = min(84.0,', '''                self.pre_aggressor = seat
                self.cutoff[seat] = min(84.0,''')
    replace('        self.pot += added', '        self.pot += added\n        self.committed[seat] += added')
    replace('def river_sizing(rows, pot, candidates, profile, deadline):',
            'def river_sizing(rows, pot, candidates, profile, deadline, predicted_folds=None):')
    replace('        fold += 0.16 * (wager / pot - 0.55)', '''        fold += 0.16 * (wager / pot - 0.55)
        if predicted_folds is not None:
            fold += max(-0.15, min(0.15, 0.60 * (predicted_folds[wager] - fold)))''')
    replace('        self.bb = 20', '''        self.bb = 20
        self.seat = None
        self.fold_model = None
        self.fold_start_stack = 2000''')
    replace("        self.bb = info.get('big_blind', 20)", '''        self.bb = info.get('big_blind', 20)
        self.seat = info['seat']
        self.fold_start_stack = info.get('starting_stack', 2000)
        use_fold_model = info.get('stacks_reset_each_hand', True) and info.get('betting', 'no_limit') == 'no_limit'
        self.fold_model = FoldModel(len(self.profiles)) if use_fold_model else None''')
    replace("        line = BettingLine(len(self.profiles))\n        for event in summary['history']:", '''        line = BettingLine(len(self.profiles))
        history = summary['history']
        board = [CARDS[card] for card in summary['board']]
        if self.fold_model is not None:
            self.observe_folds(history, board)
        for event in history:''')
    replace("        board = [CARDS[card] for card in summary['board']]\n        shown", '        shown')
    replace('    def act(self, state):', '''    def observe_folds(self, history, board):
        line = BettingLine(len(self.profiles))
        live = set(range(len(self.profiles)))
        texture_by_street = {}
        first = next((event['seat'] for event in history if event['action'] == 'small_blind'), None)
        if first is None:
            return
        for event in history:
            seat, action = event['seat'], event['action']
            street = STREETS[event['street']]
            if street and street == line.street and seat != self.seat and action in ('fold', 'call', 'raise'):
                stack = self.fold_start_stack - line.committed[seat]
                due = min(stack, line.level - line.bets[seat])
                if due > 0:
                    if street not in texture_by_street:
                        texture_by_street[street] = fold_texture(board[:street + 2])
                    opponents = [i for i in live if i != seat]
                    def remaining(i):
                        return self.fold_start_stack - line.committed[i]
                    last_to_act = all(remaining(i) <= 0 or (i - first) % len(self.profiles)
                                      <= (seat - first) % len(self.profiles) for i in opponents)
                    effective = min(stack, max((remaining(i) for i in opponents), default=0))
                    x = fold_x(street, due, line.pot, line.last_fraction, line.raise_count >= 2 or line.bets[seat] > 0,
                               len(live), last_to_act, effective, stack, *texture_by_street[street],
                               line.aggressor == self.seat, line.pre_aggressor == seat)
                    self.fold_model.observe(seat, x, action == 'fold')
            line.add(event, self.bb)
            if action == 'fold':
                live.discard(seat)

    def act(self, state):''')
    replace("                wager = river_sizing(rows, pot, candidates, self.profiles[opponents[0]], deadline)", '''                opponent = opponents[0]
                model_folds = None
                if self.fold_model is not None:
                    texture = fold_texture(board)
                    opponent_stack = stacks[opponent]
                    model_folds = {}
                    for wager in wagers:
                        hero_behind = stacks[seat] - wager
                        x = fold_x(3, wager, pot + wager, wager / max(self.bb, pot), False,
                                   2, hero_behind == 0, min(hero_behind, opponent_stack), opponent_stack,
                                   *texture, True, self.line.pre_aggressor == opponent)
                        model_folds[wager] = self.fold_model.predict(opponent, x)
                wager = river_sizing(rows, pot, candidates, self.profiles[opponent], deadline, model_folds)''')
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
