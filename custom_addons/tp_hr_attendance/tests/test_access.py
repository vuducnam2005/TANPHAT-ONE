"""HR-ATTENDANCE-001 access: everybody reads the board, nobody edits hours; the removed features stay gone (ATT-PRUNE-001)."""
import base64
from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import AttendanceCase

MONDAY = date(2026, 11, 9)


@tagged('post_install', '-at_install')
class TestAttendanceAccess(AttendanceCase):
    def setUp(self):
        super().setUp()
        self.day_a = self.seed(self.emp_a, MONDAY, '07:37', '17:05')
        self.day_b = self.seed(self.emp_b, MONDAY, '08:00', '12:00')

    def test_viewer_reads_shared_board_but_cannot_change_hours(self):
        env = self.env_for(self.viewer)
        Day, Session = env['tp.hr.attendance.day'], env['tp.hr.attendance.session']
        self.assertEqual(set(Day.search([('work_date', '=', MONDAY)]).ids), {self.day_a.id, self.day_b.id})
        colleague = Day.browse(self.day_b.id)
        self.assertEqual(colleague.in_time, '08:00')
        self.assertEqual((colleague.out_time, colleague.data_state), ('12:00', 'ok'))
        for operation in ('create', 'write', 'unlink'):
            self.assertFalse(Day.has_access(operation), operation)
            self.assertFalse(Session.has_access(operation), operation)
        with self.assertRaises(AccessError):
            Day.browse(self.day_a.id).write({'in_time': '07:00'})
        with self.assertRaises(AccessError):
            Day.browse(self.day_a.id).unlink()
        with self.assertRaises(AccessError):
            Session.create({'employee_id': self.emp_a.id, 'company_id': self.company.id, 'work_date': MONDAY,
                            'check_in': '2026-11-09 01:00:00', 'check_out': '2026-11-09 02:00:00'})
        own = Session.search([('employee_id', '=', self.emp_a.id)])
        self.assertEqual(len(own), 1)
        with self.assertRaises(AccessError):
            own.write({'check_out': '2026-11-09 11:00:00'})
        # Device raw data stays with HR; the removed staging models no longer exist at all.
        with self.assertRaises(AccessError):
            env['tp.hr.attendance.enti.day'].search([])
        for model in ('tp.hr.attendance.batch', 'tp.hr.attendance.line', 'tp.hr.attendance.log', 'tp.hr.attendance.code'):
            self.assertNotIn(model, self.env, model)

    def test_export_only_own_rows_for_viewer(self):
        # Native export already needs base.group_allow_export; the attendance guard narrows it further.
        allow_export = self.env.ref('base.group_allow_export')
        (self.viewer | self.manager).write({'group_ids': [Command.link(allow_export.id)]})
        Day = self.env_for(self.viewer)['tp.hr.attendance.day']
        exported = Day.browse(self.day_a.id).export_data(['work_date', 'in_time'])
        self.assertEqual(exported['datas'][0][1], '07:37')
        for field in ('employee_id/parent_id/work_email', 'employee_id.parent_id.work_email',
                      'employee_id', 'create_uid/login', 'unknown_field'):
            with self.assertRaises(AccessError, msg=field):
                Day.browse(self.day_a.id).export_data([field])
        own_sessions = self.env_for(self.viewer)['tp.hr.attendance.session'].search([('employee_id', '=', self.emp_a.id)])
        self.assertTrue(own_sessions.export_data(['check_in'])['datas'])
        with self.assertRaises(AccessError):
            own_sessions.export_data(['employee_id/parent_id/work_email'])
        with self.assertRaises(AccessError):
            Day.browse([self.day_a.id, self.day_b.id]).export_data(['work_date'])
        colleague_sessions = self.env_for(self.viewer)['tp.hr.attendance.session'].search([('employee_id', '=', self.emp_b.id)])
        self.assertEqual(len(colleague_sessions), 1)
        with self.assertRaises(AccessError):
            colleague_sessions.export_data(['check_in'])
        manager_rows = self.env_for(self.manager)['tp.hr.attendance.day'].browse([self.day_a.id, self.day_b.id]).export_data(['work_date'])
        self.assertEqual(len(manager_rows['datas']), 2)

    def test_own_export_ignores_forged_employee_and_fields(self):
        Day = self.env_for(self.viewer)['tp.hr.attendance.day']
        params = {'mode': 'month', 'date': '2026-11-01', 'employee_id': self.emp_b.id, 'fields': ['requests', 'reason']}
        mine = Day.tp_mine(params)
        self.assertEqual(mine['employee']['id'], self.emp_a.id)
        result = Day.tp_export_mine(params)
        self.assertIn('Cong_cua_toi_', result['filename'])
        book = load_workbook(BytesIO(base64.b64decode(result['data'])), read_only=True)
        text = ' '.join(str(v) for ws in book.worksheets for row in ws.iter_rows(values_only=True) for v in row if v)
        self.assertIn(self.emp_a.name, text)
        self.assertNotIn(self.emp_b.name, text)

    def test_menus_follow_rights(self):
        def visible(user):
            return self.env_for(user)['ir.ui.menu']._visible_menu_ids()

        board = self.env.ref('tp_hr_attendance.menu_board').id
        review = self.env.ref('tp_hr_attendance.menu_review').id
        admin_only_xmlids = (
            'menu_sources', 'menu_enti_config', 'menu_admin_enti_images', 'menu_admin_events',
            'menu_admin_source_records', 'menu_admin_rules',
        )
        admin_only_menus = [self.env.ref(f'tp_hr_attendance.{xmlid}') for xmlid in admin_only_xmlids]
        grp_admin = self.env.ref('tp_hr_attendance.menu_group_attendance_admin').id
        grp_config = self.env.ref('tp_hr_attendance.menu_group_attendance_config').id
        viewer_menus = visible(self.viewer)
        self.assertIn(board, viewer_menus)
        self.assertNotIn(grp_admin, viewer_menus)
        self.assertNotIn(grp_config, viewer_menus)
        manager_menus = visible(self.manager)
        self.assertIn(board, manager_menus)
        self.assertIn(grp_admin, manager_menus)
        self.assertNotIn(grp_config, manager_menus)
        self.assertIn(review, manager_menus)
        for menu in admin_only_menus:
            self.assertNotIn(menu.id, manager_menus)
        # Original Admin (Admin hệ thống) sees every management and configuration menu with nothing hidden.
        if 'tp.admin.delegation' in self.env:
            orig_admin = self.env['res.users'].create({
                'name': 'att001.synthetic.origadmin', 'login': 'att001.synthetic.origadmin',
                'company_id': self.company.id, 'company_ids': [Command.set([self.company.id])],
                'group_ids': [Command.set([
                    self.env.ref('base.group_user').id,
                    self.env.ref('base.group_system').id,
                    self.env.ref('tp_admin_delegation.group_original_admin').id,
                ])],
            })
            orig_menus = visible(orig_admin)
            self.assertIn(grp_admin, orig_menus)
            self.assertIn(grp_config, orig_menus)
            self.assertIn(review, orig_menus)
            for menu in admin_only_menus:
                self.assertIn(menu.id, orig_menus, menu.complete_name)
        # Menus of removed features are gone (ATT-PRUNE-001), not merely hidden.
        for xmlid in ('menu_file_matrix', 'menu_rules', 'menu_codes', 'menu_assignments', 'menu_logs', 'menu_import',
                      'menu_periods', 'menu_enti_mapping', 'menu_enti_logs', 'menu_admin_logs', 'menu_admin_import_lines',
                      'menu_admin_late', 'menu_admin_file_matrix', 'menu_admin_codes', 'menu_admin_assignments'):
            self.assertFalse(self.env.ref(f'tp_hr_attendance.{xmlid}', raise_if_not_found=False), xmlid)

    def test_enti_security_and_clean_action_paths(self):
        """DEC-063 & F-A04-0002/0006: sensitive ENTI JSON/URL fields stay hidden, staging is read-only for UI users, and paths are clean."""
        self.assertEqual(self.env['tp.hr.attendance.enti.day']._fields['raw_json'].groups, 'base.group_no_one')
        self.assertEqual(self.env['tp.hr.attendance.enti.employee.image']._fields['raw_metadata_json'].groups, 'base.group_no_one')
        self.assertEqual(self.env['tp.hr.attendance.enti.employee.image']._fields['image_url'].groups, 'base.group_no_one')

        for operation in ('create', 'write', 'unlink'):
            self.assertFalse(self.env_for(self.manager)['tp.hr.attendance.enti.day'].has_access(operation), operation)
            self.assertFalse(self.env_for(self.manager)['tp.hr.attendance.enti.employee.image'].has_access(operation), operation)

        expected_paths = {
            'action_board': 'cham-cong-bang-cong',
            'action_days': 'cham-cong-ngay-cong',
            'action_source_records': 'cham-cong-ban-ghi-nguon',
            'action_events': 'cham-cong-su-kien-cham-cong',
            'action_enti_employee_images': 'cham-cong-anh-ho-so',
        }
        for xmlid, slug in expected_paths.items():
            self.assertEqual(self.env.ref(f'tp_hr_attendance.{xmlid}').path, slug, xmlid)

    def test_standalone_attendance_app_and_hr_menu_separation(self):
        """Chấm công has its own root app menu; TP HR sidebar no longer owns attendance menus."""
        att_root = self.env.ref('tp_hr_attendance.menu_root')
        hr_root = self.env.ref('tp_hr_workspace.menu_hr')
        grp_att = self.env.ref('tp_hr_attendance.menu_group_attendance')
        grp_adm = self.env.ref('tp_hr_attendance.menu_group_attendance_admin')
        dashboard = self.env.ref('tp_hr_attendance.menu_dashboard')
        mine = self.env.ref('tp_hr_attendance.menu_mine')
        review = self.env.ref('tp_hr_attendance.menu_review')

        self.assertFalse(att_root.parent_id)
        self.assertEqual(att_root.name, 'Chấm công')
        self.assertEqual(att_root.action, self.env.ref('tp_hr_attendance.action_dashboard'))
        self.assertEqual(grp_att.parent_id, att_root)
        self.assertEqual(grp_adm.parent_id, att_root)

        hr_descendants = self.env['ir.ui.menu'].with_context(active_test=False).search([('id', 'child_of', hr_root.id)])
        att_owned = self.env['ir.model.data'].search([
            ('module', '=', 'tp_hr_attendance'),
            ('model', '=', 'ir.ui.menu'),
        ]).mapped('res_id')
        self.assertFalse(set(hr_descendants.ids) & set(att_owned), 'TP HR must not contain any tp_hr_attendance menus')

        # Regular employee sees Chấm công root + Tổng quan + Công của tôi, never Quản trị chấm công.
        viewer_tree = self.env_for(self.viewer)['ir.ui.menu'].load_menus(False)
        self.assertIn(att_root.id, viewer_tree['root']['children'])
        self.assertIn(dashboard.id, viewer_tree)
        self.assertIn(mine.id, viewer_tree)
        self.assertNotIn(grp_adm.id, viewer_tree)
        self.assertNotIn(review.id, viewer_tree)

        # HR Manager sees Chấm công + admin menus (review oversight).
        manager_tree = self.env_for(self.manager)['ir.ui.menu'].load_menus(False)
        self.assertIn(att_root.id, manager_tree['root']['children'])
        self.assertIn(grp_adm.id, manager_tree)
        self.assertIn(review.id, manager_tree)
