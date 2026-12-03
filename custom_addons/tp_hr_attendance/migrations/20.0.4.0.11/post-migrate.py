"""Set default ENTI source location to 'Văn phòng Tấn Phát' and backfill non-overridden ENTI days (ATT-LOC-001)."""


def migrate(cr, version):
    if not version:
        return
    default_location = "Văn phòng Tấn Phát"
    cr.execute(
        """
        UPDATE tp_hr_attendance_source
        SET location_name = %s
        WHERE kind = 'enti_api'
          AND coalesce(btrim(location_name), '') = ''
        """,
        [default_location],
    )
    cr.execute(
        """
        UPDATE tp_hr_attendance_day AS d
        SET location_name = s.location_name
        FROM tp_hr_attendance_source AS s
        WHERE d.company_id = s.company_id
          AND s.kind = 'enti_api'
          AND coalesce(btrim(s.location_name), '') != ''
          AND d.source_kind = 'enti'
          AND coalesce(d.location_override, FALSE) = FALSE
          AND coalesce(btrim(d.location_name), '') = ''
        """,
    )
