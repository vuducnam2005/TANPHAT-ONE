import { withRpcTimeout } from "./rpc_timeout";
import { useScope, Component, onWillStart, onWillUpdateProps, onWillDestroy, proxy, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

const MAX_INLINE_CHIPS = 6;

function foldVi(text) {
    return String(text || "")
        .trim()
        .toLowerCase()
        .normalize("NFD")
        .replace(/đ/g, "d")
        .replace(/[\u0300-\u036f]/g, "");
}

function initialsOf(name) {
    const parts = String(name || "").trim().split(/[\s·/,-]+/).filter(Boolean);
    if (!parts.length) {
        return "?";
    }
    if (parts.length === 1) {
        return parts[0].slice(0, 1).toUpperCase();
    }
    return (parts[0].slice(0, 1) + parts[parts.length - 1].slice(0, 1)).toUpperCase();
}

function normalizeSelection(sel) {
    const src = sel && typeof sel === "object" ? sel : {};
    const mode = src.mode === "company" ? "company" : src.mode === "individual" ? "individual" : "department";
    return {
        mode: src.mode === "mixed" ? "mixed" : mode,
        department_ids: Array.isArray(src.department_ids) ? [...new Set(src.department_ids.map(Number).filter((x) => x > 0))] : [],
        employee_ids: Array.isArray(src.employee_ids) ? [...new Set(src.employee_ids.map(Number).filter((x) => x > 0))] : [],
        company_id: Number(src.company_id || 0),
    };
}

export class TpMeetingParticipantPicker extends Component {
    static template = "tp_personal_tools.MeetingParticipantPicker";
    props = useProps();

    setup() {
        this.tpScope = useScope();
        this.orm = withRpcTimeout(useService("orm"));
        this.tpIdentity = this.env.services?.tp_identity || null;

        const initSel = normalizeSelection(this.props.selection);
        const initTab = initSel.mode === "company" ? "company" : initSel.mode === "individual" && !initSel.department_ids.length ? "individual" : "department";

        this.state = proxy({
            tab: initTab,
            selection: initSel,
            summary: this.props.summary || null,
            departments: [],
            deptQuery: "",
            deptLoading: false,
            empQuery: "",
            empLoading: false,
            empResults: [],
            empDropdownOpen: false,
            companyInfo: null,
            companyLoading: false,
            chipsExpanded: false,
            rosterOpen: false,
            rosterLoading: false,
            rosterQuery: "",
            rosterItems: [],
            error: "",
            failedImgIds: {},
        });

        this._empTimer = null;
        this._empSeq = 0;
        this._previewSeq = 0;
        this._rosterSeq = 0;
        this._deptSeq = 0;
        this._optionsSeq = 0;
        this._roomSeq = 0;

        onWillStart(async () => {
            await this._loadTabOptions(this.state.tab);
            if (this.tpScope.isDestroyed()) { return; }
            if (!this.state.summary && (this.state.selection.mode === "company" || this.state.selection.department_ids.length || this.state.selection.employee_ids.length)) {
                await this._refreshPreview();
                if (this.tpScope.isDestroyed()) { return; }
            }
        });

        // Loading options must not hold the parent form's prop commit while the user edits its time.
        onWillUpdateProps((nextProps) => {
            const roomChanged = Number(nextProps.roomId || 0) !== Number(this.props.roomId || 0);
            if (roomChanged) {
                this._empSeq++;
                this._previewSeq++;
                const seq = ++this._roomSeq;
                this._reloadRoomOptions(Number(nextProps.roomId || 0), seq).catch((err) => {
                    if (!this.tpScope.isDestroyed() && seq === this._roomSeq) {
                        this.state.error = err?.data?.message || err?.message || "Không tải được người tham dự theo phòng mới.";
                    }
                });
            }
        });

        onWillDestroy(() => {
            this._empSeq++;
            this._previewSeq++;
            this._rosterSeq++;
            this._deptSeq++;
            if (this._empTimer) {
                clearTimeout(this._empTimer);
            }
        });
    }

    get roomId() {
        return Number(this.props.roomId || 0);
    }

    async _reloadRoomOptions(roomId, seq) {
        const previewSeq = this._previewSeq;
        await this._loadTabOptions(this.state.tab, roomId);
        if (this.tpScope.isDestroyed() || seq !== this._roomSeq || previewSeq !== this._previewSeq) { return; }
        if (this.state.selection.mode === "company" || this.state.selection.department_ids.length || this.state.selection.employee_ids.length) {
            await this._refreshPreview(roomId);
        }
    }

    avatarUrl(url, empId = 0) {
        const raw = url || (empId ? `/web/image/hr.employee.public/${empId}/avatar_128` : "");
        if (!raw) {
            return "";
        }
        return this.tpIdentity ? this.tpIdentity.versionedUrl(raw) : raw;
    }

    initials(name) {
        return initialsOf(name);
    }

    onImgError(empId) {
        if (empId) {
            this.state.failedImgIds[String(empId)] = true;
        }
    }

    isImgFailed(empId) {
        return Boolean(empId && this.state.failedImgIds[String(empId)]);
    }

    get filteredDepartments() {
        const q = foldVi(this.state.deptQuery);
        if (!q) {
            return this.state.departments;
        }
        return this.state.departments.filter(
            (d) => foldVi(d.name).includes(q) || foldVi(d.code).includes(q)
        );
    }

    get selectedEmployees() {
        return this.state.summary?.employees || [];
    }

    get visibleEmployeeChips() {
        if (this.state.chipsExpanded || this.selectedEmployees.length <= MAX_INLINE_CHIPS) {
            return this.selectedEmployees;
        }
        return this.selectedEmployees.slice(0, MAX_INLINE_CHIPS);
    }

    get hiddenEmployeeChipsCount() {
        return Math.max(0, this.selectedEmployees.length - this.visibleEmployeeChips.length);
    }

    get filteredRoster() {
        const q = foldVi(this.state.rosterQuery);
        const list = this.state.rosterItems || [];
        if (!q) {
            return list;
        }
        return list.filter(
            (p) =>
                foldVi(p.name).includes(q) ||
                foldVi(p.employee_code).includes(q) ||
                foldVi(p.department_name).includes(q)
        );
    }

    isDepartmentSelected(deptId) {
        return this.state.selection.department_ids.includes(Number(deptId));
    }

    isEmployeeSelected(empId) {
        return this.state.selection.employee_ids.includes(Number(empId));
    }

    async setTab(tab) {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled || this.state.tab === tab) {
            return;
        }
        this.state.tab = tab;
        this.state.empDropdownOpen = false;
        await this._loadTabOptions(tab);
        if (this.tpScope.isDestroyed()) { return; }
    }

    async _loadTabOptions(tab, roomOverride = null) {
        if (this.tpScope.isDestroyed()) { return; }
        const optionsSeq = ++this._optionsSeq;
        const rid = roomOverride !== null ? roomOverride : this.roomId;
        this.state.error = "";
        if (tab === "department") {
            const seq = ++this._deptSeq;
            this.state.deptLoading = true;
            try {
                const res = await this.orm.call("calendar.event", "tp_meeting_participant_options", [rid, "departments", "", 100]);
                if (this.tpScope.isDestroyed()) { return; }
                if (seq === this._deptSeq) {
                    this.state.departments = res?.departments || [];
                }
            } catch (err) {
                if (this.tpScope.isDestroyed()) { return; }
                if (seq === this._deptSeq) {
                    this.state.error = err?.data?.message || "Không tải được danh sách phòng ban.";
                }
            } finally {
            if (this.tpScope.isDestroyed()) { return; }
                if (seq === this._deptSeq) {
                    this.state.deptLoading = false;
                }
            }
        } else if (tab === "individual") {
            await this._searchEmployees(this.state.empQuery, rid);
            if (this.tpScope.isDestroyed()) { return; }
        } else if (tab === "company") {
            this.state.companyLoading = true;
            try {
                const res = await this.orm.call("calendar.event", "tp_meeting_participant_options", [rid, "company", "", 1]);
                if (this.tpScope.isDestroyed()) { return; }
                if (optionsSeq !== this._optionsSeq) { return; }
                this.state.companyInfo = res?.company || null;
            } catch (err) {
                if (this.tpScope.isDestroyed() || optionsSeq !== this._optionsSeq) { return; }
                this.state.error = err?.data?.message || "Không tải được thông tin công ty.";
            } finally {
                if (this.tpScope.isDestroyed() || optionsSeq !== this._optionsSeq) { return; }
                this.state.companyLoading = false;
            }
        }
    }

    async _searchEmployees(query, roomOverride = null) {
        if (this.tpScope.isDestroyed()) { return; }
        const rid = roomOverride !== null ? roomOverride : this.roomId;
        const seq = ++this._empSeq;
        this.state.empLoading = true;
        try {
            const res = await this.orm.call("calendar.event", "tp_meeting_participant_options", [rid, "employees", query || "", 25]);
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this._empSeq) {
                this.state.empResults = res?.employees || [];
            }
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this._empSeq) {
                this.state.error = err?.data?.message || "Không tải được danh sách người tham dự.";
            }
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this._empSeq) {
                this.state.empLoading = false;
            }
        }
    }

    onEmpInput(ev) {
        this._empSeq++;
        this.state.empQuery = ev.target.value || "";
        this.state.empDropdownOpen = true;
        if (this._empTimer) {
            clearTimeout(this._empTimer);
        }
        this._empTimer = setTimeout(() => {
            if (this.tpScope.isDestroyed()) { return; }
            this._searchEmployees(this.state.empQuery);
        }, 200);
    }

    onEmpFocus() {
        if (this.props.disabled) {
            return;
        }
        this.state.empDropdownOpen = true;
        if (!this.state.empResults.length) {
            this._searchEmployees(this.state.empQuery);
        }
    }

    async toggleDepartment(dept) {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled) {
            return;
        }
        const did = Number(dept.id);
        let nextDepts = [...this.state.selection.department_ids];
        if (nextDepts.includes(did)) {
            nextDepts = nextDepts.filter((x) => x !== did);
        } else {
            nextDepts.push(did);
        }
        const nextEmps = [...this.state.selection.employee_ids];
        const nextMode = nextDepts.length && nextEmps.length ? "mixed" : nextEmps.length ? "individual" : "department";
        this.state.selection = {
            ...this.state.selection,
            mode: nextMode,
            department_ids: nextDepts,
        };
        await this._refreshPreview();
        if (this.tpScope.isDestroyed()) { return; }
    }

    async toggleEmployee(emp) {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled) {
            return;
        }
        const eid = Number(emp.employee_id);
        let nextEmps = [...this.state.selection.employee_ids];
        if (nextEmps.includes(eid)) {
            nextEmps = nextEmps.filter((x) => x !== eid);
        } else {
            nextEmps.push(eid);
        }
        const nextDepts = [...this.state.selection.department_ids];
        const nextMode = nextDepts.length && nextEmps.length ? "mixed" : nextDepts.length ? "department" : "individual";
        this.state.selection = {
            ...this.state.selection,
            mode: nextMode,
            employee_ids: nextEmps,
        };
        await this._refreshPreview();
        if (this.tpScope.isDestroyed()) { return; }
    }

    async selectAllCompany() {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled) {
            return;
        }
        this.state.selection = {
            mode: "company",
            department_ids: [],
            employee_ids: [],
            company_id: this.state.companyInfo?.id || 0,
        };
        await this._refreshPreview();
        if (this.tpScope.isDestroyed()) { return; }
    }

    async clearCompanyMode() {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled) {
            return;
        }
        this.state.selection = {
            mode: "department",
            department_ids: [],
            employee_ids: [],
            company_id: 0,
        };
        await this._refreshPreview();
        if (this.tpScope.isDestroyed()) { return; }
    }

    async clearAll() {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.props.disabled) {
            return;
        }
        this.state.selection = {
            mode: this.state.tab === "individual" ? "individual" : "department",
            department_ids: [],
            employee_ids: [],
            company_id: 0,
        };
        this.state.rosterOpen = false;
        await this._refreshPreview();
        if (this.tpScope.isDestroyed()) { return; }
    }

    async _refreshPreview(roomOverride = null) {
        if (this.tpScope.isDestroyed()) { return; }
        const rid = roomOverride !== null ? roomOverride : this.roomId;
        const seq = ++this._previewSeq;
        this.state.error = "";
        try {
            const summary = await this.orm.call("calendar.event", "tp_preview_meeting_participants", [
                rid,
                this.state.selection,
                this.state.rosterOpen,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            if (seq !== this._previewSeq) {
                return;
            }
            this.state.summary = summary;
            if (summary?.selection) {
                this.state.selection = normalizeSelection(summary.selection);
            }
            if (this.state.rosterOpen && Array.isArray(summary?.roster)) {
                this.state.rosterItems = summary.roster;
                this.state.rosterLoading = false;
            }
            this.props.onChange?.({
                selection: this.state.selection,
                summary,
                digest: summary?.digest || "",
            });
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this._previewSeq) {
                this.state.error = err?.data?.message || "Không tính được danh sách người tham dự.";
            }
        }
    }

    async openRosterModal() {
        if (this.tpScope.isDestroyed()) { return; }
        const previewSeq = this._previewSeq;
        const seq = ++this._rosterSeq;
        this.state.rosterOpen = true;
        this.state.rosterQuery = "";
        this.state.rosterLoading = true;
        try {
            const summary = await this.orm.call("calendar.event", "tp_preview_meeting_participants", [
                this.roomId,
                this.state.selection,
                true,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            if (seq !== this._rosterSeq || previewSeq !== this._previewSeq || !this.state.rosterOpen) { return; }
            this.state.summary = summary;
            this.state.rosterItems = summary?.roster || [];
        } catch (err) {
            if (this.tpScope.isDestroyed() || seq !== this._rosterSeq || previewSeq !== this._previewSeq) { return; }
            this.state.error = err?.data?.message || "Không tải được danh sách người tham dự.";
        } finally {
            if (this.tpScope.isDestroyed() || seq !== this._rosterSeq || previewSeq !== this._previewSeq) { return; }
            this.state.rosterLoading = false;
        }
    }

    closeRosterModal() {
        this._rosterSeq++;
        this.state.rosterLoading = false;
        this.state.rosterOpen = false;
    }

    toggleChipsExpanded() {
        this.state.chipsExpanded = !this.state.chipsExpanded;
    }
}
