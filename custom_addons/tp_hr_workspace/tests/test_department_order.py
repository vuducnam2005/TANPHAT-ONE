"""Backend & Playwright E2E tests for drag-and-drop department ordering (HR-DEPT-ORDER-001)."""
import json
import os
import subprocess
import time
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged


def _pick_free_codes(env, count):
    env.cr.execute(
        "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
        "UNION SELECT employee_code FROM tp_nhat_ky_ho_so_nhan_vien WHERE employee_code IS NOT NULL "
        "UNION SELECT new_code FROM tp_nhat_ky_ho_so_nhan_vien WHERE new_code IS NOT NULL",
    )
    used = {row[0] for row in env.cr.fetchall()}
    codes = [f'TP{n:03d}' for n in range(720, 999) if f'TP{n:03d}' not in used][:count]
    if len(codes) < count:
        msg = 'Not enough synthetic TPxxx employee codes left for test setup.'
        raise AssertionError(msg)
    return codes


@tagged('post_install', '-at_install')
class TestDepartmentOrder(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        emp_model = cls.env['hr.employee']
        sequence = emp_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_employee_sequence, sequence.id, *cls.env.cr.fetchone())
        emp_model._tp_reset_code_sequence(emp_model._tp_code_floor())

        cls.company = cls.env['res.company'].create({'name': 'Synthetic Dept Order Co'})
        cls.other_company = cls.env['res.company'].create({'name': 'Synthetic Other Dept Order Co'})
        cls.admin = cls.env.ref('base.user_admin')
        cls.admin.write({'company_ids': [Command.link(cls.company.id), Command.link(cls.other_company.id)]})

        base_grp = cls.env.ref('base.group_user')
        hr_user_grp = cls.env.ref('hr.group_hr_user')
        hr_mgr_grp = cls.env.ref('hr.group_hr_manager')

        cls.u_hr = cls._make_user('deptord.hr', 'HR Dept Order (Test)', [base_grp.id, hr_user_grp.id, hr_mgr_grp.id], cls.company)
        cls.u_sys_admin = cls._make_user('deptord.sysadmin', 'SysAdmin Dept Order (Test)', [base_grp.id], cls.company)
        cls.u_biz_admin = cls._make_user('deptord.bizadmin', 'BizAdmin Dept Order (Test)', [base_grp.id], cls.company)
        cls.u_dept_mgr = cls._make_user('deptord.mgr', 'Trưởng phòng Thường (Test)', [base_grp.id], cls.company)
        cls.u_staff = cls._make_user('deptord.staff', 'Nhân viên Xem (Test)', [base_grp.id], cls.company)

        Dept = cls.env['hr.department'].with_user(cls.u_hr).with_company(cls.company)
        cls.d_virtual = Dept.create({
            'name': 'Phòng Ảo Dự án (Test)',
            'company_id': cls.company.id,
            'tp_department_kind': 'virtual',
            'tp_sequence': 10,
        })
        cls.d_exec = Dept.create({
            'name': 'Ban Giám đốc',
            'company_id': cls.company.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 20,
        })
        cls.d_empty = Dept.create({
            'name': 'Phòng Trống (0 NV)',
            'company_id': cls.company.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 30,
        })
        cls.d_parent = Dept.create({
            'name': 'Phòng Kỹ thuật (Test)',
            'company_id': cls.company.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 40,
        })
        cls.d_child = Dept.create({
            'name': 'Tổ Hạ tầng (Test)',
            'company_id': cls.company.id,
            'parent_id': cls.d_parent.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 50,
        })
        cls.d_tail = Dept.create({
            'name': 'Phòng Tổng hợp (Test)',
            'company_id': cls.company.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 60,
        })
        cls.d_other = cls.env['hr.department'].with_user(cls.admin).with_company(cls.other_company).create({
            'name': 'Phòng Công Ty Khác (Test)',
            'company_id': cls.other_company.id,
            'tp_sequence': 10,
        })

        cls.job_lead = cls.env['hr.job'].with_company(cls.company).create({
            'name': 'Trưởng phòng (Test)',
            'company_id': cls.company.id,
        })
        cls.job_staff = cls.env['hr.job'].with_company(cls.company).create({
            'name': 'Kỹ sư (Test)',
            'company_id': cls.company.id,
        })

        cls.e_v1 = cls._make_emp('NV Ảo 1', cls.d_virtual, user=cls.u_sys_admin, job=cls.job_staff)
        cls.e_v2 = cls._make_emp('NV Ảo 2', cls.d_virtual, user=cls.u_biz_admin, job=cls.job_staff)
        cls.e_exec = cls._make_emp('Giám đốc Test', cls.d_exec, job=cls.job_lead)
        cls.e_p1 = cls._make_emp('Trưởng phòng KT', cls.d_parent, user=cls.u_dept_mgr, job=cls.job_lead, parent=cls.e_exec)
        cls.e_p2 = cls._make_emp('Nhân viên KT', cls.d_parent, user=cls.u_staff, job=cls.job_staff, parent=cls.e_p1)
        cls.e_c1 = cls._make_emp('Nhân viên Tổ HT', cls.d_child, job=cls.job_staff, parent=cls.e_p1)
        cls.e_t1 = cls._make_emp('Nhân viên TH', cls.d_tail, job=cls.job_staff, parent=cls.e_exec)
        cls.e_unassigned = cls._make_emp('Nhân viên Chưa Phân Phòng', False, job=cls.job_staff)

        cls.d_parent.write({'manager_id': cls.e_p1.id})
        cls.d_virtual.write({'manager_id': cls.e_v1.id})

        if 'tp.admin.delegation' in cls.env:
            deleg = cls.env['tp.admin.delegation'].with_user(cls.admin).with_company(cls.company)
            deleg._change(cls.u_sys_admin, cls.company, 'grant', 'Test SysAdmin DeptOrder', admin_level='system_admin')
            deleg._change(cls.u_biz_admin, cls.company, 'grant', 'Test BizAdmin DeptOrder', admin_level='admin')
        else:
            sys_grp = cls.env.ref('base.group_system')
            cls.u_sys_admin.write({'group_ids': [Command.link(sys_grp.id), Command.link(hr_mgr_grp.id)]})
            cls.u_biz_admin.write({'group_ids': [Command.link(sys_grp.id), Command.link(hr_mgr_grp.id)]})

    @classmethod
    def _restore_employee_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _make_user(cls, login, name, group_ids, company):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'company_id': company.id,
            'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set(group_ids)],
        })

    @classmethod
    def _make_emp(cls, name, dept, user=None, job=None, parent=None):
        return cls.env['hr.employee'].with_company(cls.company).create({
            'name': name,
            'company_id': cls.company.id,
            'department_id': dept.id if dept else False,
            'user_id': user.id if user else False,
            'job_id': job.id if job else False,
            'parent_id': parent.id if parent else False,
            'date_version': fields.Date.today(),
        })

    def _dept(self, actor=None):
        return self.env['hr.department'].with_user(actor or self.u_hr).with_company(self.company)

    def _emp_snapshot(self):
        emps = self.env['hr.employee'].with_company(self.company).search([('company_id', '=', self.company.id)], order='id')
        return [
            (e.id, e.department_id.id or 0, e.parent_id.id or 0, e.job_id.id or 0, e.sequence)
            for e in emps
        ]

    def _dept_struct_snapshot(self):
        depts = self._dept(self.admin).search([('company_id', '=', self.company.id)], order='id')
        return [
            (d.id, d.name, d.parent_id.id or 0, d.manager_id.id or 0, d.company_id.id, d.tp_department_kind)
            for d in depts
        ]

    def test_01_reorder_first_last_adjacent_virtual_and_preserves_hr_structure(self):
        before_emps = self._emp_snapshot()
        before_struct = self._dept_struct_snapshot()

        # Put Ban Giám đốc before Phòng Ảo Dự án
        res1 = self._dept(self.u_sys_admin).tp_reorder_department(
            self.d_exec.id, before_id=self.d_virtual.id, company_id=self.company.id,
        )
        self.assertTrue(res1['ok'])
        self.assertTrue(res1['changed'])
        self.assertEqual(res1['ordered_ids'], [
            self.d_exec.id, self.d_virtual.id, self.d_empty.id,
            self.d_parent.id, self.d_child.id, self.d_tail.id,
        ])

        # Move Phòng Ảo to the very end
        res2 = self._dept(self.u_sys_admin).tp_reorder_department(
            self.d_virtual.id, after_id=self.d_tail.id, company_id=self.company.id,
        )
        self.assertTrue(res2['ok'])
        self.assertEqual(res2['ordered_ids'], [
            self.d_exec.id, self.d_empty.id, self.d_parent.id,
            self.d_child.id, self.d_tail.id, self.d_virtual.id,
        ])

        # Swap adjacent parent & child departments: child becomes earlier visually while keeping parent_id!
        res3 = self._dept(self.u_hr).tp_reorder_department(
            self.d_child.id, before_id=self.d_parent.id, company_id=self.company.id,
        )
        self.assertEqual(res3['ordered_ids'], [
            self.d_exec.id, self.d_empty.id, self.d_child.id,
            self.d_parent.id, self.d_tail.id, self.d_virtual.id,
        ])

        # Zero HR structure / employee mutations
        self.assertEqual(self._emp_snapshot(), before_emps)
        self.assertEqual(self._dept_struct_snapshot(), before_struct)
        self.assertEqual(self.d_child.parent_id, self.d_parent)

        # No-op returns changed=False
        noop = self._dept(self.u_sys_admin).tp_reorder_department(
            self.d_child.id, after_id=self.d_empty.id, before_id=self.d_parent.id, company_id=self.company.id,
        )
        self.assertTrue(noop['ok'])
        self.assertFalse(noop['changed'])

        # Auto-created department appends at the end (MAX + 10), explicit sequence respected
        auto_dept = self._dept(self.u_hr).create({'name': 'Phòng Mới Auto (Test)', 'company_id': self.company.id})
        self.assertGreater(auto_dept.tp_sequence, self.d_virtual.tp_sequence)
        explicit_zero = self._dept(self.u_hr).create({
            'name': 'Phòng Explicit 0 (Test)', 'company_id': self.company.id, 'tp_sequence': 0,
        })
        self.assertEqual(explicit_zero.tp_sequence, 0)

    def test_02_rbac_permissions_live_revocation_and_cross_company_isolation(self):
        # Allowed actors
        for actor in (self.admin, self.u_sys_admin, self.u_biz_admin, self.u_hr):
            meta = self._dept(actor).tp_get_department_order_meta(self.company.id)
            self.assertTrue(meta['can_reorder'])
            res = self._dept(actor).tp_reorder_department(
                self.d_tail.id, before_id=self.d_exec.id, company_id=self.company.id,
            )
            self.assertTrue(res['ok'])

        before_seqs = {d.id: d.tp_sequence for d in self._dept(self.admin).search([('company_id', '=', self.company.id)])}

        # Blocked actors: regular employee and non-HR department manager (even of own dept!)
        for blocked in (self.u_staff, self.u_dept_mgr):
            meta = self._dept(blocked).tp_get_department_order_meta(self.company.id)
            self.assertEqual(meta, {'can_reorder': False})
            with self.assertRaises(AccessError):
                self._dept(blocked).tp_reorder_department(
                    self.d_parent.id, before_id=self.d_exec.id, company_id=self.company.id,
                )

        # Cross-company & invalid payloads rejected without changes
        with self.assertRaises(AccessError):
            self._dept(self.u_hr).tp_reorder_department(
                self.d_exec.id, before_id=self.d_virtual.id, company_id=self.other_company.id,
            )
        with self.assertRaises(AccessError):
            self.env['hr.department'].with_user(self.u_hr).with_company(self.company).tp_reorder_department(
                self.d_exec.id, before_id=self.d_other.id,
            )
        for bad_id in (0, False, True, -5, 'abc'):
            with self.assertRaises(ValidationError):
                self._dept(self.u_hr).tp_reorder_department(bad_id, before_id=self.d_virtual.id)

        # Multi-company user (admin) cannot mix departments across companies
        with self.assertRaises(ValidationError):
            self.env['hr.department'].with_user(self.admin).with_company(self.company).tp_reorder_department(
                self.d_exec.id, before_id=self.d_other.id,
            )

        # Archived department rejected
        archived = self._dept(self.u_hr).create({
            'name': 'Phòng Đã Lưu Trữ', 'company_id': self.company.id, 'active': False,
        })
        with self.assertRaises(ValidationError):
            self._dept(self.u_hr).tp_reorder_department(archived.id, before_id=self.d_exec.id)

        after_seqs = {d.id: d.tp_sequence for d in self._dept(self.admin).search([('company_id', '=', self.company.id)])}
        self.assertEqual(before_seqs, after_seqs)

        # Live permission revocation blocks immediately
        if 'tp.admin.delegation' in self.env:
            self.env['tp.admin.delegation'].with_user(self.admin).with_company(self.company)._change(
                self.u_biz_admin, self.company, 'revoke', 'Thu quyền kiểm thử',
            )
            with self.assertRaises(AccessError):
                self._dept(self.u_biz_admin).tp_reorder_department(
                    self.d_exec.id, before_id=self.d_virtual.id, company_id=self.company.id,
                )

    def test_03_concurrency_version_conflict_and_hidden_dept_anchors(self):
        meta_a = self._dept(self.u_sys_admin).tp_get_department_order_meta(self.company.id)
        v1 = meta_a['order_version']

        # Admin B updates first -> v2
        res_b = self._dept(self.u_hr).tp_reorder_department(
            self.d_tail.id, before_id=self.d_virtual.id, company_id=self.company.id, expected_version=v1,
        )
        self.assertTrue(res_b['ok'])
        v2 = res_b['order_version']
        self.assertNotEqual(v1, v2)

        # Admin A submits stale expected_version=v1 -> returns conflict=True without overwriting Admin B's order
        conflict = self._dept(self.u_sys_admin).tp_reorder_department(
            self.d_exec.id, before_id=self.d_virtual.id, company_id=self.company.id, expected_version=v1,
        )
        self.assertFalse(conflict['ok'])
        self.assertTrue(conflict['conflict'])
        self.assertEqual(conflict['order_version'], v2)
        self.assertEqual(conflict['ordered_ids'], res_b['ordered_ids'])

        # Admin A retries using fresh v2 and visible anchors skipping hidden empty dept d_empty
        # Current order: [d_tail, d_virtual, d_exec, d_empty, d_parent, d_child]
        res_retry = self._dept(self.u_sys_admin).tp_reorder_department(
            self.d_virtual.id, after_id=self.d_exec.id, before_id=self.d_parent.id,
            company_id=self.company.id, expected_version=v2,
        )
        self.assertTrue(res_retry['ok'])
        self.assertEqual(res_retry['ordered_ids'], [
            self.d_tail.id, self.d_exec.id, self.d_virtual.id,
            self.d_empty.id, self.d_parent.id, self.d_child.id,
        ])

    def test_04_cross_screen_readonly_and_excel_export_consistency(self):
        # Put Ban Giám đốc first, Phòng Tổng hợp second, Phòng Ảo third
        self._dept(self.u_sys_admin).tp_reorder_department(self.d_exec.id, before_id=self.d_virtual.id, company_id=self.company.id)
        self._dept(self.u_sys_admin).tp_reorder_department(self.d_tail.id, after_id=self.d_exec.id, before_id=self.d_virtual.id, company_id=self.company.id)
        # Reorder employees inside Phòng Ảo: e_v2 before e_v1 (Supreme Admin edits delegated-admin employee sequences cleanly)
        self.env['hr.employee'].with_user(self.admin).with_company(self.company).tp_reorder_in_department(
            self.e_v2.id, department_id=self.d_virtual.id, before_id=self.e_v1.id,
        )
        self.env.flush_all()

        domain = [('company_id', '=', self.company.id), ('active', '=', True)]
        # Admin grouped read_group
        admin_groups = self.env['hr.employee'].with_user(self.u_sys_admin).with_company(self.company).web_read_group(
            domain, ['department_id'], ['__count'], order='sequence ASC, id ASC',
        )['groups']
        admin_dept_ids = [g['department_id'][0] if g['department_id'] else False for g in admin_groups]
        self.assertEqual(admin_dept_ids[:3], [self.d_exec.id, self.d_tail.id, self.d_virtual.id])
        self.assertEqual(admin_dept_ids[-1], False)

        # Read-only employee sees exact same department & employee order
        pub = self.env['hr.employee.public'].with_user(self.u_staff).with_company(self.company)
        pub_groups = pub.web_read_group(domain, ['department_id'], ['__count'], order='sequence ASC, id ASC')['groups']
        self.assertEqual([g['department_id'][0] if g['department_id'] else False for g in pub_groups], admin_dept_ids)

        virt_members = pub.search([('company_id', '=', self.company.id), ('department_id', '=', self.d_virtual.id)])
        self.assertEqual(virt_members.ids, [self.e_v2.id, self.e_v1.id])

        # Overview and public overview match
        ws_hr = self.env['tp.hr.workspace'].with_user(self.u_hr).with_company(self.company)
        ws_pub = self.env['tp.hr.workspace'].with_user(self.u_staff).with_company(self.company)
        ov_ids = [d['id'] for d in ws_hr.get_overview()['departments']]
        pub_ov_ids = [d['id'] for d in ws_pub.get_public_overview()['departments']]
        self.assertEqual(ov_ids[:3], [self.d_exec.id, self.d_tail.id, self.d_virtual.id])
        self.assertEqual(pub_ov_ids, ov_ids)

        # Excel export keeps exact department order + intra-dept employee order
        xlsx = ws_hr._build_xlsx({'status': 'active'})
        wb = load_workbook(BytesIO(xlsx), data_only=False)
        main_rows = list(wb['Danh sách nhân viên'].iter_rows(values_only=True))
        banners = [row[0] for row in main_rows if isinstance(row[0], str) and 'nhân viên' in row[0] and 'Tổng số' not in row[0]]
        self.assertTrue(banners[0].startswith('Ban Giám đốc'))
        self.assertTrue(banners[1].startswith('Phòng Tổng hợp (Test)'))
        self.assertTrue(banners[2].startswith('Phòng Ảo Dự án (Test) (Phòng ảo)'))
        self.assertTrue(banners[-1].startswith('Chưa khai báo phòng ban'))

        detail_names = [row[2] for row in wb['Dữ liệu chi tiết'].iter_rows(values_only=True) if isinstance(row[0], int)]
        self.assertEqual(detail_names[0], self.e_exec.name)
        self.assertEqual(detail_names[1], self.e_t1.name)
        self.assertEqual(detail_names[2:4], [self.e_v2.name, self.e_v1.name])
        self.assertEqual(detail_names[-1], self.e_unassigned.name)
        wb.close()


@tagged('post_install', '-at_install', 'tp_dept_order_browser')
class TestDepartmentOrderHttp(HttpCase):
    def test_browser_department_drag_drop_desktop_mobile_and_regression(self):
        emp_model = self.env['hr.employee']
        sequence = emp_model._tp_code_sequence()
        seq_id = sequence.id
        self.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % seq_id)
        saved_lv, saved_ic = self.env.cr.fetchone()

        def _restore_seq():
            with self.registry.cursor() as cr:
                cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % seq_id, saved_lv, saved_ic])

        self.addCleanup(_restore_seq)
        emp_model._tp_reset_code_sequence(emp_model._tp_code_floor())

        company = self.env['res.company'].create({'name': 'Synthetic E2E Dept Order Co'})
        admin = self.env.ref('base.user_admin')
        admin.write({'company_ids': [Command.link(company.id)]})

        base_grp = self.env.ref('base.group_user')
        hr_mgr_grp = self.env.ref('hr.group_hr_manager')
        sys_pw = 'SynthSysAdmin#2026'
        adm2_pw = 'SynthAdmin2#2026'
        view_pw = 'SynthViewer#2026'

        Users = self.env['res.users'].with_context(no_reset_password=True)
        u_sys = Users.create({
            'name': 'Synthetic E2E SysAdmin', 'login': 'e2e.deptord.sysadmin', 'password': sys_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id])],
        })
        u_adm2 = Users.create({
            'name': 'Synthetic E2E Admin 2', 'login': 'e2e.deptord.admin2', 'password': adm2_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id, hr_mgr_grp.id])],
        })
        u_view = Users.create({
            'name': 'Synthetic E2E Viewer', 'login': 'e2e.deptord.viewer', 'password': view_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id])],
        })

        Dept = self.env['hr.department'].with_user(admin).with_company(company)
        d_virt = Dept.create({'name': 'Phòng Ảo E2E', 'company_id': company.id, 'tp_department_kind': 'virtual', 'tp_sequence': 10})
        d_exec = Dept.create({'name': 'Ban Giám đốc E2E', 'company_id': company.id, 'tp_department_kind': 'standard', 'tp_sequence': 20})
        d_empty = Dept.create({'name': 'Phòng Trống E2E', 'company_id': company.id, 'tp_department_kind': 'standard', 'tp_sequence': 30})
        d_tall = Dept.create({'name': 'Phòng Kỹ thuật E2E', 'company_id': company.id, 'tp_department_kind': 'standard', 'tp_sequence': 40})
        d_child = Dept.create({'name': 'Tổ Hạ tầng E2E', 'company_id': company.id, 'parent_id': d_tall.id, 'tp_department_kind': 'standard', 'tp_sequence': 50})
        d_tail = Dept.create({'name': 'Phòng Tổng hợp E2E', 'company_id': company.id, 'tp_department_kind': 'standard', 'tp_sequence': 60})

        codes = _pick_free_codes(self.env, 31)
        Emp = self.env['hr.employee'].with_company(company)
        e_sys = Emp.create({'name': 'SysAdmin E2E', 'tp_employee_code': codes[0], 'company_id': company.id, 'department_id': d_exec.id, 'user_id': u_sys.id})
        e_adm2 = Emp.create({'name': 'Admin2 E2E', 'tp_employee_code': codes[1], 'company_id': company.id, 'department_id': d_tail.id, 'user_id': u_adm2.id})
        e_v1 = Emp.create({'name': 'NV Ảo Alpha', 'tp_employee_code': codes[2], 'company_id': company.id, 'department_id': d_virt.id})
        e_v2 = Emp.create({'name': 'NV Ảo Beta', 'tp_employee_code': codes[3], 'company_id': company.id, 'department_id': d_virt.id})
        tall_emps = []
        for idx in range(12):
            tall_emps.append(Emp.create({
                'name': f'Kỹ sư E2E {idx + 1:02d}',
                'tp_employee_code': codes[4 + idx],
                'company_id': company.id,
                'department_id': d_tall.id,
                'user_id': u_view.id if idx == 0 else False,
            }))
        child_emps = []
        for idx in range(14):
            child_emps.append(Emp.create({
                'name': f'Nhân viên Hạ tầng {idx + 1:02d}',
                'tp_employee_code': codes[16 + idx],
                'company_id': company.id,
                'department_id': d_child.id,
            }))
        e_unassigned = Emp.create({'name': 'Chưa Xếp Phòng E2E', 'tp_employee_code': codes[30], 'company_id': company.id, 'department_id': False})
        d_tall.write({'manager_id': tall_emps[0].id})

        if 'tp.admin.delegation' in self.env:
            deleg = self.env['tp.admin.delegation'].with_user(admin).with_company(company)
            deleg._change(u_sys, company, 'grant', 'E2E SysAdmin', admin_level='system_admin')
            deleg._change(u_adm2, company, 'grant', 'E2E Admin2', admin_level='admin')
        else:
            sys_grp = self.env.ref('base.group_system')
            u_sys.write({'group_ids': [Command.link(sys_grp.id), Command.link(hr_mgr_grp.id)]})
            u_adm2.write({'group_ids': [Command.link(sys_grp.id), Command.link(hr_mgr_grp.id)]})

        self.env.flush_all()

        root = Path(__file__).resolve().parents[3]
        while not (root / 'scripts/tests/test_hr_department_order_browser.cjs').is_file():
            if root == root.parent:
                self.fail('Cannot locate scripts/tests/test_hr_department_order_browser.cjs')
            root = root.parent

        output = root / '.local/hr-dept-order-001/browser'
        output.mkdir(parents=True, exist_ok=True)
        fixture_path = output / 'fixture-private.json'

        self.authenticate(u_sys.login, sys_pw, session_extra={'context': {'lang': 'vi_VN'}})

        before_emp_snapshot = [
            (e.id, e.department_id.id or 0, e.parent_id.id or 0, e.job_id.id or 0)
            for e in (e_sys, e_adm2, e_v1, e_v2, *tall_emps, *child_emps, e_unassigned)
        ]

        with self.allow_requests():
            sys_cookies = [
                {'name': 'session_id', 'value': self.session.sid, 'url': self.base_url(), 'httpOnly': True},
                {'name': 'test_request_key', 'value': self.http_request_key, 'url': self.base_url()},
            ]
            fixture_path.write_text(json.dumps({
                'base': self.base_url(),
                'output': str(output),
                'testRequestKey': self.http_request_key,
                'companyId': company.id,
                'sysLogin': u_sys.login,
                'sysPassword': sys_pw,
                'sysCookies': sys_cookies,
                'admin2Login': u_adm2.login,
                'admin2Password': adm2_pw,
                'viewerLogin': u_view.login,
                'viewerPassword': view_pw,
                'departments': {
                    'virtual': {'id': d_virt.id, 'name': d_virt.name},
                    'exec': {'id': d_exec.id, 'name': d_exec.name},
                    'empty': {'id': d_empty.id, 'name': d_empty.name},
                    'tall': {'id': d_tall.id, 'name': d_tall.name},
                    'child': {'id': d_child.id, 'name': d_child.name},
                    'tail': {'id': d_tail.id, 'name': d_tail.name},
                },
                'employees': {
                    'v1': e_v1.id,
                    'v2': e_v2.id,
                    'tall0': tall_emps[0].id,
                    'tall1': tall_emps[1].id,
                    'unassigned': e_unassigned.id,
                },
            }), encoding='utf-8')
            self.addCleanup(lambda: fixture_path.unlink(missing_ok=True))

            env = {**os.environ, 'TP_DEPT_ORDER_FIXTURE': str(fixture_path)}
            proc = subprocess.run(
                ['node', str(root / 'scripts/tests/test_hr_department_order_browser.cjs')],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                encoding='utf-8',
                timeout=300,
                check=False,
            )
            if proc.returncode != 0:
                self.fail(
                    f'Playwright E2E failed (rc={proc.returncode}):\n'
                    f'STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}',
                )

        # Verify exported.xlsx downloaded by browser matches persisted DB department & employee order
        xlsx_path = output / 'exported.xlsx'
        self.assertTrue(xlsx_path.is_file(), 'Browser did not download exported.xlsx')

        def _cleanup_xlsx():
            for _ in range(5):
                try:
                    xlsx_path.unlink(missing_ok=True)
                    return
                except PermissionError:
                    time.sleep(0.1)

        self.addCleanup(_cleanup_xlsx)
        wb = load_workbook(BytesIO(xlsx_path.read_bytes()), data_only=False)
        main_rows = list(wb['Danh sách nhân viên'].iter_rows(values_only=True))
        banners = [
            row[0] for row in main_rows
            if isinstance(row[0], str) and 'nhân viên' in row[0] and 'Tổng số' not in row[0]
        ]
        self.assertTrue(banners[0].startswith(d_exec.name), f'Expected Ban Giám đốc first in XLSX, got {banners}')
        virt_idx = next(i for i, b in enumerate(banners) if d_virt.name in b)
        self.assertIn('(Phòng ảo)', banners[virt_idx])
        detail_names = [row[2] for row in wb['Dữ liệu chi tiết'].iter_rows(values_only=True) if isinstance(row[0], int)]
        self.assertLess(detail_names.index(e_v2.name), detail_names.index(e_v1.name))
        wb.close()

        # Verify persisted DB state after browser interactions
        self.env.invalidate_all()
        depts_after = self.env['hr.department'].with_company(company).search(
            [('company_id', '=', company.id)], order='tp_sequence, id',
        )
        self.assertEqual(depts_after[0].id, d_exec.id, 'Ban Giám đốc must remain persisted first after E2E')
        self.assertEqual(d_child.parent_id.id, d_tall.id, 'Parent/child org relationship must stay intact')
        self.assertEqual(d_tall.manager_id.id, tall_emps[0].id, 'Department manager must stay intact')
        after_emp_snapshot = [
            (e.id, e.department_id.id or 0, e.parent_id.id or 0, e.job_id.id or 0)
            for e in (e_sys, e_adm2, e_v1, e_v2, *tall_emps, *child_emps, e_unassigned)
        ]
        self.assertEqual(after_emp_snapshot, before_emp_snapshot)
