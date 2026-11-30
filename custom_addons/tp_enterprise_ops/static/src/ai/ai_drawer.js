/** @odoo-module */
import { Component, onMounted, onWillUnmount, onWillUpdateProps, proxy, signal, useEffect, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Dialog } from "@web/core/dialog/dialog";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { parseSafeMarkdownBlocks } from "./ai_markdown";

class TpAiAdminConfigDialog extends Component {
    static template = "tp_enterprise_ops.AiAdminConfigDialog";
    static components = { Dialog, InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({
            loading: true,
            saving: false,
            testing: false,
            loadingModels: false,
            attempt: 0,
            serverError: null,
            testResult: null,
            availableModels: [],
            form: {
                enabled: false,
                base_url: "",
                api_key: "",
                clear_api_key: false,
                model_primary: "",
                model_fallback: "",
                timeout_seconds: 18,
                max_turns_per_min: 20,
                retention_days: 30,
            },
            meta: null,
        });
        onMounted(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.serverError = null;
        try {
            const data = await this.orm.call("tp.ai.assistant", "tp_get_ai_admin_config", []);
            this.state.meta = data;
            this.state.form.enabled = !!data.enabled;
            this.state.form.base_url = data.base_url || "";
            this.state.form.model_primary = data.model_primary || "";
            this.state.form.model_fallback = data.model_fallback || "";
            this.state.form.timeout_seconds = data.timeout_seconds || 18;
            this.state.form.max_turns_per_min = data.max_turns_per_min || 20;
            this.state.form.retention_days = data.retention_days || 30;
            this.state.form.api_key = "";
            this.state.form.clear_api_key = false;
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải cấu hình kỹ thuật AI" });
        } finally {
            this.state.loading = false;
        }
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errs = [];
        if (this.state.form.enabled && !this.state.form.base_url.trim()) {
            errs.push({ id: "tp_ai_cfg_url", label: "Base URL", message: "Nhập địa chỉ kết nối hợp lệ khi bật AI." });
        }
        if (this.state.form.enabled && !this.state.form.model_primary.trim()) {
            errs.push({ id: "tp_ai_cfg_primary", label: "Model ưu tiên", message: "Nhập mã model ưu tiên." });
        }
        return errs;
    }

    async saveConfig() {
        if (this.state.saving) {
            return;
        }
        this.state.attempt++;
        this.state.serverError = null;
        if (this.fieldErrors.length) {
            return;
        }
        this.state.saving = true;
        try {
            const payload = {
                enabled: !!this.state.form.enabled,
                base_url: this.state.form.base_url.trim(),
                model_primary: this.state.form.model_primary.trim(),
                model_fallback: this.state.form.model_fallback.trim(),
                timeout_seconds: Number(this.state.form.timeout_seconds) || 18,
                max_turns_per_min: Number(this.state.form.max_turns_per_min) || 20,
                retention_days: Number(this.state.form.retention_days) || 30,
                clear_api_key: !!this.state.form.clear_api_key,
            };
            if (this.state.form.api_key.trim()) {
                payload.api_key = this.state.form.api_key.trim();
            }
            const data = await this.orm.call("tp.ai.assistant", "tp_save_ai_admin_config", [payload]);
            this.state.meta = data;
            this.state.form.api_key = "";
            this.state.form.clear_api_key = false;
            this.notification.add("Đã lưu cấu hình kỹ thuật Trợ lý AI.", { type: "success" });
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "lưu cấu hình kỹ thuật AI" });
        } finally {
            this.state.saving = false;
        }
    }

    async fetchModels() {
        if (this.state.loadingModels) {
            return;
        }
        this.state.loadingModels = true;
        this.state.serverError = null;
        try {
            const res = await this.orm.call("tp.ai.assistant", "tp_list_gateway_models", []);
            if (res.ok) {
                this.state.availableModels = res.models || [];
            } else {
                this.state.testResult = res;
            }
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tải danh sách model" });
        } finally {
            this.state.loadingModels = false;
        }
    }

    async testConnection() {
        if (this.state.testing) {
            return;
        }
        this.state.testing = true;
        this.state.serverError = null;
        try {
            this.state.testResult = await this.orm.call("tp.ai.assistant", "tp_test_ai_gateway", []);
            await this.load();
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "kiểm tra kết nối AI" });
        } finally {
            this.state.testing = false;
        }
    }

    pickPrimaryModel(id) {
        this.state.form.model_primary = id;
    }

    pickFallbackModel(id) {
        this.state.form.model_fallback = id;
    }
}

export class TpAiChatPanel extends Component {
    static template = "tp_enterprise_ops.AiChatPanel";
    static components = { InlineErrors };
    props = useProps();

    composerRef = signal.ref();
    threadRef = signal.ref();

    setup() {
        this.ai = useService("tp_ai_assistant");
        this.dialog = useService("dialog");
        this.lastScrolledCount = 0;

        onMounted(() => {
            if (this.props.embedded && this.props.surface) {
                this.ai.setPageContext({ surface: this.props.surface, view: "embedded" });
                this.ai.loadBootstrap(false);
            }
            if (this.props.autoFocus !== false) {
                setTimeout(() => this.composerRef()?.focus(), 40);
            }
        });

        onWillUpdateProps((nextProps) => {
            if (nextProps.surface && nextProps.surface !== this.ai.state.surface) {
                this.ai.setPageContext({ surface: nextProps.surface });
            }
        });

        useEffect(
            () => {
                const count = this.ai.state.messages.length;
                const threadEl = this.threadRef();
                if (count !== this.lastScrolledCount && threadEl) {
                    this.lastScrolledCount = count;
                    threadEl.scrollTop = threadEl.scrollHeight;
                }
            },
            () => [this.ai.state.messages.length, this.ai.state.sending]
        );
    }

    get s() {
        return this.ai.state;
    }

    get canTechConfig() {
        return !!this.s.bootstrap?.capabilities?.can_technical_config;
    }

    get roleBadge() {
        return this.s.bootstrap?.role_label || "";
    }

    get greetingSubtitle() {
        const caps = this.s.bootstrap?.capabilities || {};
        if (caps.can_attendance_all || caps.can_hr_all) {
            return "Tra cứu chấm công toàn công ty, nhân sự, hồ sơ cần bổ sung và hỗ trợ kiểm tra đề nghị trực tiếp trên dữ liệu thật của TANPHAT ONE.";
        }
        if (caps.can_manage_dept) {
            return "Tra cứu chấm công, nhân sự trong phòng ban phụ trách và soạn sẵn bản xem trước đề nghị điều chỉnh trên dữ liệu thật của TANPHAT ONE.";
        }
        return "Tra cứu chấm công cá nhân, danh bạ nhân sự được phép và soạn sẵn bản xem trước đề nghị điều chỉnh công trên dữ liệu thật của TANPHAT ONE.";
    }

    blocksFor(content) {
        return parseSafeMarkdownBlocks(content);
    }

    onDraftInput(ev) {
        this.s.draftText = ev.target.value;
        const el = ev.target;
        el.style.height = "auto";
        el.style.height = `${Math.min(el.scrollHeight, 148)}px`;
    }

    onComposerKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
            ev.preventDefault();
            this.submitDraft();
        }
    }

    submitDraft() {
        const el = this.composerRef();
        if (el) {
            el.style.height = "auto";
        }
        this.ai.sendMessage();
    }

    onConversationChange(ev) {
        const val = ev.target.value;
        if (val) {
            this.ai.selectConversation(val);
        }
    }

    requestDeleteCurrent() {
        this.s.confirmDeleteId = this.s.conversationId || "all";
    }

    cancelDelete() {
        this.s.confirmDeleteId = null;
    }

    confirmDelete() {
        const id = this.s.confirmDeleteId === "all" ? false : this.s.confirmDeleteId;
        this.ai.deleteHistory(id);
    }

    openTechConfig() {
        if (!this.canTechConfig) {
            return;
        }
        this.dialog.add(TpAiAdminConfigDialog, {});
    }
}

export class TpAiAssistantDrawer extends Component {
    static template = "tp_enterprise_ops.AiAssistantDrawer";
    static components = { TpAiChatPanel };

    setup() {
        this.ai = useService("tp_ai_assistant");
        this._onKeyDown = (ev) => {
            if (ev.key === "Escape" && this.ai.state.open) {
                ev.preventDefault();
                this.ai.closeDrawer();
            }
        };
        onMounted(() => window.addEventListener("keydown", this._onKeyDown));
        onWillUnmount(() => window.removeEventListener("keydown", this._onKeyDown));
    }

    get s() {
        return this.ai.state;
    }
}

registry.category("main_components").add("TpAiAssistantDrawer", { Component: TpAiAssistantDrawer });
