# CRM-002 — Lược đồ dữ liệu và phân quyền "Khách hàng & Đối tác"

> Module: `tp_partner` 20.0.1.1.0 (P2) · Ngày: 12/12/2026 · Thay thế phễu CRM-001 (`tp_crm_project_bridge`).

## 1. Lược đồ

Không tạo model đối tác song song: danh bạ là `res.partner` mở rộng.

| Model / trường | Kiểu | Ghi chú |
| :--- | :--- | :--- |
| `res.partner.tp_partner_code` | Char, chỉ đọc, unique index khi khác NULL | `DT-0001` từ sequence `tp.partner.code`; cấp một lần khi tạo từ app hoặc khi có vai trò đầu tiên |
| `res.partner.tp_partner_role_ids` | M2M → `tp.partner.role` (bảng `tp_partner_role_rel`) | Nhiều vai trò cho một đối tác (Q2) |
| `res.partner.tp_cooperation_state` | Selection, tracking | Tiềm năng / Đang hợp tác / Tạm ngưng / Ngừng hợp tác (danh sách đen) |
| `res.partner.tp_blacklist_reason` | Text, tracking | Bắt buộc khi danh sách đen (constraint) |
| `res.partner.tp_owner_user_id` | M2O `res.users` (nội bộ), tracking | Mặc định người tạo |
| `res.partner.tp_main_contact_id` | M2O `res.partner` | Phải là người liên hệ con của chính đối tác |
| `res.partner.tp_in_directory` | Boolean lưu | Có mã và là cấp trên |
| `res.partner.tp_is_internal` | Boolean tính (search) | Đối tác của user nội bộ, công ty, `hr.employee.work_contact_id` |
| `res.partner.tp_project_count`, `tp_contract_count` | Tính, không lưu | Từ `tp.project.participation`, `tp.contract`, `tp.allocation` (khoán thầu phụ), đọc bằng quyền người dùng |
| `res.partner.tp_contract_value` | Monetary tính | Chỉ khi có quyền tài chính; người khác nhận 0 và cột bị ẩn |
| `tp.partner.role` | name (dịch), code (unique), color, sequence, active | 6 vai trò mặc định `noupdate`; không đổi mã vai trò mặc định |
| `tp.partner.document` | partner, loại, số hiệu, ngày cấp, ngày hết hạn, tệp, ghi chú, `reminder_expiry_date` | Trạng thái hạn: còn hạn / sắp hết hạn (≤ 30 ngày) / đã hết hạn / không thời hạn. Cron ngày `ir_cron_document_expiry_reminder` (P2) |
| `res.partner.tp_specialty_ids` (P2) | M2M → `tp.partner.specialty` (bảng `tp_partner_specialty_rel`) | Lĩnh vực chuyên môn |
| `res.partner.tp_region_state_ids` (P2) | M2M → `res.country.state` (bảng `tp_partner_region_state_rel`) | Khu vực hoạt động |
| `res.partner.tp_allocation_ids` (P2) | O2M → `tp.allocation` (`allocation_kind = subcontract`), nhóm `tp_core.group_user` | Tab Khoán / thầu phụ, chỉ đọc; quy tắc dự án của KH-KD vẫn áp dụng |
| `res.partner.tp_subcontract_count` (P2) | Integer tính, không lưu | Số hồ sơ khoán thầu phụ đọc được bằng quyền người dùng |
| `res.partner.tp_evaluation_score`, `tp_evaluation_count` (P2) | Float (3,2) / Integer, lưu, nhóm editor | Trung bình `score` các lần đánh giá |
| `tp.partner.specialty` (P2) | name (dịch), color, sequence, active | 5 mục mặc định `noupdate`: Khảo sát, Thiết kế, Thẩm tra, Giám sát, Tư vấn QLDA. Danh mục riêng, không đổi tên `tp.crm.service.type` (thuộc phễu CRM-001, giữ nguyên để rollback) |
| `tp.partner.evaluation` (P2) | partner (bắt buộc là nhà thầu phụ trong danh bạ), dự án (tùy chọn), ngày, người đánh giá (người tạo, chỉ đọc), 4 điểm dạng chọn bắt buộc 1–5 (chất lượng, tiến độ, an toàn, hợp tác), `score` trung bình lưu, nhận xét | Chọn điểm bắt buộc (báo ngay trong hộp thoại); constraint vai trò Nhà thầu phụ |

Danh bạ = `tp_partner_code != False AND parent_id = False AND tp_is_internal = False`. Gắn mã cho user nội bộ, nhân viên, pháp nhân công ty hoặc người liên hệ con bị từ chối (`ValidationError`).

Khi cài, `_tp_partner_register_existing()` đăng ký các đối tác ngoài đã có trong hợp đồng, quan hệ dự án và khoán thầu phụ, kèm vai trò suy ra (chủ đầu tư, tổng thầu, liên danh, thầu phụ). Không đụng dữ liệu khác, chạy lại không đổi mã.

## 2. Nhóm quyền (Q1)

| Nhóm | Gán qua (implied, không gán tài khoản thật) | Quyền |
| :--- | :--- | :--- |
| Người dùng nội bộ (`base.group_user`) | — | Xem danh bạ, người liên hệ, dashboard thẻ 1–4 |
| `tp_partner.group_partner_editor` "Tạo / sửa đối tác" | `tp_kd_workspace.group_scoped_staff`, `sales_team.group_sale_salesman` | Tạo/sửa đối tác và người liên hệ trong danh bạ, tài liệu năng lực, việc cần làm; thẻ 5–6 |
| `tp_partner.group_partner_manager` "Lãnh đạo" | `sales_team.group_sale_manager`, `base.group_system` | Thêm: đưa vào/gỡ khỏi danh sách đen, sửa lý do; xóa đối tác chưa có lịch sử; chọn "Tất cả" trên dashboard; tạo/sửa/xóa đánh giá nhà thầu phụ |
| Quản trị (`base.group_system`) | — | Cấu hình Vai trò, Lĩnh vực chuyên môn, Thẻ |

ACL (`security/ir.access.csv`):

- `res.partner` create/update cho editor, giới hạn bằng domain "đối tác trong danh bạ hoặc người liên hệ của đối tác trong danh bạ". Quyền gốc Odoo cho đối tác khác giữ nguyên.
- `res.partner` delete cho manager, cùng domain. `@api.ondelete` chặn xóa khi đối tác đã có hợp đồng, quan hệ dự án hoặc khoán: chỉ lưu trữ.
- `tp.partner.role` đọc cho mọi người dùng, ghi cho quản trị.
- `tp.partner.document` CRUD cho editor (người xem thường không thấy tab tài liệu).
- `tp.partner.specialty` đọc cho mọi người dùng, tạo/sửa cho quản trị (không xóa: lưu trữ).
- `tp.partner.evaluation` đọc cho editor (KH-KD xem điểm khi chọn thầu phụ), CRUD cho lãnh đạo. Người dùng thường không đọc được đánh giá lẫn `tp_evaluation_score` (trường có `groups`).

Ma trận P2:

| Thao tác | Người xem | KH-KD (editor) | Lãnh đạo / quản trị |
| :--- | :---: | :---: | :---: |
| Xem lĩnh vực, khu vực | ✓ | ✓ | ✓ |
| Sửa lĩnh vực, khu vực của đối tác | — | ✓ | ✓ |
| Cấu hình danh mục lĩnh vực | — | — | quản trị |
| Xem / thêm tài liệu năng lực | — | ✓ | ✓ |
| Xem đánh giá, điểm trung bình | — | ✓ | ✓ |
| Tạo / sửa / xóa đánh giá | — | — | ✓ |
| Xem tab Khoán / thầu phụ | theo quyền dự án KH-KD | theo quyền dự án | theo quyền dự án |
| Nhận việc nhắc hồ sơ hết hạn | — | nếu là người phụ trách | nếu là người phụ trách |

Cron nhắc hạn (`tp.partner.document._cron_expiry_reminder`, chạy hằng ngày bằng quyền hệ thống): với mỗi tài liệu có ngày hết hạn ≤ hôm nay + 30 ngày (kể cả đã quá hạn mà chưa nhắc) của đối tác còn hoạt động trong danh bạ, tạo một việc "To-Do" trên hồ sơ đối tác cho người phụ trách (user nội bộ còn hoạt động), hạn = ngày hết hạn. Mỗi tài liệu chỉ nhắc một lần cho một ngày hết hạn (`reminder_expiry_date`); đổi ngày hết hạn thì nhắc lại. Đối tác chưa có người phụ trách thì chờ đến khi có.

Bảo vệ thêm trong mã:

- Người không phải lãnh đạo không đổi được `tp_blacklist_reason` và không chuyển trạng thái vào/ra danh sách đen (`AccessError`), kể cả khi tạo mới.
- Guard trưởng phòng KH-KD (`_kd_head_contact_guard`) được nới chỉ cho đối tác thuộc danh bạ khi người dùng là editor. Hồ sơ cá nhân, user và nhân viên vẫn bị chặn như trước.
- Thông tin ngân hàng (`bank_ids`) chỉ hiện cho editor.

## 3. Dữ liệu tài chính

Quyền tài chính dùng lại capability `financial_read` của `tp.project.grant` (trường tìm kiếm `project.project.tp_financial_read_granted`). Giá trị hợp đồng = tổng `_amount_summary()['value']` của phiên bản đang hiệu lực, chỉ tính tiền tệ công ty và chỉ các hợp đồng người dùng đọc được số tiền. Người không có quyền: `tp_can_read_finance = False`, giá trị 0 và cột bị ẩn (`column_invisible`). Dashboard không trả giá trị hợp đồng cho họ.

## 4. Dashboard (RPC `get_tp_partner_dashboard`)

- Mọi số đếm `search_count` bằng quyền người gọi, không sudo.
- Thẻ "Hồ sơ năng lực sắp hết hạn" và "Việc quá hạn" trả `{"key", "access": false}`, không có số, cho người chỉ xem.
- Phạm vi người phụ trách: người xem = toàn danh bạ; editor = "Tôi"; lãnh đạo = "Tôi" hoặc "Tất cả".
- `action_tp_partner_open_kpi(key)` dùng chung domain với số đếm, nên danh sách mở ra khớp với con số.
- P3, ẩn ngay trong payload:
  - điểm đánh giá (`avg_score` của thẻ Nhà thầu phụ và của từng lĩnh vực), bảng hồ sơ hết hạn, hoạt động "đánh giá" / "tài liệu": chỉ editor trở lên; người chỉ xem nhận `rated: false`, không có khóa điểm;
  - bảng "Nhà thầu phụ cần lưu ý": chỉ lãnh đạo; người khác nhận `{"access": false}`; `action_tp_partner_open_segment("watch")` báo AccessError;
  - cột giá trị hợp đồng: khóa `value` chỉ có khi `_tp_user_can_read_finance()`; không trả 0 thay cho số ẩn;
  - số dự án / hợp đồng đếm bằng quyền người gọi (người không đọc được dự án thấy 0 dự án);
  - đổi trạng thái lấy từ `mail.message` loại `tracking` mà người gọi đọc được (Odoo 20 không cài `mail_tracking` ghi thay đổi vào nội dung tin nhắn).
- `action_tp_partner_open_segment(kind, value, filters)` (role / specialty / province / watch) dùng cùng phạm vi lọc với biểu đồ.
- `tp.partner.evaluation` thêm 4 cột lưu `value_quality`, `value_schedule`, `value_safety`, `value_cooperation` (Float, trung bình trong pivot); menu Báo cáo chỉ cho `group_partner_manager`.
- Thẻ Home "Đối tác": chỉ editor trở lên, số đọc bằng quyền người dùng.

## 5. Production

Các tab Dự án và Hợp đồng đọc `tp.project.participation` và `tp.contract`. Hai model này thuộc tính năng `kd.workspace` (đang rút khỏi Production), nên tab là danh sách chỉ đọc `no_open`: dữ liệu đi qua `web_read` của `res.partner` và không gọi RPC trực tiếp lên model bị chặn.
