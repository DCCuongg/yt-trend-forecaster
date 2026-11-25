from django.contrib import admin
from django.urls import include, path
from core.health import HealthCheckView, SystemReloadArtifactsView

urlpatterns = [
    path("admin/", admin.site.urls),
    # System Health & Zero-Downtime Artifact Reload
    path("api/v1/health/", HealthCheckView.as_view(), name="system-health"),
    path("api/v1/system/reload-artifacts/", SystemReloadArtifactsView.as_view(), name="system-reload-artifacts"),
    # Business Modules
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/reports/", include("apps.reports_l1.urls")),
    path("api/v1/advisor/", include("apps.channel_advisor_l2.urls")),
]