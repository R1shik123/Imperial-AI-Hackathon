# Replay collection and analysis

Use internal matches to compare strategies under matched conditions. Use official Imperial rounds to measure performance on the ladder and identify decisions worth testing. The examples use PowerShell from the repository root. On Linux or macOS, run the Python commands with `python3.12`.

## Internal matches

This PowerShell example records a paired run at both table sizes. It uses the starter-kit tight-aggressive bot as the initial reference. Once the new agent has a benchmarked reference, point `--vs` at a frozen copy of that file. Use a new recording directory when repeating a seed.

```powershell
$lineup = @('--opponent', 'field/joca.py', '--opponent', 'field/shover.py',
            '--opponent', 'field/lag.py', '--opponent', 'field/nit.py',
            '--opponent', 'field/station.py', '--opponent', 'examples/tight_aggressive.py')
foreach ($seats in @(7, 8)) {
    $opponents = $lineup
    if ($seats -eq 8) { $opponents += @("--opponent", "examples/calling_station.py") }
    $replays = "training-data/replay-$seats-s721"
    py -3.12 bench.py bot.py --vs examples/tight_aggressive.py --seats $seats --rounds 8 --seed 721 --jobs 1 --record $replays @opponents
    if ($LASTEXITCODE -ne 0) { break }
    py -3.12 analyze_training.py "$replays/candidate" --river-responses
    py -3.12 analyze_training.py "$replays/baseline" --river-responses
    py -3.12 runout_adjustment.py $replays
}
```

Archive both arms and their manifests. Verify that each pair has the same deal, seat assignments, starting stacks and shared board prefix. A hand can end before the full board is dealt. Keep each opponent policy fixed and reset its memory at the start of a round. Keep random seeds reproducible when the policy permits. Use fresh seeds and a lineup excluded from tuning for confirmation. Estimate uncertainty across independent paired rounds, since a player can adapt across the hands within a round. Report seven- and eight-seat results and timing failures separately. [ACPC duplicate-deal method](https://onlinelibrary.wiley.com/doi/abs/10.1609/aimag.v34i2.2474)

## Official Imperial rounds

Copy the team data token from **Your table’s data** and enter it at the downloader’s private prompt. The downloader saves new hands and adds the results metadata to existing browser downloads with the same round reference. Raw histories and credentials stay local. [Imperial Poker Bots](https://imperialaihack.com/pokerbots#team)

```powershell
py -3.12 fetch_hands.py
py -3.12 analyze_training.py hands --river-responses --largest-losses 10
```

Pass specific JSON files or directories of selected rounds to compare a single bot version, stage, or seat count. The report checks recorded chip movements and visible card uniqueness. It shows chip results, action frequencies and losses with hand identifiers. The river-response report scores pooled, seat and bet-size forecasts on non-all-in heads-up opening bets using earlier hands in each round. Compare Brier score and log loss on later rounds with the model fixed. A forecast improvement needs its own chip-profit test.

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
