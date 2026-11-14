"""Run repeatable benchmarks with the official Imperial starter kit."""

import argparse
import importlib.util
import random
import statistics
import sys
from pathlib import Path

from bot import CARDS, STARTING, card_bits, hand_rank


LINEUPS = {
    'mixed': ('tight', 'loose', 'maniac', 'nit', 'station', 'balanced', 'balanced'),
    'tough': ('tight', 'tight', 'nit', 'balanced', 'balanced', 'balanced', 'balanced'),
    'wild': ('maniac', 'maniac', 'loose', 'loose', 'station', 'station', 'balanced'),
}


class Opponent:
    """Simple deterministic-per-seed opponents with distinct betting incentives."""

    def __init__(self, style, seed):
        self.style = style
        self.rng = random.Random(seed)

    def start_table(self, seat, info):
        pass

    def hand_end(self, summary):
        pass

    def act(self, state):
        style, roll = self.style, self.rng.random()
        seat, button = state['seat'], state['button']
        call, pot, blind = state['to_call'], state['pot'], state['big_blind']
        raises = state['raises_this_street']
        low, high = state['min_raise_to'], state['max_raise_to']
        hole = [CARDS[card] for card in state['hole_cards']]
        board = [CARDS[card] for card in state['board']]
        own_bet = state['bets'][seat]
        if style == 'station':
            return {'action': 'call' if call else 'check'}
        if not board:
            score = STARTING[hole[0]][hole[1]]
            position = (seat - button - 3) % len(state['stacks'])
            late = position in (len(state['stacks']) - 3, len(state['stacks']) - 4)
            opening = {'nit': 60, 'tight': 49, 'balanced': 45, 'loose': 34, 'maniac': 32}[style]
            opening -= 10 * late
            price = (call + own_bet) / blind
            raise_score = (opening if raises == 0 else
                           78 + min(20, 4 * (raises - 1)) - 10 * (style in ('loose', 'maniac')))
            if low is not None and (score >= raise_score or
                                    (style == 'maniac' and roll < (0.25 if raises < 2 else 0.07))):
                size = high if style == 'maniac' and roll < 0.045 else max(3 * blind, 3.2 * price * blind)
                return {'action': 'raise', 'amount': int(max(low, min(high, size)))}
            call_score = (opening - 5 if raises == 0 else
                          opening + 8 + min(39, price * 1.5) + 5 * (raises > 1))
            if not call or score >= call_score:
                return {'action': 'call' if call else 'check'}
            return {'action': 'fold'}

        score = hand_rank(card_bits(hole + board))
        category = score >> 20
        ranks = [card % 13 for card in board]
        hole_ranks = {card % 13 for card in hole}
        own_pair = bool(hole_ranks.intersection(ranks)) or len(hole_ranks) == 1
        top_pair = own_pair and (score >> 16 & 15) > max(ranks)
        strong = category >= 2 and (own_pair or category >= 4)
        if len(board) == 5 and score <= hand_rank(card_bits(board)):
            strong = False
        value = strong or (category == 1 and top_pair and raises < 2)
        bluff_chance = {'nit': 0.01, 'tight': 0.07, 'balanced': 0.15, 'loose': 0.19, 'maniac': 0.48}[style]
        if low is not None and (
            (value and (not call or (category >= 3 and roll < 0.62)))
            or (not value and raises < 2 and roll < bluff_chance / (1 + raises * 2))
        ):
            size = (0.9 if strong else 0.64) * (pot + call)
            if style == 'maniac' and roll < 0.065:
                size = high
            return {'action': 'raise', 'amount': int(max(low, min(high, own_bet + call + size)))}
        if not call:
            return {'action': 'check'}
        if strong or (category == 1 and top_pair and call < pot * 0.9):
            return {'action': 'call'}
        if own_pair and call < pot * (0.47 if style in ('loose', 'maniac') else 0.24):
            return {'action': 'call'}
        return {'action': 'fold'}


def check_evaluator(official_cards):
    rng = random.Random(8814)
    deck = list(CARDS)
    expected = []
    actual = []
    for size in (5, 6, 7):
        for _ in range(5000):
            cards = rng.sample(deck, size)
            expected.append(official_cards.evaluate([official_cards.to_int(card) for card in cards]))
            actual.append(hand_rank(card_bits([CARDS[card] for card in cards])))
    ordered = sorted(zip(expected, actual))
    for (official_a, ours_a), (official_b, ours_b) in zip(ordered, ordered[1:]):
        if (official_a == official_b and ours_a != ours_b) or (official_a < official_b and ours_a >= ours_b):
            raise AssertionError((official_a, ours_a, official_b, ours_b))
    print('Hand rankings match the official engine across 15,000 random deals.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit', type=Path, help='folder containing the unzipped official starter kit')
    parser.add_argument('--bot', type=Path, default=Path(__file__).with_name('bot.py'))
    parser.add_argument('--rounds', type=int, default=12)
    parser.add_argument('--hands', type=int, default=1000)
    parser.add_argument('--seats', type=int, choices=(7, 8), default=8)
    parser.add_argument('--seed', type=int, default=37601)
    parser.add_argument('--betting', choices=('no_limit', 'pot_limit', 'fixed_limit'), default='no_limit')
    parser.add_argument('--lineup', choices=tuple(LINEUPS), action='append')
    parser.add_argument('--subprocess', action='store_true', help='apply the official 10 ms decision and 10 s bank limits')
    args = parser.parse_args()
    if not (args.kit / 'engine' / 'game.py').is_file():
        parser.error('the kit folder must contain engine/game.py')
    if args.rounds < 1 or args.hands < 1:
        parser.error('rounds and hands must be positive')
    sys.path.insert(0, str(args.kit.resolve()))
    from engine import FixedHandsTable, cards
    from engine.players import LocalPlayer, SubprocessPlayer

    if not args.subprocess:
        spec = importlib.util.spec_from_file_location('candidate', args.bot)
        candidate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(candidate)

    check_evaluator(cards)
    for lineup in args.lineup or LINEUPS:
        scores, timeouts, errors, bank_out, worst, maximum = [], 0, 0, 0, 0.0, 0.0
        rng = random.Random(args.seed)
        for round_number in range(args.rounds):
            seat = round_number % args.seats
            styles = list(LINEUPS[lineup])
            rng.shuffle(styles)
            players = [Opponent(style, rng.randrange(2**32)) for style in styles[:args.seats - 1]]
            if args.subprocess:
                player = SubprocessPlayer(args.bot, timeout_ms=10, bank_ms=10000)
            else:
                player = LocalPlayer(candidate.Agent)
            players.insert(seat, player)
            try:
                result = FixedHandsTable(players, config={'betting': args.betting},
                                         hands=args.hands, seed=rng.randrange(2**32)).play()
            finally:
                player.close()
            if getattr(player, 'load_error', None):
                raise RuntimeError(player.load_error)
            scores.append(result['chips'][seat] * 5 / args.hands)
            timeouts += player.stats.timeouts
            errors += player.stats.errors
            bank_out += player.stats.bank_out
            worst = max(worst, player.stats.total_ms / 1000)
            maximum = max(maximum, player.stats.max_ms)
            for error in player.stats.error_samples:
                print(error, file=sys.stderr)
        stderr = statistics.stdev(scores) / len(scores)**0.5 if len(scores) > 1 else 0
        print(f'{lineup:5s} {args.rounds * args.hands:6,d} hands  {statistics.mean(scores):+7.1f} bb/100  '
              f'(round SE {stderr:.1f})  {timeouts} timeouts / {errors} errors / {bank_out} bank out  '
              f'worst {worst:.2f}s/round, peak {maximum:.2f} ms', flush=True)


if __name__ == '__main__':
    main()
