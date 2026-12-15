import json
import logging
import time
import redis
from django.conf import settings
from django.db import connection
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import VerifySystemKey
from apps.reports_l1.services.model_registry import current_process_id
from core.policies.policy_loader import get_policies

logger = logging.getLogger(__name__)


class HealthCheckView(APIView):
    """
    Endpoint `GET /api/v1/health/`:
    Kiểm tra sức khỏe toàn diện PostgreSQL, Redis, ModelRegistry trên RAM và Circuit Breaker.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request, *args, **kwargs):
        overall_healthy = True
        checks = {}

        # 1. Kiểm tra PostgreSQL
        db_start = time.perf_counter()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1;")
                cursor.fetchone()
            checks["database"] = {
                "status": "UP",
                "latency_ms": round((time.perf_counter() - db_start) * 1000, 2),
            }
        except Exception as exc:
            overall_healthy = False
            checks["database"] = {"status": "DOWN", "error": str(exc)}

        # 2. Kiểm tra Redis
        redis_start = time.perf_counter()
        try:
            r = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
            r.ping()
            checks["redis"] = {
                "status": "UP",
                "latency_ms": round((time.perf_counter() - redis_start) * 1000, 2),
            }
        except Exception as exc:
            overall_healthy = False
            checks["redis"] = {"status": "DOWN", "error": str(exc)}

        # 3. Kiểm tra trạng thái ModelRegistry trên RAM
        try:
            from apps.reports_l1.services.model_registry import ModelRegistry

            registry = ModelRegistry()
            checks["model_registry"] = registry.get_status()
        except ImportError:
            checks["model_registry"] = {"status": "NOT_INITIALIZED"}
        except Exception as exc:
            checks["model_registry"] = {"status": "ERROR", "error": str(exc)}

        # 4. Kiểm tra Circuit Breaker của Colab Worker
        try:
            from apps.reports_l1.services.circuit_breaker import ColabCircuitBreaker

            cb = ColabCircuitBreaker()
            checks["colab_circuit_breaker"] = cb.get_diagnostics()
        except ImportError:
            checks["colab_circuit_breaker"] = {"state": "UNKNOWN"}
        except Exception as exc:
            checks["colab_circuit_breaker"] = {"state": "ERROR", "error": str(exc)}

        payload = {
            "status": "HEALTHY" if overall_healthy else "DEGRADED",
            "process_role": getattr(settings, "PROCESS_ROLE", "web"),
            "inference_mode": getattr(settings, "INFERENCE_MODE", "LOCAL"),
            "checks": checks,
        }
        return Response(
            payload,
            status=status.HTTP_200_OK if overall_healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class SystemReloadArtifactsView(APIView):
    """
    Endpoint nội bộ `POST /api/v1/system/reload-artifacts/`:
    Kích hoạt tải lại Model/Dataset mới nhất từ Hugging Face Hub và phát tín hiệu
    qua Redis Pub/Sub để toàn bộ Web Worker & Celery Worker hoán đổi con trỏ RAM không gián đoạn.
    """

    permission_classes = [VerifySystemKey]

    def post(self, request, *args, **kwargs):
        policies = get_policies()
        if not policies.get("model_registry.hot_reload.enabled", True):
            return Response(
                {"detail": "Chức năng Hot-Reload đang bị tắt trong optimization_policies.yaml."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        force_download = bool(request.data.get("force_download", True))
        channel = policies.get("model_registry.hot_reload.pubsub_channel", "yt_trend:artifact_reload")

        local_status = {}
        try:
            from apps.reports_l1.services.model_registry import ModelRegistry

            registry = ModelRegistry()
            local_status = registry.hot_reload(force_download=force_download)
        except ImportError:
            local_status = {"note": "ModelRegistry module chưa được nạp."}
        except Exception as exc:
            logger.exception("Hot-reload cục bộ thất bại")
            return Response(
                {"detail": "Nạp lại tài nguyên cục bộ thất bại.", "error": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # Phát tín hiệu qua Redis Pub/Sub cho các container/worker khác đang chạy song song
        subscribers_notified = 0
        try:
            r = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
            message = json.dumps(
                {
                    "action": "RELOAD_ARTIFACTS",
                    "force_download": force_download,
                    "origin": current_process_id(),
                    "triggered_at": time.time(),
                }
            )
            subscribers_notified = r.publish(channel, message)
        except Exception as exc:
            logger.warning("Không thể gửi thông báo Pub/Sub qua Redis: %s", exc)

        return Response(
            {
                "status": "RELOADED",
                "pubsub_channel": channel,
                "subscribers_notified": subscribers_notified,
                "local_registry": local_status,
            },
            status=status.HTTP_200_OK,
        )