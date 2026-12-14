# TPD Holding — Nghiệm thu Hoàn thiện Giao diện, Gỡ thẻ Đối tác phía trên, Nhập liệu Excel 13 sheet & Dọn source (14/12/2026)

**Change ID:** `CHG-20261214-001` (triển khai trên `dev` và chuẩn bị phát hành Production)  
**Phạm vi module cập nhật:** `tp_branding 20.0.2.11.0`, `tp_web_home 20.0.3.5.0`, `tp_partner 20.0.2.0.0`, `tp_hr_workspace 20.0.1.32.5`, `tp_hr_attendance 20.0.5.2.3`, `tp_enterprise_ops 20.0.1.2.3`.

---

## 1. Thiết kế lại giao diện Odoo mặc định còn sót lại

### Nguyên nhân gốc đã xử lý ở tầng nền dùng chung
1. **Biến SCSS thương hiệu Odoo 20 (`tp_branding/static/src/primary_variables.scss`):** trước đây không có file ghi đè trong `web._assets_primary_variables`, khiến màu tím mặc định Odoo (`#71639e`) xuất hiện xuyên suốt mọi nút chính native (`Mới`, `Áp dụng`, `Lưu cấu hình`, `Xác nhận gán`, `Chỉ số`, `Đổi chức vụ`), checkbox, facet tìm kiếm và biểu tượng trạng thái trống. Đã đăng ký `('prepend', 'tp_branding/static/src/primary_variables.scss')` đồng bộ sang bảng màu TPD Holding (`#1766c0`, `#17324d`, `#0d2b57`).
2. **Hệ thống giao diện native dùng chung (`tp_web_home/static/src/views/tpd_native_ui.scss`):**
   - Khắc phục lỗi viền đôi trên thanh tìm kiếm `.o_cp_searchview` / `.o_searchview` (gỡ viền `.form-control` lồng nhau từ `inputs.scss`).
   - Đồng nhất ControlPanel, ListView, FormView card + statusbar pill + ảnh đại diện có khung giới hạn + tab cuộn ngang + Chatter, Pivot/Graph card, Modal/Wizard không tràn viewport, thẻ trạng thái trống TPD thay thế SVG mặt cười màu tím mặc định Odoo, focus bàn phím và `prefers-reduced-motion`.
3. **Tinh chỉnh theo từng nghiệp vụ:**
   - **Khách hàng & Đối tác (`tp_partner`):** thiết kế lại hero `partner_directory_form` (avatar giới hạn 88px, tiêu đề tên đối tác, mã `DT-xxxx` + mã nguồn `ref` dạng pill, nút bật `Pháp nhân / Tổ chức`, lưới 2 cột nhãn rõ cho Vai trò / Lĩnh vực / Điện thoại / Email); thay bảng `mail.mail_activity_view_tree` thô bằng `partner_activity_list` tiếng Việt; bỏ `sample="1"` làm mờ dữ liệu giả trên Pivot/Graph; sửa `.o_tp_partner_page_size` không bẻ dọc `Hiển thị [100] dòng mỗi trang`; căn rộng cột `Tên đối tác`; sửa form Đánh giá & Tài liệu.
   - **Nhân sự (`tp_hr_workspace`):** giữ nút `Sửa hồ sơ` trên một dòng (`white-space: nowrap`).
   - **Chấm công (`tp_hr_attendance`):** gọn bố cục wizard cấu hình kết nối `enti_config_wizard_view`.
   - **Nguồn kiến thức AI (`tp_enterprise_ops`):** ẩn mặc định 4 cột phụ (`optional="hide"`) để các cột chính và badge hiển thị trọn vẹn không bị cắt chữ.

### Kết quả kiểm kê 52 màn hình & 5 kích thước màn hình (local `tp_tanphat_test`)
- **Trước sửa (52 màn hình):** phát hiện tím Odoo mặc định trên 14+ màn hình, viền đôi thanh tìm kiếm trên mọi màn native, thẻ Đối tác gây tràn hàng KPI Trang chủ, vỡ form đối tác/đánh giá/kiến thức AI.
- **Sau sửa (52 màn hình + 25 tổ hợp `360 / 390 / 768 / 1366 / 1920px`):** `purple=0`, `teal=0`, `hOverflow=0`, `consoleErr=0`, `pageErr=0`; F5 reload & Back/Forward hoạt động ổn định; quyền nhân viên thường đọc được danh bạ nhưng không thấy nút tạo/xuất/báo cáo/cấu hình.

---

## 2. Gỡ thẻ "Đối tác" khỏi dải KPI phía trên Trang chủ

- **Đã gỡ:** `custom_addons/tp_partner/models/home_card.py`, hàm `_tp_dash_home_summary()` trong `tp_partner/models/dashboard.py`, và quy tắc CSS chết `.tp-kpi-card.theme-teal` + `[data-card-count="5"]` trong `tp_web_home/static/src/home/home_launcher.scss`.
- **Giữ nguyên truy cập và dữ liệu:** ô ứng dụng **Khách hàng & Đối tác** trên lưới `Ứng dụng` Trang chủ, App Switcher và thanh bên `/app/doi-tac` giữ nguyên; không gỡ module `contacts`, không xóa `res.partner`.
- **Xác minh:** Trang chủ còn đúng 4 thẻ KPI cân đối (`Nhân sự`, `Yêu cầu phê duyệt`, `Công việc`, `Thông báo`), cả desktop lẫn mobile `360px`/`390px`; test `test_home_card_removed_from_top_kpi_strip` đạt.

---

## 3. Phân tích file Excel 13 sheet & Importer Khách hàng / Đối tác

- **Tệp nguồn đã xác minh (đọc chỉ đọc, không chạy macro):** bản lưu nguồn gốc `DA Temp.xlsm` (`S04.xlsm`), kích thước `381,570` bytes, **SHA-256:** `b09872dd439f199e5f80818d6f91e79d54966728c93b10792a50d126bd173db7`.
- **13 sheet:** `HDSD` (ẩn), `TU_DIEN` (ẩn), `Dashboard`, `DATA` (ô `D8` = Chủ đầu tư), `ChuDauTu`, `Thauphu`, `DM_HangMuc`, `DanhBa_ThauPhu` (237 dòng: 13 dòng `NB-01..NB-13` nội bộ + 224 dòng `TQ-001..TQ-230` bên ngoài), `NHAT_KY_TC`, `NHAT_KY`, `TEMPLATE_TP` (ẩn), `TP_TAFCO`, `TP_Phòng Thiết kế (nội bộ)`. `0` lỗi công thức.
- **Kiến trúc nhập liệu (`tp_partner/models/partner_import.py` + `scripts/tp_partner_import.py`):**
  - Nhập trực tiếp vào `res.partner` (không tạo model song song); tuyệt đối không gọi từ `post_init_hook`.
  - Lưu truy vết theo đợt (`tp.partner.import.batch`, `tp.partner.import.line`) gồm mã đợt, SHA-256, sheet, dòng nguồn, mã khóa nguồn, bản ghi đích và giá trị cũ để hỗ trợ hoàn tác an toàn theo batch (`--mode rollback`) mà không xóa bản ghi đã có hợp đồng/dự án/tài liệu/đánh giá.
  - Bỏ qua toàn bộ 13 dòng nội bộ (`NB-*`/`Nội bộ`) và chặn mọi tên trùng danh tính nhân viên/tài khoản/công ty nội bộ.
  - Cách ly minh bạch 2 dòng mơ hồ trùng tên khác mã nguồn (`TQ-087` dòng 102 và `TQ-230` dòng 241 — `Phạm Chí Thành`) vào danh sách `unresolved`, không tự gộp.
  - Giữ nguyên số `0` đầu của SĐT, tiếng Việt, tách chức vụ người liên hệ (`Giám đốc`, `Phó Giám đốc`, `Trưởng phòng`), không ghi đè dữ liệu người dùng đã chỉnh sau nhập, không tạo tài khoản/gửi email hay lời mời portal.
  - Xử lý đặc thù Odoo 20 (`res.partner.is_company` bị tính lại từ `has_vat` khi `create`): đảm bảo ghi bền `is_company=True` cho pháp nhân chưa có MST.
- **Thử nghiệm thật trên `tp_tanphat_test`:**
  - `preview`: đọc `255` dòng (`DATA: 18`, `DanhBa_ThauPhu: 237`), `223` thực thể duy nhất hợp lệ (`81` tổ chức + `142` cá nhân, `40` người liên hệ con), bỏ qua `13` dòng nội bộ, cách ly `2` dòng `unresolved`, `0` lỗi.
  - `apply` lần 1: `created=223`, `contacts_created=40`, `errors=0`.
  - `apply` lần 2 (idempotency): `created=0`, `linked=223`, `updated=0`, `contacts_created=0`.
  - `rollback`: gỡ sạch `223` đối tác + `40` liên hệ con của đợt thử nghiệm.

---

## 4. Dọn source và tối ưu gói triển khai

- **Tracked files đã gỡ (52 tệp, `1,266.20 KB`):**
  - `20` prompt đã hoàn thành trong `docs/prompts/` (giữ 2 prompt `CORP-REPORT-001` chưa phát hành và cập nhật chỉ mục `docs/prompts/README.md`).
  - `10` báo cáo review tháng 11/2026 đã thay thế trong `docs/reviews/`.
  - `11` tệp mockup tĩnh & prompt cũ (`deliverables/PROMPT_KHKD_NATIVE_18069.md`, `deliverables/kd-ui006-proposal/`).
  - `7` script probe một lần trong `scripts/` (`enti_att002_*`, `hr001_hoot.cjs`, `hr_auth_focus009.cjs`, `hr_dash002_checks.cjs`).
  - `4` tệp test lỗi thời/mồ côi trong `scripts/tests/` (`test_hr_attendance_metrics.py` gọi file `attendance_metrics.py` đã bị gỡ từ trước; `test_hr_attendance_latest_ui.cjs`, `test_hr_attendance_mine_ui.cjs`, `test_hr_attendance_scroll.cjs`).
  - `1` file code chết `custom_addons/tp_partner/models/home_card.py`.
  - Sửa toàn bộ `149` liên kết markdown trong `53` tệp tài liệu (`0` liên kết gãy).
- **Tối ưu image Production (`ops/config/Dockerfile.prod.dockerignore`):** loại trừ `custom_addons/*/tests`, `custom_addons/*/static/tests`, `scripts/tests`, `*.log` khỏi build context Production (giữ toàn bộ mã runtime và `migrations/`).
- **Dọn cache cục bộ `.local/` (trên máy phát triển):** thu hồi thực tế **`557.57 MB`** từ `40` thư mục ảnh chụp/trace QA cũ (bảo toàn 100% `.local/postgres`, `.local/odoo`, `.local/test`, `.local/logs`, `.local/ops-001`, `.local/ai-workflow`, `.local/ops-db-credentials`, `*_secrets.json`).

---

## 5. Kiểm thử đã chạy & Giới hạn

- **Odoo backend (`tp_tanphat_test`):**
  - Upgrade 6 module: `exit=0`, `0 ERROR/CRITICAL`.
  - `/tp_partner`: **42/42 PASS** (gồm `test_home_card_removed_from_top_kpi_strip` và `TestPartnerImport`).
  - `/tp_web_home`: **27/27 PASS**.
  - `/tp_branding`: **49/54 PASS** (5 test fail sẵn có do DB test chạy cờ `dev-review` có tiền tố `[DEV/REVIEW] ` trên `<title>`).
- **Unit test Python/Node:** `test_ai_workflow.py`, `test_env_ops_guards.py`, `test_backup_restore.py`, `test_enti_pure.py`, `test_auth_session_001.py`, `test_ai_launcher_geometry.mjs`, `test_hscroll_wheel.mjs`, `test_auth_session_frontend.cjs`, `test_hr_department_order.cjs`, `test_hr_employee_live_filter.cjs` đều **PASS**.
- **Giới hạn đã ghi nhận:** 3 test VM mock cũ trong `scripts/tests/` (`test_attendance_admin_ui.cjs`, `test_hr_attendance_dashboard.cjs`, `test_hr_employee_order.cjs`) và `test_hr_attendance_s3.py` / `test_hr_employee_export.py` cần cập nhật stub do thay đổi trước phiên này (chưa sửa trong phạm vi này để tránh mở rộng ngoài phạm vi). Trình duyệt kiểm chứng chạy headless Chromium trên DB test, chưa đăng nhập tài khoản nhân sự thật trên Production.
