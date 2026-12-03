"""Idempotent upgrade migration for multi-System-Admin tiers (DEC-076)."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    if 'tp.admin.delegation' in env:
        env['tp.admin.delegation']._migrate_admin_system_001()
