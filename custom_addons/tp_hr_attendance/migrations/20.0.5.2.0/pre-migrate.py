"""ATT-PRUNE-001 (pre): keep the device identity before the old reconciliation model goes away.

Every confirmed row of the removed ``tp.hr.attendance.enti.mapping`` becomes one
``tp.hr.attendance.source.code`` (source, device key -> employee), unique per source.
Nothing is matched by name and no employee is created or assigned here; a key that
already has a code keeps it. Safe to run again: existing (source, key) pairs are skipped.
"""
import logging

_logger = logging.getLogger(__name__)


def _table_exists(cr, table):
    cr.execute("SELECT to_regclass(%s) IS NOT NULL", [table])
    return cr.fetchone()[0]


def migrate(cr, version):
    if not version or not _table_exists(cr, 'tp_hr_attendance_enti_mapping') \
            or not _table_exists(cr, 'tp_hr_attendance_source_code'):
        return
    cr.execute(
        """
        INSERT INTO tp_hr_attendance_source_code
               (source_id, company_id, employee_id, external_code, note,
                create_uid, write_uid, create_date, write_date)
        SELECT DISTINCT ON (m.source_id, btrim(m.key_nv))
               m.source_id, s.company_id, m.employee_id, btrim(m.key_nv),
               CASE WHEN coalesce(btrim(m.ma_nv), '') <> '' THEN 'Mã NV trên máy: ' || btrim(m.ma_nv) END,
               1, 1, now() at time zone 'UTC', now() at time zone 'UTC'
          FROM tp_hr_attendance_enti_mapping m
          JOIN tp_hr_attendance_source s ON s.id = m.source_id
          JOIN hr_employee e ON e.id = m.employee_id AND e.company_id = s.company_id
         WHERE m.state = 'mapped'
           AND coalesce(m.active, TRUE)
           AND coalesce(btrim(m.key_nv), '') <> ''
           AND btrim(m.key_nv) !~ '[[:space:]]'
           AND NOT EXISTS (
               SELECT 1 FROM tp_hr_attendance_source_code c
                WHERE c.source_id = m.source_id AND c.external_code = btrim(m.key_nv))
         ORDER BY m.source_id, btrim(m.key_nv), m.write_date DESC NULLS LAST, m.id DESC
        """,
    )
    _logger.info('ATT-PRUNE-001: %s device code(s) carried into tp.hr.attendance.source.code', cr.rowcount)
