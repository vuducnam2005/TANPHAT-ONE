"""HTTP endpoints for tp-device-gateway callbacks & authenticated protected face photo viewing.

Security defense-in-depth:
1. Internal gateway callbacks (`/tp/internal/device-gateway/*`) are NEVER reachable from
   Cloudflare/public Internet: reject CF-Connecting-IP / CF-Ray or non-private client IP (403),
   enforce bounded payload (512 KiB), and verify HMAC-SHA256 with ±300s timestamp window.
2. Protected face photo preview (`/tp/attendance/face/photo/<id>`) requires authenticated Odoo
   session + 3-tier Face Admin RBAC + DEC-062/076 target protection, and responds with
   `Cache-Control: no-store, private` so biometric portraits NEVER land in public caches.
"""
import base64
import json
import logging

from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

from odoo.addons.tp_hr_attendance.models.attendance_common import (
    require_face_admin,
    require_face_target_access,
)
from odoo.addons.tp_hr_attendance.models.face_data import _blob_to_bytes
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

    @http.route(
        "/tp/internal/device-gateway/command-result",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def command_result(self):
        payload, err_resp = _read_and_verify()
        if err_resp is not None:
            return err_resp
        try:
            result = request.env["tp.hr.attendance.face.profile"].sudo().tp_receive_gateway_command_results(payload)
            return _json_response(result, status=200)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Device gateway command-result failed")
            return _json_response({"ok": False, "error": type(exc).__name__}, status=500)

    @http.route(
        "/tp/internal/device-gateway/device-data",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def device_data(self):
        payload, err_resp = _read_and_verify()
        if err_resp is not None:
            return err_resp
        try:
            result = request.env["tp.hr.attendance.face.profile"].sudo().tp_receive_gateway_device_data(payload)
            return _json_response(result, status=200)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("Device gateway device-data failed")
            return _json_response({"ok": False, "error": type(exc).__name__}, status=500)

    @http.route(
        "/tp/attendance/face/photo/<int:profile_id>",
        type="http",
        auth="user",
        methods=["GET"],
    )
    def protected_face_photo(self, profile_id, **kwargs):
        """Serve protected registration portrait ONLY to authorized 3-tier admins with target access."""
        try:
            require_face_admin(request.env, request.env.company)
            prof = request.env["tp.hr.attendance.face.profile"].sudo().browse(int(profile_id)).exists()
            if not prof or prof.company_id not in request.env.companies:
                return request.make_response(b"Not Found", status=404)
            if prof.employee_id and not prof.is_employee_deleted:
                require_face_target_access(request.env, prof.employee_id, allow_self=True)
            Blob = request.env["tp.hr.attendance.face.blob"].sudo()
            want_slot = str(request.params.get("slot") or "current").strip().lower()
            blob = False
            if want_slot == "active" and prof.sync_state != "confirmed":
                blob = Blob.search([("profile_id", "=", prof.id), ("slot", "=", "rollback")], limit=1)
            if not blob:
                blob = Blob.search([("profile_id", "=", prof.id), ("slot", "=", "current")], limit=1)
            if not blob or not blob.image_b64:
                return request.make_response(b"Not Found", status=404)
            raw = _blob_to_bytes(blob.image_b64)
            return request.make_response(
                raw,
                headers=[
                    ("Content-Type", blob.mime_type or "image/jpeg"),
                    ("Content-Length", str(len(raw))),
                    ("Cache-Control", "no-store, no-cache, must-revalidate, private"),
                    ("Pragma", "no-cache"),
                    ("X-Content-Type-Options", "nosniff"),
                ],
                status=200,
            )
        except AccessError:
            return request.make_response(b"Forbidden", status=403)
