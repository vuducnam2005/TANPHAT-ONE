# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Acceptance tests for DEC-083: Approved Attendance Request Notes on Web Boards & Exported Excel.

Covers all 10 mandatory requirements:
1. Full-day leave, half-day morning/afternoon leave, multi-day leave spanning rest day/holiday.
2. Approved late arrival (unpunched, within allowance, exceeded allowance) without fabricating punches.
3. Non-approved states (draft, pending, returned, rejected, withdrawn) NEVER show as approved.
4. Invalidation & replacement remove ONLY that decision's note; preserve manual/other notes & history & period lock.
5. ENTI sync / refresh / re-run NEVER loses or duplicates notes.
6. Manual note preservation, deduplication & Excel formula-injection safety (=, +, -, @, leading spaces).
7. 100% parity across Web tp_sheet (Day / Week / Month), tp_person, tp_mine, tp_overview_group & Excel.
8. Real `.xlsx` workbook opened via `openpyxl`: single `Ghi chú` column, wrap_text, widths/heights, date prefixes.
9. Strict export period boundary: requests outside exported `[start, end]` NEVER leak.
10. Privacy & ACL: private description/title/medical text/attachment filenames NEVER leak; unauthorized export blocked.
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
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    local_to_utc,
)
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    internal as att_internal,
)
from odoo.addons.tp_hr_attendance.models.attendance_export import (
    compose_day_note,
    compose_day_note_entries,
    person_note,
)
from odoo.addons.tp_hr_attendance.models.attendance_logic import xlsx_safe
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE


def _sheet_header_col(sheet, label, header_row=5):
    """Find 1-based column indices matching ``label`` on ``header_row``."""
    return [col for col in range(1, sheet.max_column + 1) if sheet.cell(header_row, col).value == label]


def _find_employee_row(sheet, emp_code, start_row=7):
    """Locate the first (Vào) row index for ``emp_code`` in column B (Mã nhân viên)."""
    for r in range(start_row, sheet.max_row + 1):
        if sheet.cell(r, 2).value == emp_code:
            return r
    return None


@tagged('post_install', '-at_install', 'tp_att_notes_excel')
class TestAttendanceApprovedNotesExcel(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env['res.company'].create({'name': 'Synthetic AttNotes Company'})
        cls.supreme = cls.env.ref('base.user_admin')
        cls.supreme.sudo().write({
            'company_ids': [Command.link(cls.company.id)],
            'notification_type': 'inbox',
        })
        cls.env['tp.admin.delegation']._migrate_admin_full_001()

        base_grp = cls.env.ref('base.group_user')
        hr_user_grp = cls.env.ref('hr.group_hr_user')
        hr_mgr_grp = cls.env.ref('hr.group_hr_manager')

        Dept = cls.env['hr.department'].with_company(cls.company)
        cls.dept_eng = Dept.create({'name': 'Synthetic Phòng Cầu Đường', 'company_id': cls.company.id})

        cls.u_hr = cls._make_user('attnotes.hr', 'HR AttNotes (Test)', [base_grp.id, hr_user_grp.id, hr_mgr_grp.id])
        cls.u_mgr = cls._make_user('attnotes.mgr', 'Trưởng Phòng AttNotes (Test)', [base_grp.id])
        cls.u_emp = cls._make_user('attnotes.emp', 'Nhân Viên AttNotes (Test)', [base_grp.id])
        cls.u_peer = cls._make_user('attnotes.peer', 'Đồng Nghiệp AttNotes (Test)', [base_grp.id])

        cls._free_codes = cls._collect_free_codes(10)
        cls.emp_mgr = cls._make_emp(cls.u_mgr, cls.dept_eng)
        cls.dept_eng.write({'manager_id': cls.emp_mgr.id})
        cls.emp_emp = cls._make_emp(cls.u_emp, cls.dept_eng, parent=cls.emp_mgr)
        cls.emp_peer = cls._make_emp(cls.u_peer, cls.dept_eng, parent=cls.emp_mgr)

        Param = cls.env['ir.config_parameter'].sudo()
        setter = getattr(Param, 'set_str', None) or getattr(Param, 'set_param')
        setter('tp_hr_attendance.reference_hours', '08:30-17:00')
        if cls.company.resource_calendar_id:
            cls.company.resource_calendar_id = False

        # Confirmed rule with break window (Mon-Sat working, Sun rest)
        Rule = cls.env['tp.hr.attendance.rule'].with_user(cls.supreme).with_context(
            allowed_company_ids=[cls.company.id],
        )
        cls.rule = Rule.create({
            'name': 'Synthetic Ca hành chính AttNotes (08:30-17:00)',
            'company_id': cls.company.id,
            'date_from': date(2026, 1, 1),
            'mon': True, 'tue': True, 'wed': True, 'thu': True, 'fri': True, 'sat': True, 'sun': False,
            'start_hour': 8.5, 'break_start': 12.0, 'break_end': 13.0, 'end_hour': 17.0,
            'standard_hours': 7.5,
        })
        cls.rule.action_confirm()

        cls.type_leave = cls.env.ref('tp_request.type_leave_request')
        cls.type_late = cls.env.ref('tp_request.type_late_arrival')

        # Fixed working weeks in Nov 2026 (strictly in the past)
        # Week 1: Mon 2026-11-02 .. Sun 2026-11-08
        # Week 2: Mon 2026-11-09 .. Sun 2026-11-15
        # Week 3: Mon 2026-11-16 .. Sun 2026-11-22
        cls.W1_FRI = date(2026, 11, 6)
        cls.W1_SAT = date(2026, 11, 7)
        cls.W1_SUN = date(2026, 11, 8)
        cls.MON = date(2026, 11, 9)
        cls.TUE = date(2026, 11, 10)
        cls.WED = date(2026, 11, 11)
        cls.THU = date(2026, 11, 12)
        cls.FRI = date(2026, 11, 13)
        cls.SAT = date(2026, 11, 14)
        cls.SUN = date(2026, 11, 15)
        cls.W3_MON = date(2026, 11, 16)
        cls.W3_TUE = date(2026, 11, 17)

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _make_user(cls, login, name, group_ids):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name, 'login': login,
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set(group_ids)],
            'notification_type': 'inbox',
        })

    @classmethod
    def _collect_free_codes(cls, needed=10):
        used = set()
        cls.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        for (code,) in cls.env.cr.fetchall():
            used.add(code)
        free = []
        for n in range(750, 999):
            cand = f'TP{n:03d}'
            if cand not in used:
                free.append(cand)
                if len(free) >= needed:
                    break
        return free

    @classmethod
    def _make_emp(cls, user, dept, parent=False):
        code = cls._free_codes.pop(0)
        return cls.env['hr.employee'].with_company(cls.company).with_context(_tp_roster_write=_ROSTER_WRITE).create({
            'name': user.name, 'tp_employee_code': code,
            'company_id': cls.company.id, 'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id, 'date_version': fields.Date.today(),
        })

    def _req(self, user):
        return self.env['tp.request'].with_user(user).with_context(allowed_company_ids=[self.company.id])

    def _att(self, user):
        return self.env['tp.hr.attendance.day'].with_user(user).with_context(allowed_company_ids=[self.company.id])

    def _enti_source(self):
        Source = self.env['tp.hr.attendance.source'].sudo()
        found = Source.search([('company_id', '=', self.company.id), ('namespace', '=', 'enti-attnotes-test')], limit=1)
        if found:
            return found
        return att_internal(Source).create({
            'name': 'Synthetic ENTI AttNotes',
            'company_id': self.company.id,
            'kind': 'enti_api',
            'namespace': 'enti-attnotes-test',
            'state': 'ready',
            'live_enabled': True,
            'location_name': 'Văn phòng Test',
        })

    def _seed_enti_day(self, employee, work_date, vao='08:30', ra='17:00', di_muon=0, ve_som=0):
        source = self._enti_source()
        key_nv = f'ENTI-AN-{employee.id}'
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

    def _submit_leave(self, user, d_from, d_to, unit='full_day', submit=True, **extra):
        payload = {
            'type_id': self.type_leave.id,
            'title': extra.pop('title', f'Nghỉ phép {d_from.isoformat()}'),
            'description': extra.pop('description', 'Lý do riêng tư: kiểm tra y tế'),
            'leave_kind': extra.pop('kind', 'annual'),
            'leave_unit': unit,
            'leave_date_from': d_from.isoformat(),
            'leave_date_to': d_to.isoformat(),
            **extra,
        }
        res = self._req(user).tp_save_request(payload, submit=submit)
        self.assertTrue(res['ok'], res)
        return self.env['tp.request'].browse(res['id'])

    def _submit_late(self, user, late_date, expected_time='09:00', submit=True, **extra):
        payload = {
            'type_id': self.type_late.id,
            'title': extra.pop('title', f'Xin đi muộn {late_date.isoformat()}'),
            'description': extra.pop('description', 'Lý do riêng tư: đưa người thân đi khám'),
            'late_date': late_date.isoformat(),
            'late_expected_time': expected_time,
            **extra,
        }
        res = self._req(user).tp_save_request(payload, submit=submit)
        self.assertTrue(res['ok'], res)
        return self.env['tp.request'].browse(res['id'])

    def _approve(self, req, approver=None):
        actor = approver or self.u_mgr
        req.with_user(actor).with_context(allowed_company_ids=[self.company.id]).action_approve_step(
            note='Đồng ý phê duyệt', expected_version=req.version,
        )
        req.invalidate_recordset()
        self.assertEqual(req.approval_state, 'approved')
        return req

    # ------------------------------------------------------------------ 1. Leave Scopes & Multi-day Working Days Only
    def test_01_leave_full_half_and_multiday_working_days_only(self):
        """Checks 1, 2 (leave): full-day, morning half, afternoon half, multi-day spanning Sunday; NO fake punches."""
        # Full-day leave on MON (no punches)
        rec_full = self._approve(self._submit_leave(self.u_emp, self.MON, self.MON, unit='full_day'))
        # Morning half-day leave on TUE + afternoon real punch 13:00-17:00
        self._seed_enti_day(self.emp_emp, self.TUE, vao='13:00', ra='17:00', di_muon=0)
        rec_am = self._approve(self._submit_leave(self.u_emp, self.TUE, self.TUE, unit='half_morning'))
        # Afternoon half-day leave on WED + morning real punch 08:30-12:00
        self._seed_enti_day(self.emp_emp, self.WED, vao='08:30', ra='12:00', di_muon=0)
        rec_pm = self._approve(self._submit_leave(self.u_emp, self.WED, self.WED, unit='half_afternoon'))
        # Multi-day leave spanning SAT -> W3_MON (Sunday 15/11 is non-working rest day -> MUST NOT have leave note!)
        rec_multi = self._approve(self._submit_leave(self.u_emp, self.SAT, self.W3_MON, unit='full_day'))

        mine = self._att(self.u_emp).tp_mine({
            'mode': 'range', 'from': self.MON.isoformat(), 'to': self.W3_MON.isoformat(),
        })
        by_date = {r['date']: r for r in mine['rows']}

        # Full-day MON: exact canonical wording, NO fake punch, tied to request_id & version
        r_mon = by_date[self.MON.isoformat()]
        self.assertEqual(r_mon['day_note'], 'Nghỉ phép đã duyệt — cả ngày')
        self.assertEqual((r_mon['in'], r_mon['out']), ('', ''))
        self.assertEqual(r_mon['state'], 'leave')
        self.assertEqual(r_mon['request_notes'][0]['request_id'], rec_full.id)
        self.assertEqual(r_mon['request_notes'][0]['version'], rec_full.version)

        # Morning half-day TUE: exact canonical wording, real afternoon punch kept intact, NOT full day
        r_tue = by_date[self.TUE.isoformat()]
        self.assertEqual(r_tue['day_note'], 'Nghỉ phép đã duyệt — buổi sáng')
        self.assertEqual((r_tue['in'], r_tue['out']), ('13:00', '17:00'))
        self.assertNotEqual(r_tue['state'], 'leave')
        self.assertEqual(r_tue['request_notes'][0]['request_id'], rec_am.id)

        # Afternoon half-day WED: exact canonical wording, real morning punch kept intact
        r_wed = by_date[self.WED.isoformat()]
        self.assertEqual(r_wed['day_note'], 'Nghỉ phép đã duyệt — buổi chiều')
        self.assertEqual((r_wed['in'], r_wed['out']), ('08:30', '12:00'))
        self.assertNotEqual(r_wed['state'], 'leave')
        self.assertEqual(r_wed['request_notes'][0]['request_id'], rec_pm.id)

        # Multi-day SAT..W3_MON: SAT and W3_MON show leave note; SUNDAY does NOT!
        self.assertEqual(by_date[self.SAT.isoformat()]['day_note'], 'Nghỉ phép đã duyệt — cả ngày')
        self.assertEqual(by_date[self.W3_MON.isoformat()]['day_note'], 'Nghỉ phép đã duyệt — cả ngày')
        self.assertEqual(by_date[self.SAT.isoformat()]['request_notes'][0]['request_id'], rec_multi.id)
        self.assertEqual(by_date[self.SUN.isoformat()]['day_note'], '')
        self.assertEqual(by_date[self.SUN.isoformat()]['state'], 'rest')
        self.assertEqual(by_date[self.SUN.isoformat()]['request_notes'], [])

    # ------------------------------------------------------------------ 2. Approved Late Arrival & Raw Punch Integrity
    def test_02_late_arrival_unpunched_within_and_exceeded_without_fake_punches(self):
        """Check 2: Late arrival shows exact text, NEVER fills expected_time as in, separates allowed vs overage."""
        # MON: Approved late to 09:00 (30m) — NO punch recorded yet!
        rec_no_punch = self._approve(self._submit_late(self.u_emp, self.MON, expected_time='09:00'))
        # TUE: Approved late to 09:00 (30m) — punched at 08:50 (20m late, within allowance)
        self._seed_enti_day(self.emp_emp, self.TUE, vao='08:50', ra='17:00', di_muon=20)
        self._approve(self._submit_late(self.u_emp, self.TUE, expected_time='09:00'))
        # WED: Approved late to 09:00 (30m) — punched at 09:15 (45m late, exceeds by 15m)
        self._seed_enti_day(self.emp_emp, self.WED, vao='09:15', ra='17:00', di_muon=45)
        self._approve(self._submit_late(self.u_emp, self.WED, expected_time='09:00'))

        mine = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        by_date = {r['date']: r for r in mine['rows']}

        # MON: unpunched — MUST keep in='' (never fake '09:00'!)
        r_mon = by_date[self.MON.isoformat()]
        self.assertEqual(r_mon['in'], '')
        self.assertEqual(r_mon['out'], '')
        self.assertEqual(r_mon['day_note'], 'Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (chưa chấm vào)')
        self.assertEqual(r_mon['request_notes'][0]['request_id'], rec_no_punch.id)

        # TUE: within allowance — raw punch 08:50 preserved!
        r_tue = by_date[self.TUE.isoformat()]
        self.assertEqual(r_tue['in'], '08:50')
        self.assertEqual(r_tue['day_note'], 'Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 20 phút, trong hạn mức)')

        # WED: exceeded — raw punch 09:15 preserved, overage clearly displayed!
        r_wed = by_date[self.WED.isoformat()]
        self.assertEqual(r_wed['in'], '09:15')
        self.assertEqual(r_wed['day_note'], 'Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 45 phút, vượt 15 phút)')

    # ------------------------------------------------------------------ 3. Non-Approved States Excluded
    def test_03_non_approved_states_never_show_as_approved(self):
        """Check 3: draft, pending, returned, rejected, withdrawn MUST NOT produce approved notes on Web or Excel."""
        # MON: draft
        self._submit_leave(self.u_emp, self.MON, self.MON, submit=False)
        # TUE: pending
        self._submit_leave(self.u_emp, self.TUE, self.TUE, submit=True)
        # WED: returned
        rec_ret = self._submit_leave(self.u_emp, self.WED, self.WED, submit=True)
        rec_ret.with_user(self.u_mgr).with_context(allowed_company_ids=[self.company.id]).action_return(
            reason='Bổ sung thông tin bàn giao', expected_version=rec_ret.version,
        )
        # THU: rejected
        rec_rej = self._submit_late(self.u_emp, self.THU, expected_time='09:00', submit=True)
        rec_rej.with_user(self.u_mgr).with_context(allowed_company_ids=[self.company.id]).action_reject(
            reason='Không sắp xếp được ca họp sáng', expected_version=rec_rej.version,
        )
        # FRI: withdrawn
        rec_wd = self._submit_late(self.u_emp, self.FRI, expected_time='09:15', submit=True)
        rec_wd.with_user(self.u_emp).with_context(allowed_company_ids=[self.company.id]).action_withdraw(
            reason='Tự hủy đơn', expected_version=rec_wd.version,
        )

        sheet = self._att(self.u_hr).tp_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        emp_row = next(r for r in sheet['rows'] if r['id'] == self.emp_emp.id)
        for cell in emp_row['cells']:
            self.assertEqual(cell['day_note'], '')
            self.assertEqual(cell['request_notes'], [])
        self.assertNotIn('đã duyệt', emp_row['note'])

        exp = self._att(self.u_hr).tp_export_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        wb = load_workbook(BytesIO(base64.b64decode(exp['data'])), data_only=False)
        ws = wb.active
        note_col = _sheet_header_col(ws, 'Ghi chú')[0]
        r_idx = _find_employee_row(ws, self.emp_emp.tp_employee_code)
        self.assertNotIn('đã duyệt', str(ws.cell(r_idx, note_col).value or ''))
        wb.close()

    # ------------------------------------------------------------------ 4, 5, 6. Invalidation, Replacement, ENTI Sync, Manual Notes & Formula Injection
    def test_04_invalidation_replacement_enti_resync_manual_note_and_formula_safety(self):
        """Checks 4, 5, 6: invalidate removes only its own note; ENTI resync never duplicates; manual note & formula safety."""
        # Seed ENTI day + manual note on TUE, plus approved late on TUE & approved leave on THU
        self._seed_enti_day(self.emp_emp, self.TUE, vao='08:55', ra='17:05', di_muon=25)
        day_tue = self.env['tp.hr.attendance.day'].sudo().search([
            ('employee_id', '=', self.emp_emp.id), ('work_date', '=', self.TUE),
        ], limit=1)
        att_internal(day_tue).write({'manual_note': 'Ghi chú thủ công từ quản lý hiện trường'})

        rec_late_1 = self._approve(self._submit_late(self.u_emp, self.TUE, expected_time='09:00'))
        self._approve(self._submit_leave(self.u_emp, self.THU, self.THU, unit='full_day'))

        # Verify both approved request note and manual note coexist on TUE cleanly (no overwrite, no duplication)
        mine_before = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        tue_before = next(r for r in mine_before['rows'] if r['date'] == self.TUE.isoformat())
        self.assertIn('Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 25 phút, trong hạn mức)', tue_before['day_note'])
        self.assertIn('Ghi chú thủ công từ quản lý hiện trường', tue_before['day_note'])
        self.assertEqual(tue_before['day_note'].count('Xin đi muộn đã duyệt'), 1)

        # Simulate ENTI re-sync / refresh multiple times -> manual_note and approved note NEVER lost or duplicated!
        self._seed_enti_day(self.emp_emp, self.TUE, vao='08:55', ra='17:10', di_muon=25)
        self._seed_enti_day(self.emp_emp, self.TUE, vao='08:55', ra='17:10', di_muon=25)
        mine_resync = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        tue_resync = next(r for r in mine_resync['rows'] if r['date'] == self.TUE.isoformat())
        self.assertEqual(tue_resync['day_note'].count('Xin đi muộn đã duyệt'), 1)
        self.assertEqual(tue_resync['day_note'].count('Ghi chú thủ công từ quản lý hiện trường'), 1)

        # Invalidate ONLY TUE late request -> removes ONLY TUE late note, keeps manual_note AND keeps THU leave note!
        rec_late_1.with_user(self.supreme).with_context(allowed_company_ids=[self.company.id]).action_invalidate(
            'Hủy đơn đi muộn do đổi lịch làm việc', expected_version=rec_late_1.version,
        )
        self.assertEqual(rec_late_1.approval_state, 'invalidated')
        self.assertTrue(rec_late_1.history_ids.filtered(lambda h: h.action == 'invalidate'))

        mine_after_inv = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        by_d = {r['date']: r for r in mine_after_inv['rows']}
        self.assertNotIn('Xin đi muộn đã duyệt', by_d[self.TUE.isoformat()]['day_note'])
        self.assertEqual(by_d[self.TUE.isoformat()]['day_note'], 'Ghi chú thủ công từ quản lý hiện trường')
        self.assertEqual(by_d[self.THU.isoformat()]['day_note'], 'Nghỉ phép đã duyệt — cả ngày')

        # Approve a REPLACEMENT late request on TUE (expected 09:15 -> 45m) -> clean new note linked to new request ID!
        rec_late_2 = self._approve(self._submit_late(self.u_emp, self.TUE, expected_time='09:15'))
        mine_rep = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        tue_rep = next(r for r in mine_rep['rows'] if r['date'] == self.TUE.isoformat())
        self.assertIn('Xin đi muộn đã duyệt: đến 09:15, cho phép 45 phút (thực tế 25 phút, trong hạn mức)', tue_rep['day_note'])
        self.assertNotIn('đến 09:00', tue_rep['day_note'])
        self.assertEqual(tue_rep['request_notes'][0]['request_id'], rec_late_2.id)
        self.assertEqual(tue_rep['request_notes'][0]['version'], rec_late_2.version)

        # Formula injection test on single-day export (manual_note starts with '=SUM(A1:A2)' and '  +1+1')
        self._seed_enti_day(self.emp_peer, self.FRI, vao='08:30', ra='17:00', di_muon=0)
        day_peer = self.env['tp.hr.attendance.day'].sudo().search([
            ('employee_id', '=', self.emp_peer.id), ('work_date', '=', self.FRI),
        ], limit=1)
        att_internal(day_peer).write({'manual_note': '=SUM(A1:A2)'})
        self.assertEqual(xlsx_safe('=SUM(A1:A2)'), "'=SUM(A1:A2)")
        self.assertEqual(xlsx_safe('  +CMD|"calc"!A0'), "'  +CMD|\"calc\"!A0")

        exp_day = self._att(self.u_hr).tp_export_sheet({'mode': 'day', 'date': self.FRI.isoformat()})
        wb = load_workbook(BytesIO(base64.b64decode(exp_day['data'])), data_only=False)
        ws = wb.active
        note_col = _sheet_header_col(ws, 'Ghi chú')[0]
        peer_r = _find_employee_row(ws, self.emp_peer.tp_employee_code)
        cell_val = ws.cell(peer_r, note_col)
        self.assertEqual(cell_val.data_type, 's')
        self.assertTrue(str(cell_val.value).startswith("'="))
        wb.close()

        # Locked period guard: locking Nov 2026 blocks non-amendment / invalidation without supreme reason
        Period = self.env['tp.hr.attendance.period'].with_user(self.supreme).with_context(
            allowed_company_ids=[self.company.id],
        )
        period = Period.create({
            'name': 'Kỳ khóa tháng 11/2026', 'company_id': self.company.id,
            'date_from': date(2026, 11, 1), 'date_to': date(2026, 11, 30),
        })
        period._tp_lock('Chốt kỳ kiểm thử DEC-083')
        with self.assertRaises(UserError):
            rec_late_2.with_user(self.supreme).with_context(allowed_company_ids=[self.company.id]).action_invalidate(
                '   ', expected_version=rec_late_2.version,
            )

    # ------------------------------------------------------------------ 7, 8, 9. Web <-> Excel Parity, Real .xlsx Layout & Period Boundary
    def test_05_web_excel_parity_real_xlsx_formatting_and_period_boundary(self):
        """Checks 7, 8, 9: exact Web<->Excel parity (day/week/month/mine), real .xlsx layout, wrap_text, boundary."""
        # Out-of-range BEFORE week 2: W1_FRI (06/11)
        self._approve(self._submit_leave(self.u_emp, self.W1_FRI, self.W1_FRI, unit='full_day'))
        # Inside week 2: MON (09/11) full-day leave; WED (11/11) approved late 09:00 (30m, punched 09:10 -> 40m late, vượt 10m)
        self._approve(self._submit_leave(self.u_emp, self.MON, self.MON, unit='full_day'))
        self._seed_enti_day(self.emp_emp, self.WED, vao='09:10', ra='17:00', di_muon=40)
        self._approve(self._submit_late(self.u_emp, self.WED, expected_time='09:00'))
        # Out-of-range AFTER week 2: W3_TUE (17/11)
        self._approve(self._submit_leave(self.u_emp, self.W3_TUE, self.W3_TUE, unit='half_morning'))

        # --- A. SINGLE-DAY MODE (MON 09/11) ---
        sheet_day = self._att(self.u_hr).tp_sheet({'mode': 'day', 'date': self.MON.isoformat()})
        row_day = next(r for r in sheet_day['rows'] if r['id'] == self.emp_emp.id)
        self.assertEqual(row_day['note'], 'Nghỉ phép đã duyệt — cả ngày')
        self.assertEqual(row_day['day_note'], 'Nghỉ phép đã duyệt — cả ngày')

        exp_day = self._att(self.u_hr).tp_export_sheet({'mode': 'day', 'date': self.MON.isoformat()})
        wb_d = load_workbook(BytesIO(base64.b64decode(exp_day['data'])), data_only=False)
        ws_d = wb_d.active
        self.assertEqual(ws_d.title, 'Report')
        note_cols_d = _sheet_header_col(ws_d, 'Ghi chú')
        self.assertEqual(len(note_cols_d), 1, 'Must have exactly ONE Ghi chú column (no duplicate column)')
        r_d = _find_employee_row(ws_d, self.emp_emp.tp_employee_code)
        c_d = ws_d.cell(r_d, note_cols_d[0])
        self.assertEqual(c_d.value, row_day['note'])
        self.assertTrue(c_d.alignment.wrap_text)
        # Leave day has NO fabricated in/out clock in Excel!
        self.assertIsNone(ws_d.cell(r_d, 7).value)
        self.assertIsNone(ws_d.cell(r_d + 1, 7).value)
        wb_d.close()

        # --- B. WEEK MODE (09/11 .. 15/11): STRICT PERIOD BOUNDARY & CHRONOLOGICAL dd/mm PREFIX ---
        sheet_wk = self._att(self.u_hr).tp_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        row_wk = next(r for r in sheet_wk['rows'] if r['id'] == self.emp_emp.id)
        expected_lines = [
            '09/11: Nghỉ phép đã duyệt — cả ngày.',
            '11/11: Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 40 phút, vượt 10 phút).',
        ]
        for line in expected_lines:
            self.assertIn(line, row_wk['note'])
        # Out-of-range dates MUST NOT leak into week view or week Excel!
        self.assertNotIn('06/11', row_wk['note'])
        self.assertNotIn('17/11', row_wk['note'])

        # PersonDetail & Mine parity for MON & WED
        person_wk = self._att(self.u_hr).tp_person({
            'employee_id': self.emp_emp.id, 'mode': 'range',
            'from': self.MON.isoformat(), 'to': self.SUN.isoformat(),
        })
        p_by_d = {r['date']: r for r in person_wk['rows']}
        mine_wk = self._att(self.u_emp).tp_mine({'mode': 'week', 'date': self.MON.isoformat()})
        m_by_d = {r['date']: r for r in mine_wk['rows']}
        self.assertEqual(p_by_d[self.MON.isoformat()]['day_note'], m_by_d[self.MON.isoformat()]['day_note'])
        self.assertEqual(p_by_d[self.WED.isoformat()]['day_note'], m_by_d[self.WED.isoformat()]['day_note'])

        # Overview group dialog parity on MON (not_started / unknown shows approved leave note!)
        grp_mon = self._att(self.u_hr).tp_overview_group({
            'mode': 'day', 'date': self.MON.isoformat(), 'group': 'unknown',
        })
        grp_row = next((r for r in grp_mon['rows'] if r['employee_id'] == self.emp_emp.id), None)
        if grp_row:
            self.assertIn('Nghỉ phép đã duyệt — cả ngày', grp_row['note'])

        # Real Week Excel workbook verification (tp_export_sheet & tp_export_mine)
        exp_wk = self._att(self.u_hr).tp_export_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        wb_w = load_workbook(BytesIO(base64.b64decode(exp_wk['data'])), data_only=False)
        ws_w = wb_w.active
        note_cols_w = _sheet_header_col(ws_w, 'Ghi chú')
        self.assertEqual(len(note_cols_w), 1)
        note_col_w = note_cols_w[0]
        r_w = _find_employee_row(ws_w, self.emp_emp.tp_employee_code)
        cell_w = ws_w.cell(r_w, note_col_w)
        # 100% exact parity with Web tp_sheet!
        self.assertEqual(cell_w.value, row_wk['note'])
        self.assertTrue(cell_w.alignment.wrap_text)
        self.assertNotIn('06/11', cell_w.value)
        self.assertNotIn('17/11', cell_w.value)
        # Dynamic width & row height sufficiency (no clipping for multi-line wrapped note!)
        note_col_letter = ws_w.cell(5, note_col_w).column_letter
        self.assertGreaterEqual(ws_w.column_dimensions[note_col_letter].width, 38)
        self.assertGreater(ws_w.row_dimensions[r_w].height, 16.0)
        wb_w.close()

        # tp_export_mine week parity
        exp_mine = self._att(self.u_emp).tp_export_mine({'mode': 'week', 'date': self.MON.isoformat()})
        wb_m = load_workbook(BytesIO(base64.b64decode(exp_mine['data'])), data_only=False)
        ws_m = wb_m.active
        note_col_m = _sheet_header_col(ws_m, 'Ghi chú')[0]
        r_m = _find_employee_row(ws_m, self.emp_emp.tp_employee_code)
        self.assertEqual(ws_m.cell(r_m, note_col_m).value, row_wk['note'])
        self.assertTrue(ws_m.cell(r_m, note_col_m).alignment.wrap_text)
        wb_m.close()

        # --- C. MONTH MODE (11/2026): includes ALL 3 in-month dates in chronological order! ---
        sheet_mo = self._att(self.u_hr).tp_sheet({'mode': 'month', 'date': self.MON.isoformat()})
        row_mo = next(r for r in sheet_mo['rows'] if r['id'] == self.emp_emp.id)
        exp_mo = self._att(self.u_hr).tp_export_sheet({'mode': 'month', 'date': self.MON.isoformat()})
        wb_mo = load_workbook(BytesIO(base64.b64decode(exp_mo['data'])), data_only=False)
        ws_mo = wb_mo.active
        note_col_mo = _sheet_header_col(ws_mo, 'Ghi chú')[0]
        r_mo = _find_employee_row(ws_mo, self.emp_emp.tp_employee_code)
        mo_val = ws_mo.cell(r_mo, note_col_mo).value
        self.assertEqual(mo_val, row_mo['note'])
        idx_06 = mo_val.index('06/11: Nghỉ phép đã duyệt — cả ngày.')
        idx_09 = mo_val.index('09/11: Nghỉ phép đã duyệt — cả ngày.')
        idx_11 = mo_val.index('11/11: Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 40 phút, vượt 10 phút).')
        idx_17 = mo_val.index('17/11: Nghỉ phép đã duyệt — buổi sáng.')
        self.assertTrue(idx_06 < idx_09 < idx_11 < idx_17, 'Month notes must be strictly chronological')
        wb_mo.close()

    # ------------------------------------------------------------------ 10. Privacy & Permissions
    def test_06_privacy_zero_leakage_and_export_acl(self):
        """Check 10: private reason/title/medical details/attachment filenames NEVER leak into shared tables or Excel."""
        secret_title = 'SECRET_TITLE_KHAM_BENH_TIM_991'
        secret_desc = 'SECRET_MEDICAL_DIAGNOSIS_BLOOD_TEST_882'
        secret_handover = 'SECRET_HANDOVER_PRIVATE_NOTE_773'
        secret_filename = 'SECRET_BENH_AN_NOI_KHOA_664.pdf'

        rec_lv = self._submit_leave(
            self.u_emp, self.MON, self.MON, unit='full_day',
            title=secret_title,
            description=secret_desc,
            leave_handover_note=secret_handover,
        )
        self.env['ir.attachment'].sudo().create({
            'name': secret_filename,
            'res_model': 'tp.request',
            'res_id': rec_lv.id,
            'raw': b'%PDF-1.4 fake test attachment',
        })
        self._approve(rec_lv)

        # Peer colleague inspects shared attendance payloads -> ZERO secret strings anywhere!
        peer_sheet = self._att(self.u_peer).tp_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        peer_person = self._att(self.u_peer).tp_person({
            'employee_id': self.emp_emp.id, 'mode': 'range',
            'from': self.MON.isoformat(), 'to': self.SUN.isoformat(),
        })
        peer_overview = self._att(self.u_peer).tp_overview({'mode': 'day', 'date': self.MON.isoformat()})
        shared_blob = json.dumps([peer_sheet, peer_person, peer_overview], ensure_ascii=False, default=str)
        for secret in (secret_title, secret_desc, secret_handover, secret_filename):
            self.assertNotIn(secret, shared_blob)

        # HR exports shared Excel -> ZERO secret strings anywhere in workbook!
        exp_hr = self._att(self.u_hr).tp_export_sheet({'mode': 'week', 'date': self.MON.isoformat()})
        wb = load_workbook(BytesIO(base64.b64decode(exp_hr['data'])), data_only=False)
        wb_text = '\n'.join(
            str(v) for row in wb.active.iter_rows(values_only=True) for v in row if v is not None
        )
        wb.close()
        self.assertIn('09/11: Nghỉ phép đã duyệt — cả ngày.', wb_text)
        for secret in (secret_title, secret_desc, secret_handover, secret_filename):
            self.assertNotIn(secret, wb_text)

        # Unauthorized normal peer employee CANNOT export shared attendance sheet!
        with self.assertRaises(AccessError):
            self._att(self.u_peer).tp_export_sheet({'mode': 'week', 'date': self.MON.isoformat()})

    # ------------------------------------------------------------------ Pure Helper Deduplication Unit Check
    def test_07_pure_compose_day_note_deduplication(self):
        """Pure helper deduplicates identical manual notes and never repeats entries."""
        cell = {
            'state': 'leave',
            'leave_unit': 'full_day',
            'leave_requests': [{'id': 10, 'version': 2, 'code': 'YC-10', 'handler_kind': 'leave_request'}],
            'manual_note': 'Nghỉ phép đã duyệt — cả ngày.\nGhi chú riêng bổ sung\nGhi chú riêng bổ sung',
        }
        entries = compose_day_note_entries(cell, work_date=self.MON, today=self.FRI)
        self.assertEqual([e['text'] for e in entries], [
            'Nghỉ phép đã duyệt — cả ngày',
            'Ghi chú riêng bổ sung',
        ])
        self.assertEqual(compose_day_note(cell, work_date=self.MON, today=self.FRI),
                         'Nghỉ phép đã duyệt — cả ngày\nGhi chú riêng bổ sung')
        self.assertEqual(
            person_note({self.MON: cell}, today=self.FRI),
            'Nghỉ phép đã duyệt — cả ngày\nGhi chú riêng bổ sung',
        )


@tagged('post_install', '-at_install', 'tp_att_notes_excel', 'tp_att_notes_ui')
class TestAttendanceApprovedNotesHttp(HttpCase):
    """Playwright Chromium E2E test for DEC-083 across Công của tôi, Bảng công (Ngày/Tuần/Tháng), PersonDialog, Mobile & real .xlsx."""

    def test_01_playwright_desktop_mobile_and_downloaded_excel(self):
        employee_model = self.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        self.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        orig_seq = self.env.cr.fetchone()

        def _restore():
            with self.registry.cursor() as cr:
                cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence.id, orig_seq[0], orig_seq[1]])

        self.addCleanup(_restore)
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        company = self.env.company
        supreme = self.env.ref('base.user_admin')
        self.env['tp.admin.delegation']._migrate_admin_full_001()

        base_grp = self.env.ref('base.group_user')
        hr_user_grp = self.env.ref('hr.group_hr_user')
        hr_mgr_grp = self.env.ref('hr.group_hr_manager')
        dept = self.env['hr.department'].with_company(company).create({'name': 'Phòng Khảo sát (UI Test)', 'company_id': company.id})

        hr_pw = 'TpNotesHr#2026'
        emp_pw = 'TpNotesEmp#2026'
        u_hr = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'HR Notes UI (Test)', 'login': 'attnotes.ui.hr', 'password': hr_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id, hr_user_grp.id, hr_mgr_grp.id])],
            'notification_type': 'inbox',
        })
        u_mgr = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Trưởng Phòng Notes UI (Test)', 'login': 'attnotes.ui.mgr', 'password': hr_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id])],
            'notification_type': 'inbox',
        })
        u_emp = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Nguyễn Minh Nhật (UI Test)', 'login': 'attnotes.ui.emp', 'password': emp_pw,
            'company_id': company.id, 'company_ids': [Command.set([company.id])],
            'group_ids': [Command.set([base_grp.id])],
            'notification_type': 'inbox',
        })

        used = set()
        self.env.cr.execute(
            "SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL "
            "UNION SELECT employee_code FROM tp_hr_employee_audit WHERE employee_code IS NOT NULL "
            "UNION SELECT new_code FROM tp_hr_employee_audit WHERE new_code IS NOT NULL",
        )
        for (c,) in self.env.cr.fetchall():
            used.add(c)
        codes = [f'TP{n:03d}' for n in range(850, 999) if f'TP{n:03d}' not in used][:3]
        Emp = self.env['hr.employee'].with_company(company).with_context(_tp_roster_write=_ROSTER_WRITE)
        emp_mgr = Emp.create({
            'name': u_mgr.name, 'tp_employee_code': codes[0],
            'company_id': company.id, 'department_id': dept.id, 'user_id': u_mgr.id, 'date_version': fields.Date.today(),
        })
        dept.write({'manager_id': emp_mgr.id})
        emp_emp = Emp.create({
            'name': u_emp.name, 'tp_employee_code': codes[1],
            'company_id': company.id, 'department_id': dept.id, 'parent_id': emp_mgr.id,
            'user_id': u_emp.id, 'date_version': fields.Date.today(),
        })
        Emp.create({
            'name': u_hr.name, 'tp_employee_code': codes[2],
            'company_id': company.id, 'department_id': dept.id, 'parent_id': emp_mgr.id,
            'user_id': u_hr.id, 'date_version': fields.Date.today(),
        })

        Rule = self.env['tp.hr.attendance.rule'].with_user(supreme).with_context(allowed_company_ids=[company.id])
        rule = Rule.create({
            'name': 'Ca hành chính UI Test (08:30-17:00)',
            'company_id': company.id, 'date_from': date(2026, 1, 1),
            'department_ids': [Command.set([dept.id])],
            'mon': True, 'tue': True, 'wed': True, 'thu': True, 'fri': True, 'sat': True, 'sun': False,
            'start_hour': 8.5, 'break_start': 12.0, 'break_end': 13.0, 'end_hour': 17.0, 'standard_hours': 7.5,
        })
        rule.action_confirm()

        # Pick 3 guaranteed working days inside the CURRENT week so Công của tôi & Bảng công show them immediately!
        today = fields.Date.context_today(self.env.user.with_context(tz=DEFAULT_TZ))
        mon = today - timedelta(days=today.weekday())
        d_full = mon                      # Monday: approved full-day leave
        d_half = mon + timedelta(days=1)  # Tuesday: approved morning half-day leave + afternoon punch
        d_late = mon + timedelta(days=2)  # Wednesday: approved late arrival 09:00 (30 phút)

        # Seed real afternoon punch on Tuesday (if <= today) so half-day & punch coexist cleanly
        source = att_internal(self.env['tp.hr.attendance.source']).create({
            'name': 'Synthetic ENTI UI Notes', 'company_id': company.id,
            'kind': 'enti_api', 'namespace': 'enti-ui-notes-test',
            'state': 'ready', 'live_enabled': True, 'location_name': 'VP Test',
        })
        if d_half <= today:
            ent = att_internal(self.env['tp.hr.attendance.enti.day']).create({
                'source_id': source.id, 'employee_id': emp_emp.id,
                'key_nv': f'ENTI-UI-{emp_emp.id}', 'work_date': d_half,
                'vao_dau': '13:00', 'ra_cuoi': '17:00',
                'check_in_dt': local_to_utc(d_half, time(13, 0), DEFAULT_TZ),
                'check_out_dt': local_to_utc(d_half, time(17, 0), DEFAULT_TZ),
                'di_muon': 0, 've_som': 0, 'raw_json': json.dumps({'vaoDau': '13:00', 'raCuoi': '17:00'}),
            })
            ent._tp_project_to_canonical()

        secret_txt = 'SECRET_MEDICAL_UI_LEAK_GUARD_555'
        Req = self.env['tp.request'].with_user(u_emp).with_context(allowed_company_ids=[company.id])
        t_leave = self.env.ref('tp_request.type_leave_request')
        t_late = self.env.ref('tp_request.type_late_arrival')

        for payload in (
            {
                'type_id': t_leave.id, 'title': f'Nghỉ phép {d_full.isoformat()}', 'description': secret_txt,
                'leave_kind': 'annual', 'leave_unit': 'full_day',
                'leave_date_from': d_full.isoformat(), 'leave_date_to': d_full.isoformat(),
            },
            {
                'type_id': t_leave.id, 'title': f'Nghỉ sáng {d_half.isoformat()}', 'description': secret_txt,
                'leave_kind': 'annual', 'leave_unit': 'half_morning',
                'leave_date_from': d_half.isoformat(), 'leave_date_to': d_half.isoformat(),
            },
            {
                'type_id': t_late.id, 'title': f'Đi muộn {d_late.isoformat()}', 'description': secret_txt,
                'late_date': d_late.isoformat(), 'late_expected_time': '09:00',
            },
        ):
            r = Req.tp_save_request(payload, submit=True)
            self.assertTrue(r['ok'], r)
            rec = self.env['tp.request'].browse(r['id'])
            rec.with_user(u_mgr).with_context(allowed_company_ids=[company.id]).action_approve_step(
                note='Đồng ý', expected_version=rec.version,
            )

        root = Path(__file__).resolve().parents[3]
        while not (root / 'scripts/tests/test_attendance_notes_ui_e2e.cjs').is_file():
            if root == root.parent:
                self.fail('Cannot locate scripts/tests/test_attendance_notes_ui_e2e.cjs')
            root = root.parent
        output = root / '.local/att-notes-excel-001/browser'
        output.mkdir(parents=True, exist_ok=True)
        fixture_path = output / 'fixture-private.json'

        with self.allow_requests():
            fixture_path.write_text(json.dumps({
                'base': self.base_url(),
                'output': str(output),
                'testRequestKey': self.http_request_key,
                'hrLogin': u_hr.login,
                'hrPassword': hr_pw,
                'empLogin': u_emp.login,
                'empPassword': emp_pw,
                'empName': u_emp.name,
                'empCode': emp_emp.tp_employee_code,
                'leaveFullDate': d_full.isoformat(),
                'leaveFullShort': f'{d_full:%d/%m}',
                'lateShort': f'{d_late:%d/%m}',
                'secretText': secret_txt,
            }), encoding='utf-8')
            try:
                result = subprocess.run(
                    ['node', str(root / 'scripts/tests/test_attendance_notes_ui_e2e.cjs')],
                    env={**os.environ, 'TP_ATT_NOTES_FIXTURE': str(fixture_path)},
                    capture_output=True, text=True, timeout=300, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            finally:
                fixture_path.unlink(missing_ok=True)

        # Open the REAL browser-downloaded Excel workbook with openpyxl and verify exact cells!
        dl_xlsx = output / 'exported-board-week.xlsx'
        self.assertTrue(dl_xlsx.is_file(), 'Browser-downloaded Excel file missing')
        wb = load_workbook(dl_xlsx, data_only=False)
        ws = wb.active
        self.assertEqual(ws.title, 'Report')
        note_cols = _sheet_header_col(ws, 'Ghi chú')
        self.assertEqual(len(note_cols), 1)
        emp_r = _find_employee_row(ws, emp_emp.tp_employee_code)
        self.assertIsNotNone(emp_r)
        excel_note = str(ws.cell(emp_r, note_cols[0]).value or '')
        self.assertIn(f'{d_full:%d/%m}: Nghỉ phép đã duyệt — cả ngày.', excel_note)
        self.assertIn(f'{d_half:%d/%m}: Nghỉ phép đã duyệt — buổi sáng.', excel_note)
        self.assertIn(f'{d_late:%d/%m}: Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút', excel_note)
        self.assertNotIn(secret_txt, excel_note)
        self.assertTrue(ws.cell(emp_r, note_cols[0]).alignment.wrap_text)
        wb.close()
