import { Component, EventBus, onMounted, onWillDestroy, proxy, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { render } from "@web/owl2/utils";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";
import { useSetupAction } from "@web/search/action_hook";
import { download } from "@web/core/network/download";
import { TpEquipmentFilterBar } from "./compact_filter_bar";
import {
    ALL_ROWS_LIMIT,
    EQ_COLUMN_PREFIXES,
    eqPrefs,
    forgetColumns,
    PAGE_SIZE_OPTIONS,
    readPageSize,
    savePrefs,
    tablePageKey,
    writePageSize,
} from "../prefs";
import "./filter_profiles";

/** Page size (server paging 10/20/50/100, or all rows on SHOW_ALL_PROFILES), density and "reset columns". */
export class TpEquipmentTableTools extends Component {
    static template = "tp_equipment.TableTools";
    props = useProps();
    prefs = eqPrefs;
    pageSizes = PAGE_SIZE_OPTIONS;

    setup() {
        EQ_COLUMN_PREFIXES.add(this.columnPrefix);
        this.state = proxy({ busy: false });
        useBus(this.env.searchModel, "update", () => render(this));
    }

    get controller() {
        return this.props.controller;
    }
    get blocked() {
        return Boolean(this.controller.editedRecord);
    }
    get compact() {
        return this.prefs.density === "compact";
    }
    get columnPrefix() {
        const c = this.controller;
        return `optional_fields,${[c.props.resModel, "list", c.env.config.viewId].join(",")},`;
    }
    get optionalColumns() {
        return (this.controller.archInfo.columns || []).filter((col) => col.optional);
    }
    get showAllText() {
        const root = this.controller.model.root;
        if (root.count > root.limit) {
            return `Hiển thị ${root.limit} / ${root.count} ${root.isGrouped ? "nhóm" : "dòng"} mỗi trang`;
        }
        return `Hiển thị tất cả ${root.count} ${root.isGrouped ? "nhóm" : "dòng"}`;
    }
    async changeSize(ev) {
        const limit = Number(ev.target.value);
        if (this.blocked || !PAGE_SIZE_OPTIONS.includes(limit)) {
            return;
        }
        this.state.busy = true;
        try {
            await this.controller.model.root.load({ limit, offset: 0 });
            writePageSize(this.controller.eqPageKey, limit);
            render(this.controller);
        } finally {
            this.state.busy = false;
        }
    }
    setDensity(density) {
        savePrefs({ density });
    }
    resetColumns() {
        forgetColumns([this.columnPrefix]);
        const active = proxy(this.controller.optionalActiveFields);
        for (const col of this.optionalColumns) {
            active[col.name] = col.optional === "show";
        }
    }
    async exportXlsx() {
        if (this.blocked || this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await download({
                url: "/tp_equipment/export.xlsx",
                data: { model: this.controller.props.resModel,
                        domain: JSON.stringify(this.controller.model.root.domain) },
            });
        } finally {
            this.state.busy = false;
        }
    }

    get canExport() {
        return ["maintenance.equipment", "maintenance.request", "tp.equipment.move", "tp.equipment.move.line",
                "tp.equipment.receipt", "tp.equipment.proposal", "tp.equipment.inventory",
                "tp.equipment.inventory.line", "tp.equipment.import.batch"].includes(this.controller.props.resModel);
    }
}

// Scoped tables that list every row on one page instead of 10/20/50/100 paging.
const SHOW_ALL_PROFILES = ["equipment_users", "equipment_main"];
// Tables that show no preset chips at all (EQUIP-SIMPLE-003: only search + department/user/type/condition).
const NO_QUICK_FILTER_PROFILES = ["equipment_main"];
const MAIN_PROFILE = "equipment_main";
const SEGMENTS = {
    all: "seg_managed",
    in_use: "seg_in_use",
    available: "seg_available",
    attention: "seg_attention",
    retired: "seg_retired",
    stock: "seg_stock",
};

/**
 * EQUIP-REDESIGN-001 header of Mục 2 "Thiết bị":
 * - 5 quick filter segments strictly mapped to real backend search filters (Tất cả / Đang sử dụng /
 *   Sẵn sàng cấp phát / Cần xử lý / Ngừng quản lý), plus conditional "Trong kho" indicator when drilled down.
 * - Secondary actions dropdown (Quét QR, Cấp phát nhanh, Import Excel, Xuất Excel, Hồ sơ nháp, Tất cả hồ sơ)
 *   replacing the old 19-item "Phạm vi nâng cao" dumping ground.
 */
export class TpEquipmentMainHeader extends Component {
    static template = "tp_equipment.MainHeader";
    static components = { Dropdown, DropdownItem };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.alive = true;
        this.loadSeq = 0;
        this.state = proxy({ counts: null, failed: false, exporting: false });
        useBus(this.env.searchModel, "update", () => render(this));
        useBus(this.props.controller.eqBus, "reloaded", () => this.loadCounts());

        const busService = this.env.services?.bus_service;
        let unsub = null;
        onMounted(() => {
            if (busService) {
                unsub = busService.subscribe("tp_equipment/updated", () => {
                    if (this.alive && !document.hidden) this.loadCounts();
                });
                busService.start?.();
            }
        });
        onWillDestroy(() => {
            this.alive = false;
            if (typeof unsub === "function") unsub();
        });
        this.loadCounts();
    }
    get blocked() {
        return Boolean(this.props.controller.editedRecord);
    }
    async loadCounts() {
        if (!this.alive) return;
        const seq = ++this.loadSeq;
        try {
            const counts = await this.orm.call("maintenance.equipment", "tp_main_summary", []);
            if (!this.alive || seq !== this.loadSeq) return;
            this.state.counts = counts;
            this.state.failed = false;
        } catch {
            if (!this.alive || seq !== this.loadSeq) return;
            this.state.failed = true;
        }
    }
    count(key) {
        const value = this.state.counts?.[key];
        return Number.isInteger(value) ? value : "…";
    }
    get segItems() {
        const names = Object.values(SEGMENTS);
        const items = this.env.searchModel.getSearchItems((item) => item.type === "filter" && names.includes(item.name));
        return Object.fromEntries(items.map((item) => [item.name, item]));
    }
    get segment() {
        const items = this.segItems;
        for (const [key, filterName] of Object.entries(SEGMENTS)) {
            if (items[filterName]?.isActive) {
                return key;
            }
        }
        return "all";
    }
    get segments() {
        const list = [
            { key: "all", label: "Tất cả", count: this.count("total") },
            { key: "in_use", label: "Đang sử dụng", count: this.count("in_use_all") },
            { key: "available", label: "Sẵn sàng cấp phát", count: this.count("available") },
            { key: "attention", label: "Cần xử lý", count: this.count("attention") },
            { key: "retired", label: "Ngừng quản lý", count: this.count("retired") },
        ];
        if (this.segment === "stock") {
            list.splice(3, 0, { key: "stock", label: "Trong kho", count: this.count("stock") });
        }
        return list;
    }
    async setSegment(key) {
        if (this.blocked || key === this.segment) {
            return;
        }
        const searchModel = this.env.searchModel;
        const items = this.segItems;
        const anyItem = Object.values(items)[0];
        const groupId = anyItem?.groupId;
        const target = items[SEGMENTS[key]];
        const previous = searchModel.blockNotification;
        searchModel.blockNotification = true;
        try {
            if (groupId !== undefined) {
                searchModel.deactivateGroup(groupId);
            }
        } finally {
            searchModel.blockNotification = previous;
        }
        if (target) {
            searchModel.toggleSearchItem(target.id);
        } else {
            await searchModel._notify();
        }
    }
    openAction(xmlid) {
        if (!this.blocked) {
            this.actionService.doAction(xmlid);
        }
    }
    async exportXlsx() {
        if (this.blocked || this.state.exporting) return;
        this.state.exporting = true;
        try {
            await download({
                url: "/tp_equipment/export.xlsx",
                data: {
                    model: this.props.controller.props.resModel,
                    domain: JSON.stringify(this.props.controller.model.root.domain),
                },
            });
        } finally {
            if (this.alive) this.state.exporting = false;
        }
    }
}

const QUICK_FILTER_EXCLUDES = {
    equipment_users: ["q_available", "q_in_use", "q_draft", "q_printer_copier"],
    equipment_shared: ["q_available", "q_in_use", "q_draft", "q_archived_holder", "q_printer_copier"],
};

export class TpEquipmentQuickFilters extends Component {
    static template = "tp_equipment.QuickFilters";
    static components = { TpEquipmentFilterBar };
    props = useProps();

    setup() {
        useBus(this.env.searchModel, "update", () => render(this));
    }
    get controller() {
        return this.props.controller;
    }
    get blocked() {
        return Boolean(this.controller.editedRecord);
    }
    get filters() {
        // Scoped tables hide quick filters that contradict their fixed backend domain (EQUIP-UI-002).
        const profile = this.controller.props.context?.tp_filter_profile;
        if (NO_QUICK_FILTER_PROFILES.includes(profile)) {
            return [];
        }
        const hidden = QUICK_FILTER_EXCLUDES[profile] || [];
        return this.env.searchModel
            .getSearchItems((item) => item.type === "filter" && !item.custom && item.name?.startsWith("q_")
                && !hidden.includes(item.name))
            .slice(0, 9);
    }
    advanced() {
        this.controller.rootRef?.()?.querySelector(".o_searchview_dropdown_toggler")?.click();
    }
    clearFilters() {
        if (!this.blocked) {
            this.env.searchModel.clearFilters();
        }
    }
}

export const eqTableSetup = (Base) =>
    class extends Base {
        static template = "tp_equipment.ListView";
        static components = { ...Base.components, TpEquipmentTableTools, TpEquipmentQuickFilters, TpEquipmentMainHeader };
        setup() {
            super.setup();
            // EQUIP-SIMPLE-003: every list reload (popup closed, search changed, row menu action) refreshes the
            // header counts; the reload itself keeps the current search, so filters survive without F5.
            this.eqBus = new EventBus();
            if (this.eqMain) {
                const model = this.model;
                const load = model.load;
                model.load = async (...args) => {
                    const result = await load.apply(model, args);
                    this.eqBus.trigger("reloaded");
                    return result;
                };
            }
            useSetupAction({
                getGlobalState: () => ({
                    tpEqListState: {
                        key: this.eqPageKey,
                        limit: this.model.root.limit,
                        offset: this.model.root.offset,
                        orderBy: this.model.root.orderBy.map((order) => ({ ...order })),
                    },
                }),
            });
        }
        get eqPageKey() {
            return tablePageKey(this.props.resModel, this.env.config.actionId, this.env.config.viewId);
        }
        get eqMain() {
            return this.props.context?.tp_filter_profile === MAIN_PROFILE;
        }
        get eqShowAll() {
            return SHOW_ALL_PROFILES.includes(this.props.context?.tp_filter_profile);
        }
        get modelParams() {
            const params = super.modelParams;
            if (this.props.state?.modelState) {
                return params;
            }
            const saved = this.props.globalState?.tpEqListState;
            const allowed = this.eqShowAll ? [ALL_ROWS_LIMIT] : PAGE_SIZE_OPTIONS;
            if (
                saved?.key === this.eqPageKey &&
                allowed.includes(saved.limit) &&
                Number.isInteger(saved.offset) &&
                saved.offset >= 0 &&
                Array.isArray(saved.orderBy)
            ) {
                return {
                    ...params,
                    config: { ...params.config, limit: saved.limit, offset: saved.offset, orderBy: saved.orderBy },
                };
            }
            return { ...params, limit: this.eqShowAll ? ALL_ROWS_LIMIT : readPageSize(this.eqPageKey) };
        }
    };

export class TpEquipmentListController extends eqTableSetup(ListController) {}
registry.category("views").add("tp_equipment_table", { ...listView, Controller: TpEquipmentListController });
