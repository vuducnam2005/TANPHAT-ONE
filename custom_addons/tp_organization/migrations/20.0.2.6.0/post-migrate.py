from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """TPD-COMPANY-NAME-001: take the company name declared in Tổ chức from the DB (no hard-coded name)."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['res.company']._tp_migrate_company_name_from_shared()
