"""
Custom DRF Throttling classes hỗ trợ mở hạn mức lớn cho tài khoản ADMIN
và giữ nguyên giới hạn mặc định cho CREATOR / Anonymous.
"""
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle


def is_admin_user(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return (
        getattr(user, "role", None) == "ADMIN"
        or bool(getattr(user, "is_staff", False))
        or bool(getattr(user, "is_superuser", False))
    )


class RoleAwareUserRateThrottle(UserRateThrottle):
    """Áp dụng hạn mức 'admin' cho user có role ADMIN, giữ nguyên 'user' cho role khác."""

    def allow_request(self, request, view):
        if is_admin_user(getattr(request, "user", None)):
            admin_rate = self.THROTTLE_RATES.get("admin", "10000/minute")
            if not admin_rate:
                self.rate = None
                return True
            self.rate = admin_rate
            self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)


class RoleAwareScopedRateThrottle(ScopedRateThrottle):
    """Áp dụng hạn mức 'admin' cho user ADMIN ngay cả trên các view có throttle_scope riêng."""

    def allow_request(self, request, view):
        self._current_request = request
        return super().allow_request(request, view)

    def get_rate(self):
        req = getattr(self, "_current_request", None)
        if req is not None and is_admin_user(getattr(req, "user", None)):
            return self.THROTTLE_RATES.get("admin", "10000/minute")
        return super().get_rate()
