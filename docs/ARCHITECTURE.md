# Imperial poker bot architecture

The poker agent in `bot.py` implements six modules for Imperial’s no-limit Hold’em. We support six to eight seats based on actual ladder replays. Every hand starts at 100 BB and a fresh agent remembers the previous hands in its 1,000-hand round. The submission is one Python 3.12 standard-library file up to 200 KB, with 512 MB of memory and 10 s of thinking per round. The live limit rose from 10 to 25 ms per decision on Saturday. Local comparisons keep the stricter 10 ms by default. [Imperial track rules](https://imperialaihack.com/pokerbots#rules)

The supplied architecture proposes six modules. The plan below keeps their goals and defines smaller experiments with measurable outputs. Claude’s full-text review distinguishes results from heads-up limit, three-player Kuhn, heads-up no-limit and six-player no-limit. The proposed +75 to +110 bb/100, fixed metagame mix, 15–20-hand convergence and latency figures are hypotheses. Measure profit, predictive accuracy and the full latency distribution in our games. [Claude’s full-text review](PAPER_REVIEW.md) · [Training results](../TRAINING.md)

## 1. Card representation and a preflop policy

Reuse the bitboard scorer in `bot.py`, its suit-major encoding (`suit * 13 + rank`), the 8,192-entry straight lookup and the two-card strength table. Keep the existing encoding for scorer compatibility. The 1,326 two-card masks are useful as a common basis for blocker checks and exact fixtures. Measure a per-board rank cache by evaluating each compatible holding once and looking up that rank across bet sizes or opponent profiles. Its most useful first case is a heads-up river with repeated queries on the same board.

The position policy grades all 169 starting-hand classes and uses thresholds indexed by distance from the button, with distinct responses to limps, open raises, reraises and shoves. Shorter tables omit the earliest positions. Opponent raise and fold counts modestly shift some thresholds. An offline candidate table could use 169 classes × eight positions × five contexts. Two byte weights per row encode fold/call/raise with the third implicit, about 13.5 KB before encoding. Fit for chip EV against diverse responses at 100 BB and verify measured performance, timing and encoded file size. [Poki preflop simulations and card abstraction](PAPER_REVIEW.md#2-billings-davidson-schaeffer-szafron-2002-the-challenge-of-poker-poki)

## 2. Opponent tendencies and showdown calibration

The per-seat profile counts preflop aggression, folds facing a raise, and fold/call/raise opportunities by street. On heads-up rivers, it also records responses by original bet size. The runtime `posterior()` shrinks rates toward broader estimates. For context `c`, the estimate is `p = (successes + k * prior) / (opportunities + k)`. A separate replay forecast compares three-outcome Dirichlet variants with log loss and Brier score. Fit any population priors by round and opponent on practice data and score on future rounds. [Replay workflow](REPLAY_WORKFLOW.md)

The policy counts turn and river aggression at most once per seat per street per hand, and scores shown hands using the correct board prefix. A turn draw can be weak now and strong on a later street. Reveal frequency shrinks the update because the shown hands are selected by previous action. The estimate adjusts the opponent’s hand weights. A focused comparison can switch off that adjustment to measure its chip and calibration effect.

For opponents that change gears, compare cumulative counts with a second, shorter horizon on a scripted style-switch table. Decaying by opportunity avoids treating a quiet seat as if it faced a bet each hand. The proposed 0.992 decay has an 86-opportunity half-life. Choose the horizon from prediction and chip results. Use the proposed station, nit and maniac features as hypotheses for specific actions, such as an increased value size against proven callers or a cheap position stab against overfolders. Implement each as a small, capped adjustment driven by its own response counts. [Bayes’ Bluff and its Texas Hold’em sample limits](https://arxiv.org/pdf/1207.1411) · [DBBR, Vexbot and the multiplayer Kuhn evidence](PAPER_REVIEW.md#4-ganzfried--sandholm-2011-dbbr)

## 3. Betting histories and ranges

The bot consumes the new portion of the current hand’s public action history each turn. It retains a preflop cutoff and compact per-street pressure by seat. The current street weighs more heavily than earlier ones. A full per-seat weight array can fit in memory. Repeatedly scoring 990–1,081 compatible holdings per seat and rebuilding distributions is the timing risk. The compact estimate supports these next refinements.

1. Process each new public action once per hand. Reset when the hand number, seat layout or history prefix changes. Store the board prefix and pot before the action. Separate limps, calls of raises, opening bets, raises and jams. Test that incremental and replay-from-start modes agree.
2. Begin with a few strength buckets and two or three size brackets. Fit likelihoods on observed action frequencies. When working with shown hands, account for which actions reach showdown. Maintain a broad prior for unconventional hands and mix it into action-conditioned weights explicitly. Check calibration from flop to river, including draws that improve.
3. Expand these compact weights into concrete holdings only in selected heads-up river decisions or when a reusable distribution is demonstrated to save time. Reuse a per-board rank or bucket index across models. Benchmark construction plus sampling together before extending it to multiway spots. [Loki and Poki range updates](PAPER_REVIEW.md) · [Pluribus supplement on belief updates and compute](https://noambrown.com/papers/19-Science-Superhuman_Supp.pdf)

## 4. Equity and equity realization

On the heads-up river, the bot scans up to 990 legal opponent holdings in shuffled order, weights them and scores ties. A deadline-shortened scan is an estimate. Other spots use distinct cards sampled jointly for all opponents and the rest of the board, with weights multiplied over the assigned holdings. This is self-normalized importance sampling. Small samples blend toward equal shares, and narrow multiway ranges can still have low effective sample size. Test cached distributions or better proposals offline against exact fixtures and account for construction time. CPython 3.12’s `random.choices` samples with replacement, so a joint proposal built from individual weighted draws still needs a collision check across all seats. [CPython 3.12 source](https://github.com/python/cpython/blob/v3.12.10/Lib/random.py#L417-L451)

The flop and turn equity estimate already accounts for additional opponents at showdown. Test position, future betting pressure and stack-to-pot ratio as separate adjustments for how much of that equity can be realized. Fit against match results and test on fresh boards or lineups before using a fixed multiway discount. Use raw tie-aware shares for actions that close the betting. The replay audit reconstructed 13,000 actual hands with no change in winner eligibility between contribution layers because continuing players started equal and uncalled amounts were returned. Preserve side-pot correctness in offline fixtures for uneven-stack training formats. [Starter-kit betting and payout rules](../KIT_README.md)

## 5. Small expected-value comparisons

Start in position, heads-up on the river after the opponent checks and with both players able to bet. Checking closes the hand. Let `P` be the current pot and `B` the legal additional bet, capped at the effective stack. For a known opponent holding `h`, `s(h)` is our showdown share. Under an action model with fold, call and raise probabilities `f(h,B)`, `c(h,B)`, and `r(h,B)`, the comparison is:

```text
check payoff = s(h) * P
bet payoff   = f(h,B) * P + c(h,B) * (s(h) * (P + 2*B) - B)
               + r(h,B) * payoff against raise
```

The implementation averages with shared opponent weights across check and up to two legal bet sizes. It groups identical tier/share pairs and scores each group once per size. It values a raise as a fold for this sizing comparison, for a payoff of `-B`. It excludes the raise branch for a wager that puts either seat all in. A second response scenario makes better hands fold less, worse hands fold more, and adds raising pressure. Bet only when the weaker of the two estimated returns exceeds check by a small margin.

With a wager to face, use `equity * (pot + call) - call` for a call that ends the betting and where hero can win the whole pot. The existing `pot` includes the opponent’s wager. Subtracting the call only on losses overvalues calling. Multiway or early-street comparisons need additional response branches. The offline stress test should vary both calls and raises before taking a sizing change live. [Imperial state fields](../KIT_README.md#state) · [Local Best Response](https://arxiv.org/pdf/1612.07547) · [Libratus supplement on off-tree bet sizes and post-processing](https://www.aeaweb.org/conference/2018/preliminary/paper/h9Bs5dth)

## 6. Decision deadlines and release checks

Use the official legal actions and raise-to limits for all betting structures. Set a local soft deadline well below the dealer’s cutoff and use a stage-appropriate fallback for unfinished work. Track latency percentiles and timeout counts in the subprocess harness. Use local elapsed wall time as a proxy for the dealer’s bank and leave headroom for communication and scheduling. Compare long-round headroom and live misses before adding adaptive rollout counts. A controller can take remaining hands and a conservative recent decision-cost estimate as inputs. Compare it to the existing hard cutoff and fixed caps first. The 5,000-hand final needs its own endurance check and confirmation of its time-bank allocation.

Gate a strategy experiment on paired chip differences, performance against a held-out tighter field, a replay review of changed decisions and legal actions under the strict runner. Use practice for feature hypotheses and counted rounds to validate predictive behavior over time. A tiny one-feature patch is easier to verify and roll back. [Local and hosted training](../TRAINING.md) · [Experiment order](../PLAN.md)
