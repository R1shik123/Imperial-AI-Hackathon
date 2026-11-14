# ML and algorithmic strategy research

This is research only, with no changes to the bot. Every paper listed below was read in full. Gaps in extraction are noted under each paper. Constraints assumed: pure Python 3.12 standard library, one file of at most 200 KB, 10 ms per decision, 10 s per 1,000-hand round, 7–8 players, no-limit, 100bb reset every hand.

## How papers were chosen
- **Shortlisted after abstract screening and read in full:**
  - Bard et al. 2013 (implicit modelling)
  - Li & Huang 2026 (CS-RNR)
  - Ganzfried & Sandholm 2015 (safe exploitation)
  - Ganzfried & Sun 2018 (Bayesian exploitation)
  - Ganzfried, Sandholm & Waugh 2012 (purification and thresholding)
  - Ponsen et al. 2010 (MCRNR)
  - Li & Miikkulainen 2018 (ASHE)
  - Nicolai & Hilderman 2010 (evolved networks)
  - Yakovenko & Raffel 2015 (Poker-CNN)
  - Davidson et al. 2000 (neural-network opponent modelling)
- **Screened out on the abstract:**
  - Cheng & Tang 2021 (F3): deep RL for bargaining, not poker.
  - LIACC 2013: a survey of the lab's own theses.
  - Deep CFR, NFSP and ReBeL (abstract level, not downloaded): they need GPU-scale networks and solving.
- **Could not download:**
  - AlphaHoldem (AAAI 2022). Per its abstract it is heads-up, uses a GPU, and takes 2.9 ms per decision.
  - Van den Broeck et al. 2009, MCTS for multiplayer no-limit poker.

## What fits the constraints (according to the papers' own costs)
- **Cheap online (microseconds per decision):**
  - Dirichlet posterior-mean opponent counts (Ganzfried & Sun).
  - Expectation-based exploitation budget, RWYWE (Ganzfried & Sandholm 2015).
  - Confidence-sequence gating of exploits (CS-RNR detection layer).
  - Exp4 over a small portfolio of parameter sets, with a 2% weight floor (Bard 2013).
  - Pattern-recognition-tree counts plus an EV rule (ASHE).
  - A tiny per-opponent next-action predictor of about 100 parameters (Davidson 2000).
- **Offline training, small enough to embed:**
  - An evolved or regressed MLP of about 1–2k weights (Nicolai, Poker-CNN training recipe).
  - A preflop table from MCCFR or MCRNR, then purified or thresholded (Ganzfried 2012, Ponsen 2010).
- **Do not fit as published:**
  - The ASHE LSTMs (about 330k weights each, reader's estimate).
  - Poker-CNN (millions of parameters).
  - Online CFR/RNR solves and certificates.
  - Exact EBBR over hidden hands.
- **All results are two-player or limit poker, except two:**
  - Nicolai & Hilderman: 9-player no-limit tournaments, where always-fold outranked the evolved agents.
  - Davidson 2000: multiplayer limit ring games.

### Evaluation of pasted ideas A-C (sources checked 14 Nov)
- Sources: "conorarmstrong/noregrets" - no repo found by search. "Heyo999 MIT Pokerbots 2026 champion write-up" - not found; the official MIT Pokerbots 2026 engine (github.com/mitpokerbots/engine-2026) describes a 3-hole-card, discard-after-flop variant (heads-up per MIT format), not 6/8-max 100bb hold'em. Treat both attributions as UNVERIFIED.
- A Belief floor: idea sound (robust likelihood). Formula as written (w = max(eps, w*L)) floors absolute weight; after several updates floored junk can outweigh real hands. Standard robust form: multiply by (1-eps)*L + eps (mixture with uniform noise). Our bot already has a floor (holding_weight min 12 / 7 out of 100). Literature: Pluribus keeps Bayesian 1,326 beliefs (no floor stated); Billings re-weighting multiplicative with no floor.
- B 8-cluster river equity: OCHS is a real abstraction FEATURE from Johanson et al. 2013 (river hand-clustering by equity vs opponent clusters), not an equity estimator. 32 representative combos gives a coarse estimate; our current bot already does exact weighted enumeration of all holdings heads-up on the river (88c6555). "near-exact in 0.12 ms" unsupported. Possibly useful for multiway rivers as a cheap approximation; needs testing vs exact.
- C Coarse menu: supported by Pluribus supp (turn/river first raise 0.5x/1x/all-in only) and DeepStack Table 5 (F,C,P,A within 25.5 vs 18.1 mbb/g of 11 actions). Bucketing OPPONENT sizes into 3 bins discards information our bot already uses continuously (size-weighted ranges); Rubin&Watson: nearest-size translation "easily exploitable" (Aggrobot). Own sizes: coarse menu reasonable; Libratus jitters own sizes 0-8%.


## Paper notes
## Purification & thresholding (Ganzfried, Sandholm, Waugh AAMAS 2012) - read fully
Offline post-processing of a mixed abstract strategy: purification = play argmax action; thresholding = zero actions < eps, renormalise. Theory: can help or hurt arbitrarily (Prop 1); no change if abstract eq pure (Prop 2). 4x4 games: improved 17.4% / hurt 11.5%. Leduc: purification improved 19/24 abstractions (best -43.8 -> -1.86 mb/h). 2010 ACPC HUNL: purified Tartanian4-TBR beat thresholded(0.15) IRO +80±23 head-to-head, won bankroll division. Exploitability HU limit: GS6 none 463.6 / 0.15 318.5 / purified 349.9; Hyperborean 235.2 -> purified 437.2. Two-player only. Fit: post-process any offline preflop table (smaller, less noise); A/B raw/0.15/purified in sim.
### MCRNR (Ponsen, Lanctot, de Jong 2010) - read fully
Outcome-sampling MCCFR (eps=0.6) + restricted-player nodes follow opponent model M(I) with prob pConf. HU limit hold'em, 10 buckets/round imperfect recall; opponent model = decision tree per round from ~20K games, 5 features; pConf .75. vs POKI: MCCFR +59 (5400M iters) vs MCRNR +369 mb/h (200M); vs SPARBOT -91 vs -39 (n.s.). No timing/sizes. Two-player only. Fit: offline counter-strategy tables vs population models from our logs (e.g., few archetype counters chosen online) - feasible offline only; preflop-only tables fit 200 KB.
### ASHE (Li & Miikkulainen AAAI-18) - read fully; Table 1 inputs, Table 2 opponents, Table 3 ALL results, Figs 1-2 missing in extraction
HUNL 200bb. Opponent model = Pattern Recognition Trees (per opponent, per position; node = action sequence, opponent bet sizes in 7 pot-fraction buckets; stats: visit freq, mean showdown strength, showdown count, opponent-fold count; updated along path after each hand; board not in key) + 2 LSTM estimators (P(win at showdown), P(opp folds)) of 50 blocks x 10 cells (~330k weights each, reader estimate). EV rule over fold/call/{0.5,1,1.5,2 pot, all-in}. Trained by GA (pop 50, 500 gens, ~200M hands). Prose results: tied Slumbot 2017; earned 40%-2300% more than Slumbot vs weaker opponents; training on moderately exploitable diverse opponents generalised best; did not track strategy switches every 50 hands. Fit: LSTM too big/slow; PRT counts + EV rule cheap (dict per opponent, us per hand).
### Nicolai & Hilderman 2010 (ICEC) - read fully
9-10 player NL elimination tournaments. 35-20-3 net (760 weights), inputs incl. win% lookup tables, opponent counts, 20 aggression scalars (long/short run). Evolution: pop 500-1000, 500 gens, 500 tournaments/gen; halls of fame + co-evolution. Results: average rank LargeHOF 2.85, HOF2Pop 2.92, SmallHOF 3.48, Baseline 4.73 (of 9); ALWAYS-FOLD outranked all evolved agents (tournament format). No chip/bb metrics. Fit: net size trivial (~3-6 KB, 30-60 us forward); fitness must be chips/1000-hand cash round, not rank.
### Poker-CNN (Yakovenko & Raffel 2015) - read fully; Figs 1-2 missing
Cards as 17x17 one-hot planes, 4 conv + dense; predicts EV per action (bet target = chips vs fold, only taken action updated); self-play iterations of 100k hands (8 for hold'em). HU limit: opponents' earnings vs Poker-CNN: ACPC sample -$90.9±7.0, heuristic -$29.3±5.6, CFR-1 (1-bucket toy) -$93.2±7.0, pro +$21.1±30.5 (527 hands, tie). Model far too big/slow for pure Python (FC variant ~2.9M params). Transferable: EV-per-action regression target + iterative self-play, on a small MLP over engineered features (MC equity as input).
### Davidson, Billings, Schaeffer, Szafron 2000 (ICAI) "Improved Opponent Modeling in Poker" - read fully from page images; 19 input features not fully listed
Per-opponent MLP 19-4-3 (~95 params) predicting fold/call/raise postflop from a few hundred hands (train 86-1323 examples). Accuracy: old frequency model 57.3%, enhanced (adds opponent's previous action + previous amount to call to contexts) 71.7%, ANN 81.1% (75.6-90.0%) — majority-class baseline ~62% in Table 1. Live IRC 10-20 limit multiplayer: generic model +0.08/+0.05 sb/h, old specific +0.09/+0.09, enhanced +0.22/+0.08 sb/h (20-30k hands). Enhanced model more committal, more exploitable by tricky players. Fit: tiny online per-opponent action predictor (logistic/MLP ~100 params, ~10-30 us) is cheap; key features = previous action, previous amount to call.
### Safe Opponent Exploitation (Ganzfried & Sandholm TEAC 2015) - read fully; figures missing
Gifts = opponent strategies not best responses to some equilibrium of ours; safe deviation possible iff gifts exist. RWYW (budget from realised chips) provably UNSAFE; RWYWE (budget k += expected payoff of our mixed strategy vs observed action - v*) safe; characterisation: safe iff each round plays within SAFE(k_t). BEFEWP / BEFFE variants. Extensive form needs pessimistic off-path accounting. Kuhn results ($/hand, value -0.0556): vs random static RWYWE 0.3636, BEFEWP 0.3553, best eq 0.1450, full BR 0.4700; vs dynamic nemesis: RWYWE -0.0204, full BR -0.1209. Two-player theory; multiplayer asserted only.
### Bayesian Opponent Exploitation (Ganzfried & Sun 2016/2018) - read fully
Thm 2.1: payoff vs distribution over opponent strategies = payoff vs its mean -> best-respond to posterior MEAN (any #players, general-sum). Observed private info -> Dirichlet counts (fictitious play). Hidden info: exact EBBR O(n^2) in toy game, exponential in states; numerically unstable (NaN 87% at n=200). Toy results: EBBR ~0 vs MAP -0.165..-0.266, Thompson -0.21..-0.30, Nash -0.375 (value -0.75). No method improved with more observations when private info never observed.
### Online Implicit Agent Modelling (Bard et al. AAMAS 2013) - read fully
Offline: DBR responses (CFR) to 13 ACPC agents from >=8.4M hands each; greedy submodular portfolio selection (Small = 4). Online: Exp4 weights softmax(eta*S), eta=0.025, 2% floor, play the mixture; per-hand off-policy utility of every arm via importance sampling (imaginary observations). HU limit 3,000-hand matches: Small portfolio ~732.5 mbb/h vs equilibrium 368.7 vs its 4 targets; vs 13 mimics ~290 vs 174.3; ACPC 2011 benchmark 317±5 (would have won) vs Hyperborean 224±6. Small beat Big. Fit: portfolio of 3-5 parameter sets of our bot selected offline in sim, Exp4 with floor online (microseconds); within 1,000 hands separates arms only for large edges.
### CS-RNR "Agents That Certify Their Own Exploits" (Li & Huang 2026 preprint) - read fully
Detection: pooled opponent action cells, anytime-valid confidence sequences, Bonferroni alpha/m, flag when interval clears f*±delta; conservative excess sizes exploit; restricted response with pin levels p, certificate B<=eps_max via full best response; checkpoints 40..640 hands. Leduc: CS-RNR +0.209 (exploitability 0.1496<=0.15) vs gate +0.034, fixed mix +0.227 but exploitability 2.04; 0 losing matchups; diffuse leaks need ~10^3 observations. Fit: detection layer cheap (one sqrt/log per update); certificate/solves not feasible -> replace with offline sim-measured worst-case tables.


## Source verification (14 Nov, second pass, with the corrected links)

### heyo392.github.io/blog.html?post=pokerbots
- **Verified.** Read in full in a browser, since the post is rendered with JavaScript. Dated 2026-02-26; the team "Heyo999" says it won MIT Pokerbots 2026.
- **Game:** heads-up no-limit, 3 hole cards with a discard, 200bb reset every hand.
- **Contest limits:** 60 s per 1,000 hands, 1 GB of memory, a 100 MB zip.
- **Method:**
  - VR-MCCFR+ on 128 threads at 10M hands/s, about 3 trillion self-play hands, about 10M infosets.
  - Card buckets: EMD k-means on equity histograms (flop and turn). The river feature is equity against **8 predefined hand categories**, which is then clustered.
  - The river table has more than 900M entries, so river buckets were computed live.
  - Opponent bet sizes were mapped onto their tree with pseudo-harmonic action translation.
  - The exported strategy used 8-bit quantisation and pruned actions below a minimum frequency, which amounts to thresholding.
  - "Trembling hand" training.
  - Evaluation used 100M-hand snapshot matches.
- **Correction to pasted idea B:** the 8-category river equity is a feature for *abstraction clustering* (picking which CFR bucket a hand falls in). It is not a fast river-EV estimator, and the post makes no timing or accuracy claim for it.
- **Fit for us:** a blueprint of this size (10M infosets, over 100 MB of tables) is far beyond 200 KB and 10 ms. These ideas transfer:
  - pseudo-harmonic action mapping;
  - thresholding or pruning a strategy table;
  - replaying logs to compare opponents' actions against our policy.

### github.com/conorarmstrong/pluribus
- **Verified.** It resolves to the repository conorarmstrong/noregrets, "Pluribus AI Poker Bot", a Rust implementation for 2–6 players with 100bb reset every hand.
- Its README says this is **not the current version**.
- **Ranges:** every seat's range is Bayes-updated "with a floor, so nothing is ever fully ruled out". Live play enables "likelihood-calibrated belief widening"; self-play keeps exact Bayes.
- **Off-tree bets:** re-solved at the actual size, or mapped to the nearest abstract action in log space.
- `--menu pluribus` is a `train` option.
- **The pasted ε ≈ 0.15 floor was NOT found in the README text read.** One summary of the unread remainder mentions a 2% floor; that is unverified.

### github.com/TaherMerchant25/Texas-Holdem-AI-Poker-2025
- **Exists:** standard no-limit hold'em, Python standard library only.
- `Raisep.py` / `AdaptiveRaisePlayer`:
  - Keeps the last 15 opponent actions and computes a fold frequency plus an "aggressive" flag (bets + raises + all-ins over actions > 0.4).
  - Raise size = pot × uniform[1, 2), not scaled by opponent stats.
  - The aggression-adjustment code is never called.
  - Hand strength is a fixed lookup by hand category.
- **Verdict:** a weak reference.

### github.com/lisaloopbot/lisaloop
- **HTTP 404.** It does not exist, so none of the OpponentProfiler claims can be verified.

### github.com/ngnnah/python_AutonomousPokerbot
- **Exists.** Built for MIT Pokerbots, January 2021.
- The README describes Hero v6 as tight-aggressive "plus randomness".
- Its claimed results (">50% winrate", above-average ELO) appear only as images and are unverified.

### github.com/jeffelin/CFR_pokerbot
- **Exists.** Built for the MIT 2026 discard variant.
- The README lists 7 archetypes (Fish, Random Weak, TAG, LAG, GTO, Nit, Maniac) with priors (25/30/10/10/10/10/5%), the update rule P(type|action) ∝ P(action|type)·P(type), and a counter-strategy table.
- **No classifier thresholds are given.** The ULTRON code path named in the README was not found in the repository tree.
- Its "+1,006 BB/100" is self-reported against the starter bot.
