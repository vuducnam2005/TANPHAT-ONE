import { registry } from "@web/core/registry";

/**
 * UI-BACK-001 / CRM-002: where the shared "Quay lại" goes for a partner profile opened by deep link
 * (/app/doi-tac/<id>, no previous screen). Directory partners → "Tất cả đối tác"; any other res.partner
 * (contact persons, users, employees) keeps the default: the list of the action it was opened from.
 */
const backFallbacks = registry.category("tp_back_fallbacks");

backFallbacks.add("res.partner", (data) => (data?.tp_partner_code ? "tp_partner.action_partners" : null), {
    force: true,
});
backFallbacks.add("tp.partner.document", "tp_partner.action_documents", { force: true });
backFallbacks.add("tp.partner.role", "tp_partner.action_roles", { force: true });
