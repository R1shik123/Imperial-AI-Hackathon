"""Regression coverage for recovery of local replay archives."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from replay_queue import load_replay


class ReplayQueueTests(unittest.TestCase):
    def test_invalid_archive_is_recovered_from_inbox(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            inbox = root / 'inbox'
            inbox.mkdir()
            archive = root / 'internal-replays'
            archive.mkdir()
            source = inbox / 'sparring-round.json'
            archived = archive / source.name
            payload = b'{"seed": 123, "hands": [{"n": 1}]}\n'
            source.write_bytes(payload)
            archived.write_text('{', encoding='utf-8')

            data, path = load_replay(root, {'source': 'internal', 'path': str(source)}, None)

            self.assertEqual(data, {'seed': 123, 'hands': [{'n': 1}]})
            self.assertEqual(path, archived)
            self.assertEqual(archived.read_bytes(), payload)
            self.assertEqual(source.read_bytes(), payload)
