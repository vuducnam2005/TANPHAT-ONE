"""CRM-001 P2: a won opportunity must be linked to a TP project."""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class CrmLeadConvert(models.Model):
    _inherit = 'crm.lead'

    tp_service_type_id = fields.Many2one('tp.crm.service.type', string='Loại dịch vụ', index=True)
    # CRM-001 P3: 100 for a won opportunity, 0 otherwise; its average over closed
    # opportunities (won + lost) is the win rate shown in the report.
    tp_win_rate = fields.Float(string='Tỷ lệ thắng (%)', compute='_compute_tp_win_rate', store=True,
        aggregator='avg', digits=(5, 1))

    @api.depends('won_status')
    def _compute_tp_win_rate(self):
        for lead in self:
            lead.tp_win_rate = 100.0 if lead.won_status == 'won' else 0.0

    @api.constrains('stage_id', 'tp_project_id', 'type')
    def _check_tp_won_requires_project(self):
        for lead in self:
            if lead.type == 'opportunity' and lead.stage_id.is_won and not lead.tp_project_id:
                raise ValidationError(self.env._(
                    'Cơ hội Thắng phải gắn dự án. Bấm "Chuyển thành dự án" trên cơ hội.'))

    def _tp_crm_check_convert(self):
        """Who may convert this opportunity. Extended by the KH-KD scope."""
        self.ensure_one()
        self.check_access('write')

    def _tp_crm_can_create_project(self):
        self.ensure_one()
        return self.env.user.has_group('tp_core.group_manager')

    def _tp_crm_create_project(self, name, code, reason):
        """Create the TP project for this opportunity as the current user."""
        self.ensure_one()
        if not self._tp_crm_can_create_project():
            raise AccessError(self.env._('Bạn không có quyền lập dự án mới; hãy chọn dự án có sẵn hoặc nhờ trưởng phòng.'))
        return self.env['project.project'].create({
            'name': name, 'tp_code': code, 'tp_managed': True,
            'company_id': self.company_id.id, 'partner_id': self.partner_id.id,
        })

    def action_tp_crm_open_convert(self):
        self.ensure_one()
        self._tp_crm_check_convert()
        if self.type != 'opportunity' or self.won_status != 'pending' or not self.active:
            raise UserError(self.env._('Chỉ chuyển cơ hội đang diễn ra.'))
        if not self.partner_id:
            raise UserError(self.env._('Chọn khách hàng cho cơ hội trước khi chuyển thành dự án.'))
        wizard = self.env['tp.crm.convert.project'].create({'lead_id': self.id})
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Chuyển thành dự án'),
            'res_model': wizard._name, 'res_id': wizard.id, 'views': [(False, 'form')], 'target': 'new',
        }

    def _tp_crm_mark_won(self, project):
        """Link and win after the caller checked rights; the write itself is privileged
        because KH-KD preparation rights never change the project link directly."""
        self.ensure_one()
        lead = self.sudo()
        lead.write({'tp_project_id': project.id})
        lead.action_set_won()
        lead.message_post(body=self.env._('Đã chuyển thành dự án %(code)s — %(name)s.',
            code=project.sudo().tp_code or '', name=project.sudo().name), subtype_xmlid='mail.mt_note',
            author_id=self.env.user.partner_id.id)
