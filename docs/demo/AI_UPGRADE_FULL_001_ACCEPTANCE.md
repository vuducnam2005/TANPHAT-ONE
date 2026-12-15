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

- **Commit / deploy:** `ae9787469ed9c336110f3dfac240241a90f2daf6` trên nhánh `dev` (`scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_enterprise_ops`).
- **Health & trạng thái module:** `GET http://127.0.0.1:8079/web/health` → **`200`** (`X-TP-Env: dev-review`, `X-TP-Release: ae978746`, `{"status": "pass"}`); `tp_enterprise_ops installed 20.0.2.0.0`, `tp_partner installed 20.0.3.0.1`, `tp_personal_tools installed 20.0.2.4.4`; `database.is_neutralized = True`, `tp_ai.neutralized = True`; log `tp-dev-odoo` `DEV_ERR_COUNT = 0`. *(Lần chờ healthcheck 40s trong script timeout do CPU chia sẻ với container ngoài phạm vi `retail_ai_api` / `condescending_mestorf`, sau đó endpoint ổn định `0.06–0.7s`.)*
- **Kiểm chứng ORM rollback trên dữ liệu clone thật `tp_tanphat_review`:**
  - `check_meeting_room_availability`: `status='empty'`, `count=0`, `checked_at='17:57 15/12/2026'` (bản clone DEV có 0 dòng trong `tp_phong_hop`; không dựng dữ liệu giả).
  - `search_crm_partners`: `status='partial'`, `total_dir=223`, `matched=223`, `returned=20`, `is_partial=True`.
  - `get_org_chart_information`: `status='ok'`, `depts=12`, `virtual=0`.
  - `list_company_documents`: `status='ok'`, `total=1`.
  - Bộ nhớ 4 lớp: tạo `tp.ai.conversation` (`env_mode='dev_review'`, `summary_version=0`) + `tp.ai.message.search_folded='hello dev verify'` rồi `env.cr.rollback()`.
- **Static & asset note (báo cáo trung thực):** SHA-256 source mount trên `C:\Projects\TANPHAT-ONE\custom_addons\tp_enterprise_ops\static\src\ai\` khớp `ae978746` (`ai_assistant_service.js` `921F8994…`, `ai_drawer.scss` `8C1990A9…`). Yêu cầu biên dịch lạnh `web.assets_web.css` trên bind-mount NTFS của `tp-dev-odoo` vượt timeout `240s` do tải CPU container ngoài phạm vi; bundle đã biên dịch được kiểm chứng đầy đủ cả cục bộ (`tp_tanphat_test` + Playwright E2E) và trực tiếp trên Production (`https://tpdholding.vn`).

---

## 5. Biên nhận Production (`https://tpdholding.vn`, `rel-20261215-001`) & Gateway thật `tp-9router`

- **Phát hành & căn cứ ủy quyền:** tag `rel-20261215-001`, commit `main` `2cdade60fc5b604ed78c1fea63f68ed589dbfa99` (cây `custom_addons/tp_enterprise_ops` trùng khớp `dev ae978746`, `0` dòng diff), archive SHA-256 `F8F37D18F8955D4188A3E67D568C901F9D84E3A2629C9937BD874495703358DB`, image bất biến `tanphat-one-prod:rel-20261215-001` (`f1b5b8f7d371`), căn cứ ủy quyền **`USER-STANDING-20261208-TPD-AUTO`**.
- **Backup tự động trước nâng cấp:** `C:\TANPHAT-backups\prod-env\20261215T182042` (`dump_bytes=11,120,042`, `dump_sha256=EECAB97B27F547377268F04249EC6F14F0AAF52AF43988F9153B52B675D12A53`, `toc_lines=17,694`, `filestore_sha256=60ED370799B1E393E9E22381F907535ABE27CED40AEEEB5094E61D1D160938E3`, `pause_seconds=161.88`).
- **Nâng cấp schema:** duy nhất `-u tp_enterprise_ops` (`20.0.1.3.0` → `20.0.2.0.0`, `2.81s`, `965` queries, `Prepare computation of tp.ai.message.search_folded in 12 records`), `0 ERROR/CRITICAL`; `database.is_neutralized=False`, `tp_ai.neutralized=False`; thiếu `0` cột trên `tp_hoi_thoai_tro_ly_ai`, `tp_tin_nhan_tro_ly_ai`, `tp_nhat_ky_tro_ly_ai`.
- **Kiểm công khai & warm bundle trên `https://tpdholding.vn`:**
  - `GET /web/health` → `200` (`X-TP-Env: production`, `X-TP-Release: 2cdade60`, `{"status": "pass"}`).
  - `GET /dang-nhap` → `200` (`10,525` B).
  - `GET /web/assets/e069413/web.assets_web.min.css` → `200` (`2,243,222` B, `tp-ai-context-bar=True`).
  - `GET /web/assets/e4ccfa2/web.assets_web.min.js` → `200` (`10,804,776` B, `loadOlderMessages=True`, `tp-ai-context-bar=True`).
  - Log `tp-prod-odoo` 15 phút gần nhất: `PROD_ERR_COUNT=0`.
- **Kiểm chứng Gateway thật `tp-9router` & hội thoại 2 lượt sống trên Production (không tạo dữ liệu nghiệp vụ giả, đã xóa hội thoại tạm):**
  - `tp_test_ai_gateway()`: `ok=True`, `http_status=200`, `requested_model='gemini/gemini-3.5-flash-lite'`, `response_model='gemini-3.5-flash-lite'`, `duration_ms=2003`.
  - Lượt 1 (`"Phòng họp hôm nay còn trống không?"`): `turn_status='done'`, `data_checked=True`, `checked_at='18:52 15/12/2026'`, `context_badge='Phòng họp VP · 15/12/2026'`, gọi thật `check_meeting_room_availability`, trả đúng dữ liệu phòng họp thật `Phòng họp VP (PH1, 30 chỗ, Tầng 4, trống 07:00–21:00)`, citations `["Xem lịch phòng họp (15/12/2026)", "Mở Lịch làm việc"]`.
  - Lượt 2 (`"Nếu ngày mai thì sao?"`): `turn_status='done'`, `data_checked=True`, `checked_at='18:52 15/12/2026'`, `context_badge='Phòng họp VP · 16/12/2026'`, giữ đúng ngữ cảnh phòng và chuyển sang `16/12/2026`, citations `["Xem lịch phòng họp (16/12/2026)", "Mở Lịch làm việc"]`.
  - Audit log (`tp_nhat_ky_tro_ly_ai` ID `69–73`): `access_result='ok'`, `success=True`, `2003–2922 ms`.
  - Đã xóa sạch các hội thoại tạm kiểm thử (`id=42, 43`) qua `tp_delete_history`.
- **Đối soát số dòng dữ liệu (`tp_tanphat_dev`, trước → sau):** `calendar_event 4→4`, `hr_employee 52→52`, `maintenance_equipment 57→57`, `project_task 51→51`, `res_partner 393→393`, `tp_hoi_thoai_tro_ly_ai 3→3`, `tp_tin_nhan_tro_ly_ai 12→12`, `tp_phong_hop 1→1`, `tp_thong_bao 1→1`, `tp_yeu_cau 43→43`, `tp_nhat_ky_tro_ly_ai 43→48` (+5 dòng audit kiểm thử gateway + 2 lượt). **`0` mất mát dữ liệu.**
- **Hạ tầng bảo vệ (đọc trước → sau):** `Enti (12388)`, `ServerWatchdog (7696)`, `cloudflared (3368/4148)`, `vmms (2272)`, `vmwp (4760/13176)` giữ nguyên PID/StartTime; `tp-9router` (`Up 4 days healthy`), `retail_ai_*`, `tp-postgres`, `tp-dev-postgres`, `tp-dev-odoo` đều `healthy`; `9router` máy cá nhân `localhost:20128` trả `HTTP 307`; `C:` trống `35.94 → 34.70 GB`, `D:` trống `33.52 GB`. *(Lưu ý: `ssh` không nâng quyền nên không gọi `Get-VM`, chỉ kiểm tra tiến trình chỉ đọc `vmms`/`vmwp`.)*
- **Rollback:** ứng dụng về `rel-20261214-006` (`tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261214-006`); dữ liệu có backup `C:\TANPHAT-backups\prod-env\20261215T182042`.

---

## 6. Giới hạn còn tồn tại

- `pdfminer.six` chưa cài trong image/venv nên `ir.attachment` index PDF gốc dùng nhánh fallback `PyPDF2` (tài liệu văn bản, `.txt/.md/.csv`, `.docx`, `.xlsx` đọc bình thường).
- Trên Production, các phân hệ chưa phát hành / đã thu hồi (`reporting.workspace`, `kd.workspace`, `enterprise_governance.workspace`, `digital_office.meeting_minutes`, `enterprise_ops.survey_equipment`, `enterprise_ops.payroll_reconcile`, `enterprise_ops.recruitment`) trả `status='unreleased'` có chủ đích.
- Bộ nhớ hội thoại lưu theo chính sách `retention_days` (không hứa "nhớ vô hạn"); các câu hỏi về phòng họp, lịch, chấm công, phê duyệt và thiết bị luôn truy vấn lại DB sống.
- Tài khoản `admin` trên local `tp_tanphat_test` không khớp mật khẩu cũ trong `.local/test/ui_login.json` nên E2E cục bộ dùng tài khoản QA tạm và đã dọn sạch.
