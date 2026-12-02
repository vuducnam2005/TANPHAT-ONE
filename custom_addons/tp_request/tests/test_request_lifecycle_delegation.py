# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'tp_request')
class TestTpRequestLifecycleDelegation(TransactionCase):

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
        cls.env['tp.admin.delegation']._migrate_admin_full_001()

        cls.company = cls.env.company
        cls.Request = cls.env['tp.request']
        cls.Delegation = cls.env['tp.request.delegation']
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('base.group_user')
        tp_user = cls.env.ref('tp_core.group_user')
        cls.u_orig_admin = cls.env.ref('base.user_admin')
        cls.u_orig_admin.sudo().write({'notification_type': 'inbox'})
        cls.u_del_admin = Users.create({
            'name': 'LC Del Admin',
            'login': 'lc_del_admin@test.local',
            'email': 'lc_del_admin@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.env['tp.admin.delegation'].with_user(cls.u_orig_admin)._change(
            cls.u_del_admin, cls.company, 'grant', 'Test delegated full admin grant',
        )
        cls.u_emp = Users.create({
            'name': 'LC Employee',
            'login': 'lc_emp@test.local',
            'email': 'lc_emp@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id, tp_user.id])],
        })
        cls.u_head = Users.create({
            'name': 'LC Head',
            'login': 'lc_head@test.local',
            'email': 'lc_head@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.u_b = Users.create({
            'name': 'LC Delegate B',
            'login': 'lc_b@test.local',
            'email': 'lc_b@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.u_c = Users.create({
            'name': 'LC Reviewer C',
            'login': 'lc_c@test.local',
            'email': 'lc_c@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })

        cls.dept = cls.env['hr.department'].create({'name': 'LC Dept', 'company_id': cls.company.id})
        cls.e_head = cls.env['hr.employee'].create({'name': 'LC Head', 'user_id': cls.u_head.id, 'department_id': cls.dept.id, 'company_id': cls.company.id})
        cls.dept.manager_id = cls.e_head
        for u in (cls.u_emp, cls.u_b, cls.u_c):
            cls.env['hr.employee'].create({'name': u.name, 'user_id': u.id, 'department_id': cls.dept.id, 'parent_id': cls.e_head.id, 'company_id': cls.company.id})

        cls.rtype_2step = cls.env['tp.request.type'].create({
            'code': 'LC_2STEP',
            'name': 'LC 2 bước chuẩn',
            'category': 'admin',
            'handler_kind': 'general',
            'requires_execution': True,
            'executor_mode': 'specific_users',
            'executor_user_ids': [Command.set([cls.u_c.id])],
            'step_ids': [
                Command.create({'sequence': 10, 'name': 'Trưởng phòng duyệt', 'approver_rule': 'department_manager'}),
                Command.create({'sequence': 20, 'name': 'Admin duyệt', 'approver_rule': 'admin_group'}),
            ],
        })
        cls.rtype_all_req = cls.env['tp.request.type'].create({
            'code': 'LC_ALLREQ',
            'name': 'LC Đồng thuận nhiều người',
            'category': 'admin',
            'handler_kind': 'general',
            'step_ids': [Command.create({
                'sequence': 10,
                'name': 'Ban đánh giá',
                'approver_rule': 'specific_users',
                'approval_policy': 'all_required',
                'approver_user_ids': [Command.set([cls.u_head.id, cls.u_c.id])],
            })],
        })

    def test_01_recall_duplicate_invalidate_archive_guards(self):
        """Test recall-to-draft before decision, block after partial approval, duplicate, invalidate, and archive."""
        # A) Recall-to-draft works BEFORE any approver decides; blocked AFTER partial approval
        req = self.Request.with_user(self.u_emp).create({
            'title': 'LC Recall Test',
            'type_id': self.rtype_all_req.id,
            'description': 'Ban đầu',
        })
        req.with_user(self.u_emp).action_submit(expected_version=req.version)
        self.assertEqual(req.approval_state, 'pending')
        req.with_user(self.u_emp).action_recall_to_draft(reason='Sửa lại tiêu đề', expected_version=req.version)
        self.assertEqual(req.approval_state, 'draft')
        self.assertTrue(req.version_ids.filtered(lambda v: v.version_kind == 'recall'))

        # Resubmit and record partial approval from u_head -> now recall_to_draft MUST be blocked!
        req.with_user(self.u_emp).write({'title': 'LC Recall Test v2'})
        req.with_user(self.u_emp).action_submit(expected_version=req.version)
        self.assertEqual(req.submission_cycle, 2)
        req.with_user(self.u_head).action_approve_step(note='Head OK', expected_version=req.version)
        with self.assertRaises(UserError):
            req.with_user(self.u_emp).action_recall_to_draft(reason='Quá muộn', expected_version=req.version)

        # Complete approval from u_c
        req.with_user(self.u_c).action_approve_step(note='C OK', expected_version=req.version)
        self.assertEqual(req.approval_state, 'approved')

        # B) Duplicate from approved creates clean draft belonging to caller with ZERO old decisions/history
        dup_id = req.with_user(self.u_emp).action_duplicate_request()
        dup = self.Request.with_user(self.u_emp).browse(dup_id)
        self.assertEqual(dup.approval_state, 'draft')
        self.assertEqual(dup.source_request_id, req)
        self.assertFalse(dup.step_ids)
        self.assertEqual(dup.submission_cycle, 0)

        # Archive blocked on active non-terminal execution request
        req2 = self.Request.with_user(self.u_emp).create({
            'title': 'LC Invalidate & Archive',
            'type_id': self.rtype_2step.id,
            'description': 'Thực hiện sau duyệt',
        })
        req2.with_user(self.u_emp).action_submit(expected_version=req2.version)
        req2.with_user(self.u_head).action_approve_step(admin_user_ids=[self.u_del_admin.id], expected_version=req2.version)
        req2.with_user(self.u_del_admin).action_approve_step(expected_version=req2.version)
        self.assertEqual(req2.approval_state, 'approved')
        self.assertEqual(req2.execution_state, 'pending')

        # Cannot archive while execution_state == 'pending'
        with self.assertRaises(UserError):
            req2.with_user(self.u_emp).action_archive_request()

        # C) Delegated admin or normal user CANNOT invalidate; only Original Admin with mandatory reason!
        with self.assertRaises(AccessError):
            req2.with_user(self.u_del_admin).action_invalidate(reason='Thử', expected_version=req2.version)
        with self.assertRaises(UserError):
            req2.with_user(self.u_orig_admin).action_invalidate(reason='   ', expected_version=req2.version)

        # Invalidate approved request before execution completes -> transitions cleanly preserving history
        req2.with_user(self.u_orig_admin).action_invalidate(reason='Hủy chủ trương', expected_version=req2.version)
        self.assertEqual(req2.approval_state, 'invalidated')
        self.assertTrue(req2.step_ids.filtered(lambda s: s.state == 'approved'))

        # Archived invalidated request disappears from active mine tab and appears in archived tab
        req2.with_user(self.u_emp).action_archive_request(reason='Đưa vào lưu trữ')
        self.assertTrue(req2.is_archived)
        active_mine = self.Request.with_user(self.u_emp).tp_list_data('mine', {'tab': 'all'})
        self.assertNotIn(req2.id, [r['id'] for r in active_mine['rows']])
        arch_mine = self.Request.with_user(self.u_emp).tp_list_data('mine', {'tab': 'archived'})
        self.assertIn(req2.id, [r['id'] for r in arch_mine['rows']])

        req2.with_user(self.u_emp).action_unarchive_request()
        self.assertFalse(req2.is_archived)

        # D) Execution DONE blocks invalidation!
        req.with_user(self.u_orig_admin).action_invalidate(reason='Thử vô hiệu hóa khi đã duyệt', expected_version=req.version)
        self.assertEqual(req.approval_state, 'invalidated')
        req3 = self.Request.with_user(self.u_emp).create({'title': 'LC Done Exec', 'type_id': self.rtype_2step.id, 'description': 'Xong'})
        req3.with_user(self.u_emp).action_submit(expected_version=req3.version)
        req3.with_user(self.u_head).action_approve_step(admin_user_ids=[self.u_del_admin.id], expected_version=req3.version)
        req3.with_user(self.u_del_admin).action_approve_step(expected_version=req3.version)
        req3.with_user(self.u_c).action_complete_execution(result_note='Đã thực hiện xong', expected_version=req3.version)
        with self.assertRaises(UserError):
            req3.with_user(self.u_orig_admin).action_invalidate(reason='Không cho void sau done', expected_version=req3.version)

    def test_02_temporary_delegation_security_quorum_and_expiry(self):
        """Verify temporary delegation scopes, admin-step block for non-admin, no chaining, single-seat quorum, and live expiry."""
        now = fields.Datetime.now()
        groups_before = set(self.u_b.all_group_ids.ids)

        # Self-delegation rejected
        with self.assertRaises(ValidationError):
            self.Delegation.with_user(self.u_head).create({
                'delegator_id': self.u_head.id, 'delegate_id': self.u_head.id,
                'company_id': self.company.id, 'date_from': now - timedelta(hours=1), 'date_to': now + timedelta(days=2),
                'reason': 'Tự ủy quyền',
            })

        # Create active delegation Head -> Delegate B (MUST NEVER elevate B's res.groups or HR title!)
        del_rec = self.Delegation.with_user(self.u_head).create({
            'delegator_id': self.u_head.id,
            'delegate_id': self.u_b.id,
            'company_id': self.company.id,
            'scope_mode': 'all_permitted',
            'date_from': now - timedelta(hours=1),
            'date_to': now + timedelta(days=2),
            'reason': 'Đi công tác 2 ngày',
        })
        self.assertEqual(set(self.u_b.all_group_ids.ids), groups_before)
        self.assertEqual(self.dept.manager_id, self.e_head)

        # Request on 2step arrives at Head -> B sees it under to_approve -> delegated and can approve step 1!
        req = self.Request.with_user(self.u_emp).create({
            'title': 'LC Delegated Req', 'type_id': self.rtype_2step.id, 'description': 'Test delegation',
        })
        req.with_user(self.u_emp).action_submit(expected_version=req.version)
        b_list = self.Request.with_user(self.u_b).tp_list_data('to_approve', {'tab': 'delegated'})
        self.assertIn(req.id, [r['id'] for r in b_list['rows']])

        # Chaining: if B also delegates to C, C CANNOT execute A's delegation!
        self.Delegation.with_user(self.u_b).create({
            'delegator_id': self.u_b.id, 'delegate_id': self.u_c.id, 'company_id': self.company.id,
            'scope_mode': 'all_permitted', 'date_from': now - timedelta(hours=1), 'date_to': now + timedelta(days=1),
            'reason': 'Thử nối tiếp',
        })
        with self.assertRaises(AccessError):
            req.with_user(self.u_c).action_approve_step(admin_user_ids=[self.u_del_admin.id], expected_version=req.version)

        # B approves step 1 on behalf of Head, choosing u_del_admin for step 2
        res = req.with_user(self.u_b).action_approve_step(
            note='B duyệt thay mặt trưởng phòng',
            admin_user_ids=[self.u_del_admin.id],
            expected_version=req.version,
        )
        self.assertEqual(res['status'], 'next_step')
        step1 = req.step_ids.sorted('sequence')[0]
        dec1 = step1.decision_ids.filtered(lambda d: d.user_id == self.u_head)
        self.assertEqual(dec1.acted_by_id, self.u_b)
        self.assertEqual(dec1.acting_for_user_id, self.u_head)
        self.assertEqual(dec1.delegation_id, del_rec)

        # Non-admin delegate B CANNOT approve admin-level step 2 even if Del Admin delegates all_permitted to B!
        self.Delegation.with_user(self.u_del_admin).create({
            'delegator_id': self.u_del_admin.id, 'delegate_id': self.u_b.id, 'company_id': self.company.id,
            'scope_mode': 'all_permitted', 'date_from': now - timedelta(hours=1), 'date_to': now + timedelta(days=1),
            'reason': 'Thử ủy quyền admin cho nhân viên',
        })
        with self.assertRaises(AccessError):
            req.with_user(self.u_b).action_approve_step(note='Nhân viên thử duyệt bước admin', expected_version=req.version)

        # Single-seat guarantee on all_required [u_head, u_c]: B votes for u_head -> ONLY 1 seat decided!
        req_ar = self.Request.with_user(self.u_emp).create({
            'title': 'LC AllRequired Delegation', 'type_id': self.rtype_all_req.id, 'description': 'Quorum check',
        })
        req_ar.with_user(self.u_emp).action_submit(expected_version=req_ar.version)
        res_ar = req_ar.with_user(self.u_b).action_approve_step(note='B duyệt thay Head', expected_version=req_ar.version)
        self.assertEqual(res_ar['status'], 'partial_approved')
        self.assertEqual(req_ar.approval_state, 'pending')
        # Head CANNOT cast a second vote on their already-decided seat!
        with self.assertRaises(UserError):
            req_ar.with_user(self.u_head).action_approve_step(note='Head thử duyệt lại', expected_version=req_ar.version)
        # C cannot impersonate Head anyway and completes step cleanly as C
        req_ar.with_user(self.u_c).action_approve_step(note='C duyệt nốt', expected_version=req_ar.version)
        self.assertEqual(req_ar.approval_state, 'approved')

        # Live Revocation / Expiry blocks pending unacted access IMMEDIATELY without touching already-decided history
        req_rev = self.Request.with_user(self.u_emp).create({
            'title': 'LC Revoke Guard', 'type_id': self.rtype_2step.id, 'description': 'Revoke check',
        })
        req_rev.with_user(self.u_emp).action_submit(expected_version=req_rev.version)
        self.Request.with_user(self.u_b).browse(req_rev.id).check_access('read')
        del_rec.with_user(self.u_head).action_revoke(reason='Về văn phòng sớm')
        # B immediately loses read and approval access to unacted pending req_rev!
        with self.assertRaises(AccessError):
            self.Request.with_user(self.u_b).browse(req_rev.id).check_access('read')
        with self.assertRaises(AccessError):
            req_rev.with_user(self.u_b).action_approve_step(admin_user_ids=[self.u_del_admin.id], expected_version=req_rev.version)
        # Historical acted req remains intact with delegation reference!
        self.assertEqual(dec1.delegation_id, del_rec)

        # RPC tp_save_delegation handles HTML5 datetime-local 'YYYY-MM-DDTHH:MM' in Asia/Ho_Chi_Minh -> UTC
        saved_rpc = self.Delegation.with_user(self.u_head).tp_save_delegation({
            'delegate_id': self.u_c.id,
            'scope_mode': 'all_permitted',
            'date_from': '2026-12-10T08:30',
            'date_to': '2026-12-12T17:30',
            'reason': 'Test RPC datetime-local parsing',
        })
        saved_rec = self.Delegation.browse(saved_rpc['delegation']['id'])
        self.assertEqual(saved_rec.delegate_id, self.u_c)
        self.assertEqual(saved_rec.date_from.strftime('%Y-%m-%d %H:%M:%S'), '2026-12-10 01:30:00')
