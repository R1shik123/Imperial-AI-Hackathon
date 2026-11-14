# Scout cycle 1: big-line call-down leak

For Ishan. Research and spec only: bot.py is untouched. The kernel is `research_modules/bigline_kernel.py` (31 lines, stdlib).

## 1. Leak triage and target hypothesis

**#1 leak (v4 + v5 counted rounds, 15,000 hands):** multi-street call-downs that include a call of a bet ≥ 0.5 pot and reach showdown with a one-pair-class hand or board-paired two pair. They cost about **−2,800 bb, ≈ −18.7 bb/100**.

| Hand at showdown | Hands | Result | Win % |
|---|---|---|---|
| Fake two pair | 17 | −893 bb | 29% |
| Middle/bottom pair | 12 | −621 bb | 17% |
| Underpair | 8 | −571 bb | 0% |
| Board-paired two pair | 7 | −514 bb | 14% |
| Top pair | 7 | −383 bb | 14% |

- River calls overall are fine (+190 bb vs folding, 173 calls). The losing slice is owed/pot 0.4–0.75: n = 60, −647 bb, won 23% against 32% required.
- Second leak: button flat-calls of preflop raises, n = 115, −946 bb (−6.3 bb/100).

**Root cause.** The modelled range of a multi-street big bettor keeps too much air:
- `BettingLine.add`: pressure per street is capped at 1.15.
- `range_features`: earlier streets count ×0.42 and `force` is capped at 1.5.
- `weight`: an air floor of 0.035 + 0.10·made.

So a barrel-barrel-bet line still leaves about 30% air in the range. Outside the river (`price ≥ 0.28 and tier < 0.75 → +0.04`), there is no extra margin for repeated big bets.

**Hypothesis (falsifiable).** Adding an equity margin that grows with the number of big-bet streets, shrunk by each seat's showdown bluff evidence and gated to hero `made_tier < 0.75`, recovers **≥ +3 bb/100 on the soft field with no loss worse than −2 bb/100 on the tough field** (paired `bench.py --vs`, 64 rounds).
- **Falsified if** the soft-field diff is < +3 bb/100, or the tough-field diff is < −2 bb/100.
- **Upper bound:** about +7 bb/100. Folding saves the chips put in after the fold, not the whole showdown loss.

## 2. Verified feature candidates

### F1. Big-line call-down margin with Bayesian bluff evidence (build first)
- **Sources (all read in full earlier):**
  - Lucas Hsu, `river_underbluff_fold`: +0.04 (+0.06 vs a raise) to the required equity vs a lone villain with ≥ 12 actions and raise rate ≤ 0.18.
  - Billings et al. 1999, Poki opponent modelling: range re-weighting per observed action.
  - Ganzfried & Sun 2017: Beta-posterior mean opponent model.
  - Thorp: exploit cap and over-fold caution.
- **Mechanism:**
  - `extra = clamp(0.035·L·(1 − 2·b̂), 0, 0.12)`.
  - L is the number of postflop streets on which the current aggressor raised ≥ 0.5× the pot faced, this hand.
  - It applies only if the current street is one of them, L ≥ 2, and hero tier < 0.75.
  - b̂ is the Beta(1.5, 8.5) posterior of "shown hand weak (tier < 0.48)" on that seat's past multi-street big lines.
  - It switches off by itself against bluffy seats (b̂ ≥ 0.5).
- **Cost:** O(1) when tracked inside `BettingLine.add`, under 1 µs per decision. The standalone kernel re-parses history at 5.2 µs.
- **Expected EV:** +3 to +7 bb/100 (see §1).

### F2. Multiplicative barrel compounding in `range_features` (only if F1 passes)
- **Sources:** Billings 1999 §4, product rule for successive action likelihoods; noregrets 2% per-action floor.
- **Mechanism:**
  - Replace `force = min(1.5, strength·(recent + 0.42·earlier))`.
  - For each big-bet street, multiply the air weight by about 0.55, with a floor of 0.02 of the prior.
  - Drop the 1.5 cap and the 0.42 discount for big streets only; small bets keep the current additive path.
- **Cost:** about 3 multiplies per opponent per decision.
- **Expected EV:** overlaps F1. Test it *instead of* F1, not stacked; keep whichever wins.
- **Risk:** Lucas disabled uncalibrated range narrowing ("dangerous without reliable calibration"), so the tough-field floor matters more here.

### F3. Button flat-call restriction
- **Source:** our telemetry (−6.3 bb/100); Lucas's metacap and squeeze logic (3-bet or fold with premiums vs a single open).
- **Mechanism:** on the button facing one raise and no callers, call only if hand grade ≥ cutoff + 6. Otherwise 3-bet the top part (AA–QQ, AK) and fold the rest.
- **Cost:** one comparison in `choose_preflop`.
- **Expected EV:** +1 to +3 bb/100. Small n = 115, so it's noisy.

## 3. Isolated micro-refinement kernel

`research_modules/bigline_kernel.py`, 31 lines, stdlib only:

```python
BL_A, BL_B = 1.5, 8.5          # Beta prior: P(shown hand weak | multi-street big line), mean 0.15
BL_C, BL_CAP = 0.035, 0.12      # equity margin per big-bet street; hard cap
BL_TIER, BL_FRAC = 0.75, 0.5    # hero made_tier gate; 'big' = raise increment >= 0.5 x pot faced
STREET = {'preflop': 0, 'flop': 1, 'turn': 2, 'river': 3}

def big_streets(history, seat, bb):
    """Postflop streets on which `seat` bet/raised by >= BL_FRAC of the pot it faced."""
    pot = street = level = 0
    bets, out = {}, set()
    for e in history:
        s = STREET[e['street']]
        if s != street:
            street, bets, level = s, {}, 0
        who, act, amt = e['seat'], e['action'], e['amount']
        have = bets.get(who, 0)
        add = amt - have if act in ('raise', 'small_blind', 'big_blind') else amt if act == 'call' else 0
        if act == 'raise' and street and amt - level >= BL_FRAC * max(bb, pot + level - have) and who == seat:
            out.add(street)
        bets[who] = have + add
        pot += add
        level = max(level, bets[who])
    return out

def bigline_margin(streets, current, shows, weak, hero_tier):
    """Extra call margin vs a multi-street big line; 0 unless the current street is big too."""
    if current not in streets or len(streets) < 2 or hero_tier >= BL_TIER:
        return 0.0
    bluff = (weak + BL_A) / (shows + BL_A + BL_B)
    return max(0.0, min(BL_CAP, BL_C * len(streets) * (1.0 - 2.0 * bluff)))
```

**Synthetic test:** villain bets 0.67 pot on the flop, 0.34 pot on the turn and 0.68 pot on the river; big streets are {1, 3}.

| Case | Margin |
|---|---|
| Top pair (0.59), no history | 0.049 |
| Top pair, villain 6 weak of 10 shown | 0.0175 |
| Real two pair (0.84) | 0 |
| Single big street | 0 |

The kernel doesn't subtract uncalled excess at street end, as `BettingLine` does. The port below uses `BettingLine`'s pot, so this doesn't matter there.

## 4. BUILD_SPEC

### State schema and lifecycle
| Where | Field | Init | Update |
|---|---|---|---|
| `BettingLine.__init__` | `self.big = [0] * seats` (bitmask of streets 1–3) | per hand | in `add`, `action == 'raise' and street and size >= 0.5 * max(bb, self.pot + due)` → `self.big[seat] \|= 1 << street` (where `size = amount - self.level`, computed already) |
| `Profile.__init__` | `self.bigline = [0, 0]` (shows, weak) | `on_table_start` (new `Profile`) | `on_hand_end`, below |

**`on_hand_end`:** after the history loop, for each seat in `shown` (excluding hero):
- Let `m = line.big[seat]` and `last` = that seat's final raise street.
- If `bin(m).count('1') >= 2` and `m >> last & 1`:
  - `bigline[0] += 1`;
  - `bigline[1] += tier < 0.48`, using the hand's final street board and the same `made_tier` call as the `late` loop.
- Reset nothing between hands except via the new `BettingLine`.

### Exact math (postflop call branch, at `bot.py:615-622`)
```
L      = popcount(line.big[a]),  a = line.aggressor  (None → extra = 0)
active = line.big[a] >> street & 1
s, w   = profiles[a].bigline;  if s < 15: s, w = Σ_seats bigline (pooled table read)
b̂      = (w + 1.5) / (s + 10)
extra  = clamp(0.035 · L · (1 − 2·b̂), 0, 0.12)   if active and L ≥ 2 and tier < 0.75 else 0
```

Apply it in this order:
1. Base margin.
2. The all-in / no-active reset to 0.010.
3. River `+0.04` becomes `margin += max(0.04, extra)` when the river condition holds, else `margin += extra`. This avoids double counting the river rule.
4. Fold test, unchanged: `equity < price + margin`.

### Execution pipeline and µs budget (per postflop decision)
| Step | Cost |
|---|---|
| `BettingLine.add` bitmask update | < 0.2 µs per event |
| `extra` computation | < 1 µs |
| `on_hand_end` showdown update | < 5 µs per hand (reuses `made_tier`) |

The total is ≪ 0.8 ms per decision and ≪ 1.0 s per round. No new equity trials.

### Guardrails
| Case | Rule |
|---|---|
| Seat shows n < 15 | Use pooled table counts. Pooled n < 15 still shrinks to the prior mean 0.15, i.e. the margin is `0.0245·L`. |
| active_opps ≥ 3 | Skip the read and use the prior b̂ = 0.15: aggressor attribution is noisier multiway, and the bet is stronger, so the margin stays. |
| Off-tree shoves / overbets | An all-in or > 2× pot raise counts as one big street, with no extra size scaling. The all-in reset (0.010) applies *before* `extra`, so `extra` still lands. |
| `fixed_limit` | Disable (`extra = 0`): bet sizes carry no information. Read `info['betting']` in `on_table_start` and store `self.sized = info.get('betting', 'no_limit') != 'fixed_limit'`. |
| `pot_limit`, `raise_cap` | Unchanged: bets are ≤ pot, and the 0.5-pot test still works. |
| bank_remaining < 3.0 s | Keep F1 enabled (no extra cost). The existing `allowance` ladder handles time. |
| Hero tier ≥ 0.75 | Never fires, so value calls are untouched. |

### Acceptance criteria
Freeze live v5 as `field/v5.py` first. One change per candidate, same seed for both fields.

```bash
python3 bench.py candidate.py --vs field/v5.py --field soft --rounds 64 --jobs 3 --seed 61
```
```bash
python3 bench.py candidate.py --vs field/v5.py --field tough --rounds 64 --jobs 3 --seed 61
```
```bash
python3 local_sim.py candidate.py --rounds 5 --seed 7 --timeout 10
```
```bash
python3 local_sim.py candidate.py --rounds 2 --betting fixed_limit
```
```bash
python3 local_sim.py candidate.py --rounds 2 --betting pot_limit --raise-cap 3
```

| KPI | Pass |
|---|---|
| bb/100 diff, soft | ≥ +3 (hypothesis); ship-worthy at > 0 with t > 2 |
| bb/100 diff, tough | ≥ −2 (floor rule) |
| RiverCallEff (calls ≥ 0.5 pot: win% − required%) | Rises from −9 points toward ≥ 0, from `--record` replays |
| WTSD% | Falls by ≤ 3 points. A bigger drop means it is over-folding (Thorp's lesson). |
| Think time | < 1.2 s per round worst case |
| Errors / timeouts | 0 under `local_sim.py` (bench timeouts with 3 jobs are machine load; check v5 shows the same) |
| Determinism | `bench.py field/v5.py --vs field/v5.py` gives exactly 0 |
