# Packaged open-source bot: Lucas Hsu's Fullhouse finalist

`lucas_bot_packaged.py` is the `Agent` used for sparring across all six continuous fields. It is built from Lucas Hsu's published Fullhouse finalist (`v16_squeeze_C_metacap`, MIT license, pinned at commit 8b98ee3e, SHA-256 `ffa1ac50…`). The historical `field/fullhouse_lucas.py` entry also uses this build. [Upstream source](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo/tree/8b98ee3efce3b224177609352258dc86db901cce) · [Full license](LICENSE-lucas)

**Rebuild:**

```bash
python3 packaging/build_lucas_bot.py training-data/lucas_bot.py
```

The build checks the source's SHA-256 and asserts every edit.

## What was changed to make it legal and functional here

1. **Native eval7 with a standard-library fallback.** The fallback covers `Card`, `evaluate` and `HandRange(...).hands`.
   - The former opponent adapter loaded upstream directly. Before native `eval7` was installed, it returned `None` for equity calls and played the heuristic fallback on the Windows host.
   - The shim matched the dealer evaluator on 20,000 random comparisons using pairs of pockets on the same flop, turn or river. All 169 starting-hand classes had the expected combo counts and all seven range strings used by the entrant loaded with nonempty combo lists. The parser covers the syntax used by this entrant.
2. **Time budgets.** The sparring port uses the upstream 0.2–0.45 s equity budgets and minimum of 120 Monte Carlo samples. The opponent slot allows up to 2 s per decision.
3. **Agent adapter.**
   - Maps the Imperial state to the bot's view and clamps raises to legal amounts.
   - Resets the bot's module-level opponent stats at `on_table_start`.
   - Feeds the full `on_hand_end` history into the stats. Upstream only learned from hands it got to act in.

No strategy constants were changed.

## Historical checks of the 2.5 ms port (Rishik's Mac, CPython 3.11)

| Check | Result |
|---|---|
| `local_sim.py` at 10 ms, 8 seats vs the field, 3 rounds | 0 timeouts, 0 errors, worst round 1.2 s of the 10 s bank |
| `decide()` latency, test spot | p50 2.73 ms, p95 2.78 ms, max 3.09 ms |
| Pot-limit / fixed-limit / raise cap 3 (400 hands each) | 0 timeouts, 0 errors |
| `bench.py --vs field/v3.py`, 10 ms, 32 rounds, seed 61, **soft** field | **−100.0 ± 10.3 bb/100** (packaged +112.5, v3 +212.6) |
| Same, **tough** field | −4.2 ± 6.9 bb/100 (packaged +52.6, v3 +56.9) |
| Same, **mixed** field | Not run: it needs `training-data/lucas_bot.py`, which isn't on this machine |

The benchmarks ran with 3 parallel jobs, so the 1–7 timeouts seen there come mostly from machine load (v3 shows the same).

## Verdict

- **Not an upgrade over v3.** It loses badly against weak, exploitable opponents (−100 bb/100 on the soft field), which is what most of the live ladder looks like, and only matches v3 on the tough field.
- **Possible uses:**
  - a stronger, legal sparring opponent (replace `field/fullhouse_lucas.py`'s eval7-less load with this file);
  - a source of preflop charts or the opponent classifier, to borrow into our bot.
- **License:** keep the MIT notice and license with any copy.

## Vikram v12

`vikram_bot.py` carries the MIT-licensed Fullhouse submission from Vikknows at commit `cb16737fea04805f2ab1bd7f6a6de6f9bb0ea974`. The upstream file's SHA-256 is `eabc9e5b6b207345084f0e4d456d14568a0cf0bf492e42a6dd41b4156f392ac5`. The author reports results against their own synthetic fields in 4–6-player games. [Source](https://github.com/Vikknows/Fullhouse-Hackathon/blob/cb16737fea04805f2ab1bd7f6a6de6f9bb0ea974/bots/submission_candidate/bot.py) · [Author's evaluation](https://github.com/Vikknows/Fullhouse-Hackathon/blob/cb16737fea04805f2ab1bd7f6a6de6f9bb0ea974/PROJECT_README.md) · [Full license](LICENSE-vikram)

The local port shares Lucas's evaluator selection. Its adapter sets the Imperial blinds and starting stack, maps seven- and eight-seat positions, supplies the last 200 public actions from completed hands with their street labels, seeds its own randomness, and clamps the output to the legal actions. It keeps the upstream decision budget because it trains as an opponent. Replays report the evaluator version and source hashes. Use this entry through `bench.py --field adaptive` or seat it explicitly with `--opponent packaging/vikram_bot.py`.

## Advit Arora's Bayesian Exploiter

`advit_bayesian.py` adapts the MIT-licensed Bayesian Exploiter from Advit’s Fullhouse repository at `e504793d480b1b975f25258d25939b45c6dbd5a4`. The upstream source SHA-256 is `4d8b2772b9b7387c00b3ccbe33343618f13720be7841ea2ab806d062a92db738`. This repository includes multiple strategies. This port uses the Bayesian Exploiter policy. [Pinned source](https://github.com/advitrocks9/fullhouse-bot/blob/e504793d480b1b975f25258d25939b45c6dbd5a4/bots/competitors/bayesian_exploiter/bot.py) · [Full license](LICENSE-advit)

The port loads `advit_preflop.json`, generated once by running the upstream `_mc_equity_vs_random(cards, 1500)` on every `_all_buckets()` representative with seed `60071` and `eval7` 0.1.11. Startup checks all 169 entries before constructing the 1,326-combo ordering. This gives the policy its full warmup table within normal local startup time. The adapter supplies the current history and prior voluntary actions for its opponent model. It uses the source's range-filtered sampling postflop.

## Six-seat finalists

`gunslinger_finalist.py`, `londrwus_finalist.py` and `zealous_finalist.py` use the published policy source in `finalist_sources/` under its original license. The adapter maps the Imperial history, seat positions and legal bets to the source's chip units. ZealousEar includes the model files from its submitted finals archive. The runner records hashes for the policy, adapter and model files. Install `requirements-sparring.txt` before running the six-seat `finalists` lineup. [Source pins and match results](../docs/FINALIST_SPARRING.md)
