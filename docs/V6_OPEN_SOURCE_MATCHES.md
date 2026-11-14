# v6 matches against open-source poker bots

## Results

| Opponent | Table | Hands | v6 bb/100 | Opponent bb/100 | v6 lead ± paired SE | Pairs v6 led |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| ozeidan/pokerBot policy | Mixed seven-seat | 12,000 | +322.4 | +276.1 | +46.3 ± 36.1 | 3/6 |
| ozeidan/pokerBot policy | Tight seven-seat | 16,000 | +42.3 | −274.8 | +317.1 ± 14.6 | 8/8 |
| Ayush Garg’s RuleBasedAI | Heads-up | 32,000 | −5.2 | +5.2 | −10.5 ± 4.0 | 6/16 |
| Lucas Hsu’s packaged Fullhouse finalist | Tight seven-seat | 40,000 | +8.8 | +24.7 | −15.9 ± 5.8 | 6/20 |

The tested [v6 submission](../bot.py) has SHA-256 `fb00f2bab014f0f52e35828b9605e6479f3a2bf9eedbee680799970f10c4673d`. The Python 3.12 trials used the local Imperial engine with 10/20 blinds, 100 BB stacks reset each hand, no-limit betting, and the dealer’s time limits disabled. Each seed generated a 1,000-hand round. The same round was replayed with v6 and the challenger swapping seats. The standard error is calculated across the per-seed score differences after averaging each pair.

The mixed field used Nit, LAG, Balanced, Tight Aggressive and Calling Station. The tight field used Nit, two copies of Balanced, Tight Aggressive and v2b. Initial batches used seeds starting at 72,053 with a step of 99,991. The fresh RuleBasedAI and Lucas batches started at 1,572,427 and 2,333,146 respectively, with the same step. The heads-up study used the opponent’s native table size. Imperial’s ladder used six to eight seats.

The ozeidan adapter passed simulator state directly into a Python port of the C# decision policy. It used the published preflop lookup and call-cost adjustment in Imperial chip units, 220 uniform postflop samples, and exact heads-up river equity. The original code gets its inputs from the PokerStars client and budgets 4.5 seconds for postflop sampling. The mixed result varied substantially by seed. [C# policy](https://github.com/ozeidan/pokerBot/blob/90c617ae66539f5578f169557495990781f38142/src/Player.cs) · [Odds calculation](https://github.com/ozeidan/pokerBot/blob/90c617ae66539f5578f169557495990781f38142/src/Odds/OddsCalculator.cs)

## Heads-up loss against RuleBasedAI

In heads-up play the engine puts the small blind on the button. v6’s multiplayer preflop formula instead assigned the button the big-blind position and its tighter opening threshold. Across both batches it folded 14,114 of 16,000 unopened buttons (88%). RuleBasedAI folded to 1,333 of v6’s 1,886 opens (71%). [v6 preflop calculation](../bot.py#L121-L161) · [Engine blind positions](../engine/game.py#L172-L176) · [RuleBasedAI source](https://github.com/ayushmgarg/Poker-AI/blob/5865eda6f2161b5d5999892f20d987a9acf910c7/src/ai/rule_based_ai.py)

Correcting just the heads-up preflop position calculation in an experimental copy cut button folds from 88% to 37% across the same fresh 16,000 hands. v6 went from −3.2 to +20.9 bb/100 and finished ahead in all eight seat-swapped pairs. The correction applies only to two seats.

## Seven-seat loss against Lucas Hsu’s finalist

Lucas led in both batches. The gap was 11.5 ± 10.9 bb/100 in the first 16,000 hands and 18.8 ± 6.6 bb/100 in the fresh 24,000. Preflop settlements and showdowns contributed to the gap in both batches. Large river calls against Lucas were a concrete leak that the hand logs let us isolate. [Packaged bot](../packaging/README.md) · [Finalist write-up](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo)

When only v6 and Lucas remained, v6 made 18 river calls costing at least 15 BB each. Those calls lost **390.7 BB** relative to folding at the decision, excluding chips already committed. An exact replay of all 990 legal opponent holdings, using the v6 range weights and the profile accumulated before each hand, still cleared the call threshold on all 18. This isolates the range weights as a source of error in these spots. The replay uses revealed hands to measure realized losses, while the reconstructed v6 equity uses only information available at decision time. [Range weights and river enumeration](../bot.py#L362-L454)

In seed 2,733,110, hand 600, Lucas opened and bet the flop, turn and river. v6 held A♠ Q♣ on A♥ 4♣ K♥ K♦ Q♦ and called 74.45 BB on the river. Its exact weighted equity was 61.5% against a 36.7% pot-odds price and a 41.7% threshold with policy margins. Lucas showed 4♠ 4♦ for a full house. The model reached its pressure cap in this hand, which limits how much it can narrow the range after repeated bets.

## Additional screens

| Opponent | Table | Hands per policy | v6 bb/100 | Opponent bb/100 |
| --- | --- | ---: | ---: | ---: |
| Ayush Expectiminimax | Heads-up | 2,000 | +108.2 | −108.2 |
| Ayush MCTS | Heads-up | 2,000 | +8.7 | −8.7 |
| Ayush Monte Carlo | Heads-up | 2,000 | +116.5 | −116.5 |
| Ayush Hybrid Adaptive | Heads-up | 2,000 | +123.1 | −123.1 |
| B351 BluffPlayer | Mixed six-seat | 4,000 | +64.9 | −23.7 |
| B351 NoBluffPlayer | Mixed six-seat | 4,000 | +70.6 | −23.1 |

The Ayush adapter passed a 25 ms search budget to the policies. B351 was adapted from its own betting interface and played alongside Nit, LAG, Balanced and Tight Aggressive. [Ayush source](https://github.com/ayushmgarg/Poker-AI/tree/5865eda6f2161b5d5999892f20d987a9acf910c7/src/ai) · [B351 source](https://github.com/jcookeak/B351-Texas-Holdem/tree/339b0f67751ecf2c22d1e5dbe9643667be12bd2d)

An earlier comparison against Taher Merchant’s repository used the mixed seven-seat lineup and 12,000 hands per variant. v6 led all six seat-swapped pairs against each of the five working variants tested. The featured AdaptiveRaisePlayer scored −729 bb/100 to v6’s +264. TournamentAIPlayer was closest at +69 to v6’s +257. With its card decoding and raise amounts corrected in the adapter, it scored +80 to v6’s +248 over 8,000 hands. The separate tree-search policy raised an exception on a normal preflop decision. [Taher Merchant’s repository](https://github.com/TaherMerchant25/Texas-Holdem-AI-Poker-2025/tree/291dd0b35d9df77f132f3e0197a3405ce6b15713)

The GitHub topic also lists engines, analysis utilities and research code. Fedden’s repository documents a short-deck training workflow. The published `whatsdis/pluribus` script fails Python compilation, and Breno’s RNN repository contains training code without trained weights. [Python topic listing](https://github.com/topics/texas-holdem-poker?l=python&o=desc&s=stars) · [Fedden](https://github.com/fedden/poker_ai) · [whatsdis](https://github.com/whatsdis/pluribus) · [Breno](https://github.com/BrenoCPimenta/PokerAI)
