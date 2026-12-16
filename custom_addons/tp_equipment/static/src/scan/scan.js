import { Component, onWillDestroy, proxy, signal, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useAutofocus, useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";

/**
 * Shared HTTPS camera QR reader helper (8.1).
 * Uses native getUserMedia (rear camera preferred) + BarcodeDetector when available,
 * with explicit Vietnamese guidance and safe MediaStream cleanup on stop/destroy.
 */
class QrCameraController {
    constructor({ onDetect, onError }) {
        this.onDetect = onDetect;
        this.onError = onError;
        this.stream = null;
        this.timer = null;
        this.detector = null;
        this.active = false;
        this.lastCode = "";
        this.lastAt = 0;
        this.videoEl = null;
    }

    static supportInfo() {
        const secure = Boolean(window.isSecureContext);
        const hasMedia = Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
        const hasDetector = typeof window.BarcodeDetector === "function";
        return { secure, hasMedia, hasDetector };
    }

    async start(videoEl) {
        this.stop();
        const { secure, hasMedia, hasDetector } = QrCameraController.supportInfo();
        if (!secure) {
            this.onError("Quét camera chỉ hoạt động trên kết nối HTTPS an toàn. Vui lòng nhập mã thủ công hoặc dùng máy quét.");
            return false;
        }
        if (!hasMedia) {
            this.onError("Trình duyệt không hỗ trợ truy cập camera. Vui lòng nhập mã thiết bị hoặc serial thủ công.");
            return false;
        }
        if (!hasDetector) {
            this.onError(
                "Trình duyệt này chưa hỗ trợ giải mã QR trực tiếp (BarcodeDetector). Hãy dùng Chrome/Edge trên điện thoại hoặc nhập mã thủ công."
            );
            return false;
        }
        try {
            this.detector = new window.BarcodeDetector({ formats: ["qr_code", "code_128", "ean_13"] });
            this.stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: { ideal: "environment" } },
                audio: false,
            });
            this.videoEl = videoEl;
            if (videoEl) {
                videoEl.srcObject = this.stream;
                videoEl.setAttribute("playsinline", "true");
                await videoEl.play();
            }
            this.active = true;
            this.timer = setInterval(() => this._tick(), 260);
            return true;
        } catch (err) {
            this.stop();
            const msg = err?.name === "NotAllowedError"
                ? "Trình duyệt đã từ chối quyền camera. Hãy cấp quyền camera hoặc nhập mã thủ công."
                : err?.name === "NotFoundError"
                ? "Không phát hiện camera trên thiết bị này. Vui lòng nhập mã thủ công."
                : "Không thể bật camera quét mã. Vui lòng nhập mã thủ công.";
            this.onError(msg);
            return false;
        }
    }

    async _tick() {
        if (!this.active || !this.videoEl || !this.detector) return;
        if (this.videoEl.readyState < 2) return;
        try {
            const codes = await this.detector.detect(this.videoEl);
            if (!this.active || !codes?.length) return;
            const raw = String(codes[0].rawValue || "").trim();
            if (!raw) return;
            const now = Date.now();
            if (raw === this.lastCode && now - this.lastAt < 1800) {
                return;
            }
            this.lastCode = raw;
            this.lastAt = now;
            this.onDetect(raw);
        } catch {
            // Transient frame decode errors are safely ignored.
        }
    }

    stop() {
        this.active = false;
        if (this.timer) {
            clearInterval(this.timer);
            this.timer = null;
        }
        if (this.videoEl) {
            try {
                this.videoEl.pause();
                this.videoEl.srcObject = null;
            } catch {
                // ignore
            }
            this.videoEl = null;
        }
        if (this.stream) {
            for (const track of this.stream.getTracks()) {
                try {
                    track.stop();
                } catch {
                    // ignore
                }
            }
            this.stream = null;
        }
    }
}

/**
 * QR / barcode lookup (EQUIP-001 + EQUIP-REDESIGN-001 / 8.1).
 * Works with HTTPS mobile/desktop camera, keyboard-wedge scanner, and manual code/serial entry.
 * Server re-checks permissions on every lookup (never bypasses RBAC).
 */
export class TpEquipmentScan extends Component {
    static template = "tp_equipment.Scan";
    static components = { InlineErrors };
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.input = signal.ref();
        this.videoRef = signal.ref();
        useAutofocus({ ref: this.input });
        this.allowed = Boolean(user.isSystem);
        this.alive = true;
        this.state = proxy({
            value: "",
            busy: false,
            attempt: 0,
            fieldErrors: [],
            serverError: null,
            recent: [],
            cameraOpen: false,
            cameraStarting: false,
            cameraNotice: "",
        });
        this.camera = new QrCameraController({
            onDetect: (code) => {
                if (!this.alive || this.state.busy) return;
                this.state.value = code;
                this.stopCamera();
                this.submit();
            },
            onError: (msg) => {
                if (!this.alive) return;
                this.state.cameraOpen = false;
                this.state.cameraStarting = false;
                this.state.cameraNotice = msg;
            },
        });
        onWillDestroy(() => {
            this.alive = false;
            this.camera.stop();
        });
    }

    onInput(ev) {
        this.state.value = ev.target.value;
        if (this.state.fieldErrors.length) {
            this.state.fieldErrors = [];
        }
        if (this.state.serverError) {
            this.state.serverError = null;
        }
    }

    get hasInputError() {
        return this.state.fieldErrors.length > 0;
    }

    async toggleCamera() {
        if (this.state.cameraOpen) {
            this.stopCamera();
            return;
        }
        this.state.cameraNotice = "";
        this.state.cameraOpen = true;
        this.state.cameraStarting = true;
        // Wait one frame for the <video> element to mount
        await new Promise((r) => setTimeout(r, 30));
        if (!this.alive || !this.state.cameraOpen) return;
        const el = this.videoRef();
        const ok = await this.camera.start(el);
        if (!this.alive) return;
        this.state.cameraStarting = false;
        if (!ok) {
            this.state.cameraOpen = false;
        }
    }

    stopCamera() {
        this.camera.stop();
        this.state.cameraOpen = false;
        this.state.cameraStarting = false;
    }

    async submit(ev) {
        ev?.preventDefault();
        if (this.state.busy || !this.allowed) {
            return;
        }
        this.state.attempt += 1;
        this.state.fieldErrors = [];
        this.state.serverError = null;
        const value = this.state.value.trim();
        if (!value) {
            this.state.fieldErrors = [
                {
                    id: "tp_eq_scan_input",
                    label: "Mã QR, mã thiết bị hoặc serial",
                    message: "Vui lòng quét hoặc nhập mã QR, mã thiết bị hoặc serial.",
                },
            ];
            (this.input() || this.input.el)?.focus?.();
            return;
        }
        this.state.busy = true;
        try {
            const result = await this.orm.call("maintenance.equipment", "tp_scan_lookup", [value]);
            if (!this.alive) return;
            if (result?.id) {
                this.state.value = "";
                this.state.recent = [
                    { id: result.id, name: result.name },
                    ...this.state.recent.filter((r) => r.id !== result.id),
                ].slice(0, 5);
                await this.open(result.id);
            } else {
                this.state.fieldErrors = [
                    {
                        id: "tp_eq_scan_input",
                        label: "Mã QR, mã thiết bị hoặc serial",
                        message: result?.error || "Không tìm thấy thiết bị.",
                    },
                ];
                (this.input() || this.input.el)?.select?.();
            }
        } catch (err) {
            if (!this.alive) return;
            this.state.serverError = saveError(err, { verb: "tra cứu mã thiết bị", write: false });
        } finally {
            if (this.alive) this.state.busy = false;
        }
    }

    open(resId) {
        return this.action.doAction("tp_equipment.action_equipment_all_records", {
            props: { resId },
            viewType: "form",
        });
    }
}

registry.category("actions").add("tp_equipment.scan", TpEquipmentScan, { force: true });

/**
 * Inventory counting QR scanner widget (8.1 + 8.6).
 * Embedded in inventory_form during state === 'counting'.
 * Calls server-authoritative deduplicated tp_scan_inventory_code() so rescanning never duplicates lines.
 */
export class TpEquipmentInventoryQrWidget extends Component {
    static template = "tp_equipment.InventoryQrWidget";
    props = useProps(standardWidgetProps);

    setup() {
        this.orm = useService("orm");
        this.videoRef = signal.ref();
        this.alive = true;
        this.state = proxy({
            code: "",
            busy: false,
            cameraOpen: false,
            cameraStarting: false,
            feedback: null, // { tone, text }
        });
        this.camera = new QrCameraController({
            onDetect: (raw) => {
                if (!this.alive || this.state.busy) return;
                this.state.code = raw;
                this.submitCode(raw);
            },
            onError: (msg) => {
                if (!this.alive) return;
                this.state.cameraOpen = false;
                this.state.cameraStarting = false;
                this.state.feedback = { tone: "warning", text: msg };
            },
        });
        onWillDestroy(() => {
            this.alive = false;
            this.camera.stop();
        });
    }

    onInput(ev) {
        this.state.code = ev.target.value;
    }

    async toggleCamera() {
        if (this.state.cameraOpen) {
            this.camera.stop();
            this.state.cameraOpen = false;
            return;
        }
        this.state.feedback = null;
        this.state.cameraOpen = true;
        this.state.cameraStarting = true;
        await new Promise((r) => setTimeout(r, 30));
        if (!this.alive || !this.state.cameraOpen) return;
        const ok = await this.camera.start(this.videoRef());
        if (!this.alive) return;
        this.state.cameraStarting = false;
        if (!ok) this.state.cameraOpen = false;
    }

    async onSubmit(ev) {
        ev?.preventDefault();
        await this.submitCode(this.state.code);
    }

    async submitCode(raw) {
        const value = String(raw || "").trim();
        const invId = this.props.record.resId;
        if (!value || !invId || this.state.busy) return;
        this.state.busy = true;
        this.state.feedback = null;
        try {
            const res = await this.orm.call("tp.equipment.inventory", "tp_scan_inventory_code", [invId, value]);
            if (!this.alive) return;
            this.state.code = "";
            const toneMap = {
                counted: "success",
                already_counted: "info",
                extra_added: "warning",
                warning: "warning",
                not_found: "danger",
            };
            this.state.feedback = {
                tone: toneMap[res?.status] || "info",
                text: res?.message || "Đã xử lý mã quét.",
            };
            if (res?.status === "counted" || res?.status === "extra_added") {
                await this.props.record.model.load();
            }
        } catch (err) {
            if (!this.alive) return;
            const parsed = saveError(err, { verb: "quét mã kiểm kê" });
            this.state.feedback = { tone: "danger", text: parsed.message || "Không thể ghi nhận mã quét." };
        } finally {
            if (this.alive) this.state.busy = false;
        }
    }
}

registry.category("view_widgets").add("tp_eq_inventory_qr_scan", {
    component: TpEquipmentInventoryQrWidget,
});
