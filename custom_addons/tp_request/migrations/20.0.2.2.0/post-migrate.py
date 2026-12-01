# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Idempotent 20.0.2.2.0 migration: categories, schema snapshots, and completed_at backfill."""
import json
import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.tp_request.models.request_common import (
    CONTEXT_KEY,
    DEFAULT_CATEGORY_BY_HANDLER,
    INTERNAL,
)

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    RequestType = env['tp.request.type'].with_context(active_test=False)
    Req = env['tp.request'].with_context(**{CONTEXT_KEY: INTERNAL})

    types_updated = 0
    for rtype in RequestType.search([]):
        vals = {}
        expected_cat = DEFAULT_CATEGORY_BY_HANDLER.get(rtype.handler_kind or 'general', 'admin')
        if not rtype.category:
            vals['category'] = expected_cat
        if not rtype.published_schema_json:
            schema_json = json.dumps(rtype._tp_serialize_fields(), ensure_ascii=False)
            vals['published_schema_json'] = schema_json
            vals['draft_schema_json'] = schema_json
        if not rtype.published_version or rtype.published_version < (rtype.config_version or 1):
            vals['published_version'] = rtype.config_version or 1
        if vals:
            rtype.write(vals)
            types_updated += 1

    completed_filled = 0
    approved_recs = Req.search([('approval_state', '=', 'approved'), ('completed_at', '=', False)])
    for req in approved_recs:
        comp_dt = False
        if req.type_id.requires_execution:
            if req.execution_state == 'done':
                comp_dt = req.execution_done_at or req.approved_at
        else:
            comp_dt = req.approved_at
        if comp_dt:
            req.write({'completed_at': comp_dt})
            completed_filled += 1

    _logger.info(
        'tp_request 20.0.2.2.0 post-migrate: updated %s request type(s), backfilled completed_at on %s request(s).',
        types_updated, completed_filled,
    )
