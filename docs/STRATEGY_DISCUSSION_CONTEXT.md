# Strategy discussion context (Sunday 15 Nov 2026, overnight)

This file summarises the strategy questions Rishik raised after the research handoffs, with the conclusions. Read `docs/COMPETITION_CONTEXT.md` first for the rules, roles and repo map.

## 1. PPO, CFR and CPO

**No dedicated literature review was run.** This is an assessment against our constraints, using sources already read.

| Term | What it is |
|---|---|
| **CPO** | Constrained Policy Optimization (Achiam et al., 2017): RL that maximises reward while keeping a cost under a limit, e.g. chips subject to "no big loss against strong bots". |
| **PPO** | Proximal Policy Optimization, the standard general-purpose RL method. "BPO" isn't a standard term, and was probably PPO (or CFR) misheard. |
| **CFR** | Counterfactual regret minimization, the poker equilibrium method behind Libratus and Pluribus. |

**Evidence from sources read:**
- **noregrets** (Pluribus-style, 2–6 players, 100 bb): a 4.3–16 GB CFR blueprint, and about 0.2 s of search per decision in Rust; 150 ms of search was harmful. That doesn't fit 200 KB, stdlib only and 25 ms, and it doesn't support 7–8 players.
- **rlcard:** no pretrained no-limit hold'em model, and its observation has no betting history.
- **deepbot-poker:** RL-style (a genetic algorithm with LSTMs) but the wrong format: 6-max sit-and-go with 1,500-chip stacks. Its weights are pickles, which are unsafe to load, and it would run at about 1–2 ms per step in pure Python.
- **ACPC history:** equilibrium bots won the head-to-head events; exploiters won the chip-count events. Imperial scores chips.

**Evaluation:**

| Approach | Verdict |
|---|---|
| Full CFR for 7–8 players | ❌ Too much compute and too big for the file. Equilibrium play isn't what wins a chip count against weak bots. |
| PPO or CPO from scratch overnight | ❌ A laptop and a pure-Python engine are far too little. It would also learn to beat our sparring bots, not the ladder. |
| Small models fitted to ladder data | ✅ Done. The fold model (log-loss 0.580 vs 0.670) and the river bluff-catch model (+7 to +8 bb/100 on held-out rounds). |
| Constrained knob search, CPO-style | ✅ Overnight option. Tune about 10 existing parameters with the cross-entropy method or evolution strategies, scored by paired benchmarks; reject anything that loses more than 2 bb/100 on any field. |

## 2. "Why train when we can take from successful bots?"
- **The successful bots here are private** (only the organisers see bot files). What we can take is their observable behaviour, and we did: the fold model, field profile and line-strength model are learned from 65,000 real hands against them.
- **Open-source winners are worse than our bot in this format.** Lucas Hsu's Fullhouse finalist, packaged, lost −100 bb/100 to our v3 on the soft field and tied on the tough one.
- **Use open-source constants as search ranges, not answers.** They're listed in `docs/OPEN_SOURCE_BOT_FEATURES.md`.
- **Sparring opponents don't need our constraints.** Full-strength Lucas with native `eval7` and a long thinking budget is fine as an opponent. But a strong opponent isn't the same as a representative one, and slow opponents cut the sample size.
- **Best extra sparring idea:** LLM-written bots generated the way other teams built theirs. That's the most realistic proxy for the field.

## 3. Beating teams that run auto-update loops

**Why plans have failed so far:** estimates came from models and assumptions, then got tested on fields that don't look like the ladder, with too few hands. The big-line margin was inconclusive, the downside margin was dropped, and packaged Lucas lost.

**Their weakness:** a 1,000-hand round has about ±20 bb/100 of luck, so update-on-results loops mostly chase noise. They update between rounds, but our bot can adapt within a round. LLM-written bots also keep mechanical sizing tells: 34 of 42 bet bigger with stronger hands.

**Our edge: ship only changes that pass these gates.**

| Gate | Test |
|---|---|
| **G1: exact replay check** | Run the *actual candidate bot.py* on logged ladder states and score the changed decisions with real outcomes. |
| **G2: paired bench** | At least 40,000 hands per arm; no field worse than −2 bb/100. |
| **G3: safety** | 0 errors and 0 timeouts at 10 ms and 25 ms; pot-limit, fixed-limit and raise-cap smoke tests. |

**Overnight plan:**
- **Ishan builds two candidates on v6:** A, the river call override; and B, the 3-bet defence fix (`price ≤ 0.33` makes JJ/TT/AQs fold to a 9 bb 3-bet).
- **Claude builds the G1 replay checker.**
- **Order:** G1, then G2 overnight (A, B and A+B vs v6 on tight, mixed and ladder-like fields), then pick the best candidate that passes. If nothing passes, keep v6.
- **Upload before 09:00** if the help desk confirms the window.

**Sunday rules:**
- **Judge by decision-level checks, not one round's bb/100:**
  - the override fires about 2–3 times per 1,000 hands, and the calls it folds are losers;
  - our fold-to-3-bet drops from about 0.85.
- **Roll back** on any error or timeout, or if those checks show the change misfiring.
- **Watch the top-2 chip race at our table.**
- **No new ideas after 10:30.**

**Nothing guarantees a win.** The final is 5,000 hands with about ±10 bb/100 of luck.

## 4. Game theory and dynamic strategy (the advisor's framing)

The advisor's quote matches Thorp's Fullhouse post-mortem: "the real edge was reading the field". The framing fits our format: chip scoring, a predictable and mostly LLM-written field, and Sunday tables mixed across ranks.

**Three layers:**
1. **A baseline that's hard to exploit.** Fix the leaks strong bots attack first: the 3-bet over-fold and paying off big river bets.
2. **Field exploits built into the defaults:** fold more to big river bets (river override) and bet more into a field that folds (fold model).
3. **In-round adaptation per seat, capped.** Population prior plus per-seat shrinkage, with a cap of about ±0.20.

**Thorp's warning:** he made the finals, then was "ground down" by bots exploiting his over-folding. Keep the caps tight in the final.

**Status:** predicting the field is done. Tuning our bot to exploit it is about half done, and execution is the gap.

## 5. What the bot can see during a round
- **In `act(state)`:** the full `history` of this hand (seat, street, action, amount), `button`, `stacks`, `bets`, `folded`, `pot`, `to_call`, legal raise range, and the betting format.
- **In `on_hand_end(summary)`:** the full `history`, `board`, `shown` (hole cards of everyone who reached showdown) and `winners`.
- **Not visible:** team names; cards of players who folded or didn't reach showdown; anything from earlier rounds, since a fresh Agent is created each round.
- **Seats are fixed within a round,** so the bot can learn each seat over 1,000 hands: frequencies, sizing tells and showdown evidence. `Profile` already does this.
- **The limit is sample size:** a few hundred decisions and 20–40 showdowns per seat. That's why the models start from a population prior and shift toward each seat as evidence builds.

## 6. Time: 25 ms per decision, 10 s bank
- **The live rule is 25 ms per decision** (confirmed on the rules page; the kit README's 10 ms is out of date).
- **The bank is 10 s of total thinking per round.** If it runs dry, every remaining decision in the round is auto-played as check or fold. With about 2,000–3,000 decisions per round, that averages 3–5 ms each.
- **The live bot uses about 1.8–2.5 s per round, so about 7 s goes unused.** The `allowance` ladder in `act()` already cuts thinking time as the bank drains.
- **More thinking fixes noise, not bias.** Equity uses only about 66–88 Monte Carlo samples (±5 points of noise), against margins of 1.5–4 points. But the biggest leaks come from wrong range assumptions, which more samples don't fix. Ishan's 32-seed re-run flipped only 1 of 5 losing decisions, in 4 of 32 runs.
- **Proposal, adaptive sampling:**
  - keep sampling only when the decision is close (equity within about 2 noise-widths of the threshold) and the pot is over 15 bb;
  - spend up to about 8–10 ms on those;
  - cap total bank use at about 6 s.
  
  Expected value: +0.5 to +2 bb/100. Priority 3, after the river override and the 3-bet fix.

## 7. Priority list for Sunday
1. **River call override:** +7 to +8 bb/100, measured on held-out rounds. Spec: `docs/BETTING_PATTERNS_AND_PREFLOP.md`.
2. **3-bet defence fix:** about +1.6 bb/100, a model estimate.
3. **Ishan's existing candidates:** fold-model river sizing, and the Scout 1 call margin re-run with a 0.18 prior. Adaptive sampling also sits at this level.
4. **Big-blind defence and the overnight preflop knob search.**
