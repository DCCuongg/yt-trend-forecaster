import logging
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded

from core.policies.policy_loader import get_policies
from apps.reports_l1.models import MarketResearchItem, TrendReport
from apps.reports_l1.services.inference_router import InferenceRouter
from apps.reports_l1.services.status_tracker import StatusTracker

logger = logging.getLogger(__name__)


def run_market_research_pipeline(research_item_id: int, force_refresh: bool = False) -> dict:
    """
    Hàm lõi thực thi suy luận cho 1 `MarketResearchItem`.
    Có thể chạy bất đồng bộ qua Celery Worker hoặc đồng bộ khi `execution_policy.async_mode=False`.
    """
    policies = get_policies()
    tracker = StatusTracker()

    try:
        item = MarketResearchItem.objects.select_related("report", "report__user").get(pk=research_item_id)
    except MarketResearchItem.DoesNotExist:
        logger.error("Không tìm thấy MarketResearchItem #%s để thực thi suy luận.", research_item_id)
        return {"status": "NOT_FOUND", "item_id": research_item_id}

    # Chuyển sang PROCESSING
    item.status = MarketResearchItem.ExecutionStatus.PROCESSING
    item.save(update_fields=["status", "updated_at"])
    tracker.set_status(
        item_id=item.id,
        status="PROCESSING",
        progress=25,
        stage_message="Đang trích xuất đặc trưng & định tuyến suy luận...",
    )

    try:
        router = InferenceRouter()
        result_json, duration_ms = router.execute_forecast(
            topic_name=item.topic_name,
            target_date_str=str(item.target_date),
            horizon_days=item.horizon_days,
            model_type=item.model_type,
            force_refresh=force_refresh,
        )

        tracker.set_status(
            item_id=item.id,
            status="PROCESSING",
            progress=85,
            stage_message="Đang lưu kết quả chuỗi thời gian vào PostgreSQL...",
        )

        item.forecast_result = result_json
        item.execution_duration_ms = duration_ms
        item.status = MarketResearchItem.ExecutionStatus.SUCCESS
        item.error_message = None
        item.save(
            update_fields=[
                "forecast_result",
                "execution_duration_ms",
                "status",
                "error_message",
                "updated_at",
            ]
        )

        # Chuyển trạng thái Báo cáo cha từ DRAFT -> READY khi có ít nhất 1 mục thành công
        if item.report.status == TrendReport.Status.DRAFT:
            item.report.status = TrendReport.Status.READY
            item.report.save(update_fields=["status", "updated_at"])

        tracker.set_status(
            item_id=item.id,
            status="COMPLETED",
            progress=100,
            stage_message="Hoàn tất dự báo xu hướng.",
        )
        return {
            "status": "COMPLETED",
            "item_id": item.id,
            "duration_ms": duration_ms,
        }

    except SoftTimeLimitExceeded as exc:
        err_msg = "Tác vụ suy luận vượt quá giới hạn thời gian xử lý cho phép (SoftTimeLimitExceeded)."
        logger.error("Item #%s timeout: %s", item.id, exc)
        _handle_execution_failure(item, tracker, policies, err_msg)
        return {"status": "FAILED", "item_id": item.id, "error": err_msg}

    except Exception as exc:
        err_msg = str(exc)
        logger.exception("Suy luận thất bại cho MarketResearchItem #%s", item.id)
        _handle_execution_failure(item, tracker, policies, err_msg)
        return {"status": "FAILED", "item_id": item.id, "error": err_msg}


def _handle_execution_failure(
    item: MarketResearchItem,
    tracker: StatusTracker,
    policies,
    err_msg: str,
) -> None:
    item.status = MarketResearchItem.ExecutionStatus.FAILED
    item.error_message = err_msg[:2000]
    item.save(update_fields=["status", "error_message", "updated_at"])

    tracker.set_status(
        item_id=item.id,
        status="FAILED",
        progress=100,
        stage_message="Quá trình dự báo gặp lỗi.",
        error_message=err_msg[:500],
    )

    # Hoàn trả nguyên tử 1 lượt Quota nếu chính sách bật (Bài toán 2)
    if policies.get("execution_policy.refund_quota_on_failure", True):
        try:
            item.report.user.refund_quota()
            logger.info("Đã hoàn trả 1 lượt Quota cho user %s (item #%s).", item.report.user.username, item.id)
        except Exception as refund_exc:
            logger.error("Lỗi hoàn trả Quota cho user #%s: %s", item.report.user_id, refund_exc)


@shared_task(bind=True, name="apps.reports_l1.tasks.execute_forecast_task")
def execute_forecast_task(self, research_item_id: int, force_refresh: bool = False) -> dict:
    """Celery Worker entrypoint chạy trên queue `inference`."""
    return run_market_research_pipeline(
        research_item_id=research_item_id,
        force_refresh=force_refresh,
    )