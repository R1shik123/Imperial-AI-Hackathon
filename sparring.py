"""Keep a local sparring table running and retain recent dealer replays."""

import argparse
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
import json
from os import fsync, link
from pathlib import Path
from shutil import copyfileobj
import sys
from tempfile import NamedTemporaryFile
from time import monotonic, sleep, time_ns

from bench import FIELDS, FIELD_SIZES, HERE, MAX_DECISION_MS, OPPONENT_DEPENDENCIES, one


INBOX_INTERVAL = 300
INBOX_LIMIT = 12
ROTATION = ('finalists', 'exploiters', 'adaptive', 'mixed', 'pressure', 'tight')


def publish_replay(replay, inbox, session_name):
    """Expose a complete replay under an independent name for the reviewer."""
    if sum(1 for _ in inbox.glob('sparring-*.json')) >= INBOX_LIMIT:
        return None
    destination = inbox / f'sparring-{session_name}-{replay.name}'
    try:
        link(replay, destination)
    except OSError as exc:
        if isinstance(exc, FileExistsError):
            raise
        # Separate volumes or filesystems that do not support hardlinks.
        temporary = None
        try:
            with NamedTemporaryFile(dir=inbox, prefix='.sparring-', suffix='.tmp', delete=False) as pending:
                temporary = Path(pending.name)
                with replay.open('rb') as source:
                    copyfileobj(source, pending)
                pending.flush()
                fsync(pending.fileno())
            temporary.replace(destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return destination.name


def select_bot(args, round_info):
    if args.candidate_file is None:
        return args.bot
    try:
        candidate = args.candidate_file.read_text(encoding='utf-8-sig').strip()
        if candidate:
            path = Path(HERE) / candidate
            if path.is_file():
                return path
            round_info['candidate_error'] = f'Missing candidate {path.name}. Used the default bot.'
    except FileNotFoundError:
        pass
    except OSError as exc:
        round_info['candidate_error'] = f'Could not open candidate file ({exc}). Used the default bot.'
    return args.bot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bot', type=Path, default=Path(HERE) / 'bot.py')
    parser.add_argument('--candidate-file', type=Path,
                        help='optional text file naming a development bot to use at the next round')
    parser.add_argument('--output', type=Path, default=Path(HERE) / 'training-data' / 'sparring')
    parser.add_argument('--inbox', type=Path, help='send a full replay for review at most every 5 minutes')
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
    opponents = {name for field in ROTATION for name in FIELDS[field]}
    assets = opponents | {dep for name in opponents for dep in OPPONENT_DEPENDENCIES.get(name, ())}
    for name in sorted(assets):
        if not Path(HERE, name).is_file():
            parser.error(f'sparring opponent file not found: {name}')
    lineups = {field: [str(Path(HERE, name)) for name in FIELDS[field]] for field in ROTATION}
    inbox = args.inbox.resolve() if args.inbox else None
    if inbox is not None:
        try:
            inbox.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            parser.error(f'cannot open the replay inbox: {exc}')

    started = datetime.now(timezone.utc)
    session = args.output.resolve() / started.strftime('%Y%m%dT%H%M%S%fZ')
    sources, replays = session / 'bots', session / 'replays'
    sources.mkdir(parents=True)
    stop = session / 'stop'
    print(f'Sparring logs: {session}. Create {stop.name} in that folder to stop after the current round.', flush=True)
    if inbox is not None:
        print(f'Replay inbox: {inbox} (up to {INBOX_LIMIT} pending reviews).', flush=True)
    fields = tuple((field, seats) for seats in (6, 7, 8) for field in ROTATION
                   if field not in FIELD_SIZES or seats in FIELD_SIZES[field])
    first_seed = time_ns()
    recent = deque()
    overdue = deque()
    played = 0
    attempt = 0
    queued = 0
    next_handoff = monotonic()
    with (session / 'results.jsonl').open('a', encoding='utf-8') as results:
        while not stop.exists() and (not args.rounds or attempt < args.rounds):
            seed = first_seed + attempt
            attempt += 1
            field, seats = fields[played % len(fields)]
            round_info = {'seed': seed, 'field': field, 'seats': seats}
            try:
                bot = select_bot(args, round_info)
                content = bot.read_bytes()
                if not content or len(content) > 200 * 1024:
                    raise ValueError('the bot must be between 1 byte and 200 KB')
                digest = sha256(content).hexdigest()
                snapshot = sources / f'{digest}.py'
                if not snapshot.is_file():
                    compile(content, str(bot), 'exec')
                    snapshot.write_bytes(content)
                lineup = lineups[field][:seats - 1]
                round_info.update(bot_sha256=digest)
                print(f'Starting {seats}-seat {field} round, seed {seed}, bot {digest[:12]} ({bot.name})', flush=True)
                table = one((str(snapshot), seed, args.hands, args.timeout, lineup, 2000.0, replays))
                round_info['stats'] = table['CANDIDATE']
                round_info['evaluators'] = {name: stats['evaluator'] for name, stats in table.items()
                                            if 'evaluator' in stats}
                played += 1
                replay = replays / f'{seed}.json'
                recent.append(replay)
                if inbox is not None:
                    target = fields[queued % len(fields)]
                    if table['CANDIDATE']['hands'] != 1000:
                        handoff = {'status': 'short_round'}
                    elif monotonic() < next_handoff:
                        handoff = {'status': 'cooldown'}
                    elif (field, seats) != target:
                        handoff = {'status': 'waiting_for_lineup', 'field': target[0], 'seats': target[1]}
                    else:
                        try:
                            name = publish_replay(replay, inbox, session.name)
                        except OSError as exc:
                            handoff = {'status': 'error', 'error': str(exc)}
                        else:
                            if name is None:
                                handoff = {'status': 'full', 'limit': INBOX_LIMIT}
                            else:
                                handoff = {'status': 'published', 'name': name}
                                queued += 1
                                next_handoff = monotonic() + INBOX_INTERVAL
                    round_info['inbox'] = handoff
                while len(recent) > args.keep:
                    overdue.append(recent.popleft())
                for _ in range(len(overdue)):
                    expired = overdue.popleft()
                    try:
                        expired.unlink(missing_ok=True)
                    except OSError as exc:
                        overdue.append(expired)
                        round_info['retention_error'] = str(exc)
            except (OSError, RuntimeError, SyntaxError, ValueError) as exc:
                round_info['error'] = str(exc)
            results.write(json.dumps(round_info) + '\n')
            results.flush()
            print(json.dumps(round_info), flush=True)
            if (not args.rounds or attempt < args.rounds) and not stop.exists():
                sleep(max(5, args.interval) if 'error' in round_info else args.interval)


if __name__ == '__main__':
    main()
