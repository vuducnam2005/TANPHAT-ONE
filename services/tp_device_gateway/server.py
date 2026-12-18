"""HTTP servers for tp-device-gateway.

Listener 1 (Device LAN port, default 8091):
  - Strictly accepts ZKTeco ADMS/iClock requests ONLY from allowed device IPs & serials.
  - Verified / documented routes:
      GET  /iclock/cdata       (handshake / options)
      POST /iclock/cdata       (table=ATTLOG attendance events; safely ignores biometric tables)
      GET  /iclock/getrequest  (heartbeat / command poll - verified live on SenseFace 7B)
      POST /iclock/devicecmd   (command ACK)
  - Enforces body size limit, socket timeout, sliding-window rate limit, optional device token.

Listener 2 (Internal Admin & Health port, default 8092, internal Docker net / loopback ONLY):
  - GET  /health           (minimal unauthenticated healthcheck for Docker HEALTHCHECK)
  - GET  /internal/status  (authenticated full status & queue telemetry for Odoo System Admin)
  - POST /internal/flush   (authenticated immediate replay/flush trigger)
  - GET  /internal/logs    (authenticated redacted log viewer)
  - POST /internal/intake  (authenticated pause/resume device intake toggle)
"""
from __future__ import annotations

import hmac
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .adms import NON_BIOMETRIC_IGNORED_TABLES, build_handshake_response, parse_attlog_body
from .config import GatewayConfig, SecretStore
from .forwarder import OdooForwarder
from .security import (
    SlidingWindowRateLimiter,
    is_ip_allowed,
    is_serial_allowed,
    normalize_ip,
    redact_text,
    verify_signed_request,
)
from .storage import GatewayStorage

_logger = logging.getLogger("tp_device_gateway.server")


class _TimeoutThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address, handler_cls, *, socket_timeout: float = 10.0):
        self._socket_timeout = socket_timeout
        super().__init__(server_address, handler_cls)

    def finish_request(self, request, client_address):
        request.settimeout(self._socket_timeout)
        super().finish_request(request, client_address)


class DeviceGatewayRuntime:
    """Coordinates storage, forwarder, device HTTP server, and internal admin HTTP server."""

    def __init__(self, config: GatewayConfig, *, secret_store: SecretStore | None = None):
        self.config = config
        self.secret_store = secret_store or SecretStore(config.secrets_file)
        self.storage = GatewayStorage(
            config.queue_db_path,
            max_pending=config.max_queue_pending,
            warn_threshold=config.queue_warn_threshold,
        )
        self.rate_limiter = SlidingWindowRateLimiter(
            max_requests=config.rate_limit_max,
            window_seconds=config.rate_limit_window_sec,
        )
        self.forwarder = OdooForwarder(self.config, self.storage, self.secret_store)
        self.started_at = time.monotonic()
        self.device_server: _TimeoutThreadingHTTPServer | None = None
        self.admin_server: _TimeoutThreadingHTTPServer | None = None
        self._device_thread: threading.Thread | None = None
        self._admin_thread: threading.Thread | None = None

    def _make_device_handler(self):
        runtime = self

        class DeviceRequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002
                _logger.debug("device_http %s", redact_text(format % args))

            def _send_text(self, status: int, body: str) -> None:
                raw = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _read_bounded_body(self) -> tuple[bytes | None, int]:
                cl_raw = self.headers.get("Content-Length")
                if cl_raw is not None:
                    try:
                        cl = int(cl_raw.strip())
                    except ValueError:
                        return None, 400
                    if cl < 0:
                        return None, 400
                    if cl > runtime.config.max_body_bytes:
                        return None, 413
                    return (self.rfile.read(cl) if cl > 0 else b""), 200
                # Handle chunked or EOF-delimited body defensively with hard cap
                te = (self.headers.get("Transfer-Encoding") or "").lower()
                if "chunked" in te:
                    chunks = []
                    total = 0
                    while True:
                        size_line = self.rfile.readline(64)
                        if not size_line:
                            break
                        try:
                            chunk_len = int(size_line.strip().split(b";", 1)[0], 16)
                        except ValueError:
                            return None, 400
                        if chunk_len == 0:
                            self.rfile.readline(64)
                            break
                        total += chunk_len
                        if total > runtime.config.max_body_bytes:
                            return None, 413
                        chunks.append(self.rfile.read(chunk_len))
                        self.rfile.readline(4)
                    return b"".join(chunks), 200
                return b"", 200

            def _check_device_gate(self, query: dict[str, list[str]]) -> tuple[bool, str, str]:
                client_ip = normalize_ip(self.client_address[0] if self.client_address else "")
                if not is_ip_allowed(client_ip, runtime.config.allowed_device_ips):
                    msg = f"Blocked device request from unauthorized IP {client_ip} on {self.path.split('?', 1)[0]}"
                    _logger.warning("%s", msg)
                    runtime.storage.append_log("WARNING", msg)
                    self._send_text(403, "FORBIDDEN\n")
                    return False, client_ip, ""

                allowed_rate, _cnt = runtime.rate_limiter.allow(client_ip)
                if not allowed_rate:
                    msg = f"Rate limit exceeded for IP {client_ip}"
                    _logger.warning("%s", msg)
                    runtime.storage.append_log("WARNING", msg)
                    self._send_text(429, "TOO MANY REQUESTS\n")
                    return False, client_ip, ""

                serial = ""
                for key in ("SN", "sn"):
                    if query.get(key):
                        serial = query[key][0].strip()
                        break
                if not is_serial_allowed(serial, runtime.config.allowed_device_serials):
                    msg = f"Blocked request with unauthorized serial '{redact_text(serial)}' from IP {client_ip}"
                    _logger.warning("%s", msg)
                    runtime.storage.append_log("WARNING", msg)
                    self._send_text(403, "FORBIDDEN DEVICE\n")
                    return False, client_ip, ""

                expected_tok = runtime.secret_store.current().device_auth_token
                if expected_tok:
                    provided = (
                        self.headers.get("X-Device-Token")
                        or self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
                        or (query.get("token", [""])[0]).strip()
                    )
                    if not provided or not hmac.compare_digest(provided, expected_tok):
                        msg = f"Blocked device SN={serial} from {client_ip}: invalid device auth token"
                        _logger.warning("%s", msg)
                        runtime.storage.append_log("WARNING", msg)
                        self._send_text(401, "UNAUTHORIZED\n")
                        return False, client_ip, ""

                return True, client_ip, serial

            def do_GET(self):  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path.rstrip("/") or "/"
                query = parse_qs(parts.query, keep_blank_values=True)
                ok, client_ip, serial = self._check_device_gate(query)
                if not ok:
                    return
                ua = (self.headers.get("User-Agent") or "").strip()
                device_id = runtime.config.device_id_for_serial(serial)

                if path == "/iclock/cdata":
                    runtime.storage.record_device_contact(
                        device_serial=serial,
                        device_id=device_id,
                        client_ip=client_ip,
                        user_agent=ua,
                        kind="handshake",
                    )
                    stamp = runtime.storage.get_device_stamp(serial)
                    resp = build_handshake_response(
                        serial,
                        attlog_stamp=stamp,
                        tz_offset_hours=runtime.config.tz_offset_hours,
                        delay_sec=runtime.config.adms_delay_sec,
                        error_delay_sec=runtime.config.adms_error_delay_sec,
                        trans_interval_min=runtime.config.adms_trans_interval_min,
                    )
                    runtime.storage.append_log(
                        "INFO",
                        f"ADMS handshake SN={serial} IP={client_ip} UA={ua or 'unknown'} stamp={stamp}",
                    )
                    self._send_text(200, resp)
                    return

                if path == "/iclock/getrequest":
                    runtime.storage.record_device_contact(
                        device_serial=serial,
                        device_id=device_id,
                        client_ip=client_ip,
                        user_agent=ua,
                        kind="getrequest",
                    )
                    self._send_text(200, "OK")
                    return

                self._send_text(404, "NOT FOUND\n")

            def do_POST(self):  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path.rstrip("/") or "/"
                query = parse_qs(parts.query, keep_blank_values=True)
                ok, client_ip, serial = self._check_device_gate(query)
                if not ok:
                    return
                body_bytes, read_status = self._read_bounded_body()
                if read_status != 200 or body_bytes is None:
                    runtime.storage.append_log("WARNING", f"Rejected POST {path} SN={serial}: status={read_status}")
                    self._send_text(read_status, "PAYLOAD REJECTED\n")
                    return

                ua = (self.headers.get("User-Agent") or "").strip()
                device_id = runtime.config.device_id_for_serial(serial)

                if path == "/iclock/devicecmd":
                    runtime.storage.record_device_contact(
                        device_serial=serial,
                        device_id=device_id,
                        client_ip=client_ip,
                        user_agent=ua,
                        kind="devicecmd",
                    )
                    self._send_text(200, "OK")
                    return

                if path == "/iclock/cdata":
                    table = ((query.get("table") or query.get("TABLE") or [""])[0]).strip().upper()
                    stamp = ((query.get("Stamp") or query.get("stamp") or [""])[0]).strip()
                    if table and table != "ATTLOG":
                        # Safely acknowledge non-attendance / biometric tables WITHOUT persisting biometric/photo data.
                        runtime.storage.record_device_contact(
                            device_serial=serial,
                            device_id=device_id,
                            client_ip=client_ip,
                            user_agent=ua,
                            kind="ignored_table",
                        )
                        if table in NON_BIOMETRIC_IGNORED_TABLES:
                            runtime.storage.append_log("INFO", f"Ignored non-attendance table={table} SN={serial} (not stored)")
                        self._send_text(200, "OK")
                        return

                    if runtime.storage.is_intake_paused():
                        runtime.storage.append_log("WARNING", f"Intake paused: returned 503 to SN={serial} so device buffers logs")
                        self._send_text(503, "PAUSED\n")
                        return

                    body_text = body_bytes.decode("utf-8", errors="replace")
                    events, parse_errors = parse_attlog_body(
                        body_text,
                        device_id=device_id,
                        device_serial=serial,
                        tz_name=runtime.config.device_timezone,
                    )
                    if parse_errors:
                        runtime.storage.append_log(
                            "WARNING",
                            f"ATTLOG parse skipped {len(parse_errors)} invalid line(s) SN={serial}: {parse_errors[0]['error']}",
                        )
                    stats = runtime.storage.enqueue_events(events)
                    if stats["overflow"] > 0:
                        runtime.storage.append_log(
                            "ERROR",
                            f"Queue capacity reached ({stats['pending']}/{runtime.config.max_queue_pending}); returning 503 to SN={serial}",
                        )
                        self._send_text(503, "QUEUE FULL\n")
                        return
                    if stats["pending"] >= runtime.config.queue_warn_threshold:
                        runtime.storage.append_log(
                            "WARNING",
                            f"Gateway queue growing: pending={stats['pending']} (warn={runtime.config.queue_warn_threshold})",
                        )
                    runtime.storage.record_device_contact(
                        device_serial=serial,
                        device_id=device_id,
                        client_ip=client_ip,
                        user_agent=ua,
                        kind="attlog",
                        attlog_stamp=stamp or None,
                        events_count=stats["created"],
                    )
                    if stats["created"] > 0:
                        runtime.forwarder.wake()
                        runtime.storage.append_log(
                            "INFO",
                            f"Queued ATTLOG SN={serial} created={stats['created']} dup={stats['duplicate']} err={len(parse_errors)} stamp={stamp or '-'}",
                        )
                    elif stats["duplicate"] > 0:
                        runtime.storage.append_log(
                            "INFO",
                            f"Duplicate ATTLOG ACKed SN={serial} dup={stats['duplicate']}",
                        )
                    ack_count = stats["created"] + stats["duplicate"]
                    self._send_text(200, f"OK: {ack_count}" if ack_count > 0 else "OK")
                    return

                self._send_text(404, "NOT FOUND\n")

        return DeviceRequestHandler

    def _make_admin_handler(self):
        runtime = self

        class AdminRequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002
                _logger.debug("admin_http %s", redact_text(format % args))

            def _send_json(self, status: int, data: dict) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self) -> tuple[bytes | None, int]:
                cl_raw = self.headers.get("Content-Length")
                if not cl_raw:
                    return b"", 200
                try:
                    cl = int(cl_raw.strip())
                except ValueError:
                    return None, 400
                if cl < 0 or cl > runtime.config.max_body_bytes:
                    return None, 413
                return (self.rfile.read(cl) if cl > 0 else b""), 200

            def _verify_admin_auth(self, raw_body: bytes) -> bool:
                valid = runtime.secret_store.current().valid_admin_secrets()
                if not valid:
                    self._send_json(503, {"ok": False, "error": "gateway_secret_not_configured"})
                    return False
                # Support signed HMAC headers OR exact X-TP-Gateway-Token match over private Docker net
                sig = (self.headers.get("X-TP-Signature") or "").strip()
                if sig:
                    ok, reason = verify_signed_request(
                        valid,
                        self.headers.get("X-TP-Timestamp", ""),
                        self.headers.get("X-TP-Nonce", ""),
                        sig,
                        raw_body,
                    )
                    if ok:
                        return True
                    self._send_json(401, {"ok": False, "error": reason})
                    return False
                tok = (self.headers.get("X-TP-Gateway-Token") or "").strip()
                if tok and any(hmac.compare_digest(tok, candidate) for candidate in valid):
                    return True
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return False

            def do_GET(self):  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path.rstrip("/") or "/"
                query = parse_qs(parts.query)

                if path == "/health":
                    snap = runtime.storage.get_status_snapshot(device_offline_after_sec=runtime.config.device_offline_after_sec)
                    self._send_json(200, {
                        "ok": True,
                        "service": "tp-device-gateway",
                        "gateway_id": runtime.config.gateway_id,
                        "status": snap["status"],
                        "intake_paused": snap["intake_paused"],
                        "queue_depth": snap["queue_depth"],
                        "uptime_sec": int(time.monotonic() - runtime.started_at),
                    })
                    return

                if not self._verify_admin_auth(b""):
                    return

                if path == "/internal/status":
                    snap = runtime.storage.get_status_snapshot(device_offline_after_sec=runtime.config.device_offline_after_sec)
                    self._send_json(200, {
                        "ok": True,
                        "gateway_id": runtime.config.gateway_id,
                        "device_port": runtime.config.device_port,
                        "allowed_device_ips": list(runtime.config.allowed_device_ips),
                        "allowed_device_serials": list(runtime.config.allowed_device_serials),
                        "uptime_sec": int(time.monotonic() - runtime.started_at),
                        "snapshot": snap,
                    })
                    return

                if path == "/internal/logs":
                    lim_raw = (query.get("limit") or ["100"])[0]
                    try:
                        lim = int(lim_raw)
                    except ValueError:
                        lim = 100
                    self._send_json(200, {
                        "ok": True,
                        "gateway_id": runtime.config.gateway_id,
                        "logs": runtime.storage.get_recent_logs(limit=lim),
                    })
                    return

                self._send_json(404, {"ok": False, "error": "not_found"})

            def do_POST(self):  # noqa: N802
                parts = urlsplit(self.path)
                path = parts.path.rstrip("/") or "/"
                raw_body, read_status = self._read_body()
                if read_status != 200 or raw_body is None:
                    self._send_json(read_status, {"ok": False, "error": "invalid_payload"})
                    return
                if not self._verify_admin_auth(raw_body):
                    return

                if path == "/internal/flush":
                    res = runtime.forwarder.flush_now()
                    runtime.storage.append_log("INFO", f"Manual queue flush triggered: {res}")
                    self._send_json(200, {"ok": True, "result": res})
                    return

                if path == "/internal/intake":
                    try:
                        body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    except ValueError:
                        self._send_json(400, {"ok": False, "error": "invalid_json"})
                        return
                    if "paused" not in body:
                        self._send_json(400, {"ok": False, "error": "missing_paused_flag"})
                        return
                    paused = runtime.storage.set_intake_paused(bool(body["paused"]))
                    runtime.storage.append_log("INFO", f"Admin updated device intake: paused={paused}")
                    self._send_json(200, {"ok": True, "intake_paused": paused})
                    return

                self._send_json(404, {"ok": False, "error": "not_found"})

        return AdminRequestHandler

    def start(self, *, start_forwarder: bool = True) -> None:
        self.device_server = _TimeoutThreadingHTTPServer(
            (self.config.device_bind_host, self.config.device_port),
            self._make_device_handler(),
            socket_timeout=self.config.socket_timeout_sec,
        )
        self.admin_server = _TimeoutThreadingHTTPServer(
            (self.config.admin_bind_host, self.config.admin_port),
            self._make_admin_handler(),
            socket_timeout=self.config.socket_timeout_sec,
        )
        self._device_thread = threading.Thread(target=self.device_server.serve_forever, name="tp-gw-device", daemon=True)
        self._admin_thread = threading.Thread(target=self.admin_server.serve_forever, name="tp-gw-admin", daemon=True)
        self._device_thread.start()
        self._admin_thread.start()
        if start_forwarder:
            self.forwarder.start()
        self.storage.append_log(
            "INFO",
            f"Gateway started: id={self.config.gateway_id} device_port={self.device_server.server_port} admin_port={self.admin_server.server_port}",
        )

    def stop(self) -> None:
        self.forwarder.stop()
        if self.device_server:
            self.device_server.shutdown()
            self.device_server.server_close()
        if self.admin_server:
            self.admin_server.shutdown()
            self.admin_server.server_close()
        self.storage.close()
