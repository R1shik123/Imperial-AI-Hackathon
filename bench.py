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

MAX_DECISION_MS = 25.0
LUCAS = 'packaging/lucas_bot_packaged.py'
VIKRAM = 'packaging/vikram_bot.py'
ADVIT = 'packaging/advit_bayesian.py'
GUNSLINGER = 'packaging/gunslinger_finalist.py'
LONDRWUS = 'packaging/londrwus_finalist.py'
ZEALOUS = 'packaging/zealous_finalist.py'
FULLHOUSE_ADAPTER = 'packaging/fullhouse_adapter.py'
FINALIST_SUPPORT = (FULLHOUSE_ADAPTER, 'packaging/fullhouse_sixmax.py')
FINALIST_SOURCE = 'packaging/finalist_sources'
ZEALOUS_FILES = (
    'bot.py', 'src/__init__.py', 'src/bot.py', 'src/commitment.py', 'src/equity.py', 'src/hand_features.py',
    'src/opponent_model.py', 'src/postflop.py', 'src/preflop_lookup.py', 'src/ranges.py', 'src/sizing.py',
    'src/timeout_guard.py', 'data/field_priors.npz', 'data/flop_buckets.npz', 'data/flop_strategy.npz',
    'data/preflop_blueprint.npz',
)
BALANCED_SUPPORT = ('field/_lib.py', 'field/balanced.py', 'engine/cards.py')
OPPONENT_DEPENDENCIES = {
    VIKRAM: (LUCAS, FULLHOUSE_ADAPTER),
    ADVIT: (LUCAS, FULLHOUSE_ADAPTER, 'packaging/advit_preflop.json'),
    GUNSLINGER: (*FINALIST_SUPPORT, f'{FINALIST_SOURCE}/gunslinger/bot.py'),
    LONDRWUS: (*FINALIST_SUPPORT, f'{FINALIST_SOURCE}/londrwus/bot.py'),
    ZEALOUS: (*FINALIST_SUPPORT, *(f'{FINALIST_SOURCE}/zealousear/{file}' for file in ZEALOUS_FILES)),
    'field/fullhouse_lucas.py': (LUCAS,),
    'field/gear_switch.py': ('field/lag.py', 'field/nit.py', 'field/persona.py', 'field/_lib.py'),
    **{f'field/{name}.py': BALANCED_SUPPORT
       for name in ('polar_river', 'squeezer', 'barreller', 'check_raiser', 'overbet_pressure', 'repeated_counterraise')},
    'field/overbet_bluffer.py': ('field/overbet_pressure.py', *BALANCED_SUPPORT),
}

FIELDS = {
    "kit": ["examples/tight_aggressive.py", "examples/starter_bot.py", "examples/calling_station.py",
            "examples/random_bot.py", "examples/tight_aggressive.py", "examples/starter_bot.py",
            "examples/calling_station.py"],
    "mixed": [LUCAS, "field/nit.py", "field/lag.py", "field/shover.py", "field/balanced.py",
              "examples/tight_aggressive.py", "examples/calling_station.py"],
    "tight": [LUCAS, "field/nit.py", "field/balanced.py", "examples/tight_aggressive.py",
              "field/nit.py", "field/balanced.py", "examples/tight_aggressive.py"],
    "pressure": [LUCAS, "field/repeated_counterraise.py", "field/overbet_pressure.py", "field/overbet_bluffer.py",
                 "field/polar_river.py", "field/balanced.py", "field/lag.py"],
    "adaptive": [VIKRAM, LUCAS, "field/polar_river.py", "field/nit.py", "field/joca.py",
                 "field/station.py", "examples/tight_aggressive.py"],
    "exploiters": [ADVIT, LUCAS, VIKRAM, "field/gear_switch.py", "field/squeezer.py",
                   "field/barreller.py", "field/check_raiser.py"],
    "finalists": [GUNSLINGER, LONDRWUS, ZEALOUS, LUCAS, VIKRAM],
    # Copies of real opponents' stats (softer than the real ladder).
    "soft": ["field/joca.py", "field/shover.py", "field/lag.py", "field/nit.py",
             "field/station.py", "field/v1.py", "examples/tight_aggressive.py"],
    # Mostly competent bots: guards against gains that only beat weak copies.
    "tough": ["field/v1.py", "field/v2.py", "field/v2b.py", "field/shover.py",
              "field/nit.py", "field/station.py", "examples/tight_aggressive.py"],
}
FIELD_SIZES = {'finalists': (6,)}


class CandidatePlayer(SubprocessPlayer):
    """Expose actions the engine would otherwise silently normalize."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.illegal_actions = 0
        self.accepted_ms = []
        self.failures = []

    def act(self, state):
        elapsed = self.stats.total_ms
        late, failed, exhausted = self.stats.timeouts, self.stats.errors, self.stats.bank_out
        reply = super().act(state)
        elapsed = self.stats.total_ms - elapsed
        if reply is None:
            if self.stats.timeouts > late:
                reason = 'timeout'
            elif self.stats.errors > failed:
                reason = 'error'
            elif self.stats.bank_out > exhausted:
                reason = 'bank'
            else:
                reason = 'no reply'
            if len(self.failures) < 12:
                self.failures.append({'hand': state['hand_number'], 'street': state['street'],
                                      'action_count': len(state['history']), 'reason': reason})
            return None
        self.accepted_ms.append(elapsed)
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
    bot_hash = sha256(Path(cand).read_bytes()).hexdigest() if record is not None else None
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
        if players[i].evaluator:
            out[name]['evaluator'] = players[i].evaluator
    candidate_seat = next(i for i, (name, _) in enumerate(seats) if name == 'CANDIDATE')
    candidate = players[candidate_seat]
    latencies = sorted(candidate.accepted_ms)
    if latencies:
        out['CANDIDATE']['accepted_percentiles_ms'] = {
            f'p{p}': round(latencies[(len(latencies) * p + 99) // 100 - 1], 3)
            for p in (50, 95, 99, 100)
        }
    if record is not None:
        path = Path(record) / f'{seed}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        replay = {'seat': candidate_seat, 'players': [label for label, _ in seats],
                  'bot_sha256': bot_hash, 'opponent_timeout_ms': opponent_timeout,
                  'decision_limit_ms': timeout, 'round_bank_ms': 10000,
                  'python': sys.version.split()[0],
                  'opponent_sha256': {label: sha256(Path(file).read_bytes()).hexdigest()
                                      for label, file in seats if label != 'CANDIDATE'},
                  'first_failures': candidate.failures,
                  'seed': seed, 'round': out, 'hands': res['log']}
        opponent_paths = {Path(file).resolve() for file in opponents}
        dependencies = {name for opponent, support in OPPONENT_DEPENDENCIES.items()
                        if Path(HERE, opponent).resolve() in opponent_paths
                        for name in support}
        if dependencies:
            replay['opponent_dependency_sha256'] = {
                name: sha256(Path(HERE, name).read_bytes()).hexdigest() for name in sorted(dependencies)
            }
        pending = path.with_suffix('.tmp')
        pending.write_text(json.dumps(replay), encoding='utf-8')
        pending.replace(path)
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
    ap.add_argument("--timeout", type=float, default=10.0, help='ms per decision (10 for the strict test, up to 25)')
    ap.add_argument('--seats', type=int, choices=(6, 7, 8), default=8)
    ap.add_argument('--opponent', action='append', default=[], help='bot file to seat, repeatable')
    ap.add_argument('--opponent-timeout', type=float, default=2000, help='opponent decision limit in ms, with no round bank')
    ap.add_argument('--record', type=Path, help='directory for complete local replays and round diagnostics')
    ap.add_argument("--field", choices=sorted(FIELDS), default="kit",
                    help="bundled opponents that fill seats not set with --opponent")
    ap.add_argument("--vs", help="second bot: report the paired per-round difference")
    a = ap.parse_args()
    if min(a.hands, a.rounds, a.jobs, a.timeout, a.opponent_timeout) <= 0:
        ap.error('rounds, hands, jobs and timing limits must be positive')
    if not a.timeout <= MAX_DECISION_MS or a.hands > 1000:
        ap.error('candidate runs allow up to 25 ms per decision and 1,000 hands per round')
    for bot in filter(None, (a.bot, a.vs)):
        path = Path(bot)
        if not path.is_file() or path.stat().st_size > 200 * 1024:
            ap.error(f'{bot} must be a bot file no larger than 200 KB')
    if len(a.opponent) >= a.seats:
        ap.error('leave one seat for the candidate')
    if a.field in FIELD_SIZES and a.seats not in FIELD_SIZES[a.field]:
        ap.error(f'--field {a.field} requires --seats 6')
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
