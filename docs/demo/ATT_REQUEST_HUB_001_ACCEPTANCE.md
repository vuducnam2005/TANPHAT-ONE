# Biên bản nghiệm thu — ATT-REQUEST-HUB-001 (`DEC-082`, `CHG-20261207-004`)

- **Hạng mục:** Hoàn thiện mục **Yêu cầu** tích hợp trực tiếp trong module **Chấm công** cho toàn bộ 8 loại đơn chấm công, áp dụng định tuyến bắt buộc qua **Quản lý trực tiếp** cho mọi cấp người gửi.
- **Ngày nghiệm thu kỹ thuật:** `07/12/2026`
- **Phiên bản module:** `tp_request 20.0.2.7.0`, `tp_hr_attendance 20.0.4.0.17`, `tp_branding 20.0.2.9.0`, `tp_hr_workspace` (badge sidebar).
- **Commit code trên nhánh `dev`:** `36ee4142` (đã deploy trên DEV/REVIEW cùng `b7ac4062`).
- **Môi trường triển khai:** **CHỈ DEV/REVIEW (`tp-dev-odoo`, `127.0.0.1:8079`, DB `tp_tanphat_review`, `neutralized=True`)**; **PRODUCTION (`https://tpdholding.vn`, `rel-20261207-001` / `d7b5817a`) giữ nguyên 100% không chạm tới.**

---

## 1. Ma trận kiểm chứng 17 kịch bản bắt buộc (`tp_tanphat_test`, 100% fixture giả lập)

| # | Kịch bản nghiệm thu | Phương thức kiểm chứng | Kết quả |
| --- | --- | --- | --- |
| 1 | 5 cấp người gửi (Nhân viên, Trưởng phòng, Admin nghiệp vụ, Admin hệ thống, Admin tối cao) đều bắt buộc gửi tới Quản lý trực tiếp | `TestAttendanceRequestHub.test_01_five_requester_roles_and_nam_to_thuan_matrix` | **PASS** |
| 2 | Trường hợp mẫu **Nam (Admin hệ thống) → Thuận (người dùng thường / kiêm Admin nghiệp vụ)** | `TestAttendanceRequestHub.test_01` + `TestAttendanceRequestHubHttp` (Chromium) | **PASS** |
| 3 | Admin nghiệp vụ không phải Quản lý trực tiếp bị loại khỏi tập nhận/duyệt & bị chặn `Giám sát toàn công ty` | `TestAttendanceRequestHub.test_01` + `TestAttendanceCorrection.test_at03c` | **PASS** |
| 4 | Duyệt 1 cấp ANY/OR: 1 người duyệt là có hiệu lực ngay, đồng nghiệp cùng nhận không phải duyệt tiếp | `TestAttendanceRequestHub.test_03` + `TestAttendanceRequestHubHttp` | **PASS** |
| 5 | Tranh chấp duyệt đồng thời (`expected_version` + `FOR UPDATE NOWAIT`) báo rõ người đã duyệt | `TestAttendanceRequestHub.test_03` + `TestAttendanceLeaveLate.test_01` | **PASS** |
| 6 | Thiếu / tự trỏ / bị khóa Quản lý trực tiếp (kể cả Trưởng phòng & Admin tối cao): cho lưu Nháp, **chặn cứng gửi duyệt**, không tự bỏ qua quản lý, không tạo nháp mồ côi | `TestAttendanceRequestHub.test_02` + `TestAttendanceRequestHubHttp` (nút Gửi disabled) | **PASS** |
| 7 | Thu hồi quyền Admin hệ thống giữa phiên có hiệu lực ngay (kể cả chặn `read` trên phiếu `submitted`) | `TestAttendanceRequestHub.test_03` + `TestAttendanceCorrection.test_admin012` | **PASS** |
| 8 | Đổi Quản lý trực tiếp / điều chuyển phòng ban tự động reconcile đơn `pending` (cả `tp.request` & `tp.hr.attendance.correction`) | `TestAttendanceRequestHub.test_03` + `TestAttendanceLeaveLate.test_02` | **PASS** |
| 9 | Đủ 8 loại đơn chấm công (3 nhóm) hoạt động trên 1 nguồn `tp.request`, gửi/thu hồi/trả bổ sung/gửi lại/từ chối/duyệt/vô hiệu lực | `TestAttendanceRequestHub.test_04`, `test_05`, `test_06` | **PASS** |
| 10 | Cầu nối nguyên tử 1-1 `HR_ATT_SUPPLEMENT` & `ATT_CORRECTION` với `tp.hr.attendance.correction`: QL trực tiếp duyệt không cần quyền ghi bảng công rộng, lỗi rollback sạch | `TestAttendanceRequestHub.test_04` + `TestAttendanceCorrection` | **PASS** |
| 11 | Trung thực dữ liệu công: không bịa quỹ phép/nghỉ theo giờ/hệ số tăng ca/giờ chấm giả; tách bạch muộn/về sớm thực tế–được phép–vượt; tăng ca đối chiếu giờ chấm thực tế; đổi ca/làm bù không sửa lịch chung công ty & không đếm trùng | `TestAttendanceRequestHub.test_05` | **PASS** |
| 12 | Chung sống với đồng bộ ENTI và Admin xóa công `clear_day` (`DEC-078`, vô hiệu lực không hồi sinh tombstone) | `TestAttendanceRequestHub.test_04`, `test_05` + `TestAttendanceLeaveLate.test_05` | **PASS** |
| 13 | Kỳ công đã chốt: chặn nhân viên gửi & QL thường duyệt, chỉ Admin hệ thống có quyền khóa kỳ mới duyệt đính chính | `TestAttendanceRequestHub.test_04`, `test_05` + `TestAttendanceLeaveLate.test_06` | **PASS** |
| 14 | Riêng tư & tệp đính kèm: đồng nghiệp khác/công ty khác nhận `AccessError` và `HTTP 403`; chủ đơn/QLTT nhận `HTTP 200` | `TestAttendanceRequestHub.test_06` + `TestAttendanceRequestHubHttp` | **PASS** |
| 15 | Chi tiết đơn trong ngữ cảnh Chấm công (`/app/cham-cong/yeu-cau?don=<id>`), giữ sidebar Chấm công, F5/Back/Forward, tương thích URL cũ | `TestAttendanceRequestHubHttp` (Chromium) | **PASS** |
| 16 | Giao diện Desktop `1440×900` (`0px` tràn bảng) & Mobile `390×844` (`0px` tràn ngang), `0` lỗi console/page, `0` thuật ngữ kỹ thuật | `TestAttendanceRequestHubHttp` + rà soát trực quan 8 ảnh chụp | **PASS** |
| 17 | Các loại đề nghị ngoài Chấm công (`EQUIP_ASSIGN`, `FIN_EXPENSE_ADVANCE`, `IT_SUPPORT`) giữ nguyên workflow cũ 100% | `TestAttendanceRequestHub.test_06` + `TestEnterpriseRequestTypes` + SQL DEV | **PASS** |

---

## 2. Kết quả kiểm thử tự động

- **Kiểm tra tĩnh:** `ruff check` (`23` tệp Python phạm vi: `All checks passed!`), `py_compile` (`0` lỗi), `node --check` (`0` lỗi), `xml.etree.ElementTree.parse` (`0` lỗi), `git diff --cached --check` (`0` lỗi).
- **Odoo backend & hồi quy trên `tp_tanphat_test`:**
  - `--test-tags /tp_request,attendance_correction,/tp_hr_attendance:TestAttendanceAccess,/tp_hr_attendance:TestAttendanceLogic,-tp_att_leave_late_ui,-att_request_hub_ui`: **`0 failed, 0 error(s) of 110 tests`** (`66/66` trong `tp_request` + `44/44` trong `tp_hr_attendance`).
- **Playwright Chromium E2E (`scripts/tests/test_attendance_request_hub_e2e.cjs` qua `TestAttendanceRequestHubHttp`):**
  - `--test-tags att_request_hub_ui`: **`0 failed, 0 error(s) of 1 tests`** (`0` console error, `0` page error, Desktop `1440×900` `deskTableOverflow <= 2px`, Mobile `390×844` `listOverflow/detailOverflow/modalOverflow <= 2px`).
  - 8 ảnh chụp lưu local tại `.local/att-request-hub-001/browser/`:
    - `01-desktop-create-modal-types.png` (2-step modal 3 nhóm / 8 loại)
    - `02-desktop-early-leave-form.png` (Xin về sớm + `InlineErrors` + đính kèm)
    - `03-desktop-in-context-detail.png` (Chi tiết trong Chấm công giữ sidebar)
    - `04-desktop-missing-manager-draft-only.png` (Chặn gửi khi thiếu QLTT, cho lưu Nháp)
    - `05-desktop-manager-queue.png` (Hàng đợi QLTT Thuận + badge đỏ + đơn của Admin hệ thống Nam)
    - `06-desktop-sysadmin-monitor.png` (Admin hệ thống + Giám sát toàn công ty)
    - `07-mobile-hub-list.png` (Thẻ di động `390×844` không tràn ngang)
    - `08-mobile-create-modal.png` (Modal tạo yêu cầu di động `390×844`)

---

## 3. Bằng chứng triển khai thực tế trên DEV/REVIEW (`PAC-PC` / `server-pc`)

- **Lệnh triển khai:** `scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules 'tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding'`.
- **Trạng thái runtime:**
  - `tp-dev-odoo`: `Up (healthy)`, `http://127.0.0.1:8079/web/health` → `200`, `X-TP-Env=dev-review`, `X-TP-Release=b7ac4062` (gồm `36ee4142`), `http://127.0.0.1:8079/app/cham-cong/yeu-cau` ẩn danh → `303 /dang-nhap?redirect=%2Fapp%2Fcham-cong%2Fyeu-cau%3F`.
  - Lỗi nâng cấp & runtime: `REAL_UPGRADE_ERRORS=0`, `DEV_LOG_ERRS=0`.
  - CSDL `tp_tanphat_review` (kiểm chỉ đọc): `database.is_neutralized=True`, đủ 4 phiên bản mới (`tp_branding 20.0.2.9.0`, `tp_hr_attendance 20.0.4.0.17`, `tp_request 20.0.2.7.0`, `tp_hr_workspace 20.0.1.26.0`), đủ **8/8** loại đơn chấm công active đúng 1 bước `(10, direct_manager_and_system_admins, any_one)` + `allow_reject=True` + `HR_OVERTIME icon=schedule`; các loại ngoài chấm công (`EQUIP_ASSIGN`, `FIN_EXPENSE_ADVANCE`, `IT_SUPPORT`) nguyên vẹn; đúng **1** mục sidebar `menu_att_requests_hub` (`active=True`, `sequence=18`) và đã ẩn nhóm 4 menu cũ.
  - **PRODUCTION (`https://tpdholding.vn`, `127.0.0.1:8069`, `tp-prod-odoo`):** nguyên vẹn `rel-20261207-001` / `d7b5817a` (`StartedAt=2026-12-07T05:13:40Z`), `tp-9router`, laptop `9router` (`localhost:20128` → `307`) và `retail_ai_*` giữ nguyên khỏe mạnh.

## 4. Khoảng trống & điều kiện mở cần lưu ý trung thực

1. **Định tuyến tên miền `https://tpone.tadic.vn` trên Cloudflare Zero Trust:** kiểm thực tế `http://127.0.0.1:20241/config` và `https://tpone.tadic.vn/web/health` xác nhận Cloudflare Tunnel `tpone` vẫn đang trỏ `tpone.tadic.vn -> http://localhost:8069` (`X-TP-Env=production`, `X-TP-Release=d7b5817a`). Cần người dùng đổi Public Hostname `tpone.tadic.vn` trên Cloudflare Zero Trust sang `http://127.0.0.1:8079` (giữ `tpdholding.vn -> http://127.0.0.1:8069`) để mở review bản DEV từ internet.
2. **Dữ liệu Quản lý trực tiếp trên hồ sơ nhân sự thật (chỉ đọc, không tự sửa):** trên bản sao DEV `tp_tanphat_review` hiện có `39` nhân sự active, trong đó `13` tài khoản có user liên kết: `4` tài khoản đã khai báo `parent_id`, `9` tài khoản chưa cấu hình Quản lý trực tiếp (hệ thống cho lưu Nháp và hướng dẫn liên hệ Nhân sự/Admin hệ thống cập nhật thay vì tự bỏ qua).
3. **Các chính sách chưa có quy chế công ty (không tự bịa):** chưa có quỹ số dư phép năm tự động (`hr_holidays`), chưa có chính sách nghỉ theo giờ, chưa có hệ số tính lương tăng ca; biểu mẫu đều hiển thị ghi chú trung thực.
4. **Cổng phát hành Production:** chưa phát hành lên `https://tpdholding.vn`; chỉ đóng gói `release-prod` khi người dùng nghiệm thu trên DEV và ra lệnh rõ **`"deploy tpd"`**.
