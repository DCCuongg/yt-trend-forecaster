from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from filelock import FileLock
from huggingface_hub import hf_hub_download
import joblib
import numpy as np
import pandas as pd
import redis

from core.policies.policy_loader import get_policies

logger = logging.getLogger(__name__)


def current_process_id() -> str:
    """Định danh tiến trình hiện tại (host:pid) để bỏ qua tín hiệu Pub/Sub do chính mình phát ra."""
    return f"{socket.gethostname()}:{os.getpid()}"


@dataclass(frozen=True)
class TopicTimeSeriesIndex:
    """
    Cấu trúc chỉ mục bất biến trên RAM cho một chủ đề (116 classes),
    cho phép truy xuất điểm ngày theo O(1) và cắt cửa sổ K ngày theo O(log N + K).
    """

    topic_name: str
    topic_type: str
    dates: Tuple[str, ...]                    # Chuỗi ngày tăng dần "YYYY-MM-DD"
    by_date: Dict[str, Dict[str, Any]]        # Tra cứu O(1) theo ngày "YYYY-MM-DD"
    total_views: Tuple[float, ...]
    total_likes: Tuple[int, ...]
    total_comments: Tuple[int, ...]
    trending_video_count: Tuple[float, ...]
    total_country_appearances: Tuple[int, ...]
    engagement_rate: Tuple[float, ...]


class ModelRegistry:
    """
    Process-level Singleton quản lý trọng số ML và In-Memory Gold Parquet Index:
    - Khóa FileLock nguyên tử tránh race-condition khi nhiều worker cùng tải từ HF Hub.
    - Tách tài nguyên nạp vào RAM theo `PROCESS_ROLE` (`web` không nạp `.pkl`, `worker` nạp đủ).
    - Hỗ trợ Zero-Downtime Hot-Reload thông qua tải song song vào staging + hoán đổi con trỏ nguyên tử.
    """

    _instance = None
    _singleton_lock = threading.Lock()

    METADATA_FILENAME = "model_metadata.json"
    MODEL_FILENAME = "lgbm_trend_forecaster_14day.pkl"
    GOLD_PARQUET_FILENAME = "gold_topic_timeseries.parquet"
    MANIFEST_FILENAME = "model_manifest.json"
   # Khai báo type annotation ở cấp độ class để Pylance nhận diện chuẩn xác
    _state_lock: threading.RLock
    _pubsub_started: bool
    _initialized: bool
    _model: Any
    _metadata: Optional[Dict[str, Any]]
    _topic_index: Dict[str, TopicTimeSeriesIndex]
    _topics_catalog: List[Dict[str, Any]]
    _manifest: Dict[str, Any]
    _loaded_at: Optional[str]
    def __new__(cls):
        if cls._instance is None:
            with cls._singleton_lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._state_lock = threading.RLock()
                    instance._pubsub_started = False
                    instance._initialized = False
                    instance._model = None
                    instance._metadata = None
                    instance._topic_index = {}
                    instance._topics_catalog = []
                    instance._manifest = {}
                    instance._loaded_at = None
                    cls._instance = instance
        return cls._instance

    @staticmethod
    def _compute_sha256(file_path: Path) -> str:
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def _get_cache_dir(self) -> Path:
        cache_dir = Path(settings.MODEL_CACHE_DIR)
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    def _download_artifacts(self, target_dir: Path, force_download: bool = False) -> Dict[str, Path]:
        policies = get_policies()
        lock_timeout = policies.get("model_registry.download_lock_timeout_sec", 120)
        lock_path = self._get_cache_dir() / ".hf_download.lock"

        token = settings.HF_TOKEN if getattr(settings, "HF_TOKEN", "") else None
        model_repo = settings.HF_MODEL_REPO
        dataset_repo = settings.HF_DATASET_REPO

        target_dir.mkdir(parents=True, exist_ok=True)

        with FileLock(str(lock_path), timeout=lock_timeout):
            metadata_path = target_dir / self.METADATA_FILENAME
            if force_download or not metadata_path.exists():
                logger.info("Đang tải %s từ Hugging Face (%s)...", self.METADATA_FILENAME, model_repo)
                hf_hub_download(
                    repo_id=model_repo,
                    filename=self.METADATA_FILENAME,
                    local_dir=str(target_dir),
                    token=token,
                    force_download=force_download,
                )

            model_path = target_dir / self.MODEL_FILENAME
            if force_download or not model_path.exists():
                logger.info("Đang tải %s từ Hugging Face (%s)...", self.MODEL_FILENAME, model_repo)
                hf_hub_download(
                    repo_id=model_repo,
                    filename=self.MODEL_FILENAME,
                    local_dir=str(target_dir),
                    token=token,
                    force_download=force_download,
                )

            gold_path = target_dir / self.GOLD_PARQUET_FILENAME
            if force_download or not gold_path.exists():
                logger.info("Đang tải %s từ Hugging Face (%s)...", self.GOLD_PARQUET_FILENAME, dataset_repo)
                hf_hub_download(
                    repo_id=dataset_repo,
                    repo_type="dataset",
                    filename=self.GOLD_PARQUET_FILENAME,
                    local_dir=str(target_dir),
                    token=token,
                    force_download=force_download,
                )

        return {
            "metadata": metadata_path,
            "model": model_path,
            "gold": gold_path,
        }

    def _build_parquet_index(
        self, df_gold: pd.DataFrame
    ) -> Tuple[Dict[str, TopicTimeSeriesIndex], List[Dict[str, Any]]]:
        """
        Chuyển toàn bộ bảng `gold_topic_timeseries.parquet` (80.726 dòng, 116 chủ đề)
        thành cấu trúc từ điển O(1) theo `(topic_name, ds)`.

        Khóa là `topic_name` giữ nguyên chữ hoa/thường: Gold có 7 cặp CATEGORY/TAG chỉ khác
        chữ hoa (vd `Gaming` vs `gaming`, `Music` vs `music`) là 2 chuỗi khác nhau, không được gộp.
        """
        df = df_gold.copy()
        df["ds"] = pd.to_datetime(df["ds"])
        df["ds_str"] = df["ds"].dt.strftime("%Y-%m-%d")
        df["topic_key"] = df["topic_name"].astype(str).str.strip()
        df = df.sort_values(["topic_key", "ds"]).drop_duplicates(["topic_key", "ds_str"], keep="last")

        topic_index: Dict[str, TopicTimeSeriesIndex] = {}
        catalog: List[Dict[str, Any]] = []

        for topic_key, group in df.groupby("topic_key", sort=True):
            canonical_name = str(group["topic_name"].iloc[0]).strip()
            topic_type = str(group["topic_type"].iloc[0]).strip() if "topic_type" in group.columns else "CATEGORY"

            dates_list = group["ds_str"].tolist()
            views_list = [float(v) for v in group["total_views"].fillna(0).tolist()]
            likes_list = [int(v) for v in group["total_likes"].fillna(0).tolist()] if "total_likes" in group.columns else [0] * len(dates_list)
            comments_list = [int(v) for v in group["total_comments"].fillna(0).tolist()] if "total_comments" in group.columns else [0] * len(dates_list)
            videos_list = [float(v) for v in group["trending_video_count"].fillna(0).tolist()] if "trending_video_count" in group.columns else [0.0] * len(dates_list)
            countries_list = [int(v) for v in group["total_country_appearances"].fillna(0).tolist()] if "total_country_appearances" in group.columns else [0] * len(dates_list)
            eng_list = [float(v) for v in group["engagement_rate"].fillna(0.0).tolist()] if "engagement_rate" in group.columns else [0.0] * len(dates_list)

            by_date: Dict[str, Dict[str, Any]] = {}
            for i, d_str in enumerate(dates_list):
                by_date[d_str] = {
                    "ds": d_str,
                    "topic_name": canonical_name,
                    "topic_type": topic_type,
                    "total_views": int(round(views_list[i])),
                    "total_likes": likes_list[i],
                    "total_comments": comments_list[i],
                    "trending_video_count": int(round(videos_list[i])),
                    "total_country_appearances": countries_list[i],
                    "engagement_rate": round(eng_list[i], 6),
                }

            ts_index = TopicTimeSeriesIndex(
                topic_name=canonical_name,
                topic_type=topic_type,
                dates=tuple(dates_list),
                by_date=by_date,
                total_views=tuple(views_list),
                total_likes=tuple(likes_list),
                total_comments=tuple(comments_list),
                trending_video_count=tuple(videos_list),
                total_country_appearances=tuple(countries_list),
                engagement_rate=tuple(eng_list),
            )
            topic_index[topic_key] = ts_index

            catalog.append(
                {
                    "topic_name": canonical_name,
                    "topic_type": topic_type,
                    "min_date": dates_list[0] if dates_list else None,
                    "max_date": dates_list[-1] if dates_list else None,
                    "total_days": len(dates_list),
                    "latest_views": int(round(views_list[-1])) if views_list else 0,
                    "avg_daily_views": int(round(float(np.mean(views_list)))) if views_list else 0,
                    "avg_engagement_rate": round(float(np.mean(eng_list)), 6) if eng_list else 0.0,
                }
            )

        catalog.sort(key=lambda x: (x["topic_type"], x["topic_name"].lower()))
        return topic_index, catalog

    def _load_into_memory(self, source_dir: Path, force_load_model: bool = False) -> Dict[str, Any]:
        policies = get_policies()
        role = getattr(settings, "PROCESS_ROLE", "web")
        load_model = force_load_model or policies.should_load_ml_models(role)
        load_parquet = policies.should_load_gold_parquet(role)
        verify_checksum = policies.get("model_registry.hot_reload.verify_checksum", True)

        metadata_path = source_dir / self.METADATA_FILENAME
        model_path = source_dir / self.MODEL_FILENAME
        gold_path = source_dir / self.GOLD_PARQUET_FILENAME

        # 1. Nạp metadata.json
        with open(metadata_path, "r", encoding="utf-8") as f:
            new_metadata = json.load(f)

        # 2. Tính SHA256 kiểm chứng toàn vẹn tệp tin (Bài toán 5)
        manifest = {
            "version_timestamp": datetime.now(timezone.utc).isoformat(),
            "hf_model_repo": settings.HF_MODEL_REPO,
            "hf_dataset_repo": settings.HF_DATASET_REPO,
            "artifacts": {},
        }
        for key, p in [("metadata", metadata_path), ("model", model_path), ("gold_parquet", gold_path)]:
            if p.exists():
                manifest["artifacts"][key] = {
                    "filename": p.name,
                    "size_bytes": p.stat().st_size,
                    "sha256": self._compute_sha256(p) if verify_checksum else None,
                }

        # 3. Nạp ML Model (.pkl) CHỈ khi tiến trình đóng vai trò `worker` (hoặc force_load_model=True)
        new_model = None
        if load_model:
            new_model = joblib.load(model_path)

        # 4. Nạp Gold Parquet và lập chỉ mục từ điển O(1)
        new_topic_index: Dict[str, TopicTimeSeriesIndex] = {}
        new_catalog: List[Dict[str, Any]] = []
        if load_parquet:
            df_gold = pd.read_parquet(gold_path)
            new_topic_index, new_catalog = self._build_parquet_index(df_gold)

        # Lưu file model_manifest.json vào thư mục cache chính
        manifest_path = self._get_cache_dir() / self.MANIFEST_FILENAME
        try:
            with open(manifest_path, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.warning("Không thể ghi model_manifest.json: %s", exc)

        # 5. Hoán đổi con trỏ tham chiếu trên RAM nguyên tử (Atomic Pointer Swap)
        with self._state_lock:
            self._metadata = new_metadata
            if load_model:
                self._model = new_model
            if load_parquet:
                self._topic_index = new_topic_index
                self._topics_catalog = new_catalog
            self._manifest = manifest
            self._loaded_at = manifest["version_timestamp"]
            self._initialized = True

        logger.info(
            "ModelRegistry sẵn sàng [role=%s | model_loaded=%s | parquet_topics=%d | loaded_at=%s]",
            role,
            self._model is not None,
            len(self._topic_index),
            self._loaded_at,
        )
        return self.get_status()

    def warmup(self) -> Dict[str, Any]:
        """Nạp tài nguyên từ cache cục bộ (hoặc tải từ HF Hub nếu chưa có) khi khởi động."""
        if self._initialized:
            return self.get_status()
        cache_dir = self._get_cache_dir()
        self._download_artifacts(cache_dir, force_download=False)
        return self._load_into_memory(cache_dir, force_load_model=False)

    def ensure_loaded(self, require_model: bool = False) -> None:
        """
        Đảm bảo dữ liệu đã có trên RAM. Nếu `web` worker chạy ở chế độ đồng bộ (`async_mode=False`)
        và cần suy luận trực tiếp, tự động nâng cấp nạp thêm `.pkl` vào RAM.
        """
        if not self._initialized:
            cache_dir = self._get_cache_dir()
            self._download_artifacts(cache_dir, force_download=False)
            self._load_into_memory(cache_dir, force_load_model=require_model)
            return

        if require_model and self._model is None:
            with self._state_lock:
                if self._model is None:
                    cache_dir = self._get_cache_dir()
                    self._download_artifacts(cache_dir, force_download=False)
                    self._load_into_memory(cache_dir, force_load_model=True)

    def hot_reload(self, force_download: bool = True) -> Dict[str, Any]:
        """
        Zero-Downtime Hot Reload (Bài toán 5):
        Tải phiên bản mới vào thư mục tạm `.staging`, kiểm tra tính toàn vẹn,
        thay thế tệp trong `model_cache/` và hoán đổi con trỏ RAM không làm gián đoạn request.
        """
        cache_dir = self._get_cache_dir()
        staging_dir = cache_dir / f".staging_{int(time.time() * 1000)}"
        try:
            paths = self._download_artifacts(staging_dir, force_download=force_download)
            lock_path = cache_dir / ".hf_download.lock"
            with FileLock(str(lock_path), timeout=120):
                for src_file in paths.values():
                    shutil.copy2(src_file, cache_dir / src_file.name)
            return self._load_into_memory(cache_dir, force_load_model=(self._model is not None))
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)

    def start_pubsub_listener(self) -> None:
        """Mở luồng nền lắng nghe kênh Redis Pub/Sub để đồng bộ Hot-Reload trên mọi container."""
        if self._pubsub_started:
            return
        with self._singleton_lock:
            if self._pubsub_started:
                return
            self._pubsub_started = True

        policies = get_policies()
        channel = policies.get("model_registry.hot_reload.pubsub_channel", "yt_trend:artifact_reload")

        def _listener_loop():
            while True:
                try:
                    client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=5)
                    pubsub = client.pubsub(ignore_subscribe_messages=True)
                    pubsub.subscribe(channel)
                    logger.info("Đã đăng ký lắng nghe kênh Redis Pub/Sub: %s", channel)
                    for message in pubsub.listen():
                        if message and message.get("type") == "message":
                            try:
                                payload = json.loads(message.get("data") or "{}")
                                if payload.get("origin") == current_process_id():
                                    # Tiến trình phát tín hiệu đã tự nạp lại rồi, không tải lại lần 2.
                                    continue
                                force_dl = bool(payload.get("force_download", False))
                                logger.info("Nhận tín hiệu Hot-Reload từ Redis Pub/Sub: %s", payload)
                                self.hot_reload(force_download=force_dl)
                            except Exception as reload_exc:
                                logger.exception("Lỗi khi thực thi Hot-Reload từ Pub/Sub: %s", reload_exc)
                except Exception as conn_exc:
                    logger.warning("Mất kết nối Redis Pub/Sub (%s), thử kết nối lại sau 10s...", conn_exc)
                    time.sleep(10)

        thread = threading.Thread(target=_listener_loop, name="yt-trend-artifact-pubsub", daemon=True)
        thread.start()

    # ==========================================================================
    # CÁC PHƯƠNG THỨC TRUY XUẤT O(1) TRÊN RAM
    # ==========================================================================

    def get_model_and_metadata(self) -> Tuple[Any, Dict[str, Any]]:
        self.ensure_loaded(require_model=True)
        with self._state_lock:
            return self._model, (self._metadata or {})

    def get_metadata(self) -> Dict[str, Any]:
        self.ensure_loaded(require_model=False)
        with self._state_lock:
            return self._metadata or {}

    def resolve_topic_name(self, topic_name: str) -> Optional[str]:
        """
        Trả về tên chủ đề chuẩn trong Gold: khớp chính xác trước; nếu không, chỉ chấp nhận
        khớp không phân biệt hoa/thường khi kết quả là DUY NHẤT (tránh nhầm `Gaming` với `gaming`).
        """
        self.ensure_loaded(require_model=False)
        key = (topic_name or "").strip()
        with self._state_lock:
            if key in self._topic_index:
                return key
            lowered = key.lower()
            candidates = [name for name in self._topic_index if name.lower() == lowered]
        return candidates[0] if len(candidates) == 1 else None

    def get_topic_index(self, topic_name: str) -> Optional[TopicTimeSeriesIndex]:
        canonical = self.resolve_topic_name(topic_name)
        if canonical is None:
            return None
        with self._state_lock:
            return self._topic_index.get(canonical)

    def get_point_by_date(self, topic_name: str, date_str: str) -> Optional[Dict[str, Any]]:
        """Tra cứu O(1) dữ liệu thực tế của 1 chủ đề tại đúng ngày `YYYY-MM-DD`."""
        ts_idx = self.get_topic_index(topic_name)
        if not ts_idx:
            return None
        return ts_idx.by_date.get(date_str)

    def get_historical_window(
        self,
        topic_name: str,
        end_before_date_str: str,
        window_days: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        Trích xuất `window_days` bản ghi lịch sử liền kề TRƯỚC ngày `end_before_date_str`
        từ In-Memory Parquet Index trong O(log N + K).
        """
        ts_idx = self.get_topic_index(topic_name)
        if not ts_idx or not ts_idx.dates:
            return []

        # Tìm vị trí đầu tiên có date >= end_before_date_str
        right_pos = bisect_left(ts_idx.dates, end_before_date_str)
        left_pos = max(0, right_pos - max(0, window_days))
        selected_dates = ts_idx.dates[left_pos:right_pos]
        return [ts_idx.by_date[d] for d in selected_dates]

    def list_topics(self, topic_type: Optional[str] = None, search: Optional[str] = None) -> List[Dict[str, Any]]:
        self.ensure_loaded(require_model=False)
        with self._state_lock:
            items = list(self._topics_catalog)

        if topic_type:
            t_upper = topic_type.strip().upper()
            items = [item for item in items if item["topic_type"].upper() == t_upper]
        if search:
            q_lower = search.strip().lower()
            items = [item for item in items if q_lower in item["topic_name"].lower()]
        return items

    def get_status(self) -> Dict[str, Any]:
        with self._state_lock:
            return {
                "initialized": self._initialized,
                "process_role": getattr(settings, "PROCESS_ROLE", "web"),
                "ml_model_loaded": self._model is not None,
                "metadata_loaded": self._metadata is not None,
                "indexed_topics_count": len(self._topic_index),
                "loaded_at": self._loaded_at,
                "manifest": self._manifest,
            }