# Frontend: YT Trend Forecaster

React 19, Vite, React Router, Recharts và Axios. Giao diện tiếng Việt dùng API Django để dự báo lượt xem, theo dõi xu hướng, so sánh model và tư vấn ngách YouTube.

## Chạy phát triển

```bash
cd frontend
npm install
cp .env.example .env.local   # tùy chọn
npm run dev                  # http://localhost:5173
```

Vite chuyển tiếp `/api/*` tới Django (`VITE_PROXY_TARGET`, mặc định `http://localhost:8000`). Khi build riêng, đặt `VITE_API_BASE_URL` thành địa chỉ gốc của Backend rồi chạy `npm run build`.

## Các trang

| Route | Chức năng | API chính |
|---|---|---|
| `/login`, `/register` | Đăng nhập, đăng ký và quản lý phiên JWT | `/api/v1/auth/login/`, `/register/`, `/refresh/`, `/logout/` |
| `/reports` | Tạo, xem và xóa báo cáo | `/api/v1/reports/list/` |
| `/reports/:id` | Chọn chủ đề/model, chạy dự báo, theo dõi tiến độ, xem/xóa kết quả | `/research/`, `/items/{id}/status/`, `/items/{id}/series/` |
| `/topics` | Tìm và lọc danh mục CATEGORY/TAG trong Gold | `/api/v1/reports/topics/` |
| `/trends` | Xếp hạng đà tăng, xem nhãn nóng/đỉnh và nhịp bùng nổ ước lượng | `/api/v1/reports/topics/trends/` |
| `/models` | So sánh sai số các model đã publish với LastValue | `/api/v1/reports/models/` |
| `/advisor` | Phân tích kênh, gợi ý ngách theo từ khóa, xem/xóa lịch sử | `/api/v1/advisor/*` |
| `/profile` | Cập nhật hồ sơ và xem quota | `/api/v1/auth/profile/` |

Thanh điều hướng hiển thị trạng thái Backend từ `/api/v1/health/`. Endpoint nạp lại model `/api/v1/system/reload-artifacts/` dùng system key nên không được gọi từ trình duyệt.

## Dự báo

Ba model chạy độc lập; kết quả không được trộn hoặc ensemble. Tất cả giới hạn tối đa 14 ngày.

| Model | Cách dự báo | Điều kiện chọn ngày bắt đầu |
|---|---|---|
| `LGBM_14DAY` | Đệ quy từng ngày, dùng LightGBM và đặc trưng cửa sổ trượt | Ít nhất 30 ngày lịch sử; khoảng trống từ ngày có dữ liệu cuối không quá 60 ngày |
| `NBEATSX_14DAY` | Dự báo trực tiếp cả chân trời từ lịch sử và biến ngoại sinh | Ít nhất 140 ngày, độ phủ ≥ 90%, chủ đề còn dữ liệu sát mốc; không dự báo vượt khoảng trống |
| `TFT_14DAY` | Dự báo trực tiếp đa chân trời bằng Temporal Fusion Transformer | Cùng điều kiện với N-BEATSx |

Backend kiểm tra lại mọi đầu vào trước khi nhận yêu cầu. Model khác LightGBM chỉ được bật trong form khi API so sánh xác nhận model đã publish. Nếu yêu cầu chạy bất đồng bộ, frontend nhận HTTP 202 và polling trạng thái theo nhịp Backend; cần Redis và Celery worker. Có thể đặt `EXECUTION_ASYNC_MODE=false` để chạy đồng bộ.

Kết quả gồm KPI, đường lịch sử/dự báo, dải dự báo nếu model cung cấp, phân tích mùa vụ theo thứ, độ dốc xu hướng, triển vọng bùng nổ và sai số đánh giá ngoài mẫu. Người dùng có thể đổi khoảng lịch sử và độ chi tiết ngày/tuần. Kỳ đánh giá chung được hiển thị từ dữ liệu Backend, không dùng holdout để chọn tham số.

## Tư vấn kênh

Trang Advisor gọi YouTube Data API v3 nếu Backend có `YOUTUBE_API_KEY`; khi không có key, Backend có thể trả hồ sơ mô phỏng và giao diện gắn nhãn nguồn này. Gợi ý ngách bằng từ khóa dùng dữ liệu Gold, không gọi YouTube API. API giới hạn tốc độ; kết quả phân tích được lưu vào lịch sử người dùng.

## Kiểm tra giao diện

```bash
npm run lint
npm run build
```
