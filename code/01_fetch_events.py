"""Fetch PGA Tour event IDs from ESPN scoreboard, one row per tournament.

Output: data/raw/events.csv with columns event_id, name, short_name, start_date, season.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard?dates={a}-{b}"

SEASONS = list(range(2018, 2026))  # 2018 through 2025


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "research/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main() -> None:
    rows: list[dict] = []
    for season in SEASONS:
        # Pull in two halves to stay under any pagination cap
        for start, end in [(f"{season}0101", f"{season}0630"),
                           (f"{season}0701", f"{season}1231")]:
            url = SCOREBOARD.format(a=start, b=end)
            try:
                data = fetch(url)
            except Exception as exc:  # noqa: BLE001
                print(f"  fail {season} {start}-{end}: {exc}")
                continue
            evs = data.get("events", []) or []
            for ev in evs:
                rows.append({
                    "event_id": ev.get("id"),
                    "name": ev.get("name"),
                    "short_name": ev.get("shortName"),
                    "start_date": ev.get("date"),
                    "season": season,
                })
            print(f"  {season} {start[:6]}-{end[:6]}: {len(evs)} events")
            time.sleep(0.3)

    df = pd.DataFrame(rows)
    df = df[df["event_id"].notna()].copy()
    df["event_id"] = df["event_id"].astype(str).str.replace(r"\.0$", "", regex=True)
    df = df.drop_duplicates("event_id")
    out = RAW / "events.csv"
    df.to_csv(out, index=False)
    print(f"saved {len(df)} events -> {out}")


if __name__ == "__main__":
    main()
