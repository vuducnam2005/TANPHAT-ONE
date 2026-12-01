# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Idempotent post-migration for tp_request 20.0.2.3.0 (REQ-BASE-PARITY-001 Wave 1)."""
import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.tp_request.models.request_common import internal

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})

    # 1. Disable forwarding on attendance_correction types (DEC-061).
    att_types = env['tp.request.type'].with_context(active_test=False).search([
        ('handler_kind', '=', 'attendance_correction'),
        ('allow_forward', '=', True),
    ])
    if att_types:
        att_types.write({'allow_forward': False})

    # 2. Backfill step.activated_at and seed tp.request.step.decision rows idempotently.
    Step = env['tp.request.step']
    Dec = env['tp.request.step.decision']
    steps = Step.sudo().search([])
    dec_step_ids = set(Dec.sudo().search([('step_id', 'in', steps.ids)]).mapped('step_id').ids) if steps else set()
    for step in steps:
        if not step.activated_at and step.state in ('pending', 'approved', 'returned', 'rejected', 'forwarded', 'forwarded_next'):
            act_ref = step.request_id.submitted_at or step.create_date
            if act_ref:
                internal(step).write({'activated_at': act_ref})
        if step.id not in dec_step_ids and step.state in ('pending', 'approved', 'returned', 'rejected'):
            if step.decided_by_id:
                internal(Dec).create({
                    'step_id': step.id,
                    'user_id': step.decided_by_id.id,
                    'decision': step.state if step.state in ('approved', 'returned', 'rejected') else 'pending',
                    'decision_mode': step.decision_mode or 'assignee',
                    'decided_at': step.decided_at,
                    'note': step.decision_note,
                    'request_version': step.request_version or 1,
                })
            elif step.state == 'pending':
                for u in step.eligible_user_ids:
                    internal(Dec).create({
                        'step_id': step.id,
                        'user_id': u.id,
                        'decision': 'pending',
                        'request_version': step.request_version or 1,
                    })

    # 3. Ensure inactive v22 catalog types get default unassigned step definitions if still empty.
    default_catalog_steps = {
        'ADMIN_STATIONERY': [
            (10, 'Trưởng phòng xác nhận', 'department_manager', 'any_one', 16.0),
            (20, 'Phó phòng Kế toán / Hành chính duyệt', 'specific_users', 'any_one', 16.0),
        ],
        'ADMIN_PRINT_DELIVERY': [
            (10, 'Trưởng phòng xác nhận in ấn / chuyển phát', 'department_manager', 'any_one', 8.0),
            (20, 'Phó phòng Kế toán phê duyệt', 'specific_users', 'any_one', 8.0),
        ],
        'ADMIN_VEHICLE': [
            (10, 'Trưởng phòng xác nhận nhu cầu xe', 'department_manager', 'any_one', 8.0),
            (20, 'Phó phòng Kế toán / Tài chính phê duyệt', 'specific_users', 'any_one', 8.0),
        ],
        'ADMIN_DISPATCH': [
            (10, 'Khối quản lý (Duyệt đồng thời)', 'specific_users', 'all_required', 12.0),
        ],
        'ADMIN_SEAL': [
            (10, 'Trưởng phòng xác nhận đóng dấu', 'department_manager', 'any_one', 8.0),
            (20, 'Phó phòng Kế toán phê duyệt', 'specific_users', 'any_one', 8.0),
        ],
        'PROJ_TASK_ASSIGN': [
            (10, 'Trưởng phòng duyệt giao việc', 'department_manager', 'any_one', 24.0),
            (20, 'Tổng giám đốc phê duyệt', 'specific_users', 'any_one', 24.0),
            (30, 'Lãnh đạo phụ trách xác nhận', 'specific_users', 'any_one', 24.0),
        ],
    }
    StepTpl = env['tp.request.type.step'].sudo()
    for code, defs in default_catalog_steps.items():
        rtype = env['tp.request.type'].with_context(active_test=False).search([
            ('code', '=', code), ('active', '=', False),
        ], limit=1)
        if rtype and not rtype.step_ids and not rtype.request_count:
            for seq, sname, rule, pol, hrs in defs:
                StepTpl.create({
                    'type_id': rtype.id,
                    'sequence': seq,
                    'name': sname,
                    'approver_rule': rule,
                    'approval_policy': pol,
                    'sla_hours': hrs,
                })

    _logger.info('REQ-BASE-PARITY-001 20.0.2.3.0 post-migrate completed.')
