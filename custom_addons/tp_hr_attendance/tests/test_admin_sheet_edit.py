"""Tests for System Admin full attendance sheet editing & note deletion (ATT-ADMIN-SHEET-EDIT-001).

Verifies:
- Strict RBAC: ONLY Supreme Admin and delegated System Admins (DEC-076) may edit/clear sheet rows or notes.
  Business/Delegated Admins, HR Managers, plain employees, and cross-company callers are refused.
- Note deletion clears auto-generated notes ("Đã điều chỉnh công: ...", "Không có dữ liệu trong kỳ",
  manual notes, approved request notes) cleanly on both Web (`tp_sheet`) and Excel (`tp_export_sheet`),
  persists across period views, and preserves underlying correction audit records.
- Full row editing updates every column (code, name, machine ID, job, late count, late minutes, absent
  days, worked days, note) identically on Web and Excel without mutating `hr.employee` master records
  or leaking private admin reasons to colleagues.
- Per-day late minutes override, day manual note, adjustment-note suppression, and `tp_admin_clear_day_note`.
"""
import base64
import json
from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import AttendanceCase
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE

MON = date(2026, 11, 9)
SUN = date(2026, 11, 15)


@tagged('post_install', '-at_install', 'attendance_admin_sheet_edit')
class TestAttendanceAdminSheetEdit(AttendanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.supreme = Users.create({
            'name': 'Synthetic Sheet Supreme Admin',
            'login': 'attsheet.synthetic.supreme',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('base.group_system').id,
                cls.env.ref('tp_admin_delegation.group_original_admin').id,
                cls.env.ref('tp_admin_delegation.group_supreme_admin').id,
            ])],
        })
        cls.sys_admin = Users.create({
            'name': 'Synthetic Sheet System Admin',
            'login': 'attsheet.synthetic.sysadmin',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.biz_admin = Users.create({
            'name': 'Synthetic Sheet Business Admin',
            'login': 'attsheet.synthetic.bizadmin',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.env['tp.admin.delegation'].with_user(cls.supreme).with_context(
            allowed_company_ids=[cls.company.id],
        )._change(cls.sys_admin, cls.company, 'grant', 'Synthetic system admin', admin_level='system_admin')
        cls.env['tp.admin.delegation'].with_user(cls.supreme).with_context(
            allowed_company_ids=[cls.company.id],
        )._change(cls.biz_admin, cls.company, 'grant', 'Synthetic business admin', admin_level='admin')

        cls.company_b = cls.env['res.company'].create({'name': 'Synthetic Sheet Company B'})
        cls.emp_other_co = cls.env['hr.employee'].with_company(cls.company_b).with_context(
            _tp_roster_write=_ROSTER_WRITE,
        ).create({
            'name': 'Synthetic Other Company Emp',
            'tp_employee_code': 'TP988',
            'company_id': cls.company_b.id,
        })

    def _ov(self, user):
        return self.env_for(user)['tp.hr.attendance.sheet.override']

    def _day(self, user):
        return self.env_for(user)['tp.hr.attendance.day']

    def _corr(self, user):
        return self.env_for(user)['tp.hr.attendance.correction']

    def test_01_rbac_only_supreme_and_system_admin_allowed(self):
        d1, d2 = MON.isoformat(), SUN.isoformat()
        # Non-system-admins (viewer, HR manager, delegated business admin) are strictly refused everywhere.
        for user in (self.viewer, self.manager, self.biz_admin):
            Ov = self._ov(user)
            with self.assertRaises(AccessError, msg=user.login):
                Ov.tp_admin_sheet_row_info(self.emp_a.id, d1, d2)
            with self.assertRaises(AccessError, msg=user.login):
                Ov.tp_admin_clear_sheet_note(self.emp_a.id, d1, d2)
            with self.assertRaises(AccessError, msg=user.login):
                Ov.tp_admin_save_sheet_row(self.emp_a.id, d1, d2, {'note': {'mode': 'custom', 'value': 'Fake'}})
            with self.assertRaises(AccessError, msg=user.login):
                Ov.tp_admin_reset_sheet_row(self.emp_a.id, d1, d2)
            with self.assertRaises(AccessError, msg=user.login):
                Ov.tp_admin_clear_day_note(self.emp_a.id, d1)
            sheet = self._day(user).tp_sheet({'mode': 'week', 'date': d1})
            self.assertFalse(sheet['can_admin_edit'], user.login)

        # Direct ORM create/write/unlink on override model is refused for plain users and even HR manager.
        with self.assertRaises(AccessError):
            self._ov(self.viewer).create({
                'company_id': self.company.id, 'employee_id': self.emp_a.id,
                'date_from': MON, 'date_to': SUN, 'note_mode': 'cleared',
            })

        # Cross-company employee is refused even for Supreme Admin.
        with self.assertRaises(UserError):
            self._ov(self.supreme).tp_admin_clear_sheet_note(self.emp_other_co.id, d1, d2)

        # Both Supreme Admin and co-equal System Admin succeed (DEC-076).
        for admin in (self.supreme, self.sys_admin):
            sheet = self._day(admin).tp_sheet({'mode': 'week', 'date': d1})
            self.assertTrue(sheet['can_admin_edit'], admin.login)
            res = self._ov(admin).tp_admin_clear_sheet_note(self.emp_a.id, d1, d2, 'Kiểm tra quyền')
            self.assertTrue(res['has_override'])
            info = self._ov(admin).tp_admin_sheet_row_info(self.emp_a.id, d1, d2)
            self.assertEqual(info['fields']['note']['mode'], 'cleared')

    def test_02_clear_note_removes_adjustment_and_no_data_notes_across_web_and_excel(self):
        d1, d2 = MON.isoformat(), SUN.isoformat()
        # Admin adjusts emp_a on Monday -> generates "Đã điều chỉnh công: 09/11".
        self._corr(self.supreme).tp_admin_edit_day(self.emp_a.id, d1, 8.0, 17.0, 'Sửa công thứ Hai')
        DaySup = self._day(self.supreme)
        sheet_before = DaySup.tp_sheet({'mode': 'week', 'date': d1})
        row_a_before = next(r for r in sheet_before['rows'] if r['id'] == self.emp_a.id)
        row_b_before = next(r for r in sheet_before['rows'] if r['id'] == self.emp_b.id)
        self.assertIn('Đã điều chỉnh công: 09/11', row_a_before['note'])
        self.assertEqual(row_b_before['note'], 'Không có dữ liệu trong kỳ')

        # System Admin deletes both notes in 1 call each.
        self._ov(self.sys_admin).tp_admin_clear_sheet_note(self.emp_a.id, d1, d2)
        self._ov(self.supreme).tp_admin_clear_sheet_note(self.emp_b.id, d1, d2)

        # Web sheet immediately shows empty notes.
        sheet_after = DaySup.tp_sheet({'mode': 'week', 'date': d1})
        row_a_after = next(r for r in sheet_after['rows'] if r['id'] == self.emp_a.id)
        row_b_after = next(r for r in sheet_after['rows'] if r['id'] == self.emp_b.id)
        self.assertEqual(row_a_after['note'], '')
        self.assertEqual(row_a_after['note_mode'], 'cleared')
        self.assertEqual(row_b_after['note'], '')

        # Excel export matches Web 100%: both note cells are blank!
        xlsx = DaySup.tp_export_sheet({'mode': 'week', 'date': d1})
        wb = load_workbook(BytesIO(base64.b64decode(xlsx['data'])), data_only=True)
        ws = wb['Report']
        note_col = ws.max_column
        r_a = next(r for r in range(7, ws.max_row + 1) if ws.cell(r, 2).value == self.emp_a.tp_employee_code)
        r_b = next(r for r in range(7, ws.max_row + 1) if ws.cell(r, 2).value == self.emp_b.tp_employee_code)
        self.assertIsNone(ws.cell(r_a, note_col).value)
        self.assertIsNone(ws.cell(r_b, note_col).value)

        # Switching to Month view keeps "Đã điều chỉnh công: 09/11" suppressed while correction audit stays intact.
        month_sheet = DaySup.tp_sheet({'mode': 'month', 'date': d1})
        row_a_month = next(r for r in month_sheet['rows'] if r['id'] == self.emp_a.id)
        self.assertNotIn('Đã điều chỉnh công: 09/11', row_a_month['note'])
        corr_count = self.env['tp.hr.attendance.correction'].sudo().search_count([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON), ('state', '=', 'approved'),
        ])
        self.assertEqual(corr_count, 1)

        # Restoring row brings back the automatic adjustment note cleanly.
        self._ov(self.supreme).tp_admin_reset_sheet_row(self.emp_a.id, d1, d2)
        sheet_restored = DaySup.tp_sheet({'mode': 'week', 'date': d1})
        row_a_restored = next(r for r in sheet_restored['rows'] if r['id'] == self.emp_a.id)
        self.assertIn('Đã điều chỉnh công: 09/11', row_a_restored['note'])
        self.assertFalse(row_a_restored['has_override'])

    def test_03_full_row_edit_every_column_syncs_web_and_excel_without_corrupting_hr(self):
        d1, d2 = MON.isoformat(), SUN.isoformat()
        orig_name, orig_code = self.emp_a.name, self.emp_a.tp_employee_code
        secret_reason = 'Lý do nội bộ riêng tư 999'

        self._ov(self.supreme).tp_admin_save_sheet_row(
            self.emp_a.id, d1, d2,
            {
                'code': {'mode': 'custom', 'value': 'TP-EDIT'},
                'name': {'mode': 'custom', 'value': 'Nguyễn Văn Đã Sửa'},
                'machine_code': {'mode': 'custom', 'value': '8899'},
                'job': {'mode': 'custom', 'value': 'Trưởng nhóm Kỹ thuật'},
                'late_count': {'mode': 'custom', 'value': 2},
                'late_minutes': {'mode': 'custom', 'value': 35},
                'absent_days': {'mode': 'custom', 'value': '1.5'},
                'worked_days': {'mode': 'custom', 'value': '4.5'},
                'note': {'mode': 'custom', 'value': 'Đã đối chiếu bảng công tháng'},
            },
            reason=secret_reason,
        )

        # Web sheet reflects every single edited column; private reason never leaks to colleague!
        sheet_col = self._day(self.viewer).tp_sheet({'mode': 'week', 'date': d1})
        self.assertNotIn(secret_reason, json.dumps(sheet_col, ensure_ascii=False))
        row_a = next(r for r in sheet_col['rows'] if r['id'] == self.emp_a.id)
        self.assertEqual(row_a['code'], 'TP-EDIT')
        self.assertEqual(row_a['name'], 'Nguyễn Văn Đã Sửa')
        self.assertEqual(row_a['machine_code'], '8899')
        self.assertEqual(row_a['job'], 'Trưởng nhóm Kỹ thuật')
        self.assertEqual(row_a['late']['count'], 2)
        self.assertEqual(row_a['late']['minutes'], 35)
        self.assertEqual(row_a['absent']['days'], 1.5)
        self.assertEqual(row_a['note'], 'Đã đối chiếu bảng công tháng')

        # Master HR employee stays 100% untouched.
        self.emp_a.invalidate_recordset()
        self.assertEqual((self.emp_a.name, self.emp_a.tp_employee_code), (orig_name, orig_code))

        # Excel export matches every edited column identically!
        xlsx = self._day(self.supreme).tp_export_sheet({'mode': 'week', 'date': d1})
        wb = load_workbook(BytesIO(base64.b64decode(xlsx['data'])), data_only=True)
        ws = wb['Report']
        r_a = next(r for r in range(7, ws.max_row + 1) if ws.cell(r, 2).value == 'TP-EDIT')
        late_col = 6 + 7 + 1  # 6 identity + 7 week days + 1
        self.assertEqual(ws.cell(r_a, 3).value, 'Nguyễn Văn Đã Sửa')
        self.assertEqual(ws.cell(r_a, 4).value, 8899)
        self.assertEqual(ws.cell(r_a, 5).value, 'Trưởng nhóm Kỹ thuật')
        self.assertEqual(ws.cell(r_a, late_col).value, 2)
        self.assertEqual(ws.cell(r_a, late_col + 1).value, 35)
        self.assertEqual(ws.cell(r_a, late_col + 2).value, 4.5)
        self.assertEqual(ws.cell(r_a, late_col + 3).value, 'Đã đối chiếu bảng công tháng')

        # Clearing numeric & text fields produces None / '' cleanly on Web and blank cells in Excel.
        self._ov(self.sys_admin).tp_admin_save_sheet_row(
            self.emp_a.id, d1, d2,
            {
                'machine_code': {'mode': 'cleared', 'value': ''},
                'job': {'mode': 'cleared', 'value': ''},
                'late_count': {'mode': 'cleared', 'value': ''},
                'late_minutes': {'mode': 'cleared', 'value': ''},
                'absent_days': {'mode': 'cleared', 'value': ''},
                'worked_days': {'mode': 'cleared', 'value': ''},
                'note': {'mode': 'cleared', 'value': ''},
            },
        )
        sheet_clr = self._day(self.supreme).tp_sheet({'mode': 'week', 'date': d1})
        row_clr = next(r for r in sheet_clr['rows'] if r['id'] == self.emp_a.id)
        self.assertEqual((row_clr['machine_code'], row_clr['job'], row_clr['note']), ('', '', ''))
        self.assertIsNone(row_clr['late']['count'])
        self.assertIsNone(row_clr['late']['minutes'])
        self.assertIsNone(row_clr['absent']['days'])

        xlsx_clr = self._day(self.supreme).tp_export_sheet({'mode': 'week', 'date': d1})
        wb_clr = load_workbook(BytesIO(base64.b64decode(xlsx_clr['data'])), data_only=True)
        ws_clr = wb_clr['Report']
        r_clr = next(r for r in range(7, ws_clr.max_row + 1) if ws_clr.cell(r, 2).value == 'TP-EDIT')
        self.assertIsNone(ws_clr.cell(r_clr, 4).value)
        self.assertIsNone(ws_clr.cell(r_clr, 5).value)
        self.assertIsNone(ws_clr.cell(r_clr, late_col).value)
        self.assertIsNone(ws_clr.cell(r_clr, late_col + 1).value)
        self.assertIsNone(ws_clr.cell(r_clr, late_col + 2).value)
        self.assertIsNone(ws_clr.cell(r_clr, late_col + 3).value)

        # Validation rejects invalid inputs cleanly.
        with self.assertRaises(ValidationError):
            self._ov(self.supreme).tp_admin_save_sheet_row(
                self.emp_a.id, d1, d2, {'late_minutes': {'mode': 'custom', 'value': -5}},
            )
        with self.assertRaises(ValidationError):
            self._ov(self.supreme).tp_admin_save_sheet_row(
                self.emp_a.id, d1, d2, {'name': {'mode': 'custom', 'value': '   '}},
            )

    def test_04_per_day_late_override_manual_note_and_clear_day_note(self):
        d1 = MON.isoformat()
        self._corr(self.supreme).tp_admin_edit_day(
            self.emp_a.id, d1, 8.75, 17.0, 'Đi gặp đối tác',
            late_minutes=15,
            manual_note='Làm việc ngoài hiện trường buổi sáng',
            suppress_adjustment_note=True,
        )
        DaySup = self._day(self.supreme)
        sheet = DaySup.tp_sheet({'mode': 'day', 'date': d1})
        row_a = next(r for r in sheet['rows'] if r['id'] == self.emp_a.id)
        self.assertEqual((row_a['late']['count'], row_a['late']['minutes']), (1, 15))
        self.assertIn('Làm việc ngoài hiện trường buổi sáng', row_a['note'])
        self.assertNotIn('Đã điều chỉnh công', row_a['note'])

        person = DaySup.tp_person({'employee_id': self.emp_a.id, 'mode': 'day', 'date': d1})
        day_row = next(r for r in person['rows'] if r['date'] == d1)
        self.assertIn('Làm việc ngoài hiện trường buổi sáng', day_row['day_note'])

        # Clear single day note via System Admin RPC.
        self._ov(self.sys_admin).tp_admin_clear_day_note(self.emp_a.id, d1)
        person_after = DaySup.tp_person({'employee_id': self.emp_a.id, 'mode': 'day', 'date': d1})
        day_row_after = next(r for r in person_after['rows'] if r['date'] == d1)
        self.assertEqual(day_row_after['day_note'], '')
        sheet_after = DaySup.tp_sheet({'mode': 'day', 'date': d1})
        row_a_after = next(r for r in sheet_after['rows'] if r['id'] == self.emp_a.id)
        self.assertEqual(row_a_after['note'], '')
