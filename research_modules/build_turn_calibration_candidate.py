"""Build a heads-up turn candidate with separate overbet and raise calibration."""

import argparse
from pathlib import Path


def candidate_source(source):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    replace('        self.late = [[0, 0, 0]', '''        self.turn_reveals = [[0, 0, 0] for _ in range(2)]  # wagers, reveals, strong holdings
        self.late = [[0, 0, 0]''')
    replace('        self.bets = [0] * seats\n        self.cutoff', '''        self.bets = [0] * seats
        self.flop_bettors = set()
        self.turn_context = None
        self.cutoff''')
    replace('            self.aggressor = None\n            self.size = 1', '''            self.aggressor = None
            self.turn_context = None
            self.size = 1''')
    replace('            self.size = size_bucket(size, max(bb, self.pot + due))', '''            reference = max(bb, self.pot + due)
            self.size = size_bucket(size, reference)
            if street == 1:
                self.flop_bettors.add(seat)
            elif street == 2:
                self.turn_context = None
                if old_raises and size * 2 >= reference:
                    self.turn_context = 1
                elif not old_raises and size >= reference and seat in self.flop_bettors:
                    self.turn_context = 0''')
    replace('def joint_equity(hole, board, ranges, rng, deadline, trials):', '''def turn_strength(profile, peers, context):
    """Shrink a read from shown holdings toward the rest of this table."""
    _, pool_shows, pool_strong = map(sum, zip(*(p.turn_reveals[context] for p in peers)))
    prior = (0.61, 0.70)[context]
    table_rate = posterior(pool_strong, pool_shows, prior, 24)
    bets, shows, strong = profile.turn_reveals[context]
    rate = posterior(strong, shows, table_rate, 8)
    # Showdowns select for value. Treat the observation as partial evidence.
    coverage = (shows + 3) / (bets + 8)
    return max(0.35, min(0.84, prior + min(0.7, coverage) * (rate - prior)))


def joint_equity(hole, board, ranges, rng, deadline, trials, strong_target=None):''')
    replace('    observed = 0\n    sample = rng.sample', '''    observed = 0
    groups = [[0.0, 0.0, 0], [0.0, 0.0, 0]] if strong_target is not None else None
    sample = rng.sample''')
    replace('            if needed and force and quality < 0.60:', '''            strong = quality >= 0.57
            if needed and force and quality < 0.60:''')
    replace('        numerator += scale * expected_share(hand_rank(runout | hole_mask), opponents)', '''        share = expected_share(hand_rank(runout | hole_mask), opponents)
        result = scale * share
        if groups is not None:
            group = groups[int(strong)]
            group[0] += result
            group[1] += scale
            group[2] += 1
        numerator += result''')
    replace('    return blend * (numerator / denominator if denominator else prior) + (1 - blend) * prior', '''    estimate = numerator / denominator if denominator else prior
    if groups is not None and min(group[2] for group in groups) >= 4:
        weak, strong = (total / mass for total, mass, _ in groups)
        contextual = weak + (strong - weak) * strong_target
        # Bound the response to a sparse, selected showdown signal.
        estimate += max(-0.16, min(0.09, 0.78 * (contextual - estimate)))
    return blend * estimate + (1 - blend) * prior''')
    replace('        self.bb = 20', '        self.bb = 20\n        self.seat = None')
    replace("        self.policy_rng.seed(91 + info['seat'])", "        self.seat = info['seat']\n        self.policy_rng.seed(91 + self.seat)")
    replace('        late = set()\n        active', '        late = set()\n        turn_contexts = set()\n        active')
    replace('''                if street >= 2 and action == 'raise':
                    late.add((seat, street))''', '''                if street >= 2 and action == 'raise':
                    late.add((seat, street))
                    if street == 2 and active == 2 and seat != self.seat and line.turn_context is not None:
                        turn_contexts.add((seat, line.turn_context))''')
    replace('        for seat, street in late:', '''        for seat, context in turn_contexts:
            totals = self.profiles[seat].turn_reveals[context]
            totals[0] += 1
            if str(seat) in shown:
                turn = board[:4]
                private = [CARDS[card] for card in shown[str(seat)]]
                tier = made_tier(hand_rank(card_bits(turn + private)), -1, [card % 13 for card in turn])
                totals[1] += 1
                totals[2] += tier >= 0.57
        for seat, street in late:''')
    replace('            equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials)', '''            target = None
            context = self.line.turn_context
            if (street == 2 and context is not None and call >= 10 * self.bb and len(opponents) == 1
                    and self.line.aggressor == opponents[0]):
                bettor = opponents[0]
                peers = [profile for i, profile in enumerate(self.profiles) if i not in (bettor, seat)]
                target = turn_strength(self.profiles[bettor], peers, context)
            equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials, target)''')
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
