# Six-seat Fullhouse finalist sparring

15 November 2026. The internal rotation has 22 unique opponents across six lineups. The new `finalists` lineup seats Gunslinger, londrwus and ZealousEar alongside Lucas and Vikram. The three additions beat v6 on the six-seat pressure lineup below. The results are specific to these match conditions.

## Source and strategy

| Policy | Published result and approach |
| --- | --- |
| Gunslinger | Fourth in the international finals. Range sampling, opponent adaptation and an equity-based betting policy. [Pinned source](https://github.com/TimoJanssen1/tumbleweed/tree/38b701d907b2fe1caf7149c8eedfec5c29b77a77) |
| londrwus | 26th in the finals and first in qualifying. Opponent-aware equity, value sizing and polarized barrels. [Pinned source](https://github.com/londrwus/fullhouse-poker-bot/tree/7f555af4e09baec79f609b5c174169b778667840) |
| ZealousEar | Top 40 in the finals. Preflop ranges, postflop Monte Carlo equity, board texture and learned field priors. The files in this repository come from the finals submission archive. [Pinned finals branch](https://github.com/ZealousEar/PokerBot/tree/48163851f4b17b4e8bf0685798b252ed4e105c42) |

The three policies and their MIT notices are stored in [packaging/finalist_sources](../packaging/finalist_sources). The adapter translates Imperial's 10/20 chips to the original 50/100 units, passes public actions and seats, and maps the chosen wager back to a legal Imperial total. It retains the original decision code and data. The required Python packages are `eval7` 0.1.11 and, for ZealousEar, NumPy 1.26.4. The runner checks its native evaluator and checks that ZealousEar loads its shipped decision code and field priors. A 1,000-hand finalist round on Windows reported those versions and completed with zero timeouts, errors, illegal actions or exhausted banks.

## Controlled matches against v6

Each match used six seats, 10/20 blinds, a 100 BB reset each hand and unrestricted no-limit betting. Both bots played at the same table. For each pair of rounds, the two bots swapped seats on the same deal sequence and the four supporting opponents kept their seats. v6 used SHA-256 `fb00f2bab014f0f52e35828b9605e6479f3a2bf9eedbee680799970f10c4673d`, a 25 ms decision limit and a 10 s round bank. The opponents had up to 2 s per decision and no round bank.

The tight screen used Lucas, Vikram, the balanced bot and the starter kit’s tight-aggressive bot. It used eight pairs of 400 hands per leg per entrant, starting with seed `718336`. The pressure confirmation used Lucas, repeated counterraises, a large-bet bluffer and a polarized river bettor. It used 12 pairs per entrant with fresh seeds starting at `268153`. All 124,800 measured hands completed with zero timeouts, errors, illegal actions or exhausted banks across the tables.

The gap is the entrant’s win rate minus v6’s in big blinds per 100 hands. The error is one standard error across round pairs. The approximate 95% intervals apply to the tested pressure field and use the 12 paired observations for each bot.

| Entrant | Tight gap ± SE | Pressure gap ± SE | Pressure hands | Pressure 95% interval |
| --- | ---: | ---: | ---: | ---: |
| londrwus | +8.1 ± 17.8 | +37.4 ± 10.7 | 24,000 | +13.8 to +61.0 |
| Gunslinger | +3.5 ± 17.2 | +31.7 ± 8.8 | 19,200 | +12.3 to +51.2 |
| ZealousEar | +8.2 ± 7.1 | +23.3 ± 5.2 | 19,200 | +11.9 to +34.6 |
| Advit Deep CFR | −27.8 ± 22.4 | +9.1 ± 7.6 | 24,000 | −7.6 to +25.7 |
| Floorfix | −34.1 ± 9.4 | — | — | — |
| Freelo | −34.4 ± 16.2 | — | — | — |

The tight results leave the relative strength of the three additions uncertain in that lineup. Use both fields when testing a strategy change. Advit’s shipped Deep CFR model loaded its released weights, but the screen did not establish an advantage. It is a different strategy from the Bayesian Exploiter already in rotation. Floorfix and Freelo did not qualify for the pressure confirmation. [Deep CFR source](https://github.com/advitrocks9/fullhouse-bot/tree/e504793d480b1b975f25258d25939b45c6dbd5a4) · [Floorfix source](https://github.com/txnujk09/fullhouse-poker-bot/tree/4fe154318949aa60430682416f148733c6f0d564) · [Freelo source](https://github.com/Owen621/fullhouse-poker-bot/tree/199e1312138ffb957704f533481d8eedc254d533)

```powershell
py -3.12 -I -m pip install -r requirements-sparring.txt
py -3.12 compare_opponents.py bot.py packaging/gunslinger_finalist.py --field pressure --hands 800 --pairs 12 --seed 268153
py -3.12 bench.py bot.py --field finalists --seats 6 --rounds 1 --timeout 25
```

The field remains eight entries short of 30. The Fullhouse winner’s public repository links to a write-up. The NoRegrets repository offers the required blueprints by request. The Goku and MAC entries lacked an identified redistribution license. Their policies are outside the tracked rotation. [CallMeMaybe](https://github.com/emileand/CallMeMaybe) · [NoRegrets](https://github.com/conorarmstrong/noregrets) · [Goku](https://github.com/clarkechong/fullhouse-2026-goku) · [MAC](https://github.com/hanifnoerr/MAC-pokerbot-sawit-bot)

## Implications of the overnight research push

The overnight report identifies expensive late-street calls with second pair and board-paired two pair. Its 95 v6 calls against all-ins lost 4,713 BB at the decision in the report’s sample. Shown hands come from a selected set of bets, and turn draws can gain enough equity to justify a call. In v6, removing `call == stacks[seat]` from the low-margin branch still leaves the existing margin when every opponent is all-in, because `not active` is still true. Test pricing on terminal river calls with weak made hands first, using profitable top-pair and genuine two-pair calls as controls. The six-seat finalists and the large-bet pressure lineup give separate tests for the hypothesis. [Overnight report](OVERNIGHT_LEAK_REVIEW.md)

The newer strategy handoff prioritizes the river call model and three-bet defense. Its open-source comparison cites an older result for Lucas on a soft field. The seat-swapped matches above establish an advantage for three published contestants in the pressure field. They also give an additional field for testing how much a call policy depends on who is betting. [Strategy handoff](STRATEGY_DISCUSSION_CONTEXT.md)

### Fresh local call audit

The river-sizing candidate (`82764107a90a…`) played 32,000 full-dealer hands across the six internal fields. It uses v6’s call policy. This audit takes heads-up calls that end betting, cost at least 40% of the remaining stack and meet the overnight weak-hand threshold (`tier < 0.75` and `tier != 0.59`). The difference from folding is the payout less the call amount. The turn column averages the remaining runouts with the dealt cards fixed. Both columns describe calls the current policy actually made.

| Lineup | Turn calls | Turn BB vs folding, runout adjusted | River calls | River BB vs folding |
| --- | ---: | ---: | ---: | ---: |
| Finalists | 2 | −97.2 | 0 | — |
| Exploiters | 1 | −1.1 | 22 | −30.2 |
| Adaptive | 1 | −20.4 | 25 | +542.6 |
| Mixed | 3 | −13.5 | 14 | +511.9 |
| Pressure | 4 | −265.0 | 12 | +324.1 |
| Tight | 1 | +55.1 | 6 | +181.9 |

In the first two finalist rounds, QQ on A–9–J–6 and TT on K–2–K–8 called turn shoves of 57.2 BB and 56.9 BB. The calls needed roughly 28% pot share and had 2.8% and 5.6% respectively against the revealed holdings after averaging the legal rivers. A profitable control from the first round is JJ calling on 7–8–2–2–2, where the opponent showed AK. These examples help check the exact states a candidate changes. The profitable river calls in four fields make a field-wide threshold risky. A candidate needs a bettor-strength estimate, a split-aware pot share target and separate checks against value-heavy and bluff-heavy profiles.
