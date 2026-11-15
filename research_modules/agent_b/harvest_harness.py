"""Agent B: in-process smoke for the harvest candidate (fixed clock, so runs are deterministic).

  python -I harvest_harness.py <repo> <candidate.py> <field> <seats> <rounds> <seed> [--compare other.py]

Hooks run WITHOUT their try/except fallbacks, so any bug surfaces as an engine error.
Reports errors, illegal actions, how often each feature changed v6's action, and (with --compare) whether
another candidate produced identical hands on the same deals.
"""
import collections as C, importlib.util, json, os, random, sys
from pathlib import Path

repo = os.path.abspath(sys.argv[1]); sys.path.insert(0, repo)
import bench  # noqa: E402
from engine import FixedHandsTable  # noqa: E402
from engine.players import LocalPlayer, SubprocessPlayer  # noqa: E402

cand, field, seats, rounds, seed = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
other = sys.argv[sys.argv.index('--compare') + 1] if '--compare' in sys.argv else None
COUNTS = C.Counter()


def load(path, probe):
    spec = importlib.util.spec_from_file_location(Path(path).stem + str(random.random())[2:8], path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.perf_counter = lambda: 0.0
    if not probe or not hasattr(mod, 'HARVEST'):
        return mod.Agent
    orig_b1 = mod.b1_river_fold

    def b1(*a):
        r = orig_b1(*a); COUNTS['b1_river_call fold'] += r; return r
    mod.b1_river_fold = b1

    class Probe(mod.Agent):
        def harvest_observe(self, s):
            return self._harvest_observe(s)

        def harvest_margin(self, state, street, call, price, tier, board, opponents):
            x = self._harvest_margin(state, street, call, price, tier, board, opponents)
            if x:
                COUNTS[f'margin nonzero street{street}'] += 1
                COUNTS[f'margin sum street{street} (x1000)'] += round(1000 * x)
            return x

        def harvest_bluff(self, villain, base):
            r = super().harvest_bluff(villain, base)
            COUNTS['bluff prob changed'] += r != base; return r

        def harvest_read(self, villain):
            r = super().harvest_read(villain)
            COUNTS['bayes read active'] += r is not None
            return r

        def harvest_preflop(self, state, decision):
            out = self._harvest_preflop(state, decision)
            if out != decision:
                raises = [e for e in state['history'] if e['street'] == 'preflop' and e['action'] == 'raise']
                kind = 'limp_punish' if not raises else 'minraise_punish' if max(state['bets']) <= 2.2 * state['big_blind'] else 'premium_squeeze'
                COUNTS[f'pre {kind}: {decision["action"]}->{out["action"]}'] += 1
            return out

        def harvest_postflop(self, state, decision):
            out = self._harvest_postflop(state, decision)
            if out != decision:
                hole = [mod.CARDS[c] for c in state['hole_cards']]; board = [mod.CARDS[c] for c in state['board']]
                bucket = mod.harvest_bucket(hole, board, mod.hand_rank(mod.card_bits(board) | mod.card_bits(hole)))
                same = decision['action'] == out['action'] == 'raise' and abs(out['amount'] - decision['amount']) <= 0.09 * max(1, decision['amount'])
                kind = 'size_jitter' if same and bucket not in ('fh+', 'nut_flush', 'set', 'clean_overpair', 'real_two_pair') else f'sizing[{bucket}]'
                COUNTS[f'post {state["street"]} {kind}: {decision["action"]}->{out["action"]}'] += 1
            return out
    return Probe


def play(path, probe, r):
    rng = random.Random(seed * 100003 + r)
    lineup = [os.path.join(repo, f) for f in bench.FIELDS[field]][:seats - 1]
    table = [('CANDIDATE', path)] + [(f'{i}:{Path(p).stem}', p) for i, p in enumerate(lineup)]
    rng.shuffle(table)
    agent = load(path, probe)
    players = [LocalPlayer(agent) if label == 'CANDIDATE' else SubprocessPlayer(p, timeout_ms=2000) for label, p in table]
    try:
        res = FixedHandsTable(players, hands=1000, config={'betting': 'no_limit', 'raise_cap': 0}, seed=rng.random(), record=True).play()
    finally:
        for p in players: p.close()
    i = next(k for k, (label, _) in enumerate(table) if label == 'CANDIDATE')
    st = players[i].stats
    return res['chips'][i], st.as_dict(), res['log']


tot = 0
for r in range(rounds):
    chips, st, log = play(cand, True, r)
    tot += chips
    errs = st.get('errors', 0)
    COUNTS['ERRORS'] += errs
    if errs:
        print('error sample:', str(st)[:1500])
    if other:
        chips_o, st_o, log_o = play(other, False, r)
        same = sum(a['events'] == b['events'] for a, b in zip(log, log_o))
        print(f'round {r}: chips {chips} vs {chips_o} ({other}); identical hands {same}/{len(log)}')
    else:
        print(f'round {r}: chips {chips} ({chips / 20 / 10:+.1f} bb/100)')
print(f'{field} s{seats}: {rounds} rounds, mean {tot / 20 / 10 / rounds:+.1f} bb/100')
for k, v in sorted(COUNTS.items()):
    print(f'  {k}: {v}')
