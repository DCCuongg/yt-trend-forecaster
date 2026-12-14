import logging
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsOwner
from core.policies.policy_loader import get_policies
from .models import MarketResearchItem, TrendReport
from .serializers import (
    MarketResearchItemCreateSerializer,
    MarketResearchItemDetailSerializer,
    MarketResearchItemSummarySerializer,
    TrendReportDetailSerializer,
    TrendReportListSerializer,
)
from .services.model_registry import ModelRegistry
from .services.series_stitcher import SeriesStitcherService
from .services.status_tracker import StatusTracker
from .tasks import execute_forecast_task, run_market_research_pipeline

logger = logging.getLogger(__name__)


class TrendReportViewSet(viewsets.ModelViewSet):
    """
    CRUD Báo cáo Phân tích Xu hướng của Người dùng:
    - `list`: Dùng `TrendReportListSerializer` + SQL `annotate(Count)` (loại bỏ JSONB, triệt tiêu N+1).
    - `retrieve`: Dùng `TrendReportDetailSerializer` + `prefetch_related` + Lazy Series Hydration.
    """

    permission_classes = [permissions.IsAuthenticated, IsOwner]

    def get_queryset(self):
        base_qs = TrendReport.objects.filter(user=self.request.user)
        if self.action == "list":
            return base_qs.annotate(
                item_count=Count("research_items", distinct=True),
                success_count=Count(
                    "research_items",
                    filter=Q(research_items__status=MarketResearchItem.ExecutionStatus.SUCCESS),
                    distinct=True,
                ),
            ).order_by("-created_at", "-id")  # GROUP BY bỏ Meta.ordering -> phân trang không ổn định
        return base_qs.prefetch_related(
            Prefetch(
                "research_items",
                queryset=MarketResearchItem.objects.order_by("-created_at"),
            )
        )

    def get_serializer_class(self):
        if self.action == "list":
            return TrendReportListSerializer
        return TrendReportDetailSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class MarketResearchItemViewSet(viewsets.ModelViewSet):
    """
    Quản lý và thực thi bất đồng bộ các lệnh nghiên cứu / dự báo thị trường.
    Không cho PUT/PATCH: kết quả dự báo chỉ do Worker ghi (chống sửa kết quả / chuyển item
    sang báo cáo của người khác).
    """

    permission_classes = [permissions.IsAuthenticated, IsOwner]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return MarketResearchItem.objects.select_related("report").filter(
            report__user=self.request.user
        )

    def get_serializer_class(self):
        if self.action == "create":
            return MarketResearchItemCreateSerializer
        if self.action == "list":
            return MarketResearchItemSummarySerializer
        return MarketResearchItemDetailSerializer

    def create(self, request, *args, **kwargs):
        user = request.user
        # Kiểm tra quyền sở hữu báo cáo TRƯỚC khi validate chủ đề (không lộ thông tin cho báo cáo người khác)
        try:
            report_id = int(request.data.get("report"))
        except (TypeError, ValueError):
            return Response({"report": ["Trường 'report' phải là ID báo cáo (số nguyên)."]}, status=status.HTTP_400_BAD_REQUEST)
        report = get_object_or_404(TrendReport, id=report_id, user=user)
        serializer = MarketResearchItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        force_refresh = bool(serializer.validated_data.pop("force_refresh", False))

        # 1. Khóa nguyên tử 1 lượt Quota ở tầng PostgreSQL (Bài toán 2)
        if not user.reserve_quota():
            return Response(
                {
                    "detail": "Hạn mức (Quota) dự báo của bạn đã hết. Vui lòng liên hệ quản trị viên.",
                    "prediction_quota": user.prediction_quota,
                    "used_quota": user.used_quota,
                    "remaining_quota": 0,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # 2. Tạo bản ghi ở trạng thái PENDING
        research_item = serializer.save(
            report=report,
            status=MarketResearchItem.ExecutionStatus.PENDING,
        )

        policies = get_policies()
        async_mode = bool(policies.get("execution_policy.async_mode", True))
        tracker = StatusTracker()
        tracker.set_status(
            item_id=research_item.id,
            status="PENDING",
            progress=5,
            stage_message="Đã tiếp nhận yêu cầu vào hàng đợi suy luận...",
        )

        # 3A. Luồng Bất đồng bộ chuẩn Production (HTTP 202 Accepted)
        if async_mode:
            try:
                async_task = execute_forecast_task.delay(
                    research_item.id,
                    force_refresh=force_refresh,
                )
                task_id = getattr(async_task, "id", None)
            except Exception as broker_exc:
                # Nếu Redis Broker gặp sự cố không thể đẩy task -> hoàn trả Quota ngay lập tức
                logger.exception("Không thể đẩy task vào Celery Broker: %s", broker_exc)
                research_item.status = MarketResearchItem.ExecutionStatus.FAILED
                research_item.error_message = f"Lỗi hàng đợi tác vụ: {broker_exc}"
                research_item.save(update_fields=["status", "error_message", "updated_at"])
                user.refund_quota()
                return Response(
                    {
                        "detail": "Hệ thống hàng đợi đang gián đoạn, đã hoàn trả lượt Quota của bạn.",
                        "remaining_quota": user.remaining_quota,
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            poll_interval_ms = tracker.get_recommended_poll_interval_ms(1)
            payload = {
                "id": research_item.id,
                "task_id": task_id,
                "report": report.id,
                "topic_name": research_item.topic_name,
                "target_date": str(research_item.target_date),
                "model_type": research_item.model_type,
                "horizon_days": research_item.horizon_days,
                "status": research_item.status,
                "status_url": f"/api/v1/reports/items/{research_item.id}/status/",
                "series_url": f"/api/v1/reports/items/{research_item.id}/series/",
                "remaining_quota": user.remaining_quota,
            }
            response = Response(payload, status=status.HTTP_202_ACCEPTED)
            response["X-Poll-Interval-Ms"] = str(poll_interval_ms)
            return response

        # 3B. Luồng Đồng bộ dự phòng (khi EXECUTION_ASYNC_MODE=False)
        run_market_research_pipeline(
            research_item_id=research_item.id,
            force_refresh=force_refresh,
        )
        research_item.refresh_from_db()
        if research_item.status == MarketResearchItem.ExecutionStatus.FAILED:
            return Response(
                {
                    "detail": "Quá trình suy luận thất bại.",
                    "error": research_item.error_message,
                    "item": MarketResearchItemSummarySerializer(research_item).data,
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            MarketResearchItemDetailSerializer(research_item).data,
            status=status.HTTP_201_CREATED,
        )


class MarketResearchItemStatusView(APIView):
    """
    Endpoint siêu nhẹ `GET /api/v1/reports/items/<int:pk>/status/` (Bài toán 7):
    - Đọc trạng thái tác vụ trực tiếp từ Redis Hash (< 2ms, 0 SQL query trên hot-path).
    - Đính kèm header `X-Poll-Interval-Ms` tăng dần (1000ms -> 2000ms -> 4000ms).
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int, *args, **kwargs):
        tracker = StatusTracker()
        redis_status = tracker.get_status(pk)

        # Kiểm tra quyền sở hữu nhẹ qua bảng quan hệ mà không tải cột JSONB `forecast_result`
        item_meta = (
            MarketResearchItem.objects.filter(pk=pk, report__user=request.user)
            .values("id", "report_id", "status", "error_message", "execution_duration_ms")
            .first()
        )
        if not item_meta:
            return Response(
                {"detail": "Không tìm thấy hạng mục nghiên cứu thị trường."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if redis_status is not None:
            # Đồng bộ trạng thái cuối cùng từ DB nếu Redis chưa kịp cập nhật
            db_status = item_meta["status"]
            if db_status in {
                MarketResearchItem.ExecutionStatus.SUCCESS,
                MarketResearchItem.ExecutionStatus.FAILED,
            } and redis_status["status"] not in {"COMPLETED", "SUCCESS", "FAILED"}:
                redis_status["status"] = "COMPLETED" if db_status == "SUCCESS" else "FAILED"
                redis_status["progress"] = 100
                redis_status["next_poll_interval_ms"] = 0

            response = Response(
                {
                    **redis_status,
                    "report_id": item_meta["report_id"],
                    "execution_duration_ms": item_meta["execution_duration_ms"],
                    "series_url": f"/api/v1/reports/items/{pk}/series/",
                },
                status=status.HTTP_200_OK,
            )
            response["X-Poll-Interval-Ms"] = str(redis_status["next_poll_interval_ms"])
            return response

        # Fallback khi key trên Redis đã hết hạn (sau 1 giờ)
        db_status = item_meta["status"]
        normalized_status = "COMPLETED" if db_status == MarketResearchItem.ExecutionStatus.SUCCESS else db_status
        is_terminal = normalized_status in {"COMPLETED", "FAILED"}
        poll_ms = 0 if is_terminal else tracker.get_recommended_poll_interval_ms(1)

        response = Response(
            {
                "item_id": pk,
                "report_id": item_meta["report_id"],
                "status": normalized_status,
                "progress": 100 if is_terminal else 10,
                "stage_message": None,
                "error_message": item_meta["error_message"],
                "execution_duration_ms": item_meta["execution_duration_ms"],
                "next_poll_interval_ms": poll_ms,
                "series_url": f"/api/v1/reports/items/{pk}/series/",
                "source": "database",
            },
            status=status.HTTP_200_OK,
        )
        response["X-Poll-Interval-Ms"] = str(poll_ms)
        return response


class MarketResearchItemSeriesView(APIView):
    """
    Endpoint tải lười chuỗi thời gian hợp nhất `GET /api/v1/reports/items/<int:pk>/series/` (Bài toán 8 & 9):
    - Nối liền mạch dữ liệu lịch sử (Parquet RAM) + dự báo (JSONB).
    - Hỗ trợ query params:
      * `granularity`: `auto` (mặc định) | `daily` | `weekly`
      * `historical_days`: số ngày quá khứ muốn ghép trước `target_date` (mặc định 30, tối đa 90)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int, *args, **kwargs):
        item = get_object_or_404(
            MarketResearchItem.objects.select_related("report"),
            pk=pk,
            report__user=request.user,
        )

        if item.status != MarketResearchItem.ExecutionStatus.SUCCESS or not item.forecast_result:
            return Response(
                {
                    "detail": "Chuỗi dự báo chưa sẵn sàng.",
                    "status": item.status,
                    "error_message": item.error_message,
                },
                status=status.HTTP_409_CONFLICT,
            )

        granularity = request.query_params.get("granularity", "auto")
        raw_hist_days = request.query_params.get("historical_days")
        historical_days = None
        if raw_hist_days is not None:
            try:
                historical_days = int(raw_hist_days)
            except ValueError:
                return Response(
                    {"detail": "Tham số 'historical_days' phải là số nguyên."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        stitcher = SeriesStitcherService()
        stitched_series = stitcher.build_unified_series(
            topic_name=item.topic_name,
            target_date_str=str(item.target_date),
            horizon_days=item.horizon_days,
            forecast_result=item.forecast_result,
            historical_days=historical_days,
            granularity=granularity,
        )

        return Response(
            {
                "id": item.id,
                "report": item.report_id,
                "model_type": item.model_type,
                "status": item.status,
                "execution_duration_ms": item.execution_duration_ms,
                "summary_metrics": item.get_summary_metrics(),
                "series": stitched_series,
            },
            status=status.HTTP_200_OK,
        )


class TopicCatalogView(APIView):
    """
    Endpoint `GET /api/v1/reports/topics/`:
    Trả về danh sách 116 chủ đề (CATEGORY & TAG) từ In-Memory Gold Parquet Index
    giúp Frontend hiển thị bộ lọc / gợi ý từ khóa tức thì (< 2ms).
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        topic_type = request.query_params.get("topic_type")
        search = request.query_params.get("search")

        registry = ModelRegistry()
        topics = registry.list_topics(topic_type=topic_type, search=search)

        return Response(
            {
                "count": len(topics),
                "results": topics,
            },
            status=status.HTTP_200_OK,
        )