# Clear Air Window — PM2.5 Forecasting on AWS

Forecasts hourly fine particles (PM2.5) for the next **48 hours** at nearby monitoring stations in Delhi-NCR (starting around Sonipat, Haryana) with **10th–50th–90th percentile uncertainty ranges**, **station freshness & distance weighting**, and a clear **Go / Light session / Avoid** practice recommendation for campus cricket teams.

## Status

See [plan.md](plan.md) for the complete 9-phase execution plan.

- **Phase 0** — Accounts, tools, repository scaffold *(in progress)*
- **Phase 1** — Region & station selection *(pending OpenAQ API key)*
- **Phase 2** — Historical backfill into S3 *(pending AWS credentials + keys)*
- **Phase 3–9** — Pending

## Architecture

Three loops around one shared data store (**S3** for history & models, **DynamoDB** for the recent window):
1. **Hourly loop** — EventBridge Scheduler → `ingest_aq` / `ingest_weather` → `build_features` → `predict` → `recommend` → API Gateway → Amplify web app.
2. **Weekly loop** — SageMaker AI CPU training job (`ml.m5.large`) retrains quantile LightGBM models and promotes only if validation error improves.
3. **Daily loop** — `backfill_actuals` compares yesterday's forecasts against observed readings for drift monitoring.

## AWS Services Used

Amazon S3, AWS Lambda, Amazon EventBridge Scheduler, Amazon DynamoDB, Amazon SageMaker AI, Amazon API Gateway (HTTP API), AWS Amplify Hosting, AWS Systems Manager Parameter Store, Amazon CloudWatch, AWS IAM (plus optional Step Functions & SNS), and AutoGluon-TimeSeries (AWS open-source).

## Important Caveats

- **Not medical advice:** Practice verdicts (`Go`, `Light session`, `Avoid`) are design choices sitting on CPCB PM2.5 bands.
- **Hourly band approximation:** CPCB AQI bands are officially defined for 24-hour averages; using them hour by hour is an approximation.
- **Quantile averaging approximation:** Averaging station quantiles to produce a ground forecast is an approximation.
- **Provisional live feeds:** Live CPCB-sourced readings via OpenAQ are uncensored and treated as provisional after automated quality filtering.

## Data Credits

- **OpenAQ** and its contributing data providers (station PM2.5 history & live readings)
- **Open-Meteo** (Historical Weather, Historical Forecast, Forecast — CC BY 4.0)
- **CAMS / Open-Meteo Air Quality** (global PM2.5 baseline & feature)
- **NASA FIRMS** (VIIRS satellite fire hotspots)
