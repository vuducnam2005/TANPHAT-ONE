import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const ALLOWED_MIME_TYPES = new Set(["image/jpeg", "image/jpg", "image/png", "image/webp"]);

const SYNC_TONE = {
    confirmed: "good",
    pending_send: "info",
    processing: "info",
    pending_suspend: "warn",
    suspended: "muted",
    pending_delete: "warn",
    deleted_confirmed: "muted",
    error: "danger",
    unverified: "warn",
    unregistered: "neutral",
};

const DESIRED_TONE = {
    active: "good",
    archived_suspended: "warn",
    deleted: "danger",
    unregistered: "neutral",
};

const ACTIVE_SYNC_STATES = new Set(["pending_send", "processing", "pending_suspend", "pending_delete"]);

function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Không thể đọc tệp ảnh từ máy tính."));
        reader.readAsDataURL(file);
    });
}

/**
 * Confirmation modal explicitly displaying employee, PIN, device, and exact deletion/suspension scope.
 */
export class FaceConfirmDialog extends Component {
    static template = "tp_hr_attendance.FaceConfirmDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.state = proxy({
            busy: false,
            serverError: null,
            attempt: 0,
        });
    }

    async confirm() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.serverError = null;
        try {
            await this.props.onConfirm();
            this.props.close();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: this.props.verb || "thực hiện thao tác" });
            this.state.attempt++;
        } finally {
            this.state.busy = false;
        }
    }
}

/**
 * Add or replace portrait photo modal with client+server validation, normalized 480x640 preview,
 * strict avatar separation notice, and optimistic version lock.
 */
export class FaceUploadDialog extends Component {
    static template = "tp_hr_attendance.FaceUploadDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        const initialRow = this.props.row || null;
        const defaultDeviceId = initialRow?.source_id || this.props.devices?.[0]?.id || "";
        this.state = proxy({
            employeeId: initialRow?.employee_id ? String(initialRow.employee_id) : "",
            employeeFilter: "",
            sourceId: defaultDeviceId ? String(defaultDeviceId) : "",
            pinOverride: initialRow?.pin || "",
            rawPhotoDataUrl: "",
            previewDataUrl: "",
            previewMeta: null,
            fileName: "",
            validating: false,
            submitting: false,
            errors: [],
            serverError: null,
            attempt: 0,
        });
    }

    get isReplace() {
        return Boolean(this.props.row?.id);
    }

    get filteredEmployees() {
        const list = this.props.employees || [];
        const q = (this.state.employeeFilter || "").trim().toLowerCase();
        if (!q) {
            return list;
        }
        return list.filter((e) => {
            const hay = `${e.name || ""} ${e.code || ""} ${e.pin || ""} ${e.department_name || ""}`.toLowerCase();
            return hay.includes(q);
        });
    }

    get selectedEmployee() {
        const id = Number(this.state.employeeId || 0);
        if (!id) {
            return null;
        }
        if (this.props.row && this.props.row.employee_id === id) {
            return {
                id,
                name: this.props.row.employee_name,
                code: this.props.row.employee_code,
                department_name: this.props.row.department_name,
                pin: this.props.row.pin,
                data_version: this.props.row.data_version,
                has_active_face: this.props.row.sync_state === "confirmed",
            };
        }
        return (this.props.employees || []).find((e) => e.id === id) || null;
    }

    get selectedDevice() {
        const id = Number(this.state.sourceId || 0);
        return (this.props.devices || []).find((d) => d.id === id) || null;
    }

    onEmployeeChange(ev) {
        this.state.employeeId = ev.target.value;
        const emp = this.selectedEmployee;
        this.state.pinOverride = emp?.pin || "";
        this.state.errors = [];
        this.state.serverError = null;
    }

    async onFileChange(ev) {
        const file = ev.target.files?.[0];
        this.state.errors = [];
        this.state.serverError = null;
        this.state.previewDataUrl = "";
        this.state.previewMeta = null;
        this.state.rawPhotoDataUrl = "";
        this.state.fileName = file ? file.name : "";

        if (!file) {
            return;
        }
        const mime = (file.type || "").toLowerCase();
        if (mime && !ALLOWED_MIME_TYPES.has(mime)) {
            this.state.errors = [
                {
                    id: "tp_face_file_input",
                    label: "Ảnh chân dung",
                    message:
                        "Định dạng ảnh không được hỗ trợ. Vui lòng chọn tệp JPG, PNG hoặc WEBP rõ khuôn mặt chính diện.",
                },
            ];
            this.state.attempt++;
            return;
        }
        if (file.size > MAX_UPLOAD_BYTES) {
            const mb = (file.size / (1024 * 1024)).toFixed(2);
            this.state.errors = [
                {
                    id: "tp_face_file_input",
                    label: "Ảnh chân dung",
                    message: `Dung lượng tệp quá lớn (${mb} MB, tối đa 5 MB). Vui lòng nén nhẹ hoặc chọn ảnh dưới 5 MB.`,
                },
            ];
            this.state.attempt++;
            return;
        }

        this.state.validating = true;
        try {
            const dataUrl = await readFileAsDataUrl(file);
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_validate_preview", [dataUrl]);
            if (res?.ok) {
                this.state.rawPhotoDataUrl = dataUrl;
                this.state.previewDataUrl = res.preview_data_url || "";
                this.state.previewMeta = res.meta || null;
            }
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "kiểm tra ảnh khuôn mặt" });
            this.state.attempt++;
        } finally {
            this.state.validating = false;
        }
    }

    async submit() {
        if (this.state.submitting || this.state.validating) {
            return;
        }
        const errs = [];
        if (!this.state.employeeId) {
            errs.push({ id: "tp_face_emp_select", label: "Nhân viên", message: "Vui lòng chọn nhân viên cần đăng ký khuôn mặt." });
        }
        if (!this.state.sourceId) {
            errs.push({ id: "tp_face_device_select", label: "Thiết bị", message: "Vui lòng chọn máy chấm công." });
        }
        if (!this.state.rawPhotoDataUrl || !this.state.previewDataUrl) {
            errs.push({
                id: "tp_face_file_input",
                label: "Ảnh chân dung",
                message: "Vui lòng chọn một ảnh chân dung hợp lệ đã kiểm tra xem trước trước khi gửi lên máy.",
            });
        }
        if (errs.length) {
            this.state.errors = errs;
            this.state.serverError = null;
            this.state.attempt++;
            return;
        }

        this.state.submitting = true;
        this.state.errors = [];
        this.state.serverError = null;
        try {
            const expectedVersion = this.props.row ? this.props.row.data_version : null;
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_register_photo", [
                Number(this.state.employeeId),
                this.state.rawPhotoDataUrl,
                Number(this.state.sourceId) || false,
                (this.state.pinOverride || "").trim() || null,
                expectedVersion,
            ]);
            this.props.onSubmitted?.(res);
            this.props.close();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "đăng ký dữ liệu khuôn mặt lên máy" });
            this.state.attempt++;
        } finally {
            this.state.submitting = false;
        }
    }
}

/**
 * Detail drawer/modal showing verified device telemetry, protected photo preview,
 * sync task timeline, and immutable metadata audit trail.
 */
export class FaceDetailDialog extends Component {
    static template = "tp_hr_attendance.FaceDetailDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.state = proxy({
            loading: true,
            busy: false,
            tab: "overview",
            detail: null,
            serverError: null,
            notice: "",
            attempt: 0,
        });
        onWillStart(() => this.load());
    }

    syncTone(st) {
        return SYNC_TONE[st] || "neutral";
    }

    desiredTone(st) {
        return DESIRED_TONE[st] || "neutral";
    }

    async load() {
        this.state.loading = true;
        this.state.serverError = null;
        try {
            this.state.detail = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_profile_detail", [
                this.props.profileId,
            ]);
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "tải chi tiết dữ liệu khuôn mặt", write: false });
            this.state.attempt++;
        } finally {
            this.state.loading = false;
        }
    }

    async rollbackPhoto() {
        if (this.state.busy || !this.state.detail?.id) {
            return;
        }
        this.state.busy = true;
        this.state.serverError = null;
        try {
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_rollback_photo", [
                this.state.detail.id,
            ]);
            this.state.notice = res?.message || "Đã gửi lệnh khôi phục phiên bản ảnh trước.";
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "khôi phục phiên bản ảnh trước" });
            this.state.attempt++;
        } finally {
            this.state.busy = false;
        }
    }

    async refreshSingle() {
        if (this.state.busy || !this.state.detail?.id) {
            return;
        }
        this.state.busy = true;
        this.state.serverError = null;
        try {
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_refresh_status", [
                [this.state.detail.id],
                this.state.detail.source_id || false,
            ]);
            this.state.notice = res?.message || "Đã gửi lệnh đọc lại trạng thái thiết bị.";
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "đọc lại trạng thái thiết bị" });
            this.state.attempt++;
        } finally {
            this.state.busy = false;
        }
    }
}

/**
 * Main "Dữ liệu khuôn mặt" tab in the Chấm công sidebar.
 * Accessible to Admin tối cao, Admin hệ thống, and Admin phân quyền.
 */
export class AttendanceFaceData extends Component {
    static template = "tp_hr_attendance.FaceData";
    static components = { InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.busService = this.env.services?.bus_service || null;
        this.tpIdentity = this.env.services?.tp_identity || null;

        this.state = proxy({
            loading: true,
            refreshing: false,
            busyAction: "",
            data: null,
            serverError: null,
            notice: "",
            attempt: 0,
            search: "",
            departmentId: "",
            sourceId: "",
            syncState: "",
            employeeScope: "all",
            needsAttention: false,
            page: 1,
            pageSize: 100,
            collapsedGroups: {},
            brokenAvatarIds: {},
        });

        this._reqId = 0;
        this._searchTimer = null;
        this._pollTimer = null;
        this._unsubBus = null;

        onWillStart(() => this.load());
        onMounted(() => {
            if (this.busService && typeof this.busService.subscribe === "function") {
                try {
                    this._unsubBus = this.busService.subscribe("tp_hr_attendance/face_updated", () => {
                        this.load({ silent: true });
                    });
                    this.busService.start?.();
                } catch {
                    this._unsubBus = null;
                }
            }
            this._schedulePoll();
        });
        onWillUnmount(() => {
            this._reqId++;
            browser.clearTimeout(this._searchTimer);
            browser.clearInterval(this._pollTimer);
            if (typeof this._unsubBus === "function") {
                this._unsubBus();
            }
        });
    }

    _schedulePoll() {
        browser.clearInterval(this._pollTimer);
        this._pollTimer = browser.setInterval(() => {
            if (document.hidden || this.state.loading || this.state.refreshing) {
                return;
            }
            const hasPending = (this.state.data?.rows || []).some((r) => ACTIVE_SYNC_STATES.has(r.sync_state));
            if (hasPending) {
                this.load({ silent: true });
            }
        }, 4000);
    }

    get data() {
        return this.state.data;
    }

    get counts() {
        return this.data?.counts || {};
    }

    get devices() {
        return this.data?.devices || [];
    }

    get hasOfflineDevice() {
        return this.devices.some((d) => !d.device_online);
    }

    get hasActiveFilters() {
        return Boolean(
            (this.state.search || "").trim() ||
                this.state.departmentId ||
                this.state.sourceId ||
                this.state.syncState ||
                this.state.employeeScope !== "all" ||
                this.state.needsAttention
        );
    }

    syncTone(st) {
        return SYNC_TONE[st] || "neutral";
    }

    desiredTone(st) {
        return DESIRED_TONE[st] || "neutral";
    }

    /** Group rows by department in exact Danh sách nhân viên (tp_sequence, sequence) order. */
    get groupedRows() {
        const rows = this.data?.rows || [];
        const groups = [];
        const byKey = new Map();
        for (const row of rows) {
            let key;
            let label;
            let isDeletedBucket = false;
            if (row.is_employee_deleted) {
                key = "__deleted__";
                label = "Hồ sơ đã xóa (chờ gỡ trên thiết bị)";
                isDeletedBucket = true;
            } else if (row.department_id) {
                key = `dept_${row.department_id}`;
                label = row.department_name || `Phòng ban #${row.department_id}`;
            } else {
                key = "__unassigned__";
                label = "Chưa phân phòng ban";
            }
            let grp = byKey.get(key);
            if (!grp) {
                grp = {
                    key,
                    departmentId: row.department_id || 0,
                    label,
                    isVirtual: Boolean(row.department_is_virtual && !isDeletedBucket),
                    isDeletedBucket,
                    rows: [],
                    confirmedCount: 0,
                    collapsed: Boolean(this.state.collapsedGroups[key]),
                };
                byKey.set(key, grp);
                groups.push(grp);
            }
            grp.rows.push(row);
            if (row.sync_state === "confirmed") {
                grp.confirmedCount += 1;
            }
        }
        return groups;
    }

    toggleGroup(groupKey) {
        this.state.collapsedGroups[groupKey] = !this.state.collapsedGroups[groupKey];
    }

    rowAvatarUrl(row) {
        if (!row?.employee_id || row.is_employee_deleted || this.state.brokenAvatarIds[row.employee_id]) {
            return "";
        }
        if (this.tpIdentity && typeof this.tpIdentity.versionedUrl === "function") {
            return this.tpIdentity.versionedUrl("hr.employee.public", row.employee_id, "avatar_128", row.avatar_version || "");
        }
        return row.avatar_url || `/web/image/hr.employee.public/${row.employee_id}/avatar_128`;
    }

    onAvatarError(row) {
        if (row?.employee_id) {
            this.state.brokenAvatarIds[row.employee_id] = true;
        }
    }

    async load({ silent = false } = {}) {
        const req = ++this._reqId;
        this.state[silent ? "refreshing" : "loading"] = true;
        try {
            const orm = silent ? this.orm.silent : this.orm;
            const res = await orm.call("tp.hr.attendance.face.profile", "tp_face_overview", [
                {
                    search: (this.state.search || "").trim(),
                    department_id: Number(this.state.departmentId) || 0,
                    source_id: Number(this.state.sourceId) || 0,
                    sync_state: this.state.syncState || "",
                    employee_scope: this.state.employeeScope || "all",
                    needs_attention: Boolean(this.state.needsAttention),
                    page: this.state.page,
                    page_size: this.state.pageSize,
                },
            ]);
            if (req === this._reqId) {
                this.state.data = res;
                if (!silent) {
                    this.state.serverError = null;
                }
            }
        } catch (error) {
            if (req === this._reqId && !silent) {
                this.state.serverError = saveError(error, { verb: "tải danh sách dữ liệu khuôn mặt", write: false });
                this.state.attempt++;
            }
        } finally {
            if (req === this._reqId) {
                this.state.loading = false;
                this.state.refreshing = false;
            }
        }
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
        this.state.page = 1;
        browser.clearTimeout(this._searchTimer);
        this._searchTimer = browser.setTimeout(() => this.load(), 260);
    }

    applyFilter(patch) {
        Object.assign(this.state, patch, { page: 1 });
        return this.load();
    }

    resetFilters() {
        Object.assign(this.state, {
            search: "",
            departmentId: "",
            sourceId: "",
            syncState: "",
            employeeScope: "all",
            needsAttention: false,
            page: 1,
        });
        return this.load();
    }

    goPage(nextPage) {
        const total = this.data?.pagination?.page_count || 1;
        const clamped = Math.min(Math.max(1, Number(nextPage) || 1), total);
        if (clamped !== this.state.page) {
            this.state.page = clamped;
            this.load();
        }
    }

    openAddModal(row = null) {
        if (!this.devices.length) {
            this.state.serverError = {
                title: "Chưa cấu hình thiết bị",
                message: "Chưa có máy chấm công trực tiếp (TP Device Gateway) để đăng ký dữ liệu khuôn mặt.",
            };
            this.state.attempt++;
            return;
        }
        this.dialog.add(FaceUploadDialog, {
            row,
            devices: this.devices,
            employees: this.data?.employees || [],
            onSubmitted: (res) => {
                this.state.notice = res?.message || "Đã đưa yêu cầu đăng ký khuôn mặt vào hàng đợi.";
                this.load({ silent: true });
            },
        });
    }

    openDetail(row) {
        if (!row?.id) {
            return;
        }
        this.dialog.add(FaceDetailDialog, {
            profileId: row.id,
            onChanged: () => this.load({ silent: true }),
        });
    }

    async refreshDeviceStatus() {
        if (this.state.busyAction) {
            return;
        }
        this.state.busyAction = "refresh";
        this.state.serverError = null;
        this.state.notice = "";
        try {
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_refresh_status", [
                null,
                Number(this.state.sourceId) || false,
            ]);
            this.state.notice = res?.message || "Đã gửi yêu cầu đọc lại trạng thái từ máy chấm công.";
            await this.load({ silent: true });
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "làm mới trạng thái máy chấm công" });
            this.state.attempt++;
        } finally {
            this.state.busyAction = "";
        }
    }

    async retryFailed(profileIds = null) {
        if (this.state.busyAction) {
            return;
        }
        this.state.busyAction = profileIds ? `retry:${profileIds[0]}` : "retry_all";
        this.state.serverError = null;
        this.state.notice = "";
        try {
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_retry", [profileIds]);
            this.state.notice = res?.message || "Đã gửi thử lại các thao tác lỗi.";
            await this.load({ silent: true });
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "thử lại thao tác đồng bộ khuôn mặt" });
            this.state.attempt++;
        } finally {
            this.state.busyAction = "";
        }
    }

    confirmSuspend(row) {
        this.dialog.add(FaceConfirmDialog, {
            title: "Xác nhận gỡ tạm thời dữ liệu khuôn mặt",
            confirmLabel: "Gỡ tạm thời trên máy",
            confirmClass: "btn-warning",
            verb: "gỡ tạm thời khuôn mặt",
            employeeName: row.employee_name,
            employeeCode: row.employee_code,
            pin: row.pin,
            deviceName: row.device_name,
            deviceSerial: row.device_serial,
            scopeSummary:
                "Chỉ gỡ mẫu khuôn mặt khỏi máy chấm công để tạm ngừng nhận diện. " +
                "Ảnh đăng ký vẫn được giữ an toàn trong kho bảo vệ TPD để có thể khôi phục khi bỏ lưu trữ. " +
                "Giữ nguyên thẻ/vân tay khác và toàn bộ lịch sử chấm công.",
            onConfirm: async () => {
                const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_suspend", [
                    row.id,
                    row.data_version,
                ]);
                this.state.notice = res?.message || "Đã tạo yêu cầu gỡ tạm thời khuôn mặt.";
                await this.load({ silent: true });
            },
        });
    }

    async restoreFace(row) {
        if (this.state.busyAction) {
            return;
        }
        this.state.busyAction = `restore:${row.id}`;
        this.state.serverError = null;
        this.state.notice = "";
        try {
            const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_restore", [
                row.id,
                row.data_version,
            ]);
            this.state.notice = res?.message || "Đã đưa yêu cầu khôi phục khuôn mặt vào hàng đợi.";
            await this.load({ silent: true });
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "khôi phục dữ liệu khuôn mặt" });
            this.state.attempt++;
        } finally {
            this.state.busyAction = "";
        }
    }

    confirmDeleteFace(row) {
        this.dialog.add(FaceConfirmDialog, {
            title: "Xác nhận xóa vĩnh viễn dữ liệu khuôn mặt",
            confirmLabel: "Xóa vĩnh viễn khuôn mặt",
            confirmClass: "btn-danger",
            verb: "xóa dữ liệu khuôn mặt",
            employeeName: row.employee_name,
            employeeCode: row.employee_code,
            pin: row.pin,
            deviceName: row.device_name,
            deviceSerial: row.device_serial,
            scopeSummary:
                "Gỡ toàn bộ mẫu khuôn mặt của nhân viên này trên máy chấm công VÀ xóa vĩnh viễn bản ảnh đăng ký lưu trong kho bảo vệ TPD " +
                "(sẽ KHÔNG tự khôi phục khi bỏ lưu trữ). " +
                "KHÔNG xóa thẻ từ/vân tay khác (nếu có) và GIỮ NGUYÊN toàn bộ lịch sử chấm công, đơn từ, bảng công đã tính và ảnh đại diện hồ sơ.",
            onConfirm: async () => {
                const res = await this.orm.call("tp.hr.attendance.face.profile", "tp_face_delete", [
                    row.id,
                    row.data_version,
                ]);
                this.state.notice = res?.message || "Đã tạo yêu cầu xóa dữ liệu khuôn mặt trên máy.";
                await this.load({ silent: true });
            },
        });
    }
}

registry.category("actions").add("tp_hr_attendance.face_data", AttendanceFaceData);
