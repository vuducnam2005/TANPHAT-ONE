"""Durable local SQLite WAL queue, device telemetry and redacted log ring buffer."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from .adms import NormalizedEvent
from .security import redact_text


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _utc_iso(dt: datetime | None = None) -> str:
    val = dt or _utc_now()
    if val.tzinfo is None:
        val = val.replace(tzinfo=UTC)
    return val.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class GatewayStorage:
    """Persistent WAL-mode SQLite store guaranteeing zero event loss during Odoo outages."""

    def __init__(self, db_path: str, *, max_pending: int = 50000, warn_threshold: int = 100, log_ring_max: int = 500):
        self.db_path = db_path
        self.max_pending = max(10, int(max_pending))
        self.warn_threshold = max(1, int(warn_threshold))
        self.log_ring_max = max(50, int(log_ring_max))
        self._lock = threading.Lock()
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent and db_path != ":memory:":
            os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15.0)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=FULL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS queued_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedupe_key TEXT NOT NULL UNIQUE,
                    raw_payload_hash TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_serial TEXT NOT NULL,
                    employee_code TEXT NOT NULL,
                    event_time_device TEXT NOT NULL,
                    event_time_device_utc TEXT NOT NULL,
                    event_time_server TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    punch_state TEXT NOT NULL,
                    verify_mode TEXT NOT NULL,
                    work_date TEXT NOT NULL,
                    transaction_id TEXT NOT NULL,
                    raw_line TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_retry_at TEXT NOT NULL,
                    last_error TEXT NOT NULL DEFAULT '',
                    delivered_at TEXT NOT NULL DEFAULT '',
                    odoo_state TEXT NOT NULL DEFAULT '',
                    latency_ms INTEGER NOT NULL DEFAULT 0
                )
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_qe_status_retry ON queued_events(status, next_retry_at)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_qe_raw_hash ON queued_events(device_serial, raw_payload_hash)")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS device_state (
                    device_serial TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    last_ip TEXT NOT NULL DEFAULT '',
                    last_user_agent TEXT NOT NULL DEFAULT '',
                    last_seen_at TEXT NOT NULL DEFAULT '',
                    last_handshake_at TEXT NOT NULL DEFAULT '',
                    last_attlog_at TEXT NOT NULL DEFAULT '',
                    last_attlog_stamp TEXT NOT NULL DEFAULT '0',
                    total_requests INTEGER NOT NULL DEFAULT 0,
                    total_events_received INTEGER NOT NULL DEFAULT 0
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS gateway_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS redacted_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL
                )
            """)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ meta / logs
    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM gateway_meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO gateway_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    def is_intake_paused(self) -> bool:
        return self.get_meta("intake_paused", "0") == "1"

    def set_intake_paused(self, paused: bool) -> bool:
        val = "1" if paused else "0"
        self.set_meta("intake_paused", val)
        return paused

    def append_log(self, level: str, message: str) -> None:
        safe = redact_text(message)
        ts = _utc_iso()
        with self._lock:
            self._conn.execute("INSERT INTO redacted_logs(ts, level, message) VALUES(?, ?, ?)", (ts, level.upper(), safe))
            self._conn.execute(
                "DELETE FROM redacted_logs WHERE id <= (SELECT COALESCE(MAX(id), 0) - ? FROM redacted_logs)",
                (self.log_ring_max,),
            )
            self._conn.commit()

    def get_recent_logs(self, limit: int = 100) -> list[dict[str, str]]:
        lim = max(1, min(500, int(limit or 100)))
        with self._lock:
            rows = self._conn.execute(
                "SELECT ts, level, message FROM redacted_logs ORDER BY id DESC LIMIT ?",
                (lim,),
            ).fetchall()
            return [{"ts": r["ts"], "level": r["level"], "message": r["message"]} for r in reversed(rows)]

    # ------------------------------------------------------------------ device telemetry
    def record_device_contact(
        self,
        *,
        device_serial: str,
        device_id: str,
        client_ip: str,
        user_agent: str,
        kind: str,
        attlog_stamp: str | None = None,
        events_count: int = 0,
    ) -> None:
        now = _utc_iso()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM device_state WHERE device_serial = ?",
                (device_serial,),
            ).fetchone()
            if row is None:
                self._conn.execute(
                    """
                    INSERT INTO device_state(
                        device_serial, device_id, last_ip, last_user_agent, last_seen_at,
                        last_handshake_at, last_attlog_at, last_attlog_stamp, total_requests, total_events_received
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        device_serial,
                        device_id,
                        client_ip,
                        user_agent[:128],
                        now,
                        now if kind == "handshake" else "",
                        now if kind == "attlog" else "",
                        (attlog_stamp or "0").strip() or "0",
                        1,
                        max(0, int(events_count)),
                    ),
                )
            else:
                hs = now if kind == "handshake" else row["last_handshake_at"]
                att = now if kind == "attlog" else row["last_attlog_at"]
                stamp = (attlog_stamp.strip() if attlog_stamp and attlog_stamp.strip() else row["last_attlog_stamp"])
                self._conn.execute(
                    """
                    UPDATE device_state
                       SET device_id = ?,
                           last_ip = ?,
                           last_user_agent = ?,
                           last_seen_at = ?,
                           last_handshake_at = ?,
                           last_attlog_at = ?,
                           last_attlog_stamp = ?,
                           total_requests = total_requests + 1,
                           total_events_received = total_events_received + ?
                     WHERE device_serial = ?
                    """,
                    (device_id, client_ip, user_agent[:128], now, hs, att, stamp, max(0, int(events_count)), device_serial),
                )
            self._conn.commit()

    def get_device_stamp(self, device_serial: str) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT last_attlog_stamp FROM device_state WHERE device_serial = ?",
                (device_serial,),
            ).fetchone()
            return (row["last_attlog_stamp"] or "0") if row else "0"

    # ------------------------------------------------------------------ durable event queue
    def enqueue_events(self, events: list[NormalizedEvent]) -> dict[str, int]:
        """Atomically persist parsed events before ACKing the device.

        Deduplicates by dedupe_key and (when transaction_id is empty) by raw_payload_hash.
        Enforces max_pending capacity limit so disk usage stays bounded.
        """
        created = 0
        duplicate = 0
        overflow = 0
        now_iso = _utc_iso()
        with self._lock:
            pending_count = int(
                self._conn.execute("SELECT COUNT(*) FROM queued_events WHERE status != 'delivered'").fetchone()[0],
            )
            for ev in events:
                exists = self._conn.execute(
                    "SELECT 1 FROM queued_events WHERE dedupe_key = ?",
                    (ev.dedupe_key,),
                ).fetchone()
                if exists:
                    duplicate += 1
                    continue
                if not ev.transaction_id:
                    raw_dup = self._conn.execute(
                        "SELECT 1 FROM queued_events WHERE device_serial = ? AND raw_payload_hash = ? AND transaction_id = ''",
                        (ev.device_serial, ev.raw_payload_hash),
                    ).fetchone()
                    if raw_dup:
                        duplicate += 1
                        continue
                if pending_count >= self.max_pending:
                    overflow += 1
                    continue
                self._conn.execute(
                    """
                    INSERT INTO queued_events(
                        dedupe_key, raw_payload_hash, device_id, device_serial, employee_code,
                        event_time_device, event_time_device_utc, event_time_server, event_type,
                        punch_state, verify_mode, work_date, transaction_id, raw_line,
                        received_at, status, attempts, next_retry_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?)
                    """,
                    (
                        ev.dedupe_key,
                        ev.raw_payload_hash,
                        ev.device_id,
                        ev.device_serial,
                        ev.employee_code,
                        ev.event_time_device,
                        ev.event_time_device_utc,
                        ev.event_time_server,
                        ev.event_type,
                        ev.punch_state,
                        ev.verify_mode,
                        ev.work_date,
                        ev.transaction_id,
                        ev.raw_line,
                        ev.received_at,
                        now_iso,
                    ),
                )
                created += 1
                pending_count += 1
            if created:
                self._conn.execute(
                    "INSERT INTO gateway_meta(key, value) VALUES('last_event_received_at', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (now_iso,),
                )
            self._conn.commit()
        return {"created": created, "duplicate": duplicate, "overflow": overflow, "pending": pending_count}

    def fetch_due_batch(self, limit: int = 50) -> list[dict]:
        now_iso = _utc_iso()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM queued_events
                 WHERE status IN ('pending', 'failed')
                   AND next_retry_at <= ?
                 ORDER BY id ASC
                 LIMIT ?
                """,
                (now_iso, max(1, int(limit))),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_delivered(self, results_by_key: dict[str, dict], *, now: datetime | None = None) -> int:
        delivered_dt = now or _utc_now()
        delivered_iso = _utc_iso(delivered_dt)
        count = 0
        with self._lock:
            for dedupe_key, info in results_by_key.items():
                row = self._conn.execute(
                    "SELECT id, received_at FROM queued_events WHERE dedupe_key = ?",
                    (dedupe_key,),
                ).fetchone()
                if not row:
                    continue
                latency_ms = 0
                try:
                    rec_dt = datetime.strptime(row["received_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                    latency_ms = max(0, int((delivered_dt - rec_dt).total_seconds() * 1000))
                except ValueError:
                    latency_ms = 0
                odoo_state = str(info.get("processing_state") or info.get("status") or "applied")[:64]
                err_msg = redact_text(str(info.get("error_message") or ""))[:240]
                self._conn.execute(
                    """
                    UPDATE queued_events
                       SET status = 'delivered',
                           delivered_at = ?,
                           odoo_state = ?,
                           last_error = ?,
                           latency_ms = ?
                     WHERE id = ?
                    """,
                    (delivered_iso, odoo_state, err_msg, latency_ms, row["id"]),
                )
                count += 1
            if count:
                self._conn.execute(
                    "INSERT INTO gateway_meta(key, value) VALUES('last_event_processed_at', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (delivered_iso,),
                )
                self._conn.execute(
                    "INSERT INTO gateway_meta(key, value) VALUES('last_odoo_success_at', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (delivered_iso,),
                )
                self._conn.execute("DELETE FROM gateway_meta WHERE key = 'last_odoo_error'")
            self._conn.commit()
        return count

    def mark_retry(self, event_ids: list[int], error_msg: str, backoff_sec: float) -> None:
        now = _utc_now()
        next_retry = _utc_iso(now + timedelta(seconds=max(1.0, float(backoff_sec))))
        safe_err = redact_text(error_msg)[:240]
        with self._lock:
            for eid in event_ids:
                self._conn.execute(
                    """
                    UPDATE queued_events
                       SET status = 'failed',
                           attempts = attempts + 1,
                           next_retry_at = ?,
                           last_error = ?
                     WHERE id = ? AND status != 'delivered'
                    """,
                    (next_retry, safe_err, eid),
                )
            self._conn.execute(
                "INSERT INTO gateway_meta(key, value) VALUES('last_odoo_error_at', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (_utc_iso(now),),
            )
            self._conn.execute(
                "INSERT INTO gateway_meta(key, value) VALUES('last_odoo_error', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (safe_err,),
            )
            self._conn.commit()

    def requeue_due_now(self) -> int:
        now_iso = _utc_iso()
        with self._lock:
            cur = self._conn.execute(
                "UPDATE queued_events SET next_retry_at = ? WHERE status IN ('pending', 'failed')",
                (now_iso,),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def get_status_snapshot(self, *, device_offline_after_sec: int = 60) -> dict:
        now = _utc_now()
        with self._lock:
            pending = int(self._conn.execute("SELECT COUNT(*) FROM queued_events WHERE status = 'pending'").fetchone()[0])
            failed = int(self._conn.execute("SELECT COUNT(*) FROM queued_events WHERE status = 'failed'").fetchone()[0])
            delivered = int(self._conn.execute("SELECT COUNT(*) FROM queued_events WHERE status = 'delivered'").fetchone()[0])
            unmapped_hint = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM queued_events WHERE status = 'delivered' AND odoo_state = 'pending_map'",
                ).fetchone()[0],
            )
            avg_row = self._conn.execute(
                "SELECT AVG(latency_ms) AS avg_ms FROM (SELECT latency_ms FROM queued_events WHERE status = 'delivered' ORDER BY id DESC LIMIT 100)",
            ).fetchone()
            avg_ms = int(round(float(avg_row["avg_ms"] or 0.0))) if avg_row else 0
            devices = [dict(r) for r in self._conn.execute("SELECT * FROM device_state ORDER BY device_serial").fetchall()]
            meta = {
                r["key"]: r["value"]
                for r in self._conn.execute("SELECT key, value FROM gateway_meta").fetchall()
            }

        for dev in devices:
            online = False
            age_sec = None
            if dev.get("last_seen_at"):
                try:
                    seen_dt = datetime.strptime(dev["last_seen_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                    age_sec = max(0, int((now - seen_dt).total_seconds()))
                    online = age_sec <= device_offline_after_sec
                except ValueError:
                    online = False
            dev["online"] = online
            dev["last_seen_age_sec"] = age_sec

        queue_depth = pending + failed
        return {
            "status": "paused" if meta.get("intake_paused") == "1" else ("degraded" if failed > 0 or queue_depth >= self.warn_threshold else "ok"),
            "intake_paused": meta.get("intake_paused") == "1",
            "queue_pending": pending,
            "queue_failed": failed,
            "queue_depth": queue_depth,
            "queue_capacity": self.max_pending,
            "queue_warning": queue_depth >= self.warn_threshold,
            "delivered_total": delivered,
            "unmapped_hint_count": unmapped_hint,
            "avg_latency_ms": avg_ms,
            "last_event_received_at": meta.get("last_event_received_at", ""),
            "last_event_processed_at": meta.get("last_event_processed_at", ""),
            "last_odoo_success_at": meta.get("last_odoo_success_at", ""),
            "last_odoo_error_at": meta.get("last_odoo_error_at", ""),
            "last_odoo_error": meta.get("last_odoo_error", ""),
            "devices": devices,
            "server_time_utc": _utc_iso(now),
        }
