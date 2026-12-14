from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class TrendReport(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Bản nháp"
        READY = "READY", "Đã hoàn thành"
        ARCHIVED = "ARCHIVED", "Lưu trữ"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trend_reports",
    )
    title = models.CharField(max_length=255, help_text="Tên báo cáo phân tích")
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="idx_report_user_created"),
            models.Index(fields=["user", "status"], name="idx_report_user_status"),
        ]

    def __str__(self):
        return f"{self.title} ({self.user.username})"


class MarketResearchItem(models.Model):
    """
    Đại diện cho 1 lệnh nghiên cứu thị trường / 1 phiên chạy model trong Báo cáo.
    """

    class ModelChoice(models.TextChoices):
        LGBM_14DAY = "LGBM_14DAY", "LightGBM 14 Ngày"
        NBEATSX_14DAY = "NBEATSX_14DAY", "N-BEATSx 14 Ngày"
        TFT_14DAY = "TFT_14DAY", "TFT 14 Ngày"
        PROPHET_QUARTER = "PROPHET_QUARTER", "Prophet 1 Quý (90 Ngày)"
        LSTM_YEAR = "LSTM_YEAR", "LSTM Chuỗi Thời Gian 1 Năm (365 Ngày)"

    class ExecutionStatus(models.TextChoices):
        PENDING = "PENDING", "Đang chờ xử lý"
        PROCESSING = "PROCESSING", "Đang chạy mô hình"
        SUCCESS = "SUCCESS", "Thành công"
        FAILED = "FAILED", "Thất bại"

    report = models.ForeignKey(
        TrendReport,
        on_delete=models.CASCADE,
        related_name="research_items",
    )
    topic_name = models.CharField(
        max_length=150,
        help_text="Chủ đề/từ khóa dự đoán (ví dụ: Gaming, roblox)",
    )
    target_date = models.DateField(help_text="Ngày mốc bắt đầu dự báo (YYYY-MM-DD)")
    model_type = models.CharField(
        max_length=30,
        choices=ModelChoice.choices,
        default=ModelChoice.LGBM_14DAY,
    )
    horizon_days = models.PositiveIntegerField(default=14, help_text="Số ngày dự đoán tương lai")

    status = models.CharField(
        max_length=20,
        choices=ExecutionStatus.choices,
        default=ExecutionStatus.PENDING,
    )

    # Lưu trữ kết quả JSON nguyên bản từ Model trong PostgreSQL JSONField (jsonb)
    forecast_result = models.JSONField(
        blank=True,
        null=True,
        help_text="Chứa series dự báo, confidence bounds, metrics (MAE/MAPE), features snapshot",
    )
    error_message = models.TextField(blank=True, null=True)

    execution_duration_ms = models.PositiveIntegerField(
        default=0,
        help_text="Thời gian chạy model tính theo ms",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["report", "status", "-created_at"],
                name="idx_mri_report_status_created",
            ),
            models.Index(
                fields=["topic_name", "target_date", "model_type"],
                name="idx_mri_topic_date_model",
            ),
            GinIndex(
                fields=["forecast_result"],
                opclasses=["jsonb_path_ops"],
                name="idx_mri_forecast_gin",
            ),
        ]

    def get_summary_metrics(self) -> dict:
        """
        Trích xuất nhanh các KPI tóm tắt từ cột JSONB `forecast_result`
        mà không đẩy toàn bộ mảng chuỗi thời gian dài hạn sang Frontend (Bài toán 9).
        """
        if not isinstance(self.forecast_result, dict):
            return {}

        raw_summary = self.forecast_result.get("summary") or {}
        timeline = self.forecast_result.get("timeline") or []
        metrics = self.forecast_result.get("metrics") or {}

        peak_views = raw_summary.get("peak_views")
        if peak_views is None and timeline:
            peak_point = max(
                timeline,
                key=lambda x: x.get("views", x.get("predicted_views", 0)) or 0,
            )
            peak_views = peak_point.get("views", peak_point.get("predicted_views", 0))

        return {
            "total_predicted_views": raw_summary.get("total_predicted_views"),
            "average_daily_views": raw_summary.get("average_daily_views"),
            "peak_views": peak_views,
            "peak_date": raw_summary.get("peak_date"),
            "growth_rate": raw_summary.get("growth_rate"),
            "model_name": metrics.get("model_name"),
            "trained_mae": metrics.get("trained_mae"),
            "trained_mape": metrics.get("trained_mape"),
            # N-BEATSx / TFT: WAPE trên 5 kỳ rolling chung + mốc LastValue cùng kỳ, dải P10–P90 thật.
            "notebook": metrics.get("notebook"),
            "eval_wape": metrics.get("eval_wape"),
            "eval_protocol": metrics.get("eval_protocol"),
            "baseline_last_value_wape": metrics.get("baseline_last_value_wape"),
            "trained_through": metrics.get("trained_through"),
            "interval_kind": (self.forecast_result.get("interval") or {}).get("kind", "mape_heuristic"),
            "in_sample": bool(self.forecast_result.get("in_sample", False)),
            "forecast_origin": self.forecast_result.get("forecast_origin"),
            "inference_source": self.forecast_result.get("inference_source", "LOCAL"),
            "cache_hit": bool(self.forecast_result.get("cache_hit", False)),
            "fallback_used": bool(self.forecast_result.get("fallback_used", False)),
        }

    def __str__(self):
        return f"Research [{self.topic_name} - {self.model_type}] in Report #{self.report_id}"