"""Phases 5 & 6: Prepare strict time-split parquets, train LightGBM + Ridge, run feature ablations, evaluate ONCE on test.

Also uploads clean/train/train.parquet and clean/val/val.parquet to S3 so SageMaker can train on them.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import boto3
import lightgbm as lgb
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.features.build_features import (
    TRAIN_HORIZONS,
    build_stacked_dataset,
    compute_base_station_features,
)
from src.training.evaluate import error_breakdowns, evaluate_predictions, pinball_loss

EVAL_HORIZONS = (6, 12, 24, 48)
META_COLS = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}


def split_by_time(stacked: pd.DataFrame, date_window: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Strict chronological split ensuring target_ts_utc NEVER crosses split boundaries."""
    train_end = pd.Timestamp(date_window["train_end_utc"], tz="UTC")
    val_start = pd.Timestamp(date_window["val_start_utc"], tz="UTC")
    val_end = pd.Timestamp(date_window["val_end_utc"], tz="UTC")
    test_start = pd.Timestamp(date_window["test_start_utc"], tz="UTC")
    test_end = pd.Timestamp(date_window["test_end_utc"], tz="UTC")

    train = stacked[(stacked["ts_utc"] <= train_end) & (stacked["target_ts_utc"] <= train_end)].copy()
    val = stacked[(stacked["ts_utc"] >= val_start) & (stacked["target_ts_utc"] <= val_end)].copy()
    test = stacked[(stacked["ts_utc"] >= test_start) & (stacked["target_ts_utc"] <= test_end)].copy()
    return train, val, test


def fit_predict_lgbm_quantiles(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    save_dir: Path | None = None,
    num_leaves: int = 63,
    learning_rate: float = 0.05,
) -> tuple[pd.DataFrame, dict]:
    feature_cols = [c for c in train_df.columns if c not in META_COLS]
    X_tr, y_tr = train_df[feature_cols], train_df["target_pm25"].to_numpy(dtype=float)
    X_va, y_va = val_df[feature_cols], val_df["target_pm25"].to_numpy(dtype=float)
    X_te = test_df[feature_cols]

    preds_val: dict[str, np.ndarray] = {}
    preds_test: dict[str, np.ndarray] = {}
    info: dict = {"n_features": len(feature_cols), "quantiles": {}}

    if save_dir:
        save_dir.mkdir(parents=True, exist_ok=True)

    for q in (0.1, 0.5, 0.9):
        model = lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            num_leaves=num_leaves,
            learning_rate=learning_rate,
            n_estimators=1500,
            min_child_samples=40,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        )
        model.fit(
            X_tr,
            y_tr,
            eval_set=[(X_va, y_va)],
            eval_metric="quantile",
            callbacks=[lgb.early_stopping(stopping_rounds=80, verbose=False)],
        )
        tag = f"q{int(round(q * 100))}"
        pv = np.clip(model.predict(X_va), 0.0, None)
        pt = np.clip(model.predict(X_te), 0.0, None)
        preds_val[tag] = pv
        preds_test[tag] = pt
        info["quantiles"][tag] = {
            "val_pinball": round(pinball_loss(y_va, pv, q), 3),
            "best_iteration": int(model.best_iteration_),
        }
        if save_dir:
            model.booster_.save_model(str(save_dir / f"model_{tag}.txt"))

    # Enforce non-crossing quantiles
    val_sorted = np.sort(np.vstack([preds_val["q10"], preds_val["q50"], preds_val["q90"]]), axis=0)
    test_sorted = np.sort(np.vstack([preds_test["q10"], preds_test["q50"], preds_test["q90"]]), axis=0)

    out_test = test_df[["station_id", "ts_utc", "target_ts_utc", "horizon_h", "target_pm25"]].copy()
    out_test["pred_q10"] = test_sorted[0]
    out_test["pred_q50"] = test_sorted[1]
    out_test["pred_q90"] = test_sorted[2]

    info["val_coverage_80"] = round(float(np.mean((y_va >= val_sorted[0]) & (y_va <= val_sorted[2]))), 4)
    info["val_mae_q50"] = round(float(np.mean(np.abs(y_va - val_sorted[1]))), 3)

    if save_dir:
        (save_dir / "feature_columns.json").write_text(json.dumps(feature_cols, indent=2))
        (save_dir / "metrics.json").write_text(json.dumps(info, indent=2))

    return out_test, info


def fit_predict_ridge(train_df: pd.DataFrame, test_df: pd.DataFrame) -> pd.DataFrame:
    feature_cols = [c for c in train_df.columns if c not in META_COLS]
    X_tr = train_df[feature_cols].replace([np.inf, -np.inf], np.nan)
    y_tr = train_df["target_pm25"].to_numpy(dtype=float)
    X_te = test_df[feature_cols].replace([np.inf, -np.inf], np.nan)

    # Fit imputer & scaler STRICTLY on training set only!
    pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
        ("ridge", Ridge(alpha=10.0)),
    ])
    pipe.fit(X_tr, y_tr)
    pred = np.clip(pipe.predict(X_te), 0.0, None)
    out = test_df[["station_id", "ts_utc", "target_ts_utc", "horizon_h", "target_pm25"]].copy()
    out["pred_q50"] = pred
    return out


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-s3", action="store_true")
    parser.add_argument("--skip-ablation", action="store_true")
    args = parser.parse_args()

    cfg = json.loads(Path("config/stations.json").read_text())
    stations_meta = cfg["stations"]
    dw = cfg["date_window"]

    ds = pd.read_parquet("data/clean/dataset.parquet")
    wf = pd.read_parquet("data/clean/weather_forecast.parquet")

    print("1. Computing base zero-leakage station features...")
    base_full = compute_base_station_features(
        ds, stations_meta=stations_meta, include_neighbours=True, include_freshness=True
    )
    print(f"   Base features shape: {base_full.shape}")

    print("2. Building stacked supervised dataset (every 3rd horizon: 3, 6, ..., 48)...")
    stacked_full = build_stacked_dataset(base_full, wf, horizons=TRAIN_HORIZONS, include_target=True)
    train_df, val_df, test_df = split_by_time(stacked_full, dw)
    print(f"   Split rows — train: {len(train_df):,}, val: {len(val_df):,}, test: {len(test_df):,}")

    # Save train/val/test parquets for SageMaker & reproducibility
    for name, df_part in [("train", train_df), ("val", val_df), ("test", test_df)]:
        d = Path(f"data/clean/{name}")
        d.mkdir(parents=True, exist_ok=True)
        df_part.to_parquet(d / f"{name}.parquet", index=False)

    if not args.skip_s3:
        bucket = os.environ["S3_BUCKET"]
        region = os.environ.get("AWS_REGION", "ap-south-1")
        s3 = boto3.client("s3", region_name=region)
        for name in ("train", "val", "test"):
            s3.upload_file(f"data/clean/{name}/{name}.parquet", bucket, f"clean/{name}/{name}.parquet")
        print(f"   Uploaded clean/train, clean/val, clean/test parquets to s3://{bucket}/")

    persist_mae_path = Path("reports/persist_mae.json")
    persist_mae = (
        {int(k): float(v) for k, v in json.loads(persist_mae_path.read_text()).items()}
        if persist_mae_path.exists()
        else None
    )

    # 3. Main LightGBM quantile model (save under models/<date>/)
    today_tag = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    model_dir = Path(f"models/{today_tag}")
    print("3. Training main LightGBM quantile models (q10, q50, q90)...")
    lgb_test_preds, lgb_info = fit_predict_lgbm_quantiles(train_df, val_df, test_df, save_dir=model_dir)
    lgb_tbl = evaluate_predictions(lgb_test_preds, persistence_mae_by_h=persist_mae, horizons=EVAL_HORIZONS)
    print("\nLightGBM Test Metrics:")
    print(lgb_tbl.to_string(index=False))

    # Save test breakdowns
    bds = error_breakdowns(lgb_test_preds)
    lgb_test_preds.to_parquet("data/clean/lgb_test_preds.parquet", index=False)

    # 4. Ridge regression baseline check (same features!)
    print("\n4. Training Ridge regression comparison (same engineered features)...")
    ridge_preds = fit_predict_ridge(train_df, test_df)
    ridge_tbl = evaluate_predictions(
        ridge_preds, q10_col=None, q90_col=None, persistence_mae_by_h=persist_mae, horizons=EVAL_HORIZONS
    )
    print(ridge_tbl.to_string(index=False))

    # Write results.md (combining baselines if present + LightGBM + Ridge)
    res_lines = [
        "# Model Comparison Results (Held-Out Test Winter)",
        "",
        f"- **Model version:** `{today_tag}`",
        f"- **Train rows:** `{len(train_df):,}` | **Val rows:** `{len(val_df):,}` | **Test rows:** `{len(test_df):,}`",
        f"- **Features:** `{lgb_info['n_features']}` | **Val 80% coverage:** `{lgb_info['val_coverage_80']*100:.1f}%`",
        "",
        "> *Note:* CPCB AQI bands are officially defined for 24-hour averages; hourly band accuracy is an approximation.",
        "",
        "## Test Set Performance by Horizon",
        "",
        "| Model | Horizon (h) | N | MAE (µg/m³) | RMSE (µg/m³) | Skill vs Persist | Exact Band | Within 1 Band | 80% Coverage | Pinball Avg | Alert Prec (>120) | Alert Rec (>120) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model_name, tbl in [("LightGBM (quantile)", lgb_tbl), ("Ridge Regression", ridge_tbl)]:
        for _, r in tbl.iterrows():
            cov = f"{r['coverage_80']*100:.1f}%" if "coverage_80" in r and pd.notna(r["coverage_80"]) else "—"
            pb = f"{r['pinball_avg']:.2f}" if "pinball_avg" in r and pd.notna(r["pinball_avg"]) else "—"
            prec = f"{r['alert_prec_120']:.3f}" if "alert_prec_120" in r and pd.notna(r["alert_prec_120"]) else "—"
            rec = f"{r['alert_rec_120']:.3f}" if "alert_rec_120" in r and pd.notna(r["alert_rec_120"]) else "—"
            sk = f"{r['skill_vs_persist']:.3f}" if pd.notna(r["skill_vs_persist"]) else "—"
            res_lines.append(
                f"| **{model_name}** | {int(r['horizon_h'])} | {int(r['n']):,} | {r['mae']:.2f} | {r['rmse']:.2f} | "
                f"{sk} | {r['exact_band_acc']:.3f} | {r['within_1_band_acc']:.3f} | {cov} | {pb} | {prec} | {rec} |"
            )

    res_lines.extend(["", "## LightGBM Error Breakdown — By Station", "", "| Station | MAE (µg/m³) |", "|---|---:|"])
    for _, r in bds["by_station"].iterrows():
        res_lines.append(f"| `{r['station_id']}` | {r['mae']:.2f} |")
    res_lines.extend(["", "## LightGBM Error Breakdown — By Month", "", "| Month | MAE (µg/m³) |", "|---|---:|"])
    for _, r in bds["by_month"].iterrows():
        res_lines.append(f"| `{r['month']}` | {r['mae']:.2f} |")

    Path("reports/results.md").write_text("\n".join(res_lines) + "\n")
    print("\nSaved reports/results.md")

    # 5. Phase 6: Feature-group ablation study
    if not args.skip_ablation:
        print("\n5. Running feature-group ablation study...")
        ablation_configs = [
            ("Full model", dict(include_weather=True, include_fires=True, include_neighbours=True, include_cams=True, include_freshness=True)),
            ("No weather", dict(include_weather=False, include_fires=True, include_neighbours=True, include_cams=True, include_freshness=True)),
            ("No fires", dict(include_weather=True, include_fires=False, include_neighbours=True, include_cams=True, include_freshness=True)),
            ("No neighbours", dict(include_weather=True, include_fires=True, include_neighbours=False, include_cams=True, include_freshness=True)),
            ("No CAMS", dict(include_weather=True, include_fires=True, include_neighbours=True, include_cams=False, include_freshness=True)),
            ("No freshness/quality", dict(include_weather=True, include_fires=True, include_neighbours=True, include_cams=True, include_freshness=False)),
        ]
        ab_rows = []
        full_mae_24 = None
        for label, flags in ablation_configs:
            b_ab = compute_base_station_features(
                ds,
                stations_meta=stations_meta,
                include_neighbours=flags["include_neighbours"],
                include_freshness=flags["include_freshness"],
            )
            st_ab = build_stacked_dataset(b_ab, wf, horizons=TRAIN_HORIZONS, include_target=True, **flags)
            tr_ab, va_ab, te_ab = split_by_time(st_ab, dw)
            preds_ab, info_ab = fit_predict_lgbm_quantiles(tr_ab, va_ab, te_ab, save_dir=None)
            tbl_ab = evaluate_predictions(preds_ab, persistence_mae_by_h=persist_mae, horizons=EVAL_HORIZONS)
            by_h = {int(r["horizon_h"]): r for _, r in tbl_ab.iterrows()}
            mae_24 = float(by_h[24]["mae"]) if 24 in by_h else float("nan")
            if full_mae_24 is None:
                full_mae_24 = mae_24
            ab_rows.append(
                {
                    "Variant": label,
                    "Features": info_ab["n_features"],
                    "MAE_6h": round(float(by_h[6]["mae"]), 2),
                    "MAE_12h": round(float(by_h[12]["mae"]), 2),
                    "MAE_24h": round(mae_24, 2),
                    "MAE_48h": round(float(by_h[48]["mae"]), 2),
                    "Delta_24h": round(mae_24 - full_mae_24, 2),
                    "Cov_80_24h": round(float(by_h[24]["coverage_80"]) * 100.0, 1),
                }
            )
            print(f"   {label:<22} MAE@24h={mae_24:.2f} (Δ={mae_24 - full_mae_24:+.2f}) cov80={ab_rows[-1]['Cov_80_24h']:.1f}%")

        ab_lines = [
            "# Phase 6 — Feature-Group Ablation Study (Held-Out Test Winter)",
            "",
            "Positive `Δ MAE @ 24h` means removing that feature group **hurt** accuracy (larger error).",
            "",
            "| Variant | # Features | MAE @ 6h | MAE @ 12h | MAE @ 24h | MAE @ 48h | Δ MAE @ 24h | 80% Cov @ 24h |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for r in ab_rows:
            ab_lines.append(
                f"| **{r['Variant']}** | {r['Features']} | {r['MAE_6h']:.2f} | {r['MAE_12h']:.2f} | "
                f"{r['MAE_24h']:.2f} | {r['MAE_48h']:.2f} | {r['Delta_24h']:+.2f} | {r['Cov_80_24h']:.1f}% |"
            )
        Path("reports/ablation.md").write_text("\n".join(ab_lines) + "\n")
        print("Saved reports/ablation.md")


if __name__ == "__main__":
    main()
