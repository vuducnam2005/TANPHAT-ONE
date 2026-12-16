import { Component, onMounted, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

const RECON_CATEGORIES = [
    { key: "all", label: "Tất cả" },
    { key: "import_pending", label: "Dòng nhập chờ bổ sung" },
    { key: "custody_conflict", label: "Mâu thuẫn người giữ / nơi giữ" },
    { key: "unverified", label: "Chưa xác minh thực tế" },
    { key: "serial_issue", label: "Serial thiếu / nghi trùng" },
];

/**
 * Mục 5 — Kiểm kê và báo cáo (EQUIP-REDESIGN-001).
 * 3 internal sections: Đợt kiểm kê | Báo cáo (6 mẫu) | Đối chiếu dữ liệu.
 */
export class TpEquipmentInventoryReportsHub extends Component {
    static template = "tp_equipment.InventoryReportsHub";
    static components = { InlineErrors };
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.alive = true;
        this.loadSeq = 0;
        this.reportSeq = 0;
        this.searchTimer = null;

        this.reconCategories = RECON_CATEGORIES;

        const initialTab = this.props.action?.context?.tp_eq_initial_tab || "sessions";
        this.state = proxy({
            tab: ["sessions", "reports", "reconciliation"].includes(initialTab) ? initialTab : "sessions",
            loading: true,
            reportLoading: false,
            exporting: false,
            error: null,
            attempt: 0,
            data: null,
            selectedReport: "by_department",
            reportData: null,
            reportFilters: {
                department_id: "",
                category_id: "",
                location_id: "",
                date_from: "",
                date_to: "",
            },
            reconCategory: "all",
            reconQuery: "",
        });

        const busService = this.env.services?.bus_service;
        let unsub = null;
        onWillStart(() => this.load());
        onMounted(() => {
            if (busService) {
                unsub = busService.subscribe("tp_equipment/updated", () => {
                    if (this.alive && !document.hidden) {
                        this.load(true);
                    }
                });
                busService.start?.();
            }
        });
        onWillDestroy(() => {
            this.alive = false;
            if (this.searchTimer) clearTimeout(this.searchTimer);
            if (typeof unsub === "function") unsub();
        });
    }

    async load(silent = false) {
        if (!this.alive) return;
        const seq = ++this.loadSeq;
        if (!silent) this.state.loading = true;
        this.state.error = null;
        try {
            const data = await this.orm.call("tp.equipment.dashboard", "get_inventory_hub", [{
                tab: this.state.tab,
                recon_category: this.state.reconCategory,
                recon_query: this.state.reconQuery,
            }]);
            if (!this.alive || seq !== this.loadSeq) return;
            this.state.data = data;
            if (this.state.tab === "reports") {
                await this.loadReport(true);
            }
        } catch (err) {
            if (!this.alive || seq !== this.loadSeq) return;
            this.state.attempt += 1;
            this.state.error = saveError(err, { verb: "tải dữ liệu kiểm kê và báo cáo", write: false });
        } finally {
            if (this.alive && seq === this.loadSeq) {
                this.state.loading = false;
            }
        }
    }

    async loadReport(silent = false) {
        if (!this.alive) return;
        const seq = ++this.reportSeq;
        if (!silent) this.state.reportLoading = true;
        this.state.error = null;
        try {
            const res = await this.orm.call("tp.equipment.dashboard", "get_report_data", [
                this.state.selectedReport,
                this.state.reportFilters,
            ]);
            if (!this.alive || seq !== this.reportSeq) return;
            this.state.reportData = res;
        } catch (err) {
            if (!this.alive || seq !== this.reportSeq) return;
            this.state.attempt += 1;
            this.state.error = saveError(err, { verb: "tải dữ liệu báo cáo", write: false });
        } finally {
            if (this.alive && seq === this.reportSeq) {
                this.state.reportLoading = false;
            }
        }
    }

    async loadReconciliation() {
        if (!this.alive) return;
        const seq = ++this.loadSeq;
        this.state.error = null;
        try {
            const rec = await this.orm.call("tp.equipment.dashboard", "get_reconciliation_data", [{
                category: this.state.reconCategory,
                query: this.state.reconQuery,
            }]);
            if (!this.alive || seq !== this.loadSeq) return;
            if (this.state.data) {
                this.state.data = { ...this.state.data, reconciliation: rec };
            }
        } catch (err) {
            if (!this.alive || seq !== this.loadSeq) return;
            this.state.attempt += 1;
            this.state.error = saveError(err, { verb: "tải danh sách đối chiếu dữ liệu", write: false });
        }
    }

    setTab(tab) {
        if (this.state.tab === tab) return;
        this.state.tab = tab;
        this.state.error = null;
        if (tab === "reports" && !this.state.reportData) {
            this.loadReport();
        } else if (tab === "reconciliation") {
            this.loadReconciliation();
        }
    }

    selectReport(key) {
        if (this.state.selectedReport === key && this.state.reportData) return;
        this.state.selectedReport = key;
        this.loadReport();
    }

    onReportFilterChange(key, ev) {
        this.state.reportFilters[key] = ev.target.value;
        this.loadReport();
    }

    get hasReportFilters() {
        const f = this.state.reportFilters;
        return Boolean(f.department_id || f.category_id || f.location_id || f.date_from || f.date_to);
    }

    clearReportFilters() {
        Object.assign(this.state.reportFilters, {
            department_id: "",
            category_id: "",
            location_id: "",
            date_from: "",
            date_to: "",
        });
        this.loadReport();
    }

    get reportUsesDates() {
        return ["handover_history", "repairs_warranty", "inventory_discrepancies"].includes(this.state.selectedReport);
    }

    async exportReport() {
        if (this.state.exporting) return;
        this.state.exporting = true;
        try {
            await download({
                url: "/tp_equipment/report.xlsx",
                data: {
                    report_key: this.state.selectedReport,
                    filters: JSON.stringify(this.state.reportFilters),
                },
            });
        } finally {
            if (this.alive) this.state.exporting = false;
        }
    }

    setReconCategory(cat) {
        if (this.state.reconCategory === cat) return;
        this.state.reconCategory = cat;
        this.loadReconciliation();
    }

    onReconQueryInput(ev) {
        this.state.reconQuery = ev.target.value;
        if (this.searchTimer) clearTimeout(this.searchTimer);
        this.searchTimer = setTimeout(() => this.loadReconciliation(), 220);
    }

    clearReconFilters() {
        this.state.reconCategory = "all";
        this.state.reconQuery = "";
        this.loadReconciliation();
    }

    get hasReconFilters() {
        return Boolean(this.state.reconCategory !== "all" || this.state.reconQuery.trim());
    }

    openNewInventory() {
        this.action.doAction("tp_equipment.action_inventories", { viewType: "form" });
    }

    openSession(row) {
        this.action.doAction("tp_equipment.action_inventories", {
            props: { resId: row.id },
            viewType: "form",
        });
    }

    openImport() {
        this.action.doAction("tp_equipment.action_import");
    }

    openReconRecord(item) {
        if (item.res_model === "tp.equipment.import.line") {
            this.action.doAction("tp_equipment.action_import_pending", {
                props: { resId: item.res_id },
                viewType: "form",
            });
            return;
        }
        this.action.doAction("tp_equipment.action_equipment_all_records", {
            props: { resId: item.res_id },
            viewType: "form",
        });
    }

    sessionTone(state) {
        return { draft: "muted", counting: "info", closed: "success", cancel: "danger" }[state] || "muted";
    }

    severityTone(sev) {
        return { high: "danger", medium: "warning", low: "muted" }[sev] || "muted";
    }

    severityLabel(sev) {
        return { high: "Ưu tiên cao", medium: "Cần rà soát", low: "Bổ sung dần" }[sev] || sev;
    }
}

registry.category("actions").add("tp_equipment.inventory_reports_hub", TpEquipmentInventoryReportsHub, { force: true });
