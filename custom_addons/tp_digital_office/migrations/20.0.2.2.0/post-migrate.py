# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""ANN-ADMIN-003: the announcement history doubles as the module administration log.

``tp_announcement_history`` gained ``company_id`` (so grant-ledger entries without an
announcement can be filtered per company). Existing rows get the company of their
announcement. Nothing is deleted and no grant or admin right is changed here.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE tp_announcement_history h
           SET company_id = a.company_id
          FROM tp_announcement a
         WHERE h.announcement_id = a.id
           AND h.company_id IS NULL
        """,
    )
    _logger.info('ANN-ADMIN-003: %s announcement history rows linked to their company', cr.rowcount)
