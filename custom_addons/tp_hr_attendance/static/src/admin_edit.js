import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { TpTime24Field } from "@tp_web_home/inputs/time24";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { formatDate, parseClockToFloat } from "./common";

/**
 * Confirmation dialog for explicit System Admin daily attendance deletion (DEC-078).
 * Always calls ``tp_admin_delete_day`` with mandatory reason, optimistic digest and idempotency token.
 */
export class AdminDeleteDayDialog extends Component {
    static template = "tp_hr_attendance.AdminDeleteDayDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();
    operationToken = uuid();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.formatDate = formatDate;
        this.infoRequest = 0;
        this.state = proxy({
            info: this.props.info || null,
            loadingInfo: !this.props.info,
            reason: "",
            busy: false,
            attempt: 0,
            serverError: null,
        });
        if (!this.props.info) {
            onWillStart(() => this.loadInfo());
        }
    }

    get employee() {
        return this.state.info?.employee || this.props.employee;
    }

    get workDate() {
        return this.state.info?.date || this.props.workDate || "";
    }

    get dateFullLabel() {
        const info = this.state.info;
        if (info?.weekday_full && info?.date_display) {
            return `${info.weekday_full} · ${info.date_display}`;
        }
        return formatDate(this.workDate);
    }

    get blocked() {
        const info = this.state.info;
        return !info || info.future || Boolean(info.pending) || Boolean(info.is_cleared) || !info.can_delete;
    }

    async loadInfo() {
        const empId = this.props.employee?.id;
        const workDate = this.props.workDate;
        if (!empId || !workDate) {
            this.state.loadingInfo = false;
            return;
        }
        const request = ++this.infoRequest;
        this.state.loadingInfo = true;
        try {
            const info = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_info", [empId, workDate]);
            if (request !== this.infoRequest) {
                return;
            }
            this.state.info = info;
            this.state.serverError = null;
        } catch (error) {
            if (request === this.infoRequest) {
                this.state.info = null;
                this.state.serverError = saveError(error, { verb: "tải dữ liệu công ngày cần xóa" });
                this.state.attempt++;
            }
        } finally {
            if (request === this.infoRequest) {
                this.state.loadingInfo = false;
            }
        }
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        if (!this.state.reason.trim()) {
            errors.push({
                id: "tp_att_admin_delete_reason",
                label: "Lý do xóa",
                message: "Nhập lý do xóa công; lý do được lưu vào nhật ký kiểm toán và nhân viên xem được.",
            });
        }
        return errors;
    }

    hasFieldError(id) {
        return this.fieldErrors.some((err) => err.id === id);
    }

    async confirmDelete() {
        if (this.state.busy || this.state.loadingInfo) {
            return;
        }
        this.state.serverError = null;
        this.state.attempt++;
        if (this.fieldErrors.length || this.blocked) {
            return;
        }
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.hr.attendance.correction", "tp_admin_delete_day", [
                this.employee.id,
                this.workDate,
                this.state.reason.trim(),
                this.operationToken,
                this.state.info?.state_digest || false,
            ]);
            this.notification.add(
                `Đã xóa công ${this.employee.name} ngày ${formatDate(res.work_date)}.`,
                { type: "success" },
            );
            this.props.onDeleted?.(res);
            this.props.close();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "xóa công ngày" });
        } finally {
            this.state.busy = false;
        }
    }
}

/**
 * "Sửa chấm công" for System Admins (Supreme Admin + delegated System Admins, DEC-068 / DEC-076 / DEC-078).
 * Supports editing in/out (including leaving out empty for machine completion), inspecting day history,
 * and launching the explicit "Xóa công ngày này" confirmation dialog when the day has attendance data.
 */
export class AdminEditDayDialog extends Component {
    static template = "tp_hr_attendance.AdminEditDayDialog";
    static components = { Dialog, InlineErrors, TpTime24Field };
    props = useProps();
    operationToken = uuid();

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.formatDate = formatDate;
        this.infoRequest = 0;
        this.alive = true;
        const initEmpId = this.props.employee?.id || this.props.employees?.[0]?.id || 0;
        this.state = proxy({
            employeeId: initEmpId,
            workDate: this.props.workDate || "",
            info: null,
            loadingInfo: false,
            requestedIn: this.props.currentIn || "",
            requestedOut: this.props.currentOut || "",
            outPending: !this.props.currentOut,
            lastOutDraft: this.props.currentOut || "",
            location: "",
            applyLocationAll: false,
            lateMinutes: "",
            lateTouched: false,
            manualNote: "",
            noteTouched: false,
            clearDayNote: false,
            suppressAdjustmentNote: false,
            reason: "",
            busy: false,
            attempt: 0,
            serverError: null,
        });
        onWillStart(() => this.loadInfo({ prefill: true }));
        onWillUnmount(() => {
            this.alive = false;
            this.infoRequest++;
        });
    }

    get employees() {
        return this.props.employees || [];
    }

    get employee() {
        if (this.state.info?.employee) {
            return this.state.info.employee;
        }
        if (this.employees.length) {
            const found = this.employees.find((emp) => emp.id === Number(this.state.employeeId));
            if (found) {
                return found;
            }
        }
        return this.props.employee || { id: 0, name: "", code: "" };
    }

    get blocked() {
        const info = this.state.info;
        return !info || info.future || Boolean(info.pending);
    }

    get canDeleteDay() {
        const info = this.state.info;
        return Boolean(info && !this.state.loadingInfo && !info.future && !info.pending && info.can_delete);
    }

    async loadInfo({ prefill = false } = {}) {
        const empId = Number(this.state.employeeId || 0);
        if (!empId || !this.state.workDate) {
            this.state.info = null;
            return;
        }
        const request = ++this.infoRequest;
        this.state.loadingInfo = true;
        try {
            const info = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_info", [
                empId,
                this.state.workDate,
            ]);
            if (request !== this.infoRequest) {
                return;
            }
            this.state.info = info;
            this.infoLoadedAt = Date.now();
            this.state.serverError = null;
            if (prefill) {
                this.state.requestedIn = info.in_exact || info.in || "";
                this.state.requestedOut = info.out_exact || info.out || "";
                this.state.outPending = !this.state.requestedOut;
                this.state.lastOutDraft = this.state.requestedOut;
                this.state.location = info.location ?? info.default_location ?? "";
                this.state.applyLocationAll = false;
                this.state.lateMinutes = info.late_override_set && info.late_override_minutes !== null
                    ? String(info.late_override_minutes)
                    : "";
                this.state.lateTouched = false;
                this.state.manualNote = info.manual_note || "";
                this.state.noteTouched = false;
                this.state.clearDayNote = false;
                this.state.suppressAdjustmentNote = Boolean(info.suppress_note);
            }
        } catch (error) {
            if (request === this.infoRequest) {
                this.state.info = null;
                this.state.serverError = saveError(error, { verb: "tải giờ của ngày" });
                this.state.attempt++;
            }
        } finally {
            if (request === this.infoRequest) {
                this.state.loadingInfo = false;
            }
        }
    }

    onEmployeeChange(ev) {
        this.state.employeeId = Number(ev.target.value) || 0;
        this.operationToken = uuid();
        this.state.serverError = null;
        return this.loadInfo({ prefill: true });
    }

    onDateChange(ev) {
        this.state.workDate = ev.target.value || "";
        this.operationToken = uuid();
        this.state.serverError = null;
        return this.loadInfo({ prefill: true });
    }

    setOutPending(isPending) {
        if (this.state.busy) {
            return;
        }
        if (isPending) {
            if (this.state.requestedOut) {
                this.state.lastOutDraft = this.state.requestedOut;
            }
            this.state.outPending = true;
            this.state.requestedOut = "";
        } else {
            this.state.outPending = false;
            if (!this.state.requestedOut && this.state.lastOutDraft) {
                this.state.requestedOut = this.state.lastOutDraft;
            }
        }
    }

    onOutTimeChange(val) {
        const hadValue = Boolean(this.state.requestedOut);
        this.state.requestedOut = val || "";
        if (val) {
            this.state.outPending = false;
            this.state.lastOutDraft = val;
        } else if (hadValue) {
            this.state.outPending = true;
        }
    }

    /** Today only: the server's current clock as hours, moved on by the time the dialog has been open. */
    get nowFloat() {
        const info = this.state.info;
        const refNow = info?.now_full || info?.now;
        const base = refNow && info.date === this.state.workDate ? parseClockToFloat(refNow) : null;
        if (base === null) {
            return null;
        }
        return base + Math.max(0, Date.now() - (this.infoLoadedAt || Date.now())) / 3600000;
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        const add = (field, label, message) => errors.push({ id: `tp_att_admin_edit_${field}`, label, message });
        const inFloat = parseClockToFloat(this.state.requestedIn);
        const outPending = Boolean(this.state.outPending);
        const outFloat = !outPending && this.state.requestedOut ? parseClockToFloat(this.state.requestedOut) : null;
        const now = this.nowFloat;
        if (!this.state.employeeId) {
            add("employee", "Nhân viên", "Chọn nhân viên cần sửa công.");
        }
        if (!this.state.workDate) {
            add("date", "Ngày công", "Chọn ngày công cần sửa.");
        } else if (this.state.info?.future) {
            add("date", "Ngày công", "Ngày chưa đến: chỉ sửa được ngày đã qua hoặc hôm nay.");
        }
        if (inFloat === null) {
            add("in", "Giờ vào", "Nhập giờ vào hợp lệ (00:00:00–23:59:59).");
        } else if (now !== null && inFloat > now) {
            add("in", "Giờ vào", "Giờ vào chưa đến: hôm nay chỉ nhập giờ đã qua.");
        }
        if (!outPending) {
            if (!this.state.requestedOut || outFloat === null) {
                add("out", "Giờ ra", 'Nhập giờ ra hợp lệ (00:00:00–23:59:59) hoặc chọn "Chưa ra".');
            } else if (inFloat !== null && outFloat <= inFloat) {
                add("out", "Giờ ra", "Giờ ra phải sau giờ vào trong cùng ngày công.");
            } else if (now !== null && outFloat > now) {
                add("out", "Giờ ra", 'Giờ ra chưa đến: chọn "Chưa ra", giờ ra lấy theo máy chấm công khi nhân viên chấm ra.');
            }
        }
        if ((this.state.location || "").trim().length > 120) {
            add("location", "Địa điểm", "Địa điểm chấm công tối đa 120 ký tự.");
        }
        const rawLate = String(this.state.lateMinutes ?? "").trim();
        if (rawLate !== "") {
            const parsed = Number(rawLate);
            if (!Number.isInteger(parsed) || parsed < 0 || parsed > 1440) {
                add("late", "Phút đi muộn", "Nhập số nguyên từ 0 đến 1440 phút (hoặc để trống để tự tính).");
            }
        }
        if ((this.state.manualNote || "").trim().length > 500) {
            add("manual_note", "Ghi chú ngày", "Ghi chú ngày tối đa 500 ký tự.");
        }
        if (!this.state.reason.trim()) {
            add("reason", "Lý do sửa", "Nhập lý do sửa công; lý do được lưu cùng lịch sử.");
        }
        return errors;
    }

    onLateInput(ev) {
        this.state.lateMinutes = ev.target.value;
        this.state.lateTouched = true;
    }

    clearLateField() {
        this.state.lateMinutes = "";
        this.state.lateTouched = true;
    }

    onManualNoteInput(ev) {
        this.state.manualNote = ev.target.value;
        this.state.noteTouched = true;
        if (ev.target.value.trim()) {
            this.state.clearDayNote = false;
        }
    }

    markClearDayNote() {
        this.state.manualNote = "";
        this.state.noteTouched = true;
        this.state.clearDayNote = true;
        this.state.suppressAdjustmentNote = true;
    }

    hasFieldError(field) {
        return this.fieldErrors.some((err) => err.id === `tp_att_admin_edit_${field}`);
    }

    openDeleteDialog() {
        if (!this.canDeleteDay || this.state.busy) {
            return;
        }
        this.dialog.add(AdminDeleteDayDialog, {
            employee: this.employee,
            workDate: this.state.workDate,
            info: this.state.info,
            onDeleted: (res) => {
                if (this.props.onDeleted) {
                    this.props.onDeleted(res);
                } else {
                    this.props.onSaved?.(res);
                }
                this.props.close();
            },
        });
    }

    async save() {
        if (this.state.busy || this.state.loadingInfo) {
            return;
        }
        this.state.serverError = null;
        this.state.attempt++;
        if (this.fieldErrors.length || this.blocked) {
            return;
        }
        this.state.busy = true;
        try {
            const outFloat = !this.state.outPending && this.state.requestedOut ? parseClockToFloat(this.state.requestedOut) : false;
            const cleanLoc = (this.state.location || "").trim();
            const applyAll = Boolean(this.state.applyLocationAll);
            const kwargs = {};
            if (this.state.clearDayNote) {
                kwargs.clear_day_note = true;
            } else if (this.state.noteTouched) {
                kwargs.manual_note = (this.state.manualNote || "").trim();
            }
            const rawLate = String(this.state.lateMinutes ?? "").trim();
            if (this.state.lateTouched) {
                if (rawLate === "") {
                    kwargs.clear_late_override = true;
                } else {
                    kwargs.late_minutes = Number(rawLate);
                }
            }
            if (this.state.suppressAdjustmentNote) {
                kwargs.suppress_adjustment_note = true;
            } else if (this.state.info?.suppress_note) {
                kwargs.suppress_adjustment_note = false;
            }
            const res = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_day", [
                Number(this.state.employeeId),
                this.state.workDate,
                parseClockToFloat(this.state.requestedIn),
                outFloat,
                this.state.reason.trim(),
                this.operationToken,
                cleanLoc,
                applyAll,
                this.state.info?.state_digest || false,
            ], kwargs);
            if (!this.alive) {
                return;
            }
            const times = res.out ? `${res.in}–${res.out}` : `vào ${res.in}, chưa ra`;
            const place = res.location ? ` · ${res.location}` : "";
            const scopeNote = res.applied_location_all ? " (đã đồng bộ địa điểm cho tất cả nhân viên)" : "";
            this.notification.add(`Đã sửa công ${this.employee.name} ngày ${formatDate(res.work_date)}: ${times}${place}${scopeNote}.`, {
                type: "success",
            });
            this.props.onSaved?.(res);
            this.props.close();
        } catch (error) {
            if (this.alive) {
                this.state.serverError = saveError(error, { verb: "sửa chấm công" });
            }
        } finally {
            if (this.alive) {
                this.state.busy = false;
            }
        }
    }
}

const ROW_TEXT_FIELDS = ["code", "name", "machine_code", "job", "note"];
const ROW_NUM_FIELDS = ["late_count", "late_minutes", "absent_days", "worked_days"];
const ROW_ALL_FIELDS = [...ROW_TEXT_FIELDS, ...ROW_NUM_FIELDS];

/**
 * Full row editor for Supreme Admin & System Admin on Bảng chấm công (ATT-ADMIN-SHEET-EDIT-001).
 * Edits, clears, or restores every displayed column of an employee row for the active period.
 */
export class AdminEditSheetRowDialog extends Component {
    static template = "tp_hr_attendance.AdminEditSheetRowDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.infoRequest = 0;
        this.alive = true;
        this.state = proxy({
            info: null,
            loading: true,
            busy: false,
            attempt: 0,
            serverError: null,
            reason: "",
            fields: Object.fromEntries(ROW_ALL_FIELDS.map((k) => [k, { mode: "auto", value: "", auto: "" }])),
        });
        onWillStart(() => this.loadInfo());
        onMounted(() => this.focusRequestedField());
        onWillUnmount(() => {
            this.alive = false;
            this.infoRequest++;
        });
    }

    get employee() {
        return this.state.info?.employee || this.props.employee || { id: 0, name: "", code: "" };
    }

    get hasAnyOverride() {
        return ROW_ALL_FIELDS.some((k) => this.state.fields[k]?.mode !== "auto");
    }

    focusRequestedField() {
        const key = this.props.focusField;
        if (!key || !this.alive) {
            return;
        }
        const el = document.getElementById(`tp_att_sheet_ov_${key}`);
        if (el) {
            el.focus();
            if (typeof el.select === "function" && el.tagName === "INPUT") {
                el.select();
            }
        }
    }

    async loadInfo() {
        const empId = Number(this.props.employee?.id || 0);
        if (!empId || !this.props.dateFrom || !this.props.dateTo) {
            this.state.loading = false;
            return;
        }
        const request = ++this.infoRequest;
        this.state.loading = true;
        try {
            const info = await this.orm.call("tp.hr.attendance.sheet.override", "tp_admin_sheet_row_info", [
                empId,
                this.props.dateFrom,
                this.props.dateTo,
            ]);
            if (!this.alive || request !== this.infoRequest) {
                return;
            }
            this.state.info = info;
            for (const key of ROW_ALL_FIELDS) {
                const src = info.fields?.[key] || { mode: "auto", value: "", auto: "" };
                const fmtVal = src.value === null || src.value === undefined ? "" : String(src.value);
                const fmtAuto = src.auto === null || src.auto === undefined ? "" : String(src.auto);
                this.state.fields[key] = { mode: src.mode || "auto", value: fmtVal, auto: fmtAuto };
            }
            this.state.serverError = null;
            queueMicrotask(() => this.focusRequestedField());
        } catch (error) {
            if (this.alive && request === this.infoRequest) {
                this.state.serverError = saveError(error, { verb: "tải dữ liệu dòng bảng công" });
                this.state.attempt++;
            }
        } finally {
            if (this.alive && request === this.infoRequest) {
                this.state.loading = false;
            }
        }
    }

    onFieldInput(key, ev) {
        const raw = ev.target.value;
        const field = this.state.fields[key];
        field.value = raw;
        if (key === "name") {
            field.mode = raw.trim() === field.auto.trim() ? "auto" : "custom";
            return;
        }
        const trimmed = raw.trim();
        if (trimmed === "") {
            field.mode = field.auto === "" ? "auto" : "cleared";
        } else if (trimmed === field.auto.trim()) {
            field.mode = "auto";
        } else {
            field.mode = "custom";
        }
    }

    clearField(key) {
        if (this.state.busy || key === "name") {
            return;
        }
        this.state.fields[key].value = "";
        this.state.fields[key].mode = "cleared";
    }

    resetField(key) {
        if (this.state.busy) {
            return;
        }
        this.state.fields[key].mode = "auto";
        this.state.fields[key].value = this.state.fields[key].auto;
    }

    fieldBadge(key) {
        const mode = this.state.fields[key]?.mode;
        if (mode === "cleared") {
            return "Đã xóa trống";
        }
        if (mode === "custom") {
            return "Đã tùy chỉnh";
        }
        return "";
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        const add = (key, label, message) => errors.push({ id: `tp_att_sheet_ov_${key}`, label, message });
        const f = this.state.fields;
        if (f.name.mode === "custom" && !f.name.value.trim()) {
            add("name", "Tên nhân viên", "Tên nhân viên không được để trống.");
        }
        if (f.code.value.trim().length > 64) {
            add("code", "Mã nhân viên", "Mã nhân viên tối đa 64 ký tự.");
        }
        if (f.machine_code.value.trim().length > 64) {
            add("machine_code", "ID máy", "ID máy tối đa 64 ký tự.");
        }
        if (f.job.value.trim().length > 160) {
            add("job", "Chức vụ", "Chức vụ tối đa 160 ký tự.");
        }
        if (f.note.value.trim().length > 2000) {
            add("note", "Ghi chú", "Ghi chú tối đa 2000 ký tự.");
        }
        for (const [key, label, max] of [
            ["late_count", "Đi muộn (Lần)", 366],
            ["late_minutes", "Đi muộn (Phút)", 100000],
        ]) {
            if (f[key].mode === "custom") {
                const n = Number(f[key].value.trim());
                if (!Number.isInteger(n) || n < 0 || n > max) {
                    add(key, label, `${label} phải là số nguyên từ 0 đến ${max}.`);
                }
            }
        }
        for (const [key, label] of [
            ["absent_days", "Vắng mặt (Vắng)"],
            ["worked_days", "Số ngày công (Excel)"],
        ]) {
            if (f[key].mode === "custom") {
                const n = Number(f[key].value.replace(",", ".").trim());
                if (!Number.isFinite(n) || n < 0 || n > 62) {
                    add(key, label, `${label} phải là số từ 0 đến 62.`);
                }
            }
        }
        return errors;
    }

    hasFieldError(key) {
        return this.fieldErrors.some((err) => err.id === `tp_att_sheet_ov_${key}`);
    }

    async save() {
        if (this.state.busy || this.state.loading) {
            return;
        }
        this.state.serverError = null;
        this.state.attempt++;
        if (this.fieldErrors.length) {
            return;
        }
        const payload = {};
        for (const key of ROW_ALL_FIELDS) {
            const item = this.state.fields[key];
            payload[key] = {
                mode: item.mode,
                value: item.mode === "custom" ? item.value.trim() : "",
            };
        }
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.hr.attendance.sheet.override", "tp_admin_save_sheet_row", [
                this.employee.id,
                this.props.dateFrom,
                this.props.dateTo,
                payload,
                this.state.reason.trim(),
            ]);
            if (!this.alive) {
                return;
            }
            this.notification.add(`Đã cập nhật dòng bảng chấm công của ${this.employee.name}.`, { type: "success" });
            this.props.onSaved?.(res);
            this.props.close();
        } catch (error) {
            if (this.alive) {
                this.state.serverError = saveError(error, { verb: "lưu chỉnh sửa bảng chấm công" });
            }
        } finally {
            if (this.alive) {
                this.state.busy = false;
            }
        }
    }

    async resetAll() {
        if (this.state.busy || this.state.loading) {
            return;
        }
        this.state.serverError = null;
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.hr.attendance.sheet.override", "tp_admin_reset_sheet_row", [
                this.employee.id,
                this.props.dateFrom,
                this.props.dateTo,
                this.state.reason.trim(),
            ]);
            if (!this.alive) {
                return;
            }
            this.notification.add(`Đã khôi phục toàn bộ dòng bảng công của ${this.employee.name} về tự động.`, {
                type: "success",
            });
            this.props.onSaved?.(res);
            this.props.close();
        } catch (error) {
            if (this.alive) {
                this.state.serverError = saveError(error, { verb: "khôi phục dòng bảng công" });
            }
        } finally {
            if (this.alive) {
                this.state.busy = false;
            }
        }
    }
}
