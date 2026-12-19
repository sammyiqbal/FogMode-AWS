"""Build zero-leakage feature matrices for training and live hourly inference.

Implements all 8 feature groups from plan.md (Section 7):
1. Recent history (OpenAQ): lags 1,2,3,6,12,24,48h; rolling mean/max/std over 3,6,12,24h; diffs 1h,3h
2. Calendar: hour_sin/cos, month_sin/cos, day_of_week, is_weekend, is_diwali_week (at target t+h)
3. Weather at time t: temp, RH, dew_point, fog_proxy (temp-dew_point), wind_speed, wind_u, wind_v,
   surface_pressure, pressure_change_24h, rain_last_24h, cloud_cover
4. Weather at target t+h (from Historical Forecast / live Forecast): same weather vars +
   boundary_layer_height + visibility
5. Fires (NASA FIRMS): fire_count & fire_frp over last 1, 3, 7 days (shifted >= 1 day prior)
6. Model forecast: CAMS PM2.5 forecast at target t+h
7. Neighbours: mean PM2.5 of 3 nearest stations at t, t-3h, t-6h + upwind wind-weighted average
8. Data quality: hours_since_last_valid, missing_hours_last_24h, freshness_weight

All features evaluated at row (station_id, t) use STRICTLY information available at or before t
(except forecast inputs weather_forecast & CAMS at t+h, which are issued forecasts known at t).
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd

from src.features.freshness import bearing_degrees, haversine_km, upwind_alignment

# Diwali week windows (India, IST/UTC dates around main festival day)
DIWALI_WINDOWS = [
    (pd.Timestamp("2025-10-18", tz="UTC"), pd.Timestamp("2025-10-25", tz="UTC")),
    (pd.Timestamp("2026-11-05", tz="UTC"), pd.Timestamp("2026-11-12", tz="UTC")),
]

LAGS = [1, 2, 3, 6, 12, 24, 48]
ROLL_WINDOWS = [3, 6, 12, 24]
TRAIN_HORIZONS = list(range(3, 49, 3))  # every 3rd horizon: 3, 6, ..., 48
ALL_HORIZONS = list(range(1, 49))

TARGET_FC_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "surface_pressure",
    "wind_speed_10m",
    "wind_direction_10m",
    "precipitation",
    "cloud_cover",
    "boundary_layer_height",
    "visibility",
]


def _wind_uv(speed: pd.Series, direction_from_deg: pd.Series) -> tuple[pd.Series, pd.Series]:
    rad = np.deg2rad(direction_from_deg)
    u = -speed * np.sin(rad)
    v = -speed * np.cos(rad)
    return u, v


def _hours_since_last_valid(pm25: pd.Series) -> pd.Series:
    """Strictly backward-looking hours elapsed since the last non-NaN PM2.5 reading."""
    arr = pm25.to_numpy(dtype=float)
    out = np.full(len(arr), np.nan, dtype=float)
    last_idx = -1
    for i, val in enumerate(arr):
        if np.isfinite(val):
            last_idx = i
            out[i] = 0.0
        elif last_idx >= 0:
            out[i] = float(i - last_idx)
    return pd.Series(out, index=pm25.index)


def _diwali_flag(ts_utc: pd.Series) -> pd.Series:
    flag = pd.Series(0, index=ts_utc.index, dtype="int8")
    for start, end in DIWALI_WINDOWS:
        flag = flag.mask((ts_utc >= start) & (ts_utc < end), 1)
    return flag


def compute_base_station_features(
    df: pd.DataFrame,
    stations_meta: list[dict] | None = None,
    tau_hours: float = 3.0,
    lambda_km: float = 10.0,
    include_neighbours: bool = True,
    include_freshness: bool = True,
) -> pd.DataFrame:
    """Compute strictly backward-looking time-t features per (station_id, ts_utc).

    Does NOT create target or horizon rows yet. Safe for leakage unit tests!
    """
    work = df.copy()
    work["ts_utc"] = pd.to_datetime(work["ts_utc"], utc=True)
    work = work.sort_values(["station_id", "ts_utc"]).reset_index(drop=True)

    # Precompute station id encoding & pairwise distances/bearings
    station_ids = sorted(work["station_id"].unique().tolist())
    sid_to_idx = {sid: i for i, sid in enumerate(station_ids)}
    work["station_idx"] = work["station_id"].map(sid_to_idx).astype("int16")

    # Per-station strictly causal history + weather + quality features
    per_station_frames: list[pd.DataFrame] = []
    for sid, sdf in work.groupby("station_id", sort=True):
        s = sdf.sort_values("ts_utc").reset_index(drop=True).copy()
        pm = pd.to_numeric(s["pm25"], errors="coerce")

        # Group 1: Recent PM2.5 history (strictly <= t)
        s["pm25_now"] = pm
        for lag in LAGS:
            s[f"pm25_lag_{lag}h"] = pm.shift(lag)
        for w in ROLL_WINDOWS:
            roll = pm.rolling(w, min_periods=1)
            s[f"pm25_roll_mean_{w}h"] = roll.mean()
            s[f"pm25_roll_max_{w}h"] = roll.max()
            s[f"pm25_roll_std_{w}h"] = roll.std()
        s["pm25_diff_1h"] = pm - pm.shift(1)
        s["pm25_diff_3h"] = pm - pm.shift(3)

        # Group 3: Weather at time t
        temp = pd.to_numeric(s["temperature_2m"], errors="coerce")
        dew = pd.to_numeric(s["dew_point_2m"], errors="coerce")
        wspd = pd.to_numeric(s["wind_speed_10m"], errors="coerce")
        wdir = pd.to_numeric(s["wind_direction_10m"], errors="coerce")
        pres = pd.to_numeric(s["surface_pressure"], errors="coerce")
        prec = pd.to_numeric(s["precipitation"], errors="coerce")

        s["fog_proxy_t"] = temp - dew
        s["wind_u_t"], s["wind_v_t"] = _wind_uv(wspd, wdir)
        s["pressure_change_24h_t"] = pres - pres.shift(24)
        s["rain_last_24h_t"] = prec.rolling(24, min_periods=1).sum()

        # Group 8: Data quality / freshness at time t
        if include_freshness:
            age_h = _hours_since_last_valid(pm)
            is_miss = pm.isna().astype(float)
            s["hours_since_last_valid"] = age_h
            s["missing_hours_last_24h"] = is_miss.rolling(24, min_periods=1).sum()
            s["freshness_weight"] = np.exp(-age_h.fillna(999.0) / tau_hours)

        per_station_frames.append(s)

    base = pd.concat(per_station_frames, ignore_index=True)

    # Group 7: Neighbour station features (strictly <= t, zero lookahead)
    if include_neighbours and stations_meta and len(station_ids) >= 2:
        meta_map = {m["station_id"]: m for m in stations_meta if m["station_id"] in sid_to_idx}
        pm_wide = base.pivot(index="ts_utc", columns="station_id", values="pm25").sort_index()
        wdir_wide = base.pivot(index="ts_utc", columns="station_id", values="wind_direction_10m").sort_index()

        nb_frames: list[pd.DataFrame] = []
        for sid in station_ids:
            if sid not in meta_map:
                continue
            lat_s, lon_s = meta_map[sid]["lat"], meta_map[sid]["lon"]
            others = []
            for oid, om in meta_map.items():
                if oid == sid or oid not in pm_wide.columns:
                    continue
                d = haversine_km(lat_s, lon_s, om["lat"], om["lon"])
                b = bearing_degrees(lat_s, lon_s, om["lat"], om["lon"])
                others.append((oid, d, b))
            others.sort(key=lambda x: x[1])
            nearest_3 = [x[0] for x in others[:3]]

            nb_mean_now = pm_wide[nearest_3].mean(axis=1)
            nb_df = pd.DataFrame(
                {
                    "ts_utc": pm_wide.index,
                    "station_id": sid,
                    "nb_mean_now": nb_mean_now.to_numpy(),
                    "nb_mean_3h": nb_mean_now.shift(3).to_numpy(),
                    "nb_mean_6h": nb_mean_now.shift(6).to_numpy(),
                }
            )

            # Wind-direction-weighted upwind average at time t
            wdir_s = wdir_wide[sid].to_numpy(dtype=float) if sid in wdir_wide.columns else np.full(len(pm_wide), np.nan)
            upwind_num = np.zeros(len(pm_wide), dtype=float)
            upwind_den = np.zeros(len(pm_wide), dtype=float)
            for oid, dist_km, brg_deg in others:
                val_o = pm_wide[oid].to_numpy(dtype=float)
                valid_mask = np.isfinite(val_o) & np.isfinite(wdir_s)
                if not valid_mask.any():
                    continue
                align = np.maximum(0.0, np.cos(np.deg2rad(wdir_s - brg_deg)))
                wt = np.where(valid_mask, align * math.exp(-dist_km / lambda_km), 0.0)
                upwind_num += np.where(valid_mask, wt * val_o, 0.0)
                upwind_den += wt
            with np.errstate(invalid="ignore", divide="ignore"):
                upwind_avg = np.where(upwind_den > 1e-9, upwind_num / upwind_den, np.nan)
            nb_df["nb_upwind_pm25"] = upwind_avg
            nb_frames.append(nb_df)

        if nb_frames:
            nb_all = pd.concat(nb_frames, ignore_index=True)
            base = base.merge(nb_all, on=["station_id", "ts_utc"], how="left")

    return base.sort_values(["station_id", "ts_utc"]).reset_index(drop=True)


def build_stacked_dataset(
    base_df: pd.DataFrame,
    weather_fc_df: pd.DataFrame,
    horizons: Iterable[int] = TRAIN_HORIZONS,
    include_target: bool = True,
    include_weather: bool = True,
    include_fires: bool = True,
    include_cams: bool = True,
    include_neighbours: bool = True,
    include_freshness: bool = True,
) -> pd.DataFrame:
    """Stack base time-t rows across horizons h to produce supervised (station_id, t, h) dataset."""
    wf = weather_fc_df.copy()
    wf["ts_utc"] = pd.to_datetime(wf["ts_utc"], utc=True)
    wf = wf.drop_duplicates(subset=["station_id", "ts_utc"]).copy()
    wf["fc_fog_proxy"] = pd.to_numeric(wf["temperature_2m"], errors="coerce") - pd.to_numeric(
        wf["dew_point_2m"], errors="coerce"
    )
    wf["fc_wind_u"], wf["fc_wind_v"] = _wind_uv(
        pd.to_numeric(wf["wind_speed_10m"], errors="coerce"),
        pd.to_numeric(wf["wind_direction_10m"], errors="coerce"),
    )
    wf_keep = ["station_id", "ts_utc"] + [c for c in TARGET_FC_VARS if c in wf.columns] + [
        "fc_fog_proxy", "fc_wind_u", "fc_wind_v"
    ]
    wf_ren = {
        c: (c if c.startswith("fc_") else f"fc_{c}")
        for c in wf_keep
        if c not in ("station_id", "ts_utc")
    }
    wf_target = wf[wf_keep].rename(columns=wf_ren).rename(columns={"ts_utc": "target_ts_utc"})

    # CAMS forecast lookup at target_ts_utc
    cams_lookup = base_df[["station_id", "ts_utc", "cams_pm25"]].rename(
        columns={"ts_utc": "target_ts_utc", "cams_pm25": "fc_cams_pm25"}
    )

    # Target PM2.5 lookup at target_ts_utc
    target_lookup = base_df[["station_id", "ts_utc", "pm25"]].rename(
        columns={"ts_utc": "target_ts_utc", "pm25": "target_pm25"}
    )

    # Select time-t columns to carry into stacked rows
    drop_raw = {"pm25", "source_ts_utc", "quality_flag", "is_missing", "cams_pm25", "cams_pm10"}
    time_t_weather_cols = {
        "temperature_2m", "relative_humidity_2m", "dew_point_2m", "surface_pressure",
        "wind_speed_10m", "wind_direction_10m", "precipitation", "cloud_cover",
        "fog_proxy_t", "wind_u_t", "wind_v_t", "pressure_change_24h_t", "rain_last_24h_t",
    }
    fire_cols = {
        "fire_count_1d", "fire_frp_1d", "fire_count_3d", "fire_frp_3d", "fire_count_7d", "fire_frp_7d",
    }
    nb_cols = {"nb_mean_now", "nb_mean_3h", "nb_mean_6h", "nb_upwind_pm25"}
    fresh_cols = {"hours_since_last_valid", "missing_hours_last_24h", "freshness_weight"}

    keep_cols = ["station_id", "ts_utc"]
    for col in base_df.columns:
        if col in keep_cols or col in drop_raw:
            continue
        if not include_weather and col in time_t_weather_cols:
            continue
        if not include_fires and col in fire_cols:
            continue
        if not include_neighbours and col in nb_cols:
            continue
        if not include_freshness and col in fresh_cols:
            continue
        keep_cols.append(col)

    base_sub = base_df[keep_cols].copy()

    stacked_parts: list[pd.DataFrame] = []
    for h in horizons:
        part = base_sub.copy()
        part["horizon_h"] = np.int16(h)
        part["target_ts_utc"] = part["ts_utc"] + pd.Timedelta(hours=int(h))

        # Group 2: Calendar at target time t + h (IST hour reflects local diurnal cycle!)
        target_ist = part["target_ts_utc"].dt.tz_convert("Asia/Kolkata")
        hr = target_ist.dt.hour.astype(float)
        mo = target_ist.dt.month.astype(float)
        dow = target_ist.dt.day_of_week
        part["hour_sin"] = np.sin(2.0 * np.pi * hr / 24.0)
        part["hour_cos"] = np.cos(2.0 * np.pi * hr / 24.0)
        part["month_sin"] = np.sin(2.0 * np.pi * mo / 12.0)
        part["month_cos"] = np.cos(2.0 * np.pi * mo / 12.0)
        part["day_of_week"] = dow.astype("int8")
        part["is_weekend"] = (dow >= 5).astype("int8")
        part["is_diwali_week"] = _diwali_flag(part["target_ts_utc"])

        # Group 4: Weather forecast at target time t + h
        if include_weather:
            part = part.merge(wf_target, on=["station_id", "target_ts_utc"], how="left")

        # Group 6: CAMS forecast at target time t + h
        if include_cams:
            part = part.merge(cams_lookup, on=["station_id", "target_ts_utc"], how="left")

        if include_target:
            part = part.merge(target_lookup, on=["station_id", "target_ts_utc"], how="left")
            part = part.dropna(subset=["target_pm25"])

        stacked_parts.append(part)

    out = pd.concat(stacked_parts, ignore_index=True)
    return out
