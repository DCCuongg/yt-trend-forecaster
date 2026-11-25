Dựa trên mã nguồn hiện tại của `yt-trend-forecaster`, hệ thống đã tách bạch tốt tầng định tuyến suy luận (`InferenceRouter`) và lưu trữ dữ liệu (`PostgreSQL JSONB` + `Hugging Face Hub`), nhưng vẫn đang vận hành theo mô hình xử lý đồng bộ đơn tiến trình (single-process synchronous). Để nâng cấp Backend lên chuẩn sản phẩm thực tế — chịu tải cao, linh hoạt chuyển đổi tài nguyên tính toán, tối ưu luồng phục vụ Frontend và mở rộng ngang (horizontal scale) trên nhiều container — cần giải quyết 9 bài toán cốt lõi sau:

---

## 1. Các bài toán tối ưu Backend (Luồng thông tin & Giải pháp)

### Bài toán 1: Nút thắt I/O đĩa và tràn RAM khi nạp mô hình trên từng Request

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Hiện tại, mỗi khi người dùng gửi một yêu cầu dự báo qua `POST /api/v1/reports/research/`, luồng xử lý đều khởi tạo mới `InferenceRouter()` và `LocalTrendPredictor()`, kéo theo việc đọc lại file `model_metadata.json`, giải nén `lgbm_trend_forecaster_14day.pkl` (885 KB) và nạp toàn bộ 80.726 dòng của `gold_topic_timeseries.parquet` (2.39 MB) từ ổ cứng vào RAM rồi duyệt quét chuỗi để lọc theo `topic_name`. Hãy hình dung một thư viện có 50 sinh viên cùng hỏi một cuốn sách, nhưng thủ thư lại chạy vào kho lấy sách, photo lại từ đầu cho từng người rồi vứt bản nháp đi; nếu 30 người bấm dự báo cùng lúc, ổ cứng bị nghẽn I/O, RAM tăng vọt theo cấp số nhân và tiến trình tải file từ Hugging Face sẽ xung đột ghi đè lên thư mục `model_cache/`.
* **Giải pháp:** Chuyển cơ chế nạp tài nguyên sang mô hình **Process-level Singleton kết hợp In-Memory Indexed Store và Distributed Cache (Redis)**. Ngay khi Worker khởi động (`AppConfig.ready()`), tiến trình dùng khóa tệp nguyên tử (`filelock`) để tải file từ Hugging Face đúng một lần duy nhất, nạp mô hình LightGBM vào vùng nhớ dùng chung và chuyển bảng `df_gold` thành cấu trúc từ điển tra cứu theo khóa `(topic_name, ds)` với độ phức tạp $O(1)$ thay vì lọc tuần tự $O(N)$. Đồng thời, kết quả dự báo của bộ tham số `(topic_name, target_date, horizon_days)` được lưu trên Redis với thời gian sống (TTL) 24 giờ, giúp các truy vấn trùng lặp trả về kết quả trong dưới 5ms mà không cần chạy lại mô hình.



### Bài toán 2: Nghẽn luồng đồng bộ (HTTP Blocking) và sai lệch Quota khi truy cập đồng thời

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Trong `MarketResearchItemViewSet.create()`, toàn bộ quá trình suy luận (có thể mất tới 60 giây khi gọi sang `COLAB_WORKER_URL`) đang nằm kẹt trực tiếp bên trong vòng đời của một HTTP Request, đồng thời việc kiểm tra `user.has_quota()` và cộng dồn `user.used_quota += 1` được thực hiện tách rời trên bộ nhớ Python. Khi có nhiều người dùng hoặc một người bấm nút "Dự báo" liên tiếp 5 lần trong 1 giây, toàn bộ các luồng Web Worker của Django bị giữ cứng để chờ Colab phản hồi gây lỗi *504 Gateway Timeout* cho các API khác, còn bộ đếm Quota bị dính lỗi tranh chấp dữ liệu (Race Condition) khiến người dùng có thể chạy vượt hạn mức cho phép.
* **Giải pháp:** Tách biệt luồng tiếp nhận API và luồng tính toán bằng **Hàng đợi bất đồng bộ (Celery + Redis) kết hợp Giao dịch nguyên tử (Atomic Quota Reservation)**. Khi nhận request, Django thực hiện câu lệnh cập nhật có điều kiện trực tiếp ở tầng PostgreSQL (`UPDATE accounts_customuser SET used_quota = used_quota + 1 WHERE id = ? AND used_quota < prediction_quota`) để khóa hạn mức an toàn tuyệt đối, tạo bản ghi `MarketResearchItem` ở trạng thái `PENDING`, đẩy tác vụ vào Redis Queue và trả ngay mã `HTTP 202 Accepted` trong chưa đầy 30ms. Các Celery Worker chạy độc lập sẽ rút tác vụ để dự báo, cập nhật kết quả vào PostgreSQL (hoặc tự động hoàn trả 1 quota nếu tác vụ lỗi), giúp hệ thống mở rộng số lượng Worker tính toán độc lập hoàn toàn với số lượng container Web API.



### Bài toán 3: Khó mở rộng ngang (Stateless Scaling) và treo hệ thống khi Colab Worker gián đoạn

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Để scale ngang Backend thành 3–5 container chạy song song sau Load Balancer, mọi container phải hoàn toàn phi trạng thái (stateless), nhưng cấu hình hiện tại đang dùng bộ nhớ cục bộ của từng tiến trình cho Rate Limiting (`AnonRateThrottle`, `UserRateThrottle`), mở kết nối TCP/SSL mới tới PostgreSQL Cloud (Neon/Supabase) trên mỗi truy vấn, và gọi trực tiếp `requests.post()` tới Colab mà không có cơ chế ngắt mạch. Hậu quả là khi tăng lên 3 container, hạn mức chống spam `120/minute` bị nhân ba một cách lỏng lẻo, độ trễ bắt tay DB tăng thêm 100ms mỗi request, và nếu đường hầm Cloudflare Tunnel tới Google Colab bị đứt, mọi request ở chế độ `REMOTE` đều phải chịu treo đủ 60 giây chờ timeout rồi mới fallback về `LOCAL`.
* **Giải pháp:** Chuẩn hóa kiến trúc **Stateless Horizontal Scaling với Shared Redis State, Connection Pooling và Circuit Breaker**. Toàn bộ cấu hình `CACHES` và `THROTTLING` của Django được trỏ về một cụm Redis tập trung để đồng bộ trạng thái giữa các container, kết hợp `CONN_MAX_AGE` (persistent DB connections) nhằm tái sử dụng kết nối tới PostgreSQL Cloud. Tại tầng `InferenceRouter`, áp dụng mẫu thiết kế **Circuit Breaker (Cầu dao tự ngắt)**: nếu kết nối tới `COLAB_WORKER_URL` thất bại liên tiếp 3 lần trong 30 giây, cầu dao chuyển sang trạng thái *OPEN* để định tuyến thẳng toàn bộ lưu lượng sang `LOCAL` trong 0ms thay vì chờ timeout, và tự động dò lại sức khỏe Colab sau mỗi 60 giây.



### Bài toán 4: Phình to băng thông và truy vấn N+1 trên PostgreSQL JSONB

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Ở API danh sách báo cáo `GET /api/v1/reports/list/`, `TrendReportViewSet` đang truy vấn `TrendReport` mà không gom trước bảng con `research_items`, trong khi `TrendReportSerializer` lại lồng toàn bộ danh sách `MarketResearchItemSerializer` (bao gồm cả trường `forecast_result` chứa chuỗi JSON dự báo lên tới 365 ngày của LSTM) và gọi hàm `.count()` cho từng báo cáo. Khi một người dùng có 20 báo cáo, Backend phải bắn ra hơn 40 câu lệnh SQL rời rạc (lỗi N+1 Query) và đóng gói hàng megabyte dữ liệu JSON chuỗi thời gian chỉ để hiển thị màn hình danh sách tiêu đề báo cáo.
* **Giải pháp:** Áp dụng **Phân tách Serializer theo ngữ cảnh (Payload Splitting) và Tối ưu chỉ mục hỗn hợp trên PostgreSQL**. Tách `TrendReportSerializer` thành bản rút gọn cho danh sách (`TrendReportListSerializer` chỉ trả về metadata và `item_count` được tính gộp bằng `Count()` trong một câu SQL duy nhất, loại bỏ trường `forecast_result`) và bản chi tiết (`TrendReportDetailSerializer` sử dụng `prefetch_related` khi xem một báo cáo cụ thể). Đồng thời, bổ sung các chỉ mục B-Tree tổ hợp `(report_id, status, created_at)` và `(topic_name, target_date, model_type)` cùng chỉ mục `GIN (jsonb_path_ops)` trên cột `forecast_result` để tăng tốc truy xuất dữ liệu lịch sử và tra cứu trùng lặp.



### Bài toán 5: Cứng nhắc khi cập nhật Model/Dataset mới từ Big Data Pipeline

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Khi nhánh `data_and_ml` chạy lại PySpark ETL trên Google Colab để cập nhật dữ liệu mới nhất lên `cuongduongok/yt-trend-forecaster-gold-data` hoặc huấn luyện lại trọng số `lgbm_trend_forecaster_14day.pkl`, các container Backend đang chạy trên server vẫn giữ bản cũ trong thư mục `/app/model_cache` vì điều kiện kiểm tra chỉ dừng ở mức `if not model_path.exists()`. Điều này buộc lập trình viên phải đăng nhập vào server, xóa thủ công thư mục cache và khởi động lại toàn bộ container, gây gián đoạn dịch vụ (downtime) hoặc lệch phiên bản mô hình giữa các container.
* **Giải pháp:** Xây dựng **Chính sách định danh phiên bản & Nạp nóng không gián đoạn (Artifact Versioning & Zero-Downtime Hot Reload)**. Hệ thống quản lý tài nguyên thông qua file `model_manifest.json` (lưu mã băm SHA256 hoặc `commit_hash` từ Hugging Face Hub) và một kênh tín hiệu Pub/Sub trên Redis. Khi có mô hình mới, Admin chỉ cần gọi endpoint nội bộ `POST /api/v1/system/reload-artifacts/` (bảo vệ bằng `VerifySystemKey`), các container đang chạy sẽ tải bản mới vào thư mục tạm song song, kiểm tra tính toàn vẹn dữ liệu và hoán đổi con trỏ tham chiếu trên RAM một cách nguyên tử (atomic pointer swap) mà không làm rớt bất kỳ request nào đang phục vụ.



### Bài toán 6: Nhân bản vùng nhớ RAM giữa Web Worker và Celery Worker

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Việc kích hoạt nạp đồng thời cả trọng số mô hình (`lgbm_trend_forecaster_14day.pkl`) và dữ liệu lịch sử (`gold_topic_timeseries.parquet`) trong `AppConfig.ready()` khiến mọi tiến trình Django đều giữ một bản sao đầy đủ trên RAM. Khi triển khai 4 Gunicorn Web Workers kết hợp 2 Celery Workers, hệ thống nhân bản vùng nhớ lên 6 lần, trong khi các Web Worker chỉ phục vụ HTTP API và không bao giờ trực tiếp chạy hàm `.predict()`.
* **Giải pháp:** Áp dụng **Nạp tài nguyên phân tách theo vai trò tiến trình (Role-Based Artifact Loading) kết hợp Gunicorn Preload**. Hệ thống phân định vai trò qua biến môi trường `PROCESS_ROLE` (`web` hoặc `worker`): tiến trình `worker` (Celery) nạp cả tệp mô hình `.pkl` lẫn dữ liệu Parquet để thực thi suy luận; tiến trình `web` (Gunicorn) chỉ nạp bảng tra cứu `gold_topic_timeseries.parquet` để phục vụ truy xuất dữ liệu lịch sử và bỏ qua tệp `.pkl`. Đồng thời, bật `preload_app = True` trong cấu hình Gunicorn để tận dụng cơ chế *Copy-on-Write (CoW)* của nhân Linux, cho phép các Web Worker dùng chung một vùng nhớ vật lý cho dữ liệu Parquet.

### Bài toán 7: Áp lực truy vấn kiểm tra trạng thái bất đồng bộ từ Frontend (Polling Overhead)

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Khi chuyển luồng tạo dự báo sang cơ chế bất đồng bộ `HTTP 202 Accepted` (Bài toán 2), Frontend cần liên tục kiểm tra tiến độ xử lý của tác vụ. Nếu trình duyệt thực hiện Short Polling mỗi 1 giây thẳng vào endpoint chi tiết báo cáo (`GET /api/v1/reports/{id}/`), mỗi lượt kiểm tra đều kích hoạt truy vấn `SELECT` và `prefetch_related` xuống PostgreSQL Cloud, tạo ra hàng loạt truy vấn đọc dư thừa trong thời gian tác vụ đang chờ xử lý.
* **Giải pháp:** Xây dựng **Bộ theo dõi trạng thái tức thời trên Redis (Redis Ephemeral Status Tracker) kết hợp Giãn cách Polling lũy tiến**. Trong suốt vòng đời thực thi, Celery Worker cập nhật trực tiếp trạng thái (`PENDING` $\rightarrow$ `PROCESSING` $\rightarrow$ `COMPLETED` / `FAILED`) cùng phần trăm tiến độ vào Redis Hash với thời gian sống (TTL) 1 giờ. Backend mở một endpoint siêu nhẹ `GET /api/v1/reports/items/{item_id}/status/` đọc trực tiếp từ Redis RAM (độ trễ < 2ms, 0 truy vấn SQL) và đính kèm header gợi ý chu kỳ gọi lại (`X-Poll-Interval-Ms` tăng dần từ 1000ms $\rightarrow$ 2000ms $\rightarrow$ 4000ms) cho Frontend.

### Bài toán 8: Phân mảnh dữ liệu Lịch sử (Parquet) và Dự báo (JSONB) khi dựng biểu đồ Frontend

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Trên giao diện phân tích xu hướng, biểu đồ cần hiển thị liền mạch chuỗi dữ liệu thực tế quá khứ (lưu trong `gold_topic_timeseries.parquet` trên RAM) và chuỗi dữ liệu dự báo tương lai (lưu trong cột `forecast_result` JSONB của PostgreSQL). Nếu tách làm 2 API độc lập để Frontend tự hợp nhất mảng ở phía trình duyệt, hệ thống dễ phát sinh lỗi lệch mốc thời gian chuẩn UTC (`ds`), đứt gãy điểm nối tại ngày `target_date` và nhân đôi số lượng HTTP request mỗi khi người dùng chuyển đổi chủ đề.
* **Giải pháp:** Triển khai **Hợp nhất chuỗi thời gian tại tầng Backend (Unified Time-Series Stitching)**. Tại lớp dịch vụ trình bày (`SeriesStitcherService`), Backend tự động trích xuất cửa sổ $K$ ngày dữ liệu thực tế liền kề trước `target_date` (mặc định 30 ngày) từ In-Memory Parquet Store, chuẩn hóa về cùng một định dạng DTO thống nhất (`{ "ds": "YYYY-MM-DD", "views": ..., "likes": ..., "segment": "historical" | "forecast" }`) và nối liền mạch với mảng `forecast_result` trước khi trả về cho Frontend.

### Bài toán 9: Phình kích thước Payload JSON và giật lag trình duyệt với gói dự báo dài hạn (90–365 ngày)

* **Đặt vấn đề (Tầng thông tin & Luồng dữ liệu):** Một báo cáo nghiên cứu thị trường (`TrendReport`) có thể bao gồm từ 10 đến 15 `MarketResearchItem` khác nhau, mỗi mục lại chứa chuỗi dự báo dài từ 90 đến 365 ngày kèm theo các dải tin cậy (`upper_bound`, `lower_bound`) và chỉ số tương tác. Việc trả toàn bộ chuỗi dữ liệu chi tiết của tất cả các mục trong cùng một phản hồi `TrendReportDetailSerializer` tạo ra payload lên tới vài megabyte, gây tốn băng thông và làm trình duyệt bị khựng khi phân tích cú pháp JSON và vẽ biểu đồ.
* **Giải pháp:** Áp dụng **Tải lười chuỗi dữ liệu theo hạng mục (Lazy Series Hydration & Selective Downsampling)**. Endpoint `GET /api/v1/reports/{id}/` chỉ trả về danh sách `research_items` ở dạng tóm tắt (tham số đầu vào, trạng thái, các chỉ số tổng hợp như `peak_views`, `peak_date`, `growth_rate`) và chỉ nhúng sẵn chuỗi thời gian đầy đủ cho mục đầu tiên. Dữ liệu chuỗi thời gian của các mục còn lại được nạp theo nhu cầu qua endpoint riêng `GET /api/v1/reports/items/{item_id}/series/`, hỗ trợ tham số `granularity=auto|daily|weekly` để tự động gom nhóm theo tuần đối với các kỳ hạn dự báo dài trên 90 ngày.

---

## 2. Cây thư mục kiến trúc Backend mở rộng

Cấu trúc dưới đây bổ sung lớp chính sách (`core/policies/`), lớp tác vụ bất đồng bộ (`celery.py`, `tasks.py`), bộ quản lý tài nguyên thông minh (`model_registry.py`, `circuit_breaker.py`), dịch vụ trình bày chuỗi thời gian cho Frontend (`status_tracker.py`, `series_stitcher.py`) và cổng cân bằng tải Nginx để sẵn sàng scale ngang:

---

## 3. Các file cấu hình chính sách tối ưu

### 3.1. File chính sách trung tâm: `backend/core/policies/optimization_policies.yaml`

Tách toàn bộ tham số vận hành ra khỏi code logic giúp bạn điều chỉnh hành vi hệ thống (bật/tắt cache, đổi ngưỡng ngắt mạch Colab, đổi chiến lược tải model theo tiến trình và luồng đóng gói dữ liệu lên Frontend) mà không cần sửa code Python.

```yaml
# ==============================================================================
# CENTRALIZED BACKEND OPTIMIZATION & RESILIENCE POLICIES
# ==============================================================================
version: "1.1.0"

# 1. Chính sách lưu trữ & nạp nóng mô hình trên RAM (In-Memory Singleton)
model_registry:
  warmup_on_startup: true               # Nạp sẵn PKL & Parquet vào RAM ngay khi worker khởi động
  download_lock_timeout_sec: 120        # Khóa filelock tránh nhiều worker tải trùng từ HF Hub
  indexed_lookup_enabled: true          # Chuyển Parquet thành dict O(1) thay vì lọc Pandas O(N)
  hot_reload:
    enabled: true
    pubsub_channel: "yt_trend:artifact_reload"
    verify_checksum: true

# 2. Chính sách bộ nhớ đệm phân tán (Distributed Forecast Cache)
forecast_cache:
  enabled: true
  ttl_seconds: 86400                    # Cache kết quả dự báo 24 giờ cho cùng (topic, date, horizon)
  key_prefix: "yt_trend:forecast:v1"
  cache_on_fallback: false              # Không cache dài hạn nếu kết quả sinh ra từ chế độ fallback khẩn cấp

# 3. Chính sách Circuit Breaker & Retry cho Remote Colab Worker
remote_inference:
  connect_timeout_sec: 3.0              # Cắt nhanh sau 3s nếu tunnel chết (thay vì chờ 60s)
  read_timeout_sec: 45.0
  max_retries: 2
  backoff_factor: 0.5
  circuit_breaker:
    failure_threshold: 3                # Lỗi 3 lần liên tiếp -> ngắt mạch sang LOCAL
    recovery_timeout_sec: 60            # Sau 60s tự động thử lại 1 request thăm dò (HALF-OPEN)
    redis_state_key: "yt_trend:cb:colab_worker"

# 4. Chính sách xử lý bất đồng bộ & Hạn mức (Async Queue & Quota)
execution_policy:
  async_mode: true                      # True: Trả HTTP 202 & đẩy vào Celery | False: Chạy đồng bộ (Dev/Test)
  refund_quota_on_failure: true         # Hoàn trả 1 lượt Quota nếu task suy luận thất bại hoàn toàn
  task_soft_time_limit_sec: 90
  task_hard_time_limit_sec: 120

# 5. Chính sách phân tách tài nguyên theo vai trò tiến trình (Role-Based Loading)
process_resource_policy:
  enforce_role_isolation: true          # Tách biệt tài nguyên nạp vào RAM giữa Web API và Celery Worker
  roles:
    web:
      load_ml_models: false             # Web Worker không chạy inference -> không nạp file .pkl vào RAM
      load_gold_parquet: true           # Giữ Parquet trên RAM để phục vụ ghép dữ liệu lịch sử cho biểu đồ
    worker:
      load_ml_models: true              # Celery Worker nạp đầy đủ model .pkl để suy luận
      load_gold_parquet: true

# 6. Chính sách theo dõi trạng thái tác vụ trên Redis (Async Status Polling)
status_tracking_policy:
  redis_key_prefix: "yt_trend:task_status"
  status_ttl_seconds: 3600              # Tự động xóa key trạng thái trên Redis sau 1 giờ
  polling_backoff_ms: [1000, 2000, 4000] # Gợi ý chu kỳ polling giãn cách trả về qua header cho FE

# 7. Chính sách đóng gói & truyền tải chuỗi thời gian lên Frontend (FE Delivery)
frontend_delivery_policy:
  default_historical_window_days: 30    # Số ngày dữ liệu thực tế nối trước target_date trên biểu đồ
  max_historical_window_days: 90
  lazy_series_hydration: true           # Chỉ nhúng sẵn chuỗi thời gian cho item đầu tiên trong báo cáo
  auto_downsample_threshold_days: 90    # Tự động gom nhóm dữ liệu theo tuần nếu horizon > 90 ngày

```