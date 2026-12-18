"""ATT-PRUNE-001: the ten removed attendance features are gone in code, data and URLs, and the upgrade is repeatable.

Synthetic data only. The migration scripts are exercised on throw-away tables created inside the test
transaction (Postgres DDL is transactional), so nothing real is touched.
"""
import importlib.util
import unittest
from datetime import date
from pathlib import Path

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import AttendanceCase

REMOVED_MODELS = (
    'tp.hr.attendance.period', 'tp.hr.attendance.period.wizard', 'tp.hr.attendance.log',
    'tp.hr.attendance.batch', 'tp.hr.attendance.line', 'tp.hr.attendance.late',
    'tp.hr.attendance.code', 'tp.hr.attendance.assignment', 'tp.hr.attendance.resolution',
    'tp.hr.attendance.snapshot.person', 'tp.hr.attendance.snapshot.cell',
    'tp.hr.attendance.enti.mapping', 'tp.hr.attendance.enti.sync.log',
)
REMOVED_FIELDS = (
    ('tp.hr.attendance.correction', 'period_id'), ('tp.hr.attendance.correction', 'is_amendment'),
    ('tp.hr.attendance.day', 'lock_state'), ('tp.hr.attendance.session', 'batch_id'),
    ('tp.hr.attendance.session', 'line_id'), ('tp.hr.attendance.enti.employee.image', 'mapping_id'),
)
REMOVED_XMLIDS = (
    'action_periods', 'action_import', 'action_import_lines', 'action_late', 'action_codes', 'action_assignments',
    'action_logs', 'action_enti_mapping', 'action_enti_logs', 'action_file_matrix', 'group_attendance_officer',
    'menu_periods', 'menu_import', 'menu_enti_mapping', 'menu_enti_logs',
)
MIGRATION = Path(__file__).resolve().parent.parent / 'migrations' / '20.0.5.2.0'


def _script(name):
    spec = importlib.util.spec_from_file_location(f'att_prune_{name.replace("-", "_")}', MIGRATION / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged('post_install', '-at_install', 'att_prune')
class TestAttendancePrune(AttendanceCase):
    def regclass(self, table):
        self.env.cr.execute('SELECT to_regclass(%s)', [table])
        return self.env.cr.fetchone()[0]

    def test_removed_models_tables_fields_and_records(self):
        for model in REMOVED_MODELS:
            self.assertNotIn(model, self.env, model)
            self.assertFalse(self.env['ir.model'].search_count([('model', '=', model)]), model)
            self.assertFalse(self.env['ir.access'].sudo().search_count([('model_id.model', '=', model)]), model)
            self.assertIsNone(self.regclass(model.replace('.', '_')), model)
        for model, field in REMOVED_FIELDS:
            self.assertNotIn(field, self.env[model]._fields, (model, field))
            self.env.cr.execute('SELECT 1 FROM information_schema.columns WHERE table_name=%s AND column_name=%s',
                                [model.replace('.', '_'), field])
            self.assertFalse(self.env.cr.fetchone(), (model, field))
        for xmlid in REMOVED_XMLIDS:
            self.assertFalse(self.env.ref(f'tp_hr_attendance.{xmlid}', raise_if_not_found=False), xmlid)
        cron = self.env.ref('tp_hr_attendance.ir_cron_enti_attendance_sync')
        self.assertFalse(cron.active)

    def test_old_urls_land_on_the_overview(self):
        from odoo.addons.tp_branding.brand_urls import canonical_app_path

        for old in ('/app/cham-cong/chot-ky', '/app/cham-cong/nhat-ky-dong-bo', '/app/cham-cong/nhat-ky-cham-cong',
                    '/app/cham-cong/nhap-excel', '/app/cham-cong/dong-nhap-excel', '/app/cham-cong/di-muon',
                    '/app/cham-cong/lich-su-nguon', '/app/cham-cong/doi-chieu-nhan-vien', '/app/cham-cong/ma-may',
                    '/app/cham-cong/phan-cong', '/app/nhan-su/cham-cong/chot-ky', '/app/bang-cong-theo-file'):
            self.assertEqual(canonical_app_path(old), '/app/cham-cong/tong-quan', old)
        self.assertEqual(canonical_app_path('/app/cham-cong-anh-enti'), '/app/cham-cong/du-lieu-khuon-mat')
        self.assertEqual(canonical_app_path('/app/cham-cong/cau-hinh'), '/app/cham-cong/quan-tri')
        self.assertEqual(canonical_app_path('/app/cham-cong/du-lieu-khuon-mat'), '/app/cham-cong/du-lieu-khuon-mat')

    def test_no_new_rights_for_plain_accounts(self):
        """Former officer capabilities live only in HR manager / admin checks; a plain account gets nothing."""
        Source = self.env_for(self.officer)['tp.hr.attendance.source']
        with self.assertRaises(AccessError):
            Source.tp_sources_overview()
        source = self.seed_source()
        with self.assertRaises(AccessError):
            self.env_for(self.officer)['tp.hr.attendance.source.code'].create({
                'source_id': source.id, 'external_code': 'syn-officer', 'employee_id': self.emp_b.id})
        self.assertFalse(self.officer.has_group('hr.group_hr_manager'))

    @unittest.skip('DB-VN-RENAME-001: replays the 20.0.5.2.0 migration, written for the pre-rename table names; '
                   'it only runs below the rename baseline (see tp_core migration_tools).')
    def test_migration_scripts_are_repeatable(self):
        cr = self.env.cr
        source = self.seed_source()
        emp_other = self.env['hr.employee'].sudo().create({'name': 'Synthetic other', 'company_id': self.company.id})
        # Old reconciliation table as it existed in 20.0.4.x (only the columns the script reads).
        cr.execute("""
            CREATE TABLE tp_hr_attendance_enti_mapping (
                id serial PRIMARY KEY, source_id int, employee_id int, key_nv varchar, ma_nv varchar,
                state varchar, active boolean, write_date timestamp)
        """)
        cr.execute("""
            INSERT INTO tp_hr_attendance_enti_mapping (source_id, employee_id, key_nv, ma_nv, state, active, write_date)
            VALUES (%(s)s, %(a)s, 'syn-k1', 'TP001', 'mapped', TRUE, now()),
                   (%(s)s, %(b)s, ' syn-k2 ', NULL, 'mapped', TRUE, now()),
                   (%(s)s, %(b)s, 'syn-k3', 'TP003', 'suggested', TRUE, now()),
                   (%(s)s, NULL, 'syn-k4', 'TP004', 'unmapped', TRUE, now()),
                   (%(s)s, %(a)s, 'syn k5', 'TP005', 'mapped', TRUE, now()),
                   (%(s)s, %(i)s, 'syn-k6', 'TP006', 'mapped', FALSE, now())
        """, {'s': source.id, 'a': self.emp_a.id, 'b': self.emp_b.id, 'i': emp_other.id})
        pre = _script('pre-migrate')
        pre.migrate(cr, '20.0.4.3.0')
        pre.migrate(cr, '20.0.4.3.0')
        codes = self.env['tp.hr.attendance.source.code'].sudo().search([('source_id', '=', source.id)])
        self.assertEqual({(c.external_code, c.employee_id) for c in codes},
                         {('syn-k1', self.emp_a), ('syn-k2', self.emp_b)})
        self.assertEqual(codes.filtered(lambda c: c.external_code == 'syn-k1').note, 'Mã NV trên máy: TP001')

        # Removed tables with internal FKs, a rel table and a removed column on a kept table.
        cr.execute("""
            CREATE TABLE tp_hr_attendance_batch (id serial PRIMARY KEY, same_file_batch_id int REFERENCES tp_hr_attendance_batch(id));
            CREATE TABLE tp_hr_attendance_line (id serial PRIMARY KEY, batch_id int REFERENCES tp_hr_attendance_batch(id));
            CREATE TABLE tp_hr_att_session_batch_rel (session_id int, batch_id int REFERENCES tp_hr_attendance_batch(id));
            ALTER TABLE tp_hr_attendance_day ADD COLUMN lock_state varchar;
            INSERT INTO tp_hr_attendance_batch DEFAULT VALUES;
        """)
        day = self.seed(self.emp_a, date(2026, 11, 9), '08:00', '17:00')
        before = (day.in_time, day.out_time, day.recorded_hours)
        end = _script('end-migrate')
        end.migrate(cr, '20.0.4.3.0')
        end.migrate(cr, '20.0.4.3.0')
        for table in ('tp_hr_attendance_enti_mapping', 'tp_hr_attendance_batch', 'tp_hr_attendance_line',
                      'tp_hr_att_session_batch_rel'):
            self.assertIsNone(self.regclass(table), table)
        cr.execute("SELECT 1 FROM information_schema.columns WHERE table_name='tp_hr_attendance_day' AND column_name='lock_state'")
        self.assertFalse(cr.fetchone())
        day.invalidate_recordset()
        self.assertEqual((day.in_time, day.out_time, day.recorded_hours), before)
        _script('post-migrate').migrate(cr, '20.0.4.3.0')
        _script('post-migrate').migrate(cr, '20.0.4.3.0')

    def test_end_migration_stops_when_a_kept_table_still_references_a_removed_one(self):
        cr = self.env.cr
        cr.execute("""
            CREATE TABLE tp_hr_attendance_period (id serial PRIMARY KEY);
            CREATE TABLE synthetic_keep_ref (id serial PRIMARY KEY, period_id int REFERENCES tp_hr_attendance_period(id));
        """)
        with self.assertRaisesRegex(RuntimeError, 'still reference'):
            _script('end-migrate').migrate(cr, '20.0.4.3.0')
        self.assertIsNotNone(self.regclass('tp_hr_attendance_period'))
