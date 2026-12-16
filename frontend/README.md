# Frontend: YT Trend Forecaster Dashboard

React 19 + Vite + React Router + Recharts + Axios. The structure follows the "Kiến trúc frontend" section of the root README.

## Running in development

```bash
cd frontend
npm install
cp .env.example .env.local   # optional
npm run dev                  # http://localhost:5173
```

The Vite dev server proxies every `/api/*` request to Django (`VITE_PROXY_TARGET`, default `http://localhost:8000`), so you don't need to configure CORS when developing.
For a separate production build, set `VITE_API_BASE_URL` to the Backend's root URL, then run `npm run build`.

## Pages

| Route | Description | Backend API |
|---|---|---|
| `/login`, `/register` | JWT login and registration | `/api/v1/auth/login/`, `/register/` |
| `/reports` | Report list (create, delete) | `/api/v1/reports/list/` |
| `/reports/:id` | Run a 14-day forecast, poll status, forecast chart, weekly seasonality, trend slope | `/research/`, `/items/{id}/status/`, `/items/{id}/series/`, `/topics/` |
| `/comparison` | Compare LightGBM, N-BEATSx and TFT using Notebook 07 results, charts, metrics and CSV export | Exported Notebook 07 data |
| `/topics` | Gold topic catalog (CATEGORY/TAG) | `/api/v1/reports/topics/` |
| `/advisor` | Level 2: channel analysis, niche suggestions, history | `/api/v1/advisor/*` |
| `/profile` | Personal details and quota | `/api/v1/auth/profile/` |

## Notes

- The forecast is asynchronous (HTTP 202). The page polls `/status/` at the interval the Backend suggests (1s → 2s → 4s).
  To get past `PENDING`, Redis and a Celery worker must both be running (`celery -A core worker -Q inference`),
  or set `EXECUTION_ASYNC_MODE=false` so the Backend runs the job synchronously.
- Three models run **independently** (no blending), so their results can be compared side by side. Each one caps the horizon at 14 days.

  | Model | Notebook | How it forecasts | Form rules (also enforced by the Backend) |
  |---|---|---|---|
  | `LGBM_14DAY` | 02 | Day by day (recursive) | ≥ 30 days of history; gap after the topic's last data point ≤ 60 days |
  | `NBEATSX_14DAY` | 05 | All 14 days in one run, starting the day after the last Gold date | ≥ 140 days of history with ≥ 90% coverage; the topic must have data on the day before the start; no forecasting across a gap (you can only pick a sub-window inside those 14 days) |
  | `TFT_14DAY` | 06 | Same as N-BEATSx | Same as N-BEATSx |

  - For N-BEATSx and TFT the band is a real P10–P90 quantile range.
  - The footnote shows WAPE on the 5 rolling windows shared by notebooks 05 and 06, next to the LastValue baseline over the same windows.
  - Target dates inside the training period are flagged as in-sample.
- N-BEATSx/TFT weights are not in Git. To load them into the Backend from the notebook ZIPs:

  ```bash
  pip install --extra-index-url https://download.pytorch.org/whl/cpu -r backend/requirements-ml.txt
  python manage.py publish_deep_models --nbeatsx NF_NBEATSx_xxx.zip --tft TFT_14d_xxx.zip [--push]
  ```

  - `--push` uploads the files to `HF_MODEL_REPO` and needs an `HF_TOKEN` with write access. Once pushed, other machines download them automatically.
  - With Docker, run the command inside the `worker` container, mounting the ZIP folder.
- Seasonality and slope charts are computed in the browser (`src/utils/chartDataTransformer.js`) from the actual historical points returned by `/series/`.
