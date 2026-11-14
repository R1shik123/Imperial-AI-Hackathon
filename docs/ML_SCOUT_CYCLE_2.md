# ML scout cycle 2: a population fold model

For Ishan. This is research and a spec only: bot.py is untouched.

## Independent check on later ladder rounds

The frozen kernel was scored on Saturday rounds 34–38, after its training window. The replay parser now accounts for refunds and verifies recorded chip changes, and the online adjustment only uses completed prior hands. The existing sized Bayesian estimate is the comparison. Run `python research_modules/fold_holdout.py hands --through-round 38` to reproduce the check. The starter-kit hand-end callback omits the button and starting stacks for individual seats. The candidate derives postflop order from the posted small blind and enables updates only on fixed-stack no-limit tables.

| Scope | Decisions | Existing log loss | Frozen kernel | Kernel with seat offset |
| --- | ---: | ---: | ---: | ---: |
| All opponent responses | 3,616 | 0.6662 | 0.5943 | 0.5812 |
| Heads-up river responses to our bets | 68 | 0.6555 | 0.5150 | 0.4981 |
| Heads-up river responses after opponent checked | 25 | 0.6454 | 0.4702 | 0.4627 |
| Heads-up flop and turn responses after opponent checked | 58 | 0.6571 | 0.6172 | 0.5779 |

The 25 river-sizing observations are a small sample selected by the previous policy. They can compare predictions on bets that actually occurred. They give limited evidence about how the field would answer different sizes or previously skipped bets. The first chip-EV candidate changes only heads-up river sizing. It mixes the model forecast with the current estimate, caps the probability change at 15 points, and retains the existing raise model and pessimistic scenario. Its online features matched the offline feature reconstruction on the first 120 hands of round 37. The separate flop and turn stab proposal needs its own trial. [Candidate builder](../research_modules/build_river_fold_candidate.py)

- **Data:** all 44 of our ladder rounds (44,000 hands), downloaded with `fetch_hands.py` into the ignored `hands/` folder.
- **Code (stdlib only):**
  - `research_modules/replay_dataset.py`: replay parser; checks chip conservation, 0 mismatches.
  - `fold_benchmark.py`: the benchmark, which also prints the weights.
  - `fold_kernel.py`: the 37-line kernel.
- **Time limit:** the site now says **25 ms per decision** with a 10 s bank per round, not 10 ms.

The field-level findings that motivate this are in `docs/FIELD_PREDICTION.md`.

## Step 1. Which ML avenue to port

All predictions use only earlier hands of the same round. Offline models are fitted on other rounds (4 folds by round). Test set: 32,387 opponent postflop decisions facing a bet.

| Rank | Avenue | Source | Predicts | Size | Latency | Result |
|---|---|---|---|---|---|---|
| **1** | **A′: offline logistic regression + per-seat online logit offset** | Fitted in pure Python from our hands; m2cgen isn't needed | P(villain folds to the bet it faces) | 18 floats, about 1.5 KB | 1.3 µs features + 3.7 µs predict; 3.4 µs update | Log-loss **0.580 vs bot's 0.670**; AUC **0.76 vs 0.61**. River, heads-up, facing our bet: **0.538 vs 0.632**, AUC 0.79 vs 0.70. Expected **+1 to +3 bb/100** (estimate, via river sizing and stabs) |
| 2 | C: online SGD from zero weights (the pasted `OnlineFoldPredictor`) | stdlib | same | about 3 KB | about 4 µs | Log-loss 0.645 per seat / 0.647 per table, worse than the static model. Warm-starting from the offline fit gives 0.586, no gain. **Keep only the offset layer.** |
| 3 | B: flat-list net from `tamlhp/deepbot-poker` | GitHub | scalar action value | 24.6k parameters (about 98 KB as float32) | about 23k multiply-adds per step; estimated 1–2 ms in pure Python | **Reject** |

**Verification notes:**
- **deepbot-poker** (PyTorch):
  - Network: 10× `LSTM(12,10)` + 20× `LSTM(4,5)` + dense 200→50→10→1 with tanh.
  - Trained by a genetic algorithm for 6-max sit-and-go: 1,500-chip stacks with antes, a PyPokerEngine fork, scripted opponents.
  - It has exactly 5 opponent slots, and its output mapping lives in an unread `decision_algo`.
  - The weights are `.pkl` **pickles. Never unpickle them**, because loading a pickle can execute code.
- **m2cgen** is real, and its generated Python trees have no imports. But the last commit was 5 Oct 2022, and it's tested only against scikit-learn 1.0.2 / xgboost 1.6.2 / lightgbm 3.3.2. A logistic regression or a depth-4 tree is about 20 lines to export by hand.
- **rlcard:**
  - Its no-limit observation is 54 numbers (52-card one-hot plus 2 chip counts) with no betting history.
  - Actions: fold, check, call, half pot, pot, all-in.
  - The model zoo has no no-limit hold'em model.
- **Other cited sources:** TaherMerchant25 is weak (see `docs/ML_STRATEGY_RESEARCH.md`), lisaloop returns 404, and no citation was found for "Lin (2025)", so it's unverified.

## Step 2. Shared feature schema (17 features + per-seat offset)

The features describe a seat facing a postflop bet:
- `pot` = every chip committed this hand, including the bet faced;
- `due` = chips that seat needs to call;
- `frac` = the last raise increment ÷ max(bb, the pot the raiser faced);
- `eff` = min(own remaining stack, largest remaining stack among the others still in the hand).

Weights come from the fit on all 44 rounds.

| # | Feature | Formula | Weight |
|---|---|---|---|
| 0 | bias | 1 | −3.283 |
| 1 | turn | street == 2 | +0.101 |
| 2 | river | street == 3 | +0.683 |
| 3 | price | due / (pot + due) | **+6.908** |
| 4 | bet size | log1p(min(frac, 4)) / ln 5 | **+1.751** |
| 5 | facing a raise | street raises ≥ 2, or the seat already put chips in this street | −0.373 |
| 6 | multiway | (players in hand − 2) / 6 | **+4.167** |
| 7 | last to act | no live, non-all-in seat acts after it | −0.729 |
| 8 | SPR | log1p(min(eff / pot, 20)) / ln 21 | +1.484 |
| 9 | all-in to call | due ≥ own stack | −0.268 |
| 10–14 | board | paired, 3-suited, 4+ suited, 3-run, 4-run (ranks in any 5-rank window), high rank / 12 | ≤ ±0.36 |
| 15 | bettor is us | aggressor == our seat | +0.282 |
| 16 | was preflop raiser | the seat made the last preflop raise | −0.285 |
| — | seat offset | clamp(Σ(fold − p) / (Σ p(1 − p) + 5), ±1.0), from earlier hands this round | online |

Adding seat statistics as features (VPIP, aggression, pooled fold rate) only moved log-loss from 0.582 to 0.580. The offset does the same job more cheaply.

## Step 3. Kernel (`research_modules/fold_kernel.py`, 37 lines)

```python
import math

FOLD_W = (-3.2828, 0.1012, 0.6828, 6.9084, 1.7508, -0.3728, 4.1669, -0.7292, 1.4841, -0.2681,
          0.0451, -0.0096, 0.0221, -0.0453, 0.0915, 0.3552, 0.2819, -0.2845)
OFFSET_K, OFFSET_CAP = 5.0, 1.0
L5, L21 = math.log(5.0), math.log(21.0)

def fold_x(street, due, pot, frac, raised, live, in_pos, eff, stack, paired, suit, run, high, vs_hero, pf_aggr):
    return (street == 2, street == 3, due / (pot + due), math.log1p(min(frac, 4.0)) / L5, raised,
            (live - 2) / 6, in_pos, math.log1p(min(eff / max(pot, 1), 20.0)) / L21, due >= stack,
            paired, suit == 3, suit >= 4, run == 3, run >= 4, high / 12, vs_hero, pf_aggr)

class FoldModel:
    def __init__(self, seats):
        self.resid = [0.0] * seats
        self.info = [0.0] * seats

    @staticmethod
    def logit(x):
        return FOLD_W[0] + sum(w * v for w, v in zip(FOLD_W[1:], x))

    def predict(self, seat, x):
        off = max(-OFFSET_CAP, min(OFFSET_CAP, self.resid[seat] / (self.info[seat] + OFFSET_K)))
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, self.logit(x) + off))))

    def observe(self, seat, x, folded):
        p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, self.logit(x)))))
        self.resid[seat] += folded - p
        self.info[seat] += p * (1.0 - p)
```

**Sanity check, river, heads-up, our bet** (pot before the bet 600, SPR about 1.2):

| Bet (× pot) | 0.25 | 0.37 | 0.50 | 0.77 | 1.00 | 1.50 |
|---|---|---|---|---|---|---|
| P(fold) | 0.48 | 0.58 | 0.65 | 0.76 | 0.81 | 0.87 |

The bot's current estimate for the same spot is about 0.44 at 0.37 pot and 0.51 at 0.77 pot (`response` + `0.16·(wager/pot − 0.55)`).

## Step 4. BUILD_SPEC

### 4.1 Offline training and export
1. Download the replays:
   ```bash
   python3 fetch_hands.py
   ```
   On this Mac, the python.org 3.11 build fails with `URLError` (missing certificates). Run it with `/usr/bin/python3` instead, with the token in `IMPERIAL_POKER_DATA_TOKEN`.
2. Fit and check the model:
   ```bash
   python3 research_modules/fold_benchmark.py hands
   ```
   It prints cross-validated metrics by subset, then a final `FOLD_W = (...)` line for the 17-feature model. Paste that line into `fold_kernel.py`.
3. **Refit after Saturday's last round** (all counted rounds), and again Sunday morning on the bucket rounds (see `FIELD_PREDICTION.md` §6). Bots get updated between rounds: WBot's fold-to-bet went 0.29 → 0.57, and Joca's VPIP 0.72 → 0.13. Fit on the newest rounds.
4. Don't train on `bench.py`/`local_sim.py --record` data. The scripted field bots aren't the ladder population. Use those runs only for regression and timing.

### 4.2 Online state lifecycle
| Hook | Change |
|---|---|
| `on_table_start` | `self.fold_model = FoldModel(info['num_players'])`; `self.no_limit = info.get('betting', 'no_limit') == 'no_limit'` |
| `BettingLine` | Add `contrib` (per-seat chips this hand), `folded` (set), `pre_aggressor`, `last_frac` (set where `size` is computed: `(amount − level) / max(bb, pot + due)`). It already has `aggressor`, `level`, `raise_count`, `bets`, `pot`. |
| `on_hand_end` | In the existing history loop, before `line.add`: for each postflop event with `due > 0` by an opponent, build `x` from the line state and the board prefix `summary['board'][:street + 2]`, then call `fold_model.observe(seat, x, action == 'fold')`. Cost: about 3.4 µs per event, under 5 ms per round. |
| `act` | Build `x` for the bet you're considering, from the villain's side (formulas in 4.3), then call `predict`. |

`in_pos` for the villain: no live, non-all-in seat acts after it on this street. Postflop acting order is `(seat − button − 1) % n`.

### 4.3 Fusion: where predictions replace `Profile.response`

Let `P` = pot before our bet, `B` = our bet, and `v` = the villain. From v's side: `due = B`, `pot = P + B`, `frac = B / max(bb, P)`, `vs_hero = True`.

1. **River sizing** (`river_sizing`):
   - Replace `fold = response(3, size_bucket(B, P))[0] + 0.16·(B/P − 0.55)` with `fold = predict(v, x(B))`, clamped to `fold_old ± 0.20` for the first A/B. This is Thorp's drift cap; drop it if the paired runs support that.
   - Keep `reraise` from `Profile`. The rest of the EV loop is unchanged.
2. **Flop/turn stab** (heads-up, in position, tier < 0.57, equity ≥ 0.23):
   - Replace `fold = response(street, 0)[0]` with `fold = predict(v, x(0.33·P))`. The model gives 0.46 on the flop and 0.42 on the turn; the pure-bluff break-even is 0.25.
   - **Arm (a):** keep the rule `random < clamp(0.65·(fold − 0.38), 0, 0.30)`.
   - **Arm (b):** stab every time that `fold − B/(P + B) ≥ 0.12`.
3. **Not for our own calls.** It models villains' folds. Call-down decisions use `docs/SCOUT_CYCLE_1.md`.

### 4.4 Edge cases and safety clamps
| Case | Rule |
|---|---|
| n < 15 observed decisions for a seat | Built into the shrinkage. With k = 5 and about 0.25 information per decision, 15 decisions give the offset 43% weight. The offset is also capped at ±1.0 logit. |
| 3+ active opponents | The model covers multiway spots (feature 6), but the bot only calls it heads-up. Keep it that way. |
| `fixed_limit` | Fall back to `Profile.response`: the model was trained on no-limit sizes. |
| `pot_limit`, `raise_cap` | Unchanged: bets stay inside the training range. |
| Off-tree shoves | `frac` is capped at 4 and `due ≥ stack` is a feature. Fine as is. |
| Time bank | About 5 µs per predict, so no gating is needed. If `bank_remaining < 3.0 s`, skip the stab sizing loop, not the model. |
| Adaptive villains | The offset adapts within a round. If the ladder fold rate against our river bets drops below 0.55 after shipping, the field has adapted: revert the clamp to ±0.10. |

### 4.5 Ablation and verification
Freeze v5 as `field/v5.py` first, then run:

```bash
python3 research_modules/fold_benchmark.py hands
```
```bash
python3 bench.py candidate.py --vs field/v5.py --field soft --rounds 64 --jobs 3 --seed 61 --timeout 25
```
```bash
python3 bench.py candidate.py --vs field/v5.py --field tough --rounds 64 --jobs 3 --seed 61 --timeout 25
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
| Offline log-loss, all decisions (cross-validated) | ≤ 0.59, and below the bot's posterior on the newest 8 rounds |
| bb/100 diff, soft field | > 0 with t > 2 |
| bb/100 diff, tough field | ≥ −2 (floor rule) |
| Think time | < 1.2 s per round worst case; 0 errors and 0 timeouts at 10 ms and 25 ms |
| Ladder after shipping | Our in-position heads-up river bet share with tier < 0.48 rises from 0.25 to ≥ 0.40, while the villain fold rate against our river bets stays ≥ 0.55 (`research_modules/field_exploits.py hands`) |
