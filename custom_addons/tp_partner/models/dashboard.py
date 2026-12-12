"""CRM-002 dashboard "Tổng quan Khách hàng & Đối tác" (/app/doi-tac).

Every figure is read with the current user's rights (no sudo when counting). Cards a user may
not see are returned as ``{"access": False}`` without a number, and data reserved to leaders
(evaluations, subcontractors to watch) or to financial grants (contract values) is left out of
the JSON payload itself, not only hidden in the browser.
"""
from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools.safe_eval import safe_eval

from .partner_document import EXPIRY_WARNING_DAYS
from .partner_role import ROLE_CONSULTANT, ROLE_CUSTOMER, ROLE_SUBCONTRACTOR, ROLE_SUPPLIER
from .res_partner import DIRECTORY_CONTEXT, directory_domain

PERIODS = ("month", "quarter", "year", "custom")
KPI_KEYS = ("active", "customer", "subcontractor", "supplier", "documents", "activities")


class PartnerDashboard(models.Model):
    _inherit = "res.partner"

    # ------------------------------------------------------------------ filters
    @api.model
    def _tp_dash_period(self, filters):
        today = fields.Date.context_today(self)
        period = filters.get("period") if filters.get("period") in PERIODS else "month"
        if period == "custom":
            try:
                start = fields.Date.to_date(filters.get("date_from")) or today.replace(day=1)
                end = fields.Date.to_date(filters.get("date_to")) or today
            except ValueError:
                raise UserError(self.env._("Ngày lọc không hợp lệ."))
            if end < start:
                raise UserError(self.env._("Đến ngày phải sau hoặc bằng Từ ngày."))
        elif period == "quarter":
            start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
            end = start + relativedelta(months=3, days=-1)
        elif period == "year":
            start, end = date(today.year, 1, 1), date(today.year, 12, 31)
        else:
            start = today.replace(day=1)
            end = start + relativedelta(months=1, days=-1)
        return period, start, end

    @api.model
    def _tp_dash_owner_mode(self, filters):
        """Viewers: whole directory (no owner filter). Editors: only "Tôi". Leaders: "Tôi" / "Tất cả"."""
        if self._tp_is_manager():
            return "me" if filters.get("owner") == "me" else "all"
        if self._tp_is_editor():
            return "me"
        return None

    @api.model
    def _tp_dash_scope(self, filters):
        domain = directory_domain()
        if filters.get("role_id"):
            domain &= Domain("tp_partner_role_ids", "in", [int(filters["role_id"])])
        if filters.get("state_id"):
            domain &= Domain("state_id", "=", int(filters["state_id"]))
        if self._tp_dash_owner_mode(filters) == "me":
            domain &= Domain("tp_owner_user_id", "=", self.env.uid)
        return domain

    @api.model
    def _tp_dash_kpi_domains(self, filters):
        """Model and domain behind each KPI card (shared by the count and the drill-down)."""
        scope = self._tp_dash_scope(filters)
        today = fields.Date.context_today(self)
        limit = today + timedelta(days=EXPIRY_WARNING_DAYS)
        doc_scope = Domain("partner_id", "any", scope) & Domain("expiry_date", "!=", False)
        return {
            "active": ("res.partner", scope & Domain("tp_cooperation_state", "=", "active")),
            "customer": ("res.partner", scope & Domain("tp_partner_role_ids.code", "=", ROLE_CUSTOMER)),
            "subcontractor": ("res.partner", scope & Domain("tp_partner_role_ids.code", "=", ROLE_SUBCONTRACTOR)),
            "supplier": ("res.partner", scope & Domain("tp_partner_role_ids.code", "in", [ROLE_SUPPLIER, ROLE_CONSULTANT])),
            "documents": ("tp.partner.document", doc_scope & Domain("expiry_date", "<=", limit)),
            "activities": ("mail.activity", Domain([
                ("res_model", "=", "res.partner"), ("date_deadline", "<", today),
                ("res_id", "in", self.search(scope).ids),
            ])),
        }

    @api.model
    def _tp_dash_can(self, key):
        if key in ("documents", "activities"):
            return self._tp_is_editor()
        return True

    # ------------------------------------------------------------------ payload
    @api.model
    def get_tp_partner_dashboard(self, filters=None):
        filters = dict(filters or {})
        self.check_access("read")
        period, start, end = self._tp_dash_period(filters)
        domains = self._tp_dash_kpi_domains(filters)
        editor, manager = self._tp_is_editor(), self._tp_is_manager()
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        scope = self._tp_dash_scope(filters)

        def count(key):
            model, domain = domains[key]
            try:
                return self.env[model].search_count(domain)
            except AccessError:
                return None

        cards = []
        for key in KPI_KEYS:
            if not self._tp_dash_can(key):
                cards.append({"key": key, "access": False})
                continue
            value = count(key)
            card = {"key": key, "access": value is not None, "value": value}
            if key == "active" and value is not None:
                card["new_in_period"] = self.search_count(
                    scope & Domain("create_date", ">=", start_dt) & Domain("create_date", "<", end_dt))
            if key == "documents" and value is not None:
                today = fields.Date.context_today(self)
                card["expired"] = self.env["tp.partner.document"].search_count(
                    domains["documents"][1] & Domain("expiry_date", "<", today))
            cards.append(card)

        total = self.search_count(directory_domain())
        roles = self.env["tp.partner.role"].search([])
        states = self.env["res.country.state"].search(
            [("id", "in", self.search(directory_domain() & Domain("state_id", "!=", False)).state_id.ids)])
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        return {
            "updated_at": now.strftime("%H:%M"),
            "period": {"key": period, "date_from": fields.Date.to_string(start), "date_to": fields.Date.to_string(end)},
            "owner_mode": self._tp_dash_owner_mode(filters),
            "cards": cards,
            "empty": total == 0,
            "rights": {"editor": editor, "manager": manager, "create": editor},
            "options": {
                "roles": [{"id": r.id, "label": r.name, "color": r.color} for r in roles],
                "states": [{"id": s.id, "label": s.name} for s in states],
            },
        }

    # ------------------------------------------------------------------ drill-down
    @api.model
    def action_tp_partner_open_kpi(self, key, filters=None):
        filters = dict(filters or {})
        if key not in KPI_KEYS:
            raise UserError(self.env._("Thẻ không hợp lệ."))
        if not self._tp_dash_can(key):
            raise AccessError(self.env._("Bạn không có quyền xem danh sách này."))
        _model, domain = self._tp_dash_kpi_domains(filters)[key]
        # Each card opens the screen of its sidebar leaf (same filters, role chips and URL),
        # narrowed to exactly the domain that was counted.
        xmlid = {
            "active": "tp_partner.action_partners",
            "customer": "tp_partner.action_partners_customer",
            "subcontractor": "tp_partner.action_partners_subcontractor",
            "supplier": "tp_partner.action_partners_supplier",
            "documents": "tp_partner.action_documents",
            "activities": "tp_partner.action_partner_activities",
        }[key]
        action = self.env["ir.actions.actions"]._for_xml_id(xmlid)
        labels = {
            "active": "Đối tác đang hợp tác", "customer": "Khách hàng / Chủ đầu tư",
            "subcontractor": "Nhà thầu phụ", "supplier": "Nhà cung cấp & Tư vấn",
            "documents": "Hồ sơ năng lực sắp / đã hết hạn", "activities": "Việc cần làm quá hạn",
        }
        context = safe_eval(action.get("context") or "{}", {"uid": self.env.uid})
        for name in list(context):
            if name.startswith("search_default_"):
                del context[name]  # the card domain is already exact
        context[DIRECTORY_CONTEXT] = context.get(DIRECTORY_CONTEXT, key not in ("documents", "activities"))
        action.update({
            "name": labels[key],
            "display_name": labels[key],
            "domain": list(domain),
            "context": context,
            "target": "current",
        })
        action.pop("path", None)
        return action

    @api.model
    def get_tp_partner_role_counts(self, domain=None):
        """Directory header chips: partners per role inside the action scope, read with the user's rights."""
        base = Domain(domain or []) & directory_domain()
        rows = []
        for role in self.env["tp.partner.role"].search([]):
            rows.append({
                "code": role.code, "label": role.name, "color": role.color,
                "count": self.search_count(base & Domain("tp_partner_role_ids", "in", role.ids)),
            })
        return rows
