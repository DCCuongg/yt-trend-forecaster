# Báo Cáo Benchmark Hệ Thống `yt-trend-forecaster` (Live Docker)

- **Thời điểm chạy (UTC):** `2026-12-16T09:16:24.917279+00:00`
- **Server đích:** `http://127.0.0.1:8000`
- **Khoảng dữ liệu Gold:** `2024-10-12 -> 2026-10-19`
- **Cửa sổ đánh giá thực tế (14 ngày cuối):** `2026-10-06 -> 2026-10-19 (14 days)`
- **Chủ đề đánh giá:** `Entertainment, Music`

---

## 1. Độ Trễ Các Nhóm REST API (`/api/v1/...`)

| Endpoint | HTTP | Mẫu | Min (ms) | Median (ms) | P95 (ms) | Max (ms) | Payload TB (B) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `GET /api/v1/health/` | 200 | 10 | 20.77 | **23.64** | 41.53 | 41.53 | 0 |
| `POST /api/v1/auth/register/` | 201 | 1 | 497.02 | **497.02** | 497.02 | 497.02 | 132 |
| `POST /api/v1/auth/login/` | 200 | 1 | 479.23 | **479.23** | 479.23 | 479.23 | 489 |
| `GET /api/v1/auth/profile/` | 200 | 10 | 19.79 | **21.89** | 33.72 | 33.72 | 210 |
| `PATCH /api/v1/auth/profile/` | 200 | 1 | 30.01 | **30.01** | 30.01 | 30.01 | 217 |
| `POST /api/v1/auth/refresh/` | 200 | 1 | 68.63 | **68.63** | 68.63 | 68.63 | 489 |
| `GET /api/v1/reports/topics/` | 200 | 10 | 20.52 | **24.65** | 29.71 | 29.71 | 22382 |
| `GET /api/v1/reports/topics/?search=game` | 200 | 10 | 19.49 | **22.12** | 34.06 | 34.06 | 780 |
| `POST /api/v1/reports/list/` | 201 | 1 | 40.42 | **40.42** | 40.42 | 40.42 | 287 |
| `PATCH /api/v1/reports/list/{id}/` | 200 | 1 | 37.44 | **37.44** | 37.44 | 37.44 | 257 |
| `POST /api/v1/reports/research/ (Async 202 Dispatch)` | 202 | 12 | 46.95 | **92.63** | 373.42 | 373.42 | 301 |
| `GET /api/v1/reports/research/{id}/` | 200 | 6 | 26.13 | **35.29** | 41.84 | 41.84 | 10797 |
| `GET /api/v1/reports/items/{id}/series/` | 200 | 6 | 24.37 | **26.75** | 52.26 | 52.26 | 6852 |
| `GET /api/v1/reports/items/{id}/status/ (Redis)` | 200 | 24 | 28.49 | **38.21** | 85.06 | 99.59 | 286 |
| `GET /api/v1/reports/list/` | 200 | 10 | 30.03 | **35.47** | 75.93 | 75.93 | 309 |
| `GET /api/v1/reports/list/{id}/` | 200 | 10 | 35.22 | **42.24** | 86.05 | 86.05 | 21591 |
| `POST /api/v1/advisor/niche-recommend/` | 200 | 5 | 30.42 | **37.85** | 56.46 | 56.46 | 1547 |
| `POST /api/v1/advisor/analyze-channel/ (Cold)` | 200 | 1 | 48.79 | **48.79** | 48.79 | 48.79 | 4159 |
| `POST /api/v1/advisor/analyze-channel/ (Cached)` | 200 | 1 | 27.42 | **27.42** | 27.42 | 27.42 | 4157 |
| `GET /api/v1/advisor/history/` | 200 | 1 | 25.45 | **25.45** | 25.45 | 25.45 | 617 |
| `DELETE /api/v1/reports/list/{id}/` | 204 | 1 | 52.36 | **52.36** | 52.36 | 52.36 | 0 |
| `POST /api/v1/auth/logout/` | 205 | 1 | 52.43 | **52.43** | 52.43 | 52.43 | 40 |

---

## 2. Kiểm Chứng Tối Ưu Hóa: Warm-up vs Redis Cache

| Kịch bản | Warm-up Worker (ms) | Cached Worker (ms) | Tăng tốc Worker | Warm-up E2E (ms) | Cached E2E (ms) | Cache Hit |
|---|---:|---:|---:|---:|---:|:---:|
| L1 Forecast (LGBM_14DAY | Entertainment) | 77.0 | **1.0** | **77.0x** | 361.01 | 300.63 | PASS |
| L1 Forecast (NBEATSX_14DAY | Entertainment) | 219.0 | **1.0** | **219.0x** | 831.43 | 349.09 | PASS |
| L1 Forecast (TFT_14DAY | Entertainment) | 97.0 | **1.0** | **97.0x** | 470.18 | 367.95 | PASS |
| L1 Forecast (LGBM_14DAY | Music) | 34.0 | **1.0** | **34.0x** | 338.25 | 115.88 | PASS |
| L1 Forecast (NBEATSX_14DAY | Music) | 165.0 | **1.0** | **165.0x** | 285.24 | 369.5 | PASS |
| L1 Forecast (TFT_14DAY | Music) | 107.0 | **1.0** | **107.0x** | 313.53 | 334.28 | PASS |
| L2 Channel Advisor (@MrBeast) | 48.79 | **27.42** | **1.78x** | 48.79 | 27.42 | PASS |

### Các cơ chế tối ưu kiến trúc đã kiểm chứng
- **Redis Ephemeral Status Polling (Bài toán 7):** Median = `38.21 ms` (P95 = `85.06 ms`), Redis hits = `24/24`, Backoff headers = `['0', '1000', '2000']`.
- **Payload Splitting & Lazy Series Hydration (Bài toán 4 & 9):** `GET /reports/list/` trung bình `309 B` so với `GET /reports/list/{id}/` `21591 B` (tiết kiệm **98.57%** băng thông). Trạng thái nhúng chuỗi từng item: `[True, False, False, False, False, False, False, False, False, False, False, False]`.
- **Role-Based RAM Isolation (Bài toán 6):** Container `web` có `ml_model_loaded=False`, `indexed_topics_count=116` -> **ĐẠT**.
- **Atomic Quota Reservation (Bài toán 2):** Gửi đồng thời `6` request -> chấp nhận `6`, trừ đúng `6` lượt quota (`before=88`, `after=82`) -> **ĐẠT**.

---

## 3. So Sánh Kết Quả Dự Báo Của 3 Models Với Thực Tế (14 Ngày Cuối)

| Chủ đề | Model | Trạng thái | Tổng Views Thực Tế | Tổng Views Dự Báo | Sai Lệch Tổng (%) | MAE | RMSE | MAPE (%) | WAPE (%) | Lệch Đỉnh (Ngày) | Phủ P10–P90 (%) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Entertainment** | `LGBM_14DAY` | SUCCESS | 9,426,016,196 | 9,166,559,798 | -2.75% | 30,892,506 | 36,815,310 | 4.53% | **4.59%** | 13 | 100.0% |
| **Entertainment** | `NBEATSX_14DAY` | SUCCESS | 9,426,016,196 | 9,801,123,008 | +3.98% | 38,872,635 | 46,736,876 | 5.93% | **5.77%** | 0 | 100.0% |
| **Entertainment** | `TFT_14DAY` | SUCCESS | 9,426,016,196 | 8,701,485,184 | -7.69% | 53,204,236 | 59,237,218 | 7.75% | **7.90%** | 12 | 78.57% |
| **Music** | `LGBM_14DAY` | SUCCESS | 38,863,491,556 | 40,727,918,639 | +4.80% | 141,095,613 | 158,255,795 | 5.16% | **5.08%** | 5 | 100.0% |
| **Music** | `NBEATSX_14DAY` | SUCCESS | 38,863,491,556 | 37,435,627,520 | -3.67% | 109,254,958 | 132,414,459 | 3.89% | **3.94%** | 1 | 100.0% |
| **Music** | `TFT_14DAY` | SUCCESS | 38,863,491,556 | 37,772,391,424 | -2.81% | 89,225,075 | 107,987,731 | 3.16% | **3.21%** | 2 | 100.0% |
