import { onMounted, onWillUnmount, proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { WebClient } from "@web/webclient/webclient";
import { TpHrPrefs, TpHrSidebar } from "@tp_hr_workspace/sidebar/sidebar";
import {
    ATT_APP_XMLID,
    ATT_LAST_LEAF_KEY,
    attPrefs,
    resetAttPrefs,
    saveAttPrefs,
} from "../prefs";

const ATT_GROUP_ICONS = {
    "tp_hr_attendance.menu_group_attendance": "schedule",
    "tp_hr_attendance.menu_group_attendance_admin": "tune",
    "tp_hr_attendance.menu_group_attendance_config": "settings",
};

const ATT_LEAF_ICONS = {
    "tp_hr_attendance.menu_dashboard": "dashboard",
    "tp_hr_attendance.menu_board": "table_view",
    "tp_hr_attendance.menu_mine": "event_available",
    "tp_request.menu_att_requests_hub": "fact_check",
};

const ACTION_TO_LEAF_XMLIDS = {
    "tp_hr_attendance.action_dashboard": ["tp_hr_attendance.menu_dashboard"],
    "tp_hr_attendance.action_days": ["tp_hr_attendance.menu_dashboard"],
    "tp_hr_attendance.action_late": ["tp_hr_attendance.menu_admin_late", "tp_hr_attendance.menu_dashboard"],
    "tp_hr_attendance.action_board": ["tp_hr_attendance.menu_board"],
    "tp_hr_attendance.action_mine": ["tp_hr_attendance.menu_mine"],
    "tp_hr_attendance.action_my_requests": ["tp_hr_attendance.menu_mine"],
    "tp_request.action_att_requests_hub": ["tp_request.menu_att_requests_hub"],
    "tp_request.action_att_req_mine": ["tp_request.menu_att_requests_hub"],
    "tp_request.action_att_req_to_approve": ["tp_request.menu_att_requests_hub"],
    "tp_request.action_att_req_processed": ["tp_request.menu_att_requests_hub"],
    "tp_hr_attendance.action_sources": ["tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_enti_employee_images": ["tp_hr_attendance.menu_admin_enti_images", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_events": ["tp_hr_attendance.menu_admin_events", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_rules": ["tp_hr_attendance.menu_admin_rules", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_codes": ["tp_hr_attendance.menu_admin_codes", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_assignments": ["tp_hr_attendance.menu_admin_assignments", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_source_records": ["tp_hr_attendance.menu_admin_source_records", "tp_hr_attendance.menu_sources"],
    "tp_hr_attendance.action_enti_mapping": ["tp_hr_attendance.menu_enti_mapping"],
    "tp_hr_attendance.action_enti_config": ["tp_hr_attendance.menu_enti_config"],
    "tp_hr_attendance.action_enti_logs": ["tp_hr_attendance.menu_enti_logs"],
    "tp_hr_attendance.action_review": ["tp_hr_attendance.menu_review"],
    "tp_hr_attendance.action_periods": ["tp_hr_attendance.menu_periods"],
    "tp_hr_attendance.action_logs": ["tp_hr_attendance.menu_admin_logs", "tp_hr_attendance.menu_periods"],
    "tp_hr_attendance.action_import": ["tp_hr_attendance.menu_import"],
    "tp_hr_attendance.action_import_lines": ["tp_hr_attendance.menu_admin_import_lines", "tp_hr_attendance.menu_import"],
    "tp_hr_attendance.action_file_matrix": ["tp_hr_attendance.menu_admin_file_matrix", "tp_hr_attendance.menu_import"],
};

const MODEL_TO_LEAF_XMLIDS = {
    "tp.hr.attendance.day": ["tp_hr_attendance.menu_dashboard"],
    "tp.hr.attendance.late": ["tp_hr_attendance.menu_admin_late", "tp_hr_attendance.menu_dashboard"],
    "tp.hr.attendance.correction": ["tp_hr_attendance.menu_review", "tp_hr_attendance.menu_mine"],
    "tp.hr.attendance.period": ["tp_hr_attendance.menu_periods"],
    "tp.hr.attendance.log": ["tp_hr_attendance.menu_admin_logs", "tp_hr_attendance.menu_periods"],
    "tp.hr.attendance.enti.mapping": ["tp_hr_attendance.menu_enti_mapping"],
    "tp.hr.attendance.enti.sync.log": ["tp_hr_attendance.menu_enti_logs"],
    "tp.hr.attendance.enti.employee.image": ["tp_hr_attendance.menu_admin_enti_images", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.enti.config.wizard": ["tp_hr_attendance.menu_enti_config"],
    "tp.hr.attendance.source": ["tp_hr_attendance.menu_admin_source_records", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.event": ["tp_hr_attendance.menu_admin_events", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.rule": ["tp_hr_attendance.menu_admin_rules", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.code": ["tp_hr_attendance.menu_admin_codes", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.assignment": ["tp_hr_attendance.menu_admin_assignments", "tp_hr_attendance.menu_sources"],
    "tp.hr.attendance.batch": ["tp_hr_attendance.menu_import"],
    "tp.hr.attendance.line": ["tp_hr_attendance.menu_admin_import_lines", "tp_hr_attendance.menu_import"],
};

function str(val) {
    return typeof val === "string" ? val : "";
}

function isAttendanceAction(action) {
    if (!action) {
        return false;
    }
    return (
        str(action.xml_id).startsWith("tp_hr_attendance.") ||
        str(action.tag).startsWith("tp_hr_attendance.") ||
        str(action.res_model).startsWith("tp.hr.attendance.") ||
        str(action.tag) === "tp_request.att_requests" ||
        str(action.xml_id) === "tp_request.action_att_requests_hub" ||
        str(action.xml_id).startsWith("tp_request.action_att_req_")
    );
}

const ATT_BODY_CLASSES = {
    shell: "o_tp_att_shell",
    rail: "o_tp_att_rail",
    mobile: "o_tp_att_mobile",
    compact: "o_tp_att_compact",
    reduceMotion: "o_tp_att_reduce_motion",
};

export class TpAttendancePrefs extends TpHrPrefs {
    get prefs() {
        return attPrefs;
    }

    setDensity(density) {
        saveAttPrefs({ density });
    }
    setMotion(motion) {
        saveAttPrefs({ motion });
    }
    toggleCollapsed() {
        saveAttPrefs({ collapsed: !attPrefs.collapsed });
    }
    reset() {
        resetAttPrefs();
    }
}

/**
 * Dedicated sidebar for the standalone Chấm công application.
 * Extends TpHrSidebar directly so layout, collapse rail, mobile drawer, user menu,
 * and keyboard focus handling stay 100% consistent without duplicating code or state.
 */
export class TpAttendanceSidebar extends TpHrSidebar {
    static components = { ...TpHrSidebar.components, TpAttendancePrefs };

    get appXmlid() {
        return ATT_APP_XMLID;
    }
    get appTitle() {
        return "Chấm công";
    }
    get appMark() {
        return "";
    }
    get appIcon() {
        return "schedule";
    }
    get sidebarId() {
        return "tp_att_sidebar";
    }
    get searchInputId() {
        return "tp_att_function_search";
    }
    get lastLeafKey() {
        return ATT_LAST_LEAF_KEY;
    }
    get prefsComponent() {
        return TpAttendancePrefs;
    }
    get groupIcons() {
        return ATT_GROUP_ICONS;
    }
    get leafIcons() {
        return ATT_LEAF_ICONS;
    }
    get bodyClassConfig() {
        return ATT_BODY_CLASSES;
    }
    get prefs() {
        return attPrefs;
    }
    saveAppPrefs(changes) {
        saveAttPrefs(changes);
    }
    resetAppPrefs() {
        resetAttPrefs();
    }
    get tpReadonly() {
        // Regular employees create/withdraw their own corrections & export personal sheets.
        return false;
    }

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.busService = this.env.services?.bus_service || null;
        this.liveService = this.env.services?.tp_request_live || null;
        this.attBadgeState = proxy({ requestBadge: 0 });
        this._switchingApp = false;
        this._badgeTimer = null;
        this._unsubReqBus = null;
        this._badgeLoaded = false;

        onMounted(() => {
            this.syncActive();
            this._refreshRequestBadge();
            if (this.liveService) {
                this._unsubReqBus = this.liveService.onInvalidate(() => {
                    this.attBadgeState.requestBadge = Math.max(
                        0,
                        Number(this.liveService.state.attendance.badge_count || 0)
                    );
                });
            } else if (this.busService && typeof this.busService.subscribe === "function") {
                try {
                    this._unsubReqBus = this.busService.subscribe("tp_request/updated", () => {
                        browser.clearTimeout(this._badgeTimer);
                        this._badgeTimer = browser.setTimeout(() => this._refreshRequestBadge(), 250);
                    });
                    this.busService.start?.();
                } catch {
                    this._unsubReqBus = null;
                }
            }
        });
        onWillUnmount(() => {
            browser.clearTimeout(this._badgeTimer);
            if (typeof this._unsubReqBus === "function") {
                this._unsubReqBus();
            }
        });
    }

    async _refreshRequestBadge() {
        if (!this.app()) {
            return;
        }
        try {
            const counts = this.liveService
                ? await this.liveService.refreshAttendance()
                : await this.orm.call("tp.request", "tp_attendance_request_counts", []);
            this.attBadgeState.requestBadge = Math.max(0, Number(counts?.badge_count || 0));
            this._badgeLoaded = true;
        } catch {
            // tp_request may not be available or user session refreshed; keep badge quiet.
        }
    }

    leafBadge(leaf) {
        if (leaf?.xmlid === "tp_request.menu_att_requests_hub") {
            if (this.liveService?.state?.loadedAttendance) {
                return Math.max(0, Number(this.liveService.state.attendance.badge_count || 0));
            }
            return Math.max(0, Number(this.attBadgeState?.requestBadge || 0));
        }
        return 0;
    }

    syncActive() {
        const current = this.action.currentController?.action;
        if (!this._switchingApp && isAttendanceAction(current) && this.menu.getCurrentApp()?.xmlid !== ATT_APP_XMLID) {
            const attApp = (this.menu.getApps?.() || []).find((a) => a.xmlid === ATT_APP_XMLID);
            if (attApp) {
                this._switchingApp = true;
                try {
                    this.menu.setCurrentMenu(attApp);
                } finally {
                    this._switchingApp = false;
                }
            }
        }
        super.syncActive();
        if (this.app() && !this._badgeLoaded) {
            this._refreshRequestBadge();
        }
    }

    resolveFallbackLeaf(leaves, current, controllerModel = "") {
        const xmlId = str(current?.xml_id);
        const actionXmlids = xmlId && ACTION_TO_LEAF_XMLIDS[xmlId];
        if (actionXmlids) {
            for (const targetXmlid of actionXmlids) {
                const hit = leaves.filter((l) => l.xmlid === targetXmlid);
                if (hit.length) {
                    return hit;
                }
            }
        }
        const resModel = str(current?.res_model) || str(controllerModel);
        const modelXmlids = resModel && MODEL_TO_LEAF_XMLIDS[resModel];
        if (modelXmlids) {
            for (const xmlid of modelXmlids) {
                const hit = leaves.filter((l) => l.xmlid === xmlid);
                if (hit.length) {
                    return hit;
                }
            }
        }
        return [];
    }
}

WebClient.components = { ...WebClient.components, TpAttendanceSidebar };

/**
 * NAV-GROUPS-001 — Chấm công inside "Nhân sự và Hành chính": the grouped sidebar asks this
 * adapter which leaf an attendance screen belongs to and reads the real request badge.
 */
const ATT_REQUEST_LEAF = "tp_request.menu_att_requests_hub";

registry.category("tp_nav_adapters").add("tp_hr_attendance", {
    appXmlid: ATT_APP_XMLID,
    ownsAction: isAttendanceAction,
    leafXmlids(action, controllerModel) {
        const byAction = ACTION_TO_LEAF_XMLIDS[str(action?.xml_id)];
        if (byAction) {
            return byAction;
        }
        const model = str(action?.res_model) || str(controllerModel);
        return MODEL_TO_LEAF_XMLIDS[model] || [];
    },
    setup(sidebar) {
        const orm = useService("orm");
        const busService = sidebar.env.services?.bus_service || null;
        const liveService = sidebar.env.services?.tp_request_live || null;
        const state = proxy({ count: 0 });
        let timer = null;
        let unsubscribe = null;
        let loadedFor = "";
        const hasLeaf = () => (sidebar.leaves?.() || []).some((l) => l.xmlid === ATT_REQUEST_LEAF);
        const refresh = async () => {
            if (!hasLeaf()) {
                return;
            }
            try {
                const counts = liveService
                    ? await liveService.refreshAttendance()
                    : await orm.silent.call("tp.request", "tp_attendance_request_counts", []);
                state.count = Math.max(0, Number(counts?.badge_count || 0));
            } catch {
                // keep the last known badge
            }
        };
        const onNav = () => {
            const key = sidebar.navState?.groupKey || "";
            if (key && key !== loadedFor && hasLeaf()) {
                loadedFor = key;
                refresh();
            } else if (!key) {
                loadedFor = "";
            }
        };
        useBus(sidebar.env.bus, "ACTION_MANAGER:UI-UPDATED", onNav);
        useBus(sidebar.env.bus, "MENUS:APP-CHANGED", onNav);
        onMounted(() => {
            onNav();
            if (liveService) {
                unsubscribe = liveService.onInvalidate(() => {
                    state.count = Math.max(0, Number(liveService.state.attendance.badge_count || 0));
                });
            } else if (busService && typeof busService.subscribe === "function") {
                try {
                    unsubscribe = busService.subscribe("tp_request/updated", () => {
                        browser.clearTimeout(timer);
                        timer = browser.setTimeout(refresh, 250);
                    });
                    busService.start?.();
                } catch {
                    unsubscribe = null;
                }
            }
        });
        onWillUnmount(() => {
            browser.clearTimeout(timer);
            if (typeof unsubscribe === "function") {
                unsubscribe();
            }
        });
        return {
            badge: (leaf) => {
                if (leaf?.xmlid !== ATT_REQUEST_LEAF) {
                    return 0;
                }
                if (liveService?.state?.loadedAttendance) {
                    return Math.max(0, Number(liveService.state.attendance.badge_count || 0));
                }
                return Math.max(0, Number(state.count || 0));
            },
        };
    },
});
