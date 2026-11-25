from django.conf import settings
from django.db import models


class ChannelAuditLog(models.Model):
    class DataSource(models.TextChoices):
        YOUTUBE_API_V3 = "YOUTUBE_API_V3", "YouTube Data API v3"
        SIMULATED_FALLBACK = "SIMULATED_FALLBACK", "Chế độ Mô phỏng Dự phòng"
        REDIS_CACHE = "REDIS_CACHE", "Bộ nhớ đệm Redis"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="channel_audits")
    channel_url = models.URLField(max_length=500)

    # Các trường mở rộng tương thích ngược với 0001_initial.py
    channel_id = models.CharField(max_length=64, blank=True, default="")
    channel_title = models.CharField(max_length=255, blank=True, default="")
    subscriber_count = models.BigIntegerField(default=0)
    video_count = models.BigIntegerField(default=0)
    view_count = models.BigIntegerField(default=0)

    extracted_keywords = models.JSONField(
        default=list,
        blank=True,
        help_text="Danh sách từ khóa TF-IDF trích xuất từ tiêu đề & tags các video gần nhất",
    )
    recommended_niches = models.JSONField(
        default=list,
        blank=True,
        help_text="Top ngách chủ đề thịnh hành khớp với nội dung kênh",
    )
    analysis_summary = models.JSONField(
        default=dict,
        blank=True,
        help_text="Chỉ số tương tác trung bình, tần suất đăng bài và đánh giá tổng quan",
    )
    data_source = models.CharField(
        max_length=32,
        choices=DataSource.choices,
        default=DataSource.YOUTUBE_API_V3,
    )
    execution_duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="idx_audit_user_created"),
            models.Index(fields=["channel_id"], name="idx_audit_channel_id"),
        ]

    def __str__(self):
        label = self.channel_title or self.channel_url
        return f"Audit [{label}] by {self.user.username}"