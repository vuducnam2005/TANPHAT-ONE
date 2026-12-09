"""Shared constants and helpers for TP attendance (HR-ATTENDANCE-001)."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.exceptions import AccessError, ValidationError

from .attendance_parser import fold

DEFAULT_TZ = 'Asia/Ho_Chi_Minh'
DEFAULT_ATTENDANCE_LOCATION = 'Văn phòng Tấn Phát'
LOCATION_MAX = 120
HR_MANAGER = 'hr.group_hr_manager'
HR_USER = 'hr.group_hr_user'
OFFICER = 'tp_hr_attendance.group_attendance_officer'
# Soft reference: tp_hr_attendance does not depend on tp_admin_delegation; missing module = nobody approves.
ORIGINAL_ADMIN = 'tp_admin_delegation.group_original_admin'
# Only server code holding this sentinel may write imported punches, day summaries and the audit log.
INTERNAL = object()
CONTEXT_KEY = '_tp_attendance_internal'
DATA_STATES = [('ok', 'Đủ dữ liệu'), ('missing', 'Thiếu giờ vào/ra'), ('review', 'Cần kiểm tra')]
UNITS_STATES = [
    ('unconfirmed', 'Chưa xác nhận'), ('pending', 'Chờ đủ dữ liệu'),
    ('off_schedule', 'Ngoài lịch làm việc'), ('confirmed', 'Đã tính theo quy tắc'),
]
LOCK_STATES = [('open', 'Đang mở'), ('locked', 'Đã chốt')]
__all__ = ['fold']


def internal(records):
    return records.sudo().with_context(**{CONTEXT_KEY: INTERNAL})


def is_internal(records):
    return records.env.context.get(CONTEXT_KEY) is INTERNAL


def deny_direct(records):
    if not is_internal(records):
        raise AccessError(records.env._('Dữ liệu công chỉ được cập nhật qua nhập dữ liệu, duyệt điều chỉnh hoặc chốt kỳ.'))


def local_to_utc(work_date, clock, tz=DEFAULT_TZ):
    local = datetime.combine(work_date, clock).replace(tzinfo=ZoneInfo(tz or DEFAULT_TZ))
    return local.astimezone(UTC).replace(tzinfo=None)


def utc_to_local(value, tz=DEFAULT_TZ):
    if not value:
        return None
    return value.replace(tzinfo=UTC).astimezone(ZoneInfo(tz or DEFAULT_TZ)).replace(tzinfo=None)


def local_now(tz=DEFAULT_TZ, now_utc=None):
    zone = ZoneInfo(tz or DEFAULT_TZ)
    if now_utc is not None:
        aware = now_utc.replace(tzinfo=UTC) if now_utc.tzinfo is None else now_utc.astimezone(UTC)
        return aware.astimezone(zone)
    return datetime.now(zone)


def local_today(tz=DEFAULT_TZ, now_utc=None):
    return local_now(tz=tz, now_utc=now_utc).date()


def assignments(env, company=None, capability=None, user=None):
    user = user or env.user
    domain = [('user_id', '=', user.id), ('active', '=', True)]
    if company:
        domain.append(('company_id', '=', company.id))
    if capability:
        domain.append((f'can_{capability}', '=', True))
    return env['tp.hr.attendance.assignment'].sudo().search(domain)


def can(env, capability, company, departments=None):
    """Return True when the current user holds ``capability`` (import/review/lock) for ``company``.

    Import and configuration need HR manager rights or a company-wide import assignment.
    Lock is granted to Original Admins, live Delegated Full Admins (DEC-053/061), or an active lock
    assignment covering the scope. Since CHG-20261119-005 a review assignment only widens shared exports;
    approving or returning a correction belongs to the admins (``require_correction_admin``).
    """
    if company not in env.companies:
        return False
    if capability == 'import' and env.user.has_group(HR_MANAGER):
        return True
    if capability == 'lock':
        if _delegation_ready(env):
            if _is_correction_admin_user(env.user, company):
                return True
        elif env.user.has_group('base.group_system'):
            return True
    for assignment in assignments(env, company, capability):
        if not assignment.department_ids:
            return True
        if capability != 'import' and departments is not None:
            wanted = set(departments.ids) if hasattr(departments, 'ids') else set(departments)
            if wanted and wanted <= set(assignment.department_ids.ids):
                return True
    return False


def _delegation_ready(env):
    Users = env['res.users']
    return bool(env.ref(ORIGINAL_ADMIN, raise_if_not_found=False) and all(
        hasattr(Users, name) for name in ('_tp_is_original_admin', '_tp_has_live_admin_grant', '_tp_admin_lock')))


def _is_correction_admin_user(user, company):
    """Original Admin, or a delegated Full Admin whose grant is live in ``company`` (DEC-053/054/061).

    Delegated Full Admins hold every admin right except granting/revoking admin rights, so they
    handle attendance corrections like the Original Admin. The grant is read from the delegation
    ledger itself (SQL, no session-company dependency) so a revoke takes effect immediately.
    """
    user = user.sudo().with_context(active_test=False)
    if not user.active or user.share or not user.has_group('base.group_system'):
        return False
    if company is not None and company not in user.company_ids:
        return False
    if user._tp_is_original_admin(company=company):
        return True
    return bool(company is not None and company.ids and user._tp_has_live_admin_grant(company=company))


def correction_admins(env, company=None):
    """Admins who receive and handle every attendance correction of ``company``.

    = the Original Admin(s) plus delegated Full Admins with a live grant in that company, resolved
    only through tp_admin_delegation. HR managers, department heads and attendance assignments
    never qualify by themselves. Without the delegation module nobody qualifies (fail closed).
    """
    if not _delegation_ready(env):
        return env['res.users']
    Users = env['res.users'].sudo().with_context(active_test=False)
    domain = [('all_group_ids', 'in', env.ref('base.group_system').id), ('active', '=', True), ('share', '=', False)]
    if company:
        domain.append(('company_ids', 'in', company.id))
    users = Users.search(domain).filtered(lambda user: _is_correction_admin_user(user, company or None))
    return env['res.users'].browse(users.ids)


def is_correction_admin(env, company, lock=False):
    """True when the session user is a correction admin of ``company`` with it open in the session.

    ``lock`` takes the delegation module's shared lock first, so an approval and a concurrent
    revoke of the same user's grant serialize instead of interleaving.
    """
    if not company or company not in env.companies or not _delegation_ready(env):
        return False
    if lock and not env.cr.readonly:
        env.user.sudo()._tp_admin_lock()
    return _is_correction_admin_user(env.user, company)


def require_correction_admin(env, company):
    if not is_correction_admin(env, company, lock=True):
        raise AccessError(env._('Chỉ admin (admin gốc hoặc admin được ủy quyền đang hiệu lực) được duyệt hoặc trả '
                                'đề nghị điều chỉnh công. Trưởng phòng, HR và người được phân công không có quyền này.'))


def system_admin_users(env, company=None):
    """All active co-equal System Admins + Supreme Admin of ``company`` (DEC-076/DEC-081).

    Excludes Business/Delegated Admins (``admin_level='admin'``); they only participate in
    attendance request approvals when they are the requester's direct manager.
    """
    if not _delegation_ready(env):
        return env['res.users']
    Users = env['res.users'].sudo().with_context(active_test=False)
    domain = [('active', '=', True), ('share', '=', False), ('id', '!=', 1)]
    if company:
        domain.append(('company_ids', 'in', company.id))
    grp_orig = env.ref(ORIGINAL_ADMIN, raise_if_not_found=False)
    if grp_orig:
        domain.append(('all_group_ids', 'in', grp_orig.id))
    users = Users.search(domain).filtered(
        lambda u: not getattr(u, 'tp_hr_locked', False)
        and u._tp_is_original_admin(company=company or None),
    )
    return env['res.users'].browse(users.ids)


def resolve_direct_manager_att(env, employee, company=None):
    """Resolve official direct manager from HR strictly (mirrors tp_request.resolve_direct_manager).

    1. Official ``employee.parent_id`` first (detects self-reference, archived, locked/missing/cross-company user).
    2. Verified ``employee.department_id.manager_id`` ONLY when ``parent_id`` is empty and NOT self.
    Returns dict(user, employee, state in ok|missing|invalid, source, message).
    """
    Users = env['res.users']
    Emps = env['hr.employee']
    if not employee:
        return {
            'user': Users, 'employee': Emps, 'state': 'missing', 'source': 'missing',
            'message': 'Tài khoản chưa liên kết hồ sơ nhân sự nên chưa xác định được Quản lý trực tiếp. '
                       'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống.',
        }
    emp = employee.sudo().with_context(active_test=False)
    company = company or emp.company_id or env.company
    req_uid = emp.user_id.id if emp.user_id else False

    def _valid_internal(u):
        if not u:
            return Users
        u = u.sudo().with_context(active_test=False)
        if not u.active or u.share or u.id == 1:
            return Users
        if 'tp_hr_locked' in u._fields and u.tp_hr_locked:
            return Users
        if company and company not in u.company_ids:
            return Users
        return env['res.users'].browse(u.id)

    if emp.parent_id:
        mgr = emp.parent_id.sudo().with_context(active_test=False)
        if mgr.id == emp.id or (req_uid and mgr.user_id and mgr.user_id.id == req_uid):
            return {
                'user': Users, 'employee': mgr, 'state': 'invalid', 'source': 'invalid',
                'message': f'Hồ sơ nhân sự đang cấu hình tự quản lý trực tiếp ({mgr.name}). '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống điều chỉnh.',
            }
        if not mgr.active:
            return {
                'user': Users, 'employee': mgr, 'state': 'invalid', 'source': 'invalid',
                'message': f'Quản lý trực tiếp ({mgr.name}) đã ngừng hoạt động hoặc lưu trữ. '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống cập nhật.',
            }
        mgr_u = _valid_internal(mgr.user_id)
        if not mgr_u:
            return {
                'user': Users, 'employee': mgr, 'state': 'invalid', 'source': 'invalid',
                'message': f'Tài khoản của Quản lý trực tiếp ({mgr.name}) chưa kích hoạt, bị khóa hoặc ngoài công ty. '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống.',
            }
        return {'user': mgr_u, 'employee': mgr, 'state': 'ok', 'source': 'direct_manager', 'message': ''}

    dept = emp.department_id
    if dept and dept.sudo().manager_id:
        head_emp = dept.sudo().manager_id.sudo().with_context(active_test=False)
        if head_emp.id == emp.id or (req_uid and head_emp.user_id and head_emp.user_id.id == req_uid):
            return {
                'user': Users, 'employee': Emps, 'state': 'missing', 'source': 'missing',
                'message': 'Người gửi đang là Trưởng phòng nhưng chưa khai báo Quản lý trực tiếp cấp trên. '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống để cập nhật.',
            }
        if not head_emp.active:
            return {
                'user': Users, 'employee': head_emp, 'state': 'invalid', 'source': 'invalid',
                'message': f'Trưởng phòng ({head_emp.name}) đã ngừng hoạt động. '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống.',
            }
        head_u = _valid_internal(head_emp.user_id)
        if not head_u:
            return {
                'user': Users, 'employee': head_emp, 'state': 'invalid', 'source': 'invalid',
                'message': f'Tài khoản Trưởng phòng ({head_emp.name}) chưa kích hoạt, bị khóa hoặc ngoài công ty. '
                           'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống.',
            }
        return {'user': head_u, 'employee': head_emp, 'state': 'ok', 'source': 'department_manager', 'message': ''}

    if dept and 'tp.kd.department.role' in env:
        Role = env['tp.kd.department.role'].sudo()
        today = fields.Date.context_today(Role)
        kd_roles = Role.search([
            ('company_id', '=', company.id),
            ('department_id', '=', dept.id),
            ('active', '=', True),
        ], order='id asc').filtered(
            lambda r: (not r.date_start or r.date_start <= today) and (not r.date_end or r.date_end >= today)
        )
        for kd_role in kd_roles:
            kd_u = _valid_internal(kd_role.user_id)
            if not kd_u:
                continue
            if req_uid and kd_u.id == req_uid:
                return {
                    'user': Users, 'employee': Emps, 'state': 'missing', 'source': 'missing',
                    'message': 'Người gửi đang là Trưởng phòng nhưng chưa khai báo Quản lý trực tiếp cấp trên. '
                               'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống để cập nhật.',
                }
            kd_emp = env['hr.employee'].sudo().search([
                ('user_id', '=', kd_u.id),
                ('company_id', '=', company.id),
                ('active', '=', True),
            ], limit=1)
            return {'user': kd_u, 'employee': kd_emp or Emps, 'state': 'ok', 'source': 'department_manager', 'message': ''}

    return {
        'user': Users, 'employee': Emps, 'state': 'missing', 'source': 'missing',
        'message': 'Hồ sơ nhân sự chưa cấu hình Quản lý trực tiếp (và phòng ban chưa có Trưởng phòng hợp lệ). '
                   'Vui lòng lưu nháp và liên hệ Nhân sự / Admin hệ thống để cập nhật trước khi gửi.',
    }


def is_original_admin(env, company, lock=False):
    """True for every active co-equal System Admin (`Admin hệ thống`) with ``company`` open in the session (DEC-068/DEC-076)."""
    if not company or company not in env.companies or not _delegation_ready(env):
        return False
    if lock and not env.cr.readonly:
        env.user.sudo()._tp_admin_lock()
    user = env.user.sudo().with_context(active_test=False)
    return bool(company in user.company_ids and user._tp_is_original_admin(company=company, lock=lock))


def require_original_admin(env, company, message=None):
    if not is_original_admin(env, company, lock=True):
        raise AccessError(message or env._('Chỉ Admin hệ thống được sửa trực tiếp chấm công. '
                                           'Admin, HR và trưởng phòng dùng luồng đề nghị điều chỉnh công.'))


def normalize_location(env, value):
    clean = (value or '').strip()
    if len(clean) > LOCATION_MAX:
        raise ValidationError(env._('Địa điểm chấm công tối đa %(max)s ký tự.', max=LOCATION_MAX))
    return clean


def require(env, capability, company, departments=None):
    if not can(env, capability, company, departments):
        labels = {'import': 'nhập dữ liệu công', 'review': 'duyệt điều chỉnh công', 'lock': 'chốt kỳ công'}
        raise AccessError(env._('Bạn chưa được phân công %(task)s trong phạm vi này.', task=labels.get(capability, capability)))


def can_manage_enti_images(env, company=None):
    """True for Original Admin, Delegated Full Admin (with live grant), HR Manager, or superuser."""
    if env.su:
        return True
    user = env.user
    if user.has_group(HR_MANAGER):
        return True
    target_company = company or env.company
    if _delegation_ready(env):
        return _is_correction_admin_user(user, target_company)
    return user.has_group('base.group_system')


def check_enti_image_access(env, company=None):
    if not can_manage_enti_images(env, company):
        raise AccessError(
            env._('Chỉ Quản trị gốc, Quản trị viên ủy quyền hoặc Quản lý nhân sự mới được cấu hình hoặc chạy đồng bộ ảnh.'),
        )
