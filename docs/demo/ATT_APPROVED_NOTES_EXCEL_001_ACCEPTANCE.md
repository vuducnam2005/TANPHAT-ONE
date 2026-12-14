# Biên bản nghiệm thu — ATT-APPROVED-NOTES-EXCEL-001 (DEC-083 / CHG-20261207-006)

- **Ngày thực hiện:** 07/12/2026
- **Phạm vi:** Hiển thị **Ghi chú đơn chấm công đã duyệt** thống nhất từ một nguồn backend duy nhất lên các màn hình chấm công Web (`Bảng chấm công` Ngày/Tuần/Tháng/Khoảng ngày, `Công của tôi`, `Chi tiết nhân viên`, `Tổng quan chấm công`, `Hộp nhóm`) và tệp Excel xuất ra (`tp_export_sheet`, `tp_export_mine`).
- **Phiên bản module:** `tp_hr_attendance 20.0.4.0.18`, `tp_request 20.0.2.7.1`
- **Commit code trên nhánh `dev`:** `69cf6772`
- **Môi trường triển khai:** **DEV/REVIEW** (`tp-dev-odoo`, `127.0.0.1:8079`, DB `tp_tanphat_review`). **PRODUCTION (`https://tpdholding.vn`, `d7b5817a`) giữ nguyên chưa phát hành** (chờ lệnh `"deploy tpd"` theo `DEC-077`).

## 1. Đối chiếu đủ 10 tiêu chí nghiệm thu (§7)

| # | Kịch bản kiểm thử | Kết quả | Bằng chứng kiểm chứng |
|---|---|---|---|
| 1 | Nghỉ phép cả ngày, nghỉ buổi sáng, nghỉ buổi chiều, nghỉ nhiều ngày vắt qua Chủ nhật / ngày không làm việc | **ĐẠT** | `TestAttendanceApprovedNotesExcel.test_01_leave_full_half_and_multiday_working_days_only`: đúng nguyên văn `Nghỉ phép đã duyệt — cả ngày` / `buổi sáng` / `buổi chiều`; giữ nguyên giờ chấm thực tế buổi còn lại; không tạo giờ giả; ngày Chủ nhật trong khoảng nghỉ nhiều ngày có `day_note == ''`, `request_notes == []`. |
| 2 | Đơn xin đi muộn đã duyệt (chưa chấm công, muộn trong hạn mức, muộn vượt hạn mức) | **ĐẠT** | `test_02_late_arrival_unpunched_within_and_exceeded_without_fake_punches`: giữ nguyên `in == ''` khi chưa chấm (`chưa chấm vào`), giữ nguyên `08:50` / `09:15`, hiển thị chính xác `Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút (thực tế 45 phút, vượt 15 phút)`. |
| 3 | Đơn Nháp / Chờ duyệt / Trả lại / Từ chối / Đã thu hồi không hiển thị là đã duyệt | **ĐẠT** | `test_03_non_approved_states_never_show_as_approved`: `day_note == ''`, `request_notes == []`, không xuất hiện `đã duyệt` trên cả Web lẫn tệp `.xlsx`. |
| 4 | Vô hiệu lực / thay thế quyết định chỉ gỡ đúng ghi chú của quyết định đó; giữ ghi chú khác, lịch sử & kỳ khóa | **ĐẠT** | `test_04_invalidation_replacement_enti_resync_manual_note_and_formula_safety`: vô hiệu lực đơn đi muộn ngày thứ Ba chỉ gỡ ghi chú đi muộn, bảo toàn `manual_note` cùng ngày và ghi chú nghỉ phép ngày thứ Năm; duyệt đơn thay thế gắn `request_id`/`version` mới; bảo toàn lịch sử `invalidate` và chặn vô hiệu lực không lý do trong kỳ đã chốt. |
| 5 | Tải lại / đồng bộ ENTI lặp lại không làm mất và không lặp ghi chú | **ĐẠT** | `test_04`: đồng bộ ENTI lặp nhiều lần giữ nguyên `count == 1` cho cả ghi chú đơn đã duyệt lẫn `manual_note`. |
| 6 | Bảo toàn ghi chú thủ công, khử trùng lặp và chống formula injection trong Excel | **ĐẠT** | `test_04` & `test_07_pure_compose_day_note_deduplication`: giữ nguyên `manual_note`, khử trùng văn bản trùng khớp; kiểm `xlsx_safe('=SUM(A1:A2)')` & `xlsx_safe('  +CMD|...')` và mở file `.xlsx` thật xác nhận `cell.data_type == 's'`, bắt đầu bằng `'=`. |
| 7 | Đồng nhất giữa Web (`tp_sheet` Ngày/Tuần/Tháng, `tp_person`, `tp_mine`, `tp_overview_group`) và Excel (`tp_export_sheet`, `tp_export_mine`) | **ĐẠT** | `test_05_web_excel_parity_real_xlsx_formatting_and_period_boundary`: khớp từng ký tự giữa `tp_sheet()['rows'][i]['note']` và ô cột `Ghi chú` trong file `.xlsx` cho cả chế độ Ngày, Tuần, Tháng và Công của tôi. |
| 8 | Mở tệp `.xlsx` thật bằng `openpyxl`: 1 cột `Ghi chú` duy nhất, `wrap_text=True`, độ rộng & chiều cao dòng đủ, tiền tố `dd/mm:` theo thứ tự thời gian | **ĐẠT** | `test_05` & `TestAttendanceApprovedNotesHttp.test_01`: mở cả tệp sinh qua RPC lẫn tệp tải thật từ nút **Xuất Excel** trên Chromium; đúng 1 cột `Ghi chú`, `wrap_text=True`, `width >= 38`, `row_height > 16.0` khi nhiều dòng, đúng thứ tự `06/11 < 09/11 < 11/11 < 17/11`. |
| 9 | Ranh giới kỳ xuất Excel: đơn ngoài `[start, end]` không lọt vào file xuất | **ĐẠT** | `test_05`: đơn ngày `06/11` (trước tuần) và `17/11` (sau tuần) không xuất hiện trong tệp Excel tuần `09–15/11`, nhưng xuất hiện đầy đủ theo đúng thứ tự trong tệp Excel tháng `11/2026`. |
| 10 | Quyền riêng tư & phân quyền xuất dữ liệu | **ĐẠT** | `test_06_privacy_zero_leakage_and_export_acl`: chuỗi bí mật trong `title`, `description`, `leave_handover_note` và tên tệp đính kèm không lọt vào bất kỳ JSON bảng công chung (`tp_sheet`/`tp_person`/`tp_overview`) hay tệp `.xlsx`; nhân viên thường gọi `tp_export_sheet()` bị chặn `AccessError`. |

## 2. Kết quả kiểm thử tự động & trình duyệt

- **Kiểm tra tĩnh:** `py_compile`, `ruff check`, `node --check`, XML parse, `git diff --check` → **0 lỗi**.
- **Bộ kiểm thử Odoo + `openpyxl` + Playwright Chromium trên `tp_tanphat_test` (`--http-port=18079 --db-filter=^tp_tanphat_test$`):**
  - Tag chạy: `tp_att_notes_excel,tp_att_leave_late,tp_att_req_hub,/tp_hr_attendance:TestEntiSyncFake,/tp_hr_attendance:TestExportTemplate`
  - Kết quả: **`0 failed, 0 error(s) of 29 tests`** (`tp_hr_attendance: 19 tests`, `tp_request: 20 tests` gồm `TestAttendanceApprovedNotesHttp`).
  - **Bằng chứng trình duyệt thực tế (`scripts/tests/test_attendance_notes_ui_e2e.cjs`, 0 `pageerror`, 0 `console.error`, 0px tràn ngang):**
    - Desktop `1440×900`: `01-desktop-mine-notes.png` (`Công của tôi`), `02-desktop-board-day-notes.png` (`Bảng chấm công` Ngày), `03-desktop-board-week-notes.png` (`Bảng chấm công` Tuần), `04-desktop-person-dialog-notes.png` (`Giờ theo ngày` PersonDialog), cộng thêm kiểm tra chế độ Tháng và tải thật tệp `exported-board-week.xlsx` mở kiểm chứng bằng `openpyxl`.
    - Mobile `390×844`: `05-mobile-mine-notes.png` (`Công của tôi` thẻ mobile), `06-mobile-board-notes.png` (`Bảng chấm công` thẻ nhân viên).

## 3. Bằng chứng triển khai DEV/REVIEW

- `scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_hr_attendance,tp_request` hoàn tất sạch trên `server-pc`:
  - `DEV_HTTP=200 ENV=dev-review REL=69cf6772`
  - `MODS=tp_hr_attendance:20.0.4.0.18:installed,tp_request:20.0.2.7.1:installed`
  - `NEUTRALIZED=True`, `HAS_MANUAL_NOTE_FIELD=True`, `WEB_HAS_NOTE_KEY=True`, `CELL_HAS_DAY_NOTE=True`, `EXCEL_SHEET=Report` (`DEV-REVIEW_Bang_cong_07-12-2026_den_13-12-2026.xlsx`)
  - `DEV_LOG_ERRS=0`
- **Production (`127.0.0.1:8069` / `https://tpdholding.vn`):** `PROD_HTTP=200 ENV=production REL=d7b5817a` (nguyên vẹn 100%).
- **Laptop `9router` (`http://localhost:20128/`):** `HTTP 307` (nguyên vẹn 100%).
