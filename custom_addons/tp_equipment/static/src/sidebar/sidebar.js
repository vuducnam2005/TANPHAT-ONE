import {
    Component,
    computed,
    onMounted,
    onPatched,
    onWillDestroy,
    proxy,
    signal,
    useEffect,
    usePlugin,
} from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useBus, useService } from "@web/core/utils/hooks";
import { WebClient } from "@web/webclient/webclient";
import { TpUserAccountMenu } from "@tp_web_home/identity/user_account_menu";
import {
    EQ_APP_XMLID,
    LAST_LEAF_KEY,
    eqPrefs,
    isModifiedClick,
    resetPrefs,
    savePrefs,
} from "../prefs";
import { TpEquipmentReminderDialog } from "./reminder_dialog";

const LEAF_ICONS = {
    "tp_equipment.menu_overview": "dashboard",
    "tp_equipment.menu_equipment_all": "devices",
    "tp_equipment.menu_handover_hub": "swap_horiz",
    "tp_equipment.menu_requests_repairs_hub": "build_circle",
    "tp_equipment.menu_inventory_reports_hub": "fact_check",
};

// Map legacy/child menu XML IDs & res_models cleanly to the exact 5 top-level sidebar items.
const LEGACY_LEAF_MAP = {
    "tp_equipment.menu_overview": "tp_equipment.menu_overview",
    "tp_equipment.menu_equipment_all": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_stock": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_shared": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_records": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_available": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_in_use": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_attention": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_draft": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_equipment_retired": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_scan": "tp_equipment.menu_equipment_all",
    "tp_equipment.menu_handover_hub": "tp_equipment.menu_handover_hub",
    "tp_equipment.menu_moves": "tp_equipment.menu_handover_hub",
    "tp_equipment.menu_moves_pending": "tp_equipment.menu_handover_hub",
    "tp_equipment.menu_move_lines": "tp_equipment.menu_handover_hub",
    "tp_equipment.menu_receipts": "tp_equipment.menu_handover_hub",
    "tp_equipment.menu_requests_repairs_hub": "tp_equipment.menu_requests_repairs_hub",
    "tp_equipment.menu_proposals": "tp_equipment.menu_requests_repairs_hub",
    "tp_equipment.menu_repairs": "tp_equipment.menu_requests_repairs_hub",
    "tp_equipment.menu_inventory_reports_hub": "tp_equipment.menu_inventory_reports_hub",
    "tp_equipment.menu_inventories": "tp_equipment.menu_inventory_reports_hub",
    "tp_equipment.menu_import_pending": "tp_equipment.menu_inventory_reports_hub",
};

const TAG_TO_LEAF = {
    "tp_equipment.dashboard": "tp_equipment.menu_overview",
    "tp_equipment.scan": "tp_equipment.menu_equipment_all",
    "tp_equipment.handover_hub": "tp_equipment.menu_handover_hub",
    "tp_equipment.requests_repairs_hub": "tp_equipment.menu_requests_repairs_hub",
    "tp_equipment.inventory_reports_hub": "tp_equipment.menu_inventory_reports_hub",
};

const BODY_CLASSES = [
    "o_tp_eq_shell",
    "o_tp_eq_rail",
    "o_tp_eq_mobile",
    "o_tp_eq_compact",
    "o_tp_eq_reduce_motion",
];
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex='-1'])";

function readLastLeaf() {
    try {
        return Number(browser.sessionStorage.getItem(LAST_LEAF_KEY)) || 0;
    } catch {
        return 0;
    }
}

export function writeLastLeaf(id) {
    try {
        if (id) {
            browser.sessionStorage.setItem(LAST_LEAF_KEY, String(id));
        } else {
            browser.sessionStorage.removeItem(LAST_LEAF_KEY);
        }
    } catch {
        // sessionStorage unavailable
    }
}

function modelToLeafXmlid(model) {
    if (!model) return "";
    if (model.startsWith("tp.equipment.move") || model.startsWith("tp.equipment.receipt")) {
        return "tp_equipment.menu_handover_hub";
    }
    if (model.startsWith("tp.equipment.proposal") || model === "maintenance.request") {
        return "tp_equipment.menu_requests_repairs_hub";
    }
    if (model.startsWith("tp.equipment.inventory") || model === "tp.equipment.import.line") {
        return "tp_equipment.menu_inventory_reports_hub";
    }
    if (model === "maintenance.equipment") {
        return "tp_equipment.menu_equipment_all";
    }
    return "";
}

/** Personal display options shared inside the Thiết lập kho footer menu. */
export class TpEquipmentPrefs extends Component {
    static template = "tp_equipment.Prefs";
    prefs = eqPrefs;

    setDensity(density) {
        savePrefs({ density });
    }
    setMotion(motion) {
        savePrefs({ motion });
    }
    toggleCollapsed() {
        savePrefs({ collapsed: !eqPrefs.collapsed });
    }
    reset() {
        resetPrefs();
    }
}

/**
 * 5-item left sidebar for Kho thiết bị văn phòng (EQUIP-REDESIGN-001).
 *
 * - Strictly 5 top-level items from native server-filtered menu tree:
 *   1. Tổng quan
 *   2. Thiết bị
 *   3. Cấp phát và thu hồi (meaningful badge: pending moves/draft receipts)
 *   4. Yêu cầu và sửa chữa (meaningful badge: open equipment requests/repairs)
 *   5. Kiểm kê và báo cáo
 * - Rare admin/config utilities live inside the permission-gated footer button "Thiết lập kho".
 * - Updates badges via bus_service (paused when hidden, cleaned up on destroy).
 */
export class TpEquipmentSidebar extends Component {
    static template = "tp_equipment.Sidebar";
    static components = { Dropdown, DropdownItem, TpEquipmentPrefs, TpUserAccountMenu };

    prefs = eqPrefs;
    panel = signal.ref();

    app = computed(() => {
        const app = this.menu.getCurrentApp();
        return app && app.xmlid === EQ_APP_XMLID ? app : null;
    });
    mode = computed(() => {
        const size = this.ui.size();
        return size <= 1 ? "mobile" : size <= 3 ? "tablet" : "desktop";
    });
    rail = computed(
        () =>
            !this.state.drawer &&
            (this.mode() === "tablet" || (this.mode() === "desktop" && eqPrefs.collapsed))
    );
    leaves = computed(() => {
        const app = this.app();
        if (!app) {
            return [];
        }
        const tree = this.menu.getMenuAsTree(app.id);
        return (tree.childrenTree || [])
            .filter((node) => node.actionID)
            .map((node) => ({
                id: node.id,
                xmlid: node.xmlid || "",
                name: node.name,
                leaf: node,
                icon: LEAF_ICONS[node.xmlid] || "widgets",
            }));
    });

    setup() {
        this.menu = useService("menu");
        this.action = useService("action");
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.ui = usePlugin(UIPlugin);
        this.state = proxy({
            drawer: false,
            active: 0,
            badges: { handover: 0, requests_repairs: 0 },
            canConfig: false,
            canSystemConfig: false,
            canImport: false,
            showPrefs: false,
        });
        this.focusAfterPatch = null;
        this.lastApp = false;
        this.pendingLeaf = 0;
        this.alive = true;
        this.badgeSeq = 0;
        this.badgeTimer = null;

        useBus(this.env.bus, "ACTION_MANAGER:UI-UPDATED", () => this.syncActive());
        useBus(this.env.bus, "MENUS:APP-CHANGED", () => {
            this.syncActive();
            if (this.app()) {
                this.scheduleBadgeRefresh(50);
            }
        });
        useBus(this.env.bus, "TP_EQUIPMENT:REFRESH_BADGES", () => this.scheduleBadgeRefresh(80));
        useBus(this.env.bus, "TP_REQUEST:LIVE_UPDATED", () => {
            if (this.app()) this.scheduleBadgeRefresh(150);
        });
        useEffect(() => this.applyBodyClasses());

        const busService = this.env.services?.bus_service;
        let unsubEq = null;
        let unsubReq = null;
        const onVisibility = () => {
            if (!document.hidden && this.app()) {
                this.scheduleBadgeRefresh(150);
            }
        };

        onMounted(() => {
            document.addEventListener("visibilitychange", onVisibility);
            if (busService) {
                unsubEq = busService.subscribe("tp_equipment/updated", () => {
                    if (this.alive && this.app() && !document.hidden) {
                        this.scheduleBadgeRefresh(200);
                    }
                });
                unsubReq = busService.subscribe("tp_request/updated", () => {
                    if (this.alive && this.app() && !document.hidden) {
                        this.scheduleBadgeRefresh(250);
                    }
                });
                busService.start?.();
            }
            if (this.app()) {
                this.loadSidebarState();
            }
        });

        onWillDestroy(() => {
            this.alive = false;
            if (this.badgeTimer) {
                clearTimeout(this.badgeTimer);
                this.badgeTimer = null;
            }
            document.removeEventListener("visibilitychange", onVisibility);
            if (typeof unsubEq === "function") unsubEq();
            if (typeof unsubReq === "function") unsubReq();
            document.body.classList.remove(...BODY_CLASSES);
        });

        onPatched(() => {
            const target = this.focusAfterPatch;
            this.focusAfterPatch = null;
            if (target === "panel") {
                this.panel()?.querySelector(FOCUSABLE)?.focus();
            } else if (target === "toggle") {
                document.querySelector(".o_tp_eq_menu_toggle, .o_tp_eq_sb_collapse")?.focus();
            }
        });
    }

    scheduleBadgeRefresh(delayMs = 150) {
        if (!this.alive || !this.app()) return;
        if (this.badgeTimer) {
            clearTimeout(this.badgeTimer);
        }
        this.badgeTimer = setTimeout(() => {
            this.badgeTimer = null;
            this.loadSidebarState();
        }, delayMs);
    }

    async loadSidebarState() {
        if (!this.alive || !this.app()) return;
        const seq = ++this.badgeSeq;
        try {
            const res = await this.orm.call("tp.equipment.dashboard", "get_sidebar_state", []);
            if (!this.alive || seq !== this.badgeSeq || !res) return;
            this.state.badges = {
                handover: Number(res.badges?.handover || 0),
                requests_repairs: Number(res.badges?.requests_repairs || 0),
            };
            this.state.canConfig = Boolean(res.can_config);
            this.state.canSystemConfig = Boolean(res.can_system_config);
            this.state.canImport = Boolean(res.can_import);
        } catch {
            // Keep last known badge counts on transient errors.
        }
    }

    badgeFor(entry) {
        if (entry.xmlid === "tp_equipment.menu_handover_hub") {
            return this.state.badges.handover || 0;
        }
        if (entry.xmlid === "tp_equipment.menu_requests_repairs_hub") {
            return this.state.badges.requests_repairs || 0;
        }
        return 0;
    }

    badgeTitle(entry) {
        const count = this.badgeFor(entry);
        if (!count) return "";
        if (entry.xmlid === "tp_equipment.menu_handover_hub") {
            return `${count} phiếu nháp / chờ bàn giao cần xử lý`;
        }
        if (entry.xmlid === "tp_equipment.menu_requests_repairs_hub") {
            return `${count} yêu cầu thiết bị / phiếu sửa chữa đang mở`;
        }
        return "";
    }

    applyBodyClasses() {
        const on = Boolean(this.app());
        const body = document.body;
        body.classList.toggle("o_tp_eq_shell", on);
        body.classList.toggle("o_tp_eq_rail", on && this.rail());
        body.classList.toggle("o_tp_eq_mobile", on && this.mode() === "mobile");
        body.classList.toggle("o_tp_eq_compact", on && eqPrefs.density === "compact");
        body.classList.toggle("o_tp_eq_reduce_motion", on && eqPrefs.motion === "reduced");
        if (on && !this.lastApp) {
            this.scheduleBadgeRefresh(50);
        } else if (!on && this.lastApp) {
            writeLastLeaf(0);
        }
        this.lastApp = on;
    }

    /** Resolve the exact active top-level item among the 5 sidebar entries, including legacy routes. */
    syncActive() {
        this.state.drawer = false;
        if (!this.app()) {
            this.state.active = 0;
            return;
        }
        const entries = this.leaves();
        const current = this.action.currentController?.action;
        let match = null;

        if (current) {
            // 1. Direct match by actionID or actionPath
            match = entries.find(
                (e) =>
                    (current.id && e.leaf.actionID === current.id) ||
                    (current.path && e.leaf.actionPath === current.path)
            );
            // 2. Match client action tag (e.g. dashboard, scan, hubs)
            if (!match && current.tag && TAG_TO_LEAF[current.tag]) {
                const targetXmlid = TAG_TO_LEAF[current.tag];
                match = entries.find((e) => e.xmlid === targetXmlid);
            }
            // 3. Match server-passed context hint (mapped from legacy leaf XML IDs)
            if (!match && current.context?.tp_eq_leaf) {
                const mapped = LEGACY_LEAF_MAP[current.context.tp_eq_leaf];
                if (mapped) {
                    match = entries.find((e) => e.xmlid === mapped);
                }
            }
            // 4. Match by model (e.g. direct deep link to move/repair/inventory/equipment)
            if (!match && current.res_model) {
                const mapped = modelToLeafXmlid(current.res_model);
                if (mapped) {
                    match = entries.find((e) => e.xmlid === mapped);
                }
            }
        }
        if (!match && this.pendingLeaf) {
            match = entries.find((e) => e.id === this.pendingLeaf);
        }
        if (!match && !this.state.active) {
            const last = readLastLeaf();
            match = entries.find((e) => e.id === last);
            if (!match) {
                const root = router.current.actionStack?.[0]?.action;
                match = entries.find(
                    (e) => root && (e.leaf.actionPath === root || String(e.leaf.actionID) === String(root))
                );
            }
        }
        if (!match && !entries.some((e) => e.id === this.state.active)) {
            match = entries.find((e) => e.xmlid === "tp_equipment.menu_overview") || entries[0];
        }
        if (!match) {
            return;
        }
        if (match.id !== readLastLeaf()) {
            writeLastLeaf(match.id);
        }
        if (match.id !== this.state.active) {
            this.state.active = match.id;
        }
    }

    activeLabel() {
        return this.leaves().find((e) => e.id === this.state.active)?.name || "Kho thiết bị";
    }

    href(leaf) {
        const href = router.stateToUrl({ action: leaf.actionPath || leaf.actionID });
        return odoo.debug ? `${href}?debug=${encodeURIComponent(odoo.debug)}` : href;
    }

    onLeafClick(ev, entry) {
        if (isModifiedClick(ev)) {
            return;
        }
        ev.preventDefault();
        writeLastLeaf(entry.id);
        this.pendingLeaf = entry.id;
        this.closeDrawer();
        Promise.resolve(this.menu.selectMenu(entry.leaf)).finally(() => {
            this.pendingLeaf = 0;
        });
    }

    openConfigAction(xmlid) {
        this.closeDrawer();
        this.action.doAction(xmlid);
    }

    openReminderConfig() {
        this.closeDrawer();
        this.dialog.add(TpEquipmentReminderDialog, {});
    }

    togglePrefsSection() {
        this.state.showPrefs = !this.state.showPrefs;
    }

    expand() {
        if (this.mode() === "desktop") {
            savePrefs({ collapsed: false });
        } else {
            this.openDrawer();
        }
    }

    collapse() {
        savePrefs({ collapsed: true });
        this.focusAfterPatch = "toggle";
    }

    openDrawer() {
        this.state.drawer = true;
        this.focusAfterPatch = "panel";
    }

    closeDrawer() {
        if (this.state.drawer) {
            this.state.drawer = false;
            this.focusAfterPatch = "toggle";
        }
    }

    onKeydown(ev) {
        if (ev.key === "Escape" && this.state.drawer) {
            ev.preventDefault();
            ev.stopPropagation();
            this.closeDrawer();
            return;
        }
        if (ev.key === "Tab" && this.state.drawer) {
            const items = [...this.panel().querySelectorAll(FOCUSABLE)].filter(
                (el) => el.offsetParent !== null
            );
            if (!items.length) return;
            const first = items[0];
            const last = items[items.length - 1];
            if (ev.shiftKey && document.activeElement === first) {
                ev.preventDefault();
                last.focus();
            } else if (!ev.shiftKey && document.activeElement === last) {
                ev.preventDefault();
                first.focus();
            }
        }
    }
}

WebClient.components = { ...WebClient.components, TpEquipmentSidebar };
