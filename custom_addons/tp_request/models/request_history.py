# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from .request_common import HISTORY_ACTIONS, INTERNAL, is_internal

AUDIT_SOURCES = [
    ('ui', 'Giao diện web'),
    ('api', 'RPC / API'),
    ('bridge', 'Liên thông nghiệp vụ'),
    ('system', 'Hệ thống / Cron'),
]

VERSION_KINDS = [
    ('baseline_migration', 'Ảnh chụp baseline nâng cấp'),
    ('submit', 'Gửi phê duyệt'),
    ('resubmit', 'Gửi lại sau bổ sung'),
    ('recall', 'Trước khi rút về sửa'),
    ('edit', 'Phiên bản chỉnh sửa'),
]

TYPE_HISTORY_ACTIONS = [
    ('create', 'Tạo loại đề nghị'),
    ('save_draft', 'Lưu bản nháp cấu hình'),
    ('publish', 'Phát hành phiên bản cấu hình'),
    ('toggle_active', 'Bật / tắt mẫu đề nghị'),
]


class TpRequestHistory(models.Model):
    _name = 'tp.request.history'
    _table = 'tp_lich_su_yeu_cau'
    _description = 'Lịch sử bất biến của hồ sơ đề nghị'
    _order = 'created_at desc, id desc'

    request_id = fields.Many2one('tp.request', string='Hồ sơ', required=True, ondelete='cascade', index=True, readonly=True)
    company_id = fields.Many2one(related='request_id.company_id', store=True, index=True, readonly=True)
    created_at = fields.Datetime(string='Thời điểm', required=True, default=fields.Datetime.now, readonly=True, index=True)
    actor_id = fields.Many2one('res.users', string='Người thao tác', required=True, ondelete='restrict', readonly=True)
    actor_name = fields.Char(string='Tên người thao tác', required=True, readonly=True)
    actor_role_context = fields.Char(string='Vai trò thao tác', readonly=True)
    represented_user_id = fields.Many2one('res.users', string='Thay mặt cho', ondelete='restrict', readonly=True)
    delegation_ref_id = fields.Integer(string='Mã bản ghi ủy quyền', readonly=True)
    action = fields.Selection(HISTORY_ACTIONS, string='Hành động', required=True, readonly=True, index=True)
    state_before = fields.Char(string='Trạng thái trước', readonly=True)
    state_after = fields.Char(string='Trạng thái sau', readonly=True)
    step_name = fields.Char(string='Bước duyệt', readonly=True)
    note = fields.Text(string='Ý kiến / lý do', readonly=True)
    request_version = fields.Integer(string='Phiên bản', readonly=True)
    content_version = fields.Integer(string='Phiên bản nội dung', readonly=True)
    submission_cycle = fields.Integer(string='Chu kỳ duyệt', readonly=True)
    source = fields.Selection(AUDIT_SOURCES, string='Nguồn', default='ui', readonly=True)
    changes_summary = fields.Char(string='Tóm tắt thay đổi', readonly=True)
    change_ids = fields.One2many('tp.request.history.change', 'history_id', string='Chi tiết thay đổi trường', readonly=True)
    result_ref = fields.Char(string='Chứng từ / mã kết quả', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not is_internal(self):
            raise AccessError(_('Lịch sử hồ sơ chỉ được ghi tự động qua thao tác nghiệp vụ.'))
        return super().create(vals_list)

    def write(self, vals):
        # Allow attaching immutable change rows only inside the exact internal creation pass
        if is_internal(self) and set(vals) <= {'changes_summary', 'change_ids', 'content_version', 'submission_cycle'}:
            return super().write(vals)
        raise AccessError(_('Lịch sử phê duyệt là bất biến, không được chỉnh sửa.'))

    def unlink(self):
        if self.env.su and self.env.context.get('_tp_request_cascade_draft') is INTERNAL:
            return super().unlink()
        raise AccessError(_('Lịch sử phê duyệt là bất biến, không được xóa ngay cả với Admin.'))


class TpRequestHistoryChange(models.Model):
    _name = 'tp.request.history.change'
    _table = 'tp_chi_tiet_lich_su_yeu_cau'
    _description = 'Chi tiết thay đổi từng trường dữ liệu của đề nghị'
    _order = 'history_id, id'

    history_id = fields.Many2one('tp.request.history', string='Bản ghi lịch sử', required=True,
                                 ondelete='cascade', index=True, readonly=True)
    request_id = fields.Many2one(related='history_id.request_id', store=True, index=True, readonly=True)
    company_id = fields.Many2one(related='history_id.company_id', store=True, index=True, readonly=True)
    field_name = fields.Char(string='Mã trường', required=True, readonly=True)
    field_label = fields.Char(string='Tên trường', required=True, readonly=True)
    field_type = fields.Char(string='Kiểu trường', default='char', readonly=True)
    old_value_json = fields.Text(string='Giá trị trước (JSON)', readonly=True)
    new_value_json = fields.Text(string='Giá trị sau (JSON)', readonly=True)
    old_display = fields.Text(string='Giá trị trước', readonly=True)
    new_display = fields.Text(string='Giá trị sau', readonly=True)
    added_display = fields.Char(string='Đã thêm', readonly=True)
    removed_display = fields.Char(string='Đã bỏ', readonly=True)
    is_sensitive_money = fields.Boolean(default=False, readonly=True)
    is_project_field = fields.Boolean(default=False, readonly=True)
    project_before_id = fields.Integer(default=0, readonly=True)
    project_after_id = fields.Integer(default=0, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not is_internal(self):
            raise AccessError(_('Chi tiết thay đổi chỉ được ghi tự động qua nhật ký hệ thống.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Chi tiết thay đổi lịch sử là bất biến, không được chỉnh sửa.'))

    def unlink(self):
        if self.env.su and self.env.context.get('_tp_request_cascade_draft') is INTERNAL:
            return super().unlink()
        raise AccessError(_('Chi tiết thay đổi lịch sử là bất biến, không được xóa.'))


class TpRequestVersion(models.Model):
    _name = 'tp.request.version'
    _table = 'tp_phien_ban_yeu_cau'
    _description = 'Bản chụp phiên bản bất biến của hồ sơ đề nghị'
    _order = 'version_number desc, submission_cycle desc, id desc'

    request_id = fields.Many2one('tp.request', string='Hồ sơ', required=True, ondelete='cascade', index=True, readonly=True)
    company_id = fields.Many2one(related='request_id.company_id', store=True, index=True, readonly=True)
    version_number = fields.Integer(string='Phiên bản nội dung', required=True, default=1, readonly=True)
    submission_cycle = fields.Integer(string='Chu kỳ phê duyệt', required=True, default=0, readonly=True)
    version_kind = fields.Selection(VERSION_KINDS, string='Loại bản chụp', required=True, default='submit', readonly=True)
    created_at = fields.Datetime(string='Thời điểm tạo bản chụp', required=True, default=fields.Datetime.now, readonly=True, index=True)
    created_by_id = fields.Many2one('res.users', string='Người tạo bản chụp', required=True, ondelete='restrict', readonly=True)
    created_by_name = fields.Char(string='Tên người tạo', required=True, readonly=True)
    reason = fields.Text(string='Ghi chú / lý do', readonly=True)
    title_snap = fields.Char(string='Tiêu đề lúc chụp', readonly=True)
    approval_state_snap = fields.Char(string='Trạng thái lúc chụp', readonly=True)
    content_snapshot_json = fields.Text(string='Ảnh chụp nội dung (JSON)', required=True, readonly=True)
    schema_snapshot_json = fields.Text(string='Ảnh chụp biểu mẫu (JSON)', readonly=True)
    route_snapshot_json = fields.Text(string='Ảnh chụp tuyến duyệt (JSON)', readonly=True)
    participants_snapshot_json = fields.Text(string='Người tham gia (JSON)', readonly=True)
    attachment_manifest_json = fields.Text(string='Danh sách tệp đính kèm (JSON)', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not is_internal(self):
            raise AccessError(_('Phiên bản tài liệu chỉ được tạo tự động qua quy trình lưu / gửi / nâng cấp.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Ảnh chụp phiên bản tài liệu là bất biến, không được chỉnh sửa.'))

    def unlink(self):
        if self.env.su and self.env.context.get('_tp_request_cascade_draft') is INTERNAL:
            return super().unlink()
        raise AccessError(_('Ảnh chụp phiên bản tài liệu là bất biến, không được xóa.'))


class TpRequestTypeHistory(models.Model):
    _name = 'tp.request.type.history'
    _table = 'tp_lich_su_loai_yeu_cau'
    _description = 'Lịch sử thay đổi cấu hình mẫu yêu cầu phê duyệt'
    _order = 'created_at desc, id desc'

    type_id = fields.Many2one('tp.request.type', string='Loại đề nghị', required=True, ondelete='cascade', index=True, readonly=True)
    company_id = fields.Many2one(related='type_id.company_id', store=True, index=True, readonly=True)
    config_version = fields.Integer(string='Phiên bản cấu hình', default=1, readonly=True)
    published_version = fields.Integer(string='Phiên bản phát hành', default=1, readonly=True)
    action = fields.Selection(TYPE_HISTORY_ACTIONS, string='Thao tác', required=True, readonly=True)
    created_at = fields.Datetime(string='Thời điểm', required=True, default=fields.Datetime.now, readonly=True)
    actor_id = fields.Many2one('res.users', string='Người thực hiện', required=True, ondelete='restrict', readonly=True)
    actor_name = fields.Char(string='Tên người thực hiện', required=True, readonly=True)
    note = fields.Text(string='Ghi chú', readonly=True)
    changes_summary = fields.Char(string='Tóm tắt thay đổi', readonly=True)
    changes_json = fields.Text(string='Chi tiết thay đổi (JSON)', readonly=True)
    snapshot_json = fields.Text(string='Bản chụp cấu hình (JSON)', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not is_internal(self):
            raise AccessError(_('Nhật ký cấu hình chỉ được ghi tự động qua Quản trị cấu hình.'))
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Nhật ký thay đổi cấu hình là bất biến.'))

    def unlink(self):
        raise AccessError(_('Không được xóa nhật ký thay đổi cấu hình.'))
