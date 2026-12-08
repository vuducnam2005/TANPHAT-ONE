"""Shared guards for DATA-ADMIN-001 (Thùng rác / Khôi phục / Xóa vĩnh viễn).

Authority is the single official System-Admin capability already used across TPD Holding:
``tp_hr_attendance.models.attendance_common.is_original_admin`` → ``res.users._tp_is_original_admin``
(Admin hệ thống tối cao + Admin hệ thống, ``admin_level='system_admin'``), re-read with the delegation
lock at every execution. Business ``Admin`` (``admin_level='admin'``), HR, managers and employees never
pass it, and ``base.group_system`` alone is not enough. Nothing here trusts client context.
"""
import hashlib
import json

from odoo.exceptions import AccessError

from odoo.addons.tp_hr_attendance.models.attendance_common import is_original_admin

# Python-object sentinel: a JSON/RPC context can never carry it.
DATA_ADMIN = object()
CONTEXT_KEY = '_tp_data_admin'
# Display-only switch to list trashed rows; honoured only for live System Admins (see ``include_trashed``).
INCLUDE_TRASHED = 'tp_data_admin_include_trashed'
PURGE_CONFIRM_TEXT = 'XÓA VĨNH VIỄN'
MAX_BATCH = 200
LOCK_NAMESPACE = 761140

OPERATIONS = [
    ('trash', 'Xóa (đưa vào thùng rác)'),
    ('restore', 'Khôi phục'),
    ('purge', 'Xóa vĩnh viễn'),
    ('note', 'Ghi chú quản trị'),
]
OPERATION_LABELS = dict(OPERATIONS)


def data_admin(records):
    return records.sudo().with_context(**{CONTEXT_KEY: DATA_ADMIN})


def is_data_admin(records):
    return records.env.context.get(CONTEXT_KEY) is DATA_ADMIN


def can_manage(env, companies=None, lock=False):
    """True when the real caller is a live System Admin for every company in ``companies``."""
    user = env.user
    if not user or user.share or user._is_public():
        return False
    companies = companies if companies else env.company
    return all(is_original_admin(env, company, lock=lock) for company in companies)


def require_manage(env, companies=None):
    """Re-check authority under the delegation lock (a concurrent revoke serializes and wins)."""
    companies = companies if companies else env.company
    for company in companies:
        if not is_original_admin(env, company, lock=True):
            raise AccessError(env._(
                'Chỉ Admin hệ thống tối cao và Admin hệ thống (đang hiệu lực, có công ty "%(company)s" trong phiên) '
                'được thêm/sửa/xóa, khôi phục hoặc xóa vĩnh viễn dữ liệu quản trị. Admin nghiệp vụ, HR, '
                'trưởng phòng và nhân viên giữ quyền cũ.',
                company=company.display_name,
            ))


def include_trashed(env):
    """Trashed rows are listed only for a live System Admin that explicitly asks for them."""
    if not env.context.get(INCLUDE_TRASHED):
        return False
    if env.su and is_data_admin(env['res.users']):
        return True
    return can_manage(env, env.companies)


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:24]


def clean_reason(env, reason, required=True):
    text = (reason or '').strip()
    if required and not text:
        raise_user(env, 'Nhập lý do thao tác; lý do được lưu vào nhật ký quản trị.')
    if len(text) > 2000:
        raise_user(env, 'Lý do tối đa 2000 ký tự.')
    return text


def raise_user(env, message, **kwargs):
    from odoo.exceptions import UserError
    raise UserError(env._(message, **kwargs) if kwargs else env._(message))


def flag_sql(env, model_name, column, ids, value):
    """Set a display-only flag without running the model's business write side-effects."""
    if not ids:
        return
    table = env[model_name]._table
    env.cr.execute(
        f'UPDATE "{table}" SET "{column}"=%s WHERE id IN %s',  # noqa: S608 - identifiers come from the registry
        [value, tuple(ids)],
    )
    env[model_name].browse(ids).invalidate_recordset([column])
