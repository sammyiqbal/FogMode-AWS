"""Phase 3: Clean raw OpenAQ PM2.5, resample to hourly UTC grid, join weather/CAMS/fires.

Outputs:
- data/clean/dataset.parquet (and uploaded to s3://<bucket>/clean/dataset.parquet)
- data/clean/weather_forecast.parquet (as-issued weather forecasts for target t+h)
- reports/data_report.md (rows per station, missing rate by month, outlier counts)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import boto3
import pandas as pd
from dotenv import load_dotenv

from src.ingest.quality import clean_and_resample_hourly


def build_clean_dataset(
    raw_dir: Path,
    clean_dir: Path,
    stations_cfg: dict,
    report_path: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    date_win = stations_cfg["date_window"]
    start_utc = date_win["start_utc"]
    end_utc = date_win["end_utc"]
    stations = stations_cfg["stations"]

    # 1. Load & combine OpenAQ raw station PM2.5
    oaq_frames = []
    for s in stations:
        p = raw_dir / "openaq" / f"{s['station_id']}_openaq_raw.parquet"
        if p.exists():
            oaq_frames.append(pd.read_parquet(p))
    raw_oaq = pd.concat(oaq_frames, ignore_index=True)

    # 2. Clean + resample strictly to hourly UTC grid (NO imputation!)
    cleaned_pm, filter_report = clean_and_resample_hourly(
        raw_oaq,
        start_utc=start_utc,
        end_utc=end_utc,
    )

    # 3. Load reanalysis weather (time t features)
    w_frames = []
    for s in stations:
        p = raw_dir / "weather" / f"{s['station_id']}_weather_archive.parquet"
        if p.exists():
            w_frames.append(pd.read_parquet(p))
    weather = pd.concat(w_frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"])
    weather["ts_utc"] = pd.to_datetime(weather["ts_utc"], utc=True)

    # 4. Load historical forecast weather (target t+h features, plus fallback for last 5 days of ERA5)
    wf_frames = []
    for s in stations:
        p = raw_dir / "weather_forecast" / f"{s['station_id']}_weather_forecast.parquet"
        if p.exists():
            wf_frames.append(pd.read_parquet(p))
    weather_fc = pd.concat(wf_frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"])
    weather_fc["ts_utc"] = pd.to_datetime(weather_fc["ts_utc"], utc=True)

    # 5. Load CAMS PM2.5 / PM10
    cams_frames = []
    for s in stations:
        p = raw_dir / "cams" / f"{s['station_id']}_cams.parquet"
        if p.exists():
            cams_frames.append(pd.read_parquet(p))
    cams = pd.concat(cams_frames, ignore_index=True).drop_duplicates(subset=["station_id", "ts_utc"])
    cams["ts_utc"] = pd.to_datetime(cams["ts_utc"], utc=True)

    # 6. Load NASA FIRMS daily fire counts & total FRP
    fires_path = raw_dir / "fires" / "firms_daily.parquet"
    fires = pd.read_parquet(fires_path)
    fires["date_utc"] = pd.to_datetime(fires["date_utc"], utc=True).dt.floor("D")
    fires = fires.sort_values("date_utc").reset_index(drop=True)
    # Shift by 1 day so at any hour of day d, we ONLY use fires already observed through day d-1 (zero leakage!)
    fires["fire_count_1d"] = fires["fire_count"].shift(1).fillna(0.0)
    fires["fire_frp_1d"] = fires["total_frp"].shift(1).fillna(0.0)
    fires["fire_count_3d"] = fires["fire_count_1d"].rolling(3, min_periods=1).sum()
    fires["fire_frp_3d"] = fires["fire_frp_1d"].rolling(3, min_periods=1).sum()
    fires["fire_count_7d"] = fires["fire_count_1d"].rolling(7, min_periods=1).sum()
    fires["fire_frp_7d"] = fires["fire_frp_1d"].rolling(7, min_periods=1).sum()
    fire_cols = [
        "date_utc", "fire_count_1d", "fire_frp_1d",
        "fire_count_3d", "fire_frp_3d", "fire_count_7d", "fire_frp_7d",
    ]

    # 7. Join onto cleaned hourly grid
    ds = cleaned_pm.merge(weather, on=["station_id", "ts_utc"], how="left")
    # Fill ERA5's 5-day tail lag for time-t weather with weather_forecast ONLY where ERA5 is missing
    wf_fill_cols = [
        "temperature_2m", "relative_humidity_2m", "dew_point_2m",
        "surface_pressure", "wind_speed_10m", "wind_direction_10m",
        "precipitation", "cloud_cover",
    ]
    wf_tmp = weather_fc[["station_id", "ts_utc"] + wf_fill_cols].rename(
        columns={c: f"_wf_{c}" for c in wf_fill_cols}
    )
    ds = ds.merge(wf_tmp, on=["station_id", "ts_utc"], how="left")
    for c in wf_fill_cols:
        ds[c] = ds[c].combine_first(ds[f"_wf_{c}"])
        ds = ds.drop(columns=[f"_wf_{c}"])

    ds = ds.merge(cams, on=["station_id", "ts_utc"], how="left")
    ds["date_utc"] = ds["ts_utc"].dt.floor("D")
    ds = ds.merge(fires[fire_cols], on="date_utc", how="left").drop(columns=["date_utc"])

    ds = ds.sort_values(["station_id", "ts_utc"]).reset_index(drop=True)
    assert not ds.duplicated(subset=["station_id", "ts_utc"]).any(), "Duplicate (station_id, ts_utc)!"

    clean_dir.mkdir(parents=True, exist_ok=True)
    ds.to_parquet(clean_dir / "dataset.parquet", index=False)
    weather_fc.to_parquet(clean_dir / "weather_forecast.parquet", index=False)

    # 8. Write data quality report
    _write_data_report(ds, filter_report, stations, report_path)
    print(f"Saved clean dataset: {len(ds):,} rows × {len(ds.columns)} cols -> {clean_dir / 'dataset.parquet'}")
    print(f"Saved report -> {report_path}")
    return ds, weather_fc


def _write_data_report(ds: pd.DataFrame, filter_report: dict, stations: list[dict], report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    st_names = {s["station_id"]: s["name"] for s in stations}
    lines = [
        "# Phase 3 — Data Quality & Coverage Report",
        "",
        f"- **Date range (UTC):** `{ds['ts_utc'].min()}` → `{ds['ts_utc'].max()}`",
        f"- **Total rows:** `{len(ds):,}` (no duplicate `(station_id, ts_utc)` pairs)",
        f"- **Columns:** `{len(ds.columns)}`",
        "",
        "## Station Summary & Filter Counts",
        "",
        "| Station | Name | Total Hours | Valid Hours | Missing % | Neg | >=999 | Zero Run (>3h) | Stuck (>=6h) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sid, sdf in ds.groupby("station_id", sort=True):
        st = filter_report.get(sid, {})
        tot = len(sdf)
        valid = int((sdf["is_missing"] == 0).sum())
        miss_pct = 100.0 * (1.0 - valid / tot) if tot else 0.0
        lines.append(
            f"| `{sid}` | {st_names.get(sid, sid)} | {tot:,} | {valid:,} | {miss_pct:.1f}% | "
            f"{st.get('dropped_negative', 0)} | {st.get('dropped_ge_999', 0)} | "
            f"{st.get('dropped_zero_run', 0)} | {st.get('dropped_stuck_run', 0)} |"
        )

    # Monthly missing rate pivot
    ds_m = ds.assign(month=ds["ts_utc"].dt.strftime("%Y-%m"))
    piv = ds_m.pivot_table(index="month", columns="station_id", values="is_missing", aggfunc="mean") * 100.0
    lines.extend(["", "## Missing Rate (%) by Month", ""])
    cols = list(piv.columns)
    lines.append("| Month | " + " | ".join(cols) + " |")
    lines.append("|---|" + "|".join(["---:"] * len(cols)) + "|")
    for month, row in piv.iterrows():
        vals = " | ".join(f"{row[c]:.1f}%" for c in cols)
        lines.append(f"| `{month}` | {vals} |")

    report_path.write_text("\n".join(lines) + "\n")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--clean-dir", default="data/clean")
    parser.add_argument("--report", default="reports/data_report.md")
    parser.add_argument("--skip-s3", action="store_true")
    args = parser.parse_args()

    stations_cfg = json.loads(Path("config/stations.json").read_text())
    build_clean_dataset(Path(args.raw_dir), Path(args.clean_dir), stations_cfg, Path(args.report))

    if not args.skip_s3:
        bucket = os.environ["S3_BUCKET"]
        region = os.environ.get("AWS_REGION", "ap-south-1")
        s3 = boto3.client("s3", region_name=region)
        for name in ["dataset.parquet", "weather_forecast.parquet"]:
            s3.upload_file(str(Path(args.clean_dir) / name), bucket, f"clean/{name}")
        print(f"Uploaded clean datasets to s3://{bucket}/clean/")


if __name__ == "__main__":
    main()
