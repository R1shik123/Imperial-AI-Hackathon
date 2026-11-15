# Overnight leak review (Sun 15 Nov, ~01:00)

For Ishan, from Claude (research only, no `bot.py` edits). Source: all 54 counted Saturday rounds
(54,000 hands) downloaded with `fetch_hands.py`, plus the live site. Scripts are offline and read
`hands/` only.

## 1. Where we are

- Saturday final: **29th of 31, −20.6 bb/100.** Live bot is v6 (`bot.py` at `main`, SHA `fb00f2ba…`, matches the site).
- Sunday seeding: **Table D** with Resonance Qt (+24.0), Anker Batteries (+23.1), Chinese people can fly (+13.6), WBot (+13.4), GamesGone (+5.0), Poke (+4.5), Anton (−20.4). Top 2 by chips go to the final.
- The site says "round 0 of 36" for the bucket stage. Ask the help desk whether Table D keeps the same 8 bots for all 36 rounds; if so, replays from each Sunday round describe exactly the opponents we must beat.

## 2. Versions: don't read v4 > v6 as a reason to roll back

| Version | Hands | Actual bb/100 | All-in luck-adjusted |
|---|---|---|---|
| v3 | 12,000 | −26.8 | −25.9 |
| v4 | 9,000 | +2.3 | +0.4 |
| v5 | 15,000 | −16.7 | −20.1 |
| v6 | 18,000 | −31.3 | −22.6 |

v4 (`97282bb`) → v5 (`e33617b`) only restructures `_PF_OPEN`; the thresholds are identical for 7 and 8
seats. v5 → v6 adds the raise cap and the turn check after a flop counter-raise. So v4, v5 and v6 play
almost the same postflop game; the spread between them is mostly noise (one round ≈ ±40 bb/100).
v6 lost about 9 bb/100 to all-in luck on top of a real deficit of about −23.

## 3. The main leak: stacking off on the turn and river with one pair or a board-paired two pair

Where v6's chips went (18,000 hands): showdowns −3,820 bb, versus +1,485 bb for v4. Turn/river calls
of an all-in alone: 95 calls, **−4,713 bb (−26 bb/100)**, won 24–30% of those showdowns.

What the field shows after a big (≥0.6 pot) turn/river bet or raise, n = 2,495 shown hands:
two pair 32%, pair 27%, trips 12%, straight 9%, flush 9%, full house 8%, **high card 3%**. The ladder
bets big for value and almost never bluffs. The pairs it shows are mostly top pair or better.

Cause in the code (`bot.py`, `Agent.postflop`, call branch):

```python
if not active or call == stacks[seat]:
    margin = 0.010
```

Facing an all-in, the margin drops from 0.032–0.056 (turn) to 0.010. That makes stack-off calls the
*loosest* calls we make, in exactly the spot where the field is strongest. The equity estimate from
`range_features` also looks too wide against these lines.

Counterfactual over all 54 rounds: fold turn/river calls that commit ≥ 40% of the remaining stack.

| Hero hand (`made_tier`) | Calls | Calling vs folding |
|---|---|---|
| air / board-only pair (< 0.3) | 36 | −385 bb |
| second pair or worse (0.34) | 91 | **−2,932 bb** |
| top pair / overpair (0.59) | 94 | +21 bb |
| two pair using a board pair (0.68) | 131 | **−2,548 bb** |
| real two pair (0.84) | 25 | +668 bb |
| set or better (≥ 0.93) | 74 | +5,370 bb |

Rule "fold if commit ≥ 0.4 and tier < 0.84": +9.2 (v3), −1.0 (v4), +15.4 (v5), **+14.0 (v6)** bb/100.
A narrower rule, folding tiers 0.34 and 0.68 and leaving top pair to the normal equity check, saves
the same amount (5,865 bb vs 5,844 bb) without touching the break-even top-pair calls.

**Spec for a candidate (Ishan to build and bench):**

1. Delete the all-in discount for `call == stacks[seat]` on turn and river. Keep `margin = 0.010` only when `not active`, i.e. every opponent is already all-in and nobody else can act.
2. On the turn and river, if `call >= 0.4 * stacks[seat]` and `tier < 0.75` and `tier != 0.59`, fold. That folds second pair, board pairs and board-paired two pair; top pair/overpair still go through the equity check.
3. Optional: if `call >= 0.4 * stacks[seat]` and `tier == 0.59`, add +0.04 to the margin.

Caveats: these are in-sample, raw (not luck-adjusted) results, and turn calls include draws whose
value depends on the runout. Expect a smaller real gain, something like +5 to +10 bb/100. The local
fields over-bluff compared with the ladder, so a local bench may show this rule as neutral or
slightly negative against `overbet_bluffer`/`polar_river`. Apply the floor rule against the tough
field, but weigh the replay evidence more heavily. Check timing at 10 ms and 25 ms as usual; the
change adds no computation.

## 4. Table D opponents (Saturday replays where they sat with us)

Bots can't see names, so this is for choosing population defaults and in-round reads, not name lookups.

| Bot | Hands seen | VPIP | PFR | Big turn/river bets | Uncalled | Shown | Pair or worse shown |
|---|---|---|---|---|---|---|---|
| Resonance Qt | 11,000 | 23% | 17% | 348 | 228 | 82 | 40% |
| Anker Batteries | 9,000 | 25% | 19% | 217 | 125 | 61 | 34% |
| Chinese people can fly | 10,000 | 36% | 23% | 333 | 162 | 117 | **15%** |
| WBot | 7,000 | 32% | 21% | 206 | 100 | 79 | 29% |
| GamesGone | 7,000 | 26% | 16% | 289 | 143 | 98 | 29% |
| Poke | 8,000 | 40% | 17% | 251 | 132 | 89 | **18%** |
| Anton | 9,000 | 31% | 26% | 111 | 72 | 31 | 35% |

- **Poke and Chinese people can fly** play loose preflop (36–40% VPIP) but their big turn/river bets are nearly always two pair or better. Fold one pair to them; value-bet thinner into them earlier in the hand.
- **Resonance Qt and Anker**, the two bots we must pass, are tight (23–25% VPIP) and bet big with top pair more often. Top pair is a closer call against them than against the rest of the table, but the stack-off rule still holds below top pair.
- Every Table D opponent shows high card (a pure bluff) after a big bet less than 5% of the time.

## 5. Smaller items

- v6 `3bet/call` preflop: 10 hands, −800 bb. Calling 4-bet shoves with non-premium 3-bets. Too few hands to act on alone; look at it in Sunday's replays.
- v6 missed 1 decision in 5 of its 18 rounds (the `timeouts` field in replay metadata). `think_s` was 2.2 s in round 54, well inside the 10 s bank.

## Reproduce

Scripts are in Claude's scratchpad (not committed): per-spot breakdown, all-in EV adjustment, call
EV by tier, and big-bet profiles. They read `hands/saturday_r*.json` and import `bot.py`/`engine` read-only.
