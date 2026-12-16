import { Component, t, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

const textOf = (value) => {
    if (!value) return "";
    if (typeof value === "object") return value.display_name || "";
    return String(value);
};

/**
 * Người đang giữ cell (EQUIP-REDESIGN-001):
 * Explicitly distinguishes personal HR holder, shared department/location, in-stock, external vendor,
 * conflict (stock + holder) and unreconciled — NEVER treats empty holder as "in stock".
 */
export class TpEqHolderCell extends Component {
    static template = "tp_equipment.HolderCell";
    props = useProps({ ...standardFieldProps, emptyText: t.string().optional("Chưa đối chiếu người giữ") });

    setup() {
        this.tpIdentity = this.env.services?.tp_identity || null;
    }

    get employee() {
        const value = this.props.record.data[this.props.name];
        return value && value.id ? value : null;
    }

    get holderKind() {
        return this.props.record.data.tp_holder_kind || (this.employee ? "employee" : "");
    }

    get holderDisplay() {
        return this.props.record.data.tp_holder_display || "";
    }

    get avatarUrl() {
        if (!this.employee) return "";
        return this.tpIdentity
            ? this.tpIdentity.versionedUrl("hr.employee", this.employee.id, "avatar_128")
            : `/web/image/hr.employee/${this.employee.id}/avatar_128`;
    }

    get code() {
        return this.props.record.data.tp_employee_code || "";
    }

    get archived() {
        return Boolean(this.props.record.data.tp_employee_archived);
    }

    get nonPersonBadge() {
        if (this.employee && this.holderKind !== "conflict") return null;
        const kind = this.holderKind;
        const text = this.holderDisplay || this.props.emptyText;
        if (!text) return null;
        const map = {
            shared: { icon: "groups", cls: "is-shared" },
            location: { icon: "location_on", cls: "is-shared" },
            stock: { icon: "inventory_2", cls: "is-stock" },
            vendor: { icon: "engineering", cls: "is-warn" },
            conflict: { icon: "warning", cls: "is-danger" },
            unreconciled: { icon: "help_outline", cls: "is-warn" },
            none: { icon: "block", cls: "is-muted" },
        };
        const meta = map[kind] || { icon: "help_outline", cls: "is-warn" };
        return { text, icon: meta.icon, cls: meta.cls };
    }

    get tooltip() {
        if (this.employee) {
            const parts = [textOf(this.employee), this.code, this.archived ? "Người đã nghỉ / cần thu hồi" : ""];
            return parts.filter(Boolean).join(" · ");
        }
        return this.holderDisplay || this.props.emptyText || "";
    }
}

registry.category("fields").add("tp_eq_holder", {
    component: TpEqHolderCell,
    displayName: "Người đang giữ (cá nhân / dùng chung / chưa đối chiếu)",
    supportedTypes: ["many2one"],
    extractProps: ({ options }) => ({ emptyText: options.empty ?? "Chưa đối chiếu người giữ" }),
    fieldDependencies: [
        { name: "tp_employee_code", type: "char", readonly: true },
        { name: "tp_employee_archived", type: "boolean", readonly: true },
        { name: "tp_holder_kind", type: "char", readonly: true },
        { name: "tp_holder_display", type: "char", readonly: true },
    ],
});

export class TpEqClampCell extends Component {
    static template = "tp_equipment.ClampCell";
    props = useProps({ ...standardFieldProps, placeholder: t.string().optional(), blank: t.boolean().optional(false) });

    get text() {
        return textOf(this.props.record.data[this.props.name]).trim();
    }
}

registry.category("fields").add("tp_eq_clamp", {
    component: TpEqClampCell,
    displayName: "Văn bản rút gọn 2 dòng",
    supportedTypes: ["char", "text", "many2one", "selection"],
    extractProps: ({ options }) => ({ placeholder: options.placeholder || "", blank: Boolean(options.blank) }),
});

/**
 * Thiết bị cell: small thumbnail + clickable name (opens equipment detail) + code & model subtitle.
 */
export class TpEqDeviceCell extends Component {
    static template = "tp_equipment.DeviceCell";
    props = useProps({
        ...standardFieldProps,
        showType: t.boolean().optional(false),
        clickable: t.boolean().optional(false),
        thumb: t.boolean().optional(false),
    });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
    }

    get name() {
        return textOf(this.props.record.data[this.props.name]);
    }

    get type() {
        return this.props.showType ? textOf(this.props.record.data.category_id).trim() : "";
    }

    get code() {
        return textOf(this.props.record.data.tp_code).trim();
    }

    get modelText() {
        return textOf(this.props.record.data.model).trim();
    }

    get meta() {
        return [this.code, this.modelText].filter(Boolean).join(" · ");
    }

    get thumbUrl() {
        const resId = this.props.record.resId;
        if (!this.props.thumb || !resId || !this.props.record.data.tp_has_image) return "";
        return `/web/image/maintenance.equipment/${resId}/tp_image`;
    }

    async openDetail(ev) {
        if (!this.props.clickable || !this.props.record.resId) return;
        ev.stopPropagation();
        const res = await this.orm.call("maintenance.equipment", "action_tp_open_detail", [[this.props.record.resId]]);
        if (res && typeof res === "object") {
            await this.action.doAction(res);
        }
    }
}

registry.category("fields").add("tp_eq_device", {
    component: TpEqDeviceCell,
    displayName: "Thiết bị (ảnh nhỏ, tên, mã, model)",
    supportedTypes: ["char"],
    extractProps: ({ options }) => ({
        showType: Boolean(options.show_type),
        clickable: Boolean(options.clickable),
        thumb: Boolean(options.thumb),
    }),
    fieldDependencies: [
        { name: "tp_code", type: "char", readonly: true },
        { name: "model", type: "char", readonly: true },
        { name: "category_id", type: "many2one", relation: "maintenance.equipment.category", readonly: true },
        { name: "tp_has_image", type: "boolean", readonly: true },
    ],
});

const STATUS_TONES = {
    tp_usage_status: {
        in_use: "use",
        stock: "stock",
        shared: "shared",
        location: "shared",
        vendor: "check",
        cleanup: "check",
        unknown: "check",
        draft: "muted",
        retired: "muted",
    },
    tp_technical_state: { good: "ok", limited: "check", unverified: "check", broken: "broken" },
};

export class TpEqStatusCell extends Component {
    static template = "tp_equipment.StatusCell";
    props = useProps(standardFieldProps);

    get value() {
        return this.props.record.data[this.props.name] || "";
    }

    get label() {
        const selection = this.props.record.fields[this.props.name]?.selection || [];
        const entry = selection.find(([key]) => key === this.value);
        return entry ? entry[1] : "";
    }

    get tone() {
        return STATUS_TONES[this.props.name]?.[this.value] || "muted";
    }
}

registry.category("fields").add("tp_eq_status", {
    component: TpEqStatusCell,
    displayName: "Trạng thái thiết bị (badge có chữ)",
    supportedTypes: ["selection"],
});

/**
 * Row "⋮" secondary actions menu (contextual by state & role; never mutates fields client-side).
 */
export class TpEqRowMenu extends Component {
    static template = "tp_equipment.RowMenu";
    static components = { Dropdown, DropdownItem };
    props = useProps(standardWidgetProps);

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.notification = useService("notification");
    }

    get data() {
        return this.props.record.data;
    }

    get isActive() {
        return this.data.tp_lifecycle === "active";
    }

    get canVerify() {
        return this.data.tp_verification !== "verified" && this.isActive;
    }

    get canReturnSecondary() {
        return Boolean(this.data.tp_can_swap && this.data.tp_can_return);
    }

    reload() {
        this.env.bus.trigger("TP_EQUIPMENT:REFRESH_BADGES");
        return this.props.record.model.load();
    }

    async run(method, context = undefined) {
        const kwargs = context ? { context } : {};
        const result = await this.orm.call("maintenance.equipment", method, [[this.props.record.resId]], kwargs);
        if (result && typeof result === "object" && result.type) {
            await this.actionService.doAction(result, { onClose: () => this.reload() });
        }
        return result;
    }

    async verify() {
        await this.orm.call("maintenance.equipment", "action_tp_mark_verified", [[this.props.record.resId]]);
        this.notification.add("Đã ghi nhận đã kiểm tra thực tế.", { type: "success" });
        await this.reload();
    }
}

registry.category("view_widgets").add("tp_eq_row_menu", {
    component: TpEqRowMenu,
    fieldDependencies: [
        { name: "tp_verification", type: "selection" },
        { name: "tp_lifecycle", type: "selection" },
        { name: "tp_can_swap", type: "boolean" },
        { name: "tp_can_return", type: "boolean" },
    ],
});
