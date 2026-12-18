"""Synchronization service and audit logs for ENTI attendance integration (ENTI-LIVE-001, ENTI-ATTENDANCE-002).

One backend job talks to ENTI; browsers never do. The cron keeps one authenticated client per database and
source in process memory (token and session cookies are never stored), reads the recent window every
``FULL_EVERY`` seconds and "today" every ``enti_fast_poll_seconds`` (default 15 s) during working hours, writes
only the employee-days whose ENTI values changed, projects them into the canonical day (approved correction >
locked period > ENTI > Excel) and wakes browsers through the bus only when something changed. A failed or
partial answer never deletes stored attendance.

Measured latency is "punch time reported by ENTI -> Odoo detected the change": it includes the machine -> ENTI
upload and the machine clock, which Odoo cannot separate.
"""
import hashlib
import json
import logging
import os
import time
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import config

from .attendance_common import DEFAULT_TZ, internal, local_today
from .enti_client import (
    DEFAULT_MAX_IMAGE_BYTES,
    EntiAuthError,
    EntiError,
    cached_client,
    drop_cached_client,
    extract_employee_image_field,
)
from .enti_day import _parse_time_str
from .enti_image import (
    PARAM_ALLOWED_IMAGE_HOSTS,
    PARAM_MAX_IMAGE_BYTES,
    PARAM_PREFER_MANUAL_IMAGE,
    _raw_image_bytes,
    check_enti_image_access,
    parse_image_value,
    redact_image_url,
    sanitize_employee_metadata,
    validate_and_normalize_image,
)
from odoo.addons.tp_hr_workspace.models.identity import image_kind

_logger = logging.getLogger(__name__)

ADVISORY_KEY_ENTI = 761129
SECRETS_FILE_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "..", ".local", "enti_secrets.json")
CRON_XMLID = "tp_hr_attendance.ir_cron_enti_attendance_sync"
PARAM_FAST_SECONDS = "tp_hr_attendance.enti_fast_poll_seconds"
PARAM_FAST_WINDOW = "tp_hr_attendance.enti_fast_poll_window"
DEFAULT_FAST_SECONDS = 5
MIN_FAST_SECONDS = 2
DEFAULT_FAST_WINDOW = 50
MAX_FAST_WINDOW = 100
FAST_HOURS = (5, 22)            # local hours [from, to) polled every few seconds; otherwise once per cron minute
RECENT_DAYS = 5                 # the recent window re-read for late corrections and yesterday's out time
FULL_EVERY = 300                # seconds between two reads of the recent window
IMAGE_SYNC_EVERY = 1800         # seconds between automatic profile image sync passes inside the non-today cron window
CRON_IMAGE_BUDGET_SECONDS = 15.0
MANUAL_IMAGE_BUDGET_SECONDS = 60.0
HEARTBEAT_EVERY = 1800          # an unchanged successful window read is logged at most every 30 minutes
ERROR_LOG_EVERY = 900           # the same error is logged again at most every 15 minutes
LATENCY_HORIZON = 6 * 3600      # older punches are backfill, not live latency
BUS_TYPE = "tp_hr_attendance/updated"
DAY_KEYS = ("caLV", "vaoDau", "raCuoi", "diMuon", "veSom", "lamChinh", "lamThem", "congLam", "kyHieu",
            "dayOfWeek", "thuTrongTuan")
# (dbname, source id) -> pacing and counters of this process; restarting Odoo simply starts with a full read.
_PACE = {}


class EntiNotConfigured(EntiError):
    """No ENTI account is configured on the server."""


def _digest(day_obj):
    payload = {key: day_obj.get(key) for key in DAY_KEYS}
    return hashlib.sha1(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _number(value, cast=float):
    try:
        return cast(float(value or 0))
    except (TypeError, ValueError):
        return cast(0)


def _same(old, new):
    if isinstance(old, float) or isinstance(new, float):
        return abs(float(old or 0) - float(new or 0)) < 1e-6
    return (old or False) == (new or False)


def _error_text(exc):
    if isinstance(exc, EntiError):
        return str(exc)
    return f"Lỗi xử lý dữ liệu máy chấm công ({type(exc).__name__}); giữ nguyên dữ liệu cũ."


def _enti_secrets_file_path():
    explicit = (os.environ.get("TP_ENTI_SECRETS_FILE") or "").strip()
    return explicit if explicit else SECRETS_FILE_PATH


def _is_enti_neutralized(env):
    """Return True when live ENTI sync is locked for DEV/REVIEW or neutralized databases."""
    if (os.environ.get("TP_ENV_MODE") or "").strip().lower() in ("dev", "review", "dev_review", "staging"):
        Param = env["ir.config_parameter"].sudo()
        if (Param.get_param("tp_hr_attendance.enti_allow_sandbox") or "").strip().lower() not in ("1", "true", "yes"):
            return True
    try:
        Param = env["ir.config_parameter"].sudo()
        if (Param.get_param("tp_hr_attendance.enti_neutralized") or "").strip().lower() in ("1", "true", "yes"):
            return True
        if not odoo_test_enabled() and (Param.get_param("database.is_neutralized") or "").strip().lower() in ("1", "true", "yes"):
            if (Param.get_param("tp_hr_attendance.enti_allow_sandbox") or "").strip().lower() not in ("1", "true", "yes"):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def odoo_test_enabled():
    return bool(config.get("test_enable"))


def _get_enti_credentials(env):
    """Retrieve credentials securely without exposing them in logs or to browser.

    Checks:
    1. .local/enti_secrets.json on disk (or TP_ENTI_SECRETS_FILE)
    2. Environment variables: ENTI_PHONE, ENTI_PASSWORD, ENTI_APP_KEY
    3. ir.config_parameter (system parameters)
    """
    if _is_enti_neutralized(env):
        return None, None, None
    phone, password, app_key = None, None, None

    # Check local secrets file
    try:
        norm_path = os.path.abspath(_enti_secrets_file_path())
        if os.path.isfile(norm_path):
            with open(norm_path, encoding="utf-8") as f:
                data = json.load(f)
                phone = (data.get("phone") or "").strip()
                password = (data.get("password") or "").strip()
                app_key = (data.get("app_key") or "").strip()
    except (OSError, ValueError, TypeError) as exc:
        _logger.warning("Could not read local ENTI secrets file: %s", exc)

    # Check environment variables
    if not phone or not password:
        phone = os.environ.get("ENTI_PHONE") or os.environ.get("TP_ENTI_PHONE") or phone
        password = os.environ.get("ENTI_PASSWORD") or os.environ.get("TP_ENTI_PASSWORD") or password
    if not app_key:
        app_key = (os.environ.get("ENTI_APP_KEY") or os.environ.get("TP_ENTI_APP_KEY") or "").strip() or None

    # Check ir.config_parameter fallback
    if not phone or not password or not app_key:
        Param = env["ir.config_parameter"].sudo()
        get_val = getattr(Param, "get_str", None) or getattr(Param, "get_param", None)
        if get_val:
            if not phone or not password:
                p_phone = get_val("tp_hr_attendance.enti_phone")
                p_pass = get_val("tp_hr_attendance.enti_password")
                phone = phone or (p_phone.strip() if p_phone else None)
                password = password or (p_pass.strip() if p_pass else None)
            if not app_key:
                p_app = get_val("tp_hr_attendance.enti_app_key")
                app_key = p_app.strip() if p_app else None

    return phone, password, app_key


def _save_enti_credentials(env, phone, password, app_key=None):
    """Update non-secret ENTI phone parameter first, then write local secrets file and purge DB secrets."""
    if _is_enti_neutralized(env):
        raise UserError(env._("Môi trường DEV/REVIEW đã khóa đồng bộ chấm công thật để bảo vệ dữ liệu chính thức."))
    Param = env["ir.config_parameter"].sudo()
    set_val = getattr(Param, "set_str", None) or getattr(Param, "set_param", None)
    if set_val:
        set_val("tp_hr_attendance.enti_phone", phone.strip())

    wrote_local = False
    effective_app_key = (app_key or "").strip()
    try:
        norm_path = os.path.abspath(_enti_secrets_file_path())
        if not effective_app_key and os.path.isfile(norm_path):
            try:
                with open(norm_path, encoding="utf-8") as prev_f:
                    effective_app_key = (json.load(prev_f).get("app_key") or "").strip()
            except (OSError, ValueError, TypeError):
                effective_app_key = ""
        os.makedirs(os.path.dirname(norm_path), exist_ok=True)
        data = {
            "phone": phone.strip(),
            "password": password.strip(),
            "app_key": effective_app_key,
            "updated_at": fields.Datetime.now().isoformat(),
        }
        with open(norm_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        wrote_local = True
    except (OSError, ValueError, TypeError) as exc:
        _logger.warning("Could not write to local ENTI secrets file: %s", exc)

    if set_val:
        if wrote_local:
            Param.search([
                ("key", "in", ["tp_hr_attendance.enti_password", "tp_hr_attendance.enti_app_key"]),
            ]).unlink()
        else:
            set_val("tp_hr_attendance.enti_password", password.strip())
            if effective_app_key:
                set_val("tp_hr_attendance.enti_app_key", effective_app_key)


class AttendanceSourceEnti(models.Model):
    _inherit = "tp.hr.attendance.source"

    # ------------------------------------------------------------------ locking / client
    def _lock_enti_sync(self):
        self.ensure_one()
        self.env.cr.execute("SELECT id FROM tp_nguon_cham_cong WHERE id=%s FOR UPDATE", [self.id])
        self.invalidate_recordset()
        self.env.cr.execute("SELECT pg_advisory_xact_lock(%s, %s)", [ADVISORY_KEY_ENTI, self.id])

    def _tp_try_lock_enti(self):
        """Non-blocking variant for the cron: skip this round when a manual sync holds the source."""
        self.ensure_one()
        self.env.cr.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [ADVISORY_KEY_ENTI, self.id])
        if not self.env.cr.fetchone()[0]:
            return False
        self.env.cr.execute("SELECT id FROM tp_nguon_cham_cong WHERE id=%s FOR UPDATE", [self.id])
        self.invalidate_recordset()
        return True

    def _tp_code_employees(self):
        """External key -> active employee, only from codes HR declared on this source (never by name)."""
        self.ensure_one()
        return {code.external_code: code.employee_id for code in self.sudo().code_ids if code.employee_id.active}

    def _tp_remap(self):
        """A newly declared code also attaches attendance days that arrived before anyone was identified."""
        super()._tp_remap()
        EntiDay = self.env["tp.hr.attendance.enti.day"].sudo()
        for source in self.filtered(lambda s: s.kind == "enti_api"):
            codes = source._tp_code_employees()
            waiting = EntiDay.search([
                ("source_id", "=", source.id), ("employee_id", "=", False), ("key_nv", "in", list(codes)),
            ])
            changed = EntiDay
            for key in set(waiting.mapped("key_nv")):
                changed |= EntiDay._tp_project_for_code(source, key, codes[key])
            if changed:
                source._tp_enti_notify(dates=set(changed.mapped("work_date")))

    def _tp_pace(self):
        return _PACE.setdefault((self.env.cr.dbname, self.id), {
            "poll": None, "window": None, "heartbeat": None, "error_log": None, "polls": 0, "fails": 0,
            "healthy": None, "image_sync": None,
        })

    def _tp_image_sync_due(self):
        pace = self._tp_pace()
        if pace.get("image_sync") is None:
            return True
        return (time.monotonic() - pace["image_sync"]) >= IMAGE_SYNC_EVERY

    def _tp_enti_entry(self):
        """Cached client entry for this source; a credential change starts a fresh client (fresh login)."""
        if _is_enti_neutralized(self.env):
            msg = "Đồng bộ chấm công thật đã bị vô hiệu hóa trên môi trường DEV/REVIEW."
            raise EntiNotConfigured(msg)
        phone, password, app_key = _get_enti_credentials(self.env)
        if not phone or not password:
            msg = "Chưa cấu hình tài khoản kết nối chấm công trên máy chủ (tệp bí mật, biến môi trường hoặc tham số hệ thống)."
            raise EntiNotConfigured(msg)
        key = (self.env.cr.dbname, self.id)
        fingerprint = hashlib.sha256("\x00".join((phone, password, app_key or "")).encode()).hexdigest()
        entry = cached_client(key)
        if entry.get("fingerprint") not in (None, fingerprint):
            drop_cached_client(key)
            entry = cached_client(key)
        entry["fingerprint"] = fingerprint
        return entry, phone, password, app_key

    def _tp_enti_ready(self, entry, phone, password, app_key):
        """Log in only when the cached client has no session; select the company application once."""
        client = entry["client"]
        if not client.access_token:
            client.login(phone, password)
            entry["app_key"] = None
        if not entry.get("app_key"):
            chosen = app_key
            if not chosen:
                app = client.find_app_for_company(self.company_id.name)
                if not app:
                    msg = (
                        "Không xác định được duy nhất ứng dụng công ty Tấn Phát trên tài khoản kết nối chấm công; "
                        "cần khai báo app_key trong Kết nối chấm công."
                    )
                    raise EntiError(msg)
                chosen = app.get("app_key") or app.get("key") or app.get("id")
            client.select_app(chosen)
            entry["app_key"] = chosen
        return client

    # ------------------------------------------------------------------ public entry points
    @api.model
    def _tp_ensure_enti_source(self):
        company = self.env.company
        source = self.search([("kind", "=", "enti_api"), ("company_id", "=", company.id)], limit=1)
        if not source:
            phone, password, _ = _get_enti_credentials(self.env)
            if phone and password:
                source = internal(self).create({
                    "name": "API máy chấm công",
                    "namespace": "enti-tanphat",
                    "kind": "enti_api",
                    "company_id": company.id,
                    "timezone": DEFAULT_TZ,
                    "state": "ready",
                    "live_enabled": True,
                })
            else:
                raise UserError(self.env._("Chưa cấu hình tài khoản kết nối chấm công. Vui lòng vào Kết nối chấm công trước."))
        return source

    def action_sync_enti_now(self, start_date=None, end_date=None):
        """Action for Admin / HR to trigger an immediate sync. Returns the result (``success`` False on error)."""
        self.ensure_one()
        check_enti_image_access(self.env, self.company_id)
        return self._tp_execute_sync(start_date=start_date, end_date=end_date)

    @api.model
    def action_sync_enti_quick(self):
        """Quick sync action invoked from UI button without needing recordset ID."""
        check_enti_image_access(self.env, self.env.company)
        source = self._tp_ensure_enti_source()
        return source.action_sync_enti_now()

    def action_sync_enti_images_now(self, *, only_failed=False, budget_seconds=MANUAL_IMAGE_BUDGET_SECONDS):
        """Action for Admin / HR Manager to synchronize employee profile photos from ENTI."""
        self.ensure_one()
        check_enti_image_access(self.env, self.company_id)
        return self._tp_run_enti_image_sync(
            only_failed=bool(only_failed),
            budget_seconds=budget_seconds,
            origin="manual",
            wait=True,
        )

    @api.model
    def action_sync_enti_images_quick(self):
        """Quick button action: synchronize all mapped employee profile photos from ENTI."""
        check_enti_image_access(self.env, self.env.company)
        source = self._tp_ensure_enti_source()
        return source.action_sync_enti_images_now(only_failed=False)

    @api.model
    def action_retry_failed_enti_images_quick(self):
        """Quick button action: retry failed employee profile photos from ENTI."""
        check_enti_image_access(self.env, self.env.company)
        source = self._tp_ensure_enti_source()
        return source.action_sync_enti_images_now(only_failed=True)

    @api.model
    def action_toggle_prefer_manual_image(self, enabled=None):
        """Toggle or set 'Ưu tiên ảnh thủ công' on the company máy chấm công source."""
        check_enti_image_access(self.env, self.env.company)
        source = self._tp_ensure_enti_source()
        new_val = (not source.prefer_manual_image) if enabled is None else bool(enabled)
        internal(source).write({"prefer_manual_image": new_val})
        return {"prefer_manual_image": new_val}

    def _tp_execute_sync(self, start_date=None, end_date=None):
        """Manual full sync of [start_date, end_date] (default: this month up to today)."""
        self.ensure_one()
        today = local_today(self.timezone or DEFAULT_TZ)
        end_date = min(end_date or today, today)
        start_date = start_date or date(end_date.year, end_date.month, 1)
        return self._tp_run_enti(start_date, end_date, scope="range", origin="manual", wait=True)

    @api.model
    def _tp_live_enti_sources(self):
        return self.search([
            ("kind", "=", "enti_api"),
            ("live_enabled", "=", True),
            ("state", "!=", "paused"),
        ])

    @api.model
    def _tp_fast_settings(self):
        """(seconds between "today" polls, seconds one cron run keeps polling); 0 disables fast polling."""
        Param = self.env["ir.config_parameter"].sudo()
        # Odoo 20 typed parameters; a missing or invalid value falls back to the default.
        interval = _number(Param.get_int(PARAM_FAST_SECONDS, DEFAULT_FAST_SECONDS), int)
        window = _number(Param.get_int(PARAM_FAST_WINDOW, DEFAULT_FAST_WINDOW), int)
        if interval <= 0:
            return 0, 0
        interval = max(interval, MIN_FAST_SECONDS)
        return interval, min(max(window, interval), MAX_FAST_WINDOW)

    def _tp_fast_hours(self):
        hour = fields.Datetime.context_timestamp(self.with_context(tz=self.timezone or DEFAULT_TZ), fields.Datetime.now()).hour
        return FAST_HOURS[0] <= hour < FAST_HOURS[1]

    def _tp_poll_wait(self, interval):
        """Seconds until this source may be read again: the poll interval, longer after failures (30/60/120 s)."""
        pace = self._tp_pace()
        if pace["poll"] is None:
            return 0.0
        gap = max(interval, min(15 * 2 ** pace["fails"], 120)) if pace["fails"] else interval
        return max(0.0, pace["poll"] + gap - time.monotonic())

    @api.model
    def _tp_cron_enti_sync(self):
        """Cron entry point. Inside the cron it keeps polling "today" every few seconds for about one minute,
        committing after every round, then re-arms itself so the next run starts right after the other jobs."""
        if _is_enti_neutralized(self.env):
            return
        in_cron = bool(self.env.context.get("cron_id"))
        interval, window = self._tp_fast_settings() if in_cron else (0, 0)
        deadline = time.monotonic() + window
        rounds = 0
        while True:
            sources = self._tp_live_enti_sources()
            if rounds:
                sources = sources.filtered(lambda s: s._tp_fast_hours())
            wait = 0.0
            if interval and sources:
                waits = {source.id: source._tp_poll_wait(interval) for source in sources}
                sources = sources.filtered(lambda s: time.monotonic() + waits[s.id] <= deadline)
                wait = max((waits[source.id] for source in sources), default=0.0)
            if not sources:
                break
            if wait:
                time.sleep(wait)
                self.env.invalidate_all()
            for source in sources:
                source._tp_cron_pass()
                if in_cron:
                    self.env["ir.cron"]._commit_progress()
                    self.env.invalidate_all()
            rounds += 1
            if not interval:
                break
        if interval and rounds and self._tp_live_enti_sources().filtered(lambda s: s._tp_fast_hours()):
            cron = self.env.ref(CRON_XMLID, raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()

    def _tp_cron_pass(self):
        """One cron read: the recent window every FULL_EVERY seconds, otherwise only today."""
        self.ensure_one()
        pace = self._tp_pace()
        today = local_today(self.timezone or DEFAULT_TZ)
        full = pace["window"] is None or time.monotonic() - pace["window"] >= FULL_EVERY
        start = today - timedelta(days=RECENT_DAYS) if full else today
        return self._tp_run_enti(start, today, scope="window" if full else "today", origin="cron", wait=False)

    # ------------------------------------------------------------------ one sync
    def _tp_run_enti(self, start_date, end_date, *, scope, origin, wait):
        """Fetch, store and project [start_date, end_date]; never raises for ENTI/data errors."""
        self.ensure_one()
        started = time.monotonic()
        now = fields.Datetime.now()
        if wait:
            self._lock_enti_sync()
        elif not self._tp_try_lock_enti():
            return {"success": False, "skipped": True, "message": "Đang có lượt đồng bộ chấm công khác chạy."}

        try:
            entry, phone, password, app_key = self._tp_enti_entry()
        except EntiNotConfigured as exc:
            if self.state != "not_configured":
                internal(self).write({"state": "not_configured"})
            return self._tp_enti_failed(exc, start_date, end_date, scope, origin, started, now)

        if not entry["lock"].acquire(timeout=90):
            return {"success": False, "skipped": True, "message": "Phiên kết nối chấm công đang bận; thử lại lượt sau."}
        try:
            with self.env.cr.savepoint():
                client = self._tp_enti_ready(entry, phone, password, app_key)
                stats = self._tp_enti_apply(client, start_date, end_date)
            result = self._tp_enti_succeeded(stats, start_date, end_date, scope, origin, started, now)
            # Step 2 (time-bounded, isolated from attendance transaction so image errors never rollback attendance)
            if scope != "today" and self._tp_image_sync_due() and hasattr(client, "get_employee_profiles"):
                try:
                    budget = CRON_IMAGE_BUDGET_SECONDS if origin == "cron" else MANUAL_IMAGE_BUDGET_SECONDS
                    img_res = self._tp_sync_enti_images(
                        client=client,
                        only_failed=False,
                        budget_seconds=budget,
                        origin=origin,
                    )
                    result["image_sync"] = img_res
                except Exception as img_exc:  # noqa: BLE001 - image step must never undo attendance
                    _logger.warning("ENTI image sync step failed for source %s: %s", self.id, img_exc)
        except Exception as exc:  # noqa: BLE001 - every failure keeps stored data and is reported
            if isinstance(exc, EntiAuthError):
                drop_cached_client((self.env.cr.dbname, self.id))
            if not isinstance(exc, EntiError):
                _logger.exception("ENTI sync processing failed for source %s", self.id)
            self.env.invalidate_all()
            return self._tp_enti_failed(exc, start_date, end_date, scope, origin, started, now)
        finally:
            entry["lock"].release()
        return result

    def _tp_enti_day_values(self, work_date, day_obj, tz):
        in_clock, in_utc = _parse_time_str(day_obj.get("vaoDau"), work_date, tz)
        out_clock, out_utc = _parse_time_str(day_obj.get("raCuoi"), work_date, tz)
        return {
            "ca_lv": day_obj.get("caLV") or "",
            "vao_dau": in_clock,
            "ra_cuoi": out_clock,
            "check_in_dt": in_utc or False,
            "check_out_dt": out_utc or False,
            "day_of_week": _number(day_obj.get("dayOfWeek"), int),
            "thu_trong_tuan": day_obj.get("thuTrongTuan") or "",
            "di_muon": _number(day_obj.get("diMuon"), int),
            "ve_som": _number(day_obj.get("veSom"), int),
            "lam_chinh": _number(day_obj.get("lamChinh")),
            "lam_them": _number(day_obj.get("lamThem")),
            "cong_lam": _number(day_obj.get("congLam")),
            "ky_hieu": day_obj.get("kyHieu") or "",
        }

    def _tp_enti_apply(self, client, start_date, end_date):
        """Read the ENTI board for the range and store what changed. Raises on any ENTI error (caller rolls back)."""
        self.ensure_one()
        EntiDay = self.env["tp.hr.attendance.enti.day"].sudo()
        tz = self.timezone or DEFAULT_TZ
        now = fields.Datetime.now()
        # Identity comes only from codes HR declared on this source; unknown people stay unassigned.
        codes = self._tp_code_employees()

        board = client.get_attendance(start_date, end_date)
        rows = board.get("data") or []
        if not rows:
            raise EntiError(f"Máy chấm công không trả nhân viên nào cho {start_date:%d/%m}–{end_date:%d/%m}; giữ nguyên dữ liệu cũ.")

        stored = {
            (day.key_nv, day.work_date): day
            for day in EntiDay.search([
                ("source_id", "=", self.id), ("work_date", ">=", start_date), ("work_date", "<=", end_date),
            ])
        }
        stats = {"employees": len(rows), "pages": board.get("pages") or 1, "received": 0, "changed": 0,
                 "applied": 0, "kept": 0, "latencies": [], "dates": set(),
                 "known": set(), "unknown": set()}

        for row in rows:
            key_nv = (row.get("keyNV") or "").strip()
            if not key_nv:
                continue
            employee = codes.get(key_nv)
            employee_id = employee.id if employee else False
            stats["unknown" if not employee_id else "known"].add(key_nv)

            for slot in range(1, 33):
                day_obj = row.get(f"day{slot}")
                if not isinstance(day_obj, dict) or not day_obj.get("ngay"):
                    continue
                # MANDATORY: the date comes from 'ngay', never from the slot number
                try:
                    work_date = date.fromisoformat(str(day_obj["ngay"])[:10])
                except ValueError:
                    continue
                if not start_date <= work_date <= end_date:
                    continue
                stats["received"] += 1
                self._tp_enti_store_day(stored, key_nv, work_date, day_obj, employee_id, tz, now, stats)

        stats["mapped"] = len(stats.pop("known"))
        stats["unmapped"] = len(stats.pop("unknown"))
        return stats

    def _tp_enti_store_day(self, stored, key_nv, work_date, day_obj, employee_id, tz, now, stats):
        EntiDay = self.env["tp.hr.attendance.enti.day"].sudo()
        digest = _digest(day_obj)
        old = stored.get((key_nv, work_date))
        if old and old.raw_hash == digest and old.employee_id.id == employee_id and (
            not employee_id or old.state != "pending_map"
        ):
            return
        vals = self._tp_enti_day_values(work_date, day_obj, tz)
        if old and (old.vao_dau or old.ra_cuoi) and not (vals["vao_dau"] or vals["ra_cuoi"]):
            # ENTI suddenly reports no punch for a day that had one: keep ours, never erase attendance.
            stats["kept"] += 1
            return
        old_in, old_out = (old.vao_dau, old.ra_cuoi) if old else ("", "")
        if old:
            changed = not all(_same(old[name], value) for name, value in vals.items())
            write = {"raw_hash": digest}
            if changed:
                write.update(vals, raw_json=json.dumps(day_obj, ensure_ascii=False), received_at=now, changed_at=now)
            if old.employee_id.id != employee_id:
                write["employee_id"] = employee_id
            old.write(write)
            record = old
        else:
            record = EntiDay.create(dict(
                vals,
                source_id=self.id,
                key_nv=key_nv,
                work_date=work_date,
                employee_id=employee_id,
                raw_hash=digest,
                raw_json=json.dumps(day_obj, ensure_ascii=False),
                received_at=now,
                changed_at=now,
            ))
            stored[key_nv, work_date] = record
            changed = True

        if changed:
            stats["changed"] += 1
            for clock, moment, before in ((vals["vao_dau"], vals["check_in_dt"], old_in),
                                          (vals["ra_cuoi"], vals["check_out_dt"], old_out)):
                if clock and moment and clock != before:
                    lag = (now - moment).total_seconds()
                    if 0 <= lag <= LATENCY_HORIZON:
                        stats["latencies"].append(lag)
        if record._tp_project_to_canonical() if employee_id else record._tp_set_state("pending_map"):
            stats["applied"] += 1
            stats["dates"].add(work_date)

    # ------------------------------------------------------------------ outcome
    def _tp_enti_succeeded(self, stats, start_date, end_date, scope, origin, started, now):
        pace = self._tp_pace()
        duration = round(time.monotonic() - started, 2)
        moment = time.monotonic()
        pace["poll"] = moment
        pace["polls"] += 1
        pace["fails"] = 0
        if scope != "today":
            pace["window"] = moment
        changed = bool(stats["changed"] or stats["applied"] or stats["kept"])

        source_vals = {"last_success_at": now, "watermark": end_date.isoformat()}
        if self.state != "ready":
            source_vals["state"] = "ready"
        if self.last_error:
            source_vals["last_error"] = False
        if stats["applied"]:
            source_vals["latest_event_at"] = now
        internal(self).write(source_vals)

        latencies = stats["latencies"]
        heartbeat_due = pace["heartbeat"] is None or moment - pace["heartbeat"] >= HEARTBEAT_EVERY
        if origin == "manual" or changed or (scope == "window" and heartbeat_due):
            parts = [f"{stats['employees']} nhân viên trên máy chấm công ({stats['pages']} trang)",
                     f"{stats['changed']} ngày từ máy chấm công thay đổi",
                     f"{stats['applied']} ngày công cập nhật"]
            if stats["kept"]:
                parts.append(f"{stats['kept']} ngày từ máy chấm công trả trống nên giữ giờ cũ, cần kiểm tra trên máy chấm công")
            if latencies:
                parts.append(f"độ trễ giờ chấm → Odoo tối đa {max(latencies):.0f} giây (gồm máy → hệ thống chấm công)")
            _logger.info("Attendance sync source %s %s..%s (%s, %ss): %s", self.id, start_date, end_date, origin,
                         duration, "; ".join(parts))
            pace["heartbeat"] = moment
            pace["polls"] = 0

        if stats["applied"] or pace["healthy"] is False:
            self._tp_enti_notify(dates=stats["dates"], health="ok")
        pace["healthy"] = True
        return {
            "success": True,
            "employees": stats["employees"],
            "mapped": stats["mapped"],
            "unmapped": stats["unmapped"],
            "days_applied": stats["applied"],
            "changed": stats["changed"],
            "kept": stats["kept"],
            "duration": duration,
            "message": f"Đồng bộ chấm công thành công: {stats['employees']} nhân viên, {stats['applied']} ngày công cập nhật.",
        }

    def _tp_enti_failed(self, exc, start_date, end_date, scope, origin, started, now):
        pace = self._tp_pace()
        message = _error_text(exc)
        moment = time.monotonic()
        pace["poll"] = moment
        pace["fails"] += 1
        repeated = (self.last_error or "") == message[:240]
        log_due = pace["error_log"] is None or moment - pace["error_log"] >= ERROR_LOG_EVERY
        internal(self).write({"last_error_at": now, "last_error": message[:240]})
        if origin == "manual" or not repeated or log_due:
            _logger.warning("Attendance sync failed for source %s %s..%s (%s): %s", self.id, start_date, end_date,
                            scope, message)
            pace["error_log"] = moment
        if pace["healthy"] is not False:
            self._tp_enti_notify(health="error")
        pace["healthy"] = False
        return {"success": False, "message": message, "duration": round(moment - started, 2)}

    def _tp_enti_notify(
        self,
        dates=(),
        health=None,
        employee_ids=(),
        change_type=None,
        received_clock=None,
        queue_depth=None,
        pending_map_count=None,
    ):
        """Wake the attendance screens of internal users. Payload has no personal data; screens re-read through
        their own access rules."""
        group = self.env.ref("base.group_user", raise_if_not_found=False)
        if not group:
            return
        changed = sorted({d.isoformat() for d in dates})
        emp_ids = sorted({int(eid) for eid in (employee_ids or ())})[:100]
        payload = {
            "source_id": self.id,
            "source_kind": self.kind,
            "at": fields.Datetime.now().isoformat(),
            # Up to 62 changed days; more than that (a long resync) is sent as "any day" so no screen misses it.
            "dates": changed if len(changed) <= 62 else [],
        }
        if len(changed) == 1:
            payload["work_date"] = changed[0]
        if emp_ids:
            payload["employee_ids"] = emp_ids
            if len(emp_ids) == 1:
                payload["employee_id"] = emp_ids[0]
        if health:
            payload["health"] = health
        if change_type:
            payload["change_type"] = str(change_type)
        if received_clock:
            payload["received_clock"] = str(received_clock)
        if queue_depth is not None:
            payload["queue_depth"] = max(0, int(queue_depth))
        if pending_map_count is not None:
            payload["pending_map_count"] = max(0, int(pending_map_count))
        try:
            self.env["bus.bus"].sudo()._sendone(group, BUS_TYPE, payload)
        except Exception as exc:  # noqa: BLE001 - a bus hiccup must not undo stored attendance
            _logger.warning("Could not broadcast attendance update: %s", exc)

    # ------------------------------------------------------------------ employee image synchronization (Step 2)
    def _tp_run_enti_image_sync(self, *, only_failed=False, budget_seconds=MANUAL_IMAGE_BUDGET_SECONDS, origin="manual", wait=True):
        """Standalone entry point for syncing ENTI employee profile images."""
        self.ensure_one()
        now = fields.Datetime.now()
        if wait:
            self._lock_enti_sync()
        elif not self._tp_try_lock_enti():
            return {"success": False, "skipped": True, "message": "Đang có lượt đồng bộ chấm công khác chạy."}

        try:
            entry, phone, password, app_key = self._tp_enti_entry()
        except EntiNotConfigured as exc:
            msg = _error_text(exc)
            internal(self).write({
                "last_image_sync_at": now,
                "last_image_sync_state": "error",
                "last_image_sync_message": msg[:240],
            })
            return {"success": False, "message": msg}

        if not entry["lock"].acquire(timeout=90):
            return {"success": False, "skipped": True, "message": "Phiên kết nối chấm công đang bận; thử lại lượt sau."}
        try:
            client = self._tp_enti_ready(entry, phone, password, app_key)
            return self._tp_sync_enti_images(
                client=client,
                only_failed=only_failed,
                budget_seconds=budget_seconds,
                origin=origin,
            )
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, EntiAuthError):
                drop_cached_client((self.env.cr.dbname, self.id))
            msg = _error_text(exc)
            internal(self).write({
                "last_image_sync_at": now,
                "last_image_sync_state": "error",
                "last_image_sync_message": msg[:240],
            })
            return {"success": False, "message": msg}
        finally:
            entry["lock"].release()

    def _tp_sync_enti_images(
        self,
        client=None,
        profiles=None,
        *,
        only_failed=False,
        budget_seconds=MANUAL_IMAGE_BUDGET_SECONDS,
        origin="manual",
    ):
        """Synchronize employee profile images from ENTI within ``budget_seconds``.

        Each employee is processed in an isolated database savepoint so an error on one image never rolls back
        other images or any attendance data.
        """
        self.ensure_one()
        started = time.monotonic()
        deadline = started + max(1.0, float(budget_seconds or MANUAL_IMAGE_BUDGET_SECONDS))
        now = fields.Datetime.now()
        pace = self._tp_pace()

        if profiles is None:
            try:
                if hasattr(client, "get_employee_profiles"):
                    profiles = client.get_employee_profiles()
                elif hasattr(client, "get_employees"):
                    profiles = client.get_employees()
                else:
                    profiles = []
            except Exception as exc:  # noqa: BLE001
                msg = _error_text(exc)
                internal(self).write({
                    "last_image_sync_at": now,
                    "last_image_sync_state": "error",
                    "last_image_sync_message": msg[:240],
                })
                return {
                    "success": False,
                    "total": 0,
                    "downloaded": 0,
                    "unchanged": 0,
                    "no_image": 0,
                    "failed": 0,
                    "unmapped": 0,
                    "message": msg,
                }

        if not profiles:
            msg = "Máy chấm công không trả danh sách hồ sơ nhân viên; giữ nguyên ảnh hiện có."
            internal(self).write({
                "last_image_sync_at": now,
                "last_image_sync_state": "error",
                "last_image_sync_message": msg,
            })
            return {
                "success": False,
                "total": 0,
                "downloaded": 0,
                "unchanged": 0,
                "no_image": 0,
                "failed": 0,
                "unmapped": 0,
                "message": msg,
            }

        Param = self.env["ir.config_parameter"].sudo()
        max_bytes = _number(Param.get_int(PARAM_MAX_IMAGE_BYTES, DEFAULT_MAX_IMAGE_BYTES), int) or DEFAULT_MAX_IMAGE_BYTES
        prefer_manual = bool(
            self.prefer_manual_image
            or (Param.get_str(PARAM_PREFER_MANUAL_IMAGE) or "").strip().lower() in ("1", "true", "yes"),
        )
        extra_hosts_raw = Param.get_str(PARAM_ALLOWED_IMAGE_HOSTS) or ""
        allowed_hosts = [h.strip() for h in extra_hosts_raw.split(",") if h.strip()] or None

        ImageModel = self.env["tp.hr.attendance.enti.employee.image"].sudo()
        codes = self._tp_code_employees()
        existing_images = {img.key_nv: img for img in ImageModel.search([("source_id", "=", self.id)])}
        # One external key <-> one employee: an employee declared under two keys gets no photo from either.
        claimed_employees = {}
        duplicate_employees = set()
        for key, employee in codes.items():
            if employee.id in claimed_employees and claimed_employees[employee.id] != key:
                duplicate_employees.add(employee.id)
            else:
                claimed_employees[employee.id] = key

        counts = {
            "total": len(profiles),
            "processed": 0,
            "downloaded": 0,
            "unchanged": 0,
            "no_image": 0,
            "failed": 0,
            "unmapped": 0,
            "budget_reached": False,
        }

        for info in profiles:
            if time.monotonic() > deadline and counts["processed"] > 0:
                counts["budget_reached"] = True
                break
            if not isinstance(info, dict):
                continue
            key_nv = (info.get("keyNV") or "").strip()
            if not key_nv:
                continue

            existing_img = existing_images.get(key_nv)
            if only_failed and (not existing_img or existing_img.state != "failed"):
                continue

            counts["processed"] += 1
            try:
                with self.env.cr.savepoint():
                    outcome, img_rec = self._tp_sync_one_employee_image(
                        client=client,
                        info=info,
                        employee=codes.get(key_nv) or self.env["hr.employee"],
                        existing_img=existing_img,
                        max_bytes=max_bytes,
                        prefer_manual=prefer_manual,
                        allowed_hosts=allowed_hosts,
                        only_failed=only_failed,
                        now=now,
                        claimed_employees=claimed_employees,
                        duplicate_employees=duplicate_employees,
                    )
                    if img_rec:
                        existing_images[key_nv] = img_rec
                    if outcome in counts:
                        counts[outcome] += 1
            except Exception as exc:  # noqa: BLE001 - safeguard if savepoint block itself fails
                counts["failed"] += 1
                _logger.warning("Image sync failed for key_nv=%s: %s", key_nv, exc)

        pace["image_sync"] = time.monotonic()
        duration = round(time.monotonic() - started, 2)

        total_failed = ImageModel.search_count([("source_id", "=", self.id), ("state", "=", "failed")])
        total_synced = ImageModel.search_count([
            ("source_id", "=", self.id),
            ("mapping_state", "=", "mapped"),
            ("state", "in", ("downloaded", "unchanged")),
        ])
        total_no_image = ImageModel.search_count([("source_id", "=", self.id), ("state", "=", "no_image")])
        total_unmapped = ImageModel.search_count([("source_id", "=", self.id), ("mapping_state", "!=", "mapped")])

        sync_state = "partial" if total_failed > 0 else "success"
        summary = (
            f"Đồng bộ ảnh hoàn tất ({duration:.2f}s): "
            f"{total_synced} đã đồng bộ ({counts['downloaded']} cập nhật mới, {counts['unchanged']} không đổi), "
            f"{total_no_image} chưa có ảnh, {total_failed} lỗi, {total_unmapped} chưa đối chiếu."
        )
        internal(self).write({
            "last_image_sync_at": now,
            "last_image_sync_state": sync_state,
            "last_image_sync_message": summary[:240],
        })
        return {
            "success": True,
            "state": sync_state,
            "total": counts["total"],
            "processed": counts["processed"],
            "downloaded": counts["downloaded"],
            "unchanged": counts["unchanged"],
            "no_image": counts["no_image"],
            "failed": counts["failed"],
            "unmapped": counts["unmapped"],
            "total_synced": total_synced,
            "total_no_image": total_no_image,
            "total_failed": total_failed,
            "total_unmapped": total_unmapped,
            "duration": duration,
            "message": summary,
        }

    def _tp_sync_one_employee_image(
        self,
        *,
        client,
        info,
        employee,
        existing_img,
        max_bytes,
        prefer_manual,
        allowed_hosts,
        only_failed,
        now,
        claimed_employees,
        duplicate_employees,
    ):
        """Process one ENTI employee profile photo. Returns ``(outcome_key, image_record)``."""
        ImageModel = self.env["tp.hr.attendance.enti.employee.image"].sudo()

        key_nv = (info.get("keyNV") or "").strip()
        ma_nv = (info.get("maNV") or "").strip()
        ten_nv = (info.get("tenNV") or info.get("hoVaTen") or "").strip()
        ten_bp = (info.get("tenBP") or info.get("tenBoPhan") or "").strip()
        is_mapped = bool(employee)
        mapping_state = "mapped" if is_mapped else "unmapped"

        field_name, raw_image_val = extract_employee_image_field(info)

        def _upsert_image_record(vals):
            if vals.get("image_url"):
                vals = dict(vals, image_url=redact_image_url(vals["image_url"]))
            base_vals = {
                "ma_nv": ma_nv or (existing_img.ma_nv if existing_img else ""),
                "ten_nv": ten_nv or (existing_img.ten_nv if existing_img else ""),
                "ten_bp": ten_bp or (existing_img.ten_bp if existing_img else ""),
                "mapping_state": mapping_state,
                "last_seen_at": now,
            }
            base_vals.update(vals)
            if existing_img:
                internal(existing_img).write(base_vals)
                return existing_img
            base_vals.update({
                "source_id": self.id,
                "key_nv": key_nv,
            })
            return internal(ImageModel).create(base_vals)

        # Enforce strict 1 keyNV <-> 1 hr.employee before touching any employee record
        if is_mapped:
            other_key = claimed_employees.get(employee.id)
            other_img = ImageModel.search([
                ("source_id", "=", self.id),
                ("employee_id", "=", employee.id),
                ("key_nv", "!=", key_nv),
            ], limit=1)
            if employee.id in duplicate_employees or (other_key and other_key != key_nv) or other_img:
                conflict_code = (other_img.ma_nv or other_img.key_nv) if other_img else other_key
                err = (
                    f"Xung đột đối chiếu: nhân viên {employee.name} đã gắn với khóa trên máy chấm công khác ({conflict_code}); "
                    "không cập nhật ảnh để tránh gắn nhầm."
                )
                rec = _upsert_image_record({
                    "employee_id": False,
                    "state": "failed",
                    "error_message": err,
                    "raw_metadata_json": sanitize_employee_metadata(info, image_field=field_name),
                })
                return "failed", rec
            claimed_employees[employee.id] = key_nv

        try:
            source_kind, ref_label, inline_payload = parse_image_value(raw_image_val, max_bytes=max_bytes)
        except EntiError as exc:
            rec = _upsert_image_record({
                "employee_id": employee.id if is_mapped else False,
                "image_field": field_name,
                "state": "failed",
                "error_message": str(exc)[:500],
                "raw_metadata_json": sanitize_employee_metadata(info, image_field=field_name),
            })
            return "failed", rec

        # Case 1: ENTI returned no image for this employee
        if source_kind == "none":
            safe_meta = sanitize_employee_metadata(info, image_field=field_name, image_source="none")
            if existing_img and existing_img.image_hash and existing_img.state in ("downloaded", "unchanged"):
                # Keep previously downloaded image when ENTI temporarily returns empty
                rec = _upsert_image_record({
                    "employee_id": employee.id if is_mapped else False,
                    "state": "unchanged" if is_mapped else "pending",
                    "error_message": "Máy chấm công không trả ảnh trong lượt này; giữ nguyên ảnh đã đồng bộ trước đó.",
                    "raw_metadata_json": safe_meta,
                })
                return ("unchanged" if is_mapped else "unmapped"), rec

            rec = _upsert_image_record({
                "employee_id": employee.id if is_mapped else False,
                "image_field": field_name,
                "image_source": "none",
                "image_url": False,
                "state": "no_image" if is_mapped else "pending",
                "error_message": (
                    "Nhân viên chưa có ảnh hồ sơ trên máy chấm công."
                    if is_mapped
                    else "Nhân viên chưa đối chiếu và chưa có ảnh trên máy chấm công."
                ),
                "raw_metadata_json": safe_meta,
            })
            return ("no_image" if is_mapped else "unmapped"), rec

        # Case 2: Obtain raw bytes from Base64 or Server-side URL download
        def _download_or_decode():
            if source_kind == "url":
                if not client or not hasattr(client, "download_image"):
                    msg = "Kết nối chấm công chưa hỗ trợ tải ảnh từ URL."
                    raise EntiError(msg)
                return client.download_image(
                    ref_label,
                    max_bytes=max_bytes,
                    allowed_hosts=allowed_hosts,
                )
            return inline_payload

        try:
            raw_bytes, declared_mime = _download_or_decode()
        except Exception as exc:  # noqa: BLE001
            err_msg = str(exc) if isinstance(exc, EntiError) else f"Lỗi tải ảnh từ máy chấm công ({type(exc).__name__})."
            rec = _upsert_image_record({
                "employee_id": employee.id if is_mapped else False,
                "image_field": field_name,
                "image_source": source_kind,
                "image_url": ref_label if source_kind == "url" else False,
                "state": "failed",
                "error_message": err_msg[:500],
                "raw_metadata_json": sanitize_employee_metadata(
                    info,
                    image_field=field_name,
                    image_source=source_kind,
                ),
            })
            return "failed", rec

        # Fast-path unchanged check on raw source SHA-256 before running Pillow
        fast_hash = hashlib.sha256(raw_bytes).hexdigest()
        if (
            not only_failed
            and existing_img
            and existing_img.image_hash == fast_hash
            and existing_img.with_context(bin_size=True).enti_image_1920
        ):
            safe_meta = sanitize_employee_metadata(
                info,
                image_field=field_name,
                image_source=source_kind,
                image_hash=fast_hash,
                image_mime=existing_img.image_mime or declared_mime or "",
                image_size=len(raw_bytes),
            )
            if not is_mapped:
                rec = _upsert_image_record({
                    "employee_id": False,
                    "state": "pending",
                    "error_message": "Chưa khai báo mã nhân viên trên máy cho người này; ảnh hồ sơ chưa được cập nhật.",
                    "raw_metadata_json": safe_meta,
                })
                return "unmapped", rec

            emp_sudo = employee.sudo().with_context(bin_size=False)
            emp_raw = _raw_image_bytes(emp_sudo.image_1920)
            emp_hash = hashlib.sha256(emp_raw).hexdigest() if emp_raw else ""
            if emp_hash and (
                bool(getattr(emp_sudo, "tp_avatar_manual", False))
                or emp_hash == (existing_img.applied_odoo_hash or "")
                or (prefer_manual and image_kind(emp_sudo) == "photo")
            ):
                rec = _upsert_image_record({
                    "employee_id": employee.id,
                    "state": "unchanged",
                    "error_message": False,
                    "raw_metadata_json": safe_meta,
                })
                return "unchanged", rec

        # Validate Content-Type, size limit, magic bytes, and normalize with Pillow
        try:
            norm = validate_and_normalize_image(
                raw_bytes,
                declared_mime=declared_mime,
                max_bytes=max_bytes,
            )
        except EntiError as exc:
            rec = _upsert_image_record({
                "employee_id": employee.id if is_mapped else False,
                "image_field": field_name,
                "image_source": source_kind,
                "image_url": ref_label if source_kind == "url" else False,
                "state": "failed",
                "error_message": str(exc)[:500],
                "raw_metadata_json": sanitize_employee_metadata(
                    info,
                    image_field=field_name,
                    image_source=source_kind,
                    image_size=len(raw_bytes),
                ),
            })
            return "failed", rec

        safe_meta = sanitize_employee_metadata(
            info,
            image_field=field_name,
            image_source=source_kind,
            image_hash=norm["source_hash"],
            image_mime=norm["mime"],
            image_size=norm["size"],
        )

        # If employee is NOT mapped, store the normalized ENTI preview on the staging record only, never on hr.employee
        if not is_mapped:
            rec = _upsert_image_record({
                "employee_id": False,
                "image_field": field_name,
                "image_source": source_kind,
                "image_url": ref_label if source_kind == "url" else False,
                "image_hash": norm["source_hash"],
                "image_mime": norm["mime"],
                "image_size": norm["size"],
                "enti_image_1920": norm["normalized_b64"],
                "state": "pending",
                "error_message": "Chưa khai báo mã nhân viên trên máy cho người này; ảnh hồ sơ chưa được cập nhật.",
                "raw_metadata_json": safe_meta,
            })
            return "unmapped", rec

        # Mapped employee: upsert staging record first, then apply to hr.employee + res.partner
        rec = _upsert_image_record({
            "employee_id": employee.id,
            "image_field": field_name,
            "image_source": source_kind,
            "image_url": ref_label if source_kind == "url" else False,
            "image_hash": norm["source_hash"],
            "image_mime": norm["mime"],
            "image_size": norm["size"],
            "enti_image_1920": norm["normalized_b64"],
            "raw_metadata_json": safe_meta,
        })

        try:
            with self.env.cr.savepoint():
                applied, new_state, note = rec._tp_apply_image_to_employee(
                    employee,
                    norm["normalized_b64"],
                    norm["normalized_hash"],
                    prefer_manual=prefer_manual,
                )
        except AccessError as exc:
            # Protected admin account when triggered from a non-Original-Admin browser session
            internal(rec).write({
                "state": "unchanged",
                "error_message": f"Giữ nguyên ảnh tài khoản quản trị được bảo vệ ({exc}).",
            })
            return "unchanged", rec
        except Exception as exc:  # noqa: BLE001
            internal(rec).write({
                "state": "failed",
                "error_message": f"Không thể ghi ảnh vào hồ sơ nhân viên: {exc}"[:500],
            })
            return "failed", rec

        update_vals = {
            "state": new_state,
            "error_message": False if applied else note,
        }
        if applied:
            update_vals["applied_odoo_hash"] = norm["normalized_hash"]
            update_vals["downloaded_at"] = now
        elif not rec.applied_odoo_hash and new_state == "unchanged":
            update_vals["applied_odoo_hash"] = norm["normalized_hash"]
        internal(rec).write(update_vals)
        return new_state, rec
