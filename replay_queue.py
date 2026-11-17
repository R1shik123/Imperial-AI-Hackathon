"""Poll Imperial's completed rounds and review them alongside local sparring."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from shutil import copyfileobj
import sqlite3
from tempfile import NamedTemporaryFile
from time import monotonic, sleep, time, time_ns
from urllib.parse import urlencode

from fetch_hands import ReplayRequestError, get, save_round
from replay_credentials import replay_token, save_token
from replay_report import render_summary, summarize_round


SITE = 'https://imperialaihack.com'
POLL_SECONDS = 300
MIN_LADDER_VERSION = 4
REVIEW_ORDER = ('ladder', 'internal', 'ladder', 'internal', 'ladder')
LADDER_GRACE_SECONDS = 3 * POLL_SECONDS
ROOT = Path(__file__).resolve().parent


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_markdown(path, text):
    pending = path.with_suffix('.md.tmp')
    pending.write_text(text, encoding='utf-8')
    pending.replace(path)


def open_queue(root):
    root.mkdir(parents=True, exist_ok=True)
    for name in ('inbox', 'reports', 'internal-replays'):
        (root / name).mkdir(exist_ok=True)
    db = sqlite3.connect(root / 'queue.sqlite3', timeout=3)
    db.row_factory = sqlite3.Row
    db.execute('''
        CREATE TABLE IF NOT EXISTS rounds (
            seq INTEGER PRIMARY KEY, replay_key TEXT UNIQUE NOT NULL, source TEXT NOT NULL,
            path TEXT NOT NULL, bb100 REAL NOT NULL, metadata TEXT,
            done INTEGER, balanced INTEGER NOT NULL DEFAULT 0, summary TEXT,
            retry_after REAL NOT NULL DEFAULT 0, error TEXT
        )''')
    db.execute('''CREATE TABLE IF NOT EXISTS review_window (
        id INTEGER PRIMARY KEY CHECK (id=1), last_ladder REAL NOT NULL, after_review_ns INTEGER NOT NULL
    )''')
    db.execute('INSERT OR IGNORE INTO review_window VALUES (1, 0, 0)')
    db.commit()
    return db


def ladder_path(hands, ref):
    if not re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_-]+', ref):
        raise ValueError('Unexpected Imperial round reference')
    return hands / (ref.replace('/', '_') + '.json')


def queue_ladder(db, hands, rows):
    before = db.execute("SELECT COUNT(*) FROM rounds WHERE source='ladder'").fetchone()[0]
    for row in rows:
        if (row.get('version') or 0) < MIN_LADDER_VERSION or (row.get('hands') or 0) <= 0:
            continue
        ref = row['ref']
        db.execute('''
            INSERT INTO rounds (replay_key, source, path, bb100, metadata) VALUES (?, 'ladder', ?, ?, ?)
            ON CONFLICT(replay_key) DO UPDATE SET bb100=excluded.bb100, metadata=excluded.metadata
            WHERE rounds.done IS NULL AND rounds.metadata IS NOT excluded.metadata
        ''', ('ladder/' + ref, str(ladder_path(hands, ref)), row['bb100'], json.dumps(row, sort_keys=True)))
    if before != db.execute("SELECT COUNT(*) FROM rounds WHERE source='ladder'").fetchone()[0]:
        previous = db.execute('SELECT last_ladder FROM review_window').fetchone()[0]
        if previous and time() - previous > LADDER_GRACE_SECONDS:
            db.execute('UPDATE review_window SET after_review_ns=?', (time_ns(),))
        db.execute('UPDATE review_window SET last_ladder=?', (time(),))


def queue_internal(db, inbox):
    errors = []
    for path in sorted(inbox.glob('sparring-*.json')):
        key = 'internal/' + path.stem
        if db.execute('SELECT 1 FROM rounds WHERE replay_key=?', (key,)).fetchone() is not None:
            continue
        try:
            data = read_json(path)
            health = data['round']['CANDIDATE']
            hands = data['hands']
            if not hands or health['hands'] != len(hands):
                raise ValueError('Round hand count disagrees with dealer log')
            bb100 = 100 * health['chips'] / (len(hands) * hands[0]['bb'])
            db.execute('INSERT INTO rounds (replay_key, source, path, bb100) VALUES (?, ?, ?, ?)',
                       (key, 'internal', str(path), bb100))
        except (KeyError, OSError, TypeError, ValueError, ZeroDivisionError) as exc:
            errors.append(f'{path.name}: {type(exc).__name__}')
    return errors


def clear_reviewed_inbox(db, inbox):
    errors = []
    for path in inbox.glob('sparring-*.json'):
        row = db.execute('SELECT done FROM rounds WHERE replay_key=?', ('internal/' + path.stem,)).fetchone()
        if row and row['done']:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                errors.append(f'{path.name}: removal will be retried')
    return errors


def next_round(db, token, internal_only=False):
    candidates = {}
    for source in (('internal',) if internal_only else ('ladder', 'internal')):
        rows = db.execute('''SELECT * FROM rounds WHERE source=? AND done IS NULL AND retry_after<=?
                            ORDER BY bb100, seq''', (source, time()))
        candidates[source] = next((row for row in rows if source == 'internal' or token or Path(row['path']).is_file()), None)
    if internal_only:
        return candidates['internal'], False
    if candidates['ladder'] is None and candidates['internal'] is not None:
        window = db.execute('SELECT last_ladder, after_review_ns FROM review_window').fetchone()
        if time() - window['last_ladder'] <= LADDER_GRACE_SECONDS:
            counts = dict(db.execute('SELECT source, COUNT(*) FROM rounds WHERE done>? GROUP BY source',
                                     (window['after_review_ns'],)))
            allowance = (2 * counts.get('ladder', 0) + 1) // 3
            if counts.get('internal', 0) >= allowance:
                return None, False
    if not all(candidates.values()):
        return candidates['ladder'] or candidates['internal'], False
    balanced = db.execute('SELECT COALESCE(SUM(balanced),0) FROM rounds').fetchone()[0]
    return candidates[REVIEW_ORDER[balanced % len(REVIEW_ORDER)]], True


def load_replay(root, row, token):
    path = Path(row['path'])
    if row['source'] == 'ladder':
        metadata = json.loads(row['metadata'])
        ref = metadata['ref']
        try:
            data = read_json(path)
        except (FileNotFoundError, ValueError):
            if not token:
                raise ReplayRequestError('An authenticated replay download is needed') from None
            data = get(SITE, '/api/poker/hands?' + urlencode({'ref': ref}), token)
        if data.get('ref') != ref or len(data.get('hands') or []) != metadata['hands']:
            raise ValueError('Imperial replay reference or hand count disagrees with results')
        if data.get('round') != metadata:
            data['round'] = metadata
            save_round(path, data)
        return data, path

    archived = root / 'internal-replays' / path.name
    try:
        return read_json(archived), archived
    except (FileNotFoundError, ValueError):
        # Keep the inbox copy until the replay has been archived and reviewed.
        temporary = None
        try:
            with NamedTemporaryFile(dir=archived.parent, delete=False) as pending, path.open('rb') as replay:
                temporary = Path(pending.name)
                copyfileobj(replay, pending)
            data = read_json(temporary)
            temporary.replace(archived)
            return data, archived
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def review(db, root, row, token, balanced):
    data, path = load_replay(root, row, token)
    summary = summarize_round(data, path)
    summary['origin'] = row['source']
    summary['reviewed_at'] = now()
    report = root / 'reports' / f"{row['seq']:06d}.md"
    write_markdown(report, f"# {row['source'].title()} replay review\n\n{render_summary(summary)}")
    db.execute('UPDATE rounds SET done=?, balanced=?, summary=?, error=NULL WHERE seq=?',
               (time_ns(), balanced, json.dumps(summary), row['seq']))


def write_status(db, root, checked, problems, new_reviews, paused_until=None):
    pending = Counter()
    done = Counter()
    for row in db.execute('SELECT source, done IS NOT NULL AS finished, COUNT(*) AS n FROM rounds GROUP BY source, finished'):
        (done if row['finished'] else pending)[row['source']] = row['n']
    failures = db.execute('SELECT COUNT(*) FROM rounds WHERE done IS NULL AND error IS NOT NULL').fetchone()[0]
    status = {'checked_at': now(), 'ladder_checked_at': checked, 'pending': dict(pending), 'reviewed': dict(done),
              'waiting_for_retry': failures, 'new_reviews': new_reviews, 'problems': problems}
    if paused_until is not None:
        status['ladder_paused_until'] = paused_until.isoformat(timespec='seconds')
    save_round(root / 'status.json', status)
    body = ['# Poker replay review', '', f"Last check {status['checked_at']}",
            f"Last successful Imperial poll {checked or 'pending'}", '',
            '| Source | Reviewed | Waiting |', '| --- | ---: | ---: |']
    for source in ('ladder', 'internal'):
        body.append(f'| {source} | {done[source]} | {pending[source]} |')
    if paused_until is not None:
        body.extend(('', f"- Internal review only until {status['ladder_paused_until']}."))
    for problem in problems:
        body.extend(('', f'- {problem}'))
    body.extend(('', '## Recent reviews', ''))
    for row in db.execute('SELECT seq, summary FROM rounds WHERE done IS NOT NULL ORDER BY done DESC LIMIT 5'):
        summary = json.loads(row['summary'])
        id_text = summary['round_ref'] if summary['round_ref'] is not None else Path(summary['source']).stem
        report = f"reports/{row['seq']:06d}.md"
        title = f"{summary['origin'].title()} {id_text}"
        body.append(f"- [{title}]({report}) · {summary['bb_per_100']:+.1f} bb/100 · {summary['hands']:,} hands")
    body.extend(('', '## Next in each queue', ''))
    for source in ('ladder', 'internal'):
        rows = db.execute('SELECT replay_key, bb100 FROM rounds WHERE done IS NULL AND source=? ORDER BY bb100, seq LIMIT 3',
                          (source,))
        body.extend(f"- {row['replay_key']} ({row['bb100']:+.1f} bb/100)" for row in rows)
    write_markdown(root / 'LATEST.md', '\n'.join(body) + '\n')
    return status


def poll(db, root, hands, limit, offline, resume_at=None):
    problems, token, rows, checked = [], '', [], None
    status_path = root / 'status.json'
    if status_path.is_file():
        checked = read_json(status_path).get('ladder_checked_at')
    internal_only = resume_at is not None and datetime.now(timezone.utc) < resume_at
    if not internal_only and offline:
        for path in sorted(hands.glob('*.json')):
            try:
                data = read_json(path)
                if 'ref' in data and 'round' in data:
                    rows.append(data['round'])
            except (OSError, ValueError):
                problems.append(f'Could not read saved replay {path.name}')
    elif not internal_only:
        try:
            token = replay_token()
            if not token:
                raise ReplayRequestError('Imperial replay access is missing. Run replay_queue.py --save-token on Windows.')
            rows = get(SITE, '/api/poker/results', token)['rounds']
            checked = now()
        except (OSError, ReplayRequestError, KeyError) as exc:
            problems.append(str(exc))

    with db:
        db.execute('BEGIN IMMEDIATE')
        if not internal_only:
            queue_ladder(db, hands, rows)
        problems.extend(queue_internal(db, root / 'inbox'))
    new_reviews = 0
    for _ in range(limit):
        with db:
            db.execute('BEGIN IMMEDIATE')
            row, balanced = next_round(db, token, internal_only)
            if row is None:
                break
            try:
                review(db, root, row, token, balanced)
                new_reviews += 1
            except (KeyError, OSError, ReplayRequestError, TypeError, ValueError) as exc:
                error = f"Review of {row['replay_key']} will retry: {exc}"
                problems.append(error)
                db.execute('UPDATE rounds SET retry_after=?, error=? WHERE seq=?',
                           (time() + POLL_SECONDS, error, row['seq']))
    problems.extend(clear_reviewed_inbox(db, root / 'inbox'))
    return write_status(db, root, checked, sorted(set(problems)), new_reviews,
                        resume_at if internal_only else None)


def absolute_time(value):
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is not None:
            return result.astimezone(timezone.utc)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('enter an ISO date and time with a UTC offset')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'training-data' / 'review')
    parser.add_argument('--hands', type=Path, default=ROOT / 'hands')
    parser.add_argument('--watch', action='store_true', help='repeat the poll every five minutes')
    parser.add_argument('--offline', action='store_true', help='use saved ladder replays with results metadata')
    parser.add_argument('--ladder-resume-at', type=absolute_time,
                        help='review only internal replays until this ISO time with a UTC offset')
    parser.add_argument('--limit', type=int, default=3, help='maximum number of full reviews per poll')
    parser.add_argument('--save-token', action='store_true', help='encrypt the replay token for this Windows user')
    args = parser.parse_args()
    if args.save_token:
        try:
            save_token()
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print('Saved encrypted replay access.')
        return
    if args.limit < 1:
        parser.error('--limit must be positive')

    root, hands = args.output.resolve(), args.hands.resolve()
    hands.mkdir(parents=True, exist_ok=True)
    db = open_queue(root)
    stop = root / 'stop'
    next_poll = monotonic()
    try:
        while not args.watch or not stop.exists():
            try:
                print(json.dumps(poll(db, root, hands, args.limit, args.offline, args.ladder_resume_at)), flush=True)
            except (OSError, sqlite3.Error, ValueError) as exc:
                print(f'Replay poll failed: {exc}', flush=True)
                if not args.watch:
                    raise SystemExit(1) from None
            if not args.watch:
                break
            next_poll = max(next_poll + POLL_SECONDS, monotonic())
            if args.ladder_resume_at is not None:
                remaining = args.ladder_resume_at.timestamp() - time()
                if remaining > 0:
                    next_poll = min(next_poll, monotonic() + remaining)
            while monotonic() < next_poll and not stop.exists():
                sleep(min(5, max(0, next_poll - monotonic())))
    finally:
        db.close()


if __name__ == '__main__':
    main()
