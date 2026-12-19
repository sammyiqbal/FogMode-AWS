# Model Comparison Results (Held-Out Test Winter)

- **Model version:** `2026-12-19`
- **Train rows:** `654,065` | **Val rows:** `117,771` | **Test rows:** `157,692`
- **Features:** `71` | **Val 80% coverage:** `76.6%`

> *Note:* CPCB AQI bands are officially defined for 24-hour averages; hourly band accuracy is an approximation.

## Test Set Performance by Horizon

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
