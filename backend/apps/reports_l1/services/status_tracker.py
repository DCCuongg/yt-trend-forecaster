import logging
import time
from typing import Any, Dict, List, Optional

from django.conf import settings
import redis

from core.policies.policy_loader import get_policies

logger = logging.getLogger(__name__)


class StatusTracker:
    """
    Bộ theo dõi trạng thái tác vụ bất đồng bộ trên Redis Hash (Bài toán 7):
    - Ghi/đọc trạng thái (`PENDING` -> `PROCESSING` -> `COMPLETED` / `FAILED`) + % tiến độ trong < 2ms.
    - Tự động tính chu kỳ polling lũy tiến (`X-Poll-Interval-Ms`: 1000ms -> 2000ms -> 4000ms)
      để giảm áp lực truy vấn từ trình duyệt Frontend.
    """

    def __init__(self):
        policies = get_policies()
        self.key_prefix: str = str(
            policies.get("status_tracking_policy.redis_key_prefix", "yt_trend:task_status")
        )
        self.ttl_seconds: int = int(
            policies.get("status_tracking_policy.status_ttl_seconds", 3600)
        )
        self.polling_backoff_ms: List[int] = list(
            policies.get("status_tracking_policy.polling_backoff_ms", [1000, 2000, 4000])
        )
        self._client: redis.Redis | None = None

    def _get_redis(self) -> redis.Redis | None:
        if self._client is None:
            try:
                self._client = redis.from_url(
                    settings.REDIS_URL,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                    decode_responses=True,
                )
            except Exception:
                self._client = None
        return self._client

    def _key(self, item_id: int) -> str:
        return f"{self.key_prefix}:{item_id}"

    def get_recommended_poll_interval_ms(self, poll_count: int = 1) -> int:
        idx = min(max(0, poll_count - 1), len(self.polling_backoff_ms) - 1)
        return int(self.polling_backoff_ms[idx])

    def set_status(
        self,
        item_id: int,
        status: str,
        progress: int = 0,
        stage_message: str = "",
        error_message: str = "",
    ) -> None:
        client = self._get_redis()
        if client is None:
            return

        key = self._key(item_id)
        mapping = {
            "item_id": str(item_id),
            "status": str(status),
            "progress": str(max(0, min(100, int(progress)))),
            "stage_message": str(stage_message or ""),
            "error_message": str(error_message or ""),
            "updated_at": str(time.time()),
        }
        try:
            pipe = client.pipeline()
            pipe.hset(key, mapping=mapping)
            pipe.hsetnx(key, "poll_count", "0")
            pipe.expire(key, self.ttl_seconds)
            pipe.execute()
        except Exception as exc:
            logger.debug("Không thể ghi StatusTracker lên Redis cho item %s: %s", item_id, exc)

    def get_status(self, item_id: int) -> Optional[Dict[str, Any]]:
        """
        Đọc trạng thái từ Redis Hash và tăng bộ đếm `poll_count` để tính `next_poll_interval_ms`.
        Trả về None nếu key chưa tồn tại hoặc đã hết TTL (caller sẽ fallback đọc DB).
        """
        client = self._get_redis()
        if client is None:
            return None

        key = self._key(item_id)
        try:
            raw_data = client.hgetall(key)
            if not raw_data or "status" not in raw_data:
                # Không HINCRBY trên key chưa tồn tại: sẽ tạo key "mồ côi" không có TTL trên Redis.
                return None
            new_poll_count = client.hincrby(key, "poll_count", 1)

            status_val = raw_data["status"]
            is_terminal = status_val in {"COMPLETED", "SUCCESS", "FAILED"}
            poll_interval = 0 if is_terminal else self.get_recommended_poll_interval_ms(int(new_poll_count))

            return {
                "item_id": int(item_id),
                "status": status_val,
                "progress": int(raw_data.get("progress", 0)),
                "stage_message": raw_data.get("stage_message") or None,
                "error_message": raw_data.get("error_message") or None,
                "poll_count": int(new_poll_count),
                "next_poll_interval_ms": poll_interval,
                "source": "redis",
            }
        except Exception as exc:
            logger.debug("Lỗi đọc StatusTracker từ Redis cho item %s: %s", item_id, exc)
            return None