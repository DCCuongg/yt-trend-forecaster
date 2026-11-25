from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import AnalyzeChannelView, ChannelAuditHistoryViewSet, NicheRecommendView

router = DefaultRouter()
router.register(r"history", ChannelAuditHistoryViewSet, basename="channel-audit-history")

urlpatterns = [
    path("analyze-channel/", AnalyzeChannelView.as_view(), name="advisor-analyze-channel"),
    path("niche-recommend/", NicheRecommendView.as_view(), name="advisor-niche-recommend"),
    path("", include(router.urls)),
]