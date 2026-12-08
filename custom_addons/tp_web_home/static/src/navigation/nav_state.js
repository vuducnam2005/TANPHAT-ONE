import { proxy } from "@odoo/owl";

/**
 * NAV-GROUPS-001 — shared, display-only navigation context.
 *
 * Written by the grouped sidebar whenever it resolves the page on screen; read by the navbar
 * breadcrumb and the mobile context line. It stores labels only (no record data, no rights).
 */
export const navContext = proxy({
    groupKey: "",
    groupLabel: "",
    groupHref: "",
    groupXmlid: "",
    sectionLabel: "",
    pageLabel: "",
});

export function setNavContext(values = {}) {
    Object.assign(navContext, {
        groupKey: values.groupKey || "",
        groupLabel: values.groupLabel || "",
        groupHref: values.groupHref || "",
        groupXmlid: values.groupXmlid || "",
        sectionLabel: values.sectionLabel || "",
        pageLabel: values.pageLabel || "",
    });
}

export function clearNavContext() {
    if (navContext.groupKey) {
        setNavContext({});
    }
}
