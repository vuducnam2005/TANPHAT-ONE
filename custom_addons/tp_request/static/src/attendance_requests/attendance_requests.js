/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { openRequestDetail } from "../prefs";
import {
    TpAttDecisionDialog,
    TpLateArrivalDialog,
    TpLeaveRequestDialog,
} from "./attendance_request_dialogs";

const MODE_META = {
    mine: {
        title: "Đơn của tôi",
        subtitle: "Theo dõi toàn bộ đơn xin nghỉ phép, xin đi muộn và điều chỉnh công do bạn gửi.",
    },
    to_approve: {
        title: "Cần tôi duyệt",
        subtitle: "Các đơn chấm công thuộc phạm vi xử lý của bạn. Chỉ cần 1 người có quyền phê duyệt là đơn có hiệu lực.",
    },
    processed: {
        title: "Đã xử lý",
        subtitle: "Lịch sử các đơn chấm công bạn đã quyết định hoặc cùng nhận xử lý.",
    },
    company: {
        title: "Giám sát đơn toàn công ty",
        subtitle: "Toàn bộ đơn nghỉ phép, xin đi muộn và điều chỉnh công đã gửi trong công ty (Admin hệ thống).",
    },
};

const MINE_TABS = [
    ["all", "Tất cả"],
    ["pending", "Chờ duyệt"],
    ["approved", "Đã duyệt"],
    ["returned", "Cần bổ sung"],
    ["rejected", "Từ chối"],
    ["withdrawn_cancelled", "Đã thu hồi / hủy"],
    ["draft", "Bản nháp"],
];

const HANDLER_OPTIONS = [
    ["", "Tất cả loại đơn"],
    ["leave_request", "Xin nghỉ phép"],
    ["late_arrival", "Xin đi muộn"],
    ["attendance_correction", "Điều chỉnh công"],
];

const STATUS_OPTIONS = [
    ["all", "Tất cả trạng thái"],
    ["pending", "Chờ duyệt"],
    ["approved", "Đã duyệt"],
    ["returned", "Cần bổ sung"],
    ["rejected", "Từ chối"],
    ["withdrawn_cancelled", "Đã thu hồi / hủy"],
    ["draft", "Bản nháp"],
];

export class TpAttendanceRequests extends Component {
    static template = "tp_request.AttendanceRequests";
    static components = { InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.busService = useService("bus_service");
        const initialMode = this.props?.action?.params?.mode || "mine";
        this.state = proxy({
            mode: initialMode,
            companyMonitor: false,
            loading: true,
            data: null,
            serverError: null,
            attempt: 0,
            // Draft vs Applied filters (DEC-044)
            draftHandler: "",
            draftStatus: "all",
            draftDateFrom: "",
            draftDateTo: "",
            draftDepartment: "",
            draftRequester: "",
            draftApprover: "",
            draftSearch: "",
            applied: {
                handler_kind: "",
                status: "all",
                date_from: "",
                date_to: "",
                department_id: "",
                requester_user_id: "",
                approver_user_id: "",
                search: "",
            },
            page: 1,
            pageSize: 20,
            mobileFiltersOpen: false,
        });
        this._reqToken = 0;
        this._busTimer = null;
        this._unsubBus = null;

        onWillStart(() => this.load());
        onMounted(() => {
            try {
                this._unsubBus = this.busService.subscribe("tp_request/updated", () => {
                    browser.clearTimeout(this._busTimer);
                    this._busTimer = browser.setTimeout(() => this.load(true), 250);
                });
                this.busService.start();
            } catch {
                this._unsubBus = null;
            }
        });
        onWillUnmount(() => {
            browser.clearTimeout(this._busTimer);
            if (typeof this._unsubBus === "function") {
                this._unsubBus();
            }
        });
    }

    get effectiveMode() {
        if (this.state.mode === "processed" && this.state.companyMonitor && this.state.data?.can_company_monitor) {
            return "company";
        }
        return this.state.mode;
    }

    get meta() {
        return MODE_META[this.effectiveMode] || MODE_META.mine;
    }

    get mineTabs() {
        return MINE_TABS;
    }

    get handlerOptions() {
        return HANDLER_OPTIONS;
    }

    get statusOptions() {
        return STATUS_OPTIONS;
    }

    get statusCounts() {
        return this.state.data?.status_counts || {};
    }

    get filterOptions() {
        return this.state.data?.filter_options || { departments: [], employees: [], approvers: [] };
    }

    sameId(a, b) {
        return String(a ?? "") === String(b ?? "");
    }

    get activeChips() {
        const a = this.state.applied;
        const chips = [];
        if (a.handler_kind) {
            const lbl = HANDLER_OPTIONS.find((x) => x[0] === a.handler_kind)?.[1] || a.handler_kind;
            chips.push({ key: "handler_kind", title: "Loại đơn", label: lbl });
        }
        if (a.status && a.status !== "all" && this.effectiveMode !== "mine") {
            const lbl = STATUS_OPTIONS.find((x) => x[0] === a.status)?.[1] || a.status;
            chips.push({ key: "status", title: "Trạng thái", label: lbl });
        }
        if (a.date_from || a.date_to) {
            chips.push({ key: "dates", title: "Ngày", label: `${a.date_from || "…"} → ${a.date_to || "…"}` });
        }
        if (a.department_id) {
            const d = this.filterOptions.departments.find((x) => String(x.id) === String(a.department_id));
            chips.push({ key: "department_id", title: "Phòng ban", label: d?.name || `#${a.department_id}` });
        }
        if (a.requester_user_id) {
            const e = this.filterOptions.employees.find((x) => String(x.id) === String(a.requester_user_id));
            chips.push({ key: "requester_user_id", title: "Nhân viên", label: e?.name || `#${a.requester_user_id}` });
        }
        if (a.approver_user_id) {
            const u = this.filterOptions.approvers.find((x) => String(x.id) === String(a.approver_user_id));
            chips.push({ key: "approver_user_id", title: "Người xử lý", label: u?.name || `#${a.approver_user_id}` });
        }
        if (a.search) {
            chips.push({ key: "search", title: "Từ khóa", label: a.search });
        }
        return chips;
    }

    get hasAnyFilter() {
        const a = this.state.applied;
        return Boolean(
            a.handler_kind || (a.status && a.status !== "all") || a.date_from || a.date_to ||
            a.department_id || a.requester_user_id || a.approver_user_id || a.search ||
            this.state.draftHandler || (this.state.draftStatus && this.state.draftStatus !== "all") ||
            this.state.draftDateFrom || this.state.draftDateTo || this.state.draftDepartment ||
            this.state.draftRequester || this.state.draftApprover || this.state.draftSearch
        );
    }

    async load(silent = false) {
        const token = ++this._reqToken;
        if (!silent) {
            this.state.loading = true;
        }
        this.state.serverError = null;
        try {
            const a = this.state.applied;
            const data = await this.orm.call("tp.request", "tp_attendance_requests_data", [
                this.effectiveMode,
                {
                    handler_kind: a.handler_kind,
                    status: a.status,
                    date_from: a.date_from,
                    date_to: a.date_to,
                    department_id: a.department_id ? Number(a.department_id) : 0,
                    requester_user_id: a.requester_user_id ? Number(a.requester_user_id) : 0,
                    approver_user_id: a.approver_user_id ? Number(a.approver_user_id) : 0,
                    search: a.search,
                    page: this.state.page,
                    page_size: this.state.pageSize,
                },
            ]);
            if (token !== this._reqToken) return;
            this.state.data = data;
        } catch (err) {
            if (token !== this._reqToken) return;
            this.state.serverError = saveError(err, { verb: "tải danh sách đơn chấm công", write: false });
            this.state.attempt++;
        } finally {
            if (token === this._reqToken) {
                this.state.loading = false;
            }
        }
    }

    setMineTab(tabKey) {
        this.state.draftStatus = tabKey;
        this.state.applied.status = tabKey;
        this.state.page = 1;
        this.load();
    }

    toggleCompanyMonitor(enabled) {
        this.state.companyMonitor = Boolean(enabled);
        this.state.page = 1;
        this.load();
    }

    applyFilters() {
        this.state.applied = {
            handler_kind: this.state.draftHandler,
            status: this.state.draftStatus || "all",
            date_from: this.state.draftDateFrom,
            date_to: this.state.draftDateTo,
            department_id: this.state.draftDepartment,
            requester_user_id: this.state.draftRequester,
            approver_user_id: this.state.draftApprover,
            search: this.state.draftSearch.trim(),
        };
        this.state.page = 1;
        this.state.mobileFiltersOpen = false;
        this.load();
    }

    clearFilters() {
        this.state.draftHandler = "";
        this.state.draftStatus = "all";
        this.state.draftDateFrom = "";
        this.state.draftDateTo = "";
        this.state.draftDepartment = "";
        this.state.draftRequester = "";
        this.state.draftApprover = "";
        this.state.draftSearch = "";
        this.applyFilters();
    }

    removeChip(key) {
        if (key === "dates") {
            this.state.draftDateFrom = "";
            this.state.draftDateTo = "";
        } else if (key === "handler_kind") {
            this.state.draftHandler = "";
        } else if (key === "status") {
            this.state.draftStatus = "all";
        } else if (key === "department_id") {
            this.state.draftDepartment = "";
        } else if (key === "requester_user_id") {
            this.state.draftRequester = "";
        } else if (key === "approver_user_id") {
            this.state.draftApprover = "";
        } else if (key === "search") {
            this.state.draftSearch = "";
        }
        this.applyFilters();
    }

    setPage(p) {
        this.state.page = p;
        this.load();
    }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value) || 20;
        this.state.page = 1;
        this.load();
    }

    openLeaveDialog() {
        this.dialog.add(TpLeaveRequestDialog, {
            onSaved: () => this.load(),
        });
    }

    openLateDialog() {
        this.dialog.add(TpLateArrivalDialog, {
            onSaved: () => this.load(),
        });
    }

    openDetail(row) {
        openRequestDetail(this.action, row.id);
    }

    openDecision(row, kind) {
        this.dialog.add(TpAttDecisionDialog, {
            row,
            kind,
            onDone: () => this.load(),
        });
    }

    statusBadgeClass(state) {
        if (state === "approved") return "is-approved";
        if (state === "rejected") return "is-rejected";
        if (state === "pending") return "is-pending";
        if (state === "returned") return "is-returned";
        return "is-neutral";
    }

    handlerLabel(kind) {
        if (kind === "leave_request") return "Xin nghỉ phép";
        if (kind === "late_arrival") return "Xin đi muộn";
        if (kind === "attendance_correction") return "Điều chỉnh công";
        return kind || "Đơn chấm công";
    }
}

registry.category("actions").add("tp_request.att_requests", TpAttendanceRequests);
