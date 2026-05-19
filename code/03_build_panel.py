"""Build player-tournament panel from raw leaderboard JSONs.

For each (player, event):
  - season, event_id, event_name, start_date
  - r1..r4 score (strokes), r1..r4 to-par, r1..r4 front9 / back9
  - through_r3_to_par, r4_to_par, r4_back9_to_par
  - position_after_r3 (rank 1 = lead)
  - sb_after_r3 (strokes behind leader after R3, 0 = leader)
  - own_r123_avg_to_par, delta_r4 = r4_to_par - own_r123_avg

Filters: only competitors with exactly 4 finished rounds and status indicating they completed
the event (no WD/DQ mid-tournament). Only events with >=40 such finishers (filters out match
play, team events, weather-shortened events).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
PROC.mkdir(parents=True, exist_ok=True)
LB_DIR = RAW / "leaderboards"


def derive_par(linescores: list[dict]) -> int | None:
    """Course par per round, from value - to-par via leader's first round."""
    for ls in linescores:
        v = ls.get("value")
        dv = ls.get("displayValue", "")
        if v is None or not dv:
            continue
        try:
            if dv in ("E", "0"):
                topar = 0
            else:
                topar = int(dv.replace("+", ""))
            return int(round(v - topar))
        except ValueError:
            continue
    return None


def parse_event(path: Path) -> tuple[list[dict], str]:
    data = json.loads(path.read_text())
    evs = data.get("events") or []
    if not evs:
        return [], "no_event"
    ev = evs[0]
    comps = ev.get("competitions") or []
    if not comps or not isinstance(comps[0], dict):
        return [], "team_or_match"
    comp = comps[0]
    competitors = comp.get("competitors") or []
    if not competitors:
        return [], "no_competitors"

    event_id = ev.get("id")
    event_name = ev.get("name")
    start_date = ev.get("date")
    status = (ev.get("status") or {}).get("type", {}).get("description", "")
    if status != "Final":
        return [], "not_final"

    # Estimate par per round using the modal value across many competitors' rounds
    pars: list[int] = []
    for c in competitors:
        ls = c.get("linescores") or []
        for one in ls:
            p = derive_par([one])
            if p and 60 <= p <= 75:
                pars.append(p)
    if not pars:
        return [], "no_par"
    par = max(set(pars), key=pars.count)  # mode
    if not (68 <= par <= 73):
        return [], "weird_par"

    rows: list[dict] = []
    for c in competitors:
        ath = c.get("athlete") or {}
        ls = c.get("linescores") or []
        # Index by period
        by_p = {int(x.get("period", 0)): x for x in ls if x.get("period")}
        # Require completed R1-R4
        if not all(p in by_p for p in (1, 2, 3, 4)):
            continue
        # Each round must have a numeric value
        try:
            r = {p: float(by_p[p]["value"]) for p in (1, 2, 3, 4)}
            inn = {p: by_p[p].get("inScore") for p in (1, 2, 3, 4)}
            out = {p: by_p[p].get("outScore") for p in (1, 2, 3, 4)}
            tees = {p: by_p[p].get("teeTime") for p in (1, 2, 3, 4)}
        except (KeyError, TypeError, ValueError):
            continue
        # Skip rows missing in/out (some older events)
        if any(v is None for v in list(inn.values()) + list(out.values())):
            continue

        rows.append({
            "event_id": str(event_id),
            "event_name": event_name,
            "start_date": start_date,
            "par": par,
            "player_id": str(ath.get("id") or ""),
            "player": ath.get("displayName"),
            "r1": r[1], "r2": r[2], "r3": r[3], "r4": r[4],
            "r1_front": float(out[1]), "r1_back": float(inn[1]),
            "r2_front": float(out[2]), "r2_back": float(inn[2]),
            "r3_front": float(out[3]), "r3_back": float(inn[3]),
            "r4_front": float(out[4]), "r4_back": float(inn[4]),
            "r1_tee": tees[1], "r2_tee": tees[2], "r3_tee": tees[3], "r4_tee": tees[4],
        })
    return rows, "ok"


def main() -> None:
    events = pd.read_csv(RAW / "events.csv", dtype={"event_id": str})
    eid_to_season = dict(zip(events["event_id"], events["season"]))

    all_rows: list[dict] = []
    reasons: dict[str, int] = {}
    for p in sorted(LB_DIR.glob("*.json")):
        rows, reason = parse_event(p)
        reasons[reason] = reasons.get(reason, 0) + 1
        if rows:
            all_rows.extend(rows)
    print("parse outcomes:", reasons)

    if not all_rows:
        raise SystemExit("no rows parsed")

    df = pd.DataFrame(all_rows)
    df["season"] = df["event_id"].map(eid_to_season)
    # Half-par per 9 holes (typical: par 36/36 = 72; allow par 70/71 etc., split evenly)
    df["half_par"] = df["par"] / 2.0
    for p in (1, 2, 3, 4):
        df[f"r{p}_to_par"] = df[f"r{p}"] - df["par"]
        df[f"r{p}_front_to_par"] = df[f"r{p}_front"] - df["half_par"]
        df[f"r{p}_back_to_par"] = df[f"r{p}_back"] - df["half_par"]

    df["through_r3_to_par"] = df[["r1_to_par", "r2_to_par", "r3_to_par"]].sum(axis=1)
    df["r123_mean_to_par"] = df[["r1_to_par", "r2_to_par", "r3_to_par"]].mean(axis=1)
    df["delta_r4"] = df["r4_to_par"] - df["r123_mean_to_par"]
    df["delta_r4_back"] = df["r4_back_to_par"] - df[["r1_back_to_par", "r2_back_to_par", "r3_back_to_par"]].mean(axis=1)

    # Position and strokes-behind after R3 within each event
    df["pos_after_r3"] = df.groupby("event_id")["through_r3_to_par"].rank(method="min", ascending=True)
    df["leader_r3_to_par"] = df.groupby("event_id")["through_r3_to_par"].transform("min")
    df["sb_after_r3"] = df["through_r3_to_par"] - df["leader_r3_to_par"]

    # Field R4 mean within event (for field-relative R4)
    df["field_r4_mean"] = df.groupby("event_id")["r4_to_par"].transform("mean")
    df["r4_vs_field"] = df["r4_to_par"] - df["field_r4_mean"]
    df["field_r4_back_mean"] = df.groupby("event_id")["r4_back_to_par"].transform("mean")
    df["r4_back_vs_field"] = df["r4_back_to_par"] - df["field_r4_back_mean"]

    # Filter events: need >= 40 four-round finishers (excludes match play / team / weather-shortened)
    counts = df.groupby("event_id").size()
    good_events = counts[counts >= 40].index
    n_before = len(df["event_id"].unique())
    df = df[df["event_id"].isin(good_events)].copy()
    n_after = df["event_id"].nunique()
    print(f"events: {n_before} parsed -> {n_after} kept (>=40 four-round finishers)")
    print(f"rows: {len(df)} player-tournament observations")
    print(f"par distribution: {df.groupby('par').size().to_dict()}")

    out = PROC / "panel.parquet"
    df.to_parquet(out, index=False)
    print(f"saved -> {out}")


if __name__ == "__main__":
    main()
