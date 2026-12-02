# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Idempotent post-migration hook to initialize baseline snapshots without rewriting historical timestamps."""

import json

from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Request = env['tp.request'].sudo().with_context(active_test=False)
    Version = env['tp.request.version'].sudo()
    # Set default version counters cleanly without rewriting write_date/history
    cr.execute("""
        UPDATE tp_request
        SET content_version = COALESCE(NULLIF(content_version, 0), 1),
            submission_cycle = CASE
                WHEN submission_cycle IS NOT NULL AND submission_cycle > 0 THEN submission_cycle
                WHEN approval_state != 'draft' THEN 1
                ELSE 0
            END
    """)

    # Create immutable baseline snapshot for any existing request missing one, anchored at migration time
    existing_ids = set(Version.search([]).mapped('request_id').ids)
    missing_reqs = Request.search([('id', 'not in', sorted(existing_ids))] if existing_ids else [])
    if not missing_reqs:
        return
    now = fields.Datetime.now()
    # Use the official module INTERNAL marker via model helper
    from odoo.addons.tp_request.models.request_common import CONTEXT_KEY, INTERNAL
    VerInternal = Version.with_context(**{CONTEXT_KEY: INTERNAL})
    StateMap = dict(Request._fields['approval_state'].selection)
    rows = []
    for rec in missing_reqs:
        participants = {
            'requester': rec.requester_name_snap or rec.requester_user_id.name,
            'department': rec.department_name_snap or (rec.department_id.name if rec.department_id else ''),
            'approvers': [u.name for u in rec.all_approver_ids],
            'executors': [u.name for u in rec.executor_user_ids],
            'followers': [u.name for u in rec.follower_user_ids],
        }
        rows.append({
            'request_id': rec.id,
            'version_number': rec.content_version or 1,
            'submission_cycle': rec.submission_cycle or (1 if rec.approval_state != 'draft' else 0),
            'version_kind': 'baseline_migration',
            'created_at': now,
            'created_by_id': SUPERUSER_ID,
            'created_by_name': 'Hệ thống nâng cấp TP Request 20.0.2.5.0',
            'reason': 'Ảnh chụp baseline tại thời điểm nâng cấp hệ thống (giữ nguyên mốc lịch sử gốc trước nâng cấp).',
            'title_snap': rec.title,
            'approval_state_snap': StateMap.get(rec.approval_state, rec.approval_state),
            'content_snapshot_json': json.dumps(rec._tp_build_content_snapshot(), ensure_ascii=False),
            'schema_snapshot_json': rec.schema_snapshot_json or '[]',
            'route_snapshot_json': rec.route_snapshot_json or '{}',
            'participants_snapshot_json': json.dumps(participants, ensure_ascii=False),
            'attachment_manifest_json': json.dumps(rec._tp_build_attachment_manifest(), ensure_ascii=False),
        })
    if rows:
        VerInternal.create(rows)
