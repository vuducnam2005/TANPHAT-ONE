"""Configuration loader and hot-reloading secrets store for tp-device-gateway.

Secrets are never hardcoded or logged. Rotating active_secret / previous_secret
in the mounted secrets JSON file takes effect automatically without code edits
or container restarts.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field


def _csv_set(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _float_env(name: str, default: float, *, minimum: float = 0.1) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


@dataclass(frozen=True)
class GatewayConfig:
    gateway_id: str = "tp-device-gateway-vp"
    device_bind_host: str = "0.0.0.0"
    device_port: int = 8091
    admin_bind_host: str = "0.0.0.0"
    admin_port: int = 8092
    device_public_base_url: str = ""  # Optional LAN URL for device-pull photo tokens (e.g. http://192.168.1.162:8091)
    allowed_device_ips: tuple[str, ...] = ("192.168.1.74",)
    allowed_device_serials: tuple[str, ...] = ("8116244400150",)
    device_id_map: dict[str, str] = field(default_factory=lambda: {"8116244400150": "senseface-7b-vp"})
    default_device_id: str = "senseface-7b-vp"
    device_timezone: str = "Asia/Ho_Chi_Minh"
    tz_offset_hours: int = 7
    max_body_bytes: int = 262144  # 256 KiB for ATTLOG
    query_max_body_bytes: int = 4 * 1024 * 1024  # 4 MiB for device DATA QUERY / OPERLOG / BIODATA responses
    admin_max_body_bytes: int = 2 * 1024 * 1024  # 2 MiB for admin command enqueue (e.g. JPEG portrait)
    socket_timeout_sec: float = 15.0
    rate_limit_max: int = 180
    rate_limit_window_sec: int = 60
    odoo_base_url: str = "http://tp-prod-odoo:8069"
    odoo_ingest_path: str = "/tp/internal/device-gateway/ingest"
    odoo_heartbeat_path: str = "/tp/internal/device-gateway/heartbeat"
    odoo_command_result_path: str = "/tp/internal/device-gateway/command-result"
    odoo_device_data_path: str = "/tp/internal/device-gateway/device-data"
    odoo_timeout_sec: float = 10.0
    queue_db_path: str = "/data/gateway_queue.db"
    max_queue_pending: int = 50000
    queue_warn_threshold: int = 100
    heartbeat_interval_sec: float = 15.0
    device_offline_after_sec: int = 60
    adms_delay_sec: int = 5
    adms_error_delay_sec: int = 30
    adms_trans_interval_min: int = 1
    command_default_timeout_sec: int = 45
    command_max_attempts: int = 3
    photo_token_ttl_sec: int = 120
    secrets_file: str = "/run/tp-secrets/device_gateway_secrets.json"
    env_mode: str = "production"

    def device_id_for_serial(self, serial: str) -> str:
        clean = (serial or "").strip()
        return self.device_id_map.get(clean) or (f"device-{clean}" if clean else self.default_device_id)

    @classmethod
    def from_env(cls) -> GatewayConfig:
        device_map_raw = (os.environ.get("TP_GW_DEVICE_ID_MAP") or "").strip()
        device_id_map: dict[str, str] = {}
        if device_map_raw:
            try:
                parsed = json.loads(device_map_raw)
                if isinstance(parsed, dict):
                    device_id_map = {str(k).strip(): str(v).strip() for k, v in parsed.items() if str(k).strip()}
            except ValueError:
                device_id_map = {}
        if not device_id_map:
            serials = _csv_set(os.environ.get("TP_GW_ALLOWED_DEVICE_SERIALS", "8116244400150"))
            default_id = (os.environ.get("TP_GW_DEFAULT_DEVICE_ID") or os.environ.get("TP_GW_DEVICE_ID") or "senseface-7b-vp").strip()
            for sn in serials:
                device_id_map[sn] = default_id if len(serials) == 1 else f"device-{sn}"

        return cls(
            gateway_id=(os.environ.get("TP_GW_ID") or "tp-device-gateway-vp").strip(),
            device_bind_host=(os.environ.get("TP_GW_DEVICE_BIND_HOST") or os.environ.get("TP_GW_DEVICE_BIND") or "0.0.0.0").strip(),
            device_port=_int_env("TP_GW_DEVICE_PORT", 8091, minimum=1),
            admin_bind_host=(os.environ.get("TP_GW_ADMIN_BIND_HOST") or os.environ.get("TP_GW_ADMIN_BIND") or "0.0.0.0").strip(),
            admin_port=_int_env("TP_GW_ADMIN_PORT", 8092, minimum=1),
            device_public_base_url=(os.environ.get("TP_GW_DEVICE_PUBLIC_BASE_URL") or "").strip().rstrip("/"),
            allowed_device_ips=_csv_set(os.environ.get("TP_GW_ALLOWED_DEVICE_IPS", "192.168.1.74")),
            allowed_device_serials=_csv_set(os.environ.get("TP_GW_ALLOWED_DEVICE_SERIALS", "8116244400150")),
            device_id_map=device_id_map,
            default_device_id=(os.environ.get("TP_GW_DEFAULT_DEVICE_ID") or os.environ.get("TP_GW_DEVICE_ID") or "senseface-7b-vp").strip(),
            device_timezone=(os.environ.get("TP_GW_TIMEZONE") or "Asia/Ho_Chi_Minh").strip(),
            tz_offset_hours=_int_env("TP_GW_TZ_OFFSET_HOURS", 7, minimum=-12),
            max_body_bytes=_int_env("TP_GW_MAX_BODY_BYTES", 262144, minimum=1024),
            query_max_body_bytes=_int_env("TP_GW_QUERY_MAX_BODY_BYTES", 4 * 1024 * 1024, minimum=65536),
            admin_max_body_bytes=_int_env("TP_GW_ADMIN_MAX_BODY_BYTES", 2 * 1024 * 1024, minimum=65536),
            socket_timeout_sec=_float_env("TP_GW_SOCKET_TIMEOUT_SEC", 15.0, minimum=1.0),
            rate_limit_max=_int_env("TP_GW_RATE_LIMIT_MAX", 180, minimum=5),
            rate_limit_window_sec=_int_env("TP_GW_RATE_LIMIT_WINDOW_SEC", 60, minimum=1),
            odoo_base_url=(os.environ.get("TP_GW_ODOO_BASE_URL") or "http://tp-prod-odoo:8069").strip().rstrip("/"),
            odoo_ingest_path=(os.environ.get("TP_GW_ODOO_INGEST_PATH") or "/tp/internal/device-gateway/ingest").strip(),
            odoo_heartbeat_path=(os.environ.get("TP_GW_ODOO_HEARTBEAT_PATH") or "/tp/internal/device-gateway/heartbeat").strip(),
            odoo_command_result_path=(os.environ.get("TP_GW_ODOO_COMMAND_RESULT_PATH") or "/tp/internal/device-gateway/command-result").strip(),
            odoo_device_data_path=(os.environ.get("TP_GW_ODOO_DEVICE_DATA_PATH") or "/tp/internal/device-gateway/device-data").strip(),
            odoo_timeout_sec=_float_env("TP_GW_ODOO_TIMEOUT_SEC", 10.0, minimum=1.0),
            queue_db_path=(os.environ.get("TP_GW_QUEUE_DB_PATH") or "/data/gateway_queue.db").strip(),
            max_queue_pending=_int_env("TP_GW_MAX_QUEUE_PENDING", 50000, minimum=10),
            queue_warn_threshold=_int_env("TP_GW_QUEUE_WARN_THRESHOLD", 100, minimum=1),
            heartbeat_interval_sec=_float_env(
                "TP_GW_HEARTBEAT_INTERVAL_SEC",
                _float_env("TP_GW_HEARTBEAT_SEC", 15.0, minimum=1.0),
                minimum=1.0,
            ),
            device_offline_after_sec=_int_env("TP_GW_DEVICE_OFFLINE_AFTER_SEC", 60, minimum=5),
            adms_delay_sec=_int_env("TP_GW_ADMS_DELAY_SEC", 5, minimum=1),
            adms_error_delay_sec=_int_env("TP_GW_ADMS_ERROR_DELAY_SEC", 30, minimum=5),
            adms_trans_interval_min=_int_env("TP_GW_ADMS_TRANS_INTERVAL_MIN", 1, minimum=1),
            command_default_timeout_sec=_int_env("TP_GW_COMMAND_TIMEOUT_SEC", 45, minimum=5),
            command_max_attempts=_int_env("TP_GW_COMMAND_MAX_ATTEMPTS", 3, minimum=1),
            photo_token_ttl_sec=_int_env("TP_GW_PHOTO_TOKEN_TTL_SEC", 120, minimum=15),
            secrets_file=(os.environ.get("TP_GW_SECRETS_FILE") or "/run/tp-secrets/device_gateway_secrets.json").strip(),
            env_mode=(os.environ.get("TP_ENV_MODE") or "production").strip().lower(),
        )


@dataclass(frozen=True)
class GatewaySecrets:
    active_secret: str = ""
    previous_secret: str = ""
    admin_token: str = ""
    previous_admin_token: str = ""
    device_auth_token: str = ""

    def signing_secret(self) -> str:
        return self.active_secret

    def valid_admin_secrets(self) -> tuple[str, ...]:
        vals = [self.admin_token, self.previous_admin_token, self.active_secret, self.previous_secret]
        out: list[str] = []
        for item in vals:
            if item and item not in out:
                out.append(item)
        return tuple(out)


class SecretStore:
    """Thread-safe hot-reloading secrets provider (re-reads JSON file when mtime changes)."""

    def __init__(self, secrets_file: str = "", fallback: GatewaySecrets | None = None):
        self._path = (secrets_file or "").strip()
        self._fallback = fallback
        self._lock = threading.Lock()
        self._mtime: float | None = None
        self._cached: GatewaySecrets = GatewaySecrets()

    def _from_env(self) -> GatewaySecrets:
        if self._fallback is not None:
            return self._fallback
        return GatewaySecrets(
            active_secret=(os.environ.get("TP_GW_ACTIVE_SECRET") or "").strip(),
            previous_secret=(os.environ.get("TP_GW_PREVIOUS_SECRET") or "").strip(),
            admin_token=(os.environ.get("TP_GW_ADMIN_TOKEN") or "").strip(),
            previous_admin_token=(os.environ.get("TP_GW_PREVIOUS_ADMIN_TOKEN") or "").strip(),
            device_auth_token=(os.environ.get("TP_GW_DEVICE_AUTH_TOKEN") or "").strip(),
        )

    def current(self) -> GatewaySecrets:
        with self._lock:
            if self._path and os.path.isfile(self._path):
                try:
                    mtime = os.path.getmtime(self._path)
                    if self._mtime != mtime:
                        with open(self._path, encoding="utf-8") as fh:
                            data = json.load(fh)
                        if isinstance(data, dict):
                            self._cached = GatewaySecrets(
                                active_secret=str(data.get("active_secret") or "").strip(),
                                previous_secret=str(data.get("previous_secret") or "").strip(),
                                admin_token=str(data.get("admin_token") or "").strip(),
                                previous_admin_token=str(data.get("previous_admin_token") or "").strip(),
                                device_auth_token=str(data.get("device_auth_token") or "").strip(),
                            )
                            self._mtime = mtime
                    return self._cached
                except (OSError, ValueError, TypeError):
                    if self._cached.active_secret:
                        return self._cached
            return self._from_env()
