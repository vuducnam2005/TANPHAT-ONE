from odoo import fields, models


class CrmServiceType(models.Model):
    _name = 'tp.crm.service.type'
    _description = 'Loại dịch vụ CRM'
    _order = 'sequence, id'

    name = fields.Char(string='Loại dịch vụ', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _name_unique = models.Constraint('UNIQUE(name)', 'Loại dịch vụ đã tồn tại.')
