# Feature-Group Ablation Study (`v1.0.0` Baseline, Held-Out Test Winter)

Positive `Δ MAE @ 24h` means removing that feature group **hurt** accuracy (larger error).  
*Note:* Removing brittle absolute weather levels slightly improved MAE (`−1.48 µg/m³`) across spring validation → winter test, directly motivating the shift-invariant feature set in **`v1.3.0`** (see [full_metrics.md](full_metrics.md)).

| Variant | # Features | MAE @ 6h | MAE @ 12h | MAE @ 24h | MAE @ 48h | Δ MAE @ 24h | 80% Cov @ 24h |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Full model** | 71 | 42.29 | 43.65 | 45.58 | 48.33 | +0.00 | 61.5% |
| **No weather** | 45 | 41.06 | 42.52 | 44.10 | 46.85 | -1.48 | 69.1% |
| **No fires** | 65 | 45.35 | 46.72 | 48.17 | 51.26 | +2.59 | 55.7% |
| **No neighbours** | 67 | 46.34 | 47.60 | 49.42 | 51.95 | +3.84 | 61.7% |
| **No CAMS** | 70 | 45.68 | 47.01 | 49.01 | 52.27 | +3.43 | 63.2% |
| **No freshness/quality** | 68 | 45.94 | 47.12 | 48.71 | 50.98 | +3.13 | 61.0% |
