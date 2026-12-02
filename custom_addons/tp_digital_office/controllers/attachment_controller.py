# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""ACL-checked upload & download controller for tp.announcement, versions, and tp.meeting.minute."""
import os
import re

from odoo import Command, http
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.http.stream import content_disposition

_DANGEROUS_EXTENSIONS = frozenset({
    '.html', '.htm', '.xhtml', '.shtml', '.svg', '.svgz', '.xml',
    '.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.vbs', '.vbe',
    '.exe', '.dll', '.com', '.bat', '.cmd', '.ps1', '.psm1', '.sh', '.bash',
    '.msi', '.scr', '.pif', '.jar', '.php', '.phtml', '.jsp', '.asp', '.aspx',
})
_DANGEROUS_MIMETYPE_SNIPPETS = (
    'html', 'javascript', 'ecmascript', 'svg', 'x-msdownload', 'x-sh', 'x-bat',
)
_INLINE_SAFE_MIMETYPES = frozenset({
    'application/pdf',
    'image/png',
    'image/jpeg',
    'image/webp',
    'image/gif',
})


def _sanitize_upload_filename(raw_name):
    base = os.path.basename((raw_name or 'tep-dinh-kem').replace('\\', '/')).strip()
    base = re.sub(r'[\x00-\x1f<>:"|?*]+', '_', base)
    return base or 'tep-dinh-kem'


def _is_dangerous_file(filename, mimetype, raw_bytes):
    _stem, ext = os.path.splitext(filename.lower())
    if ext in _DANGEROUS_EXTENSIONS:
        return True
    mime_l = (mimetype or '').lower()
    if any(tok in mime_l for tok in _DANGEROUS_MIMETYPE_SNIPPETS):
        return True
    head = (raw_bytes[:512] or b'').lstrip().lower()
    if head.startswith((b'<!doctype html', b'<html', b'<script', b'<svg', b'<?xml')):
        # Block active HTML/SVG payloads disguised as another extension/MIME
        if b'<script' in head or b'<svg' in head or b'<html' in head or b'onerror=' in head or b'onload=' in head:
            return True
    return False


class TpDigitalOfficeAttachmentController(http.Controller):
    MAX_BYTES = 20 * 1024 * 1024

    @http.route('/tp_digital_office/upload_attachment', type='http', auth='user', methods=['POST'], csrf=True)
    def upload_attachment(self, res_model=None, res_id=None, **kwargs):
        file = request.httprequest.files.get('file')
        try:
            res_id = int(res_id or 0)
        except (TypeError, ValueError):
            res_id = 0

        if res_model not in ('tp.announcement', 'tp.announcement.version', 'tp.meeting.minute'):
            return request.make_json_response({'ok': False, 'error': 'Model không hợp lệ.'}, status=400)

        if not file:
            return request.make_json_response({'ok': False, 'error': 'Chưa chọn tệp.'}, status=400)

        raw = file.read()
        if not raw:
            return request.make_json_response({'ok': False, 'error': 'Tệp rỗng hoặc không đọc được dữ liệu.'}, status=400)
        if len(raw) > self.MAX_BYTES:
            return request.make_json_response({'ok': False, 'error': 'Dung lượng tệp vượt quá 20 MB.'}, status=400)

        safe_name = _sanitize_upload_filename(file.filename)
        mimetype = file.mimetype or 'application/octet-stream'
        if _is_dangerous_file(safe_name, mimetype, raw):
            return request.make_json_response({
                'ok': False,
                'error': 'Định dạng tệp không được phép tải lên vì lý do an toàn hệ thống (không hỗ trợ HTML/SVG/Script/tệp thực thi).',
            }, status=400)

        if res_model == 'tp.announcement':
            rec = request.env['tp.announcement'].sudo().browse(res_id).exists()
            if not rec or not rec._tp_can_manage(lock=True):
                return request.make_json_response({'ok': False, 'error': 'Không có quyền đính kèm tệp.'}, status=403)
            if rec.state != 'draft':
                return request.make_json_response({
                    'ok': False,
                    'error': 'Không thể thêm tệp trực tiếp vào thông báo đã phát hành. Hãy dùng chức năng Cập nhật phiên bản mới.',
                }, status=400)
            att = request.env['ir.attachment'].sudo().create({
                'name': safe_name,
                'raw': raw,
                'res_model': 'tp.announcement',
                'res_id': rec.id,
                'mimetype': mimetype,
            })
            rec._tp_attach_uploaded_file(att)
            download_url = f'/tp_digital_office/attachment/tp.announcement/{rec.id}/{att.id}'

        elif res_model == 'tp.announcement.version':
            # Controlled staging attachment while preparing a version revision on a published announcement.
            ann = request.env['tp.announcement'].sudo().browse(res_id).exists()
            if not ann or ann.state != 'published' or not ann._tp_can_manage(lock=True):
                return request.make_json_response({
                    'ok': False,
                    'error': 'Chỉ thông báo đang phát hành và thuộc quyền quản lý mới được tải tệp cho phiên bản mới.',
                }, status=403)
            att = request.env['ir.attachment'].sudo().create({
                'name': safe_name,
                'raw': raw,
                'res_model': 'tp.announcement.version',
                'res_id': 0,
                'mimetype': mimetype,
                'create_uid': request.env.user.id,
            })
            # Preserve exact uploader uid in ORM for later staging validation
            request.env.cr.execute('UPDATE ir_attachment SET create_uid = %s WHERE id = %s', [request.env.user.id, att.id])
            download_url = ''

        else:  # tp.meeting.minute
            rec = request.env['tp.meeting.minute'].browse(res_id).exists()
            if not rec or not rec._tp_can_manage():
                return request.make_json_response({'ok': False, 'error': 'Không có quyền đính kèm tệp.'}, status=403)
            att = request.env['ir.attachment'].sudo().create({
                'name': safe_name,
                'raw': raw,
                'res_model': 'tp.meeting.minute',
                'res_id': rec.id,
                'mimetype': mimetype,
            })
            rec.with_context(_tp_minute_internal_write=True).write({'attachment_ids': [Command.link(att.id)]})
            download_url = f'/tp_digital_office/attachment/tp.meeting.minute/{rec.id}/{att.id}'

        return request.make_json_response({
            'ok': True,
            'attachment': {
                'id': att.id,
                'name': att.name,
                'mimetype': att.mimetype or mimetype,
                'file_size': att.file_size or len(raw),
                'download_url': download_url,
                'staged': res_model == 'tp.announcement.version',
            },
        })

    @http.route(
        '/tp_digital_office/attachment/<string:res_model>/<int:res_id>/<int:att_id>',
        type='http', auth='user', methods=['GET'],
    )
    def download_attachment(self, res_model, res_id, att_id, download=None, **kwargs):
        if res_model not in ('tp.announcement', 'tp.announcement.version', 'tp.meeting.minute'):
            return request.not_found()

        att = request.env['ir.attachment'].sudo().browse(att_id).exists()
        if not att:
            return request.not_found()

        try:
            if res_model == 'tp.announcement':
                rec = request.env['tp.announcement'].sudo().browse(res_id).exists()
                if not rec or not rec._tp_can_download_attachment():
                    return request.not_found()
                if not ((att.res_model == 'tp.announcement' and att.res_id == rec.id) or att.id in rec.attachment_ids.ids):
                    return request.not_found()
            elif res_model == 'tp.announcement.version':
                ver = request.env['tp.announcement.version'].sudo().browse(res_id).exists()
                if not ver or not ver.announcement_id or not ver.announcement_id._tp_can_download_attachment():
                    return request.not_found()
                if att.id not in ver.attachment_ids.ids and not (att.res_model == 'tp.announcement.version' and att.res_id == ver.id):
                    return request.not_found()
            else:
                rec = request.env['tp.meeting.minute'].browse(res_id).exists()
                if not rec:
                    return request.not_found()
                rec.check_access('read')
                if att.res_model != 'tp.meeting.minute' or att.res_id != rec.id:
                    return request.not_found()
        except AccessError:
            return request.not_found()

        raw_val = att.raw
        raw = raw_val.content if hasattr(raw_val, 'content') else bytes(raw_val or b'')
        mime = (att.mimetype or 'application/octet-stream').lower()
        force_dl = str(download or '').lower() in ('1', 'true', 'yes')
        safe_inline = (not force_dl) and (mime in _INLINE_SAFE_MIMETYPES)
        if not safe_inline:
            mime = 'application/octet-stream'

        headers = [
            ('Content-Type', mime),
            ('Content-Length', str(len(raw))),
            ('X-Content-Type-Options', 'nosniff'),
            ('Cache-Control', 'private, no-store'),
            ('Content-Disposition', content_disposition(att.name or 'tep-dinh-kem', disposition_type='inline' if safe_inline else 'attachment')),
        ]
        if safe_inline:
            headers.append(('Content-Security-Policy', "default-src 'none'; img-src 'self'; object-src 'self'"))
        return request.make_response(raw, headers=headers)
