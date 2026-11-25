from datetime import datetime, timedelta
import logging
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

from .model_registry import ModelRegistry

logger = logging.getLogger(__name__)


class LocalTrendPredictor:
    """
    Bộ suy luận cục bộ sử dụng Model LightGBM & In-Memory Indexed Parquet từ `ModelRegistry`.
    - Độ phức tạp truy xuất lịch sử: O(1) / O(log N + K) trên RAM (không đọc đĩa trên request).
    - Trích xuất đầy đủ 22 đặc trưng theo đúng hợp đồng huấn luyện `02_train_forecasting_14day.ipynb`.
    """

    DEFAULT_FEATURE_COLS = [
        "topic_id",
        "lag_1",
        "lag_2",
        "lag_3",
        "lag_7",
        "lag_14",
        "lag_21",
        "lag_30",
        "rolling_mean_7",
        "rolling_std_7",
        "rolling_mean_14",
        "rolling_mean_30",
        "rolling_max_7",
        "velocity_3d",
        "momentum_ratio_7_30",
        "video_supply_lag_1",
        "day_of_week",
        "is_weekend",
        "sin_week",
        "cos_week",
        "sin_year",
        "cos_year",
    ]

    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()

    def _resolve_topic_id(self, topic_name: str, metadata: Dict[str, Any]) -> int:
        topic_to_id = metadata.get("topic_to_id", {})
        if topic_name in topic_to_id:
            return int(topic_to_id[topic_name])

        target_lower = topic_name.strip().lower()
        for k, v in topic_to_id.items():
            if str(k).strip().lower() == target_lower:
                return int(v)
        return 0

    def _get_seed_history(
        self,
        topic_name: str,
        target_date_str: str,
        target_date_dt: datetime,
    ) -> Tuple[List[float], List[float], float]:
        """
        Lấy chuỗi lịch sử 35 ngày gần nhất trước `target_date_str` từ O(1) In-Memory Index.
        Nếu chủ đề mới chưa đủ 30 ngày lịch sử, tự nội suy mượt dựa trên trung bình toàn cục.
        """
        records = self.registry.get_historical_window(
            topic_name=topic_name,
            end_before_date_str=target_date_str,
            window_days=35,
        )

        # Nếu target_date nằm sau ngày cuối cùng của dataset Gold (vd: dự báo cho tương lai gần),
        # lấy 35 điểm dữ liệu mới nhất hiện có trong Gold Parquet.
        if len(records) < 30:
            ts_idx = self.registry.get_topic_index(topic_name)
            if ts_idx and len(ts_idx.dates) >= 30:
                last_35_dates = ts_idx.dates[-35:]
                records = [ts_idx.by_date[d] for d in last_35_dates]

        if len(records) >= 30:
            views_arr = [float(r["total_views"]) for r in records]
            supply_arr = [float(r.get("trending_video_count", 15)) for r in records]
            eng_rates = [float(r.get("engagement_rate", 0.04)) for r in records if r.get("engagement_rate", 0) > 0]
            avg_eng = float(np.median(eng_rates)) if eng_rates else 0.04
            return views_arr, supply_arr, avg_eng

        # Fallback tất định (deterministic) khi gặp chủ đề hoàn toàn mới ngoài danh mục Gold
        base_views = 1_500_000.0
        views_arr = []
        supply_arr = []
        for i in range(35, 0, -1):
            d = target_date_dt - timedelta(days=i)
            weekend_boost = 1.06 if d.weekday() in (5, 6) else 0.98
            views_arr.append(base_views * weekend_boost)
            supply_arr.append(15.0)
        return views_arr, supply_arr, 0.04

    def _build_step_features(
        self,
        topic_id: int,
        log_views_history: List[float],
        last_video_supply: float,
        step_date: datetime,
        feature_cols: List[str],
    ) -> pd.DataFrame:
        """
        Tạo đúng 1 dòng vector 22 đặc trưng tại thời điểm `step_date`
        theo công thức chuẩn trong `02_train_forecasting_14day.ipynb`.
        """
        lag_1 = log_views_history[-1]
        lag_2 = log_views_history[-2]
        lag_3 = log_views_history[-3]
        lag_7 = log_views_history[-7]
        lag_14 = log_views_history[-14]
        lag_21 = log_views_history[-21]
        lag_30 = log_views_history[-30]

        r7 = np.asarray(log_views_history[-7:], dtype=np.float64)
        r14 = np.asarray(log_views_history[-14:], dtype=np.float64)
        r30 = np.asarray(log_views_history[-30:], dtype=np.float64)

        rolling_mean_7 = float(np.mean(r7))
        rolling_std_7 = float(np.std(r7, ddof=1)) if len(r7) > 1 else 0.0
        rolling_mean_14 = float(np.mean(r14))
        rolling_mean_30 = float(np.mean(r30))
        rolling_max_7 = float(np.max(r7))

        # Theo notebook 02_train_forecasting_14day.ipynb: hiệu số trên thang log1p
        velocity_3d = lag_1 - lag_3
        momentum_ratio_7_30 = rolling_mean_7 - rolling_mean_30
        video_supply_lag_1 = float(last_video_supply)

        day_of_week = step_date.weekday()
        is_weekend = 1 if day_of_week >= 5 else 0
        day_of_year = step_date.timetuple().tm_yday

        sin_week = float(np.sin(2.0 * np.pi * day_of_week / 7.0))
        cos_week = float(np.cos(2.0 * np.pi * day_of_week / 7.0))
        sin_year = float(np.sin(2.0 * np.pi * day_of_year / 365.25))
        cos_year = float(np.cos(2.0 * np.pi * day_of_year / 365.25))

        features = {
            "topic_id": topic_id,
            "lag_1": lag_1,
            "lag_2": lag_2,
            "lag_3": lag_3,
            "lag_7": lag_7,
            "lag_14": lag_14,
            "lag_21": lag_21,
            "lag_30": lag_30,
            "rolling_mean_7": rolling_mean_7,
            "rolling_std_7": rolling_std_7,
            "rolling_mean_14": rolling_mean_14,
            "rolling_mean_30": rolling_mean_30,
            "rolling_max_7": rolling_max_7,
            "velocity_3d": velocity_3d,
            "momentum_ratio_7_30": momentum_ratio_7_30,
            "video_supply_lag_1": video_supply_lag_1,
            "day_of_week": day_of_week,
            "is_weekend": is_weekend,
            "sin_week": sin_week,
            "cos_week": cos_week,
            "sin_year": sin_year,
            "cos_year": cos_year,
        }
        return pd.DataFrame([features])[feature_cols]

    def predict(
        self,
        topic_name: str,
        target_date_str: str,
        horizon_days: int = 14,
        model_type: str = "LGBM_14DAY",
    ) -> Dict[str, Any]:
        model, metadata = self.registry.get_model_and_metadata()
        target_date_dt = datetime.strptime(target_date_str, "%Y-%m-%d")

        topic_id = self._resolve_topic_id(topic_name, metadata)
        feature_cols = metadata.get("feature_columns") or self.DEFAULT_FEATURE_COLS

        views_arr, supply_arr, avg_eng_rate = self._get_seed_history(
            topic_name=topic_name,
            target_date_str=target_date_str,
            target_date_dt=target_date_dt,
        )
        log_views_history = [float(np.log1p(max(0.0, v))) for v in views_arr]
        baseline_log_30 = float(np.mean(log_views_history[-30:]))
        last_video_supply = float(supply_arr[-1])

        trained_metrics = metadata.get("metrics", {})
        trained_mae = float(trained_metrics.get("mae", 4_745_122))
        trained_mape = float(trained_metrics.get("mape", 17.09))
        base_rel_error = max(0.08, min(0.35, trained_mape / 100.0))

        forecast_timeline: List[Dict[str, Any]] = []

        # Dự báo tự hồi quy (Autoregressive Multi-Step Forecasting) theo từng ngày
        for step in range(horizon_days):
            step_date = target_date_dt + timedelta(days=step)
            step_date_str = step_date.strftime("%Y-%m-%d")

            X_step = self._build_step_features(
                topic_id=topic_id,
                log_views_history=log_views_history,
                last_video_supply=last_video_supply,
                step_date=step_date,
                feature_cols=feature_cols,
            )

            raw_pred = float(model.predict(X_step)[0])

            # Model LGBM được huấn luyện trên biến mục tiêu `log_views = log1p(total_views)` (~10..23)
            if raw_pred < 50.0:
                # Ổn định nhẹ về đường cơ sở 30 ngày khi dự báo xa (> 14 ngày) để chống trôi lệch
                damp_weight = 0.0 if step < 14 else min(0.15, (step - 13) * 0.002)
                stabilized_log = ((1.0 - damp_weight) * raw_pred) + (damp_weight * baseline_log_30)
                pred_views = float(np.expm1(max(0.0, stabilized_log)))
            else:
                pred_views = max(0.0, raw_pred)
                stabilized_log = float(np.log1p(pred_views))

            # Dải tin cậy mở rộng nhẹ theo căn bậc hai của bước dự báo
            uncertainty_ratio = min(0.55, base_rel_error * (1.0 + 0.04 * np.sqrt(step)))
            lower_bound = max(0.0, pred_views * (1.0 - uncertainty_ratio))
            upper_bound = pred_views * (1.0 + uncertainty_ratio)

            views_int = int(round(pred_views))
            likes_est = int(round(views_int * avg_eng_rate * 0.92))
            comments_est = int(round(views_int * avg_eng_rate * 0.08))

            forecast_timeline.append(
                {
                    "ds": step_date_str,
                    "date": step_date_str,
                    "views": views_int,
                    "predicted_views": views_int,
                    "likes": likes_est,
                    "comments": comments_est,
                    "lower_bound": int(round(lower_bound)),
                    "upper_bound": int(round(upper_bound)),
                }
            )

            # Đẩy dự báo bước t vào cửa sổ trượt để tính đặc trưng cho bước t+1
            log_views_history.append(stabilized_log)

        views_values = [item["views"] for item in forecast_timeline]
        total_predicted = int(sum(views_values))
        avg_daily = int(round(float(np.mean(views_values)))) if views_values else 0
        peak_item = max(forecast_timeline, key=lambda x: x["views"])

        # Tính tốc độ tăng trưởng so với trung bình 30 ngày lịch sử gần nhất
        hist_avg_30 = float(np.mean(views_arr[-30:])) if views_arr else 0.0
        growth_rate = round(((avg_daily - hist_avg_30) / hist_avg_30) * 100.0, 2) if hist_avg_30 > 0 else 0.0

        return {
            "topic_name": topic_name,
            "target_date": target_date_str,
            "model_type": model_type,
            "horizon_days": horizon_days,
            "inference_source": "LOCAL",
            "metrics": {
                "model_name": "lgbm_trend_forecaster_14day.pkl",
                "trained_mae": round(trained_mae, 2),
                "trained_mape": round(trained_mape, 2),
            },
            "timeline": forecast_timeline,
            "summary": {
                "total_predicted_views": total_predicted,
                "average_daily_views": avg_daily,
                "peak_views": peak_item["views"],
                "peak_date": peak_item["ds"],
                "growth_rate": growth_rate,
            },
        }