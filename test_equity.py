"""Regression cases for the weighted range evaluator."""

from random import Random
import unittest
from unittest.mock import patch

import bot


class EquityTests(unittest.TestCase):
    def test_weighted_river_regressions(self):
        fixtures = (
            ('Jd Jh', 'As Kd 8c 5h 2d', 0.283805),
            ('Ks Qh', 'Ac Ad 7h 4c 2s', 0.136903),
            ('Qd Jh', 'Qs 8h 4d 3c 2h', 0.518058),
        )
        for hero, public, expected in fixtures:
            with self.subTest(hero=hero, board=public), patch.object(bot, 'perf_counter', return_value=0):
                hole = [bot.CARDS[c] for c in hero.split()]
                board = [bot.CARDS[c] for c in public.split()]
                equity, _ = bot.estimate_equity(hole, board, [(60, 1.5)], Random(1))
                self.assertAlmostEqual(equity, expected, places=5)

    def test_royal_flush_on_board_splits_the_pot(self):
        hole = [bot.CARDS[c] for c in ('2c', '3h')]
        board = [bot.CARDS[c] for c in ('As', 'Ks', 'Qs', 'Js', 'Ts')]
        with patch.object(bot, 'perf_counter', return_value=0):
            self.assertEqual(bot.estimate_equity(hole, board, [(60, 1.5)], Random(1)), (0.5, 0.0))
            self.assertEqual(bot.estimate_equity(hole, board, [(60, 1.5)] * 3, Random(1)), (0.25, 0.0))


if __name__ == '__main__':
    unittest.main()
