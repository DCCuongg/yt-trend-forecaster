"""Small helpers for exporting reproducible model benchmark results."""

import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List


CSV_FIELDS = (
    "model_type",
    "model_name",
    "topic_name",
    "target_date",
    "horizon_days",
    "status",
    "warmup_ms",
    "run_times_ms",
    "median_ms",
    "eval_wape",
    "trained_mape",
    "trained_mae",
    "baseline_last_value_wape",
    "eval_protocol",
    "in_sample",
    "total_predicted_views",
    "forecast_origin",
    "error",
)


def make_result_row(
    model_type: str,
    topic_name: str,
    target_date: str,
    horizon_days: int,
    warmup_ms: float | None = None,
    run_times_ms: Iterable[float] = (),
    prediction: Dict[str, Any] | None = None,
    error: str = "",
) -> Dict[str, Any]:
    prediction = prediction or {}
    metrics = prediction.get("metrics") or {}
    summary = prediction.get("summary") or {}
    times = [round(float(value), 3) for value in run_times_ms]
    return {
        "model_type": model_type,
        "model_name": metrics.get("model_name", model_type),
        "topic_name": topic_name,
        "target_date": target_date,
        "horizon_days": horizon_days,
        "status": "SUCCESS" if prediction and not error else "FAILED",
        "warmup_ms": round(float(warmup_ms), 3) if warmup_ms is not None else None,
        "run_times_ms": times,
        "median_ms": round(sorted(times)[len(times) // 2], 3) if times else None,
        "eval_wape": metrics.get("eval_wape"),
        "trained_mape": metrics.get("trained_mape"),
        "trained_mae": metrics.get("trained_mae"),
        "baseline_last_value_wape": metrics.get("baseline_last_value_wape"),
        "eval_protocol": metrics.get("eval_protocol"),
        "in_sample": prediction.get("in_sample"),
        "total_predicted_views": summary.get("total_predicted_views"),
        "forecast_origin": prediction.get("forecast_origin"),
        "error": error,
    }


def export_results(rows: List[Dict[str, Any]], output_dir: str | Path, metadata: Dict[str, Any]) -> tuple[Path, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "model_benchmark.json"
    csv_path = output_dir / "model_benchmark.csv"

    json_path.write_text(
        json.dumps({"benchmark": metadata, "results": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            encoded = dict(row)
            encoded["run_times_ms"] = json.dumps(row.get("run_times_ms", []))
            writer.writerow(encoded)
    return csv_path, json_path
