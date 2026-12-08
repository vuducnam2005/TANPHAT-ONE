import { signal } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";
import { isModifiedNavClick } from "../navigation/nav_open";
import { navContext } from "../navigation/nav_state";
import { TpAppSwitcher } from "./app_switcher";
import { resolveAppDisplayLabel } from "./home_catalog";

NavBar.components = {
    ...NavBar.components,
    TpAppSwitcher,
};

patch(NavBar.prototype, {
    setup() {
        this.tpAppsOpen = signal(false);
        this.tpAppsDesktopBtn = signal.ref();
        super.setup();
        this.tpActionService = useService("action");
    },

    get tpCurrentAppLabel() {
        // NAV-GROUPS-001: inside a business group the context is "Nhóm › Mục".
        if (navContext.groupKey) {
            return navContext.sectionLabel
                ? `${navContext.groupLabel} › ${navContext.sectionLabel}`
                : navContext.groupLabel;
        }
        return resolveAppDisplayLabel(this.currentApp);
    },

    /** Breadcrumb "Nhóm › Mục › Trang" written by the grouped sidebar (labels only). */
    get tpNavCrumb() {
        return navContext.groupKey ? navContext : null;
    },

    onTpCrumbGroupClick(ev) {
        if (isModifiedNavClick(ev) || !navContext.groupXmlid) {
            return; // new tab/window keeps the real href
        }
        ev.preventDefault();
        this.tpActionService.doAction(navContext.groupXmlid, { clearBreadcrumbs: true });
    },

    toggleTpAppsSwitcher() {
        this.tpAppsOpen.set(!this.tpAppsOpen());
    },

    closeTpAppsSwitcher({ restoreFocus = true } = {}) {
        const wasOpen = this.tpAppsOpen();
        this.tpAppsOpen.set(false);
        if (wasOpen && restoreFocus) {
            requestAnimationFrame(() => {
                const trigger = this.ui.isSmall ? this.menuApps() : this.tpAppsDesktopBtn();
                trigger?.focus();
            });
        }
    },

    async onTpSubMenuSelected(section) {
        if (!section) {
            return;
        }
        await this.menuService.selectMenu(section);
        this.tpAppsOpen.set(false);
    },
});
