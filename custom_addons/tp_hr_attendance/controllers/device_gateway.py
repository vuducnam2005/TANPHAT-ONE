"""Internal HTTP endpoints receiving signed events & heartbeats from tp-device-gateway.

Security defense-in-depth:
1. Never intended for Cloudflare/public Internet: immediately rejects any request
   with CF-Connecting-IP / CF-Ray headers or non-private client IP.
2. Enforces bounded body size (512 KiB).
3. Verifies HMAC-SHA256 signature with ±300s timestamp window and hot-reloaded
   active/previous secret rotation from server-side secrets file.
"""
import json
import logging

from odoo import http
from odoo.http import request

from odoo.addons.tp_hr_attendance.models.device_gateway import (
    MAX_INGEST_BODY_BYTES,
    is_internal_gateway_request,
    verify_gateway_hmac,
)

_logger = logging.getLogger(__name__)


def _json_response(payload, status=200):
    return request.make_response(
        json.dumps(payload, ensure_ascii=False),
        headers=[("Content-Type", "application/json; charset=utf-8")],
        status=status,
    )


def _read_and_verify():
    httpreq = request.httprequest
    ok_net, net_reason = is_internal_gateway_request(httpreq)
    if not ok_net:
        _logger.warning("Rejected non-internal device-gateway request: %s", net_reason)
        return None, _json_response({"ok": False, "error": "forbidden"}, status=403)

    cl = httpreq.content_length
    if cl is not None and cl > MAX_INGEST_BODY_BYTES:
        return None, _json_response({"ok": False, "error": "payload_too_large"}, status=413)

    raw_body = httpreq.get_data(cache=False, as_text=False) or b""
    if len(raw_body) > MAX_INGEST_BODY_BYTES:
        return None, _json_response({"ok": False, "error": "payload_too_large"}, status=413)

    ok_sig, sig_reason = verify_gateway_hmac(
        request.env,
        timestamp=httpreq.headers.get("X-TP-Timestamp", ""),
        nonce=httpreq.headers.get("X-TP-Nonce", ""),
        signature=httpreq.headers.get("X-TP-Signature", ""),
        raw_body=raw_body,
    )
    if not ok_sig:
        _logger.warning("Rejected unsigned/invalid device-gateway request: %s", sig_reason)
        return None, _json_response({"ok": False, "error": sig_reason}, status=401)

    try:
        data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except (UnicodeDecodeError, ValueError):
        return None, _json_response({"ok": False, "error": "invalid_json"}, status=400)
    if not isinstance(data, dict):
        return None, _json_response({"ok": False, "error": "invalid_payload"}, status=400)
    return data, None


class DeviceGatewayController(http.Controller):
    @http.route(
        "/tp/internal/device-gateway/ingest",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def ingest_events(self):
        payload, err_resp = _read_and_verify()
        if err_resp is not None:
            return err_resp
        try:
            result = request.env["tp.hr.attendance.source"].sudo().tp_ingest_gateway_payload(payload)
            return _json_response(result, status=200)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Device gateway ingest failed")
            return _json_response({"ok": False, "error": type(exc).__name__}, status=500)

    @http.route(
        "/tp/internal/device-gateway/heartbeat",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def heartbeat(self):
        payload, err_resp = _read_and_verify()
        if err_resp is not None:
            return err_resp
        try:
            result = request.env["tp.hr.attendance.source"].sudo().tp_receive_gateway_heartbeat(payload)
            return _json_response(result, status=200)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Device gateway heartbeat failed")
            return _json_response({"ok": False, "error": type(exc).__name__}, status=500)
