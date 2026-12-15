# yt-trend-forecaster
**Đồ án môn Công Nghệ Dữ Liệu Lớn**

# Tóm tắt Ý Tưởng và Nền tảng Triển khai

## 1. Nền tảng Triển khai & Kiến trúc Hạ tầng

**Quản lý Model trên Hugging Face Hub**
Lưu trữ toàn bộ trọng số mô hình (`.pkl`, `.pt`, `.json`) trên Hugging Face Model Hub thay vì GitHub để tránh giới hạn dung lượng 100MB và băng thông Git LFS. 

**Kiến trúc Data Lake (Medallion Architecture chi phí 0đ)**
Kiến trúc Data Lake (Medallion 0đ): Xử lý trực tiếp trên Google Colab thay vì đẩy dữ liệu thô lên Azure nhằm tránh phí băng thông (Egress cost) và độ trễ đa đám mây. Quy trình gồm 3 tầng: tải file Parquet từ Kaggle qua kagglehub (Bronze), dùng PySpark gom nhóm thành chuỗi thời gian theo ngày/tuần (Silver & Gold), và lưu bản sạch lên Hugging Face hoặc.

**Cơ sở dữ liệu Django + PostgreSQL Cloud (Neon.tech / Supabase)**
Sử dụng PostgreSQL Cloud miễn phí.

**Cơ chế Thực thi Backend "Hybrid" (Local & Remote Colab)**
Thiết kế tầng suy luận (Inference Service) độc lập cho phép chuyển đổi linh hoạt thông qua biến môi trường `INFERENCE_MODE`. Ở chế độ mặc định (`LOCAL`), Django tự tải mô hình nhẹ từ Hugging Face về RAM để dự báo trực tiếp; khi cần chạy mô hình học sâu hoặc quét NLP nặng (`REMOTE`), hệ thống tự động chuyển tiếp yêu cầu qua API (FastAPI + Ngrok/Cloudflare Tunnel) để mượn tài nguyên GPU trên Google Colab và nhận kết quả JSON trả về.

---

## 2. Tóm tắt Ý tưởng Nghiên cứu

**Phạm vi bài toán (Problem Scope)**
Xây dựng hệ thống phân tích dữ liệu lớn dự báo chuỗi thời gian (Time-Series Forecasting) cho vòng đời các chủ đề thịnh hành trên YouTube dựa trên bộ dữ liệu *YouTube Trending Video Dataset* (định dạng Parquet từ Kaggle). Hệ thống khai thác lịch sử tương tác (lượt xem, thích, bình luận), siêu dữ liệu văn bản (tiêu đề, tags, danh mục) và mốc thời gian nhằm mô hình hóa quy luật vận động, dự đoán thời điểm bùng nổ tiếp theo và quy mô lưu lượng truy cập dự kiến.

**Phương pháp đề xuất và Phân tích trọng tâm**
* **Đặt vấn đề:** Tự động phát hiện quy luật chu kỳ ẩn giấu của các chủ đề chỉ thông qua lịch sử biến động lưu lượng nội tại bằng cách chuyển đổi dữ liệu video rời rạc thành hàng loạt đồ thị chuỗi thời gian theo danh mục và từ khóa.
* **Tiền xử lý dữ liệu:** Tận dụng trường danh mục (`video_category_id`) sạch để gom nhóm vĩ mô, đồng thời tách chuỗi thẻ từ khóa (`video_tags`) theo dấu phẩy và trích xuất bổ sung từ khóa từ tiêu đề đối với các bản ghi bị khuyết thẻ nhằm tránh đứt gãy chuỗi lịch sử.
* **Kỹ thuật huấn luyện trọng tâm:** Kết hợp 3 phương pháp: (1) Phân rã chuỗi thời gian và Hồi quy cộng tính để tách xu hướng dài hạn, chu kỳ tự nhiên và điểm đột biến; (2) Biến đổi miền tần số và Phân tích tự tương quan để đo khoảng cách lặp lại giữa các đỉnh lượt xem dài hạn; (3) Hồi quy học máy trên cửa sổ trượt (Random Forest, Gradient Boosting) và Mạng nơ-ron học sâu chuỗi thời gian để học hình dáng đường cong lượt xem ngay trước thời điểm bùng nổ.
* **Nhánh phân tích bổ trợ:** Theo dõi độ dốc đồ thị để phát hiện điểm đột biến (nhận diện chủ đề đang tăng trưởng nóng), kết hợp hồi quy phi tuyến và độ tương đồng nội dung để chấm điểm tiêu đề và gợi ý từ khóa theo danh mục.

**Dự kiến kết quả đạt được (Expected Results)**
Hoàn thiện đường ống dữ liệu (Data Pipeline) xử lý dữ liệu lớn và mô hình dự báo chuỗi thời gian chính xác, được kiểm chứng qua các chỉ số MAE, RMSE và MAPE trên tập kiểm thử chia theo thời gian (Time-based Split). Đồng thời, xây dựng thành công giao diện Dashboard trực quan hóa biểu đồ dự báo tương lai, kèm theo các công cụ thống kê từ khóa tăng trưởng nóng, chấm điểm tiêu đề và gợi ý ngách chủ đề tiềm năng.

**Kết luận dự kiến và Hướng phát triển (Conclusion & Future Work)**
Khẳng định tính khả thi của việc kết hợp khai phá văn bản và chuỗi thời gian để dự báo định lượng xu hướng YouTube, thay thế phương pháp phán đoán cảm tính truyền thống. Kiến trúc hệ thống tạo nền tảng mở rộng linh hoạt sang các bài toán chuyên sâu như gom cụm chủ đề ẩn bằng NLP, phát hiện đột biến lưu lượng thời gian thực (Trend Spike Detection), phân loại cấp độ lan tỏa của tiêu đề (Virality Tier Classification) và gợi ý nội dung cá nhân hóa cho từng kênh.
# Kiến trúc thư mục dự án.

Kiến trúc này tách biệt rõ ràng 3 khối: Big Data & AI Pipeline, Backend (Django), và Frontend (React/Next.js), đồng thời tách riêng Level 1 (Core) và Level 2 (Extension - Plug & Play) để nếu không kịp làm Level 2 thì hệ thống vẫn chạy hoàn hảo, không bị lỗi import.

## Kiến trúc tổng quan repo.
```
yt-trend-forecaster/
├── README.md                         # Tài liệu hướng dẫn chạy dự án & sơ đồ kiến trúc
├── .gitignore                        # Bỏ qua venv, node_modules, .env, file parquet/model nặng
├── docker-compose.yml                # Chạy nhanh toàn bộ hệ thống ở máy local
├── docs/                             # Tài liêu kiểm chứng và phát triển.
│
├── data_and_ml/                      # [KHỐI 1] XỬ LÝ BIG DATA & HUẤN LUYỆN MODEL
│   ├── configs/
│   │   └── pipeline_config.yaml      # Cấu hình đường dẫn Kaggle, HF Repo ID, tham số model
│   ├── notebooks/                    # Lưu bản chuẩn các file chạy trên Google Colab
│   │   ├── 01_spark_etl_pipeline.ipynb       # PySpark đọc Parquet, tách tags, gom nhóm chuỗi thời gian
│   │   ├── 02_train_forecasting.ipynb        # Train Prophet / LightGBM / LSTM & đánh giá MAE, RMSE
│   │   ├── 03_topic_and_spike_mining.ipynb   # (Bổ trợ) LDA gom cụm & phát hiện đột biến
│   │   └── 04_colab_remote_worker.ipynb      # Notebook biến Colab thành Server tính toán phụ trợ cho Local
│   ├── src/                          # Source code Python thuần (để import vào notebook hoặc chạy script)
│   │   ├── __init__.py
│   │   ├── spark_processor.py        # Hàm làm sạch video_tags rỗng, nối title + category
│   │   ├── feature_engineering.py    # Biến đổi Fourier, tính Autocorrelation, cắt cửa sổ trượt
│   │   ├── trainers.py               # Code huấn luyện model
│   │   └── hf_hub_manager.py         # Script tự động push/pull model và dataset sạch lên Hugging Face
│   └── requirements-ml.txt           # Thư viện cho Colab (pyspark, prophet, lightgbm, huggingface_hub...)
│
├── backend/                          # [KHỐI 2] DJANGO 
└── frontend/                         # [KHỐI 3] GIAO DIỆN DASHBOARD TRỰC QUAN HÓA
```

### 2.2. Kiến trúc Backend (`backend/`)
```
backend/                                      # [KHỐI 2] DJANGO REST API, ASYNC QUEUE & BẢO MẬT
├── manage.py
├── Dockerfile                                # Chạy Gunicorn đa worker + Healthcheck chuẩn Production
├── gunicorn.conf.py                          # Cấu hình preload_app=True tối ưu RAM Copy-on-Write cho Web Workers
├── .env.example                              # Mẫu biến môi trường (DB_URL, REDIS_URL, PROCESS_ROLE, SYSTEM_ADMIN_KEY...)
├── requirements-backend.txt                  # django, drf, simplejwt, gunicorn, celery, redis, django-redis, filelock...
│
├── core/                                     # Cấu hình hệ thống, Chính sách tối ưu & Bảo mật toàn cục
│   ├── __init__.py
│   ├── celery.py                             # Khởi tạo Celery App & định tuyến Queue (inference vs default)
│   ├── health.py                             # Endpoint /api/v1/health/ kiểm tra DB, Redis & Model trên RAM
│   ├── permissions.py                        # Custom Permissions (IsOwner, IsVerifiedUser, VerifyColabKey, VerifySystemKey)
│   ├── settings.py                           # Cấu hình DB Pooling, Redis Cache, Throttling, CORS & JWT
│   ├── urls.py                               # Định tuyến gốc (/api/v1/auth, /api/v1/reports, /health/, /system/...)
│   ├── wsgi.py & asgi.py                     # Cổng giao tiếp máy chủ (Gunicorn/Uvicorn)
│   └── policies/                             # Trung tâm quản lý chính sách tối ưu hóa hệ thống
│       ├── optimization_policies.yaml        # Cấu hình Cache, Circuit Breaker, Role-based RAM, Polling & FE Delivery
│       └── policy_loader.py                  # Đọc & validate chính sách từ YAML/ENV thành Singleton
│
├── apps/                                     # Chia theo từng Module nghiệp vụ độc lập
│   ├── accounts/                             # [NGHIỆP VỤ 1] Quản lý Định danh & Bảo mật Người dùng
│   │   ├── migrations/
│   │   ├── models.py                         # Custom User Model, quản lý Role & khóa Quota nguyên tử bằng F()
│   │   ├── serializers.py                    # Mã hóa mật khẩu (Hashing), Validate dữ liệu Đăng ký/Đăng nhập
│   │   ├── views.py                          # API Login/Logout, Cấp phát & Làm mới JWT Token
│   │   ├── urls.py                           # Route: /login, /register, /token/refresh, /profile
│   │   └── admin.py                          # Quản trị User trên trang Django Admin
│   │
│   ├── reports_l1/                           # [NGHIỆP VỤ 2 - LEVEL 1] Dự báo Chuỗi thời gian & Báo cáo
│   │   ├── migrations/
│   │   ├── apps.py                           # Kích hoạt warmup nạp Model & Parquet vào RAM theo PROCESS_ROLE
│   │   ├── models.py                         # TrendReport & MarketResearchItem kèm Meta.indexes tối ưu truy vấn
│   │   ├── serializers.py                    # Tách List/Detail Serializer, Lazy Hydration & DTO chuẩn hóa cho FE
│   │   ├── tasks.py                          # Celery background task thực thi suy luận, cập nhật tiến độ & hoàn Quota
│   │   ├── views.py                          # API Async (HTTP 202), Prefetch/Annotate & endpoint /status/, /series/
│   │   ├── urls.py                           # Route: /research, /list, /detail, /items/<id>/status, /items/<id>/series
│   │   └── services/                         # Tách biệt Logic nghiệp vụ & Trình bày dữ liệu (Business & Delivery Layer)
│   │       ├── circuit_breaker.py            # Quản lý trạng thái CLOSED/OPEN/HALF-OPEN cho Colab Worker
│   │       ├── model_registry.py             # Singleton giữ Model + Index Parquet O(1) theo PROCESS_ROLE & Hot-Reload
│   │       ├── inference_router.py           # Điều hướng Redis Cache + Circuit Breaker + Fallback thông minh
│   │       ├── local_predictor.py            # Truy xuất O(1) từ ModelRegistry thay vì đọc đĩa mỗi request
│   │       ├── status_tracker.py             # Ghi/đọc trạng thái tiến trình tác vụ Celery trên Redis Hash (<2ms)
│   │       └── series_stitcher.py            # Ghép dữ liệu lịch sử (Parquet RAM) + dự báo (JSONB) & downsample
│   │
│   └── channel_advisor_l2/                   # [NGHIỆP VỤ 3 - LEVEL 2] Phân tích Kênh & Gợi ý Trend
│       ├── migrations/
│       ├── models.py                         # Lưu lịch sử quét kênh
│       ├── serializers.py                    # Validate URL/Channel ID (Chống SSRF / Malformed input)
│       ├── views.py                          # API phân tích kênh (Giới hạn Rate Limit tránh cạn Quota YouTube API)
│       ├── urls.py                           # Route: /analyze-channel, /niche-recommend
│       └── services/
│           ├── youtube_scraper.py            # Gọi YouTube Data API v3 an toàn qua API Key ẩn
│           └── similarity_engine.py          # Tính độ tương đồng Cosine/TF-IDF
│
└── model_cache/                              # Lưu tạm file trọng số Model tải từ Hugging Face (khóa bằng filelock)
```

## Kiến Trúc frontend.
```
frontend/
    ├── package.json
    ├── vite.config.js                # Hoặc webpack.config.js
    ├── public/                       # Favicon, static assets
    └── src/
        ├── assets/                   # Hình ảnh, icons, global CSS / Tailwind setup
        ├── components/
        │   ├── common/               # Các component dùng chung (Button, Modal, Table, Card, Loading)
        │   ├── charts/               # Các biểu đồ cốt lõi (Dự báo tương lai, Phân rã mùa vụ, Độ dốc)
        │   └── layout/               # Sidebar, Navbar, AppLayout, khung quản lý tài khoản
        ├── context/                  # React Context (AuthContext, ThemeContext, DashboardFilterContext)
        ├── hooks/                    # Custom hooks (useAuth, useDebounce, useFetchData)
        ├── pages/
        │   ├── Auth/                 # Đăng nhập / Đăng ký
        │   ├── DashboardL1/          # [LEVEL 1] Trang tạo dự báo chủ đề & Kho lưu trữ Report
        │   └── ChannelAdvisorL2/     # [LEVEL 2] Trang khám phá ngách YouTube
        ├── routes/                   # Cấu hình định tuyến (PrivateRoute, AppRoutes)
        ├── services/
        │   └── api.js                # Axios instance cấu hình interceptors (JWT, Base URL)
        ├── utils/                    # Các hàm tiện ích (formatNumber, formatDate, chartDataTransformer)
        ├── constants/                # Hằng số (API paths, color themes cho biểu đồ)
        ├── App.jsx                   # Component gốc chứa Router
        └── main.jsx                  # Điểm khởi chạy React DOM
```
# Triển khai dự án.
## Nguồn tài nguyên dể triển khai.

### 1. Dataset Context (`cuongduongok/yt-trend-forecaster-gold-data`)



* **Link:** `[https://huggingface.co/datasets/cuongduongok/yt-trend-forecaster-gold-data](https://huggingface.co/datasets/cuongduongok/yt-trend-forecaster-gold-data)`


* **File chính:** `gold_topic_timeseries.parquet` (2.39 MB, 80,726 dòng)


* **Schema dữ liệu:**
* `ds` (`timestamp[ns]`): Thời gian theo ngày (từ 12/10/2024 đến 19/10/2026).


* `topic_name` (`string`): Tên chủ đề/từ khóa (116 classes, e.g., *Autos & Vehicles*, *Gaming*, *roblox*, *gta 5*,...).


* `topic_type` (`string`): Phân loại topic (2 classes, e.g., `CATEGORY`,...).


* `total_views` (`int64`): Tổng lượt xem trong ngày.


* `total_likes` (`int64`): Tổng lượt like.


* `total_comments` (`int64`): Tổng số bình luận.


* `trending_video_count` (`int64`): Số lượng video lọt top trending.


* `total_country_appearances` (`int64`): Số lượt xuất hiện theo quốc gia.
* `engagement_rate` (`float64`): Tỷ lệ tương tác.


---

### 2. Model Context (`cuongduongok/yt-trend-forecaster-models`)



* **Link:** `[https://huggingface.co/cuongduongok/yt-trend-forecaster-models](https://huggingface.co/cuongduongok/yt-trend-forecaster-models)`


* **File chính:**
* `lgbm_trend_forecaster_14day.pkl` (885 kB): Model LightGBM dự báo xu hướng 14 ngày.


* `model_metadata.json`: Định nghĩa feature, mapping dictionary và metrics.




* **Input Features Interface (`feature_columns` - 22 features theo thứ tự):**
1. `topic_id`: Integer map từ `topic_to_id` (0 đến 114) trong `model_metadata.json`.
2. **Lag features (views):** `lag_1`, `lag_2`, `lag_3`, `lag_7`, `lag_14`, `lag_21`, `lag_30`.
3. **Rolling statistics (views):** `rolling_mean_7`, `rolling_std_7`, `rolling_mean_14`, `rolling_mean_30`, `rolling_max_7`.
4. **Momentum & Supply:** `velocity_3d`, `momentum_ratio_7_30`, `video_supply_lag_1`.
5. **Time features:** `day_of_week`, `is_weekend`, `sin_week`, `cos_week`, `sin_year`, `cos_year`.


* **Output:** Dự báo views/trend chỉ số trong 14 ngày kế tiếp (MAE: ~4.74M, MAPE: ~17.09%).

## Các bước thực hiện.
## Các bài toán và quyết định chính sách.

        Sử dụng SQLPostgre lưu cả dữ liệu có cấu trúc và Kết quả json của models vì nền tảng có hỗ trợ.
# Hướng dẩn cài đặt, chính sách và môi trường

## Chạy dự án.

Hệ thống gồm 5 thành phần: PostgreSQL, Redis, Backend Django (API), Celery Worker (chạy model) và Frontend React (Vite).
Dữ liệu Gold và model LightGBM được Backend **tự tải từ Hugging Face** ở lần chạy đầu, rồi lưu vào `backend/model_cache/`.

| Thành phần | Địa chỉ mặc định |
|---|---|
| Frontend (giao diện) | http://localhost:5173 |
| Backend API | http://localhost:8000/api/v1/ |
| Trang quản trị Django | http://localhost:8000/admin/ |

### Cách 1: Docker (khuyến nghị)

Yêu cầu: Docker Desktop, Node.js 20+.

```bash
# 1. Tạo file môi trường cho Backend (sửa SECRET_KEY, SYSTEM_ADMIN_KEY nếu triển khai thật)
cp backend/.env.example backend/.env

# 2. Chạy PostgreSQL + Redis + Backend + Celery Worker
docker compose up --build -d

# 3. Tạo tài khoản admin (hệ thống không có sẵn tài khoản nào)
docker compose exec backend python manage.py createsuperuser

# 4. Chạy Frontend
cd frontend
npm install
npm run dev
```

Mở http://localhost:5173 và đăng nhập bằng tài khoản vừa tạo (hoặc đăng ký tài khoản mới ngay trên giao diện).

- Lần build đầu lâu hơn vì cài `torch` (bản CPU, khoảng 1 GB) cho N-BEATSx/TFT. Chỉ cần LightGBM thì build với
  `docker compose build --build-arg INSTALL_DEEP_MODELS=0`.
- Dự báo chạy bất đồng bộ: Backend trả HTTP 202, Worker chạy model, giao diện tự hỏi trạng thái cho đến khi xong.

### Cách 2: Chạy trực tiếp không dùng Docker

Yêu cầu: Python 3.11+, Node.js 20+, PostgreSQL và Redis đang chạy trên máy (hoặc dùng `DATABASE_URL` của Neon.tech / Supabase).

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-backend.txt
cp .env.example .env              # đổi DB_HOST=localhost, REDIS_URL=redis://localhost:6379/0
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

# Celery Worker (terminal khác, cùng virtualenv)
celery -A core worker -Q inference,default --concurrency=1 --pool=solo

# Frontend (terminal khác)
cd frontend
npm install
npm run dev
```

Không muốn chạy Redis + Celery: đặt `EXECUTION_ASYNC_MODE=false` trong `backend/.env`, Backend sẽ chạy model ngay trong request.

### Bật N-BEATSx và TFT

LightGBM chạy được ngay. N-BEATSx (notebook 05) và TFT (notebook 06) cần thêm thư viện và trọng số:

```bash
cd backend
pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-ml.txt

# Đưa trọng số từ file ZIP mà notebook 05/06 xuất ra vào model_cache/
python manage.py publish_deep_models --nbeatsx NF_NBEATSx_xxx.zip --tft TFT_14d_xxx.zip

# Thêm --push (cần HF_TOKEN có quyền ghi) để đẩy lên HF_MODEL_REPO;
# khi đó các máy khác tự tải trọng số, không cần ZIP.
```

Với Docker, chạy lệnh trên trong container `worker` và mount thư mục chứa ZIP (ví dụ `docker compose run --rm -v <thư mục ZIP>:/zips worker python manage.py publish_deep_models --nbeatsx /zips/... --tft /zips/...`).

### Biến môi trường quan trọng (`backend/.env`)

| Biến | Ý nghĩa |
|---|---|
| `DATABASE_URL` | Chuỗi kết nối PostgreSQL Cloud; để trống thì dùng `DB_HOST`, `DB_NAME`... |
| `REDIS_URL` | Redis cho cache, hàng đợi Celery, trạng thái tác vụ |
| `HF_TOKEN` | Chỉ cần khi repo Hugging Face private hoặc khi `--push` |
| `INFERENCE_MODE` | `LOCAL` (mặc định) hoặc `REMOTE` (gửi sang Colab Worker qua `COLAB_WORKER_URL`) |
| `YOUTUBE_API_KEY` | Khóa YouTube Data API v3 cho Level 2 (Tư vấn kênh). Để trống thì hồ sơ kênh là dữ liệu **mô phỏng** |
| `EXECUTION_ASYNC_MODE` | `false` để chạy dự báo đồng bộ, không cần Celery |

### Kiểm tra

```bash
cd backend && python manage.py test   # test Backend (2 test so khớp notebook tự bỏ qua nếu chưa có torch/trọng số)
cd frontend && npm run lint && npm run build
```

Chi tiết giao diện và luật kiểm tra đầu vào của từng model: xem `frontend/README.md`.
