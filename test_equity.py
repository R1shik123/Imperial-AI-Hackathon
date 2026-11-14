"""Regression cases for showdown shares and blockers."""

from random import Random
import unittest
from unittest.mock import patch

import bot
from engine.cards import evaluate, to_int


class EquityTests(unittest.TestCase):
    def test_weighted_river_regressions(self):
        fixtures = (
            ('Jd Jh', 'As Kd 8c 5h 2d'),
            ('Ks Qh', 'Ac Ad 7h 4c 2s'),
            ('Qd Jh', 'Qs 8h 4d 3c 2h'),
        )
        for hero, public in fixtures:
            with self.subTest(hero=hero, board=public), patch.object(bot, 'perf_counter', return_value=0):
                hole = [bot.CARDS[c] for c in hero.split()]
                board = [bot.CARDS[c] for c in public.split()]
                rows = bot.river_range(hole, board, (60, 1.4), Random(1), 1)
                self.assertEqual(len(rows), 990)
                self.assertTrue(all(weight > 0 for _, _, weight in rows))
                equity = sum(share * weight for share, _, weight in rows) / sum(row[2] for row in rows)
                self.assertGreater(equity, 0)
                self.assertLess(equity, 1)

    def test_river_scores_match_reference(self):
        with patch.object(bot, 'perf_counter', return_value=0):
            hole_text = ['Jd', 'Jh']
            board_text = ['As', 'Kd', '8c', '5h', '2d']
            hole, board = [[bot.CARDS[c] for c in cards] for cards in (hole_text, board_text)]
            rows = bot.river_range(hole, board, (0, 0), Random(1), 1)
            hero_rank = evaluate([to_int(c) for c in hole_text + board_text])
            board_cards = [to_int(c) for c in board_text]
            blocked = board_cards + [to_int(c) for c in hole_text]
            deck = [card for card in range(52) if card not in blocked]
            expected = [bot.expected_share(hero_rank, [evaluate(board_cards + [a, b])])
                        for i, a in enumerate(deck) for b in deck[i + 1:]]
            self.assertEqual(sorted(row[0] for row in rows), sorted(expected))

    def test_royal_flush_on_board_splits_the_pot(self):
        hole = [bot.CARDS[c] for c in ('2c', '3h')]
        board = [bot.CARDS[c] for c in ('As', 'Ks', 'Qs', 'Js', 'Ts')]
        with patch.object(bot, 'perf_counter', return_value=0):
            rows = bot.river_range(hole, board, (60, 1.4), Random(1), 1)
            self.assertTrue(all(share == 0.5 for share, _, _ in rows))
            self.assertEqual(bot.joint_equity(hole, board, [(60, 1.4)] * 3, Random(1), 1, 30), 0.25)


if __name__ == '__main__':
    unittest.main()
