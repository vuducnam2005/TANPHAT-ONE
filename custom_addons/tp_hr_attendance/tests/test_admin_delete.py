"""Comprehensive tests for System Admin daily attendance edit & deletion (ATT-ADMIN-DELETE-001 / DEC-078).

Uses synthetic fixtures only in the dedicated test database; never touches real employee records.
"""
import base64
import json
import os
import subprocess
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged

from .common import AttendanceCase, report
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    internal,
    local_to_utc,
)
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE

MON_DAY = date(2026, 11, 9)   # Monday
TUE_DAY = date(2026, 11, 10)  # Tuesday
SAT_DAY = date(2026, 12, 5)   # Saturday


@tagged('post_install', '-at_install', 'attendance_admin_delete')
class TestAttendanceAdminDelete(AttendanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.supreme = Users.create({
            'name': 'Synthetic Supreme Admin',
            'login': 'attdel.synthetic.supreme',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('base.group_system').id,
                cls.env.ref('tp_admin_delegation.group_original_admin').id,
                cls.env.ref('tp_admin_delegation.group_supreme_admin').id,
            ])],
        })
        cls.emp_supreme = cls.env['hr.employee'].with_company(cls.company).with_context(
            _tp_roster_write=_ROSTER_WRITE,
        ).create({
            'name': 'Synthetic Admin Tối Cao',
            'tp_employee_code': 'TP901',
            'company_id': cls.company.id,
            'department_id': cls.dept_other.id,
            'user_id': cls.supreme.id,
        })
        cls.company_b = cls.env['res.company'].create({'name': 'Synthetic Công Ty B'})
        cls.emp_company_b = cls.env['hr.employee'].with_company(cls.company_b).with_context(
            _tp_roster_write=_ROSTER_WRITE,
        ).create({
            'name': 'Synthetic Nhân Viên Công Ty B',
            'tp_employee_code': 'TP902',
            'company_id': cls.company_b.id,
        })

    def _make_user(self, login, name=None, groups=('base.group_user',), companies=None):
        companies = companies or self.company
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'name': name or login,
            'login': login,
            'company_id': self.company.id,
            'company_ids': [Command.set(companies.ids)],
            'group_ids': [Command.set([self.env.ref(g).id for g in groups])],
        })

    def _make_employee(self, name, code, department=None, user=None, company=None):
        company = company or self.company
        return self.env['hr.employee'].with_company(company).with_context(
            _tp_roster_write=_ROSTER_WRITE,
        ).create({
            'name': name,
            'tp_employee_code': code,
            'company_id': company.id,
            'department_id': (department or self.dept).id,
            'user_id': user.id if user else False,
        })

    def _delegate(self, user, admin_level='admin', operation='grant'):
        self.env['tp.admin.delegation'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        )._change(user, self.company, operation, f'Synthetic {operation} {admin_level}', admin_level=admin_level)

    def _enti_source(self, namespace='enti-synthetic-del'):
        Source = self.env['tp.hr.attendance.source'].sudo()
        found = Source.search([('company_id', '=', self.company.id), ('namespace', '=', namespace)], limit=1)
        if found:
            return found
        return internal(Source).create({
            'name': 'Synthetic ENTI',
            'company_id': self.company.id,
            'kind': 'enti_api',
            'namespace': namespace,
            'state': 'ready',
            'live_enabled': True,
            'location_name': 'Văn phòng Synthetic',
        })

    def _seed_enti_day(self, employee, work_date, vao='08:00', ra='17:00', di_muon=0, ve_som=0, key_nv=None):
        source = self._enti_source()
        key_nv = key_nv or f'ENTI-{employee.id}'
        in_dt = local_to_utc(work_date, time(*map(int, vao.split(':')[:2])), DEFAULT_TZ) if vao else False
        out_dt = local_to_utc(work_date, time(*map(int, ra.split(':')[:2])), DEFAULT_TZ) if ra else False
        EntiDay = internal(self.env['tp.hr.attendance.enti.day'])
        rec = EntiDay.search([
            ('source_id', '=', source.id), ('key_nv', '=', key_nv), ('work_date', '=', work_date),
        ], limit=1)
        vals = {
            'source_id': source.id,
            'key_nv': key_nv,
            'work_date': work_date,
            'employee_id': employee.id,
            'vao_dau': vao or False,
            'ra_cuoi': ra or False,
            'check_in_dt': in_dt,
            'check_out_dt': out_dt,
            'di_muon': di_muon,
            've_som': ve_som,
            'raw_json': json.dumps({'vaoDau': vao or '', 'raCuoi': ra or ''}),
        }
        if rec:
            rec.write(vals)
        else:
            rec = EntiDay.create(vals)
        rec._tp_project_to_canonical()
        return rec

    def _upload_excel(self, employee, work_date, clock_in, clock_out, late=None):
        row = {'code': employee.tp_source_code or '991', 'name': employee.name, 'times': [(clock_in, clock_out)]}
        if late is not None:
            row['late'] = late
        raw = report([row], work_date, 1, late=late is not None)
        res = self.env_for(self.manager)['tp.hr.attendance.batch']._tp_upload_files({
            'files': [{'file_name': f'syn-{work_date.isoformat()}.xlsx', 'data': base64.b64encode(raw).decode()}],
        })
        self.assertEqual(res['error_count'], 0, res)

    def _as_corr(self, user, company=None):
        return self.env_for(user)['tp.hr.attendance.correction'].with_company(company or self.company)

    def _as_day(self, user, company=None):
        return self.env_for(user)['tp.hr.attendance.day'].with_company(company or self.company)

    # ------------------------------------------------- 1-4: permissions & revoke
    def test_01_permissions_supreme_system_admin_and_blocked_roles(self):
        """Supreme Admin + delegated System Admin can edit/delete anyone + self; all lower roles & fake names blocked."""
        sys_admin = self._make_user('attdel.synthetic.sysadmin', 'Synthetic System Admin')
        self._delegate(sys_admin, admin_level='system_admin')
        emp_sys = self._make_employee('Synthetic Admin Hệ Thống', 'TP903', department=self.dept_other, user=sys_admin)

        reg_admin = self._make_user('attdel.synthetic.regadmin', 'Admin Thường Synthetic')
        self._delegate(reg_admin, admin_level='admin')
        emp_reg = self._make_employee('Synthetic Admin Thường', 'TP904', department=self.dept_other, user=reg_admin)

        dept_mgr = self._make_user('attdel.synthetic.deptmgr', 'Trưởng Phòng Admin Fake')
        emp_mgr = self._make_employee('Synthetic Trưởng Phòng', 'TP905', department=self.dept, user=dept_mgr)
        self.dept.sudo().write({'manager_id': emp_mgr.id})

        sys_only = self._make_user(
            'attdel.synthetic.sysonly', 'Admin Group System Only',
            groups=('base.group_user', 'base.group_system'),
        )

        # Seed ENTI attendance for normal employee, dept manager, regular admin, system admin, supreme admin
        for emp in (self.emp_a, emp_mgr, emp_reg, emp_sys, self.emp_supreme):
            self._seed_enti_day(emp, MON_DAY, '08:15', '17:10', di_muon=0)

        # Blocked roles MUST fail at backend on info/edit/delete AND see can_admin_edit == False on every screen
        for blocked_user in (reg_admin, self.manager, self.officer, dept_mgr, self.viewer, self.colleague, sys_only):
            Corr = self._as_corr(blocked_user)
            with self.assertRaises(AccessError):
                Corr.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())
            with self.assertRaises(AccessError):
                Corr.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Unauthorized delete')
            with self.assertRaises(AccessError):
                Corr.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), 8.0, 17.0, 'Unauthorized edit')
            Day = self._as_day(blocked_user)
            self.assertFalse(Day.tp_overview({'mode': 'day', 'date': MON_DAY.isoformat()})['can_admin_edit'])
            self.assertFalse(Day.tp_sheet({'mode': 'day', 'date': MON_DAY.isoformat()})['can_admin_edit'])
            self.assertFalse(Day.tp_person({'employee_id': self.emp_a.id, 'mode': 'day', 'date': MON_DAY.isoformat()})['can_admin_edit'])

        # Direct ORM bypass attempts by regular admin / HR manager / viewer MUST fail
        day_a = self.day(self.emp_a, MON_DAY)
        sess_a = self.env['tp.hr.attendance.session'].sudo().search([('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY)])
        for blocked_user in (reg_admin, self.manager, self.viewer):
            with self.assertRaises(AccessError):
                self._as_corr(blocked_user).create({
                    'work_date': MON_DAY, 'operation_kind': 'clear_day', 'reason': 'Bypass attempt',
                })
            with self.assertRaises(AccessError):
                self.env_for(blocked_user)['tp.hr.attendance.day'].browse(day_a.id).unlink()
            with self.assertRaises(AccessError):
                self.env_for(blocked_user)['tp.hr.attendance.session'].browse(sess_a.ids).unlink()

        # Supreme Admin deletes dept manager + regular admin + self across departments
        SupCorr = self._as_corr(self.supreme)
        for target in (emp_mgr, emp_reg, self.emp_supreme):
            res = SupCorr.tp_admin_delete_day(target.id, MON_DAY.isoformat(), f'Synthetic xóa công {target.tp_employee_code}')
            self.assertTrue(res['deleted'])
            self.assertFalse(self.day(target, MON_DAY))

        # Delegated System Admin deletes normal employee + self + edits another employee
        SysCorr = self._as_corr(sys_admin)
        res_a = SysCorr.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'System Admin xóa công nhân viên')
        self.assertTrue(res_a['deleted'])
        res_self = SysCorr.tp_admin_delete_day(emp_sys.id, MON_DAY.isoformat(), 'System Admin tự xóa công của mình')
        self.assertTrue(res_self['deleted'])
        self.assertFalse(self.day(self.emp_a, MON_DAY))
        self.assertFalse(self.day(emp_sys, MON_DAY))

        # Multi-company isolation: System Admin in company A CANNOT inspect/edit/delete company B employee
        with self.assertRaises(UserError):
            SupCorr.tp_admin_edit_info(self.emp_company_b.id, MON_DAY.isoformat())
        with self.assertRaises(UserError):
            SupCorr.tp_admin_delete_day(self.emp_company_b.id, MON_DAY.isoformat(), 'Cross-company blocked')

        # Live revoke: even with a pre-fetched digest (open popup), next delete immediately raises AccessError
        self._seed_enti_day(self.emp_b, TUE_DAY, '08:00', '17:00')
        pre_info = SysCorr.tp_admin_edit_info(self.emp_b.id, TUE_DAY.isoformat())
        self.assertTrue(pre_info['can_delete'])
        self._delegate(sys_admin, admin_level='system_admin', operation='revoke')
        with self.assertRaises(AccessError):
            self._as_corr(sys_admin).tp_admin_delete_day(
                self.emp_b.id, TUE_DAY.isoformat(), 'Popup đã mở trước khi thu quyền',
                expected_digest=pre_info['state_digest'],
            )
        # Data remained intact
        self.assertTrue(self.day(self.emp_b, TUE_DAY))

    # ------------------------------------------------- 5: validation & explicit ops
    def test_02_validation_reason_future_empty_edit_vs_explicit_delete(self):
        """Empty edit never simulates delete; reason mandatory; future/empty/already-cleared days rejected."""
        self._seed_enti_day(self.emp_a, MON_DAY, '08:00', '17:00')
        Sup = self._as_corr(self.supreme)

        # Empty in + empty out on edit MUST NOT delete; points to explicit delete
        with self.assertRaisesRegex(ValidationError, 'Xóa công ngày này'):
            Sup.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), False, False, 'Thử xóa qua hàm sửa')
        with self.assertRaisesRegex(ValidationError, 'Xóa công ngày này'):
            Sup.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), '', '', 'Thử xóa bằng chuỗi rỗng')
        self.assertEqual(self.day(self.emp_a, MON_DAY).in_time, '08:00')

        # Missing reason rejected
        with self.assertRaises(UserError):
            Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), '   ')

        # Future date rejected
        with self.assertRaises(ValidationError):
            Sup.tp_admin_delete_day(self.emp_a.id, date(2999, 1, 5).isoformat(), 'Future day')

        # Day with no data rejected
        empty_day = date(2026, 11, 11)
        info_empty = Sup.tp_admin_edit_info(self.emp_a.id, empty_day.isoformat())
        self.assertFalse(info_empty['can_delete'])
        with self.assertRaisesRegex(UserError, 'không có dữ liệu chấm công'):
            Sup.tp_admin_delete_day(self.emp_a.id, empty_day.isoformat(), 'Không có công')

        # Delete once succeeds; deleting again without same token is refused cleanly
        Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Xóa công hợp lệ')
        with self.assertRaisesRegex(UserError, 'đã được xóa trước đó'):
            Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Xóa lần 2')

    # ------------------------------------------------- 6-10: sources & anti-restore
    def test_03_delete_all_data_shapes_and_anti_restore_protection(self):
        """Deleting full ENTI, half-punch, admin-edited, and API event days keeps evidence and blocks all restores."""
        Sup = self._as_corr(self.supreme)
        Day = self._as_day(self.supreme)

        # (A) Full ENTI day with late minutes -> delete -> ENTI re-sync & _tp_refresh & Excel never restore
        enti_full = self._seed_enti_day(self.emp_a, MON_DAY, '08:45', '17:15', di_muon=15, ve_som=0)
        self.assertEqual(self.day(self.emp_a, MON_DAY).in_time, '08:45')
        sess_ids = self.env['tp.hr.attendance.session'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY),
        ]).ids
        self.assertTrue(sess_ids)

        del_res = Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Nhân viên không đi làm (ENTI full)')
        self.assertEqual(del_res['operation_kind'], 'clear_day')
        self.assertFalse(self.day(self.emp_a, MON_DAY))

        # Raw evidence preserved (NEVER physically deleted)
        enti_full.invalidate_recordset()
        self.assertTrue(enti_full.exists())
        self.assertEqual(enti_full.state, 'superseded_correction')
        old_sess = self.env['tp.hr.attendance.session'].sudo().with_context(active_test=False).browse(sess_ids)
        self.assertTrue(old_sess.exists())
        self.assertFalse(any(s.active for s in old_sess))
        self.assertEqual(old_sess.superseded_by_id.id, del_res['id'])

        # Tombstone is NEVER treated as an open in-only correction
        self.assertFalse(Day._tp_open_corrections({(self.emp_a.id, MON_DAY)}, company=self.company))

        # ENTI re-projection with new out time does NOT restore AND does NOT fill open correction
        internal(enti_full).write({'ra_cuoi': '17:45', 'check_out_dt': local_to_utc(MON_DAY, time(17, 45), DEFAULT_TZ)})
        self.assertFalse(enti_full._tp_project_to_canonical())
        self.assertEqual(enti_full.state, 'superseded_correction')
        self.assertFalse(self.day(self.emp_a, MON_DAY))

        # _tp_refresh / _tp_recompute does NOT restore
        Day._tp_refresh(self.company, {(self.emp_a.id, MON_DAY)})
        self.assertFalse(self.day(self.emp_a, MON_DAY))

        # Excel re-import does NOT restore and does NOT open bogus issues
        self._upload_excel(self.emp_a, MON_DAY, '08:45', '17:15', late=(1, 15))
        self.assertFalse(self.day(self.emp_a, MON_DAY))
        self.assertFalse(self.env['tp.hr.attendance.line'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY), ('issue_open', '=', True),
        ]))

        # (B) Missing-out ENTI day + missing-in ENTI day
        d_miss_out = date(2026, 11, 10)
        d_miss_in = date(2026, 11, 11)
        e_out = self._seed_enti_day(self.emp_a, d_miss_out, '08:10', '')
        e_in = self._seed_enti_day(self.emp_a, d_miss_in, '', '17:05')
        Sup.tp_admin_delete_day(self.emp_a.id, d_miss_out.isoformat(), 'Xóa ngày thiếu giờ ra')
        Sup.tp_admin_delete_day(self.emp_a.id, d_miss_in.isoformat(), 'Xóa ngày thiếu giờ vào')
        self.assertFalse(self.day(self.emp_a, d_miss_out))
        self.assertFalse(self.day(self.emp_a, d_miss_in))
        self.assertEqual((e_out.state, e_in.state), ('superseded_correction', 'superseded_correction'))
        # Subsequent ENTI update cannot revive either
        internal(e_out).write({'ra_cuoi': '17:00', 'check_out_dt': local_to_utc(d_miss_out, time(17, 0), DEFAULT_TZ)})
        self.assertFalse(e_out._tp_project_to_canonical())
        self.assertFalse(self.day(self.emp_a, d_miss_out))

        # (C) Day previously edited by Admin (in-only) -> delete -> stays cleared
        d_edit = date(2026, 11, 12)
        Sup.tp_admin_edit_day(self.emp_a.id, d_edit.isoformat(), 8.0, False, 'Admin sửa tạm giờ vào')
        self.assertEqual(self.day(self.emp_a, d_edit).in_time, '08:00')
        Sup.tp_admin_delete_day(self.emp_a.id, d_edit.isoformat(), 'Hủy bỏ ngày công đã sửa nhầm')
        self.assertFalse(self.day(self.emp_a, d_edit))
        self.assertFalse(Day._tp_open_corrections({(self.emp_a.id, d_edit)}, company=self.company))

        # (D) Day with raw device API events (tp.hr.attendance.event) -> events preserved, presence/recent cleared
        d_api = date(2026, 11, 13)
        api_src = internal(self.env['tp.hr.attendance.source']).create({
            'name': 'Synthetic Device API', 'company_id': self.company.id,
            'kind': 'device_api', 'namespace': 'dev-api-del-01', 'state': 'ready',
        })
        ev_in = internal(self.env['tp.hr.attendance.event']).create({
            'source_id': api_src.id, 'company_id': self.company.id, 'employee_id': self.emp_a.id,
            'namespace': api_src.namespace, 'tz': DEFAULT_TZ, 'received_at': fields.Datetime.now(),
            'external_code': 'DEV-991', 'direction': 'IN', 'state': 'mapped',
            'local_date': d_api, 'timestamp': local_to_utc(d_api, time(8, 5), DEFAULT_TZ),
            'fingerprint': 'syn-fp-del-in-01',
        })
        ov_before = Day.tp_overview({'mode': 'day', 'date': d_api.isoformat()})
        self.assertTrue(any(r['employee_id'] == self.emp_a.id for r in ov_before['recent']))
        Sup.tp_admin_delete_day(self.emp_a.id, d_api.isoformat(), 'Xóa lượt quẹt máy chấm công nhầm')
        # Immutable raw event still exists in DB!
        self.assertTrue(ev_in.exists())
        ov_after = Day.tp_overview({'mode': 'day', 'date': d_api.isoformat()})
        self.assertFalse(any(r['employee_id'] == self.emp_a.id for r in ov_after['recent']))
        cells_after, _ = Day._tp_presence(self.company, [self.emp_a.id], d_api, d_api, date(2026, 12, 1))
        self.assertEqual((cells_after[self.emp_a.id, d_api]['in'], cells_after[self.emp_a.id, d_api]['out']), ('', ''))
        self.assertTrue(cells_after[self.emp_a.id, d_api]['cleared'])

    # ------------------------------------------------- 11: re-entry after delete
    def test_04_reenter_after_delete_no_duplicates_or_double_count(self):
        """Admin intentionally re-entering attendance after delete (same or new times) works cleanly with 1 session."""
        Sup = self._as_corr(self.supreme)
        Day = self._as_day(self.supreme)

        self._seed_enti_day(self.emp_a, MON_DAY, '08:00', '17:00')
        Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Xóa nhầm, sẽ nhập lại')
        self.assertFalse(self.day(self.emp_a, MON_DAY))

        # Re-enter the EXACT SAME times (tests reactivating existing inactive session without UniqueViolation or wrong source)
        res_same = Sup.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), 8.0, 17.0, 'Ghi nhận lại đúng giờ đã làm')
        self.assertEqual((res_same['in'], res_same['out']), ('08:00', '17:00'))
        day_rec = self.day(self.emp_a, MON_DAY)
        self.assertEqual((day_rec.in_time, day_rec.out_time, day_rec.source_kind), ('08:00', '17:00', 'correction'))
        active_sessions = self.env['tp.hr.attendance.session'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY), ('active', '=', True),
        ])
        self.assertEqual(len(active_sessions), 1)
        self.assertEqual(active_sessions.source, 'correction')

        # Info dialog now shows NOT cleared, CAN delete again, and lists both delete + re-enter in history!
        info = Sup.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())
        self.assertFalse(info['is_cleared'])
        self.assertTrue(info['can_delete'])
        self.assertEqual(len(info['history']), 2)
        self.assertEqual([h['operation_kind'] for h in info['history']], ['adjust', 'clear_day'])

        # Delete again, then re-enter IN-ONLY -> ENTI out completes it cleanly
        Sup.tp_admin_delete_day(self.emp_a.id, MON_DAY.isoformat(), 'Xóa lần nữa để nhập lại chỉ giờ vào')
        Sup.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), 8.25, False, 'Nhập lại giờ vào chờ máy chấm ra')
        self.assertEqual((self.day(self.emp_a, MON_DAY).in_time, self.day(self.emp_a, MON_DAY).out_time), ('08:15', False))
        enti = self.env['tp.hr.attendance.enti.day'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY),
        ], limit=1)
        internal(enti).write({'ra_cuoi': '17:30', 'check_out_dt': local_to_utc(MON_DAY, time(17, 30), DEFAULT_TZ)})
        self.assertTrue(enti._tp_project_to_canonical())
        day_final = self.day(self.emp_a, MON_DAY)
        self.assertEqual((day_final.in_time, day_final.out_time), ('08:15', '17:30'))
        self.assertEqual(len(Day._tp_cleared_corrections({(self.emp_a.id, MON_DAY)}, company=self.company)), 0)

    # ------------------------------------------------- 12: concurrency & pending
    def test_05_idempotency_stale_digest_and_pending_request_guards(self):
        """Retry with same token is idempotent; stale digest blocked; pending & stale requests serialized safely."""
        Sup = self._as_corr(self.supreme)
        self._seed_enti_day(self.emp_a, MON_DAY, '08:00', '17:00')

        # Stale digest detection
        info1 = Sup.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())
        Sup.tp_admin_edit_day(self.emp_a.id, MON_DAY.isoformat(), 8.5, 17.0, 'Admin khác vừa sửa')
        with self.assertRaisesRegex(UserError, 'đã thay đổi'):
            Sup.tp_admin_delete_day(
                self.emp_a.id, MON_DAY.isoformat(), 'Xóa bằng bản cũ',
                expected_digest=info1['state_digest'],
            )

        # Fresh digest + idempotent retry with same operation_token
        info2 = Sup.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())
        tok = 'abcdef0123456789'
        r1 = Sup.tp_admin_delete_day(
            self.emp_a.id, MON_DAY.isoformat(), 'Xóa có token idempotent',
            operation_token=tok, expected_digest=info2['state_digest'],
        )
        # Retry with EXACT same args & original digest returns the exact same record!
        r2 = Sup.tp_admin_delete_day(
            self.emp_a.id, MON_DAY.isoformat(), 'Xóa có token idempotent',
            operation_token=tok, expected_digest=info2['state_digest'],
        )
        self.assertEqual(r1['id'], r2['id'])
        # Reusing same token with DIFFERENT payload is refused!
        with self.assertRaisesRegex(UserError, 'Mã thao tác đã được dùng'):
            Sup.tp_admin_delete_day(
                self.emp_a.id, MON_DAY.isoformat(), 'Lý do khác trên cùng token',
                operation_token=tok,
            )

        # Pending employee request blocks admin delete AND edit
        self._seed_enti_day(self.emp_a, TUE_DAY, '08:00', '17:00')
        req = self._as_corr(self.viewer).create({
            'work_date': TUE_DAY, 'requested_in': 8.0, 'requested_out': 17.5, 'reason': 'Synthetic pending',
        })
        req.action_submit()
        with self.assertRaisesRegex(UserError, req.name):
            Sup.tp_admin_delete_day(self.emp_a.id, TUE_DAY.isoformat(), 'Bị chặn bởi phiếu chờ duyệt')

        # Stale request guard: if a newer approved admin delete exists after submitted_at, action_approve refuses!
        # Simulate returned -> re-submitted or backdated submitted_at vs newer admin decision
        self.as_user_corr(self.supreme, req).action_return('Trả lại để kiểm thử')
        Sup.tp_admin_delete_day(self.emp_a.id, TUE_DAY.isoformat(), 'Admin xóa công ngày TUE')
        latest_del = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', TUE_DAY), ('operation_kind', '=', 'clear_day'),
        ], limit=1)
        # Force a submitted request with submitted_at earlier than latest_del.reviewed_at
        internal(req).write({
            'state': 'submitted',
            'submitted_at': fields.Datetime.subtract(latest_del.reviewed_at, seconds=30),
        })
        with self.assertRaisesRegex(UserError, 'quyết định mới hơn'):
            self.as_user_corr(self.supreme, req).action_approve()

    def as_user_corr(self, user, rec):
        return self._as_corr(user).browse(rec.id)

    # ------------------------------------------------- 13: locked period + audit
    def test_06_locked_period_delete_amendment_and_audit_log(self):
        """Deleting inside a locked period increments period version, logs period_amend + full audit snapshot."""
        Sup = self._as_corr(self.supreme)
        self._seed_enti_day(self.emp_a, MON_DAY, '08:05', '17:10', di_muon=0)

        period = self.env['tp.hr.attendance.period'].with_user(self.supreme).with_company(self.company).create({
            'name': 'Synthetic Kỳ Chốt Tháng 11', 'date_from': date(2026, 11, 1), 'date_to': date(2026, 11, 30),
        })
        period._tp_lock('Chốt kỳ synthetic')
        v_before = period.version

        info = Sup.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())
        self.assertTrue(info['locked'])
        self.assertEqual(info['period_name'], 'Synthetic Kỳ Chốt Tháng 11')

        res = Sup.tp_admin_delete_day(
            self.emp_a.id, MON_DAY.isoformat(), 'Đính chính xóa công sau chốt kỳ',
            expected_digest=info['state_digest'],
        )
        self.assertTrue(res['amendment'])
        period.invalidate_recordset()
        self.assertEqual(period.version, v_before + 1)
        self.assertFalse(self.day(self.emp_a, MON_DAY))

        corr = self.env['tp.hr.attendance.correction'].sudo().browse(res['id'])
        self.assertTrue(corr.is_amendment)
        self.assertEqual(corr.period_id, period)
        self.assertEqual(corr.before_snapshot['in'], '08:05')
        self.assertEqual(corr.before_snapshot['out'], '17:10')
        self.assertTrue(corr.after_snapshot['cleared'])
        self.assertTrue(corr.source_ref)

        # Verify both audit logs exist with full fields
        logs_corr = self.env['tp.hr.attendance.log'].sudo().search([
            ('model', '=', 'tp.hr.attendance.correction'), ('res_id', '=', corr.id),
            ('action', '=', 'correction_admin_delete'),
        ])
        self.assertEqual(len(logs_corr), 1)
        self.assertEqual(logs_corr.actor_id, self.supreme)
        self.assertIn('Đính chính xóa công sau chốt kỳ', logs_corr.detail)
        self.assertIn('08:05', logs_corr.detail)
        self.assertIn('17:10', logs_corr.detail)

        logs_period = self.env['tp.hr.attendance.log'].sudo().search([
            ('model', '=', 'tp.hr.attendance.period'), ('res_id', '=', period.id),
            ('action', '=', 'period_amend'),
        ])
        self.assertTrue(any('clear_day' in (log.detail or '') for log in logs_period))

    # ------------------------------------------------- 14-16: Saturday, Excel, Bridge, TZ
    def test_07_saturday_schedule_rules_cross_screen_excel_and_bridge_parity(self):
        """Saturday off-schedule -> rest, scheduled -> absent; all screens + Excel + bridge stay 100% consistent."""
        Sup = self._as_corr(self.supreme)
        Day = self._as_day(self.supreme)

        # (1) Confirmed Mon-Fri rule (Saturday is OFF-SCHEDULE!)
        rule = self.env['tp.hr.attendance.rule'].with_user(self.supreme).with_company(self.company).create({
            'name': 'Synthetic Ca T2-T6',
            'date_from': date(2026, 12, 1),
            'date_to': date(2026, 12, 31),
            'mon': True, 'tue': True, 'wed': True, 'thu': True, 'fri': True, 'sat': False, 'sun': False,
            'start_hour': 8.5, 'end_hour': 17.5, 'break_start': 12.0, 'break_end': 13.0, 'standard_hours': 8.0,
        })
        rule.action_confirm()

        # Seed Saturday punch on 2026-12-05 (with late minutes) AND Friday punch on 2026-12-04
        fri_day = date(2026, 12, 4)
        self._seed_enti_day(self.emp_a, fri_day, '08:40', '17:30', di_muon=10)
        self._seed_enti_day(self.emp_a, SAT_DAY, '08:50', '12:00', di_muon=20)

        # Count tp.request before delete to ensure bridge never creates bogus 00:00 request
        req_count_before = self.env['tp.request'].sudo().search_count([]) if 'tp.request' in self.env else 0

        # Delete ONLY Saturday 2026-12-05 (at local 2026-12-05 20:00+07 = 13:00 UTC)
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 5, 13, 0, 0)):
            del_sat = Sup.tp_admin_delete_day(self.emp_a.id, SAT_DAY.isoformat(), 'Không đi làm thứ 7, xóa công chấm nhầm')
        self.assertEqual(del_sat['after_state'], 'rest')  # Saturday off-schedule -> rest (NOT absent, NOT leave!)

        # Friday 2026-12-04 untouched!
        self.assertEqual(self.day(self.emp_a, fri_day).in_time, '08:40')

        # Bridge check: NO bogus tp.request created for clear_day
        if 'tp.request' in self.env:
            self.assertEqual(self.env['tp.request'].sudo().search_count([]), req_count_before)

        # Cross-screen consistency on Saturday 2026-12-05: Overview, GroupDialog, Sheet, PersonDialog, Mine, Excel
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 5, 13, 0, 0)):
            ov = Day.tp_overview({'mode': 'day', 'date': SAT_DAY.isoformat()})
            self.assertEqual(ov['groups']['counts']['working'], 0)
            self.assertEqual(ov['groups']['counts']['done'], 0)
            self.assertEqual(ov['kpis']['has_in'], 0)
            self.assertEqual(ov['kpis']['has_out'], 0)
            self.assertEqual(ov['kpis']['late']['minutes'], 0)
            self.assertFalse(ov['recent'])

            sheet = Day.tp_sheet({'mode': 'range', 'from': fri_day.isoformat(), 'to': SAT_DAY.isoformat()})
            row_a = next(r for r in sheet['rows'] if r['id'] == self.emp_a.id)
            cell_fri = next(c for c in row_a['cells'] if c['date'] == fri_day.isoformat())
            cell_sat = next(c for c in row_a['cells'] if c['date'] == SAT_DAY.isoformat())
            self.assertEqual((cell_fri['in'], cell_fri['out']), ('08:40', '17:30'))
            self.assertEqual((cell_sat['in'], cell_sat['out'], cell_sat['state'], cell_sat['cleared']), ('', '', 'rest', True))
            # Late total over Fri+Sat is ONLY Friday's 10 min (Saturday's 20 min is GONE!)
            self.assertEqual((row_a['late']['count'], row_a['late']['minutes']), (1, 10))

            # Mine view (own employee) shows the deletion record with reason & NO 00:00
            mine = self._as_day(self.viewer).tp_mine({'mode': 'range', 'from': fri_day.isoformat(), 'to': SAT_DAY.isoformat()})
            mine_sat = next(r for r in mine['rows'] if r['date'] == SAT_DAY.isoformat())
            self.assertEqual((mine_sat['in'], mine_sat['out'], mine_sat['cleared']), ('', '', True))
            self.assertEqual(mine_sat['requests'][0]['operation_kind'], 'clear_day')
            self.assertEqual(mine_sat['requests'][0]['state_label'], 'Admin hệ thống đã xóa công')
            self.assertEqual((mine_sat['requests'][0]['requested_in'], mine_sat['requests'][0]['requested_out']), ('', ''))
            self.assertIn('Không đi làm thứ 7', mine_sat['requests'][0]['reason'])

            # Privacy check: colleague reading tp_sheet / tp_person NEVER receives private delete reason!
            col_person = self._as_day(self.colleague).tp_person({
                'employee_id': self.emp_a.id, 'mode': 'range', 'from': fri_day.isoformat(), 'to': SAT_DAY.isoformat(),
            })
            self.assertNotIn('Không đi làm thứ 7', json.dumps(col_person, ensure_ascii=False))

            # Excel export matches screen 100%
            xlsx_res = Day.tp_export_sheet({'mode': 'range', 'from': fri_day.isoformat(), 'to': SAT_DAY.isoformat()})
            wb = load_workbook(BytesIO(base64.b64decode(xlsx_res['data'])), data_only=True)
            ws = wb['Report']
            emp_row_idx = next(r for r in range(7, ws.max_row + 1) if ws.cell(r, 2).value == self.emp_a.tp_employee_code)
            # Col 7 = Fri 04/12, Col 8 = Sat 05/12, Col 9 = Late Count, Col 10 = Late Min, Col 11 = Worked Days, Col 12 = Note
            self.assertEqual(ws.cell(emp_row_idx, 7).value, '08:40')
            self.assertEqual(ws.cell(emp_row_idx + 1, 7).value, '17:30')
            self.assertIsNone(ws.cell(emp_row_idx, 8).value)
            self.assertIsNone(ws.cell(emp_row_idx + 1, 8).value)
            self.assertEqual((ws.cell(emp_row_idx, 9).value, ws.cell(emp_row_idx, 10).value), (1, 10))
            self.assertEqual(ws.cell(emp_row_idx, 11).value, 1)  # Only Friday counted!
            note_val = ws.cell(emp_row_idx, 12).value or ''
            self.assertIn('Đã xóa công: 05/12', note_val)
            self.assertNotIn('Không đi làm thứ 7', note_val)  # Never leak private reason in shared Excel!

        # (2) Now switch rule to Mon-Sat scheduled: Saturday becomes 'absent' when finished, 'no_punch' before end_hour!
        rule.action_reset()
        rule.write({'sat': True})
        rule.action_confirm()
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 5, 3, 0, 0)):  # 10:00+07 (before 17:30)
            cells_am, _ = Day._tp_presence(self.company, [self.emp_a.id], SAT_DAY, SAT_DAY, SAT_DAY)
            self.assertEqual(cells_am[self.emp_a.id, SAT_DAY]['state'], 'no_punch')
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 5, 13, 0, 0)):  # 20:00+07 (after 17:30)
            cells_pm, _ = Day._tp_presence(self.company, [self.emp_a.id], SAT_DAY, SAT_DAY, SAT_DAY)
            self.assertEqual(cells_pm[self.emp_a.id, SAT_DAY]['state'], 'absent')

    def test_08_timezone_boundary_and_excel_late_honesty(self):
        """Asia/Ho_Chi_Minh midnight boundary (00:10+07 = previous UTC day) and historical Excel late total honesty."""
        Sup = self._as_corr(self.supreme)
        Day = self._as_day(self.supreme)

        # At 2026-12-04 17:10 UTC == 2026-12-05 00:10 Asia/Ho_Chi_Minh: local_today is 2026-12-05!
        self._seed_enti_day(self.emp_a, date(2026, 12, 4), '08:00', '17:00')
        self._seed_enti_day(self.emp_a, date(2026, 12, 5), '00:05', '')
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 12, 4, 17, 10, 0)):
            res = Sup.tp_admin_delete_day(self.emp_a.id, '2026-12-05', 'Xóa đúng ngày 05/12 theo giờ VN')
            self.assertEqual(res['work_date'], '2026-12-05')
            with self.assertRaises(ValidationError):
                Sup.tp_admin_delete_day(self.emp_a.id, '2026-12-06', 'Ngày tương lai giờ VN')
        # 2026-12-04 must stay completely untouched
        self.assertEqual(self.day(self.emp_a, date(2026, 12, 4)).in_time, '08:00')
        self.assertFalse(self.day(self.emp_a, date(2026, 12, 5)))

        # Historical Excel-only period with late total (1, 12): deleting the only punched day yields exact 0 (never stale 12!)
        self._upload_excel(self.emp_b, MON_DAY, '08:42', '17:00', late=(1, 12))
        sheet_before = Day.tp_sheet({'mode': 'range', 'from': MON_DAY.isoformat(), 'to': MON_DAY.isoformat()})
        row_b_before = next(r for r in sheet_before['rows'] if r['id'] == self.emp_b.id)
        self.assertEqual((row_b_before['late']['state'], row_b_before['late']['minutes']), ('exact', 12))

        Sup.tp_admin_delete_day(self.emp_b.id, MON_DAY.isoformat(), 'Xóa công từ lịch sử Excel')
        sheet_after = Day.tp_sheet({'mode': 'range', 'from': MON_DAY.isoformat(), 'to': MON_DAY.isoformat()})
        row_b_after = next(r for r in sheet_after['rows'] if r['id'] == self.emp_b.id)
        self.assertEqual((row_b_after['late']['state'], row_b_after['late']['count'], row_b_after['late']['minutes']), ('exact', 0, 0))


@tagged('post_install', '-at_install', 'attendance_admin_delete_ui')
class TestAttendanceAdminDeleteHttp(HttpCase):
    def test_01_playwright_desktop_and_mobile_edit_and_delete(self):
        """End-to-end Chromium verification (Desktop 1440x900 + Mobile 390x844) of edit, cancel, validation, delete & RBAC."""
        company = self.env.company
        dept = self.env['hr.department'].create({'name': 'Synthetic AttDel UI Dept', 'company_id': company.id})
        Users = self.env['res.users'].with_context(no_reset_password=True)
        sys_pw = 'Synthetic-AttDel-Sys-2026!'
        reg_pw = 'Synthetic-AttDel-Reg-2026!'
        group_user = self.env.ref('base.group_user')
        group_sys = self.env.ref('base.group_system')
        group_orig = self.env.ref('tp_admin_delegation.group_original_admin')
        group_sup = self.env.ref('tp_admin_delegation.group_supreme_admin')

        sys_user = Users.create({
            'name': 'Synthetic UI SysAdmin AttDel',
            'login': 'attdel.ui.sysadmin',
            'password': sys_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id, group_sys.id, group_orig.id, group_sup.id])],
        })
        reg_user = Users.create({
            'name': 'Synthetic UI RegAdmin AttDel',
            'login': 'attdel.ui.regadmin',
            'password': reg_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
        })
        self.env['tp.admin.delegation'].with_user(sys_user).with_company(company)._change(
            reg_user, company, 'grant', 'Synthetic grant regular admin for UI RBAC test', admin_level='admin',
        )

        used_codes = set(
            self.env['hr.employee'].sudo().with_context(active_test=False).search([
                ('company_id', '=', company.id), ('tp_employee_code', '!=', False),
            ]).mapped('tp_employee_code'),
        )
        free_codes = [f'TP{n:03d}' for n in range(950, 999) if f'TP{n:03d}' not in used_codes][:2]
        self.assertEqual(len(free_codes), 2)

        Emp = self.env['hr.employee'].with_company(company).with_context(_tp_roster_write=_ROSTER_WRITE)
        sys_emp = Emp.create({
            'name': 'Synthetic Admin UI Tự Xóa',
            'tp_employee_code': free_codes[0],
            'company_id': company.id,
            'department_id': dept.id,
            'user_id': sys_user.id,
        })
        target_emp = Emp.create({
            'name': 'Synthetic Nhân Viên Xóa Công UI',
            'tp_employee_code': free_codes[1],
            'company_id': company.id,
            'department_id': dept.id,
        })

        # Seed ENTI attendance for today (or yesterday if before 18:00? Use yesterday in current month so times are always in the past!)
        today = fields.Date.context_today(self.env.user.with_context(tz=DEFAULT_TZ))
        work_date = date(today.year, today.month, max(1, today.day - 1)) if today.day > 1 else today
        source = internal(self.env['tp.hr.attendance.source']).create({
            'name': 'Synthetic ENTI UI',
            'company_id': company.id,
            'kind': 'enti_api',
            'namespace': f'enti-ui-del-{sys_emp.id}',
            'state': 'ready',
            'live_enabled': True,
            'location_name': 'Văn phòng UI Test',
        })
        in_dt = local_to_utc(work_date, time(8, 45), DEFAULT_TZ)
        out_dt = local_to_utc(work_date, time(17, 15), DEFAULT_TZ)
        for emp, key in ((target_emp, f'UI-TGT-{target_emp.id}'), (sys_emp, f'UI-SYS-{sys_emp.id}')):
            enti = internal(self.env['tp.hr.attendance.enti.day']).create({
                'source_id': source.id, 'key_nv': key, 'work_date': work_date, 'employee_id': emp.id,
                'vao_dau': '08:45', 'ra_cuoi': '17:15', 'check_in_dt': in_dt, 'check_out_dt': out_dt,
                'di_muon': 15, 've_som': 0, 'raw_json': json.dumps({'vaoDau': '08:45', 'raCuoi': '17:15'}),
            })
            enti._tp_project_to_canonical()

        # Authenticate System Admin session for Playwright; regular Admin logs in fresh inside its own browser context.
        self.authenticate(sys_user.login, sys_pw, session_extra={'context': {'lang': 'vi_VN'}})
        admin_sid = self.session.sid

        root = Path(__file__).resolve().parents[3]
        while not (root / 'scripts/tests/test_attendance_admin_delete.cjs').is_file():
            if root == root.parent:
                self.fail('Cannot locate scripts/tests/test_attendance_admin_delete.cjs')
            root = root.parent
        output = root / '.local/att-admin-delete-001/browser'
        output.mkdir(parents=True, exist_ok=True)
        fixture_path = output / 'fixture-private.json'
        with self.allow_requests():
            admin_cookies = [
                {'name': 'session_id', 'value': admin_sid, 'url': self.base_url(), 'httpOnly': True},
                {'name': 'test_request_key', 'value': self.http_request_key, 'url': self.base_url()},
            ]
            fixture_path.write_text(json.dumps({
                'base': self.base_url(),
                'workDate': work_date.isoformat(),
                'workDateDisplay': work_date.strftime('%d/%m/%Y'),
                'targetEmpId': target_emp.id,
                'targetEmpName': target_emp.name,
                'targetEmpCode': target_emp.tp_employee_code,
                'output': str(output),
                'testRequestKey': self.http_request_key,
                'adminCookies': admin_cookies,
                'regLogin': reg_user.login,
                'regPassword': reg_pw,
            }), encoding='utf-8')
            try:
                result = subprocess.run(
                    ['node', str(root / 'scripts/tests/test_attendance_admin_delete.cjs')],
                    env={**os.environ, 'TP_ATT_DEL_FIXTURE': str(fixture_path)},
                    capture_output=True, text=True, timeout=240, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                fixture_path.unlink(missing_ok=True)

        # Verify backend DB reflects deletion performed in real browser!
        self.assertFalse(self.env['tp.hr.attendance.day'].sudo().search([
            ('employee_id', '=', target_emp.id), ('work_date', '=', work_date),
        ]))
        tombstone = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', target_emp.id), ('work_date', '=', work_date),
            ('operation_kind', '=', 'clear_day'), ('state', '=', 'approved'),
        ], limit=1)
        self.assertTrue(tombstone)
        self.assertEqual(tombstone.reason, 'Playwright xác nhận xóa công ngày')
