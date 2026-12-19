"""Phase 4: Exploratory Data Analysis plots + strict time-split baseline evaluation.

Saves:
- reports/plots/pm25_by_hour_ist.png
- reports/plots/pm25_by_month.png
- reports/plots/station_lag_correlations.png
- reports/baselines.md
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.training.evaluate import evaluate_predictions


def generate_eda_plots(ds: pd.DataFrame, plots_dir: Path) -> None:
    plots_dir.mkdir(parents=True, exist_ok=True)
    work = ds.dropna(subset=["pm25"]).copy()
    work["ts_ist"] = work["ts_utc"].dt.tz_convert("Asia/Kolkata")
    work["hour_ist"] = work["ts_ist"].dt.hour
    work["month"] = work["ts_ist"].dt.strftime("%Y-%m")

    # 1. Diurnal PM2.5 curve (IST hour)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for sid, sdf in work.groupby("station_id", sort=True):
        prof = sdf.groupby("hour_ist")["pm25"].mean()
        ax.plot(prof.index, prof.values, marker="o", markersize=3, label=sid)
    ax.axvspan(5, 19, color="#e6f4ea", alpha=0.5, label="Practice window (5 AM–7 PM IST)")
    ax.set_title("Mean PM2.5 by Hour of Day (IST)")
    ax.set_xlabel("Hour of Day (IST)")
    ax.set_ylabel("PM2.5 (µg/m³)")
    ax.set_xticks(range(0, 24, 2))
    ax.legend(ncol=4, fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(plots_dir / "pm25_by_hour_ist.png", dpi=140)
    plt.close(fig)

    # 2. Monthly PM2.5 cycle
    fig, ax = plt.subplots(figsize=(10, 4.5))
    m_mean = work.groupby("month")["pm25"].mean()
    ax.bar(m_mean.index, m_mean.values, color="#3b6e8c")
    ax.axhline(60, color="#2e7d32", linestyle="--", linewidth=1, label="Go cutoff (60 µg/m³)")
    ax.axhline(120, color="#c62828", linestyle="--", linewidth=1, label="Avoid cutoff (120 µg/m³)")
    ax.set_title("Mean PM2.5 by Month Across All 6 Stations")
    ax.set_ylabel("PM2.5 (µg/m³)")
    ax.tick_params(axis="x", rotation=45)
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(plots_dir / "pm25_by_month.png", dpi=140)
    plt.close(fig)

    # 3. Cross-station correlation vs S1 (Murthal, Sonipat) at lags 0..12h
    piv = ds.pivot(index="ts_utc", columns="station_id", values="pm25").sort_index()
    if "S1" in piv.columns:
        fig, ax = plt.subplots(figsize=(8, 4.5))
        lags = list(range(0, 13))
        for col in sorted(piv.columns):
            if col == "S1":
                continue
            corrs = [piv["S1"].corr(piv[col].shift(lag)) for lag in lags]
            ax.plot(lags, corrs, marker="o", label=f"{col} leading S1")
        ax.set_title("Cross-Station PM2.5 Correlation vs S1 (Murthal, Sonipat)")
        ax.set_xlabel("Lag (hours; positive = neighbour leads S1)")
        ax.set_ylabel("Pearson Correlation")
        ax.set_xticks(lags)
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(plots_dir / "station_lag_correlations.png", dpi=140)
        plt.close(fig)


def compute_baselines_on_test(
    ds: pd.DataFrame,
    test_start_utc: str,
    test_end_utc: str,
    horizons: tuple[int, ...] = (6, 12, 24, 48),
) -> tuple[dict[str, pd.DataFrame], dict[int, float]]:
    t0 = pd.Timestamp(test_start_utc, tz="UTC")
    t1 = pd.Timestamp(test_end_utc, tz="UTC")

    lookup_pm = ds[["station_id", "ts_utc", "pm25"]].rename(
        columns={"ts_utc": "target_ts_utc", "pm25": "target_pm25"}
    )
    lookup_cams = ds[["station_id", "ts_utc", "cams_pm25"]].rename(
        columns={"ts_utc": "target_ts_utc", "cams_pm25": "cams_pred"}
    )
    # Same hour yesterday relative to target: target_ts - 24h (only valid if <= t, so shift back multiples of 24h until <= t)
    lookup_yest = ds[["station_id", "ts_utc", "pm25"]].rename(
        columns={"ts_utc": "ref_ts_utc", "pm25": "yest_pred"}
    )

    parts = []
    for h in horizons:
        sub = ds[["station_id", "ts_utc", "pm25"]].rename(columns={"pm25": "persist_pred"}).copy()
        sub["horizon_h"] = h
        sub["target_ts_utc"] = sub["ts_utc"] + pd.Timedelta(hours=h)
        # Keep only strict test window for BOTH t and t+h
        sub = sub[(sub["ts_utc"] >= t0) & (sub["target_ts_utc"] <= t1)]
        sub = sub.merge(lookup_pm, on=["station_id", "target_ts_utc"], how="left")
        sub = sub.merge(lookup_cams, on=["station_id", "target_ts_utc"], how="left")

        # Same hour yesterday strictly available at or before t:
        # for h<=24: target-24h <= t; for h=48: target-48h == t
        steps_back = ((h - 1) // 24) + 1
        sub["ref_ts_utc"] = sub["target_ts_utc"] - pd.Timedelta(hours=24 * steps_back)
        sub = sub.merge(lookup_yest, on=["station_id", "ref_ts_utc"], how="left")
        parts.append(sub)

    eval_df = pd.concat(parts, ignore_index=True)

    # First compute persistence MAE per horizon for skill score denominator
    p_tbl = evaluate_predictions(eval_df, q50_col="persist_pred", q10_col=None, q90_col=None, horizons=horizons)
    persist_mae = {int(r["horizon_h"]): float(r["mae"]) for _, r in p_tbl.iterrows()}

    tables = {
        "Persistence": evaluate_predictions(eval_df, q50_col="persist_pred", q10_col=None, q90_col=None, persistence_mae_by_h=persist_mae, horizons=horizons),
        "Same hour yesterday": evaluate_predictions(eval_df, q50_col="yest_pred", q10_col=None, q90_col=None, persistence_mae_by_h=persist_mae, horizons=horizons),
        "CAMS forecast": evaluate_predictions(eval_df, q50_col="cams_pred", q10_col=None, q90_col=None, persistence_mae_by_h=persist_mae, horizons=horizons),
    }
    return tables, persist_mae


def write_baselines_report(tables: dict[str, pd.DataFrame], cfg: dict, report_path: Path) -> None:
    dw = cfg["date_window"]
    lines = [
        "# Phase 4 — Baseline Scores on Held-Out Test Winter",
        "",
        f"- **Train split:** `{dw['start_utc']}` → `{dw['train_end_utc']}`",
        f"- **Validation split:** `{dw['val_start_utc']}` → `{dw['val_end_utc']}`",
        f"- **Test split (locked):** `{dw['test_start_utc']}` → `{dw['test_end_utc']}`",
        "",
        "> *Note:* CPCB AQI bands are officially defined for 24-hour averages; hourly band accuracy is an approximation.",
        "",
        "| Baseline | Horizon (h) | N | MAE (µg/m³) | RMSE (µg/m³) | Skill vs Persist | Exact Band Acc | Within 1 Band | Alert Prec (>120) | Alert Rec (>120) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, tbl in tables.items():
        for _, r in tbl.iterrows():
            prec = f"{r['alert_prec_120']:.3f}" if "alert_prec_120" in r and pd.notna(r["alert_prec_120"]) else "—"
            rec = f"{r['alert_rec_120']:.3f}" if "alert_rec_120" in r and pd.notna(r["alert_rec_120"]) else "—"
            lines.append(
                f"| **{name}** | {int(r['horizon_h'])} | {int(r['n']):,} | {r['mae']:.2f} | {r['rmse']:.2f} | "
                f"{r['skill_vs_persist']:.3f} | {r['exact_band_acc']:.3f} | {r['within_1_band_acc']:.3f} | {prec} | {rec} |"
            )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n")
    print(f"Saved baseline report -> {report_path}")


def main() -> None:
    cfg = json.loads(Path("config/stations.json").read_text())
    ds = pd.read_parquet("data/clean/dataset.parquet")
    ds["ts_utc"] = pd.to_datetime(ds["ts_utc"], utc=True)

    generate_eda_plots(ds, Path("reports/plots"))
    print("Saved EDA plots under reports/plots/")

    dw = cfg["date_window"]
    tables, persist_mae = compute_baselines_on_test(ds, dw["test_start_utc"], dw["test_end_utc"])
    write_baselines_report(tables, cfg, Path("reports/baselines.md"))
    Path("reports/persist_mae.json").write_text(json.dumps(persist_mae, indent=2))


if __name__ == "__main__":
    main()
