"""Offline test: do ML fold predictors beat bot.py's Bayesian response posteriors?

Every prediction uses only earlier hands of the same round (bot.py learns in on_hand_end).
Offline models are fitted on the other rounds (4 interleaved folds by round).

    python3 research_modules/fold_benchmark.py hands
"""
import math
import sys

from replay_dataset import load_rounds

LOG5, LOG21 = math.log(5), math.log(21)


def posterior(s, n, mean, k):
    return (s + k * mean) / (n + k)


def bucket(frac):
    return 0 if frac * 3 <= 1 else 1 if frac * 3 <= 2 else 2


class Seat:
    def __init__(self):
        self.resp = [[0, 0, 0] for _ in range(4)]
        self.river = [[0, 0, 0] for _ in range(3)]
        self.hands = self.vpip = 0
        self.acted = self.aggr = 0

    def fold_rate(self, street):
        f, c, r = self.resp[street]
        return posterior(f, f + c + r, 0.47, 16)

    def bot_fold(self, street, frac):
        fold = self.fold_rate(street)
        if street == 3:
            f, c, r = self.river[bucket(frac)]
            fold = posterior(f, f + c + r, fold, 12)
        return fold

    def pooled_fold(self):
        f = sum(x[0] for x in self.resp)
        n = sum(sum(x) for x in self.resp)
        return posterior(f, n, 0.47, 16)


def features(d, seat, hero):
    """The shared 20-feature vector (all bounded); see docs/ML_SCOUT_CYCLE_2.md, Step 2."""
    paired, suit, run, high = d['texture']
    pot, due = d['pot'], d['due']
    return [
        d['street'] == 2, d['street'] == 3,
        due / (pot + due),
        math.log1p(min(d['bet_frac'], 4.0)) / LOG5,
        d['raises'] >= 2 or d['invested_street'] > 0,
        (d['n_live'] - 2) / 6,
        d['in_position'],
        math.log1p(min(d['eff_stack'] / max(pot, 1), 20.0)) / LOG21,
        due >= d['stack'],
        paired, suit == 3, suit >= 4, run == 3, run >= 4, high / 12,
        d['aggressor'] == hero,
        d['pre_aggressor'] == d['seat'],
        seat.pooled_fold() - 0.47,
        posterior(seat.vpip, seat.hands, 0.30, 20) - 0.30,
        posterior(seat.aggr, seat.acted, 0.23, 30) - 0.23,
    ]


def build(rounds):
    rows = []  # (round, hand, seat, x, y, flags, bot_pred, bot_pred_sized)
    for ri, rnd in enumerate(rounds):
        hero = rnd['hero']
        seats = None
        for hi, hand in enumerate(rnd['hands']):
            if seats is None:
                seats = [Seat() for _ in range(hand['seats'])]
            for d in hand['decisions']:
                s = d['seat']
                if d['street'] and d['due'] > 0 and s != hero:
                    st = seats[s]
                    pred = st.bot_fold(d['street'], d['bet_frac'])
                    sized = pred + (0.16 * (d['bet_frac'] - 0.55) if d['street'] == 3 else 0.0)
                    vs_hero = d['aggressor'] == hero
                    flags = {'all': True, 'vs_hero': vs_hero, 'vs_hero_hu': vs_hero and d['n_live'] == 2,
                             'river_vs_hero_hu': vs_hero and d['n_live'] == 2 and d['street'] == 3,
                             'early': hi < 200}
                    rows.append((ri, hi, s, [float(v) for v in features(d, st, hero)],
                                 float(d['action'] == 'fold'), flags, pred, min(0.98, max(0.02, sized))))
            # on_hand_end: update every seat's counts from the whole hand
            live = hand['seats']
            for d in hand['decisions']:
                st = seats[d['seat']]
                if d['street']:
                    st.acted += 1
                    st.aggr += d['action'] == 'raise'
                    if d['due'] > 0 and d['action'] in ('fold', 'call', 'raise'):
                        move = 0 if d['action'] == 'fold' else 1 if d['action'] == 'call' else 2
                        st.resp[d['street']][move] += 1
                        if d['street'] == 3 and d['raises'] == 1 and d['n_live'] == 2:
                            st.river[bucket(d['bet_frac'])][move] += 1
            for s in range(hand['seats']):
                if any(d['seat'] == s for d in hand['decisions']) or s in (hand['hero'],):
                    seats[s].hands += 1
                    seats[s].vpip += s in hand['vpip']
    return rows


def sigmoid(z):
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def fit_lr(X, y, cols, ridge=1.0, iters=7):
    """Newton/IRLS logistic regression, pure Python. Returns [bias] + weights for cols."""
    d = len(cols) + 1
    w = [0.0] * d
    data = [([1.0] + [x[c] for c in cols], t) for x, t in zip(X, y)]
    for _ in range(iters):
        g = [0.0] * d
        H = [[0.0] * d for _ in range(d)]
        for i in range(1, d):
            H[i][i] = ridge
            g[i] = ridge * w[i]
        for row, t in data:
            p = sigmoid(sum(a * b for a, b in zip(w, row)))
            e, v = p - t, p * (1 - p)
            for i, ri in enumerate(row):
                if ri:
                    g[i] += e * ri
                    vi = v * ri
                    Hi = H[i]
                    for j in range(i, d):
                        if row[j]:
                            Hi[j] += vi * row[j]
        for i in range(d):
            for j in range(i):
                H[i][j] = H[j][i]
        step = solve(H, g)
        w = [a - b for a, b in zip(w, step)]
    return w


def solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def lr_pred(w, x, cols):
    return sigmoid(w[0] + sum(w[i + 1] * x[c] for i, c in enumerate(cols)))


def online(rows, base, k=10.0, mode='offset', lr=0.08, init=None, cols=None):
    """Per-round online layers on top of base predictions, updated after each hand."""
    out = [0.0] * len(rows)
    i = 0
    while i < len(rows):
        ri = rows[i][0]
        j = i
        while j < len(rows) and rows[j][0] == ri:
            j += 1
        state = {}
        h = i
        while h < j:
            hi = rows[h][1]
            e = h
            while e < j and rows[e][1] == hi:
                e += 1
            for t in range(h, e):  # predict with state from earlier hands
                _, _, s, x, y, _, _, _ = rows[t]
                if mode == 'offset':
                    R, W = state.get(s, (0.0, 0.0))
                    p0 = min(1 - 1e-6, max(1e-6, base[t]))
                    out[t] = sigmoid(math.log(p0 / (1 - p0)) + R / (W + k))
                else:
                    key = s if mode == 'sgd_seat' else 0
                    w = state.setdefault(key, list(init) if init else [-0.35] + [0.0] * len(cols))
                    out[t] = sigmoid(w[0] + sum(w[q + 1] * x[c] for q, c in enumerate(cols)))
            for t in range(h, e):  # on_hand_end update
                _, _, s, x, y, _, _, _ = rows[t]
                if mode == 'offset':
                    R, W = state.get(s, (0.0, 0.0))
                    p0 = base[t]
                    state[s] = (R + y - p0, W + p0 * (1 - p0))
                else:
                    key = s if mode == 'sgd_seat' else 0
                    w = state[key]
                    err = y - sigmoid(w[0] + sum(w[q + 1] * x[c] for q, c in enumerate(cols)))
                    w[0] = max(-3.0, min(3.0, w[0] + lr * err))
                    for q, c in enumerate(cols):
                        w[q + 1] = max(-4.0, min(4.0, w[q + 1] + lr * err * x[c]))
            h = e
        i = j
    return out


def metrics(pred, rows, flag):
    idx = [t for t, r in enumerate(rows) if r[5][flag]]
    if not idx:
        return None
    ll = br = 0.0
    for t in idx:
        p = min(1 - 1e-6, max(1e-6, pred[t]))
        y = rows[t][4]
        ll -= y * math.log(p) + (1 - y) * math.log(1 - p)
        br += (p - y) ** 2
    order = sorted(idx, key=lambda t: pred[t])
    pos = sum(rows[t][4] for t in idx)
    neg = len(idx) - pos
    rank_sum, r = 0.0, 0
    while r < len(order):  # average ranks over ties
        q = r
        while q < len(order) and pred[order[q]] == pred[order[r]]:
            q += 1
        avg = (r + q + 1) / 2
        rank_sum += avg * sum(rows[order[z]][4] for z in range(r, q))
        r = q
    auc = (rank_sum - pos * (pos + 1) / 2) / (pos * neg) if pos and neg else float('nan')
    mean_p = sum(pred[t] for t in idx) / len(idx)
    return len(idx), ll / len(idx), br / len(idx), auc, mean_p - pos / len(idx)


def main(folder):
    rounds = load_rounds(folder)
    rows = build(rounds)
    print(f'{len(rounds)} rounds, {len(rows)} opponent postflop decisions facing a bet')
    ctx = list(range(17))
    full = list(range(20))
    folds = 4
    preds = {name: [0.0] * len(rows) for name in ('const', 'lr_ctx', 'lr_full')}
    weights = {}
    for f in range(folds):
        train = [t for t, r in enumerate(rows) if r[0] % folds != f]
        test = [t for t, r in enumerate(rows) if r[0] % folds == f]
        X = [rows[t][3] for t in train]
        y = [rows[t][4] for t in train]
        mean = sum(y) / len(y)
        wc = fit_lr(X, y, ctx)
        wf = fit_lr(X, y, full)
        weights[f] = (wc, wf)
        for t in test:
            preds['const'][t] = mean
            preds['lr_ctx'][t] = lr_pred(wc, rows[t][3], ctx)
            preds['lr_full'][t] = lr_pred(wf, rows[t][3], full)
    preds['bot_M0'] = [r[6] for r in rows]
    preds['bot_M0_sized'] = [r[7] for r in rows]
    preds['bot_M0+offset'] = online(rows, preds['bot_M0'])
    preds['lr_ctx+offset'] = online(rows, preds['lr_ctx'])
    preds['lr_full+offset'] = online(rows, preds['lr_full'])
    preds['sgd_seat(paste)'] = online(rows, None, mode='sgd_seat', cols=full)
    preds['sgd_table(paste)'] = online(rows, None, mode='sgd_table', cols=full)
    # SGD warm-started from the offline fit of the held-out fold (prior + online)
    warm = [0.0] * len(rows)
    for f in range(folds):
        sub = [r for r in rows if r[0] % folds == f]
        idx = [t for t, r in enumerate(rows) if r[0] % folds == f]
        out = online(sub, None, mode='sgd_table', cols=full, init=weights[f][1], lr=0.01)
        for t, p in zip(idx, out):
            warm[t] = p
    preds['lr_full+sgd_warm'] = warm
    for flag in ('all', 'early', 'vs_hero', 'vs_hero_hu', 'river_vs_hero_hu'):
        print(f'\n[{flag}]  model                n     logloss  brier   AUC    bias')
        for name, p in preds.items():
            m = metrics(p, rows, flag)
            print(f'  {name:22s} {m[0]:6d}  {m[1]:.4f}  {m[2]:.4f}  {m[3]:.3f}  {m[4]:+.3f}')
    names = ['turn', 'river', 'price', 'logfrac', 'facing_raise', 'multiway', 'in_pos', 'spr', 'allin',
             'paired', 'flush3', 'flush4', 'run3', 'run4', 'high', 'vs_hero', 'pf_aggr',
             'seat_fold', 'seat_vpip', 'seat_aggr']
    wf = fit_lr([r[3] for r in rows], [r[4] for r in rows], full)
    print('\nFull-data LR with seat stats (bias first):', round(wf[0], 3))
    print('  ' + ', '.join(f'{n}={w:+.2f}' for n, w in zip(names, wf[1:])))
    wc = fit_lr([r[3] for r in rows], [r[4] for r in rows], ctx)
    print('\nKernel weights (17-feature context model, paste into fold_kernel.FOLD_W):')
    print('FOLD_W = (' + ', '.join(f'{w:.4f}' for w in wc) + ')')
    return rows, preds, wf


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'hands')
