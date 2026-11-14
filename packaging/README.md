# Packaged open-source bot: Lucas Hsu's Fullhouse finalist

`lucas_bot_packaged.py` is the `Agent` used for sparring in the mixed, tight, adaptive and pressure fields. It is built from Lucas Hsu's published Fullhouse finalist (`v16_squeeze_C_metacap`, MIT license, pinned at commit 8b98ee3e, SHA-256 `ffa1ac50…`). The historical `field/fullhouse_lucas.py` entry also uses this build. [Upstream source](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo/tree/8b98ee3efce3b224177609352258dc86db901cce) · [Full license](LICENSE-lucas)

**Rebuild:**

```bash
python3 packaging/build_lucas_bot.py training-data/lucas_bot.py
```

The build checks the source's SHA-256 and asserts every edit.

## What was changed to make it legal and functional here

1. **Native eval7 with a standard-library fallback.** The fallback covers `Card`, `evaluate` and `HandRange(...).hands`.
   - The former opponent adapter loaded upstream directly. Before native `eval7` was installed, it returned `None` for equity calls and played the heuristic fallback on the Windows host.
   - The shim matched the dealer evaluator on 20,000 random comparisons using pairs of pockets on the same flop, turn or river. All 169 starting-hand classes had the expected combo counts and all seven range strings used by the entrant loaded with nonempty combo lists. The parser covers the syntax used by this entrant.
2. **Time budgets.** The bot was tuned for Fullhouse's 2 s per action (0.2–0.45 s per equity call). Each equity call now gets at most 2.5 ms; the Agent lowers this as the round's bank drains, and the minimum number of Monte Carlo iterations drops from 120 to 30.
   - At 2.5 ms, a test spot gives equity 0.704 (SD 0.046) against 0.712 with a 200 ms budget.
3. **Agent adapter.**
   - Maps the Imperial state to the bot's view and clamps raises to legal amounts.
   - Resets the bot's module-level opponent stats at `on_table_start`.
   - Feeds the full `on_hand_end` history into the stats. Upstream only learned from hands it got to act in.

No strategy constants were changed.

## Checks (Rishik's Mac, CPython 3.11)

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
