# Imperial AI Hack Poker Bot

`bot.py` is a standalone Python 3.12 agent for the Imperial AI Hack AI Poker Bots track. It plays six- to eight-player no-limit Texas Hold’em with 100 big blinds per seat, reset every hand. The submission uses Python’s standard library and requires no external APIs, models, or datasets. [Track rules and upload portal](https://imperialaihack.com/pokerbots)

## Strategy

- **Preflop.** The policy scores 169 starting-hand classes with opening thresholds relative to the button. It considers limpers, reraises, shove size, and opponent raise and fold rates.
- **Postflop.** Public betting history shapes per-seat ranges. A bitboard evaluator scores card-disjoint joint samples and scans legal heads-up river holdings within the deadline. Showdown equity accounts for ties.
- **Adaptation.** Per-seat estimates track betting opportunities and shown strength by street. In position on a heads-up river, the bot compares checking with two legal bet sizes under different fold, call and raise assumptions.
- **Runtime.** The bot uses a soft postflop deadline starting at 2.7 ms and narrows the search when its estimated round time grows. Raises stay within the engine’s legal range.

## Research and benchmark selection

The [architecture](docs/ARCHITECTURE.md) maps the research to testable modules, and the [development plan](PLAN.md) prioritizes them. The [training guide](TRAINING.md) covers sparring and reproducible comparisons. The [ladder replay report](docs/LADDER_REPLAYS.md) records results from official hands. The [v6 open-source match report](docs/V6_OPEN_SOURCE_MATCHES.md) gives local results and traces v6’s losses to specific decisions.

Results below come from different fields, stack depths, rule sets, and evaluation protocols. The heads-up results use Slumbot as a reference, with uncertainty reported where available. The Fullhouse placings represent multiplayer tournament results. These numbers have no common ranking with the Imperial field.

| Bot or repository | Published or self-reported result | Strategy examined |
| --- | --- | --- |
| DecisionHoldem | Authors report over **+73 bb/100** vs Slumbot across about 20,000 hands and over **+70 bb/100** vs OpenStack across about 2,000 hands. | Blueprint with depth-limited solving and plausible opponent ranges. [Paper](https://arxiv.org/abs/2201.11580) · [GitHub](https://github.com/AI-Decision/DecisionHoldem) |
| GTO Wizard / Ruse | **+19.4 ± 4.1 bb/100** vs Slumbot, reported by the authors. | Runtime solving and a standardized external benchmark. [Benchmark paper](https://arxiv.org/abs/2603.23660) |
| AlphaHoldem | **+11.16 ± 1.61 bb/100** vs Slumbot across 100,000 hands. | Lightweight learned policy trained through diverse self-play. [AAAI paper](https://ojs.aaai.org/index.php/AAAI/article/view/20394) |
| ReBeL | **+4.5 ± 0.5 bb/100** vs Slumbot. The paper reports one standard deviation. | Self-play reinforcement learning plus public-belief search. The public implementation covers Liar’s Dice. [Paper](https://arxiv.org/abs/2007.13544) · [GitHub](https://github.com/facebookresearch/rebel) |
| Pluribus | **+4.8 bb/100**, standard error 2.5, against five elite professionals in 10,000 six-player hands. | Multiplayer baseline policy followed by in-hand refinement. NoRegrets is an independent reconstruction. [Science paper](https://doi.org/10.1126/science.aay2400) · [NoRegrets](https://github.com/conorarmstrong/noregrets) |
| Lucas Hsu’s Fullhouse bot | Author reports **5th** in the Fullhouse international final. | Value-heavy chip accumulation, positional adjustments, and selective aggression. [GitHub](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo) |
| Advit’s Fullhouse bot | Author reports **12th** in qualifying and **15th** in the international final. | Deep CFR and evaluation against a pool of opponent policies. [GitHub](https://github.com/advitrocks9/fullhouse-bot) |
| Purujit Aggarwal’s Fullhouse bot | Author reports **top 100** of roughly 300 teams. | Position-aware preflop ranges, multiway Monte Carlo, and Bayesian opponent profiling. [GitHub](https://github.com/PurujitAggarwal/Fullhouse-hackathon-poker-bot) |
| ASHE and QuantPlay | ASHE’s authors tested on multiple opponent archetypes. QuantPlay reports **−21.1 ± 9.4 bb/100** against GTO Wizard AI. | Adaptation and exploitation, benchmark sensitivity, and the limits of scripted opponents. [ASHE paper](https://nn.cs.utexas.edu/downloads/papers/xun.aaai18.pdf) · [QuantPlay](https://github.com/aeneassoft/QuantPlay) |
| MaxSmd’s Poker AI | Author reports **+7.9 ± 26.0 bb/100** vs Slumbot, with the interval crossing zero. | A Rust blueprint and real-time re-solving. The match illustrates the variance introduced by a few large pots. [GitHub](https://github.com/MaxSmd/poker-ai/blob/main/docs/summary.md) |

The agent uses the official Imperial interface and the compact preflop, opponent modeling, shared sampling and limited lookahead ideas in the [architecture](docs/ARCHITECTURE.md). The [current framework handoff](docs/CURRENT_FRAMEWORK.md) records the live build, testing and the work in progress.

## Local testing

The repository includes the Imperial starter engine, example opponents and three published Fullhouse policies adapted for local sparring. Run the commands from the repository using Python 3.12. [Training guide](TRAINING.md)

```sh
python bench.py bot.py --field kit --seats 7 --rounds 4 --seed 9694 --jobs 1
python bench.py bot.py --field mixed --seats 8 --rounds 4 --seed 9795 --jobs 1 --record training-data/mixed-eight
```

The runner defaults to a 10 ms decision limit and 10 s round bank. Use `--timeout 25` to match Saturday’s live setting. The kit’s random example can vary between repeats. Use the seeded mixed or tight opponents for paired strategy comparisons. [Replay collection and analysis](docs/REPLAY_WORKFLOW.md)
