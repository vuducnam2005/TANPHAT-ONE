/** @odoo-module **/
import { Component, useProps } from "@odoo/owl";

/**
 * REQ-ROUTE-001 — "Admin nhận xử lý" picker shared by the submit form, the "Chuyển lên admin"
 * dialog and the approve dialog when the next step is the admin level.
 * Lists only the delegated admins the backend returned as valid for this request; nothing is
 * pre-selected and the backend re-validates every id on submit.
 */
export class TpRequestAdminPicker extends Component {
    static template = "tp_request.AdminPicker";
    props = useProps();

    get candidates() {
        return this.props.candidates || [];
    }

    get selectedIds() {
        return this.props.value?.admin_user_ids || [];
    }

    get systemAdmin() {
        return Boolean(this.props.value?.system_admin);
    }

    get systemNames() {
        return (this.props.systemReceivers || []).map((u) => u.name).join(", ");
    }

    meta(cand) {
        return [cand.login, cand.department, cand.job].filter(Boolean).join(" · ");
    }

    isSelected(id) {
        return this.selectedIds.includes(id);
    }

    emit(next) {
        if (this.props.onChange) {
            this.props.onChange(next);
        }
    }

    toggle(id, ev) {
        const set = new Set(this.selectedIds);
        if (ev.target.checked) {
            set.add(id);
        } else {
            set.delete(id);
        }
        this.emit({ admin_user_ids: [...set], system_admin: false });
    }

    toggleSystem(ev) {
        this.emit({ admin_user_ids: [], system_admin: Boolean(ev.target.checked) });
    }
}
