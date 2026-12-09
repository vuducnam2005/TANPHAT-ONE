/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { openRequestDetail } from "../prefs";
import {
    TpAttCreateRequestDialog,
    TpAttDecisionDialog,
} from "./attendance_request_dialogs";

const TAB_TO_SLUG = {
    mine: "cua-toi",
    to_approve: "can-duyet",
    processed: "da-xu-ly",
};

const SLUG_TO_TAB = {
    "cua-toi": "mine",
    mine: "mine",
    "can-duyet": "to_approve",
    to_approve: "to_approve",
    "da-xu-ly": "processed",
    processed: "processed",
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
    ["early_leave", "Xin về sớm"],
    ["attendance_supplement", "Bổ sung chấm công"],
    ["attendance_correction", "Điều chỉnh công"],
    ["business_trip", "Công tác / Làm ngoài VP"],
    ["overtime_request", "Đăng ký tăng ca"],
    ["shift_swap", "Đổi ca / Làm bù"],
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
        this.busService = this.env.services?.bus_service || null;
        this.liveService = this.env.services?.tp_request_live || null;

        const actionMode = this.props?.action?.params?.mode || "auto";
        const urlInit = this._readUrlParams(actionMode);
        this.state = proxy({
            mode: urlInit.mode,
            companyMonitor: urlInit.companyMonitor,
            loading: true,
            data: null,
            serverError: null,
            attempt: 0,
            // In-context detail state
            selectedId: urlInit.selectedId,
            detailLoading: false,
            detail: null,
            detailError: null,
            detailAttempt: 0,
            // Draft vs Applied filters (DEC-044)
            draftHandler: urlInit.filters.handler_kind,
            draftStatus: urlInit.filters.status,
            draftDateFrom: urlInit.filters.date_from,
            draftDateTo: urlInit.filters.date_to,
            draftDepartment: urlInit.filters.department_id,
            draftRequester: urlInit.filters.requester_user_id,
            draftApprover: urlInit.filters.approver_user_id,
            draftSearch: urlInit.filters.search,
            applied: { ...urlInit.filters },
            page: urlInit.page,
            pageSize: urlInit.pageSize,
            mobileFiltersOpen: false,
        });
        this._reqToken = 0;
        this._detailToken = 0;
        this._busTimer = null;
        this._unsubBus = null;
        this._onPopState = () => this._handlePopState();

        onWillStart(() => this._initialLoad(actionMode));
        onMounted(() => {
            this._syncUrl(false);
            window.addEventListener("popstate", this._onPopState);
            const triggerSilentRefresh = () => {
                browser.clearTimeout(this._busTimer);
                this._busTimer = browser.setTimeout(() => {
                    this.load(true);
                    if (this.state.selectedId) {
                        this.loadDetail(this.state.selectedId, true);
                    }
                }, 200);
            };
            if (this.liveService) {
                this._unsubBus = this.liveService.onInvalidate(triggerSilentRefresh);
            } else if (this.busService && typeof this.busService.subscribe === "function") {
                try {
                    this._unsubBus = this.busService.subscribe("tp_request/updated", triggerSilentRefresh);
                    this.busService.start?.();
                } catch {
                    this._unsubBus = null;
                }
            }
        });
        onWillUnmount(() => {
            window.removeEventListener("popstate", this._onPopState);
            browser.clearTimeout(this._busTimer);
            if (typeof this._unsubBus === "function") {
                this._unsubBus();
            }
        });
    }

    _readUrlParams(fallbackMode = "auto") {
        let searchParams;
        try {
            searchParams = new URLSearchParams(window.location.search || "");
        } catch {
            searchParams = new URLSearchParams();
        }
        const cur = router.current || {};
        const getP = (key) => {
            const v = searchParams.get(key);
            if (v !== null && v !== undefined && v !== "") return v;
            const rv = cur[key];
            return rv !== null && rv !== undefined && rv !== false ? String(rv) : "";
        };
        const tabParam = getP("tab");
        let mode = SLUG_TO_TAB[tabParam] || (fallbackMode !== "auto" ? fallbackMode : "mine");
        const companyMonitor = getP("phamvi") === "congty";
        const donRaw = getP("don");
        const selectedId = /^\d+$/.test(donRaw) ? Number(donRaw) : 0;
        const pageRaw = Number(getP("trang") || 1);
        const sizeRaw = Number(getP("hienthi") || 20);
        return {
            mode,
            companyMonitor,
            selectedId,
            page: Number.isFinite(pageRaw) && pageRaw >= 1 ? pageRaw : 1,
            pageSize: [10, 20, 50, 100].includes(sizeRaw) ? sizeRaw : 20,
            filters: {
                handler_kind: getP("loai"),
                status: getP("tt") || "all",
                date_from: getP("tu"),
                date_to: getP("den"),
                department_id: getP("pb"),
                requester_user_id: getP("nv"),
                approver_user_id: getP("xl"),
                search: getP("q"),
            },
        };
    }

    _buildRouteState() {
        const slug = TAB_TO_SLUG[this.state.mode] || "cua-toi";
        const a = this.state.applied;
        return {
            tab: slug,
            phamvi: this.state.mode === "processed" && this.state.companyMonitor ? "congty" : undefined,
            loai: a.handler_kind || undefined,
            tt: a.status && a.status !== "all" ? a.status : undefined,
            tu: a.date_from || undefined,
            den: a.date_to || undefined,
            pb: a.department_id ? String(a.department_id) : undefined,
            nv: a.requester_user_id ? String(a.requester_user_id) : undefined,
            xl: a.approver_user_id ? String(a.approver_user_id) : undefined,
            q: a.search || undefined,
            trang: this.state.page > 1 ? this.state.page : undefined,
            hienthi: this.state.pageSize !== 20 ? this.state.pageSize : undefined,
            don: this.state.selectedId || undefined,
        };
    }

    _syncUrl(push = false) {
        try {
            const routeState = this._buildRouteState();
            if (this.props.updateActionState && !push) {
                this.props.updateActionState(routeState);
                return;
            }
            if (this.props.updateActionState && push) {
                // Register state with Odoo's actionService AND push a history entry for Back/Forward
                this.props.updateActionState(routeState);
            }
            router.pushState(routeState, { replace: !push });
        } catch {
            // Non-fatal in sandboxed contexts
        }
    }

    async _handlePopState() {
        if (!window.location.pathname.startsWith("/app/cham-cong/")) {
            return;
        }
        const parsed = this._readUrlParams("mine");
        this.state.mode = parsed.mode;
        this.state.companyMonitor = parsed.companyMonitor;
        this.state.applied = { ...parsed.filters };
        this.state.draftHandler = parsed.filters.handler_kind;
        this.state.draftStatus = parsed.filters.status;
        this.state.draftDateFrom = parsed.filters.date_from;
        this.state.draftDateTo = parsed.filters.date_to;
        this.state.draftDepartment = parsed.filters.department_id;
        this.state.draftRequester = parsed.filters.requester_user_id;
        this.state.draftApprover = parsed.filters.approver_user_id;
        this.state.draftSearch = parsed.filters.search;
        this.state.page = parsed.page;
        this.state.pageSize = parsed.pageSize;
        this.state.selectedId = parsed.selectedId;
        await this.load();
        if (this.state.selectedId) {
            await this.loadDetail(this.state.selectedId);
        } else {
            this.state.detail = null;
        }
    }

    async _initialLoad(actionMode) {
        await this.load();
        if (this.state.selectedId) {
            await this.loadDetail(this.state.selectedId);
        }
        this._syncUrl(false);
    }

    get effectiveMode() {
        if (this.state.mode === "processed" && this.state.companyMonitor && this.state.data?.can_company_monitor) {
            return "company";
        }
        return this.state.mode;
    }

    get counts() {
        const base = this.state.data?.counts || {
            to_approve: 0,
            mine_pending: 0,
            mine_returned: 0,
            badge_count: 0,
            can_see_to_approve: false,
            can_see_processed: false,
            is_system_admin: false,
        };
        if (this.liveService?.state?.loadedAttendance) {
            return {
                ...base,
                to_approve: Math.max(0, Number(this.liveService.state.attendance.to_approve || 0)),
                badge_count: Math.max(0, Number(this.liveService.state.attendance.badge_count || 0)),
                mine_pending: Math.max(0, Number(this.liveService.state.attendance.mine_pending || 0)),
                mine_returned: Math.max(0, Number(this.liveService.state.attendance.mine_returned || 0)),
            };
        }
        return base;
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

    formatFileSize(bytes) {
        const n = Number(bytes || 0);
        if (n >= 1024 * 1024) {
            return `${(n / (1024 * 1024)).toFixed(1)} MB`;
        }
        if (n >= 1024) {
            return `${Math.round(n / 1024)} KB`;
        }
        return `${n} B`;
    }

    statusTone(approvalState) {
        if (approvalState === "approved") return "approved";
        if (approvalState === "rejected") return "rejected";
        if (approvalState === "pending" || approvalState === "returned") return approvalState;
        return "neutral";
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

    setField(key, ev) {
        this.state[key] = ev.target.value;
    }

    toggleMobileFilters() {
        this.state.mobileFiltersOpen = !this.state.mobileFiltersOpen;
    }

    onSearchKeydown(ev) {
        if (ev.key === "Enter") {
            this.applyFilters();
        }
    }

    noop() {}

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
            // Fallback cleanly to "mine" if user loses access to to_approve / processed tab
            if (this.state.mode === "to_approve" && !data?.counts?.can_see_to_approve) {
                this.state.mode = "mine";
                this._syncUrl(false);
                return this.load(silent);
            }
            if (this.state.mode === "processed" && !data?.counts?.can_see_processed) {
                this.state.mode = "mine";
                this._syncUrl(false);
                return this.load(silent);
            }
        } catch (err) {
            if (token !== this._reqToken) return;
            this.state.serverError = saveError(err, { verb: "tải danh sách yêu cầu chấm công", write: false });
            this.state.attempt++;
        } finally {
            if (token === this._reqToken) {
                this.state.loading = false;
            }
        }
    }

    async loadDetail(reqId, silent = false) {
        const token = ++this._detailToken;
        if (!silent) {
            this.state.detailLoading = true;
        }
        this.state.detailError = null;
        try {
            const detail = await this.orm.call("tp.request", "tp_detail_data", [Number(reqId)]);
            if (token !== this._detailToken) return;
            this.state.detail = detail;
        } catch (err) {
            if (token !== this._detailToken) return;
            this.state.detail = null;
            this.state.detailError = saveError(err, { verb: "tải chi tiết yêu cầu chấm công", write: false });
            this.state.detailAttempt++;
        } finally {
            if (token === this._detailToken) {
                this.state.detailLoading = false;
            }
        }
    }

    switchPrimaryTab(tabKey) {
        if (this.state.mode === tabKey && !this.state.selectedId) {
            return;
        }
        this.state.mode = tabKey;
        if (tabKey !== "processed") {
            this.state.companyMonitor = false;
        }
        this.state.selectedId = 0;
        this.state.detail = null;
        this.state.page = 1;
        // Reset tab-scoped filters cleanly
        this.state.draftStatus = "all";
        this.state.applied.status = "all";
        if (tabKey === "mine") {
            this.state.draftDepartment = "";
            this.state.draftRequester = "";
            this.state.applied.department_id = "";
            this.state.applied.requester_user_id = "";
        }
        this._syncUrl(true);
        this.load();
    }

    setMineTab(tabKey) {
        this.state.draftStatus = tabKey;
        this.state.applied.status = tabKey;
        this.state.page = 1;
        this._syncUrl(true);
        this.load();
    }

    toggleCompanyMonitor(enabled) {
        this.state.companyMonitor = Boolean(enabled);
        this.state.page = 1;
        this._syncUrl(true);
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
        this._syncUrl(true);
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
        this._syncUrl(true);
        this.load();
    }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value) || 20;
        this.state.page = 1;
        this._syncUrl(true);
        this.load();
    }

    openCreateDialog(initialHandlerKind = "", initialDate = "", requestId = 0) {
        this.dialog.add(TpAttCreateRequestDialog, {
            initialHandlerKind,
            initialDate,
            requestId,
            onSaved: () => {
                this.liveService?.refreshAll?.({ event: "local_saved" }, { notify: false });
                this.load();
                if (this.state.selectedId) {
                    this.loadDetail(this.state.selectedId);
                }
            },
        });
    }

    openEditDialog(rec) {
        this.openCreateDialog(rec.handler_kind, "", rec.id);
    }

    openInContextDetail(recId) {
        this.state.selectedId = Number(recId);
        this._syncUrl(true);
        this.loadDetail(this.state.selectedId);
    }

    closeDetail() {
        this.state.selectedId = 0;
        this.state.detail = null;
        this.state.detailError = null;
        this._syncUrl(true);
        this.load(true);
    }

    openInRequestModule(recId) {
        openRequestDetail(this.action, recId);
    }

    openAttendanceDay(detail) {
        const isOwner = Boolean(detail?.permissions?.is_owner);
        const xmlId = isOwner ? "tp_hr_attendance.action_mine" : "tp_hr_attendance.action_board";
        this.action.doAction(xmlId);
    }

    openDecision(rec, mode) {
        const requireNote = Boolean(
            mode === "approve" && rec?.attendance?.period_locked
        );
        this.dialog.add(TpAttDecisionDialog, {
            record: rec,
            mode,
            requireNote,
            onDone: () => {
                this.liveService?.refreshAll?.({ event: "local_decided" }, { notify: false });
                this.load();
                if (this.state.selectedId) {
                    this.loadDetail(this.state.selectedId);
                }
            },
        });
    }
}

registry.category("actions").add("tp_request.att_requests", TpAttendanceRequests);
