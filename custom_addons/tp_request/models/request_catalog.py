# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).

from odoo import api, models

from .request_common import DEFAULT_CATEGORY_BY_HANDLER, REQUEST_CATEGORIES
from .request_type import CATEGORY_LABELS

SCOPE_LABELS = {
    'all_internal': 'Tất cả nhân sự nội bộ',
    'departments': 'Theo phòng ban chỉ định',
    'users': 'Theo danh sách người gửi',
}


class TpRequestCatalog(models.Model):
    _inherit = 'tp.request'

    @api.model
    def tp_catalog_data(self):
        """Return enriched permitted request template catalog for /app/de-nghi/mau."""
        boot = self.tp_create_bootstrap()
        company = self.env.company
        user = self.env.user
        emp = self._tp_own_employee(user, company)

        type_ids = [t['id'] for t in boot.get('types') or []]
        type_map = {
            t.id: t
            for t in self.env['tp.request.type'].sudo().browse(type_ids)
        }
        enriched_types = []
        for card in boot.get('types') or []:
            rtype = type_map.get(card['id'])
            if not rtype:
                continue
            preview = rtype._tp_resolve_route_preview(requester_user=user, company=company, employee=emp)
            cat = card.get('category') or rtype.category or DEFAULT_CATEGORY_BY_HANDLER.get(rtype.handler_kind, 'admin')
            step_rows = []
            for idx, st in enumerate(preview.get('steps') or [], start=1):
                step_rows.append({
                    'order': idx,
                    'name': st.get('name') or f'Bước {idx}',
                    'rule_label': st.get('rule_label') or '',
                    'policy': st.get('approval_policy') or 'any_one',
                    'sla_hours': float(st.get('sla_hours') or rtype.sla_hours or 24.0),
                    'approvers': [a.get('name') for a in (st.get('approvers') or []) if a.get('name')],
                    'ready': bool(st.get('ready', True)),
                })
            custom_fields = card.get('schema') or []
            req_notes = []
            if rtype.require_reason:
                req_notes.append('Bắt buộc nêu nội dung / lý do')
            if rtype.require_attachment:
                req_notes.append('Bắt buộc có tệp đính kèm')
            if rtype.require_needed_date:
                req_notes.append('Bắt buộc chọn ngày cần đáp ứng')
            if rtype.requires_execution:
                req_notes.append('Có bước thực hiện sau duyệt')

            enriched = dict(card)
            enriched.update({
                'category': cat,
                'category_label': CATEGORY_LABELS.get(cat, cat),
                'submitter_scope': rtype.submitter_scope or 'all_internal',
                'submitter_scope_label': SCOPE_LABELS.get(rtype.submitter_scope, 'Theo cấu hình'),
                'sla_hours': float(rtype.sla_hours or 24.0),
                'route_steps': step_rows,
                'step_count': len(step_rows),
                'custom_field_count': len(custom_fields),
                'preparation_checklist': req_notes,
            })
            enriched_types.append(enriched)

        return {
            'requester': boot.get('requester') or {},
            'categories': [{'key': k, 'label': v} for k, v in REQUEST_CATEGORIES],
            'types': enriched_types,
            'total': len(enriched_types),
        }
