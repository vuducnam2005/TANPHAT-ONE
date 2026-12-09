from odoo import Command, api, fields, models
from odoo.exceptions import AccessError


def _clean_text(value):
    if value is False or value is None:
        return False
    text = str(value).strip()
    return text or False


class ResCompany(models.Model):
    _inherit = 'res.company'

    tp_shared_work_address = fields.Char(
        string='Đơn vị / Địa chỉ dùng chung công ty',
        help='Thông tin nơi làm việc hoặc địa chỉ dùng chung cho toàn bộ nhân sự và địa điểm thuộc công ty này.',
    )

    def _tp_can_edit_shared_work_address(self, user=None):
        user = user or self.env.user
        if self.env.su:
            return True
        if not user or not user.active or user.share:
            return False
        if not (
            user.has_group('hr.group_hr_manager')
            or user.has_group('base.group_erp_manager')
            or user.has_group('base.group_system')
        ):
            return False
        if hasattr(user, '_tp_is_system_admin') and user._tp_is_system_admin():
            return True
        if hasattr(user, '_tp_is_granted_admin') and user._tp_is_granted_admin():
            return True
        return user.has_group('hr.group_hr_manager') or user.has_group('base.group_system')

    def _tp_notify_work_info_bus(self):
        if 'bus.bus' not in self.env or not self:
            return
        Users = self.env['res.users'].sudo()
        bus = self.env['bus.bus'].sudo()
        for company in self:
            recipients = Users.search([
                ('active', '=', True),
                ('share', '=', False),
                ('company_ids', 'in', [company.id]),
            ])
            for user in recipients:
                bus._sendone(
                    user,
                    'tp_organization/work_info_updated',
                    {
                        'company_id': company.id,
                    },
                )

    def write(self, vals):
        vals = dict(vals)
        shared_updated = 'tp_shared_work_address' in vals
        if shared_updated:
            vals['tp_shared_work_address'] = _clean_text(vals.get('tp_shared_work_address'))
            if not self.env.su:
                for company in self:
                    if company not in self.env.companies or not company._tp_can_edit_shared_work_address():
                        raise AccessError(
                            self.env._('Chỉ Quản lý nhân sự hoặc Quản trị viên mới được sửa thông tin dùng chung của công ty.')
                        )
        res = super().write(vals)
        if shared_updated:
            self._tp_notify_work_info_bus()
        return res

    @api.model
    def tp_update_shared_work_address(self, company_id, value):
        company = self.browse(int(company_id or self.env.company.id)).exists()
        if not company or company not in self.env.companies:
            raise AccessError(self.env._('Công ty không nằm trong phạm vi quyền hiện tại.'))
        if not company._tp_can_edit_shared_work_address():
            raise AccessError(
                self.env._('Chỉ Quản lý nhân sự hoặc Quản trị viên mới được sửa thông tin dùng chung của công ty.')
            )
        cleaned = _clean_text(value)
        if (company.tp_shared_work_address or False) != cleaned:
            company.sudo().write({'tp_shared_work_address': cleaned})
        return {
            'company_id': company.id,
            'shared_work_address': company.tp_shared_work_address or '',
        }


class HrWorkLocation(models.Model):
    _inherit = 'hr.work.location'

    # Keep ORM compatibility with core field without forcing a res.partner contact dropdown on UI.
    address_id = fields.Many2one(required=False)
    tp_specific_address = fields.Char(
        string='Địa chỉ cụ thể địa điểm',
        help='Địa chỉ riêng của địa điểm / văn phòng này (ví dụ: cơ sở Hà Nội hoặc TP.HCM). Không đồng bộ chéo sang địa điểm khác.',
    )
    tp_company_shared_address = fields.Char(
        string='Thông tin đơn vị / địa chỉ dùng chung công ty',
        compute='_compute_tp_company_shared_address',
        inverse='_inverse_tp_company_shared_address',
        search='_search_tp_company_shared_address',
        store=False,
        help='Lấy từ một nguồn chuẩn duy nhất cấp công ty. Lưu một lần để đồng bộ cho mọi nhân sự và địa điểm cùng công ty.',
    )
    tp_can_edit_shared_address = fields.Boolean(
        compute='_compute_tp_can_edit_shared_address',
        store=False,
    )
    tp_effective_address = fields.Char(
        string='Địa chỉ hiển thị',
        compute='_compute_tp_effective_address',
        store=False,
    )
    tp_legacy_address_review = fields.Boolean(
        string='Cần kiểm tra địa chỉ cũ',
        default=False,
    )
    tp_legacy_address_note = fields.Char(
        string='Ghi chú địa chỉ cũ cần rà soát',
    )

    @api.depends('company_id', 'company_id.tp_shared_work_address')
    def _compute_tp_company_shared_address(self):
        allowed = set(self.env.companies.ids)
        for rec in self:
            comp = rec.company_id or self.env.company
            if comp and (self.env.su or comp.id in allowed):
                rec.tp_company_shared_address = comp.tp_shared_work_address or ''
            else:
                rec.tp_company_shared_address = ''

    def _inverse_tp_company_shared_address(self):
        for rec in self:
            comp = rec.company_id or self.env.company
            if not comp or (not self.env.su and comp not in self.env.companies):
                raise AccessError(self.env._('Không được chỉnh sửa thông tin dùng chung ngoài phạm vi công ty.'))
            if not comp._tp_can_edit_shared_work_address():
                raise AccessError(
                    self.env._('Chỉ Quản lý nhân sự hoặc Quản trị viên mới được sửa thông tin dùng chung của công ty.')
                )
            new_val = _clean_text(rec.tp_company_shared_address)
            old_val = _clean_text(comp.tp_shared_work_address)
            if new_val != old_val:
                comp.sudo().write({'tp_shared_work_address': new_val})

    def _search_tp_company_shared_address(self, operator, value):
        return [('company_id.tp_shared_work_address', operator, value)]

    @api.depends('company_id')
    def _compute_tp_can_edit_shared_address(self):
        for rec in self:
            comp = rec.company_id or self.env.company
            rec.tp_can_edit_shared_address = bool(comp and comp._tp_can_edit_shared_work_address())

    @api.depends('company_id.tp_shared_work_address', 'tp_specific_address', 'location_type')
    def _compute_tp_effective_address(self):
        for rec in self:
            shared = _clean_text(rec.company_id.tp_shared_work_address) if rec.company_id else False
            specific = _clean_text(rec.tp_specific_address) if rec.location_type != 'home' else False
            parts = [p for p in (shared, specific) if p]
            rec.tp_effective_address = ' — '.join(parts) if parts else False

    def _tp_notify_work_info_bus(self):
        self.mapped('company_id')._tp_notify_work_info_bus()

    @api.model_create_multi
    def create(self, vals_list):
        cleaned_list = []
        for vals in vals_list:
            item = dict(vals)
            comp = self.env['res.company'].browse(item.get('company_id') or self.env.company.id)
            if not comp._tp_can_edit_shared_work_address():
                raise AccessError(self.env._('Bạn không có quyền tạo nơi làm việc.'))
            if not item.get('address_id') and comp.partner_id:
                item['address_id'] = comp.partner_id.id
            if 'tp_specific_address' in item:
                item['tp_specific_address'] = _clean_text(item['tp_specific_address'])
            cleaned_list.append(item)
        records = super().create(cleaned_list)
        records._tp_notify_work_info_bus()
        return records

    def write(self, vals):
        vals = dict(vals)
        if not self.env.su:
            for rec in self:
                if not rec.company_id._tp_can_edit_shared_work_address():
                    raise AccessError(self.env._('Bạn không có quyền chỉnh sửa nơi làm việc.'))
        if 'tp_specific_address' in vals:
            vals['tp_specific_address'] = _clean_text(vals['tp_specific_address'])
            vals.setdefault('tp_legacy_address_review', False)
            vals.setdefault('tp_legacy_address_note', False)
        if 'address_id' in vals and not vals['address_id']:
            # Never nullify required legacy core joins unexpectedly without fallback company partner
            for rec in self:
                if not rec.address_id and rec.company_id.partner_id:
                    vals['address_id'] = rec.company_id.partner_id.id
                    break
        res = super().write(vals)
        if set(vals) & {'name', 'location_type', 'location_number', 'tp_specific_address', 'tp_company_shared_address', 'active'}:
            self._tp_notify_work_info_bus()
        return res

    @api.model
    def _tp_migrate_legacy_work_locations(self):
        """Idempotent backfill: extract genuine non-person legacy addresses and flag person-linked anomalies without guessing."""
        locations = self.sudo().with_context(active_test=False).search([], order='id asc')
        Employee = self.env['hr.employee'].sudo().with_context(active_test=False)
        Users = self.env['res.users'].sudo().with_context(active_test=False)
        for loc in locations:
            if _clean_text(loc.tp_specific_address):
                continue
            partner = loc.address_id
            company_partner = loc.company_id.partner_id
            if not partner or partner == company_partner:
                continue
            is_person = bool(
                Users.search_count([('partner_id', '=', partner.id)])
                or Employee.search_count(['|', ('work_contact_id', '=', partner.id), ('user_partner_id', '=', partner.id)])
            )
            if is_person:
                if not loc.tp_legacy_address_review:
                    loc.write({
                        'tp_legacy_address_review': True,
                        'tp_legacy_address_note': (
                            f'Địa chỉ cũ đang trỏ tới liên hệ cá nhân ({partner.name}). '
                            'Quản trị viên cần kiểm tra và nhập lại địa chỉ văn bản đúng.'
                        ),
                    })
                continue
            parts = [_clean_text(p) for p in (partner.street, partner.street2, partner.city)]
            addr_text = ', '.join([p for p in parts if p]) or _clean_text(partner.name)
            if addr_text and addr_text != _clean_text(loc.company_id.name):
                loc.write({
                    'tp_specific_address': addr_text,
                    'tp_legacy_address_review': False,
                    'tp_legacy_address_note': False,
                })
        return True


def _compute_employee_work_address_mixin(records, env):
    allowed = set(env.companies.ids)
    for rec in records:
        comp = rec.company_id
        if comp and comp.id not in allowed and not env.su:
            rec.tp_company_work_address = False
            rec.tp_work_location_address = False
            rec.tp_work_address_display = False
            continue
        shared = _clean_text(comp.tp_shared_work_address) if comp else False
        loc = rec.work_location_id
        specific = False
        if loc and loc.location_type != 'home' and (not loc.company_id or loc.company_id == comp):
            specific = _clean_text(loc.tp_specific_address)
        rec.tp_company_work_address = shared or False
        rec.tp_work_location_address = specific or False
        parts = [p for p in (shared, specific) if p]
        rec.tp_work_address_display = ' — '.join(parts) if parts else False


class HrVersion(models.Model):
    _inherit = 'hr.version'

    # Decouple work_location_id picker from legacy partner address_id matching while preserving company scope.
    work_location_id = fields.Many2one(
        domain="[('company_id', 'in', [False, company_id])]",
    )
    tp_company_work_address = fields.Char(
        string='Thông tin dùng chung công ty',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_company_work_address',
        store=False,
    )
    tp_work_location_address = fields.Char(
        string='Địa chỉ địa điểm',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_work_location_address',
        store=False,
    )
    tp_work_address_display = fields.Char(
        string='Địa chỉ làm việc',
        compute='_compute_tp_work_address_fields',
        store=False,
    )

    @api.depends(
        'company_id',
        'company_id.tp_shared_work_address',
        'work_location_id',
        'work_location_id.tp_specific_address',
        'work_location_id.location_type',
    )
    def _compute_tp_work_address_fields(self):
        _compute_employee_work_address_mixin(self, self.env)

    def _search_tp_company_work_address(self, operator, value):
        return [('company_id.tp_shared_work_address', operator, value)]

    def _search_tp_work_location_address(self, operator, value):
        return [('work_location_id.tp_specific_address', operator, value)]


class HrEmployeeWorkAddress(models.Model):
    _inherit = 'hr.employee'

    tp_company_work_address = fields.Char(
        string='Thông tin dùng chung công ty',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_company_work_address',
        store=False,
        readonly=True,
    )
    tp_work_location_address = fields.Char(
        string='Địa chỉ địa điểm',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_work_location_address',
        store=False,
        readonly=True,
    )
    tp_work_address_display = fields.Char(
        string='Địa chỉ làm việc',
        compute='_compute_tp_work_address_fields',
        store=False,
        readonly=True,
    )

    @api.depends(
        'company_id',
        'company_id.tp_shared_work_address',
        'work_location_id',
        'work_location_id.tp_specific_address',
        'work_location_id.location_type',
    )
    def _compute_tp_work_address_fields(self):
        _compute_employee_work_address_mixin(self, self.env)

    def _search_tp_company_work_address(self, operator, value):
        return [('company_id.tp_shared_work_address', operator, value)]

    def _search_tp_work_location_address(self, operator, value):
        return [('work_location_id.tp_specific_address', operator, value)]


class HrEmployeePublicWorkAddress(models.Model):
    _inherit = 'hr.employee.public'

    tp_company_work_address = fields.Char(
        string='Thông tin dùng chung công ty',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_company_work_address',
        store=False,
        readonly=True,
    )
    tp_work_location_address = fields.Char(
        string='Địa chỉ địa điểm',
        compute='_compute_tp_work_address_fields',
        search='_search_tp_work_location_address',
        store=False,
        readonly=True,
    )
    tp_work_address_display = fields.Char(
        string='Địa chỉ làm việc',
        compute='_compute_tp_work_address_fields',
        store=False,
        readonly=True,
    )

    @api.depends(
        'company_id',
        'company_id.tp_shared_work_address',
        'work_location_id',
        'work_location_id.tp_specific_address',
        'work_location_id.location_type',
    )
    def _compute_tp_work_address_fields(self):
        _compute_employee_work_address_mixin(self, self.env)

    def _search_tp_company_work_address(self, operator, value):
        return [('company_id.tp_shared_work_address', operator, value)]

    def _search_tp_work_location_address(self, operator, value):
        return [('work_location_id.tp_specific_address', operator, value)]
