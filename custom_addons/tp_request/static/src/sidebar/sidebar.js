/** @odoo-module **/
import {
    Component,
    computed,
    onMounted,
    onWillDestroy,
    proxy,
    signal,
    useEffect,
    usePlugin,
} from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useBus, useService } from "@web/core/utils/hooks";
import { WebClient } from "@web/webclient/webclient";
import { TpUserAccountMenu } from "@tp_web_home/identity/user_account_menu";
import { isGroupedApp } from "@tp_web_home/navigation/nav_catalog";
import { registry } from "@web/core/registry";
import {
    LAST_LEAF_KEY,
    REQ_APP_XMLID,
    isModifiedClick,
    reqPrefs,
    saveReqPrefs,
} from "../prefs";

const LEAF_ICONS = {
    "tp_request.menu_overview": "dashboard",
    "tp_request.menu_mine": "description",
    "tp_request.menu_to_approve": "fact_check",
    "tp_request.menu_to_execute": "engineering",
    "tp_request.menu_watching": "visibility",
    "tp_request.menu_catalog": "apps",
    "tp_request.menu_history": "history",
    "tp_request.menu_reports": "bar_chart",
    "tp_request.menu_delegations": "supervisor_account",
    "tp_request.menu_admin": "tune",
};

const SIDEBAR_SECTIONS = [
    { key: "overview", label: "Tổng quan", xmlids: ["tp_request.menu_overview"] },
    {
        key: "work",
        label: "Hồ sơ và công việc",
        xmlids: [
            "tp_request.menu_mine",
            "tp_request.menu_to_approve",
            "tp_request.menu_to_execute",
            "tp_request.menu_watching",
        ],
    },
    {
        key: "lookup",
        label: "Tra cứu",
        xmlids: [
            "tp_request.menu_catalog",
            "tp_request.menu_history",
            "tp_request.menu_reports",
        ],
    },
    {
        key: "governance",
        label: "Điều phối và cấu hình",
        xmlids: [
            "tp_request.menu_delegations",
            "tp_request.menu_admin",
        ],
    },
];

const BODY_CLASSES = [
    "o_tp_req_shell",
    "o_tp_req_rail",
    "o_tp_req_mobile",
    "o_tp_req_reduce_motion",
];

function readLastLeaf() {
    try {
        return Number(browser.sessionStorage.getItem(LAST_LEAF_KEY)) || 0;
    } catch {
        return 0;
    }
}

function writeLastLeaf(id) {
    try {
        if (id) {
            browser.sessionStorage.setItem(LAST_LEAF_KEY, String(id));
        } else {
            browser.sessionStorage.removeItem(LAST_LEAF_KEY);
        }
    } catch {
        // ignore
    }
}

export class TpRequestSidebar extends Component {
    static template = "tp_request.Sidebar";
    static components = { TpUserAccountMenu };

    prefs = reqPrefs;
    panel = signal.ref();

    app = computed(() => {
        const app = this.menu.getCurrentApp();
        // NAV-GROUPS-001: "Đề xuất và Phê duyệt" lives in the Văn phòng số grouped sidebar.
        return app && app.xmlid === REQ_APP_XMLID && !isGroupedApp(app.xmlid) ? app : null;
    });

    mode = computed(() => {
        const size = this.ui.size();
        return size <= 1 ? "mobile" : size <= 3 ? "tablet" : "desktop";
    });

    rail = computed(
        () =>
            !this.state.drawer &&
            (this.mode() === "tablet" || (this.mode() === "desktop" && reqPrefs.collapsed))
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
                ...node,
                icon: LEAF_ICONS[node.xmlid] || "description",
            }));
    });

    sections = computed(() => {
        const byXml = new Map();
        const assigned = new Set();
        for (const leaf of this.leaves()) {
            byXml.set(leaf.xmlid, leaf);
        }
        const out = [];
        for (const sec of SIDEBAR_SECTIONS) {
            const items = [];
            for (const xid of sec.xmlids) {
                const leaf = byXml.get(xid);
                if (leaf) {
                    items.push(leaf);
                    assigned.add(leaf.id);
                }
            }
            if (items.length) {
                out.push({ key: sec.key, label: sec.label, items });
            }
        }
        const extra = this.leaves().filter((l) => !assigned.has(l.id));
        if (extra.length) {
            out.push({ key: "other", label: "Khác", items: extra });
        }
        return out;
    });

    setup() {
        this.menu = useService("menu");
        this.action = useService("action");
        this.orm = useService("orm");
        this.busService = useService("bus_service");
        this.ui = usePlugin(UIPlugin);
        this.state = proxy({
            drawer: false,
            active: 0,
            counts: { to_approve: 0, to_execute: 0, mine_returned: 0, overdue: 0, intervene: 0 },
        });
        this.pendingLeaf = 0;

        useBus(this.env.bus, "ACTION_MANAGER:UI-UPDATED", () => {
            this.syncActive();
            if (this.app()) {
                this.refreshCounts();
            }
        });
        useBus(this.env.bus, "MENUS:APP-CHANGED", () => {
            this.syncActive();
            if (this.app()) {
                this.refreshCounts();
            }
        });
        useBus(this.env.bus, "TP_REQUEST:REFRESH_COUNTS", () => this.refreshCounts());

        this.busService.subscribe("tp_request/updated", () => {
            if (this.app()) {
                this.refreshCounts();
                this.env.bus.trigger("TP_REQUEST:LIVE_UPDATED");
            }
        });

        useEffect(() => this.applyBodyClasses());
        onMounted(() => {
            this.syncActive();
            if (this.app()) {
                this.refreshCounts();
            }
        });
        onWillDestroy(() => document.body.classList.remove(...BODY_CLASSES));
    }

    async refreshCounts() {
        try {
            const counts = await this.orm.silent.call("tp.request", "tp_sidebar_counts", []);
            if (counts) {
                Object.assign(this.state.counts, counts);
            }
        } catch {
            // keep last known counts
        }
    }

    badgeFor(leaf) {
        if (leaf.xmlid === "tp_request.menu_to_approve") {
            return this.state.counts.to_approve || 0;
        }
        if (leaf.xmlid === "tp_request.menu_to_execute") {
            return this.state.counts.to_execute || 0;
        }
        if (leaf.xmlid === "tp_request.menu_mine") {
            return this.state.counts.mine_returned || 0;
        }
        if (leaf.xmlid === "tp_request.menu_watching") {
            // REQ-ROUTE-001: Admin hệ thống sees how many pending requests need intervention.
            return this.state.counts.intervene || 0;
        }
        return 0;
    }

    badgeKind(leaf) {
        if (leaf.xmlid === "tp_request.menu_mine" || leaf.xmlid === "tp_request.menu_watching") {
            return "is-warn";
        }
        return "is-primary";
    }

    applyBodyClasses() {
        const on = Boolean(this.app());
        const body = document.body;
        body.classList.toggle("o_tp_req_shell", on);
        body.classList.toggle("o_tp_req_rail", on && this.rail());
        body.classList.toggle("o_tp_req_mobile", on && this.mode() === "mobile");
        body.classList.toggle("o_tp_req_reduce_motion", on && reqPrefs.motion === "reduced");
        if (!on) {
            writeLastLeaf(0);
        }
    }

    syncActive() {
        this.state.drawer = false;
        if (!this.app()) {
            this.state.active = 0;
            return;
        }
        const leaves = this.leaves();
        const current = this.action.currentController?.action;
        let match = current
            ? leaves.find(
                  (l) =>
                      (current.id && l.actionID === current.id) ||
                      (current.path && l.actionPath === current.path)
              )
            : null;
        if (!match && this.pendingLeaf) {
            match = leaves.find((l) => l.id === this.pendingLeaf);
        }
        if (!match) {
            const last = readLastLeaf();
            match = leaves.find((l) => l.id === last) || leaves[0];
        }
        if (match) {
            this.state.active = match.id;
            writeLastLeaf(match.id);
        }
    }

    activeLabel() {
        return this.leaves().find((l) => l.id === this.state.active)?.name || "Yêu cầu phê duyệt";
    }

    href(leaf) {
        return router.stateToUrl({ action: leaf.actionPath || leaf.actionID });
    }

    onLeafClick(ev, leaf) {
        if (isModifiedClick(ev)) {
            return;
        }
        ev.preventDefault();
        this.pendingLeaf = leaf.id;
        writeLastLeaf(leaf.id);
        this.state.drawer = false;
        Promise.resolve(this.menu.selectMenu(leaf)).finally(() => {
            this.pendingLeaf = 0;
        });
    }

    toggleCollapse() {
        saveReqPrefs({ collapsed: !reqPrefs.collapsed });
    }

    openDrawer() {
        this.state.drawer = true;
    }

    closeDrawer() {
        this.state.drawer = false;
    }
}

WebClient.components = { ...WebClient.components, TpRequestSidebar };

/**
 * NAV-GROUPS-001 — Đề xuất và Phê duyệt inside "Văn phòng số": real counters from
 * `tp_sidebar_counts`, refreshed on the same bus events the request sidebar used, and the same
 * live-update relay for the open list/detail screens.
 */
const REQ_BADGE_KEYS = {
    "tp_request.menu_to_approve": ["to_approve", ""],
    "tp_request.menu_to_execute": ["to_execute", ""],
    "tp_request.menu_mine": ["mine_returned", "is-warn"],
    "tp_request.menu_watching": ["intervene", "is-warn"],
};

registry.category("tp_nav_adapters").add("tp_request", {
    appXmlid: REQ_APP_XMLID,
    setup(sidebar) {
        const orm = useService("orm");
        const busService = useService("bus_service");
        const counts = proxy({ to_approve: 0, to_execute: 0, mine_returned: 0, intervene: 0 });
        const inRequests = () => sidebar.menu.getCurrentApp()?.xmlid === REQ_APP_XMLID;
        const hasLeaves = () => (sidebar.leaves?.() || []).some((l) => l.xmlid in REQ_BADGE_KEYS);
        const refresh = async () => {
            if (!hasLeaves()) {
                return;
            }
            try {
                const data = await orm.silent.call("tp.request", "tp_sidebar_counts", []);
                if (data) {
                    Object.assign(counts, data);
                }
            } catch {
                // keep last known counts
            }
        };
        const onNav = () => {
            if (inRequests() || sidebar.navState?.groupKey === "office") {
                refresh();
            }
        };
        useBus(sidebar.env.bus, "ACTION_MANAGER:UI-UPDATED", onNav);
        useBus(sidebar.env.bus, "MENUS:APP-CHANGED", onNav);
        useBus(sidebar.env.bus, "TP_REQUEST:REFRESH_COUNTS", () => refresh());
        busService.subscribe("tp_request/updated", () => {
            if (inRequests()) {
                refresh();
                sidebar.env.bus.trigger("TP_REQUEST:LIVE_UPDATED");
            }
        });
        onMounted(onNav);
        return {
            badge: (leaf) => {
                const spec = REQ_BADGE_KEYS[leaf?.xmlid];
                return spec ? Number(counts[spec[0]] || 0) : 0;
            },
            badgeTone: (leaf) => REQ_BADGE_KEYS[leaf?.xmlid]?.[1] || "",
        };
    },
});
