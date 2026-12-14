from odoo import fields, models


class PartnerSpecialty(models.Model):
    """CRM-002 P2: specialty catalogue of directory partners.

    A separate catalogue rather than a renamed ``tp.crm.service.type``: that model belongs to the
    CRM-001 pipeline (crm.lead, sales-manager rights) and stays untouched for an easy rollback.
    The five default entries are the same.
    """

    _name = "tp.partner.specialty"
    _table = "tp_linh_vuc_doi_tac"
    _description = "Lĩnh vực chuyên môn của đối tác"
    _order = "sequence, id"

    name = fields.Char("Lĩnh vực", required=True, translate=True)
    color = fields.Integer("Màu chip", default=0)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
