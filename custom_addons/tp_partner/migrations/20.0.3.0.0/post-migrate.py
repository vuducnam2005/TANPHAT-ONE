"""CRM-003 migration (20.0.3.0.0): idempotent role split, sensitive note extraction, and search backfill.

Preserves every existing res.partner ID, tp_partner_code, child contact, and import provenance batch.
Never re-imports Excel data and never auto-tags all customers as investors.
"""
import html
import logging
import re

from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)

OLD_CUSTOMER_LABEL = "Khách hàng / Chủ đầu tư"
NEW_CUSTOMER_LABEL = "Khách hàng"
INVESTOR_LABEL = "Chủ đầu tư"


def _strip_html_lines(raw_comment):
    """Extract clean plain-text lines from Odoo's HTML/plain comment field."""
    if not raw_comment:
        return []
    text = str(raw_comment)
    text = re.sub(r"</p>\s*<p[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return [line.strip() for line in text.splitlines() if line.strip()]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    langs = [code for code, _name in env["res.lang"].get_installed()] or ["en_US"]
    Role = env["tp.partner.role"].sudo().with_context(active_test=False)

    # 1. Rename role_customer ("Khách hàng / Chủ đầu tư" -> "Khách hàng") across installed languages.
    customer_role = env.ref("tp_partner.role_customer", raise_if_not_found=False) or Role.search(
        [("code", "=", "customer")], limit=1
    )
    if customer_role:
        for lang in langs:
            current_name = (customer_role.with_context(lang=lang).name or "").strip()
            if current_name in ("", OLD_CUSTOMER_LABEL):
                customer_role.with_context(lang=lang).write({"name": NEW_CUSTOMER_LABEL})

    # 2. Idempotently ensure role_investor exists with XML ID tp_partner.role_investor.
    investor_role = env.ref("tp_partner.role_investor", raise_if_not_found=False) or Role.search(
        [("code", "=", "investor")], limit=1
    )
    if not investor_role:
        investor_role = Role.create({
            "name": INVESTOR_LABEL,
            "code": "investor",
            "color": 5,
            "sequence": 15,
            "active": True,
        })
    for lang in langs:
        if not (investor_role.with_context(lang=lang).name or "").strip() or investor_role.with_context(lang=lang).name != INVESTOR_LABEL:
            if not env.ref("tp_partner.role_investor", raise_if_not_found=False) or lang == "vi_VN":
                investor_role.with_context(lang=lang).write({"name": INVESTOR_LABEL})

    imd = env["ir.model.data"].sudo().search([
        ("module", "=", "tp_partner"),
        ("name", "=", "role_investor"),
    ], limit=1)
    if not imd:
        env["ir.model.data"].sudo().create({
            "module": "tp_partner",
            "name": "role_investor",
            "model": "tp.partner.role",
            "res_id": investor_role.id,
            "noupdate": True,
        })

    # 3. Assign role_investor ONLY to external directory partners with verified investor evidence:
    #    (a) Applied import line with source_key='DATA-D8-CDT' (DATA!C8:D8 Chủ đầu tư), keeping customer too.
    #    (b) Active project participation with role='investor'.
    safe_ctx = {
        "mail_notrack": True,
        "tracking_disable": True,
        "mail_create_nosubscribe": True,
        "mail_auto_subscribe_no_notify": True,
    }
    Partner = env["res.partner"].sudo().with_context(**safe_ctx)
    internal_ids = Partner._tp_internal_partner_ids()
    investor_partner_ids = set()

    if "tp.partner.import.line" in env:
        cdt_lines = env["tp.partner.import.line"].sudo().search([
            ("batch_id.state", "=", "applied"),
            ("source_key", "=", "DATA-D8-CDT"),
            ("target_partner_id", "!=", False),
        ])
        for line in cdt_lines:
            p = line.target_partner_id
            if p.active and p.tp_partner_code and not p.parent_id and p.id not in internal_ids:
                investor_partner_ids.add(p.id)

    if "tp.project.participation" in env:
        parts = env["tp.project.participation"].sudo().search([
            ("role", "=", "investor"),
            ("partner_id", "!=", False),
        ])
        for rel in parts:
            p = rel.partner_id.commercial_partner_id
            if p and p.active and p.tp_partner_code and not p.parent_id and p.id not in internal_ids:
                investor_partner_ids.add(p.id)

    linked_investor = 0
    for partner in Partner.browse(sorted(investor_partner_ids)):
        if investor_role not in partner.tp_partner_role_ids:
            partner.write({"tp_partner_role_ids": [fields.Command.link(investor_role.id)]})
            linked_investor += 1

    # 4. Normalize resolution_state on existing applied unresolved import lines (keep first per source key pending).
    if "tp.partner.import.line" in env:
        Line = env["tp.partner.import.line"].sudo()
        unresolved_lines = Line.search([
            ("batch_id.state", "=", "applied"),
            ("action", "=", "unresolved"),
        ], order="id asc")
        seen_keys = set()
        for line in unresolved_lines:
            key = (line.batch_id.source_sha256 or "", line.sheet_name or "", line.source_key or "")
            if line.resolution_state in ("linked", "created_separate", "ignored"):
                seen_keys.add(key)
                continue
            if key not in seen_keys:
                seen_keys.add(key)
                if line.resolution_state != "pending":
                    line.write({"resolution_state": "pending"})
            else:
                if line.resolution_state != "not_applicable":
                    line.write({"resolution_state": "not_applicable"})

    # 5. Extract source reference projects & sensitive invoice/tax notes out of public comment on directory partners.
    dir_partners = Partner.with_context(active_test=False).search([
        ("tp_partner_code", "!=", False),
        ("parent_id", "=", False),
    ])
    extracted_notes = 0
    for partner in dir_partners:
        if not partner.comment:
            continue
        lines = _strip_html_lines(partner.comment)
        if not lines:
            continue
        proj_vals = []
        tax_vals = []
        kept_lines = []
        changed = False
        for ln in lines:
            if ln.startswith("Dự án đã tham gia (nguồn):"):
                val = ln.split(":", 1)[1].strip()
                if val:
                    proj_vals.append(val)
                changed = True
            elif ln.startswith("Dự án tham chiếu:"):
                val = ln.split(":", 1)[1].strip()
                if val:
                    proj_vals.append(val)
                changed = True
            elif ln.startswith("Ghi chú nguồn (hóa đơn/thuế):"):
                val = ln.split(":", 1)[1].strip()
                if val:
                    tax_vals.append(val)
                changed = True
            else:
                kept_lines.append(ln)
        if changed:
            vals = {}
            if proj_vals and not (partner.tp_source_projects or "").strip():
                vals["tp_source_projects"] = "\n".join(proj_vals)
            if tax_vals and not (partner.tp_tax_note or "").strip():
                vals["tp_tax_note"] = "\n".join(tax_vals)
            vals["comment"] = "\n".join(kept_lines) if kept_lines else False
            partner.write(vals)
            extracted_notes += 1

    # 6. Recompute stored search & profile-quality fields on all directory partners.
    if dir_partners:
        dir_partners._compute_tp_search_folded()
        dir_partners._compute_tp_profile_quality()

    # 7. Archive obsolete sidebar menus cleanly (actions stay for backward compatibility).
    for menu_xmlid in ("tp_partner.menu_partners_contractor", "tp_partner.menu_partners_supplier"):
        menu = env.ref(menu_xmlid, raise_if_not_found=False)
        if menu and menu.active:
            menu.sudo().write({"active": False})

    # 8. Refresh app label to "CRM" in every installed language.
    Partner._tp_partner_apply_labels()

    _logger.info(
        "CRM-003 post-migrate complete: directory=%d, investor_linked=%d, extracted_notes=%d",
        len(dir_partners), linked_investor, extracted_notes,
    )
