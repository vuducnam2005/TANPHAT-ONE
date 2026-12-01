# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Verification suite for tp_request 20.0.2.2.0 enhancements (schema, SLA, TZ filters, XLSX, security)."""
import io
import json
from datetime import datetime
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

        # Dashboard _read_group returns timeline_chart & category_chart
        dash = self.env['tp.request'].with_user(self.u_emp).tp_dashboard_data()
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
