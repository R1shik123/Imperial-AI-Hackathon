"""Sanity and timing checks for research_modules/toolkit.py.  Run: python3 research_modules/test_toolkit.py"""
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import toolkit as tk  # noqa: E402


def per_call_us(fn, n=20000):
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t) / n * 1e6


class Tests(unittest.TestCase):
    def test_counts_shrink_to_prior_then_data(self):
        c = tk.ContextCounts({("flop", 2): [0.5, 0.4, 0.1]}, strength=8)
        self.assertEqual(c.mean(("flop", 2)), [0.5, 0.4, 0.1])
        for _ in range(200):
            c.update(("flop", 2), 0)
        self.assertGreater(c.mean(("flop", 2))[0], 0.95)
        self.assertAlmostEqual(sum(c.mean(("flop", 2))), 1.0)

    def test_gate_no_false_flag_on_baseline_rate(self):
        rng = random.Random(1)
        flagged = 0
        for _ in range(200):
            g = tk.ExploitGate(0.3, margin=0.05, alpha=0.05)
            for _ in range(1000):
                g.update(rng.random() < 0.3)
                if g.excess():
                    flagged += 1
                    break
        self.assertLessEqual(flagged, 10)  # anytime-valid: ~alpha even with checks every hand

    def test_gate_flags_gross_leak(self):
        rng = random.Random(2)
        g = tk.ExploitGate(0.25, margin=0.10, alpha=0.0025)
        when = None
        for n in range(1, 1001):
            g.update(rng.random() < 0.65)
            if g.excess() and when is None:
                when = n
        self.assertIsNotNone(when)
        self.assertLess(when, 300)
        self.assertGreater(g.excess(), 0.0)

    def test_budget(self):
        b = tk.GiftBudget(seed=2.0)
        self.assertFalse(b.allow(3.0))
        b.credit(1.5)
        self.assertTrue(b.allow(3.0))
        b.charge(3.0)
        self.assertAlmostEqual(b.budget, 0.5)

    def test_portfolio_moves_to_better_arm(self):
        rng = random.Random(3)
        p = tk.Portfolio(2, eta=0.05)
        for _ in range(600):
            arms = [[0.8, 0.2], [0.2, 0.8]]  # arm 1 prefers action 1, which pays +1 bb
            mixed = p.mix(arms)
            a = 0 if rng.random() < mixed[0] else 1
            p.record(arms, a)
            p.finish_hand(1.0 if a == 1 else -1.0)
        self.assertGreater(p.weights()[1], 0.8)
        self.assertGreaterEqual(min(p.weights()), 0.02 - 1e-12)

    def test_predictor_learns(self):
        rng = random.Random(4)
        nf, nc = 4, 3
        m = tk.ActionPredictor([[0.0] * nf for _ in range(nc)], lr=0.1, l2=0.001)
        for _ in range(500):
            x = [1.0, rng.random(), rng.random(), rng.random()]
            m.update(x, 2 if x[1] > 0.5 else 0)
        self.assertGreater(m.predict([1.0, 0.9, 0.5, 0.5])[2], 0.6)
        self.assertGreater(m.predict([1.0, 0.1, 0.5, 0.5])[0], 0.6)

    def test_reweight_floor_keeps_holdings(self):
        w = [1.0] * 4
        for _ in range(10):
            tk.robust_reweight(w, [1.0, 0.0, 0.0, 0.5], eps=0.05)
        self.assertGreater(w[1], 0.0)
        self.assertGreater(w[0], 0.9)

    def test_pseudo_harmonic(self):
        self.assertAlmostEqual(tk.pseudo_harmonic(0.5, 0.5, 1.0), 1.0)
        self.assertAlmostEqual(tk.pseudo_harmonic(1.0, 0.5, 1.0), 0.0)
        mid = tk.pseudo_harmonic(0.75, 0.5, 1.0)
        self.assertTrue(0.4 < mid < 0.5)  # (0.25*1.5)/(0.5*1.75)=0.4286
        self.assertEqual(tk.translate(0.6, [0.33, 0.66, 1.0]), 0.66)

    def test_threshold(self):
        for got, want in zip(tk.threshold_strategy([0.1, 0.6, 0.3], 0.15), [0.0, 2 / 3, 1 / 3]):
            self.assertAlmostEqual(got, want)
        self.assertEqual(tk.threshold_strategy([0.1, 0.6, 0.3], 1.0), [0.0, 1.0, 0.0])


if __name__ == '__main__':
    counts = tk.ContextCounts({}, strength=8)
    gate = tk.ExploitGate(0.3)
    port = tk.Portfolio(4)
    pred = tk.ActionPredictor([[0.01] * 15 for _ in range(5)])
    x = [0.5] * 15
    w = [1.0] * 1326
    L = [0.5] * 1326
    print('Timing (CPython %s, per call):' % sys.version.split()[0])
    print('  ContextCounts.update+mean   %.2f us' % per_call_us(lambda: (counts.update(('f', 1), 1), counts.mean(('f', 1)))))
    print('  ExploitGate.update+excess   %.2f us' % per_call_us(lambda: (gate.update(True), gate.excess())))
    print('  Portfolio.mix (4 arms)      %.2f us' % per_call_us(lambda: port.mix([[0.3, 0.5, 0.2]] * 4)))
    print('  ActionPredictor.predict     %.2f us' % per_call_us(lambda: pred.predict(x)))
    print('  ActionPredictor.update      %.2f us' % per_call_us(lambda: pred.update(x, 1), 5000))
    print('  robust_reweight 1326 combos %.2f us' % per_call_us(lambda: tk.robust_reweight(w, L), 500))
    unittest.main(argv=[sys.argv[0], '-v'])
