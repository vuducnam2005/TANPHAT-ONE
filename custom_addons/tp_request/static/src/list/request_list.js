/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, proxy, signal, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { TpRequestCreateModal } from "../create/create_modal";
import {
    APPROVAL_BADGE,
    EXEC_BADGE,
    PRIORITY_BADGE,
    buildProcessorView,
    openRequestDetail,
    readColumnPrefs,
    readListState,
    splitDateTime,
    writeColumnPrefs,
    writeListState,
} from "../prefs";

const MODE_META = {
    mine: {
        title: "Yêu cầu của tôi",
        subtitle: "Theo dõi các bản nháp, hồ sơ đang chờ duyệt, bị trả lại và kết quả thực hiện của bạn.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "draft", label: "Nháp" },
            { key: "pending", label: "Chờ duyệt" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "exec_done", label: "Đã hoàn thành thực hiện" },
            { key: "rejected", label: "Từ chối" },
            { key: "withdrawn", label: "Đã thu hồi" },
            { key: "archived", label: "Lưu trữ" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    to_approve: {
        title: "Cần tôi duyệt",
        subtitle: "Hàng đợi hồ sơ đang đến lượt bạn phê duyệt; hỗ trợ lọc nhanh và kiểm soát quá hạn.",
        tabs: [
            { key: "all", label: "Đến lượt tôi duyệt" },
            { key: "delegated", label: "Được ủy quyền xử lý" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    to_execute: {
        title: "Cần thực hiện",
        subtitle: "Các đề nghị đã được phê duyệt hoàn tất và giao cho bạn/bộ phận bạn triển khai.",
        tabs: [
            { key: "all", label: "Tất cả cần làm" },
            { key: "exec_pending", label: "Chờ nhận việc" },
            { key: "exec_in_progress", label: "Đang thực hiện" },
            { key: "exec_done", label: "Hoàn thành" },
            { key: "exec_cancelled", label: "Không thể thực hiện" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    watching: {
        title: "Theo dõi",
        subtitle: "Hồ sơ bạn theo dõi hoặc đã từng tham gia phê duyệt / thực hiện.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "watching_only", label: "Đang theo dõi" },
            { key: "participated", label: "Đã tham gia" },
            { key: "wait_manager", label: "Chờ trưởng phòng" },
            { key: "wait_admin", label: "Chờ admin" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "rejected", label: "Từ chối" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    handled: {
        title: "Tôi đã xử lý",
        subtitle: "Hồ sơ bạn đã phê duyệt, trả lại, từ chối hoặc chuyển lên admin; theo dõi kết quả sau khi chuyển.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "wait_manager", label: "Chờ trưởng phòng" },
            { key: "wait_admin", label: "Chờ admin" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "rejected", label: "Từ chối" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    monitor: {
        title: "Giám sát toàn hệ thống",
        subtitle: "Admin hệ thống tự động nhận mọi yêu cầu đã gửi; đây là giám sát, không phải việc phải duyệt thêm.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "wait_manager", label: "Chờ trưởng phòng" },
            { key: "wait_admin", label: "Chờ admin" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "rejected", label: "Từ chối" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    intervene: {
        title: "Cần can thiệp",
        subtitle: "Hồ sơ đang chờ nhưng mất người xử lý hợp lệ, theo tuyến cũ cần xác nhận hoặc đã quá hạn.",
        tabs: [{ key: "all", label: "Tất cả" }],
    },
    submitted_scope: {
        title: "Hồ sơ theo phạm vi thống kê",
        subtitle: "Hồ sơ đã gửi đúng bộ lọc kỳ, nhóm, loại và trạng thái bạn chọn trên Tổng quan.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "pending", label: "Chờ duyệt" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "rejected", label: "Từ chối" },
            { key: "withdrawn", label: "Đã thu hồi" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    my_overdue: {
        title: "Hồ sơ quá hạn của tôi",
        subtitle: "Tất cả hồ sơ quá hạn bạn đã gửi, đang chờ bạn phê duyệt hoặc được giao thực hiện.",
        tabs: [
            { key: "all", label: "Tất cả quá hạn" },
            { key: "pending", label: "Chờ duyệt" },
            { key: "approved", label: "Chờ thực hiện" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    my_work: {
        title: "Công việc cần xử lý",
        subtitle: "Tổng hợp hồ sơ đến lượt bạn duyệt, việc được giao thực hiện và đề nghị cần bổ sung.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "pending", label: "Chờ duyệt" },
            { key: "approved", label: "Chờ thực hiện" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "overdue", label: "Quá hạn" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
    admin_all: {
        title: "Toàn bộ hồ sơ công ty",
        subtitle: "Theo dõi tập trung toàn bộ đề nghị đã gửi trong phạm vi công ty được phép.",
        tabs: [
            { key: "all", label: "Tất cả" },
            { key: "pending", label: "Chờ duyệt" },
            { key: "returned", label: "Cần bổ sung" },
            { key: "approved", label: "Đã duyệt" },
            { key: "rejected", label: "Từ chối" },
            { key: "invalidated", label: "Đã vô hiệu lực" },
            { key: "overdue", label: "Quá hạn" },
            { key: "archived", label: "Lưu trữ" },
            { key: "bookmarked", label: "★ Đã đánh dấu" },
        ],
    },
};

const SCOPES = {
    to_approve: [
        { mode: "to_approve", label: "Chờ tôi duyệt" },
        { mode: "handled", label: "Tôi đã xử lý" },
    ],
    watching: [
        { mode: "watching", label: "Tôi đang theo dõi" },
        { mode: "monitor", label: "Giám sát toàn hệ thống", systemAdmin: true },
        { mode: "intervene", label: "Cần can thiệp", systemAdmin: true },
    ],
};

function scopeKey(baseMode) {
    return `tp_request.scope.${baseMode}`;
}

function readScope(baseMode) {
    try {
        return browser.sessionStorage?.getItem(scopeKey(baseMode)) || baseMode;
    } catch {
        return baseMode;
    }
}

function writeScope(baseMode, mode) {
    try {
        browser.sessionStorage?.setItem(scopeKey(baseMode), mode);
    } catch {
        // ignore
    }
}

const BLANK_FILTERS = {
    search: "",
    role: "",
    category: "",
    type_id: "",
    department_id: "",
    requester_user_id: "",
    approver_user_id: "",
    route_stage: "",
    priority: "",
    approval_state: "",
    exclude_type_ids: null,
    exclude_categories: null,
    exclude_department_ids: null,
    unassigned_department: false,
    include_unassigned_department: false,
    submitted_from: "",
    submitted_to: "",
    due_from: "",
    due_to: "",
    completed_from: "",
    completed_to: "",
    overdue_only: false,
};

const DIRECT_FILTERS_BY_MODE = {
    mine: ["category", "type_id", "priority"],
    to_approve: ["type_id", "department_id", "requester_user_id"],
    to_execute: ["type_id", "department_id", "requester_user_id"],
};
const DEFAULT_DIRECT_FILTERS = ["role", "type_id", "department_id", "requester_user_id"];

const ROLE_OPTIONS = [
    { value: "receiving", label: "Gửi đến tôi" },
    { value: "sending", label: "Tôi gửi đi" },
    { value: "following", label: "Đang theo dõi" },
];

const OPTIONAL_COLUMNS = [
    { key: "submitted_at", label: "Ngày gửi" },
    { key: "completed_at", label: "Hoàn thành" },
    { key: "priority", label: "Ưu tiên" },
];

const SORT_OPTIONS = [
    { value: "", label: "Mặc định" },
    { value: "due_at:asc", label: "Hạn xử lý (gần nhất)" },
    { value: "due_at:desc", label: "Hạn xử lý (xa nhất)" },
    { value: "submitted_at:desc", label: "Ngày gửi (mới nhất)" },
    { value: "submitted_at:asc", label: "Ngày gửi (cũ nhất)" },
    { value: "completed_at:desc", label: "Hoàn thành (mới nhất)" },
    { value: "code:asc", label: "Mã phiếu (A → Z)" },
    { value: "code:desc", label: "Mã phiếu (Z → A)" },
    { value: "priority:desc", label: "Ưu tiên (cao trước)" },
];

export class TpRequestList extends Component {
    static template = "tp_request.List";
    static components = { TpRequestCreateModal, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.APPROVAL_BADGE = APPROVAL_BADGE;
        this.EXEC_BADGE = EXEC_BADGE;
        this.PRIORITY_BADGE = PRIORITY_BADGE;
        this.OPTIONAL_COLUMNS = OPTIONAL_COLUMNS;
        this.SORT_OPTIONS = SORT_OPTIONS;
        this.scrollRef = signal.ref();

        const contextMode = !this.props.embedded ? this.props.action?.context?.tp_mode : "";
        const baseMode = this.props.mode || this.props.action?.params?.mode || "mine";
        this.baseMode = baseMode;
        const scoped = contextMode && MODE_META[contextMode]
            ? contextMode
            : (SCOPES[baseMode] && !this.props.embedded ? readScope(baseMode) : baseMode);
        const mode = contextMode && MODE_META[contextMode]
            ? contextMode
            : ((SCOPES[baseMode] || []).some((sc) => sc.mode === scoped) ? scoped : baseMode);
        const saved = readListState(mode) || {};
        if (!saved.submitted_from && saved.date_from) saved.submitted_from = saved.date_from;
        if (!saved.submitted_to && saved.date_to) saved.submitted_to = saved.date_to;

        this._mql = typeof window !== "undefined" && window.matchMedia
            ? window.matchMedia("(max-width: 680px)")
            : null;
        this._popoverTriggerEl = null;
        this._colsTriggerEl = null;
        this._mobileFilterTriggerEl = null;

        this.state = proxy({
            mode,
            isSystemAdmin: false,
            isMobile: Boolean(this._mql?.matches),
            loading: true,
            loadError: null,
            data: null,
            showCreate: false,
            showAdvancedFilters: Boolean(saved.showAdvancedFilters),
            showMobileFilters: false,
            showColumnsMenu: false,
            cols: readColumnPrefs(mode),
            popover: null,
            expandedRowIds: {},
            tab: saved.tab || "all",
            draft: this.filtersFrom(saved),
            applied: this.filtersFrom(saved),
            sortBy: saved.sortBy || "",
            sortDir: saved.sortDir || "desc",
            page: saved.page || 1,
            pageSize: saved.page_size || 100,
            savedScrollTop: saved.scrollTop || 0,
        });

        this.reqSeq = 0;
        useBus(this.env.bus, "TP_REQUEST:LIVE_UPDATED", () => this.load(true));
        onWillStart(() => this.load());

        this._onMediaChange = (ev) => {
            this.state.isMobile = Boolean(ev.matches);
            this.state.popover = null;
            this.state.showColumnsMenu = false;
            if (!this.state.isMobile) {
                this.state.showMobileFilters = false;
            }
        };
        this._onGlobalKeydown = (ev) => {
            if (ev.key !== "Escape") return;
            if (this.state.popover) {
                ev.preventDefault();
                this.closeApproverPopover();
            } else if (this.state.showColumnsMenu) {
                ev.preventDefault();
                this.closeColumnsMenu();
            } else if (this.state.showMobileFilters) {
                ev.preventDefault();
                this.closeMobileFilters();
            }
        };
        this._onDocClick = (ev) => {
            if (this.state.showColumnsMenu && !ev.target?.closest?.(".tp_req_cols_wrap")) {
                this.state.showColumnsMenu = false;
            }
        };

        onMounted(() => {
            if (this.state.savedScrollTop && this.scrollRef()) {
                this.scrollRef().scrollTop = this.state.savedScrollTop;
            }
            if (this._mql) {
                if (this._mql.addEventListener) {
                    this._mql.addEventListener("change", this._onMediaChange);
                } else if (this._mql.addListener) {
                    this._mql.addListener(this._onMediaChange);
                }
            }
            window.addEventListener("keydown", this._onGlobalKeydown);
            document.addEventListener("click", this._onDocClick);
        });
        onWillUnmount(() => {
            if (this._mql) {
                if (this._mql.removeEventListener) {
                    this._mql.removeEventListener("change", this._onMediaChange);
                } else if (this._mql.removeListener) {
                    this._mql.removeListener(this._onMediaChange);
                }
            }
            window.removeEventListener("keydown", this._onGlobalKeydown);
            document.removeEventListener("click", this._onDocClick);
        });
    }

    filtersFrom(saved) {
        const out = { ...BLANK_FILTERS };
        for (const key of Object.keys(BLANK_FILTERS)) {
            if (key === "overdue_only" || key === "unassigned_department" || key === "include_unassigned_department") {
                out[key] = Boolean(saved?.[key]);
            } else if (Array.isArray(saved?.[key])) {
                out[key] = [...saved[key]];
            } else if (saved?.[key]) {
                out[key] = saved[key];
            }
        }
        return out;
    }

    get scopes() {
        if (this.isEmbedded || ["submitted_scope", "my_overdue", "my_work"].includes(this.state.mode)) {
            return [];
        }
        const list = SCOPES[this.baseMode] || [];
        const isSystemAdmin = Boolean(this.state.data?.is_system_admin || this.state.isSystemAdmin);
        return list.filter((sc) => !sc.systemAdmin || isSystemAdmin);
    }

    get filteredTypeOptions() {
        const all = this.state.data?.options?.types || [];
        const cat = this.state.draft.category;
        if (!cat) return all;
        return all.filter((t) => t.category === cat);
    }

    get availableSelectKeys() {
        const mode = this.state.mode;
        const keys = [];
        if (mode !== "mine") keys.push("role");
        keys.push("category", "type_id");
        if (mode !== "mine") keys.push("department_id", "requester_user_id");
        if (mode !== "mine" && mode !== "to_approve") keys.push("approver_user_id");
        if (mode !== "to_approve" && mode !== "to_execute") keys.push("route_stage");
        keys.push("priority");
        return keys;
    }

    get directFilterKeys() {
        const avail = new Set(this.availableSelectKeys);
        const preferred = DIRECT_FILTERS_BY_MODE[this.state.mode] || DEFAULT_DIRECT_FILTERS;
        return preferred.filter((k) => avail.has(k));
    }

    get advancedSelectKeys() {
        const direct = new Set(this.directFilterKeys);
        return this.availableSelectKeys.filter((k) => !direct.has(k));
    }

    buildFilterField(key) {
        const opts = this.state.data?.options || {};
        const defs = {
            role: {
                label: "Vai trò",
                ariaLabel: "Lọc theo vai trò",
                options: ROLE_OPTIONS,
            },
            category: {
                label: "Nhóm đề nghị",
                ariaLabel: "Lọc nhóm danh mục",
                options: (opts.categories || []).map((c) => ({ value: c.key, label: c.label })),
            },
            type_id: {
                label: "Loại đề nghị",
                ariaLabel: "Lọc loại đề nghị",
                options: this.filteredTypeOptions.map((t) => ({ value: String(t.id), label: t.name })),
            },
            department_id: {
                label: "Phòng ban",
                ariaLabel: "Lọc phòng ban",
                options: (opts.departments || []).map((d) => ({ value: String(d.id), label: d.name })),
            },
            requester_user_id: {
                label: "Người gửi",
                ariaLabel: "Lọc người gửi",
                options: (opts.requesters || []).map((u) => ({ value: String(u.id), label: u.name })),
            },
            approver_user_id: {
                label: "Người xử lý",
                ariaLabel: "Lọc người xử lý",
                options: (opts.approvers || []).map((u) => ({ value: String(u.id), label: u.name })),
            },
            route_stage: {
                label: "Giai đoạn chờ",
                ariaLabel: "Lọc giai đoạn chờ",
                options: (opts.route_stages || []).map((rs) => ({ value: rs.key, label: rs.label })),
            },
            priority: {
                label: "Ưu tiên",
                ariaLabel: "Lọc ưu tiên",
                options: (opts.priorities || []).map((p) => ({ value: p.key, label: p.label })),
            },
        };
        const d = defs[key];
        return d ? { key, ...d } : null;
    }

    get directFilterFields() {
        return this.directFilterKeys.map((k) => this.buildFilterField(k)).filter(Boolean);
    }

    get advancedFilterFields() {
        return this.advancedSelectKeys.map((k) => this.buildFilterField(k)).filter(Boolean);
    }

    get allFilterFields() {
        return this.availableSelectKeys.map((k) => this.buildFilterField(k)).filter(Boolean);
    }

    get advancedAppliedCount() {
        const a = this.state.applied;
        let count = 0;
        for (const k of this.advancedSelectKeys) {
            if (a[k]) count += 1;
        }
        if (a.submitted_from || a.submitted_to) count += 1;
        if (a.due_from || a.due_to) count += 1;
        if (a.completed_from || a.completed_to) count += 1;
        if (a.overdue_only) count += 1;
        return count;
    }

    get hasPendingFilters() {
        const d = this.state.draft;
        const a = this.state.applied;
        for (const k of Object.keys(BLANK_FILTERS)) {
            if (k === "overdue_only") {
                if (Boolean(d[k]) !== Boolean(a[k])) return true;
            } else if (String(d[k] || "") !== String(a[k] || "")) {
                return true;
            }
        }
        return false;
    }

    get visibleColCount() {
        const c = this.state.cols;
        return 7 + (c.submitted_at ? 1 : 0) + (c.completed_at ? 1 : 0) + (c.priority ? 1 : 0);
    }

    get tableStyleStr() {
        const c = this.state.cols;
        const extra = (c.submitted_at ? 98 : 0) + (c.completed_at ? 98 : 0) + (c.priority ? 116 : 0);
        return `min-width: ${860 + extra}px;`;
    }

    get sortSelectValue() {
        return this.state.sortBy ? `${this.state.sortBy}:${this.state.sortDir || "desc"}` : "";
    }

    onSortSelectChange(ev) {
        const val = String(ev.target.value || "");
        if (!val) {
            this.state.sortBy = "";
            this.state.sortDir = "desc";
        } else {
            const [field, dir] = val.split(":");
            this.state.sortBy = field || "";
            this.state.sortDir = dir === "asc" ? "asc" : "desc";
        }
        this.state.page = 1;
        this.load();
    }

    toggleColumnsMenu(ev) {
        ev?.stopPropagation?.();
        if (!this.state.showColumnsMenu) {
            this._colsTriggerEl = ev?.currentTarget || null;
        }
        this.state.showColumnsMenu = !this.state.showColumnsMenu;
    }

    closeColumnsMenu() {
        this.state.showColumnsMenu = false;
        const tr = this._colsTriggerEl;
        this._colsTriggerEl = null;
        if (tr && tr.isConnected) {
            setTimeout(() => tr.focus(), 0);
        }
    }

    toggleOptionalCol(key) {
        this.state.cols[key] = !this.state.cols[key];
        writeColumnPrefs(this.state.mode, this.state.cols);
    }

    openMobileFilters(ev) {
        this._mobileFilterTriggerEl = ev?.currentTarget || null;
        this.state.showMobileFilters = true;
        setTimeout(() => {
            document.querySelector(".tp_req_filter_drawer .tp_req_drawer_close")?.focus?.();
        }, 0);
    }

    closeMobileFilters() {
        this.state.showMobileFilters = false;
        const tr = this._mobileFilterTriggerEl;
        this._mobileFilterTriggerEl = null;
        if (tr && tr.isConnected) {
            setTimeout(() => tr.focus(), 0);
        }
    }

    selectScope(mode) {
        if (mode === this.state.mode) return;
        this.persistState();
        writeScope(this.baseMode, mode);
        const saved = readListState(mode) || {};
        this.state.mode = mode;
        this.state.tab = saved.tab || "all";
        Object.assign(this.state.draft, this.filtersFrom(saved));
        Object.assign(this.state.applied, this.filtersFrom(saved));
        this.state.cols = readColumnPrefs(mode);
        this.state.showAdvancedFilters = Boolean(saved.showAdvancedFilters);
        this.state.popover = null;
        this.state.showColumnsMenu = false;
        this.state.expandedRowIds = {};
        this.state.sortBy = saved.sortBy || "";
        this.state.sortDir = saved.sortDir || "desc";
        this.state.page = saved.page || 1;
        this.state.data = null;
        this.load();
    }

    get meta() {
        return MODE_META[this.state.mode] || MODE_META.mine;
    }

    get isEmbedded() {
        return Boolean(this.props.embedded);
    }

    persistState() {
        writeListState(this.state.mode, {
            tab: this.state.tab,
            ...this.state.applied,
            showAdvancedFilters: this.state.showAdvancedFilters,
            sortBy: this.state.sortBy,
            sortDir: this.state.sortDir,
            page: this.state.page,
            page_size: this.state.pageSize,
            scrollTop: this.scrollRef()?.scrollTop || 0,
        });
    }

    buildQueryParams() {
        return {
            tab: this.state.tab,
            search: this.state.applied.search,
            role: this.state.applied.role || "",
            category: this.state.applied.category || "",
            type_id: this.state.applied.type_id || false,
            department_id: this.state.applied.department_id || false,
            requester_user_id: this.state.applied.requester_user_id || false,
            approver_user_id: this.state.applied.approver_user_id || false,
            route_stage: this.state.applied.route_stage || "",
            priority: this.state.applied.priority || "",
            approval_state: this.state.applied.approval_state || "",
            exclude_type_ids: Array.isArray(this.state.applied.exclude_type_ids) ? this.state.applied.exclude_type_ids : [],
            exclude_categories: Array.isArray(this.state.applied.exclude_categories) ? this.state.applied.exclude_categories : [],
            exclude_department_ids: Array.isArray(this.state.applied.exclude_department_ids) ? this.state.applied.exclude_department_ids : [],
            unassigned_department: Boolean(this.state.applied.unassigned_department),
            include_unassigned_department: Boolean(this.state.applied.include_unassigned_department),
            submitted_from: this.state.applied.submitted_from || "",
            submitted_to: this.state.applied.submitted_to || "",
            due_from: this.state.applied.due_from || "",
            due_to: this.state.applied.due_to || "",
            completed_from: this.state.applied.completed_from || "",
            completed_to: this.state.applied.completed_to || "",
            overdue_only: this.state.applied.overdue_only,
            sort_by: this.state.sortBy || "",
            sort_dir: this.state.sortDir || "desc",
            page: this.state.page,
            page_size: this.state.pageSize,
        };
    }

    async load(silent = false) {
        const seq = ++this.reqSeq;
        if (!silent) {
            this.state.loading = true;
            this.state.loadError = null;
        }
        this.state.popover = null;
        try {
            const data = await (silent ? this.orm.silent : this.orm).call("tp.request", "tp_list_data", [
                this.state.mode,
                this.buildQueryParams(),
            ]);
            if (seq !== this.reqSeq) return;
            this.state.data = data;
            this.state.isSystemAdmin = Boolean(data.is_system_admin);
            this.state.page = data.page || 1;
            this.state.loadError = null;
            this.persistState();
        } catch (err) {
            if (seq === this.reqSeq && !silent) {
                this.state.loadError = saveError(err, { verb: "tải danh sách đề nghị", write: false });
                if (this.state.mode !== this.baseMode && SCOPES[this.baseMode]) {
                    writeScope(this.baseMode, this.baseMode);
                }
            }
        } finally {
            if (seq === this.reqSeq) {
                this.state.loading = false;
            }
        }
    }

    selectTab(tabKey) {
        this.state.tab = tabKey;
        this.state.page = 1;
        this.load();
    }

    onDraftInput(key, ev) {
        this.state.draft[key] = key === "overdue_only" ? ev.target.checked : ev.target.value;
        if (key === "category") {
            this.state.draft.type_id = "";
        }
    }

    isDraftOptionSelected(key, optValue) {
        return String(this.state.draft[key] || "") === String(optValue);
    }

    onSearchKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.applyFilters();
        }
    }

    applyFilters() {
        const d = this.state.draft;
        const pairs = [
            [d.submitted_from, d.submitted_to, "Ngày gửi"],
            [d.due_from, d.due_to, "Hạn xử lý"],
            [d.completed_from, d.completed_to, "Ngày hoàn thành"],
        ];
        for (const [f, t, lbl] of pairs) {
            if (f && t && f > t) {
                this.state.loadError = {
                    kind: "validation",
                    title: `Khoảng ${lbl.toLowerCase()} chưa hợp lệ`,
                    message: `${lbl}: Từ ngày không được lớn hơn Đến ngày.`,
                };
                return;
            }
        }
        this.state.loadError = null;
        Object.assign(this.state.applied, { ...this.state.draft });
        this.state.showMobileFilters = false;
        this.state.page = 1;
        this.load();
    }

    clearFilters() {
        Object.assign(this.state.draft, { ...BLANK_FILTERS });
        Object.assign(this.state.applied, { ...BLANK_FILTERS });
        this.state.tab = "all";
        this.state.sortBy = "";
        this.state.sortDir = "desc";
        this.state.showMobileFilters = false;
        this.state.page = 1;
        this.state.loadError = null;
        this.load();
    }

    removeChip(key) {
        const emptyVal = ["overdue_only", "unassigned_department", "include_unassigned_department"].includes(key)
            ? false
            : (key.startsWith("exclude_") ? null : "");
        this.state.draft[key] = emptyVal;
        this.state.applied[key] = emptyVal;
        if (key === "exclude_department_ids") {
            this.state.draft.include_unassigned_department = false;
            this.state.applied.include_unassigned_department = false;
        }
        this.state.page = 1;
        this.load();
    }

    get appliedChips() {
        const chips = [];
        const opts = this.state.data?.options || {};
        const a = this.state.applied;
        if (a.search) chips.push({ key: "search", label: `Từ khóa: "${a.search}"` });
        if (a.role) {
            const roleLabels = { receiving: "Gửi đến tôi", sending: "Tôi gửi đi", following: "Đang theo dõi" };
            chips.push({ key: "role", label: `Vai trò: ${roleLabels[a.role] || a.role}` });
        }
        if (a.category) {
            const found = (opts.categories || []).find((c) => c.key === a.category);
            chips.push({ key: "category", label: `Nhóm: ${found?.label || a.category}` });
        }
        if (a.type_id) {
            const found = (opts.types || []).find((t) => String(t.id) === String(a.type_id));
            chips.push({ key: "type_id", label: `Loại: ${found?.name || a.type_id}` });
        }
        if (a.department_id) {
            const found = (opts.departments || []).find((d) => String(d.id) === String(a.department_id));
            chips.push({ key: "department_id", label: `Phòng: ${found?.name || a.department_id}` });
        }
        if (a.unassigned_department) {
            chips.push({ key: "unassigned_department", label: "Phòng: Chưa gắn phòng ban" });
        }
        if (a.approval_state) {
            const found = (opts.approval_states || []).find((s) => s.key === a.approval_state);
            chips.push({ key: "approval_state", label: `Trạng thái: ${found?.label || APPROVAL_BADGE[a.approval_state]?.label || a.approval_state}` });
        }
        if (Array.isArray(a.exclude_type_ids) && a.exclude_type_ids.length) {
            chips.push({ key: "exclude_type_ids", label: "Loại: Nhóm khác (ngoài top chính)" });
        }
        if (Array.isArray(a.exclude_categories) && a.exclude_categories.length) {
            chips.push({ key: "exclude_categories", label: "Nhóm: Nhóm khác" });
        }
        if (Array.isArray(a.exclude_department_ids) && a.exclude_department_ids.length) {
            chips.push({ key: "exclude_department_ids", label: "Phòng: Các phòng ban khác" });
        }
        if (a.requester_user_id) {
            const found = (opts.requesters || []).find((u) => String(u.id) === String(a.requester_user_id));
            chips.push({ key: "requester_user_id", label: `Người gửi: ${found?.name || a.requester_user_id}` });
        }
        if (a.approver_user_id) {
            const found = (opts.approvers || []).find((u) => String(u.id) === String(a.approver_user_id));
            chips.push({ key: "approver_user_id", label: `Người xử lý: ${found?.name || a.approver_user_id}` });
        }
        if (a.route_stage) {
            const found = (opts.route_stages || []).find((o) => o.key === a.route_stage);
            chips.push({ key: "route_stage", label: `Giai đoạn: ${found?.label || a.route_stage}` });
        }
        if (a.priority) {
            chips.push({ key: "priority", label: `Ưu tiên: ${PRIORITY_BADGE[a.priority]?.label || a.priority}` });
        }
        if (a.submitted_from) chips.push({ key: "submitted_from", label: `Gửi từ: ${a.submitted_from}` });
        if (a.submitted_to) chips.push({ key: "submitted_to", label: `Gửi đến: ${a.submitted_to}` });
        if (a.due_from) chips.push({ key: "due_from", label: `Hạn từ: ${a.due_from}` });
        if (a.due_to) chips.push({ key: "due_to", label: `Hạn đến: ${a.due_to}` });
        if (a.completed_from) chips.push({ key: "completed_from", label: `Hoàn thành từ: ${a.completed_from}` });
        if (a.completed_to) chips.push({ key: "completed_to", label: `Hoàn thành đến: ${a.completed_to}` });
        if (a.overdue_only) chips.push({ key: "overdue_only", label: "Chỉ hồ sơ quá hạn" });
        return chips;
    }

    toggleSort(field) {
        if (this.state.sortBy === field) {
            this.state.sortDir = this.state.sortDir === "asc" ? "desc" : "asc";
        } else {
            this.state.sortBy = field;
            this.state.sortDir = field === "due_at" ? "asc" : "desc";
        }
        this.state.page = 1;
        this.load();
    }

    sortIcon(field) {
        if (this.state.sortBy !== field) return "↕";
        return this.state.sortDir === "asc" ? "↑" : "↓";
    }

    splitDt(dtStr) {
        return splitDateTime(dtStr);
    }

    processorView(row) {
        return buildProcessorView(row, this.state.isMobile);
    }

    openApproverPopover(row, ev) {
        ev?.stopPropagation?.();
        ev?.preventDefault?.();
        if (this.state.popover?.rowId === row.id) {
            this.closeApproverPopover();
            return;
        }
        const trigger = ev?.currentTarget || null;
        this._popoverTriggerEl = trigger;
        const pv = this.processorView(row);

        let styleStr = "";
        if (!this.state.isMobile && trigger && typeof window !== "undefined") {
            const rect = trigger.getBoundingClientRect();
            const width = Math.min(370, Math.max(280, window.innerWidth - 24));
            const estHeight = Math.min(360, 110 + pv.people.length * 54);
            const spaceBelow = window.innerHeight - rect.bottom - 12;
            const top = spaceBelow >= Math.min(estHeight, 220)
                ? Math.round(rect.bottom + 6)
                : Math.max(12, Math.round(rect.top - estHeight - 6));
            const left = Math.max(12, Math.min(Math.round(rect.left), window.innerWidth - width - 12));
            styleStr = `top: ${top}px; left: ${left}px; width: ${width}px;`;
        }

        const policyLabel = pv.policy === "all_required"
            ? "Tất cả cùng duyệt"
            : (pv.totalCount > 1 ? "Một người duyệt là đủ" : "");

        this.state.popover = {
            rowId: row.id,
            code: row.code,
            stepLabel: pv.stepLabel,
            policyLabel,
            progressText: pv.progressText,
            missingAssignee: pv.missingAssignee,
            people: pv.people,
            styleStr,
        };
        setTimeout(() => {
            document.querySelector(".tp_req_pop_dialog .tp_req_pop_close")?.focus?.();
        }, 0);
    }

    closeApproverPopover() {
        this.state.popover = null;
        const trigger = this._popoverTriggerEl;
        this._popoverTriggerEl = null;
        if (trigger && trigger.isConnected) {
            setTimeout(() => trigger.focus(), 0);
        }
    }

    isRowExpanded(rowId) {
        return Boolean(this.state.expandedRowIds[rowId]);
    }

    toggleRowExpand(row, ev) {
        ev?.stopPropagation?.();
        ev?.preventDefault?.();
        this.state.expandedRowIds[row.id] = !this.state.expandedRowIds[row.id];
    }

    isLongUnbroken(text) {
        return /\S{24,}/.test(String(text || ""));
    }

    async toggleBookmark(row, ev) {
        ev?.stopPropagation?.();
        ev?.preventDefault?.();
        const prev = Boolean(row.is_bookmarked);
        row.is_bookmarked = !prev;
        try {
            const res = await this.orm.call("tp.request", "tp_toggle_bookmark", [row.id]);
            row.is_bookmarked = Boolean(res?.bookmarked);
            if (this.state.tab === "bookmarked" && !row.is_bookmarked) {
                this.load(true);
            }
            this.env.bus.trigger("TP_REQUEST:REFRESH_COUNTS");
        } catch (err) {
            row.is_bookmarked = prev;
            this.state.loadError = saveError(err, { verb: "đánh dấu hồ sơ" });
        }
    }

    setPage(p) {
        const max = this.state.data?.max_page || 1;
        const target = Math.min(Math.max(1, p), max);
        if (target !== this.state.page) {
            this.state.page = target;
            this.load();
        }
    }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value) || 100;
        this.state.page = 1;
        this.load();
    }

    exportExcel() {
        const q = encodeURIComponent(JSON.stringify(this.buildQueryParams()));
        window.open(`/tp_request/export.xlsx?mode=${encodeURIComponent(this.state.mode)}&params=${q}`, "_blank");
    }

    openDetail(row) {
        this.persistState();
        openRequestDetail(this.action, row.id, this.state.mode);
    }

    onCreated(res) {
        this.state.showCreate = false;
        if (res?.id) {
            this.persistState();
            openRequestDetail(this.action, res.id, this.state.mode);
        } else {
            this.load();
        }
    }
}

registry.category("actions").add("tp_request.list", TpRequestList);
