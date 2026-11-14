"""Shared helpers for the test opponents in field/ (copied from bot.py)."""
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


def card_bits(cards):
    return sum(CARD_BITS[c] for c in cards)


def info(state):
    hole = [CARDS[c] for c in state["hole_cards"]]
    board = [CARDS[c] for c in state["board"]]
    pre = STARTING[hole[0]][hole[1]]
    if not board:
        return pre, -1, False, 0
    score = hand_rank(card_bits(hole + board))
    bscore = hand_rank(card_bits(board)) if len(board) == 5 else -1
    cat = score >> 20
    # treat board-only hands as nothing
    if len(board) == 5 and score <= bscore:
        cat = 0
    branks = [c % 13 for c in board]
    if cat == 2 and len(set(branks)) < len(branks):
        cat = 1
    if cat == 1:
        pair = (score >> 16) & 15
        if pair - 1 < max(branks) and pair - 1 not in [c % 13 for c in hole]:
            pass
    suits = [c // 13 for c in hole + board]
    draw = len(board) < 5 and any(suits.count(s) == 4 for s in range(4))
    top = cat == 1 and ((score >> 16) & 15) - 1 >= max(branks)
    return pre, cat + (0.5 if top else 0), draw, score


def act_raise(state, amount):
    if state["min_raise_to"] is None:
        return {"action": "call"} if state["to_call"] else {"action": "check"}
    return {"action": "raise", "amount": int(max(state["min_raise_to"], min(amount, state["max_raise_to"])))}


def passive(state):
    return {"action": "check"} if state["to_call"] == 0 else {"action": "fold"}


def call(state):
    return {"action": "call"} if state["to_call"] else {"action": "check"}
