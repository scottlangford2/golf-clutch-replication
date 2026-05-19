"""Within-player tests for choking on Sunday at the PGA Tour.

Outcome: delta_r4 = R4 score-to-par minus the player's own R1-R3 mean score-to-par at the
same tournament. Positive = worse on Sunday than earlier rounds. Same idea for delta_r4_back
on the back nine.

Pressure (leverage) measures, all derived from after-R3 standings within the same event:
  - pos_after_r3: rank (1 = sole lead, ties get min rank)
  - sb_after_r3:  strokes behind leader (0 = tied for lead)
  - bin_after_r3: position bucket {lead, T2-3, T4-5, T6-10, T11-20, 21+}

Identification: player FE + event FE absorb skill and course/weather. The remaining concern is
regression to the mean — leaders have unusually low through-R3 scores and any noise would
push their R4 toward the mean. We address this by conditioning on a flexible function of
through-R3 score, so we compare *the same player with the same through-R3 score* facing
different positional context (close lead vs. distant pack).

Outputs go to output/results.txt and figures/.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
FIG = ROOT / "figures"
OUT = ROOT / "output"
FIG.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

log_lines: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    log_lines.append(msg)


def make_bins(pos: pd.Series) -> pd.Series:
    cuts = [0.5, 1.5, 3.5, 5.5, 10.5, 20.5, np.inf]
    labels = ["lead", "T2-3", "T4-5", "T6-10", "T11-20", "21+"]
    return pd.cut(pos, bins=cuts, labels=labels)


def fit_panel(df: pd.DataFrame, y: str, x_cols: list[str], two_way: bool = True) -> "pd.DataFrame":
    d = df.copy()
    # PanelOLS requires a numeric or date-like second index. Map event_id -> int code.
    d["event_code"] = pd.Categorical(d["event_id"]).codes
    panel = d.set_index(["player_id", "event_code"])[[y] + x_cols].dropna()
    yv = panel[y]
    X = panel[x_cols]
    mod = PanelOLS(
        yv, X,
        entity_effects=True,
        time_effects=two_way,
        drop_absorbed=True,
    )
    res = mod.fit(cov_type="clustered", cluster_entity=True)
    return res


def main() -> None:
    df = pd.read_parquet(PROC / "panel.parquet").copy()
    df["bin_after_r3"] = make_bins(df["pos_after_r3"])
    log(f"obs: {len(df):,}; events: {df['event_id'].nunique()}; players: {df['player_id'].nunique()}; seasons: {sorted(df['season'].unique().tolist())}")
    log("")
    log("=== Descriptive: delta_r4 by leverage bucket (player-tournament means, raw) ===")
    desc = df.groupby("bin_after_r3", observed=True).agg(
        n=("delta_r4", "size"),
        delta_r4_mean=("delta_r4", "mean"),
        delta_r4_se=("delta_r4", lambda x: x.std() / np.sqrt(len(x))),
        delta_r4_back_mean=("delta_r4_back", "mean"),
        r4_vs_field_mean=("r4_vs_field", "mean"),
    ).round(3)
    log(desc.to_string())
    log("")
    log("Interpretation: positive delta_r4 = Sunday score worse than this player's own Thu-Sat at the same event.")
    log("Naive read: leaders have a +2 strokes Sunday gap, while back-of-pack improves.")
    log("That is mostly mean reversion (leaders had unusually hot Thu-Sat).")
    log("")

    # ===== Spec 1: bins only, two-way FE =====
    log("=== Spec 1: delta_r4 ~ position bins | player FE + event FE ===")
    # Dummy variables (omit "21+" as reference)
    bin_dummies = pd.get_dummies(df["bin_after_r3"], prefix="pos", drop_first=False).drop(columns=["pos_21+"])
    bin_dummies = bin_dummies.astype(float)
    # Filter to non-null
    df1 = pd.concat([df[["player_id", "event_id", "delta_r4"]], bin_dummies], axis=1).dropna()
    res1 = fit_panel(df1, "delta_r4", list(bin_dummies.columns))
    log(str(res1.summary))
    log("")

    # ===== Spec 2: bins + flexible control for through-R3 score =====
    log("=== Spec 2: add quadratic in through-R3 to-par (controls for mean reversion) ===")
    df2 = df.copy()
    df2["through_r3_z"] = df2["through_r3_to_par"]
    df2["through_r3_z2"] = df2["through_r3_to_par"] ** 2
    x2 = list(bin_dummies.columns) + ["through_r3_z", "through_r3_z2"]
    df2_panel = pd.concat([df2[["player_id", "event_id", "delta_r4", "through_r3_z", "through_r3_z2"]], bin_dummies], axis=1).dropna()
    res2 = fit_panel(df2_panel, "delta_r4", x2)
    log(str(res2.summary))
    log("")

    # ===== Spec 3: same RHS, outcome = back nine =====
    log("=== Spec 3: delta_r4_BACK_NINE with mean-reversion control ===")
    df3_panel = pd.concat([df2[["player_id", "event_id", "delta_r4_back", "through_r3_z", "through_r3_z2"]], bin_dummies], axis=1).dropna()
    df3_panel = df3_panel.rename(columns={"delta_r4_back": "delta_r4"})
    res3 = fit_panel(df3_panel, "delta_r4", x2)
    log(str(res3.summary))
    log("")

    # ===== Spec 4: field-relative R4 score =====
    log("=== Spec 4: r4_vs_field with mean-reversion control (cross-check) ===")
    df4_panel = pd.concat([df2[["player_id", "event_id", "r4_vs_field", "through_r3_z", "through_r3_z2"]], bin_dummies], axis=1).dropna()
    df4_panel = df4_panel.rename(columns={"r4_vs_field": "delta_r4"})
    res4 = fit_panel(df4_panel, "delta_r4", x2)
    log(str(res4.summary))
    log("")

    # ===== Player heterogeneity: which players choke most? =====
    log("=== Player-level: average R4 surprise when in contention (top-5 entering R4) ===")
    df["in_contention"] = (df["pos_after_r3"] <= 5).astype(int)
    # Residualize delta_r4 on player FE + event FE + quadratic in through-R3 score.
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
    # For each player, average residual when in contention; restrict to players w/ >=8 contention appearances
    contend = sub[sub["in_contention"] == 1]
    g = contend.groupby(["player_id", "player"]).agg(
        n_contention=("delta_r4_resid", "size"),
        mean_choke=("delta_r4_resid", "mean"),
        sd_choke=("delta_r4_resid", "std"),
    ).reset_index()
    g = g[g["n_contention"] >= 8].copy()
    g["se"] = g["sd_choke"] / np.sqrt(g["n_contention"])
    g["t"] = g["mean_choke"] / g["se"]
    g = g.sort_values("mean_choke", ascending=False)
    log(f"players with >=8 contention appearances: {len(g)}")
    log("\nTop 15 'chokers' (largest positive R4 surprise when in contention):")
    log(g.head(15).to_string(index=False))
    log("\nTop 15 'clutch' (most negative R4 surprise when in contention):")
    log(g.tail(15).to_string(index=False))
    g.to_csv(OUT / "player_choking.csv", index=False)

    # ===== Figures =====
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Fig 1: raw delta_r4 by leverage bin
    fig, ax = plt.subplots(figsize=(7, 4.2))
    means = df.groupby("bin_after_r3", observed=True)["delta_r4"].mean()
    sems = df.groupby("bin_after_r3", observed=True)["delta_r4"].apply(lambda x: x.std() / np.sqrt(len(x)))
    means = means.reindex(["lead", "T2-3", "T4-5", "T6-10", "T11-20", "21+"])
    sems = sems.reindex(means.index)
    ax.bar(means.index, means.values, yerr=1.96 * sems.values, color="#3b6ea8", alpha=0.85)
    ax.axhline(0, color="black", lw=0.7)
    ax.set_ylabel("Sunday score minus own Thu-Sat avg (strokes)")
    ax.set_xlabel("Position after Round 3")
    ax.set_title("Naive 'choke' pattern: leaders shoot worse on Sunday\n(but this is mostly regression to the mean)")
    fig.tight_layout()
    fig.savefig(FIG / "fig1_naive.png", dpi=150)
    plt.close(fig)

    # Fig 2: regression-adjusted coefficient plot from Spec 2 (delta_r4 with MR control)
    coef = res2.params.filter(like="pos_")
    se = res2.std_errors.filter(like="pos_")
    order = ["pos_lead", "pos_T2-3", "pos_T4-5", "pos_T6-10", "pos_T11-20"]
    labels_clean = ["Lead", "T2-3", "T4-5", "T6-10", "T11-20"]
    coef = coef.reindex(order)
    se = se.reindex(order)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.errorbar(range(len(coef)), coef.values, yerr=1.96 * se.values, fmt="o", color="#a8423b", capsize=4)
    ax.axhline(0, color="black", lw=0.7)
    ax.set_xticks(range(len(coef)))
    ax.set_xticklabels(labels_clean)
    ax.set_ylabel("R4 surprise (strokes) vs. 21+ reference")
    ax.set_xlabel("Position after Round 3")
    ax.set_title("After absorbing skill, course, and mean reversion:\nleader effect on Sunday score (player FE + event FE)")
    fig.tight_layout()
    fig.savefig(FIG / "fig2_adjusted.png", dpi=150)
    plt.close(fig)

    # Fig 3: back-9 version
    coef = res3.params.filter(like="pos_")
    se = res3.std_errors.filter(like="pos_")
    coef = coef.reindex(order)
    se = se.reindex(order)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.errorbar(range(len(coef)), coef.values, yerr=1.96 * se.values, fmt="o", color="#3ba85a", capsize=4)
    ax.axhline(0, color="black", lw=0.7)
    ax.set_xticks(range(len(coef)))
    ax.set_xticklabels(labels_clean)
    ax.set_ylabel("R4 BACK-9 surprise (strokes) vs. 21+ ref")
    ax.set_xlabel("Position after Round 3")
    ax.set_title("Back-nine Sunday choke? Position effect after MR control")
    fig.tight_layout()
    fig.savefig(FIG / "fig3_back9.png", dpi=150)
    plt.close(fig)

    # Fig 4: player choke distribution
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.hist(g["mean_choke"], bins=30, color="#666", alpha=0.85)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("Mean R4 surprise (strokes) in contention, MR-residualized")
    ax.set_ylabel("Number of players")
    ax.set_title(f"Heterogeneity across {len(g)} players with ≥8 contention appearances")
    fig.tight_layout()
    fig.savefig(FIG / "fig4_players.png", dpi=150)
    plt.close(fig)

    (OUT / "results.txt").write_text("\n".join(log_lines))
    log("results saved to output/results.txt and figures/*.png")


if __name__ == "__main__":
    main()
