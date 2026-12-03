# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Shared constants, concurrency locks, live-admin checks and helpers for tp_request."""
import json
import re
import unicodedata
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from psycopg2 import errors as pg_errors

from odoo import _, fields
from odoo.exceptions import AccessError, UserError
from odoo.tools import SQL

DEFAULT_TZ = 'Asia/Ho_Chi_Minh'
INTERNAL = object()
BRIDGE_INTERNAL = object()
CONTEXT_KEY = '_tp_request_internal'
BRIDGE_KEY = '_tp_request_bridge'

REQUEST_CATEGORIES = [
    ('hr_attendance', 'Nhân sự & Chấm công'),
    ('equipment_it', 'Thiết bị & IT'),
    ('finance', 'Tài chính'),
    ('admin', 'Hành chính'),
    ('project_work', 'Dự án & Công việc'),
]

DEFAULT_CATEGORY_BY_HANDLER = {
    'attendance_correction': 'hr_attendance',
    'leave_request': 'hr_attendance',
    'business_trip': 'hr_attendance',
    'expense_advance': 'finance',
    'equipment_assign': 'equipment_it',
    'equipment_swap': 'equipment_it',
    'equipment_purchase': 'equipment_it',
    'equipment_repair': 'equipment_it',
    'it_support': 'equipment_it',
    'general': 'admin',
}

CUSTOM_FIELD_TYPES = [
    ('char', 'Văn bản ngắn'),
    ('text', 'Văn bản dài'),
    ('integer', 'Số nguyên'),
    ('float', 'Số thập phân / Tiền tệ'),
    ('date', 'Ngày'),
    ('datetime', 'Ngày giờ'),
    ('selection_one', 'Chọn một giá trị'),
    ('selection_many', 'Chọn nhiều giá trị'),
    ('boolean', 'Có / Không'),
    ('relation', 'Liên kết dữ liệu an toàn'),
]

SAFE_RELATION_MODELS = [
    ('hr.department', 'Phòng ban'),
    ('tp_safe_colleagues', 'Nhân sự công ty (Tên & Phòng ban)'),
    ('project.project', 'Dự án'),
    ('own_equipment', 'Thiết bị đang sử dụng'),
]

HANDLER_KINDS = [
    ('attendance_correction', 'Điều chỉnh công'),
    ('leave_request', 'Nghỉ phép / Nghỉ việc riêng'),
    ('business_trip', 'Công tác / Hiện trường'),
    ('expense_advance', 'Tạm ứng / Thanh toán chi phí'),
    ('equipment_assign', 'Cấp thiết bị'),
    ('equipment_swap', 'Đổi thiết bị'),
    ('equipment_purchase', 'Mua bổ sung thiết bị'),
    ('equipment_repair', 'Sửa chữa / báo hỏng thiết bị'),
    ('it_support', 'Hỗ trợ IT'),
    ('general', 'Đề nghị nội bộ chung'),
]

LEAVE_KINDS = [
    ('annual', 'Nghỉ phép năm'),
    ('unpaid', 'Nghỉ không hưởng lương'),
    ('sick', 'Nghỉ ốm / Chế độ BHXH'),
    ('personal_paid', 'Nghỉ việc riêng theo chế độ'),
    ('compensatory', 'Nghỉ bù công'),
]

EXPENSE_KINDS = [
    ('advance', 'Đề nghị tạm ứng công việc / dự án'),
    ('reimbursement', 'Đề nghị thanh toán / hoàn ứng chi phí'),
]

FINANCIAL_SETTLEMENT_STATES = [
    ('not_applicable', 'Không phát sinh thu chi'),
    ('pending_disbursement', 'Đã duyệt đề xuất — Chờ chứng từ thực chi'),
    ('settled_confirmed', 'Đã đối chiếu chứng từ thực chi'),
]

APPROVAL_STATES = [
    ('draft', 'Nháp'),
    ('pending', 'Chờ duyệt'),
    ('returned', 'Trả lại bổ sung'),
    ('approved', 'Đã duyệt'),
    ('rejected', 'Từ chối'),
    ('withdrawn', 'Đã rút / hủy'),
    ('invalidated', 'Đã vô hiệu lực'),
]

EXECUTION_STATES = [
    ('not_applicable', 'Không yêu cầu thực hiện'),
    ('waiting_approval', 'Chờ duyệt xong'),
    ('pending', 'Chờ thực hiện'),
    ('in_progress', 'Đang thực hiện'),
    ('done', 'Hoàn thành'),
    ('cancelled', 'Không thể thực hiện'),
]

PRIORITIES = [
    ('normal', 'Bình thường'),
    ('high', 'Cao'),
    ('urgent', 'Khẩn cấp'),
]

SUBMITTER_SCOPES = [
    ('all_internal', 'Toàn bộ nhân viên nội bộ'),
    ('departments', 'Theo phòng ban được chọn'),
    ('users', 'Theo người dùng cụ thể'),
]

APPROVER_RULES = [
    ('specific_users', 'Người dùng cụ thể'),
    ('direct_manager', 'Quản lý trực tiếp (hồ sơ nhân sự)'),
    ('department_manager', 'Trưởng phòng — tuyến quản lý (trưởng phòng tự gửi → Admin được chọn)'),
    ('project_lead', 'Chủ trì dự án (phân công dự án)'),
    ('admin_group', 'Cấp Admin — Admin ủy quyền được chọn (mặc định Admin hệ thống)'),
    # Instance-only rules (never offered in the type configuration console).
    ('selected_admin', 'Admin ủy quyền được chọn xử lý'),
    ('system_admin', 'Admin hệ thống xử lý'),
    ('forwarded_user', 'Người được chuyển tiếp xử lý'),
]
# Rules an Admin may configure on a request type; instance-only keys are created by the route engine.
TYPE_APPROVER_RULE_KEYS = ('specific_users', 'direct_manager', 'department_manager', 'project_lead', 'admin_group')
# Instance steps that belong to the admin level of the management route.
ADMIN_LEVEL_RULES = ('selected_admin', 'system_admin', 'admin_group')
# Legacy instance steps created before REQ-ROUTE-001 used 'admin_group' = every live admin.
LEGACY_ADMIN_RULE_LABEL = 'Tuyến cũ: toàn bộ Admin gốc & Admin ủy quyền'
ONE_OF_SELECTED_LABEL = 'Một trong những người được chọn có thể xử lý'
ALL_REQUIRED_LABEL = 'Tất cả người duyệt trong bước đều phải chấp thuận'

APPROVAL_POLICIES = [
    ('any_one', 'Một người duyệt là đủ'),
    ('all_required', 'Tất cả người duyệt phải chấp thuận'),
]

FOLLOWER_EDIT_POLICIES = [
    ('requester_and_approvers', 'Người gửi và người duyệt'),
    ('approvers_only', 'Chỉ người duyệt'),
    ('locked', 'Khóa chỉnh sửa sau khi gửi'),
]

FOLLOWER_SOURCE_LABELS = {
    'manual': 'Chọn thêm',
    'default': 'Mặc định theo loại',
    'rule': 'Theo phòng ban',
}

EXECUTOR_MODES = [
    ('none', 'Không có bước thực hiện sau duyệt'),
    ('admin_group', 'Quản trị hệ thống / phụ trách Kho & IT'),
    ('specific_users', 'Người thực hiện cụ thể'),
    ('department_members', 'Thành viên phòng ban thực hiện'),
]

IT_CATEGORIES = [
    ('account', 'Tài khoản / phân quyền'),
    ('software', 'Phần mềm / cài đặt'),
    ('network', 'Mạng / VPN / máy in'),
    ('hardware', 'Phần cứng / thiết bị'),
    ('other', 'Hỗ trợ IT khác'),
]

IT_IMPACTS = [
    ('self', 'Ảnh hưởng cá nhân'),
    ('team', 'Ảnh hưởng nhóm / phòng ban'),
    ('company', 'Ảnh hưởng toàn công ty'),
]

OLD_EQUIP_CONDITIONS = [
    ('good', 'Tốt — tái sử dụng được'),
    ('limited', 'Hạn chế — cần kiểm tra'),
    ('broken', 'Hỏng — cần sửa chữa / xử lý'),
]

STEP_STATES = [
    ('waiting', 'Chờ lượt'),
    ('pending', 'Đang chờ duyệt'),
    ('approved', 'Đã chấp thuận'),
    ('returned', 'Đã trả lại'),
    ('rejected', 'Đã từ chối'),
    ('skipped', 'Đã dừng / hủy'),
    ('forwarded', 'Đã chuyển lên admin'),
    ('forwarded_next', 'Đã chuyển tiếp'),
]

STEP_DECISION_MODES = [
    ('assignee', 'Người được giao xử lý'),
    ('delegated', 'Ủy quyền duyệt thay mặt'),
    ('intervention', 'Admin hệ thống can thiệp'),
    ('forward', 'Chuyển lên admin'),
    ('forward_peer', 'Chuyển tiếp xử lý'),
]

HISTORY_ACTIONS = [
    ('create', 'Tạo đề nghị'),
    ('update', 'Cập nhật nội dung'),
    ('attachment_add', 'Thêm tệp đính kèm'),
    ('attachment_remove', 'Gỡ tệp đính kèm'),
    ('follower_update', 'Cập nhật người theo dõi'),
    ('reopen_draft', 'Mở lại bản nháp'),
    ('submit', 'Gửi phê duyệt'),
    ('resubmit', 'Gửi lại sau bổ sung'),
    ('approve_step', 'Chấp thuận bước duyệt'),
    ('approve_final', 'Hoàn tất phê duyệt'),
    ('return', 'Trả lại bổ sung'),
    ('reject', 'Từ chối'),
    ('withdraw', 'Rút / hủy đề nghị'),
    ('transfer_approver', 'Chuyển giao người duyệt'),
    ('escalate', 'Chuyển lên admin'),
    ('forward', 'Chuyển tiếp xử lý'),
    ('approve_forward', 'Chấp thuận và chuyển tiếp'),
    ('duplicate', 'Nhân bản đề nghị'),
    ('recall_to_draft', 'Rút về sửa'),
    ('invalidate', 'Vô hiệu lực sau duyệt'),
    ('archive', 'Lưu trữ hồ sơ'),
    ('unarchive', 'Khôi phục lưu trữ'),
    ('nudge', 'Nhắc xử lý'),
    ('admin_intervene', 'Admin hệ thống can thiệp'),
    ('reroute', 'Điều chỉnh tuyến xử lý'),
    ('assign_executor', 'Nhận / phân công thực hiện'),
    ('start_execution', 'Bắt đầu thực hiện'),
    ('update_progress', 'Cập nhật tiến độ thực hiện'),
    ('complete_execution', 'Hoàn thành thực hiện'),
    ('cancel_execution', 'Hủy / không thể thực hiện'),
    ('confirm_settlement', 'Xác nhận chứng từ thực chi'),
    ('link_result', 'Liên kết hồ sơ nghiệp vụ'),
]


def internal(records):
    return records.sudo().with_context(**{CONTEXT_KEY: INTERNAL})


def is_internal(records):
    return records.env.context.get(CONTEXT_KEY) is INTERNAL


def is_bridge(records):
    return records.env.context.get(BRIDGE_KEY) is BRIDGE_INTERNAL


def fold_text(value):
    text = unicodedata.normalize('NFD', str(value or '')).replace('đ', 'd').replace('Đ', 'D')
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')
    return re.sub(r'\s+', ' ', text).strip().lower()


def lock_rows(records, nowait=True):
    """Acquire PostgreSQL row lock in deterministic ID order and refresh ORM cache."""
    if not records or not records.ids:
        return
    if records.env.cr.readonly:
        return
    clause = 'FOR UPDATE NOWAIT' if nowait else 'FOR UPDATE'
    try:
        with records.env.cr.savepoint(flush=False):
            records.env.cr.execute(
                SQL(f'SELECT id FROM %s WHERE id IN %s ORDER BY id {clause}',
                    SQL.identifier(records._table), tuple(sorted(records.ids))),
            )
    except pg_errors.LockNotAvailable:
        raise UserError(_('Hồ sơ đang được xử lý bởi thao tác khác. Vui lòng thử lại sau ít giây.')) from None
    records.invalidate_recordset()


def _delegation_ready(env):
    Users = env['res.users']
    return bool(
        env.ref('tp_admin_delegation.group_original_admin', raise_if_not_found=False)
        and all(hasattr(Users, fn) for fn in ('_tp_is_original_admin', '_tp_has_live_admin_grant', '_tp_admin_lock')),
    )


def is_live_admin_user(user, company=None, lock=False):
    """True only for Original Admin or a Delegated Full Admin with a live grant in company (DEC-054/061/062)."""
    if not user:
        return False
    user = user.sudo().with_context(active_test=False)
    if not user.active or user.share or not user.has_group('base.group_system'):
        return False
    if company and company not in user.company_ids:
        return False
    if not _delegation_ready(user.env):
        return False
    if lock and not user.env.cr.readonly:
        user._tp_admin_lock()
        user.invalidate_recordset(['active', 'share', 'company_ids', 'group_ids', 'all_group_ids'])
        if not user.active or user.share or not user.has_group('base.group_system'):
            return False
    if user._tp_is_original_admin(company=company):
        return True
    if company:
        return bool(user._tp_has_live_admin_grant(company=company))
    return bool(user._tp_has_live_admin_grant())


def live_admin_users(env, company=None):
    """Return active internal Original Admins + live Delegated Full Admins for company."""
    if not _delegation_ready(env):
        return env['res.users']
    sys_group = env.ref('base.group_system', raise_if_not_found=False)
    if not sys_group:
        return env['res.users']
    domain = [
        ('active', '=', True),
        ('share', '=', False),
        ('all_group_ids', 'in', sys_group.id),
    ]
    if company:
        domain.append(('company_ids', 'in', company.id))
    candidates = env['res.users'].sudo().with_context(active_test=False).search(domain, order='id')
    valid_ids = [u.id for u in candidates if is_live_admin_user(u, company=company)]
    return env['res.users'].browse(valid_ids)


def original_admin_users(env, company=None):
    """Live Original Admin(s) = "Admin hệ thống" (DEC-054 mechanism, never base.group_system alone).

    They always receive and monitor every submitted request of their company (REQ-ROUTE-001).
    """
    if not _delegation_ready(env):
        return env['res.users']
    group = env.ref('tp_admin_delegation.group_original_admin', raise_if_not_found=False)
    if not group:
        return env['res.users']
    domain = [('active', '=', True), ('share', '=', False), ('all_group_ids', 'in', group.id)]
    if company:
        domain.append(('company_ids', 'in', company.id))
    candidates = env['res.users'].sudo().with_context(active_test=False).search(domain, order='id')
    return env['res.users'].browse([u.id for u in candidates if u._tp_is_original_admin(company=company)])


def is_original_admin_user(user, company=None, lock=False):
    """True for any active co-equal System Admin with access to company."""
    if not user:
        return False
    user = user.sudo().with_context(active_test=False)
    if not user.active or user.share:
        return False
    if company and company not in user.company_ids:
        return False
    if not _delegation_ready(user.env):
        return False
    if lock and not user.env.cr.readonly:
        user._tp_admin_lock()
        user.invalidate_recordset(['active', 'share', 'company_ids', 'group_ids', 'all_group_ids'])
        if not user.active or user.share:
            return False
    return bool(user._tp_is_original_admin(company=company, lock=lock))


def delegated_admin_users(env, company):
    """Live Delegated Full Admins (`Admin` tier, active grant in company): selectable `Admin` approvers."""
    Users = env['res.users']
    if not company or not _delegation_ready(env):
        return Users
    sys_group = env.ref('base.group_system', raise_if_not_found=False)
    if not sys_group:
        return Users
    candidates = Users.sudo().with_context(active_test=False).search([
        ('active', '=', True),
        ('share', '=', False),
        ('all_group_ids', 'in', sys_group.id),
        ('company_ids', 'in', company.id),
    ], order='name, id')
    valid_ids = [
        u.id for u in candidates
        if not u._tp_is_original_admin(company=company) and u._tp_is_granted_admin(company=company)
    ]
    return Users.browse(valid_ids)


def resolve_department_head(env, department, company=None):
    """Resolve the live head of a department from existing HR data only (REQ-ROUTE-001).

    Sources: ``hr.department.manager_id`` (danh mục phòng ban) and the live HEAD responsibility
    ``tp.kd.department.role`` (bổ nhiệm Trưởng phòng ở Nhân sự). Never job titles, never a guess:
    conflicting sources are reported as a configuration problem and nobody is picked.

    Returns dict(user, state in ok|missing|no_account|conflict, message, department_name).
    """
    Users = env['res.users']
    result = {'user': Users, 'state': 'missing', 'message': '', 'department_name': ''}
    if not department:
        result['message'] = 'Hồ sơ nhân sự chưa gắn phòng ban nên chưa xác định được Trưởng phòng.'
        return result
    dept = department.sudo()
    company = company or dept.company_id
    dept_name = dept.name or ''
    result['department_name'] = dept_name
    manager_emp = dept.manager_id
    catalog_user = manager_emp.user_id if manager_emp else Users
    role_users = Users
    if 'tp.kd.department.role' in env:
        Role = env['tp.kd.department.role'].sudo().with_context(active_test=False)
        today = fields.Date.context_today(Role)
        roles = Role.search([
            ('company_id', '=', company.id),
            ('department_id', '=', dept.id),
            ('active', '=', True),
        ])
        live = roles.filtered(lambda r: r.date_start and r.date_start <= today and (not r.date_end or r.date_end >= today))
        role_users = live.mapped('user_id')

    candidate = Users
    if manager_emp and role_users:
        if catalog_user and len(role_users) == 1 and catalog_user == role_users:
            candidate = catalog_user
        else:
            result['state'] = 'conflict'
            result['message'] = (
                f'Phòng ban “{dept_name}” có dữ liệu Trưởng phòng không thống nhất: danh mục phòng ban ghi '
                f'“{manager_emp.name}”, bổ nhiệm Trưởng phòng ghi “{", ".join(role_users.sudo().mapped("name"))}”. '
                'Cần Admin hệ thống kiểm tra cấu hình; hệ thống không tự chọn người duyệt.'
            )
            return result
    elif manager_emp:
        if not catalog_user:
            result['state'] = 'no_account'
            result['message'] = (
                f'Trưởng phòng “{dept_name}” ({manager_emp.name}) chưa có tài khoản đăng nhập nên chưa nhận được yêu cầu.'
            )
            return result
        candidate = catalog_user
    elif role_users:
        if len(role_users) > 1:
            result['state'] = 'conflict'
            result['message'] = (
                f'Phòng ban “{dept_name}” đang có nhiều bổ nhiệm Trưởng phòng hiệu lực '
                f'({", ".join(role_users.sudo().mapped("name"))}). Cần Admin hệ thống kiểm tra cấu hình.'
            )
            return result
        candidate = role_users
    else:
        result['message'] = (
            f'Phòng ban “{dept_name}” chưa cấu hình Trưởng phòng (danh mục phòng ban hoặc bổ nhiệm Trưởng phòng ở Nhân sự).'
        )
        return result

    valid = active_internal_users(candidate, company=company)
    if not valid:
        result['state'] = 'no_account'
        result['message'] = (
            f'Trưởng phòng “{dept_name}” ({candidate.sudo().name}) chưa có tài khoản đăng nhập đang hoạt động.'
        )
        return result
    result.update(user=valid, state='ok', message='')
    return result


def user_identity_rows(users, company=None):
    """Name + login + department/job so two admins with similar names stay distinguishable."""
    rows = []
    if not users:
        return rows
    Emp = users.env['hr.employee'].sudo()
    for user in users.sudo():
        domain = [('user_id', '=', user.id)]
        if company:
            domain.append(('company_id', '=', company.id))
        emp = Emp.search(domain, limit=1)
        rows.append({
            'id': user.id,
            'name': (emp.name if emp else '') or user.name,
            'login': user.login or '',
            'department': emp.department_id.name if emp and emp.department_id else '',
            'job': (emp.job_title or (emp.job_id.name if emp.job_id else '')) if emp else '',
        })
    return rows


def is_request_manager(env, company=None, user=None, lock=False):
    """True for live admins or active internal users explicitly holding group_request_manager."""
    if env.su and not user:
        return True
    target = (user or env.user).sudo().with_context(active_test=False)
    if not target.active or target.share:
        return False
    if company and company not in target.company_ids:
        return False
    if is_live_admin_user(target, company=company, lock=lock):
        return True
    return bool(target.has_group('tp_request.group_request_manager'))


def require_request_manager(env, company=None):
    if not is_request_manager(env, company=company, lock=True):
        raise AccessError(_('Chỉ Quản trị Yêu cầu phê duyệt mới có quyền thực hiện thao tác cấu hình này.'))


def active_internal_users(users, company=None):
    """Filter a res.users recordset to active, non-share users with access to company."""
    if not users:
        return users
    checked = users.sudo().with_context(active_test=False)
    valid_ids = []
    for u in checked:
        if not u.active or u.share or not u.has_group('base.group_user'):
            continue
        if company and company not in u.company_ids:
            continue
        valid_ids.append(u.id)
    return users.env['res.users'].browse(valid_ids)


def _float_to_time(hour_val):
    """Convert float hour (e.g. 8.5 -> 08:30, 17.0 -> 17:00) into datetime.time."""
    clamped = max(0.0, min(float(hour_val or 0.0), 23.983333))
    total_mins = round(clamped * 60.0)
    return time(min(total_mins // 60, 23), total_mins % 60)


def _split_day_windows(start_h, end_h, break_start=0.0, break_end=0.0):
    """Return sorted [(time_start, time_end)] windows inside one working day."""
    if end_h <= start_h:
        return []
    if break_end > break_start and start_h < break_end and end_h > break_start:
        windows = []
        if break_start > start_h:
            windows.append((_float_to_time(start_h), _float_to_time(break_start)))
        if end_h > break_end:
            windows.append((_float_to_time(break_end), _float_to_time(end_h)))
        return windows
    return [(_float_to_time(start_h), _float_to_time(end_h))]


def _parse_reference_hours(raw_str):
    """Parse '08:30-17:00' reference hours cleanly, falling back to (8.5, 17.0)."""
    match = re.match(r'^\s*(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})\s*$', str(raw_str or ''))
    if not match:
        return 8.5, 17.0
    sh, sm, eh, em = (int(x) for x in match.groups())
    start_f = sh + sm / 60.0
    end_f = eh + em / 60.0
    if not (0.0 <= start_f < end_f <= 24.0):
        return 8.5, 17.0
    return start_f, end_f


def _resolve_company_holidays(env, company, calendar, tz_name, ref_day, horizon_days=120):
    """Fetch confirmed company-wide non-working leaves/holidays (resource_id=False)."""
    if 'resource.calendar.leaves' not in env:
        return []
    tz = ZoneInfo(tz_name or DEFAULT_TZ)
    start_bound = datetime.combine(ref_day - timedelta(days=1), time(0, 0), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
    end_bound = datetime.combine(ref_day + timedelta(days=horizon_days), time(23, 59), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
    dom = [
        ('resource_id', '=', False),
        ('date_to', '>=', start_bound),
        ('date_from', '<=', end_bound),
    ]
    if company:
        dom += ['|', ('company_id', '=', False), ('company_id', '=', company.id)]
    if calendar:
        dom += ['|', ('calendar_id', '=', False), ('calendar_id', '=', calendar.id)]
    leaves = env['resource.calendar.leaves'].sudo().search(dom, order='date_from asc')
    ranges = []
    for lv in leaves:
        if lv.date_from and lv.date_to and lv.date_to > lv.date_from:
            ranges.append((
                lv.date_from.replace(tzinfo=UTC).astimezone(tz),
                lv.date_to.replace(tzinfo=UTC).astimezone(tz),
            ))
    return ranges


def resolve_company_working_schedule(env, company=None, department=None, ref_date=None):
    """Resolve verified working hours, holidays & timezone strictly from company config (never inventing unverified days).

    Priority:
      1. Confirmed ``tp.hr.attendance.rule`` for the company/department & reference date.
      2. Non-zero ``resource.calendar.attendance`` intervals on ``company.resource_calendar_id``.
      3. Confirmed ``tp_hr_attendance.reference_hours`` (Mon-Fri, fallback 08:30-17:00, lunch 12:00-13:00).
    """
    company = company or env.company
    partner = company.sudo().partner_id if company else None
    tz_name = (partner.tz if partner and partner.tz else None) or env.user.tz or DEFAULT_TZ
    try:
        ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        tz_name = DEFAULT_TZ
    ref_day = ref_date or fields.Date.context_today(env.user)
    cal = company.sudo().resource_calendar_id if company else None
    holidays = _resolve_company_holidays(env, company, cal, tz_name, ref_day)

    # 1) Confirmed HR Attendance Rule
    if 'tp.hr.attendance.rule' in env and company:
        rules = env['tp.hr.attendance.rule'].sudo().search([
            ('company_id', '=', company.id),
            ('state', '=', 'confirmed'),
            ('date_from', '<=', ref_day),
            '|', ('date_to', '=', False), ('date_to', '>=', ref_day),
        ], order='date_from desc, id desc')
        dept_rule = rules.filtered(lambda r: department and r.department_ids and department in r.department_ids)[:1]
        comp_rule = rules.filtered(lambda r: not r.department_ids)[:1]
        chosen = dept_rule or comp_rule
        if chosen:
            day_flags = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
            windows = _split_day_windows(chosen.start_hour, chosen.end_hour, chosen.break_start, chosen.break_end)
            day_windows = {idx: list(windows) for idx, f in enumerate(day_flags) if chosen[f] and windows}
            if day_windows:
                return {
                    'source': 'tp.hr.attendance.rule',
                    'tz_name': tz_name,
                    'day_windows': day_windows,
                    'holiday_ranges': holidays,
                }

    # 2) Non-zero resource.calendar intervals on company calendar
    if cal and cal.attendance_ids:
        valid_lines = cal.attendance_ids.filtered(lambda a: (a.hour_to or 0.0) > (a.hour_from or 0.0))
        if valid_lines:
            day_windows = {}
            for line in valid_lines.sorted(lambda a: (int(a.dayofweek), a.hour_from)):
                wd = int(line.dayofweek)
                day_windows.setdefault(wd, []).append((_float_to_time(line.hour_from), _float_to_time(line.hour_to)))
            return {
                'source': 'resource.calendar',
                'tz_name': tz_name,
                'day_windows': day_windows,
                'holiday_ranges': holidays,
            }

    # 3) Verified reference_hours parameter (server baseline '08:30-17:00', Mon-Fri)
    Param = env['ir.config_parameter'].sudo()
    get_param = getattr(Param, 'get_str', None) or getattr(Param, 'get_param', None)
    ref_raw = (get_param('tp_hr_attendance.reference_hours') if get_param else None) or '08:30-17:00'
    start_h, end_h = _parse_reference_hours(ref_raw)
    break_start, break_end = (12.0, 13.0) if (start_h < 12.0 and end_h > 13.0) else (0.0, 0.0)
    windows = _split_day_windows(start_h, end_h, break_start, break_end)
    return {
        'source': 'tp_hr_attendance.reference_hours',
        'tz_name': tz_name,
        'day_windows': {wd: list(windows) for wd in range(5)},
        'holiday_ranges': holidays,
    }


def add_working_hours(start_dt, hours, tz_name=DEFAULT_TZ, schedule=None):
    """Compute a deadline by adding working hours within verified working windows, skipping holidays.

    Defaults to Mon-Fri 08:30-17:00 with 12:00-13:00 lunch (7.5h/day) when no schedule is passed,
    and returns naive UTC datetime always >= start_dt.
    """
    if not start_dt or not hours or hours <= 0:
        return False
    effective_tz = (schedule or {}).get('tz_name') or tz_name or DEFAULT_TZ
    try:
        tz = ZoneInfo(effective_tz)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(DEFAULT_TZ)
    day_windows = (schedule or {}).get('day_windows')
    if not day_windows:
        default_win = _split_day_windows(8.5, 17.0, 12.0, 13.0)
        day_windows = {wd: list(default_win) for wd in range(5)}
    holiday_ranges = list((schedule or {}).get('holiday_ranges') or [])

    current = start_dt.replace(tzinfo=UTC).astimezone(tz)
    remaining = float(hours) * 60.0  # minutes

    def _effective_day_slots(day, wins):
        slots = [
            (datetime.combine(day, ws, tzinfo=tz), datetime.combine(day, we, tzinfo=tz))
            for ws, we in wins
        ]
        if not holiday_ranges:
            return slots
        for hol_s, hol_e in holiday_ranges:
            next_slots = []
            for s_dt, e_dt in slots:
                if hol_e <= s_dt or hol_s >= e_dt:
                    next_slots.append((s_dt, e_dt))
                else:
                    if s_dt < hol_s:
                        next_slots.append((s_dt, hol_s))
                    if hol_e < e_dt:
                        next_slots.append((hol_e, e_dt))
            slots = next_slots
            if not slots:
                break
        return slots

    def next_window(dt_local):
        cur_day = dt_local.date()
        for offset in range(120):
            day = cur_day + timedelta(days=offset)
            wins = day_windows.get(day.weekday()) or []
            if not wins:
                continue
            for s_dt, e_dt in _effective_day_slots(day, wins):
                if dt_local < s_dt:
                    return s_dt, e_dt
                if s_dt <= dt_local < e_dt:
                    return dt_local, e_dt
        return dt_local, dt_local + timedelta(hours=1)

    for _step in range(5000):
        if remaining <= 0.001:
            break
        win_cur, win_end = next_window(current)
        avail = (win_end - win_cur).total_seconds() / 60.0
        if avail <= 0:
            current = win_cur + timedelta(minutes=1)
            continue
        if remaining <= avail:
            current = win_cur + timedelta(minutes=remaining)
            remaining = 0.0
            break
        remaining -= avail
        current = win_end
    return current.astimezone(UTC).replace(tzinfo=None)


def add_company_working_hours(env, start_dt, hours, company=None, department=None):
    """Add working hours using the company's confirmed working schedule."""
    if not start_dt or not hours or hours <= 0:
        return False
    ref_day = start_dt.date() if isinstance(start_dt, datetime) else fields.Date.context_today(env.user)
    sched = resolve_company_working_schedule(env, company=company, department=department, ref_date=ref_day)
    return add_working_hours(start_dt, hours, tz_name=sched['tz_name'], schedule=sched)


def elapsed_company_working_hours(env, start_dt, end_dt, company=None, department=None):
    """Return elapsed company working hours (excluding breaks/non-workdays) between two UTC datetimes."""
    if not start_dt or not end_dt or end_dt <= start_dt:
        return 0.0
    ref_day = start_dt.date() if isinstance(start_dt, datetime) else fields.Date.context_today(env.user)
    sched = resolve_company_working_schedule(env, company=company, department=department, ref_date=ref_day)
    try:
        tz = ZoneInfo(sched['tz_name'] or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(DEFAULT_TZ)
    day_windows = sched.get('day_windows')
    if not day_windows:
        default_win = _split_day_windows(8.5, 17.0, 12.0, 13.0)
        day_windows = {wd: list(default_win) for wd in range(5)}

    cur_local = start_dt.replace(tzinfo=UTC).astimezone(tz)
    end_local = end_dt.replace(tzinfo=UTC).astimezone(tz)
    cur_date = cur_local.date()
    end_date = end_local.date()
    total_seconds = 0.0
    for _idx in range(400):
        if cur_date > end_date:
            break
        wins = day_windows.get(cur_date.weekday()) or []
        if wins:
            day_lo = cur_local if cur_date == cur_local.date() else datetime.combine(cur_date, time(0, 0), tzinfo=tz)
            day_hi = end_local if cur_date == end_date else datetime.combine(cur_date + timedelta(days=1), time(0, 0), tzinfo=tz)
            for w_start, w_end in wins:
                w_dt_start = datetime.combine(cur_date, w_start, tzinfo=tz)
                w_dt_end = datetime.combine(cur_date, w_end, tzinfo=tz)
                lo = max(day_lo, w_dt_start)
                hi = min(day_hi, w_dt_end)
                if hi > lo:
                    total_seconds += (hi - lo).total_seconds()
        cur_date += timedelta(days=1)
    return round(total_seconds / 3600.0, 2)


_SENSITIVE_PW_RE = re.compile(
    r'(?:^|[\s,;|(\[])(?:m[aâậ]t\s*kh[aẩ]u|matkhau|mk|pass(?:word|wd)?|pw|pin)\s*[:=]\s*\S+',
    re.IGNORECASE,
)


def has_sensitive_password_pattern(text):
    """Return True if free text looks like it contains an inline credential/password assignment."""
    if not text or not isinstance(text, str):
        return False
    return bool(_SENSITIVE_PW_RE.search(text))


def local_date_range_to_utc_bounds(date_from_str='', date_to_str='', tz_name=DEFAULT_TZ):
    """Convert YYYY-MM-DD inclusive local date bounds to naive UTC half-open [start, end_excl) datetimes."""
    try:
        tz = ZoneInfo(tz_name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(DEFAULT_TZ)
    df_str = (date_from_str or '').strip()
    dt_str = (date_to_str or '').strip()
    d_from = fields.Date.from_string(df_str) if df_str else None
    d_to = fields.Date.from_string(dt_str) if dt_str else None
    if d_from and d_to and d_from > d_to:
        raise UserError(_('Ngày bắt đầu không được lớn hơn ngày kết thúc.'))
    utc_from = datetime.combine(d_from, time(0, 0), tzinfo=tz).astimezone(UTC).replace(tzinfo=None) if d_from else None
    utc_to_excl = (
        datetime.combine(d_to + timedelta(days=1), time(0, 0), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
        if d_to else None
    )
    return utc_from, utc_to_excl


def evaluate_visible_condition(condition, values_map):
    """Evaluate safe declarative visibility JSON without eval/Python expressions.

    Supports either:
      - ``{'field': 'need_car', 'op': 'eq'|'ne'|'in'|'truthy'|'falsy', 'value': ...}``
      - ``{'all': [cond, ...]}`` or ``{'any': [cond, ...]}``
    Empty or malformed conditions return True (never silently lock/lose data).
    """
    if not condition:
        return True
    if isinstance(condition, str):
        try:
            condition = json.loads(condition)
        except (json.JSONDecodeError, TypeError):
            return True
    if not isinstance(condition, dict) or not condition:
        return True
    if 'all' in condition and isinstance(condition['all'], list):
        return all(evaluate_visible_condition(c, values_map) for c in condition['all'])
    if 'any' in condition and isinstance(condition['any'], list):
        return any(evaluate_visible_condition(c, values_map) for c in condition['any'])

    fkey = (condition.get('field') or '').strip()
    if not fkey:
        return True
    op = (condition.get('op') or 'eq').strip().lower()
    actual = (values_map or {}).get(fkey)
    target = condition.get('value')

    if op == 'truthy':
        return bool(actual) and actual != []
    if op == 'falsy':
        return not actual or actual == []
    if op == 'in':
        choices = target if isinstance(target, (list, tuple, set)) else [target]
        if isinstance(actual, (list, tuple, set)):
            return any(item in choices for item in actual)
        return actual in choices
    if op == 'ne':
        return actual != target
    return actual == target


def format_dt_local(dt_value, tz_name=DEFAULT_TZ):
    if not dt_value:
        return ''
    tz = ZoneInfo(tz_name or DEFAULT_TZ)
    return dt_value.replace(tzinfo=UTC).astimezone(tz).strftime('%d/%m/%Y %H:%M')


def format_date_vn(d_value):
    if not d_value:
        return ''
    return d_value.strftime('%d/%m/%Y')
