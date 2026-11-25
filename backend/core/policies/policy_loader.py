import copy
import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict

import yaml

logger = logging.getLogger(__name__)


class PolicyLoader:
    """
    Singleton đọc, validate và hợp nhất chính sách từ `optimization_policies.yaml`
    kết hợp khả năng ghi đè linh hoạt thông qua biến môi trường (ENV).
    """

    _instance = None
    _lock = threading.Lock()

    DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "optimization_policies.yaml"
    # Khai báo type annotation ở cấp độ class
    _policy_path: Path
    _policies: Dict[str, Any]
    def __new__(cls, policy_path: Path | None = None):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._policy_path = Path(policy_path) if policy_path else cls.DEFAULT_POLICY_PATH
                    instance._policies = {}
                    instance._load_and_validate()
                    cls._instance = instance
        return cls._instance

    def _load_and_validate(self) -> None:
        if not self._policy_path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp cấu hình chính sách tại: {self._policy_path}")

        with open(self._policy_path, "r", encoding="utf-8") as f:
            raw_data = yaml.safe_load(f) or {}

        if not isinstance(raw_data, dict):
            raise ValueError("Cấu trúc tệp optimization_policies.yaml không hợp lệ (phải là YAML mapping).")

        policies = copy.deepcopy(raw_data)
        self._apply_env_overrides(policies)
        self._validate(policies)
        self._policies = policies
        logger.info("Đã nạp thành công optimization_policies.yaml (version=%s)", policies.get("version"))

    @staticmethod
    def _parse_bool(val: str) -> bool:
        return val.strip().lower() in {"1", "true", "yes", "on"}

    def _apply_env_overrides(self, policies: Dict[str, Any]) -> None:
        """Cho phép ghi đè nhanh các tham số vận hành quan trọng qua ENV mà không cần sửa YAML."""
        if "EXECUTION_ASYNC_MODE" in os.environ:
            policies.setdefault("execution_policy", {})["async_mode"] = self._parse_bool(
                os.environ["EXECUTION_ASYNC_MODE"]
            )
        if "FORECAST_CACHE_ENABLED" in os.environ:
            policies.setdefault("forecast_cache", {})["enabled"] = self._parse_bool(
                os.environ["FORECAST_CACHE_ENABLED"]
            )
        if "FORECAST_CACHE_TTL" in os.environ:
            policies.setdefault("forecast_cache", {})["ttl_seconds"] = int(os.environ["FORECAST_CACHE_TTL"])
        if "CB_FAILURE_THRESHOLD" in os.environ:
            policies.setdefault("remote_inference", {}).setdefault("circuit_breaker", {})["failure_threshold"] = int(
                os.environ["CB_FAILURE_THRESHOLD"]
            )
        if "CB_RECOVERY_TIMEOUT" in os.environ:
            policies.setdefault("remote_inference", {}).setdefault("circuit_breaker", {})["recovery_timeout_sec"] = int(
                os.environ["CB_RECOVERY_TIMEOUT"]
            )
        if "REMOTE_CONNECT_TIMEOUT" in os.environ:
            policies.setdefault("remote_inference", {})["connect_timeout_sec"] = float(
                os.environ["REMOTE_CONNECT_TIMEOUT"]
            )
        if "REMOTE_READ_TIMEOUT" in os.environ:
            policies.setdefault("remote_inference", {})["read_timeout_sec"] = float(
                os.environ["REMOTE_READ_TIMEOUT"]
            )

    def _validate(self, policies: Dict[str, Any]) -> None:
        required_sections = [
            "model_registry",
            "forecast_cache",
            "remote_inference",
            "execution_policy",
            "process_resource_policy",
            "status_tracking_policy",
            "frontend_delivery_policy",
        ]
        for section in required_sections:
            if section not in policies or not isinstance(policies[section], dict):
                raise ValueError(f"Thiếu khối cấu hình bắt buộc trong optimization_policies.yaml: '{section}'")

        cb = policies["remote_inference"].get("circuit_breaker", {})
        if cb.get("failure_threshold", 0) < 1:
            raise ValueError("circuit_breaker.failure_threshold phải >= 1")
        if cb.get("recovery_timeout_sec", 0) < 1:
            raise ValueError("circuit_breaker.recovery_timeout_sec phải >= 1")

        backoff = policies["status_tracking_policy"].get("polling_backoff_ms", [])
        if not isinstance(backoff, list) or not backoff or any(not isinstance(x, int) or x <= 0 for x in backoff):
            raise ValueError("status_tracking_policy.polling_backoff_ms phải là danh sách số nguyên dương.")

        fe = policies["frontend_delivery_policy"]
        if fe.get("default_historical_window_days", 30) > fe.get("max_historical_window_days", 90):
            raise ValueError("default_historical_window_days không được vượt quá max_historical_window_days.")

    def reload(self) -> Dict[str, Any]:
        with self._lock:
            self._load_and_validate()
            return copy.deepcopy(self._policies)

    @property
    def data(self) -> Dict[str, Any]:
        return self._policies

    def get(self, dotted_path: str, default: Any = None) -> Any:
        """Truy xuất tham số theo đường dẫn dạng 'remote_inference.circuit_breaker.failure_threshold'."""
        current: Any = self._policies
        for part in dotted_path.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return default
        return current

    def should_load_ml_models(self, role: str) -> bool:
        if not self.get("process_resource_policy.enforce_role_isolation", True):
            return True
        return bool(self.get(f"process_resource_policy.roles.{role}.load_ml_models", role == "worker"))

    def should_load_gold_parquet(self, role: str) -> bool:
        if not self.get("process_resource_policy.enforce_role_isolation", True):
            return True
        return bool(self.get(f"process_resource_policy.roles.{role}.load_gold_parquet", True))


def get_policies() -> PolicyLoader:
    return PolicyLoader()