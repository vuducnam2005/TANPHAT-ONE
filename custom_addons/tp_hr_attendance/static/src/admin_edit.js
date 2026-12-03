import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { TpTime24Field } from "@tp_web_home/inputs/time24";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { formatDate, parseClockToFloat } from "./common";

/**
 * "Sửa chấm công" for the Original Admin only (DEC-068): any past day or today of another person.
 * The day can be changed inside the dialog; the server returns the times now on the sheet, a pending request
 * (must be handled first) and whether the day is in a locked period (the edit becomes an amendment).
 * The out may stay empty (still working): the machine's out completes the day when it arrives. Today's
 * times cannot lie after the current minute (the server's clock, re-checked on save).
 * The server re-checks the right on every call and stores the edit as an approved correction.
 */
export class AdminEditDayDialog extends Component {
    static template = "tp_hr_attendance.AdminEditDayDialog";
    static components = { Dialog, InlineErrors, TpTime24Field };
    props = useProps();
    operationToken = uuid();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.formatDate = formatDate;
        this.infoRequest = 0;
        this.state = proxy({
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

    get employee() {
        return this.state.info?.employee || this.props.employee;
    }
    get blocked() {
        const info = this.state.info;
        return !info || info.future || Boolean(info.pending);
    }

    async loadInfo({ prefill = false } = {}) {
        if (!this.state.workDate) {
            this.state.info = null;
            return;
        }
        const request = ++this.infoRequest;
        this.state.loadingInfo = true;
        try {
            const info = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_info", [
                this.props.employee.id,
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

    onDateChange(ev) {
        this.state.workDate = ev.target.value || "";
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
        // The time field gives "" (left empty: no out yet) or HH:MM / HH:MM:SS.
        const outPending = Boolean(this.state.outPending);
        const outFloat = !outPending && this.state.requestedOut ? parseClockToFloat(this.state.requestedOut) : null;
        const now = this.nowFloat;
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
                this.props.employee.id,
                this.state.workDate,
                parseClockToFloat(this.state.requestedIn),
                outFloat,
                this.state.reason.trim(),
                this.operationToken,
                cleanLoc,
                applyAll,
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
