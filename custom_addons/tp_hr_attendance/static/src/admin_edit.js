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

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        const add = (field, label, message) => errors.push({ id: `tp_att_admin_edit_${field}`, label, message });
        const inFloat = parseClockToFloat(this.state.requestedIn);
        const outFloat = parseClockToFloat(this.state.requestedOut);
        if (!this.state.workDate) {
            add("date", "Ngày công", "Chọn ngày công cần sửa.");
        } else if (this.state.info?.future) {
            add("date", "Ngày công", "Ngày chưa đến: chỉ sửa được ngày đã qua hoặc hôm nay.");
        }
        if (inFloat === null) {
            add("in", "Giờ vào", "Nhập giờ vào hợp lệ (00:00–23:59).");
        }
        if (outFloat === null) {
            add("out", "Giờ ra", "Nhập giờ ra hợp lệ (00:00–23:59).");
        } else if (inFloat !== null && outFloat <= inFloat) {
            add("out", "Giờ ra", "Giờ ra phải sau giờ vào trong cùng ngày công.");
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
                parseClockToFloat(this.state.requestedOut),
                this.state.reason.trim(),
                this.operationToken,
            ]);
            this.notification.add(
                `Đã sửa công ${this.employee.name} ngày ${formatDate(res.work_date)}: ${res.in}–${res.out}.`,
                { type: "success" }
            );
            this.props.onSaved?.(res);
            this.props.close();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "sửa chấm công" });
        } finally {
            this.state.busy = false;
        }
    }
}
