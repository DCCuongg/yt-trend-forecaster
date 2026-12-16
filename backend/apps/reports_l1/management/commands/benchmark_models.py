"""Run same-input inference benchmarks for the deployed 14-day models."""

from datetime import datetime, timezone
import statistics
import time

from django.core.management.base import BaseCommand, CommandError

from apps.reports_l1.services.benchmarking import export_results, make_result_row
from apps.reports_l1.services.predictor_factory import MODEL_MAX_HORIZON, get_predictor


class Command(BaseCommand):
    help = "Benchmark deployed forecasting models on the same topic/date and export CSV/JSON results."

    def add_arguments(self, parser):
        parser.add_argument("--topic", default="Gaming")
        parser.add_argument("--target-date", default="2026-10-20")
        parser.add_argument("--horizon", type=int, default=14)
        parser.add_argument("--runs", type=int, default=3, help="Measured warm runs per model.")
        parser.add_argument("--output-dir", default="benchmark_results")
        parser.add_argument(
            "--models",
            default="LGBM_14DAY,NBEATSX_14DAY,TFT_14DAY",
            help="Comma-separated model types.",
        )

    def handle(self, *args, **options):
        if options["runs"] < 1:
            raise CommandError("--runs phải >= 1.")
        model_types = [value.strip() for value in options["models"].split(",") if value.strip()]
        unknown = sorted(set(model_types) - set(MODEL_MAX_HORIZON))
        if unknown:
            raise CommandError(f"Model không được hỗ trợ: {', '.join(unknown)}")
        if not model_types:
            raise CommandError("Cần chỉ định ít nhất một model.")

        rows = []
        for model_type in model_types:
            predictor = get_predictor(model_type)
            call = lambda: predictor.predict(
                topic_name=options["topic"],
                target_date_str=options["target_date"],
                horizon_days=options["horizon"],
                model_type=model_type,
            )
            try:
                started = time.perf_counter()
                first_prediction = call()  # warms lazy-loaded libraries and weights
                warmup_ms = (time.perf_counter() - started) * 1000

                run_times = []
                for _ in range(options["runs"]):
                    started = time.perf_counter()
                    prediction = call()
                    run_times.append((time.perf_counter() - started) * 1000)
                row = make_result_row(
                    model_type,
                    options["topic"],
                    options["target_date"],
                    options["horizon"],
                    warmup_ms=warmup_ms,
                    run_times_ms=run_times,
                    prediction=prediction,
                )
                row["median_ms"] = round(statistics.median(run_times), 3)
            except Exception as exc:  # export partial benchmark even when one model fails
                row = make_result_row(
                    model_type,
                    options["topic"],
                    options["target_date"],
                    options["horizon"],
                    error=f"{type(exc).__name__}: {exc}",
                )
            rows.append(row)
            self.stdout.write(f"{model_type}: {row['status']} — {row.get('median_ms')} ms")

        metadata = {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "topic_name": options["topic"],
            "target_date": options["target_date"],
            "horizon_days": options["horizon"],
            "warmup_runs_per_model": 1,
            "measured_runs_per_model": options["runs"],
            "timing_note": "Median measures warm in-process inference; warmup_ms includes lazy initialization on first call.",
            "accuracy_note": "Evaluation metrics are the values saved with each trained artifact; protocols may differ between models.",
        }
        csv_path, json_path = export_results(rows, options["output_dir"], metadata)
        self.stdout.write(self.style.SUCCESS(f"CSV: {csv_path}"))
        self.stdout.write(self.style.SUCCESS(f"JSON: {json_path}"))
