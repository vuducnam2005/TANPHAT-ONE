import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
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
            confirmLocked: false,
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
        if (this.state.info?.locked && !this.state.confirmLocked) {
            errors.push({
                id: "tp_att_admin_delete_confirm_locked",
                label: "Xác nhận kỳ đã chốt",
                message: "Xác nhận xóa công thuộc kỳ đã chốt để ghi nhận đính chính kỳ.",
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
            const amendNote = res.amendment ? " (đã ghi đính chính kỳ chốt)" : "";
            this.notification.add(
                `Đã xóa công ${this.employee.name} ngày ${formatDate(res.work_date)}${amendNote}.`,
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
            reason: "",
            busy: false,
            attempt: 0,
            serverError: null,
        });
        onWillStart(() => this.loadInfo({ prefill: true }));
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
        if (!this.state.reason.trim()) {
            add("reason", "Lý do sửa", "Nhập lý do sửa công; lý do được lưu cùng lịch sử.");
        }
        return errors;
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
            ]);
            const times = res.out ? `${res.in}–${res.out}` : `vào ${res.in}, chưa ra`;
            const place = res.location ? ` · ${res.location}` : "";
            const scopeNote = res.applied_location_all ? " (đã đồng bộ địa điểm cho tất cả nhân viên)" : "";
            this.notification.add(`Đã sửa công ${this.employee.name} ngày ${formatDate(res.work_date)}: ${times}${place}${scopeNote}.`, {
                type: "success",
            });
            this.props.onSaved?.(res);
            this.props.close();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "sửa chấm công" });
        } finally {
            this.state.busy = false;
        }
    }
}
