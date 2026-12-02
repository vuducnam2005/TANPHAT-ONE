# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""ANN-UI-002: lock down announcement files that are no longer part of their announcement.

Before 20.0.2.1.0, removing a file from a draft or from a new version only unlinked it from
``attachment_ids``; the ``ir.attachment`` row kept ``res_model/res_id`` and stayed readable through
``/web/content`` by anyone allowed to read the announcement. Nothing is deleted here: such rows
lose their ``res_id`` so Odoo only serves them to their creator or a system user (version
snapshots keep their own copies and are untouched).
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_attachment a
           SET res_id = NULL
         WHERE a.res_model = 'tp.announcement'
           AND a.res_id IS NOT NULL
           AND a.res_field IS NULL
           AND NOT EXISTS (
                SELECT 1 FROM tp_announcement_attachment_rel r
                 WHERE r.announcement_id = a.res_id AND r.attachment_id = a.id
           )
        """,
    )
    _logger.info('ANN-UI-002: %s detached announcement file rows made creator-only', cr.rowcount)
