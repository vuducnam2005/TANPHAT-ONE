"""Background Odoo HTTP forwarder with bounded backoff, command callbacks and heartbeat reporting.

Never touches PostgreSQL directly; only sends signed JSON payloads to Odoo's
internal device-gateway ingest, heartbeat, command-result and device-data endpoints.
Attendance ATTLOG delivery ALWAYS runs at highest priority and is never blocked by command callbacks.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request

from .config import GatewayConfig, SecretStore
from .security import build_signed_headers, redact_text
from .storage import GatewayStorage

_logger = logging.getLogger("tp_device_gateway.forwarder")

_BACKOFF_STEPS = (1.0, 2.0, 5.0, 10.0, 20.0, 30.0)


def _row_to_payload(row: dict) -> dict:
    return {
        "device_id": row["device_id"],
        "device_serial": row["device_serial"],
        "employee_code": row["employee_code"],
        "event_time_device": row["event_time_device"],
        "event_time_device_utc": row["event_time_device_utc"],
        "event_time_server": row["event_time_server"],
        "event_type": row["event_type"],
        "punch_state": row["punch_state"],
        "verify_mode": row["verify_mode"],
        "work_date": row["work_date"],
        "raw_payload_hash": row["raw_payload_hash"],
        "raw_payload": row["raw_line"],
        "transaction_id": row["transaction_id"],
        "received_at": row["received_at"],
        "dedupe_key": row["dedupe_key"],
    }


class OdooForwarder:
    """Delivers durably queued events & command callbacks to Odoo and sends periodic heartbeats."""

    def __init__(self, config: GatewayConfig, storage: GatewayStorage, secret_store: SecretStore):
        self.config = config
        self.storage = storage
        self.secret_store = secret_store
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._flush_lock = threading.Lock()
        self._cb_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._consecutive_errors = 0
        self._cb_consecutive_errors = 0
        self._last_heartbeat = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="tp-gw-forwarder", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def wake(self) -> None:
        self._wake_event.set()

    def _post_signed(self, path: str, payload: dict) -> tuple[int, dict]:
        secret = self.secret_store.current().signing_secret()
        if not secret:
            raise RuntimeError("active_secret_not_configured")
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = build_signed_headers(self.config.gateway_id, secret, raw)
        url = f"{self.config.odoo_base_url}{path}"
        req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.config.odoo_timeout_sec) as resp:
                status = int(resp.status)
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body_err = ""
            try:
                body_err = exc.read().decode("utf-8", errors="replace")[:200]
            except Exception:  # noqa: BLE001
                body_err = ""
            raise RuntimeError(f"http_{exc.code}:{redact_text(body_err)}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"network_error:{redact_text(str(exc.reason))}") from exc
        try:
            parsed = json.loads(body) if body else {}
        except ValueError as exc:
            raise RuntimeError("invalid_odoo_json_response") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("unexpected_odoo_response_type")
        return status, parsed

    def flush_once(self, *, max_batches: int = 20) -> dict[str, int | bool | str]:
        """Deliver due queued attendance events to Odoo; mark delivered only after explicit per-event ACK."""
        with self._flush_lock:
            delivered_total = 0
            batches = 0
            last_error = ""
            while batches < max_batches and not self._stop_event.is_set():
                rows = self.storage.fetch_due_batch(limit=50)
                if not rows:
                    break
                batches += 1
                payload = {
                    "gateway_id": self.config.gateway_id,
                    "events": [_row_to_payload(r) for r in rows],
                }
                try:
                    status, resp = self._post_signed(self.config.odoo_ingest_path, payload)
                    if status != 200 or not resp.get("ok"):
                        raise RuntimeError(f"odoo_rejected:{resp.get('error') or status}")
                    results_list = resp.get("results")
                    if not isinstance(results_list, list):
                        raise RuntimeError("odoo_missing_results_list")
                    ack_map = {}
                    for item in results_list:
                        if isinstance(item, dict) and item.get("dedupe_key"):
                            if item.get("ack", True):
                                ack_map[str(item["dedupe_key"])] = item
                    if ack_map:
                        delivered = self.storage.mark_delivered(ack_map)
                        delivered_total += delivered
                    missing_ids = [r["id"] for r in rows if r["dedupe_key"] not in ack_map]
                    if missing_ids:
                        self._consecutive_errors += 1
                        backoff = _BACKOFF_STEPS[min(self._consecutive_errors - 1, len(_BACKOFF_STEPS) - 1)]
                        self.storage.mark_retry(missing_ids, "odoo_partial_unacked", backoff)
                        last_error = "odoo_partial_unacked"
                        break
                    self._consecutive_errors = 0
                    self.storage.append_log(
                        "INFO",
                        f"Delivered batch of {len(ack_map)} event(s) to Odoo (gateway={self.config.gateway_id})",
                    )
                except Exception as exc:  # noqa: BLE001
                    self._consecutive_errors += 1
                    backoff = _BACKOFF_STEPS[min(self._consecutive_errors - 1, len(_BACKOFF_STEPS) - 1)]
                    err_str = redact_text(str(exc))
                    last_error = err_str
                    self.storage.mark_retry([r["id"] for r in rows], err_str, backoff)
                    _logger.warning("Odoo forward failed (retry in %.0fs): %s", backoff, err_str)
                    self.storage.append_log("WARNING", f"Odoo forward failed (retry {backoff:.0f}s): {err_str}")
                    break
            return {
                "ok": not bool(last_error),
                "delivered": delivered_total,
                "batches": batches,
                "error": last_error,
            }

    def flush_command_callbacks(self, *, max_batches: int = 10) -> int:
        """Deliver pending command status & device read-back callbacks to Odoo without blocking ATTLOG."""
        delivered = 0
        with self._cb_lock:
            self.storage.expire_timed_out_commands()
            for _ in range(max_batches):
                if self._stop_event.is_set():
                    break
                cmds = self.storage.fetch_due_command_callbacks(limit=25)
                if not cmds:
                    break
                payload = {
                    "gateway_id": self.config.gateway_id,
                    "commands": cmds,
                }
                try:
                    status, resp = self._post_signed(self.config.odoo_command_result_path, payload)
                    if status == 200 and resp.get("ok"):
                        self.storage.mark_command_callbacks_delivered([c["command_uid"] for c in cmds])
                        self._cb_consecutive_errors = 0
                        delivered += len(cmds)
                    else:
                        raise RuntimeError(f"odoo_cmd_cb_rejected:{resp.get('error') or status}")
                except Exception as exc:  # noqa: BLE001
                    self._cb_consecutive_errors += 1
                    backoff = _BACKOFF_STEPS[min(self._cb_consecutive_errors - 1, len(_BACKOFF_STEPS) - 1)]
                    self.storage.mark_command_callbacks_retry([c["command_uid"] for c in cmds], backoff)
                    _logger.debug("Command callback delivery deferred (%s)", redact_text(str(exc)))
                    break

            for _ in range(5):
                if self._stop_event.is_set():
                    break
                items = self.storage.fetch_due_device_data(limit=10)
                if not items:
                    break
                payload = {
                    "gateway_id": self.config.gateway_id,
                    "batches": [it["payload"] for it in items],
                }
                try:
                    status, resp = self._post_signed(self.config.odoo_device_data_path, payload)
                    if status == 200 and resp.get("ok"):
                        self.storage.mark_device_data_delivered([it["id"] for it in items])
                        delivered += len(items)
                    else:
                        raise RuntimeError(f"odoo_device_data_rejected:{resp.get('error') or status}")
                except Exception as exc:  # noqa: BLE001
                    backoff = _BACKOFF_STEPS[min(self._cb_consecutive_errors, len(_BACKOFF_STEPS) - 1)]
                    self.storage.mark_device_data_retry([it["id"] for it in items], backoff)
                    _logger.debug("Device data callback deferred (%s)", redact_text(str(exc)))
                    break
        return delivered

    def flush_now(self) -> dict[str, int | bool | str]:
        """Force immediate replay of all pending/failed queued events and callbacks."""
        requeued = self.storage.requeue_due_now()
        result = self.flush_once(max_batches=50)
        cb_delivered = self.flush_command_callbacks(max_batches=20)
        result["requeued"] = requeued
        result["callbacks_delivered"] = cb_delivered
        return result

    def send_heartbeat(self) -> bool:
        self._last_heartbeat = time.monotonic()
        snapshot = self.storage.get_status_snapshot(device_offline_after_sec=self.config.device_offline_after_sec)
        payload = {
            "gateway_id": self.config.gateway_id,
            "device_port": self.config.device_port,
            "allowed_device_ips": list(self.config.allowed_device_ips),
            "allowed_device_serials": list(self.config.allowed_device_serials),
            "snapshot": snapshot,
        }
        try:
            status, resp = self._post_signed(self.config.odoo_heartbeat_path, payload)
            if status == 200 and resp.get("ok"):
                self.storage.set_meta("last_heartbeat_ok_at", snapshot["server_time_utc"])
                if self._consecutive_errors > 0 and snapshot.get("queue_depth", 0) > 0:
                    self._consecutive_errors = 0
                    self.storage.requeue_due_now()
                    self.wake()
                return True
            _logger.warning("Heartbeat rejected by Odoo: status=%s err=%s", status, resp.get("error"))
            return False
        except Exception as exc:  # noqa: BLE001
            err_str = redact_text(str(exc))
            _logger.warning("Heartbeat failed: %s", err_str)
            self.storage.append_log("WARNING", f"Heartbeat to Odoo failed: {err_str}")
            return False

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._wake_event.clear()
            # Priority 1: Always forward attendance ATTLOG first
            self.flush_once()
            # Priority 2: Forward command & device-data callbacks
            self.flush_command_callbacks()
            now = time.monotonic()
            if now - self._last_heartbeat >= self.config.heartbeat_interval_sec:
                self.send_heartbeat()
            self._wake_event.wait(timeout=1.0)
