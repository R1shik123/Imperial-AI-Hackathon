"""The river response tree only includes raises the dealer permits."""

from time import perf_counter
import unittest
from unittest.mock import patch

from bot import Agent


class RiverSizingTests(unittest.TestCase):
    def test_opening_bet_can_use_up_the_last_raise(self):
        state = {
            'seat': 0, 'button': 0, 'pot': 200, 'to_call': 0, 'stacks': [1900] * 6,
            'bets': [0] * 6, 'folded': [False, False, True, True, True, True],
            'legal_actions': ['check', 'raise'], 'min_raise_to': 20, 'max_raise_to': 1900,
            'hole_cards': ['Ac', 'As'], 'board': ['Ad', '6h', '2c', '7d', 'Js'],
            'street': 'river', 'hand_number': 1, 'big_blind': 20, 'history': [],
            'raises_this_street': 0,
        }
        agent = Agent()
        agent.on_table_start({'seat': 0, 'num_players': 6})
        for cap, can_face_raise in ((1, False), (2, True), (None, True)):
            with self.subTest(cap=cap), patch('bot.river_sizing', return_value=None) as sizing:
                agent.postflop(dict(state, raise_cap=cap), perf_counter() + 0.1)
                self.assertEqual(sizing.call_args.args[2], [(74, can_face_raise), (154, can_face_raise)])
