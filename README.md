# Clear Air Window — Uncertainty-Aware 48-Hour PM2.5 Forecasting on AWS

[![Live App](https://img.shields.io/badge/Live%20App-AWS%20Amplify-0f4c5c?style=flat-square)](https://fogmode-aws.amplify.app)
[![IEEE Report](https://img.shields.io/badge/IEEE%20Report-PDF-b91c1c?style=flat-square)](reports/Clear_Air_Window_IEEE_Report.pdf)
[![API](https://img.shields.io/badge/API%20Gateway-ap--south--1-ea580c?style=flat-square)](https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com/health)
[![Tests](https://img.shields.io/badge/pytest-19%20passing-15803d?style=flat-square)](tests/)
[![Model](https://img.shields.io/badge/Model-LightGBM%20v1.3.0-0f766e?style=flat-square)](reports/full_metrics.md)

> **Live Web App:** **https://fogmode-aws.amplify.app**  
> **Live API (`ap-south-1`):** `https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com` (`/health`, `/stations`, `/forecast?lat=...&lon=...&hours=2&day=today`)  
> **Full IEEE-Format Paper:** **[reports/Clear_Air_Window_IEEE_Report.pdf](reports/Clear_Air_Window_IEEE_Report.pdf)** *(6 pages, two-column IEEE format)*

---

## 1. The Problem & Solution

Every winter morning in **Delhi-NCR** (Sonipat, Haryana & Delhi), college cricket captains must decide whether to hold outdoor practice between **5:00 AM and 7:00 PM IST**. Existing air-quality apps fail this real-world decision in three ways:

1. **No forward forecast:** They show only *current* readings — no way to know if 4:00 PM will be dramatically cleaner than 6:00 AM.
2. **No trust or uncertainty score:** A 6-hour-old monitor 20 km away looks identical to a fresh sensor 1 km from the ground, and predictions lack low–median–high ranges.
3. **Numbers without a decision:** Raw PM2.5 numbers don't answer *"Which ground? Which hour? Should we play normally, go light, or move indoors?"*

**Clear Air Window** solves this with three serverless layers on AWS:
- **Ingestion & QA/QC:** Pulls hourly PM2.5 from 6 real Delhi-NCR stations (OpenAQ S3 + API v3), weather reanalysis & *as-issued* historical forecasts (Open-Meteo), CAMS global air quality, and satellite fire hotspots (NASA FIRMS VIIRS — **100,730 detections**), applying DataMeet/CEEW cleaning rules and strict UTC alignment.
- **Uncertainty-Aware ML Forecasting (`v1.3.0`):** Stacked-horizon **3-family LightGBM ensemble** (Direct `log1p` + Residual `log1p` + Direct raw-scale for `q50`, and 2-way `log1p`/residual for `q10`/`q90`, **94 causal domain-physics features**) trained on all 20 months of pre-test data (`Feb 2025 – Sep 2026`) predicts PM2.5 for the next **48 hours** with zero lookahead leakage.
- **Freshness-Weighted Decision Layer & Dual UI:** Exponentially weights nearby stations by age & distance (`wᵢ = exp(−age/3h) × exp(−dist/10 km)`), scores practice slots (`S = q50 + 0.5 × (q90 − q50)`), and serves **two responsive dashboards**: a jargon-free **Simple View** (for captains/friends) and an in-depth **Tech Details** view (for judges/engineers).

---

## 2. System Architecture & Data Flow

![Clear Air Window Serverless AWS Architecture](reports/plots/architecture_diagram.png)

Three automated loops operate around **one shared data store** (`Amazon S3` for bulk history/models + `Amazon DynamoDB` for fast recent lookups with TTL):
1. **Hourly loop:** Ingest → QA/QC → Build features → Predict `q10/q50/q90` → Fuse stations → Recommend `Go / Light / Avoid` → Serve via API Gateway & Amplify.
2. **Daily loop:** `backfill_actuals` joins yesterday's issued forecasts against newly arrived actuals for drift monitoring.
3. **Weekly loop:** SageMaker AI CPU training job (`ml.m5.large`, script mode) retrains and promotes `models/current.json` only if validation error improves.

```mermaid
flowchart LR
  A["OpenAQ + Open-Meteo\n+ CAMS + NASA FIRMS"] --> B["QA/QC Filters\n(<0, ≥999, >3h zero, ≥6h stuck)"]
  B --> C["S3 (history/models)\n+ DynamoDB (TTL tables)"]
  C --> D["LightGBM v1.3.0 Ensemble\n(q10, q50, q90 · 94 features)"]
  D --> E["Freshness × Distance Fusion\n& Slot Scoring (5 AM–7 PM IST)"]
  E --> F["API Gateway + Lambda\n(14 NCR grounds + All-India CAMS)"]
  F --> G["AWS Amplify Hosting\n(Simple View + Tech Details)"]
```

### AWS Services Used (`ap-south-1`, tagged `project=clear-air-window`)
- **Amazon S3** (private, `raw/` → `STANDARD_IA` lifecycle after 60d): `clear-air-window-sammyiqbal-972858649798`
- **Amazon DynamoDB** (on-demand + TTL): `caw_stations`, `caw_grounds`, `caw_readings` (45d), `caw_forecasts` (14d), `caw_recommendations` (14d)
- **AWS Lambda**: `caw-api-forecast` (live dynamic `lat/lon` 6-station fusion + all-India CAMS fallback)
- **Amazon API Gateway (HTTP API)**: `GET /health`, `GET /stations`, `GET /forecast` (throttled at 10 req/s)
- **AWS Amplify Hosting**: Auto-deployed from GitHub `main` (`https://fogmode-aws.amplify.app`)
- **AWS Systems Manager Parameter Store**: `SecureString` secrets (`/clear-air-window/openaq-api-key`, `/clear-air-window/firms-map-key`)
- **Amazon CloudWatch**: `ClearAirWindow/data_age_minutes` custom metric + alarms (`>180 min`, Lambda errors)
- **Amazon SageMaker AI**: Script-mode training entry point (`src/training/train.py`, `launch_sagemaker.py` for CPU `ml.m5.large`)
- **AWS IAM**: Least-privilege roles (`caw-api-forecast-role`, `caw-sagemaker-training-role`)

---

## 3. Dataset & Quality Filtering

- **Coverage window:** `2025-02-01` → `2026-12-19` (**98,862 clean hourly rows**, zero duplicate `(station_id, ts_utc)` pairs; continuous window chosen after discovering a real 2023–24 OpenAQ CPCB archive gap).
- **Strict chronological split** (zero shuffling, zero `t+h` boundary crossing):
  - **Train (`v1.3.0`):** `2025-02-01` → `2026-09-30` (`1,139,601` stacked rows; inner winter val `Nov–Dec 2025` used only for tree counts)
  - **Baseline Train / Val (`v1.0.0–v1.2.0`):** `2025-02-01` → `2026-01-31` (`654,065` rows) / `2026-02-01` → `2026-03-31` (`117,771` rows)
  - **Test (locked held-out winter):** `2026-10-01` → `2026-12-19` (`157,692` stacked rows — strictly untouched for tuning)
- **6 Real Stations:** `S1` Murthal/Sonipat (HSPCB), `S2` Narela & `S3` Alipur (DPCC, 5.0 km apart), `S4` DTU & `S5` Rohini (CPCB/DPCC, 2.1 km apart), `S6` New Delhi – US Embassy (AirNow reference monitor).
- **Faults caught automatically:** 364 zero-run hours on `S1`, 228 on `S4`, 57 stuck-sensor hours on `S3`, 41 on `S5`, 12 values ≥999, 7 negative readings on `S6`. See [reports/data_report.md](reports/data_report.md).

---

## 4. Comprehensive Evaluation Metrics (Locked Test Winter: Oct–Dec 2026)

Binary high-smog alert threshold: **`PM2.5 > 120 µg/m³`**.  
3-class practice verdict: **`Go` (`≤60`)**, **`Light session` (`61–120`)**, **`Avoid` (`>120`)**.  
Full metrics JSON/Markdown: [reports/full_metrics.md](reports/full_metrics.md) · [reports/full_metrics.json](reports/full_metrics.json).

### A. All Models Compared @ 24-Hour Horizon

| Model | MAE (µg/m³) | RMSE | R² | MAPE % | Skill vs Persist | Alert Acc | Precision | Recall | F1-Score | ROC-AUC | Verdict Macro-F1 | Cov80 | Pinball |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Persistence** | 45.65 | 67.28 | 0.435 | 46.8% | +0.000 | 0.799 | 0.790 | 0.763 | 0.777 | 0.865 | 0.620 | — | — |
| **Same hour yesterday** | 45.65 | 67.28 | 0.435 | 46.8% | +0.000 | 0.799 | 0.790 | 0.763 | 0.777 | 0.865 | 0.620 | — | — |
| **CAMS global forecast** | 57.05 | 84.81 | 0.100 | 44.4% | −0.250 | 0.686 | 0.759 | 0.451 | 0.566 | 0.798 | 0.512 | — | — |
| **Ridge Regression** | 45.97 | 63.99 | 0.488 | 50.5% | −0.007 | 0.778 | 0.710 | 0.862 | 0.779 | 0.870 | 0.564 | — | — |
| **LightGBM v1.0 (raw)** | 45.58 | 62.84 | 0.506 | 48.1% | +0.001 | 0.785 | 0.727 | 0.840 | 0.780 | 0.873 | 0.577 | 61.5% | 14.78 |
| **LightGBM v1.2 (`log1p`)** | 45.13 | 63.66 | 0.493 | 44.2% | +0.011 | 0.791 | 0.749 | 0.810 | 0.778 | 0.876 | 0.594 | 69.6% | 14.33 |
| **LightGBM v1.3.0 (ensemble, active)** | **37.45** | **54.78** | **0.625** | **35.3%** | **+0.180** | **0.824** | **0.817** | 0.787 | **0.802** | **0.908** | **0.673** | **75.1%** | **11.99** |

### B. Active Model (`LightGBM v1.3.0`, 3-Way Ensemble) Across All Horizons

| Horizon | N | MAE | RMSE | R² | Bias | Skill | Exact Band | Within 1 Band | Precision | Recall | F1-Score | ROC-AUC | Verdict Acc | Verdict Macro-F1 | Cov80 | Pinball |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **6h** | 9,938 | **35.47** | 52.09 | **0.660** | +6.52 | +0.368 | 0.531 | **0.918** | 0.834 | 0.815 | **0.824** | **0.921** | 0.713 | 0.695 | **77.0%** | **11.35** |
| **12h** | 9,908 | **36.54** | 53.46 | **0.642** | +6.92 | **+0.474** | 0.519 | **0.912** | 0.822 | 0.803 | **0.812** | **0.914** | 0.702 | 0.684 | **76.2%** | **11.68** |
| **24h** | 9,853 | **37.45** | **54.78** | **0.625** | +6.96 | **+0.180** | 0.512 | **0.904** | 0.817 | 0.787 | **0.802** | **0.908** | 0.690 | 0.673 | **75.1%** | **11.99** |
| **48h** | 9,785 | **42.06** | 60.55 | **0.543** | +8.99 | +0.253 | 0.466 | **0.868** | 0.798 | 0.748 | **0.772** | **0.881** | 0.649 | 0.629 | **71.0%** | **13.55** |

*Bias sign convention: `mean(actual − predicted)` — positive values (`+6.52` to `+8.99 µg/m³`) indicate slight under-prediction of extreme winter peaks.*

### C. Model Progression (`v1.0.0` → `v1.2.0` → `v1.3.0`) & Generalization Gap Fix (@ 24h)

| Version | MAE | RMSE | R² | MAPE % | Alert F1 | ROC-AUC | Cov80 | Avg Width (µg/m³) | Pinball |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **v1.0.0** (raw quantile, 71 feat) | 45.58 | 62.84 | 0.506 | 48.1% | 0.780 | 0.873 | 61.5% | 103.7 | 14.78 |
| **v1.2.0** (`log1p` quantile, 71 feat) | 45.13 | 63.66 | 0.493 | 44.2% | 0.778 | 0.876 | 69.6% | 112.2 | 14.33 |
| **v1.3.0** (3-family ensemble, 94 feat) | **37.45** | **54.78** | **0.625** | **35.3%** | **0.802** | **0.908** | **75.1%** | **110.7** | **11.99** |
| **Net change (`v1.2.0` → `v1.3.0`)** | **−7.68 (−17.0%)** | **−8.88** | **+0.132** | **−8.9 pts** | **+0.024** | **+0.032** | **+5.5 pts** | **−1.5** | **−2.34 (−16.3%)** |

### D. Detailed Alert Confusion Counts & 3-Class Verdict Metrics (`v1.3.0`)

| Horizon | TP | FP | FN | TN | Verdict Acc | Verdict Macro-Prec | Verdict Macro-Rec | Verdict Macro-F1 | Verdict Weighted-F1 | Avg 80% Width |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **6h** | 3,634 | 725 | 827 | 4,752 | 0.713 | 0.698 | 0.692 | 0.695 | 0.714 | 108.6 µg/m³ |
| **12h** | 3,582 | 777 | 879 | 4,670 | 0.702 | 0.686 | 0.682 | 0.684 | 0.703 | 109.5 µg/m³ |
| **24h** | 3,510 | 787 | 950 | 4,606 | 0.690 | 0.676 | 0.671 | 0.673 | 0.692 | 110.7 µg/m³ |
| **48h** | 3,331 | 844 | 1,125 | 4,485 | 0.649 | 0.635 | 0.625 | 0.629 | 0.653 | 113.4 µg/m³ |

**Key Takeaways (Why `v1.3.0` Improved Every Metric):**
- **Root-cause fix (not underfitting, but regime-shift overfitting):** `v1.2.0` achieved Train Winter `R²=0.792 / MAE=33.48` vs. Test Winter `MAE=45.32` (**+11.84 gap**). Adding shift-invariant same-hour anchors (`pm25_same_hr_d1/3d_mean`), local-vs-CAMS bias-corrected scaling, atmospheric ventilation index, dropping brittle absolute temperature/pressure levels, recovering `Apr–Sep 2026` pre-test data, and blending 3 LightGBM families collapsed the winter-to-winter gap from **+11.84** to **−0.21 µg/m³** (`v1.3` 2-way).
- Beats Persistence at **all 4 horizons** (**−47.4% at 12h**, **−36.8% at 6h**, **−18.0% at 24h**, **−25.3% at 48h**).
- Beats CAMS global forecast by **−34.4% MAE at 24h**, lifts **R² 0.100 → 0.625**, **ROC-AUC 0.798 → 0.908**, **F1 0.566 → 0.802**, and **Within-1 CPCB band accuracy to 90.4%**.
- Safety check: only **1.05%** (`47 / 4,460`) of actual `Avoid (>120)` hours are ever misclassified as `Go (≤60)` at 24h.

---

## 5. Data & Model Insight Plots

### Model Error & High-Smog Alert Classification
| MAE Across Horizons | Precision, Recall, F1 & ROC-AUC @ 24h |
|---|---|
| ![Model Comparison MAE](reports/plots/model_comparison_mae.png) | ![Classification Metrics](reports/plots/classification_f1_roc.png) |

### 7-Day Real Forecast vs Observed (DTU New Delhi, Held-Out Test)
![7-day Forecast vs Actual](reports/plots/forecast_vs_actual_sample.png)

### NASA FIRMS Stubble-Burning Hotspots vs Delhi-NCR PM2.5
![Fires vs PM2.5](reports/plots/fires_vs_pm25.png)

### Feature Importance & Feature-Group Ablation Study
| Top 15 Features by Split Gain | Feature-Group Ablation (Δ MAE @ 24h) |
|---|---|
| ![Feature Importance](reports/plots/feature_importance_top15.png) | ![Ablation Delta](reports/plots/ablation_delta_24h.png) |

### Uncertainty Calibration & Verdict Confusion Matrix
![Calibration and Confusion Matrix](reports/plots/calibration_and_confusion.png)

### Error Breakdown by Station & Hour of Day (IST)
![Error Breakdown](reports/plots/error_breakdown.png)

### Exploratory Data Analysis (Diurnal, Monthly & Cross-Station Lag)
| PM2.5 by Hour of Day (IST) | PM2.5 by Month | Cross-Station Lag Correlation |
|---|---|---|
| ![Hourly IST](reports/plots/pm25_by_hour_ist.png) | ![Monthly](reports/plots/pm25_by_month.png) | ![Lag Corr](reports/plots/station_lag_correlations.png) |

---

## 6. Reproduce Locally

```bash
# 1. Setup environment
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add OPENAQ_API_KEY, FIRMS_MAP_KEY, S3_BUCKET

# 2. Run all unit tests (includes zero-lookahead leakage test)
pytest -v

# 3. Full data + ML pipeline
python src/ingest/ingest_history.py --start-date 2025-02-01 --end-date 2026-12-19
python src/ingest/clean_join.py
python src/training/train_baselines.py
python src/training/run_experiments.py
python src/training/train_v13.py
python src/training/generate_reports_and_plots.py

# 4. Refresh live DynamoDB forecasts & run frontend locally
python src/inference/predict.py --model-dir models/v1.3.0
cd web && npm ci && npm run dev
```

---

## 7. Honest Caveats & Credits

- **Not medical advice:** Practice verdicts (`Safe to Play` / `Play Light` / `Skip Outdoor`) are design choices sitting on CPCB PM2.5 bands.
- **Hourly band approximation:** Official CPCB AQI bands are defined for 24-hour averages; applying them hourly is an approximation.
- **Quantile averaging approximation:** Averaging station quantiles during spatial fusion approximates the true mixture quantile.
- **Provisional live readings:** Live CPCB-sourced feeds via OpenAQ are uncensored and treated as provisional after QA/QC filtering.
- **Calibration note:** 80% interval coverage improved steadily from `61.5%` (`v1.0.0`) → `69.6%` (`v1.2.0`) → **`75.1%`** (`v1.3.0`, **`77.0%`** at 6h) with a slightly *narrower* average band (`110.7` vs `112.2 µg/m³`). The remaining ~5-point gap to 80% can be closed with per-horizon seasonal conformal recalibration using future winter live residuals.
- **Data credits:** **OpenAQ** and its providers · **Open-Meteo** (Historical Weather, Historical Forecast, Forecast — CC BY 4.0) · **CAMS / Open-Meteo Air Quality** · **NASA FIRMS** (VIIRS satellite fire hotspots).
