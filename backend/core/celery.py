import os
from celery import Celery
from core.policies.policy_loader import get_policies

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

app = Celery("yt_trend_forecaster")
app.config_from_object("django.conf:settings", namespace="CELERY")

policies = get_policies()

app.conf.update(
    task_default_queue="default",
    task_routes={
        "apps.reports_l1.tasks.*": {"queue": "inference"},
    },
    # Đảm bảo worker chỉ nhận 1 tác vụ nặng tại một thời điểm và chỉ ack sau khi hoàn thành
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=policies.get("execution_policy.task_soft_time_limit_sec", 90),
    task_time_limit=policies.get("execution_policy.task_hard_time_limit_sec", 120),
    result_expires=3600,
)

app.autodiscover_tasks()