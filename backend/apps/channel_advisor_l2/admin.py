from django.contrib import admin
from .models import ChannelAuditLog


@admin.register(ChannelAuditLog)
class ChannelAuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "channel_title",
        "channel_id",
        "subscriber_count",
        "data_source",
        "execution_duration_ms",
        "created_at",
    )
    list_filter = ("data_source", "created_at")
    search_fields = ("channel_title", "channel_id", "channel_url", "user__username")
    readonly_fields = ("created_at", "execution_duration_ms")