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


class ReportsL1BaseTestCase(TestCase):
    """Nạp Gold giả + model giả vào ModelRegistry singleton cho mọi test."""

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

class ReportsL1ArchitectureTests(ReportsL1BaseTestCase):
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

class CapturingModel(DummyLGBMModel):
    """Ghi lại các vector đặc trưng để kiểm tra không rò rỉ dữ liệu tương lai."""

    def __init__(self):
        self.calls = []

    def predict(self, X):
        self.calls.append(X.iloc[0].to_dict())
        return super().predict(X)


class ForecastInputAndLeakageTests(ReportsL1BaseTestCase):
    """Hồi quy cho các lỗi đã sửa: gộp chủ đề, rò rỉ tương lai, chủ đề lạ, horizon, khoảng trống, IDOR."""

    def _predictor(self):
        return LocalTrendPredictor(registry=self.registry)

    def test_case_variant_topics_are_not_merged(self):
        df = build_mock_gold_df()
        tag = df[df.topic_name == "Gaming"].copy()
        tag["topic_name"], tag["topic_type"], tag["total_views"] = "gaming", "TAG", 1_000
        index, catalog = self.registry._build_parquet_index(pd.concat([df, tag]))
        self.assertEqual(len(catalog), 3)
        self.assertEqual(index["Gaming"].topic_type, "CATEGORY")
        self.assertEqual(index["gaming"].topic_type, "TAG")
        self.assertGreater(index["Gaming"].total_views[0], 1_000_000)
        self.assertEqual(index["gaming"].total_views[0], 1_000)
        with self.registry._state_lock:
            self.registry._topic_index = index
        self.assertIsNone(self.registry.resolve_topic_name("GAMING"))  # mơ hồ -> không đoán
        self.assertEqual(self.registry.resolve_topic_name("ROBLOX"), "roblox")  # duy nhất -> chấp nhận

    def test_past_target_uses_only_history_before_target(self):
        model = CapturingModel()
        with self.registry._state_lock:
            self.registry._model = model
        res = self._predictor().predict("Gaming", "2026-10-01", horizon_days=3)
        self.assertEqual(res["input_window"]["last_observed_date"], "2026-09-30")
        self.assertEqual(res["timeline"][0]["ds"], "2026-10-01")
        # lag_1 của bước đầu = log1p(views ngày 30/09) (i = 29), không phải dữ liệu cuối bộ (15/10)
        self.assertAlmostEqual(model.calls[0]["lag_1"], float(np.log1p(10_000_000 + 29 * 150_000)), places=6)

    def test_insufficient_history_and_unknown_topic_are_rejected(self):
        from apps.reports_l1.services.local_predictor import ForecastInputError

        with self.assertRaises(ForecastInputError):
            self._predictor().predict("Gaming", "2026-09-10", horizon_days=14)
        with self.assertRaises(ForecastInputError):
            self._predictor().predict("xyz_khong_ton_tai", "2026-10-16", horizon_days=14)

    def test_gap_after_last_observation_is_forecast_recursively(self):
        model = CapturingModel()
        with self.registry._state_lock:
            self.registry._model = model
        res = self._predictor().predict("Gaming", "2026-10-25", horizon_days=14)
        self.assertEqual(res["input_window"]["gap_days"], 9)
        self.assertEqual(res["timeline"][0]["ds"], "2026-10-25")
        self.assertEqual(len(res["timeline"]), 14)
        self.assertEqual(len(model.calls), 9 + 14)

        from apps.reports_l1.services.local_predictor import ForecastInputError
        with self.assertRaises(ForecastInputError):
            self._predictor().predict("Gaming", "2027-03-01", horizon_days=14)

    def test_missing_days_are_forward_filled_on_the_calendar(self):
        df = build_mock_gold_df()
        df = df[~((df.topic_name == "Gaming") & (df.ds == datetime(2026, 10, 8)))]  # bỏ 1 ngày
        index, catalog = self.registry._build_parquet_index(df)
        model = CapturingModel()
        with self.registry._state_lock:
            self.registry._topic_index, self.registry._topics_catalog = index, catalog
            self.registry._model = model
        res = self._predictor().predict("Gaming", "2026-10-16", horizon_days=1)
        self.assertEqual(res["input_window"]["missing_days_filled_last_30"], 1)
        # lag_7 phải là ngày 09/10 (i = 38) theo lịch, không lệch 1 ngày vì thiếu dòng 08/10
        self.assertAlmostEqual(model.calls[0]["lag_7"], float(np.log1p(10_000_000 + 38 * 150_000)), places=6)

    def test_api_rejects_invalid_requests_without_spending_quota(self):
        url = reverse("market-research-list")
        base = {"report": self.report.id, "target_date": "2026-10-16", "model_type": "LGBM_14DAY"}
        cases = [
            ({**base, "topic_name": "xyz_khong_ton_tai"}, "topic_name"),
            ({**base, "topic_name": "Gaming", "horizon_days": 30}, "horizon_days"),
            ({**base, "topic_name": "Gaming", "model_type": "LSTM_YEAR"}, "model_type"),
            ({**base, "topic_name": "Gaming", "target_date": "2026-09-05"}, "target_date"),
        ]
        with patch("apps.reports_l1.views.execute_forecast_task.delay") as mock_delay:
            for payload, field in cases:
                res = self.client.post(url, payload, format="json")
                self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, payload)
                self.assertIn(field, res.data)
            mock_delay.assert_not_called()
        self.user.refresh_from_db()
        self.assertEqual(self.user.used_quota, 0)

    def test_cannot_patch_item_or_target_foreign_report(self):
        item = MarketResearchItem.objects.create(
            report=self.report, topic_name="Gaming", target_date="2026-10-16",
            status=MarketResearchItem.ExecutionStatus.PENDING,
        )
        other = CustomUser.objects.create_user(username="other", password="StrongPassword123!")
        foreign = TrendReport.objects.create(user=other, title="Của người khác")

        url = reverse("market-research-detail", kwargs={"pk": item.id})
        res = self.client.patch(url, {"report": foreign.id, "status": "SUCCESS"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        item.refresh_from_db()
        self.assertEqual(item.report_id, self.report.id)

        res = self.client.post(
            reverse("market-research-list"),
            {"report": foreign.id, "topic_name": "Gaming", "target_date": "2026-10-16"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


# ============================================================================ N-BEATSx / TFT
def build_direct_gold_df() -> pd.DataFrame:
    """Gold giả cho model dự báo trực tiếp: dữ liệu kết thúc 2026-10-19 như Gold thật."""
    end = pd.Timestamp("2026-10-19")
    rng = np.random.default_rng(0)
    specs = {
        ("Gaming", "CATEGORY"): (200, 0, 0.0),    # đủ dài, đủ phủ, còn hoạt động
        ("roblox", "TAG"): (200, 5, 0.0),         # ngừng xuất hiện 5 ngày trước dữ liệu cuối
        ("short", "TAG"): (60, 0, 0.0),           # quá ngắn
        ("sparse", "TAG"): (200, 0, 0.3),         # thiếu ~30% số ngày
    }
    rows = []
    for (name, kind), (days, stop_early, missing) in specs.items():
        for k in range(days):
            ds = end - pd.Timedelta(days=days - 1 - k)
            last_days = k >= days - stop_early
            if last_days or (0 < k < days - 1 and rng.random() < missing):
                continue
            rows.append(dict(ds=ds, topic_name=name, topic_type=kind, total_views=1_000_000 + 1_000 * k,
                             total_likes=40_000, total_comments=2_000, trending_video_count=50,
                             total_country_appearances=80, engagement_rate=0.042))
    return pd.DataFrame(rows)


class DirectModelValidationTests(ReportsL1BaseTestCase):
    """Luật đầu vào của N-BEATSx/TFT (không cần torch): dự báo trực tiếp 14 ngày, chủ đề như lúc đánh giá."""

    def setUp(self):
        super().setUp()
        from apps.reports_l1.services.deep_predictors import _GoldCache

        gold = build_direct_gold_df()
        index, catalog = self.registry._build_parquet_index(gold)
        with self.registry._state_lock:
            self.registry._topic_index, self.registry._topics_catalog = index, catalog
        _GoldCache.set_override(gold)
        self.addCleanup(_GoldCache.set_override, None)

    def _predictors(self):
        from apps.reports_l1.services.deep_predictors import NBeatsxPredictor, TFTPredictor

        return [NBeatsxPredictor(self.registry), TFTPredictor(self.registry)]

    def test_origin_is_day_after_gold_and_sub_window_is_allowed(self):
        for p in self._predictors():
            ok = p.validate_request("Gaming", "2026-10-20", 14)
            self.assertEqual((ok["offset"], str(ok["origin"].date())), (0, "2026-10-20"))
            sub = p.validate_request("Gaming", "2026-10-24", 10)     # ngày 5–14 của lần dự báo
            self.assertEqual(sub["offset"], 4)
            past = p.validate_request("Gaming", "2026-09-01", 14)    # mốc trong quá khứ: origin = target
            self.assertEqual((past["offset"], past["gap_days"]), (0, 0))

    def test_rejects_gap_stale_short_and_sparse_topics(self):
        cases = [
            (("Gaming", "2026-10-24", 14), "gap_too_large"),
            (("roblox", "2026-10-20", 14), "stale_topic"),
            (("short", "2026-10-20", 14), "insufficient_history"),
            (("sparse", "2026-10-20", 14), "sparse_history"),
            (("không-có", "2026-10-20", 14), "topic_not_found"),
        ]
        from apps.reports_l1.services.local_predictor import ForecastInputError

        for p in self._predictors():
            for args, code in cases:
                with self.assertRaises(ForecastInputError, msg=(p.model_type, args)) as ctx:
                    p.validate_request(*args)
                self.assertEqual(ctx.exception.code, code, (p.model_type, args, ctx.exception.message))

    def test_api_rejects_direct_model_gap_without_spending_quota(self):
        url = reverse("market-research-list")
        with patch("apps.reports_l1.views.execute_forecast_task.delay") as mock_delay:
            for model_type in ("NBEATSX_14DAY", "TFT_14DAY"):
                res = self.client.post(url, {"report": self.report.id, "topic_name": "Gaming", "target_date": "2026-11-01",
                                             "model_type": model_type}, format="json")
                self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.data)
                self.assertIn("target_date", res.data)
            mock_delay.assert_not_called()
        self.user.refresh_from_db()
        self.assertEqual(self.user.used_quota, 0)


def _deep_stack_ready(predictor_cls) -> bool:
    import importlib.util
    from pathlib import Path
    from django.conf import settings as dj

    folder = Path(dj.MODEL_CACHE_DIR) / predictor_cls.artifact_dir
    libs = ("torch", "neuralforecast") if predictor_cls.__name__.startswith("NBeats") else ("torch", "pytorch_forecasting")
    return (all(importlib.util.find_spec(m) for m in libs)
            and all((folder / f).exists() for f in predictor_cls.artifact_files + ("reference_forecast.json",))
            and (Path(dj.MODEL_CACHE_DIR) / "gold_topic_timeseries.parquet").exists())


class DirectModelReproducesNotebookTests(TestCase):
    """
    Chạy model thật trên Gold thật và so với dự báo 'future' trong ZIP của notebook (reference_forecast.json).
    Bỏ qua khi máy chưa có torch/neuralforecast/pytorch-forecasting hoặc chưa chạy publish_deep_models.
    """

    def _check(self, predictor_cls):
        import json
        from pathlib import Path
        from django.conf import settings as dj
        from apps.reports_l1.services.deep_predictors import _GoldCache

        if not _deep_stack_ready(predictor_cls):
            self.skipTest(f"Chưa có thư viện hoặc trọng số cho {predictor_cls.model_type}")
        _GoldCache.set_override(None)
        # Các test khác nạp Gold giả vào ModelRegistry (singleton): dựng lại chỉ mục từ Gold thật.
        registry = ModelRegistry()
        real_index, real_catalog = registry._build_parquet_index(
            pd.read_parquet(Path(dj.MODEL_CACHE_DIR) / "gold_topic_timeseries.parquet"))
        with registry._state_lock:
            saved = registry._topic_index, registry._topics_catalog, registry._initialized
            registry._topic_index, registry._topics_catalog, registry._initialized = real_index, real_catalog, True

        def restore():
            with registry._state_lock:
                registry._topic_index, registry._topics_catalog, registry._initialized = saved

        self.addCleanup(restore)
        ref = json.loads((Path(dj.MODEL_CACHE_DIR) / predictor_cls.artifact_dir / "reference_forecast.json").read_text("utf-8"))
        p = predictor_cls(registry)
        uids = sorted(ref["views"])
        for uid in [u for u in uids if u.startswith("CATEGORY::")][:3] + [u for u in uids if u.startswith("TAG::")][:2]:
            rows, _ = p._raw_topic(uid.split("::", 1)[1])
            got = p._forecast(rows, uid, pd.Timestamp(ref["origin"]))["views"]
            np.testing.assert_allclose(got, np.array(ref["views"][uid]), rtol=2e-3, atol=50, err_msg=uid)

    def test_nbeatsx_matches_notebook_05_forecast(self):
        from apps.reports_l1.services.deep_predictors import NBeatsxPredictor

        self._check(NBeatsxPredictor)

    def test_tft_matches_notebook_06_forecast(self):
        from apps.reports_l1.services.deep_predictors import TFTPredictor

        self._check(TFTPredictor)
