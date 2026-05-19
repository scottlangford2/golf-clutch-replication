# golf-clutch-replication

Replication package for the post **["Who's actually clutch on Sunday? Eight years of PGA Tour data."](https://scottlangford2.github.io/scott_langford/posts/2026/05/golf-clutch-pga-tour/)**

Every numerical claim in that post — the 23,727 player-tournament observations across 329 events, the +0.43 leader effect, the back-nine null, the majors-vs-non-majors split, the per-player clutch residuals — is produced by the six scripts in [`code/`](code/) operating on the data in [`data/`](data/).

## What's here

```
code/01_fetch_events.py        # Scrape ESPN scoreboard, list events 2018-2025
code/02_fetch_leaderboards.py  # Pull per-event leaderboard JSON for 399 events
code/03_build_panel.py         # Parse JSONs into player-tournament panel
code/04_analyze.py             # Main regression (Specs 1-4) + heterogeneity
code/05_robustness.py          # Famous-collapse sanity, majors split, money/wins
code/06_player_tight.py        # Player rankings on tight-contention subsample

data/raw/events.csv            # Event ID list (399 events)
data/raw/leaderboards/         # Cached ESPN leaderboard JSONs (399 files, ~93 MB)
data/processed/panel.parquet   # Built panel, 23,727 rows

figures/*.png                  # 4 figures embedded in the blog post
output/results.txt             # Full regression output (Specs 1-4)
output/robustness.txt          # Majors/non-majors split, money translation
output/player_tight.txt        # Tight-contention player rankings
output/player_choking*.csv     # Per-player residuals (full sample + tight)
```

## How to reproduce

```bash
git clone https://github.com/scottlangford2/golf-clutch-replication
cd golf-clutch-replication
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Either re-run from the cached raw data (fast, ~30s):
python3 code/03_build_panel.py
python3 code/04_analyze.py
python3 code/05_robustness.py
python3 code/06_player_tight.py

# Or re-scrape ESPN from scratch (slow, ~5 minutes):
python3 code/01_fetch_events.py
python3 code/02_fetch_leaderboards.py
# ...then the analysis scripts above.
```

Scripts are idempotent: 01 and 02 cache to disk and skip already-fetched events; later scripts rebuild their outputs each time.

## Replicating specific claims in the post

| Claim | Where to look |
|---|---|
| Naive Δ by position bin (Lead = +3.49, etc.) | `output/results.txt`, Spec 1 |
| Adjusted Δ after mean-reversion control (Lead = +0.43, p = 0.03) | `output/results.txt`, Spec 2 |
| Back-nine null (Lead = +0.12, n.s.) | `output/results.txt`, Spec 3 |
| Majors vs. non-majors split | `output/robustness.txt`, Section 2 |
| 2018-2021 vs. 2022-2025 split | `output/robustness.txt`, Section 2 |
| Famous-collapse table (Koepka 2023, Spieth 2018, etc.) | `output/robustness.txt`, Section 1 |
| 52% of events decided by ≤ 1 stroke | `output/robustness.txt`, Section 3 |
| Density 1.7 players/stroke, 0.4 ≈ 0.7 positions | `output/robustness.txt`, Section 3 |
| Tight-contention player rankings | `output/player_tight.txt` and `output/player_choking_tight.csv` |

## Data source

PGA Tour leaderboards are pulled from the public ESPN endpoint:

```
https://site.web.api.espn.com/apis/site/v2/sports/golf/leaderboard?league=pga&event={event_id}
```

This is the same JSON that backs the ESPN leaderboard pages. Each response includes per-competitor round-by-round scores with front-9 / back-9 splits. Stroke-play events with at least 40 four-round finishers are kept; team events, match play, and weather-shortened events are dropped.

## Requirements

Python 3.10+. See [`requirements.txt`](requirements.txt). Tested with pandas 2.2, statsmodels 0.14, linearmodels 7.0, matplotlib 3.x.

## License

MIT. See [`LICENSE`](LICENSE).

## Citation

If you use this data or code, please cite the blog post:

> Langford, Scott. 2026. "Who's actually clutch on Sunday? Eight years of PGA Tour data." *scottlangford2.github.io*, May 19. https://scottlangford2.github.io/scott_langford/posts/2026/05/golf-clutch-pga-tour/
