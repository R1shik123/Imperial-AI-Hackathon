"""What do villains' betting lines say about their hands? Measured from ladder showdowns.

1. Shown-strength tables for river bets by line (size, earlier big streets, raise vs bet).
2. Per-bot sizing tells: does bet size track hand strength, and how few sizes does each bot use?
3. A bluff-catch model: P(the caller wins | caller's hand, bettor's line), fitted across rounds,
   then applied to our own terminal river calls as a fold/call counterfactual (exact for
   the call -> fold switch, because a terminal river call has no later decisions).

    python3 research_modules/line_strength.py hands
"""
import collections
import glob
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import fold_benchmark as fb  # noqa: E402  (pure-Python logistic regression)
from replay_dataset import shown_tier, texture  # noqa: E402

STREET = {'flop': 1, 'turn': 2, 'river': 3}


def tier_class(t):
    return 0 if t < 0.48 else 1 if t < 0.75 else 2 if t < 1.0 else 3


CLASSES = ('weak (<top pair)', 'medium (top pair..fake 2p)', 'strong (2p..set)', 'nutted (straight+)')


def walk(hand):
    """Per-action records with the actor's own bet size."""
    n = len(hand['start_stacks'])
    stacks, bb = hand['start_stacks'], hand['bb']
    contrib, bets = [0] * n, [0] * n
    folded = set()
    street = level = raises = 0
    out = []
    for ev in hand['events']:
        k = ev[0]
        if k == 'board':
            street, bets, level, raises = STREET[ev[1]], [0] * n, 0, 0
        elif k == 'post':
            bets[ev[1]] += ev[2]
            contrib[ev[1]] += ev[2]
            level = max(level, bets[ev[1]])
        elif k == 'refund':
            bets[ev[1]] -= ev[2]
            contrib[ev[1]] -= ev[2]
        elif k == 'act':
            s, a, amt = ev[1], ev[2], ev[3]
            due = min(stacks[s] - contrib[s], level - bets[s])
            pot = sum(contrib)
            rec = {'seat': s, 'street': street, 'action': a, 'due': due, 'pot': pot, 'raises': raises,
                   'live': n - len(folded), 'frac': 0.0, 'allin': False}
            if a == 'fold':
                folded.add(s)
            elif a in ('call', 'raise'):
                added = amt if a == 'call' else amt - bets[s]
                if a == 'raise':
                    rec['frac'] = (amt - level) / max(bb, pot + due)
                    raises += 1
                bets[s] += added
                contrib[s] += added
                level = max(level, bets[s])
                rec['allin'] = contrib[s] >= stacks[s]
            out.append(rec)
    return out, contrib


def size_bucket(f):
    return 0 if f < 0.4 else 1 if f < 0.75 else 2 if f < 1.1 else 3


SIZES = ('<0.4 pot', '0.4-0.75', '0.75-1.1', '>1.1 / overbet')


def main(folder):
    river_bets = []          # (round, name, size_frac, big_before, was_raise, live, tier, allin)
    calls = []               # bluff-catch samples
    per_bot = collections.defaultdict(list)
    for ri, path in enumerate(sorted(glob.glob(os.path.join(folder, '*.json')))):
        data = json.load(open(path))
        hero, names = data['seat'], data['players']
        stat = collections.defaultdict(lambda: [0, 0, 0])  # seat: river bets, shown, shown weak
        for hi, hand in enumerate(data['hands']):
            acts, contrib = walk(hand)
            board = hand['board']
            if len(board) < 5:
                continue
            shown = {int(s): hand['hole'][s] for s in hand['showdown']}
            if str(hero) in hand['hole']:
                shown.setdefault(hero, hand['hole'][str(hero)])
            tiers = {s: shown_tier(c, board) for s, c in shown.items()}
            awards = collections.Counter()
            for ev in hand['events']:
                if ev[0] == 'win':
                    awards[ev[1]] += ev[2]
            paired, suit, run, high = texture(board)
            river = [a for a in acts if a['street'] == 3]
            # earlier big streets (own raise increment >= 0.5 pot faced), per seat
            big = collections.Counter()
            for a in acts:
                if a['action'] == 'raise' and 1 <= a['street'] <= 2 and a['frac'] >= 0.5:
                    big[a['seat']] |= 1 << a['street']
            last_raise = None
            for a in river:
                if a['action'] == 'raise':
                    last_raise = a
                    if a['seat'] in tiers and a['seat'] != hero:
                        t = tiers[a['seat']]
                        rec = (ri, names[a['seat']], a['frac'], bin(big[a['seat']]).count('1'),
                               a['raises'] > 0, a['live'], t, a['allin'])
                        river_bets.append(rec)
                        per_bot[names[a['seat']]].append((a['frac'], t))
                elif a['action'] == 'call' and last_raise is not None and a['live'] == 2:
                    b, c = last_raise['seat'], a['seat']
                    later = [x for x in river if x is not a and river.index(x) > river.index(a)]
                    if later or b not in tiers or c not in tiers:
                        continue
                    st = stat[b]
                    calls.append({
                        'round': ri, 'hero': c == hero, 'caller_tier': tiers[c], 'value': awards[c] - a['due'],
                        'price': a['due'] / (a['pot'] + a['due']), 'won': float(awards[c] > a['due']),
                        'x': [a['due'] / (a['pot'] + a['due']),
                              math.log1p(min(last_raise['frac'], 4.0)) / math.log(5),
                              min(tiers[c], 1.3), float(tiers[c] >= 0.75), float(tiers[c] < 0.48),
                              bin(big[b]).count('1') / 2, float(last_raise['raises'] > 0),
                              float(last_raise['allin']), float(paired), float(suit >= 3), float(run >= 4),
                              (st[2] + 0.3 * 4) / (st[1] + 4) - 0.3,       # bettor's shown-weak rate so far
                              (st[0] + 0.25 * 10) / (hi + 1 + 10) * 4 - 1],  # bettor's river-bet rate so far
                    })
            # on_hand_end: update the per-seat river stats for later hands of this round
            for a in river:
                if a['action'] == 'raise':
                    stat[a['seat']][0] += 1
                    if a['seat'] in tiers:
                        stat[a['seat']][1] += 1
                        stat[a['seat']][2] += tiers[a['seat']] < 0.48

    print(f'{len(river_bets)} villain river bets/raises with the bettor shown at showdown')
    print('\n1. Shown strength by river bet size (villains, population):')
    print('   size            n    ' + '  '.join(f'{c[:8]:>8s}' for c in CLASSES))
    for b in range(4):
        rows = [r for r in river_bets if size_bucket(r[2]) == b]
        cnt = collections.Counter(tier_class(r[6]) for r in rows)
        print(f'   {SIZES[b]:14s} {len(rows):5d}  ' + '  '.join(f'{cnt[k] / max(1, len(rows)):8.2f}' for k in range(4)))
    print('   by earlier big streets (0/1/2) and raise-vs-bet:')
    for key, lab in ((lambda r: r[3] == 0, 'no earlier big bet'), (lambda r: r[3] == 1, '1 earlier big street'),
                     (lambda r: r[3] == 2, '2 earlier big streets'), (lambda r: r[4], 'river raise (facing a bet)'),
                     (lambda r: r[7], 'river all-in'), (lambda r: r[5] >= 3, 'multiway (3+ live)')):
        rows = [r for r in river_bets if key(r)]
        cnt = collections.Counter(tier_class(r[6]) for r in rows)
        print(f'   {lab:26s} {len(rows):5d}  ' + '  '.join(f'{cnt[k] / max(1, len(rows)):8.2f}' for k in range(4)))

    print('\n2. Sizing tells per bot (>= 25 shown river bets): rank correlation size~strength, sizes used')
    tells = []
    for name, rows in per_bot.items():
        if len(rows) < 25:
            continue
        rho = spearman([r[0] for r in rows], [r[1] for r in rows])
        sizes = collections.Counter(round(r[0], 2) for r in rows)
        top3 = sum(c for _, c in sizes.most_common(3)) / len(rows)
        small = [r[1] for r in rows if r[0] < 0.6]
        large = [r[1] for r in rows if r[0] >= 0.6]
        weak_small = sum(t < 0.48 for t in small) / max(1, len(small))
        weak_large = sum(t < 0.48 for t in large) / max(1, len(large))
        tells.append((rho, name, len(rows), top3, weak_small, len(small), weak_large, len(large)))
    tells.sort(reverse=True)
    for rho, name, n, top3, ws, ns, wl, nl in tells:
        print(f'   {name[:24]:24s} n={n:3d} rho={rho:+.2f} top-3 sizes cover {top3:.2f}  '
              f'weak share: small bets {ws:.2f} (n={ns}), big bets {wl:.2f} (n={nl})')
    pos = sum(1 for t in tells if t[0] > 0.1)
    print(f'   {pos} of {len(tells)} bots bet bigger with stronger hands (rho > 0.1)')

    print(f'\n3. Bluff-catch model on {len(calls)} terminal heads-up river calls with both hands shown '
          f'({sum(c["hero"] for c in calls)} ours)')
    base_cols = [0, 2, 3, 4]                     # price + caller strength only
    full_cols = list(range(len(calls[0]['x'])))  # + bettor's line, board, bettor's history
    folds = 4
    pb, pf = [0.0] * len(calls), [0.0] * len(calls)
    for f in range(folds):
        tr = [c for c in calls if c['round'] % folds != f]
        wb = fb.fit_lr([c['x'] for c in tr], [c['won'] for c in tr], base_cols)
        wf = fb.fit_lr([c['x'] for c in tr], [c['won'] for c in tr], full_cols)
        for i, c in enumerate(calls):
            if c['round'] % folds == f:
                pb[i] = fb.lr_pred(wb, c['x'], base_cols)
                pf[i] = fb.lr_pred(wf, c['x'], full_cols)
    for lab, p in (('caller hand + price', pb), ('+ bettor line & history', pf)):
        ll = -sum(c['won'] * math.log(max(1e-6, q)) + (1 - c['won']) * math.log(max(1e-6, 1 - q))
                  for c, q in zip(calls, p)) / len(calls)
        print(f'   {lab:26s} log-loss {ll:.4f}  AUC {auc(p, [c["won"] for c in calls]):.3f}')
    print('   Counterfactual on OUR terminal river calls (fold when predicted win < price + margin):')
    ours = [(c, q) for c, q in zip(calls, pf) if c['hero']]
    total = sum(c['value'] for c, _ in ours)
    print(f'   our calls: {len(ours)}, realised value of calling {total / 20:+.0f} bb')
    for margin in (0.0, 0.03, 0.06):
        flipped = [c for c, q in ours if q < c['price'] + margin]
        saved = -sum(c['value'] for c in flipped)
        lost_wins = sum(1 for c in flipped if c['won'])
        print(f'   margin {margin:.2f}: fold {len(flipped):3d} calls ({lost_wins} were winners), '
              f'chips saved {saved / 20:+.0f} bb')
    wf = fb.fit_lr([c['x'] for c in calls], [c['won'] for c in calls], full_cols)
    names = ['price', 'bet_size', 'caller_tier', 'caller_strong', 'caller_weak', 'earlier_big', 'raise',
             'allin', 'paired', 'flush3', 'run4', 'bettor_weak_rate', 'bettor_bet_rate']
    print('   full-data weights: bias %+.2f, ' % wf[0] + ', '.join(f'{n}={w:+.2f}' for n, w in zip(names, wf[1:])))
    return river_bets, calls, wf


def spearman(a, b):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra))
    vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return cov / (va * vb) if va and vb else 0.0


def auc(p, y):
    pairs = sorted(zip(p, y))
    pos = sum(y)
    neg = len(y) - pos
    rank_sum = sum(i + 1 for i, (_, t) in enumerate(pairs) if t)
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg) if pos and neg else float('nan')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'hands')
