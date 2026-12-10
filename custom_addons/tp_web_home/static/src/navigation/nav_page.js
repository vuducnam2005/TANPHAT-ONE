import { Component, computed, onMounted, onWillStart, onWillDestroy, proxy, useProps, useScope } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import {
    LEGACY_NAV_SECTION_MAP,
    NAV_GROUP_BY_KEY,
    NAV_PAGE_TAG,
    NAV_STATUS,
    NAV_STATUS_LABELS,
    findGroupSectionSpec,
    indexMenus,
    navRelease,
    resolveGroup,
} from "./nav_catalog";
import { isModifiedNavClick, openNavLeaf } from "./nav_open";

const HOME_ACTION = "tp_web_home.action_home";
const HOME_MENU_XMLID = "tp_web_home.menu_home";

/**
 * NAV-GROUPS-001 — group hub ("Nhân sự và Hành chính", "Văn phòng số", …) and section status page.
 * For the HR & Admin hub, loads real role-scoped summary numbers & pending approval counts from backend.
 */
export class TpNavPage extends Component {
    static template = "tp_web_home.NavPage";
    props = useProps();

    setup() {
        this.tpScope = useScope();
        this.menu = useService("menu");
        this.action = useService("action");
        this.orm = useService("orm");
        this.summaryState = proxy({
            loading: false,
            error: "",
            data: null,
        });
        this._summarySeq = 0;
        this._refreshTimer = null;
        this._unsubBus = [];
        this._onVisibility = null;
        this._onOnline = null;

        onWillStart(async () => {
            if (this.isHrAdminHub && this.hasHrSummaryBackend) {
                await this.loadHrSummary();
            }
        });

        onMounted(() => {
            if (!this.isHrAdminHub || !this.hasHrSummaryBackend) {
                return;
            }
            const schedule = () => {
                if (this.tpScope.isDestroyed()) { return; }
                if (this._refreshTimer) {
                    clearTimeout(this._refreshTimer);
                }
                this._refreshTimer = setTimeout(() => {
                    this.loadHrSummary({ silent: true });
                }, 250);
            };
            const busService = this.env.services?.bus_service;
            if (busService && typeof busService.subscribe === "function") {
                try {
                    const u1 = busService.subscribe("tp_request/updated", (...args) => schedule(...args));
                    const u2 = busService.subscribe("tp_organization/work_info_updated", (...args) => schedule(...args));
                    const u3 = busService.subscribe("tp_hr_attendance/correction_updated", (...args) => schedule(...args));
                    this._unsubBus = [u1, u2, u3].filter((fn) => typeof fn === "function");
                    busService.start?.();
                } catch {
                    this._unsubBus = [];
                }
            }
            this._onVisibility = () => {
                if (document.visibilityState === "visible") {
                    this.loadHrSummary({ silent: true });
                }
            };
            this._onOnline = () => this.loadHrSummary({ silent: true });
            document.addEventListener("visibilitychange", this._onVisibility);
            window.addEventListener("online", this._onOnline);
        });

        onWillDestroy(() => {
            this._summarySeq++;
            if (this._refreshTimer) {
                clearTimeout(this._refreshTimer);
            }
            for (const unsub of this._unsubBus) {
                unsub();
            }
            this._unsubBus = [];
            if (this._onVisibility) {
                document.removeEventListener("visibilitychange", this._onVisibility);
            }
            if (this._onOnline) {
                window.removeEventListener("online", this._onOnline);
            }
        });
    }

    get params() {
        return this.props?.action?.params || {};
    }

    get sectionKey() {
        const raw = this.params.section || "";
        return (raw && LEGACY_NAV_SECTION_MAP[`${this.params.group}:${raw}`]) || raw;
    }

    get isHub() {
        return !this.sectionKey;
    }

    get isHrAdminHub() {
        return this.params.group === "hr_admin" && this.isHub;
    }

    get hasHrSummaryBackend() {
        if (!this.orm) {
            return false;
        }
        const allMenus = this.menu.getAll?.() || [];
        return allMenus.some((m) => m.xmlid === "tp_hr_workspace.menu_hr");
    }

    async loadHrSummary({ silent = false } = {}) {
        if (this.tpScope.isDestroyed() || !this.hasHrSummaryBackend) {
            return;
        }
        const seq = ++this._summarySeq;
        if (!silent) {
            this.summaryState.loading = true;
        }
        this.summaryState.error = "";
        try {
            const payload = await this.orm.silent.call(
                "tp.hr.workspace",
                "get_hr_admin_group_summary",
                []
            );
            if (this.tpScope.isDestroyed() || seq !== this._summarySeq) {
                return;
            }
            this.summaryState.data = payload;
        } catch (err) {
            if (this.tpScope.isDestroyed() || seq !== this._summarySeq) {
                return;
            }
            if (!silent || !this.summaryState.data) {
                this.summaryState.error = err?.data?.message || "Không tải được số liệu tổng hợp.";
            }
        } finally {
            if (!this.tpScope.isDestroyed() && seq === this._summarySeq) {
                this.summaryState.loading = false;
            }
        }
    }

    group = computed(() => {
        const spec = NAV_GROUP_BY_KEY[this.params.group];
        if (!spec) {
            return null;
        }
        const menus = indexMenus(this.menu.getMenuAsTree("root"));
        return resolveGroup(spec, menus, { release: navRelease(), debug: odoo.debug || "" });
    });

    sectionSpec = computed(() => {
        const spec = NAV_GROUP_BY_KEY[this.params.group];
        return findGroupSectionSpec(spec, this.sectionKey);
    });

    section = computed(() => {
        const group = this.group();
        if (!group || !this.sectionKey) {
            return null;
        }
        return (
            group.sections.find((s) => s.key === this.sectionKey) ||
            group.detailPages?.find((s) => s.key === this.sectionKey) ||
            null
        );
    });

    get isHidden() {
        return Boolean(this.sectionKey && this.sectionSpec() && !this.section());
    }

    statusLabel(status) {
        return NAV_STATUS_LABELS[status] || "";
    }

    isPlaceholder(section) {
        return Boolean(section && section.status !== NAV_STATUS.ACTIVE);
    }

    statusText(section) {
        if (!section) {
            return "";
        }
        if (section.status === NAV_STATUS.UNRELEASED) {
            return (
                section.placeholderNote ||
                "Chức năng này đã có trong kế hoạch phát triển nhưng chưa được phát hành chính thức trên hệ thống."
            );
        }
        if (section.status === NAV_STATUS.UNDEVELOPED) {
            return section.placeholderNote || "Chức năng này chưa được phát triển.";
        }
        return section.description;
    }

    previewLeaves(section) {
        return (section?.leaves || []).slice(0, 6);
    }

    async openMetric(metricKey) {
        if (!this.orm || !this.hasHrSummaryBackend) {
            return;
        }
        const act = await this.orm.call("tp.hr.workspace", "action_hr_admin_drilldown", [metricKey]);
        if (act) {
            await this.action.doAction(act);
        }
    }

    async onLeafClick(ev, leaf) {
        if (isModifiedNavClick(ev)) {
            return;
        }
        ev.preventDefault();
        await openNavLeaf({ menu: this.menu, action: this.action }, leaf);
    }

    async openHub(ev) {
        if (ev && isModifiedNavClick(ev)) {
            return;
        }
        ev?.preventDefault();
        const group = this.group();
        if (group?.hub) {
            await openNavLeaf({ menu: this.menu, action: this.action }, group.hub);
        }
    }

    async goHome(ev) {
        if (ev && isModifiedNavClick(ev)) {
            return;
        }
        ev?.preventDefault();
        await this.action.doAction(HOME_ACTION, { clearBreadcrumbs: true });
        const home = this.menu.getAll().find((m) => m.xmlid === HOME_MENU_XMLID);
        if (home) {
            this.menu.setCurrentMenu(home);
        }
    }
}

registry.category("actions").add(NAV_PAGE_TAG, TpNavPage);
