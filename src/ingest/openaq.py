"""OpenAQ API v3 and public S3 archive client (rate-limit safe)."""

from __future__ import annotations

import os
import time
from typing import Any
import requests
import pandas as pd

OPENAQ_BASE_URL = "https://api.openaq.org/v3"
OPENAQ_ARCHIVE_BUCKET = "s3://openaq-data-archive/records/csv.gz"


class OpenAQClient:
    """Lightweight OpenAQ API v3 client with exponential backoff on HTTP 429."""

    def __init__(self, api_key: str | None = None, timeout: int = 30, max_retries: int = 4):
        self.api_key = api_key or os.environ.get("OPENAQ_API_KEY") or os.environ.get("OPENAQ_KEY")
        if not self.api_key:
            raise ValueError("OPENAQ_API_KEY is required for OpenAQ API v3 calls.")
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({"X-API-Key": self.api_key})

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{OPENAQ_BASE_URL}{path}"
        backoff = 2.0
        for attempt in range(self.max_retries):
            resp = self.session.get(url, params=params, timeout=self.timeout)
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", backoff))
                if attempt == self.max_retries - 1:
                    resp.raise_for_status()
                time.sleep(max(1.0, retry_after))
                backoff *= 2
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError(f"Failed OpenAQ request after {self.max_retries} attempts: {url}")

    def get_parameters(self) -> list[dict[str, Any]]:
        data = self._get("/parameters", {"limit": 100})
        return data.get("results", [])

    def find_pm25_parameter_id(self) -> int:
        for param in self.get_parameters():
            if str(param.get("name", "")).lower() == "pm25":
                return int(param["id"])
        return 2  # documented default

    def find_locations(
        self,
        lat: float,
        lon: float,
        radius_m: int = 25000,
        parameters_id: int = 2,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        data = self._get(
            "/locations",
            {
                "coordinates": f"{lat},{lon}",
                "radius": radius_m,
                "parameters_id": parameters_id,
                "limit": limit,
            },
        )
        return data.get("results", [])

    def get_sensor_hours(
        self,
        sensor_id: int,
        datetime_from: str,
        datetime_to: str,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page = 1
        while True:
            data = self._get(
                f"/sensors/{sensor_id}/hours",
                {
                    "datetime_from": datetime_from,
                    "datetime_to": datetime_to,
                    "limit": limit,
                    "page": page,
                },
            )
            batch = data.get("results", [])
            if not batch:
                break
            results.extend(batch)
            meta = data.get("meta", {})
            found = meta.get("found")
            if isinstance(found, int) and len(results) >= found:
                break
            if len(batch) < limit:
                break
            page += 1
            time.sleep(1.05)  # stay comfortably under 60 req/min
        return results

    def get_location_latest(self, location_id: int) -> list[dict[str, Any]]:
        data = self._get(f"/locations/{location_id}/latest")
        return data.get("results", [])


def sensor_hours_to_df(station_id: str, records: list[dict[str, Any]]) -> pd.DataFrame:
    """Convert OpenAQ `/v3/sensors/{id}/hours` JSON records into standard UTC DataFrame."""
    rows = []
    for r in records:
        period = r.get("period", {}) or {}
        dt_from = (period.get("datetimeFrom") or {}).get("utc")
        dt_to = (period.get("datetimeTo") or {}).get("utc")
        value = r.get("value")
        rows.append(
            {
                "station_id": str(station_id),
                "ts_utc": dt_from or dt_to,
                "source_ts_utc": dt_to or dt_from,
                "pm25": value,
            }
        )
    if not rows:
        return pd.DataFrame(columns=["station_id", "ts_utc", "source_ts_utc", "pm25"])
    df = pd.DataFrame(rows)
    df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True, errors="coerce")
    df["source_ts_utc"] = pd.to_datetime(df["source_ts_utc"], utc=True, errors="coerce")
    return df
