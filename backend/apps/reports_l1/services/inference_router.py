import copy
import logging
import time
from typing import Any, Dict, Tuple

from django.conf import settings
from django.core.cache import cache
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from core.policies.policy_loader import get_policies
from .circuit_breaker import ColabCircuitBreaker
from .local_predictor import LocalTrendPredictor
from .predictor_factory import get_predictor

logger = logging.getLogger(__name__)


class InferenceRouter:
    """
    Bộ định tuyến suy luận Hybrid (Local & Remote Colab) chuẩn Production:
    1. Kiểm tra Distributed Forecast Cache trên Redis (TTL 24h) -> trả về trong < 5ms nếu hit.
    2. Nếu chế độ REMOTE & có `COLAB_WORKER_URL`:
       - Kiểm tra trạng thái `ColabCircuitBreaker` trên Redis.
       - Nếu OPEN -> định tuyến thẳng sang LOCAL trong 0ms (không treo chờ timeout).
       - Nếu CLOSED / HALF-OPEN -> gọi Colab Worker với connect_timeout=3s & retry/backoff.
       - Nếu Colab lỗi -> ghi nhận vào Circuit Breaker & tự động fallback sang LOCAL.
    3. Lưu kết quả lên Redis Cache theo chính sách `forecast_cache`.
    """

    def __init__(
        self,
        local_predictor: LocalTrendPredictor | None = None,
        circuit_breaker: ColabCircuitBreaker | None = None,
    ):
        self.local_predictor = local_predictor or LocalTrendPredictor()
        self.circuit_breaker = circuit_breaker or ColabCircuitBreaker()
        self.policies = get_policies()

    def _predict_local(self, topic_name: str, target_date_str: str, horizon_days: int, model_type: str) -> Dict[str, Any]:
        """LightGBM dùng `local_predictor` (cho phép tiêm khi test); N-BEATSx/TFT dùng bộ suy luận riêng."""
        predictor = self.local_predictor if model_type == "LGBM_14DAY" else get_predictor(model_type)
        return predictor.predict(
            topic_name=topic_name,
            target_date_str=target_date_str,
            horizon_days=horizon_days,
            model_type=model_type,
        )

    def _build_cache_key(
        self,
        topic_name: str,
        target_date_str: str,
        horizon_days: int,
        model_type: str,
    ) -> str:
        prefix = self.policies.get("forecast_cache.key_prefix", "yt_trend:forecast:v2")
        # Giữ nguyên hoa/thường: `Gaming` (CATEGORY) và `gaming` (TAG) là 2 chuỗi khác nhau.
        normalized_topic = "_".join(topic_name.strip().split())
        return f"{prefix}:{normalized_topic}:{target_date_str}:{horizon_days}:{model_type}"

    def _create_remote_session(self) -> requests.Session:
        max_retries = int(self.policies.get("remote_inference.max_retries", 2))
        backoff_factor = float(self.policies.get("remote_inference.backoff_factor", 0.5))

        retry_strategy = Retry(
            total=max_retries,
            connect=max_retries,
            read=1,
            backoff_factor=backoff_factor,
            status_forcelist=[502, 503, 504],
            allowed_methods=["POST"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session = requests.Session()
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def _normalize_remote_result(
        self,
        raw_result: Dict[str, Any],
        topic_name: str,
        target_date_str: str,
        horizon_days: int,
        model_type: str,
    ) -> Dict[str, Any]:
        """Chuẩn hóa JSON trả về từ Colab FastAPI Worker để đồng nhất với định dạng Local."""
        result = copy.deepcopy(raw_result)
        result.setdefault("topic_name", topic_name)
        result.setdefault("target_date", target_date_str)
        result.setdefault("model_type", model_type)
        result.setdefault("horizon_days", horizon_days)
        result["inference_source"] = "REMOTE"

        timeline = result.get("timeline") or []
        for point in timeline:
            ds_val = point.get("ds") or point.get("date")
            views_val = point.get("views") if point.get("views") is not None else point.get("predicted_views", 0)
            point["ds"] = ds_val
            point["date"] = ds_val
            point["views"] = int(round(float(views_val)))
            point["predicted_views"] = point["views"]

        if timeline and "summary" not in result:
            views_vals = [p["views"] for p in timeline]
            peak_pt = max(timeline, key=lambda x: x["views"])
            result["summary"] = {
                "total_predicted_views": int(sum(views_vals)),
                "average_daily_views": int(round(sum(views_vals) / len(views_vals))),
                "peak_views": peak_pt["views"],
                "peak_date": peak_pt["ds"],
            }
        return result

    def execute_forecast(
        self,
        topic_name: str,
        target_date_str: str,
        horizon_days: int,
        model_type: str = "LGBM_14DAY",
        force_refresh: bool = False,
    ) -> Tuple[Dict[str, Any], int]:
        start_time = time.perf_counter()

        cache_enabled = bool(self.policies.get("forecast_cache.enabled", True))
        cache_ttl = int(self.policies.get("forecast_cache.ttl_seconds", 86400))
        cache_on_fallback = bool(self.policies.get("forecast_cache.cache_on_fallback", False))
        cache_key = self._build_cache_key(topic_name, target_date_str, horizon_days, model_type)

        # 1. Tra cứu Distributed Forecast Cache trên Redis
        if cache_enabled and not force_refresh:
            try:
                cached_result = cache.get(cache_key)
                if isinstance(cached_result, dict) and cached_result.get("timeline"):
                    result = copy.deepcopy(cached_result)
                    result["cache_hit"] = True
                    duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
                    return result, duration_ms
            except Exception as exc:
                logger.warning("Lỗi đọc Forecast Cache từ Redis: %s", exc)

        mode = getattr(settings, "INFERENCE_MODE", "LOCAL").upper()
        colab_url = getattr(settings, "COLAB_WORKER_URL", "").strip().rstrip("/")
        fallback_used = False

        # 2. Định tuyến REMOTE (Colab Worker) hoặc LOCAL
        if mode == "REMOTE" and colab_url:
            allowed, cb_state = self.circuit_breaker.allow_request()
            if allowed:
                connect_timeout = float(self.policies.get("remote_inference.connect_timeout_sec", 3.0))
                read_timeout = float(self.policies.get("remote_inference.read_timeout_sec", 45.0))
                headers = {
                    "X-Worker-Key": getattr(settings, "COLAB_WORKER_KEY", ""),
                    "Content-Type": "application/json",
                }
                payload = {
                    "topic_name": topic_name,
                    "target_date": target_date_str,
                    "horizon_days": horizon_days,
                    "model_type": model_type,
                }
                try:
                    session = self._create_remote_session()
                    response = session.post(
                        f"{colab_url}/api/v1/predict",
                        json=payload,
                        headers=headers,
                        timeout=(connect_timeout, read_timeout),
                    )
                    response.raise_for_status()
                    raw_json = response.json()
                    self.circuit_breaker.record_success()
                    result = self._normalize_remote_result(
                        raw_json, topic_name, target_date_str, horizon_days, model_type
                    )
                except Exception as exc:
                    self.circuit_breaker.record_failure(str(exc))
                    fallback_used = True
                    result = self._predict_local(topic_name, target_date_str, horizon_days, model_type)
                    result["fallback_used"] = True
                    result["fallback_note"] = f"Remote Colab failed ({exc}); fallen back to Local"
            else:
                # Cầu dao đang OPEN -> đi thẳng sang LOCAL trong 0ms
                fallback_used = True
                result = self._predict_local(topic_name, target_date_str, horizon_days, model_type)
                result["fallback_used"] = True
                result["fallback_note"] = (
                    f"Colab CircuitBreaker is {cb_state}; routed immediately to Local"
                )
        else:
            result = self._predict_local(topic_name, target_date_str, horizon_days, model_type)

        result["cache_hit"] = False
        result.setdefault("fallback_used", False)

        # 3. Lưu kết quả lên Redis Cache theo chính sách
        if cache_enabled and (not fallback_used or cache_on_fallback):
            try:
                cache.set(cache_key, result, timeout=cache_ttl)
            except Exception as exc:
                logger.warning("Không thể ghi Forecast Cache vào Redis: %s", exc)

        duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
        return result, duration_ms