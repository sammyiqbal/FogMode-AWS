"""Phase 5: LightGBM quantile trainer (runs identically locally AND in SageMaker script mode).

Saves:
- model_q10.txt, model_q50.txt, model_q90.txt
- feature_columns.json (enforces exact column names and ordering at inference)
- metrics.json (validation pinball, MAE, 80% coverage, best iterations)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd


def _pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, q: float) -> float:
    diff = y_true - y_pred
    return float(np.mean(np.maximum(q * diff, (q - 1.0) * diff)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quantiles", type=str, default="0.1,0.5,0.9")
    parser.add_argument("--num_leaves", type=int, default=47)
    parser.add_argument("--learning_rate", type=float, default=0.05)
    parser.add_argument("--n_estimators", type=int, default=1500)
    parser.add_argument("--min_child_samples", type=int, default=80)
    parser.add_argument("--reg_alpha", type=float, default=1.0)
    parser.add_argument("--reg_lambda", type=float, default=5.0)
    parser.add_argument("--log_target", action="store_true", default=True)
    parser.add_argument("--train", type=str, default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    parser.add_argument("--val", type=str, default=os.environ.get("SM_CHANNEL_VAL", "/opt/ml/input/data/val"))
    parser.add_argument("--model_dir", type=str, default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    args = parser.parse_args()

    train_df = pd.read_parquet(args.train)
    val_df = pd.read_parquet(args.val)

    meta_cols = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}
    feature_cols = [c for c in train_df.columns if c not in meta_cols]

    X_train = train_df[feature_cols]
    y_train_raw = np.clip(train_df["target_pm25"].to_numpy(dtype=float), 0.0, None)
    X_val = val_df[feature_cols]
    y_val = np.clip(val_df["target_pm25"].to_numpy(dtype=float), 0.0, None)

    y_train_fit = np.log1p(y_train_raw) if args.log_target else y_train_raw
    y_val_fit = np.log1p(y_val) if args.log_target else y_val

    out_dir = Path(args.model_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    quantiles = [float(q) for q in args.quantiles.split(",")]

    metrics: dict = {
        "n_train": int(len(train_df)),
        "n_val": int(len(val_df)),
        "n_features": int(len(feature_cols)),
        "target_transform": "log1p" if args.log_target else "none",
        "quantiles": {},
    }
    val_preds: dict[str, np.ndarray] = {}

    for q in quantiles:
        print(f"Training LightGBM quantile={q} (log1p={args.log_target}) on {len(X_train):,} rows, {len(feature_cols)} features...")
        model = lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            num_leaves=args.num_leaves,
            learning_rate=args.learning_rate,
            n_estimators=args.n_estimators,
            min_child_samples=args.min_child_samples,
            reg_alpha=args.reg_alpha,
            reg_lambda=args.reg_lambda,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        )
        model.fit(
            X_train,
            y_train_fit,
            eval_set=[(X_val, y_val_fit)],
            eval_metric="quantile",
            callbacks=[lgb.early_stopping(stopping_rounds=80, verbose=False)],
        )
        tag = f"q{int(round(q * 100))}"
        model.booster_.save_model(str(out_dir / f"model_{tag}.txt"))
        raw_pred = model.predict(X_val)
        preds = np.clip(np.expm1(raw_pred) if args.log_target else raw_pred, 0.0, None)
        val_preds[tag] = preds
        metrics["quantiles"][tag] = {
            "pinball": round(_pinball_loss(y_val, preds, q), 4),
            "mae": round(float(np.mean(np.abs(y_val - preds))), 4),
            "best_iteration": int(model.best_iteration_),
        }

    if {"q10", "q50", "q90"}.issubset(val_preds.keys()):
        stacked = np.sort(np.vstack([val_preds["q10"], val_preds["q50"], val_preds["q90"]]), axis=0)
        q10, q50, q90 = stacked[0], stacked[1], stacked[2]
        metrics["val_coverage_80"] = round(float(np.mean((y_val >= q10) & (y_val <= q90))), 4)
        metrics["val_mae_q50"] = round(float(np.mean(np.abs(y_val - q50))), 4)
        metrics["val_pinball_avg"] = round(
            (_pinball_loss(y_val, q10, 0.1) + _pinball_loss(y_val, q50, 0.5) + _pinball_loss(y_val, q90, 0.9)) / 3.0,
            4,
        )

    (out_dir / "feature_columns.json").write_text(json.dumps(feature_cols, indent=2))
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print("TRAINING COMPLETE:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
