"""CRM-001 P2: KH-KD scope for the CRM pipeline actions (lost, convert to project)."""
from odoo import api, models
from odoo.exceptions import AccessError

from .opportunity_access import OpportunityMoney
from .workspace import _INTERNAL

CREATE_EMPTY = frozenset({'activity_ids', 'lead_properties', 'lost_reason_id', 'utm_reference'})


class Opportunity(models.Model):
    _inherit = 'crm.lead'

    @api.model_create_multi
    def create(self, vals_list):
        # Native CRM forms send these empty on every create; empty values carry no data.
        if not self.env.su and self._kd_scoped():
            vals_list = [{k: v for k, v in vals.items() if not (k in CREATE_EMPTY and not v)} for vals in vals_list]
        return super().create(vals_list)

    def _tp_crm_check_convert(self):
        super()._tp_crm_check_convert()
        if not self.env.su and self._kd_scoped():
            # Owner in a KH-KD team, or the department HEAD; never another member's opportunity.
            self._kd_require('prepare')

    def _tp_crm_can_create_project(self):
        return super()._tp_crm_can_create_project() or bool(
            not self.tp_project_id and self.team_id.kd_department_id and self._kd_head())

    def _tp_crm_create_project(self, name, code, reason):
        if self.env.user.has_group('tp_core.group_manager') or not self._tp_crm_can_create_project():
            return super()._tp_crm_create_project(name, code, reason)
        # HEAD path: reuse the audited KH-KD project creation command.
        command = self.env['tp.kd.head.command'].create({
            'operation': 'project_create', 'company_id': self.company_id.id,
            'department_id': self.team_id.kd_department_id.id, 'name': name, 'code': code,
            'partner_id': self.partner_id.id, 'reason': reason,
        })
        command.action_confirm()
        if not command.result_project_id:
            raise AccessError(self.env._('Không lập được dự án.'))
        return command.result_project_id

    def action_set_lost(self, **additional_values):
        if self.env.su or not self._kd_scoped():
            return super().action_set_lost(**additional_values)
        # KH-KD preparation rights cannot archive directly; marking lost is an explicit owner action.
        for lead in self:
            if lead.tp_project_id:
                raise AccessError(self.env._('Hồ sơ đã gắn dự án không đánh dấu thua từ CRM.'))
        self._kd_require('prepare')
        allowed = {'lost_reason_id'}
        if set(additional_values) - allowed:
            raise AccessError(self.env._('Chỉ ghi nhận lý do thua.'))
        return super(Opportunity, self.sudo()).action_set_lost(**additional_values)

    def action_restore(self):
        if self.env.su or not self._kd_scoped():
            return super().action_restore()
        if any(lead.tp_project_id for lead in self):
            raise AccessError(self.env._('Hồ sơ đã gắn dự án không mở lại từ CRM.'))
        self._kd_require('prepare')
        return super(Opportunity, self.sudo()).action_restore()

    def _tp_crm_mark_won(self, project):
        # The conversion note and the stage tracking are system records written after the
        # caller's rights were checked (see _tp_crm_check_convert); no money is posted.
        return super(Opportunity, self.with_context(_kd_internal=_INTERNAL))._tp_crm_mark_won(project)

    def message_post(self, **kwargs):
        # Tracking of an owner's pipeline edit (stage, lost, contact fields) is not an
        # actor-authored comment. KH-KD scoped staff cannot write money, so such tracking
        # never carries amounts; any money tracking still goes through the normal guard.
        # (`env.su` is not tested: the KH-KD guard judges the real actor even under sudo.)
        if (kwargs.get('message_type') == 'tracking' and self.sudo(False)._kd_scoped()
                and self.env.context.get('_kd_internal') is not _INTERNAL
                and not any(self.mapped('tp_project_id'))
                and not self._tp_crm_tracks_money(kwargs.get('tracking_values') or [])):
            return super(Opportunity, self.with_context(_kd_internal=_INTERNAL)).message_post(**kwargs)
        return super().message_post(**kwargs)

    def _tp_crm_tracks_money(self, tracking_values):
        money = {name for name, field in self._fields.items() if isinstance(field, OpportunityMoney)}
        field_ids = set()
        for command in tracking_values:
            values = command[2] if isinstance(command, (list, tuple)) and len(command) > 2 else command
            if isinstance(values, dict) and values.get('field_id'):
                field_ids.add(values['field_id'])
        if not field_ids:
            return False
        names = set(self.env['ir.model.fields'].sudo().browse(field_ids).mapped('name'))
        return bool(names & money)
