# AI-UPGRADE-FULL-001 — Biên bản Nghiệm thu Trợ lý AI TPD Holding (`tp_enterprise_ops 20.0.2.0.0`)

- **Mã thay đổi:** `CHG-20261215-001` (`feat/ai-upgrade-full-001` trên nền `origin/dev b0ab5bc9`).
- **Tài liệu kiến trúc & inventory đầy đủ:** [TP_AI_ASSISTANT_FULL_UPGRADE_001.md](../architecture/TP_AI_ASSISTANT_FULL_UPGRADE_001.md).
- **Phạm vi runtime:** duy nhất addon `custom_addons/tp_enterprise_ops` (`20.0.1.3.0` → `20.0.2.0.0`, phụ thuộc bổ sung `tp_partner`, `tp_personal_tools`); giữ nguyên tên bảng PostgreSQL tiếng Việt (`tp_hoi_thoai_tro_ly_ai`, `tp_tin_nhan_tro_ly_ai`, `tp_nhat_ky_tro_ly_ai`); không thêm DB/vector store riêng; không mở lại module đã thu hồi khỏi Production (`release_registry.py` `production=False`); không tự mở thêm quyền ghi cho AI.

---

## 1. Ma trận nghiệm thu (Tính năng × Câu hỏi × Vai trò × Dữ liệu × Kết quả mong đợi)

| Nhóm / Tính năng | Câu hỏi đại diện | Vai trò kiểm thử | Dữ liệu / Tool nguồn | Kết quả mong đợi | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| **A. Nhân sự & Tổ chức** | Hồ sơ tôi? Quân số? Phòng ảo? Sơ đồ tổ chức? Hồ sơ thiếu? | NV thường / QL / Admin / Admin hệ thống | `get_my_information`, `get_public_org_summary`, `search_employee_directory`, `get_org_chart_information`, `get_profile_completeness` | NV chỉ thấy công khai + bản thân; phòng ảo `tp_is_virtual` đánh dấu rõ; tách quân số phòng chính không đếm trùng; phân trang chính xác | **PASS** (`TestAiFullUpgrade001.test_group_a`, `TestAiAnswerScope001`) |
| **B. Chấm công** | Công tôi? Đi muộn? Nghỉ phép duyệt? Ghi chú xuất Excel? Đồng bộ nguồn? | NV thường / QL / Admin / Admin hệ thống | `get_my_attendance`, `get_employee_attendance`, `get_attendance_issues`, `get_attendance_summary`, `preview_attendance_correction` | Đọc lớp phủ `tp.hr.attendance.sheet.override` (`ATT-ADMIN-SHEET-EDIT-001`), nghỉ phép/đi muộn/về sớm duyệt; sắp xếp toàn tập trước cắt; chặn sửa trực tiếp qua AI | **PASS** (`TestAiFullUpgrade001.test_group_a`, `TestAiAssistantHrAttendance`) |
| **C. Yêu cầu & Phê duyệt** | Phiếu của tôi? Chờ tôi duyệt? Chi tiết mã `DN-...`, bước nào, ai duyệt, lịch sử? | NV thường / Người duyệt / Admin | `get_request_information`, `get_request_detail` | Khớp chính xác `=ilike` mã nhiều đoạn (`DN-YYYYMM-NNNN`), fallback `ilike`; sorting `NULLS LAST` theo `submitted_at`; lịch sử bất biến + cầu nối dữ liệu sau duyệt | **PASS** (`TestAiFullUpgrade001.test_group_a`, `TestAiAnswerScope001`) |
| **D. Văn phòng số — Phòng họp (bắt buộc)** | "Phòng họp hôm nay còn trống không?" → "Tôi cần 2 tiếng, 8 người." → "Ngày mai thì sao?" → "Đổi sang phòng B." → "14h–16h có trùng không?" | NV thường / QL / Admin | `check_meeting_room_availability`, `get_my_room_bookings` (tái sử dụng `tp.meeting.room` + `calendar.event._tp_find_room_conflict`) | Không lộ tiêu đề/người họp riêng tư nhưng vẫn chặn giờ bận; xử lý lịch cả ngày, qua đêm, lặp, hủy, tiếp giáp, đồng thời `tp_room_book`, qua nửa đêm; **không** nhận nhầm `"hôm nay"` làm tên phòng hay `"tôi"`/`"đổi sang"` làm buổi tối/sáng; giữ tên thật `"Phòng họp Mai"` | **PASS** (`TestAiFullUpgrade001.test_group_d` + Playwright E2E) |
| **D. Văn phòng số — Thông báo & Lịch** | Thông báo mới? Đọc tệp đính kèm? Lịch làm việc? | Đúng/sai đối tượng nhận | `get_announcements`, `get_work_calendar` | Kiểm `_tp_is_user_in_audience` + `_tp_can_download_attachment`; đọc `ir.attachment.raw` an toàn trên Odoo 20 (`LocalBinaryFile`) | **PASS** (`TestAiFullUpgrade001.test_group_a`) |
| **E. Việc cá nhân** | Việc của tôi? Quá hạn? Việc gắn lịch? | NV thường | `get_personal_tasks` | Đúng `_tp_my_work_domain`, `overdue_count`, `linked_events` (`res_model_id='project.task'`) | **PASS** (`TestAiFullUpgrade001.test_group_a`) |
| **F. Kho & Thiết bị** | Thiết bị tôi giữ? Tồn kho? Phiếu cấp phát/thu hồi/sửa chữa? | NV thường / Admin | `get_equipment_information` | `mine` mở cho mọi NV; tồn kho/người giữ khác/phiếu giao nhận trả `status='forbidden'` với NV thường; `scope='survey'` khóa theo `release_registry` | **PASS** (`TestAiFullUpgrade001.test_group_a`, `test_group_e`) |
| **G. CRM (`tp_partner`)** | Danh bạ 4 nhóm? Liên hệ? Hồ sơ năng lực? Đánh giá? Dòng chờ đối chiếu? | NV thường / Editor / Manager | `search_crm_partners`, `get_crm_partner_detail_and_ops` | Tổng thật (`total_directory` vs `returned_count`, `is_partial=True`), chặn `res.partner` nội bộ; `resolution_state='pending'` | **PASS** (`TestAiFullUpgrade001.test_group_a`, `test_group_e`) |
| **H. Kế hoạch & Báo cáo** | Kế hoạch, mục tiêu, báo cáo? | Admin / NV | `get_reports_plans_and_office` | Kiểm `is_feature_released(env, 'reporting.workspace')`; trên Production trả `status='unreleased'`, không tạo dữ liệu giả/link thu hồi | **PASS** (`TestAiFullUpgrade001.test_group_a`) |
| **I. Nội quy & Tài liệu** | Danh sách tài liệu? Mục X? Tài liệu hết hiệu lực? Prompt injection? | NV thường / Admin nội quy | `list_company_documents`, `search_company_regulations`, `get_regulation_section` | Phân biệt `active` vs `expired/superseded/archived`; bọc `UNTRUSTED_POLICY_REFERENCE_DATA`, từ chối chỉ thị dụ AI bỏ quyền | **PASS** (`TestAiFullUpgrade001.test_group_f_g_h`, `TestAiPolicy001`) |
| **B. Hội thoại dài (42 lượt)** | Chuỗi 42 lượt, đổi phòng, đổi người (`Hưng AIU` → `tháng trước` → `Nam AIU`), hỏi lại mã `MKT-998811` lượt 1 | Admin hệ thống | Bộ nhớ 4 lớp (`ai_memory.py`) | Tự chạy tóm tắt Lớp 3 (`summary_upto_message_id > 0`, `summary_version >= 1`, `items >= 4`), Lớp 4 recall khớp `MKT-998811`, phân trang `before_id` | **PASS** (`TestAiFullUpgrade001.test_group_b`) |
| **E. Phân quyền & thu hồi giữa hội thoại** | 5 vai trò (`DEC-076`), thu hồi quyền giữa phiên, truy cập `conv_id` người khác/công ty khác, xóa sạch hội thoại | NV / QL / Admin ủy quyền / Admin hệ thống / Admin tối cao | `_tp_check_owner`, `_tp_is_message_accessible`, `_tp_render_accessible_summary`, `context_badge` | Thu hồi có hiệu lực ngay ở cả 4 lớp + `context_badge` + `user_corrections`; không rò rỉ xuyên user/company/`env_mode`; xóa sạch cả transcript, tóm tắt, `search_folded` | **PASS** (`TestAiFullUpgrade001.test_group_e`) |
| **F–G. Chính xác, idempotency, đồng thời** | Tên trùng, sửa đối tượng, dữ liệu một phần, JSON luôn hợp lệ, gửi trùng `client_turn_id`, timeout/lỗi nguồn | Nhiều vai trò | Savepoint `UniqueViolation`, `_tp_serialize_tool_result_for_llm`, CAS `summary_version`/`context_version` | Không nhân đôi lượt, không cắt giữa chuỗi JSON, không dùng kết quả cũ thay trạng thái sống khi nguồn lỗi | **PASS** (`TestAiFullUpgrade001.test_group_f_g_h`) |

---

## 2. Thiết kế Bộ nhớ 4 Lớp & Chính sách Lưu giữ

Xem chi tiết tại [TP_AI_ASSISTANT_FULL_UPGRADE_001.md](../architecture/TP_AI_ASSISTANT_FULL_UPGRADE_001.md) mục 2:
- **Lớp 1 (Lịch sử gốc):** `tp.ai.message` (`turn_status`, `search_folded`, `required_scopes_json`, `checked_at`, `client_turn_id`), cô lập theo `(user_id, company_id, env_mode, conversation_id)`.
- **Lớp 2 (Cửa sổ gần đây):** ngân sách `RECENT_TOKEN_BUDGET = 4500`, tối đa 24 tin, bảo toàn cặp hỏi–đáp, lọc quyền LIVE.
- **Lớp 3 (Tóm tắt tích lũy):** `summary_text`, `summary_items_json`, `summary_upto_message_id`, `summary_version` (optimistic CAS không giữ khóa DB khi gọi LLM), lọc quyền LIVE từng item.
- **Lớp 4 (Truy hồi tin gốc):** `search_conversation_history` + tự động truy hồi theo từ khóa/mã trong chính `conv.id`, ẩn cả cặp hỏi–đáp khi mất quyền, gắn nhãn `historical_notice`.
- **Trạng thái ngữ cảnh có cấu trúc:** `context_state_json`, `context_version`, lưu `(model, id, name, code)` + `required_scopes` + `verified_at`, cuộn ngày tương đối (`relative_today`/`relative_tomorrow`) qua nửa đêm theo `Asia/Ho_Chi_Minh`.
- **Xóa & lưu giữ:** `@api.autovacuum` dọn hội thoại quá `retention_days`; `tp_delete_history` xóa sạch `message_ids`, `summary_*`, `context_state_json`.

---

## 3. Kết quả kiểm thử (tách rõ từng loại bằng chứng)

### 3.1. Kiểm tra tĩnh (Static checks)
- `py_compile`: exit `0`.
- `ruff check --select F,E9,B,E7`: `All checks passed!` (exit `0`).
- Parse XML (`ai_drawer.xml`) + biên dịch SCSS (`libsass`, `23546` bytes): PASS (exit `0`).
- `node --check` (4 file JS trong `static/src/ai/`): exit `0`.
- `node scripts/tests/test_ai_launcher_geometry.mjs`: `5/5 pass` (exit `0`).

### 3.2. Kiểm thử Odoo trên CSDL thật `tp_tanphat_test` (mock LLM + tool/DB/RBAC thật)
- Lệnh: `odoo-bin -d tp_tanphat_test --test-tags "/tp_enterprise_ops:TestAiFullUpgrade001,/tp_enterprise_ops:TestAiAnswerScope001,/tp_enterprise_ops:TestAiAssistantHrAttendance,/tp_enterprise_ops:TestAiPolicy001,/tp_enterprise_ops:TestEnterprise18Cases" --stop-after-init --without-demo=True`
- Kết quả sau khi sửa hết lỗi fixture & NLP tiếng Việt: **`0 failed, 0 error(s) of 25 tests`** (`25 post-tests in 30.49s, 22630 queries`; `tp_enterprise_ops: 33 tests 30.44s`).
- Phân tách trung thực: phần gọi LLM trong test dùng `_FakeHttpResponse` (mocked LLM); **mọi truy vấn tool, kiểm tra phòng họp, ACL/RBAC, thu hồi quyền, 42 lượt hội thoại, CAS tóm tắt, truy hồi tin gốc và đọc tệp đính kèm đều chạy trên PostgreSQL `tp_tanphat_test` thật**.

### 3.3. Kiểm thử E2E Playwright (Desktop `1440×900` & Mobile `390×844`) trên `http://127.0.0.1:18079`
- **Lỗi thực tế do Playwright phát hiện và đã sửa ngay trong lượt này:**
  1. `"Phòng họp hôm nay còn trống không?"` bị trích nhầm `"hom nay"` làm `room_name`.
  2. `"Tôi cần 2 tiếng, 8 người."` bị từ không dấu `"toi"` (trong `"tôi"`) nhận nhầm thành `part_of_day='evening'` (và `"đổi sang"` có thể khớp `'morning'`).
  3. `"Phòng họp Mai hôm nay..."` có thể bị `\bmai\b` nhận nhầm thành `date='tomorrow'`.
  - Đã sửa bằng `_ROOM_STOP_WORDS`, `_detect_part_of_day(low, folded)` và regex lookbehind `(?<!phong\s)(?<!hop\s)\bmai\b` trong `ai_assistant.py`, kèm assert hồi quy mục `6c` trong `test_ai_full_upgrade_001.py`.
- **Kết quả chạy lại sau sửa (`e2e_ai_upgrade.cjs`, exit `0`):**
  - Desktop `1440×900`: FAB kéo `(1358,818) → (1138,658)` → bấm mở về đúng góc mặc định `(1358,818)`; popup nằm phía trên FAB (`y=226..806`, `410×580`); Turn 1 (`"Phòng họp hôm nay còn trống không?"`) trả đúng `Hội trường lớn (60 chỗ · Tầng 5)`, `Phòng họp Mai (16 chỗ · Tầng 3)`, `Phòng họp Sen (8 chỗ · Tầng 2)` kèm `17:00–21:00`, `checked_pills=1`, `citations=2`, `context_bar="Đang trao đổi: Phòng họp · 15/12/2026"`; Turn 2 (`"Tôi cần 2 tiếng, 8 người."`) cập nhật `context_bar="Đang trao đổi: Phòng họp · 15/12/2026 · 2 giờ · 8 người"` (không còn `"Buổi tối"`); bấm citation điều hướng `/app/van-phong-so/dat-phong-hop`; F5 giữ nguyên `conv_id=1886` và 2 tin trả lời; tạo mới/chuyển lại/xóa hội thoại tạm OK; tràn ngang `0px`.
  - Mobile `390×844`: popup `362×640` (`x=14, y=128`), `horizontal_overflow_px=0`, `checked_pills=1`, đã xóa hội thoại tạm.
  - `console_errors=[]`, `page_errors=[]`, không rò rỉ chuỗi kỹ thuật (`gemini/`, `9router`, `tool_calls`, `external_llm_enabled`).
  - Đã xóa sạch tài khoản QA tạm (`qa_ai_e2e_tmp`, `emp_id=13262`, 7 dòng audit `62918–62924`) trên `tp_tanphat_test` và khôi phục `ir_sequence_004` / `floor` về `991`.

---

## 4. Biên nhận DEV/REVIEW (`tpone.tadic.vn` / `127.0.0.1:8079`)

_Sẽ cập nhật ngay sau khi deploy DEV và chạy kiểm chứng thực tế trên `tp_tanphat_review`._

---

## 5. Biên nhận Production (`https://tpdholding.vn`, `rel-20261215-001`) & Gateway thật `tp-9router`

_Sẽ cập nhật ngay sau khi phát hành `rel-20261215-001` (ủy quyền `USER-STANDING-20261208-TPD-AUTO`), đối soát dữ liệu và kiểm thử trực tiếp 2 lượt qua `tp-9router`._

---

## 6. Giới hạn còn tồn tại

- `pdfminer.six` chưa cài trong image/venv nên `ir.attachment` index PDF gốc dùng nhánh fallback `PyPDF2` (tài liệu văn bản, `.txt/.md/.csv`, `.docx`, `.xlsx` đọc bình thường).
- Trên Production, các phân hệ chưa phát hành / đã thu hồi (`reporting.workspace`, `kd.workspace`, `enterprise_governance.workspace`, `digital_office.meeting_minutes`, `enterprise_ops.survey_equipment`, `enterprise_ops.payroll_reconcile`, `enterprise_ops.recruitment`) trả `status='unreleased'` có chủ đích.
- Bộ nhớ hội thoại lưu theo chính sách `retention_days` (không hứa "nhớ vô hạn"); các câu hỏi về phòng họp, lịch, chấm công, phê duyệt và thiết bị luôn truy vấn lại DB sống.
- Tài khoản `admin` trên local `tp_tanphat_test` không khớp mật khẩu cũ trong `.local/test/ui_login.json` nên E2E cục bộ dùng tài khoản QA tạm và đã dọn sạch.
