/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { askUnsavedChoice } from "@tp_web_home/back/back_navigation";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { TpRequestCustomFields, defaultCustomValues } from "../custom_fields/custom_fields";
import { TpRequestList } from "../list/request_list";
import { extractErrorMessage, foldText } from "../prefs";

const ICON_CHOICES = [
    { key: "assignment", label: "Hồ sơ" },
    { key: "schedule", label: "Chấm công" },
    { key: "laptop_mac", label: "Thiết bị" },
    { key: "swap_horiz", label: "Đổi máy" },
    { key: "build", label: "Sửa chữa" },
    { key: "shopping_cart", label: "Mua sắm" },
    { key: "support_agent", label: "Hỗ trợ IT" },
    { key: "description", label: "Văn bản" },
    { key: "work_history", label: "Công tác" },
    { key: "payments", label: "Chi phí" },
    { key: "inventory", label: "Văn phòng phẩm" },
    { key: "print", label: "In ấn" },
    { key: "directions_car", label: "Xe công tác" },
    { key: "verified", label: "Con dấu" },
    { key: "task_alt", label: "Giao việc" },
];

const COLOR_CHOICES = [
    "#2563EB", "#0284C7", "#0D9488", "#059669",
    "#D97706", "#DC2626", "#7C3AED", "#475569",
];

function optionsToLines(opts) {
    return (opts || []).map((o) => (o.label && o.label !== o.key ? `${o.key}=${o.label}` : o.key)).join("\n");
}

function linesToOptions(text) {
    return String(text || "")
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
            const idx = line.indexOf("=");
            if (idx > 0) {
                return { key: line.slice(0, idx).trim(), label: line.slice(idx + 1).trim() || line.slice(0, idx).trim() };
            }
            const slug = line.toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || line;
            return { key: slug, label: line };
        });
}

function mapCustomFieldForForm(f, idx) {
    const cond = f.visible_condition && typeof f.visible_condition === "object" ? f.visible_condition : {};
    return {
        id: f.id || null,
        section_name: f.section_name || "Thông tin bổ sung",
        sequence: f.sequence || (idx + 1) * 10,
        code: f.code || "",
        label: f.label || "",
        help_text: f.help_text || "",
        placeholder: f.placeholder || "",
        field_type: f.field_type || "char",
        relation_model: f.relation_model || "hr.department",
        optionsText: optionsToLines(f.options || []),
        required: Boolean(f.required),
        filled_by: f.filled_by || "requester",
        step_sequence: Number(f.step_sequence || 0),
        active: f.active !== false,
        condField: cond.field || "",
        condOp: cond.op || "eq",
        condValue: Array.isArray(cond.value) ? cond.value.join(", ") : cond.value ?? "",
    };
}

function emptyTypeForm() {
    return {
        id: null,
        code: "",
        name: "",
        category: "admin",
        description: "",
        guidance: "",
        icon: "assignment",
        color: "#2563EB",
        sequence: 50,
        handler_kind: "general",
        submitter_scope: "all_internal",
        allowed_department_ids: [],
        allowed_user_ids: [],
        require_reason: true,
        require_attachment: false,
        allow_attachment: true,
        max_attachments: 10,
        require_needed_date: false,
        show_project_field: false,
        allow_reject: true,
        allow_return: true,
        allow_withdraw: true,
        allow_forward: true,
        allow_recall_to_draft: true,
        allow_duplicate: true,
        allow_approved_amount: false,
        require_note_on_approve: false,
        require_note_on_forward: false,
        default_follower_user_ids: [],
        follower_edit_policy: "requester_and_approvers",
        follower_rules: [],
        sla_hours: 24,
        default_priority: "normal",
        requires_execution: false,
        executor_mode: "none",
        executor_user_ids: [],
        executor_department_id: "",
        steps: [
            {
                sequence: 10,
                name: "Phê duyệt bước 1",
                approver_rule: "specific_users",
                approver_user_ids: [],
                sla_hours: 24,
                can_return: true,
                can_reject: true,
            },
        ],
        fields: [],
    };
}

export class TpRequestAdmin extends Component {
    static template = "tp_request.Admin";
    static components = { TpRequestList, InlineErrors, TpRequestCustomFields };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.ICON_CHOICES = ICON_CHOICES;
        this.COLOR_CHOICES = COLOR_CHOICES;
        this.emptyErrorIds = new Set();

        this.state = proxy({
            activeTab: "types", // 'types' | 'routes' | 'participants' | 'sla' | 'all_requests' | 'monitor' | 'intervene'
            loading: true,
            error: "",
            data: null,
            searchText: "",
            categoryFilter: "all",
            statusFilter: "all", // 'all' | 'active' | 'missing' | 'inactive'
            listServerError: null,
            // Editor modal
            showEditor: false,
            saving: false,
            editAttempt: 0,
            fieldErrors: [],
            serverError: null,
            form: null,
            initialFormSnapshot: "",
            dragFieldIdx: -1,
            previewModal: null,
            historyModal: null,
        });

        this._onKeyDown = (ev) => {
            if (ev.key === "Escape") {
                if (this.state.previewModal) {
                    ev.preventDefault();
                    this.state.previewModal = null;
                } else if (this.state.historyModal) {
                    ev.preventDefault();
                    this.state.historyModal = null;
                }
            }
        };
        onMounted(() => window.addEventListener("keydown", this._onKeyDown));
        onWillUnmount(() => window.removeEventListener("keydown", this._onKeyDown));

        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            this.state.data = await this.orm.call("tp.request", "tp_admin_data", []);
        } catch (err) {
            this.state.error = extractErrorMessage(
                err,
                "Bạn không có quyền truy cập khu vực Quản trị Yêu cầu phê duyệt."
            );
        } finally {
            this.state.loading = false;
        }
    }

    get missingConfigTypes() {
        return (this.state.data?.types || []).filter((t) => t.active && !t.is_config_ready);
    }

    get inactiveDraftCount() {
        return (this.state.data?.types || []).filter((t) => !t.active).length;
    }

    get hasMissingDeptManagerWarning() {
        return this.missingConfigTypes.some((t) =>
            (t.warnings || []).some((w) => {
                const txt = String(w || "").toLowerCase();
                return txt.includes("trưởng phòng") || txt.includes("phòng ban");
            })
        );
    }

    async openHrDepartments() {
        try {
            await this.action.doAction("tp_hr_workspace.action_departments");
        } catch (err) {
            this.notification.add(
                extractErrorMessage(err, "Không thể mở danh mục Phòng ban HR."),
                { type: "warning" }
            );
        }
    }

    get filteredTypes() {
        const list = this.state.data?.types || [];
        const needle = foldText(this.state.searchText);
        return list.filter((t) => {
            if (this.state.categoryFilter !== "all" && t.category !== this.state.categoryFilter) return false;
            if (this.state.statusFilter === "active" && !t.active) return false;
            if (this.state.statusFilter === "inactive" && t.active) return false;
            if (this.state.statusFilter === "missing" && (!t.active || t.is_config_ready)) return false;
            if (needle) {
                const hay = foldText(`${t.code} ${t.name} ${t.description} ${t.handler_label} ${t.category_label || ""}`);
                if (!hay.includes(needle)) return false;
            }
            return true;
        });
    }

    openCreateType() {
        this.state.form = emptyTypeForm();
        this.state.initialFormSnapshot = JSON.stringify(this.state.form);
        this.state.fieldErrors = [];
        this.state.serverError = null;
        this.state.showEditor = true;
    }

    openEditType(t) {
        this.state.form = {
            id: t.id,
            code: t.code,
            name: t.name,
            category: t.category || "admin",
            description: t.description || "",
            guidance: t.guidance || "",
            icon: t.icon || "assignment",
            color: t.color || "#2563EB",
            sequence: t.sequence || 50,
            handler_kind: t.handler_kind || "general",
            submitter_scope: t.submitter_scope || "all_internal",
            allowed_department_ids: [...(t.allowed_department_ids || [])],
            allowed_user_ids: [...(t.allowed_user_ids || [])],
            require_reason: Boolean(t.require_reason),
            require_attachment: Boolean(t.require_attachment),
            allow_attachment: Boolean(t.allow_attachment),
            max_attachments: t.max_attachments || 10,
            require_needed_date: Boolean(t.require_needed_date),
            show_project_field: Boolean(t.show_project_field),
            allow_reject: Boolean(t.allow_reject),
            allow_return: Boolean(t.allow_return),
            allow_withdraw: Boolean(t.allow_withdraw),
            allow_forward: Boolean(t.allow_forward !== false && t.handler_kind !== "attendance_correction"),
            allow_recall_to_draft: t.allow_recall_to_draft !== false,
            allow_duplicate: t.allow_duplicate !== false,
            allow_approved_amount: Boolean(t.allow_approved_amount),
            require_note_on_approve: Boolean(t.require_note_on_approve),
            require_note_on_forward: Boolean(t.require_note_on_forward),
            default_follower_user_ids: [...(t.default_follower_user_ids || [])],
            follower_edit_policy: t.follower_edit_policy || "requester_and_approvers",
            follower_rules: (t.follower_rules || []).map((fr) => ({
                department_id: String(fr.department_id || ""),
                user_ids: [...(fr.user_ids || [])],
            })),
            sla_hours: t.sla_hours || 24,
            default_priority: t.default_priority || "normal",
            requires_execution: Boolean(t.requires_execution),
            executor_mode: t.executor_mode || "none",
            executor_user_ids: [...(t.executor_user_ids || [])],
            executor_department_id: t.executor_department_id ? String(t.executor_department_id) : "",
            steps: (t.steps || []).map((s, idx) => ({
                sequence: s.sequence || (idx + 1) * 10,
                name: s.name || `Bước ${idx + 1}`,
                approver_rule: s.approver_rule || "specific_users",
                approval_policy: s.approval_policy || "any_one",
                approver_user_ids: [...(s.approver_user_ids || [])],
                sla_hours: s.sla_hours || 24,
                can_return: Boolean(s.can_return),
                can_reject: Boolean(s.can_reject),
            })),
            fields: (t.fields || []).map((f, idx) => mapCustomFieldForForm(f, idx)),
        };
        this.state.initialFormSnapshot = JSON.stringify(this.state.form);
        this.state.fieldErrors = [];
        this.state.serverError = null;
        this.state.showEditor = true;
    }

    get isEditorDirty() {
        return Boolean(
            this.state.showEditor &&
            this.state.form &&
            JSON.stringify(this.state.form) !== this.state.initialFormSnapshot
        );
    }

    async closeEditor() {
        if (this.isEditorDirty) {
            const choice = await askUnsavedChoice(this.dialog, {
                body: "Cấu hình loại đề nghị đang sửa chưa được lưu. Bạn muốn làm gì?",
                saveLabel: "Lưu nháp và đóng",
            });
            if (choice === "stay") return;
            if (choice === "save") {
                const ok = await this.saveType(false);
                if (!ok) return;
                return;
            }
        }
        this.state.showEditor = false;
        this.state.form = null;
        this.state.initialFormSnapshot = "";
    }

    onFormInput(key, ev) {
        if (!this.state.form) return;
        const val = ev.target.type === "checkbox" ? ev.target.checked : ev.target.value;
        this.state.form[key] = val;
        if (key === "requires_execution" && !val) {
            this.state.form.executor_mode = "none";
        } else if (key === "requires_execution" && val && this.state.form.executor_mode === "none") {
            this.state.form.executor_mode = "specific_users";
        }
    }

    toggleIdInList(listKey, id, ev) {
        if (!this.state.form) return;
        const set = new Set(this.state.form[listKey] || []);
        if (ev.target.checked) set.add(id);
        else set.delete(id);
        this.state.form[listKey] = [...set];
    }

    addStep() {
        if (!this.state.form) return;
        const nextIdx = this.state.form.steps.length + 1;
        this.state.form.steps.push({
            sequence: nextIdx * 10,
            name: `Phê duyệt bước ${nextIdx}`,
            approver_rule: "specific_users",
            approval_policy: "any_one",
            approver_user_ids: [],
            sla_hours: 24,
            can_return: true,
            can_reject: true,
        });
    }

    addFollowerRule() {
        if (!this.state.form) return;
        this.state.form.follower_rules.push({ department_id: "", user_ids: [] });
    }

    removeFollowerRule(idx) {
        if (!this.state.form) return;
        this.state.form.follower_rules.splice(idx, 1);
    }

    onFollowerRuleDept(idx, ev) {
        const rule = this.state.form?.follower_rules?.[idx];
        if (rule) rule.department_id = ev.target.value;
    }

    toggleFollowerRuleUser(idx, uid, ev) {
        const rule = this.state.form?.follower_rules?.[idx];
        if (!rule) return;
        const set = new Set(rule.user_ids || []);
        if (ev.target.checked) set.add(uid);
        else set.delete(uid);
        rule.user_ids = [...set];
    }

    removeStep(index) {
        if (!this.state.form) return;
        this.state.form.steps.splice(index, 1);
    }

    moveStep(index, delta) {
        if (!this.state.form) return;
        const steps = this.state.form.steps;
        const target = index + delta;
        if (target < 0 || target >= steps.length) return;
        const [item] = steps.splice(index, 1);
        steps.splice(target, 0, item);
        steps.forEach((s, i) => {
            s.sequence = (i + 1) * 10;
        });
    }

    onStepInput(index, key, ev) {
        const st = this.state.form?.steps?.[index];
        if (!st) return;
        st[key] = ev.target.type === "checkbox" ? ev.target.checked : ev.target.value;
    }

    toggleStepUser(index, uid, ev) {
        const st = this.state.form?.steps?.[index];
        if (!st) return;
        const set = new Set(st.approver_user_ids || []);
        if (ev.target.checked) set.add(uid);
        else set.delete(uid);
        st.approver_user_ids = [...set];
    }

    // Custom Form Field Builder handlers (reordering by Drag/Drop + Keyboard Up/Down)
    addCustomField() {
        if (!this.state.form) return;
        const nextIdx = (this.state.form.fields || []).length + 1;
        this.state.form.fields.push({
            id: null,
            section_name: "Thông tin bổ sung",
            sequence: nextIdx * 10,
            code: `truong_${nextIdx}`,
            label: `Trường bổ sung ${nextIdx}`,
            help_text: "",
            placeholder: "",
            field_type: "char",
            relation_model: "hr.department",
            optionsText: "opt_1=Lựa chọn 1\nopt_2=Lựa chọn 2",
            required: false,
            filled_by: "requester",
            step_sequence: 0,
            active: true,
            condField: "",
            condOp: "eq",
            condValue: "",
        });
    }

    moveCustomField(index, delta) {
        const list = this.state.form?.fields;
        if (!list) return;
        const target = index + delta;
        if (target < 0 || target >= list.length) return;
        const [item] = list.splice(index, 1);
        list.splice(target, 0, item);
        list.forEach((f, i) => {
            f.sequence = (i + 1) * 10;
        });
    }

    onFieldDragStart(index) {
        this.state.dragFieldIdx = index;
    }

    onFieldDrop(index) {
        const from = this.state.dragFieldIdx;
        this.state.dragFieldIdx = -1;
        if (from < 0 || from === index || !this.state.form?.fields) return;
        const list = this.state.form.fields;
        const [item] = list.splice(from, 1);
        list.splice(index, 0, item);
        list.forEach((f, i) => {
            f.sequence = (i + 1) * 10;
        });
    }

    toggleCustomFieldActive(index) {
        const f = this.state.form?.fields?.[index];
        if (!f) return;
        if (!f.id) {
            this.state.form.fields.splice(index, 1);
        } else {
            f.active = !f.active;
        }
    }

    onCustomFieldInput(index, key, ev) {
        const cf = this.state.form?.fields?.[index];
        if (!cf) return;
        cf[key] = ev.target.type === "checkbox" ? ev.target.checked : ev.target.value;
    }

    _serializeCustomFieldsForSave() {
        return (this.state.form?.fields || []).map((cf, idx) => {
            let visibleCond = false;
            const cField = (cf.condField || "").trim();
            if (cField) {
                if (cf.condOp === "truthy" || cf.condOp === "falsy") {
                    visibleCond = { field: cField, op: cf.condOp };
                } else if (cf.condOp === "in") {
                    visibleCond = {
                        field: cField,
                        op: "in",
                        value: String(cf.condValue || "").split(",").map((x) => x.trim()).filter(Boolean),
                    };
                } else {
                    visibleCond = { field: cField, op: cf.condOp || "eq", value: String(cf.condValue || "").trim() };
                }
            }
            return {
                id: cf.id || false,
                section_name: (cf.section_name || "Thông tin bổ sung").trim(),
                sequence: (idx + 1) * 10,
                code: (cf.code || "").trim().toLowerCase(),
                label: (cf.label || "").trim(),
                help_text: (cf.help_text || "").trim(),
                placeholder: (cf.placeholder || "").trim(),
                field_type: cf.field_type || "char",
                relation_model: cf.field_type === "relation" ? cf.relation_model : false,
                options: ["selection_one", "selection_many"].includes(cf.field_type)
                    ? linesToOptions(cf.optionsText)
                    : [],
                required: Boolean(cf.required),
                filled_by: cf.filled_by || "requester",
                step_sequence: Math.max(0, Number(cf.step_sequence || 0)),
                active: cf.active !== false,
                visible_condition: visibleCond,
            };
        });
    }

    async saveType(publish = true) {
        const f = this.state.form;
        if (!f || this.state.saving) return false;
        this.state.editAttempt += 1;
        this.state.fieldErrors = [];
        this.state.serverError = null;

        const errs = [];
        if (!f.code.trim()) {
            errs.push({ id: "adm_type_code", label: "Mã loại đề nghị", location: "Thông tin cơ bản", message: "Vui lòng nhập Mã loại đề nghị." });
        }
        if (!f.name.trim()) {
            errs.push({ id: "adm_type_name", label: "Tên loại đề nghị", location: "Thông tin cơ bản", message: "Vui lòng nhập Tên loại đề nghị." });
        }
        if (f.handler_kind !== "attendance_correction") {
            f.steps.forEach((s, idx) => {
                if (!s.name.trim()) {
                    errs.push({ id: `adm_step_name_${idx}`, label: `Tên bước ${idx + 1}`, location: "Tuyến phê duyệt", message: `Vui lòng nhập tên cho Bước ${idx + 1}.` });
                }
            });
        }
        const seenCodes = new Set();
        (f.fields || []).forEach((cf, idx) => {
            const c = (cf.code || "").trim().toLowerCase();
            if (!/^[a-z][a-z0-9_]{1,48}$/.test(c)) {
                errs.push({
                    id: `adm_cf_code_${idx}`,
                    label: `Mã trường #${idx + 1}`,
                    location: "Trường dữ liệu mở rộng",
                    message: `Mã trường "${cf.code || ""}" phải viết thường không dấu, chỉ gồm a-z, 0-9, _ và bắt đầu bằng chữ cái.`,
                });
            } else if (seenCodes.has(c)) {
                errs.push({
                    id: `adm_cf_code_${idx}`,
                    label: `Mã trường #${idx + 1}`,
                    location: "Trường dữ liệu mở rộng",
                    message: `Mã trường "${c}" bị trùng trong cùng biểu mẫu.`,
                });
            }
            seenCodes.add(c);
            if (!(cf.label || "").trim()) {
                errs.push({
                    id: `adm_cf_label_${idx}`,
                    label: `Nhãn trường #${idx + 1}`,
                    location: "Trường dữ liệu mở rộng",
                    message: `Trường #${idx + 1} chưa có nhãn hiển thị.`,
                });
            }
        });
        if (errs.length) {
            this.state.fieldErrors = errs;
            return false;
        }

        this.state.saving = true;
        try {
            const payload = {
                ...f,
                allow_forward: Boolean(f.allow_forward) && f.handler_kind !== "attendance_correction",
                sequence: Number(f.sequence) || 50,
                max_attachments: Number(f.max_attachments) || 10,
                sla_hours: Number(f.sla_hours) || 24,
                executor_department_id: f.executor_department_id ? Number(f.executor_department_id) : false,
                follower_rules: (f.follower_rules || [])
                    .filter((fr) => fr.department_id && (fr.user_ids || []).length)
                    .map((fr) => ({
                        department_id: Number(fr.department_id),
                        user_ids: fr.user_ids,
                    })),
                steps: f.steps.map((s, i) => ({
                    ...s,
                    sequence: (i + 1) * 10,
                    approval_policy: s.approval_policy || "any_one",
                    sla_hours: Number(s.sla_hours) || 24,
                })),
                fields: this._serializeCustomFieldsForSave(),
                publish: Boolean(publish),
            };
            const res = await this.orm.call("tp.request", "tp_admin_save_type", [payload]);
            this.state.initialFormSnapshot = JSON.stringify(this.state.form);
            this.notification.add(
                publish
                    ? `Đã lưu & phát hành phiên bản v${res?.published_version || res?.config_version || 1}. Hồ sơ đã gửi giữ nguyên tuyến cũ.`
                    : `Đã lưu bản nháp cấu hình. Bấm "Phát hành" khi sẵn sàng áp dụng cho đơn mới.`,
                { type: "success" }
            );
            this.state.showEditor = false;
            this.state.form = null;
            this.state.initialFormSnapshot = "";
            await this.load();
            return true;
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "lưu cấu hình loại đề nghị" });
            return false;
        } finally {
            this.state.saving = false;
        }
    }

    async publishNow(t) {
        this.state.listServerError = null;
        try {
            const res = await this.orm.call("tp.request", "tp_admin_publish_type", [t.id]);
            this.notification.add(
                `Đã phát hành "${t.name}" lên phiên bản v${res?.published_version || 1}.`,
                { type: "success" }
            );
            await this.load();
        } catch (err) {
            this.state.listServerError = saveError(err, { verb: "phát hành cấu hình" });
        }
    }

    async toggleActive(t) {
        this.state.listServerError = null;
        try {
            await this.orm.call("tp.request", "tp_admin_toggle_type", [t.id, !t.active]);
            this.notification.add(
                !t.active ? `Đã kích hoạt loại "${t.name}".` : `Đã ngừng sử dụng loại "${t.name}" (hồ sơ cũ vẫn giữ nguyên).`,
                { type: "info" }
            );
            await this.load();
        } catch (err) {
            this.state.listServerError = saveError(err, { verb: "đổi trạng thái loại đề nghị" });
        }
    }

    userNamesFromIds(ids) {
        const users = this.state.data?.users || [];
        const map = new Map(users.map((u) => [u.id, u.name]));
        return (ids || []).map((id) => map.get(id)).filter(Boolean).join(", ");
    }

    isSameId(a, b) {
        return String(a ?? "") === String(b ?? "");
    }

    isStepSeqMatch(cf, seq) {
        return Number(cf?.step_sequence || 0) === Number(seq || 0);
    }

    countFieldsByPhase(t, phase) {
        return (t?.fields || []).filter((f) => (f.filled_by || "requester") === phase).length;
    }

    departmentNamesFromIds(ids) {
        const depts = this.state.data?.departments || [];
        const map = new Map(depts.map((d) => [d.id, d.name]));
        return (ids || []).map((id) => map.get(id)).filter(Boolean).join(", ");
    }

    formatScopeLabel(t) {
        if (!t) return "—";
        const map = new Map((this.state.data?.submitter_scopes || []).map((s) => [s.key, s.label]));
        const base = map.get(t.submitter_scope) || t.submitter_scope || "—";
        if (t.submitter_scope === "specific_departments") {
            return `${base}: ${this.departmentNamesFromIds(t.allowed_department_ids) || "Chưa chọn"}`;
        }
        if (t.submitter_scope === "specific_users") {
            return `${base}: ${this.userNamesFromIds(t.allowed_user_ids) || "Chưa chọn"}`;
        }
        return base;
    }

    formatExecutorLabel(t) {
        if (!t?.requires_execution) return "Không có bước thực hiện";
        const map = new Map((this.state.data?.executor_modes || []).map((e) => [e.key, e.label]));
        const base = map.get(t.executor_mode) || t.executor_mode || "—";
        if (t.executor_mode === "specific_users") {
            return `${base}: ${this.userNamesFromIds(t.executor_user_ids) || "Chưa chọn"}`;
        }
        if (t.executor_mode === "department_head" && t.executor_department_id) {
            return `${base}: ${this.departmentNamesFromIds([t.executor_department_id]) || ""}`;
        }
        return base;
    }

    formatApproverRuleLabel(rule) {
        const map = new Map((this.state.data?.approver_rules || []).map((r) => [r.key, r.label]));
        return map.get(rule) || rule || "—";
    }

    openFormPreview() {
        const serialized = this._serializeCustomFieldsForSave();
        const requesterFields = serialized.filter((f) => f.active !== false && (f.filled_by || "requester") === "requester");
        const approverFields = serialized.filter((f) => f.active !== false && f.filled_by === "approver_step");
        const executorFields = serialized.filter((f) => f.active !== false && f.filled_by === "executor");
        const depts = (this.state.data?.departments || []).map((d) => ({ id: d.id, name: d.name }));
        const users = (this.state.data?.users || []).map((u) => ({ id: u.id, name: u.name, department: "" }));
        this.state.previewModal = {
            viewport: "desktop",
            title: this.state.form?.name || "Biểu mẫu xem trước",
            showProject: Boolean(this.state.form?.show_project_field),
            allowApprovedAmount: Boolean(this.state.form?.allow_approved_amount),
            requireAttachment: Boolean(this.state.form?.require_attachment),
            requesterFields,
            approverFields,
            executorFields,
            values: defaultCustomValues(requesterFields),
            stepValues: defaultCustomValues(approverFields),
            execValues: defaultCustomValues(executorFields),
            relationOptions: {
                "hr.department": depts,
                tp_safe_colleagues: users,
                "project.project": [],
                own_equipment: [],
            },
        };
    }

    closeFormPreview() {
        this.state.previewModal = null;
    }

    async openTypeHistory(t) {
        if (!t?.id) return;
        this.state.historyModal = {
            typeId: t.id,
            typeName: t.name,
            typeCode: t.code,
            loading: true,
            entries: [],
            leftId: "",
            rightId: "current",
            compareResult: null,
            compareLoading: false,
            error: "",
        };
        try {
            const res = await this.orm.call("tp.request", "tp_admin_type_history", [t.id]);
            if (this.state.historyModal?.typeId === t.id) {
                const entries = res?.entries || [];
                this.state.historyModal.entries = entries;
                this.state.historyModal.leftId = entries.length ? String(entries[Math.min(1, entries.length - 1)].id) : "";
                this.state.historyModal.rightId = entries.length > 1 ? String(entries[0].id) : "current";
            }
        } catch (err) {
            if (this.state.historyModal) {
                this.state.historyModal.error = extractErrorMessage(err, "Không thể tải lịch sử thay đổi mẫu đề nghị.");
            }
        } finally {
            if (this.state.historyModal) {
                this.state.historyModal.loading = false;
            }
        }
    }

    closeTypeHistory() {
        this.state.historyModal = null;
    }

    async compareTypeHistory() {
        const m = this.state.historyModal;
        if (!m || !m.leftId) return;
        m.compareLoading = true;
        m.error = "";
        try {
            m.compareResult = await this.orm.call("tp.request", "tp_admin_compare_type_history", [
                m.typeId,
                Number(m.leftId),
                m.rightId || "current",
            ]);
        } catch (err) {
            m.error = extractErrorMessage(err, "Không thể so sánh 2 mốc cấu hình.");
        } finally {
            m.compareLoading = false;
        }
    }
}

registry.category("actions").add("tp_request.admin", TpRequestAdmin);
