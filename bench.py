"""Benchmark a bot against field/ opponents modelled on real tournament bots.

    python bench.py bot.py --rounds 24 --jobs 4

Uses the same seeds every run, so two candidate bots see identical cards and seating.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from engine import FixedHandsTable  # noqa: E402
from engine.players import SubprocessPlayer  # noqa: E402

FIELDS = {
    # Copies of real opponents' stats (softer than the real ladder).
    "soft": ["field/joca.py", "field/shover.py", "field/lag.py", "field/nit.py",
             "field/station.py", "field/v1.py", "examples/tight_aggressive.py"],
    # Mostly competent bots: guards against gains that only beat weak copies.
    "tough": ["field/v1.py", "field/v2.py", "field/v2b.py", "field/shover.py",
              "field/nit.py", "field/station.py", "examples/tight_aggressive.py"],
}


class CandidatePlayer(SubprocessPlayer):
    """Expose actions the engine would otherwise silently normalize."""

    illegal_actions = 0

    def act(self, state):
        reply = super().act(state)
        if reply is None:
            return None
        action = reply['action']
        if action in ('all_in', 'allin'):
            return reply
        legal = action in state['legal_actions']
        if legal and action == 'raise':
            amount = reply.get('amount')
            legal = type(amount) is int and state['min_raise_to'] <= amount <= state['max_raise_to']
        self.illegal_actions += not legal
        return reply


def one(args):
    cand, seed, hands, timeout, opponents, opponent_timeout, record = args
    rng = random.Random(seed)
    seats = [("CANDIDATE", cand)] + [(f"{i}:{Path(p).stem}", p) for i, p in enumerate(opponents)]
    rng.shuffle(seats)
    players = [CandidatePlayer(p, timeout_ms=timeout, bank_ms=10000) if label == 'CANDIDATE'
               else SubprocessPlayer(p, timeout_ms=opponent_timeout) for label, p in seats]
    try:
        res = FixedHandsTable(players, hands=hands, config={"betting": "no_limit", "raise_cap": 0},
                              seed=rng.random(), record=record is not None).play()
    finally:
        for p in players:
            p.close()
    for (_, path), player in zip(seats, players):
        if player.load_error or player.dead:
            raise RuntimeError(f'{path}: {player.load_error or "bot process exited"}')
    out = {}
    for i, (name, _) in enumerate(seats):
        st = players[i].stats
        out[name] = {**st.as_dict(), 'chips': res['chips'][i], 'hands': res['hands'], 'ms': st.total_ms,
                     'illegal': getattr(players[i], 'illegal_actions', 0)}
    if record is not None:
        path = Path(record) / f'{seed}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        candidate_seat = next(i for i, (name, _) in enumerate(seats) if name == 'CANDIDATE')
        path.write_text(json.dumps({'seat': candidate_seat, 'players': [label for label, _ in seats],
                                    'bot_sha256': sha256(Path(cand).read_bytes()).hexdigest(),
                                    'seed': seed, 'round': out, 'hands': res['log']}), encoding='utf-8')
    return out


def tasks_for(args, bot, label):
    record = args.record / label if args.record else None
    return [(os.path.abspath(bot), args.seed * 100003 + r, args.hands, args.timeout,
             args.lineup, args.opponent_timeout, record) for r in range(args.rounds)]


def candidate_scores(results):
    return [r['CANDIDATE']['chips'] * 5 / r['CANDIDATE']['hands'] for r in results]


def print_health(results, label):
    rows = [r[label] for r in results]
    print(f'{label}: {sum(r["timeouts"] for r in rows)} timeouts, '
          f'{sum(r["errors"] for r in rows)} errors, {sum(r["bank_out"] for r in rows)} bank fallbacks, '
          f'{sum(r["illegal"] for r in rows)} illegal actions, {max(r["ms"] for r in rows)/1000:.2f}s worst round')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bot")
    ap.add_argument("--rounds", type=int, default=24)
    ap.add_argument("--hands", type=int, default=1000)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument('--seats', type=int, choices=(7, 8), default=8)
    ap.add_argument('--opponent', action='append', default=[], help='bot file to seat, repeatable')
    ap.add_argument('--opponent-timeout', type=float, default=2000, help='opponent decision limit in ms, with no round bank')
    ap.add_argument('--record', type=Path, help='directory for complete local replays and round diagnostics')
    ap.add_argument("--field", choices=sorted(FIELDS), default="soft",
                    help="bundled opponents that fill seats not set with --opponent")
    ap.add_argument("--vs", help="second bot: report the paired per-round difference")
    a = ap.parse_args()
    if min(a.hands, a.rounds, a.jobs, a.timeout, a.opponent_timeout) <= 0:
        ap.error('rounds, hands, jobs and timing limits must be positive')
    if a.timeout > 10 or a.hands > 1000:
        ap.error('candidate runs are limited to 10 ms per decision and 1,000 hands per round')
    for bot in filter(None, (a.bot, a.vs)):
        path = Path(bot)
        if not path.is_file() or path.stat().st_size > 200 * 1024:
            ap.error(f'{bot} must be a bot file no larger than 200 KB')
    if len(a.opponent) >= a.seats:
        ap.error('leave one seat for the candidate')
    lineup = a.opponent + [os.path.join(HERE, f) for f in FIELDS[a.field]]
    a.lineup = [os.path.abspath(p) for p in lineup[:a.seats - 1]]
    if a.vs:
        return paired(a)
    with ProcessPoolExecutor(a.jobs) as ex:
        results = list(ex.map(one, tasks_for(a, a.bot, 'candidate')))
    import statistics
    for k in sorted(results[0]):
        rows = [r[k] for r in results]
        rate = sum(r['chips'] for r in rows) * 5 / sum(r['hands'] for r in rows)
        print(f'{k:<24s} {rate:+9.1f} bb/100')
        print_health(results, k)
    per_round = candidate_scores(results)
    se = statistics.stdev(per_round) / len(per_round) ** 0.5 if len(per_round) > 1 else 0
    print("CANDIDATE mean %+.1f  (std err %.1f over %d rounds)" % (statistics.mean(per_round), se, len(per_round)))


def paired(a):
    import statistics
    rows = {}
    for label, name in (('candidate', a.bot), ('baseline', a.vs)):
        with ProcessPoolExecutor(a.jobs) as ex:
            results = list(ex.map(one, tasks_for(a, name, label)))
        print(label, end=' ')
        print_health(results, 'CANDIDATE')
        rows[label] = candidate_scores(results)
    d = [x - y for x, y in zip(rows['candidate'], rows['baseline'])]
    se = statistics.stdev(d) / len(d) ** 0.5 if len(d) > 1 else float('nan')
    print("[%s] %s %+.1f   %s %+.1f   diff %+.1f bb/100 (std err %.1f, %d rounds)" % (
        a.field, a.bot, statistics.mean(rows['candidate']), a.vs, statistics.mean(rows['baseline']),
        statistics.mean(d), se, len(d)))


if __name__ == "__main__":
    main()
