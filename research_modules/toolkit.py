"""Research toolkit for the Imperial bot. Pure Python 3.12 stdlib, no I/O.

Each section is self-contained so pieces can be copied into bot.py on their own.
Sources (read in full, see docs/ML_STRATEGY_RESEARCH.md and docs/PAPER_REVIEW.md):

  1. ContextCounts       Dirichlet posterior-mean opponent model. Ganzfried & Sun 2018 Thm 2.1:
                         respond to the posterior MEAN (sampling/MAP did worse); Ganzfried &
                         Sandholm 2011 Eq. 1 shrinkage toward a baseline with N_prior pseudo-counts.
  2. ExploitGate         Anytime-valid confidence-sequence gate (Li & Huang 2026, CS-RNR detection
                         layer; boundary from Howard et al. 2021). Turns an exploit on only once an
                         opponent frequency provably differs from the baseline; returns the
                         conservative excess to size the exploit.
  3. GiftBudget          "Risk what they've gifted, in expectation" (Ganzfried & Sandholm 2015,
                         RWYWE). Credits use expected/luck-adjusted values, never raw chips
                         (raw-chip RWYW is provably unsafe).
  4. Portfolio           Exp4 with a weight floor over K parameter sets of our own bot, played as a
                         mixture, scored off-policy (Bard et al. 2013).
  5. ActionPredictor     Per-opponent online multinomial logistic next-action model with L2 pull
                         toward a shared prior (Davidson et al. 2000 used a 19-4-3 MLP; the two
                         strongest inputs were previous action and previous amount to call).
  6. robust_reweight     Likelihood re-weighting of a holding table with a mixture floor
                         w *= (1-eps)*L + eps  (correct form of the "belief widening" idea;
                         flooring the absolute weight lets impossible hands dominate).
  7. pseudo_harmonic     Off-tree bet-size translation (Ganzfried & Sandholm 2013, used by
                         Pluribus and the MIT Pokerbots 2026 winner).
  8. threshold_strategy  Purification / thresholding of a mixed strategy table
                         (Ganzfried, Sandholm & Waugh 2012).

Evidence caveat: every source above was evaluated heads-up and/or in limit poker (Davidson:
multiplayer limit). Nothing here is validated at 7-8-seat no-limit; A/B every piece with
bench.py (soft and tough fields, paired seeds) before shipping.
"""
from math import exp, log, sqrt


# ---------------------------------------------------------------------------------------------
# 1. Dirichlet posterior-mean opponent counts
# ---------------------------------------------------------------------------------------------
class ContextCounts:
    """Per-opponent action counts per context, read as a Dirichlet posterior mean.

    prior: dict context -> list of baseline action probabilities (population averages from our
           hand logs). strength: pseudo-count weight of the prior (DBBR used 5; bot.py uses 12-32).
    Context keys are caller-defined tuples, e.g. (street, facing_bucket, n_players_bucket).
    Cost: one dict lookup + one list add per update; O(actions) per query.
    """

    __slots__ = ("prior", "strength", "default", "counts")

    def __init__(self, prior, strength=8.0, actions=3):
        self.prior = prior
        self.strength = strength
        self.default = [1.0 / actions] * actions
        self.counts = {}

    def update(self, context, action_index):
        row = self.counts.get(context)
        if row is None:
            row = self.counts[context] = [0] * len(self.default)
        row[action_index] += 1

    def mean(self, context):
        base = self.prior.get(context, self.default)
        row = self.counts.get(context)
        if row is None:
            return list(base)
        total = sum(row) + self.strength
        return [(c + self.strength * p) / total for c, p in zip(row, base)]

    def observations(self, context):
        row = self.counts.get(context)
        return sum(row) if row else 0


# ---------------------------------------------------------------------------------------------
# 2. Confidence-sequence exploit gate
# ---------------------------------------------------------------------------------------------
def cs_halfwidth(n, alpha):
    """Time-uniform half-width for a Bernoulli mean after n observations.

    Stitched sub-Gaussian boundary (Howard et al. 2021) with variance proxy 1/4 per draw:
    S_n <= 1.7*sqrt(v*(ln ln(2v) + 0.72*ln(5.2/alpha))), v = n/4, valid for v >= 1 (n >= 4).
    Holds simultaneously for all n with probability >= 1 - alpha, so the gate can be checked
    after every hand without inflating false alarms.
    """
    if n < 4:
        return 1.0
    v = n / 4.0
    return 1.7 * sqrt(v * (log(log(2.0 * v)) + 0.72 * log(5.2 / alpha))) / n


class ExploitGate:
    """Flag a (context, action) frequency only once it provably differs from the baseline.

    reference: baseline probability f* (population or our self-play frequency).
    margin: delta tolerance around f* (CS-RNR used 0.10, 0.05 for long horizons).
    alpha: family error per opponent; split across the cells you scan (Bonferroni).
    Returns the conservative excess: interval endpoint nearest f* minus f* (0 if not flagged).
    Sample needs (computed): at alpha=0.05/20 the half-width is ~0.17 at n=200, ~0.08 at
    n=1000, so in a 1,000-hand round only preflop cells and gross postflop leaks confirm.
    """

    __slots__ = ("reference", "margin", "alpha", "hits", "n")

    def __init__(self, reference, margin=0.10, alpha=0.0025):
        self.reference, self.margin, self.alpha = reference, margin, alpha
        self.hits = self.n = 0

    def update(self, happened):
        self.n += 1
        self.hits += bool(happened)

    def excess(self):
        if self.n < 4:
            return 0.0
        rate = self.hits / self.n
        width = cs_halfwidth(self.n, self.alpha)
        low, high = rate - width, rate + width
        if low > self.reference + self.margin:
            return low - self.reference
        if high < self.reference - self.margin:
            return high - self.reference
        return 0.0


# ---------------------------------------------------------------------------------------------
# 3. Gift budget (RWYWE)
# ---------------------------------------------------------------------------------------------
class GiftBudget:
    """Per-opponent exploitation allowance in big blinds.

    credit(): add the EXPECTED gain from that opponent's observed mistakes, e.g. the
              luck-adjusted (all-in EV / equity x pot) result of our baseline line minus its
              expected value, or an observed clear error (folding when checking was free,
              calling a shove far behind at showdown). Never credit raw chips won.
    allow(cost): an exploitative deviation whose worst-case loss vs the baseline action is
              `cost` bb may be played only if cost <= scale * budget; charge it when played.
    seed: small starting allowance (footnote-5 'approximate safety' in the paper).
    """

    __slots__ = ("budget", "scale")

    def __init__(self, seed=5.0, scale=1.0):
        self.budget, self.scale = seed, scale

    def credit(self, expected_gain_bb):
        self.budget = max(0.0, self.budget + expected_gain_bb)

    def allow(self, cost_bb):
        return cost_bb <= self.scale * self.budget

    def charge(self, cost_bb):
        self.budget = max(0.0, self.budget - cost_bb)


# ---------------------------------------------------------------------------------------------
# 4. Exp4 portfolio over our own parameter sets
# ---------------------------------------------------------------------------------------------
class Portfolio:
    """Mixture over K parameter sets, re-weighted online from off-policy reward estimates.

    Bard et al. 2013: eta=0.025 (in their mbb units), 2% floor, play the mixture (average the
    arms' action probabilities, don't sample one arm per hand); a 4-arm portfolio beat 12 arms.
    Usage per decision: probs_k = arm k's action distribution (make arms soft, e.g. logistic
    around thresholds, so ratios stay bounded); play mix(probs); record(arm_probs, chosen).
    At hand end: finish_hand(reward_bb) with a variance-reduced reward (all-in EV adjusted).
    Choose eta so a ~0.5 bb/hand edge over ~300 hands moves most of the weight.
    """

    __slots__ = ("k", "eta", "floor", "scores", "ratio")

    def __init__(self, k, eta=0.02, floor=0.02):
        self.k, self.eta, self.floor = k, eta, floor
        self.scores = [0.0] * k
        self.ratio = [1.0] * k

    def weights(self):
        top = max(self.scores)
        raw = [exp(self.eta * (s - top)) for s in self.scores]
        total = sum(raw)
        keep = 1.0 - self.k * self.floor
        return [keep * r / total + self.floor for r in raw]

    def mix(self, arm_probs):
        w = self.weights()
        return [sum(w[k] * arm_probs[k][a] for k in range(self.k)) for a in range(len(arm_probs[0]))]

    def record(self, arm_probs, chosen):
        mixed = self.mix(arm_probs)[chosen]
        for k in range(self.k):
            self.ratio[k] *= arm_probs[k][chosen] / mixed if mixed > 0 else 0.0

    def finish_hand(self, reward_bb):
        for k in range(self.k):
            self.scores[k] += reward_bb * self.ratio[k]
            self.ratio[k] = 1.0


# ---------------------------------------------------------------------------------------------
# 5. Online per-opponent next-action predictor
# ---------------------------------------------------------------------------------------------
class ActionPredictor:
    """Multinomial logistic regression, one per opponent, SGD with L2 toward shared weights.

    features: list of floats (keep ~10-20; include the opponent's previous action and the
    previous amount to call, Davidson's two strongest inputs). classes: e.g. fold, call,
    raise<=0.5pot, raise<=1pot, raise>1pot/all-in. Cost: classes*features multiply-adds per
    predict/update (~100-150), i.e. tens of microseconds in CPython.
    Score it by log-loss against ContextCounts before trusting it; accuracy alone is
    flattered by the majority class (~62% 'call' in Davidson's Table 1).
    """

    __slots__ = ("w", "prior", "lr", "l2")

    def __init__(self, prior_weights, lr=0.05, l2=0.01):
        self.prior = prior_weights
        self.w = [row[:] for row in prior_weights]
        self.lr, self.l2 = lr, l2

    def predict(self, x):
        z = [sum(wi * xi for wi, xi in zip(row, x)) for row in self.w]
        top = max(z)
        e = [exp(v - top) for v in z]
        s = sum(e)
        return [v / s for v in e]

    def update(self, x, label):
        p = self.predict(x)
        lr, l2 = self.lr, self.l2
        for c, row in enumerate(self.w):
            g = p[c] - (c == label)
            base = self.prior[c]
            for i, xi in enumerate(x):
                row[i] -= lr * (g * xi + l2 * (row[i] - base[i]))
        return p


# ---------------------------------------------------------------------------------------------
# 6. Robust likelihood re-weighting of a holding table
# ---------------------------------------------------------------------------------------------
def robust_reweight(weights, likelihoods, eps=0.05):
    """In-place w_i *= (1-eps)*L_i + eps, then normalise to sum 1. Returns weights.

    Mixture with a uniform 'noise' likelihood keeps every holding alive after off-tree or
    erratic actions without letting impossible holdings outgrow real ones (unlike max(eps, w*L)).
    noregrets' README describes Bayes updates 'with a floor'; its exact value was not verified.
    """
    keep = 1.0 - eps
    total = 0.0
    for i, w in enumerate(weights):
        w *= keep * likelihoods[i] + eps
        weights[i] = w
        total += w
    if total > 0:
        inv = 1.0 / total
        for i in range(len(weights)):
            weights[i] *= inv
    return weights


# ---------------------------------------------------------------------------------------------
# 7. Pseudo-harmonic action translation
# ---------------------------------------------------------------------------------------------
def pseudo_harmonic(x, a, b):
    """Probability of mapping an observed bet x (as a fraction of the pot) to the smaller size a,
    given neighbouring abstract sizes a < x < b (all pot fractions). Map to b otherwise.

    f(x) = (b - x)(1 + a) / ((b - a)(1 + x))   (Ganzfried & Sandholm, IJCAI 2013)
    Use the randomized form (sample) or take the larger probability (deterministic, as
    Pluribus does for search leaves).
    """
    if x <= a:
        return 1.0
    if x >= b:
        return 0.0
    return (b - x) * (1.0 + a) / ((b - a) * (1.0 + x))


def translate(x, sizes, rng=None):
    """Map pot-fraction x onto a sorted list of abstract sizes."""
    if x <= sizes[0]:
        return sizes[0]
    if x >= sizes[-1]:
        return sizes[-1]
    for a, b in zip(sizes, sizes[1:]):
        if a <= x <= b:
            p = pseudo_harmonic(x, a, b)
            if rng is None:
                return a if p >= 0.5 else b
            return a if rng.random() < p else b
    return sizes[-1]


# ---------------------------------------------------------------------------------------------
# 8. Strategy thresholding / purification
# ---------------------------------------------------------------------------------------------
def threshold_strategy(probs, threshold=0.15):
    """Zero actions below `threshold` and renormalise. threshold >= max(probs) purifies.

    Paper results: purification won the 2010 ACPC HUNL bankroll event (+80+-23 mbb/h head-to-
    head vs the 0.15-threshold twin) but can raise worst-case exploitability (Hyperborean
    235 -> 437 mbb/h); 0.15 was the least exploitable setting for GS6. A/B all three.
    """
    top = max(probs)
    if threshold >= top:
        out = [0.0] * len(probs)
        winners = [i for i, p in enumerate(probs) if p == top]
        for i in winners:
            out[i] = 1.0 / len(winners)
        return out
    kept = [p if p >= threshold else 0.0 for p in probs]
    s = sum(kept)
    return [p / s for p in kept]
