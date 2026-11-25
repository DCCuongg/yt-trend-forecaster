import copy
import logging
import time

from django.core.cache import cache
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsOwner
from core.policies.policy_loader import get_policies
from .models import ChannelAuditLog
from .serializers import (
    ChannelAnalyzeRequestSerializer,
    ChannelAuditLogDetailSerializer,
    ChannelAuditLogListSerializer,
    NicheRecommendRequestSerializer,
)
from .services.similarity_engine import NicheSimilarityEngine
from .services.youtube_scraper import (
    YouTubeChannelScraper,
    YouTubeScraperError,
    parse_and_validate_channel_input,
)

logger = logging.getLogger(__name__)


class AnalyzeChannelView(APIView):
    """
    Endpoint `POST /api/v1/advisor/analyze-channel/`:
    - Kiểm tra chống SSRF & chuẩn hóa URL kênh YouTube.
    - Giới hạn tốc độ `channel_advisor` (15/minute) + Cache Redis 6 giờ (`21600s`)
      nhằm tránh cạn Quota YouTube Data API v3.
    - Trích xuất từ khóa TF-IDF & gợi ý Top ngách chủ đề thịnh hành khớp với kênh.
    """

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "channel_advisor"

    def post(self, request, *args, **kwargs):
        start_time = time.perf_counter()
        serializer = ChannelAnalyzeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        canonical_url = serializer.validated_data["channel_url"]
        force_refresh = serializer.validated_data["force_refresh"]
        top_k = serializer.validated_data["top_k"]

        policies = get_policies()
        cache_ttl = int(policies.get("channel_advisor_policy.cache_ttl_seconds", 21600))
        id_type, id_val, _ = parse_and_validate_channel_input(canonical_url)
        cache_key = f"yt_trend:advisor:channel:{id_type}:{id_val.lower()}:top{top_k}"

        # 1. Kiểm tra Redis Cache 6 giờ để tiết kiệm YouTube API Quota
        if not force_refresh:
            try:
                cached_payload = cache.get(cache_key)
                if isinstance(cached_payload, dict):
                    duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
                    audit_log = ChannelAuditLog.objects.create(
                        user=request.user,
                        channel_url=cached_payload.get("channel_url", canonical_url),
                        channel_id=cached_payload.get("channel_id", ""),
                        channel_title=cached_payload.get("channel_title", ""),
                        subscriber_count=cached_payload.get("subscriber_count", 0),
                        video_count=cached_payload.get("video_count", 0),
                        view_count=cached_payload.get("view_count", 0),
                        extracted_keywords=cached_payload.get("extracted_keywords", []),
                        recommended_niches=cached_payload.get("recommended_niches", []),
                        analysis_summary=cached_payload.get("analysis_summary", {}),
                        data_source=ChannelAuditLog.DataSource.REDIS_CACHE,
                        execution_duration_ms=duration_ms,
                    )
                    resp_data = copy.deepcopy(cached_payload)
                    resp_data["audit_id"] = audit_log.id
                    resp_data["cache_hit"] = True
                    resp_data["execution_duration_ms"] = duration_ms
                    return Response(resp_data, status=status.HTTP_200_OK)
            except Exception as exc:
                logger.warning("Lỗi đọc Cache Channel Advisor từ Redis: %s", exc)

        # 2. Gọi YouTube Data API v3 (hoặc fallback khi chưa cấu hình key)
        scraper = YouTubeChannelScraper()
        try:
            channel_profile = scraper.fetch_channel_profile(canonical_url)
        except YouTubeScraperError as exc:
            return Response({"detail": exc.message}, status=exc.status_code)

        # 3. Tính độ tương đồng TF-IDF / Cosine với 116 chủ đề Gold
        engine = NicheSimilarityEngine()
        keywords, recommendations, summary = engine.recommend_for_channel(
            channel_profile=channel_profile,
            top_k=top_k,
        )

        duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
        data_source = channel_profile.get("data_source", ChannelAuditLog.DataSource.YOUTUBE_API_V3)

        audit_log = ChannelAuditLog.objects.create(
            user=request.user,
            channel_url=channel_profile.get("channel_url", canonical_url),
            channel_id=channel_profile.get("channel_id", ""),
            channel_title=channel_profile.get("channel_title", ""),
            subscriber_count=channel_profile.get("subscriber_count", 0),
            video_count=channel_profile.get("video_count", 0),
            view_count=channel_profile.get("view_count", 0),
            extracted_keywords=keywords,
            recommended_niches=recommendations,
            analysis_summary=summary,
            data_source=data_source,
            execution_duration_ms=duration_ms,
        )

        response_payload = {
            "audit_id": audit_log.id,
            "channel_id": channel_profile.get("channel_id", ""),
            "channel_title": channel_profile.get("channel_title", ""),
            "channel_url": channel_profile.get("channel_url", canonical_url),
            "description": channel_profile.get("description", ""),
            "thumbnail_url": channel_profile.get("thumbnail_url", ""),
            "subscriber_count": channel_profile.get("subscriber_count", 0),
            "video_count": channel_profile.get("video_count", 0),
            "view_count": channel_profile.get("view_count", 0),
            "recent_videos": channel_profile.get("recent_videos", []),
            "extracted_keywords": keywords,
            "recommended_niches": recommendations,
            "analysis_summary": summary,
            "data_source": data_source,
            "cache_hit": False,
            "execution_duration_ms": duration_ms,
        }

        try:
            cache.set(cache_key, response_payload, timeout=cache_ttl)
        except Exception as exc:
            logger.warning("Không thể lưu Cache Channel Advisor lên Redis: %s", exc)

        return Response(response_payload, status=status.HTTP_200_OK)


class NicheRecommendView(APIView):
    """
    Endpoint `POST /api/v1/advisor/niche-recommend/`:
    Gợi ý ngách chủ đề thịnh hành trực tiếp từ bộ từ khóa & danh mục người dùng nhập
    (không cần gọi YouTube Data API v3 bên ngoài).
    """

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "channel_advisor"

    def post(self, request, *args, **kwargs):
        start_time = time.perf_counter()
        serializer = NicheRecommendRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        keywords = serializer.validated_data["keywords"]
        category = serializer.validated_data["category"]
        top_k = serializer.validated_data["top_k"]

        query_text = " ".join(keywords + ([category] if category else []))
        preferred_categories = [category] if category else []

        engine = NicheSimilarityEngine()
        recommendations = engine.recommend_from_query_text(
            query_text=query_text,
            preferred_categories=preferred_categories,
            top_k=top_k,
        )

        duration_ms = max(1, int((time.perf_counter() - start_time) * 1000))
        return Response(
            {
                "input_keywords": keywords,
                "category": category or None,
                "count": len(recommendations),
                "recommended_niches": recommendations,
                "execution_duration_ms": duration_ms,
            },
            status=status.HTTP_200_OK,
        )


class ChannelAuditHistoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Quản lý lịch sử phân tích kênh của người dùng hiện tại (`GET /api/v1/advisor/history/`).
    """

    permission_classes = [permissions.IsAuthenticated, IsOwner]

    def get_queryset(self):
        return ChannelAuditLog.objects.filter(user=self.request.user)

    def get_serializer_class(self):
        if self.action == "list":
            return ChannelAuditLogListSerializer
        return ChannelAuditLogDetailSerializer