# Ladder-format training

Use the official Imperial engine for final comparisons. `bench.py` seats our Python bot in a separate runner with a 10 ms decision timeout and 10 s round bank by default. The sparring opponents use their own subprocesses, with up to 2 s per decision by default and no round bank. Both sides play the same seven- or eight-seat no-limit game at 10/20 with 2,000 chips reset every hand. The local runner checks timing and protocol behavior. Imperial’s hosted sandbox remains the reference for production isolation.

## Published Fullhouse finalist

Lucas Hsu reports placing fifth in the Fullhouse international championship. Download his public, MIT-licensed entry at the pinned revision below. It runs as an opponent through a state adapter and stays outside the submission. The adapter supplies the same game state to the entrant’s strategy, including seven- and eight-seat positions. This test uses Imperial’s rules and may differ from the entrant’s original Fullhouse environment. [Finalist source and write-up](https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo/tree/8b98ee3efce3b224177609352258dc86db901cce)

```powershell
New-Item -ItemType Directory -Force training-data | Out-Null
curl.exe -fL https://raw.githubusercontent.com/lucashsu007-create/fullhouse-hackathon-write-up-repo/8b98ee3efce3b224177609352258dc86db901cce/hero_bots/bot_v16_squeeze_C_metacap/bot.py -o training-data/lucas_bot.py
Get-FileHash training-data/lucas_bot.py -Algorithm SHA256
```

Expected SHA-256 `ffa1ac5083482a96b240ce2a3dcff8f329333184f9006231d0c42bbbc877810a`.

```powershell
py -3.12 bench.py bot.py --seats 8 --opponent field/fullhouse_lucas.py --rounds 8 --jobs 1 --record training-data/ladder-eight
py -3.12 analyze_training.py training-data/ladder-eight/candidate
```

Use `--seats 7` for the other ladder size. Repeat `--opponent` to control the field, with any empty seats filled by the bundled opponents. Use `--vs path/to/baseline.py` to compare both versions on the same seats and deal seeds. Review the biggest losses alongside their action lines and check timeouts, errors, bank fallbacks and normalized actions before comparing scores. A small sample is useful for finding hands to inspect. Confirm strategy changes with fresh seeds and additional lineups.

## Hosted platforms

AI Poker Arena offers 7/8-seat built-in opponents. Start new one-hand practice matches to enforce per-hand stack resets. Keep our bot process across the batch to retain its learning and share its round bank. A hosted opponent begins each match fresh, so evaluate opponent adaptation in the local 1,000-hand runner. [AI Poker Arena protocol](https://aipokerstar.com/api/docs)

Open Poker’s public and private competitions are six-max. Its public tables carry stacks across hands. Use it as a separate six-seat benchmark if that format is wanted. [Open Poker game rules](https://docs.openpoker.ai/platform/game-rules/) · [Private competitions](https://docs.openpoker.ai/compete/private-competitions/)

Generated replays and downloaded sparring code live under ignored `training-data/`. Local dealer replays expose dealt cards for offline analysis. Keep those files out of any live agent’s input.
