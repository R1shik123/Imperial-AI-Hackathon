"""Agent B: transfer check of the B1 fold-only river rule on real ladder replays (hero's own decisions).

Ladder records show only our hole cards, but a heads-up river call closes the action, so the value of
that call is still exact from our recorded chip result:
    gain_call = result + contrib_before     (folding instead would have lost exactly contrib_before)
Features are computed exactly as river_dataset.py does, from public actions and our own cards.
Usage: python ladder_b1.py <hands_dir> <model_b1.json> [version ...]
"""
import glob, json, math, os, sys, collections as C

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'frozen'))
from river_dataset import tier_of, board_feats, STREETS

m = json.load(open(sys.argv[2]))
BETA, TIERS = m['M1'], m['tiers']
VERS = {int(v) for v in sys.argv[3:]} or None


def tb(t):
    return next(nm for lo, hi, nm in TIERS if lo <= t < hi)


def feats(r):
    nm = tb(r['tier'])
    f = [1.0] + [1.0 if nm == t else 0.0 for _, _, t in TIERS[1:]]
    f += [math.log(max(0.05, r['bet_frac'])), r['is_raise'], r['b_large_turn'], r['b_large_flop'],
          float(r['b_large_turn'] and r['b_large_flop']), r['b_pre_aggr'], r['paired'], r['flush3'],
          r['straight3'], float(r['seats'] == 8), r['allin']]
    return f


def p_share(r):
    z = sum(b * x for b, x in zip(BETA, feats(r)))
    return 1 / (1 + math.exp(-z))


rows = []
rounds = C.Counter()
for f in sorted(glob.glob(os.path.join(sys.argv[1], 'saturday_r*.json'))):
    d = json.load(open(f)); hero = d['seat']; v = d['round']['version']
    if VERS and v not in VERS: continue
    rounds[v] += 1
    for h in d['hands']:
        n = len(h['start_stacks']); contrib = [0] * n; bets = [0] * n; folded = set(); street = 0; board = []
        large = [[0] * 4 for _ in range(n)]; pre_aggr = None
        for ev in h['events']:
            k = ev[0]
            if k == 'post': bets[ev[1]] += ev[2]; contrib[ev[1]] += ev[2]
            elif k == 'board': street = STREETS[ev[1]]; board = ev[2]; bets = [0] * n
            elif k == 'refund': bets[ev[1]] -= ev[2]; contrib[ev[1]] -= ev[2]
            elif k == 'act':
                s, a, amt = ev[1], ev[2], ev[3]
                live = [i for i in range(n) if i not in folded]
                to_call = max(bets) - bets[s]
                if s == hero and street == 3 and len(live) == 2 and to_call > 0 and a in ('call', 'fold'):
                    bettor = next(i for i in live if i != s)
                    pot = sum(contrib); rem = h['start_stacks'][s] - contrib[s]
                    call_amt = min(to_call, rem); final_pot = pot - (to_call - call_amt) + call_amt
                    tier, cat = tier_of(h['hole'][str(s)], board)
                    r = dict(round=f, v=v, action=a, tier=tier, price=call_amt / final_pot,
                             bet_frac=(bets[bettor] - bets[s]) / max(1, pot - (bets[bettor] - bets[s])),
                             is_raise=int(bets[s] > 0), allin=int(call_amt >= rem), seats=n,
                             b_large_flop=large[bettor][1], b_large_turn=large[bettor][2],
                             b_pre_aggr=int(pre_aggr == bettor), contrib_before=contrib[s], **board_feats(board))
                    if a == 'call':
                        r['gain_call'] = h['results'][s] + contrib[s]
                    r['opp_allin'] = int(h['start_stacks'][bettor] - contrib[bettor] <= 0)
                    rows.append(r)
                if a == 'fold': folded.add(s)
                elif a == 'call': bets[s] += amt; contrib[s] += amt
                elif a == 'raise':
                    pot_faced = sum(contrib) + (max(bets) - bets[s])
                    if street >= 1 and amt - max(bets) >= 0.5 * max(1, pot_faced - (max(bets) - bets[s])):
                        large[s][street] = 1
                    if street == 0: pre_aggr = s
                    contrib[s] += amt - bets[s]; bets[s] = amt

print(f'rounds by version: {dict(sorted(rounds.items()))}')
calls = [r for r in rows if r['action'] == 'call']
print(f'hero terminal HU river decisions {len(rows)}: calls {len(calls)}, folds {len(rows) - len(calls)}')
elig = [r for r in calls if 0.30 <= r['tier'] < 0.90 and not r['opp_allin']]
fire = [r for r in elig if p_share(r) < r['price']]
per = C.defaultdict(float)
for r in fire: per[r['round']] += -r['gain_call']
allr = sorted({r['round'] for r in rows})
vals = [per.get(k, 0.0) / 20 / 10 for k in allr]  # bb/100 per 1000-hand round
mu = sum(vals) / max(1, len(vals)); sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / max(1, len(vals) - 1))
print(f'eligible calls (0.30<=tier<0.90): {len(elig)}; B1 would fold {len(fire)} ({len(fire)/max(1,len(allr))/1:.1f}/round)')
won = [r for r in fire if r['gain_call'] > 0]
print(f'  of the folded: {len(won)} were winning calls (lost {sum(r["gain_call"] for r in won)/20:.0f} bb), '
      f'{len(fire)-len(won)} losing calls (saved {-sum(r["gain_call"] for r in fire if r["gain_call"] <= 0)/20:.0f} bb)')
print(f'  B1 delta vs actual: {mu:+.2f} ± {sd/math.sqrt(max(1,len(vals))):.2f} bb/100 over {len(allr)} rounds')
print(f'  eligible calls not folded: n={len(elig)-len(fire)}, mean gain {sum(r["gain_call"] for r in elig if r not in fire)/20/max(1,len(elig)-len(fire)):+.2f} bb/call')
print(f'  eligible calls folded:     mean gain {sum(r["gain_call"] for r in fire)/20/max(1,len(fire)):+.2f} bb/call, '
      f'mean p {sum(p_share(r) for r in fire)/max(1,len(fire)):.3f} vs price {sum(r["price"] for r in fire)/max(1,len(fire)):.3f}, '
      f'actual win rate {sum(r["gain_call"] > 0 for r in fire)/max(1,len(fire)):.3f}')
by = C.defaultdict(lambda: [0, 0.0, 0])
for r in fire:
    b = by[tb(r['tier'])]; b[0] += 1; b[1] += -r['gain_call'] / 20; b[2] += r['gain_call'] > 0
print('  by tier: ' + '  '.join(f'{k} n={n} saved={s:+.0f}bb wins={w}' for k, (n, s, w) in sorted(by.items())))
# calibration of the pooled model on ladder calls (share proxy: winning call)
bins = C.defaultdict(lambda: [0, 0.0, 0.0])
for r in elig:
    p = p_share(r); b = min(9, int(p * 10)); bins[b][0] += 1; bins[b][1] += p; bins[b][2] += r['gain_call'] > 0
print('  calibration on eligible ladder calls: ' + ' '.join(f'[{b/10:.1f}: n={n} p={sp/n:.2f} won={so/n:.2f}]' for b, (n, sp, so) in sorted(bins.items())))
