"""Phase 2: Reproducible historical backfill for all 5 data sources into local data/raw/ and S3.

Sources:
1. OpenAQ S3 archive (2025-2026) + API v3 gap fill for newest 3 days -> raw/openaq/
2. Open-Meteo Historical Weather (reanalysis, time t) -> raw/weather/
3. Open-Meteo Historical Forecast (as-issued, target t+h) -> raw/weather_forecast/
4. Open-Meteo CAMS Air Quality (monthly chunks) -> raw/cams/
5. NASA FIRMS VIIRS hotspots (10-day chunks; _SP archive + _NRT recent) -> raw/fires/
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pandas as pd
from dotenv import load_dotenv

from src.ingest.firms import aggregate_daily_fires, fetch_firms_csv
from src.ingest.openaq import OpenAQClient, sensor_hours_to_df
from src.ingest.openmeteo import (
    fetch_archive_weather,
    fetch_cams_air_quality,
    fetch_historical_forecast,
)


def load_stations(config_path: str = "config/stations.json") -> dict:
    return json.loads(Path(config_path).read_text())


def fetch_openaq_history(stations: list[dict], out_dir: Path, start_date: str, end_date: str) -> None:
    """Download OpenAQ S3 archive for 2025-2026 + API v3 gap fill for newest days."""
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = out_dir / "s3_csv"
    archive_dir.mkdir(exist_ok=True)
    years = sorted({int(start_date[:4]), int(end_date[:4])})

    client = OpenAQClient()
    gap_start = (datetime.fromisoformat(end_date).date() - timedelta(days=5)).isoformat() + "T00:00:00Z"
    gap_end = end_date + "T23:59:59Z"

    for s in stations:
        sid = s["station_id"]
        loc_id = s["location_id"]
        sensor_id = s["sensor_id"]
        station_dir = archive_dir / f"locationid={loc_id}"
        station_dir.mkdir(parents=True, exist_ok=True)

        # 1. Sync S3 archive (public, --no-sign-request)
        for yr in years:
            yr_dir = station_dir / f"year={yr}"
            yr_dir.mkdir(exist_ok=True)
            s3_prefix = f"s3://openaq-data-archive/records/csv.gz/locationid={loc_id}/year={yr}/"
            print(f"[OpenAQ S3] {sid} (loc={loc_id}) year={yr} ...")
            cmd = [
                "aws", "s3", "sync", "--no-sign-request", "--region", "us-east-1",
                "--only-show-errors", s3_prefix, str(yr_dir),
            ]
            subprocess.run(cmd, check=False)

        # Parse downloaded gzipped CSVs filtering to pm25
        frames: list[pd.DataFrame] = []
        gz_files = sorted(station_dir.rglob("*.csv.gz"))
        for gz in gz_files:
            try:
                with gzip.open(gz, "rt") as f:
                    df = pd.read_csv(f)
            except Exception as exc:
                print(f"  WARN skipping corrupt {gz}: {exc}")
                continue
            if df.empty or "parameter" not in df.columns:
                continue
            pm = df[df["parameter"].astype(str).str.lower() == "pm25"].copy()
            if pm.empty:
                continue
            # Prefer exact matching sensor_id if multiple exist
            if "sensor_id" in pm.columns and (pm["sensor_id"] == sensor_id).any():
                pm = pm[pm["sensor_id"] == sensor_id]
            ts_col = "datetime" if "datetime" in pm.columns else pm.columns[2]
            frames.append(
                pd.DataFrame(
                    {
                        "station_id": sid,
                        "ts_utc": pd.to_datetime(pm[ts_col], utc=True, errors="coerce"),
                        "source_ts_utc": pd.to_datetime(pm[ts_col], utc=True, errors="coerce"),
                        "pm25": pd.to_numeric(pm["value"], errors="coerce"),
                    }
                )
            )

        # 2. Recent gap fill from OpenAQ API v3 (newest 3-5 days not yet in S3)
        print(f"[OpenAQ API] {sid} (sensor={sensor_id}) gap fill {gap_start} -> {gap_end}")
        try:
            records = client.get_sensor_hours(sensor_id, gap_start, gap_end)
            gap_df = sensor_hours_to_df(sid, records)
            if not gap_df.empty:
                frames.append(gap_df)
                print(f"  Fetched {len(gap_df)} hourly gap-fill rows")
            time.sleep(1.0)
        except Exception as exc:
            print(f"  WARN gap fill failed for {sid}: {exc}")

        if frames:
            combined = pd.concat(frames, ignore_index=True).dropna(subset=["ts_utc"])
            # Filter to requested window
            t0 = pd.Timestamp(start_date, tz="UTC")
            t1 = pd.Timestamp(end_date, tz="UTC") + pd.Timedelta(hours=23)
            combined = combined[(combined["ts_utc"] >= t0) & (combined["ts_utc"] <= t1)]
            out_path = out_dir / f"{sid}_openaq_raw.parquet"
            combined.to_parquet(out_path, index=False)
            print(f"  Saved {len(combined):,} PM2.5 rows -> {out_path}")
        else:
            print(f"  WARN no PM2.5 rows found for {sid}")


def fetch_weather_history(stations: list[dict], out_dir: Path, start_date: str, end_date: str) -> None:
    """Pull Open-Meteo Archive Weather (reanalysis) per station coordinate."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # ERA5 has ~5-day lag
    era5_end = min(
        datetime.fromisoformat(end_date).date(),
        datetime.now(timezone.utc).date() - timedelta(days=5),
    ).isoformat()
    for s in stations:
        sid = s["station_id"]
        print(f"[Open-Meteo Archive] {sid} {start_date} -> {era5_end}")
        df = fetch_archive_weather(s["lat"], s["lon"], start_date, era5_end, station_id=sid)
        out_path = out_dir / f"{sid}_weather_archive.parquet"
        df.to_parquet(out_path, index=False)
        print(f"  Saved {len(df):,} rows -> {out_path}")
        time.sleep(0.5)


def fetch_weather_forecast_history(stations: list[dict], out_dir: Path, start_date: str, end_date: str) -> None:
    """Pull Open-Meteo Historical Forecast API (as-issued) per station coordinate."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in stations:
        sid = s["station_id"]
        print(f"[Open-Meteo Historical Forecast] {sid} {start_date} -> {end_date}")
        df = fetch_historical_forecast(s["lat"], s["lon"], start_date, end_date, station_id=sid)
        out_path = out_dir / f"{sid}_weather_forecast.parquet"
        df.to_parquet(out_path, index=False)
        print(f"  Saved {len(df):,} rows -> {out_path}")
        time.sleep(0.5)


def _month_ranges(start_date: str, end_date: str) -> list[tuple[str, str]]:
    start = pd.Timestamp(start_date).date().replace(day=1)
    end = pd.Timestamp(end_date).date()
    ranges: list[tuple[str, str]] = []
    cur = start
    while cur <= end:
        next_month = (pd.Timestamp(cur) + pd.DateOffset(months=1)).date().replace(day=1)
        m_end = min(end, next_month - timedelta(days=1))
        m_start = max(pd.Timestamp(start_date).date(), cur)
        ranges.append((m_start.isoformat(), m_end.isoformat()))
        cur = next_month
    return ranges


def fetch_cams_history(stations: list[dict], out_dir: Path, start_date: str, end_date: str) -> None:
    """Pull CAMS PM2.5/PM10 one month at a time per station coordinate."""
    out_dir.mkdir(parents=True, exist_ok=True)
    months = _month_ranges(start_date, end_date)
    for s in stations:
        sid = s["station_id"]
        frames: list[pd.DataFrame] = []
        print(f"[Open-Meteo CAMS] {sid} across {len(months)} monthly requests...")
        for m_start, m_end in months:
            df_m = fetch_cams_air_quality(
                s["lat"], s["lon"], start_date=m_start, end_date=m_end, station_id=sid
            )
            if not df_m.empty:
                frames.append(df_m)
            time.sleep(0.25)
        if frames:
            full = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"]).sort_values("ts_utc")
            out_path = out_dir / f"{sid}_cams.parquet"
            full.to_parquet(out_path, index=False)
            print(f"  Saved {len(full):,} rows -> {out_path}")


def fetch_firms_history(out_dir: Path, start_date: str, end_date: str) -> None:
    """Pull NASA FIRMS VIIRS hotspots in 10-day chunks (_SP for older dates, _NRT for recent)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    start = datetime.fromisoformat(start_date).date()
    end = datetime.fromisoformat(end_date).date()
    nrt_cutoff = datetime.now(timezone.utc).date() - timedelta(days=60)

    daily_frames: list[pd.DataFrame] = []
    cur = start
    chunks = 0
    while cur <= end:
        span = min(5, (end - cur).days + 1)
        # FIRMS date parameter is the START date when using historical day_range
        chunk_end = cur + timedelta(days=span - 1)
        source = "VIIRS_SNPP_SP" if chunk_end < nrt_cutoff else "VIIRS_SNPP_NRT"
        try:
            raw_df = fetch_firms_csv(source=source, day_range=span, date=cur.isoformat())
            daily = aggregate_daily_fires(raw_df)
            if not daily.empty:
                daily_frames.append(daily)
            elif source == "VIIRS_SNPP_SP":
                # Occasionally very recent SP window isn't processed yet -> try NRT fallback
                raw_fb = fetch_firms_csv(source="VIIRS_SNPP_NRT", day_range=span, date=cur.isoformat())
                daily_fb = aggregate_daily_fires(raw_fb)
                if not daily_fb.empty:
                    daily_frames.append(daily_fb)
        except Exception as exc:
            print(f"  WARN FIRMS {source} {cur}..{chunk_end}: {exc}")
        chunks += 1
        if chunks % 20 == 0:
            print(f"[NASA FIRMS] Processed {chunks} chunks (through {chunk_end})")
        cur = chunk_end + timedelta(days=1)
        time.sleep(0.15)

    all_days = pd.DataFrame({"date_utc": pd.date_range(start_date, end_date, freq="D", tz="UTC")})
    if daily_frames:
        fires = pd.concat(daily_frames, ignore_index=True)
        fires = fires.groupby("date_utc", as_index=False).agg(
            fire_count=("fire_count", "sum"),
            total_frp=("total_frp", "sum"),
        )
        merged = all_days.merge(fires, on="date_utc", how="left").fillna({"fire_count": 0, "total_frp": 0.0})
    else:
        merged = all_days.assign(fire_count=0, total_frp=0.0)

    merged["fire_count"] = merged["fire_count"].astype("int64")
    out_path = out_dir / "firms_daily.parquet"
    merged.to_parquet(out_path, index=False)
    print(f"[NASA FIRMS] Saved {len(merged):,} daily rows (total fires={merged['fire_count'].sum():,}) -> {out_path}")


def upload_raw_to_s3(local_raw: Path, bucket: str, region: str) -> None:
    s3 = boto3.client("s3", region_name=region)
    uploaded = 0
    for path in sorted(local_raw.rglob("*.parquet")):
        rel = path.relative_to(local_raw).as_posix()
        key = f"raw/{rel}"
        s3.upload_file(str(path), bucket, key)
        uploaded += 1
    print(f"[S3 Upload] Uploaded {uploaded} Parquet files to s3://{bucket}/raw/")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default="2025-02-01")
    parser.add_argument("--end-date", default="2026-12-19")
    parser.add_argument("--out-dir", default="data/raw")
    parser.add_argument("--skip-s3", action="store_true")
    parser.add_argument("--only", choices=["openaq", "weather", "weather_forecast", "cams", "fires"])
    args = parser.parse_args()

    cfg = load_stations()
    stations = cfg["stations"]
    raw_dir = Path(args.out_dir)

    targets = [args.only] if args.only else ["openaq", "weather", "weather_forecast", "cams", "fires"]
    if "openaq" in targets:
        fetch_openaq_history(stations, raw_dir / "openaq", args.start_date, args.end_date)
    if "weather" in targets:
        fetch_weather_history(stations, raw_dir / "weather", args.start_date, args.end_date)
    if "weather_forecast" in targets:
        fetch_weather_forecast_history(stations, raw_dir / "weather_forecast", args.start_date, args.end_date)
    if "cams" in targets:
        fetch_cams_history(stations, raw_dir / "cams", args.start_date, args.end_date)
    if "fires" in targets:
        fetch_firms_history(raw_dir / "fires", args.start_date, args.end_date)

    if not args.skip_s3:
        bucket = os.environ["S3_BUCKET"]
        region = os.environ.get("AWS_REGION", "ap-south-1")
        upload_raw_to_s3(raw_dir, bucket, region)


if __name__ == "__main__":
    main()
