# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Idempotent 20.0.2.0.0 migration for tp_digital_office announcements without fabricating history."""
import logging

from odoo import SUPERUSER_ID, api, fields

from odoo.addons.tp_digital_office.models.announcement_grant import (
    employee_for_user_in_company,
    internal_ctx,
    sanitize_announcement_content,
)

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    Ann = env['tp.announcement'].sudo()
    Recip = env['tp.announcement.recipient'].sudo()
    Ver = env['tp.announcement.version'].sudo()
    Hist = env['tp.announcement.history'].sudo()

    # 1. Backfill sanitized body_html and defaults on all announcements
    for ann in Ann.search([]):
        vals = {}
        _plain, safe_html = sanitize_announcement_content(ann.body or '', ann.body_html or '')
        if not ann.body_html and safe_html:
            vals['body_html'] = safe_html
        if not ann.priority:
            vals['priority'] = 'normal'
        if ann.require_ack and not ann.required_ack_version:
            vals['required_ack_version'] = ann.version or 1
        if vals:
            internal_ctx(ann).write(vals)

        if ann.state == 'draft':
            continue

        # 2. Ensure v1/current version snapshot exists cleanly without overwriting
        if not Ver.search_count([('announcement_id', '=', ann.id), ('version', '=', ann.version)]):
            internal_ctx(Ver).create({
                'announcement_id': ann.id,
                'version': ann.version,
                'name': ann.name,
                'category': ann.category,
                'priority': ann.priority or 'normal',
                'body': ann.body or '',
                'body_html': safe_html,
                'require_ack': bool(ann.require_ack),
                'ack_deadline': ann.ack_deadline,
                'major_reack': False,
                'change_reason': 'Chốt phiên bản từ dữ liệu hiện hữu khi nâng cấp 20.0.2.0.0',
                'actor_id': ann.published_by_id.id or ann.issuer_user_id.id,
                'created_at': ann.published_at or fields.Datetime.now(),
                'is_legacy_snapshot': True,
            })

        # 3. Snapshot missing recipient rows only without fabricating seen/ack timestamps
        if not Recip.search_count([('announcement_id', '=', ann.id)]):
            resolved = ann._tp_resolve_recipients(
                ann.company_id, ann.audience_scope,
                ann.target_user_ids, ann.target_department_ids,
                bool(ann.include_child_depts), ann.issuer_user_id,
            )
            ack_by_uid = {}
            for ack in ann.ack_ids.sorted('version'):
                ack_by_uid[ack.user_id.id] = ack

            note = (
                'Chốt từ danh sách chọn trực tiếp lúc nâng cấp 20.0.2.0.0.'
                if ann.audience_scope == 'users'
                else 'Chốt theo cơ cấu nhân sự hiện trạng lúc nâng cấp 20.0.2.0.0 (trước đây chưa có snapshot người nhận).'
            )
            to_create = []
            seen_uids = set()
            for r in resolved['recipients']:
                uid = r['user_id']
                seen_uids.add(uid)
                ack = ack_by_uid.get(uid)
                to_create.append({
                    'announcement_id': ann.id,
                    'user_id': uid,
                    'user_name_snap': r['user_name'],
                    'employee_id': r['employee_id'],
                    'employee_code_snap': r['employee_code'],
                    'employee_name_snap': r['employee_name'],
                    'department_id': r['department_id'],
                    'department_name_snap': r['department_name'],
                    'seen_version': 0,  # Never fabricate historical view records
                    'ack_version': ack.version if ack else 0,
                    'acked_at': ack.acked_at if ack else False,
                    'migration_note': note,
                })
            # Also keep any real user who historically acknowledged even if later transferred
            for uid, ack in ack_by_uid.items():
                if uid in seen_uids:
                    continue
                u = env['res.users'].sudo().browse(uid)
                emp = employee_for_user_in_company(env, u, ann.company_id)
                to_create.append({
                    'announcement_id': ann.id,
                    'user_id': uid,
                    'user_name_snap': u.name,
                    'employee_id': emp.id if emp else False,
                    'employee_code_snap': getattr(emp, 'tp_employee_code', False) or '',
                    'employee_name_snap': emp.name if emp else u.name,
                    'department_id': emp.department_id.id if emp and emp.department_id else False,
                    'department_name_snap': emp.department_id.name if emp and emp.department_id else 'Chưa xác định lúc nâng cấp',
                    'seen_version': 0,
                    'ack_version': ack.version,
                    'acked_at': ack.acked_at,
                    'migration_note': 'Chốt từ lịch sử xác nhận đã đọc thực tế trước nâng cấp 20.0.2.0.0.',
                })
            if to_create:
                internal_ctx(Recip).create(to_create)
            internal_ctx(Hist).create({
                'announcement_id': ann.id,
                'action_type': 'migration',
                'version': ann.version,
                'actor_name_snap': 'Hệ thống nâng cấp 20.0.2.0.0',
                'created_at': fields.Datetime.now(),
                'reason': note,
                'summary': f'Chốt {len(to_create)} người nhận theo hiện trạng migration; không tạo giả lượt xem.',
            })

    _logger.info('tp_digital_office 20.0.2.0.0 post-migrate completed cleanly.')
