from rest_framework import serializers
from .models import ChannelAuditLog
from .services.youtube_scraper import YouTubeScraperError, parse_and_validate_channel_input


class ChannelAnalyzeRequestSerializer(serializers.Serializer):
    channel_url = serializers.CharField(
        max_length=500,
        required=True,
        help_text="URL kênh YouTube (vd: https://www.youtube.com/@handle), @handle hoặc Channel ID (UC...)",
    )
    force_refresh = serializers.BooleanField(required=False, default=False)
    top_k = serializers.IntegerField(required=False, min_value=1, max_value=20, default=5)

    def validate_channel_url(self, value: str) -> str:
        try:
            _, _, canonical_url = parse_and_validate_channel_input(value)
        except YouTubeScraperError as exc:
            raise serializers.ValidationError(exc.message)
        return canonical_url


class NicheRecommendRequestSerializer(serializers.Serializer):
    keywords = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=True,
        allow_empty=False,
        help_text="Danh sách từ khóa hoặc chủ đề nội dung của nhà sáng tạo",
    )
    category = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    top_k = serializers.IntegerField(required=False, min_value=1, max_value=20, default=5)

    def validate_keywords(self, value: list) -> list:
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if not cleaned:
            raise serializers.ValidationError("Phải cung cấp ít nhất 1 từ khóa hợp lệ.")
        return cleaned


class ChannelAuditLogListSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChannelAuditLog
        fields = (
            "id",
            "channel_url",
            "channel_id",
            "channel_title",
            "subscriber_count",
            "video_count",
            "view_count",
            "data_source",
            "execution_duration_ms",
            "created_at",
        )


class ChannelAuditLogDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChannelAuditLog
        fields = (
            "id",
            "channel_url",
            "channel_id",
            "channel_title",
            "subscriber_count",
            "video_count",
            "view_count",
            "extracted_keywords",
            "recommended_niches",
            "analysis_summary",
            "data_source",
            "execution_duration_ms",
            "created_at",
        )