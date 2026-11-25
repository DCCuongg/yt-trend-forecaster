from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F


class CustomUser(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "STUDENT", "Sinh viên"
        CREATOR = "CREATOR", "Nhà sáng tạo nội dung"
        ADMIN = "ADMIN", "Quản trị viên"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CREATOR)
    prediction_quota = models.PositiveIntegerField(
        default=100,
        help_text="Số lượt gọi suy luận dự báo được phép thực hiện",
    )
    used_quota = models.PositiveIntegerField(default=0)
    avatar_url = models.URLField(max_length=500, blank=True, null=True)

    @property
    def remaining_quota(self) -> int:
        return max(0, self.prediction_quota - self.used_quota)

    def has_quota(self) -> bool:
        if self.role == self.Role.ADMIN or self.is_superuser:
            return True
        return self.used_quota < self.prediction_quota

    def reserve_quota(self) -> bool:
        """
        Khóa trước 1 lượt Quota nguyên tử trực tiếp trên PostgreSQL:
        UPDATE accounts_customuser SET used_quota = used_quota + 1
        WHERE id = <pk> AND used_quota < prediction_quota
        Trả về True nếu giữ chỗ thành công, False nếu đã chạm trần hạn mức.
        """
        if self.role == self.Role.ADMIN or self.is_superuser:
            CustomUser.objects.filter(pk=self.pk).update(used_quota=F("used_quota") + 1)
            self.refresh_from_db(fields=["used_quota"])
            return True

        updated_rows = CustomUser.objects.filter(
            pk=self.pk,
            used_quota__lt=F("prediction_quota"),
        ).update(used_quota=F("used_quota") + 1)

        if updated_rows == 1:
            self.refresh_from_db(fields=["used_quota"])
            return True
        return False

    def refund_quota(self) -> bool:
        """
        Hoàn trả nguyên tử 1 lượt Quota nếu tác vụ Celery suy luận thất bại hoàn toàn.
        Đảm bảo `used_quota` không bao giờ giảm xuống dưới 0.
        """
        updated_rows = CustomUser.objects.filter(
            pk=self.pk,
            used_quota__gt=0,
        ).update(used_quota=F("used_quota") - 1)

        if updated_rows == 1:
            self.refresh_from_db(fields=["used_quota"])
            return True
        return False

    def consume_quota(self) -> bool:
        """Giữ tương thích ngược, ủy quyền sang `reserve_quota()`."""
        return self.reserve_quota()

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"