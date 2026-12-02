# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Verification suite for REQ-BASE-PARITY-001 Wave 1 (tp_request 20.0.2.3.0)."""
import json

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRequestBaseParityWave1(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        employee_model = cls.env['hr.employee']
        sequence = employee_model._tp_code_sequence()
        cls.env.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_sequence, sequence.id, *cls.env.cr.fetchone())
        employee_model._tp_reset_code_sequence(employee_model._tp_code_floor())

        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'Parity Other Company'})
        cls.admin = cls.env.ref('base.user_admin')
        cls.env['tp.admin.delegation']._migrate_admin_full_001()
        cls.admin.sudo().write({'notification_type': 'inbox'})

        base_group = cls.env.ref('base.group_user')
        portal_group = cls.env.ref('base.group_portal')
        cls.dept_a = cls.env['hr.department'].create({'name': 'Parity Dept A', 'company_id': cls.company.id})
        cls.dept_b = cls.env['hr.department'].create({'name': 'Parity Dept B', 'company_id': cls.company.id})

        cls.u_emp = cls._user('parity.emp', 'Parity Employee', [base_group.id], cls.company.id)
        cls.u_head = cls._user('parity.head', 'Parity Head', [base_group.id], cls.company.id)
        cls.u_rev1 = cls._user('parity.r1', 'Parity Reviewer 1', [base_group.id], cls.company.id)
        cls.u_rev2 = cls._user('parity.r2', 'Parity Reviewer 2', [base_group.id], cls.company.id)
        cls.u_rev3 = cls._user('parity.r3', 'Parity Reviewer 3', [base_group.id], cls.company.id)
        cls.u_fwd = cls._user('parity.fwd', 'Parity Forward Target', [base_group.id], cls.company.id)
        cls.u_follow_def = cls._user('parity.fdef', 'Parity Default Follower', [base_group.id], cls.company.id)
        cls.u_follow_rule = cls._user('parity.frule', 'Parity Rule Follower', [base_group.id], cls.company.id)
        cls.u_outsider = cls._user('parity.out', 'Parity Other Company User', [base_group.id], cls.other_company.id)
        cls.u_locked = cls._user('parity.lock', 'Parity Locked User', [base_group.id], cls.company.id, active=False)
        cls.u_portal = cls._user('parity.portal', 'Parity Portal User', [portal_group.id], cls.company.id)

        cls.e_head = cls._emp(cls.u_head, cls.dept_a)
        cls.dept_a.write({'manager_id': cls.e_head.id})
        cls.e_emp = cls._emp(cls.u_emp, cls.dept_a, parent=cls.e_head)
        for u, dep in (
            (cls.u_rev1, cls.dept_b),
            (cls.u_rev2, cls.dept_b),
            (cls.u_rev3, cls.dept_b),
            (cls.u_fwd, cls.dept_b),
            (cls.u_follow_def, cls.dept_b),
            (cls.u_follow_rule, cls.dept_b),
        ):
            cls._emp(u, dep)

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _user(cls, login, name, group_ids, company_id, active=True):
        internal_group_id = cls.env.ref('base.group_user').id
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'password': 'parity_test_password',
            'company_id': company_id,
            'company_ids': [Command.set([company_id])],
            'group_ids': [Command.set(group_ids)],
            'notification_type': 'inbox' if internal_group_id in group_ids else 'email',
            'active': active,
        })

    @classmethod
    def _emp(cls, user, dept, parent=None):
        return cls.env['hr.employee'].create({
            'name': user.name,
            'company_id': cls.company.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'date_version': fields.Date.today(),
        })

    def _create_concurrent_type(self, code='PARITY_CONC', require_notes=False, allow_forward=True, follower_policy='requester_and_approvers'):
        res = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': code,
            'name': f'Concurrent {code}',
            'category': 'admin',
            'handler_kind': 'general',
            'require_reason': True,
            'allow_forward': allow_forward,
            'require_note_on_approve': require_notes,
            'require_note_on_forward': require_notes,
            'default_follower_user_ids': [self.u_follow_def.id],
            'follower_edit_policy': follower_policy,
            'follower_rules': [{'department_id': self.dept_a.id, 'user_ids': [self.u_follow_rule.id]}],
            'steps': [
                {
                    'name': 'Khối xét duyệt đồng thời',
                    'approver_rule': 'specific_users',
                    'approval_policy': 'all_required',
                    'approver_user_ids': [self.u_rev1.id, self.u_rev2.id, self.u_rev3.id],
                    'sla_hours': 16.0,
                },
            ],
            'publish': True,
        })
        return self.env['tp.request.type'].browse(res['id'])

    def test_01_all_required_partial_final_reject_and_config_warning(self):
        rtype = self._create_concurrent_type(code='PARITY_ALL3')
        saved = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Hồ sơ duyệt đồng thời 3 người',
            'description': 'Cần đủ 3 chữ ký đồng thuận',
        }, submit=True)
        self.assertTrue(saved['ok'])
        req = self.env['tp.request'].sudo().browse(saved['id'])
        self.assertEqual(req.approval_state, 'pending')
        self.assertEqual(len(req.current_approver_ids), 3)
        self.assertEqual(len(req.current_step_id.decision_ids), 3)

        # Reviewer 1 approves -> stays pending for rev2 & rev3
        r1 = req.with_user(self.u_rev1).action_approve_step(note='Đồng ý phần kỹ thuật', expected_version=req.version)
        self.assertEqual(r1['status'], 'partial_approved')
        self.assertEqual(req.approval_state, 'pending')
        self.assertEqual(set(req.current_approver_ids.ids), {self.u_rev2.id, self.u_rev3.id})

        # Blocking duplicate vote & requester self-approve
        with self.assertRaises(UserError):
            req.with_user(self.u_rev1).action_approve_step(note='Bỏ phiếu lại')
        with self.assertRaises(AccessError):
            req.with_user(self.u_emp).action_approve_step(note='Tự duyệt')

        # Reviewer 1 already sees request in 'handled' scope
        handled = self.env['tp.request'].with_user(self.u_rev1).tp_list_data('handled')
        self.assertTrue(any(row['id'] == req.id for row in handled['rows']))

        # Reviewer 2 approves -> still 1 left
        r2 = req.with_user(self.u_rev2).action_approve_step(note='Đồng ý dự toán', expected_version=req.version)
        self.assertEqual(r2['status'], 'partial_approved')
        self.assertEqual(req.current_approver_ids.ids, [self.u_rev3.id])

        # Reviewer 3 approves -> finishes step and approves request
        r3 = req.with_user(self.u_rev3).action_approve_step(note='Nhất trí triển khai', expected_version=req.version)
        self.assertEqual(r3['status'], 'approved')
        self.assertEqual(req.approval_state, 'approved')

        # Separate request: ONE rejection immediately rejects entire request & skips others
        saved2 = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Hồ sơ 1 người từ chối trong 3',
            'description': 'Kiểm tra từ chối đồng thời',
        }, submit=True)
        req2 = self.env['tp.request'].sudo().browse(saved2['id'])
        req2.with_user(self.u_rev1).action_approve_step(note='OK')
        req2.with_user(self.u_rev2).action_reject(reason='Không đạt yêu cầu')
        self.assertEqual(req2.approval_state, 'rejected')
        dec3 = req2.step_ids[:1].decision_ids.filtered(lambda d: d.user_id == self.u_rev3)
        self.assertEqual(dec3.decision, 'skipped')

        # Config warning when all_required has only 1 user
        single = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'PARITY_WARN1',
            'name': 'Single User All Required',
            'category': 'admin',
            'handler_kind': 'general',
            'steps': [{
                'name': 'Bước đồng thời 1 người',
                'approver_rule': 'specific_users',
                'approval_policy': 'all_required',
                'approver_user_ids': [self.u_rev1.id],
            }],
            'publish': True,
        })
        t_single = self.env['tp.request.type'].browse(single['id'])
        warnings = t_single._tp_static_config_warnings(company=self.company)
        self.assertTrue(any('1 người duyệt' in w for w in warnings), warnings)

    def test_02_forward_and_approve_forward_any_one_and_all_required(self):
        t_mgr = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'PARITY_FWD_SEQ',
            'name': 'Forward Sequential Type',
            'category': 'admin',
            'handler_kind': 'general',
            'steps': [{
                'name': 'Trưởng phòng duyệt',
                'approver_rule': 'department_manager',
                'approval_policy': 'any_one',
                'sla_hours': 16.0,
            }],
            'publish': True,
        })
        rtype = self.env['tp.request.type'].browse(t_mgr['id'])

        # 1) Forward without approving: target runs FIRST, then returns to Head
        res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id, 'title': 'Chuyển tiếp chưa duyệt', 'description': 'Cần ý kiến chuyên môn',
        }, submit=True)
        req = self.env['tp.request'].sudo().browse(res['id'])
        head_step = req.current_step_id
        with self.assertRaises(AccessError):
            req.with_user(self.u_fwd).action_approve_step(note='Chưa được chuyển')

        f_res = req.with_user(self.u_head).action_forward(
            [self.u_fwd.id], note='Nhờ kiểm tra kỹ thuật trước', approve=False, expected_version=req.version,
        )
        self.assertEqual(f_res['status'], 'forwarded')
        self.assertEqual(head_step.state, 'forwarded_next')
        self.assertEqual(req.current_step_id.approver_rule, 'forwarded_user')
        self.assertEqual(req.current_approver_ids, self.u_fwd)
        self.assertEqual(req.forward_depth, 1)

        # Target approves -> returns to Head return_step!
        req.with_user(self.u_fwd).action_approve_step(note='Kỹ thuật đạt', expected_version=req.version)
        self.assertEqual(req.approval_state, 'pending')
        self.assertEqual(req.current_approver_ids, self.u_head)
        req.with_user(self.u_head).action_approve_step(note='Thống nhất duyệt', expected_version=req.version)
        self.assertEqual(req.approval_state, 'approved')

        # 2) Security negative checks + depth limit 3 on approve_forward
        res2 = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id, 'title': 'Chấp thuận và chuyển tiếp + depth', 'description': 'Test depth & guards',
        }, submit=True)
        req2 = self.env['tp.request'].sudo().browse(res2['id'])
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_emp.id], note='Gửi lại cho người tạo')
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_head.id], note='Tự chuyển chính mình')
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_locked.id], note='Tài khoản khóa')
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_portal.id], note='Portal')
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_outsider.id], note='Khác công ty')
        with self.assertRaises(UserError):
            req2.with_user(self.u_head).action_forward([self.u_rev1.id], note='Sai version', expected_version=99999)

        # Chain 3 forwards max -> 4th blocked
        req2.with_user(self.u_head).action_forward([self.u_rev1.id], note='Lần 1', approve=True)
        req2.with_user(self.u_rev1).action_forward([self.u_rev2.id], note='Lần 2', approve=True)
        req2.with_user(self.u_rev2).action_forward([self.u_rev3.id], note='Lần 3', approve=True)
        self.assertEqual(req2.forward_depth, 3)
        with self.assertRaises(UserError):
            req2.with_user(self.u_rev3).action_forward([self.u_fwd.id], note='Lần 4 vượt hạn')

        # Target rejecting ends request cleanly
        req2.with_user(self.u_rev3).action_reject(reason='Không hợp lệ ở bước chuyển tiếp')
        self.assertEqual(req2.approval_state, 'rejected')

        # 3) Concurrent forward appends recipient into SAME all_required step
        t_conc = self._create_concurrent_type(code='PARITY_CONC_FWD')
        res3 = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_conc.id, 'title': 'Chuyển tiếp trong all_required', 'description': 'Thêm người ký cùng bước',
        }, submit=True)
        req3 = self.env['tp.request'].sudo().browse(res3['id'])
        with self.assertRaises(UserError):
            req3.with_user(self.u_rev1).action_forward([self.u_rev2.id], note='Trùng người đang chờ')
        req3.with_user(self.u_rev1).action_forward([self.u_fwd.id], note='Bổ sung ý kiến p/v', approve=True)
        self.assertEqual(set(req3.current_approver_ids.ids), {self.u_rev2.id, self.u_rev3.id, self.u_fwd.id})
        req3.with_user(self.u_rev2).action_approve_step()
        req3.with_user(self.u_rev3).action_approve_step()
        self.assertEqual(req3.approval_state, 'pending')  # still waiting forwarded u_fwd!
        req3.with_user(self.u_fwd).action_approve_step()
        self.assertEqual(req3.approval_state, 'approved')

        # 4) Attendance correction never allows forwarding
        t_att = self.env.ref('tp_request.type_attendance_correction')
        self.assertFalse(t_att.allow_forward)

    def test_03_followers_defaults_rules_edit_policies_and_readonly(self):
        t_approvers = self._create_concurrent_type(code='PARITY_FOL_APP', follower_policy='approvers_only')
        res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_approvers.id,
            'title': 'Kiểm tra luật theo dõi',
            'description': 'Mặc định + phòng ban + policy',
            'follower_user_ids': [self.u_fwd.id],
        }, submit=True)
        req = self.env['tp.request'].sudo().browse(res['id'])
        self.assertTrue({self.u_follow_def.id, self.u_follow_rule.id, self.u_fwd.id}.issubset(set(req.follower_user_ids.ids)))
        meta = json.loads(req.follower_meta_json or '{}')
        self.assertEqual(meta.get(str(self.u_follow_def.id)), 'default')
        self.assertEqual(meta.get(str(self.u_follow_rule.id)), 'rule')
        self.assertEqual(meta.get(str(self.u_fwd.id)), 'manual')

        # Follower cannot approve or return
        with self.assertRaises(AccessError):
            req.with_user(self.u_follow_rule).action_approve_step(note='Theo dõi không được duyệt')

        # Policy 'approvers_only': requester blocked post-submit; approver allowed
        with self.assertRaises(AccessError):
            req.with_user(self.u_emp).action_update_followers([self.u_follow_def.id])
        req.with_user(self.u_rev1).action_update_followers([self.u_follow_def.id, self.u_follow_rule.id])
        self.assertEqual(set(req.follower_user_ids.ids), {self.u_follow_def.id, self.u_follow_rule.id})

        # Policy 'locked': nobody allowed post-submit
        t_locked = self._create_concurrent_type(code='PARITY_FOL_LOCK', follower_policy='locked')
        res2 = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_locked.id, 'title': 'Theo dõi khóa cứng', 'description': 'Khóa sửa sau gửi',
        }, submit=True)
        req2 = self.env['tp.request'].sudo().browse(res2['id'])
        with self.assertRaises(AccessError):
            req2.with_user(self.u_rev1).action_update_followers([self.u_follow_def.id])

    def test_04_required_notes_progress_sla_and_list_row_parity(self):
        rtype = self._create_concurrent_type(code='PARITY_REQ_NOTE', require_notes=True)
        res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Kiểm tra ý kiến bắt buộc và tiến trình',
            'description': 'Theo dõi SLA thực tế',
        }, submit=True)
        req = self.env['tp.request'].sudo().browse(res['id'])

        with self.assertRaises(UserError):
            req.with_user(self.u_rev1).action_approve_step(note='   ')
        with self.assertRaises(UserError):
            req.with_user(self.u_rev1).action_forward([self.u_fwd.id], note='', approve=False)

        req.with_user(self.u_rev1).action_approve_step(note='Nhất trí chi trả đợt 1')
        detail = self.env['tp.request'].with_user(self.u_emp).tp_detail_data(req.id)
        self.assertEqual(detail['approver_progress']['total'], 3)
        self.assertEqual(detail['approver_progress']['decided'], 1)
        self.assertTrue(len(detail['approver_comments']) >= 1)
        self.assertEqual(detail['approver_comments'][0]['note'], 'Nhất trí chi trả đợt 1')
        first_member = detail['approver_progress']['steps'][0]['members'][0]
        self.assertEqual(first_member['decision'], 'approved')
        self.assertIn(first_member['time_status'], ('Trong thời hạn', 'Quá hạn'))
        self.assertGreaterEqual(first_member['actual_hours'], 0.0)

        # List filters by role + row renders approver_chain
        lst_recv = self.env['tp.request'].with_user(self.u_rev2).tp_list_data('watching', {'role': 'receiving'})
        matched = [r for r in lst_recv['rows'] if r['id'] == req.id]
        self.assertTrue(matched)
        self.assertGreaterEqual(len(matched[0]['approver_chain']), 3)
        lst_fol = self.env['tp.request'].with_user(self.u_follow_rule).tp_list_data('watching', {'role': 'following'})
        self.assertTrue(any(r['id'] == req.id for r in lst_fol['rows']))

    def test_05_catalog_14_groups_and_it_security_password_guard(self):
        # 14 BASE active groups coverage + Q6 inactive unit finance types
        for code in (
            'ADMIN_STATIONERY', 'ADMIN_PRINT_DELIVERY', 'ADMIN_VEHICLE',
            'ADMIN_DISPATCH', 'ADMIN_SEAL', 'PROJ_TASK_ASSIGN',
            'FIN_TADIC_PAYMENT', 'FIN_TANPHAT_PAYMENT', 'FIN_TACICO_PAYMENT',
        ):
            t = self.env['tp.request.type'].with_context(active_test=False).search([('code', '=', code)], limit=1)
            self.assertTrue(t, f'Missing catalog type {code}')
            self.assertFalse(t.active, f'Catalog type {code} must stay inactive until Admin activates')
            self.assertFalse(t.is_config_ready, f'Catalog type {code} awaits specific user assignment')

        dispatch = self.env['tp.request.type'].with_context(active_test=False).search([('code', '=', 'ADMIN_DISPATCH')], limit=1)
        self.assertEqual(dispatch.step_ids[:1].approval_policy, 'all_required')

        boot = self.env['tp.request'].with_user(self.u_emp).tp_create_bootstrap()
        emp_codes = {t['code'] for t in boot['types']}
        self.assertNotIn('FIN_TADIC_PAYMENT', emp_codes)
        self.assertNotIn('ADMIN_DISPATCH', emp_codes)

        # IT Help Desk blocks inline password assignment in draft save AND submit without echoing password
        it_type = self.env.ref('tp_request.type_it_support')
        bad_title = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': it_type.id,
            'title': 'Cài phần mềm pass: MySecret999',
            'it_category': 'software',
            'description': 'Hỗ trợ từ xa',
        }, submit=False)
        self.assertFalse(bad_title['ok'])
        self.assertEqual(bad_title['field_errors'][0]['id'], 'req_title')
        self.assertNotIn('MySecret999', bad_title['field_errors'][0]['message'])

        bad_desc = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': it_type.id,
            'title': 'Hỗ trợ kết nối VPN',
            'it_category': 'network',
            'description': 'UltraViewer ID 123456 mật khẩu=TopSecret!1',
        }, submit=True)
        self.assertFalse(bad_desc['ok'])
        self.assertEqual(bad_desc['field_errors'][0]['id'], 'req_description')
        self.assertNotIn('TopSecret', bad_desc['field_errors'][0]['message'])

        bad_cf = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': it_type.id,
            'title': 'Cài đặt máy in',
            'it_category': 'hardware',
            'description': 'Nhờ IT hỗ trợ qua UltraViewer',
            'custom_values': {'remote_support_id': '123456 mk: 987654'},
        }, submit=True)
        self.assertFalse(bad_cf['ok'])
        self.assertEqual(bad_cf['field_errors'][0]['id'], 'cf_remote_support_id')
        self.assertNotIn('987654', bad_cf['field_errors'][0]['message'])

        # Legitimate IT Support request without password saves & submits cleanly
        good_it = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': it_type.id,
            'title': 'Cần reset mật khẩu email công ty',
            'it_category': 'account',
            'description': 'Không đăng nhập được mail, nhờ IT cấp lại.',
            'custom_values': {'remote_support_id': 'ID 482 910 331'},
        }, submit=True)
        self.assertTrue(good_it['ok'])

    def test_06_processor_summary_dedup_policies_and_step_isolation(self):
        # 1) Create two users sharing the same display name to prove deduplication uses user_id, never name
        base_group = self.env.ref('base.group_user')
        same_name_a = self._user('parity.same.a', 'Nguyễn Trùng Tên', [base_group.id], self.company.id)
        same_name_b = self._user('parity.same.b', 'Nguyễn Trùng Tên', [base_group.id], self.company.id)

        res_any4 = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'PARITY_ANY4',
            'name': 'Any One 4 Approvers',
            'category': 'admin',
            'handler_kind': 'general',
            'require_reason': True,
            'steps': [
                {
                    'name': 'Trưởng phòng duyệt trước',
                    'approver_rule': 'department_manager',
                    'approval_policy': 'any_one',
                },
                {
                    'name': 'Hội đồng xét duyệt 4 người',
                    'approver_rule': 'specific_users',
                    'approval_policy': 'any_one',
                    'approver_user_ids': [same_name_a.id, same_name_b.id, self.u_rev1.id, self.u_rev2.id],
                },
            ],
            'publish': True,
        })
        t_seq = self.env['tp.request.type'].browse(res_any4['id'])
        saved = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_seq.id,
            'title': 'Phiếu đa bước cô lập người xử lý hiện tại',
            'description': 'Kiểm tra cô lập bước 1 và bước 2',
        }, submit=True)
        req = self.env['tp.request'].sudo().browse(saved['id'])

        # Step 1 pending -> only u_head
        row1 = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': req.code})['rows'][0]
        ps1 = row1['processor_summary']
        self.assertEqual(ps1['kind'], 'approval')
        self.assertEqual([p['user_id'] for p in ps1['people']], [self.u_head.id])
        self.assertEqual(ps1['progress_text'], '')

        # Step 1 approved by u_head -> step 2 active; step 1 u_head must NOT leak into step 2 processor_summary
        req.with_user(self.u_head).action_approve_step()
        row2 = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': req.code})['rows'][0]
        ps2 = row2['processor_summary']
        self.assertEqual(ps2['policy'], 'any_one')
        self.assertEqual(ps2['total_count'], 4)
        self.assertEqual(ps2['pending_count'], 4)
        self.assertEqual(ps2['progress_text'], 'Chờ 1 trong 4 người')
        uids2 = {p['user_id'] for p in ps2['people']}
        self.assertEqual(uids2, {same_name_a.id, same_name_b.id, self.u_rev1.id, self.u_rev2.id})
        self.assertNotIn(self.u_head.id, uids2)

        # 2) all_required partial progress counts ONLY current step & sorts pending first
        rtype_all = self._create_concurrent_type(code='PARITY_PS_ALL')
        s_all = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype_all.id,
            'title': 'Kiểm tra tiến độ đồng thuận 3 người',
            'description': 'Cần 3 chữ ký',
        }, submit=True)
        req_all = self.env['tp.request'].sudo().browse(s_all['id'])
        req_all.with_user(self.u_rev1).action_approve_step()
        row_all = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': req_all.code})['rows'][0]
        ps_all = row_all['processor_summary']
        self.assertEqual(ps_all['policy'], 'all_required')
        self.assertEqual(ps_all['approved_count'], 1)
        self.assertEqual(ps_all['pending_count'], 2)
        self.assertEqual(ps_all['total_count'], 3)
        self.assertEqual(ps_all['progress_text'], 'Đã duyệt 1/3')
        self.assertEqual(ps_all['people'][0]['status'], 'pending')
        self.assertEqual(ps_all['people'][-1]['user_id'], self.u_rev1.id)
        self.assertEqual(ps_all['people'][-1]['status'], 'approved')

        # 3) Returned -> shows requester as waiting person
        req_all.with_user(self.u_rev2).action_return('Bổ sung chứng từ')
        row_ret = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': req_all.code})['rows'][0]
        self.assertEqual(row_ret['processor_summary']['kind'], 'returned')
        self.assertEqual([p['user_id'] for p in row_ret['processor_summary']['people']], [self.u_emp.id])

        # 4) Execution phase -> lists executors, Completed -> clean done state
        t_exec_res = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'PARITY_PS_EXEC',
            'name': 'Type With Execution',
            'category': 'equipment_it',
            'handler_kind': 'general',
            'require_reason': True,
            'requires_execution': True,
            'executor_mode': 'specific_users',
            'executor_user_ids': [self.u_rev3.id, self.u_fwd.id],
            'steps': [{'name': 'Duyệt', 'approver_rule': 'specific_users', 'approval_policy': 'any_one', 'approver_user_ids': [self.u_rev1.id]}],
            'publish': True,
        })
        s_exec = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_exec_res['id'], 'title': 'Yêu cầu có bước thực hiện', 'description': 'Test execution summary',
        }, submit=True)
        req_exec = self.env['tp.request'].sudo().browse(s_exec['id'])
        req_exec.with_user(self.u_rev1).action_approve_step()
        row_exec = self.env['tp.request'].with_user(self.u_rev3).tp_list_data('to_execute', {'search': req_exec.code})['rows'][0]
        self.assertEqual(row_exec['processor_summary']['kind'], 'execution')
        self.assertEqual(row_exec['processor_summary']['total_count'], 2)
        self.assertEqual(row_exec['processor_summary']['progress_text'], 'Chờ 1 trong 2 người')
        req_exec.with_user(self.u_rev3).action_start_execution()
        req_exec.with_user(self.u_rev3).action_complete_execution('Đã xong thực hiện')
        row_done = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': req_exec.code})['rows'][0]
        self.assertEqual(row_done['processor_summary']['kind'], 'done')
        self.assertEqual(row_done['processor_summary']['people'], [])

        # 5) Locked / archived last approver raises missing_assignee flag
        t_lock_res = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'PARITY_PS_LOCK',
            'name': 'Single Approver Type',
            'category': 'admin',
            'handler_kind': 'general',
            'require_reason': True,
            'steps': [{'name': 'Duyệt', 'approver_rule': 'specific_users', 'approval_policy': 'any_one', 'approver_user_ids': [self.u_fwd.id]}],
            'publish': True,
        })
        u_temp = self._user('parity.temp.arch', 'Người Sắp Khóa', [base_group.id], self.company.id)
        self.env['tp.request.type'].browse(t_lock_res['id']).step_ids[:1].sudo().write({'approver_user_ids': [Command.set([u_temp.id])]})
        s_lock = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': t_lock_res['id'], 'title': 'Kiểm tra tài khoản duyệt bị khóa', 'description': 'Lock test',
        }, submit=True)
        u_temp.sudo().write({'active': False})
        row_lock = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'search': s_lock['code']})['rows'][0]
        self.assertTrue(row_lock['processor_summary']['missing_assignee'])
        self.assertEqual(row_lock['processor_summary']['progress_text'], 'Chưa có người duyệt hợp lệ')

        # 6) Company ACL and monitor-scope RBAC preserved with prefetch batching
        with self.assertRaises(AccessError):
            self.env['tp.request'].with_user(self.u_outsider).tp_list_data('monitor', {})
        outsider_rows = self.env['tp.request'].with_user(self.u_outsider).tp_list_data('watching', {})['rows']
        self.assertFalse(any(r['id'] in (req.id, req_all.id, req_exec.id) for r in outsider_rows))
