# Features from successful open-source poker bots

This is a research file for Ishan. Everything in it was read from the bots' own repositories or write-ups: Lucas Hsu's source directly, the others through web reads. Results are **self-reported** unless marked otherwise. Nothing here has been tested in our engine except where noted.

## Sources

| Bot | Result | Format | Evidence | Read |
|---|---|---|---|---|
| **Lucas Hsu, `v16_squeeze_C_metacap`** ([repo](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo)) | 5th, Fullhouse 2026 International Championship (qualified from 500+) | Multiplayer no-limit hold'em (6-max), Python, 2 s per action | Own harness: 625 matches per bot across 5 opponent presets with paired seeds; 21,273 live qualifier/finals hands | README, finals plan, the full bot source (local copy, SHA `ffa1ac50…`) |
| **Thorp, Farhad Chichgar** ([ZealousEar/PokerBot](https://github.com/ZealousEar/PokerBot)) | Fullhouse 2026 finalist, top 40 in the finals | 6-max no-limit, Python 3.10, 2 s per decision | No bb/100 published (private harness); one over-fold probe | README, `src/opponent_model.py` (`main` = post-finals patch; the finals branch was not read) |
| **noregrets, Conor Armstrong** ([repo](https://github.com/conorarmstrong/noregrets)) | Research bot, no competition result | 2–6-max no-limit, 100bb reset every hand, Rust | Extensive paired ablations in mbb/hand, a Slumbot match, AIVAT | Full README (51k characters; the repo says it is "not the current version") |
| **Heyo999** ([blog](https://heyo392.github.io/blog.html?post=pokerbots)) | Won MIT Pokerbots 2026 | Heads-up, 3-card discard variant, 200bb | Narrative only | Full post (see `docs/ML_STRATEGY_RESEARCH.md`) |
| **HPI Showdown 2025 winners** ([repo](https://github.com/HPI-Poker/competition-2025-winners)) | 1st Graph von Monte Carlo, 2nd Harry (3rd's code missing) | Heads-up no-limit, 60 s per 1,000 hands | No numbers | `main.cpp` (Graph), `player.py` (Harry) |
| **CSC4444 course winner** ([repo](https://github.com/vekovius/AI-Texas-Holdem-CSC4444)) | "WINNING" per its title only | Unstated | No numbers; "expected performance" claims in docstrings | Tracker, GTO and exploiter agents |
| **MIT 2017 winner, Fro116** ([repo](https://github.com/Fro116/Pokerbots)) | Won MIT Pokerbots 2017 | MIT variant (not stated in the README) | — | README only; the strategy PDF had no extractable text. C++/Java CFR, so not portable |
| **Husky Hold'em** (NeurIPS 2025 workshop) | Benchmark of 6-player bots written by LLMs | 6-player | Abstract only: top bots played "balanced or aggressive", lower ones "defensively" | Paper and data not reachable (OpenReview browser check) |

**Formats differ from ours.** Fullhouse matches tracked busts and first place, so its stacks weren't reset every hand. MIT and HPI are heads-up. Only noregrets matches our 100bb reset-every-hand structure, and none matches 7–8 seats.

## Cross-source lessons (where finalists agree or disagree)

1. **Broad exploit overlays tend to backfire; small, rare, value-only adjustments survive.**
   - Lucas rejected every broad overlay (V8/V9 board and opponent exploits, V11 read-driven exploit engine, V12 c-bet balance, broad value acceleration, a pressure package). His words: "Broad exploit overlays bleed." What he kept:
     - a correctness fix (postflop position);
     - nut-region value sizing;
     - a premium-only squeeze;
     - rare "capped-line punishers".
   - Thorp *kept* an exploit overlay, capped at ±0.20 shift with a 30-hand warm-up, and concluded the shipped build was too cautious: it "folded too often in close spots" against balanced fields.
2. **Over-folding was the common leak.**
   - Thorp's patch lowered its call-equity buffer from 0.03 to 0.015. In the 0.45–0.65 equity tier this moved fold frequency from 67.9% to 60.7% (sample size not stated).
   - Lucas's showdown audit, 922 revealed hands: medium-strength hands in pots of 10k or more won +950k chips. His conclusion: "Do not globally avoid big pots."
   - Filters built for specific leak spots, e.g. top pair in huge pots or "fake two pair" on paired boards, *lost* EV.
3. **Board-aware range narrowing is risky without calibration.** Lucas disabled it ("dangerous without reliable calibration").
4. **A coarse bet-size menu is better.** noregrets' coarse postflop menu (50% / 100% / all-in first-in) cut exploitability by 303 ± 100 mbb/hand on 8 of 8 seeds and ran 1.3× faster. Its wider menu showed no effect.
5. **Multiway leaks dominate.** noregrets' blueprint leaked +929 ± 319 mbb/hand in multiway pots, against a local-best-response probe. Online search cut that by 186 ± 98.
6. **Evaluation discipline** (Lucas):
   - paired seeds;
   - one change per candidate;
   - a "floor rule": a high mean is rejected if it loses to the balanced or the barrel-heavy preset;
   - a determinism check (identical bots must give exactly 0 difference);
   - "Small effects around 1 bb/100 need many seed bases."
   - noregrets: duplicate deals with seat rotation, plus AIVAT, which halved the confidence interval at equal hand counts.

## Features worth porting, with exact logic

### A. Lucas's kept features (source read directly)

**Measured:** final bot 36.36 bb/100 vs 34.46 for the baseline `v16_ship`, a paired difference of +1.90 bb/100 (t ≈ 2.77) on his harness.

1. **Nut-region value sizing** (`_v16_nutvalue_sizing`; `posfix_nutvalue` alone was +1.62 over the baseline).
   - Postflop only, and only for these buckets: full house or better, nut flush, or a set. A set doesn't qualify if board danger ≥ 3 or the board has four to a straight or four to a flush.
   - SPR ≤ 2.2: shove.
   - Checked to us with full house+ / nut flush: bet 1.05× pot.
   - Facing a bet with full house+ / nut flush: raise to 1.15× pot.
2. **Premium squeeze** (`_v16_premium_squeeze_action`).
   - Only with AA, KK, QQ or AKs; only facing exactly one raise plus at least one caller; never when facing a jam.
   - Size: max(open × (4 + callers), open + 0.9 × pot).
   - Its realized effect was tiny because "the trigger rarely fired".
3. **Capped-line punishers** (`_v16_metacap`, value only):
   - **Limp punish:** AA/KK/QQ/AKs against limpers with no raise → raise to (5 + limpers) bb.
   - **Min-raise punish:** AA/KK/QQ/AKs against a single open of at most 2.2 bb → 3-bet to 4.8× the open.
   - **Tiny-donk punish** (flop/turn): facing a bet ≤ 20% pot with a clean overpair, real two pair, a set (not if board danger ≥ 3), nut flush or full house+ → raise to 0.70× pot.
   - **River block punish:** facing a bet ≤ 25% pot with full house+ or nut flush → shove if SPR ≤ 2.4, else raise to 1.15× pot.
   - The extra sub-variants were "identical in realized results".
4. **River under-bluff fold** (`river_underbluff_fold`, enabled in the final bot).
   - Facing a river bet ≥ 0.66× pot from a lone villain with at least 12 observed actions and a raise rate (raises + all-ins over actions) ≤ 0.18, raise the required equity by +0.04, or +0.06 when facing a raise.
   - It never fires against maniacs. No separate measurement was published.
5. **Raise sanitizer:** an illegal check while facing a bet becomes a fold; raise amounts are clamped. Our bot already clamps.

### B. Thorp's bounded opponent overlay (`src/opponent_model.py`)

- **Stats per seat:** VPIP, PFR, AF and fold-to-c-bet.
  - Defaults: VPIP 0.27, PFR 0.20, AF 1.4, fold-to-c-bet 0.50.
  - Overlay is zero for the first `WARMUP_HANDS = 30`.
- **Types:** tight if VPIP < 0.22; aggressive if AF > 2.0 or PFR > 0.18.
- **Seven shift keys:** `widen_open`, `cbet_bluff_more`, `value_thinner`, `bluff_catch_less`, `tighten_open`, `fold_to_pressure_less`, `value_widen_vs_aggro`.
  - Each is clipped to `MAX_DEVIATION_PP = ±0.20`.
  - Optional cluster priors are clipped to the same cap.
- **The author's verdict:** too cautious against balanced fields. Adopt the *cap and warm-up* idea, not the cautious defaults.

### C. noregrets (measured, but in mbb/hand against Slumbot, heads-up, or with search)

- **Range tracker:** each seat's 1,326-combo range is Bayes-updated after every action, "with a 2% floor per observed action". That is the verified floor value, not the 0.15 claimed in the earlier paste.
- **Belief widening against foreign bots:** reported as +310 mbb/hand against Slumbot. The mechanism isn't described.
- **Off-tree bets:** mapped to the nearest menu size *in log space*.
- **Coarse postflop menu:** 50% / 100% / all-in first-in (see lesson 4).
- **Not portable here:**
  - search (about 0.2 s per decision in Rust; 150 ms search was *harmful*);
  - the blueprint (4.3–16 GB);
  - the value net.

### D. HPI heads-up winners (simple, but they won)

- **Graph von Monte Carlo (1st):**
  - Monte Carlo equity with a time budget of (clock − 1) / rounds left / 1.8.
  - Preflop: raise if equity > 0.45.
  - Postflop: bet 1.67× / 2× / 3× the pip at equity ≥ 0.55 / 0.6 / 0.7.
  - Call if equity − 0.001 × (bet difference) ≥ 0.5. Never re-raise.
- **Harry (2nd):**
  - 169-class preflop table with **randomized thresholds** each hand: open the top 20% ± 2 classes.
  - Open size uniform(2, 2.5) × min-raise; 3-bet size uniform(3, 4) × min-raise.
  - Board "heaviness" score: flush draw +3, straight draw +3, paired +2; heavy if ≥ 5. Flop bet 0.75× pot on heavy boards, 0.3× on light ones.
  - Turn bet uniform(0.6, 1)× pot.
  - Raise with probability equal to hand strength.
- **Both** used a "can win by folding" lock: fold out the rest of the match once ahead. That suits match-win scoring and **does not apply** to Imperial's bb/100 scoring.

### E. CSC4444 winner (weak evidence; bugs noted)

- **Exploiter agent:**
  - Aggression = 2.0 + 2.0 × (0.25 − VPIP) + 0.5 × (1.5 − AF) + 1.5 × (fold-to-c-bet − 0.5), clamped to [1, 3].
  - Bluff rate = 0.35 × (1 + 2 × (fold-to-c-bet − 0.5)), × 1.4 in late position, × 0.6 multiway, capped at 0.65.
- **Bugs:** its VPIP counts postflop actions, and its fold-to-c-bet is a placeholder (the c-bet counters are never filled). Don't port its labels.

## Suggested A/B queue for our bot

Ordered by evidence strength and fit. Each is one change per `bench.py --vs` paired run, with a floor check on the tough field.

1. **Nut-region value sizing** (A1): Lucas's single largest kept gain.
2. **Capped-line punishers** (A3) and the **premium squeeze** (A2): rare, value-only, low risk.
3. **River under-bluff fold** (A4). Our `Profile.weak_showdown` / `river_response` already reads river aggression, so compare against it rather than stacking both.
4. **Call-buffer check:** both finalists found over-folding, Thorp measurably. Test lowering our marginal call margin a step, then confirm on the soft field.
5. **Exploit cap and warm-up** (B): clip any read-driven shift to a fixed maximum and switch it on only after about 30 hands. This agrees with the confidence-gating literature (`research_modules/toolkit.py` `ExploitGate`).
6. **Coarse own-bet menu** (C) and **log-space off-tree mapping**: `research_modules/toolkit.py` `translate`, or nearest size in log space.
7. **Randomized open and 3-bet sizes** (Harry): cheap protection against size reading by adaptive bots.

**Not recommended:**
- board-aware range narrowing, broad exploit overlays, or global big-pot avoidance (rejected by Lucas's tests);
- "win by folding" locks (wrong objective for bb/100);
- the CSC profile labels (buggy).
