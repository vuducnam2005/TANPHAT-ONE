# Biên bản nghiệm thu — ATT-ADMIN-SHEET-EDIT-001 (Chỉnh sửa đầy đủ & xóa ghi chú Bảng chấm công cho Admin tối cao / Admin hệ thống)

- **Mã hạng mục:** `ATT-ADMIN-SHEET-EDIT-001` (`CHG-20261214-012`)
- **Ngày hoàn tất:** `14/12/2026`
- **Phân hệ cập nhật:** `tp_hr_attendance` (`20.0.5.2.4` → `20.0.5.3.0`)
- **Môi trường kiểm thử trước phát hành:** `DEV/REVIEW` (`https://tpone.tadic.vn`, DB `tp_tanphat_review`, commit `bf879ae3`)

## 1. Phạm vi chức năng đã triển khai

1. **Phân quyền nghiêm ngặt (Backend + UI, theo `DEC-076`):**
   - Chỉ **Admin tối cao** (`tp_admin_delegation.group_supreme_admin` / `group_original_admin`) và **Admin hệ thống** (`tp_admin_delegation.group_original_admin`) có quyền sửa hoặc xóa bất kỳ ô/ghi chú nào trên **Bảng chấm công**.
   - Kiểm tra ở mọi điểm RPC backend bằng `require_original_admin`; Admin nghiệp vụ (`admin_level='admin'`), quản trị HR, trưởng phòng và nhân viên thường đều bị chặn (`AccessError` khi gọi RPC trực tiếp, và UI ẩn hoàn toàn nút sửa/xóa).
2. **Xóa ghi chú 1 chạm & chỉnh sửa toàn bộ các cột trong bảng:**
   - Thêm model `tp.hr.attendance.sheet.override` (bảng tiếng Việt `tp_dieu_chinh_bang_cong` chuẩn `DB-VN-RENAME-001`, khóa duy nhất `(company_id, employee_id, date_from, date_to)`, khóa đồng thời `pg_advisory_xact_lock`, nhật ký kiểm toán nội bộ `audit_log` chỉ nhóm hệ thống đọc, chặn ghi ORM trực tiếp).
   - Hỗ trợ sửa, xóa trống (`cleared`) hoặc khôi phục tự động (`auto`) cho toàn bộ 9 trường hiển thị hàng: **Mã nhân viên**, **Tên nhân viên**, **ID máy chấm công**, **Chức vụ**, **Đi muộn (Lần)**, **Đi muộn (Phút)**, **Vắng mặt (Vắng)**, **Số ngày công (Excel)** và **Ghi chú**.
   - Nút **× (Xóa ghi chú)** 1 chạm ngay trong cột Ghi chú trên Desktop và nút **Sửa dòng / Xóa ghi chú** trên thẻ Mobile; đồng bộ suppression ghi chú ngày (`note_suppressed` trên `tp_cham_cong_ngay`, `suppress_note` trên `tp_dieu_chinh_cham_cong`) để dòng `"Đã điều chỉnh công: DD/MM"` hoặc `"Đã xóa công: ..."` được xóa sạch bền vững khi chuyển kỳ Tuần/Tháng/Ngày và khôi phục lại sạch khi bấm **Khôi phục tự động**.
   - Nâng cấp hộp thoại **Sửa chấm công ngày** (`AdminEditDayDialog`): thêm **Đi muộn ngày (phút)** (`late_override_set` / `late_override_minutes`), **Ghi chú ngày** (`manual_note`), nút **Xóa ghi chú ngày** và tùy chọn **Không hiển thị dòng "Đã điều chỉnh công" ở cột Ghi chú**.
   - Thêm nút **× (Xóa ghi chú ngày)** trong hộp thoại chi tiết giờ theo ngày (`PersonDetail`).
   - Đồng bộ 100% giữa bảng Web (`tp_sheet`), chi tiết nhân viên (`tp_person`) và xuất Excel (`tp_export_sheet`) bằng nạp theo lô (không N+1 query); **không** ghi đè hồ sơ nhân sự gốc (`hr.employee`) và không để lộ lý do sửa nội bộ của Admin ra cột ghi chú công khai.

## 2. Kết quả kiểm thử trên DEV/REVIEW (`tp_tanphat_review`)

### 2.1. Kiểm thử tự động backend (Odoo test runner)

- Lệnh: `odoo-bin -c /etc/odoo/odoo.conf -d tp_tanphat_review --test-enable --test-tags /tp_hr_attendance:TestAttendanceAdminSheetEdit,/tp_hr_attendance:TestAttendanceAdminDelete,/tp_hr_attendance:TestAttendanceAccess --stop-after-init --no-http --max-cron-threads=0`
- Kết quả: **`18/18 PASS, 0 failed, 0 error(s)`** (`TestAttendanceAccess` 6/6, `TestAttendanceAdminDelete` 8/8, `TestAttendanceAdminSheetEdit` 4/4):
  - Xác nhận Supreme Admin và System Admin được phép đọc/sửa/xóa ghi chú và sửa full 9 trường; Delegated Admin (`group_full_admin`), HR Manager và nhân viên thường đều bị từ chối `AccessError` ở mọi RPC và direct ORM write.
  - Xác nhận xóa ghi chú 1 chạm xóa sạch `"Đã điều chỉnh công: ..."` và `"Không có dữ liệu trong kỳ"` trên cả `tp_sheet` lẫn file Excel `tp_export_sheet`, giữ bền khi đổi kỳ, và khôi phục sạch bằng `tp_admin_reset_sheet_row`.
  - Xác nhận sửa `Mã NV`, `Tên NV`, `ID máy`, `Chức vụ`, `Đi muộn`, `Vắng mặt`, `Số ngày`, `Ghi chú` phản ánh chính xác trên Web + Excel mà `hr.employee` gốc không thay đổi.
  - Xác nhận sửa phút đi muộn ngày + ghi chú ngày + cờ ẩn dòng điều chỉnh hoạt động đúng trên `tp_admin_edit_day` và `tp_admin_clear_day_note`.

### 2.2. Kiểm thử giao diện & phân quyền Playwright E2E trên DEV (`bf879ae3`)

- Đã phát hiện và sửa sớm lỗi `TypeError: useRef is not a function` (OWL 3 trong Odoo 20 bỏ `useRef`) trong `AdminEditSheetRowDialog`, đồng thời cập nhật xóa ghi chú lạc quan tức thời trên `AttendanceBoard`.
- Chạy lại toàn bộ kịch bản 7 màn hình (`1366×820` và `390×844`):
  - **Lỗi console / JS / pageerror:** `0` (`errors: []`).
  - **Tràn ngang:** `0 px` ở cả `1366px` và `390px`.
  - **Admin hệ thống:** thấy đủ `351` ô sửa được, `39` nút sửa dòng `✎`, `39` nút xóa ghi chú `×`; bấm `×` xóa ngay `"Không có dữ liệu trong kỳ"` về trống (`—`); bấm ô Ghi chú mở hộp thoại sửa full dòng (auto-focus đúng ô vừa bấm, đủ 9 trường + nút khôi phục tất cả); lưu `Đi muộn 3 lần / 45 phút`, `Vắng 1`, ghi chú mới cập nhật ngay trên bảng; bấm `Khôi phục tất cả về tự động` trả lại nguyên trạng; mở hộp thoại sửa ngày có đủ `Đi muộn ngày (phút)`, `Ghi chú ngày`, checkbox ẩn dòng điều chỉnh; giao diện Mobile `390px` hiển thị rõ nút `Sửa dòng` / `Xóa ghi chú`.
  - **Nhân viên thường (RBAC):** `editableCount=0`, `noteDeleteButtons=0`, `rowEditButtons=0` (không thấy bất kỳ nút sửa/xóa nào).
- Tài khoản QA tạm trên DEV đã bị vô hiệu hóa (`active=false`) và đã dọn sạch bản ghi kiểm thử trong `tp_dieu_chinh_bang_cong`.

## 3. Lưu ý & giới hạn

- Mọi chỉnh sửa trên bảng công là lớp phủ theo kỳ (`tp_dieu_chinh_bang_cong`), không làm thay đổi dữ liệu gốc của `hr.employee` và có thể khôi phục từng trường hoặc toàn bộ hàng về giá trị tự động bất cứ lúc nào.
- Khi chuyển sang kỳ ngày khác hoàn toàn (`date_from..date_to` khác), lớp phủ hàng của kỳ cũ không tự lan sang kỳ mới; riêng thao tác xóa ghi chú ngày / ẩn dòng điều chỉnh công gắn với ngày công thực tế nên được giữ nhất quán qua các chế độ xem Ngày/Tuần/Tháng.
