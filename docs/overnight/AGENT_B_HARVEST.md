# Harvest candidate: v6 + B1 + finalist features

Agent B, 15 November 2026. This candidate adds 12 switchable features to v6 (`009492e`). They combine B's own B1 river call model with logic ported from the MIT-licensed Fullhouse bots in `packaging/`: Lucas Hsu, londrwus and ZealousEar.

**Status: not performance-tested.** The user chose to skip testing.
- One in-process smoke found a crash in `harvest_bucket` on flop and turn boards: `hand_rank` needs at least five cards. It is fixed in this build, but the fix has not been run in a game yet.
- Every hook is wrapped in `try/except` that returns v6's own decision. A remaining bug therefore switches that feature off for one decision rather than crashing the bot.
- With every flag off except `b1_river_call`, the candidate is meant to play exactly like the B1 build.

Live `bot.py` is unchanged. Ishan owns uploads.

```bash
python research_modules/agent_b/build_harvest_candidate.py bot.py <out.py>
```

```bash
python research_modules/agent_b/build_harvest_candidate.py bot.py <out.py> --off size_jitter bayes_exploit
```

The default build is 54,972 bytes, against the 200 KB limit, with sha256 `07a08c56…c9aa`. It uses the standard library only (`math`, `random`, `itertools`, `time`). The MIT notices with each copyright line are embedded in the generated file.

## Features

| Flag | Source | Rule | Where it hooks into v6 |
|---|---|---|---|
| `b1_river_call` | Agent B | Heads-up river call with tier 0.30–0.90 against an opponent with chips behind. Fold if the pooled logistic pot-share estimate is below the price. Fold-only. | Just before the river `return CALL` |
| `commit_gate` | londrwus `_required_equity_with_margin` | On the flop and turn, add margin once the call is over 30% of the effective stack. The margin rises linearly from 0.08 at 30% to 0.22 at 55% or more. It is multiplied by hand class: set or better ×0.15, two pair ×0.5 (×1.10 on a danger-2 board), board-paired two pair ×1.10, top pair ×1.0 (×1.25 on a dangerous board), a strong draw ×0.55, anything else ×1.25. | Added to v6's call `margin` |
| `small_bet_defense` | Minimum defence frequency, and Thorp's over-fold finding | Facing a flop or turn bet priced at 0.25 or less (a third of the pot or smaller), the margin is 0.012 lower. | Call `margin` |
| `river_underbluff` | Lucas `river_underbluff_fold` | Facing a heads-up river bet of at least 0.66 of the pot from a seat with 12 or more actions and an aggression rate of 0.18 or less: +0.04 margin, or +0.06 when facing a raise. | Call `margin` |
| `bayes_exploit` | Lucas classifier and `exploit_weight`; ZealousEar warm-up | Covered in the next section. | Call margin, value threshold and size, bluff rate |
| `nut_value_sizing` | Lucas `_v16_nutvalue_sizing` | Full house or better, nut flush (we hold the K or A of the suit), or a set on a board with danger below 3 and no four to a straight or flush. At SPR ≤ 2.2, shove. Otherwise, with a full house or nut flush, bet 1.05 pot when unopened or raise to the current bet + 1.15 pot when facing one. | After v6's postflop decision |
| `tiny_donk_punish` | Lucas `_v16mc_tiny_donk_punish` | Facing a flop or turn bet of 20% of the pot or less with a clean overpair, real two pair, a set (danger below 3), nut flush or full house or better: raise to the current bet + 0.70 pot. | After v6's postflop decision |
| `river_block_punish` | Lucas `_v16mc_river_block_punish` | Facing a river bet of 25% of the pot or less with a full house or better or the nut flush: shove at SPR ≤ 2.4, otherwise raise to the current bet + 1.15 pot. | After v6's postflop decision |
| `size_jitter` | londrwus `SIZE_JITTER_MAX` | Postflop raise sizes get ±8% on the chips beyond the call, from a separate per-seat RNG so v6's policy random stream is unchanged. | After v6's postflop decision |
| `limp_punish` | Lucas `_v16mc_preflop_limp_punish` | AA, KK, QQ or AKs with no raise and one or more limpers: raise to (5 + limpers) BB. | After `choose_preflop` |
| `minraise_punish` | Lucas `_v16mc_preflop_minraise_punish` | The same hands facing a single opponent open of 2.2 BB or less: 3-bet to 4.8× the open. | After `choose_preflop` |
| `premium_squeeze` | Lucas `_v16_premium_squeeze_action` | The same hands facing one open plus at least one caller, with no all-in: raise to max(open × (4 + callers), open + 0.9 pot). | After `choose_preflop` |

All three preflop features skip a spot where an opponent is all-in or where the call would cover our stack.

## Bayesian and game-theory layer (`bayes_exploit`)

1. **Evidence.** `on_hand_end` counts public actions for every seat:
   - actions, raises and all-ins;
   - postflop folds and calls facing a bet, split into the cheap, medium and expensive size buckets;
   - VPIP and PFR opportunities and takes;
   - hands seen.
2. **Posterior.** Lucas's MAP classifier gives a posterior over 8 implementation types:
   - Priors: TAG 0.30, Monte Carlo 0.25, neural-net-like 0.10, rule shark 0.10, calling station 0.10, random 0.07, permanent all-in 0.05, folding bot 0.03.
   - The likelihood is weighted Bernoulli over 9 signals: all-in rate, fold-to-bet, call-to-bet, VPIP, PFR, the call rate in each of the three size buckets, and the cheap-to-expensive call gradient.
   - Its folding-bot guard moves that mass to price-sensitive types when the seat still calls cheap bets.
   - A fast override recognises a permanent all-in player.
3. **Confidence gate.** Confidence is 0.8 × the top type's posterior plus 0.2 × the behaviour-style posterior, then × min(1, n/40). The exploit weight is λ = min(1, n/60) · max(0, (confidence − 0.5)/0.3). It is zero for the first 30 hands from a seat (ZealousEar's warm-up). With λ = 0 the bot plays baseline v6.
4. **Capped deviations.** These apply heads-up only and scale with λ times the posterior mass of the relevant type:
   - **Calling station:** value-bet threshold up to −0.06, value size up to +25%, and the flop or turn bluff rate scaled down toward zero.
   - **Folding bot:** the bluff rate goes up by as much as +0.15, and the cap goes from 0.30 to as high as 0.45. Facing its bets, the call margin rises by as much as +0.03, because a rare bettor is value-heavy.
   - **Random or permanent all-in:** the call margin falls by as much as −0.04, which moves our defence toward the minimum defence frequency against a bluff-heavy bettor.

Every shift is at most 0.06 in equity, well inside ZealousEar's ±0.20 cap. v6's own `Profile` posteriors and `range_features` still set the baseline range read.

## Not done

- No paired chip test, and no 10 ms or 25 ms health run of this build. Before any upload, at minimum run `bench.py <candidate> --field pressure --seats 8 --rounds 2 --jobs 1 --timeout 10`, then again at `--timeout 25`. Both should show zero errors, illegal actions and timeouts.
- `research_modules/agent_b/harvest_harness.py` runs the candidate in-process on a fixed clock, with the hooks unguarded so bugs surface. It also counts how often each feature changes v6's action. It was last run before the bucket fix.
- Agent C is researching more features from londrwus, Gunslinger, ZealousEar, Advit and Vikram, plus a ladder opponent census, a pressure-field leak audit and a code review of this port. Its branch is `codex/overnight/c-feature-harvest-e1`. The next implementation batch comes from C's ranked spec.
