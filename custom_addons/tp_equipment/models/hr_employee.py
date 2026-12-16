from odoo import _, api, fields, models

from .common import TECH_STATE, check_admin, is_admin


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # Admin-only bridge: the same employee record as HR, never a copy. HR officers do not see it.
    tp_equipment_ids = fields.One2many(
        "maintenance.equipment", "tp_employee_id", "Thiết bị đang giữ", groups="base.group_system",
        domain=[("tp_lifecycle", "!=", "retired")])
    tp_equipment_count = fields.Integer(
        "Số thiết bị đang giữ", compute="_compute_tp_equipment", groups="base.group_system")
    tp_equipment_warning = fields.Char(
        "Cảnh báo thiết bị", compute="_compute_tp_equipment", groups="base.group_system")

    def _compute_tp_equipment(self):
        if not is_admin(self.env):
            for employee in self:
                employee.tp_equipment_count = 0
                employee.tp_equipment_warning = False
            return
        Equipment = self.env["maintenance.equipment"].with_context(active_test=False)
        counts = dict(Equipment._read_group(
            [("tp_employee_id", "in", self.ids), ("tp_lifecycle", "=", "active"),
             ("tp_custody", "in", ("employee", "loan"))],
            ["tp_employee_id"], ["__count"]))
        for employee in self:
            count = counts.get(employee, 0)
            employee.tp_equipment_count = count
            warning = False
            if count and not employee.active:
                warning = _("Nhân viên đã nghỉ / lưu trữ nhưng còn giữ %s thiết bị: lập phiếu thu hồi.", count)
            elif count and employee.sudo().departure_date:
                warning = _("Nhân viên có ngày nghỉ việc và còn giữ %s thiết bị: lập phiếu thu hồi trước ngày nghỉ.",
                            count)
            employee.tp_equipment_warning = warning

    def action_tp_open_equipment(self):
        check_admin(self.env)
        self.ensure_one()
        # All records linked to this HR employee (any lifecycle), not only the active users scope.
        action = self.env["ir.actions.act_window"]._for_xml_id("tp_equipment.action_equipment_all_records")
        action.update({
            "name": _("Thiết bị của %s", self.name),
            "domain": [("tp_employee_id", "=", self.id)],
            "context": {"tp_filter_profile": "equipment", "tp_eq_leaf": "tp_equipment.menu_equipment_records",
                        "active_test": False},
        })
        return action


class ResUsersMyEquipment(models.Model):
    _inherit = "res.users"

    @api.model
    def tp_get_my_equipment(self):
        """Self-service read of ONLY the logged-in user's own assigned equipment (EQUIP-REDESIGN-001 / 8.7).

        Strictly synced with the same authoritative filter as tp.request.tp_my_equipment_options().
        Never exposes stock, other employees' equipment, QR tokens, purchase values or warehouse access.
        """
        user = self.env.user
        if not user or user.share or not user.active:
            return {"items": [], "requests": [], "can_open_request": False}
        employee = user._tp_main_employee() if hasattr(user, "_tp_main_employee") else False
        if not employee:
            return {"items": [], "requests": [], "can_open_request": "tp.request" in self.env}
        equipments = self.env["maintenance.equipment"].sudo().search([
            ("tp_employee_id", "=", employee.id),
            ("tp_custody", "in", ("employee", "loan")),
            ("tp_lifecycle", "=", "active"),
            ("company_id", "=", self.env.company.id),
        ], order="tp_code, id")
        tech_labels = dict(TECH_STATE)
        items = []
        MoveLine = self.env["tp.equipment.move.line"].sudo()
        for eq in equipments:
            last_line = MoveLine.search([
                ("equipment_id", "=", eq.id),
                ("to_employee_id", "=", employee.id),
                ("state", "=", "done"),
            ], order="id desc", limit=1)
            received_date = ""
            if last_line and last_line.move_id.date:
                received_date = last_line.move_id.date.strftime("%d/%m/%Y")
            items.append({
                "id": eq.id,
                "code": eq.tp_code or "",
                "name": eq.name or "",
                "category_name": eq.category_id.name if eq.category_id else "",
                "brand_model": " · ".join(p for p in (eq.tp_brand, eq.model) if p),
                "short_config": eq.tp_short_config or "",
                "custody": eq.tp_custody,
                "custody_label": _("Đang mượn") if eq.tp_custody == "loan" else _("Đang sử dụng"),
                "technical_state": eq.tp_technical_state,
                "technical_state_label": tech_labels.get(eq.tp_technical_state, ""),
                "received_date": received_date,
                "handover_code": last_line.move_id.name if last_line else "",
            })

        req_rows = []
        can_open_request = "tp.request" in self.env
        if can_open_request:
            Req = self.env["tp.request"].sudo(False)
            if Req.has_access("read"):
                state_labels = dict(Req._fields["approval_state"]._description_selection(self.env))
                exec_labels = dict(Req._fields["execution_state"]._description_selection(self.env))
                kind_labels = dict(Req._fields["handler_kind"]._description_selection(self.env))
                reqs = Req.search([
                    ("requester_user_id", "=", user.id),
                    ("company_id", "=", self.env.company.id),
                    ("handler_kind", "in", ("equipment_assign", "equipment_swap", "equipment_repair", "equipment_purchase")),
                ], order="id desc", limit=10)
                for rec in reqs:
                    req_rows.append({
                        "id": rec.id,
                        "code": rec.code or "",
                        "title": rec.title or "",
                        "kind_label": kind_labels.get(rec.handler_kind, ""),
                        "approval_state": rec.approval_state,
                        "approval_label": state_labels.get(rec.approval_state, ""),
                        "execution_state": rec.execution_state,
                        "execution_label": exec_labels.get(rec.execution_state, "") if rec.execution_state != "not_applicable" else "",
                        "date": rec.submitted_at.strftime("%d/%m/%Y") if rec.submitted_at else (
                            rec.create_date.strftime("%d/%m/%Y") if rec.create_date else ""
                        ),
                    })
        return {
            "items": items,
            "requests": req_rows,
            "can_open_request": can_open_request,
        }

    @api.model
    def tp_get_my_profile(self):
        res = super().tp_get_my_profile()
        if isinstance(res, dict) and res.get("has_employee"):
            res["my_equipment"] = self.tp_get_my_equipment()
        return res
