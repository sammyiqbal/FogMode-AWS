"""Decision layer: fuse stations, score practice slots (05:00-19:00 IST), assign verdicts & reasons.

Implements Section 9 of plan.md (Section 7 of PDF):
- Slot score: S_slot = mean(q50) + 0.5 * (mean(q90) - mean(q50))
- Go: mean(q50) <= 60 AND max(q90) <= 90
- Light session: mean(q50) <= 120 (and not Go)
- Avoid: mean(q50) > 120
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from src.features.freshness import confidence_label, fuse_weighted_values


def sort_quantiles(q10: float, q50: float, q90: float) -> tuple[float, float, float]:
    """Prevent quantile crossing and clamp non-negative."""
    vals = sorted(max(0.0, float(v)) for v in (q10, q50, q90))
    return vals[0], vals[1], vals[2]


def assign_verdict(
    avg_q50: float,
    max_q90: float,
    go_max_q50: float = 60.0,
    go_max_peak_q90: float = 90.0,
    light_max_q50: float = 120.0,
) -> tuple[str, str]:
    """Return (verdict, message) strictly following thresholds.json."""
    if avg_q50 <= go_max_q50 and max_q90 <= go_max_peak_q90:
        return "Go", "Good to practise normally"
    if avg_q50 <= light_max_q50:
        return "Light session", "Keep it short and low-intensity; take breaks"
    return "Avoid", "Move indoors or shift to another day"


def fuse_ground_hourly(
    station_forecasts: dict[str, list[dict[str, Any]]],
    ground_stations: list[dict[str, Any]],
    station_ages_hours: dict[str, float],
    tau_hours: float = 3.0,
    lambda_km: float = 10.0,
) -> tuple[list[dict[str, Any]], float, list[dict[str, Any]], bool]:
    """Fuse nearby stations' 48h quantile forecasts into one ground forecast.

    Note: Averaging quantiles across stations is an approximation (documented in README).
    Returns (hourly_fused, confidence, station_weights_list, is_stale_fallback_needed).
    """
    ages = [station_ages_hours.get(s["station_id"], 999.0) for s in ground_stations]
    dists = [float(s["distance_km"]) for s in ground_stations]
    all_stale = all(a > 6.0 for a in ages)

    # Build timestamp union from available stations
    ts_set = sorted({row["ts_utc"] for sid in station_forecasts for row in station_forecasts[sid]})
    by_sid_ts = {
        sid: {row["ts_utc"]: row for row in rows}
        for sid, rows in station_forecasts.items()
    }

    fused_hourly: list[dict[str, Any]] = []
    last_weights: list[float] = [0.0] * len(ground_stations)
    conf = 0.0

    for ts in ts_set:
        q10_vals = [by_sid_ts.get(s["station_id"], {}).get(ts, {}).get("q10") for s in ground_stations]
        q50_vals = [by_sid_ts.get(s["station_id"], {}).get(ts, {}).get("q50") for s in ground_stations]
        q90_vals = [by_sid_ts.get(s["station_id"], {}).get(ts, {}).get("q90") for s in ground_stations]

        # When all stations are stale (>6h), still compute weights for diagnostics
        f10, c, w = fuse_weighted_values(q10_vals, ages, dists, tau_hours=tau_hours, lambda_km=lambda_km)
        f50, _, _ = fuse_weighted_values(q50_vals, ages, dists, tau_hours=tau_hours, lambda_km=lambda_km)
        f90, _, _ = fuse_weighted_values(q90_vals, ages, dists, tau_hours=tau_hours, lambda_km=lambda_km)

        if f50 is None or f10 is None or f90 is None:
            continue
        f10, f50, f90 = sort_quantiles(f10, f50, f90)
        last_weights = w
        conf = c
        sample_row = next(
            (by_sid_ts[s["station_id"]][ts] for s in ground_stations if ts in by_sid_ts.get(s["station_id"], {})),
            {},
        )
        fused_hourly.append(
            {
                "ts_utc": ts,
                "q10": round(f10, 1),
                "q50": round(f50, 1),
                "q90": round(f90, 1),
                "wind_speed_10m": sample_row.get("wind_speed_10m"),
                "boundary_layer_height": sample_row.get("boundary_layer_height"),
                "fire_count_1d": sample_row.get("fire_count_1d"),
            }
        )

    station_details = []
    for s, age_h, wt in zip(ground_stations, ages, last_weights):
        station_details.append(
            {
                "station_id": s["station_id"],
                "distance_km": round(float(s["distance_km"]), 2),
                "age_minutes": None if not math.isfinite(age_h) or age_h >= 900 else int(round(age_h * 60)),
                "weight": round(float(wt), 3),
                "stale": age_h > 6.0,
            }
        )
    station_details.sort(key=lambda x: x["weight"], reverse=True)
    return fused_hourly, round(float(conf), 3), station_details, all_stale


def _build_reason(best: dict[str, Any], worst: dict[str, Any] | None, conf: float, stations: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    if worst and best is not worst:
        bw = best.get("wind_speed_10m")
        ww = worst.get("wind_speed_10m")
        if bw is not None and ww is not None and bw - ww >= 2.0:
            parts.append(f"wind picks up ({bw:.0f} vs {ww:.0f} km/h)")
        bp = best.get("boundary_layer_height")
        wp = worst.get("boundary_layer_height")
        if bp is not None and wp is not None and bp - wp >= 200.0:
            parts.append("the mixing layer deepens")
        if not parts:
            parts.append(
                f"expected PM2.5 is lower ({best['pm25']['q50']:.0f} vs {worst['pm25']['q50']:.0f} µg/m³ in the worst slot)"
            )
        reason = f"Best window: {' and '.join(parts)}, so smog thins out."
    else:
        reason = f"Expected median PM2.5 is {best['pm25']['q50']:.0f} µg/m³ across this window."

    if conf < 0.4 and stations:
        nearest = min(stations, key=lambda s: s["distance_km"])
        age_txt = f"{nearest['age_minutes'] // 60} hours old" if nearest.get("age_minutes") else "unavailable"
        reason += f" Low confidence: nearest reading is {age_txt} and {nearest['distance_km']:.1f} km away."
    return reason


def rank_practice_slots(
    hourly_ist: list[dict[str, Any]],
    duration_hours: int = 2,
    start_hour_ist: int = 5,
    end_hour_ist: int = 19,
    uncertainty_penalty: float = 0.5,
    confidence: float = 0.0,
    stations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Score and rank every contiguous candidate slot starting in [05:00, 19:00] IST."""
    from datetime import datetime, timedelta

    parsed = []
    for row in hourly_ist:
        dt = datetime.fromisoformat(row["ts"])
        parsed.append((dt, row))
    parsed.sort(key=lambda x: x[0])

    candidates: list[dict[str, Any]] = []
    n = len(parsed)
    for i in range(n - duration_hours + 1):
        window = parsed[i : i + duration_hours]
        start_dt = window[0][0]
        end_dt = window[-1][0] + timedelta(hours=1)
        if not (start_hour_ist <= start_dt.hour <= end_hour_ist):
            continue
        # Ensure window hours are contiguous (1h apart)
        if any((window[k + 1][0] - window[k][0]).total_seconds() != 3600 for k in range(len(window) - 1)):
            continue
        avg_q10 = sum(float(r["q10"]) for _, r in window) / duration_hours
        avg_q50 = sum(float(r["q50"]) for _, r in window) / duration_hours
        avg_q90 = sum(float(r["q90"]) for _, r in window) / duration_hours
        peak_q90 = max(float(r["q90"]) for _, r in window)
        score = avg_q50 + uncertainty_penalty * (avg_q90 - avg_q50)
        verdict, message = assign_verdict(avg_q50, peak_q90)

        wvals = [float(r["wind_speed_10m"]) for _, r in window if r.get("wind_speed_10m") is not None]
        pvals = [float(r["boundary_layer_height"]) for _, r in window if r.get("boundary_layer_height") is not None]
        candidates.append(
            {
                "start": start_dt.isoformat(),
                "end": end_dt.isoformat(),
                "score": round(score, 2),
                "verdict": verdict,
                "message": message,
                "pm25": {
                    "q10": round(avg_q10, 1),
                    "q50": round(avg_q50, 1),
                    "q90": round(avg_q90, 1),
                },
                "peak_q90": round(peak_q90, 1),
                "confidence": round(confidence, 3),
                "confidence_label": confidence_label(confidence),
                "wind_speed_10m": sum(wvals) / len(wvals) if wvals else None,
                "boundary_layer_height": sum(pvals) / len(pvals) if pvals else None,
            }
        )

    if not candidates:
        return {"best_slot": None, "other_slots": [], "all_avoid": True}

    candidates.sort(key=lambda c: c["score"])
    best = candidates[0]
    worst = candidates[-1]
    all_avoid = all(c["verdict"] == "Avoid" for c in candidates)
    best["reason"] = _build_reason(best, worst, confidence, stations or [])
    if all_avoid:
        best["reason"] = "Every slot is Avoid today — this is the least bad window; consider an indoor session. " + best["reason"]

    others = candidates[1:3]
    for o in others:
        o["reason"] = o["message"]
        o.pop("wind_speed_10m", None)
        o.pop("boundary_layer_height", None)
    best.pop("wind_speed_10m", None)
    best.pop("boundary_layer_height", None)

    return {"best_slot": best, "other_slots": others, "all_avoid": all_avoid}


def prefer_tied_grounds(grounds_summary: list[dict[str, Any]], tie_ug_m3: float = 5.0) -> list[dict[str, Any]]:
    """Order ground best slots; when two tie within 5 µg/m³, prefer higher confidence."""
    if not grounds_summary:
        return []
    ordered = sorted(grounds_summary, key=lambda g: g["q50"])
    best_q50 = ordered[0]["q50"]
    tied = [g for g in ordered if abs(g["q50"] - best_q50) <= tie_ug_m3]
    rest = [g for g in ordered if abs(g["q50"] - best_q50) > tie_ug_m3]
    tied.sort(key=lambda g: (-g["confidence"], g["q50"]))
    for t in tied:
        t["is_tied"] = len(tied) > 1
    for r in rest:
        r["is_tied"] = False
    return tied + rest
