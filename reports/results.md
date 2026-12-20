# Model Comparison Results (Held-Out Test Winter)

- **Active Model Version:** `2026-12-20` (`log1p` target + L2 regularization; previous raw baseline `2026-12-19` kept for comparison)
- **Train rows:** `654,065` | **Val rows:** `117,771` | **Test rows:** `157,692`
- **Features:** `71` | **Val 80% coverage (`2026-12-20`):** `75.9%` | **Test 80% coverage @ 6h / 12h / 24h / 48h:** `72.9% / 71.9% / 69.6% / 67.9%`

> *Note:* CPCB AQI bands are officially defined for 24-hour averages; hourly band accuracy is an approximation.

## Test Set Performance — Active Model (`2026-12-20`, `log1p` + L2-Regularized LightGBM)

| Horizon (h) | N | MAE (µg/m³) | RMSE (µg/m³) | Skill vs Persist | Exact Band | Within 1 Band | 80% Coverage | Pinball Avg | Alert Prec (>120) | Alert Rec (>120) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6 | 9,938 | **41.88** | 60.53 | **0.253** | 0.471 | 0.869 | 72.9% | 13.40 | — | — |
| 12 | 9,908 | **43.40** | 61.88 | **0.375** | 0.454 | 0.860 | 71.9% | 13.83 | 0.748 | 0.829 |
| 24 | 9,853 | **45.13** | 63.66 | **0.011** | 0.437 | 0.847 | 69.6% | 14.33 | 0.749 | 0.810 |
| 48 | 9,785 | **48.03** | 67.56 | **0.147** | 0.408 | 0.822 | 67.9% | 15.29 | — | — |

## Previous Versions & Comparison Models

| Model | Horizon (h) | N | MAE (µg/m³) | RMSE (µg/m³) | Skill vs Persist | Exact Band | Within 1 Band | 80% Coverage | Pinball Avg | Alert Prec (>120) | Alert Rec (>120) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **LightGBM (quantile)** | 6 | 9,938 | 42.29 | 59.63 | 0.246 | 0.470 | 0.863 | 64.3% | 13.81 | — | — |
| **LightGBM (quantile)** | 12 | 9,908 | 43.65 | 61.07 | 0.372 | 0.459 | 0.852 | 63.6% | 14.24 | 0.724 | 0.855 |
| **LightGBM (quantile)** | 24 | 9,853 | 45.58 | 62.84 | 0.002 | 0.449 | 0.840 | 61.5% | 14.78 | 0.727 | 0.840 |
| **LightGBM (quantile)** | 48 | 9,785 | 48.33 | 66.19 | 0.142 | 0.413 | 0.823 | 59.7% | 15.56 | — | — |
| **Ridge Regression** | 6 | 9,938 | 43.97 | 62.06 | 0.216 | 0.447 | 0.848 | — | — | — | — |
| **Ridge Regression** | 12 | 9,908 | 45.05 | 63.16 | 0.352 | 0.442 | 0.839 | — | — | 0.714 | 0.872 |
| **Ridge Regression** | 24 | 9,853 | 45.97 | 63.99 | -0.007 | 0.440 | 0.837 | — | — | 0.710 | 0.862 |
| **Ridge Regression** | 48 | 9,785 | 48.95 | 67.25 | 0.131 | 0.410 | 0.814 | — | — | — | — |

## LightGBM Error Breakdown — By Station

| Station | MAE (µg/m³) |
|---|---:|
| `S1` | 37.00 |
| `S2` | 43.70 |
| `S3` | 45.47 |
| `S4` | 54.11 |
| `S5` | 50.72 |
| `S6` | 43.20 |

## LightGBM Error Breakdown — By Month

| Month | MAE (µg/m³) |
|---|---:|
| `2026-10` | 27.37 |
| `2026-11` | 63.34 |
| `2026-12` | 42.60 |
