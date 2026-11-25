import hmac
from django.conf import settings
from rest_framework import permissions


class IsOwner(permissions.BasePermission):
    """
    Chỉ cho phép chủ sở hữu tài nguyên được xem hoặc thao tác.
    Hỗ trợ cả model có thuộc tính `user` trực tiếp (TrendReport, ChannelAuditLog)
    và model lồng qua `report.user` (MarketResearchItem).
    """

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False
        if hasattr(obj, "user"):
            return obj.user == request.user
        if hasattr(obj, "report") and hasattr(obj.report, "user"):
            return obj.report.user == request.user
        return False


class IsVerifiedUser(permissions.BasePermission):
    """Yêu cầu tài khoản đã đăng nhập và đang ở trạng thái kích hoạt (is_active=True)."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_active)


class VerifyColabKey(permissions.BasePermission):
    """Xác thực khóa giao tiếp nội bộ từ Remote Colab Worker qua header `X-Worker-Key`."""

    def has_permission(self, request, view):
        expected_key = getattr(settings, "COLAB_WORKER_KEY", "")
        if not expected_key:
            return False
        provided_key = request.headers.get("X-Worker-Key", "")
        return hmac.compare_digest(provided_key.encode("utf-8"), expected_key.encode("utf-8"))


class VerifySystemKey(permissions.BasePermission):
    """
    Bảo vệ các endpoint quản trị nội bộ như `POST /api/v1/system/reload-artifacts/`.
    Chấp nhận header `X-System-Key` khớp `SYSTEM_ADMIN_KEY` hoặc tài khoản Admin đã đăng nhập.
    """

    def has_permission(self, request, view):
        expected_key = getattr(settings, "SYSTEM_ADMIN_KEY", "")
        provided_key = request.headers.get("X-System-Key", "")
        if expected_key and provided_key:
            if hmac.compare_digest(provided_key.encode("utf-8"), expected_key.encode("utf-8")):
                return True

        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            return bool(user.is_superuser or getattr(user, "role", "") == "ADMIN")
        return False