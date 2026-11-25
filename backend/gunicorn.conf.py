import multiprocessing
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# Số lượng Web Worker linh hoạt theo ENV hoặc CPU (mặc định 2-4 worker cho môi trường container)
workers = int(os.getenv("GUNICORN_WORKERS", min(4, multiprocessing.cpu_count() * 2 + 1)))
worker_class = "sync"
threads = int(os.getenv("GUNICORN_THREADS", "2"))

# BẮT BUỘC True: Nạp ứng dụng và Gold Parquet 1 lần ở Master Process trước khi fork,
# tận dụng Linux Copy-on-Write (CoW) để chia sẻ RAM giữa các Web Worker.
preload_app = True

# Timeout & Keep-Alive tối ưu sau Load Balancer / Nginx
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = 30
keepalive = 5

# Tự động khởi động lại worker sau N request để chống rò rỉ bộ nhớ dài hạn
max_requests = 1000
max_requests_jitter = 100

# Ghi log chuẩn ra stdout/stderr cho Docker
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()