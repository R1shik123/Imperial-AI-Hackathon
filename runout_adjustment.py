"""Compare chip results on matched local deals, averaging some all-in runouts.

Run bench.py with --vs and --record, then pass its replay directory here.
This offline analysis needs all dealt hole cards, including folded cards.
"""

import argparse
from collections import Counter
from dataclasses import dataclass, field
from itertools import chain, combinations
import json
from math import sqrt
from pathlib import Path
from statistics import mean, stdev

from engine.cards import evaluate, to_int


@dataclass(frozen=True)
class StreetEnd:
    board: tuple
    live: tuple
    committed: tuple
    actors: int
    actions: int

    @property
    def locked(self):
        return len(self.live) >= 2 and self.actors <= 1


@dataclass
class Hand:
    hero: int
    button: int
    big_blind: int
    hole: tuple
    streets: dict
    awards: list

    @property
    def final(self):
        return self.streets[max(self.streets)]

    @property
    def raw(self):
        return (self.awards[self.hero] - self.final.committed[self.hero]) / self.big_blind

    def settled_at(self, cards):
        street = self.streets[max(count for count in self.streets if count <= cards)]
        return self.hero not in street.live or len(street.live) == 1

    def first_lock(self):
        return next((count for count, end in self.streets.items() if end.locked), None)


def read_hand(data, hero):
    starting = data['stacks']
    n = len(starting)
    if not (n >= 2 and 0 <= hero < n and 0 <= data['button'] < n and data['bb'] > 0):
        raise ValueError('invalid seat, button or blind in dealer log')
    live = {seat for seat, chips in enumerate(starting) if chips > 0}
    pockets = {int(seat): cards for seat, cards in data['hole'].items()}
    if pockets.keys() != live or any(len(cards) != 2 for cards in pockets.values()):
        raise ValueError('incomplete dealer log: every dealt pocket is required')
    hole = tuple(tuple(map(to_int, pockets.get(seat, ()))) for seat in range(n))
    final_board = tuple(map(to_int, data['board']))
    dealt = [*final_board, *chain.from_iterable(hole)]
    if len(set(dealt)) != len(dealt):
        raise ValueError('duplicate cards in dealer log')
    stacks, committed, bets, awards = starting.copy(), [0] * n, [0] * n, [0] * n
    board, streets, actions = (), {}, 0

    def save_street():
        streets[len(board)] = StreetEnd(board, tuple(sorted(live)), tuple(committed),
                                        sum(stacks[seat] > 0 for seat in live), actions)

    for kind, *event in data['events']:
        if kind == 'board':
            save_street()
            expected_length = len(board) + 1 if board else 3
            board = tuple(map(to_int, event[1]))
            if len(board) != expected_length or board != final_board[:expected_length]:
                raise ValueError('board events disagree with the recorded board')
            bets = [0] * n
            continue
        seat, value = event[:2]
        if not 0 <= seat < n:
            raise ValueError('invalid seat in event')
        if kind == 'win':
            awards[seat] += value
            continue
        if kind == 'post':
            change = value
        elif kind == 'refund':
            change = -value
        elif kind == 'act':
            if seat not in live or not stacks[seat]:
                raise ValueError('inactive seat acted')
            actions += 1
            amount = event[2]
            owed = min(stacks[seat], max(bets) - bets[seat])
            if value == 'raise' and amount > max(bets):
                change = amount - bets[seat]
            elif value == 'call' and amount == owed:
                change = amount
            elif value == ('fold' if owed else 'check'):
                change = 0
                if value == 'fold':
                    live.remove(seat)
            else:
                raise ValueError('action disagrees with street wagers')
        else:
            raise ValueError('unknown replay event')
        if not -bets[seat] <= change <= stacks[seat]:
            raise ValueError('wager or refund exceeds available chips')
        stacks[seat] -= change
        committed[seat] += change
        bets[seat] += change
    save_street()
    if (board != final_board or len(live) > 1 and len(board) != 5 or sum(awards) != sum(committed)
            or [stack + award for stack, award in zip(stacks, awards, strict=True)] != data['end']
            or not live or any(awards[seat] for seat in range(n) if seat not in live)):
        raise ValueError('recorded payouts or final board disagree with the action history')
    return Hand(hero, data['button'], data['bb'], hole, streets, awards)


def pot_layers(end, button):
    """Mirror Imperial's per-layer payouts, including its odd-chip order."""
    prior = 0
    seats = len(end.committed)
    for level in sorted({chips for chips in end.committed if chips > 0}):
        reaching = {seat for seat, chips in enumerate(end.committed) if chips >= level}
        eligible = reaching.intersection(end.live) or end.live
        yield (level - prior) * len(reaching), sorted(eligible, key=lambda seat: (seat - button - 1) % seats)
        prior = level


def award_for(scores, layers, hero):
    award = 0
    for chips, eligible in layers:
        best = max(scores[seat] for seat in eligible)
        winners = [seat for seat in eligible if scores[seat] == best]
        if hero in winners:
            share, odd = divmod(chips, len(winners))
            award += share + (winners.index(hero) < odd)
    return award


def expected_award(end, hole, button, hero):
    dead = set(end.board).union(chain.from_iterable(hole))
    deck = sorted(set(range(52)) - dead)
    layers = list(pot_layers(end, button))
    total = runouts = 0
    for tail in combinations(deck, 5 - len(end.board)):
        scores = {seat: evaluate(hole[seat] + end.board + tail) for seat in end.live}
        total += award_for(scores, layers, hero)
        runouts += 1
    return total / runouts


def adjust(hand, count):
    end = hand.streets[count]
    final = hand.final
    if (len(final.board) != 5 or end.live != final.live or end.committed != final.committed
            or end.actions != final.actions):
        raise ValueError('the all-in checkpoint must precede a complete runout without further betting')
    realized_scores = {seat: evaluate(hand.hole[seat] + final.board) for seat in end.live}
    layers = list(pot_layers(end, hand.button))
    if any(award_for(realized_scores, layers, seat) != hand.awards[seat] for seat in end.live):
        raise ValueError('showdown awards disagree with cards or odd-chip rules')
    return (expected_award(end, hand.hole, hand.button, hand.hero) - hand.awards[hand.hero]) / hand.big_blind


def adjust_pair(candidate, baseline, heads_up_turn, counts):
    corrections = []
    locks = []
    for label, hand in (('candidate', candidate), ('baseline', baseline)):
        lock = hand.first_lock()
        if (lock in (3, 4) and hand.hero in hand.streets[lock].live
                and (not heads_up_turn or lock == 4 and len(hand.streets[lock].live) == 2)):
            corrections.append(adjust(hand, lock))
            counts[label, lock, len(hand.streets[lock].live)] += 1
        else:
            corrections.append(0.0)
            lock = None
        locks.append(lock)
    c, b = locks
    independently = corrections[0] - corrections[1]
    # Condition on information available in both arms at the same street end.
    # A folded hero or a hero who already won cannot be affected by the runout.
    paired = 0.0
    if c is not None and c == b:
        paired = independently
    elif c is not None and baseline.settled_at(c):
        paired = corrections[0]
    elif b is not None and candidate.settled_at(b):
        paired = -corrections[1]
    raw = candidate.raw - baseline.raw
    counts['paired changes'] += abs(paired) > 1e-9
    counts['arm-adjusted changes'] += abs(independently) > 1e-9
    return raw, raw + independently, raw + paired


@dataclass
class Metric:
    n: int = 0
    average: float = 0.0
    squared_deviations: float = 0.0
    rounds: list = field(default_factory=list)

    def add(self, value):
        self.n += 1
        delta = value - self.average
        self.average += delta / self.n
        self.squared_deviations += delta * (value - self.average)

    def describe(self):
        sd = sqrt(self.squared_deviations / (self.n - 1)) if self.n > 1 else float('nan')
        se = stdev(self.rounds) / sqrt(len(self.rounds)) if len(self.rounds) > 1 else float('nan')
        return f'{mean(self.rounds):+.3f} bb/100, paired round SE {se:.3f}, hand delta SD {sd:.3f} BB'


def matched_replays(directory, labels):
    left, right = [{path.name: path for path in (directory / label).glob('*.json')} for label in labels]
    if not left or left.keys() != right.keys():
        raise ValueError(f'{directory}: expected matching local replay files in {labels}')
    for name in sorted(left):
        try:
            a, b = (json.loads(path.read_text(encoding='utf-8-sig')) for path in (left[name], right[name]))
            pairing_keys = {'seed', 'players', 'seat', 'hands'}
            if not (pairing_keys <= a.keys() and pairing_keys <= b.keys()):
                raise ValueError('expected complete local replays from bench.py --record')
            if any(a[key] != b[key] for key in ('seed', 'players', 'seat')):
                raise ValueError('candidate and baseline need the same seed, players and seat')
            if not a['hands'] or len(a['hands']) != len(b['hands']):
                raise ValueError('expected the same nonzero number of hands in each replay')
        except (KeyError, ValueError, OSError) as error:
            raise ValueError(f'{directory}/{name}: {error}') from error
        yield name, a, b


def report(directory, labels, heads_up_turn):
    counts = Counter()
    metrics = [Metric(), Metric(), Metric()]
    for name, left, right in matched_replays(directory, labels):
        totals = [0.0, 0.0, 0.0]
        for a, b in zip(left['hands'], right['hands'], strict=True):
            try:
                c, d = read_hand(a, left['seat']), read_hand(b, right['seat'])
                shared = min(len(c.final.board), len(d.final.board))
                if (a['n'], c.button, c.big_blind, c.hole, c.final.board[:shared]) != (
                        b['n'], d.button, d.big_blind, d.hole, d.final.board[:shared]):
                    raise ValueError('arms have different deals, blinds or seating')
                outcomes = adjust_pair(c, d, heads_up_turn, counts)
            except (IndexError, KeyError, TypeError, ValueError) as error:
                raise ValueError(f'{directory}/{name}, hand {a.get("n", "?")}: {error}') from error
            for i, value in enumerate(outcomes):
                totals[i] += value
                metrics[i].add(value)
        for metric, chips in zip(metrics, totals, strict=True):
            metric.rounds.append(chips * 100 / len(left['hands']))
    print(f'{directory} ({metrics[0].n:,} paired hands, {len(metrics[0].rounds)} rounds)')
    for label, metric in zip(('Raw', 'Arm-adjusted', 'Paired-adjusted'), metrics, strict=True):
        print(f'  {label:<16} {metric.describe()}')
    for (label, cards, seats), n in sorted((key, count) for key, count in counts.items() if isinstance(key, tuple)):
        print(f'  {label} {"flop" if cards == 3 else "turn"} all-ins, {seats}-way: {n}')
    print(f'  Pairs changed: {counts["paired changes"]} jointly, {counts["arm-adjusted changes"]} by arm')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', nargs='+', type=Path)
    parser.add_argument('--candidate', default='candidate', help='candidate directory name')
    parser.add_argument('--baseline', default='baseline', help='baseline directory name')
    parser.add_argument('--heads-up-turn', action='store_true', help='only adjust hands locked heads-up on the turn')
    args = parser.parse_args()
    for directory in args.directories:
        try:
            report(directory, (args.candidate, args.baseline), args.heads_up_turn)
        except ValueError as error:
            parser.error(str(error))


if __name__ == '__main__':
    main()
