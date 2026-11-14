"""Regression checks for deadlines when the dealer thread wakes late."""

import io
import json
import queue
import unittest
from unittest.mock import patch

from engine.players import SubprocessPlayer


def action_line(request_id):
    return json.dumps({'type': 'action', 'id': request_id, 'action': 'check'}).encode() + b'\n'


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        self.player = SubprocessPlayer('bot.py', timeout_ms=10, bank_ms=25)
        self.player.lines = queue.Queue()
        self.player._send = lambda obj: True

    def test_reader_stamps_messages_and_eof(self):
        lines = queue.Queue()
        with patch('engine.players.time.perf_counter', side_effect=(10.0, 12.0)):
            self.player._reader(io.BytesIO(action_line(1)), lines)
        self.assertEqual(lines.get_nowait(), (action_line(1), 10.0))
        self.assertEqual(lines.get_nowait(), (None, 12.0))

    def test_late_message_times_out_and_leaves_player_running(self):
        self.player.lines.put((action_line(1), 100.011))
        with patch('engine.players.time.perf_counter', side_effect=(100.0, 100.001, 100.030)):
            self.assertIsNone(self.player.act({}))
        self.assertEqual(self.player.stats.timeouts, 1)
        self.assertAlmostEqual(self.player.stats.total_ms, 10.0)
        self.assertAlmostEqual(self.player.bank, 0.015)
        self.assertFalse(self.player.dead)

    def test_buffered_message_is_accepted_after_deadline(self):
        self.player.next_id = 1
        self.player.lines.put((action_line(1), 199.999))
        self.player.lines.put((action_line(2), 200.003))
        with patch('engine.players.time.perf_counter', side_effect=(200.0, 200.020, 200.025)):
            self.assertEqual(self.player.act({})['id'], 2)
        self.assertEqual(self.player.stats.timeouts, 0)
        self.assertAlmostEqual(self.player.stats.total_ms, 3.0)
        self.assertAlmostEqual(self.player.bank, 0.022)

    def test_end_of_output_is_reported_as_a_process_error(self):
        self.player.lines.put((None, 300.013))
        with patch('engine.players.time.perf_counter', side_effect=(300.0, 300.001, 300.020)):
            self.assertIsNone(self.player.act({}))
        self.assertTrue(self.player.dead)
        self.assertEqual(self.player.stats.errors, 1)
        self.assertEqual(self.player.stats.timeouts, 0)


if __name__ == '__main__':
    unittest.main()
