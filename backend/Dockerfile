FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
  build-essential \
  libpq-dev \
  curl \
  git \
  && rm -rf /var/lib/apt/lists/*

COPY requirements-backend.txt requirements-ml.txt /app/
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements-backend.txt

# N-BEATSx + TFT cần torch (bản CPU, ~1 GB). Đặt INSTALL_DEEP_MODELS=0 để bỏ qua: khi đó
# chỉ LightGBM chạy được, lệnh dự báo N-BEATSx/TFT sẽ thất bại và được hoàn quota.
ARG INSTALL_DEEP_MODELS=1
RUN if [ "$INSTALL_DEEP_MODELS" = "1" ]; then \
      pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-ml.txt; \
    fi

COPY . /app/
RUN mkdir -p /app/model_cache /app/staticfiles

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD curl -f http://localhost:8000/api/v1/health/ || exit 1

CMD ["sh", "-c", "python manage.py wait_for_db && python manage.py migrate --noinput && gunicorn core.wsgi:application -c gunicorn.conf.py"]