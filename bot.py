"""A range-based no-limit Hold'em agent for Imperial AI Hack's Poker Bots track."""

import gc
from itertools import chain, combinations
from math import ceil
from random import Random
from time import perf_counter

# Garbage collection pauses can blow the 10 ms limit; collect between hands instead.
gc.disable()

F_SD, F_SIZE, F_STEAL, F_VALUE = 1, 1, 1, 1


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


def starting_strength(first, second):
    high, low = sorted((first % 13, second % 13), reverse=True)
    if high == low:
        return (31, 35, 39, 43, 49, 55, 62, 68, 75, 84, 91, 96, 100)[high]
    suited = first // 13 == second // 13
    gap = high - low - 1
    score = 2.9 * high + 2.0 * low - 1.6 * min(gap, 5)
    if suited:
        score += 9 + 5 * (gap <= 1)
    if high >= 10 and low >= 8:
        score += 5 * (high - 9)
    if high == 12:
        score += 8 + 4 * (suited and low <= 3)
    return score


STARTING = tuple(tuple(starting_strength(a, b) for b in DECK) for a in DECK)
RIVER_HOLDINGS = [(CARD_BITS[a] | CARD_BITS[b], STARTING[a][b]) for a, b in combinations(DECK, 2)]
# A time-limited prefix should cover the deck instead of favoring low card indices.
Random(20417).shuffle(RIVER_HOLDINGS)


def card_bits(cards):
    return sum(CARD_BITS[c] for c in cards)


def preflop_slot(seat, button, count):
    return (seat - button - 3) % count if count > 2 else (seat != button)


class Profile:
    """Track observed action frequencies, with priors for a fresh table."""

    def __init__(self):
        self.hands = 0
        self.entered = 0
        self.raised = 0
        self.faced = 0
        self.folded = 0
        self.post_actions = 0
        self.post_raises = 0
        self.pf_faced = 0
        self.pf_folded = 0
        self.shows = 0
        self.weak_shows = 0

    @property
    def loose(self):
        return (self.entered + 6) / (self.hands + 24)

    @property
    def raises(self):
        return (self.raised + 4) / (self.hands + 28)

    @property
    def folds(self):
        return (self.folded + 8) / (self.faced + 18)

    @property
    def aggression(self):
        return (self.post_raises + 4) / (self.post_actions + 22)

    @property
    def pf_folds(self):
        """How often this seat folds when facing a preflop raise."""
        return (self.pf_folded + 5) / (self.pf_faced + 8)

    @property
    def bluffy(self):
        """Share of turn/river aggression that turned out weak at showdown."""
        return (self.weak_shows + 1.5) / (self.shows + 6)

    @property
    def value_weight(self):
        """How much to trust this seat's bets as strength (Poki-style reweighting)."""
        old = max(0.15, 1.40 - 3.0 * self.aggression)
        shown = max(0.25, min(1.5, 1.6 - 2.4 * self.bluffy))
        w = 6 / (6 + self.shows) if F_SD else 1.0
        return w * old + (1 - w) * shown


def raise_to(state, target):
    return {'action': 'raise', 'amount': round(max(state['min_raise_to'],
                                                  min(target, state['max_raise_to'])))}


def action_ranges(state, opponents, profiles):
    """Build one soft starting-hand cutoff and one postflop bias per seat."""
    count = len(state['stacks'])
    street = state['street']
    bb = state['big_blind']
    pre = [0.] * count
    post = [0.] * count
    current = bb
    pot = 0
    street_bets = [0] * count
    last_street = 'preflop'
    for event in state['history']:
        seat, action = event['seat'], event['action']
        if event['street'] != last_street:
            last_street = event['street']
            street_bets = [0] * count
        added = 0
        if action in ('raise', 'small_blind', 'big_blind'):
            added = event['amount'] - street_bets[seat]
            street_bets[seat] = event['amount']
        elif action == 'call':
            added = event['amount']
            street_bets[seat] += added
        pot_before = pot
        pot += added
        if event['street'] == 'preflop':
            if action == 'raise':
                current = event['amount']
                slot = preflop_slot(seat, state['button'], count)
                pre[seat] = 47 + (5 if slot < count - 5 else 0) + min(25, current / bb * 1.9)
            elif action == 'call':
                pre[seat] = max(pre[seat], min(65, 19 + current / bb * 2.7))
        elif action == 'raise':
            # Bigger bets relative to the pot mean stronger ranges.
            size = 0.7 + 0.6 * min(1.6, added / max(bb, pot_before)) if F_SIZE else 1.0
            post[seat] += (0.68 if event['street'] == street else 0.34) * size
        elif action == 'call':
            post[seat] += 0.24 if event['street'] == street else 0.13

    result = []
    for seat in opponents:
        model = profiles[seat]
        cutoff = max(0, pre[seat] - 78 * (model.loose - 0.25) - 54 * (model.raises - 0.14))
        bias = min(2.6, post[seat]) * model.value_weight
        result.append((cutoff, bias))
    return result


def board_pair_strength(board):
    """Return the board's made pair, two pair or trips without its kickers."""
    ranks = [card % 13 + 1 for card in board]
    groups = sorted(((ranks.count(rank), rank) for rank in set(ranks)), reverse=True)
    count, rank = groups[0]
    if count == 3:
        return (3 << 20) | (rank << 16)
    if count == 2 and len(groups) > 1 and groups[1][0] == 2:
        return (2 << 20) | (rank << 16) | (groups[1][1] << 12)
    return (1 << 20) | (rank << 16) if count == 2 else 0


def current_quality(value, board_rank, board_pairs):
    category = value >> 20
    if value <= board_rank:
        return 0.02
    if 1 <= category <= 3 and (value & (0xfff000 if category == 2 else 0xff0000)) == board_pairs:
        # A shared made hand with better kickers is weaker evidence than
        # making or improving the pair, two pair or trips with a hole card.
        return 0.14
    if category == 1:
        return 0.30 + (value >> 16 & 15) * 0.026
    return (0.06, 0.40, 0.72, 0.94, 1.06, 1.15, 1.24, 1.30, 1.34)[category]


def holding_weight(strength, cutoff, adjustment=0.0):
    """The integer weight corresponding to the range model's acceptance chance."""
    weight = 77 + (strength - cutoff) * 2.7
    weight = 12 if weight < 12 else min(100, weight)
    return ceil(max(7, min(100, weight + adjustment)))


def river_equity(hole_bits, board, cutoff, bias, rng, deadline):
    """Enumerate a heads-up river range, stopping early on a slow host."""
    board_bits = card_bits(board)
    blocked = hole_bits | board_bits
    mine = hand_rank(blocked)
    board_rank = hand_rank(board_bits)
    board_pairs = board_pair_strength(board)
    bias_scale = 95 * bias if bias > 0.16 else 0
    offset = rng.randrange(len(RIVER_HOLDINGS))
    holdings = chain(RIVER_HOLDINGS[offset:], RIVER_HOLDINGS[:offset])
    total = wins = ties = 0
    for i, (mask, strength) in enumerate(holdings, start=1):
        if not mask & blocked:
            theirs = hand_rank(board_bits | mask)
            adjustment = bias_scale * (current_quality(theirs, board_rank, board_pairs) - 0.62) if bias_scale else 0
            weight = holding_weight(strength, cutoff, adjustment)
            total += weight
            if mine > theirs:
                wins += weight
            elif mine == theirs:
                ties += weight
        if total and i % 32 == 0 and perf_counter() >= deadline:
            break
    return (wins + 0.5 * ties) / total, wins / total


def estimate_equity(hole, board, ranges, rng, started=None):
    """Estimate showdown share against card-disjoint opponent ranges."""
    if not ranges:
        return 1.0, 1.0
    now = perf_counter()
    started = now if started is None else started
    hole_bits = card_bits(hole)
    if len(board) == 5 and len(ranges) == 1:
        cutoff, bias = ranges[0]
        deadline = min(now + 0.0036, started + 0.0042)
        return river_equity(hole_bits, board, cutoff, bias, rng, deadline)

    known = hole + board
    available = [card for card in DECK if card not in known]
    board_bits = card_bits(board)
    complete = 5 - len(board)
    board_rank = hand_rank(board_bits) if complete == 0 else -1
    board_pairs = board_pair_strength(board) if board else 0
    river_rank = hand_rank(board_bits | hole_bits) if complete == 0 else 0
    trials = 105 if len(ranges) <= 2 else 76
    deadline = min(now + 0.0015, started + 0.0030)
    weighted_ranges = [(cutoff, 95 * bias if board and bias > 0.16 else 0) for cutoff, bias in ranges]
    equity = 0.0
    wins = 0
    samples = 0
    draw = rng.randrange

    for _ in range(trials):
        pool = available.copy()
        opposing = []
        for cutoff, bias_scale in weighted_ranges:
            size = len(pool)
            while True:
                x = draw(size)
                y = draw(size - 1)
                if y >= x:
                    y += 1
                one, two = pool[x], pool[y]
                mask = CARD_BITS[one] | CARD_BITS[two]
                adjustment = 0.0
                if bias_scale:
                    quality = current_quality(hand_rank(board_bits | mask), board_rank, board_pairs)
                    adjustment = bias_scale * (quality - 0.62)
                if draw(100) < holding_weight(STARTING[one][two], cutoff, adjustment):
                    break
                # Drop the incomplete trial on timeout. Accepting the last
                # proposal would add unweighted holdings to tight ranges.
                if perf_counter() >= deadline:
                    return equity / max(1, samples), wins / max(1, samples)
            pool[max(x, y)] = pool[-1]
            pool.pop()
            pool[min(x, y)] = pool[-1]
            pool.pop()
            opposing.append(mask)

        full_board = board_bits | card_bits(rng.sample(pool, complete)) if complete else board_bits
        mine = hand_rank(full_board | hole_bits) if complete else river_rank
        ties = 1
        for mask in opposing:
            theirs = hand_rank(full_board | mask)
            if theirs > mine:
                break
            ties += theirs == mine
        else:
            equity += 1 / ties
            wins += ties == 1
        samples += 1
        if perf_counter() >= deadline:
            break
    return equity / samples, wins / samples


class Agent:
    def __init__(self):
        self.profiles = []
        self.rng = Random(73)

    def on_table_start(self, info):
        self.profiles = [Profile() for _ in range(info['num_players'])]
        self.rng.seed(73 + info['seat'])

    def on_hand_end(self, summary):
        entered, raised, seen = set(), set(), set()
        current = 0
        street = None
        bets = [0] * len(self.profiles)
        late_aggr = set()
        pf_raised = False
        for event in summary['history']:
            seat, action = event['seat'], event['action']
            profile = self.profiles[seat]
            if event['street'] != street:
                street = event['street']
                current = 0
                bets = [0] * len(self.profiles)
            amount = event['amount']
            if street in ('turn', 'river') and action == 'raise':
                late_aggr.add(seat)
            if street == 'preflop':
                if pf_raised and action in ('fold', 'call', 'raise') and current > bets[seat]:
                    profile.pf_faced += 1
                    profile.pf_folded += action == 'fold'
                if action == 'raise':
                    pf_raised = True
                seen.add(seat)
                if action in ('call', 'raise'):
                    entered.add(seat)
                if action == 'raise':
                    raised.add(seat)
            elif action in ('check', 'call', 'raise', 'fold'):
                profile.post_actions += 1
                profile.post_raises += action == 'raise'
                if current > bets[seat]:
                    profile.faced += 1
                    profile.folded += action == 'fold'
            if action in ('raise', 'small_blind', 'big_blind'):
                bets[seat] = amount
                current = max(current, amount)
            elif action == 'call':
                bets[seat] += amount
        for seat in seen:
            profile = self.profiles[seat]
            profile.hands += 1
            profile.entered += seat in entered
            profile.raised += seat in raised
        board = [CARDS[c] for c in summary.get('board') or []]
        if len(board) == 5 and late_aggr:
            board_bits = card_bits(board)
            board_rank = hand_rank(board_bits)
            top = max(c % 13 for c in board) + 1
            for key, cards in (summary.get('shown') or {}).items():
                seat = int(key)
                if seat not in late_aggr or seat >= len(self.profiles) or not cards:
                    continue
                value = hand_rank(board_bits | card_bits([CARDS[c] for c in cards]))
                category = value >> 20
                weak = value <= board_rank or category == 0 or (
                    category == 1 and (value >> 16 & 15) < top)
                profile = self.profiles[seat]
                profile.shows += 1
                profile.weak_shows += weak
        self.hands_seen = getattr(self, 'hands_seen', 0) + 1
        if self.hands_seen % 25 == 0:
            gc.collect()

    def act(self, state):
        self.started = perf_counter()
        seat = state['seat']
        stacks = state['stacks']
        if len(self.profiles) != len(stacks):
            self.on_table_start({'num_players': len(stacks), 'seat': seat})
        opponents = [i for i, folded in enumerate(state['folded']) if i != seat and not folded]
        hole = [CARDS[c] for c in state['hole_cards']]
        if state['street'] == 'preflop':
            return self.preflop(state, opponents, hole)
        return self.postflop(state, opponents, hole)

    def preflop(self, state, opponents, hole):
        seat, bb, call = state['seat'], state['big_blind'], state['to_call']
        raises, bets, stacks = state['raises_this_street'], state['bets'], state['stacks']
        can_raise = state['min_raise_to'] is not None
        current = max(bets)
        score = STARTING[hole[0]][hole[1]]
        high, low = sorted((card % 13 for card in hole), reverse=True)
        pocket = high == low
        suited = hole[0] // 13 == hole[1] // 13
        slot = preflop_slot(seat, state['button'], len(stacks))
        left = len(stacks) - 1 - slot
        limpers = sum(event['action'] == 'call' for event in state['history']) if not raises else 0

        if not raises:
            opening = 34 + 5 * max(0, left - 2) if len(stacks) > 2 else 24
            if left == 1 and len(stacks) > 2:
                opening = 32
            if call == 0:
                opening = 48
            if limpers:
                opening += 4 + 2 * min(limpers, 4)
            elif F_STEAL and call and len(stacks) > 2:
                behind = [(seat + k) % len(stacks) for k in range(1, len(stacks))]
                behind = [i for i in behind if not state['folded'][i] and bets[i] < bb * 2
                          and preflop_slot(i, state['button'], len(stacks)) > slot]
                steal = 1.0
                for i in behind:
                    steal *= self.profiles[i].pf_folds
                opening -= max(0, min(14, 40 * (steal - 0.35)))
            if can_raise and score >= opening:
                size = (2.6 + 0.85 * limpers + 0.35 * (left <= 1)) * bb
                return raise_to(state, size)
            if call == 0:
                return CHECK
            if limpers and (pocket or (suited and score >= 28)) and (left <= 2 or limpers >= 2):
                return CALL
            return FOLD

        aggressor = next((a['seat'] for a in reversed(state['history']) if a['action'] == 'raise'), seat)
        profile = self.profiles[aggressor]
        loose = max(-9, min(28, 58 * (profile.raises - 0.14)))
        opener_slot = preflop_slot(aggressor, state['button'], len(stacks))
        early = 5 if opener_slot < len(stacks) - 5 else 0
        callers = sum(i != aggressor and bets[i] >= current for i in opponents)
        price = current / bb
        committed = call >= stacks[seat] or price >= 24
        if committed:
            threshold = (83 if raises <= 1 else 89) - loose + 3 * callers
            ak = high == 12 and low == 11
            if score < threshold and not (ak and (suited or loose >= 5) and raises == 1):
                return FOLD
            contenders = [i for i in opponents if bets[i] >= current or i == aggressor]
            if callers > 1 or not pocket or high < 11:
                equity, _ = estimate_equity(hole, [], action_ranges(state, contenders, self.profiles),
                                            self.rng, self.started)
                if equity < call / (state['pot'] + call) + (0.04 if price < 60 else 0.015):
                    return FOLD
            if can_raise and pocket and high >= 11 and price <= 65:
                return raise_to(state, state['max_raise_to'])
            return CALL if call else CHECK

        if raises >= 2:
            if can_raise and pocket and high >= (10 if loose >= 10 else 11):
                size = state['max_raise_to'] if price >= 14 else current * 2.35
                return raise_to(state, size)
            threshold = 76 + early + 0.7 * price - loose
            if score >= threshold or (suited and high == 12 and low == 11 and price <= 13):
                return CALL if call else CHECK
            return FOLD if call else CHECK

        three_bet = 78 + early - loose - min(7, callers * 3)
        if can_raise and score >= three_bet:
            multiplier = 3.1 + 0.45 * (left <= 1) + 0.75 * callers
            return raise_to(state, current * multiplier)
        in_big_blind = bets[seat] >= bb and call == current - bb
        threshold = 55 + early + min(16, (price - 2) * 3) - loose
        threshold -= 9 * in_big_blind + 4 * (left in (2, 3)) + 3 * min(2, callers)
        set_mine = pocket and price <= 4.5 and (in_big_blind or left in (1, 2, 3) or callers >= 2)
        if score >= threshold or set_mine:
            return CALL if call else CHECK
        return FOLD if call else CHECK

    def postflop(self, state, opponents, hole):
        board = [CARDS[c] for c in state['board']]
        seat, pot, call = state['seat'], state['pot'], state['to_call']
        bets, stacks = state['bets'], state['stacks']
        can_raise = state['min_raise_to'] is not None
        live = [i for i in opponents if stacks[i] > 0]
        count = len(opponents)
        if not count or (not live and not call):
            return CHECK
        river = len(board) == 5
        ranks = action_ranges(state, opponents, self.profiles)
        equity, wins = estimate_equity(hole, board, ranks, self.rng, self.started)
        score = hand_rank(card_bits(hole + board))
        category = score >> 20
        board_score = hand_rank(card_bits(board)) if river else -1
        board_ranks = [card % 13 for card in board]
        high = max(board_ranks) + 1
        top_pair = category == 1 and (score >> 16 & 15) >= high and score > board_score
        own_strength = score > board_score and (category >= 2 or top_pair)
        board_pairs = board_pair_strength(board)
        shared_pair = 1 <= category <= 3 and (score & (0xfff000 if category == 2 else 0xff0000)) == board_pairs
        # A pair on the board is not an extra pair made by our hole cards.
        if category == 2 and len(set(board_ranks)) < len(board_ranks):
            first, second = score >> 16 & 15, score >> 12 & 15
            own_strength = min(first, second) >= high - 2 or first > high
        own_strength = own_strength and not shared_pair

        button = state['button']
        seat_order = (seat - button - 1) % len(stacks)
        position = bool(live) and all((i - button - 1) % len(stacks) < seat_order for i in live)
        fold_rate = sum(self.profiles[i].folds for i in live) / max(1, len(live))
        price = call / (pot + call)
        if call:
            aggressor = next((a['seat'] for a in reversed(state['history'])
                              if a['street'] == state['street'] and a['action'] == 'raise'), None)
            model = self.profiles[aggressor] if aggressor is not None else None
            aggression = model.aggression if model else 0.18
            bluffy = model.bluffy if model else 0.25
            margin = (0.015 if river else 0.055) + (0.022 if count > 1 else 0)
            margin += 0.05 * (not position and not river)
            if F_SD:
                margin -= max(-0.04, min(0.055, (bluffy - 0.25) * 0.25))
            else:
                margin -= min(0.055, max(0., aggression - 0.20) * 0.3)
            if call == stacks[seat] or not live:
                margin = 0.018
            if not own_strength and call >= 0.45 * pot and aggression < 0.33:
                margin += 0.045
            reraises = state['raises_this_street'] >= 2
            if reraises and category <= 2 and call > state['big_blind'] * 3:
                margin += 0.07
            if equity < price + margin:
                return FOLD
            value_raise = own_strength and wins > (0.77 if count > 1 else 0.81)
            value_raise &= category >= (3 if reraises else 2)
            if can_raise and value_raise:
                current = max(bets)
                size = current + (pot + call) * (0.67 if river else 0.79)
                if state['max_raise_to'] - size < pot * 0.45 and wins > 0.86:
                    size = state['max_raise_to']
                return raise_to(state, size)
            return CALL

        if not can_raise:
            return CHECK

        value_threshold = (0.62 if count == 1 else 0.53 if count == 2 else 0.46)
        value_threshold += 0.08 * (river and category < 3) + 0.15 * (fold_rate > 0.64)
        if (own_strength or (position and category == 1 and not shared_pair and score > board_score
                             and fold_rate < 0.30)) and wins >= value_threshold:
            size = 0.42 if category == 1 and (river or count == 1) else 0.66
            if not river and count >= 2:
                size += 0.10
            if wins > 0.85 and category >= 3:
                size = 0.92 if fold_rate < 0.51 else 0.72
            if F_VALUE and fold_rate < 0.34 and category >= 2:
                size += 0.15
            target = bets[seat] + size * pot
            if wins > 0.85 and state['max_raise_to'] - target < pot * 0.48:
                target = state['max_raise_to']
            return raise_to(state, target)

        # Semi-bluff with equity or use a small, selective stab into folds.
        if count == 1 and live:
            suit_counts = [sum(card // 13 == suit for card in board) for suit in range(4)]
            flush_blocker = any(card % 13 >= 11 and suit_counts[card // 13] >= 3 for card in hole)
            initiative = next((a['seat'] == seat for a in reversed(state['history'])
                               if a['action'] == 'raise'), False)
            chance = 0.0
            if not river and (position or initiative) and equity >= 0.25:
                chance = 0.16 + 0.55 * max(0., fold_rate - 0.38)
            if fold_rate > 0.61 and position and (not river or flush_blocker) and equity < 0.36:
                chance = max(chance, 0.35 if river else 0.44)
            if self.rng.random() < chance:
                return raise_to(state, bets[seat] + (0.54 if river else 0.38) * pot)
        return CHECK
