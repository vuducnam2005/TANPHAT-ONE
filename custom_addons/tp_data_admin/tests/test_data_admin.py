"""DATA-ADMIN-001 — 16 mandatory scenarios + row delete on "Yêu cầu chấm công" (synthetic fixtures only, rolled back after each test).

Never touches real people or production data: every user, employee, company, punch and request is
created here with a "Synthetic" name inside the test transaction.
"""
import base64
import json
from datetime import date, time, timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.tp_data_admin.models.common import INCLUDE_TRASHED, MAX_BATCH, PURGE_CONFIRM_TEXT
from odoo.addons.tp_hr_attendance.models.attendance_common import DEFAULT_TZ, internal, local_to_utc
from odoo.addons.tp_hr_attendance.tests.common import AttendanceCase
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE
from odoo.addons.tp_request.models.request_common import internal as req_internal

MON_DAY = date(2026, 11, 9)
TUE_DAY = date(2026, 11, 10)
WED_DAY = date(2026, 11, 11)


@tagged('post_install', '-at_install', 'tp_data_admin')
class TestDataAdmin(AttendanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.supreme = Users.create({
            'name': 'Synthetic DA Supreme', 'login': 'da001.synthetic.supreme',
            'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
            'group_ids': [Command.set([
                cls.env.ref('base.group_user').id, cls.env.ref('base.group_system').id,
                cls.env.ref('tp_admin_delegation.group_original_admin').id,
                cls.env.ref('tp_admin_delegation.group_supreme_admin').id,
            ])],
        })
        # Direct manager (DEC-081) so synthetic employees can submit corrections; reviewed by the supreme admin.
        Roster = cls.env['hr.employee'].with_company(cls.company).with_context(_tp_roster_write=_ROSTER_WRITE)
        cls.emp_boss = Roster.create({'name': 'Synthetic DA Quản lý', 'company_id': cls.company.id,
                                      'department_id': cls.dept.id, 'tp_employee_code': 'TP951',
                                      'user_id': cls.supreme.id})
        cls.emp_a.with_context(_tp_roster_write=_ROSTER_WRITE).write({'parent_id': cls.emp_boss.id})
        cls.company_b = cls.env['res.company'].create({'name': 'Synthetic DA Công Ty B'})
        cls.emp_b_company = cls.env['hr.employee'].with_company(cls.company_b).with_context(
            _tp_roster_write=_ROSTER_WRITE).create({
                'name': 'Synthetic DA NV Công Ty B', 'tp_employee_code': 'TP952', 'company_id': cls.company_b.id})

    # ------------------------------------------------------------------ helpers
    def _user(self, login, groups=('base.group_user',), companies=None):
        companies = companies or self.company
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'company_id': companies[:1].id,
            'company_ids': [Command.set(companies.ids)],
            'group_ids': [Command.set([self.env.ref(g).id for g in groups])],
        })

    def _delegate(self, user, level, operation='grant', company=None):
        company = company or self.company
        self.env['tp.admin.delegation'].with_user(self.supreme).with_context(
            allowed_company_ids=[company.id])._change(user, company, operation, f'Synthetic {operation} {level}',
                                                      admin_level=level)

    def _sys_admin(self, login='da001.synthetic.sysadmin'):
        user = self._user(login)
        self._delegate(user, 'system_admin')
        return user

    def _reg_admin(self, login='da001.synthetic.regadmin'):
        user = self._user(login)
        self._delegate(user, 'admin')
        return user

    def svc(self, user):
        return self.env_for(user)['tp.data.admin']

    def run_op(self, user, model, ids, op, reason='Synthetic lý do', confirm=None, key=None, options=None):
        svc = self.svc(user)
        preview = svc.tp_preview(model, list(ids), op, options)
        self.assertFalse(preview['blockers'], preview['blockers'])
        return svc.tp_execute(model, list(ids), op, reason,
                              confirm_text=confirm if confirm is not None else (PURGE_CONFIRM_TEXT if op == 'purge' else ''),
                              expected_digest=preview['digest'], operation_key=key, options=options)

    def entry(self, model, res_id, state=None):
        domain = [('res_model', '=', model), ('res_id', '=', res_id)]
        if state:
            domain.append(('state', '=', state))
        return self.env['tp.data.trash'].sudo().search(domain, order='id desc', limit=1)

    def _enti_source(self):
        Source = self.env['tp.hr.attendance.source'].sudo()
        found = Source.search([('company_id', '=', self.company.id), ('namespace', '=', 'enti-da001')], limit=1)
        return found or internal(Source).create({
            'name': 'Synthetic ENTI DA', 'company_id': self.company.id, 'kind': 'enti_api', 'namespace': 'enti-da001',
            'state': 'ready', 'live_enabled': True, 'location_name': 'Văn phòng Synthetic'})

    def seed_enti(self, employee, work_date, vao='08:00', ra='17:00'):
        source = self._enti_source()
        EntiDay = internal(self.env['tp.hr.attendance.enti.day'])
        rec = EntiDay.create({
            'source_id': source.id, 'key_nv': f'ENTI-{employee.id}', 'work_date': work_date, 'employee_id': employee.id,
            'vao_dau': vao, 'ra_cuoi': ra,
            'check_in_dt': local_to_utc(work_date, time(*map(int, vao.split(':'))), DEFAULT_TZ),
            'check_out_dt': local_to_utc(work_date, time(*map(int, ra.split(':'))), DEFAULT_TZ),
            'di_muon': 0, 've_som': 0, 'raw_json': json.dumps({'vaoDau': vao, 'raCuoi': ra}),
        })
        rec._tp_project_to_canonical()
        return rec

    def corr_model(self, user):
        return self.env_for(user)['tp.hr.attendance.correction'].with_company(self.company)

    def admin_edit(self, employee, work_date, start, end, user=None):
        res = self.corr_model(user or self.supreme).tp_admin_edit_day(employee.id, work_date.isoformat(), start, end,
                                                                      'Synthetic sửa công')
        return self.env['tp.hr.attendance.correction'].sudo().browse(res['id'])

    def att_log(self, company=None, action='synthetic_log'):
        company = company or self.company
        return internal(self.env['tp.hr.attendance.log']).create({
            'model': 'res.company', 'res_id': company.id, 'action': action, 'actor_id': self.supreme.id,
            'company_id': company.id, 'detail': '{}'})

    def request(self, state='draft', user=None):
        rtype = self.env.ref('tp_request.type_equipment_repair')
        req = req_internal(self.env['tp.request']).create({
            'title': 'Synthetic DA đơn', 'type_id': rtype.id, 'company_id': self.company.id,
            'requester_user_id': (user or self.viewer).id, 'requester_name_snap': 'Synthetic Người Một'})
        if state != 'draft':
            req_internal(req).write({'approval_state': state})
        return req

    def history(self, req):
        return req_internal(self.env['tp.request.history']).create({
            'request_id': req.id, 'actor_id': self.supreme.id, 'actor_name': 'Synthetic DA Supreme', 'action': 'create'})

    def fingerprint(self, employee, work_date):
        from odoo.addons.tp_data_admin.models.adapters import effect_fingerprint
        return effect_fingerprint(self.env, self.company, employee, work_date)

    def room(self, code='DA-R1'):
        return self.env['tp.meeting.room'].sudo().create({'code': code, 'name': f'Synthetic phòng {code}',
                                                          'company_id': self.company.id, 'capacity': 8})

    def event(self, room=None, days=2, name='Synthetic họp'):
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=days)
        vals = {'name': name, 'start': start, 'stop': start + timedelta(hours=1), 'user_id': self.supreme.id}
        if room:
            vals.update(tp_room_id=room.id)
        return self.env['calendar.event'].sudo().with_context(no_mail_to_attendees=True).create(vals)

    # ------------------------------------------------------------------ 1
    def test_01_supreme_full_cycle(self):
        """Admin hệ thống tối cao: thêm/sửa (ghi chú), thùng rác, khôi phục, xóa vĩnh viễn trên nhiều loại dữ liệu."""
        self.seed_enti(self.emp_a, MON_DAY)
        corr = self.admin_edit(self.emp_a, MON_DAY, 8.5, 17.5)
        before = self.fingerprint(self.emp_a, MON_DAY)
        Corr = self.corr_model(self.supreme)

        # Sửa: ghi chú quản trị không đổi giờ công
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'note', reason='Ghi chú kiểm tra')
        self.assertEqual(corr.tp_admin_note, 'Ghi chú kiểm tra')
        self.assertEqual(corr.tp_admin_note_by_id, self.supreme)
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), before)

        # Thùng rác → ẩn khỏi lịch sử, công giữ nguyên → khôi phục
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'trash')
        self.assertTrue(corr.tp_history_hidden)
        history = Corr.tp_admin_edit_info(self.emp_a.id, MON_DAY.isoformat())['history']
        self.assertNotIn(corr.id, [h['id'] for h in history])
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), before)
        entry = self.entry('tp.hr.attendance.correction', corr.id, 'trashed')
        self.assertEqual((entry.deleted_by_id, entry.reason, entry.model_label), (self.supreme, 'Synthetic lý do',
                                                                                  'Lịch sử chỉnh sửa công / phiếu điều chỉnh'))
        self.run_op(self.supreme, 'tp.data.trash', entry.ids, 'restore')
        self.assertFalse(corr.tp_history_hidden)
        self.assertEqual(entry.state, 'restored')

        # Lịch, phòng họp, việc cá nhân, nhật ký
        room = self.room()
        event = self.event(room)
        self.assertEqual(event.tp_room_booking_state, 'confirmed')
        self.run_op(self.supreme, 'calendar.event', event.ids, 'trash')
        self.assertFalse(event.active)
        self.assertEqual(event.tp_room_booking_state, 'cancelled')
        self.run_op(self.supreme, 'tp.data.trash', self.entry('calendar.event', event.id, 'trashed').ids, 'restore')
        self.assertTrue(event.active)
        self.assertEqual(event.tp_room_booking_state, 'cancelled', 'Khôi phục không tự đặt lại phòng')
        task = self.env['project.task'].sudo().create({'name': 'Synthetic việc DA', 'user_ids': [Command.set(self.supreme.ids)]})
        self.run_op(self.supreme, 'project.task', task.ids, 'trash')
        self.assertFalse(task.active)
        self.run_op(self.supreme, 'project.task', task.ids, 'purge')
        self.assertFalse(task.exists())
        log = self.att_log()
        self.run_op(self.supreme, 'tp.hr.attendance.log', log.ids, 'trash')
        self.assertFalse(self.env['tp.hr.attendance.log'].sudo().search([('id', '=', log.id)]))
        self.run_op(self.supreme, 'tp.hr.attendance.log', log.ids, 'purge')
        self.assertFalse(self.env['tp.hr.attendance.log'].sudo().with_context(**{INCLUDE_TRASHED: True}).browse(log.id).exists())
        self.assertEqual(self.entry('tp.hr.attendance.log', log.id).state, 'purged')
        logs = self.env['tp.data.admin.log'].sudo().search([('actor_id', '=', self.supreme.id), ('result', '=', 'ok')])
        self.assertGreaterEqual(len(logs), 9)
        self.assertEqual(logs[:1].actor_tier, 'supreme_admin')

    # ------------------------------------------------------------------ 2
    def test_02_system_admin_same_rights(self):
        """Admin hệ thống (được cấp) thao tác tương tự Admin tối cao."""
        sysadm = self._sys_admin()
        self.assertTrue(self.svc(sysadm).tp_capabilities()['can_manage'])
        log = self.att_log()
        self.run_op(sysadm, 'tp.hr.attendance.log', log.ids, 'trash')
        entry = self.entry('tp.hr.attendance.log', log.id, 'trashed')
        self.run_op(sysadm, 'tp.data.trash', entry.ids, 'restore')
        self.run_op(sysadm, 'tp.hr.attendance.log', log.ids, 'purge')
        self.assertFalse(log.exists())
        self.seed_enti(self.emp_b, TUE_DAY)
        day = self.day(self.emp_b, TUE_DAY)
        self.run_op(sysadm, 'tp.hr.attendance.day', day.ids, 'trash', reason='Synthetic xóa công')
        self.assertFalse(self.day(self.emp_b, TUE_DAY))
        self.assertEqual(self.env['tp.data.admin.log'].sudo().search([('actor_id', '=', sysadm.id)], limit=1).actor_tier,
                         'system_admin')

    # ------------------------------------------------------------------ 3
    def test_03_business_admin_keeps_old_rights(self):
        """Admin cấp "admin" không nhận quyền mới; guard cũ vẫn chặn."""
        reg = self._reg_admin()
        log = self.att_log()
        svc = self.svc(reg)
        self.assertFalse(svc.tp_capabilities()['can_manage'])
        for op in ('trash', 'purge'):
            with self.assertRaises(AccessError):
                svc.tp_preview('tp.hr.attendance.log', log.ids, op)
            with self.assertRaises(AccessError):
                svc.tp_execute('tp.hr.attendance.log', log.ids, op, 'x', confirm_text=PURGE_CONFIRM_TEXT)
        with self.assertRaises(AccessError):
            self.env_for(reg)['tp.data.admin.wizard'].tp_open('tp.hr.attendance.log', log.ids, 'trash')
        with self.assertRaises(AccessError):
            self.env_for(reg)['tp.data.trash'].search([])
        with self.assertRaises(AccessError):
            self.env_for(reg)['tp.hr.attendance.log'].browse(log.id).unlink()
        group = self.env.ref('tp_admin_delegation.group_original_admin')
        self.assertNotIn(group, reg.all_group_ids)
        bound = self.env.ref('tp_data_admin.action_bind_att_log_trash')
        self.assertEqual(bound.group_ids, group)
        self.assertTrue(log.exists())

    # ------------------------------------------------------------------ 4
    def test_04_employee_rpc_blocked(self):
        """Nhân viên không gọi được action mới; context giả không vượt guard."""
        log = self.att_log()
        svc = self.svc(self.viewer)
        self.assertFalse(svc.tp_capabilities()['can_manage'])
        with self.assertRaises(AccessError):
            svc.tp_preview('tp.hr.attendance.log', log.ids, 'trash')
        with self.assertRaises(AccessError):
            svc.with_context(_tp_data_admin=True).tp_execute('tp.hr.attendance.log', log.ids, 'trash', 'x')
        with self.assertRaises(AccessError):
            self.env_for(self.viewer)['tp.data.trash'].with_context(_tp_data_admin=True).create({
                'res_model': 'tp.hr.attendance.log', 'res_id': log.id, 'mechanism': 'hide'})
        with self.assertRaises(AccessError):
            self.env['tp.data.admin.log'].with_context(_tp_data_admin='x').create({
                'actor_id': self.viewer.id, 'operation': 'trash', 'result': 'ok'})
        # Forged "include trashed" context gives an employee nothing extra.
        req = self.request(state='withdrawn', user=self.viewer)
        self.run_op(self.supreme, 'tp.request', req.ids, 'trash')
        self.assertFalse(self.env_for(self.viewer)['tp.request'].with_context(**{INCLUDE_TRASHED: True}).search(
            [('id', '=', req.id)]))
        self.assertTrue(log.exists())

    # ------------------------------------------------------------------ 5
    def test_05_account_protection_untouched(self):
        """Tài khoản, quyền, ủy quyền, ACL, mật khẩu/passkey, nhật ký quản trị không thể đưa qua luồng dữ liệu."""
        svc = self.svc(self.supreme)
        delegation = self.env['tp.admin.delegation'].sudo().search([], limit=1)
        targets = {
            'res.users': self.supreme.ids, 'res.groups': self.env.ref('tp_admin_delegation.group_supreme_admin').ids,
            'hr.employee': self.emp_a.ids, 'ir.access': self.env['ir.access'].sudo().search([], limit=1).ids,
            'res.users.apikeys': [1], 'tp.data.admin.log': [1], 'ir.config_parameter': [1],
            'tp.admin.delegation': delegation.ids or [1], 'res.partner': self.supreme.partner_id.ids,
        }
        for model, ids in targets.items():
            for op in ('trash', 'purge', 'restore'):
                with self.assertRaises(AccessError, msg=f'{model}/{op}'):
                    svc.tp_preview(model, ids, op)
                with self.assertRaises(AccessError, msg=f'{model}/{op}'):
                    svc.tp_execute(model, ids, op, 'x', confirm_text=PURGE_CONFIRM_TEXT)
        self.assertTrue(self.supreme.active)
        self.assertTrue(self.supreme._tp_is_supreme_admin())
        with self.assertRaises(UserError):
            svc.tp_preview('tp.data.trash', [1], 'trash')

    # ------------------------------------------------------------------ 6
    def test_06_trash_then_restore(self):
        """Đơn không hiệu lực vào thùng rác biến mất khỏi danh sách, khôi phục trở lại nguyên vẹn."""
        req = self.request(state='withdrawn')
        hist = self.history(req)
        self.run_op(self.supreme, 'tp.request', req.ids, 'trash')
        Request = self.env['tp.request'].sudo()
        self.assertFalse(Request.search([('id', '=', req.id)]))
        self.assertTrue(self.env_for(self.supreme)['tp.request'].with_context(**{INCLUDE_TRASHED: True}).search(
            [('id', '=', req.id)]))
        # Double trash refused, entry unique
        preview = self.svc(self.supreme).tp_preview('tp.request', req.ids, 'trash')
        self.assertTrue(preview['blockers'])
        self.run_op(self.supreme, 'tp.request', req.ids, 'restore')
        self.assertTrue(Request.search([('id', '=', req.id)]))
        self.assertEqual(req.approval_state, 'withdrawn')
        self.run_op(self.supreme, 'tp.request.history', hist.ids, 'trash')
        self.assertNotIn(hist, req.history_ids)
        self.run_op(self.supreme, 'tp.data.trash', self.entry('tp.request.history', hist.id, 'trashed').ids, 'restore')
        req.invalidate_recordset(['history_ids'])
        self.assertIn(hist, req.history_ids)
        self.assertEqual(self.entry('tp.request', req.id).state, 'restored')

    # ------------------------------------------------------------------ 7
    def test_07_purge_exact_scope_and_strong_confirm(self):
        """Xóa vĩnh viễn đúng bản ghi chọn, cần gõ xác nhận + lý do, không còn nút khôi phục."""
        logs = self.att_log() | self.att_log() | self.att_log()
        keep = logs[2]
        svc = self.svc(self.supreme)
        target = logs[:2]
        with self.assertRaises(UserError):
            svc.tp_execute('tp.hr.attendance.log', target.ids, 'purge', 'Synthetic', confirm_text='xoa')
        with self.assertRaises(UserError):
            svc.tp_execute('tp.hr.attendance.log', target.ids, 'purge', '   ', confirm_text=PURGE_CONFIRM_TEXT)
        self.run_op(self.supreme, 'tp.hr.attendance.log', target.ids, 'purge')
        self.assertFalse(target.exists())
        self.assertTrue(keep.exists())
        entry = self.entry('tp.hr.attendance.log', target[0].id)
        self.assertEqual(entry.state, 'purged')
        self.assertFalse(entry.can_restore)
        self.assertFalse(entry.can_purge)
        with self.assertRaises(UserError):
            svc.tp_execute('tp.data.trash', entry.ids, 'restore', 'Thử khôi phục')
        self.assertEqual(entry.detail['purged_snapshot']['id'], target[0].id)
        # Summary table cannot be purged: guidance to the source action instead.
        self.seed_enti(self.emp_a, WED_DAY)
        preview = svc.tp_preview('tp.hr.attendance.day', self.day(self.emp_a, WED_DAY).ids, 'purge')
        self.assertIn('bảng tổng hợp', ' '.join(preview['blockers']))

    # ------------------------------------------------------------------ 8
    def test_08_links_shared_files_and_catalog(self):
        """Danh mục đang dùng phải chuyển liên kết; tệp dùng chung không mất; lô nguồn có phiên không xóa vật lý."""
        room, spare = self.room('DA-R2'), self.room('DA-R3')
        event = self.event(room, days=-3)
        svc = self.svc(self.supreme)
        preview = svc.tp_preview('tp.meeting.room', room.ids, 'purge')
        self.assertTrue(any('Phòng thay thế' in b for b in preview['blockers']))
        with self.assertRaises(UserError):
            svc.tp_execute('tp.meeting.room', room.ids, 'purge', 'x', confirm_text=PURGE_CONFIRM_TEXT)
        self.run_op(self.supreme, 'tp.meeting.room', room.ids, 'purge', options={'target_room_id': spare.id})
        self.assertFalse(room.exists())
        self.assertEqual(event.tp_room_id, spare)
        # Room with an upcoming confirmed booking cannot even be archived.
        self.event(spare, days=3)
        self.assertTrue(svc.tp_preview('tp.meeting.room', spare.ids, 'trash')['blockers'])

        # Shared file content: deleting one correction's evidence never breaks another attachment with same bytes.
        corr = self.env_for(self.viewer)['tp.hr.attendance.correction'].create({
            'work_date': MON_DAY, 'requested_in': 8.0, 'requested_out': 17.0, 'reason': 'Synthetic',
            'evidence_file': base64.b64encode(b'synthetic-shared-bytes').decode(), 'evidence_name': 'mc.txt'})
        other = self.env['ir.attachment'].sudo().create({'name': 'Synthetic dùng chung', 'raw': b'synthetic-shared-bytes'})
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'purge')
        self.assertFalse(corr.exists())
        other.invalidate_recordset()
        self.assertEqual(bytes(getattr(other.raw, 'content', other.raw)), b'synthetic-shared-bytes')

        # Import batch still proving sessions: physical purge refused with the dependency named; hiding is display-only.
        from odoo.addons.tp_hr_attendance.tests.common import report
        batch = self.run_batch(report([{'code': '991', 'name': 'Synthetic Người Một', 'times': [('07:55', '17:02')]}],
                                      WED_DAY, 1))
        self.assertTrue(self.env['tp.hr.attendance.session'].sudo().search_count([('batch_id', '=', batch.id)]))
        blockers = svc.tp_preview('tp.hr.attendance.batch', batch.ids, 'purge')['blockers']
        self.assertTrue(any(batch.batch_code in b for b in blockers), blockers)
        before = self.fingerprint(self.emp_a, WED_DAY)
        self.run_op(self.supreme, 'tp.hr.attendance.batch', batch.ids, 'trash')
        listed = self.env_for(self.supreme)['tp.hr.attendance.batch'].web_search_read([('id', '=', batch.id)], {'id': {}})
        self.assertEqual(listed['length'], 0)
        self.assertTrue(self.env['tp.hr.attendance.batch'].sudo().search([('id', '=', batch.id)]))
        self.assertEqual(self.fingerprint(self.emp_a, WED_DAY), before)

    # ------------------------------------------------------------------ 9
    def test_09_history_delete_keeps_effective_attendance(self):
        """Xóa lịch sử công (thùng rác + xóa vĩnh viễn) không làm công quay về số cũ, giữ cờ chống ENTI."""
        enti = self.seed_enti(self.emp_a, MON_DAY, '08:00', '17:00')
        corr = self.admin_edit(self.emp_a, MON_DAY, 8.5, 17.5)
        after_edit = self.fingerprint(self.emp_a, MON_DAY)
        self.assertEqual(self.day(self.emp_a, MON_DAY).in_time, '08:30')
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'trash')
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), after_edit)
        entry = self.entry('tp.hr.attendance.correction', corr.id, 'trashed')
        result = self.run_op(self.supreme, 'tp.data.trash', entry.ids, 'purge', reason='Dọn lịch sử')
        self.assertFalse(corr.exists())
        carrier = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY), ('state', '=', 'approved')])
        self.assertEqual(len(carrier), 1)
        self.assertTrue(carrier.tp_history_hidden, 'Nguồn bảo toàn giữ trạng thái ẩn của dòng lịch sử')
        self.assertEqual(carrier.reviewer_id, self.supreme)
        self.assertIn('Bảo toàn hiệu lực', carrier.reason)
        self.assertEqual(entry.preserved_ref, carrier.name)
        self.assertTrue(result['detail']['preserved'])
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), after_edit)
        # ENTI re-sync with new punches still cannot overwrite the admin decision.
        internal(enti).write({'ra_cuoi': '18:00', 'check_out_dt': local_to_utc(MON_DAY, time(18, 0), DEFAULT_TZ)})
        enti._tp_project_to_canonical()
        self.assertEqual(self.day(self.emp_a, MON_DAY).in_time, '08:30')
        self.assertEqual(self.day(self.emp_a, MON_DAY).out_time, '17:30')
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), after_edit)
        sessions = self.env['tp.hr.attendance.session'].sudo().with_context(active_test=False).search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY)])
        self.assertFalse(sessions.filtered(lambda s: not s.correction_id and s.source == 'correction'))

    # ------------------------------------------------------------------ 10
    def test_10_enti_never_restores_deleted_day(self):
        """Công ngày đã xóa (thùng rác) không được ENTI tạo lại, kể cả khi xóa vĩnh viễn phiếu xóa công."""
        enti = self.seed_enti(self.emp_a, TUE_DAY, '08:05', '17:05')
        day = self.day(self.emp_a, TUE_DAY)
        self.run_op(self.supreme, 'tp.hr.attendance.day', day.ids, 'trash', reason='Nghỉ không phép')
        self.assertFalse(self.day(self.emp_a, TUE_DAY))
        tomb = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', TUE_DAY), ('operation_kind', '=', 'clear_day')])
        day_entry = self.entry('tp.hr.attendance.day', tomb.id, 'trashed')
        self.assertTrue(day_entry)
        enti._tp_project_to_canonical()
        self.assertFalse(self.day(self.emp_a, TUE_DAY))
        # Purge the deletion slip from history: a carrier tombstone keeps the day deleted.
        self.run_op(self.supreme, 'tp.hr.attendance.correction', tomb.ids, 'purge', reason='Dọn phiếu xóa')
        self.assertFalse(tomb.exists())
        enti._tp_project_to_canonical()
        self.assertFalse(self.day(self.emp_a, TUE_DAY))
        cell = self.fingerprint(self.emp_a, TUE_DAY)
        self.assertTrue(cell['cleared'])
        # "Hoàn tác xóa công" follows the carrier and re-projects ENTI.
        day_entry.invalidate_recordset()
        self.assertNotEqual(day_entry.res_id, tomb.id)
        preview = self.svc(self.supreme).tp_preview('tp.data.trash', day_entry.ids, 'restore')
        self.assertFalse(preview['blockers'], preview['blockers'])
        self.run_op(self.supreme, 'tp.data.trash', day_entry.ids, 'restore', reason='Hoàn tác do xóa nhầm')
        self.assertEqual(self.day(self.emp_a, TUE_DAY).in_time, '08:05')
        self.assertEqual(day_entry.state, 'restored')
        # Dashboard deletions land in the trash too.
        self.corr_model(self.supreme).tp_admin_delete_day(self.emp_a.id, TUE_DAY.isoformat(), 'Xóa từ bảng công')
        tomb2 = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', TUE_DAY), ('state', '=', 'approved'),
            ('operation_kind', '=', 'clear_day')])
        self.assertTrue(self.entry('tp.hr.attendance.day', tomb2.id, 'trashed'))

    # ------------------------------------------------------------------ 11
    def test_11_request_bridge_intact(self):
        """Bản chiếu tp.request đi cùng phiếu công gốc; không thao tác lệch 1-1; đơn đã duyệt phải xử lý hiệu lực trước."""
        self.seed_enti(self.emp_a, MON_DAY)
        corr = self.env_for(self.viewer)['tp.hr.attendance.correction'].create({
            'work_date': MON_DAY, 'requested_in': 8.25, 'requested_out': 17.25, 'reason': 'Synthetic quên chấm'})
        corr.action_submit()
        self.env_for(self.supreme)['tp.hr.attendance.correction'].browse(corr.id).action_approve()
        projection = corr.sudo().tp_request_id
        self.assertTrue(projection)
        self.assertEqual(projection.approval_state, 'approved')
        svc = self.svc(self.supreme)
        self.assertTrue(svc.tp_preview('tp.request', projection.ids, 'trash')['blockers'])
        before = self.fingerprint(self.emp_a, MON_DAY)
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'trash')
        self.assertFalse(self.env['tp.request'].sudo().search([('id', '=', projection.id)]))
        self.run_op(self.supreme, 'tp.data.trash', self.entry('tp.hr.attendance.correction', corr.id, 'trashed').ids, 'restore')
        self.assertTrue(self.env['tp.request'].sudo().search([('id', '=', projection.id)]))
        self.run_op(self.supreme, 'tp.hr.attendance.correction', corr.ids, 'purge')
        self.assertFalse(projection.exists())
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), before)
        carrier = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', self.emp_a.id), ('work_date', '=', MON_DAY), ('state', '=', 'approved')])
        self.assertFalse(carrier.tp_request_id)
        self.assertFalse(self.env['tp.request'].sudo().with_context(**{INCLUDE_TRASHED: True}).search(
            [('attendance_correction_id', '=', carrier.id)]))
        approved = self.request(state='approved')
        self.assertTrue(svc.tp_preview('tp.request', approved.ids, 'trash')['blockers'])
        with self.assertRaises(UserError):
            svc.tp_execute('tp.request', approved.ids, 'trash', 'x')

    # ------------------------------------------------------------------ 12
    def test_12_revoked_while_dialog_open(self):
        """Thu hồi quyền khi popup đang mở: lần xác nhận kế tiếp bị từ chối, dữ liệu nguyên vẹn."""
        sysadm = self._sys_admin()
        log = self.att_log()
        action = self.env_for(sysadm)['tp.data.admin.wizard'].tp_open('tp.hr.attendance.log', log.ids, 'trash')
        wizard = self.env_for(sysadm)['tp.data.admin.wizard'].browse(action['res_id'])
        wizard.reason = 'Synthetic'
        self._delegate(sysadm, 'system_admin', operation='revoke')
        with self.assertRaises(AccessError):
            wizard.action_confirm()
        self.assertTrue(self.env['tp.hr.attendance.log'].sudo().search([('id', '=', log.id)]))
        self.assertFalse(self.entry('tp.hr.attendance.log', log.id))

    # ------------------------------------------------------------------ 13
    def test_13_two_admins_concurrently(self):
        """Hai Admin thao tác cùng bản ghi: người sau nhận lỗi xung đột rõ ràng, không ghi đè."""
        sysadm = self._sys_admin()
        log = self.att_log()
        svc_b = self.svc(sysadm)
        preview_b = svc_b.tp_preview('tp.hr.attendance.log', log.ids, 'trash')
        self.run_op(self.supreme, 'tp.hr.attendance.log', log.ids, 'trash')
        with self.assertRaises(UserError):
            svc_b.tp_execute('tp.hr.attendance.log', log.ids, 'trash', 'B cũng xóa', expected_digest=preview_b['digest'])
        entry = self.entry('tp.hr.attendance.log', log.id, 'trashed')
        prev_restore_b = svc_b.tp_preview('tp.data.trash', entry.ids, 'restore')
        self.run_op(self.supreme, 'tp.data.trash', entry.ids, 'restore')
        with self.assertRaises(UserError):
            svc_b.tp_execute('tp.data.trash', entry.ids, 'restore', 'B khôi phục', expected_digest=prev_restore_b['digest'])
        self.assertEqual(self.env['tp.data.trash'].sudo().search_count([('res_model', '=', 'tp.hr.attendance.log'),
                                                                        ('res_id', '=', log.id)]), 1)
        with mute_logger('odoo.sql_db'), self.assertRaises(Exception), self.env.cr.savepoint():
            from odoo.addons.tp_data_admin.models.common import data_admin
            data_admin(self.env['tp.data.trash']).create([
                {'res_model': 'tp.hr.attendance.log', 'res_id': log.id, 'mechanism': 'hide'},
                {'res_model': 'tp.hr.attendance.log', 'res_id': log.id, 'mechanism': 'hide'},
            ])

    # ------------------------------------------------------------------ 14
    def test_14_bulk_retry_no_duplicates_no_scope_escape(self):
        """Nhiều dòng + thử lại cùng mã thao tác: không trùng, không vượt phạm vi, không xử lý một nửa."""
        logs = self.att_log() | self.att_log() | self.att_log()
        key = 'a' * 32
        first = self.run_op(self.supreme, 'tp.hr.attendance.log', logs.ids, 'trash', key=key)
        self.assertEqual(first['count'], 3)
        again = self.svc(self.supreme).tp_execute('tp.hr.attendance.log', logs.ids, 'trash', 'Synthetic lý do', operation_key=key)
        self.assertTrue(again['replayed'])
        self.assertEqual(self.env['tp.data.trash'].sudo().search_count([
            ('res_model', '=', 'tp.hr.attendance.log'), ('res_id', 'in', logs.ids)]), 3)
        with self.assertRaises(UserError):
            self.svc(self.supreme).tp_preview('tp.hr.attendance.log', list(range(1, MAX_BATCH + 2)), 'trash')
        with self.assertRaises(UserError):
            self.svc(self.supreme).tp_execute('tp.hr.attendance.log', logs.ids, 'trash', 'x', operation_key='not-a-key')
        # A mixed selection with one foreign-company row is refused as a whole.
        mine = self.att_log()
        foreign = self.att_log(company=self.company_b)
        with self.assertRaises(AccessError):
            self.svc(self.supreme).tp_execute('tp.hr.attendance.log', (mine | foreign).ids, 'trash', 'x')
        self.assertFalse(self.entry('tp.hr.attendance.log', mine.id))

    # ------------------------------------------------------------------ 15
    def test_15_other_company_blocked(self):
        """Khác công ty bị chặn kể cả với Admin hệ thống có công ty đó nhưng không mở trong phiên."""
        foreign = self.att_log(company=self.company_b)
        with self.assertRaises(AccessError):
            self.svc(self.supreme).tp_preview('tp.hr.attendance.log', foreign.ids, 'trash')
        multi = self._user('da001.synthetic.multi')
        self._delegate(multi, 'system_admin')
        # Later given access to company B (no delegation there): still no data-admin rights on B.
        multi.sudo().write({'company_ids': [Command.link(self.company_b.id)]})
        with self.assertRaises(AccessError):
            self.svc(multi).tp_preview('tp.hr.attendance.log', foreign.ids, 'trash')
        self.assertTrue(foreign.exists())

    # ------------------------------------------------------------------ 16
    def test_16_views_and_error_messages(self):
        """Giao diện native (desktop/mobile) dựng được; lỗi nêu đúng bản ghi; popup không mất nội dung."""
        for model, types in (('tp.data.trash', ('list', 'form', 'search')), ('tp.data.admin.log', ('list', 'form', 'search')),
                             ('tp.data.admin.wizard', ('form',))):
            views = self.env_for(self.supreme)[model].get_views([(False, t) for t in types])
            self.assertEqual(set(views['views']), set(types))
        menu = self.env.ref('tp_data_admin.menu_data_trash')
        self.assertEqual(menu.group_ids, self.env.ref('tp_admin_delegation.group_original_admin'))
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(self.supreme)._visible_menu_ids())
        self.assertNotIn(menu.id, self.env['ir.ui.menu'].with_user(self._reg_admin())._visible_menu_ids())
        # Blocker names the exact record and the way out.
        self.seed_enti(self.emp_a, MON_DAY)
        pending = self.env_for(self.viewer)['tp.hr.attendance.correction'].create({
            'work_date': MON_DAY, 'requested_in': 8.0, 'requested_out': 17.0, 'reason': 'Synthetic'})
        pending.action_submit()
        action = self.env_for(self.supreme)['tp.data.admin.wizard'].tp_open('tp.hr.attendance.correction', pending.ids, 'trash')
        wizard = self.env_for(self.supreme)['tp.data.admin.wizard'].browse(action['res_id'])
        self.assertTrue(wizard.blocked)
        self.assertIn(pending.name, wizard.preview_html)
        self.assertIn('chờ duyệt', wizard.preview_html)
        wizard.reason = 'Lý do giữ nguyên'
        with self.assertRaises(UserError):
            wizard.action_confirm()
        self.assertEqual(wizard.reason, 'Lý do giữ nguyên')
        self.assertFalse(pending.sudo().tp_history_hidden)
        purge = self.env_for(self.supreme)['tp.data.admin.wizard'].tp_open('tp.hr.attendance.log', self.att_log().ids, 'purge')
        purge_wiz = self.env_for(self.supreme)['tp.data.admin.wizard'].browse(purge['res_id'])
        self.assertTrue(purge_wiz.is_purge)
        self.assertIn(PURGE_CONFIRM_TEXT, purge_wiz.preview_html)
        with self.assertRaises((UserError, ValidationError)):
            purge_wiz.write({'reason': 'x', 'confirm_text': 'sai'})
            purge_wiz.action_confirm()

    # ------------------------------------------------------------------ 17
    def test_17_attendance_requests_row_delete(self):
        """Màn "Yêu cầu chấm công": nút Xóa chỉ cho Admin hệ thống; đơn điều chỉnh công đi qua phiếu công gốc."""
        self.seed_enti(self.emp_a, MON_DAY)
        corr = self.env_for(self.viewer)['tp.hr.attendance.correction'].create({
            'work_date': MON_DAY, 'requested_in': 8.25, 'requested_out': 17.25, 'reason': 'Synthetic quên chấm'})
        corr.action_submit()
        self.env_for(self.supreme)['tp.hr.attendance.correction'].browse(corr.id).action_approve()
        projection = corr.sudo().tp_request_id
        before = self.fingerprint(self.emp_a, MON_DAY)

        admin_req = self.env_for(self.supreme)['tp.request']
        rows = admin_req.tp_attendance_requests_data('company', {'page_size': 100})['rows']
        row = next(r for r in rows if r['id'] == projection.id)
        self.assertTrue(row['can_admin_delete'])
        mine = self.env_for(self.viewer)['tp.request'].tp_attendance_requests_data('mine', {'page_size': 100})['rows']
        self.assertTrue(mine)
        self.assertFalse(any(r['can_admin_delete'] for r in mine))
        with self.assertRaises(UserError):
            self.env_for(self.viewer)['tp.request'].tp_admin_open_delete(projection.id)
        with self.assertRaises(UserError):
            self.env_for(self._reg_admin())['tp.request'].tp_admin_open_delete(projection.id)

        action = admin_req.tp_admin_open_delete(projection.id)
        wizard = self.env_for(self.supreme)['tp.data.admin.wizard'].browse(action['res_id'])
        self.assertEqual(wizard.res_model, 'tp.hr.attendance.correction')
        self.assertEqual(wizard.operation, 'trash')
        self.assertFalse(wizard.blocked)
        wizard.reason = 'Synthetic xóa từ màn Yêu cầu chấm công'
        wizard.action_confirm()
        rows = admin_req.tp_attendance_requests_data('company', {'page_size': 100})['rows']
        self.assertNotIn(projection.id, [r['id'] for r in rows])
        self.assertEqual(self.fingerprint(self.emp_a, MON_DAY), before)
        self.assertTrue(self.entry('tp.hr.attendance.correction', corr.id, 'trashed'))
