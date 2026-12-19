"""Freshness and distance weighting for station-to-ground fusion.

Formula from plan.md (Section 7):
    w_i(t) = exp(-a_i(t) / tau) * exp(-d_i / lambda_km)
    x_hat_g(t) = sum_i(w_i(t) * x_i(t)) / sum_i(w_i(t))
    confidence = min(1.0, sum_i(w_i(t)))

Default starting values: tau = 3.0 hours, lambda_km = 10.0 km.
Confidence bands: High >= 0.7, Medium [0.4, 0.7), Low < 0.4.
"""

from __future__ import annotations

import math
from typing import Sequence


EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lon points in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def bearing_degrees(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial compass bearing (degrees clockwise from North) from point 1 toward point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def station_weight(
    age_hours: float,
    distance_km: float,
    tau_hours: float = 3.0,
    lambda_km: float = 10.0,
) -> float:
    """Compute non-negative exponential freshness * distance weight for one station."""
    if tau_hours <= 0 or lambda_km <= 0:
        raise ValueError("tau_hours and lambda_km must be positive.")
    if not (math.isfinite(age_hours) and math.isfinite(distance_km)):
        return 0.0
    age = max(0.0, float(age_hours))
    dist = max(0.0, float(distance_km))
    return math.exp(-age / tau_hours) * math.exp(-dist / lambda_km)


def confidence_score(weights: Sequence[float]) -> float:
    """Compute ground confidence capped to [0, 1]: min(1, sum(w_i))."""
    total = sum(max(0.0, float(w)) for w in weights if math.isfinite(w))
    return min(1.0, total)


def confidence_label(score: float, high_min: float = 0.7, medium_min: float = 0.4) -> str:
    """Convert numeric confidence score to High / Medium / Low label."""
    if score >= high_min:
        return "High"
    if score >= medium_min:
        return "Medium"
    return "Low"


def fuse_weighted_values(
    values: Sequence[float | None],
    ages_hours: Sequence[float],
    distances_km: Sequence[float],
    tau_hours: float = 3.0,
    lambda_km: float = 10.0,
) -> tuple[float | None, float, list[float]]:
    """Fuse station values into a single ground estimate using freshness & distance weights.

    Returns (fused_value_or_none, confidence, weights).
    """
    if not (len(values) == len(ages_hours) == len(distances_km)):
        raise ValueError("values, ages_hours, and distances_km must have equal length.")

    weights: list[float] = []
    weighted_sum = 0.0
    valid_weight_sum = 0.0

    for val, age, dist in zip(values, ages_hours, distances_km):
        if val is None or not math.isfinite(val):
            weights.append(0.0)
            continue
        w = station_weight(age, dist, tau_hours=tau_hours, lambda_km=lambda_km)
        weights.append(w)
        weighted_sum += w * float(val)
        valid_weight_sum += w

    conf = confidence_score(weights)
    if valid_weight_sum <= 0.0:
        return None, 0.0, weights
    return weighted_sum / valid_weight_sum, conf, weights


def upwind_alignment(wind_from_deg: float, bearing_to_neighbour_deg: float) -> float:
    """Return [0, 1] alignment score indicating how directly wind blows FROM neighbour TO target.

    Open-Meteo `wind_direction_10m` is meteorological direction the wind blows FROM.
    Equals 1.0 when wind blows directly from the neighbour toward the target,
    and 0.0 when perpendicular or downwind.
    """
    diff_rad = math.radians(wind_from_deg - bearing_to_neighbour_deg)
    return max(0.0, math.cos(diff_rad))
