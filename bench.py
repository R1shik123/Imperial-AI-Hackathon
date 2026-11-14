"""Benchmark a bot against field/ opponents modelled on real tournament bots.

    python bench.py bot.py --rounds 24 --jobs 4

Uses the same seeds every run, so two candidate bots see identical cards and seating.
"""
import argparse
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from engine import FixedHandsTable  # noqa: E402
from engine.players import SubprocessPlayer  # noqa: E402

FIELD = ["field/joca.py", "field/shover.py", "field/lag.py", "field/nit.py",
         "field/station.py", "field/v1.py", "examples/tight_aggressive.py"]


def one(args):
    cand, seed, hands, timeout = args
    rng = random.Random(seed)
    seats = [cand] + [os.path.join(HERE, f) for f in FIELD]
    rng.shuffle(seats)
    players = [SubprocessPlayer(p, timeout_ms=timeout, bank_ms=10000) for p in seats]
    try:
        res = FixedHandsTable(players, hands=hands, config={"betting": "no_limit", "raise_cap": 0},
                              seed=rng.random()).play()
    finally:
        for p in players:
            p.close()
    out = {}
    for i, p in enumerate(seats):
        name = "CANDIDATE" if p == cand else os.path.basename(p)
        st = players[i].stats
        out[name] = (res["chips"][i], res["hands"], st.timeouts, st.total_ms)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bot")
    ap.add_argument("--rounds", type=int, default=24)
    ap.add_argument("--hands", type=int, default=1000)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--vs", help="second bot: report the paired per-round difference")
    a = ap.parse_args()
    if a.vs:
        return paired(a)
    cand = os.path.abspath(a.bot)
    tasks = [(cand, a.seed * 100003 + r, a.hands, a.timeout) for r in range(a.rounds)]
    tot = {}
    per_round = []
    with ProcessPoolExecutor(a.jobs) as ex:
        for res in ex.map(one, tasks):
            per_round.append(res["CANDIDATE"][0] / 20 / res["CANDIDATE"][1] * 100)
            for k, (c, h, to, ms) in res.items():
                t = tot.setdefault(k, [0, 0, 0, 0.0])
                t[0] += c; t[1] += h; t[2] += to; t[3] = max(t[3], ms)
    import statistics
    for k, (c, h, to, ms) in sorted(tot.items(), key=lambda kv: -kv[1][0]):
        print("%-24s %+9.1f bb/100  timeouts %4d  worst think %.1fs" % (k, c / 20 / h * 100, to, ms / 1000))
    se = statistics.stdev(per_round) / len(per_round) ** 0.5 if len(per_round) > 1 else 0
    print("CANDIDATE mean %+.1f  (std err %.1f over %d rounds)" % (statistics.mean(per_round), se, len(per_round)))


def paired(a):
    import statistics
    rows = {}
    for name in (a.bot, a.vs):
        cand = os.path.abspath(name)
        tasks = [(cand, a.seed * 100003 + r, a.hands, a.timeout) for r in range(a.rounds)]
        with ProcessPoolExecutor(a.jobs) as ex:
            rows[name] = [r["CANDIDATE"][0] / 20 / r["CANDIDATE"][1] * 100 for r in ex.map(one, tasks)]
    d = [x - y for x, y in zip(rows[a.bot], rows[a.vs])]
    se = statistics.stdev(d) / len(d) ** 0.5
    print("%s %+.1f   %s %+.1f   diff %+.1f bb/100 (std err %.1f, %d rounds)" % (
        a.bot, statistics.mean(rows[a.bot]), a.vs, statistics.mean(rows[a.vs]),
        statistics.mean(d), se, len(d)))


if __name__ == "__main__":
    main()
