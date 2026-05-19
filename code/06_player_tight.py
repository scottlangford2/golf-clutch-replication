"""Re-do player-level choking using only TIGHT contention.

Problem: a player like Jon Rahm who routinely posts huge 54-hole leads (e.g., -23 at the
2023 American Express, where he shot a +0 Sunday and still won) is flagged as a "choker"
by the residualization, because the quadratic mean-reversion control can't fully neutralize
extremely deep leads and the protective Sunday play they invite. That's a front-runner
effect, not a pressure effect.

Fix: restrict the in-contention sample to events where the race was actually close.
Definition of TIGHT contention: the spread between pos-1 and pos-5 entering R4 was 4 strokes
or less. This is "all five top-5 players have a realistic shot."

Then re-rank player-level mean residuals.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
OUT = ROOT / "output"

log_lines: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    log_lines.append(msg)


def main() -> None:
    df = pd.read_parquet(PROC / "panel.parquet").copy()

    # Per-event, find the through-R3 score at pos-1 and pos-5 (or last top-5 finisher)
    def event_spread(g: pd.DataFrame) -> float:
        top5 = g.sort_values("through_r3_to_par").head(5)
        return float(top5["through_r3_to_par"].iloc[-1] - top5["through_r3_to_par"].iloc[0])

    spreads = df.groupby("event_id").apply(event_spread, include_groups=False)
    df["top5_spread"] = df["event_id"].map(spreads)

    log(f"events: {df['event_id'].nunique()}")
    log(f"top-5 spread distribution (strokes):  median={spreads.median():.1f}  q25={spreads.quantile(.25):.1f}  q75={spreads.quantile(.75):.1f}")
    log("")

    # Residualize delta_r4 on player FE + event FE + quadratic through-R3 (same as before)
    sub = df.dropna(subset=["delta_r4", "through_r3_to_par"]).copy()
    sub["event_code"] = pd.Categorical(sub["event_id"]).codes
    sub["through_r3_z2"] = sub["through_r3_to_par"] ** 2
    panel_mr = sub.set_index(["player_id", "event_code"])[["delta_r4", "through_r3_to_par", "through_r3_z2"]]
    mr_mod = PanelOLS(
        panel_mr["delta_r4"],
        panel_mr[["through_r3_to_par", "through_r3_z2"]],
        entity_effects=True, time_effects=True, drop_absorbed=True,
    ).fit()
    resids_df = mr_mod.resids.to_frame("delta_r4_resid").reset_index()
    sub = sub.merge(resids_df, on=["player_id", "event_code"], how="left")

    # Two contention samples
    sub["in_top5"] = (sub["pos_after_r3"] <= 5).astype(int)
    sub["tight"] = sub["in_top5"] & (sub["top5_spread"] <= 4)

    for label, mask in [
        ("ALL top-5 contention", sub["in_top5"] == 1),
        ("TIGHT top-5 contention (top-5 spread <= 4 strokes)", sub["tight"] == 1),
    ]:
        cont = sub[mask].copy()
        log("=" * 70)
        log(label)
        log("=" * 70)
        log(f"  n contention rounds: {len(cont):,}")
        g = cont.groupby(["player_id", "player"]).agg(
            n_contention=("delta_r4_resid", "size"),
            mean_choke=("delta_r4_resid", "mean"),
            sd_choke=("delta_r4_resid", "std"),
        ).reset_index()
        g = g[g["n_contention"] >= 8].copy()
        g["se"] = g["sd_choke"] / np.sqrt(g["n_contention"])
        g["t"] = g["mean_choke"] / g["se"]
        g = g.sort_values("mean_choke", ascending=False)
        log(f"  players with >=8 such appearances: {len(g)}")
        log("\n  TOP 15 'chokers':")
        log(g.head(15).to_string(index=False))
        log("\n  TOP 15 'clutch':")
        log(g.tail(15).to_string(index=False))
        log("")
        if "TIGHT" in label:
            g.to_csv(OUT / "player_choking_tight.csv", index=False)

    (OUT / "player_tight.txt").write_text("\n".join(log_lines))


if __name__ == "__main__":
    main()
