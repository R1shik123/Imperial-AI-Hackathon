"""Summarize recorded Imperial training rounds by decision context."""

import argparse
from collections import Counter, defaultdict
import json
from math import log
from pathlib import Path

from arena_training import BIG_BLIND as ARENA_BIG_BLIND
from research_modules.toolkit import pseudo_harmonic


RESPONSE_ACTIONS = ('fold', 'call', 'raise')
RIVER_SIZES = (0.25, 0.50, 1.0)


def add_action(totals, street, active, to_call, pot, action):
    price = ('large' if to_call * 2 >= pot else 'small') if to_call else 'free'
    totals[street, 'HU' if active == 2 else 'multiway', price][action] += 1


def replay_events(hand, hero, decisions, responses=None, river_calls=None):
    """Follow chip movements in local and Imperial replays, then check the payout."""
    start = hand['start_stacks'] if 'results' in hand else hand['stacks']
    stacks = start.copy()
    street, pot = 'preflop', 0
    bets = [0] * len(stacks)
    active = sum(stack > 0 for stack in stacks)
    line = []
    opened = None
    first_river_wager = None
    gains = 0
    for kind, *event in hand['events']:
        if kind == 'board':
            street = event[0]
            bets = [0] * len(bets)
        elif kind in ('post', 'refund'):
            seat, amount = event
            change = amount if kind == 'post' else -amount
            pot += change
            bets[seat] += change
            stacks[seat] -= change
        elif kind == 'act':
            seat, action, amount = event
            if opened is not None:
                # With two players and an opening river bet, the next action is the response.
                fraction, wager = opened
                if seat != hero and wager < stacks[seat]:
                    responses.append((seat, fraction, action))
                opened = None
            if seat == hero:
                to_call = min(max(bets) - bets[hero], stacks[hero])
                add_action(decisions, street, active, to_call, pot, action)
                line.append(f'{street} {action} {amount}' if amount else f'{street} {action}')
                if river_calls is not None and street == 'river':
                    if first_river_wager is None and to_call:
                        first_river_wager = (to_call / (pot + to_call), to_call, action)
                    elif first_river_wager is not None and first_river_wager[2] == 'call':
                        first_river_wager = (*first_river_wager[:2], 'continued')
            if action == 'fold':
                active -= 1
            elif action in ('raise', 'call'):
                if (responses is not None and street == 'river' and active == 2 and pot > 0
                        and action == 'raise' and not any(bets) and amount < stacks[seat]):
                    opened = amount / pot, amount
                change = amount - bets[seat] if action == 'raise' else amount
                bets[seat] += change
                pot += change
                stacks[seat] -= change
        elif kind == 'win':
            seat, amount, _ = event
            pot -= amount
            stacks[seat] += amount
            if seat == hero:
                gains += amount
    changes = [end - before for end, before in zip(stacks, start, strict=True)]
    consistent = changes == hand['results'] if 'results' in hand else stacks == hand['end']
    if pot != 0 or not consistent:
        raise ValueError('recorded actions and payouts disagree')
    visible = hand['board'] + [card for cards in hand['hole'].values() for card in cards]
    if len(visible) != len(set(visible)):
        raise ValueError('duplicate visible cards')
    if first_river_wager is not None:
        price, cost, action = first_river_wager
        band = 'above 30%' if price > 0.30 else 'up to 30%'
        totals = river_calls[band]
        totals['opportunities'] += 1
        if action == 'call':
            totals['calls'] += 1
            totals['payouts'] += gains > 0
            totals['net chips'] += gains - cost
    return changes[hero], (hero - hand['button']) % len(stacks), line


def forecast(context, prior):
    sample_size = context.total() + 8
    return [(context[action] + 8 * probability) / sample_size
            for action, probability in zip(RESPONSE_ACTIONS, prior, strict=True)]


def neighboring_sizes(fraction):
    low, middle, high = RIVER_SIZES
    if fraction <= low:
        return ((0, 1.0),)
    if fraction >= high:
        return ((2, 1.0),)
    index = int(fraction >= middle)
    weight = pseudo_harmonic(fraction, RIVER_SIZES[index], RIVER_SIZES[index + 1])
    return (index, weight), (index + 1, 1 - weight)


def size_band(fraction):
    return 'small' if fraction <= 1 / 3 else 'medium' if fraction <= 2 / 3 else 'large'


class RiverResponseScores:
    """Score alternatives on river responses predicted from earlier hands in the round."""

    sizes = ('small', 'medium', 'large')


    def __init__(self):
        self.outcomes = defaultdict(Counter)
        self.losses = {name: [0.0, 0.0] for name in ('pooled', 'seat only', 'size only', 'seat and size',
                                                   'seat and smooth size')}

    def new_round(self):
        self.pooled = Counter({'fold': 4, 'call': 3, 'raise': 1})
        self.seats = defaultdict(Counter)
        self.by_size = defaultdict(Counter)
        self.seat_sizes = defaultdict(Counter)
        self.smooth = defaultdict(Counter)

    def record(self, responses):
        for seat, fraction, action in responses:
            size = size_band(fraction)
            total = self.pooled.total()
            prior = [self.pooled[a] / total for a in RESPONSE_ACTIONS]
            by_size = forecast(self.by_size[size], prior)
            by_seat = forecast(self.seats[seat], prior)
            smooth = [0.0] * len(RESPONSE_ACTIONS)
            for index, weight in neighboring_sizes(fraction):
                for action_index, probability in enumerate(forecast(self.smooth[seat, index], by_seat)):
                    smooth[action_index] += weight * probability
            forecasts = (prior, by_seat, by_size, forecast(self.seat_sizes[seat, size], by_size), smooth)
            outcome = RESPONSE_ACTIONS.index(action)
            for prediction, loss in zip(forecasts, self.losses.values(), strict=True):
                loss[0] += sum((p - (i == outcome)) ** 2 for i, p in enumerate(prediction))
                loss[1] -= log(prediction[outcome])
            self.outcomes[size][action] += 1
        for seat, fraction, action in responses:
            size = size_band(fraction)
            self.pooled[action] += 1
            self.seats[seat][action] += 1
            self.by_size[size][action] += 1
            self.seat_sizes[seat, size][action] += 1
            for index, weight in neighboring_sizes(fraction):
                self.smooth[seat, index][action] += weight

    def report(self):
        print('\nOpponent responses to non-all-in heads-up river opening bets')
        total = sum(c.total() for c in self.outcomes.values())
        if not total:
            print('No qualifying response found.')
            return
        for size in self.sizes:
            print(size, {action: self.outcomes[size][action] for action in RESPONSE_ACTIONS})
        print(f'{total:,} observations | mean Brier and log loss (lower is better)')
        for name, (brier, log_loss) in self.losses.items():
            print(f'{name:<22} {brier / total:.4f}  {log_loss / total:.4f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rounds', nargs='+', type=Path, help='local, Arena, or Imperial replay JSON files or directories')
    parser.add_argument('--largest-losses', type=int, default=8)
    parser.add_argument('--largest-wins', type=int, default=0)
    parser.add_argument('--river-responses', action='store_true', help='score fold/call/raise predictions on full dealer replays')
    parser.add_argument('--river-calls', action='store_true', help='report actual first-wager terminal river call results')
    args = parser.parse_args()
    paths = sorted({file for path in args.rounds for file in (path.glob('*.json') if path.is_dir() else [path])})
    if not paths:
        parser.error('no round files found')
    if min(args.largest_losses, args.largest_wins) < 0:
        parser.error('review queue sizes must be nonnegative')
    decisions = defaultdict(Counter)
    results = defaultdict(lambda: [0, 0])
    losses = []
    wins = []
    health = Counter()
    health_hands = 0
    net_bb = 0.0
    response_scores = RiverResponseScores() if args.river_responses else None
    river_calls = defaultdict(Counter) if args.river_calls else None
    for path in paths:
        round_data = json.loads(path.read_text(encoding='utf-8-sig'))
        if 'completed' in round_data and 'bot_sha256' in round_data:
            health.update({key: round_data.get(key, 0) for key in ('timeouts', 'errors', 'bank_out', 'adjustments')})
            health_hands += round_data['completed']
            continue
        if 'match_id' in round_data:
            delta = round_data['chips']
            net_bb += delta / round_data.get('bb', ARENA_BIG_BLIND)
            position = -round_data['button'] % len(round_data['summary']['stacks'])  # logical hero seat is zero
            table_position = len(round_data['summary']['stacks']), position
            results[table_position][0] += delta
            results[table_position][1] += 1
            line = []
            for decision in round_data['decisions']:
                state, sent = decision['state'], decision['sent']
                action = sent['action']
                add_action(decisions, state['street'], state['folded'].count(False), state['to_call'], state['pot'], action)
                line.append(f"{state['street']} {action} {sent.get('amount', '')}".rstrip())
            if delta < 0:
                losses.append((delta, path, round_data['hand_number'], ' / '.join(line)))
            elif delta > 0 and args.largest_wins:
                wins.append((delta, path, round_data['hand_number'], ' / '.join(line)))
            continue
        hero = round_data['seat']
        round_stats = round_data.get('round', {})
        round_stats = round_stats.get('CANDIDATE', round_stats)
        counters = {key: round_stats[key] for key in ('timeouts', 'errors', 'bank_out', 'illegal') if key in round_stats}
        if counters:
            health.update(counters)
            health_hands += len(round_data['hands'])
        if response_scores is not None:
            response_scores.new_round()
        for hand in round_data['hands']:
            responses = [] if response_scores is not None else None
            try:
                delta, position, line = replay_events(hand, hero, decisions, responses, river_calls)
            except ValueError as exc:
                parser.error(f'{path}, hand {hand["n"]}: {exc}')
            if response_scores is not None:
                response_scores.record(responses)
            net_bb += delta / hand['bb']
            table_position = len(round_data['players']), position
            results[table_position][0] += delta
            results[table_position][1] += 1
            if delta < 0:
                losses.append((delta, path, hand['n'], ' / '.join(line)))
            elif delta > 0 and args.largest_wins:
                wins.append((delta, path, hand['n'], ' / '.join(line)))
    total_hands = sum(v[1] for v in results.values())
    if not total_hands:
        parser.error('the supplied files contain no completed hands')
    print('Seats | position clockwise from button | hands | chips')
    for (seats, position), (chips, hands) in sorted(results.items()):
        print(f'{seats:2} {position:2} {hands:8,d} {chips:+9,d}')
    print(f'Total: {total_hands:,} hands, {net_bb * 100 / total_hands:+.1f} bb/100')
    if health:
        print(f'Health counters from {health_hands:,} hands: {dict(health)}')
    print('\nHero actions by street, active seats and price (large = at least half the current pot)')
    for key, counts in sorted(decisions.items()):
        print(' / '.join(key), dict(sorted(counts.items())))
    for title, items, count in (('Largest losses', losses, args.largest_losses),
                                ('Largest wins', wins, args.largest_wins)):
        if count:
            print(f'\n{title} (review queue)')
            for delta, file, hand, line in sorted(items, reverse=items is wins)[:count]:
                print(f'{delta:+6d} chips | {file}, hand {hand} | {line}')
    if response_scores is not None:
        response_scores.report()
    if river_calls is not None:
        print('\nFirst faced river wager | opportunities | terminal calls | payouts | payout minus call')
        for band, totals in sorted(river_calls.items()):
            print(band, *(totals[key] for key in ('opportunities', 'calls', 'payouts', 'net chips')))


if __name__ == '__main__':
    main()
