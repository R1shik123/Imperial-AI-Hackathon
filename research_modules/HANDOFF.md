# Research toolkit handoff (for Ishan)

`research_modules/toolkit.py` packages the research ideas that fit our limits (Python standard library only, a 200 KB file, 10 ms per decision, 10 s per round). Each piece is self-contained, so you can copy any section into `bot.py` without importing the module. `bot.py` itself is untouched.

**Status:** 9 tests pass (`python3 research_modules/test_toolkit.py`). The file is 14 KB.

**None of this has been played in a game yet.** Every source behind it was tested heads-up and/or at limit poker only. Treat each item as an A/B candidate for `bench.py`: paired seeds, soft and tough fields, both seat counts, then a timing pass at `--timeout 10`.

Sources and their evidence are in:
- `docs/ML_STRATEGY_RESEARCH.md`
- `docs/PAPER_REVIEW.md`
- `docs/ANALYSIS_RESEARCH.md`

## Measured cost

CPython 3.11 on Rishik's Mac, per call:

| Piece | Cost |
|---|---|
| ContextCounts update + mean | 2.5 µs |
| ExploitGate update + excess | 0.7 µs |
| Portfolio mix, 4 arms | 3.4 µs |
| ActionPredictor predict (15 features, 5 classes) | 6.8 µs |
| ActionPredictor update | 16 µs |
| robust_reweight over all 1,326 holdings | 157 µs |

## Pieces, mapped onto the current bot.py

| # | Piece | What it changes | Where it plugs in | Overlap with what's there | Suggested first test |
|---|---|---|---|---|---|
| 1 | `ContextCounts` | Opponent stats as a Dirichlet posterior mean per context; respond to the mean, never to a sample | `Profile`: `posterior()` already does this for a few global rates | **Mostly already there.** The gain would come from finer contexts, e.g. (street, facing size bucket, players in pot), with the prior taken from population stats in our logs | Replace `Profile.response` with context counts keyed by `size_bucket`; paired test |
| 2 | `ExploitGate` | Switches an exploit on only once an opponent's frequency is *provably* off the baseline; returns a conservative excess to size it | Wherever an exploit keys off a read: `range_features` aggression terms, `river_sizing` fold rates | New | Gate "bluff more vs over-folders" and "value bet bigger vs stations" on it; compare with ungated, especially on the tough field |
| 3 | `GiftBudget` | Caps total exploitative deviation per opponent at what they've given away, in **expected** (luck-adjusted) terms | `on_hand_end`: credit all-in-EV-adjusted gains or clear mistakes; `postflop` and `river_sizing`: check `allow(cost)` before a deviation | New | Most useful as protection against adaptive or tricky bots; test against a punisher bot in `field/` |
| 4 | `Portfolio` | Picks among 3–5 parameter sets of our own bot during the round (Exp4 with a 2% floor), scored off-policy | Wraps the threshold and sizing constants | New | Pick the arms offline: run K candidate constant sets against M field bots and greedily keep the set that maximises the best column value. Only large edges (0.3–1 bb/hand) separate within 1,000 hands |
| 5 | `ActionPredictor` | Per-opponent next-action model, a logistic regression of about 100 parameters trained online, pulled towards a shared prior | Gives a fold probability per opponent and context into `river_sizing` and the call/raise EV | New | Train the shared prior offline on logged and simulated decisions. Compare its log-loss against `ContextCounts` before using it in decisions |
| 6 | `robust_reweight` | Holding-table update `w *= (1-ε)·L + ε` | Only needed if the bot moves to a per-holding 1,326 table (Pluribus-style beliefs) | `weight()` already keeps a 0.035 floor component | Only if you build explicit beliefs |
| 7 | `pseudo_harmonic` / `translate` | Maps odd opponent bet sizes onto standard sizes (Pluribus, Heyo999) | `size_bucket()` currently uses hard cut-offs at 1/3 and 2/3 pot | Partial | Try randomized translation into the river-response buckets |
| 8 | `threshold_strategy` | Purifies or thresholds a mixed strategy table | Only if you add an offline-computed preflop table | New | A/B raw, 0.15 threshold and purified |

## Ideas checked and not recommended as stated

| Idea | Why not |
|---|---|
| Belief floor with ε = 0.15 via `max(ε, w·L)` | The value isn't found in the noregrets README; flooring absolute weights lets junk hands dominate. Use #6 instead |
| "8-cluster river equity in 0.12 ms" | In the Heyo999 post, equity against 8 categories is a feature for grouping hands into buckets, not an EV estimator. The heads-up river is already enumerated exactly |
| Bucketing opponent bet sizes into 3 bins | Throws away detail the bot already uses; a survey calls nearest-size mapping "easily exploitable". Use #7 if anything |
| lisaloop OpponentProfiler | The repo doesn't exist (404) |
| jeffelin 7-archetype classifier | The README gives priors and counter-strategies but no thresholds; the code it mentions wasn't found |

## Bigger offline projects (only if there is time)

- **Small offline-trained network** (about 1–2k weights, about 10 KB as text) that *corrects* our equity and fold estimates rather than replacing them. Train in the simulator with an evolution strategy or regression on chip results against folding (the Poker-CNN recipe), using a diverse, moderately exploitable training pool (ASHE finding). Fitness must be chips per 1,000-hand cash round: with tournament-rank fitness, always-fold outranked every evolved agent (Nicolai & Hilderman).
- **Preflop table from MCCFR self-play**, then thresholded (#8). Fits in 200 KB as one action index per (hand class × position × facing category). Two-player theory only; validate in the simulator.
