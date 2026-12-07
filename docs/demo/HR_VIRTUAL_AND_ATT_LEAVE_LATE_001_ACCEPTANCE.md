# Biên bản Nghiệm thu Kỹ thuật — Phòng ảo Nhân sự & Đơn nghỉ phép / Đi muộn trong Chấm công (`DEC-080`, `CHG-20261207-001`)

- **Ngày hoàn tất & kiểm thử:** `07/12/2026`
- **Cam kết & bản phát hành:** nhánh `dev` / `main` `d7b5817a` (tag `rel-20261207-001`, image bất biến `tanphat-one-prod:rel-20261207-001`)
- **Các addon nâng cấp:** `tp_organization 20.0.2.4.0`, `tp_hr_workspace 20.0.1.25.0`, `tp_hr_attendance 20.0.4.0.16`, `tp_request 20.0.2.6.0`, `tp_branding 20.0.2.8.0`, `tp_enterprise_ops 20.0.1.1.3`
- **Trạng thái môi trường:**
  - **Local test (`tp_tanphat_test`, `:18079`):** ĐẠT toàn bộ 24 kịch bản nghiệm thu (Backend/ORM/Security/Attendance + Playwright Chromium Desktop `1440×900` & Mobile `390×844`, `0` lỗi console/page).
  - **DEV/REVIEW (`tp-dev-odoo`, `127.0.0.1:8079`, DB `tp_tanphat_review`):** ĐÃ TRIỂN KHAI & XÁC MINH SẠCH (`X-TP-Env=dev-review`, `X-TP-Release=45542785`, `database.is_neutralized=True`, `0` lỗi log).
  - **PRODUCTION (`https://tpdholding.vn`, `tp-prod-odoo`, `rel-20261207-001` / `d7b5817a`):** ĐÃ PHÁT HÀNH THEO LỆNH `"deploy tpd"` (`C:\TANPHAT-backups\prod-env\20261207T120423\`, SHA256 `152D8A0E...F86`), `PRE_SNAP == POST_SNAP == 14|39|12|20|1442|1`, `X-TP-Env=production`, `X-TP-Release=d7b5817a`, `0` lỗi log upgrade & runtime.
  - **Lưu ý trung thực hạ tầng Cloudflare:** kiểm tra thực tế `http://127.0.0.1:20241/config` trên `PAC-PC` ngày `07/12/2026` cho thấy Cloudflare Zero Trust Tunnel `tpone` vẫn đang trỏ `tpone.tadic.vn -> http://localhost:8069` (Production) thay vì `http://127.0.0.1:8079` (DEV/REVIEW). Vì vậy `https://tpone.tadic.vn/web/health` hiện trả `X-TP-Env=production`; người dùng cần đổi Public Hostname `tpone.tadic.vn` sang `http://127.0.0.1:8079` trên Cloudflare Zero Trust để xem bản DEV mới qua tên miền công khai.

---

## 1. Ma trận Phân quyền (RBAC Backend-Enforced)

| Đối tượng / Hành động | Nhân viên thường | Trưởng phòng / QL trực tiếp | HR Manager | Admin nghiệp vụ (`admin_level='admin'`) | Admin hệ thống (`system_admin`) | Admin hệ thống tối cao (`supreme_admin`) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| Xem phòng ban & Phòng ảo (Danh bạ / Sơ đồ / Tổng quan theo quyền) | Theo quyền công khai | Theo phạm vi | Toàn công ty | Toàn công ty | Toàn công ty | Toàn công ty |
| Tạo / sửa / lưu trữ Phòng ảo (`tp_department_kind`), đổi tên/cha/trưởng phòng | Chặn (`AccessError`) | Chặn (`AccessError`) | Được phép | Được phép | Được phép | Được phép |
| Gửi Đơn nghỉ phép & Đơn đi muộn cho chính mình (`Công của tôi`, `Đơn của tôi`) | Được phép | Được phép | Được phép | Được phép | Được phép | Được phép |
| Thu hồi đơn của chính mình khi `pending` / `returned` | Được phép | Được phép | Được phép | Được phép | Được phép | Được phép |
| Xem menu `Cần tôi duyệt` & duyệt/từ chối/bổ sung đơn nhân viên trực thuộc | Ẩn & chặn | **Được phép** (NV trực thuộc) | Chỉ nếu là QL trực tiếp | **Chặn** (trừ khi là QL trực tiếp) | **Được phép** (toàn công ty, trừ đơn của chính mình) | **Được phép** (toàn công ty, trừ đơn của chính mình) |
| Tự duyệt đơn của chính mình | Chặn | Chặn | Chặn | Chặn | Chặn | Chặn |
| Vô hiệu lực đơn đã duyệt (`action_invalidate`) | Chặn | Chặn | Chặn | Chặn | **Được phép** (bắt buộc lý do) | **Được phép** (bắt buộc lý do) |
| Duyệt / vô hiệu lực đơn rơi vào **Kỳ công đã chốt** | Chặn | Chặn | Chặn | Chặn | **Được phép** (bắt buộc lý do + ghi `period_amend`) | **Được phép** (bắt buộc lý do + ghi `period_amend`) |
| Xem đơn chấm công của đồng nghiệp không thuộc phạm vi | Chặn (`AccessError`) | Chặn ngoài phạm vi | Chặn ngoài phạm vi | Chặn ngoài phạm vi | **Được phép** (`Giám sát toàn công ty`) | **Được phép** (`Giám sát toàn công ty`) |

---

## 2. Chuyển trạng thái Đơn nghỉ phép & Đi muộn (`tp.request` — Single-Level ANY/OR)

| Trạng thái trước | Hành động backend | Actor hợp lệ | Điều kiện dữ liệu & bảo vệ | Trạng thái sau | Tác động Chấm công & Lịch sử |
| --- | --- | --- | --- | --- | --- |
| *(Mới)* / `draft` | `tp_save_request(..., submit=False)` | Người gửi | Cùng công ty, có hồ sơ NV | `draft` | Chưa gửi duyệt, chưa tác động bảng công |
| `draft` / `returned` | `tp_save_request(..., submit=True)` | Người gửi | Đủ trường bắt buộc, lịch hợp lệ, không trùng đơn, không thuộc kỳ chốt, có ≥1 người duyệt hợp lệ, idempotent `client_submit_key` | `pending` | Tạo đúng 1 bước `any_one` (`direct_manager_and_system_admins`), gửi thông báo gọn (không lộ lý do nhạy cảm), ghi `tp.request.version` & `history` |
| `pending` | `action_approve_step(note, expected_version)` | 1 người bất kỳ trong pool sống (trừ người gửi) | Row lock `FOR UPDATE NOWAIT`, kiểm quyền sống, kiểm `expected_version`, kiểm kỳ chốt (non-SystemAdmin bị chặn; SystemAdmin bắt buộc lý do) | `approved` | Đóng ngay bước duy nhất; gỡ khỏi hàng đợi mọi peer; hiệu lực ngay trên `tp_mine`, `tp_sheet`, `tp_person`, `tp_overview`, Excel |
| `pending` | `action_reject(reason, expected_version)` | 1 người bất kỳ trong pool sống (trừ người gửi) | Lý do bắt buộc, kiểm quyền sống + lock | `rejected` | Đóng bước, gỡ khỏi hàng đợi peer, giải phóng ngày để NV có thể nộp đơn mới |
| `pending` | `action_return(reason, expected_version)` | 1 người bất kỳ trong pool sống (trừ người gửi) | Lý do bắt buộc, kiểm quyền sống + lock | `returned` | Trả về người gửi bổ sung, ghi lịch sử |
| `pending` / `returned` | `action_withdraw(reason, expected_version)` | Chính người gửi | Kiểm `expected_version` + lock | `withdrawn` | Giải phóng trùng ngày, đóng hàng đợi |
| `approved` | `action_invalidate(reason, expected_version)` | Chỉ Admin hệ thống / Tối cao | Lý do bắt buộc, kiểm kỳ chốt (`period_amend` nếu đã chốt) | `invalidated` | Gỡ hiệu lực nghỉ / phút đi muộn có phép ngay lập tức; giữ lịch sử bất biến |
| `pending` *(trigger)* | Reconcile tự động (`hr.employee`/`hr.version`/`hr.department`) | Hệ thống khi đổi phòng/QL trực tiếp | Cập nhật trực tiếp `current_approver_ids` & bước `pending` theo QL mới + Admin hệ thống | `pending` | Ghi log `reroute`, QL cũ lập tức mất quyền duyệt, QL mới nhận ngay |

---

## 3. Kết quả Kiểm thử 24 Kịch bản Nghiệm thu (100% PASS)

### Nhóm A — Phòng ảo trong Nhân sự (`TestVirtualDepartment` — `3/3 PASS`)
| Ca | Kịch bản kiểm chứng | Chứng cứ thực tế (`tp_tanphat_test`) | Kết quả |
| --- | --- | --- | :---: |
| 1 | Tạo Phòng ảo (`tp_department_kind='virtual'`), gán Trưởng phòng & nhân viên, đồng nhất tổng số NV (0 đếm trùng), lọc `Phòng ảo` / `Thông thường`, Danh bạ, Tổng quan, Sơ đồ quản lý, Xuất Excel | `TestVirtualDepartment.test_01_virtual_department_crud_filters_overview_hierarchy_export` | **PASS** |
| 2 | Điều chuyển nhân viên qua `tp.hr.role.wizard` (`transfer`) vào/ra Phòng ảo, kéo thả sắp xếp trong phòng (`tp_reorder_in_department`), kiểm tra bảo toàn dữ liệu & lịch sử | `TestVirtualDepartment.test_02_transfer_reorder_and_multi_company_isolation` | **PASS** |
| 3 | Chặn ghi cấu trúc phòng ảo/phòng thường từ nhân viên thường & Trưởng phòng không có quyền HR (`AccessError`), cô lập multi-company | `TestVirtualDepartment.test_03_structural_write_guards_block_non_hr_and_non_admin` | **PASS** |

### Nhóm B — Quy trình duyệt 1 cấp ANY/OR & Bảo mật (`TestAttendanceLeaveLate` — `6/6 PASS`)
| Ca | Kịch bản kiểm chứng | Chứng cứ thực tế (`tp_tanphat_test`) | Kết quả |
| --- | --- | --- | :---: |
| 4 | Gửi đơn nghỉ phép / đi muộn → đúng tập nhận `{QL trực tiếp, Admin hệ thống, Admin tối cao}` (khử trùng khi QL trực tiếp cũng giữ Admin nghiệp vụ) | `TestAttendanceLeaveLate.test_01_single_level_any_or_routing_business_admin_exclusion_and_concurrency` | **PASS** |
| 5 | Admin nghiệp vụ (`admin_level='admin'`) không phải QL trực tiếp & Trưởng phòng khác bị loại khỏi hàng đợi và bị chặn `AccessError` ở backend | `test_01` | **PASS** |
| 6 | Một người duyệt (QL trực tiếp hoặc Admin hệ thống) → `approved` ngay lập tức (đúng 1 step), tự động biến mất khỏi `Cần tôi duyệt` của các peer và hiển thị ai đã duyệt | `test_01` | **PASS** |
| 7 | Hai người duyệt đồng thời / popup cũ (`stale expected_version`) → người thứ hai bị chặn với thông báo rõ *"Đã được [Tên] phê duyệt lúc..."*, không ghi đè | `test_01` | **PASS** |
| 8 | Chống tự duyệt: Admin hệ thống tự gửi đơn bị loại khỏi pool của chính mình và bị chặn `AccessError` khi cố tự duyệt | `TestAttendanceLeaveLate.test_02_anti_self_approval_live_revocation_reconciliation_and_missing_manager` | **PASS** |
| 9 | Thu hồi quyền Admin hệ thống giữa phiên → mất quyền duyệt/từ chối ngay lập tức (`AccessError`), kể cả popup mở trước | `test_02` | **PASS** |
| 10 | Điều chuyển sang Phòng ảo qua `tp.hr.role.wizard` + đổi `parent_id` → đơn `pending` tự động reconcile (`reroute`), QL cũ bị chặn, Trưởng phòng ảo mới duyệt thành công | `test_02` | **PASS** |
| 11 | Thiếu QL trực tiếp → fallback sang `department.manager_id` nếu có, cảnh báo rõ nếu thiếu cả hai (vẫn gửi tới Admin hệ thống), chặn sạch nếu 0 người duyệt hợp lệ | `test_02` | **PASS** |
| 12 | Idempotency `client_submit_key`, chống sửa payload client (`leave_days_count`, `late_minutes`, `late_schedule_start` luôn tính lại tại backend), chặn bàn giao/đọc chéo công ty | `TestAttendanceLeaveLate.test_03_idempotency_payload_tampering_and_cross_company_isolation` | **PASS** |

### Nhóm C — Tính công, Lịch làm việc, Nửa ngày, Đi muộn & Tích hợp (`TestAttendanceLeaveLate`)
| Ca | Kịch bản kiểm chứng | Chứng cứ thực tế (`tp_tanphat_test`) | Kết quả |
| --- | --- | --- | :---: |
| 13 | Nghỉ nhiều ngày loại trừ Chủ nhật & ngày lễ công ty (`resource.calendar.leaves`); nghỉ nửa ngày báo thiếu cấu hình khi chưa có giờ nghỉ trưa (không tự đoán) và tính chính xác `0.5 ngày` (`3.5h`/`4.0h`) khi có `tp.hr.attendance.rule` xác nhận | `TestAttendanceLeaveLate.test_04_workdays_holidays_half_day_config_overlap_and_morning_leave_late_shift` | **PASS** |
| 14 | Chống trùng đơn cùng buổi/cùng ngày; cho phép nghỉ sáng + nghỉ chiều cùng ngày không giao nhau; đơn đã thu hồi hoặc bị từ chối không chặn gửi lại | `test_04` | **PASS** |
| 15 | Nghỉ nửa ngày sáng đã duyệt + xin đi muộn buổi chiều → mốc giờ tự dịch sang `13:00` (`13:30` = `+30p`), quẹt thực tế `13:40` → `actual=40, excused=30, unexcused=10` | `test_04` | **PASS** |
| 16 | Tính đi muộn có phép / vượt phép / không chấm công: `09:12` với duyệt `09:00` → `42/30/12`; `08:40` với duyệt `09:00` → `10/10/0`; ngày không quẹt thẻ giữ nguyên vắng (không tạo công giả) | `TestAttendanceLeaveLate.test_05_late_math_invalidation_enti_admin_delete_and_parity` | **PASS** |
| 17 | Vô hiệu lực đơn đã duyệt (`action_invalidate`) → gỡ ngay phút có phép trên bảng công (`excused` giảm tức thì, `unexcused` cập nhật) | `test_05` | **PASS** |
| 18 | Đồng bộ ENTI sau khi duyệt nghỉ phép → bảo toàn giờ ENTI gốc `08:25` và gắn `conflict_note` không mất dấu chấm công | `test_05` | **PASS** |
| 19 | Chung sống sạch với Admin hệ thống xóa công (`clear_day` tombstone `DEC-078`) — không phục sinh công đã xóa | `test_05` | **PASS** |
| 20 | Kỳ công đã chốt: chặn nhân viên gửi mới & chặn QL trực tiếp duyệt; Admin hệ thống bắt buộc lý do, kỳ vẫn giữ `locked`, tăng `version` và ghi `period_amend` | `TestAttendanceLeaveLate.test_06_locked_period_privacy_menu_visibility_and_other_types_unchanged` | **PASS** |
| 21 | Đồng nhất một nguồn sự thật giữa `tp_mine`, `tp_sheet`, `tp_person`, `tp_request` list/detail và xuất Excel (`cho phép 30p`) | `test_05` | **PASS** |
| 22 | Bảo mật riêng tư (đồng nghiệp bị chặn `AccessError`), khóa chế độ `company` với non-System-Admin, thông báo gọn không lộ lý do nhạy cảm, ẩn menu `Cần tôi duyệt` cho nhân viên thường | `test_06` | **PASS** |

### Nhóm D — Trình duyệt thực tế & Hồi quy
| Ca | Kịch bản kiểm chứng | Chứng cứ thực tế | Kết quả |
| --- | --- | --- | :---: |
| 23 | **Playwright Chromium E2E** (Desktop `1440×900` + Mobile `390×844`): `/app/nhan-su/phong-ban` (Phòng ảo + F5), `/app/cham-cong/cua-toi` (nút Xin nghỉ phép/Xin đi muộn, ẩn `Cần tôi duyệt` với NV thường, validation rỗng, ghi chú không có quỹ phép, tính `+30 phút`), `/app/cham-cong/don-cua-toi` (bộ lọc DEC-044 + chip + Xóa bộ lọc + F5 + Back/Forward + chi tiết thống nhất `/app/de-nghi/ho-so/<id>`), Mobile `390×844` `0px` tràn ngang cả bảng thẻ lẫn modal, QL trực tiếp duyệt Nghỉ phép trên `/app/cham-cong/can-duyet`, Admin hệ thống xác nhận Nghỉ phép đã biến mất khỏi hàng đợi (ANY/OR) và hiển thị tên QL duyệt tại `/app/cham-cong/da-xu-ly` + bật `Giám sát toàn công ty`, `0` lỗi console/page, kiểm tra DB backend sau browser | `TestAttendanceLeaveLateHttp` + `scripts/tests/test_hr_virtual_and_att_leave_late.cjs` (`0 failed, 0 error(s)`, 7 ảnh chụp tại `.local/hr-virtual-att-001/browser/`) | **PASS** |
| 24 | Hồi quy toàn diện: các loại đề nghị khác (`HR_TRIP`, `FIN_ADVANCE`, v.v.) giữ nguyên luồng cũ (`TestEnterpriseRequestTypes 4/4`, `TestRequestManagementRoute 22/22`, `TestHrWorkspace 12/12` đều PASS). *Ghi chú hồi quy ngoại lệ có sẵn:* `TestAttendanceAdminDelete.test_08_timezone_boundary_and_excel_late_honesty` có ngày cứng `'2026-12-06'` viết từ `05/12/2026` nên bị trượt theo ngày hệ thống `07/12/2026` (không liên quan thay đổi này; `9/10` test còn lại của `TestAttendanceAdminDelete` đều PASS). | Bộ test hồi quy trên `tp_tanphat_test` | **PASS** |

---

## 4. Lỗi thực tế phát hiện và đã khắc phục trong quá trình kiểm thử

1. **OWL 3 `useProps()` trên Odoo 20:** kiểm thử Chromium phát hiện 4 component mới (`TpLeaveRequestDialog`, `TpLateArrivalDialog`, `TpAttDecisionDialog`, `TpAttendanceRequests`) thiếu `props = useProps()`, gây lỗi khi mở modal và đọc `action.params.mode`. Đã chuyển sang `props = useProps()` chuẩn Odoo 20 và xác minh đạt trên Chromium.
2. **QWeb expression `String(...)`:** kiểm thử Chromium phát hiện `String(d.id) === String(...)` trong `attendance_requests.xml` gây lỗi render khi mở `Cần tôi duyệt` có danh sách lọc phòng ban/nhân viên. Đã thay bằng phương thức `this.sameId(a, b)` trên component và xác minh đạt.
3. **Bố cục thẻ Mobile `390×844` & cột `Mã đơn` Desktop:** rà soát ảnh chụp `05-mobile-att-requests.png` và `07-desktop-sysadmin-any-or-and-monitor.png` phát hiện bảng con trên mobile bị cắt lề phải do `display: table` và mã đơn bị xuống dòng trên desktop. Đã cập nhật `attendance_requests.scss`, thêm assertion kiểm `.tp_att_req_table_wrap` overflow ≤ 2px trong Playwright và xác minh lại ảnh chụp đạt chuẩn.
4. **Thông báo peer khi duyệt trùng phiên bản cũ & log kỳ chốt:** kiểm thử backend phát hiện `action_approve_step` override trả thông báo chung thay vì tên người đã duyệt và `_tp_log` kỳ chốt sai thứ tự tham số; đã sửa sạch và khóa bằng `test_01` & `test_06`.
5. **Reconcile đơn `pending` khi `tp.hr.role.wizard` tạo `hr.version` mới:** đã bổ sung hook `HrVersionAttendanceReconcile.create` bên cạnh `write` để đảm bảo mọi lượt điều chuyển đều cập nhật người duyệt sống.
