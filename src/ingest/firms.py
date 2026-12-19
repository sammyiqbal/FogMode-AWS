"""NASA FIRMS VIIRS satellite fire hotspot client & daily aggregator."""

from __future__ import annotations

import io
import os
import time
import pandas as pd
import requests

FIRMS_AREA_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
# Punjab, Haryana, and Delhi bounding box: west, south, east, north
DEFAULT_BBOX = "73,27,79,32"


def fetch_firms_csv(
    map_key: str | None = None,
    source: str = "VIIRS_SNPP_NRT",
    bbox: str = DEFAULT_BBOX,
    day_range: int = 3,
    date: str | None = None,
    timeout: int = 60,
    max_retries: int = 3,
) -> pd.DataFrame:
    """Fetch FIRMS hotspot detections CSV for a 1..10 day window.

    Use `_SP` (Standard Processing, e.g. VIIRS_SNPP_SP) for older historical dates,
    and `_NRT` (Near Real-Time) for recent/live pulls.
    """
    key = map_key or os.environ.get("FIRMS_MAP_KEY") or os.environ.get("FIRMS_KEY")
    if not key:
        raise ValueError("FIRMS_MAP_KEY is required for NASA FIRMS API calls.")
    if not (1 <= day_range <= 5):
        raise ValueError("FIRMS DAY_RANGE must be between 1 and 5 (current API limit).")

    url = f"{FIRMS_AREA_BASE}/{key}/{source}/{bbox}/{day_range}"
    if date:
        url = f"{url}/{date}"

    backoff = 2.0
    for attempt in range(max_retries):
        resp = requests.get(url, timeout=timeout)
        if resp.status_code in (429, 500, 502, 503, 504):
            if attempt == max_retries - 1:
                raise RuntimeError(f"FIRMS HTTP {resp.status_code} for {source} day_range={day_range} date={date}")
            time.sleep(backoff)
            backoff *= 2
            continue
        if not resp.ok:
            raise RuntimeError(
                f"FIRMS HTTP {resp.status_code} for {source} day_range={day_range} date={date}: {resp.text[:160]}"
            )
        text = resp.text.strip()
        if not text or text.lower().startswith("invalid"):
            raise RuntimeError(f"NASA FIRMS API returned unexpected response: {text[:200]}")
        return pd.read_csv(io.StringIO(text))
    raise RuntimeError(f"Failed FIRMS request for {source} day_range={day_range} date={date}")


def aggregate_daily_fires(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate hotspot rows to daily fire_count and total_frp (UTC date)."""
    if df.empty or "acq_date" not in df.columns:
        return pd.DataFrame(columns=["date_utc", "fire_count", "total_frp"])

    work = df.copy()
    work["date_utc"] = pd.to_datetime(work["acq_date"], utc=True).dt.floor("D")
    work["frp"] = pd.to_numeric(work.get("frp", 0.0), errors="coerce").fillna(0.0)
    daily = (
        work.groupby("date_utc", as_index=False)
        .agg(fire_count=("frp", "size"), total_frp=("frp", "sum"))
        .sort_values("date_utc")
        .reset_index(drop=True)
    )
    return daily
