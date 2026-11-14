# Paper review: findings and claim checks

**Scope.** These are the 11 papers from the pasted reading list (Libratus is listed once, under its DOI). Each was read in full. The review records:

- what each paper actually shows,
- the numbers that matter for our format (7–8-player no-limit hold'em, 100bb reset every hand, 1,000-hand rounds against the same opponents, 10 ms per decision, 10 s per round, pure-Python stdlib, 200 KB, 512 MB, 1 core),
- a verdict on each claim made about the paper in the pasted summary.

This is a research record only. It contains no architecture proposal.

**How the papers were read.** All PDFs were downloaded from author or arXiv hosts. Text was extracted locally with macOS PDFKit and read line by line. Where the text layer was garbled, the page images were read instead.

**References.** "§" means a section of the paper, "p." its printed page, "App." an appendix. Quotes are kept under 15 words.

**Verdict scale:** Accurate / Partly accurate / Overstated / Wrong.

## Access summary

| # | Paper | Read | Access notes |
|---|---|---|---|
| 1 | Billings, Peña, Schaeffer, Szafron 1999, AAAI, *Using Probabilistic Knowledge and Simulation to Play Poker* | Full (7 pp) | Clean text |
| 2 | Billings, Davidson, Schaeffer, Szafron 2002, AIJ 134, *The Challenge of Poker* | Full (45 pp) | Text layer garbled, so read from page images. This is the 22 June 2001 preprint, and page numbers are the preprint's. Fig. 7 input nodes are unlabelled. The win rates in Figs. 8–9 come from the legends, and their hand counts are read off the axes. |
| 3 | Southey et al. 2005 (UAI; arXiv 1207.1411), *Bayes' Bluff* | Full (9 pp) | Clean |
| 4 | Ganzfried & Sandholm 2011, AAMAS, *Game Theory-Based Opponent Modeling…* (DBBR) | Full (8 pp) | Clean. Fig. 1 is an image (captions only). |
| 5 | Johanson, Zinkevich, Bowling 2007, NIPS, *Computing Robust Counter-Strategies* (RNR) | Full (9 pp incl. appendix) | Clean. Fig. 1 axis labels only. |
| 6 | Ganzfried, Wang, Chiswick 2022 (arXiv 2212.06027 v4), *Opponent Modeling in Multiplayer Imperfect-Information Games* | Full (12 pp) | Clean (PDF text plus the HTML version) |
| 7 | Rubin & Watson 2011, AIJ 175, *Computer Poker: A Review* | Full (30 pp) | Exponents flattened (10^18 shows as "1018"). Some equations scrambled (pot odds Eq. 3, EGT Eq. 4, CFR update). Figures are captions only. No prose lost. |
| 8 | Brown & Sandholm 2019, Science, *Superhuman AI for multiplayer poker* (Pluribus), plus supplement | Full (6 + 30 pp) | Clean |
| 9 | Brown & Sandholm 2017 (arXiv 1705.02955 v3), *Safe and Nested Subgame Solving* | Full (22 pp incl. App. A–G) | Clean. Proof equations partly mangled. |
| 10 | Brown & Sandholm 2018, Science, *Libratus* | Full main paper (7 pp), plus supplement retrieved later | The authors’ AEA copy contains the supplement. The follow-up in §10 verifies the hardware and average time per hand. |
| 11 | Moravčík et al. 2017 (arXiv 1701.01724 v3), *DeepStack* | Full (37 pp incl. supplement) | Figs. 1–6 labels only. Tables 1, 2, 4, 5, 7 flattened but recoverable. In Table 3, rows 3–4 look duplicated. Proof equations mangled. Algorithm 1 line 31 has a typo (in the original or from extraction). |

## Verdict summary (pasted claims)

| Paper | Claim in the pasted summary | Verdict |
|---|---|---|
| Bayes' Bluff | Posterior over opponent "range and tendencies… within tens of hands", "directly transferable to a 1,326-combo weight vector" | **Partly accurate / Overstated** |
| DBBR | Anchors on a baseline and shifts mass where frequencies deviate, then a fast best response; "addresses the exact small-sample problem of 1,000-hand matches" | **Partly accurate** (mechanism right; small-sample claim overstated) |
| RNR | "Proves how to exploit suboptimal bots aggressively while bounding how easily sharp bots at the table can counter-exploit" | **Partly accurate** |
| Multiplayer OM 2022 | Extends exploitation to 3+ player tables; beats static equilibrium "even when other strong agents are seated" | **Partly accurate** |
| Billings 1999 + 2002 | Weight tables re-weighted after every action, selective sampling, probability triples, "EV in milliseconds without massive memory tables" | **Mechanisms accurate; "milliseconds" wrong; memory claim not made** |
| Rubin & Watson | Compares rule-based, simulation (Poki/Vexbot), case-based (SartreNL) and equilibrium architectures across ACPC formats, "explicitly analyzing runtime/memory trade-offs" | **Partly accurate** (Vexbot misclassified; "SartreNL" not named; no runtime/memory analysis) |
| Pluribus | Compact preflop blueprint plus shallow depth-limited lookahead with a few continuation policies, "orders of magnitude faster than full-tree CFR" | **Partly accurate** (structure right; "compact" wrong; comparison misdescribed) |
| Safe/nested + Libratus | Nested subgame solving handles off-tree sizes "without breaking your internal state representation" | **Partly accurate** (it does handle off-tree sizes, but by extending the abstraction; two-player only) |
| DeepStack | "Exact theoretical justification for… a live 1,326-combo weight vector", "two explicit range vectors (your own range and opponent counterfactual values)" | **Wrong / Overstated** |

---

## 1. Billings, Peña, Schaeffer, Szafron 1999: Loki-2

- **Game.** Limit hold'em at $10/$20 with 10-player tables (§2, §6). No-limit is mentioned only in a footnote.
- **Weight tables** (§3, Figs. 1–2):
  - Each opponent has a table with one weight per possible hand: 1,081 = C(47,2) on the flop.
  - The table is re-weighted after each opponent action.
  - The absolute values of the weights don't matter, only their relative sizes.
- **Probability triple** (§4): PT = [f, c, r] with f + c + r = 1. The Triple Generator produces it from hand value, game state and expert betting rules. It is used in three places:
  - our own action choice (randomised),
  - opponent re-weighting,
  - simulated opponents' actions.
- **Re-weighting rule** (§4): `new_weight = old_weight × PT[observed action]` for every holding. Example: AA weight 0.7 × call probability 0.2 = 0.14.
- **Selective sampling** (§5.1–5.2):
  - Opponent hole cards are drawn from the weight table.
  - In each trial, opponents act via triples for their sampled hand.
  - Each trial is played twice, once as check/call and once as bet/raise. Fold EV = 0.
  - The action with the highest EV is chosen; ties go to the more aggressive action.
- **Obvious-move cutoff** (§5.3): stop sampling once one action is significantly better.
- **Trials** (§6): 500 per simulation. 100 was too noisy; 2,000 changed little.
- **Timing:** no per-decision time is given anywhere in the paper.
- **Results** (§6), in sb/hand. The duplicate self-play setup was 8 control copies vs 2 enhanced copies, with 2,500 deals × 10 seatings = 25,000 games.

  | Variant | sb/hand |
  |---|---|
  | B: probability-triple betting | +0.025 ± 0.007 |
  | R: triple re-weighting | +0.023 ± 0.0125 |
  | B + R | +0.044 ± 0.024 |
  | S: simulation | "at least +0.05", with higher variance |
  | Mixed field (T/C, T/A, L/C, L/A pairs) | Enhanced bots averaged +0.050 ± 0.049 |

- **Future work** (§4): using showdown cards to measure aggressiveness and similar traits is proposed, not implemented.

## 2. Billings, Davidson, Schaeffer, Szafron 2002: *The Challenge of Poker* (Poki)

**Game.** Limit hold'em throughout. The triple is defined "in limit poker" (p.26 §6.2). No-limit is only defined (fn 2, p.5).

**Architecture** (pp.9–11 §4, Fig. 2):
- Poki is written in Java.
- Each player, including Poki itself, has an opponent model that is "essentially a probability distribution over all possible hands".
- The model is updated after each opponent action, using the Hand Evaluator, a simplified rule-based betting strategy and learned per-player parameters.
- Preflop play is rule-based (p.10).

**Preflop** (§5.1, pp.11–15):
- Income rates for all 1,326 hands come from offline roll-outs: several million trials in which everyone calls and there is no further betting.
- Iterated roll-outs: 50,000 trials per generation, hands with negative value fold in the next generation, 10 generations, then 500,000 more trials.
- Table 2 (10-player profitable hands, milli-bets): AA +2920, KK +2180, AKs +860, AKo +850 … 66 +40.
- Two-player iterated roll-outs land within 0.1 sb of Selby's Simplex solution (p.15).

**Hand strength and potential** (§5.2.1–5.2.3, pp.16–19):

| Quantity | Definition |
|---|---|
| HS | (ahead + tied/2) / total, over all opponent holdings |
| Multiway HS | HS^n (independence assumed, fn 11) |
| PPot / NPot | Enumerated over opponent holdings × turn/river pairs (Fig. 4) |
| EHS | HS + (1 − HS)·PPot (Eq. 1) |
| Per-opponent EHS | EHS_i = HS_i + (1 − HS_i)·PPot_i (Eq. 3) |

- Worked example (p.16): HS = 0.585, and 0.585^5 = 0.069 against five opponents.
- Flop PPot enumeration is expensive within "about one second per decision" (p.17). A one-card-lookahead estimate was within 5% of the true value 95% of the time (p.17).

**Weight tables** (§5.2.4, pp.19–21, Fig. 5):
- One entry per two-card hand, in the range 0–1, not normalised.
- Reset to 1 at the start of each hand; holdings blocked by known cards are set to 0.
- Re-weighted after each betting action: `WT[E] *= PredictOpponentAction(OM, E, GC)[A]`.
- Framed as a Bayesian prior-to-posterior update (fn 13).
- No floors or thresholds are given.

**Triples** (§5.2.5, pp.21–22): generated by "ad hoc rules and formulas". The details are withheld.

**Simulation** (§5.3, pp.22–25):
- The Simulator estimates EV for every action at every decision.
- Opponents' hands come from their weight tables. Poki's and the opponents' future actions come from triples. Each trial is played for call and for raise.
- Highest EV wins; ties go to the more aggressive action.
- The budget is "typically a maximum of a few seconds per decision" (p.25).
- About 500 samples is where extra samples stop paying (p.39 §9).
- Figure 10 (p.36 §8) gives the general framework with an obvious-move flag. No MAX_TRIALS value is given.
- Risk: biases in the evaluator can become "serious systemic error" (p.24).

**Opponent modelling** (§6, pp.25–29):
- Generic model = Poki's own strategy (GOM). Specific model = the opponent's own history (SOM).
- Frequency model with 12 contexts (4 rounds × bet level 0/1/2+). Missing contexts: number of active opponents, position, board texture (p.27).
- "Bets 40% after the flop" is read as their top 40% of hands plus some draws (pp.26–27).
- Neural-net action predictor: 19 inputs, 3 outputs, trained on a few hundred hands per opponent (Fig. 7). "Opponent's last action was a raise" is a very strong input. No accuracy figure is given (deferred to ref [10]).
- **pokisim-A** picks, per opponent, whichever of three models has worked best: +0.12 vs +0.08 sb/hand (p.34 §7.2).
- **Adaptation speed:**
  - Many opponents needed "several hundred hands" to adjust to the aggressive simulation bot (p.33).
  - Poki's own model gains inertia after thousands of data points and struggles with gear changes. A better decay function is wanted (pp.38–39 §9).

**Results** (§7, pp.29–34):
- **Methodology:**
  - Duplicate 10-player matches (each deal replayed 10× with seats shuffled) still admit "a lot of variance" (p.29).
  - Self-play results show only relative ranking, and the opponents lack variety ("myopia") (p.30).
  - Online measurement needs at least 20,000 hands (p.32).
- **Win rates:**

  | Setting | Result |
  |---|---|
  | IRC, lowest games | +0.10 to +0.20 sb/hand |
  | IRC, higher tiers | +0.07 to +0.10 sb/hand (p.32) |
  | Fig. 8, introductory games | poki +0.22, pokisim-S +0.19 |
  | Advanced games | formula bot about +0.09; simulation bot broke even |
  | Fig. 9, web applet | poki +0.13, pokisim-A +0.12, pokisim-S +0.08 |

- Early simulation bots looked spectacular in self-play but lost to strong humans who adapted (p.30).
- Masters rate Poki as intermediate (p.31).

**Open problems** (§9): high simulation variance is "the major problem"; opponent modelling is "the first steps"; any fixed recipe gets exploited.

**Claim check (Billings 1999 + 2002).**
- Accurate: weight tables re-weighted on each opponent action, selective sampling from those tables, and probability triples.
- "Evaluate EV in milliseconds" is **wrong**. The stated budgets are "about one second" (2002 p.17) and "a few seconds" (2002 p.25), with about 500 trials. The 1999 paper gives no timing at all.
- "Without massive memory tables" is **not a claim either paper makes**. They rely on offline preflop income-rate tables.
- "Introduce" overstates the 2002 paper, which is a survey crediting earlier papers.

## 3. Southey et al. 2005: *Bayes' Bluff*

- **Game.** Heads-up limit only: Leduc hold'em (6-card deck) and Texas hold'em with a 4-bet cap (§2).
- **Model** (§3):
  - A posterior over the opponent's **strategy** β, not over a per-hand range.
  - Showdown hands: the likelihood is the product of β(action | infoset, their cards).
  - Folded hands: the opponent's hidden cards are summed out over all holdings D.
  - Assumes a stationary, independent opponent (§3.1).
- **Responses** (§4):
  - Bayesian best response via Expectimax; the exact version is "an ideal goal rather than a practical approach".
  - MAP response and Thompson response.
  - All approximated by importance sampling over 1,000 strategies drawn from the prior (§6).
  - The response is fixed for the whole hand.
- **Priors** (§5):
  - Leduc: independent Dirichlet(2,2,2) per infoset.
  - Texas: infoset-independent priors are "both intractable and ineffective". Instead an expert "informed prior" with five parameters per player (Table 1): r0 (raise threshold as a fraction of the strength distribution), r1 (re-raise threshold), b (fraction of optimal bluff frequency), f (fraction of optimal fold frequency), t (slow-play frequency). A Gaussian distribution over these parameters.
- **Results** (§7): 200 hands per trial; 1,000 trials in Leduc, 280 in Texas.
  - Leduc vs opponents drawn from the prior: MAP and Thompson converge "within the first ten hands". The authors call this the best case for the method.
  - Leduc vs the Nash bot: one sampled strategy dominates "within less than 20 hands".
  - Texas: Thompson and Frequentist (Vexbot) perform very similarly, with a small late advantage to Thompson. 200 hands may not be enough to concentrate the posterior.
- **Claim check.** **Partly accurate / Overstated.**
  - "Tens of hands" holds only in Leduc against prior-drawn opponents.
  - In Texas there was no clear gain over frequentist modelling within 200 hands.
  - "Directly transferable to a 1,326-combo weight vector" is overstated: the posterior is over strategy parameters, not hand ranges.
  - Heads-up limit only.

## 4. Ganzfried & Sandholm 2011: DBBR

- **Game.** Two-player limit Texas hold'em (§2.1, §5). The paper says the method "extends naturally to multiplayer", but has no multiplayer experiments.
- **Proposition 1** (§3): you cannot deviate from equilibrium to exploit while still guaranteeing the game's value in expectation.
- **Algorithm** (§4, Alg. 1–3):
  - Needs a **precomputed approximate equilibrium** σ*. The one used online had abstraction branching factors of 8/12/4/4; GS5, at 15/40/6/6, was too large.
  - Posterior action probabilities per public history set n: `α_{n,a} = (p*_{n,a}·N_prior + c_{n,a}) / (N_prior + Σ c)` (Eq. 1).
  - Bucket probabilities come from chance × modelled reach (Alg. 2).
  - The opponent model is the strategy closest to σ* that is consistent with α. Three ways to compute it:
    - weighted L1 (an LP),
    - weighted L2 (a QP),
    - greedy weight-shifting (WS): remove the weakest buckets from an action range until the frequency matches. Example: if they raise 30% where equilibrium raises 50%, assume they raise their best 30% (§4, §4.4.3).
  - Then a full best response, linear in the size of the tree.
- **Parameters** (§5.2):
  - T = 1,000: play the equilibrium for the first 1,000 hands before exploiting.
  - k = 50: recompute the model and best response every 50 hands, "in just a few seconds" each time.
  - N_prior = 5.
  - Matches are 3,000 duplicate hands.
- **Results** (Table 1, sb/hand, DBBR-WS vs the GS5 equilibrium):

  | Opponent | DBBR-WS | GS5 |
  |---|---|---|
  | AlwaysRaise | 1.391 | 0.791 |
  | GUS2 | 0.807 | 0.636 |
  | Dr. Sahbak | 1.156 | 0.665 |
  | Tommybot | 1.054 | 0.552 |
  | Random | 1.769 | 0.854 |

  - The opponents were the weakest ACPC entrants plus naive bots.
  - Against AlwaysRaise and GUS2, the win rate fell for several hundred hands after the switch, because the equilibrium-based prior was wrong in lines it had never explored (§5.4).
- **Limitations** (§6): DBBR may become exploitable by strong opponents. The authors suggest exploiting only when the win rate is above a threshold.
- **Claim check.** **Partly accurate.**
  - The mechanism is described correctly, but the shrinkage is continuous (N_prior pseudo-counts), not a significance test.
  - "Fast BR" means seconds per recompute in an abstraction, every 50 hands.
  - "Addresses the small-sample problem of 1,000-hand matches" is **overstated**: it plays 1,000 hands of pure equilibrium before exploiting at all, inside 3,000-hand heads-up matches.

## 5. Johanson, Zinkevich, Bowling 2007: Restricted Nash Response

- **Game.** Heads-up limit (§3). The abstraction has about 6.45×10⁹ states (5 hand-strength-squared buckets per round, App. A.3).
- **Frequentist best response (FBR)** (§4):
  - Needs about 5 million training hands, with a minimum of about 1 million, played against a 50/50 call-raise probe opponent.
  - It is brittle (Table 1). Example: FBR-A60 beats A60 by 2,170 mb/h but loses to every other bot, averaging −142.
- **RNR** (§5):
  - Solve a modified game in which the opponent must play the model σ_fix with probability p and plays freely otherwise.
  - Theorem 1: a p-RNR is an ε-safe best response.
  - Computed offline with CFR in "less than a day" per RNR on a 2.4 GHz Opteron.
  - The exploitation-vs-exploitability curves are "highly concave" (Fig. 1).
- **Results:**
  - RNRs with exploitability ε ≈ 100 mb/h are positive against most of the 8 opponents, averaging +43 to +78 mb/h (Table 2). FBR averages −148 to +3; the CFR5 equilibrium averages +56.
  - Experts (§6): UCB1 choosing among 4 counter-strategies, over 50 duplicate 1,000-hand matches. RNR experts beat the unseen holdout bots (BluffBot, Monash) by more than equilibrium did. FBR experts did worse on the holdouts.
- **Claim check.** **Partly accurate.**
  - Theorem 1 does bound exploitability (ε-safe), but only in **two-player zero-sum** games. It says nothing about multiplayer tables.
  - Exploitation is deliberately tempered, not "aggressive".
  - It needs offline solving (under a day each) and a model built from millions of hands.

## 6. Ganzfried, Wang, Chiswick 2022: multiplayer opponent modelling

- **Algorithm** (§3, Alg. 2–5):
  - Play a default Nash strategy for the first H rounds.
  - Prior: an independent Dirichlet per opponent and position, centred on a robust Nash strategy and clipped to [ε, 1−ε].
  - Sample k strategies per opponent. Compute a posterior over **joint** combinations of samples via Bayes (Alg. 4).
  - The model is the posterior-weighted mixture (Alg. 5). Play a best response to it (MBBR).
  - Cost: O((n−1)·k^(n−1)·|I|^n·|A|^n).
- **Game.** Three-player **Kuhn** poker only: a 4-card deck, one betting round, a fixed bet (§4). The authors call it synthetic and say it is "not actually played competitively".
- **Experiment** (§5):
  - Opponents: 10 student agents and 3 exact Nash agents.
  - For each grouping of 3 agents: 10 matches × 3,000 hands × 6 seat permutations, with duplicate cards.
  - Parameters: ε = 0.05, k = 10, H = 100, η = 4.
- **Results** (Table 1, millichips per hand, standard errors 0.4–0.6): MBBR 48, N1 37, N3 35, C1 34, C2 33, N2 30 … C10 −172.
- **Prior sensitivity:**
  - With an uninformed Dirichlet(2,…) prior, MBBR drops to −54, second from last (Table 6).
  - H between 0 and 200 gives similar results (Fig. 2).
  - Larger k is monotonically better, but run time grows as k^(n−1) (Fig. 4).
- **Claim check.** **Partly accurate.**
  - It does beat the Nash agents, by 11 millichips per hand, but in 3-player Kuhn only.
  - Nothing shows the per-table effect of "strong agents seated".
  - The result depends on an equilibrium-centred prior.

## 7. Rubin & Watson 2011: *Computer Poker: A Review*

**Knowledge-based** (§2):
- Rule- or formula-based systems output a triple.
- Immediate hand rank enumerates 1,081 / 1,035 / 990 opponent holdings on flop / turn / river, and is "fast" (§2.2.1).
- EHS = IHS + (1 − IHS)·PPot.
- Weaknesses: knowledge-elicitation bottleneck, rigidity, "exploitable by any observant opposition" (§2.3).
- Results: a Poki-family agent won the 2008 ACPC 6-player limit event (§2.3).

**Simulation** (§3):
- Needs "hundreds or even thousands of trials" (§3.2). r00lbot used about 3,000 postflop trials (§3.3).
- Simulation-based Poki was too tight heads-up and too aggressive at 10-handed tables, because it over-predicted opponents' calls and raises. The suggested fix is miximax (§3.3).
- AKI-RealBot (Monte Carlo, exploitative) came 2nd in the 2008 6-player limit event. It entered more pots against players who had been losing to it over the last 500 hands, and won mostly by exploiting one weak opponent (§3.3).
- MCTS with an offline regression-tree opponent model exploited naive no-limit multi-opponent bots (§3.3).

**Equilibrium** (§4):
- Suit isomorphism gives 169 preflop classes (§4.4). Potential-aware abstraction beats expectation-based abstraction when fine-grained (§4.4.2).
- CFR memory is linear in infosets and it solves about 10¹² states; MCCFR is faster (§4.6.4–4.6.5).
- **No-limit:**
  - With 1,000-chip stacks the game has about 10⁷¹ nodes, versus 10¹⁸ for limit (§4.5.2).
  - Aggrobot mapped bets to the nearest abstract size, which is "easily exploitable", and memory limits capped it at 40-chip stacks (§4.5.2).
  - Tartanian placed 2nd of 10 in 2007 (§4.6.3). HyperboreanNL-IRO won the 2010 no-limit instant run-off (§4.6.6).
- **Multiplayer:** 3-player limit needed a much coarser abstraction, yet HyperboreanRing-Eqm still beat all 6 opponents in 2009 (§4.6.6).
- An equilibrium player limits its losses but "will also not win by as much" against weak players (§1.2.1).

**Exploitive** (§5):
- Miximax/miximix: expectimax with an opponent model; leaf EV = Pr(win)×Pot − Investment (§5.1.1).
- **Vexbot and BRPlayer** (heads-up limit) keep context trees of betting sequences with action frequencies and showdown hand-rank histograms. Sparse leaves borrow data from similar sequences (Vexbot 3 similarity levels, BRPlayer 5). Vexbot came close to the theoretical maximum against Always-Call and Always-Raise (§5.1.2).
- McCurley (heads-up no-limit): neural nets plus weighted ranges, searching the current round only; profitable against humans (§2.3, §5.1.2).
- Brennus (heads-up limit): UCB1 over 5 strategies; placed 8th of 17 in 2007 (§5.1.2).
- **FBR:** about 1 million training games, "extremely brittle" (§5.2.1).
- **RNR:** robust; MCRNR is faster (§5.2.2).
- **Data-biased response:** a per-infoset confidence avoids RNR's overfitting with fewer observations. Hyperborean-BR placed 2nd in the 2009 heads-up limit bankroll event (§5.2.3).
- Teams of agents with a UCB1 coach out-earned a single ε-Nash strategy (§5.2.4).

**Case-based** (§6.1):
- CASPER (limit, up to 10 players): competitive with Poker Academy bots; small loss at real-money micro stakes.
- Sartre (heads-up limit): 3rd in 2010. A "no limit version of Sartre" placed 2nd in the 2010 no-limit instant run-off.

**Evolutionary and neural** (§6.2): MANZANA won the limit bankroll event in 2009 and 2010. Nicolai & Hilderman (9-player no-limit) were tested only against fixed strategies and earlier evolved agents.

**Bayesian** (§6.3): BPP placed near last in 2006–2007.

**Conclusion** (§7): most work is heads-up limit because of computational cost. Multiple opponents "still requires further investigation".

**Claim check.** **Partly accurate.**
- It covers the families listed, but organised as a survey, with no side-by-side comparison.
- Vexbot is classified as **adaptive imperfect-information game-tree search** (§5.1.2), not simulation-based.
- "SartreNL" is not named; only Sartre and "a no limit version of Sartre" appear.
- There is **no explicit runtime/memory trade-off analysis**, only scattered remarks (§2.2.1, §3.2, §4.3, §4.6, §5.1.2, §7).

## 8. Brown & Sandholm 2019: Pluribus (main paper and supplement)

**Format.** Six-player no-limit, $10,000 stacks at $50/$100 = 100bb, **reset every hand** (Supp., Rules).

**Adaptation.** Pluribus "plays a fixed strategy that does not adapt" to opponents (p.1). The authors say exploitation needs too many samples outside small games.

**Blueprint:**
- MCCFR self-play with Linear CFR for the first 400 minutes. Actions with regret below −300M are pruned in 95% of iterations, except on the last round (Supp.).
- Compute: "8 days on a 64-core server", 12,400 core-hours, under 512 GB of memory (p.3).
- Size: 664,845,654 action sequences, of which 413,507,309 were encountered (Supp.).
- Bet sizes: 1–14 per decision point. On turn and river, the first raise is limited to 0.5× pot, 1× pot or all-in, and later raises to 1× pot or all-in (Supp.).
- Card abstraction: 169 lossless preflop classes; 200 lossy buckets per round in the blueprint; 500 per round in search (Supp.).

**Search:**
- The blueprint is used only on the first betting round. Search is used after that, and preflop too when a raise is more than $100 off every blueprint size with at most 4 players left. Otherwise off-tree sizes are mapped with randomised pseudo-harmonic translation (p.4; Supp.).
- Depth-limited: at the leaves, each player picks one of k = 4 continuation strategies: the blueprint, and the blueprint with fold, call or raise probabilities ×5 and renormalised (Supp.).
- Search is unsafe and nested, restarting at the start of the betting round. It plays the final CFR iteration, not the average (Supp.).
- **Beliefs:** Pluribus keeps a distribution over all 1,326 hole-card pairs for **every player, including itself**. It starts uniform and is updated by Bayes' rule using the strategy profile at the end of each betting round (Supp.).
- Live hardware: two 14-core E5-2695 v3 CPUs, under 128 GB. Search takes 1–33 s per subgame, about 20 s per hand in self-play (p.5; Supp.).
- Depth-limited search cuts compute and memory "by probably at least five orders of magnitude" compared with solving to the end of the game as Libratus did (Supp., Summary).

**Results:**

| Format | Hands | Result (mbb/game) | p-value |
|---|---|---|---|
| 5 humans + 1 AI | 10,000 | +47.7, SE 25.0 | 0.028 |
| 1 human + 5 AIs | 10,000 | +32.7, SE 14.9 | 0.014 |

- 48 mbb/game ≈ 4.8 bb/100. AIVAT was used, with about 9× variance reduction (Supp.).
- Observations: limping is suboptimal except in the small blind; Pluribus donk-bets more than humans (p.6).

**Claim check.** **Partly accurate.**
- The structure is right: blueprint preflop, depth-limited search afterwards, k = 4 continuations.
- The blueprint is **not compact**: 12,400 core-hours to compute and up to 128 GB at play time.
- Search takes 1–33 s per subgame on 28 cores.
- The "orders of magnitude" figure compares against solving to the end of the game, not against "full-tree CFR".
- The live 1,326-combo belief vector the summary attributes to DeepStack is actually **Pluribus's** mechanism (Supp.).

## 9. Brown & Sandholm 2017: Safe and Nested Subgame Solving

- **Scope.** Two-player zero-sum only (§3).
- **Methods:**
  - Unsafe solving (§4.1) assumes play followed the blueprint.
  - Resolve / Maxmargin (§4.2, App. A) are safe.
  - Reach (§5) adds "gifts" from the opponent's earlier mistakes.
  - Estimates (§6) can end up worse than the blueprint, and Theorem 2 bounds how much.
  - Nested solving for off-tree actions (§7): the inexpensive version builds the solved subgame into "the expanded abstraction that now includes action a" (fn 6). The expensive version re-solves from the earlier node.
- **Results** (§8, exploitability in mbb/hand):

  | Test | Results |
  |---|---|
  | Table 4, off-tree actions | Action translation 1,465; nested methods 119–150 |
  | Small flop game | Unsafe can be the best option (0.55) |
  | Large flop game | Unsafe can be terrible (396.8) |

- **Appendices:**
  - App. B.1: distributional alternative payoffs, for robustness to errors in value estimates.
  - App. D: scaling gifts up about 1,000× helped in one game; 100,000× was worse than Maxmargin.
  - App. E: storing unabstracted strategies for the test games takes 1.1 GB, 4 GB and 35 GB.

## 10. Brown & Sandholm 2018: Libratus

- **Game.** Heads-up no-limit, 200bb, ACPC format.
- **Three modules:**
  - **Blueprint:** improved MCCFR with negative-regret pruning, about a 3× speedup. No card abstraction on rounds 1–2. Turn: 55M → 2.5M buckets; river: 2.4B → 1.25M buckets.
  - **Nested safe subgame solving:** from the third betting round onward, using CFR+ with no card abstraction.
  - **Self-improver:** each night, adds 3 of the opponents' frequent off-tree preflop sizes to the blueprint.
- Libratus jitters its own bet sizes by a random 0–8% (note 49).
- "To a first approximation, Libratus did not perform opponent exploitation."
- **Results:**
  - vs Baby Tartanian8 (mbb/game, Table 3): blueprint −8 ± 15; with postprocessing 18 ± 21; on-tree nested solving 59 ± 28; full system 63 ± 28.
  - vs top professionals: 120,000 hands over 20 days, **+147 mbb/game**, p = 0.0002.
  - Removing low-probability actions helps against non-adapting bots but makes the strategy more exploitable.
- **Supplement follow-up:** the authors’ AEA copy includes the supplement. In its competition setup and hardware sections, Libratus reports 13 seconds of thinking per hand on average, 50 Bridges nodes per simultaneous game, and roughly 3 million core-hours for its blueprints. The nodes ran 14 active cores each. The reported timing is per hand. The supplement also describes duplicate deals and all-in runout averaging, both useful for offline variance reduction, and explains how it added high-impact off-tree bet sizes. For Imperial, test candidate pot-fraction bins offline and keep the live action model small. [Libratus paper and supplement](https://www.aeaweb.org/conference/2018/preliminary/paper/h9Bs5dth)

**Claim check (#9 + #10).** **Partly accurate.**
- Nested subgame solving does handle off-tree sizes, and beats action translation by about 10× on exploitability.
- But it works by **extending the abstraction** (#9 fn 6), so the internal representation does change.
- It is two-player zero-sum and needs a blueprint plus CFR solving for each subgame.
- The "3.7× pot / min-click" examples are not from either paper.

## 11. Moravčík et al. 2017: DeepStack

- **Game.** Heads-up no-limit, 200bb, reset every hand (p.16).
- **What it tracks** (pp.4–5, 24, Alg. 1):
  - **Its own range**, updated by Bayes' rule with its own strategy, with hands blocked by new board cards zeroed out.
  - **A vector of opponent counterfactual values**, one per opponent hand.
- The paper says outright: "continual re-solving never keeps track of the opponent's range" (p.5).
- Opponent actions change neither vector (Lemma 7, p.33), so no bet-size translation is needed.
- An estimated opponent range from the previous street's re-solve warm-starts each street with b = 0.9. Used aggressively, this gives up the guarantees (pp.24–25).
- **Re-solving:**
  - A CFR-D gadget, using a hybrid of CFR and CFR+ (p.22).
  - Iterations per decision (Table 4): 1,000 preflop / flop / turn and 2,000 river.
  - Actions: fold, call, ½ pot, pot, all-in (plus 2× pot on the river).
  - Sparse trees of about 10⁷ decision points (p.6).
- **Value networks** (pp.8–9, 25–27):
  - Inputs: pot size plus both players' ranges in 1,000 buckets. Outputs: a counterfactual value per hand.
  - Architecture: 7 hidden layers × 500 units.
  - Training data: 10M turn situations (over 175 core-years on 6,144 CPU cores) and 1M flop situations (20 GPUs, about half a GPU-year).
  - Validation loss: 0.026 of the pot on the turn, 0.034 on the flop.
- **Speed:** one GTX 1080 GPU, mean 3.0 s per action and 7.2 s per hand (Table 7, p.25).
- **Results:**
  - 44,852 hands against 33 professionals: 492 ± 220 mbb/game, or **486 ± 40 with AIVAT** (p.10).
  - Local best response (LBR) found no positive lower bound on DeepStack's exploitability (Table 1). Prior bots were exploitable for 3,302–4,675 mbb/game.
  - Small action sets work: fold/call/pot/all-in gave a 61k-node tree with error 25.51 mbb/game, against 555k nodes and 18.06 for 11 actions (Table 5).
- **Limitations:**
  - Two-player only.
  - The sparse trees cancel Theorem 1's guarantee (p.6).
  - Uses self-play values rather than the best-response values the proof requires (p.34).
  - No opponent exploitation.
- **Claim check.** **Wrong / Overstated.**
  - It tracks **one** range (its own) plus opponent counterfactual **values**, not "two range vectors".
  - "Single-street re-solving" is only partly right: the turn and river are solved to the end of the game.
  - The "fast terminal evaluation" is a large network on a GPU.
  - An opponent 1,326 weight vector does **not** follow from DeepStack. The closest is the estimated-range warm start, a heuristic. Pluribus is the source of per-player 1,326 beliefs (see #8).

---

## Reported per-decision compute (for reference)

| System | Format | Per-decision compute reported | Hardware |
|---|---|---|---|
| Loki-2 (1999) | 10-player limit | 500 trials; no time given | 1999 workstation |
| Poki (2002) | Limit, multiplayer | "about one second" (p.17) to "a few seconds" (p.25); ~500 trials | Java |
| DBBR (2011) | Heads-up limit | Model + best-response recompute "a few seconds" every 50 hands | n/a |
| DeepStack (2017) | Heads-up no-limit | 3.0 s mean per action | 1 GPU |
| Libratus (2018) | Heads-up no-limit | 13 s per hand on average | 50 Bridges nodes per simultaneous game, 14 active cores per node |
| Pluribus (2019) | 6-player no-limit | 1–33 s per subgame, ~20 s per hand | 28 cores, ≤128 GB |
| **Our limit** | **7–8-player no-limit** | **10 ms per decision, 10 s per 1,000 hands** | **1 core, 512 MB, stdlib** |

## Reported adaptation speeds (for reference)

| Source | Finding |
|---|---|
| Bayes' Bluff §7 | Leduc vs prior-drawn opponents: under 10–20 hands. Texas: no clear gain over frequentist in 200 hands. |
| DBBR §5.2, §5.4 | 1,000 equilibrium hands before exploiting; recompute every 50 hands; temporary losses after switching. |
| Multiplayer OM §5 | Exploration H = 0–200 rounds performs similarly (3-player Kuhn). |
| Challenge of Poker p.28, p.33, pp.38–39 | NN predictor trained on a few hundred hands; opponents took several hundred hands to adapt; Poki's own model gains inertia after thousands of data points. |
| RNR §4 | FBR needs about 1–5M training hands. |
| Rubin & Watson §3.3 | AKI-RealBot judged opponents "weak" on their results over the last 500 hands. |
