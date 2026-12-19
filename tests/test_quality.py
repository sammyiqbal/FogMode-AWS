"""Unit tests for data quality filters (src/ingest/quality.py)."""

import numpy as np
import pandas as pd

from src.ingest.quality import clean_and_resample_hourly, filter_station_pm25


def _hourly_df(values, start="2025-01-01T00:00:00Z", station_id="S1"):
    ts = pd.date_range(start, periods=len(values), freq="h", tz="UTC")
    return pd.DataFrame({"station_id": station_id, "ts_utc": ts, "pm25": values})


def test_drops_negative_and_999():
    df = _hourly_df([50.0, -5.0, 999.0, 1200.0, 80.0])
    cleaned, stats = filter_station_pm25(df)
    assert cleaned["pm25"].iloc[0] == 50.0
    assert np.isnan(cleaned["pm25"].iloc[1])
    assert np.isnan(cleaned["pm25"].iloc[2])
    assert np.isnan(cleaned["pm25"].iloc[3])
    assert cleaned["pm25"].iloc[4] == 80.0
    assert stats.dropped_negative == 1
    assert stats.dropped_ge_999 == 2


def test_zero_run_rule():
    # 3 zeros in a row are KEPT; 4 zeros in a row are DROPPED
    df_short = _hourly_df([40.0, 0.0, 0.0, 0.0, 45.0])
    c_short, s_short = filter_station_pm25(df_short)
    assert s_short.dropped_zero_run == 0
    assert c_short["pm25"].isna().sum() == 0

    df_long = _hourly_df([40.0, 0.0, 0.0, 0.0, 0.0, 45.0])
    c_long, s_long = filter_station_pm25(df_long)
    assert s_long.dropped_zero_run == 4
    assert c_long["pm25"].iloc[1:5].isna().all()
    assert c_long["pm25"].iloc[0] == 40.0
    assert c_long["pm25"].iloc[5] == 45.0


def test_stuck_sensor_repeated_values():
    # 5 identical values KEPT; 6 identical values DROPPED
    df_five = _hourly_df([10.0, 100.0, 100.0, 100.0, 100.0, 100.0, 20.0])
    c_five, s_five = filter_station_pm25(df_five)
    assert s_five.dropped_stuck_run == 0
    assert c_five["pm25"].isna().sum() == 0

    df_six = _hourly_df([10.0] + [100.0] * 6 + [20.0])
    c_six, s_six = filter_station_pm25(df_six)
    assert s_six.dropped_stuck_run == 6
    assert c_six["pm25"].iloc[1:7].isna().all()
    assert c_six["pm25"].iloc[0] == 10.0
    assert c_six["pm25"].iloc[7] == 20.0


def test_resample_hourly_marks_missing_and_deduplicates():
    raw = pd.DataFrame(
        {
            "station_id": ["S1", "S1", "S1"],
            "ts_utc": [
                "2025-01-01T00:00:00Z",
                "2025-01-01T00:15:00Z",  # duplicate hour -> keep latest source_ts_utc
                "2025-01-01T03:00:00Z",  # gap at 01:00 and 02:00
            ],
            "source_ts_utc": [
                "2025-01-01T00:05:00Z",
                "2025-01-01T00:20:00Z",
                "2025-01-01T03:05:00Z",
            ],
            "pm25": [70.0, 75.0, 90.0],
        }
    )
    res, _ = clean_and_resample_hourly(raw)
    assert len(res) == 4
    assert not res.duplicated(subset=["station_id", "ts_utc"]).any()
    assert res.loc[0, "pm25"] == 75.0
    assert res.loc[1, "is_missing"] == 1
    assert res.loc[2, "is_missing"] == 1
    assert res.loc[3, "pm25"] == 90.0
