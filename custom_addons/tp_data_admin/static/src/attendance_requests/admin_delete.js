/** @odoo-module **/
// DATA-ADMIN-001: "Xóa" on each row of "Yêu cầu chấm công" for Admin hệ thống tối cao / Admin hệ thống.
import { patch } from "@web/core/utils/patch";
import { TpAttendanceRequests } from "@tp_request/attendance_requests/attendance_requests";

patch(TpAttendanceRequests.prototype, {
    async openAdminDelete(row) {
        const action = await this.orm.call("tp.request", "tp_admin_open_delete", [row.id]);
        await this.action.doAction(action, { onClose: () => this.load(true) });
    },
});
