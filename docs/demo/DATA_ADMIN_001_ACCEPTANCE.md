# DATA-ADMIN-001 — Kết quả kiểm thử nghiệm thu kỹ thuật

- **Môi trường:** server-pc, DB cô lập `tp_da001_test` trên `tp-dev-postgres` = bản sao
  `tp_tanphat_review` (DEV/REVIEW, đã neutralize), source `C:\Projects\TANPHAT-ONE` mount read-only
  + addon `tp_data_admin`. Không chạm DB DEV đang chạy hay Production. Mọi fixture là "Synthetic"
  trong giao dịch test và bị rollback.
- **Lệnh:** `odoo-bin -d tp_da001_test -i tp_data_admin --test-tags /tp_data_admin --stop-after-init`
  (script `C:\TANPHAT-backups\data-admin-001\run_tests.ps1`).
- **Kết quả cuối:** `16 post-tests in 23.22s` — **0 failed, 0 error(s) of 16 tests**
  (log `test-20261208T185931.log`). Lần chạy trước lộ và đã sửa: đọc công ty/ngày sau khi bản ghi bị
  xóa (purge, xóa công ngày), sai cấu trúc chi tiết bản chiếu đơn khi đưa vào thùng rác, tệp minh
  chứng dạng field (`res_field`) bị bỏ sót, xóa đơn có quyết định duyệt vi phạm FK (xóa quyết
  định/bước trước), fixture thiếu quản lý trực tiếp, Binary Odoo 20.
- **Hồi quy cùng DB (cài `tp_data_admin` + `-u tp_hr_attendance,tp_request`, tag `/tp_data_admin,/tp_hr_attendance,/tp_request`):**
  `229 post-tests` — `tp_data_admin` 18 · `tp_hr_attendance` 183 · `tp_request` 108; **4 failed, 6 errors, đều
  không do addon này** (log `test-20261208T191020.log`):
  - 4 Playwright HTTP (`test_admin_delete`, `approved_notes_excel`, `leave_late`, `request_hub`): không tạo được thư
    mục ảnh do source mount read-only.
  - 2 xuất xlsx HTTP (`test_request_v22.test_05`, `test_tp_request.test_http_attachment_privacy…`): HTTP test bị
    `dbfilter=^tp_tanphat_review$` của `odoo.conf` DEV chuyển sang DB khác (`cannot call Registry.new during testing`).
  - `test_overview_rollover.test_01` (`source.health off`, ENTI không kết nối trong môi trường test) và
    `test_upload.test_own_view_and_export_rights` (tên file có tiền tố `DEV-REVIEW_` do `TP_ENV_MODE=dev_review`).
  - `test_admin_delete.test_05` (thiếu Quản lý trực tiếp DEC-081) và `test_08` (ngày 06/12 không có dữ liệu): chạy
    baseline **không cài** `tp_data_admin` cũng lỗi y hệt (`test-20261208T193305.log`, 2 errors / 8 tests) → lỗi có sẵn.
- **Hạn chế đã biết:** cài mới hoàn toàn từ DB rỗng lỗi trước khi tới addon này
  (`tp_hr_workspace/views/workspace.xml:63` tham chiếu `action_hierarchy` trước khi định nghĩa) — lỗi
  có sẵn, ngoài phạm vi; vì vậy dùng bản sao DEV.

| # | Kịch bản bắt buộc | Test | Kết quả |
|---|---|---|---|
| 1 | Admin tối cao: ghi chú, thùng rác, khôi phục, xóa vĩnh viễn nhiều loại dữ liệu | `test_01_supreme_full_cycle` | PASS |
| 2 | Admin hệ thống được cấp có cùng quyền, nhật ký ghi đúng cấp | `test_02_system_admin_same_rights` | PASS |
| 3 | Admin cấp "admin" không nhận quyền mới, guard cũ giữ nguyên, action chỉ gắn nhóm admin hệ thống | `test_03_business_admin_keeps_old_rights` | PASS |
| 4 | Nhân viên gọi RPC/ context giả bị chặn | `test_04_employee_rpc_blocked` | PASS |
| 5 | Tài khoản, nhóm, ủy quyền, ACL, API key, cấu hình, nhật ký quản trị không qua được luồng | `test_05_account_protection_untouched` | PASS |
| 6 | Thùng rác → biến khỏi danh sách → khôi phục nguyên vẹn; không vào thùng 2 lần | `test_06_trash_then_restore` | PASS |
| 7 | Xóa vĩnh viễn đúng phạm vi, bắt gõ xác nhận + lý do, không còn khôi phục; bảng tổng hợp bị chặn | `test_07_purge_exact_scope_and_strong_confirm` | PASS |
| 8 | Danh mục đang dùng phải chuyển liên kết; tệp dùng chung không mất; lô nhập còn phiên không xóa vật lý | `test_08_links_shared_files_and_catalog` | PASS |
| 9 | Xóa lịch sử công (ẩn + xóa vĩnh viễn) không làm công quay về số cũ; ENTI không ghi đè | `test_09_history_delete_keeps_effective_attendance` | PASS |
| 10 | Ngày công đã xóa không được ENTI tạo lại; xóa phiếu xóa công vẫn giữ; Hoàn tác công đi theo carrier | `test_10_enti_never_restores_deleted_day` | PASS |
| 11 | Bản chiếu `tp.request` đi cùng phiếu công 1-1; đơn đã duyệt bị chặn | `test_11_request_bridge_intact` | PASS |
| 12 | Thu hồi quyền khi popup đang mở → xác nhận bị từ chối, dữ liệu nguyên | `test_12_revoked_while_dialog_open` | PASS |
| 13 | Hai admin đồng thời: người sau nhận lỗi xung đột; chỉ mục duy nhất chống trùng | `test_13_two_admins_concurrently` | PASS |
| 14 | Lô nhiều dòng + thử lại cùng mã: không trùng, > 200 bị chặn, lô lẫn công ty bị từ chối cả lô | `test_14_bulk_retry_no_duplicates_no_scope_escape` | PASS |
| 15 | Công ty khác bị chặn kể cả khi người dùng có công ty đó nhưng không được ủy quyền ở đó | `test_15_other_company_blocked` | PASS |
| 16 | View native dựng được, menu chỉ hiện cho admin hệ thống, lỗi nêu đúng bản ghi, popup giữ nội dung | `test_16_views_and_error_messages` | PASS |
