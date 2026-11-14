# Imperial ladder replay findings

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
