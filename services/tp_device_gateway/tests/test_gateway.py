"""Comprehensive unit & integration tests for tp-device-gateway."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from services.tp_device_gateway.adms import build_handshake_response, parse_attlog_body
from services.tp_device_gateway.config import GatewayConfig, GatewaySecrets, SecretStore
from services.tp_device_gateway.security import build_signed_headers, redact_text, verify_signed_request
from services.tp_device_gateway.server import DeviceGatewayRuntime
from services.tp_device_gateway.simulator import SenseFaceSimulator, format_attlog_row


class _MockOdooServer:
    """In-process mock Odoo receiver verifying HMAC signatures and simulating outages."""

    def __init__(self, valid_secrets: list[str]):
        self.valid_secrets = list(valid_secrets)
        self.fail_mode = False
        self.received_events: list[dict] = []
        self.heartbeats: list[dict] = []
        self.auth_failures = 0
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self._server.server_port
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def _handler(self):
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                pass

            def do_POST(self):  # noqa: N802
                cl = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(cl) if cl > 0 else b""
                ok, reason = verify_signed_request(
                    mock.valid_secrets,
                    self.headers.get("X-TP-Timestamp", ""),
                    self.headers.get("X-TP-Nonce", ""),
                    self.headers.get("X-TP-Signature", ""),
                    raw,
                )
                if not ok:
                    with mock._lock:
                        mock.auth_failures += 1
                    self._reply(401, {"ok": False, "error": reason})
                    return
                if mock.fail_mode:
                    self._reply(503, {"ok": False, "error": "odoo_temporarily_unavailable"})
                    return
                body = json.loads(raw.decode("utf-8"))
                if self.path.endswith("/ingest"):
                    results = []
                    with mock._lock:
                        for ev in body.get("events", []):
                            mock.received_events.append(ev)
                            results.append({
                                "dedupe_key": ev["dedupe_key"],
                                "ack": True,
                                "processing_state": "applied",
                            })
                    self._reply(200, {"ok": True, "results": results})
                    return
                if self.path.endswith("/heartbeat"):
                    with mock._lock:
                        mock.heartbeats.append(body)
                    self._reply(200, {"ok": True})
                    return
                self._reply(404, {"ok": False, "error": "not_found"})

            def _reply(self, status: int, data: dict):
                raw = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        return Handler

    def close(self):
        self._server.shutdown()
        self._server.server_close()


class TestAdmsParserAndSecurity(unittest.TestCase):
    def test_parse_senseface_attlog_and_3_tier_dedupe(self):
        now = datetime(2026, 12, 18, 8, 0, 0, tzinfo=UTC)
        body = "\n".join([
            format_attlog_row("60", "2026-12-18 08:30:12", status="0", verify="15"),
            format_attlog_row("60", "2026-12-18 17:15:44", status="1", verify="15", tx_id="TX-9001"),
            format_attlog_row("007", "2026-12-18 08:35:00", status="99", verify="4"),
            "60\tnot-a-date\t0\t15",
            "\t2026-12-18 08:40:00\t0\t15",
            "60\t2026-12-18 08:41:00\t0\t15\tBIOPHOTO=AAAA",
        ])
        events, errors = parse_attlog_body(
            body,
            device_id="senseface-7b-vp",
            device_serial="8116244400150",
            now_utc=now,
        )
        self.assertEqual(len(events), 3)
        self.assertEqual(len(errors), 3)
        self.assertEqual(events[0].employee_code, "60")
        self.assertEqual(events[0].event_type, "check_in")
        self.assertEqual(events[0].verify_mode, "face")
        self.assertEqual(events[0].work_date, "2026-12-18")
        self.assertEqual(events[0].event_time_device_utc, "2026-12-18T01:30:12Z")
        self.assertEqual(events[1].event_type, "check_out")
        self.assertEqual(events[1].transaction_id, "TX-9001")
        # Leading zeros preserved, unrecognized punch state -> unknown (never guessed!)
        self.assertEqual(events[2].employee_code, "007")
        self.assertEqual(events[2].event_type, "unknown")

    def test_handshake_disables_photos_and_enables_realtime(self):
        resp = build_handshake_response("8116244400150", attlog_stamp="12345")
        self.assertIn("GET OPTION FROM: 8116244400150", resp)
        self.assertIn("ATTLOGStamp=12345", resp)
        self.assertIn("ATTPHOTOStamp=None", resp)
        self.assertIn("TransFlag=TransData AttLog", resp)
        self.assertIn("Realtime=1", resp)

    def test_log_redaction_strips_secrets(self):
        raw = "Authorization: Bearer super_secret_tok password=my_pwd X-TP-Signature=deadbeef token=abc123"
        clean = redact_text(raw)
        self.assertNotIn("super_secret_tok", clean)
        self.assertNotIn("my_pwd", clean)
        self.assertNotIn("deadbeef", clean)
        self.assertNotIn("abc123", clean)


class TestGatewayEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "queue.db")
        self.secrets_path = os.path.join(self.tmpdir.name, "secrets.json")
        self._write_secrets("secret-v1", "", "admin-tok-v1")
        self.mock_odoo = _MockOdooServer(["secret-v1"])
        self.config = GatewayConfig(
            gateway_id="gw-test",
            device_bind_host="127.0.0.1",
            device_port=0,
            admin_bind_host="127.0.0.1",
            admin_port=0,
            allowed_device_ips=("127.0.0.1",),
            allowed_device_serials=("8116244400150",),
            odoo_base_url=f"http://127.0.0.1:{self.mock_odoo.port}",
            queue_db_path=self.db_path,
            secrets_file=self.secrets_path,
            rate_limit_max=60,
            rate_limit_window_sec=60,
            max_body_bytes=4096,
            heartbeat_interval_sec=30.0,
        )
        self.runtime = DeviceGatewayRuntime(self.config)
        self.runtime.start(start_forwarder=True)
        self.dev_url = f"http://127.0.0.1:{self.runtime.device_server.server_port}"
        self.adm_url = f"http://127.0.0.1:{self.runtime.admin_server.server_port}"
        self.sim = SenseFaceSimulator(self.dev_url, serial="8116244400150")

    def tearDown(self):
        self.runtime.stop()
        self.mock_odoo.close()
        self.tmpdir.cleanup()

    def _write_secrets(self, active: str, previous: str, admin_tok: str):
        with open(self.secrets_path, "w", encoding="utf-8") as fh:
            json.dump({
                "active_secret": active,
                "previous_secret": previous,
                "admin_token": admin_tok,
            }, fh)
        # Ensure mtime advances even within same second on fast filesystems
        now = time.time() + 2
        os.utime(self.secrets_path, (now, now))

    def _admin_req(self, method: str, path: str, body: dict | None = None, token: str = "admin-tok-v1") -> tuple[int, dict]:
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        headers = {}
        if token:
            headers["X-TP-Gateway-Token"] = token
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.adm_url}{path}", data=(raw if method == "POST" else None), headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return int(exc.code), json.loads(exc.read().decode("utf-8"))

    def _wait_for_delivered(self, expected_count: int, timeout: float = 5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if len(self.mock_odoo.received_events) >= expected_count:
                return
            time.sleep(0.05)

    def test_handshake_heartbeat_push_dedupe_and_biometric_ignored(self):
        st, body = self.sim.handshake()
        self.assertEqual(st, 200)
        self.assertIn("GET OPTION FROM: 8116244400150", body)

        st, body = self.sim.heartbeat()
        self.assertEqual(st, 200)
        self.assertEqual(body, "OK")

        # Biometric table is ACKed without queuing
        st, body = self.sim.push_raw_table("ATTPHOTO", "PIN=60\tPhoto=BASE64DATA")
        self.assertEqual(st, 200)
        self.assertEqual(body, "OK")

        row = format_attlog_row("60", "2026-12-18 08:30:10", status="0", verify="15")
        st, body = self.sim.push_attlog([row], stamp="1766000010")
        self.assertEqual(st, 200)
        self.assertEqual(body, "OK: 1")
        self._wait_for_delivered(1)
        self.assertEqual(len(self.mock_odoo.received_events), 1)
        self.assertEqual(self.mock_odoo.received_events[0]["employee_code"], "60")

        # Duplicate resend returns valid ACK and does NOT forward a second copy
        st, body = self.sim.push_attlog([row], stamp="1766000010")
        self.assertEqual(st, 200)
        self.assertEqual(body, "OK: 1")
        time.sleep(0.3)
        self.assertEqual(len(self.mock_odoo.received_events), 1)

        # Persisted stamp is reflected in next handshake
        st, hs = self.sim.handshake()
        self.assertEqual(st, 200)
        self.assertIn("ATTLOGStamp=1766000010", hs)

    def test_security_gates_serial_oversize_admin_auth_and_device_port_isolation(self):
        bad_sim = SenseFaceSimulator(self.dev_url, serial="FAKE-SN-999")
        st, _ = bad_sim.heartbeat()
        self.assertEqual(st, 403)

        # Oversize payload (>4096 bytes) rejected with 413
        big_row = "60\t2026-12-18 08:31:00\t0\t15\t" + ("X" * 5000)
        st, _ = self.sim.push_attlog([big_row])
        self.assertEqual(st, 413)

        # Admin endpoints NOT exposed on device port 8091
        try:
            urllib.request.urlopen(f"{self.dev_url}/internal/status?SN=8116244400150", timeout=3)
            self.fail("Expected 404 on device port")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)

        # Unauthenticated admin call rejected with 401
        st, _ = self._admin_req("GET", "/internal/status", token="")
        self.assertEqual(st, 401)

        # Health works cleanly on admin port
        st, health = self._admin_req("GET", "/health", token="")
        self.assertEqual(st, 200)
        self.assertTrue(health["ok"])

    def test_odoo_outage_durable_queue_and_recovery_flush(self):
        self.mock_odoo.fail_mode = True
        r1 = format_attlog_row("60", "2026-12-18 08:31:00", status="0", verify="15")
        r2 = format_attlog_row("37", "2026-12-18 08:32:00", status="0", verify="15")
        st, body = self.sim.push_attlog([r1, r2], stamp="1766000020")
        self.assertEqual(st, 200)
        self.assertEqual(body, "OK: 2")
        time.sleep(0.4)
        self.assertEqual(len(self.mock_odoo.received_events), 0)

        # Queue persists 2 undelivered events
        st, status = self._admin_req("GET", "/internal/status")
        self.assertEqual(st, 200)
        self.assertEqual(status["snapshot"]["queue_depth"], 2)

        # Odoo recovers -> manual flush or automatic retry delivers both with 0 loss
        self.mock_odoo.fail_mode = False
        st, flush_res = self._admin_req("POST", "/internal/flush", body={})
        self.assertEqual(st, 200)
        self.assertEqual(flush_res["result"]["delivered"], 2)
        self.assertEqual(len(self.mock_odoo.received_events), 2)

        st, status_after = self._admin_req("GET", "/internal/status")
        self.assertEqual(status_after["snapshot"]["queue_depth"], 0)
        self.assertEqual(status_after["snapshot"]["delivered_total"], 2)

    def test_pause_intake_returns_503_and_secret_rotation_works_without_restart(self):
        st, resp = self._admin_req("POST", "/internal/intake", body={"paused": True})
        self.assertEqual(st, 200)
        self.assertTrue(resp["intake_paused"])

        row = format_attlog_row("60", "2026-12-18 09:00:00", status="0", verify="15")
        st, _ = self.sim.push_attlog([row])
        self.assertEqual(st, 503)

        st, resp = self._admin_req("POST", "/internal/intake", body={"paused": False})
        self.assertEqual(st, 200)
        self.assertFalse(resp["intake_paused"])

        # Rotate secret in JSON file without restarting gateway
        self.mock_odoo.valid_secrets = ["secret-v2", "secret-v1"]
        self._write_secrets("secret-v2", "secret-v1", "admin-tok-v2")
        st, _ = self.sim.push_attlog([row], stamp="1766000030")
        self.assertEqual(st, 200)
        self._wait_for_delivered(1)
        self.assertEqual(len(self.mock_odoo.received_events), 1)
        self.assertEqual(self.mock_odoo.auth_failures, 0)

        # Logs endpoint works with new rotated admin token and never exposes secrets
        st, logs_resp = self._admin_req("GET", "/internal/logs?limit=50", token="admin-tok-v2")
        self.assertEqual(st, 200)
        dump = json.dumps(logs_resp)
        self.assertNotIn("secret-v1", dump)
        self.assertNotIn("secret-v2", dump)
        self.assertNotIn("admin-tok", dump)

    def test_signed_admin_hmac_request(self):
        raw = json.dumps({}).encode("utf-8")
        headers = build_signed_headers("odoo-admin", "secret-v1", raw)
        req = urllib.request.Request(f"{self.adm_url}/internal/flush", data=raw, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_disallowed_ip_blocked_403_and_rate_limit_429(self):
        # Start a second gateway allowing ONLY 192.168.1.74 -> 127.0.0.1 must get 403!
        tmpdir2 = tempfile.TemporaryDirectory()
        try:
            cfg_ip = GatewayConfig(
                gateway_id="gw-ip-test",
                device_bind_host="127.0.0.1",
                device_port=0,
                admin_bind_host="127.0.0.1",
                admin_port=0,
                allowed_device_ips=("192.168.1.74",),
                allowed_device_serials=("8116244400150",),
                odoo_base_url=f"http://127.0.0.1:{self.mock_odoo.port}",
                queue_db_path=os.path.join(tmpdir2.name, "q1.db"),
                secrets_file=self.secrets_path,
                rate_limit_max=60,
                rate_limit_window_sec=60,
            )
            rt_ip = DeviceGatewayRuntime(cfg_ip)
            rt_ip.start(start_forwarder=False)
            try:
                sim_blocked = SenseFaceSimulator(f"http://127.0.0.1:{rt_ip.device_server.server_port}", serial="8116244400150")
                st, _ = sim_blocked.heartbeat()
                self.assertEqual(st, 403)
            finally:
                rt_ip.stop()

            # Start a gateway with rate_limit_max=2 -> 3rd request must get 429!
            cfg_rl = GatewayConfig(
                gateway_id="gw-rl-test",
                device_bind_host="127.0.0.1",
                device_port=0,
                admin_bind_host="127.0.0.1",
                admin_port=0,
                allowed_device_ips=("127.0.0.1",),
                allowed_device_serials=("8116244400150",),
                odoo_base_url=f"http://127.0.0.1:{self.mock_odoo.port}",
                queue_db_path=os.path.join(tmpdir2.name, "q2.db"),
                secrets_file=self.secrets_path,
                rate_limit_max=2,
                rate_limit_window_sec=60,
            )
            rt_rl = DeviceGatewayRuntime(cfg_rl)
            rt_rl.start(start_forwarder=False)
            try:
                sim_rl = SenseFaceSimulator(f"http://127.0.0.1:{rt_rl.device_server.server_port}", serial="8116244400150")
                self.assertEqual(sim_rl.heartbeat()[0], 200)
                self.assertEqual(sim_rl.heartbeat()[0], 200)
                self.assertEqual(sim_rl.heartbeat()[0], 429)
            finally:
                rt_rl.stop()
        finally:
            tmpdir2.cleanup()


if __name__ == "__main__":
    unittest.main()
