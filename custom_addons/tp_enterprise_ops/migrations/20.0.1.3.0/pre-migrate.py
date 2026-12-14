# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""DB-CONSOLIDATE-001: drop the table of the removed GPS/Selfie field check-in model (tp.field.checkin).

Company decision 2026-12-14: the feature (disabled by default, never enabled) is removed.
Safety: the table is dropped only when it is empty and no other table references it; otherwise the
upgrade stops so nothing is lost. No CASCADE. Idempotent: an absent table is a no-op.
Odoo's end-of-upgrade cleanup then removes the ir.model / field / access metadata of the model.
Handles both the DB-VN-RENAME-001 name and the pre-rename name.
"""
import logging

_logger = logging.getLogger(__name__)

TABLES = ("tp_cham_cong_hien_truong", "tp_field_checkin")
TAG = "DB-CONSOLIDATE-001"


def migrate(cr, version):
    for table in TABLES:
        cr.execute("SELECT to_regclass(%s)", [table])
        if not cr.fetchone()[0]:
            continue
        cr.execute('SELECT count(*) FROM "%s"' % table)
        rows = cr.fetchone()[0]
        if rows:
            raise RuntimeError(
                f"{TAG}: {table} has {rows} rows; field check-in data must be exported/decided before removal"
            )
        cr.execute(
            "SELECT conname, conrelid::regclass::text FROM pg_constraint "
            "WHERE confrelid = %s::regclass AND conrelid <> %s::regclass",
            [table, table],
        )
        refs = cr.fetchall()
        if refs:
            raise RuntimeError(f"{TAG}: {table} is referenced by {refs}; resolve before removal")
        cr.execute("SELECT count(*) FROM ir_attachment WHERE res_model = 'tp.field.checkin'")
        if cr.fetchone()[0]:
            raise RuntimeError(f"{TAG}: attachments still point to tp.field.checkin; resolve before removal")
        cr.execute('DROP TABLE "%s"' % table)
        _logger.info("%s: dropped empty table %s (tp.field.checkin removed)", TAG, table)
    cr.execute("DELETE FROM ir_config_parameter WHERE key = 'tp_attendance.field_gps_enabled' RETURNING value")
    if cr.rowcount:
        _logger.info("%s: removed obsolete parameter tp_attendance.field_gps_enabled", TAG)
