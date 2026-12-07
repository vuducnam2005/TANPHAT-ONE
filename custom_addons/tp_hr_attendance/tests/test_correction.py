"""AT02-C/AT03-C/AT06-A-D + CHG-20261119-005/-012 (admins, Original or live delegated, approve corrections).

Synthetic fixtures only: run in an explicitly authorized test DB; nothing here touches real employees.
"""
import base64
from datetime import date, datetime, time
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import AttendanceCase, report
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    correction_admins,
    internal,
    local_today,
)
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE

DAY = date(2026, 11, 9)


@tagged('post_install', '-at_install', 'attendance_correction')
class TestAttendanceCorrection(AttendanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)

        def admin(login):
            # Same shape as the seeded Original Admin: internal, system rights, explicit original-admin group.
            return Users.create({
                'name': login, 'login': login, 'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
                'group_ids': [Command.set([cls.env.ref(xmlid).id for xmlid in (
                    'base.group_user', 'base.group_system', 'tp_admin_delegation.group_original_admin')])],
            })

        cls.admin_factory = staticmethod(admin)
        cls.root = admin('att005.synthetic.root')
        # DEC-081: Every requester must have a valid Direct Manager from official HR data.
        cls.direct_mgr_user = Users.create({
            'name': 'Synthetic Quản Lý Trực Tiếp', 'login': 'att005.synthetic.dmgr',
            'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.emp_direct_mgr = cls.env['hr.employee'].with_company(cls.company).with_context(
            _tp_roster_write=_ROSTER_WRITE,
        ).create({
            'name': 'Synthetic Quản Lý Trực Tiếp', 'department_id': cls.dept.id,
            'company_id': cls.company.id, 'user_id': cls.direct_mgr_user.id,
        })
        (cls.emp_a | cls.emp_b).sudo().write({'parent_id': cls.emp_direct_mgr.id})

    def request(self, user=None, **vals):
        return self.env_for(user or self.viewer)['tp.hr.attendance.correction'].create(dict(
            work_date=DAY, requested_in=8.0, requested_out=17.0, reason='Synthetic private reason', **vals))

    def assign(self, **vals):
        return self.env['tp.hr.attendance.assignment'].with_company(self.company).create(dict(
            dict(user_id=self.officer.id, company_id=self.company.id, can_review=True), **vals))

    def employee(self, **vals):
        return self.env['hr.employee'].with_company(self.company).with_context(_tp_roster_write=_ROSTER_WRITE).create(
            dict(company_id=self.company.id, **vals))

    def as_user(self, user, request):
        return self.env_for(user)['tp.hr.attendance.correction'].browse(request.id)

    def upload(self, clock_in, clock_out):
        raw = report([{'code': '991', 'name': 'Synthetic Người Một', 'times': [(clock_in, clock_out)], 'late': (1, 7)}],
                     DAY, 1, late=True)
        result = self.env_for(self.manager)['tp.hr.attendance.batch']._tp_upload_files({
            'files': [{'file_name': 'synthetic.xlsx', 'data': base64.b64encode(raw).decode()}]})
        self.assertEqual(result['error_count'], 0, result)

    def delegate(self, login='att005.synthetic.delegate', companies=None, admin_level='admin'):
        """An Admin (Business or System Admin) granted through tp_admin_delegation by the synthetic Original Admin."""
        companies = companies or self.company
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'company_id': self.company.id,
            'company_ids': [Command.set(companies.ids)], 'group_ids': [Command.set([self.env.ref('base.group_user').id])]})
        self.delegation(user, 'grant', admin_level=admin_level)
        if admin_level == 'system_admin':
            self.assertTrue(user._tp_is_original_admin(company=self.company))
        else:
            self.assertTrue(user._tp_has_live_admin_grant(company=self.company))
            self.assertTrue(user.has_group('hr.group_hr_manager'))
            self.assertFalse(user._tp_is_original_admin())
        return user

    def delegation(self, user, operation, admin_level='admin'):
        self.env['tp.admin.delegation'].with_user(self.root).with_context(allowed_company_ids=[self.company.id])._change(
            user, self.company, operation, f'Synthetic {operation} {admin_level}', admin_level=admin_level)

    # ----------------------------------------------------------------- owner
    def test_at06a_owner_is_session_even_with_foreign_id(self):
        own = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_my_attendance({'employee_id': self.emp_b.id, 'month': '2026-11'})
        self.assertEqual(own['employee']['code'], self.emp_a.tp_employee_code)
        with self.assertRaises(AccessError):
            self.request(employee_id=self.emp_b.id)
        with self.assertRaises(AccessError):
            self.request(state='approved')
        request = self.request()
        with self.assertRaises(AccessError):
            request.write({'employee_id': self.emp_b.id})
        for vals in ({'state': 'approved'}, {'reviewer_id': self.viewer.id}, {'session_id': False, 'state': 'submitted'}):
            with self.assertRaises(AccessError):
                request.write(vals)
        with self.assertRaises(AccessError):
            self.env_for(self.viewer)['tp.hr.attendance.session'].create({
                'employee_id': self.emp_a.id, 'company_id': self.company.id, 'work_date': DAY,
                'check_in': '2026-11-09 01:00:00', 'check_out': '2026-11-09 10:00:00', 'source': 'correction'})

    def test_admin005_no_original_admin_means_no_submit_and_no_substitute(self):
        # DEC-081: Missing valid Direct Manager blocks submission even when System Admins & attendance officers exist.
        self.emp_a.sudo().write({'parent_id': False})
        self.dept.sudo().write({'manager_id': False})
        self.assign()
        request = self.request()
        with self.assertRaisesRegex(UserError, 'Quản lý trực tiếp'):
            request.action_submit()
        self.assertEqual(request.state, 'draft')
        self.assertFalse(request.reviewer_user_ids)

    # ---------------------------------------------------------------- privacy
    def test_at02c_private_search_export_file(self):
        request = self.request()
        attachment = self.env_for(self.viewer)['ir.attachment'].create({'name': 'synthetic.txt', 'raw': b'synthetic',
            'res_model': request._name, 'res_id': request.id})
        request.action_submit()
        self.assertEqual(request.reviewer_user_ids, self.direct_mgr_user | self.root)
        foreign = self.env_for(self.colleague)['tp.hr.attendance.correction']
        self.assertFalse(foreign.search([('reason', 'ilike', 'Synthetic')]))
        self.assertEqual(foreign.search_count([('id', '=', request.id)]), 0)
        with self.assertRaises(AccessError):
            foreign.browse(request.id).read(['reason', 'evidence_file'])
        with self.assertRaises(AccessError):
            attachment.with_user(self.colleague).read(['raw'])
        with self.assertRaises(AccessError):
            attachment.generate_access_token()
        with self.assertRaises(AccessError):
            attachment.write({'public': True})
        with self.assertRaises(AccessError):
            attachment.write({'res_model': 'res.partner'})
        self.assertEqual(self.as_user(self.root, request).reason, 'Synthetic private reason')
        self.assertEqual(self.as_user(self.direct_mgr_user, request).reason, 'Synthetic private reason')

    # ------------------------------------------------------- who may approve
    def test_at03c_roles_never_approve_only_admins(self):
        """DEC-081: HR manager, review assignee, and unrelated Business Admin are refused; Direct Manager & System Admin approve (ANY/OR)."""
        self.assign()
        head_user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'att005.synthetic.head', 'login': 'att005.synthetic.head', 'company_id': self.company.id,
            'company_ids': [Command.set([self.company.id])], 'group_ids': [Command.set([self.env.ref('base.group_user').id])]})
        head = self.employee(name='Synthetic Trưởng Phòng', department_id=self.dept.id, user_id=head_user.id)
        self.dept.manager_id = head
        self.emp_a.sudo().write({'parent_id': head.id})
        biz_admin = self.delegate(login='att005.synthetic.bizadm', admin_level='admin')
        sys_delegate = self.delegate(login='att005.synthetic.sysdel', admin_level='system_admin')
        request = self.request()
        request.action_submit()
        self.assertEqual(request.reviewer_user_ids, head_user | self.root | sys_delegate)
        self.assertNotIn(biz_admin, request.reviewer_user_ids)
        self.assertTrue(self.as_user(self.manager, request).read(['reason']))
        self.assertTrue(self.as_user(head_user, request).read(['reason']))
        for user in (self.manager, self.officer, biz_admin):
            record = self.as_user(user, request)
            with self.assertRaises(AccessError):
                record.action_approve()
            with self.assertRaises(AccessError):
                record.action_return('Synthetic return')
            with self.assertRaises(AccessError):
                record.action_open_approve()
            with self.assertRaises(AccessError):
                self.env_for(user)['tp.hr.attendance.review.wizard'].create(
                    {'correction_id': request.id, 'decision': 'approve'}).action_confirm()
        request.invalidate_recordset()
        self.assertEqual(request.state, 'submitted')
        self.assertFalse(self.as_user(self.manager, request).tp_can_review)
        self.assertFalse(self.as_user(biz_admin, request).tp_can_review)
        self.assertTrue(self.as_user(self.root, request).tp_can_review)
        self.assertTrue(self.as_user(head_user, request).tp_can_review)
        self.assertTrue(self.as_user(sys_delegate, request).tp_can_review)
        self.assertTrue(self.env_for(self.manager)['tp.hr.attendance.rule'].has_access('create'))
        # Direct Manager approves directly (single-level ANY/OR) without blanket attendance write rights!
        self.as_user(head_user, request).action_approve()
        request.invalidate_recordset()
        self.assertEqual((request.state, request.reviewer_id), ('approved', head_user))
        self.assertEqual(request.session_id.source, 'correction')
        with self.assertRaisesRegex(UserError, 'không còn chờ duyệt'):
            self.as_user(self.root, request).action_approve()

    def test_admin012_delegate_returns_own_blocked_and_revoke_is_immediate(self):
        other = self.env['res.company'].create({'name': 'Synthetic ADM012 Other Company'})
        self.root.write({'company_ids': [Command.link(other.id)]})
        delegate = self.delegate(companies=self.company | other, admin_level='system_admin')
        # The grant is per company: same user has system_admin in self.company only, not in other company.
        self.assertIn(delegate, correction_admins(self.env, self.company))
        self.assertNotIn(delegate, correction_admins(self.env, other))
        request = self.request()
        request.action_submit()
        record = self.as_user(delegate, request)
        with self.assertRaises(UserError):
            record.action_return(' ')
        self.assertTrue(record.action_return('Synthetic bổ sung căn cứ'))
        request.invalidate_recordset()
        self.assertEqual((request.state, request.reviewer_id, request.review_note), ('returned', delegate, 'Synthetic bổ sung căn cứ'))
        # The delegated System Admin's own request MUST route to Direct Manager + other System Admins; self-approval blocked!
        self.employee(
            name='Synthetic Admin Hệ Thống', department_id=self.dept_other.id,
            user_id=delegate.id, parent_id=self.emp_direct_mgr.id,
        )
        own = self.request(user=delegate)
        own.action_submit()
        self.assertEqual(own.reviewer_user_ids, self.direct_mgr_user | self.root)
        with self.assertRaises(AccessError):
            own.action_approve()
        # Revoke by the Original Admin: no approval, no return, no private read, list recomputed on next submit.
        request.action_submit()
        self.assertEqual(request.reviewer_user_ids, self.direct_mgr_user | self.root | delegate)
        self.delegation(delegate, 'revoke')
        self.assertFalse(delegate._tp_is_original_admin(company=self.company))
        stale = self.as_user(delegate, request)
        for call in (stale.action_approve, lambda: stale.action_return('Synthetic'), stale.action_open_approve,
                     lambda: stale.read(['reason'])):
            with self.assertRaises(AccessError):
                call()
        self.assertNotIn(delegate, correction_admins(self.env, self.company))
        request.invalidate_recordset()
        self.assertEqual(request.state, 'submitted')
        self.as_user(self.root, request).action_approve()
        request.invalidate_recordset()
        self.assertEqual(
            (request.state, request.reviewer_id, request.reviewer_user_ids),
            ('approved', self.root, self.direct_mgr_user | self.root),
        )

    def test_admin005_menu_follows_admin_right(self):
        menu = self.env.ref('tp_hr_attendance.menu_review')
        self.assign()
        self.assertNotIn(menu.id, self.env_for(self.officer)['ir.ui.menu']._visible_menu_ids())
        self.assertIn(menu.id, self.env_for(self.root)['ir.ui.menu']._visible_menu_ids())
        self.assertIn(menu.id, self.env_for(self.delegate())['ir.ui.menu']._visible_menu_ids())
        # System rights without the Original Admin role or a live grant do not open the queue.
        plain = self.admin_factory('att012.synthetic.plain.system')
        plain.write({'group_ids': [Command.unlink(self.env.ref('tp_admin_delegation.group_original_admin').id)]})
        self.assertNotIn(menu.id, self.env_for(plain)['ir.ui.menu']._visible_menu_ids())
        # HR managers keep the read-only oversight entry they had before.
        self.assertIn(menu.id, self.env_for(self.manager)['ir.ui.menu']._visible_menu_ids())

    # --------------------------------------------------------------- flows
    def test_at06b_own_only_draft_return_and_resubmit(self):
        request = self.request()
        request.write({'reason': 'Updated synthetic'})
        request.action_submit()
        self.assertEqual(dict(request._fields['state'].selection)[request.state], 'Chờ duyệt')
        with self.assertRaises(UserError):
            request.write({'requested_out': 18.0})
        admin = self.as_user(self.root, request)
        with self.assertRaises(UserError):
            admin.action_return(' ')
        wizard = self.env_for(self.root)['tp.hr.attendance.review.wizard'].create(
            {'correction_id': request.id, 'decision': 'return', 'note': 'Bổ sung căn cứ'})
        self.assertEqual(wizard.action_confirm()['params']['type'], 'success')
        request.invalidate_recordset()
        self.assertEqual((request.state, request.reviewer_id, request.review_note), ('returned', self.root, 'Bổ sung căn cứ'))
        self.assertTrue(request.reviewed_at)
        mine = self.env_for(self.viewer)['tp.hr.attendance.correction'].search_read(
            [('id', '=', request.id)], ['state', 'reviewer_id', 'reviewed_at', 'review_note'])
        self.assertEqual(mine[0]['review_note'], 'Bổ sung căn cứ')
        request.write({'requested_out': 18.0})
        request.action_submit()
        self.assertFalse(request.review_note)
        # Submitted requests must be withdrawn (not cancelled directly); reopen to draft allows cancel.
        with self.assertRaises(UserError):
            request.action_cancel()
        request.action_withdraw('Synthetic nhầm giờ')
        self.assertEqual(request.state, 'withdrawn')
        self.assertEqual((request.withdrawn_by_id, request.withdraw_reason), (self.viewer, 'Synthetic nhầm giờ'))
        self.assertTrue(request.withdrawn_at)
        request.action_reopen_draft()
        self.assertEqual(request.state, 'draft')
        request.action_cancel()
        self.assertEqual(request.state, 'cancelled')
        with self.assertRaises(UserError):
            request.unlink()

    def test_at06c_self_approval_retry_and_preserved_punch(self):
        self.run_batch(report([{'code': '991', 'name': 'Synthetic Người Một', 'times': [('07:37', '17:05')]}], DAY, 1))
        # The Original Admin's own request requires a valid Direct Manager & cannot go to themselves.
        emp_root = self.employee(name='Synthetic Admin Chính', department_id=self.dept_other.id, user_id=self.root.id)
        own = self.request(user=self.root)
        with self.assertRaises(UserError):
            own.action_submit()
        second = self.admin_factory('att005.synthetic.root2')
        emp_root.sudo().write({'parent_id': self.emp_direct_mgr.id})
        own.action_submit()
        self.assertEqual(own.reviewer_user_ids, self.direct_mgr_user | second)
        with self.assertRaises(AccessError):
            own.action_approve()
        request = self.request()
        request.action_submit()
        self.assertEqual(request.reviewer_user_ids, self.direct_mgr_user | self.root | second)
        with self.assertRaises(AccessError):
            request.action_approve()
        admin = self.as_user(self.root, request)
        admin.action_approve()
        for user in (self.root, second):
            with self.assertRaises(UserError):
                self.as_user(user, request).action_approve()
        sessions = self.env['tp.hr.attendance.session'].with_context(active_test=False).search([('employee_id', '=', self.emp_a.id)])
        self.assertEqual(len(sessions), 2)
        self.assertEqual(len(sessions.filtered('active')), 1)
        self.assertEqual(sessions.filtered('active').source, 'correction')

    def test_admin005_approval_persists_and_every_screen_reads_it(self):
        Late = self.env['tp.hr.attendance.late'].sudo()
        self.upload('07:37', '17:05')
        late_before = Late.search([('employee_id', '=', self.emp_a.id), ('state', '=', 'applied')]).read(['late_count', 'late_minutes'])
        request = self.request()
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')  # A draft never changes the sheet.
        request.action_submit()
        self.assertEqual((request.current_in, request.current_out), ('07:37', '17:05'))
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')  # Neither does a pending request.
        wizard = self.env_for(self.root)['tp.hr.attendance.review.wizard'].create({'correction_id': request.id, 'decision': 'approve'})
        result = wizard.action_confirm()
        self.assertEqual((result['tag'], result['params']['next']['type']), ('display_notification', 'ir.actions.act_window_close'))
        request.invalidate_recordset()
        self.assertEqual((request.state, request.reviewer_id), ('approved', self.root))
        self.assertTrue(request.reviewed_at and request.submitted_at and request.session_id)
        self.assertIn('07:37–17:05', request.replaced_times)
        day = self.day(self.emp_a, DAY)
        self.assertEqual((day.in_time, day.out_time, request.day_id), ('08:00', '17:00', day))
        mine = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_mine({'mode': 'month', 'date': DAY.isoformat()})
        row = next(row for row in mine['rows'] if row['date'] == DAY.isoformat())
        self.assertEqual((row['in'], row['out'], row['requests'][0]['state']), ('08:00', '17:00', 'approved'))
        sheet = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_sheet({'mode': 'day', 'date': DAY.isoformat()})
        cell = next(row for row in sheet['rows'] if row['id'] == self.emp_a.id)
        self.assertEqual((cell['in'], cell['out']), ('08:00', '17:00'))
        self.assertTrue(self.env_for(self.viewer)['tp.hr.attendance.day'].tp_overview({'mode': 'day', 'date': DAY.isoformat()}))
        # Late totals stay those of the file; a later Excel never overwrites the approved correction.
        self.assertEqual(Late.search([('employee_id', '=', self.emp_a.id), ('state', '=', 'applied')]).read(
            ['late_count', 'late_minutes']), late_before)
        self.upload('07:50', '17:20')
        day.invalidate_recordset()
        self.assertEqual((day.in_time, day.out_time), ('08:00', '17:00'))
        active = self.env['tp.hr.attendance.session'].search([('employee_id', '=', self.emp_a.id), ('work_date', '=', DAY)])
        self.assertEqual(active.source, 'correction')
        logs = self.env['tp.hr.attendance.log'].sudo().search([('model', '=', request._name), ('res_id', '=', request.id)])
        self.assertIn('correction_approve', logs.mapped('action'))

    def test_dec068_only_original_admin_edits_attendance_directly(self):
        """DEC-068: the system admin sets another person's in/out at once; delegated admin, HR, assignee, owner refused."""
        self.upload('07:37', '17:05')
        self.assign()
        delegate = self.delegate()
        edit_args = (self.emp_a.id, DAY.isoformat(), 8.0, 17.5, 'Synthetic máy chấm công lỗi')
        for user in (delegate, self.manager, self.officer, self.viewer, self.colleague):
            with self.assertRaises(AccessError):
                self.env_for(user)['tp.hr.attendance.correction'].tp_admin_edit_day(*edit_args)
        person = {'employee_id': self.emp_a.id, 'mode': 'range', 'from': DAY.isoformat(), 'to': DAY.isoformat()}
        self.assertTrue(self.env_for(self.root)['tp.hr.attendance.day'].tp_person(person)['can_admin_edit'])
        self.assertFalse(self.env_for(delegate)['tp.hr.attendance.day'].tp_person(person)['can_admin_edit'])
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')

        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        with self.assertRaises(UserError):
            Admin.tp_admin_edit_day(self.emp_a.id, DAY.isoformat(), 8.0, 17.5, '  ')
        with self.assertRaises(ValidationError):
            Admin.tp_admin_edit_day(self.emp_a.id, DAY.isoformat(), 17.5, 8.0, 'Synthetic reason')
        with self.assertRaises(ValidationError):
            Admin.tp_admin_edit_day(self.emp_a.id, date(2999, 1, 4).isoformat(), 8.0, 17.5, 'Synthetic reason')

        token = '0123456789abcdef'
        result = Admin.tp_admin_edit_day(*edit_args, token)
        self.assertEqual((result['state'], result['in'], result['out']), ('approved', '08:00', '17:30'))
        self.assertIn('07:37–17:05', result['replaced_times'])
        self.assertEqual(Admin.tp_admin_edit_day(*edit_args, token)['id'], result['id'])  # retry = same edit
        edits = self.env['tp.hr.attendance.correction'].sudo().search([('employee_id', '=', self.emp_a.id), ('admin_edit', '=', True)])
        self.assertEqual(len(edits), 1)
        self.assertEqual((edits.reviewer_id, edits.create_uid, edits.reason), (self.root, self.root, 'Synthetic máy chấm công lỗi'))
        day = self.day(self.emp_a, DAY)
        self.assertEqual((day.in_time, day.out_time), ('08:00', '17:30'))
        active = self.env['tp.hr.attendance.session'].search([('employee_id', '=', self.emp_a.id), ('work_date', '=', DAY)])
        self.assertEqual((len(active), active.source), (1, 'correction'))
        logs = self.env['tp.hr.attendance.log'].sudo().search([('model', '=', edits._name), ('res_id', '=', edits.id)])
        self.assertIn('correction_admin_edit', logs.mapped('action'))

        # The employee sees the edit and its reason; the sheet shows the new times; a later import keeps them.
        mine = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_mine({'mode': 'month', 'date': DAY.isoformat()})
        row = next(row for row in mine['rows'] if row['date'] == DAY.isoformat())
        self.assertEqual((row['in'], row['out']), ('08:00', '17:30'))
        self.assertEqual(row['requests'][0]['state_label'], 'Admin hệ thống đã sửa')
        self.assertTrue(row['requests'][0]['admin_edit'])
        detail = self.env_for(self.root)['tp.hr.attendance.day'].tp_person(person)
        self.assertTrue(next(r for r in detail['rows'] if r['date'] == DAY.isoformat())['corrected'])
        self.upload('07:50', '17:20')
        day.invalidate_recordset()
        self.assertEqual((day.in_time, day.out_time), ('08:00', '17:30'))

        # A pending request of that day must be handled first; DEC-076 allows System Admins to edit self too.
        pending = self.request()
        pending.action_submit()
        with self.assertRaisesRegex(UserError, pending.name):
            Admin.tp_admin_edit_day(*edit_args)
        own = self.employee(name='Synthetic Admin Chính', department_id=self.dept_other.id, user_id=self.root.id)
        self.assertTrue(Admin._tp_can_admin_edit(self.company, own))
        own_res = Admin.tp_admin_edit_day(own.id, DAY.isoformat(), 8.0, 17.0, 'Synthetic self edit by system admin')
        self.assertEqual((own_res['state'], own_res['in'], own_res['out']), ('approved', '08:00', '17:00'))
        # Delegated regular Admin still cannot edit own or anyone's attendance directly.
        self.assertFalse(self.env_for(delegate)['tp.hr.attendance.correction']._tp_can_admin_edit(self.company, own))
        with self.assertRaises(AccessError):
            self.env_for(delegate)['tp.hr.attendance.correction'].tp_admin_edit_day(own.id, DAY.isoformat(), 8.0, 17.0, 'Forbidden')

        # Losing the System Admin role removes the right at once (no fallback to system rights).
        self.root.write({'group_ids': [Command.unlink(self.env.ref('tp_admin_delegation.group_original_admin').id)]})
        with self.assertRaises(AccessError):
            self.env_for(self.root)['tp.hr.attendance.correction'].tp_admin_edit_day(self.emp_b.id, DAY.isoformat(), 8.0, 17.0, 'Synthetic')

    def test_dec068_any_past_day_from_the_sheet(self):
        """Every past/today cell (including self) is editable by a System Admin, including days without data."""
        self.upload('07:37', '17:05')
        delegate = self.delegate()
        own = self.employee(name='Synthetic Admin Chính', department_id=self.dept_other.id, user_id=self.root.id)
        params = {'mode': 'month', 'date': DAY.isoformat(), 'page_size': 100}
        sheet = self.env_for(self.root)['tp.hr.attendance.day'].tp_sheet(params)
        self.assertTrue(sheet['can_admin_edit'])
        flags = {row['id']: row['can_edit'] for row in sheet['rows']}
        self.assertTrue(flags[self.emp_a.id] and flags[self.emp_b.id])
        self.assertTrue(flags.get(own.id, False))
        other = self.env_for(delegate)['tp.hr.attendance.day'].tp_sheet(params)
        self.assertFalse(other['can_admin_edit'])
        self.assertFalse(any(row['can_edit'] for row in other['rows']))

        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        info = Admin.tp_admin_edit_info(self.emp_a.id, DAY.isoformat())
        self.assertEqual((info['in'], info['out'], info['future'], info['pending'], info['locked']), ('07:37', '17:05', False, '', False))
        self.assertTrue(Admin.tp_admin_edit_info(self.emp_a.id, date(2999, 1, 4).isoformat())['future'])
        with self.assertRaises(AccessError):
            self.env_for(delegate)['tp.hr.attendance.correction'].tp_admin_edit_info(self.emp_a.id, DAY.isoformat())
        own_info = Admin.tp_admin_edit_info(own.id, DAY.isoformat())
        self.assertEqual(own_info['employee']['id'], own.id)
        pending = self.request()
        pending.action_submit()
        self.assertEqual(Admin.tp_admin_edit_info(self.emp_a.id, DAY.isoformat())['pending'], pending.name)

        # A day in an earlier month with no punch, day or session at all.
        old_day = date(2026, 10, 15)
        self.assertFalse(self.day(self.emp_b, old_day))
        self.assertEqual(Admin.tp_admin_edit_info(self.emp_b.id, old_day.isoformat())['in'], '')
        result = Admin.tp_admin_edit_day(self.emp_b.id, old_day.isoformat(), 7.5, 16.75, 'Synthetic quên chấm cả ngày')
        self.assertEqual((result['state'], result['in'], result['out'], result['replaced_times']), ('approved', '07:30', '16:45', ''))
        created = self.day(self.emp_b, old_day)
        self.assertEqual((created.in_time, created.out_time), ('07:30', '16:45'))
        info = Admin.tp_admin_edit_info(self.emp_b.id, old_day.isoformat())
        self.assertEqual((info['in'], info['out'], info['corrected']), ('07:30', '16:45', True))

    def test_dec068_admin_edit_in_locked_period_is_an_amendment(self):
        self.upload('07:37', '17:05')
        period = self.env_for(self.root)['tp.hr.attendance.period'].create({
            'name': 'Synthetic locked period', 'company_id': self.company.id, 'date_from': DAY, 'date_to': DAY})
        self.env_for(self.root)['tp.hr.attendance.period.wizard'].create({
            'period_id': period.id, 'operation': 'lock', 'reason': 'Synthetic lock'}).action_confirm()
        period.invalidate_recordset()
        self.assertEqual(period.state, 'locked')
        result = self.env_for(self.root)['tp.hr.attendance.correction'].tp_admin_edit_day(
            self.emp_a.id, DAY.isoformat(), 8.0, 17.0, 'Synthetic amendment basis')
        self.assertTrue(result['amendment'])
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '08:00')
        period.invalidate_recordset()
        self.assertEqual(period.state, 'locked')

    def test_dec068_admin_edit_out_is_optional(self):
        """The admin may set the in alone: no invented session or out; employees' requests still need both times."""
        self.upload('07:37', '17:05')
        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        with self.assertRaises(ValidationError):
            Admin.tp_admin_edit_day(self.emp_a.id, DAY.isoformat(), 8.0, 0.0, 'Synthetic reason')  # 00:00 never follows the in
        result = Admin.tp_admin_edit_day(self.emp_a.id, DAY.isoformat(), 8.0, False, 'Synthetic quên chấm ra')
        self.assertEqual((result['state'], result['in'], result['out']), ('approved', '08:00', ''))
        self.assertIn('07:37–17:05', result['replaced_times'])
        edit = self.env['tp.hr.attendance.correction'].sudo().browse(result['id'])
        self.assertEqual((edit.requested_out, edit.session_id.id, edit.admin_edit), (0.0, False, True))
        Session = self.env['tp.hr.attendance.session'].sudo()
        self.assertFalse(Session.search([('employee_id', '=', self.emp_a.id), ('work_date', '=', DAY)]))
        day = self.day(self.emp_a, DAY)
        self.assertEqual((day.in_time, day.out_time or '', day.data_state, day.source_kind, day.session_count, day.last_out),
                         ('08:00', '', 'missing', 'correction', 0, False))
        self.assertEqual(day.first_in, datetime(2026, 11, 9, 1, 0))  # 08:00 in UTC+7
        info = Admin.tp_admin_edit_info(self.emp_a.id, DAY.isoformat())
        self.assertEqual((info['in'], info['out'], info['corrected'], info['now']), ('08:00', '', True, ''))
        mine = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_mine({'mode': 'month', 'date': DAY.isoformat()})
        row = next(row for row in mine['rows'] if row['date'] == DAY.isoformat())
        self.assertEqual((row['in'], row['out'], row['requests'][0]['requested_out']), ('08:00', '', ''))
        # A later file keeps the edit; a later edit with both times takes over.
        self.upload('07:50', '17:20')
        day.invalidate_recordset()
        self.assertEqual((day.in_time, day.out_time or ''), ('08:00', ''))
        Admin.tp_admin_edit_day(self.emp_a.id, DAY.isoformat(), 8.0, 17.25, 'Synthetic bổ sung giờ ra')
        day.invalidate_recordset()
        self.assertEqual((day.in_time, day.out_time, day.data_state, day.session_count), ('08:00', '17:15', 'ok', 1))
        # Only the admin direct edit may leave the out empty.
        with self.assertRaises(ValidationError):
            self.env_for(self.viewer)['tp.hr.attendance.correction'].create(
                {'work_date': DAY, 'requested_in': 8.0, 'reason': 'Synthetic thiếu giờ ra'})
        with self.assertRaises(ValidationError):
            self.env_for(self.viewer)['tp.hr.attendance.correction'].tp_save_and_submit(
                {'work_date': DAY.isoformat(), 'requested_in': 8.0, 'reason': 'Synthetic thiếu giờ ra'}, submit=False)

    def test_dec068_today_edit_keeps_real_time_order_on_dashboard(self):
        """Today: no time after now, the in-only edit shows as working and the newest marks stay in clock order."""
        today = local_today(DEFAULT_TZ)
        manager_env = self.env_for(self.manager)
        source = manager_env['tp.hr.attendance.source'].create({
            'name': 'Synthetic device today', 'namespace': 'synthetic-device-today', 'company_id': self.company.id})
        source.write({'state': 'ready'})
        manager_env['tp.hr.attendance.source.code'].create({'source_id': source.id, 'external_code': '0991', 'employee_id': self.emp_a.id})
        # The device recorded 08:35; the admin knows the person arrived at 08:28 and is still at work.
        source.tp_ingest([{'external_code': '0991', 'timestamp': f'{today.isoformat()}T08:35:00', 'direction': 'IN'}])
        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        with patch.object(fields.Datetime, 'now', return_value=datetime.combine(today, time(3, 0))):  # 10:00 local
            info = Admin.tp_admin_edit_info(self.emp_a.id, today.isoformat())
            self.assertEqual((info['in'], info['out'], info['now']), ('08:35', '', '10:00'))
            with self.assertRaisesRegex(ValidationError, 'chưa đến'):
                Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), 8 + 28 / 60, 17.5, 'Synthetic giờ ra chưa đến')
            with self.assertRaisesRegex(ValidationError, 'chưa đến'):
                Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), 10.5, False, 'Synthetic giờ vào chưa đến')
            result = Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), 8 + 28 / 60, False, 'Synthetic máy ghi trễ')
            Admin.tp_admin_edit_day(self.emp_b.id, today.isoformat(), 7.75, 9.5, 'Synthetic ra công trình')
            Day = self.env_for(self.root)['tp.hr.attendance.day']
            overview = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
            working = Day.tp_overview_group({'mode': 'day', 'date': today.isoformat(), 'group': 'working'})
        self.assertEqual((result['in'], result['out']), ('08:28', ''))
        recent = [(row['code'], row['time']) for row in overview['recent'] if row['employee_id'] in (self.emp_a.id, self.emp_b.id)]
        # The corrected in replaces the device punch and takes its place by clock time among the other marks.
        self.assertEqual(recent, [('TP992', '09:30'), ('TP991', '08:28'), ('TP992', '07:45')])
        self.assertEqual([(row['employee_id'], row['in'], row['out']) for row in working['rows']], [(self.emp_a.id, '08:28', '')])

    def test_dec068_admin_edit_seconds_and_clear_out(self):
        """Admin edit preserves exact seconds (HH:MM:SS) in day/dashboard/info and clears out on Chưa ra."""
        today = local_today(DEFAULT_TZ)
        manager_env = self.env_for(self.manager)
        source = manager_env['tp.hr.attendance.source'].create({
            'name': 'Synthetic device sec', 'namespace': 'synthetic-device-sec', 'company_id': self.company.id})
        source.write({'state': 'ready'})
        manager_env['tp.hr.attendance.source.code'].create({'source_id': source.id, 'external_code': '0991', 'employee_id': self.emp_a.id})
        source.tp_ingest([
            {'external_code': '0991', 'timestamp': f'{today.isoformat()}T08:31:31', 'direction': 'IN'},
            {'external_code': '0991', 'timestamp': f'{today.isoformat()}T08:40:12', 'direction': 'OUT'},
        ])
        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        # Mock 08:45:40 local (= 01:45:40 UTC): seconds check rejects 08:45:45, allows 08:29:37 & clear out.
        with patch.object(fields.Datetime, 'now', return_value=datetime.combine(today, time(1, 45, 40))):
            info = Admin.tp_admin_edit_info(self.emp_a.id, today.isoformat())
            self.assertEqual((info['in_exact'], info['out_exact'], info['now_full']), ('08:31:31', '08:40:12', '08:45:40'))
            with self.assertRaisesRegex(ValidationError, 'chưa đến'):
                Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), 8 + 45 / 60 + 45 / 3600, False, 'Synthetic giây chưa đến')
            in_sec = 8 + 29 / 60 + 37 / 3600
            cleared = Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), in_sec, False, 'Synthetic sửa giây và chưa ra')
            self.assertEqual((cleared['in'], cleared['out']), ('08:29:37', ''))
            info2 = Admin.tp_admin_edit_info(self.emp_a.id, today.isoformat())
            self.assertEqual((info2['in'], info2['in_exact'], info2['out'], info2['out_exact']), ('08:29', '08:29:37', '', ''))
            Day = self.env_for(self.root)['tp.hr.attendance.day']
            overview = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
            recent_a = [row['time'] for row in overview['recent'] if row['employee_id'] == self.emp_a.id]
            self.assertEqual(recent_a, ['08:29:37'])
            sheet = Day.tp_sheet({'mode': 'day', 'date': today.isoformat()})
            sheet_row = next(r for r in sheet['rows'] if r['id'] == self.emp_a.id)
            self.assertEqual((sheet_row['in'], sheet_row['out']), ('08:29', ''))
            # Saving full IN + OUT with exact seconds: Overview shows :SS, while tables stay HH:MM.
            out_sec = 8 + 45 / 60 + 25 / 3600
            full = Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), in_sec, out_sec, 'Synthetic đủ vào ra có giây')
            self.assertEqual((full['in'], full['out']), ('08:29:37', '08:45:25'))
            day_rec = self.day(self.emp_a, today)
            self.assertEqual((day_rec.in_time, day_rec.out_time), ('08:29', '08:45'))
            overview2 = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
            recent_a2 = [row['time'] for row in overview2['recent'] if row['employee_id'] == self.emp_a.id]
            self.assertEqual(recent_a2, ['08:45:25', '08:29:37'])
            mine = self.env_for(self.viewer)['tp.hr.attendance.day'].tp_mine({'mode': 'month', 'date': today.isoformat()})
            row = next(r for r in mine['rows'] if r['date'] == today.isoformat())
            self.assertEqual((row['in'], row['out']), ('08:29', '08:45'))

    def test_dec068_location_default_and_original_admin_only(self):
        """ATT-LOC-001: 'Văn phòng Tấn Phát' shows on Overview and only Original Admin edits locations."""
        today = local_today(DEFAULT_TZ)
        delegate = self.delegate()
        source = internal(self.env['tp.hr.attendance.source']).create({
            'name': 'Synthetic ENTI Loc', 'namespace': 'synthetic-enti-loc', 'kind': 'enti_api',
            'company_id': self.company.id, 'location_name': 'Văn phòng Tấn Phát', 'state': 'ready',
        })
        enti_day = internal(self.env['tp.hr.attendance.enti.day']).create({
            'source_id': source.id, 'key_nv': 'syn-loc-a', 'work_date': today,
            'employee_id': self.emp_a.id, 'vao_dau': '08:15',
            'check_in_dt': datetime.combine(today, time(1, 15, 22)),
            'state': 'applied',
        })
        enti_day._tp_project_to_canonical()
        Day = self.env_for(self.root)['tp.hr.attendance.day']
        overview = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
        recent_a = [r for r in overview['recent'] if r['employee_id'] == self.emp_a.id]
        self.assertEqual([(r['time'], r['location']) for r in recent_a], [('08:15', 'Văn phòng Tấn Phát')])

        # Only Original Admin gets edit flags and may edit source/day location.
        self.assertTrue(self.env_for(self.root)['tp.hr.attendance.source'].tp_sources_overview({})['can_edit_location'])
        self.assertFalse(self.env_for(delegate)['tp.hr.attendance.source'].tp_sources_overview({})['can_edit_location'])
        self.assertFalse(self.env_for(self.manager)['tp.hr.attendance.source'].tp_sources_overview({})['can_edit_location'])
        for user in (delegate, self.manager, self.officer, self.viewer, self.colleague):
            with self.assertRaises(AccessError):
                self.env_for(user)['tp.hr.attendance.source'].tp_set_source_location('Nơi khác', source.id)
            with self.assertRaises(AccessError):
                self.env_for(user)['tp.hr.attendance.correction'].tp_admin_edit_day(
                    self.emp_a.id, today.isoformat(), 8.25, False, 'Synthetic non-root', location='Nơi khác',
                )
        for user in (delegate, self.manager):
            with self.assertRaises(AccessError):
                self.env_for(user)['tp.hr.attendance.source'].browse(source.id).write({'location_name': 'Nơi khác'})
        with self.assertRaises(AccessError):
            self.request(location='Nơi khác')

        Admin = self.env_for(self.root)['tp.hr.attendance.correction']
        with self.assertRaisesRegex(ValidationError, '120'):
            Admin.tp_admin_edit_day(self.emp_a.id, today.isoformat(), 8.25, False, 'Synthetic dài', location='X' * 121)

        info = Admin.tp_admin_edit_info(self.emp_a.id, today.isoformat())
        self.assertEqual((info['location'], info['default_location']), ('Văn phòng Tấn Phát', 'Văn phòng Tấn Phát'))

        with patch.object(fields.Datetime, 'now', return_value=datetime.combine(today, time(1, 30, 0))):
            res = Admin.tp_admin_edit_day(
                self.emp_a.id, today.isoformat(), 8.25, False, 'Synthetic đi công trường',
                location='Công trình Cầu Nhật Lệ',
            )
        self.assertEqual(res['location'], 'Công trình Cầu Nhật Lệ')
        day_rec = self.day(self.emp_a, today)
        self.assertEqual((day_rec.location_name, day_rec.location_override), ('Công trình Cầu Nhật Lệ', True))
        edit_rec = self.env['tp.hr.attendance.correction'].sudo().browse(res['id'])
        self.assertEqual((edit_rec.location, edit_rec.replaced_location), ('Công trình Cầu Nhật Lệ', 'Văn phòng Tấn Phát'))

        # Changing the source default updates existing & new non-overridden days in Overview without overwriting overrides.
        with patch.object(fields.Datetime, 'now', return_value=datetime.combine(today, time(1, 30, 0))):
            Admin.tp_admin_edit_day(
                self.emp_b.id, today.isoformat(), 8.1, False, 'Synthetic đổi giờ giữ địa điểm mặc định',
            )
        day_b_before = self.day(self.emp_b, today)
        self.assertEqual((day_b_before.location_name, day_b_before.location_override), ('Văn phòng Tấn Phát', False))

        upd = self.env_for(self.root)['tp.hr.attendance.source'].tp_set_source_location('Văn phòng mới', source.id)
        self.assertEqual(upd['location_name'], 'Văn phòng mới')
        day_b_before.invalidate_recordset()
        self.assertEqual(day_b_before.location_name, 'Văn phòng mới')
        overview2 = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
        by_emp = {r['employee_id']: r['location'] for r in overview2['recent']}
        self.assertEqual(by_emp[self.emp_a.id], 'Công trình Cầu Nhật Lệ')
        self.assertEqual(by_emp[self.emp_b.id], 'Văn phòng mới')

        # apply_all=True on tp_set_source_location syncs EVERY employee including prior per-day overrides.
        upd_all = self.env_for(self.root)['tp.hr.attendance.source'].tp_set_source_location('VP Tấn Phát', source.id, True)
        self.assertEqual(upd_all['location_name'], 'VP Tấn Phát')
        day_rec.invalidate_recordset()
        self.assertEqual((day_rec.location_name, day_rec.location_override), ('VP Tấn Phát', False))
        overview3 = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
        by_emp3 = {r['employee_id']: r['location'] for r in overview3['recent']}
        self.assertEqual(by_emp3[self.emp_a.id], 'VP Tấn Phát')
        self.assertEqual(by_emp3[self.emp_b.id], 'VP Tấn Phát')

        # apply_location_all=True from AdminEditDayDialog ("Sửa chấm công") also updates source & all employees.
        with patch.object(fields.Datetime, 'now', return_value=datetime.combine(today, time(1, 30, 0))):
            res_all = Admin.tp_admin_edit_day(
                self.emp_a.id, today.isoformat(), 8.3, False, 'Synthetic đồng bộ địa điểm toàn công ty',
                location='Trụ sở chính Tấn Phát', apply_location_all=True,
            )
        self.assertTrue(res_all['applied_location_all'])
        source.invalidate_recordset()
        self.assertEqual(source.location_name, 'Trụ sở chính Tấn Phát')
        overview4 = Day.tp_overview({'mode': 'day', 'date': today.isoformat()})
        by_emp4 = {r['employee_id']: r['location'] for r in overview4['recent']}
        self.assertEqual(by_emp4[self.emp_a.id], 'Trụ sở chính Tấn Phát')
        self.assertEqual(by_emp4[self.emp_b.id], 'Trụ sở chính Tấn Phát')

    def test_admin005_failed_approval_rolls_back_everything(self):
        self.upload('07:37', '17:05')
        request = self.request()
        request.action_submit()
        admin = self.as_user(self.root, request)
        Day = type(self.env['tp.hr.attendance.day'])
        original = Day._tp_refresh

        failure = 'Synthetic failure after day refresh'

        def broken(self, *args, **kwargs):
            original(self, *args, **kwargs)
            raise UserError(failure)

        with patch.object(Day, '_tp_refresh', broken), self.assertRaises(UserError), self.env.cr.savepoint():
            admin.action_approve()
        request.invalidate_recordset()
        self.env.invalidate_all()
        self.assertEqual(request.state, 'submitted')
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')
        self.assertFalse(self.env['tp.hr.attendance.session'].search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', DAY), ('source', '=', 'correction')]))

    def test_at06d_lock_amendment_and_reopen_require_reason(self):
        self.assign(can_lock=True)
        Period = self.env_for(self.officer)['tp.hr.attendance.period']
        period = Period.create({'name': 'Synthetic period', 'company_id': self.company.id, 'date_from': DAY, 'date_to': DAY})
        self.assertTrue(period.tp_can_lock)
        self.assertFalse(self.env_for(self.manager)['tp.hr.attendance.period'].browse(period.id).tp_can_lock)
        with self.assertRaises(AccessError):
            self.env_for(self.manager)['tp.hr.attendance.period'].browse(period.id)._tp_lock('HR manager without lock right')
        lock_wiz = self.env_for(self.root)['tp.hr.attendance.period.wizard'].create({
            'period_id': period.id, 'operation': 'lock', 'reason': 'Synthetic lock with pending',
        })
        lock_res = lock_wiz.action_confirm()
        self.assertEqual((lock_res['tag'], lock_res['params']['type']), ('display_notification', 'success'))
        period.invalidate_recordset()
        self.assertEqual(period.state, 'locked')
        request = self.request()
        request.action_submit()
        # A lock assignee and HR manager are not approvers; Original Admin has full lock & amendment rights (DEC-053/061)
        # and still requires a written amendment basis.
        with self.assertRaises(AccessError):
            self.as_user(self.officer, request).action_approve('Synthetic amendment basis')
        with self.assertRaises(AccessError):
            self.as_user(self.manager, request).action_approve('Synthetic amendment basis')
        admin = self.as_user(self.root, request)
        self.assertTrue(admin.tp_can_review)
        with self.assertRaises(UserError):
            admin.action_approve(' ')
        admin.action_approve('Synthetic amendment basis')
        period.invalidate_recordset()
        self.assertEqual(period.version, 3)
        self.assertTrue(admin.is_amendment)
        with self.assertRaises(AccessError):
            period.write({'state': 'open'})
        with self.assertRaises(UserError):
            period._tp_unlock(' ')
        period._tp_unlock('Synthetic reopen basis')
        self.assertEqual(period.state, 'open')

    def test_one_click_submit_withdraw_and_queue_rules(self):
        self.upload('07:37', '17:05')
        Corr = self.env_for(self.viewer)['tp.hr.attendance.correction']
        review_domain = [('state', '=', 'submitted')]

        # 1. Failed one-click submit (empty reason) rolls back without leaving a draft.
        with self.assertRaises(UserError):
            Corr.tp_save_and_submit({
                'work_date': DAY, 'requested_in': 8.0, 'requested_out': 17.0, 'reason': '   ',
            }, False, True)
        self.assertFalse(Corr.search([('work_date', '=', DAY)]))

        # 2. Valid one-click submit creates and submits in one transaction; appears in admin queue.
        res = Corr.tp_save_and_submit({
            'work_date': DAY, 'requested_in': 8.0, 'requested_out': 17.0, 'reason': 'Synthetic quên chấm',
        }, False, True)
        req = Corr.browse(res['id'])
        self.assertEqual(req.state, 'submitted')
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')  # Day untouched before approval.
        self.assertIn(req.id, self.env_for(self.root)['tp.hr.attendance.correction'].search(review_domain).ids)

        # 3. Cannot create a second submitted request for the same employee & day.
        with self.assertRaises(UserError):
            Corr.tp_save_and_submit({
                'work_date': DAY, 'requested_in': 8.5, 'requested_out': 17.5, 'reason': 'Synthetic trùng ngày',
            }, False, True)

        # 4. Admin and other users cannot withdraw on behalf of the creator.
        with self.assertRaises(AccessError):
            self.as_user(self.root, req).action_withdraw('Admin không được thu hồi thay')
        with self.assertRaises(AccessError):
            self.as_user(self.colleague, req).action_withdraw('Người khác không được thu hồi')

        # 5. Owner withdraws -> withdrawn, disappears from admin queue, attendance untouched, history logged.
        req.action_withdraw('')
        self.assertEqual(req.state, 'withdrawn')
        self.assertEqual(req.withdrawn_by_id, self.viewer)
        self.assertTrue(req.withdrawn_at)
        self.assertEqual(self.day(self.emp_a, DAY).in_time, '07:37')
        self.assertNotIn(req.id, self.env_for(self.root)['tp.hr.attendance.correction'].search(review_domain).ids)
        logs = self.env['tp.hr.attendance.log'].sudo().search([('model', '=', req._name), ('res_id', '=', req.id)])
        self.assertIn('correction_withdraw', logs.mapped('action'))

        # 6. From withdrawn, owner can reopen as draft, edit and resubmit, OR create a new request.
        req.action_reopen_draft()
        self.assertEqual(req.state, 'draft')
        self.assertNotIn(req.id, self.env_for(self.root)['tp.hr.attendance.correction'].search(review_domain).ids)
        req.write({'requested_out': 17.5})
        req.action_submit()
        self.assertEqual(req.state, 'submitted')

        # 7. Cannot withdraw when period is locked.
        req.action_withdraw('Thu hồi trước khi chốt kỳ')
        req.action_reopen_draft()
        self.assign(can_lock=True)
        period = self.env_for(self.officer)['tp.hr.attendance.period'].create({
            'name': 'Synthetic lock withdraw', 'company_id': self.company.id, 'date_from': DAY, 'date_to': DAY,
        })
        period._tp_lock('Synthetic lock before submit')
        req.action_submit()
        self.assertFalse(req.tp_can_withdraw)
        with self.assertRaisesRegex(UserError, 'kỳ công đã chốt'):
            req.action_withdraw('Sau chốt kỳ')
        period._tp_unlock('Synthetic reopen for approve test')

        # 8. Approved request cannot be withdrawn.
        self.as_user(self.root, req).action_approve()
        req.invalidate_recordset()
        self.assertEqual(req.state, 'approved')
        self.assertFalse(req.tp_can_withdraw)
        with self.assertRaises(UserError):
            req.action_withdraw('Sau duyệt')

    def test_one_click_retries_reuse_draft_and_submitted_requests(self):
        Corr = self.env_for(self.viewer)['tp.hr.attendance.correction']
        vals = {'work_date': DAY, 'requested_in': 0.0, 'requested_out': 1.0}
        create_token, submit_token = '0123456789abcdef', 'fedcba9876543210'
        for missing in (None, False, ''):
            with self.assertRaises(ValidationError):
                Corr.tp_save_and_submit(dict(vals, requested_in=missing), False, False, create_token)
        with self.assertRaises(ValidationError):
            Corr.tp_save_and_submit({'work_date': DAY, 'requested_out': 1.0}, False, False, create_token)
        self.assertFalse(Corr.search([('work_date', '=', DAY)]))

        draft = Corr.tp_save_and_submit(vals, False, False, create_token)
        self.assertEqual(draft, Corr.tp_save_and_submit(vals, False, False, create_token))
        edited = dict(vals, reason='Synthetic updated explanation', requested_out=1.5)
        with self.assertRaisesRegex(UserError, 'đã được ghi nhận'):
            Corr.tp_save_and_submit(edited, False, True, create_token)
        with self.assertRaisesRegex(UserError, 'giải trình'):
            Corr.tp_save_and_submit(dict(edited, reason=''), draft['id'], True, submit_token)
        record = Corr.browse(draft['id'])
        self.assertEqual((record.state, record.requested_out), ('draft', 1.0))

        submitted = Corr.tp_save_and_submit(edited, record.id, True, submit_token)
        self.assertEqual((submitted['id'], submitted['state']), (record.id, 'submitted'))
        self.assertEqual(submitted, Corr.tp_save_and_submit(edited, record.id, True, submit_token))
        self.assertEqual((record.requested_in, record.requested_out), (0.0, 1.5))
        with self.assertRaisesRegex(UserError, 'đã được ghi nhận'):
            Corr.tp_save_and_submit(dict(edited, requested_out=2.0), record.id, True, submit_token)

        self.as_user(self.root, record).action_approve()
        self.assertEqual(Corr.tp_save_and_submit(edited, record.id, True, submit_token)['state'], 'approved')
        self.assertEqual(Corr.tp_save_and_submit(vals, False, False, create_token)['id'], record.id)
        self.assertEqual(Corr.search_count([('work_date', '=', DAY)]), 1)

        other = self.env_for(self.colleague)['tp.hr.attendance.correction']
        with self.assertRaises(AccessError):
            other.tp_save_and_submit(edited, record.id, True, submit_token)
        self.assertNotEqual(other.tp_save_and_submit(vals, False, False, create_token)['id'], record.id)

    def test_one_click_submit_retry_after_withdrawal_keeps_one_private_request(self):
        Corr = self.env_for(self.viewer)['tp.hr.attendance.correction']
        vals = {'work_date': DAY, 'requested_in': 8.0, 'requested_out': 17.0, 'reason': 'Synthetic correction'}
        token = '0123456789abcdef'
        result = Corr.tp_save_and_submit(vals, False, True, token)
        record = Corr.browse(result['id'])
        self.assertEqual(result, Corr.tp_save_and_submit(vals, False, True, token))
        self.assign()
        reason = 'Private withdrawal basis'
        record.action_withdraw(reason)
        self.assertEqual(record.withdraw_reason, reason)
        officer = self.env_for(self.officer)
        log = officer['tp.hr.attendance.log'].search([
            ('model', '=', record._name), ('res_id', '=', record.id), ('action', '=', 'correction_withdraw'),
        ])
        self.assertEqual(len(log), 1)
        self.assertNotIn(reason, log.detail)
        with self.assertRaises(AccessError):
            officer[record._name].browse(record.id).read(['withdraw_reason'])
        replay = Corr.tp_save_and_submit(vals, False, True, token)
        self.assertEqual((replay['id'], replay['state']), (record.id, 'withdrawn'))
        self.assertEqual(Corr.search_count([('work_date', '=', DAY)]), 1)
