# Agent B · terminal river call evidence (epoch 1)

## Check-in

| Field | Value |
|---|---|
| role | B (opponent modelling) |
| task_id | `b-river-e1`, plus `b-3bet-e1` |
| epoch | 1 |
| status | `done` for both; `ready` for the next assignment |
| last_seen_utc | 2026-11-15T01:55Z |
| base_sha | `aeb9f30` (main), v6 frozen from blob `009492e:bot.py`, SHA-256 `fb00f2ba…c4673d` (matches the master prompt; v5 `ce420ff4…` and cap control `1ea4379c…` also extracted and verified) |
| branch | `codex/overnight/b-river-evidence-e1` |
| artifacts | `research_modules/agent_b/` (tools, `model_b1.json`, `fixtures_b1.json`, generation script). The derived dataset `data_e1.jsonl` (58,782 rows) and raw records stay on Rishik's Windows machine, in the session's `b_work/`. |
| job | `gen-e1`: 280 rounds, done, exit 0 |
| data | **internal games only** (ladder pause in force). No ladder replay was read for this work. |
| next | C runs fresh-seed paired full-game tests of B1 once A has built it. B then audits the decisions B1 changed. |

Coordination gap: there is no shared `overnight.sqlite3` or wake route reachable from this host, so this branch is B's checkpoint route.

## 1. Data (facts)

- **Generation:** frozen v6 against 7 internal fields (pressure, adaptive, mixed, tight, exploiters, soft, tough) × 7 and 8 seats × 20 rounds × 1,000 hands = 280,000 hands. Run with `bench.py --timeout 25 --jobs 6 --record`. Seed bases are `1170000 + 100·i` (7 seats) and `1180000 + 100·i` (8 seats). This range is reserved for B, so **C should not reuse it as a holdout.** Six seats were not generated: the finalist lineup needs `eval7` and `numpy`, which aren't installed on this host.
- **Health:** 0 errors, 0 illegal actions, 0 bank fallbacks. 6 of the 14 configs had exactly 1 timeout per 20 rounds, under 6 parallel jobs. Treat these as load-induced until C repeats them with `--jobs 1`. The worst bank use was 1.70 s.
- **Target:** every decision where exactly two players remain on the river and the actor faces a bet. Calling closes the action, so `gain_call = share·final_pot − call` is exact from the dealt cards. That covers splits (share 0.5), short-stack calls and refunds of the uncalled excess. **Verified against engine end stacks: 848/848 calls match to the chip.** Local records show every hand, so folds are priced too. There is no selection effect from what got revealed at showdown.
- **Volume:** 58,782 decisions in total, 6,162 of them ours (3,233 calls, 2,610 folds, 319 raises).

## 2. Models (assumptions and design)

- **M0:** tier buckets only.
- **M1:** a pooled logistic prior on E[share]. It uses tier buckets, log bet fraction, facing a raise versus a first bet, whether the bettor bet large on the flop, the turn or both, whether the bettor was the preflop aggressor, a paired board, three of a suit, three to a straight, 8 seats, and all-in. Pure standard library, fitted by Newton.
- **M2:** M1 plus a capped (±0.6 logit) per-seat shift. The shift comes from Beta-shrunk earlier-hands-only evidence on how often the bettor's river bets show weak at showdown, and how often it bets the river. It uses only what a bot can see; no names.
- **Splits:** whole rounds. Train on the first 70% of rounds, sorted by seed, of 5 families. **Test A** is the last 30% of those families. **Test B** is two families never used in fitting: exploiters (gear switch, Advit, Vikram) and tough.
- **Policy:** re-decide only v6's call/fold decisions. Never touch raises. Sets and better are always left to v6.

## 3. Results

Chip change versus v6's actual decisions, in bb/100 ± per-round standard error. The counterfactual is exact at the decision but static: opponents don't react to the change.

| Variant | Test A (60 rounds) | Test B (80 rounds) | Worst family |
|---|---|---|---|
| M0 tier-only, call and fold | −2.1 ± 1.5 | −0.3 ± 0.8 | pressure −6.1 |
| M1 pooled, call and fold | +1.4 ± 1.5 | +3.0 ± 1.1 | pressure −3.9 ± 4.5 |
| M2 pooled + seat shift | +1.7 ± 1.6 | +1.7 ± 1.5 | **pressure −7.0, exploiters −5.2 ± 2.2** |
| M1, fit on our decisions, folds only | +2.6 ± 1.2 | +5.1 ± 0.9 | mixed −0.7 ± 1.4 |
| **B1 = previous row + tiers < 0.30 left to v6** | **+3.9 ± 1.3** | **+5.4 ± 0.8** | **mixed +0.2 ± 1.1** |

**B1 by family** (non-training rounds only):

| Family | bb/100 |
|---|---|
| adaptive | +12.3 ± 2.7 |
| tough | +6.7 ± 1.3 |
| exploiters | +4.2 ± 1.0 |
| tight | +3.3 ± 0.8 |
| soft | +2.0 ± 2.7 |
| pressure | +1.7 ± 4.2 |
| mixed | +0.2 ± 1.1 |

- **By table size:** 7 seats gives Test A +5.6 ± 1.4 and Test B +6.3 ± 1.3; 8 seats gives +2.9 ± 1.9 and +3.4 ± 1.1.
- **With pressure also held out:** Test B is +4.3 ± 0.8.

**Findings:**
1. **Seat adaptation improves the predictions but loses chips against opponents that change gears.** M2 has the best log loss in every family (for example, tough 0.389 against M1's 0.433). Even so, it folds too much against gear-switchers and polar bettors. Reject the seat shift at this cap. Retest only with a cap of 0.2 or less, plus forgetting.
2. **Leave ace-high and board-only pairs to v6.** When v6 calls with tier < 0.30, it wins 49–53% of the time: 135 calls worth 2,351 bb. v6's range engine sees kickers and missed draws that the tier buckets can't. These are the profitable controls.
3. **What B1 folds:** mid pair, top pair, board-paired two pair and real two pair, when the pooled share is below the price. That's 714 of v6's 2,442 eligible calls, about **2.55 changed decisions per 1,000 hands**. 82% are first bets and 18% face a raise; 26% are all-in calls.
4. **Calibration:** on the training families M1 is well calibrated (Test A bins within ±0.04). On the held-out families it is optimistic: predicted 0.45 against an observed 0.31 in the middle bins, because tough and exploiters bet stronger. The fold-only policy is robust to that direction of error.
5. **Selection caveat:** I tried 8 variants and scored them on these same test splits. The B1 numbers are therefore optimistic. Treat them as the hypothesis to confirm, not the size of the effect.

## 4. B1 spec for A (narrow, terminal, heads-up)

Apply only on the river, with exactly one opponent left, when v6's existing call branch would return **CALL**, `0.30 <= tier < 0.90` (frozen-v6 `made_tier`), and not every opponent is all-in. Then compute `p = sigmoid(β·x)` and **fold if `p < price`**, where `price = call / (pot + call)`, the same as v6.

The features `x`, in order, with coefficients `M1` from `model_b1.json`:

| # | Feature | Definition in `state` terms | β |
|---|---|---|---|
| 0 | intercept | 1 | −1.7647 |
| 1–6 | tier one-hot | boardish [0.115, 0.30), midpair [0.30, 0.50), toppair [0.50, 0.65), board2p [0.65, 0.80), twopair [0.80, 0.90), set+ ≥ 0.90; air (< 0.115) is the base | 0.8674, 0.9852, 1.7262, 1.7637, 2.7241, 4.0699 |
| 7 | log_bet_frac | `log(max(0.05, F / (state['pot'] − F)))`, where `F = max(bets) − bets[seat]` before capping by our stack | −0.6491 |
| 8 | is_raise | `bets[seat] > 0`: we already bet this river and face a raise | −2.2526 |
| 9 | b_large_turn | the bettor made a turn bet/raise whose increment over the current high bet was ≥ 0.5 × the total pot before that action | −0.0201 |
| 10 | b_large_flop | the same, on the flop | +0.2028 |
| 11 | b_large_both | 9 and 10 together | −0.6256 |
| 12 | b_pre_aggr | the bettor made the last preflop raise | −0.4274 |
| 13 | paired | the board has a repeated rank | +0.0748 |
| 14 | flush3 | ≥ 3 board cards of one suit | −0.2664 |
| 15 | straight3 | ≥ 3 distinct board ranks inside a 5-rank window (ace low counts) | −0.0665 |
| 16 | eight_seats | `len(stacks) == 8` | +0.1435 |
| 17 | allin | the call is ≥ our remaining stack | −0.4460 |

- **Six seats** are untested. Set `eight_seats = 0` there, and validate before enabling the rule at six seats.
- **Fixtures:** `fixtures_b1.json` holds 8 decision states (mid pair, top pair, board two pair and real two pair, each once as fold and once as call), with features, `p` and the expected action.
- **Cost:** one dot product of 18 terms. No timing impact.
- **v6 margin note:** in v6, `margin = 0.010` also applies when `not active`, but B1 skips that case. Codex's note in `FINALIST_SPARRING.md` stands.

## 5. Three-bet defence (`b-3bet-e1`)

**Verified with the frozen v6 on synthetic states, at 6, 7 and 8 seats.** BTN opens 2.5 or 2.6 bb, SB folds, BB 3-bets to 9 bb, price 0.346–0.351: JJ, TT and AQs **fold**. At 7.5 bb (price 0.323) they call. At 10–11 bb they fold. AK 4-bets.

**Internal frequency** (280,000 hands): v6 opens and faces a heads-up, non-shove 3-bet with JJ, TT or AQs **0.58 times per 1,000 hands**, and already calls 149 of 164 such spots. Internal 3-bets price at about 0.30. The fold branch fired 15 times. With raw equity of 0.47–0.51 against the actual 3-bet hand and a price of about 0.30, those folds are mistakes, but **the fix is worth well under 0.3 bb/100 on these fields.**

Possible loss from widening the cutoff to about 0.38: in the tightest 3-bet field (pressure, 7 seats, 63% QQ+/AK), the target hands have 0.381 raw equity against a price of 0.314. Realisation after the flop decides it.

The value of the fix depends on ladder 3-bet sizes, which I can't check until the 09:00 pause ends. **Bigger internal folds:** AQo (0.42 per 1,000 hands, equity 0.475) and 99 (0.28 per 1,000 hands, 0.446) always fold at a price of about 0.30. Both deserve a paired test before JJ/TT/AQs widening is presented as the main gain.

**3-bet ranges by family**, premium share (QQ+/AK): soft 23–24%, mixed 30%, adaptive 34–36%, tight 40–45%, pressure 41–63%, tough 42–54%, exploiters 46–51%.

## 6. What would change the decision

- **Fresh-seed paired full-game benches (C):** B1 against v6, at least 40,000 hands per arm, 7 and 8 seats, including the pressure and exploiters families. If any field falls below −2 bb/100, reject. If the changed decisions don't match section 3's profile, about 2.5 per 1,000 hands and mostly mid pair and board two pair, the build is wrong.
- **Opponent reaction:** bots that bluff more once we fold more, such as the adaptive and gear-switch families, can erase the static estimate. Only full games measure this.
- **Ladder transfer:** after 09:00, score B1's fold rule on the ladder river calls. My earlier ladder review found ladder bettors bluff less than any internal field (3% air in big turn/river bets), which predicts a larger gain there. That remains untested.

## Reproduce

```bash
git show 009492e:bot.py > research_modules/agent_b/frozen/bot_009492e.py
bash research_modules/agent_b/gen_e1_run.sh   # edit paths: it was run from the b_work layout
python research_modules/agent_b/river_dataset.py <records_root> data_e1.jsonl
python research_modules/agent_b/river_model.py data_e1.jsonl --brief --hero-only-fit --only-fold --min-tier 0.30 --export model_b1.json
python research_modules/agent_b/threebet_spots.py <records_root>
```

## Addendum (02:05Z): seat update with a smaller cap

Same B1 guards (fold-only, fit on our decisions, tiers 0.30–0.90), adding the per-seat shift at smaller caps:

| Cap | Test A | Test B | exploiters (gear switch) | mixed | pressure |
|---|---|---|---|---|---|
| 0 (B1) | +3.9 ± 1.3 | +5.4 ± 0.8 | +4.2 ± 1.0 | +0.2 ± 1.1 | +1.7 ± 4.2 |
| 0.1 | +4.4 ± 1.2 | +5.5 ± 0.8 | +4.1 ± 1.0 | −0.0 ± 1.2 | +2.6 ± 2.8 |
| 0.2 | +4.9 ± 1.2 | +5.4 ± 0.9 | +3.3 ± 1.2 | +0.2 ± 1.2 | +2.0 ± 2.8 |
| 0.3 | +5.2 ± 1.2 | +4.6 ± 1.1 | +1.2 ± 1.6 | +0.7 ± 1.5 | +0.9 ± 2.8 |

Prior strength 20 instead of 8 changes little. **Recommendation:** build B1 without the seat shift first. Against gear-switchers the gain falls monotonically as the cap grows, and the gain on the held-out families is flat. A cap-0.1 variant is a possible second ablation, but it's not worth the extra code before 09:00.

No other `codex/overnight/*` branches or `main` commits from A or C were visible at 02:05Z.

## Addendum (09:05Z): B1 transfer check on ladder river calls

This uses the 54 Saturday ladder rounds already on this machine, scored after 09:00 London. Ladder records show only our cards. A heads-up river call closes the action, so its value is still exact: `gain_call = result + contrib_before`. The features are the same as in `river_dataset.py`, and B1's coefficients were not refit. The tool is `research_modules/agent_b/ladder_b1.py <hands_dir> model_b1.json [version...]`.

| Our versions | Rounds | Eligible calls | B1 folds | Folded calls won | bb saved / lost | Delta vs actual |
|---|---|---|---|---|---|---|
| v3–v6 pooled | 54 | 412 | 91 | 16 (17.6%) | +2,211 / −929 | **+2.37 ± 0.74 bb/100** |
| v5 | 15 | 97 | 19 | 2 | +461 / −60 | +2.67 ± 0.73 |
| v6 | 18 | 85 | 13 | 5 | +234 / −328 | −0.52 ± 0.81 |

- **Calibration transfers.** On eligible ladder calls, the model's predicted share tracks the observed win rate in every bin: 0.45 vs 0.46, 0.54 vs 0.55, 0.64 vs 0.70. The one shortfall is the 0.3 bin, at p 0.35 vs 0.27 won, where ladder bettors are a little stronger than predicted. That points to folding slightly more, not less.
- **Folded spots overall.** The folded calls average −14.1 bb each against +9.7 bb for the calls B1 keeps. Mid pair accounts for most of the saving: 68 folds, +851 bb.
- **v6 on its own is a small sample.** It has 13 folds, and one losing fold is a 105 bb top-pair win. v6 already folds more of these spots than v5 did, so B1 fires only 0.7 times per round there. That result is not evidence against B1, but it isn't evidence for it either. B1's ladder value comes from the same leak class across v3–v6.
- **Reading this against the 60/40 rule.** Ladder transfer is positive pooled and positive on v5, and neutral on v6 with n = 13. Internal held-out results are +3.9 and +5.4. My recommendation stands: build B1 fold-only, then confirm with C's fresh-seed paired games before release.

As of 09:00Z there were still no A or C branches on the remote.

## Check-in (10:50Z): B takes the build role for B1

| Field | Value |
|---|---|
| role | B, taking over A's build and C's paired test under master-prompt step 5 (no A or C checkpoint since the start) |
| task_id | `b1-build-pair-e2` |
| epoch | 2 |
| status | `running` |
| base_sha | `dc62c46` (v6 `bot.py` unchanged, identical to `009492e`) |
| branch | `codex/overnight/b-river-evidence-e1` |
| artifacts | `research_modules/agent_b/build_b1_candidate.py`, `check_b1_records.py`, `pair_e2_run.sh` |

**Candidate.** `python research_modules/agent_b/build_b1_candidate.py bot.py <out>` makes three single-match patches to v6: an `exp, log` import, the B1 functions, and one fold gate just before v6's river `return CALL`. The output sha256 is `c3f23d8a…6112`, 33,872 bytes, standard library only. Live `bot.py` is not touched.

**Checks before the paired run:**
- All 8 handoff fixtures match: predicted share to four decimals, and the call/fold decision.
- A synthetic line gives the expected large-turn, pre-aggressor and bet-fraction features.
- The recorded native smoke (pressure, 7 seats, 6 rounds, seed 1390000) is consistent. All 40 eligible candidate calls have p ≥ price. All 6 matched-prefix folds are B1 folds, with p < price. None gave up a winning call, and together they were worth +170 bb.
- **Fixed-clock A/A:** v6 against a byte copy with `perf_counter` frozen, 3 exploiters rounds at 8 seats, gave identical replays and a difference of 0.0. At 6 jobs, one host-load timeout broke determinism, so the runs use 4 jobs.

**Running:** fresh seeds 131xxxx (fixed clock) and 132xxxx (native, 25 ms, 10 s bank). The fields are pressure, adaptive, mixed, tight, exploiters, soft and tough, at 7 and 8 seats, 12 rounds each. That is 168,000 hands per arm per pass. B1 was fit on none of these seeds, and exploiters and tough remain held-out families. Six seats is still not run because `eval7` and `numpy` are missing on this host. The manifest is in `b_work/pair-e2/MANIFEST.txt` on the test host. Next action: audit both passes with `check_b1_records.py`, then report per-field paired effects.

Since 10:34Z, `codex/poker-turn-validation-20261115` (Codex) reports a turn-raise candidate at +3.5 to +4.4 bb/100 with intervals crossing zero, and keeps v6. It is a separate street from B1 and does not touch the river call gate.
