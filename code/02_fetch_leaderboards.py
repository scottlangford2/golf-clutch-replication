"""Fetch leaderboard JSON for each event in events.csv. Cached locally."""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LB_DIR = RAW / "leaderboards"
LB_DIR.mkdir(parents=True, exist_ok=True)

LB_URL = "https://site.web.api.espn.com/apis/site/v2/sports/golf/leaderboard?league=pga&event={ev}"


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "research/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main() -> None:
    events = pd.read_csv(RAW / "events.csv", dtype={"event_id": str})
    n, ok, skip, fail = 0, 0, 0, 0
    for eid in events["event_id"]:
        n += 1
        out = LB_DIR / f"{eid}.json"
        if out.exists() and out.stat().st_size > 200:
            skip += 1
            continue
        try:
            data = fetch(LB_URL.format(ev=eid))
            out.write_text(json.dumps(data))
            ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  fail {eid}: {exc}")
            fail += 1
        if n % 25 == 0:
            print(f"  progress {n}/{len(events)}: ok={ok} skip={skip} fail={fail}")
        time.sleep(0.25)
    print(f"done: ok={ok} skip={skip} fail={fail}")


if __name__ == "__main__":
    main()
