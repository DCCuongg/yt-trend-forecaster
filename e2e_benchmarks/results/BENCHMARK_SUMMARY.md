# Báo Cáo Benchmark Hệ Thống `yt-trend-forecaster` (Live Docker)

- **Thời điểm chạy (UTC):** `2026-12-16T11:45:40.116785+00:00`
- **Server đích:** `http://127.0.0.1:8000`
- **Khoảng dữ liệu Gold:** `2024-10-12 -> 2026-10-19`
- **Cửa sổ đánh giá thực tế (14 ngày cuối):** `2026-10-06 -> 2026-10-19 (14 days)`
- **Chủ đề đánh giá:** `Entertainment, Music`

---

## 1. Độ Trễ Các Nhóm REST API (`/api/v1/...`)

| Endpoint | HTTP | Mẫu | Min (ms) | Median (ms) | P95 (ms) | Max (ms) | Payload TB (B) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `GET /api/v1/health/` | 200 | 10 | 23.48 | **30.91** | 87.33 | 87.33 | 0 |
| `POST /api/v1/auth/register/` | 201 | 1 | 940.45 | **940.45** | 940.45 | 940.45 | 132 |
| `POST /api/v1/auth/login/` | 200 | 1 | 679.56 | **679.56** | 679.56 | 679.56 | 489 |
| `GET /api/v1/auth/profile/` | 200 | 10 | 23.97 | **31.22** | 76.88 | 76.88 | 210 |
| `PATCH /api/v1/auth/profile/` | 200 | 1 | 39.08 | **39.08** | 39.08 | 39.08 | 217 |
| `POST /api/v1/auth/refresh/` | 200 | 1 | 87.83 | **87.83** | 87.83 | 87.83 | 489 |
| `GET /api/v1/reports/topics/` | 200 | 10 | 22.03 | **30.15** | 181.66 | 181.66 | 22382 |
| `GET /api/v1/reports/topics/?search=game` | 200 | 10 | 19.53 | **22.21** | 29.78 | 29.78 | 780 |
| `POST /api/v1/reports/list/` | 201 | 1 | 102.94 | **102.94** | 102.94 | 102.94 | 287 |
| `PATCH /api/v1/reports/list/{id}/` | 200 | 1 | 61.8 | **61.8** | 61.8 | 61.8 | 257 |
| `POST /api/v1/reports/research/ (Async 202 Dispatch)` | 202 | 12 | 43.83 | **85.61** | 1280.18 | 1280.18 | 301 |
| `GET /api/v1/reports/research/{id}/` | 200 | 6 | 27.72 | **43.02** | 68.31 | 68.31 | 10797 |
| `GET /api/v1/reports/items/{id}/series/` | 200 | 6 | 25.06 | **27.64** | 58.8 | 58.8 | 6852 |
| `GET /api/v1/reports/items/{id}/status/ (Redis)` | 200 | 47 | 29.88 | **38.85** | 60.11 | 77.52 | 292 |
| `GET /api/v1/reports/list/` | 200 | 10 | 30.24 | **32.46** | 93.89 | 93.89 | 309 |
| `GET /api/v1/reports/list/{id}/` | 200 | 10 | 35.41 | **50.52** | 74.71 | 74.71 | 21594 |
| `POST /api/v1/advisor/niche-recommend/` | 200 | 5 | 29.24 | **36.45** | 487.38 | 487.38 | 1548 |
| `POST /api/v1/advisor/analyze-channel/ (Cold)` | 200 | 1 | 95.85 | **95.85** | 95.85 | 95.85 | 4159 |
| `POST /api/v1/advisor/analyze-channel/ (Cached)` | 200 | 1 | 27.59 | **27.59** | 27.59 | 27.59 | 4157 |
| `GET /api/v1/advisor/history/` | 200 | 1 | 31.03 | **31.03** | 31.03 | 31.03 | 617 |
| `DELETE /api/v1/reports/list/{id}/` | 204 | 1 | 44.85 | **44.85** | 44.85 | 44.85 | 0 |
| `POST /api/v1/auth/logout/` | 205 | 1 | 34.77 | **34.77** | 34.77 | 34.77 | 40 |

---

## 2. Kiểm Chứng Tối Ưu Hóa: Warm-up vs Redis Cache

| Kịch bản | Warm-up Worker (ms) | Cached Worker (ms) | Tăng tốc Worker | Warm-up E2E (ms) | Cached E2E (ms) | Cache Hit |
|---|---:|---:|---:|---:|---:|:---:|
| L1 Forecast (LGBM_14DAY | Entertainment) | 755.0 | **13.0** | **58.08x** | 2356.58 | 296.71 | PASS |
| L1 Forecast (NBEATSX_14DAY | Entertainment) | 1882.0 | **1.0** | **1882.0x** | 3386.81 | 327.33 | PASS |
| L1 Forecast (TFT_14DAY | Entertainment) | 602.0 | **1.0** | **602.0x** | 996.16 | 318.53 | PASS |
| L1 Forecast (LGBM_14DAY | Music) | 47.0 | **1.0** | **47.0x** | 309.22 | 270.52 | PASS |
| L1 Forecast (NBEATSX_14DAY | Music) | 200.0 | **1.0** | **200.0x** | 566.3 | 312.92 | PASS |
| L1 Forecast (TFT_14DAY | Music) | 79.0 | **1.0** | **79.0x** | 304.4 | 372.93 | PASS |
| L2 Channel Advisor (@MrBeast) | 95.85 | **27.59** | **3.47x** | 95.85 | 27.59 | PASS |

### Các cơ chế tối ưu kiến trúc đã kiểm chứng
- **Redis Ephemeral Status Polling (Bài toán 7):** Median = `38.85 ms` (P95 = `60.11 ms`), Redis hits = `47/47`, Backoff headers = `['0', '1000', '2000', '4000']`.
- **Payload Splitting & Lazy Series Hydration (Bài toán 4 & 9):** `GET /reports/list/` trung bình `309 B` so với `GET /reports/list/{id}/` `21594 B` (tiết kiệm **98.57%** băng thông). Trạng thái nhúng chuỗi từng item: `[True, False, False, False, False, False, False, False, False, False, False, False]`.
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

---

## 4. Biểu Đồ Trực Quan Hóa Dự Báo vs. Thực Tế

- `Entertainment_LGBM_14DAY_14d.png`: `charts/Entertainment_LGBM_14DAY_14d.png`
- `Entertainment_NBEATSX_14DAY_14d.png`: `charts/Entertainment_NBEATSX_14DAY_14d.png`
- `Entertainment_TFT_14DAY_14d.png`: `charts/Entertainment_TFT_14DAY_14d.png`
- `Music_LGBM_14DAY_14d.png`: `charts/Music_LGBM_14DAY_14d.png`
- `Music_NBEATSX_14DAY_14d.png`: `charts/Music_NBEATSX_14DAY_14d.png`
- `Music_TFT_14DAY_14d.png`: `charts/Music_TFT_14DAY_14d.png`
- `Entertainment_all_models_comparison.png`: `charts/Entertainment_all_models_comparison.png`
- `Music_all_models_comparison.png`: `charts/Music_all_models_comparison.png`
