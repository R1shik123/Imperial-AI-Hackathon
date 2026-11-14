# Imperial AI Hack Poker Bot

`bot.py` is a standalone Python 3.12 agent for the Imperial AI Hack AI Poker Bots track. It targets seven- and eight-player no-limit Texas Hold’em with 100 big blinds per seat, reset every hand. The submission uses Python’s standard library and requires no external APIs, models, or datasets. [Track rules and upload portal](https://imperialaihack.com/pokerbots)

## Strategy

- **Preflop.** A compact hand-strength table drives opening, isolation, blind defense, and reraising. Position, bet size, other callers, and the aggressor’s observed raise frequency adjust the thresholds.
- **Postflop.** The bot samples opponent holdings from ranges conditioned on public betting and observed tendencies. An original bitmask evaluator scores five- to seven-card hands. The equity estimate accounts for tied showdowns and informs calls, value bets, and raises.
- **Adaptation.** The bot tracks each seat’s voluntary preflop entry, raises, postflop aggression, and folds when facing bets. It sizes up against frequent callers with strong hands and mixes a limited number of bluffs against frequent folders. All observations reset at the next table.
- **Runtime.** Equity sampling has a per-decision budget of about 2 ms, with additional headroom for the tournament’s message handling. Raises are clamped to the legal range provided by the engine.

## Research and benchmark selection

The [architecture](docs/ARCHITECTURE.md) maps the research to testable modules, and the [development plan](PLAN.md) prioritizes them. The [training guide](TRAINING.md) covers sparring and reproducible comparisons. The [ladder replay report](docs/LADDER_REPLAYS.md) records results from official hands.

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

This implementation uses the official Imperial `Agent` interface and borrows ideas from the research. DecisionHoldem informed range conditioning, the Fullhouse bots informed positional and value-oriented rules plus fast multiway equity, and ASHE informed opponent profiling and diverse test lineups. The bot’s own source, thresholds and evaluator were written for this event.

## Local testing

Download and unzip the [official starter kit](https://imperialaihack.com/imperial-ai-hack-pokerbots-kit.zip), then run these from the repository. Replace `KIT` with the extracted folder path. On Windows use `py -3.12` if `python` points to a different version.

```sh
python KIT/local_sim.py bot.py --rounds 5 --seed 8319
python benchmark.py KIT --rounds 8 --seed 37601 --subprocess
python benchmark.py KIT --rounds 4 --seed 72691 --seats 7 --subprocess
```

The official simulator uses unseeded randomness inside its random house bots even when the deal seed is fixed. `benchmark.py` uses seeded scripted opponents and rotates the hero seat. It also checks the ordering and ties of 15,000 five- to seven-card hands against the official evaluator. The subprocess option includes the official 10 ms decision limit and 10 s round bank. Remove it for faster iteration, with elapsed time measured inside the agent’s call.

The three local lineups cover tight value players, selective aggressors, loose players, frequent bluffers, and a calling station. These lineups offer a reproducible stress test. Their scores do not estimate how the bot will fare against the event field.

### Submitted version

The results in this section are for the bot uploaded as v1. The repository now includes a follow-up fix that distinguishes board-only pairs from pairs improved by a hole card, plus a shorter equity sampling deadline to leave more time for the engine's message handling.

Each result is in big blinds per 100 hands. The scripted lineups used eight 1,000-hand rounds per seed. The official house run used five 1,000-hand rounds.

| Opponents | Hands | bb/100 | Timeouts |
| --- | ---: | ---: | ---: |
| Official house bots | 5,000 | +506.2 | 1 |
| Mixed, seed 37601 | 8,000 | +316.9 | 0 |
| Tight, seed 37601 | 8,000 | −9.7 | 0 |
| Loose and aggressive, seed 37601 | 8,000 | +491.9 | 0 |
| Mixed, seed 492763 | 8,000 | +273.2 | 0 |
| Tight, seed 492763 | 8,000 | −21.5 | 1 |
| Loose and aggressive, seed 492763 | 8,000 | +521.3 | 0 |
| Mixed, seven seats, seed 72691 | 4,000 | +257.2 | 0 |
| Tight, seven seats, seed 72691 | 4,000 | −22.3 | 0 |
| Loose and aggressive, seven seats, seed 72691 | 4,000 | +478.2 | 0 |

The runs produced zero bot errors and zero exhausted time banks. The longest round used 2.0 seconds of the 10-second allowance in the official simulator. The three tight-lineup samples lost chips, with round-level standard errors of 13.4, 11.3 and 21.7 bb/100 respectively. Single 1,000-hand pot-limit and fixed-limit compatibility runs also completed with zero timeouts, errors or exhausted time banks.

The portal accepted the submission after sandbox validation. In its first live test, Practice 7 on Table B, v1 finished 1,000 hands at **−6.7 bb/100** (−1,335 chips). The portal recorded three missed decisions and showed no other problems. [Imperial Poker Bots](https://imperialaihack.com/pokerbots)
