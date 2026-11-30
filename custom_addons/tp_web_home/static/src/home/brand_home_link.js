import { router } from "@web/core/browser/router";
import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";
import { NavBar } from "@web/webclient/navbar/navbar";
import { askUnsavedChoice } from "../back/back_navigation";
import { HOME_MENU_XMLID } from "./home_catalog";
import { isModifiedClick } from "./home_launcher";

/**
 * BRAND-HOME-001 — the TANPHAT ONE logo and wordmark lead to the main Home (/app/trang-chu).
 *
 * Navigation reuses the Home menu + action service (same as the Home shortcut), so the URL,
 * session, breadcrumbs and access-filtered Home stay native; nothing uses window.location.
 * While this intent is active a dirty native form asks "Lưu và rời trang / Bỏ thay đổi / Ở lại"
 * (the shared unsaved-changes dialog) instead of saving silently.
 */
export const brandHomeIntent = { active: false };

export function findHomeMenu(menuService) {
    return menuService.getAll().find((menu) => menu.xmlid === HOME_MENU_XMLID) || null;
}

export function brandHomeHref(menuService) {
    const home = findHomeMenu(menuService);
    if (!home) {
        return "/odoo";
    }
    const href = router.stateToUrl({ action: home.actionPath || home.actionID });
    return odoo.debug ? `${href}?debug=${encodeURIComponent(odoo.debug)}` : href;
}

export function isHomeCurrent(menuService, actionService) {
    const home = findHomeMenu(menuService);
    const current = actionService.currentController?.action;
    if (!current) {
        return false;
    }
    return (
        current.tag === "tp_web_home.home" ||
        current.xml_id === "tp_web_home.action_home" ||
        Boolean(home && current.id && current.id === home.actionID)
    );
}

// The intent only has to outlive the leave checks of one navigation; never let a stalled
// navigation keep it on (a later click restarts it, the action service keeps the latest).
const INTENT_TTL_MS = 15000;
let intentSeq = 0;

export async function goHomeFromBrand({ menuService, actionService }) {
    if (isHomeCurrent(menuService, actionService)) {
        return true; // already Home: no reload loop
    }
    const seq = ++intentSeq;
    const release = () => {
        if (intentSeq === seq) {
            brandHomeIntent.active = false;
        }
    };
    brandHomeIntent.active = true;
    const timer = setTimeout(release, INTENT_TTL_MS);
    try {
        const home = findHomeMenu(menuService);
        if (home) {
            await menuService.selectMenu(home);
        } else {
            await actionService.doAction("tp_web_home.action_home", { clearBreadcrumbs: true });
        }
        return true;
    } finally {
        clearTimeout(timer);
        release();
    }
}

patch(NavBar.prototype, {
    get tpBrandHomeHref() {
        return brandHomeHref(this.menuService);
    },

    onTpBrandClick(ev) {
        if (isModifiedClick(ev)) {
            return; // Ctrl/Cmd/middle click: let the browser open Home in a new tab
        }
        ev.preventDefault();
        return goHomeFromBrand({ menuService: this.menuService, actionService: this.actionService });
    },
});

patch(FormController.prototype, {
    async beforeLeave(options = {}) {
        if (brandHomeIntent.active && !options.forceLeave && !this.skipSaveOnLeave && this.model?.root) {
            if (!(await this.model.root.isDirty())) {
                return true;
            }
            const choice = await askUnsavedChoice(this.dialogService, {
                body: "Bản ghi này có thay đổi chưa lưu. Bạn muốn làm gì trước khi về Trang chủ?",
                saveLabel: "Lưu và rời trang",
            });
            if (choice === "save") {
                return this.save({
                    reload: false,
                    onError: (error, opts) => this.onSaveError(error, opts, true),
                });
            }
            if (choice === "discard") {
                await this.model.root.discard();
                return true;
            }
            return false; // "Ở lại" or dialog dismissed
        }
        return super.beforeLeave(...arguments);
    },
});
