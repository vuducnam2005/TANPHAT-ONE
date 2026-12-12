# CRM-002 — Lược đồ dữ liệu và phân quyền "Khách hàng & Đối tác"

> Module: `tp_partner` 20.0.1.0.0 · Ngày: 12/12/2026 · Thay thế phễu CRM-001 (`tp_crm_project_bridge`).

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
| `tp.partner.document` | partner, loại, số hiệu, ngày cấp, ngày hết hạn, tệp, ghi chú | Trạng thái hạn: còn hạn / sắp hết hạn (≤ 30 ngày) / đã hết hạn / không thời hạn. P2 thêm cron nhắc |

Danh bạ = `tp_partner_code != False AND parent_id = False AND tp_is_internal = False`. Gắn mã cho user nội bộ, nhân viên, pháp nhân công ty hoặc người liên hệ con bị từ chối (`ValidationError`).

Khi cài, `_tp_partner_register_existing()` đăng ký các đối tác ngoài đã có trong hợp đồng, quan hệ dự án và khoán thầu phụ, kèm vai trò suy ra (chủ đầu tư, tổng thầu, liên danh, thầu phụ). Không đụng dữ liệu khác, chạy lại không đổi mã.

## 2. Nhóm quyền (Q1)

| Nhóm | Gán qua (implied, không gán tài khoản thật) | Quyền |
| :--- | :--- | :--- |
| Người dùng nội bộ (`base.group_user`) | — | Xem danh bạ, người liên hệ, dashboard thẻ 1–4 |
| `tp_partner.group_partner_editor` "Tạo / sửa đối tác" | `tp_kd_workspace.group_scoped_staff`, `sales_team.group_sale_salesman` | Tạo/sửa đối tác và người liên hệ trong danh bạ, tài liệu năng lực, việc cần làm; thẻ 5–6 |
| `tp_partner.group_partner_manager` "Lãnh đạo" | `sales_team.group_sale_manager`, `base.group_system` | Thêm: đưa vào/gỡ khỏi danh sách đen, sửa lý do; xóa đối tác chưa có lịch sử; chọn "Tất cả" trên dashboard; đánh giá thầu phụ (P2) |
| Quản trị (`base.group_system`) | — | Cấu hình Vai trò, Thẻ |

ACL (`security/ir.access.csv`):

- `res.partner` create/update cho editor, giới hạn bằng domain "đối tác trong danh bạ hoặc người liên hệ của đối tác trong danh bạ". Quyền gốc Odoo cho đối tác khác giữ nguyên.
- `res.partner` delete cho manager, cùng domain. `@api.ondelete` chặn xóa khi đối tác đã có hợp đồng, quan hệ dự án hoặc khoán: chỉ lưu trữ.
- `tp.partner.role` đọc cho mọi người dùng, ghi cho quản trị.
- `tp.partner.document` CRUD cho editor (người xem thường không thấy tab tài liệu).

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

## 5. Production

Các tab Dự án và Hợp đồng đọc `tp.project.participation` và `tp.contract`. Hai model này thuộc tính năng `kd.workspace` (đang rút khỏi Production), nên tab là danh sách chỉ đọc `no_open`: dữ liệu đi qua `web_read` của `res.partner` và không gọi RPC trực tiếp lên model bị chặn.
