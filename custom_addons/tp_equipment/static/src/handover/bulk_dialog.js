import { Component, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

function makeRequestKey() {
    if (globalThis.crypto?.randomUUID) {
        return globalThis.crypto.randomUUID().replace(/-/g, "");
    }
    const bytes = Array.from({ length: 16 }, () => Math.floor(Math.random() * 256));
    return bytes.map((b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Multi-device handover / atomic swap / bulk return modal (Mục 3 / 8.2).
 *
 * - Step 1: Choose operation (assign / swap / return, or jump to formal move/receipt form).
 * - Step 2: Pick employee & multi-select devices; every device displays holder, location,
 *           condition, eligibility and exact backend blocking reason if blocked.
 * - Step 3: Review all selected items + explicit atomic all-or-nothing policy, then run ONE
 *           locked, versioned, idempotent backend RPC (`maintenance.equipment.tp_quick_action`).
 */
export class TpEquipmentBulkHandoverDialog extends Component {
    static template = "tp_equipment.BulkHandoverDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.alive = true;
        this.candSeq = 0;
        onWillDestroy(() => {
            this.alive = false;
        });

        this.state = proxy({
            step: this.props.initialMode ? 2 : 1,
            mode: this.props.initialMode || "assign", // assign | swap | return
            loading: false,
            submitting: false,
            employees: [],
            items: [],
            heldItems: [],
            policyNotice: "",
            employeeId: 0,
            selectedIds: [],
            oldEquipmentId: 0,
            newEquipmentId: 0,
            reason: "other",
            note: "",
            query: "",
            confirmUnverified: false,
            requestKey: makeRequestKey(),
            fieldErrors: [],
            serverError: null,
            attempt: 0,
        });

        onWillStart(() => this.loadCandidates());
    }

    async loadCandidates() {
        if (!this.alive) return;
        const seq = ++this.candSeq;
        this.state.loading = true;
        this.state.serverError = null;
        try {
            const res = await this.orm.call("tp.equipment.dashboard", "get_bulk_candidates", [
                this.state.mode,
                this.state.employeeId || 0,
                this.state.query || "",
            ]);
            if (!this.alive || seq !== this.candSeq) return;
            this.state.employees = res.employees || [];
            this.state.items = res.items || [];
            this.state.heldItems = res.held_items || [];
            this.state.policyNotice = res.policy_notice || "";
        } catch (err) {
            if (!this.alive || seq !== this.candSeq) return;
            this.state.attempt += 1;
            this.state.serverError = saveError(err, { verb: "tải danh sách thiết bị", write: false });
        } finally {
            if (this.alive && seq === this.candSeq) {
                this.state.loading = false;
            }
        }
    }

    selectMode(mode) {
        if (this.state.mode !== mode) {
            this.state.mode = mode;
            this.state.selectedIds = [];
            this.state.oldEquipmentId = 0;
            this.state.newEquipmentId = 0;
            this.state.confirmUnverified = false;
            this.state.requestKey = makeRequestKey();
            this.state.fieldErrors = [];
            this.state.serverError = null;
        }
        this.state.step = 2;
        this.loadCandidates();
    }

    openFormalMove(moveType) {
        this.props.close?.();
        this.action.doAction("tp_equipment.action_moves", {
            viewType: "form",
            additionalContext: { default_move_type: moveType },
        });
    }

    openReceiptForm() {
        this.props.close?.();
        this.action.doAction("tp_equipment.action_receipts", { viewType: "form" });
    }

    onEmployeeChange(ev) {
        this.state.employeeId = Number(ev.target.value || 0);
        this.state.selectedIds = [];
        this.state.oldEquipmentId = 0;
        this.state.fieldErrors = [];
        this.state.requestKey = makeRequestKey();
        if (this.state.mode === "return" || this.state.mode === "swap") {
            this.loadCandidates();
        }
    }

    onSearchInput(ev) {
        this.state.query = ev.target.value;
        this.loadCandidates();
    }

    toggleDevice(item) {
        if (!item.eligible) return;
        this.state.fieldErrors = [];
        this.state.requestKey = makeRequestKey();
        if (this.state.mode === "swap") {
            this.state.newEquipmentId = this.state.newEquipmentId === item.id ? 0 : item.id;
            return;
        }
        const exists = this.state.selectedIds.includes(item.id);
        if (exists) {
            this.state.selectedIds = this.state.selectedIds.filter((id) => id !== item.id);
        } else {
            this.state.selectedIds = [...this.state.selectedIds, item.id];
            if (this.state.mode === "return" && !this.state.employeeId && item.employee_id) {
                this.state.employeeId = item.employee_id;
            }
        }
    }

    selectOldSwap(item) {
        if (!item.eligible) return;
        this.state.oldEquipmentId = item.id;
        this.state.fieldErrors = [];
        this.state.requestKey = makeRequestKey();
    }

    get selectedEmployee() {
        return this.state.employees.find((e) => e.id === this.state.employeeId) || null;
    }

    get selectedDevices() {
        if (this.state.mode === "swap") {
            return this.state.items.filter((i) => i.id === this.state.newEquipmentId);
        }
        const set = new Set(this.state.selectedIds);
        return this.state.items.filter((i) => set.has(i.id));
    }

    get oldSwapDevice() {
        return this.state.heldItems.find((i) => i.id === this.state.oldEquipmentId) || null;
    }

    get hasUnverifiedTarget() {
        if (this.state.mode === "return") return false;
        return this.selectedDevices.some((d) => d.is_unverified);
    }

    validateStep2() {
        const errors = [];
        if ((this.state.mode === "assign" || this.state.mode === "swap") && !this.state.employeeId) {
            errors.push({
                id: "tp_eq_bulk_emp",
                label: "Nhân viên",
                message: "Vui lòng chọn nhân viên nhận thiết bị.",
            });
        }
        if (this.state.mode === "assign" && !this.state.selectedIds.length) {
            errors.push({
                id: "tp_eq_bulk_search",
                label: "Thiết bị",
                message: "Chọn ít nhất 1 thiết bị đủ điều kiện trong kho để cấp phát.",
            });
        }
        if (this.state.mode === "return") {
            if (!this.state.selectedIds.length) {
                errors.push({
                    id: "tp_eq_bulk_search",
                    label: "Thiết bị trả kho",
                    message: "Chọn ít nhất 1 thiết bị cần thu hồi về kho.",
                });
            }
            const owners = new Set(this.selectedDevices.map((d) => d.employee_id || 0));
            if (owners.size > 1) {
                errors.push({
                    id: "tp_eq_bulk_emp",
                    label: "Người đang giữ",
                    message: "Vui lòng chọn các thiết bị của cùng một người giữ (hoặc lọc theo nhân viên) trong một lần thu hồi.",
                });
            }
        }
        if (this.state.mode === "swap") {
            if (!this.state.oldEquipmentId) {
                errors.push({
                    id: "tp_eq_bulk_old",
                    label: "Máy đang dùng",
                    message: "Chọn thiết bị hiện tại của nhân viên cần thu hồi đổi máy.",
                });
            }
            if (!this.state.newEquipmentId) {
                errors.push({
                    id: "tp_eq_bulk_search",
                    label: "Máy mới trong kho",
                    message: "Chọn thiết bị thay thế đủ điều kiện trong kho.",
                });
            }
        }
        return errors;
    }

    goReview() {
        this.state.attempt += 1;
        this.state.serverError = null;
        const errs = this.validateStep2();
        this.state.fieldErrors = errs;
        if (errs.length) return;
        this.state.step = 3;
    }

    async confirm() {
        if (this.state.submitting) return;
        this.state.attempt += 1;
        this.state.fieldErrors = [];
        this.state.serverError = null;
        if (this.hasUnverifiedTarget && !this.state.confirmUnverified) {
            this.state.fieldErrors = [{
                id: "tp_eq_bulk_unv",
                label: "Xác nhận thiết bị chưa kiểm tra thực tế",
                message: "Đánh dấu xác nhận biết rõ có thiết bị chưa kiểm tra thực tế trước khi bàn giao.",
            }];
            return;
        }

        const expected_versions = {};
        if (this.state.mode === "swap") {
            if (this.oldSwapDevice) expected_versions[String(this.oldSwapDevice.id)] = this.oldSwapDevice.version;
            for (const d of this.selectedDevices) expected_versions[String(d.id)] = d.version;
        } else {
            for (const d of this.selectedDevices) expected_versions[String(d.id)] = d.version;
        }

        const payload = {
            mode: this.state.mode,
            employee_id: this.state.employeeId || (this.selectedDevices[0]?.employee_id || false),
            equipment_ids: this.state.mode === "swap" ? [] : [...this.state.selectedIds],
            old_equipment_id: this.state.mode === "swap" ? this.state.oldEquipmentId : false,
            new_equipment_id: this.state.mode === "swap" ? this.state.newEquipmentId : false,
            reason: this.state.mode === "return" ? this.state.reason : false,
            note: this.state.note || "",
            confirm_unverified: Boolean(this.state.confirmUnverified),
            expected_versions,
            request_key: this.state.requestKey,
        };

        this.state.submitting = true;
        try {
            const res = await this.orm.call("maintenance.equipment", "tp_quick_action", [payload]);
            if (!this.alive) return;
            this.notification.add(res?.message || "Đã hoàn tất giao dịch.", { type: "success" });
            this.props.onDone?.(res);
            this.props.close?.();
        } catch (err) {
            if (!this.alive) return;
            this.state.serverError = saveError(err, { verb: "xác nhận thao tác bàn giao / thu hồi" });
        } finally {
            if (this.alive) {
                this.state.submitting = false;
            }
        }
    }
}
