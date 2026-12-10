"""ATT-PRUNE-001 (end): remove the data of the ten removed attendance features.

Runs before Odoo's own cleanup of the removed models' metadata (``_process_end``), which never drops
tables of models that left the registry. Here, without any ``CASCADE``:

1. columns of removed fields on kept tables (session batch/line, correction period/amendment,
   day lock state, image mapping) are dropped; Postgres drops their own FK constraints and indexes;
2. the 384-style legacy Excel sessions (``source='import'``, already inactive, never shown or counted)
   go, unless a correction still points at them;
3. attachments, chatter and saved filters of the removed models are removed (files through the ORM,
   so the filestore garbage collector reclaims them);
4. the removed tables are dropped one by one after their internal FKs are dropped; the script stops
   if any kept table still references one of them.

Safe to run again: every step checks existence first.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

REMOVED_MODELS = (
    'tp.hr.attendance.period', 'tp.hr.attendance.period.wizard', 'tp.hr.attendance.log',
    'tp.hr.attendance.batch', 'tp.hr.attendance.line', 'tp.hr.attendance.late',
    'tp.hr.attendance.code', 'tp.hr.attendance.assignment', 'tp.hr.attendance.resolution',
    'tp.hr.attendance.snapshot.person', 'tp.hr.attendance.snapshot.cell',
    'tp.hr.attendance.enti.mapping', 'tp.hr.attendance.enti.sync.log',
)
REL_TABLES = (
    'hr_department_tp_hr_attendance_assignment_rel', 'hr_employee_tp_hr_attendance_batch_rel',
    'tp_hr_att_session_batch_rel', 'tp_hr_att_session_line_rel', 'tp_hr_att_late_batch_rel',
)
# (table, column) of removed fields on kept models.
REMOVED_COLUMNS = (
    ('tp_hr_attendance_session', 'batch_id'), ('tp_hr_attendance_session', 'line_id'),
    ('tp_hr_attendance_correction', 'period_id'), ('tp_hr_attendance_correction', 'is_amendment'),
    ('tp_hr_attendance_day', 'lock_state'), ('tp_hr_attendance_enti_employee_image', 'mapping_id'),
)


def _table(model):
    return model.replace('.', '_')


def _exists(cr, table):
    cr.execute("SELECT to_regclass(%s) IS NOT NULL", [table])
    return cr.fetchone()[0]


def _column_exists(cr, table, column):
    cr.execute("SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s", [table, column])
    return bool(cr.fetchone())


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    drop = [t for t in REL_TABLES + tuple(_table(m) for m in REMOVED_MODELS) if _exists(cr, t)]

    # 1. Legacy Excel sessions (inactive) before their batch/line columns go.
    if _exists(cr, 'tp_hr_attendance_session'):
        cr.execute(
            """
            DELETE FROM tp_hr_attendance_session s
             WHERE s.source = 'import' AND NOT coalesce(s.active, FALSE)
               AND NOT EXISTS (SELECT 1 FROM tp_hr_attendance_correction c WHERE c.session_id = s.id)
            """,
        )
        _logger.info('ATT-PRUNE-001: %s inactive legacy Excel session(s) removed', cr.rowcount)
        if _exists(cr, 'tp_hr_att_session_batch_rel'):
            cr.execute("DELETE FROM tp_hr_att_session_batch_rel r WHERE NOT EXISTS "
                       "(SELECT 1 FROM tp_hr_attendance_session s WHERE s.id = r.session_id)")

    # 2. Removed field columns on kept tables (their own FK constraints and indexes go with them).
    for table, column in REMOVED_COLUMNS:
        if _column_exists(cr, table, column):
            cr.execute(f'ALTER TABLE "{table}" DROP COLUMN "{column}"')
            _logger.info('ATT-PRUNE-001: dropped column %s.%s', table, column)

    # 3. Attachments (files reclaimed by the filestore GC), chatter, activities and saved filters.
    attachments = env['ir.attachment'].sudo().search([('res_model', 'in', REMOVED_MODELS)])
    if attachments:
        _logger.info('ATT-PRUNE-001: removing %s attachment(s) of removed models', len(attachments))
        attachments.unlink()
    for table, column in (('mail_followers', 'res_model'), ('mail_activity', 'res_model'),
                          ('mail_message', 'model'), ('ir_filters', 'model_id')):
        if _exists(cr, table) and _column_exists(cr, table, column):
            cr.execute(f'DELETE FROM "{table}" WHERE "{column}" IN %s', [REMOVED_MODELS])
            if cr.rowcount:
                _logger.info('ATT-PRUNE-001: %s row(s) removed from %s', cr.rowcount, table)

    # Relation metadata of the dropped m2m tables (only removed on uninstall by Odoo itself).
    cr.execute("DELETE FROM ir_model_relation WHERE name IN %s", [REL_TABLES])

    if not drop:
        return
    # 4. No kept table may still reference a table we drop.
    cr.execute(
        """
        SELECT conrelid::regclass::text, conname, confrelid::regclass::text
          FROM pg_constraint
         WHERE contype = 'f' AND confrelid::regclass::text = ANY(%s) AND NOT conrelid::regclass::text = ANY(%s)
        """,
        [drop, drop],
    )
    outside = cr.fetchall()
    if outside:
        raise RuntimeError(f'ATT-PRUNE-001: kept tables still reference removed tables: {outside}')
    cr.execute(
        """
        SELECT conrelid::regclass::text, conname FROM pg_constraint
         WHERE contype = 'f' AND confrelid::regclass::text = ANY(%s)
        """,
        [drop],
    )
    for table, constraint in cr.fetchall():
        cr.execute(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{constraint}"')
    for table in drop:
        cr.execute(f'DROP TABLE IF EXISTS "{table}"')
        _logger.info('ATT-PRUNE-001: dropped table %s', table)
