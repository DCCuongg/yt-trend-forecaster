# Hướng Dẫn Chạy E2E Live Docker Benchmark (`yt-trend-forecaster`)

Thư mục `e2e_benchmarks/` chứa kịch bản kiểm thử hiệu năng và đánh giá độ chính xác thực tế (`e2e_live_docker_benchmark_script.py`) dành cho hệ thống Backend khi đang vận hành đầy đủ trên **Docker Compose** (`db`, `redis`, `backend`, `worker`).

---

## 1. Mục tiêu các bài kiểm thử

1. **Đo tốc độ phản hồi (Latency) toàn bộ các nhóm REST API (`/api/v1/...`)**:
   - Thống kê `min`, `median`, `mean`, `p95`, `max` (đơn vị `ms`) và kích thước phản hồi trung bình (`bytes`) cho các nhóm endpoint: System Health, Accounts & JWT Auth, Reports L1 (CRUD, Topics O(1) RAM Index, Async 202 Dispatch, Redis Status Polling, Series Stitching), và Channel Advisor L2.
2. **Kiểm chứng hiệu quả các cơ chế tối ưu Backend**:
   - **Cold / Warm-up vs Distributed Redis Cache Hit**: So sánh thời gian xử lý của Worker và thời gian đầu-cuối (E2E) giữa lần gọi đầu tiên (`force_refresh=True`) và lần gọi lặp lại (`force_refresh=False`) trên cả 3 mô hình dự báo (`LGBM_14DAY`, `NBEATSX_14DAY`, `TFT_14DAY`) và phân tích kênh (`analyze-channel`).
   - **Redis Ephemeral Status Polling**: Kiểm chứng độ trễ đọc trạng thái tác vụ trực tiếp từ Redis Hash (`< 2 ms`) và header giãn cách lũy tiến `X-Poll-Interval-Ms`.
   - **Payload Splitting & Lazy Series Hydration**: Đo mức tiết kiệm băng thông giữa `GET /api/v1/reports/list/` và `GET /api/v1/reports/list/{id}/`, đồng thời xác nhận chỉ mục đầu tiên trong báo cáo được nhúng sẵn chuỗi thời gian.
   - **Role-Based RAM Isolation**: Xác minh container `web` (`PROCESS_ROLE=web`) không nạp tệp trọng số `.pkl` vào RAM nhưng vẫn giữ chỉ mục `gold_topic_timeseries.parquet` để phục vụ biểu đồ.
   - **Atomic Quota Reservation**: Bắn đồng thời nhiều request tạo dự báo để kiểm tra khóa nguyên tử trên PostgreSQL, đảm bảo không xảy ra Race Condition.
3. **Đánh giá độ chính xác của 3 mô hình trên 14 ngày cuối thực tế**:
   - Tự động xác định 14 ngày cuối cùng trong tập `gold_topic_timeseries.parquet` và chọn 2 chủ đề phổ biến nhất (ví dụ `Gaming` và `Music`).
   - Chạy lần lượt 3 mô hình **LightGBM (`LGBM_14DAY`)**, **N-BEATSx (`NBEATSX_14DAY`)**, và **TFT (`TFT_14DAY`)**, sau đó đối chiếu chuỗi 14 ngày dự báo với số liệu thực tế (Ground Truth) qua các chỉ số: **MAE, RMSE, MAPE (%), WAPE (%), Sai lệch tổng views (%), Độ lệch ngày đạt đỉnh (Peak Timing Error), và Độ phủ dải tin cậy P10–P90 (%)**.

---

## 2. Yêu cầu trước khi chạy

Đảm bảo cụm container Docker của dự án đang chạy ổn định tại thư mục gốc `yt-trend-forecaster`:

```bash
docker compose up -d
docker compose ps
```

Kiểm tra nhanh trạng thái health của Backend:

```bash
curl -s http://localhost:8000/api/v1/health/
```

---

## 3. Cách chạy Benchmark

### Cách 1: Chạy trực tiếp từ máy Host (Khuyên dùng)

Nếu môi trường Python trên máy của bạn đã có `pandas` và `pyarrow`, chạy lệnh sau tại thư mục gốc `yt-trend-forecaster`:

```bash
python e2e_benchmarks/e2e_live_docker_benchmark_script.py --base-url http://localhost:8000 --api-iterations 10
```

### Cách 2: Chạy qua container `yt_trend_backend` (Không cần cài thêm thư viện trên máy Host)

Do thư mục `./backend` được mount vào `/app` trong container, bạn có thể mount thêm thư mục `e2e_benchmarks` hoặc chạy trực tiếp qua `docker compose exec`:

```bash
docker compose exec -T backend python -c "import pathlib, urllib.request; print('Container Python ready')"
MSYS_NO_PATHCONV=1 docker run --rm --network host \
  -v "$(pwd)/e2e_benchmarks:/benchmarks" \
  -v "$(pwd)/backend/data_cache:/app/data_cache:ro" \
  yt-trend-forecaster-backend \
  python /benchmarks/e2e_live_docker_benchmark_script.py \
    --base-url http://127.0.0.1:8000 \
    --api-iterations 10 \
    --output-dir /benchmarks/results
```

*(Lưu ý trên Windows Git Bash: thay `"$(pwd)"` bằng đường dẫn tuyệt đối dạng `//f/class/BIG DATA/yt-trend-forecaster/...` hoặc truyền `MSYS_NO_PATHCONV=1` trước lệnh `docker run`.)*

### Các tùy chọn dòng lệnh hỗ trợ

| Tham số | Mặc định | Mô tả |
|---|---|---|
| `--base-url` | `http://localhost:8000` | Địa chỉ Backend API đang chạy trên Docker |
| `--topics` | *(Tự động chọn Top 2)* | Chỉ định chủ đề cụ thể, cách nhau bởi dấu phẩy (ví dụ: `--topics "Gaming,Music"`) |
| `--api-iterations` | `10` | Số lần lặp lại cho mỗi API đọc để tính phân phối độ trễ (`min`, `median`, `p95`, `max`) |
| `--output-dir` | `e2e_benchmarks/results` | Thư mục xuất các file kết quả benchmark |
| `--timeout` | `120` | Thời gian chờ tối đa (giây) cho mỗi tác vụ Celery |
| `--keep-data` | `False` | Giữ lại tài khoản và báo cáo benchmark trong PostgreSQL để xem trên giao diện Web |

---

## 4. Cấu trúc kết quả xuất ra (`e2e_benchmarks/results/`)

Sau khi chạy xong, toàn bộ kết quả được lưu vào thư mục **`e2e_benchmarks/results/`**:

- `BENCHMARK_SUMMARY.md`: Báo cáo tổng hợp dạng bảng Markdown (độ trễ API, bảng so sánh Warm-up vs Cache, kết quả kiểm chứng tối ưu và bảng sai số 14 ngày của 3 mô hình).
- `benchmark_report.json`: Toàn bộ dữ liệu chi tiết dạng JSON, bao gồm cả chuỗi đối chiếu từng ngày (`daily_comparison`) giữa giá trị thực tế và giá trị dự báo.
- `api_latency_benchmark.csv`: Bảng thống kê tốc độ phản hồi từng endpoint REST API.
- `optimization_comparison.csv`: Bảng đo tốc độ Warm-up vs Redis Cache và hệ số tăng tốc (`speedup_x`).
- `model_accuracy_14d.csv`: Bảng so sánh chi tiết độ chính xác (MAE, RMSE, MAPE, WAPE, Peak Timing Error, P10–P90 Coverage) giữa LightGBM, N-BEATSx và TFT.