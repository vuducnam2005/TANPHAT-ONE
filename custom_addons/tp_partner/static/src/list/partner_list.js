import { Component, onWillDestroy, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";
import { download } from "@web/core/network/download";
import { render } from "@web/owl2/utils";
import { useSetupAction } from "@web/search/action_hook";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";
import { TpTableFilterBar } from "@tp_web_home/search/table_filter_bar";
import {
    forgetColumns,
    PAGE_SIZE_OPTIONS,
    PT_COLUMN_PREFIXES,
    ptPrefs,
    readPageSize,
    savePrefs,
    tablePageKey,
    writePageSize,
} from "../prefs";

/** Page size 10/20/50/100, density, reset columns and Excel export of the applied filter. */
export class TpPartnerTableTools extends Component {
    static template = "tp_partner.TableTools";
    props = useProps();
    prefs = ptPrefs;
    pageSizes = PAGE_SIZE_OPTIONS;

    setup() {
        PT_COLUMN_PREFIXES.add(this.columnPrefix);
        this.alive = true;
        onWillDestroy(() => {
            this.alive = false;
        });
        this.state = proxy({ busy: false, canExport: false });
        useBus(this.env.searchModel, "update", () => render(this));
        user.hasGroup("base.group_allow_export").then((allowed) => {
            if (this.alive) {
                this.state.canExport = allowed;
            }
        });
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
    async changeSize(ev) {
        const limit = Number(ev.target.value);
        if (this.blocked || !PAGE_SIZE_OPTIONS.includes(limit)) {
            return;
        }
        this.state.busy = true;
        try {
            await this.controller.model.root.load({ limit, offset: 0 });
            writePageSize(this.controller.ptPageKey, limit);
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
    /** Visible columns of the current list, in order (hidden optional columns are not exported). */
    exportFields() {
        const active = this.controller.optionalActiveFields || {};
        const fields = this.controller.props.fields;
        return (this.controller.archInfo.columns || [])
            .filter((col) => col.type === "field" && !col.column_invisible && (!col.optional || active[col.name]))
            .map((col) => ({ name: col.name, label: col.label || fields[col.name]?.string || col.name, type: fields[col.name]?.type }));
    }
    async exportXlsx() {
        if (this.blocked || this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const root = this.controller.model.root;
            await download({
                url: "/web/export/xlsx",
                data: {
                    data: JSON.stringify({
                        model: this.controller.props.resModel,
                        fields: this.exportFields(),
                        ids: false,
                        domain: root.domain,
                        groupby: [],
                        context: this.controller.props.context,
                        import_compat: false,
                    }),
                },
            });
        } finally {
            this.state.busy = false;
        }
    }
}

/** DEC-044 filter bar (shared TP component) with the native advanced search as fallback. */
export class TpPartnerQuickFilters extends Component {
    static template = "tp_partner.QuickFilters";
    static components = { TpTableFilterBar };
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
        return this.env.searchModel
            .getSearchItems((item) => item.type === "filter" && !item.custom && item.name?.startsWith("q_"))
            .slice(0, 6);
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

/** Role count chips above the directory: real counts inside the action scope, click toggles the role filter. */
export class TpPartnerRoleHeader extends Component {
    static template = "tp_partner.RoleHeader";
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.alive = true;
        this.seq = 0;
        onWillDestroy(() => {
            this.alive = false;
        });
        this.state = proxy({ roles: null, failed: false });
        useBus(this.env.searchModel, "update", () => render(this));
        this.load();
    }
    async load() {
        const seq = ++this.seq;
        try {
            const roles = await this.orm.call("res.partner", "get_tp_partner_role_counts", [this.props.controller.props.domain || []]);
            if (this.alive && seq === this.seq) {
                this.state.roles = roles;
                this.state.failed = false;
            }
        } catch {
            if (this.alive && seq === this.seq) {
                this.state.failed = true;
            }
        }
    }
    filterItem(role) {
        return this.env.searchModel.getSearchItems((item) => item.type === "filter" && item.name === `role_${role.code}`)[0];
    }
    isActive(role) {
        return Boolean(this.filterItem(role)?.isActive);
    }
    toggle(role) {
        const item = this.filterItem(role);
        if (item && !this.props.controller.editedRecord) {
            this.env.searchModel.toggleSearchItem(item.id);
        }
    }
}

export class TpPartnerListController extends ListController {
    static template = "tp_partner.ListView";
    static components = { ...ListController.components, TpPartnerTableTools, TpPartnerQuickFilters, TpPartnerRoleHeader };

    setup() {
        super.setup();
        useSetupAction({
            getGlobalState: () => ({
                tpPartnerListState: {
                    key: this.ptPageKey,
                    limit: this.model.root.limit,
                    offset: this.model.root.offset,
                    orderBy: this.model.root.orderBy.map((order) => ({ ...order })),
                },
            }),
        });
    }
    get ptPageKey() {
        return tablePageKey(this.props.resModel, this.env.config.actionId, this.env.config.viewId);
    }
    get ptDirectory() {
        return this.props.context?.tp_filter_profile === "partner_directory";
    }
    get modelParams() {
        const params = super.modelParams;
        if (this.props.state?.modelState) {
            return params;
        }
        const saved = this.props.globalState?.tpPartnerListState;
        if (
            saved?.key === this.ptPageKey &&
            PAGE_SIZE_OPTIONS.includes(saved.limit) &&
            Number.isInteger(saved.offset) &&
            saved.offset >= 0 &&
            Array.isArray(saved.orderBy)
        ) {
            return { ...params, config: { ...params.config, limit: saved.limit, offset: saved.offset, orderBy: saved.orderBy } };
        }
        return { ...params, limit: readPageSize(this.ptPageKey) };
    }
}

registry.category("views").add("tp_partner_list", { ...listView, Controller: TpPartnerListController });
