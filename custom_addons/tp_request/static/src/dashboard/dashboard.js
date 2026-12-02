/** @odoo-module **/
import { Component, onWillStart, proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { baseChartOptions, useRequestChart } from "../charts";
import { TpRequestCreateModal } from "../create/create_modal";
import {
    APPROVAL_BADGE,
    EXEC_BADGE,
    MODE_TO_ACTION,
    PRIORITY_BADGE,
    openRequestDetail,
    splitDateTime,
    writeListState,
} from "../prefs";

export class TpRequestDashboard extends Component {
    static template = "tp_request.Dashboard";
    static components = { TpRequestCreateModal, InlineErrors };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.APPROVAL_BADGE = APPROVAL_BADGE;
        this.EXEC_BADGE = EXEC_BADGE;
        this.PRIORITY_BADGE = PRIORITY_BADGE;
        this.splitDt = splitDateTime;

        this.state = proxy({
            loading: true,
            loadError: null,
            data: null,
            showCreate: false,
            modalDirty: false,
            filterCategory: "",
            filterTypeId: "",
            dateFrom: "",
            dateTo: "",
            granularity: "day",
            breakdownMode: "type", // 'type' | 'category' | 'department'
        });

        this.timelineChart = useRequestChart(() => this.buildTimelineChartSpec());
        this.breakdownChart = useRequestChart(() => this.buildBreakdownChartSpec());

        useBus(this.env.bus, "TP_REQUEST:LIVE_UPDATED", () => this.load(true));
        onWillStart(() => this.load());
    }

    async load(silent = false) {
        const seq = (this.loadSeq = (this.loadSeq || 0) + 1);
        if (!silent) {
            this.state.loading = true;
            this.state.loadError = null;
        }
        try {
            const params = { granularity: this.state.granularity };
            if (this.state.filterCategory) params.category = this.state.filterCategory;
            if (this.state.filterTypeId) params.type_id = Number(this.state.filterTypeId);
            if (this.state.dateFrom) params.submitted_from = this.state.dateFrom;
            if (this.state.dateTo) params.submitted_to = this.state.dateTo;
            const res = await (silent ? this.orm.silent : this.orm).call(
                "tp.request",
                "tp_dashboard_data",
                [params]
            );
            if (seq === this.loadSeq) {
                this.state.data = res;
                this.state.loadError = null;
            }
        } catch (err) {
            if (!silent && seq === this.loadSeq) {
                this.state.loadError = saveError(err, { verb: "tải tổng quan Yêu cầu phê duyệt", write: false });
            }
        } finally {
            if (seq === this.loadSeq) {
                this.state.loading = false;
            }
        }
    }

    get counts() {
        return (
            this.state.data?.counts || {
                to_approve: 0,
                mine_pending: 0,
                mine_returned: 0,
                to_execute: 0,
                overdue: 0,
            }
        );
    }

    get filteredTypeOptions() {
        const all = this.state.data?.type_options || [];
        if (!this.state.filterCategory) return all;
        return all.filter((t) => t.category === this.state.filterCategory);
    }

    buildTimelineChartSpec() {
        const buckets = this.state.data?.timeline_chart?.buckets || [];
        if (!buckets.length) return null;
        return {
            type: "bar",
            data: {
                labels: buckets.map((b) => b.label),
                datasets: [
                    {
                        label: "Đã duyệt",
                        data: buckets.map((b) => b.approved),
                        backgroundColor: "#059669",
                        borderRadius: 4,
                        maxBarThickness: 36,
                    },
                    {
                        label: "Chờ duyệt",
                        data: buckets.map((b) => b.pending),
                        backgroundColor: "#2563EB",
                        borderRadius: 4,
                        maxBarThickness: 36,
                    },
                    {
                        label: "Trả lại",
                        data: buckets.map((b) => b.returned),
                        backgroundColor: "#D97706",
                        borderRadius: 4,
                        maxBarThickness: 36,
                    },
                    {
                        label: "Từ chối",
                        data: buckets.map((b) => b.rejected),
                        backgroundColor: "#DC2626",
                        borderRadius: 4,
                        maxBarThickness: 36,
                    },
                ],
            },
            options: baseChartOptions({
                scales: {
                    x: {
                        stacked: true,
                        ticks: { color: "#334155", font: { size: 12 } },
                        grid: { display: false },
                    },
                    y: {
                        stacked: true,
                        beginAtZero: true,
                        ticks: { precision: 0, color: "#475569", font: { size: 12 } },
                        grid: { color: "#e2e8f0" },
                    },
                },
                plugins: {
                    legend: {
                        display: true,
                        position: "bottom",
                        labels: { boxWidth: 12, padding: 14, color: "#1e293b", font: { size: 12, weight: "600" } },
                    },
                    tooltip: {
                        mode: "index",
                        intersect: false,
                        callbacks: {
                            footer: (items) => {
                                const sum = items.reduce((acc, it) => acc + (it.parsed?.y || 0), 0);
                                return `Tổng đã gửi: ${sum} hồ sơ`;
                            },
                        },
                    },
                },
            }),
        };
    }

    buildBreakdownChartSpec() {
        const d = this.state.data;
        if (!d) return null;
        let items = [];
        let clickHandler = null;
        if (this.state.breakdownMode === "department" && (d.dept_chart || []).length >= 2) {
            items = d.dept_chart;
            clickHandler = (item) => this.openFilteredList("watching", { department_id: String(item.department_id) });
        } else if (this.state.breakdownMode === "category" && (d.category_chart || []).length) {
            items = d.category_chart;
            clickHandler = (item) => this.openFilteredList("mine", { category: item.key });
        } else {
            items = (d.type_chart || []).slice(0, 8);
            clickHandler = (item) => this.openFilteredList("mine", { type_id: String(item.type_id) });
        }
        if (!items.length) return null;

        return {
            type: "bar",
            data: {
                labels: items.map((i) => i.label),
                datasets: [
                    {
                        label: "Số hồ sơ",
                        data: items.map((i) => i.count),
                        backgroundColor: items.map((i) => i.color || "#0D9488"),
                        borderRadius: 6,
                        maxBarThickness: 24,
                    },
                ],
            },
            options: baseChartOptions({
                indexAxis: "y",
                onClick: (_ev, elements) => {
                    if (elements?.length && clickHandler) {
                        const item = items[elements[0].index];
                        if (item) clickHandler(item);
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        ticks: { precision: 0, color: "#475569", font: { size: 12 } },
                        grid: { color: "#e2e8f0" },
                    },
                    y: {
                        ticks: { color: "#1e293b", font: { size: 12, weight: "600" } },
                        grid: { display: false },
                    },
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${ctx.parsed.x} hồ sơ`,
                        },
                    },
                },
            }),
        };
    }

    setGranularity(g) {
        if (this.state.granularity !== g) {
            this.state.granularity = g;
            this.load();
        }
    }

    setBreakdownMode(m) {
        this.state.breakdownMode = m;
    }

    openFilteredList(mode, filters = {}) {
        writeListState(mode, {
            tab: filters.tab || "all",
            search: "",
            category: filters.category || this.state.filterCategory || "",
            type_id: filters.type_id || this.state.filterTypeId || "",
            department_id: filters.department_id || "",
            requester_user_id: "",
            priority: "",
            approval_state: filters.approval_state || "",
            submitted_from: this.state.dateFrom || "",
            submitted_to: this.state.dateTo || "",
            overdue_only: Boolean(filters.overdue_only),
            page: 1,
            page_size: 100,
            scrollTop: 0,
        });
        this.action.doAction(MODE_TO_ACTION[mode] || "tp_request.action_mine");
    }

    openDetail(row) {
        openRequestDetail(this.action, row.id, "overview");
    }

    openCreate() {
        this.state.showCreate = true;
    }

    onCreated(res) {
        this.state.showCreate = false;
        this.state.modalDirty = false;
        if (res?.id) {
            openRequestDetail(this.action, res.id, "overview");
        } else {
            this.load();
        }
    }

    onFilterChange(field, ev) {
        this.state[field] = ev.target.value;
        if (field === "filterCategory") {
            this.state.filterTypeId = "";
        }
        if (this.state.dateFrom && this.state.dateTo && this.state.dateFrom > this.state.dateTo) {
            this.state.loadError = {
                kind: "validation",
                title: "Khoảng thời gian chưa hợp lệ",
                message: "Ngày bắt đầu không được lớn hơn ngày kết thúc.",
            };
            return;
        }
        this.load();
    }

    clearDateFilter() {
        this.state.filterCategory = "";
        this.state.filterTypeId = "";
        this.state.dateFrom = "";
        this.state.dateTo = "";
        this.load();
    }
}

registry.category("actions").add("tp_request.dashboard", TpRequestDashboard);
