from datetime import datetime, timedelta
from django.test import TestCase
from django.urls import reverse
import pandas as pd
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import CustomUser
from apps.channel_advisor_l2.models import ChannelAuditLog
from apps.channel_advisor_l2.services.youtube_scraper import (
    YouTubeScraperError,
    parse_and_validate_channel_input,
)
from apps.reports_l1.services.model_registry import ModelRegistry


class ChannelAdvisorL2Tests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = CustomUser.objects.create_user(
            username="creator_l2",
            email="creator_l2@uit.edu.vn",
            password="StrongPassword123!",
            role=CustomUser.Role.CREATOR,
        )
        self.client.force_authenticate(user=self.user)

        # Nạp danh mục Gold mẫu vào ModelRegistry để SimilarityEngine đối chiếu
        registry = ModelRegistry()
        base_date = datetime(2026, 9, 1)
        rows = []
        for topic, t_type, base_v in [
            ("Gaming", "CATEGORY", 50_000_000),
            ("roblox", "TAG", 25_000_000),
            ("Music", "CATEGORY", 80_000_000),
        ]:
            for i in range(35):
                rows.append(
                    {
                        "ds": base_date + timedelta(days=i),
                        "topic_name": topic,
                        "topic_type": t_type,
                        "total_views": base_v + i * 500_000,
                        "total_likes": 1_000_000,
                        "total_comments": 50_000,
                        "trending_video_count": 200,
                        "total_country_appearances": 400,
                        "engagement_rate": 0.035,
                    }
                )
        df_gold = pd.DataFrame(rows)
        topic_index, catalog = registry._build_parquet_index(df_gold)
        with registry._state_lock:
            registry._topic_index = topic_index
            registry._topics_catalog = catalog
            registry._initialized = True

    def test_ssrf_and_malformed_url_protection(self):
        malicious_inputs = [
            "http://127.0.0.1:8000/admin",
            "http://169.254.169.254/latest/meta-data/",
            "https://localhost/youtube/@test",
            "https://evil-youtube.com/@handle",
            "ftp://www.youtube.com/@handle",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ]
        for bad_url in malicious_inputs:
            with self.assertRaises(YouTubeScraperError):
                parse_and_validate_channel_input(bad_url)

        # URL hợp lệ phải chuẩn hóa chính xác
        id_type, id_val, canon = parse_and_validate_channel_input("https://www.youtube.com/@RobloxGaming")
        self.assertEqual(id_type, "forHandle")
        self.assertEqual(id_val, "@RobloxGaming")
        self.assertEqual(canon, "https://www.youtube.com/@RobloxGaming")

    def test_analyze_channel_and_history_isolation(self):
        url = reverse("advisor-analyze-channel")
        res = self.client.post(
            url,
            {"channel_url": "https://www.youtube.com/@roblox_gaming", "top_k": 3},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("extracted_keywords", res.data)
        self.assertIn("recommended_niches", res.data)
        self.assertEqual(len(res.data["recommended_niches"]), 3)
        self.assertEqual(ChannelAuditLog.objects.filter(user=self.user).count(), 1)

        # Kiểm tra endpoint lịch sử
        hist_res = self.client.get(reverse("channel-audit-history-list"))
        self.assertEqual(hist_res.status_code, status.HTTP_200_OK)

    def test_niche_recommend_by_keywords(self):
        res = self.client.post(
            reverse("advisor-niche-recommend"),
            {
                "keywords": ["roblox", "gaming", "gameplay"],
                "category": "Gaming",
                "top_k": 2,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 2)
        top_topics = [item["topic_name"] for item in res.data["recommended_niches"]]
        self.assertIn("roblox", top_topics)