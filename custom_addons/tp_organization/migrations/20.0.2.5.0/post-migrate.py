from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    if 'hr.work.location' in env:
        env['hr.work.location']._tp_migrate_legacy_work_locations()
