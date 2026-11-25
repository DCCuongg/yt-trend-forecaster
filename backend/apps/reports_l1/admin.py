from django.contrib import admin
from .models import MarketResearchItem, TrendReport


class MarketResearchItemInline(admin.TabularInline):
    model = MarketResearchItem
    extra = 0
    fields = ("topic_name", "target_date", "model_type", "horizon_days", "status", "execution_duration_ms")
    readonly_fields = ("status", "execution_duration_ms")


@admin.register(TrendReport)
class TrendReportAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "user", "status", "created_at", "updated_at")
    list_filter = ("status", "created_at")
    search_fields = ("title", "user__username")
    inlines = [MarketResearchItemInline]


@admin.register(MarketResearchItem)
class MarketResearchItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "topic_name",
        "model_type",
        "horizon_days",
        "target_date",
        "status",
        "execution_duration_ms",
        "created_at",
    )
    list_filter = ("status", "model_type", "created_at")
    search_fields = ("topic_name", "report__title", "report__user__username")
    readonly_fields = ("execution_duration_ms", "created_at", "updated_at")