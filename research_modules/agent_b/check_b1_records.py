"""Agent B: audit a recorded paired run of the B1 candidate against v6.

For every round directory pair <root>/[<field>/]candidate/*.json and .../baseline/*.json:
 1. Consistency: recompute B1 from the replay with river_dataset.py features. Every eligible candidate
    river call must have p >= price (otherwise the in-bot features disagree with the offline ones).
 2. Matched-prefix changes: hands whose public history is identical in both arms up to our river
    decision, where the candidate folded and v6 called. Their chip difference is B1's immediate effect.
 3. First divergence per round, its type, and the chip split between the immediate effect and the rest
    (opponent adaptation and later drift).
Usage: python check_b1_records.py <root> [model_b1.json]
"""
import glob, json, math, os, sys, collections as C

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from river_dataset import parse_hand, SeatEvidence

root = sys.argv[1]
m = json.load(open(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, 'model_b1.json')))
BETA, TIERS = m['M1'], m['tiers']


def p_share(r):
    nm = next(n for lo, hi, n in TIERS if lo <= r['tier'] < hi)
    x = [1.0] + [1.0 if nm == t else 0.0 for _, _, t in TIERS[1:]]
    x += [math.log(max(0.05, r['bet_frac'])), r['is_raise'], r['b_large_turn'], r['b_large_flop'],
          float(r['b_large_turn'] and r['b_large_flop']), r['b_pre_aggr'], r['paired'], r['flush3'],
          r['straight3'], float(r['seats'] == 8), r['allin']]
    return 1 / (1 + math.exp(-sum(b * v for b, v in zip(BETA, x))))


def hero_rows(d, f):
    rows = []
    ev = [SeatEvidence() for _ in d['players']]
    meta = dict(field=f, round=0, seed=d['seed'])
    for h in d['hands']:
        out = []
        parse_hand(h, ev, d['seat'], meta, out)
        rows += [r for r in out if r['actor_is_hero']]
    return rows


def eligible(r):
    return 0.30 <= r['tier'] < 0.90 and not r['opp_allin']


def result(h, s):
    return h['end'][s] - h['stacks'][s]


tot = C.Counter()
per_field = C.defaultdict(lambda: C.Counter())
for cf in sorted(glob.glob(os.path.join(root, '**', 'candidate', '*.json'), recursive=True)):
    bf = cf.replace(os.sep + 'candidate' + os.sep, os.sep + 'baseline' + os.sep)
    if not os.path.exists(bf):
        continue
    field = os.path.relpath(cf, root).split(os.sep)[0]
    field = field if field != 'candidate' else '-'
    c, b = json.load(open(cf)), json.load(open(bf))
    s = c['seat']
    assert b['seat'] == s and len(c['hands']) == len(b['hands'])
    k = per_field[field]
    k['rounds'] += 1
    k['timeouts_c'] += c['round']['CANDIDATE']['timeouts']; k['timeouts_b'] += b['round']['CANDIDATE']['timeouts']
    k['chips_diff'] += c['round']['CANDIDATE']['chips'] - b['round']['CANDIDATE']['chips']
    cand_folds = {}
    for r in hero_rows(c, field):
        if r['action'] == 'fold':
            cand_folds[r['hand']] = r
        if r['action'] == 'call' and eligible(r):
            k['cand_elig_calls'] += 1
            if p_share(r) < r['price'] - 1e-9:
                k['VIOLATION_call_below_price'] += 1
        if r['action'] == 'fold' and eligible(r) and p_share(r) < r['price']:
            k['cand_folds_where_b1_says_fold'] += 1
    for r in hero_rows(b, field):
        if r['action'] == 'call' and eligible(r) and p_share(r) < r['price']:
            k['v6_calls_b1_would_fold'] += 1
    first = None
    for i, (hc, hb) in enumerate(zip(c['hands'], b['hands'])):
        ec, eb = hc['events'], hb['events']
        if ec == eb:
            continue
        j = next((t for t, (x, y) in enumerate(zip(ec, eb)) if x != y), min(len(ec), len(eb)))
        x, y = ec[j] if j < len(ec) else None, eb[j] if j < len(eb) else None
        target = (x and y and x[0] == y[0] == 'act' and x[1] == y[1] == s and x[2] == 'fold' and y[2] == 'call'
                  and 'river' in [e[1] for e in ec[:j] if e[0] == 'board'])
        if target:
            r = cand_folds.get(hc['n'])
            if r is None or not eligible(r) or p_share(r) >= r['price']:
                k['target_fold_not_explained_by_b1'] += 1   # timing drift in native runs; a bug if pre-divergence at fixed clock
                k['unexplained_before_first_div'] += first is None
            k['matched_prefix_b1_folds'] += 1
            k['immediate_chips'] += result(hc, s) - result(hb, s)
            k['immediate_wins_given_up'] += result(hb, s) > result(hc, s)
        elif first is None:
            k['other_first_divergence'] += 1
            k['other_hero' if (x and x[0] == 'act' and x[1] == s) else 'other_opponent'] += 1
        if first is None:
            first = (i, target)
    if first is None:
        k['identical_rounds'] += 1

print(f'{"field":12s} rounds  diff_bb/100  B1folds(matched)  immediate_bb  v6calls_B1folds  cand_elig_calls  VIOL  first_div_not_B1  timeouts c/b')
for field, k in sorted(per_field.items()):
    tot.update(k)
    print(f'{field:12s} {k["rounds"]:6d}  {k["chips_diff"]/20/(k["rounds"]*10):+10.2f}  {k["matched_prefix_b1_folds"]:16d}  '
          f'{k["immediate_chips"]/20:+11.1f}  {k["v6_calls_b1_would_fold"]:15d}  {k["cand_elig_calls"]:15d}  '
          f'{k["VIOLATION_call_below_price"]:4d}  {k["other_first_divergence"]:4d} (hero {k["other_hero"]}, opp {k["other_opponent"]})  '
          f'{k["timeouts_c"]}/{k["timeouts_b"]}')
k = tot
print(f'{"ALL":12s} {k["rounds"]:6d}  {k["chips_diff"]/20/(max(1,k["rounds"])*10):+10.2f}  {k["matched_prefix_b1_folds"]:16d}  '
      f'{k["immediate_chips"]/20:+11.1f}  {k["v6_calls_b1_would_fold"]:15d}  {k["cand_elig_calls"]:15d}  '
      f'{k["VIOLATION_call_below_price"]:4d}  {k["other_first_divergence"]:4d} (hero {k["other_hero"]}, opp {k["other_opponent"]})  '
      f'{k["timeouts_c"]}/{k["timeouts_b"]}   identical rounds {k["identical_rounds"]}')
print(f'target folds not explained by B1: {k["target_fold_not_explained_by_b1"]} '
      f'(before the first divergence of their round: {k["unexplained_before_first_div"]}); '
      f'matched-prefix folds that gave up a winning call: {k["immediate_wins_given_up"]}')
