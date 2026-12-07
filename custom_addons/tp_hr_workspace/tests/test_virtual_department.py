# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Automated tests for Virtual Departments in HR Workspace (DEC-080, Cases 1-3)."""
from io import BytesIO

from openpyxl import load_workbook

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestVirtualDepartment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_employee_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env['res.company'].create({'name': 'Synthetic Virtual Dept Co'})
        cls.other_company = cls.env['res.company'].create({'name': 'Synthetic Other Virtual Co'})
        cls.admin = cls.env.ref('base.user_admin')
        cls.admin.write({'company_ids': [Command.link(cls.company.id), Command.link(cls.other_company.id)]})

        base_grp = cls.env.ref('base.group_user')
        hr_user_grp = cls.env.ref('hr.group_hr_user')
        hr_mgr_grp = cls.env.ref('hr.group_hr_manager')

        cls.u_hr = cls._make_user('vdept.hr', 'HR Virtual Test', [base_grp.id, hr_user_grp.id, hr_mgr_grp.id], cls.company)
        cls.u_mgr_std = cls._make_user('vdept.mgr.std', 'Trưởng phòng Thường (Test)', [base_grp.id], cls.company)
        cls.u_mgr_virt = cls._make_user('vdept.mgr.virt', 'Trưởng phòng Ảo (Test)', [base_grp.id], cls.company)
        cls.u_emp = cls._make_user('vdept.emp', 'Nhân viên Chuyển Phòng (Test)', [base_grp.id], cls.company)
        cls.u_staff = cls._make_user('vdept.staff', 'Nhân viên Thường (Test)', [base_grp.id], cls.company)

        Dept = cls.env['hr.department'].with_user(cls.u_hr).with_company(cls.company)
        cls.dept_std = Dept.create({
            'name': 'Phòng Kỹ thuật (Test)',
            'company_id': cls.company.id,
            'tp_department_kind': 'standard',
            'tp_sequence': 10,
        })
        cls.dept_virt = Dept.create({
            'name': 'Ban Dự án Cao tốc Bắc Nam (Test)',
            'company_id': cls.company.id,
            'tp_department_kind': 'virtual',
            'tp_sequence': 20,
        })
        cls.emp_mgr_std = cls._make_emp(cls.u_mgr_std, cls.dept_std)
        cls.emp_mgr_virt = cls._make_emp(cls.u_mgr_virt, cls.dept_virt)
        cls.dept_std.write({'manager_id': cls.emp_mgr_std.id})
        cls.dept_virt.write({'manager_id': cls.emp_mgr_virt.id})
        cls.emp_mover = cls._make_emp(cls.u_emp, cls.dept_virt, parent=cls.emp_mgr_virt)
        cls.emp_staff = cls._make_emp(cls.u_staff, cls.dept_std, parent=cls.emp_mgr_std)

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
    def _make_emp(cls, user, dept, parent=False):
        return cls.env['hr.employee'].with_company(cls.company).create({
            'name': user.name,
            'company_id': cls.company.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'date_version': fields.Date.today(),
        })

    def _ws(self, actor=None):
        return self.env['tp.hr.workspace'].with_user(actor or self.u_hr).with_context(
            allowed_company_ids=[self.company.id],
        )

    def test_01_virtual_department_crud_filters_overview_export_and_transfer(self):
        """Case 1: Full HR lifecycle for virtual departments without double counting or separate HR model."""
        self.assertEqual(self.dept_std.tp_department_kind, 'standard')
        self.assertFalse(self.dept_std.tp_is_virtual)
        self.assertEqual(self.dept_virt.tp_department_kind, 'virtual')
        self.assertTrue(self.dept_virt.tp_is_virtual)
        self.assertEqual(self.emp_mover.tp_department_kind, 'virtual')
        self.assertEqual(self.emp_staff.tp_department_kind, 'standard')

        # Overview totals: 4 active employees total, 2 in standard + 2 in virtual (zero double count!)
        ov_all = self._ws().get_overview()
        self.assertEqual(ov_all['total'], 4)
        self.assertEqual(sum(d['count'] for d in ov_all['departments']), 4)
        dept_map = {d['id']: d for d in ov_all['departments']}
        self.assertFalse(dept_map[self.dept_std.id]['is_virtual'])
        self.assertEqual(dept_map[self.dept_std.id]['department_kind'], 'standard')
        self.assertTrue(dept_map[self.dept_virt.id]['is_virtual'])
        self.assertEqual(dept_map[self.dept_virt.id]['department_kind'], 'virtual')

        # Filter by department_kind = virtual / standard
        ov_virt = self._ws().get_overview({'department_kind': 'virtual'})
        self.assertEqual(ov_virt['total'], 2)
        self.assertTrue(all(d['is_virtual'] for d in ov_virt['departments']))
        ov_std = self._ws().get_overview({'department_kind': 'standard'})
        self.assertEqual(ov_std['total'], 2)
        self.assertTrue(all(not d['is_virtual'] for d in ov_std['departments']))

        # Public directory overview also carries virtual flags & no double count
        pub_ov = self._ws(self.u_staff).get_public_overview()
        self.assertEqual(pub_ov['total'], 4)
        self.assertEqual(sum(d['count'] for d in pub_ov['departments']), 4)
        pub_virt = self._ws(self.u_staff).get_public_overview({'department_kind': 'virtual'})
        self.assertEqual(pub_virt['total'], 2)

        # Org hierarchy (hierarchy_read) returns employees inside the virtual department with tp_department_kind
        hier = self.env['hr.employee'].with_user(self.u_hr).with_company(self.company).with_context(
            tp_hr_hierarchy=True,
        ).hierarchy_read(
            [('company_id', '=', self.company.id)],
            {'id': {}, 'name': {}, 'parent_id': {'fields': {'display_name': {}}}, 'tp_department_kind': {}},
            'parent_id',
        )
        h_map = {row['id']: row for row in hier}
        self.assertIn(self.emp_mgr_virt.id, h_map)
        self.assertEqual(h_map[self.emp_mgr_virt.id]['tp_department_kind'], 'virtual')

        # Drag-drop reorder inside virtual department works identically to standard departments
        reordered = self.env['hr.employee'].with_user(self.u_hr).with_company(self.company).tp_reorder_in_department(
            self.emp_mover.id, department_id=self.dept_virt.id, before_id=self.emp_mgr_virt.id,
        )
        self.assertTrue(reordered['ok'])
        self.assertEqual(reordered['ordered_ids'][0], self.emp_mover.id)
        self.assertLess(self.emp_mover.sequence, self.emp_mgr_virt.sequence)

        # Excel export shows "(Phòng ảo)" on department banner and virtual label on detail sheet
        xlsx_bytes = self._ws()._build_xlsx({'status': 'active'})
        wb = load_workbook(BytesIO(xlsx_bytes), data_only=False)
        sheet_text = '\n'.join(
            str(cell) for row in wb['Danh sách nhân viên'].iter_rows(values_only=True) for cell in row if cell
        )
        self.assertIn('(Phòng ảo)', sheet_text)
        detail_text = '\n'.join(
            str(cell) for row in wb['Dữ liệu chi tiết'].iter_rows(values_only=True) for cell in row if cell
        )
        self.assertIn('Phòng ảo', detail_text)
        wb.close()

        # Transfer employee from virtual -> standard via the official reviewed transfer wizard: total stays 4, never duplicates
        wiz = self.env['tp.hr.role.wizard'].with_user(self.admin).with_context(
            allowed_company_ids=[self.company.id],
        ).create({
            'employee_id': self.emp_mover.id,
            'change_kind': 'transfer',
            'target_department_id': self.dept_std.id,
            'reason': 'Synthetic điều chuyển từ phòng ảo sang phòng thường',
        })
        wiz.action_preview()
        wiz.action_apply()
        self.emp_mover.invalidate_recordset()
        self.assertEqual(self.emp_mover.tp_department_kind, 'standard')
        self.assertEqual(self._ws().get_overview({'department_kind': 'standard'})['total'], 3)
        self.assertEqual(self._ws().get_overview({'department_kind': 'virtual'})['total'], 1)
        self.assertEqual(self._ws().get_overview()['total'], 4)

    def test_02_virtual_department_attendance_and_request_integration(self):
        """Case 2: Virtual department employees appear in Attendance sheet/mine and Request routing."""
        AttDay = self.env['tp.hr.attendance.day'].with_user(self.u_hr).with_context(
            allowed_company_ids=[self.company.id],
        )
        sheet = AttDay.tp_sheet({'mode': 'day', 'date': fields.Date.today().isoformat()})
        dept_opts = {d['id']: d for d in sheet['departments']}
        self.assertIn(self.dept_virt.id, dept_opts)
        self.assertIn('(Phòng ảo)', dept_opts[self.dept_virt.id]['name'])
        self.assertTrue(dept_opts[self.dept_virt.id]['is_virtual'])

        # Filter Bảng chấm công strictly by virtual department
        filtered = AttDay.tp_sheet({
            'mode': 'day',
            'date': fields.Date.today().isoformat(),
            'department_id': self.dept_virt.id,
        })
        emp_ids = {r['id'] for r in filtered['rows']}
        self.assertEqual(emp_ids, {self.emp_mgr_virt.id, self.emp_mover.id})

        # Công của tôi works identically for employee in virtual department
        mine = self.env['tp.hr.attendance.day'].with_user(self.u_emp).with_context(
            allowed_company_ids=[self.company.id],
        ).tp_mine({'mode': 'week', 'date': fields.Date.today().isoformat()})
        self.assertTrue(mine['has_employee'])
        self.assertEqual(mine['employee']['department'], self.dept_virt.name)

    def test_03_non_hr_and_department_manager_cannot_modify_department_kind_or_structure(self):
        """Case 3: Non-HR regular employee and non-HR department manager cannot abuse virtual departments."""
        # Regular staff cannot create a virtual department
        with self.assertRaises(AccessError):
            self.env['hr.department'].with_user(self.u_staff).with_company(self.company).create({
                'name': 'Phòng Ảo Trái Phép',
                'company_id': self.company.id,
                'tp_department_kind': 'virtual',
            })

        # Regular staff cannot flip an existing department to virtual
        with self.assertRaises(AccessError):
            self.dept_std.with_user(self.u_staff).write({'tp_department_kind': 'virtual'})

        # Even a department manager (non-HR, non-Admin) is blocked by our structural guard from editing/reclassifying/deleting
        with self.assertRaises(AccessError):
            self.dept_virt.with_user(self.u_mgr_virt).write({'tp_department_kind': 'standard'})
        with self.assertRaises(AccessError):
            self.dept_virt.with_user(self.u_mgr_virt).write({'name': 'Đổi tên trái phép'})
        with self.assertRaises(AccessError):
            self.dept_virt.with_user(self.u_mgr_virt).unlink()
        with self.assertRaises(AccessError):
            self.env['hr.employee'].with_user(self.u_mgr_virt).with_company(self.company).tp_reorder_in_department(
                self.emp_mover.id, department_id=self.dept_virt.id, before_id=self.emp_mgr_virt.id,
            )
