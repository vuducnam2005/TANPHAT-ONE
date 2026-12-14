from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class CrmConvertProject(models.TransientModel):
    _name = 'tp.crm.convert.project'
    _table = 'tp_tam_chuyen_co_hoi_thanh_du_an'
    _description = 'Chuyển cơ hội thành dự án'

    lead_id = fields.Many2one('crm.lead', required=True, readonly=True, ondelete='cascade')
    partner_id = fields.Many2one(related='lead_id.partner_id', string='Khách hàng')
    company_id = fields.Many2one(related='lead_id.company_id')
    mode = fields.Selection([('link', 'Chọn dự án có sẵn'), ('create', 'Lập dự án mới')],
        string='Cách gắn', required=True, default='link')
    can_create = fields.Boolean(compute='_compute_can_create')
    project_id = fields.Many2one('project.project', string='Dự án',
        domain="[('tp_managed', '=', True), ('company_id', '=', company_id), ('partner_id', 'child_of', commercial_partner_id)]")
    commercial_partner_id = fields.Many2one(related='lead_id.partner_id.commercial_partner_id')
    name = fields.Char(string='Tên dự án')
    code = fields.Char(string='Mã dự án')
    reason = fields.Text(string='Ghi chú')

    @api.depends('lead_id')
    def _compute_can_create(self):
        for wizard in self:
            wizard.can_create = bool(wizard.lead_id) and wizard.lead_id._tp_crm_can_create_project()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for wizard in records:
            wizard.lead_id._tp_crm_check_convert()
            if not wizard.name:
                wizard.name = wizard.lead_id.name
        return records

    def action_confirm(self):
        self.ensure_one()
        lead = self.lead_id
        lead._tp_crm_check_convert()
        if lead.type != 'opportunity' or lead.won_status != 'pending' or not lead.active:
            raise UserError(self.env._('Chỉ chuyển cơ hội đang diễn ra.'))
        if not lead.partner_id:
            raise UserError(self.env._('Chọn khách hàng cho cơ hội trước khi chuyển thành dự án.'))
        if self.mode == 'create':
            if not (self.name or '').strip() or not (self.code or '').strip():
                raise ValidationError(self.env._('Cần mã và tên dự án.'))
            project = lead._tp_crm_create_project(self.name.strip(), self.code.strip(),
                (self.reason or '').strip() or self.env._('Chuyển từ cơ hội CRM: %s', lead.name))
        else:
            project = self.project_id
            if not project:
                raise ValidationError(self.env._('Chọn dự án để gắn.'))
            # Linking needs read access to the project as the current user.
            project.check_access('read')
            if not project.tp_managed or project.company_id != lead.company_id:
                raise AccessError(self.env._('Dự án phải là dự án TP cùng công ty.'))
        lead._tp_crm_mark_won(project)
        return {'type': 'ir.actions.act_window_close'}
