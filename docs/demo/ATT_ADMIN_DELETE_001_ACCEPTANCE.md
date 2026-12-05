# Nghiệm thu ATT-ADMIN-DELETE-001 — Admin hệ thống sửa và xóa công theo ngày (`DEC-078`)

- **Ngày thực hiện:** 05/12/2026
- **Quyết định:** [DEC-078](../DECISIONS.md) (kế thừa [DEC-068 / DEC-076 / DEC-077](../DECISIONS.md))
- **Phiên bản module:** `tp_hr_attendance 20.0.4.0.15` (+ guard 3 dòng tại `tp_request/models/attendance_bridge.py`)
- **Commit code:** `43f3bcd277573f20b65bfe8feb4c2fde5b470eb0` (nhánh `dev` & `main`)
- **Release Tag Production:** `rel-20261205-001` (`tanphat-one-prod:rel-20261205-001`)

---

## 1. Phạm vi chức năng & kiến trúc đã triển khai

### Backend (`tp_hr_attendance` + `tp_request`)
- Mở rộng `tp.hr.attendance.correction` với các trường `operation_kind` (`adjust` / `clear_day`), `before_snapshot` (`Json`), `after_snapshot` (`Json`), `source_ref` (`Char`); gỡ `required=True` khỏi `requested_in` ở cấp ORM nhưng bắt buộc đầy đủ ở validation `adjust` và chặn tuyệt đối việc truyền hai giờ rỗng vào `tp_admin_edit_day`.
- Bổ sung RPC tường minh `tp_admin_delete_day(employee_id, work_date, reason, operation_token=False, expected_digest=False)` và cải tiến `tp_admin_edit_info` / `tp_admin_edit_day`:
  - Kiểm quyền sống `require_original_admin()` dưới khóa `_tp_admin_lock()` (chỉ **Admin hệ thống tối cao** và **Admin hệ thống** được phân quyền; giữ nguyên ranh giới `company_id`).
  - Khóa đồng bộ giao dịch bằng `pg_advisory_xact_lock(ADVISORY_KEY, company.id)` dùng chung với `enti_day._tp_project_to_canonical()` và `action_approve()`.
  - Kiểm tra lạc quan `expected_digest`, idempotency `operation_token` băm theo payload, chặn khi có phiếu `submitted` chờ duyệt và chặn `action_approve()` ghi đè quyết định Admin mới hơn `submitted_at`.
  - Vô hiệu hóa phiên (`active=False, superseded_by_id`), đóng lỗi mở (`issue_open=False`), đánh dấu `tp.hr.attendance.enti.day` sang `superseded_correction`, gỡ `tp.hr.attendance.day`, giữ nguyên dữ liệu gốc & log bất biến (`correction_admin_edit`, `correction_admin_delete`, `period_amend`).
- Chống khôi phục đồng bộ & đồng nhất toàn hệ thống:
  - `enti_day._tp_project_to_canonical()`: kiểm `operation_kind == 'clear_day'` trước nhánh open in-only correction → không khôi phục, không ghép giờ ra.
  - `attendance_day._tp_open_corrections()` / `_tp_cleared_corrections()` / `_tp_refresh()` / `_tp_recompute()`: loại trừ `clear_day` khỏi open correction, gỡ `day` khi tombstone mới nhất là `clear_day`.
  - `attendance_overview._tp_presence()`: nhánh `elif cleared_corr:` ưu tiên chặn trước raw `events`, `enti`, `day`; trạng thái sau xóa tính đúng theo `no_punch_state()` (Thứ 7 nghỉ lịch → `rest`, Thứ 7 có lịch hết ca → `absent`, hôm nay chưa hết ca → `no_punch`, nghỉ phép thật → `leave`). Đồng nhất 100% trên Tổng quan, Bảng công, Chi tiết nhân viên, Hộp nhóm, 10 lượt gần nhất, Công của tôi, Thẻ trang chủ và Xuất Excel (`attendance_export.py`).
  - `attendance_import.py` & `attendance_compare.py`: chặn tệp Excel / đối chiếu A-B khôi phục ngày đã xóa công.
  - `tp_request/models/attendance_bridge.py`: bỏ qua đồng bộ `clear_day` sang `tp.request` để không tạo phiếu `00:00–00:00` giả.

### Giao diện native Odoo / OWL (`tp_hr_attendance`)
- Bổ sung hộp thoại xác nhận `AdminDeleteDayDialog` (`admin_edit.js` / `admin_edit.xml`): hiển thị nhân viên + mã NV, thứ/ngày VN, giờ vào/ra hiện có (đủ giây), nguồn, cảnh báo phạm vi 1 nhân viên · 1 ngày, checkbox xác nhận kỳ đã chốt khi `locked`, ô bắt buộc **Lý do xóa** dùng `InlineErrors` (`FORM-VALIDATION-001`), nút **Hủy** và nút đỏ **Xóa công ngày này** có trạng thái `busy` chống bấm đúp.
- Bổ sung nút **Xóa công ngày này** / **Xóa** (chỉ hiển thị khi `can_admin_edit && can_delete`) tại `AdminEditDayDialog`, `PersonDialog`, `AttendanceDashboard` (bảng chi tiết + bấm 10 lượt gần nhất), `GroupDialog`, `MyAttendance` (công của chính mình), và cụm chọn nhanh Nhân viên + Ngày tại **Quản trị chấm công** (`sources.xml`), kèm mục thu gọn **Lịch sử sửa / xóa ngày này**.
- Cập nhật `views/correction_views.xml` hiển thị `operation_kind`, `source_ref`, ẩn cột giờ khi là `clear_day` và thêm bộ lọc tìm kiếm.

---

## 2. Kết quả kiểm thử (100% fixture giả lập trên `tp_tanphat_test`)

| Hạng mục kiểm thử | Lệnh / phạm vi | Kết quả |
|---|---|---|
| Static lint & syntax | `py_compile`, `ruff check`, `node --check` (8 JS), XML `ElementTree.parse` (8 XML) | **PASS** (0 lỗi) |
| Odoo Backend + RBAC + 18 kịch bản (`test_admin_delete.py`) | `tp_hr_attendance`: 8 test cases (Supreme/System Admin, tự sửa/xóa, đa phòng ban, chặn Admin thường/HR/Trưởng phòng/Officer/Nhân viên/group_system-only, thu quyền ngay khi popup đang mở, multi-company, validation lý do/tương lai/hai giờ rỗng, xóa ENTI đủ/thiếu/Admin sửa/API events, chống khôi phục ENTI/Excel/refresh, nhập lại không trùng phiên, idempotency/stale digest/phiếu chờ duyệt, kỳ chốt + audit log, Thứ 7 nghỉ lịch vs làm việc, múi giờ `Asia/Ho_Chi_Minh`, xuất Excel & `tp_request` bridge) | **PASS** (8/8) |
| Playwright Browser E2E Desktop `1440×900` & Mobile `390×844` | `TestAttendanceAdminDeleteHttp` + `scripts/tests/test_attendance_admin_delete.cjs`: sửa công, mở xóa → bấm Hủy, bỏ trống lý do → lỗi inline, xác nhận xóa → Bảng công & Tổng quan cập nhật ngay không cần F5, Mobile `390×844` không tràn ngang (`overflow <= 2px`), Admin thường thấy `0` nút sửa/xóa, `0` lỗi console/page | **PASS** (1/1, 7 ảnh chụp tại `.local/att-admin-delete-001/browser/`) |
| Toàn bộ bộ hồi quy liên quan | `odoo-bin -d tp_tanphat_test --db-filter=^tp_tanphat_test$ --test-tags=/tp_hr_attendance,/tp_admin_delegation,/tp_request` | **PASS — 242 / 242 tests (`0 failed, 0 error(s)`)** (`tp_hr_attendance` 178, `tp_admin_delegation` 80, `tp_request` 74, `web` 6) |

---

## 3. Bằng chứng triển khai DEV/REVIEW và PRODUCTION

### A. DEV/REVIEW (`tp-dev-odoo` — `127.0.0.1:8079`, DB `tp_tanphat_review`)
- Lệnh triển khai: `scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_hr_attendance,tp_request`
- Kết quả origin: `http://127.0.0.1:8079/web/health` → `200`, `X-TP-Env: dev-review`, `X-TP-Release: 43f3bcd2`; `/web/login` → `200`; `tp_hr_attendance = 20.0.4.0.15 installed`; log lỗi: `NONE`.
- Kiểm thử giao dịch thực trên `tp_tanphat_review` (`cr.rollback()`, không làm bẩn dữ liệu): chặn non-System-Admin (`AccessError`), xóa ngày công ENTI → `superseded_correction`, `enti._tp_project_to_canonical() == False`, `tp_sheet` & `tp_overview` cập nhật đồng bộ (`working=0, done=0, recent=0`), nhập lại công `08:15–17:00` thành công, sau đó `rollback()`.

### B. PRODUCTION (`https://tpdholding.vn` → `tp-prod-odoo` `127.0.0.1:8069`, DB `tp_tanphat_dev`)
- Sao lưu tự động trước phát hành: `C:\TANPHAT-backups\prod-env\20261205T225551\`
  - `tp_tanphat_dev.dump`: `10.502.685` bytes (`17.767` dòng TOC, SHA256 `0EFA129904151FD5B6D7C0FDB3252984EC9787DAC5AF55E276819B1E8F0C6582`)
  - `filestore.tar.gz`: SHA256 `04185076402BCF46E21B9C0FB92DE4BEA464BFEBBB3942EC4696742151BF6A56`
- Image bất biến: `tanphat-one-prod:rel-20261205-001` (`028205b005ab`, `chmod a-w`), nâng cấp `-u tp_hr_attendance,tp_request` thành công, container `healthy`.
- Kiểm tra công khai & chỉ đọc (không xóa/sửa dữ liệu thật của bất kỳ nhân viên nào):
  - `https://tpdholding.vn/web/health` → `200`, `X-TP-Env: production`, `X-TP-Release: 43f3bcd2`
  - `https://tpdholding.vn/web/login` → `200`, `X-TP-Env: production`, `X-TP-Release: 43f3bcd2`
  - ORM chỉ đọc: `tp_hr_attendance = 20.0.4.0.15 installed`, đủ 4 cột mới + `tp_admin_delete_day` + `tp_admin_edit_info` OK, `enti_cron_active = True`, log lỗi: `NONE`.

### C. Trạng thái route Cloudflare Tunnel (`tpone.tadic.vn`) — ghi nhận trung thực
- Kiểm tra thực tế `http://127.0.0.1:20241/config` trên `server-pc` cho thấy Cloudflare Zero Trust remote tunnel `tpone` (`c681f2f0-62f2-4928-8632-433afe74dbab`) vẫn đang cấu hình `tpone.tadic.vn -> http://localhost:8069` (trỏ vào Production thay vì `http://127.0.0.1:8079`).
- Do đó tại thời điểm bàn giao:
  - `https://tpdholding.vn` đã chạy bản phát hành mới **`rel-20261205-001`** (`X-TP-Env=production`, `X-TP-Release=43f3bcd2`).
  - Cụm DEV/REVIEW (`127.0.0.1:8079`, `tp_tanphat_review`) cũng đã chạy bản mới **`43f3bcd2`** (`X-TP-Env=dev-review`, `X-TP-Release=43f3bcd2`), **nhưng** truy cập công khai `https://tpone.tadic.vn` hiện vẫn đang đi qua tunnel về `8069` (`X-TP-Env=production`) cho tới khi người dùng tự đăng nhập Cloudflare Zero Trust đổi Public Hostname `tpone.tadic.vn` sang `http://127.0.0.1:8079`.
- Tiến trình `9router` (`http://localhost:20128/` → `307`) và cụm `retail_ai_*` giữ nguyên hoạt động bình thường.
