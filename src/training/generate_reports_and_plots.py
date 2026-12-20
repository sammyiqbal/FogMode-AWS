"""Generate comprehensive ML evaluation metrics (Regression + Classification) and all insight plots.

Evaluates on the EXACT same locked held-out test winter (Oct-Dec 2026):
- Persistence baseline
- Same-hour-yesterday baseline
- CAMS global forecast baseline
- Ridge Regression (71 engineered features, scaler/imputer fit on train only)
- LightGBM raw quantile (models/2026-12-19)
- LightGBM log1p regularized quantile (models/2026-12-20, ACTIVE)

Saves:
- reports/full_metrics.json
- reports/full_metrics.md
- reports/plots/*.png (9 crisp figures including architecture_diagram.png)
"""

from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.features.build_features import (
    TRAIN_HORIZONS,
    add_v13_features,
    build_stacked_dataset,
    compute_base_station_features,
    compute_log_anchor,
)
from src.training.evaluate import category_accuracy, pinball_loss

PLOTS_DIR = Path("reports/plots")
PLOTS_DIR.mkdir(parents=True, exist_ok=True)
META_COLS = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "axes.facecolor": "#fbfdff",
})


def verdict_class_3(vals: np.ndarray) -> np.ndarray:
    """0=Go (<=60), 1=Light (61-120), 2=Avoid (>120)."""
    a = np.asarray(vals, dtype=float)
    out = np.zeros(len(a), dtype=int)
    out = np.where(a > 60.0, 1, out)
    out = np.where(a > 120.0, 2, out)
    return out


def compute_metrics_for_horizon(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    persist_mae: float | None = None,
    q10: np.ndarray | None = None,
    q90: np.ndarray | None = None,
) -> dict:
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    mask = np.isfinite(yt) & np.isfinite(yp)
    yt, yp = yt[mask], yp[mask]
    mae = float(np.mean(np.abs(yt - yp)))
    rmse = float(np.sqrt(np.mean((yt - yp) ** 2)))
    r2 = float(r2_score(yt, yp))
    nz = yt >= 10.0
    mape = float(np.mean(np.abs((yt[nz] - yp[nz]) / yt[nz])) * 100.0) if nz.any() else float("nan")
    bias = float(np.mean(yt - yp))
    skill = float(1.0 - mae / persist_mae) if persist_mae and persist_mae > 0 else 0.0

    # Binary alert (>120 µg/m³)
    yb = (yt > 120.0).astype(int)
    pb = (yp > 120.0).astype(int)
    prec_b = float(precision_score(yb, pb, zero_division=0))
    rec_b = float(recall_score(yb, pb, zero_division=0))
    f1_b = float(f1_score(yb, pb, zero_division=0))
    acc_b = float(accuracy_score(yb, pb))
    try:
        auc_b = float(roc_auc_score(yb, yp))
    except Exception:
        auc_b = float("nan")
    tn, fp, fn, tp = confusion_matrix(yb, pb, labels=[0, 1]).ravel()

    # 3-class practice verdict (Go / Light / Avoid)
    y3 = verdict_class_3(yt)
    p3 = verdict_class_3(yp)
    f1_macro3 = float(f1_score(y3, p3, average="macro", zero_division=0))
    f1_weighted3 = float(f1_score(y3, p3, average="weighted", zero_division=0))
    prec_macro3 = float(precision_score(y3, p3, average="macro", zero_division=0))
    rec_macro3 = float(recall_score(y3, p3, average="macro", zero_division=0))
    acc_3 = float(accuracy_score(y3, p3))

    res = {
        "n": int(len(yt)),
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "r2": round(r2, 3),
        "mape_pct": round(mape, 1),
        "bias": round(bias, 2),
        "skill_vs_persist": round(skill, 3),
        "exact_cpcb_band_acc": round(category_accuracy(yt, yp, 0), 3),
        "within_1_band_acc": round(category_accuracy(yt, yp, 1), 3),
        "alert_accuracy": round(acc_b, 3),
        "alert_precision": round(prec_b, 3),
        "alert_recall": round(rec_b, 3),
        "alert_f1": round(f1_b, 3),
        "alert_roc_auc": round(auc_b, 3),
        "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "verdict_acc": round(acc_3, 3),
        "verdict_precision_macro": round(prec_macro3, 3),
        "verdict_recall_macro": round(rec_macro3, 3),
        "verdict_f1_macro": round(f1_macro3, 3),
        "verdict_f1_weighted": round(f1_weighted3, 3),
    }
    if q10 is not None and q90 is not None:
        q10m, q90m = np.asarray(q10, float)[mask], np.asarray(q90, float)[mask]
        res["coverage_80"] = round(float(np.mean((yt >= q10m) & (yt <= q90m))), 4)
        res["pinball_avg"] = round(
            (pinball_loss(yt, q10m, 0.1) + pinball_loss(yt, yp, 0.5) + pinball_loss(yt, q90m, 0.9)) / 3.0,
            2,
        )
        res["interval_width_avg"] = round(float(np.mean(q90m - q10m)), 1)
    return res


def predict_lgbm_dir(model_dir: Path, test_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cols = json.loads((model_dir / "feature_columns.json").read_text())
    metrics = json.loads((model_dir / "metrics.json").read_text())
    is_log = metrics.get("target_transform") == "log1p"
    X = test_df[cols]
    preds = []
    for tag in ("q10", "q50", "q90"):
        b = lgb.Booster(model_file=str(model_dir / f"model_{tag}.txt"))
        p = b.predict(X)
        if is_log:
            p = np.expm1(p)
        preds.append(np.clip(p, 0.0, None))
    s = np.sort(np.vstack(preds), axis=0)
    return s[0], s[1], s[2]


def feature_group_of(name: str) -> str:
    if name.startswith("pm25_same_hr") or name in ("pm25_dev_from_24h", "pm25_log_now", "pm25_log_roll24", "pm25_log_same_hr_d1"):
        return "v1.3 Same-Hr Anchors"
    if name.startswith("pm25_"):
        return "PM2.5 History"
    if name.startswith("nb_"):
        return "Neighbours / Upwind"
    if name.startswith("fire_") or name.startswith("log_fire_"):
        return "NASA FIRMS Fires"
    if "cams" in name:
        return "CAMS Forecast"
    if name.startswith("fc_ventilation") or name.startswith("fc_log_ventilation") or name.startswith("delta_"):
        return "v1.3 Physics / Deltas"
    if name.startswith("fc_"):
        return "Target Weather Forecast"
    if name in ("hours_since_last_valid", "missing_hours_last_24h", "freshness_weight"):
        return "Freshness / Quality"
    if name in ("hour_sin", "hour_cos", "month_sin", "month_cos", "day_of_week", "is_weekend", "is_diwali_week", "horizon_h"):
        return "Calendar / Horizon"
    return "Time-t Weather / Station"


def draw_architecture_diagram(out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11.5, 5.2))
    ax.set_xlim(0, 11.5)
    ax.set_ylim(0, 5.2)
    ax.axis("off")

    def box(x, y, w, h, title, sub, fc="#eef6f8", ec="#0f4c5c", tc="#0f172a", lw=1.6, fs=9.2):
        p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.14",
                           facecolor=fc, edgecolor=ec, linewidth=lw)
        ax.add_patch(p)
        ax.text(x + w / 2, y + h * 0.63, title, ha="center", va="center", fontsize=fs, fontweight="bold", color=tc)
        if sub:
            ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=7.5, color="#334155")

    def arrow(x1, y1, x2, y2, color="#475569", label=None, lx=None, ly=None):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.45", color=color, lw=1.4))
        if label:
            ax.text(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2 + 0.14,
                    label, ha="center", va="center", fontsize=7.0, color="#334155", fontweight="bold")

    ax.text(5.75, 4.92, "Clear Air Window — Serverless AWS Architecture (ap-south-1)",
            ha="center", va="center", fontsize=12.5, fontweight="bold", color="#0f4c5c")

    # Stage 1: Public Data Sources
    ax.text(1.05, 4.50, "1. DATA SOURCES", fontsize=7.5, fontweight="bold", color="#64748b", ha="center")
    box(0.2, 3.55, 1.75, 0.76, "OpenAQ (S3 + v3)", "6 Delhi-NCR PM2.5\nstations (253k rows)", fc="#e0f2fe", ec="#0284c7")
    box(0.2, 2.55, 1.75, 0.76, "Open-Meteo", "Weather + Historical\nForecast + CAMS", fc="#e0f2fe", ec="#0284c7")
    box(0.2, 1.55, 1.75, 0.76, "NASA FIRMS", "VIIRS Fire Hotspots\n(100.7k detections)", fc="#fee2e2", ec="#dc2626")
    box(0.2, 0.45, 1.75, 0.76, "SSM Param Store", "SecureString API keys\n(no secrets in code)", fc="#f1f5f9", ec="#64748b")

    # Stage 2: Ingest & Quality
    ax.text(3.35, 4.50, "2. INGEST & QA/QC", fontsize=7.5, fontweight="bold", color="#64748b", ha="center")
    box(2.45, 2.55, 1.80, 1.76, "Ingestion & QA/QC", "DataMeet/CEEW filters\n<0, ≥999, >3h zeros,\n≥6h stuck sensor\nStrict UTC grid", fc="#fef3c7", ec="#d97706")
    box(2.45, 1.25, 1.80, 0.90, "EventBridge Crons", "Hourly :10–:20 UTC\nDaily 01:30 | Weekly Sat", fc="#f3e8ff", ec="#7c3aed")
    box(2.45, 0.35, 1.80, 0.65, "CloudWatch Alarms", "data_age > 180 min\nLambda errors ×2", fc="#f1f5f9", ec="#64748b")

    # Stage 3: Shared Store
    ax.text(5.85, 4.50, "3. SHARED DATA STORE", fontsize=7.5, fontweight="bold", color="#64748b", ha="center")
    box(4.80, 2.55, 2.10, 1.76, "Amazon S3 (Private)", "raw/  (IA after 60d)\nclean/ (98.8k hrs, splits)\nmodels/2026-12-20/\nmodels/current.json", fc="#dcfce7", ec="#15803d")
    box(4.80, 0.85, 2.10, 1.38, "Amazon DynamoDB", "caw_stations & grounds\ncaw_readings (TTL 45d)\ncaw_forecasts (TTL 14d)\ncaw_recommendations (14d)", fc="#dcfce7", ec="#15803d")

    # Stage 4: ML Compute & Serving
    ax.text(8.50, 4.50, "4. ML & DECISION", fontsize=7.5, fontweight="bold", color="#64748b", ha="center")
    box(7.45, 3.35, 2.00, 0.96, "SageMaker AI (Ready)", "LightGBM log1p quantile\nq10/q50/q90 · CPU m5.large", fc="#ede9fe", ec="#6d28d9")
    box(7.45, 2.10, 2.00, 0.98, "Predict & Recommend", "6-station fusion + slots\nS = q50 + 0.5(q90−q50)\nGo / Light / Avoid", fc="#e0f2f1", ec="#0f4c5c")
    box(7.45, 0.85, 2.00, 0.95, "API Gateway + Lambda", "HTTP API (10 req/s)\ncaw-api-forecast\nDynamic lat/lon + CAMS", fc="#ffedd5", ec="#ea580c")

    # Stage 5: Users
    ax.text(10.55, 4.50, "5. FRONT END", fontsize=7.5, fontweight="bold", color="#64748b", ha="center")
    box(9.85, 1.65, 1.45, 1.85, "AWS Amplify\nHosting", "React + Vite\nSimple View &\nTech Details\nEN/HI + GPS\n14 NCR grounds\n+ All-India CAMS", fc="#0f4c5c", ec="#0f4c5c", tc="#ffffff", fs=8.5)
    # Recolor sub text white manually
    ax.texts[-1].set_color("#e0f2f1")

    # Arrows
    arrow(1.95, 3.93, 2.45, 3.65)
    arrow(1.95, 2.93, 2.45, 3.25)
    arrow(1.95, 1.93, 2.45, 2.90)
    arrow(1.95, 0.83, 2.45, 2.65)
    arrow(3.35, 2.15, 3.35, 2.55)
    arrow(4.25, 3.60, 4.80, 3.60)
    arrow(4.25, 2.95, 4.80, 1.85)
    arrow(6.90, 3.80, 7.45, 3.80)
    arrow(7.45, 3.55, 6.90, 3.55)
    arrow(6.90, 3.05, 7.45, 2.75)
    arrow(6.90, 1.80, 7.45, 2.35)
    arrow(7.45, 2.25, 6.90, 1.50)
    arrow(6.90, 1.25, 7.45, 1.25)
    arrow(9.45, 1.35, 9.85, 2.15)
    arrow(4.25, 0.68, 4.80, 0.85, color="#94a3b8")

    # Footer note
    ax.text(5.75, 0.14,
            "Three loops around 1 shared store: Hourly (ingest → predict → recommend) · Daily (drift backfill) · Weekly (SageMaker retrain & promote if val improves)",
            ha="center", va="center", fontsize=7.6, color="#475569", style="italic")

    fig.tight_layout(pad=0.3)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    ds = pd.read_parquet("data/clean/dataset.parquet")
    ds["ts_utc"] = pd.to_datetime(ds["ts_utc"], utc=True)
    fires = pd.read_parquet("data/raw/fires/firms_daily.parquet")
    fires["date_utc"] = pd.to_datetime(fires["date_utc"], utc=True)
    tr = pd.read_parquet("data/clean/train/train.parquet")
    te = pd.read_parquet("data/clean/test/test.parquet")

    # Build baseline columns aligned identically to `te`!
    lookup_pm = ds[["station_id", "ts_utc", "pm25"]].rename(columns={"pm25": "_pm_now"})
    lookup_cams = ds[["station_id", "ts_utc", "cams_pm25"]].rename(
        columns={"ts_utc": "target_ts_utc", "cams_pm25": "_cams_t"}
    )
    lookup_yest = ds[["station_id", "ts_utc", "pm25"]].rename(
        columns={"ts_utc": "_ref_ts", "pm25": "_pm_yest"}
    )

    eval_df = te[["station_id", "ts_utc", "target_ts_utc", "horizon_h", "target_pm25"]].copy()
    eval_df = eval_df.merge(lookup_pm, on=["station_id", "ts_utc"], how="left")
    eval_df = eval_df.merge(lookup_cams, on=["station_id", "target_ts_utc"], how="left")
    steps_back = ((eval_df["horizon_h"] - 1) // 24) + 1
    eval_df["_ref_ts"] = eval_df["target_ts_utc"] - pd.to_timedelta(24 * steps_back, unit="h")
    eval_df = eval_df.merge(lookup_yest, on=["station_id", "_ref_ts"], how="left")

    # Predict Ridge (fit strictly on train)
    fcols = [c for c in tr.columns if c not in META_COLS]
    ridge_pipe = Pipeline([
        ("imp", SimpleImputer(strategy="median")),
        ("sc", StandardScaler()),
        ("ridge", Ridge(alpha=10.0)),
    ])
    ridge_pipe.fit(tr[fcols].replace([np.inf, -np.inf], np.nan), tr["target_pm25"].to_numpy(float))
    eval_df["_ridge"] = np.clip(ridge_pipe.predict(te[fcols].replace([np.inf, -np.inf], np.nan)), 0.0, None)

    # Predict LightGBM v1.0.0 raw (2026-12-19), v1.2.0 log1p (2026-12-20)
    r10, r50, r90 = predict_lgbm_dir(Path("models/2026-12-19"), te)
    eval_df["_lgb_raw_q10"], eval_df["_lgb_raw_q50"], eval_df["_lgb_raw_q90"] = r10, r50, r90

    v12_10, v12_50, v12_90 = predict_lgbm_dir(Path("models/2026-12-20"), te)
    eval_df["_lgb_v12_q10"], eval_df["_lgb_v12_q50"], eval_df["_lgb_v12_q90"] = v12_10, v12_50, v12_90

    # Predict LightGBM v1.3.0 (3-way q50 + 2-way log1p/resid q10/q90, ACTIVE) on identical test winter!
    cfg_st = json.loads(Path("config/stations.json").read_text())
    wf_all = pd.read_parquet("data/clean/weather_forecast.parquet")
    base_all = compute_base_station_features(ds, stations_meta=cfg_st["stations"], include_neighbours=True, include_freshness=True)
    st_v13 = add_v13_features(build_stacked_dataset(base_all, wf_all, horizons=TRAIN_HORIZONS, include_target=True), ds)
    v13_dir = Path("models/v1.3.0")
    v13_cols = json.loads((v13_dir / "feature_columns.json").read_text())
    v13_meta = json.loads((v13_dir / "metrics.json").read_text())
    keep_v13 = list(dict.fromkeys(["station_id", "ts_utc", "horizon_h"] + v13_cols))
    te_v13 = eval_df[["station_id", "ts_utc", "horizon_h"]].merge(
        st_v13[keep_v13],
        on=["station_id", "ts_utc", "horizon_h"],
        how="left",
    )
    anc_v13 = compute_log_anchor(te_v13)
    X_v13 = te_v13[v13_cols]
    w50 = v13_meta["ensemble_weights"]
    wq = v13_meta["quantile_weights"]

    def _p13(family: str, tag: str) -> np.ndarray:
        b = lgb.Booster(model_file=str(v13_dir / f"model_{family}_{tag}.txt"))
        v = b.predict(X_v13)
        if family == "direct":
            return np.clip(np.expm1(v), 0.0, None)
        if family == "resid":
            return np.clip(np.expm1(v + anc_v13), 0.0, None)
        return np.clip(v, 0.0, None)

    v13_10 = wq["direct_log1p"] * _p13("direct", "q10") + wq["resid_log1p"] * _p13("resid", "q10") + wq["direct_raw"] * _p13("raw", "q10")
    v13_50 = w50["direct_log1p"] * _p13("direct", "q50") + w50["resid_log1p"] * _p13("resid", "q50") + w50["direct_raw"] * _p13("raw", "q50")
    v13_90 = wq["direct_log1p"] * _p13("direct", "q90") + wq["resid_log1p"] * _p13("resid", "q90") + wq["direct_raw"] * _p13("raw", "q90")
    s13 = np.sort(np.vstack([v13_10, v13_50, v13_90]), axis=0)
    eval_df["_lgb_act_q10"], eval_df["_lgb_act_q50"], eval_df["_lgb_act_q90"] = s13[0], s13[1], s13[2]

    horizons = (6, 12, 24, 48)
    # Persistence MAE denominator per horizon
    persist_mae_h = {}
    for h in horizons:
        sub = eval_df[eval_df["horizon_h"] == h].dropna(subset=["target_pm25", "_pm_now"])
        persist_mae_h[h] = float(np.mean(np.abs(sub["target_pm25"] - sub["_pm_now"])))

    model_specs = [
        ("Persistence", "_pm_now", None, None),
        ("Same hour yesterday", "_pm_yest", None, None),
        ("CAMS forecast", "_cams_t", None, None),
        ("Ridge Regression", "_ridge", None, None),
        ("LightGBM v1.0 (raw)", "_lgb_raw_q50", "_lgb_raw_q10", "_lgb_raw_q90"),
        ("LightGBM v1.2 (log1p)", "_lgb_v12_q50", "_lgb_v12_q10", "_lgb_v12_q90"),
        ("LightGBM v1.3 (ensemble, active)", "_lgb_act_q50", "_lgb_act_q10", "_lgb_act_q90"),
    ]

    all_metrics: dict[str, dict[int, dict]] = {}
    for name, c50, c10, c90 in model_specs:
        all_metrics[name] = {}
        for h in horizons:
            sub = eval_df[eval_df["horizon_h"] == h]
            all_metrics[name][h] = compute_metrics_for_horizon(
                sub["target_pm25"].to_numpy(float),
                sub[c50].to_numpy(float),
                persist_mae=persist_mae_h[h],
                q10=sub[c10].to_numpy(float) if c10 else None,
                q90=sub[c90].to_numpy(float) if c90 else None,
            )

    Path("reports/full_metrics.json").write_text(json.dumps(all_metrics, indent=2))

    # Write comprehensive reports/full_metrics.md
    lines = [
        "# Comprehensive Model Evaluation — Locked Held-Out Winter (Oct–Dec 2026)",
        "",
        "Binary high-smog alert threshold: **`PM2.5 > 120 µg/m³`**. 3-class practice verdict: **Go (`≤60`)**, **Light (`61–120`)**, **Avoid (`>120`)**.",
        "",
        "## 1. Regression, Skill, Uncertainty & Classification Metrics @ 24h Horizon",
        "",
        "| Model | MAE | RMSE | R² | MAPE % | Skill vs Persist | Alert Acc | Precision | Recall | F1-Score | ROC-AUC | Verdict Macro-F1 | Cov80 | Pinball |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, _, _, _ in model_specs:
        m = all_metrics[name][24]
        cov = f"{m['coverage_80']*100:.1f}%" if "coverage_80" in m else "—"
        pb = f"{m['pinball_avg']:.2f}" if "pinball_avg" in m else "—"
        lines.append(
            f"| **{name}** | {m['mae']:.2f} | {m['rmse']:.2f} | {m['r2']:.3f} | {m['mape_pct']:.1f}% | "
            f"{m['skill_vs_persist']:+.3f} | {m['alert_accuracy']:.3f} | {m['alert_precision']:.3f} | "
            f"{m['alert_recall']:.3f} | {m['alert_f1']:.3f} | {m['alert_roc_auc']:.3f} | "
            f"{m['verdict_f1_macro']:.3f} | {cov} | {pb} |"
        )

    lines.extend([
        "",
        "## 2. Active Model (`LightGBM v1.3.0`, 3-Way Ensemble) Across All Horizons",
        "",
        "| Horizon | N | MAE | RMSE | R² | Bias | Skill | Exact Band | Within 1 Band | Precision | Recall | F1 | ROC-AUC | Verdict Acc | Verdict Macro-F1 | Cov80 | Pinball |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for h in horizons:
        m = all_metrics["LightGBM v1.3 (ensemble, active)"][h]
        lines.append(
            f"| {h}h | {m['n']:,} | {m['mae']:.2f} | {m['rmse']:.2f} | {m['r2']:.3f} | {m['bias']:+.2f} | "
            f"{m['skill_vs_persist']:+.3f} | {m['exact_cpcb_band_acc']:.3f} | {m['within_1_band_acc']:.3f} | "
            f"{m['alert_precision']:.3f} | {m['alert_recall']:.3f} | {m['alert_f1']:.3f} | {m['alert_roc_auc']:.3f} | "
            f"{m['verdict_acc']:.3f} | {m['verdict_f1_macro']:.3f} | {m['coverage_80']*100:.1f}% | {m['pinball_avg']:.2f} |"
        )
    Path("reports/full_metrics.md").write_text("\n".join(lines) + "\n")
    print("Saved reports/full_metrics.json & reports/full_metrics.md")

    # ==========================================================
    # GENERATE ALL 9 HIGH-RES PUBLICATION PLOTS
    # ==========================================================
    draw_architecture_diagram(PLOTS_DIR / "architecture_diagram.png")

    # Plot 1: Model comparison MAE across horizons
    fig, ax = plt.subplots(figsize=(10.2, 4.9))
    x = np.arange(len(horizons))
    w = 0.115
    colors = ["#94a3b8", "#64748b", "#ef4444", "#f59e0b", "#38bdf8", "#0284c7", "#0f4c5c"]
    for idx, (name, _, _, _) in enumerate(model_specs):
        vals = [all_metrics[name][h]["mae"] for h in horizons]
        bars = ax.bar(x + (idx - 3.0) * w, vals, width=w, label=name, color=colors[idx])
        if idx == 6:
            for b in bars:
                ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.7, f"{b.get_height():.1f}",
                        ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0f4c5c")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{h}h ahead" for h in horizons], fontsize=10)
    ax.set_ylabel("MAE (µg/m³) — Lower is Better")
    ax.set_title("Forecast Error (MAE) by Horizon on Held-Out Winter Test Set (Oct–Dec 2026)", fontweight="bold")
    ax.legend(ncol=3, fontsize=8, frameon=True)
    ax.grid(axis="y", alpha=0.3)
    ax.set_ylim(0, 82)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "model_comparison_mae.png", dpi=180)
    plt.close(fig)

    # Plot 2: Classification Precision, Recall, F1, ROC-AUC @ 24h
    fig, ax = plt.subplots(figsize=(10.2, 4.7))
    clf_metrics = [("alert_precision", "Precision"), ("alert_recall", "Recall"), ("alert_f1", "F1-Score"), ("alert_roc_auc", "ROC-AUC")]
    x = np.arange(len(model_specs))
    w = 0.19
    mcols = ["#0ea5e9", "#16a34a", "#0f4c5c", "#f59e0b"]
    for idx, (k, lbl) in enumerate(clf_metrics):
        vals = [all_metrics[m[0]][24][k] for m in model_specs]
        ax.bar(x + (idx - 1.5) * w, vals, width=w, label=lbl, color=mcols[idx])
    ax.set_xticks(x)
    ax.set_xticklabels(["Persist", "Same-hr\nYest", "CAMS", "Ridge", "LGBM\nv1.0", "LGBM\nv1.2", "LGBM v1.3\n(active)"], fontsize=8.8)
    ax.set_ylabel("Score (0 to 1) — Higher is Better")
    ax.set_ylim(0.3, 1.0)
    ax.set_title("High-Smog Alert (>120 µg/m³) Classification Metrics @ 24h Horizon", fontweight="bold")
    ax.legend(ncol=4, fontsize=9, frameon=True)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "classification_f1_roc.png", dpi=180)
    plt.close(fig)

    # Plot 3: 7-day sample forecast vs actual (S4 DTU, 24h ahead)
    s4 = eval_df[(eval_df["station_id"] == "S4") & (eval_df["horizon_h"] == 24)].sort_values("target_ts_utc")
    # Pick a clean contiguous 7-day slice in late Nov 2026
    s4_win = s4[(s4["target_ts_utc"] >= "2026-11-18T00:00:00Z") & (s4["target_ts_utc"] <= "2026-11-25T00:00:00Z")].copy()
    if len(s4_win) >= 40:
        fig, ax = plt.subplots(figsize=(10.5, 4.6))
        t_ist = s4_win["target_ts_utc"].dt.tz_convert("Asia/Kolkata")
        ax.axhspan(0, 60, color="#dcfce7", alpha=0.45, label="Go (≤60)")
        ax.axhspan(60, 120, color="#fef9c3", alpha=0.45, label="Light (61–120)")
        ax.axhspan(120, 420, color="#fee2e2", alpha=0.30, label="Avoid (>120)")
        ax.fill_between(t_ist, s4_win["_lgb_act_q10"], s4_win["_lgb_act_q90"], color="#0f4c5c", alpha=0.22, label="LightGBM q10–q90 band")
        ax.plot(t_ist, s4_win["target_pm25"], color="#0f172a", lw=2.0, label="Actual PM2.5 (observed)")
        ax.plot(t_ist, s4_win["_lgb_act_q50"], color="#0f4c5c", lw=2.0, ls="--", label="LightGBM 24h forecast (q50)")
        ax.plot(t_ist, s4_win["_cams_t"], color="#dc2626", lw=1.4, alpha=0.85, label="CAMS global forecast")
        ax.set_ylim(0, max(360, float(s4_win["target_pm25"].max()) * 1.12))
        ax.set_ylabel("PM2.5 (µg/m³)")
        ax.set_title("24-Hour Ahead Forecast vs Actual — DTU New Delhi (S4), Nov 18–25, 2026 (Held-Out Test)", fontweight="bold")
        ax.legend(ncol=3, fontsize=8, loc="upper left", frameon=True)
        ax.grid(alpha=0.25)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "forecast_vs_actual_sample.png", dpi=180)
        plt.close(fig)

    # Plot 4: Top 15 Feature Importances (active v1.3.0 direct log1p q50)
    b50 = lgb.Booster(model_file="models/v1.3.0/model_direct_q50.txt")
    imp_cols = json.loads(Path("models/v1.3.0/feature_columns.json").read_text())
    imp_df = pd.DataFrame({"feature": imp_cols, "gain": b50.feature_importance("gain")})
    imp_df["group"] = imp_df["feature"].apply(feature_group_of)
    top15 = imp_df.sort_values("gain", ascending=False).head(15).iloc[::-1]
    grp_colors = {
        "v1.3 Same-Hr Anchors": "#0f766e",
        "v1.3 Physics / Deltas": "#2563eb",
        "PM2.5 History": "#0f4c5c",
        "Target Weather Forecast": "#0284c7",
        "CAMS Forecast": "#d97706",
        "NASA FIRMS Fires": "#dc2626",
        "Calendar / Horizon": "#7c3aed",
        "Neighbours / Upwind": "#16a34a",
        "Freshness / Quality": "#0891b2",
        "Time-t Weather / Station": "#64748b",
    }
    fig, ax = plt.subplots(figsize=(9.8, 5.4))
    ax.barh(top15["feature"], top15["gain"], color=[grp_colors[g] for g in top15["group"]])
    ax.set_xlabel("Total Split Gain (LightGBM v1.3.0 direct q50)")
    ax.set_title("Top 15 Most Important Features by Gain (v1.3.0 — Color-Coded by Group)", fontweight="bold")
    handles = [mpatches.Patch(color=c, label=g) for g, c in grp_colors.items() if g in set(top15["group"])]
    ax.legend(handles=handles, loc="lower right", fontsize=8, frameon=True)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "feature_importance_top15.png", dpi=180)
    plt.close(fig)

    # Plot 5: Feature-group ablation ΔMAE @ 24h
    ab_data = [
        ("No Neighbours\n(spatial + upwind)", +3.84),
        ("No CAMS\nglobal forecast", +3.43),
        ("No Freshness /\nquality features", +3.13),
        ("No NASA FIRMS\nfire hotspots", +2.59),
        ("No Weather\n(spring→winter shift*)", -1.48),
    ][::-1]
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    labels = [x[0] for x in ab_data]
    deltas = [x[1] for x in ab_data]
    cols_ab = ["#dc2626" if d > 0 else "#0284c7" for d in deltas]
    bars = ax.barh(labels, deltas, color=cols_ab, height=0.58)
    ax.axvline(0, color="#0f172a", lw=1.0)
    for b, d in zip(bars, deltas):
        ax.text(d + (0.12 if d >= 0 else -0.12), b.get_y() + b.get_height() / 2,
                f"{d:+.2f} µg/m³", va="center", ha="left" if d >= 0 else "right", fontsize=9, fontweight="bold")
    ax.set_xlabel("Change in 24h Test MAE (µg/m³)  [Red = Removing Hurt Accuracy]")
    ax.set_title("Feature-Group Ablation Study @ 24h Horizon (vs Full Model 45.58 µg/m³)", fontweight="bold")
    ax.set_xlim(-2.6, 5.1)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "ablation_delta_24h.png", dpi=180)
    plt.close(fig)

    # Plot 6: 2-Panel Calibration (80% coverage) + Verdict Confusion Matrix @ 24h
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4))
    ax = axes[0]
    cov_raw = [all_metrics["LightGBM v1.0 (raw)"][h]["coverage_80"] * 100 for h in horizons]
    cov_v12 = [all_metrics["LightGBM v1.2 (log1p)"][h]["coverage_80"] * 100 for h in horizons]
    cov_act = [all_metrics["LightGBM v1.3 (ensemble, active)"][h]["coverage_80"] * 100 for h in horizons]
    ax.plot(horizons, cov_raw, marker="o", lw=1.8, color="#94a3b8", label="v1.0 (raw)")
    ax.plot(horizons, cov_v12, marker="^", lw=1.8, color="#0284c7", label="v1.2 (log1p)")
    ax.plot(horizons, cov_act, marker="s", lw=2.4, color="#0f4c5c", label="v1.3 (ensemble, active)")
    ax.axhline(80, color="#16a34a", ls="--", lw=1.5, label="Ideal target (80%)")
    ax.set_xticks(horizons)
    ax.set_xticklabels([f"{h}h" for h in horizons])
    ax.set_ylim(50, 88)
    ax.set_ylabel("80% Interval Coverage (%)")
    ax.set_title("(a) Uncertainty Band Calibration on Test Set", fontweight="bold")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)

    ax = axes[1]
    sub24 = eval_df[eval_df["horizon_h"] == 24].dropna(subset=["target_pm25", "_lgb_act_q50"])
    cm = confusion_matrix(
        verdict_class_3(sub24["target_pm25"].to_numpy(float)),
        verdict_class_3(sub24["_lgb_act_q50"].to_numpy(float)),
        labels=[0, 1, 2],
        normalize="true",
    ) * 100.0
    im = ax.imshow(cm, cmap="Blues", vmin=0, vmax=100)
    names3 = ["Go\n(≤60)", "Light\n(61–120)", "Avoid\n(>120)"]
    ax.set_xticks([0, 1, 2]); ax.set_xticklabels(names3)
    ax.set_yticks([0, 1, 2]); ax.set_yticklabels(names3)
    ax.set_xlabel("Predicted Verdict"); ax.set_ylabel("Actual Verdict")
    ax.set_title("(b) 24h Verdict Confusion Matrix (% of Actual)", fontweight="bold")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, f"{cm[i, j]:.1f}%", ha="center", va="center",
                    color="white" if cm[i, j] > 55 else "#0f172a", fontsize=10, fontweight="bold")
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "calibration_and_confusion.png", dpi=180)
    plt.close(fig)

    # Plot 7: 2-Panel Error Breakdown (By Station & By IST Hour)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    sub24 = sub24.copy()
    sub24["abs_err"] = np.abs(sub24["target_pm25"] - sub24["_lgb_act_q50"])
    sub24["hour_ist"] = sub24["target_ts_utc"].dt.tz_convert("Asia/Kolkata").dt.hour

    st_mae = sub24.groupby("station_id")["abs_err"].mean().sort_index()
    axes[0].bar(st_mae.index, st_mae.values, color="#0f4c5c")
    axes[0].set_ylabel("MAE (µg/m³)")
    axes[0].set_title("(a) 24h Test MAE by Station (S1–S6)", fontweight="bold")
    for i, v in enumerate(st_mae.values):
        axes[0].text(i, v + 0.8, f"{v:.1f}", ha="center", fontsize=8.5, fontweight="bold")
    axes[0].grid(axis="y", alpha=0.3)

    hr_mae = sub24.groupby("hour_ist")["abs_err"].mean()
    axes[1].plot(hr_mae.index, hr_mae.values, marker="o", lw=2.2, color="#d97706")
    axes[1].axvspan(5, 19, color="#dcfce7", alpha=0.45, label="Practice window (5 AM–7 PM)")
    axes[1].set_xlabel("Hour of Day (IST)")
    axes[1].set_ylabel("MAE (µg/m³)")
    axes[1].set_xticks(range(0, 24, 3))
    axes[1].set_title("(b) 24h Test MAE by Hour of Day (IST)", fontweight="bold")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "error_breakdown.png", dpi=180)
    plt.close(fig)

    # Plot 8: NASA FIRMS Fire Hotspots vs Delhi-NCR Daily Mean PM2.5
    daily_pm = ds.assign(date_utc=ds["ts_utc"].dt.floor("D")).groupby("date_utc", as_index=False)["pm25"].mean()
    ff = fires.merge(daily_pm, on="date_utc", how="inner").sort_values("date_utc")
    fig, ax1 = plt.subplots(figsize=(10.5, 4.3))
    ax1.fill_between(ff["date_utc"], ff["fire_count"], color="#ef4444", alpha=0.32, label="Daily FIRMS fire hotspots")
    ax1.set_ylabel("Regional Fire Hotspots (Punjab/Haryana/Delhi)", color="#b91c1c")
    ax1.tick_params(axis="y", labelcolor="#b91c1c")
    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(ff["date_utc"], ff["pm25"].rolling(7, min_periods=1).mean(), color="#0f4c5c", lw=2.2, label="7-day avg Delhi-NCR PM2.5")
    ax2.set_ylabel("7-Day Avg PM2.5 (µg/m³)", color="#0f4c5c")
    ax2.tick_params(axis="y", labelcolor="#0f4c5c")
    ax1.set_title("Satellite Fire Hotspots (NASA FIRMS) vs Delhi-NCR PM2.5 (Feb 2025 – Dec 2026)", fontweight="bold")
    l1, lb1 = ax1.get_legend_handles_labels()
    l2, lb2 = ax2.get_legend_handles_labels()
    ax1.legend(l1 + l2, lb1 + lb2, loc="upper left", fontsize=8.5, frameon=True)
    ax1.grid(alpha=0.25)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "fires_vs_pm25.png", dpi=180)
    plt.close(fig)

    print("All 9 plots saved under reports/plots/:")
    for p in sorted(PLOTS_DIR.glob("*.png")):
        print(" -", p.name, f"({p.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
