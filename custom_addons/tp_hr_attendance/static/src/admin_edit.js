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
            reason: "",
            busy: false,
            attempt: 0,
            serverError: null,
        });
        onWillStart(() => this.loadInfo({ prefill: !this.state.requestedIn && !this.state.requestedOut }));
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
                this.state.requestedIn = info.in || "";
                this.state.requestedOut = info.out || "";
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

    /** Today only: the server's current clock as hours, moved on by the time the dialog has been open. */
    get nowFloat() {
        const info = this.state.info;
        const base = info?.now && info.date === this.state.workDate ? parseClockToFloat(info.now) : null;
        if (base === null) {
            return null;
        }
        return base + Math.floor((Date.now() - (this.infoLoadedAt || Date.now())) / 60000) / 60;
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        const add = (field, label, message) => errors.push({ id: `tp_att_admin_edit_${field}`, label, message });
        const inFloat = parseClockToFloat(this.state.requestedIn);
        // The time field gives "" (left empty: no out yet) or a full HH:MM.
        const outFloat = this.state.requestedOut ? parseClockToFloat(this.state.requestedOut) : null;
        const now = this.nowFloat;
        if (!this.state.workDate) {
            add("date", "Ngày công", "Chọn ngày công cần sửa.");
        } else if (this.state.info?.future) {
            add("date", "Ngày công", "Ngày chưa đến: chỉ sửa được ngày đã qua hoặc hôm nay.");
        }
        if (inFloat === null) {
            add("in", "Giờ vào", "Nhập giờ vào hợp lệ (00:00–23:59).");
        } else if (now !== null && inFloat > now) {
            add("in", "Giờ vào", "Giờ vào chưa đến: hôm nay chỉ nhập giờ đã qua.");
        }
        if (this.state.requestedOut && outFloat === null) {
            add("out", "Giờ ra", "Nhập giờ ra hợp lệ (00:00–23:59) hoặc để trống nếu chưa có giờ ra.");
        } else if (outFloat !== null && inFloat !== null && outFloat <= inFloat) {
            add("out", "Giờ ra", "Giờ ra phải sau giờ vào trong cùng ngày công.");
        } else if (outFloat !== null && now !== null && outFloat > now) {
            add("out", "Giờ ra", "Giờ ra chưa đến: để trống, giờ ra lấy theo máy chấm công khi nhân viên chấm ra.");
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
            const res = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_day", [
                this.props.employee.id,
                this.state.workDate,
                parseClockToFloat(this.state.requestedIn),
                this.state.requestedOut ? parseClockToFloat(this.state.requestedOut) : false,
                this.state.reason.trim(),
                this.operationToken,
            ]);
            const times = res.out ? `${res.in}–${res.out}` : `vào ${res.in}, chưa có giờ ra`;
            this.notification.add(`Đã sửa công ${this.employee.name} ngày ${formatDate(res.work_date)}: ${times}.`, {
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
