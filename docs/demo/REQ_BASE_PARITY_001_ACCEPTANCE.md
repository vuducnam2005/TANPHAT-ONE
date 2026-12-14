# Nghiệm thu `tp_request` `20.0.2.2.0` + `REQ-BASE-PARITY-001` Wave 1 (`20.0.2.3.0`)

- **Ngày:** `01/12/2026`
- **Phạm vi mã nguồn:** chỉ `custom_addons/tp_request` (`20.0.2.1.0` → `20.0.2.3.0`), bảo toàn nguyên trạng các quyết định đã chốt (`DEC-013`, `DEC-053/054`, `DEC-061`, `DEC-062`, `DEC-066`, `DEC-068`, `DEC-044`, `FORM-VALIDATION-001`) và tuyệt đối không chạm các diff của phiên khác (`tp_reporting`, `sidebar.js`, `AGENTS.md`, `ROADMAP.md`, v.v.).
- **Tài liệu nguồn:**
  - `.local/base-request-research-20261201/TP_REQUEST_BASE_INSPIRED_IMPLEMENTATION_PROMPT.md`
  - `.local/base-request-research-20261201/BASE_REQUEST_RESEARCH_20261201.md`
  - [Khảo sát Quản trị BASE Request](../architecture/TP_BASE_REQUEST_ADMIN_SURVEY_20261201.md) (`REF-BASE-REQUEST-20261201`)
  - Prompt Wave 1 REQ-BASE-PARITY-001 (`CLAUDE_REQ_BASE_PARITY_001.md`, đã lưu lịch sử Git)
  - [Kiến thức nghiệp vụ Request](../architecture/TP_BASE_REQUEST_BUSINESS_KNOWLEDGE.md)

## 1. Phạm vi đã hoàn thành

### 1.1 `tp_request 20.0.2.2.0` (Cốt lõi BASE-inspired trong kiến trúc Odoo native)

- **Biểu mẫu động & bất biến dữ liệu (`tp.request.type.field`, `custom_values_json`, `schema_snapshot_json`):** hỗ trợ 12 kiểu trường (chữ/số/tiền/ngày/giờ/chọn 1/nhiều/người dùng/phòng ban/đúng-sai), phân nhóm section, điều kiện hiển thị `visible_condition`, kéo thả/nút lên xuống sắp xếp trên Admin Builder, lưu đóng băng `schema_snapshot_json` khi gửi để hồ sơ cũ giữ nguyên cấu trúc khi Admin sửa loại đề nghị.
- **Nháp vs Phát hành cấu hình (`draft_config_json`, `config_state`):** Admin lưu nháp (`Có nháp chưa phát hành`) kiểm tra trước khi `Phát hành`, tránh ảnh hưởng tức thì lên nhân viên đang tạo đơn.
- **Kho mẫu chuẩn hóa mặc định tắt (`data/request_types_catalog.xml`):** 14 nhóm phân loại BASE (`Nhân sự & Chấm công`, `Thiết bị & IT`, `Tài chính`, `Hành chính`, `Dự án & Công việc`, v.v.), các mẫu mới mặc định `active=False` ẩn hoàn toàn khỏi người tạo đơn cho đến khi Admin cấu hình bước duyệt & kích hoạt.
- **Tiện ích người dùng & bộ lọc điều hành:** mẫu yêu thích (`tp.request.type.favorite`), đánh dấu cá nhân (`tp.request.bookmark`), `Dashboard` 2 biểu đồ cao đầu trang (`Chờ duyệt theo nhóm`, `Xu hướng theo ngày/tuần`), guard rời form chưa lưu (`askUnsavedChoice`, `.tp_req_modal_backdrop` `z-index: 1045` dưới hộp thoại xác nhận Odoo `1050`), **3 chiều lọc ngày theo múi giờ** (`submitted`, `due`, `completed`), dải tóm tắt 4 câu hỏi trên đầu hồ sơ chi tiết (`Ai gửi`, `Đang chờ ai`, `Hạn xử lý`, `Bước tiếp theo`).

### 1.2 `REQ-BASE-PARITY-001` Wave 1 (`tp_request 20.0.2.3.0`)

1. **Duyệt đồng thời trong bước (`approval_policy='all_required'`) & `tp.request.step.decision`:**
   - Ràng buộc `UniqueIndex (step_id, user_id)`; ghi nhận quyết định riêng từng người (`pending`/`approved`/`returned`/`rejected`/`skipped`).
   - Ghi nhận một phần (`partial_approved`), cập nhật ngay `current_approver_ids` còn lại, chặn bỏ phiếu lại/tự duyệt; `reject`/`return` vẫn dừng hoặc trả về ngay toàn bộ bước.
   - Tách rạch ròi chu kỳ nộp hồ sơ (`step.request_version` qua helper `_tp_active_cycle_version`) khỏi bộ đếm cập nhật đồng thời lạc quan (`rec.version`).
   - Hiển thị cảnh báo cấu hình nhẹ trong Admin nếu bước `all_required` có dưới 2 người duyệt cố định.
2. **Chuyển tiếp ngang hàng có kiểm soát (`action_forward`):**
   - Nút `Chuyển tiếp` mở hộp thoại 2 chế độ: **Chuyển tiếp (chưa duyệt)** (`forward_only` — chèn bước + giữ bước trả về sau khi người nhận duyệt xong) và **Chấp thuận và chuyển tiếp** (`approve_and_forward` — hoặc thêm người vào cùng bước đối với `all_required`).
   - Ràng buộc backend: đồng nghiệp nội bộ active cùng công ty, loại trừ người gửi và người chuyển tiếp, chặn chuyển tiếp bước đã/đang chờ trùng người, tối đa **3 lần chuyển tiếp/phiên bản** (`forward_depth`), khóa cứng `allow_forward=False` ở `attendance_correction` (`DEC-061`).
3. **Người theo dõi có luật & kiểm soát chỉnh (`tp.request.type.follower.rule`, `follower_edit_policy`):**
   - Tự hợp nhất người theo dõi mặc định (`default_follower_user_ids`) và người theo dõi theo phòng ban (`follower_rules`) khi `action_submit`, gắn nhãn nguồn trong `follower_meta_json` (`Mặc định` / `Theo phòng ban` / `Thủ công`).
   - Thực thi `follower_edit_policy` (`requester_and_approvers` / `approvers_only` / `locked`) ở cả API `action_update_followers` lẫn nút `Cập nhật` trên chi tiết; người theo dõi giữ nguyên quyền chỉ đọc (bị chặn duyệt/trả/từ chối ở backend).
4. **Ý kiến bắt buộc, Tiến trình SLA theo giờ làm việc & Danh sách parity:**
   - Thêm cờ `require_note_on_approve` và `require_note_on_forward` thực thi tại backend + dấu `*` trực quan tại UI; hiển thị khối **Ý kiến người duyệt** riêng trong mục Trao đổi (`approver_comments`).
   - Nút **Tiến trình (đã duyệt / tổng)** mở bảng chi tiết theo từng người duyệt dùng `elapsed_company_working_hours` (tính theo giờ làm việc xác nhận công ty) và trạng thái `Trong thời hạn` / `Quá hạn`.
   - Danh sách thêm bộ lọc **Vai trò của tôi** (`role`: `receiving` / `sending` / `following`), trích ngang nội dung (`summary_preview`) và chuỗi người duyệt thu gọn (`approver_chain`) trên từng dòng.
5. **An toàn IT Help Desk & 3 mẫu Thanh toán theo đơn vị (`Q6`):**
   - `_tp_check_it_password_guard` (`has_sensitive_password_pattern`) chặn người dùng lưu/gửi mật khẩu dạng thô trên `IT_SUPPORT` ngay qua `InlineErrors` (tuyệt đối không in lại chuỗi mật khẩu vào thông báo lỗi).
   - Bổ sung trường gợi ý `remote_support_id` (ID TeamViewer/AnyDesk, không hỏi mật khẩu) + `it_sla_tier`; bổ sung `FIN_TADIC_PAYMENT`, `FIN_TANPHAT_PAYMENT`, `FIN_TACICO_PAYMENT` (`active=False` chờ Admin giao người duyệt, giữ nguyên tuyến 2 cấp `DEC-066` cho `FIN_EXPENSE_ADVANCE`).

## 2. Kết quả kiểm chứng kỹ thuật trước triển khai

| Hạng mục | Lệnh / công cụ | Phạm vi | Kết quả quan sát thực tế |
|---|---|---|---|
| Python lint | `ruff check` trên 8 tệp Python đã sửa (`models/`, `migrations/`, `tests/`) | Toàn bộ code Python sửa/thêm trong phiên | **All checks passed!** (`0` lỗi) |
| JS / XML / QWeb static | `node --check`, `ElementTree`, kiểm tra whitelist QWeb OWL 3 | `request_detail`, `request_list`, `request_admin`, XML | `0` lỗi cú pháp; `0` lệnh gọi `Boolean(...)`/`Number(...)`/`String(...)` cấm trong QWeb |
| Odoo upgrade + Auto Test Suite (`tp_tanphat_test`, port `18079`) | `-u tp_request --test-enable --test-tags /tp_request,/tp_web_home,/tp_branding,/tp_admin_delegation,/tp_enterprise_ops` | Chạy sau lần sửa mã nguồn cuối cùng (migration `20.0.2.3.0` chạy `0.044s`) | **`0 failed, 0 error(s) of 65 tests`** (`tp_request`: `55` tests / `46.21s`; `tp_enterprise_ops`: `34` tests; `tp_admin_delegation`, `tp_branding`, `tp_web_home` toàn thắng; asset JS `3.03s` / CSS `1.51s` `0` lỗi SCSS) |
| Playwright E2E Chromium + Edge (`tp_tanphat_test`, `18079`) | `.local/base-request-research-20261201/run_ui_verify.py` (snapshot dump/restore PG sạch) | V22 + Wave 1 end-to-end (`1920`, `1366`, `768`, `390`, `360`, Zoom `125%`/`150%`) | **Chromium `36/36 PASS`** (`0 pageerror`, `0 console.error`) và **Microsoft Edge `36/36 PASS`** (`0 pageerror`, `0 console.error`); kiểm trực quan ảnh `01`..`12` sạch không vỡ layout |

## 3. Hiện trạng dữ liệu nền & Cổng quyết định chưa mở (Wave 2 / Wave 3)

- **Giờ làm việc xác nhận hiện hành (`tp_tanphat_dev`):** DB hiện giữ `tp_hr_attendance.reference_hours = '08:30-17:00'`, `0` rule xác nhận trong `tp.hr.attendance.rule`, `resource.calendar` id=1 đang mang các khoảng mẫu `0-0`. Vì vậy `elapsed_company_working_hours` tính theo khung `'08:30-17:00'` đã xác nhận từ `resolve_company_working_schedule`.
- **Cổng Q1..Q7 & phạm vi Wave 2/3 còn giữ theo safe default:**
  - `Q1 (DEC-013)`: TPONE chưa thay thế BASE ngay.
  - `Q2 (DEC-066)`: Người gửi chưa được tự chọn người duyệt (chỉ mở khi Admin duyệt đề xuất `§5.3-c`).
  - `Q3`: Chuyển tiếp mở mọi đồng nghiệp nội bộ active cùng công ty (trừ người gửi & người chuyển tiếp).
  - `Q4` & `Q5`: Chờ Wave 2/3 (`Nhân bản đề nghị`, `Thu hồi về nháp`, `Mở lại sau từ chối`, `Phản hồi không bắt buộc chuyển lại`, `Hạn tự động nhắc/hành động theo ngày lễ`).
  - `Q6`: 3 mẫu thanh toán theo đơn vị để `active=False` chờ Admin gán bước duyệt cụ thể.
  - `Q7`: `FIN_EXPENSE_ADVANCE` giữ nguyên 2 cấp (`Trưởng phòng -> Admin`).

## 4. Triển khai PC Server & Kiểm chứng `https://tpone.tadic.vn` (`CHG-20261201-011`)

- **Commit nguồn đã phát hành:** `60b512650acf96d8544a7dccabd186eff2e0e2f1` (`33/33` tệp khớp SHA256 trên `server-pc`).
- **Sao lưu trước nâng cấp (`server-pc`):** `C:\TANPHAT-backups\req-base-parity\20261201T162112` — `tp_tanphat_dev.dump` (`10.515.808` bytes, SHA256 `646013290624b661a3eae27c71b1b2075501e9ef9444790dd14b7e49882e8de5`, `17.915` dòng TOC qua `pg_restore --list`) + `source-pre.tar.gz`.
- **Nâng cấp & vận hành container:** `-u tp_request` `rc=0` / `error_lines=0` (`20.0.2.1.0 → 20.0.2.3.0`, chạy cả migration `20.0.2.2.0` cập nhật `10` loại / backfill `completed_at` `3` hồ sơ và `20.0.2.3.0`); chỉ khởi động lại `tp-odoo` (`tp-postgres` & `tp-tunnel` giữ nguyên `Up 3 days`), `/web/health` `200`, `SERVER_PREWARM_OK`, `0` lỗi log sau khởi động (`09:23Z+`).
- **Bảo toàn dữ liệu `tp_tanphat_dev` (`PRE_SNAP` → `POST_SNAP`):** `employees=39`, `users_active=12`, `requests=8`, `request_steps=6`, `request_history=23`, `grants_active=5`, `att_days=1209`, `equipment=55`, `types_total=10 → 19`, `types_active=10` (toàn bộ 9 mẫu mới giữ `active=False`), `tp_request_mod="20.0.2.3.0:installed"`.
- **Kiểm ORM chỉ đọc (`cr.rollback()`) trong `tp-odoo`:**
  - `admin` (`Admin gốc`): `tp_admin_data` trả `19` loại (`ADMIN_*`, `PROJ_TASK_ASSIGN`, `FIN_TADIC_PAYMENT`, `FIN_TANPHAT_PAYMENT`, `FIN_TACICO_PAYMENT` tắt); `approval_policies=['any_one', 'all_required']`; `follower_edit_policies=['requester_and_approvers', 'approvers_only', 'locked']`.
  - `hungnt` (`Admin ủy quyền`): `monitor` bị chặn (`AccessError`), bảo toàn `DEC-054`/`DEC-066`.
  - `anhctt` (`Nhân viên`): `tp_create_bootstrap` chỉ có `10` loại `active=True` (không lộ `ADMIN_*`/`FIN_*_PAYMENT`), `tp_admin_data` bị chặn (`AccessError`), `IT_SUPPORT` chặn mật khẩu thô tại `field_errors` (`ok=False`).
- **Kiểm công khai `https://tpone.tadic.vn`:**
  - `/web/health` → `200 {"status": "pass"}`
  - `/app/de-nghi/{tong-quan,cua-toi,can-duyet,theo-doi,quan-tri}` (ẩn danh) → `303 -> /dang-nhap`
  - `/web/assets/f84dc03/web.assets_web.min.js` (`9.874.388` B) & `/web/assets/d516d53/web.assets_web.min.css` (`1.929.068` B) → `200`, đủ marker Wave 1 (`openForwardDialog`, `showProgressModal`, `approver_progress`, `approver_comments`, `approver_chain`, `TpRequestCustomFields`, `.tp_req_prog_step`, `.tp_req_opinion_item`, `.tp_req_chain_pill`, `.tp_req_fwd_modes`, `.tp_req_auto_followers`, `z-index 1045`).
  - **Chưa kiểm tự động trên `https://tpone.tadic.vn`:** chưa đăng nhập phiên trình duyệt có ghi dữ liệu thật trên public (theo quy tắc không tạo giao dịch giả trên `main/server`); toàn bộ tương tác UI/responsive đã kiểm đủ qua Playwright Chromium (`36/36`) & Edge (`36/36`) trên bản tương đương trước khi đóng gói.
