import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from apps.reports_l1.services.benchmarking import export_results, make_result_row


class BenchmarkingHelpersTests(unittest.TestCase):
    def test_result_row_captures_latency_and_metrics(self):
        row = make_result_row(
            "NBEATSX_14DAY",
            "Gaming",
            "2026-10-20",
            14,
            warmup_ms=8000.12345,
            run_times_ms=[220.0, 180.0, 200.0],
            prediction={
                "model_type": "NBEATSX_14DAY",
                "forecast_origin": "2026-10-20",
                "in_sample": False,
                "metrics": {"model_name": "N-BEATSx", "eval_wape": 15.4, "eval_protocol": "rolling_5x14d_common"},
                "summary": {"total_predicted_views": 1234},
            },
        )
        self.assertEqual(row["status"], "SUCCESS")
        self.assertEqual(row["median_ms"], 200.0)
        self.assertEqual(row["eval_wape"], 15.4)
        self.assertEqual(row["total_predicted_views"], 1234)

    def test_export_writes_json_and_csv(self):
        row = make_result_row("TFT_14DAY", "Gaming", "2026-10-20", 14, error="artifact missing")
        with TemporaryDirectory() as temp_dir:
            csv_path, json_path = export_results([row], temp_dir, {"runs": 3})
            self.assertTrue(Path(csv_path).exists())
            self.assertTrue(Path(json_path).exists())
            self.assertEqual(json.loads(Path(json_path).read_text(encoding="utf-8"))["results"][0]["status"], "FAILED")
            with Path(csv_path).open(encoding="utf-8-sig", newline="") as handle:
                exported = next(csv.DictReader(handle))
            self.assertEqual(exported["error"], "artifact missing")
