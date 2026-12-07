# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Comprehensive tests for Attendance-Integrated Leave & Late-Arrival Requests (DEC-080, Cases 4-22 & 24).

Synthetic fixtures only — rolled back cleanly with TransactionCase.
"""
import base64
import json
import os
import subprocess
from datetime import date, time, timedelta
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    local_to_utc,
)
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    internal as att_internal,
)
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE


@tagged('post_install', '-at_install', 'tp_att_leave_late')
class TestAttendanceLeaveLate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env['res.company'].create({'name': 'Synthetic AttReq Company'})
        cls.other_company = cls.env['res.company'].create({'name': 'Synthetic Other AttReq Co'})
        cls.supreme = cls.env.ref('base.user_admin')
        cls.supreme.sudo().write({
            'company_ids': [Command.link(cls.company.id), Command.link(cls.other_company.id)],
            'notification_type': 'inbox',
        })
        cls.env['tp.admin.delegation']._migrate_admin_full_001()

        base_grp = cls.env.ref('base.group_user')
        hr_user_grp = cls.env.ref('hr.group_hr_user')
        hr_mgr_grp = cls.env.ref('hr.group_hr_manager')

        # Departments (including a virtual department)
        Dept = cls.env['hr.department'].with_company(cls.company)
        cls.dept_eng = Dept.create({'name': 'Synthetic Phòng Kỹ thuật', 'company_id': cls.company.id})
        cls.dept_virt = Dept.create({
            'name': 'Synthetic Ban Dự án Ảo',
            'company_id': cls.company.id,
            'tp_department_kind': 'virtual',
        })
        cls.dept_nohead = Dept.create({'name': 'Synthetic Phòng Thiếu QL', 'company_id': cls.company.id})
        cls.dept_other_co = cls.env['hr.department'].with_company(cls.other_company).create({
            'name': 'Synthetic Phòng Công Ty Khác',
            'company_id': cls.other_company.id,
        })

        # Users
        cls.u_hr = cls._make_user('attreq.hr', 'HR AttReq (Test)', [base_grp.id, hr_user_grp.id, hr_mgr_grp.id])
        cls.u_sysadmin = cls._make_user('attreq.sysadmin', 'Admin Hệ Thống 2 (Test)', [base_grp.id])
        cls.u_biz_mgr = cls._make_user('attreq.bizmgr', 'Quản Lý Kiêm Admin Nghiệp Vụ (Test)', [base_grp.id])
        cls.u_biz_other = cls._make_user('attreq.bizother', 'Admin Nghiệp Vụ Khác (Test)', [base_grp.id])
        cls.u_mgr_other = cls._make_user('attreq.mgrother', 'Trưởng Phòng Ảo (Test)', [base_grp.id])
        cls.u_emp = cls._make_user('attreq.emp', 'Nhân Viên Gửi Đơn (Test)', [base_grp.id])
        cls.u_peer = cls._make_user('attreq.peer', 'Đồng Nghiệp Khác (Test)', [base_grp.id])
        cls.u_orphan = cls._make_user('attreq.orphan', 'Nhân Viên Thiếu Quản Lý (Test)', [base_grp.id])
        cls.u_fallback = cls._make_user('attreq.fallback', 'Nhân Viên Dự Phòng TP (Test)', [base_grp.id])
        cls.u_other_co = cls._make_user('attreq.otherco', 'Nhân Viên Công Ty Khác (Test)', [base_grp.id], company=cls.other_company)

        # Grant co-equal System Admin to u_sysadmin, and Business Admin ('admin') to u_biz_mgr & u_biz_other
        Ledger = cls.env['tp.admin.delegation'].with_user(cls.supreme).with_context(
            allowed_company_ids=[cls.company.id],
        )
        Ledger._change(cls.u_sysadmin, cls.company, 'grant', 'Synthetic co-equal System Admin', admin_level='system_admin')
        Ledger._change(cls.u_biz_mgr, cls.company, 'grant', 'Synthetic Business Admin who is also Direct Manager', admin_level='admin')
        Ledger._change(cls.u_biz_other, cls.company, 'grant', 'Synthetic unrelated Business Admin', admin_level='admin')

        cls._free_codes = cls._collect_free_codes(25)
        # Employees & reporting hierarchy (mirrors Nam -> Thuận where direct manager holds Business Admin)
        cls.emp_supreme = cls._make_emp(cls.supreme, cls.dept_nohead)
        cls.emp_sysadmin = cls._make_emp(cls.u_sysadmin, cls.dept_nohead, parent=cls.emp_supreme)
        cls.emp_biz_mgr = cls._make_emp(cls.u_biz_mgr, cls.dept_eng)
        cls.emp_biz_other = cls._make_emp(cls.u_biz_other, cls.dept_eng)
        cls.emp_mgr_other = cls._make_emp(cls.u_mgr_other, cls.dept_virt)
        cls.dept_eng.write({'manager_id': cls.emp_biz_mgr.id})
        cls.dept_virt.write({'manager_id': cls.emp_mgr_other.id})

        cls.emp_emp = cls._make_emp(cls.u_emp, cls.dept_eng, parent=cls.emp_biz_mgr)
        cls.emp_peer = cls._make_emp(cls.u_peer, cls.dept_eng, parent=cls.emp_biz_mgr)
        cls.emp_orphan = cls._make_emp(cls.u_orphan, cls.dept_nohead, parent=False)
        cls.emp_fallback = cls._make_emp(cls.u_fallback, cls.dept_virt, parent=False)
        cls.emp_other_co = cls._make_emp(cls.u_other_co, cls.dept_other_co, company=cls.other_company)

        # Ensure standard reference hours on test company & clear default calendar attendances on synthetic company
        Param = cls.env['ir.config_parameter'].sudo()
        setter = getattr(Param, 'set_str', None) or getattr(Param, 'set_param')
        setter('tp_hr_attendance.reference_hours', '08:30-17:00')
        if cls.company.resource_calendar_id:
            cls.company.resource_calendar_id = False

        cls.type_leave = cls.env.ref('tp_request.type_leave_request')
        cls.type_late = cls.env.ref('tp_request.type_late_arrival')
        cls.type_trip = cls.env.ref('tp_request.type_business_trip')
        cls.type_expense = cls.env.ref('tp_request.type_expense_advance')

        # Deterministic fixed working week in the near past (Monday 2026-11-09 .. Sunday 2026-11-15)
        cls.MON = date(2026, 11, 9)
        cls.TUE = date(2026, 11, 10)
        cls.WED = date(2026, 11, 11)
        cls.THU = date(2026, 11, 12)
        cls.FRI = date(2026, 11, 13)
        cls.SAT = date(2026, 11, 14)
        cls.SUN = date(2026, 11, 15)
        cls.NEXT_MON = date(2026, 11, 16)

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _make_user(cls, login, name, group_ids, company=None):
        comp = company or cls.company
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'company_id': comp.id,
            'company_ids': [Command.set([comp.id])],
            'group_ids': [Command.set(group_ids)],
            'notification_type': 'inbox',
        })

    @classmethod
    def _collect_free_codes(cls, needed=20):
        used = set()
        cls.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        for (code,) in cls.env.cr.fetchall():
            used.add(code)
        free = []
        for n in range(700, 999):
            cand = f'TP{n:03d}'
            if cand not in used:
                free.append(cand)
                if len(free) >= needed:
                    break
        return free

    @classmethod
    def _make_emp(cls, user, dept, parent=False, company=None):
        comp = company or cls.company
        code = cls._free_codes.pop(0)
        return cls.env['hr.employee'].with_company(comp).with_context(_tp_roster_write=_ROSTER_WRITE).create({
            'name': user.name,
            'tp_employee_code': code,
            'company_id': comp.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'date_version': fields.Date.today(),
        })

    def _req(self, user, company=None):
        comp = company or self.company
        return self.env['tp.request'].with_user(user).with_context(allowed_company_ids=[comp.id])

    def _att(self, user, company=None):
        comp = company or self.company
        return self.env['tp.hr.attendance.day'].with_user(user).with_context(allowed_company_ids=[comp.id])

    def _submit_leave(self, user, d_from, d_to, unit='full_day', kind='annual', submit=True, **extra):
        payload = {
            'type_id': self.type_leave.id,
            'title': extra.pop('title', f'Nghỉ phép {d_from.isoformat()}'),
            'description': extra.pop('description', 'Lý do cá nhân bảo mật: khám sức khỏe gia đình'),
            'leave_kind': kind,
            'leave_unit': unit,
            'leave_date_from': d_from.isoformat(),
            'leave_date_to': d_to.isoformat(),
            **extra,
        }
        return self._req(user).tp_save_request(payload, submit=submit)

    def _submit_late(self, user, late_date, expected_time='09:00', submit=True, **extra):
        payload = {
            'type_id': self.type_late.id,
            'title': extra.pop('title', f'Xin đi muộn {late_date.isoformat()}'),
            'description': extra.pop('description', 'Lý do riêng tư: đưa con đi khám răng buổi sáng'),
            'late_date': late_date.isoformat(),
            'late_expected_time': expected_time,
            **extra,
        }
        return self._req(user).tp_save_request(payload, submit=submit)

    def _confirm_rule(self, start=8.5, break_start=12.0, break_end=13.0, end=17.0):
        Rule = self.env['tp.hr.attendance.rule'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        )
        rule = Rule.create({
            'name': 'Synthetic Ca hành chính 08:30-17:00 (nghỉ trưa 12:00-13:00)',
            'company_id': self.company.id,
            'date_from': date(2026, 1, 1),
            'mon': True,
            'tue': True,
            'wed': True,
            'thu': True,
            'fri': True,
            'sat': True,
            'sun': False,
            'start_hour': start,
            'break_start': break_start,
            'break_end': break_end,
            'end_hour': end,
            'standard_hours': 7.5,
        })
        rule.action_confirm()
        return rule

    def _enti_source(self):
        Source = self.env['tp.hr.attendance.source'].sudo()
        found = Source.search([('company_id', '=', self.company.id), ('namespace', '=', 'enti-attreq-test')], limit=1)
        if found:
            return found
        return att_internal(Source).create({
            'name': 'Synthetic ENTI AttReq',
            'company_id': self.company.id,
            'kind': 'enti_api',
            'namespace': 'enti-attreq-test',
            'state': 'ready',
            'live_enabled': True,
            'location_name': 'Văn phòng Test',
        })

    def _seed_enti_day(self, employee, work_date, vao='08:30', ra='17:00', di_muon=0, ve_som=0):
        source = self._enti_source()
        key_nv = f'ENTI-AR-{employee.id}'
        in_dt = local_to_utc(work_date, time(*map(int, vao.split(':')[:2])), DEFAULT_TZ) if vao else False
        out_dt = local_to_utc(work_date, time(*map(int, ra.split(':')[:2])), DEFAULT_TZ) if ra else False
        EntiDay = att_internal(self.env['tp.hr.attendance.enti.day'])
        rec = EntiDay.search([
            ('source_id', '=', source.id), ('key_nv', '=', key_nv), ('work_date', '=', work_date),
        ], limit=1)
        vals = {
            'source_id': source.id,
            'employee_id': employee.id,
            'key_nv': key_nv,
            'work_date': work_date,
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

    # ------------------------------------------------------------------ Cases 4, 5, 6, 7
    def test_01_single_level_any_or_routing_business_admin_exclusion_and_concurrency(self):
        """Cases 4, 5, 6, 7: Direct Manager + System Admins + Supreme Admin; Business Admin excluded; ANY/OR & lock."""
        res = self._submit_leave(self.u_emp, self.MON, self.MON)
        self.assertTrue(res['ok'], res)
        rec = self.env['tp.request'].browse(res['id'])
        self.assertEqual(rec.approval_state, 'pending')

        # Case 4: exact pool = Direct Manager (who happens to hold Business Admin) + System Admin + Supreme Admin
        expected_pool = {self.u_biz_mgr.id, self.u_sysadmin.id, self.supreme.id}
        self.assertEqual(set(rec.current_approver_ids.ids), expected_pool)
        self.assertEqual(rec.direct_manager_source, 'direct_manager')
        self.assertEqual(rec.direct_manager_employee_id, self.emp_biz_mgr)

        # Case 5: unrelated Business Admin & unrelated Manager are EXCLUDED & blocked at backend
        self.assertNotIn(self.u_biz_other.id, rec.current_approver_ids.ids)
        self.assertNotIn(self.u_mgr_other.id, rec.current_approver_ids.ids)
        q_biz_other = self._req(self.u_biz_other).tp_attendance_requests_data('to_approve')
        self.assertNotIn(rec.id, [r['id'] for r in q_biz_other['rows']])
        with self.assertRaises(AccessError):
            rec.with_user(self.u_biz_other).action_approve_step(note='Cố duyệt trái phép')
        with self.assertRaises(AccessError):
            rec.with_user(self.u_mgr_other).action_reject('Cố từ chối trái phép')

        # All 3 eligible approvers see it in 'Cần tôi duyệt'
        for approver in (self.u_biz_mgr, self.u_sysadmin, self.supreme):
            q = self._req(approver).tp_attendance_requests_data('to_approve')
            self.assertIn(rec.id, [r['id'] for r in q['rows']], f'{approver.name} should see pending request')

        stale_version = rec.version

        # Case 6: ONE approver (Direct Manager) approves -> immediately approved, zero second step!
        out = rec.with_user(self.u_biz_mgr).action_approve_step(note='Đồng ý', expected_version=stale_version)
        self.assertEqual(out['status'], 'approved')
        rec.invalidate_recordset()
        self.assertEqual(rec.approval_state, 'approved')
        self.assertFalse(rec.current_approver_ids)
        self.assertEqual(len(rec.step_ids), 1)

        # Peers no longer see it in 'Cần tôi duyệt' & see who approved it in detail
        for peer_approver in (self.u_sysadmin, self.supreme):
            q_after = self._req(peer_approver).tp_attendance_requests_data('to_approve')
            self.assertNotIn(rec.id, [r['id'] for r in q_after['rows']])
            det = self._req(peer_approver).tp_detail_data(rec.id)
            self.assertIn(self.u_biz_mgr.name, det['attendance_routing']['decided_summary'])
            self.assertFalse(det['permissions']['can_approve'])

        # Case 7: Stale version / second approver trying to approve raises informative UserError
        with self.assertRaises(UserError) as ctx_err:
            rec.with_user(self.u_sysadmin).action_approve_step(note='Duyệt trùng', expected_version=stale_version)
        self.assertIn(self.u_biz_mgr.name, str(ctx_err.exception))
        with self.assertRaises(UserError) as ctx_err2:
            rec.with_user(self.supreme).action_approve_step(note='Duyệt lần 2')
        self.assertIn(self.u_biz_mgr.name, str(ctx_err2.exception))

        # Test Late Arrival approved by System Admin closes Direct Manager's queue identically
        res_late = self._submit_late(self.u_emp, self.TUE, '09:00')
        self.assertTrue(res_late['ok'], res_late)
        rec_late = self.env['tp.request'].browse(res_late['id'])
        self.assertEqual(set(rec_late.current_approver_ids.ids), expected_pool)
        rec_late.with_user(self.u_sysadmin).action_approve_step(note='System Admin duyệt')
        self.assertEqual(rec_late.approval_state, 'approved')
        q_mgr_after = self._req(self.u_biz_mgr).tp_attendance_requests_data('to_approve')
        self.assertNotIn(rec_late.id, [r['id'] for r in q_mgr_after['rows']])

    # ------------------------------------------------------------------ Cases 8, 9, 10, 11
    def test_02_anti_self_approval_live_revocation_reconciliation_and_missing_manager(self):
        """Cases 8, 9, 10, 11: Anti-self-approval, live revocation, manager change reconciliation, missing/fallback mgr."""
        # Case 8: System Admin submitting own request is excluded from own approvers & cannot self-approve
        res_self = self._submit_late(self.u_sysadmin, self.WED, '09:00')
        self.assertTrue(res_self['ok'], res_self)
        rec_self = self.env['tp.request'].browse(res_self['id'])
        self.assertNotIn(self.u_sysadmin.id, rec_self.current_approver_ids.ids)
        self.assertIn(self.supreme.id, rec_self.current_approver_ids.ids)
        with self.assertRaises(AccessError):
            rec_self.with_user(self.u_sysadmin).action_approve_step(note='Tự duyệt')

        # Case 9: Live permission revocation mid-session blocks System Admin immediately!
        res_rev = self._submit_leave(self.u_emp, self.THU, self.THU)
        self.assertTrue(res_rev['ok'], res_rev)
        rec_rev = self.env['tp.request'].browse(res_rev['id'])
        self.assertIn(self.u_sysadmin.id, rec_rev.current_approver_ids.ids)

        # Revoke u_sysadmin's System Admin delegation right while rec_rev is pending
        Ledger = self.env['tp.admin.delegation'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        )
        Ledger._change(self.u_sysadmin, self.company, 'revoke', 'Synthetic mid-session revoke')
        try:
            with self.assertRaises(AccessError):
                rec_rev.with_user(self.u_sysadmin).action_approve_step(note='Popup mở sẵn từ trước')
            with self.assertRaises(AccessError):
                rec_rev.with_user(self.u_sysadmin).action_reject('Từ chối sau khi bị thu quyền')
        finally:
            # Restore System Admin delegation for subsequent tests
            Ledger._change(self.u_sysadmin, self.company, 'grant', 'Restore Synthetic System Admin', admin_level='system_admin')

        # Case 10: Manager change & official transfer to Virtual Department reconciles pending request LIVE!
        self.assertIn(self.u_biz_mgr.id, rec_rev.current_approver_ids.ids)
        self.assertNotIn(self.u_mgr_other.id, rec_rev.current_approver_ids.ids)
        wiz = self.env['tp.hr.role.wizard'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        ).create({
            'employee_id': self.emp_emp.id,
            'change_kind': 'transfer',
            'target_department_id': self.dept_virt.id,
            'reason': 'Synthetic điều chuyển sang phòng ảo (Case 10)',
        })
        wiz.action_preview()
        wiz.action_apply()
        self.emp_emp.with_user(self.u_hr).with_context(allowed_company_ids=[self.company.id]).write({
            'parent_id': self.emp_mgr_other.id,
        })
        rec_rev.invalidate_recordset()
        self.assertNotIn(self.u_biz_mgr.id, rec_rev.current_approver_ids.ids)
        self.assertIn(self.u_mgr_other.id, rec_rev.current_approver_ids.ids)
        self.assertIn(self.u_sysadmin.id, rec_rev.current_approver_ids.ids)
        self.assertIn(self.supreme.id, rec_rev.current_approver_ids.ids)
        # Old manager immediately blocked; new virtual dept manager can approve!
        with self.assertRaises(AccessError):
            rec_rev.with_user(self.u_biz_mgr).action_approve_step(note='QL cũ cố duyệt')
        self.assertTrue(any(h.action == 'reroute' for h in rec_rev.history_ids))
        rec_rev.with_user(self.u_mgr_other).action_approve_step(note='QL mới phòng ảo duyệt')
        self.assertEqual(rec_rev.approval_state, 'approved')
        # Restore emp_emp back to dept_eng via transfer wizard + parent_id
        wiz_back = self.env['tp.hr.role.wizard'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        ).create({
            'employee_id': self.emp_emp.id,
            'change_kind': 'transfer',
            'target_department_id': self.dept_eng.id,
            'reason': 'Khôi phục phòng sau Case 10',
        })
        wiz_back.action_preview()
        wiz_back.action_apply()
        self.emp_emp.with_user(self.u_hr).with_context(allowed_company_ids=[self.company.id]).write({
            'parent_id': self.emp_biz_mgr.id,
        })

        # Case 11a (Updated per DEC-081 §6): Missing direct manager -> allows DRAFT ONLY, hard-blocks submit!
        res_orphan_draft = self._submit_leave(self.u_orphan, self.FRI, self.FRI, submit=False)
        self.assertTrue(res_orphan_draft['ok'], res_orphan_draft)
        rec_orphan = self.env['tp.request'].browse(res_orphan_draft['id'])
        self.assertEqual(rec_orphan.approval_state, 'draft')
        with self.assertRaises(UserError):
            self._req(self.u_orphan).browse(rec_orphan.id).action_submit(expected_version=rec_orphan.version)
        prev_orphan = self._req(self.u_orphan).tp_preview_route(self.type_leave.id)
        self.assertFalse(prev_orphan['can_submit'])
        self.assertTrue(bool(prev_orphan['missing_reasons']))

        # Case 11b: Fallback to verified department.manager_id when parent_id is empty
        res_fb = self._submit_leave(self.u_fallback, self.FRI, self.FRI)
        self.assertTrue(res_fb['ok'], res_fb)
        rec_fb = self.env['tp.request'].browse(res_fb['id'])
        self.assertEqual(rec_fb.direct_manager_source, 'department_manager')
        self.assertIn(self.u_mgr_other.id, rec_fb.current_approver_ids.ids)

        # Case 11c: Lone Supreme Admin with no manager & no other System Admin -> blocked cleanly (0 eligible approvers)
        Ledger._change(self.u_sysadmin, self.company, 'revoke', 'Temporary lone admin check')
        try:
            prev = self._req(self.supreme).tp_preview_route(self.type_leave.id)
            self.assertFalse(prev['can_submit'])
            self.assertTrue(bool(prev['missing_reasons']))
        finally:
            Ledger._change(self.u_sysadmin, self.company, 'grant', 'Restore after lone check', admin_level='system_admin')

    # ------------------------------------------------------------------ Case 12
    def test_03_idempotency_payload_tampering_and_cross_company_isolation(self):
        """Case 12: Idempotent submit key, backend recomputation against tampering, cross-company block."""
        key = 'idemp-test-key-001'
        r1 = self._submit_leave(
            self.u_emp, self.MON, self.TUE,
            client_submit_key=key,
            leave_days_count=99.5,  # Tampered client number!
        )
        self.assertTrue(r1['ok'], r1)
        r2 = self._submit_leave(self.u_emp, self.MON, self.TUE, client_submit_key=key)
        self.assertTrue(r2['ok'])
        self.assertEqual(r1['id'], r2['id'])
        self.assertTrue(r2.get('idempotent_hit'))

        rec = self.env['tp.request'].browse(r1['id'])
        # Backend ignored tampered 99.5 and computed exact 2.0 working days (Mon + Tue)
        self.assertEqual(rec.leave_days_count, 2.0)

        # Tampered late_minutes / schedule_start ignored -> backend calculates 30p from 08:30 -> 09:00
        rl = self._submit_late(self.u_emp, self.WED, '09:00', late_minutes=999, late_schedule_start='07:00')
        self.assertTrue(rl['ok'], rl)
        rec_l = self.env['tp.request'].browse(rl['id'])
        self.assertEqual(rec_l.late_schedule_start, '08:30')
        self.assertEqual(rec_l.late_minutes, 30)

        # Cross-company handover employee blocked
        with self.assertRaises((AccessError, ValidationError)):
            self._submit_leave(
                self.u_emp, self.THU, self.THU,
                leave_handover_employee_id=self.emp_other_co.id,
            )

        # Cross-company user cannot read or approve Company A's request
        with self.assertRaises(AccessError):
            self._req(self.u_other_co, company=self.other_company).tp_detail_data(rec.id)

    # ------------------------------------------------------------------ Cases 13, 14, 15
    def test_04_workdays_holidays_half_day_config_overlap_and_morning_leave_late_shift(self):
        """Cases 13, 14, 15: Multi-day/weekend/holiday, missing half-day error vs configured rule, overlaps & morning shift."""
        # Case 13a: Half-day WITHOUT break config MUST fail with explicit missing-config message (never guess 12:00-13:00!)
        bad_half = self._submit_leave(self.u_emp, self.MON, self.MON, unit='half_morning')
        self.assertFalse(bad_half['ok'])
        self.assertTrue(any('nửa ngày' in e['message'].lower() or 'nghỉ trưa' in e['message'].lower() for e in bad_half['field_errors']))

        # Case 13b: Multi-day Mon..Sun counts 6 working days (excludes Sunday rest); add Wednesday holiday -> 5 working days
        holiday = self.env['resource.calendar.leaves'].sudo().create({
            'name': 'Synthetic Company Holiday',
            'company_id': self.company.id,
            'calendar_id': False,
            'resource_id': False,
            'date_from': local_to_utc(self.WED, time(0, 0), DEFAULT_TZ),
            'date_to': local_to_utc(self.WED, time(23, 59), DEFAULT_TZ),
        })
        try:
            ctx_multi = self._req(self.u_emp).tp_attendance_leave_context(
                self.MON.isoformat(), self.SUN.isoformat(), 'full_day',
            )
            self.assertTrue(ctx_multi['calculation']['ok'])
            self.assertEqual(ctx_multi['calculation']['days_count'], 5.0)
            self.assertEqual(len(ctx_multi['calculation']['working_dates']), 5)
            self.assertEqual(len(ctx_multi['calculation']['excluded_dates']), 2)
        finally:
            holiday.unlink()

        # Case 13c: Confirm attendance rule with explicit 12:00-13:00 lunch break -> half-day works!
        self._confirm_rule(start=8.5, break_start=12.0, break_end=13.0, end=17.0)
        res_am = self._submit_leave(self.u_emp, self.MON, self.MON, unit='half_morning')
        self.assertTrue(res_am['ok'], res_am)
        rec_am = self.env['tp.request'].browse(res_am['id'])
        self.assertEqual(rec_am.leave_days_count, 0.5)
        self.assertEqual(rec_am.leave_duration_hours, 3.5)

        # Case 14a: Same half-day overlap blocked
        dup_am = self._submit_leave(self.u_emp, self.MON, self.MON, unit='half_morning')
        self.assertFalse(dup_am['ok'])
        self.assertTrue(any('trùng' in e['message'].lower() for e in dup_am['field_errors']))

        # Case 14b: Non-overlapping morning + afternoon on SAME day ALLOWED!
        res_pm = self._submit_leave(self.u_emp, self.MON, self.MON, unit='half_afternoon')
        self.assertTrue(res_pm['ok'], res_pm)
        rec_pm = self.env['tp.request'].browse(res_pm['id'])
        self.assertEqual(rec_pm.leave_days_count, 0.5)
        self.assertEqual(rec_pm.leave_duration_hours, 4.0)

        # Withdraw PM leave so we can test Case 15 (morning leave + afternoon late arrival) & Case 14c (withdrawn doesn't block)
        rec_pm.with_user(self.u_emp).action_withdraw(reason='Đổi kế hoạch làm chiều')
        self.assertEqual(rec_pm.approval_state, 'withdrawn')

        # Approve morning leave -> shifts late arrival start baseline from 08:30 to 13:00!
        rec_am.with_user(self.u_biz_mgr).action_approve_step(note='Duyệt nghỉ sáng')
        self.assertEqual(rec_am.approval_state, 'approved')

        # Case 15: Afternoon late arrival for 13:30 after approved morning leave -> schedule_start='13:00', minutes=30!
        res_pm_late = self._submit_late(self.u_emp, self.MON, '13:30')
        self.assertTrue(res_pm_late['ok'], res_pm_late)
        rec_pm_late = self.env['tp.request'].browse(res_pm_late['id'])
        self.assertEqual(rec_pm_late.late_schedule_start, '13:00')
        self.assertEqual(rec_pm_late.late_minutes, 30)
        rec_pm_late.with_user(self.u_biz_mgr).action_approve_step(note='Duyệt đi muộn buổi chiều')

        # Seed afternoon punch at 13:40 -> actual late from 13:00 is 40p, excused 30p, unexcused 10p!
        self._seed_enti_day(self.emp_emp, self.MON, vao='13:40', ra='17:00', di_muon=0)
        mine = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        mon_row = next(r for r in mine['rows'] if r['date'] == self.MON.isoformat())
        self.assertEqual(mon_row['in'], '13:40')  # Raw ENTI timestamp preserved!
        self.assertEqual(mon_row['leave_unit'], 'half_morning')
        self.assertEqual(mon_row['late_actual'], 40)
        self.assertEqual(mon_row['late_excused'], 30)
        self.assertEqual(mon_row['late_unexcused'], 10)

        # Case 14d: Duplicate late arrival on same day blocked; rejected request does NOT block re-submission
        dup_late = self._submit_late(self.u_emp, self.MON, '13:45')
        self.assertFalse(dup_late['ok'])
        res_tue = self._submit_late(self.u_emp, self.TUE, '09:00')
        self.assertTrue(res_tue['ok'])
        rec_tue = self.env['tp.request'].browse(res_tue['id'])
        rec_tue.with_user(self.u_biz_mgr).action_reject('Lịch họp sáng quan trọng')
        res_tue_retry = self._submit_late(self.u_emp, self.TUE, '08:50')
        self.assertTrue(res_tue_retry['ok'], 'Rejected request must not block a fresh request on the same day')

    # ------------------------------------------------------------------ Cases 16, 17, 18, 19, 21
    def test_05_late_math_invalidation_enti_admin_delete_and_parity(self):
        """Cases 16, 17, 18, 19, 21: Late excused/excess math, no fake punch, invalidate, ENTI, clear_day & export parity."""
        # Seed normal ENTI coverage on MON & SAT so the full week MON..SAT has exact ENTI coverage
        self._seed_enti_day(self.emp_emp, self.MON, vao='08:25', ra='17:00', di_muon=0)
        self._seed_enti_day(self.emp_emp, self.SAT, vao='08:25', ra='17:00', di_muon=0)

        # Day 1 (TUE): Approved late 30p (09:00), actual punch 09:12 (42p late) -> excused=30, unexcused=12
        self._seed_enti_day(self.emp_emp, self.TUE, vao='09:12', ra='17:00', di_muon=42)
        r_tue = self._submit_late(self.u_emp, self.TUE, '09:00')
        self.assertTrue(r_tue['ok'])
        rec_tue = self.env['tp.request'].browse(r_tue['id'])
        rec_tue.with_user(self.u_sysadmin).action_approve_step(note='Duyệt 30p')

        # Day 2 (WED): Approved late 30p (09:00), actual punch 08:40 (10p late) -> excused=10, unexcused=0
        self._seed_enti_day(self.emp_emp, self.WED, vao='08:40', ra='17:00', di_muon=10)
        r_wed = self._submit_late(self.u_emp, self.WED, '09:00')
        self.assertTrue(r_wed['ok'])
        rec_wed = self.env['tp.request'].browse(r_wed['id'])
        rec_wed.with_user(self.u_sysadmin).action_approve_step(note='Duyệt 30p')

        # Day 3 (THU): Approved late 30p (09:00), ENTI synced empty punch (NO punch!) -> MUST NOT fabricate check-in! Stays absent!
        self._seed_enti_day(self.emp_emp, self.THU, vao='', ra='', di_muon=0)
        r_thu = self._submit_late(self.u_emp, self.THU, '09:00')
        self.assertTrue(r_thu['ok'])
        rec_thu = self.env['tp.request'].browse(r_thu['id'])
        rec_thu.with_user(self.u_sysadmin).action_approve_step(note='Duyệt 30p')

        # Day 4 (FRI): Approved full-day leave
        r_fri = self._submit_leave(self.u_emp, self.FRI, self.FRI)
        self.assertTrue(r_fri['ok'])
        rec_fri = self.env['tp.request'].browse(r_fri['id'])
        rec_fri.with_user(self.u_biz_mgr).action_approve_step(note='Duyệt nghỉ thứ 6')

        # Verify Case 16 & Case 21 parity across tp_mine, tp_sheet, tp_person, and Excel exports!
        mine = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        rows_by_date = {r['date']: r for r in mine['rows']}
        self.assertEqual(rows_by_date[self.TUE.isoformat()]['in'], '09:12')
        self.assertEqual(rows_by_date[self.TUE.isoformat()]['late_actual'], 42)
        self.assertEqual(rows_by_date[self.TUE.isoformat()]['late_excused'], 30)
        self.assertEqual(rows_by_date[self.TUE.isoformat()]['late_unexcused'], 12)
        self.assertEqual(rows_by_date[self.WED.isoformat()]['late_actual'], 10)
        self.assertEqual(rows_by_date[self.WED.isoformat()]['late_excused'], 10)
        self.assertEqual(rows_by_date[self.WED.isoformat()]['late_unexcused'], 0)
        self.assertEqual(rows_by_date[self.THU.isoformat()]['in'], '')
        self.assertEqual(rows_by_date[self.THU.isoformat()]['out'], '')
        self.assertIn(rows_by_date[self.THU.isoformat()]['state'], ('absent', 'no_punch', 'no_source'))
        self.assertNotIn(rows_by_date[self.THU.isoformat()]['state'], ('out_recorded', 'working', 'leave'))
        self.assertEqual(rows_by_date[self.FRI.isoformat()]['state'], 'leave')

        # Late summary in period: 2 actual late days = 52p total, 40p excused, 12p unexcused!
        self.assertEqual(mine['late']['state'], 'exact')
        self.assertEqual(mine['late']['minutes'], 52)
        self.assertEqual(mine['late']['excused_minutes'], 40)
        self.assertEqual(mine['late']['unexcused_minutes'], 12)
        self.assertTrue(mine['late']['has_excused'])

        # Same request ID appears in tp_mine.attendance_requests AND tp_request list/detail (single source of truth!)
        self.assertIn(rec_tue.id, [a['id'] for a in rows_by_date[self.TUE.isoformat()]['attendance_requests']])
        req_list = self._req(self.u_emp).tp_list_data('mine', {})
        self.assertIn(rec_tue.id, [r['id'] for r in req_list['rows']])

        # Sheet & Person parity + Excel export contains late breakdown note without errors
        sheet = self._att(self.u_hr).tp_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        emp_sheet_row = next(r for r in sheet['rows'] if r['id'] == self.emp_emp.id)
        self.assertEqual(emp_sheet_row['late']['minutes'], 52)
        self.assertEqual(emp_sheet_row['late']['excused_minutes'], 40)
        self.assertEqual(emp_sheet_row['late']['unexcused_minutes'], 12)

        person = self._att(self.u_hr).tp_person({
            'employee_id': self.emp_emp.id,
            'mode': 'range',
            'from': self.MON.isoformat(),
            'to': self.SUN.isoformat(),
        })
        self.assertEqual(person['late']['excused_minutes'], 40)
        self.assertEqual(person['late']['unexcused_minutes'], 12)

        exp = self._att(self.u_emp).tp_export_mine({'mode': 'week', 'date': self.MON.isoformat()})
        wb = load_workbook(BytesIO(base64.b64decode(exp['data'])), data_only=False)
        wb_text = '\n'.join(
            str(cell) for row in wb.active.iter_rows(values_only=True) for cell in row if cell
        )
        self.assertIn('cho phép 30 phút', wb_text)
        self.assertIn('thực tế 42 phút, vượt 12 phút', wb_text)
        wb.close()

        # Case 18: Subsequent ENTI update on FRI (punch during approved leave) flags conflict WITHOUT losing punch!
        self._seed_enti_day(self.emp_emp, self.FRI, vao='08:25', ra='17:05', di_muon=0)
        mine_conflict = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        fri_row = next(r for r in mine_conflict['rows'] if r['date'] == self.FRI.isoformat())
        self.assertEqual(fri_row['in'], '08:25')
        self.assertTrue(bool(fri_row['conflict_note']))

        # Case 17: System Admin invalidates approved late request -> excused minutes drop immediately!
        rec_tue.with_user(self.supreme).action_invalidate('Nhân viên báo hủy đơn do đổi lịch công tác')
        self.assertEqual(rec_tue.approval_state, 'invalidated')
        mine_after_inv = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        tue_after = next(r for r in mine_after_inv['rows'] if r['date'] == self.TUE.isoformat())
        self.assertFalse(tue_after['late_request'])
        self.assertFalse(tue_after['late_excused'])
        self.assertEqual(tue_after['late'], 42)
        self.assertEqual(mine_after_inv['late']['excused_minutes'], 10)
        self.assertEqual(mine_after_inv['late']['unexcused_minutes'], 42)

        # Case 19: System Admin direct delete (clear_day) coexists cleanly and leave does NOT resurrect deleted punch
        self._seed_enti_day(self.emp_emp, self.SAT, vao='08:30', ra='12:00', di_muon=0)
        self.env['tp.hr.attendance.correction'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        ).tp_admin_delete_day(self.emp_emp.id, self.SAT.isoformat(), 'Xóa công thử nghiệm Case 19')
        mine_del = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        sat_row = next(r for r in mine_del['rows'] if r['date'] == self.SAT.isoformat())
        self.assertTrue(sat_row['cleared'])
        self.assertEqual(sat_row['in'], '')

    # ------------------------------------------------------------------ Cases 20, 22, 24
    def test_06_locked_period_privacy_menu_visibility_and_other_types_unchanged(self):
        """Cases 20, 22, 24: Locked period protection, employee privacy & menu gating, zero change to other types."""
        # Case 20: Lock period covering NEXT_MON
        Period = self.env['tp.hr.attendance.period'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        )
        period = Period.create({
            'name': 'Kỳ công tuần 16/11 (Test)',
            'company_id': self.company.id,
            'date_from': self.NEXT_MON,
            'date_to': self.NEXT_MON + timedelta(days=5),
        })
        # Create a pending request BEFORE locking so we can also test locked-period approval guard
        r_pre = self._submit_leave(self.u_emp, self.NEXT_MON, self.NEXT_MON)
        self.assertTrue(r_pre['ok'])
        rec_pre = self.env['tp.request'].browse(r_pre['id'])

        # Lock the period
        period._tp_lock('Chốt kỳ test')
        self.assertEqual(period.state, 'locked')
        v_before = period.version

        # Employee CANNOT submit a new leave or late request inside the locked period
        r_locked = self._submit_late(self.u_emp, self.NEXT_MON + timedelta(days=1), '09:00')
        self.assertFalse(r_locked['ok'])
        self.assertTrue(any('đã chốt' in e['message'].lower() for e in r_locked['field_errors']))

        # Direct Manager (non-System-Admin) CANNOT approve pending request into locked period!
        with self.assertRaises(UserError):
            rec_pre.with_user(self.u_biz_mgr).action_approve_step(note='QL duyệt kỳ chốt')

        # System Admin MUST provide a reason; with reason -> approved, period STAYS locked, version bumped, log written!
        with self.assertRaises(UserError):
            rec_pre.with_user(self.supreme).action_approve_step(note='')
        rec_pre.with_user(self.supreme).action_approve_step(note='Bổ sung đơn kỳ đã chốt theo xác nhận lãnh đạo')
        self.assertEqual(rec_pre.approval_state, 'approved')
        period.invalidate_recordset()
        self.assertEqual(period.state, 'locked')
        self.assertEqual(period.version, v_before + 1)
        amend_log = self.env['tp.hr.attendance.log'].sudo().search([
            ('company_id', '=', self.company.id),
            ('action', '=', 'period_amend'),
            ('res_id', '=', period.id),
        ], limit=1)
        self.assertTrue(amend_log)

        # Case 22a: Privacy — peer employee cannot read u_emp's leave/late request or private reasons
        with self.assertRaises(AccessError):
            self._req(self.u_peer).tp_detail_data(rec_pre.id)
        peer_list = self._req(self.u_peer).tp_attendance_requests_data('mine')
        self.assertNotIn(rec_pre.id, [r['id'] for r in peer_list['rows']])

        # Case 22b: Company-wide mode blocked for non-System-Admin (including regular peer & Business Admin)
        with self.assertRaises(AccessError):
            self._req(self.u_peer).tp_attendance_requests_data('company')
        with self.assertRaises(AccessError):
            self._req(self.u_biz_other).tp_attendance_requests_data('company')
        comp_data = self._req(self.supreme).tp_attendance_requests_data('company')
        self.assertIn(rec_pre.id, [r['id'] for r in comp_data['rows']])

        # Case 22c: Concise notification body omits raw sensitive reason text
        r_priv = self._submit_leave(
            self.u_emp, self.MON, self.MON,
            description='SENSITIVE_MEDICAL_DIAGNOSIS_TOKEN_XYZ',
        )
        self.assertTrue(r_priv['ok'])
        rec_priv = self.env['tp.request'].browse(r_priv['id'])
        summary_msg = rec_priv._tp_concise_notification_summary('Chờ duyệt')
        self.assertNotIn('SENSITIVE_MEDICAL_DIAGNOSIS_TOKEN_XYZ', summary_msg)
        self.assertIn(rec_priv.code, summary_msg)

        # Case 22d (DEC-081): Unified sidebar entry 'Yêu cầu' (menu_att_requests_hub) visible to all,
        # while approval tab visibility is gated strictly by backend capability (can_approve).
        menu_hub = self.env.ref('tp_request.menu_att_requests_hub')
        peer_visible = self.env['ir.ui.menu'].with_user(self.u_peer).with_context(
            allowed_company_ids=[self.company.id],
        )._visible_menu_ids()
        self.assertIn(menu_hub.id, peer_visible)
        peer_counts = self._req(self.u_peer).tp_attendance_request_counts()
        self.assertFalse(peer_counts['can_see_to_approve'])
        mgr_visible = self.env['ir.ui.menu'].with_user(self.u_biz_mgr).with_context(
            allowed_company_ids=[self.company.id],
        )._visible_menu_ids()
        self.assertIn(menu_hub.id, mgr_visible)
        mgr_counts = self._req(self.u_biz_mgr).tp_attendance_request_counts()
        self.assertTrue(mgr_counts['can_see_to_approve'])

        # Case 24 (DEC-081): Non-attendance Request types (e.g., Expense Advance) keep exact legacy workflow untouched!
        self.assertNotIn('direct_manager_and_system_admins', self.type_expense.step_ids.mapped('approver_rule'))
        exp_prev = self._req(self.u_emp).tp_preview_route(self.type_expense.id)
        self.assertNotEqual(exp_prev['route'].get('mode'), 'direct_manager_and_system_admins')
        # Expense still has 2 steps (department_manager -> admin_group)
        self.assertEqual(len(exp_prev['steps']), 2)
        self.assertEqual(exp_prev['steps'][0]['approver_rule'], 'department_manager')


@tagged('post_install', '-at_install', 'tp_att_leave_late_ui')
class TestAttendanceLeaveLateHttp(HttpCase):
    def test_01_playwright_virtual_dept_and_attendance_leave_late_e2e(self):
        """Case 23: Live Chromium E2E (Desktop 1440x900 + Mobile 390x844) of Virtual Dept & Leave/Late ANY/OR workflow."""
        company = self.env.company
        Users = self.env['res.users'].with_context(no_reset_password=True)
        sys_pw = 'Synthetic-HrAtt-Sys-2026!'
        mgr_pw = 'Synthetic-HrAtt-Mgr-2026!'
        emp_pw = 'Synthetic-HrAtt-Emp-2026!'

        group_user = self.env.ref('base.group_user')
        group_sys = self.env.ref('base.group_system')
        group_hr_mgr = self.env.ref('hr.group_hr_manager')
        group_orig = self.env.ref('tp_admin_delegation.group_original_admin')
        group_sup = self.env.ref('tp_admin_delegation.group_supreme_admin')

        # Ensure standard reference hours 08:30-17:00 so +30p calculation for 09:00 is deterministic
        Param = self.env['ir.config_parameter'].sudo()
        setter = getattr(Param, 'set_str', None) or getattr(Param, 'set_param')
        setter('tp_hr_attendance.reference_hours', '08:30-17:00')

        sys_user = Users.create({
            'name': 'Synthetic UI SysAdmin HrAtt',
            'login': 'hratt.ui.sysadmin',
            'password': sys_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id, group_sys.id, group_hr_mgr.id, group_orig.id, group_sup.id])],
            'notification_type': 'inbox',
        })
        mgr_user = Users.create({
            'name': 'Synthetic Trưởng Phòng Ảo UI',
            'login': 'hratt.ui.mgr',
            'password': mgr_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })
        emp_user = Users.create({
            'name': 'Synthetic Nhân Viên Phòng Ảo UI',
            'login': 'hratt.ui.emp',
            'password': emp_pw,
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
            'group_ids': [Command.set([group_user.id])],
            'notification_type': 'inbox',
        })

        # Create synthetic Virtual Department with real manager & employee
        virt_dept = self.env['hr.department'].with_company(company).create({
            'name': 'Synthetic Phòng Ảo UI E2E',
            'company_id': company.id,
            'tp_department_kind': 'virtual',
        })

        self.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        used = {row[0] for row in self.env.cr.fetchall()}
        free_codes = [f'TP{n:03d}' for n in range(700, 999) if f'TP{n:03d}' not in used][:3]
        self.assertEqual(len(free_codes), 3)

        Emp = self.env['hr.employee'].with_company(company).with_context(_tp_roster_write=_ROSTER_WRITE)
        Emp.create({
            'name': sys_user.name,
            'tp_employee_code': free_codes[0],
            'company_id': company.id,
            'department_id': virt_dept.id,
            'user_id': sys_user.id,
        })
        mgr_emp = Emp.create({
            'name': mgr_user.name,
            'tp_employee_code': free_codes[1],
            'company_id': company.id,
            'department_id': virt_dept.id,
            'user_id': mgr_user.id,
        })
        virt_dept.write({'manager_id': mgr_emp.id})
        emp_emp = Emp.create({
            'name': emp_user.name,
            'tp_employee_code': free_codes[2],
            'company_id': company.id,
            'department_id': virt_dept.id,
            'parent_id': mgr_emp.id,
            'user_id': emp_user.id,
        })

        # Pick next two guaranteed non-Sunday working dates from tomorrow onward
        today = fields.Date.context_today(self.env.user.with_context(tz=DEFAULT_TZ))
        work_days = []
        cursor = today + timedelta(days=1)
        while len(work_days) < 2:
            if cursor.weekday() != 6:  # Monday..Saturday
                work_days.append(cursor)
            cursor += timedelta(days=1)
        leave_date, late_date = work_days[0], work_days[1]

        self.authenticate(sys_user.login, sys_pw, session_extra={'context': {'lang': 'vi_VN'}})
        admin_sid = self.session.sid

        root = Path(__file__).resolve().parents[3]
        while not (root / 'scripts/tests/test_hr_virtual_and_att_leave_late.cjs').is_file():
            if root == root.parent:
                self.fail('Cannot locate scripts/tests/test_hr_virtual_and_att_leave_late.cjs')
            root = root.parent
        output = root / '.local/hr-virtual-att-001/browser'
        output.mkdir(parents=True, exist_ok=True)
        fixture_path = output / 'fixture-private.json'
        leave_reason = 'Playwright UI nghỉ phép 1 ngày tại phòng ảo'
        late_reason = 'Playwright UI xin đi muộn 30 phút buổi sáng'

        with self.allow_requests():
            admin_cookies = [
                {'name': 'session_id', 'value': admin_sid, 'url': self.base_url(), 'httpOnly': True},
                {'name': 'test_request_key', 'value': self.http_request_key, 'url': self.base_url()},
            ]
            fixture_path.write_text(json.dumps({
                'base': self.base_url(),
                'output': str(output),
                'testRequestKey': self.http_request_key,
                'adminCookies': admin_cookies,
                'sysLogin': sys_user.login,
                'sysPassword': sys_pw,
                'virtualDeptName': virt_dept.name,
                'mgrLogin': mgr_user.login,
                'mgrPassword': mgr_pw,
                'mgrName': mgr_user.name,
                'empLogin': emp_user.login,
                'empPassword': emp_pw,
                'empName': emp_user.name,
                'leaveDate': leave_date.isoformat(),
                'lateDate': late_date.isoformat(),
                'leaveReason': leave_reason,
                'lateReason': late_reason,
            }), encoding='utf-8')
            try:
                result = subprocess.run(
                    ['node', str(root / 'scripts/tests/test_hr_virtual_and_att_leave_late.cjs')],
                    env={**os.environ, 'TP_HR_ATT_FIXTURE': str(fixture_path)},
                    capture_output=True, text=True, timeout=300, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                fixture_path.unlink(missing_ok=True)

        # Verify backend DB state created & decided through real Chromium browser!
        leave_rec = self.env['tp.request'].sudo().search([
            ('requester_employee_id', '=', emp_emp.id),
            ('handler_kind', '=', 'leave_request'),
            ('leave_date_from', '=', leave_date),
        ], limit=1)
        late_rec = self.env['tp.request'].sudo().search([
            ('requester_employee_id', '=', emp_emp.id),
            ('handler_kind', '=', 'late_arrival'),
            ('late_date', '=', late_date),
        ], limit=1)
        self.assertTrue(leave_rec, 'Leave request submitted from browser not found in DB')
        self.assertTrue(late_rec, 'Late request submitted from browser not found in DB')
        self.assertEqual(leave_rec.approval_state, 'approved')
        self.assertEqual(leave_rec.department_id, virt_dept)
        self.assertEqual(len(leave_rec.step_ids), 1)
        self.assertEqual(leave_rec.step_ids.decided_by_id, mgr_user)
        self.assertEqual(late_rec.approval_state, 'approved')
        self.assertEqual(late_rec.late_minutes, 30)
        self.assertEqual(len(late_rec.step_ids), 1)
        self.assertEqual(late_rec.step_ids.decided_by_id, sys_user)
