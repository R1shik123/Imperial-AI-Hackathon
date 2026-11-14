# Handover to Ishan (Sat 14 Nov, ~15:00)

From now on **Ishan owns the bot**: development, testing and uploads to the Imperial site. Rishik's Claude session moves to research duty only and will not upload or change `bot.py`. Research findings will land in `docs/PAPER_REVIEW.md`.

## What is live

- **v3**, uploaded 14:42, sha `6dde2089fad1…`, loaded fine in the sandbox. An exact copy is in `field/v3.py`.
- v3 = v2 + much wider preflop opening + wider preflop defence (calling raises) + thinner postflop value bets.
- v2 = v1 + showdown-based bet reading (`Profile.bluffy` / `value_weight`), bet-size-aware ranges, steal widening from `pf_folds`, larger value bets vs non-folders, a decision-time cap (3 ms from `act()` start), and GC disabled with a collect every 25 hands.
- **`bot.py` on `main` is NOT what is live.** It is v3 merged with the weighted-equity / heads-up-river change from `88c6555`. That combination has not been paired-tested or timing-checked yet.

## Evidence behind v3 (paired tests, `bench.py`, same seeds)

All figures are bb/100 against the merged v2, as mean ± standard error.

| Change | Soft field | Tough field |
|---|---|---|
| Open 22+4·(left−2) (much wider) | +29.0 ± 7.3 (64 rounds) | |
| Defend: call threshold 55→49 | +19.4 ± 7.4 (48 rounds, vs v2) | |
| Thinner value (0.62/0.53/0.46 → 0.54/0.45/0.38) | +8.4 ± 5.3 (48 rounds, vs v2) | |
| **v3 combined** | **+36.4 ± 8.5** (64 rounds) | **+13.0 ± 4.8** (64 rounds) |

Changes that lost or showed nothing, all vs v2:

| Change | Result |
|---|---|
| Open tighter | −12.9 ± 6.1 |
| 3-bet looser | −10.0 ± 6.7 |
| Bluff more | −2.9 ± 5.4 |
| Call tighter postflop | −3.0 ± 4.9 |
| Call looser postflop | +4.3 ± 4.8 |

v3 timing at 10 ms, single table: 0 timeouts, worst round 0.9 s of the 10 s bank. No errors under pot-limit, fixed-limit, or raise cap 3.

## Live data so far

- **v1:** about +18 bb/100 over 8 practice rounds.
- **v2:** +48.8 bb/100 over 4 practice rounds, with 2–4 missed decisions per round on the server.
- v3 has no rounds yet; counted rounds start at 15:00.
- From the logs: v1's biggest leak was calling down one pair against escalating bets (Joca, Gherkers). The field folds about 85% to preflop raises, and our late-position hands were the most profitable.

## Tools

- `bench.py --field soft` (default) is made of stat copies of real opponents.
- `bench.py --field tough` is v1, two copies of v2, shover, nit, station and the house TAG. Use it as a guard against gains that only beat weak copies.
- **Caveat:** the copies of the top-2 ladder bots lose about −100 bb/100 locally but win about +95 live. The soft field is too soft, so trust paired *differences*, not absolute numbers.
- Strategy tests used `--timeout 40` so machine load doesn't fake timeouts. Check timing separately at `--timeout 10` with `--jobs 1`.

## Open items (not started)

1. Paired-test plus timing-check the current `main` `bot.py` (v3 + `88c6555`) against `field/v3.py` before uploading it.
2. Watch v3's missed decisions in the counted rounds. v2 missed 2–4 per round on the server even with 0 locally.
3. Ideas not yet built:
   - bigger value sizing vs stations
   - small stabs vs over-folders
   - light-caller detection from showdowns
4. The data token lives on the site page only. Keep it out of git (`.gitignore` covers `*token*` and `hands/`).
