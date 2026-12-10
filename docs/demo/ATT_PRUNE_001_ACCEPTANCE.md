# ATT-PRUNE-001 + TPD-COMPANY-NAME-001 — Nghiệm thu & kiểm kê

Thay đổi: `CHG-20261210-001` (code) · ngày 10/12/2026 · phạm vi `tp_hr_attendance 20.0.5.2.0`,
`tp_organization 20.0.2.6.0`, `tp_hr_workspace 20.0.1.31.0`, `tp_branding 20.0.2.10.2`, `tp_request 20.0.2.9.3`,
`tp_data_admin 20.0.1.3.0`, `tp_enterprise_ops 20.0.1.2.2`.

## 1. Tên công ty — một nguồn chuẩn (TPD-COMPANY-NAME-001)

| Khái niệm | Nguồn | Sửa ở đâu |
|---|---|---|
| Tên công ty | `res.company.name` (giữ `id`, `partner_id`, MST) | Tổ chức › Nơi làm việc › **Tên công ty** (`tp_company_name`), RPC `res.company.tp_update_company_name` |
| Tên nơi làm việc | `hr.work.location.name` | Form Nơi làm việc |
| Địa chỉ dùng chung công ty | `res.company.tp_shared_work_address` | Form Nơi làm việc / Công ty |
| Địa chỉ cụ thể địa điểm | `hr.work.location.tp_specific_address` | Form Nơi làm việc |

- Quyền: chỉ Quản lý nhân sự / Admin của **chính công ty đó** (cùng quyền với địa chỉ dùng chung); nhân viên và công ty
  ngoài phiên bị `AccessError` ở backend (kể cả gọi RPC trực tiếp). Tên được chuẩn hoá khoảng trắng, không rỗng, ≤ 160 ký tự.
- Realtime: mọi lần đổi tên gửi bus `tp_organization/work_info_updated` `{company_id, name, shared_work_address}` tới
  toàn bộ người dùng nội bộ của công ty; service `tp_company_name_live` cập nhật bản sao công ty trong phiên
  (`user.allowedCompanies/activeCompanies`) và vẽ lại thanh chọn công ty; các màn hình đã nghe kênh này
  (Trang chủ, Hồ sơ của tôi, Sơ đồ tổ chức, Tổng quan, bảng Nhân sự) tự tải lại. Lần tải trang sau đọc tên mới từ DB.
- Migration `tp_organization 20.0.2.6.0` (idempotent): đọc từ DB giá trị người dùng đã khai trong Tổ chức
  (`tp_shared_work_address`); chỉ khi giá trị là tên công ty (bắt đầu bằng *Công ty / Cty / Tổng công ty / Tập đoàn*)
  thì chuyển vào `res.company.name` và để trống ô địa chỉ dùng chung. Giá trị cũ lưu một lần ở
  `ir.config_parameter` `tp_organization.company_name_migration` để đối chiếu/rollback. Không hard-code tên, không dùng
  tên nơi làm việc hay *Hà Đông*, không tạo công ty mới, không sửa snapshot đã ký (phiếu/PDF lưu văn bản tại thời điểm ký).
- Hiển thị theo bản ghi dùng `record.company_id` (PDF đơn từ, hồ sơ nhân viên); trang tổng quan theo công ty đang mở.

## 2. Gỡ tên nhà cung cấp khỏi giao diện

Nhãn hiển thị dùng ngôn ngữ nghiệp vụ: *Kết nối chấm công*, *Ảnh hồ sơ* (`/app/cham-cong/dong-bo-anh`, slug
`cham-cong-anh-ho-so`; URL cũ `/app/cham-cong-anh-enti` vẫn chuyển hướng), *Đồng bộ chấm công tự động* (cron),
*API máy chấm công* (nguồn), *Mã nhân viên trên máy chấm công*. Câu cảnh báo cũ về "cờ chống ENTI khôi phục và kỳ đã
chốt" đã bỏ cùng tính năng chốt kỳ. Giữ nguyên định danh kỹ thuật/giao thức: model `tp.hr.attendance.enti.*`,
`kind='enti_api'`, `enti_client.py`, khoá bí mật, cron xmlid, log máy chủ.

## 3. Mười tính năng đã gỡ hoàn toàn (code + dữ liệu + URL)

| # | Tính năng | Model / bảng gỡ | Thay thế / kết quả URL cũ |
|---|---|---|---|
| 1 | Chốt kỳ | `period`, `period.wizard`; cột `correction.period_id`, `correction.is_amendment`, `day.lock_state` | Không còn khóa kỳ; sửa/xóa theo quyền + chặn khôi phục ngày đã xóa giữ nguyên |
| 2 | Nhật ký đồng bộ ENTI | `enti.sync.log` | Trạng thái lỗi/khỏe trên dải nguồn (`last_error`, `last_success_at`) |
| 3 | Nhật ký chấm công | `log` | Lịch sử đơn từ `tp.request.history`, snapshot trước/sau trên phiếu điều chỉnh |
| 4 | Lịch sử nhập Excel | `batch`, rel `hr_employee_…_batch_rel`, `tp_hr_att_session_batch_rel`; cột `session.batch_id` | Không còn nhập Excel (xuất Excel giữ nguyên) |
| 5 | Dòng nhập dữ liệu công | `line`, `tp_hr_att_session_line_rel`; cột `session.line_id` | — |
| 6 | Tổng đi muộn theo kỳ | `late`, `tp_hr_att_late_batch_rel` | Phút đi muộn lấy từ máy (`di_muon`) từng ngày |
| 7 | Bảng dữ liệu theo file | `resolution`, `snapshot.person`, `snapshot.cell` + màn hình matrix/compare | — |
| 8 | Đối chiếu nhân viên ENTI | `enti.mapping`; cột `image.mapping_id` | Định danh duy nhất `tp.hr.attendance.source.code` (unique theo nguồn), không ghép theo tên; người chưa khai báo chỉ hiện trạng thái tối thiểu (`_tp_unidentified_people`) |
| 9 | Mã máy chấm công | `code` | `source.code` trên form nguồn |
| 10 | Phân công xử lý công | `assignment`, rel `hr_department_…_assignment_rel`, nhóm `group_attendance_officer` | Năng lực sẵn có: Quản lý nhân sự / Admin; duyệt theo QLTT (DEC-081). Không cấp quyền mới |

- 25 URL/alias/slug cũ (`/app/cham-cong/chot-ky`, `/nhat-ky-dong-bo`, `/nhap-excel`, `/doi-chieu-nhan-vien`,
  `/ma-may`, `/phan-cong`, `/app/bang-cong-theo-file`…) chuyển về `/app/cham-cong/tong-quan`.
- Migration `tp_hr_attendance 20.0.5.2.0`: `pre` chuyển mã từ mapping đã ghép (state `mapped`, active, khoá không
  khoảng trắng, cùng công ty, chưa tồn tại) sang `source.code`; `post` cập nhật trạng thái ảnh, đổi tên cron/nguồn;
  `end` (chạy trước `_process_end` của Odoo) xoá phiên Excel cũ đã vô hiệu không phiếu nào tham chiếu, `DROP COLUMN`
  không CASCADE, xoá đính kèm qua ORM + chatter/bộ lọc của model gỡ, kiểm FK từ bảng giữ lại (dừng nếu còn), xoá FK
  nội bộ rồi `DROP TABLE IF EXISTS` từng bảng; dọn `ir_model_relation` của 5 bảng liên kết. Không `CASCADE`.
- Giữ nguyên: xuất Excel, Tổng quan + qua ngày, đồng bộ tự động + thử lại, Công của tôi, bảng công, sửa/xóa theo quyền +
  chặn khôi phục, đơn điều chỉnh/nghỉ/đi muộn, duyệt QLTT, badge realtime, ghi chú đã duyệt, ảnh hồ sơ, bảo vệ tài
  khoản, client/API + thông tin đăng nhập + định danh nguồn ENTI; trên PAC-PC không đụng `D:\enti.vn`, `Enti.exe`,
  `ServerWatchdog.exe`, tác vụ `TPD-ENTI-Autostart`.

## 4. Kiểm thử local (`tp_tanphat_test`, bản sao cùng phiên bản module với Production)

- Diễn tập nâng cấp từ DB cũ: lần 1–2 lỗi (view còn `is_amendment`, import `OFFICER`) → khôi phục bằng
  `pg_restore --clean --if-exists` (bài học: nâng cấp nhiều module lỗi giữa chừng sẽ commit module đã nạp — rollback
  Production phải là khôi phục backup, không chạy lại). Lần 4 thành công: 26 mã chuyển sang `source.code`, 6 phiên Excel
  cũ xoá, 5 cột + 18 bảng gỡ; kiểm metadata còn sót `0` (model/field/action/ir.access/xmlid/menu/attachment/chatter/thùng rác).
- Test (mục 8.1–8.4): đổi tên 2 công ty + nhân viên bị từ chối qua RPC; kiểm gỡ (model/bảng/cột/xmlid/URL); migration
  chạy lại an toàn + dừng khi còn FK; đồng bộ lặp lại không mất/trùng/gán sai; quyền theo vai trò gồm RPC.
- Lỗi có sẵn không do thay đổi này (đối chứng chạy với code `HEAD` của `tp_organization` cho cùng kết quả):
  6 test `TestEmployeeCorrection`/`TestHrRoster` hỏng do trạng thái DB test (dải mã TP001–TP999 đã cạn, mã đã thu hồi).
- 3 test cũ phụ thuộc ngày thật đã sửa: ngày tương lai dùng `local_today()+1`; người nộp cần QLTT hợp lệ (DEC-081);
  đồng bộ máy hoàn tất giờ ra cho lần sửa chỉ có giờ vào (DEC-068).
