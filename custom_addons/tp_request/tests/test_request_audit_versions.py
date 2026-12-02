# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import json

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'tp_request')
class TestTpRequestAuditVersions(TransactionCase):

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
        cls.Type = cls.env['tp.request.type']
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        group_user = cls.env.ref('base.group_user')
        tp_user = cls.env.ref('tp_core.group_user')
        cls.u_emp = Users.create({
            'name': 'Audit Employee',
            'login': 'audit_emp@test.local',
            'email': 'audit_emp@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id, tp_user.id])],
        })
        cls.u_mgr = Users.create({
            'name': 'Audit Manager',
            'login': 'audit_mgr@test.local',
            'email': 'audit_mgr@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.u_other = Users.create({
            'name': 'Audit Outsider',
            'login': 'audit_other@test.local',
            'email': 'audit_other@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.u_follow = Users.create({
            'name': 'Audit Follower',
            'login': 'audit_follow@test.local',
            'email': 'audit_follow@test.local',
            'company_id': cls.company.id,
            'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([group_user.id])],
        })
        cls.dept = cls.env['hr.department'].create({
            'name': 'Audit Dept',
            'company_id': cls.company.id,
        })
        cls.emp_mgr = cls.env['hr.employee'].create({
            'name': 'Audit Manager',
            'user_id': cls.u_mgr.id,
            'department_id': cls.dept.id,
            'company_id': cls.company.id,
        })
        cls.dept.manager_id = cls.emp_mgr
        cls.emp_self = cls.env['hr.employee'].create({
            'name': 'Audit Employee',
            'user_id': cls.u_emp.id,
            'department_id': cls.dept.id,
            'parent_id': cls.emp_mgr.id,
            'company_id': cls.company.id,
        })
        cls.proj_secret = cls.env['project.project'].create({
            'name': 'Secret Infra Project',
            'company_id': cls.company.id,
            'tp_code': 'AUDIT-SEC-01',
            'privacy_visibility': 'followers',
            'user_id': cls.u_emp.id,
            'tp_managed': True,
        })
        cls.env['tp.project.assignment'].sudo().create({
            'project_id': cls.proj_secret.id,
            'user_id': cls.u_emp.id,
            'role': 'reader',
            'active': True,
        })
        cls.rtype = cls.Type.create({
            'code': 'AUDIT_TEST',
            'name': 'Đề xuất kiểm toán',
            'category': 'admin',
            'handler_kind': 'expense_advance',
            'show_project_field': True,
            'sla_hours': 12.0,
            'step_ids': [Command.create({
                'sequence': 10,
                'name': 'Quản lý duyệt',
                'approver_rule': 'specific_users',
                'approver_user_ids': [Command.set([cls.u_mgr.id])],
            })],
            'field_ids': [Command.create({
                'code': 'vendor_name',
                'label': 'Nhà cung cấp',
                'field_type': 'char',
                'sequence': 10,
            })],
        })

    def test_01_field_audit_versions_compare_and_redaction(self):
        """Field edits record before/after diffs without no-op spam, preserve versions on resubmit, and redact secrets."""
        req = self.Request.with_user(self.u_emp).create({
            'title': 'Mua thiết bị đợt 1',
            'type_id': self.rtype.id,
            'description': 'Mô tả ban đầu',
            'requested_amount': 1500000.0,
            'custom_values_json': json.dumps({'vendor_name': 'NCC A'}),
        })
        self.assertEqual(req.content_version, 1)
        self.assertEqual(req.submission_cycle, 0)

        # Unsubmitted draft edit logs exact field diff and allows draft unlink semantics check (no spurious submit bump)
        req.with_user(self.u_emp).write({
            'title': 'Mua thiết bị đợt 1 (sửa)',
            'requested_amount': 2000000.0,
            'custom_values_json': json.dumps({'vendor_name': 'NCC B'}),
        })
        self.assertEqual(req.content_version, 2)
        upd_hist = req.history_ids.filtered(lambda h: h.action == 'update')[:1]
        self.assertTrue(upd_hist)
        changed_fields = set(upd_hist.change_ids.mapped('field_name'))
        self.assertEqual(changed_fields, {'title', 'requested_amount', 'custom.vendor_name'})

        # No-op write emits ZERO new history rows
        hist_count_before = len(req.history_ids)
        req.with_user(self.u_emp).write({'title': 'Mua thiết bị đợt 1 (sửa)'})
        self.assertEqual(len(req.history_ids), hist_count_before)

        # Inline password text is redacted safely in audit log
        req.with_user(self.u_emp).write({'description': 'Thông tin pass=SecretPass999 cần ẩn'})
        latest_ch = req.history_ids[0].change_ids[:1]
        self.assertNotIn('SecretPass999', latest_ch.new_display or '')
        self.assertIn('đã được ẩn', latest_ch.new_display or '')

        # Submit creates immutable v1 snapshot in cycle 1
        req.with_user(self.u_emp).action_submit(expected_version=req.version)
        self.assertEqual(req.submission_cycle, 1)
        self.assertEqual(len(req.version_ids), 1)
        v1 = req.version_ids[0]
        self.assertEqual(v1.version_kind, 'submit')
        self.assertEqual(v1.submission_cycle, 1)

        # Manager returns, employee revises, follower updated, resubmits -> creates v2 cycle 2
        req.with_user(self.u_mgr).action_return(reason='Tăng hạn mức', expected_version=req.version)
        req.with_user(self.u_emp).write({
            'requested_amount': 2500000.0,
            'project_id': self.proj_secret.id,
        })
        req.with_user(self.u_emp).action_update_followers([self.u_follow.id])
        fol_hist = req.history_ids.filtered(lambda h: h.action == 'follower_update')[:1]
        self.assertTrue(fol_hist)
        self.assertIn(self.u_follow.name, fol_hist.change_ids[0].added_display or '')

        req.with_user(self.u_emp).action_submit(expected_version=req.version)
        self.assertEqual(req.submission_cycle, 2)
        self.assertEqual(len(req.version_ids), 2)

        v_old = req.version_ids.sorted('id')[0]
        v_new = req.version_ids.sorted('id')[1]
        cmp = self.Request.with_user(self.u_emp).tp_compare_versions(req.id, f'v:{v_old.id}', f'v:{v_new.id}')
        diff_by_key = {d['key']: d for d in cmp['diffs']}
        self.assertEqual(diff_by_key['requested_amount']['status'], 'changed')
        self.assertEqual(diff_by_key['project_id']['status'], 'changed')

        # Outsider/follower without money/project access sees masked sensitive amounts & projects!
        detail_f = self.Request.with_user(self.u_follow).tp_detail_data(req.id)
        f_proj_diffs = [
            c for h in detail_f['history'] for c in (h.get('changes') or [])
            if c['field_name'] == 'project_id'
        ]
        self.assertTrue(any('giới hạn quyền xem' in c['new_display'] for c in f_proj_diffs))
        f_money_diffs = [
            c for h in detail_f['history'] for c in (h.get('changes') or [])
            if c['field_name'] == 'requested_amount'
        ]
        self.assertTrue(any('Đã ẩn' in c['new_display'] for c in f_money_diffs))

        # Immutability: even admin/sudo cannot alter or delete history, change lines, or versions
        with self.assertRaises(AccessError):
            v1.write({'title_snap': 'Tampered'})
        with self.assertRaises(AccessError):
            v1.unlink()
        with self.assertRaises(AccessError):
            upd_hist.write({'note': 'Tampered'})
        with self.assertRaises(AccessError):
            upd_hist.change_ids[0].write({'new_display': 'Tampered'})
        with self.assertRaises(AccessError):
            upd_hist.change_ids[0].unlink()

    def test_02_type_config_history_audit(self):
        """Admin edits, publishes and toggles on tp.request.type log immutable type history."""
        res = self.Request.tp_admin_save_type({
            'id': self.rtype.id,
            'code': self.rtype.code,
            'name': 'Đề xuất kiểm toán v2',
            'category': 'finance',
            'sla_hours': 16.0,
            'steps': [{
                'sequence': 10,
                'name': 'Quản lý duyệt',
                'approver_rule': 'specific_users',
                'approver_user_ids': [self.u_mgr.id],
            }],
            'publish': True,
        })
        self.assertTrue(res['ok'])
        self.assertTrue(self.rtype.history_ids)
        th = self.rtype.history_ids[0]
        self.assertEqual(th.action, 'publish')
        with self.assertRaises(AccessError):
            th.write({'note': 'Tamper config'})
        with self.assertRaises(AccessError):
            th.unlink()
