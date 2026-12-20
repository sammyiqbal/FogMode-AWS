"""Inference runner: load active LightGBM quantile models (local or S3) -> 48h forecasts & recommendations.

Also runs an end-to-end live refresh right now to seed DynamoDB `caw_stations`, `caw_grounds`,
`caw_readings`, `caw_forecasts`, and `caw_recommendations` so the API & Amplify UI serve real live forecasts!
"""

from __future__ import annotations

import io
import json
import os
import tarfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
import lightgbm as lgb
import numpy as np
import pandas as pd
from dotenv import load_dotenv

from src.features.build_features import (
    ALL_HORIZONS,
    add_v13_features,
    build_stacked_dataset,
    compute_base_station_features,
    compute_log_anchor,
)
from src.inference.recommend import (
    fuse_ground_hourly,
    rank_practice_slots,
    sort_quantiles,
)
from src.ingest.openaq import OpenAQClient, sensor_hours_to_df
from src.ingest.openmeteo import fetch_cams_air_quality, fetch_live_forecast
from src.ingest.quality import clean_and_resample_hourly

_MODEL_CACHE: dict[str, Any] = {}


def _to_decimal(obj: Any) -> Any:
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        if not np.isfinite(obj):
            return None
        return Decimal(str(round(obj, 4)))
    if isinstance(obj, dict):
        return {k: _to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_decimal(v) for v in obj]
    return obj


def load_local_models(model_dir: Path) -> dict[str, Any]:
    key = str(model_dir.resolve())
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    feature_cols = json.loads((model_dir / "feature_columns.json").read_text())
    metrics_path = model_dir / "metrics.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    target_transform = metrics.get("target_transform", "none")
    if target_transform == "v13_3way_ensemble":
        boosters = {
            f"{family}_{tag}": lgb.Booster(model_file=str(model_dir / f"model_{family}_{tag}.txt"))
            for family in ("direct", "resid", "raw")
            for tag in ("q10", "q50", "q90")
        }
    else:
        boosters = {
            tag: lgb.Booster(model_file=str(model_dir / f"model_{tag}.txt"))
            for tag in ("q10", "q50", "q90")
        }
    bundle = {
        "feature_cols": feature_cols,
        "boosters": boosters,
        "version": metrics.get("model_version", model_dir.name),
        "dir_name": model_dir.name,
        "target_transform": target_transform,
        "ensemble_weights": metrics.get("ensemble_weights", {}),
        "quantile_weights": metrics.get("quantile_weights", {"direct_log1p": 0.5, "resid_log1p": 0.5, "direct_raw": 0.0}),
    }
    _MODEL_CACHE[key] = bundle
    return bundle


def load_s3_models(bucket: str, key_prefix_or_tar: str, region: str = "ap-south-1") -> dict[str, Any]:
    cache_key = f"s3://{bucket}/{key_prefix_or_tar}"
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]
    s3 = boto3.client("s3", region_name=region)
    local_dir = Path("/tmp/caw_model")
    local_dir.mkdir(parents=True, exist_ok=True)
    if key_prefix_or_tar.endswith(".tar.gz"):
        obj = s3.get_object(Bucket=bucket, Key=key_prefix_or_tar)
        with tarfile.open(fileobj=io.BytesIO(obj["Body"].read()), mode="r:gz") as tar:
            tar.extractall(local_dir)
    else:
        for fname in ("model_q10.txt", "model_q50.txt", "model_q90.txt", "feature_columns.json"):
            s3.download_file(bucket, f"{key_prefix_or_tar.rstrip('/')}/{fname}", str(local_dir / fname))
    bundle = load_local_models(local_dir)
    bundle["version"] = key_prefix_or_tar.strip("/").split("/")[-1]
    _MODEL_CACHE[cache_key] = bundle
    return bundle


def run_live_cycle(
    model_dir: Path,
    write_dynamodb: bool = True,
    hours_slot: int = 2,
) -> dict[str, dict[str, Any]]:
    """Fetch last 72h live OpenAQ + Open-Meteo + CAMS, predict 48h quantiles, build recommendations."""
    load_dotenv()
    stations_cfg = json.loads(Path("config/stations.json").read_text())
    grounds_cfg = json.loads(Path("config/grounds.json").read_text())
    stations = stations_cfg["stations"]
    now_utc = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    dt_from = (now_utc - timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ")
    dt_to = (now_utc + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    oaq = OpenAQClient()
    pm_frames = []
    wf_frames = []
    cams_frames = []
    station_ages_hours: dict[str, float] = {}

    for s in stations:
        sid = s["station_id"]
        recs = oaq.get_sensor_hours(s["sensor_id"], dt_from, dt_to)
        df_s = sensor_hours_to_df(sid, recs)
        if not df_s.empty:
            pm_frames.append(df_s)
            latest_ts = df_s.dropna(subset=["pm25"])["ts_utc"].max()
            if pd.notna(latest_ts):
                station_ages_hours[sid] = max(0.0, (now_utc - latest_ts.to_pydatetime()).total_seconds() / 3600.0)
            else:
                station_ages_hours[sid] = 999.0
        else:
            station_ages_hours[sid] = 999.0

        wf_frames.append(fetch_live_forecast(s["lat"], s["lon"], forecast_days=3, past_days=3, station_id=sid))
        cams_frames.append(fetch_cams_air_quality(s["lat"], s["lon"], forecast_days=3, past_days=3, station_id=sid))

    raw_pm = pd.concat(pm_frames, ignore_index=True) if pm_frames else pd.DataFrame(columns=["station_id", "ts_utc", "source_ts_utc", "pm25"])
    cleaned_pm, _ = clean_and_resample_hourly(raw_pm, start_utc=now_utc - timedelta(hours=72), end_utc=now_utc)
    wf = pd.concat(wf_frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"])
    cams = pd.concat(cams_frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"])

    # Merge into live dataset for feature builder (include future timestamps so target-time CAMS joins!)
    w_cols = [
        "station_id", "ts_utc", "temperature_2m", "relative_humidity_2m", "dew_point_2m",
        "surface_pressure", "wind_speed_10m", "wind_direction_10m", "precipitation", "cloud_cover",
    ]
    full_grid = pd.concat(
        [
            cleaned_pm[["station_id", "ts_utc"]],
            wf[["station_id", "ts_utc"]],
        ],
        ignore_index=True,
    ).drop_duplicates(subset=["station_id", "ts_utc"]).sort_values(["station_id", "ts_utc"]).reset_index(drop=True)
    live_ds = full_grid.merge(cleaned_pm, on=["station_id", "ts_utc"], how="left")
    live_ds = live_ds.merge(wf[w_cols], on=["station_id", "ts_utc"], how="left")
    live_ds = live_ds.merge(cams, on=["station_id", "ts_utc"], how="left")
    live_ds["is_missing"] = live_ds["pm25"].isna().astype("int8")
    live_ds["quality_flag"] = live_ds["quality_flag"].fillna("future")
    for fc in ("fire_count_1d", "fire_frp_1d", "fire_count_3d", "fire_frp_3d", "fire_count_7d", "fire_frp_7d"):
        live_ds[fc] = 0.0

    # Use latest firms_daily.parquet if present
    fires_p = Path("data/raw/fires/firms_daily.parquet")
    if fires_p.exists():
        fdf = pd.read_parquet(fires_p).sort_values("date_utc").tail(7)
        live_ds["fire_count_1d"] = float(fdf["fire_count"].iloc[-1])
        live_ds["fire_frp_1d"] = float(fdf["total_frp"].iloc[-1])
        live_ds["fire_count_3d"] = float(fdf["fire_count"].tail(3).sum())
        live_ds["fire_frp_3d"] = float(fdf["total_frp"].tail(3).sum())
        live_ds["fire_count_7d"] = float(fdf["fire_count"].sum())
        live_ds["fire_frp_7d"] = float(fdf["total_frp"].sum())

    base = compute_base_station_features(live_ds, stations_meta=stations, include_neighbours=True, include_freshness=True)
    stacked_all = build_stacked_dataset(base, wf, horizons=ALL_HORIZONS, include_target=False)

    # Load model and predict with exact feature ordering
    bundle = load_local_models(model_dir)
    if bundle.get("target_transform") == "v13_3way_ensemble":
        stacked_all = add_v13_features(stacked_all, live_ds)
    stacked = stacked_all[stacked_all["ts_utc"] == now_utc].copy()
    fcols = bundle["feature_cols"]
    X = stacked.reindex(columns=fcols)

    if bundle.get("target_transform") == "v13_3way_ensemble":
        anc = compute_log_anchor(stacked)
        w50 = bundle.get("ensemble_weights") or {"direct_log1p": 0.45, "resid_log1p": 0.25, "direct_raw": 0.30}
        wq = bundle.get("quantile_weights") or {"direct_log1p": 0.50, "resid_log1p": 0.50, "direct_raw": 0.00}

        def _pred_family(family: str, tag: str) -> np.ndarray:
            v = bundle["boosters"][f"{family}_{tag}"].predict(X)
            if family == "direct":
                return np.clip(np.expm1(v), 0.0, None)
            if family == "resid":
                return np.clip(np.expm1(v + anc), 0.0, None)
            return np.clip(v, 0.0, None)

        p10 = wq["direct_log1p"] * _pred_family("direct", "q10") + wq["resid_log1p"] * _pred_family("resid", "q10") + wq["direct_raw"] * _pred_family("raw", "q10")
        p50 = w50["direct_log1p"] * _pred_family("direct", "q50") + w50["resid_log1p"] * _pred_family("resid", "q50") + w50["direct_raw"] * _pred_family("raw", "q50")
        p90 = wq["direct_log1p"] * _pred_family("direct", "q90") + wq["resid_log1p"] * _pred_family("resid", "q90") + wq["direct_raw"] * _pred_family("raw", "q90")
    else:
        p10 = bundle["boosters"]["q10"].predict(X)
        p50 = bundle["boosters"]["q50"].predict(X)
        p90 = bundle["boosters"]["q90"].predict(X)
        if bundle.get("target_transform") == "log1p":
            p10, p50, p90 = np.expm1(p10), np.expm1(p50), np.expm1(p90)

    sorted_q = np.sort(np.clip(np.vstack([p10, p50, p90]), 0.0, None), axis=0)
    stacked["q10"] = sorted_q[0]
    stacked["q50"] = sorted_q[1]
    stacked["q90"] = sorted_q[2]

    # Attach target-time weather metadata (distinct column names to avoid _x/_y merge suffixes)
    wf_meta = wf[["station_id", "ts_utc", "wind_speed_10m", "boundary_layer_height"]].rename(
        columns={
            "ts_utc": "target_ts_utc",
            "wind_speed_10m": "target_wind_speed_10m",
            "boundary_layer_height": "target_boundary_layer_height",
        }
    )
    stacked = stacked.merge(wf_meta, on=["station_id", "target_ts_utc"], how="left")

    station_forecasts: dict[str, list[dict[str, Any]]] = {}
    for sid, sdf in stacked.groupby("station_id"):
        rows = []
        for _, r in sdf.sort_values("target_ts_utc").iterrows():
            q10, q50, q90 = sort_quantiles(r["q10"], r["q50"], r["q90"])
            rows.append(
                {
                    "ts_utc": r["target_ts_utc"].isoformat(),
                    "horizon_h": int(r["horizon_h"]),
                    "q10": round(q10, 1),
                    "q50": round(q50, 1),
                    "q90": round(q90, 1),
                    "wind_speed_10m": None if pd.isna(r["target_wind_speed_10m"]) else float(r["target_wind_speed_10m"]),
                    "boundary_layer_height": None if pd.isna(r["target_boundary_layer_height"]) else float(r["target_boundary_layer_height"]),
                }
            )
        station_forecasts[sid] = rows

    issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    recs_out: dict[str, dict[str, Any]] = {}

    for gid, g in grounds_cfg.items():
        fused, conf, st_details, all_stale = fuse_ground_hourly(
            station_forecasts, g["stations"], station_ages_hours
        )
        hourly_ist = []
        for row in fused:
            ts_ist = pd.Timestamp(row["ts_utc"]).tz_convert("Asia/Kolkata").isoformat()
            hourly_ist.append(
                {
                    "ts": ts_ist,
                    "q10": row["q10"],
                    "q50": row["q50"],
                    "q90": row["q90"],
                    "wind_speed_10m": row.get("wind_speed_10m"),
                    "boundary_layer_height": row.get("boundary_layer_height"),
                }
            )
        ranked = rank_practice_slots(hourly_ist, duration_hours=hours_slot, confidence=conf, stations=st_details)
        recs_out[gid] = {
            "ground_id": gid,
            "ground_name": g["name"],
            "issued_at": issued_at,
            "model_version": bundle["version"],
            "source": "cams_fallback" if all_stale else "lightgbm",
            "stale": all_stale,
            "best_slot": ranked["best_slot"],
            "other_slots": ranked["other_slots"],
            "all_avoid": ranked["all_avoid"],
            "hourly": [
                {"ts": r["ts"], "q10": r["q10"], "q50": r["q50"], "q90": r["q90"]}
                for r in hourly_ist
            ],
            "stations": st_details,
        }

    if write_dynamodb:
        region = os.environ.get("AWS_REGION", "ap-south-1")
        ddb = boto3.resource("dynamodb", region_name=region)
        ttl_14 = int((datetime.now(timezone.utc) + timedelta(days=14)).timestamp())
        ttl_45 = int((datetime.now(timezone.utc) + timedelta(days=45)).timestamp())

        # Seed metadata tables
        st_tbl = ddb.Table("caw_stations")
        for s in stations:
            st_tbl.put_item(Item=_to_decimal(s))
        gr_tbl = ddb.Table("caw_grounds")
        for g in grounds_cfg.values():
            gr_tbl.put_item(Item=_to_decimal(g))

        # Write latest readings (last 12h per station)
        rd_tbl = ddb.Table("caw_readings")
        recent_pm = cleaned_pm.dropna(subset=["pm25"]).sort_values("ts_utc").groupby("station_id").tail(12)
        for _, r in recent_pm.iterrows():
            rd_tbl.put_item(
                Item=_to_decimal(
                    {
                        "station_id": r["station_id"],
                        "ts_utc": r["ts_utc"].isoformat(),
                        "pm25": float(r["pm25"]),
                        "source_ts_utc": r["source_ts_utc"].isoformat() if pd.notna(r["source_ts_utc"]) else r["ts_utc"].isoformat(),
                        "ingested_at": issued_at,
                        "quality_flag": str(r["quality_flag"]),
                        "ttl_epoch": ttl_45,
                    }
                )
            )

        # Write forecasts
        fc_tbl = ddb.Table("caw_forecasts")
        for sid, rows in station_forecasts.items():
            for row in rows:
                fc_tbl.put_item(
                    Item=_to_decimal(
                        {
                            "station_id": sid,
                            "target_ts_utc": row["ts_utc"],
                            "q10": row["q10"],
                            "q50": row["q50"],
                            "q90": row["q90"],
                            "horizon_h": row["horizon_h"],
                            "issued_at": issued_at,
                            "model_version": bundle["version"],
                            "ttl_epoch": ttl_14,
                        }
                    )
                )

        # Write recommendations
        rec_tbl = ddb.Table("caw_recommendations")
        for gid, rec in recs_out.items():
            item = dict(rec)
            item["ttl_epoch"] = ttl_14
            rec_tbl.put_item(Item=_to_decimal(item))

        # Emit CloudWatch data_age_minutes metric
        cw = boto3.client("cloudwatch", region_name=region)
        max_age_min = min(999.0, max(station_ages_hours.values()) * 60.0) if station_ages_hours else 999.0
        cw.put_metric_data(
            Namespace="ClearAirWindow",
            MetricData=[{"MetricName": "data_age_minutes", "Value": max_age_min, "Unit": "None"}],
        )
        print(f"Wrote live readings, forecasts, recommendations to DynamoDB & CloudWatch data_age_minutes={max_age_min:.1f}")

    return recs_out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    out = run_live_cycle(Path(args.model_dir), write_dynamodb=not args.dry_run)
    for gid, r in out.items():
        b = r["best_slot"]
        print(f"Ground {gid}: {b['verdict']} | {b['start']} -> {b['end']} | PM2.5={b['pm25']} | conf={b['confidence']}")
