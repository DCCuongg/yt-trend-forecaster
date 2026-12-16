import logging
import os
import sys
from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


def _warmup_celery_child(**kwargs):
    """Load native ML libraries after Celery forks its worker process."""
    from core.policies.policy_loader import get_policies
    from apps.reports_l1.services.model_registry import ModelRegistry

    policies = get_policies()
    registry = ModelRegistry()
    if policies.get("model_registry.warmup_on_startup", True):
        try:
            registry.warmup()
        except Exception as exc:
            logger.warning("ModelRegistry warmup in Celery child failed; it will retry on demand: %s", exc)
    if policies.get("model_registry.hot_reload.enabled", True):
        try:
            registry.start_pubsub_listener()
        except Exception as exc:
            logger.warning("Could not start artifact listener in Celery child: %s", exc)

# Các lệnh CLI quản trị không cần nạp mô hình ML hay mở luồng Pub/Sub nền
SKIP_WARMUP_COMMANDS = {
    "makemigrations",
    "migrate",
    "collectstatic",
    "createsuperuser",
    "changepassword",
    "check",
    "test",
    "shell",
    "dbshell",
    "wait_for_db",
    "showmigrations",
    "publish_deep_models",
}


class ReportsL1Config(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.reports_l1"
    verbose_name = "Dự báo Xu hướng & Báo cáo Thị trường (Level 1)"

    def ready(self):
        # `runserver` có autoreloader: tiến trình cha (không có RUN_MAIN) chỉ theo dõi file,
        # chỉ tiến trình con (RUN_MAIN=true) mới phục vụ request -> chỉ nạp model ở tiến trình con.
        if "runserver" in sys.argv and os.environ.get("RUN_MAIN") != "true" and "--noreload" not in sys.argv:
            return

        if any(cmd in sys.argv for cmd in SKIP_WARMUP_COMMANDS):
            return

        from core.policies.policy_loader import get_policies
        from apps.reports_l1.services.model_registry import ModelRegistry

        policies = get_policies()
        registry = ModelRegistry()

        # Celery's prefork children must load LightGBM/OpenMP after fork.
        # Loading the native Booster in the master can deadlock predict() in a child.
        running_celery_worker = (
            getattr(settings, "PROCESS_ROLE", "web") == "worker"
            and "worker" in sys.argv
            and "celery" in os.path.basename(sys.argv[0] if sys.argv else "")
        )
        if running_celery_worker:
            from celery.signals import worker_process_init

            worker_process_init.connect(_warmup_celery_child, weak=False)
            return

        # 1. Warmup Model & Gold Parquet vào RAM theo PROCESS_ROLE (Bài toán 1 & 6)
        if policies.get("model_registry.warmup_on_startup", True):
            try:
                registry.warmup()
            except Exception as exc:
                logger.warning(
                    "Warmup ModelRegistry khi khởi động gặp sự cố (sẽ tự thử nạp lại khi có request): %s",
                    exc,
                )

        # 2. Lắng nghe kênh Redis Pub/Sub để Zero-Downtime Hot Reload (Bài toán 5)
        # Với Gunicorn `preload_app=True`, ready() chạy ở master TRƯỚC khi fork: luồng nền không
        # sống sót qua fork, nên listener được khởi động trong hook `post_fork` (gunicorn.conf.py).
        running_gunicorn = "gunicorn" in os.path.basename(sys.argv[0] if sys.argv else "")
        if policies.get("model_registry.hot_reload.enabled", True) and not running_gunicorn:
            try:
                registry.start_pubsub_listener()
            except Exception as exc:
                logger.warning("Không thể khởi chạy Redis Pub/Sub listener cho Hot-Reload: %s", exc)
