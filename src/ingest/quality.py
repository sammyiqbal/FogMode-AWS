"""Data quality filters for PM2.5 station readings (DataMeet / CEEW rules).

Rules from plan.md:
1. Store all timestamps in UTC; convert to IST only at display time.
2. Drop (set to NaN) values < 0 (negative).
3. Drop values >= 999 (sentinel/malfunction values).
4. Drop 0 when repeated for more than 3 consecutive hours (4+ hours in a row).
5. Drop identical non-missing values repeated for 6 or more consecutive hours (stuck sensor).
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class FilterStats:
    total_rows: int = 0
    dropped_negative: int = 0
    dropped_ge_999: int = 0
    dropped_zero_run: int = 0
    dropped_stuck_run: int = 0

    @property
    def total_dropped(self) -> int:
        return (
            self.dropped_negative
            + self.dropped_ge_999
            + self.dropped_zero_run
            + self.dropped_stuck_run
        )

    def to_dict(self) -> dict[str, int]:
        return {
            "total_rows": self.total_rows,
            "dropped_negative": self.dropped_negative,
            "dropped_ge_999": self.dropped_ge_999,
            "dropped_zero_run": self.dropped_zero_run,
            "dropped_stuck_run": self.dropped_stuck_run,
            "total_dropped": self.total_dropped,
        }


def ensure_utc(series: pd.Series) -> pd.Series:
    """Parse timestamps and enforce UTC timezone."""
    ts = pd.to_datetime(series, utc=True, errors="coerce")
    return ts


def _consecutive_run_lengths(series: pd.Series) -> pd.Series:
    """Return the length of the contiguous identical-value run each row belongs to.

    Assumes the series is already sorted by hourly timestamp for a single station.
    Missing values (NaN) never belong to a run (length 0).
    """
    is_na = series.isna()
    # Mark a new group whenever value changes OR na status changes
    changed = (series != series.shift(1)) | (is_na != is_na.shift(1))
    group_id = changed.cumsum()
    run_len = series.groupby(group_id).transform("size")
    return run_len.where(~is_na, 0)


def filter_station_pm25(
    df: pd.DataFrame,
    value_col: str = "pm25",
    ts_col: str = "ts_utc",
    max_valid: float = 999.0,
    max_consecutive_zeros: int = 3,
    max_consecutive_identical: int = 5,
) -> tuple[pd.DataFrame, FilterStats]:
    """Apply quality filters to a single station's hourly PM2.5 DataFrame.

    Returns a copy with invalid values replaced by NaN, a `quality_flag` column,
    and FilterStats summarizing how many rows were flagged by each rule.
    """
    out = df.copy()
    out[ts_col] = ensure_utc(out[ts_col])
    out = out.sort_values(ts_col).reset_index(drop=True)
    out[value_col] = pd.to_numeric(out[value_col], errors="coerce")

    vals = out[value_col].copy()
    flags = pd.Series("ok", index=out.index, dtype="object")
    stats = FilterStats(total_rows=len(out))

    # Rule 1: negative values
    neg_mask = vals.notna() & (vals < 0)
    stats.dropped_negative = int(neg_mask.sum())
    vals = vals.mask(neg_mask, np.nan)
    flags = flags.mask(neg_mask, "negative")

    # Rule 2: >= 999 sentinel/malfunction values
    high_mask = vals.notna() & (vals >= max_valid)
    stats.dropped_ge_999 = int(high_mask.sum())
    vals = vals.mask(high_mask, np.nan)
    flags = flags.mask(high_mask, "ge_999")

    # Evaluate run lengths on hourly-aligned index gaps by checking ts diff == 1h
    is_contiguous = out[ts_col].diff().eq(pd.Timedelta(hours=1))
    # Break runs wherever there is a gap > 1 hour or missing value
    vals_is_na = vals.isna()
    new_group = (vals != vals.shift(1)) | (vals_is_na != vals_is_na.shift(1)) | (~is_contiguous)
    group_id = new_group.cumsum()
    run_len = vals.groupby(group_id).transform("size").where(~vals_is_na, 0)

    # Rule 3: zero for > max_consecutive_zeros (default 3 => drop runs of 4+)
    zero_run_mask = vals.notna() & (vals == 0) & (run_len > max_consecutive_zeros)
    stats.dropped_zero_run = int(zero_run_mask.sum())
    vals = vals.mask(zero_run_mask, np.nan)
    flags = flags.mask(zero_run_mask, "zero_run")

    # Rule 4: identical value for >= 6 consecutive hours (> max_consecutive_identical)
    stuck_mask = vals.notna() & (run_len > max_consecutive_identical)
    stats.dropped_stuck_run = int(stuck_mask.sum())
    vals = vals.mask(stuck_mask, np.nan)
    flags = flags.mask(stuck_mask, "stuck_sensor")

    flags = flags.mask(out[value_col].isna(), "missing")
    out[value_col] = vals
    out["quality_flag"] = flags
    return out, stats


def clean_and_resample_hourly(
    df: pd.DataFrame,
    start_utc: str | pd.Timestamp | None = None,
    end_utc: str | pd.Timestamp | None = None,
    max_valid: float = 999.0,
    max_consecutive_zeros: int = 3,
    max_consecutive_identical: int = 5,
) -> tuple[pd.DataFrame, dict[str, dict[str, int]]]:
    """Clean all stations, deduplicate (station_id, ts_utc), and resample to hourly UTC grid.

    Does NOT impute missing values — marks missing hours with `is_missing = 1`.
    """
    required = {"station_id", "ts_utc", "pm25"}
    missing_cols = required - set(df.columns)
    if missing_cols:
        raise ValueError(f"Missing required columns: {sorted(missing_cols)}")

    work = df.copy()
    work["ts_utc"] = ensure_utc(work["ts_utc"]).dt.floor("h")
    if "source_ts_utc" not in work.columns:
        work["source_ts_utc"] = work["ts_utc"]
    else:
        work["source_ts_utc"] = ensure_utc(work["source_ts_utc"])

    # Drop duplicate (station_id, ts_utc), keeping latest source_ts_utc
    work = work.dropna(subset=["ts_utc"]).sort_values(["station_id", "ts_utc", "source_ts_utc"])
    work = work.drop_duplicates(subset=["station_id", "ts_utc"], keep="last")

    t_min = pd.Timestamp(start_utc, tz="UTC") if start_utc is not None else work["ts_utc"].min()
    t_max = pd.Timestamp(end_utc, tz="UTC") if end_utc is not None else work["ts_utc"].max()
    if t_min.tzinfo is None:
        t_min = t_min.tz_localize("UTC")
    if t_max.tzinfo is None:
        t_max = t_max.tz_localize("UTC")
    hourly_grid = pd.date_range(t_min.floor("h"), t_max.floor("h"), freq="h", tz="UTC")

    cleaned_frames: list[pd.DataFrame] = []
    report: dict[str, dict[str, int]] = {}

    for station_id, sdf in work.groupby("station_id", sort=True):
        full = pd.DataFrame({"ts_utc": hourly_grid}).merge(
            sdf[["ts_utc", "pm25", "source_ts_utc"]],
            on="ts_utc",
            how="left",
        )
        full["station_id"] = str(station_id)
        cleaned, stats = filter_station_pm25(
            full,
            value_col="pm25",
            ts_col="ts_utc",
            max_valid=max_valid,
            max_consecutive_zeros=max_consecutive_zeros,
            max_consecutive_identical=max_consecutive_identical,
        )
        cleaned["is_missing"] = cleaned["pm25"].isna().astype("int8")
        cleaned_frames.append(
            cleaned[["station_id", "ts_utc", "pm25", "source_ts_utc", "is_missing", "quality_flag"]]
        )
        report[str(station_id)] = stats.to_dict()

    if not cleaned_frames:
        empty = pd.DataFrame(
            columns=["station_id", "ts_utc", "pm25", "source_ts_utc", "is_missing", "quality_flag"]
        )
        return empty, report

    result = pd.concat(cleaned_frames, ignore_index=True)
    assert not result.duplicated(subset=["station_id", "ts_utc"]).any(), (
        "Duplicate (station_id, ts_utc) pairs remain after resampling!"
    )
    return result, report
