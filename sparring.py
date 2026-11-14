"""Keep a local sparring table running and retain recent dealer replays."""

import argparse
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import sleep, time_ns

from bench import FIELDS, HERE, MAX_DECISION_MS, one


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bot', type=Path, default=Path(HERE) / 'bot.py')
    parser.add_argument('--output', type=Path, default=Path(HERE) / 'training-data' / 'sparring')
    parser.add_argument('--rounds', type=int, default=0, help='stop after this many rounds, or 0 to keep running')
    parser.add_argument('--hands', type=int, default=1000)
    parser.add_argument('--keep', type=int, default=32, help='number of full replays to keep in this session')
    parser.add_argument('--interval', type=float, default=8, help='seconds between rounds')
    parser.add_argument('--timeout', type=float, default=10.0, help='ms per decision (default strict 10)')
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error('use Python 3.12 to match the ladder')
    if not (1 <= args.hands <= 1000 and args.rounds >= 0 and args.keep >= 1 and args.interval >= 0
            and 0 < args.timeout <= MAX_DECISION_MS):
        parser.error('use 1–1,000 hands, nonnegative rounds and interval, at least one replay and a timeout up to 25 ms')
    if not args.bot.is_file():
        parser.error(f'bot file not found: {args.bot}')
    if not (Path(HERE) / 'training-data' / 'lucas_bot.py').is_file():
        parser.error('set up the Lucas sparring bot as described in TRAINING.md')

    started = datetime.now(timezone.utc)
    session = args.output.resolve() / started.strftime('%Y%m%dT%H%M%S%fZ')
    sources, replays = session / 'bots', session / 'replays'
    sources.mkdir(parents=True)
    stop = session / 'stop'
    print(f'Sparring logs: {session}. Create {stop.name} in that folder to stop after the current round.', flush=True)
    fields = (('mixed', 6), ('mixed', 7), ('mixed', 8), ('tight', 6), ('tight', 7), ('tight', 8))
    first_seed = time_ns()
    recent = deque()
    played = 0
    attempt = 0
    with (session / 'results.jsonl').open('a', encoding='utf-8') as results:
        while not stop.exists() and (not args.rounds or attempt < args.rounds):
            seed = first_seed + attempt
            attempt += 1
            field, seats = fields[played % len(fields)]
            round_info = {'seed': seed, 'field': field, 'seats': seats}
            try:
                content = args.bot.read_bytes()
                if not content or len(content) > 200 * 1024:
                    raise ValueError('the bot must be between 1 byte and 200 KB')
                digest = sha256(content).hexdigest()
                snapshot = sources / f'{digest}.py'
                if not snapshot.is_file():
                    compile(content, str(args.bot), 'exec')
                    snapshot.write_bytes(content)
                lineup = [str(Path(HERE) / name) for name in FIELDS[field][:seats - 1]]
                round_info.update(bot_sha256=digest)
                print(f'Starting {seats}-seat {field} round, seed {seed}, bot {digest[:12]}', flush=True)
                table = one((str(snapshot), seed, args.hands, args.timeout, lineup, 2000.0, replays))
                recent.append(replays / f'{seed}.json')
                if len(recent) > args.keep:
                    recent.popleft().unlink(missing_ok=True)
                round_info['stats'] = table['CANDIDATE']
                played += 1
            except (OSError, RuntimeError, SyntaxError, ValueError) as exc:
                round_info['error'] = str(exc)
            results.write(json.dumps(round_info) + '\n')
            results.flush()
            print(json.dumps(round_info), flush=True)
            if (not args.rounds or attempt < args.rounds) and not stop.exists():
                sleep(max(5, args.interval) if 'error' in round_info else args.interval)


if __name__ == '__main__':
    main()
