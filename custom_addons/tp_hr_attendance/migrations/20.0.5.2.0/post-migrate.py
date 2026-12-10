"""ATT-PRUNE-001 (post): business wording on existing records and identity state on profile images."""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    # Image rows: identified exactly when the source declares the device key ('suggested' no longer exists).
    cr.execute(
        """
        UPDATE tp_hr_attendance_enti_employee_image img
           SET mapping_state = CASE WHEN EXISTS (
                   SELECT 1 FROM tp_hr_attendance_source_code c
                    WHERE c.source_id = img.source_id AND c.external_code = img.key_nv)
               THEN 'mapped' ELSE 'unmapped' END
         WHERE mapping_state IS DISTINCT FROM CASE WHEN EXISTS (
                   SELECT 1 FROM tp_hr_attendance_source_code c
                    WHERE c.source_id = img.source_id AND c.external_code = img.key_nv)
               THEN 'mapped' ELSE 'unmapped' END
        """,
    )
    _logger.info('ATT-PRUNE-001: %s profile image row(s) re-stated', cr.rowcount)
    # noupdate data and seeded names that still carried the vendor name.
    cron = env.ref('tp_hr_attendance.ir_cron_enti_attendance_sync', raise_if_not_found=False)
    if cron and cron.name != 'Đồng bộ chấm công tự động':
        cron.name = 'Đồng bộ chấm công tự động'
    cr.execute("UPDATE tp_hr_attendance_source SET name = 'API máy chấm công' WHERE name = 'API máy chấm công ENTI'")
    cr.execute("UPDATE tp_hr_attendance_source SET vendor = NULL WHERE vendor = 'ENTI'")
