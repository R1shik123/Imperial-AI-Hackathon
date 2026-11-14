# Opponent betting patterns and preflop optimisation

For Ishan. This is research plus build plans; bot.py is untouched.

- **Data:** all 65 of our rounds (Saturday practice rounds plus counted rounds 1–54).
- **Scripts (stdlib only):**
  - `research_modules/line_strength.py`: line strength and the bluff-catch model.
  - `preflop_field.py`: field preflop stats and our preflop results.
  - `preflop_br.py`: offline preflop best responses.

## Part 1. Reading the field's betting patterns

### Findings
**1. River bet size is a strength tell across the field.** These are villain river bets where the bettor was shown at showdown (n = 3,887):

| River bet | n | Weak (below top pair) | Medium | Two pair to set | Straight+ |
|---|---|---|---|---|---|
| < 0.4 pot | 1,541 | **0.50** | 0.34 | 0.08 | 0.09 |
| 0.4–0.75 pot | 1,438 | 0.37 | 0.34 | 0.13 | 0.16 |
| 0.75–1.1 pot | 720 | **0.05** | 0.35 | 0.24 | 0.35 |
| > 1.1 pot (overbet) | 188 | 0.10 | 0.25 | 0.22 | **0.44** |
| River raise (facing a bet) | 386 | 0.12 | 0.24 | 0.23 | **0.42** |

- **34 of 42 bots bet bigger with stronger hands** (rank correlation > 0.1).
- Several are almost mechanical. Chinese people can fly: weak 71% of the time on small bets, 2% on big ones. WBot: 62% vs 8%. GamesGone: 67% vs 4%. Astra La Vista: 51% vs 4%.
- **Most bots use few sizes:** for most bots, three sizes cover 60–85% of their river bets.

**2. A bluff-catch model built on this beats the bot's river calls.**
- **What it predicts:** P(caller wins), from the caller's made tier, the price, the bettor's size, earlier big streets, whether it's a raise or all-in, board texture, and the bettor's in-round history.
- **Training data:** 3,689 heads-up river calls that ended the betting, with both hands shown.
- **Accuracy:** log-loss 0.592 vs 0.632 using only hand and price; AUC 0.745 vs 0.697.
- **Counterfactual** on our own 929 such calls, where folding instead of calling is an exact counterfactual and the bettor was shown 929 of 929 times:

| Test | Calls folded | Winners among them | Chips saved |
|---|---|---|---|
| 4-fold by round, all 65 rounds | 223 | 32 | **+5,387 bb ≈ +8.3 bb/100** |
| Trained before round 39, tested on rounds 39–54 | 42 | 7 | **+1,164 bb ≈ +7.3 bb/100** (+8.5 at margin 0.03) |

### Build plan (Ishan)
1. **Export the weights.** `python3 research_modules/line_strength.py hands` prints `full-data weights` (14 numbers) for a logistic regression over 13 features. Build the feature function exactly as in `line_strength.main` (the `x` list).
2. **Track the bettor's history per round.** Add two per-seat counters, updated in `on_hand_end`: river bets made, and shown-weak after a river bet. They mirror `stat` in the script.
3. **Add a heads-up river call override.** After the existing equity check passes, fold if `p_win < price + 0.03`.
   - Apply it only heads-up, and only when this call would end the betting.
   - Cap it: never fold a hand of tier ≥ 0.93 (sets and better).
4. **Test it.** Paired bench on mixed / tight / ladder-like fields, with the floor rule. On the live replays, re-run the counterfactual on every new round: `python3 research_modules/line_strength.py hands`.
5. **Next:** the same model for turn calls. It isn't a clean counterfactual there, because the hand continues after the call, so it needs a paired bench.

## Part 2. Preflop

### Findings
**1. We over-fold to 3-bets.** Fold rate after our open gets 3-bet:

| Position | Us | Top 5 | Field |
|---|---|---|---|
| EP | 0.83 | 0.46 | 0.47 |
| HJ | 0.87 | 0.54 | 0.56 |
| CO | 0.92 | 0.68 | 0.64 |
| BTN | 0.94 | 0.71 | 0.72 |

**Cause, from a code read plus synthetic states:**
- `choose_preflop` defends JJ / TT / AQs only when `price ≤ 0.33`.
- The field's median 3-bet is 9 bb against our 2.6 bb open. That's a call of 6.4 bb into a pot that makes the price **0.346**.
- So **JJ, TT and AQs fold to a standard 3-bet**, and only AA / KK / QQ / AK continue.

**Best response:** every class our bot folds that has an equity edge, computed against the field's *shown* 3-bet hands (which overstate their strength). Each is +1.3 to +3.8 bb per spot at realization 0.75 and 0.9:

| Spot | Should call |
|---|---|
| EP open, CO 3-bets | AQo, 99, KQs, AJs, AJo, ATs, ATo |
| CO open, BTN 3-bets | AQo, AJs, 99, 88, 77, 66, ATs, KQs, KJs, AJo, A9s, ATo |
| BTN open, BB 3-bets | JJ, TT, AQs, AQo, AJs, 99, 88, 77, KQs, ATs, AJo |

- **Size of the leak:** we faced 3,503 3-bets (5.4 per 100 hands) and folded a should-call hand 529 times. Calling those is worth an estimated **+1.6 bb/100**.

**2. Big-blind defence is too tight:** we fold to opens 76% of the time, against 53% for the top 5. Under pessimistic assumptions, the best-response calls to add against a BTN open are A8o, A7o, K7s, K9o, K8o, 66–22. Against a CO open: A8o, 44. Each is worth +0.3 to +0.6 bb.

**3. Light 3-bets aren't robust yet.**
- With the measured fold-to-3-bet rates (0.64 against CO opens, 0.72 against BTN opens), 3-betting almost any hand looks profitable.
- Lower those rates by 0.15 (assuming the field adapts) and add 0.05 to their 4-bet rate, and none survive.
- **Don't widen 3-bets on the model alone.** Tune them overnight on the bench (below).

**4. The button flat-call leak is confirmed.** Strong hands lost −2.97 bb per hand (n = 264) and medium hands −2.08 bb (n = 262) when we flatted on the BTN; 3-betting the strong hands lost only −0.26. Moving the strong flats to 3-bets goes in the overnight search, not as a hard change.

### Build plan (Ishan)
1. **Tonight, low risk.** In the `len(raises) == 2` defend branch:
   - replace `price ≤ 0.33` with `price ≤ 0.37`;
   - extend the defend sets to the "should call" table above, by the opener's position.
   - Test: paired bench on tight seven, mixed eight and ladder-like fields.
   - Then look at the replays and expect our fold-to-3-bet to drop from about 0.85 toward 0.6.
2. **BB defence:** add the call list from finding 2 to the BB branch against late-position opens. Test it the same way.
3. **Overnight constrained search** (Ishan's machine or a Codespace). The knobs:
   - 3-bet value set and 3-bet bluff probability, `bluff_chance` (currently `(fold − 0.58) × 0.9`, capped at 0.22);
   - BTN flat threshold vs 3-bet;
   - BB defence threshold;
   - `_PF_OPEN` per position.

   Ranges come from `docs/OPEN_SOURCE_BOT_FEATURES.md`. Run 40,000+ paired hands per arm, and reject any arm that loses more than 2 bb/100 on any field. Start from the best-response table, not from the current values.
4. **Sunday morning:** re-run `preflop_field.py` on our bucket table's rounds. If our table's fold-to-3-bet differs from the population's by more than 0.1, recompute `preflop_br.py`.

## Priority for Sunday, with estimated value
1. River call override (Part 1): **+7 to +8 bb/100**, measured on held-out rounds.
2. 3-bet defence fix (Part 2.1): **+1.6 bb/100**, a model estimate.
3. Fold-model river sizing (Ishan's candidate) and the Scout 1 call margin with the 0.18 prior.
4. BB defence and the overnight preflop search.
