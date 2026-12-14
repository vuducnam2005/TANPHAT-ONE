# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""J3: Approved Leave / Business Trip -> Attendance Summary Bridge (Mandatory Case #12).

The disabled-by-default GPS/Selfie field check-in model (tp.field.checkin) was removed by DB-CONSOLIDATE-001
(company decision 2026-12-14); migration 20.0.1.3.0 drops its empty table."""
from odoo import api, models

from odoo.addons.tp_hr_attendance.models.attendance_logic import dates_between


class TpAttendanceDayLeaveBridge(models.Model):
    _inherit = 'tp.hr.attendance.day'

    @api.model
    def _tp_approved_request_days(self, company, employee_ids, start, end):
        """Return dict {(employee_id, date): handler_kind} for approved HR_LEAVE / HR_BUSINESS_TRIP in tp.request."""
        if not employee_ids or 'tp.request' not in self.env:
            return {}
        reqs = self.env['tp.request'].sudo().search([
            ('company_id', '=', company.id),
            ('requester_employee_id', 'in', list(employee_ids)),
            ('handler_kind', 'in', ('leave_request', 'business_trip')),
            ('approval_state', '=', 'approved'),
            ('leave_date_from', '<=', end),
            ('leave_date_to', '>=', start),
        ])
        mapping = {}
        for req in reqs:
            emp_id = req.requester_employee_id.id
            d_first = max(req.leave_date_from, start)
            d_last = min(req.leave_date_to, end)
            for d in dates_between(d_first, d_last):
                mapping[emp_id, d] = req.handler_kind
        return mapping

    @api.model
    def _tp_leave_days(self, company, employee_ids, start, end):
        """Delegate to tp_hr_attendance's single authoritative leave loader (supports full + half-day)."""
        return super()._tp_leave_days(company, employee_ids, start, end)

    @api.model
    def _tp_presence(self, company, employee_ids, start, end, today):
        """Delegate to tp_hr_attendance's single authoritative presence calculator (full/half-day leave + late arrival).

        Preserves Mandatory Case #12 invariants without double-overwriting half-day leaves or mutating raw punches.
        """
        result, has_leave = super()._tp_presence(company, employee_ids, start, end, today)
        return result, bool(has_leave or ('tp.request' in self.env))
