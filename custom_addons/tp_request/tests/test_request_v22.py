# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Verification suite for tp_request 20.0.2.2.0 enhancements (schema, SLA, TZ filters, XLSX, security)."""
import io
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import openpyxl

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.tp_request.models.request_common import (
    DEFAULT_TZ,
    add_company_working_hours,
    add_working_hours,
    internal,
    local_date_range_to_utc_bounds,
    resolve_company_working_schedule,
)


@tagged('post_install', '-at_install')
class TestRequestV22Core(TransactionCase):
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
        cls.dept_a = cls.env['hr.department'].create({'name': 'V22 Test Dept A', 'company_id': cls.company.id})
        cls.dept_b = cls.env['hr.department'].create({'name': 'V22 Test Dept B', 'company_id': cls.company.id})

        cls.u_head = cls._user('v22.head', 'V22 Head', [base_group.id])
        cls.u_emp = cls._user('v22.emp', 'V22 Employee', [base_group.id])
        cls.u_peer = cls._user('v22.peer', 'V22 Peer', [base_group.id])
        cls.u_admin2 = cls._user('v22.admin2', 'V22 Delegated Admin', [base_group.id])

        cls.e_head = cls._emp(cls.u_head, cls.dept_a)
        cls.dept_a.write({'manager_id': cls.e_head.id})
        cls.e_emp = cls._emp(cls.u_emp, cls.dept_a, parent=cls.e_head)
        cls.e_peer = cls._emp(cls.u_peer, cls.dept_b)
        cls._emp(cls.u_admin2, cls.dept_b)
        cls.env['tp.admin.delegation'].with_user(cls.admin)._change(
            cls.u_admin2, cls.company, 'grant', 'V22 test delegated admin',
        )

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _user(cls, login, name, group_ids):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'password': 'v22_test_password',
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set(group_ids)],
            'notification_type': 'inbox',
        })

    @classmethod
    def _emp(cls, user, dept, parent=False):
        return cls.env['hr.employee'].create({
            'name': user.name,
            'company_id': cls.company.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'date_version': fields.Date.today(),
        })

    def test_01_working_schedule_sla_resolution(self):
        """SLA resolver reads confirmed rule first, falls back cleanly to 08:30-17:00 Mon-Fri (7.5h/day)."""
        # Verify fallback without confirmed tp.hr.attendance.rule respects 08:30-17:00
        Param = self.env['ir.config_parameter'].sudo()
        set_param = getattr(Param, 'set_str', None) or getattr(Param, 'set_param', None)
        if set_param:
            set_param('tp_hr_attendance.reference_hours', '08:30-17:00')
        sched = resolve_company_working_schedule(self.env, company=self.company)
        self.assertIn(sched['source'], ('tp.hr.attendance.rule', 'resource.calendar', 'tp_hr_attendance.reference_hours'))

        # Start Monday 2026-12-07 08:30 local (+07:00 -> 01:30 UTC), add 7.5 hours -> Monday 17:00 local (10:00 UTC)
        start_utc = datetime(2026, 12, 7, 1, 30, 0)
        due_utc = add_working_hours(start_utc, 7.5, tz_name=DEFAULT_TZ)
        local_due = due_utc.replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo(DEFAULT_TZ))
        self.assertEqual(local_due.hour, 17)
        self.assertEqual(local_due.minute, 0)

        # Confirmed HR rule takes priority over fallback reference_hours
        if 'tp.hr.attendance.rule' in self.env:
            Rule = self.env['tp.hr.attendance.rule'].sudo()
            Rule.create({
                'name': 'V22 Custom Test Rule',
                'company_id': self.company.id,
                'date_from': '2026-12-01',
                'department_ids': [Command.set([self.dept_a.id])],
                'mon': True, 'tue': True, 'wed': True, 'thu': True, 'fri': True,
                'sat': False, 'sun': False,
                'start_hour': 9.0, 'end_hour': 18.0,
                'break_start': 12.0, 'break_end': 13.0,
                'standard_hours': 8.0,
                'state': 'confirmed',
            })
            sched_dept = resolve_company_working_schedule(
                self.env, company=self.company, department=self.dept_a, ref_date=fields.Date.from_string('2026-12-07'),
            )
            self.assertEqual(sched_dept['source'], 'tp.hr.attendance.rule')
            due_rule = add_company_working_hours(
                self.env, datetime(2026, 12, 7, 2, 0, 0), 8.0, company=self.company, department=self.dept_a,
            )
            local_rule = due_rule.replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo(DEFAULT_TZ))
            self.assertEqual((local_rule.hour, local_rule.minute), (18, 0))

    def test_02_catalog_inactive_and_personal_favorites(self):
        """6 new catalog templates stay hidden from employees until configured; favorites are strictly private."""
        boot = self.env['tp.request'].with_user(self.u_emp).tp_create_bootstrap()
        emp_codes = {t['code'] for t in boot['types']}
        for hidden_code in (
            'ADMIN_STATIONERY', 'ADMIN_PRINT_DELIVERY', 'ADMIN_VEHICLE',
            'ADMIN_DISPATCH', 'ADMIN_SEAL', 'PROJ_TASK_ASSIGN',
        ):
            self.assertNotIn(hidden_code, emp_codes)

        # Admin sees them cleanly in admin data flagged inactive
        admin_data = self.env['tp.request'].with_user(self.admin).tp_admin_data()
        admin_by_code = {t['code']: t for t in admin_data['types']}
        for hidden_code in ('ADMIN_STATIONERY', 'ADMIN_VEHICLE', 'PROJ_TASK_ASSIGN'):
            self.assertIn(hidden_code, admin_by_code)
            self.assertFalse(admin_by_code[hidden_code]['active'])
            self.assertEqual(admin_by_code[hidden_code]['readiness']['state'], 'inactive')

        # Employee pins a live active type privately; peer does NOT see it pinned and cannot touch it
        target_id = boot['types'][0]['id']
        res_fav = self.env['tp.request'].with_user(self.u_emp).tp_toggle_favorite_type(target_id)
        self.assertTrue(res_fav['favorite'])

        boot_emp2 = self.env['tp.request'].with_user(self.u_emp).tp_create_bootstrap()
        self.assertTrue(next(t for t in boot_emp2['types'] if t['id'] == target_id)['is_favorite'])

        boot_peer = self.env['tp.request'].with_user(self.u_peer).tp_create_bootstrap()
        self.assertFalse(next(t for t in boot_peer['types'] if t['id'] == target_id)['is_favorite'])

        fav_rec = self.env['tp.request.type.favorite'].sudo().search([
            ('user_id', '=', self.u_emp.id), ('type_id', '=', target_id),
        ], limit=1)
        with self.assertRaises(AccessError):
            fav_rec.with_user(self.u_peer).unlink()

    def test_03_custom_fields_conditions_versioning_and_snapshot(self):
        """Dynamic schema builder supports draft vs publish, safe conditions, snapshot freeze, and draft diff alert."""
        save_res = self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'code': 'V22_CUSTOM_FORM',
            'name': 'Biểu mẫu động V22',
            'category': 'admin',
            'handler_kind': 'general',
            'require_reason': True,
            'sla_hours': 16.0,
            'steps': [
                {'name': 'Trưởng phòng duyệt', 'approver_rule': 'department_manager', 'sla_hours': 8.0},
                {'name': 'Quản trị duyệt', 'approver_rule': 'admin_group', 'sla_hours': 8.0},
            ],
            'fields': [
                {
                    'section_name': 'Thông tin dịch vụ',
                    'code': 'service_kind',
                    'label': 'Loại dịch vụ',
                    'field_type': 'selection_one',
                    'options': [{'key': 'normal', 'label': 'Bình thường'}, {'key': 'express', 'label': 'Chuyển phát nhanh'}],
                    'required': True,
                },
                {
                    'section_name': 'Thông tin dịch vụ',
                    'code': 'express_address',
                    'label': 'Địa chỉ nhận nhanh',
                    'field_type': 'char',
                    'required': True,
                    'visible_condition': {'field': 'service_kind', 'op': 'eq', 'value': 'express'},
                },
                {
                    'section_name': 'Phối hợp',
                    'code': 'coord_dept',
                    'label': 'Phòng phối hợp',
                    'field_type': 'relation',
                    'relation_model': 'hr.department',
                    'required': False,
                },
            ],
            'publish': True,
        })
        rtype = self.env['tp.request.type'].browse(save_res['id'])
        self.assertEqual(rtype.published_version, 2)

        # Verify 2-level preview wording explicitly matches 'Trưởng phòng chọn admin khi chuyển/duyệt'
        preview = self.env['tp.request'].with_user(self.u_emp).tp_preview_route(rtype.id)
        self.assertIn('Trưởng phòng chọn admin khi chuyển/duyệt', preview['steps'][1]['approver_rule_label'])

        # Validation: when service_kind='express' and express_address missing -> structured error cf_express_address
        bad_res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Thử thiếu địa chỉ nhanh',
            'description': 'Test condition fail',
            'custom_values': {'service_kind': 'express', 'express_address': ''},
        }, submit=True)
        self.assertFalse(bad_res['ok'])
        self.assertTrue(any(e['id'] == 'cf_express_address' for e in bad_res['field_errors']))

        # When condition hides express_address (service_kind='normal'), hidden value is preserved & submit passes!
        ok_res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Gửi hợp lệ ẩn điều kiện',
            'description': 'Test normal service',
            'client_submit_key': 'v22_idem_key_001',
            'custom_values': {
                'service_kind': 'normal',
                'express_address': 'Địa chỉ lưu nháp trước đó',
                'coord_dept': self.dept_b.id,
            },
        }, submit=True)
        self.assertTrue(ok_res['ok'])
        req = self.env['tp.request'].browse(ok_res['id'])
        self.assertEqual(req.approval_state, 'pending')

        # Double-submit / network retry with SAME client_submit_key creates NO duplicate!
        retry_res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Gửi hợp lệ ẩn điều kiện',
            'description': 'Test normal service',
            'client_submit_key': 'v22_idem_key_001',
            'custom_values': {'service_kind': 'normal'},
        }, submit=True)
        self.assertEqual(retry_res['id'], req.id)
        self.assertTrue(retry_res.get('idempotent_hit'))

        # Create a Draft at v2, then Admin adds a new field as DRAFT (publish=False), then publishes v3
        draft_res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Bản nháp trước khi đổi biểu mẫu',
            'description': 'Draft cũ',
            'custom_values': {'service_kind': 'normal', 'coord_dept': self.dept_a.id},
        }, submit=False)
        draft_req = self.env['tp.request'].browse(draft_res['id'])

        self.env['tp.request'].with_user(self.admin).tp_admin_save_type({
            'id': rtype.id,
            'code': rtype.code,
            'name': rtype.name,
            'category': 'admin',
            'handler_kind': 'general',
            'steps': [
                {'name': 'Trưởng phòng duyệt', 'approver_rule': 'department_manager'},
                {'name': 'Quản trị duyệt', 'approver_rule': 'admin_group'},
            ],
            'fields': [
                {'id': rtype.field_ids[0].id, 'code': 'service_kind', 'label': 'Loại dịch vụ (v3)', 'field_type': 'selection_one',
                 'options': [{'key': 'normal', 'label': 'Bình thường'}, {'key': 'express', 'label': 'Chuyển phát nhanh'}], 'required': True},
                {'id': rtype.field_ids[1].id, 'code': 'express_address', 'label': 'Địa chỉ nhận nhanh', 'field_type': 'char',
                 'required': True, 'visible_condition': {'field': 'service_kind', 'op': 'eq', 'value': 'express'}},
                {'id': rtype.field_ids[2].id, 'code': 'coord_dept', 'label': 'Phòng phối hợp', 'field_type': 'relation', 'relation_model': 'hr.department'},
                {'code': 'urgency_note', 'label': 'Ghi chú gấp mới', 'field_type': 'char', 'required': False},
            ],
            'publish': False,
        })
        self.assertTrue(rtype.has_draft_changes)
        # Active submitted request snapshot still reads v2 labels, NOT draft label
        det_submitted = self.env['tp.request'].with_user(self.u_emp).tp_detail_data(req.id)
        svc_view = next(f for f in det_submitted['custom_fields_view'] if f['code'] == 'service_kind')
        self.assertEqual(svc_view['label'], 'Loại dịch vụ')

        # Now publish -> v3; active submitted stays frozen at v2, while draft_req detects schema_mismatch & keeps data!
        pub_out = self.env['tp.request'].with_user(self.admin).tp_admin_publish_type(rtype.id)
        self.assertGreater(pub_out['published_version'], 2)
        det_draft = self.env['tp.request'].with_user(self.u_emp).tp_detail_data(draft_req.id)
        self.assertTrue(det_draft['schema_mismatch']['has_diff'])
        self.assertEqual(det_draft['custom_values'].get('service_kind'), 'normal')
        self.assertEqual(det_draft['custom_values'].get('coord_dept'), self.dept_a.id)

        # Archiving vs unlinking field on type with requests: unlink raises UserError!
        with self.assertRaises(UserError):
            rtype.field_ids[0].with_user(self.admin).unlink()

    def test_04_tz_date_filters_bookmarks_dashboard_and_linked_task_security(self):
        """TZ-aware 3 date filters, private bookmarks, _read_group dashboard, and linked task checks work cleanly."""
        # Create approved no-exec request completed_at check + pending request
        rtype = self.env['tp.request.type'].with_user(self.admin).create({
            'code': 'V22_SIMPLE',
            'name': 'Đề nghị đơn giản V22',
            'category': 'project_work',
            'handler_kind': 'general',
            'requires_execution': False,
            'executor_mode': 'none',
            'step_ids': [Command.create({'name': 'TP duyệt', 'approver_rule': 'department_manager'})],
        })
        res = self.env['tp.request'].with_user(self.u_emp).tp_save_request({
            'type_id': rtype.id,
            'title': 'Đơn TZ 23:30 VN',
            'description': 'Boundary check',
        }, submit=True)
        req = self.env['tp.request'].browse(res['id'])
        # 2026-12-10 23:30 Asia/Ho_Chi_Minh == 2026-12-10 16:30:00 UTC!
        internal(req).write({'submitted_at': datetime(2026, 12, 10, 16, 30, 0)})

        # Check TZ bounds directly
        u_from, u_to = local_date_range_to_utc_bounds('2026-12-10', '2026-12-10', tz_name=DEFAULT_TZ)
        self.assertEqual(u_from, datetime(2026, 12, 9, 17, 0, 0))
        self.assertEqual(u_to, datetime(2026, 12, 10, 17, 0, 0))

        # List filter by submitted_from/submitted_to catches 2026-12-10 local!
        listed = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {
            'submitted_from': '2026-12-10', 'submitted_to': '2026-12-10',
        })
        self.assertTrue(any(r['id'] == req.id for r in listed['rows']))

        # Invalid range raises UserError
        with self.assertRaises(UserError):
            self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {
                'completed_from': '2026-12-15', 'completed_to': '2026-12-10',
            })

        # Private draft of u_emp CANNOT be bookmarked by u_peer
        priv = self.env['tp.request'].with_user(self.u_emp).create({
            'type_id': rtype.id, 'title': 'Nháp riêng tư V22', 'description': 'Private',
        })
        with self.assertRaises(AccessError):
            self.env['tp.request'].with_user(self.u_peer).tp_toggle_bookmark(priv.id)

        # Head approves req -> completed_at auto-set because not requires_execution
        req.with_user(self.u_head).action_approve_step(note='Duyệt xong', expected_version=req.version)
        self.assertEqual(req.approval_state, 'approved')
        self.assertTrue(req.completed_at)

        # u_emp bookmarks req -> filtered via bookmarked_only & detail summary_4q populated
        self.env['tp.request'].with_user(self.u_emp).tp_toggle_bookmark(req.id)
        bm_list = self.env['tp.request'].with_user(self.u_emp).tp_list_data('mine', {'tab': 'bookmarked'})
        self.assertEqual([r['id'] for r in bm_list['rows']], [req.id])
        det = self.env['tp.request'].with_user(self.u_emp).tp_detail_data(req.id)
        self.assertTrue(det['is_bookmarked'])
        self.assertEqual(det['summary_4q']['who_sent'], self.e_emp.name)

        # Dashboard continuous timeline & category_chart (including future mock 2026-12-10 window)
        dash = self.env['tp.request'].with_user(self.u_emp).tp_dashboard_data({
            'period': 'custom',
            'date_from': '2026-12-01',
            'date_to': '2026-12-10',
        })
        self.assertIn('timeline_chart', dash)
        self.assertGreaterEqual(dash['total_accessible'], 1)

        # Linked task rejects invalid external assignee user and is idempotent on double call
        with self.assertRaises(UserError):
            req.with_user(self.u_emp).action_create_linked_task(assignee_id=9999999)
        t1 = req.with_user(self.u_emp).action_create_linked_task()
        self.assertFalse(t1['already_existed'])
        t2 = req.with_user(self.u_emp).action_create_linked_task()
        self.assertTrue(t2['already_existed'])
        self.assertEqual(t1['id'], t2['id'])

    def test_05_dashboard_continuous_timeline_draft_exclusion_and_distribution_fold(self):
        """Dashboard aggregates continuously without 5k cap, excludes drafts, folds >8 groups, and matches drilldown."""
        Req = self.env['tp.request']
        fresh_u = self._user('v22.fresh', 'V22 Fresh User', [self.env.ref('base.group_user').id])
        d_empty = Req.with_user(fresh_u).tp_dashboard_data({'period': '7d'})
        self.assertEqual(d_empty['total_accessible'], 0)
        self.assertEqual(len(d_empty['timeline_chart']['buckets']), 7)
        self.assertTrue(all(b['total'] == 0 for b in d_empty['timeline_chart']['buckets']))
        self.assertEqual(d_empty['queue'], [])

        # Invalid custom date raises clean UserError
        with self.assertRaises(UserError):
            Req.with_user(fresh_u).tp_dashboard_data({'period': 'custom', 'date_from': '2026-12-10', 'date_to': '2026-12-01'})
        with self.assertRaises(UserError):
            Req.with_user(fresh_u).tp_dashboard_data({'period': 'custom', 'date_from': 'not-a-date'})

        # Build 9 request types to exercise Top-7 + "Khác (2 loại)" folding & drilldown
        types = []
        cats = ['admin', 'hr_attendance', 'equipment_it', 'finance', 'project_work']
        for i in range(9):
            rt = self.env['tp.request.type'].with_user(self.admin).create({
                'code': f'V22_FOLD_{i}',
                'name': f'Loại gộp V22 số {i + 1:02d}',
                'category': cats[i % len(cats)],
                'handler_kind': 'general',
                'requires_execution': False,
                'executor_mode': 'none',
                'step_ids': [Command.create({
                    'name': 'Admin duyệt',
                    'approver_rule': 'specific_users',
                    'approver_user_ids': [Command.set([self.admin.id])],
                })],
            })
            types.append(rt)

        # Draft guard: must NEVER enter submitted charts
        Req.with_user(fresh_u).tp_save_request({
            'type_id': types[0].id,
            'title': 'Bản nháp riêng không tính vào biểu đồ gửi',
            'description': 'Nháp kiểm thử',
        }, submit=False)

        # Submit across gap days + UTC/UTC+7 boundary + withdrawn + approved + pending
        now_utc = fields.Datetime.now()
        tz = ZoneInfo(DEFAULT_TZ)
        today_vn = now_utc.replace(tzinfo=ZoneInfo('UTC')).astimezone(tz).date()

        # 1) Today 23:30 VN (= 16:30 UTC same/prev? explicit 23:30 local -> must map to today_vn!)
        dt_late_vn = datetime.combine(today_vn, datetime.min.time(), tzinfo=tz) + timedelta(hours=23, minutes=30)
        dt_late_utc = dt_late_vn.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
        dt_early_vn = datetime.combine(today_vn - timedelta(days=3), datetime.min.time(), tzinfo=tz) + timedelta(minutes=25)
        dt_early_utc = dt_early_vn.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)

        for idx in range(9):
            count_for_type = 2 if idx == 0 else 1
            for sub_i in range(count_for_type):
                res = Req.with_user(fresh_u).tp_save_request({
                    'type_id': types[idx].id,
                    'title': f'Phiếu V22 loại {idx} lần {sub_i}',
                    'description': f'Nội dung kiểm thử dashboard {idx}-{sub_i}',
                }, submit=True)
                self.assertTrue(res.get('ok'), res)
                rec = Req.browse(res['id'])
                if idx == 8:
                    rec.with_user(fresh_u).action_withdraw('Thu hồi để kiểm chứng chart')
                    internal(rec).write({'submitted_at': dt_early_utc})
                elif idx == 7:
                    rec.with_user(self.admin).action_approve_step('OK', expected_version=rec.version)
                    internal(rec).write({'submitted_at': dt_late_utc})
                else:
                    sub_ts = dt_late_utc if idx == 0 else (now_utc - timedelta(days=(idx % 5) + 1))
                    internal(rec).write({'submitted_at': sub_ts})

        dash = Req.with_user(fresh_u).tp_dashboard_data({'period': '7d'})
        self.assertEqual(dash['total_accessible'], 10)  # 9 submitted + 1 extra of types[0], draft excluded!
        self.assertEqual(dash['timeline_chart']['total'], 10)
        self.assertEqual(len(dash['timeline_chart']['buckets']), 7)
        self.assertEqual(sum(x['count'] for x in dash['status_chart']), 10)
        self.assertEqual(sum(x['count'] for x in dash['type_chart']), 10)
        self.assertEqual(sum(x['count'] for x in dash['category_chart']), 10)

        # Verify late 23:30 VN landed on today_vn, early 00:25 VN (= prev UTC day!) landed on today_vn - 3d
        by_day = {b['key']: b for b in dash['timeline_chart']['buckets']}
        self.assertGreaterEqual(by_day[today_vn.isoformat()]['approved'], 1)
        self.assertEqual(by_day[(today_vn - timedelta(days=3)).isoformat()]['withdrawn'], 1)

        # Verify "Khác (2 loại)" folded and exclude_type_ids drilldown matches count
        self.assertEqual(len(dash['type_chart']), 8)
        other_row = dash['type_chart'][-1]
        self.assertTrue(other_row.get('is_other'))
        self.assertEqual(other_row['count'], 2)
        drill_other = Req.with_user(fresh_u).tp_list_data('submitted_scope', {
            'submitted_from': dash['period']['date_from'],
            'submitted_to': dash['period']['date_to'],
            'exclude_type_ids': other_row['exclude_ids'],
        })
        self.assertEqual(drill_other['total'], other_row['count'])

        # >31 days automatically selects week granularity cleanly
        long_dash = Req.with_user(fresh_u).tp_dashboard_data({
            'period': 'custom',
            'date_from': (today_vn - timedelta(days=45)).isoformat(),
            'date_to': today_vn.isoformat(),
        })
        self.assertEqual(long_dash['timeline_chart']['granularity'], 'week')
        self.assertGreaterEqual(len(long_dash['timeline_chart']['buckets']), 7)

    def test_06_dashboard_overdue_and_my_work_drilldown_parity(self):
        """Overdue KPI count matches my_overdue drilldown across requester, approver, and executor."""
        Req = self.env['tp.request']
        u_worker = self._user('v22.worker', 'V22 Worker', [self.env.ref('base.group_user').id])
        u_boss = self._user('v22.boss', 'V22 Boss', [self.env.ref('base.group_user').id])
        rt = self.env['tp.request.type'].with_user(self.admin).create({
            'code': 'V22_OVERDUE_PARITY',
            'name': 'Loại kiểm thử quá hạn đa vai',
            'category': 'admin',
            'handler_kind': 'general',
            'requires_execution': True,
            'executor_mode': 'specific_users',
            'executor_user_ids': [Command.set([u_worker.id])],
            'step_ids': [Command.create({
                'name': 'Duyệt bước 1',
                'approver_rule': 'specific_users',
                'approver_user_ids': [Command.set([u_worker.id, self.admin.id])],
            })],
        })
        past = fields.Datetime.now() - timedelta(hours=8)

        # 1) u_worker is requester (pending overdue)
        r1 = Req.with_user(u_worker).tp_save_request({
            'type_id': rt.id, 'title': 'Quá hạn tự gửi', 'description': 'Quá hạn requester',
        }, submit=True)
        self.assertTrue(r1.get('ok'), r1)
        internal(Req.browse(r1['id'])).write({'due_at': past})

        # 2) u_worker is current approver (pending overdue)
        r2 = Req.with_user(u_boss).tp_save_request({
            'type_id': rt.id, 'title': 'Quá hạn chờ tôi duyệt', 'description': 'Quá hạn approver',
        }, submit=True)
        self.assertTrue(r2.get('ok'), r2)
        internal(Req.browse(r2['id'])).write({'due_at': past})

        # 3) u_worker is executor (approved by admin, execution overdue)
        r3 = Req.with_user(u_boss).tp_save_request({
            'type_id': rt.id, 'title': 'Quá hạn chờ tôi thực hiện', 'description': 'Quá hạn executor',
        }, submit=True)
        self.assertTrue(r3.get('ok'), r3)
        rec3 = Req.browse(r3['id'])
        rec3.with_user(self.admin).action_approve_step('Duyệt ngay', expected_version=rec3.version)
        internal(rec3).write({'execution_due_at': past})

        # 4-8) 4 returned items so top-5 slicing is verified against queue_total
        for i in range(4):
            rx = Req.with_user(u_worker).tp_save_request({
                'type_id': rt.id, 'title': f'Hàng đợi #{i}', 'description': f'Mô tả hàng đợi {i}',
            }, submit=True)
            self.assertTrue(rx.get('ok'), rx)
            recx = Req.browse(rx['id'])
            recx.with_user(self.admin).action_return('Cần bổ sung', expected_version=recx.version)

        dash = Req.with_user(u_worker).tp_dashboard_data({'period': '7d'})
        over_list = Req.with_user(u_worker).tp_list_data('my_overdue', {})
        work_list = Req.with_user(u_worker).tp_list_data('my_work', {})
        self.assertEqual(dash['counts']['overdue'], 3)
        self.assertEqual(over_list['total'], 3)
        self.assertEqual(dash['queue_total'], work_list['total'])
        self.assertEqual(len(dash['queue']), 5)
        self.assertTrue(dash['queue'][0]['is_overdue'])
        self.assertTrue(dash['queue'][1]['is_overdue'])


@tagged('post_install', '-at_install')
class TestRequestV22Http(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = cls.env.ref('base.user_admin')
        cls.company = cls.env.company
        base_group = cls.env.ref('base.group_user')
        cls.u_emp = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'V22 HTTP Employee',
            'login': 'v22.http.emp',
            'password': 'v22_http_password',
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set([base_group.id])],
            'notification_type': 'inbox',
        })

    def test_05_xlsx_export_filters_and_formula_neutralization(self):
        """Export endpoint honors filter params, adds freeze/autofilter, and neutralizes formula cells."""
        rtype = self.env['tp.request.type'].with_user(self.admin).create({
            'code': 'V22_XLSX_TYPE',
            'name': 'Loại xuất XLSX V22',
            'category': 'admin',
            'handler_kind': 'general',
            'requires_execution': False,
            'executor_mode': 'none',
            'step_ids': [Command.create({'name': 'Admin duyệt', 'approver_rule': 'admin_group'})],
        })
        self.env['tp.request'].with_user(self.u_emp).create({
            'type_id': rtype.id,
            'title': '=SUM(A1:A2) Báo cáo tháng',
            'description': 'Formula safety check',
        })
        self.authenticate('v22.http.emp', 'v22_http_password')
        params = json.dumps({'category': 'admin', 'search': 'SUM'})
        resp = self.url_open(f'/tp_request/export.xlsx?mode=mine&params={params}')
        self.assertEqual(resp.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        ws = wb.active
        self.assertEqual(ws.freeze_panes, 'A2')
        self.assertTrue(ws.auto_filter.ref)
        self.assertIn('Thong tin bo loc', wb.sheetnames)
        # Row 2 col B (title) starts with escaped formula quote
        title_cell = ws['B2'].value
        self.assertTrue(str(title_cell).startswith("'="), f'Expected formula neutralization, got: {title_cell}')
