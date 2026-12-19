# Clear Air Window — Complete End-to-End AI/ML Execution Plan

> **Source Document:** `Clear Air Window: PM2.5 forecasting on AWS` (Dec 19, 2026 · Saman, 26 pages)  
> **Primary Working Region:** `ap-south-1` (Mumbai) — except reading the public OpenAQ S3 archive (`us-east-1`)  
> **First Test Location:** Sonipat, Haryana (`28.99° N, 77.02° E`) within Delhi-NCR  
> **How to use this plan:** Work sequentially through Phases 0–9. Do **not** start a phase until the previous phase passes its **"Done when"** gate. Phases tagged **`(Sunday cut)`** form the minimum end-to-end working demo path.

---

## Table of Contents

1. [Project Overview & Judging Alignment](#1-project-overview--judging-alignment)
2. [Scope & MVP Prioritization](#2-scope--mvp-prioritization)
3. [System Architecture & Data Flow](#3-system-architecture--data-flow)
4. [Repository Structure & Local Environment Setup](#4-repository-structure--local-environment-setup)
5. [Data Sources, APIs, Example Calls & Data Quality Rules](#5-data-sources-apis-example-calls--data-quality-rules)
6. [Step-by-Step Build Plan (Phases 0–9)](#6-step-by-step-build-plan-phases-09)
   - [Phase 0 — Accounts, Tools and Repository (Sunday cut)](#phase-0--accounts-tools-and-repository-sunday-cut)
   - [Phase 1 — Choose the Region and Stations (Sunday cut)](#phase-1--choose-the-region-and-stations-sunday-cut)
   - [Phase 2 — Historical Backfill into S3 (Sunday cut)](#phase-2--historical-backfill-into-s3-sunday-cut)
   - [Phase 3 — Clean and Join into One Dataset (Sunday cut)](#phase-3--clean-and-join-into-one-dataset-sunday-cut)
   - [Phase 4 — Explore and Set Baselines (Sunday cut)](#phase-4--explore-and-set-baselines-sunday-cut)
   - [Phase 5 — Train the Main Model (Sunday cut for LightGBM only)](#phase-5--train-the-main-model-sunday-cut-for-lightgbm-only)
   - [Phase 6 — Improve and Compare](#phase-6--improve-and-compare)
   - [Phase 7 — Deploy the Live Pipeline (Sunday cut, minimal)](#phase-7--deploy-the-live-pipeline-minimal-sunday-cut)
   - [Phase 8 — Front End (Sunday cut, minimal)](#phase-8--front-end-minimal-sunday-cut)
   - [Phase 9 — Monitoring, Documentation and Demo](#phase-9--monitoring-documentation-and-demo)
7. [Detailed AI/ML Design & Implementation Blueprint](#7-detailed-aiml-design--implementation-blueprint)
8. [AWS Implementation Details](#8-aws-implementation-details)
9. [Decision Layer, API Contract & Front-End Design](#9-decision-layer-api-contract--front-end-design)
10. [Risks, Fallbacks & Edge Cases](#10-risks-fallbacks--edge-cases)
11. [Testing Plan & Failure Drills](#11-testing-plan--failure-drills)
12. [Demo Script, Pitch, Resume Bullets & Submission Checklist](#12-demo-script-pitch-resume-bullets--submission-checklist)
13. [Important Gotchas & Verification Notes](#13-important-gotchas--verification-notes)
14. [Reference Sources](#14-reference-sources)

---

## 1. Project Overview & Judging Alignment

**Clear Air Window** forecasts hourly fine particulate matter (PM2.5, in µg/m³) for the next **48 hours** at nearby monitoring stations in Delhi-NCR and tells a campus cricket captain **which hour and which ground is safest for practice** during winter smog.

- **Target User:** Captain of a college cricket team in Delhi-NCR (Sonipat, Haryana is the first test region) who must pick a practice slot between **5:00 AM and 7:00 PM IST**, with no reliable way to know whether the air at his ground will be bad at 6 AM or better at 4 PM.
- **Core Problem:** Existing air quality apps show only the *current* AQI from a single station that is often hours old and kilometres away. They do not forecast ahead, do not quantify how much to trust each reading, and do not turn raw numbers into an actionable decision.
- **Three-Layer Solution:**
  1. **Ingestion:** Pull hourly PM2.5 from several stations plus weather and satellite fire data, recording a freshness timestamp for every reading.
  2. **Forecasting:** A model trained on AWS predicts PM2.5 for the next 48 hours as a **10th–50th–90th percentile range** (low–median–high), not a single point estimate.
  3. **Decision:** A ranked list of grounds and practice time slots, each with a verdict (`Go`, `Light session`, `Avoid`), a plain-language reason, and a confidence label (`High`, `Medium`, `Low`).

### Alignment with Judging Criteria

| Criterion | How This Project Answers It |
|---|---|
| **Idea and impact** | One named user, one winter moment, a concrete decision he can act on the next morning |
| **Built on AWS** | SageMaker AI, Lambda, EventBridge Scheduler, DynamoDB, S3, API Gateway, Amplify Hosting (plus SSM, CloudWatch, IAM, optional Step Functions & SNS), all targeted to the Free Tier / Free plan |
| **Design and usability** | One mobile-first screen: pick a ground, see the best window, tap to see why |
| **Execution** | Live forecast API endpoint + working front end + honest baseline comparison table proving where the model helps |

---

## 2. Scope & MVP Prioritization

| Priority | Features |
|---|---|
| **Must have (MVP)** | 3–6 stations around one city; hourly PM2.5 history; gradient-boosted (LightGBM) forecast for 6, 12, 24, and 48 hours ahead; best-window recommendation; deployed web page |
| **Should have** | Quantile uncertainty ranges (q10, q50, q90); freshness & distance score; second model for comparison; drift chart comparing past forecasts to actuals |
| **Could have (stretch)** | SMS or email alerts through SNS (21:00 IST daily + verdict flip); neural model (GRU/LSTM or Chronos); additional satellite features |
| **Out of scope** | Country-wide forecasting; native mobile apps; medical/health advice beyond a simple threshold guide |

---

## 3. System Architecture & Data Flow

The system operates **three loops** around **one shared data store** (`S3` for bulk history & model artifacts + `DynamoDB` for the fast recent window):

1. **Hourly loop:** Turns fresh station, weather, and fire readings into 48-hour forecasts and practice slot recommendations.
2. **Weekly loop:** Retrains the quantile models on SageMaker (CPU only) and promotes a new version only if validation error improves.
3. **Daily loop:** Matches yesterday's forecasts against newly arrived actual readings to compute live errors and populate the drift chart.

```mermaid
flowchart TD
    subgraph Sources["1. Public Data Sources"]
        OAQ["OpenAQ\n(station PM2.5: API v3 + S3 archive)"]
        OM["Open-Meteo\n(weather + CAMS PM2.5 forecast)"]
        FIRMS["NASA FIRMS\n(VIIRS satellite fire hotspots)"]
    end

    subgraph Ingest["2. Scheduled Ingestion"]
        EB["EventBridge Scheduler\n(hourly, daily, weekly crons in UTC)"]
        LI["Lambda: ingest_aq & ingest_weather\n(clean, filter, validate, tag freshness)"]
    end

    subgraph Store["3. Shared Data Store"]
        S3["S3 Bucket\nraw/ | clean/ | models/ | forecasts/"]
        DDB["DynamoDB Tables\nstations | grounds | readings | forecasts | recommendations"]
    end

    subgraph Compute["4. Training, Inference, Decision & Serving"]
        SM["SageMaker Training Job\n(weekly, CPU ml.m5.large, script mode)"]
        BF["Lambda: build_features\n(hourly feature row per station & horizon)"]
        LP["Lambda: predict\n(loads LightGBM from S3 -> q10/q50/q90)"]
        LR["Lambda: recommend\n(freshness weighting, slot scoring, verdicts)"]
        BA["Lambda: backfill_actuals\n(daily error vs actuals -> drift chart)"]
        API["API Gateway (HTTP API)\n-> Lambda: api_forecast"]
    end

    WEB["AWS Amplify Web App\n(mobile-first ground picker & best window)"]

    OAQ --> LI
    OM --> LI
    FIRMS --> LI
    EB --> LI
    LI --> S3
    LI --> DDB

    EB --> SM
    S3 --> SM
    SM --> S3

    EB --> BF
    DDB --> BF
    S3 --> BF
    BF --> S3

    EB --> LP
    S3 --> LP
    LP --> DDB
    LP --> S3

    LP --> LR
    DDB --> LR
    LR --> DDB

    EB --> BA
    DDB --> BA
    S3 --> BA

    DDB --> API
    API --> WEB
```

### Step-by-Step Data Flow

1. **Hourly ingestion:** EventBridge triggers `ingest_aq` (minute 10 UTC) and `ingest_weather` (minute 12 UTC). They call OpenAQ, Open-Meteo (weather + CAMS), and once daily NASA FIRMS; filter out bad values; write latest readings to DynamoDB and raw snapshots to S3.
2. **Features and prediction:** `build_features` (minute 18 UTC) reads latest readings and weather forecasts and writes one feature row per station and horizon as Parquet to S3. `predict` (minute 20 UTC) loads the active model from S3 (cached across warm invocations) and writes 10th, 50th, and 90th percentile PM2.5 for the next 48 hours to DynamoDB `forecasts` (and archive to S3 `forecasts/`).
3. **Decision:** `recommend` runs after `predict`, fuses nearby stations into a ground-level forecast using freshness and distance weights, scores every candidate practice slot, assigns verdicts and rule-based reasons, and writes ranked results to DynamoDB `recommendations`.
4. **Serving:** The Amplify-hosted web app calls API Gateway (`GET /forecast`, `GET /stations`, `GET /health`); `api_forecast` reads DynamoDB and returns JSON.
5. **Weekly training:** A scheduled SageMaker training job (Saturday 22:00 UTC) reads historical training/validation data from S3, trains the three quantile models, outputs `model.tar.gz` containing model files and `metrics.json`, and updates the active model alias **only if validation error improves**.
6. **Daily evaluation:** `backfill_actuals` (01:30 UTC daily) joins yesterday's issued forecasts against newly arrived actual readings, computes errors, and stores drift metrics.

### Core Architectural Design Decisions

- **Serverless first:** Lambda, DynamoDB on-demand, and S3 cost almost nothing when idle — ideal for a hackathon/student budget.
- **S3 for history, DynamoDB for the recent window:** Training reads bulk Parquet files from S3; the web app performs tiny, fast lookups in DynamoDB (with TTL expiration).
- **Train on SageMaker, predict in Lambda:** Managed SageMaker CPU compute gives a strong AWS ML story; running hourly inference for 6 stations in Lambda avoids paying for an always-on endpoint.
- **Provenance on every output:** Every forecast carries `model_version`, `issued_at`, reading ages, and station weights so the UI can explain itself.
- **Fallbacks at every step:** If ingestion fails, serve the last good result with its age. If station data is stale (>6h) or the ML model fails, fall back to the CAMS forecast and label it clearly.

---

## 4. Repository Structure & Local Environment Setup

Create the repository with this exact layout from Section 8 of the PDF:

```text
clear-air-window/
├── README.md
├── config/
│   ├── stations.json          # 6 selected OpenAQ station IDs, sensor IDs, coords, coverage
│   ├── grounds.json           # 3 practice grounds mapped to nearest 2 stations
│   └── thresholds.json        # CPCB bands, verdict cutoffs, tau/lambda/risk-penalty params
├── src/
│   ├── ingest/
│   │   ├── ingest_history.py  # Phase 2 reproducible historical backfill into S3
│   │   ├── openaq.py          # OpenAQ S3 archive + API v3 live/gap-fill client
│   │   ├── openmeteo.py       # Archive, Historical Forecast, Forecast, CAMS Air Quality
│   │   ├── firms.py           # NASA FIRMS VIIRS hotspot fetcher & daily aggregator
│   │   └── quality.py         # DataMeet/CEEW cleaning filters & UTC enforcement
│   ├── features/
│   │   ├── build_features.py  # Stacked (station, t, h) feature pipeline (train + live)
│   │   └── freshness.py       # Exponential age/distance weighting & confidence score
│   ├── training/
│   │   ├── train.py           # SageMaker script-mode entry point (LightGBM q10/q50/q90)
│   │   ├── train_baselines.py # Persistence, same-hour-yesterday, CAMS, Ridge regression
│   │   ├── train_neural.py    # Optional GRU/LSTM on 72h windows & AutoGluon/Chronos
│   │   ├── requirements.txt   # lightgbm, pandas, pyarrow, scikit-learn (for SageMaker)
│   │   └── evaluate.py        # MAE, RMSE, skill, category acc, coverage, pinball, alerts
│   ├── inference/
│   │   ├── predict.py         # Lambda handler: load model from S3 -> 48h quantiles
│   │   ├── recommend.py       # Lambda handler: fusion, slot scoring, verdicts, reasons
│   │   └── backfill_actuals.py# Daily Lambda: join forecasts to actuals for drift view
│   └── api/
│       └── api_forecast.py    # API Gateway Lambda: GET /forecast, /stations, /health
├── infra/
│   ├── template.yaml          # AWS SAM or CDK stack (S3, DDB, Lambdas, API GW, Alarms)
│   └── schedules/             # EventBridge Scheduler cron definitions (UTC)
├── web/                       # React (Vite) or static HTML front end for AWS Amplify
├── notebooks/
│   └── exploration.ipynb      # Phase 4 EDA plots (diurnal, monthly, lag correlations)
├── reports/
│   ├── data_report.md         # Phase 3 row counts, missing rates, outlier counts
│   ├── baselines.md           # Phase 4 baseline metrics per horizon
│   ├── ablation.md            # Phase 6 feature-group ablation numbers
│   └── results.md             # Final comparison across all models & baselines
└── tests/
    ├── test_quality.py        # Zeros, negatives, 999s, repeated values
    ├── test_features.py       # Zero lookahead leakage + exact column order match
    ├── test_freshness.py      # Bounds, monotonicity, fresh-near ≈ 1, old-far ≈ 0
    └── test_recommend.py      # Verdict thresholds, tie-breaks, all-Avoid, CAMS fallback
```

> **Note:** `ingest_history.py`, `train_baselines.py`, `train_neural.py`, `backfill_actuals.py`, `reports/data_report.md`, and the test file names are added inside the PDF's exact folder structure so every phase has a clear home.

### Required Local Tools

- **AWS CLI v2** (`aws --version`)
- **Python 3.11** with a virtual environment (`python3.11 -m venv .venv && source .venv/bin/activate`)
- **Git**
- **Node.js 20** (for the `web/` front end)
- **Suggested local Python packages** (implementation helper):
  ```text
  awscli
  boto3
  requests
  pandas
  numpy
  pyarrow
  lightgbm
  scikit-learn
  matplotlib
  seaborn
  pytest
  sagemaker
  # Optional for Phase 6 comparison models:
  torch
  autogluon.timeseries
  ```

---

## 5. Data Sources, APIs, Example Calls & Data Quality Rules

### All 8 Data Sources

| # | Source | What You Get | Access & Auth | Limits & Notes | Role |
|---|---|---|---|---|---|
| 1 | **OpenAQ archive on AWS** | Daily gzipped CSV of every station's readings, narrow format (`location_id, sensor_id, datetime, lat, lon, parameter, units, value`) | Public S3 bucket `s3://openaq-data-archive/records/csv.gz/`, region `us-east-1`, `--no-sign-request` (no AWS account needed) | Written **72 hours** after day end, so newest 3 days are missing | Training history |
| 2 | **OpenAQ API v3** | Locations, sensors, latest and hourly readings | `https://api.openaq.org/v3`, free key from `explore.openaq.org/register` via `X-API-Key` header | **60 req/min, 2,000 req/hr**; HTTP 429 on limit (repeated overuse risks ban) | Live ingestion & 3-day gap fill |
| 3 | **Open-Meteo Historical Weather** | Hourly reanalysis: ERA5 (`0.25°`, from 1940), ERA5-Land (`0.1°`), ECMWF IFS (`9 km`, from 2017) | `https://archive-api.open-meteo.com/v1/archive` (no key) | ERA5 has **~5-day delay** | Training weather at time *t* |
| 4 | **Open-Meteo Historical Forecast** | Archived past forecasts *as they were issued* (from 2021 or 2022 depending on model) | `https://historical-forecast-api.open-meteo.com/v1/forecast` (no key) | Same variables as live Forecast API | Training weather at target *t+h* (prevents leakage!) |
| 5 | **Open-Meteo Forecast** | Up to 16 days hourly: temperature, humidity, wind speed & direction, pressure, rain, cloud, visibility, boundary layer height | `https://api.open-meteo.com/v1/forecast` (no key, `past_days` up to 92) | Free non-commercial up to **10,000 calls/day**; attribution required (CC BY 4.0) | Weather inputs at inference |
| 6 | **Open-Meteo Air Quality** | PM2.5 and PM10 from global **CAMS** model (~45 km grid outside Europe; 3-hourly source interpolated to hourly) | `https://air-quality-api.open-meteo.com/v1/air-quality` (no key) | Global CAMS starts **Aug 2022**; 5-day default (7 max); `past_days` ≤ 92; `start_date`/`end_date` supported; must credit CAMS & Open-Meteo | Baseline to beat + extra feature |
| 7 | **NASA FIRMS** | Satellite fire hotspots (VIIRS) in CSV | `/api/area/csv/[MAP_KEY]/[SOURCE]/[west,south,east,north]/[DAY_RANGE]/[DATE]`, free `MAP_KEY` | `DAY_RANGE` 1–10 per call; NRT sources: `VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT` (use `_SP` Standard Processing for older archive dates) | Stubble-burning feature |
| 8 | **CPCB CCR Portal** | Official CAAQMS station data (15-min and hourly) | Manual download via advanced search (no API listed on data.gov.in) | Date-range limits; website often slow | Fallback & cross-check only |

### Exact Example API Calls (Sonipat: `28.99° N, 77.02° E`)

```bash
# 1. Download one station-year of OpenAQ archive history (no AWS account needed)
aws s3 cp --no-sign-request \
  s3://openaq-data-archive/records/csv.gz/locationid=<ID>/year=2024 ./data --recursive

# 2. Confirm PM2.5 parameter ID first, then find PM2.5 stations within 25 km
curl -H "X-API-Key: $OPENAQ_KEY" "https://api.openaq.org/v3/parameters"
curl -H "X-API-Key: $OPENAQ_KEY" \
  "https://api.openaq.org/v3/locations?coordinates=28.99,77.02&radius=25000&parameters_id=2&limit=100"

# 3. Precomputed hourly values for one sensor (sensor IDs appear on each location record)
curl -H "X-API-Key: $OPENAQ_KEY" \
  "https://api.openaq.org/v3/sensors/<SENSOR_ID>/hours?datetime_from=2026-12-18T00:00:00Z&datetime_to=2026-12-19T00:00:00Z&limit=1000"

# 4. Latest reading for one station
curl -H "X-API-Key: $OPENAQ_KEY" \
  "https://api.openaq.org/v3/locations/<ID>/latest"

# 5. Weather history for training (store/convert to UTC in your pipeline!)
curl "https://archive-api.open-meteo.com/v1/archive?latitude=28.99&longitude=77.02&start_date=2023-10-01&end_date=2024-02-29&hourly=temperature_2m,relative_humidity_2m,dew_point_2m,surface_pressure,wind_speed_10m,wind_direction_10m,precipitation,cloud_cover&timezone=UTC"

# 6. Weather forecast with boundary layer height & visibility
curl "https://api.open-meteo.com/v1/forecast?latitude=28.99&longitude=77.02&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,surface_pressure,precipitation,cloud_cover,boundary_layer_height,visibility&forecast_days=3&past_days=3&timezone=UTC"

# 7. CAMS PM2.5 forecast (baseline + feature)
curl "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=28.99&longitude=77.02&hourly=pm2_5,pm10&forecast_days=3&past_days=5&timezone=UTC"

# 8. NASA FIRMS fires in Punjab, Haryana, and Delhi (bbox: west=73, south=27, east=79, north=32) for last 3 days
curl "https://firms.modaps.eosdis.nasa.gov/api/area/csv/$FIRMS_KEY/VIIRS_SNPP_NRT/73,27,79,32/3"
```

> **Timezone rule:** Notice the PDF examples show `timezone=Asia/Kolkata`, while the data quality rule mandates **storing everything in UTC and converting to IST (`UTC+05:30`) only at the screen**. Using `timezone=UTC` in API calls avoids DST/offset confusion; if you ever pass `Asia/Kolkata`, immediately convert timestamps to UTC before storing.

### Data Quality Rules (Apply Before Anything Else)

1. **Treat live readings as provisional:** Per CEEW's 2021 review, the live 15-min CPCB feed is uncensored while archived data undergoes QA/QC.
2. **Filter impossible values** (DataMeet community guidance applied to OpenAQ rows):
   - Drop values `< 0` (negative)
   - Drop values `>= 999` (sentinel/malfunction values)
   - Drop `0` when it repeats for **more than 3 consecutive hours**
   - Drop identical values that repeat (stuck sensor) for **6 or more consecutive hours**
3. **Always keep the reading's original timestamp** (`source_ts_utc`) for the freshness score.
4. **One timezone everywhere:** Store UTC; convert to IST (`UTC+05:30`) only in the UI/API response display layer.
5. **Respect station licenses & attributions:** OpenAQ licenses vary by provider; Open-Meteo requires attribution (CC BY 4.0) and CAMS requires credit. Display all credits in the app footer.

### Expected Dataset Size

- **3 winters** (October–March: `2022-23`, `2023-24`, `2024-25`) × **6 stations** ≈ `6 × 3 × 182 × 24` ≈ **78,000 hourly rows** before cleaning.
- Full-year dataset (365 days) doubles this to ~157,000 rows.
- When stacked for training across every 3rd horizon (`h ∈ {3, 6, 9, ..., 48}`, i.e. 16 horizons per row), total training samples are ~1.2M rows — still comfortably trainable in minutes on a laptop or a single CPU `ml.m5.large` SageMaker instance.

---

## 6. Step-by-Step Build Plan (Phases 0–9)

### Phase 0 — Accounts, Tools and Repository `(Sunday cut)`

- [ ] Create a **new** AWS account. Only new customers qualify for up to **\$200** in Free Tier credits (\$100 at sign-up + up to \$100 from console activities). Existing/past AWS account holders are ineligible. Most new sign-ups do not require a payment method.
- [ ] Select the **Free plan** at sign-up and record the expiry date from the Billing page. It lasts up to **6 months** or until credits run out (after which AWS suspends the account and keeps data for **90 days** unless upgraded — always keep code in GitHub and export results).
- [ ] **IMPORTANT before toggling features:** Do **not** prematurely switch on "advanced features" (multi-region, granular permissions), as enabling them ends eligibility to earn the extra **\$100** credits. Finish the console activities first!
- [ ] Check the official AWS Free plan services list and confirm **S3, Lambda, DynamoDB, EventBridge, API Gateway, Amplify, SNS, and SageMaker AI** are available. If restricted to a single region, use that region (nothing in the architecture strictly requires Mumbai).
- [ ] Turn on **MFA** for the root user, create an admin user in IAM Identity Center (or an IAM user), and stop using root.
- [ ] Set AWS Budgets email alerts at **\$5** and **\$20**.
- [ ] Choose **`ap-south-1` (Mumbai)** as working region (except OpenAQ archive reads from `us-east-1`).
- [ ] Register for an **OpenAQ API key** (`explore.openaq.org/register`) and a **NASA FIRMS `MAP_KEY`**; store both in **AWS Systems Manager Parameter Store** as `SecureString`:
  ```bash
  aws ssm put-parameter --name /clear-air-window/openaq-api-key --type SecureString --value "<YOUR_OPENAQ_KEY>" --region ap-south-1
  aws ssm put-parameter --name /clear-air-window/firms-map-key --type SecureString --value "<YOUR_FIRMS_KEY>" --region ap-south-1
  ```
- [ ] Install AWS CLI v2, Python 3.11, Git, and Node 20. Run `aws configure sso` (or `aws configure`).
- [ ] Initialize the GitHub repository with the layout in [Section 4](#4-repository-structure--local-environment-setup).

**Done when:** `aws sts get-caller-identity` succeeds and both OpenAQ and NASA FIRMS keys return data from a test call.

---

### Phase 1 — Choose the Region and Stations `(Sunday cut)`

- [ ] Confirm PM2.5's `parameters_id` via `GET /v3/parameters` (expected `parameters_id=2`).
- [ ] Call `GET /v3/locations` with `radius=25000` and `limit=100` around 3–4 Delhi-NCR anchor points:
  - Sonipat (`28.99, 77.02`)
  - Delhi North (e.g., `28.74, 77.15`)
  - Gurugram (e.g., `28.46, 77.03`)
  - Noida (e.g., `28.54, 77.39`)
- [ ] For each candidate station, record `location_id`, `name`, `lat`, `lon`, PM2.5 `sensor_id`, `provider`/license, and first/last reported timestamps (`datetimeFirst`, `datetimeLast`).
- [ ] Check hourly coverage across **October–February of the last two winters** (either via S3 archive listing or sampled API calls). Keep only stations with **≥ 70%** hourly coverage.
- [ ] Select **6 stations** intentionally arranged for spatial/freshness testing:
  - **2 close together** (to test freshness/distance fusion when one lags or goes stale)
  - **2 mid-distance**
  - **2 far**
- [ ] Define **3 practice grounds** (real campus/city grounds or clearly marked illustrative test grounds) and map each to its **nearest 2 stations** (precompute Haversine distance in km). Save in `config/stations.json` and `config/grounds.json`.

Example `config/grounds.json`:
```json
{
  "A": {
    "name": "Ground A — Sonipat Campus",
    "lat": 28.99,
    "lon": 77.02,
    "stations": [
      {"station_id": "S1", "distance_km": 2.1},
      {"station_id": "S2", "distance_km": 8.4}
    ]
  }
}
```

**Done when:** You have a verified table (and `config/stations.json`) of 6 station IDs, coordinates, sensor IDs, licenses, and coverage percentages.

---

### Phase 2 — Historical Backfill into S3 `(Sunday cut)`

- [ ] Create private S3 bucket `clear-air-window-<yourname>` in `ap-south-1` with prefixes `raw/`, `clean/`, `models/`, `forecasts/`. Block all public access. Tag bucket with `project=clear-air-window`.
- [ ] Add S3 lifecycle rule to transition `raw/` objects to **Infrequent Access** after 60 days.
- [ ] **OpenAQ history (3 winters: Oct–Mar 2022–23, 2023–24, 2024–25):**
  - Copy each of the 6 stations from `s3://openaq-data-archive/records/csv.gz/locationid=<ID>/year=<YYYY>/` using `--no-sign-request` (filter to Oct–Mar months for those years). Upload to `s3://clear-air-window-<yourname>/raw/openaq/`.
  - Note: OpenAQ archive files have a 72-hour lag. For the **newest 3 days**, pull hourly values from `GET /v3/sensors/<SENSOR_ID>/hours` and append.
- [ ] **Open-Meteo Historical Weather (ERA5 / ERA5-Land / IFS):**
  - Pull hourly weather for each station's `(lat, lon)` over the exact same dates (use `timezone=UTC`). Save to `raw/weather/`.
  - Variables: `temperature_2m, relative_humidity_2m, dew_point_2m, surface_pressure, wind_speed_10m, wind_direction_10m, precipitation, cloud_cover`.
- [ ] **Open-Meteo Historical Forecast (2023 onward):**
  - Pull archived past forecasts *as issued* from `historical-forecast-api.open-meteo.com/v1/forecast` for the same station coords and variables **plus** `boundary_layer_height, visibility`. Save to `raw/weather_forecast/`.
  - *Why this is critical:* At prediction time in production, you only have a weather *forecast* for `t+h`, not ground-truth reanalysis. Training target-time weather features on archived forecasts prevents unrealistic accuracy inflation.
- [ ] **NASA FIRMS fire hotspots (Punjab, Haryana, Delhi bbox `73,27,79,32`):**
  - Fetch in **10-day chunks** (`DAY_RANGE=10`). Use **Standard Processing (`_SP`)** source (e.g., `VIIRS_SNPP_SP`) for historical dates older than NRT retention (~2 months), and `_NRT` for recent days.
  - Aggregate to daily rows: `date_utc`, `fire_count`, `total_frp` (sum of Fire Radiative Power). Save to `raw/fires/`.
  - Respect rate limits (add polite retry/backoff between chunks).
- [ ] **Open-Meteo CAMS PM2.5:**
  - Pull for each station's `(lat, lon)` **one month at a time** using `start_date` and `end_date` (global data starts Aug 2022).
  - Source fields are 3-hourly (Open-Meteo serves hourly interpolated values; verify no gaps remain). Save to `raw/cams/`.
- [ ] Wrap all steps into a single reproducible CLI script `src/ingest/ingest_history.py` (with `--start-date`, `--end-date`, `--dry-run`, `--bucket`).

**Done when:** Every source (`openaq`, `weather`, `weather_forecast`, `fires`, `cams`) has files in S3 covering the aligned date range, and `ingest_history.py` reproduces them from scratch.

---

### Phase 3 — Clean and Join into One Dataset `(Sunday cut)`

- [ ] Convert raw OpenAQ gzipped CSVs to Parquet, keeping columns:
  - `station_id`
  - `ts_utc` (floored/aligned to top of hour UTC)
  - `pm25` (float, in µg/m³; verify `parameter == "pm25"` and `units` consistency)
  - `source_ts_utc` (original reading timestamp for freshness tracking)
- [ ] Deduplicate any repeated `(station_id, ts_utc)` rows (e.g., keep latest `source_ts_utc` or mean if identical hour has multiple sensors; select one primary PM2.5 `sensor_id` per station).
- [ ] Apply data quality filters (`src/ingest/quality.py`) in order:
  1. Flag & set to `NaN` any `pm25 < 0`
  2. Flag & set to `NaN` any `pm25 >= 999`
  3. Flag & set to `NaN` runs of `pm25 == 0` lasting **> 3 consecutive hours**
  4. Flag & set to `NaN` runs of identical `pm25` values lasting **>= 6 consecutive hours** (stuck sensor)
- [ ] **Resample every station to a strict hourly UTC grid** (`pd.date_range(start, end, freq="h", tz="UTC")`). Create `is_missing = pm25.isna().astype(int)`. **Do NOT forward-fill or impute yet** (imputers/fills must never leak across time splits and must be fit on train only where used).
- [ ] Join:
  - `weather` (reanalysis) on `(station_id, ts_utc)` for time-`t` conditions
  - `weather_forecast` (historical forecast) stored with prefix e.g. `fc_` so it can be joined at target time `t+h` without confusion (keep both tables or embed aligned)
  - `cams` (`cams_pm25`, `cams_pm10`) on `(station_id, ts_utc)`
  - `fires` (`fire_count_1d`, `fire_frp_1d`, plus rolling 3d and 7d sums computed strictly backward-looking!) joined on `date_utc` (shifted appropriately so day `d` uses only fires observed before time `t` — e.g. previous completed day to prevent intra-day leakage)
- [ ] Write `s3://clear-air-window-<yourname>/clean/dataset.parquet` (and weather-forecast lookup Parquet `clean/weather_forecast.parquet`).
- [ ] Generate `reports/data_report.md` containing:
  - Total rows per station & date span
  - Missing rate (`%`) per station and by month
  - Outlier counts dropped per rule (negative, ≥999, >3h zeros, ≥6h stuck)

**Done when:** `assert not df.duplicated(subset=["station_id", "ts_utc"]).any()` passes and `reports/data_report.md` shows missing rate per station.

---

### Phase 4 — Explore and Set Baselines `(Sunday cut)`

Create `notebooks/exploration.ipynb` and `src/training/train_baselines.py`:

- [ ] **EDA Plots:**
  - PM2.5 by **hour of day (IST)** — verify expected winter morning/evening peaks and afternoon dip (mixing layer deepening).
  - PM2.5 by **month (Oct–Mar)** — verify Diwali/stubble-burning rise (Oct–Nov) and winter inversion (Dec–Jan).
  - **Cross-station correlation heatmap/curves** at lags `0, 1, 2, ..., 12` hours — confirms which neighbours lead upwind pollution transport.
  - Missingness timeline per station & PM2.5 distribution (heavy right tail → motivates quantile regression).
- [ ] **Strict Time-Based Train / Validation / Test Split (NEVER shuffle!):**
  - Suppose your 3 winters are `2022-23`, `2023-24`, `2024-25`:
    - **Train:** Start of winter 1 up to **31 Dec of winter 2** (`<= 2023-12-31 23:00 UTC`)
    - **Validation:** **Jan–Feb (–Mar) of winter 2** (`2024-01-01` to `2024-02-29 23:00 UTC`) *(note: also check horizon boundary so `t + h` never crosses from train into val or val into test!)*
    - **Test:** **Final winter** (`2024-10-01` to `2025-03-31`) — **lock this away**; do not tune features or hyperparameters on it!
- [ ] **Compute the 3 Mandatory Baselines on the Test Set** for horizons `h ∈ {6, 12, 24, 48}`:
  1. **Persistence:** $\hat{y}_{t+h} = y_t$ (latest valid value available at `t`)
  2. **Same hour yesterday:** $\hat{y}_{t+h} = y_{t+h-24}$ (or most recent matching hour $\le t$)
  3. **CAMS forecast:** Open-Meteo Air Quality PM2.5 value at `t+h`
- [ ] Record for each baseline and horizon:
  - **MAE** (µg/m³)
  - **RMSE** (µg/m³)
  - **Category accuracy** (share landing in the exact right CPCB PM2.5 band — also track "within one AQI category" as specified in Phase 4)
- [ ] Save formatted markdown table to `reports/baselines.md`.

**Done when:** `reports/baselines.md` contains the complete baseline table for horizons 6, 12, 24, and 48 hours.

---

### Phase 5 — Train the Main Model `(Sunday cut for LightGBM only)`

- [ ] Build the stacked supervised feature table (`src/features/build_features.py`) covering **all feature groups from Section 7** (you can start with core groups for Sunday cut, then add neighbours/freshness in Phase 6).
- [ ] **Horizon stacking:** For each `(station_id, t)`, generate rows for `h` (subsample every 3rd horizon during training: `h ∈ {3, 6, 9, 12, 15, 18, 21, 24, 27, 30, 33, 36, 39, 42, 45, 48}` — or include `h=1, 2` too if testing very short horizons). Pass `h` directly as a numeric feature.
- [ ] Save `clean/train/train.parquet`, `clean/val/val.parquet`, and `clean/test/test.parquet` (plus `feature_columns.json`) to S3 so SageMaker can read directly from channels.
- [ ] **Run locally first** to verify end-to-end training, memory, loss curves, and prediction sanity:
  - Train **3 separate LightGBM models** with `objective="quantile"` and `alpha ∈ {0.1, 0.5, 0.9}` (`metric="quantile"`).
  - Post-process to prevent quantile crossing at inference: enforce `q10 <= q50 <= q90` (e.g., sort the three predictions per row, or clamp `q10 = min(q10, q50)`, `q90 = max(q90, q50)`).
  - Evaluate on **validation set** first; tune `num_leaves`, `learning_rate`, `n_estimators` (with early stopping on val pinball loss), `min_child_samples`, `subsample`, `colsample_bytree`.
- [ ] **Run the same training script as a SageMaker Training Job** (CPU `ml.m5.large`, script mode — exact snippet in [Section 8](#training-on-sagemaker)).
  - Remember `src/training/requirements.txt` must list `lightgbm`, `pandas`, `pyarrow` because LightGBM is not in the stock SageMaker scikit-learn container.
  - Write `model_q10.txt`, `model_q50.txt`, `model_q90.txt`, `feature_columns.json`, and `metrics.json` to `/opt/ml/model`. SageMaker packs them into `model.tar.gz` under `s3://clear-air-window-<yourname>/models/`.
- [ ] Run **once** on the held-out test set. Save model files, `feature_columns.json`, and `metrics.json` under `models/<YYYY-MM-DD>/` (and maintain a `models/current.json` pointer/alias).

**Done when:** The median (`q50`) LightGBM model beats **both persistence and CAMS** on test MAE at **12, 24, and 48 hours** — OR you have an honest, well-evidenced explanation of where and why it does/doesn't.

---

### Phase 6 — Improve and Compare

- [ ] **Add neighbour-station features** (computed strictly at `<= t`):
  - Mean PM2.5 of the 3 nearest stations at `t`, `t - 3h`, and `t - 6h`
  - **Wind-direction-weighted upwind average:** weight each neighbour by how directly the wind blows *from* the neighbour *toward* the target station (formula in [Section 7](#upwind-neighbour-average-formula))
- [ ] **Add data-quality / freshness features** (`src/features/freshness.py`):
  - `hours_since_last_valid`
  - `missing_hours_last_24h`
  - Station freshness weight (tune `τ` and `λ` on validation data; start at `τ = 3 h`, `λ = 10 km`)
- [ ] **Train the 3 comparison models** (report **all four** models + baselines honestly in `reports/results.md`, even if LightGBM wins):
  1. **Ridge regression** on the exact same engineered features (with median imputation + `StandardScaler` fit on **train only**) — sanity check that gains aren't from model complexity alone.
  2. **GRU or LSTM** on **72-hour input windows** (PyTorch) — tests whether deep sequence learning beats engineered lags.
  3. **AutoGluon-TimeSeries** (AWS open-source library) including a pretrained **Chronos** model (zero-shot or fine-tuned) — automated TS ensemble benchmark + extra AWS open-source credit.
- [ ] **Run a systematic feature-group ablation** (keep hyperparameters & splits fixed; drop one group at a time and log ΔMAE at 6/12/24/48h and ΔPinball):
  - Full model
  - Minus **Weather** (both `t` and `t+h`)
  - Minus **Fires** (NASA FIRMS)
  - Minus **Neighbours** (spatial + upwind)
  - Minus **CAMS** forecast
  - Minus **Data quality / freshness**
- [ ] **Check uncertainty calibration:** Compute 80% interval coverage (share of true values where `q10 <= y <= q90`) per horizon on validation & test sets. Target ≈ **80%**. Report honestly (and optionally test conformal/offset recalibration on validation residuals if severely miscalibrated).
- [ ] Save ablation table and conclusions in `reports/ablation.md`, and complete model comparison in `reports/results.md`.

**Done when:** `reports/ablation.md` clearly quantifies which feature groups matter (with numbers) and `reports/results.md` has the complete honest comparison table.

---

### Phase 7 — Deploy the Live Pipeline `(Minimal: Sunday cut)`

- [ ] Provision the 5 **DynamoDB** tables (on-demand capacity + TTL enabled) from [Section 8](#dynamodb-tables). Seed `stations` and `grounds` from `config/stations.json` and `config/grounds.json`.
- [ ] Build and deploy all **Lambda functions** (Python 3.11, 512–1,024 MB, least-privilege IAM role per function):
  - `ingest_aq` (reads OpenAQ key from SSM; emits CloudWatch custom metric `data_age_minutes`)
  - `ingest_weather` (Open-Meteo Forecast + Air Quality hourly; NASA FIRMS once daily)
  - `build_features` (reads DynamoDB `readings` + S3 weather snapshot -> writes live feature Parquet to S3)
  - `predict` (**Lambda container image via ECR** because `lightgbm` + `pandas` exceed standard zip limits; loads `model.tar.gz` from S3, cached in global scope across warm calls)
  - `recommend` (freshness fusion, slot scoring, verdicts, plain-language reasons -> writes `recommendations`)
  - `api_forecast` (HTTP API handler for `GET /forecast`, `GET /stations`, `GET /health`)
  - `backfill_actuals` (daily evaluation for drift view)
- [ ] Choose prediction serving option (default: **Lambda loading model from S3** to avoid idle endpoint charges).
- [ ] Configure **EventBridge Scheduler** rules in UTC (see exact crons in [Section 8](#scheduling-eventbridge-scheduler-utc)). If timing between steps proves fragile, replace separate schedules with a single **Step Functions** standard workflow with retry/backoff.
- [ ] Put **API Gateway (HTTP API)** in front of `api_forecast`:
  - Routes: `GET /forecast`, `GET /stations`, `GET /health`
  - CORS restricted to your Amplify domain (plus `http://localhost:5173` during dev)
  - Throttling enabled (e.g., **10 requests/sec**, burst 20)
- [ ] Add **CloudWatch Alarms**:
  - Any Lambda fails **twice in a row**
  - Custom metric `data_age_minutes > 180` (data older than 3 hours)

**Done when:** The hourly pipeline runs **unattended for 48 hours** and `GET /forecast?ground=A&hours=2` returns fresh, valid JSON.

---

### Phase 8 — Front End `(Minimal: Sunday cut)`

- [ ] Build a **single mobile-first web page** in `web/` (React + Vite recommended, or plain HTML/JS).
- [ ] Set environment variable `VITE_API_URL` pointing to your API Gateway URL.
- [ ] Connect GitHub repo to **AWS Amplify Hosting** for automatic builds and HTTPS deployment.
- [ ] Implement all 7 UI zones (see [Section 9](#screen-design-mobile-first-top-to-bottom)): Header (w/ EN/HI toggle, IST time), Controls (ground, session length 1/2/3h, today/tomorrow), Best Window Card, 48-hour Range Chart (q50 line + shaded q10–q90 band + best slot highlight + CPCB background bands), Station List (sorted by weight, stale greyed out), collapsible "Why" Drawer, Footer (credits + health disclaimer + repo link).
- [ ] Build all 4 UI states: **loading skeleton**, **stale-data banner**, **error with retry**, **empty state**.
- [ ] Enforce accessibility rules: colour **AND** text word on verdicts, contrast ≥ `4.5:1`, tap targets ≥ `44 px`, plain explanation of `"fine particles (PM2.5)"` on first use.
- [ ] **Usability test:** Hand a phone-width screen to someone who has never seen the app and watch without helping.

**Done when:** A first-time user picks a ground and finds the best practice time within **10 seconds** without help.

---

### Phase 9 — Monitoring, Documentation and Demo

- [ ] Verify `backfill_actuals` logs every prediction and fills in actuals daily to compute live MAE/coverage; display a **drift view** chart (live error over recent days).
- [ ] Configure the **weekly EventBridge retraining trigger** (`cron(0 22 ? * SAT *)`) that launches a SageMaker training job, writes `models/<YYYY-MM-DD>/`, compares validation pinball/MAE against the active model, and **flips the `models/current.json` alias only if validation error improves**.
- [ ] *(Optional stretch)* Add **SNS email alerts**: daily 21:00 IST digest with tomorrow's best slot + verdict-flip alert when a planned slot crosses between `Go` and `Avoid`.
- [ ] Write `README.md` with: architecture diagram, setup instructions, data source credits, CPCB 24h-band & quantile-averaging caveats, and complete results table.
- [ ] Record a **2- to 3-minute demo video** following the script in [Section 12](#demo-script-about-3-minutes).
- [ ] **Cost-safety cleanup after judging/demo:** Delete any SageMaker endpoints first, stop notebooks, and review the Billing dashboard. Export any artifacts before Free plan expiry.

---

## 7. Detailed AI/ML Design & Implementation Blueprint

### Problem Formulation

- **Target:** PM2.5 (µg/m³) at monitoring station $s$ at future time $t + h$, for $h \in \{1, 2, \dots, 48\}$ hours.
- **Prediction cadence:** Every hour, using **only** information available at time $t$.
- **Outputs:** Three quantile estimates per station and future hour: $q_{10}$ (low), $q_{50}$ (median), $q_{90}$ (high).
- **Training strategy:** One LightGBM model per quantile (`0.1`, `0.5`, `0.9`), trained on **stacked** `(station, t, h)` rows where horizon $h$ is an explicit input feature. Subsample every **3rd horizon** during training ($h \in \{3, 6, 9, \dots, 48\}$) to keep memory and runtime small while covering the full 48h curve (at inference, query all 48 horizons $h = 1\dots 48$!).

### Complete Feature Specification (All 8 Groups)

| Group | Exact Features | Source |
|---|---|---|
| **1. Recent history** | PM2.5 lags at `1, 2, 3, 6, 12, 24, 48` hours; rolling `mean`, `max`, `std` over `3, 6, 12, 24` hours; difference/change over last `1` and `3` hours | OpenAQ |
| **2. Calendar** | Hour of day (target `t+h`, UTC/IST) and month as `sin`/`cos` cyclic pairs; day of week; **Diwali-week flag**; **weekend flag** | Holiday calendar |
| **3. Weather at time `t`** | Temperature, relative humidity, dew point, **fog proxy (`temp - dew_point`)**, wind speed, wind `u`/`v` (east/north) components, surface pressure & **24h pressure change**, rain in last `24h`, cloud cover | Open-Meteo (reanalysis for train / live for infer) |
| **4. Weather at target `t+h`** | Same weather variables as forecast for `t+h`, **plus boundary layer height (`boundary_layer_height`) and visibility (`visibility`)** | Open-Meteo Historical Forecast (train) / live Forecast (infer) |
| **5. Fires** | Regional hotspot count and total fire radiative power (FRP) over last **1, 3, and 7 days** | NASA FIRMS |
| **6. Model forecast** | CAMS PM2.5 forecast for target `t+h` | Open-Meteo Air Quality |
| **7. Neighbours** | Mean PM2.5 of 3 nearest stations at `t`, `t-3h`, `t-6h`; **upwind weighted average** | OpenAQ + wind vector |
| **8. Data quality** | Hours since last valid reading (`age_hours`); number of missing hours in last `24h`; station freshness weight | Pipeline |

### Key Mathematical Formulas

#### Quantile (Pinball) Loss

$$L_q(y, \hat{y}) = \max\!\big(q\,(y - \hat{y}),\ (q - 1)\,(y - \hat{y})\big)$$

For $q = 0.5$, this reduces to half MAE. For $q = 0.9$, under-predicting is penalized **9×** more heavily than over-predicting.

#### Freshness and Distance Weighting (Station-to-Ground Fusion)

For ground $g$ and nearby station $i$, with reading age $a_i(t)$ (hours) and Haversine distance $d_i$ (km):

$$w_i(t) = \exp\!\left(-\frac{a_i(t)}{\tau}\right) \cdot \exp\!\left(-\frac{d_i}{\lambda}\right), \qquad \hat{x}_g(t) = \frac{\sum_i w_i(t)\, x_i(t)}{\sum_i w_i(t)}$$

- **Starting parameters:** $\tau = 3\text{ hours}$, $\lambda = 10\text{ km}$ (tune both on validation data!).
- **Confidence score:** $\text{conf}_g(t) = \min\!\left(1,\ \sum_i w_i(t)\right)$
  - **High:** $\ge 0.7$
  - **Medium:** $0.4$ to $< 0.7$
  - **Low:** $< 0.4$
- *Intuition:* A fresh station 2 km away gets weight near 1; a 6-hour-old reading 25 km away scores $\exp(-2)\cdot\exp(-2.5) \approx 0.011$ (near 0).

#### Upwind Neighbour Average Formula

*(Implementation helper matching Section 5 description)*  
Open-Meteo `wind_direction_10m` ($\theta_{\text{from}}$, degrees clockwise from North) indicates the direction wind blows **from**. For target station $s$ and neighbour $j$:
1. Compute bearing $\beta_{s \to j}$ from target $s$ *toward* neighbour $j$ (degrees clockwise from North).
2. Upwind alignment score: $\alpha_{j} = \max\!\big(0,\ \cos(\text{rad}(\theta_{\text{from}} - \beta_{s \to j}))\big)$ (equals `1.0` when wind blows directly from $j$ to $s$; `0.0` when perpendicular or downwind).
3. Optional distance decay: $\tilde{w}_j = \alpha_j \cdot \exp(-d_{sj}/\lambda)$.
4. Compute weighted mean PM2.5 of neighbours at time $t$ (skipping missing/stale neighbours). If $\sum \tilde{w}_j = 0$, fall back to nearest-3 mean or `NaN`.

#### Wind East/North Components

*(Implementation helper matching meteorological convention)*
- $u = -\text{wind\_speed} \cdot \sin(\text{rad}(\theta_{\text{from}}))$ (eastward component)
- $v = -\text{wind\_speed} \cdot \cos(\text{rad}(\theta_{\text{from}}))$ (northward component)

### Models to Train & Compare

| Order | Model | Purpose |
|---|---|---|
| **1** | **LightGBM (quantile objective)** | Strong on tabular data with many engineered features; fast; **main production model** |
| **2** | **Ridge regression** (same features) | Simple linear check verifying gains aren't from complexity alone |
| **3** | **GRU or LSTM** on 72-hour windows | Tests whether raw sequence learning adds value over engineered lag features |
| **4** | **AutoGluon-TimeSeries** (AWS open-source) incl. pretrained **Chronos** | Fast benchmark vs automated TS ensembles; demonstrates AWS open-source tooling |

> Always report **all four models** + the **three baselines** honestly in one table, even if LightGBM beats the deep models.

### Evaluation Metrics Table

| Metric | Definition / Purpose | Report For |
|---|---|---|
| **MAE & RMSE (µg/m³)** | Typical error magnitude & sensitivity to large smog spikes | `h = 6, 12, 24, 48` |
| **Skill score** | $1 - \frac{\text{MAE}(\text{model})}{\text{MAE}(\text{persistence})}$ (positive = beats persistence) | `h = 6, 12, 24, 48` |
| **Category accuracy** | Share falling in the exact CPCB PM2.5 band: Good `0–30`, Satisfactory `31–60`, Moderate `61–90`, Poor `91–120`, Very Poor `121–250`, Severe `>250` *(also track within-1-band accuracy from Phase 4)* | `h = 6, 12, 24, 48` |
| **80% interval coverage** | Share of true values where `q10 <= y <= q90`; target ≈ **80%** | `h = 6, 12, 24, 48` |
| **Pinball loss** | Proper scoring rule for full quantile distribution (`q10, q50, q90`) | `h = 6, 12, 24, 48` |
| **Alert precision & recall** | Binary classification performance flagging **PM2.5 > 120 µg/m³** | `h = 12, 24` |
| **Error breakdown** | MAE/RMSE sliced by **station**, **hour of day**, and **month** | Held-out test set |

> **Required README Caveat:** CPCB's official AQI bands are defined for **24-hour averages**; applying them hour by hour is an approximation. State this plainly in `README.md` and the app footer.

### Leakage Guardrails Checklist

- [ ] Split **strictly by time** — never shuffle; never use final test winter for feature selection or hyperparameters.
- [ ] Ensure horizon target `t + h` does not leak across split boundaries (filter rows whose `t + h` crosses from train into val, or val into test).
- [ ] For target-time (`t + h`) weather features, **train on archived forecasts** (Historical Forecast API), **NOT** reanalysis (ERA5).
- [ ] Compute **all** lags and rolling stats using only past rows (`shift(1)` or closed strictly at `<= t`; e.g. `s.rolling(6).mean()` evaluated at row `t`).
- [ ] Fit scalers, imputers (for Ridge/LSTM), and calibration offsets on the **training set only**.
- [ ] Never pass a neighbour station reading with timestamp later than `t`.
- [ ] Save `feature_columns.json` alongside every model artifact and enforce exact column order at inference.

### Reference Skeleton: `src/training/train.py` (SageMaker Script Mode)

*(Starter blueprint following the PDF specification — adapt column loading to your finalized schema.)*

```python
import argparse, json, os
from pathlib import Path
import lightgbm as lgb
import numpy as np
import pandas as pd

def pinball_loss(y_true, y_pred, q):
    diff = y_true - y_pred
    return float(np.mean(np.maximum(q * diff, (q - 1.0) * diff)))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quantiles", type=str, default="0.1,0.5,0.9")
    parser.add_argument("--num_leaves", type=int, default=63)
    parser.add_argument("--learning_rate", type=float, default=0.05)
    parser.add_argument("--n_estimators", type=int, default=2000)
    parser.add_argument("--train", type=str, default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    parser.add_argument("--val", type=str, default=os.environ.get("SM_CHANNEL_VAL", "/opt/ml/input/data/val"))
    parser.add_argument("--model_dir", type=str, default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    args = parser.parse_args()

    train_df = pd.read_parquet(args.train)
    val_df = pd.read_parquet(args.val)

    drop_cols = {"target_pm25", "station_id", "ts_utc", "target_ts_utc"}
    feature_cols = [c for c in train_df.columns if c not in drop_cols]

    X_train, y_train = train_df[feature_cols], train_df["target_pm25"]
    X_val, y_val = val_df[feature_cols], val_df["target_pm25"]

    out_dir = Path(args.model_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    quantiles = [float(q) for q in args.quantiles.split(",")]
    metrics = {"quantiles": {}, "val_rows": len(val_df), "n_features": len(feature_cols)}
    val_preds = {}

    for q in quantiles:
        model = lgb.LGBMRegressor(
            objective="quantile",
            alpha=q,
            num_leaves=args.num_leaves,
            learning_rate=args.learning_rate,
            n_estimators=args.n_estimators,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=-1,
        )
        model.fit(
            X_train, y_train,
            eval_set=[(X_val, y_val)],
            eval_metric="quantile",
            callbacks=[lgb.early_stopping(stopping_rounds=100, verbose=False)],
        )
        tag = f"q{int(round(q * 100))}"
        model.booster_.save_model(str(out_dir / f"model_{tag}.txt"))
        preds = model.predict(X_val)
        val_preds[tag] = preds
        metrics["quantiles"][tag] = {
            "pinball": pinball_loss(y_val.to_numpy(), preds, q),
            "mae": float(np.mean(np.abs(y_val.to_numpy() - preds))),
            "best_iteration": int(model.best_iteration_),
        }

    # Check non-crossing coverage on validation set
    if {"q10", "q50", "q90"}.issubset(val_preds.keys()):
        stacked = np.sort(np.vstack([val_preds["q10"], val_preds["q50"], val_preds["q90"]]), axis=0)
        q10, q50, q90 = stacked[0], stacked[1], stacked[2]
        metrics["val_coverage_80"] = float(np.mean((y_val.to_numpy() >= q10) & (y_val.to_numpy() <= q90)))
        metrics["val_mae_q50"] = float(np.mean(np.abs(y_val.to_numpy() - q50)))

    (out_dir / "feature_columns.json").write_text(json.dumps(feature_cols, indent=2))
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))

if __name__ == "__main__":
    main()
```

---

## 8. AWS Implementation Details

All infrastructure runs in **`ap-south-1` (Mumbai)** with tag `project=clear-air-window`.

### AWS Services & Configuration

| Service | Job in This Project | Key Settings |
|---|---|---|
| **S3** | Raw/clean data, model files, forecast archive | One bucket (`clear-air-window-<yourname>`), prefixes `raw/`, `clean/`, `models/`, `forecasts/`; block public access; lifecycle moves `raw/` to IA after 60 days |
| **Lambda** | Ingestion, feature building, prediction, recommendation, API handlers, drift backfill | Python 3.11, 512–1,024 MB; **container image** for `predict` (LightGBM + pandas are large) |
| **EventBridge Scheduler** | Hourly, daily, and weekly triggers | UTC cron expressions (table below) |
| **DynamoDB** | Latest readings, forecasts, recommendations, station & ground metadata | On-demand capacity; TTL enabled on `readings`, `forecasts`, `recommendations` |
| **SageMaker AI** | Training jobs, experiment tracking, optional hosted endpoint | CPU instances only (e.g., `ml.m5.large`); no GPU needed |
| **API Gateway (HTTP API)** | Public read-only API for front end | Routes: `GET /forecast`, `GET /stations`, `GET /health`; CORS limited to Amplify domain; throttle **10 req/s** |
| **Amplify Hosting** | Front-end CI/CD & hosting from GitHub | Env var `VITE_API_URL` points to API Gateway invoke URL |
| **Step Functions** *(optional)* | Chains ingest → features → predict → recommend with retries | Standard workflow; exponential backoff on API errors |
| **SNS** *(optional)* | Email/SMS alert when tomorrow's best slot changes or air turns unsafe | One topic per team/captain |
| **SSM Parameter Store** | OpenAQ & FIRMS API keys | `SecureString`; Lambda role scoped to read only those two parameter ARNs |
| **CloudWatch** | Logs, alarms, custom metric `data_age_minutes` | Alarm if `data_age_minutes > 180` or any Lambda fails **2× in a row** |
| **IAM** | One execution role per Lambda with least privilege | No wildcard `*` resources; no long-lived access keys inside code |

### DynamoDB Tables

| Table | Partition Key | Sort Key | Main Attributes | TTL |
|---|---|---|---|---|
| `stations` | `station_id` | *(none)* | `name, lat, lon, sensor_id, city` | none |
| `grounds` | `ground_id` | *(none)* | `name, lat, lon, nearest_station_ids, distances_km` | none |
| `readings` | `station_id` | `ts_utc` | `pm25, source_ts_utc, ingested_at, quality_flag` | **45 days** |
| `forecasts` | `station_id` | `target_ts_utc` | `q10, q50, q90, horizon_h, issued_at, model_version` | **14 days** |
| `recommendations` | `ground_id` | `issued_at` | `ranked_slots, confidence, reason_text, model_version` | **14 days** |

### Lambda Functions

| Function | Trigger | Responsibility |
|---|---|---|
| `ingest_aq` | Scheduler, hourly `:10` | Read OpenAQ key from SSM, fetch each station's latest hourly PM2.5, apply quality filters, write `readings`, emit `data_age_minutes` to CloudWatch |
| `ingest_weather` | Scheduler, hourly `:12` | Call Open-Meteo Forecast + Air Quality (and daily NASA FIRMS), save raw snapshot under S3 `raw/` |
| `build_features` | Scheduler, hourly `:18` (or post-ingest) | Build one feature row per `(station, horizon)` from DynamoDB `readings` + S3 weather snapshot; write Parquet to S3 |
| `predict` | After `build_features` (or `:20`) | Load active model from S3 (cached across warm invocations), predict `q10, q50, q90` for 48h, write `forecasts` (DynamoDB + S3 archive) |
| `recommend` | After `predict` | Apply freshness weighting, slot scoring, verdicts, plain-language reasons; write `recommendations` |
| `api_forecast` | API Gateway | Read `recommendations`, `forecasts`, `stations` for requested ground & return JSON |
| `backfill_actuals` | Scheduler, daily `01:30 UTC` | Match yesterday's issued forecasts against arrived actuals; store error metrics for drift chart |

### Training on SageMaker

```python
import sagemaker
from sagemaker.sklearn.estimator import SKLearn

role = sagemaker.get_execution_role()  # or the ARN of your SageMaker execution role
est = SKLearn(
    entry_point="train.py",
    source_dir="src/training",  # contains train.py and requirements.txt (lightgbm, pandas, pyarrow)
    framework_version="1.2-1",  # verify exact available version string in ap-south-1 first!
    instance_type="ml.m5.large",
    instance_count=1,
    role=role,
    hyperparameters={
        "quantiles": "0.1,0.5,0.9",
        "num_leaves": 63,
        "learning_rate": 0.05,
    },
    output_path="s3://clear-air-window-<yourname>/models/",
)
est.fit({
    "train": "s3://clear-air-window-<yourname>/clean/train/",
    "val":   "s3://clear-air-window-<yourname>/clean/val/",
})
```

### Prediction Hosting Options

| Option | Cost Behaviour | When to Choose |
|---|---|---|
| **Lambda loading model from S3** *(recommended)* | Pay per invocation; \$0 when idle | Default choice — 48 hourly predictions for 6 stations is tiny |
| **SageMaker serverless endpoint** | Pay per request & compute time | If you want a hosted SageMaker endpoint without paying for idle hours |
| **SageMaker real-time endpoint** | Bills **every hour it exists** | Only briefly during a live demo — **delete immediately afterwards** |

### Scheduling (EventBridge Scheduler, UTC)

```text
ingest_aq         cron(10 * * * ? *)      # every hour at :10 UTC
ingest_weather    cron(12 * * * ? *)      # every hour at :12 UTC
build_features    cron(18 * * * ? *)      # every hour at :18 UTC
predict           cron(20 * * * ? *)      # every hour at :20 UTC
backfill_actuals  cron(30 1 * * ? *)      # daily at 01:30 UTC (07:00 IST)
retrain           cron(0 22 ? * SAT *)    # weekly Saturday 22:00 UTC (Sun 03:30 IST)
```

*(If timing between hourly Lambdas proves fragile, replace the separate hourly triggers with one schedule firing a Step Functions workflow that runs them strictly in order with retries.)*

### Security & Cost Control Checklist

- [ ] Never commit OpenAQ or FIRMS keys to Git — read from SSM Parameter Store at runtime.
- [ ] Keep S3 completely private; expose only API Gateway to the public.
- [ ] Throttle API Gateway (e.g., 10 req/s) to prevent runaway billing from shared links.
- [ ] Tag **every** resource with `project=clear-air-window` and review Billing weekly.
- [ ] Double-check current AWS Free Tier / Free plan service list before launching SageMaker jobs.
- [ ] Delete SageMaker endpoints and stop notebooks immediately after working sessions.
- [ ] Use AWS Pricing Calculator to verify expected training-minute costs before scaling up.

---

## 9. Decision Layer, API Contract & Front-End Design

### How a Recommendation Is Generated (6 Steps)

1. **Fuse stations into a ground forecast:** For each future hour and each quantile (`q10, q50, q90`), take the freshness- and distance-weighted average across nearby stations. *(Caveat to document in README: averaging quantiles across stations is an approximation.)*
2. **List candidate practice slots:** Every starting hour between **05:00 and 19:00 IST**, with user-selected session duration (**1, 2, or 3 hours**; default **2 hours**).
3. **Score each slot** (lower is better; uncertainty term penalizes wide/risky intervals):
   $$S_{\text{slot}} = \overline{q_{50}} + 0.5\,\big(\overline{q_{90}} - \overline{q_{50}}\big)$$
   *(Bars indicate averages over hours inside the slot; `0.5` is a starting value — tune on validation data.)*
4. **Assign a verdict** using the rules table below.
5. **Rank slots:** Return the best **3** slots for the selected ground, plus the best slot at each of the other grounds.
6. **Generate plain-language reason:** Rule-based templates comparing the largest differences between the best slot and the worst slot (wind speed, boundary layer height, fire count, time of day).

### Verdict Rules

> *Disclaimer required in app footer:* These thresholds are design choices for a practice planner, **not medical advice**, and sit on CPCB PM2.5 bands.

| Verdict | Rule on Slot (µg/m³) | Message Shown |
|---|---|---|
| **Go** | Average median $\le 60$ **AND** highest 90th percentile $\le 90$ | "Good to practise normally" |
| **Light session** | Average median $\le 120$, and not `Go` | "Keep it short and low-intensity; take breaks" |
| **Avoid** | Average median $> 120$ | "Move indoors or shift to another day" |

### Confidence & Edge Cases

| Situation | Required App Behaviour |
|---|---|
| Confidence `< 0.4` | Show **Low confidence** tag + plain reason (e.g., *"nearest reading is 5 hours old and 22 km away"*) |
| No reading for `> 6 hours` at all nearby stations | Show **stale-data banner** and fall back to **CAMS model forecast**, explicitly labelled as such |
| Every slot is `Avoid` | State plainly, highlight the least-bad slot, and suggest an indoor session |
| Model service fails | Serve the last good recommendation with its age — **never a blank page** |
| Two grounds tie within `5 µg/m³` | Show both and prefer the one with higher confidence |

### Stretch SNS Alert

- Daily at **21:00 IST**, send an SNS email to the captain with tomorrow's best slot.
- Send a second alert **only** if the verdict for the planned slot flips between `Go` and `Avoid`.

### API Response Shape (`GET /forecast?ground=A&hours=2`)

```json
{
  "ground_id": "A",
  "issued_at": "2026-12-19T10:20:00Z",
  "model_version": "2026-12-14",
  "best_slot": {
    "start": "2026-12-20T16:00:00+05:30",
    "end": "2026-12-20T18:00:00+05:30",
    "verdict": "Go",
    "pm25": {"q10": 48, "q50": 62, "q90": 84},
    "confidence": 0.82,
    "reason": "Wind picks up after 3 PM and the mixing layer deepens, so smog thins out."
  },
  "other_slots": [],
  "hourly": [
    {"ts": "2026-12-19T12:00:00+05:30", "q10": 95, "q50": 130, "q90": 172}
  ],
  "stations": [
    {"station_id": "S1", "distance_km": 2.1, "age_minutes": 18, "weight": 0.93}
  ]
}
```
*(Placeholder numbers illustrating schema only.)*

### Screen Design (Mobile-First, Top to Bottom)

| Zone | Content | Behaviour |
|---|---|---|
| **Header** | App name, last updated time (e.g., *"updated 12 min ago"*), **English / Hindi** toggle | Times always displayed in **IST** |
| **Controls** | Ground picker; session length (`1, 2, 3 hours`); day (`today, tomorrow`) | Re-requests API; persists last selection in `localStorage` |
| **Best window card** | Time range, verdict colour **and** word, expected PM2.5 range, confidence tag | Large typography; first visual focal point |
| **48-hour chart** | Median line (`q50`) + shaded `q10–q90` band + best slot highlighted + CPCB band colours behind | Tap any point to inspect values |
| **Station list** | Nearby stations with distance, reading age, and fusion weight | Sorted by weight; stale stations greyed out |
| **Why drawer** | Plain-language reasons, model version, baseline comparison (*"better than yesterday's air by X µg/m³ on average"*) | Collapsed by default |
| **Footer** | Data credits (OpenAQ & providers, Open-Meteo, CAMS, NASA FIRMS), health & design-choice disclaimer, GitHub repo link | Attribution required by licenses |

- **Accessibility & UX rules:** Colour + word for colour-blind users; contrast `>= 4.5:1`; tap targets `>= 44 px`; explain jargon once (`"fine particles (PM2.5)"`, then `"PM2.5"`).
- **Mandatory UI states:** Loading skeleton, stale-data banner, error with retry button, empty state (no stations found).

---

## 10. Risks, Fallbacks & Edge Cases

| Risk | Why It Matters | Planned Response |
|---|---|---|
| Too few stations with clean data | Poor coverage weakens forecasts | Filter by ≥70% coverage in Phase 1; widen to all Delhi-NCR; fall back to labelled CAMS |
| OpenAQ rate limit | 60/min & 2,000/hr; repeated overuse risks temp/permanent ban | 1 call/sensor/hour, cache responses, backoff on HTTP 429, pull history from S3 not API |
| Live readings are provisional | Sensor spikes/faults corrupt inputs | Apply strict quality filters (`quality.py`) before storage |
| Model loses to persistence at 1–6h | Latest value dominates short horizons | Claim wins honestly **only** where proven (12–48h) and show full table |
| Data leakage | Inflated offline scores that fail live | Follow all 6 leakage guardrails + automated unit test |
| Reads as "just another AQI dashboard" | Past winners already covered generic air apps | Lead pitch with **decision**, **uncertainty range**, and **freshness trust score** |
| AWS Free plan expires | 6-month limit / credits exhausted -> suspension (90d retention) | Keep all code in GitHub & export artifacts; upgrade only if continuing |
| Surprise AWS bill | Always-on endpoints bill hourly | Budget alerts (\$5/\$20), serverless Lambda predict path, delete endpoints post-demo |
| Open-Meteo non-commercial limit | Free tier capped at 10,000 calls/day, non-commercial only | Fine for hackathon; cache; upgrade/self-host before any commercial use |

---

## 11. Testing Plan & Failure Drills

| Layer | Tests to Implement (`tests/`) |
|---|---|
| **Data filters** | Unit tests confirming removal of negatives, `>= 999`, zero runs `> 3h`, stuck identical runs `>= 6h` |
| **Features** | Automated leakage test verifying **no feature at time `t` changes when future rows (`> t`) are altered**; test that train and inference feature lists match in exact name and order |
| **Freshness weights** | Fresh nearby station → weight near `1`; old distant station → weight near `0`; weights always `>= 0` |
| **Model** | Full backtest on final held-out winter; beat/compare baselines; verify ~80% interval coverage |
| **Pipeline** | Run full hourly chain in a staging stack; verify rows land in all 5 DynamoDB tables with valid UTC timestamps and TTLs |
| **Failure drills** | Remove API key, mock empty response, mock HTTP 429 → confirm UI serves last good result with stale/fallback banner |
| **Front end** | Phone-width layout check (`375 px`), slow network throttling, live test with a first-time user |

---

## 12. Demo Script, Pitch, Resume Bullets & Submission Checklist

### Demo Script (~3 minutes)

1. **0:00 — The moment:** *"It is 5:30 AM in Sonipat and the captain must decide whether to hold practice at 6."*
2. **0:25 — The app:** Pick a ground; show the best window card and 48-hour uncertainty range chart.
3. **1:00 — Why:** Expand the reason drawer: wind picks up and the mixing layer deepens in the afternoon.
4. **1:20 — Trust:** Switch to a ground with only an old, distant reading; confidence drops to **Low** and the app explains why.
5. **1:50 — Behind the scenes:** Show architecture diagram and AWS services (hourly EventBridge schedule + SageMaker training job).
6. **2:20 — Proof:** Show final results table comparing against persistence and CAMS at 12, 24, and 48 hours + 80% interval coverage.
7. **2:45 — Close:** Next steps — more cities, SNS/SMS alerts, school-sports mode.

### Pitch

- **One-liner:** *Clear Air Window forecasts smog 48 hours ahead at nearby stations, shows how far to trust each reading, and tells a cricket captain the safest hour to practise.*
- **30-second pitch:** *Every winter morning a captain in Delhi-NCR guesses whether the air is safe. Apps show one old reading from a station that may be kilometres away. We trained a model on AWS that forecasts PM2.5 for 48 hours with a likely range, weights each station by how fresh and how close it is, and turns that into one recommendation: Go, Light session or Avoid, with a reason in plain words.*

### Resume Bullets *(fill in ONLY measured numbers!)*

- Built an end-to-end PM2.5 forecasting system on AWS (SageMaker, Lambda, EventBridge, DynamoDB, API Gateway, Amplify) producing hourly 48-hour forecasts for `[N]` stations in Delhi-NCR.
- Reduced 24-hour forecast MAE by `[X]%` versus a persistence baseline and `[Y]%` versus the CAMS model forecast, using weather, fire-hotspot and neighbouring-station features.
- Designed a freshness and distance weighting scheme to handle stale and missing sensor data, and delivered calibrated 10th–90th percentile intervals (`[Z]%` coverage).
- Automated hourly ingestion, weekly retraining and a live drift view that compares forecasts with observed values.

### Submission Checklist

- [ ] Public GitHub repository with `README.md`, architecture diagram, and setup steps
- [ ] Live AWS Amplify link working smoothly on a phone
- [ ] 2- to 3-minute demo video
- [ ] Complete list of AWS services & AWS open-source tools used (SageMaker, Lambda, EventBridge, DynamoDB, S3, API Gateway, Amplify, AutoGluon)
- [ ] Results table with baselines, all model scores, and feature ablation
- [ ] Data credits in the app footer (OpenAQ & providers, Open-Meteo, CAMS, NASA FIRMS)
- [ ] Health disclaimer & statement that thresholds are design choices
- [ ] Endpoints and unused cost-incurring resources deleted/stopped after judging

---

## 13. Important Gotchas & Verification Notes

Catch these early before writing code:

1. **Timezone consistency:** The PDF's example curl commands use `timezone=Asia/Kolkata`, but the cleaning rule requires **UTC storage**. Use `timezone=UTC` in ingestion scripts and convert to `IST (UTC+05:30)` only at display/API formatting time.
2. **Quantile crossing:** Independently trained LightGBM quantile models can occasionally output `q10 > q50` or `q50 > q90` on extreme rows. Always sort/clamp `[q10, q50, q90]` ascending at inference before writing to DynamoDB or scoring slots.
3. **OpenAQ `parameters_id`:** Verify `parameters_id=2` really maps to `pm25` via `GET /v3/parameters` before running discovery.
4. **OpenAQ archive 72h gap:** Remember `s3://openaq-data-archive` lags 3 days; always stitch the last 3 days from API v3 `sensors/{id}/hours`.
5. **ERA5 vs Historical Forecast API:** Historical Weather (`archive-api`) has ~5-day lag and is reanalysis (too accurate!). Always use `historical-forecast-api` for target-time (`t+h`) weather features during training.
6. **NASA FIRMS source switch:** Use `_SP` (Standard Processing) for historical backfill windows older than NRT retention, and `_NRT` (`VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT`) for live daily pulls.
7. **SageMaker `framework_version`:** Confirm `"1.2-1"` is supported in `ap-south-1` before running `est.fit(...)`; adjust to the latest supported scikit-learn CPU image version in your region if needed.
8. **API `best_slot` example sanity:** The sample JSON on page 21 shows `"q50": 62` with `"verdict": "Go"` as an illustrative placeholder. Your actual `recommend.py` must strictly enforce `avg(q50) <= 60` and `max(q90) <= 90` for `Go`.
9. **Free Tier "advanced features":** Complete the console credit activities *before* turning on advanced features, otherwise you lose eligibility for the extra \$100 credits.
10. **Honest caveats to mention in `README.md`:** (a) CPCB bands are 24-hour averages applied hourly as an approximation; (b) averaging quantiles across stations during fusion is an approximation; (c) live CPCB-sourced readings are provisional/uncensored.

---

## 14. Reference Sources

*(Checked 19 December 2026 in the source PDF)*

1. OpenAQ: About Open Data on AWS
2. OpenAQ: Rate limits
3. OpenAQ: API reference
4. OpenAQ: Querying with Athena
5. Open-Meteo: Historical Weather API (`https://archive-api.open-meteo.com/v1/archive`)
6. Open-Meteo: Weather Forecast API (`https://api.open-meteo.com/v1/forecast`)
7. Open-Meteo: Air Quality API (`https://air-quality-api.open-meteo.com/v1/air-quality`)
8. Open-Meteo: Historical Forecast API (`https://historical-forecast-api.open-meteo.com/v1/forecast`)
9. NASA FIRMS: Area CSV API (`https://firms.modaps.eosdis.nasa.gov/api/area/csv/...`)
10. AWS Free Tier FAQs
11. AWS: Services in the Free plan
12. CEEW: *Democratising air quality data* (2021)
13. DataMeet thread on CPCB data cleaning
14. `data.gov.in`: CPCB real-time air quality listing
