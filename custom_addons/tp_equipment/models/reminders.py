"""In-app warranty, maintenance deadline and overdue-loan reminders (EQUIP-REDESIGN-001 / 8.3).

* Uses real dates stored on equipment, repairs and completed loan moves — never fabricates dates.
* Configurable thresholds stored in ir.config_parameter (editable by System Admin only).
* Deduplicated in ``tp.equipment.reminder.log`` so daily cron runs never spam duplicate alerts.
* Strictly in-app notifications for active system admins only (mail_notify_noemail=True, ZERO external email).
"""
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .common import (
    ADMIN_GROUP,
    check_admin,
    is_system_admin,
    notify_equipment_updated,
)

PARAM_ENABLED = "tp_equipment.reminders_enabled"
PARAM_WARRANTY_DAYS = "tp_equipment.warranty_warning_days"
PARAM_MAINT_DAYS = "tp_equipment.maintenance_warning_days"
PARAM_LOAN_OVERDUE = "tp_equipment.loan_overdue_enabled"

REMINDER_KINDS = [
    ("warranty_expiring", "Bảo hành sắp hết"),
    ("warranty_expired", "Bảo hành đã hết"),
    ("repair_due", "Sửa chữa / bảo trì sắp đến hạn"),
    ("repair_overdue", "Sửa chữa / bảo trì quá hạn"),
    ("loan_overdue", "Thiết bị cho mượn quá hạn trả"),
]


def _int_param(env, key, default, low, high):
    raw = env["ir.config_parameter"].sudo().get_str(key, str(default))
    try:
        val = int(raw)
    except (TypeError, ValueError):
        val = default
    return max(low, min(high, val))


def _bool_param(env, key, default=True):
    raw = env["ir.config_parameter"].sudo().get_str(key, "1" if default else "0")
    return str(raw).strip().lower() not in ("0", "false", "no", "off", "")


class TpEquipmentReminderLog(models.Model):
    _name = "tp.equipment.reminder.log"
    _table = "tp_nhat_ky_nhac_thiet_bi"
    _description = "Nhật ký nhắc việc Kho thiết bị (chống trùng)"
    _order = "notified_at desc, id desc"

    company_id = fields.Many2one("res.company", "Công ty", required=True, index=True, ondelete="cascade")
    kind = fields.Selection(REMINDER_KINDS, "Loại nhắc", required=True, index=True)
    res_model = fields.Char("Model", required=True, index=True)
    res_id = fields.Integer("ID bản ghi", required=True, index=True)
    ref_date = fields.Date("Ngày mốc hạn", required=True, index=True)
    summary = fields.Char("Nội dung nhắc", required=True)
    notified_at = fields.Datetime("Thời điểm ghi nhận", default=fields.Datetime.now, readonly=True)

    _dedup_unique = models.UniqueIndex(
        "(company_id, kind, res_model, res_id, ref_date)",
        "Cảnh báo này đã được ghi nhận cho mốc ngày tương ứng.",
    )


class TpEquipmentReminderService(models.AbstractModel):
    _name = "tp.equipment.reminder.service"
    _description = "Dịch vụ cảnh báo hạn bảo hành, bảo trì và trả mượn thiết bị"

    @api.model
    def get_config(self):
        check_admin(self.env, self.env["tp.equipment.dashboard"])
        return {
            "enabled": _bool_param(self.env, PARAM_ENABLED, True),
            "warranty_warning_days": _int_param(self.env, PARAM_WARRANTY_DAYS, 30, 1, 365),
            "maintenance_warning_days": _int_param(self.env, PARAM_MAINT_DAYS, 7, 1, 180),
            "loan_overdue_enabled": _bool_param(self.env, PARAM_LOAN_OVERDUE, True),
            "can_edit": is_system_admin(self.env),
        }

    @api.model
    def save_config(self, vals):
        if not is_system_admin(self.env):
            raise AccessError(_("Chỉ Admin hệ thống mới được thay đổi cấu hình nhắc việc Kho thiết bị."))
        if not isinstance(vals, dict):
            raise ValidationError(_("Dữ liệu cấu hình không hợp lệ."))
        icp = self.env["ir.config_parameter"].sudo()
        if "enabled" in vals:
            icp.set_str(PARAM_ENABLED, "1" if vals["enabled"] else "0")
        if "warranty_warning_days" in vals:
            try:
                days = int(vals["warranty_warning_days"])
            except (TypeError, ValueError) as exc:
                raise ValidationError(_("Số ngày nhắc trước hạn bảo hành phải là số nguyên.")) from exc
            if days < 1 or days > 365:
                raise ValidationError(_("Số ngày nhắc trước hạn bảo hành phải từ 1 đến 365 ngày."))
            icp.set_str(PARAM_WARRANTY_DAYS, str(days))
        if "maintenance_warning_days" in vals:
            try:
                mdays = int(vals["maintenance_warning_days"])
            except (TypeError, ValueError) as exc:
                raise ValidationError(_("Số ngày nhắc trước hạn bảo trì/sửa chữa phải là số nguyên.")) from exc
            if mdays < 1 or mdays > 180:
                raise ValidationError(_("Số ngày nhắc trước hạn bảo trì/sửa chữa phải từ 1 đến 180 ngày."))
            icp.set_str(PARAM_MAINT_DAYS, str(mdays))
        if "loan_overdue_enabled" in vals:
            icp.set_str(PARAM_LOAN_OVERDUE, "1" if vals["loan_overdue_enabled"] else "0")
        notify_equipment_updated(self.env, kind="config")
        return self.get_config()

    @api.model
    def collect_alerts(self, company_ids=None, extra_equipment_domain=None):
        """Return real-date alerts respecting caller access & active companies."""
        check_admin(self.env, self.env["tp.equipment.dashboard"])
        cfg = self.get_config()
        cids = list(company_ids) if company_ids else list(self.env.companies.ids)
        today = fields.Date.context_today(self)
        alerts = []

        # 1. Warranty expiring / recently expired (strictly real tp_warranty_end)
        warranty_days = cfg["warranty_warning_days"]
        eq_dom = [
            ("company_id", "in", cids),
            ("tp_lifecycle", "=", "active"),
            ("tp_warranty_end", "!=", False),
            ("tp_warranty_end", "<=", fields.Date.to_string(today + timedelta(days=warranty_days))),
        ]
        if extra_equipment_domain:
            eq_dom = eq_dom + list(extra_equipment_domain)
        Equipment = self.env["maintenance.equipment"]
        if Equipment.has_access("read"):
            for eq in Equipment.search(eq_dom, order="tp_warranty_end asc, id asc", limit=50):
                days_left = (eq.tp_warranty_end - today).days
                if days_left < 0:
                    # Only surface expired within last 90 days to avoid endless ancient noise
                    if days_left < -90:
                        continue
                    kind = "warranty_expired"
                    priority = "medium"
                    title = _("Bảo hành đã hết %s ngày", abs(days_left))
                else:
                    kind = "warranty_expiring"
                    priority = "high" if days_left <= 7 else "medium"
                    title = _("Bảo hành còn %s ngày", days_left)
                alerts.append({
                    "kind": kind,
                    "priority": priority,
                    "title": title,
                    "target_label": eq.display_name,
                    "due_date": fields.Date.to_string(eq.tp_warranty_end),
                    "due_display": eq.tp_warranty_end.strftime("%d/%m/%Y"),
                    "res_model": "maintenance.equipment",
                    "res_id": eq.id,
                    "company_id": eq.company_id.id,
                    "action_label": _("Mở thiết bị"),
                })

        # 2. Repair / maintenance deadlines (strictly real tp_deadline)
        maint_days = cfg["maintenance_warning_days"]
        Repair = self.env["maintenance.request"]
        if Repair.has_access("read"):
            rep_dom = [
                ("company_id", "in", cids),
                ("tp_state", "in", ("new", "in_progress", "vendor")),
                ("tp_deadline", "!=", False),
                ("tp_deadline", "<=", fields.Date.to_string(today + timedelta(days=maint_days))),
            ]
            for req in Repair.search(rep_dom, order="tp_deadline asc, id asc", limit=50):
                days_left = (req.tp_deadline - today).days
                if days_left < 0:
                    kind = "repair_overdue"
                    priority = "high"
                    title = _("Sửa chữa / bảo trì quá hạn %s ngày", abs(days_left))
                else:
                    kind = "repair_due"
                    priority = "medium"
                    title = _("Sửa chữa / bảo trì đến hạn sau %s ngày", days_left)
                alerts.append({
                    "kind": kind,
                    "priority": priority,
                    "title": title,
                    "target_label": f"{req.tp_code or ''} · {req.equipment_id.display_name or req.name}".strip(" ·"),
                    "due_date": fields.Date.to_string(req.tp_deadline),
                    "due_display": req.tp_deadline.strftime("%d/%m/%Y"),
                    "res_model": "maintenance.request",
                    "res_id": req.id,
                    "company_id": req.company_id.id,
                    "action_label": _("Mở phiếu sửa"),
                })

        # 3. Overdue loans (completed loan moves whose equipment is still on loan past expected_return_date)
        Move = self.env["tp.equipment.move"]
        if cfg["loan_overdue_enabled"] and Move.has_access("read"):
            loan_moves = Move.search([
                ("company_id", "in", cids),
                ("move_type", "=", "loan"),
                ("state", "=", "done"),
                ("reversed_by_id", "=", False),
                ("expected_return_date", "!=", False),
                ("expected_return_date", "<", fields.Date.to_string(today)),
            ], order="expected_return_date asc, id asc", limit=50)
            for move in loan_moves:
                still_loaned = move.line_ids.equipment_id.filtered(
                    lambda e: e.tp_lifecycle == "active" and e.tp_custody == "loan"
                )
                if not still_loaned:
                    continue
                overdue_days = (today - move.expected_return_date).days
                holder = move.target_employee_id.name or move.target_employee_name or _("Người mượn")
                alerts.append({
                    "kind": "loan_overdue",
                    "priority": "high",
                    "title": _("Quá hạn trả mượn %s ngày (%s thiết bị)", overdue_days, len(still_loaned)),
                    "target_label": f"{move.name} · {holder}",
                    "due_date": fields.Date.to_string(move.expected_return_date),
                    "due_display": move.expected_return_date.strftime("%d/%m/%Y"),
                    "res_model": "tp.equipment.move",
                    "res_id": move.id,
                    "company_id": move.company_id.id,
                    "action_label": _("Mở phiếu mượn"),
                })

        return alerts

    @api.model
    def run_reminders(self, company_ids=None):
        """Post deduplicated in-app notifications to active system admins. Never sends external email."""
        if not self.env.su and not is_system_admin(self.env):
            raise AccessError(_("Chỉ Admin hệ thống mới được chạy kiểm tra nhắc việc."))
        if not _bool_param(self.env, PARAM_ENABLED, True):
            return {"created": 0, "skipped_disabled": True}
        companies = (
            self.env["res.company"].sudo().browse(company_ids)
            if company_ids
            else self.env["res.company"].sudo().search([])
        )
        Log = self.env["tp.equipment.reminder.log"].sudo()
        admin_group = self.env.ref(ADMIN_GROUP, raise_if_not_found=False)
        created = 0
        for company in companies:
            alerts = self.sudo().with_company(company).collect_alerts(company_ids=[company.id])
            if not alerts:
                continue
            admin_users = self.env["res.users"].sudo().search([
                ("active", "=", True),
                ("share", "=", False),
                ("all_group_ids", "in", admin_group.ids),
                ("company_ids", "in", [company.id]),
            ]) if admin_group else self.env["res.users"]
            partner_ids = admin_users.mapped("partner_id").ids
            for item in alerts:
                ref_date = fields.Date.to_date(item["due_date"])
                exists = Log.search([
                    ("company_id", "=", company.id),
                    ("kind", "=", item["kind"]),
                    ("res_model", "=", item["res_model"]),
                    ("res_id", "=", item["res_id"]),
                    ("ref_date", "=", ref_date),
                ], limit=1)
                if exists:
                    continue
                summary = f"{item['title']} — {item['target_label']}"
                Log.create({
                    "company_id": company.id,
                    "kind": item["kind"],
                    "res_model": item["res_model"],
                    "res_id": item["res_id"],
                    "ref_date": ref_date,
                    "summary": summary[:250],
                })
                created += 1
                record = self.env[item["res_model"]].sudo().browse(item["res_id"]).exists()
                if record and hasattr(record, "message_post") and partner_ids:
                    html = Markup("<p><strong>%s</strong> — %s (Hạn: %s)</p>") % (
                        escape(item["title"]),
                        escape(item["target_label"]),
                        escape(item["due_display"]),
                    )
                    # Strictly in-app internal notification; mail_notify_noemail=True prevents any external email.
                    record.with_context(
                        mail_notify_noemail=True,
                        mail_post_autofollow=False,
                    ).message_post(
                        body=html,
                        subject=_("Nhắc việc Kho thiết bị: %s", item["title"]),
                        partner_ids=partner_ids,
                        message_type="notification",
                        subtype_xmlid="mail.mt_note",
                    )
        if created:
            notify_equipment_updated(self.env, kind="reminders", company_ids=companies.ids)
        return {"created": created, "skipped_disabled": False}
