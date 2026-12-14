from datetime import date, datetime, timedelta
import logging
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

from .model_registry import ModelRegistry

logger = logging.getLogger(__name__)


class ForecastInputError(ValueError):
    """Đầu vào dự báo không hợp lệ (chủ đề lạ, thiếu lịch sử, mốc quá xa). Không phải lỗi hệ thống."""

    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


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

    MIN_HISTORY_DAYS = 30   # lag_30 cần đủ 30 ngày lịch trước mốc dự báo
    MIN_OBSERVED_LAST_30 = 15  # tối thiểu số ngày quan sát thật trong 30 ngày (phần còn lại được ffill)
    SEED_WINDOW_DAYS = 35   # cửa sổ đặc trưng (tối đa lag_30 + biên)
    MAX_GAP_DAYS = 60       # số ngày tối đa được dự báo đệ quy qua khoảng trống sau dữ liệu cuối

    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()

    def _resolve_topic_id(self, topic_name: str, metadata: Dict[str, Any]) -> int:
        """
        `topic_to_id` của notebook 02 khóa theo `topic_name` chính xác (phân biệt hoa/thường).
        Không còn ngầm map chủ đề lạ về id 0 (id 0 là tag "2025").
        """
        topic_to_id = metadata.get("topic_to_id", {})
        if topic_name in topic_to_id:
            return int(topic_to_id[topic_name])
        raise ForecastInputError(
            f"Chủ đề '{topic_name}' không có trong tập huấn luyện của model (topic_to_id).",
            code="topic_not_in_model",
        )

    def validate_request(self, topic_name: str, target_date_str: str, horizon_days: int | None = None) -> Dict[str, Any]:
        """
        Kiểm tra đầu vào KHÔNG cần nạp model (dùng được ở Web worker / serializer):
        - Chủ đề phải có trong Gold (trả về tên chuẩn).
        - Phải có đủ `MIN_HISTORY_DAYS` ngày lịch sử TRƯỚC `target_date` (không dùng dữ liệu tương lai).
        - `target_date` không được cách ngày dữ liệu cuối quá `MAX_GAP_DAYS` ngày.
        """
        canonical = self.registry.resolve_topic_name(topic_name)
        if canonical is None:
            raise ForecastInputError(
                f"Không tìm thấy chủ đề '{topic_name}' trong dữ liệu Gold.", code="topic_not_found"
            )
        ts_idx = self.registry.get_topic_index(canonical)
        target_dt = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        observed_before = [d for d in ts_idx.dates if d < target_date_str]
        if not observed_before:
            raise ForecastInputError(
                f"Chủ đề '{canonical}' chưa có dữ liệu trước {target_date_str} "
                f"(dữ liệu bắt đầu {ts_idx.dates[0]}).",
                code="insufficient_history",
            )
        first_dt = datetime.strptime(ts_idx.dates[0], "%Y-%m-%d").date()
        last_dt = datetime.strptime(observed_before[-1], "%Y-%m-%d").date()
        span_days = (last_dt - first_dt).days + 1
        if span_days < self.MIN_HISTORY_DAYS:
            earliest = first_dt + timedelta(days=self.MIN_HISTORY_DAYS)
            hint = (
                f" Hãy chọn từ {earliest.isoformat()} trở đi."
                if target_dt < earliest
                else f" Dữ liệu trước mốc này chỉ trải từ {first_dt.isoformat()} đến {last_dt.isoformat()}."
            )
            raise ForecastInputError(
                f"Cần ít nhất {self.MIN_HISTORY_DAYS} ngày lịch sử trước ngày dự báo cho '{canonical}'.{hint}",
                code="insufficient_history",
            )
        window_start = (last_dt - timedelta(days=29)).isoformat()
        observed_in_window = sum(1 for d in observed_before if d >= window_start)
        if observed_in_window < self.MIN_OBSERVED_LAST_30:
            raise ForecastInputError(
                f"Dữ liệu của '{canonical}' quá thưa: chỉ {observed_in_window}/30 ngày có quan sát "
                f"trong 30 ngày tính đến {last_dt.isoformat()} (cần ≥ {self.MIN_OBSERVED_LAST_30}).",
                code="sparse_history",
            )
        gap_days = (target_dt - last_dt).days - 1
        if gap_days > self.MAX_GAP_DAYS:
            raise ForecastInputError(
                f"Ngày dự báo cách ngày dữ liệu cuối ({last_dt.isoformat()}) {gap_days} ngày, "
                f"vượt giới hạn {self.MAX_GAP_DAYS} ngày dự báo đệ quy qua khoảng trống.",
                code="gap_too_large",
            )
        return {"topic_name": canonical, "last_observed": last_dt, "gap_days": gap_days}

    def _get_seed_history(
        self,
        topic_name: str,
        last_observed: date,
    ) -> Tuple[List[float], List[float], float, int]:
        """
        Lấy `SEED_WINDOW_DAYS` ngày LỊCH (không phải số dòng) kết thúc tại `last_observed`
        (ngày quan sát cuối TRƯỚC target_date). Ngày thiếu trong Gold được ffill cho đầu vào,
        nên lag_7 / lag_30 luôn đúng 7 / 30 ngày trước.
        Trả về (views, supply, engagement trung vị, số ngày quan sát thật trong 30 ngày cuối).
        """
        ts_idx = self.registry.get_topic_index(topic_name)
        last_str = last_observed.isoformat()
        lookback_start = (last_observed - timedelta(days=self.SEED_WINDOW_DAYS + 60)).isoformat()
        records = [ts_idx.by_date[d] for d in ts_idx.dates if lookback_start <= d <= last_str]

        views_by_day = {r["ds"]: float(r["total_views"]) for r in records}
        supply_by_day = {r["ds"]: float(r.get("trending_video_count", 0)) for r in records}

        views_arr: List[float] = []
        supply_arr: List[float] = []
        observed_last_30 = 0
        last_view = None
        last_supply = None
        first_needed = last_observed - timedelta(days=self.SEED_WINDOW_DAYS - 1)
        # Bắt đầu sớm hơn để có giá trị ffill cho ngày đầu cửa sổ nếu ngày đó bị thiếu
        day = datetime.strptime(lookback_start, "%Y-%m-%d").date()
        while day <= last_observed:
            key = day.isoformat()
            if key in views_by_day:
                last_view = views_by_day[key]
                last_supply = supply_by_day[key]
                if day > last_observed - timedelta(days=30):
                    observed_last_30 += 1
            if day >= first_needed:
                views_arr.append(last_view)
                supply_arr.append(last_supply)
            day += timedelta(days=1)

        # Đầu cửa sổ chưa có quan sát nào để ffill -> lấp bằng quan sát đầu tiên (bfill)
        first_valid = next((v for v in views_arr if v is not None), None)
        first_supply = next((v for v in supply_arr if v is not None), 0.0)
        views_arr = [first_valid if v is None else v for v in views_arr]
        supply_arr = [first_supply if v is None else v for v in supply_arr]

        eng_rates = [
            float(r.get("engagement_rate", 0.0))
            for r in records[-30:]
            if float(r.get("engagement_rate", 0.0) or 0.0) > 0
        ]
        avg_eng = float(np.median(eng_rates)) if eng_rates else 0.04
        return views_arr, supply_arr, avg_eng, observed_last_30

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
        checked = self.validate_request(topic_name, target_date_str)
        topic_name = checked["topic_name"]
        last_observed: date = checked["last_observed"]
        gap_days: int = checked["gap_days"]

        model, metadata = self.registry.get_model_and_metadata()
        topic_id = self._resolve_topic_id(topic_name, metadata)
        feature_cols = metadata.get("feature_columns") or self.DEFAULT_FEATURE_COLS

        views_arr, supply_arr, avg_eng_rate, observed_last_30 = self._get_seed_history(topic_name, last_observed)
        log_views_history = [float(np.log1p(max(0.0, v))) for v in views_arr]
        baseline_log_30 = float(np.mean(log_views_history[-30:]))
        last_video_supply = float(supply_arr[-1])

        trained_metrics = metadata.get("metrics", {})
        trained_mae = float(trained_metrics.get("mae", 4_745_122))
        trained_mape = float(trained_metrics.get("mape", 17.09))
        base_rel_error = max(0.08, min(0.35, trained_mape / 100.0))

        forecast_timeline: List[Dict[str, Any]] = []
        first_step_dt = datetime.combine(last_observed + timedelta(days=1), datetime.min.time())

        # Dự báo tự hồi quy bắt đầu NGAY SAU ngày quan sát cuối. Nếu target_date nằm sau khoảng
        # trống `gap_days`, các bước trong khoảng trống vẫn được dự báo (để nối lag) nhưng không trả về.
        total_steps = gap_days + horizon_days
        for step in range(total_steps):
            step_date = first_step_dt + timedelta(days=step)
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

            # Đẩy dự báo bước t vào cửa sổ trượt để tính đặc trưng cho bước t+1
            log_views_history.append(stabilized_log)
            if step < gap_days:
                continue

            out_step = step - gap_days
            # Dải tin cậy mở rộng nhẹ theo căn bậc hai của số bước kể từ dữ liệu thật cuối cùng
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
                    "step": out_step + 1,
                    "views": views_int,
                    "predicted_views": views_int,
                    "likes": likes_est,
                    "comments": comments_est,
                    "lower_bound": int(round(lower_bound)),
                    "upper_bound": int(round(upper_bound)),
                }
            )

        views_values = [item["views"] for item in forecast_timeline]
        total_predicted = int(sum(views_values))
        avg_daily = int(round(float(np.mean(views_values)))) if views_values else 0
        peak_item = max(forecast_timeline, key=lambda x: x["views"])

        # Tốc độ tăng trưởng so với trung bình 30 ngày lịch sử gần nhất
        hist_avg_30 = float(np.mean(views_arr[-30:])) if views_arr else 0.0
        growth_rate = round(((avg_daily - hist_avg_30) / hist_avg_30) * 100.0, 2) if hist_avg_30 > 0 else 0.0

        return {
            "topic_name": topic_name,
            "target_date": target_date_str,
            "model_type": model_type,
            "horizon_days": horizon_days,
            "inference_source": "LOCAL",
            "input_window": {
                "last_observed_date": last_observed.isoformat(),
                "gap_days": gap_days,
                "observed_days_last_30": observed_last_30,
                "missing_days_filled_last_30": 30 - observed_last_30,
            },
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
