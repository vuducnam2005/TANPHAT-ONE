# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.tp_hr_workspace.models.identity import (
    _IDENTITY,
    _avatar_digest,
    _compute_avatar_token,
)

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Populate initial canonical avatar version tokens for existing employees and internal users."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Emp = env["hr.employee"].sudo().with_context(active_test=False, bin_size=False)
    Partner = env["res.partner"].sudo().with_context(active_test=False, bin_size=False)

    emps = Emp.search([("tp_avatar_version", "=", False)])
    for emp in emps:
        img_hash = _avatar_digest(emp.image_1920)
        partner = emp.user_id.partner_id if (emp.user_id and emp.user_id.partner_id) else Partner.browse()
        seq = max(int(emp.tp_avatar_seq or 0), int(partner.tp_avatar_seq or 0) if partner else 0, 1)
        token = _compute_avatar_token(seq, img_hash)
        emp.with_context(_tp_identity=_IDENTITY).write({
            "tp_avatar_seq": seq,
            "tp_avatar_version": token,
        })
        if partner and len(Emp.search([("user_id", "=", emp.user_id.id)])) == 1 and len(partner.user_ids) <= 1:
            partner.with_context(_tp_identity=_IDENTITY).write({
                "tp_avatar_seq": seq,
                "tp_avatar_version": token,
            })

    partners = Partner.search([("user_ids", "!=", False), ("tp_avatar_version", "=", False)])
    for partner in partners:
        img_hash = _avatar_digest(partner.image_1920)
        seq = max(int(partner.tp_avatar_seq or 0), 1)
        token = _compute_avatar_token(seq, img_hash)
        partner.with_context(_tp_identity=_IDENTITY).write({
            "tp_avatar_seq": seq,
            "tp_avatar_version": token,
        })

    _logger.info(
        "tp_hr_workspace migration 20.0.1.29.0 completed: %d employees and %d extra partners initialized.",
        len(emps),
        len(partners),
    )
