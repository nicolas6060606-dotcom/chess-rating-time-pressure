# Online Chess Ratings and Decision-Making

[Interactive study](https://nicolas6060606-dotcom.github.io/chess-rating-time-pressure/) · [Ratings notebook](analysis.ipynb) · [Time-pressure notebook](time_pressure.ipynb) · [Reproduction instructions](#reproduce-the-project)

How much should a player trust a large rating advantage? What changes when the clock runs down? These two studies use overlapping samples of rated Lichess games from January, May and September 2025.

| Unit | Finding | Interpretation |
|---|---|---|
| 1,810 games with a gap above 400 | Favorites won 1,554 games, drew 36 and lost 220 | An 85.86% win rate translates to 86.85% of available points. Classic Elo expected 95.71%. |
| 138,396 annotated half-moves | 15.23% of moves at 0–5 seconds lost at least 200 cp, compared with 12.13% at >15–30 seconds | The adjusted odds ratio was 1.44. Earlier play can influence both the clock and the difficulty of a position. |

## Study 1 · How Accurately Do Chess Ratings Predict Game Outcomes?

In **94,244** normally completed rated Lichess games, rating differences were informative, and the classic Elo formula assigned overly extreme scores to large favorites. Elo reduced mean squared score error by **2.64%** relative to a constant 0.5 forecast. The full multinomial model improved log loss slightly over a gap-only classifier on both September holdouts. This revised version retains the original primary analysis and adds a separately fitted sensitivity analysis.

### Research questions

1. Among normally completed rated games, how do outcome rates and Elo calibration change with the pregame rating gap?
2. In the same cohort, how do Elo performance and White's score premium vary by rating tier and speed?
3. Do added pregame features improve probability forecasts on later normally completed rated games? Does the improvement persist after adding eligible `Time forfeit` games?

Open the [executed notebook](analysis.ipynb) for the analysis and its saved outputs.

### Data and sampling

[Lichess's official archive](https://database.lichess.org/#standard_games) provides monthly `.pgn.zst` files via direct download or torrent under CC0. The official January, May and September 2025 exports contain about 100.4, 94.1 and 87.0 million rated standard games respectively. Their individual compressed files are roughly 28–33 GB. [Lichess's Hugging Face dataset](https://huggingface.co/datasets/Lichess/standard-chess-games) provides the same type of game archives as tabular Parquet, also under CC0-1.0. The public listing and actual Parquet schema, byte ranges and game records were verified. The analysis pins the [dataset revision](https://huggingface.co/datasets/Lichess/standard-chess-games/tree/de4e636eddf568a9394cc01fb0b9e1da04a6babf).

The script samples eight shards uniformly without replacement within each of January, May and September 2025, from 72, 67 and 62 available shards respectively. It divides each selected shard's full 1,000-row groups into six consecutive segments and selects one group at random per segment. The short trailing group is excluded from the sampling frame. All rows in each selected group enter the raw sample. Seed 49127 yields **144,000** rows from 24 shards, with 48,000 rows per selected month. Sampled games span **2025-01-02 to 2025-09-30 UTC on 29 observed dates**. Estimates describe the unweighted, equally sized monthly samples pooled together.

The downloader uses anonymous HTTP range requests for Parquet metadata and small spans of game headers. It transferred about **142 MB** of range payloads across the 24 selected shards. The shipped sample occupies about **1.6 MB**, and the notebook checks the ordered-content SHA-256 in the [source manifest](data/source_manifest.json). The manifest also records every selected group, source path, size, schema and shard row count. Player names and moves are omitted from the shipped sample. The public game URL can still identify the game and its participants.

| Raw field | Use |
|---|---|
| `WhiteElo`, `BlackElo` | Pregame Lichess Glicko-2 ratings in the game's speed pool |
| `Result` | White win `1-0`, draw `1/2-1/2`, or Black win `0-1` |
| `Event`, `TimeControl` | Event speed and scheduled clock, in initial seconds plus increment seconds |
| `UTCDate`, `UTCTime` | UTC game timestamp and chronological split |
| `Site` | Lichess game URL containing the unique game ID |
| `Termination`, `WhiteTitle`, `BlackTitle` | Ending and bot-account filters |
| `source_shard`, `source_row_group` | Added sampling provenance |

#### Cleaning

The [sequential audit](results/cleaning_audit.csv) records the first exclusion per row. ID, timestamp, rating and duplicate checks removed zero rows. The filters removed 202 invalid results, 2,435 games outside Bullet, Blitz and Rapid, 356 games with a `BOT` title, and 368 other terminations. The 400–4,000 inclusive rating range is a data validation rule. Ordinary games, Arena tournaments and Swiss tournaments are eligible when their speed matches the clock. The Lichess game export API confirmed rated standard status in spot checks of each Swiss speed found in the sample.

The main sample uses the **94,244** games tagged `Normal`, including 25,119 Bullet, 50,419 Blitz and 18,706 Rapid games. The sensitivity sample adds **46,395** eligible games tagged `Time forfeit` for **140,639** total. This label includes **953 draws** among the eligible games. Result scoring always uses the recorded game result. The added games account for **52.7%** of eligible Bullet games, **24.0%** of Blitz and **11.5%** of Rapid. The raw dump contains 47,671 `Time forfeit` games before the preceding filters. [Raw termination table](results/raw_termination_counts.csv) · [Primary composition](results/composition.csv) · [Eligible termination breakdown](results/time_forfeit_composition.csv)

For a source spot check, export game `BvWrbodv` with `Accept: application/json`. Its JSON reports rated standard Blitz, pregame ratings 659 for White and 863 for Black, a 180+5 clock, and Black as the winner (`0-1` in the snapshot). The Parquet row can be selected with `raw.loc[raw["Site"].str.endswith("/BvWrbodv")]`. [Game](https://lichess.org/BvWrbodv) · [Official export API](https://lichess.org/api#tag/Games/operation/gamePgn)

### Methods and results

#### Rating gaps and Elo calibration

The signed gap is White's rating minus Black's. The notebook uses 13 bins with finer cutoffs near zero and wider tails, reports the size of each bin, and plots each at its observed mean gap. The median absolute gap was 31 rating points.

| White rating minus Black rating | Games | White win | Draw | Black win |
|---|---:|---:|---:|---:|
| −401 or below | 845 | 14.67% | 1.78% | 83.55% |
| −75 through −26 | 16,086 | 46.10% | 4.51% | 49.39% |
| −25 through +25 | 41,634 | 49.90% | 4.32% | 45.78% |
| +26 through +75 | 16,282 | 54.53% | 4.64% | 40.82% |
| +401 or above | 965 | 87.88% | 2.18% | 9.95% |

Classic Elo gives White expected points as `1 / (1 + 10 ** (-gap / 400))`. Actual points are 1 for a win, 0.5 for a draw and 0 for a loss. Expected score corresponds to `P(win) + 0.5 × P(draw)`. Lichess computes its ratings with Glicko-2. The archive exposes ratings without the rating deviations and volatilities needed for a Glicko-2 reconstruction. [Lichess rating systems](https://lichess.org/page/rating-systems)

- **Single-game error.** Elo score RMSE was **0.4821** versus **0.4886** for a constant 0.5 prediction. Elo MAE was **0.4611**. The **2.64%** reduction in mean squared error has an approximate 95% shard-bootstrap interval of **2.42%–2.90%**.
- **Calibration.** White averaged **0.5241** points while Elo averaged **0.5008**. The weighted absolute difference between observed and expected bin means was **0.03055** points. For absolute gaps of 401 or more, the higher-rated player averaged **0.8685** points while Elo expected **0.9571** (1,810 games). The observed-minus-expected gap was **−0.0886**, with an approximate 95% interval of **−0.1042 to −0.0734**.
- **Sensitivity.** Including eligible time forfeits gave Elo RMSE **0.4851** versus constant-score RMSE **0.4907**. The MSE reduction was **2.24%**, and White's mean observed-minus-Elo score was **+0.0169**, compared with **+0.0233** in the primary analysis.

[All gap bins and intervals](results/gap_calibration.csv) · [Overall score metrics](results/score_overall.csv) · [Large-gap favorites](results/extreme_gap_favorites.csv)

![Outcome proportions by signed rating gap](figures/02_outcomes_by_gap.png)

![Observed score, Elo expected score and residuals](figures/03_elo_calibration.png)

#### Rating level, clock and color

The two-player mean rating defines three descriptive levels. Elo reduced MSE against a flat 0.5 by **1.94%**, **2.23%** and **3.61%** below 1400, from 1400 to under 1800, and from 1800 upward, respectively. The highest versus lowest difference was **1.67 percentage points** (approximate 95% interval **1.01 to 2.32 pp**). The respective reductions for Bullet, Blitz and Rapid were **2.10%**, **2.77%** and **3.01%**. Rapid's reduction exceeded Bullet's by **0.92 pp** (interval **0.25 to 1.57 pp**). The Rapid–Blitz interval included zero. Rating-gap distributions, draw frequencies and the mix of players vary by group and can contribute to these differences. Speeds use the [Lichess duration rule](https://lichess.org/faq#time-controls) and [speed thresholds](https://github.com/lichess-org/scalachess/blob/master/core/src/main/scala/Speed.scala).

In **41,634** normally completed near-equal games (absolute gap at most 25), White averaged **0.5206** points, or **2.06 extra points per 100 games** above the 0.50 benchmark (interval **1.59 to 2.52**). Black averaged **0.4794**. In the broader cohort, White averaged **0.5160** points in **62,250** near-equal games. At exactly equal ratings in the primary cohort, White averaged **0.5448** in 1,384 games (interval **0.5173 to 0.5708**). The near-equal data were insufficient to distinguish the tier premiums. The highest versus lowest interval spanned roughly **−1.04 to +0.95 points per 100 games**. The White score premium is observational. [Near-equal sensitivity table](results/near_equal_time_forfeit_sensitivity.csv)

[Rating tiers](results/score_by_rating_tier.csv) · [Time controls](results/score_by_speed.csv) · [Stratified differences](results/stratified_skill_differences.csv) · [White score by rating tier](results/white_advantage.csv)

#### Chronological prediction test

The focal player is the higher-rated player, with a game-ID hash assigning a side for equal ratings. Models use one row per game. The models add color, then average rating, speed, log estimated seconds and a gap-by-average-rating interaction to a rating-gap-only multinomial logistic regression. Preprocessing is fitted on training data. The cohorts use separate fits and the same chronological split and model settings. All predictors are available before play.

**Primary holdout | Normally completed rated games.** January and May training n = **62,952**. September test n = **31,292**.

| Method | Log loss | Multiclass Brier | Accuracy | Score RMSE | Score MAE |
|---|---:|---:|---:|---:|---:|
| Training outcome frequencies | 0.84164 | 0.53787 | 52.44% | 0.48630 | 0.47477 |
| Rating gap | 0.83224 | 0.52956 | 52.44% | 0.48201 | 0.46671 |
| Rating gap + color | 0.83071 | 0.52810 | 53.08% | 0.48126 | 0.46569 |
| Rating gap + color + rating + clock | **0.82887** | **0.52773** | **53.16%** | **0.48118** | 0.46560 |
| Classic Elo score | — | — | — | 0.48316 | **0.46299** |

**Sensitivity holdout | Eligible Normal and Time forfeit games.** January and May training n = **93,732**. September test n = **46,907**.

| Method | Log loss | Multiclass Brier | Accuracy | Score RMSE | Score MAE |
|---|---:|---:|---:|---:|---:|
| Training outcome frequencies | 0.82114 | 0.53049 | 52.87% | 0.48840 | 0.47867 |
| Rating gap | 0.81264 | 0.52289 | 52.87% | 0.48449 | 0.47118 |
| Rating gap + color | 0.81206 | 0.52230 | 53.31% | 0.48418 | 0.47067 |
| Rating gap + color + rating + clock | 0.81005 | 0.52202 | 53.23% | 0.48415 | 0.47062 |
| Classic Elo score | — | — | — | 0.48578 | 0.46684 |

Lower log loss measures better probabilities assigned to realized outcomes. Multiclass Brier averages the sum of three squared probability errors per game. Within the primary cohort, full minus gap-only log loss was **−0.00336** (approximate 95% interval **−0.00400 to −0.00274**). Within the broader cohort it was **−0.00259** (interval **−0.00310 to −0.00211**). Each paired interval uses **eight September test shards** and keeps the fitted models fixed. The direction persisted with a small improvement in both cohorts. Absolute scores reflect different outcome mixes. Converting classifier probabilities to expected points allows comparisons with Elo. The full model had slightly lower RMSE and higher MAE than Elo in both cohorts.

[Primary holdout results](results/holdout_models.csv) · [Primary paired intervals](results/holdout_paired_differences.csv) · [Broader holdout results](results/holdout_models_with_time_forfeit.csv) · [Broader paired intervals](results/holdout_paired_with_time_forfeit.csv)

#### Additional figures

- [Rating and rating-gap distributions](figures/01_rating_distributions.png)
- [Elo score skill by average rating](figures/04_skill_by_rating.png)
- [Elo score skill by time control](figures/05_skill_by_speed.png)
- [White's score premium in close games](figures/06_white_advantage.png)

### Limitations

- This is a clustered, equally sized monthly sample of three months and three Lichess speed pools. Matchmaking concentrates rating gaps near zero. The results apply to the sampled population and can differ in other months, longer formats, different rating pools or over-the-board chess.
- `Termination` is recorded after the game. Primary holdout scores characterize normally completed rated games, and the broader sensitivity estimates include eligible `Time forfeit` games. Both cohorts retain the other eligibility filters.
- Approximate 95% intervals use 2,000 whole-shard bootstrap draws within month. Same-day conditions and repeated players can be shared across shards. The bands and bars in figures 02 and 03 are pointwise. The exploratory subgroup intervals are unadjusted for multiple comparisons. An interval spanning zero indicates limited evidence to distinguish the groups in this sample.
- White's score premium and the subgroup differences may reflect player choice, pairings, event mix and rating behavior. The scheduled clock also misses individual clock changes in formats such as Arena. Rating deviation, volatility and individual player effects are outside the available feature set.

## Study 2 · Decision-Making Under Time Pressure in Online Chess

### Sample and feasibility

The extension reads original Stockfish `%eval` and clock `%clk` comments from the same pinned Lichess Parquet revision. No local engine runs are required. A **disjoint 3,000-game pilot** found **282** games containing both tags. Of those, **250** passed the game-level filters and **246** yielded at least one primary move. The spot check in game `yO9qrwFP` matched the archived clocks to the official PGN. White's third turn starts from White's 301-second post-move clock at ply 3, and ends at 304 seconds after ply 5 with a 3-second increment. Black's next move changes the White-oriented evaluation from +0.08 to +0.21 pawns, a 13 cp loss from Black's perspective. [Pilot row-group manifest](data/time_pressure_pilot_manifest.json) · [Example game](https://lichess.org/yO9qrwFP) · [Lichess annotation documentation](https://database.lichess.org/#standard_games)

The formal frame uses the third and fifth sampled row groups within each of the 24 ratings-study shards. It contains **48,000 candidate games** from 26 observed UTC dates between January 2 and September 30, 2025. The downloader checks the ID and row order against the core snapshot. It transferred roughly **167 MB** of Parquet range payloads. The extension's two supplied Parquet snapshots take about **3.35 MB**. Candidate games may also occur in Study 1 because this frame is a subset of the original 144,000.

Of **42,707 eligible** ordinary rated Bullet, Blitz or Rapid games, **3,813 (8.93%)** had both annotation tags. Rates differed across speeds, from **5.06%** in Bullet to **9.24%** in Blitz and **17.98%** in Rapid. Ordinary games are used to avoid tournament clock adjustments such as Arena Berserk. Eligible game endings include `Normal` and `Time forfeit`. The primary analysis includes **138,396 half-moves from 3,809 games** and counts **9,618** major evaluation losses. [Formal source manifest](data/time_pressure_manifest.json) · [Game filters](results/time_pressure/game_eligibility.csv) · [Annotation coverage](results/time_pressure/annotation_availability.csv) · [Move audit](results/time_pressure/move_eligibility.csv)

### Method

- The exposure is the mover's **start-of-turn** clock, estimated with the same mover's clock tag two plies earlier. That snapshot already contains any increment awarded on the previous move. The current move's post-move clock is used for consistency checks. The first four plies, missing adjacent annotations and inconsistent clocks are excluded. The permitted one-second tolerance reflects archive rounding. [PGN clock semantics](https://python-chess.readthedocs.io/en/latest/pgn.html#chess.pgn.GameNode.clock) · [Lichess clock implementation](https://github.com/lichess-org/scalachess/blob/master/core/src/main/scala/Clock.scala)
- Both engine evaluations are converted from White's perspective to the mover's perspective. The pre-move eval is the previous ply's eval. The primary outcome is a **loss of at least 200 centipawns**, conditional on a competitive pre-move evaluation between **−300 and +300 cp** and finite evals at both ends. Mate-score transitions, thresholds of 150 and 300 cp, and games without clock increment are checked separately. The threshold is a study definition. [Lichess discussion of centipawn losses](https://lichess.org/page/accuracy)
- Descriptive rates are move-weighted and use 2,000 month-stratified source-shard bootstrap draws. The adjusted logistic regression includes mover rating, move-number phase, speed, initial time, increment, signed and absolute pre-move evaluation, legal-move count, color and month. Standard errors are clustered by game, with a second interval clustered by source shard. A separate model adds a rating interaction for clock times of 15 seconds or less.

### Results

| Start-of-turn clock | Moves | Distinct games | Major-loss rate | Pointwise approx. 95% interval |
|---|---:|---:|---:|---:|
| 0–5 seconds | 906 | 267 | 15.23% | 12.04%–18.85% |
| >5–15 seconds | 3,255 | 556 | 12.32% | 10.87%–13.77% |
| >15–30 seconds | 4,915 | 792 | 12.13% | 11.13%–13.16% |
| >30–60 seconds | 20,112 | 1,366 | 7.85% | 7.39%–8.34% |
| >60 seconds | 109,208 | 3,182 | 6.32% | 6.13%–6.51% |

With controls, the odds ratio for **0–5 versus >15–30 seconds** was **1.44** (95% game-clustered interval **1.13–1.82**, shard-clustered check **1.09–1.88**). The >5–15 second contrast was **1.07** (0.91–1.25), so the sample was insufficient to distinguish it from the reference. For the 0–5 second contrast, odds ratios remained above 1 across the alternate thresholds, post-move mate definition and no-increment subset.

At 0–5 seconds, observed rates were **17.48%, 17.04% and 13.59%** in the low, middle and high mover-rating bands, with wide intervals. In the interaction model, each of the two shorter bands (0–5 and >5–15 seconds) has a separate odds ratio relative to >15–30 seconds. The model assumes both ratios are **multiplied by 1.23 per +400 rating points** (95% interval **1.10–1.37**), conditional on the controls. This is effect modification on the relative odds scale. The highest tier had the lowest observed rate in the shortest band.

![Observed major evaluation loss rates by start-of-turn time](figures/time_pressure/01_major_loss_by_time.png)

[Rating-stratified figure](figures/time_pressure/02_major_loss_by_time_and_rating.png) · [Adjusted odds-ratio figure](figures/time_pressure/03_adjusted_clock_odds.png) · [Speed-by-time support](results/time_pressure/rates_by_time_and_speed.csv) · [Model results](results/time_pressure/logistic_clock_odds.csv) · [Rating interaction](results/time_pressure/logistic_rating_interaction.csv) · [Sensitivity results](results/time_pressure/logistic_sensitivity.csv)

### Scope and limitations

The archived engine-analyzed games are selected, as the differences in tag availability illustrate. Only played and annotated moves enter the rates. Game progression and earlier decisions influence the clock and whether the game reaches a later turn. Clock gifts and lag compensation can affect the start-of-turn reconstruction. Move number and legal-move count are partial proxies for phase and complexity. Clock bands have uneven support across speeds. For example, the 0–5-second Rapid group contains 29 moves in 13 games. The engine depth and version may vary, and the model cannot absorb repeated players across games. The results describe an observational association within the stated sample.

## Reproduce the project

Extract the project and open a terminal in its root. The reference run used **Windows with Python 3.12**. The included Parquet and manifest allow local notebook execution after installing Python dependencies. Run the following with Python 3.12 on PATH, or use `py -3.12` in place of `python` if you use the Windows launcher.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_notebook.py analysis.ipynb
.\.venv\Scripts\python.exe run_notebook.py time_pressure.ipynb
```

On macOS or Linux with Python 3.12, the corresponding commands are:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_notebook.py analysis.ipynb
.venv/bin/python run_notebook.py time_pressure.ipynb
```

The runner reads and writes notebooks in explicit UTF-8 and was verified on Windows with locale encoding `cp936` and Python UTF-8 mode disabled. When using the pinned `jupyter-execute.exe` directly, set `$env:PYTHONUTF8 = '1'` in PowerShell first. In a notebook editor, select the new environment's Python kernel and run all cells from the project root. The two notebooks regenerate their own CSV tables and PNGs.

To rebuild from upstream, use that same environment's Python to run `fetch_data.py --refresh` and then `fetch_time_pressure.py --refresh`. Both verify content hashes against their local source manifests. To recreate the separate pilot, run `fetch_time_pressure.py --pilot-dir data/pilot` and compare its manifest hashes to the supplied pilot manifest. Rebuilding uses public HTTP byte ranges. The included snapshots support local execution after dependency installation.

### Project files

| Entry point | Outputs |
|---|---|
| `analysis.ipynb` and `fetch_data.py` | Ratings results in `results/`, six figures in `figures/` |
| `time_pressure.ipynb`, `fetch_time_pressure.py` and `time_pressure_moves.py` | Move-level study outputs in `results/time_pressure/` and `figures/time_pressure/` |
| `run_notebook.py` | Explicit UTF-8 notebook execution with saved outputs |


### Checks and provenance

Run `python verify.py` in the activated environment to reconstruct the main count from clock values and header filters, check favorite scores, and refit the clock contrast with a discrete logit in raw units. This check shares the PGN parser with the notebook. Run `python build_site.py` after the notebooks to refresh the charts and board data in `study.js`. Serve the root with `python -m http.server 8000` to preview the static page locally. Narrative text is editorial and must be reviewed if inputs change.

The public release retains the original Normal sample, the later analysis including clock endings and the disjoint pilot manifest. A fresh Windows Python 3.12 run reproduced all 30 CSV files and nine figures byte for byte. The public revision clarifies the shared interaction slope without changing observations or fitted models. Data snapshots follow the upstream [CC0 dedication](https://creativecommons.org/publicdomain/zero/1.0/). Public game links allow participants to be identified.

**Research process.** The project owner chose the questions and study priorities based on experience playing chess. OpenAI Codex assisted with data acquisition, programming, statistical analysis, review, writing and site development. A separate Codex session reviewed the earlier analysis. This was a computational check, not external peer review.
