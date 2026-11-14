# Game-analysis research (in progress)

Research only, no bot changes. Source notes are below, condensed from full reads of each paper. Every paper here was read in full, except where marked.

**Not obtainable:**
- MIVAT (White & Bowling, IJCAI 2009)
- Ponsen et al., AAAI 2008
- Xu thesis, UCLA 2024
- Siler 2010 (paywalled)

**Unverified:** the reader recalled that newer PokerKit versions include equity and statistics helpers (`calculate_equities`, `Statistics`, `HandHistory`). Check this against the repository before relying on it.

**Our live log format (checked):**
- Each hand has these keys: `n`, `button`, `sb`, `bb`, `start_stacks`, `hole`, `showdown`, `board`, `events`, `results`, `result`.
- `hole` holds our cards plus every hand shown at showdown.
- `events` are `post`, `act`, `board`, `refund` and `win`.

**Evaluator timing:** 200 calls to `hand_rank` take a median of 0.31 ms on this Mac (Python 3.11), and 1,000 calls take 1.54 ms.

### Kan MSc 2007 (read fully): DIVAT detail. HU limit only. Baseline bet-for-value policy (fold if strength < bet/(pot+bet)+offset; offsets pre 0, flop .075, turn .10, river 0; Pell thresholds .58/.825/.93/.965). AIE fast but biased; ROE unbiased (V(h)=E[V(hc)|h]). DIVAT diff = ROE(actual)-ROE(baseline) per street. Unbiased for ANY consistent baseline. Variance factors 2.4-7.4x (table). Duplicate+DIVAT ~16x vs one-sided bankroll (Fig 4.7). Per-street breakdown found leaks (thecount preflop over-folding; Hyperborean A/B: trickiness filter +0.04 sb/g on turn+river, preflop unchanged = control). Multiplayer proposal: per-ACTION equity deltas -> i-affects-j crosstable (Table 6.1). NL proposal: bet set {1/2P,P,2P,all-in}. Needs all hole cards; runtime hybrid (DIVAT on showdown hands, money otherwise) unproven/biased. Baseline must not be our own bot. Limitations: slowplays penalised immediately; streets not independent.
### DIVAT ICGA 2006 (read fully, tables checked on renders): unit = betting round; DIVAT_round = actual net equity - baseline net equity from same start state; zero-sum. Table 1 thresholds (pre/flop/turn Make .58/.825/.93/.965, river .64/.85/.94/.97; fold offsets 0/.075/.10/0). Needs complete-knowledge log (fn30 p.18); runtime DIVAT = unspecified. SD table: AC vs AR 6.856->2.93 (5.5x); PsOpti4 self 4.691->1.863 (6.34x); Ps4 vs Ps6 4.75->1.93 (6.05x), duplicate DIVAT 1.178 (16.25x vs one-sided money); thecount 5.756->2.109 (7.45x); Vexbot 5.611->2.696 (4.33x). Games for 95% on +0.112 sb/g: money 7,260; DIVAT 1,200; dup money 870; dup DIVAT 450 (p.18). Smoothing over 5 parameter sets (p.12). Robustness: turn offset .05/.10/.15 -> .0105/.0109/.0134. Leak finding by round: thecount preflop -0.08 (16% preflop folds); Vexbot flop -0.032/river +0.070. NL "fairly straightforward", multiplayer future. Validation = flat line in zero-EV self-play.
### IS ICML08 (read fully): N-player framework; experiments HU limit, 1M hands. Estimators: Basic IS, Early Folds, All Cards (re-score line under all our holdings; opponents can't condition on our cards), + control variate (DIVAT/BC-DIVAT). Thm1 unbiased if logging strategy full support. On-policy RMSE/1000 hands: Basic 161, DIVAT 61, AC+EF+BC-DIVAT 56 (~8x fewer hands). Off-policy CFR8 from S2298: Basic bias 200±122 RMSE 1988; AC+EF+BC-DIVAT 2±12 RMSE 80. Partial info: DIVAT variants biased (81-244); AC ok (bias n.s.). Pitfalls: needs our action probs for every holding; deterministic/argmax bots break Basic IS; bet-size overlap; opponents must not adapt.
### LBR 2017 (read fully): HU NL 200bb. Range tracking via exact Bayes on opponent's full strategy; call-down assumption; U(bet)=fp*pot+(1-fp)[wp(pot+a)-(1-wp)(asked+a)]. Bet sets fc/fcpa/56 sizes 0.05*1.15^k. Results: ACPC bots >3180 mBB/h exploitable (>4x always-fold 750); always-call 49.0 BB/h vs ~50 BR. Full Cards bot: LBR -536 (fcpa), 2403 with 56 bets hard translation. Rounds 3-4 only stronger. Needs opponent's exact strategy; lower bound only; doesn't predict H2H (Act1 least exploitable but lost to Slumbot). 1000 hands <30 min (fc) to 8 h (56 bets).
### Response functions AAAI14 (read fully): exploitability incomplete; ladder of responders v_f; CFR-f; Leduc only, plots only; exploitability-ranking correlation 0.15/0.30 (Waugh 2009 cited).
### GTO Wizard Benchmark (read fully): HUNL 200bb only, 5,000 hands/agent, AIVAT server-side (black box), "threefold SD reduction ~10x fewer hands". Metrics: raw bb/100, AIVAT score, All Hands Chips, Chance Correction, Action Correction, AIVAT SD; rank by 95% CI lower bound. Raw vs AIVAT sign flips at 5,000 hands (GPT-5.4 XH +29.05 raw vs -17.84 AIVAT). Table 2 "±" mostly 1.96x SD (CI) despite caption. No multiplayer; agent/AIVAT code not released.
### PHH (read fully): TOML-based; NT fields variant, antes, blinds_or_straddles, min_bet, starting_stacks, actions; actions d db/d dh/f/cc/cbr(to)/sm; ?? for unknown cards; players ordered SB..BTN; custom fields "_x"; no payoff field; parser in PokerKit 0.147 ms/hand; dataset 10,088 hands incl. 10,000 Pluribus hands. No converter.
### PokerKit paper (read fully): state machine, rule verify; 847 games/s, eval 1.02M/s vs Treys 3.23M (Py3.11). Paper has NO equity/range/stats utilities or PHH; (reader's unverified knowledge: later versions add HandHistory, calculate_equities, Statistics; MIT; Py>=3.11) -> must verify in repo.
### Poker Arena 2026 (read fully): 7 LLMs, 1,000 hands, escalating blinds. Stats: VPIP, PFR, AF=(b+r)/c, VPIP by position, fold-to-bet, bet freq; 9 axes (bet-size histogram L1 vs reference, bluff equity<0.35, JSD adaptation, composure after bad beats, mixing=1-modal share, positional Spearman w/ refs UTG .22 HJ .27 CO .33 BTN .45 SB .55 BB .75). Bootstrap over sessions, paired matched-seed tests. Many internal contradictions (ablation labels, Spearman 0.50 vs 0.571, Table 6 vs overall VPIP). No code release. App A: 1,000 hands too small for NL variance.

### Guo, Khuu, Zhu, Rosenthal & Schoenberg 2019, "Distinguishing luck from skill through statistical simulation" (Comm. Stat. Sim. Comp.)

**Read:** in full. Tables 1, 3 and 5 are unreadable in the extracted text, and the figures survive as captions only.

**Definitions (Sec. 3):**
- Equity = win probability × pot, assuming no future betting.
- Expected profit = equity − own bets.
- Luck = the change in expected profit caused by card deals.
- Skill = the change caused by betting rounds; fold equity counts entirely as skill.
- Luck + skill = net chips for the hand.
- Pre-flop blinds:
  - Big blind: 4mp − 2m.
  - Small blind: max{4mq − 2m, −m}.
- Win probability: Monte Carlo with M = 2,000 pre-flop; exact enumeration after the flop.

**Data:** heads-up simulation only. Six toy bots, 20,000 chips, 50/100 blinds, stacks reset every hand. 14 pairings × 3,000 hands.

**Results:**
- Skill exceeded luck in 26 of 28 cases, and was more than 5× luck in 19 of 28.
- |ρ(luck, skill)| < 0.25 in 20 of 28.
- Removing all-in pots reverses some verdicts (Tables 9–10).
- The paper says skill has a smaller standard error than the chip result, but its own Tables 9 and 10 contradict this.
- No hands-needed estimate is given.

**Fit for us:** needs every player's cards at every street, so it applies to the **local simulator only**. It has no multiway or side-pot treatment.

### Potter van Loon, van den Assem & van Dolder 2015, "Beyond Chance? The Persistence of Performance in Online Poker" (PLoS ONE e0115479)

**Read:** in full. Table 1 is scrambled. In Table 5 the model assignments are tentative. Supplementary appendix S1 is absent.

**Data:** 456.1M player-hands of no-limit hold'em cash games from 2009–10, big blinds of $0.25, $2 and $10. Results are rake-corrected.

**Metrics:**
- SPM = bb/100.
- PRM = BB_i / (s_i·√n_i), the per-player t-statistic.

**Results:**
- Hand-weighted deciles: the top decile scored +5.1 bb/100 against −5.9 for the bottom.
- Player-level rank correlation between periods: 0.07–0.15.
- Regressions: past SPM explains R² 2.2%, past PRM 4.9%.
  - Tightness (1 − VPIP) explains 1.2% / 3.5% (SPM / PRM).
  - Aggressiveness explains 0.7% / 2.1%.
  - Tight and aggressive play predicts better results, but only weakly.
- Hands needed for the better group to be ahead 75% of the time:

  | Groups compared | PRM | SPM |
  |---|---|---|
  | Top vs bottom percentile | 1,471 | 2,139 |
  | Top vs bottom decile | 6,512 | 7,293 |

- Siler 2010 is cited only for the claims that playing style relates to performance and that style differences shrink at higher stakes. The paper does not test this itself.

**Takeaway for our analysis:**
- Report PRM (per-hand mean ÷ standard error) alongside bb/100.
- Compare bot versions with the 75% "horse race" criterion: how often the better version is ahead over a given number of hands.
- Style statistics such as VPIP and aggression predict results only weakly.

**Estimate for our setting (reader's arithmetic, not from the paper):** our per-hand standard deviation is about twice theirs, so an equal edge would need about 4× as many hands.

### AIVAT (Burch et al., arXiv 1612.06915 and AAAI-18) and Zinkevich et al. 2006, "Optimal Unbiased Estimators" (AAAI-06)

**Read:** both, in full. In the extracted text the summation signs and fractions are flattened, and the tables are flattened but recoverable.

**The 2006 advantage sum:**
- Estimate = u(h) + Σ over "known" events of [E_k V(h·e) − V(h·e_obs)].
- "Known" events can include **our own bot's policy**, not just the card deals.
- The estimate is unbiased for **any** fixed V; a better V only lowers the variance.
- Theorem 3: the true conditional value gives the minimum-variance estimator.
- DIVAT is the special case where V comes from a bet-for-value policy, which needs every player's cards.
- DIVAT results (heads-up limit), SD in sb/hand:
  - self-play: 4.9 → 2.1, about 5.7× fewer hands;
  - expert vs program: 5.5 → 2.0, about 7.2× fewer;
  - the expert match needed 800 hands to exclude break-even with money, 100 with DIVAT.

**MIVAT:**
- Adds one term per chance event: E_o[u(o)] − u(o).
- Corrects for card luck, but not for luck from actions drawn out of a randomised strategy.

**AIVAT:**
- AIVAT = base value + Σ_H k_H.
- The base value comes from "imaginary observations": the hand re-scored over all of our possible private holdings, weighted by the probability that we play this line with each.
- Each k_H term is the expected value before our choice minus the value after the observed choice, averaged over our holdings weighted by reach probability.
- **What it needs:**
  - our full strategy for every holding at every decision;
  - any value function u;
  - the opponents' hole cards, which define the partitions H.
- **Results:**

  | Test | SD before | SD after |
  |---|---|---|
  | Leduc self-play | 3.513 | 0.0038 (−99.9%) |
  | Leduc, Nash vs random call/raise | 5.761 | 1.437 |
  | Heads-up no-limit bots, 1M games | 25.96 | 8.10 (−68%, about 10× fewer hands) |
  | DeepStack vs pros, 44,852 games, stacks reset every hand | 492±220 mbb/g | 486±40 mbb/g (−85% SD, 44× fewer games) |

  - The DeepStack match used DeepStack's own value estimates as u.
- **Players:** no experiments with more than two players. The formalism allows any number of players. With 7–8 seats, the opponents' action randomness stays uncorrected.

**What we can compute:**
- **Live logs:** these terms are computable and exactly unbiased:
  - our hole-card term, E over 1,326 combos of V_pre − V_pre(ours);
  - our action terms, Σ_a σ(a)V(a) − V(a_obs), which need σ logged live at decision time.
- **Live logs, board-card terms:** only approximate (card removal from opponents' unseen cards). Full AIVAT can't be computed live because opponents' cards are needed.
- **Local simulator:** everything, including exact board-card terms and full AIVAT with Pa = {chance, us}. Full AIVAT is costly: about 1,000 holdings per decision. Duplicate seat rotation can be layered on top.

**Pitfalls:**
- Using a σ that differs from the one actually sampled biases the action terms. Monte Carlo rollouts and deadline fallbacks make this likely, so log σ live.
- A wrong deck distribution biases the chance terms.
- V must not use information from later in the hand, and must not be fitted on the same hands being evaluated.
- Seat effects need rotating seats evenly, or a correction term of their own.
- The 2006 paper warns that "cards face-up" style metrics are biased.
