# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""REQ-ROUTE-001 — management route, chosen admins and the always-informed Admin hệ thống.

Synthetic users only (rolled back with the test transaction); names mirror the user's example
(Doanh → Thùy Anh → Nam/Thuận) but every check uses real ids, never names.
"""
import importlib.util
import pathlib

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from odoo.addons.tp_request.models.request_common import internal


@tagged('post_install', '-at_install')
class TestRequestManagementRoute(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env.company
        cls.admin = cls.env.ref('base.user_admin')
        cls.env['tp.admin.delegation']._migrate_admin_full_001()
        cls.admin.sudo().write({'notification_type': 'inbox'})

        base_group = cls.env.ref('base.group_user')
        cls.dept_kd = cls.env['hr.department'].create({'name': 'Synthetic Route KHKD', 'company_id': cls.company.id})
        cls.dept_nohead = cls.env['hr.department'].create({'name': 'Synthetic Route NoHead', 'company_id': cls.company.id})
        cls.dept_ops = cls.env['hr.department'].create({'name': 'Synthetic Route Ops', 'company_id': cls.company.id})

        cls.u_head = cls._user('route.head', 'Thùy Anh Route (Test)', [base_group.id])
        cls.u_emp = cls._user('route.emp', 'Doanh Route (Test)', [base_group.id])
        cls.u_deputy = cls._user('route.deputy', 'Phó phòng Route (Test)', [base_group.id])
        cls.u_nam = cls._user('route.nam', 'Nam Route (Test)', [base_group.id])
        cls.u_thuan = cls._user('route.thuan', 'Thuận Route (Test)', [base_group.id])
        cls.u_lonely = cls._user('route.lonely', 'Nhân viên phòng thiếu TP (Test)', [base_group.id])
        cls.u_head_admin = cls._user('route.headadmin', 'Trưởng phòng kiêm Admin (Test)', [base_group.id])
        cls.u_ops_emp = cls._user('route.opsemp', 'Nhân viên Ops (Test)', [base_group.id])

        cls.e_head = cls._emp(cls.u_head, cls.dept_kd)
        cls.dept_kd.write({'manager_id': cls.e_head.id})
        cls.e_emp = cls._emp(cls.u_emp, cls.dept_kd, parent=cls.e_head)
        cls.e_deputy = cls._emp(cls.u_deputy, cls.dept_kd, parent=cls.e_head, job_title='Phó phòng Kế hoạch Kinh doanh')
        cls._emp(cls.u_nam, cls.dept_ops)
        cls._emp(cls.u_thuan, cls.dept_ops)
        cls._emp(cls.u_lonely, cls.dept_nohead)
        cls.e_head_admin = cls._emp(cls.u_head_admin, cls.dept_ops)
        cls.dept_ops.write({'manager_id': cls.e_head_admin.id})
        cls._emp(cls.u_ops_emp, cls.dept_ops, parent=cls.e_head_admin)

        Ledger = cls.env['tp.admin.delegation'].with_user(cls.admin)
        for user in (cls.u_nam, cls.u_thuan, cls.u_head_admin):
            Ledger._change(user, cls.company, 'grant', 'Synthetic REQ-ROUTE-001 delegated admin')

        Type = cls.env['tp.request.type'].with_user(cls.admin)
        cls.t_mgmt = Type.create({
            'code': 'SYNTH_ROUTE_MGMT',
            'name': 'Đề nghị tuyến quản lý (Test)',
            'handler_kind': 'general',
            'require_reason': True,
            'requires_execution': False,
            'executor_mode': 'none',
            'step_ids': [Command.create({
                'sequence': 10, 'name': 'Trưởng phòng phê duyệt', 'approver_rule': 'department_manager',
                'sla_hours': 8.0, 'can_return': True, 'can_reject': True,
            })],
        })
        cls.t_two_level = Type.create({
            'code': 'SYNTH_ROUTE_2LVL',
            'name': 'Đề nghị 2 cấp Trưởng phòng → Admin (Test)',
            'handler_kind': 'general',
            'require_reason': True,
            'requires_execution': False,
            'executor_mode': 'none',
            'step_ids': [
                Command.create({'sequence': 10, 'name': 'Trưởng phòng xác nhận', 'approver_rule': 'department_manager'}),
                Command.create({'sequence': 20, 'name': 'Quản trị duyệt chủ trương', 'approver_rule': 'admin_group'}),
            ],
        })

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _user(cls, login, name, group_ids):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set(group_ids)],
            'notification_type': 'inbox',
        })

    @classmethod
    def _emp(cls, user, dept, parent=False, job_title=False):
        return cls.env['hr.employee'].create({
            'name': user.name,
            'company_id': cls.company.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'job_title': job_title or False,
            'date_version': fields.Date.today(),
        })

    # ------------------------------------------------------------------ helpers
    def _submit(self, user, title='Đề nghị tuyến quản lý', rtype=None, choice=None):
        payload = {'type_id': (rtype or self.t_mgmt).id, 'title': title, 'description': 'Nội dung kiểm thử'}
        if choice is not None:
            payload['route_choice'] = choice
        res = self.env['tp.request'].with_user(user).tp_save_request(payload, submit=True)
        self.assertTrue(res['ok'], res)
        return self.env['tp.request'].browse(res['id'])

    def _as(self, user, rec):
        return self.env['tp.request'].with_user(user).browse(rec.id)

    def _notified(self, rec):
        msgs = rec.sudo().message_ids.filtered(lambda m: m.message_type == 'notification')
        return msgs.mapped('partner_ids')

    def _to_approve_ids(self, user):
        return set(self.env['tp.request'].with_user(user).search(
            self.env['tp.request'].with_user(user)._tp_mode_domain('to_approve')).ids)

    # ------------------------------------------------------------------ 1, 2, 15
    def test_01_employee_goes_to_head_and_system_admin_monitors(self):
        rec = self._submit(self.u_emp)
        self.assertEqual(rec.approval_state, 'pending')
        self.assertEqual(rec.current_approver_ids, self.u_head)
        self.assertEqual(rec.current_step_id.approver_rule, 'department_manager')
        self.assertEqual(rec._tp_status_label(), 'Chờ trưởng phòng duyệt')
        notified = self._notified(rec)
        self.assertIn(self.u_head.partner_id, notified)
        self.assertIn(self.admin.partner_id, notified, 'Admin hệ thống phải tự động nhận khi gửi')
        for admin in (self.u_nam, self.u_thuan):
            self.assertNotIn(admin.partner_id, notified)
            self.assertNotIn(rec.id, self._to_approve_ids(admin))
            self.assertEqual(self.env['tp.request'].with_user(admin).tp_sidebar_counts()['to_approve'], 0)
        self.assertIn(rec.id, self._to_approve_ids(self.u_head))
        self.assertEqual(self.env['tp.request'].with_user(self.u_head).tp_sidebar_counts()['to_approve'], 1)
        # Admin hệ thống sees it in monitoring, not in his personal approval queue
        monitor = self.env['tp.request'].with_user(self.admin).tp_list_data('monitor', {})
        self.assertIn(rec.id, [r['id'] for r in monitor['rows']])
        self.assertNotIn(rec.id, self._to_approve_ids(self.admin))
        # Delegated admin keeps read access (system-wide view) without processing rights
        self.assertTrue(self._as(self.u_nam, rec).tp_detail_data(rec.id)['permissions']['can_approve'] is False)
        with self.assertRaises(AccessError):
            self.env['tp.request'].with_user(self.u_nam).tp_list_data('monitor', {})
        # Preview shown before sending says who approves + the automatic Admin hệ thống chip
        preview = self.env['tp.request'].with_user(self.u_emp).tp_preview_route(self.t_mgmt.id)
        self.assertEqual(preview['route']['head']['id'], self.u_head.id)
        self.assertFalse(preview['route']['needs_admin_choice'])
        self.assertIn(self.admin.id, [u['id'] for u in preview['route']['system_admins']])

    def test_02_deputy_follows_employee_route_and_cannot_self_approve(self):
        rec = self._submit(self.u_deputy)
        self.assertEqual(rec.current_approver_ids, self.u_head)
        with self.assertRaises(AccessError):
            self._as(self.u_deputy, rec).action_approve_step(note='Tự duyệt', expected_version=rec.version)

    # ------------------------------------------------------------------ 3, 6
    def test_03_head_approves_without_extra_admin_step(self):
        rec = self._submit(self.u_emp)
        out = self._as(self.u_head, rec).action_approve_step(note='Đồng ý', expected_version=rec.version)
        self.assertEqual(out['status'], 'approved')
        self.assertEqual(rec.approval_state, 'approved')
        self.assertEqual(len(rec.step_ids), 1, 'Không được tự thêm bước admin sau khi Trưởng phòng duyệt')
        self.assertIn(self.admin.partner_id, self._notified(rec))

    def test_04_head_forwards_to_nam_only(self):
        rec = self._submit(self.u_emp)
        head_rec = self._as(self.u_head, rec)
        with self.assertRaises(UserError):
            head_rec.action_escalate_to_admin(admin_user_ids=[], note='Thiếu người nhận', expected_version=rec.version)
        with self.assertRaises(UserError):  # a non-admin cannot be chosen as "admin"
            head_rec.action_escalate_to_admin(admin_user_ids=[self.u_deputy.id], expected_version=rec.version)
        with self.assertRaises(UserError):  # the original requester cannot be chosen
            head_rec.action_escalate_to_admin(admin_user_ids=[self.u_emp.id], expected_version=rec.version)
        before_ids = set(rec.sudo().message_ids.ids)
        out = head_rec.action_escalate_to_admin(admin_user_ids=[self.u_nam.id], note='Nhờ anh Nam xử lý',
                                                expected_version=rec.version)
        self.assertEqual(out['status'], 'escalated')
        self.assertEqual(rec.requester_user_id, self.u_emp)
        self.assertEqual(rec.escalated_by_id, self.u_head)
        self.assertEqual(rec.current_approver_ids, self.u_nam)
        self.assertEqual(rec.selected_admin_ids, self.u_nam)
        self.assertEqual(rec.approval_state, 'pending')
        self.assertEqual(rec._tp_status_label(), 'Chờ admin được chọn duyệt')
        head_step = rec.step_ids.filtered(lambda s: s.approver_rule == 'department_manager')
        self.assertEqual(head_step.state, 'forwarded')
        self.assertEqual(head_step.decided_by_id, self.u_head)
        esc = rec.history_ids.filtered(lambda h: h.action == 'escalate')
        self.assertEqual(len(esc), 1)
        self.assertEqual(esc.actor_id, self.u_head)
        self.assertIn('Nhờ anh Nam xử lý', esc.note)
        notified = rec.sudo().message_ids.filtered(
            lambda m: m.id not in before_ids and m.message_type == 'notification').mapped('partner_ids')
        self.assertIn(self.u_nam.partner_id, notified)
        self.assertNotIn(self.u_thuan.partner_id, self._notified(rec))
        self.assertIn(self.admin.partner_id, notified)
        # Head: no further action from an old tab, still follows the result
        with self.assertRaises((UserError, AccessError)):
            head_rec.action_approve_step(note='Tab cũ', expected_version=rec.version)
        with self.assertRaises((UserError, AccessError)):
            head_rec.action_escalate_to_admin(admin_user_ids=[self.u_thuan.id], expected_version=rec.version)
        self.assertIn(rec.id, self.env['tp.request'].with_user(self.u_head).search([]).ids)
        handled = self.env['tp.request'].with_user(self.u_head).tp_list_data('handled', {})
        self.assertIn(rec.id, [r['id'] for r in handled['rows']])
        # Thuận (not chosen) cannot act; Nam approves
        with self.assertRaises(AccessError):
            self._as(self.u_thuan, rec).action_approve_step(note='Không được giao', expected_version=rec.version)
        self._as(self.u_nam, rec).action_approve_step(note='Đã xử lý', expected_version=rec.version)
        self.assertEqual(rec.approval_state, 'approved')

    def test_05_head_self_submits_choosing_thuan(self):
        preview = self.env['tp.request'].with_user(self.u_head).tp_preview_route(self.t_mgmt.id)
        self.assertTrue(preview['route']['requester_is_head'])
        self.assertTrue(preview['route']['needs_admin_choice'])
        self.assertFalse(preview['can_submit'])
        cand_ids = {c['id'] for c in preview['route']['admin_candidates']}
        self.assertTrue({self.u_nam.id, self.u_thuan.id} <= cand_ids)
        self.assertNotIn(self.u_head.id, cand_ids)
        # Without a choice the request is blocked and kept
        with self.assertRaises(UserError):
            self._submit(self.u_head)
        rec = self._submit(self.u_head, choice={'admin_user_ids': [self.u_thuan.id]})
        self.assertEqual(rec.current_approver_ids, self.u_thuan)
        self.assertNotIn(self.u_head, rec.step_ids.mapped('eligible_user_ids'))
        notified = self._notified(rec)
        self.assertIn(self.u_thuan.partner_id, notified)
        self.assertNotIn(self.u_nam.partner_id, notified)
        self.assertIn(self.admin.partner_id, notified)
        with self.assertRaises(AccessError):
            self._as(self.u_head, rec).action_approve_step(note='Tự duyệt', expected_version=rec.version)

    def test_06_many_admins_one_decision(self):
        rec = self._submit(self.u_head, choice={'admin_user_ids': [self.u_nam.id, self.u_thuan.id]})
        self.assertEqual(rec.current_approver_ids, self.u_nam | self.u_thuan)
        self.assertEqual(len(rec.step_ids), 1, 'Chọn nhiều admin không tạo nhiều bước tuần tự')
        stale = rec.version
        self._as(self.u_nam, rec).action_approve_step(note='Nam duyệt', expected_version=stale)
        with self.assertRaises((UserError, AccessError)):
            self._as(self.u_thuan, rec).action_approve_step(note='Thuận duyệt trùng', expected_version=stale)
        with self.assertRaises((UserError, AccessError)):
            self._as(self.u_thuan, rec).action_approve_step(note='Thuận duyệt lại', expected_version=rec.version)
        self.assertEqual(len(rec.history_ids.filtered(lambda h: h.action == 'approve_final')), 1)

    # ------------------------------------------------------------------ 7, 8, 9
    def test_07_unselected_delegated_admin_has_no_processing_right(self):
        rec = self._submit(self.u_emp)
        nam = self._as(self.u_nam, rec)
        for call in (
            lambda: nam.action_approve_step(note='x', expected_version=rec.version),
            lambda: nam.action_approve_step(note='x', expected_version=rec.version, intervene=True),
            lambda: nam.action_return(reason='x', expected_version=rec.version),
            lambda: nam.action_reject(reason='x', expected_version=rec.version, intervene=True),
            lambda: nam.action_escalate_to_admin(admin_user_ids=[self.u_thuan.id], expected_version=rec.version),
            lambda: nam.action_transfer_approver([self.u_nam.id], reason='Tự nhận', expected_version=rec.version),
        ):
            with self.assertRaises(AccessError):
                call()
        detail = nam.tp_detail_data(rec.id)
        self.assertFalse(detail['permissions']['can_approve'])
        self.assertFalse(detail['permissions']['can_intervene'])
        self.assertFalse(detail['permissions']['can_transfer'])

    def test_08_system_admin_intervenes_with_reason_and_history(self):
        rec = self._submit(self.u_emp)
        adm = self._as(self.admin, rec)
        detail = adm.tp_detail_data(rec.id)
        self.assertTrue(detail['permissions']['can_intervene'])
        self.assertFalse(detail['permissions']['can_approve'])
        with self.assertRaises(AccessError):  # not an assignee: plain approve refused
            adm.action_approve_step(note='Duyệt', expected_version=rec.version)
        with self.assertRaises(UserError):  # intervention without reason
            adm.action_approve_step(note='  ', expected_version=rec.version, intervene=True)
        adm.action_approve_step(note='Trưởng phòng nghỉ phép dài ngày', expected_version=rec.version, intervene=True)
        self.assertEqual(rec.approval_state, 'approved')
        step = rec.step_ids
        self.assertEqual(step.decided_by_id, self.admin)
        self.assertEqual(step.decision_mode, 'intervention')
        hist = rec.history_ids.filtered(lambda h: h.action == 'admin_intervene')
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist.actor_id, self.admin)
        self.assertFalse(rec.history_ids.filtered(lambda h: h.action == 'approve_final'))
        with self.assertRaises((UserError, AccessError)):
            self._as(self.u_head, rec).action_approve_step(note='Muộn', expected_version=rec.version)

    def test_09_self_approval_blocked_for_head_who_is_also_admin(self):
        preview = self.env['tp.request'].with_user(self.u_head_admin).tp_preview_route(self.t_mgmt.id)
        self.assertTrue(preview['route']['requester_is_head'])
        self.assertNotIn(self.u_head_admin.id, [c['id'] for c in preview['route']['admin_candidates']])
        with self.assertRaises(UserError):
            self._submit(self.u_head_admin, choice={'admin_user_ids': [self.u_head_admin.id]})
        rec = self._submit(self.u_head_admin, choice={'admin_user_ids': [self.u_nam.id]})
        with self.assertRaises(AccessError):
            self._as(self.u_head_admin, rec).action_approve_step(note='Tự duyệt', expected_version=rec.version)
        with self.assertRaises(AccessError):
            self._as(self.u_head_admin, rec).action_approve_step(note='Tự duyệt', expected_version=rec.version,
                                                                 intervene=True)
        # Being a delegated admin does not skip the head for a normal employee of that admin's team
        ops = self._submit(self.u_ops_emp)
        self.assertEqual(ops.current_approver_ids, self.u_head_admin)

    # ------------------------------------------------------------------ 10, 11
    def test_10_revoked_selected_admin_loses_right_and_admin_is_alerted(self):
        rec = self._submit(self.u_head, choice={'admin_user_ids': [self.u_nam.id]})
        self.env['tp.admin.delegation'].with_user(self.admin)._change(self.u_nam, self.company, 'revoke',
                                                                       'Synthetic revoke REQ-ROUTE-001')
        with self.assertRaises(AccessError):
            self._as(self.u_nam, rec).action_approve_step(note='Sau thu hồi', expected_version=rec.version)
        self.assertEqual(rec.approval_state, 'pending', 'Thu hồi không được tự duyệt phiếu')
        self.assertTrue(rec._tp_intervention_reasons())
        self.assertIn(rec.id, self.env['tp.request'].with_user(self.admin)._tp_intervention_ids())
        self.assertGreaterEqual(self.env['tp.request'].with_user(self.admin).tp_sidebar_counts()['intervene'], 1)
        before = len(rec.sudo().message_ids)
        self.env['tp.request']._tp_alert_lost_assignees()
        self.assertGreater(len(rec.sudo().message_ids), before)
        self.assertTrue(rec.routing_alert_at)
        count = len(rec.sudo().message_ids)
        self.env['tp.request']._tp_alert_lost_assignees()  # once per 12h, no spam
        self.assertEqual(len(rec.sudo().message_ids), count)
        # Admin hệ thống re-assigns with history; non-admins are refused at the admin level
        adm = self._as(self.admin, rec)
        with self.assertRaises(UserError):
            adm.action_transfer_approver([self.u_emp.id], reason='Người gửi', expected_version=rec.version)
        with self.assertRaises(UserError):
            adm.action_transfer_approver([self.u_deputy.id], reason='Không phải admin', expected_version=rec.version)
        adm.action_transfer_approver([self.u_thuan.id], reason='Anh Nam thôi quyền admin', expected_version=rec.version)
        self.assertEqual(rec.current_approver_ids, self.u_thuan)
        self.assertFalse(rec._tp_intervention_reasons())
        self._as(self.u_thuan, rec).action_approve_step(note='Đã xử lý', expected_version=rec.version)
        self.assertEqual(rec.approval_state, 'approved')

    def test_11_missing_head_never_guesses_and_offers_explicit_exception(self):
        preview = self.env['tp.request'].with_user(self.u_lonely).tp_preview_route(self.t_mgmt.id)
        self.assertEqual(preview['route']['head_state'], 'missing')
        self.assertTrue(preview['route']['exception_available'])
        self.assertTrue(preview['can_submit_now'])
        self.assertFalse(preview['can_submit'])
        draft = self.env['tp.request'].with_user(self.u_lonely).tp_save_request({
            'type_id': self.t_mgmt.id, 'title': 'Phòng thiếu TP', 'description': 'Nội dung',
        }, submit=False)
        rec = self.env['tp.request'].browse(draft['id'])
        with self.assertRaisesRegex(UserError, 'chưa cấu hình Trưởng phòng'):
            self._as(self.u_lonely, rec).action_submit(expected_version=rec.version)
        self.assertEqual(rec.approval_state, 'draft')
        self._as(self.u_lonely, rec).action_submit(expected_version=rec.version, route_choice={'system_admin': True})
        self.assertEqual(rec.current_step_id.approver_rule, 'system_admin')
        self.assertIn(self.admin, rec.current_approver_ids)
        self.assertFalse(rec.current_approver_ids & (self.u_nam | self.u_thuan))
        self.assertIn('Ngoại lệ', rec.history_ids.filtered(lambda h: h.action == 'submit').note)

    def test_11b_conflicting_head_sources_block_instead_of_guessing(self):
        if 'tp.kd.department.role' not in self.env:
            self.skipTest('Department HEAD role model not installed')
        core_user = self.env.ref('tp_core.group_user', raise_if_not_found=False)
        if core_user:
            self.u_deputy.sudo().write({'group_ids': [Command.link(core_user.id)]})
        self.env['tp.kd.department.role'].sudo().create({
            'user_id': self.u_deputy.id, 'company_id': self.company.id, 'department_id': self.dept_kd.id,
            'reason': 'Synthetic conflicting HEAD',
        })
        preview = self.env['tp.request'].with_user(self.u_emp).tp_preview_route(self.t_mgmt.id)
        self.assertEqual(preview['route']['head_state'], 'conflict')
        self.assertFalse(preview['can_submit'])
        with self.assertRaisesRegex(UserError, 'không thống nhất'):
            self._submit(self.u_emp)

    # ------------------------------------------------------------------ 12, 13, 14
    def test_12_concurrent_decisions_single_result(self):
        rec = self._submit(self.u_emp)
        stale = rec.version
        self._as(self.u_head, rec).action_return(reason='Bổ sung chứng từ', expected_version=stale)
        with self.assertRaises((UserError, AccessError)):
            self._as(self.u_head, rec).action_approve_step(note='Bấm trùng', expected_version=stale)
        with self.assertRaises((UserError, AccessError)):
            self._as(self.admin, rec).action_approve_step(note='Can thiệp muộn', expected_version=stale, intervene=True)
        self.assertEqual(rec.approval_state, 'returned')
        self.assertEqual(len(rec.history_ids.filtered(lambda h: h.action in ('return', 'approve_final', 'admin_intervene'))), 1)

    def test_13_rpc_spoofing_is_refused(self):
        Req = self.env['tp.request'].with_user(self.u_emp)
        with self.assertRaises(AccessError):
            Req.create({'type_id': self.t_mgmt.id, 'title': 'Giả mạo', 'requester_user_id': self.u_head.id})
        with self.assertRaises(AccessError):
            Req.create({'type_id': self.t_mgmt.id, 'title': 'Giả mạo', 'department_id': self.dept_ops.id})
        with self.assertRaises(AccessError):
            Req.create({'type_id': self.t_mgmt.id, 'title': 'Giả mạo', 'selected_admin_ids': [Command.set([self.u_nam.id])]})
        # Payload keys the backend never trusts are ignored; requester/department come from HR data
        res = Req.tp_save_request({
            'type_id': self.t_mgmt.id, 'title': 'Payload giả', 'description': 'x',
            'requester_user_id': self.u_head.id, 'department_id': self.dept_ops.id, 'approval_state': 'approved',
            'current_approver_ids': [self.u_emp.id],
        }, submit=False)
        rec = self.env['tp.request'].browse(res['id'])
        self.assertEqual(rec.requester_user_id, self.u_emp)
        self.assertEqual(rec.department_id, self.dept_kd)
        self.assertEqual(rec.approval_state, 'draft')
        # Employees are not allowed to pick admins or the exception route
        with self.assertRaises(UserError):
            self._as(self.u_emp, rec).action_submit(expected_version=rec.version, route_choice={'admin_user_ids': [self.u_nam.id]})
        with self.assertRaises(UserError):
            self._as(self.u_emp, rec).action_submit(expected_version=rec.version, route_choice={'system_admin': True})
        with self.assertRaises(AccessError):
            self._as(self.u_head, rec).action_submit(expected_version=rec.version)
        with self.assertRaises(AccessError):
            rec.with_user(self.u_emp).write({'approval_state': 'approved'})
        with self.assertRaises(AccessError):
            rec.with_user(self.u_emp).write({'route_needs_review': True})
        self._as(self.u_emp, rec).action_submit(expected_version=rec.version)
        with self.assertRaises(AccessError):
            rec.current_step_id.with_user(self.u_emp).write({'eligible_user_ids': [Command.set([self.u_emp.id])]})
        with self.assertRaises(ValidationError):
            self.t_mgmt.with_user(self.admin).write({'step_ids': [Command.create({
                'sequence': 30, 'name': 'Bước giả', 'approver_rule': 'selected_admin'})]})

    def test_14_withdraw_and_resubmit_keep_route_without_duplicates(self):
        rec = self._submit(self.u_emp)
        head_partner = self.u_head.partner_id
        assignment_msgs = rec.sudo().message_ids
        self._as(self.u_emp, rec).action_withdraw(reason='Gửi nhầm', expected_version=rec.version)
        unread_old = self.env['mail.notification'].sudo().search_count([
            ('mail_message_id', 'in', assignment_msgs.ids),
            ('res_partner_id', '=', head_partner.id), ('is_read', '=', False),
        ])
        self.assertEqual(unread_old, 0, 'Việc chờ cũ của Trưởng phòng phải được đóng khi rút')
        info = rec.sudo().message_ids - assignment_msgs
        self.assertIn(head_partner, info.mapped('partner_ids'), 'Trưởng phòng vẫn được báo phiếu đã rút')
        draft = self._as(self.u_emp, rec).action_clone_from_rejected()
        new = self.env['tp.request'].browse(draft)
        self._as(self.u_emp, new).action_submit(expected_version=new.version)
        self.assertEqual(new.current_approver_ids, self.u_head)
        self.assertEqual(len(new.step_ids.filtered(lambda s: s.state == 'pending')), 1)
        # Return → resubmit builds one new pending step, the old one stays in history
        self._as(self.u_head, new).action_return(reason='Bổ sung', expected_version=new.version)
        self._as(self.u_emp, new).action_submit(expected_version=new.version)
        self.assertEqual(len(new.step_ids.filtered(lambda s: s.state == 'pending')), 1)
        self.assertEqual(len(new.step_ids), 2)

    # ------------------------------------------------------------------ two-level type, special types, migration
    def test_15_two_level_type_head_picks_admin_for_next_step(self):
        rec = self._submit(self.u_emp, rtype=self.t_two_level)
        waiting = rec.step_ids.filtered(lambda s: s.state == 'waiting')
        self.assertEqual(waiting.approver_rule, 'selected_admin')
        self.assertFalse(waiting.eligible_user_ids, 'Bước admin không được gửi sẵn cho toàn bộ admin')
        head = self._as(self.u_head, rec)
        self.assertTrue(head.tp_detail_data(rec.id)['permissions']['approve_needs_admin_choice'])
        with self.assertRaises(UserError):
            head.action_approve_step(note='Thiếu người nhận', expected_version=rec.version)
        head.action_approve_step(note='Nhất trí', expected_version=rec.version, admin_user_ids=[self.u_thuan.id])
        self.assertEqual(rec.current_approver_ids, self.u_thuan)
        self.assertNotIn(self.u_nam.partner_id, self._notified(rec))
        self._as(self.u_thuan, rec).action_approve_step(note='Duyệt chủ trương', expected_version=rec.version)
        self.assertEqual(rec.approval_state, 'approved')
        # A head sending the same type skips the head step and chooses the admin directly
        own = self._submit(self.u_head, rtype=self.t_two_level, choice={'admin_user_ids': [self.u_nam.id]})
        self.assertEqual(len(own.step_ids), 1)
        self.assertEqual(own.current_approver_ids, self.u_nam)

    def test_16_attendance_type_keeps_dec061_policy(self):
        """DEC-081 supersedes DEC-061 for attendance_correction: Direct Manager + System Admins (ANY/OR),
        excluding unrelated Business Admins."""
        type_att = self.env.ref('tp_request.type_attendance_correction')
        preview = self.env['tp.request'].with_user(self.u_emp).tp_preview_route(type_att.id)
        self.assertEqual(preview['route']['mode'], 'direct_manager_and_system_admins')
        approvers = set(preview['steps'][0]['approver_ids'])
        self.assertIn(self.u_head.id, approvers)
        self.assertIn(self.admin.id, approvers)
        self.assertNotIn(self.u_nam.id, approvers)
        self.assertNotIn(self.u_thuan.id, approvers)

    def test_17_migration_reroutes_legacy_all_admin_requests_without_guessing(self):
        rec = self._submit(self.u_emp, title='Phiếu tuyến cũ')
        legacy_admins = self.admin | self.u_nam | self.u_thuan
        internal(rec.current_step_id).write({'approver_rule': 'admin_group',
                                             'eligible_user_ids': [Command.set(legacy_admins.ids)]})
        internal(rec).write({'current_approver_ids': [Command.set(legacy_admins.ids)]})
        self.env.flush_all()
        msg_count = len(rec.sudo().message_ids)
        path = pathlib.Path(__file__).resolve().parents[1] / 'migrations' / '20.0.2.1.0' / 'post-migrate.py'
        spec = importlib.util.spec_from_file_location('tp_request_route_migration', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, '20.0.2.0.3')
        self.env.invalidate_all()
        self.assertTrue(rec.route_needs_review)
        self.assertEqual(rec.current_step_id.approver_rule, 'system_admin')
        self.assertNotIn(self.u_nam, rec.current_approver_ids)
        self.assertNotIn(self.u_thuan, rec.current_approver_ids)
        self.assertIn(self.admin, rec.current_approver_ids)
        self.assertEqual(len(rec.history_ids.filtered(lambda h: h.action == 'reroute')), 1)
        self.assertEqual(len(rec.sudo().message_ids), msg_count, 'Không gửi lại thông báo hàng loạt')
        module.migrate(self.env.cr, '20.0.2.0.3')  # idempotent
        self.env.invalidate_all()
        self.assertEqual(len(rec.history_ids.filtered(lambda h: h.action == 'reroute')), 1)
        self.assertIn(rec.id, self.env['tp.request'].with_user(self.admin)._tp_intervention_ids())
