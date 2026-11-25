from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "used_quota", "prediction_quota", "is_active")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = UserAdmin.fieldsets + (
        ("Thông tin Nghiệp vụ & Quota", {"fields": ("role", "prediction_quota", "used_quota", "avatar_url")}),
    )