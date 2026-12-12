"""CRM-001 P1: one-time CRM setup (TPD stage names, outbound lead enrichment off)."""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    renamed = env['crm.lead']._tp_crm_initial_setup()
    _logger.info('CRM-001 initial setup applied (stages renamed: %s)', renamed)
