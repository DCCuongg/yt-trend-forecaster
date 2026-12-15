import logging

from rest_framework import serializers

from core.policies.policy_loader import get_policies
from .models import MarketResearchItem, TrendReport
from .services.local_predictor import ForecastInputError
from .services.predictor_factory import MODEL_MAX_HORIZON, get_predictor
from .services.series_stitcher import SeriesStitcherService

logger = logging.getLogger(__name__)

# Chỉ các model đã có trọng số thật, kèm horizon tối đa đã huấn luyện.
# PROPHET_QUARTER / LSTM_YEAR chưa có model: trước đây bị định tuyến ngầm về LightGBM 14 ngày.
AVAILABLE_MODEL_HORIZONS = MODEL_MAX_HORIZON


class MarketResearchItemCreateSerializer(serializers.ModelSerializer):
    force_refresh = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = MarketResearchItem
        fields = (
            "id",
            "report",
            "topic_name",
            "target_date",
            "model_type",
            "horizon_days",
            "force_refresh",
        )
        read_only_fields = ("id",)

    def validate_topic_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Tên chủ đề/từ khóa không được để trống.")
        return cleaned

    def validate_horizon_days(self, value: int) -> int:
        if value < 1 or value > 365:
            raise serializers.ValidationError("Số ngày dự báo (horizon_days) phải nằm trong khoảng từ 1 đến 365.")
        return value

    def validate_model_type(self, value: str) -> str:
        if value not in AVAILABLE_MODEL_HORIZONS:
            raise serializers.ValidationError(
                f"Model '{value}' chưa được triển khai. Hiện chỉ hỗ trợ: {', '.join(AVAILABLE_MODEL_HORIZONS)}."
            )
        return value

    def validate(self, attrs):
        model_type = attrs.get("model_type", MarketResearchItem.ModelChoice.LGBM_14DAY)
        max_horizon = AVAILABLE_MODEL_HORIZONS[model_type]
        if not attrs.get("horizon_days"):
            attrs["horizon_days"] = max_horizon
        if attrs["horizon_days"] > max_horizon:
            raise serializers.ValidationError(
                {"horizon_days": f"Model {model_type} chỉ dự báo tối đa {max_horizon} ngày."}
            )

        # Kiểm tra chủ đề & mốc ngày ngay khi nhận request (trước khi trừ quota / đẩy Celery).
        try:
            checked = get_predictor(model_type).validate_request(
                attrs["topic_name"], str(attrs["target_date"]), attrs["horizon_days"]
            )
        except ForecastInputError as exc:
            field = "topic_name" if exc.code == "topic_not_found" else "target_date"
            raise serializers.ValidationError({field: exc.message})
        except Exception as exc:  # Gold chưa nạp được (HF Hub lỗi...): để Worker báo lỗi chi tiết
            logger.warning("Bỏ qua kiểm tra chủ đề vì không truy cập được Gold index: %s", exc)
        else:
            attrs["topic_name"] = checked["topic_name"]
        return attrs


class MarketResearchItemSummarySerializer(serializers.ModelSerializer):
    """
    Serializer tóm tắt cho từng hạng mục trong Báo cáo chi tiết (Bài toán 9):
    Không nhúng mảng chuỗi thời gian dài hạn; cung cấp KPI tổng hợp + link tải lười `/series/`.
    """

    summary_metrics = serializers.SerializerMethodField()
    has_hydrated_series = serializers.SerializerMethodField()
    series_url = serializers.SerializerMethodField()
    status_url = serializers.SerializerMethodField()

    class Meta:
        model = MarketResearchItem
        fields = (
            "id",
            "report",
            "topic_name",
            "target_date",
            "model_type",
            "horizon_days",
            "status",
            "summary_metrics",
            "has_hydrated_series",
            "series_url",
            "status_url",
            "error_message",
            "execution_duration_ms",
            "created_at",
            "updated_at",
        )
        # Kết quả dự báo chỉ do Worker ghi; client không được sửa report/status/forecast_result.
        read_only_fields = fields

    def get_summary_metrics(self, obj: MarketResearchItem) -> dict:
        return obj.get_summary_metrics()

    def get_has_hydrated_series(self, obj: MarketResearchItem) -> bool:
        return False

    def get_series_url(self, obj: MarketResearchItem) -> str:
        return f"/api/v1/reports/items/{obj.id}/series/"

    def get_status_url(self, obj: MarketResearchItem) -> str:
        return f"/api/v1/reports/items/{obj.id}/status/"


class MarketResearchItemDetailSerializer(MarketResearchItemSummarySerializer):
    """
    Serializer chi tiết đính kèm chuỗi thời gian hợp nhất (Historical Parquet + Forecast JSONB).
    """

    series = serializers.SerializerMethodField()

    class Meta(MarketResearchItemSummarySerializer.Meta):
        fields = MarketResearchItemSummarySerializer.Meta.fields + (
            "series",
            "forecast_result",
        )
        read_only_fields = fields

    def get_has_hydrated_series(self, obj: MarketResearchItem) -> bool:
        return obj.status == MarketResearchItem.ExecutionStatus.SUCCESS and bool(obj.forecast_result)

    def get_series(self, obj: MarketResearchItem) -> dict | None:
        if obj.status != MarketResearchItem.ExecutionStatus.SUCCESS or not obj.forecast_result:
            return None

        stitcher: SeriesStitcherService = self.context.get("stitcher") or SeriesStitcherService()
        historical_days = self.context.get("historical_days")
        granularity = self.context.get("granularity", "auto")

        return stitcher.build_unified_series(
            topic_name=obj.topic_name,
            target_date_str=str(obj.target_date),
            horizon_days=obj.horizon_days,
            forecast_result=obj.forecast_result,
            historical_days=historical_days,
            granularity=granularity,
        )


# Giữ alias tương thích ngược với tên Serializer cũ
MarketResearchItemSerializer = MarketResearchItemDetailSerializer


class TrendReportListSerializer(serializers.ModelSerializer):
    """
    Serializer rút gọn cho `GET /api/v1/reports/list/` (Bài toán 4):
    Loại bỏ hoàn toàn `research_items` & `forecast_result`, đọc `item_count` từ SQL `annotate`.
    """

    item_count = serializers.IntegerField(read_only=True, default=0)
    success_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = TrendReport
        fields = (
            "id",
            "title",
            "description",
            "status",
            "item_count",
            "success_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "item_count", "success_count", "created_at", "updated_at")


class TrendReportDetailSerializer(serializers.ModelSerializer):
    """
    Serializer chi tiết cho `GET /api/v1/reports/list/{id}/` (Bài toán 4 & 9):
    Áp dụng Lazy Series Hydration — chỉ nhúng sẵn chuỗi dữ liệu đầy đủ cho hạng mục đầu tiên,
    các hạng mục từ thứ 2 trở đi trả về bản tóm tắt nhẹ để tránh phình payload JSON.
    """

    research_items = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = TrendReport
        fields = (
            "id",
            "title",
            "description",
            "status",
            "created_at",
            "updated_at",
            "item_count",
            "research_items",
        )
        read_only_fields = ("id", "created_at", "updated_at", "item_count")

    def get_item_count(self, obj: TrendReport) -> int:
        if hasattr(obj, "item_count"):
            return int(obj.item_count)
        return len(obj.research_items.all())

    def get_research_items(self, obj: TrendReport) -> list:
        items = list(obj.research_items.all())
        if not items:
            return []

        policies = get_policies()
        lazy_hydration = bool(policies.get("frontend_delivery_policy.lazy_series_hydration", True))
        stitcher = SeriesStitcherService()
        ctx = {**self.context, "stitcher": stitcher}

        serialized_list = []
        for idx, item in enumerate(items):
            if not lazy_hydration or idx == 0:
                serialized_list.append(MarketResearchItemDetailSerializer(item, context=ctx).data)
            else:
                serialized_list.append(MarketResearchItemSummarySerializer(item, context=ctx).data)
        return serialized_list


# Giữ alias tương thích ngược
TrendReportSerializer = TrendReportDetailSerializer