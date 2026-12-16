"""
Suy luận N-BEATSx (notebook 05) và TFT (notebook 06) trên Backend.

Mỗi model chạy ĐỘC LẬP (không kết hợp với LightGBM hay với nhau) để so sánh được các model.
Tiền xử lý được chép nguyên từ notebook tương ứng; đổi một dòng ở đây mà không đổi notebook
sẽ làm dự báo lệch khỏi model đã đánh giá. `tests.py` đối chiếu đầu ra với `forecast.json` trong ZIP.

Khác LightGBM (dự báo đệ quy từng ngày), hai model này dự báo TRỰC TIẾP 14 ngày từ một mốc
(origin) trong một lần chạy, nên:
- mốc dự báo xa nhất là ngày ngay sau dữ liệu Gold cuối; có thể lấy một đoạn con của 14 ngày đó
  (`target_date - origin + horizon_days <= 14`);
- chỉ nhận chủ đề thuộc nhóm đã được đánh giá trong notebook (>= 140 ngày, phủ >= 90%,
  có quan sát ở ngày dữ liệu cuối trước mốc).

Thư viện nặng (torch, neuralforecast, pytorch-forecasting) chỉ được import khi thực sự dự báo,
nên Web worker kiểm tra đầu vào mà không cần nạp chúng.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import logging
from pathlib import Path
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from filelock import FileLock
import numpy as np
import pandas as pd

from .local_predictor import ForecastInputError
from .model_registry import ModelRegistry

logger = logging.getLogger(__name__)

H, L = 14, 56                      # 14 ngày dự báo, 56 ngày đầu vào (giống notebook 05 và 06)
MIN_DAYS, MIN_COVERAGE = 140, 0.90  # điều kiện chọn chủ đề của notebook (history_at / split_data)
GOLD_FILENAME = "gold_topic_timeseries.parquet"


def _iso(d: date | pd.Timestamp) -> str:
    return pd.Timestamp(d).strftime("%Y-%m-%d")


class _GoldCache:
    """Bảng Gold thô (pandas) dùng chung cho hai model; nạp lại khi file Gold đổi (hot-reload)."""

    _lock = threading.Lock()
    _key: Optional[Tuple[str, float]] = None
    _df: Optional[pd.DataFrame] = None
    _override: Optional[pd.DataFrame] = None   # chỉ dùng trong test

    @staticmethod
    def prepare(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["ds"] = pd.to_datetime(df.ds).dt.normalize()
        df["unique_id"] = df.topic_type.str.strip() + "::" + df.topic_name.str.strip()
        return df

    @classmethod
    def set_override(cls, df: Optional[pd.DataFrame]) -> None:
        cls._override = cls.prepare(df) if df is not None else None

    @classmethod
    def get(cls) -> pd.DataFrame:
        if cls._override is not None:
            return cls._override
        ModelRegistry().ensure_loaded(require_model=False)
        path = Path(settings.MODEL_CACHE_DIR) / GOLD_FILENAME
        key = (str(path), path.stat().st_mtime)
        with cls._lock:
            if cls._key != key:
                cls._df, cls._key = cls.prepare(pd.read_parquet(path)), key
            return cls._df


class DirectForecaster:
    """Phần chung của N-BEATSx và TFT: tải trọng số, kiểm tra đầu vào, đóng gói kết quả."""

    model_type = ""
    display_name = ""
    notebook = ""
    artifact_dir = ""                 # thư mục con trong MODEL_CACHE_DIR và trong repo model HF
    artifact_files: Tuple[str, ...] = ()
    max_horizon = H

    _load_lock = threading.Lock()

    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()

    # ------------------------------------------------------------------ trọng số
    def artifacts_path(self) -> Path:
        """Thư mục trọng số: dùng bản trong MODEL_CACHE_DIR nếu đủ file, nếu không tải từ HF."""
        root = Path(settings.MODEL_CACHE_DIR)
        folder = root / self.artifact_dir
        missing = [f for f in self.artifact_files if not (folder / f).exists()]
        if missing:
            from huggingface_hub import hf_hub_download

            token = getattr(settings, "HF_TOKEN", "") or None
            with FileLock(str(root / ".hf_download.lock"), timeout=300):
                for name in missing:
                    logger.info("Đang tải %s/%s từ Hugging Face (%s)...", self.artifact_dir, name, settings.HF_MODEL_REPO)
                    hf_hub_download(
                        repo_id=settings.HF_MODEL_REPO,
                        filename=f"{self.artifact_dir}/{name}",
                        local_dir=str(root),
                        token=token,
                    )
        return folder

    def deploy_meta(self) -> Dict[str, Any]:
        path = self.artifacts_path() / "deploy_meta.json"
        return json.loads(path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ dữ liệu
    def _raw_topic(self, topic_name: str) -> Tuple[pd.DataFrame, str]:
        canonical = self.registry.resolve_topic_name(topic_name)
        if canonical is None:
            raise ForecastInputError(f"Không tìm thấy chủ đề '{topic_name}' trong dữ liệu Gold.", code="topic_not_found")
        gold = _GoldCache.get()
        rows = gold[gold.topic_name.str.strip() == canonical]
        uids = rows.unique_id.unique()
        if len(uids) != 1:
            raise ForecastInputError(f"Chủ đề '{canonical}' không xác định được loại CATEGORY/TAG.", code="topic_not_found")
        return rows.copy(), str(uids[0])

    def _plan(self, target_date_str: str, horizon_days: int) -> Tuple[pd.Timestamp, int, pd.Timestamp]:
        """Mốc chạy model (origin) và vị trí đoạn cần lấy trong 14 ngày dự báo."""
        gold_end = _GoldCache.get().ds.max()
        target = pd.Timestamp(target_date_str)
        origin = min(target, gold_end + pd.Timedelta(days=1))
        offset = (target - origin).days
        if offset + horizon_days > H:
            latest = gold_end + pd.Timedelta(days=1 + H - horizon_days)
            raise ForecastInputError(
                f"{self.display_name} dự báo trực tiếp {H} ngày tính từ ngày sau dữ liệu cuối "
                f"({_iso(gold_end + pd.Timedelta(days=1))}), không dự báo nối qua khoảng trống. "
                f"Với {horizon_days} ngày dự báo, hãy chọn ngày bắt đầu đến {_iso(latest)}.",
                code="gap_too_large",
            )
        return origin, offset, gold_end

    @staticmethod
    def _eligibility(continuous: pd.DataFrame, origin: pd.Timestamp, gold: pd.DataFrame, canonical: str) -> pd.Timestamp:
        """Điều kiện chọn chủ đề y hệt notebook; trả về ngày quan sát cuối trước origin."""
        past = continuous[continuous.ds < origin]
        observed = past[past.available_mask.eq(1)]
        if observed.empty:
            raise ForecastInputError(f"Chủ đề '{canonical}' chưa có dữ liệu trước {_iso(origin)}.", code="insufficient_history")
        days, coverage = int(past.y.count()), float(past.available_mask.mean())
        if days < MIN_DAYS:
            first = observed.ds.min()
            raise ForecastInputError(
                f"Cần ít nhất {MIN_DAYS} ngày lịch sử trước ngày dự báo cho '{canonical}' "
                f"(hiện có {days} ngày, từ {_iso(first)}). Hãy chọn từ {_iso(first + pd.Timedelta(days=MIN_DAYS))} trở đi.",
                code="insufficient_history",
            )
        if coverage < MIN_COVERAGE:
            raise ForecastInputError(
                f"Dữ liệu của '{canonical}' quá thưa: chỉ {coverage:.0%} số ngày có quan sát trước {_iso(origin)} "
                f"(model chỉ được đánh giá trên chủ đề phủ ≥ {MIN_COVERAGE:.0%}).",
                code="sparse_history",
            )
        valid = gold.total_views.notna() & (gold.ds < origin)
        latest = gold.loc[valid, "ds"].max()
        topic_last = observed.ds.max()
        if topic_last != latest:
            raise ForecastInputError(
                f"'{canonical}' không có dữ liệu ngày {_iso(latest)} (ngày dữ liệu cuối trước mốc; lần cuối có là "
                f"{_iso(topic_last)}). Model chỉ được đánh giá trên chủ đề còn hoạt động ở ngày đó.",
                code="stale_topic",
            )
        return topic_last

    # ------------------------------------------------------------------ API chung
    def validate_request(self, topic_name: str, target_date_str: str, horizon_days: int | None = None) -> Dict[str, Any]:
        horizon_days = int(horizon_days or H)
        rows, uid = self._raw_topic(topic_name)
        canonical = uid.split("::", 1)[1]
        origin, offset, _ = self._plan(target_date_str, horizon_days)
        continuous = self._continuous(rows)
        last = self._eligibility(continuous, origin, _GoldCache.get(), canonical)
        return {
            "topic_name": canonical,
            "unique_id": uid,
            "origin": origin,
            "offset": offset,
            "last_observed": last.date(),
            "gap_days": (pd.Timestamp(target_date_str) - last).days - 1,
        }

    def predict(self, topic_name: str, target_date_str: str, horizon_days: int = H, model_type: str | None = None) -> Dict[str, Any]:
        checked = self.validate_request(topic_name, target_date_str, horizon_days)
        rows, uid = self._raw_topic(checked["topic_name"])
        origin, offset = checked["origin"], checked["offset"]
        quant = self._forecast(rows, uid, origin)  # dict: views (14,3), er (14,), last_views, hist_views
        meta = self.deploy_meta()
        sl = slice(offset, offset + horizon_days)
        views, er = quant["views"][sl], quant["er"][sl]
        dates = pd.date_range(origin, periods=H)[sl]

        like_share = self._like_share(rows, origin)
        timeline: List[Dict[str, Any]] = []
        for k, (ds, (lo, mid, hi), rate) in enumerate(zip(dates, views, er)):
            v = int(round(mid))
            inter = max(0.0, mid * float(rate))
            timeline.append({
                "ds": _iso(ds), "date": _iso(ds), "step": k + 1, "lead": offset + k + 1,
                "views": v, "predicted_views": v,
                "likes": int(round(inter * like_share)), "comments": int(round(inter * (1 - like_share))),
                "engagement_rate": round(float(rate), 6),
                "lower_bound": int(round(lo)), "upper_bound": int(round(hi)),
            })

        mids = views[:, 1]
        hist = quant["hist_views"]
        hist_avg_30 = float(np.nanmean(hist[-30:])) if len(hist) else 0.0
        avg_daily = int(round(float(mids.mean())))
        peak = int(mids.argmax())
        trained_through = meta.get("trained_through")
        in_sample = bool(trained_through and _iso(dates[-1]) <= trained_through)
        evaluation = meta.get("evaluation", {})
        return {
            "topic_name": checked["topic_name"],
            "target_date": target_date_str,
            "model_type": self.model_type,
            "horizon_days": horizon_days,
            "inference_source": "LOCAL",
            "forecast_origin": _iso(origin),
            "input_window": {
                "last_observed_date": checked["last_observed"].isoformat(),
                "gap_days": checked["gap_days"],
                "input_days": L,
                "observed_days_last_56": int(quant["observed_last_56"]),
                "missing_days_filled_last_56": L - int(quant["observed_last_56"]),
            },
            "interval": {"kind": "quantile", "lower": "P10", "upper": "P90"},
            "in_sample": in_sample,
            "metrics": {
                "model_name": self.display_name,
                "notebook": self.notebook,
                "trained_through": trained_through,
                "eval_wape": evaluation.get("wape"),
                "eval_protocol": evaluation.get("protocol"),
                "baseline_last_value_wape": evaluation.get("last_value_wape"),
                "trained_mae": evaluation.get("mae"),
                "trained_mape": None,
            },
            "timeline": timeline,
            "summary": {
                "total_predicted_views": int(round(float(mids.sum()))),
                "average_daily_views": avg_daily,
                "peak_views": int(round(float(mids[peak]))),
                "peak_date": _iso(dates[peak]),
                "growth_rate": round((avg_daily - hist_avg_30) / hist_avg_30 * 100.0, 2) if hist_avg_30 > 0 else 0.0,
                "average_engagement_rate": round(float(np.mean(er)), 6),
            },
        }

    @staticmethod
    def _like_share(rows: pd.DataFrame, origin: pd.Timestamp) -> float:
        """Tỷ lệ like/(like+comment) 30 ngày quan sát cuối, để tách tương tác dự báo thành like và comment."""
        past = rows[rows.ds < origin].sort_values("ds").tail(30)
        likes, comments = float(past.total_likes.clip(lower=0).sum()), float(past.total_comments.clip(lower=0).sum())
        return likes / (likes + comments) if likes + comments > 0 else 0.92

    # Lớp con cài đặt
    def _continuous(self, rows: pd.DataFrame) -> pd.DataFrame:
        raise NotImplementedError

    def _forecast(self, rows: pd.DataFrame, uid: str, origin: pd.Timestamp) -> Dict[str, Any]:
        raise NotImplementedError


# ============================================================================ N-BEATSx (notebook 05)
class NBeatsxPredictor(DirectForecaster):
    model_type = "NBEATSX_14DAY"
    display_name = "N-BEATSx 14 ngày"
    notebook = "05_train_nbeatsx.ipynb"
    artifact_dir = "nbeatsx_14day"
    artifact_files = (
        "deploy_meta.json", "settings.json",
        "model_views/configuration.pkl", "model_views/alias_to_model.pkl", "model_views/NBEATSx_0.ckpt",
        "model_engagement/configuration.pkl", "model_engagement/alias_to_model.pkl", "model_engagement/NBEATSx_0.ckpt",
    )
    COUNTS = ["total_likes", "total_comments", "trending_video_count", "total_country_appearances"]
    HIST = ["log_trending_video_count", "log_total_country_appearances", "growth7", "vol7"]
    FUTR = ["weekday_sin", "weekday_cos", "weekend"]

    _models: Dict[str, Any] = {}

    @staticmethod
    def _add_calendar(df: pd.DataFrame) -> pd.DataFrame:
        wd = df.ds.dt.dayofweek
        df["weekday_sin"], df["weekday_cos"] = np.sin(2 * np.pi * wd / 7), np.cos(2 * np.pi * wd / 7)
        df["weekend"] = wd.ge(5).astype(float)
        return df

    def _clean(self, raw: pd.DataFrame) -> pd.DataFrame:
        raw = raw.copy()
        for col in ["total_views"] + self.COUNTS:
            v = pd.to_numeric(raw[col], errors="coerce").astype(float)
            raw[col] = v.where(np.isfinite(v) & (v >= 0))
        raw.loc[raw.total_views.eq(0) & (raw.total_likes.gt(0) | raw.total_comments.gt(0)), "total_views"] = np.nan
        if "available_mask" in raw:
            raw.loc[~raw.available_mask.eq(1).fillna(False), "total_views"] = np.nan
        raw["engagement_rate"] = (raw.total_likes + raw.total_comments) / raw.total_views.where(raw.total_views > 0)
        return raw

    def _continuous(self, rows: pd.DataFrame) -> pd.DataFrame:
        end = _GoldCache.get().ds.max()
        raw = self._clean(rows)
        uid = raw.unique_id.iloc[0]
        signals = self.COUNTS + ["engagement_rate"]
        g = raw.set_index("ds").sort_index()
        d = g[["total_views"] + signals].reindex(pd.date_range(g.index.min(), end, name="ds"))
        d["unique_id"] = uid
        d["available_mask"] = d.total_views.notna().astype("float32")
        d["y"] = np.log1p(d.total_views.ffill())
        for c in self.COUNTS[2:]:
            d["log_" + c] = np.log1p(d[c].ffill().fillna(0))
        d["growth7"] = d.y.diff(7).fillna(0)
        d["vol7"] = d.y.rolling(7).std().fillna(0)
        return self._add_calendar(d.reset_index())

    def _to_nf(self, train: pd.DataFrame, target: str) -> pd.DataFrame:
        df = train[["unique_id", "ds"] + self.HIST + self.FUTR].copy()
        if target == "views":
            df["y"], df["available_mask"] = train.y.values, train.available_mask.values
        else:
            er = train.groupby("unique_id").engagement_rate.ffill()
            df["y"] = np.log1p(100 * er).fillna(0).values
            df["available_mask"] = train.engagement_rate.notna().astype(float).values
        return df

    def _load(self, target: str):
        if target not in self._models:
            with self._load_lock:
                if target not in self._models:
                    # Celery replaces stdout with LoggingProxy, which lacks the
                    # ``encoding`` attribute Ray inspects while NeuralForecast
                    # is imported. Expose the normal stream interface for that
                    # import, then restore Celery's logger proxy immediately.
                    original_stdout = sys.stdout
                    if not hasattr(original_stdout, "encoding"):
                        class _StdoutWithEncoding:
                            def __init__(self, stream):
                                self._stream = stream
                                self.encoding = getattr(sys.__stdout__, "encoding", None) or "utf-8"

                            def __getattr__(self, name):
                                return getattr(self._stream, name)

                        sys.stdout = _StdoutWithEncoding(original_stdout)
                    try:
                        from neuralforecast import NeuralForecast
                    finally:
                        sys.stdout = original_stdout
                    import torch

                    torch.set_num_threads(1)
                    path = self.artifacts_path() / f"model_{target}"
                    nf = NeuralForecast.load(path=str(path))
                    for m in nf.models:  # suy luận trên CPU, tắt log/progress bar của Lightning
                        m.trainer_kwargs.update(accelerator="cpu", devices=1, enable_progress_bar=False,
                                                logger=False, enable_model_summary=False)
                    self._models[target] = nf
        return self._models[target]

    def _forecast(self, rows: pd.DataFrame, uid: str, origin: pd.Timestamp) -> Dict[str, Any]:
        settings_json = json.loads((self.artifacts_path() / "settings.json").read_text(encoding="utf-8"))
        scale = float(settings_json["scale"])
        panel = self._continuous(rows)
        train = panel[panel.ds < origin].dropna(subset=["y"]).copy()
        keys = ["unique_id", "ds"]
        grid = self._add_calendar(pd.DataFrame({"unique_id": uid, "ds": pd.date_range(origin, periods=H)}))
        out = {}
        for target in ("views", "engagement"):
            pred = self._load(target).predict(df=self._to_nf(train, target), futr_df=grid[keys + self.FUTR])
            values = grid[keys].merge(pred, on=keys, validate="one_to_one").drop(columns=keys).to_numpy()
            assert values.shape == (H, 3) and np.isfinite(values).all()
            q = np.expm1(np.sort(values, axis=1).clip(0, 35))
            out[target] = q if target == "views" else q / 100
        # Hiệu chỉnh biên độ (notebook 05, mục 4): kéo trung vị về LastValue theo hệ số `scale`.
        last = float(train.total_views.dropna().iloc[-1])
        shift = (1 - scale) * (last - out["views"][:, 1])
        views = (out["views"] + shift[:, None]).clip(0)
        hist = train.total_views.ffill().to_numpy()
        return {
            "views": views,
            "er": out["engagement"][:, 1],
            "hist_views": hist,
            "observed_last_56": int(train.available_mask.tail(L).sum()),
        }


# ============================================================================ TFT (notebook 06)
class TFTPredictor(DirectForecaster):
    model_type = "TFT_14DAY"
    display_name = "TFT 14 ngày"
    notebook = "06_train_tft.ipynb"
    artifact_dir = "tft_14day"
    artifact_files = ("deploy_meta.json", "settings.json", "scaling.csv", "TFT.pt")
    FEATURE_COLS = ["y", "er", "growth7", "vol7", "video_delta", "bursts28", "since_peak",
                    "available_mask", "weekday_sin", "weekday_cos"]

    _net = None
    _cfg: Dict[str, Any] = {}

    def _continuous(self, rows: pd.DataFrame) -> pd.DataFrame:
        """make_continuous_timeseries + build_features của notebook 06 cho một chủ đề."""
        end = _GoldCache.get().ds.max()
        df = rows.drop_duplicates().sort_values(["unique_id", "ds"]).copy()
        cols = ["total_views", "total_likes", "total_comments", "trending_video_count"]
        values = df[cols].apply(pd.to_numeric, errors="coerce").astype(float)
        df[cols] = values.where(np.isfinite(values) & (values >= 0))
        invalid = (df.total_views == 0) & ((df.total_likes > 0) | (df.total_comments > 0))
        if "available_mask" in df:
            invalid |= ~df.available_mask.eq(1).fillna(False)
        df.loc[invalid, "total_views"] = np.nan
        df["engagement_rate"] = (df.total_likes + df.total_comments) / df.total_views.where(df.total_views > 0)
        uid = df.unique_id.iloc[0]
        days = pd.date_range(df.ds.min(), end, name="ds")
        g = df.set_index("ds")[["total_views", "engagement_rate", "trending_video_count"]].reindex(days)
        g = g.assign(unique_id=uid, available_mask=g.total_views.notna().astype("float32")).reset_index()

        g["category"] = float(uid.startswith("CATEGORY::"))
        g["y"] = np.log1p(g.total_views.ffill())
        g["er"] = np.log1p(100 * g.engagement_rate.ffill())
        g["growth7"] = g.y.diff(7)
        g["vol7"] = g.y.rolling(7).std()
        g["video_delta"] = np.log1p(g.trending_video_count.ffill().fillna(0)).diff(7)
        y = g.total_views
        past = y.shift().rolling(7)
        low = y.shift(-1).iloc[::-1].rolling(3).min().iloc[::-1]
        peak = (past.mean() > 0) & (y >= 1.2 * past.mean()) & (y > y.shift(-1)) & (y > y.shift())
        peak &= (y >= 1.1 * y.shift()) & (low <= .9 * y) & (y - np.maximum(past.min(), low) >= .15 * past.mean())
        g["event"] = peak.astype(float).where(y.notna() & past.mean().notna() & low.notna())
        confirmed = g.event.shift(3)
        age = pd.Series(np.arange(len(g)), index=g.index)
        g["since_peak"] = np.log1p((age - age.where(confirmed.eq(1)).ffill() + 3).fillna(120).clip(upper=120))
        g["bursts28"] = confirmed.rolling(28, min_periods=1).sum()
        weekday = g.ds.dt.dayofweek
        g["weekday_sin"] = np.sin(2 * np.pi * weekday / 7)
        g["weekday_cos"] = np.cos(2 * np.pi * weekday / 7)
        return g

    def _load(self):
        if TFTPredictor._net is None:
            with self._load_lock:
                if TFTPredictor._net is None:
                    import torch
                    from pytorch_forecasting import TemporalFusionTransformer
                    from pytorch_forecasting.metrics import QuantileLoss

                    torch.set_num_threads(1)
                    folder = self.artifacts_path()
                    saved = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
                    cfg, vocab = saved["config"], saved["vocab"]
                    hist_vars, future_vars = saved["history"], saved["future"]

                    class TFT(TemporalFusionTransformer):
                        def transform_output(self, prediction, target_scale, **kwargs):
                            return prediction

                    cats = ["topic_type", "topic_id"]
                    net = TFT(hidden_size=cfg["hidden"], attention_head_size=cfg["heads"], max_encoder_length=cfg["lookback"],
                              dropout=cfg["dropout"], hidden_continuous_size=4, causal_attention=True,
                              static_categoricals=cats, x_categoricals=cats, embedding_paddings=["topic_id"],
                              embedding_sizes={"topic_type": (2, 2), "topic_id": (len(vocab) + 1, 6)},
                              x_reals=hist_vars + future_vars[2:], time_varying_reals_encoder=hist_vars,
                              time_varying_reals_decoder=future_vars, output_size=9,
                              loss=QuantileLoss(quantiles=[.1, .5, .9]), log_interval=-1)
                    net.load_state_dict(torch.load(folder / "TFT.pt", map_location="cpu", weights_only=True))
                    net.eval()
                    scaling = pd.read_csv(folder / "scaling.csv", index_col=0)
                    TFTPredictor._cfg = dict(cfg=cfg, vocab=vocab, hist_vars=hist_vars,
                                             mu=scaling["mean"], sd=scaling["std"])
                    TFTPredictor._net = net
        return TFTPredictor._net, TFTPredictor._cfg

    def _forecast(self, rows: pd.DataFrame, uid: str, origin: pd.Timestamp) -> Dict[str, Any]:
        import torch
        import torch.nn.functional as F

        net, c = self._load()
        feat = self._continuous(rows)
        i = int(np.flatnonzero(feat.ds.eq(origin - pd.Timedelta(days=1)).to_numpy())[0])
        if i < L - 1:
            raise ForecastInputError(f"Cần ít nhất {L} ngày dữ liệu liên tục trước {_iso(origin)}.", code="insufficient_history")
        mu, sd = c["mu"], c["sd"]
        X = torch.as_tensor(feat[["y", "er"]].fillna(0).to_numpy(), dtype=torch.float32)
        exog = torch.as_tensor(((feat[self.FEATURE_COLS] - mu[self.FEATURE_COLS]) / sd[self.FEATURE_COLS])
                               .fillna(0).clip(-5, 5).to_numpy(), dtype=torch.float32)
        week = np.arange(7)
        cal = torch.as_tensor(np.column_stack([(np.sin(2 * np.pi * week / 7) - mu.weekday_sin) / sd.weekday_sin,
                                               (np.cos(2 * np.pi * week / 7) - mu.weekday_cos) / sd.weekday_cos,
                                               week >= 5]), dtype=torch.float32)
        h = torch.arange(1, H + 1)
        dow = int(feat.ds.iloc[i].weekday())
        calendar14 = torch.cat([cal[(dow + h) % 7], (h.float() / H)[:, None]], -1)[None]

        idx = torch.arange(i - L + 1, i + 1)
        raw = X[idx][None]
        last = raw[:, -1:]
        scale = raw.std(1, keepdim=True).clamp(.04, 1.25)
        enc = torch.cat([((raw - last) / scale).clamp(-6, 6), exog[idx][None]], -1)
        cats = torch.tensor([[int(uid.startswith("CATEGORY::")), int(c["vocab"].get(uid, 0))]])[:, None]
        one = torch.ones(1, dtype=torch.long)
        x = dict(encoder_lengths=one * L, decoder_lengths=one * H,
                 encoder_cat=cats.expand(-1, L, -1), decoder_cat=cats.expand(-1, H, -1),
                 encoder_cont=F.pad(enc, (0, 2)), decoder_cont=F.pad(calendar14, (len(c["hist_vars"]) - 2, 0)),
                 target_scale=None)
        with torch.no_grad():
            z = net(x).prediction
        q = z[:, :, :6].reshape(1, H, 2, 3)
        q = torch.stack([torch.minimum(q[..., 0], q[..., 1]), q[..., 1], torch.maximum(q[..., 2], q[..., 1])], -1)
        out = torch.expm1((last[..., None] + scale[..., None] * q).clamp(0, 35))[0].numpy().astype(float)
        past = feat.iloc[: i + 1]
        return {
            "views": out[:, 0, :],
            "er": out[:, 1, 1] / 100,
            "hist_views": past.total_views.ffill().to_numpy(),
            "observed_last_56": int(past.available_mask.tail(L).sum()),
        }


_PREDICTORS = {NBeatsxPredictor.model_type: NBeatsxPredictor, TFTPredictor.model_type: TFTPredictor}


def get_direct_predictor(model_type: str) -> Optional[DirectForecaster]:
    cls = _PREDICTORS.get(model_type)
    return cls() if cls else None
