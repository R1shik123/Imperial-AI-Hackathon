"""Exercise exact runouts with folded cards, a refund and odd-chip payouts."""

import unittest

from engine.cards import to_int
from runout_adjustment import StreetEnd, adjust, award_for, pot_layers, read_hand


class RunoutAdjustmentTests(unittest.TestCase):
    def test_turn_lock_excludes_folded_cards_but_keeps_real_river(self):
        flop = ['2c', '4h', '7s']
        turn = flop + ['Th']
        river = turn + ['Ks']
        replay = {
            'button': 0, 'bb': 20, 'stacks': [200, 200, 221],
            'hole': {'0': ['Kh', 'Qd'], '1': ['As', 'Ad'], '2': ['Kc', 'Kd']},
            'board': river, 'end': [160, 0, 461],
            'events': [
                ['post', 1, 10], ['post', 2, 20],
                ['act', 0, 'raise', 40], ['act', 1, 'call', 30], ['act', 2, 'call', 20],
                ['board', 'flop', flop],
                ['act', 1, 'check', 0], ['act', 2, 'check', 0], ['act', 0, 'check', 0],
                ['board', 'turn', turn],
                ['act', 1, 'check', 0], ['act', 2, 'raise', 181],
                ['act', 0, 'fold', 0], ['act', 1, 'call', 160],
                ['refund', 2, 21], ['board', 'river', river], ['win', 2, 440, 'Three of a Kind'],
            ],
        }
        hand = read_hand(replay, 1)
        self.assertEqual(hand.first_lock(), 4)
        self.assertEqual(hand.streets[4].committed, (40, 200, 200))
        self.assertAlmostEqual(adjust(hand, 4), 440 * 41 / (42 * 20))
        replay['hole'].pop('0')
        with self.assertRaisesRegex(ValueError, 'every dealt pocket'):
            read_hand(replay, 1)

    def test_odd_chip_per_contribution_layer_left_of_button(self):
        board = tuple(map(to_int, ('As', 'Ks', 'Qs', 'Js', 'Ts')))
        end = StreetEnd(board, (0, 1, 2), (150, 230, 230, 11), 1, 7)
        layers = list(pot_layers(end, button=2))
        tied = dict.fromkeys(end.live, (8, 12))
        self.assertEqual([award_for(tied, layers, seat) for seat in end.live], [154, 234, 233])


if __name__ == '__main__':
    unittest.main()
