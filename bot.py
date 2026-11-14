"""Single-file Imperial poker policy for six- to eight-seat no-limit Hold'em."""

from itertools import combinations
from random import Random
from time import perf_counter


RANKS = '23456789TJQKA'
SUITS = 'cdhs'
DECK = tuple(range(52))
CARDS = {r + s: suit * 13 + rank for suit, s in enumerate(SUITS)
         for rank, r in enumerate(RANKS)}
RANK_MASK = (1 << 13) - 1
FOLD = {'action': 'fold'}
CHECK = {'action': 'check'}
CALL = {'action': 'call'}


def straight_high(mask):
    runs = mask & (mask << 1) & (mask << 2) & (mask << 3) & (mask << 4)
    if runs:
        return runs.bit_length()
    return 4 if mask & 0x100f == 0x100f else 0


STRAIGHTS = tuple(straight_high(mask) for mask in range(8192))
CARD_BITS = tuple(1 << card for card in DECK)


def kickers(mask, count):
    result = 0
    for _ in range(count):
        rank = mask.bit_length()
        result = (result << 4) | rank
        mask ^= 1 << (rank - 1)
    return result << ((5 - count) * 4)


def hand_rank(cards):
    """Order a five- to seven-card hand by category and then by kickers."""
    a = cards & RANK_MASK
    b = (cards >> 13) & RANK_MASK
    c = (cards >> 26) & RANK_MASK
    d = cards >> 39
    ranks = a | b | c | d
    if ranks.bit_count() >= 5:
        for suited in (a, b, c, d):
            if suited.bit_count() >= 5:
                straight = STRAIGHTS[suited]
                if straight:
                    return (8 << 20) | (straight << 16)
                return (5 << 20) | kickers(suited, 5)

    four = a & b & c & d
    if four:
        return (7 << 20) | (four.bit_length() << 16) | ((ranks ^ four).bit_length() << 12)
    pairs = (a & b) | (c & d) | ((a | b) & (c | d))
    trips = ((a & b) & (c | d)) | ((c & d) & (a | b))
    if trips:
        top = trips.bit_length()
        other = pairs ^ (1 << (top - 1))
        if other:
            return (6 << 20) | (top << 16) | (other.bit_length() << 12)
    straight = STRAIGHTS[ranks]
    if straight:
        return (4 << 20) | (straight << 16)
    if trips:
        return (3 << 20) | (top << 16) | (kickers(ranks ^ trips, 2) >> 4)
    if pairs:
        high = pairs.bit_length()
        remaining = pairs ^ (1 << (high - 1))
        if remaining:
            low = remaining.bit_length()
            rest = ranks ^ (1 << (high - 1)) ^ (1 << (low - 1))
            return (2 << 20) | (high << 16) | (low << 12) | (rest.bit_length() << 8)
        return (1 << 20) | (high << 16) | (kickers(ranks ^ pairs, 3) >> 4)
    return kickers(ranks, 5)


_PF_RANKS = '23456789TJQKA'


def _pf_class(first, second):
    """Classify the 1,326 deals into the 169 rank and suitedness classes."""
    high, low = first, second
    if _PF_RANKS.index(first[0]) < _PF_RANKS.index(second[0]):
        high, low = second, first
    suffix = '' if high[0] == low[0] else 's' if high[1] == low[1] else 'o'
    return high[0] + low[0] + suffix


def _pf_build_grades():
    """Assign a compact preflop ordering to all canonical classes."""
    grades = {}
    for high, rank in enumerate(_PF_RANKS):
        grades[rank * 2] = (30, 31, 33, 35, 37, 43, 50, 57, 66, 75, 87, 96, 100)[high]
        for low, lower_rank in enumerate(_PF_RANKS[:high]):
            gap = high - low - 1
            base = 2.5 * high + 2.1 * low - 1.8 * min(gap, 5)
            base += 7 * (high == 12) + 5 * (low >= 8)
            grades[rank + lower_rank + 'o'] = base
            grades[rank + lower_rank + 's'] = base + 11 + 3 * (gap <= 1) + 3 * (high == 12 and low <= 3)
    return grades


_PF_GRADES = _pf_build_grades()
# Shorter tables drop the earliest positions from this eight-seat order.
_PF_OPEN = (51, 48, 44, 39, 34, 26, 32, 47)
_PF_VALUE_3BET = frozenset(('AA', 'KK', 'QQ', 'JJ', 'AKs', 'AKo', 'AQs'))
_PF_VALUE_4BET = frozenset(('AA', 'KK', 'QQ', 'AKs', 'AKo'))
_PF_TRAPS = frozenset(('AA', 'KK'))
_PF_BLUFF_RAISES = frozenset(('A5s', 'A4s', 'A3s'))


def _pf_raise(state, target):
    """The engine expects the total street wager, including any posted blind."""
    return {'action': 'raise',
            'amount': max(state['min_raise_to'], min(state['max_raise_to'], round(target)))}


def choose_preflop(state, model, rng):
    """Choose a legal Imperial preflop action from hand class and betting context."""
    cards = state['hole_cards']
    hand = _pf_class(*cards)
    grade = _PF_GRADES[hand]
    seat, button = state['seat'], state['button']
    stacks, bets, folded = state['stacks'], state['bets'], state['folded']
    seats = len(stacks)
    bb, call, pot = state['big_blind'], state['to_call'], state['pot']
    can_raise = 'raise' in state['legal_actions'] and state['min_raise_to'] is not None
    fallback = {'action': 'fold' if call else 'check'}
    if not call and not can_raise:
        return fallback

    position = (seat - button - 3) % seats
    sb_pos, bb_pos = seats - 2, seats - 1
    on_button = seat == button
    is_blind = position >= sb_pos
    late = position in (seats - 4, seats - 3)
    opponents = [i for i in range(seats) if i != seat and not folded[i]]
    pending = [i for i in opponents if stacks[i] and (i - button - 3) % seats > position]
    raises = [event['seat'] for event in state['history']
              if event['street'] == 'preflop' and event['action'] == 'raise']
    price = call / max(1, pot + call)

    if not raises and max(bets) <= bb:
        limpers = sum(bets[i] == bb and (i - button - 3) % seats != bb_pos for i in opponents)
        threshold = _PF_OPEN[position - seats]
        if pending and not limpers and (late or position == sb_pos):
            fold_rate = sum(model[i].preflop_fold_rate for i in pending) / len(pending)
            threshold += max(-5, min(4, (0.60 - fold_rate) * 20))
        threshold += min(8, 3 * limpers)
        if can_raise and grade >= threshold:
            size = (2.5 if on_button else 2.8) + 0.8 * limpers
            if position == sb_pos:
                size += 0.3
            return _pf_raise(state, size * bb)
        if call and limpers and price <= 0.23 and (grade >= 30 or hand in _PF_BLUFF_RAISES):
            return {'action': 'call'}
        if call and position == sb_pos and not limpers and grade >= 22 and price <= 0.26:
            return {'action': 'call'}
        return fallback

    current = max(bets)
    aggressor = raises[-1] if raises else max(opponents, key=bets.__getitem__)
    aggressive = model[aggressor].preflop_raise_rate
    effective_bb = min(stacks[seat] + bets[seat], stacks[aggressor] + bets[aggressor]) / bb
    covers_callers = any(i != aggressor and stacks[i] and bets[i] == current for i in opponents)
    raise_bb = current / bb
    call_bb = call / bb
    callers = sum(i != aggressor and bets[i] == current for i in opponents)
    shove = not stacks[aggressor] or call == stacks[seat] or call_bb >= 27 or raise_bb >= 38

    if shove:
        # Stack committed pressure is distinct from an ordinary three-bet.
        defend = hand in _PF_VALUE_4BET
        defend |= hand in ('JJ', 'TT', 'AQs') and effective_bb <= 24 and price <= 0.43
        defend |= hand in ('99', '88', 'AQo', 'AJs') and effective_bb <= 12 and price <= 0.40
        defend |= hand in ('JJ', 'AQs') and aggressive >= 0.23 and price <= 0.37 and not callers
        if can_raise and effective_bb <= 27 and hand in _PF_TRAPS and covers_callers:
            return _pf_raise(state, current + 2 * call)
        return {'action': 'call'} if call and defend else fallback

    if len(raises) <= 1:
        opener_pos = (aggressor - button - 3) % seats
        wide = opener_pos >= seats - 4 or aggressive >= 0.19
        value = hand in _PF_VALUE_3BET
        value |= wide and hand in ('TT', 'AQo', 'AJs', 'KQs')
        fold_rate = model[aggressor].preflop_fold_rate
        blockers = hand in _PF_BLUFF_RAISES and len(opponents) == 1
        bluff_chance = max(0.0, min(0.22, (fold_rate - 0.58) * 0.9))
        bluff = blockers and wide and raise_bb <= 3.5 and effective_bb >= 65 and rng.random() < bluff_chance
        trap = hand in _PF_TRAPS and not callers and raise_bb <= 4 and rng.random() < 0.10
        if can_raise and ((value and not trap) or bluff) and raise_bb <= 12:
            factor = (3.45 if is_blind else 2.95) + 0.6 * callers
            return _pf_raise(state, current * factor)
        if hand in _PF_VALUE_4BET:
            return {'action': 'call'} if call else fallback

        threshold = 55 - 5 * (wide or late) - 9 * (position == bb_pos)
        threshold += max(-4, min(5, (0.14 - aggressive) * 36))
        threshold += max(0, raise_bb - 3.0) * 5
        threshold += 2 * bool(callers)
        small_pair = len(hand) == 2 and effective_bb >= 18 * call_bb and price <= 0.28
        suited_multiway = hand.endswith('s') and grade >= 38 and callers and price <= 0.22 and raise_bb <= 4
        if call and (grade >= threshold or small_pair or suited_multiway):
            return {'action': 'call'}
        return fallback

    if can_raise and hand in _PF_VALUE_4BET:
        trap = hand in _PF_TRAPS and not callers and effective_bb >= 55 and rng.random() < 0.12
        if not trap:
            factor = 2.35 if is_blind else 2.15
            target = current * factor
            if target >= 0.36 * (bets[seat] + stacks[seat]) or len(raises) >= 3:
                target = state['max_raise_to']
            return _pf_raise(state, target)
        return {'action': 'call'} if call else fallback

    defend = hand in _PF_VALUE_4BET
    defend |= len(raises) == 2 and hand in ('JJ', 'TT', 'AQs') and call_bb <= 8 and price <= 0.33
    defend |= len(raises) == 2 and hand in ('99', 'AJs', 'KQs') and late and aggressive >= 0.16 and price <= 0.25
    return {'action': 'call'} if call and defend else fallback


# Equity uses distinct cards across all sampled players. These grade lookups
# also give the postflop ranges a cheap link to the preflop policy.
STARTING = tuple(tuple(_PF_GRADES[_pf_class(RANKS[a % 13] + SUITS[a // 13],
                                           RANKS[b % 13] + SUITS[b // 13])]
                       for b in DECK) for a in DECK)
COMBOS = [(CARD_BITS[a] | CARD_BITS[b], STARTING[a][b]) for a, b in combinations(DECK, 2)]
Random(51879).shuffle(COMBOS)
STREETS = {'preflop': 0, 'flop': 1, 'turn': 2, 'river': 3}


def card_bits(cards):
    return sum(CARD_BITS[card] for card in cards)


def posterior(successes, count, mean, strength):
    return (successes + strength * mean) / (count + strength)


class Profile:
    """Count prior-hand opportunities, with separate river-size responses."""

    def __init__(self):
        self.hands = self.raises = self.pre_faced = self.pre_folded = 0
        self.aggressive = [0] * 4
        self.acted = [0] * 4
        self.responses = [[0, 0, 0] for _ in range(4)]
        self.river_response = [[0, 0, 0] for _ in range(3)]
        self.late = [[0, 0, 0] for _ in range(4)]  # wagers, reveals, weak made hands

    @property
    def preflop_raise_rate(self):
        return posterior(self.raises, self.hands, 0.14, 32)

    @property
    def preflop_fold_rate(self):
        return posterior(self.pre_folded, self.pre_faced, 0.60, 20)

    def tendency(self, street):
        return posterior(self.aggressive[street], self.acted[street], 0.23, 30)

    def response(self, street, size):
        folds, calls, raises = self.responses[street]
        count = folds + calls + raises
        fold = posterior(folds, count, 0.47, 16)
        backraise = posterior(raises, calls + raises, 0.13, 12)
        if street == 3:
            folds, calls, raises = self.river_response[size]
            fold = posterior(folds, folds + calls + raises, fold, 12)
            backraise = posterior(raises, calls + raises, backraise, 12)
        return fold, backraise

    def weak_showdown(self, street):
        wagers, reveals, weak = self.late[street]
        # Reveals are selected by the betting line. Shrink when coverage is low.
        return 0.25 + (posterior(weak, reveals, 0.25, 12) - 0.25) * reveals / (wagers + 10)


def size_bucket(wager, pot):
    return 0 if wager * 3 <= pot else 1 if wager * 3 <= 2 * pot else 2


class BettingLine:
    """Compact public range features and per-seat wager totals for one hand."""

    def __init__(self, seats):
        self.cursor = self.street = self.pot = self.level = self.raise_count = 0
        self.bets = [0] * seats
        self.cutoff = [0.0] * seats
        self.pressure = [[0.0] * seats for _ in range(4)]
        self.aggressor = None
        self.size = 1

    def add(self, event, bb):
        street = STREETS[event['street']]
        if street != self.street:
            # Once the street closes, the largest unmatched bet is returned.
            largest = max(self.bets)
            leader = self.bets.index(largest)
            matched = max((bet for i, bet in enumerate(self.bets) if i != leader), default=0)
            self.pot -= largest - matched
            self.bets = [0] * len(self.bets)
            self.street = street
            self.raise_count = self.level = 0
            self.aggressor = None
            self.size = 1
        self.cursor += 1
        seat, action, amount = event['seat'], event['action'], event['amount']
        due = self.level - self.bets[seat]
        old_size, old_raises = self.size, self.raise_count
        if action in ('raise', 'small_blind', 'big_blind'):
            added = amount - self.bets[seat]
        elif action == 'call':
            added = amount
        else:
            return due, old_size, old_raises
        if action == 'raise':
            size = amount - self.level
            self.size = size_bucket(size, max(bb, self.pot + due))
            self.raise_count += 1
            self.aggressor = seat
            if street:
                self.pressure[street][seat] = min(1.15, self.pressure[street][seat] + 0.53 + 0.22 * self.size)
            else:
                self.cutoff[seat] = min(84.0, 42 + 7 * (self.raise_count - 1) + 5.3 * (amount / bb) ** 0.5)
        elif action == 'call':
            if street:
                self.pressure[street][seat] += 0.13 + 0.08 * old_size
            elif old_raises:
                self.cutoff[seat] = max(self.cutoff[seat], min(66, 27 + 4 * (self.level / bb) ** 0.5))
        self.bets[seat] += added
        self.pot += added
        self.level = max(self.level, self.bets[seat])
        return due, old_size, old_raises


def made_tier(rank, board_rank, ranks):
    """Give shared board ranks less weight than a private made hand."""
    category = rank >> 20
    pair = (rank >> 16 & 15) - 1
    if rank <= board_rank:
        return 0.04
    if category == 0:
        return 0.11
    if category == 1:
        if ranks.count(pair) >= 2:
            return 0.20
        return 0.59 if pair >= max(ranks) else 0.34
    if category == 2:
        second = (rank >> 12 & 15) - 1
        shared = (ranks.count(pair) >= 2) + (ranks.count(second) >= 2)
        return (0.84, 0.68, 0.29)[shared]
    if category == 3 and ranks.count(pair) >= 3:
        return 0.27
    return (0.0, 0.0, 0.0, 0.93, 1.01, 1.08, 1.15, 1.22, 1.29)[category]


def range_features(line, profiles, opponents, street):
    ranges = []
    for seat in opponents:
        player = profiles[seat]
        cutoff = line.cutoff[seat]
        if cutoff:
            cutoff -= max(-8, min(12, 70 * (player.preflop_raise_rate - 0.14)))
        recent = line.pressure[street][seat]
        earlier = sum(line.pressure[i][seat] for i in range(1, street))
        aggression = player.tendency(street)
        strength = max(0.45, min(1.35, 1.12 - 1.35 * (aggression - 0.23)
                           - 1.2 * (player.weak_showdown(street) - 0.25)))
        ranges.append((cutoff, min(1.5, strength * (recent + 0.42 * earlier))))
    return ranges


def weight(grade, cutoff, force, quality):
    pre = max(0.16, min(1.0, 0.65 + 0.021 * (grade - cutoff))) if cutoff else 1.0
    # Keep a small broad component so aggressive lines can still contain draws and bluffs.
    if force:
        made = 0.10 + max(0.0, 1.0 - 0.71 * force * max(0.0, 1.13 - quality))
        return 0.035 + 0.965 * pre * made / 1.10
    return pre


def expected_share(mine, others):
    ties = 1
    for value in others:
        if value > mine:
            return 0.0
        ties += value == mine
    return 1.0 / ties


def joint_equity(hole, board, ranges, rng, deadline, trials):
    """Self-normalized importance sampling from uniform disjoint card assignments."""
    board_mask = card_bits(board)
    hole_mask = card_bits(hole)
    blocked = set(board + hole)
    deck = [card for card in DECK if card not in blocked]
    needed = 5 - len(board)
    ranks = [card % 13 for card in board]
    board_rank = hand_rank(board_mask) if needed == 0 else -1
    numerator = denominator = 0.0
    observed = 0
    sample = rng.sample
    for i in range(trials):
        if i and i % 4 == 0 and perf_counter() >= deadline:
            break
        cards = sample(deck, len(ranges) * 2 + needed)
        runout = board_mask | card_bits(cards[len(ranges) * 2:])
        scale = 1.0
        opponents = []
        for idx, (cutoff, force) in enumerate(ranges):
            a, b = cards[idx * 2:idx * 2 + 2]
            pocket = CARD_BITS[a] | CARD_BITS[b]
            full = hand_rank(runout | pocket)
            quality = made_tier(full if not needed else hand_rank(board_mask | pocket), board_rank, ranks) if force else 0.0
            if needed and force and quality < 0.60:
                suited = (board_mask | pocket)
                flush_draw = any(((suited >> shift) & RANK_MASK).bit_count() == 4 for shift in (0, 13, 26, 39))
                quality += 0.18 * flush_draw
            scale *= weight(STARTING[a][b], cutoff, force, quality)
            opponents.append(full)
        numerator += scale * expected_share(hand_rank(runout | hole_mask), opponents)
        denominator += scale
        observed += 1
    # Small samples are noisy in several-way pots. Prior fades quickly with trials.
    prior = 1 / (len(ranges) + 1)
    blend = min(1.0, observed / 22)
    return blend * (numerator / denominator if denominator else prior) + (1 - blend) * prior


def river_range(hole, board, opponent_range, rng, deadline):
    """Rank and weight compatible holdings once for call or sizing decisions."""
    board_mask = card_bits(board)
    dead = board_mask | card_bits(hole)
    hero_rank, public_rank = hand_rank(dead), hand_rank(board_mask)
    ranks = [card % 13 for card in board]
    cutoff, force = opponent_range
    offset = rng.randrange(len(COMBOS))
    rows = []
    for i in range(len(COMBOS)):
        if i and i % 32 == 0 and perf_counter() >= deadline:
            break
        pocket, grade = COMBOS[(i + offset) % len(COMBOS)]
        if pocket & dead:
            continue
        villain_rank = hand_rank(board_mask | pocket)
        tier = made_tier(villain_rank, public_rank, ranks)
        share = 1.0 if hero_rank > villain_rank else 0.5 if hero_rank == villain_rank else 0.0
        rows.append((share, tier, weight(grade, cutoff, force, tier)))
    return rows


def raise_to(state, total):
    return {'action': 'raise', 'amount': max(state['min_raise_to'], min(state['max_raise_to'], round(total)))}


def substantial_flop_counterraise(history, bb, seats, hero, villain):
    """Detect a strong raise over our own opening flop bet."""
    line = BettingLine(seats)
    first = None
    for event in history:
        street = event['street']
        if street == 'turn':
            break
        due, _, previous = line.add(event, bb)
        if street == 'flop' and event['action'] == 'raise':
            if previous == 0:
                first = event['seat']
            elif previous == 1:
                return first == hero and event['seat'] == villain and due > 0 and line.size == 2
    return False


def check_after_counterraise(state, opponent, position, hero_rank, tier, board_mask, hole_mask):
    """Give a marginal made hand a cheaper turn after a large flop raise."""
    if state['street'] != 'turn' or position or state['to_call'] or not 0.57 <= tier < 0.75:
        return False
    # Preserve meaningful two pair, premium one pair and a four-flush draw
    # with private participation. Only passive marginal value is targeted.
    category = hero_rank >> 20
    if category == 1:
        a, b = (RANKS.index(card[0]) for card in state['hole_cards'])
        if a == b and a >= 9 or a != b and min(a, b) >= 9:
            return False
    cards = board_mask | hole_mask
    if any((cards >> shift & RANK_MASK).bit_count() == 4 and
           (hole_mask >> shift & RANK_MASK) for shift in (0, 13, 26, 39)):
        return False
    return substantial_flop_counterraise(state['history'], state['big_blind'], len(state['stacks']),
                                        state['seat'], opponent)


def river_sizing(rows, pot, candidates, profile, deadline):
    """Compare terminal check with bets under two plausible response models."""
    masses = {}
    for share, tier, scale in rows:
        key = share, tier
        masses[key] = masses.get(key, 0.0) + scale
    total = sum(masses.values())
    if not total:
        return None
    # Only these two features enter the response model. Group equivalent
    # holdings so every candidate can reuse the same weighted showdown ranks.
    check = pot * sum(share * scale for (share, _), scale in masses.items()) / total
    mean_tier = sum(tier * scale for (_, tier), scale in masses.items()) / total
    best_ev, best_bet = check + 0.02 * pot, None
    for wager, can_face_raise in candidates:
        if perf_counter() >= deadline:
            break
        fold, reraise = profile.response(3, size_bucket(wager, pot))
        fold += 0.16 * (wager / pot - 0.55)
        total_ev = worst_ev = 0.0
        for (share, tier), scale in masses.items():
            # Weak holdings fold more and strong holdings raise more. Center the
            # shape at the current range's mean before using observed frequencies.
            fold_here = max(0.04, min(0.95, fold - 0.72 * (tier - mean_tier)))
            raise_here = max(0.015, min(0.48, reraise + 0.25 * (tier - mean_tier))) if can_face_raise else 0.0
            call_ev = share * (pot + 2 * wager) - wager
            continue_ev = (1 - raise_here) * call_ev - raise_here * wager
            total_ev += scale * (fold_here * pot + (1 - fold_here) * continue_ev)
            # Stress a less fold-prone opponent for bluffs and a more raise-prone
            # response for value. The response to a raise is conservatively fold.
            adjusted_fold = max(0.01, fold_here - 0.11) if share < 0.5 else min(0.98, fold_here + 0.08)
            adjusted_raise = min(0.60, raise_here + 0.06) if can_face_raise else 0.0
            stress = (1 - adjusted_raise) * call_ev - adjusted_raise * wager
            worst_ev += scale * (adjusted_fold * pot + (1 - adjusted_fold) * stress)
        estimate = min(total_ev, worst_ev) / total
        if estimate > best_ev:
            best_ev, best_bet = estimate, wager
    return best_bet


class Agent:
    """One round of public opponent memory with a bounded decision budget."""

    def __init__(self):
        self.profiles = []
        self.hand = None
        self.line = None
        self.policy_rng = Random(91)
        self.equity_rng = Random(240791)
        self.used = 0.0
        self.bb = 20

    def on_table_start(self, info):
        self.profiles = [Profile() for _ in range(info['num_players'])]
        self.policy_rng.seed(91 + info['seat'])
        self.equity_rng.seed(240791 + info['seat'])
        self.bb = info.get('big_blind', 20)
        self.used = 0.0
        self.hand = None
        self.line = None

    def on_hand_end(self, summary):
        seen = set()
        raised = set()
        late = set()
        active = len(self.profiles)
        line = BettingLine(len(self.profiles))
        for event in summary['history']:
            seat, action = event['seat'], event['action']
            due, size, prior_raises = line.add(event, self.bb)
            street = line.street
            profile = self.profiles[seat]
            if not street:
                seen.add(seat)
                if action == 'raise':
                    raised.add(seat)
                if due > 0 and prior_raises and action in ('fold', 'call', 'raise'):
                    profile.pre_faced += 1
                    profile.pre_folded += action == 'fold'
            elif action in ('check', 'fold', 'call', 'raise'):
                profile.acted[street] += 1
                profile.aggressive[street] += action == 'raise'
                if due:
                    move = 0 if action == 'fold' else 1 if action == 'call' else 2
                    profile.responses[street][move] += 1
                    if street == 3 and prior_raises == 1 and active == 2:
                        profile.river_response[size][move] += 1
                if street >= 2 and action == 'raise':
                    late.add((seat, street))
            active -= action == 'fold'
        for seat in seen:
            self.profiles[seat].hands += 1
            self.profiles[seat].raises += seat in raised
        board = [CARDS[card] for card in summary['board']]
        shown = summary.get('shown', {})
        for seat, street in late:
            totals = self.profiles[seat].late[street]
            totals[0] += 1
            if str(seat) in shown:
                public = board[:street + 2]
                ranks = [card % 13 for card in public]
                bits = card_bits(public)
                private = card_bits(CARDS[card] for card in shown[str(seat)])
                tier = made_tier(hand_rank(bits | private), hand_rank(bits) if street == 3 else -1, ranks)
                totals[1] += 1
                totals[2] += tier < 0.48

    def act(self, state):
        start = perf_counter()
        if len(self.profiles) != len(state['stacks']):
            self.on_table_start({'num_players': len(state['stacks']), 'seat': state['seat'],
                                 'big_blind': state['big_blind']})
        if state['street'] == 'preflop':
            return choose_preflop(state, self.profiles, self.policy_rng)
        allowance = 0.0027 if self.used < 3.8 else 0.0014 if self.used < 6.0 else 0.00070
        decision = self.postflop(state, start + allowance)
        self.used += perf_counter() - start
        return decision

    def postflop(self, state, deadline):
        seat, pot, call = state['seat'], state['pot'], state['to_call']
        stacks, bets = state['stacks'], state['bets']
        opponents = [i for i, folded in enumerate(state['folded']) if i != seat and not folded]
        active = [i for i in opponents if stacks[i]]
        can_raise = 'raise' in state['legal_actions']
        if not opponents or (not active and not call):
            return CHECK
        hole = [CARDS[card] for card in state['hole_cards']]
        board = [CARDS[card] for card in state['board']]
        street = STREETS[state['street']]
        history = state['history']
        if self.hand != state['hand_number'] or self.line.cursor > len(history):
            self.hand = state['hand_number']
            self.line = BettingLine(len(stacks))
        for event in history[self.line.cursor:]:
            self.line.add(event, state['big_blind'])
        ranges = range_features(self.line, self.profiles, opponents, street)
        board_mask = card_bits(board)
        hole_mask = card_bits(hole)
        hero_rank = hand_rank(board_mask | hole_mask)
        ranks = [card % 13 for card in board]
        river = street == 3
        tier = made_tier(hero_rank, hand_rank(board_mask) if river else -1, ranks)
        position = all((i - state['button'] - 1) % len(stacks) < (seat - state['button'] - 1) % len(stacks)
                       for i in active)
        rows = []
        if river and len(opponents) == 1:
            sizing = not call and position and can_raise
            rows = river_range(hole, board, ranges[0], self.equity_rng,
                               min(deadline - (0.00040 if sizing else 0.00008), perf_counter() + 0.00175))
            total = sum(row[2] for row in rows)
            equity = sum(row[0] * row[2] for row in rows) / total if total else 0.5
        else:
            trials = 88 if len(opponents) < 3 else 66
            equity = joint_equity(hole, board, ranges, self.equity_rng, deadline - 0.00015, trials)
        if call:
            price = call / (pot + call)
            margin = 0.015 if river else 0.032 + (0.024 if not position else 0.0)
            if not active or call == stacks[seat]:
                margin = 0.010
            if river and price >= 0.28 and tier < 0.75:
                margin += 0.04
            if equity < price + margin:
                return FOLD
            if can_raise and tier >= 0.82 and equity >= (0.82 if river else 0.72):
                return raise_to(state, max(bets) + 0.68 * (pot + call))
            return CALL
        if not can_raise:
            return CHECK
        if river and len(opponents) == 1 and position and len(rows) >= 56:
            effective = min(stacks[seat], stacks[opponents[0]], state['max_raise_to'] - bets[seat])
            minimum = state['min_raise_to'] - bets[seat]
            if effective >= minimum:
                wagers = sorted({min(effective, max(minimum, round(frac * pot))) for frac in (0.37, 0.77)})
                cap = state.get('raise_cap')
                can_reraise = not cap or state['raises_this_street'] + 1 < cap
                candidates = [(wager, can_reraise and wager < stacks[seat] and wager < stacks[opponents[0]])
                              for wager in wagers]
                wager = river_sizing(rows, pot, candidates, self.profiles[opponents[0]], deadline)
                if wager is not None:
                    return raise_to(state, bets[seat] + wager)
                return CHECK
        target = 0.64 if len(opponents) == 1 else 0.53 if len(opponents) == 2 else 0.47
        if tier >= 0.57 and equity > target:
            if (len(opponents) == 1 and
                    check_after_counterraise(state, opponents[0], position, hero_rank, tier, board_mask, hole_mask)):
                return CHECK
            size = 0.77 if tier >= 0.86 else 0.48
            return raise_to(state, bets[seat] + size * pot)
        if not river and len(active) == 1 and position and tier < 0.57 and equity >= 0.23:
            fold, _ = self.profiles[active[0]].response(street, 0)
            if self.policy_rng.random() < max(0.0, min(0.30, 0.65 * (fold - 0.38))):
                return raise_to(state, bets[seat] + 0.33 * pot)
        return CHECK
