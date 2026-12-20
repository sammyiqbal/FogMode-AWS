# Clear Air Window — Making Winter Practice Safer on AWS

[![Live App](https://img.shields.io/badge/Live%20App-AWS%20Amplify-0f4c5c?style=flat-square)](https://fogmode-aws.amplify.app)
[![IEEE Report](https://img.shields.io/badge/IEEE%20Report-PDF%20(6%20pages)-b91c1c?style=flat-square)](reports/Clear_Air_Window_IEEE_Report.pdf)
[![API](https://img.shields.io/badge/API%20Gateway-ap--south--1-ea580c?style=flat-square)](https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com/health)
[![Tests](https://img.shields.io/badge/pytest-19%20passing-15803d?style=flat-square)](tests/)
[![Model](https://img.shields.io/badge/Model-LightGBM%20v1.3.0-0f766e?style=flat-square)](reports/full_metrics.md)

> **Live Web App (no login required):** **https://fogmode-aws.amplify.app**  
> **Live Serverless API (`ap-south-1`):** `https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com` (`/health`, `/stations`, `/forecast?lat=...&lon=...&hours=2&day=today`)  
> **Full IEEE-Format Paper:** **[reports/Clear_Air_Window_IEEE_Report.pdf](reports/Clear_Air_Window_IEEE_Report.pdf)** *(6 pages, two-column IEEE format)*  
> **Demo Video (3 min):** *Link will be added here prior to final submission.*

---

## 01 · Idea & Impact — Making Winter Easier

Every winter (`Oct–Mar`), **Delhi-NCR** PM2.5 regularly swings from heavy morning smog (`>200 µg/m³`) to much cleaner mid-afternoon air (`~60–100 µg/m³`). Existing air-quality apps fail college cricket players, captains, and weekend athletes in three ways:

1. **No forward forecast:** They only tell you what the air is *right now* — never whether 2:00 PM will be safe to play.
2. **No trust or uncertainty signal:** A 6-hour-old monitor 20 km away looks identical to a fresh sensor 1 km from the pitch, and predictions have no low–median–high range.
3. **Numbers without a decision:** Raw PM2.5 readings don't answer *"Which ground? Which 1–3 hour slot? Play normally, go light, or move indoors?"*

**Who it's for:** College cricket teams, coaches, runners, and outdoor sports groups across **Delhi-NCR** (anchored on Sonipat, Haryana & North Delhi) — plus **all-India city coverage** across 12 major cities so anyone can compare winter air conditions instantly.

**What it helps them do:** Pick the **cleanest 1-, 2-, or 3-hour window between 5:00 AM and 7:00 PM IST** over the next **48 hours**, compare **32 verified cricket grounds** (14 Delhi-NCR grounds powered by our local AI ensemble + 18 iconic Indian stadiums via live CAMS fallback), and share a clear **Safe to Play / Play Light / Skip Outdoor** verdict in English or Hindi.

---

## 02 · Built on AWS (`ap-south-1`, Free-Tier Friendly)

![Clear Air Window Serverless AWS Architecture](reports/plots/architecture_diagram.png)

Three automated loops share one storage core (**Amazon S3** for bulk history/models + **Amazon DynamoDB** for fast operational lookups with TTL expiration), keeping idle costs near zero (no always-on EC2 or SageMaker endpoints):

```mermaid
flowchart LR
  A["OpenAQ + Open-Meteo\n+ CAMS + NASA FIRMS"] --> B["QA/QC Filters\n(<0, ≥999, >3h zero, ≥6h stuck)"]
  B --> C["S3 (history/models)\n+ DynamoDB (TTL tables)"]
  C --> D["LightGBM v1.3.0 Ensemble\n(q10, q50, q90 · 94 features)"]
  D --> E["Freshness × Distance Fusion\n& Slot Scoring (5 AM–7 PM IST)"]
  E --> F["API Gateway + Lambda\n(14 NCR grounds + All-India CAMS)"]
  F --> G["AWS Amplify Hosting\n(Simple View + Tech Details)"]
```

| AWS Service | Role in Clear Air Window | Resource / Detail |
|---|---|---|
| **Amazon S3** | Private data lake (raw snapshots, clean Parquet, train/val/test, versioned `models/v1.3.0/` & `current.json`) | `clear-air-window-sammyiqbal-972858649798` (`raw/` → `STANDARD_IA` @ 60d) |
| **Amazon DynamoDB** | Low-latency operational store with on-demand billing & auto-expiry TTLs | `caw_stations`, `caw_grounds`, `caw_readings` (45d), `caw_forecasts` (14d), `caw_recommendations` (14d) |
| **AWS Lambda** | Serverless forecast & dynamic `lat/lon` 6-station fusion API + live all-India CAMS fallback | `caw-api-forecast` (`src/api/api_forecast.py`) |
| **Amazon API Gateway** | Public HTTP API with CORS & rate throttling (`10 req/s`) | `GET /health`, `GET /stations`, `GET /forecast` |
| **AWS Amplify Hosting** | Continuous deployment directly from GitHub `main` (`web/`) | https://fogmode-aws.amplify.app |
| **AWS SSM Parameter Store** | Encrypted `SecureString` API key storage (zero secrets in code/git) | `/clear-air-window/openaq-api-key`, `/clear-air-window/firms-map-key` |
| **Amazon CloudWatch** | Custom freshness metric & alerting alarms | `ClearAirWindow/data_age_minutes` (`>180m` alarm, Lambda error alarm) |
| **Amazon SageMaker AI** | Reproducible CPU script-mode training entry point (`ml.m5.large`) | `src/training/train.py`, `src/training/launch_sagemaker.py` |
| **AWS IAM & CloudFormation** | Least-privilege execution roles & reproducible IaC stack | `infra/template.yaml` (`caw-api-forecast-role`, `caw-sagemaker-training-role`) |

---

## 03 · Design & Usability — Anyone Can Pick It Up in 10 Seconds

After testing the initial prototype with non-technical friends, we separated the web app into **two responsive dashboards** (desktop bento grid + mobile single-column):

- **`Simple View` (Default — Zero ML Jargon):**
  - One-click **area picker**, **GPS "Near Me" button**, or **live Indian city search** (auto-suggests verified cricket grounds nearby).
  - Instant color-coded **Air Score gauge**, **Safe to Play / Play Light / Skip Outdoor** verdict banner, **Today vs. Tomorrow** comparison, **Morning / Afternoon / Evening** bar chart, and interactive **48-hour chart** with a plain-English range guide.
  - Built-in **English / Hindi toggle** so players and parents can read it immediately.
- **`Tech Details` (For Judges & Engineers):**
  - Live semantic model version (`v1.3.0`), `q10 / q50 / q90` uncertainty band chart, real-time station fusion weights (`wᵢ = exp(−age/3h) × exp(−dist/10 km)`), slot score (`S = q50 + 0.5 × (q90 − q50)`), and a compact **24h benchmark table** linking straight to this repo for deep-dive metrics.

---

## 04 · The Execution — Live, Tested & Benchmarked

### What Actually Runs End-to-End Right Now
- **Live web frontend** on AWS Amplify: https://fogmode-aws.amplify.app (0 console errors, 0 HTTP errors).
- **Live serverless API** returning real `v1.3.0` forecasts fused across 6 Delhi-NCR monitoring stations (`S1–S6`) or live Open-Meteo CAMS global forecasts beyond `45 km`.
- **19/19 automated unit tests passing** (`pytest -v`), including **bit-for-bit zero-lookahead leakage checks** for both baseline and `v1.3.0` features, QA/QC filters, freshness weighting, and verdict rules.
- **Real data pipeline:** `2025-02-01` → `2026-12-19` (**98,862 clean hourly rows**, zero duplicates) combining OpenAQ S3 + API v3, Open-Meteo Historical Weather & *as-issued* Historical Forecast, CAMS air quality, and **100,730 NASA FIRMS VIIRS fire hotspots**. Automatic QA/QC caught real faults: `364` zero-run hrs on `S1`, `228` on `S4`, `57` stuck hrs on `S3`, `41` on `S5`, `12` values `≥999`, `7` negatives on `S6` ([reports/data_report.md](reports/data_report.md)).

### Locked Held-Out Winter Test Results (`Oct–Dec 2026`, `157,692` Stacked Rows)

Binary high-smog alert threshold: **`PM2.5 > 120 µg/m³`** · 3-class practice verdict: **`Go (≤60)` / `Light (61–120)` / `Avoid (>120)`**.  
Full machine-readable & Markdown metrics: [reports/full_metrics.md](reports/full_metrics.md) · [reports/full_metrics.json](reports/full_metrics.json).

#### A. All Models Compared @ 24-Hour Horizon
| Model | MAE | RMSE | R² | MAPE % | Skill vs Persist | Alert Acc | Precision | Recall | F1-Score | ROC-AUC | Verdict Macro-F1 | Cov80 | Pinball |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Persistence | 45.65 | 67.28 | 0.435 | 46.8% | +0.000 | 0.799 | 0.790 | 0.763 | 0.777 | 0.865 | 0.620 | — | — |
| Same hour yesterday | 45.65 | 67.28 | 0.435 | 46.8% | +0.000 | 0.799 | 0.790 | 0.763 | 0.777 | 0.865 | 0.620 | — | — |
| CAMS global forecast | 57.05 | 84.81 | 0.100 | 44.4% | −0.250 | 0.686 | 0.759 | 0.451 | 0.566 | 0.798 | 0.512 | — | — |
| Ridge Regression (71 feat) | 45.97 | 63.99 | 0.488 | 50.5% | −0.007 | 0.778 | 0.710 | 0.862 | 0.779 | 0.870 | 0.564 | — | — |
| LightGBM `v1.0.0` (raw) | 45.58 | 62.84 | 0.506 | 48.1% | +0.001 | 0.785 | 0.727 | 0.840 | 0.780 | 0.873 | 0.577 | 61.5% | 14.78 |
| LightGBM `v1.2.0` (`log1p`) | 45.13 | 63.66 | 0.493 | 44.2% | +0.011 | 0.791 | 0.749 | 0.810 | 0.778 | 0.876 | 0.594 | 69.6% | 14.33 |
| **LightGBM `v1.3.0` (active)** | **37.45** | **54.78** | **0.625** | **35.3%** | **+0.180** | **0.824** | **0.817** | 0.787 | **0.802** | **0.908** | **0.673** | **75.1%** | **11.99** |

#### B. Active Model (`LightGBM v1.3.0` — 3-Family Ensemble, 94 Features) Across Horizons
| Horizon | N | MAE | RMSE | R² | Bias (`act−pred`) | Skill | Exact Band | ±1 Band | Precision | Recall | F1 | ROC-AUC | Verdict Acc | Macro-F1 | Cov80 | Width | Pinball |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **6h** | 9,938 | **35.47** | 52.09 | **0.660** | +6.52 | +0.368 | 0.531 | **0.918** | 0.834 | 0.815 | **0.824** | **0.921** | 0.713 | 0.695 | **77.0%** | 108.6 | **11.35** |
| **12h** | 9,908 | **36.54** | 53.46 | **0.642** | +6.92 | **+0.474** | 0.519 | **0.912** | 0.822 | 0.803 | **0.812** | **0.914** | 0.702 | 0.684 | **76.2%** | 109.5 | **11.68** |
| **24h** | 9,853 | **37.45** | **54.78** | **0.625** | +6.96 | **+0.180** | 0.512 | **0.904** | 0.817 | 0.787 | **0.802** | **0.908** | 0.690 | 0.673 | **75.1%** | 110.7 | **11.99** |
| **48h** | 9,785 | **42.06** | 60.55 | **0.543** | +8.99 | +0.253 | 0.466 | **0.868** | 0.798 | 0.748 | **0.772** | **0.881** | 0.649 | 0.629 | **71.0%** | 113.4 | **13.55** |

*Safety check @ 24h:* Only **1.05%** (`47 / 4,460`) of actual `Avoid (>120)` hours are misclassified as `Go (≤60)`. Confusion counts @ 24h: `TP=3,510 · FP=787 · FN=950 · TN=4,606`.

#### C. Why We Chose `LightGBM v1.3.0` Over Random Forest, ExtraTrees & Neural Networks (Same 94 Features)
| Model Family | MAE @24h | RMSE | R² | F1 (>120) | ROC-AUC | Winter Gap* |
|---|---:|---:|---:|---:|---:|---:|
| **`LightGBM v1.3.0` (active)** | **37.45** | **54.78** | **0.625** | **0.802** | **0.908** | **+3.61** |
| `HistGBR L1` (`sklearn`, `log1p`) | 38.83 | 56.46 | 0.601 | 0.796 | 0.906 | +4.35 |
| `ExtraTrees` (`log1p`, 250k subset) | 39.68 | 57.16 | 0.591 | 0.787 | 0.898 | +9.65 |
| `RandomForest` (`log1p`, 250k subset) | 40.17 | 58.19 | 0.577 | 0.785 | 0.897 | +8.71 |
| `Ridge` (`log1p`, 94 feat) | 41.90 | 61.24 | 0.531 | 0.743 | 0.891 | −10.24 |
| `MLP` Residual (`256-128-64`, 80ep, 400k) | 47.91 | 68.25 | 0.418 | 0.746 | 0.852 | +19.08 |
| `MLP` Direct (`256-128-64`, 80ep, 400k) | 53.48 | 76.59 | 0.266 | 0.728 | 0.835 | +26.82 |

*\*Winter Gap = `Test Win '26 MAE − Train Win '25 MAE` @ 24h (`v1.2.0` had `+11.84`; `v1.3.0` cut it to **`+3.61`**).*

### Insight Plots
| MAE Across Horizons | High-Smog Alert Classification @ 24h |
|---|---|
| ![Model Comparison MAE](reports/plots/model_comparison_mae.png) | ![Classification Metrics](reports/plots/classification_f1_roc.png) |

![7-day Forecast vs Actual](reports/plots/forecast_vs_actual_sample.png)

![Fires vs PM2.5](reports/plots/fires_vs_pm25.png)

| Top 15 Features by Split Gain (`v1.3.0`) | Feature-Group Ablation (`v1.0.0` Baseline) |
|---|---|
| ![Feature Importance](reports/plots/feature_importance_top15.png) | ![Ablation Delta](reports/plots/ablation_delta_24h.png) |

![Calibration and Confusion Matrix](reports/plots/calibration_and_confusion.png)

![Error Breakdown](reports/plots/error_breakdown.png)

| PM2.5 by Hour of Day (IST) | PM2.5 by Month | Cross-Station Lag Correlation |
|---|---|---|
| ![Hourly IST](reports/plots/pm25_by_hour_ist.png) | ![Monthly](reports/plots/pm25_by_month.png) | ![Lag Corr](reports/plots/station_lag_correlations.png) |

---

## 05 · Demo Video

*Three-minute recorded walkthrough showing the problem, live app (`Simple View` + `Tech Details`), and AWS architecture — to be linked here prior to submission.*

---

## Repository Structure

```text
├── config/                    # Station coordinates, flagship grounds, CPCB/freshness thresholds
├── infra/                     # CloudFormation stack (DynamoDB, IAM, API Gateway, CloudWatch) + cron notes
├── reports/
│   ├── Clear_Air_Window_IEEE_Report.pdf   # 6-page two-column IEEE paper
│   ├── full_metrics.{json,md}             # Complete v1.3.0 & baseline evaluation metrics
│   ├── data_report.md, baselines.md, ablation.md
│   └── plots/                             # 12 publication-grade charts & AWS architecture diagram
├── src/
│   ├── ingest/                # OpenAQ, Open-Meteo, CAMS, NASA FIRMS ingestion + QA/QC cleaning
│   ├── features/              # 94 strictly causal domain-physics & freshness features
│   ├── training/              # train_v13.py, train.py (SageMaker), baselines, ablations, plot generator
│   ├── inference/             # Live forecast runner & freshness-weighted slot recommender
│   └── api/                   # AWS Lambda handler (dynamic fusion + all-India CAMS fallback)
├── tests/                     # 19 pytest unit tests (zero-lookahead leakage, QA/QC, fusion, verdicts)
├── web/                       # React + Vite frontend (Simple View + Tech Details, 32 grounds)
├── amplify.yml                # AWS Amplify build configuration
└── requirements.txt
```

---

## Reproduce Locally

```bash
# 1. Environment & tests
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # add OPENAQ_API_KEY, FIRMS_MAP_KEY, S3_BUCKET
pytest -v                      # 19/19 passing (includes zero-lookahead leakage tests)

# 2. Data + ML pipeline
python src/ingest/ingest_history.py --start-date 2025-02-01 --end-date 2026-12-19
python src/ingest/clean_join.py
python src/training/train_baselines.py
python src/training/train_v13.py
python src/training/generate_reports_and_plots.py

# 3. Live inference & frontend
python src/inference/predict.py --model-dir models/v1.3.0
cd web && npm ci && npm run dev
```

---

## Honest Limitations & Credits

- **Not medical advice:** Practice verdicts (`Safe to Play` / `Play Light` / `Skip Outdoor`) are planning heuristics layered on CPCB PM2.5 bands.
- **Hourly band & quantile approximations:** Official CPCB AQI bands are defined for 24h rolling averages; station-quantile averaging approximates the true mixture distribution.
- **Sensor quality variance:** `S1` (Murthal/Sonipat, HSPCB) had `51.7%` missing readings and `364` zero-run hours, giving `R²=0.109` vs `0.572–0.662` across Delhi stations `S2–S6`.
- **Remaining calibration gap:** 80% coverage reached `75.1%` at 24h (`77.0%` at 6h), up from `61.5%` (`v1.0.0`) and `69.6%` (`v1.2.0`); per-horizon conformal recalibration on future winter live residuals is planned next.
- **Data credits:** **OpenAQ** & its providers · **Open-Meteo** (Historical Weather, Historical Forecast, Forecast — CC BY 4.0) · **CAMS / Open-Meteo Air Quality** · **NASA FIRMS** (VIIRS fire hotspots).
