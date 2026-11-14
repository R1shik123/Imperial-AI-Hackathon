"""Profile the ladder field from hands/*.json: per-opponent stats, archetypes, stability,
who we lose chips to, and population tendencies next to bot.py's prior constants.

    python3 research_modules/field_profile.py hands
"""
import collections
import sys

from replay_dataset import load_rounds


def rate(a, b):
    return a / b if b else float('nan')


def new():
    return collections.Counter()


def profile_round(rnd, stats, pop):
    hero = rnd['hero']
    names = rnd['players']
    for hand in rnd['hands']:
        n = hand['seats']
        seen = set()
        for d in hand['decisions']:
            s = d['seat']
            if s == hero:
                continue
            st = stats[names[s]]
            seen.add(s)
            if d['street'] == 0:
                if d['due'] > 0 and d['raises'] >= 1:
                    st['pf_faced_raise'] += 1
                    st['pf_fold_to_raise'] += d['action'] == 'fold'
                    st['pf_3bet'] += d['action'] == 'raise'
                if d['raises'] == 0 and d['action'] == 'call':
                    st['limp'] += 1
                if d['raises'] == 0 and d['action'] == 'raise':
                    st['open'] += 1
                continue
            st['acted%d' % d['street']] += 1
            st['raise%d' % d['street']] += d['action'] == 'raise'
            if d['due'] > 0:
                b = 0 if d['bet_frac'] <= 1 / 3 else 1 if d['bet_frac'] <= 2 / 3 else 2
                key = 'faced%d_%d' % (d['street'], b)
                st[key] += 1
                st['fold' + key[5:]] += d['action'] == 'fold'
                st['faced'] += 1
                st['fold'] += d['action'] == 'fold'
                st['call'] += d['action'] == 'call'
                st['raise'] += d['action'] == 'raise'
                if d['aggressor'] == hero:
                    k2 = 'vh%d_%d' % (d['street'], b)
                    pop[k2] += 1
                    pop['f' + k2] += d['action'] == 'fold'
                    if d['n_live'] == 2:
                        pop['hu' + k2] += 1
                        pop['fhu' + k2] += d['action'] == 'fold'
                pop['faced%d_%d' % (d['street'], b)] += 1
                pop['fold%d_%d' % (d['street'], b)] += d['action'] == 'fold'
            else:
                st['checked_to%d' % d['street']] += 1
                st['bet%d' % d['street']] += d['action'] == 'raise'
        for s in seen:
            st = stats[names[s]]
            st['hands'] += 1
            st['vpip'] += s in hand['vpip']
            st['pfr'] += s in hand['pfr']
            saw_flop = any(d['seat'] == s and d['street'] >= 1 for d in hand['decisions'])
            st['saw_flop'] += saw_flop
            if saw_flop and s not in hand['folded']:
                st['wtsd'] += s in hand['shown'] or len(hand['board']) == 5 and s not in hand['folded']
        # revealed hands after this seat's big river wager
        for s, tier in hand['tiers'].items():
            line = hand['lines'][s]
            river_raise = [x for x in line if x[0] == 3 and x[1] == 'raise']
            st = stats[names[s]]
            if river_raise and hand['big'][s] >> 3 & 1:
                st['big_river_shown'] += 1
                st['big_river_weak'] += tier < 0.48
                pop['big_river_shown'] += 1
                pop['big_river_weak'] += tier < 0.48
                if bin(hand['big'][s]).count('1') >= 2:
                    pop['bigline_shown'] += 1
                    pop['bigline_weak'] += tier < 0.48
                    pop['bigline_onepair'] += tier < 0.75
            if river_raise:
                pop['river_raise_shown'] += 1
                pop['river_raise_weak'] += tier < 0.48
        # who takes hero's chips: split hero's net result over seats with the opposite sign
        res = hand['results']
        h = res[hero]
        if h:
            others = [s for s in range(n) if s != hero and res[s] * h < 0]
            tot = sum(abs(res[s]) for s in others)
            for s in others:
                stats[names[s]]['vs_hero'] -= h * abs(res[s]) / tot


def archetype(st):
    vpip, pfr = rate(st['vpip'], st['hands']), rate(st['pfr'], st['hands'])
    agg = rate(sum(st['raise%d' % k] for k in (1, 2, 3)), sum(st['acted%d' % k] for k in (1, 2, 3)))
    fold = rate(st['fold'], st['faced'])
    if vpip > 0.45 and fold < 0.35:
        return 'station' if agg < 0.25 else 'maniac'
    if vpip > 0.35:
        return 'LAG' if pfr > 0.2 or agg > 0.3 else 'loose-passive'
    if vpip < 0.17:
        return 'nit'
    return 'TAG' if pfr > 0.12 else 'tight-passive'


def main(folder):
    rounds = load_rounds(folder)
    stats = collections.defaultdict(new)
    pop = collections.Counter()
    halves = collections.defaultdict(lambda: [new(), new()])
    per_name_rounds = collections.Counter()
    for rnd in rounds:
        for i, nm in enumerate(rnd['players']):
            if i != rnd['hero']:
                per_name_rounds[nm] += 1
    seen_rounds = collections.Counter()
    for rnd in rounds:
        before = {nm: dict(st) for nm, st in stats.items()}
        profile_round(rnd, stats, pop)
        for i, nm in enumerate(rnd['players']):
            if i == rnd['hero']:
                continue
            delta = stats[nm].copy()
            delta.subtract(before.get(nm, {}))
            half = 0 if seen_rounds[nm] < per_name_rounds[nm] / 2 else 1
            halves[nm][half].update(delta)
            seen_rounds[nm] += 1
    rows = []
    for nm, st in stats.items():
        agg = rate(sum(st['raise%d' % k] for k in (1, 2, 3)), sum(st['acted%d' % k] for k in (1, 2, 3)))
        rows.append((st['vs_hero'] / max(1, st['hands']) * 100 / 20 * 1, nm, per_name_rounds[nm], st['hands'],
                     rate(st['vpip'], st['hands']), rate(st['pfr'], st['hands']),
                     rate(st['pf_3bet'], st['pf_faced_raise']), rate(st['limp'], st['hands']), agg,
                     rate(st['fold'], st['faced']), rate(st['wtsd'], st['saw_flop']),
                     rate(st['big_river_weak'], st['big_river_shown']), st['big_river_shown'],
                     archetype(st), st['vs_hero']))
    rows.sort(key=lambda r: r[-1], reverse=True)
    print('Positive took_bb = chips that seat won from us (bb); negative = chips we won from it.')
    print('name                       rds hands  VPIP  PFR  3bet limp  AFq  F2bet WTSD  bigRivWeak(n)  type          took_bb  bb/100')
    for r in rows:
        print(f'{r[1][:26]:26s} {r[2]:3d} {r[3]:5d}  {r[4]:.2f} {r[5]:.2f} {r[6]:.2f} {r[7]:.2f} {r[8]:.2f}  {r[9]:.2f}  {r[10]:.2f}  '
              f'{r[11]:.2f}({r[12]:3d})    {r[13]:13s} {r[14] / 20:+9.0f}  {r[14] / 20 / max(1, r[3]) * 100:+7.1f}')
    types = collections.Counter(r[13] for r in rows for _ in range(r[2]))
    print('\nArchetype share of opponent seats (weighted by rounds):', dict(types))
    print('\nStability (first vs second half of each name\'s rounds; names with >= 4 rounds):')
    for nm, (a, b) in sorted(halves.items(), key=lambda kv: -per_name_rounds[kv[0]]):
        if per_name_rounds[nm] < 4:
            continue
        va, vb = rate(a['vpip'], a['hands']), rate(b['vpip'], b['hands'])
        fa, fb = rate(a['fold'], a['faced']), rate(b['fold'], b['faced'])
        ga = rate(sum(a['raise%d' % k] for k in (1, 2, 3)), sum(a['acted%d' % k] for k in (1, 2, 3)))
        gb = rate(sum(b['raise%d' % k] for k in (1, 2, 3)), sum(b['acted%d' % k] for k in (1, 2, 3)))
        print(f'  {nm[:24]:24s} VPIP {va:.2f}->{vb:.2f}  F2bet {fa:.2f}->{fb:.2f}  AFq {ga:.2f}->{gb:.2f}')
    print('\nPopulation fold rate by street and size (all bettors) | vs hero | vs hero heads-up:')
    for st in (1, 2, 3):
        for b, lab in enumerate(('<=1/3 pot', '1/3-2/3', '>2/3')):
            k = '%d_%d' % (st, b)
            print(f'  street {st} {lab:9s}  all {rate(pop["fold" + k], pop["faced" + k]):.3f} (n={pop["faced" + k]:5d})'
                  f'  vs hero {rate(pop["fvh" + k], pop["vh" + k]):.3f} (n={pop["vh" + k]:4d})'
                  f'  HU {rate(pop["fhuvh" + k], pop["huvh" + k]):.3f} (n={pop["huvh" + k]:4d})')
    print('\nShown hands after a river bet/raise: weak (tier<0.48) %.3f of %d' % (
        rate(pop['river_raise_weak'], pop['river_raise_shown']), pop['river_raise_shown']))
    print('  ... after a big (>=0.5 pot) river bet: weak %.3f of %d' % (
        rate(pop['big_river_weak'], pop['big_river_shown']), pop['big_river_shown']))
    print('  ... after >=2 big streets incl. river: weak %.3f, below two pair %.3f, of %d' % (
        rate(pop['bigline_weak'], pop['bigline_shown']), rate(pop['bigline_onepair'], pop['bigline_shown']),
        pop['bigline_shown']))
    return rows, pop


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'hands')
