"""
Đưa trọng số N-BEATSx (notebook 05) và TFT (notebook 06) từ file ZIP của notebook vào Backend.

    python manage.py publish_deep_models --nbeatsx NF_NBEATSx_xxx.zip --tft TFT_14d_xxx.zip
    python manage.py publish_deep_models --nbeatsx ... --tft ... --push   # đẩy thêm lên HF_MODEL_REPO

Chỉ chép các file cần cho suy luận vào MODEL_CACHE_DIR/<model>/ và ghi `deploy_meta.json`
(chỉ số đánh giá lấy từ metrics.csv / comparison.csv của chính ZIP). `--push` cần HF_TOKEN có quyền ghi.
"""
import hashlib
import io
import json
from pathlib import Path
import zipfile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
import pandas as pd

from apps.reports_l1.services.deep_predictors import NBeatsxPredictor, TFTPredictor

GOLD = "gold_topic_timeseries.parquet"
COMMON = "rolling_5x14d_common"  # 5 kỳ rolling chung của notebook 05 (rolling_V6) và 06 (rolling)


def _wape(table: pd.DataFrame, period: str, model: str) -> float | None:
    row = table[(table.period == period) & (table.model == model)]
    return round(float(row.WAPE.iloc[0]), 3) if len(row) else None


class Command(BaseCommand):
    help = "Chép trọng số N-BEATSx/TFT từ ZIP của notebook vào MODEL_CACHE_DIR (và tùy chọn đẩy lên Hugging Face)."

    def add_arguments(self, parser):
        parser.add_argument("--nbeatsx", help="ZIP xuất từ 05_train_nbeatsx.ipynb")
        parser.add_argument("--tft", help="ZIP xuất từ 06_train_tft.ipynb")
        parser.add_argument("--push", action="store_true", help="Đẩy thư mục model lên HF_MODEL_REPO")

    def handle(self, *args, **opts):
        if not opts["nbeatsx"] and not opts["tft"]:
            raise CommandError("Cần ít nhất một trong --nbeatsx / --tft.")
        root = Path(settings.MODEL_CACHE_DIR)
        published = []
        if opts["nbeatsx"]:
            published.append(self._publish(Path(opts["nbeatsx"]), NBeatsxPredictor, root, self._nbeatsx_meta))
        if opts["tft"]:
            published.append(self._publish(Path(opts["tft"]), TFTPredictor, root, self._tft_meta))
        if opts["push"]:
            self._push(root, published)

    def _publish(self, zip_path: Path, predictor, root: Path, meta_fn) -> str:
        if not zip_path.is_file():
            raise CommandError(f"Không thấy file {zip_path}")
        target = root / predictor.artifact_dir
        with zipfile.ZipFile(zip_path) as z:
            names = set(z.namelist())
            needed = [f for f in predictor.artifact_files if f != "deploy_meta.json"]
            missing = [f for f in needed if f not in names]
            if missing:
                raise CommandError(f"{zip_path.name} thiếu {missing}: có phải ZIP của {predictor.notebook}?")
            settings_json = json.loads(z.read("settings.json"))
            gold_sha = settings_json.get("sha256")
            local_gold = root / GOLD
            if local_gold.exists() and gold_sha:
                current = hashlib.sha256(local_gold.read_bytes()).hexdigest()
                if current != gold_sha:
                    self.stderr.write(self.style.WARNING(
                        f"Gold của Backend ({current[:12]}) khác bản model đã train ({gold_sha[:12]})."))
            gold_end = pd.read_parquet(io.BytesIO(z.read(GOLD)), columns=["ds"]).ds.max()
            for name in needed:
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(name))
            meta = meta_fn(z)
            # Dự báo 'future' của notebook (P10/P50/P90) để kiểm tra Backend tái tạo đúng model.
            q = pd.read_csv(io.BytesIO(z.read("quantiles_14d.csv")))
            reference = {uid: g.sort_values("ds")[["views_p10", "views_p50", "views_p90"]].round(1).values.tolist()
                         for uid, g in q.groupby("unique_id")}
            origin = str(q.ds.min())
        meta.update(model_type=predictor.model_type, notebook=predictor.notebook, source_zip=zip_path.name,
                    gold_sha256=gold_sha, trained_through=pd.Timestamp(gold_end).strftime("%Y-%m-%d"))
        (target / "reference_forecast.json").write_text(
            json.dumps({"origin": origin, "views": reference}, ensure_ascii=False), encoding="utf-8")
        (target / "deploy_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"{predictor.display_name}: {target} • WAPE {meta['evaluation']['wape']}%"))
        return predictor.artifact_dir

    @staticmethod
    def _nbeatsx_meta(z: zipfile.ZipFile) -> dict:
        m = pd.read_csv(io.BytesIO(z.read("metrics.csv")))
        model = "NF-NBEATSx"
        return {"evaluation": {
            "protocol": COMMON,
            "wape": _wape(m, "rolling_V6", model),
            "last_value_wape": _wape(m, "rolling_V6", "LastValue"),
            "final_holdout_wape": _wape(m, "final_holdout", model),
            "mae": round(float(m[(m.period == "rolling_V6") & (m.model == model)].MAE.iloc[0]), 1),
        }}

    @staticmethod
    def _tft_meta(z: zipfile.ZipFile) -> dict:
        c = pd.read_csv(io.BytesIO(z.read("comparison.csv")))
        return {"evaluation": {
            "protocol": COMMON,
            "wape": _wape(c, "rolling", "TFT"),
            "last_value_wape": _wape(c, "rolling", "LastValue"),
            "final_holdout_wape": _wape(c, "final_holdout", "TFT"),
            "mae": round(float(c[(c.period == "rolling") & (c.model == "TFT")].MAE.iloc[0]), 1),
        }}

    def _push(self, root: Path, folders: list) -> None:
        token = getattr(settings, "HF_TOKEN", "")
        if not token:
            raise CommandError("--push cần biến môi trường HF_TOKEN có quyền ghi vào HF_MODEL_REPO.")
        from huggingface_hub import HfApi

        api = HfApi(token=token)
        for folder in folders:
            api.upload_folder(repo_id=settings.HF_MODEL_REPO, folder_path=str(root / folder), path_in_repo=folder,
                              commit_message=f"Thêm trọng số {folder} cho Backend")
            self.stdout.write(self.style.SUCCESS(f"Đã đẩy {folder}/ lên {settings.HF_MODEL_REPO}"))
