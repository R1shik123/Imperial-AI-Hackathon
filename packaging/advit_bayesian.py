# Local opponent port of advitrocks9/fullhouse-bot @ e504793d480b.
# MIT License. Copyright (c) 2026 Advit Arora. See LICENSE-advit.
"""
Bayesian Exploiter -- Fullhouse Hackathon submission.

Strategy architecture:
  1. WARMUP -- build a 169-bucket preflop equity lookup table with eval7
     Monte Carlo (called inside the 30 s warmup budget so it doesn't eat
     into the 2 s per-action budget later).
  2. OPPONENT MODELLING -- parse match_action_log to track per-bot VPIP /
     PFR. Tag the table as nits / normal / maniacs and shift our equity
     thresholds accordingly.
  3. PREFLOP -- decisions are driven by the equity table, position
     (postflop seat order), and table tag, with explicit iso-raise and
     squeeze logic against limpers / open-callers.
  4. POSTFLOP -- range-filtered Monte Carlo equity with eval7. Opponent
     hands are sampled by rejection from the top-X% buckets, where X
     tightens with preflop and postflop aggression (Bayesian narrowing).
  5. SURVIVAL TAX -- cumulative chip math. Calls demand pot odds plus
     a buffer that grows with the fraction of our stack at risk, so we
     never coin-flip our tournament life on a 51/49.

Engineering notes:
  - HAND_TRACKER is keyed by state["hand_id"] and is the ONLY way we
    distinguish preflop from postflop aggression. We update the preflop
    raise count while street == "preflop" and lock it on the first
    postflop call, instead of trying to bucket the flat action_log.
  - Every decide() call is wrapped in a top-level try / except so a
    surprise exception falls back to check (when legal) or fold rather
    than killing the bot container.
"""

import json
import time
from collections import defaultdict
from pathlib import Path
from random import Random

from fullhouse_adapter import FullhouseOpponent
from lucas_bot_packaged import EQUITY_BACKEND, eval7

random = Random()

BOT_NAME = "Bayesian Exploiter"
BOT_AVATAR = "robot_4"

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SMALL_BLIND = 50
BIG_BLIND = 100
RANKS = "23456789TJQKA"
SUITS = "shdc"
RANK_ORDER = {r: i for i, r in enumerate(RANKS)}
ALL_CARD_STRS = [r + s for r in RANKS for s in SUITS]

# ---------------------------------------------------------------------------
# Global state -- one Python process per match, so these reset per match
# ---------------------------------------------------------------------------

PREFLOP_EQUITY = {}            # bucket key -> equity vs random hand
SORTED_EQUITY = []             # combo-weighted equities, sorted descending
TOP_BUCKET_CACHE = {}          # pct -> frozenset of bucket keys in top pct%
HAND_TRACKER = {}              # hand_id -> per-hand metadata
OPPONENT_STATS = defaultdict(  # bot_id -> participation / vpip / pfr sets
    lambda: {"hands": set(), "vpip": set(), "pfr": set()}
)
CARD_CACHE = {}                # card string -> eval7.Card

MY_BOT_ID = None
WARMUP_DONE = False


# ---------------------------------------------------------------------------
# Card helpers
# ---------------------------------------------------------------------------

def _card(s):
    """Cached eval7.Card constructor (avoid rebuilding objects in MC loops)."""
    obj = CARD_CACHE.get(s)
    if obj is None:
        obj = eval7.Card(s)
        CARD_CACHE[s] = obj
    return obj


def _hand_bucket(cards):
    """Return the 169-bucket key for two card strings, e.g. 'AKo', 'AKs', 'AA'."""
    c1, c2 = cards[0], cards[1]
    r1, s1 = c1[0], c1[1]
    r2, s2 = c2[0], c2[1]
    if r1 == r2:
        return r1 + r2
    if RANK_ORDER[r1] < RANK_ORDER[r2]:
        r1, r2 = r2, r1
    return r1 + r2 + ("s" if s1 == s2 else "o")


def _bucket_combos(bucket):
    """How many starting-hand combos this bucket represents (pair=6, suited=4, off=12)."""
    if len(bucket) == 2:
        return 6
    return 4 if bucket.endswith("s") else 12


def _all_buckets():
    """Yield (bucket_key, representative cards) for every 169-bucket starting hand."""
    for i, r1 in enumerate(RANKS):
        for j, r2 in enumerate(RANKS):
            if i == j:
                yield (r1 + r2, [r1 + "s", r1 + "h"])
            elif i > j:
                yield (r1 + r2 + "s", [r1 + "s", r2 + "s"])
            else:  # i < j -- emit unsuited version only once, with high rank first
                yield (r2 + r1 + "o", [r2 + "s", r1 + "h"])


# ---------------------------------------------------------------------------
# Preflop equity table
# ---------------------------------------------------------------------------

def _mc_equity_vs_random(card_strs, n_iter):
    """Estimate equity of hero vs ONE random opponent on a random board."""
    hero = [_card(c) for c in card_strs]
    used = set(card_strs)
    deck_cards = [_card(c) for c in ALL_CARD_STRS if c not in used]
    wins = 0
    ties = 0
    for _ in range(n_iter):
        sample = random.sample(deck_cards, 7)
        opp = sample[:2]
        board = sample[2:7]
        h = eval7.evaluate(hero + board)
        v = eval7.evaluate(opp + board)
        if h > v:
            wins += 1
        elif h == v:
            ties += 1
    return (wins + 0.5 * ties) / n_iter


def _estimate_equity_fallback(bucket):
    """Closed-form approximation used when the MC table hasn't been built."""
    def rank_val(r):
        return RANK_ORDER[r] + 2

    if len(bucket) == 2:  # pair
        rv = rank_val(bucket[0])
        return 0.50 + (rv - 2) / 12.0 * 0.35

    r1, r2, s = bucket[0], bucket[1], bucket[2]
    v1, v2 = rank_val(r1), rank_val(r2)
    high, low = max(v1, v2), min(v1, v2)
    gap = high - low - 1

    base = 0.32 + (high - 2) / 12.0 * 0.25
    base += (low - 2) / 12.0 * 0.06
    if s == "s":
        base += 0.035
    if gap == 0:
        base += 0.030
    elif gap == 1:
        base += 0.012
    return min(0.72, max(0.30, base))


def _build_preflop_table(time_budget_s=25.0):
    """Populate PREFLOP_EQUITY with MC values. Falls back to closed-form on timeout."""
    deadline = time.time() + time_budget_s
    buckets = list(_all_buckets())
    # Adaptive iteration count: aim to finish well inside the budget.
    # eval7 evaluates ~ a million 7-card hands per second on commodity HW;
    # 1500 iters * 2 evals * 169 buckets ~= 0.5M evals -> roughly 6-12 s.
    n_iter = 1500
    for bucket, cards in buckets:
        if bucket in PREFLOP_EQUITY:
            continue
        if time.time() > deadline:
            PREFLOP_EQUITY[bucket] = _estimate_equity_fallback(bucket)
            continue
        try:
            PREFLOP_EQUITY[bucket] = _mc_equity_vs_random(cards, n_iter)
        except Exception:
            PREFLOP_EQUITY[bucket] = _estimate_equity_fallback(bucket)
    _build_sorted_equities()


def _build_sorted_equities():
    """Build the combo-weighted, sorted equity list used for threshold queries."""
    global SORTED_EQUITY
    weighted = []
    for bucket, eq in PREFLOP_EQUITY.items():
        w = _bucket_combos(bucket)
        weighted.extend([eq] * w)
    weighted.sort(reverse=True)
    SORTED_EQUITY = weighted
    TOP_BUCKET_CACHE.clear()


def _top_buckets(pct):
    """Return the set of bucket keys in the top pct% by equity (weighted by combos)."""
    if pct >= 100:
        return None  # "no filter"
    if pct <= 0:
        return frozenset()
    cached = TOP_BUCKET_CACHE.get(pct)
    if cached is not None:
        return cached
    if not PREFLOP_EQUITY:
        return None
    items = sorted(PREFLOP_EQUITY.items(), key=lambda kv: -kv[1])
    total_combos = sum(_bucket_combos(b) for b, _ in items)
    cutoff = total_combos * pct / 100.0
    cumul = 0
    chosen = set()
    for bucket, _eq in items:
        if cumul >= cutoff:
            break
        chosen.add(bucket)
        cumul += _bucket_combos(bucket)
    result = frozenset(chosen)
    TOP_BUCKET_CACHE[pct] = result
    return result


def _equity_lookup(cards):
    bucket = _hand_bucket(cards)
    eq = PREFLOP_EQUITY.get(bucket)
    if eq is None:
        return _estimate_equity_fallback(bucket)
    return eq


# ---------------------------------------------------------------------------
# Postflop Monte Carlo
# ---------------------------------------------------------------------------

def _mc_postflop_equity(my_cards_str, board_str, n_opponents, opp_bucket_set, n_iter):
    """Estimate hero equity vs n_opponents drawn (by rejection) from opp_bucket_set."""
    if n_opponents < 1:
        return 1.0
    hero = [_card(c) for c in my_cards_str]
    board_cards = [_card(c) for c in board_str]
    used = set(my_cards_str) | set(board_str)
    deck = [c for c in ALL_CARD_STRS if c not in used]
    pool_size = len(deck)

    cards_to_complete_board = 5 - len(board_str)
    n_needed = 2 * n_opponents + cards_to_complete_board
    if n_needed > pool_size:
        return 0.5

    # Bound the rejection loop. Tight ranges can have low acceptance rates
    # (e.g., ~6% for opp_pct=6), so we cap total attempts and accept a
    # noisier estimate rather than blowing the 2 s budget.
    if opp_bucket_set is None:
        max_attempts = n_iter
    else:
        max_attempts = min(n_iter * 6, 1500)

    total = 0
    score = 0.0
    attempts = 0

    while total < n_iter and attempts < max_attempts:
        attempts += 1
        try:
            sample = random.sample(deck, n_needed)

            valid = True
            if opp_bucket_set is not None:
                for o in range(n_opponents):
                    c1 = sample[2 * o]
                    c2 = sample[2 * o + 1]
                    if _hand_bucket((c1, c2)) not in opp_bucket_set:
                        valid = False
                        break
            if not valid:
                continue

            opp_cards_list = []
            for o in range(n_opponents):
                opp_cards_list.append(
                    [_card(sample[2 * o]), _card(sample[2 * o + 1])]
                )
            board_extra = [
                _card(sample[2 * n_opponents + i])
                for i in range(cards_to_complete_board)
            ]
            full_board = board_cards + board_extra

            hero_score = eval7.evaluate(hero + full_board)
            opp_scores = [
                eval7.evaluate(opp + full_board) for opp in opp_cards_list
            ]
            best_opp = max(opp_scores)

            if hero_score > best_opp:
                score += 1.0
            elif hero_score == best_opp:
                tied = 1 + sum(1 for s in opp_scores if s == hero_score)
                score += 1.0 / tied
            total += 1
        except Exception:
            continue

    if total == 0:
        return 0.5
    return score / total


# ---------------------------------------------------------------------------
# Opponent modelling (VPIP / PFR from match_action_log)
# ---------------------------------------------------------------------------

def _update_opponent_model(state):
    """Re-derive per-bot stats from match_action_log.

    The match log is capped at 200 entries so a full re-scan per decision is
    cheap. We treat each bot's FIRST recorded action in a given hand_num as
    their preflop action -- blinds are NOT in match_action_log (only forced
    in engine.action_log), so the first entry is always a voluntary decision.
    """
    log = state.get("match_action_log") or []
    if not log:
        return

    OPPONENT_STATS.clear()
    seen_first = {}
    for entry in log:
        bot_id = entry.get("bot_id")
        hand_num = entry.get("hand_num")
        action = entry.get("action")
        if not bot_id or hand_num is None or not action:
            continue

        OPPONENT_STATS[bot_id]["hands"].add(hand_num)

        key = (hand_num, bot_id)
        if key in seen_first:
            continue
        seen_first[key] = True
        if action in ("call", "raise", "all_in"):
            OPPONENT_STATS[bot_id]["vpip"].add(hand_num)
        if action in ("raise", "all_in"):
            OPPONENT_STATS[bot_id]["pfr"].add(hand_num)


def _table_tag():
    """Classify table style based on aggregate opponent VPIP."""
    if not OPPONENT_STATS:
        return "normal"
    vpips = []
    for bot_id, stats in OPPONENT_STATS.items():
        if MY_BOT_ID is not None and bot_id == MY_BOT_ID:
            continue
        n_hands = len(stats["hands"])
        if n_hands >= 8:
            vpips.append(len(stats["vpip"]) / n_hands)
    if not vpips:
        return "normal"
    avg = sum(vpips) / len(vpips)
    if avg > 0.55:
        return "maniacs"
    if avg < 0.22:
        return "nits"
    return "normal"


# ---------------------------------------------------------------------------
# Hand tracker -- the engineering warning at the top of this file applies
# ---------------------------------------------------------------------------

def _update_hand_tracker(state):
    """Per-hand state -- crucially, lock the preflop raise count once the
    street transitions instead of trying to demultiplex it from action_log
    on every call."""
    hand_id = state["hand_id"]
    street = state["street"]
    log = state["action_log"]

    h = HAND_TRACKER.get(hand_id)
    if h is None:
        h = {
            "preflop_raises": 0,
            "preflop_aggressor_seats": [],
            "preflop_locked": False,
            "sb_seat": None,
            "bb_seat": None,
            "n_active_at_start": len(state["players"]),
        }
        HAND_TRACKER[hand_id] = h
        # Don't let the tracker grow unbounded across long matches.
        if len(HAND_TRACKER) > 80:
            for k in list(HAND_TRACKER.keys())[:-40]:
                HAND_TRACKER.pop(k, None)

    if h["sb_seat"] is None or h["bb_seat"] is None:
        for a in log:
            act = a.get("action")
            if act == "small_blind" and h["sb_seat"] is None:
                h["sb_seat"] = a.get("seat")
            elif act == "big_blind" and h["bb_seat"] is None:
                h["bb_seat"] = a.get("seat")
            if h["sb_seat"] is not None and h["bb_seat"] is not None:
                break

    if street == "preflop":
        seats = [
            a.get("seat")
            for a in log
            if a.get("action") in ("raise", "all_in")
        ]
        h["preflop_raises"] = len(seats)
        h["preflop_aggressor_seats"] = seats
    else:
        if not h["preflop_locked"]:
            h["preflop_locked"] = True
    return h


# ---------------------------------------------------------------------------
# Position + counts
# ---------------------------------------------------------------------------

def _position_score(state, h):
    """Postflop position quality, 0 = first to act (worst), 1 = last (best)."""
    n = len(state["players"])
    if n <= 1:
        return 0.5
    sb_seat = h.get("sb_seat")
    if sb_seat is None:
        return 0.5
    my_seat = state["seat_to_act"]
    if n == 2:
        bb_seat = h.get("bb_seat")
        if bb_seat is None:
            bb_seat = (sb_seat + 1) % 2
        return 0.0 if my_seat == bb_seat else 1.0
    pos = (my_seat - sb_seat) % n
    return pos / (n - 1)


def _count_voluntary_callers(state):
    """Preflop callers (excluding ourselves). Limps and call-of-raises both count."""
    if state["street"] != "preflop":
        return 0
    my_seat = state["seat_to_act"]
    n = 0
    for a in state["action_log"]:
        if a.get("action") == "call" and a.get("seat") != my_seat and a.get("amount", 0) > 0:
            n += 1
    return n


def _n_active_opponents(state):
    me = state["seat_to_act"]
    n = 0
    for p in state["players"]:
        if p.get("seat") == me:
            continue
        if p.get("is_folded"):
            continue
        n += 1
    return max(1, n)


# ---------------------------------------------------------------------------
# Action helpers
# ---------------------------------------------------------------------------

def _safe_raise_amount(state, target):
    """Clamp a desired raise total to a legal range.

    The engine handles two edge cases for us:
      * raise amount below min_raise_to is bumped up
      * raise that requires more chips than we have is converted to all_in
    So we only need to keep the value in a sane integer range.
    """
    my_bet = int(state.get("your_bet_this_street", 0))
    stack = int(state.get("your_stack", 0))
    max_total = my_bet + stack
    min_to = int(state.get("min_raise_to", BIG_BLIND))
    target = int(min(target, max_total))
    target = max(target, min_to)
    return target


def _survival_buffer(owed, stack):
    """Extra equity (above raw pot odds) demanded for calls that risk a big % of stack."""
    if stack <= 0:
        return 0.0
    risk = owed / stack
    if risk > 0.80:
        return 0.12
    if risk > 0.40:
        return 0.06
    return 0.0


def _survival_ok(state, equity):
    owed = int(state.get("amount_owed", 0))
    if owed <= 0:
        return True
    pot = int(state.get("pot", 0))
    stack = int(state.get("your_stack", 0))
    pot_odds = owed / max(pot + owed, 1)
    buffer = _survival_buffer(owed, stack)
    return equity >= pot_odds + buffer


# ---------------------------------------------------------------------------
# Preflop strategy
# ---------------------------------------------------------------------------

def _preflop_decision(state, h):
    cards = state.get("your_cards") or []
    if len(cards) != 2:
        return {"action": "check"} if state.get("can_check") else {"action": "fold"}

    equity = _equity_lookup(cards)

    owed = int(state.get("amount_owed", 0))
    cur_bet = int(state.get("current_bet", 0))
    min_raise = int(state.get("min_raise_to", BIG_BLIND))
    can_check = bool(state.get("can_check"))

    pf_raises = h["preflop_raises"]
    pos = _position_score(state, h)
    callers = _count_voluntary_callers(state)
    tag = _table_tag()
    n = len(state["players"])
    is_hu = n == 2

    # Style + position adjustments to the equity-lookup value.
    # Reference-bot fields skew passive, so we keep a fairly loose base
    # threshold and add a moderate position swing instead of going GTO-tight
    # from early position (which leaves chips on the table vs limp / call
    # types). HU gets an additional defensive bonus.
    eq_adj = equity
    if tag == "maniacs":
        eq_adj += 0.025
    elif tag == "nits":
        eq_adj -= 0.035
    eq_adj += pos * 0.05
    if is_hu:
        eq_adj += 0.04  # HU defends wider on both sides

    # ---- Unopened pot: open-raise / iso-raise / fold ----------------------
    if pf_raises == 0:
        # Isolate limpers with strong hands
        if callers >= 1 and eq_adj >= 0.62:
            size = (3 + callers) * BIG_BLIND
            raise_to = _safe_raise_amount(state, max(size, min_raise))
            return {"action": "raise", "amount": raise_to}

        # Standard open
        if eq_adj >= 0.50:
            size_bb = 2.5 if pos > 0.6 else 3.0
            size = int(size_bb * BIG_BLIND)
            raise_to = _safe_raise_amount(state, max(size, min_raise))
            return {"action": "raise", "amount": raise_to}

        if can_check:
            return {"action": "check"}

        # SB completing into a heads-up pot
        if owed <= BIG_BLIND and eq_adj >= 0.42 and _survival_ok(state, eq_adj):
            return {"action": "call"}

        return {"action": "fold"}

    # ---- One preflop raise: squeeze / 3-bet / call / fold -----------------
    if pf_raises == 1:
        # Squeeze: 1 raise + 1+ callers ahead, premium hand -> isolate
        if callers >= 1 and eq_adj >= 0.64:
            squeeze = int(cur_bet * (4 + callers) + callers * BIG_BLIND)
            raise_to = _safe_raise_amount(state, max(squeeze, min_raise))
            return {"action": "raise", "amount": raise_to}

        # 3-bet for value
        if eq_adj >= 0.68:
            three = int(cur_bet * 3)
            raise_to = _safe_raise_amount(state, max(three, min_raise))
            return {"action": "raise", "amount": raise_to}

        # Calling range -- HU defends wider, in-position looser than OOP.
        if is_hu:
            call_thresh = 0.52  # HU defends extremely wide
        elif pos > 0.55:
            call_thresh = 0.55
        else:
            call_thresh = 0.59
        if eq_adj >= call_thresh and _survival_ok(state, eq_adj):
            return {"action": "call"}

        # Cheap speculative call in late position (small pairs, suited
        # connectors etc. for set-mining + implied odds).
        if (
            owed <= 4 * BIG_BLIND
            and eq_adj >= 0.50
            and pos > 0.6
            and _survival_ok(state, eq_adj)
        ):
            return {"action": "call"}

        # HU BB: closing action with pot odds -- peel any half-decent hand
        if (
            is_hu
            and pos < 0.5
            and owed <= 3 * BIG_BLIND
            and eq_adj >= 0.48
            and _survival_ok(state, eq_adj)
        ):
            return {"action": "call"}

        if can_check:
            return {"action": "check"}
        return {"action": "fold"}

    # ---- 3-bet or worse: only premium hands continue ----------------------
    if pf_raises >= 3:
        # Facing a 4-bet or 5-bet
        if eq_adj >= 0.82:
            return {"action": "all_in"}
        if eq_adj >= 0.74 and _survival_ok(state, eq_adj):
            return {"action": "call"}
        if can_check:
            return {"action": "check"}
        return {"action": "fold"}

    # Facing exactly one reraise (3-bet)
    if eq_adj >= 0.80:
        # 4-bet for value with KK+ (and QQ in position vs maniacs)
        four = int(cur_bet * 2.4)
        raise_to = _safe_raise_amount(state, max(four, min_raise))
        return {"action": "raise", "amount": raise_to}

    if eq_adj >= 0.72 and _survival_ok(state, eq_adj):
        return {"action": "call"}

    # TT, AQ, AKo in late position vs a 3-bet (and wider vs maniacs)
    if eq_adj >= 0.66 and pos > 0.55 and _survival_ok(state, eq_adj):
        return {"action": "call"}

    if can_check:
        return {"action": "check"}
    return {"action": "fold"}


# ---------------------------------------------------------------------------
# Postflop strategy
# ---------------------------------------------------------------------------

def _postflop_decision(state, h):
    cards = state.get("your_cards") or []
    board = state.get("community_cards") or []
    if len(cards) != 2 or len(board) < 3:
        return {"action": "check"} if state.get("can_check") else {"action": "fold"}

    pot = int(state.get("pot", 0))
    owed = int(state.get("amount_owed", 0))
    stack = int(state.get("your_stack", 0))
    cur_bet = int(state.get("current_bet", 0))
    min_raise = int(state.get("min_raise_to", BIG_BLIND))
    can_check = bool(state.get("can_check"))

    n_opp = _n_active_opponents(state)
    pf_raises = h["preflop_raises"]
    tag = _table_tag()

    # Opponent assumed-range tightness (top-X% of preflop equity table)
    if n_opp > 2:
        opp_pct = 100  # multiway: skip the rejection-sampling overhead
    elif pf_raises >= 3:
        opp_pct = 6
    elif pf_raises >= 2:
        opp_pct = 12
    elif pf_raises == 1:
        opp_pct = 25
    else:
        opp_pct = 60

    # Table-style adjustment -- maniacs barrel wide, nits only bet value
    if tag == "maniacs":
        opp_pct = min(100, opp_pct + 25)
    elif tag == "nits":
        opp_pct = max(3, opp_pct - 10)

    # Bayesian narrowing -- a postflop bet / raise tightens the range further.
    # Scale by bet size relative to pot and by street depth.
    if owed > 0:
        narrow = 8
        bet_to_pot = owed / max(pot, 1)
        if bet_to_pot > 0.6:
            narrow += 5
        if bet_to_pot > 1.0:
            narrow += 7
        street_idx = {"flop": 0, "turn": 1, "river": 2}.get(state.get("street"), 0)
        narrow += street_idx * 3
        opp_pct = max(3, opp_pct - narrow)

    opp_buckets = _top_buckets(opp_pct) if opp_pct < 100 else None

    if n_opp == 1:
        n_iter = 200
    elif n_opp == 2:
        n_iter = 150
    else:
        n_iter = 100

    # Tight range + low acceptance -> drop a bit more iters to stay snappy
    if opp_buckets is not None and len(opp_buckets) < 25:
        n_iter = max(200, n_iter // 2)

    try:
        equity = _mc_postflop_equity(
            cards, board, n_opp, opp_buckets, n_iter
        )
    except Exception:
        equity = 0.45

    # ---- Free option to act (no bet to call) ------------------------------
    if can_check:
        # Strong: value-bet 2/3 pot
        if equity >= 0.70:
            size = int(pot * 0.70)
            raise_to = _safe_raise_amount(state, max(size, min_raise))
            return {"action": "raise", "amount": raise_to}
        # Solid: half-pot value bet
        if equity >= 0.60:
            size = int(pot * 0.55)
            raise_to = _safe_raise_amount(state, max(size, min_raise))
            return {"action": "raise", "amount": raise_to}
        # Marginal: small probe bet on flop / turn for fold equity
        if equity >= 0.52 and len(board) < 5:
            size = int(pot * 0.40)
            raise_to = _safe_raise_amount(state, max(size, min_raise))
            return {"action": "raise", "amount": raise_to}
        return {"action": "check"}

    # ---- Facing a bet: pot odds + survival tax ----------------------------
    pot_odds = owed / max(pot + owed, 1)
    buffer = _survival_buffer(owed, stack)
    required = pot_odds + buffer

    # Big value raise (only when not pot-committed on a marginal call)
    if equity >= 0.80 and (owed / max(stack, 1)) < 0.30:
        raise_to = _safe_raise_amount(state, max(int(cur_bet * 2.5), min_raise))
        return {"action": "raise", "amount": raise_to}

    if equity >= required:
        return {"action": "call"}

    # Tiny price + close-to-edge equity -> peel one card
    if equity >= required - 0.04 and owed <= pot * 0.20:
        return {"action": "call"}

    return {"action": "fold"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def decide(game_state):
    """Engine entry point. Must return in < 2 s. Never raises."""
    global MY_BOT_ID, WARMUP_DONE
    try:
        # Warmup pass: build the equity lookup table inside the 30 s budget
        if game_state.get("type") == "warmup":
            try:
                if not WARMUP_DONE:
                    _build_preflop_table(time_budget_s=25.0)
                    WARMUP_DONE = True
            except Exception:
                # On any warmup failure, leave the (possibly partial) table
                # in place and ensure SORTED_EQUITY exists for thresholding.
                if not PREFLOP_EQUITY:
                    for bucket, _cards in _all_buckets():
                        PREFLOP_EQUITY[bucket] = _estimate_equity_fallback(bucket)
                _build_sorted_equities()
                WARMUP_DONE = True
            # Response is discarded by the runner -- any valid action works.
            return {"action": "check"}

        # First real action: cache our bot id from the players list
        if MY_BOT_ID is None:
            seat = game_state.get("seat_to_act")
            for p in game_state.get("players", []) or []:
                if p.get("seat") == seat:
                    MY_BOT_ID = p.get("bot_id")
                    break

        # Make sure the equity machinery is at least populated with the
        # closed-form fallback if warmup never ran (validator path).
        if not PREFLOP_EQUITY:
            for bucket, _cards in _all_buckets():
                PREFLOP_EQUITY[bucket] = _estimate_equity_fallback(bucket)
            _build_sorted_equities()

        try:
            _update_opponent_model(game_state)
        except Exception:
            pass

        try:
            h = _update_hand_tracker(game_state)
        except Exception:
            h = HAND_TRACKER.get(
                game_state.get("hand_id"),
                {
                    "preflop_raises": 0,
                    "preflop_aggressor_seats": [],
                    "preflop_locked": False,
                    "sb_seat": None,
                    "bb_seat": None,
                    "n_active_at_start": 0,
                },
            )

        if game_state.get("street") == "preflop":
            return _preflop_decision(game_state, h)
        return _postflop_decision(game_state, h)

    except Exception:
        # Last-ditch safety net: never crash the runner.
        if game_state.get("can_check"):
            return {"action": "check"}
        return {"action": "fold"}


class Agent(FullhouseOpponent):
    include_blinds = False

    def on_table_start(self, info):
        global BIG_BLIND, SMALL_BLIND, MY_BOT_ID, WARMUP_DONE
        super().on_table_start(info)
        BIG_BLIND, SMALL_BLIND = info['big_blind'], info['small_blind']
        MY_BOT_ID = self.seat_ids[info['seat']]
        random.seed(60071 + info['seat'])
        HAND_TRACKER.clear()
        OPPONENT_STATS.clear()
        TOP_BUCKET_CACHE.clear()
        table = json.loads(Path(__file__).with_name('advit_preflop.json').read_text(encoding='utf-8'))
        if table.keys() != {key for key, _ in _all_buckets()} or any(not 0 < eq < 1 for eq in table.values()):
            raise ValueError('Invalid Advit preflop equity table')
        PREFLOP_EQUITY.clear()
        PREFLOP_EQUITY.update(table)
        _build_sorted_equities()
        WARMUP_DONE = True

    def fullhouse_action(self, state):
        return decide(state)
