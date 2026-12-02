/** @odoo-module */
import { Component, markup, onMounted, onWillStart, onWillUnmount, proxy, signal, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { useSetupAction } from "@web/search/action_hook";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { TpAnnRichEditor } from "./announcement_editor";
import {
    AnnUploadQueue,
    formatBytes,
    KIND_BADGES,
    KIND_LABELS,
    TpAnnAttachmentGrid,
    TpAnnFileBox,
} from "./announcement_files";

const STATE_STORAGE_KEY = "tp_do_ann_workspace_state_v1";
const PRESET_STORAGE_KEY = "tp_do_ann_preset_v1";
const COMPOSE_STORAGE_KEY = "tp_do_ann_compose_draft_v1";

const READ_LABELS = { unread: "Chưa đọc", read: "Đã xem" };
const ACK_LABELS = { need_ack: "Cần xác nhận", acked: "Đã xác nhận", no_ack: "Không yêu cầu xác nhận" };
const STATUS_FILTER_LABELS = { published: "Đã phát hành", revoked: "Đã thu hồi", draft: "Bản nháp" };

function nowLocalIsoMinutes() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtIsoDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
    return m ? `${m[3]}/${m[2]}/${m[1]}` : iso || "";
}

function emptyFilters() {
    return {
        search: "",
        read_state: "all",
        ack_state: "all",
        category: "all",
        priority: "all",
        status: "all",
        issuer_id: "0",
        date_from: "",
        date_to: "",
    };
}

function emptyGrantFilters() {
    return { search: "", status: "all", scope: "all", department_id: "0" };
}

function emptyTrackingFilters() {
    return { search: "", department: "all", seen_status: "all", ack_status: "all" };
}

function emptyAnnForm() {
    return {
        id: 0,
        name: "",
        category: "general",
        priority: "normal",
        audience_scope: "users",
        target_user_ids: [],
        selected_users: [],
        target_department_ids: [],
        include_child_depts: false,
        body: "",
        body_html: "",
        require_ack: false,
        ack_deadline_iso: "",
    };
}

function emptyGrantForm() {
    return {
        id: 0,
        user_id: "0",
        allow_users: true,
        allow_departments: true,
        allow_company: false,
        limit_by_department: true,
        department_ids: [],
        date_start_iso: nowLocalIsoMinutes(),
        date_end_iso: "",
        grant_reason: "",
    };
}

function emptyReviseForm() {
    return {
        name: "",
        category: "general",
        priority: "normal",
        body: "",
        body_html: "",
        require_ack: false,
        ack_deadline_iso: "",
        major_reack: false,
        reason: "",
        attachment_remove_ids: [],
    };
}

export class TpAnnouncementCenter extends Component {
    static template = "tp_digital_office.AnnouncementCenter";
    static components = { InlineErrors, TpAnnRichEditor, TpAnnFileBox, TpAnnAttachmentGrid };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.busService = useService("bus_service");
        this.dialog = useService("dialog");
        this.rootRef = signal.ref();

        this.KIND_BADGES = KIND_BADGES;
        this.KIND_LABELS = KIND_LABELS;
        this.composeQueue = new AnnUploadQueue({ orm: this.orm });
        this.reviseQueue = new AnnUploadQueue({ orm: this.orm, stage: true });

        this._savedScroll = 0;
        this._busHandler = null;
        this._seenPendingId = null;
        this._searchTimer = null;
        this._recipTimer = null;
        this._recipSeq = 0;
        this._autoSaveTimer = null;
        this._leaveDialogOpen = false;

        this.state = proxy({
            mobileNavOpen: false,
            sidebarExpanded: false,
            loading: true,
            busy: false,
            loadError: null,

            viewMode: "list", // list | compose | detail
            subtab: "my", // my | sent | all | grants

            authority: {
                can_publish: false,
                can_manage_all: false,
                can_manage_grants: false,
                is_admin: false,
                allow_users: false,
                allow_departments: false,
                allow_company: false,
                users_limit_by_department: true,
                allowed_user_department_ids: [],
                depts_limit_by_department: true,
                allowed_dept_scope_ids: [],
            },
            canShowSentTab: false,
            unreadCount: 0,
            needAckCount: 0,

            items: [],
            total: 0,
            page: 1,
            pageSize: 15,
            filters: emptyFilters(),
            filtersOpen: false,
            filterOptions: { categories: [], priorities: [], issuers: [] },

            grantItems: [],
            grantTotal: 0,
            grantPage: 1,
            grantPageSize: 20,
            grantCounts: { all: 0, active: 0, scheduled: 0, expired: 0, revoked: 0 },
            grantFilters: emptyGrantFilters(),
            grantCompany: null,
            grantUserOptions: [],
            grantDeptOptions: [],
            grantModalOpen: false,
            grantForm: emptyGrantForm(),
            grantUserQuery: "",
            grantDeptQuery: "",
            grantErrors: [],
            grantServerError: null,
            grantAttempt: 0,
            revokeGrantModalOpen: false,
            revokeGrantTarget: null,
            revokeGrantReason: "",
            revokeGrantErrors: [],
            revokeGrantServerError: null,
            revokeGrantAttempt: 0,

            // Compose
            composeCtx: null,
            composeKey: 0,
            annForm: emptyAnnForm(),
            savedSignature: "",
            lastSavedAt: "",
            draftToken: "",
            publishToken: "",
            saving: false,
            publishing: false,
            publishStep: "",
            formErrors: [],
            formServerError: null,
            formAttempt: 0,
            userSearchQuery: "",
            userCandidates: [],
            userSearching: false,
            deptQuery: "",
            recipientInfo: null,
            recipientInfoLoading: false,
            recipientInfoError: "",
            recipientListOpen: false,
            previewOpen: false,
            previewLoading: false,
            previewData: null,
            publishConfirm: null,

            // Detail
            detail: null,
            detailStaleBanner: false,
            tracking: null,
            trackingFilters: emptyTrackingFilters(),
            trackingPage: 1,
            trackingPageSize: 20,
            trackingLoading: false,

            reviseBoxOpen: false,
            reviseKey: 0,
            reviseForm: emptyReviseForm(),
            reviseErrors: [],
            reviseServerError: null,
            reviseAttempt: 0,

            revokeBoxOpen: false,
            revokeReason: "",
            revokeErrors: [],
            revokeServerError: null,
            revokeAttempt: 0,
        });

        useSetupAction({
            beforeLeave: async ({ forceLeave } = {}) => {
                if (forceLeave) {
                    return true;
                }
                if (this.state.viewMode === "compose") {
                    const ok = await this._confirmLeaveCompose();
                    if (ok) {
                        this._leaveCompose();
                    } else {
                        router.pushState({ resId: "new" }); // Back was pressed: the user stays on compose
                    }
                    return ok;
                }
                if (this._reviseUnsaved()) {
                    const ok = await this._confirmLeave(this._reviseLeaveMessage());
                    if (ok) {
                        this._closeRevise();
                    } else if (this.state.detail) {
                        router.pushState({ resId: this.state.detail.id });
                    }
                    return ok;
                }
                return true;
            },
            beforeUnload: (ev) => {
                if (this._composeUnsaved() || this._reviseUnsaved()) {
                    ev.preventDefault();
                    ev.returnValue = "";
                }
            },
        });

        onWillStart(async () => {
            this._restorePersistedPresetOrState();
            const target = this._extractRouteTarget();
            if (target.mode === "compose") {
                await this._loadList({ silent: true });
                await this.openCompose(this._rememberedComposeDraft(), { skipRoute: true });
            } else if (target.mode === "detail" && target.resId) {
                await this._loadList({ silent: true });
                await this.openDetail(target.resId, { skipRoute: true });
            } else {
                await this._refreshCurrentSubtab();
            }
        });

        onMounted(() => {
            this._busHandler = (ev) => this._onBusEvent(ev.detail || ev);
            this.busService.subscribe("tp_digital_office/announcement_updated", this._busHandler);
            if (this.state.viewMode === "list") {
                this._restoreScroll();
            }
        });

        onWillUnmount(() => {
            browser.clearTimeout(this._searchTimer);
            browser.clearTimeout(this._recipTimer);
            browser.clearTimeout(this._autoSaveTimer);
            this.composeQueue.abortAll();
            this.reviseQueue.abortAll();
            if (this._busHandler) {
                this.busService.unsubscribe("tp_digital_office/announcement_updated", this._busHandler);
            }
        });
    }

    // ------------------------------------------------------------------
    // Helpers
    // ------------------------------------------------------------------
    formatSize(bytes) {
        return formatBytes(bytes);
    }

    safeMarkup(htmlStr) {
        return markup(String(htmlStr || ""));
    }

    pct(part, total) {
        return total ? Math.min(100, Math.round(((part || 0) * 100) / total)) : 0;
    }

    initials(name) {
        const words = String(name || "").trim().split(/\s+/).filter(Boolean);
        if (!words.length) {
            return "?";
        }
        const last = words[words.length - 1][0] || "";
        const prev = words.length > 1 ? words[words.length - 2][0] || "" : "";
        return (prev + last).toUpperCase();
    }

    stateTone(state) {
        return { published: "green", draft: "muted", revoked: "red" }[state] || "muted";
    }

    grantTone(state) {
        return { active: "green", scheduled: "blue", expired: "muted", revoked: "red" }[state] || "muted";
    }

    grantStatusTabs() {
        const c = this.state.grantCounts || {};
        return [
            { key: "all", label: "Tất cả", count: c.all || 0 },
            { key: "active", label: "Còn hiệu lực", count: c.active || 0 },
            { key: "scheduled", label: "Chưa đến hiệu lực", count: c.scheduled || 0 },
            { key: "expired", label: "Hết hạn", count: c.expired || 0 },
            { key: "revoked", label: "Đã thu hồi", count: c.revoked || 0 },
        ];
    }

    totalPages(total, size) {
        return Math.max(1, Math.ceil((total || 0) / (size || 15)));
    }

    labelOf(options, key) {
        const hit = (options || []).find((o) => String(o.key) === String(key));
        return hit ? hit.label : key;
    }

    _scroller() {
        const root = this.rootRef();
        let el = root ? root.parentElement : null;
        while (el && el !== document.body) {
            const oy = getComputedStyle(el).overflowY;
            if ((oy === "auto" || oy === "scroll") && el.scrollHeight > el.clientHeight) {
                return el;
            }
            el = el.parentElement;
        }
        return document.scrollingElement || document.documentElement;
    }

    _currentScroll() {
        try {
            return this._scroller().scrollTop || 0;
        } catch {
            return 0;
        }
    }

    _scrollTo(y) {
        browser.setTimeout(() => {
            try {
                this._scroller().scrollTop = y;
            } catch {
                // ignore
            }
        }, 30);
    }

    _restoreScroll() {
        if (this._savedScroll > 0) {
            this._scrollTo(this._savedScroll);
        }
    }

    _confirmLeave(body, { title = "Rời trang?", confirmLabel = "Rời trang", cancelLabel = "Ở lại" } = {}) {
        if (this._leaveDialogOpen) {
            return Promise.resolve(false);
        }
        this._leaveDialogOpen = true;
        return new Promise((resolve) => {
            const done = (value) => {
                this._leaveDialogOpen = false;
                resolve(value);
            };
            this.dialog.add(
                ConfirmationDialog,
                {
                    title,
                    body,
                    confirmLabel,
                    confirmClass: "btn-danger",
                    cancelLabel,
                    confirm: () => done(true),
                    cancel: () => done(false),
                },
                { onClose: () => done(false) }
            );
        });
    }

    // ------------------------------------------------------------------
    // Filters (list) — kept in sessionStorage across detail, F5, Back/Forward
    // ------------------------------------------------------------------
    hasActiveFilters() {
        return this.activeFilterChips().length > 0;
    }

    advancedFilterCount() {
        const f = this.state.filters;
        let n = 0;
        for (const key of ["category", "priority", "status"]) {
            if (f[key] !== "all") {
                n += 1;
            }
        }
        if (f.issuer_id !== "0") {
            n += 1;
        }
        if (f.date_from) {
            n += 1;
        }
        if (f.date_to) {
            n += 1;
        }
        return n;
    }

    activeFilterChips() {
        const f = this.state.filters;
        const o = this.state.filterOptions;
        const chips = [];
        if ((f.search || "").trim()) {
            chips.push({ key: "search", label: `Từ khóa: “${f.search.trim()}”` });
        }
        if (f.read_state !== "all" && this.state.subtab === "my") {
            chips.push({ key: "read_state", label: READ_LABELS[f.read_state] || f.read_state });
        }
        if (f.ack_state !== "all") {
            chips.push({ key: "ack_state", label: ACK_LABELS[f.ack_state] || f.ack_state });
        }
        if (f.category !== "all") {
            chips.push({ key: "category", label: `Nhóm: ${this.labelOf(o.categories, f.category)}` });
        }
        if (f.priority !== "all") {
            chips.push({ key: "priority", label: `Mức độ: ${this.labelOf(o.priorities, f.priority)}` });
        }
        if (f.status !== "all") {
            chips.push({ key: "status", label: `Trạng thái: ${STATUS_FILTER_LABELS[f.status] || f.status}` });
        }
        if (f.issuer_id !== "0") {
            const iu = (o.issuers || []).find((i) => String(i.id) === String(f.issuer_id));
            chips.push({ key: "issuer_id", label: `Người phát: ${iu ? iu.name : f.issuer_id}` });
        }
        if (f.date_from) {
            chips.push({ key: "date_from", label: `Từ ${fmtIsoDate(f.date_from)}` });
        }
        if (f.date_to) {
            chips.push({ key: "date_to", label: `Đến ${fmtIsoDate(f.date_to)}` });
        }
        return chips;
    }

    dateRangeError() {
        const f = this.state.filters;
        if (f.date_from && f.date_to && f.date_from > f.date_to) {
            return "“Từ ngày” phải trước hoặc bằng “Đến ngày”.";
        }
        return "";
    }

    toggleAdvancedFilters() {
        this.state.filtersOpen = !this.state.filtersOpen;
        this._saveListState();
    }

    clearFilter(key) {
        this.state.filters[key] = emptyFilters()[key];
        this.onFilterChange();
    }

    setFilter(key, value) {
        this.state.filters[key] = value;
        this.onFilterChange();
    }

    onFilterChange(key = null, ev = null) {
        if (key && ev) {
            this.state.filters[key] = ev.target.value;
        }
        this.state.page = 1;
        this._saveListState();
        if (this.dateRangeError()) {
            return;
        }
        this._loadList();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value || "";
        browser.clearTimeout(this._searchTimer);
        this._searchTimer = browser.setTimeout(() => {
            this.state.page = 1;
            this._saveListState();
            this._loadList({ silent: true });
        }, 300);
    }

    onSearchKeyup(ev) {
        if (ev.key === "Enter") {
            browser.clearTimeout(this._searchTimer);
            this.onFilterChange();
        }
    }

    resetFilters() {
        this.state.filters = emptyFilters();
        this.state.page = 1;
        this._saveListState();
        this._loadList();
    }

    showUnreadOnly() {
        if (this.state.subtab !== "my") {
            this.state.subtab = "my";
        }
        this.setFilter("read_state", "unread");
    }

    showNeedAck() {
        this.state.subtab = "my";
        this.setFilter("ack_state", "need_ack");
    }

    showAllMyAnnouncements() {
        this.state.subtab = "my";
        this.state.filters.read_state = "all";
        this.state.page = 1;
        this._saveListState();
        this._loadList();
    }

    changePage(delta) {
        const maxP = this.totalPages(this.state.total, this.state.pageSize);
        const next = Math.min(maxP, Math.max(1, this.state.page + delta));
        if (next === this.state.page) {
            return;
        }
        this.state.page = next;
        this._saveListState();
        this._loadList();
        this._scrollTo(0);
    }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value || 15);
        this.state.page = 1;
        this._saveListState();
        this._loadList();
    }

    // ------------------------------------------------------------------
    // URL & session state
    // ------------------------------------------------------------------
    _extractRouteTarget() {
        const candidates = [
            this.props?.resId,
            this.props?.action?.params?.resId,
            this.props?.action?.context?.tp_announcement_id,
            this.props?.action?.params?.announcement_id,
            router.current?.resId,
        ];
        for (const c of candidates) {
            if (c === "new" || c === "tao-moi") {
                return { mode: "compose", resId: null };
            }
            const n = Number(c);
            if (n > 0) {
                return { mode: "detail", resId: n };
            }
        }
        const path = (browser.location?.pathname || "").replace(/\/+$/, "");
        if (path.endsWith("/thong-bao/tao-moi") || path.endsWith("/thong-bao/new")) {
            return { mode: "compose", resId: null };
        }
        const m = path.match(/\/thong-bao\/(\d+)$/);
        if (m) {
            return { mode: "detail", resId: Number(m[1]) };
        }
        return { mode: "list", resId: null };
    }

    _restorePersistedPresetOrState() {
        try {
            const rawPreset = browser.sessionStorage.getItem(PRESET_STORAGE_KEY);
            if (rawPreset) {
                browser.sessionStorage.removeItem(PRESET_STORAGE_KEY);
                const preset = JSON.parse(rawPreset);
                if (preset.subtab) {
                    this.state.subtab = preset.subtab;
                }
                if (preset.read_state) {
                    this.state.filters.read_state = preset.read_state;
                }
                if (preset.ack_state) {
                    this.state.filters.ack_state = preset.ack_state;
                }
                if (preset.open_id) {
                    this._presetOpenId = Number(preset.open_id);
                }
                this._saveListState();
                return;
            }
            const ctxFilter = this.props?.action?.context?.tp_preset_filter;
            if (ctxFilter && typeof ctxFilter === "object") {
                if (ctxFilter.subtab) {
                    this.state.subtab = ctxFilter.subtab;
                }
                if (ctxFilter.read_state) {
                    this.state.filters.read_state = ctxFilter.read_state;
                }
                if (ctxFilter.ack_state) {
                    this.state.filters.ack_state = ctxFilter.ack_state;
                }
                this._saveListState();
                return;
            }
            const rawSaved = browser.sessionStorage.getItem(STATE_STORAGE_KEY);
            if (rawSaved) {
                const saved = JSON.parse(rawSaved);
                if (saved.subtab) {
                    this.state.subtab = saved.subtab;
                }
                if (saved.page) {
                    this.state.page = saved.page;
                }
                if (saved.pageSize) {
                    this.state.pageSize = saved.pageSize;
                }
                if (saved.filters) {
                    this.state.filters = { ...emptyFilters(), ...saved.filters };
                }
                this.state.filtersOpen = Boolean(saved.filtersOpen);
                this._savedScroll = Number(saved.scrollY || 0);
            }
        } catch {
            // ignore corrupted storage
        }
    }

    _saveListState(scroll = null) {
        try {
            browser.sessionStorage.setItem(STATE_STORAGE_KEY, JSON.stringify({
                subtab: this.state.subtab,
                page: this.state.page,
                pageSize: this.state.pageSize,
                filters: { ...this.state.filters },
                filtersOpen: this.state.filtersOpen,
                scrollY: scroll === null ? this._savedScroll || 0 : scroll,
            }));
        } catch {
            // ignore storage errors
        }
    }

    /**
     * Keep the URL in sync (/thong-bao, /thong-bao/tao-moi, /thong-bao/<id>) through the action's
     * own state, so the action service writes it (also on first load) and Back/Forward/F5 reopen it.
     */
    _setRouteResId(resId) {
        try {
            if (this.props.updateActionState) {
                this.props.updateActionState({ resId: resId || false });
            } else {
                router.pushState({ resId: resId || undefined });
            }
        } catch {
            // URL sync is best effort; the screen state stays correct.
        }
    }

    _rememberComposeDraft(id) {
        try {
            if (id) {
                browser.sessionStorage.setItem(COMPOSE_STORAGE_KEY, String(id));
            } else {
                browser.sessionStorage.removeItem(COMPOSE_STORAGE_KEY);
            }
        } catch {
            // ignore storage errors
        }
    }

    _rememberedComposeDraft() {
        try {
            return Number(browser.sessionStorage.getItem(COMPOSE_STORAGE_KEY) || 0) || null;
        } catch {
            return null;
        }
    }

    // ------------------------------------------------------------------
    // Sidebar
    // ------------------------------------------------------------------
    toggleSidebar() {
        const isTablet = window.innerWidth >= 768 && window.innerWidth < 1280;
        if (isTablet) {
            this.state.sidebarExpanded = !this.state.sidebarExpanded;
        } else {
            this.state.mobileNavOpen = !this.state.mobileNavOpen;
        }
    }

    closeMobileNav() {
        this.state.mobileNavOpen = false;
    }

    goHome() {
        this.action.doAction("tp_web_home.action_home", { clearBreadcrumbs: true });
    }

    openMinutesWorkspace() {
        this.state.mobileNavOpen = false;
        this.action.doAction("tp_digital_office.action_meeting_minutes", { clearBreadcrumbs: true });
    }

    // ------------------------------------------------------------------
    // Realtime bus (signals + ids only)
    // ------------------------------------------------------------------
    async _onBusEvent(payload) {
        if (!payload || !payload.type) {
            return;
        }
        const kind = payload.type;
        if (kind.startsWith("grant_") && this.state.viewMode === "compose") {
            try {
                await this._loadComposeContext();
            } catch {
                // authority refresh failure: the server re-checks on save/publish
            }
        }
        if (this.state.viewMode === "list") {
            await this._refreshCurrentSubtab({ silent: true });
        } else if (this.state.viewMode === "detail" && this.state.detail?.id === payload.announcement_id) {
            if (kind === "announcement_revised" || kind === "announcement_revoked") {
                this.state.detailStaleBanner = true;
                if (kind === "announcement_revoked" && !this.state.reviseBoxOpen) {
                    await this.openDetail(this.state.detail.id, { skipRoute: true, skipMarkSeen: true, keepScroll: true });
                }
            } else if (kind === "announcement_acked" && this.state.detail.can_view_tracking) {
                await this._loadTracking({ silent: true });
            }
        } else if (this.state.viewMode !== "list") {
            this._loadList({ silent: true });
        }
    }

    // ------------------------------------------------------------------
    // Subtabs & list loading
    // ------------------------------------------------------------------
    async switchSubtab(targetSubtab) {
        if (this.state.viewMode === "compose") {
            if (!(await this._confirmLeaveCompose())) {
                return;
            }
            this._leaveCompose();
        }
        if (this.state.viewMode === "detail" && this._reviseUnsaved() && !(await this._confirmLeave(this._reviseLeaveMessage()))) {
            return;
        }
        this._closeRevise();
        this.state.subtab = targetSubtab;
        this.state.viewMode = "list";
        this.state.detail = null;
        this.state.page = 1;
        this.state.grantPage = 1;
        this._savedScroll = 0;
        this._saveListState(0);
        this._setRouteResId(false);
        await this._refreshCurrentSubtab();
    }

    async _refreshCurrentSubtab(opts = {}) {
        if (this.state.subtab === "grants") {
            await this._loadGrants(opts);
        } else {
            await this._loadList(opts);
        }
    }

    async _loadList(opts = {}) {
        if (!opts.silent) {
            this.state.loading = true;
        }
        this.state.loadError = null;
        try {
            const f = this.state.filters;
            const res = await this.orm.call("tp.announcement", "tp_announcement_list_data", [{
                mode: this.state.subtab === "grants" ? "my" : this.state.subtab,
                search: f.search,
                read_state: this.state.subtab === "my" ? f.read_state : "all",
                ack_state: f.ack_state,
                category: f.category,
                priority: f.priority,
                status: f.status,
                issuer_id: Number(f.issuer_id || 0),
                date_from: this.dateRangeError() ? "" : f.date_from,
                date_to: this.dateRangeError() ? "" : f.date_to,
                page: this.state.page,
                page_size: this.state.pageSize,
            }]);
            this.state.items = res.items || [];
            this.state.total = res.total || 0;
            this.state.page = res.page || 1;
            this.state.unreadCount = res.unread_count || 0;
            this.state.needAckCount = res.need_ack_count || 0;
            this.state.canShowSentTab = Boolean(res.can_show_sent_tab);
            if (res.authority) {
                this.state.authority = res.authority;
            }
            if (res.filter_options) {
                this.state.filterOptions = res.filter_options;
            }
            if ((this.state.subtab === "all" && !this.state.authority.can_manage_all)
                || (this.state.subtab === "sent" && !this.state.canShowSentTab)) {
                this.state.subtab = "my";
                this._saveListState();
                await this._loadList({ silent: true });
                return;
            }
            if (this._presetOpenId) {
                const openId = this._presetOpenId;
                this._presetOpenId = null;
                await this.openDetail(openId);
            }
        } catch (err) {
            this.state.loadError = saveError(err, { verb: "tải danh sách thông báo", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    onRowClick(ev, item) {
        if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button === 1) {
            return; // let the browser open the detail URL in a new tab
        }
        ev.preventDefault();
        this.openDetail(item.id);
    }

    rowHref(item) {
        return `/app/van-phong-so/thong-bao/${item.id}`;
    }

    // ------------------------------------------------------------------
    // Compose: context, recipients, editor, honest save state
    // ------------------------------------------------------------------
    async _loadComposeContext() {
        const ctx = await this.orm.call("tp.announcement", "tp_announcement_compose_context", []);
        this.state.composeCtx = ctx;
        if (ctx?.authority) {
            this.state.authority = ctx.authority;
        }
        return ctx;
    }

    openNewCompose() {
        return this.openCompose(null);
    }

    editDraftFromDetail() {
        if (this.state.detail?.id) {
            return this.openCompose(this.state.detail.id);
        }
    }

    async openCompose(draftId = null, opts = {}) {
        const id = Number(draftId) > 0 ? Number(draftId) : 0;
        if (this.state.viewMode === "list") {
            this._savedScroll = this._currentScroll();
            this._saveListState(this._savedScroll);
        }
        this.state.loading = true;
        this.state.loadError = null;
        this.state.formErrors = [];
        this.state.formServerError = null;
        this.state.formAttempt = 0;
        this.state.previewOpen = false;
        this.state.previewData = null;
        this.state.publishConfirm = null;
        this.state.recipientInfo = null;
        this.state.recipientInfoError = "";
        this.state.recipientListOpen = false;
        this.state.userSearchQuery = "";
        this.state.userCandidates = [];
        this.state.deptQuery = "";
        this.state.publishToken = uuid();
        this.state.draftToken = uuid();
        this.state.lastSavedAt = "";

        let ctx;
        try {
            ctx = await this._loadComposeContext();
        } catch (err) {
            this.state.loadError = saveError(err, { verb: "mở trang soạn thông báo", write: false });
            this.state.loading = false;
            return;
        }
        const auth = ctx?.authority || this.state.authority;
        let attachments = [];
        let form = emptyAnnForm();
        if (id) {
            try {
                const d = await this.orm.call("tp.announcement", "tp_announcement_detail_data", [id]);
                if (d.state !== "draft") {
                    this.state.loading = false;
                    this._rememberComposeDraft(0);
                    await this.openDetail(d.id, { skipRoute: opts.skipRoute });
                    return;
                }
                form = {
                    id: d.id,
                    name: d.name || "",
                    category: d.category || "general",
                    priority: d.priority || "normal",
                    audience_scope: d.audience_scope || "users",
                    target_user_ids: [...(d.target_user_ids || [])],
                    selected_users: [...(d.target_users || [])],
                    target_department_ids: [...(d.target_department_ids || [])],
                    include_child_depts: Boolean(d.include_child_depts),
                    body: d.body || "",
                    body_html: d.body_html || "",
                    require_ack: Boolean(d.require_ack),
                    ack_deadline_iso: d.ack_deadline_iso || "",
                };
                attachments = d.attachments || [];
                this.state.lastSavedAt = d.last_revised_at || "";
            } catch (err) {
                this.state.formServerError = saveError(err, { verb: "mở bản nháp", write: false });
            }
        } else if (!auth.allow_users) {
            form.audience_scope = auth.allow_departments ? "departments" : auth.allow_company ? "company" : "users";
        }
        this.state.annForm = form;
        this.composeQueue.reset({ limits: ctx?.limits, attachments, targetId: form.id });
        this.state.savedSignature = this._formSignature();
        this.state.composeKey += 1;
        this.state.viewMode = "compose";
        this.state.loading = false;
        this._rememberComposeDraft(form.id);
        this._setRouteResId("new");
        this._scrollTo(0);
        if (auth.allow_users) {
            this.searchRecipientCandidates("");
        }
        this._scheduleRecipientInfo(0);
    }

    _formSignature() {
        const f = this.state.annForm;
        return JSON.stringify([
            (f.name || "").trim(),
            f.category,
            f.priority,
            f.audience_scope,
            [...f.target_user_ids].sort((a, b) => a - b),
            [...f.target_department_ids].sort((a, b) => a - b),
            Boolean(f.include_child_depts),
            f.body_html || "",
            Boolean(f.require_ack),
            f.require_ack ? f.ack_deadline_iso || "" : "",
        ]);
    }

    isComposeDirty() {
        return this._formSignature() !== this.state.savedSignature;
    }

    _composeUnsaved() {
        return this.state.viewMode === "compose" && (this.isComposeDirty() || this.composeQueue.hasUnsaved());
    }

    _composeLeaveMessage() {
        const c = this.composeQueue.counts();
        const parts = [];
        if (this.isComposeDirty()) {
            parts.push("nội dung chưa lưu");
        }
        if (c.queued + c.uploading) {
            parts.push(`${c.queued + c.uploading} tệp chưa tải lên máy chủ`);
        }
        if (c.failed) {
            parts.push(`${c.failed} tệp tải thất bại`);
        }
        const kept = c.done ? ` ${c.done} tệp đã tải lên vẫn nằm trong bản nháp.` : "";
        return `Bạn còn ${parts.join(", ")}. Nếu rời trang, phần này sẽ mất.${kept}`;
    }

    async _confirmLeaveCompose() {
        if (!this._composeUnsaved()) {
            return true;
        }
        return this._confirmLeave(this._composeLeaveMessage(), {
            title: "Rời trang soạn thông báo?",
            confirmLabel: "Rời trang, bỏ thay đổi",
            cancelLabel: "Ở lại soạn tiếp",
        });
    }

    _leaveCompose() {
        browser.clearTimeout(this._autoSaveTimer);
        browser.clearTimeout(this._recipTimer);
        this.composeQueue.reset();
        this.state.savedSignature = this._formSignature();
        this.state.publishConfirm = null;
        this.state.previewOpen = false;
        this._rememberComposeDraft(0);
    }

    saveStatus() {
        const c = this.composeQueue.counts();
        if (this.state.publishing && this.state.publishStep) {
            return { tone: "busy", text: this.state.publishStep };
        }
        if (this.state.saving) {
            return { tone: "busy", text: "Đang lưu bản nháp…" };
        }
        if (c.uploading) {
            return { tone: "busy", text: `Đang tải ${c.uploading} tệp lên máy chủ…` };
        }
        if (c.failed) {
            return { tone: "error", text: `${c.failed} tệp tải thất bại: bấm Thử lại hoặc Bỏ tệp` };
        }
        if (c.queued && !this.state.annForm.id) {
            return { tone: "warn", text: `${c.queued} tệp chỉ có trong trình duyệt, chưa lưu` };
        }
        if (c.queued) {
            return { tone: "warn", text: `${c.queued} tệp chờ tải` };
        }
        if (this.isComposeDirty()) {
            return { tone: "warn", text: this.state.annForm.id ? "Có thay đổi chưa lưu" : "Chưa lưu" };
        }
        if (this.state.annForm.id) {
            return { tone: "ok", text: this.state.lastSavedAt ? `Đã lưu bản nháp lúc ${this.state.lastSavedAt}` : "Đã lưu bản nháp" };
        }
        return { tone: "muted", text: "Chưa có nội dung" };
    }

    composeWaitingHint() {
        const c = this.composeQueue.counts();
        if (!c.queued || this.state.annForm.id) {
            return "";
        }
        return `${c.queued} tệp đang chờ trong trình duyệt. Tệp sẽ tự tải lên ngay khi có tiêu đề và nội dung (hoặc khi bạn bấm Lưu nháp).`;
    }

    setAnnField(key, value) {
        this.state.annForm[key] = value;
        if (["audience_scope", "include_child_depts"].includes(key)) {
            this._scheduleRecipientInfo();
        }
        if (key === "name") {
            this._maybeAutoSaveForFiles();
        }
    }

    onBodyChange(html, text) {
        this.state.annForm.body_html = html;
        this.state.annForm.body = text;
        this._maybeAutoSaveForFiles();
    }

    onReviseBodyChange(html, text) {
        this.state.reviseForm.body_html = html;
        this.state.reviseForm.body = text;
    }

    _draftReady() {
        const f = this.state.annForm;
        return Boolean((f.name || "").trim() && (f.body || "").trim() && this.state.authority.can_publish);
    }

    /** Files chosen before the draft existed: create the draft as soon as it can be saved. */
    _maybeAutoSaveForFiles() {
        browser.clearTimeout(this._autoSaveTimer);
        if (this.state.annForm.id || !this.composeQueue.counts().queued || !this._draftReady()) {
            return;
        }
        this._autoSaveTimer = browser.setTimeout(() => this.saveDraft({ auto: true }), 1200);
    }

    onComposeFilesAdded() {
        if (!this.state.annForm.id && this._draftReady()) {
            this.saveDraft({ auto: true });
        }
    }

    selectComposeScope(scope) {
        this.setAnnField("audience_scope", scope);
        if (scope !== "departments") {
            this.state.annForm.include_child_depts = false;
        }
        this.state.recipientListOpen = false;
    }

    async onUserSearchInput(ev) {
        const q = ev.target.value || "";
        this.state.userSearchQuery = q;
        browser.clearTimeout(this._userSearchTimer);
        this._userSearchTimer = browser.setTimeout(() => this.searchRecipientCandidates(q), 250);
    }

    async searchRecipientCandidates(query) {
        this.state.userSearching = true;
        try {
            const res = await this.orm.call("tp.announcement", "tp_search_recipient_candidates", [query || "", false, 30]);
            if ((this.state.userSearchQuery || "") === (query || "")) {
                this.state.userCandidates = res.items || [];
            }
        } catch {
            this.state.userCandidates = [];
        } finally {
            this.state.userSearching = false;
        }
    }

    addRecipientUser(cand) {
        const f = this.state.annForm;
        if (f.target_user_ids.includes(cand.user_id)) {
            this.removeRecipientUser(cand.user_id);
            return;
        }
        f.target_user_ids.push(cand.user_id);
        f.selected_users.push({ ...cand });
        this._scheduleRecipientInfo();
    }

    removeRecipientUser(uid) {
        const f = this.state.annForm;
        f.target_user_ids = f.target_user_ids.filter((id) => id !== uid);
        f.selected_users = f.selected_users.filter((u) => u.user_id !== uid);
        this._scheduleRecipientInfo();
    }

    filteredDepartments() {
        const q = (this.state.deptQuery || "").trim().toLowerCase();
        const all = this.state.composeCtx?.departments || [];
        return q ? all.filter((d) => (d.name || "").toLowerCase().includes(q)) : all;
    }

    selectedDepartments() {
        const ids = new Set(this.state.annForm.target_department_ids);
        return (this.state.composeCtx?.departments || []).filter((d) => ids.has(d.id));
    }

    toggleTargetDept(deptId) {
        const ids = this.state.annForm.target_department_ids;
        const idx = ids.indexOf(deptId);
        if (idx >= 0) {
            ids.splice(idx, 1);
        } else {
            ids.push(deptId);
        }
        if (!this.selectedDeptsHaveChildren()) {
            this.state.annForm.include_child_depts = false;
        }
        this._scheduleRecipientInfo();
    }

    selectedDeptsHaveChildren() {
        return this.selectedDepartments().some((d) => d.has_children);
    }

    selectedChildDeptNames() {
        const names = [];
        for (const d of this.selectedDepartments()) {
            for (const c of d.child_names || []) {
                names.push(c);
            }
        }
        return names;
    }

    _scopePayload() {
        const f = this.state.annForm;
        return {
            audience_scope: f.audience_scope,
            target_user_ids: [...f.target_user_ids],
            target_department_ids: [...f.target_department_ids],
            include_child_depts: Boolean(f.include_child_depts),
        };
    }

    _scheduleRecipientInfo(delay = 450) {
        browser.clearTimeout(this._recipTimer);
        this._recipTimer = browser.setTimeout(() => this._loadRecipientInfo(), delay);
    }

    async _loadRecipientInfo() {
        const f = this.state.annForm;
        if (this.state.viewMode !== "compose") {
            return;
        }
        if ((f.audience_scope === "users" && !f.target_user_ids.length)
            || (f.audience_scope === "departments" && !f.target_department_ids.length)) {
            this._recipSeq += 1;
            this.state.recipientInfo = null;
            this.state.recipientInfoError = "";
            this.state.recipientInfoLoading = false;
            return;
        }
        const seq = ++this._recipSeq;
        this.state.recipientInfoLoading = true;
        try {
            const res = await this.orm.call("tp.announcement", "tp_preview_recipients", [this._scopePayload()]);
            if (seq === this._recipSeq) {
                this.state.recipientInfo = res;
                this.state.recipientInfoError = "";
            }
        } catch (err) {
            if (seq === this._recipSeq) {
                this.state.recipientInfo = null;
                this.state.recipientInfoError = saveError(err, { verb: "tính danh sách người nhận", write: false }).message;
            }
        } finally {
            if (seq === this._recipSeq) {
                this.state.recipientInfoLoading = false;
            }
        }
    }

    toggleRecipientList() {
        this.state.recipientListOpen = !this.state.recipientListOpen;
    }

    _validateAnnForm(forPublish = false) {
        const f = this.state.annForm;
        const errors = [];
        if (!(f.name || "").trim()) {
            errors.push({ id: "tp_ann_title", label: "Tiêu đề thông báo", location: "Nội dung", message: "Vui lòng nhập tiêu đề thông báo." });
        } else if (f.name.trim().length > 250) {
            errors.push({ id: "tp_ann_title", label: "Tiêu đề thông báo", location: "Nội dung", message: "Tiêu đề tối đa 250 ký tự." });
        }
        if (!(f.body || "").trim()) {
            errors.push({ id: "tp_ann_rich_editor", label: "Nội dung thông báo", location: "Nội dung", message: "Vui lòng nhập nội dung thông báo." });
        }
        if (forPublish) {
            if (f.audience_scope === "users" && !f.target_user_ids.length) {
                errors.push({ id: "tp_ann_user_search", label: "Người nhận", location: "Người nhận", message: "Chọn ít nhất 1 người nhận khi gửi theo Cá nhân." });
            }
            if (f.audience_scope === "departments" && !f.target_department_ids.length) {
                errors.push({ id: "tp_ann_dept_search", label: "Phòng ban nhận", location: "Người nhận", message: "Chọn ít nhất 1 phòng ban khi gửi theo Phòng ban." });
            }
            if (f.require_ack && f.ack_deadline_iso) {
                const dt = new Date(f.ack_deadline_iso);
                if (Number.isNaN(dt.getTime()) || dt.getTime() <= Date.now()) {
                    errors.push({ id: "tp_ann_ack_deadline", label: "Hạn xác nhận", location: "Xác nhận đã đọc", message: "Hạn xác nhận phải là thời điểm trong tương lai." });
                }
            }
        }
        return errors;
    }

    fieldError(id) {
        const hit = (this.state.formErrors || []).find((e) => e.id === id);
        return hit ? hit.message : "";
    }

    _payload() {
        const f = this.state.annForm;
        return {
            id: f.id || 0,
            draft_token: f.id ? undefined : this.state.draftToken,
            name: (f.name || "").trim(),
            category: f.category,
            priority: f.priority,
            ...this._scopePayload(),
            body: f.body,
            body_html: f.body_html,
            require_ack: Boolean(f.require_ack),
            ack_deadline: f.require_ack && f.ack_deadline_iso ? f.ack_deadline_iso : false,
        };
    }

    /** Save the draft (idempotent by draft_token); starts uploads of files waiting in the browser. */
    async saveDraft({ auto = false, silent = false } = {}) {
        // `auto` = background save for queued files (never while publishing);
        // `silent` = step of the publish flow (no toast, errors still shown).
        if (this.state.saving || (auto && this.state.publishing)) {
            return false;
        }
        browser.clearTimeout(this._autoSaveTimer);
        const errors = this._validateAnnForm(false);
        if (errors.length) {
            if (!auto) {
                this.state.formErrors = errors;
                this.state.formServerError = null;
                this.state.formAttempt += 1;
            }
            return false;
        }
        if (!auto) {
            this.state.formErrors = [];
            this.state.formServerError = null;
        }
        this.state.saving = true;
        const signature = this._formSignature();
        try {
            const res = await this.orm.call("tp.announcement", "tp_save_announcement", [this._payload(), false]);
            this.state.annForm.id = res.id;
            this.state.savedSignature = signature;
            this.state.lastSavedAt = res.saved_at || "";
            this._rememberComposeDraft(res.id);
            this.composeQueue.setTarget(res.id);
            if (!auto && !silent) {
                const c = this.composeQueue.counts();
                const pending = c.queued + c.uploading;
                this.notification.add(
                    pending ? `Đã lưu nội dung bản nháp. Còn ${pending} tệp đang tải lên.` : "Đã lưu bản nháp.",
                    { type: pending ? "info" : "success" }
                );
            }
            return true;
        } catch (err) {
            this.state.formServerError = saveError(err, { verb: "lưu bản nháp" });
            this.state.formAttempt += 1;
            return false;
        } finally {
            this.state.saving = false;
        }
    }

    async openPreview() {
        this.state.previewOpen = true;
        this.state.previewLoading = true;
        this.state.previewData = null;
        const f = this.state.annForm;
        try {
            this.state.previewData = await this.orm.call("tp.announcement", "tp_announcement_render_preview", [{
                ...this._scopePayload(),
                body: f.body,
                body_html: f.body_html,
            }]);
        } catch (err) {
            this.state.previewData = { error: saveError(err, { verb: "tạo bản xem trước", write: false }).message };
        } finally {
            this.state.previewLoading = false;
        }
    }

    closePreview() {
        this.state.previewOpen = false;
    }

    previewPendingFiles() {
        return this.composeQueue.state.items.filter((i) => i.status !== "done" && i.status !== "canceled");
    }

    categoryLabel(key) {
        return this.labelOf(this.state.composeCtx?.categories || this.state.filterOptions.categories, key);
    }

    /** Validate → save draft → upload all → server check → confirmation dialog. */
    async publishAnnouncement() {
        if (this.state.publishing || this.state.saving) {
            return;
        }
        const errors = this._validateAnnForm(true);
        const c = this.composeQueue.counts();
        if (c.failed) {
            errors.push({ id: "tp_ann_files", label: "Tài liệu đính kèm", location: "Tài liệu đính kèm", message: `Còn ${c.failed} tệp tải thất bại. Bấm Thử lại hoặc Bỏ tệp trước khi phát.` });
        }
        this.state.formErrors = errors;
        this.state.formServerError = null;
        this.state.formAttempt += 1;
        if (errors.length) {
            return;
        }
        this.state.publishing = true;
        try {
            this.state.publishStep = "Đang lưu bản nháp…";
            if (!this.state.annForm.id || this.isComposeDirty()) {
                if (!(await this.saveDraft({ silent: true }))) {
                    if (!this.state.formServerError) {
                        this.state.formServerError = { title: "Chưa lưu được bản nháp", message: "Kiểm tra lại thông tin rồi thử phát lại." };
                        this.state.formAttempt += 1;
                    }
                    return;
                }
            }
            this.composeQueue.setTarget(this.state.annForm.id);
            this.state.publishStep = "Đang tải tệp đính kèm…";
            await this.composeQueue.whenIdle();
            const after = this.composeQueue.counts();
            if (after.failed || after.queued || after.uploading) {
                this.state.formErrors = [{ id: "tp_ann_files", label: "Tài liệu đính kèm", location: "Tài liệu đính kèm", message: `Chưa phát: ${after.failed || after.queued + after.uploading} tệp chưa tải lên được. Thử lại hoặc bỏ tệp đó.` }];
                this.state.formAttempt += 1;
                return;
            }
            this.state.publishStep = "Máy chủ đang kiểm tra tệp và người nhận…";
            const ids = this.composeQueue.doneIds();
            const check = await this.orm.call("tp.announcement", "tp_announcement_publish_check", [this.state.annForm.id, ids]);
            this.state.publishConfirm = { ...check, expectedIds: ids, drift: false, error: null };
        } catch (err) {
            this.state.formServerError = saveError(err, { verb: "kiểm tra trước khi phát" });
            this.state.formAttempt += 1;
        } finally {
            this.state.publishing = false;
            this.state.publishStep = "";
        }
    }

    closePublishConfirm() {
        if (!this.state.publishing) {
            this.state.publishConfirm = null;
        }
    }

    async confirmPublish() {
        const pc = this.state.publishConfirm;
        if (!pc || this.state.publishing) {
            return;
        }
        this.state.publishing = true;
        this.state.publishStep = "Đang phát thông báo…";
        pc.error = null;
        try {
            const res = await this.orm.call("tp.announcement", "tp_save_announcement", [{
                ...this._payload(),
                publish_token: this.state.publishToken,
                expected_signature: pc.preview.signature,
                confirm_drift: Boolean(pc.drift),
                expected_attachment_ids: pc.expectedIds,
            }, true]);
            if (res.drift_detected) {
                pc.preview = res.preview;
                pc.drift = true;
                return;
            }
            const count = res.recipient_count ?? pc.preview.recipient_count;
            const files = res.attachment_count ?? pc.attachment_count;
            this.state.publishConfirm = null;
            this.composeQueue.reset();
            this.state.savedSignature = this._formSignature();
            this._rememberComposeDraft(0);
            // No nested template literal: the asset minifier mangles them.
            const filePart = files ? " kèm " + files + " tệp" : "";
            this.notification.add(`Đã phát thông báo tới ${count} người${filePart}.`, {
                type: "success",
            });
            this.state.subtab = "sent";
            this._saveListState(0);
            await this.openDetail(res.id);
        } catch (err) {
            pc.error = saveError(err, { verb: "phát thông báo" });
        } finally {
            this.state.publishing = false;
            this.state.publishStep = "";
        }
    }

    // ------------------------------------------------------------------
    // Detail, seen vs ack
    // ------------------------------------------------------------------
    async openDetail(annId, opts = {}) {
        if (this.state.viewMode === "list") {
            this._savedScroll = this._currentScroll();
            this._saveListState(this._savedScroll);
        }
        const keepY = opts.keepScroll ? this._currentScroll() : 0;
        this.state.loading = !opts.silent;
        this.state.loadError = null;
        this.state.detailStaleBanner = false;
        this.state.revokeBoxOpen = false;
        this._closeRevise();
        this.state.trackingFilters = emptyTrackingFilters();
        this.state.trackingPage = 1;
        try {
            const detail = await this.orm.call("tp.announcement", "tp_announcement_detail_data", [Number(annId)]);
            this.state.detail = detail;
            this.state.viewMode = "detail";
            this._setRouteResId(detail.id);
            if (detail.can_view_tracking && detail.state !== "draft") {
                await this._loadTracking({ silent: true });
            } else {
                this.state.tracking = null;
            }
            this._scrollTo(keepY);
            // "Đã xem" is recorded only after the content was fetched and rendered for a recipient.
            if (!opts.skipMarkSeen && detail.is_recipient && detail.state === "published" && detail.is_unread) {
                browser.setTimeout(() => this._markSeenAfterRender(detail.id, detail.version), 60);
            }
        } catch (err) {
            this.state.loadError = saveError(err, { verb: "mở chi tiết thông báo", write: false });
            this.state.viewMode = "list";
        } finally {
            this.state.loading = false;
        }
    }

    async _markSeenAfterRender(annId, expectedVersion) {
        if (this.state.viewMode !== "detail" || this.state.detail?.id !== annId) {
            return;
        }
        const key = `${annId}:${expectedVersion}`;
        if (this._seenPendingId === key) {
            return;
        }
        this._seenPendingId = key;
        try {
            const res = await this.orm.call("tp.announcement", "tp_mark_announcement_seen", [annId]);
            if (res.ok && res.recipient && this.state.detail?.id === annId) {
                this.state.detail.is_unread = false;
                this.state.detail.is_seen = true;
                this.state.detail.seen_at = res.last_seen_at || res.first_seen_at;
                await this._loadList({ silent: true });
            }
        } catch {
            // never fake the seen state on failure
        } finally {
            this._seenPendingId = null;
        }
    }

    async reloadDetailNow() {
        if (this.state.detail?.id) {
            await this.openDetail(this.state.detail.id, { skipRoute: true });
        }
    }

    async backToList() {
        if (this.state.viewMode === "compose") {
            if (!(await this._confirmLeaveCompose())) {
                return;
            }
            this._leaveCompose();
        } else if (this._reviseUnsaved() && !(await this._confirmLeave(this._reviseLeaveMessage()))) {
            return;
        }
        this._closeRevise();
        this.state.viewMode = "list";
        this.state.detail = null;
        this.state.revokeBoxOpen = false;
        this._setRouteResId(false);
        await this._refreshCurrentSubtab();
        this._restoreScroll();
    }

    async acknowledgeDetail() {
        const d = this.state.detail;
        if (!d || this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.announcement", "tp_acknowledge_announcement", [d.id, uuid()]);
            if (res.ok) {
                d.is_acked = true;
                d.need_ack = false;
                d.is_unread = false;
                d.is_seen = true;
                d.acked_at = res.acked_at;
                this.notification.add("Đã xác nhận đọc thông báo.", { type: "success" });
                await this._loadList({ silent: true });
            }
        } catch (err) {
            this.notification.add(saveError(err, { verb: "xác nhận đã đọc" }).message, { type: "warning" });
        } finally {
            this.state.busy = false;
        }
    }

    publishFromDetail() {
        // Same safe flow as the composer (file + recipient check and confirmation).
        return this.openCompose(this.state.detail?.id);
    }

    async deleteDraft() {
        const d = this.state.detail;
        if (!d || d.state !== "draft" || this.state.busy) {
            return;
        }
        const ok = await this._confirmLeave(`Xóa bản nháp "${d.name}" và ${d.attachments.length} tệp đính kèm? Thao tác này không thể hoàn tác.`, {
            title: "Xóa bản nháp?",
            confirmLabel: "Xóa bản nháp",
            cancelLabel: "Giữ lại",
        });
        if (!ok) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement", "tp_delete_draft", [d.id]);
            this.notification.add("Đã xóa bản nháp thông báo.", { type: "success" });
            await this.backToList();
        } catch (err) {
            this.notification.add(saveError(err, { verb: "xóa bản nháp" }).message, { type: "warning" });
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------------
    // Revise (new version: keep/remove old files, staged new files)
    // ------------------------------------------------------------------
    _reviseUnsaved() {
        return Boolean(this.state.reviseBoxOpen && (this.reviseQueue.state.items.length || this.state.reviseForm.reason.trim()));
    }

    _reviseLeaveMessage() {
        return "Phiên bản mới chưa được phát hành. Nếu rời trang, nội dung đang sửa và tệp mới tải lên cho phiên bản này sẽ bị bỏ.";
    }

    _closeRevise() {
        if (this.state.reviseBoxOpen) {
            this._discardReviseStaged();
        }
        this.state.reviseBoxOpen = false;
    }

    _discardReviseStaged() {
        const q = this.reviseQueue;
        const keys = q.state.items.map((i) => i.key);
        q.abortAll();
        for (const key of keys) {
            q.remove(key).catch(() => {}); // staged rows are also garbage-collected server side
        }
    }

    async toggleReviseBox() {
        const d = this.state.detail;
        if (!d) {
            return;
        }
        if (this.state.reviseBoxOpen) {
            if (this._reviseUnsaved() && !(await this._confirmLeave(this._reviseLeaveMessage(), { title: "Hủy cập nhật phiên bản?", confirmLabel: "Hủy cập nhật", cancelLabel: "Tiếp tục sửa" }))) {
                return;
            }
            this._closeRevise();
            return;
        }
        this.state.revokeBoxOpen = false;
        this.state.reviseErrors = [];
        this.state.reviseServerError = null;
        this.state.reviseAttempt = 0;
        this.state.reviseForm = {
            ...emptyReviseForm(),
            name: d.name || "",
            category: d.category || "general",
            priority: d.priority || "normal",
            body: d.body || "",
            body_html: d.body_html || "",
            require_ack: Boolean(d.require_ack),
            ack_deadline_iso: d.ack_deadline_iso || "",
        };
        this.reviseQueue.reset({ limits: d.limits, targetId: d.id });
        this.state.reviseKey += 1;
        this.state.reviseBoxOpen = true;
        this._scrollTo(0);
    }

    setReviseField(key, value) {
        this.state.reviseForm[key] = value;
    }

    isReviseKept(attId) {
        return !this.state.reviseForm.attachment_remove_ids.includes(attId);
    }

    setReviseKeep(attId, keep) {
        const rem = this.state.reviseForm.attachment_remove_ids;
        const idx = rem.indexOf(attId);
        if (keep && idx >= 0) {
            rem.splice(idx, 1);
        } else if (!keep && idx < 0) {
            rem.push(attId);
        }
    }

    reviseFileSummary() {
        const d = this.state.detail;
        const kept = (d?.attachments || []).filter((a) => this.isReviseKept(a.id));
        const added = this.reviseQueue.doneAttachments();
        const limits = this.reviseQueue.limits;
        const count = kept.length + added.length;
        const bytes = kept.reduce((s, a) => s + (a.file_size || 0), 0) + added.reduce((s, a) => s + (a.file_size || 0), 0);
        let error = "";
        if (count > limits.max_files) {
            error = `Phiên bản mới có ${count} tệp, vượt giới hạn ${limits.max_files} tệp.`;
        } else if (bytes > limits.max_total_bytes) {
            error = `Tổng dung lượng ${formatBytes(bytes)} vượt giới hạn ${formatBytes(limits.max_total_bytes)}.`;
        }
        return { kept: kept.length, added: added.length, removed: (d?.attachments || []).length - kept.length, count, bytes, error };
    }

    async submitRevision() {
        const d = this.state.detail;
        const rf = this.state.reviseForm;
        if (!d || this.state.busy) {
            return;
        }
        const errors = [];
        if (!(rf.name || "").trim()) {
            errors.push({ id: "tp_ann_revise_name", label: "Tiêu đề", location: "Phiên bản mới", message: "Tiêu đề không được để trống." });
        }
        if (!(rf.body || "").trim()) {
            errors.push({ id: "tp_ann_revise_body", label: "Nội dung", location: "Phiên bản mới", message: "Nội dung không được để trống." });
        }
        if (!(rf.reason || "").trim()) {
            errors.push({ id: "tp_ann_revise_reason", label: "Lý do cập nhật", location: "Phiên bản mới", message: "Vui lòng nhập lý do cập nhật phiên bản." });
        }
        const q = this.reviseQueue.counts();
        if (q.failed) {
            errors.push({ id: "tp_ann_revise_files", label: "Tệp mới", location: "Phiên bản mới", message: `Còn ${q.failed} tệp tải thất bại. Thử lại hoặc bỏ tệp trước khi phát hành.` });
        }
        const summary = this.reviseFileSummary();
        if (summary.error) {
            errors.push({ id: "tp_ann_revise_files", label: "Tệp đính kèm", location: "Phiên bản mới", message: summary.error });
        }
        this.state.reviseErrors = errors;
        this.state.reviseServerError = null;
        this.state.reviseAttempt += 1;
        if (errors.length) {
            return;
        }
        this.state.busy = true;
        try {
            await this.reviseQueue.whenIdle();
            const after = this.reviseQueue.counts();
            if (after.failed || after.queued || after.uploading) {
                this.state.reviseErrors = [{ id: "tp_ann_revise_files", label: "Tệp mới", location: "Phiên bản mới", message: "Có tệp chưa tải lên được. Thử lại hoặc bỏ tệp đó." }];
                this.state.reviseAttempt += 1;
                return;
            }
            await this.orm.call("tp.announcement", "action_revise_published", [[d.id]], {
                vals: {
                    name: rf.name.trim(),
                    category: rf.category,
                    priority: rf.priority,
                    body: rf.body,
                    body_html: rf.body_html,
                    require_ack: Boolean(rf.require_ack),
                    ack_deadline: rf.require_ack && rf.ack_deadline_iso ? rf.ack_deadline_iso : false,
                    attachment_add_ids: this.reviseQueue.doneIds(),
                    attachment_remove_ids: [...rf.attachment_remove_ids],
                },
                major_reack: Boolean(rf.major_reack),
                reason: rf.reason.trim(),
            });
            this.reviseQueue.reset(); // staged files are now part of the new version
            this.state.reviseBoxOpen = false;
            this.notification.add(`Đã phát hành phiên bản v${d.version + 1}.`, { type: "success" });
            await this.openDetail(d.id, { skipRoute: true, skipMarkSeen: true });
        } catch (err) {
            this.state.reviseServerError = saveError(err, { verb: "cập nhật phiên bản" });
            this.state.reviseAttempt += 1;
        } finally {
            this.state.busy = false;
        }
    }

    toggleRevokeBox() {
        this.state.revokeBoxOpen = !this.state.revokeBoxOpen;
        if (this.state.revokeBoxOpen) {
            this._closeRevise();
        }
        this.state.revokeReason = "";
        this.state.revokeErrors = [];
        this.state.revokeServerError = null;
    }

    async submitRevoke() {
        const d = this.state.detail;
        if (!d || this.state.busy) {
            return;
        }
        const errors = [];
        if (!(this.state.revokeReason || "").trim()) {
            errors.push({ id: "tp_ann_revoke_reason", label: "Lý do thu hồi", location: "Thu hồi thông báo", message: "Bắt buộc nhập lý do khi thu hồi thông báo đã phát hành." });
        }
        this.state.revokeErrors = errors;
        this.state.revokeServerError = null;
        this.state.revokeAttempt += 1;
        if (errors.length) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement", "action_revoke", [[d.id]], { reason: this.state.revokeReason });
            this.notification.add("Đã thu hồi thông báo. Người nhận chỉ còn thấy thông tin thu hồi.", { type: "success" });
            this.state.revokeBoxOpen = false;
            await this.openDetail(d.id, { skipRoute: true });
        } catch (err) {
            this.state.revokeServerError = saveError(err, { verb: "thu hồi thông báo" });
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------------
    // Recipient tracking (issuer/admin only — enforced by the server)
    // ------------------------------------------------------------------
    async _loadTracking(opts = {}) {
        const d = this.state.detail;
        if (!d || !d.can_view_tracking) {
            return;
        }
        if (!opts.silent) {
            this.state.trackingLoading = true;
        }
        try {
            this.state.tracking = await this.orm.call("tp.announcement", "tp_get_recipient_tracking", [
                d.id,
                { ...this.state.trackingFilters, page: this.state.trackingPage, page_size: this.state.trackingPageSize },
            ]);
        } catch {
            this.state.tracking = null;
        } finally {
            this.state.trackingLoading = false;
        }
    }

    onTrackingFilterField(key, value) {
        this.state.trackingFilters[key] = value;
        this.state.trackingPage = 1;
        browser.clearTimeout(this._trackingTimer);
        this._trackingTimer = browser.setTimeout(() => this._loadTracking(), key === "search" ? 300 : 0);
    }

    trackingQuick() {
        const tf = this.state.trackingFilters;
        if (tf.seen_status !== "all") {
            return tf.seen_status;
        }
        if (tf.ack_status !== "all") {
            return tf.ack_status;
        }
        return "all";
    }

    setTrackingQuick(kind) {
        const tf = this.state.trackingFilters;
        const next = this.trackingQuick() === kind ? "all" : kind;
        tf.seen_status = next === "seen" || next === "unseen" ? next : "all";
        tf.ack_status = next === "acked" || next === "unacked" ? next : "all";
        this.state.trackingPage = 1;
        this._loadTracking();
    }

    changeTrackingPage(delta) {
        if (!this.state.tracking) {
            return;
        }
        const maxP = this.totalPages(this.state.tracking.total, this.state.trackingPageSize);
        const next = Math.min(maxP, Math.max(1, this.state.trackingPage + delta));
        if (next !== this.state.trackingPage) {
            this.state.trackingPage = next;
            this._loadTracking();
        }
    }

    // ------------------------------------------------------------------
    // Publish grants (admin only — enforced by the server)
    // ------------------------------------------------------------------
    async _loadGrants(opts = {}) {
        if (!opts.silent) {
            this.state.loading = true;
        }
        this.state.loadError = null;
        try {
            const res = await this.orm.call("tp.announcement.grant", "tp_announcement_grant_list_data", [{
                ...this.state.grantFilters,
                department_id: Number(this.state.grantFilters.department_id || 0),
                page: this.state.grantPage,
                page_size: this.state.grantPageSize,
            }]);
            this.state.grantItems = res.items || [];
            this.state.grantTotal = res.total || 0;
            this.state.grantPage = res.page || 1;
            this.state.grantCounts = res.counts || this.state.grantCounts;
            this.state.grantCompany = res.company || null;
            this.state.grantUserOptions = res.user_options || [];
            this.state.grantDeptOptions = res.department_options || [];
        } catch (err) {
            this.state.loadError = saveError(err, { verb: "tải danh sách quyền phát thông báo", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    onGrantFilterField(key, value) {
        this.state.grantFilters[key] = value;
        this.state.grantPage = 1;
        browser.clearTimeout(this._grantTimer);
        this._grantTimer = browser.setTimeout(() => this._loadGrants({ silent: key === "search" }), key === "search" ? 300 : 0);
    }

    resetGrantFilters() {
        this.state.grantFilters = emptyGrantFilters();
        this.state.grantPage = 1;
        this._loadGrants();
    }

    grantFiltersActive() {
        const g = this.state.grantFilters;
        return Boolean((g.search || "").trim() || g.status !== "all" || g.scope !== "all" || g.department_id !== "0");
    }

    changeGrantPage(delta) {
        const maxP = this.totalPages(this.state.grantTotal, this.state.grantPageSize);
        const next = Math.min(maxP, Math.max(1, this.state.grantPage + delta));
        if (next !== this.state.grantPage) {
            this.state.grantPage = next;
            this._loadGrants();
        }
    }

    grantScopeChips(g) {
        const chips = [];
        if (g.allow_users) {
            chips.push("Cá nhân");
        }
        if (g.allow_departments) {
            chips.push("Phòng ban");
        }
        if (g.allow_company) {
            chips.push("Toàn công ty");
        }
        return chips;
    }

    filteredGrantUsers() {
        const q = (this.state.grantUserQuery || "").trim().toLowerCase();
        const all = this.state.grantUserOptions || [];
        const hits = q
            ? all.filter((u) => `${u.name} ${u.employee_code || ""} ${u.department_name || ""} ${u.login || ""}`.toLowerCase().includes(q))
            : all;
        return hits.slice(0, 50);
    }

    pickGrantUser(user) {
        this.state.grantForm.user_id = String(user.id);
        this.state.grantUserQuery = "";
    }

    grantSelectedUser() {
        const id = Number(this.state.grantForm.user_id || 0);
        return (this.state.grantUserOptions || []).find((u) => u.id === id) || null;
    }

    filteredGrantDepts() {
        const q = (this.state.grantDeptQuery || "").trim().toLowerCase();
        const all = this.state.grantDeptOptions || [];
        return q ? all.filter((d) => (d.name || "").toLowerCase().includes(q)) : all;
    }

    openGrantModal(grant = null) {
        this.state.grantErrors = [];
        this.state.grantServerError = null;
        this.state.grantAttempt = 0;
        this.state.grantUserQuery = "";
        this.state.grantDeptQuery = "";
        if (grant) {
            this.state.grantForm = {
                id: grant.id,
                user_id: String(grant.user_id),
                allow_users: Boolean(grant.allow_users),
                allow_departments: Boolean(grant.allow_departments),
                allow_company: Boolean(grant.allow_company),
                limit_by_department: Boolean(grant.limit_by_department),
                department_ids: [...(grant.department_ids || [])],
                date_start_iso: grant.date_start_iso || nowLocalIsoMinutes(),
                date_end_iso: grant.date_end_iso || "",
                grant_reason: grant.grant_reason || "",
            };
        } else {
            this.state.grantForm = emptyGrantForm();
        }
        this.state.grantModalOpen = true;
    }

    closeGrantModal() {
        this.state.grantModalOpen = false;
    }

    setGrantField(key, value) {
        this.state.grantForm[key] = value;
    }

    toggleGrantDept(deptId) {
        const ids = this.state.grantForm.department_ids;
        const idx = ids.indexOf(deptId);
        if (idx >= 0) {
            ids.splice(idx, 1);
        } else {
            ids.push(deptId);
        }
    }

    async submitGrantModal() {
        if (this.state.busy) {
            return;
        }
        const gf = this.state.grantForm;
        const errors = [];
        if (!Number(gf.user_id)) {
            errors.push({ id: "tp_grant_user_search", label: "Người được cấp", location: "Cấp quyền", message: "Vui lòng chọn tài khoản được cấp quyền." });
        }
        if (!(gf.allow_users || gf.allow_departments || gf.allow_company)) {
            errors.push({ id: "tp_grant_scope_box", label: "Phạm vi cho phép", location: "Cấp quyền", message: "Chọn ít nhất 1 phạm vi: Cá nhân, Phòng ban hoặc Toàn công ty." });
        }
        if (gf.limit_by_department && (gf.allow_users || gf.allow_departments) && !gf.department_ids.length) {
            errors.push({ id: "tp_grant_dept_box", label: "Phòng ban được phép gửi", location: "Cấp quyền", message: "Chọn ít nhất 1 phòng ban khi giới hạn theo phòng ban." });
        }
        if (gf.date_end_iso && gf.date_start_iso && gf.date_end_iso <= gf.date_start_iso) {
            errors.push({ id: "tp_grant_end", label: "Hết hạn lúc", location: "Cấp quyền", message: "Thời điểm hết hạn phải sau thời điểm bắt đầu." });
        }
        if (!(gf.grant_reason || "").trim()) {
            errors.push({ id: "tp_grant_reason", label: "Lý do cấp quyền", location: "Cấp quyền", message: "Vui lòng nhập lý do cấp quyền." });
        }
        this.state.grantErrors = errors;
        this.state.grantServerError = null;
        this.state.grantAttempt += 1;
        if (errors.length) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement.grant", "tp_save_announcement_grant", [{
                id: gf.id || 0,
                user_id: Number(gf.user_id),
                allow_users: Boolean(gf.allow_users),
                allow_departments: Boolean(gf.allow_departments),
                allow_company: Boolean(gf.allow_company),
                limit_by_department: Boolean(gf.limit_by_department),
                department_ids: [...gf.department_ids],
                date_start: gf.date_start_iso || false,
                date_end: gf.date_end_iso || false,
                grant_reason: gf.grant_reason.trim(),
            }]);
            this.notification.add(gf.id ? "Đã cập nhật quyền phát thông báo." : "Đã cấp quyền phát thông báo.", { type: "success" });
            this.state.grantModalOpen = false;
            await this._loadGrants();
        } catch (err) {
            this.state.grantServerError = saveError(err, { verb: "lưu quyền phát thông báo" });
        } finally {
            this.state.busy = false;
        }
    }

    openRevokeGrantModal(grant) {
        this.state.revokeGrantTarget = grant;
        this.state.revokeGrantReason = "";
        this.state.revokeGrantErrors = [];
        this.state.revokeGrantServerError = null;
        this.state.revokeGrantAttempt = 0;
        this.state.revokeGrantModalOpen = true;
    }

    closeRevokeGrantModal() {
        this.state.revokeGrantModalOpen = false;
    }

    async submitRevokeGrant() {
        if (this.state.busy || !this.state.revokeGrantTarget) {
            return;
        }
        const errors = [];
        if (!(this.state.revokeGrantReason || "").trim()) {
            errors.push({ id: "tp_revoke_grant_reason", label: "Lý do thu hồi", location: "Thu hồi quyền", message: "Bắt buộc nhập lý do thu hồi quyền phát thông báo." });
        }
        this.state.revokeGrantErrors = errors;
        this.state.revokeGrantServerError = null;
        this.state.revokeGrantAttempt += 1;
        if (errors.length) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement.grant", "tp_revoke_announcement_grant", [
                this.state.revokeGrantTarget.id,
                this.state.revokeGrantReason.trim(),
            ]);
            this.notification.add("Đã thu hồi quyền phát thông báo. Người này không thể phát mới từ bây giờ.", { type: "success" });
            this.state.revokeGrantModalOpen = false;
            await this._loadGrants();
        } catch (err) {
            this.state.revokeGrantServerError = saveError(err, { verb: "thu hồi quyền phát thông báo" });
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("tp_digital_office.announcements", TpAnnouncementCenter);
