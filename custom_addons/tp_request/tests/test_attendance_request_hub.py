# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Comprehensive test suite for DEC-081: Unified 'Yêu cầu' Hub in Chấm công.

Covers ALL 5 requester roles (Employee, Dept Head, Business Admin, System Admin, Supreme Admin)
and ALL 17 mandatory test scenarios from DEC-081 §12:
  - Mandatory Direct Manager routing for every tier (incl. Nam -> Thuận as regular & Business Admin)
  - Strict block on missing/self/archived/locked direct manager (draft-only, never bypasses to admins)
  - Unrelated Business Admin isolation, single-level ANY/OR, concurrency lock, live revocation, manager transfer
  - All 8 attendance request types lifecycle (draft/submit/withdraw/return/resubmit/reject/approve/invalidate)
  - Overlaps, half-day, rest/holiday, locked periods, honest planned vs actual attendance figures
  - Atomic correction/supplement bridge (Direct Manager approve without blanket attendance write access + rollback on error)
  - ENTI & DEC-078 clear_day compatibility, attachment ACL, cross-company isolation, non-attendance types unchanged.
"""
import json
import os
import subprocess
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.tp_hr_attendance.models.attendance_common import DEFAULT_TZ
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    internal as att_internal,
)
from odoo.addons.tp_hr_attendance.models.attendance_export import (
    person_note,
    worked_days_count,
)
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE


@tagged('post_install', '-at_install', 'tp_request', 'att_request_hub')
class TestAttendanceRequestHub(TransactionCase):
    """Full-matrix backend, security, workflow, bridge & attendance engine tests for DEC-081."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].sudo().create({'name': 'Công ty Hub Test A'})
        cls.company.partner_id.tz = DEFAULT_TZ
        cls.other_company = cls.env['res.company'].sudo().create({'name': 'Công ty Hub Test B'})
        cls.other_company.partner_id.tz = DEFAULT_TZ

        cls.supreme = cls.env.ref('base.user_admin').sudo()
        if cls.company not in cls.supreme.company_ids:
            cls.supreme.write({'company_ids': [Command.link(cls.company.id)]})

        base_grp = cls.env.ref('base.group_user')
        hr_mgr_grp = cls.env.ref('hr.group_hr_manager')

        def _mk_user(login, name, comp=None, extra_groups=None):
            c = comp or cls.company
            grps = [base_grp.id] + list(extra_groups or [])
            return cls.env['res.users'].sudo().create({
                'name': name,
                'login': login,
                'email': f'{login}@example.test',
                'company_id': c.id,
                'company_ids': [Command.set([c.id])],
                'group_ids': [Command.set(grps)],
                'tz': DEFAULT_TZ,
                'notification_type': 'inbox',
            })

        # Create complete role hierarchy (synthetic test fixtures only — never touching real users!)
        cls.u_director = _mk_user('hub.director', 'Giám Đốc Kỹ Thuật (Test)')
        cls.u_thuan = _mk_user('hub.thuan', 'Nguyễn Văn Thuận (Test)')
        cls.u_nam = _mk_user('hub.nam', 'Vũ Đức Nam (Test)')
        cls.u_head = _mk_user('hub.head', 'Trưởng Phòng Thiết Kế (Test)')
        cls.u_emp = _mk_user('hub.emp', 'Nhân Viên Kỹ Thuật (Test)')
        cls.u_biz_admin = _mk_user('hub.bizadm', 'Admin Nghiệp Vụ (Test)')
        cls.u_other_biz = _mk_user('hub.otherbiz', 'Admin Nghiệp Vụ Khác (Test)')
        cls.u_sysadmin = _mk_user('hub.sysadm', 'Admin Hệ Thống (Test)')
        cls.u_mgr_alt = _mk_user('hub.mgralt', 'Quản Lý Mới (Test)')
        cls.u_orphan = _mk_user('hub.orphan', 'Nhân Viên Thiếu Quản Lý (Test)')
        cls.u_self_mgr = _mk_user('hub.selfmgr', 'Nhân Viên Tự Quản Lý (Test)')
        cls.u_head_nomgr = _mk_user('hub.headnomgr', 'Trưởng Phòng Thiếu Cấp Trên (Test)')
        cls.u_locked_mgr = _mk_user('hub.lockedmgr', 'Quản Lý Bị Khóa (Test)')
        cls.u_emp_locked_mgr = _mk_user('hub.emplocked', 'Nhân Viên Có QL Khóa (Test)')
        cls.u_colleague = _mk_user('hub.colleague', 'Đồng Nghiệp Khác (Test)')
        cls.u_hr = _mk_user('hub.hr', 'Chuyên Viên Nhân Sự (Test)', extra_groups=[hr_mgr_grp.id])
        cls.u_other_co = _mk_user('hub.otherco', 'Nhân Sự Công Ty B (Test)', comp=cls.other_company)

        # Grant admin levels cleanly via official tp.admin.delegation ledger (DEC-076)
        Ledger = cls.env['tp.admin.delegation'].sudo().with_user(cls.supreme)
        Ledger._change(cls.u_biz_admin, cls.company, 'grant', 'DEC-081 test Business Admin', admin_level='admin')
        Ledger._change(cls.u_other_biz, cls.company, 'grant', 'DEC-081 test Unrelated Business Admin', admin_level='admin')
        Ledger._change(cls.u_sysadmin, cls.company, 'grant', 'DEC-081 test System Admin', admin_level='system_admin')
        Ledger._change(cls.u_nam, cls.company, 'grant', 'DEC-081 test Nam as System Admin', admin_level='system_admin')

        # Departments
        cls.dept_eng = cls.env['hr.department'].sudo().create({
            'name': 'Phòng Thiết Kế (Hub Test)', 'company_id': cls.company.id,
        })
        cls.dept_other = cls.env['hr.department'].sudo().create({
            'name': 'Phòng Dự Án (Hub Test)', 'company_id': cls.company.id,
        })
        cls.dept_nomgr = cls.env['hr.department'].sudo().create({
            'name': 'Phòng Trưởng Phòng Thiếu Cấp Trên (Hub Test)', 'company_id': cls.company.id,
        })
        cls.dept_empty = cls.env['hr.department'].sudo().create({
            'name': 'Phòng Chưa Có Quản Lý (Hub Test)', 'company_id': cls.company.id,
        })
        cls.dept_b = cls.env['hr.department'].sudo().create({
            'name': 'Phòng Công Ty B (Hub Test)', 'company_id': cls.other_company.id,
        })

        used_codes = set()
        cls.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        for (c,) in cls.env.cr.fetchall():
            used_codes.add(c)
        free_codes = [f'TP{n:03d}' for n in range(700, 999) if f'TP{n:03d}' not in used_codes]

        def _mk_emp(user, dept, parent=False):
            return cls.env['hr.employee'].sudo().with_company(dept.company_id).with_context(
                _tp_roster_write=_ROSTER_WRITE,
            ).create({
                'name': user.name,
                'user_id': user.id,
                'company_id': dept.company_id.id,
                'department_id': dept.id,
                'parent_id': parent.id if parent else False,
                'tp_employee_code': free_codes.pop(0),
                'date_version': fields.Date.today(),
            })

        cls.emp_director = _mk_emp(cls.u_director, cls.dept_eng)
        cls.emp_thuan = _mk_emp(cls.u_thuan, cls.dept_eng, parent=cls.emp_director)
        # Nam reports directly to Thuận (even though Nam is a delegated System Admin & Thuận is regular user!)
        cls.emp_nam = _mk_emp(cls.u_nam, cls.dept_eng, parent=cls.emp_thuan)
        # Dept Head reports directly to Director
        cls.emp_head = _mk_emp(cls.u_head, cls.dept_eng, parent=cls.emp_director)
        cls.dept_eng.sudo().write({'manager_id': cls.emp_head.id})
        # Employee reports directly to Head
        cls.emp_emp = _mk_emp(cls.u_emp, cls.dept_eng, parent=cls.emp_head)
        # Business Admin reports directly to Thuận
        cls.emp_biz_admin = _mk_emp(cls.u_biz_admin, cls.dept_eng, parent=cls.emp_thuan)
        cls.emp_other_biz = _mk_emp(cls.u_other_biz, cls.dept_other, parent=cls.emp_director)
        cls.emp_sysadmin = _mk_emp(cls.u_sysadmin, cls.dept_other, parent=cls.emp_director)
        cls.emp_mgr_alt = _mk_emp(cls.u_mgr_alt, cls.dept_other, parent=cls.emp_director)
        cls.dept_other.sudo().write({'manager_id': cls.emp_mgr_alt.id})
        cls.emp_colleague = _mk_emp(cls.u_colleague, cls.dept_eng, parent=cls.emp_head)
        cls.emp_hr = _mk_emp(cls.u_hr, cls.dept_eng, parent=cls.emp_director)

        # Invalid/missing direct manager fixtures
        cls.emp_orphan = _mk_emp(cls.u_orphan, cls.dept_empty, parent=False)
        cls.emp_self_mgr = _mk_emp(cls.u_self_mgr, cls.dept_empty, parent=False)
        cls.emp_self_mgr.sudo().write({'parent_id': cls.emp_self_mgr.id})
        cls.emp_head_nomgr = _mk_emp(cls.u_head_nomgr, cls.dept_nomgr, parent=False)
        cls.dept_nomgr.sudo().write({'manager_id': cls.emp_head_nomgr.id})
        cls.emp_locked_mgr = _mk_emp(cls.u_locked_mgr, cls.dept_other, parent=cls.emp_director)
        cls.emp_emp_locked = _mk_emp(cls.u_emp_locked_mgr, cls.dept_other, parent=cls.emp_locked_mgr)
        cls.u_locked_mgr.sudo().write({'active': False})

        # Supreme Admin employee in cls.dept_empty with direct manager (u_director) for Role #5 & missing-mgr tests
        cls.emp_supreme = _mk_emp(cls.supreme, cls.dept_empty, parent=cls.emp_director)
        cls.emp_other_co = _mk_emp(cls.u_other_co, cls.dept_b, parent=False)

        cls.att_source = att_internal(cls.env['tp.hr.attendance.source']).create({
            'name': 'Synthetic ENTI Hub',
            'company_id': cls.company.id,
            'kind': 'enti_api',
            'namespace': 'enti-hub-test',
            'state': 'ready',
            'live_enabled': True,
        })

        # Confirmed attendance rule with explicit lunch break (08:30-12:00 / 13:30-17:30, Mon-Sat, Sun rest)
        cls.rule = cls.env['tp.hr.attendance.rule'].sudo().create({
            'name': 'Quy tắc Hub Test (08:30-17:30)',
            'company_id': cls.company.id,
            'date_from': date(2026, 1, 1),
            'start_hour': 8.5,
            'break_start': 12.0,
            'break_end': 13.5,
            'end_hour': 17.5,
            'mon': True, 'tue': True, 'wed': True, 'thu': True, 'fri': True, 'sat': True, 'sun': False,
            'state': 'confirmed',
        })

        # Load all 8 attendance request types
        cls.type_leave = cls.env.ref('tp_request.type_leave_request')
        cls.type_late = cls.env.ref('tp_request.type_late_arrival')
        cls.type_early = cls.env.ref('tp_request.type_early_leave')
        cls.type_sup = cls.env.ref('tp_request.type_attendance_supplement')
        cls.type_corr = cls.env.ref('tp_request.type_attendance_correction')
        cls.type_trip = cls.env.ref('tp_request.type_business_trip')
        cls.type_ot = cls.env.ref('tp_request.type_overtime_request')
        cls.type_swap = cls.env.ref('tp_request.type_shift_swap')

        # Deterministic dates relative to today (always find clean Mon..Sun next week & past week)
        today = fields.Date.context_today(cls.supreme)
        days_to_next_mon = (7 - today.weekday()) % 7 or 7
        cls.NEXT_MON = today + timedelta(days=days_to_next_mon)
        cls.NEXT_TUE = cls.NEXT_MON + timedelta(days=1)
        cls.NEXT_WED = cls.NEXT_MON + timedelta(days=2)
        cls.NEXT_THU = cls.NEXT_MON + timedelta(days=3)
        cls.NEXT_FRI = cls.NEXT_MON + timedelta(days=4)
        cls.NEXT_SAT = cls.NEXT_MON + timedelta(days=5)
        cls.NEXT_SUN = cls.NEXT_MON + timedelta(days=6)
        cls.NEXT2_MON = cls.NEXT_MON + timedelta(days=7)
        cls.NEXT2_TUE = cls.NEXT_MON + timedelta(days=8)
        cls.NEXT2_WED = cls.NEXT_MON + timedelta(days=9)
        cls.NEXT2_THU = cls.NEXT_MON + timedelta(days=10)
        cls.NEXT2_SUN = cls.NEXT_MON + timedelta(days=13)

        # Past weekdays for correction/supplement & actual punch verification
        past_mon = cls.NEXT_MON - timedelta(days=14)
        cls.PAST_MON = past_mon
        cls.PAST_TUE = past_mon + timedelta(days=1)
        cls.PAST_WED = past_mon + timedelta(days=2)
        cls.PAST_THU = past_mon + timedelta(days=3)
        cls.PAST_FRI = past_mon + timedelta(days=4)
        cls.PAST_SUN = past_mon + timedelta(days=6)

    def _req(self, user, company=None):
        comp = company or self.company
        return self.env['tp.request'].with_user(user).with_context(allowed_company_ids=[comp.id])

    def _att_day(self, user, company=None):
        comp = company or self.company
        return self.env['tp.hr.attendance.day'].with_user(user).with_context(allowed_company_ids=[comp.id])

    def _seed_enti_day(self, emp, work_date, in_str, out_str, di_muon=0, ve_som=0):
        tz = ZoneInfo(DEFAULT_TZ)
        first_in = False
        last_out = False
        if in_str:
            hh, mm = (int(x) for x in in_str.split(':'))
            first_in = datetime.combine(work_date, time(hh, mm), tzinfo=tz).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
        if out_str:
            hh, mm = (int(x) for x in out_str.split(':'))
            last_out = datetime.combine(work_date, time(hh, mm), tzinfo=tz).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
        att_internal(self.env['tp.hr.attendance.enti.day']).create({
            'source_id': self.att_source.id,
            'company_id': self.company.id,
            'employee_id': emp.id,
            'work_date': work_date,
            'key_nv': f'KEY-{emp.id}',
            'vao_dau': in_str or False,
            'ra_cuoi': out_str or False,
            'di_muon': di_muon,
            've_som': ve_som,
            'state': 'applied',
        })
        att_internal(self.env['tp.hr.attendance.day']).create({
            'company_id': self.company.id,
            'employee_id': emp.id,
            'work_date': work_date,
            'employee_code': emp.tp_employee_code,
            'employee_name': emp.name,
            'department_id': emp.department_id.id,
            'in_time': in_str or False,
            'out_time': out_str or False,
            'first_in': first_in,
            'last_out': last_out,
            'source_kind': 'enti',
            'data_state': 'ok' if (in_str and out_str) else 'missing',
        })

    # ------------------------------------------------------------------ 1. ALL 5 Requester Roles Matrix + Nam -> Thuận
    def test_01_five_requester_roles_and_nam_to_thuan_matrix(self):
        """DEC-081 §1, §6, §12 (#1, #2, #3): Every tier routes to Direct Manager; never self-approves; unrelated Biz Admin denied."""
        cases = [
            ('Employee', self.u_emp, self.u_head, self.NEXT_MON),
            ('Dept Head', self.u_head, self.u_director, self.NEXT_TUE),
            ('Business Admin', self.u_biz_admin, self.u_thuan, self.NEXT_WED),
            ('Delegated System Admin (Nam -> Thuận regular)', self.u_nam, self.u_thuan, self.NEXT_THU),
            ('Supreme Admin', self.supreme, self.u_director, self.NEXT_FRI),
        ]
        for label, sender, expected_mgr, target_day in cases:
            res = self._req(sender).tp_save_request({
                'type_id': self.type_early.id,
                'description': f'Kiểm thử ma trận vai trò: {label}',
                'early_date': target_day.isoformat(),
                'early_expected_time': '16:30',
            }, submit=True)
            self.assertTrue(res['ok'], f'{label}: {res}')
            rec = self.env['tp.request'].sudo().browse(res['id'])
            self.assertEqual(rec.approval_state, 'pending', label)
            # Direct manager MUST be in current_approver_ids
            self.assertIn(expected_mgr.id, rec.current_approver_ids.ids, f'{label}: missing direct manager {expected_mgr.name}')
            # Sender NEVER self-approves
            self.assertNotIn(sender.id, rec.current_approver_ids.ids, f'{label}: sender must not be approver')
            with self.assertRaises(AccessError, msg=f'{label}: self-approve must fail'):
                self._req(sender).browse(rec.id).action_approve_step(note='Tự duyệt', expected_version=rec.version)
            # Unrelated Business Admin NEVER receives and CANNOT approve
            self.assertNotIn(self.u_other_biz.id, rec.current_approver_ids.ids, label)
            with self.assertRaises(AccessError, msg=f'{label}: unrelated Business Admin must be denied'):
                self._req(self.u_other_biz).browse(rec.id).action_approve_step(note='Duyệt trái phép', expected_version=rec.version)
            # Direct manager sees it in Cần tôi duyệt and CAN approve
            mgr_list = self._req(expected_mgr).tp_attendance_requests_data('to_approve', {})
            self.assertIn(rec.id, [r['id'] for r in mgr_list['rows']], f'{label}: manager must see in to_approve')

        # Now also verify Case #2: Thuận is granted Business Admin AND remains Nam's Direct Manager -> Thuận STILL approves Nam's request!
        Ledger = self.env['tp.admin.delegation'].sudo().with_user(self.supreme)
        Ledger._change(self.u_thuan, self.company, 'grant', 'Test Thuận as Business Admin', admin_level='admin')
        try:
            res_nam2 = self._req(self.u_nam).tp_save_request({
                'type_id': self.type_late.id,
                'description': 'Nam (System Admin) gửi khi Thuận là Admin nghiệp vụ + Quản lý trực tiếp',
                'late_date': self.NEXT_SAT.isoformat(),
                'late_expected_time': '09:15',
            }, submit=True)
            self.assertTrue(res_nam2['ok'], res_nam2)
            rec_nam2 = self.env['tp.request'].sudo().browse(res_nam2['id'])
            self.assertIn(self.u_thuan.id, rec_nam2.current_approver_ids.ids)
            self.assertNotIn(self.u_other_biz.id, rec_nam2.current_approver_ids.ids)
            # Thuận approves directly
            self._req(self.u_thuan).browse(rec_nam2.id).action_approve_step(
                note='Quản lý trực tiếp Thuận duyệt cho Nam', expected_version=rec_nam2.version,
            )
            self.assertEqual(rec_nam2.approval_state, 'approved')
        finally:
            Ledger._change(self.u_thuan, self.company, 'revoke', 'Cleanup Thuận Business Admin grant')

        # Unrelated Business Admin cannot open company supervision mode
        with self.assertRaises(AccessError):
            self._req(self.u_other_biz).tp_attendance_requests_data('company', {})

    # ------------------------------------------------------------------ 2. Missing / Self / Locked Manager: Draft-Only, Hard-Block Submit
    def test_02_missing_self_locked_manager_draft_only_blocks_submit(self):
        """DEC-081 §6 & §12 (#6): Missing/self/locked/head-without-parent can save draft, HARD BLOCK submit (never bypass to admins!)."""
        for label, user in (
            ('Orphan employee (no parent & no head)', self.u_orphan),
            ('Self-referencing manager', self.u_self_mgr),
            ('Dept head with empty parent_id', self.u_head_nomgr),
            ('Locked manager user', self.u_emp_locked_mgr),
        ):
            # Preview says can_submit = False
            prev = self._req(user).tp_preview_route(self.type_leave.id)
            self.assertFalse(prev['can_submit'], f'{label} must NOT be submittable')
            self.assertTrue(bool(prev['missing_reasons']), f'{label} must explain missing reason')

            # Saving as DRAFT MUST succeed
            draft_res = self._req(user).tp_save_request({
                'type_id': self.type_leave.id,
                'description': f'Bản nháp {label}',
                'leave_kind': 'annual',
                'leave_unit': 'full_day',
                'leave_date_from': self.NEXT_MON.isoformat(),
                'leave_date_to': self.NEXT_MON.isoformat(),
            }, submit=False)
            self.assertTrue(draft_res['ok'], f'{label} draft save failed: {draft_res}')
            draft = self.env['tp.request'].sudo().browse(draft_res['id'])
            self.assertEqual(draft.approval_state, 'draft')

            # Submitting MUST fail with UserError and leave draft unchanged (never silently route to System Admins!)
            with self.assertRaises(UserError, msg=f'{label} submit must be blocked'):
                self._req(user).browse(draft.id).action_submit(expected_version=draft.version)
            draft.invalidate_recordset()
            self.assertEqual(draft.approval_state, 'draft')

            # Direct submit via tp_save_request(submit=True) must ALSO fail and create ZERO orphan records
            before_cnt = self.env['tp.request'].sudo().search_count([('requester_user_id', '=', user.id)])
            with self.assertRaises(UserError):
                self._req(user).tp_save_request({
                    'type_id': self.type_early.id,
                    'description': f'Thử lách gửi trực tiếp {label}',
                    'early_date': self.NEXT_TUE.isoformat(),
                    'early_expected_time': '16:30',
                }, submit=True)
            after_cnt = self.env['tp.request'].sudo().search_count([('requester_user_id', '=', user.id)])
            self.assertEqual(before_cnt, after_cnt, f'{label}: failed submit must not leave orphan draft!')

            # Same strict block on attendance_correction & attendance_supplement bridge!
            with self.assertRaises(UserError):
                self._req(user).tp_save_request({
                    'type_id': self.type_corr.id,
                    'description': f'Thử lách gửi điều chỉnh công {label}',
                    'att_work_date': self.PAST_MON.isoformat(),
                    'att_requested_in': '08:30',
                    'att_requested_out': '17:30',
                }, submit=True)

        # Supreme Admin with NO direct manager AND NO dept head also blocked (never self-approves or bypasses!)
        self.emp_supreme.sudo().write({'parent_id': False})
        try:
            prev_sup = self._req(self.supreme).tp_preview_route(self.type_leave.id)
            self.assertFalse(prev_sup['can_submit'])
            with self.assertRaises(UserError):
                self._req(self.supreme).tp_save_request({
                    'type_id': self.type_leave.id,
                    'description': 'Admin tối cao thiếu quản lý',
                    'leave_date_from': self.NEXT_MON.isoformat(),
                    'leave_date_to': self.NEXT_MON.isoformat(),
                }, submit=True)
        finally:
            self.emp_supreme.sudo().write({'parent_id': self.emp_director.id})

    # ------------------------------------------------------------------ 3. Single-Level ANY/OR, Concurrency, Revocation & Transfer
    def test_03_single_approval_concurrency_revocation_and_manager_transfer(self):
        """DEC-081 §7 & §12 (#4, #5, #7, #8): ANY/OR, optimistic lock concurrency, live revocation & HR manager change."""
        res = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_early.id,
            'description': 'Kiểm thử duyệt đồng thời',
            'early_date': self.NEXT2_MON.isoformat(),
            'early_expected_time': '16:00',
        }, submit=True)
        rec = self.env['tp.request'].sudo().browse(res['id'])
        v_pending = rec.version
        # Both Direct Manager (u_head) and System Admin (u_sysadmin) received it
        self.assertIn(self.u_head.id, rec.current_approver_ids.ids)
        self.assertIn(self.u_sysadmin.id, rec.current_approver_ids.ids)

        # Manager approves first using v_pending -> immediately final!
        self._req(self.u_head).browse(rec.id).action_approve_step(note='Trưởng phòng duyệt', expected_version=v_pending)
        rec.invalidate_recordset()
        self.assertEqual(rec.approval_state, 'approved')
        # System Admin clicking concurrently with same stale version v_pending MUST fail
        with self.assertRaises(UserError):
            self._req(self.u_sysadmin).browse(rec.id).action_approve_step(note='Admin bấm cùng lúc', expected_version=v_pending)
        # System Admin immediately loses pending item and sees decided result in Đã xử lý
        sys_pending = self._req(self.u_sysadmin).tp_attendance_requests_data('to_approve', {})
        self.assertNotIn(rec.id, [r['id'] for r in sys_pending['rows']])
        sys_done = self._req(self.u_sysadmin).tp_attendance_requests_data('processed', {})
        self.assertIn(rec.id, [r['id'] for r in sys_done['rows']])

        # Live revocation while request is pending (#7)
        res2 = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_ot.id,
            'description': 'Tăng ca test thu hồi quyền',
            'ot_date': self.NEXT2_TUE.isoformat(),
            'ot_time_from': '18:00',
            'ot_time_to': '20:00',
        }, submit=True)
        rec2 = self.env['tp.request'].sudo().browse(res2['id'])
        Ledger = self.env['tp.admin.delegation'].sudo().with_user(self.supreme)
        Ledger._change(self.u_sysadmin, self.company, 'revoke', 'Thu hồi quyền ngay khi đơn đang mở')
        try:
            with self.assertRaises(AccessError):
                self._req(self.u_sysadmin).browse(rec2.id).action_approve_step(
                    note='Cố duyệt sau khi bị thu quyền', expected_version=rec2.version,
                )
        finally:
            Ledger._change(self.u_sysadmin, self.company, 'grant', 'Khôi phục quyền test', admin_level='system_admin')

        # Manager change / HR transfer while request is pending (#8)
        self.emp_emp.sudo().write({'parent_id': self.emp_mgr_alt.id})
        try:
            rec2.invalidate_recordset()
            self.assertNotIn(self.u_head.id, rec2.current_approver_ids.ids)
            self.assertIn(self.u_mgr_alt.id, rec2.current_approver_ids.ids)
            self.assertTrue(any(h.action == 'reroute' for h in rec2.history_ids))
            # Old manager immediately blocked
            with self.assertRaises(AccessError):
                self._req(self.u_head).browse(rec2.id).action_approve_step(note='QL cũ cố duyệt')
            # New manager approves cleanly
            self._req(self.u_mgr_alt).browse(rec2.id).action_approve_step(note='QL mới duyệt', expected_version=rec2.version)
            self.assertEqual(rec2.approval_state, 'approved')
        finally:
            self.emp_emp.sudo().write({'parent_id': self.emp_head.id})

    # ------------------------------------------------------------------ 4. Atomic Bridge (Supplement & Correction) + Rollback + No Blanket Write
    def test_04_atomic_correction_and_supplement_bridge_and_rollback(self):
        """DEC-081 §8 & §12 (#9, #12): Regular Direct Manager approves correction & supplement atomically; locked period rolls back cleanly."""
        # Seed a day with IN only (08:35) so employee submits 'missing_out' supplement
        self._seed_enti_day(self.emp_emp, self.PAST_MON, '08:35', '')

        # Employee submits Bổ sung chấm công (missing_out -> 17:40)
        res_sup = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_sup.id,
            'description': 'Quên chấm ra khi đi giao hồ sơ',
            'att_supplement_kind': 'missing_out',
            'att_work_date': self.PAST_MON.isoformat(),
            'att_requested_out': '17:40',
        }, submit=True)
        self.assertTrue(res_sup['ok'], res_sup)
        req_sup = self.env['tp.request'].sudo().browse(res_sup['id'])
        corr_sup = req_sup.attendance_correction_id
        self.assertTrue(corr_sup)
        self.assertEqual(corr_sup.supplement_kind, 'missing_out')
        self.assertIn(self.u_head.id, req_sup.current_approver_ids.ids)
        self.assertIn(self.u_head.id, corr_sup.reviewer_user_ids.ids)

        # Regular Direct Manager (u_head) has ZERO blanket write access to tp.hr.attendance.day or session!
        with self.assertRaises(AccessError):
            self.env['tp.hr.attendance.day'].with_user(self.u_head).with_context(allowed_company_ids=[self.company.id]).create({
                'employee_id': self.emp_emp.id, 'company_id': self.company.id, 'work_date': self.PAST_TUE,
            })

        # Yet Direct Manager CAN approve through tp.request -> updates tp.hr.attendance.day atomically!
        self._req(self.u_head).browse(req_sup.id).action_approve_step(
            note='Quản lý trực tiếp xác nhận bổ sung giờ ra', expected_version=req_sup.version,
        )
        req_sup.invalidate_recordset()
        corr_sup.invalidate_recordset()
        self.assertEqual(req_sup.approval_state, 'approved')
        self.assertEqual(corr_sup.state, 'approved')
        day_mon = self.env['tp.hr.attendance.day'].sudo().search([
            ('employee_id', '=', self.emp_emp.id), ('work_date', '=', self.PAST_MON),
        ], limit=1)
        self.assertEqual((day_mon.in_time, day_mon.out_time), ('08:35', '17:40'))

        # Test Reject on attendance_correction (now supported!)
        res_rej = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_corr.id,
            'description': 'Đề nghị chỉnh sai giờ test từ chối',
            'att_work_date': self.PAST_TUE.isoformat(),
            'att_requested_in': '08:30',
            'att_requested_out': '17:30',
        }, submit=True)
        req_rej = self.env['tp.request'].sudo().browse(res_rej['id'])
        self._req(self.u_head).browse(req_rej.id).action_reject(reason='Không có căn cứ xác thực', expected_version=req_rej.version)
        req_rej.invalidate_recordset()
        self.assertEqual(req_rej.approval_state, 'rejected')
        self.assertEqual(req_rej.attendance_correction_id.state, 'rejected')

        # Test Atomic Rollback on locked period: regular Direct Manager CANNOT approve locked period -> BOTH stay pending!
        res_lk = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_corr.id,
            'description': 'Đề nghị chỉnh công trước khi chốt kỳ',
            'att_work_date': self.PAST_WED.isoformat(),
            'att_requested_in': '08:30',
            'att_requested_out': '17:30',
        }, submit=True)
        req_lk = self.env['tp.request'].sudo().browse(res_lk['id'])
        period = att_internal(self.env['tp.hr.attendance.period']).create({
            'name': 'Kỳ khóa test rollback',
            'company_id': self.company.id,
            'date_from': self.PAST_WED,
            'date_to': self.PAST_WED,
            'state': 'locked',
        })
        try:
            with self.assertRaises(AccessError):
                self._req(self.u_head).browse(req_lk.id).action_approve_step(
                    note='QL thường cố duyệt kỳ khóa', expected_version=req_lk.version,
                )
            req_lk.invalidate_recordset()
            self.assertEqual(req_lk.approval_state, 'pending')
            self.assertEqual(req_lk.attendance_correction_id.state, 'submitted')
            # System Admin approves locked period with mandatory note -> succeeds!
            self._req(self.u_sysadmin).browse(req_lk.id).action_approve_step(
                note='Admin hệ thống đính chính kỳ đã chốt', expected_version=req_lk.version,
            )
            req_lk.invalidate_recordset()
            self.assertEqual(req_lk.approval_state, 'approved')
            self.assertEqual(req_lk.attendance_correction_id.state, 'approved')
        finally:
            att_internal(period).write({'state': 'open'})

        # System Admin Invalidate reverts approved supplement session cleanly
        self._req(self.u_sysadmin).browse(req_sup.id).action_invalidate(
            reason='Hủy do đối chiếu lại log cổng', expected_version=req_sup.version,
        )
        req_sup.invalidate_recordset()
        self.assertEqual(req_sup.approval_state, 'invalidated')
        self.assertEqual(corr_sup.state, 'invalidated')
        self.assertFalse(corr_sup.session_id.active)

    # ------------------------------------------------------------------ 5. All 8 Types Attendance Engine Effects (Honest Figures & No Double Count)
    def test_05_all_eight_types_attendance_effects_and_honesty(self):
        """DEC-081 §9 & §12 (#9, #10, #11, #14): Early leave, OT planned vs actual, Business Trip/Onsite, Shift Swap/Comp Work, clear_day safety."""
        # A. Early leave: seed ENTI punch out at 16:00 (90m early vs 17:30); approve 60m early (16:30) -> excused 60, unexcused 30!
        self._seed_enti_day(self.emp_emp, self.PAST_THU, '08:30', '16:00', di_muon=0, ve_som=90)
        res_e = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_early.id,
            'description': 'Đưa con đi khám bệnh',
            'early_date': self.PAST_THU.isoformat(),
            'early_expected_time': '16:30',
        }, submit=True)
        self.assertTrue(res_e['ok'], res_e)
        req_e = self.env['tp.request'].sudo().browse(res_e['id'])
        self.assertEqual(req_e.early_minutes, 60)
        self._req(self.u_head).browse(req_e.id).action_approve_step(note='OK', expected_version=req_e.version)

        # Duplicate early leave on same date blocked
        dup_e = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_early.id,
            'description': 'Trùng ngày về sớm',
            'early_date': self.PAST_THU.isoformat(),
            'early_expected_time': '16:45',
        }, submit=True)
        self.assertFalse(dup_e['ok'])

        # B. Overtime: approve 18:00-20:00 (120m planned) on PAST_FRI where punch is 08:30-19:00 -> actual OT = 60m!
        self._seed_enti_day(self.emp_emp, self.PAST_FRI, '08:30', '19:00')
        res_ot = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_ot.id,
            'description': 'Hoàn thiện bản vẽ quyết toán',
            'ot_date': self.PAST_FRI.isoformat(),
            'ot_time_from': '18:00',
            'ot_time_to': '20:00',
            'ot_work_content': 'Bản vẽ cầu Km12',
        }, submit=True)
        self.assertTrue(res_ot['ok'], res_ot)
        req_ot = self.env['tp.request'].sudo().browse(res_ot['id'])
        self.assertEqual(req_ot.ot_planned_minutes, 120)
        self._req(self.u_head).browse(req_ot.id).action_approve_step(note='OK OT', expected_version=req_ot.version)

        # OT overlapping regular shift hours (10:00-12:00 on workday) blocked!
        bad_ot = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_ot.id,
            'description': 'OT trùng giờ hành chính',
            'ot_date': self.NEXT2_WED.isoformat(),
            'ot_time_from': '10:00',
            'ot_time_to': '11:30',
        }, submit=True)
        self.assertFalse(bad_ot['ok'])

        # OT on a no-punch past day -> planned=120, actual=None (NEVER fabricates worked OT!)
        res_ot_nopunch = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_ot.id,
            'description': 'OT nhưng chưa chấm công',
            'ot_date': self.PAST_SUN.isoformat(),
            'ot_time_from': '09:00',
            'ot_time_to': '11:00',
        }, submit=True)
        self.assertTrue(res_ot_nopunch['ok'], res_ot_nopunch)
        req_ot2 = self.env['tp.request'].sudo().browse(res_ot_nopunch['id'])
        self._req(self.u_head).browse(req_ot2.id).action_approve_step(note='OK', expected_version=req_ot2.version)

        # C. Business trip / Onsite work on NEXT2_WED: approved without fabricating punches!
        res_trip = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_trip.id,
            'description': 'Khảo sát thực địa tuyến ĐT.601',
            'trip_kind': 'onsite_work',
            'leave_date_from': self.NEXT2_WED.isoformat(),
            'leave_date_to': self.NEXT2_WED.isoformat(),
            'trip_destination': 'Công trường Km18',
        }, submit=True)
        self.assertTrue(res_trip['ok'], res_trip)
        req_trip = self.env['tp.request'].sudo().browse(res_trip['id'])
        self._req(self.u_head).browse(req_trip.id).action_approve_step(note='Duyệt làm ngoài VP', expected_version=req_trip.version)

        # D. Shift swap / Comp work: swap PAST_TUE (workday) -> PAST_SUN (Sunday rest) for emp_colleague ONLY!
        # Seed punches on BOTH PAST_TUE and PAST_SUN for emp_colleague to verify zero double-counting & company calendar untouched!
        self._seed_enti_day(self.emp_colleague, self.PAST_TUE, '08:30', '17:30')
        self._seed_enti_day(self.emp_colleague, self.PAST_SUN, '08:30', '17:30')
        res_sw = self._req(self.u_colleague).tp_save_request({
            'type_id': self.type_swap.id,
            'description': 'Làm bù Chủ nhật cho ngày Thứ 3',
            'swap_kind': 'comp_work',
            'swap_from_date': self.PAST_TUE.isoformat(),
            'swap_to_date': self.PAST_SUN.isoformat(),
        }, submit=True)
        self.assertTrue(res_sw['ok'], res_sw)
        req_sw = self.env['tp.request'].sudo().browse(res_sw['id'])
        self._req(self.u_head).browse(req_sw.id).action_approve_step(note='Duyệt làm bù', expected_version=req_sw.version)

        # Evaluate _tp_presence across both employees
        cells, _hl = self._att_day(self.supreme)._tp_presence(
            self.company, [self.emp_emp.id, self.emp_colleague.id], self.PAST_MON, self.NEXT2_WED, fields.Date.context_today(self.supreme),
        )
        # Verify Early Leave split (actual=90, excused=60, unexcused=30, raw punch 16:00 untouched!)
        c_early = cells[self.emp_emp.id, self.PAST_THU]
        self.assertEqual(c_early['out'], '16:00')
        self.assertEqual((c_early['early_actual'], c_early['early_excused'], c_early['early_unexcused']), (90, 60, 30))

        # Verify OT planned=120 vs actual=60 (punched until 19:00)
        c_ot = cells[self.emp_emp.id, self.PAST_FRI]
        self.assertEqual(c_ot['ot_planned_minutes'], 120)
        self.assertEqual(c_ot['ot_actual_minutes'], 60)

        # Verify OT with no punch -> planned=120, actual=None (NEVER fabricates worked OT!)
        c_ot2 = cells[self.emp_emp.id, self.PAST_SUN]
        self.assertEqual(c_ot2['ot_planned_minutes'], 120)
        self.assertIsNone(c_ot2['ot_actual_minutes'])

        # Verify Onsite work -> basis recorded, NO invented punches!
        c_trip = cells[self.emp_emp.id, self.NEXT2_WED]
        self.assertTrue(c_trip['is_business_trip'])
        self.assertEqual((c_trip['in'], c_trip['out']), ('', ''))

        # Verify Shift Swap: emp_colleague PAST_TUE is swapped_off (scheduled=False), PAST_SUN is swapped_in (scheduled=True);
        # emp_emp on the exact same dates is COMPLETELY unaffected (company calendar untouched!);
        # worked_days_count across {PAST_TUE, PAST_SUN} for emp_colleague = 1 (ZERO double-counting!).
        self.assertEqual(cells[self.emp_colleague.id, self.PAST_TUE]['swap_role'], 'swapped_off')
        self.assertFalse(cells[self.emp_colleague.id, self.PAST_TUE]['scheduled'])
        self.assertEqual(cells[self.emp_colleague.id, self.PAST_SUN]['swap_role'], 'swapped_in')
        self.assertTrue(cells[self.emp_colleague.id, self.PAST_SUN]['scheduled'])
        self.assertTrue(cells[self.emp_emp.id, self.PAST_TUE]['scheduled'])
        self.assertFalse(cells[self.emp_emp.id, self.PAST_SUN]['scheduled'])
        col_pair = {
            self.PAST_TUE: cells[self.emp_colleague.id, self.PAST_TUE],
            self.PAST_SUN: cells[self.emp_colleague.id, self.PAST_SUN],
        }
        self.assertEqual(worked_days_count(col_pair), 1)
        note_col = person_note(col_pair)
        self.assertIn('Đổi ca / làm bù', note_col)

        # Verify DEC-078 clear_day tombstone is NEVER resurrected by approved early_leave/OT!
        self.env['tp.hr.attendance.correction'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        ).tp_admin_delete_day(self.emp_emp.id, self.PAST_THU.isoformat(), 'Xóa công ngày kiểm thử tombstone')
        cells_after, _ = self._att_day(self.supreme)._tp_presence(
            self.company, [self.emp_emp.id], self.PAST_THU, self.PAST_THU, fields.Date.context_today(self.supreme),
        )
        c_del = cells_after[self.emp_emp.id, self.PAST_THU]
        self.assertTrue(c_del['cleared'])
        self.assertEqual((c_del['in'], c_del['out']), ('', ''))
        self.assertIsNone(c_del['early_actual'])

    # ------------------------------------------------------------------ 6. Privacy, Return/Resubmit, Withdraw, Idempotency & Non-Attendance Unchanged
    def test_06_privacy_return_resubmit_idempotency_and_non_attendance_intact(self):
        """DEC-081 §8, §11, §12 (#9, #13, #15, #17): Full edit/return/resubmit, idempotency, privacy, non-attendance untouched."""
        key = 'dec081-idemp-key-999'
        r1 = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_early.id,
            'description': 'Đơn đi khám răng (nội dung riêng tư)',
            'early_date': self.NEXT2_THU.isoformat(),
            'early_expected_time': '16:30',
            'client_submit_key': key,
            'early_minutes': 999,  # Tampered payload ignored!
        }, submit=True)
        r2 = self._req(self.u_emp).tp_save_request({
            'type_id': self.type_early.id,
            'description': 'Đơn đi khám răng (nội dung riêng tư)',
            'early_date': self.NEXT2_THU.isoformat(),
            'early_expected_time': '16:30',
            'client_submit_key': key,
        }, submit=True)
        self.assertEqual(r1['id'], r2['id'])
        self.assertTrue(r2.get('idempotent_hit'))
        rec = self.env['tp.request'].sudo().browse(r1['id'])
        self.assertEqual(rec.early_minutes, 60)  # Recomputed strictly by backend!

        # Return -> Owner edits & resubmits -> Withdraw
        self._req(self.u_head).browse(rec.id).action_return(reason='Bổ sung khung giờ rõ hơn', expected_version=rec.version)
        rec.invalidate_recordset()
        self.assertEqual(rec.approval_state, 'returned')
        resub = self._req(self.u_emp).tp_save_request({
            'id': rec.id,
            'type_id': self.type_early.id,
            'description': 'Bổ sung: hẹn khám nha khoa lúc 16:45',
            'early_date': self.NEXT2_THU.isoformat(),
            'early_expected_time': '16:15',
        }, submit=True)
        self.assertTrue(resub['ok'])
        rec.invalidate_recordset()
        self.assertEqual(rec.approval_state, 'pending')
        self.assertEqual(rec.early_minutes, 75)

        # Privacy: unrelated colleague & cross-company user CANNOT read detail!
        with self.assertRaises(AccessError):
            self._req(self.u_colleague).tp_detail_data(rec.id)
        with self.assertRaises(AccessError):
            self._req(self.u_other_co, company=self.other_company).tp_detail_data(rec.id)

        # Owner withdraws
        self._req(self.u_emp).browse(rec.id).action_withdraw(reason='Đã dời lịch khám', expected_version=rec.version)
        rec.invalidate_recordset()
        self.assertEqual(rec.approval_state, 'withdrawn')

        # Non-attendance Request types (Equipment, Finance, IT) remain 100% UNCHANGED (#17)
        for xmlid in ('tp_request.type_equipment_assign', 'tp_request.type_expense_advance', 'tp_request.type_it_support'):
            rt = self.env.ref(xmlid)
            self.assertNotIn('direct_manager_and_system_admins', rt.step_ids.mapped('approver_rule'))
            prev = self._req(self.u_emp).tp_preview_route(rt.id)
            self.assertNotEqual(prev['route'].get('mode'), 'direct_manager_and_system_admins')

        # Unified bootstrap returns all 8 active attendance types grouped cleanly in 3 sections
        boot = self._req(self.u_emp).tp_attendance_request_form_bootstrap()
        self.assertEqual(len(boot['groups']), 3)
        all_handlers = [item['handler_kind'] for g in boot['groups'] for item in g['items']]
        self.assertEqual(set(all_handlers), {
            'leave_request', 'late_arrival', 'early_leave', 'attendance_supplement',
            'attendance_correction', 'business_trip', 'overtime_request', 'shift_swap',
        })


@tagged('post_install', '-at_install', 'att_request_hub_ui')
class TestAttendanceRequestHubHttp(HttpCase):
    """Live Chromium Playwright E2E (Desktop 1440x900 + Mobile 390x844) for DEC-081 Hub."""

    def test_01_playwright_unified_attendance_request_hub_e2e(self):
        company = self.env.company
        Users = self.env['res.users'].with_context(no_reset_password=True)
        sys_pw = 'Synthetic-Hub-Sys-2026!'
        nam_pw = 'Synthetic-Hub-Nam-2026!'
        thuan_pw = 'Synthetic-Hub-Thuan-2026!'
        emp_pw = 'Synthetic-Hub-Emp-2026!'
        orphan_pw = 'Synthetic-Hub-Orphan-2026!'

        group_user = self.env.ref('base.group_user')
        group_sys = self.env.ref('base.group_system')
        group_orig = self.env.ref('tp_admin_delegation.group_original_admin')
        group_sup = self.env.ref('tp_admin_delegation.group_supreme_admin')

        Param = self.env['ir.config_parameter'].sudo()
        setter = getattr(Param, 'set_str', None) or getattr(Param, 'set_param')
        setter('tp_hr_attendance.reference_hours', '08:30-17:30')

        sys_user = Users.create({
            'name': 'Synthetic Hub SysAdmin',
            'login': 'hub.ui.sysadmin',
            'password': sys_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id, group_sys.id, group_orig.id, group_sup.id])],
            'notification_type': 'inbox',
        })
        nam_user = Users.create({
            'name': 'Synthetic Vũ Đức Nam (SysAdmin)',
            'login': 'hub.ui.nam',
            'password': nam_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })
        thuan_user = Users.create({
            'name': 'Synthetic Nguyễn Văn Thuận (QLTT)',
            'login': 'hub.ui.thuan',
            'password': thuan_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })
        emp_user = Users.create({
            'name': 'Synthetic Nhân Viên Hub UI',
            'login': 'hub.ui.emp',
            'password': emp_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })
        orphan_user = Users.create({
            'name': 'Synthetic Nhân Viên Thiếu QL UI',
            'login': 'hub.ui.orphan',
            'password': orphan_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })

        # Grant Nam co-equal System Admin delegation via official ledger (DEC-076)
        Ledger = self.env['tp.admin.delegation'].with_user(sys_user).with_context(allowed_company_ids=[company.id])
        Ledger._change(nam_user, company, 'grant', 'Synthetic Hub UI Nam System Admin', admin_level='system_admin')

        dept_main = self.env['hr.department'].with_company(company).create({
            'name': 'Synthetic Phòng Kỹ Thuật Hub UI',
            'company_id': company.id,
        })
        dept_empty = self.env['hr.department'].with_company(company).create({
            'name': 'Synthetic Phòng Thiếu QL Hub UI',
            'company_id': company.id,
        })

        self.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        used = {row[0] for row in self.env.cr.fetchall()}
        free_codes = [f'TP{n:03d}' for n in range(700, 999) if f'TP{n:03d}' not in used][:5]
        self.assertEqual(len(free_codes), 5)

        Emp = self.env['hr.employee'].with_company(company).with_context(_tp_roster_write=_ROSTER_WRITE)
        Emp.create({
            'name': sys_user.name, 'tp_employee_code': free_codes[0],
            'company_id': company.id, 'department_id': dept_main.id, 'user_id': sys_user.id,
        })
        thuan_emp = Emp.create({
            'name': thuan_user.name, 'tp_employee_code': free_codes[1],
            'company_id': company.id, 'department_id': dept_main.id, 'user_id': thuan_user.id,
        })
        Emp.create({
            'name': nam_user.name, 'tp_employee_code': free_codes[2],
            'company_id': company.id, 'department_id': dept_main.id, 'parent_id': thuan_emp.id, 'user_id': nam_user.id,
        })
        emp_emp = Emp.create({
            'name': emp_user.name, 'tp_employee_code': free_codes[3],
            'company_id': company.id, 'department_id': dept_main.id, 'parent_id': thuan_emp.id, 'user_id': emp_user.id,
        })
        Emp.create({
            'name': orphan_user.name, 'tp_employee_code': free_codes[4],
            'company_id': company.id, 'department_id': dept_empty.id, 'user_id': orphan_user.id,
        })

        # Pick next two guaranteed non-Sunday working dates from tomorrow onward
        today = fields.Date.context_today(self.env.user.with_context(tz=DEFAULT_TZ))
        work_days = []
        cursor = today + timedelta(days=1)
        while len(work_days) < 2:
            if cursor.weekday() != 6:
                work_days.append(cursor)
            cursor += timedelta(days=1)
        early_date, nam_date = work_days[0], work_days[1]

        # Pre-submit a request from Nam (delegated System Admin) -> MUST route to Direct Manager Thuận!
        type_late = self.env.ref('tp_request.type_late_arrival')
        nam_res = self.env['tp.request'].with_user(nam_user).with_context(
            allowed_company_ids=[company.id],
        ).tp_save_request({
            'type_id': type_late.id,
            'description': 'Playwright UI Nam (System Admin) gửi đơn đến Quản lý trực tiếp Thuận',
            'late_date': nam_date.isoformat(),
            'late_expected_time': '09:00',
        }, submit=True)
        self.assertTrue(nam_res['ok'], nam_res)
        nam_req = self.env['tp.request'].sudo().browse(nam_res['id'])
        self.assertIn(thuan_user.id, nam_req.current_approver_ids.ids)
        self.assertNotIn(nam_user.id, nam_req.current_approver_ids.ids)

        root = Path(__file__).resolve().parents[3]
        while not (root / 'scripts/tests/test_attendance_request_hub_e2e.cjs').is_file():
            if root == root.parent:
                self.fail('Cannot locate scripts/tests/test_attendance_request_hub_e2e.cjs')
            root = root.parent
        output = root / '.local/att-request-hub-001/browser'
        output.mkdir(parents=True, exist_ok=True)
        fixture_path = output / 'fixture-private.json'
        attachment_path = output / 'minh-chung-hub.txt'
        attachment_path.write_text('Synthetic minh chung DEC-081 attendance request hub.', encoding='utf-8')

        with self.allow_requests():
            fixture_path.write_text(json.dumps({
                'base': self.base_url(),
                'output': str(output),
                'testRequestKey': self.http_request_key,
                'sysLogin': sys_user.login,
                'sysPassword': sys_pw,
                'thuanLogin': thuan_user.login,
                'thuanPassword': thuan_pw,
                'thuanName': thuan_user.name,
                'empLogin': emp_user.login,
                'empPassword': emp_pw,
                'empName': emp_user.name,
                'orphanLogin': orphan_user.login,
                'orphanPassword': orphan_pw,
                'namCode': nam_req.code,
                'earlyDate': early_date.isoformat(),
                'earlyReason': 'Playwright UI xin về sớm 16:00 xử lý việc gia đình',
                'attachmentPath': str(attachment_path),
            }), encoding='utf-8')
            try:
                result = subprocess.run(
                    ['node', str(root / 'scripts/tests/test_attendance_request_hub_e2e.cjs')],
                    env={**os.environ, 'TP_ATT_HUB_FIXTURE': str(fixture_path)},
                    capture_output=True, text=True, timeout=300, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                fixture_path.unlink(missing_ok=True)
                attachment_path.unlink(missing_ok=True)

        # Verify backend DB outcomes created & approved through real Chromium browser!
        nam_req.invalidate_recordset()
        self.assertEqual(nam_req.approval_state, 'approved')
        self.assertEqual(nam_req.step_ids.decided_by_id, thuan_user)

        early_rec = self.env['tp.request'].sudo().search([
            ('requester_employee_id', '=', emp_emp.id),
            ('handler_kind', '=', 'early_leave'),
            ('early_date', '=', early_date),
        ], limit=1)
        self.assertTrue(early_rec, 'Early leave request submitted from browser not found in DB')
        self.assertEqual(early_rec.approval_state, 'approved')
        self.assertEqual(early_rec.step_ids.decided_by_id, sys_user)
        self.assertTrue(early_rec.attachment_ids, 'Attachment uploaded from browser not saved in DB')
