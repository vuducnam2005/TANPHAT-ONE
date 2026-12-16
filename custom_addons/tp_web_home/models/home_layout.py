# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Company-wide Home layout persistence, revision history, RBAC, concurrency, and realtime sync.

Authorization rule (DEC-076 / HOME-LAYOUT-EDIT-001):
- ONLY Supreme System Admin (`supreme_admin`) and System Admin (`system_admin`) via the
  authoritative backend capability `_tp_is_system_admin()` may read admin editor state,
  save drafts, publish, restore revisions, or reset to defaults.
- Regular delegated Admins (`admin_level='admin'`), department heads, HR managers, and
  employees use the published layout filtered by their live menu permissions & release
  registry; every direct ORM or RPC mutation attempt raises `AccessError`.
"""

import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .home_layout_catalog import (
    ALLOWED_BANNER_STYLES,
    ALLOWED_ICONS,
    ALLOWED_KPI_THEMES,
    ALLOWED_PALETTES,
    ALLOWED_SIZES,
    BLOCK_DEFS,
    KPI_CARD_DEFS,
    MAX_REVISIONS_PER_COMPANY,
    MAX_SUMMARY_LEN,
    SCHEMA_VERSION,
    _collect_target_keys,
    _get_user_visible_menu_ids,
    _release_info,
    audit_layout_availability,
    build_admin_catalog_payload,
    canonical_config_json,
    config_hash,
    default_home_layout_config,
    evaluate_target_status,
    filter_layout_for_user,
    summarize_layout_diff,
    upgrade_legacy_layout_config,
    validate_and_normalize_layout,
)

_logger = logging.getLogger(__name__)

LAYOUT_LOCK_NAMESPACE = 761216
DEFAULT_TZ_NAME = "Asia/Ho_Chi_Minh"


def _fmt_dt_local(env, dt_val):
    if not dt_val:
        return ""
    if isinstance(dt_val, str):
        dt_val = fields.Datetime.from_string(dt_val)
    if not isinstance(dt_val, datetime):
        return ""
    tz_name = (
        env.context.get("tz")
        or env.user.tz
        or (env.company.partner_id.tz if env.company and env.company.partner_id else "")
        or DEFAULT_TZ_NAME
    )
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TZ_NAME)
    utc_dt = dt_val.replace(tzinfo=ZoneInfo("UTC")) if dt_val.tzinfo is None else dt_val
    return utc_dt.astimezone(tz).strftime("%H:%M · %d/%m/%Y")


def _safe_parse_json(raw):
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, ValueError):
        return None


class ResUsersHomeLayoutAuth(models.Model):
    _inherit = "res.users"

    def _tp_home_can_edit_layout(self, company=None, lock=False):
        """Authoritative backend check: ONLY Supreme Admin and System Admin (DEC-076)."""
        self.ensure_one()
        user = self.sudo().with_context(active_test=False)
        if not user.active or user.share or not user._is_internal():
            return False
        if company is None:
            company = self._tp_home_allowed_company() if hasattr(self, "_tp_home_allowed_company") else self.env.company
        if "tp.admin.delegation" in self.env and hasattr(user, "_tp_is_system_admin"):
            return bool(user._tp_is_system_admin(company=company, lock=lock))
        # Isolated fallback ONLY when `tp_admin_delegation` module is not installed.
        if not user.has_group("base.group_system"):
            return False
        return True if company is None else bool(user.company_ids & company)


class TpHomeLayout(models.Model):
    _name = "tp.home.layout"
    _table = "tp_bo_cuc_trang_chu"
    _description = "Cấu hình bố cục Trang chủ theo công ty"
    _rec_name = "company_id"

    company_id = fields.Many2one(
        "res.company",
        string="Công ty",
        required=True,
        ondelete="cascade",
        index=True,
    )
    schema_version = fields.Integer(string="Phiên bản schema", default=SCHEMA_VERSION, required=True)
    published_revision = fields.Integer(string="Phiên bản đang áp dụng", default=0, required=True)
    published_config_json = fields.Text(string="Cấu hình đang áp dụng (JSON)")
    published_by_id = fields.Many2one("res.users", string="Người áp dụng gần nhất", ondelete="set null")
    published_at = fields.Datetime(string="Thời điểm áp dụng gần nhất")
    published_summary = fields.Char(string="Tóm tắt thay đổi", size=255)

    has_draft = fields.Boolean(string="Có bản nháp", default=False)
    draft_config_json = fields.Text(string="Cấu hình nháp (JSON)")
    draft_base_revision = fields.Integer(string="Phiên bản nền của nháp", default=0)
    draft_updated_by_id = fields.Many2one("res.users", string="Người lưu nháp", ondelete="set null")
    draft_updated_at = fields.Datetime(string="Thời điểm lưu nháp")

    revision_ids = fields.One2many("tp.home.layout.revision", "layout_id", string="Lịch sử phiên bản")

    _company_unique = models.Constraint(
        "UNIQUE(company_id)",
        "Mỗi công ty chỉ có một cấu hình bố cục Trang chủ.",
    )

    # ------------------------------------------------------------------
    # Model-level ORM Guard (blocks forged search_read / web_save / write)
    # ------------------------------------------------------------------
    def _assert_orm_layout_admin(self, lock=False):
        if self.env.su:
            return
        user = self.env.user
        company = user._tp_home_allowed_company() if hasattr(user, "_tp_home_allowed_company") else self.env.company
        if not user._tp_home_can_edit_layout(company=company, lock=lock):
            raise AccessError(
                self.env._("Chỉ Admin tối cao và Admin hệ thống mới được quản trị bố cục Trang chủ."),
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._assert_orm_layout_admin(lock=True)
        return super().create(vals_list)

    def write(self, vals):
        self._assert_orm_layout_admin(lock=True)
        return super().write(vals)

    def unlink(self):
        self._assert_orm_layout_admin(lock=True)
        return super().unlink()

    def read(self, fields=None, load="_classic_read"):
        self._assert_orm_layout_admin(lock=False)
        return super().read(fields=fields, load=load)

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        self._assert_orm_layout_admin(lock=False)
        return super()._search(domain, offset=offset, limit=limit, order=order, **kwargs)

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None, **read_kwargs):
        self._assert_orm_layout_admin(lock=False)
        return super().search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order, **read_kwargs)

    # ------------------------------------------------------------------
    # Internal Helpers
    # ------------------------------------------------------------------
    def _require_internal_and_company(self):
        user = self.env.user
        if not user or not user.active or user.share or not user._is_internal():
            raise AccessError(
                self.env._("Chỉ tài khoản nội bộ đang hoạt động mới được truy cập Trang chủ."),
            )
        company = user._tp_home_allowed_company() if hasattr(user, "_tp_home_allowed_company") else self.env.company
        if not company or not company.exists():
            raise AccessError(self.env._("Không xác định được công ty hiện hành."))
        return user, company

    def _require_layout_editor(self, lock=False):
        user, company = self._require_internal_and_company()
        if not user._tp_home_can_edit_layout(company=company, lock=lock):
            raise AccessError(
                self.env._("Chỉ Admin tối cao và Admin hệ thống mới được chỉnh sửa bố cục Trang chủ."),
            )
        return user, company

    def _lock_company_layout(self, company):
        """Acquire per-company advisory transaction lock and return/create layout row FOR UPDATE."""
        if not self.env.cr.readonly:
            self.env.cr.execute(
                "SELECT pg_advisory_xact_lock(%s, %s)",
                [LAYOUT_LOCK_NAMESPACE, company.id],
            )
        layout = self.sudo().search([("company_id", "=", company.id)], limit=1)
        if not layout:
            layout = self.sudo().create({
                "company_id": company.id,
                "schema_version": SCHEMA_VERSION,
                "published_revision": 0,
            })
        if not self.env.cr.readonly:
            self.env.cr.execute(
                "SELECT id FROM tp_bo_cuc_trang_chu WHERE id = %s FOR UPDATE",
                [layout.id],
            )
            layout.invalidate_recordset()
        return layout

    def _raw_published_config(self, layout):
        if layout and layout.published_config_json:
            parsed = _safe_parse_json(layout.published_config_json)
            if parsed:
                return upgrade_legacy_layout_config(parsed)
        return default_home_layout_config()

    def _record_revision(self, layout, config, *, user, action_kind, summary="", source_revision=0):
        Revision = self.env["tp.home.layout.revision"].sudo()
        c_json = canonical_config_json(config)
        c_hash = config_hash(config)
        Revision.create({
            "layout_id": layout.id,
            "company_id": layout.company_id.id,
            "revision": layout.published_revision,
            "schema_version": SCHEMA_VERSION,
            "config_json": c_json,
            "config_hash": c_hash,
            "action_kind": action_kind,
            "summary": (summary or "")[:MAX_SUMMARY_LEN],
            "source_revision": int(source_revision or 0),
            "created_by_id": user.id,
            "created_at": fields.Datetime.now(),
        })
        # Keep revision storage bounded per company
        all_revs = Revision.search(
            [("company_id", "=", layout.company_id.id)],
            order="revision desc, id desc",
        )
        if len(all_revs) > MAX_REVISIONS_PER_COMPANY:
            all_revs[MAX_REVISIONS_PER_COMPANY:].unlink()

    def _notify_layout_bus(self, company, layout, *, user, action_kind):
        if "bus.bus" not in self.env:
            return
        Users = self.env["res.users"].sudo()
        bus = self.env["bus.bus"].sudo()
        recipients = Users.search([
            ("active", "=", True),
            ("share", "=", False),
            ("company_ids", "in", [company.id]),
        ])
        payload = {
            "company_id": company.id,
            "revision": int(layout.published_revision or 0),
            "action_kind": action_kind,
            "updated_by_id": user.id,
            "updated_by_name": user.name or "",
            "updated_at": _fmt_dt_local(self.env, layout.published_at),
            "summary": layout.published_summary or "",
        }
        for recipient in recipients:
            bus._sendone(recipient, "tp_web_home/layout_updated", payload)

    def _format_history(self, company, current_revision):
        revs = self.env["tp.home.layout.revision"].sudo().search(
            [("company_id", "=", company.id)],
            order="revision desc, id desc",
            limit=MAX_REVISIONS_PER_COMPANY,
        )
        action_labels = {
            "publish": "Áp dụng",
            "restore": "Khôi phục phiên bản",
            "reset": "Khôi phục mặc định",
        }
        out = []
        for rev in revs:
            out.append({
                "revision": rev.revision,
                "action_kind": rev.action_kind,
                "action_label": action_labels.get(rev.action_kind, rev.action_kind),
                "summary": rev.summary or "",
                "source_revision": rev.source_revision or 0,
                "created_by_name": rev.created_by_id.name if rev.created_by_id else "Hệ thống",
                "created_at": _fmt_dt_local(self.env, rev.created_at),
                "is_current": rev.revision == current_revision,
            })
        return out

    # ------------------------------------------------------------------
    # Public Internal-User Read RPC (Filtered by User Permissions ∩ Release)
    # ------------------------------------------------------------------
    @api.model
    def get_published_layout(self):
        """Return effective Home layout for caller's active company.

        - Non-editors NEVER receive hidden/unauthorized/unreleased items or drafts.
        - Editors receive `can_edit=True` plus current company published metadata.
        """
        user, company = self._require_internal_and_company()
        can_edit = bool(user._tp_home_can_edit_layout(company=company, lock=False))
        layout = self.sudo().search([("company_id", "=", company.id)], limit=1)
        raw_cfg = self._raw_published_config(layout)
        is_customized = bool(layout and layout.published_revision > 0 and layout.published_config_json)
        filtered = filter_layout_for_user(self.env, raw_cfg, user)
        return {
            "company_id": company.id,
            "company_name": company.name or "",
            "can_edit": can_edit,
            "is_customized": is_customized,
            "revision": int(layout.published_revision if layout else 0),
            "updated_by_name": (
                layout.published_by_id.name if layout and layout.published_by_id else ""
            ),
            "updated_at": _fmt_dt_local(self.env, layout.published_at) if layout and layout.published_at else "",
            "summary": (layout.published_summary or "") if layout else "",
            "has_draft": bool(can_edit and layout and layout.has_draft),
            "layout": filtered,
        }

    # ------------------------------------------------------------------
    # Editor-Only RPCs (Strictly Supreme Admin & System Admin)
    # ------------------------------------------------------------------
    @api.model
    def get_editor_state(self):
        """Load full editor workspace state: published, server draft, catalog, history & audit."""
        user, company = self._require_layout_editor(lock=False)
        layout = self.sudo().search([("company_id", "=", company.id)], limit=1)
        pub_cfg = self._raw_published_config(layout)
        pub_rev = int(layout.published_revision if layout else 0)

        draft_payload = None
        if layout and layout.has_draft and layout.draft_config_json:
            parsed_draft = _safe_parse_json(layout.draft_config_json)
            if parsed_draft:
                draft_payload = {
                    "config": upgrade_legacy_layout_config(parsed_draft),
                    "base_revision": int(layout.draft_base_revision or 0),
                    "is_stale": int(layout.draft_base_revision or 0) != pub_rev,
                    "updated_by_name": (
                        layout.draft_updated_by_id.name if layout.draft_updated_by_id else ""
                    ),
                    "updated_at": _fmt_dt_local(self.env, layout.draft_updated_at),
                }

        active_for_catalog = draft_payload["config"] if draft_payload else pub_cfg
        return {
            "company_id": company.id,
            "company_name": company.name or "",
            "revision": pub_rev,
            "published_config": pub_cfg,
            "published_by_name": (
                layout.published_by_id.name if layout and layout.published_by_id else ""
            ),
            "published_at": _fmt_dt_local(self.env, layout.published_at) if layout and layout.published_at else "",
            "published_summary": (layout.published_summary or "") if layout else "",
            "draft": draft_payload,
            "default_config": default_home_layout_config(),
            "catalog": build_admin_catalog_payload(self.env, user, active_for_catalog),
            "availability_issues": audit_layout_availability(self.env, active_for_catalog, user),
            "history": self._format_history(company, pub_rev),
            "meta": {
                "icons": list(ALLOWED_ICONS),
                "palettes": list(ALLOWED_PALETTES),
                "sizes": list(ALLOWED_SIZES),
                "blocks": list(BLOCK_DEFS),
                "kpi_themes": list(ALLOWED_KPI_THEMES),
                "kpi_card_defs": list(KPI_CARD_DEFS),
                "banner_styles": list(ALLOWED_BANNER_STYLES),
            },
        }

    @api.model
    def save_draft(self, config, expected_revision=0):
        """Save company layout draft on server without affecting other users."""
        user, company = self._require_layout_editor(lock=True)
        layout = self._lock_company_layout(company)
        # Re-check capability after acquiring lock
        if not user._tp_home_can_edit_layout(company=company, lock=True):
            raise AccessError(self.env._("Quyền quản trị hệ thống của bạn đã bị thu hồi."))

        cur_rev = int(layout.published_revision or 0)
        if int(expected_revision or 0) != cur_rev:
            return {
                "status": "conflict",
                "message": (
                    f"Bố cục Trang chủ đã được {layout.published_by_id.name or 'quản trị viên khác'} "
                    f"cập nhật lên phiên bản v{cur_rev}. Vui lòng tải bản mới nhất trước khi lưu."
                ),
                "current_revision": cur_rev,
                "updated_by_name": layout.published_by_id.name if layout.published_by_id else "",
                "updated_at": _fmt_dt_local(self.env, layout.published_at),
                "published_config": self._raw_published_config(layout),
            }

        existing_keys = _collect_target_keys(self._raw_published_config(layout))
        normalized = validate_and_normalize_layout(
            self.env,
            config,
            user=user,
            allow_existing_keys=existing_keys,
        )
        layout.sudo().write({
            "has_draft": True,
            "draft_config_json": canonical_config_json(normalized),
            "draft_base_revision": cur_rev,
            "draft_updated_by_id": user.id,
            "draft_updated_at": fields.Datetime.now(),
        })
        return {
            "status": "ok",
            "revision": cur_rev,
            "draft": {
                "config": normalized,
                "base_revision": cur_rev,
                "is_stale": False,
                "updated_by_name": user.name or "",
                "updated_at": _fmt_dt_local(self.env, layout.draft_updated_at),
            },
            "availability_issues": audit_layout_availability(self.env, normalized, user),
        }

    @api.model
    def discard_draft(self):
        """Clear saved server draft for active company."""
        user, company = self._require_layout_editor(lock=True)
        layout = self._lock_company_layout(company)
        if not user._tp_home_can_edit_layout(company=company, lock=True):
            raise AccessError(self.env._("Quyền quản trị hệ thống của bạn đã bị thu hồi."))
        layout.sudo().write({
            "has_draft": False,
            "draft_config_json": False,
            "draft_base_revision": 0,
            "draft_updated_by_id": False,
            "draft_updated_at": False,
        })
        return {"status": "ok", "revision": int(layout.published_revision or 0)}

    @api.model
    def publish_layout(self, config, expected_revision=0, summary="", force_overwrite=False):
        """Atomically validate and publish company Home layout, creating a new revision."""
        user, company = self._require_layout_editor(lock=True)
        layout = self._lock_company_layout(company)
        if not user._tp_home_can_edit_layout(company=company, lock=True):
            raise AccessError(self.env._("Quyền quản trị hệ thống của bạn đã bị thu hồi."))

        cur_rev = int(layout.published_revision or 0)
        if not force_overwrite and int(expected_revision or 0) != cur_rev:
            return {
                "status": "conflict",
                "message": (
                    f"Bố cục Trang chủ đã được {layout.published_by_id.name or 'quản trị viên khác'} "
                    f"cập nhật lên phiên bản v{cur_rev} lúc {_fmt_dt_local(self.env, layout.published_at)}. "
                    "Bản lưu của bạn chưa được ghi đè."
                ),
                "current_revision": cur_rev,
                "updated_by_name": layout.published_by_id.name if layout.published_by_id else "",
                "updated_at": _fmt_dt_local(self.env, layout.published_at),
                "published_config": self._raw_published_config(layout),
            }

        prev_cfg = self._raw_published_config(layout)
        existing_keys = _collect_target_keys(prev_cfg)
        normalized = validate_and_normalize_layout(
            self.env,
            config,
            user=user,
            allow_existing_keys=existing_keys,
        )

        # Deduplicate identical snapshot if layout has already been published with the exact same hash
        new_hash = config_hash(normalized)
        prev_hash = config_hash(prev_cfg) if cur_rev > 0 else ""
        if cur_rev > 0 and new_hash == prev_hash:
            layout.sudo().write({
                "has_draft": False,
                "draft_config_json": False,
                "draft_base_revision": 0,
                "draft_updated_by_id": False,
                "draft_updated_at": False,
            })
            return {
                "status": "unchanged",
                "revision": cur_rev,
                "published_config": normalized,
                "layout": filter_layout_for_user(self.env, normalized, user),
                "updated_by_name": layout.published_by_id.name if layout.published_by_id else user.name,
                "updated_at": _fmt_dt_local(self.env, layout.published_at),
                "history": self._format_history(company, cur_rev),
            }

        clean_summary = str(summary or "").strip()[:MAX_SUMMARY_LEN] or summarize_layout_diff(prev_cfg, normalized)
        next_rev = cur_rev + 1
        now = fields.Datetime.now()
        layout.sudo().write({
            "schema_version": SCHEMA_VERSION,
            "published_revision": next_rev,
            "published_config_json": canonical_config_json(normalized),
            "published_by_id": user.id,
            "published_at": now,
            "published_summary": clean_summary,
            "has_draft": False,
            "draft_config_json": False,
            "draft_base_revision": 0,
            "draft_updated_by_id": False,
            "draft_updated_at": False,
        })
        self._record_revision(
            layout,
            normalized,
            user=user,
            action_kind="publish",
            summary=clean_summary,
        )
        self._notify_layout_bus(company, layout, user=user, action_kind="publish")
        return {
            "status": "ok",
            "revision": next_rev,
            "published_config": normalized,
            "layout": filter_layout_for_user(self.env, normalized, user),
            "updated_by_name": user.name or "",
            "updated_at": _fmt_dt_local(self.env, now),
            "summary": clean_summary,
            "history": self._format_history(company, next_rev),
            "availability_issues": audit_layout_availability(self.env, normalized, user),
        }

    @api.model
    def get_revision_preview(self, target_revision):
        """Return historical snapshot config for preview before restoring."""
        user, company = self._require_layout_editor(lock=False)
        rev = self.env["tp.home.layout.revision"].sudo().search([
            ("company_id", "=", company.id),
            ("revision", "=", int(target_revision or 0)),
        ], limit=1)
        if not rev:
            raise ValidationError(self.env._("Không tìm thấy phiên bản bố cục yêu cầu."))
        cfg = _safe_parse_json(rev.config_json) or default_home_layout_config()
        return {
            "revision": rev.revision,
            "action_kind": rev.action_kind,
            "summary": rev.summary or "",
            "created_by_name": rev.created_by_id.name if rev.created_by_id else "Hệ thống",
            "created_at": _fmt_dt_local(self.env, rev.created_at),
            "config": cfg,
            "layout": filter_layout_for_user(self.env, cfg, user),
        }

    @api.model
    def restore_revision(self, target_revision, expected_revision=0):
        """Restore a previous revision by publishing it as a NEW revision (preserving history)."""
        user, company = self._require_layout_editor(lock=True)
        layout = self._lock_company_layout(company)
        if not user._tp_home_can_edit_layout(company=company, lock=True):
            raise AccessError(self.env._("Quyền quản trị hệ thống của bạn đã bị thu hồi."))

        cur_rev = int(layout.published_revision or 0)
        if int(expected_revision or 0) != cur_rev:
            return {
                "status": "conflict",
                "message": (
                    f"Bố cục vừa được cập nhật lên phiên bản v{cur_rev}. "
                    "Vui lòng tải lại lịch sử trước khi khôi phục."
                ),
                "current_revision": cur_rev,
                "updated_by_name": layout.published_by_id.name if layout.published_by_id else "",
                "updated_at": _fmt_dt_local(self.env, layout.published_at),
                "published_config": self._raw_published_config(layout),
            }

        rev_num = int(target_revision or 0)
        rev = self.env["tp.home.layout.revision"].sudo().search([
            ("company_id", "=", company.id),
            ("revision", "=", rev_num),
        ], limit=1)
        if not rev:
            raise ValidationError(self.env._("Không tìm thấy phiên bản bố cục cần khôi phục."))

        raw_cfg = _safe_parse_json(rev.config_json)
        if not raw_cfg:
            raise ValidationError(self.env._("Dữ liệu phiên bản lịch sử không hợp lệ."))

        # Re-validate snapshot against current release/schema; drop items that were later withdrawn
        # only if needed? No — keep strict validation for release guard, stripping items that are
        # currently unreleased/withdrawn/undeveloped so restore never resurrects withdrawn modules.
        release = _release_info(self.env)
        visible_menu_ids = _get_user_visible_menu_ids(self.env, user)
        sanitized = self._strip_disallowed_for_restore(raw_cfg, user, visible_menu_ids, release)
        normalized = validate_and_normalize_layout(
            self.env,
            sanitized,
            user=user,
            allow_existing_keys=_collect_target_keys(sanitized),
        )

        next_rev = cur_rev + 1
        now = fields.Datetime.now()
        summary = f"Khôi phục từ phiên bản v{rev_num}"
        layout.sudo().write({
            "schema_version": SCHEMA_VERSION,
            "published_revision": next_rev,
            "published_config_json": canonical_config_json(normalized),
            "published_by_id": user.id,
            "published_at": now,
            "published_summary": summary,
            "has_draft": False,
            "draft_config_json": False,
            "draft_base_revision": 0,
            "draft_updated_by_id": False,
            "draft_updated_at": False,
        })
        self._record_revision(
            layout,
            normalized,
            user=user,
            action_kind="restore",
            summary=summary,
            source_revision=rev_num,
        )
        self._notify_layout_bus(company, layout, user=user, action_kind="restore")
        return {
            "status": "ok",
            "revision": next_rev,
            "published_config": normalized,
            "layout": filter_layout_for_user(self.env, normalized, user),
            "updated_by_name": user.name or "",
            "updated_at": _fmt_dt_local(self.env, now),
            "summary": summary,
            "history": self._format_history(company, next_rev),
        }

    def _strip_disallowed_for_restore(self, raw_cfg, user, visible_menu_ids, release):
        """Ensure restoring an older snapshot can NEVER resurrect unreleased/withdrawn features."""
        clean_sections = []
        for sec in raw_cfg.get("sections") or []:
            sec_items = []
            for item in sec.get("items") or []:
                if item.get("kind") == "shortcut":
                    st = evaluate_target_status(
                        self.env, item.get("target_key", ""), user, visible_menu_ids, release
                    )["status"]
                    if st not in ("unreleased", "withdrawn", "undeveloped"):
                        sec_items.append(item)
                elif item.get("kind") == "folder":
                    kept_children = []
                    for child in item.get("children") or []:
                        st = evaluate_target_status(
                            self.env, child.get("target_key", ""), user, visible_menu_ids, release
                        )["status"]
                        if st not in ("unreleased", "withdrawn", "undeveloped"):
                            kept_children.append(child)
                    if kept_children:
                        sec_items.append({**item, "children": kept_children})
            clean_sections.append({**sec, "items": sec_items})
        return {**raw_cfg, "sections": clean_sections or default_home_layout_config()["sections"]}

    @api.model
    def reset_to_default(self, expected_revision=0):
        """Reset company layout to canonical default as a NEW revision (previous stays in history)."""
        user, company = self._require_layout_editor(lock=True)
        layout = self._lock_company_layout(company)
        if not user._tp_home_can_edit_layout(company=company, lock=True):
            raise AccessError(self.env._("Quyền quản trị hệ thống của bạn đã bị thu hồi."))

        cur_rev = int(layout.published_revision or 0)
        if int(expected_revision or 0) != cur_rev:
            return {
                "status": "conflict",
                "message": (
                    f"Bố cục vừa được cập nhật lên phiên bản v{cur_rev}. "
                    "Vui lòng tải bản mới nhất trước khi đặt lại mặc định."
                ),
                "current_revision": cur_rev,
                "updated_by_name": layout.published_by_id.name if layout.published_by_id else "",
                "updated_at": _fmt_dt_local(self.env, layout.published_at),
                "published_config": self._raw_published_config(layout),
            }

        default_cfg = default_home_layout_config()
        next_rev = cur_rev + 1
        now = fields.Datetime.now()
        summary = "Khôi phục bố cục mặc định TPD Holding"
        layout.sudo().write({
            "schema_version": SCHEMA_VERSION,
            "published_revision": next_rev,
            "published_config_json": canonical_config_json(default_cfg),
            "published_by_id": user.id,
            "published_at": now,
            "published_summary": summary,
            "has_draft": False,
            "draft_config_json": False,
            "draft_base_revision": 0,
            "draft_updated_by_id": False,
            "draft_updated_at": False,
        })
        self._record_revision(
            layout,
            default_cfg,
            user=user,
            action_kind="reset",
            summary=summary,
        )
        self._notify_layout_bus(company, layout, user=user, action_kind="reset")
        return {
            "status": "ok",
            "revision": next_rev,
            "published_config": default_cfg,
            "layout": filter_layout_for_user(self.env, default_cfg, user),
            "updated_by_name": user.name or "",
            "updated_at": _fmt_dt_local(self.env, now),
            "summary": summary,
            "history": self._format_history(company, next_rev),
        }

    @api.model
    def preview_for_role(self, config, role_profile="current"):
        """Safely simulate visible tiles/folders for standard role profiles WITHOUT impersonating
        any real user's private business data or elevating permissions."""
        user, _company = self._require_layout_editor(lock=False)
        if role_profile not in ("current", "regular_admin", "employee"):
            raise ValidationError(self.env._("Hồ sơ vai trò xem trước không hợp lệ."))

        if role_profile == "current":
            projected = filter_layout_for_user(self.env, config, user)
            return {"role_profile": role_profile, "label": "Admin hệ thống (hiện tại)", "layout": projected}

        # Compute menu visibility purely from group definitions (read-only, zero user data!).
        release = _release_info(self.env)
        base_user_grp = self.env.ref("base.group_user", raise_if_not_found=False)
        full_admin_grp = self.env.ref("tp_admin_delegation.group_full_admin", raise_if_not_found=False)
        sys_grp = self.env.ref("base.group_system", raise_if_not_found=False)

        if role_profile == "employee":
            simulated_groups = base_user_grp.sudo().all_implied_ids | base_user_grp.sudo() if base_user_grp else self.env["res.groups"]
            profile_label = "Nhân viên chuẩn (nhóm Nội bộ cơ bản)"
        else:
            simulated_groups = self.env["res.groups"].sudo()
            for g in (base_user_grp, full_admin_grp, sys_grp):
                if g:
                    simulated_groups |= g.sudo() | g.sudo().all_implied_ids
            profile_label = "Admin nghiệp vụ (phân quyền)"

        sim_group_ids = set(simulated_groups.ids)
        all_menus = self.env["ir.ui.menu"].sudo().search([("active", "=", True)])
        xmlids = all_menus.get_external_id()
        blocked = set(release.get("unreleased_menu_xmlids") or ()) if release.get("is_production") else set()
        sim_visible_ids = set()
        for menu in all_menus:
            xid = xmlids.get(menu.id) or ""
            if xid in blocked:
                continue
            # Exclude System-Admin-only menus from regular_admin & employee simulations
            if role_profile != "current" and xid in ("base.menu_administration", "base.menu_management"):
                if role_profile == "employee":
                    continue
            m_groups = menu.group_ids.ids
            if not m_groups or bool(set(m_groups) & sim_group_ids):
                sim_visible_ids.add(menu.id)

        # Reuse exact projection logic with simulated menu IDs
        projected = self._filter_with_menu_ids(config, user, sim_visible_ids, release)
        return {"role_profile": role_profile, "label": profile_label, "layout": projected}

    def _filter_with_menu_ids(self, config, user, visible_menu_ids, release):
        if not isinstance(config, dict) or not isinstance(config.get("sections"), list):
            config = default_home_layout_config()

        def _proj(item):
            tkey = item.get("target_key") or ""
            ev = evaluate_target_status(self.env, tkey, user, visible_menu_ids, release)
            if ev["status"] != "available":
                return None
            spec = ev["spec"] or {}
            orig_label = spec.get("label") or tkey
            custom_label = item.get("label") or ""
            return {
                "id": item.get("id") or f"item_{tkey}",
                "kind": "shortcut",
                "target_key": tkey,
                "label": custom_label,
                "display_label": custom_label or orig_label,
                "original_label": orig_label,
                "icon": item.get("icon") or "",
                "effective_icon": item.get("icon") or spec.get("icon") or "grid-four",
                "palette": item.get("palette") or "",
                "effective_palette": item.get("palette") or spec.get("palette") or "all-apps",
                "size": item.get("size") or "md",
                "nav_group_key": spec.get("nav_group_key") or "",
                "nav_section_key": spec.get("nav_section_key") or "",
                "menu_xmlid": ev.get("menu_xmlid") or spec.get("menu_xmlid") or "",
            }

        sections = []
        for sec in config.get("sections") or []:
            items = []
            for item in sec.get("items") or []:
                if item.get("kind") == "shortcut":
                    p = _proj(item)
                    if p:
                        items.append(p)
                elif item.get("kind") == "folder":
                    kids = [p for p in (_proj(c) for c in (item.get("children") or [])) if p]
                    if kids:
                        items.append({
                            "id": item.get("id"),
                            "kind": "folder",
                            "label": item.get("label") or "Nhóm ứng dụng",
                            "display_label": item.get("label") or "Nhóm ứng dụng",
                            "icon": item.get("icon") or "",
                            "palette": item.get("palette") or "",
                            "effective_palette": item.get("palette") or kids[0]["effective_palette"],
                            "size": item.get("size") or "md",
                            "visible_count": len(kids),
                            "children": kids,
                        })
            if items:
                sections.append({"id": sec.get("id"), "title": sec.get("title") or "", "items": items})
        return {
            "schema_version": SCHEMA_VERSION,
            "grid": config.get("grid") or default_home_layout_config()["grid"],
            "sections": sections,
            "blocks": config.get("blocks") or default_home_layout_config()["blocks"],
        }


class TpHomeLayoutRevision(models.Model):
    _name = "tp.home.layout.revision"
    _table = "tp_lich_su_bo_cuc_trang_chu"
    _description = "Lịch sử phiên bản bố cục Trang chủ"
    _order = "revision desc, id desc"

    layout_id = fields.Many2one("tp.home.layout", string="Bố cục", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", string="Công ty", required=True, ondelete="cascade", index=True)
    revision = fields.Integer(string="Phiên bản", required=True)
    schema_version = fields.Integer(string="Schema", default=SCHEMA_VERSION, required=True)
    config_json = fields.Text(string="Ảnh chụp cấu hình (JSON)", required=True)
    config_hash = fields.Char(string="SHA-256", size=64, required=True)
    action_kind = fields.Selection(
        [
            ("publish", "Áp dụng"),
            ("restore", "Khôi phục phiên bản"),
            ("reset", "Khôi phục mặc định"),
        ],
        string="Loại thao tác",
        required=True,
        default="publish",
    )
    summary = fields.Char(string="Tóm tắt thay đổi", size=255)
    source_revision = fields.Integer(string="Phiên bản nguồn", default=0)
    created_by_id = fields.Many2one("res.users", string="Người thực hiện", ondelete="set null")
    created_at = fields.Datetime(string="Thời điểm", default=fields.Datetime.now, required=True)

    _company_revision_unique = models.Constraint(
        "UNIQUE(company_id, revision)",
        "Số phiên bản bố cục phải duy nhất trong từng công ty.",
    )

    def _assert_orm_layout_admin(self, lock=False):
        if self.env.su:
            return
        user = self.env.user
        company = user._tp_home_allowed_company() if hasattr(user, "_tp_home_allowed_company") else self.env.company
        if not user._tp_home_can_edit_layout(company=company, lock=lock):
            raise AccessError(
                self.env._("Chỉ Admin tối cao và Admin hệ thống mới được truy cập lịch sử bố cục Trang chủ."),
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._assert_orm_layout_admin(lock=True)
        return super().create(vals_list)

    def write(self, vals):
        self._assert_orm_layout_admin(lock=True)
        return super().write(vals)

    def unlink(self):
        self._assert_orm_layout_admin(lock=True)
        return super().unlink()

    def read(self, fields=None, load="_classic_read"):
        self._assert_orm_layout_admin(lock=False)
        return super().read(fields=fields, load=load)

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        self._assert_orm_layout_admin(lock=False)
        return super()._search(domain, offset=offset, limit=limit, order=order, **kwargs)

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None, **read_kwargs):
        self._assert_orm_layout_admin(lock=False)
        return super().search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order, **read_kwargs)
