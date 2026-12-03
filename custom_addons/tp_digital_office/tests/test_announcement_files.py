# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""ANN-UI-002: multi-file announcements — upload policy, idempotency, publish checks, versions, access."""
import hashlib
import io
import json
import zipfile
from unittest.mock import patch

import xlsxwriter
from PIL import Image

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged

from .common import free_employee_code
from odoo.addons.tp_digital_office.models import announcement as ann_module
from odoo.addons.tp_digital_office.models.announcement_files import (
    MAX_FILE_BYTES,
    inspect_upload,
)


def _pdf(text='Tai lieu'):
    body = f'BT /F1 18 Tf 72 720 Td ({text}) Tj ET'.encode()
    objs = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>',
        b'<< /Length %d >>\nstream\n' % len(body) + body + b'\nendstream',
    ]
    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    for i, o in enumerate(objs, 1):
        out.write(b'%d 0 obj\n' % i + o + b'\nendobj\n')
    out.write(b'trailer\n<< /Root 1 0 R >>\n%%EOF\n')
    return out.getvalue()


def _docx():
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr('word/document.xml', '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>')
    return b.getvalue()


def _xlsx():
    b = io.BytesIO()
    wb = xlsxwriter.Workbook(b, {'in_memory': True})
    wb.add_worksheet('Lịch').write(0, 0, 'Ngày')
    wb.close()
    return b.getvalue()


def _png(w=2600, h=1500):
    b = io.BytesIO()
    Image.new('RGB', (w, h), (23, 102, 192)).save(b, 'PNG')
    return b.getvalue()


def _sha1(raw):
    return hashlib.sha1(raw).hexdigest()


@tagged('post_install', '-at_install')
class TestAnnouncementFiles(HttpCase):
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
        cls.dept = cls.env['hr.department'].create({'name': 'Phòng Tệp TB (test)', 'company_id': cls.company.id})
        cls.dept_other = cls.env['hr.department'].create({'name': 'Phòng Ngoài TB (test)', 'company_id': cls.company.id})
        base_group = cls.env.ref('base.group_user')
        cls.sender = cls._user('annf.sender', 'Người phát tệp', base_group, cls.dept)
        cls.recv = cls._user('annf.recv', 'Người nhận tệp', base_group, cls.dept)
        cls.outsider = cls._user('annf.out', 'Người ngoài tệp', base_group, cls.dept_other)
        cls.grant = cls.env['tp.announcement.grant'].with_user(cls.admin).tp_save_announcement_grant({
            'user_id': cls.sender.id, 'allow_users': True, 'allow_departments': True, 'allow_company': False,
            'limit_by_department': True, 'department_ids': [cls.dept.id],
            'grant_reason': 'Kiểm thử tệp đính kèm thông báo',
        })['grant']

    @classmethod
    def _restore_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    @classmethod
    def _user(cls, login, name, group, dept):
        user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': name, 'login': login, 'password': login + '-Pw1!',
            'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set([group.id])],
        })
        cls.env['hr.employee'].create({
            'name': name, 'company_id': cls.company.id, 'department_id': dept.id,
            'user_id': user.id, 'date_version': fields.Date.today(),
            'tp_employee_code': free_employee_code(cls.env),
        })
        return user

    def _draft(self, name='Thông báo kèm tệp', token=None):
        res = self.env['tp.announcement'].with_user(self.sender).tp_save_announcement({
            'name': name, 'body_html': '<p>Nội dung <strong>đính kèm</strong></p>', 'body': 'x',
            'audience_scope': 'departments', 'target_department_ids': [self.dept.id],
            'draft_token': token,
        })
        return self.env['tp.announcement'].browse(res['id'])

    def _upload(self, rec, name, raw, key='', stage=False):
        return rec.with_user(self.sender)._tp_store_upload(name, raw, upload_key=key, stage=stage)

    def _publish(self, rec, expected=None):
        return rec.with_user(self.sender).action_publish(
            publish_token=f'pub-{rec.id}', expected_attachment_ids=expected,
        )

    # ------------------------------------------------------------------
    def test_01_inspect_policy_trusts_bytes_not_names(self):
        self.assertEqual(inspect_upload('rong.pdf', b'')['code'], 'empty')
        self.assertEqual(inspect_upload('lon.pdf', b'%PDF-' + b'0' * MAX_FILE_BYTES)['code'], 'too_large')
        self.assertEqual(inspect_upload('trang.html', b'<p>x</p>')['code'], 'blocked')
        self.assertEqual(inspect_upload('chay.exe', b'MZ\x90\x00')['code'], 'blocked')
        self.assertEqual(inspect_upload('anh.png', b'<svg xmlns="http://www.w3.org/2000/svg" onload="x()"/>')['code'], 'blocked')
        self.assertEqual(inspect_upload('ghi-chu.txt', b'<!DOCTYPE html><html><script>x</script>')['code'], 'blocked')
        self.assertEqual(inspect_upload('gia.pdf', b'chi la van ban')['code'], 'mismatch')
        self.assertEqual(inspect_upload('bao-cao.pdf', _pdf())['mimetype'], 'application/pdf')
        self.assertEqual(inspect_upload('ảnh sơ đồ.png', _png(20, 20))['mimetype'], 'image/png')
        self.assertTrue(inspect_upload('Biên bản.docx', _docx())['mimetype'].endswith('wordprocessingml.document'))
        self.assertTrue(inspect_upload('Lịch trực.xlsx', _xlsx())['mimetype'].endswith('spreadsheetml.sheet'))
        self.assertTrue(inspect_upload('so-lieu.csv', b'a,b\n1,2\n')['ok'])

    def test_02_draft_upload_keeps_bytes_is_idempotent_and_bounded(self):
        rec = self._draft()
        png = _png()
        att, info = self._upload(rec, 'Sơ đồ mặt bằng công trường.png', png, key='k-png')
        self.assertFalse(info['already_uploaded'])
        self.assertEqual(att.checksum, _sha1(png), 'image must be stored byte-identical (no resize)')
        self.assertEqual(att.name, 'Sơ đồ mặt bằng công trường.png')
        # Retry with the same key after a lost response: no second row
        again, info2 = self._upload(rec, 'Sơ đồ mặt bằng công trường.png', png, key='k-png')
        self.assertTrue(info2['already_uploaded'])
        self.assertEqual(again, att)
        self.assertEqual(len(rec.attachment_ids), 1)
        status = self.env['tp.announcement'].with_user(self.sender).tp_announcement_upload_status(rec.id, ['k-png', 'k-none'])
        self.assertEqual(list(status['items']), ['k-png'])
        # Same bytes under another key/name: stored, but flagged as duplicate content
        _twin, info3 = self._upload(rec, 'ban-sao.png', png, key='k-twin')
        self.assertEqual(info3['same_content_as'], 'Sơ đồ mặt bằng công trường.png')
        # Count limit enforced on the server
        with patch.object(ann_module, 'MAX_FILES', 2), self.assertRaises(ValidationError):
            self._upload(rec, 'thu-ba.pdf', _pdf(), key='k-3')
        # Published announcements never accept direct uploads
        self._publish(rec)
        with self.assertRaises(UserError):
            self._upload(rec, 'muon.pdf', _pdf(), key='k-late')
        # Outsider cannot query upload status
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.outsider).tp_announcement_upload_status(rec.id, ['k-png'])

    def test_03_publish_verifies_files_before_writing(self):
        rec = self._draft()
        pdf, docx, xlsx, png = _pdf(), _docx(), _xlsx(), _png(300, 200)
        atts = [self._upload(rec, n, r, key=n)[0] for n, r in (
            ('Quy định.pdf', pdf), ('Biên bản.docx', docx), ('Lịch trực.xlsx', xlsx), ('Ảnh.png', png))]
        ids = [a.id for a in atts]
        Ann = self.env['tp.announcement'].with_user(self.sender)
        counts = (self.env['tp.announcement.recipient'].search_count([]), self.env['tp.announcement.history'].search_count([]))
        check = Ann.tp_announcement_publish_check(rec.id, ids)
        self.assertEqual(check['attachment_count'], 4)
        self.assertEqual(check['preview']['recipient_count'], 1)
        self.assertEqual(rec.state, 'draft')
        self.assertEqual(counts, (self.env['tp.announcement.recipient'].search_count([]), self.env['tp.announcement.history'].search_count([])))
        # UI shows one file fewer / one unknown file -> blocked, nothing written
        with self.assertRaises(ValidationError):
            self._publish(rec, expected=ids[:3])
        with self.assertRaises(ValidationError):
            self._publish(rec, expected=ids + [999999999])
        with patch.object(ann_module, 'attachment_content_present', lambda att: att.name != 'Biên bản.docx'), \
                self.assertRaises(ValidationError):
            self._publish(rec, expected=ids)
        self.assertEqual(rec.state, 'draft')
        self.assertFalse(rec.recipient_ids)
        res = self._publish(rec, expected=ids)
        self.assertTrue(res['ok'])
        self.assertEqual(res['attachment_count'], 4)
        # Same token again: idempotent, no second publish
        self.assertTrue(self._publish(rec, expected=ids).get('already_published'))
        # Recipient reads all four files; v1 snapshot copies are byte-identical
        detail = self.env['tp.announcement'].with_user(self.recv).tp_announcement_detail_data(rec.id)
        self.assertEqual({a['name'] for a in detail['attachments']}, {'Quy định.pdf', 'Biên bản.docx', 'Lịch trực.xlsx', 'Ảnh.png'})
        self.assertEqual({a['kind'] for a in detail['attachments']}, {'pdf', 'word', 'excel', 'image'})
        v1 = rec.version_ids.filtered(lambda v: v.version == 1)
        self.assertEqual(sorted(v1.attachment_ids.mapped('checksum')), sorted(_sha1(r) for r in (pdf, docx, xlsx, png)))

    def test_04_draft_token_and_draft_file_removal(self):
        first = self._draft(token='draft-tok-1')
        second = self._draft(name='Thông báo kèm tệp (lưu lại)', token='draft-tok-1')
        self.assertEqual(first, second, 'retrying the first save must not create a second draft')
        att, _info = self._upload(first, 'bo-di.pdf', _pdf(), key='rm')
        Ann = self.env['tp.announcement'].with_user(self.sender)
        res = Ann.tp_remove_draft_attachment(first.id, att.id)
        self.assertEqual(res['attachments'], [])
        self.assertFalse(att.exists(), 'removed draft file row is deleted (no orphan readable via /web/content)')
        self.assertTrue(Ann.tp_remove_draft_attachment(first.id, att.id).get('already_removed'))
        with self.assertRaises(AccessError):
            self.env['tp.announcement'].with_user(self.outsider).tp_remove_draft_attachment(first.id, 1)

    def test_05_revision_keeps_history_and_only_accepts_own_staged_files(self):
        rec_a = self._draft('Thông báo A')
        rec_b = self._draft('Thông báo B')
        old_pdf = _pdf('cu')
        keep_doc = _docx()
        old_att = self._upload(rec_a, 'Phụ lục cũ.pdf', old_pdf, key='a1')[0]
        self._upload(rec_a, 'Giữ lại.docx', keep_doc, key='a2')
        self._publish(rec_a)
        self._publish(rec_b)
        new_xlsx = _xlsx()
        staged = self._upload(rec_a, 'Phụ lục mới.xlsx', new_xlsx, key='a3', stage=True)[0]
        self.assertFalse(staged.res_id)
        self.assertEqual(staged.tp_ann_stage_id, rec_a)
        # A file staged for A cannot be smuggled into B
        with self.assertRaises(ValidationError):
            rec_b.with_user(self.sender).action_revise_published(
                {'attachment_add_ids': [staged.id]}, reason='Thêm tệp sai thông báo')
        rec_a.with_user(self.sender).action_revise_published(
            {'attachment_add_ids': [staged.id], 'attachment_remove_ids': [old_att.id]},
            reason='Thay phụ lục')
        self.assertEqual(rec_a.version, 2)
        self.assertEqual(set(rec_a._tp_live_attachments().mapped('name')), {'Giữ lại.docx', 'Phụ lục mới.xlsx'})
        self.assertFalse(old_att.exists(), 'file removed from v2 is no longer served from the live record')
        v1 = rec_a.version_ids.filtered(lambda v: v.version == 1)
        v2 = rec_a.version_ids.filtered(lambda v: v.version == 2)
        self.assertIn(_sha1(old_pdf), v1.attachment_ids.mapped('checksum'), 'v1 history keeps the removed file')
        self.assertEqual(set(v2.attachment_ids.mapped('name')), {'Giữ lại.docx', 'Phụ lục mới.xlsx'})
        detail = self.env['tp.announcement'].with_user(self.recv).tp_announcement_detail_data(rec_a.id)
        v1_files = next(v for v in detail['versions'] if v['version'] == 1)['attachments']
        self.assertIn('Phụ lục cũ.pdf', [f['name'] for f in v1_files])

    def test_06_revoked_grant_blocks_upload_and_revoked_announcement_blocks_files(self):
        rec = self._draft()
        self._upload(rec, 'truoc.pdf', _pdf(), key='g1')
        self.env['tp.announcement.grant'].with_user(self.admin).tp_revoke_announcement_grant(self.grant['id'], 'Hết nhiệm vụ')
        with self.assertRaises(AccessError):
            self._upload(rec, 'sau.pdf', _pdf('sau'), key='g2')
        with self.assertRaises(AccessError):
            self._publish(rec)
        # Re-grant, publish, revoke the announcement
        self.env['tp.announcement.grant'].with_user(self.admin).tp_save_announcement_grant({
            'user_id': self.sender.id, 'allow_users': True, 'allow_departments': True,
            'limit_by_department': True, 'department_ids': [self.dept.id], 'grant_reason': 'Cấp lại',
        })
        self._publish(rec)
        self.assertTrue(rec.with_user(self.recv)._tp_can_download_attachment())
        rec.with_user(self.sender).action_revoke(reason='Sai nội dung')
        self.assertFalse(rec.with_user(self.recv)._tp_can_download_attachment())
        self.assertTrue(rec.with_user(self.sender)._tp_can_download_attachment())

    def test_07_composer_preview_writes_nothing(self):
        Ann = self.env['tp.announcement']
        before = (Ann.search_count([]), self.env['tp.announcement.recipient'].search_count([]),
                  self.env['tp.announcement.history'].search_count([]))
        res = Ann.with_user(self.sender).tp_announcement_render_preview({
            'body_html': '<p>Xin chào<script>alert(1)</script> <a href="javascript:x()">x</a></p>',
            'audience_scope': 'departments', 'target_department_ids': [self.dept.id],
        })
        self.assertNotIn('script', res['body_html'])
        self.assertNotIn('javascript', res['body_html'])
        self.assertEqual(res['recipients']['recipient_count'], 1)
        after = (Ann.search_count([]), self.env['tp.announcement.recipient'].search_count([]),
                 self.env['tp.announcement.history'].search_count([]))
        self.assertEqual(before, after)
        with self.assertRaises(AccessError):
            Ann.with_user(self.recv).tp_announcement_render_preview({'body_html': '<p>x</p>'})

    def test_08_http_upload_download_and_direct_url_guards(self):
        rec = self._draft()
        self.authenticate('annf.sender', 'annf.sender-Pw1!')
        pdf = _pdf('http')
        url = '/tp_digital_office/upload_attachment'

        def post(name, raw, key):
            return self.url_open(url, data={
                'res_model': 'tp.announcement', 'res_id': rec.id, 'upload_key': key,
                'csrf_token': self.csrf_token(),
            }, files={'file': (name, raw, 'application/octet-stream')}, timeout=60)

        ok = post('Quy định ký số.pdf', pdf, 'h1')
        self.assertEqual(ok.status_code, 200)
        body = ok.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['attachment']['mimetype'], 'application/pdf', 'MIME comes from bytes, not the client')
        att_id = body['attachment']['id']
        retry = post('Quy định ký số.pdf', pdf, 'h1').json()
        self.assertTrue(retry['attachment']['already_uploaded'])
        self.assertEqual(retry['attachment']['id'], att_id)
        bad = post('trang.html', b'<html><script>alert(1)</script></html>', 'h2')
        self.assertEqual((bad.status_code, bad.json()['code']), (400, 'blocked'))
        big = post('lon.pdf', b'%PDF-1.4\n' + b'0' * (MAX_FILE_BYTES + 10), 'h3')
        self.assertEqual((big.status_code, big.json()['code']), (413, 'too_large'))
        self.assertEqual(len(rec.attachment_ids), 1)

        self._publish(rec)
        dl_url = f'/tp_digital_office/attachment/tp.announcement/{rec.id}/{att_id}'
        self.authenticate('annf.recv', 'annf.recv-Pw1!')
        inline = self.url_open(dl_url)
        self.assertEqual(inline.status_code, 200)
        self.assertEqual(hashlib.sha256(inline.content).hexdigest(), hashlib.sha256(pdf).hexdigest())
        self.assertTrue(inline.headers['Content-Type'].startswith('application/pdf'))
        self.assertEqual(inline.headers.get('X-Content-Type-Options'), 'nosniff')
        forced = self.url_open(dl_url + '?download=1')
        self.assertIn('attachment', forced.headers['Content-Disposition'])
        self.assertEqual(forced.content, pdf)

        self.authenticate('annf.out', 'annf.out-Pw1!')
        self.assertEqual(self.url_open(dl_url).status_code, 404)
        self.assertIn(self.url_open(f'/web/content/{att_id}').status_code, (403, 404))
        upload_other = post('x.pdf', pdf, 'h4')
        self.assertEqual(upload_other.status_code, 403)
        self.assertEqual(json.loads(upload_other.content)['code'], 'forbidden')

    def test_09_publish_retry_through_composer_is_idempotent(self):
        """A lost publish response is retried with the same token: no second publish, real counts returned."""
        Ann = self.env['tp.announcement'].with_user(self.sender)
        payload = {
            'name': 'Thông báo phát lại an toàn', 'body_html': '<p>Nội dung</p>', 'body': 'Nội dung',
            'audience_scope': 'users', 'target_user_ids': [self.recv.id], 'draft_token': 'annf-retry-draft',
        }
        draft = Ann.tp_save_announcement(dict(payload))
        rec = self.env['tp.announcement'].browse(draft['id'])
        self._upload(rec, 'phu-luc.pdf', _pdf('Phu luc'), key='retry-1')

        detail = Ann.tp_announcement_detail_data(rec.id)
        self.assertEqual([u['user_id'] for u in detail['target_users']], [self.recv.id],
                         'Reopening a draft must restore the selected recipient chips')

        check = Ann.tp_announcement_publish_check(rec.id, rec._tp_live_attachments().ids)
        vals = {**payload, 'id': rec.id, 'publish_token': 'annf-retry-pub',
                'expected_signature': check['preview']['signature'],
                'expected_attachment_ids': rec._tp_live_attachments().ids}
        first = Ann.tp_save_announcement(dict(vals), True)
        self.assertEqual(first['state'], 'published')
        self.assertEqual(first['recipient_count'], 1)
        self.assertEqual(first['attachment_count'], 1)
        self.assertFalse(first.get('already_published'))

        retry = Ann.tp_save_announcement(dict(vals), True)
        self.assertTrue(retry['already_published'])
        self.assertEqual(retry['id'], rec.id)
        self.assertEqual(retry['recipient_count'], 1)
        self.assertEqual(len(rec.recipient_ids), 1, 'retry must not add recipients')
        self.assertEqual(rec.version, 1)

        with self.assertRaises(UserError):
            Ann.tp_save_announcement({**vals, 'publish_token': 'another-token'}, True)
