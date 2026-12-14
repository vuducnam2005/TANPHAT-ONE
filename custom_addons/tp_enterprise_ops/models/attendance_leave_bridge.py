# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""J3: Approved Leave / Business Trip -> Attendance Summary Bridge (Mandatory Case #12) & Disabled-by-default Field Checkin Schema."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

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


class TpFieldCheckin(models.Model):
    """Prepared schema for optional Field GPS/Selfie check-in (strictly disabled until company policy enables it)."""
    _name = 'tp.field.checkin'
    _table = 'tp_cham_cong_hien_truong'
    _description = 'Chấm công hiện trường GPS/Selfie (chờ kích hoạt theo quy chế)'
    _order = 'checkin_at desc, id desc'

    company_id = fields.Many2one('res.company', required=True, default=lambda s: s.env.company, index=True)
    employee_id = fields.Many2one('hr.employee', required=True, ondelete='restrict', index=True)
    project_id = fields.Many2one('project.project', string='Dự án hiện trường', ondelete='set null')
    checkin_at = fields.Datetime(required=True, default=fields.Datetime.now, readonly=True)
    latitude = fields.Float(digits=(10, 7), readonly=True)
    longitude = fields.Float(digits=(10, 7), readonly=True)
    selfie_attachment_id = fields.Many2one(
        'ir.attachment',
        ondelete='restrict',
        readonly=True,
        help='Tách biệt hoàn toàn khỏi ảnh đại diện hồ sơ nhân sự (image_1920) và sinh trắc học.',
    )
    note = fields.Char(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        enabled = self.env['ir.config_parameter'].sudo().get_str('tp_attendance.field_gps_enabled') == '1'
        if not enabled:
            raise UserError(_(
                'Chức năng thu thập GPS/Selfie hiện trường đang tắt mặc định cho đến khi công ty ban hành quy chế bảo mật dữ liệu vị trí & thời hạn lưu trữ.',
            ))
        return super().create(vals_list)
