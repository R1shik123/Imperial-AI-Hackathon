# Imperial Poker Bots development plan

The objective is to improve chips won per 100 hands at seven- and eight-seat tables. Each hand resets stacks to 100 big blinds. Opponent reads carry across a round, and the uploaded agent has to fit in one Python 3.12 file within the portal’s size and timing limits. Frozen live v3 in `field/v3.py` is the comparison baseline. Record the uploaded version and file hash for each ladder result. [Imperial rules and starter kit](https://imperialaihack.com/pokerbots) · [Architecture and supporting research](docs/ARCHITECTURE.md)

## 1. Establish a testing architecture

| Layer | Reuse | Add |
| --- | --- | --- |
| Rule and math checks | `engine/cards.py`, evaluator verification in `benchmark.py`, and the sampler examples in [RESEARCH.md](RESEARCH.md#current-sampler-check) | Small reproducible cases for card removal, split pots, all-ins and side pots, uncalled refunds, reopening, legal raise-to amounts, and round resets. Compare heads-up river estimates with exact enumeration of all 990 compatible holdings under the same range weights. |
| Fast strategy checks | `benchmark.py` and the policies in `field/` | Controlled cases for a tight opening range, an overfolder, a caller, a shover, and an opponent that changes style. Compare one feature at a time and repeat promising changes against a lineup excluded from tuning. |
| Tournament-style checks | `local_sim.py` for the official examples and `bench.py --vs` for paired field matches | Run both seat counts. Keep baseline and candidate at the same seat for each deal block, rotate seats across blocks, and use independent seeded opponents for each run. Report paired `bb/100` differences and uncertainty across blocks. Keep the tight lineup visible on its own. |
| Runtime checks | `engine/players.py` and its subprocess runner with receipt-based deadlines | Extend the latency report from mean and maximum to p50, p95 and p99. Report timeouts, exceptions, illegal replies and time-bank fallbacks. Run the timing pass with one benchmark worker to reduce interference. Verify the uploaded version’s misses in the portal. |

Start with this comparison once there is a candidate file:

```powershell
py -3.12 bench.py candidate.py --vs field/v3.py --seats 8 --rounds 24 --seed 1 --jobs 1 --record training-data/candidate-eight
```

Treat 24 rounds as an initial screen. Use fresh seeds and a held-out lineup to confirm worthwhile changes. For a promotion decision, look for a meaningful paired improvement, review losses on tight tables, and check operation under the 10 ms decision limit and 10 s bank. Reuse the same baseline and seed manifest across candidate runs. If the uncertainty can still hide a meaningful loss, record the result as inconclusive and keep testing. [ACPC duplicate-deal method](https://onlinelibrary.wiley.com/doi/full/10.1609/aimag.v34i2.2474)

## 2. Analyze game replays

Download completed practice and counted rounds from **Your results → Hands → Download all hands** or use `fetch_hands.py` with the team token. Keep raw histories under the already ignored `hands/` directory. Save round metadata, including bot version and reported missed decisions. [Team results and hand histories](https://imperialaihack.com/pokerbots#team)

Use `analyze_training.py hands` for the first offline report. It reads the portal downloads, local dealer replays and hosted Arena matches. For dealer and portal events it follows blinds, raises, calls, refunds and payouts, and checks chip conservation and visible card uniqueness. Keep round and hand identifiers in follow-up diagnostics. [Practice and counted replay results](docs/LADDER_REPLAYS.md)

- **Round report.** Show hands, chips, `bb/100`, missed decisions and bot version. Break results down by position, number of opponents, street and facing-bet size. Flag large pots and recurring spots, such as medium-strength hands calling large late bets. Large losses are a review queue, since even a good decision can lose a stack.
- **Opponent report.** Show numerators and denominators for opening raises, reraises, calls, and folds facing pressure. Split postflop behavior by street, size and number of players only where observations support it. Use shown hands as conditional evidence, and score a turn action on the turn board even if the hand later improved.
- **Decision comparison.** Replay each logged decision with the baseline and candidate using only information available at that time. Feed prior hand summaries to preserve the bot’s table memory. Flag differences in calls, raises, predicted equity and sizing. Stop treating the recorded continuation as a counterfactual once the candidate chooses a different action. Compare actual candidate profit in simulations or fresh rounds.

Use early rounds to design features and later rounds or distinct opponent lineups for evaluation. Folded opponent cards are unavailable. The ladder’s missed-decision count may support version-level diagnosis even when the exact affected hand is unavailable.

## 3. Bot infrastructure and first strategy changes

Keep `Agent.act()` and `on_hand_end()` as the engine entry points and keep `bot.py` self-contained. Put replay analysis, table generation and benchmarking outside the submitted file. Use the existing feature flags for controlled comparisons or add a temporary switch for each new experiment. Log the bot commit or SHA-256, seed, lineup, seat count, configuration and timing limits offline. For end-to-end testing, load the exact single file that would go to the portal.

1. **Test a small adjustment for expensive river calls.** First isolate the new turn/river showdown calibration. Then compare the original rules with a narrowly defined call adjustment for a private pair plus a paired board. Test cheaper calls and stronger private two pair alongside it. Apply the replay evidence to feature selection and use fresh deals for the profit comparison.
2. **Test a small Bayesian response model.** Start with separate Beta counts for binary events such as fold versus continue, using actual opportunities. For fold/call/raise outcomes, use a Dirichlet count vector when raises materially affect the EV estimate. Shrink a seat’s sparse context toward broader behavior. Compare predictive log loss, Brier score and paired chip results against v3’s pooled statistics. Measure cold starts over the first 100 hands and test time decay independently against style switches. [Bayes’ Bluff](https://arxiv.org/pdf/1207.1411) · [Vexbot](https://doi.org/10.1007/11674399_2)
3. **Check the weighted sampler separately.** Exact heads-up river enumeration measures the original sampler’s uniform-fallback bias. The two isolated runtime changes tested to date have inconclusive chip results. Work next on a tested zero-sample fallback and compare seat-order effects against an offline joint sampler. Use measured calibration and latency to choose where a cached range is worth building. [Sampler cases and source review](RESEARCH.md#current-sampler-check) · [Reproducible comparison](TRAINING.md#first-results)
4. **Test one river sizing decision.** Start in position and heads-up after a check. Compare check with two legal bets using shared holdings and a response model with fold, call and raise. Build size-aware response curves from actual opportunities first. Check kept value on many observed high-card and weak-pair hands, so require each bet to improve over its checked-back value. Stress-test against scripted callers, folders and raisers. [Decision model](docs/ARCHITECTURE.md#5-small-expected-value-comparisons) · [Local Best Response](https://arxiv.org/abs/1612.07547)

## 4. Which tables to use or build

| Table | Source and decision |
| --- | --- |
| Hand-ranking tables | Use the generated straight mask table and direct evaluator already in `bot.py`. All 2,598,960 five-card combinations matched the official engine. Treat external evaluator designs as profiling references if evaluation later proves to be a bottleneck. [PHEvaluator](https://github.com/HenryRLee/PokerHandEvaluator) |
| Exact river equity fixtures | Generate locally from `engine/cards.py` and the defined opponent weights. Store a handful of positions and expected shares in tests. Board and hero blockers matter, and live opponent weights change during a round. |
| Preflop policy | Start with the existing policy, then generate a compact candidate offline from self-play or controlled simulation. Use the 169 suit-equivalent starting-hand classes, actual 7/8-seat position, and contexts such as unopened, versus limpers, facing one raise and facing a reraise. Add a size or caller bucket only if replay data and held-out results support it. Check any external reference for seat count, stacks, antes/rake, action history and reuse terms before treating it as a source. DecisionHoldem provides a useful example of the abstraction in heads-up play. [DecisionHoldem paper](https://arxiv.org/pdf/2201.11580) |
| Postflop policy tables | Defer a full flop/turn/river lookup. Generate a tiny board-texture or strength lookup only if profiling or matched tests identify a benefit. A joint hole-card and board index must preserve relative suits and blockers. Waugh’s algorithm is a reference if we actually need suit canonicalization. [Hand isomorphism](https://www.cs.cmu.edu/~kwaugh/publications/isomorphism13.pdf) |
| Opponent response tables | Build in memory from observed actions each round, seeded with priors developed offline. Back off to broader estimates for rare contexts, and measure the predictive improvement before adding more buckets. |

A first preflop experiment with separate seven- and eight-seat positions, 169 classes, five action contexts and two one-byte weights per row uses **25,350 bytes** before source encoding. The third weight follows from their sum. Generate the values reproducibly, then verify file size and startup time. External tables can inform the design when the stack depth, positions and assumptions are known.

## Execution order and deliverables

| Order | Deliverable | Evidence to check |
| --- | --- | --- |
| 1 | Frozen v3 comparison and replay summary | Paired results, strict timing and official replay validation are available. Keep collecting counted v3 results. |
| 2 | Narrow river calls and showdown calibration | Compare each change separately with v3 and check the expensive-call subgroup on fresh deals. Track both false folds and chips lost on calls. |
| 3 | Contextual response model and compact range filter | Improve held-out predictions first, then verify impact on chip results and decision latency. Keep exact river fixtures to isolate distribution changes. |
| 4 | Heads-up river sizing | Compare check and legal bets against different continuations. Expand to multiway after accounting for each player’s response and pot eligibility. |
| 5 | Preflop table and release comparison | Pursue the table if position-specific adjustments justify more detail. Verify the exact submission file, ladder misses and longer-round timing. |

Track opponent-response and equity changes independently. Use a fresh opponent lineup and seeds for the combined test before replacing the live baseline.
