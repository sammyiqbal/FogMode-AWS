"""Unit tests for zero-lookahead leakage and feature column consistency."""

import numpy as np
import pandas as pd

from src.features.build_features import add_v13_features, build_stacked_dataset, compute_base_station_features


def _make_synthetic_dataset(n_hours: int = 100):
    ts = pd.date_range("2026-01-01T00:00:00Z", periods=n_hours, freq="h", tz="UTC")
    rows = []
    for sid, base_pm in [("S1", 120.0), ("S2", 100.0)]:
        for i, t in enumerate(ts):
            rows.append(
                {
                    "station_id": sid,
                    "ts_utc": t,
                    "pm25": base_pm + (i % 24) * 2.0,
                    "source_ts_utc": t,
                    "is_missing": 0,
                    "quality_flag": "ok",
                    "temperature_2m": 15.0,
                    "relative_humidity_2m": 70.0,
                    "dew_point_2m": 10.0,
                    "surface_pressure": 1013.0 + (i % 5) * 0.2,
                    "wind_speed_10m": 3.0,
                    "wind_direction_10m": 315.0,
                    "precipitation": 0.0,
                    "cloud_cover": 20.0,
                    "cams_pm25": 110.0,
                    "cams_pm10": 150.0,
                    "fire_count_1d": 10.0,
                    "fire_frp_1d": 50.0,
                    "fire_count_3d": 30.0,
                    "fire_frp_3d": 150.0,
                    "fire_count_7d": 70.0,
                    "fire_frp_7d": 350.0,
                }
            )
    df = pd.DataFrame(rows)
    wf = df[["station_id", "ts_utc", "temperature_2m", "relative_humidity_2m", "dew_point_2m",
             "surface_pressure", "wind_speed_10m", "wind_direction_10m", "precipitation", "cloud_cover"]].copy()
    wf["boundary_layer_height"] = 400.0
    wf["visibility"] = 2500.0
    meta = [
        {"station_id": "S1", "lat": 29.02, "lon": 77.06},
        {"station_id": "S2", "lat": 28.82, "lon": 77.10},
    ]
    return df, wf, meta


def test_no_lookahead_leakage():
    df, wf, meta = _make_synthetic_dataset(80)
    cutoff = pd.Timestamp("2026-01-02T12:00:00Z")

    base_orig = compute_base_station_features(df, stations_meta=meta)

    # Corrupt ALL pm25, weather, and neighbour values strictly AFTER cutoff
    df_mut = df.copy()
    future_mask = df_mut["ts_utc"] > cutoff
    df_mut.loc[future_mask, "pm25"] = 999.0
    df_mut.loc[future_mask, "temperature_2m"] = -50.0
    df_mut.loc[future_mask, "wind_speed_10m"] = 99.0
    df_mut.loc[future_mask, "wind_direction_10m"] = 90.0

    base_mut = compute_base_station_features(df_mut, stations_meta=meta)

    # Every feature at ts_utc <= cutoff MUST remain bit-for-bit identical!
    o = base_orig[base_orig["ts_utc"] <= cutoff].reset_index(drop=True)
    m = base_mut[base_mut["ts_utc"] <= cutoff].reset_index(drop=True)

    meta_cols = {"station_id", "ts_utc", "source_ts_utc", "quality_flag"}
    for col in o.columns:
        if col in meta_cols:
            continue
        np.testing.assert_allclose(
            o[col].to_numpy(dtype=float),
            m[col].to_numpy(dtype=float),
            equal_nan=True,
            err_msg=f"LEAKAGE detected in column: {col}",
        )


def test_train_and_inference_columns_match():
    df, wf, meta = _make_synthetic_dataset(80)
    base = compute_base_station_features(df, stations_meta=meta)
    train_stacked = build_stacked_dataset(base, wf, horizons=[6, 12], include_target=True)
    infer_stacked = build_stacked_dataset(base, wf, horizons=[6, 12], include_target=False)

    drop_meta = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}
    train_cols = [c for c in train_stacked.columns if c not in drop_meta]
    infer_cols = [c for c in infer_stacked.columns if c not in drop_meta]
    assert train_cols == infer_cols


def test_v13_features_no_future_pm25_leakage():
    df, wf, meta = _make_synthetic_dataset(120)
    cutoff = pd.Timestamp("2026-01-03T12:00:00Z")

    base_orig = compute_base_station_features(df, stations_meta=meta)
    st_orig = add_v13_features(
        build_stacked_dataset(base_orig, wf, horizons=[6, 12, 24, 48], include_target=False),
        df,
    )

    # Corrupt ALL pm25 strictly AFTER cutoff
    df_mut = df.copy()
    df_mut.loc[df_mut["ts_utc"] > cutoff, "pm25"] = 999.0
    base_mut = compute_base_station_features(df_mut, stations_meta=meta)
    st_mut = add_v13_features(
        build_stacked_dataset(base_mut, wf, horizons=[6, 12, 24, 48], include_target=False),
        df_mut,
    )

    o = st_orig[st_orig["ts_utc"] <= cutoff].reset_index(drop=True)
    m = st_mut[st_mut["ts_utc"] <= cutoff].reset_index(drop=True)
    meta_cols = {"station_id", "ts_utc", "target_ts_utc"}
    for col in o.columns:
        if col in meta_cols:
            continue
        np.testing.assert_allclose(
            o[col].to_numpy(dtype=float),
            m[col].to_numpy(dtype=float),
            equal_nan=True,
            err_msg=f"v1.3 LEAKAGE detected in column: {col}",
        )


def test_v13_train_and_inference_columns_match():
    df, wf, meta = _make_synthetic_dataset(100)
    base = compute_base_station_features(df, stations_meta=meta)
    tr = add_v13_features(build_stacked_dataset(base, wf, horizons=[6, 12, 24, 48], include_target=True), df)
    inf = add_v13_features(build_stacked_dataset(base, wf, horizons=[6, 12, 24, 48], include_target=False), df)
    drop_meta = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}
    assert [c for c in tr.columns if c not in drop_meta] == [c for c in inf.columns if c not in drop_meta]
