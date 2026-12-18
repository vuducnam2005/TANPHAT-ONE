"""Shared constants and helpers for TP attendance (HR-ATTENDANCE-001)."""
import unicodedata
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.exceptions import AccessError, ValidationError

DEFAULT_TZ = 'Asia/Ho_Chi_Minh'
DEFAULT_ATTENDANCE_LOCATION = 'Văn phòng Tấn Phát'
GATEWAY_HEARTBEAT_STALE_SECONDS = 90
LOCATION_MAX = 120
HR_MANAGER = 'hr.group_hr_manager'
HR_USER = 'hr.group_hr_user'
# Fields reserved to the people who process attendance data (ATT-PRUNE-001: the assignment-mirrored
# officer group was removed together with the assignment model; HR managers keep the access they had).
PROCESSOR_GROUPS = HR_MANAGER
# Transaction lock serializing every write of one company's attendance days (sync, admin edits, approvals).
ADVISORY_KEY = 761120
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


def fold(value):
    """Accent-, case- and whitespace-insensitive key used by the search filters."""
    text = unicodedata.normalize('NFD', str(value or '')).replace('đ', 'd').replace('Đ', 'D')
    return ' '.join(''.join(ch for ch in text if unicodedata.category(ch) != 'Mn').casefold().split())


def internal(records):
    return records.sudo().with_context(**{CONTEXT_KEY: INTERNAL})


def is_internal(records):
    return records.env.context.get(CONTEXT_KEY) is INTERNAL


def deny_direct(records):
    if not is_internal(records):
        raise AccessError(records.env._('Dữ liệu công chỉ được cập nhật qua đồng bộ tự động, duyệt điều chỉnh hoặc thao tác của Admin hệ thống.'))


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


def can_manage(env, company):
    """True for an HR manager with ``company`` open in the session.

    ATT-PRUNE-001 removed the attendance assignment model; the shared operations it used to widen
    (connection overview, shared sheet export) stay with HR managers. Correction approvals keep their
    own admin check (``require_correction_admin``); direct edits keep ``require_original_admin``.
    """
    return bool(company) and company in env.companies and env.user.has_group(HR_MANAGER)


def require_manage(env, company):
    if not can_manage(env, company):
        raise AccessError(env._('Chỉ Quản lý nhân sự được thực hiện thao tác này trong phạm vi công ty.'))


def _delegation_ready(env):
    Users = env['res.users']
    return bool(env.ref(ORIGINAL_ADMIN, raise_if_not_found=False) and all(
        hasattr(Users, name) for name in ('_tp_is_original_admin', '_tp_has_live_admin_grant', '_tp_admin_lock')))


def _is_correction_admin_user(user, company):
    """Original/System Admin, or a delegated Full Admin whose grant is live in ``company`` (DEC-053/054/061/076).

    Delegated Full Admins hold every admin right except granting/revoking admin rights, so they
    handle attendance corrections like System Admins. The grant is read from the delegation
    ledger itself (SQL, no session-company dependency) so a revoke takes effect immediately.
    """
    user = user.sudo().with_context(active_test=False)
    if not user.active or user.share or getattr(user, 'tp_hr_locked', False) or not user.has_group('base.group_system'):
        return False
    if company is not None and company not in user.company_ids:
        return False
    if user._tp_is_original_admin(company=company):
        return True
    return bool(company is not None and company.ids and user._tp_has_live_admin_grant(company=company))


def admin_tier(env, company=None, lock=False):
    """Authoritative 3-tier admin classification for attendance capabilities.

    Returns one of: ``'supreme_admin'``, ``'system_admin'``, ``'admin'``, or ``'user'``.
    """
    target_company = company or env.company
    if not target_company or target_company not in env.companies or not _delegation_ready(env):
        return 'user'
    if lock and not env.cr.readonly:
        env.user.sudo()._tp_admin_lock()
    user = env.user.sudo().with_context(active_test=False)
    if not user.active or user.share or getattr(user, 'tp_hr_locked', False) or not user.has_group('base.group_system'):
        return 'user'
    if target_company not in user.company_ids:
        return 'user'
    if hasattr(user, '_tp_admin_tier'):
        return user._tp_admin_tier(company=target_company, lock=lock)
    if user._tp_is_original_admin(company=target_company):
        return 'system_admin'
    if user._tp_has_live_admin_grant(company=target_company):
        return 'admin'
    return 'user'


def can_manage_face_data(env, company=None, lock=False):
    """True for all three TPD admin tiers: Admin tối cao, Admin hệ thống, and Admin phân quyền.

    Regular employees (and non-admin HR users) ALWAYS receive False.
    """
    if env.su:
        return True
    return admin_tier(env, company=company, lock=lock) in ('supreme_admin', 'system_admin', 'admin')


def require_face_admin(env, company=None, message=None):
    """Backend gate enforcing 3-tier admin capability for Face Data operations."""
    if not can_manage_face_data(env, company=company, lock=True):
        raise AccessError(
            message or env._(
                'Chỉ Admin tối cao, Admin hệ thống hoặc Admin phân quyền mới được quản lý dữ liệu khuôn mặt trên máy chấm công.'
            ),
        )


def can_manage_face_target(env, employee, allow_self=True):
    """Preserve DEC-062 / DEC-076 admin account protection on face management mutations.

    - Admin tối cao: can manage everyone.
    - Admin hệ thống: can manage everyone except Admin tối cao.
    - Admin phân quyền: can manage all non-admin employees (and own face if ``allow_self``),
      never Supreme Admin, System Admin, or another Granted Admin.
    """
    if env.su:
        return True
    if not employee:
        return False
    emp = employee.sudo().with_context(active_test=False)
    company = emp.company_id or env.company
    if not can_manage_face_data(env, company=company, lock=False):
        return False
    target_user = emp.user_id.sudo().with_context(active_test=False)
    if not target_user:
        return True
    if hasattr(target_user, '_tp_can_manage_account_target'):
        return bool(target_user.with_env(env)._tp_can_manage_account_target(allow_self=allow_self))
    return True


def require_face_target_access(env, employee, allow_self=True):
    """Raise AccessError if caller cannot manage ``employee``'s face data under DEC-062/DEC-076."""
    require_face_admin(env, company=(employee.sudo().with_context(active_test=False).company_id if employee else env.company))
    if employee and not can_manage_face_target(env, employee, allow_self=allow_self):
        raise AccessError(
            env._(
                'Tài khoản quản trị này được bảo vệ theo chính sách phân quyền hiện hành; '
                'bạn không có quyền thay đổi hoặc truy cập dữ liệu khuôn mặt của tài khoản này.'
            ),
        )


def correction_admins(env, company=None):
    """Admins who receive and handle every attendance correction of ``company``.

    = the Original Admin(s) plus delegated Full Admins with a live grant in that company, resolved
    only through tp_admin_delegation. HR managers and department heads never qualify by themselves. Without the delegation module nobody qualifies (fail closed).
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
                                'đề nghị điều chỉnh công. Trưởng phòng và HR không có quyền này.'))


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
            env._('Chỉ Admin hệ thống, Admin được ủy quyền hoặc Quản lý nhân sự mới được cấu hình kết nối hoặc chạy đồng bộ.'),
        )
