"""
No-Limit Texas Hold'em bot — FullHouse Hackathon submission.

Single file, single-threaded, no data files, no models. Entry point:

    decide(state: dict) -> dict          # {"action": "fold"|"check"|"call"|"raise"|"all_in", ...}

Format: 6-max, 100bb stacks (10,000 chips), blinds 50/100, matches of 400-800 hands.
Stacks carry across hands and a bot at zero chips is removed. Scoring is cumulative
chip delta with no ICM and no payout ladder, so the objective is plain chip-EV.


WHY IT PLAYS THE WAY IT DOES
----------------------------
Match outcomes in this format are bimodal: a match almost always ends with us either
busting (-10,000) or scooping the table (roughly +50,000), with very little in between.
Our winning matches were already as large as the leaderboard leader's, so the entire gap
to first place was *how often* we won -- i.e. how often we busted. And we busted by
stacking off marginal made hands (one pair, weak two pair) into a field that is
value-heavy, passive and full of sticky callers, and that rarely bluffs.

Note what this does NOT imply. "Just play tighter" was built and measured five separate
times and lost every time: passive play doesn't avoid death, it gets ground down into it.
What works is narrow, targeted discipline plus relentless cheap aggression elsewhere.


THE FOUR PILLARS
----------------
1. COMMITMENT GATE (`_required_equity_with_margin`). Putting more than COMMIT_FRAC of the
   effective stack in on one decision requires equity comfortably above the break-even
   pot odds, plus a safety margin that GROWS with how much of the stack is at risk and
   shrinks only when the hand is genuinely nutted (sets+, strong two pair, big draws).
   One pair essentially never gets stacked off. This single rule kills most busts.

2. POT CONTROL. Marginal made hands keep the pot small -- check back, call small, never
   bloat, never barrel into a raise. Manage SPR so we are never *forced* to commit with a
   non-nut hand.

3. SMALL-BALL HARVEST. The field over-folds to aggression, so we steal relentlessly
   preflop with small opens, c-bet small and often against folding opponents, and
   value-bet thin against stations -- all while risking few chips. This is the +EV engine
   that adds no bust risk.

4. DISCIPLINE VERSUS VALUE. The field's bets and raises are value-heavy. Facing a raise of
   our bet or a check-raise we tighten hard and refuse to call down light. One pair versus
   a big bet or a check-raise is a fold, not a hero call.


HOW A DECISION IS MADE
----------------------
    parse(state)                  normalize the engine schema into one context object:
                                  cards, pot, price to call, SPR, position, stack vector,
                                  and an opponent profile built from the cross-hand log
    -> preflop  : short stacks use a jam/fold threshold; deeper play uses position-aware
                  open/3-bet/defend thresholds, widened or tightened by the table read
    -> postflop : build the villain's range from the line they actually took, estimate
                  equity against that range (eval7 Monte-Carlo heads-up, a capped custom
                  loop multiway, exact enumeration on the river), then compare against
                  pot odds and minimum-defence frequency, and apply the commitment gate
                  before any large commitment
    -> exploit  : opponent frequencies are tracked with Beta shrinkage so we only deviate
                  from the baseline once a read is statistically confident

Bet sizes are perturbed by a small mean-zero amount derived from a hash of the situation,
so our sizing cannot be reverse-engineered into a strength tell. It is deterministic per
spot, decorrelated from strength across spots, and cannot bias EV.


SAFETY (the rules that make this survivable)
--------------------------------------------
* Every decision is wrapped in try/except with a guaranteed-legal fallback. A crash folds
  one hand rather than poisoning the process.
* A hard wall-clock guard (TIME_BUDGET) caps Monte-Carlo work. The engine allows 2s per
  decision on half a CPU core; worst case here is ~35ms.
* Every raise is clamped into [min_raise_to, stack] before it is returned.
* No file I/O, no network, no threading, no forbidden imports at runtime.
"""


import os
import time
import math
import random

import eval7

# ---------------------------------------------------------------------------
# Constants / config
# ---------------------------------------------------------------------------

SMALL_BLIND = 50
BIG_BLIND   = 100

# Wall-clock budget per decision. Engine hard limit is 2.0s; leave wide margin
# (judge is 0.5 CPU; a stuck call keeps burning CPU in the background).
TIME_BUDGET = 1.20

# Monte-Carlo iteration caps. Heads-up uses eval7's fast C path; multiway is a
# Python loop so it is capped lower.
MC_HU        = 3000
MC_MULTI     = 900
MC_MULTI_MIN = 200

# ---- Risk-management knobs (the heart of this bot) ----
# We treat "committing" as putting in more than COMMIT_FRAC of our effective
# stack on a single decision. Above that, we require equity >= break-even
# pot-odds + a safety margin (SAFETY_*), unless the hand is nutted.
COMMIT_FRAC      = 0.30   # >30% of eff stack in one shot = a "big" commitment
STACKOFF_FRAC    = 0.55   # >55% in = effectively a stack-off; max discipline
# safety margin (added to break-even equity) interpolated by commitment size.
SAFETY_AT_COMMIT = 0.08   # at COMMIT_FRAC
SAFETY_AT_STACK  = 0.22   # gen-12 sweep: 0.16->0.22 = mix +1251/mix2 +1092 (Δ/SE 2.5, bust -2.8%);
                          # raises only the FULL-stack-off margin to avoid the thin two-pair stack-offs
                          # that were 44% of busts (forensics). NOT broad folding (gen-9 refuted that).

# ===========================================================================
# GEN-19  STACK-DEPTH-AWARE PLAY  (effective stack depth in bb is a structural
# axis the bot never tuned). A 400-hand match starts 100bb but EFFECTIVE depth
# (eff_stack/BB, min of my stack and the biggest live opp) drifts hugely as
# stacks consolidate — a chip leader can be 200-400bb vs a 30bb short stack.
# Correct play is depth-dependent:
#   * DEEP  (eff_bb > DEEP_LO): implied odds favour sets/suited-connectors/draws;
#     one-pair/overpair/weak-two-pair are MORE dominated when stacks are deep
#     (the money goes in only when they're beat) -> demand a touch MORE equity
#     before stacking a NON-NUT made hand off, set-mine / call suited a touch
#     wider preflop (better implied odds), and size genuine NUT value (sets+)
#     a touch bigger (deep stacks pay nut value).
#   * MID   (MID_LO <= eff_bb <= MID_HI, ABOVE the <=14bb jam zone): SPR is low,
#     so strong top-pair/overpair ARE stack-off hands -> be a touch MORE committal
#     with them (lower the gate margin), and TIGHTEN speculative preflop calls
#     (poor implied odds shallow — can't get paid when you hit).
#   * NORMAL (DEEP default band ~45-150bb): gen-17 behaviour, deltas ~0. This is
#     where MOST decisions happen, so the interpolation below fades to exactly 0
#     across the whole NORMAL band -> the strong default is never perturbed.
# All adjustments are SMALL, depth-CONDITIONED nuance (NOT the gen-9 broad-
# tightening trap, which was refuted): they only fire at the depth extremes and
# ramp in smoothly. The commitment-gate STRUCTURE, HU-endgame overlay, field-
# adaptive layer and every defensive guard are untouched.
# ---------------------------------------------------------------------------
DEEP_LO   = 150.0   # eff_bb at/below which the DEEP factor is 0 (NORMAL band top)
DEEP_HI   = 230.0   # eff_bb at/above which the DEEP factor saturates to 1
MID_HI    = 45.0    # eff_bb at/above which the MID factor is 0 (NORMAL band floor)
MID_LO    = 25.0    # eff_bb at/below which the MID factor saturates to 1 (just
                    # above the <=14bb jam zone, with a buffer so the jam path owns
                    # the very-short band)

# DEEP knobs (all applied scaled by deep_f in [0,1]):
DEEP_NONNUT_MARGIN_MULT = 0.30   # extra commit-gate margin for NON-NUT made hands
                                 # at full depth: required-equity margin *= (1 + this)
DEEP_VALUE_SIZE_BONUS   = 0.10   # extra value-bet size frac for NUT hands (sets+)
DEEP_SETMINE_PRICE_MULT = 0.40   # cheap set-mine/suited price cap relaxed by up to
                                 # this frac of the base cap at full depth
# MID knobs (all applied scaled by mid_f in [0,1]):
MID_TOPPAIR_MARGIN_MULT = 0.30   # commit-gate margin for STRONG top-pair/overpair
                                 # at full MID depth: margin *= (1 - this) (more
                                 # committal — these are stack-off hands at low SPR)
MID_SPEC_PRICE_MULT     = 0.35   # speculative preflop call price cap TIGHTENED by up
                                 # to this frac at full MID depth (poor implied odds)

# ===========================================================================
# GEN-44  STACK-DISTRIBUTION-AWARE PLAY  (the full stack VECTOR, not one scalar)
# ---------------------------------------------------------------------------
# WHAT THE CEILING-PROOF MISSES: gen-33 collapses the whole table into ONE scalar
# eff_stack = min(my_stack, max(opp_stack)). That erases WHO-COVERS-WHOM. Two
# tables with identical eff_stack ~100bb play strategically OPPOSITE:
#   A (even): me 100bb, opp1 100bb, opp2 100bb -> symmetric.
#   B (skew): me 100bb, opp1 250bb (LEADER who covers me), opp2 12bb (a SHORTIE
#             I cover).
# The single-decision chip-EV ceiling-proof resamples opponent holes from a fixed
# prior and averages over the field's stack distribution; it cannot see the
# ASYMMETRY of "I cover a shortie" (KO upside, capped downside — I can lose at
# most his short stack) vs "a leader covers me" (my whole-tournament downside is
# at risk vs the one player who can bust me). gen-44 parses the VECTOR and signs
# two adjustments by it. CRITICAL: both fire ONLY on a clearly SKEWED vector;
# on an even-stack table both flags are False and behaviour is BYTE-IDENTICAL to
# gen-33 (this is NOT a global tighten/loosen — refuted 5x — it is a per-decision
# adjustment SIGNED by who-covers-whom).
#
# (a) ISOLATE a COVERED SHORT stack (LOW variance): when we cover a clearly-short
#     live opponent (he is <= SHORTIE_BB and we have >= COVER_RATIO of his stack),
#     pressure is CHEAP — the most we can lose to HIM is his short stack, and a
#     table-collapsing KO has structural value (fewer opponents -> closer to the HU
#     endgame the bot plays well). So widen the unopened OPEN threshold a touch
#     (apply pressure to put the shortie at risk cheaply). Capped, disciplined; this
#     is DISTINCT from the refuted iso_limpers (which iso-raised limpers regardless
#     of stack, adding 6-max commitment variance) — here it is gated to a COVERED
#     shortie = bounded downside.
# (b) CAUTION into the COVERER (the leader): when a live opponent COVERS US with a
#     clearly-bigger stack (his stack >= COVER_RATIO of ours AND he can bust us),
#     a marginal stack-off risks our WHOLE tournament vs the one player who can end
#     it. So nudge the big-commitment required-equity margin UP a hair vs that
#     specific coverage (avoid the marginal stack-off into the leader). Finer than
#     gen-19's table-level depth term (which is symmetric in who-covers-whom).
# ---------------------------------------------------------------------------
# --- ISO covered-shortie gate (inherently extreme: opp is absolutely short) ---
SD_SHORTIE_BB    = 25.0   # an opponent <= this many bb is a clear "shortie" (iso target).
                          # Absolute short -> already an extreme; a 25bb opp at a 100bb+
                          # table is a genuine skew, never the even-stack norm.
SD_ISO_RATIO     = 1.8    # we "cover" the shortie only when my_stack >= this * his — a
                          # clear coverage (bounded downside = at most his short stack).
SD_ISO_OPEN_ADJ  = 0.018  # widen the unopened-open threshold by this much when we
                          # cover a shortie (cheaper to apply pressure). Small/capped.
# --- CAUTION-vs-leader gate (tightened to a TRUE extreme: a clear, deep coverer) ---
SD_LEADER_RATIO  = 2.0    # a leader "covers me" only when his stack >= this * mine — a
                          # CLEAR 2x+ skew, NOT the mild ~1.3-1.6x consolidation that is
                          # common mid-match (which stays byte-identical to gen-33).
SD_LEADER_BB     = 200.0  # ...AND he is genuinely deep (>= 200bb). A shallow "coverer"
                          # is already owned by the gen-19 MID / jam paths -> don't double-
                          # adjust there.
SD_LEADER_MYMAX_BB = 150.0  # ...AND we are NOT already deep (< 150bb) — above that the
                            # gen-19 DEEP non-nut margin term is already engaging, so we
                            # avoid stacking a second adjustment on the same spot.
SD_LEADER_MARGIN_MULT = 0.12  # multiply the big-commitment required-equity margin by
                              # (1 + this) when a leader covers us (extra caution).


def _depth_factors(eff_bb):
    """Map effective stack depth (bb) to two smooth ramps in [0,1]:
        deep_f -> 0 across the NORMAL band, ramping to 1 as eff_bb grows past DEEP_LO.
        mid_f  -> 0 across the NORMAL band, ramping to 1 as eff_bb drops below MID_HI.
    Both are 0 throughout the whole NORMAL band (MID_HI..DEEP_LO) so gen-17 behaviour
    is bit-unchanged there. Mutually exclusive by construction (DEEP_LO >> MID_HI)."""
    if eff_bb >= DEEP_HI:
        deep_f = 1.0
    elif eff_bb > DEEP_LO:
        deep_f = (eff_bb - DEEP_LO) / (DEEP_HI - DEEP_LO)
    else:
        deep_f = 0.0
    if eff_bb <= MID_LO:
        mid_f = 1.0
    elif eff_bb < MID_HI:
        mid_f = (MID_HI - eff_bb) / (MID_HI - MID_LO)
    else:
        mid_f = 0.0
    return deep_f, mid_f

# ===========================================================================
# SWEEPABLE POSTFLOP / PREFLOP TUNING KNOBS
# ---------------------------------------------------------------------------
# The highest-leverage inline postflop/preflop tuning numbers, lifted out to
# module-top named constants so they can be grid-swept offline without touching
# the decision code. Every default below is the value the shipped bot uses, so
# behaviour is byte-identical at the defaults. Change one only inside a sweep
# variant, never here.
# ===========================================================================

# --- value / raise equity thresholds (postflop _betting / _facing_bet) ---
VALUE_TH            = 0.60   # base value-bet equity threshold (owed==0)
VALUE_TH_STICKY     = 0.52   # value-bet th vs CONFIRMED sticky/station (exploit_conf)
VALUE_TH_MANIAC     = 0.64   # value-bet th vs maniac (trap, bet thinner-rarely)
RAISE_TH            = 0.70   # base value-RAISE equity threshold (facing a bet)
RAISE_TH_STATION    = 0.62   # value-raise th vs CONFIRMED station (exploit_conf)

# --- c-bet / barrel BLUFF sizes & frequencies (foldy, owed==0) ---
FLOP_CBET_SIZE      = 0.42   # small-ball foldy flop/turn barrel size (frac of pot)
FOLDY_BLUFF_FREQ_HU = 0.62   # foldy barrel freq heads-up (k==1)
FOLDY_BLUFF_FREQ_MW = 0.22   # foldy barrel freq multiway (k>=2)

# --- thin river / one-pair value sizing ---
THIN_RIVER_SIZE     = 0.40   # thin river value-bet size vs foldy (frac of pot)
ONEPAIR_VALUE_SIZE  = 0.33   # one-pair value/c-bet size (frac of pot) when betting

# --- bluff-catch / small-bet-defense margins (_facing_bet) ---
POLARIZED_BLUFFCATCH_MARGIN = 0.14  # extra eq margin demanded vs a polarized line
SMALLBET_DEFENSE_REQ        = 0.36  # max pot-odds price for anti-over-fold defense

# --- preflop open / 3-bet threshold BASES (disciplined champion block) ---
PREFLOP_OPEN_TH_BASE   = 0.49  # base unopened-open strength threshold (champion)
PREFLOP_3BET_TH_BASE   = 0.645  # base facing-single-raise 3-bet threshold (champion)

RANKS = "23456789TJQKA"
RANK_VAL = {r: i + 2 for i, r in enumerate(RANKS)}   # '2'->2 ... 'A'->14

RNG = random.Random(0x515C0DE)

# Monotonic, high-resolution clock.
_now = time.perf_counter

DATA_DIR = os.environ.get("BOT_DATA_DIR",
                          os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))

# Precomputed heads-up equity-vs-random for all 169 starting hands (offline MC).
# Used as a fast, deterministic preflop strength prior.
PREFLOP_EQ = {
    'AA': 0.8522, 'KK': 0.8246, 'QQ': 0.7983, 'JJ': 0.7766, 'TT': 0.7518, '99': 0.7231,
    '88': 0.6924, 'AKs': 0.6697, '77': 0.6636, 'AQs': 0.6611, 'AJs': 0.6539, 'AKo': 0.6535,
    'ATs': 0.6463, 'AQo': 0.642, 'AJo': 0.6367, 'KQs': 0.6336, '66': 0.6327, 'A9s': 0.6298,
    'KJs': 0.626, 'ATo': 0.6246, 'A8s': 0.6207, 'KTs': 0.6187, 'KQo': 0.6181, 'A7s': 0.6084,
    'KJo': 0.6059, '55': 0.605, 'A9o': 0.6048, 'A5s': 0.6007, 'A6s': 0.6002, 'K9s': 0.5998,
    'QJs': 0.5988, 'KTo': 0.5975, 'A8o': 0.5974, 'QTs': 0.593, 'A7o': 0.5903, 'A4s': 0.5897,
    'A3s': 0.5863, 'K8s': 0.5849, 'QJo': 0.5845, 'K9o': 0.5796, 'Q9s': 0.5788, 'A6o': 0.5782,
    'A5o': 0.5777, 'K7s': 0.5742, 'QTo': 0.5732, 'JTs': 0.5726, '44': 0.5724, 'A2s': 0.5723,
    'A4o': 0.5673, 'K6s': 0.5663, 'Q8s': 0.5619, 'A3o': 0.5598, 'K5s': 0.5598, 'J9s': 0.5583,
    'K8o': 0.5579, 'Q9o': 0.5554, 'K7o': 0.5522, 'JTo': 0.5506, 'K4s': 0.5501, 'A2o': 0.5492,
    'K3s': 0.5425, 'K6o': 0.5422, 'J8s': 0.5407, 'Q7s': 0.5406, 'T9s': 0.5403, 'J9o': 0.5363,
    'K5o': 0.5361, 'Q6s': 0.5352, '33': 0.5341, 'Q8o': 0.5341, 'K2s': 0.5312, 'Q5s': 0.5284,
    'T8s': 0.5272, 'K4o': 0.5248, 'J7s': 0.5234, 'Q7o': 0.5192, 'Q4s': 0.5177, 'K3o': 0.5149,
    'Q3s': 0.5139, 'T9o': 0.5137, 'J8o': 0.5135, 'Q6o': 0.5109, 'K2o': 0.5073, '98s': 0.5051,
    'Q2s': 0.5049, 'J5s': 0.5028, 'J6s': 0.5027, 'T7s': 0.5008, '22': 0.5006, 'T8o': 0.4989,
    'Q5o': 0.4978, 'J7o': 0.4974, 'Q4o': 0.4941, 'J4s': 0.4912, '97s': 0.4893, 'T6s': 0.4848,
    'Q3o': 0.4833, '87s': 0.4825, '98o': 0.481, 'J3s': 0.4806, 'T7o': 0.4805, 'J6o': 0.4771,
    'J5o': 0.4744, '96s': 0.4739, 'T5s': 0.4731, 'Q2o': 0.4722, 'J2s': 0.4714, 'T4s': 0.4667,
    '86s': 0.4626, 'J4o': 0.4623, '97o': 0.4618, 'T6o': 0.4612, 'T3s': 0.458, '95s': 0.4577,
    'J3o': 0.4531, '76s': 0.453, 'T2s': 0.4497, '87o': 0.4478, '96o': 0.4474, '85s': 0.4442,
    'J2o': 0.4429, 'T5o': 0.4422, '94s': 0.4401, '75s': 0.4368, 'T4o': 0.4364, '86o': 0.4347,
    '93s': 0.4329, '95o': 0.4297, '84s': 0.4285, 'T3o': 0.4275, '65s': 0.4262, '76o': 0.4215,
    '92s': 0.4211, '74s': 0.4206, '54s': 0.4149, '85o': 0.4148, '64s': 0.4141, 'T2o': 0.4131,
    '83s': 0.4097, '94o': 0.4062, '75o': 0.4028, '65o': 0.4017, '82s': 0.4009, '93o': 0.4009,
    '53s': 0.4008, '73s': 0.3986, '63s': 0.3977, '84o': 0.3973, '92o': 0.3915, '74o': 0.3888,
    '43s': 0.3867, '54o': 0.3816, '72s': 0.3805, '62s': 0.3799, '64o': 0.3792, '52s': 0.377,
    '83o': 0.3725, '42s': 0.3705, '73o': 0.3695, '82o': 0.3677, '53o': 0.3592, '63o': 0.3592,
    '32s': 0.3589, '43o': 0.3498, '72o': 0.3455, '52o': 0.3431, '62o': 0.3421, '42o': 0.3284,
    '32o': 0.3211,
}

# Villain range presets (PokerStove syntax -> eval7.HandRange), tightest to widest.
_RANGE_TIGHT = "77+,AJs+,KQs,AQo+".replace(" ", "")
_RANGE_MED   = "22+,A2s+,KTs+,QTs+,JTs,T9s,98s,ATo+,KQo"
_RANGE_WIDE  = "22+,A2s+,K5s+,Q7s+,J7s+,T7s+,97s+,86s+,75s+,65s,54s,A7o+,KTo+,QJo,JTo"
_RANGE_VWIDE = ("22+,A2s+,K2s+,Q2s+,J2s+,T5s+,95s+,84s+,74s+,63s+,53s+,43s,"
                "A2o+,K5o+,Q7o+,J7o+,T7o+,97o+,87o,76o,65o")
_RANGE_ANY2  = ("22+,A2s+,K2s+,Q2s+,J2s+,T2s+,92s+,82s+,72s+,62s+,52s+,42s+,32s,"
                "A2o+,K2o+,Q2o+,J2o+,T2o+,92o+,82o+,72o+,62o+,52o+,42o+,32o")
# Value-heavy continue range: what a DISCIPLINED real-field opp raises/check-raises
# with. This is the dominant read in this field, so it is our default vs aggression.
_RANGE_VALUE = "55+,A9s+,KTs+,QTs+,JTs,T9s,AJo+,KQo,A5s,A4s"

_RANGE_CACHE = {}


def _hr(s):
    r = _RANGE_CACHE.get(s)
    if r is None:
        r = eval7.HandRange(s)
        _RANGE_CACHE[s] = r
    return r


for _s in (_RANGE_TIGHT, _RANGE_MED, _RANGE_WIDE, _RANGE_VWIDE, _RANGE_ANY2, _RANGE_VALUE):
    try:
        _hr(_s)
    except Exception:
        pass

_FULL_DECK = [eval7.Card(r + s) for r in RANKS for s in "shdc"]


# ===========================================================================
# GEN-22  LINE-CONDITIONED PERCEIVED-RANGE ENGINE  (the decision-QUALITY lever)
# ---------------------------------------------------------------------------
# THE GAP: our postflop equity was computed against a FIXED
# archetype range PRESET (_RANGE_VALUE / _RANGE_WIDE / ...) that is IDENTICAL on
# the flop, turn and river and IGNORES the villain's actual betting LINE. A
# disciplined high-skill opponent reads boards & ranges: a villain who
# opened, c-bet the flop, then BARRELED the turn AND river has a far NARROWER,
# stronger range than _RANGE_WIDE — but our equity treats them the same, so we
# pay off value lines too light (the coolers = 68% of our busts) and fold to
# capped/weak lines too much (forfeited bluff-catches & thin value).
#
# THE FIX: build the villain's range as a PREFLOP ENTRY RANGE (from their preflop
# line + archetype), then NARROW it street-by-street by their POSTFLOP actions:
#   * a BET / RAISE keeps the combos that connect with the board (made hands +
#     real draws) PLUS an archetype-calibrated slice of bluffs (foldy/maniac bluff
#     more, stations almost never bluff) — and the more streets they fire, the
#     narrower & more value-heavy the kept set becomes.
#   * a CHECK / CALL keeps the CAPPED, medium-down combos (they would have raised
#     the nuts, bet their strong made hands) — so our thin value & bluffs see a
#     realistic weak continuing range.
# The result is an equity-vs-PERCEIVED-range that actually reflects what the line
# represents. This is a pure ACCURACY improvement to the equity that every value /
# bluff / fold decision already consumes — it does NOT change the action logic, so
# it composes with the field-adaptive, HU-endgame, commitment-gate and exploit
# layers untouched. Robust: any failure -> the original fixed preset (no behaviour
# change), and the whole thing is wrapped + time-guarded by the existing equity path.
#
# Cost: a few hundred eval7 evaluations to classify combos on the board (O(combos)),
# then the SAME MC as before on the (smaller) filtered range. Capped by a hard combo
# budget so it is always < a few ms; falls back to the preset on the river-deep path.
# ===========================================================================

# Preflop ENTRY ranges by villain line, as PokerStove strings (parsed once). These
# are what a typical disciplined field opponent ENTERS the pot with given the action:
PR_OPEN_LATE  = ("22+,A2s+,K7s+,Q8s+,J8s+,T8s+,97s+,86s+,75s+,64s+,53s+,"
                 "A8o+,KTo+,QTo+,JTo")          # CO/BTN open (wide steal)
PR_OPEN_EARLY = ("55+,A9s+,KTs+,QJs,JTs,T9s,AJo+,KQo")  # EP/MP open (tight)
PR_3BET       = "QQ+,AKs,AKo,AQs,A5s,A4s,KQs"            # a 3-bettor's value+blocker range
PR_LIMP_CALL  = ("22+,A2s+,K8s+,Q9s+,J9s+,T8s+,97s+,86s+,75s+,65s,54s,"
                 "ATo+,KJo+,QJo")               # limp/flat-call range (no raise)
PR_BBDEFEND   = ("22+,A2s+,K5s+,Q7s+,J7s+,T7s+,96s+,86s+,75s+,64s+,53s+,"
                 "A2o+,K8o+,Q9o+,J9o+,T9o")     # BB defends wide vs a steal
PR_VALUE_PFR  = "TT+,AQs+,AKo,AJs,KQs"          # what a tight EP raiser shows up with

# hard cap on combos we classify/keep (keeps the per-decision cost bounded).
PR_MAX_COMBOS = 220


def _entry_range_string(c):
    """Pick the villain's PREFLOP ENTRY-range string from their preflop line.
    Coarse but faithful: separates raisers (tight/value) from limp-callers and BB
    defenders (wide), and 3-bettors (very tight). Falls through to a wide default."""
    pr = c.preflop_raises
    # the modelled villain is the last aggressor when we face a bet; otherwise the
    # lone/most-sampled opponent. We approximate their preflop role from the count
    # of preflop raises seen this hand and our own position context.
    if pr >= 2:
        return PR_3BET                      # someone 3-bet+ preflop -> very tight
    if pr == 1:
        # a single preflop raiser. If we are IN POSITION on them (they opened from
        # earlier), they tend tighter; heads-up / late they open wider.
        if c.k == 1 or c.short_handed:
            return PR_OPEN_LATE
        return PR_OPEN_EARLY
    # unraised pot reaching postflop: limped / blind-vs-blind / checked-down preflop.
    return PR_LIMP_CALL


def _combo_strength_on_board(combo, board_strs, board_cards):
    """Cheaply classify ONE villain hole-combo on the current board into a coarse
    strength tier used by the line filter:
        2 = strong made hand (two pair+ / set / straight / flush / boat) OR a strong
            combo draw (would keep barreling) -> stays in a multi-street BET line.
        1 = medium: one pair (any) or a bare draw -> a one-and-done / capped holding.
        0 = air (no pair, no draw) -> only a bluff keeps firing with this.
    `combo` is a (Card, Card) tuple; board_cards are eval7.Card objects (precomputed).
    """
    try:
        cards = [combo[0], combo[1]] + board_cards
        val = eval7.evaluate(cards)
        htype = eval7.handtype(val)
    except Exception:
        return 1
    if htype in ("Two Pair", "Trips", "Straight", "Flush", "Full House",
                 "Quads", "Straight Flush"):
        return 2
    # made one pair -> medium (could be top pair = strongish, but treat as capped)
    if htype == "Pair":
        return 1
    # high card: check for a real draw (flush draw or open-ended) -> medium, else air
    try:
        suits = {}
        rp = set()
        for cc in (combo[0], combo[1]):
            s = str(cc)
            suits[s[1]] = suits.get(s[1], 0) + 1
            rp.add(RANK_VAL[s[0]])
        for b in board_strs:
            suits[b[1]] = suits.get(b[1], 0) + 1
            rp.add(RANK_VAL[b[0]])
        if any(v >= 4 for v in suits.values()):
            return 1                       # flush draw
        rps = set(rp)
        if 14 in rps:
            rps.add(1)
        for lo in range(1, 11):
            if sum(1 for v in rps if lo <= v <= lo + 3) >= 4:
                return 1                   # 4-to-a-straight (OESD-ish)
    except Exception:
        pass
    return 0


# bluff-continuation weight by villain archetype: how often AIR keeps firing a bet
# line. Stations ~never bluff; maniacs bluff a lot; foldy/regs in between. This is
# the key calibration that turns "value-heavy line" into the right perceived range.
def _bluff_weight(maniac, foldy, station, pot_odds_caller, exploit_conf):
    if maniac:
        return 0.85
    if exploit_conf and (station or pot_odds_caller):
        return 0.04                        # confirmed station basically never bluffs
    if foldy:
        return 0.18                        # foldy regs barrel air sometimes
    return 0.30                            # default disciplined reg: some bluffs


def _perceived_range(c, board_cards, line_is_aggressive, maniac, foldy, station,
                     pot_odds_caller, exploit_conf):
    """Build a LINE-CONDITIONED perceived range as an eval7.HandRange whose .hands
    is a board-filtered, action-filtered subset of the villain's entry range.

    line_is_aggressive: True when the villain has BET/RAISED on this street (we are
      facing a bet, or they led into us) -> keep value + an archetype slice of bluffs,
      narrowed harder the more streets they have fired. False when they CHECKED/CALLED
      (capped) -> keep the medium-down combos (they'd have bet/raised the nuts).

    Returns a HandRange, or None to signal 'use the fixed preset' (robust fallback).
    """
    try:
        base = _hr(_entry_range_string(c))
    except Exception:
        return None
    # dead cards: our hole + the board (combos using them are impossible).
    dead = set(c.hero_str) | set(c.board)
    raw = base.hands
    if not raw:
        return None
    # board street depth -> how many streets of betting could have happened.
    nboard = len(c.board)
    # count how many betting rounds the villain has fired by proxy (action_log on
    # this hand: number of distinct postflop streets with a villain bet/raise). We
    # approximate barrel-depth by the street index: deeper street + aggressive line
    # => narrower & more value-heavy.
    street_idx = {3: 1, 4: 2, 5: 3}.get(nboard, 1)

    bw = _bluff_weight(maniac, foldy, station, pot_odds_caller, exploit_conf)
    # the more streets fired, the more we discount the bluff slice (a 3-street
    # barrel is far more value-heavy than a single flop stab) AND the more we discount
    # the MEDIUM (one-pair) slice — a disciplined opponent barreling turn+river rarely
    # does it with a bare one pair, so a deep barrel range is dominated by two-pair+.
    # `mid_keep` decays by barrel depth: flop ~0.70 (they bet many one-pair c-bets) ->
    # turn ~0.45 -> river ~0.22. This is the crux that makes us FOLD the coolers (our
    # marginal made hand has LOWER equity vs a value-heavy multi-barrel range) while
    # leaving the single-stab flop case almost unchanged.
    if line_is_aggressive:
        bw *= (1.0, 1.0, 0.6, 0.35)[street_idx] if street_idx < 4 else 0.35
        mid_keep = (0.70, 0.70, 0.45, 0.22)[street_idx] if street_idx < 4 else 0.22
    else:
        mid_keep = 1.0

    kept = []
    n_classified = 0
    rng_random = RNG.random
    for h in raw:
        combo, w = h[0], (h[1] if len(h) > 1 else 1.0)
        a, b = str(combo[0]), str(combo[1])
        if a in dead or b in dead:
            continue
        n_classified += 1
        if n_classified > PR_MAX_COMBOS:
            break
        tier = _combo_strength_on_board(combo, c.board, board_cards)
        if line_is_aggressive:
            # value line: always keep strong made hands; keep medium (one pair / draw)
            # at a barrel-depth-decayed weight; keep air only as a (decayed) bluff.
            if tier >= 2:
                kept.append((combo, w))
            elif tier == 1:
                kept.append((combo, w * mid_keep))
            else:
                if bw > 0 and rng_random() < bw:
                    kept.append((combo, w * 0.5))
        else:
            # capped (check/call) line: they'd have raised the nuts and often bet the
            # strong made hands -> DOWN-weight the very strong tier, keep medium/air.
            if tier >= 2:
                kept.append((combo, w * 0.35))   # some slowplays / weak two pair remain
            elif tier == 1:
                kept.append((combo, w))
            else:
                kept.append((combo, w * 0.8))     # floats / give-ups remain capped
    if len(kept) < 6:
        return None                          # too thin to trust -> fixed preset
    out = eval7.HandRange("AA")              # placeholder object we overwrite
    out.hands = kept
    return out


# ===========================================================================
# GEN-26  PERCEIVED-RANGE VALUE SIZING  (elasticity-aware extraction)
# ---------------------------------------------------------------------------
# THE GAP: when we hold a value hand and the villain has CHECKED/CALLED to us
# (a CAPPED line, owed==0), the bot picks its value-bet SIZE from a flat
# per-archetype constant (foldy 0.40 / default 0.58 / sticky 0.45-0.70). That
# IGNORES the texture of the villain's *perceived continuing range* on THIS
# board. Two capped ranges call very differently:
#   * CAPPED-but-CALLING (lots of one-pair / medium combos that we DOMINATE and
#     that snap-call any reasonable size) -> INELASTIC. We extract more by
#     betting BIGGER: their call frequency barely changes with size, so EV ~
#     size * call_prob is rising in size.
#   * POLARIZED / STRONG continue (the part of their range that CONTINUES is
#     mostly stuff that BEATS or chops us — sets, two pair, better made hands) ->
#     bloating the pot bets INTO a range that has us crushed. Bet SMALLER (or the
#     existing check-back logic already handles the thinnest spots) so we don't
#     pay off the part of their range we're behind.
# We quantify this from the SAME line-conditioned perceived range engine: build
# the villain's CAPPED (check/call) range on the board, then split its combos by
# their strength tier RELATIVE TO OUR MADE HAND:
#   - dominated  = combos we beat (worse made hands / draws) that still call ->
#     the inelastic value we want to charge.
#   - ahead-of-us= combos at/above our strength that continue -> the polarized
#     part that punishes a big bet.
# elasticity = dominated_w / (dominated_w + AHEAD_PENALTY*ahead_w). High (~1) =>
# inelastic juicy spot => scale value size UP; low => polarized => scale DOWN.
# This returns a MULTIPLIER on the chosen value size; it NEVER changes the
# value/check DECISION (that logic is untouched) — only how much we bet when we
# already decided to value bet. Robust: any failure / thin range -> multiplier
# 1.0 (byte-identical to the champion's flat sizing). Heads-up only and gated to
# genuine value hands (two pair+) so it composes with the sticky/station value
# logic and never bloats a marginal one pair (those keep their capped small size).
# ===========================================================================

# how heavily a "beats-us" combo in the continue range discounts elasticity. A
# part of their continuing range that has us beat is far more costly than the
# linear share suggests (we pay it off in full), so weight it > 1.
VALSIZE_AHEAD_PENALTY = 2.2
# size multiplier bounds: inelastic (all-dominated) -> up to +; polarized -> down.
VALSIZE_MULT_MAX = 1.30   # juicy capped-but-calling spot: bet up to 30% bigger
VALSIZE_MULT_MIN = 0.62   # polarized continue: bet down to ~62% of the flat size
# our hand must clear this equity for the UP-scaling to engage (don't fatten a
# thin two pair that a calling range out-flops half the time).
VALSIZE_MIN_EQ = 0.66


def _value_size_mult(c, board_cards, our_val, maniac, foldy, station,
                     pot_odds_caller, exploit_conf):
    """Return a value-bet SIZE multiplier in [VALSIZE_MULT_MIN, VALSIZE_MULT_MAX]
    based on the PERCEIVED CALLING range's elasticity vs our made hand.

    our_val = eval7.evaluate(hero + board) — our absolute hand value on this board
    (higher is better). We compare each capped-range combo's value to ours to split
    the continue range into dominated (we beat) vs ahead-of-us (we don't), then
    derive elasticity. Returns 1.0 on any failure / too-thin a range (no change)."""
    try:
        pr = _perceived_range(c, board_cards, False, maniac, foldy, station,
                              pot_odds_caller, exploit_conf)
    except Exception:
        return 1.0
    if pr is None:
        return 1.0
    hands = pr.hands
    if not hands or len(hands) < 6:
        return 1.0
    ev = eval7.evaluate
    bc = board_cards
    dom_w = 0.0          # weight of combos we BEAT (inelastic value)
    ahead_w = 0.0        # weight of combos that BEAT or TIE us (polarized)
    n_eval = 0
    for h in hands:
        combo, w = h[0], (h[1] if len(h) > 1 else 1.0)
        n_eval += 1
        if n_eval > PR_MAX_COMBOS:
            break
        try:
            vv = ev([combo[0], combo[1]] + bc)
        except Exception:
            continue
        # eval7: higher value == stronger hand. We DOMINATE combos with a worse value.
        if vv < our_val:
            dom_w += w
        else:
            ahead_w += w
    denom = dom_w + VALSIZE_AHEAD_PENALTY * ahead_w
    if denom <= 1e-9:
        return 1.0
    elasticity = dom_w / denom            # 1 = all dominated (inelastic), 0 = crushed
    # map elasticity in [0,1] linearly to [MIN, MAX], centred so ~neutral ranges
    # (elasticity ~ the break-even where MIN/MAX average) leave the size ~unchanged.
    mult = VALSIZE_MULT_MIN + (VALSIZE_MULT_MAX - VALSIZE_MULT_MIN) * elasticity
    return mult


# ---------------------------------------------------------------------------
# Card / hand helpers
# ---------------------------------------------------------------------------

def _to_cards(strs):
    out = []
    for c in strs:
        out.append(eval7.Card(c))
    return out


def _hand_key(cards):
    c1, c2 = cards[0], cards[1]
    r1, r2, s1, s2 = c1[0], c2[0], c1[1], c2[1]
    if r1 == r2:
        return r1 + r2
    if RANK_VAL[r1] >= RANK_VAL[r2]:
        hi, lo = r1, r2
    else:
        hi, lo = r2, r1
    return hi + lo + ("s" if s1 == s2 else "o")


def _preflop_strength(cards):
    return PREFLOP_EQ.get(_hand_key(cards), 0.45)


def _draws(hero_cards, board_strs):
    """(flush_draw, straight_draw, strong_straight_draw) booleans. Cheap, no MC."""
    if len(board_strs) < 3:
        return (False, False, False)
    all_cards = [c for c in hero_cards] + list(board_strs)
    suits = {}
    rank_present = set()
    for c in all_cards:
        suits[c[1]] = suits.get(c[1], 0) + 1
        rank_present.add(RANK_VAL[c[0]])
    flush_draw = any(v == 4 for v in suits.values())
    rp = set(rank_present)
    if 14 in rp:
        rp.add(1)
    completing = 0
    for add in range(1, 15):
        if add in rp:
            continue
        t = rp | {add}
        run = best = 0
        for v in range(1, 15):
            if v in t:
                run += 1
                best = max(best, run)
            else:
                run = 0
        if best >= 5:
            completing += 1
    straight_draw = completing >= 1
    strong_straight_draw = completing >= 2
    return (flush_draw, straight_draw, strong_straight_draw)


def _board_danger(board_strs):
    """GEN-7 cheap board-texture danger flags (no MC). A 'dangerous' runout is one
    where the value-heavy field's bets/raises are likely to BEAT a marginal made
    hand (two pair / overpair) — i.e. a straight, flush, or full house is already
    possible. Returns (paired_board, flush_possible, straight_possible, dangerous).

      * paired_board    : a pair (or trips) on the board -> a full house / better
                          trips is possible; our two-pair is dominated by trips+.
      * flush_possible  : 3+ of one suit on board -> a made flush is possible.
      * straight_possible: 3+ board ranks span a 5-card window with <=2 gaps -> a
                          made straight is live.
    `dangerous` = any of the three (a non-nut made hand is at real cooler risk)."""
    if len(board_strs) < 3:
        return (False, False, False, False)
    suit_ct = {}
    rank_ct = {}
    for c in board_strs:
        suit_ct[c[1]] = suit_ct.get(c[1], 0) + 1
        rv = RANK_VAL[c[0]]
        rank_ct[rv] = rank_ct.get(rv, 0) + 1
    paired_board = any(v >= 2 for v in rank_ct.values())
    flush_possible = any(v >= 3 for v in suit_ct.values())
    # straight possibility: any 5-rank window containing >=3 distinct board ranks.
    rset = set(rank_ct.keys())
    if 14 in rset:
        rset = rset | {1}
    straight_possible = False
    for lo in range(1, 11):
        window = sum(1 for r in rset if lo <= r <= lo + 4)
        if window >= 3:
            straight_possible = True
            break
    dangerous = paired_board or flush_possible or straight_possible
    return (paired_board, flush_possible, straight_possible, dangerous)


def _is_top_two_pair(hero_cards, board_strs):
    """GEN-7: True only for a STRONG two pair = both hero hole cards pair the board
    AND one of them matches the top board rank (top two / top+second). A bottom or
    middle two pair (e.g. our 2nd+3rd board cards, or a board pair + one hole pair)
    is NOT strong — it is frequently dominated by a bigger two pair / trips in this
    value field, so we treat it as a marginal (non-nut) made hand. Cheap, no MC."""
    if len(board_strs) < 3:
        return False
    try:
        hole = [RANK_VAL[str(c)[0]] for c in hero_cards]
    except Exception:
        return False
    if hole[0] == hole[1]:
        # a pocket pair making two pair = overpair/underpair + a board pair: only
        # strong when our pocket pair is at/above the top board rank (overpair two).
        board_ranks = [RANK_VAL[c[0]] for c in board_strs]
        return hole[0] >= max(board_ranks)
    board_ranks = sorted(set(RANK_VAL[c[0]] for c in board_strs), reverse=True)
    top_board = board_ranks[0] if board_ranks else 0
    # both hole cards must pair the board for a genuine (non-board-pair) two pair,
    # and one of them must be the top board card.
    paired = [h for h in hole if h in board_ranks]
    return len(paired) == 2 and top_board in hole


def _board_wet(board_strs):
    """GEN-7 (value_vs_weak): cheap board-only texture flag. True when the BOARD
    itself offers a real flush- or straight-draw threat (>=2 of a suit, or two
    board ranks within a 4-gap window admitting live straight draws). Used to
    PROTECTION-bet vulnerable top pair vs weak opponents that peel any draw — don't
    gift them free cards. No MC; board only (independent of our hole cards). This is
    DISTINCT from `_board_danger` (which flags an already-MADE straight/flush/paired
    threat to discipline our stack-off); `_board_wet` flags a DRAW threat to charge."""
    if len(board_strs) < 3:
        return False
    suit_ct = {}
    ranks = []
    for c in board_strs:
        suit_ct[c[1]] = suit_ct.get(c[1], 0) + 1
        ranks.append(RANK_VAL[c[0]])
    if any(v >= 2 for v in suit_ct.values()):
        return True
    rs = sorted(set(ranks))
    if 14 in rs:
        rs = sorted(set(rs + [1]))
    # any two board ranks within a 4-gap window admit live straight draws.
    for i in range(len(rs)):
        for j in range(i + 1, len(rs)):
            if rs[j] - rs[i] <= 4:
                return True
    return False


# Made-hand classification (cheap; classify our own holding on the current board).
# Returns an integer category and a boolean "nutted" flag used by the commitment
# gate. Categories (higher = stronger):
#   0 = air/high-card, 1 = weak/middle pair, 2 = top pair / overpair,
#   3 = two pair, 4 = trips/set, 5 = straight/flush, 6 = full house+, 7 = quads/sf
HC_AIR, HC_WEAKPAIR, HC_TOPPAIR, HC_TWOPAIR, HC_SET, HC_STRAIGHT, HC_BOAT, HC_MONSTER = range(8)


def _made_category(hero_cards, board_strs):
    """Classify our best made hand. Board may be 3/4/5 cards."""
    if len(board_strs) < 3:
        return HC_AIR
    try:
        cards = list(hero_cards) + _to_cards(board_strs)
        val = eval7.evaluate(cards)
        htype = eval7.handtype(val)  # string like 'Pair', 'Two Pair', ...
    except Exception:
        return HC_AIR
    # eval7 handtype strings: 'High Card','Pair','Two Pair','Trips','Straight',
    # 'Flush','Full House','Quads','Straight Flush'
    if htype in ("Straight Flush", "Quads"):
        return HC_MONSTER
    if htype == "Full House":
        return HC_BOAT
    if htype in ("Flush", "Straight"):
        return HC_STRAIGHT
    if htype == "Trips":
        return HC_SET
    if htype == "Two Pair":
        return HC_TWOPAIR
    if htype == "Pair":
        # distinguish top/overpair from weak/middle pair by comparing our pair rank
        # to the board ranks.
        # NOTE: hero_cards are eval7.Card OBJECTS (not strings) — subscripting a
        # Card raises TypeError. That crash (uncaught, outside the try above) made
        # the baseline check/FOLD *every* one-pair postflop hand — the single
        # biggest forfeited-EV bug. Derive rank chars from str(card)[0]; board_strs
        # ARE 2-char strings so c[0] there is correct.
        board_ranks = sorted((RANK_VAL[c[0]] for c in board_strs), reverse=True)
        hole_ranks = [RANK_VAL[str(c)[0]] for c in hero_cards]
        top_board = board_ranks[0] if board_ranks else 0
        # find which rank is paired
        # if a hole card matches the top board card -> top pair
        # if both hole cards are a pair higher than the board -> overpair
        if hole_ranks[0] == hole_ranks[1]:
            # pocket pair
            if hole_ranks[0] > top_board:
                return HC_TOPPAIR  # overpair
            return HC_WEAKPAIR     # underpair to board
        # one of the hole cards paired the board (or it's a board pair + our kicker)
        paired_top = any(hr == top_board for hr in hole_ranks)
        if paired_top:
            return HC_TOPPAIR
        # paired a middle/bottom board card, or playing a board pair with high kicker
        return HC_WEAKPAIR
    return HC_AIR


def _made_category_sh(hero_cards, board_strs):
    """GEN-6 HU-ENDGAME made-hand classifier (ported from gen5_hu_aggro).

    Functionally identical to the (already-fixed) `_made_category` above — it
    classifies one pair correctly by deriving hero ranks from `str(card)[0]`
    (eval7.Card[0] returns an int, not the rank char). It is kept as a distinct
    symbol so the HU-endgame aggressive routines explicitly own their own
    classifier; the disciplined full-ring/3-handed path keeps using
    `_made_category` unchanged."""
    if len(board_strs) < 3:
        return HC_AIR
    try:
        cards = list(hero_cards) + _to_cards(board_strs)
        val = eval7.evaluate(cards)
        htype = eval7.handtype(val)
    except Exception:
        return HC_AIR
    if htype in ("Straight Flush", "Quads"):
        return HC_MONSTER
    if htype == "Full House":
        return HC_BOAT
    if htype in ("Flush", "Straight"):
        return HC_STRAIGHT
    if htype == "Trips":
        return HC_SET
    if htype == "Two Pair":
        return HC_TWOPAIR
    if htype == "Pair":
        # board_strs are plain strings; hero_cards are eval7.Card -> use str(c)[0].
        board_ranks = sorted((RANK_VAL[c[0]] for c in board_strs), reverse=True)
        hole_ranks = [RANK_VAL[str(c)[0]] for c in hero_cards]
        top_board = board_ranks[0] if board_ranks else 0
        if hole_ranks[0] == hole_ranks[1]:
            # pocket pair: overpair if above the top board card, else underpair.
            if hole_ranks[0] > top_board:
                return HC_TOPPAIR
            return HC_WEAKPAIR
        paired_top = any(hr == top_board for hr in hole_ranks)
        if paired_top:
            return HC_TOPPAIR
        return HC_WEAKPAIR
    return HC_AIR


# ---------------------------------------------------------------------------
# Equity
# ---------------------------------------------------------------------------

def _equity_hu(hero_cards, board_cards, vrange, street, n_iters):
    if street == "river" and len(board_cards) == 5:
        try:
            return eval7.py_hand_vs_range_exact(hero_cards, vrange, board_cards)
        except Exception:
            pass
    return eval7.py_hand_vs_range_monte_carlo(hero_cards, vrange, board_cards, n_iters)


def _equity_multiway(hero_cards, board_cards, vrange, k, n_iters, t0):
    dead = set(str(c) for c in hero_cards) | set(str(c) for c in board_cards)
    combos = [c for (c, w) in vrange.hands
              if str(c[0]) not in dead and str(c[1]) not in dead]
    if not combos:
        return None
    ncombo = len(combos)
    need = 5 - len(board_cards)
    win = 0.0
    done = 0
    it = 0
    randrange = RNG.randrange
    shuffle = RNG.shuffle
    ev = eval7.evaluate
    for _ in range(n_iters):
        it += 1
        if (it & 63) == 0 and (_now() - t0) > TIME_BUDGET:
            break
        used = set(dead)
        opp_hands = []
        ok = True
        for _o in range(k):
            picked = None
            for _try in range(24):
                c = combos[randrange(ncombo)]
                a, b = str(c[0]), str(c[1])
                if a not in used and b not in used:
                    used.add(a)
                    used.add(b)
                    picked = c
                    break
            if picked is None:
                ok = False
                break
            opp_hands.append(picked)
        if not ok:
            continue
        deck = [c for c in _FULL_DECK if str(c) not in used]
        shuffle(deck)
        full_board = list(board_cards) + deck[:need]
        hs = ev(list(hero_cards) + full_board)
        best_opp = 0
        for oh in opp_hands:
            os_ = ev(list(oh) + full_board)
            if os_ > best_opp:
                best_opp = os_
        if hs > best_opp:
            win += 1.0
        elif hs == best_opp:
            win += 0.5
        done += 1
    if done == 0:
        return None
    return win / done


def equity_vs_range(hero_cards, board_cards, vrange, k, street, t0):
    remaining = TIME_BUDGET - (_now() - t0)
    if remaining <= 0.05:
        return None
    if k <= 1:
        iters = MC_HU if remaining > 0.3 else 1200
        try:
            return _equity_hu(hero_cards, board_cards, vrange, street, iters)
        except Exception:
            return None
    iters = int(MC_MULTI / max(1, k - 1))
    iters = max(MC_MULTI_MIN, min(iters, MC_MULTI))
    try:
        eq = _equity_multiway(hero_cards, board_cards, vrange, k, iters, t0)
    except Exception:
        eq = None
    if eq is None:
        try:
            hu = _equity_hu(hero_cards, board_cards, vrange, street, 1200)
            return hu ** (1.0 + 0.55 * (k - 1))
        except Exception:
            return None
    return eq


def _perceived_equity(c, board_cards, fallback_range, line_is_aggressive,
                      maniac, foldy, station, pot_odds_caller, exploit_conf, t0):
    """GEN-22: compute hero equity vs the LINE-CONDITIONED perceived range. Tries the
    perceived range first; on ANY failure (or too-thin a range) falls back BYTE-FOR-BYTE
    to the original fixed-preset equity (so the worst case == the champion). Heads-up
    only narrows (k==1); multiway keeps the preset (multiway range-narrowing is noisy
    and the combo-product blows the iteration budget). Wrapped + time-guarded."""
    # multiway: the per-villain line read is unreliable (which of k villains?), and the
    # MC cost is already tight -> keep the proven fixed preset.
    if c.k != 1:
        return equity_vs_range(c.hero, board_cards, fallback_range, c.k, c.street, t0)
    try:
        pr = _perceived_range(c, board_cards, line_is_aggressive, maniac, foldy,
                              station, pot_odds_caller, exploit_conf)
    except Exception:
        pr = None
    if pr is None:
        return equity_vs_range(c.hero, board_cards, fallback_range, c.k, c.street, t0)
    eq = equity_vs_range(c.hero, board_cards, pr, c.k, c.street, t0)
    if eq is None:
        return equity_vs_range(c.hero, board_cards, fallback_range, c.k, c.street, t0)
    return eq


# ---------------------------------------------------------------------------
# State parsing
# ---------------------------------------------------------------------------

class Ctx:
    __slots__ = ("street", "pot", "owed", "can_check", "current_bet", "min_raise_to",
                 "my_stack", "my_bet", "my_seat", "my_id", "hero", "hero_str", "board",
                 "players", "n", "live_opps", "k", "eff_stack", "spr",
                 "eff_bb", "deep_f", "mid_f", "spec_price_mult",
                 # GEN-44 STACK-DISTRIBUTION signals (signed by the full stack vector;
                 # both False on an even-stack table -> byte-identical to gen-33).
                 "cover_short", "leader_covers_me",
                 "n_alive_table", "short_handed", "hu_endgame", "three_handed",
                 "button", "players_behind", "preflop_raises", "n_limpers",
                 "aggression", "foldiness", "raise_freq", "samples", "last_aggressor_id",
                 "max_total", "checkraised", "i_aggressed",
                 # per-villain (relevant opponent) sharpened read
                 "v_aggression", "v_foldiness", "v_raise_freq", "v_fold_to_bet",
                 "v_samples",
                 # GEN-16 TABLE-TYPE read (pooled over all opponents in the match):
                 # table_foldy in [-1,+1]; +foldy/tight (steal wider), -loose/calling.
                 "table_foldy")


def _opponent_profile(state, my_id):
    """Per-villain behavioral stats from the cross-hand action log.

    In addition to coarse action counts we derive a STREET-AWARE fold-to-aggression
    signal: walking each hand's action sequence, once a raise/bet (or the BB forced
    bet) has appeared, every subsequent opponent fold counts as 'folded facing a
    bet' and a call/raise counts as 'continued'. A new hand resets the flag. This
    tells genuine FOLDY opponents (high fold-to-bet) from sticky STATIONS far more
    confidently than a raw fold share, and it is cheap (one pass over <=200 rows).
    """
    log = state.get("match_action_log") or []
    stats = {}

    def _st(bid):
        s = stats.get(bid)
        if s is None:
            s = {"raise": 0, "call": 0, "check": 0, "fold": 0, "bet_lead": 0,
                 "n": 0, "ftb_fold": 0, "ftb_cont": 0}
            stats[bid] = s
        return s

    cur_hand = None
    facing_aggr = False        # has someone put in a bet/raise on the live street?
    for e in log:
        hn = e.get("hand_num")
        a = e.get("action")
        if hn != cur_hand:
            cur_hand = hn
            facing_aggr = False
        if a == "small_blind":
            continue
        if a == "big_blind":
            facing_aggr = True       # the BB is a forced bet others must answer
            continue
        bid = e.get("bot_id")
        if not bid or bid == my_id:
            if a in ("raise", "all_in", "bet"):
                facing_aggr = True
            continue
        st = _st(bid)
        if a in ("raise", "all_in", "bet"):
            st["raise"] += 1
            st["n"] += 1
            if not facing_aggr:
                st["bet_lead"] += 1
            else:
                st["ftb_cont"] += 1
            facing_aggr = True
        elif a == "call":
            st["call"] += 1
            st["n"] += 1
            if facing_aggr:
                st["ftb_cont"] += 1
        elif a == "check":
            st["check"] += 1
            st["n"] += 1
        elif a == "fold":
            st["fold"] += 1
            st["n"] += 1
            if facing_aggr:
                st["ftb_fold"] += 1
    return stats


def _profile_scalars(st):
    """Sharpened per-opponent scalars. Lighter Beta priors than before so a read
    firms up faster (the field is strongly archetyped, not balanced — the slow
    shrinkage toward a neutral prior was leaving exploit money on the table).
    Returns (aggression, foldiness, raise_freq, n)."""
    if not st:
        return 0.20, 0.30, 0.10, 0
    n = st["n"]
    voluntary = st["raise"] + st["call"] + st["check"]
    aggression = (st["raise"] + 0.4) / (voluntary + 2.0)
    foldiness = (st["fold"] + 1.0) / (n + 3.5)
    raise_freq = (st["raise"] + 0.4) / (n + 3.5)
    return aggression, foldiness, raise_freq, n


def _fold_to_bet(st):
    """Street-aware fold-to-aggression frequency with a light Beta prior centered
    near the field mean (~0.42). Far more diagnostic of FOLDY vs STATION than the
    raw fold share, since it conditions on actually facing a bet. Returns
    (fold_to_bet, n_opportunities)."""
    if not st:
        return 0.42, 0
    f = st["ftb_fold"]
    opps = f + st["ftb_cont"]
    ftb = (f + 1.3) / (opps + 3.1)
    return ftb, opps


# ---------------------------------------------------------------------------
# GEN-16 FIELD-TYPE-ADAPTIVE TABLE READ  (the Pareto-wall breaker)
# ---------------------------------------------------------------------------
# THE WALL (measured): the gen-13 champion sits on a mix<->mix2 Pareto
# frontier. Two field types want OPPOSITE preflop-open settings:
#   * mix2 (weak-heavy: 1 strong + 2 med + 2 WEAK/CALLING bots) -> the current
#     PREFLOP_OPEN_TH_BASE=0.49 (tighter) is optimal: vs sticky callers a wider
#     open just builds marginal pots we have to play out of position.
#   * mix / enemies (strong-heavy: more tight/aggressive bots) -> wants WIDER
#     opens (~0.47): tight/strong opponents OVER-FOLD to steals, so stealing
#     wider PRINTS (mix +545 / enemies +990 at 0.47, but mix2 -701).
# A FIXED setting can't win both. This detector reads the TABLE TYPE from the
# cross-hand match_action_log (ALL opponents pooled) and ADAPTS the open width
# (and a touch of 3-bet/light-3bet pressure) — INTERPOLATED, never a hard switch,
# and DEFAULTING to gen-13 settings when the read is not yet confident.
#
# Signal: a TABLE is FOLDY/TIGHT when its opponents (a) fold a lot when actually
# facing a bet (street-aware fold-to-bet, pooled) and (b) raise/continue with
# voluntary money rarely (low VPIP). A TABLE is LOOSE/CALLING when opponents call
# a lot (high VPIP, low fold-to-bet). We compute a single `table_foldy` knob in
# [-1, +1]: +1 = confidently FOLDY/TIGHT (steal WIDER, opens toward 0.47); -1 =
# confidently LOOSE/CALLING (keep/tighten 0.49, lean on value); 0 = unsure ->
# gen-13 default. It is gated on >= MIN_TABLE_ACTIONS pooled table-actions so a
# low-sample table NEVER moves us off the disciplined champion baseline.

# pooled table-action floor before we trust a non-zero table read (we need enough
# table-level samples — see the brief's ~20-30 — to be confident before adapting).
TABLE_READ_MIN_ACTIONS = 24
# field means used to center the two pooled signals (calibrated to the realized
# field stats measured from real tournament logs: fold-to-cbet ~0.59, VPIP ~0.24).
TABLE_FTB_NEUTRAL = 0.50    # pooled fold-to-bet at/above -> foldy side
TABLE_VPIP_NEUTRAL = 0.46   # pooled voluntary-continue (raise+call)/voluntary share


def _table_read(state, my_id):
    """Cheap, robust TABLE-TYPE read pooled over ALL opponents in the match log.

    Returns `table_foldy` in [-1.0, +1.0]:
        > 0  -> confidently FOLDY/TIGHT table (opponents over-fold to bets / low
                VPIP)        -> steal WIDER (open threshold relaxes toward ~0.47).
        < 0  -> confidently LOOSE/CALLING table (opponents call a lot / high VPIP)
                             -> keep/tighten opens at 0.49, lean on value.
        = 0  -> unsure / too few samples -> gen-13 default behaviour.

    Cheap: a single O(n) pass over the (<=200-row) match_action_log, one street-
    aware aggression flag. Wrapped by the caller in try/except; also self-guards.
    """
    log = state.get("match_action_log") or []
    # pooled counters over EVERY opponent (table-level, not per-villain).
    raise_ct = call_ct = check_ct = fold_ct = 0
    ftb_fold = ftb_cont = 0
    cur_hand = None
    facing_aggr = False
    for e in log:
        hn = e.get("hand_num")
        a = e.get("action")
        if hn != cur_hand:
            cur_hand = hn
            facing_aggr = False
        if a == "small_blind":
            continue
        if a == "big_blind":
            facing_aggr = True
            continue
        bid = e.get("bot_id")
        if not bid or bid == my_id:
            # our own aggression still primes the "facing a bet" flag for others.
            if a in ("raise", "all_in", "bet"):
                facing_aggr = True
            continue
        if a in ("raise", "all_in", "bet"):
            raise_ct += 1
            if facing_aggr:
                ftb_cont += 1
            facing_aggr = True
        elif a == "call":
            call_ct += 1
            if facing_aggr:
                ftb_cont += 1
        elif a == "check":
            check_ct += 1
        elif a == "fold":
            fold_ct += 1
            if facing_aggr:
                ftb_fold += 1

    n_actions = raise_ct + call_ct + check_ct + fold_ct
    if n_actions < TABLE_READ_MIN_ACTIONS:
        return 0.0   # not enough table data -> gen-13 default

    # (1) pooled street-aware fold-to-bet: high => foldy/tight (steal-friendly).
    ftb_opps = ftb_fold + ftb_cont
    if ftb_opps >= 6:
        ftb = (ftb_fold + 1.3) / (ftb_opps + 3.1)
    else:
        ftb = TABLE_FTB_NEUTRAL  # too few bet-facing spots -> neutral on this axis
    # (2) pooled VPIP-ish "calling/continue" share: of voluntary actions, how often
    # opponents put money in (raise+call) vs give up (check/fold). High => loose/
    # calling (tighten). We invert it so BOTH signals point the same way (high =
    # foldy): vpip_continue high -> sticky -> foldy_from_vpip low/negative.
    voluntary = raise_ct + call_ct + check_ct + fold_ct
    vpip_continue = (raise_ct + call_ct) / voluntary if voluntary > 0 else TABLE_VPIP_NEUTRAL

    # map each signal to a [-1, +1] contribution (clamped), then blend.
    #   fold-to-bet: 0.40->-1 (sticky), 0.50->0, 0.62->+1 (foldy)
    f_ftb = (ftb - TABLE_FTB_NEUTRAL) / 0.12
    #   continue/vpip: 0.58->-1 (loose/calling), 0.46->0, 0.34->+1 (tight/foldy)
    f_vpip = (TABLE_VPIP_NEUTRAL - vpip_continue) / 0.12
    # fold-to-bet is the more direct steal-EV signal -> weight it a bit higher.
    raw = 0.6 * f_ftb + 0.4 * f_vpip
    if raw > 1.0:
        raw = 1.0
    elif raw < -1.0:
        raw = -1.0
    # confidence ramp: between MIN and 2*MIN actions, scale the read up from 0 so a
    # just-barely-sampled table only nudges, a well-sampled one gets the full move.
    conf = min(1.0, (n_actions - TABLE_READ_MIN_ACTIONS) / float(TABLE_READ_MIN_ACTIONS) + 0.5)
    return raw * conf


def parse(state):
    c = Ctx()
    c.street = state.get("street", "preflop")
    c.pot = int(state.get("pot", 0))
    c.owed = int(state.get("amount_owed", 0))
    c.can_check = bool(state.get("can_check", c.owed == 0))
    c.current_bet = int(state.get("current_bet", 0))
    c.min_raise_to = int(state.get("min_raise_to", BIG_BLIND))
    c.my_stack = int(state.get("your_stack", 0))
    c.my_bet = int(state.get("your_bet_this_street", 0))
    c.my_seat = state.get("seat_to_act", 0)
    c.max_total = c.my_stack + c.my_bet

    c.hero_str = list(state.get("your_cards", []))
    c.hero = _to_cards(c.hero_str)
    c.board = list(state.get("community_cards", []))

    c.players = state.get("players", []) or []
    c.n = max(1, len(c.players))
    c.my_id = None
    for p in c.players:
        if p.get("seat") == c.my_seat:
            c.my_id = p.get("bot_id")
            break

    live = [p for p in c.players
            if not p.get("is_folded") and p.get("seat") != c.my_seat
            and p.get("state") != "busted"]
    c.live_opps = live
    c.k = len(live)

    # ---- handedness gate: seats not busted at the TABLE.
    # Aggression / one-pair value is far safer short-handed (collapses to HU late
    # in a 400-hand match) than full-ring multiway vs strong bots. We use this to
    # keep one-pair value disciplined when the table is still full-ring.
    n_alive = 0
    for p in c.players:
        if p.get("state") != "busted":
            n_alive += 1
    c.n_alive_table = max(1, n_alive)
    c.short_handed = (c.n_alive_table <= 3) or (c.k == 1)
    # ---- GEN-6 HU-ENDGAME gate -------------------------------------------
    # The aggressive overlay (gen5_hu_aggro) fired at n_alive_table<=3 and busted
    # the 6-max fields at the 3-handed stage. Here we gate it to TRUE HEADS-UP
    # endgame ONLY: exactly two seats remain alive at the table. Full-ring AND
    # 3-handed both fall through to the disciplined champion + conservative
    # one-pair policy below; only n_alive_table == 2 runs the aggressive overlay.
    c.hu_endgame = (c.n_alive_table == 2)
    # ---- GEN-7 THREE-HANDED gate (gen7_3handed_value) --------------------
    # The TRUE 3-handed endgame (exactly three seats alive at the table). The
    # reckless HU overlay BUSTED 3-handed (gen5_hu_aggro fired at n_alive_table<=3
    # -> +16-18% bust), so 3-handed still runs the DISCIPLINED core below — but with
    # a MILD, VALUE-WEIGHTED widening: open/steal somewhat wider than full-ring
    # (short table, blinds bite more), 3-bet/defend a touch wider, and value-bet a
    # touch thinner — while keeping EXACTLY the same stack-off discipline (commitment
    # gate, board-danger, one-pair fold-to-big-bet, NO light 3-barrel bluffs). This
    # flag fires ONLY when exactly three seats are alive; full-ring (>= 4) and HU
    # (== 2) paths are bit-for-bit identical to the base champion.
    c.three_handed = (c.n_alive_table == 3)

    opp_stacks = [int(p.get("stack", 0)) for p in live]
    if opp_stacks:
        c.eff_stack = min(c.my_stack, max(opp_stacks))
    else:
        c.eff_stack = c.my_stack
    c.spr = (c.eff_stack / c.pot) if c.pot > 0 else 99.0

    # ---- GEN-44 STACK-DISTRIBUTION signals (the full stack VECTOR) ----------
    # Derive WHO-COVERS-WHOM from the live opponents' stacks. Both flags default
    # to False (the even-stack regime), so a table where stacks are within
    # ~SD_COVER_RATIO of ours is BYTE-IDENTICAL to gen-33. Wrapped defensively;
    # any failure -> both False (gen-33 behaviour).
    c.cover_short = False
    c.leader_covers_me = False
    try:
        mybb = c.my_stack / BIG_BLIND
        for ostk in opp_stacks:
            obb = ostk / BIG_BLIND
            # (a) a COVERED SHORTIE we can iso cheaply: opp is ABSOLUTELY short AND we
            #     clearly cover him (bounded downside = at most his short stack).
            if (obb <= SD_SHORTIE_BB
                    and c.my_stack >= SD_ISO_RATIO * max(1, ostk)):
                c.cover_short = True
            # (b) a LEADER who COVERS US: a TRUE extreme — opp is genuinely deep
            #     (>= SD_LEADER_BB) AND clearly covers us (>= 2x our stack) AND we are
            #     not already deep ourselves (so the gen-19 DEEP term isn't active). His
            #     stack can bust our whole tournament; mild mid-match consolidation
            #     (~1.3-1.6x) does NOT trigger -> byte-identical to gen-33 there.
            if (obb >= SD_LEADER_BB
                    and ostk >= SD_LEADER_RATIO * max(1, c.my_stack)
                    and mybb < SD_LEADER_MYMAX_BB):
                c.leader_covers_me = True
    except Exception:
        c.cover_short = False
        c.leader_covers_me = False

    # ---- GEN-19 stack-DEPTH-aware factors (effective depth in bb) ----------
    # eff_bb drives two smooth ramps that are EXACTLY 0 across the NORMAL band
    # (so the strong gen-17 default is untouched) and ramp in only at the depth
    # extremes. Wrapped defensively; any failure -> NORMAL behaviour (factors 0).
    try:
        c.eff_bb = c.eff_stack / BIG_BLIND
        c.deep_f, c.mid_f = _depth_factors(c.eff_bb)
        # Speculative / cheap-set-mine preflop call-price multiplier: DEEP -> a touch
        # LOOSER (better implied odds, we can stack a deep opp when we flop a set or
        # nut combo); MID -> a touch TIGHTER (poor implied odds shallow — can't get
        # paid when we hit). 1.0 across the NORMAL band (both factors 0).
        c.spec_price_mult = (1.0 + DEEP_SETMINE_PRICE_MULT * c.deep_f
                             - MID_SPEC_PRICE_MULT * c.mid_f)
    except Exception:
        c.eff_bb = 100.0
        c.deep_f = 0.0
        c.mid_f = 0.0
        c.spec_price_mult = 1.0

    log = state.get("action_log", []) or []
    sb_seat = bb_seat = None
    preflop_raises = 0
    for e in log:
        a = e.get("action")
        if a == "small_blind":
            sb_seat = e.get("seat")
        elif a == "big_blind":
            bb_seat = e.get("seat")
        elif a in ("raise", "all_in"):
            preflop_raises += 1
    c.preflop_raises = preflop_raises
    if bb_seat is None:
        c.button = 0
        bb_seat = (c.button + 2) % c.n if c.n > 2 else (c.button + 1) % c.n
    else:
        if c.n > 2:
            c.button = (sb_seat - 1) % c.n if sb_seat is not None else (bb_seat - 2) % c.n
        else:
            c.button = sb_seat if sb_seat is not None else (bb_seat + 1) % c.n

    order = [(bb_seat + 1 + j) % c.n for j in range(c.n)]
    try:
        my_idx = order.index(c.my_seat)
    except ValueError:
        my_idx = c.n // 2
    behind = 0
    for s in order[my_idx + 1:]:
        ps = c.players[s] if s < len(c.players) else None
        if ps is not None and not ps.get("is_folded"):
            behind += 1
    c.players_behind = behind

    limp = 0
    seen_raise = False
    for e in log:
        a = e.get("action")
        if a in ("raise", "all_in"):
            seen_raise = True
        elif a == "call" and not seen_raise:
            limp += 1
    c.n_limpers = limp

    prof = _opponent_profile(state, c.my_id)
    c.last_aggressor_id = None
    for e in reversed(log):
        if e.get("action") in ("raise", "all_in"):
            seat = e.get("seat")
            if seat is not None and seat < len(c.players):
                c.last_aggressor_id = c.players[seat].get("bot_id")
            break

    # check-raise detection: an opponent raised AFTER we put in a raise/bet.
    c.checkraised = False
    c.i_aggressed = False
    i_aggressed = False
    for e in log:
        a = e.get("action")
        if a in ("small_blind", "big_blind"):
            continue
        seat = e.get("seat")
        if a in ("raise", "all_in"):
            if seat == c.my_seat:
                i_aggressed = True
            elif i_aggressed:
                c.checkraised = True
    c.i_aggressed = i_aggressed

    aggs, folds, rfs, samps, weights = [], [], [], 0, 0.0
    for p in live:
        bid = p.get("bot_id")
        a, f, rf, ns = _profile_scalars(prof.get(bid))
        w = 2.0 if bid == c.last_aggressor_id else 1.0
        aggs.append(a * w)
        folds.append(f * w)
        rfs.append(rf * w)
        weights += w
        samps += ns
    if weights > 0:
        c.aggression = sum(aggs) / weights
        c.foldiness = sum(folds) / weights
        c.raise_freq = sum(rfs) / weights
    else:
        c.aggression = 0.20
        c.foldiness = 0.30
        c.raise_freq = 0.10
    c.samples = samps

    # ---- PER-VILLAIN sharpened read (the heart of the exploit overlay) ----
    # Pick the single most-relevant opponent and model HIM directly, instead of
    # always smearing the read across the whole table. Relevance order:
    #   1. the last aggressor (we are reacting to a specific villain's bet/raise),
    #   2. heads-up: the lone live opponent,
    #   3. otherwise the live opponent with the most observed actions (best read).
    # When that villain is well-sampled we let archetype flags trust the per-villain
    # stats; otherwise we fall back to the table-averaged scalars (set above).
    target_bid = None
    if c.last_aggressor_id is not None and any(
            p.get("bot_id") == c.last_aggressor_id for p in live):
        target_bid = c.last_aggressor_id
    elif c.k == 1:
        target_bid = live[0].get("bot_id")
    elif live:
        best_n = -1
        for p in live:
            st = prof.get(p.get("bot_id"))
            ns = st["n"] if st else 0
            if ns > best_n:
                best_n = ns
                target_bid = p.get("bot_id")
    vst = prof.get(target_bid) if target_bid is not None else None
    va, vf, vrf, vn = _profile_scalars(vst)
    vftb, vopps = _fold_to_bet(vst)
    c.v_aggression = va
    c.v_foldiness = vf
    c.v_raise_freq = vrf
    c.v_fold_to_bet = vftb
    # confidence = min of action-count and bet-facing-opportunity count: we only
    # apply HARD exploits once we genuinely know this villain.
    c.v_samples = vn

    # ---- GEN-16 TABLE-TYPE read (pooled, the Pareto-wall breaker) ----------
    # A TABLE-level layer (distinct from the per-villain read above): classify the
    # WHOLE table as FOLDY/TIGHT (steal wider, +) vs LOOSE/CALLING (tighten, -),
    # defaulting to 0 (gen-13 behaviour) when unsure. Robust: never raises.
    try:
        c.table_foldy = _table_read(state, c.my_id)
    except Exception:
        c.table_foldy = 0.0
    return c


# ---------------------------------------------------------------------------
# Action builders (always legal)
# ---------------------------------------------------------------------------

def _fold():
    return {"action": "fold"}


def _check_or_call(c, prefer_call=False):
    if c.can_check:
        return {"action": "check"}
    return {"action": "call"}


# GEN-45 SIZING-TELL ENTROPY ------------------------------------------------
# A deterministic, EV-neutral jitter on the SIZE of an already-chosen bet/raise.
# Our bet sizes are near-deterministic functions of (hand strength, node), so an
# ADAPTIVE reader can map our size -> our strength. We perturb only the chips
# BEYOND a call by a small symmetric fraction (~+/-8%), keyed on a hash of
# (hole+board+street): FIXED per situation yet decorrelated from hand strength
# across spots, breaking the size->strength tell. It does NOT change WHETHER we
# bet/call/fold (action already chosen), never touches the call portion (pot-odds
# untouched), is mean-zero (~0 EV vs static fields), and is re-clamped to legal.
SIZE_JITTER_MAX = 0.08   # +/- fraction applied to the chips-beyond-call


def _size_jitter_frac(c):
    """Deterministic symmetric jitter fraction in [-SIZE_JITTER_MAX, +].
    Keyed on (hole cards + board + street): fixed per situation, decorrelated
    from hand strength across situations. No RNG, no I/O, O(1)."""
    try:
        key = ("".join(c.hero_str) + "|" + "".join(c.board) + "|" + str(c.street))
        h = 1469598103934665603  # FNV-1a 64-bit offset basis
        for ch in key:
            h ^= ord(ch)
            h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
        u = ((h & 0xFFFF) / 65535.0) * 2.0 - 1.0
        return u * SIZE_JITTER_MAX
    except Exception:
        return 0.0


def _aggressive(c, size_frac):
    """Build a legal raise/bet such that chips beyond a call equal
    size_frac * (pot after we call). Snaps to legal bounds; all-in when capped."""
    pot_after_call = c.pot + c.owed
    extra = max(BIG_BLIND, int(round(size_frac * pot_after_call)))
    # GEN-45: EV-neutral sizing-tell entropy on the chips beyond a call only.
    extra = int(round(extra * (1.0 + _size_jitter_frac(c))))
    extra = max(BIG_BLIND, extra)
    target = c.current_bet + extra
    if target < c.min_raise_to:
        target = c.min_raise_to
    if target >= c.max_total:
        return {"action": "all_in"}
    return {"action": "raise", "amount": int(target)}


def _aggressive_to(c, target_total):
    target = int(target_total)
    # GEN-45: jitter the raise INCREMENT (chips beyond the current bet) around its
    # target, keeping the floor at min_raise_to and re-clamping to legal max.
    if target > c.current_bet:
        inc = target - c.current_bet
        inc = int(round(inc * (1.0 + _size_jitter_frac(c))))
        target = c.current_bet + max(BIG_BLIND, inc)
    target = max(target, c.min_raise_to)
    if target >= c.max_total:
        return {"action": "all_in"}
    return {"action": "raise", "amount": int(target)}


def _jam(c):
    if c.max_total <= c.current_bet:
        return _check_or_call(c, prefer_call=True)
    return {"action": "all_in"}


# ---------------------------------------------------------------------------
# RISK MANAGEMENT — the commitment gate
# ---------------------------------------------------------------------------

def _commit_chips_for(c, action):
    """How many of OUR chips this action commits THIS street (beyond what's
    already in). For a call: amount_owed. For a raise to T: T - my_bet. For
    all_in: full stack."""
    a = action.get("action")
    if a == "fold" or a == "check":
        return 0
    if a == "call":
        return min(c.owed, c.my_stack)
    if a == "all_in":
        return c.my_stack
    if a == "raise":
        amt = int(action.get("amount", c.min_raise_to))
        return min(max(0, amt - c.my_bet), c.my_stack)
    return 0


def _required_equity_with_margin(c, commit_chips, category, strong_draw,
                                 dangerous=False, weak_two_pair=False):
    """Break-even equity for putting `commit_chips` in, PLUS a safety margin that
    grows with the fraction of effective stack at risk and shrinks for nutted
    hands. Returns the equity we must clear to justify the commitment.

    Break-even (heads-up, treating the commitment as if it could go to showdown):
      we risk `commit_chips` to win the current pot. Required equity at the
      *all-in* pot odds = risk / (pot_we_can_win + risk). We approximate the
      pot we can win as the current pot plus our own committed chips (the
      opponent at least matches what we put in when they continue)."""
    # pot odds if this is (or leads to) an all-in: we put in `commit_chips`,
    # opponent matches it; pot we win ~= current pot + our commit + their match.
    # Use a conservative model: we win pot + commit; we risk commit.
    pot_won = c.pot + commit_chips
    if pot_won <= 0:
        be = 0.5
    else:
        be = commit_chips / (pot_won + commit_chips)

    # commitment fraction of our effective stack
    eff = max(1, c.eff_stack)
    frac = min(1.0, commit_chips / eff)

    if frac <= COMMIT_FRAC:
        margin = 0.0
    else:
        # interpolate margin between COMMIT_FRAC and STACKOFF_FRAC (and beyond)
        if frac >= STACKOFF_FRAC:
            margin = SAFETY_AT_STACK
        else:
            t = (frac - COMMIT_FRAC) / (STACKOFF_FRAC - COMMIT_FRAC)
            margin = SAFETY_AT_COMMIT + t * (SAFETY_AT_STACK - SAFETY_AT_COMMIT)

    # nutted hands need almost no margin (they ARE the value); marginal made
    # hands need the full margin (this field's big bets are value-heavy).
    # GEN-7: only GENUINELY strong made hands get the relaxed (near-zero) margin.
    # A WEAK two pair (bottom/middle two, or two pair on a paired/flushy/straighty
    # runout) is frequently dominated by trips / a bigger two pair / a made
    # straight-or-flush in this value-heavy field, so it gets the FULL marginal-hand
    # margin — we refuse to stack it off light. Strong (top) two pair on a SAFE
    # runout keeps the old relaxed treatment.
    if category >= HC_SET:
        margin *= 0.15
    elif category == HC_TWOPAIR:
        if weak_two_pair or dangerous:
            margin *= 1.10     # marginal two pair: stack-off discipline (cooler risk)
        else:
            margin *= 0.5      # strong top-two on a safe board: still value
    elif category == HC_TOPPAIR:
        # top pair / overpair: harsher on dangerous runouts (straight/flush/paired
        # boards are where an overpair gets stacked off and busts).
        margin *= 1.25 if dangerous else 1.0
    elif strong_draw:
        margin *= 0.55      # draws have implied/realized equity; relax a touch
    else:
        margin *= 1.25      # one pair / air gets the harshest treatment

    # ---- GEN-19 DEPTH-CONDITIONED gate nuance (0 across the NORMAL band) ----
    # DEEP: a NON-NUT made hand (below a set) is more dominated when stacks are
    # deep — the value field only commits stacks when it has us beat, and we have
    # no nut-redraw — so demand a touch MORE equity before a big commitment. NUT
    # hands (sets+) are EXEMPT (they want the deep stacks in). MID: a STRONG top-
    # pair / overpair (not on a dangerous runout) at low SPR is a stack-off hand,
    # so RELAX its margin a touch (be more committal). Both fade to 0 in NORMAL.
    deep_f = getattr(c, "deep_f", 0.0)
    mid_f = getattr(c, "mid_f", 0.0)
    if deep_f > 0.0 and category < HC_SET:
        margin *= (1.0 + DEEP_NONNUT_MARGIN_MULT * deep_f)
    if mid_f > 0.0 and category == HC_TOPPAIR and not dangerous:
        margin *= (1.0 - MID_TOPPAIR_MARGIN_MULT * mid_f)

    # ---- GEN-44 CAUTION INTO THE COVERER (signed by who-covers-whom) --------
    # When a LEADER clearly covers us, a big NON-NUT stack-off risks our whole
    # tournament vs the one player who can bust us (the floor truncates our future
    # +EV hands). Demand a hair MORE equity before that commitment. NUT hands
    # (sets+) are EXEMPT (they WANT the leader's chips). Only ever non-trivial
    # because `margin` is already 0 below COMMIT_FRAC -> mid-match even-stack spots
    # are unchanged. This is a per-coverage adjustment, NOT a global tighten.
    if getattr(c, "leader_covers_me", False) and category < HC_SET:
        margin *= (1.0 + SD_LEADER_MARGIN_MULT)

    return min(0.97, be + margin)


# ---------------------------------------------------------------------------
# Preflop
# ---------------------------------------------------------------------------

def _preflop_short(c, t0):
    """GEN-6 HU-ENDGAME preflop (n_alive_table == 2; ported from gen5_hu_aggro).
    Aggressive overlay: much wider opens/steals (raise-or-fold, near any-2 when HU
    button/SB folded to), a lower 3-bet threshold (more 3bets), and wider blind
    defense. The base structure is the champion's small-ball engine; only the
    THRESHOLDS are widened. The 4bet+ discipline (respect cold 4-bets, fold
    dominated hands) is KEPT so we don't spew stacks preflop — the commitment gate
    must still bind postflop."""
    strength = _preflop_strength(c.hero_str)
    stack_bb = c.my_stack / BIG_BLIND
    key = _hand_key(c.hero_str)
    is_pair = len(key) == 2
    suited = key.endswith("s")
    has_ace = (c.hero_str[0][0] == "A" or c.hero_str[1][0] == "A")

    # ---- short-stack jam/fold (Nash-ish) — unchanged from champion ----
    if stack_bb <= 14 and c.street == "preflop":
        behind = c.players_behind
        if c.preflop_raises >= 1:
            jam_th = 0.62 - 0.004 * max(0, 12 - stack_bb)
            if strength >= jam_th:
                return _jam(c)
            if c.owed >= 0.45 * c.my_stack and strength >= 0.58:
                return _check_or_call(c, prefer_call=True)
            return _fold()
        else:
            jam_th = 0.555 + 0.012 * behind - 0.006 * max(0, 15 - stack_bb)
            if strength >= jam_th:
                return _jam(c)
            if c.can_check:
                return {"action": "check"}
            return _fold()

    facing_raise = c.preflop_raises >= 1
    heads_up = (c.k == 1)

    # ---- unopened / limped pot: AGGRESSIVE steal engine (raise-or-fold) ----
    if not facing_raise:
        open_th = 0.500 + 0.014 * c.players_behind
        # late-position / short-handed steal widening: few players behind + a foldy
        # field => steal almost any-2. Heads-up button/SB folded to is the widest spot.
        if c.players_behind <= 2:
            open_th -= 0.040 * (3 - c.players_behind)
        open_th -= 0.050 * (c.foldiness - 0.30)
        open_th += 0.035 * max(0.0, c.aggression - 0.35)

        heads_up_sb = (c.n == 2 or c.players_behind <= 1)
        if heads_up_sb:
            # near any-2 when HU on the button/SB and folded to: PREFLOP_EQ floor for
            # the worst hand (32o) is ~0.32, so a 0.36 cap opens the vast majority.
            open_th = min(open_th, 0.360)

        if strength >= open_th:
            limpers = c.n_limpers
            open_to = int(2.5 * BIG_BLIND) + limpers * BIG_BLIND
            return _aggressive_to(c, max(open_to, c.min_raise_to))
        # raise-or-fold: but never fold a free check, and take a cheap HU BB walk/limp.
        if c.can_check:
            return {"action": "check"}
        if heads_up_sb and c.owed <= BIG_BLIND:
            return {"action": "call"}
        return _fold()

    # ---- facing a raise ----
    req = c.owed / (c.pot + c.owed) if (c.pot + c.owed) > 0 else 1.0
    rel = (c.my_seat - c.button) % c.n
    in_blinds = rel in (1, 2)
    in_position = c.players_behind == 0

    # ---- facing a 4-bet+ (or a 3-bet of our open) — KEEP DISCIPLINE ----
    if c.preflop_raises >= 2:
        is_3bet_vs_our_open = (c.preflop_raises == 2 and c.my_bet >= 2 * BIG_BLIND)
        if is_3bet_vs_our_open:
            fourbet_th = 0.70 if c.aggression > 0.45 else 0.74
            if strength >= fourbet_th:
                return _aggressive(c, 0.80)
            # light 4-bet bluff a touch wider short-handed vs an aggressive 3-bettor.
            if (c.aggression > 0.40 and c.owed <= 0.14 * c.my_stack
                    and has_ace and RNG.random() < 0.36):
                return _aggressive(c, 0.80)
            call3_th = 0.56 + 0.30 * max(0.0, req - 0.33)
            if strength >= call3_th and c.owed <= 0.17 * c.my_stack:
                return _check_or_call(c, prefer_call=True)
            if (is_pair or suited) and strength >= 0.49 \
                    and c.owed <= 0.11 * c.spec_price_mult * c.my_stack:
                return _check_or_call(c, prefer_call=True)  # cheap set-mine (depth-adj)
            return _fold()
        # ---- true cold 4-bet+ : respect it; jam/flat only the top ----
        jam5_th = 0.70 if c.aggression > 0.45 else 0.76
        if strength >= jam5_th:
            return _aggressive(c, 0.9)
        if (in_position and is_pair and strength >= 0.55
                and c.owed <= 0.08 * c.spec_price_mult * c.my_stack):
            return _check_or_call(c, prefer_call=True)
        return _fold()

    # ---- facing a single raise: 3-bet / call / fold (LOWER 3bet threshold) ----
    threebet_th = 0.610
    call_th = 0.555
    if heads_up:
        # heads-up: 3-bet/defend far wider (the villain opens wide, folds 70% to 3bets).
        threebet_th -= 0.025
        call_th -= 0.040
    if in_position:
        call_th -= 0.025
        threebet_th -= 0.015
    if c.aggression > 0.45:
        threebet_th -= 0.05
        call_th -= 0.05
    elif c.aggression < 0.18:
        threebet_th += 0.02
        call_th += 0.03

    # light/position 3bet (small-ball resteal). Wider and more frequent short-handed,
    # but kept cheap & IP so a called light 3-bet never traps us into a marginal pot.
    light_3b = 0.46 if c.foldiness > 0.40 else 0.36
    if heads_up:
        light_3b += 0.08
    if (in_position and c.owed <= 0.11 * c.my_stack
            and (suited or has_ace or is_pair) and 0.48 <= strength < threebet_th
            and RNG.random() < light_3b):
        return _aggressive(c, 0.95)

    if strength >= threebet_th:
        return _aggressive(c, 0.95)
    if strength >= call_th and req <= 0.40:
        return _check_or_call(c, prefer_call=True)
    if in_blinds and req <= 0.44 and strength >= 0.45:
        return _check_or_call(c, prefer_call=True)
    if in_blinds and req <= 0.36 and strength >= 0.42:
        return _check_or_call(c, prefer_call=True)
    if (c.owed <= 0.05 * c.spec_price_mult * c.my_stack
            and (is_pair or suited) and strength >= 0.45):
        return _check_or_call(c, prefer_call=True)
    return _fold()


def preflop(c, t0):
    # GEN-6 GATE: true HU endgame (exactly two seats alive at the table) runs the
    # aggressive overlay; full-ring AND 3-handed fall through to the disciplined
    # champion code below (unchanged from gen5_onepair_safe).
    if c.hu_endgame:
        return _preflop_short(c, t0)

    strength = _preflop_strength(c.hero_str)
    stack_bb = c.my_stack / BIG_BLIND
    key = _hand_key(c.hero_str)
    is_pair = len(key) == 2
    suited = key.endswith("s")
    has_ace = (c.hero_str[0][0] == "A" or c.hero_str[1][0] == "A")

    # ---- short-stack jam/fold (Nash-ish) ----
    if stack_bb <= 14 and c.street == "preflop":
        behind = c.players_behind
        if c.preflop_raises >= 1:
            jam_th = 0.62 - 0.004 * max(0, 12 - stack_bb)
            if strength >= jam_th:
                return _jam(c)
            if c.owed >= 0.45 * c.my_stack and strength >= 0.58:
                return _check_or_call(c, prefer_call=True)
            return _fold()
        else:
            jam_th = 0.555 + 0.012 * behind - 0.006 * max(0, 15 - stack_bb)
            if strength >= jam_th:
                return _jam(c)
            if c.can_check:
                return {"action": "check"}
            return _fold()

    facing_raise = c.preflop_raises >= 1

    # ---- GEN-8 TABLE-READ GATE for the gen7 preflop widening ----------------
    # gen7_preflop_pro's wider opens / polarized 3-bets printed huge mix2(+2975)/
    # holdout(+2405) gains vs an over-folding field, but REGRESSED the WEAK field
    # (-1468, bust +7%): vs weak/passive/sticky tables, the extra open width just
    # BUILDS pots we then misplay (they call instead of folding), and vs aggressive
    # tables wider steals/3bets get punished. So we APPLY the extra gen7 width ONLY
    # when the table read is FOLDY or REGULAR (the over-folders the steal engine
    # exploits), and TIGHTEN BACK toward the disciplined champion vs:
    #   * confirmed PASSIVE / STATION / WEAK tables — low raise_freq AND low
    #     foldiness = sticky callers who do NOT fold to steals, and
    #   * AGGRESSIVE tables — high aggression/raise_freq = villains that fight back.
    # The read uses the always-set TABLE-AVERAGED scalars; below a minimum sample
    # we assume "regular" (the field over-folds on average) but do NOT apply the
    # widest extensions, so an unread weak table can never be over-aggressed early.
    #
    # GEN-10 MERGE: this read-gated `widen` (from gen8_preflop_safe: holdout +5064 /
    # mix2 +1804 / enemies +760 / weak +1157 vs bust_cut) is STACKED ONTO gen8_combo's
    # 3-handed widening. The two gates compose CLEANLY and on different axes: `widen`
    # is a READ-based switch (foldy/regular table -> gen7 polarized open/3bet block;
    # else the disciplined champion block), while `three_handed` is a HANDEDNESS-based
    # mild fixed nudge (-0.030 open / -0.025|-0.020 3bet|call) applied INSIDE whichever
    # block is active. So a 3-handed FOLDY table gets gen7's wider thresholds AND the
    # 3-handed nudge on top; a 3-handed PASSIVE/STICKY table keeps the disciplined
    # champion thresholds but still gets the mild 3-handed nudge (its proven, bust-safe
    # gain). Full-ring keeps both gates; the cold-4bet / 4-bet stack-off discipline is
    # bit-for-bit unchanged, so a wider 3-bet that gets 4-bet still folds out.
    aggressive_table = (c.aggression > 0.45) or (c.raise_freq > 0.22)
    passive_sticky = (c.raise_freq < 0.11) and (c.foldiness < 0.34)
    foldy_table = (c.foldiness > 0.40) and (c.raise_freq < 0.16)
    # confidence: only trust a non-default read once we've seen enough table action.
    read_confident = c.samples >= 10
    # Apply the gen7 EXTRA width only vs a foldy/regular table that we are NOT
    # reading as passive/sticky/weak or aggressive. Unread (low-sample) tables get
    # the SAFE champion behaviour by default (widen=False) to protect the weak field.
    widen = read_confident and (not passive_sticky) and (not aggressive_table)

    # ---- GEN-16 FIELD-TYPE-ADAPTIVE TABLE OVERLAY (the Pareto-wall breaker) ----
    # `c.table_foldy` in [-1,+1] is the pooled table-type read (0 when unsure ->
    # gen-13 default). A confidently FOLDY/TIGHT table (over-folds to steals)
    # wants WIDER opens (the brief's ~0.47 vs the 0.49 base = a -0.02 open shift)
    # and slightly more steal/3bet pressure; a confidently LOOSE/CALLING table
    # wants the current 0.49 opens (NO loosening — wider opens just build marginal
    # pots vs callers) and to lean on value. INTERPOLATED (scaled by table_foldy),
    # NOT a hard switch; clamped so a calling table only TIGHTENS opens slightly
    # (we never open WORSE than ~+0.01 above base vs a station table). This is a
    # TABLE-level layer that composes on top of the per-villain `widen` gate above.
    tf = c.table_foldy
    if tf > 0.0:
        # foldy/tight table: relax open threshold (wider), up to -0.02 at full conf.
        table_open_adj = -0.040 * tf
        # slightly more 3-bet / light-3bet pressure vs over-folders (small, capped).
        table_3bet_adj = -0.015 * tf
    else:
        # loose/calling table: keep/slightly TIGHTEN opens (cap the tighten at
        # +0.012 so we never become a nit) and add NO 3-bet pressure (value-lean).
        table_open_adj = min(0.012, -0.012 * tf)
        table_3bet_adj = 0.0

    # ---- unopened / limped pot: small-ball steal engine (gen7 width, gated) ----
    if not facing_raise:
        if widen:
            # GEN-7 wider, position-aware, read-gated open (the +EV steal engine vs
            # the over-folding field). Slightly wider base + late-position widening +
            # a stronger foldiness term; HOLD vs aggression.
            open_th = 0.500 + 0.015 * c.players_behind
            if c.players_behind <= 2:
                open_th -= 0.018 * (3 - c.players_behind)
            open_th -= 0.055 * (c.foldiness - 0.30)
            open_th += 0.05 * max(0.0, c.aggression - 0.35)
            # GEN-7 sizing: 2.2bb late/HU (cheaper steal), 2.5bb from earlier seats.
            open_bb = 2.2 if c.players_behind <= 2 else 2.5
            hu_cap = 0.435
        else:
            # CHAMPION (gen6_combo) open: vs a passive/sticky/weak or aggressive
            # table the extra width just builds pots we misplay or gets punished, so
            # fall back to the disciplined small-ball thresholds and 2.5bb sizing.
            open_th = PREFLOP_OPEN_TH_BASE + 0.016 * c.players_behind
            open_th -= 0.04 * (c.foldiness - 0.30)
            open_th += 0.04 * max(0.0, c.aggression - 0.35)
            open_bb = 2.5
            hu_cap = 0.455

        # GEN-7/gen8_combo: 3-handed steal a bit wider (short table, blinds bite
        # more, the field over-folds to opens at 77%). MILD and value-weighted — a
        # fixed 0.03 widening, NOT the HU near-any-2 overlay (which busted 3-handed).
        # Composes with `widen` (applied inside whichever block is active above).
        if c.three_handed:
            open_th -= 0.030

        # GEN-16: field-type-adaptive open shift (foldy table -> wider, ~0.47;
        # calling table -> keep/slightly tighten). Applied INSIDE both the widen and
        # champion branches so the steal engine adapts regardless of the villain gate.
        open_th += table_open_adj

        # GEN-44 ISOLATE A COVERED SHORTIE (low-variance, signed by the stack vector):
        # when we cover a clearly-short opp, pressure is cheap (max loss to him = his
        # short stack) and a table-collapsing KO has structural value -> widen the open
        # a touch to put him at risk. NOT when a leader covers us (then we don't want
        # to open up extra variance — caution dominates). Even stacks -> flag False ->
        # this is a no-op (byte-identical to gen-33).
        if c.cover_short and not c.leader_covers_me:
            open_th -= SD_ISO_OPEN_ADJ

        heads_up_sb = (c.n == 2 or c.players_behind <= 1)
        if heads_up_sb:
            open_th = min(open_th, hu_cap)

        if strength >= open_th:
            limpers = c.n_limpers
            open_to = int(open_bb * BIG_BLIND) + limpers * BIG_BLIND
            return _aggressive_to(c, max(open_to, c.min_raise_to))
        if c.can_check:
            return {"action": "check"}
        if heads_up_sb and c.owed <= BIG_BLIND:
            return {"action": "call"}
        if (c.n_limpers >= 1 and c.players_behind <= 1 and c.owed <= BIG_BLIND
                and (is_pair or suited) and strength >= 0.46):
            return {"action": "call"}
        return _fold()

    # ---- facing a raise ----
    req = c.owed / (c.pot + c.owed) if (c.pot + c.owed) > 0 else 1.0
    rel = (c.my_seat - c.button) % c.n
    in_blinds = rel in (1, 2)
    in_position = c.players_behind == 0

    # ---- facing a 4-bet+ (or a 3-bet of our open) ----
    if c.preflop_raises >= 2:
        is_3bet_vs_our_open = (c.preflop_raises == 2 and c.my_bet >= 2 * BIG_BLIND)
        if is_3bet_vs_our_open:
            # value 4-bet only the very top; otherwise defend by price but NEVER
            # bloat the pot with dominated hands (risk management).
            fourbet_th = 0.72 if c.aggression > 0.45 else 0.75
            if strength >= fourbet_th:
                return _aggressive(c, 0.80)
            # light 4-bet bluff only vs an aggressive 3-bettor, capped, cheap.
            if (c.aggression > 0.42 and c.owed <= 0.14 * c.my_stack
                    and has_ace and RNG.random() < 0.30):
                return _aggressive(c, 0.80)
            call3_th = 0.58 + 0.30 * max(0.0, req - 0.33)
            if strength >= call3_th and c.owed <= 0.16 * c.my_stack:
                return _check_or_call(c, prefer_call=True)
            # GEN-19: cheap set-mine — DEEP loosens the price cap (implied odds),
            # MID tightens it (poor implied odds shallow). 1.0 across NORMAL.
            if (is_pair or suited) and strength >= 0.50 \
                    and c.owed <= 0.10 * c.spec_price_mult * c.my_stack:
                return _check_or_call(c, prefer_call=True)  # cheap set-mine
            return _fold()
        # ---- true cold 4-bet+ : respect it; jam/flat only the top ----
        jam5_th = 0.70 if c.aggression > 0.45 else 0.76
        if strength >= jam5_th:
            return _aggressive(c, 0.9)
        if (in_position and is_pair and strength >= 0.55
                and c.owed <= 0.08 * c.spec_price_mult * c.my_stack):
            return _check_or_call(c, prefer_call=True)
        return _fold()

    # ---- facing a single raise: 3-bet / call / fold (gen7 polarization, GATED) --
    # GEN-10: when `widen` (foldy/regular table, confidently read), use gen7's MORE
    # POLARIZED 3-bet (wider value floor + a read-/position-gated light-3bet incl.
    # suited blockers, frequency scaling with the opener's foldiness) and the
    # slightly wider BB defense. Vs a passive/sticky/weak or aggressive table, fall
    # back to the disciplined champion thresholds (no extra light-3bet width, no
    # wider blind defense) — the gen7 widening is exactly what regressed weak. In
    # BOTH branches the gen8_combo 3-handed nudge (-0.025 3bet / -0.020 call) is
    # composed in: the short-table widening is bust-safe (over a wider 3-bet that
    # gets 4-bet still folds out via the UNCHANGED cold-4bet discipline above).
    if widen:
        threebet_th = 0.620          # gen7 wider value-3bet floor
        call_th = 0.575
        # GEN-16: confidently-foldy table -> a touch more 3-bet pressure (steal the
        # opener's give-up). table_3bet_adj is 0 vs calling/unsure tables (value-lean).
        threebet_th += table_3bet_adj
        if in_position:
            call_th -= 0.02
            threebet_th -= 0.02
        # gen8_combo 3-handed nudge composed onto the gen7 polarized floor.
        if c.three_handed:
            threebet_th -= 0.025
            call_th -= 0.020
        if c.aggression > 0.45:
            threebet_th -= 0.05
            call_th -= 0.05
        elif c.aggression < 0.18:
            threebet_th += 0.015
            call_th += 0.03

        # POLARIZED light 3-bet (gen7): IP OR (in blinds vs a foldy opener); the
        # eligible bluff set is any suited (incl. suited Ax/Kx blockers), any ace,
        # or any pocket pair; frequency scales with the opener's foldiness. Kept
        # cheap (<= 11% stack) so a called light 3-bet never traps a marginal pot.
        light_eligible = (suited or has_ace or is_pair)
        light_pos = in_position or (in_blinds and c.foldiness > 0.40)
        if c.foldiness > 0.44:
            light_freq = 0.52
        elif c.foldiness > 0.36:
            light_freq = 0.40
        else:
            light_freq = 0.26
        if c.aggression > 0.45:
            light_freq *= 0.5
        if (light_pos and c.owed <= 0.11 * c.my_stack
                and light_eligible and 0.485 <= strength < threebet_th
                and RNG.random() < light_freq):
            return _aggressive(c, 0.95)

        if strength >= threebet_th:
            return _aggressive(c, 0.95)
        if strength >= call_th and req <= 0.36:
            return _check_or_call(c, prefer_call=True)
        # gen7 WIDER BB / blind defense at the right (cheap) price only.
        if in_blinds and req <= 0.42 and strength >= 0.455:
            return _check_or_call(c, prefer_call=True)
        if in_blinds and req <= 0.34 and strength >= 0.42:
            return _check_or_call(c, prefer_call=True)
        if (c.owed <= 0.05 * c.spec_price_mult * c.my_stack
                and (is_pair or suited) and strength >= 0.46):
            return _check_or_call(c, prefer_call=True)
        return _fold()

    # CHAMPION (gen6_combo + gen8_combo 3-handed) facing-single-raise path — used vs
    # passive/sticky/weak or aggressive tables (and any low-sample / unread table),
    # to avoid building pots vs sticky callers or getting punished by aggression.
    # 3bet thresholds: tuned to ~9-10% 3bet (DIAGNOSIS target), polarized value.
    threebet_th = PREFLOP_3BET_TH_BASE
    call_th = 0.575
    # GEN-16: confidently-foldy table -> a touch more 3-bet pressure (0 vs a
    # calling/unsure table). Composes with the per-villain / position terms below.
    threebet_th += table_3bet_adj
    if in_position:
        call_th -= 0.02
        threebet_th -= 0.01
    # GEN-7: 3-handed defend/3-bet a touch wider (short table; the field over-folds
    # to 3-bets at 70%). MILD: 3-bet ~0.025 wider, flat-defend ~0.02 wider. The
    # cold-4bet / 4-bet discipline above is UNCHANGED, so a wider 3-bet that gets
    # 4-bet still folds out -> no extra stack-off risk.
    if c.three_handed:
        threebet_th -= 0.025
        call_th -= 0.020
    if c.aggression > 0.45:
        threebet_th -= 0.05
        call_th -= 0.05
    elif c.aggression < 0.18:
        threebet_th += 0.02
        call_th += 0.03

    # light/position 3bet vs a foldy opener (small-ball resteal, low cost).
    if (c.foldiness > 0.40 and in_position and c.owed <= 0.10 * c.my_stack
            and (suited or has_ace) and 0.50 <= strength < threebet_th
            and RNG.random() < 0.35):
        return _aggressive(c, 0.95)

    if strength >= threebet_th:
        return _aggressive(c, 0.95)
    if strength >= call_th and req <= 0.36:
        return _check_or_call(c, prefer_call=True)
    if in_blinds and req <= 0.40 and strength >= 0.47:
        return _check_or_call(c, prefer_call=True)
    if in_blinds and req <= 0.34 and strength >= 0.44:
        return _check_or_call(c, prefer_call=True)
    # GEN-19: cheap speculative pair/suited call — DEEP loosens (implied odds),
    # MID tightens (poor implied odds shallow). spec_price_mult==1.0 in NORMAL.
    if (c.owed <= 0.05 * c.spec_price_mult * c.my_stack
            and (is_pair or suited) and strength >= 0.47):
        return _check_or_call(c, prefer_call=True)
    return _fold()


# ---------------------------------------------------------------------------
# Postflop
# ---------------------------------------------------------------------------

def _archetypes(c):
    """Classify the relevant villain. When we have a confident per-villain read
    (enough sampled actions) we use the SHARPENED per-villain scalars and the
    street-aware fold-to-bet signal — more granular and quicker to lock onto a
    type than the old table-averaged shrinkage. Below the confidence floor we fall
    back to the conservative table-averaged scalars. Returns
    (maniac, foldy, station, pot_odds_caller, exploit_conf)."""
    # confidence floor: ~12 observed actions on this specific villain. Below it the
    # table-averaged read is safer (avoids mis-typing a reg off a tiny sample).
    confident = c.v_samples >= 12
    if confident:
        agg, fold, rf, ftb = (c.v_aggression, c.v_foldiness,
                              c.v_raise_freq, c.v_fold_to_bet)
    else:
        agg, fold, rf, ftb = (c.aggression, c.foldiness, c.raise_freq, c.foldiness)

    maniac = rf > 0.35 or (confident and rf > 0.32 and ftb < 0.26)
    # FOLDY: genuinely folds to bets a lot. With a confident read use the
    # street-aware fold-to-bet signal (much sharper than the raw fold share).
    if confident:
        foldy = ftb > 0.46 and rf < 0.16
    else:
        foldy = fold > 0.42 and rf < 0.12
    # STATION: sticky, almost never raises, almost never folds to a bet.
    if confident:
        station = rf < 0.10 and ftb < 0.30
    else:
        station = rf < 0.08 and fold < 0.32
    pot_odds_caller = agg < 0.12 and rf < 0.10

    # mutually-exclusive priority: a confirmed maniac is never foldy/station.
    if maniac:
        foldy = station = pot_odds_caller = False
    elif station or pot_odds_caller:
        foldy = False
    return maniac, foldy, station, pot_odds_caller, confident


def postflop(c, t0):
    # GEN-6 GATE: true HU endgame (exactly two seats alive at the table) runs the
    # aggressive overlay (one-pair value-betting, pot-sized flop c-bets, foldy-turn
    # barrels, small river bluffs) via the non-crashing `_made_category_sh`. Full-ring
    # AND 3-handed fall through to the disciplined champion path below (conservative
    # one-pair policy), unchanged from gen5_onepair_safe.
    if c.hu_endgame:
        return _postflop_short(c, t0)

    flush_draw, straight_draw, strong_sd = _draws(c.hero_str, c.board)
    has_draw = flush_draw or straight_draw
    strong_draw = flush_draw or strong_sd
    category = _made_category(c.hero, c.board)

    maniac, foldy, station, pot_odds_caller, exploit_conf = _archetypes(c)

    if c.owed > 0:
        return _facing_bet(c, t0, has_draw, strong_draw, category,
                           maniac, foldy, station, pot_odds_caller, exploit_conf)
    return _betting(c, t0, has_draw, strong_draw, category,
                    maniac, foldy, station, pot_odds_caller, exploit_conf)


# ---------------------------------------------------------------------------
# CONSERVATIVE ONE-PAIR POLICY (gen5_onepair_safe)
# ---------------------------------------------------------------------------
# wave-1's gen4_onepair_fix activated one-pair value-betting but BUSTED mix2
# (-4362, bust +17.5%) by c-betting pot-ish (0.7) and calling 0.6-pot bets with
# one pair -> built/called big pots vs strong multiway bots and got coolered.
# This version captures the SAME upside (holdout / HU over-folders) but with a
# much tighter, bust-safe envelope:
#   * value ONLY cheaply (<= ONEPAIR_VAL_SIZE of pot, default 1/3),
#   * top-pair flop c-bet only as the preflop aggressor, small,
#   * facing a bet: call only small (<= ONEPAIR_CALL_REQ price) bets; FOLD to
#     anything > ONEPAIR_BIGBET_FRAC of pot, to raises, to check-raises,
#   * a HARD cap: one pair never puts the pot/our committed chips past
#     ONEPAIR_COMMIT_CAP of our effective stack.
# Anything outside the cheap/clearly-+EV envelope reverts to check/fold.
ONEPAIR_VAL_SIZE    = 0.33   # max bet/raise size (frac of pot) for one-pair value
ONEPAIR_CALL_REQ    = 0.255  # max pot-odds price we'll pay with one pair (~<=1/3 pot)
ONEPAIR_BIGBET_FRAC = 0.5    # bet > this frac of pot with one pair facing us => FOLD
ONEPAIR_COMMIT_CAP  = 0.18   # one pair never commits > this frac of eff stack in a spot

# ===========================================================================
# GEN-33  HU-IN-HAND TOP-PAIR VALUE  (rollout-EV leak fix, LEAK 1 / LF1)
# ---------------------------------------------------------------------------
# THE LEAK (cross-validated on q2field AND mix2 by per-decision rollout EV,
# dev/q2research/rollout_leak.md): gen-26 plays made hands — especially TOP PAIR
# (TPTK / overpair, NOT weak/middle pair) — too PASSIVELY when it is genuinely
# HEADS-UP IN THE HAND (exactly one live opponent, c.k == 1) at a table that is
# still full-ring. The bug: the handedness gates (c.short_handed / hu_endgame /
# three_handed) key off n_alive_table, NOT in-hand c.k, so ~37% of effectively-HU
# pots at a full-ring table wrongly get the tight MULTIWAY one-pair policy.
#
# THE FIX (strictly c.k == 1 gated; c.k >= 2 is byte-identical to gen-26 — the
# load-bearing bust lesson; the n_alive_table==2 hu_endgame overlay is separate
# and untouched). NOT vs a polarized raise-of-our-bet / check-raise (those are
# VALUE even HU -> still fold/call-don't-raise) and NOT vs a maniac:
#   (1) FACING a small/medium bet (req <= ~0.45) with TOP PAIR: gen-26 calls-or-
#       FOLDS and never raises -> add a value-RAISE (~half-pot, NOT a jam: jam EV
#       is fold-equity-inflated/exploitable) AND call the cheap bets it over-folds.
#   (2) ACTING FIRST (owed==0) with TOP PAIR: gen-26 checks too often -> value-BET
#       ~1/2-3/4 pot (value + protection vs the sticky barreling field).
#   (3) STRONG made hands (>= HC_TWOPAIR), owed==0, c.k==1: gen-26 over-checks /
#       under-bets -> size UP (>= pot / slight overbet). NB the rollout shows
#       raise_HALF is NEGATIVE for 2pair+ (-259) but raise_pot/over POSITIVE
#       (+311/+197) -> size 2pair+ UP, NOT small.
# ---------------------------------------------------------------------------
# (1) HU value-RAISE of TOP PAIR facing a small/medium bet. Half-pot raise (NOT a
# jam) and capped so a top-pair value-raise NEVER commits the stack (we keep
# ONEPAIR_COMMIT_CAP semantics — if the half-pot raise would over-commit, we fall
# back to a call). Only fires below this price (a bigger bet is too polarized to
# raise one pair into).
ONEPAIR_HU_RAISE_REQ  = 0.45  # only value-RAISE top pair HU when facing <= ~0.82-pot
ONEPAIR_HU_RAISE_SIZE = 0.5   # half-pot value raise (denies equity, stays in control)
ONEPAIR_HU_RAISE_EQ   = 0.55  # min equity (vs the wider HU bet-range) to value-raise
# (1b) HU cheap-CALL of TOP PAIR: gen-26 over-folds the small bets a single
# barreling range fires. Bluff-catch a single bet up to this price with TOP PAIR
# only (still capped by the commitment gate, still folding to raises/check-raises/
# polarized lines). Mirrors the hu_endgame _postflop_short bluff-catch margin.
ONEPAIR_HU_CALL_REQ  = 0.45   # max pot-odds price to bluff-catch a single HU barrel
ONEPAIR_HU_EQ_MARGIN = 0.10   # extra eq over price required to HU bluff-catch
# (3) HU strong-hand (2pair+) value sizing: size UP when genuinely HU at owed==0.
GEN33_HU_STRONG_SIZE      = 1.00   # >= pot base size for 2pair+ HU value
GEN33_HU_STRONG_SIZE_RIVER = 1.05  # slight overbet on the river (sticky field pays)


def _onepair_value_bet(c, size_frac):
    """Build a one-pair value/c-bet capped to ONEPAIR_VAL_SIZE of pot AND to
    ONEPAIR_COMMIT_CAP of the effective stack. If the smallest legal bet would
    breach the stack cap, we check back instead (pot control > thin value)."""
    size = min(size_frac, ONEPAIR_VAL_SIZE)
    bj = _aggressive(c, size)
    if bj.get("action") == "all_in":
        # the minimum legal bet is already a shove relative to stacks -> too big
        # for a one-pair value bet: never stack off one pair. Check back.
        return {"action": "check"}
    bc = _commit_chips_for(c, bj)
    if bc > ONEPAIR_COMMIT_CAP * max(1, c.eff_stack):
        # even the capped bet over-commits (tiny SPR) -> pot control, check back.
        return {"action": "check"}
    return bj


def _onepair_hu_value_bet(c, size_frac):
    """GEN-33: a HU (c.k==1) top-pair value+protection bet sized 1/2-3/4 pot. Unlike
    `_onepair_value_bet` (capped at the tiny ONEPAIR_VAL_SIZE = 0.33-pot thin-value
    size), this allows the bigger protection size the rollout supports HEADS-UP — but
    still respects ONEPAIR_COMMIT_CAP (never stack off one pair): if even the half/
    three-quarter-pot bet would over-commit the stack, downsize to the small one-pair
    value bet, and if THAT over-commits, check back. So a top-pair HU value bet can
    charge the sticky barreling field meaningfully while still never committing the
    stack with one pair (bust-safe). Only ever reached on the strict c.k==1 path."""
    bj = _aggressive(c, size_frac)
    if bj.get("action") == "all_in":
        return _onepair_value_bet(c, ONEPAIR_VAL_SIZE)
    bc = _commit_chips_for(c, bj)
    if bc > ONEPAIR_COMMIT_CAP * max(1, c.eff_stack):
        # the protection size over-commits one pair -> fall back to the tiny capped
        # value bet (which itself checks back if it too over-commits).
        return _onepair_value_bet(c, ONEPAIR_VAL_SIZE)
    return bj


def _onepair_betting(c, eq, category, foldy, sticky, exploit_conf):
    """One-pair policy when we can bet (owed == 0). CONSERVATIVE — capture value
    ONLY cheaply and only when the read or the c-bet spot justifies it; otherwise
    check back for pot control. Returns an action (always handles its hands).

    (a) thin SMALL value (<= 1/3 pot) with TOP PAIR vs CONFIRMED foldy/sticky reads
        only; small flop c-bet with top pair as the PREFLOP AGGRESSOR; check back
        vs unknown / strong reads (pot control).
    (b) middle/weak pair: check (only a tiny blank-river value bet vs a CONFIRMED
        station, where their range is weak and they pay light)."""
    top = (category == HC_TOPPAIR)
    confident = exploit_conf
    cbet_pfr = c.i_aggressed  # we raised preflop -> a small top-pair c-bet is fine
    # GEN-7 (value_vs_weak): a CONFIRMED station (sticky AND confident read) is the
    # weakest, lightest-calling population in the field — it almost never raises and
    # calls one pair down at any size we'll use here. So we extract thin value with
    # one pair a touch wider / on more streets vs THAT read specifically. All sizes
    # stay <= 1/3 pot (capped by _onepair_value_bet) and under the one-pair commit
    # cap, so this adds NO bust risk (a station can't punish a small thin-value bet).
    station_read = confident and sticky

    # ---- TOP PAIR / OVERPAIR ----
    if top:
        # GEN-33 (2) HU-IN-HAND value+protection bet (LEAK 1). STRICTLY c.k == 1: a
        # genuinely heads-up pot even at a full-ring table. gen-26 checks top pair
        # too often here (it only c-bets the flop as PFR and only thin-value-bets
        # turn/river vs a confirmed read), giving the sticky barreling field free
        # equity. Fire a ~1/2-3/4-pot value+protection bet on flop/turn. Sized via
        # _onepair_hu_value_bet so it NEVER commits the stack with one pair (downsizes
        # / checks back under the commit cap). Requires a real edge (>= 0.55), NOT
        # vs a maniac (the caller already gates maniac out before _onepair_betting).
        # c.k >= 2 (true multiway) is byte-identical to gen-26 (the bust lesson).
        if c.k == 1 and c.street in ("flop", "turn") and eq >= ONEPAIR_HU_RAISE_EQ:
            hu_sz = 0.62 if c.street == "turn" else 0.55
            return _onepair_hu_value_bet(c, hu_sz)
        if c.street == "flop":
            # Small flop c-bet ONLY as the preflop aggressor (continuation), OR a
            # thin small value bet vs a CONFIRMED foldy/sticky read. Otherwise check
            # back to keep the pot small (pot control vs unknown / strong reads).
            # HANDEDNESS GATE (WAVE-1 lesson): full-ring multiway vs strong bots is
            # where one-pair aggression busts. So the UNCONDITIONED PFR c-bet only
            # fires short-handed; full-ring (>=4 alive) requires a confirmed
            # foldy/sticky read OR heads-up to bet — else check back (pot control).
            cbet_ok = (cbet_pfr and (c.short_handed or c.k <= 1))
            if cbet_ok or (confident and (foldy or sticky)):
                return _onepair_value_bet(c, ONEPAIR_VALUE_SIZE)
            # GEN-7 PROTECTION (value_vs_weak): on a WET flop (live flush/straight
            # draws), top pair that would otherwise check back is giving weak
            # opponents a free card to outdraw us. Fire a small protection bet
            # heads-up / short-handed to charge their draws (the caller has already
            # gated out maniacs above via the betting routers -> we trap those).
            # Small, capped by _onepair_value_bet, so it stays bust-safe.
            if (c.short_handed or c.k <= 1) and _board_wet(c.board):
                return _onepair_value_bet(c, ONEPAIR_VALUE_SIZE)
            return {"action": "check"}
        # turn / river: thin-SMALL value ONLY vs a confirmed foldy/sticky read with
        # a real edge; check back vs everything else (no pot-building with one pair).
        # Floor is LOWER (0.52) vs a confirmed station (their calling range is far
        # weaker than ours when we hold top pair) AND when 3-handed (the over-folding
        # short table gives up more thin value) — still SMALL, still read-gated,
        # never builds a pot past the one-pair cap. Else the standard 0.55.
        tp_eq_floor = 0.52 if (station_read or c.three_handed) else 0.55
        if confident and (sticky or foldy) and eq >= tp_eq_floor:
            return _onepair_value_bet(c, 0.3)
        return {"action": "check"}

    # ---- MIDDLE / WEAK PAIR: pot control. ----
    # Only a tiny thin value bet vs a CONFIRMED station (weak, light-calling range).
    # Stations don't taper, so a middle/weak pair that's a clear favorite over their
    # capped calling range prints small bets on the TURN as well as the river
    # (value_vs_weak). Everything else checks back.
    if station_read and c.street in ("turn", "river") and eq >= 0.56:
        return _onepair_value_bet(c, 0.28)
    return {"action": "check"}


def _onepair_facing(c, req, eq, category, polarized, maniac, foldy, strong_draw):
    """One-pair policy when facing a bet (owed > 0). CONSERVATIVE — call only
    small/cheap bets at the right price; FOLD to big bets, raises, and check-raises;
    never build/call a pot past the one-pair commit cap. Returns an action, or None
    to defer (genuine combo draws keep their own wider semibluff/draw handling).

    (b) facing a bet: call only small (<= ONEPAIR_CALL_REQ price, ~<= 1/3 pot) bets
        at the right price; FOLD one pair to anything > 0.5 pot, to raises, and to
        check-raises (those are VALUE in this field).
    (c) NEVER let one pair commit more than ONEPAIR_COMMIT_CAP of the stack."""
    # A genuine combo draw (pair + flush / strong-straight draw) is far stronger
    # than a bare pair -> let the generic draw/semibluff logic play it.
    if strong_draw:
        return None

    # ======================================================================
    # GEN-33 (1) HU-IN-HAND TOP-PAIR value-RAISE + cheap-CALL (LEAK 1).
    # STRICTLY c.k == 1 (genuine heads-up pot even at a full-ring table), TOP PAIR
    # (TPTK / overpair, NOT weak/middle pair), flop/turn, NOT vs a polarized
    # raise-of-our-bet / check-raise (those are value even HU), NOT vs a maniac.
    # gen-26 here calls-or-FOLDS and NEVER raises; the rollout (q2field + mix2)
    # shows top pair HU is too strong to play that passively vs a single barreling
    # range. So:
    #   (a) value-RAISE ~half-pot when facing a small/medium bet (req <= ~0.45)
    #       with a real edge — but NEVER a jam (jam EV is fold-equity-inflated /
    #       exploitable) and NEVER one that commits the stack (ONEPAIR_COMMIT_CAP);
    #       if the half-pot raise would over-commit, fall through to the call/fold
    #       logic below (we do not stack off one pair).
    #   (b) cheap-CALL the small single bets gen-26 over-folds (price within
    #       ONEPAIR_HU_CALL_REQ ~ 0.82-pot single bet, sub-commit-cap, eq >=
    #       req + margin) — a single barreling range is far wider than the
    #       value-heavy multiway range the strict fold below was tuned for.
    # c.k >= 2 (true multiway) is byte-identical to gen-26 below (the bust lesson),
    # as are the polarized / maniac / weak-or-middle-pair paths.
    # ======================================================================
    if (c.k == 1 and category == HC_TOPPAIR and not polarized and not maniac
            and c.street in ("flop", "turn")):
        commit_ok = (_commit_chips_for(c, {"action": "call"})
                     <= COMMIT_FRAC * max(1, c.eff_stack))
        # (a) value-RAISE ~half-pot vs a small/medium bet with a real edge.
        if (req <= ONEPAIR_HU_RAISE_REQ and eq >= ONEPAIR_HU_RAISE_EQ and commit_ok):
            rj = _aggressive(c, ONEPAIR_HU_RAISE_SIZE)
            # never jam / never stack off one pair: the half-pot value-RAISE must
            # stay UNDER the commitment-gate threshold (COMMIT_FRAC of eff stack) —
            # i.e. it puts chips in but does NOT enter the "big commitment / stack-
            # off" zone the never-bust gate protects. A jam (_aggressive returned
            # all_in) is rejected outright; an over-COMMIT_FRAC raise falls through
            # to the call. This keeps ONEPAIR_COMMIT_CAP's intent (one pair never
            # stacks off) while allowing the modest half-pot raise the rollout wants.
            if (rj.get("action") == "raise"
                    and _commit_chips_for(c, rj)
                    <= COMMIT_FRAC * max(1, c.eff_stack)):
                return rj
            # raise too big -> bluff-catch-call instead (we already have the edge).
            if eq >= req + ONEPAIR_HU_EQ_MARGIN:
                return _check_or_call(c, prefer_call=True)
        # (b) cheap-CALL the small single bets gen-26 over-folds.
        if (req <= ONEPAIR_HU_CALL_REQ and eq >= req + ONEPAIR_HU_EQ_MARGIN
                and commit_ok):
            return _check_or_call(c, prefer_call=True)

    big_price = c.owed > ONEPAIR_BIGBET_FRAC * c.pot
    over_cap = c.owed > ONEPAIR_COMMIT_CAP * max(1, c.eff_stack)

    # (c) hard cap: a one-pair call that commits a meaningful chunk of stack, OR a
    # bet larger than half pot, is a value-bet in this field -> never call it.
    if big_price or over_cap:
        return {"action": "check"} if c.can_check else _fold()

    # value-polarized raise / check-raise: one pair is a bluff-catcher in a field
    # that does NOT bluff-raise -> fold (the price is already <= 1/2 pot & under cap
    # here, but a raise/check-raise still beats a bare pair far too often).
    if polarized:
        return {"action": "check"} if c.can_check else _fold()

    # vs a MANIAC heads-up the betting range is wide/air-heavy: a bare pair is a fine
    # bluff-catcher for this (already small, sub-cap) price.
    if maniac:
        if eq >= req:
            return _check_or_call(c, prefer_call=True)
        return {"action": "check"} if c.can_check else _fold()

    # MULTIWAY (more than one live opponent): one pair is much weaker -> only continue
    # for the very cheapest price with a clear edge.
    if c.k >= 2:
        if req <= 0.20 and eq >= req + 0.06:
            return _check_or_call(c, prefer_call=True)
        return {"action": "check"} if c.can_check else _fold()

    # Heads-up vs a small/modest bet (<= 1/2 pot, sub-cap): call only at the right
    # price (<= ONEPAIR_CALL_REQ ~ 1/3 pot) with at least break-even equity. Don't
    # over-fold to the field's frequent tiny stabs, but stay disciplined.
    if req <= ONEPAIR_CALL_REQ and eq >= req:
        return _check_or_call(c, prefer_call=True)
    return {"action": "check"} if c.can_check else _fold()


def _facing_bet(c, t0, has_draw, strong_draw, category,
                maniac, foldy, station, pot_odds_caller, exploit_conf=False):
    req = c.owed / (c.pot + c.owed) if (c.pot + c.owed) > 0 else 1.0

    # GEN-7 board-texture danger + strong/weak two-pair read. On a dangerous runout
    # (paired / 3-flush / straighty) the value field's big bets/raises beat a
    # marginal made hand far more often, and a weak (non-top) two pair is itself
    # frequently dominated -> tighten the commitment gate for these hands.
    _pb, _fp, _sp, dangerous = _board_danger(c.board)
    weak_two_pair = (category == HC_TWOPAIR
                     and not _is_top_two_pair(c.hero, c.board))

    # A raise-of-our-bet or a check-raise in this field is heavily VALUE-polarized.
    raised_our_bet = (c.i_aggressed and c.owed > 0)
    polarized = (raised_our_bet or c.checkraised) and not (maniac or foldy)

    if polarized:
        vrange = _hr(_RANGE_VALUE)
    elif maniac:
        # a maniac bets/raises a wide, air-heavy range -> model it wide so we don't
        # over-fold hands that are actually ahead of its betting range.
        vrange = _hr(_RANGE_WIDE)
    elif exploit_conf and (station or pot_odds_caller):
        # a confirmed station/pot-odds-caller almost NEVER bluffs: when it actually
        # bets/raises it is VALUE -> model it tight so we fold our marginal one-pair
        # rather than bluff-catch into a hand that beats us.
        vrange = _hr(_RANGE_VALUE)
    else:
        # default: a value-leaning continuing range for the disciplined field.
        vrange = _hr(_RANGE_VALUE if c.aggression < 0.30 else _RANGE_WIDE)

    # GEN-22: facing a BET/RAISE -> aggressive line. Narrow the perceived range by the
    # villain's actual betting line (preset is the robust fallback). A polarized
    # raise/check-raise already pins a value range, so keep that preset (the line
    # filter would only re-derive it); use the perceived range for the normal bet-faced
    # cases where the fixed preset is crudest.
    _board_e7 = _to_cards(c.board)
    if polarized:
        eq = equity_vs_range(c.hero, _board_e7, vrange, c.k, c.street, t0)
    else:
        eq = _perceived_equity(c, _board_e7, vrange, True, maniac, foldy, station,
                               pot_odds_caller, exploit_conf, t0)
    if eq is None:
        # conservative fallback by price (no equity computed). One pair: only call a
        # genuinely small, sub-cap price; fold otherwise (mirrors the policy below).
        if category in (HC_WEAKPAIR, HC_TOPPAIR) and not strong_draw:
            small = (req <= ONEPAIR_CALL_REQ and not polarized
                     and c.owed <= ONEPAIR_BIGBET_FRAC * c.pot
                     and c.owed <= ONEPAIR_COMMIT_CAP * max(1, c.eff_stack)
                     and c.k <= 1)
            if small:
                return _check_or_call(c, prefer_call=True)
            return {"action": "check"} if c.can_check else _fold()
        if req <= 0.30 and category >= HC_TWOPAIR and not polarized:
            return _check_or_call(c, prefer_call=True)
        return {"action": "check"} if c.can_check else _fold()

    # implied odds discount for genuine draws with stack behind (NOT on the river).
    eff_req = req
    if strong_draw and c.spr > 1.0 and c.street != "river":
        eff_req *= 0.78
    elif has_draw and c.spr > 1.3 and c.street != "river":
        eff_req *= 0.88
    # vs a polarized line, demand a real margin to bluff-catch.
    if polarized and not strong_draw:
        eff_req = max(eff_req, req + POLARIZED_BLUFFCATCH_MARGIN)

    facing_allin = (all(p.get("is_all_in") for p in c.live_opps)
                    and len(c.live_opps) > 0)

    # ============================================================
    # COMMITMENT GATE — the never-bust core.
    # If calling/raising commits a big chunk of stack, require equity above
    # break-even + a safety margin (scaled by category, board danger, and how much
    # is at risk).
    # GEN-7: for a MARGINAL made hand (one pair / weak overpair / weak-or-dangerous
    # two pair) on a DANGEROUS runout vs a non-maniac, the gate engages EARLIER (a
    # lower commit-fraction trigger), so we stop building toward a stack-off before
    # we are pot-committed. Genuine strong hands (sets+, strong two pair on safe
    # boards, nut draws) keep the standard trigger.
    # ============================================================
    call_commit = _commit_chips_for(c, {"action": "call"})
    commit_trigger = COMMIT_FRAC
    marginal_made = (category in (HC_WEAKPAIR, HC_TOPPAIR)
                     or weak_two_pair
                     or (category == HC_TWOPAIR and dangerous))
    if dangerous and marginal_made and not maniac and not strong_draw:
        commit_trigger = 0.22
    call_is_big = call_commit > commit_trigger * max(1, c.eff_stack)
    if call_is_big:
        req_eq = _required_equity_with_margin(c, call_commit, category, strong_draw,
                                              dangerous=dangerous,
                                              weak_two_pair=weak_two_pair)
        # vs a known maniac (weak/wide shoving range) relax the margin somewhat,
        # but still demand a real edge before risking the stack (don't flip stacks).
        if maniac:
            req_eq = min(req_eq, max(req + 0.05, 0.44))
        if eq < req_eq:
            # not enough edge to risk the stack -> fold marginal, but never fold
            # the actual nuts and never fold a near-free check.
            if category >= HC_BOAT:
                return _check_or_call(c, prefer_call=True)
            return {"action": "check"} if c.can_check else _fold()

    # ==========================================================================
    # CONSERVATIVE ONE-PAIR facing-bet routing. We OWN every bare-one-pair (no
    # strong combo draw) facing-bet decision: call ONLY small bets at the right
    # price; FOLD to big bets / raises / check-raises; never build/call a pot past
    # the one-pair commit cap. This is the bust-control core of this variant.
    # ==========================================================================
    if category in (HC_WEAKPAIR, HC_TOPPAIR):
        op = _onepair_facing(c, req, eq, category, polarized, maniac, foldy,
                             strong_draw)
        if op is not None:
            return op

    # ---- value raise (only with genuine value; sized to keep us in control) ----
    raise_th = RAISE_TH
    if station:
        # confirmed sticky station: raise value a touch wider AND bigger (inelastic
        # caller pays any size). This is pure value extraction, no extra bust risk.
        raise_th = RAISE_TH_STATION if exploit_conf else 0.64
    if maniac and c.street == "flop":
        raise_th = 0.78   # let the maniac barrel; don't blow them off air
    elif maniac:
        raise_th = 0.68

    # Only raise for value when we have a real made hand or are clearly ahead.
    can_value_raise = (eq >= raise_th and category >= HC_TWOPAIR) or eq >= 0.80
    # GEN-7: don't BLOAT the pot OOP without the nuts. A non-nut made hand (below a
    # set) that is a weak/dangerous two pair, raised OUT OF POSITION on a dangerous
    # runout vs a value line, just calls — raising builds a pot we get coolered in
    # and stripped of pot control. (In position, or with a set+/strong-safe two
    # pair, we still raise for value.)
    in_position = (c.players_behind == 0)
    if (can_value_raise and category < HC_SET and (weak_two_pair or dangerous)
            and not in_position and not station and not pot_odds_caller
            and eq < 0.82):
        return _check_or_call(c, prefer_call=True)
    if can_value_raise and not facing_allin:
        # pot-control: don't raise to a size that forces a marginal stack-off.
        if maniac and c.street == "flop" and eq < 0.85 and category < HC_SET:
            return _check_or_call(c, prefer_call=True)  # trap, keep pot small
        size = 0.75
        if c.street == "river":
            size = 0.9
        if station:
            # stations are inelastic: a confirmed station pays a BIG value raise.
            # Old code used 0.55 ("don't bloat") — that left value on the table vs
            # the dominant sticky population. Size up when our hand is genuinely big.
            if exploit_conf and category >= HC_TWOPAIR:
                size = 0.85 if c.street == "river" else 0.75
            else:
                size = 0.60
        if pot_odds_caller:
            # keep a callable price but still bigger than the old 0.45 vs a confirmed
            # inelastic caller holding one-pair-heavy ranges.
            size = 0.55 if (exploit_conf and category >= HC_TWOPAIR) else 0.45
        # if the raise itself would commit us past STACKOFF without a monster,
        # cap the size so we keep fold-equity / pot control.
        rj = _aggressive(c, size)
        rc = _commit_chips_for(c, rj)
        if (rc > STACKOFF_FRAC * max(1, c.eff_stack) and category < HC_SET
                and eq < 0.85):
            # downsize to a controlled raise
            return _check_or_call(c, prefer_call=True)
        return rj

    # ---- call by (implied) pot odds ----
    if eq >= eff_req:
        # but cap calling marginal one-pair hands for a LARGE non-committing price:
        # vs the value field, big bets with one pair are usually behind.
        big_price = c.owed > 0.6 * c.pot
        if (big_price and category <= HC_WEAKPAIR and not strong_draw
                and not maniac and c.street in ("turn", "river")):
            # require extra cushion to bluff-catch with a weak pair on a big bet
            if eq < req + 0.08:
                return {"action": "check"} if c.can_check else _fold()
        # GEN-7: a WEAK / dangerous-board two pair facing a BIG turn/river bet or a
        # value-polarized line is frequently dominated (trips, bigger two pair, made
        # straight/flush) in this value field -> don't pay it off without a real
        # cushion. (Strong top-two on a safe board still calls down normally.)
        if (category == HC_TWOPAIR and (weak_two_pair or dangerous)
                and not strong_draw and not maniac
                and c.street in ("turn", "river")):
            big_tp = (c.owed > 0.66 * c.pot) or polarized
            if big_tp and eq < req + 0.10:
                return {"action": "check"} if c.can_check else _fold()
        return _check_or_call(c, prefer_call=True)

    # ---- small-bet defense (anti over-fold) — but only when NOT polarized and
    # cheap, and only with at least some equity / a pair / a draw. Keep it tight:
    # this field rarely bluffs, so we defend modestly, not lavishly. ----
    if (not polarized and not facing_allin and not maniac
            and req <= SMALLBET_DEFENSE_REQ and c.owed < 0.20 * c.my_stack
            and (category >= HC_WEAKPAIR or has_draw)):
        if eq >= (req - 0.04):
            return _check_or_call(c, prefer_call=True)

    # ---- semibluff-raise vs foldy opponents with a real draw (low risk, fold eq) ----
    if (foldy and not facing_allin and c.street != "river" and strong_draw
            and c.owed < 0.25 * c.my_stack):
        rj = _aggressive(c, 0.8)
        if _commit_chips_for(c, rj) <= STACKOFF_FRAC * max(1, c.eff_stack):
            # confirmed foldy villain folds to a raise more often -> press harder.
            if RNG.random() < (0.48 if exploit_conf else 0.35):
                return rj

    return {"action": "check"} if c.can_check else _fold()


def _betting(c, t0, has_draw, strong_draw, category,
             maniac, foldy, station, pot_odds_caller, exploit_conf=False):
    """owed == 0: we can check or bet."""
    if c.live_opps and all(p.get("is_all_in") for p in c.live_opps):
        return {"action": "check"}

    sticky = station or pot_odds_caller   # inelastic callers: value, never bluff

    # value/call ranges depend on opponent type.
    if sticky:
        vrange = _hr(_RANGE_VWIDE)
    elif maniac:
        vrange = _hr(_RANGE_ANY2)
    else:
        vrange = _hr(_RANGE_WIDE)
    # GEN-22: villain has CHECKED to us (owed==0) -> a CAPPED line. For the default
    # (non-sticky / non-maniac) case narrow the perceived range to the medium-down
    # combos they'd check (so our value/bluff equity sees a realistic capped range).
    # For sticky/maniac callers we KEEP the deliberately-wide preset (we WANT to model
    # their loose CALLING range when sizing value), so the perceived filter is skipped.
    _board_e7 = _to_cards(c.board)
    if sticky or maniac:
        eq = equity_vs_range(c.hero, _board_e7, vrange, c.k, c.street, t0)
    else:
        eq = _perceived_equity(c, _board_e7, vrange, False, maniac, foldy, station,
                               pot_odds_caller, exploit_conf, t0)
    if eq is None:
        return {"action": "check"}

    value_th = VALUE_TH
    if sticky:
        # confirmed inelastic caller: extract thinner (their calling range is
        # one-pair-heavy field-wide, ~40% — thin value prints).
        value_th = VALUE_TH_STICKY if exploit_conf else 0.54
    if maniac:
        value_th = VALUE_TH_MANIAC
    # GEN-7: 3-handed, value-bet a touch thinner (ranges are wider short-handed,
    # opponents get sticky once they call). This only thins genuine made-hand value
    # bets (the conservative one-pair routing below still OWNS every one-pair bet and
    # caps its size); two-pair+ value betting thinner adds win% without bust risk.
    # Not applied vs a maniac (we trap, not thin-value-bet into a barreler).
    if c.three_handed and not maniac:
        value_th -= 0.02

    # ==========================================================================
    # CONSERVATIVE ONE-PAIR betting routing (crash-fix activated these hands).
    # Capture value ONLY cheaply: small flop c-bet with top pair as PFR, thin SMALL
    # value vs CONFIRMED foldy/sticky reads; check back vs unknown / strong reads
    # for pot control. Never build a big pot with one pair. Skip vs a maniac (we
    # prefer to check/trap, handled by the generic block) and for combo draws.
    # ==========================================================================
    if category in (HC_WEAKPAIR, HC_TOPPAIR) and not strong_draw and not maniac:
        sticky_read = station or pot_odds_caller
        op = _onepair_betting(c, eq, category, foldy, sticky_read, exploit_conf)
        if op is not None:
            return op

    # ---- value bet ----
    if eq >= value_th:
        if maniac:
            size = 0.85
        elif foldy:
            size = 0.40                # they fold; small denial bet keeps it cheap
        elif sticky:
            # INELASTIC: bet BIG for value vs a confirmed station/pot-odds-caller.
            # They pay any size, so 0.40 (old) left money on the table (W3-01).
            if exploit_conf:
                size = 0.75 if c.street == "river" else 0.70
            else:
                size = 0.45
            # but keep a small bet when our hand is only thin so we don't bloat a
            # marginal one-pair into a stack-off spot.
            if category <= HC_WEAKPAIR or eq < 0.62:
                size = 0.45
            # GEN-7 GEOMETRIC VALUE (value_vs_weak): a confirmed sticky caller with a
            # STRONG made hand (two-pair+) and big equity is the max-value spot in
            # the field — they pay any size and rarely raise/fold, so build the pot
            # toward stacks with a near-pot bet. The commitment gate (COMMIT_FRAC /
            # STACKOFF downsizing below) still protects non-nut two pair from
            # over-committing, so this only fattens the pot when we hold the goods.
            if exploit_conf and category >= HC_TWOPAIR and eq >= 0.78:
                size = 0.95 if c.street == "river" else 0.90
        else:
            size = 0.58
        if c.street == "river" and not (sticky or foldy):
            size = min(size + 0.08, 1.0)
        # GEN-19 DEEP: size genuine NUT value (sets+) a touch BIGGER when stacks are
        # deep — deep opponents pay nut value, and a bigger bet builds toward the
        # bigger pots that deep play creates. Only sets+ (never a marginal hand, so
        # no added bust risk) and never vs a maniac (we trap those). Fades to 0 in
        # the NORMAL band (deep_f == 0). Clamped to a near-pot ceiling.
        if c.deep_f > 0.0 and category >= HC_SET and not maniac:
            size = min(size + DEEP_VALUE_SIZE_BONUS * c.deep_f, 1.0)
        # GEN-26 PERCEIVED-RANGE VALUE SIZING: scale the value-bet size by the
        # ELASTICITY of the villain's perceived CAPPED calling range vs THIS made
        # hand. Genuine value (two pair+), heads-up, non-maniac only -> if their
        # continue range is dominated/one-pair-heavy (inelastic), bet BIGGER for
        # extraction; if it's polarized/strong (combos that beat us continue), bet
        # SMALLER so we don't bloat into a range we're behind. Composes with the
        # sticky/station value logic (the sticky/maniac branches keep their own
        # bespoke geometric sizing; this targets the DEFAULT flat 0.58 path that
        # lacks any elasticity read). Applied BEFORE the commitment gate so the
        # gate still protects non-nut hands.
        if (c.k == 1 and category >= HC_TWOPAIR and not maniac and not sticky):
            try:
                _ourv = eval7.evaluate(list(c.hero) + _board_e7)
                mult = _value_size_mult(c, _board_e7, _ourv, maniac, foldy, station,
                                        pot_odds_caller, exploit_conf)
            except Exception:
                mult = 1.0
            # only UP-scale a genuinely strong value hand (avoid fattening a thin
            # two pair a calling range out-flops); DOWN-scaling always allowed (it
            # only reduces risk into a polarized continue).
            if mult > 1.0 and eq < VALSIZE_MIN_EQ:
                mult = 1.0
            size = max(0.20, min(size * mult, 1.0))
        # GEN-33 (3) HU-IN-HAND STRONG-HAND value sizing (LEAK 1). STRICTLY c.k == 1:
        # the rollout (q2field + mix2) shows gen-26 OVER-CHECKS / UNDER-BETS strong
        # made hands (>= HC_TWOPAIR) when genuinely heads-up at owed==0 — and that for
        # 2pair+ raise_HALF is NEGATIVE while raise_pot / raise_over are POSITIVE
        # (+311 / +197). So size 2pair+ UP, NOT small: floor the size at >= pot (slight
        # overbet on the river vs the sticky paying field). Genuine value only (eq
        # comfortably ahead) so a thin two pair a calling range out-flops is NOT
        # overbet into a crushing range; NOT vs a maniac (we trap). This composes with
        # the elasticity down-scaler above by re-flooring it for genuine strong hands.
        # The commitment gate downsizing below still protects non-nut hands. c.k >= 2
        # (multiway) is byte-identical to gen-26 (untouched).
        if (c.k == 1 and category >= HC_TWOPAIR and not maniac
                and eq >= VALSIZE_MIN_EQ):
            floor = (GEN33_HU_STRONG_SIZE_RIVER if c.street == "river"
                     else GEN33_HU_STRONG_SIZE)
            size = max(size, floor)
            size = min(size, 1.10)   # cap the slight overbet (never blow past ~1.1p)
        # POT CONTROL: with a marginal made hand (one pair) on a wet/multiway spot,
        # prefer a small bet rather than building a pot we can't continue in.
        bj = _aggressive(c, size)
        bc = _commit_chips_for(c, bj)
        if (category <= HC_TOPPAIR and eq < 0.74
                and bc > COMMIT_FRAC * max(1, c.eff_stack)):
            bj = _aggressive(c, min(size, 0.4))
        return bj

    # ---- NEVER bluff or semi-bluff into a confirmed inelastic caller (W3-02). ----
    # Stations call with equal/better, so a bluff burns chips and adds variance.
    if sticky:
        # thin river value only (their range is weak); otherwise check back.
        if c.street == "river" and eq >= (0.53 if exploit_conf else 0.56):
            return _aggressive(c, 0.55 if exploit_conf else 0.4)
        return {"action": "check"}

    # ---- small-ball semi-bluff with a real draw vs non-stations ----
    if strong_draw and c.street != "river":
        if not maniac and RNG.random() < (0.72 if foldy else 0.45):
            return _aggressive(c, 0.5)

    # ---- relentless cheap barreling vs FOLDY opponents (high fold equity, low
    # cost). A confirmed foldy villain folds to bets a lot, so steal small on flop
    # AND turn; rivers stay value-only to avoid spew. ----
    if foldy and not maniac and c.street != "river" and eq < 0.48:
        bluff_freq = FOLDY_BLUFF_FREQ_HU if c.k == 1 else FOLDY_BLUFF_FREQ_MW
        if exploit_conf:
            bluff_freq += 0.10        # we KNOW they fold -> press harder
        if RNG.random() < min(bluff_freq, 0.78):
            return _aggressive(c, FLOP_CBET_SIZE)   # small-ball: cheap, high fold-equity

    # ---- thin river value vs foldy (they sometimes look up small) ----
    if c.street == "river" and eq >= 0.56 and foldy:
        return _aggressive(c, THIN_RIVER_SIZE)

    return {"action": "check"}


# ---------------------------------------------------------------------------
# GEN-6 HU-ENDGAME postflop (aggressive overlay; ported from gen5_hu_aggro, gated
# to n_alive_table == 2). One pair is a real category here (via _made_category_sh),
# so it value-bets, c-bets pot-sized, barrels foldy turns and small-river-bluffs —
# while the commitment gate and the fold-to-big-bet one-pair discipline keep us
# from stacking off light into a strong HU bot's value. At a 2-seat table k==1
# (heads-up); the k>=2 multiway guards below are kept as harmless defensive code.
# ---------------------------------------------------------------------------

def _postflop_short(c, t0):
    """GEN-6 HU-ENDGAME postflop overlay. Ports gen4_full_combo's proven +6.5k-HU
    aggressive policy: value-bet one pair (top pair/overpair), relentless pot-ish
    flop c-bets, barrel turns the villain gives up (read via archetype/fold-to-bet),
    small river bluffs vs foldy — while KEEPING the commitment gate (never stack off
    one pair light into a strong HU bot's value). Uses `_made_category_sh` so one
    pair is classified correctly."""
    flush_draw, straight_draw, strong_sd = _draws(c.hero_str, c.board)
    has_draw = flush_draw or straight_draw
    strong_draw = flush_draw or strong_sd
    category = _made_category_sh(c.hero, c.board)

    maniac, foldy, station, pot_odds_caller, exploit_conf = _archetypes(c)

    if c.owed > 0:
        return _facing_bet_short(c, t0, has_draw, strong_draw, category,
                                 maniac, foldy, station, pot_odds_caller, exploit_conf)
    return _betting_short(c, t0, has_draw, strong_draw, category,
                          maniac, foldy, station, pot_odds_caller, exploit_conf)


def _facing_bet_short(c, t0, has_draw, strong_draw, category,
                      maniac, foldy, station, pot_odds_caller, exploit_conf=False):
    req = c.owed / (c.pot + c.owed) if (c.pot + c.owed) > 0 else 1.0

    raised_our_bet = (c.i_aggressed and c.owed > 0)
    polarized = (raised_our_bet or c.checkraised) and not (maniac or foldy)

    if polarized:
        vrange = _hr(_RANGE_VALUE)
    elif maniac:
        vrange = _hr(_RANGE_WIDE)
    elif exploit_conf and (station or pot_odds_caller):
        vrange = _hr(_RANGE_VALUE)
    else:
        vrange = _hr(_RANGE_VALUE if c.aggression < 0.30 else _RANGE_WIDE)

    # GEN-22: HU endgame facing a bet -> aggressive line; narrow by the line (preset
    # fallback). Keep the preset for polarized raises (already a pinned value range).
    _board_e7 = _to_cards(c.board)
    if polarized:
        eq = equity_vs_range(c.hero, _board_e7, vrange, c.k, c.street, t0)
    else:
        eq = _perceived_equity(c, _board_e7, vrange, True, maniac, foldy, station,
                               pot_odds_caller, exploit_conf, t0)
    if eq is None:
        if req <= 0.30 and category >= HC_TOPPAIR and not polarized:
            return _check_or_call(c, prefer_call=True)
        return {"action": "check"} if c.can_check else _fold()

    eff_req = req
    if strong_draw and c.spr > 1.0 and c.street != "river":
        eff_req *= 0.78
    elif has_draw and c.spr > 1.3 and c.street != "river":
        eff_req *= 0.88
    if polarized and not strong_draw:
        eff_req = max(eff_req, req + 0.14)

    facing_allin = (all(p.get("is_all_in") for p in c.live_opps)
                    and len(c.live_opps) > 0)

    # MULTIWAY ONE-PAIR HARD GUARD: defensive (at a 2-seat table k==1, so this is a
    # no-op heads-up). If a bare one pair ever faces 2+ live opps in this value-heavy
    # field, revert to disciplined behavior (call only a cheap <=⅓-pot stab; fold to
    # anything bigger; never raise/stack off). Heads-up (k==1) skips this.
    if (c.k >= 2 and category in (HC_WEAKPAIR, HC_TOPPAIR) and not strong_draw
            and not maniac):
        if c.owed <= 0:
            return {"action": "check"}
        if req <= 0.20 and c.owed < 0.10 * c.my_stack:
            return _check_or_call(c, prefer_call=True)
        return {"action": "check"} if c.can_check else _fold()

    # ============================================================
    # COMMITMENT GATE — KEEP even heads-up: never stack off one pair light into a
    # strong HU bot's value. A strong opponent's raises ARE value -> fold to big bets/raises.
    # ============================================================
    call_commit = _commit_chips_for(c, {"action": "call"})
    call_is_big = call_commit > COMMIT_FRAC * max(1, c.eff_stack)
    if call_is_big:
        req_eq = _required_equity_with_margin(c, call_commit, category, strong_draw)
        if maniac:
            req_eq = min(req_eq, max(req + 0.05, 0.44))
        if eq < req_eq:
            if category >= HC_BOAT:
                return _check_or_call(c, prefer_call=True)
            return {"action": "check"} if c.can_check else _fold()

    # ---- value raise (genuine value only; one pair NEVER value-raises this field) ----
    raise_th = 0.70
    if station:
        raise_th = 0.62 if exploit_conf else 0.64
    if maniac and c.street == "flop":
        raise_th = 0.78
    elif maniac:
        raise_th = 0.68

    # NEVER value-raise a bare one pair (never stack off light); one pair just calls,
    # capped by the gate / fold-to-big-bet discipline below.
    can_value_raise = (eq >= raise_th and category >= HC_TWOPAIR) or (
        eq >= 0.80 and category >= HC_TWOPAIR)
    if can_value_raise and not facing_allin:
        if maniac and c.street == "flop" and eq < 0.85 and category < HC_SET:
            return _check_or_call(c, prefer_call=True)
        size = 0.75
        if c.street == "river":
            size = 0.9
        if station:
            if exploit_conf and category >= HC_TWOPAIR:
                size = 0.85 if c.street == "river" else 0.75
            else:
                size = 0.60
        if pot_odds_caller:
            size = 0.55 if (exploit_conf and category >= HC_TWOPAIR) else 0.45
        rj = _aggressive(c, size)
        rc = _commit_chips_for(c, rj)
        if (rc > STACKOFF_FRAC * max(1, c.eff_stack) and category < HC_SET
                and eq < 0.85):
            return _check_or_call(c, prefer_call=True)
        return rj

    # ---- call by (implied) pot odds, with ONE-PAIR fold-to-big-bet discipline ----
    if eq >= eff_req:
        if (category <= HC_TOPPAIR and category >= HC_WEAKPAIR and not strong_draw
                and not maniac):
            # fold one pair to a genuinely BIG bet / raise rather than pay off value.
            big_price = c.owed > 0.66 * c.pot
            if big_price and eq < req + 0.10:
                return {"action": "check"} if c.can_check else _fold()
            if (category == HC_WEAKPAIR and c.owed > 0.5 * c.pot
                    and c.street in ("turn", "river") and eq < req + 0.06):
                return {"action": "check"} if c.can_check else _fold()
        return _check_or_call(c, prefer_call=True)

    # ---- small-bet defense (anti over-fold), tight: this field rarely bluffs ----
    if (not polarized and not facing_allin and not maniac
            and req <= 0.36 and c.owed < 0.20 * c.my_stack
            and (category >= HC_WEAKPAIR or has_draw)):
        if eq >= (req - 0.04):
            return _check_or_call(c, prefer_call=True)

    # ---- semibluff-raise vs foldy with a real draw (low risk, fold equity) ----
    if (foldy and not facing_allin and c.street != "river" and strong_draw
            and c.owed < 0.25 * c.my_stack):
        rj = _aggressive(c, 0.8)
        if _commit_chips_for(c, rj) <= STACKOFF_FRAC * max(1, c.eff_stack):
            if RNG.random() < (0.52 if exploit_conf else 0.40):
                return rj

    return {"action": "check"} if c.can_check else _fold()


def _betting_short(c, t0, has_draw, strong_draw, category,
                   maniac, foldy, station, pot_odds_caller, exploit_conf=False):
    """owed == 0 HU endgame: c-bet/value-bet/barrel/bluff (aggressive overlay)."""
    if c.live_opps and all(p.get("is_all_in") for p in c.live_opps):
        return {"action": "check"}

    sticky = station or pot_odds_caller   # inelastic callers: value, never bluff

    if sticky:
        vrange = _hr(_RANGE_VWIDE)
    elif maniac:
        vrange = _hr(_RANGE_ANY2)
    else:
        vrange = _hr(_RANGE_WIDE)
    # GEN-22: HU endgame, villain checked to us (capped). Narrow by line for the
    # default case; KEEP the wide preset for sticky/maniac (we model their loose
    # CALLING range when sizing value), as in the full-ring _betting path.
    _board_e7 = _to_cards(c.board)
    if sticky or maniac:
        eq = equity_vs_range(c.hero, _board_e7, vrange, c.k, c.street, t0)
    else:
        eq = _perceived_equity(c, _board_e7, vrange, False, maniac, foldy, station,
                               pot_odds_caller, exploit_conf, t0)
    if eq is None:
        return {"action": "check"}

    one_pair = (category in (HC_WEAKPAIR, HC_TOPPAIR))
    heads_up = (c.k == 1)

    # MULTIWAY DISCIPLINE (defensive; no-op at a 2-seat table where k==1): if 3-handed
    # (k>=2) ever reached, a bare non-strong one pair just checks back for pot control.
    # Heads-up, one pair value-bets (the +EV engine vs over-folders).
    if (one_pair and category < HC_TWOPAIR and not heads_up and eq < 0.74
            and not (sticky and exploit_conf)):
        return {"action": "check"}

    value_th = 0.60
    if sticky:
        value_th = 0.52 if exploit_conf else 0.54
    if maniac:
        value_th = 0.64

    # ---- value bet ----
    if eq >= value_th:
        if maniac:
            size = 0.85
        elif foldy:
            size = 0.40
        elif sticky:
            if exploit_conf:
                size = 0.75 if c.street == "river" else 0.70
            else:
                size = 0.45
            if category <= HC_WEAKPAIR or eq < 0.62:
                size = 0.45
        else:
            size = 0.58
        if c.street == "river" and not (sticky or foldy):
            size = min(size + 0.08, 1.0)
        # THIN-SMALL VALUE with one pair: good vs the wide over-folding field, but a
        # SMALL-bet value hand, not a pot-builder (folds only 13% to tiny <=40% bets).
        if one_pair and category < HC_TWOPAIR and eq < 0.74:
            size = min(size, 0.40 if c.street != "river" else 0.45)
        # GEN-19 DEEP: size genuine NUT value (sets+) a touch bigger when deep (the
        # HU endgame can be very deep when the leader busts the table). Only sets+,
        # never vs a maniac; fades to 0 in the NORMAL band.
        if c.deep_f > 0.0 and category >= HC_SET and not maniac:
            size = min(size + DEEP_VALUE_SIZE_BONUS * c.deep_f, 1.0)
        # GEN-26 PERCEIVED-RANGE VALUE SIZING (HU endgame): same elasticity scaling
        # as the full-ring _betting value block — genuine value (two pair+),
        # non-maniac, non-sticky (sticky keeps its bespoke sizing). Bet bigger into
        # a dominated/inelastic capped calling range, smaller into a polarized
        # continue. Before the commitment gate.
        if (c.k == 1 and category >= HC_TWOPAIR and not maniac and not sticky):
            try:
                _ourv = eval7.evaluate(list(c.hero) + _board_e7)
                mult = _value_size_mult(c, _board_e7, _ourv, maniac, foldy, station,
                                        pot_odds_caller, exploit_conf)
            except Exception:
                mult = 1.0
            if mult > 1.0 and eq < VALSIZE_MIN_EQ:
                mult = 1.0
            size = max(0.20, min(size * mult, 1.0))
        bj = _aggressive(c, size)
        bc = _commit_chips_for(c, bj)
        if (category <= HC_TOPPAIR and eq < 0.74
                and bc > COMMIT_FRAC * max(1, c.eff_stack)):
            bj = _aggressive(c, min(size, 0.4))
        return bj

    # ---- NEVER bluff into a confirmed inelastic caller; thin river value only ----
    if sticky:
        if c.street == "river" and eq >= (0.53 if exploit_conf else 0.56):
            return _aggressive(c, 0.55 if exploit_conf else 0.4)
        return {"action": "check"}

    # ---- small-ball semi-bluff with a real draw vs non-stations ----
    if strong_draw and c.street != "river":
        if not maniac and RNG.random() < (0.74 if foldy else 0.48):
            return _aggressive(c, 0.55)

    # ---- POT-SIZED flop c-bet vs the over-folding field (fold-equity cliff): a
    # pot-sized bet folds 67% vs 44% for the old 0.42-pot dead-zone bet. Bluff BIGGER
    # once on the flop, then SHUT DOWN the turn unless the villain is confirmed foldy
    # (don't double-barrel into the sticky 41% who call the flop = the bust mechanism).
    if not maniac and eq < 0.46 and c.owed == 0:
        is_flop = (c.street == "flop")
        if is_flop:
            if c.k == 1:
                cbet_freq = 0.60
                if foldy:
                    cbet_freq += (0.14 if exploit_conf else 0.07)
                size = 0.85
            else:
                # 3-handed: far less / smaller (more callers = bigger pots = bust risk).
                cbet_freq = 0.18 if foldy else 0.08
                size = 0.50
            if RNG.random() < min(cbet_freq, 0.80):
                bj = _aggressive(c, size)
                if _commit_chips_for(c, bj) <= COMMIT_FRAC * max(1, c.eff_stack):
                    return bj
                return _aggressive(c, 0.45)
        elif c.street == "turn" and c.k == 1 and (foldy or eq >= 0.40):
            # HEADS-UP turn barrel: fire when the villain is confirmed foldy (gives up
            # turns after a flop c-bet) OR we hold real equity. Keep it one-and-done.
            tfreq = (0.50 if exploit_conf else 0.32) if foldy else 0.22
            if RNG.random() < tfreq:
                bj = _aggressive(c, 0.55)
                if _commit_chips_for(c, bj) <= COMMIT_FRAC * max(1, c.eff_stack):
                    return bj

    # ---- small river bluffs vs foldy (a foldy opponent folds river NO_PAIR to any bet >5% pot).
    # Heads-up only, small, vs a foldy read so we never spew into a station/multiway. ----
    if c.street == "river" and foldy and not maniac:
        if eq >= 0.56:
            return _aggressive(c, 0.4)
        if eq < 0.28 and c.k == 1:
            rfreq = 0.44 if exploit_conf else 0.26
            if RNG.random() < rfreq:
                bj = _aggressive(c, 0.4)
                if _commit_chips_for(c, bj) <= COMMIT_FRAC * max(1, c.eff_stack):
                    return bj

    return {"action": "check"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _safe_default(state):
    try:
        if state.get("can_check") or int(state.get("amount_owed", 0)) == 0:
            return {"action": "check"}
    except Exception:
        pass
    return {"action": "fold"}


def _warmup():
    try:
        hero = _to_cards(["As", "Kd"])
        board = _to_cards(["7c", "2d", "Ts"])
        vr = _hr(_RANGE_VALUE)
        eval7.py_hand_vs_range_monte_carlo(hero, vr, board, 1500)
        _equity_multiway(hero, board, vr, 2, 150, _now())
        _made_category(hero, ["7c", "2d", "Ts"])
    except Exception:
        pass
    return {"action": "check"}


def decide(state: dict) -> dict:
    t0 = _now()
    try:
        if not isinstance(state, dict):
            return {"action": "fold"}
        if state.get("type") == "warmup":
            return _warmup()

        c = parse(state)

        if len(c.hero) < 2:
            return _safe_default(state)
        if c.k == 0:
            return {"action": "check"} if c.can_check else {"action": "fold"}

        if c.street == "preflop":
            action = preflop(c, t0)
        else:
            action = postflop(c, t0)

        if action.get("action") == "raise":
            amt = int(action.get("amount", c.min_raise_to))
            if amt < c.min_raise_to:
                amt = c.min_raise_to
            if amt >= c.max_total:
                return {"action": "all_in"}
            action = {"action": "raise", "amount": amt}
        return action
    except Exception:
        return _safe_default(state)
