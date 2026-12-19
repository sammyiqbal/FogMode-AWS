"""Evaluation metrics matching Section 7 of plan.md."""

from __future__ import annotations

import numpy as np
import pandas as pd


def cpcb_pm25_band(values: np.ndarray | pd.Series) -> np.ndarray:
    """Map PM2.5 (µg/m³) to CPCB band index 0..5.

    0: Good (0-30), 1: Satisfactory (31-60), 2: Moderate (61-90),
    3: Poor (91-120), 4: Very Poor (121-250), 5: Severe (>250).
    Note: Official CPCB bands are defined for 24h averages; hourly use is an approximation.
    """
    arr = np.asarray(values, dtype=float)
    bands = np.zeros(len(arr), dtype=int)
    bands = np.where(arr > 30, 1, bands)
    bands = np.where(arr > 60, 2, bands)
    bands = np.where(arr > 90, 3, bands)
    bands = np.where(arr > 120, 4, bands)
    bands = np.where(arr > 250, 5, bands)
    return bands


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, q: float) -> float:
    y = np.asarray(y_true, dtype=float)
    yhat = np.asarray(y_pred, dtype=float)
    diff = y - yhat
    return float(np.mean(np.maximum(q * diff, (q - 1.0) * diff)))


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float))))


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    err = np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float)
    return float(np.sqrt(np.mean(err ** 2)))


def category_accuracy(y_true: np.ndarray, y_pred: np.ndarray, tolerance: int = 0) -> float:
    bt = cpcb_pm25_band(y_true)
    bp = cpcb_pm25_band(y_pred)
    return float(np.mean(np.abs(bt - bp) <= tolerance))


def alert_precision_recall(y_true: np.ndarray, y_pred: np.ndarray, threshold: float = 120.0) -> tuple[float, float]:
    yt = np.asarray(y_true, dtype=float) > threshold
    yp = np.asarray(y_pred, dtype=float) > threshold
    tp = int(np.sum(yt & yp))
    fp = int(np.sum((~yt) & yp))
    fn = int(np.sum(yt & (~yp)))
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    return float(prec), float(rec)


def evaluate_predictions(
    df: pd.DataFrame,
    y_col: str = "target_pm25",
    q50_col: str = "pred_q50",
    q10_col: str | None = "pred_q10",
    q90_col: str | None = "pred_q90",
    persistence_mae_by_h: dict[int, float] | None = None,
    horizons: tuple[int, ...] = (6, 12, 24, 48),
) -> pd.DataFrame:
    """Compute complete evaluation table across specified horizons."""
    rows = []
    for h in horizons:
        sub = df[df["horizon_h"] == h].dropna(subset=[y_col, q50_col])
        if sub.empty:
            continue
        yt = sub[y_col].to_numpy(dtype=float)
        yp = sub[q50_col].to_numpy(dtype=float)
        m = mae(yt, yp)
        r = rmse(yt, yp)
        skill = (
            1.0 - m / persistence_mae_by_h[h]
            if persistence_mae_by_h and persistence_mae_by_h.get(h, 0.0) > 0
            else float("nan")
        )
        row = {
            "horizon_h": h,
            "n": len(sub),
            "mae": round(m, 2),
            "rmse": round(r, 2),
            "skill_vs_persist": round(skill, 3) if np.isfinite(skill) else None,
            "exact_band_acc": round(category_accuracy(yt, yp, tolerance=0), 3),
            "within_1_band_acc": round(category_accuracy(yt, yp, tolerance=1), 3),
        }
        if q10_col and q90_col and q10_col in sub.columns and q90_col in sub.columns:
            q10 = sub[q10_col].to_numpy(dtype=float)
            q90 = sub[q90_col].to_numpy(dtype=float)
            row["coverage_80"] = round(float(np.mean((yt >= q10) & (yt <= q90))), 3)
            row["pinball_avg"] = round(
                (pinball_loss(yt, q10, 0.1) + pinball_loss(yt, yp, 0.5) + pinball_loss(yt, q90, 0.9)) / 3.0,
                2,
            )
        if h in (12, 24):
            prec, rec = alert_precision_recall(yt, yp, threshold=120.0)
            row["alert_prec_120"] = round(prec, 3)
            row["alert_rec_120"] = round(rec, 3)
        rows.append(row)
    return pd.DataFrame(rows)


def error_breakdowns(df: pd.DataFrame, y_col: str = "target_pm25", q50_col: str = "pred_q50") -> dict[str, pd.DataFrame]:
    """Error breakdown by station, IST hour of day, and month on test set."""
    work = df.dropna(subset=[y_col, q50_col]).copy()
    work["abs_err"] = np.abs(work[y_col] - work[q50_col])
    work["ist_hour"] = pd.to_datetime(work["target_ts_utc"], utc=True).dt.tz_convert("Asia/Kolkata").dt.hour
    work["month"] = pd.to_datetime(work["target_ts_utc"], utc=True).dt.strftime("%Y-%m")
    return {
        "by_station": work.groupby("station_id", as_index=False)["abs_err"].mean().rename(columns={"abs_err": "mae"}),
        "by_hour_ist": work.groupby("ist_hour", as_index=False)["abs_err"].mean().rename(columns={"abs_err": "mae"}),
        "by_month": work.groupby("month", as_index=False)["abs_err"].mean().rename(columns={"abs_err": "mae"}),
    }
