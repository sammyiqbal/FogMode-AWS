"""Unit tests for freshness and distance weighting (src/features/freshness.py)."""

import math
from src.features.freshness import (
    bearing_degrees,
    confidence_label,
    confidence_score,
    fuse_weighted_values,
    haversine_km,
    station_weight,
    upwind_alignment,
)


def test_fresh_near_vs_old_far():
    near_fresh = station_weight(age_hours=0.1, distance_km=0.5)
    far_old = station_weight(age_hours=6.0, distance_km=25.0)
    assert near_fresh > 0.9
    assert far_old < 0.05
    assert near_fresh >= 0.0
    assert far_old >= 0.0


def test_weights_never_negative():
    for age in [-5, 0, 1, 100]:
        for dist in [-2, 0, 10, 500]:
            assert station_weight(age, dist) >= 0.0


def test_confidence_bands():
    assert confidence_score([0.9, 0.5]) == 1.0
    assert confidence_label(0.82) == "High"
    assert confidence_label(0.55) == "Medium"
    assert confidence_label(0.25) == "Low"


def test_fusion_prefers_fresh_near_station():
    fused, conf, weights = fuse_weighted_values(
        values=[50.0, 200.0],
        ages_hours=[0.2, 6.0],
        distances_km=[1.0, 20.0],
    )
    assert fused is not None
    assert fused < 60.0  # dominated by fresh near station (50)
    assert conf > 0.7
    assert weights[0] > weights[1]


def test_fusion_skips_missing():
    fused, conf, weights = fuse_weighted_values(
        values=[None, 100.0],
        ages_hours=[0.0, 1.0],
        distances_km=[0.5, 2.0],
    )
    assert fused is not None
    assert math.isclose(fused, 100.0)
    assert weights[0] == 0.0
    assert conf > 0.4


def test_haversine_and_upwind():
    # Approx 0 distance for identical points
    assert haversine_km(28.99, 77.02, 28.99, 77.02) < 1e-6
    # Neighbour directly North (bearing ~0°); wind blowing FROM North (0°) -> alignment 1.0
    b = bearing_degrees(28.99, 77.02, 29.10, 77.02)
    assert abs(b - 0.0) < 1.0
    assert math.isclose(upwind_alignment(0.0, b), 1.0, abs_tol=1e-2)
    # Wind blowing FROM South (180°) -> downwind, alignment 0.0
    assert math.isclose(upwind_alignment(180.0, b), 0.0, abs_tol=1e-2)
