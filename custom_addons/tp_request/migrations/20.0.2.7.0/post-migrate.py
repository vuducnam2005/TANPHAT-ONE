# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Idempotent migration for tp_request 20.0.2.7.0 (DEC-081 — Unified Attendance Request Hub).

- Ensures all 8 attendance request types are active with single-step
  ``direct_manager_and_system_admins`` / ``any_one`` routing and ``allow_reject = True``.
- Leaves ALL non-attendance request types (equipment, IT, finance, general) completely untouched.
- Never modifies real employees' HR manager or department relations.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

ATTENDANCE_TYPES_SPEC = [
    {
        'xmlid': 'type_leave_request',
        'step_xmlid': 'step_leave_request_1',
        'code': 'HR_LEAVE',
        'handler_kind': 'leave_request',
        'name': 'Xin nghỉ phép',
        'old_names': {'Nghỉ phép / Nghỉ việc riêng'},
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt nghỉ phép',
        'sla_hours': 16.0,
    },
    {
        'xmlid': 'type_late_arrival',
        'step_xmlid': 'step_late_arrival_1',
        'code': 'HR_LATE_ARRIVAL',
        'handler_kind': 'late_arrival',
        'name': 'Xin đi muộn',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt xin đi muộn',
        'sla_hours': 8.0,
    },
    {
        'xmlid': 'type_early_leave',
        'step_xmlid': 'step_early_leave_1',
        'code': 'HR_EARLY_LEAVE',
        'handler_kind': 'early_leave',
        'name': 'Xin về sớm',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt xin về sớm',
        'sla_hours': 8.0,
    },
    {
        'xmlid': 'type_attendance_supplement',
        'step_xmlid': 'step_attendance_supplement_1',
        'code': 'HR_ATT_SUPPLEMENT',
        'handler_kind': 'attendance_supplement',
        'name': 'Bổ sung chấm công',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt bổ sung chấm công',
        'sla_hours': 24.0,
    },
    {
        'xmlid': 'type_attendance_correction',
        'step_xmlid': 'step_att_correction_1',
        'code': 'ATT_CORRECTION',
        'handler_kind': 'attendance_correction',
        'name': 'Điều chỉnh công',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt điều chỉnh công',
        'sla_hours': 24.0,
    },
    {
        'xmlid': 'type_business_trip',
        'step_xmlid': 'step_business_trip_1',
        'code': 'HR_BUSINESS_TRIP',
        'handler_kind': 'business_trip',
        'name': 'Công tác / Làm việc ngoài văn phòng',
        'old_names': {'Công tác / Khảo sát hiện trường'},
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt công tác / làm ngoài VP',
        'sla_hours': 16.0,
    },
    {
        'xmlid': 'type_overtime_request',
        'step_xmlid': 'step_overtime_request_1',
        'code': 'HR_OVERTIME',
        'handler_kind': 'overtime_request',
        'name': 'Đăng ký tăng ca',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt tăng ca',
        'sla_hours': 16.0,
    },
    {
        'xmlid': 'type_shift_swap',
        'step_xmlid': 'step_shift_swap_1',
        'code': 'HR_SHIFT_SWAP',
        'handler_kind': 'shift_swap',
        'name': 'Đổi ca / Làm bù',
        'old_names': set(),
        'step_name': 'Quản lý trực tiếp / Admin hệ thống duyệt đổi ca / làm bù',
        'sla_hours': 16.0,
    },
]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Type = env['tp.request.type'].with_context(active_test=False)
    Step = env['tp.request.type.step']
    ModelData = env['ir.model.data'].sudo()

    updated = 0
    for spec in ATTENDANCE_TYPES_SPEC:
        rtype = env.ref(f"tp_request.{spec['xmlid']}", raise_if_not_found=False)
        if not rtype:
            rtype = Type.search([('code', '=', spec['code'])], limit=1)
        if not rtype:
            _logger.warning('DEC-081 migration: request type %s not found after XML load.', spec['code'])
            continue

        upd = {
            'category': 'hr_attendance',
            'allow_reject': True,
            'allow_return': True,
            'allow_withdraw': True,
            'requires_execution': False,
            'executor_mode': 'none',
            'active': True,
        }
        if rtype.name in spec['old_names']:
            upd['name'] = spec['name']
        rtype.write(upd)

        step = env.ref(f"tp_request.{spec['step_xmlid']}", raise_if_not_found=False)
        if not step or step.type_id != rtype:
            step = rtype.step_ids.sorted(lambda s: (s.sequence, s.id))[:1]
        if step:
            extra_steps = rtype.step_ids - step
            if extra_steps:
                extra_steps.unlink()
            step.write({
                'sequence': 10,
                'name': spec['step_name'],
                'approver_rule': 'direct_manager_and_system_admins',
                'approval_policy': 'any_one',
                'sla_hours': step.sla_hours or spec['sla_hours'],
                'can_return': True,
                'can_reject': True,
            })
        else:
            step = Step.create({
                'type_id': rtype.id,
                'sequence': 10,
                'name': spec['step_name'],
                'approver_rule': 'direct_manager_and_system_admins',
                'approval_policy': 'any_one',
                'sla_hours': spec['sla_hours'],
                'can_return': True,
                'can_reject': True,
            })
            if not ModelData.search([('module', '=', 'tp_request'), ('name', '=', spec['step_xmlid'])], limit=1):
                ModelData.create({
                    'module': 'tp_request',
                    'name': spec['step_xmlid'],
                    'model': 'tp.request.type.step',
                    'res_id': step.id,
                    'noupdate': True,
                })
        updated += 1

    # Backfill historical reviewer read access table if present
    cr.execute("""
        SELECT to_regclass('public.tp_hr_att_correction_all_reviewer_rel'),
               to_regclass('public.tp_hr_att_correction_reviewer_rel')
    """)
    row = cr.fetchone()
    if row and row[0] and row[1]:
        cr.execute("""
            INSERT INTO tp_hr_att_correction_all_reviewer_rel (correction_id, user_id)
            SELECT correction_id, user_id
            FROM tp_hr_att_correction_reviewer_rel
            ON CONFLICT DO NOTHING
        """)

    # Deactivate old 3 separate attendance-request sidebar items if still present (actions remain active for legacy URLs!)
    for old_xmlid in (
        'tp_request.menu_att_req_mine',
        'tp_request.menu_att_req_to_approve',
        'tp_request.menu_att_req_processed',
        'tp_request.menu_att_requests_group',
    ):
        menu = env.ref(old_xmlid, raise_if_not_found=False)
        if menu and menu.active:
            menu.sudo().write({'active': False})

    # Ensure overtime icon uses supported 'schedule' glyph
    cr.execute("UPDATE tp_request_type SET icon = 'schedule' WHERE code = 'HR_OVERTIME' AND icon = 'more_time'")

    _logger.info('DEC-081 migration completed: synchronized %d attendance request types.', updated)
