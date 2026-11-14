# Predicting the field

For Ishan. The idea we're testing: a bot isn't only playing poker, it's playing the population of bots the other teams wrote, so predict that population and exploit it.

- **Data:** our 44 ladder rounds (44,000 hands; practice rounds 7–17 and counted rounds 1–33), plus the public standings at round 36 of 54 (Sat 18:00).
- **Reproduce:**
  ```bash
  python3 research_modules/field_profile.py hands
  ```
  ```bash
  python3 research_modules/field_exploits.py hands
  ```
- Raw hands stay in the ignored `hands/` folder.

## 1. The format makes field prediction pay

- **Scoring is chips** (bb/100). As in the ACPC total-bankroll events, chips taken from weak entries count as much as chips taken from strong ones. In 2012, Little.Rock won the no-limit total-bankroll event by "taking a lot of chips from some of the weaker no-limit entries" ([IEEE Spectrum](https://spectrum.ieee.org/champions-declared-in-ai-poker-tournament)).
- **Sunday tables are predictable.** Saturday's ranking is "dealt across Sunday's tables like cards, so each table mixes strong and weak bots". Each bucket table scores from zero, and **only the top 2 by chips reach the final** ([rules](https://imperialaihack.com/pokerbots)).
  - We're 34th of 39 (−15.3 bb/100, v5).
  - So our table will probably hold one bot from each rank band: one of the top 5 (+27 to +56 bb/100), one from ranks 6–10, and so on down to one of Joca / AIl IN / Anton / clanker.
  - To reach the final we must out-chip the top-5 and the 6–10 bot at our own table.
- **The time limit is 25 ms per decision** on the live rules (10 s bank per round). Older docs say 10 ms.

## 2. What the field looks like

- **Composition:** 41 opponents appear in our rounds. Weighted by seats, they are 65% TAG, 16% nit, 8% tight-passive and 11% LAG. There are no real calling stations and only one near-maniac (ediz_slow, VPIP 0.77).
- **The bots change during the day.** The leaders are on v25 (Gherkers), v21 (matcha) and v17 (Durahim).
  - Within-name drift is large: WBot's fold-to-bet went 0.29 → 0.57 and its postflop raise rate 0.38 → 0.70; Joca's VPIP went 0.72 → 0.13.
  - So per-name priors from old rounds are unreliable. Use population priors plus adaptation within the round.
- **Bots can't see names in play** (`info` has only seat, number of players and hands), so in-game adaptation has to be per seat.

### Our style against the field (counted v4/v5 rounds for us)

| Stat | **Us** | Top 5 ranked | Ranks 6–15 | Everyone else |
|---|---|---|---|---|
| VPIP / PFR | 0.21 / 0.16 | 0.28 / 0.20 | 0.24 / 0.15 | 0.26 / 0.16 |
| 3-bet | **0.05** | 0.10 | 0.06 | 0.09 |
| Fold to a 3-bet | **0.83** | 0.57 | 0.54 | 0.40 |
| Flop c-bet | **0.33** | 0.74 | 0.69 | 0.76 |
| Postflop raise rate | **0.19** | 0.36 | 0.37 | 0.33 |
| Fold to a postflop bet | **0.27** | 0.52 | 0.47 | 0.46 |
| Fold to a river bet | 0.39 | 0.57 | 0.45 | 0.47 |

**Read:**
- The winning bots on this ladder bet often, fold to bets about half the time, and 3-bet more.
- We're the opposite: passive postflop, sticky when bet into, and tight against preflop aggression.
- This matches the Husky Hold'em benchmark, where LLM-written 6-player bots that played "balanced or aggressive" ranked top and "defensive" ones ranked lower ([NeurIPS 2025 workshop](https://neurips.cc/virtual/2025/122372)).
- It also matches Thorp's Fullhouse finals post-mortem: he was "ground down by bots [that] exploited the over-folding weakness".

### Who takes our chips

Our net result is split across the seats with the opposite result in each hand.

| Takes from us | bb/100 to them | Style | Rank |
|---|---|---|---|
| Attention Is All In | +15.1 | TAG, folds 0.65 to bets | 2 |
| Resonance Qt | +14.5 | TAG | 4 |
| pokermon | +14.4 | TAG, folds 0.73 to bets | 19 |
| Gherkers | +14.2 | TAG, PFR 0.28, 3-bet 0.15 | 1 |
| Anker Batteries | +13.4 | TAG | 10 |
| Durahim 1453 | +10.5 | TAG | 20 |

| We take from | bb/100 to us | Style |
|---|---|---|
| ediz_slow | +58.8 | VPIP 0.77 |
| Joca | +27.1 | LAG, VPIP 0.42 |
| FisherMen | +11.0 | loose |
| ND | +7.9 | tight-passive |
| Lehman Brothers | +8.5 | LAG |

**Pattern:** we beat loose bots and lose about 14 bb/100 to every tight-aggressive one. A mixed Sunday table makes both matter. Extraction from the bottom bot pays for the losses to the top two.

## 3. Population tendencies against bot.py's prior constants

| Quantity | Field (measured) | bot.py assumes |
|---|---|---|
| Fold to any postflop bet | 0.47 overall, **strongly size-dependent**: flop 0.29 / 0.46 / 0.61 for ≤⅓ / ⅓–⅔ / >⅔ pot | flat 0.47 prior; size only on the river |
| Fold to **our** river bets, heads-up | **0.61** (⅓–⅔ pot, n = 359), **0.68** (>⅔, n = 200) | about 0.44–0.51 |
| Fold to a heads-up river bet after checking | **0.66** (n = 1,255) | — |
| Shown hand after ≥ 2 big streets incl. river, **when we called** | weak (below top pair) **0.18**, below two pair 0.59 (n = 249) | `SCOUT_CYCLE_1` prior 0.15 ✓ |
| Our weak (tier < 0.48) calls in those spots | **82 calls, won 12%** | — |

The offline fold model in `docs/ML_SCOUT_CYCLE_2.md` replaces the flat prior with a measured population curve:
- log-loss 0.580 vs 0.670 for the bot's posterior;
- on our heads-up river bets, the bot under-predicts folds by 9 points.

## 4. Exploits, ranked

Estimates assume the field does not adapt within a round. Most bots appear to be static threshold bots, but some update between rounds.

1. **Stop paying off big multi-street lines with weak hands.** Spec: `docs/SCOUT_CYCLE_1.md`.
   - Evidence: villains show a hand below top pair only 18% of the time when we call; our weak calls won 12%.
   - Largest lever: about −18.7 bb/100 in the leak subset; expected +3 to +7 bb/100.
   - Gate it by tier, so value calls against Joca-type bots survive.
   - Ishan's pilot (`research_modules/build_bigline_candidate.py`) was inconclusive: +2.9 ± 2.5 tight seven, −1.4 ± 3.6 mixed seven, −0.8 ± 4.4 mixed eight. It used a **30% weak-showdown prior**.
     - That matches the field-wide rate (0.30 over 1,172 big-line showdowns), but **when we are the caller the rate is 0.18**.
     - If the pilot keeps Scout 1's `(1 − 2·b̂)` scaling, 0.30 gives 0.40× the margin and 0.18 gives 0.64×. Worth one re-run with 0.18.
2. **Bet more into a field that folds.** Each sub-item is an estimate from logged spots:
   - **River, in position, checked to us, tier < 0.48.**
     - We check back 344 times (75% of these spots).
     - Our bets in those spots made 0.78–0.83 × pot from the river on, against 0.37–0.49 × pot for checks.
     - Expected **+1.5 to +2 bb/100**.
     - Drive it with `FoldModel` in `river_sizing`.
   - **Flop c-bet.**
     - We c-bet 0.33 against the field's 0.74.
     - Villains fold 55% to our heads-up c-bets, and the model predicts 0.56 fold to a half-pot stab against a 0.33 break-even.
     - Expected **+1 to +1.5 bb/100**.
     - Implement as stab arm (b) in `ML_SCOUT_CYCLE_2` §4.3.
3. **Out of position on the river with a weak pair, check-calling is the leak, not checking.**
   - In 409 spots our value from the river on was only 0.12 × pot, because we check, call and lose.
   - Covered by item 1's margin. Don't add OOP river leads; the evidence there is thin.
4. **Preflop: we fold to 3-bets 0.83 against the top bots' 0.57, and 3-bet half as often.**
   - Untested here and lower confidence, but it's the same passive pattern.
   - A/B a modest 3-bet-defence widening only after items 1–2.
5. **Keep farming the weak bots.**
   - Our profit comes from about 2 loose bots per table.
   - None of the changes above should cut value lines against high-VPIP seats.
   - The fold model's per-seat offset and Scout 1's seat-level bluff estimate do this automatically.

## 5. What other competitions found

- **Thorp, Fullhouse 2026 finalist** (Farhad Chichgar's LinkedIn post, read through a reshare):
  - He framed the event as "a game-theory problem, i.e. the real edge was reading the field".
  - To predict the field, he built a throwaway naive bot to see what a default entry looked like, and "surveyed public Fullhouse repos to gauge the field".
  - He expected "mostly simple one-shot LLM submissions and straightforward Game Theory Optimal (GTO) attempts".
  - His round-1 plan: a deliberately simple baseline to clear the early field and collect hand data.
  - His round-2 plan: a capped opponent-modelling layer, "looser against loose players, tighter against cautious ones".
  - Failure: over-folding in close spots, which finals bots exploited. His patch widened bluff-catching.
  - **The lesson cuts both ways for us:** we must not over-fold to the strong bots, and we should fold more only where the shown-hand evidence says so (item 1).
- **Husky Hold'em** (NeurIPS 2025 workshop; [repo](https://github.com/NousResearch/huskyholdem-bench)):
  - Setup: LLM-written bots, 6 players, 1,000 hands, five rounds of self-refinement.
  - Aggressive or balanced bots ranked top; Claude 4 Sonnet topped the leaderboard.
  - The paper itself was behind a bot check, so only the abstract was read.
- **ACPC 2012** ([IEEE Spectrum](https://spectrum.ieee.org/champions-declared-in-ai-poker-tournament)):
  - Total bankroll rewards exploiting weak entries; instant-runoff favoured near-equilibrium bots.
  - Hyperborean's exploitation strategies, generated on the fly, were often worse than playing its equilibrium against near-equilibrium opponents. So cap exploitation against strong seats.
- **Bard, Johanson, Burch and Bowling, "Online Implicit Agent Modelling"**, AAMAS 2013 ([abstract](https://webdocs.cs.ualberta.ca/~bowling/publications/b2hd-13aamas-implicitmodelling.html)):
  - Instead of modelling every parameter of an opponent, estimate online how well a fixed portfolio of precomputed responses is doing against them.
  - This fits a 1,000-hand round better than fitting full opponent models.
  - `research_modules/toolkit.py` `Portfolio` (Exp4, 2% floor) is already built for this. The PDF redirected off-site and was not read.

## 6. Sunday plan for predicting our own table

1. **Saturday after 19:25:** re-run `fetch_hands.py`, `field_profile.py` and `fold_benchmark.py` on all counted rounds, then refit `FOLD_W`.
2. **Sunday, first bucket rounds (09:00–10:00):** our table's lineup becomes known from the replays. Profile those 6–7 bots with `field_profile.py`, restricted to Sunday files.
3. **Around 10:30:** refit the fold model on our table's Sunday rounds plus Saturday, with recent rounds weighted higher. Upload only if paired bench and the offline log-loss both pass. **Uploads close 12:00.**
4. **Watch the top-2 race at our table**, not our absolute bb/100. Chips from the bottom bot count the same as chips from the top bot.
5. **Make the bench look like the ladder.** The local fields (`soft`, `tough`, `mixed`, `tight`) are scripted personas, not this population. That may be why exploit candidates come out inconclusive locally.
   - Build one persona from §2–3: VPIP 0.24, PFR 0.16, flop c-bet 0.70, postflop raise rate 0.35, and size-dependent folding taken from `FoldModel` (about 0.29 / 0.46 / 0.61 to small / medium / big flop bets).
   - Seat 5–6 copies of it plus one loose bot (VPIP 0.42+) to mimic a dealt Sunday table.
