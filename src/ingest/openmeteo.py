"""Open-Meteo client (no API key required): Archive, Historical Forecast, Forecast, and CAMS."""

from __future__ import annotations

import time
from typing import Any
import pandas as pd
import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HIST_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
LIVE_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

ARCHIVE_WEATHER_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "surface_pressure",
    "wind_speed_10m",
    "wind_direction_10m",
    "precipitation",
    "cloud_cover",
]

FORECAST_WEATHER_VARS = ARCHIVE_WEATHER_VARS + [
    "boundary_layer_height",
    "visibility",
]

CAMS_VARS = ["pm2_5", "pm10"]


def _request_json(url: str, params: dict[str, Any], timeout: int = 60, max_retries: int = 4) -> dict[str, Any]:
    backoff = 2.0
    for attempt in range(max_retries):
        resp = requests.get(url, params=params, timeout=timeout)
        if resp.status_code in (429, 500, 502, 503, 504):
            if attempt == max_retries - 1:
                resp.raise_for_status()
            time.sleep(backoff)
            backoff *= 2
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Failed request to {url}")


def _hourly_to_df(payload: dict[str, Any], station_id: str | None = None) -> pd.DataFrame:
    hourly = payload.get("hourly", {})
    if not hourly or "time" not in hourly:
        return pd.DataFrame()
    df = pd.DataFrame(hourly)
    df = df.rename(columns={"time": "ts_utc"})
    df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
    if station_id is not None:
        df.insert(0, "station_id", str(station_id))
    return df


def fetch_archive_weather(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    station_id: str | None = None,
) -> pd.DataFrame:
    """Fetch ERA5/IFS hourly historical weather reanalysis (always UTC)."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(ARCHIVE_WEATHER_VARS),
        "timezone": "UTC",
    }
    return _hourly_to_df(_request_json(ARCHIVE_URL, params), station_id=station_id)


def fetch_historical_forecast(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    station_id: str | None = None,
) -> pd.DataFrame:
    """Fetch archived past weather forecasts as issued (use for target-time t+h training features)."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(FORECAST_WEATHER_VARS),
        "timezone": "UTC",
    }
    return _hourly_to_df(_request_json(HIST_FORECAST_URL, params), station_id=station_id)


def fetch_live_forecast(
    lat: float,
    lon: float,
    forecast_days: int = 3,
    past_days: int = 3,
    station_id: str | None = None,
) -> pd.DataFrame:
    """Fetch live hourly weather forecast (inference inputs + recent context)."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join(FORECAST_WEATHER_VARS),
        "forecast_days": forecast_days,
        "past_days": past_days,
        "timezone": "UTC",
    }
    return _hourly_to_df(_request_json(LIVE_FORECAST_URL, params), station_id=station_id)


def fetch_cams_air_quality(
    lat: float,
    lon: float,
    start_date: str | None = None,
    end_date: str | None = None,
    forecast_days: int = 3,
    past_days: int = 5,
    station_id: str | None = None,
) -> pd.DataFrame:
    """Fetch CAMS PM2.5/PM10 from Open-Meteo Air Quality API (interpolated to hourly, UTC)."""
    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lon,
        "hourly": ",".join(CAMS_VARS),
        "timezone": "UTC",
    }
    if start_date and end_date:
        params["start_date"] = start_date
        params["end_date"] = end_date
    else:
        params["forecast_days"] = forecast_days
        params["past_days"] = past_days

    df = _hourly_to_df(_request_json(AIR_QUALITY_URL, params), station_id=station_id)
    if not df.empty:
        df = df.rename(columns={"pm2_5": "cams_pm25", "pm10": "cams_pm10"})
    return df
