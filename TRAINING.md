# Ladder-format training

Use the official Imperial engine for final comparisons. `bench.py` seats our Python bot in a separate runner with a strict 10 ms decision timeout and a 10 s round bank by default. The live portal announced 25 ms during Saturday’s ladder. Use `--timeout 25` to match that setting. Sparring opponents get up to 2 s per decision by default with no round bank. Both sides play no-limit at 10/20 with 2,000 chips reset every hand. We test six to eight seats because the live ladder also dealt six-seat tables. [Imperial ladder rules](https://imperialaihack.com/pokerbots#rules)

## Sparring opponents

The continuous pool has 22 distinct opponent entries across six lineups. Six published Fullhouse policies run under Imperial's blinds and stack resets with up to two seconds per opponent action. The three added finalists require native `eval7`, and ZealousEar also requires NumPy for its shipped model files. Replays report the evaluator each opponent loaded. Lucas uses the upstream equity budgets. Advit’s Bayesian Exploiter uses all 169 sampled preflop buckets from the original warmup. [Packaged opponents and provenance](packaging/README.md) · [Finalist comparison](docs/FINALIST_SPARRING.md)

Install the pinned packages in the runner's Python environment before using the full rotation. On Windows use `py -3.12 -I -m pip install -r requirements-sparring.txt`. On Linux or a Codespace, use `python3.12 -m pip install -r requirements-sparring.txt` inside the environment you use for sparring. The opponent subprocess uses Python's isolated mode and reads that environment's regular package directory.

| Lineup | What it tests |
| --- | --- |
| `finalists` | Six seats with Gunslinger, londrwus, ZealousEar, Lucas and Vikram. Tests different range, sizing and opponent-model strategies from published submissions. |
| `exploiters` | Three published Fullhouse policies, an opponent that switches gears, preflop squeezes, repeated turn and river betting, and out-of-position check-raises. |
| `adaptive` | Lucas Hsu and Vikram v12 plus a river overbettor, a nit, a wide scripted profile, a station and the kit's tight-aggressive bot. |
| `mixed` | Lucas, a nit, a loose-aggressive bot, an all-in specialist, a balanced bot, the kit's tight-aggressive bot and its calling station. |
| `pressure` | Lucas together with repeated counterraises, value-heavy and bluff-heavy postflop overbets, a polar river bettor, a balanced bot and a loose-aggressive bot. |
| `tight` | Lucas with different seats filled by the nit, balanced and tight-aggressive policies. |

As of 14 November, the mixed and tight fields seat the packaged Lucas entry. Windows runs that used the old adapter ran the upstream heuristic fallback before `eval7` was installed. Compare results within a single lineup and match the source hashes and evaluator versions.

```powershell
py -3.12 bench.py bot.py --field adaptive --seats 8 --rounds 8 --jobs 1 --timeout 25 --record training-data/ladder-eight
py -3.12 analyze_training.py training-data/ladder-eight/candidate
```

Use `--seats 6`, `7` or `8` to select a table size. The `finalists` lineup uses `--seats 6`. Repeat `--opponent` to control the field, with any empty seats filled by the bundled opponents. Use `--vs path/to/baseline.py` to compare versions on the same seats and deal seeds. Use `compare_opponents.py` to put v6 and a challenger in the same six-seat game and swap their seats on the same deal sequence. Review the biggest losses alongside their actions and the timing and legality counters. Confirm strategy changes with fresh seeds and additional lineups.

### Continuous local sparring

```powershell
py -3.12 sparring.py
```

The command rotates 1,000-hand games through 16 lineup and table-size combinations. The five other lineups run at six, seven and eight seats. It loads and hashes the current bot once per round, so each replay corresponds to the file that played. The session keeps round summaries and the 32 latest full replays under `training-data/sparring/`. Run `analyze_training.py` on that session’s `replays` folder or send selected rounds to the five-minute review queue. Press Ctrl+C in the foreground or create a file named `stop` in the printed session directory to finish the current round and exit. [Replay queue setup](docs/REPLAY_WORKFLOW.md#internal-matches)

## Hosted platforms

AI Poker Arena offers 7/8-seat built-in opponents. The driver starts seeded, unranked one-hand matches to enforce 100 BB stack resets and rotates the lineup through positions. It sends actions from the local Python runner. Our bot file and its decision bank stay local, and the driver retains the agent across the batch. The server’s explicit memory mechanism can carry opponent-model observations between matches. Other hosted state is match-scoped, so use the local 1,000-hand runner to assess full-round adaptation. [AI Poker Arena protocol](https://aipokerstar.com/api/docs)

```powershell
py -3.12 arena_training.py bot.py --seats 7 --hands 8 --seed 741
py -3.12 arena_training.py bot.py --seats 8 --hands 8 --seed 742
```

The hosted driver exports each hero decision, the settled hand summary, and a batch health report. Pass its printed `candidate` or `baseline` log directory to `analyze_training.py` for the same position and decision breakdown as a local run. Long comparisons are faster locally. Use small hosted batches to verify the API, compare responses to a specific policy, or collect hands for review.

Open Poker’s public and private competitions are six-max. Its public tables carry stacks across hands. Use it as a separate six-seat benchmark if that format is wanted. [Open Poker game rules](https://docs.openpoker.ai/platform/game-rules/) · [Private competitions](https://docs.openpoker.ai/compete/private-competitions/)

Generated replays and exploratory source clones live under ignored `training-data/`. The active opponents and required model assets are tracked under `packaging/`. Local dealer replays expose dealt cards for offline analysis. Keep those files out of any live agent’s input.

## Official ladder replays

Open **Your results → Hands → Download all hands** and save the JSON files under the ignored `hands/` directory. `fetch_hands.py` can retrieve them with the team’s read token and add missed-decision counters and bot version.

```powershell
py -3.12 analyze_training.py hands --river-responses --river-calls --largest-losses 8
```

The analyzer also reads local dealer logs and hosted Arena decision logs. Review positions separately when comparing table sizes. [First 13,000 official hands](docs/LADDER_REPLAYS.md)

## New architecture benchmark

The first standalone build, SHA-256 `453fdf934c3b…`, completed 16,000 local hands. The published finalist played in the mixed field with the scripted tight, loose, shove and balanced opponents plus the starter-kit tight-aggressive opponent. An extra calling station filled the eighth seat. These scores describe their particular lineups.

| Local field | Seats | Hands | bb/100 ± round SE | Timeouts |
| --- | ---: | ---: | ---: | ---: |
| Starter kit | 7 | 4,000 | +237.1 ± 36.2 | 1 |
| Starter kit | 8 | 4,000 | +418.9 ± 90.5 | 2 |
| Mixed | 7 | 4,000 | +33.1 ± 17.9 | 0 |
| Mixed | 8 | 4,000 | +149.8 ± 28.3 | 0 |

The next build (`547baadf2639…`) groups equally valued holdings in the heads-up river sizing model and profiles heads-up river responses separately. In fresh local comparisons against the first standalone build, it gained +0.1 bb/100 at seven seats (eight rounds, SE 4.9), +16.9 at eight seats (eight rounds, SE 14.4), and +1.4 on a tight eight-seat lineup (12 rounds, SE 1.2). The tight lineup included the published finalist, two balanced opponents, two nits and two starter-kit tight-aggressive bots. All 28 candidate rounds had zero errors, illegal actions or bank fallbacks. Two had one timeout each; the most bank used was 1.55 s. The tight-field absolute result was +28.4 bb/100.

A 4,000-hand starter-kit retest of the revised build had no misses. Three 150-hand compatibility games under pot-limit, fixed-limit and no-limit with a raise cap completed without timeouts or errors. The 15 live AI Poker Arena smoke hands across seven and eight seats had zero timeouts, errors or action adjustments. The longest decision in the hosted smoke run was 2.504 ms including local subprocess communication.

Replay metadata records the source hash, lineup and decision budget. Recent local replays include accepted latency percentiles and the first missed-decision contexts. [Replay workflow](docs/REPLAY_WORKFLOW.md)

## Live validation

Imperial accepted the 28.2 KB file with SHA-256 prefix `547baadf2639` and reported it loaded in the sandbox. The first counted result for this build was Saturday round 13, table C, version v4. It won 5,806 chips over 1,000 seven-seat hands (+29.0 bb/100), with zero missed decisions and no reported problems. The downloaded replay reconciles to the same result. This is a single independent round. [Imperial ladder](https://imperialaihack.com/pokerbots)

A local eight-seat endurance check also completed 5,000 hands against the starter-kit examples with zero timeouts, errors or bank fallbacks, using 6.2 s of a 10 s bank. Those are locally chosen time limits for the check.

The first recurring correctness audit found a river response branch that priced in an opponent raise even when the hero’s opening bet used the last allowed raise. The regression now checks cap 1, cap 2 and uncapped states. The fix was verified on 1,800 hands at cap 1, 1,000 uncapped hands, and 400 each at fixed and capped pot limit. A separate strict 800-hand smoke had one timeout, while the timed rerun and the other modes completed without misses. The uncapped live ladder does not exercise the changed branch. [Replay and testing workflow](docs/REPLAY_WORKFLOW.md)

## Historical experiments

- The hosted driver completed 5 seven-seat and 8 eight-seat smoke hands, then a paired eight-seat smoke run of 2 hands per version. All completed with zero bot errors, timeouts or bank fallbacks. These batches verify the connection and format.
- The strict subprocess runner timestamps replies on receipt. An earlier working copy completed 1,000 hands each at seven and eight seats against the starter-kit bots with zero candidate timeouts, errors, illegal actions or exhausted banks. Peak decision latency was 2.075 ms and the largest round bank used was 1.13 s. Hosted candidate timing includes local bot communication. Imperial server scheduling is measured through the portal’s own counters.
- The exact river evaluator reproduces the three weighted fixtures in [RESEARCH.md](RESEARCH.md#current-sampler-check) and the four-way tie test. The initial sampler-only edit, `88c6555`, trailed the earlier v2 baseline at seven seats by 21.2 bb/100 (eight matched rounds, SE 11.3) and at eight seats by 8.8 (six matched rounds, SE 10.7). These runs used Lucas and preceded the later v3 strategy update.
- The combined repository candidate SHA-256 `3e9e3c6c09f6…` exceeded frozen v3 by +5.0 bb/100 at seven seats (SE 5.3) and +15.1 at eight (SE 5.3) in eight new matched rounds per size on a tighter field. The candidate had one timeout at each size. Frozen v3 had one at seven and three at eight. Neither had an error, illegal action or bank fallback. The field used Lucas, v3, v2b, v1, the nit and the kit’s tight-aggressive example, plus v2 at eight seats. Seeds passed to `bench.py` were 8441 and 8471.

### Isolated equity changes

After setting up the pinned Lucas bot, run `py -3.12 ablate_equity.py` to regenerate the tested variants and repeat four matched 1,000-hand rounds per table size. All three use v3’s policy with separate random streams for policy and equity. The harness checks generated sources against the tested hashes.

| Change from control | Seven seats, bb/100 ± SE | Eight seats, bb/100 ± SE |
| --- | ---: | ---: |
| Exact heads-up river only | −6.4 ± 19.3 | +14.8 ± 33.8 |
| Corrected rejection through the turn only | −7.2 ± 14.3 | −17.2 ± 29.6 |

All 38,200 candidate decisions across the 24 rounds completed without a missed or illegal decision. Exact enumeration changed 10 of 382 heads-up river decisions with a matching public history. Elapsed-time sampling can still vary across runs.

### River policy pilots

The candidates modify frozen v3 independently. Each uses four paired 1,000-hand rounds per size against Lucas, v3, v2b, v2, the starter-kit tight-aggressive bot and the lag, plus the nit at eight seats.

| Change from v3 | Seven seats, bb/100 ± SE | Eight seats, bb/100 ± SE |
| --- | ---: | ---: |
| Street-specific weak-showdown calibration for call margins | −2.1 ± 20.2 | −1.0 ± 8.4 |
| Four-point call-margin increase in the expensive paired-board two-pair spot | −12.2 ± 13.4 | −6.3 ± 8.5 |

The street-specific candidate had two timeouts at seven seats and zero at eight. The paired-board candidate had three and four. Both stayed within 1.54 s of round time and returned legal decisions without errors. Use the conditional showdown predictions as an offline range-model experiment. The original v3 call policies remain the deployment reference. [Replay attribution](docs/LADDER_REPLAYS.md#prediction-versus-policy)
