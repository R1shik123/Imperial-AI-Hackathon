"""Regression for the shorter tables observed in the ladder."""

from random import Random
import unittest

from bot import Profile, choose_preflop


class PreflopPositionTests(unittest.TestCase):
    def test_late_position_ranges_follow_the_button_at_six_seats(self):
        for seats in (6, 7, 8):
            profiles = [Profile() for _ in range(seats)]
            for relative_seat, cards in ((0, ['Jc', '7c']), (-1, ['Kd', '8d']), (1, ['Td', '9c'])):
                seat = relative_seat % seats
                with self.subTest(seats=seats, relative_seat=relative_seat):
                    state = {
                        'seat': seat, 'button': 0, 'hole_cards': cards,
                        'stacks': [2000, 1990, 1980] + [2000] * (seats - 3),
                        'bets': [0, 10, 20] + [0] * (seats - 3),
                        'folded': [i not in {0, 1, 2, seat} for i in range(seats)],
                        'big_blind': 20, 'pot': 30, 'to_call': 10 if seat == 1 else 20,
                        'legal_actions': ['fold', 'call', 'raise'],
                        'min_raise_to': 40, 'max_raise_to': 2000, 'history': [],
                    }
                    self.assertEqual(choose_preflop(state, profiles, Random(2))['action'], 'raise')
