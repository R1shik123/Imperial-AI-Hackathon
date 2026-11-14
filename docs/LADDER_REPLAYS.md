# Imperial ladder replay findings

## Current architecture, Saturday rounds 13–39

The first-party v4 build (`547baadf2639`) played rounds 13–21. The v5 build (`ce420ff4555f`) fixed position indexing at six seats and first played round 22. Its first nine rounds were all seven-seat tables, where the position thresholds are identical to v4. The lineups and deals vary between rounds. [Imperial results](https://imperialaihack.com/pokerbots#team)

| Round | Bot | Seats | Chips | bb/100 | Misses |
| --- | --- | ---: | ---: | ---: | ---: |
| 13–21 total | v4 | 6/7 | +4,092 | +2.3 | 2 |
| 22 | v5 | 7 | +5,550 | +27.8 | 0 |
| 23 | v5 | 7 | −6,438 | −32.2 | 0 |
| 24 | v5 | 7 | −4,918 | −24.6 | 0 |
| 25 | v5 | 7 | −6,796 | −34.0 | 0 |
| 26 | v5 | 7 | +1,994 | +10.0 | 0 |
| 27 | v5 | 7 | −10,305 | −51.5 | 1 |
| 28 | v5 | 7 | +8,964 | +44.8 | 0 |
| 29 | v5 | 7 | −3,113 | −15.6 | 0 |
| 30 | v5 | 7 | −6,807 | −34.0 | 0 |
| 31 | v5 | 6 | −4,427 | −22.1 | 0 |
| 32 | v5 | 8 | −5,064 | −25.3 | 0 |
| 33 | v5 | 8 | −8,212 | −41.1 | 0 |
| 34 | v5 | 8 | −2,829 | −14.1 | 0 |
| 35 | v5 | 8 | −682 | −3.4 | 0 |
| 36 | v5 | 8 | −7,043 | −35.2 | 0 |
| 22–36 total | v5 | 6–8 | −50,126 | −16.7 | 1 |
| 37 | v6 | 8 | +8,625 | +43.1 | 0 |
| 38 | v6 | 8 | +4,665 | +23.3 | 0 |
| 39 | v6 | 8 | −6,815 | −34.1 | 1 |

Round 39 lost 100 BB each in hands 503, 504 and 798. Hand 504 called three streets with kings and a queen kicker, including a 70.5 BB river call at a 35% price. Hand 798 called a turn shove for 80.65 BB at a 39% price with about 5% equity against the shown cards. The expensive terminal river calls together lost 68.9 BB at the decision, while five cheaper calls earned 75.7 BB. There were also strong winners. In hand 401 the turn raise with a flush won 102.5 BB. In round 38, calling 89.7 BB on the turn with an ace-high flush earned 101.5 BB. [Replay review workflow](REPLAY_WORKFLOW.md)

### What drove the losses

- **The biggest repeatable concern is postflop range calibration.** In round 23, hands 400 and 867 called over 97 BB against flop wagers above 13 times the prior pot. Against the actual shown opponents, the calls had about 28% and 23% showdown share and required about 48%. Round 24 hand 821 called 97.5 BB with two overcards and no heart on a three-heart board with two opponents. Actual showdown share against the two revealed hands was zero. Round 25 hand 197 had about 24% share against the shown hand and called 97.5 BB at a 49% price. These calculations enumerate future community cards conditional on the seats’ shown pockets. The bot had to estimate the full wagering range at the time.
- **Strong hands also paid off sizable bets.** Round 25 hand 493 called a 1.90-pot flop raise with top pair and about 62% share against a shown flush draw at a 40% price, winning 115.3 BB. In round 22, king overpairs on a paired board won 134.6 BB in hand 901. In round 24, ace-kicker trips won 105.5 BB in hand 810. These hands guard against a blanket rule for big pots or paired boards.
- **The issue extends beyond the river.** Round 25 hand 58 called 57.4 BB on the turn with kings against a made straight on a connected board. The share against the revealed hand was about 5% at a 29% price. In round 27 hand 118, the bot called twice for 69.2 BB total with tens on an ace-high board before making a river call that cost 22.4 BB at an 11% price. Hand 150 called 96.75 BB on the turn at a 48% price with 16% share against the revealed hand. Round 27 also won three pots of at least 109.5 BB with preflop premiums. It was the only v5 round in the sample with a timeout.
- **Bounds on the findings.** Terminal river calls at prices above 30% lost 10,987 chips across 36 calls in v4 and 698 chips across 19 calls in v5. Cheaper v5 calls gained 6,837 chips across 87. The recorded hands were selected by our policy and a few large pots move these totals substantially. Prioritize the range model for specific lines in paired tests, including large wins that a tighter policy could forfeit.

### Losing streak, rounds 29–36

The eight rounds lost 38,177 chips over 8,000 hands (−23.9 bb/100) with zero missed decisions. In rounds 29–32 the bot lost 5,935 chips in eight turn-locked showdowns. Averaging over possible river cards given the revealed pockets gives −5,060 chips. Across the first 11 v5 rounds, the corresponding turn-locked results were −19,638 observed and −22,152 conditional on the revealed cards. The turn losses persisted after this runout adjustment. The estimate includes only realized showdowns and does not measure which actions were optimal at the time.

In round 32, hands 127 and 272 each lost 100 BB against the same opponent using the same betting sequence. The bot called a flop re-raise, led the turn with one private pair or a pair on a paired board, and called another 50.5 BB re-raise at a 30% price. Both hands had zero equity against the revealed opponent at the second call. In round 33, hand 194 called 90.15 BB on the turn with nines and hand 472 called 43.9 BB with top pair. Each had about 5% against the shown cards. For a control, round 32 hand 587 called 60.35 BB with top pair and a stronger kicker and had 84% against the revealed hand. A candidate should distinguish the opponent’s repeated raises and our blockers from the amount alone.

The exact v5 heads-up range model uses all 45,540 compatible opponent-pocket and river assignments at these turn calls. It estimated 50.4% and 66.9% for the round 32 examples against their modeled ranges. Round 33 hand 472 was 70.5% modeled versus 4.5% against the revealed trips. Round 34 repeated the light turn call with pocket jacks in hand 63 and tens in hand 105. Increasing samples can narrow estimator noise, but cannot repair an overbroad betting range.

A narrow candidate checks a marginal made hand out of position on the turn after the sole opponent made a large raise over our opening flop bet. It preserves private flush draws and stronger made hands. In three official replay rounds it changed four turn leads, including both round 32 loss lines and round 33 hand 472, and preserved nine sampled winning controls. The fourth changed lead had earned 376 chips by making the opponent fold. On 15 paired local rounds, only three matched-prefix target decisions changed and gained 376 chips combined. The candidate still called when a simulated opponent answered the check with a shove in both round 32 fixtures. This limits the potential benefit to changing the betting path and cannot establish overall win-rate uplift.

Imperial accepted the 30.0 KB turn-check revision (`fb00f2bab014`) just before 18:00 UTC. The exact file completed 600 uncapped and 200 capped smoke hands with zero timeouts, errors, illegal actions or exhausted banks. The regression tests cover marginal holdings, premium pairs, true two pair, draws, position and a small prior raise. Its first counted round, Saturday 37, ended the eight-round losing streak with +8,625 chips (+43.1 bb/100) over 1,000 hands, zero misses and 1.80 s of reported decision time. That one round does not establish the change’s long-run advantage. [Upload portal](https://imperialaihack.com/pokerbots#team)

### Other candidates tested for the turn losses

| Change | Paired comparison with v5 plus the local raise-cap fix | Decision |
| --- | --- | --- |
| Evaluate each large wager on its own board prefix | −2.5 ± 2.6 bb/100 tight seven (10,000 hands), +3.7 ± 6.2 mixed seven (10,000), −11.3 ± 3.8 on an eight-seat repeated-counterraise field (12,000) | Keep offline. Exact replay kept the targeted loss calls. |
| Spend more samples on big pots | −0.7 ± 2.8 tight seven (12,000), −4.5 ± 4.6 mixed seven (12,000) | Keep the current budgets. The exact calculation confirms substantial model error in the observed pots. |
| Boost made-value weights after large turn re-raises | +0.7 ± 2.7 tight eight with counterraisers (12,000), −5.7 ± 4.5 mixed seven (10,000) | Keep offline. The one observed target fold was sensitive to the sample. |
| Turn-check revision plus a downside margin for calls | −2.4 ± 3.1 tight eight (8,000), −5.0 ± 4.5 wide seven (8,000) | Drop the margin. It failed to consistently correct exact replay choices and did worse against bluff shoves. |
| Larger premium raises over limps or small opens | −4.8 ± 5.2 tight seven (8,000), five matched-prefix target hands | Keep current sizing. The target rarely fired. |

Round 36 hand 309 illustrates the next calibration question. Jacks called 30.1 BB on the turn at a 29% price and had 4.5% equity against the revealed hand. In the same round, expensive first-wager river calls earned 2,928 chips over four decisions. The next candidate should distinguish strong repeated betting lines with limited blockers from profitable late-street calls.

An independent look at the scout’s button hypothesis found 129 first-action calls facing one raise and no callers, losing 414.45 BB in rounds 13–31. Pocket pairs accounted for 20 of those calls and earned 172.25 BB. A targeted candidate adds six grade points only to deep offsuit flats against non-wide opens. It gained +2.2 ± 2.4 bb/100 in a 12,000-hand tight seven-seat comparison and +0.9 ± 3.4 in a mixed seven-seat comparison of the same size. It lost −3.6 ± 4.5 in a 10,000-hand eight-seat test with an extra loose-aggressive opponent. The evidence is inconclusive, so the live policy keeps the original defense.

### Internal validation

These 101 local 1,000-hand rounds used the v5 source under the 25 ms decision limit. One published Fullhouse finalist and several scripted profiles filled the table. The mixed eight-seat field adds a calling station, which makes its absolute score a poor ladder proxy. Report uncertainty across rounds and use matched field comparisons to promote changes.

| Field | Seats | Hands | bb/100 ± round SE | Timeouts |
| --- | ---: | ---: | ---: | ---: |
| Mixed | 6 | 17,000 | +63.3 ± 13.0 | 0 |
| Mixed | 7 | 17,000 | +65.6 ± 10.9 | 0 |
| Mixed | 8 | 17,000 | +252.5 ± 22.2 | 2 |
| Tight | 6 | 17,000 | +10.0 ± 7.4 | 0 |
| Tight | 7 | 17,000 | +9.2 ± 7.1 | 0 |
| Tight | 8 | 16,000 | +20.2 ± 5.8 | 1 |

The 101 rounds had zero errors, illegal actions or exhausted banks. The highest round usage was 1.75 s of the 10 s bank. In paired six-seat games versus v4, the indexing fix gained +7.5 ± 7.8 bb/100 against the mixed field (6,000 hands per arm, strict 10 ms) and lost −4.2 ± 2.7 against the tight field (8,000 per arm, 25 ms). These estimates describe the chosen opponents and seeds. The position regression checks BTN, CO and SB across all three table sizes. [Local testing](../TRAINING.md) · [Replay review queue](REPLAY_WORKFLOW.md)

### Research integration

The research toolkit’s pseudo-harmonic bet-size interpolation runs in replay forecasting. Across the nine v4 rounds, the smoothed seat-and-size forecasts had Brier score 0.5301 and log loss 0.8904 over 614 responses. Seat-only shrinkage scored 0.5309 and 0.8835. The two metrics point in different directions. The current bot already shrinks opponent estimates and keeps a broad component in its range weights. Keep interpolation and new prediction models in the analysis pipeline until changes improve paired chip results. A 60/40 review queue now combines real results with samples from continuous sparring. [Toolkit handoff](../research_modules/HANDOFF.md)

The latest feature research motivated a standalone pilot for a pot-sized river shove with exclusive nuts. The pilot required heads-up play, position, a check to us and a full-card proof that no opponent holding could tie or win. It fired in one of 249 checked-to local spots across 16,000 candidate hands. Both the baseline bet and the shove were called, and the shove gained 91 chips. None of 237 comparable ladder decisions through round 26 qualified. Aggregate local differences were −7.6 ± 3.7 (tight six), −10.5 ± 5.2 (mixed seven), −7.1 ± 4.3 (tight eight) and −37.4 ± 27.9 (mixed eight) bb/100, four paired rounds each. Those differences cannot be attributed to the single changed action. Under a fixed clock, the arms produced identical action histories for 480 control hands. Opportunity density and live performance evidence were too low to deploy the rule. [Features review](OPEN_SOURCE_BOT_FEATURES.md)

Two independent pilots discounted weaker holdings against large heads-up flop or turn opening shoves. The 1.5-pot variant scored −2.0 ± 3.7 bb/100 on 12,000 matched seven-seat mixed hands. A variant with a two-pot trigger, draw features and smoothly increasing pressure scored −1.0 ± 3.0 over 10,000 tight-field paired hands. In follow-up tests with two dedicated overbet opponents, it scored −2.2 ± 4.6 on the value-heavy field and −6.5 ± 3.8 against the wider bluffing field, each over 12,000 paired hands. Both variants completed without errors, illegal actions or timeouts. Keep the stress opponents for future tests. The review notes now show exact share against revealed holdings for large locked flop and turn calls.

The next pilot follows the scout finding on repeated large bets from one opponent. It uses the live `BettingLine`’s pot accounting, applies the new margin heads-up on the turn and river, and gradually shrinks by opponent and street with a 30% weak-showdown prior. Weak showdowns are a proxy for bluff evidence, with selection bias. The pilot takes the larger of the existing river surcharge and the new margin. Its scope excludes multiway lines, where hand-level chip attribution is weaker, and it measures results against the current first-party bot using mixed, tight and bluffing lineups. [Scout proposal](SCOUT_CYCLE_1.md) · [Candidate builder](../research_modules/build_bigline_candidate.py)

| Seven- or eight-seat field | Paired hands | Repeated-bet margin vs v5 | Runout-adjusted difference |
| --- | ---: | ---: | ---: |
| Tight seven | 12,000 | +2.9 ± 2.5 bb/100 | +2.9 ± 2.5 |
| Mixed seven | 12,000 | −1.4 ± 3.6 bb/100 | −1.7 ± 3.6 |
| Mixed eight with a bluff shover | 10,000 | −0.8 ± 4.4 bb/100 | −0.8 ± 4.3 |

All 34,000 candidate hands completed without timeouts, illegal actions, errors or exhausted banks. A matched synthetic sequence verified that the change can fold weak value against successive large bets and preserve calls against a seat with high observed weakness. The size-and-tier trigger identified 412 official decision opportunities across rounds 13–30, including 240 calls. That count measures applicability before the equity margin test. The paired results do not establish a gain. The candidate remains local while the live bot keeps the existing margin.

## Historical practice and opening rounds

This sample covers team practice rounds 7–17 and counted Saturday rounds 1–2 on 14 November 2026. It contains 13,000 hands and covers different opponent lineups and versions. One v1 practice round had six seats. The portal reports missed decisions for a whole round. A replay describes the actions that were played and does not identify which actions were dealer fallbacks.

| Version and sample | Hands | Chips | bb/100 | Reported misses |
| --- | ---: | ---: | ---: | ---: |
| v1, practice 7–13 | 7,000 | +25,599 | +18.3 | 24 |
| v2, practice 14–17 | 4,000 | +38,999 | +48.75 | 12 |
| v3, first two counted rounds | 2,000 | −12,382 | −31.0 | 9 |

Use these scores as observations from each cohort. The different deals and opponents prevent a causal comparison between versions. Keep raw files under the ignored `hands/` directory. [Imperial team results](https://imperialaihack.com/pokerbots#team)

## Expensive river calls

The table uses the first river wager the hero faced per hand. We count a call when it was the hero’s final river action. Price means `call / (pot + call)`. The observed chip value at the call is eventual payout minus the added call amount. Prior contributions are already in the pot.

| Spot | v1 | v2 | v3 |
| --- | --- | --- | --- |
| Calls at price above 30% | 37 of 53 opportunities, −5,583 chips | 9 of 12, −2,359 | 14 of 30, −11,626 |
| Heads-up, price above 30%, one private pair plus a pair on the board | 9 of 9, +924 | 2 of 2, −1,503 | 5 of 6, −6,067 |
| Top pair or overpair calls across all prices | +19,056 chips | +7,980 | +4,934 |

The five v3 all-losing calls in the paired-board subgroup are round 1 hand 291 and round 2 hands 151, 153, 225 and 440. The sixth v3 opportunity was a raise. This points to a targeted experiment for two pair with one shared component, taking price and the bettor’s value/bluff evidence into account. The profitable v1 calls show why the test should retain profitable bluff-catchers and compare on fresh deals. Genuine two-pair holdings with both ranks contributed by private cards need their own control group. [Architecture and first candidates](ARCHITECTURE.md)

In the counted v3 sample, among shown river aggressions larger than two thirds of the prior pot, 41 of 51 had two pair with a private contribution or a stronger hand. At or below that size the count was 43 of 108. Opening bets were measured as new chips, and raises as the extra amount after matching the current wager. Both proportions are conditional on revealing the hand. Track how often each size reaches showdown before interpreting these proportions as evidence about all bets.

### Prediction versus policy

Predicting weak made hands from earlier showdowns with a Beta(2,6) prior improved the conditional Brier score over the frozen v3 heuristic. Grade the holding on the board at the bet and update each profile after the hand. A pooled Beta model did best on the first round’s river, so some of the gain comes from how weakness is defined and how counts are shrunk.

| Counted round and street | Shown aggressive hands | v3 heuristic | Pooled Beta | Street-specific Beta |
| --- | ---: | ---: | ---: | ---: |
| Round 1 turn | 176 of 375 | .2984 | .2466 | .2455 |
| Round 1 river | 124 of 223 | .2629 | .2249 | .2327 |
| Round 2 turn | 61 of 162 | .2703 | .2521 | .2497 |
| Round 2 river | 35 of 70 | .1811 | .1806 | .1640 |

The first call-margin policy based on those predictions did not improve chip results. A separate four-percentage-point margin for expensive heads-up two pair with one board-pair component also failed to improve chips. Re-evaluating the five losing live states with 32 fixed-rollout seeds changed one hand to a fold in 4 of 32 runs. Under v3 the other four were calls in all 32, and the adjustment kept them as calls. This motivates calibrating the candidate’s range and equity estimate before raising the call threshold further. [Matched policy results](../TRAINING.md#river-policy-pilots)

## Checking versus betting

V3 had 57 first river opportunities in position after a heads-up opponent checked. It bet 14 and checked back 43. Checking back received a payout in 30 cases, including three ties. Weak private pairs checked back in 11 cases, won eight and lost three. All checkbacks revealed both hands. Only two of the 14 actual bets revealed the bettor’s opponent, leaving little information about which holdings respond to alternative bet sizes. Use these hands to evaluate the value of checking. Learn fold, call and raise responses from broader observed opportunities and test counterfactual bets in controlled games.

## Payout and data checks

The payout audit reconstructed all 13,000 hands, 3,228 showdowns and 142 split awards, including odd chips. Of 391 multiway showdowns, none had a contribution layer that changed winner eligibility. Equal starting stacks and refunds explain these observations. Uneven-stack formats still need their own side-pot fixtures.

```powershell
py -3.12 analyze_training.py hands --largest-losses 8
```

This command checks card uniqueness, recorded actions and chip conservation, then reports position, actions by street and price, and the largest losses. Portal downloads include private cards for the hero and shown opponents. The token downloader also supplies round-level timing and version counters. [Replay format](../fetch_hands.py)
