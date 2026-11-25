from datetime import datetime
import logging
from typing import Any, Dict, List

from core.policies.policy_loader import get_policies
from .model_registry import ModelRegistry

logger = logging.getLogger(__name__)


class SeriesStitcherService:
    """
    Dịch vụ hợp nhất & tối ưu truyền tải chuỗi thời gian cho Frontend (Bài toán 8 & 9):
    1. Trích xuất K ngày dữ liệu thực tế liền kề trước `target_date` từ In-Memory Parquet Index.
    2. Chuẩn hóa về DTO duy nhất:
       `{ "ds": "YYYY-MM-DD", "views": ..., "likes": ..., "comments": ..., "lower_bound": ..., "upper_bound": ..., "segment": "historical" | "forecast" }`.
    3. Tự động gom nhóm theo tuần (`granularity=auto|daily|weekly`) khi kỳ hạn dự báo > 90 ngày.
    """

    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()
        self.policies = get_policies()

    def normalize_historical_points(self, raw_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        points: List[Dict[str, Any]] = []
        for r in raw_records:
            points.append(
                {
                    "ds": r["ds"],
                    "views": int(r.get("total_views", 0)),
                    "likes": int(r.get("total_likes", 0)),
                    "comments": int(r.get("total_comments", 0)),
                    "lower_bound": None,
                    "upper_bound": None,
                    "segment": "historical",
                }
            )
        return points

    def normalize_forecast_points(self, forecast_result: Dict[str, Any] | None) -> List[Dict[str, Any]]:
        if not isinstance(forecast_result, dict):
            return []
        timeline = forecast_result.get("timeline") or []
        points: List[Dict[str, Any]] = []
        for item in timeline:
            ds_val = item.get("ds") or item.get("date")
            if not ds_val:
                continue
            views_val = item.get("views") if item.get("views") is not None else item.get("predicted_views", 0)
            points.append(
                {
                    "ds": str(ds_val),
                    "views": int(round(float(views_val or 0))),
                    "likes": int(round(float(item["likes"]))) if item.get("likes") is not None else None,
                    "comments": int(round(float(item["comments"]))) if item.get("comments") is not None else None,
                    "lower_bound": int(round(float(item["lower_bound"]))) if item.get("lower_bound") is not None else None,
                    "upper_bound": int(round(float(item["upper_bound"]))) if item.get("upper_bound") is not None else None,
                    "segment": "forecast",
                }
            )
        return points

    @staticmethod
    def _downsample_segment_weekly(points: List[Dict[str, Any]], segment: str) -> List[Dict[str, Any]]:
        """
        Gom nhóm từng khối 7 ngày liên tiếp thành 1 điểm tuần, giữ nguyên thang đo
        lượt xem trung bình ngày (`views`) đồng thời đính kèm `total_views` và `days_count`.
        """
        if not points:
            return []

        downsampled: List[Dict[str, Any]] = []
        for idx in range(0, len(points), 7):
            chunk = points[idx : idx + 7]
            n = len(chunk)
            avg_views = int(round(sum(p["views"] for p in chunk) / n))
            total_views = int(sum(p["views"] for p in chunk))

            likes_vals = [p["likes"] for p in chunk if p.get("likes") is not None]
            comments_vals = [p["comments"] for p in chunk if p.get("comments") is not None]
            lower_vals = [p["lower_bound"] for p in chunk if p.get("lower_bound") is not None]
            upper_vals = [p["upper_bound"] for p in chunk if p.get("upper_bound") is not None]

            downsampled.append(
                {
                    "ds": chunk[0]["ds"],
                    "bucket_end_ds": chunk[-1]["ds"],
                    "days_count": n,
                    "views": avg_views,
                    "total_views": total_views,
                    "likes": int(round(sum(likes_vals) / len(likes_vals))) if likes_vals else None,
                    "comments": int(round(sum(comments_vals) / len(comments_vals))) if comments_vals else None,
                    "lower_bound": int(round(sum(lower_vals) / len(lower_vals))) if lower_vals else None,
                    "upper_bound": int(round(sum(upper_vals) / len(upper_vals))) if upper_vals else None,
                    "segment": segment,
                }
            )
        return downsampled

    def build_unified_series(
        self,
        topic_name: str,
        target_date_str: str,
        horizon_days: int,
        forecast_result: Dict[str, Any] | None,
        historical_days: int | None = None,
        granularity: str = "auto",
    ) -> Dict[str, Any]:
        default_hist = int(self.policies.get("frontend_delivery_policy.default_historical_window_days", 30))
        max_hist = int(self.policies.get("frontend_delivery_policy.max_historical_window_days", 90))
        downsample_threshold = int(
            self.policies.get("frontend_delivery_policy.auto_downsample_threshold_days", 90)
        )

        if historical_days is None:
            hist_window = default_hist
        else:
            hist_window = max(0, min(int(historical_days), max_hist))

        raw_hist = self.registry.get_historical_window(
            topic_name=topic_name,
            end_before_date_str=target_date_str,
            window_days=hist_window,
        )
        historical_points = self.normalize_historical_points(raw_hist)
        forecast_points = self.normalize_forecast_points(forecast_result)

        # Đảm bảo không trùng lặp mốc ngày nối tiếp tại target_date
        if forecast_points:
            first_forecast_ds = forecast_points[0]["ds"]
            historical_points = [p for p in historical_points if p["ds"] < first_forecast_ds]

        g_mode = (granularity or "auto").strip().lower()
        if g_mode == "auto":
            effective_granularity = "weekly" if horizon_days > downsample_threshold else "daily"
        elif g_mode in {"daily", "weekly"}:
            effective_granularity = g_mode
        else:
            effective_granularity = "daily"

        if effective_granularity == "weekly":
            historical_points = self._downsample_segment_weekly(historical_points, "historical")
            forecast_points = self._downsample_segment_weekly(forecast_points, "forecast")

        unified_points = historical_points + forecast_points

        return {
            "topic_name": topic_name,
            "target_date": target_date_str,
            "horizon_days": horizon_days,
            "granularity": effective_granularity,
            "historical_points_count": len(historical_points),
            "forecast_points_count": len(forecast_points),
            "total_points_count": len(unified_points),
            "points": unified_points,
        }