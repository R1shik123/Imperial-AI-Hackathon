"""Agent B: price terminal heads-up river calls. Pure standard library.

Models of E[pot share | public decision-time features + own tier]:
  M0  tier-only        (bucketed tier, intercepts only)
  M1  pooled prior     (tier buckets + price/size/line/board features)
  M2  M1 + capped per-seat shift from earlier-hands-only evidence about the bettor (Beta-shrunk)
Policy for a model: call iff p * final_pot - call_amt > 0, i.e. p > price. Only v6 call/fold decisions are
re-decided; v6 raises stay. Sets and better (tier >= 0.93) are guarded: always keep v6's action.

Splits: whole-round. Train on the first 70% of rounds (sorted by seed) of the training fields.
Test A = last 30% of rounds of training fields. Test B = held-out families never used in fitting.
Chip deltas are exact (terminal river), reported per 100 hands with a per-round SE.

Usage: python river_model.py data.jsonl [--holdout exploiters,tough] [--cap 0.6]
"""
import json, math, sys, random, collections as C, argparse

ap = argparse.ArgumentParser()
ap.add_argument('data')
ap.add_argument('--holdout', default='exploiters,tough')
ap.add_argument('--cap', type=float, default=0.6, help='max |logit shift| from seat evidence')
ap.add_argument('--prior-n', type=float, default=8.0, help='Beta prior strength for seat evidence')
ap.add_argument('--hero-only-fit', action='store_true', help='fit only on our own decisions')
ap.add_argument('--export', default=None)
ap.add_argument('--only-fold', action='store_true', help='policy may only turn v6 calls into folds')
ap.add_argument('--max-tier', type=float, default=0.90, help='keep v6 action at or above this tier')
ap.add_argument('--margin', type=float, default=0.0, help='fold only if p < price - margin')
ap.add_argument('--brief', action='store_true')
ap.add_argument('--min-tier', type=float, default=-9, help='keep v6 action below this tier')
a = ap.parse_args()
HOLD = set(a.holdout.split(','))

rows = [json.loads(l) for l in open(a.data)]
for r in rows:
    r['fam'] = r['field'].rsplit('_s', 1)[0]

TIERS = [(-1, 0.115, 'air'), (0.115, 0.30, 'boardish'), (0.30, 0.50, 'midpair'), (0.50, 0.65, 'toppair'),
         (0.65, 0.80, 'board2p'), (0.80, 0.90, 'twopair'), (0.90, 9, 'set+')]


def tb(t):
    for lo, hi, nm in TIERS:
        if lo <= t < hi:
            return nm


# pooled base rates of bettor evidence (used for shrinkage centre), computed on training rows only
def seat_feats(ev, base):
    shown = ev.get('river_bet_shown', 0)
    weak = ev.get('river_bet_shown_weak', 0)
    hands = max(1, ev.get('hands', 0))
    rb = ev.get('river_bets', 0)
    pw = (weak + a.prior_n * base['weak']) / (shown + a.prior_n)
    pr = (rb + 4 * a.prior_n * base['rbet']) / (hands + 4 * a.prior_n)
    lg = lambda p: math.log(p / (1 - p))
    return [lg(pw) - lg(base['weak']), lg(pr) - lg(base['rbet'])]


def base_feats(r):
    f = [1.0]
    nm = tb(r['tier'])
    for _, _, t in TIERS[1:]:
        f.append(1.0 if nm == t else 0.0)
    f += [math.log(max(0.05, r['bet_frac'])), float(r['is_raise']), float(r['b_large_turn']), float(r['b_large_flop']),
          float(r['b_large_turn'] and r['b_large_flop']), float(r['b_pre_aggr']), float(r['paired']), float(r['flush3']),
          float(r['straight3']), float(r['seats'] == 8), float(r['allin'])]
    return f


def tier_only(r):
    nm = tb(r['tier'])
    return [1.0] + [1.0 if nm == t else 0.0 for _, _, t in TIERS[1:]]


def fit(X, y, w=None, l2=1.0, iters=15):
    """Logistic regression with fractional targets by Newton's method (pure python)."""
    k = len(X[0]); beta = [0.0] * k
    w = w or [1.0] * len(X)
    for _ in range(iters):
        g = [0.0] * k; H = [[0.0] * k for _ in range(k)]
        for x, t, wi in zip(X, y, w):
            z = sum(b * xi for b, xi in zip(beta, x)); p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            d = (p - t) * wi; s = p * (1 - p) * wi
            for i in range(k):
                if x[i] == 0: continue
                g[i] += d * x[i]
                xi = x[i] * s
                for j in range(k):
                    if x[j]: H[i][j] += xi * x[j]
        for i in range(1, k):
            g[i] += l2 * beta[i]; H[i][i] += l2
        H[0][0] += 1e-6
        step = solve(H, g)
        beta = [b - s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-7: break
    return beta


def solve(A, b):
    n = len(b); M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c])); M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12: continue
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(n)]


def pred(beta, x):
    z = sum(b * xi for b, xi in zip(beta, x)); return 1 / (1 + math.exp(-max(-30, min(30, z))))


# split
by_field = C.defaultdict(set)
for r in rows: by_field[r['field']].add(r['rseed'])
train_rounds = set()
for f, seeds in by_field.items():
    if f.rsplit('_s', 1)[0] in HOLD: continue
    s = sorted(seeds); train_rounds |= {(f, x) for x in s[:int(0.7 * len(s))]}
for r in rows:
    fam = r['fam']
    r['split'] = 'B' if fam in HOLD else ('train' if (r['field'], r['rseed']) in train_rounds else 'A')

train = [r for r in rows if r['split'] == 'train' and (r['actor_is_hero'] or not a.hero_only_fit)]
# shrinkage centres from training rows' evidence at decision time (pooled)
tot = C.Counter()
for r in train:
    e = r['ev_bettor']; tot['shown'] += e.get('river_bet_shown', 0); tot['weak'] += e.get('river_bet_shown_weak', 0)
    tot['hands'] += e.get('hands', 0); tot['rb'] += e.get('river_bets', 0)
base = dict(weak=min(0.9, max(0.05, tot['weak'] / max(1, tot['shown']))), rbet=min(0.5, max(0.01, tot['rb'] / max(1, tot['hands']))))

y = [r['share'] for r in train]
b0 = fit([tier_only(r) for r in train], y)
b1 = fit([base_feats(r) for r in train], y)
X2 = [base_feats(r) + seat_feats(r['ev_bettor'], base) for r in train]
b2 = fit(X2, y, l2=3.0)


def p2(r):
    sf = seat_feats(r['ev_bettor'], base)
    z_base = sum(b * x for b, x in zip(b1, base_feats(r)))
    shift = sum(b * x for b, x in zip(b2[-2:], sf))
    shift = max(-a.cap, min(a.cap, shift))
    return 1 / (1 + math.exp(-(z_base + shift)))


MODELS = {'M0 tier-only': lambda r: pred(b0, tier_only(r)), 'M1 pooled': lambda r: pred(b1, base_feats(r)),
          'M2 pooled+seat(capped)': p2}


def logloss(ps, ys):
    e = 1e-6
    return -sum(t * math.log(max(e, p)) + (1 - t) * math.log(max(e, 1 - p)) for p, t in zip(ps, ys)) / len(ys)


def evaluate(name, subset):
    hero = [r for r in subset if r['actor_is_hero'] and r['action'] in ('call', 'fold')]
    rounds = C.defaultdict(float); nrounds = {(r['field'], r['rseed']) for r in subset}
    out = {}
    if not subset or not hero:
        print(f'\n=== {name}: no decisions'); return out
    print(f'\n=== {name}: {len(subset)} decisions ({len(hero)} hero call/fold), {len(nrounds)} rounds')
    if not a.brief: print('  logloss (all seats):  ' + '  '.join(f'{m} {logloss([f(r) for r in subset], [r["share"] for r in subset]):.4f}' for m, f in MODELS.items())
          + f'  const {logloss([0.5]*len(subset), [r["share"] for r in subset]):.4f}')
    for m, f in MODELS.items():
        per = C.defaultdict(float); changed = C.Counter(); ctrl = C.Counter()
        for r in hero:
            if r['tier'] >= a.max_tier or r['tier'] < a.min_tier:
                continue
            p = f(r)
            if a.only_fold:
                new = 'fold' if (r['action'] == 'call' and p < r['price'] - a.margin) else r['action']
            else:
                new = 'call' if p > r['price'] + a.margin else ('fold' if p < r['price'] - a.margin else r['action'])
            if new == r['action']: continue
            delta = r['gain_call'] if new == 'call' else -r['gain_call']
            per[(r['field'], r['rseed'])] += delta
            changed[(r['action'] + '->' + new)] += 1
            if new == 'fold' and r['gain_call'] > 0: ctrl['lost_profitable_calls'] += 1; ctrl['lost_bb'] += r['gain_call'] / 20
            if new == 'fold' and r['gain_call'] <= 0: ctrl['saved_bad_calls'] += 1; ctrl['saved_bb'] += -r['gain_call'] / 20
            if new == 'call' and r['gain_call'] > 0: ctrl['new_good_calls'] += 1
            if new == 'call' and r['gain_call'] <= 0: ctrl['new_bad_calls'] += 1
        vals = [per.get(k, 0.0) / 20 / 1000 * 100 for k in nrounds]  # bb/100 per round (1000 hands each)
        mu = sum(vals) / len(vals); sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / max(1, len(vals) - 1))
        se = sd / math.sqrt(len(vals))
        if not a.brief or m.startswith('M1'): print(f'  {m:24s} delta vs v6 {mu:+6.2f} ± {se:4.2f} bb/100 | changes {dict(changed)} | {dict((k, round(v, 1)) for k, v in ctrl.items())}')
        out[m] = (mu, se)
    return out


def calib(subset, f, label):
    bins = C.defaultdict(lambda: [0, 0.0, 0.0])
    for r in subset:
        p = f(r); b = min(9, int(p * 10)); bins[b][0] += 1; bins[b][1] += p; bins[b][2] += r['share']
    print(f'  calibration {label}: ' + ' '.join(f'[{b/10:.1f}: n={n} p={sp/n:.2f} obs={so/n:.2f}]' for b, (n, sp, so) in sorted(bins.items())))


print(f'rows {len(rows)}; train {len(train)}; base weak-shown rate {base["weak"]:.3f}, river-bet rate {base["rbet"]:.3f}')
print('M1 coefficients:', [round(b, 3) for b in b1])
print('M2 seat coefficients (weak-shown logit, river-bet-rate logit):', [round(b, 3) for b in b2[-2:]])
A_ = [r for r in rows if r['split'] == 'A']; B_ = [r for r in rows if r['split'] == 'B']
evaluate('Test A: later rounds, training families', A_)
calib(A_, MODELS['M1 pooled'], 'M1 test A')
evaluate('Test B: held-out families ' + a.holdout, B_)
calib(B_, MODELS['M1 pooled'], 'M1 test B')
for fam in sorted({r['fam'] for r in rows}):
    sub = [r for r in rows if r['fam'] == fam and r['split'] != 'train']
    if sub: evaluate(f'by family {fam} (non-train rounds)', sub)
if a.export:
    json.dump(dict(features_base=['intercept'] + [t for _, _, t in TIERS[1:]] + ['log_bet_frac', 'is_raise', 'b_large_turn', 'b_large_flop', 'b_large_both', 'b_pre_aggr', 'paired', 'flush3', 'straight3', 'eight_seats', 'allin'],
                   tiers=TIERS, M0=b0, M1=b1, M2_seat=b2[-2:], base=base, cap=a.cap, prior_n=a.prior_n), open(a.export, 'w'), indent=1)
