import json
import logging
import threading
import time
from typing import Any, Dict, Tuple

from django.conf import settings
import redis

from core.policies.policy_loader import get_policies

logger = logging.getLogger(__name__)


class ColabCircuitBreaker:
    """
    Cầu dao tự ngắt (Circuit Breaker) bảo vệ hệ thống khi đường hầm Google Colab Worker gián đoạn:
    - CLOSED: Hoạt động bình thường, cho phép gọi Remote Colab Worker.
    - OPEN: Ngắt mạch tức thì (0ms) sang LOCAL sau `failure_threshold` lần lỗi liên tiếp.
    - HALF_OPEN: Sau `recovery_timeout_sec`, cho phép 1 request thăm dò sức khỏe Colab.
    Trạng thái được lưu tập trung trên Redis để đồng bộ giữa tất cả các Web & Celery Worker.
    """

    STATE_CLOSED = "CLOSED"
    STATE_OPEN = "OPEN"
    STATE_HALF_OPEN = "HALF_OPEN"

    _local_lock = threading.Lock()
    _local_fallback_state: Dict[str, Any] = {
        "state": STATE_CLOSED,
        "failure_count": 0,
        "opened_at": 0.0,
        "last_error": None,
        "updated_at": 0.0,
    }

    def __init__(self):
        policies = get_policies()
        self.failure_threshold: int = int(
            policies.get("remote_inference.circuit_breaker.failure_threshold", 3)
        )
        self.recovery_timeout_sec: int = int(
            policies.get("remote_inference.circuit_breaker.recovery_timeout_sec", 60)
        )
        self.redis_key: str = str(
            policies.get("remote_inference.circuit_breaker.redis_state_key", "yt_trend:cb:colab_worker")
        )
        self._redis_client: redis.Redis | None = None

    def _get_redis(self) -> redis.Redis | None:
        if self._redis_client is None:
            try:
                self._redis_client = redis.from_url(
                    settings.REDIS_URL,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                    decode_responses=True,
                )
            except Exception:
                self._redis_client = None
        return self._redis_client

    def _read_state(self) -> Dict[str, Any]:
        client = self._get_redis()
        if client is not None:
            try:
                raw = client.get(self.redis_key)
                if raw:
                    data = json.loads(raw)
                    if isinstance(data, dict) and "state" in data:
                        return data
                return {
                    "state": self.STATE_CLOSED,
                    "failure_count": 0,
                    "opened_at": 0.0,
                    "last_error": None,
                    "updated_at": time.time(),
                }
            except Exception as exc:
                logger.debug("Redis CircuitBreaker fallback sang memory cục bộ: %s", exc)

        with self._local_lock:
            return dict(self._local_fallback_state)

    def _write_state(self, state_dict: Dict[str, Any]) -> None:
        state_dict["updated_at"] = time.time()
        client = self._get_redis()
        if client is not None:
            try:
                # Giữ state trên Redis tối đa 24 giờ
                client.set(self.redis_key, json.dumps(state_dict), ex=86400)
                return
            except Exception as exc:
                logger.debug("Không thể ghi CircuitBreaker state lên Redis: %s", exc)

        with self._local_lock:
            self._local_fallback_state.update(state_dict)

    def allow_request(self) -> Tuple[bool, str]:
        """
        Kiểm tra xem request hiện tại có được phép gọi sang Colab Worker hay không.
        Trả về `(allowed: bool, current_state: str)`.
        """
        data = self._read_state()
        current_state = data.get("state", self.STATE_CLOSED)

        if current_state == self.STATE_CLOSED:
            return True, self.STATE_CLOSED

        if current_state == self.STATE_OPEN:
            opened_at = float(data.get("opened_at", 0.0))
            elapsed = time.time() - opened_at
            if elapsed >= self.recovery_timeout_sec:
                # Hết thời gian chờ phục hồi -> chuyển sang HALF_OPEN để thăm dò 1 request
                data["state"] = self.STATE_HALF_OPEN
                self._write_state(data)
                logger.info(
                    "CircuitBreaker [%s] chuyển sang HALF_OPEN sau %.1fs chờ phục hồi.",
                    self.redis_key,
                    elapsed,
                )
                return True, self.STATE_HALF_OPEN
            return False, self.STATE_OPEN

        # HALF_OPEN: cho phép request thăm dò đi qua
        return True, self.STATE_HALF_OPEN

    def record_success(self) -> None:
        """Ghi nhận Colab Worker phản hồi thành công -> đóng mạch (CLOSED)."""
        data = self._read_state()
        if data.get("state") != self.STATE_CLOSED or data.get("failure_count", 0) > 0:
            logger.info("CircuitBreaker [%s] phục hồi thành công -> CLOSED.", self.redis_key)
        self._write_state(
            {
                "state": self.STATE_CLOSED,
                "failure_count": 0,
                "opened_at": 0.0,
                "last_error": None,
            }
        )

    def record_failure(self, error_message: str) -> None:
        """Ghi nhận 1 lần gọi Colab Worker thất bại -> mở mạch (OPEN) nếu đạt ngưỡng."""
        data = self._read_state()
        prev_state = data.get("state", self.STATE_CLOSED)
        failure_count = int(data.get("failure_count", 0)) + 1

        if prev_state == self.STATE_HALF_OPEN or failure_count >= self.failure_threshold:
            logger.warning(
                "CircuitBreaker [%s] NGẮT MẠCH -> OPEN (failures=%d/%d, error=%s)",
                self.redis_key,
                failure_count,
                self.failure_threshold,
                error_message,
            )
            self._write_state(
                {
                    "state": self.STATE_OPEN,
                    "failure_count": failure_count,
                    "opened_at": time.time(),
                    "last_error": error_message[:500],
                }
            )
        else:
            self._write_state(
                {
                    "state": self.STATE_CLOSED,
                    "failure_count": failure_count,
                    "opened_at": 0.0,
                    "last_error": error_message[:500],
                }
            )

    def reset(self) -> Dict[str, Any]:
        """Đặt lại thủ công trạng thái cầu dao về CLOSED."""
        state = {
            "state": self.STATE_CLOSED,
            "failure_count": 0,
            "opened_at": 0.0,
            "last_error": None,
        }
        self._write_state(state)
        return self.get_diagnostics()

    def get_diagnostics(self) -> Dict[str, Any]:
        data = self._read_state()
        state = data.get("state", self.STATE_CLOSED)
        opened_at = float(data.get("opened_at", 0.0))
        retry_after_sec = 0
        if state == self.STATE_OPEN and opened_at > 0:
            retry_after_sec = max(0, int(self.recovery_timeout_sec - (time.time() - opened_at)))
        return {
            "state": state,
            "failure_count": int(data.get("failure_count", 0)),
            "failure_threshold": self.failure_threshold,
            "recovery_timeout_sec": self.recovery_timeout_sec,
            "retry_after_sec": retry_after_sec,
            "last_error": data.get("last_error"),
        }