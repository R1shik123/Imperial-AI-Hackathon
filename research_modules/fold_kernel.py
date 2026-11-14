import math

# Population fold model: logistic regression fitted offline on 44 Imperial ladder rounds
# (32,387 opponent postflop decisions facing a bet; research_modules/fold_benchmark.py).
FOLD_W = (-3.2828, 0.1012, 0.6828, 6.9084, 1.7508, -0.3728, 4.1669, -0.7292, 1.4841, -0.2681,
          0.0451, -0.0096, 0.0221, -0.0453, 0.0915, 0.3552, 0.2819, -0.2845)
OFFSET_K, OFFSET_CAP = 5.0, 1.0   # per-seat logit offset: prior strength, hard cap (about +-0.23 at p=0.5)
L5, L21 = math.log(5.0), math.log(21.0)


def fold_x(street, due, pot, frac, raised, live, in_pos, eff, stack, paired, suit, run, high, vs_hero, pf_aggr):
    """17 bounded features; pot includes every chip committed so far (the bet faced included)."""
    return (street == 2, street == 3, due / (pot + due), math.log1p(min(frac, 4.0)) / L5, raised,
            (live - 2) / 6, in_pos, math.log1p(min(eff / max(pot, 1), 20.0)) / L21, due >= stack,
            paired, suit == 3, suit >= 4, run == 3, run >= 4, high / 12, vs_hero, pf_aggr)


class FoldModel:
    """P(seat folds to the bet it faces) = sigmoid(population logit + shrunk per-seat offset)."""

    def __init__(self, seats):
        self.resid = [0.0] * seats   # sum(folded - p_population)
        self.info = [0.0] * seats    # sum(p (1 - p))

    @staticmethod
    def logit(x):
        return FOLD_W[0] + sum(w * v for w, v in zip(FOLD_W[1:], x))

    def predict(self, seat, x):
        off = max(-OFFSET_CAP, min(OFFSET_CAP, self.resid[seat] / (self.info[seat] + OFFSET_K)))
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, self.logit(x) + off))))

    def observe(self, seat, x, folded):
        """Call from on_hand_end for every opponent decision that faced a postflop bet."""
        p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, self.logit(x)))))
        self.resid[seat] += folded - p
        self.info[seat] += p * (1.0 - p)
