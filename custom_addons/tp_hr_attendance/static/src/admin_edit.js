import { Component, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { TpTime24Field } from "@tp_web_home/inputs/time24";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { formatDate, parseClockToFloat } from "./common";

/**
 * "Sửa chấm công" for the Original Admin only (DEC-068). The server re-checks the right, refuses delegated
 * admins / HR / department heads and the admin's own attendance, and stores the edit as an approved
 * correction (old times kept, ENTI never overwrites it, the employee sees the reason).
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
        this.state = proxy({
            requestedIn: this.props.currentIn || "",
            requestedOut: this.props.currentOut || "",
            reason: "",
            busy: false,
            attempt: 0,
            serverError: null,
        });
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errors = [];
        const add = (field, label, message) => errors.push({ id: `tp_att_admin_edit_${field}`, label, message });
        const inFloat = parseClockToFloat(this.state.requestedIn);
        const outFloat = parseClockToFloat(this.state.requestedOut);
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
        if (this.state.busy) {
            return;
        }
        this.state.serverError = null;
        this.state.attempt++;
        if (this.fieldErrors.length) {
            return;
        }
        this.state.busy = true;
        try {
            const res = await this.orm.call("tp.hr.attendance.correction", "tp_admin_edit_day", [
                this.props.employee.id,
                this.props.workDate,
                parseClockToFloat(this.state.requestedIn),
                parseClockToFloat(this.state.requestedOut),
                this.state.reason.trim(),
                this.operationToken,
            ]);
            this.notification.add(
                `Đã sửa công ${this.props.employee.name} ngày ${formatDate(res.work_date)}: ${res.in}–${res.out}.`,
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
