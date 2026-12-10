/** @odoo-module **/
import { registerTableFilterProfile } from "@tp_web_home/search/filter_domain";

registerTableFilterProfile("tp.hr.attendance.correction::corrections", {
    criteria: [
        { key: "name", field: "name", label: "Mã phiếu", type: "char" },
        { key: "employee_name", field: "employee_name", label: "Nhân viên / mã TP", type: "char" },
        { key: "department_id", field: "department_id", label: "Phòng", type: "many2one" },
        { key: "work_date", field: "work_date", label: "Ngày công", type: "date" },
        { key: "state", field: "state", label: "Trạng thái", type: "selection", multi: true },
        { key: "reviewer_id", field: "reviewer_id", label: "Người xử lý", type: "many2one" },
    ],
});

/**
 * HR-ATTENDANCE-001 table filter profiles (DEC-044 inventory: docs/ui/TP_TABLE_FILTER_INVENTORY.md).
 * Every criterion maps to a stored field present in the action's search view.
 */
registerTableFilterProfile("tp.hr.attendance.day::days", {
    criteria: [
        { key: "employee_name", field: "employee_name", label: "Nhân viên / Mã TP", type: "char", placeholder: "Tên hoặc mã TP…" },
        { key: "work_date", field: "work_date", label: "Ngày công", type: "date" },
        { key: "department_id", field: "department_id", label: "Phòng", type: "many2one", allowEmpty: true },
        { key: "data_state", field: "data_state", label: "Tình trạng dữ liệu", type: "selection", multi: true },
    ],
});

registerTableFilterProfile("tp.hr.attendance.rule::rules", {
    criteria: [
        { key: "name", field: "name", label: "Tên quy tắc", type: "char", placeholder: "Tên quy tắc…" },
        { key: "date_from", field: "date_from", label: "Áp dụng từ", type: "date" },
        { key: "state", field: "state", label: "Trạng thái", type: "selection" },
    ],
});

registerTableFilterProfile("tp.hr.attendance.enti.employee.image", {
    criteria: [
        { key: "ten_nv", field: "ten_nv", label: "Họ tên trên máy chấm công", type: "char", placeholder: "Họ tên…" },
        { key: "ma_nv", field: "ma_nv", label: "Mã trên máy chấm công", type: "char", placeholder: "Mã…" },
        { key: "employee_id", field: "employee_id", label: "Nhân viên", type: "many2one", allowEmpty: true },
        { key: "department_id", field: "department_id", label: "Phòng ban", type: "many2one", allowEmpty: true },
        { key: "state", field: "state", label: "Trạng thái ảnh", type: "selection", multi: true },
        { key: "mapping_state", field: "mapping_state", label: "Xác định nhân viên", type: "selection", multi: true },
    ],
});
