"""Regression tests for leading the turn after a heads-up flop raise."""

import unittest

from bot import CARDS, card_bits, check_after_counterraise, hand_rank, made_tier


class TurnPolicyTests(unittest.TestCase):
    def test_marginal_turn_leads_check_after_large_flop_raise(self):
        def move(street, seat, action, amount):
            return dict(street=street, seat=seat, action=action, amount=amount)

        history = [move('preflop', 0, 'small_blind', 10), move('preflop', 1, 'big_blind', 20),
                   move('preflop', 0, 'raise', 56), move('preflop', 1, 'call', 36),
                   move('flop', 0, 'raise', 68), move('flop', 1, 'raise', 275),
                   move('flop', 0, 'call', 207)]
        cases = (
            (('Ac', '4s'), ('Th', 'Ah', 'Tc', '3h'), False, 275, True),
            (('Ah', '8d'), ('Ad', '9s', '5c', 'Ts'), False, 275, True),
            (('Ah', 'Tc'), ('Ad', '9s', '5c', 'Ts'), False, 275, False),
            (('Ah', 'Kd'), ('Ad', '9s', '5c', 'Ts'), False, 275, False),
            (('Ac', '4h'), ('Th', 'Ah', 'Tc', '3h'), False, 275, False),
            (('Ah', '8d'), ('Ad', '9s', '5c', 'Ts'), True, 275, False),
            (('Ah', '8d'), ('Ad', '9s', '5c', 'Ts'), False, 136, False),
        )
        for hole, board, position, amount, expected in cases:
            with self.subTest(hole=hole, board=board, position=position, amount=amount):
                events = [dict(event) for event in history]
                events[-2]['amount'], events[-1]['amount'] = amount, amount - 68
                state = {'street': 'turn', 'seat': 0, 'to_call': 0, 'big_blind': 20,
                         'hole_cards': hole, 'stacks': [1669, 1669, 2000, 2000, 2000, 2000],
                         'history': events}
                cards = [CARDS[c] for c in board]
                public, private = card_bits(cards), card_bits(CARDS[c] for c in hole)
                rank = hand_rank(public | private)
                tier = made_tier(rank, -1, [card % 13 for card in cards])
                self.assertEqual(check_after_counterraise(state, 1, position, rank, tier, public, private), expected)
