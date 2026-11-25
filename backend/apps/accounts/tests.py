from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from .models import CustomUser


class AccountsAndAtomicQuotaTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = CustomUser.objects.create_user(
            username="creator_test",
            email="creator@uit.edu.vn",
            password="StrongPassword123!",
            role=CustomUser.Role.CREATOR,
            prediction_quota=2,
            used_quota=0,
        )

    def test_register_blocks_admin_self_assignment(self):
        url = reverse("auth-register")
        payload = {
            "username": "hacker_admin",
            "email": "hacker@example.com",
            "password": "StrongPassword123!",
            "password_confirm": "StrongPassword123!",
            "role": "ADMIN",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("role", res.data)

    def test_register_login_and_profile_flow(self):
        reg_res = self.client.post(
            reverse("auth-register"),
            {
                "username": "student_01",
                "email": "student01@uit.edu.vn",
                "password": "StrongPassword123!",
                "password_confirm": "StrongPassword123!",
                "role": "STUDENT",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)

        login_res = self.client.post(
            reverse("auth-login"),
            {"username": "student_01", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        access_token = login_res.data["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        prof_res = self.client.get(reverse("auth-profile"))
        self.assertEqual(prof_res.status_code, status.HTTP_200_OK)
        self.assertEqual(prof_res.data["remaining_quota"], 100)

    def test_atomic_quota_reservation_and_refund(self):
        # Lần 1 & 2 thành công (quota = 2)
        self.assertTrue(self.user.reserve_quota())
        self.assertEqual(self.user.used_quota, 1)
        self.assertTrue(self.user.reserve_quota())
        self.assertEqual(self.user.used_quota, 2)

        # Lần 3 phải bị chặn tuyệt đối (không vượt trần prediction_quota)
        self.assertFalse(self.user.reserve_quota())
        self.assertEqual(self.user.used_quota, 2)
        self.assertEqual(self.user.remaining_quota, 0)

        # Hoàn trả quota khi tác vụ lỗi
        self.assertTrue(self.user.refund_quota())
        self.assertEqual(self.user.used_quota, 1)
        self.assertEqual(self.user.remaining_quota, 1)

        # Hoàn trả thêm 2 lần không bao giờ làm used_quota âm
        self.assertTrue(self.user.refund_quota())
        self.assertFalse(self.user.refund_quota())
        self.assertEqual(self.user.used_quota, 0)