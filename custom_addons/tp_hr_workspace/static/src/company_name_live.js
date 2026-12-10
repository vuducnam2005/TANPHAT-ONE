/** TPD-COMPANY-NAME-001: a company renamed from "Tổ chức" shows at once in every open session.
 *
 * The server sends ``tp_organization/work_info_updated`` with ``{company_id, name}`` to every internal user of
 * that company. The session copy of the company (user.allowedCompanies…) is updated in place and the company
 * switcher re-renders; screens that already listen to the same message reload their own payload.
 */
import { EventBus } from "@odoo/owl";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { render } from "@web/owl2/utils";
import { SwitchCompanyMenu } from "@web/webclient/switch_company_menu/switch_company_menu";

export const COMPANY_RENAMED = "TP_COMPANY_RENAMED";

export function applyCompanyName(companyId, name) {
    const clean = String(name || "").trim();
    if (!companyId || !clean) {
        return false;
    }
    let changed = false;
    for (const list of [user.allowedCompanies, user.allowedCompaniesWithAncestors, user.activeCompanies]) {
        for (const company of list || []) {
            if (company && company.id === companyId && company.name !== clean) {
                company.name = clean;
                changed = true;
            }
        }
    }
    return changed;
}

export const companyNameLiveService = {
    dependencies: ["bus_service"],
    start(env, { bus_service }) {
        const bus = new EventBus();
        bus_service.subscribe("tp_organization/work_info_updated", (payload) => {
            if (payload && applyCompanyName(payload.company_id, payload.name)) {
                bus.trigger(COMPANY_RENAMED, { id: payload.company_id, name: payload.name });
            }
        });
        return bus;
    },
};

registry.category("services").add("tp_company_name_live", companyNameLiveService);

patch(SwitchCompanyMenu.prototype, {
    setup() {
        super.setup(...arguments);
        // OWL 3 components have no this.render(); use the same helper as the core NavBar.
        useBus(useService("tp_company_name_live"), COMPANY_RENAMED, () => render(this));
    },
});
