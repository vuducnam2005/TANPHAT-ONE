from odoo import api, fields, models
from odoo.exceptions import AccessError

TP_DEPARTMENT_KINDS = [
    ('standard', 'Thông thường'),
    ('virtual', 'Phòng ảo'),
]

_DEPARTMENT_ORG_FIELDS = frozenset({
    'name', 'tp_code', 'tp_department_kind', 'manager_id',
    'parent_id', 'company_id', 'active', 'tp_sequence',
})


class HrDepartment(models.Model):
    _inherit = 'hr.department'

    tp_code = fields.Char(string='Mã phòng ban Tân Phát', copy=False, index=True)
    tp_department_kind = fields.Selection(
        TP_DEPARTMENT_KINDS,
        string='Loại phòng ban',
        default='standard',
        required=True,
        index=True,
        tracking=True,
        help='Phân loại phòng ban thông thường hoặc phòng ảo. Phòng ảo dùng chung cơ cấu nhân sự, trưởng phòng, chấm công và phê duyệt như phòng ban thông thường.',
    )
    tp_is_virtual = fields.Boolean(
        string='Là phòng ảo',
        compute='_compute_tp_is_virtual',
        store=True,
        index=True,
    )

    _tp_company_code_unique = models.Constraint(
        'UNIQUE(company_id, tp_code)', 'Mã phòng ban phải là duy nhất trong cùng một công ty.',
    )

    @api.depends('tp_department_kind')
    def _compute_tp_is_virtual(self):
        for dept in self:
            dept.tp_is_virtual = dept.tp_department_kind == 'virtual'

    def _tp_check_department_manage_access(self):
        if self.env.su:
            return
        user = self.env.user
        if (
            user.has_group('hr.group_hr_user')
            or user.has_group('tp_core.group_manager')
            or user.has_group('base.group_system')
        ):
            return
        raise AccessError(self.env._(
            'Chỉ cán bộ Nhân sự hoặc Quản trị viên mới được tạo, chỉnh sửa cơ cấu hoặc đổi loại phòng ban.',
        ))

    @api.model_create_multi
    def create(self, vals_list):
        self._tp_check_department_manage_access()
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) & _DEPARTMENT_ORG_FIELDS:
            self._tp_check_department_manage_access()
        old_mgr_users = self.sudo().mapped('manager_id.user_id') if ('manager_id' in vals and 'bus.bus' in self.env) else self.env['res.users']
        res = super().write(vals)
        if 'manager_id' in vals and 'bus.bus' in self.env:
            new_mgr_users = self.sudo().mapped('manager_id.user_id') | self.env.user
            bus = self.env['bus.bus'].sudo()
            for u in (old_mgr_users | new_mgr_users).filtered(lambda usr: usr.active and not usr.share):
                bus._sendone(u, 'tp_request/updated', {'event': 'org_manager_changed'})
        return res

    def unlink(self):
        self._tp_check_department_manage_access()
        return super().unlink()
