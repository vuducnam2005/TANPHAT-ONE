/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { TpTime24Field } from "@tp_web_home/inputs/time24";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

function readCsrfToken() {
    if (window.odoo && window.odoo.csrf_token) {
        return window.odoo.csrf_token;
    }
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
}

/**
 * 2-Step "Tạo yêu cầu" dialog inside Chấm công (DEC-081 §5).
 * Step 1: Compact grouped cards (3 user-friendly sections, all 8 attendance request types, zero technical jargon).
 * Step 2: Type-specific form, auto-filled HR identity & direct manager, live backend preview,
 *         collapsible optional details, "Đơn sẽ được gửi đến" strip (with mandatory direct-manager block),
 *         idempotent submit key & double-click lock.
 */
export class TpAttCreateRequestDialog extends Component {
    static template = "tp_request.AttCreateRequestDialog";
    static components = { Dialog, InlineErrors, TpTime24Field };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.submitKey = uuid();
        const initialHandler = this.props.initialHandlerKind || this.forcedHandlerKind || "";
        const initialDate = this.props.initialDate || this.props.defaultDate || "";
        this.state = proxy({
            loading: true,
            previewLoading: false,
            saving: false,
            uploading: false,
            bootstrap: null,
            preview: null,
            step: initialHandler || this.props.requestId ? 2 : 1,
            selectedHandler: initialHandler,
            selectedTypeId: 0,
            editingId: this.props.requestId ? Number(this.props.requestId) : 0,
            showAllRecipients: false,
            // Common fields
            title: "",
            description: "",
            projectId: "",
            attachments: [],
            // 1. Leave
            leaveKind: "annual",
            leaveUnit: "full_day",
            leaveDateFrom: initialDate,
            leaveDateTo: initialDate,
            handoverEmployeeId: "",
            handoverNote: "",
            // 2. Late arrival
            lateDate: initialDate,
            lateExpectedTime: "",
            // 3. Early leave
            earlyDate: initialDate,
            earlyExpectedTime: "",
            // 4 & 5. Attendance supplement & correction
            attSupplementKind: "missing_out",
            attWorkDate: initialDate,
            attRequestedIn: "",
            attRequestedOut: "",
            // 6. Business trip / onsite work
            tripKind: "business_trip",
            tripDateFrom: initialDate,
            tripDateTo: initialDate,
            tripDestination: "",
            tripTransport: "",
            // 7. Overtime
            otDate: initialDate,
            otTimeFrom: "",
            otTimeTo: "",
            otWorkContent: "",
            // 8. Shift swap / comp work
            swapKind: "shift_swap",
            swapFromDate: initialDate,
            swapToDate: "",
            swapFromShift: "",
            swapToShift: "",
            // Errors
            fieldErrors: [],
            serverError: null,
            attempt: 0,
        });

        onWillStart(() => this.loadBootstrap());
    }

    get forcedHandlerKind() {
        return "";
    }

    get dialogTitle() {
        if (this.state.editingId) {
            const code = this.state.bootstrap?.existing?.code || "";
            return code ? `Chỉnh sửa yêu cầu ${code}` : "Chỉnh sửa yêu cầu chấm công";
        }
        if (this.state.step === 1) {
            return "Tạo yêu cầu chấm công";
        }
        const meta = this.selectedTypeMeta;
        return meta ? `Tạo yêu cầu: ${meta.name}` : "Tạo yêu cầu chấm công";
    }

    get allTypeCards() {
        const groups = this.state.bootstrap?.groups || [];
        return groups.flatMap((g) => g.items || []);
    }

    get selectedTypeMeta() {
        return this.allTypeCards.find((item) => item.handler_kind === this.state.selectedHandler) || null;
    }

    get canSubmitRoute() {
        return Boolean(this.state.bootstrap?.can_submit_route);
    }

    get visibleRecipients() {
        const all = this.state.bootstrap?.recipients || [];
        if (this.state.showAllRecipients || all.length <= 4) {
            return all;
        }
        return all.slice(0, 4);
    }

    get hiddenRecipientCount() {
        const all = this.state.bootstrap?.recipients || [];
        if (this.state.showAllRecipients || all.length <= 4) {
            return 0;
        }
        return all.length - 4;
    }

    sameId(a, b) {
        return String(a ?? "") === String(b ?? "");
    }

    formatFileSize(bytes) {
        const n = Number(bytes || 0);
        if (n >= 1024 * 1024) {
            return `${(n / (1024 * 1024)).toFixed(1)} MB`;
        }
        if (n >= 1024) {
            return `${Math.round(n / 1024)} KB`;
        }
        return `${n} B`;
    }

    hasErr(id) {
        return this.state.fieldErrors.some((e) => e.id === id);
    }

    async loadBootstrap() {
        this.state.loading = true;
        this.state.serverError = null;
        try {
            const data = await this.orm.call("tp.request", "tp_attendance_request_form_bootstrap", [
                this.props.initialDate || this.props.defaultDate || false,
                this.state.selectedHandler || false,
                this.state.editingId || false,
            ]);
            this.state.bootstrap = data;
            const defaultDate = data.initial_date || data.today || "";
            const ex = data.existing;
            if (ex) {
                this.state.editingId = ex.id;
                this.state.selectedHandler = ex.handler_kind;
                this.state.selectedTypeId = ex.type_id;
                this.state.step = 2;
                this.state.title = ex.title || "";
                this.state.description = ex.description || "";
                this.state.projectId = ex.project_id ? String(ex.project_id) : "";
                this.state.attachments = ex.attachments || [];
                this.state.leaveKind = ex.leave_kind || "annual";
                this.state.leaveUnit = ex.leave_unit || "full_day";
                this.state.leaveDateFrom = ex.leave_date_from || defaultDate;
                this.state.leaveDateTo = ex.leave_date_to || ex.leave_date_from || defaultDate;
                this.state.handoverEmployeeId = ex.leave_handover_employee_id ? String(ex.leave_handover_employee_id) : "";
                this.state.handoverNote = ex.leave_handover_note || "";
                this.state.lateDate = ex.late_date || defaultDate;
                this.state.lateExpectedTime = ex.late_expected_time || "";
                this.state.earlyDate = ex.early_date || defaultDate;
                this.state.earlyExpectedTime = ex.early_expected_time || "";
                this.state.attSupplementKind = ex.att_supplement_kind || "missing_out";
                this.state.attWorkDate = ex.att_work_date || defaultDate;
                this.state.attRequestedIn = ex.att_requested_in || "";
                this.state.attRequestedOut = ex.att_requested_out || "";
                this.state.tripKind = ex.trip_kind || "business_trip";
                this.state.tripDateFrom = ex.leave_date_from || defaultDate;
                this.state.tripDateTo = ex.leave_date_to || ex.leave_date_from || defaultDate;
                this.state.tripDestination = ex.trip_destination || "";
                this.state.tripTransport = ex.trip_transport || "";
                this.state.otDate = ex.ot_date || defaultDate;
                this.state.otTimeFrom = ex.ot_time_from || "";
                this.state.otTimeTo = ex.ot_time_to || "";
                this.state.otWorkContent = ex.ot_work_content || "";
                this.state.swapKind = ex.swap_kind || "shift_swap";
                this.state.swapFromDate = ex.swap_from_date || defaultDate;
                this.state.swapToDate = ex.swap_to_date || "";
                this.state.swapFromShift = ex.swap_from_shift || "";
                this.state.swapToShift = ex.swap_to_shift || "";
            } else {
                this.state.leaveDateFrom = this.state.leaveDateFrom || defaultDate;
                this.state.leaveDateTo = this.state.leaveDateTo || this.state.leaveDateFrom;
                this.state.lateDate = this.state.lateDate || defaultDate;
                this.state.earlyDate = this.state.earlyDate || defaultDate;
                this.state.attWorkDate = this.state.attWorkDate || defaultDate;
                this.state.tripDateFrom = this.state.tripDateFrom || defaultDate;
                this.state.tripDateTo = this.state.tripDateTo || this.state.tripDateFrom;
                this.state.otDate = this.state.otDate || defaultDate;
                this.state.swapFromDate = this.state.swapFromDate || defaultDate;
                if (data.schedule?.start_str && data.schedule?.end_str && !this.state.swapFromShift) {
                    this.state.swapFromShift = `${data.schedule.start_str}-${data.schedule.end_str}`;
                }
                if (this.state.selectedHandler) {
                    const card = this.selectedTypeMeta;
                    if (card) {
                        this.state.selectedTypeId = card.id;
                        this.state.step = 2;
                    } else {
                        this.state.step = 1;
                    }
                }
            }
            if (this.state.step === 2 && this.state.selectedHandler) {
                await this.refreshPreview();
            }
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải biểu mẫu yêu cầu chấm công", write: false });
            this.state.attempt++;
        } finally {
            this.state.loading = false;
        }
    }

    async chooseType(card) {
        this.state.selectedHandler = card.handler_kind;
        this.state.selectedTypeId = card.id;
        this.state.step = 2;
        this.state.fieldErrors = [];
        this.state.serverError = null;
        this.state.preview = null;
        this.submitKey = uuid();
        await this.refreshPreview();
    }

    backToTypeSelect() {
        if (this.state.editingId) {
            return;
        }
        this.state.step = 1;
        this.state.fieldErrors = [];
        this.state.serverError = null;
    }

    toggleShowAllRecipients() {
        this.state.showAllRecipients = !this.state.showAllRecipients;
    }

    _previewParams() {
        const hk = this.state.selectedHandler;
        const base = { request_id: this.state.editingId || 0 };
        if (hk === "leave_request") {
            return {
                ...base,
                leave_date_from: this.state.leaveDateFrom,
                leave_date_to: this.state.leaveUnit === "full_day" ? this.state.leaveDateTo : this.state.leaveDateFrom,
                leave_unit: this.state.leaveUnit,
            };
        }
        if (hk === "late_arrival") {
            return { ...base, late_date: this.state.lateDate, late_expected_time: this.state.lateExpectedTime };
        }
        if (hk === "early_leave") {
            return { ...base, early_date: this.state.earlyDate, early_expected_time: this.state.earlyExpectedTime };
        }
        if (hk === "attendance_supplement" || hk === "attendance_correction") {
            return { ...base, att_work_date: this.state.attWorkDate };
        }
        if (hk === "business_trip") {
            return { ...base, leave_date_from: this.state.tripDateFrom, leave_date_to: this.state.tripDateTo };
        }
        if (hk === "overtime_request") {
            return { ...base, ot_date: this.state.otDate, ot_time_from: this.state.otTimeFrom, ot_time_to: this.state.otTimeTo };
        }
        if (hk === "shift_swap") {
            return {
                ...base,
                swap_kind: this.state.swapKind,
                swap_from_date: this.state.swapFromDate,
                swap_to_date: this.state.swapToDate,
                swap_from_shift: this.state.swapFromShift,
                swap_to_shift: this.state.swapToShift,
            };
        }
        return base;
    }

    async refreshPreview() {
        if (!this.state.selectedHandler) {
            return;
        }
        this.state.previewLoading = true;
        try {
            const res = await this.orm.call("tp.request", "tp_attendance_request_preview", [
                this.state.selectedHandler,
                this._previewParams(),
            ]);
            this.state.preview = res;
            // For shift swap, sync auto-detected current shift if empty
            if (this.state.selectedHandler === "shift_swap" && res?.calculation?.from_shift && !this.state.swapFromShift) {
                this.state.swapFromShift = res.calculation.from_shift;
            }
        } catch {
            // Non-blocking live preview; final validation always runs authoritatively on save/submit.
        } finally {
            this.state.previewLoading = false;
        }
    }

    sameId(a, b) {
        return a !== "" && a !== null && a !== undefined && String(a) === String(b);
    }

    setField(key, ev) {
        this.state[key] = ev.target.value;
    }

    setSwapField(key, ev) {
        this.state[key] = ev.target.value;
        this.onSwapFieldChange();
    }

    onAttInChange(val) {
        this.state.attRequestedIn = val;
    }

    onAttOutChange(val) {
        this.state.attRequestedOut = val;
    }

    onLeaveFromChange(ev) {
        this.state.leaveDateFrom = ev.target.value;
        if (!this.state.leaveDateTo || this.state.leaveUnit !== "full_day" || this.state.leaveDateTo < this.state.leaveDateFrom) {
            this.state.leaveDateTo = this.state.leaveDateFrom;
        }
        this.refreshPreview();
    }

    onLeaveToChange(ev) {
        this.state.leaveDateTo = ev.target.value;
        this.refreshPreview();
    }

    onLeaveUnitChange(ev) {
        this.state.leaveUnit = ev.target.value;
        if (this.state.leaveUnit !== "full_day") {
            this.state.leaveDateTo = this.state.leaveDateFrom;
        }
        this.refreshPreview();
    }

    onLateDateChange(ev) {
        this.state.lateDate = ev.target.value;
        this.refreshPreview();
    }

    onLateTimeChange(val) {
        this.state.lateExpectedTime = val;
        this.refreshPreview();
    }

    onEarlyDateChange(ev) {
        this.state.earlyDate = ev.target.value;
        this.refreshPreview();
    }

    onEarlyTimeChange(val) {
        this.state.earlyExpectedTime = val;
        this.refreshPreview();
    }

    onAttWorkDateChange(ev) {
        this.state.attWorkDate = ev.target.value;
        this.refreshPreview();
    }

    onAttSupplementKindChange(ev) {
        this.state.attSupplementKind = ev.target.value;
    }

    onTripFromChange(ev) {
        this.state.tripDateFrom = ev.target.value;
        if (!this.state.tripDateTo || this.state.tripDateTo < this.state.tripDateFrom) {
            this.state.tripDateTo = this.state.tripDateFrom;
        }
        this.refreshPreview();
    }

    onTripToChange(ev) {
        this.state.tripDateTo = ev.target.value;
        this.refreshPreview();
    }

    onOtDateChange(ev) {
        this.state.otDate = ev.target.value;
        this.refreshPreview();
    }

    onOtFromChange(val) {
        this.state.otTimeFrom = val;
        this.refreshPreview();
    }

    onOtToChange(val) {
        this.state.otTimeTo = val;
        this.refreshPreview();
    }

    onSwapFieldChange() {
        this.refreshPreview();
    }

    async onFileSelected(ev) {
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        if (!files.length) {
            return;
        }
        this.state.uploading = true;
        this.state.serverError = null;
        try {
            for (const file of files) {
                if (file.size > MAX_UPLOAD_BYTES) {
                    this.state.fieldErrors = [
                        ...this.state.fieldErrors,
                        { id: "req_attachments", label: "Tệp đính kèm", message: `Tệp "${file.name}" vượt quá giới hạn 15 MB.` },
                    ];
                    this.state.attempt++;
                    continue;
                }
                const form = new FormData();
                form.append("file", file);
                form.append("csrf_token", readCsrfToken());
                if (this.state.editingId) {
                    form.append("request_id", String(this.state.editingId));
                }
                const resp = await fetch("/tp_request/attachment/upload", {
                    method: "POST",
                    body: form,
                    credentials: "same-origin",
                });
                const json = await resp.json();
                if (!resp.ok || !json.ok) {
                    this.state.fieldErrors = [
                        ...this.state.fieldErrors,
                        { id: "req_attachments", label: "Tệp đính kèm", message: json.error || `Không tải lên được "${file.name}".` },
                    ];
                    this.state.attempt++;
                } else if (json.attachment) {
                    this.state.attachments = [...this.state.attachments, json.attachment];
                }
            }
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải tệp đính kèm" });
            this.state.attempt++;
        } finally {
            this.state.uploading = false;
        }
    }

    async removeAttachment(att) {
        try {
            const form = new FormData();
            form.append("csrf_token", readCsrfToken());
            await fetch(`/tp_request/attachment/${att.id}/delete`, {
                method: "POST",
                body: form,
                credentials: "same-origin",
            });
            this.state.attachments = this.state.attachments.filter((a) => a.id !== att.id);
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "gỡ tệp đính kèm" });
            this.state.attempt++;
        }
    }

    _buildPayload(submit) {
        const hk = this.state.selectedHandler;
        const typeMeta = this.selectedTypeMeta;
        const payload = {
            id: this.state.editingId || false,
            type_id: this.state.selectedTypeId || typeMeta?.id || false,
            title: this.state.title.trim(),
            description: this.state.description.trim(),
            attachment_ids: this.state.attachments.map((a) => a.id),
            client_submit_key: submit ? this.submitKey : "",
        };
        if (this.state.projectId) {
            payload.project_id = Number(this.state.projectId);
        }
        if (hk === "leave_request") {
            payload.leave_kind = this.state.leaveKind;
            payload.leave_unit = this.state.leaveUnit;
            payload.leave_date_from = this.state.leaveDateFrom;
            payload.leave_date_to = this.state.leaveUnit === "full_day" ? this.state.leaveDateTo : this.state.leaveDateFrom;
            payload.leave_handover_employee_id = this.state.handoverEmployeeId ? Number(this.state.handoverEmployeeId) : false;
            payload.leave_handover_note = this.state.handoverNote.trim();
        } else if (hk === "late_arrival") {
            payload.late_date = this.state.lateDate;
            payload.late_expected_time = this.state.lateExpectedTime.trim();
        } else if (hk === "early_leave") {
            payload.early_date = this.state.earlyDate;
            payload.early_expected_time = this.state.earlyExpectedTime.trim();
        } else if (hk === "attendance_supplement") {
            payload.att_supplement_kind = this.state.attSupplementKind;
            payload.att_work_date = this.state.attWorkDate;
            if (this.state.attSupplementKind !== "missing_out") {
                payload.att_requested_in = this.state.attRequestedIn.trim();
            }
            if (this.state.attSupplementKind !== "missing_in") {
                payload.att_requested_out = this.state.attRequestedOut.trim();
            }
        } else if (hk === "attendance_correction") {
            payload.att_work_date = this.state.attWorkDate;
            payload.att_requested_in = this.state.attRequestedIn.trim();
            payload.att_requested_out = this.state.attRequestedOut.trim();
        } else if (hk === "business_trip") {
            payload.trip_kind = this.state.tripKind;
            payload.leave_date_from = this.state.tripDateFrom;
            payload.leave_date_to = this.state.tripDateTo;
            payload.trip_destination = this.state.tripDestination.trim();
            payload.trip_transport = this.state.tripTransport.trim();
        } else if (hk === "overtime_request") {
            payload.ot_date = this.state.otDate;
            payload.ot_time_from = this.state.otTimeFrom.trim();
            payload.ot_time_to = this.state.otTimeTo.trim();
            payload.ot_work_content = this.state.otWorkContent.trim();
        } else if (hk === "shift_swap") {
            payload.swap_kind = this.state.swapKind;
            payload.swap_from_date = this.state.swapFromDate;
            payload.swap_to_date = this.state.swapToDate;
            payload.swap_from_shift = this.state.swapFromShift.trim();
            payload.swap_to_shift = this.state.swapToShift.trim();
        }
        return payload;
    }

    async _submitForm(submit) {
        if (this.state.saving || this.state.uploading) {
            return;
        }
        this.state.fieldErrors = [];
        this.state.serverError = null;
        if (submit && !this.canSubmitRoute) {
            this.state.fieldErrors = [{
                id: "req_route",
                label: "Quản lý trực tiếp",
                message: this.state.bootstrap?.direct_manager_warning || "Chưa có Quản lý trực tiếp hợp lệ để gửi đơn; bạn chỉ có thể lưu nháp.",
            }];
            this.state.attempt++;
            return;
        }
        this.state.saving = true;
        try {
            const payload = this._buildPayload(submit);
            const res = await this.orm.call("tp.request", "tp_save_request", [payload, submit]);
            if (!res?.ok) {
                this.state.fieldErrors = res?.field_errors || [{
                    id: "req_form",
                    label: "Kiểm tra biểu mẫu",
                    message: "Vui lòng kiểm tra lại các thông tin bắt buộc.",
                }];
                this.state.attempt++;
                return;
            }
            if (submit && res.approval_state !== "pending") {
                this.state.serverError = {
                    title: "Đơn chưa được chuyển sang Chờ duyệt",
                    message: "Hệ thống ghi nhận hồ sơ chưa ở trạng thái Chờ duyệt. Vui lòng kiểm tra lại trước khi đóng.",
                };
                this.state.attempt++;
                return;
            }
            const name = this.selectedTypeMeta?.name || "yêu cầu";
            this.notification.add(
                submit
                    ? `Đã gửi ${name} (${res.code}) tới Quản lý trực tiếp và Admin hệ thống.`
                    : `Đã lưu bản nháp ${name} (${res.code}).`,
                { type: "success" }
            );
            this.props.onSaved?.(res);
            this.props.close();
        } catch (err) {
            // Keep ALL user input intact and never close dialog on error (§5)
            this.state.serverError = saveError(err, { verb: submit ? "gửi yêu cầu" : "lưu bản nháp" });
            this.state.attempt++;
        } finally {
            this.state.saving = false;
        }
    }

    onSaveDraft() {
        return this._submitForm(false);
    }

    onSubmit() {
        return this._submitForm(true);
    }
}

/** Backward-compatible shortcuts for Công của tôi quick buttons. */
export class TpLeaveRequestDialog extends TpAttCreateRequestDialog {
    get forcedHandlerKind() {
        return "leave_request";
    }
}

export class TpLateArrivalDialog extends TpAttCreateRequestDialog {
    get forcedHandlerKind() {
        return "late_arrival";
    }
}

/** Decision / Action dialog (Approve / Return / Reject / Withdraw / Invalidate). */
export class TpAttDecisionDialog extends Component {
    static template = "tp_request.AttDecisionDialog";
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

    get record() {
        return this.props.record || this.props.row || {};
    }

    get mode() {
        return this.props.mode || this.props.kind || "approve";
    }

    get title() {
        const titles = {
            approve: "Phê duyệt yêu cầu chấm công",
            return: "Yêu cầu bổ sung thông tin",
            reject: "Từ chối yêu cầu chấm công",
            withdraw: "Thu hồi yêu cầu chấm công",
            invalidate: "Vô hiệu lực đơn đã duyệt",
        };
        return titles[this.mode] || "Xử lý yêu cầu";
    }

    get noteRequired() {
        return ["return", "reject", "invalidate"].includes(this.mode) || Boolean(this.props.requireNote);
    }

    get noteLabel() {
        const labels = {
            approve: "Nhận xét phê duyệt",
            return: "Nội dung yêu cầu người gửi bổ sung",
            reject: "Lý do từ chối",
            withdraw: "Lý do thu hồi (không bắt buộc)",
            invalidate: "Lý do vô hiệu lực sau duyệt",
        };
        return labels[this.mode] || "Ghi chú";
    }

    get confirmLabel() {
        const labels = {
            approve: "Xác nhận phê duyệt",
            return: "Gửi yêu cầu bổ sung",
            reject: "Xác nhận từ chối",
            withdraw: "Xác nhận thu hồi",
            invalidate: "Xác nhận vô hiệu lực",
        };
        return labels[this.mode] || "Xác nhận";
    }

    get confirmClass() {
        if (this.mode === "approve") return "btn btn-success";
        if (this.mode === "reject" || this.mode === "invalidate") return "btn btn-danger";
        if (this.mode === "return") return "btn btn-warning";
        return "btn btn-primary";
    }

    setNote(ev) {
        this.state.note = ev.target.value;
    }

    async onConfirm() {
        if (this.state.busy) return;
        this.state.fieldErrors = [];
        this.state.serverError = null;
        const cleanNote = this.state.note.trim();
        if (this.noteRequired && !cleanNote) {
            this.state.fieldErrors = [{
                id: "att_dec_note",
                label: this.noteLabel,
                message: `Vui lòng nhập ${this.noteLabel.toLowerCase()}.`,
            }];
            this.state.attempt++;
            return;
        }
        this.state.busy = true;
        try {
            const rec = this.record;
            const recId = Number(rec.id);
            const version = Number(rec.version);
            if (this.mode === "approve") {
                await this.orm.call("tp.request", "action_approve_step", [[recId]], {
                    note: cleanNote,
                    expected_version: version,
                });
                this.notification.add(`Đã phê duyệt ${rec.code}.`, { type: "success" });
            } else if (this.mode === "return") {
                await this.orm.call("tp.request", "action_return", [[recId]], {
                    reason: cleanNote,
                    expected_version: version,
                });
                this.notification.add(`Đã yêu cầu bổ sung ${rec.code}.`, { type: "success" });
            } else if (this.mode === "reject") {
                await this.orm.call("tp.request", "action_reject", [[recId]], {
                    reason: cleanNote,
                    expected_version: version,
                });
                this.notification.add(`Đã từ chối ${rec.code}.`, { type: "success" });
            } else if (this.mode === "withdraw") {
                await this.orm.call("tp.request", "action_withdraw", [[recId]], {
                    reason: cleanNote,
                    expected_version: version,
                });
                this.notification.add(`Đã thu hồi ${rec.code}.`, { type: "success" });
            } else if (this.mode === "invalidate") {
                await this.orm.call("tp.request", "action_invalidate", [[recId]], {
                    reason: cleanNote,
                    expected_version: version,
                });
                this.notification.add(`Đã vô hiệu lực ${rec.code}.`, { type: "success" });
            }
            this.props.onDone?.();
            this.props.close();
        } catch (err) {
            this.state.serverError = saveError(err, { verb: this.title.toLowerCase() });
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
            openCreateDialog({ initialDate = "", initialHandlerKind = "", requestId = 0, onSaved = null } = {}) {
                dialog.add(TpAttCreateRequestDialog, { initialDate, initialHandlerKind, requestId, onSaved });
            },
            openLeaveDialog({ defaultDate = "", onSaved = null } = {}) {
                dialog.add(TpLeaveRequestDialog, { initialDate: defaultDate, onSaved });
            },
            openLateDialog({ defaultDate = "", onSaved = null } = {}) {
                dialog.add(TpLateArrivalDialog, { initialDate: defaultDate, onSaved });
            },
            openDecisionDialog({ row = null, record = null, kind = "", mode = "", onDone = null } = {}) {
                dialog.add(TpAttDecisionDialog, {
                    record: record || row,
                    mode: mode || kind || "approve",
                    onDone,
                });
            },
            openRequestDetail(requestId) {
                if (!requestId) return;
                const url = `/app/cham-cong/yeu-cau?don=${Number(requestId)}`;
                try {
                    window.history.pushState(window.history.state, "", url);
                } catch {
                    // ignore
                }
                action.doAction("tp_request.action_att_requests_hub");
            },
        };
    },
};

registry.category("services").add("tp_att_request_dialogs", tpAttRequestDialogsService);
