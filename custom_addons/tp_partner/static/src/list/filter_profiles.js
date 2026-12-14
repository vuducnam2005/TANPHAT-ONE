import { registerTableFilterProfile } from "@tp_web_home/search/filter_domain";

/** DEC-044 filter profiles of the CRM-003 tables (every field is searchable on the server). */
registerTableFilterProfile("res.partner::partner_directory", {
    criteria: [
        { key: "tp_search_query", field: "tp_search_query", label: "Tìm nhanh", type: "char", placeholder: "Tên, mã CRM, mã nguồn, SĐT, MST…" },
        { key: "tp_partner_role_ids", field: "tp_partner_role_ids", label: "Vai trò", type: "many2one", relation: "tp.partner.role" },
        { key: "is_company", field: "is_company", label: "Loại đối tượng", type: "boolean", positiveLabel: "Tổ chức", negativeLabel: "Cá nhân" },
        { key: "tp_specialty_ids", field: "tp_specialty_ids", label: "Lĩnh vực", type: "many2one", relation: "tp.partner.specialty" },
        { key: "state_id", field: "state_id", label: "Khu vực (Tỉnh / thành)", type: "many2one", allowEmpty: true },
        { key: "tp_region_state_ids", field: "tp_region_state_ids", label: "Khu vực hoạt động", type: "many2one", relation: "res.country.state" },
        { key: "tp_cooperation_state", field: "tp_cooperation_state", label: "Trạng thái hợp tác", type: "selection", multi: true },
        { key: "tp_owner_user_id", field: "tp_owner_user_id", label: "Người phụ trách", type: "many2one", allowEmpty: true },
        { key: "tp_is_missing_info", field: "tp_is_missing_info", label: "Thiếu thông tin", type: "boolean", positiveLabel: "Thiếu thông tin", negativeLabel: "Đủ thông tin cơ bản" },
        { key: "category_id", field: "category_id", label: "Thẻ", type: "many2one", relation: "res.partner.category" },
    ],
});
registerTableFilterProfile("res.partner::partner_contacts", {
    criteria: [
        { key: "name", field: "name", label: "Họ tên / điện thoại", type: "char", placeholder: "Họ tên, điện thoại, email…" },
        { key: "parent_id", field: "parent_id", label: "Đối tác", type: "many2one" },
    ],
});
registerTableFilterProfile("tp.partner.document::partner_documents", {
    criteria: [
        { key: "partner_id", field: "partner_id", label: "Đối tác", type: "many2one" },
        { key: "doc_type", field: "doc_type", label: "Loại tài liệu", type: "selection", multi: true },
        { key: "expiry_state", field: "expiry_state", label: "Tình trạng hạn", type: "selection", multi: true },
        { key: "expiry_date", field: "expiry_date", label: "Ngày hết hạn", type: "date" },
    ],
});
registerTableFilterProfile("tp.partner.evaluation::partner_evaluations", {
    criteria: [
        { key: "partner_id", field: "partner_id", label: "Nhà thầu phụ", type: "many2one" },
        { key: "project_id", field: "project_id", label: "Dự án", type: "many2one", allowEmpty: true },
        { key: "evaluator_id", field: "evaluator_id", label: "Người đánh giá", type: "many2one" },
        { key: "date", field: "date", label: "Ngày đánh giá", type: "date" },
    ],
});
