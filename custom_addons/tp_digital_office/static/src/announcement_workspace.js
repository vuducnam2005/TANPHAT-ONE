/** @odoo-module */
import { Component, markup, onMounted, onPatched, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router, routerBus } from "@web/core/browser/router";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

const STATE_STORAGE_KEY = "tp_do_ann_workspace_state_v1";
const PRESET_STORAGE_KEY = "tp_do_ann_preset_v1";

function nowLocalIsoMinutes() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!n) return "0 KB";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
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
    return {
        search: "",
        status: "all",
        scope: "all",
        department_id: "0",
    };
}

function emptyTrackingFilters() {
    return {
        search: "",
        department: "all",
        seen_status: "all",
        ack_status: "all",
    };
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
        attachments: [],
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

export class TpAnnouncementCenter extends Component {
    static template = "tp_digital_office.AnnouncementCenter";
    static components = { InlineErrors };

    setup() {
        this.props = useProps();
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.busService = useService("bus_service");

        this._savedScrollY = 0;
        this._busHandler = null;
        this._routeHandler = null;
        this._seenPendingId = null;
        this._searchTimer = null;
        this._composeSessionKey = "";
        this._composeSessionCounter = 0;

        this.state = proxy({
            mobileNavOpen: false,
            sidebarExpanded: false,
            loading: true,
            busy: false,
            loadError: null,

            // View mode: 'list' | 'compose' | 'detail'
            viewMode: "list",
            subtab: "my", // 'my' | 'sent' | 'all' | 'grants'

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

            // List data
            items: [],
            total: 0,
            page: 1,
            pageSize: 15,
            filters: emptyFilters(),
            filterOptions: { categories: [], priorities: [], issuers: [] },

            // Grants tab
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
            grantErrors: [],
            grantServerError: null,
            grantAttempt: 0,
            revokeGrantModalOpen: false,
            revokeGrantTarget: null,
            revokeGrantReason: "",
            revokeGrantErrors: [],
            revokeGrantServerError: null,
            revokeGrantAttempt: 0,

            // Compose / Preview
            composeCtx: null,
            annForm: emptyAnnForm(),
            formErrors: [],
            formServerError: null,
            formAttempt: 0,
            userSearchQuery: "",
            userCandidates: [],
            userSearching: false,
            previewData: null,
            lastPreviewSignature: "",
            driftConfirmOpen: false,
            driftData: null,
            publishToken: "",
            pendingFileCount: 0,
            uploadErrors: [],

            // Detail & Tracking
            detail: null,
            detailStaleBanner: false,
            tracking: null,
            trackingFilters: emptyTrackingFilters(),
            trackingPage: 1,
            trackingPageSize: 20,
            trackingLoading: false,

            // Revise / Revoke on Detail
            reviseBoxOpen: false,
            reviseForm: {
                name: "",
                category: "general",
                priority: "normal",
                body: "",
                body_html: "",
                require_ack: false,
                ack_deadline_iso: "",
                major_reack: false,
                reason: "",
                attachment_add: [],
                attachment_remove_ids: [],
            },
            reviseErrors: [],
            reviseServerError: null,
            reviseAttempt: 0,

            revokeBoxOpen: false,
            revokeReason: "",
            revokeErrors: [],
            revokeServerError: null,
            revokeAttempt: 0,
        });

        onWillStart(async () => {
            this._restorePersistedPresetOrState();
            const initialTarget = this._extractRouteTarget();
            if (initialTarget.mode === "compose") {
                await this._loadList({ silent: true });
                await this.openCompose(null, { skipRoute: true });
            } else if (initialTarget.mode === "detail" && initialTarget.resId) {
                await this._loadList({ silent: true });
                await this.openDetail(initialTarget.resId, { skipRoute: true });
            } else {
                await this._refreshCurrentSubtab();
            }
        });

        onMounted(() => {
            this._busHandler = (ev) => this._onBusEvent(ev.detail || ev);
            this.busService.subscribe("tp_digital_office/announcement_updated", this._busHandler);

            this._routeHandler = () => {
                this._handleBrowserRouteChange();
            };
            routerBus.addEventListener("ROUTE_CHANGE", this._routeHandler);
            this._syncRichEditorFromState();
        });

        onPatched(() => {
            this._syncRichEditorFromState();
        });

        onWillUnmount(() => {
            if (this._searchTimer) browser.clearTimeout(this._searchTimer);
            if (this._busHandler) {
                this.busService.unsubscribe("tp_digital_office/announcement_updated", this._busHandler);
            }
            if (this._routeHandler) {
                routerBus.removeEventListener("ROUTE_CHANGE", this._routeHandler);
            }
        });
    }

    _syncRichEditorFromState() {
        if (this.state.viewMode !== "compose") {
            this._composeSessionKey = "";
            return;
        }
        const ed = document.getElementById("tp_ann_rich_editor");
        if (!ed) return;
        const targetKey = `${this._composeSessionCounter}:${this.state.annForm.id}`;
        if (this._composeSessionKey !== targetKey) {
            this._composeSessionKey = targetKey;
            ed.innerHTML = this.state.annForm.body_html || "";
        }
    }

    // ------------------------------------------------------------------
    // Formatting & Helpers
    // ------------------------------------------------------------------
    formatSize(bytes) {
        return formatBytes(bytes);
    }

    safeMarkup(htmlStr) {
        return markup(String(htmlStr || ""));
    }

    totalPages(total, size) {
        return Math.max(1, Math.ceil((total || 0) / (size || 15)));
    }

    hasActiveFilters() {
        const f = this.state.filters;
        return Boolean(
            (f.search || "").trim() ||
            f.read_state !== "all" ||
            f.ack_state !== "all" ||
            f.category !== "all" ||
            f.priority !== "all" ||
            f.status !== "all" ||
            f.issuer_id !== "0" ||
            f.date_from ||
            f.date_to
        );
    }

    selectedDeptsHaveChildren() {
        const ctx = this.state.composeCtx;
        if (!ctx || !ctx.departments) return false;
        const selected = new Set(this.state.annForm.target_department_ids);
        return ctx.departments.some((d) => selected.has(d.id) && d.has_children);
    }

    selectedChildDeptNames() {
        const ctx = this.state.composeCtx;
        if (!ctx || !ctx.departments) return [];
        const selected = new Set(this.state.annForm.target_department_ids);
        const names = [];
        for (const d of ctx.departments) {
            if (selected.has(d.id) && d.child_names?.length) {
                for (const c of d.child_names) names.push(c);
            }
        }
        return names;
    }

    // ------------------------------------------------------------------
    // URL & Session Preset Restoration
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
            if (c === "new" || c === "tao-moi") return { mode: "compose", resId: null };
            const n = Number(c);
            if (n > 0) return { mode: "detail", resId: n };
        }
        const path = (browser.location?.pathname || "").replace(/\/+$/, "");
        if (path.endsWith("/thong-bao/tao-moi")) {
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
                if (preset.subtab) this.state.subtab = preset.subtab;
                if (preset.read_state) this.state.filters.read_state = preset.read_state;
                if (preset.ack_state) this.state.filters.ack_state = preset.ack_state;
                if (preset.open_id) {
                    this.state._presetOpenId = Number(preset.open_id);
                }
                this._saveListState();
                return;
            }
            const ctxFilter = this.props?.action?.context?.tp_preset_filter;
            if (ctxFilter && typeof ctxFilter === "object") {
                if (ctxFilter.subtab) this.state.subtab = ctxFilter.subtab;
                if (ctxFilter.read_state) this.state.filters.read_state = ctxFilter.read_state;
                if (ctxFilter.ack_state) this.state.filters.ack_state = ctxFilter.ack_state;
                this._saveListState();
                return;
            }
            const rawSaved = browser.sessionStorage.getItem(STATE_STORAGE_KEY);
            if (rawSaved) {
                const saved = JSON.parse(rawSaved);
                if (saved.subtab) this.state.subtab = saved.subtab;
                if (saved.page) this.state.page = saved.page;
                if (saved.filters) {
                    this.state.filters = { ...emptyFilters(), ...saved.filters };
                }
                if (saved.scrollY) this._savedScrollY = Number(saved.scrollY || 0);
            }
        } catch {
            // ignore corrupted storage
        }
    }

    _saveListState() {
        try {
            browser.sessionStorage.setItem(STATE_STORAGE_KEY, JSON.stringify({
                subtab: this.state.subtab,
                page: this.state.page,
                filters: { ...this.state.filters },
                scrollY: browser.scrollY || this._savedScrollY || 0,
            }));
        } catch {
            // ignore storage errors
        }
    }

    async _handleBrowserRouteChange() {
        const target = this._extractRouteTarget();
        if (target.mode === "detail" && target.resId) {
            if (this.state.viewMode !== "detail" || this.state.detail?.id !== target.resId) {
                await this.openDetail(target.resId, { skipRoute: true });
            }
        } else if (target.mode === "compose") {
            if (this.state.viewMode !== "compose") {
                await this.openCompose(null, { skipRoute: true });
            }
        } else if (this.state.viewMode !== "list") {
            this.state.viewMode = "list";
            this.state.detail = null;
            await this._refreshCurrentSubtab();
            this._restoreScroll();
        }
    }

    _restoreScroll() {
        const y = this._savedScrollY || 0;
        if (y > 0) {
            browser.setTimeout(() => browser.scrollTo(0, y), 30);
        }
    }

    // ------------------------------------------------------------------
    // Sidebar Navigation
    // ------------------------------------------------------------------
    toggleSidebar() {
        const isTablet = typeof window !== "undefined" && window.innerWidth >= 768 && window.innerWidth < 1280;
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
    // Realtime Bus
    // ------------------------------------------------------------------
    async _onBusEvent(payload) {
        if (!payload || !payload.type) return;
        const kind = payload.type;

        if (kind.startsWith("grant_")) {
            // Live grant granted/updated/revoked: update live authority immediately!
            if (this.state.viewMode === "compose") {
                await this._loadComposeContext();
            }
        }

        if (this.state.viewMode === "list") {
            await this._refreshCurrentSubtab({ silent: true });
        } else if (this.state.viewMode === "detail" && this.state.detail?.id === payload.announcement_id) {
            if (kind === "announcement_revised" || kind === "announcement_revoked") {
                this.state.detailStaleBanner = true;
                if (kind === "announcement_revoked") {
                    await this.openDetail(this.state.detail.id, { skipRoute: true, skipMarkSeen: true });
                }
            } else if (kind === "announcement_acked" && this.state.detail.can_view_tracking) {
                await this._loadTracking({ silent: true });
            }
        }

        if (kind === "announcement_revised" && this.state.viewMode === "detail" && this.state.detail?.id === payload.announcement_id) {
            this.state.detailStaleBanner = true;
        }
    }

    // ------------------------------------------------------------------
    // Subtabs & List Loading
    // ------------------------------------------------------------------
    async switchSubtab(targetSubtab) {
        this.state.subtab = targetSubtab;
        this.state.viewMode = "list";
        this.state.detail = null;
        this.state.page = 1;
        this.state.grantPage = 1;
        this._saveListState();
        try {
            router.pushState({ resId: undefined });
        } catch {
            // ignore
        }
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
        if (!opts.silent) this.state.loading = true;
        this.state.loadError = null;
        try {
            const params = {
                mode: this.state.subtab === "grants" ? "my" : this.state.subtab,
                search: this.state.filters.search,
                read_state: this.state.filters.read_state,
                ack_state: this.state.filters.ack_state,
                category: this.state.filters.category,
                priority: this.state.filters.priority,
                status: this.state.filters.status,
                issuer_id: Number(this.state.filters.issuer_id || 0),
                date_from: this.state.filters.date_from,
                date_to: this.state.filters.date_to,
                page: this.state.page,
                page_size: this.state.pageSize,
            };
            const res = await this.orm.call("tp.announcement", "tp_announcement_list_data", [params]);
            this.state.items = res.items || [];
            this.state.total = res.total || 0;
            this.state.page = res.page || 1;
            this.state.unreadCount = res.unread_count || 0;
            this.state.needAckCount = res.need_ack_count || 0;
            this.state.canShowSentTab = Boolean(res.can_show_sent_tab);
            if (res.authority) this.state.authority = res.authority;
            if (res.filter_options) this.state.filterOptions = res.filter_options;

            if (this.state.subtab === "all" && !this.state.authority.can_manage_all) {
                this.state.subtab = "my";
                await this._loadList({ silent: true });
                return;
            }
            if (this.state._presetOpenId) {
                const openId = this.state._presetOpenId;
                this.state._presetOpenId = null;
                await this.openDetail(openId);
            }
        } catch (err) {
            this.state.loadError = saveError(err, { verb: "tải danh sách thông báo", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    onFilterChange(key = null, ev = null) {
        if (key && ev) {
            this.state.filters[key] = ev.target.value;
        }
        this.state.page = 1;
        this._saveListState();
        this._loadList();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value || "";
        if (this._searchTimer) browser.clearTimeout(this._searchTimer);
        this._searchTimer = browser.setTimeout(() => {
            this.state.page = 1;
            this._saveListState();
            this._loadList({ silent: true });
        }, 260);
    }

    onSearchKeyup(ev) {
        if (ev.key === "Enter") {
            if (this._searchTimer) browser.clearTimeout(this._searchTimer);
            this.onFilterChange();
        }
    }

    onRichEditorPaste(ev) {
        const text = ev.clipboardData?.getData("text/plain");
        if (typeof text === "string") {
            ev.preventDefault();
            document.execCommand("insertText", false, text);
            this.syncRichEditor();
        }
    }

    setAnnField(key, value) {
        this.state.annForm[key] = value;
    }

    setReviseField(key, value) {
        this.state.reviseForm[key] = value;
    }

    setGrantField(key, value) {
        this.state.grantForm[key] = value;
    }

    onGrantFilterField(key, value) {
        this.state.grantFilters[key] = value;
        this.onGrantFilterChange();
    }

    onTrackingFilterField(key, value) {
        this.state.trackingFilters[key] = value;
        this.onTrackingFilterChange();
    }

    openNewCompose() {
        this._composeSessionCounter += 1;
        return this.openCompose(null);
    }

    editDraftFromDetail() {
        if (!this.state.detail?.id) return;
        return this.openCompose(this.state.detail.id);
    }

    async removeDraftAttachment(attId) {
        const f = this.state.annForm;
        if (!f.id) return;
        try {
            await this.orm.call("tp.announcement", "tp_remove_draft_attachment", [f.id, attId]);
            f.attachments = f.attachments.filter((a) => a.id !== attId);
        } catch (err) {
            this.state.formServerError = saveError(err, { verb: "gỡ tệp đính kèm" });
        }
    }

    resetFilters() {
        this.state.filters = emptyFilters();
        this.state.page = 1;
        this._saveListState();
        this._loadList();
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
        if (next === this.state.page) return;
        this.state.page = next;
        this._saveListState();
        this._loadList();
    }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value || 15);
        this.state.page = 1;
        this._saveListState();
        this._loadList();
    }

    // ------------------------------------------------------------------
    // Compose, Candidates, Preview & Publish
    // ------------------------------------------------------------------
    async _loadComposeContext() {
        const ctx = await this.orm.call("tp.announcement", "tp_announcement_compose_context", []);
        this.state.composeCtx = ctx;
        if (ctx?.authority) this.state.authority = ctx.authority;
        return ctx;
    }

    async openCompose(draftId = null, opts = {}) {
        const cleanDraftId = typeof draftId === "number" && draftId > 0 ? draftId : (Number.isInteger(Number(draftId)) && Number(draftId) > 0 && typeof draftId !== "object" ? Number(draftId) : null);
        this._composeSessionCounter += 1;
        this.state.formErrors = [];
        this.state.formServerError = null;
        this.state.formAttempt = 0;
        this.state.uploadErrors = [];
        this.state.previewData = null;
        this.state.lastPreviewSignature = "";
        this.state.driftConfirmOpen = false;
        this.state.driftData = null;
        this.state.publishToken = uuid();
        this.state.userSearchQuery = "";
        this.state.userCandidates = [];

        const ctx = await this._loadComposeContext();
        const auth = ctx?.authority || this.state.authority;

        if (cleanDraftId) {
            try {
                const detail = await this.orm.call("tp.announcement", "tp_announcement_detail_data", [cleanDraftId]);
                const candidateRes = auth.allow_users
                    ? await this.orm.call("tp.announcement", "tp_search_recipient_candidates", ["", false, 80])
                    : { items: [] };
                const candMap = new Map((candidateRes.items || []).map((c) => [c.user_id, c]));
                const selUsers = (detail.target_user_ids || []).map((uid) => candMap.get(uid) || {
                    user_id: uid,
                    name: `Người dùng #${uid}`,
                    employee_code: "",
                    department_name: "",
                });
                this.state.annForm = {
                    id: detail.id,
                    name: detail.name || "",
                    category: detail.category || "general",
                    priority: detail.priority || "normal",
                    audience_scope: detail.audience_scope || "users",
                    target_user_ids: [...(detail.target_user_ids || [])],
                    selected_users: selUsers,
                    target_department_ids: [...(detail.target_department_ids || [])],
                    include_child_depts: Boolean(detail.include_child_depts),
                    body: detail.body || "",
                    body_html: detail.body_html || "",
                    require_ack: Boolean(detail.require_ack),
                    ack_deadline_iso: detail.ack_deadline_iso || "",
                    attachments: detail.attachments || [],
                };
            } catch (err) {
                this.state.formServerError = saveError(err, { verb: "mở bản nháp", write: false });
            }
        } else {
            const form = emptyAnnForm();
            if (auth.allow_users) form.audience_scope = "users";
            else if (auth.allow_departments) form.audience_scope = "departments";
            else if (auth.allow_company) form.audience_scope = "company";
            this.state.annForm = form;
        }

        if (auth.allow_users) {
            await this.searchRecipientCandidates("");
        }

        this.state.viewMode = "compose";
        this.state.loading = false;
        if (!opts.skipRoute) {
            try {
                router.pushState({ resId: "new" });
            } catch {
                // ignore
            }
        }
    }

    selectComposeScope(scope) {
        this.state.annForm.audience_scope = scope;
        if (scope !== "departments") {
            this.state.annForm.include_child_depts = false;
        }
        this.state.previewData = null;
        this.state.lastPreviewSignature = "";
    }

    async onUserSearchInput(ev) {
        const q = ev.target.value || "";
        this.state.userSearchQuery = q;
        await this.searchRecipientCandidates(q);
    }

    async searchRecipientCandidates(query) {
        this.state.userSearching = true;
        try {
            const res = await this.orm.call("tp.announcement", "tp_search_recipient_candidates", [query || "", false, 30]);
            this.state.userCandidates = res.items || [];
        } catch {
            this.state.userCandidates = [];
        } finally {
            this.state.userSearching = false;
        }
    }

    addRecipientUser(cand) {
        if (this.state.annForm.target_user_ids.includes(cand.user_id)) return;
        this.state.annForm.target_user_ids.push(cand.user_id);
        this.state.annForm.selected_users.push(cand);
        this.state.previewData = null;
        this.state.lastPreviewSignature = "";
    }

    removeRecipientUser(uid) {
        this.state.annForm.target_user_ids = this.state.annForm.target_user_ids.filter((id) => id !== uid);
        this.state.annForm.selected_users = this.state.annForm.selected_users.filter((u) => u.user_id !== uid);
        this.state.previewData = null;
        this.state.lastPreviewSignature = "";
    }

    toggleTargetDept(deptId) {
        const ids = this.state.annForm.target_department_ids;
        const idx = ids.indexOf(deptId);
        if (idx >= 0) ids.splice(idx, 1);
        else ids.push(deptId);
        if (!this.selectedDeptsHaveChildren()) {
            this.state.annForm.include_child_depts = false;
        }
        this.state.previewData = null;
        this.state.lastPreviewSignature = "";
    }

    applyRichFormat(cmd) {
        const ed = document.getElementById("tp_ann_rich_editor");
        if (!ed) return;
        ed.focus();
        try {
            if (cmd === "createLink") {
                const url = browser.prompt("Nhập đường dẫn (https://...):");
                if (url && /^https?:\/\//i.test(url.trim())) {
                    document.execCommand("createLink", false, url.trim());
                }
            } else {
                document.execCommand(cmd, false, null);
            }
            this.syncRichEditor();
        } catch {
            // ignore browser execCommand errors
        }
    }

    syncRichEditor() {
        const ed = document.getElementById("tp_ann_rich_editor");
        if (!ed) return;
        this.state.annForm.body_html = ed.innerHTML || "";
        this.state.annForm.body = (ed.innerText || "").trim();
    }

    onRichEditorMounted() {
        const ed = document.getElementById("tp_ann_rich_editor");
        if (ed && ed.innerHTML !== (this.state.annForm.body_html || "")) {
            ed.innerHTML = this.state.annForm.body_html || "";
        }
    }

    _validateAnnForm(forPublish = false) {
        this.syncRichEditor();
        const f = this.state.annForm;
        const errors = [];
        if (!(f.name || "").trim()) {
            errors.push({
                id: "tp_ann_title",
                label: "Tiêu đề thông báo",
                location: "Thông tin cơ bản",
                message: "Vui lòng nhập tiêu đề thông báo.",
            });
        }
        if (!(f.body || "").trim()) {
            errors.push({
                id: "tp_ann_rich_editor",
                label: "Nội dung thông báo",
                location: "Nội dung",
                message: "Vui lòng nhập nội dung chi tiết cho thông báo.",
            });
        }
        if (forPublish) {
            if (f.audience_scope === "users" && !f.target_user_ids.length) {
                errors.push({
                    id: "tp_ann_user_picker",
                    label: "Người nhận cá nhân",
                    location: "Phạm vi người nhận",
                    message: "Chọn ít nhất 1 người nhận khi phát theo phạm vi Cá nhân.",
                });
            }
            if (f.audience_scope === "departments" && !f.target_department_ids.length) {
                errors.push({
                    id: "tp_ann_dept_picker",
                    label: "Phòng ban nhận",
                    location: "Phạm vi người nhận",
                    message: "Chọn ít nhất 1 phòng ban khi phát theo phạm vi Phòng ban.",
                });
            }
            if (f.require_ack && f.ack_deadline_iso) {
                const dt = new Date(f.ack_deadline_iso);
                if (Number.isNaN(dt.getTime()) || dt.getTime() <= Date.now()) {
                    errors.push({
                        id: "tp_ann_ack_deadline",
                        label: "Hạn xác nhận",
                        location: "Cài đặt xác nhận",
                        message: "Hạn xác nhận phải là một thời điểm trong tương lai.",
                    });
                }
            }
        }
        return errors;
    }

    async previewRecipients() {
        this.state.formErrors = [];
        this.state.formServerError = null;
        this.state.formAttempt += 1;
        this.state.busy = true;
        try {
            const f = this.state.annForm;
            const res = await this.orm.call("tp.announcement", "tp_preview_recipients", [{
                audience_scope: f.audience_scope,
                target_user_ids: [...f.target_user_ids],
                target_department_ids: [...f.target_department_ids],
                include_child_depts: Boolean(f.include_child_depts),
            }]);
            this.state.previewData = res;
            this.state.lastPreviewSignature = res.signature || "";
        } catch (err) {
            this.state.formServerError = saveError(err, { verb: "xem trước người nhận", write: false });
        } finally {
            this.state.busy = false;
        }
    }

    async saveAnnouncement(publishNow = false, confirmDrift = false) {
        if (this.state.busy) return;
        const errors = this._validateAnnForm(publishNow);
        this.state.formErrors = errors;
        this.state.formServerError = null;
        this.state.formAttempt += 1;
        if (errors.length) return;

        this.state.busy = true;
        try {
            const f = this.state.annForm;
            if (!this.state.publishToken) this.state.publishToken = uuid();
            const payload = {
                id: f.id || 0,
                name: f.name,
                category: f.category,
                priority: f.priority,
                audience_scope: f.audience_scope,
                target_user_ids: [...f.target_user_ids],
                target_department_ids: [...f.target_department_ids],
                include_child_depts: Boolean(f.include_child_depts),
                body: f.body,
                body_html: f.body_html,
                require_ack: Boolean(f.require_ack),
                ack_deadline: f.require_ack && f.ack_deadline_iso ? f.ack_deadline_iso : false,
                publish_token: publishNow ? this.state.publishToken : undefined,
                expected_signature: publishNow ? this.state.lastPreviewSignature : undefined,
                confirm_drift: Boolean(confirmDrift),
            };
            const res = await this.orm.call("tp.announcement", "tp_save_announcement", [payload, Boolean(publishNow)]);
            if (res.drift_detected) {
                this.state.annForm.id = res.id;
                this.state.driftData = res.preview;
                this.state.driftConfirmOpen = true;
                return;
            }
            this.state.driftConfirmOpen = false;
            this.state.annForm.id = res.id;
            if (publishNow) {
                this.notification.add("Đã phát thông báo thành công.", { type: "success" });
                this.state.subtab = "sent";
                await this.openDetail(res.id);
            } else {
                this.notification.add("Đã lưu bản nháp thông báo.", { type: "success" });
            }
        } catch (err) {
            this.state.formServerError = saveError(err, {
                verb: publishNow ? "phát thông báo" : "lưu nháp",
                write: true,
            });
        } finally {
            this.state.busy = false;
        }
    }

    async onDraftAttachmentChange(ev) {
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        if (!files.length) return;

        // Auto-create draft first if needed before uploading attachment
        this.syncRichEditor();
        if (!this.state.annForm.id) {
            const errors = this._validateAnnForm(false);
            this.state.formErrors = errors;
            this.state.formServerError = null;
            this.state.formAttempt += 1;
            if (errors.length) {
                this.state.uploadErrors = ["Vui lòng nhập Tiêu đề và Nội dung trước khi đính kèm tệp."];
                return;
            }
            await this.saveAnnouncement(false);
            if (!this.state.annForm.id) return;
        }

        this.state.uploadErrors = [];
        this.state.pendingFileCount = files.length;
        for (const f of files) {
            const fd = new FormData();
            fd.append("file", f);
            fd.append("res_model", "tp.announcement");
            fd.append("res_id", String(this.state.annForm.id));
            fd.append("csrf_token", odoo.csrf_token);
            try {
                const resp = await fetch("/tp_digital_office/upload_attachment", { method: "POST", body: fd });
                const data = await resp.json();
                if (!resp.ok || !data.ok) {
                    this.state.uploadErrors.push(`${f.name}: ${data.error || "Tải lên thất bại"}`);
                } else {
                    this.state.annForm.attachments.push(data.attachment);
                }
            } catch {
                this.state.uploadErrors.push(`${f.name}: Lỗi kết nối khi tải tệp.`);
            } finally {
                this.state.pendingFileCount = Math.max(0, this.state.pendingFileCount - 1);
            }
        }
    }

    // ------------------------------------------------------------------
    // Detail, Explicit Seen vs Ack, Revise, Revoke, Tracking
    // ------------------------------------------------------------------
    async openDetail(annId, opts = {}) {
        this._savedScrollY = browser.scrollY || 0;
        this._saveListState();
        this.state.loading = !opts.silent;
        this.state.loadError = null;
        this.state.detailStaleBanner = false;
        this.state.reviseBoxOpen = false;
        this.state.revokeBoxOpen = false;
        this.state.trackingFilters = emptyTrackingFilters();
        this.state.trackingPage = 1;

        try {
            const detail = await this.orm.call("tp.announcement", "tp_announcement_detail_data", [Number(annId)]);
            this.state.detail = detail;
            this.state.viewMode = "detail";

            if (!opts.skipRoute) {
                try {
                    router.pushState({ resId: detail.id });
                } catch {
                    // ignore
                }
            }

            if (detail.can_view_tracking) {
                await this._loadTracking({ silent: true });
            } else {
                this.state.tracking = null;
            }

            // Explicitly record "Đã xem" ONLY AFTER detail content is fetched & rendered for recipient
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
        if (this.state.viewMode !== "detail" || this.state.detail?.id !== annId) return;
        if (this._seenPendingId === `${annId}:${expectedVersion}`) return;
        this._seenPendingId = `${annId}:${expectedVersion}`;
        try {
            const res = await this.orm.call("tp.announcement", "tp_mark_announcement_seen", [annId]);
            if (res.ok && res.recipient && this.state.detail?.id === annId) {
                this.state.detail.is_unread = false;
                this.state.detail.is_seen = true;
                this.state.detail.seen_at = res.last_seen_at || res.first_seen_at;
                await this._loadList({ silent: true });
            }
        } catch {
            // Do not fake seen status on failure
        } finally {
            this._seenPendingId = null;
        }
    }

    async reloadDetailNow() {
        if (!this.state.detail?.id) return;
        await this.openDetail(this.state.detail.id, { skipRoute: true });
    }

    async backToList() {
        this.state.viewMode = "list";
        this.state.detail = null;
        this.state.reviseBoxOpen = false;
        this.state.revokeBoxOpen = false;
        try {
            router.pushState({ resId: undefined });
        } catch {
            // ignore
        }
        await this._refreshCurrentSubtab();
        this._restoreScroll();
    }

    async acknowledgeDetail() {
        const d = this.state.detail;
        if (!d || this.state.busy) return;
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

    async publishFromDetail() {
        const d = this.state.detail;
        if (!d || this.state.busy) return;
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.announcement", "action_publish", [[d.id]], {
                publish_token: uuid(),
            });
            if (res.ok) {
                this.notification.add("Đã phát thông báo chính thức.", { type: "success" });
                await this.openDetail(d.id, { skipRoute: true });
            }
        } catch (err) {
            this.notification.add(saveError(err, { verb: "phát thông báo" }).message, { type: "warning" });
        } finally {
            this.state.busy = false;
        }
    }

    async deleteDraft() {
        const d = this.state.detail;
        if (!d || d.state !== "draft" || this.state.busy) return;
        if (!browser.confirm(`Xóa bản nháp "${d.name}"? Thao tác này không thể hoàn tác.`)) return;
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

    toggleReviseBox() {
        const d = this.state.detail;
        if (!d) return;
        this.state.reviseBoxOpen = !this.state.reviseBoxOpen;
        this.state.revokeBoxOpen = false;
        this.state.reviseErrors = [];
        this.state.reviseServerError = null;
        if (this.state.reviseBoxOpen) {
            this.state.reviseForm = {
                name: d.name || "",
                category: d.category || "general",
                priority: d.priority || "normal",
                body: d.body || "",
                body_html: d.body_html || "",
                require_ack: Boolean(d.require_ack),
                ack_deadline_iso: d.ack_deadline_iso || "",
                major_reack: false,
                reason: "",
                attachment_add: [],
                attachment_remove_ids: [],
            };
        }
    }

    toggleReviseRemoveAtt(attId) {
        const rem = this.state.reviseForm.attachment_remove_ids;
        const idx = rem.indexOf(attId);
        if (idx >= 0) rem.splice(idx, 1);
        else rem.push(attId);
    }

    async onReviseAttachmentUpload(ev) {
        const d = this.state.detail;
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        if (!d || !files.length) return;
        for (const f of files) {
            const fd = new FormData();
            fd.append("file", f);
            fd.append("res_model", "tp.announcement.version");
            fd.append("res_id", String(d.id));
            fd.append("csrf_token", odoo.csrf_token);
            try {
                const resp = await fetch("/tp_digital_office/upload_attachment", { method: "POST", body: fd });
                const data = await resp.json();
                if (!resp.ok || !data.ok) {
                    this.state.reviseErrors.push({
                        id: "tp_ann_revise_reason",
                        label: "Tệp đính kèm",
                        location: "Cập nhật phiên bản",
                        message: `${f.name}: ${data.error || "Tải lên thất bại"}`,
                    });
                } else {
                    this.state.reviseForm.attachment_add.push(data.attachment);
                }
            } catch {
                // ignore
            }
        }
    }

    async submitRevision() {
        const d = this.state.detail;
        const rf = this.state.reviseForm;
        if (!d || this.state.busy) return;
        const errors = [];
        if (!(rf.name || "").trim()) {
            errors.push({ id: "tp_ann_revise_name", label: "Tiêu đề", location: "Phiên bản mới", message: "Tiêu đề không được để trống." });
        }
        if (!(rf.body || "").trim()) {
            errors.push({ id: "tp_ann_revise_body", label: "Nội dung", location: "Phiên bản mới", message: "Nội dung không được để trống." });
        }
        if (!(rf.reason || "").trim()) {
            errors.push({ id: "tp_ann_revise_reason", label: "Lý do cập nhật", location: "Phiên bản mới", message: "Vui lòng nhập rõ lý do cập nhật phiên bản." });
        }
        this.state.reviseErrors = errors;
        this.state.reviseServerError = null;
        this.state.reviseAttempt += 1;
        if (errors.length) return;

        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement", "action_revise_published", [[d.id]], {
                vals: {
                    name: rf.name,
                    category: rf.category,
                    priority: rf.priority,
                    body: rf.body,
                    require_ack: Boolean(rf.require_ack),
                    ack_deadline: rf.require_ack && rf.ack_deadline_iso ? rf.ack_deadline_iso : false,
                    attachment_add_ids: rf.attachment_add.map((a) => a.id),
                    attachment_remove_ids: [...rf.attachment_remove_ids],
                },
                major_reack: Boolean(rf.major_reack),
                reason: rf.reason,
            });
            this.notification.add("Đã phát hành phiên bản thông báo mới.", { type: "success" });
            this.state.reviseBoxOpen = false;
            await this.openDetail(d.id, { skipRoute: true });
        } catch (err) {
            this.state.reviseServerError = saveError(err, { verb: "cập nhật phiên bản" });
        } finally {
            this.state.busy = false;
        }
    }

    toggleRevokeBox() {
        this.state.revokeBoxOpen = !this.state.revokeBoxOpen;
        this.state.reviseBoxOpen = false;
        this.state.revokeReason = "";
        this.state.revokeErrors = [];
        this.state.revokeServerError = null;
    }

    async submitRevoke() {
        const d = this.state.detail;
        if (!d || this.state.busy) return;
        const errors = [];
        if (!(this.state.revokeReason || "").trim()) {
            errors.push({
                id: "tp_ann_revoke_reason",
                label: "Lý do thu hồi",
                location: "Thu hồi thông báo",
                message: "Bắt buộc nhập lý do khi thu hồi thông báo đã phát hành.",
            });
        }
        this.state.revokeErrors = errors;
        this.state.revokeServerError = null;
        this.state.revokeAttempt += 1;
        if (errors.length) return;

        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement", "action_revoke", [[d.id]], {
                reason: this.state.revokeReason,
            });
            this.notification.add("Đã thu hồi thông báo.", { type: "success" });
            this.state.revokeBoxOpen = false;
            await this.openDetail(d.id, { skipRoute: true });
        } catch (err) {
            this.state.revokeServerError = saveError(err, { verb: "thu hồi thông báo" });
        } finally {
            this.state.busy = false;
        }
    }

    async _loadTracking(opts = {}) {
        const d = this.state.detail;
        if (!d || !d.can_view_tracking) return;
        if (!opts.silent) this.state.trackingLoading = true;
        try {
            const res = await this.orm.call("tp.announcement", "tp_get_recipient_tracking", [
                d.id,
                {
                    ...this.state.trackingFilters,
                    page: this.state.trackingPage,
                    page_size: this.state.trackingPageSize,
                },
            ]);
            this.state.tracking = res;
        } catch {
            this.state.tracking = null;
        } finally {
            this.state.trackingLoading = false;
        }
    }

    onTrackingFilterChange() {
        this.state.trackingPage = 1;
        this._loadTracking();
    }

    changeTrackingPage(delta) {
        if (!this.state.tracking) return;
        const maxP = this.totalPages(this.state.tracking.total, this.state.trackingPageSize);
        const next = Math.min(maxP, Math.max(1, this.state.trackingPage + delta));
        if (next === this.state.trackingPage) return;
        this.state.trackingPage = next;
        this._loadTracking();
    }

    // ------------------------------------------------------------------
    // Publish Grants Management (Admin ONLY)
    // ------------------------------------------------------------------
    async _loadGrants(opts = {}) {
        if (!opts.silent) this.state.loading = true;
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
            this.state.loadError = saveError(err, { verb: "tải bảng quyền phát thông báo", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    onGrantFilterChange() {
        this.state.grantPage = 1;
        this._loadGrants();
    }

    resetGrantFilters() {
        this.state.grantFilters = emptyGrantFilters();
        this.state.grantPage = 1;
        this._loadGrants();
    }

    changeGrantPage(delta) {
        const maxP = this.totalPages(this.state.grantTotal, this.state.grantPageSize);
        const next = Math.min(maxP, Math.max(1, this.state.grantPage + delta));
        if (next === this.state.grantPage) return;
        this.state.grantPage = next;
        this._loadGrants();
    }

    openGrantModal(grant = null) {
        this.state.grantErrors = [];
        this.state.grantServerError = null;
        this.state.grantAttempt = 0;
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

    toggleGrantDept(deptId) {
        const ids = this.state.grantForm.department_ids;
        const idx = ids.indexOf(deptId);
        if (idx >= 0) ids.splice(idx, 1);
        else ids.push(deptId);
    }

    async submitGrantModal() {
        if (this.state.busy) return;
        const gf = this.state.grantForm;
        const errors = [];
        if (!Number(gf.user_id)) {
            errors.push({ id: "tp_grant_user_id", label: "Người được cấp", location: "Cấp quyền", message: "Vui lòng chọn tài khoản được cấp quyền." });
        }
        if (!(gf.allow_users || gf.allow_departments || gf.allow_company)) {
            errors.push({ id: "tp_grant_scope_box", label: "Phạm vi cho phép", location: "Cấp quyền", message: "Chọn ít nhất 1 phạm vi: Cá nhân, Phòng ban hoặc Toàn công ty." });
        }
        if (gf.limit_by_department && (gf.allow_users || gf.allow_departments) && !gf.department_ids.length) {
            errors.push({ id: "tp_grant_dept_box", label: "Phòng ban được phép gửi", location: "Cấp quyền", message: "Chọn ít nhất 1 phòng ban khi bật giới hạn theo phòng ban." });
        }
        if (!(gf.grant_reason || "").trim()) {
            errors.push({ id: "tp_grant_reason", label: "Lý do cấp quyền", location: "Cấp quyền", message: "Vui lòng nhập ghi chú / lý do cấp quyền." });
        }
        this.state.grantErrors = errors;
        this.state.grantServerError = null;
        this.state.grantAttempt += 1;
        if (errors.length) return;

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
                grant_reason: gf.grant_reason,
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
        if (this.state.busy || !this.state.revokeGrantTarget) return;
        const errors = [];
        if (!(this.state.revokeGrantReason || "").trim()) {
            errors.push({
                id: "tp_revoke_grant_reason",
                label: "Lý do thu hồi",
                location: "Thu hồi quyền",
                message: "Bắt buộc nhập lý do thu hồi quyền phát thông báo.",
            });
        }
        this.state.revokeGrantErrors = errors;
        this.state.revokeGrantServerError = null;
        this.state.revokeGrantAttempt += 1;
        if (errors.length) return;

        this.state.busy = true;
        try {
            await this.orm.call("tp.announcement.grant", "tp_revoke_announcement_grant", [
                this.state.revokeGrantTarget.id,
                this.state.revokeGrantReason,
            ]);
            this.notification.add("Đã thu hồi quyền phát thông báo và khóa phát mới ngay lập tức.", { type: "success" });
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
