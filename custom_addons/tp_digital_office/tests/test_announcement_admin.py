# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""ANN-ADMIN-003: announcement ADMINISTRATION belongs to the original/system admin only.

Permission matrix: system admin, delegated admin, grant holder, plain employee and a publisher whose
grant was just revoked. Checks are made on the backend (RPC, ORM read/search/export, attachments),
never through UI flags.
"""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from .common import free_employee_code
from odoo.addons.tp_digital_office.models.announcement_grant import internal_ctx


@tagged('post_install', '-at_install')
class TestAnnouncementAdministration(TransactionCase):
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
        cls.dept_a = cls.env['hr.department'].create({'name': 'Phòng A (ANN-ADMIN-003 test)', 'company_id': cls.company.id})
        cls.dept_b = cls.env['hr.department'].create({'name': 'Phòng B (ANN-ADMIN-003 test)', 'company_id': cls.company.id})
        group_user = cls.env.ref('base.group_user')
        cls.admin_emp = cls.env['hr.employee'].search([('user_id', '=', cls.admin.id), ('company_id', '=', cls.company.id)], limit=1)
        cls.deleg = cls._user('aa.deleg', 'Admin ủy quyền (test)', group_user, cls.dept_a)
        cls.sender = cls._user('aa.sender', 'Người được cấp quyền (test)', group_user, cls.dept_a)
        cls.lost = cls._user('aa.lost', 'Người vừa bị thu quyền (test)', group_user, cls.dept_a)
        cls.recv1 = cls._user('aa.recv1', 'Nhân viên nhận 1 (test)', group_user, cls.dept_a)
        cls.recv2 = cls._user('aa.recv2', 'Nhân viên nhận 2 (test)', group_user, cls.dept_a)
        cls.outsider = cls._user('aa.out', 'Nhân viên phòng B (test)', group_user, cls.dept_b)
        cls.env['tp.admin.delegation'].with_user(cls.admin)._change(cls.deleg, cls.company, 'grant', 'Kiểm thử ANN-ADMIN-003')

        Grant = cls.env['tp.announcement.grant'].with_user(cls.admin)
        cls.grant_sender = Grant.tp_save_announcement_grant({
            'user_id': cls.sender.id, 'allow_users': True, 'allow_departments': True, 'allow_company': False,
            'limit_by_department': True, 'department_ids': [cls.dept_a.id],
            'grant_reason': 'Phát trong phòng A',
        })['grant']
        cls.grant_lost = Grant.tp_save_announcement_grant({
            'user_id': cls.lost.id, 'allow_users': True, 'allow_departments': False, 'allow_company': False,
            'limit_by_department': True, 'department_ids': [cls.dept_a.id],
            'grant_reason': 'Quyền sẽ bị thu',
        })['grant']

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _user(cls, login, name, group, dept):
        user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name, 'login': login, 'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)], 'group_ids': [Command.set([group.id])],
        })
        cls.env['hr.employee'].create({
            'name': name, 'company_id': cls.company.id, 'department_id': dept.id,
            'user_id': user.id, 'date_version': fields.Date.today(),
            'tp_employee_code': free_employee_code(cls.env),
        })
        return user

    def _save(self, user, name, targets, publish=True, **extra):
        vals = {'name': name, 'body': 'Nội dung', 'body_html': f'<p>{name}</p>',
                'audience_scope': 'users', 'target_user_ids': targets.ids}
        vals.update(extra)
        res = self.env['tp.announcement'].with_user(user).tp_save_announcement(vals, publish_now=publish)
        self.assertTrue(res['ok'], res)
        return self.env['tp.announcement'].browse(res['id'])

    def _attach(self, rec, user):
        att = self.env['ir.attachment'].sudo().create({
            'name': 'quy-dinh.txt', 'raw': b'noi dung tep thu nghiem', 'res_model': 'tp.announcement', 'res_id': rec.id,
        })
        rec.with_user(user)._tp_attach_uploaded_file(att)
        return att

    # ------------------------------------------------------------------
    def test_01_authority_split_original_vs_delegated(self):
        Ann = self.env['tp.announcement']
        sys_auth = Ann.with_user(self.admin).tp_announcement_nav_data()
        self.assertTrue(sys_auth['nav']['is_announcement_admin'])
        self.assertTrue(sys_auth['nav']['can_manage_grants'])
        self.assertTrue(sys_auth['nav']['can_view_audit'])
        self.assertFalse(sys_auth['authority']['is_delegated_admin'])

        del_auth = Ann.with_user(self.deleg).tp_announcement_nav_data()
        self.assertFalse(del_auth['nav']['is_announcement_admin'])
        self.assertFalse(del_auth['nav']['can_manage_grants'])
        self.assertFalse(del_auth['nav']['can_view_audit'])
        self.assertTrue(del_auth['nav']['can_publish'])
        self.assertTrue(del_auth['authority']['publish_unrestricted'])
        self.assertTrue(del_auth['authority']['allow_company'])

        holder = Ann.with_user(self.sender).tp_announcement_nav_data()
        self.assertTrue(holder['nav']['can_publish'])
        self.assertFalse(holder['nav']['is_announcement_admin'])
        emp = Ann.with_user(self.recv1).tp_announcement_nav_data()
        self.assertFalse(emp['nav']['can_publish'])
        self.assertFalse(emp['nav']['show_publish_group'])

    def test_02_delegated_admin_blocked_from_administration_rpcs(self):
        Ann = self.env['tp.announcement'].with_user(self.deleg)
        Grant = self.env['tp.announcement.grant'].with_user(self.deleg)
        with self.assertRaises(AccessError):
            Ann.tp_announcement_list_data({'mode': 'all'})
        with self.assertRaises(AccessError):
            Ann.tp_announcement_admin_log({})
        with self.assertRaises(AccessError):
            Grant.tp_announcement_grant_list_data({})
        with self.assertRaises(AccessError):
            Grant.tp_save_announcement_grant({
                'user_id': self.recv1.id, 'allow_users': True, 'limit_by_department': False,
                'grant_reason': 'Admin ủy quyền cấp lén',
            })
        # Authorisation comes before payload validation: an empty payload is refused as access, not data.
        with self.assertRaises(AccessError):
            Grant.tp_save_announcement_grant({})
        with self.assertRaises(AccessError):
            Grant.tp_announcement_grant_history(self.grant_sender['id'])
        with self.assertRaises(AccessError):
            Grant.tp_revoke_announcement_grant(self.grant_sender['id'], 'Admin ủy quyền thu lén')
        with self.assertRaises(AccessError):
            Grant.tp_extend_announcement_grant(self.grant_sender['id'], False, 'Gia hạn lén')
        # Grant ledger ORM read is limited to the delegated admin's own grants (none here)
        self.assertFalse(self.env['tp.announcement.grant'].with_user(self.deleg).search([]))
        with self.assertRaises(AccessError):
            self.env['tp.announcement.grant'].with_user(self.deleg).browse(self.grant_sender['id']).read(['user_id'])
        # Admin log rows of the grant ledger are not readable through ORM either
        hist = self.env['tp.announcement.history'].sudo().search([('grant_id', '=', self.grant_sender['id'])])
        self.assertTrue(hist)
        self.assertFalse(self.env['tp.announcement.history'].with_user(self.deleg).search([('id', 'in', hist.ids)]))

    def test_03_delegated_admin_cannot_read_or_touch_private_announcements_of_others(self):
        private = self._save(self.admin, 'Thông báo riêng gửi nhân viên 2', self.recv2)
        Ann = self.env['tp.announcement'].with_user(self.deleg)
        self.assertFalse(private.with_user(self.deleg)._tp_can_read(self.deleg))
        self.assertFalse(private._tp_is_user_in_audience(self.deleg))
        self.assertFalse(private._tp_can_download_attachment(self.deleg))
        with self.assertRaises(AccessError):
            Ann.tp_announcement_detail_data(private.id)
        with self.assertRaises(AccessError):
            Ann.tp_get_recipient_tracking(private.id, {})
        with self.assertRaises(AccessError):
            Ann.tp_mark_announcement_seen(private.id)
        # ORM search/read/export are scoped by record rules (no delegated-admin ACL bypass)
        self.assertNotIn(private.id, Ann.search([]).ids)
        with self.assertRaises(AccessError):
            private.with_user(self.deleg).read(['name', 'body'])
        with self.assertRaises(AccessError):
            private.with_user(self.deleg).export_data(['name', 'body'])
        with self.assertRaises(AccessError):
            self.env['tp.announcement.recipient'].with_user(self.deleg).browse(private.recipient_ids.ids).read(['user_id'])
        with self.assertRaises(AccessError):
            private.with_user(self.deleg).action_revoke(reason='Admin ủy quyền thu hồi bài người khác')
        with self.assertRaises(AccessError):
            private.with_user(self.deleg).action_revise_published({'name': 'Sửa lén'}, reason='Sửa bài người khác')
        with self.assertRaises(AccessError):
            Ann.tp_takeover_announcement(private.id, 'Tiếp quản lén')
        # Direct ORM create/write/unlink are refused too
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.deleg).create({
                'name': 'Tạo thẳng ORM', 'audience_scope': 'company', 'body': 'x', 'state': 'published',
            })
        with self.assertRaises((AccessError, UserError)):
            private.with_user(self.deleg).write({'name': 'Ghi đè'})

    def test_04_delegated_admin_keeps_own_publishing_and_own_items(self):
        own = self._save(self.deleg, 'Thông báo của admin ủy quyền', self.recv1)
        draft = self._save(self.deleg, 'Nháp của admin ủy quyền', self.recv1, publish=False)
        Ann = self.env['tp.announcement'].with_user(self.deleg)
        sent = Ann.tp_announcement_list_data({'mode': 'sent'})
        self.assertEqual([it['id'] for it in sent['items']], [own.id])
        drafts = Ann.tp_announcement_list_data({'mode': 'drafts'})
        self.assertEqual([it['id'] for it in drafts['items']], [draft.id])
        detail = Ann.tp_announcement_detail_data(own.id)
        self.assertTrue(detail['can_revise'])
        self.assertFalse(detail['is_intervention'])
        own.with_user(self.deleg).action_revise_published({'name': 'Thông báo của admin ủy quyền (v2)'}, reason='Bổ sung')
        self.assertEqual(own.version, 2)
        # Company-wide publishing remains available to the delegated admin
        comp = self.env['tp.announcement'].with_user(self.deleg).tp_save_announcement({
            'name': 'Toàn công ty bởi admin ủy quyền', 'body': 'x', 'audience_scope': 'company',
        }, publish_now=True)
        self.assertTrue(comp['ok'])

    def test_05_system_admin_reads_all_but_personal_inbox_stays_personal(self):
        private = self._save(self.deleg, 'Thông báo riêng của admin ủy quyền', self.recv2)
        draft = self._save(self.sender, 'Nháp người được cấp', self.recv1, publish=False)
        Ann = self.env['tp.announcement'].with_user(self.admin)
        all_ids = [it['id'] for it in Ann.tp_announcement_list_data({'mode': 'all', 'page_size': 50})['items']]
        self.assertIn(private.id, all_ids)
        self.assertIn(draft.id, all_ids)
        inbox_ids = [it['id'] for it in Ann.tp_announcement_list_data({'mode': 'inbox', 'page_size': 50})['items']]
        self.assertNotIn(private.id, inbox_ids)
        self.assertFalse(private._tp_is_user_in_audience(self.admin))
        detail = Ann.tp_announcement_detail_data(private.id)
        self.assertTrue(detail['is_admin_view'])
        self.assertTrue(detail['can_view_tracking'])
        self.assertTrue(detail['is_intervention'])
        # Viewing as admin never creates seen rows
        self.assertFalse(private.recipient_ids.filtered(lambda r: r.user_id == self.admin))
        # No silent edit of someone else's draft: the owner keeps it until takeover
        with self.assertRaises(AccessError):
            Ann.tp_save_announcement({'id': draft.id, 'name': 'Sửa lén nháp', 'body': 'x',
                                      'audience_scope': 'users', 'target_user_ids': self.recv1.ids})
        with self.assertRaises(AccessError):
            draft.with_user(self.admin).action_publish()
        with self.assertRaises(UserError):
            Ann.tp_takeover_announcement(draft.id, 'Người soạn vẫn còn quyền')

    def test_06_system_admin_intervention_is_logged_with_reason(self):
        pub = self._save(self.sender, 'Thông báo cần can thiệp', self.recv1)
        with self.assertRaises(ValidationError):
            pub.with_user(self.admin).action_revise_published({'name': 'x'}, reason='  ')
        pub.with_user(self.admin).action_revise_published({'name': 'Thông báo đã can thiệp'}, reason='Sai số liệu')
        h = pub.history_ids.filtered(lambda r: r.action_type == 'admin_intervene')
        self.assertEqual(len(h), 1)
        self.assertEqual(h.reason, 'Sai số liệu')
        self.assertEqual(h.subject_user_id, self.sender)
        self.assertEqual(h.company_id, self.company)
        pub.with_user(self.admin).action_revoke(reason='Thu hồi theo chỉ đạo')
        self.assertEqual(pub.state, 'revoked')
        self.assertEqual(len(pub.history_ids.filtered(lambda r: r.action_type == 'admin_intervene')), 2)
        # Published announcements can never be deleted, even by the system admin
        with self.assertRaises(UserError):
            pub.with_user(self.admin).unlink()
        # The log itself is immutable
        with self.assertRaises(AccessError):
            h.with_user(self.admin).write({'reason': 'sửa log'})
        with self.assertRaises(UserError):
            h.with_user(self.admin).unlink()
        log = self.env['tp.announcement'].with_user(self.admin).tp_announcement_admin_log({'action': 'admin_intervene'})
        self.assertGreaterEqual(log['total'], 2)

    def test_07_lost_publisher_read_only_and_takeover_of_draft(self):
        pub = self._save(self.lost, 'Đã phát trước khi mất quyền', self.recv1)
        draft = self._save(self.lost, 'Nháp bỏ dở', self.recv1, publish=False)
        att = self._attach(draft, self.lost)
        self.env['tp.announcement.grant'].with_user(self.admin).tp_revoke_announcement_grant(self.grant_lost['id'], 'Chuyển công tác')
        Lost = self.env['tp.announcement'].with_user(self.lost)
        nav = Lost.tp_announcement_nav_data()['nav']
        self.assertFalse(nav['can_publish'])
        self.assertTrue(nav['show_publish_group'])  # history stays visible, read-only
        sent = Lost.tp_announcement_list_data({'mode': 'sent'})
        self.assertTrue(all(not it['can_manage'] for it in sent['items']))
        with self.assertRaises(AccessError):
            pub.with_user(self.lost).action_revoke(reason='Hết quyền vẫn thử')
        with self.assertRaises(AccessError):
            draft.with_user(self.lost).action_publish()
        with self.assertRaises(AccessError):
            Lost.tp_delete_draft(draft.id)

        Admin = self.env['tp.announcement'].with_user(self.admin)
        rows = Admin.tp_announcement_list_data({'mode': 'all', 'tab': 'takeover', 'page_size': 50})
        ids = [it['id'] for it in rows['items']]
        self.assertIn(draft.id, ids)
        self.assertIn(pub.id, ids)
        self.assertTrue(next(it for it in rows['items'] if it['id'] == draft.id)['can_takeover'])
        self.assertFalse(next(it for it in rows['items'] if it['id'] == pub.id)['can_takeover'])
        with self.assertRaises(ValidationError):
            Admin.tp_takeover_announcement(draft.id, '')
        with self.assertRaises(UserError):
            Admin.tp_takeover_announcement(pub.id, 'Không tiếp quản bài đã phát')
        Admin.tp_takeover_announcement(draft.id, 'Người soạn mất quyền phát')
        self.assertEqual(draft.issuer_user_id, self.admin)
        self.assertIn(att, draft.attachment_ids)
        th = draft.history_ids.filtered(lambda r: r.action_type == 'takeover')
        self.assertEqual(th.subject_user_id, self.lost)
        # Old owner no longer sees it; the admin now continues and publishes it
        self.assertFalse(draft._tp_can_read(self.lost))
        res = draft.with_user(self.admin).action_publish(publish_token='takeover-pub-1')
        self.assertTrue(res['ok'])

    def test_08_grant_ledger_changes_are_logged_and_need_reasons(self):
        Grant = self.env['tp.announcement.grant'].with_user(self.admin)
        gid = self.grant_sender['id']
        with self.assertRaises(ValidationError):
            Grant.tp_save_announcement_grant({
                'id': gid, 'user_id': self.sender.id, 'allow_users': True, 'allow_departments': False,
                'limit_by_department': True, 'department_ids': [self.dept_a.id],
            })
        Grant.tp_save_announcement_grant({
            'id': gid, 'user_id': self.sender.id, 'allow_users': True, 'allow_departments': False,
            'limit_by_department': True, 'department_ids': [self.dept_a.id], 'change_reason': 'Thu hẹp phạm vi',
        })
        end = fields.Datetime.now() + timedelta(days=30)
        Grant.tp_extend_announcement_grant(gid, end.strftime('%Y-%m-%d %H:%M'), 'Gia hạn quý')
        with self.assertRaises(ValidationError):
            Grant.tp_extend_announcement_grant(gid, (end - timedelta(days=10)).strftime('%Y-%m-%d %H:%M'), 'Lùi hạn')
        Grant.tp_revoke_announcement_grant(gid, 'Kết thúc nhiệm vụ')
        hist = Grant.tp_announcement_grant_history(gid)
        kinds = [it['action_type'] for it in hist['items']]
        self.assertEqual(kinds, ['grant_revoke', 'grant_extend', 'grant_update', 'grant_create'])
        self.assertTrue(all(it['reason'] for it in hist['items']))
        self.assertIn('Phạm vi', next(it for it in hist['items'] if it['action_type'] == 'grant_update')['detail'])
        log = self.env['tp.announcement'].with_user(self.admin).tp_announcement_admin_log({'action': 'grant'})
        self.assertGreaterEqual(log['total'], 4)
        self.assertTrue(all(it['action_group'] == 'grant' for it in log['items']))
        # Holder sees own scope only, without the admin's internal note
        mine = self.env['tp.announcement.grant'].with_user(self.lost).tp_my_announcement_grants()
        self.assertTrue(all('grant_reason' not in it for it in mine['items']))

    def test_09_employee_lists_tabs_and_ack_overdue(self):
        ack = self._save(self.admin, 'Cần xác nhận', self.recv1, require_ack=True)
        late = self._save(self.admin, 'Cần xác nhận quá hạn', self.recv1, require_ack=True)
        internal_ctx(late.sudo()).write({'ack_deadline': fields.Datetime.now() - timedelta(days=1)})
        plain = self._save(self.admin, 'Thông báo thường', self.recv1)
        Emp = self.env['tp.announcement'].with_user(self.recv1)
        inbox = Emp.tp_announcement_list_data({'mode': 'inbox'})
        self.assertEqual(inbox['tab_counts']['unread'], 3)
        self.assertEqual(Emp.tp_announcement_list_data({'mode': 'my', 'read_state': 'unread'})['tab'], 'unread')
        Emp.tp_mark_announcement_seen(plain.id)
        self.assertEqual(Emp.tp_announcement_list_data({'mode': 'inbox', 'tab': 'read'})['total'], 1)
        pending = Emp.tp_announcement_list_data({'mode': 'ack', 'tab': 'pending'})
        self.assertEqual({it['id'] for it in pending['items']}, {ack.id, late.id})
        self.assertEqual(pending['items'][0]['id'], late.id)  # earliest deadline first
        overdue = Emp.tp_announcement_list_data({'mode': 'ack', 'tab': 'overdue'})
        self.assertEqual([it['id'] for it in overdue['items']], [late.id])
        # Seen is not acknowledged
        Emp.tp_mark_announcement_seen(ack.id)
        self.assertEqual(Emp.tp_announcement_list_data({'mode': 'ack', 'tab': 'acked'})['total'], 0)
        Emp.tp_acknowledge_announcement(ack.id)
        self.assertEqual(Emp.tp_announcement_list_data({'mode': 'ack', 'tab': 'acked'})['total'], 1)
        with self.assertRaises(AccessError):
            Emp.tp_announcement_list_data({'mode': 'all'})
        self.assertEqual(Emp.tp_announcement_list_data({'mode': 'sent'})['total'], 0)
        # Outsider never sees any of them
        out = self.env['tp.announcement'].with_user(self.outsider).tp_announcement_list_data({'mode': 'inbox'})
        self.assertEqual(out['total'], 0)

    def test_10_grant_holder_scope_and_sent_tabs(self):
        Ann = self.env['tp.announcement'].with_user(self.sender)
        with self.assertRaises(AccessError):
            self._save(self.sender, 'Ngoài phạm vi', self.outsider)
        with self.assertRaises(AccessError):
            Ann.tp_save_announcement({'name': 'Toàn công ty', 'body': 'x', 'audience_scope': 'company'}, publish_now=True)
        with self.assertRaises(AccessError):
            self.env['tp.announcement.grant'].with_user(self.sender).tp_save_announcement_grant({
                'user_id': self.recv1.id, 'allow_users': True, 'limit_by_department': False, 'grant_reason': 'cấp lại',
            })
        a = self._save(self.sender, 'Phát 1', self.recv1)
        b = self._save(self.sender, 'Phát 2', self.recv2)
        a.with_user(self.sender).action_revise_published({'name': 'Phát 1 (v2)'}, reason='Cập nhật')
        b.with_user(self.sender).action_revoke(reason='Sai đối tượng')
        tabs = Ann.tp_announcement_list_data({'mode': 'sent'})['tab_counts']
        self.assertEqual(tabs, {'all': 2, 'active': 1, 'revoked': 1, 'superseded': 1})
        row = Ann.tp_announcement_list_data({'mode': 'sent', 'tab': 'active'})['items'][0]
        self.assertEqual(row['total_recipients'], 1)
        self.assertIn('seen_count', row)
