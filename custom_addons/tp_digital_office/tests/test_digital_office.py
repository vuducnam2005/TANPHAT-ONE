# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Automated tests for tp_digital_office: Mandatory Cases #5 (Minutes->Tasks), #7/#8 (Plan->Task->Frozen Snapshot), #9 (Explicit Ack), and Honest Workload."""
from datetime import date, datetime, timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from .common import free_employee_code


@tagged('post_install', '-at_install')
class TestDigitalOffice(TransactionCase):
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

        cls.dept_eng = cls.env['hr.department'].create({
            'name': 'Phòng Thiết kế Cầu (DO Test)',
            'company_id': cls.company.id,
        })
        cls.dept_other = cls.env['hr.department'].create({
            'name': 'Phòng Khác (DO Test)',
            'company_id': cls.company.id,
        })

        base_group = cls.env.ref('base.group_user')
        rep_group = cls.env.ref('tp_reporting.group_reporting_user')
        cls.user_mgr = cls._make_user('do.mgr', 'Trưởng phòng Cầu (DO)', [base_group.id, rep_group.id])
        cls.user_eng = cls._make_user('do.eng', 'Chủ nhiệm Thiết kế (DO)', [base_group.id, rep_group.id])
        cls.user_out = cls._make_user('do.out', 'Nhân viên Phòng Khác (DO)', [base_group.id, rep_group.id])

        cls.emp_mgr = cls._make_employee(cls.user_mgr, cls.dept_eng)
        cls.dept_eng.write({'manager_id': cls.emp_mgr.id})
        cls.emp_eng = cls._make_employee(cls.user_eng, cls.dept_eng, parent=cls.emp_mgr)
        cls.emp_out = cls._make_employee(cls.user_out, cls.dept_other)

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _make_user(cls, login, name, group_ids):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name,
            'login': login,
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set(group_ids)],
        })

    @classmethod
    def _make_employee(cls, user, dept, parent=False):
        return cls.env['hr.employee'].create({
            'name': user.name,
            'company_id': cls.company.id,
            'department_id': dept.id,
            'parent_id': parent.id if parent else False,
            'user_id': user.id,
            'date_version': fields.Date.today(),
            'tp_employee_code': free_employee_code(cls.env),
        })

    def test_01_mandatory_case_05_meeting_minute_issues_task_once_and_protects_revision(self):
        """Case #5: Issuing minute creates project.task ONCE; post-issue revision requires reason, never deletes or duplicates tasks."""
        ev = self.env['calendar.event'].with_user(self.user_mgr).create({
            'name': 'Họp rà soát tiến độ cầu vượt nút giao',
            'start': datetime.now() + timedelta(hours=1),
            'stop': datetime.now() + timedelta(hours=2),
            'partner_ids': [Command.set([self.user_mgr.partner_id.id, self.user_eng.partner_id.id])],
        })
        pre = self.env['tp.meeting.minute'].with_user(self.user_mgr).tp_prefill_from_calendar_event(ev.id)
        self.assertEqual(pre['calendar_event_id'], ev.id)
        self.assertIn(self.user_eng.id, pre['attendee_user_ids'])

        res = self.env['tp.meeting.minute'].with_user(self.user_mgr).tp_save_minute({
            'name': pre['name'],
            'calendar_event_id': ev.id,
            'chair_user_id': self.user_mgr.id,
            'department_id': self.dept_eng.id,
            'attendee_user_ids': [self.user_mgr.id, self.user_eng.id],
            'discussion_content': 'Thống nhất phương án kết cấu nhịp chính.',
            'conclusion_content': 'Giao kỹ sư hoàn thành bản vẽ bố trí chung.',
            'action_items': [{
                'name': 'Hoàn thành bản vẽ bố trí chung cầu vượt',
                'assignee_user_id': self.user_eng.id,
                'deadline': (date.today() + timedelta(days=5)).isoformat(),
                'deliverable_expected': 'Bản vẽ PDF + DWG ký nháy',
            }],
        }, issue_now=True)
        self.assertTrue(res['ok'])
        minute = self.env['tp.meeting.minute'].browse(res['id'])
        self.assertEqual(minute.state, 'issued')
        self.assertEqual(len(minute.action_item_ids), 1)
        first_task = minute.action_item_ids[0].task_id
        self.assertTrue(first_task)
        self.assertEqual(first_task.tp_source_kind, 'meeting')

        # Outsider cannot read non-participating minute
        with self.assertRaises(AccessError):
            minute.with_user(self.user_out).check_access('read')

        # Direct edit on issued minute is blocked
        with self.assertRaises(UserError):
            minute.with_user(self.user_mgr).write({'conclusion_content': 'Sửa ngầm không qua revise'})

        # Adding, editing, or spoofing task_id on action items of an issued minute is strictly blocked (F-A07-0007)
        with self.assertRaises(UserError):
            self.env['tp.meeting.action.item'].with_user(self.user_mgr).create({
                'minute_id': minute.id,
                'name': 'Thêm lén đầu việc khi đã phát hành',
                'assignee_user_id': self.user_eng.id,
            })
        with self.assertRaises(UserError):
            minute.action_item_ids[0].with_user(self.user_mgr).write({'name': 'Sửa lén tên đầu việc'})
        with self.assertRaises(AccessError):
            minute.action_item_ids[0].with_user(self.admin).write({'task_id': False})

        # Deleting an action item that already spawned a task is blocked
        with self.assertRaises(UserError):
            minute.action_item_ids[0].with_user(self.admin).unlink()

        # Revision requires reason; re-issuing with 1 existing item + 1 new item creates ONLY 1 new task (no duplicate of first_task!)
        with self.assertRaises(UserError):
            minute.with_user(self.user_mgr).action_revise('   ')
        minute.with_user(self.user_mgr).action_revise('Bổ sung đầu việc thuyết minh tính toán')
        self.assertEqual(minute.version, 2)
        self.assertEqual(minute.state, 'confirmed')

        self.env['tp.meeting.action.item'].with_user(self.user_mgr).create({
            'minute_id': minute.id,
            'name': 'Lập thuyết minh tính toán tải trọng HL93',
            'assignee_user_id': self.user_eng.id,
        })
        minute.with_user(self.user_mgr).action_issue()
        self.assertEqual(minute.state, 'issued')
        self.assertEqual(minute.action_item_ids[0].task_id.id, first_task.id)
        self.assertTrue(minute.action_item_ids[1].task_id)
        self.assertNotEqual(minute.action_item_ids[0].task_id.id, minute.action_item_ids[1].task_id.id)

    def test_02_mandatory_case_09_announcement_explicit_ack_and_version_reack(self):
        """Case #9: Opening announcement never auto-acks; explicit button records ack; major v2 revision requires re-ack."""
        # Regular staff AND dept manager WITHOUT grant MUST BE BLOCKED from creating/publishing announcements!
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_eng).create({
                'name': 'Thông báo trái thẩm quyền',
                'audience_scope': 'company',
                'body': 'Nội dung',
            })
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_mgr).tp_save_announcement({
                'name': 'Trưởng phòng chưa có grant',
                'audience_scope': 'departments',
                'target_department_ids': [self.dept_eng.id],
                'body': 'Không được tự phát khi chưa được cấp quyền.',
            }, publish_now=True)

        # Admin grants scoped permission for dept_eng to user_mgr
        grant_res = self.env['tp.announcement.grant'].with_user(self.admin).tp_save_announcement_grant({
            'user_id': self.user_mgr.id,
            'allow_users': True,
            'allow_departments': True,
            'allow_company': False,
            'limit_by_department': True,
            'department_ids': [self.dept_eng.id],
            'grant_reason': 'Cấp quyền phát thông báo phòng Thiết kế Cầu',
        })
        self.assertTrue(grant_res['ok'])

        # Granted department manager creates & publishes to own department
        res = self.env['tp.announcement'].with_user(self.user_mgr).tp_save_announcement({
            'name': 'Quy định kiểm soát chất lượng bản vẽ Q4/2026',
            'category': 'policy',
            'priority': 'important',
            'audience_scope': 'departments',
            'target_department_ids': [self.dept_eng.id],
            'body': 'Áp dụng checklist kiểm tra chéo 2 bước trước khi trình ký.',
            'require_ack': True,
        }, publish_now=True)
        self.assertTrue(res['ok'])
        ann_id = res['id']

        # Outsider in another department is blocked from reading department-scoped announcement (RPC + direct ORM)
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_out).tp_announcement_detail_data(ann_id)
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_out).browse(ann_id).read(['name', 'body'])
        self.assertEqual(
            self.env['tp.announcement'].with_user(self.user_out).search_count([('id', '=', ann_id)]),
            0,
        )

        # Pure read detail_data MUST NOT mark seen OR ack!
        detail_v1 = self.env['tp.announcement'].with_user(self.user_eng).tp_announcement_detail_data(ann_id)
        self.assertTrue(detail_v1['is_unread'])
        self.assertFalse(detail_v1['is_seen'])
        self.assertFalse(detail_v1['is_acked'])

        # Explicit seen RPC marks seen without marking ack
        seen_res = self.env['tp.announcement'].with_user(self.user_eng).tp_mark_announcement_seen(ann_id)
        self.assertTrue(seen_res['recipient'])
        self.assertEqual(seen_res['seen_version'], 1)

        track_before = self.env['tp.announcement'].with_user(self.user_mgr).tp_get_ack_tracking(ann_id)
        self.assertEqual(track_before['seen_count'], 1)
        self.assertEqual(track_before['acked_count'], 0)
        self.assertIn(self.user_eng.id, [u['user_id'] for u in track_before['unacked_users']])

        # Recipient explicitly clicks "Xác nhận đã đọc"
        ack1 = self.env['tp.announcement'].with_user(self.user_eng).tp_acknowledge_announcement(ann_id, 'tok-1')
        self.assertFalse(ack1['already_acked'])
        self.assertEqual(ack1['acked_version'], 1)
        # Idempotent retry & ORM ack privacy check (F-A07-0002 / F-A07-0006)
        ack1_dup = self.env['tp.announcement'].with_user(self.user_eng).tp_acknowledge_announcement(ann_id, 'tok-1')
        self.assertTrue(ack1_dup['already_acked'])
        self.assertEqual(
            self.env['tp.announcement.ack'].with_user(self.user_out).search_count([('announcement_id', '=', ann_id)]),
            0,
        )

        # Major revision bumps to v2 -> resets unread AND requires re-ack while v1 ack audit remains intact!
        ann = self.env['tp.announcement'].browse(ann_id)
        ann.with_user(self.user_mgr).action_revise_published(
            {'body': 'Bổ sung phụ lục biểu mẫu kiểm tra cầu dây văng.'},
            major_reack=True,
            reason='Bổ sung phụ lục cầu dây văng',
        )
        detail_v2 = self.env['tp.announcement'].with_user(self.user_eng).tp_announcement_detail_data(ann_id)
        self.assertEqual(detail_v2['version'], 2)
        self.assertTrue(detail_v2['is_unread'])
        self.assertFalse(detail_v2['is_seen'])
        self.assertFalse(detail_v2['is_acked'])
        self.assertTrue(detail_v2['had_previous_version_ack'])
        self.assertEqual(len(detail_v2['versions']), 2)

    def test_03_mandatory_cases_07_08_year_plan_task_pull_and_frozen_snapshot_immutability(self):
        """Cases #7 & #8: Year->Quarter->Month->Week plan hierarchy, task pull into draft report, and 100% immutable snapshot."""
        # Grant official 'plan' and 'review' capability assignments to user_mgr for dept_eng
        self.env['tp.report.assignment'].sudo().create([
            {
                'name': 'Phân quyền lập kế hoạch Phòng Cầu (Test)',
                'reason': 'Phân công lập kế hoạch năm/quý Phòng Cầu (Test)',
                'user_id': self.user_mgr.id,
                'company_id': self.company.id,
                'department_id': self.dept_eng.id,
                'capability': 'plan',
                'level': 'all',
                'date_start': date(2026, 1, 1),
            },
            {
                'name': 'Phân quyền rà soát báo cáo Phòng Cầu (Test)',
                'reason': 'Phân công rà soát báo cáo cá nhân Phòng Cầu (Test)',
                'user_id': self.user_mgr.id,
                'company_id': self.company.id,
                'department_id': self.dept_eng.id,
                'capability': 'review',
                'level': 'all',
                'date_start': date(2026, 1, 1),
            },
        ])
        Plan = self.env['tp.report.plan'].with_user(self.user_mgr)
        p_year = Plan.create({
            'name': 'Kế hoạch Năm 2026 Phòng Cầu',
            'period_type': 'year',
            'department_id': self.dept_eng.id,
            'owner_id': self.user_mgr.id,
            'target': 40.0,
            'unit': 'hồ sơ',
            'date_start': date(2026, 1, 1),
            'date_end': date(2026, 12, 31),
        })
        p_q4 = Plan.create({
            'name': 'Kế hoạch Quý 4/2026 Phòng Cầu',
            'period_type': 'quarter',
            'parent_id': p_year.id,
            'department_id': self.dept_eng.id,
            'owner_id': self.user_mgr.id,
            'target': 12.0,
            'unit': 'hồ sơ',
            'date_start': date(2026, 10, 1),
            'date_end': date(2026, 12, 31),
        })
        self.assertEqual(p_q4.parent_id, p_year)

        # Create an official work task (from meeting/plan) for user_eng and verify honest workload
        # (no hour estimate -> insufficient_data, not fake overload; private self-todos stay excluded!)
        self.env['project.task'].with_user(self.user_eng).create({
            'name': 'Việc cá nhân riêng tư không tính tải phòng ban',
            'user_ids': [Command.set([self.user_eng.id])],
            'tp_source_kind': 'self',
        })
        task = self.env['project.task'].with_user(self.user_eng).create({
            'name': 'Thiết kế mố M1 cầu sông Hàn',
            'user_ids': [Command.set([self.user_eng.id])],
            'date_deadline': date(2026, 11, 25),
            'tp_deliverable': 'Bản vẽ cốt thép mố M1',
            'tp_source_kind': 'meeting',
        })
        wl = self.env['project.task'].with_user(self.user_mgr).tp_get_honest_workload_summary(self.dept_eng.id)
        eng_wl = next(r for r in wl['rows'] if r['user_id'] == self.user_eng.id)
        self.assertEqual(eng_wl['open_task_count'], 1)
        self.assertEqual(eng_wl['workload_status'], 'insufficient_data')

        # Create draft weekly personal report document (Monday 2026-11-23 .. Sunday 2026-11-29) and pull task in idempotently
        doc = self.env['tp.report.document'].with_user(self.user_eng).create({
            'name': 'Báo cáo tuần 48/2026 - Kỹ sư Cầu',
            'period_type': 'week',
            'level': 'personal',
            'owner_id': self.user_eng.id,
            'reviewer_id': self.user_mgr.id,
            'department_id': self.dept_eng.id,
            'date_start': date(2026, 11, 23),
            'date_end': date(2026, 11, 29),
        })
        r1 = doc.with_user(self.user_eng).tp_load_tasks_into_draft([task.id])
        r2 = doc.with_user(self.user_eng).tp_load_tasks_into_draft([task.id])
        self.assertEqual(r1['loaded_count'], 1)
        self.assertEqual(r2['loaded_count'], 0)
        self.assertEqual(r2['updated_count'], 1)
        self.assertEqual(len(doc.line_ids), 1)

        # Submit report -> freezes snapshot!
        doc.invalidate_recordset(['version'])
        doc.with_user(self.user_eng).with_context(tp_reporting_expected_version=doc.version).action_submit()
        self.assertEqual(doc.state, 'submitted')
        snap = doc.current_snapshot_id
        self.assertTrue(snap)
        snap_payload_before = snap.payload
        self.assertIn('Thiết kế mố M1 cầu sông Hàn', snap_payload_before)

        # Now mutate the live project.task -> frozen report snapshot MUST NOT CHANGE (Mandatory Case #8)!
        task.with_user(self.user_eng).write({'name': 'Tên công việc đã đổi sau khi nộp báo cáo'})
        snap.invalidate_recordset(['payload'])
        self.assertEqual(snap.payload, snap_payload_before)
        self.assertIn('Thiết kế mố M1 cầu sông Hàn', snap.payload)
        self.assertNotIn('Tên công việc đã đổi sau khi nộp báo cáo', snap.payload)

    def test_04_meeting_minute_timezone_roundtrip_vn(self):
        """F-A06-0004: meeting_date_iso round-trips accurately between Asia/Ho_Chi_Minh local time and naive UTC."""
        self.user_mgr.sudo().write({'tz': 'Asia/Ho_Chi_Minh'})
        res = self.env['tp.meeting.minute'].with_user(self.user_mgr).tp_save_minute({
            'name': 'Họp giao ban 09:00 sáng giờ VN',
            'meeting_date_iso': '2026-11-27T09:00',
            'chair_user_id': self.user_mgr.id,
            'department_id': self.dept_eng.id,
        }, issue_now=False)
        self.assertTrue(res['ok'])
        minute = self.env['tp.meeting.minute'].browse(res['id'])
        # 09:00 Asia/Ho_Chi_Minh (+07:00) == 02:00 UTC
        self.assertEqual(minute.meeting_date, datetime(2026, 11, 27, 2, 0, 0))
        detail = self.env['tp.meeting.minute'].with_user(self.user_mgr).tp_minute_detail_data(minute.id)
        self.assertEqual(detail['meeting_date_iso'], '2026-11-27T09:00')
        self.assertIn('27/11/2026 09:00', detail['meeting_date_display'])

    def test_05_grant_policies_delegated_admin_and_immediate_revocation(self):
        """ANN-ADMIN-003: only the original/system admin manages grants; delegated admins are refused
        at the RPC level; immediate recalculation on admin revoke and immediate block on grant revoke."""
        base_group = self.env.ref('base.group_user')
        user_del1 = self._make_user('do.del1', 'Admin Ủy Quyền 1', [base_group.id])
        user_del2 = self._make_user('do.del2', 'Admin Ủy Quyền 2', [base_group.id])
        self._make_employee(user_del1, self.dept_other)
        self._make_employee(user_del2, self.dept_other)

        self.env['tp.admin.delegation'].with_user(self.admin)._change(user_del1, self.company, 'grant', 'Test del1')
        self.env['tp.admin.delegation'].with_user(self.admin)._change(user_del2, self.company, 'grant', 'Test del2')

        # Delegated admin can NOT manage the grant ledger anymore (list / create / revoke / extend / history)
        Grant = self.env['tp.announcement.grant']
        with self.assertRaises(AccessError):
            Grant.with_user(user_del1).tp_announcement_grant_list_data({})
        with self.assertRaises(AccessError):
            Grant.with_user(user_del1).tp_save_announcement_grant({
                'user_id': self.user_eng.id,
                'allow_users': True,
                'limit_by_department': True,
                'department_ids': [self.dept_eng.id],
                'grant_reason': 'Admin ủy quyền thử cấp quyền',
            })
        # The original admin grants instead
        g_eng = Grant.with_user(self.admin).tp_save_announcement_grant({
            'user_id': self.user_eng.id,
            'allow_users': True,
            'allow_departments': False,
            'allow_company': False,
            'limit_by_department': True,
            'department_ids': [self.dept_eng.id],
            'grant_reason': 'Ủy quyền gửi cá nhân trong phòng',
        })
        self.assertTrue(g_eng['ok'])
        with self.assertRaises(AccessError):
            Grant.with_user(user_del1).tp_revoke_announcement_grant(g_eng['grant']['id'], 'Admin ủy quyền thử thu')
        with self.assertRaises(AccessError):
            Grant.with_user(user_del2).tp_extend_announcement_grant(g_eng['grant']['id'], False, 'Thử gia hạn')
        with self.assertRaises(AccessError):
            Grant.with_user(user_del2).tp_announcement_grant_history(g_eng['grant']['id'])
        # Delegated admin keeps publishing (existing right), but sees no admin tooling
        auth_del = self.env['tp.announcement'].with_user(user_del1).tp_announcement_nav_data()
        self.assertTrue(auth_del['nav']['can_publish'])
        self.assertFalse(auth_del['nav']['is_announcement_admin'])
        self.assertFalse(auth_del['nav']['can_manage_grants'])
        self.assertTrue(auth_del['authority']['is_delegated_admin'])

        # Grant user_del1 a separate users-only announcement grant before revoking admin delegation
        self.env['tp.announcement.grant'].with_user(self.admin).tp_save_announcement_grant({
            'user_id': user_del1.id,
            'allow_users': True,
            'allow_departments': False,
            'allow_company': False,
            'limit_by_department': True,
            'department_ids': [self.dept_other.id],
            'grant_reason': 'Quyền riêng phòng khác',
        })
        # Also test non-admin delegated grant cannot access All tab or Grant table or sub-grant
        with self.assertRaises(AccessError):
            self.env['tp.announcement.grant'].with_user(self.user_eng).tp_announcement_grant_list_data({})

        # Revoke admin delegation on user_del1 -> loses admin announcement rights immediately, keeps ONLY separate users-scope grant
        self.env['tp.admin.delegation'].with_user(self.admin)._change(user_del1, self.company, 'revoke', 'Thu hồi quyền admin')
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(user_del1).tp_announcement_list_data({'mode': 'all'})
        with self.assertRaises(AccessError):
            self.env['tp.announcement.grant'].with_user(user_del1).tp_announcement_grant_list_data({})
        # Cannot publish to company anymore using separate users-only grant
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(user_del1).tp_save_announcement({
                'name': 'Vượt phạm vi sau thu hồi admin',
                'audience_scope': 'company',
                'body': 'Không được phép',
            }, publish_now=True)

        # Grant -> save draft -> revoke grant with mandatory reason -> draft/publish blocked immediately & history kept
        draft = self.env['tp.announcement'].with_user(self.user_eng).tp_save_announcement({
            'name': 'Bản nháp trước khi bị thu hồi quyền',
            'audience_scope': 'users',
            'target_user_ids': [self.user_mgr.id],
            'body': 'Nội dung nháp',
        }, publish_now=False)
        pub = self.env['tp.announcement'].with_user(self.user_eng).tp_save_announcement({
            'name': 'Thông báo đã phát trước thu hồi quyền',
            'audience_scope': 'users',
            'target_user_ids': [self.user_mgr.id],
            'body': 'Nội dung đã gửi',
        }, publish_now=True)
        with self.assertRaises(ValidationError):
            self.env['tp.announcement.grant'].with_user(self.admin).tp_revoke_announcement_grant(g_eng['grant']['id'], '')
        self.env['tp.announcement.grant'].with_user(self.admin).tp_revoke_announcement_grant(
            g_eng['grant']['id'], 'Nhân sự chuyển công tác',
        )
        # Grant history cannot be unlinked
        with self.assertRaises(UserError):
            self.env['tp.announcement.grant'].sudo().browse(g_eng['grant']['id']).unlink()
        # Revoked user blocked immediately from publishing pre-opened draft or editing/revoking published
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_eng).browse(draft['id']).action_publish()
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_eng).browse(pub['id']).action_revoke(reason='Hết quyền vẫn thử thu hồi')
        # Still sees sent history, while admin can manage/revoke that announcement
        sent_list = self.env['tp.announcement'].with_user(self.user_eng).tp_announcement_list_data({'mode': 'sent'})
        self.assertTrue(any(it['id'] == pub['id'] and not it['can_manage'] for it in sent_list['items']))
        rev_by_admin = self.env['tp.announcement'].with_user(self.admin).browse(pub['id']).action_revoke(reason='Admin tiếp quản xử lý')
        self.assertEqual(rev_by_admin['state'], 'revoked')

    def test_06_scopes_child_dept_exclusions_company_isolation_and_drift(self):
        """Child dept opt-in & grant limit, missing/locked account exclusions, cross-company isolation, and preview drift."""
        dept_child = self.env['hr.department'].create({
            'name': 'Tổ Thiết kế Móng (Con)',
            'parent_id': self.dept_eng.id,
            'company_id': self.company.id,
        })
        base_group = self.env.ref('base.group_user')
        user_child = self._make_user('do.child', 'Kỹ sư Tổ Móng', [base_group.id])
        self._make_employee(user_child, dept_child)

        # Employee without user_id & employee with locked user in dept_eng
        self.env['hr.employee'].create({
            'name': 'Nhân viên Chưa Có TK',
            'company_id': self.company.id,
            'department_id': self.dept_eng.id,
            'date_version': date.today(),
            'tp_employee_code': free_employee_code(self.env),
        })
        user_locked = self._make_user('do.locked', 'Tài khoản Bị Khóa', [base_group.id])
        self._make_employee(user_locked, self.dept_eng)
        user_locked.sudo().write({'tp_hr_locked': True})

        # Grant dept_eng ONLY (without dept_child) to user_mgr
        self.env['tp.announcement.grant'].with_user(self.admin).tp_save_announcement_grant({
            'user_id': self.user_mgr.id,
            'allow_departments': True,
            'allow_users': True,
            'allow_company': False,
            'limit_by_department': True,
            'department_ids': [self.dept_eng.id],
            'grant_reason': 'Chỉ cho phép phòng cha',
        })
        # Cannot expand include_child_depts if child dept exceeds granted dept_ids
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_mgr).tp_preview_recipients({
                'audience_scope': 'departments',
                'target_department_ids': [self.dept_eng.id],
                'include_child_depts': True,
            })

        # Default include_child_depts=False excludes user_child and reports locked/missing-account exclusions
        prev_no_child = self.env['tp.announcement'].with_user(self.user_mgr).tp_preview_recipients({
            'audience_scope': 'departments',
            'target_department_ids': [self.dept_eng.id],
            'include_child_depts': False,
        })
        prev_uids = {r['user_id'] for r in prev_no_child['recipients']}
        self.assertIn(self.user_eng.id, prev_uids)
        self.assertNotIn(user_child.id, prev_uids)
        self.assertNotIn(user_locked.id, prev_uids)
        self.assertGreaterEqual(prev_no_child['excluded_count'], 2)

        # Admin publishes with drift detection when audience shifts between preview and publish
        user_new = self._make_user('do.newemp', 'Nhân viên Mới Vào', [base_group.id])
        self._make_employee(user_new, self.dept_eng)
        drift_res = self.env['tp.announcement'].with_user(self.admin).tp_save_announcement({
            'name': 'Thông báo kiểm tra drift',
            'audience_scope': 'departments',
            'target_department_ids': [self.dept_eng.id],
            'include_child_depts': False,
            'body': 'Nội dung thử nghiệm drift',
            'expected_signature': prev_no_child['signature'],
            'confirm_drift': False,
        }, publish_now=True)
        self.assertFalse(drift_res['ok'])
        self.assertTrue(drift_res['drift_detected'])

        # Confirming drift succeeds
        pub_ok = self.env['tp.announcement'].with_user(self.admin).tp_save_announcement({
            'id': drift_res['id'],
            'name': 'Thông báo kiểm tra drift',
            'audience_scope': 'departments',
            'target_department_ids': [self.dept_eng.id],
            'include_child_depts': False,
            'body': 'Nội dung thử nghiệm drift',
            'expected_signature': prev_no_child['signature'],
            'confirm_drift': True,
        }, publish_now=True)
        self.assertTrue(pub_ok['ok'])

        # Cross-company isolation
        comp_b = self.env['res.company'].sudo().create({'name': 'Công ty B (Test)'})
        user_comp_b = self.env['res.users'].with_context(no_reset_password=True).sudo().create({
            'name': 'Nhân sự Công ty B',
            'login': 'do.compb',
            'company_id': comp_b.id,
            'company_ids': [Command.set([comp_b.id])],
            'group_ids': [Command.set([base_group.id])],
        })
        comp_prev = self.env['tp.announcement'].with_user(self.admin).tp_preview_recipients({
            'audience_scope': 'company',
        })
        self.assertNotIn(user_comp_b.id, {r['user_id'] for r in comp_prev['recipients']})

    def test_07_snapshot_immutability_revocation_tracking_privacy_and_kpi(self):
        """Dept transfer does not alter published tracking snapshot; tracking private; revoke clears unread & blocks download."""
        base_group = self.env.ref('base.group_user')
        user_mover = self._make_user('do.mover', 'Nhân viên Chuyển Phòng', [base_group.id])
        emp_mover = self._make_employee(user_mover, self.dept_eng)

        pub = self.env['tp.announcement'].with_user(self.admin).tp_save_announcement({
            'name': 'Thông báo cố định snapshot phòng ban',
            'audience_scope': 'departments',
            'target_department_ids': [self.dept_eng.id],
            'body': 'Kiểm tra lịch sử phòng ban',
            'require_ack': True,
        }, publish_now=True)
        ann_id = pub['id']

        kpi_before = self.env['tp.announcement'].with_user(user_mover).tp_announcement_kpi_summary(self.company.id)
        self.assertEqual(kpi_before['unread_count'], 1)
        self.assertEqual(kpi_before['need_ack_count'], 1)

        # Transfer emp_mover to dept_other AFTER publish via official tp.hr.role.wizard
        wiz = self.env['tp.hr.role.wizard'].with_user(self.admin).create({
            'employee_id': emp_mover.id,
            'change_kind': 'transfer',
            'target_department_id': self.dept_other.id,
            'target_role': 'staff',
            'reason': 'Điều động sang phòng khác sau khi phát thông báo',
        })
        wiz.action_preview()
        wiz.action_apply()
        self.assertEqual(emp_mover.department_id.id, self.dept_other.id)

        tracking = self.env['tp.announcement'].with_user(self.admin).tp_get_recipient_tracking(ann_id, {})
        mover_rows = [r for r in tracking['items'] if r['user_id'] == user_mover.id]
        self.assertEqual(len(mover_rows), 1)
        self.assertEqual(mover_rows[0]['department_name'], self.dept_eng.name)
        # user_out in dept_other still NOT in audience
        self.assertFalse(self.env['tp.announcement'].with_user(self.user_out).browse(ann_id)._tp_can_read(self.user_out))
        # Normal recipient CANNOT view tracking table of others
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(user_mover).tp_get_recipient_tracking(ann_id, {})

        # Revoke announcement -> clears unread/need_ack KPI immediately, hides content/attachments from regular recipients
        ann = self.env['tp.announcement'].sudo().browse(ann_id)
        self.env['tp.announcement'].with_user(self.admin).browse(ann_id).action_revoke(reason='Thay đổi kế hoạch công ty')
        kpi_after = self.env['tp.announcement'].with_user(user_mover).tp_announcement_kpi_summary(self.company.id)
        self.assertEqual(kpi_after['unread_count'], 0)
        self.assertEqual(kpi_after['need_ack_count'], 0)

        tombstone = self.env['tp.announcement'].with_user(user_mover).tp_announcement_detail_data(ann_id)
        self.assertTrue(tombstone['is_revoked_tombstone'])
        self.assertNotIn('Kiểm tra lịch sử phòng ban', tombstone['body'])
        self.assertFalse(ann._tp_can_download_attachment(user_mover))

    def test_08_security_anti_xss_context_spoof_idempotency_and_no_hard_delete(self):
        """Sanitize XSS payloads, block context spoofing, ignore spoofed issuer, prevent duplicate publish & hard delete."""
        # Raw ORM write with spoofed _tp_announcement_internal string must fail!
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.user_eng).with_context(
                _tp_announcement_internal=True,
                _tp_ann_internal_guard=True,
            ).create({
                'name': 'Giả mạo internal context',
                'audience_scope': 'company',
                'body': 'Không được phép',
            })

        # XSS payload neutralized cleanly; issuer forced to caller (admin) even if vals tries spoofing
        token = 'idem-pub-001'
        res = self.env['tp.announcement'].with_user(self.admin).tp_save_announcement({
            'name': 'Kiểm tra XSS & Anti-double-send',
            'issuer_user_id': self.user_eng.id,
            'issuing_department_id': self.dept_eng.id,
            'audience_scope': 'users',
            'target_user_ids': [self.user_eng.id],
            'body': 'Xin chào',
            'body_html': '<p>Xin chào <b>nhân viên</b></p><script>window.__xss=1</script><img src=x onerror="alert(1)"><a href="javascript:alert(2)">Click</a>',
            'publish_token': token,
        }, publish_now=True)
        self.assertTrue(res['ok'])
        ann = self.env['tp.announcement'].sudo().browse(res['id'])
        self.assertEqual(ann.issuer_user_id.id, self.admin.id)
        self.assertNotIn('<script', ann.body_html)
        self.assertNotIn('onerror', ann.body_html)
        self.assertNotIn('javascript:', ann.body_html)
        self.assertIn('<b>nhân viên</b>', ann.body_html)

        # Idempotent retry with same publish_token succeeds cleanly without duplicating recipients
        dup = ann.with_user(self.admin).action_publish(publish_token=token)
        self.assertTrue(dup['already_published'])
        self.assertEqual(len(ann.recipient_ids), 1)

        # Cannot unlink published announcement even as Admin
        with self.assertRaises(UserError):
            ann.with_user(self.admin).unlink()
