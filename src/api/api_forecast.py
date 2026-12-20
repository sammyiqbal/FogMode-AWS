"""AWS Lambda handler: GET /forecast, GET /stations, GET /health (API Gateway HTTP API).

Supports BOTH:
1. Dynamic any-location fusion: GET /forecast?lat=<LAT>&lon=<LON>&name=<NAME>&hours=1|2|3&day=today|tomorrow
   Finds the nearest 2 trained stations from all 6 stations in caw_stations (S1-S6),
   reads live forecasts (caw_forecasts) & reading ages (caw_readings), fuses using
   w_i = exp(-age_h / 3) * exp(-dist_km / 10), and dynamically scores 05:00-19:00 IST slots.
2. Precomputed ground lookup: GET /forecast?ground=A|B|C&hours=1|2|3&day=today|tomorrow
"""

from __future__ import annotations

import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

IST = timezone(timedelta(hours=5, minutes=30))
EARTH_RADIUS_KM = 6371.0088

MODEL_VERSION_MAP = {
    "2026-12-19": "v1.0.0",
    "2026-12-20": "v1.2.0",
    "v1.3.0": "v1.3.0",
}


def _display_version(raw: str) -> str:
    return MODEL_VERSION_MAP.get(str(raw), str(raw) if str(raw).startswith("v") else "v1.3.0")


MODEL_PROOF = {
    "test_window": "Oct–Dec 2026 (held-out winter, 157,692 stacked rows)",
    "baseline_note": "LightGBM v1.3.0 (3-way ensemble) cuts MAE by 47.4% vs Persistence at 12h and 34.4% vs CAMS at 24h (R²=0.625, AUC=0.908, Cov80=75.1%).",
    "rows": [
        {"model": "Persistence", "h6": 56.10, "h12": 69.48, "h24": 45.65, "h48": 56.34, "recall24": 0.763, "cov24": None},
        {"model": "Same hour yesterday", "h6": 45.38, "h12": 45.50, "h24": 45.65, "h48": 56.34, "recall24": 0.763, "cov24": None},
        {"model": "CAMS forecast", "h6": 56.77, "h12": 56.89, "h24": 57.05, "h48": 57.31, "recall24": 0.451, "cov24": None},
        {"model": "Ridge Regression", "h6": 43.97, "h12": 45.05, "h24": 45.97, "h48": 48.95, "recall24": 0.862, "cov24": None},
        {"model": "LightGBM v1.0.0 (raw)", "h6": 42.29, "h12": 43.65, "h24": 45.58, "h48": 48.33, "recall24": 0.840, "cov24": 61.5},
        {"model": "LightGBM v1.2.0 (log1p)", "h6": 41.88, "h12": 43.40, "h24": 45.13, "h48": 48.03, "recall24": 0.810, "cov24": 69.6},
        {"model": "LightGBM v1.3.0 (ensemble, active)", "h6": 35.47, "h12": 36.54, "h24": 37.45, "h48": 42.06, "recall24": 0.787, "cov24": 75.1},
    ],
}


def _decimal_to_native(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        f = float(obj)
        return int(f) if f.is_integer() else f
    if isinstance(obj, dict):
        return {k: _decimal_to_native(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decimal_to_native(v) for v in obj]
    return obj


def _response(status: int, body: dict[str, Any], cors_origin: str = "*") -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": cors_origin,
            "Access-Control-Allow-Methods": "GET,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        },
        "body": json.dumps(body),
    }


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return EARTH_RADIUS_KM * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _station_weight(age_hours: float, dist_km: float, tau: float = 3.0, lam: float = 10.0) -> float:
    if not (math.isfinite(age_hours) and math.isfinite(dist_km)):
        return 0.0
    return math.exp(-max(0.0, age_hours) / tau) * math.exp(-max(0.0, dist_km) / lam)


def _verdict(avg_q50: float, peak_q90: float) -> tuple[str, str]:
    if avg_q50 <= 60.0 and peak_q90 <= 90.0:
        return "Go", "Good to practise normally"
    if avg_q50 <= 120.0:
        return "Light session", "Keep it short and low-intensity; take breaks"
    return "Avoid", "Move indoors or shift to another day"


def _conf_label(score: float) -> str:
    if score >= 0.7:
        return "High"
    if score >= 0.4:
        return "Medium"
    return "Low"


def _score_slots(
    hourly: list[dict[str, Any]],
    duration: int,
    target_date: Any | None,
    confidence: float,
    stations: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    parsed = sorted(
        [(datetime.fromisoformat(r["ts"]).astimezone(IST), r) for r in hourly],
        key=lambda x: x[0],
    )
    candidates: list[dict[str, Any]] = []
    for i in range(len(parsed) - duration + 1):
        win = parsed[i : i + duration]
        start_dt = win[0][0]
        end_dt = win[-1][0] + timedelta(hours=1)
        if not (5 <= start_dt.hour <= 19):
            continue
        if target_date is not None and start_dt.date() != target_date:
            continue
        if any((win[k + 1][0] - win[k][0]).total_seconds() != 3600 for k in range(len(win) - 1)):
            continue
        q10 = sum(float(r["q10"]) for _, r in win) / duration
        q50 = sum(float(r["q50"]) for _, r in win) / duration
        q90 = sum(float(r["q90"]) for _, r in win) / duration
        peak90 = max(float(r["q90"]) for _, r in win)
        score = q50 + 0.5 * (q90 - q50)
        v, msg = _verdict(q50, peak90)
        candidates.append(
            {
                "start": start_dt.isoformat(),
                "end": end_dt.isoformat(),
                "score": round(score, 2),
                "verdict": v,
                "message": msg,
                "pm25": {"q10": round(q10, 1), "q50": round(q50, 1), "q90": round(q90, 1)},
                "peak_q90": round(peak90, 1),
                "confidence": round(confidence, 3),
                "confidence_label": _conf_label(confidence),
            }
        )

    if not candidates:
        return None, [], True

    candidates.sort(key=lambda c: c["score"])
    best = candidates[0]
    worst = candidates[-1]
    all_avoid = all(c["verdict"] == "Avoid" for c in candidates)
    reason = f"Expected PM2.5 is lower ({best['pm25']['q50']:.0f} vs {worst['pm25']['q50']:.0f} µg/m³ in the worst slot), so smog thins out."
    if all_avoid:
        reason = "Every slot is Avoid — this is the least bad window; consider an indoor session. " + reason
    if confidence < 0.4 and stations:
        nearest = min(stations, key=lambda s: float(s.get("distance_km", 999)))
        age_m = nearest.get("age_minutes")
        age_txt = f"{round(float(age_m) / 60, 1)} hours old" if age_m is not None else "unavailable"
        reason += f" Low confidence: nearest reading is {age_txt} and {float(nearest['distance_km']):.1f} km away."
    best["reason"] = reason
    others = candidates[1:3]
    for o in others:
        o["reason"] = o["message"]
    return best, others, all_avoid


def _fetch_cams_global_forecast(
    lat: float,
    lon: float,
    name: str,
    hours: int,
    day: str,
) -> dict[str, Any]:
    """Live fallback for locations > 45 km outside the trained Delhi-NCR 6-station network.

    Uses Open-Meteo's free CAMS global PM2.5 forecast (~45 km grid) via stdlib urllib.
    Clearly labelled `source: 'cams_global'` with ±20% guide band (NOT LightGBM quantiles).
    """
    now_utc = datetime.now(timezone.utc)
    qs = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "hourly": "pm2_5",
            "forecast_days": 3,
            "timezone": "UTC",
        }
    )
    url = f"https://air-quality-api.open-meteo.com/v1/air-quality?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "ClearAirWindow/1.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    hourly_raw = payload.get("hourly") or {}
    times = hourly_raw.get("time") or []
    vals = hourly_raw.get("pm2_5") or []
    hourly_ist: list[dict[str, Any]] = []
    for t_str, v in zip(times, vals):
        if v is None:
            continue
        ts_utc = datetime.fromisoformat(t_str.replace("Z", "+00:00"))
        if ts_utc.tzinfo is None:
            ts_utc = ts_utc.replace(tzinfo=timezone.utc)
        # Keep future 48 hours from roughly now
        if ts_utc < now_utc - timedelta(hours=1):
            continue
        pm = max(0.0, float(v))
        ts_ist = ts_utc.astimezone(IST).isoformat()
        hourly_ist.append(
            {
                "ts": ts_ist,
                "q10": round(pm * 0.8, 1),
                "q50": round(pm, 1),
                "q90": round(pm * 1.2, 1),
            }
        )
        if len(hourly_ist) >= 48:
            break

    station_details = [
        {
            "station_id": "CAMS",
            "name": "CAMS Global Model (~45 km grid, Open-Meteo)",
            "distance_km": 0.0,
            "age_minutes": 0,
            "weight": 1.0,
            "stale": False,
        }
    ]
    conf = 0.55  # honest Medium trust: global grid without local station calibration

    avail_dates = sorted({datetime.fromisoformat(r["ts"]).astimezone(IST).date() for r in hourly_ist})
    now_ist_date = datetime.now(IST).date()
    today_date = now_ist_date if now_ist_date in avail_dates else (avail_dates[0] if avail_dates else None)
    tomorrow_date = (today_date + timedelta(days=1)) if today_date else None
    target_date = tomorrow_date if (day == "tomorrow" and tomorrow_date in avail_dates) else today_date

    best, others, all_avoid = _score_slots(hourly_ist, hours, target_date, conf, station_details)
    if best is None:
        best, others, all_avoid = _score_slots(hourly_ist, hours, None, conf, station_details)
    if best:
        best["reason"] = (
            best.get("reason", "")
            + " Note: Outside our trained Delhi-NCR region — using live CAMS global forecast (~45 km grid) with a ±20% guide band."
        )

    return {
        "ground_id": "GLOBAL",
        "ground_name": name,
        "lat": lat,
        "lon": lon,
        "issued_at": now_utc.isoformat(),
        "model_version": "CAMS-global-v1.0",
        "trained_on": None,
        "source": "cams_global",
        "is_global_fallback": True,
        "stale": False,
        "best_slot": best,
        "other_slots": others,
        "all_avoid": all_avoid,
        "hourly": hourly_ist,
        "stations": station_details,
        "requested_hours": hours,
        "requested_day": day,
        "baseline_note": MODEL_PROOF["baseline_note"],
        "model_proof": MODEL_PROOF,
    }


def _fuse_for_coords(
    lat: float,
    lon: float,
    name: str,
    hours: int,
    day: str,
    stations_all: list[dict[str, Any]],
    ddb: Any,
) -> dict[str, Any] | None:
    """Dynamically fuse nearest 2 trained Delhi-NCR stations (<=45 km), else live CAMS global fallback."""
    ranked_st = sorted(
        [
            {**s, "distance_km": _haversine_km(lat, lon, float(s["lat"]), float(s["lon"]))}
            for s in stations_all
            if s.get("lat") is not None and s.get("lon") is not None
        ],
        key=lambda x: x["distance_km"],
    )
    if not ranked_st:
        return None
    # Outside 45 km of our 6 trained Delhi-NCR stations -> honest global CAMS fallback!
    if ranked_st[0]["distance_km"] > 45.0:
        return _fetch_cams_global_forecast(lat, lon, name, hours, day)

    fc_table = ddb.Table(os.environ.get("FORECASTS_TABLE", "caw_forecasts"))
    rd_table = ddb.Table(os.environ.get("READINGS_TABLE", "caw_readings"))
    now_utc = datetime.now(timezone.utc)
    nearest_2 = ranked_st[:2]

    # Fetch live 48h forecasts & latest reading age for each of the nearest 2 stations
    fc_by_sid: dict[str, dict[str, dict[str, Any]]] = {}
    age_by_sid: dict[str, float] = {}
    issued_at = ""
    model_version = "2026-12-20"
    all_ts_utc: set[str] = set()

    for s in nearest_2:
        sid = s["station_id"]
        fc_resp = fc_table.query(
            KeyConditionExpression=Key("station_id").eq(sid),
            ScanIndexForward=False,
            Limit=65,
        )
        rows = _decimal_to_native(fc_resp.get("Items", []))
        # Keep only the latest issued_at batch for clean 48h horizon
        if rows:
            latest_issue = max(str(r.get("issued_at", "")) for r in rows)
            issued_at = max(issued_at, latest_issue)
            model_version = str(rows[0].get("model_version", model_version))
            latest_rows = [r for r in rows if str(r.get("issued_at", "")) == latest_issue]
            fc_by_sid[sid] = {str(r["target_ts_utc"]): r for r in latest_rows}
            all_ts_utc.update(fc_by_sid[sid].keys())
        else:
            fc_by_sid[sid] = {}

        rd_resp = rd_table.query(
            KeyConditionExpression=Key("station_id").eq(sid),
            ScanIndexForward=False,
            Limit=1,
        )
        rd_items = _decimal_to_native(rd_resp.get("Items", []))
        if rd_items and rd_items[0].get("ts_utc"):
            rd_ts = datetime.fromisoformat(str(rd_items[0]["ts_utc"]).replace("Z", "+00:00"))
            age_by_sid[sid] = max(0.0, (now_utc - rd_ts).total_seconds() / 3600.0)
        else:
            age_by_sid[sid] = 999.0

    # Fuse quantiles across nearest 2 stations
    weights_by_sid: dict[str, float] = {}
    for s in nearest_2:
        sid = s["station_id"]
        weights_by_sid[sid] = _station_weight(age_by_sid[sid], float(s["distance_km"]))

    conf = min(1.0, sum(weights_by_sid.values()))
    all_stale = all(age_by_sid.get(s["station_id"], 999.0) > 6.0 for s in nearest_2)

    hourly_ist: list[dict[str, Any]] = []
    for ts_str in sorted(all_ts_utc):
        w_sum = 0.0
        q10_s = q50_s = q90_s = 0.0
        for s in nearest_2:
            sid = s["station_id"]
            row = fc_by_sid.get(sid, {}).get(ts_str)
            if not row:
                continue
            w = weights_by_sid[sid]
            # Even if all stations are stale, fall back to distance-weighted display
            if w <= 0.0:
                w = math.exp(-float(s["distance_km"]) / 10.0)
            q10_s += w * float(row["q10"])
            q50_s += w * float(row["q50"])
            q90_s += w * float(row["q90"])
            w_sum += w
        if w_sum <= 0.0:
            continue
        vals = sorted([max(0.0, q10_s / w_sum), max(0.0, q50_s / w_sum), max(0.0, q90_s / w_sum)])
        ts_ist = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).astimezone(IST).isoformat()
        hourly_ist.append(
            {"ts": ts_ist, "q10": round(vals[0], 1), "q50": round(vals[1], 1), "q90": round(vals[2], 1)}
        )

    station_details = []
    for s in nearest_2:
        sid = s["station_id"]
        age_h = age_by_sid[sid]
        station_details.append(
            {
                "station_id": sid,
                "name": s.get("name", sid),
                "distance_km": round(float(s["distance_km"]), 2),
                "age_minutes": None if age_h >= 900 else int(round(age_h * 60)),
                "weight": round(float(weights_by_sid[sid]), 3),
                "stale": age_h > 6.0,
            }
        )
    station_details.sort(key=lambda x: x["weight"], reverse=True)

    avail_dates = sorted({datetime.fromisoformat(r["ts"]).astimezone(IST).date() for r in hourly_ist})
    now_ist_date = datetime.now(IST).date()
    today_date = now_ist_date if now_ist_date in avail_dates else (avail_dates[0] if avail_dates else None)
    tomorrow_date = (today_date + timedelta(days=1)) if today_date else None
    target_date = tomorrow_date if (day == "tomorrow" and tomorrow_date in avail_dates) else today_date

    best, others, all_avoid = _score_slots(hourly_ist, hours, target_date, conf, station_details)
    if best is None:
        best, others, all_avoid = _score_slots(hourly_ist, hours, None, conf, station_details)

    return {
        "ground_id": "CUSTOM",
        "ground_name": name,
        "lat": lat,
        "lon": lon,
        "issued_at": issued_at or now_utc.isoformat(),
        "model_version": _display_version(model_version),
        "trained_on": model_version,
        "source": "cams_fallback" if all_stale else "lightgbm",
        "stale": all_stale,
        "best_slot": best,
        "other_slots": others,
        "all_avoid": all_avoid,
        "hourly": hourly_ist,
        "stations": station_details,
        "requested_hours": hours,
        "requested_day": day,
        "baseline_note": MODEL_PROOF["baseline_note"],
        "model_proof": MODEL_PROOF,
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    region = os.environ.get("AWS_REGION", "ap-south-1")
    cors_origin = os.environ.get("CORS_ORIGIN", "*")
    ddb = boto3.resource("dynamodb", region_name=region)

    path = event.get("rawPath") or event.get("path") or "/health"
    params = event.get("queryStringParameters") or {}

    if path.endswith("/health"):
        return _response(200, {"status": "ok", "ts_utc": datetime.now(timezone.utc).isoformat()}, cors_origin)

    st_table = ddb.Table(os.environ.get("STATIONS_TABLE", "caw_stations"))
    stations_all = _decimal_to_native(st_table.scan().get("Items", []))
    st_names = {s["station_id"]: s.get("name", s["station_id"]) for s in stations_all}

    if path.endswith("/stations"):
        return _response(200, {"stations": stations_all}, cors_origin)

    if path.endswith("/forecast"):
        try:
            hours = int(params.get("hours", 2))
            if hours not in (1, 2, 3):
                hours = 2
        except ValueError:
            hours = 2
        day = str(params.get("day", "today")).lower()

        # Mode 1: Dynamic lat/lon fusion for ANY ground in Delhi-NCR
        if params.get("lat") is not None and params.get("lon") is not None:
            try:
                lat = float(params["lat"])
                lon = float(params["lon"])
            except ValueError:
                return _response(400, {"error": "Invalid lat/lon coordinates"}, cors_origin)
            name = str(params.get("name", f"Custom Ground ({lat:.3f}, {lon:.3f})"))
            dyn = _fuse_for_coords(lat, lon, name, hours, day, stations_all, ddb)
            if not dyn:
                return _response(404, {"error": "No station forecasts available"}, cors_origin)
            return _response(200, dyn, cors_origin)

        # Mode 2: Precomputed flagship grounds A, B, C
        ground_id = str(params.get("ground", "A")).upper()
        rec_table = ddb.Table(os.environ.get("RECOMMENDATIONS_TABLE", "caw_recommendations"))

        def _latest_rec(gid: str) -> dict[str, Any] | None:
            resp = rec_table.query(
                KeyConditionExpression=Key("ground_id").eq(gid),
                ScanIndexForward=False,
                Limit=1,
            )
            items = resp.get("Items", [])
            return _decimal_to_native(items[0]) if items else None

        rec = _latest_rec(ground_id)
        if not rec:
            return _response(404, {"error": f"No recommendations available yet for ground {ground_id}"}, cors_origin)

        hourly = rec.get("hourly", [])
        avail_dates = sorted({datetime.fromisoformat(r["ts"]).astimezone(IST).date() for r in hourly})
        now_ist_date = datetime.now(IST).date()
        today_date = now_ist_date if now_ist_date in avail_dates else (avail_dates[0] if avail_dates else None)
        tomorrow_date = (today_date + timedelta(days=1)) if today_date else None
        if day == "tomorrow" and tomorrow_date in avail_dates:
            target_date = tomorrow_date
        elif day == "today":
            target_date = today_date
        else:
            target_date = None

        stations_list = rec.get("stations", [])
        for s in stations_list:
            s["name"] = st_names.get(s["station_id"], s["station_id"])

        conf = float((rec.get("best_slot") or {}).get("confidence", 0.0))
        best, others, all_avoid = _score_slots(hourly, hours, target_date, conf, stations_list)
        if best is None:
            best, others, all_avoid = _score_slots(hourly, hours, None, conf, stations_list)

        other_grounds = []
        for og in ("A", "B", "C"):
            og_rec = rec if og == ground_id else _latest_rec(og)
            if not og_rec:
                continue
            og_conf = float((og_rec.get("best_slot") or {}).get("confidence", 0.0))
            og_best, _, _ = _score_slots(og_rec.get("hourly", []), hours, target_date, og_conf, og_rec.get("stations", []))
            if og_best is None:
                og_best, _, _ = _score_slots(og_rec.get("hourly", []), hours, None, og_conf, og_rec.get("stations", []))
            if og_best:
                other_grounds.append(
                    {
                        "ground_id": og,
                        "ground_name": og_rec.get("ground_name", f"Ground {og}"),
                        "verdict": og_best["verdict"],
                        "q50": og_best["pm25"]["q50"],
                        "q10": og_best["pm25"]["q10"],
                        "q90": og_best["pm25"]["q90"],
                        "confidence": og_conf,
                        "confidence_label": _conf_label(og_conf),
                        "start": og_best["start"],
                        "end": og_best["end"],
                    }
                )
        other_grounds.sort(key=lambda g: g["q50"])
        if other_grounds:
            min_q50 = other_grounds[0]["q50"]
            tied_count = sum(1 for x in other_grounds if abs(x["q50"] - min_q50) <= 5.0)
            for g in other_grounds:
                g["is_tied"] = tied_count > 1 and abs(g["q50"] - min_q50) <= 5.0
            other_grounds.sort(key=lambda g: (0 if g["is_tied"] else 1, -g["confidence"] if g["is_tied"] else 0, g["q50"]))

        rec.update(
            {
                "model_version": _display_version(rec.get("model_version", "v1.2.0")),
                "trained_on": rec.get("model_version"),
                "best_slot": best,
                "other_slots": others,
                "all_avoid": all_avoid,
                "stations": stations_list,
                "other_grounds": other_grounds,
                "requested_hours": hours,
                "requested_day": day,
                "baseline_note": MODEL_PROOF["baseline_note"],
                "model_proof": MODEL_PROOF,
            }
        )
        return _response(200, rec, cors_origin)

    return _response(404, {"error": f"Unknown route: {path}"}, cors_origin)
