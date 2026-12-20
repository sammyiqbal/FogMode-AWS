# Baseline Scores on Held-Out Test Winter (Oct–Dec 2026)

- **Train split:** `2025-02-01T00:00:00Z` → `2026-01-31T23:00:00Z`
- **Validation split:** `2026-02-01T00:00:00Z` → `2026-03-31T23:00:00Z`
- **Test split (locked):** `2026-10-01T00:00:00Z` → `2026-12-19T12:00:00Z`

> *Note:* CPCB AQI bands are officially defined for 24-hour averages; hourly band accuracy is an approximation.

| Baseline | Horizon (h) | N | MAE (µg/m³) | RMSE (µg/m³) | Skill vs Persist | Exact Band Acc | Within 1 Band | Alert Prec (>120) | Alert Rec (>120) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Persistence** | 6 | 9,383 | 56.10 | 81.04 | -0.000 | 0.404 | 0.752 | — | — |
| **Persistence** | 12 | 9,139 | 69.48 | 94.27 | 0.000 | 0.304 | 0.659 | 0.618 | 0.608 |
| **Persistence** | 24 | 8,907 | 45.65 | 67.28 | 0.000 | 0.470 | 0.838 | 0.790 | 0.763 |
| **Persistence** | 48 | 8,729 | 56.34 | 79.94 | 0.000 | 0.397 | 0.761 | — | — |
| **Same hour yesterday** | 6 | 8,982 | 45.38 | 67.02 | 0.191 | 0.471 | 0.839 | — | — |
| **Same hour yesterday** | 12 | 8,954 | 45.50 | 67.12 | 0.345 | 0.470 | 0.838 | 0.790 | 0.763 |
| **Same hour yesterday** | 24 | 8,907 | 45.65 | 67.28 | 0.000 | 0.470 | 0.838 | 0.790 | 0.763 |
| **Same hour yesterday** | 48 | 8,729 | 56.34 | 79.94 | 0.000 | 0.397 | 0.761 | — | — |
| **CAMS forecast** | 6 | 9,938 | 56.77 | 84.51 | -0.012 | 0.332 | 0.760 | — | — |
| **CAMS forecast** | 12 | 9,908 | 56.89 | 84.63 | 0.181 | 0.331 | 0.759 | 0.758 | 0.451 |
| **CAMS forecast** | 24 | 9,853 | 57.05 | 84.81 | -0.250 | 0.331 | 0.759 | 0.759 | 0.451 |
| **CAMS forecast** | 48 | 9,785 | 57.31 | 85.08 | -0.017 | 0.330 | 0.757 | — | — |
