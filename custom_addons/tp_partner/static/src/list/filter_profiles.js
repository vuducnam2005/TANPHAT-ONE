import { registerTableFilterProfile } from "@tp_web_home/search/filter_domain";

/** DEC-044 filter profiles of the CRM-002 tables (every field is searchable on the server). */
registerTableFilterProfile("res.partner::partner_directory", {
    criteria: [
        { key: "name", field: "name", label: "Tên / mã / MST", type: "char", placeholder: "Tên, mã DT, mã số thuế, email…" },
        { key: "tp_partner_role_ids", field: "tp_partner_role_ids", label: "Vai trò", type: "many2one", relation: "tp.partner.role" },
        { key: "tp_cooperation_state", field: "tp_cooperation_state", label: "Trạng thái hợp tác", type: "selection", multi: true },
        { key: "state_id", field: "state_id", label: "Tỉnh / thành", type: "many2one", allowEmpty: true },
        { key: "tp_owner_user_id", field: "tp_owner_user_id", label: "Người phụ trách", type: "many2one", allowEmpty: true },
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
