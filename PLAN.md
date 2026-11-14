# Imperial Poker Bots development plan

The objective is to improve chips won per 100 hands at seven- and eight-seat tables. Each hand resets stacks to 100 big blinds. Opponent reads carry across a round, and the uploaded agent has to fit in one Python 3.12 file within the portal’s size and timing limits. The working baseline is the v2 `bot.py` in this repository. Record the actual uploaded version separately when comparing ladder results. [Imperial rules and starter kit](https://imperialaihack.com/pokerbots)

## 1. Establish a testing architecture

| Layer | Reuse | Add |
| --- | --- | --- |
| Rule and math checks | `engine/cards.py`, evaluator verification in `benchmark.py`, and the sampler examples in [RESEARCH.md](RESEARCH.md#current-sampler-check) | Small reproducible cases for card removal, split pots, all-ins and side pots, uncalled refunds, reopening, legal raise-to amounts, and round resets. Compare heads-up river estimates with exact enumeration of all 990 compatible holdings under the same range weights. |
| Fast strategy checks | `benchmark.py` and the policies in `field/` | Controlled cases for a tight opening range, an overfolder, a caller, a shover, and an opponent that changes style. Compare one feature at a time and repeat promising changes against a lineup excluded from tuning. |
| Tournament-style checks | `local_sim.py` for the official examples and `bench.py --vs` for paired field matches | Run both seat counts. Keep baseline and candidate at the same seat for each deal block, rotate seats across blocks, and use independent seeded opponents for each run. Report paired `bb/100` differences and uncertainty across blocks. Keep the tight lineup visible on its own. |
| Runtime checks | `engine/players.py` and its isolated subprocess runner | Record end-to-end decision latency, including communication, with p50, p95, p99 and maximum. Report timeouts, exceptions, illegal replies and time-bank fallbacks separately. Run the timing pass with one benchmark worker to reduce interference. |

Start with this comparison once there is a candidate file:

```powershell
py -3.12 bench.py candidate.py --vs bot.py --rounds 24 --seed 1 --jobs 1
```

Treat 24 rounds as an initial screen. Use fresh seeds and a held-out lineup to confirm worthwhile changes. For a promotion decision, look for a meaningful paired improvement, review losses on tight tables, and check operation under the 10 ms decision limit and 10 s bank. Reuse the same baseline and seed manifest across candidate runs. If the uncertainty can still hide a meaningful loss, record the result as inconclusive and keep testing. [ACPC duplicate-deal method](https://onlinelibrary.wiley.com/doi/full/10.1609/aimag.v34i2.2474)

## 2. Analyze game replays

Download completed practice and counted rounds from **Your results → Hands → Download all hands** or use `fetch_hands.py` with the team token. Keep raw histories under the already ignored `hands/` directory. Save round metadata, including bot version and reported missed decisions. [Team results and hand histories](https://imperialaihack.com/pokerbots#team)

Build a small offline report on the existing event format. Follow the timeline from blinds through actions, boards, uncalled refunds, and payouts. Reconstruct the public state and the hero’s private cards as of each decision. Treat raises as street totals and calls as added chips. Validate chip conservation, action order, and visible-card uniqueness before trusting an aggregate. Retain references to round and hand IDs so every flagged pattern can be inspected.

- **Round report.** Show hands, chips, `bb/100`, missed decisions and bot version. Break results down by position, number of opponents, street and facing-bet size. Flag large pots and recurring spots, such as medium-strength hands calling large late bets. Large losses are a review queue, since even a good decision can lose a stack.
- **Opponent report.** Show numerators and denominators for opening raises, reraises, calls, and folds facing pressure. Split postflop behavior by street, size and number of players only where observations support it. Use shown hands as conditional evidence, and score a turn action on the turn board even if the hand later improved.
- **Decision comparison.** Replay each logged decision with the baseline and candidate using only information available at that time. Feed prior hand summaries to preserve the bot’s table memory. Flag differences in calls, raises, predicted equity and sizing. Stop treating the recorded continuation as a counterfactual once the candidate chooses a different action. Compare actual candidate profit in simulations or fresh rounds.

Use early rounds to design features and later rounds or distinct opponent lineups for evaluation. Folded opponent cards are unavailable. The ladder’s missed-decision count may support version-level diagnosis even when the exact affected hand is unavailable.

## 3. Bot infrastructure and first strategy changes

Keep `Agent.act()` and `on_hand_end()` as the engine entry points and keep `bot.py` self-contained. Put replay analysis, table generation and benchmarking outside the submitted file. Use the existing feature flags for controlled comparisons or add a temporary switch for each new experiment. Log the bot commit or SHA-256, seed, lineup, seat count, configuration and timing limits offline. For end-to-end testing, load the exact single file that would go to the portal.

1. **Fix the weighted sampler first.** On a heads-up river, the attempt cap currently falls back to a uniform proposal and materially changes the intended distribution. Implement candidate sampling against the exact river oracle. Compare bounded weighted selection or exact enumeration in the runtime path, with adequate headroom for state handling. Benchmark multiway sampling separately because opponents share a deck and earlier selections can affect later ranges. Keep the current evaluator as the reference implementation. [Sampler cases and source review](RESEARCH.md#current-sampler-check)
2. **Test a small Bayesian opponent model.** Start with separate Beta counts for binary events such as fold versus continue, using actual opportunities. For one context with mutually exclusive fold/call/raise outcomes, use a Dirichlet count vector if the distinction improves predictions. A per-context Beta posterior mean is `(folds + prior_folds) / (opportunities + prior_total)`. Use a broad prior and shrink a seat’s sparse context toward its broader behavior. Compare predictive log loss or Brier score plus paired chip results against v2’s pooled statistics. Use data observed before each decision, and measure cold starts over the first 100 hands. Compare any time decay as its own experiment. [Bayes’ Bluff](https://arxiv.org/pdf/1207.1411) · [Vexbot](https://doi.org/10.1007/11674399_2)
3. **Use game theory to bound a small river decision.** Start in position, heads-up, after an opponent check, so checking ends the hand. Compare check with a small and a larger legal bet. For each size, estimate how often the opponent folds, calls or raises and how strong their calling range is. Evaluate all sizes against shared samples and specify a response to raises. Use pot odds for call decisions and blocker-aware ranges for bluff candidates. Keep the baseline when plausible opponent models disagree about the best action. Use a local best-response-style opponent as a stress test when we know the target policy. The research guarantees and scores from heads-up solvers do not transfer directly to a seven- or eight-seat field. [Local Best Response](https://arxiv.org/abs/1612.07547) · [Pluribus](https://noambrown.com/papers/19-Science-Superhuman.pdf)

## 4. Which tables to use or build

| Table | Source and decision |
| --- | --- |
| Hand-ranking tables | Use the generated straight mask table and direct evaluator already in `bot.py`. All 2,598,960 five-card combinations matched the official engine. Treat external evaluator designs as profiling references if evaluation later proves to be a bottleneck. [PHEvaluator](https://github.com/HenryRLee/PokerHandEvaluator) |
| Exact river equity fixtures | Generate locally from `engine/cards.py` and the defined opponent weights. Store a handful of positions and expected shares in tests. Board and hero blockers matter, and live opponent weights change during a round. |
| Preflop policy | Start with the existing policy, then generate a compact candidate offline from self-play or controlled simulation. Use the 169 suit-equivalent starting-hand classes, actual 7/8-seat position, and contexts such as unopened, versus limpers, facing one raise and facing a reraise. Add a size or caller bucket only if replay data and held-out results support it. Check any external reference for seat count, stacks, antes/rake, action history and reuse terms before treating it as a source. DecisionHoldem provides a useful example of the abstraction in heads-up play. [DecisionHoldem paper](https://arxiv.org/pdf/2201.11580) |
| Postflop policy tables | Defer a full flop/turn/river lookup. Generate a tiny board-texture or strength lookup only if profiling or matched tests identify a benefit. A joint hole-card and board index must preserve relative suits and blockers. Waugh’s algorithm is a reference if we actually need suit canonicalization. [Hand isomorphism](https://www.cs.cmu.edu/~kwaugh/publications/isomorphism13.pdf) |
| Opponent response tables | Build in memory from observed actions each round, seeded with priors developed offline. Back off to broader estimates for rare contexts. Keep any fitted prior small enough to inspect and reproduce. |

A first preflop experiment with eight positions, 169 classes, four action contexts and three one-byte action weights uses **16,224 bytes** before source encoding. That is a single eight-seat layout, before a separate seven-seat policy or extra sizing dimensions. Generate the values reproducibly, verify the final file size and startup time, and measure whether the table improves play before embedding it. Published solver tables can inform the design. The first experiments use generated fixtures and existing runtime tables.

## Execution order and deliverables

| Order | Deliverable | Evidence to check |
| --- | --- | --- |
| 1 | Reproducible baseline report and replay summary | Paired results, timing, raw hand IDs and bot versions. If no logs are available yet, use synthetic or local histories to validate the parser. |
| 2 | Sampler candidate and exact fixtures | The documented river bias is gone within the expected sampling error. Legal actions and timing pass for seven and eight seats. |
| 3 | Contextual opponent model | Improved predictions on held-out opportunities and chip results that justify changing live decisions. |
| 4 | Heads-up river sizing candidate | Matched improvement on target spots, with suitable behavior against callers, folders and raisers. Extend to multiway only after distinguishing each caller and checking eligible pots. |
| 5 | Optional preflop table and release comparison | A reproducible table build, matched results against v2 and the last candidate, and a final check of the exact submission file. |

Replay analysis and the baseline harness can progress together. Sampler validation comes before tuning the river policy so that changes to opponent response and changes to equity can be evaluated independently.
