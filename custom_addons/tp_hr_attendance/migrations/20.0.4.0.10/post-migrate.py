"""Normalize table display clocks in tp_hr_attendance_day to HH:MM while keeping full seconds on first_in/last_out."""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute(
        """
        UPDATE tp_hr_attendance_day
        SET in_time = CASE WHEN in_time ~ '^[0-9]{2}:[0-9]{2}:[0-9]{2}$' THEN substr(in_time, 1, 5) ELSE in_time END,
            out_time = CASE WHEN out_time ~ '^[0-9]{2}:[0-9]{2}:[0-9]{2}$' THEN substr(out_time, 1, 5) ELSE out_time END
        WHERE in_time ~ '^[0-9]{2}:[0-9]{2}:[0-9]{2}$'
           OR out_time ~ '^[0-9]{2}:[0-9]{2}:[0-9]{2}$'
        """,
    )
    if cr.rowcount:
        _logger.info('ATT-ADMIN-EDIT-003 migration stripped table seconds on %s tp_hr_attendance_day row(s)', cr.rowcount)
