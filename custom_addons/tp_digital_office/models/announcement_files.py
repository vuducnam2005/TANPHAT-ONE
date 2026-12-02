# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Chính sách tệp đính kèm Thông báo: một nguồn giới hạn cho giao diện, controller và kiểm tra khi phát."""
import mimetypes
import os
import re

from odoo.tools.mimetypes import guess_mimetype

MB = 1024 * 1024
MAX_FILE_BYTES = 20 * MB
MAX_FILES = 20
MAX_TOTAL_BYTES = 100 * MB
# Multipart envelope (boundary, headers, csrf/res_* fields) on top of one file.
UPLOAD_ROUTE_MAX_CONTENT = MAX_FILE_BYTES + MB
MAX_FILENAME_CHARS = 180

BLOCKED_EXTENSIONS = frozenset({
    '.html', '.htm', '.xhtml', '.shtml', '.svg', '.svgz', '.xml', '.xsl', '.xslt', '.hta',
    '.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.vbs', '.vbe', '.wsf', '.wsh',
    '.exe', '.dll', '.com', '.bat', '.cmd', '.ps1', '.psm1', '.sh', '.bash', '.lnk', '.reg',
    '.msi', '.msp', '.scr', '.pif', '.jar', '.php', '.phtml', '.jsp', '.asp', '.aspx', '.cpl',
})
_DANGEROUS_MIMETYPE_SNIPPETS = (
    'html', 'javascript', 'ecmascript', 'svg', 'x-msdownload', 'x-sh', 'x-bat', 'x-msdos-program',
    'xml',
)
_OOXML_PREFIX = 'application/vnd.openxmlformats-officedocument.'
INLINE_SAFE_MIMETYPES = frozenset({
    'application/pdf', 'image/png', 'image/jpeg', 'image/webp', 'image/gif',
})
IMAGE_PREVIEW_MIMETYPES = frozenset({'image/png', 'image/jpeg', 'image/webp', 'image/gif'})
_IMAGE_KIND_MIMETYPES = IMAGE_PREVIEW_MIMETYPES | {'image/bmp', 'image/tiff', 'image/heic', 'image/heif'}

# Extensions whose content must really be that format (browsers render these inline or open them directly).
_STRICT_EXTENSION_MIMETYPES = {
    '.pdf': {'application/pdf'},
    '.png': {'image/png'},
    '.jpg': {'image/jpeg'},
    '.jpeg': {'image/jpeg'},
    '.gif': {'image/gif'},
    '.webp': {'image/webp'},
    '.docx': {'application/vnd.openxmlformats-officedocument.wordprocessingml.document'},
    '.xlsx': {'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'},
    '.pptx': {'application/vnd.openxmlformats-officedocument.presentationml.presentation'},
}
_GENERIC_SNIFFED = frozenset({'application/octet-stream', 'application/zip', 'text/plain'})

ERROR_MESSAGES = {
    'empty': 'Tệp rỗng (0 byte) hoặc không đọc được dữ liệu.',
    'too_large': 'Tệp vượt quá giới hạn 20 MB mỗi tệp.',
    'blocked': 'Định dạng tệp không được phép vì lý do an toàn (HTML, SVG, XML, script hoặc tệp thực thi).',
    'mismatch': 'Nội dung tệp không khớp với đuôi tệp; tệp có thể bị đổi tên hoặc hỏng.',
    'too_many': f'Thông báo đã đủ {MAX_FILES} tệp đính kèm.',
    'total_too_large': 'Tổng dung lượng tệp của thông báo vượt quá 100 MB.',
}


def public_limits():
    """Limits shown to users and enforced by the browser before upload (backend re-checks)."""
    return {
        'max_file_bytes': MAX_FILE_BYTES,
        'max_files': MAX_FILES,
        'max_total_bytes': MAX_TOTAL_BYTES,
        'blocked_extensions': sorted(BLOCKED_EXTENSIONS),
        'strict_extensions': sorted(_STRICT_EXTENSION_MIMETYPES),
        'accept_hint': 'PDF, Word, Excel, PowerPoint, ảnh PNG/JPG/WebP và tệp văn phòng thông dụng khác',
    }


def sanitize_filename(raw_name):
    """Keep Vietnamese characters; strip path parts/control chars; bound length but keep the extension."""
    base = os.path.basename((raw_name or '').replace('\\', '/')).strip()
    base = re.sub(r'[\x00-\x1f\x7f<>:"/|?*]+', '_', base).strip(' .')
    if not base:
        base = 'tep-dinh-kem'
    if len(base) > MAX_FILENAME_CHARS:
        stem, ext = os.path.splitext(base)
        ext = ext[:16]
        base = stem[:MAX_FILENAME_CHARS - len(ext)].rstrip() + ext
    return base


def _extension(filename):
    return os.path.splitext((filename or '').lower())[1]


def _is_dangerous_mimetype(mimetype):
    mime_l = (mimetype or '').lower()
    if mime_l.startswith(_OOXML_PREFIX):
        return False
    return any(tok in mime_l for tok in _DANGEROUS_MIMETYPE_SNIPPETS)


def _has_active_markup(raw):
    head = (raw[:1024] or b'').lstrip().lower()
    if not head.startswith((b'<!doctype', b'<html', b'<script', b'<svg', b'<?xml', b'<head', b'<body', b'<iframe')):
        return False
    return any(tok in head for tok in (b'<script', b'<svg', b'<html', b'onerror=', b'onload=', b'<iframe', b'<!doctype html'))


def inspect_upload(filename, raw):
    """Validate one uploaded file from its bytes (never from client MIME/size).

    Returns ``{'ok': bool, 'code': str, 'error': str, 'mimetype': str}``.
    """
    size = len(raw or b'')
    if size <= 0:
        return {'ok': False, 'code': 'empty', 'error': ERROR_MESSAGES['empty'], 'mimetype': ''}
    if size > MAX_FILE_BYTES:
        return {'ok': False, 'code': 'too_large', 'error': ERROR_MESSAGES['too_large'], 'mimetype': ''}
    ext = _extension(filename)
    if ext in BLOCKED_EXTENSIONS:
        return {'ok': False, 'code': 'blocked', 'error': ERROR_MESSAGES['blocked'], 'mimetype': ''}
    sniffed = (guess_mimetype(raw) or 'application/octet-stream').lower()
    ext_mime = (mimetypes.guess_type(filename or '')[0] or '').lower()
    if _is_dangerous_mimetype(sniffed) or _is_dangerous_mimetype(ext_mime) or _has_active_markup(raw):
        return {'ok': False, 'code': 'blocked', 'error': ERROR_MESSAGES['blocked'], 'mimetype': ''}
    if ext == '.pdf' and sniffed != 'application/pdf' and b'%PDF-' in raw[:1024]:
        sniffed = 'application/pdf'  # some scanners prepend bytes before the PDF header
    strict = _STRICT_EXTENSION_MIMETYPES.get(ext)
    if strict and sniffed not in strict:
        return {'ok': False, 'code': 'mismatch', 'error': ERROR_MESSAGES['mismatch'], 'mimetype': ''}
    mimetype = sniffed
    if sniffed in _GENERIC_SNIFFED and ext_mime and not ext_mime.startswith(('image/', 'application/pdf')):
        mimetype = ext_mime
    return {'ok': True, 'code': '', 'error': '', 'mimetype': mimetype or 'application/octet-stream'}


def file_kind(mimetype, filename=''):
    mime = (mimetype or '').lower()
    ext = _extension(filename)
    if mime == 'application/pdf':
        return 'pdf'
    if mime in _IMAGE_KIND_MIMETYPES:
        return 'image'
    if 'wordprocessing' in mime or mime in ('application/msword', 'application/vnd.oasis.opendocument.text', 'application/rtf') or ext in ('.doc', '.docx', '.odt', '.rtf'):
        return 'word'
    if 'spreadsheet' in mime or mime in ('application/vnd.ms-excel', 'text/csv') or ext in ('.xls', '.xlsx', '.ods', '.csv'):
        return 'excel'
    if 'presentation' in mime or mime == 'application/vnd.ms-powerpoint' or ext in ('.ppt', '.pptx', '.odp'):
        return 'powerpoint'
    if mime in ('application/zip', 'application/x-7z-compressed', 'application/vnd.rar', 'application/x-rar-compressed') or ext in ('.zip', '.rar', '.7z'):
        return 'archive'
    if mime.startswith('text/'):
        return 'text'
    return 'other'


def preview_kind(mimetype):
    mime = (mimetype or '').lower()
    if mime == 'application/pdf':
        return 'pdf'
    if mime in IMAGE_PREVIEW_MIMETYPES:
        return 'image'
    return ''


def attachment_content_present(att):
    """True when the stored bytes still exist (file store or database column)."""
    att = att.sudo()
    if not att.exists() or not (att.file_size or 0):
        return False
    if att.store_fname:
        try:
            return os.path.isfile(att._full_path(att.store_fname))
        except (OSError, ValueError):
            return False
    return bool(att.db_datas)


def serialize_attachment(att, download_url, *, upload_key=None):
    att = att.sudo()
    mime = att.mimetype or 'application/octet-stream'
    return {
        'id': att.id,
        'name': att.name,
        'mimetype': mime,
        'file_size': att.file_size or 0,
        'checksum': att.checksum or '',
        'kind': file_kind(mime, att.name),
        'preview': preview_kind(mime),
        'download_url': download_url,
        'upload_key': upload_key if upload_key is not None else (att.tp_upload_key or ''),
    }
