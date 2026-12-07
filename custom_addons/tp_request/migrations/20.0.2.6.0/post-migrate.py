# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Migrate HR_LEAVE to direct_manager_and_system_admins (ANY/OR) and ensure HR_LATE_ARRIVAL exists."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    RequestType = env['tp.request.type'].sudo().with_context(active_test=False)
    RequestStep = env['tp.request.type.step'].sudo()

    # 1) Upgrade existing HR_LEAVE default single-step template to direct_manager_and_system_admins (ANY/OR)
    leave_types = RequestType.search([('code', '=', 'HR_LEAVE')])
    for rtype in leave_types:
        steps = rtype.step_ids.sorted(lambda s: (s.sequence, s.id))
        if len(steps) == 1 and steps[0].approver_rule in ('department_manager', 'direct_manager'):
            steps[0].write({
                'name': 'Quản lý trực tiếp / Admin hệ thống duyệt nghỉ phép',
                'approver_rule': 'direct_manager_and_system_admins',
                'approval_policy': 'any_one',
            })

    # 2) Ensure HR_LATE_ARRIVAL exists cleanly on existing databases where noupdate=1 XML wasn't re-seeded
    if not RequestType.search([('code', '=', 'HR_LATE_ARRIVAL')], limit=1):
        late_type = RequestType.create({
            'code': 'HR_LATE_ARRIVAL',
            'name': 'Xin đi muộn',
            'description': (
                'Đơn xin đến muộn so với giờ bắt đầu ca theo lịch làm việc; khi được duyệt hệ thống tách rõ '
                'phần đi muộn được cho phép và phần vượt phạm vi mà không sửa giờ chấm máy gốc.'
            ),
            'guidance': (
                'Chọn ngày xin đi muộn, giờ dự kiến có mặt và nêu rõ lý do. Đơn gửi đồng thời đến '
                'Quản lý trực tiếp, Admin hệ thống và Admin tối cao (chỉ cần 1 người duyệt).'
            ),
            'icon': 'schedule_send',
            'color': '#D97706',
            'sequence': 13,
            'handler_kind': 'late_arrival',
            'submitter_scope': 'all_internal',
            'require_reason': True,
            'require_attachment': False,
            'allow_attachment': True,
            'require_needed_date': False,
            'show_project_field': False,
            'allow_reject': True,
            'allow_return': True,
            'allow_withdraw': True,
            'sla_hours': 8.0,
            'default_priority': 'normal',
            'requires_execution': False,
            'executor_mode': 'none',
            'active': True,
        })
        RequestStep.create({
            'type_id': late_type.id,
            'sequence': 10,
            'name': 'Quản lý trực tiếp / Admin hệ thống duyệt xin đi muộn',
            'approver_rule': 'direct_manager_and_system_admins',
            'approval_policy': 'any_one',
            'sla_hours': 8.0,
            'can_return': True,
            'can_reject': True,
        })
