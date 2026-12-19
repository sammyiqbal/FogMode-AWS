# EventBridge Scheduler Crons (All UTC)

| Job | Cron Expression (UTC) | IST Equivalent | Purpose |
|---|---|---|---|
| `ingest_aq` | `cron(10 * * * ? *)` | Every hour at `:40` IST | Pull OpenAQ latest hourly PM2.5, apply quality filters, write DynamoDB `readings`, emit `data_age_minutes` |
| `ingest_weather` | `cron(12 * * * ? *)` | Every hour at `:42` IST | Pull Open-Meteo Forecast + CAMS Air Quality (+ daily NASA FIRMS), archive snapshot to S3 `raw/` |
| `build_features` | `cron(18 * * * ? *)` | Every hour at `:48` IST | Build live `(station, horizon)` feature Parquet from DynamoDB + S3 weather snapshot |
| `predict` | `cron(20 * * * ? *)` | Every hour at `:50` IST | Load active LightGBM model from S3, predict `q10/q50/q90` for 48h, write `forecasts` |
| `backfill_actuals` | `cron(30 1 * * ? *)` | Daily `07:00` IST | Join yesterday's forecasts with actual readings for drift chart |
| `retrain` | `cron(0 22 ? * SAT *)` | Sun `03:30` IST | Launch SageMaker CPU training job; flip `models/current.json` only if val error improves |
