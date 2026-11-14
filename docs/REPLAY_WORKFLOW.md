# Replay collection and analysis

Use internal matches to compare strategies under matched conditions. Use official Imperial rounds to measure performance on the ladder and identify decisions worth testing. The examples use PowerShell from the repository root. On Linux or macOS, run the Python commands with `python3.12`.

## Internal matches

This PowerShell example records a paired run at each table size. It uses the starter-kit tight-aggressive bot as the initial reference. To compare revisions, point `--vs` at a frozen copy of the reference file. Use a new recording directory when repeating a seed.

```powershell
foreach ($seats in @(6, 7, 8)) {
    $replays = "training-data/replay-$seats-s721"
    py -3.12 bench.py bot.py --vs examples/tight_aggressive.py --field tight --seats $seats --rounds 8 --seed 721 --jobs 1 --record $replays
    if ($LASTEXITCODE -ne 0) { break }
    py -3.12 analyze_training.py "$replays/candidate" --river-responses
    py -3.12 analyze_training.py "$replays/baseline" --river-responses
    py -3.12 runout_adjustment.py $replays
}
```

Archive both arms and their manifests. Verify that each pair has the same deal, seat assignments, starting stacks and shared board prefix. A hand can end before the full board is dealt. Keep each opponent policy fixed and reset its memory at the start of a round. Use fresh seeds and a lineup excluded from tuning for confirmation. Estimate uncertainty across independent paired rounds, since a player can adapt across the hands within a round. Report results and timing failures by table size. The mixed, tight, pressure and adaptive fields include the packaged Fullhouse finalist. The adaptive field seats both published entrants. [Training setup](../TRAINING.md) · [ACPC duplicate-deal method](https://onlinelibrary.wiley.com/doi/abs/10.1609/aimag.v34i2.2474)

For ongoing review, run the following commands in separate terminals. On Windows, run `py -3.12 replay_queue.py --save-token` once to store the read-only team token encrypted to the current Windows user. Other systems read `IMPERIAL_POKER_DATA_TOKEN` from the environment. The normal downloader uses the same credential.

```powershell
py -3.12 sparring.py --timeout 25 --inbox training-data/review/inbox --candidate-file training-data/review/candidate-path.txt
py -3.12 replay_queue.py --watch --limit 5
```

The worker checks for completed rounds every five minutes. Round IDs and review progress persist in `training-data/review/queue.sqlite3`. It starts with our v4 architecture and orders each queue by bb/100 from lowest to highest. When both have work, every five review slots include three ladder and two internal games. During active ladder play, excess internal games wait for their share of review slots. After 15 minutes without a new ladder round, spare slots can clear internal games. Errors retry on a later poll. Read `training-data/review/LATEST.md` for the queue status and links to hand-level reviews. Write aggregate findings and paired test results to the tracked ladder report when they warrant a code or strategy change.

For a scheduled ladder break, add `--ladder-resume-at` with a timestamp that includes its offset, for example `--ladder-resume-at 2026-11-15T09:00:00Z`. The worker keeps reviewing internal matches throughout the break and resumes the normal queue when the timestamp arrives. The status file shows the hold while it is active.

Sparring reads `candidate-path.txt` at the start of each game and plays the bot named there. Use a repository-relative or absolute path. An empty or missing file uses `bot.py`. The replay records the exact source hash. The inbox gets a selected 1,000-hand game at most once every five minutes, rotating table size and lineup. It keeps up to 12 pending internal games and logs when the cap is reached. The worker preserves reviewed games independently of the sparring session’s 32-replay rolling window. Local reports, raw replays and authenticated results stay in ignored directories. To stop the queue after a poll, create `training-data/review/stop`. Each sparring session prints its own stop-file location.

The five-minute Codex routine reads new reports and keeps its work in `training-data/review/master-notes.md`. It can build a candidate and update `candidate-path.txt` for ongoing sparring. Controlled paired runs still freeze both files for the whole comparison. Record the hash, seeds, lineups and result before promoting a revision.

The separate 30-minute correctness audit checks game rules, timing, replay reconciliation, queue recovery and source hashes. It records the outcome in `training-data/review/bug-audit.md`. A clean audit ends after verification. A confirmed defect gets a focused regression before changes go to the live file.

## Official Imperial rounds

Copy the team data token from **Your table’s data** and enter it at the downloader’s private prompt. The downloader saves new hands and adds the results metadata to existing browser downloads with the same round reference. Raw histories and credentials stay local. [Imperial Poker Bots](https://imperialaihack.com/pokerbots#team)

```powershell
py -3.12 fetch_hands.py
py -3.12 analyze_training.py hands --river-responses --river-calls --largest-losses 10 --largest-wins 10
```

Pass specific JSON files or directories of selected rounds to compare a single bot version, stage, or seat count. The report checks recorded chip movements and visible card uniqueness. It shows chip results, action frequencies and hand identifiers. The river-response report scores pooled, seat-specific, discrete and interpolated bet-size forecasts on non-all-in heads-up opening bets using earlier hands in each round. The river-call report shows actual payouts less the cost of calling when the hero faced a first river wager and had no later decision. The samples are selected by the bot’s policy. Use paired play to measure the effect of a strategy change.

## Data to preserve

| Data | Why it matters |
| --- | --- |
| Official replay and results row joined by `ref` | Keep phase, table, ordered players, hero seat, hand count, bot version and a verified upload SHA when available. Record timeouts, errors and bank exhaustion separately. The portal displays their sum as missed decisions. Round totals cannot identify the individual fallback actions. |
| Ordered action and payout events | Rebuild the board prefix, position, active seats, street bets, hand contributions, pot, call price, effective stack and legal options. Calls add chips and raises specify the new street total. Reconcile refunds, ties and odd chips with the recorded award. |
| Opportunities and revealed cards | For each rate keep its actual denominator, including fold/call/raise responses and checks to the in-position player. Use prior hands for predictions and label how many eligible holdings were revealed. Review cold starts and later-round adaptation separately. |
| Local benchmark manifest | Save the rules, time limits, deck and policy seeds, seat order, opponent files and hashes, candidate and reference hashes, and Python and host details. |
| Optional local decision trace | Record requested and executed actions, dealer fallback reason, elapsed time and bank where available. Record rollout counts and independent random streams when debugging equity. Keep tracing outside the timed decision path where possible. |

## Luck adjustment and counterfactuals

`runout_adjustment.py` averages all legal boards for locked flop and turn showdowns after matching bets and refunds. It uses the recorded pot eligibility and split rules and reports the raw and adjusted paired results with their coverage. The full local deal gives exact card removal. Official logs show our hand and revealed opponents, so runout estimates there depend on assumptions about folded cards. The adjustment applies only to the analysis score. [Libratus supplement, competition setup](https://www.aeaweb.org/conference/2018/preliminary/paper/h9Bs5dth)

For changed decisions, use fresh paired play. Full AIVAT needs the chance distribution and a policy we can evaluate under other compatible private holdings. Test it in a controlled simulator with a value function fitted on separate data. A single logged probability for the action taken cannot reproduce those alternatives. DIVAT’s original results used heads-up limit and full hole-card observations. For official histories, public response forecasts and clearly stated showdown diagnostics still work with cards missing. [Claude’s analysis review](ANALYSIS_RESEARCH.md) · [AIVAT](https://arxiv.org/pdf/1612.06915) · [DIVAT](https://poker.cs.ualberta.ca/publications/divat-icgaj.pdf) · [Ponsen et al.](https://cdn.aaai.org/AAAI/2008/AAAI08-244.pdf)
