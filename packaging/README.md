# Packaged open-source bot: Lucas Hsu's Fullhouse finalist

`lucas_bot_packaged.py` is a competition-ready single file: an `Agent` class, Python standard library only, 154 KB. It's built from Lucas Hsu's published Fullhouse finalist (`v16_squeeze_C_metacap`, MIT licence, pinned at commit 8b98ee3e, SHA-256 `ffa1ac50…`), the same bot `field/fullhouse_lucas.py` uses as a sparring partner.

**Rebuild:**

```bash
python3 packaging/build_lucas_bot.py training-data/lucas_bot.py
```

The build checks the source's SHA-256 and asserts every edit.

## What was changed to make it legal and functional here

1. **eval7 (a C extension) replaced by a pure-stdlib shim.** It covers `Card`, `evaluate` and `HandRange(...).hands`.
   - Without it, every equity call returns `None` and the bot silently plays its heuristic fallback. **That includes `field/fullhouse_lucas.py` on any machine without eval7**, so the sparring results so far may have been against the fallback.
   - The shim agrees with `bot.hand_rank` on 20,000 random 7-card comparisons (0 disagreements). The range parser reproduces the expected combo counts.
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
- **Licence:** the MIT notice is in the file header and must stay with any copy.
