# Clear Air Window — PM2.5 Forecasting on AWS

Forecasts hourly fine particles (PM2.5, µg/m³) for the next **48 hours** at 6 Delhi-NCR monitoring stations (anchored on **Sonipat, Haryana**) with **10th–50th–90th percentile uncertainty ranges**, **station freshness & distance weighting**, and a clear **Go / Light session / Avoid** practice recommendation for campus cricket captains.

- **Live Web App (AWS Amplify):** `https://fogmode-aws.amplify.app`
- **Live API Endpoint (`ap-south-1`):** `https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com`
  - `GET /health`
  - `GET /stations`
  - `GET /forecast?ground=A&hours=2` (grounds: `A`, `B`, `C`)
- **S3 Bucket (private):** `clear-air-window-sammyiqbal-972858649798` (`raw/`, `clean/`, `models/`)
- **Active Model Version:** `2026-12-20` (`log1p` + L2-regularized LightGBM quantile; `models/current.json` pointer on S3)

---

## Measured Results (Locked Held-Out Test Winter: Oct–Dec 2026)

Strict chronological split — never shuffled; `target_ts_utc` never crosses split boundaries:
- **Train:** `2025-02-01` → `2026-01-31` (`654,065` stacked rows)
- **Validation:** `2026-02-01` → `2026-03-31` (`117,771` stacked rows)
- **Test (locked):** `2026-10-01` → `2026-12-19` (`157,692` stacked rows)

| Model | 6h MAE | 12h MAE | 24h MAE | 48h MAE | 12h Skill vs Persist | 24h Alert Recall (>120) | 24h 80% Cov |
|---|---:|---:|---:|---:|---:|---:|---:|
| Persistence | 56.10 | 69.48 | 45.65 | 56.34 | 0.000 | 0.763 | — |
| Same hour yesterday | 45.38 | 45.50 | 45.65 | 56.34 | 0.345 | 0.763 | — |
| CAMS global forecast | 56.77 | 56.89 | 57.05 | 57.31 | 0.181 | 0.451 | — |
| Ridge Regression | 43.97 | 45.05 | 45.97 | 48.95 | 0.352 | 0.862 | — |
| LightGBM (raw, `2026-12-19`) | 42.29 | 43.65 | 45.58 | 48.33 | 0.372 | 0.840 | 61.5% |
| **LightGBM (`log1p`, active `2026-12-20`)** | **41.88** | **43.40** | **45.13** | **48.03** | **0.375** | **0.810** | **69.6%** |

**Feature-Group Ablation @ 24h** (see [reports/ablation.md](reports/ablation.md) — positive Δ means dropping hurt accuracy):
- **No neighbours:** `+3.84 µg/m³` (largest positive impact)
- **No CAMS:** `+3.43 µg/m³`
- **No freshness/quality:** `+3.13 µg/m³`
- **No NASA FIRMS fires:** `+2.59 µg/m³` (80% coverage dropped `61.5%` → `55.7%`)
- **No weather:** `-1.48 µg/m³` *(Feb–Mar spring validation vs Oct–Dec winter test temperature shift caused mild overfitting on absolute temperature and under-coverage; logged honestly as a key finding.)*

Full reports: [data_report.md](reports/data_report.md) · [baselines.md](reports/baselines.md) · [results.md](reports/results.md) · [ablation.md](reports/ablation.md) · EDA plots in `reports/plots/`.

---

## Architecture & AWS Services

Three loops around one shared data store (**S3** for history/models, **DynamoDB** for fast recent lookups):
- **Amazon S3** — private bucket, `raw/` → `STANDARD_IA` lifecycle after 60 days
- **Amazon DynamoDB** — `caw_stations`, `caw_grounds`, `caw_readings` (TTL 45d), `caw_forecasts` (TTL 14d), `caw_recommendations` (TTL 14d)
- **AWS Lambda** — `caw-api-forecast` (deployed live) + modular ingest/predict/recommend scripts
- **Amazon API Gateway (HTTP API)** — `GET /forecast`, `GET /stations`, `GET /health`, throttled at 10 req/s
- **AWS Systems Manager Parameter Store** — `SecureString` keys (`/clear-air-window/openaq-api-key`, `/clear-air-window/firms-map-key`)
- **Amazon CloudWatch** — `ClearAirWindow/data_age_minutes` custom metric + alarms (`>180 min`, Lambda errors)
- **Amazon SageMaker AI** — `src/training/train.py` + `src/training/launch_sagemaker.py` (CPU `ml.m5.large` script mode)
- **AWS Amplify Hosting** — `amplify.yml` ready for React + Vite mobile-first UI in `web/`
- **AWS IAM** — least-privilege roles (`caw-api-forecast-role`, `caw-sagemaker-training-role`)

---

## Running Locally & Deploying

```bash
# 1. Setup
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill OPENAQ_API_KEY, FIRMS_MAP_KEY, S3_BUCKET

# 2. Run unit tests (includes zero-lookahead leakage test)
pytest -v

# 3. Reproduce full data + ML pipeline
python src/ingest/ingest_history.py --start-date 2025-02-01 --end-date 2026-12-19
python src/ingest/clean_join.py
python src/training/train_baselines.py
python src/training/run_experiments.py

# 4. Run live forecast cycle into DynamoDB
python src/inference/predict.py --model-dir models/2026-12-19

# 5. Launch managed SageMaker CPU training job (optional, bills per training minute)
python src/training/launch_sagemaker.py

# 6. Build frontend locally
cd web && npm ci && npm run build
```

### Connect AWS Amplify Hosting
1. In AWS Console → **AWS Amplify** → **Create new app** → **GitHub** → select `sammyiqbal/FogMode-AWS` (`main`).
2. Amplify automatically detects `amplify.yml` (monorepo `appRoot: web`).
3. Add environment variable: `VITE_API_URL` = `https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com`
4. Deploy — you get a live HTTPS phone-ready URL.

---

## Important Caveats

- **Not medical advice:** Practice verdicts (`Go`, `Light session`, `Avoid`) are design choices sitting on CPCB PM2.5 bands.
- **Hourly band approximation:** CPCB AQI bands are officially defined for 24-hour averages; using them hour by hour is an approximation.
- **Quantile averaging approximation:** Averaging station quantiles to produce a ground forecast is an approximation.
- **Provisional live feeds:** Live CPCB-sourced readings via OpenAQ are uncensored and treated as provisional after automated quality filtering (`<0`, `>=999`, `>3h` zero runs, `>=6h` stuck sensor).

## Data Credits

- **OpenAQ** and its contributing data providers (station PM2.5 history & live readings)
- **Open-Meteo** (Historical Weather, Historical Forecast, Live Forecast — CC BY 4.0)
- **CAMS / Open-Meteo Air Quality** (global PM2.5 baseline & feature)
- **NASA FIRMS** (VIIRS satellite fire hotspots — 100,730 detections across Punjab/Haryana/Delhi)
