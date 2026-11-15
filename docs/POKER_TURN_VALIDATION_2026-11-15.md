# Turn raise candidate validation, 15 November 2026

The experiment adjusts the predicted strength of an opponent who makes a large raise over our turn lead on a wet or paired board. It applies heads-up to hands below trips, with at least 10 BB to call and chips left to play. A separate seeded sample estimates equity against the value portion of the current opponent range. The model combines that estimate with v6's existing estimate. All tests use internal sparring. The release reference is exact v6, commit `009492e`.

| Build and comparison | Main hands per bot | Delta versus v6, bb/100 | Paired 95% interval | Candidate timing faults |
| --- | ---: | ---: | ---: | --- |
| Original candidate, overnight | 48,000 | +3.56 | −0.83 to +7.96 | 0 |
| Original candidate, fresh confirmation | 24,000 | +4.42 | −0.44 to +9.28 | 1 |
| Faster candidate, fresh confirmation | 48,000 | +3.46 | −1.15 to +8.07 | 2 |

Rounds in each comparison match cards, seating and native opponent policies. The primary decision limit is 25 ms and the round bank is 10 seconds. The main lineups are expanded finalists at six seats, adaptive and pressure at seven seats, and exploiters at eight seats. The two daytime tests each include 8,000 additional hands per bot at a 10 ms diagnostic limit. Both builds completed these strict samples without faults. The original candidate scored −11.17 bb/100 against v6 at 10 ms and the faster build scored +2.16. Both strict intervals cross zero.

The faster implementation enumerates the same ordered value combinations, caches our rank for repeated river cards, and skips the adjustment if the call remains correct even at zero conditional equity. It produced equal results on 1,600 seeded full-sample equity checks and matched all 11,196 actions on fixed-clock public states. Median isolated sampler time fell from 0.541 to 0.411 ms. The timing difference can change sample completion and future decisions during native games.

Five clean matched prefixes in the main faster comparison first diverged at the targeted turn action. The candidate folded all five and saved 331.30 BB across those recorded continuations. Its timeout fallback on a separate targeted turn saved 72.45 BB. Excluding that hand's contribution lowers the main mean to +3.31 bb/100. The following preflop timeout left the hand's payoff unchanged. The instrumented replay completed both of those actions in 2.204 ms and 0.295 ms end to end, respectively. Both actions stayed within the deadline in the replay.

**Release decision.** Keep v6. The candidates improved their point estimates and the latest four lineups cleared the per-lineup floor. The main confidence bounds still include zero and the two daytime runs had candidate faults. Continue internal sparring and use a diagnostic native comparison to isolate time spent in computation and message delivery before changing the evaluator again.

## Final scheduling control and confirmation

The instrumented control ran 20 matched adaptive and pressure pairs. It recovered all 58,668 hero response messages. The fast candidate had zero faults and spent at most 3.180 ms inside one decision. v6 had one timeout. The measured request took 27.737 ms to reach the decision code, which then ran for 0.044 ms. The earlier candidate timeouts lack equivalent timing data.

The last fresh confirmation ran the uninstrumented dealer with Above Normal Windows priority for both arms and their opponents. Continuous sparring kept Normal priority. The 25 ms limit and 10-second round bank stayed fixed. Each bot played 64,000 primary and 8,000 strict-clock hands.

| Main lineup | Candidate minus v6, bb/100 | Paired 95% interval |
| --- | ---: | ---: |
| All four lineups | −0.80 | −4.58 to +2.99 |
| Adaptive, 7 seats | +6.01 | −3.60 to +15.62 |
| Exploiters, 8 seats | −1.16 | −6.56 to +4.24 |
| Expanded finalists, 6 seats | −6.28 | −13.49 to +0.93 |
| Pressure, 7 seats | −1.76 | −10.53 to +7.00 |

Both arms had one 25 ms timeout and completed all strict-clock hands without faults. The candidate's timeout occurred on a flop outside the turn feature. Across the main sample, 13 matching prefixes changed first at the target turn decision and saved 619.90 BB on the recorded continuations, with only +0.35 BB across the four changes in expanded finalists. The complete rounds show a different result. **Final decision: keep v6 and archive the tested turn variants.** Continuous sparring collects a fresh v6 baseline for a separate policy experiment.