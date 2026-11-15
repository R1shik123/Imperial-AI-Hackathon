# Imperial Poker Bots handoff for Claude

Updated 15 November 2026. The live submission is v6, built from [bot.py](../bot.py) with SHA-256 `fb00f2bab014f0f52e35828b9605e6479f3a2bf9eedbee680799970f10c4673d`. Use this source as the comparison for new candidates. Saturday rounds 37–39 each played 1,000 hands at eight seats and scored +43.1, +23.3 and −34.1 bb/100. Round 39 recorded one timeout. The most recent round available to the local review worker is 39. [Ladder analysis](LADDER_REPLAYS.md)

## Rules and release artifact

- The game is no-limit Texas Hold’em with 10/20 blinds and 2,000 chips per seat at the start of every hand. Performance is chips won per 100 hands in big blinds. A full local round is 1,000 hands. Six-, seven- and eight-seat layouts follow observed ladder tables.
- The entrant is one Python 3.12 standard-library file, within 200 KB and 512 MB, with a 10 s bank per round. Local validation uses 25 ms per decision to match the latest observed ladder setting. The stricter 10 ms setting is also available. Sparring opponents have their own 2 s per decision by default.
- The engine sends the complete current public action history and legal actions, with an absolute street total for any raise. It sends an end-of-hand summary with public history and shown cards. Long-run opponent memory is per table and per seat. Observe prior completed hands before using their evidence for the next decision. [Starter kit](../KIT_README.md)

## How the live policy plays

| Component | Implementation |
| --- | --- |
| Preflop | Scores 169 hand classes and uses opening thresholds relative to BTN. Adds rules for limps, one raise, re-raises and shoves. Adjusts selected thresholds using shrunk preflop aggression and fold counts. Shorter tables drop the earliest positions. |
| Card evaluation | Suit-major bitboards pack ranks into one integer per card set. A straight lookup and rank bit operations evaluate the best hand and preserve ties. |
| Opponent ranges | `BettingLine` consumes new public events incrementally. It keeps preflop cutoffs, street pressure, pot, bets and aggressor. Ranges weight premium starting hands and privately made hands by the opponent’s history, retaining a broad support component. Postflop fold/call/raise and shown strength use shrunk per-seat counts. |
| Equity | Heads-up river scans legal opponent holdings within the soft deadline. Other decisions use card-disjoint joint samples over the opponents’ pockets and future board, with each sample weighted by the ranges. Small samples blend toward equal shares. Call price is `call / (pot + call)`, with additional margins that depend on the street, position, commitment and hand class. |
| River sizing | After a heads-up check to an in-position hero, compare checking with up to two legal wagers around 37% and 77% of the pot. Estimate folding, calling and raising by hand-strength group and check the choice under a less favorable response scenario. |
| Turn defense | v6 checks medium made hands out of position against one opponent after that opponent made a substantial raise over our flop lead. Preserve strong private hands and private flush draws. |
| Runtime | Postflop starts with a 2.7 ms soft deadline and moves to shorter budgets as measured decision time grows. The subprocess runner measures what the dealer sees. The local replay keeps latency percentiles, timeout/bank/error counts and samples of failed decisions. |

The full heads-up river scan removes sampling noise but uses the same range model. Against the packaged Lucas entrant it still cleared the call threshold on 18 expensive heads-up river calls that lost 390.7 BB relative to folding at the decision. The issue is how the current model weighs strong holdings in repeated betting lines. A broader river call surcharge and several large-bet discounts already failed paired tests against bluff-heavy players. [External match evidence](V6_OPEN_SOURCE_MATCHES.md) · [Detailed architecture](ARCHITECTURE.md)

## Testing and infrastructure

1. Run normal preflop, equity, river sizing, turn-policy and engine deadline tests with `py -3.12 -m unittest discover`. Use a small match to check startup, action legality, card and chip reconciliation, and timing before starting longer comparisons.
2. Run paired rounds through the Imperial `FixedHandsTable` via [bench.py](../bench.py). Freeze both sources and use the same seeds, ordered opponents and button positions for both policies. The candidate plays in a subprocess. Each round is an independent statistical unit because a bot learns during the round. Report the paired difference in bb/100 and its round-level standard error. Save both recording directories and compare first differing decisions on the same public history. Later hands can also change through opponent adaptation, random draws or elapsed time. A fixed-clock control helps isolate the strategy when time-limited samples make whole-round comparisons noisy.
3. Confirm on fresh seeds and a different lineup. Use `finalists` at six seats and `exploiters` to play published Fullhouse policies. Use `adaptive` for two public policies alongside mixed profiles, `pressure` to stress big raises and calls, and `mixed` and `tight` to compare reactions to familiar opponents. The continuous pool contains 22 distinct entries in 16 lineup and table-size combinations. The bundled `kit` field remains useful for compatibility and familiar behavior. [Finalist comparison](FINALIST_SPARRING.md)
4. Use [runout_adjustment.py](../runout_adjustment.py) to average legal community-card runouts once flop or turn action is locked. Its local results can use all dealt cards from the offline log. Ladder hands generally show the hero and players at showdown, so replay estimates need to state what is conditioned on revealed cards.

```powershell
py -3.12 bench.py path/to/candidate.py --vs bot.py --field adaptive --seats 7 --rounds 12 --seed 93017 --jobs 1 --timeout 25 --record training-data/candidate-adaptive-7
py -3.12 runout_adjustment.py training-data/candidate-adaptive-7
```

The original Lucas opponent silently fell back to heuristics on the Windows host because `eval7` was missing. The published opponents in the current Windows rotation use native `eval7` 0.1.11. The local Lucas port restores its upstream equity budgets and 120-sample minimum. Vikram v12 receives Imperial-relative positions and a window of public actions to use its opponent tracker. Advit’s Bayesian Exploiter loads the complete 169-bucket Monte Carlo warmup table. The Lucas, Vikram and Advit ports also support the bundled evaluator, which matched the dealer on 20,000 sampled comparisons. The three new finalists require native `eval7`, and ZealousEar loads NumPy 1.26.4 and the data from its finals submission. The scripted and starter bots in rotation use repository code and standard-library dependencies. [Opponent sources and setup](../TRAINING.md)

The 19-opponent pool completed 6,000 smoke hands across all 15 lineup and size combinations. Across the table there were zero timeouts or runner errors. The hero also had zero illegal actions or bank fallbacks. A fresh Windows clone played a separate 1,000-hand round with native `eval7` and with the bundled evaluator. It reproduced the release file's exact SHA-256 in both cases. [Verified revision](https://github.com/R1shik123/Imperial-AI-Hackathon/commit/a6ecf4f)

## Replay review and development loop

| Process | Inputs and outputs |
| --- | --- |
| Continuous sparring | [sparring.py](../sparring.py) reads `training-data/review/candidate-path.txt` at the start of each game, snapshots the actual source, and rotates through six fields. Keeps the latest 32 full games and sends a selected 1,000-hand game to the review inbox at most every five minutes. |
| Replay intake | [replay_queue.py](../replay_queue.py) polls Imperial and the local inbox every five minutes. SQLite tracks pending, reviewed and retryable rounds. Both sources deduplicate by replay ID. The queue orders each source by worst result first and devotes three of five slots to ladder games when both sources have a backlog. It uses spare capacity for local rounds once recent ladder activity has fallen away. |
| Analysis | Check chips and legal state reconstruction, then inspect major wins and losses, expensive calls, pot odds, revealed equity, and misses. Preserve full local replays and official public histories on the analysis host. Publish aggregate findings and actionable examples in the repo. A decision that looks poor on its revealed outcome still needs a range-level check and profitable controls. |
| Scheduled work | The five-minute Codex routine turns queued findings into experiments while continuous sparring generates new games. The separate 30-minute bug audit checks mechanics, deadlines, payouts, replay ingestion and source identity. Historical handoffs and queue status are in `training-data/review/`, with tracked aggregate reports under `docs/`. |

Use the `adaptive` and `exploiters` fields and the ladder for separate validation. The ladder has a wider, changing opponent pool. The local replays give exact controlled outcomes and complete cards for diagnosis. In both cases preserve seed or round ID, table size, build hash, ordered lineup, timing and exact actions. During the scheduled ladder break, the worker processes only internal games until 09:00 London on 15 November. It will resume the 60/40 schedule when ladder games return. [Replay workflow](REPLAY_WORKFLOW.md)

## Candidate status and next experiments

| Candidate | Implemented change | Evidence |
| --- | --- | --- |
| Turn calibration | Separate large turn opens after flop aggression from substantial turn re-raises. Estimate strong-hand mass by context with per-seat and table shrinkage, then adjust the heads-up equity estimate inside capped limits. | 52,000 matched deals against the former local field. Seven targeted first-action changes gained 4,190 chips. Under a fixed clock the tight and mixed fields produced identical decisions, and a bluff-heavy test had one changed call that saved 1,808 chips. Opportunity density is low. |
| River fold model | Frozen population logistic model plus earlier-hands seat offset, blended into the two-size heads-up river bet comparison. | Later ladder rounds 34–38 improved response log loss from .6662 to .5812 over 3,616 opportunities. The exact river sizing subset had 25 observations. Matched chip results vary with opponent field. This model changes which river bet we make. The expensive river calls need a range model for bets we face. |

Each candidate then played 12,000 matched seven-seat deals against the adaptive lineup using the bundled evaluator, before Lucas's original budget was restored. The turn version gained +9.3 ± 7.4 bb/100 and the river version +8.3 ± 8.8. The turn version gained +1.7 ± 2.9 on the 33 hands where the first changed decision was in its target spot. The river version lost −1.6 ± 0.6 on 11 such hands. Most of the aggregate differences came from hands whose first change was outside the modified spot.

### Native evaluator confirmation

Each entry in the table is a delta against the exact v6 source in bb/100 with one round-level standard error. Each lineup used 12 fresh matched rounds of 1,000 hands, with the same opponents, cards, seats and buttons for all three policies. The timed hero used the 25 ms decision limit and 10 s round bank. The exploiters lineup used three published policies with native `eval7`. The pressure lineup used Lucas with his upstream budgets and four large-bet stress opponents.

| Lineup and seed | Turn calibration | River fold sizing |
| --- | ---: | ---: |
| Exploiters, eight seats, 95832 | −5.70 ± 3.54 | −2.78 ± 3.20 |
| Pressure, seven seats, 95833 | +5.00 ± 4.43 | +1.34 ± 4.15 |

The turn candidate's first differing action occurred at its intended decision in five hands and gained 1,464 chips across them. One more cautious turn fold cost 2,418 chips on its own. The river candidate gained 2,805 chips across the 68 hands whose first difference was an intended checked-to river decision. The changes elsewhere in the rounds leave the total chip results inconclusive. Both candidates had zero timeouts, illegal actions, errors and exhausted banks. The control had one preflop timeout. One hundred direct replays of that state stayed below 0.13 ms, so the timeout did not reproduce. The candidates remain experimental and v6 is the current release.

The fixed-clock control used six fresh 1,000-hand exploiters rounds, seeded from 95843, and allowed each policy's finite iteration loops to complete. The duplicate v6 arm produced identical replays. Turn calibration changed zero actions. River sizing scored −0.01 ± 2.02 bb/100 overall and gained 150 chips on 14 hands with a first change in the intended position. The extra control supports more investigation of sizing. The continuous internal rotation plays the river sizing candidate to collect examples across all six fields.

Next, measure how often repeated turn–river aggression exposes value versus bluffs across fresh rounds and the published opponents. Stratify first bets versus raises, wager size, prior street, and whether the board improved likely draws. Use prior completed hands and record reveal coverage in each group. For a small pilot, adjust only the weight of made value against large repeated wagers after the heads-up line is established. Include controls such as Saturday 38 hand 690 and Saturday 39 hand 548 that earned money from aggressive opponents. Compare exact equity on replayed states and then paired chips, misses and long-round time on the stronger lineups. [Turn model builder](../research_modules/build_turn_calibration_candidate.py) · [Fold model validation](ML_SCOUT_CYCLE_2.md)

## Latest research review

The betting-patterns and preflop push identifies a specific price cutoff in v6. A 2.6 BB button open against a 9 BB big-blind three-bet requires 34.6% equity with the small blind dead. At that synthetic state v6 folds JJ, TT and AQs, consistent with its 33% price cutoff. The first 12,000 native exploiters control hands contained 124 heads-up defenses against a three-bet after our open. Of those, three fell between 33% and 37% with at most 8 BB to call, and none had one of the three target classes. A test of a narrow widening needs a dedicated opponent that produces conventional 9 BB three-bets with several value and bluff mixtures. Judge it on chips and postflop continuation, which the research estimates through assumed equity realization. [Betting patterns and preflop research](BETTING_PATTERNS_AND_PREFLOP.md)

The fitted river call rule is a separate experiment. Its retrospective samples are drawn from calls that were actually made, with chips saved calculated against folding those hands. The current label counts profitable split payouts as wins. Price thresholds need an estimate of expected pot share, including split pots. Check the feature counts, reveal coverage and payout targets before treating the retrospective chip estimate as release evidence. The current fold-model candidate preserves v6’s call branch and its underlying equity calculations. [River call evaluation code](../research_modules/line_strength.py)
