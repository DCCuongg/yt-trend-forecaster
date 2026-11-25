from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import (
    MarketResearchItemSeriesView,
    MarketResearchItemStatusView,
    MarketResearchItemViewSet,
    TopicCatalogView,
    TrendReportViewSet,
)

router = DefaultRouter()
router.register(r"list", TrendReportViewSet, basename="report")
router.register(r"research", MarketResearchItemViewSet, basename="market-research")

urlpatterns = [
    # Endpoint theo dõi trạng thái tức thời trên Redis (< 2ms) & tải lười chuỗi thời gian
    path("items/<int:pk>/status/", MarketResearchItemStatusView.as_view(), name="research-item-status"),
    path("items/<int:pk>/series/", MarketResearchItemSeriesView.as_view(), name="research-item-series"),
    # Danh mục 116 chủ đề Gold trên RAM cho Frontend
    path("topics/", TopicCatalogView.as_view(), name="gold-topics-catalog"),
    # Tương thích đường dẫn rút gọn GET/PATCH/DELETE /api/v1/reports/<pk>/
    path(
        "<int:pk>/",
        TrendReportViewSet.as_view(
            {
                "get": "retrieve",
                "put": "update",
                "patch": "partial_update",
                "delete": "destroy",
            }
        ),
        name="report-detail-shortcut",
    ),
    path("", include(router.urls)),
]