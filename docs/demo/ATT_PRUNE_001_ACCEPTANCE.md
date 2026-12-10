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
- Sau khi rebase lên `CHG-20261210-002` (đã nằm trên `dev`): nâng phiên bản lên `tp_hr_attendance 20.0.5.2.0`,
  `tp_hr_workspace 20.0.1.31.0`, `tp_request 20.0.2.9.3` để migration chạy trên cả DEV (đã ở 5.1.0) và Production
  (4.3.0). Chạy lại: 140/141 đạt; 1 lỗi `setUpClass` do DB test (mã TP901 đã thu hồi). Migration 5.2.0 chạy lại trên DB
  đã gỡ: không đổi gì (idempotent).
- Giao diện (localhost:18079, người dùng HR tổng hợp): đổi *Tên công ty* ở Nơi làm việc → thanh chọn công ty đổi ngay,
  không tải lại, không lỗi console (đã sửa lỗi `this.render is not a function` của OWL 3 bằng `render(this)`). URL cũ
  `/app/cham-cong/chot-ky` chuyển về `/app/cham-cong/tong-quan`.

## 5. DEV/REVIEW (`tpone.tadic.vn`, `tp_tanphat_review`)

- `deploy-dev` `d7e8d02a` (dev = CHG-20261210-002 + CHG-20261210-001), 7 module, health `200`, log `0` ERROR.
- Đối soát trước/sau (ngày < 10/12): **giống hệt** — 1326 ngày / 824 vào / 678 ra / 5749,22 giờ (md5 không đổi),
  đi muộn 402 ngày / 30 738 phút, phiên đang dùng 678, điều chỉnh 16/15/0, đơn 19, ảnh 39/39, trùng `0`.
- `source.code` 39 (39 cặp nguồn+mã duy nhất); bảng/model cũ còn `0`; `ir_model_relation` mồ côi `0`.
- DEV chưa khai *Địa chỉ dùng chung* nên tên công ty giữ nguyên (đúng thiết kế: chỉ lấy giá trị đã khai trong Tổ chức).

## 6. Production `rel-20261210-001` (`https://tpdholding.vn`, `tp_tanphat_dev`)

- Gói: `main` = `77e25565` (chỉ CHG-20261210-001 trên `rel-20261209-005`; **không** kèm CHG-20261210-002), tag
  `rel-20261210-001`, phê duyệt `USER-STANDING-20261208-TPD-AUTO`, chỉ nâng 7 module, chỉ khởi động lại `tp-prod-odoo`.
- Trước phát hành: không chờ khởi động lại (RebootRequired/RebootPending `False`, 0 sự kiện 1074/12 giờ), VM admin
  Running / Operating normally, Docker + `vmms` chạy, Enti + ServerWatchdog + `TPD-ENTI-Autostart` chạy.
- Backup đã kiểm: `C:\TANPHAT-backups\prod-env\20261210T150250` — dump 11 163 589 B (SHA-256 `E4A13365…73F8FF`,
  TOC 17 973 dòng), filestore SHA-256 `9B8AFCF4…739E245`, cấu hình; image rollback `tanphat-one-prod:rel-20261209-005` giữ nguyên.
- Nâng cấp: `0` ERROR; 39 mã máy chuyển sang `source.code`; 384 phiên Excel cũ **không hoạt động** gỡ; 18 bảng + 5 cột gỡ;
  *Company name taken from Tổ chức for companies [1]*. Health `200`, `X-TP-Env: production`, `X-TP-Release: 77e25565`.
- Đối soát trước/sau (ngày < 10/12): **giống hệt** — 1520 ngày / 932 vào / 771 ra / 6560,44 giờ (md5 `24eac432…`),
  đi muộn 445 ngày / 34 535 phút (md5 `5a07f738…`), phiên đang dùng 771, điều chỉnh 27/24/1, đơn 31 (md5 `3fcb84d1…`),
  ảnh 39/39, chưa định danh `0`, trùng `0`; nhân viên 45 (tăng từ 39 do nhân sự thêm hồ sơ trong ngày, không liên quan).
- Công ty id `1`, đối tác id `1` giữ nguyên; tên `Tan Phat Development` → **`Công ty cổ phần Tấn Phát`**; ô địa chỉ
  dùng chung trước đó chứa tên công ty được làm trống; giá trị cũ lưu ở `tp_organization.company_name_migration`.
  MST trên đối tác vốn để trống (không mất dữ liệu).
- Đồng bộ tự động chạy lại sau khởi động (`Đồng bộ chấm công tự động`, 39 nhân viên/trang), nguồn `ready`, không lỗi mới.
- Kiểm công khai: `/web/health` 200, `/dang-nhap` 200 (không còn tên nhà cung cấp), URL cũ (`chot-ky`, `nhat-ky-dong-bo`,
  `di-muon`, `nhap-cong`, `ma-may`) → đăng nhập → Tổng quan; CSS/JS 200.
- Sau phát hành: VM admin Running / Operating normally, không chờ khởi động lại, 9router `localhost:20128` phản hồi.

### Kích thước trước → sau (Production)

| Hạng mục | Trước | Sau |
|---|---|---|
| CSDL | 119 017 955 B (114 MB) | 112 644 579 B (107 MB) |
| Bảng `tp_hr_att*` | 30 bảng, 11 116 544 B | 14 bảng, 4 718 592 B |
| Chỉ mục bảng `tp_hr_att*` | 4 456 448 B | 2 162 688 B |
| Số chỉ mục toàn DB | 2 267 | 2 187 |
| Tệp đính kèm có filestore | 747 / 65 465 966 B | 742 / 65 313 602 B (5 file nhập Excel; file vật lý do GC Odoo dọn) |
| Mã nguồn `tp_hr_attendance` | 99 file / 1 734 490 B | 81 file / 1 164 690 B |
| Static 7 module phát hành | 150 file / 2 521 075 B | 146 file / 2 397 547 B |
| Đĩa C: PAC-PC còn trống | 22,15 GB | 18,30 GB (image mới; không prune, giữ image rollback) |

Không chạy VACUUM FULL/CLUSTER; dung lượng bảng đã xoá được trả ngay, phần còn lại tự thu hồi qua autovacuum.

## 7. Rollback

Schema đã đổi (bảng/cột gỡ) nên **không** rollback chỉ ứng dụng. Nếu cần: dừng `tp-prod-odoo`, khôi phục dump + filestore
từ `C:\TANPHAT-backups\prod-env\20261210T150250`, đặt `TP_RELEASE_TAG=rel-20261209-005` và khởi động lại (theo
`TP_ENVIRONMENT_SPLIT_AND_RELEASE_RUNBOOK.md` mục 5). Dữ liệu phát sinh sau 15:03 ngày 10/12 sẽ mất nếu khôi phục.
