"""Trash entries and the immutable data-administration audit log (DATA-ADMIN-001)."""
import json
import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.modules import module as odoo_module

from .common import OPERATIONS, can_manage, is_data_admin

_logger = logging.getLogger(__name__)

TRASH_STATES = [
    ('trashed', 'Trong thùng rác'),
    ('restored', 'Đã khôi phục'),
    ('purged', 'Đã xóa vĩnh viễn'),
]
MECHANISMS = [
    ('archive', 'Lưu trữ (ẩn bằng trạng thái hoạt động)'),
    ('hide', 'Ẩn khỏi màn hình (giữ nguyên hiệu lực nghiệp vụ)'),
    ('clear_day', 'Xóa công ngày (phiếu xóa công chống đồng bộ khôi phục)'),
    ('direct', 'Xóa vĩnh viễn trực tiếp'),
]
RESULTS = [('ok', 'Thành công'), ('noop', 'Đã xử lý trước đó (thử lại)'), ('denied', 'Bị từ chối'), ('error', 'Lỗi')]


class DataTrash(models.Model):
    _name = 'tp.data.trash'
    _table = 'tp_thung_rac_du_lieu'
    _description = 'Thùng rác dữ liệu nghiệp vụ'
    _order = 'deleted_at desc, id desc'
    _rec_name = 'display_label'

    display_label = fields.Char('Bản ghi', compute='_compute_display_label')
    res_model = fields.Char('Mã loại dữ liệu', required=True, readonly=True, index=True)
    res_id = fields.Integer('ID bản ghi', required=True, readonly=True, index=True)
    model_label = fields.Char('Loại dữ liệu', readonly=True, index=True)
    module_label = fields.Char('Phân hệ', readonly=True, index=True)
    res_code = fields.Char('Mã', readonly=True, index=True)
    res_name = fields.Char('Tên / mô tả', readonly=True)
    company_id = fields.Many2one('res.company', 'Công ty', readonly=True, index=True)
    mechanism = fields.Selection(MECHANISMS, 'Cơ chế', readonly=True, required=True)
    state = fields.Selection(TRASH_STATES, 'Trạng thái', readonly=True, required=True, default='trashed', index=True)
    deleted_by_id = fields.Many2one('res.users', 'Người xóa', readonly=True, index=True, ondelete='restrict')
    deleted_at = fields.Datetime('Thời điểm xóa', readonly=True, index=True)
    reason = fields.Text('Lý do xóa', readonly=True)
    impact = fields.Text('Ảnh hưởng đã xem trước', readonly=True)
    restored_by_id = fields.Many2one('res.users', 'Người khôi phục', readonly=True, ondelete='restrict')
    restored_at = fields.Datetime('Thời điểm khôi phục', readonly=True)
    restore_reason = fields.Text('Lý do khôi phục', readonly=True)
    purged_by_id = fields.Many2one('res.users', 'Người xóa vĩnh viễn', readonly=True, ondelete='restrict')
    purged_at = fields.Datetime('Thời điểm xóa vĩnh viễn', readonly=True)
    purge_reason = fields.Text('Lý do xóa vĩnh viễn', readonly=True)
    preserved_ref = fields.Char('Nguồn bảo toàn hiệu lực', readonly=True,
                                help='Bản ghi nguồn chuẩn đã tiếp nhận hiệu lực trước khi xóa vĩnh viễn.')
    detail = fields.Json('Định danh và chi tiết kỹ thuật', readonly=True)
    detail_text = fields.Text('Chi tiết', compute='_compute_detail_text')
    version = fields.Integer('Phiên bản', default=1, readonly=True)
    can_restore = fields.Boolean('Có thể khôi phục', compute='_compute_actions')
    can_purge = fields.Boolean('Có thể xóa vĩnh viễn', compute='_compute_actions')

    _one_trashed = models.UniqueIndex(
        "(res_model, res_id) WHERE state = 'trashed'",
        'Bản ghi này đã nằm trong thùng rác.',
    )

    @api.depends('model_label', 'res_code', 'res_name')
    def _compute_display_label(self):
        for entry in self:
            entry.display_label = ' · '.join(p for p in (entry.model_label, entry.res_code, entry.res_name) if p) or entry.res_model

    @api.depends('detail')
    def _compute_detail_text(self):
        for entry in self:
            entry.detail_text = json.dumps(entry.detail or {}, ensure_ascii=False, indent=2, default=str)

    @api.depends('state', 'res_model')
    @api.depends_context('uid')
    def _compute_actions(self):
        from .adapters import get_adapter_class
        for entry in self:
            klass = get_adapter_class(entry.res_model)
            live = entry.state == 'trashed' and bool(klass)
            entry.can_restore = live and klass.can_restore
            entry.can_purge = live and klass.can_purge

    @api.model_create_multi
    def create(self, vals_list):
        if not is_data_admin(self):
            raise AccessError(self.env._('Thùng rác chỉ được ghi qua thao tác quản trị dữ liệu đã kiểm quyền.'))
        return super().create(vals_list)

    def write(self, vals):
        if not is_data_admin(self):
            raise AccessError(self.env._('Thùng rác chỉ được cập nhật qua thao tác Khôi phục / Xóa vĩnh viễn.'))
        return super().write(vals)

    def unlink(self):
        raise AccessError(self.env._('Không xóa dấu vết thùng rác; bản ghi đã xóa vĩnh viễn vẫn giữ dòng nhật ký.'))

    def copy(self, default=None):
        raise AccessError(self.env._('Không nhân bản dòng thùng rác.'))

    # ------------------------------------------------------------ UI entry points
    def _tp_open_wizard(self, operation):
        return self.env['tp.data.admin.wizard'].tp_open('tp.data.trash', self.ids, operation)

    def action_open_restore(self):
        return self._tp_open_wizard('restore')

    def action_open_purge(self):
        return self._tp_open_wizard('purge')

    def action_open_record(self):
        self.ensure_one()
        from .adapters import get_adapter_class
        from .common import INCLUDE_TRASHED, require_manage
        require_manage(self.env, self.company_id or self.env.company)
        klass = get_adapter_class(self.res_model)
        if self.state == 'purged' or not klass or not klass.openable:
            return self.env['tp.data.admin.wizard']._tp_notify(
                self.env._('Bản ghi gốc không còn để mở (đã xóa vĩnh viễn hoặc là bảng tổng hợp).'), 'warning')
        record = self.env[self.res_model].sudo().with_context(active_test=False, **{INCLUDE_TRASHED: True}).browse(self.res_id).exists()
        if not record:
            return self.env['tp.data.admin.wizard']._tp_notify(self.env._('Bản ghi gốc không còn tồn tại.'), 'warning')
        return {
            'type': 'ir.actions.act_window', 'res_model': self.res_model, 'res_id': self.res_id,
            'views': [[False, 'form']], 'target': 'current',
            'context': {'active_test': False, INCLUDE_TRASHED: True, 'create': False},
        }


class DataAdminLog(models.Model):
    _name = 'tp.data.admin.log'
    _table = 'tp_nhat_ky_quan_tri_du_lieu'
    _description = 'Nhật ký quản trị dữ liệu (bất biến)'
    _order = 'id desc'

    acted_at = fields.Datetime('Thời điểm', readonly=True, required=True, default=fields.Datetime.now, index=True)
    actor_id = fields.Many2one('res.users', 'Người thao tác', readonly=True, required=True, ondelete='restrict', index=True)
    actor_tier = fields.Char('Cấp quản trị lúc thao tác', readonly=True)
    operation = fields.Selection(OPERATIONS + [('preview', 'Xem trước'), ('undo_day', 'Hoàn tác xóa công')],
                                 'Thao tác', readonly=True, required=True, index=True)
    res_model = fields.Char('Mã loại dữ liệu', readonly=True, index=True)
    model_label = fields.Char('Loại dữ liệu', readonly=True)
    res_ids = fields.Char('ID bản ghi', readonly=True)
    record_count = fields.Integer('Số bản ghi', readonly=True)
    company_id = fields.Many2one('res.company', 'Công ty', readonly=True, index=True)
    reason = fields.Text('Lý do', readonly=True)
    result = fields.Selection(RESULTS, 'Kết quả', readonly=True, required=True, index=True)
    message = fields.Text('Thông điệp', readonly=True)
    operation_key = fields.Char('Mã thao tác', readonly=True, index=True)
    detail = fields.Json('Chi tiết (không chứa bí mật)', readonly=True)
    detail_text = fields.Text('Chi tiết', compute='_compute_detail_text')

    @api.depends('detail')
    def _compute_detail_text(self):
        for log in self:
            log.detail_text = json.dumps(log.detail or {}, ensure_ascii=False, indent=2, default=str)

    @api.model_create_multi
    def create(self, vals_list):
        if not is_data_admin(self):
            raise AccessError(self.env._('Nhật ký quản trị dữ liệu chỉ được ghi tự động.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(self.env._('Nhật ký quản trị dữ liệu là bất biến.'))

    def unlink(self):
        raise AccessError(self.env._('Nhật ký quản trị dữ liệu là bất biến, không được xóa.'))

    @api.model
    def _tp_actor_tier(self):
        user = self.env['res.users'].browse(self.env.uid).sudo()
        try:
            return user._tp_admin_tier()
        except Exception:  # noqa: BLE001 - audit must never break on tier labelling
            return 'user'

    @api.model
    def _tp_failure(self, operation, res_model, ids, reason, message, operation_key=False, company=None):
        """Record a refused/failed attempt in its own cursor so it survives the caller's rollback."""
        if not can_manage(self.env, self.env.companies):
            # Never let unauthorised callers fill the admin log; their denial is still raised to them
            # and leaves a server-side trace (no reason text, no payload).
            _logger.warning('DATA-ADMIN-001: refused %s on %s (%s records) for uid %s',
                            operation, res_model, len(ids or []), self.env.uid)
            return
        if getattr(odoo_module, 'current_test', None):
            # Tests run inside one rolled-back transaction: a side cursor could not see synthetic actors.
            return
        try:
            with self.env.registry.cursor() as cr:
                cr.execute(
                    """INSERT INTO tp_nhat_ky_quan_tri_du_lieu
                       (acted_at, actor_id, actor_tier, operation, res_model, res_ids, record_count, company_id,
                        reason, result, message, operation_key, create_uid, create_date, write_uid, write_date)
                       VALUES (now() at time zone 'UTC', %s, %s, %s, %s, %s, %s, %s, %s, 'error', %s, %s, %s,
                               now() at time zone 'UTC', %s, now() at time zone 'UTC')""",
                    [self.env.uid, self._tp_actor_tier(), operation, res_model, json.dumps(list(ids or [])[:200]),
                     len(ids or []), (company or self.env.company).id, (reason or '')[:2000], (message or '')[:2000],
                     operation_key or None, self.env.uid, self.env.uid],
                )
        except Exception as error:  # noqa: BLE001
            _logger.warning('DATA-ADMIN-001: could not record failed attempt: %s', error)
