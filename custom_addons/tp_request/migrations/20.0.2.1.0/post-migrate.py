# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""REQ-ROUTE-001 — management route: idempotent data alignment with an inventory in the log.

1. Seeded single-step admin types (equipment assign/swap/repair, IT support): the untouched
   seed ``admin_group`` step becomes the department-head step (head approves, admin executes).
   A type an Admin already reconfigured is left as is.
2. Pending non-attendance requests whose CURRENT step is a legacy ``admin_group`` step (sent to
   every live admin): nobody is guessed (never Nam/Thuận/first admin); the Admin hệ thống receives
   it for dispatch, the request is flagged "Cần xác nhận tuyến" and a ``reroute`` history row is
   added. No notification is re-sent.
3. WAITING legacy ``admin_group`` steps of pending requests become "admin chosen when the previous
   step is approved".
Attendance corrections keep their specialised policy (DEC-061) and are not touched.
Finished requests keep their result, approvers, times, history and links unchanged.
"""
import logging

from odoo import SUPERUSER_ID, Command, api, fields

from odoo.addons.tp_request.models.request_common import (
    CONTEXT_KEY,
    INTERNAL,
    original_admin_users,
)

_logger = logging.getLogger(__name__)

SEED_TYPE_STEPS = {
    'tp_request.type_equipment_assign': ('tp_request.step_equip_assign_1', 'Trưởng phòng phê duyệt cấp phát'),
    'tp_request.type_equipment_swap': ('tp_request.step_equip_swap_1', 'Trưởng phòng phê duyệt đổi thiết bị'),
    'tp_request.type_equipment_repair': ('tp_request.step_equip_repair_1', 'Trưởng phòng xác nhận sửa chữa'),
    'tp_request.type_it_support': ('tp_request.step_it_support_1', 'Trưởng phòng xác nhận hỗ trợ IT'),
}
ACTOR_NAME = 'Hệ thống (chuyển đổi quy tắc định tuyến REQ-ROUTE-001)'


def _align_seed_types(env):
    changed = []
    for type_xmlid, (step_xmlid, new_name) in SEED_TYPE_STEPS.items():
        rtype = env.ref(type_xmlid, raise_if_not_found=False)
        step = env.ref(step_xmlid, raise_if_not_found=False)
        if not rtype or not step or step.type_id != rtype:
            continue
        if len(rtype.step_ids) != 1 or step.approver_rule != 'admin_group':
            _logger.info('REQ-ROUTE-001 type %s kept (already customised: %s step(s), rule=%s)',
                         rtype.code, len(rtype.step_ids), step.approver_rule)
            continue
        step.write({'approver_rule': 'department_manager', 'name': new_name})
        rtype.write({'config_version': rtype.config_version + 1})
        changed.append(rtype.code)
    return changed


def _reroute_legacy_pending(env):
    Req = env['tp.request'].with_context(**{CONTEXT_KEY: INTERNAL})
    History = env['tp.request.history'].with_context(**{CONTEXT_KEY: INTERNAL})
    root = env.ref('base.user_root')
    rerouted, waiting_fixed = [], []
    pending = Req.search([('approval_state', '=', 'pending'), ('handler_kind', '!=', 'attendance_correction')])
    for req in pending:
        current = req.current_step_id.with_context(**{CONTEXT_KEY: INTERNAL})
        version = current.request_version if current else req.version
        waiting = req.step_ids.filtered(
            lambda s, v=version: s.state == 'waiting' and s.approver_rule == 'admin_group' and s.request_version == v,
        ).with_context(**{CONTEXT_KEY: INTERNAL})
        if waiting:
            waiting.write({'approver_rule': 'selected_admin', 'eligible_user_ids': [Command.clear()]})
            waiting_fixed.append(req.code)
        if not (current and current.state == 'pending' and current.approver_rule == 'admin_group'):
            if waiting:
                History.create([{
                    'request_id': req.id, 'actor_id': root.id, 'actor_name': ACTOR_NAME, 'action': 'reroute',
                    'state_before': 'pending', 'state_after': 'pending', 'step_name': ', '.join(waiting.mapped('name')),
                    'note': 'Bước cấp Admin phía sau không còn gửi toàn bộ Admin; người duyệt bước trước sẽ chọn Admin nhận xử lý.',
                    'request_version': req.version, 'created_at': fields.Datetime.now(),
                }])
            continue
        before = current.eligible_user_ids
        receivers = original_admin_users(env, company=req.company_id) - req.requester_user_id
        current.write({'approver_rule': 'system_admin', 'eligible_user_ids': [Command.set(receivers.ids)]})
        req.write({
            'current_approver_ids': [Command.set(receivers.ids)],
            'all_approver_ids': [Command.set(sorted(set(req.all_approver_ids.ids) | set(receivers.ids)))],
            'route_needs_review': True,
            'version': req.version + 1,
        })
        History.create([{
            'request_id': req.id, 'actor_id': root.id, 'actor_name': ACTOR_NAME, 'action': 'reroute',
            'state_before': 'pending', 'state_after': 'pending', 'step_name': current.name,
            'note': ('Tuyến cũ gửi toàn bộ Admin (%s). Chưa đủ căn cứ chọn Admin ủy quyền cụ thể nên Admin hệ thống '
                     '(%s) tiếp nhận để điều phối; cần xác nhận tuyến. Không gửi lại thông báo.')
                    % (', '.join(before.mapped('name')) or '—', ', '.join(receivers.mapped('name')) or '—'),
            'request_version': req.version, 'created_at': fields.Datetime.now(),
        }])
        rerouted.append((req.code, before.ids, receivers.ids))
    return rerouted, waiting_fixed


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    inventory = env['tp.request'].search_read(
        [('approval_state', '=', 'pending')], ['code', 'handler_kind', 'current_step_name'],
    )
    _logger.info('REQ-ROUTE-001 inventory before: %s pending request(s): %s', len(inventory),
                 [(r['code'], r['handler_kind'], r['current_step_name']) for r in inventory])
    changed_types = _align_seed_types(env)
    rerouted, waiting_fixed = _reroute_legacy_pending(env)
    _logger.info('REQ-ROUTE-001 types aligned to department head: %s', changed_types)
    _logger.info('REQ-ROUTE-001 pending requests rerouted to Admin hệ thống (need review): %s', rerouted)
    _logger.info('REQ-ROUTE-001 waiting legacy admin steps converted to chosen-admin: %s', waiting_fixed)
