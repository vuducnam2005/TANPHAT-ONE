/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { TpTime24Field } from "@tp_web_home/inputs/time24";
import { openRequestDetail } from "../prefs";

function makeSubmitKey() {
    if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
        return globalThis.crypto.randomUUID();
    }
    return `attreq-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function todayIso() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
}

async function uploadRequestAttachment(file, requestId = 0) {
    const fd = new FormData();
    fd.append("file", file);
    if (requestId) {
        fd.append("request_id", String(requestId));
    }
    const resp = await fetch("/tp_request/attachment/upload", {
        method: "POST",
        body: fd,
        credentials: "same-origin",
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.ok) {
        throw new Error(data.error || "Không thể tải tệp đính kèm lên máy chủ.");
    }
    return data.attachment;
}

export class TpLeaveRequestDialog extends Component {
    static template = "tp_request.AttendanceLeaveDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        const initDate = this.props.defaultDate || todayIso();
        this.clientSubmitKey = makeSubmitKey();
        this.state = proxy({
            loading: true,
            recalculating: false,
            submitting: false,
            uploading: false,
            ctx: null,
            leave_kind: "annual",
            leave_unit: "full_day",
            date_from: initDate,
            date_to: initDate,
            reason: "",
            handover_employee_id: "",
            handover_note: "",
            attachments: [],
            fieldErrors: [],
            serverError: null,
            attempt: 0,
        });
        onWillStart(() => this.loadContext());
    }

    async loadContext(quiet = false) {
        if (!quiet) {
            this.state.loading = true;
        } else {
            this.state.recalculating = true;
        }
        try {
            const ctx = await this.orm.call("tp.request", "tp_attendance_leave_context", [], {
                date_from: this.state.date_from || false,
                date_to: this.state.date_to || false,
                leave_unit: this.state.leave_unit || "full_day",
            });
            this.state.ctx = ctx;
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải thông tin đơn nghỉ phép", write: false });
            this.state.attempt++;
        } finally {
            this.state.loading = false;
            this.state.recalculating = false;
        }
    }

    onUnitChange(ev) {
        this.state.leave_unit = ev.target.value;
        if (this.state.leave_unit !== "full_day" && this.state.date_from) {
            this.state.date_to = this.state.date_from;
        }
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_leave_unit");
        this.loadContext(true);
    }

    onDateFromChange(ev) {
        this.state.date_from = ev.target.value;
        if (this.state.leave_unit !== "full_day" || !this.state.date_to || this.state.date_to < this.state.date_from) {
            this.state.date_to = this.state.date_from;
        }
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_leave_from" && e.id !== "req_leave_to");
        this.loadContext(true);
    }

    onDateToChange(ev) {
        this.state.date_to = ev.target.value;
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_leave_to");
        this.loadContext(true);
    }

    onFieldInput(field, ev) {
        this.state[field] = ev.target.value;
        const map = { reason: "req_description", leave_kind: "req_leave_kind" };
        if (map[field]) {
            this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== map[field]);
        }
    }

    async onFileChange(ev) {
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        if (!files.length) return;
        this.state.uploading = true;
        this.state.serverError = null;
        try {
            for (const f of files) {
                const att = await uploadRequestAttachment(f);
                this.state.attachments.push(att);
            }
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải tệp đính kèm" });
            this.state.attempt++;
        } finally {
            this.state.uploading = false;
        }
    }

    removeAttachment(attId) {
        this.state.attachments = this.state.attachments.filter((a) => a.id !== attId);
    }

    validate(isSubmit) {
        const errs = [];
        const ctx = this.state.ctx;
        if (!this.state.date_from) {
            errs.push({ id: "req_leave_from", label: "Từ ngày", location: "Thời gian nghỉ", message: "Vui lòng chọn ngày bắt đầu nghỉ." });
        }
        if (!this.state.date_to) {
            errs.push({ id: "req_leave_to", label: "Đến ngày", location: "Thời gian nghỉ", message: "Vui lòng chọn ngày kết thúc nghỉ." });
        } else if (this.state.date_from && this.state.date_to < this.state.date_from) {
            errs.push({ id: "req_leave_to", label: "Đến ngày", location: "Thời gian nghỉ", message: "Ngày kết thúc không được trước ngày bắt đầu." });
        }
        if (isSubmit) {
            if (!this.state.reason.trim()) {
                errs.push({ id: "req_description", label: "Lý do nghỉ phép", location: "Nội dung đơn", message: "Vui lòng nhập lý do xin nghỉ phép." });
            }
            if (ctx?.calculation && !ctx.calculation.ok && ctx.calculation.error) {
                errs.push({
                    id: ctx.calculation.missing_half_day_config ? "req_leave_unit" : "req_leave_from",
                    label: "Thời gian nghỉ phép",
                    location: "Lịch làm việc",
                    message: ctx.calculation.error,
                });
            }
            if (ctx?.overlap_error) {
                errs.push({ id: "req_leave_from", label: "Trùng khoảng nghỉ", location: "Thời gian nghỉ", message: ctx.overlap_error });
            }
            if (ctx?.period_lock_error) {
                errs.push({ id: "req_leave_from", label: "Kỳ công đã chốt", location: "Thời gian nghỉ", message: ctx.period_lock_error });
            }
            if (ctx && !ctx.can_submit_route) {
                errs.push({
                    id: "req_leave_from",
                    label: "Người nhận xử lý",
                    location: "Định tuyến duyệt",
                    message: (ctx.route_missing_reasons || [])[0] || "Chưa có người xử lý hợp lệ trong công ty.",
                });
            }
        }
        return errs;
    }

    async save(submit = true) {
        if (this.state.submitting || this.state.uploading) return;
        this.state.serverError = null;
        const errs = this.validate(submit);
        if (errs.length) {
            this.state.fieldErrors = errs;
            this.state.attempt++;
            return;
        }
        this.state.fieldErrors = [];
        this.state.submitting = true;
        try {
            const ctx = this.state.ctx || {};
            const payload = {
                type_id: ctx.type_id,
                leave_kind: this.state.leave_kind,
                leave_unit: this.state.leave_unit,
                leave_date_from: this.state.date_from,
                leave_date_to: this.state.leave_unit === "full_day" ? this.state.date_to : this.state.date_from,
                leave_days_count: ctx.calculation?.days_count || 1,
                leave_handover_employee_id: this.state.handover_employee_id ? Number(this.state.handover_employee_id) : false,
                leave_handover_note: this.state.handover_note.trim(),
                description: this.state.reason.trim(),
                attachment_ids: this.state.attachments.map((a) => a.id),
                client_submit_key: this.clientSubmitKey,
            };
            const res = await this.orm.call("tp.request", "tp_save_request", [payload, Boolean(submit)]);
            if (!res?.ok) {
                this.state.fieldErrors = res?.field_errors || [];
                this.state.attempt++;
                return;
            }
            this.notification.add(
                submit
                    ? `Đã gửi đơn nghỉ phép ${res.code} (Chờ duyệt). Quản lý trực tiếp và Admin hệ thống đã nhận được đơn.`
                    : `Đã lưu nháp đơn nghỉ phép ${res.code}. Đơn chưa được gửi duyệt.`,
                { type: "success" }
            );
            this.props.onSaved?.(res);
            this.props.close();
        } catch (err) {
            this.state.serverError = saveError(err, { verb: submit ? "gửi đơn nghỉ phép" : "lưu nháp đơn nghỉ phép" });
            this.state.attempt++;
        } finally {
            this.state.submitting = false;
        }
    }
}

export class TpLateArrivalDialog extends Component {
    static template = "tp_request.AttendanceLateDialog";
    static components = { Dialog, InlineErrors, TpTime24Field };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        const initDate = this.props.defaultDate || todayIso();
        this.clientSubmitKey = makeSubmitKey();
        this.state = proxy({
            loading: true,
            recalculating: false,
            submitting: false,
            uploading: false,
            ctx: null,
            late_date: initDate,
            expected_time: "09:00",
            reason: "",
            attachments: [],
            fieldErrors: [],
            serverError: null,
            attempt: 0,
        });
        onWillStart(() => this.loadContext());
    }

    async loadContext(quiet = false) {
        if (!quiet) {
            this.state.loading = true;
        } else {
            this.state.recalculating = true;
        }
        try {
            const ctx = await this.orm.call("tp.request", "tp_attendance_late_context", [], {
                late_date: this.state.late_date || false,
                expected_time: this.state.expected_time || false,
            });
            this.state.ctx = ctx;
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải thông tin đơn xin đi muộn", write: false });
            this.state.attempt++;
        } finally {
            this.state.loading = false;
            this.state.recalculating = false;
        }
    }

    onDateChange(ev) {
        this.state.late_date = ev.target.value;
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_late_date");
        this.loadContext(true);
    }

    onExpectedTimeChange(val) {
        this.state.expected_time = val || "";
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_late_expected");
        this.loadContext(true);
    }

    onReasonInput(ev) {
        this.state.reason = ev.target.value;
        this.state.fieldErrors = this.state.fieldErrors.filter((e) => e.id !== "req_description");
    }

    async onFileChange(ev) {
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        if (!files.length) return;
        this.state.uploading = true;
        this.state.serverError = null;
        try {
            for (const f of files) {
                const att = await uploadRequestAttachment(f);
                this.state.attachments.push(att);
            }
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải tệp đính kèm" });
            this.state.attempt++;
        } finally {
            this.state.uploading = false;
        }
    }

    removeAttachment(attId) {
        this.state.attachments = this.state.attachments.filter((a) => a.id !== attId);
    }

    validate(isSubmit) {
        const errs = [];
        const ctx = this.state.ctx;
        if (!this.state.late_date) {
            errs.push({ id: "req_late_date", label: "Ngày xin đi muộn", location: "Thời gian đi muộn", message: "Vui lòng chọn ngày xin đi muộn." });
        }
        if (!this.state.expected_time) {
            errs.push({ id: "req_late_expected", label: "Giờ dự kiến có mặt", location: "Thời gian đi muộn", message: "Vui lòng chọn giờ dự kiến có mặt." });
        }
        if (isSubmit) {
            if (!this.state.reason.trim()) {
                errs.push({ id: "req_description", label: "Lý do đi muộn", location: "Nội dung đơn", message: "Vui lòng nhập lý do xin đi muộn." });
            }
            if (ctx?.calculation && !ctx.calculation.ok && ctx.calculation.error) {
                errs.push({
                    id: ctx.calculation.field_id || "req_late_expected",
                    label: "Thời gian đi muộn",
                    location: "Lịch làm việc",
                    message: ctx.calculation.error,
                });
            }
            if (ctx?.overlap_error) {
                errs.push({ id: "req_late_date", label: "Trùng đơn đi muộn", location: "Thời gian đi muộn", message: ctx.overlap_error });
            }
            if (ctx?.period_lock_error) {
                errs.push({ id: "req_late_date", label: "Kỳ công đã chốt", location: "Thời gian đi muộn", message: ctx.period_lock_error });
            }
            if (ctx && !ctx.can_submit_route) {
                errs.push({
                    id: "req_late_date",
                    label: "Người nhận xử lý",
                    location: "Định tuyến duyệt",
                    message: (ctx.route_missing_reasons || [])[0] || "Chưa có người xử lý hợp lệ trong công ty.",
                });
            }
        }
        return errs;
    }

    async save(submit = true) {
        if (this.state.submitting || this.state.uploading) return;
        this.state.serverError = null;
        const errs = this.validate(submit);
        if (errs.length) {
            this.state.fieldErrors = errs;
            this.state.attempt++;
            return;
        }
        this.state.fieldErrors = [];
        this.state.submitting = true;
        try {
            const ctx = this.state.ctx || {};
            const payload = {
                type_id: ctx.type_id,
                late_date: this.state.late_date,
                late_expected_time: this.state.expected_time,
                description: this.state.reason.trim(),
                attachment_ids: this.state.attachments.map((a) => a.id),
                client_submit_key: this.clientSubmitKey,
            };
            const res = await this.orm.call("tp.request", "tp_save_request", [payload, Boolean(submit)]);
            if (!res?.ok) {
                this.state.fieldErrors = res?.field_errors || [];
                this.state.attempt++;
                return;
            }
            this.notification.add(
                submit
                    ? `Đã gửi đơn xin đi muộn ${res.code} (Chờ duyệt). Quản lý trực tiếp và Admin hệ thống đã nhận được đơn.`
                    : `Đã lưu nháp đơn xin đi muộn ${res.code}. Đơn chưa được gửi duyệt.`,
                { type: "success" }
            );
            this.props.onSaved?.(res);
            this.props.close();
        } catch (err) {
            this.state.serverError = saveError(err, { verb: submit ? "gửi đơn xin đi muộn" : "lưu nháp đơn xin đi muộn" });
            this.state.attempt++;
        } finally {
            this.state.submitting = false;
        }
    }
}

export class TpAttDecisionDialog extends Component {
    static template = "tp_request.AttendanceDecisionDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({
            note: "",
            busy: false,
            fieldErrors: [],
            serverError: null,
            attempt: 0,
        });
    }

    get meta() {
        const map = {
            approve: {
                title: "Phê duyệt đơn",
                btn: "Xác nhận phê duyệt",
                btnClass: "btn-success",
                requireNote: false,
                label: "Nhận xét phê duyệt (tùy chọn)",
                placeholder: "Nhập ghi chú nếu cần…",
                verb: "phê duyệt đơn",
            },
            return: {
                title: "Yêu cầu bổ sung thông tin",
                btn: "Gửi yêu cầu bổ sung",
                btnClass: "btn-warning",
                requireNote: true,
                label: "Nội dung cần người gửi bổ sung",
                placeholder: "Ghi rõ thông tin còn thiếu hoặc cần làm rõ…",
                verb: "yêu cầu bổ sung",
            },
            reject: {
                title: "Từ chối đơn",
                btn: "Xác nhận từ chối",
                btnClass: "btn-danger",
                requireNote: true,
                label: "Lý do từ chối",
                placeholder: "Nhập lý do từ chối rõ ràng…",
                verb: "từ chối đơn",
            },
            withdraw: {
                title: "Thu hồi đơn",
                btn: "Xác nhận thu hồi",
                btnClass: "btn-outline-danger",
                requireNote: false,
                label: "Lý do thu hồi (tùy chọn)",
                placeholder: "Ví dụ: thay đổi kế hoạch làm việc…",
                verb: "thu hồi đơn",
            },
            invalidate: {
                title: "Vô hiệu lực đơn đã duyệt",
                btn: "Xác nhận vô hiệu lực",
                btnClass: "btn-danger",
                requireNote: true,
                label: "Lý do vô hiệu lực",
                placeholder: "Nhập lý do hủy hiệu lực đơn đã duyệt…",
                verb: "vô hiệu lực đơn",
            },
        };
        return map[this.props.kind] || map.approve;
    }

    async confirm() {
        if (this.state.busy) return;
        this.state.serverError = null;
        const note = this.state.note.trim();
        if (this.meta.requireNote && !note) {
            this.state.fieldErrors = [{
                id: "tp_att_dec_note",
                label: this.meta.label,
                location: this.meta.title,
                message: `Vui lòng nhập ${this.meta.label.toLowerCase()}.`,
            }];
            this.state.attempt++;
            return;
        }
        this.state.fieldErrors = [];
        this.state.busy = true;
        const r = this.props.row;
        try {
            if (this.props.kind === "approve") {
                await this.orm.call("tp.request", "action_approve_step", [[r.id]], {
                    note,
                    expected_version: r.version,
                });
                this.notification.add(`Đã phê duyệt đơn ${r.code}. Hiệu lực đã được áp dụng ngay.`, { type: "success" });
            } else if (this.props.kind === "return") {
                await this.orm.call("tp.request", "action_return", [[r.id], note], {
                    expected_version: r.version,
                });
                this.notification.add(`Đã gửi yêu cầu bổ sung cho đơn ${r.code}.`, { type: "info" });
            } else if (this.props.kind === "reject") {
                await this.orm.call("tp.request", "action_reject", [[r.id], note], {
                    expected_version: r.version,
                });
                this.notification.add(`Đã từ chối đơn ${r.code}.`, { type: "info" });
            } else if (this.props.kind === "withdraw") {
                await this.orm.call("tp.request", "action_withdraw", [[r.id]], {
                    reason: note,
                    expected_version: r.version,
                });
                this.notification.add(`Đã thu hồi đơn ${r.code}.`, { type: "info" });
            } else if (this.props.kind === "invalidate") {
                await this.orm.call("tp.request", "action_invalidate", [[r.id], note], {
                    expected_version: r.version,
                });
                this.notification.add(`Đã vô hiệu lực đơn ${r.code} và gỡ hiệu lực chấm công.`, { type: "info" });
            }
            this.props.onDone?.();
            this.props.close();
        } catch (err) {
            this.state.serverError = saveError(err, { verb: this.meta.verb });
            this.state.attempt++;
        } finally {
            this.state.busy = false;
        }
    }
}

export const tpAttRequestDialogsService = {
    dependencies: ["dialog", "action"],
    start(env, { dialog, action }) {
        return {
            openLeaveDialog({ defaultDate = "", onSaved = null } = {}) {
                dialog.add(TpLeaveRequestDialog, { defaultDate, onSaved });
            },
            openLateDialog({ defaultDate = "", onSaved = null } = {}) {
                dialog.add(TpLateArrivalDialog, { defaultDate, onSaved });
            },
            openDecisionDialog({ row, kind, onDone = null }) {
                dialog.add(TpAttDecisionDialog, { row, kind, onDone });
            },
            openRequestDetail(requestId) {
                if (!requestId) return;
                openRequestDetail(action, requestId);
            },
        };
    },
};

registry.category("services").add("tp_att_request_dialogs", tpAttRequestDialogsService);
