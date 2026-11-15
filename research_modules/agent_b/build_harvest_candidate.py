"""Build the harvest candidate: v6 + B1 + features ported from MIT-licensed Fullhouse finalists.

Every feature sits behind a flag in the generated file's HARVEST dict, and every hook is wrapped so an
exception falls back to v6's own decision. With every flag off the candidate plays exactly like v6.

    python research_modules/agent_b/build_harvest_candidate.py bot.py <candidate.py> [--off name ...]

Features (see docs/overnight/AGENT_B_HARVEST.md for sources and exact rules):
  b1_river_call        B1 pooled river call model, fold-only (Agent B)
  commit_gate          flop/turn call margin scaled by stack commitment and hand class (londrwus)
  small_bet_defense    a slightly lower flop/turn call margin facing bets of a third pot or less (MDF)
  river_underbluff     extra river call margin against a passive bettor's big bet (Lucas)
  bayes_exploit        Bayesian archetype posterior and confidence gate scale small exploits (Lucas, ZealousEar)
  nut_value_sizing     shove at low SPR, bet 1.05 pot or raise to 1.15 pot with the nuts (Lucas)
  tiny_donk_punish     raise a flop/turn bet of 20% pot or less to 0.70 pot with value (Lucas)
  river_block_punish   punish a river block bet with a full house or nut flush (Lucas)
  size_jitter          +/-8% on postflop raise sizes beyond the call (londrwus)
  limp_punish          AA/KK/QQ/AKs raise limpers to (5 + limpers) BB (Lucas)
  minraise_punish      AA/KK/QQ/AKs 3-bet a single open of 2.2 BB or less to 4.8x (Lucas)
  premium_squeeze      AA/KK/QQ/AKs squeeze an open with callers (Lucas)
"""

import argparse
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('build_b1_candidate', HERE / 'build_b1_candidate.py')
_b1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_b1)

FLAGS = ('b1_river_call', 'commit_gate', 'small_bet_defense', 'river_underbluff', 'bayes_exploit',
         'nut_value_sizing', 'tiny_donk_punish', 'river_block_punish', 'size_jitter', 'limp_punish',
         'minraise_punish', 'premium_squeeze', 'onepair_discipline')

MIT_NOTICE = '''# ---------------------------------------------------------------------------------------------------
# Harvest features (Agent B, 15 Nov 2026). Logic and code below are ported from MIT-licensed bots:
#   Copyright (c) 2026 lucashsu007-create   (Lucas Hsu, Fullhouse finalist v16_squeeze_C_metacap):
#       nut-region value sizing, capped-line punishers, premium squeeze, river under-bluff fold,
#       Bayesian archetype classifier, confidence and exploit gate.
#   Copyright (c) 2026 londrwus             (londrwus Fullhouse finalist): commitment-scaled call
#       margins and size jitter.
#   Copyright (c) 2026 Farhad               (ZealousEar / Thorp): capped, warmed-up exploit overlay.
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
# ---------------------------------------------------------------------------------------------------
'''

MODULE_SOURCE = '''
HARVEST = {flags}

# londrwus commitment gate: margin over the price grows with the share of the effective stack at risk.
COMMIT_FRAC = 0.30
STACKOFF_FRAC = 0.55
SAFETY_AT_COMMIT = 0.08
SAFETY_AT_STACK = 0.22
PREMIUMS = frozenset(('AA', 'KK', 'QQ', 'AKs'))
HARVEST_KEYS = ('hands', 'actions', 'raises', 'allins', 'faced_bet', 'fold_vs_bet', 'call_vs_bet', 'vpip_opp',
                'vpip_yes', 'pfr_opp', 'pfr_yes', 'cheap_faced', 'cheap_called', 'medium_faced', 'medium_called',
                'expensive_faced', 'expensive_called')


def harvest_window(ranks):
    values = set(ranks)
    if 12 in values:
        values.add(-1)
    return max(sum(low <= value < low + 5 for value in values) for low in range(-1, 9))


def harvest_board_profile(board):
    """Lucas's board danger: paired, trips, three and four to a flush, four to a straight."""
    ranks = [card % 13 for card in board]
    suits = [card // 13 for card in board]
    counts = [ranks.count(rank) for rank in set(ranks)]
    max_suit = max(suits.count(suit) for suit in set(suits))
    paired = max(counts) >= 2
    four_straight = harvest_window(ranks) >= 4
    danger = paired + (max(counts) >= 3) + (max_suit >= 3) + (max_suit >= 4) + 2 * four_straight
    return paired, max_suit, four_straight, danger


def harvest_bucket(hole, board, hero_rank):
    """Lucas's value buckets, restricted to hands where our own cards improve the board."""
    board_ranks = [card % 13 for card in board]
    if len(board) == 5:
        if hero_rank <= hand_rank(card_bits(board)):   # hand_rank needs five or more cards
            return 'other'
    elif max(board_ranks.count(rank) for rank in board_ranks) >= 4:
        return 'other'
    category = hero_rank >> 20
    if category >= 6:
        return 'fh+'
    cards = hole + board
    if category == 5:
        suit = next(s for s in range(4) if sum(card // 13 == s for card in cards) >= 5)
        top = max((card % 13 for card in hole if card // 13 == suit), default=-1)
        return 'nut_flush' if top >= 11 else 'flush'
    if category == 4:
        return 'straight'
    a, b = hole[0] % 13, hole[1] % 13
    if category == 3:
        return 'set' if a == b and a in board_ranks else 'trips'
    paired, max_suit, four_straight, danger = harvest_board_profile(board)
    if a == b and a > max(board_ranks) and not paired and not four_straight and max_suit < 4:
        return 'clean_overpair'
    if a != b and a in board_ranks and b in board_ranks and not paired and danger <= 2:
        return 'real_two_pair'
    return 'other'


def harvest_strong_draw(hole, board):
    """A four-flush or an open-ended (two-rank) straight draw that uses one of our cards."""
    if len(board) >= 5:
        return False
    cards = hole + board
    for suit in range(4):
        if sum(card // 13 == suit for card in cards) == 4 and any(card // 13 == suit for card in hole):
            return True

    def outs(ranks):
        have = set(ranks)
        count = 0
        for rank in range(13):
            if rank in have:
                continue
            values = have | {{rank}}
            if 12 in values:
                values.add(-1)
            count += any(all(v in values for v in range(low, low + 5)) for low in range(-1, 9))
        return count

    mine = outs([card % 13 for card in cards])
    return mine >= 2 and mine > outs([card % 13 for card in board])


# Lucas's Bayesian archetype classifier (MAP over implementation types from Bernoulli signals).
HARVEST_PRIORS = {{'simple_tag': 0.30, 'monte_carlo': 0.25, 'neural_net_like': 0.10, 'rule_shark': 0.10,
                  'calling_bot': 0.10, 'random': 0.07, 'perma_all_in': 0.05, 'folding_bot': 0.03}}
#                         allin foldb callb vpip  pfr   cheap med   exp   grad
HARVEST_PROFILE = {{
    'simple_tag':      (0.04, 0.55, 0.30, 0.26, 0.20, 0.55, 0.35, 0.18, 0.60),
    'rule_shark':      (0.04, 0.52, 0.30, 0.22, 0.18, 0.52, 0.33, 0.20, 0.58),
    'monte_carlo':     (0.05, 0.45, 0.45, 0.50, 0.22, 0.80, 0.45, 0.12, 0.75),
    'calling_bot':     (0.05, 0.08, 0.85, 0.80, 0.10, 0.95, 0.92, 0.88, 0.36),
    'folding_bot':     (0.02, 0.80, 0.12, 0.25, 0.10, 0.28, 0.12, 0.05, 0.45),
    'random':          (0.20, 0.50, 0.38, 0.60, 0.40, 0.50, 0.50, 0.50, 0.40),
    'perma_all_in':    (0.60, 0.10, 0.12, 0.90, 0.80, 0.50, 0.50, 0.50, 0.40),
    'neural_net_like': (0.08, 0.42, 0.40, 0.45, 0.30, 0.55, 0.45, 0.38, 0.48),
}}
HARVEST_SIGNAL_W = (1.0, 0.4, 0.8, 0.8, 0.8, 1.3, 1.2, 1.4, 1.6)
HARVEST_BEHAVIOR = {{
    'nit':     (0.12, 0.08, 0.75, 0.15, 0.12, 0.02),
    'tag':     (0.26, 0.20, 0.55, 0.28, 0.30, 0.03),
    'station': (0.55, 0.12, 0.12, 0.80, 0.12, 0.02),
    'aggro':   (0.45, 0.35, 0.30, 0.25, 0.55, 0.08),
    'maniac':  (0.75, 0.55, 0.15, 0.25, 0.75, 0.35),
}}
HARVEST_EPS = 1e-6


def harvest_softmax(scores):
    top = max(scores.values())
    weights = {{k: exp(v - top) for k, v in scores.items()}}
    total = sum(weights.values()) or 1.0
    return {{k: v / total for k, v in weights.items()}}


def harvest_classify(st):
    cheap, costly = st['cheap_called'], st['expensive_called']
    signals = ((st['allins'], st['actions']), (st['fold_vs_bet'], st['faced_bet']),
               (st['call_vs_bet'], st['faced_bet']), (st['vpip_yes'], st['vpip_opp']), (st['pfr_yes'], st['pfr_opp']),
               (cheap, st['cheap_faced']), (st['medium_called'], st['medium_faced']),
               (costly, st['expensive_faced']), (cheap, cheap + costly))
    logits = {{}}
    for kind, profile in HARVEST_PROFILE.items():
        score = log(HARVEST_PRIORS[kind] + HARVEST_EPS)
        for (y, n), p, w in zip(signals, profile, HARVEST_SIGNAL_W):
            if n > 0:
                p = min(1 - HARVEST_EPS, max(HARVEST_EPS, p))
                score += w * (y * log(p) + (n - y) * log(1 - p))
        logits[kind] = score
    post = harvest_softmax(logits)
    # Folding-bot guard: a price-sensitive bot still calls cheap bets; a true folder folds every size.
    cheap_f, med_f, exp_f = st['cheap_faced'], st['medium_faced'], st['expensive_faced']
    cheap_r = cheap / cheap_f if cheap_f else None
    med_r = st['medium_called'] / med_f if med_f else None
    if post['folding_bot'] > 0:
        confirms = (cheap_f + med_f + exp_f >= 8 and (cheap_r is None or cheap_r < 0.20)
                    and (med_r is None or med_r < 0.20))
        if (cheap_r is not None and cheap_r >= 0.25) or (med_r is not None and med_r >= 0.30):
            freed = post['folding_bot'] * 0.95
            post['folding_bot'] *= 0.05
            targets = ('monte_carlo', 'simple_tag', 'rule_shark')
            base = sum(post[t] for t in targets) or HARVEST_EPS
            for t in targets:
                post[t] += freed * post[t] / base
        elif not confirms and post['folding_bot'] > 0.60:
            excess = post['folding_bot'] - 0.60
            post['folding_bot'] = 0.60
            others = sum(v for k, v in post.items() if k != 'folding_bot') or HARVEST_EPS
            for k in post:
                if k != 'folding_bot':
                    post[k] += excess * post[k] / others
    if st['actions'] >= 15 and st['allins'] >= 4 and st['allins'] / st['actions'] > 0.25:
        post = {{k: v * 0.15 for k, v in post.items()}}
        post['perma_all_in'] += 0.85
    total = sum(post.values()) or 1.0
    return {{k: v / total for k, v in post.items()}}


def harvest_behavior(st):
    def rate(num, den, default):
        return st[num] / st[den] if st[den] else default
    aggression = (st['raises'] + st['allins']) / st['actions'] if st['actions'] else 0.2
    observed = (rate('vpip_yes', 'vpip_opp', 0.3), rate('pfr_yes', 'pfr_opp', 0.15),
                rate('fold_vs_bet', 'faced_bet', 0.5), rate('call_vs_bet', 'faced_bet', 0.3), aggression,
                rate('allins', 'actions', 0.03))
    post = harvest_softmax({{k: -sum((o - t) ** 2 for o, t in zip(observed, target)) / 0.05
                            for k, target in HARVEST_BEHAVIOR.items()}})
    known = min(1.0, st['actions'] / 25.0)
    return {{k: v * known for k, v in post.items()}}


def harvest_exploit(st):
    """Confidence-gated exploit weight lambda = min(1, n/60) * max(0, (c - 0.5) / 0.3)."""
    n = st['actions']
    if n <= 0 or st['hands'] < 30:   # ZealousEar's 30-hand warm-up
        return None
    impl = harvest_classify(st)
    behavior = harvest_behavior(st)
    confidence = (0.8 * max(impl.values()) + 0.2 * max(behavior.values())) * min(1.0, n / 40.0)
    lam = max(0.0, min(1.0, min(1.0, n / 60.0) * max(0.0, (confidence - 0.50) / 0.30)))
    if lam <= 0:
        return None
    return {{'lam': lam, 'station': impl['calling_bot'], 'fold': impl['folding_bot'],
            'wild': impl['perma_all_in'] + impl['random']}}


'''

AGENT_METHODS = '''    def harvest_observe(self, summary):
        try:
            self._harvest_observe(summary)
        except Exception:
            pass

    def _harvest_observe(self, summary):
        seats = len(self.profiles)
        if len(self.hstats) != seats:
            self.hstats = [dict.fromkeys(HARVEST_KEYS, 0) for _ in range(seats)]
        self.hcache = {}
        line = BettingLine(seats)
        committed = [0] * seats
        seen, vpip, pfr = set(), set(), set()
        for event in summary['history']:
            seat, action, amount = event['seat'], event['action'], event['amount']
            before = line.bets[seat] if STREETS[event['street']] == line.street else 0
            due, size, _ = line.add(event, self.bb)
            if action in ('raise', 'small_blind', 'big_blind'):
                committed[seat] += amount - before
            elif action == 'call':
                committed[seat] += amount
            if action in ('small_blind', 'big_blind'):
                seen.add(seat)
                continue
            if action not in ('check', 'call', 'raise', 'fold'):
                continue
            st = self.hstats[seat]
            allin = action in ('call', 'raise') and committed[seat] >= self.start_stack
            st['actions'] += 1
            st['raises'] += action == 'raise' and not allin
            st['allins'] += allin
            if not line.street:
                seen.add(seat)
                if action in ('call', 'raise'):
                    vpip.add(seat)
                if action == 'raise':
                    pfr.add(seat)
            elif due > 0 and action in ('fold', 'call', 'raise'):
                st['faced_bet'] += 1
                st['fold_vs_bet'] += action == 'fold'
                st['call_vs_bet'] += action == 'call'
                key = ('cheap', 'medium', 'expensive')[size]
                st[key + '_faced'] += 1
                st[key + '_called'] += action == 'call'
        for seat in seen:
            st = self.hstats[seat]
            st['hands'] += 1
            st['vpip_opp'] += 1
            st['pfr_opp'] += 1
            st['vpip_yes'] += seat in vpip
            st['pfr_yes'] += seat in pfr

    def harvest_read(self, villain):
        if not HARVEST['bayes_exploit'] or villain >= len(self.hstats):
            return None
        if villain not in self.hcache:
            try:
                self.hcache[villain] = harvest_exploit(self.hstats[villain])
            except Exception:
                self.hcache[villain] = None
        return self.hcache[villain]

    def harvest_margin(self, state, street, call, price, tier, board, opponents):
        try:
            return self._harvest_margin(state, street, call, price, tier, board, opponents)
        except Exception:
            return 0.0

    def _harvest_margin(self, state, street, call, price, tier, board, opponents):
        seat, stacks, bets, pot = state['seat'], state['stacks'], state['bets'], state['pot']
        extra = 0.0
        if HARVEST['commit_gate'] and street in (1, 2):
            eff = max(1, min(stacks[seat] + bets[seat], max(stacks[i] + bets[i] for i in opponents)))
            frac = min(1.0, call / eff)
            if frac > COMMIT_FRAC:
                if frac >= STACKOFF_FRAC:
                    base = SAFETY_AT_STACK
                else:
                    base = SAFETY_AT_COMMIT + (frac - COMMIT_FRAC) / (STACKOFF_FRAC - COMMIT_FRAC) * (
                        SAFETY_AT_STACK - SAFETY_AT_COMMIT)
                dangerous = harvest_board_profile(board)[3] >= 2
                if tier >= 0.93:
                    scale = 0.15
                elif tier >= 0.80:
                    scale = 1.10 if dangerous else 0.5
                elif tier >= 0.65:
                    scale = 1.10
                elif tier >= 0.50:
                    scale = 1.25 if dangerous else 1.0
                elif harvest_strong_draw([CARDS[card] for card in state['hole_cards']], board):
                    scale = 0.55
                else:
                    scale = 1.25
                extra += base * scale
        if HARVEST['small_bet_defense'] and street in (1, 2) and price <= 0.25:
            extra -= 0.012
        if HARVEST['onepair_discipline'] and street >= 2 and len(opponents) == 1 and 0.30 <= tier <= 0.59 \
                and price >= 0.25:
            # One pair facing a half-pot-or-bigger turn/river bet from a player who already bet or raised on an
            # earlier postflop street of this hand (the ladder AQ-vs-two-pair call-down; londrwus one-pair rules).
            villain = opponents[0]
            repeated = any(event['seat'] == villain and event['action'] == 'raise' and
                           0 < STREETS[event['street']] < street for event in state['history'])
            if repeated and not (street == 2 and harvest_strong_draw([CARDS[c] for c in state['hole_cards']], board)):
                extra += 0.10 if street == 2 else 0.12
        if len(opponents) == 1:
            villain = opponents[0]
            if HARVEST['river_underbluff'] and street == 3 and call >= 0.66 * pot and villain < len(self.hstats):
                st = self.hstats[villain]
                if st['actions'] >= 12 and (st['raises'] + st['allins']) / st['actions'] <= 0.18:
                    extra += 0.06 if bets[seat] > 0 else 0.04
            read = self.harvest_read(villain)
            if read:
                extra += read['lam'] * (0.03 * read['fold'] - 0.04 * read['wild'])
        return extra

    def harvest_bluff(self, villain, base):
        try:
            read = self.harvest_read(villain)
            if not read:
                return base
            lam = read['lam']
            boost = 0.15 * lam * read['fold']
            return max(0.0, min(0.30 + boost, base * (1 - lam * read['station']) + boost))
        except Exception:
            return base

    def harvest_postflop(self, state, decision):
        try:
            return self._harvest_postflop(state, decision)
        except Exception:
            return decision

    def _harvest_postflop(self, state, decision):
        action = decision.get('action')
        if action == 'fold' or 'raise' not in state['legal_actions'] or state.get('min_raise_to') is None:
            return decision
        seat, pot, call = state['seat'], state['pot'], state['to_call']
        stacks, bets = state['stacks'], state['bets']
        opponents = [i for i, folded in enumerate(state['folded']) if i != seat and not folded]
        live = [stacks[i] for i in opponents if stacks[i]]
        if not live:
            return decision
        hole = [CARDS[card] for card in state['hole_cards']]
        board = [CARDS[card] for card in state['board']]
        street = STREETS[state['street']]
        bucket = harvest_bucket(hole, board, hand_rank(card_bits(board) | card_bits(hole)))
        paired, max_suit, four_straight, danger = harvest_board_profile(board)
        spr = min(stacks[seat], max(live)) / max(1, pot)
        level = max(bets)
        jam = raise_to(state, state['max_raise_to'])
        if HARVEST['river_block_punish'] and street == 3 and 0 < call <= 0.25 * pot and bucket in ('fh+', 'nut_flush'):
            return jam if spr <= 2.4 else raise_to(state, level + 1.15 * pot)
        if (HARVEST['tiny_donk_punish'] and street in (1, 2) and 0 < call <= 0.20 * pot and
                bucket in ('clean_overpair', 'real_two_pair', 'set', 'nut_flush', 'fh+') and
                not (bucket == 'set' and danger >= 3)):
            return raise_to(state, level + 0.70 * pot)
        if (HARVEST['nut_value_sizing'] and bucket in ('fh+', 'nut_flush', 'set') and
                not (bucket == 'set' and (danger >= 3 or four_straight or max_suit >= 4))):
            if spr <= 2.2:
                return jam
            if bucket != 'set':
                if not call:
                    return raise_to(state, level + 1.05 * pot)
                if action in ('call', 'raise'):
                    return raise_to(state, level + 1.15 * pot)
        if HARVEST['size_jitter'] and action == 'raise':
            amount = decision['amount']
            if state['min_raise_to'] < amount < state['max_raise_to']:
                return raise_to(state, level + (amount - level) * (1 + self.jitter_rng.uniform(-0.08, 0.08)))
        return decision

    def harvest_preflop(self, state, decision):
        try:
            return self._harvest_preflop(state, decision)
        except Exception:
            return decision

    def _harvest_preflop(self, state, decision):
        if _pf_class(*state['hole_cards']) not in PREMIUMS:
            return decision
        if 'raise' not in state['legal_actions'] or state.get('min_raise_to') is None:
            return decision
        seat, button = state['seat'], state['button']
        stacks, bets, folded = state['stacks'], state['bets'], state['folded']
        seats, bb, pot, call = len(stacks), state['big_blind'], state['pot'], state['to_call']
        opponents = [i for i in range(seats) if i != seat and not folded[i]]
        if any(not stacks[i] for i in opponents) or call >= stacks[seat]:
            return decision
        raises = [event['seat'] for event in state['history']
                  if event['street'] == 'preflop' and event['action'] == 'raise']
        if not raises:
            if HARVEST['limp_punish']:
                limpers = sum(bets[i] == bb and (i - button - 3) % seats != seats - 1 for i in opponents)
                if limpers:
                    return _pf_raise(state, (5 + limpers) * bb)
            return decision
        if len(raises) != 1 or raises[0] == seat:
            return decision
        current = max(bets)
        if HARVEST['minraise_punish'] and current <= 2.2 * bb:
            return _pf_raise(state, 4.8 * current)
        if HARVEST['premium_squeeze']:
            callers = sum(i != raises[0] and bets[i] == current for i in opponents)
            if callers:
                return _pf_raise(state, max(current * (4 + callers), current + 0.9 * pot))
        return decision

    def act(self, state):'''


def candidate_source(source, beta, off=()):
    source = _b1.candidate_source(source, beta)

    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    flags = '{' + ', '.join(f'{name!r}: {name not in off}' for name in FLAGS) + '}'
    replace('class Agent:', MIT_NOTICE + MODULE_SOURCE.format(flags=flags) + 'class Agent:')
    replace('            if river and active and len(opponents) == 1 and 0.30 <= tier < 0.90 and \\',
            "            if HARVEST['b1_river_call'] and river and active and len(opponents) == 1 and 0.30 <= tier < 0.90 and \\")
    replace('        self.bb = 20\n\n    def on_table_start',
            '        self.bb = 20\n        self.hstats = []\n        self.hcache = {}\n        self.start_stack = 2000\n'
            '        self.jitter_rng = Random(7151)\n\n    def on_table_start')
    replace('        self.used = 0.0\n        self.hand = None\n        self.line = None\n',
            '        self.used = 0.0\n        self.hand = None\n        self.line = None\n'
            "        self.hstats = [dict.fromkeys(HARVEST_KEYS, 0) for _ in range(info['num_players'])]\n"
            '        self.hcache = {}\n'
            "        self.start_stack = info.get('starting_stack', 2000)\n"
            "        self.jitter_rng.seed(7151 + info['seat'])\n")
    replace('    def on_hand_end(self, summary):\n', '    def on_hand_end(self, summary):\n        self.harvest_observe(summary)\n')
    replace('            return choose_preflop(state, self.profiles, self.policy_rng)',
            '            return self.harvest_preflop(state, choose_preflop(state, self.profiles, self.policy_rng))')
    replace('        decision = self.postflop(state, start + allowance)',
            '        decision = self.harvest_postflop(state, self.postflop(state, start + allowance))')
    replace('            if river and price >= 0.28 and tier < 0.75:\n                margin += 0.04\n',
            '            if river and price >= 0.28 and tier < 0.75:\n                margin += 0.04\n'
            '            margin += self.harvest_margin(state, street, call, price, tier, board, opponents)\n')
    replace('        target = 0.64 if len(opponents) == 1 else 0.53 if len(opponents) == 2 else 0.47\n',
            '        target = 0.64 if len(opponents) == 1 else 0.53 if len(opponents) == 2 else 0.47\n'
            '        exploit = self.harvest_read(opponents[0]) if len(opponents) == 1 else None\n'
            '        if exploit:\n'
            "            target -= 0.06 * exploit['lam'] * exploit['station']\n")
    replace('            size = 0.77 if tier >= 0.86 else 0.48\n',
            '            size = 0.77 if tier >= 0.86 else 0.48\n'
            '            if exploit:\n'
            "                size *= 1 + 0.25 * exploit['lam'] * exploit['station']\n")
    replace('            if self.policy_rng.random() < max(0.0, min(0.30, 0.65 * (fold - 0.38))):',
            '            if self.policy_rng.random() < self.harvest_bluff(active[0], max(0.0, min(0.30, 0.65 * (fold - 0.38)))):')
    replace('    def act(self, state):', AGENT_METHODS)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--off', nargs='*', default=[], choices=FLAGS, help='features to switch off')
    args = parser.parse_args()
    if args.baseline.resolve() == args.candidate.resolve():
        parser.error('choose a separate path for the candidate')
    import json
    model = json.loads((HERE / 'model_b1.json').read_text(encoding='utf-8'))
    source = candidate_source(args.baseline.read_text(encoding='utf-8-sig'), model['M1'], set(args.off))
    compile(source, str(args.candidate), 'exec')
    if len(source.encode('utf-8')) > 200 * 1024:
        raise ValueError('candidate exceeds the 200 KB bot file limit')
    args.candidate.parent.mkdir(parents=True, exist_ok=True)
    args.candidate.write_text(source, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
