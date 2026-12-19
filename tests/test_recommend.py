"""Unit tests for decision layer verdicts, confidence, edge cases, and non-crossing quantiles."""

from src.inference.recommend import (
    assign_verdict,
    prefer_tied_grounds,
    rank_practice_slots,
    sort_quantiles,
)


def test_verdict_rules_strict():
    assert assign_verdict(55, 85)[0] == "Go"
    assert assign_verdict(60, 90)[0] == "Go"
    # Even if median <= 60, peak q90 > 90 => NOT Go (Light session)
    assert assign_verdict(58, 95)[0] == "Light session"
    assert assign_verdict(62, 84)[0] == "Light session"
    assert assign_verdict(120, 150)[0] == "Light session"
    assert assign_verdict(121, 150)[0] == "Avoid"


def test_sort_quantiles_prevents_crossing_and_negative():
    assert sort_quantiles(120, 90, 100) == (90.0, 100.0, 120.0)
    assert sort_quantiles(-10, 5, 20) == (0.0, 5.0, 20.0)


def test_all_avoid_edge_case():
    hourly = [
        {"ts": "2026-12-20T06:00:00+05:30", "q10": 150, "q50": 200, "q90": 260, "wind_speed_10m": 3},
        {"ts": "2026-12-20T07:00:00+05:30", "q10": 140, "q50": 190, "q90": 250, "wind_speed_10m": 4},
        {"ts": "2026-12-20T15:00:00+05:30", "q10": 120, "q50": 150, "q90": 190, "wind_speed_10m": 10},
        {"ts": "2026-12-20T16:00:00+05:30", "q10": 115, "q50": 145, "q90": 185, "wind_speed_10m": 11},
    ]
    res = rank_practice_slots(hourly, duration_hours=2, confidence=0.85)
    assert res["all_avoid"] is True
    assert res["best_slot"]["verdict"] == "Avoid"
    assert "indoor" in res["best_slot"]["reason"].lower()
    assert res["best_slot"]["start"] == "2026-12-20T15:00:00+05:30"


def test_low_confidence_reason_mentions_age_and_distance():
    hourly = [
        {"ts": "2026-12-20T15:00:00+05:30", "q10": 40, "q50": 50, "q90": 70},
        {"ts": "2026-12-20T16:00:00+05:30", "q10": 40, "q50": 50, "q90": 70},
    ]
    stations = [{"station_id": "S2", "distance_km": 22.0, "age_minutes": 300, "weight": 0.1}]
    res = rank_practice_slots(hourly, duration_hours=2, confidence=0.1, stations=stations)
    assert res["best_slot"]["confidence_label"] == "Low"
    assert "Low confidence" in res["best_slot"]["reason"]
    assert "22.0 km" in res["best_slot"]["reason"]


def test_tie_breaks_by_confidence():
    grounds = [
        {"ground_id": "A", "q50": 80.0, "confidence": 0.5},
        {"ground_id": "B", "q50": 83.0, "confidence": 0.9},
        {"ground_id": "C", "q50": 110.0, "confidence": 0.95},
    ]
    ordered = prefer_tied_grounds(grounds, tie_ug_m3=5.0)
    assert ordered[0]["ground_id"] == "B"
    assert ordered[0]["is_tied"] is True
    assert ordered[1]["ground_id"] == "A"
    assert ordered[2]["is_tied"] is False
