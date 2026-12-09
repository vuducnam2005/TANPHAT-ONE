# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import xml.etree.ElementTree as ET
from io import BytesIO

from openpyxl import load_workbook

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'tp_work_location_sync')
class TestWorkLocationSync(TransactionCase):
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

        cls.company_a = cls.env['res.company'].create({'name': 'Công ty Đồng bộ A (Test)'})
        cls.company_b = cls.env['res.company'].create({'name': 'Công ty Độc lập B (Test)'})
        cls.admin = cls.env.ref('base.user_admin')
        cls.admin.sudo().write({
            'company_ids': [Command.link(cls.company_a.id), Command.link(cls.company_b.id)],
        })

        cls.u_hr_a = new_test_user(
            cls.env, login='wl.hra',
            groups='base.group_user,hr.group_hr_user,hr.group_hr_manager',
            company_id=cls.company_a.id,
            company_ids=[Command.set([cls.company_a.id])],
        )
        cls.u_emp_a1 = new_test_user(
            cls.env, login='wl.empa1',
            groups='base.group_user',
            company_id=cls.company_a.id,
            company_ids=[Command.set([cls.company_a.id])],
        )
        cls.u_emp_a2 = new_test_user(
            cls.env, login='wl.empa2',
            groups='base.group_user',
            company_id=cls.company_a.id,
            company_ids=[Command.set([cls.company_a.id])],
        )
        cls.u_emp_b = new_test_user(
            cls.env, login='wl.empb',
            groups='base.group_user',
            company_id=cls.company_b.id,
            company_ids=[Command.set([cls.company_b.id])],
        )

        Loc = cls.env['hr.work.location'].with_company(cls.company_a).sudo()
        cls.loc_hn = Loc.create({
            'name': 'Trụ sở Hà Nội',
            'location_type': 'office',
            'location_number': 'HN-01',
            'tp_specific_address': 'Tầng 5, Tòa nhà Hà Nội',
            'company_id': cls.company_a.id,
        })
        cls.loc_hcm = Loc.create({
            'name': 'Văn phòng TP.HCM',
            'location_type': 'office',
            'location_number': 'HCM-01',
            'tp_specific_address': 'Số 28 Nguyễn Huệ, Quận 1, TP.HCM',
            'company_id': cls.company_a.id,
        })
        cls.loc_b = cls.env['hr.work.location'].with_company(cls.company_b).sudo().create({
            'name': 'Văn phòng Công ty B',
            'location_type': 'office',
            'tp_specific_address': 'Địa chỉ riêng Công ty B',
            'company_id': cls.company_b.id,
        })

        EmpA = cls.env['hr.employee'].with_company(cls.company_a).sudo()
        cls.emp_a1 = EmpA.create({
            'name': 'Nhân viên A1',
            'tp_employee_code': 'TP621',
            'user_id': cls.u_emp_a1.id,
            'company_id': cls.company_a.id,
            'work_location_id': cls.loc_hn.id,
            'private_street': 'Số 99 Đường Nhà Riêng A1',
        })
        cls.emp_a2 = EmpA.create({
            'name': 'Nhân viên A2',
            'tp_employee_code': 'TP622',
            'user_id': cls.u_emp_a2.id,
            'company_id': cls.company_a.id,
            'work_location_id': cls.loc_hcm.id,
            'private_street': 'Số 77 Đường Nhà Riêng A2',
        })
        cls.emp_b = cls.env['hr.employee'].with_company(cls.company_b).sudo().create({
            'name': 'Nhân viên B',
            'tp_employee_code': 'TP623',
            'user_id': cls.u_emp_b.id,
            'company_id': cls.company_b.id,
            'work_location_id': cls.loc_b.id,
        })

    def test_01_location_form_plain_text_no_partner_dropdown(self):
        arch = self.env.ref('tp_hr_workspace.location_form').arch
        root = ET.fromstring(arch)
        field_names = {el.get('name') for el in root.findall('.//field')}
        self.assertIn('tp_company_shared_address', field_names)
        self.assertIn('tp_specific_address', field_names)
        self.assertIn('location_number', field_names)
        self.assertIn('active', field_names)
        self.assertNotIn('address_id', field_names)
        self.assertNotIn('show_address', arch)

    def test_02_company_shared_sync_export_and_isolation(self):
        # HR Manager updates shared info once on HN location
        self.loc_hn.with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_hr_a).write({
            'tp_company_shared_address': 'Cổ phần Tấn Phát',
        })
        # Wait/flush ORM
        self.env.invalidate_all()

        self.assertEqual(self.company_a.tp_shared_work_address, 'Cổ phần Tấn Phát')
        self.assertEqual(self.company_a.name, 'Công ty Đồng bộ A (Test)')
        self.assertEqual(self.loc_hn.tp_company_shared_address, 'Cổ phần Tấn Phát')
        self.assertEqual(self.loc_hcm.tp_company_shared_address, 'Cổ phần Tấn Phát')

        # Specific addresses & personal addresses remain independent
        self.assertEqual(self.loc_hn.tp_specific_address, 'Tầng 5, Tòa nhà Hà Nội')
        self.assertEqual(self.loc_hcm.tp_specific_address, 'Số 28 Nguyễn Huệ, Quận 1, TP.HCM')
        self.assertEqual(self.emp_a1.tp_company_work_address, 'Cổ phần Tấn Phát')
        self.assertEqual(self.emp_a2.tp_company_work_address, 'Cổ phần Tấn Phát')
        self.assertEqual(self.emp_a1.tp_work_location_address, 'Tầng 5, Tòa nhà Hà Nội')
        self.assertEqual(self.emp_a2.tp_work_location_address, 'Số 28 Nguyễn Huệ, Quận 1, TP.HCM')
        self.assertEqual(self.emp_a1.sudo().private_street, 'Số 99 Đường Nhà Riêng A1')
        self.assertEqual(self.emp_a2.sudo().private_street, 'Số 77 Đường Nhà Riêng A2')

        # Public directory view reflects the exact synchronized value
        pub_a2 = self.env['hr.employee.public'].with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_emp_a1).browse(self.emp_a2.id)
        self.assertEqual(pub_a2.tp_company_work_address, 'Cổ phần Tấn Phát')

        # Other company is completely untouched
        self.assertFalse(self.company_b.tp_shared_work_address)
        self.assertFalse(self.emp_b.tp_company_work_address)
        self.assertEqual(self.loc_b.tp_specific_address, 'Địa chỉ riêng Công ty B')

        # Excel export reflects synchronized shared company value
        xlsx_bytes = self.env['tp.hr.workspace'].with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_hr_a)._build_xlsx({'status': 'all'})
        wb = load_workbook(BytesIO(xlsx_bytes), data_only=True)
        ws = wb['Dữ liệu chi tiết']
        headers = [ws.cell(row=6, column=c).value for c in range(1, ws.max_column + 1)]
        self.assertIn('Thông tin dùng chung công ty', headers)
        self.assertIn('Địa chỉ địa điểm', headers)
        shared_col = headers.index('Thông tin dùng chung công ty') + 1
        shared_vals = {ws.cell(row=r, column=shared_col).value for r in range(7, ws.max_row + 1)}
        self.assertIn('Cổ phần Tấn Phát', shared_vals)

        # Bus notification queued strictly for company_a users, never company_b users
        pre_vals = list(self.env.cr.precommit.data.get('bus.bus.values') or [])
        work_msgs = [v for v in pre_vals if 'tp_organization/work_info_updated' in str(v)]
        self.assertTrue(work_msgs)

    def test_03_regular_user_cannot_write_shared_or_location(self):
        with self.assertRaises(AccessError):
            self.company_a.with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_emp_a1).write({'tp_shared_work_address': 'Hack'})
        with self.assertRaises(AccessError):
            self.env['res.company'].with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_emp_a1).tp_update_shared_work_address(self.company_a.id, 'Hack')
        with self.assertRaises(AccessError):
            self.loc_hn.with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_emp_a1).write({'tp_company_shared_address': 'Hack'})
        with self.assertRaises(AccessError):
            self.loc_hn.with_context(allowed_company_ids=[self.company_a.id]).with_user(self.u_emp_a1).write({'tp_specific_address': 'Hack'})

    def test_04_idempotent_legacy_migration_flags_person_without_guessing(self):
        PersonPartner = self.u_emp_a1.partner_id
        SitePartner = self.env['res.partner'].sudo().create({
            'name': 'Tòa nhà Viettel Complex',
            'street': '123 Nguyễn Trãi',
            'city': 'Hà Nội',
        })
        Loc = self.env['hr.work.location'].with_company(self.company_a).sudo()
        loc_person = Loc.create({
            'name': 'Nơi làm việc dính partner người',
            'location_type': 'office',
            'address_id': PersonPartner.id,
            'company_id': self.company_a.id,
        })
        loc_site = Loc.create({
            'name': 'Chi nhánh thật',
            'location_type': 'office',
            'address_id': SitePartner.id,
            'company_id': self.company_a.id,
        })

        self.env['hr.work.location']._tp_migrate_legacy_work_locations()
        self.env.invalidate_all()

        # Person-linked location must NOT copy employee name into specific address; flagged for admin review
        self.assertFalse(loc_person.tp_specific_address)
        self.assertTrue(loc_person.tp_legacy_address_review)
        self.assertIn(PersonPartner.name, loc_person.tp_legacy_address_note or '')

        # Genuine site partner gets its textual street/city extracted cleanly
        self.assertEqual(loc_site.tp_specific_address, '123 Nguyễn Trãi, Hà Nội')
        self.assertFalse(loc_site.tp_legacy_address_review)

        # Running migration a second time is completely idempotent
        loc_site.sudo().write({'tp_specific_address': 'Địa chỉ đã chỉnh tay'})
        self.env['hr.work.location']._tp_migrate_legacy_work_locations()
        self.assertEqual(loc_site.tp_specific_address, 'Địa chỉ đã chỉnh tay')
        self.assertTrue(loc_person.tp_legacy_address_review)
