import { Component, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

/**
 * Cấu hình nhắc bảo hành, bảo trì và trả mượn (EQUIP-REDESIGN-001 / 8.3).
 * Chỉ Admin hệ thống được lưu thay đổi; không gửi email ra ngoài.
 */
export class TpEquipmentReminderDialog extends Component {
    static template = "tp_equipment.ReminderDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.alive = true;
        onWillDestroy(() => {
            this.alive = false;
        });
        this.state = proxy({
            loading: true,
            saving: false,
            running: false,
            canEdit: false,
            enabled: true,
            warranty_warning_days: 30,
            maintenance_warning_days: 7,
            loan_overdue_enabled: true,
            fieldErrors: [],
            serverError: null,
            attempt: 0,
            runSummary: "",
        });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.serverError = null;
        try {
            const cfg = await this.orm.call("tp.equipment.dashboard", "get_reminder_config", []);
            if (!this.alive) return;
            this.state.enabled = Boolean(cfg.enabled);
            this.state.warranty_warning_days = Number(cfg.warranty_warning_days || 30);
            this.state.maintenance_warning_days = Number(cfg.maintenance_warning_days || 7);
            this.state.loan_overdue_enabled = Boolean(cfg.loan_overdue_enabled);
            this.state.canEdit = Boolean(cfg.can_edit);
        } catch (err) {
            if (!this.alive) return;
            this.state.serverError = saveError(err, { verb: "tải cấu hình nhắc việc", write: false });
        } finally {
            if (this.alive) {
                this.state.loading = false;
            }
        }
    }

    validate() {
        const errors = [];
        const wDays = Number(this.state.warranty_warning_days);
        const mDays = Number(this.state.maintenance_warning_days);
        if (!Number.isInteger(wDays) || wDays < 1 || wDays > 365) {
            errors.push({
                id: "tp_eq_rem_warranty",
                label: "Nhắc trước hạn bảo hành (ngày)",
                message: "Nhập số nguyên từ 1 đến 365 ngày.",
            });
        }
        if (!Number.isInteger(mDays) || mDays < 1 || mDays > 180) {
            errors.push({
                id: "tp_eq_rem_maint",
                label: "Nhắc trước hạn bảo trì / sửa chữa (ngày)",
                message: "Nhập số nguyên từ 1 đến 180 ngày.",
            });
        }
        return errors;
    }

    async save() {
        if (this.state.saving || !this.state.canEdit) return;
        this.state.attempt += 1;
        this.state.serverError = null;
        const errs = this.validate();
        this.state.fieldErrors = errs;
        if (errs.length) return;
        this.state.saving = true;
        try {
            await this.orm.call("tp.equipment.dashboard", "save_reminder_config", [{
                enabled: this.state.enabled,
                warranty_warning_days: Number(this.state.warranty_warning_days),
                maintenance_warning_days: Number(this.state.maintenance_warning_days),
                loan_overdue_enabled: this.state.loan_overdue_enabled,
            }]);
            if (!this.alive) return;
            this.notification.add("Đã lưu cấu hình nhắc việc Kho thiết bị.", { type: "success" });
            this.props.close?.();
        } catch (err) {
            if (!this.alive) return;
            this.state.serverError = saveError(err, { verb: "lưu cấu hình nhắc việc" });
        } finally {
            if (this.alive) {
                this.state.saving = false;
            }
        }
    }

    async runNow() {
        if (this.state.running || !this.state.canEdit) return;
        this.state.running = true;
        this.state.serverError = null;
        this.state.runSummary = "";
        try {
            const res = await this.orm.call("tp.equipment.dashboard", "run_reminder_check_now", []);
            if (!this.alive) return;
            if (res?.skipped_disabled) {
                this.state.runSummary = "Nhắc việc nội bộ đang tắt.";
            } else if (res?.created > 0) {
                this.state.runSummary = `Đã ghi nhận ${res.created} thông báo nhắc việc mới trong hệ thống (không gửi email ra ngoài).`;
            } else {
                this.state.runSummary = "Không có cảnh báo đến hạn mới chưa nhắc.";
            }
        } catch (err) {
            if (!this.alive) return;
            this.state.serverError = saveError(err, { verb: "kiểm tra nhắc việc" });
        } finally {
            if (this.alive) {
                this.state.running = false;
            }
        }
    }
}
