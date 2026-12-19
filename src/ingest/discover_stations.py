"""Phase 1: Discover Delhi-NCR PM2.5 stations via OpenAQ API v3 and check S3 archive coverage."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
import subprocess

from dotenv import load_dotenv
import pandas as pd

from src.features.freshness import haversine_km
from src.ingest.openaq import OpenAQClient

ANCHORS = {
    "Sonipat": (28.99, 77.02),
    "Delhi_North": (28.74, 77.15),
    "Gurugram": (28.46, 77.03),
    "Noida": (28.54, 77.39),
}


def check_s3_winter_days(location_id: int, years: list[int]) -> dict[int, int]:
    """Count daily archive objects available on OpenAQ public S3 for Oct-Mar in given years."""
    counts: dict[int, int] = {}
    for yr in years:
        prefix = f"s3://openaq-data-archive/records/csv.gz/locationid={location_id}/year={yr}/"
        cmd = [
            "aws", "s3", "ls", "--no-sign-request", "--region", "us-east-1",
            "--recursive", prefix,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not res.stdout.strip():
            counts[yr] = 0
            continue
        # Count files in months 01, 02, 03, 10, 11, 12
        winter_months = {"month=01", "month=02", "month=03", "month=10", "month=11", "month=12"}
        day_files = [
            line for line in res.stdout.splitlines()
            if line.strip().endswith(".csv.gz") and any(m in line for m in winter_months)
        ]
        counts[yr] = len(day_files)
    return counts


def main():
    load_dotenv()
    client = OpenAQClient()
    pm25_id = client.find_pm25_parameter_id()
    print(f"Confirmed PM2.5 parameters_id = {pm25_id}")

    seen: dict[int, dict] = {}
    for anchor_name, (lat, lon) in ANCHORS.items():
        locs = client.find_locations(lat, lon, radius_m=25000, parameters_id=pm25_id, limit=100)
        print(f"Anchor {anchor_name} ({lat}, {lon}): {len(locs)} locations")
        for loc in locs:
            loc_id = int(loc["id"])
            if loc_id in seen:
                seen[loc_id]["anchors"].append(anchor_name)
                continue
            coords = loc.get("coordinates") or {}
            if coords.get("latitude") is None or coords.get("longitude") is None:
                continue
            pm25_sensors = [
                s for s in (loc.get("sensors") or [])
                if (s.get("parameter") or {}).get("name", "").lower() == "pm25"
            ]
            if not pm25_sensors:
                continue
            dt_first = (loc.get("datetimeFirst") or {}).get("utc", "")
            dt_last = (loc.get("datetimeLast") or {}).get("utc", "")
            provider = (loc.get("provider") or {}).get("name", "")
            licenses = [l.get("name", "") for l in (loc.get("licenses") or [])]
            seen[loc_id] = {
                "location_id": loc_id,
                "name": loc.get("name", ""),
                "locality": loc.get("locality", ""),
                "lat": float(coords["latitude"]),
                "lon": float(coords["longitude"]),
                "sensor_id": int(pm25_sensors[0]["id"]),
                "sensor_count_pm25": len(pm25_sensors),
                "datetime_first": dt_first,
                "datetime_last": dt_last,
                "provider": provider,
                "licenses": "; ".join(licenses),
                "anchors": [anchor_name],
                "dist_to_sonipat_km": round(haversine_km(28.99, 77.02, float(coords["latitude"]), float(coords["longitude"])), 2),
            }
        time.sleep(0.5)

    df = pd.DataFrame(seen.values())
    df["anchors"] = df["anchors"].apply(lambda a: ",".join(a))
    # Keep stations that started on or before 2024-01-01 and reported in 2026 (live + multi-winter history)
    df["first_dt"] = pd.to_datetime(df["datetime_first"], utc=True, errors="coerce")
    df["last_dt"] = pd.to_datetime(df["datetime_last"], utc=True, errors="coerce")
    active = df[
        (df["first_dt"] <= pd.Timestamp("2024-01-01T00:00:00Z"))
        & (df["last_dt"] >= pd.Timestamp("2026-10-01T00:00:00Z"))
    ].copy()
    print(f"\nTotal unique PM2.5 locations: {len(df)}")
    print(f"Active with history <= 2024-01-01 and reporting >= 2026-10-01: {len(active)}")

    # Save full candidate list
    out_dir = Path("data/discovery")
    out_dir.mkdir(parents=True, exist_ok=True)
    df.drop(columns=["first_dt", "last_dt"]).sort_values("dist_to_sonipat_km").to_csv(
        out_dir / "all_candidates.csv", index=False
    )

    # Print Sonipat-nearest active stations + sample across anchors
    print("\n--- Active candidates near Sonipat (<30 km) ---")
    near_sonipat = active[active["dist_to_sonipat_km"] < 30].sort_values("dist_to_sonipat_km")
    print(near_sonipat[["location_id", "sensor_id", "name", "dist_to_sonipat_km", "datetime_first", "datetime_last", "provider"]].to_string(index=False))

    print("\n--- Active candidates per anchor (top 6 each) ---")
    for anchor_name in ANCHORS:
        sub = active[active["anchors"].str.contains(anchor_name)].sort_values("dist_to_sonipat_km").head(8)
        print(f"\n[{anchor_name}] ({len(active[active['anchors'].str.contains(anchor_name)])} total active)")
        print(sub[["location_id", "sensor_id", "name", "lat", "lon", "dist_to_sonipat_km", "datetime_first", "datetime_last", "provider"]].to_string(index=False))

    active.drop(columns=["first_dt", "last_dt"]).sort_values("dist_to_sonipat_km").to_csv(
        out_dir / "active_candidates.csv", index=False
    )


if __name__ == "__main__":
    main()
