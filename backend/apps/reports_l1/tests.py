from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse
import numpy as np
import pandas as pd
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import CustomUser
from apps.reports_l1.models import MarketResearchItem, TrendReport
from apps.reports_l1.services.circuit_breaker import ColabCircuitBreaker
from apps.reports_l1.services.inference_router import InferenceRouter
from apps.reports_l1.services.local_predictor import LocalTrendPredictor
from apps.reports_l1.services.model_registry import ModelRegistry
from apps.reports_l1.services.series_stitcher import SeriesStitcherService
from apps.reports_l1.services.status_tracker import StatusTracker


class DummyLGBMModel:
    """Mô hình LightGBM giả lập trả về log_views ~ 16.5 (~14.6M views)."""

    def predict(self, X):
        assert X.shape[1] == 22, f"Phải nhận đủ 22 đặc trưng, nhận được {X.shape[1]}"
        return np.array([16.50], dtype=np.float64)


def build_mock_gold_df() -> pd.DataFrame:
    base_date = datetime(2026, 9, 1)
    rows = []
    for topic, t_type in [("Gaming", "CATEGORY"), ("roblox", "TAG")]:
        for i in range(45):
            d = base_date + timedelta(days=i)
            rows.append(
                {
                    "ds": d,
                    "topic_name": topic,
                    "topic_type": t_type,
                    "total_views": 10_000_000 + i * 150_000,
                    "total_likes": 450_000 + i * 5_000,
                    "total_comments": 25_000 + i * 300,
                    "trending_video_count": 120 + (i % 10),
                    "total_country_appearances": 250 + i,
                    "engagement_rate": 0.0475,
                }
            )
    return pd.DataFrame(rows)


class ReportsL1ArchitectureTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = CustomUser.objects.create_user(
            username="analyst_l1",
            email="analyst@uit.edu.vn",
            password="StrongPassword123!",
            role=CustomUser.Role.CREATOR,
            prediction_quota=10,
            used_quota=0,
        )
        self.client.force_authenticate(user=self.user)

        # Nạp dữ liệu Gold & Dummy Model trực tiếp vào Singleton ModelRegistry trên RAM
        self.registry = ModelRegistry()
        df_gold = build_mock_gold_df()
        topic_index, catalog = self.registry._build_parquet_index(df_gold)
        with self.registry._state_lock:
            self.registry._model = DummyLGBMModel()
            self.registry._metadata = {
                "topic_to_id": {"Gaming": 0, "roblox": 1},
                "feature_columns": LocalTrendPredictor.DEFAULT_FEATURE_COLS,
                "metrics": {"mae": 4745122.0, "mape": 17.09},
            }
            self.registry._topic_index = topic_index
            self.registry._topics_catalog = catalog
            self.registry._initialized = True

        self.report = TrendReport.objects.create(
            user=self.user,
            title="Báo cáo Xu hướng Quý 4/2026",
            description="Phân tích Gaming & Roblox",
        )

    def test_o1_parquet_index_and_22_feature_local_predictor(self):
        point = self.registry.get_point_by_date("gaming", "2026-10-10")
        self.assertIsNotNone(point)
        self.assertEqual(point["topic_name"], "Gaming")

        predictor = LocalTrendPredictor(registry=self.registry)
        res = predictor.predict("Gaming", "2026-10-16", horizon_days=14)

        self.assertEqual(res["horizon_days"], 14)
        self.assertEqual(len(res["timeline"]), 14)
        self.assertGreater(res["summary"]["total_predicted_views"], 0)
        self.assertIn("peak_date", res["summary"])

    def test_circuit_breaker_transitions_and_immediate_local_fallback(self):
        cb = ColabCircuitBreaker()
        cb.reset()

        # Lỗi 3 lần liên tiếp -> ngắt mạch OPEN
        cb.record_failure("Connection timeout 1")
        cb.record_failure("Connection timeout 2")
        self.assertEqual(cb.allow_request(), (True, ColabCircuitBreaker.STATE_CLOSED))

        cb.record_failure("Connection timeout 3")
        allowed, state = cb.allow_request()
        self.assertFalse(allowed)
        self.assertEqual(state, ColabCircuitBreaker.STATE_OPEN)

        # Khi circuit breaker đang OPEN, InferenceRouter đi thẳng LOCAL mà không gọi requests.post
        with self.settings(INFERENCE_MODE="REMOTE", COLAB_WORKER_URL="https://fake-colab.trycloudflare.com"):
            with patch("apps.reports_l1.services.inference_router.requests.Session.post") as mock_post:
                router = InferenceRouter(
                    local_predictor=LocalTrendPredictor(registry=self.registry),
                    circuit_breaker=cb,
                )
                result, _ = router.execute_forecast(
                    topic_name="Gaming",
                    target_date_str="2026-10-16",
                    horizon_days=14,
                    force_refresh=True,
                )
                mock_post.assert_not_called()
                self.assertTrue(result["fallback_used"])
                self.assertIn("OPEN", result["fallback_note"])

        cb.reset()

    def test_series_stitcher_unifies_historical_and_weekly_downsamples_long_horizon(self):
        predictor = LocalTrendPredictor(registry=self.registry)
        forecast_120 = predictor.predict("Gaming", "2026-10-16", horizon_days=120, model_type="PROPHET_QUARTER")

        stitcher = SeriesStitcherService(registry=self.registry)
        stitched = stitcher.build_unified_series(
            topic_name="Gaming",
            target_date_str="2026-10-16",
            horizon_days=120,
            forecast_result=forecast_120,
            historical_days=28,
            granularity="auto",
        )

        # Horizon > 90 ngày -> granularity tự động chuyển sang weekly
        self.assertEqual(stitched["granularity"], "weekly")
        self.assertEqual(stitched["historical_points_count"], 4)  # 28 ngày / 7 = 4 tuần
        self.assertEqual(stitched["forecast_points_count"], 18)   # ceil(120 / 7) = 18 tuần
        self.assertEqual(stitched["points"][0]["segment"], "historical")
        self.assertEqual(stitched["points"][-1]["segment"], "forecast")

    def test_async_create_returns_202_and_status_polling_endpoint(self):
        with patch("apps.reports_l1.views.execute_forecast_task.delay") as mock_delay:
            mock_delay.return_value = MagicMock(id="celery-task-uuid-1234")
            res = self.client.post(
                reverse("market-research-list"),
                {
                    "report": self.report.id,
                    "topic_name": "Gaming",
                    "target_date": "2026-10-16",
                    "model_type": "LGBM_14DAY",
                },
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn("X-Poll-Interval-Ms", res.headers)
        self.assertEqual(res.data["status"], "PENDING")
        self.assertEqual(res.data["remaining_quota"], 9)
        mock_delay.assert_called_once()

        # Kiểm tra endpoint /items/<id>/status/
        item_id = res.data["id"]
        status_res = self.client.get(reverse("research-item-status", kwargs={"pk": item_id}))
        self.assertEqual(status_res.status_code, status.HTTP_200_OK)
        self.assertIn("X-Poll-Interval-Ms", status_res.headers)

    def test_report_list_vs_detail_lazy_hydration(self):
        predictor = LocalTrendPredictor(registry=self.registry)
        sample_result = predictor.predict("Gaming", "2026-10-16", horizon_days=14)

        for topic in ["Gaming", "roblox"]:
            MarketResearchItem.objects.create(
                report=self.report,
                topic_name=topic,
                target_date="2026-10-16",
                model_type="LGBM_14DAY",
                horizon_days=14,
                status=MarketResearchItem.ExecutionStatus.SUCCESS,
                forecast_result=sample_result,
                execution_duration_ms=15,
            )

        # 1. List endpoint: không chứa research_items hay forecast_result
        list_res = self.client.get(reverse("report-list"))
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        results = list_res.data["results"] if "results" in list_res.data else list_res.data
        self.assertEqual(results[0]["item_count"], 2)
        self.assertNotIn("research_items", results[0])

        # 2. Detail endpoint: item đầu tiên hydrated (has_hydrated_series=True), item thứ 2 lazy (False)
        detail_res = self.client.get(reverse("report-detail", kwargs={"pk": self.report.id}))
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        items = detail_res.data["research_items"]
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0]["has_hydrated_series"])
        self.assertIn("series", items[0])
        self.assertFalse(items[1]["has_hydrated_series"])
        self.assertNotIn("series", items[1])

        # 3. Lazy load series cho item thứ 2 qua /items/<id>/series/
        second_item_id = items[1]["id"]
        series_res = self.client.get(reverse("research-item-series", kwargs={"pk": second_item_id}))
        self.assertEqual(series_res.status_code, status.HTTP_200_OK)
        self.assertIn("points", series_res.data["series"])