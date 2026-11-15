"""Agent B: the open -> heads-up 3-bet spot in local full-information records.

Target opportunities: a player opens (first preflop raise), exactly one later player re-raises, everyone
else folds (no cold callers), the opener now faces the 3-bet with no all-in (not a shove spot).
For each, report the opener's hand class, price, what was done, the 3-bettor's actual hand, and the
opener's all-in equity vs that hand (an upper bound on realisation for calling, before postflop play).

Hero rows show what v6 did. All-seat rows describe the 3-bet ranges each field family uses.
Usage: python threebet_spots.py <records_root>
"""
import glob, json, os, sys, random, itertools, collections as C
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'frozen')); sys.path.insert(0, os.path.join(HERE, '..', '..'))
from bot_009492e import _pf_class
from engine.cards import evaluate, to_int

random.seed(7)
TARGET = ('JJ', 'TT', 'AQs')
CONTEXT = ('QQ', 'AKs', 'AKo', '99', 'AJs', 'KQs', 'AQo')


def eq(h1, h2, n=400):
    a = [to_int(c) for c in h1]; b = [to_int(c) for c in h2]
    deck = [c for c in range(52) if c not in a + b]
    w = 0.0
    for _ in range(n):
        bd = random.sample(deck, 5)
        x, y = evaluate(a + bd), evaluate(b + bd)
        w += 1 if x > y else 0.5 if x == y else 0
    return w / n


spots = []
hands_by = C.Counter()
for f in sorted(glob.glob(os.path.join(sys.argv[1], '*', 'candidate', '*.json'))):
    d = json.load(open(f)); hero = d['seat']; fam = os.path.basename(os.path.dirname(os.path.dirname(f)))
    hands_by[fam] += len(d['hands'])
    for h in d['hands']:
        n = len(h['stacks']); bets = [0] * n; raises = []; callers_after_open = 0; folded = set()
        for ev in h['events']:
            if ev[0] == 'board': break
            if ev[0] == 'post': bets[ev[1]] += ev[2]; continue
            if ev[0] != 'act': continue
            s, a, amt = ev[1], ev[2], ev[3]
            if len(raises) == 2 and s == raises[0][0]:
                opener, open_to = raises[0]; tb, tb_to = raises[1]
                live = [i for i in range(n) if i not in folded]
                if len(live) == 2 and callers_after_open == 0 and tb_to < 2000:
                    call = tb_to - bets[s]; pot = sum(bets)
                    cls = _pf_class(*h['hole'][str(s)])
                    spots.append(dict(fam=fam, hero=int(s == hero), cls=cls, action=a, price=call / (pot + call),
                                      open_bb=open_to / 20, tb_bb=tb_to / 20, tb_cls=_pf_class(*h['hole'][str(tb)]),
                                      hole=h['hole'][str(s)], tb_hole=h['hole'][str(tb)], tb_hero=int(tb == hero)))
                break
            if a == 'fold': folded.add(s)
            elif a == 'call':
                bets[s] += amt
                if len(raises) == 1: callers_after_open += 1
            elif a == 'raise':
                bets[s] = amt; raises.append((s, amt))
                if len(raises) > 2: break

H = sum(hands_by.values())
print(f'{H} hands, {len(spots)} open-vs-HU-3bet spots ({sum(s["hero"] for s in spots)} where v6 opened)')
print('\nv6 as opener facing a heads-up 3-bet, target hands:')
for cls in TARGET + CONTEXT:
    rs = [s for s in spots if s['hero'] and s['cls'] == cls]
    if not rs: continue
    es = [eq(s['hole'], s['tb_hole']) for s in rs]
    print(f'  {cls:4s} n={len(rs):3d} ({len(rs)/H*1000:.2f}/1000h)  actions {dict(C.Counter(s["action"] for s in rs))}  '
          f'price {sum(s["price"] for s in rs)/len(rs):.3f}  equity vs actual 3-bet hand {sum(es)/len(es):.3f}')
print('\nTarget-hand equity vs the actual 3-bettor hand, by field family (all openers, any seat):')
for fam in sorted(hands_by):
    rs = [s for s in spots if s['fam'] == fam and s['cls'] in TARGET and not s['tb_hero']]
    if not rs: continue
    es = [eq(s['hole'], s['tb_hole'], 250) for s in rs]
    hero_n = sum(1 for s in rs if s['hero'])
    pr = sum(s['price'] for s in rs) / len(rs)
    print(f'  {fam:14s} n={len(rs):3d} (v6 {hero_n})  mean price {pr:.3f}  mean equity {sum(es)/len(es):.3f}  '
          f'margin {sum(es)/len(es)-pr:+.3f}  3-bet sizes {sum(s["tb_bb"] for s in rs)/len(rs):.1f}bb')
print('\n3-bettor hand classes facing an open (all seats, excl. v6 as 3-bettor), top by family:')
for fam in sorted(hands_by):
    rs = [s for s in spots if s['fam'] == fam and not s['tb_hero']]
    if not rs: continue
    c = C.Counter(s['tb_cls'] for s in rs)
    prem = sum(v for k, v in c.items() if k in ('AA', 'KK', 'QQ', 'AKs', 'AKo'))
    print(f'  {fam:14s} n={len(rs):4d} premium(QQ+/AK) {prem/len(rs):.0%}  top: {c.most_common(8)}')
