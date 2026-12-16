import { patch } from "@web/core/utils/patch";
import { TpHrMyProfile } from "@tp_hr_workspace/my_profile/my_profile";

/**
 * 8.7 — Self-service "Thiết bị của tôi" tab inside Hồ sơ của tôi (MyProfile).
 * Reads strictly the logged-in user's own assigned equipment from res.users.tp_get_my_profile()
 * (synced with tp.request.tp_my_equipment_options) without opening Kho thiết bị access.
 */
patch(TpHrMyProfile.prototype, {
    setup() {
        super.setup(...arguments);
        if (Array.isArray(this.tabs) && !this.tabs.some((t) => t.id === "equipment")) {
            this.tabs = [
                ...this.tabs,
                { id: "equipment", label: "Thiết bị của tôi", icon: "inventory_2" },
            ];
        }
    },

    get myEquipmentItems() {
        return this.state.data?.my_equipment?.items || [];
    },

    get myEquipmentRequests() {
        return this.state.data?.my_equipment?.requests || [];
    },

    get canOpenEquipmentRequest() {
        return Boolean(this.state.data?.my_equipment?.can_open_request);
    },

    openEquipmentRequestCatalog() {
        this.action.doAction("tp_request.action_catalog");
    },

    openMyEquipmentRequest(reqId) {
        if (!reqId) return;
        this.action.doAction({
            type: "ir.actions.client",
            tag: "tp_request.detail",
            name: "Chi tiết yêu cầu thiết bị",
            params: { request_id: reqId },
            context: { tp_request_id: reqId },
        });
    },
});
