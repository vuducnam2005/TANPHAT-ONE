# Nghiệm thu 5 hạng mục hoàn thiện TPD Holding (`CHG-20261210-002`)

Ngày: `2026-12-10` · Phiên bản module: `tp_web_home 20.0.3.4.0`, `tp_web_login 20.0.2.4.3`, `tp_hr_workspace 20.0.1.30.0`, `tp_hr_attendance 20.0.5.1.0`, `tp_personal_tools 20.0.2.4.0`, `tp_equipment 20.0.1.7.8`, `tp_request 20.0.2.9.2`.

---

## 1. Sửa avatar đồng bộ toàn hệ thống (Backend · Bus Realtime · Cache/Versioning · ENTI)

- **Nguyên nhân gốc đã xác định & khắc phục:**
  1. Dữ liệu phiên bản ảnh từng dựa vào dấu thời gian làm tròn/cache trình duyệt, thiếu token phiên bản thống nhất giữa `hr.employee`, `hr.employee.public`, `res.users` và `res.partner`.
  2. `identity.py` trước đây khi ghi `tp_avatar_seq`/`tp_avatar_version`/`tp_avatar_manual` qua ORM gặp ràng buộc self-service/admin-guard hoặc làm sót đồng bộ metadata khi ghi `image_1920`.
  3. `org_chart.py` từng phát `write_date` thay cho token phiên bản chuẩn đối với người dùng thường (`hr.employee.public`).
  4. Một số màn hình hiển thị danh sách (ví dụ `table.js`, `user_cells.js`, `meeting_participants.py`) trả URL `/web/image/hr.employee/...` hoặc URL trần thiếu `?unique=<seq>-<sha12>`; nhân viên thường không có quyền đọc model `hr.employee` bị `/web/image` trả ảnh placeholder camera xám thay cho ảnh thật qua `hr.employee.public` / `res.partner`.
  5. Khi ảnh gốc do hệ thống sinh tự động trên `create()` (`image_kind != 'photo'`), cờ `tp_avatar_manual` từng bị đánh dấu thủ công ngoài ý muốn khiến đồng bộ ENTI bị chặn.
- **Giải pháp chuẩn hóa:**
  - Server cấp token `<seq>-<sha12>` (hoặc `<seq>-0` khi chưa có ảnh) qua `tp_avatar_seq` / `tp_avatar_version` / `_write_avatar_metadata()` trên PostgreSQL (giữ nguyên toàn bộ kiểm tra ACL/guards trong `super().create/write` của `image_1920`, không ghép theo tên, không vòng lặp ghi, không ghi đè ảnh khi nội dung không đổi, bảo toàn ảnh sự kiện/minh chứng/snapshot lịch sử).
  - `EmployeeIdentity._tp_avatar_url()` kiểm tra quyền đọc thực của người gọi qua `self.env(su=False)['hr.employee'].has_access('read')`: trả `hr.employee.public` cho nhân viên thường (và `res.partner` nếu hồ sơ đã lưu trữ) thay vì `/web/image/hr.employee/`.
  - `tpIdentity` (`tp_web_home/static/src/identity/identity_service.js`) khai báo rõ dependency `bus_service` + `orm`, lắng nghe `tp.identity/changed` sau commit, tự nạp theo lô 60 ms (`tp_get_avatar_versions`) với URL chưa có token (`table.js`, danh sách, picker), xóa trạng thái lỗi `avatarFailed` khi có phiên bản mới, chống response cũ ghi đè bản mới, đối chiếu lại khi `online` / `visibilitychange`.
  - Đồng bộ ảnh ENTI (`tp_hr_attendance/models/enti_image.py`) tôn trọng `tp_avatar_manual=True` từ lần người dùng tự cập nhật; ảnh SVG mặc định khi tạo hồ sơ không bị đánh dấu `tp_avatar_manual=True`.
- **Các vị trí đã xác minh cập nhật trực tiếp không cần Ctrl+F5 / đăng nhập lại:** Menu tài khoản, chân sidebar, Trang chủ, Thông tin cá nhân (`My Profile`), Hồ sơ & Danh sách nhân viên (`table.js`), Sơ đồ tổ chức và quản lý (`org_chart` đa tab cùng người dùng & phiên người dùng khác), Bộ chọn người tham dự phòng họp (`Cá nhân` qua `hr.employee.public`), Bộ chọn đồng nghiệp trong Lịch làm việc & Việc cá nhân (`Todo`), Kho thiết bị (`user_cells.js`), Đề xuất/Phê duyệt (`request_record.py`, `create_modal`, `request_detail`), Tài khoản không có hồ sơ nhân viên (`admin` qua `Tài khoản & Bảo mật`).

## 2. Đổi nội dung banner Trang chủ (`tp_web_home 20.0.3.4.0`)

- Thay nội dung cũ (*“Chào mừng trở lại, <Tên>!”*) trong `home_launcher.xml` / `home_launcher.scss` thành đúng hai dòng cho mọi vai trò và mọi khung hình (`1920`, `1366`, `768`, `390`, `360`):
  - Dòng thương hiệu chính: `TPD Holding`
  - Slogan: `Vững vàng hội nhập`
- Giữ nguyên tên người dùng ở menu tài khoản/chân sidebar và tên công ty pháp lý trong cấu hình Tổ chức.

## 3. Thiết kế lại bộ chọn người tham dự phòng họp (`tp_personal_tools 20.0.2.4.0`)

- Sửa triệt để lỗi bung ảnh lớn trong form đặt phòng và giữ nguyên ổn định cho các màn dùng chung (`TpColleaguePicker` trên Lịch làm việc & Việc cá nhân).
- Hỗ trợ 3 tab rõ ràng: `[Phòng ban]` · `[Cá nhân]` · `[Toàn thể công ty]`.
  - **Phòng ban:** tìm theo tên/mã, chọn một hoặc nhiều phòng; chỉ lấy nhân viên đang làm việc trực thuộc phòng đã chọn (`department_id`, không tự suy từ chuỗi chức danh và không tự gom phòng con).
  - **Cá nhân:** tìm nội bộ (debounce + giới hạn), hiển thị dòng gọn ~48–56 px với avatar 32–36 px (`object-fit: cover`, URL `hr.employee.public` chuẩn quyền), họ tên, mã NV + phòng ban, chip chọn có nút xóa và modal **Xem danh sách** có tìm kiếm.
  - **Toàn thể công ty:** lấy đúng công ty hiện hành từ cấu hình chuẩn, tách số *nhận lịch hệ thống* và *chưa có tài khoản*, không gửi sang công ty khác.
  - Kết hợp `Phòng ban` + `Cá nhân` tự khử trùng lặp tại backend; chuyển đổi *Toàn thể công ty* bao phủ toàn phạm vi rõ ràng. Cảnh báo ngay khi tổng số người thực tế vượt sức chứa phòng (không tự ý cắt người); chốt danh sách mời tại thời điểm lưu (`tp_invited_employee_ids` tách biệt quyền ghi `sudo` có kiểm tra ACL).
- Sửa lỗi QWeb OWL 3 `ctx.Number` trên `calendar_event_dialog.xml` (`(+this.state.roomId || 0)`) và lỗi nhấp nháy/trong suốt khi mở bottom sheet trên mobile (`room_booking.scss`: gỡ `opacity: 0` trong `@keyframes tp-rb-pop/slide/rise`).

## 4. Liên kết trực tiếp Lịch làm việc & Bỏ thông báo email cuộc họp (`tp_personal_tools 20.0.2.4.0`)

- Đặt phòng họp và Lịch làm việc ghi/đọc cùng một bản ghi `calendar.event` + `calendar.attendee`, không tạo bản sao theo từng người hay sự kiện trùng.
- Sau khi tạo/sửa/hủy cuộc họp và commit thành công, `meeting_participants.py` đẩy sự kiện bus cho người tổ chức, người được mời mới và người vừa bị gỡ khỏi cuộc họp; Lịch làm việc của phiên khác cập nhật trực tiếp không cần tải lại trang.
- Giữ đầy đủ kiểm tra trùng phòng giao dịch, giờ kết thúc tự tính, quyền chủ trì/người được mời và che thông tin lịch riêng tư.
- Chặn email cuộc họp ở mọi đường tạo/sửa/hủy/RSVP/alarm/mail queue trên các cuộc họp đặt phòng/gắn cờ `tp_in_app_meeting` trong khi giữ nguyên thông báo nội bộ trong hệ thống (`inbox`) và giữ SMTP cho các nghiệp vụ bảo mật/ngoài phạm vi; migration `20.0.2.4.0` hủy sạch các `mail_mail` cũ còn kẹt hàng đợi thuộc phạm vi cuộc họp phòng họp.

## 5. Đưa “Sơ đồ tổ chức và quản lý” lên đầu nhóm Tổ chức (`tp_web_home`, `tp_hr_workspace`)

- Thứ tự đồng bộ trên XML menu (`workspace.xml`), `nav_catalog.js`, Sidebar HR và Trang nhóm (`Tổ chức`):
  1. `Sơ đồ tổ chức và quản lý`
  2. `Phòng ban và đơn vị`
  3. `Chức vụ`
  4. `Nơi làm việc`
  5. `Danh mục ngân hàng`
- Giữ nguyên vị trí nhóm *Tổ chức* dưới *Trang nhóm* và trên *Nhân sự*, cùng F5, Back/Forward, bookmark/route cũ và phân quyền.

---

## 6. Kết quả kiểm thử sau lần sửa mã nguồn cuối (`tp_tpd_five_verify`)

- **Kiểm tra tĩnh:** `XML_OK=122`, `PY_COMPILE_OK=209`, strict ESM JS `ESM_FAIL_COUNT=0`, `ruff --select E9,F,B` `0` lỗi cú pháp/biến/import (`B018`/`B905` chỉ nằm ở dict `__manifest__.py` và `zip()` có sẵn).
- **Odoo unit & HTTP test suites (sau lần sửa cuối cùng):**
  - `--test-tags /tp_personal_tools,/tp_hr_workspace:TestIdentityOrg,/tp_hr_workspace:TestAvatarSyncAndOrgMenu,/tp_hr_workspace:TestOrgChart,/tp_hr_workspace:TestDepartmentOrder,/tp_hr_attendance:TestEntiImageSync`: **0 failed, 0 error(s) of 57 tests** (`tp_hr_attendance` 10, `tp_hr_workspace` 26, `tp_personal_tools` 33, `web` 6).
  - `--test-tags /tp_web_home,/tp_web_login,/tp_equipment`: **0 failed, 0 error(s) of 50 tests** (`tp_equipment` 13, `tp_web_home` 27, `tp_web_login` 22, `web` 6).
  - `--test-tags /tp_request:TestTpRequestWorkflow,/tp_request:TestTpRequestHttp,/tp_request:TestRequestBaseParityWave1,/tp_request:TestTpRequestAuditVersions`: **0 failed, 0 error(s) of 19 tests** (`tp_request` 27 tests).
  - *Ghi chú phạm vi chạy rộng hơn:* Khi chạy trọn bộ chưa lọc của `tp_hr_workspace`/`tp_hr_attendance`/`tp_request`, các test cũ không liên quan trong worktree báo lỗi sẵn do DB nhân bản đã dùng hết dải `TP001–TP999`, thiếu đường dẫn `../../frontend/node_modules/playwright` ở 3 bài test legacy hoặc ngày cứng `06/12/2026`.
- **Playwright E2E đa phiên & đa trình duyệt (Chromium `1255` + Microsoft Edge `msedge.exe`):**
  - Kết quả cả hai trình duyệt: **`PLAYWRIGHT_E2E_ALL_PASSED`** (`0` console error, `0` page error).
  - Bao phủ: Banner desktop/tablet/mobile (`1920`, `1366`, `768`, `390`, `360`, tràn ngang ≤ 2 px); Thứ tự Tổ chức Hub + Sidebar + F5/Back/Forward; Admin không có nhân sự đổi ảnh; `nv1` Tab 1 đổi Đỏ→Xanh nhanh liên tiếp, kiểm tra đồng bộ không reload sang `nv1` Tab 2 (Org Chart + Navbar + Footer + phục hồi lỗi `onerror`) & `nv2` Session B (Org Chart + Danh sách nhân viên + Bộ chọn Cá nhân `hr.employee.public` 16×16 ảnh thật); Bộ chọn 3 tab, khử trùng lặp 3 người, người chưa có tài khoản (`1`), cảnh báo sức chứa (`3 > 2`), Toàn thể công ty, Xem danh sách; Tạo/sửa/hủy phòng họp cập nhật Lịch làm việc phiên `nv2` live không reload; `CalendarEventDialog` & `TodoDetailDrawer` dùng `TpColleaguePicker` ảnh synced & kích thước ≤ 48 px; Bottom sheet mobile `360×780` hiển thị đục hoàn toàn, không xuyên nền.
  - Kiểm tra PostgreSQL sau E2E: `SELECT count(*) ... WHERE msg.model='calendar.event' OR subject ILIKE '%Họp E2E%'` = **`0`** hàng `mail_mail`.
- **Giới hạn thực tế:** Tác vụ thử nghiệm trên thiết bị di động vật lý chưa thực hiện trực tiếp (kiểm qua viewport 360/390 trên Chromium & Edge headless); quy trình gửi thử cuộc họp toàn công ty chỉ chạy trên `tp_tpd_five_verify` cô lập, không gửi thử nghiệm ra nhân sự thật trên Production.

## 7. Phạm vi kiểm chứng khi chốt phát hành (CHG-20261210-006 / CHG-20261210-007)

- Kết quả mục 6 là các lượt kiểm thử của bản gốc, không phải bộ test chạy lại trên Production. Lượt chốt phát hành kiểm source/SHA, migration DEV, bundle, backup, health, phiên bản module, token avatar, queue email và đối soát số bản ghi; không tạo nhân sự hoặc cuộc họp giả trên Production.
- Bản vá đã có `1cb12a45` chỉ nâng `tp_hr_workspace` lên `20.0.1.32.0` và chuyển migration khởi tạo token sang đường dẫn cùng phiên bản (logic chỉ ghi token đang trống giữ nguyên). DEV đã nâng thành công: health `200`, SHA `1cb12a45`, môi trường `dev-review`, HR installed `20.0.1.32.0`, token nhân viên `39/39`, neutralized=True. Toàn bộ mã runtime của gói `6a066c72` khớp DEV; khác biệt giữa hai SHA chỉ ở tài liệu.
- Đăng ký bộ chọn và popup tại [inventory PT-MEETSEL01/02](../ui/TP_TABLE_FILTER_INVENTORY.md). Autocomplete gọi 25 kết quả, backend chặn tối đa 50; tổng người dự do backend resolve toàn bộ. Popup xem trước tối đa 500 người, chưa kiểm tập lớn hơn 500; đây là giới hạn thực tế, không phải count bị cắt.
- Validation lưu Đặt phòng tái sử dụng `InlineErrors` + `saveError` của `room_booking.js` / `CalendarEventDialog` đã đăng ký trong [quy chuẩn validation](../ui/TP_FORM_VALIDATION_STANDARD.md); bộ chọn chỉ tính/xem tiêu chí và hiển thị lỗi nội tuyến, không tạo workflow lưu riêng. Banner/avatar/menu không tạo bảng hay form lưu mới.
- Nghiệm thu kỹ thuật, đánh giá giao diện/nghiệp vụ của người dùng và thử nghiệm thiết bị vật lý là các bằng chứng riêng. Không dùng biên nhận phát hành để thay chữ ký nghiệm thu nghiệp vụ.

## 8. Biên nhận phát hành Production `rel-20261210-003` (CHG-20261210-007)

- Kiểm tra kết thúc `2026-12-10T16:48:54+07:00`; `PRODUCTION RELEASED OK`, `RELEASE_003_EXIT=0`. SHA `6a066c72bbefd892b52c9c73407d43c70ddb9c5b`, image `tanphat-one-prod:rel-20261210-003` healthy; archive SHA-256 `F09454C1DF05259FAC17FDB6FF866EB4391669D15ED66FD69C758A65916F2AED`. Căn cứ phát hành `USER-STANDING-20261208-TPD-AUTO`, không gán tên người duyệt khác.
- Backup mới trước nâng cấp: `C:\TANPHAT-backups\prod-env\20261210T161609`, `created_utc=2026-12-10T09:16:58.4039189Z`, pause `41.4s`, dump `10672686` B, TOC `17413`; dump SHA-256 `28CC116BEDB8046D68BDBF9465FE6A4596F1BBCDF909A26DE06446DE64DA9426`; filestore SHA-256 `199ACFCE94551035433DBD92F0B31819A8AF5B420D1AA4DDC4915D0B8734666E`. Không copy dữ liệu DEV đè Production.
- `rel-20261210-002` (`7bb6981f`) đã dừng lệnh build có chủ đích trước khi đổi môi trường/image hoặc nâng cấp; không có biên nhận phát hành 002. Gói 003 tích hợp sẵn bản vá migration thay vì chạy khởi tạo token thủ công sau phát hành.

| Module được yêu cầu nâng cấp | Phiên bản installed sau phát hành |
| --- | --- |
| `tp_web_home` | `20.0.3.4.0` |
| `tp_web_login` | `20.0.2.4.3` |
| `tp_hr_workspace` | `20.0.1.32.0` |
| `tp_hr_attendance` | `20.0.5.2.0` |
| `tp_personal_tools` | `20.0.2.4.0` |
| `tp_equipment` | `20.0.1.7.8` |
| `tp_request` | `20.0.2.9.3` |

- SQL trước/sau (`hr_department|hr_employee|hr_work_location|res_users|res_company|tp_request|tp_hr_attendance_day|tp_hr_attendance_correction|calendar_event`) khớp: `10|45|2|33|1|31|1559|27|3`. Đây là đối soát số bản ghi, không thay một cuộc kiểm toán dữ liệu toàn hệ thống.
- Token avatar: `EMP_TOKENS|45|45|0` (tổng/có token/sai định dạng), `USER_PARTNER_TOKENS|33|33`. Không tạo/sửa ảnh thử hoặc cấp quyền tài khoản thật để kiểm chứng.
- `SCOPE_MAIL_QUEUED=0`, `ALL_CALENDAR_MAIL_QUEUED=0`, `SCOPE_EMAIL_ALARMS=0`; migration cuộc họp ghi `0 queued meeting emails cancelled`. Thông báo nội bộ đã có test nền ở mục 6; không gửi cuộc họp giả tới nhân sự thật trên Production.
- `tp_env.mode=production`, `database.is_neutralized` không bật; `/web/health` và `/dang-nhap` công khai `200`, `X-TP-Env=production`, `X-TP-Release=6a066c72`.
- CSS `/web/assets/516ba5f/web.assets_web.css`: `200`, `2377167` B, `tp-mpp` và `tp-home-banner-copy` có mặt. JS `/web/assets/be751d7/web.assets_web.js`: `200`, `15781415` B, đủ `tp_get_avatar_versions`, slogan và nút mời toàn công ty. Đã kiểm cả origin và public bằng HTTP, `PUBLIC_TPD_VERIFY_OK`; đây không phải lượt thao tác UI có đăng nhập trên Production.
- Bốn route ẩn danh `/app/trang-chu`, `/app/van-phong-so/dat-phong-hop`, `/app/ca-nhan/lich-lam-viec`, `/app/nhan-su/so-do-quan-ly` đều `303`. Menu XML trong DB: Sơ đồ `5`, Phòng ban `10`, Chức vụ `20`, Nơi làm việc `30`, Ngân hàng `60`. Log sau warm: `POST_ASSET_RUNTIME_ERRORS=0`.
- Chỉ đọc hạ tầng: VM `admin` `Running / Operating normally`, RAM `6442450944` B / `2` vCPU; uptime trước gói 003 `1d 00:41:56`, sau `1d 01:14:46`. Server 9router healthy, RestartCount `0`, StartedAt `2026-12-09T08:34:33.172599791Z`; laptop HTTP `307`. PostgreSQL và các container retail giữ StartedAt/RestartCount; ổ C còn `15.84 GB`. Không truy cập VM admin hoặc thay dịch vụ/mạng chung.
- Rollback ứng dụng: về `rel-20261210-001` theo runbook nếu cần và schema tương thích; backup trước 003 giữ nguyên. Khôi phục dữ liệu phải chụp trạng thái hiện tại, đối soát phát sinh và được xác nhận rõ theo runbook; không tự restore đè dữ liệu mới.
- Sau cổng này người dùng gửi thêm ảnh lỗi mất định dạng Bảng chấm công (`/app/cham-cong/bang-cong`); ghi riêng `ATT-BOARD-CSS-001` để kiểm/sửa tiếp. Biên nhận này xác nhận gói 5 hạng mục đã phát hành, không xác nhận mọi màn hình khác đều không có lỗi.
