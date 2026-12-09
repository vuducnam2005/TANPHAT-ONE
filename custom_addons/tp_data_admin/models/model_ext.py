"""Trash flags on the adapted models (DATA-ADMIN-001).

Two kinds of hiding, chosen per model so business results never move:
- ``_search`` filter (behaves like ``active``) for pure logs and requests with no effect; the
  records disappear from every list, count and x2many, as a trashed record should.
- display-only filter (``web_search_read`` + the custom history payloads) for rows that are still
  sources of truth: attendance corrections (latest approved decision, anti-ENTI override, sessions)
  and import batches (source coverage). Business code keeps reading them unchanged.
"""
from odoo import api, fields, models
from odoo.fields import Domain

from odoo.exceptions import UserError

from .common import DATA_ADMIN, CONTEXT_KEY, can_manage, data_admin, include_trashed


def _not_trashed(domain, field_name='tp_trashed'):
    return Domain.AND([Domain(domain or []), Domain(field_name, '=', False)])


class _SearchHiddenMixin(models.AbstractModel):
    _name = 'tp.data.admin.hidden.mixin'
    _description = 'Ẩn bản ghi đã vào thùng rác khỏi mọi tìm kiếm'

    tp_trashed = fields.Boolean('Trong thùng rác', default=False, readonly=True, copy=False, index=True)

    def _search(self, domain, offset=0, limit=None, order=None, *, active_test=True, bypass_access=False):
        if active_test and not include_trashed(self.env):
            domain = _not_trashed(domain)
        return super()._search(domain, offset, limit, order, active_test=active_test, bypass_access=bypass_access)


class _DisplayHiddenMixin(models.AbstractModel):
    _name = 'tp.data.admin.display.mixin'
    _description = 'Ẩn bản ghi đã vào thùng rác khỏi màn hình danh sách'

    _tp_hidden_field = 'tp_trashed'

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        if not include_trashed(self.env):
            domain = _not_trashed(domain, self._tp_hidden_field)
        return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order,
                                       count_limit=count_limit)

    @api.model
    def web_read_group(self, domain, groupby=(), aggregates=(), limit=None, offset=0, order=None, **kwargs):
        if not include_trashed(self.env):
            domain = _not_trashed(domain, self._tp_hidden_field)
        return super().web_read_group(domain, groupby, aggregates, limit=limit, offset=offset, order=order, **kwargs)


# ----------------------------------------------------------------- attendance
class AttendanceCorrectionTrash(models.Model):
    _name = 'tp.hr.attendance.correction'
    _inherit = ['tp.hr.attendance.correction', 'tp.data.admin.display.mixin']
    _tp_hidden_field = 'tp_history_hidden'

    tp_history_hidden = fields.Boolean(
        'Đã ẩn khỏi lịch sử (thùng rác)', default=False, readonly=True, copy=False, index=True,
        help='Chỉ ẩn dòng lịch sử hiển thị; phiếu vẫn là nguồn hiệu lực nếu đã duyệt (giờ công, chống ENTI khôi phục).',
    )
    tp_admin_note = fields.Text('Ghi chú quản trị', readonly=True, copy=False,
                                help='Ghi chú của Admin hệ thống; không thay đổi giờ công.')
    tp_admin_note_by_id = fields.Many2one('res.users', 'Người ghi chú quản trị', readonly=True, copy=False)
    tp_admin_note_at = fields.Datetime('Thời điểm ghi chú quản trị', readonly=True, copy=False)

    @api.model
    def tp_admin_edit_info(self, employee_id, work_date):
        res = super().tp_admin_edit_info(employee_id, work_date)
        ids = [item['id'] for item in res.get('history') or []]
        if ids and not include_trashed(self.env):
            hidden = set(self.sudo().search([('id', 'in', ids), ('tp_history_hidden', '=', True)]).ids)
            res['history'] = [item for item in res['history'] if item['id'] not in hidden]
        return res

    @api.model
    def tp_admin_delete_day(self, employee_id, work_date, reason, operation_token=False, expected_digest=False):
        res = super().tp_admin_delete_day(employee_id, work_date, reason, operation_token=operation_token,
                                          expected_digest=expected_digest)
        if self.env.context.get('_tp_data_admin_skip_entry') is not DATA_ADMIN and res.get('id'):
            # Deletions made from the attendance screens also land in the trash (undo available there).
            self.env['tp.data.admin']._tp_record_day_deletion(res, reason)
        return res


class AttendanceDayTrash(models.Model):
    _inherit = 'tp.hr.attendance.day'

    @api.model
    def tp_my_attendance(self, params=None):
        res = super().tp_my_attendance(params)
        rows = res.get('rows') if isinstance(res, dict) else None
        if not rows or include_trashed(self.env):
            return res
        ids = {item['id'] for row in rows for item in (row.get('requests') or []) if item.get('id')}
        if ids:
            hidden = set(self.env['tp.hr.attendance.correction'].sudo().search(
                [('id', 'in', list(ids)), ('tp_history_hidden', '=', True)]).ids)
            if hidden:
                for row in rows:
                    row['requests'] = [item for item in row.get('requests') or [] if item.get('id') not in hidden]
        return res


class AttendanceLogTrash(models.Model):
    _name = 'tp.hr.attendance.log'
    _inherit = ['tp.hr.attendance.log', 'tp.data.admin.hidden.mixin']


class AttendanceResolutionTrash(models.Model):
    _name = 'tp.hr.attendance.resolution'
    _inherit = ['tp.hr.attendance.resolution', 'tp.data.admin.hidden.mixin']


class AttendanceBatchTrash(models.Model):
    _name = 'tp.hr.attendance.batch'
    _inherit = ['tp.hr.attendance.batch', 'tp.data.admin.display.mixin']

    tp_trashed = fields.Boolean('Trong thùng rác', default=False, readonly=True, copy=False, index=True,
                                help='Chỉ ẩn khỏi "Lịch sử nhập Excel"; độ phủ nguồn và phiên công không đổi.')


# ----------------------------------------------------------------- requests
class RequestHistoryTrash(models.Model):
    _name = 'tp.request.history'
    _inherit = ['tp.request.history', 'tp.data.admin.hidden.mixin']


class RequestTrash(models.Model):
    _name = 'tp.request'
    _inherit = ['tp.request', 'tp.data.admin.hidden.mixin']

    @api.model
    def tp_attendance_requests_data(self, mode='mine', params=None):
        # "Xóa" on each row of "Yêu cầu chấm công": shown to live System Admins only; the wizard re-checks.
        data = super().tp_attendance_requests_data(mode, params)
        allowed = can_manage(self.env)
        for row in data.get('rows') or []:
            row['can_admin_delete'] = allowed
        return data

    @api.model
    def tp_admin_open_delete(self, request_id):
        """Open the trash wizard for one row of "Yêu cầu chấm công".

        An attendance-correction request is the 1-1 projection of its correction, so it is trashed through
        the correction (which hides both together); any other request is trashed as itself.
        """
        if not can_manage(self.env):
            raise UserError(self.env._('Chỉ Admin hệ thống tối cao và Admin hệ thống được xóa đơn.'))
        rec = self.sudo().browse(int(request_id)).exists()
        if not rec:
            raise UserError(self.env._('Đơn không còn tồn tại hoặc đã nằm trong thùng rác.'))
        if rec.attendance_correction_id:
            target = ('tp.hr.attendance.correction', rec.attendance_correction_id.id)
        else:
            target = ('tp.request', rec.id)
        return self.env['tp.data.admin.wizard'].tp_open(target[0], [target[1]], 'trash')


__all__ = ['data_admin', 'CONTEXT_KEY']
