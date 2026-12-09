# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'tp_hr_nav_overview')
class TestHrNavAndOverview(TransactionCase):
    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env['res.company'].create({'name': 'Công ty Trang Nhóm (Test)'})
        cls.u_hr = new_test_user(
            cls.env, login='nav.hr', groups='base.group_user,hr.group_hr_user,hr.group_hr_manager',
            company_id=cls.company.id, company_ids=[Command.set([cls.company.id])],
        )
        cls.u_staff = new_test_user(
            cls.env, login='nav.staff', groups='base.group_user',
            company_id=cls.company.id, company_ids=[Command.set([cls.company.id])],
        )
        cls.dept = cls.env['hr.department'].with_company(cls.company).sudo().create({
            'name': 'Phòng Tổng Hợp (Test)', 'company_id': cls.company.id,
        })
        cls.job = cls.env['hr.job'].with_company(cls.company).sudo().create({
            'name': 'Chuyên viên', 'company_id': cls.company.id,
        })
        Emp = cls.env['hr.employee'].with_company(cls.company).sudo()
        Emp.create({
            'name': 'NV Có TK', 'tp_employee_code': 'TP646', 'user_id': cls.u_staff.id,
            'company_id': cls.company.id, 'department_id': cls.dept.id, 'job_id': cls.job.id,
        })
        Emp.create({
            'name': 'NV Thiếu Cơ Bản', 'tp_employee_code': 'TP647', 'company_id': cls.company.id,
        })
        e_arch = Emp.create({
            'name': 'NV Lưu Trữ', 'tp_employee_code': 'TP648', 'company_id': cls.company.id, 'department_id': cls.dept.id,
        })
        e_arch.write({'active': False})

    def test_01_summary_and_overview_match_drilldown_counts(self):
        Ws = self.env['tp.hr.workspace'].with_user(self.u_hr).with_company(self.company)
        summary = Ws.get_hr_admin_group_summary()
        self.assertTrue(summary['is_hr'])
        self.assertEqual(summary['hr']['active_employees'], 2)
        self.assertEqual(summary['hr']['archived_employees'], 1)
        self.assertGreaterEqual(summary['hr']['missing_basic'], 1)
        self.assertGreaterEqual(summary['hr']['unlinked_accounts'], 1)

        Emp = self.env['hr.employee'].with_user(self.u_hr).with_company(self.company).with_context(active_test=False)
        for metric, expected_count in [
            ('active_employees', summary['hr']['active_employees']),
            ('archived_employees', summary['hr']['archived_employees']),
            ('missing_basic', summary['hr']['missing_basic']),
            ('unlinked_accounts', summary['hr']['unlinked_accounts']),
        ]:
            act = Ws.action_hr_admin_drilldown(metric)
            self.assertEqual(Emp.search_count(act['domain']), expected_count, f'Mismatch on drilldown {metric}')

        ov = Ws.get_overview({'status': 'active'})
        self.assertEqual(ov['company_active_total'], summary['hr']['active_employees'])
        self.assertEqual(ov['company_archived_total'], summary['hr']['archived_employees'])

    def test_02_regular_employee_privacy_and_scope(self):
        WsStaff = self.env['tp.hr.workspace'].with_user(self.u_staff).with_company(self.company)
        summary = WsStaff.get_hr_admin_group_summary()
        self.assertFalse(summary['is_hr'])
        self.assertEqual(summary['hr']['directory_count'], 2)
        self.assertNotIn('unlinked_accounts', summary['hr'])
        self.assertNotIn('missing_basic', summary['hr'])
        with self.assertRaises(AccessError):
            WsStaff.get_overview({})
        for forbidden_metric in ('missing_basic', 'unlinked_accounts', 'departments', 'archived_employees'):
            with self.assertRaises(AccessError):
                WsStaff.action_hr_admin_drilldown(forbidden_metric)
        org_act = WsStaff.action_hr_admin_drilldown('org_chart')
        self.assertEqual(org_act['tag'], 'tp_hr_workspace.org_chart')
