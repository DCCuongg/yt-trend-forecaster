#!/usr/bin/env python3
"""
E2E Live Docker Benchmark Suite for yt-trend-forecaster
=======================================================
Chạy kiểm thử hiệu năng và độ chính xác trực tiếp trên hệ thống Docker đang hoạt động:
1. Đo tốc độ (Latency: Min, Median, Mean, P95, Max) toàn bộ các nhóm REST API (/api/v1/...).
2. Kiểm chứng các bài toán tối ưu kiến trúc:
  - Cold/Warm-up Inference vs Redis Distributed Cache Hit (L1 Models & L2 Channel Advisor).
  - Redis Ephemeral Status Polling (< 2ms) & header X-Poll-Interval-Ms.
  - Payload Splitting (List vs Detail) & Lazy Series Hydration.
  - Role-Based Artifact Loading (web vs worker) qua /api/v1/health/.
  - Atomic Quota Reservation dưới tải đồng thời (Concurrent Race-Condition Check).
3. Đánh giá độ chính xác (MAE, RMSE, MAPE, WAPE, Peak Timing Error, P10-P90 Coverage)
   của 3 mô hình LGBM_14DAY, NBEATSX_14DAY, TFT_14DAY trên 14 ngày cuối cùng của
   2 chủ đề phổ biến nhất trong gold_topic_timeseries.parquet.
4. Lưu chuỗi dự đoán chi tiết từng ngày so với thực tế và vẽ biểu đồ PNG trực quan.

Xuất kết quả ra thư mục `e2e_benchmarks/results/`:
- benchmark_report.json
- api_latency_benchmark.csv
- optimization_comparison.csv
- model_accuracy_14d.csv
- daily_predictions_vs_actual.csv
- BENCHMARK_SUMMARY.md
- charts/*.png
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import string
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

MODELS_TO_EVALUATE = ["LGBM_14DAY", "NBEATSX_14DAY", "TFT_14DAY"]


# ==============================================================================
# HTTP CLIENT (Zero external dependencies - works on both Host & Docker container)
# ==============================================================================
class APIClient:
    def __init__(self, base_url: str, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None

    def request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        use_auth: bool = True,
    ) -> Tuple[int, Any, Dict[str, str], float, int]:
        """
        Trả về: (status_code, parsed_body, response_headers, latency_ms, payload_bytes)
        """
        url = f"{self.base_url}{path}"
        req_headers: Dict[str, str] = {"Accept": "application/json"}
        if use_auth and self.access_token:
            req_headers["Authorization"] = f"Bearer {self.access_token}"
        if headers:
            req_headers.update(headers)

        data_bytes: Optional[bytes] = None
        if payload is not None:
            req_headers.setdefault("Content-Type", "application/json")
            data_bytes = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url=url, data=data_bytes, headers=req_headers, method=method.upper())

        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read()
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                body = self._decode_body(raw_bytes)
                return resp.status, body, resp_headers, elapsed_ms, len(raw_bytes)
        except urllib.error.HTTPError as err:
            raw_bytes = err.read()
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            resp_headers = {k.lower(): v for k, v in err.headers.items()} if err.headers else {}
            body = self._decode_body(raw_bytes)
            return err.code, body, resp_headers, elapsed_ms, len(raw_bytes)

    @staticmethod
    def _decode_body(raw_bytes: bytes) -> Any:
        if not raw_bytes:
            return {}
        text = raw_bytes.decode("utf-8", errors="replace")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw_text": text[:500]}


# ==============================================================================
# GROUND TRUTH LOADER (gold_topic_timeseries.parquet)
# ==============================================================================
def find_parquet_path() -> Optional[Path]:
    candidates = [
        Path("/app/model_cache/gold_topic_timeseries.parquet"),
        Path("/app/data_cache/gold_topic_timeseries.parquet"),
        Path("backend/data_cache/gold_topic_timeseries.parquet"),
        Path("backend/model_cache/gold_topic_timeseries.parquet"),
        Path("../backend/data_cache/gold_topic_timeseries.parquet"),
        Path("../backend/model_cache/gold_topic_timeseries.parquet"),
    ]
    for p in candidates:
        if p.exists():
            return p.resolve()
    return None


def load_ground_truth_last_14_days(
    parquet_path: Path,
    requested_topics: Optional[List[str]] = None,
    horizon_days: int = 14,
) -> Dict[str, Any]:
    """
    Đọc gold_topic_timeseries.parquet, tìm ngày cuối cùng của bộ dữ liệu,
    xác định `target_date` = max_date - (horizon_days - 1) ngày,
    và trích xuất chuỗi thực tế (Ground Truth) 14 ngày cuối cùng 14 ngày lịch sử liền trước.
    """
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError(
            "Không tìm thấy thư viện `pandas`/`pyarrow` để đọc file Parquet. "
            "Hãy chạy script này bên trong container Docker hoặc cài đặt `pandas pyarrow` trên máy host."
        ) from exc

    df = pd.read_parquet(parquet_path)
    df["ds"] = pd.to_datetime(df["ds"]).dt.normalize()
    df["ds_str"] = df["ds"].dt.strftime("%Y-%m-%d")
    df["topic_name"] = df["topic_name"].astype(str).str.strip()

    global_max_dt = df["ds"].max()
    global_min_dt = df["ds"].min()
    target_dt = global_max_dt - pd.Timedelta(days=horizon_days - 1)
    target_date_str = target_dt.strftime("%Y-%m-%d")
    max_date_str = global_max_dt.strftime("%Y-%m-%d")

    past_df = df[df["ds"] < target_dt]
    topics_with_max = set(df[df["ds"] == global_max_dt]["topic_name"].unique())

    eligible_scores: List[Tuple[str, float, str]] = []
    for topic, grp in past_df.groupby("topic_name"):
        if topic not in topics_with_max:
            continue
        first_d = grp["ds"].min()
        last_d = grp["ds"].max()
        span_days = (target_dt - first_d).days
        obs_days = grp["ds"].nunique()
        coverage = obs_days / max(1, span_days)
        has_prev_day = (last_d == (target_dt - pd.Timedelta(days=1)))
        if span_days >= 140 and coverage >= 0.90 and has_prev_day:
            total_views = float(grp["total_views"].sum())
            t_type = str(grp["topic_type"].iloc[0]) if "topic_type" in grp.columns else "CATEGORY"
            eligible_scores.append((topic, total_views, t_type))

    eligible_scores.sort(key=lambda x: x[1], reverse=True)
    eligible_map = {t: (v, tt) for t, v, tt in eligible_scores}

    chosen_topics: List[str] = []
    if requested_topics:
        for req in requested_topics:
            req_clean = req.strip()
            if req_clean in eligible_map:
                chosen_topics.append(req_clean)
            else:
                matches = [t for t in eligible_map if t.lower() == req_clean.lower()]
                if len(matches) == 1:
                    chosen_topics.append(matches[0])

    for topic, _, _ in eligible_scores:
        if len(chosen_topics) >= 2:
            break
        if topic not in chosen_topics:
            chosen_topics.append(topic)

    topics_ground_truth: Dict[str, Dict[str, Any]] = {}
    for topic in chosen_topics:
        sub = (
            df[(df["topic_name"] == topic) & (df["ds"] >= target_dt) & (df["ds"] <= global_max_dt)]
            .sort_values("ds")
            .drop_duplicates("ds_str", keep="last")
        )
        records = []
        for _, row in sub.iterrows():
            records.append(
                {
                    "ds": str(row["ds_str"]),
                    "total_views": int(round(float(row["total_views"]))),
                    "total_likes": int(round(float(row.get("total_likes", 0) or 0))),
                    "total_comments": int(round(float(row.get("total_comments", 0) or 0))),
                    "engagement_rate": round(float(row.get("engagement_rate", 0.0) or 0.0), 6),
                }
            )

        hist_start_dt = target_dt - pd.Timedelta(days=horizon_days)
        hist_sub = (
            df[(df["topic_name"] == topic) & (df["ds"] >= hist_start_dt) & (df["ds"] < target_dt)]
            .sort_values("ds")
            .drop_duplicates("ds_str", keep="last")
        )
        history_records = [
            {
                "ds": str(row["ds_str"]),
                "total_views": int(round(float(row["total_views"]))),
            }
            for _, row in hist_sub.iterrows()
        ]

        hist_views_sum, topic_type = eligible_map.get(topic, (0.0, "CATEGORY"))
        topics_ground_truth[topic] = {
            "topic_name": topic,
            "topic_type": topic_type,
            "historical_total_views": int(round(hist_views_sum)),
            "target_date": target_date_str,
            "end_date": max_date_str,
            "horizon_days": horizon_days,
            "history_records": history_records,
            "records": records,
        }

    return {
        "parquet_path": str(parquet_path),
        "dataset_min_date": global_min_dt.strftime("%Y-%m-%d"),
        "dataset_max_date": max_date_str,
        "evaluation_target_date": target_date_str,
        "horizon_days": horizon_days,
        "selected_topics": chosen_topics,
        "ground_truth": topics_ground_truth,
    }


# ==============================================================================
# METRICS & STATS HELPERS
# ==============================================================================
def summarize_latencies(times_ms: List[float]) -> Dict[str, Any]:
    if not times_ms:
        return {"count": 0, "min_ms": None, "median_ms": None, "mean_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(times_ms)
    n = len(ordered)
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "count": n,
        "min_ms": round(ordered[0], 2),
        "median_ms": round(statistics.median(ordered), 2),
        "mean_ms": round(statistics.mean(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
        "max_ms": round(ordered[-1], 2),
    }


def compute_forecast_accuracy(
    actual_records: List[Dict[str, Any]],
    forecast_timeline: List[Dict[str, Any]],
) -> Dict[str, Any]:
    actual_by_ds = {r["ds"]: r for r in actual_records}
    paired = []
    for pt in forecast_timeline:
        ds = pt.get("ds") or pt.get("date")
        if ds in actual_by_ds:
            act = float(actual_by_ds[ds]["total_views"])
            pred = float(pt.get("views") if pt.get("views") is not None else pt.get("predicted_views", 0))
            lo = pt.get("lower_bound")
            hi = pt.get("upper_bound")
            paired.append(
                {
                    "ds": ds,
                    "actual_views": int(round(act)),
                    "predicted_views": int(round(pred)),
                    "lower_bound": int(round(float(lo))) if lo is not None else None,
                    "upper_bound": int(round(float(hi))) if hi is not None else None,
                    "abs_error": round(abs(pred - act), 2),
                    "pct_error": round((abs(pred - act) / act) * 100.0, 2) if act > 0 else None,
                }
            )

    if not paired:
        return {"matched_days": 0, "error": "Không khớp được mốc ngày nào giữa forecast và ground truth."}

    abs_errors = [p["abs_error"] for p in paired]
    sq_errors = [(p["predicted_views"] - p["actual_views"]) ** 2 for p in paired]
    pct_errors = [p["pct_error"] for p in paired if p["pct_error"] is not None]

    sum_actual = sum(p["actual_views"] for p in paired)
    sum_pred = sum(p["predicted_views"] for p in paired)
    sum_abs_err = sum(abs_errors)

    mae = sum_abs_err / len(paired)
    rmse = math.sqrt(sum(sq_errors) / len(paired))
    mape = statistics.mean(pct_errors) if pct_errors else 0.0
    wape = (sum_abs_err / sum_actual) * 100.0 if sum_actual > 0 else 0.0
    total_vol_err_pct = ((sum_pred - sum_actual) / sum_actual) * 100.0 if sum_actual > 0 else 0.0

    act_peak = max(paired, key=lambda x: x["actual_views"])
    pred_peak = max(paired, key=lambda x: x["predicted_views"])
    d_act = datetime.strptime(act_peak["ds"], "%Y-%m-%d").date()
    d_pred = datetime.strptime(pred_peak["ds"], "%Y-%m-%d").date()
    peak_timing_err_days = abs((d_pred - d_act).days)

    bounded = [p for p in paired if p["lower_bound"] is not None and p["upper_bound"] is not None]
    in_interval = sum(
        1 for p in bounded if p["lower_bound"] <= p["actual_views"] <= p["upper_bound"]
    )
    coverage_pct = (in_interval / len(bounded)) * 100.0 if bounded else None

    return {
        "matched_days": len(paired),
        "actual_total_views": int(sum_actual),
        "predicted_total_views": int(sum_pred),
        "total_volume_bias_pct": round(total_vol_err_pct, 2),
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "mape_pct": round(mape, 2),
        "wape_pct": round(wape, 2),
        "actual_peak_date": act_peak["ds"],
        "actual_peak_views": act_peak["actual_views"],
        "predicted_peak_date": pred_peak["ds"],
        "predicted_peak_views": pred_peak["predicted_views"],
        "peak_timing_error_days": peak_timing_err_days,
        "interval_coverage_pct": round(coverage_pct, 2) if coverage_pct is not None else None,
        "daily_comparison": paired,
    }


# ==============================================================================
# ASYNC POLLING HELPER FOR RESEARCH ITEMS
# ==============================================================================
def wait_for_forecast_completion(
    client: APIClient,
    item_id: int,
    timeout_sec: float = 120.0,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    deadline = time.perf_counter() + timeout_sec
    poll_logs: List[Dict[str, Any]] = []

    while time.perf_counter() < deadline:
        st_code, body, resp_headers, lat_ms, size_bytes = client.request(
            "GET", f"/api/v1/reports/items/{item_id}/status/"
        )
        poll_header = resp_headers.get("x-poll-interval-ms")
        poll_logs.append(
            {
                "status_code": st_code,
                "latency_ms": round(lat_ms, 2),
                "payload_bytes": size_bytes,
                "task_status": body.get("status") if isinstance(body, dict) else None,
                "source": body.get("source") if isinstance(body, dict) else None,
                "x_poll_interval_ms": poll_header,
            }
        )
        if st_code == 200 and isinstance(body, dict):
            t_status = str(body.get("status", "")).upper()
            if t_status in {"COMPLETED", "SUCCESS", "FAILED"}:
                return body, poll_logs
        time.sleep(0.15)

    raise TimeoutError(f"Tác vụ dự báo item #{item_id} không hoàn tất sau {timeout_sec}s.")


# ==============================================================================
# BENCHMARK SUITE RUNNER
# ==============================================================================
def run_benchmark_suite(args: argparse.Namespace) -> Dict[str, Any]:
    client = APIClient(base_url=args.base_url, timeout=args.timeout)
    print(f"=== [1/4] KIỂM TRA SỨC KHỎE DOCKER SERVER ({args.base_url}) ===")

    health_latencies: List[float] = []
    health_snapshot: Dict[str, Any] = {}
    for _ in range(args.api_iterations):
        code, body, _, lat_ms, _ = client.request("GET", "/api/v1/health/", use_auth=False)
        if code != 200:
            raise RuntimeError(f"Server chưa sẵn sàng tại {args.base_url}/api/v1/health/ (HTTP {code}): {body}")
        health_latencies.append(lat_ms)
        health_snapshot = body

    print(
        f"  -> Health OK | role={health_snapshot.get('process_role')} | "
        f"mode={health_snapshot.get('inference_mode')} | median={summarize_latencies(health_latencies)['median_ms']} ms"
    )

    parquet_path = find_parquet_path()
    if not parquet_path:
        raise FileNotFoundError("Không tìm thấy gold_topic_timeseries.parquet để lấy 14 ngày cuối thực tế.")
    requested_topics = [t.strip() for t in args.topics.split(",") if t.strip()] if args.topics else None
    gt_bundle = load_ground_truth_last_14_days(parquet_path, requested_topics=requested_topics, horizon_days=14)
    eval_topics = gt_bundle["selected_topics"]
    eval_target_date = gt_bundle["evaluation_target_date"]
    print(
        f"  -> Dataset Gold: {gt_bundle['dataset_min_date']} .. {gt_bundle['dataset_max_date']} | "
        f"14 ngày cuối bắt đầu từ target_date={eval_target_date} | Chủ đề test: {eval_topics}"
    )

    rand_tag = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    bench_user = f"bench_{rand_tag}"
    bench_pass = f"BenchPass@{rand_tag}99"

    api_timings: Dict[str, Dict[str, Any]] = {
        "GET /api/v1/health/": {"method": "GET", "endpoint": "/api/v1/health/", "latencies": health_latencies, "payload_bytes": []}
    }

    def record_call(label: str, method: str, path: str, payload=None, use_auth: bool = True) -> Tuple[int, Any, Dict[str, str], float, int]:
        code, body, hdrs, lat_ms, sz = client.request(method, path, payload=payload, use_auth=use_auth)
        entry = api_timings.setdefault(
            label,
            {"method": method, "endpoint": path, "latencies": [], "payload_bytes": [], "last_status": code},
        )
        entry["latencies"].append(lat_ms)
        entry["payload_bytes"].append(sz)
        entry["last_status"] = code
        return code, body, hdrs, lat_ms, sz

    # 1. Auth Endpoints
    code, reg_body, _, _, _ = record_call(
        "POST /api/v1/auth/register/",
        "POST",
        "/api/v1/auth/register/",
        payload={
            "username": bench_user,
            "email": f"{bench_user}@example.com",
            "first_name": "Benchmark",
            "last_name": "Runner",
            "password": bench_pass,
            "password_confirm": bench_pass,
            "role": "CREATOR",
        },
        use_auth=False,
    )
    if code not in (200, 201):
        raise RuntimeError(f"Đăng ký user benchmark thất bại (HTTP {code}): {reg_body}")

    code, login_body, _, _, _ = record_call(
        "POST /api/v1/auth/login/",
        "POST",
        "/api/v1/auth/login/",
        payload={"username": bench_user, "password": bench_pass},
        use_auth=False,
    )
    if code != 200 or "access" not in login_body:
        raise RuntimeError(f"Đăng nhập user benchmark thất bại (HTTP {code}): {login_body}")
    client.access_token = login_body["access"]
    client.refresh_token = login_body["refresh"]

    for _ in range(args.api_iterations):
        record_call("GET /api/v1/auth/profile/", "GET", "/api/v1/auth/profile/")
    record_call(
        "PATCH /api/v1/auth/profile/",
        "PATCH",
        "/api/v1/auth/profile/",
        payload={"first_name": "BenchmarkUpdated"},
    )
    code, ref_body, _, _, _ = record_call(
        "POST /api/v1/auth/refresh/",
        "POST",
        "/api/v1/auth/refresh/",
        payload={"refresh": client.refresh_token},
        use_auth=False,
    )
    if code == 200 and "access" in ref_body:
        client.access_token = ref_body["access"]
        if "refresh" in ref_body:
            client.refresh_token = ref_body["refresh"]

    # 2. Topic Catalog
    for _ in range(args.api_iterations):
        record_call("GET /api/v1/reports/topics/", "GET", "/api/v1/reports/topics/")
        record_call("GET /api/v1/reports/topics/?search=game", "GET", "/api/v1/reports/topics/?search=game")

    # 3. TrendReport CRUD
    code, report_body, _, _, _ = record_call(
        "POST /api/v1/reports/list/",
        "POST",
        "/api/v1/reports/list/",
        payload={
            "title": f"E2E Benchmark Report {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
            "description": "Automated benchmark comparing LGBM, N-BEATSx, TFT on last 14 days.",
        },
    )
    if code not in (200, 201):
        raise RuntimeError(f"Tạo TrendReport thất bại (HTTP {code}): {report_body}")
    report_id = report_body["id"]

    record_call(
        "PATCH /api/v1/reports/list/{id}/",
        "PATCH",
        f"/api/v1/reports/list/{report_id}/",
        payload={"description": "Updated description during benchmark"},
    )

    print("\n=== [2/4] CHẠY DỰ BÁO 3 MODELS TRÊN 14 NGÀY CUỐI & ĐO WARM-UP vs CACHE ===")
    optimization_results: Dict[str, Any] = {}
    warmup_vs_cache_rows: List[Dict[str, Any]] = []
    model_accuracy_rows: List[Dict[str, Any]] = []
    created_item_ids: List[int] = []
    all_status_poll_logs: List[Dict[str, Any]] = []

    for topic in eval_topics:
        gt_records = gt_bundle["ground_truth"][topic]["records"]
        hist_records = gt_bundle["ground_truth"][topic].get("history_records", [])
        for model_type in MODELS_TO_EVALUATE:
            print(f"  -> Testing {model_type} | topic='{topic}' | target_date={eval_target_date} ...")

            t0_e2e = time.perf_counter()
            code, create_res, _, dispatch_ms, _ = record_call(
                "POST /api/v1/reports/research/ (Async 202 Dispatch)",
                "POST",
                "/api/v1/reports/research/",
                payload={
                    "report": report_id,
                    "topic_name": topic,
                    "target_date": eval_target_date,
                    "model_type": model_type,
                    "horizon_days": 14,
                    "force_refresh": True,
                },
            )
            if code not in (201, 202):
                print(f"     [WARN] {model_type} ({topic}) trả HTTP {code}: {create_res}")
                model_accuracy_rows.append(
                    {
                        "topic_name": topic,
                        "model_type": model_type,
                        "status": f"HTTP_{code}",
                        "error": json.dumps(create_res, ensure_ascii=False),
                    }
                )
                continue

            item_id = create_res["id"]
            created_item_ids.append(item_id)

            final_st: Dict[str, Any] = {}
            if code == 202:
                final_st, poll_logs = wait_for_forecast_completion(client, item_id, timeout_sec=args.timeout)
                all_status_poll_logs.extend(poll_logs)
                e2e_warmup_ms = (time.perf_counter() - t0_e2e) * 1000.0
                worker_exec_ms = final_st.get("execution_duration_ms") or round(e2e_warmup_ms, 2)
                task_ok = str(final_st.get("status", "")).upper() in {"COMPLETED", "SUCCESS"}
            else:
                e2e_warmup_ms = dispatch_ms
                worker_exec_ms = create_res.get("execution_duration_ms") or round(dispatch_ms, 2)
                task_ok = True

            _, detail_item, _, _, _ = record_call(
                "GET /api/v1/reports/research/{id}/",
                "GET",
                f"/api/v1/reports/research/{item_id}/",
            )
            _, _, _, _, _ = record_call(
                "GET /api/v1/reports/items/{id}/series/",
                "GET",
                f"/api/v1/reports/items/{item_id}/series/?granularity=daily&historical_days=30",
            )

            if not task_ok or detail_item.get("status") != "SUCCESS":
                err_msg = detail_item.get("error_message") or final_st.get("error_message")
                print(f"     [FAIL] {model_type} ({topic}) thất bại: {err_msg}")
                model_accuracy_rows.append(
                    {
                        "topic_name": topic,
                        "model_type": model_type,
                        "status": "FAILED",
                        "error": str(err_msg),
                    }
                )
                continue

            forecast_result = detail_item.get("forecast_result") or {}
            timeline = forecast_result.get("timeline") or []
            acc_metrics = compute_forecast_accuracy(gt_records, timeline)

            # Lần 2: Cache Hit
            t0_cache = time.perf_counter()
            code_c, create_res_c, _, dispatch_cache_ms, _ = record_call(
                "POST /api/v1/reports/research/ (Async 202 Dispatch)",
                "POST",
                "/api/v1/reports/research/",
                payload={
                    "report": report_id,
                    "topic_name": topic,
                    "target_date": eval_target_date,
                    "model_type": model_type,
                    "horizon_days": 14,
                    "force_refresh": False,
                },
            )
            cache_hit_flag = False
            worker_cache_ms = 0.0
            e2e_cache_ms = dispatch_cache_ms
            if code_c in (201, 202):
                item_id_c = create_res_c["id"]
                created_item_ids.append(item_id_c)
                if code_c == 202:
                    final_st_c, poll_logs_c = wait_for_forecast_completion(client, item_id_c, timeout_sec=args.timeout)
                    all_status_poll_logs.extend(poll_logs_c)
                    e2e_cache_ms = (time.perf_counter() - t0_cache) * 1000.0
                    worker_cache_ms = float(final_st_c.get("execution_duration_ms") or e2e_cache_ms)
                _, detail_c, _, _, _ = client.request("GET", f"/api/v1/reports/research/{item_id_c}/")
                fc_c = (detail_c.get("forecast_result") or {}) if isinstance(detail_c, dict) else {}
                cache_hit_flag = bool(fc_c.get("cache_hit", False))

            speedup_worker = round(float(worker_exec_ms) / max(0.1, float(worker_cache_ms)), 2) if worker_cache_ms else None
            speedup_e2e = round(e2e_warmup_ms / max(0.1, e2e_cache_ms), 2)

            warmup_vs_cache_rows.append(
                {
                    "scenario": f"L1 Forecast ({model_type} | {topic})",
                    "warmup_worker_ms": round(float(worker_exec_ms), 2),
                    "cached_worker_ms": round(float(worker_cache_ms), 2),
                    "worker_speedup_x": speedup_worker,
                    "warmup_e2e_ms": round(e2e_warmup_ms, 2),
                    "cached_e2e_ms": round(e2e_cache_ms, 2),
                    "e2e_speedup_x": speedup_e2e,
                    "cache_hit_verified": cache_hit_flag,
                }
            )

            model_accuracy_rows.append(
                {
                    "topic_name": topic,
                    "model_type": model_type,
                    "model_name": (forecast_result.get("metrics") or {}).get("model_name", model_type),
                    "target_date": eval_target_date,
                    "horizon_days": 14,
                    "status": "SUCCESS",
                    "warmup_worker_ms": round(float(worker_exec_ms), 2),
                    "cached_worker_ms": round(float(worker_cache_ms), 2),
                    "speedup_x": speedup_worker,
                    "actual_total_views": acc_metrics["actual_total_views"],
                    "predicted_total_views": acc_metrics["predicted_total_views"],
                    "total_volume_bias_pct": acc_metrics["total_volume_bias_pct"],
                    "mae": acc_metrics["mae"],
                    "rmse": acc_metrics["rmse"],
                    "mape_pct": acc_metrics["mape_pct"],
                    "wape_pct": acc_metrics["wape_pct"],
                    "actual_peak_date": acc_metrics["actual_peak_date"],
                    "predicted_peak_date": acc_metrics["predicted_peak_date"],
                    "peak_timing_error_days": acc_metrics["peak_timing_error_days"],
                    "interval_coverage_pct": acc_metrics["interval_coverage_pct"],
                    "history_records": hist_records,
                    "daily_comparison": acc_metrics["daily_comparison"],
                }
            )
            print(
                f"     -> OK | Worker Warm={worker_exec_ms}ms vs Cache={worker_cache_ms}ms ({speedup_worker}x) | "
                f"WAPE={acc_metrics['wape_pct']}% | MAPE={acc_metrics['mape_pct']}% | PeakErr={acc_metrics['peak_timing_error_days']}d"
            )

    print("\n=== [3/4] KIỂM CHỨNG CÁC BÀI TOÁN TỐI ƯU HỆ THỐNG ===")

    poll_latencies = [p["latency_ms"] for p in all_status_poll_logs if p["status_code"] == 200]
    redis_poll_hits = sum(1 for p in all_status_poll_logs if p.get("source") == "redis")
    observed_backoff_headers = sorted(
        {p["x_poll_interval_ms"] for p in all_status_poll_logs if p.get("x_poll_interval_ms") is not None}
    )
    optimization_results["redis_status_polling"] = {
        "total_polls": len(all_status_poll_logs),
        "redis_source_hits": redis_poll_hits,
        "latency_stats": summarize_latencies(poll_latencies),
        "observed_x_poll_interval_ms_headers": observed_backoff_headers,
    }
    if poll_latencies:
        api_timings["GET /api/v1/reports/items/{id}/status/ (Redis)"] = {
            "method": "GET",
            "endpoint": "/api/v1/reports/items/{id}/status/",
            "latencies": poll_latencies,
            "payload_bytes": [p["payload_bytes"] for p in all_status_poll_logs if p["status_code"] == 200],
            "last_status": 200,
        }

    list_latencies: List[float] = []
    list_sizes: List[int] = []
    detail_latencies: List[float] = []
    detail_sizes: List[int] = []
    detail_sample: Dict[str, Any] = {}

    for _ in range(args.api_iterations):
        _, _, _, l_ms, l_sz = record_call("GET /api/v1/reports/list/", "GET", "/api/v1/reports/list/")
        list_latencies.append(l_ms)
        list_sizes.append(l_sz)

        _, d_body, _, d_ms, d_sz = record_call("GET /api/v1/reports/list/{id}/", "GET", f"/api/v1/reports/list/{report_id}/")
        detail_latencies.append(d_ms)
        detail_sizes.append(d_sz)
        if isinstance(d_body, dict):
            detail_sample = d_body

    items_in_detail = detail_sample.get("research_items") or []
    hydrated_flags = [bool(it.get("has_hydrated_series")) for it in items_in_detail]
    avg_list_bytes = int(statistics.mean(list_sizes)) if list_sizes else 0
    avg_detail_bytes = int(statistics.mean(detail_sizes)) if detail_sizes else 0
    payload_reduction_pct = (
        round((1.0 - (avg_list_bytes / avg_detail_bytes)) * 100.0, 2) if avg_detail_bytes > 0 else 0.0
    )
    optimization_results["payload_splitting_and_lazy_hydration"] = {
        "report_list_avg_bytes": avg_list_bytes,
        "report_detail_avg_bytes": avg_detail_bytes,
        "list_vs_detail_bandwidth_saved_pct": payload_reduction_pct,
        "total_items_in_report": len(items_in_detail),
        "hydrated_series_flags_per_item": hydrated_flags,
        "lazy_hydration_verified": (
            len(hydrated_flags) >= 2 and hydrated_flags[0] is True and all(f is False for f in hydrated_flags[1:])
        ),
    }

    for _ in range(min(5, args.api_iterations)):
        record_call(
            "POST /api/v1/advisor/niche-recommend/",
            "POST",
            "/api/v1/advisor/niche-recommend/",
            payload={"keywords": ["gaming", "minecraft", "gameplay"], "category": "Gaming", "top_k": 5},
        )

    code_adv1, _, _, adv_cold_ms, _ = record_call(
        "POST /api/v1/advisor/analyze-channel/ (Cold)",
        "POST",
        "/api/v1/advisor/analyze-channel/",
        payload={"channel_url": "https://www.youtube.com/@MrBeast", "force_refresh": True, "top_k": 5},
    )
    code_adv2, adv_body2, _, adv_cached_ms, _ = record_call(
        "POST /api/v1/advisor/analyze-channel/ (Cached)",
        "POST",
        "/api/v1/advisor/analyze-channel/",
        payload={"channel_url": "https://www.youtube.com/@MrBeast", "force_refresh": False, "top_k": 5},
    )
    if code_adv1 == 200 and code_adv2 == 200:
        adv_speedup = round(adv_cold_ms / max(0.1, adv_cached_ms), 2)
        warmup_vs_cache_rows.append(
            {
                "scenario": "L2 Channel Advisor (@MrBeast)",
                "warmup_worker_ms": round(adv_cold_ms, 2),
                "cached_worker_ms": round(adv_cached_ms, 2),
                "worker_speedup_x": adv_speedup,
                "warmup_e2e_ms": round(adv_cold_ms, 2),
                "cached_e2e_ms": round(adv_cached_ms, 2),
                "e2e_speedup_x": adv_speedup,
                "cache_hit_verified": bool(adv_body2.get("cache_hit", False)),
            }
        )
    record_call("GET /api/v1/advisor/history/", "GET", "/api/v1/advisor/history/")

    mr_status = (health_snapshot.get("checks") or {}).get("model_registry") or {}
    optimization_results["role_based_resource_isolation"] = {
        "web_process_role": health_snapshot.get("process_role"),
        "web_ml_model_loaded": mr_status.get("ml_model_loaded"),
        "web_indexed_topics_count": mr_status.get("indexed_topics_count"),
        "isolation_verified": (
            health_snapshot.get("process_role") == "web"
            and mr_status.get("ml_model_loaded") is False
            and (mr_status.get("indexed_topics_count") or 0) > 0
        ),
    }

    _, prof_before, _, _, _ = client.request("GET", "/api/v1/auth/profile/")
    rem_before = int(prof_before.get("remaining_quota", 0))
    burst_count = min(6, rem_before)
    if burst_count >= 2:
        burst_payload = {
            "report": report_id,
            "topic_name": eval_topics[0],
            "target_date": eval_target_date,
            "model_type": "LGBM_14DAY",
            "horizon_days": 14,
            "force_refresh": False,
        }

        def _fire_concurrent(_):
            return client.request("POST", "/api/v1/reports/research/", payload=burst_payload)

        burst_results = []
        with ThreadPoolExecutor(max_workers=burst_count) as pool:
            futs = [pool.submit(_fire_concurrent, idx) for idx in range(burst_count)]
            for f in as_completed(futs):
                st, b, _, l_ms, _ = f.result()
                burst_results.append({"status": st, "latency_ms": round(l_ms, 2), "id": b.get("id") if isinstance(b, dict) else None})
                if isinstance(b, dict) and b.get("id"):
                    created_item_ids.append(b["id"])

        accepted_cnt = sum(1 for r in burst_results if r["status"] in (201, 202))
        _, prof_after, _, _, _ = client.request("GET", "/api/v1/auth/profile/")
        rem_after = int(prof_after.get("remaining_quota", 0))
        optimization_results["atomic_concurrent_dispatch"] = {
            "concurrent_requests_sent": burst_count,
            "accepted_http_202_count": accepted_cnt,
            "quota_before": rem_before,
            "quota_after": rem_after,
            "quota_deducted": rem_before - rem_after,
            "atomic_consistency_verified": (rem_before - rem_after) == accepted_cnt,
            "dispatch_latencies_ms": [r["latency_ms"] for r in burst_results],
        }

    if not args.keep_data:
        record_call("DELETE /api/v1/reports/list/{id}/", "DELETE", f"/api/v1/reports/list/{report_id}/")
        if client.refresh_token:
            record_call(
                "POST /api/v1/auth/logout/",
                "POST",
                "/api/v1/auth/logout/",
                payload={"refresh": client.refresh_token},
            )

    api_summary_rows: List[Dict[str, Any]] = []
    for label, info in api_timings.items():
        stats = summarize_latencies(info["latencies"])
        avg_bytes = int(statistics.mean(info["payload_bytes"])) if info["payload_bytes"] else 0
        api_summary_rows.append(
            {
                "endpoint_label": label,
                "method": info["method"],
                "endpoint": info["endpoint"],
                "last_status": info.get("last_status", 200),
                "samples": stats["count"],
                "min_ms": stats["min_ms"],
                "median_ms": stats["median_ms"],
                "mean_ms": stats["mean_ms"],
                "p95_ms": stats["p95_ms"],
                "max_ms": stats["max_ms"],
                "avg_payload_bytes": avg_bytes,
            }
        )

    return {
        "benchmark_metadata": {
            "executed_at_utc": datetime.now(timezone.utc).isoformat(),
            "base_url": args.base_url,
            "api_iterations": args.api_iterations,
            "dataset_date_range": f"{gt_bundle['dataset_min_date']} -> {gt_bundle['dataset_max_date']}",
            "evaluation_window": f"{eval_target_date} -> {gt_bundle['dataset_max_date']} (14 days)",
            "evaluated_topics": eval_topics,
            "evaluated_models": MODELS_TO_EVALUATE,
        },
        "health_snapshot": health_snapshot,
        "api_latency_benchmark": api_summary_rows,
        "warmup_vs_cache_benchmark": warmup_vs_cache_rows,
        "optimization_checks": optimization_results,
        "model_accuracy_14d": model_accuracy_rows,
    }


# ==============================================================================
# CHART RENDERER (Actual vs Predicted PNGs)
# ==============================================================================
def _safe_slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_") or "item"


def _format_views_axis(val: float, _pos: Any) -> str:
    abs_v = abs(val)
    if abs_v >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if abs_v >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{int(val)}"


def render_forecast_charts(report: Dict[str, Any], charts_dir: Path) -> List[Path]:
    """
    Vẽ biểu đồ PNG so sánh Thực tế vs Dự báo 14 ngày:
    - 1 biểu đồ chi tiết cho mỗi cặp (Chủ đề, Model) kèm vùng tin cậy P10-P90.
    - 1 biểu đồ tổng hợp so sánh cả 3 models trên cùng 1 chủ đề.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter
    except ImportError:
        print("  [WARN] Không tìm thấy `matplotlib`, bỏ qua bước vẽ biểu đồ PNG.")
        return []

    charts_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: List[Path] = []

    success_rows = [
        r for r in report.get("model_accuracy_14d", [])
        if r.get("status") == "SUCCESS" and r.get("daily_comparison")
    ]
    if not success_rows:
        return saved_paths

    model_styles = {
        "LGBM_14DAY": {"color": "#2563EB", "marker": "s", "label": "LightGBM (14d)"},
        "NBEATSX_14DAY": {"color": "#D97706", "marker": "^", "label": "N-BEATSx (14d)"},
        "TFT_14DAY": {"color": "#7C3AED", "marker": "D", "label": "TFT (14d)"},
    }

    # A. Biểu đồ riêng cho từng cặp (Chủ đề, Model)
    for row in success_rows:
        topic = row["topic_name"]
        m_type = row["model_type"]
        style = model_styles.get(m_type, {"color": "#2563EB", "marker": "o", "label": m_type})
        hist = row.get("history_records") or []
        daily = row["daily_comparison"]

        hist_dates = [h["ds"][5:] for h in hist]
        hist_vals = [h["total_views"] for h in hist]

        fc_dates = [d["ds"][5:] for d in daily]
        act_vals = [d["actual_views"] for d in daily]
        pred_vals = [d["predicted_views"] for d in daily]
        lo_vals = [d["lower_bound"] for d in daily]
        hi_vals = [d["upper_bound"] for d in daily]

        all_dates = hist_dates + fc_dates
        x_hist = list(range(len(hist_dates)))
        x_fc = list(range(len(hist_dates), len(all_dates)))

        fig, ax = plt.subplots(figsize=(11, 5), dpi=150)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        if x_hist:
            ax.plot(
                x_hist, hist_vals,
                color="#64748B", linestyle="-", linewidth=1.8, marker="o", markersize=4,
                label="Lịch sử (14 ngày trước)",
            )
            ax.plot(
                [x_hist[-1], x_fc[0]], [hist_vals[-1], act_vals[0]],
                color="#111827", linestyle=":", linewidth=1.3,
            )

        if all(lo is not None and hi is not None for lo, hi in zip(lo_vals, hi_vals)):
            ax.fill_between(
                x_fc, lo_vals, hi_vals,
                color=style["color"], alpha=0.14, label="Dải tin cậy P10–P90",
            )

        ax.plot(
            x_fc, act_vals,
            color="#111827", linewidth=2.3, marker="o", markersize=5,
            label="Thực tế (Ground Truth)",
        )
        ax.plot(
            x_fc, pred_vals,
            color=style["color"], linewidth=2.2, linestyle="--",
            marker=style["marker"], markersize=5,
            label=f"Dự báo ({style['label']})",
        )

        ax.axvline(x=x_fc[0] - 0.5, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.8)

        cov_str = f"{row['interval_coverage_pct']}%" if row.get("interval_coverage_pct") is not None else "N/A"
        ax.set_title(
            f"[{topic}] {style['label']} — Thực tế vs. Dự báo 14 ngày (Từ {row['target_date']})\n"
            f"WAPE: {row['wape_pct']:.2f}%  |  MAPE: {row['mape_pct']:.2f}%  |  "
            f"MAE: {row['mae']:,.0f}  |  Lệch đỉnh: {row['peak_timing_error_days']} ngày  |  Phủ P10–P90: {cov_str}",
            fontsize=10.5, fontweight="bold", pad=12, color="#111827",
        )
        ax.set_ylabel("Lượt xem (Views)", fontsize=10, color="#1F2937")
        ax.set_xlabel("Ngày (MM-DD)", fontsize=10, color="#1F2937")
        ax.set_xticks(range(len(all_dates)))
        ax.set_xticklabels(all_dates, rotation=45, ha="right", fontsize=8.5)
        ax.yaxis.set_major_formatter(FuncFormatter(_format_views_axis))
        ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.5)

        plt.tight_layout()
        out_file = charts_dir / f"{_safe_slug(topic)}_{m_type}_14d.png"
        fig.savefig(out_file, dpi=150)
        plt.close(fig)
        saved_paths.append(out_file)

    # B. Biểu đồ tổng hợp so sánh 3 models trên cùng 1 chủ đề
    by_topic: Dict[str, List[Dict[str, Any]]] = {}
    for row in success_rows:
        by_topic.setdefault(row["topic_name"], []).append(row)

    for topic, rows in by_topic.items():
        ref = rows[0]
        hist = ref.get("history_records") or []
        daily_ref = ref["daily_comparison"]

        hist_dates = [h["ds"][5:] for h in hist]
        hist_vals = [h["total_views"] for h in hist]
        fc_dates = [d["ds"][5:] for d in daily_ref]
        act_vals = [d["actual_views"] for d in daily_ref]

        all_dates = hist_dates + fc_dates
        x_hist = list(range(len(hist_dates)))
        x_fc = list(range(len(hist_dates), len(all_dates)))

        fig, ax = plt.subplots(figsize=(11.5, 5.2), dpi=150)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        if x_hist:
            ax.plot(
                x_hist, hist_vals,
                color="#64748B", linewidth=1.6, marker="o", markersize=3.5,
                label="Lịch sử (14 ngày trước)",
            )
            ax.plot([x_hist[-1], x_fc[0]], [hist_vals[-1], act_vals[0]], color="#111827", linestyle=":", linewidth=1.3)

        ax.plot(
            x_fc, act_vals,
            color="#111827", linewidth=2.6, marker="o", markersize=5.5,
            label="Thực tế (Ground Truth)", zorder=5,
        )

        for row in rows:
            m_type = row["model_type"]
            style = model_styles.get(m_type, {"color": "#2563EB", "marker": "o", "label": m_type})
            pred_vals = [d["predicted_views"] for d in row["daily_comparison"]]
            ax.plot(
                x_fc, pred_vals,
                color=style["color"], linewidth=2.0, linestyle="--",
                marker=style["marker"], markersize=4.8,
                label=f"{style['label']} (WAPE {row['wape_pct']:.2f}%)",
            )

        ax.axvline(x=x_fc[0] - 0.5, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.8)
        ax.set_title(
            f"[{topic}] So sánh tổng hợp 3 mô hình dự báo vs. Thực tế (14 ngày cuối)",
            fontsize=11, fontweight="bold", pad=12, color="#111827",
        )
        ax.set_ylabel("Lượt xem (Views)", fontsize=10, color="#1F2937")
        ax.set_xlabel("Ngày (MM-DD)", fontsize=10, color="#1F2937")
        ax.set_xticks(range(len(all_dates)))
        ax.set_xticklabels(all_dates, rotation=45, ha="right", fontsize=8.5)
        ax.yaxis.set_major_formatter(FuncFormatter(_format_views_axis))
        ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.5)

        plt.tight_layout()
        comp_file = charts_dir / f"{_safe_slug(topic)}_all_models_comparison.png"
        fig.savefig(comp_file, dpi=150)
        plt.close(fig)
        saved_paths.append(comp_file)

    return saved_paths


# ==============================================================================
# EXPORT ARTIFACTS (JSON, CSVs, PNG CHARTS, MARKDOWN SUMMARY)
# ==============================================================================
def export_benchmark_outputs(report: Dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Full JSON Report
    json_path = output_dir / "benchmark_report.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. API Latency CSV
    api_csv = output_dir / "api_latency_benchmark.csv"
    api_fields = [
        "endpoint_label", "method", "endpoint", "last_status",
        "samples", "min_ms", "median_ms", "mean_ms", "p95_ms", "max_ms", "avg_payload_bytes",
    ]
    with api_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=api_fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(report["api_latency_benchmark"])

    # 3. Warm-up vs Cache CSV
    opt_csv = output_dir / "optimization_comparison.csv"
    opt_fields = [
        "scenario", "warmup_worker_ms", "cached_worker_ms", "worker_speedup_x",
        "warmup_e2e_ms", "cached_e2e_ms", "e2e_speedup_x", "cache_hit_verified",
    ]
    with opt_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=opt_fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(report["warmup_vs_cache_benchmark"])

    # 4. Model Accuracy 14-day CSV
    acc_csv = output_dir / "model_accuracy_14d.csv"
    acc_fields = [
        "topic_name", "model_type", "model_name", "target_date", "horizon_days", "status",
        "warmup_worker_ms", "cached_worker_ms", "speedup_x",
        "actual_total_views", "predicted_total_views", "total_volume_bias_pct",
        "mae", "rmse", "mape_pct", "wape_pct",
        "actual_peak_date", "predicted_peak_date", "peak_timing_error_days",
        "interval_coverage_pct", "error",
    ]
    with acc_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=acc_fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(report["model_accuracy_14d"])

    # 5. Daily Predictions vs Actual CSV
    daily_csv = output_dir / "daily_predictions_vs_actual.csv"
    daily_fields = [
        "topic_name", "model_type", "ds", "actual_views", "predicted_views",
        "lower_bound", "upper_bound", "abs_error", "pct_error",
    ]
    daily_rows: List[Dict[str, Any]] = []
    for r in report["model_accuracy_14d"]:
        if r.get("status") != "SUCCESS":
            continue
        for day_pt in r.get("daily_comparison") or []:
            daily_rows.append(
                {
                    "topic_name": r["topic_name"],
                    "model_type": r["model_type"],
                    **day_pt,
                }
            )
    with daily_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=daily_fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(daily_rows)

    # 6. Render PNG Charts
    chart_files = render_forecast_charts(report, output_dir / "charts")

    # 7. Human-readable Markdown Summary
    meta = report["benchmark_metadata"]
    opt = report["optimization_checks"]
    md_lines = [
        "# Báo Cáo Benchmark Hệ Thống `yt-trend-forecaster` (Live Docker)",
        "",
        f"- **Thời điểm chạy (UTC):** `{meta['executed_at_utc']}`",
        f"- **Server đích:** `{meta['base_url']}`",
        f"- **Khoảng dữ liệu Gold:** `{meta['dataset_date_range']}`",
        f"- **Cửa sổ đánh giá thực tế (14 ngày cuối):** `{meta['evaluation_window']}`",
        f"- **Chủ đề đánh giá:** `{', '.join(meta['evaluated_topics'])}`",
        "",
        "---",
        "",
        "## 1. Độ Trễ Các Nhóm REST API (`/api/v1/...`)",
        "",
        "| Endpoint | HTTP | Mẫu | Min (ms) | Median (ms) | P95 (ms) | Max (ms) | Payload TB (B) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in report["api_latency_benchmark"]:
        md_lines.append(
            f"| `{r['endpoint_label']}` | {r['last_status']} | {r['samples']} | "
            f"{r['min_ms']} | **{r['median_ms']}** | {r['p95_ms']} | {r['max_ms']} | {r['avg_payload_bytes']} |"
        )

    md_lines += [
        "",
        "---",
        "",
        "## 2. Kiểm Chứng Tối Ưu Hóa: Warm-up vs Redis Cache",
        "",
        "| Kịch bản | Warm-up Worker (ms) | Cached Worker (ms) | Tăng tốc Worker | Warm-up E2E (ms) | Cached E2E (ms) | Cache Hit |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for r in report["warmup_vs_cache_benchmark"]:
        md_lines.append(
            f"| {r['scenario']} | {r['warmup_worker_ms']} | **{r['cached_worker_ms']}** | "
            f"**{r['worker_speedup_x']}x** | {r['warmup_e2e_ms']} | {r['cached_e2e_ms']} | "
            f"{'PASS' if r['cache_hit_verified'] else 'FAIL'} |"
        )

    poll_info = opt.get("redis_status_polling") or {}
    poll_stats = poll_info.get("latency_stats") or {}
    lazy_info = opt.get("payload_splitting_and_lazy_hydration") or {}
    role_info = opt.get("role_based_resource_isolation") or {}
    quota_info = opt.get("atomic_concurrent_dispatch") or {}

    md_lines += [
        "",
        "### Các cơ chế tối ưu kiến trúc đã kiểm chứng",
        f"- **Redis Ephemeral Status Polling (Bài toán 7):** Median = `{poll_stats.get('median_ms')} ms` (P95 = `{poll_stats.get('p95_ms')} ms`), Redis hits = `{poll_info.get('redis_source_hits')}/{poll_info.get('total_polls')}`, Backoff headers = `{poll_info.get('observed_x_poll_interval_ms_headers')}`.",
        f"- **Payload Splitting & Lazy Series Hydration (Bài toán 4 & 9):** `GET /reports/list/` trung bình `{lazy_info.get('report_list_avg_bytes')} B` so với `GET /reports/list/{{id}}/` `{lazy_info.get('report_detail_avg_bytes')} B` (tiết kiệm **{lazy_info.get('list_vs_detail_bandwidth_saved_pct')}%** băng thông). Trạng thái nhúng chuỗi từng item: `{lazy_info.get('hydrated_series_flags_per_item')}`.",
        f"- **Role-Based RAM Isolation (Bài toán 6):** Container `web` có `ml_model_loaded={role_info.get('web_ml_model_loaded')}`, `indexed_topics_count={role_info.get('web_indexed_topics_count')}` -> **{'ĐẠT' if role_info.get('isolation_verified') else 'CẦN KIỂM TRA'}**.",
    ]
    if quota_info:
        md_lines.append(
            f"- **Atomic Quota Reservation (Bài toán 2):** Gửi đồng thời `{quota_info.get('concurrent_requests_sent')}` request -> chấp nhận `{quota_info.get('accepted_http_202_count')}`, trừ đúng `{quota_info.get('quota_deducted')}` lượt quota (`before={quota_info.get('quota_before')}`, `after={quota_info.get('quota_after')}`) -> **{'ĐẠT' if quota_info.get('atomic_consistency_verified') else 'LỖI'}**."
        )

    md_lines += [
        "",
        "---",
        "",
        "## 3. So Sánh Kết Quả Dự Báo Của 3 Models Với Thực Tế (14 Ngày Cuối)",
        "",
        "| Chủ đề | Model | Trạng thái | Tổng Views Thực Tế | Tổng Views Dự Báo | Sai Lệch Tổng (%) | MAE | RMSE | MAPE (%) | WAPE (%) | Lệch Đỉnh (Ngày) | Phủ P10–P90 (%) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in report["model_accuracy_14d"]:
        if r.get("status") != "SUCCESS":
            md_lines.append(f"| {r['topic_name']} | `{r['model_type']}` | {r.get('status')} | - | - | - | - | - | - | - | - | - |")
            continue
        cov = f"{r['interval_coverage_pct']}%" if r.get("interval_coverage_pct") is not None else "N/A"
        md_lines.append(
            f"| **{r['topic_name']}** | `{r['model_type']}` | SUCCESS | "
            f"{r['actual_total_views']:,} | {r['predicted_total_views']:,} | {r['total_volume_bias_pct']:+.2f}% | "
            f"{r['mae']:,.0f} | {r['rmse']:,.0f} | {r['mape_pct']:.2f}% | **{r['wape_pct']:.2f}%** | "
            f"{r['peak_timing_error_days']} | {cov} |"
        )

    if chart_files:
        md_lines += [
            "",
            "---",
            "",
            "## 4. Biểu Đồ Trực Quan Hóa Dự Báo vs. Thực Tế",
            "",
        ]
        for cf in chart_files:
            md_lines.append(f"- `{cf.name}`: `charts/{cf.name}`")

    md_path = output_dir / "BENCHMARK_SUMMARY.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print("\n=== [4/4] ĐÃ XUẤT KẾT QUẢ BENCHMARK ===")
    print(f"  - Báo cáo Markdown    : {md_path}")
    print(f"  - Báo cáo JSON đầy đủ : {json_path}")
    print(f"  - Độ trễ API (CSV)    : {api_csv}")
    print(f"  - Warm-up/Cache (CSV) : {opt_csv}")
    print(f"  - Độ chính xác (CSV)  : {acc_csv}")
    print(f"  - Dự báo từng ngày    : {daily_csv}")
    print(f"  - Số biểu đồ PNG đã vẽ: {len(chart_files)} file trong {output_dir / 'charts'}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run E2E Live Docker Benchmark for yt-trend-forecaster.")
    parser.add_argument(
        "--base-url",
        default=os.getenv("BENCHMARK_BASE_URL", "http://localhost:8000"),
        help="URL gốc của Backend API đang chạy trên Docker (mặc định: http://localhost:8000)",
    )
    parser.add_argument(
        "--topics",
        default="",
        help="Danh sách chủ đề cách nhau bởi dấu phẩy (vd: 'Gaming,Music'). Để trống sẽ tự chọn top 2 chủ đề phổ biến nhất.",
    )
    parser.add_argument(
        "--api-iterations",
        type=int,
        default=10,
        help="Số lần lặp lại cho mỗi API đọc để tính min/median/p95/max (mặc định: 10).",
    )
    parser.add_argument(
        "--output-dir",
        default="e2e_benchmarks/results",
        help="Thư mục lưu kết quả benchmark (mặc định: e2e_benchmarks/results).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="Thời gian chờ tối đa (giây) cho mỗi tác vụ suy luận Celery (mặc định: 120).",
    )
    parser.add_argument(
        "--keep-data",
        action="store_true",
        help="Giữ lại user và báo cáo benchmark trong PostgreSQL thay vì tự động xóa sau khi chạy.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = run_benchmark_suite(args)
    export_benchmark_outputs(report, Path(args.output_dir))


if __name__ == "__main__":
    main()
