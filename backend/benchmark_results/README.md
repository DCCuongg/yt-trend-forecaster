# Model benchmark

Input: `Gaming`, forecast start `2026-10-20`, horizon 14 days. Each model ran one warmup followed by three timed in-process forecasts. Latencies below are the median of the three warm runs; warmup includes lazy model/library initialization.

| Model | Status | Median inference (ms) | First call / warmup (ms) | Saved evaluation metric |
|---|---:|---:|---:|---|
| LightGBM | Success | 124.434 | 129.880 | MAPE 17.09% |
| N-BEATSx | Success | 196.955 | 7424.684 | WAPE 15.478% |
| TFT | Success | 75.534 | 593.901 | WAPE 15.605% |

The saved LightGBM metric is MAPE, while N-BEATSx and TFT report WAPE from `rolling_5x14d_common`. These accuracy values use different metrics/protocols and should not be ranked directly. The latency figures are inference measurements on this Docker runtime, not training times or a hardware-independent performance claim.

Full per-run results: [`model_benchmark.csv`](model_benchmark.csv) and [`model_benchmark.json`](model_benchmark.json).

Run again inside the worker container:

```powershell
docker compose exec worker python manage.py benchmark_models --topic Gaming --target-date 2026-10-20 --horizon 14 --runs 3 --output-dir /app/benchmark_results
```
