# ASYNC-LIFECYCLE-001 — Vòng đời async và hồi quy TPD Holding

Task nhận 10/12/2026; kiểm sang ngày 11/12 theo Asia/Saigon. Change `CHG-20261211-001`. Người dùng cho phép phiên chính trực tiếp sửa và triển khai. Trạng thái: DEPLOYED rel-20261211-002; yêu cầu kiểm thử bổ sung IN_PROGRESS.

## Baseline và nguyên nhân

- DEV source `700611a6`; main/Production `97bef045` / `rel-20261210-004`; runtime DEV origin `8079` là `51c90c80`. Public `tpone.tadic.vn` cũng đang trỏ Production, nên không dùng domain này cho QA writes. Không đổi ingress trong task.
- Thông tin asset `f87ad9d`, thời gian 10/12 16:30:33 lấy từ văn bản người dùng; không có ảnh gốc trong attachment và không gán nó cho release hiện tại. Browser baseline cô lập source cùng `custom_addons` với Production dùng bundle `95d994a`.
- Core `addons/bus/static/src/services/bus_plugin.js` dùng `subscribeFnToWrapper.set(callback, wrapper)`. Subscribe trả hàm unsubscribe đúng contract, nhưng callback chung cho nhiều topic bị ghi đè. Unsubscribe topic A lấy wrapper B, xóa map; unsubscribe B không còn wrapper. Hai listener cũ còn sống. Calendar bus handler tạo `_calReloadTimer` sau cleanup; timer gọi `reloadCurrentView → model.load → updateData → loadFilters → fetchFilters → ORM.searchRead`, useService từ scope đã hủy trả rejection. 20 điều hướng + delay 450 ms + bus tái hiện 121 console error và 121 unhandled rejection.
- `CalendarModel`, `AttendeeCalendarModel`, activity, Google và Microsoft calendar có override/patch kế thừa thật; frame tên giống nhau không chứng minh patch đăng ký lặp. Giữ nguyên core Odoo.

## Finding và xử lý

| ID | Mức độ | Bằng chứng / ảnh hưởng | Kết quả |
| --- | --- | --- | --- |
| CAL-01 | Cao | Bus callback reference bị ghi đè; điều hướng rồi notification gọi model của component chết, đúng stack lỗi người dùng | Callback riêng từng topic, destroy cleanup, model/entry guards chỉ trong view custom |
| BUS-02 | Vừa | Cùng mẫu ở room board, Home (4 topic), HR overview, trang nhóm (3 topic), Công của tôi | Mỗi subscribe một callback identity; regression kiểm gỡ listener thực |
| ASYNC-03 | Vừa | Room refresh đang chờ tiếp tục loadMine; callback saved/deleted giữ cha đã đóng; picker finally sửa state sau destroy trước mount | useScope + onWillDestroy + kiểm sau await, dọn timer/listener/callback; không bỏ bảo vệ useService |
| RACE-04 | Vừa | Kết quả tìm kiếm đến trong debounce, conflict/slot cũ, room edit, mine/roster/company options đến sai thứ tự | Sequence mất hiệu lực ngay khi input/phạm vi/form đổi; giữ kết quả mới, không tự gửi lại ghi |
| LIVE-05 | Vừa | Home/Request nghe connect/reconnect, core thực phát BUS:CONNECT/BUS:RECONNECT; Request destroy bỏ sót reconnect handlers/late counts | Đúng tên event, cleanup reference, bỏ counts sau destroy; test badge count 1→7 khi reconnect, late 99 bị bỏ |
| ERR-06 | Thấp | Picker nuốt lỗi thành danh sách trống; bootstrap/deadlines/popover che lỗi tải đang hoạt động | Giữ dữ liệu đã biết, hiển thị lỗi thật qua inline error; không handler lỗi toàn cục, không lọc chuỗi destroyed |

Hai lỗi fixture mở rộng đã được sửa và kiểm lại; không phải lỗi quyền/ảnh trên runtime Production. Không còn blocker kỹ thuật đã xác minh cho gói JS này ở local.

## Phạm vi file

- `tp_personal_tools/static/src/calendar/{personal_calendar_view,calendar_event_dialog,calendar_popover}.js`: lifecycle controller/model/renderer/dialog, lỗi tải, callback cha và conflict/search generation.
- `room_booking/room_booking.js`: bus, poll, visibility/online/pageshow/focus/reconnect, refresh sau await, check/debounce/focus/form/mine generation; không replay booking.
- `shared/{colleague_picker,meeting_participant_picker}.js`, `colleague_picker.xml`: trước mount, async/finally, kết quả cũ và inline lỗi tải.
- `tp_web_home/static/src/{home/home_launcher,navigation/nav_page}.js`, `tp_hr_workspace/static/src/overview/overview.js`, `tp_hr_attendance/static/src/mine.js`: listener references/lifecycle; `tp_request/static/src/realtime/request_live.js`: reconnect/counts/teardown.
- 5 manifest version. Không đổi model/security/API/schema, không sửa core. Tiêu chí bộ lọc và validation nghiệp vụ không đổi; không thêm bảng/màn hình.

## Kiểm chứng thực chạy

- `scripts/tests/test_async_lifecycle.cjs`: phương thức component thật được transpile; dùng subscribe/unsubscribe đọc trực tiếp core và EventTarget có đếm listener. Deferred promises kiểm service calls/state/callback và đáp án cũ, không chỉ assert cờ của implementation. Trên source baseline **14/14 FAIL**, cùng harness trên bản sửa **14/14 PASS**; có thêm ca Request reconnect/late counts.
- Playwright `scripts/tests/test_async_lifecycle_browser.cjs`: hai credential/context QA riêng trên DB `tp_tanphat_test`, 20 điều hướng/calendar-room mỗi context (350 ms response delay), bus lúc điều hướng; listener riêng calendar/room về 0 khi về Home; đổi Ngày/Tháng/Danh sách/Tuần rồi rời trang; nhập tìm kiếm, mở/đóng form và tìm colleague; 3 tab người tham dự; offline/online/BUS:RECONNECT/visibility/focus/pageshow; 360/390/768/1440; Back/Forward/deep link/F5. Không lưu meeting, reconnect không gửi write. 21 lượt module/role, 0 lỗi ứng dụng; 2 console resource ERR_INTERNET_DISCONNECTED do injected offline được lưu riêng, không sửa error handler của ứng dụng.
- Module smoke: Home; HR overview; sơ đồ tổ chức; danh sách nhân viên; tổng quan/bảng công/Công của tôi; tổng quan/yêu cầu của tôi; thông báo; việc cá nhân; kho thiết bị. Tài khoản thường chỉ vào các màn được phân quyền. Các addon API/bridge/security không có màn riêng được kiểm qua backend và scan, không dựng menu giả.
- Odoo `/tp_personal_tools` trên local test: exit 0, **0 failed / 0 error(s) of 27 tests**; bao gồm privacy, attendee không sửa/xóa, một event/calendar-room, conflict/cancel/idempotency, timezone/recurrence và task permissions. Cảnh báo GC filestore local `PermissionError` đã có trong log; không coi chúng là test nghiệp vụ fail hoặc sửa quyền toàn bộ filestore để né cảnh báo.
- Upgrade 4 module local đầu tiên exit 0; bản cuối thêm Request sẽ được kiểm trên DEV. Backend bổ sung personal tools + Request workflow: **0 failed / 0 errors of 37 tests**, exit 0. Concurrency hai cursor/transaction: **5/5**, 0 overlapping confirmed, cleanup 6 event + 2 room. Log `backend-final.log` / `concurrency.log`.
- JS syntax, 5 manifest AST, XML picker, ruff E9/F cho hai test HR và `git diff --check`: PASS; workflow finish/check thực hiện trước commit.
- Mở rộng Home/ENTI/Identity/Avatar ban đầu `1 failed, 1 error of 42`: test Identity giả định DB đang Production trong khi test DB là DEV; fixture avatar hardcode TP901/902 đã retired. Sửa **test fixture**, không đổi policy/backend: chọn mã hợp lệ chưa retired trong công ty QA mới (không xóa audit hoặc vượt dải mã), đặt rõ mode Production trong test kiểm hai mode. Chạy lại Identity+Avatar: **0 failed / 0 errors of 16 tests**, exit 0 (`identity-verified.log`). Home/ENTI không có test failure trong lượt mở rộng; không gộp các lượt thành một báo cáo all-suite xanh giả.
- Lượt UI cuối trên local trước hai sửa reconnect/roster nhỏ; **source cuối đã được kiểm lại trên DEV 3047176b** như biên nhận bên dưới.

## Rà soát toàn addon và giới hạn

Scan source hiện tại của 26 addon Production: 190 JS, 60 setTimeout, 4 setInterval, 77 addEventListener, 32 subscribe, 22 vị trí orm.silent, 247 finally; số đếm là inventory sau sửa, không chứng minh mọi vị trí có lỗi. Đã lần theo contract bus, service bảo vệ, các caller lịch/room/picker và các listener trùng reference; đọc phạm vi service global Request/Identity, cache preference thiết bị (key DB+user), session và các workspace chính. Source reporting/KD đang dở ở workspace chính không được đưa vào audit release hoặc gói phát hành.

Đây là review nguồn + smoke/hồi quy, chưa là thử mọi business action trên 26 addon, thiết bị di động vật lý hoặc nghiệm thu nghiệp vụ. Không thử khóa/xóa tài khoản thật, gửi thông báo/cuộc họp toàn công ty, sửa giờ công/phiếu thật. Avatar realtime, badge/attendance không đổi backend; kết quả backend bổ sung phải được ghi riêng. Hai context không thay mọi race giữa logout/login trên cùng tab. Không tuyên bố hệ thống hết lỗi 100%.

Bằng chứng nhạy cảm ở worktree `.local/async-lifecycle/`: before-unit*.log, before-result.json (stack), after-result.json, source-audit.json, regression/result.json, ảnh desktop/mobile, role-*-trace.zip, log Odoo/concurrency. Không commit credential, cookie, trace hoặc dữ liệu doanh nghiệp.

## DEV / Production / bảo vệ hạ tầng

- Source commit dev `3047176b03260391ca6c96e2ba3dd6bb97c50d60` đã push; DEV origin 8079 healthy `dev-review` / `3047176b`, 5 module upgrade đạt. DEV browser 21 cases / 2 contexts / 20 điều hướng mỗi context, 0 lỗi ứng dụng, 2 injected offline resource errors riêng. 360/390/768/1440 + trace, UI modules như local. Không lưu meeting hoặc replay write. Script DEV là bản riêng của test đã commit, chỉ thay timeout khởi tạo 45→180 s và load→DOMContentLoaded sau cold GET 90,5 s; giữ lỗi timeout đầu trong log.
- DEV ban đầu 0 phòng; tạo một phòng QA-LIFECYCLE-20261211 làm fixture cho kiểm form. Lượt thiếu fixture đã ghi lỗi disabled button, không gọi đó là lỗi ứng dụng. Cleanup room (chỉ khi 0 event liên kết) và hai actor QA bắt buộc; không tạo fixture Production.
- Public baseline asset `/web/assets/f87ad9d/web.assets_web.min.js` GET 200 / 10 734 622 bytes; marker callback dùng chung true, custom model mới false. Đây là đối chiếu thực tế với asset trong thông tin lỗi.
- Main candidate runtime source bằng dev 3047176b; doc/handoff hashes được ghi lại trên từng nhánh vì policy docs lịch sử khác nhau, không sửa JSON tay hoặc báo checker trước đó là PASS. Tag dự kiến rel-20261211-001. Backup/release/public hậu kiểm/cleanup: PENDING.

Căn cứ phát hành: USER-STANDING-20261208-TPD-AUTO. Chỉ upgrade/recreate app Odoo liên quan; không restore DEV sang Production. Rollback dự kiến app-only về rel-20261210-004 do không đổi schema; nếu cần restore dữ liệu phải theo runbook và phê duyệt riêng.

Preflight server chỉ đọc: VM admin Running / Operating normally, 6 GiB/2 vCPU; Enti/ServerWatchdog và TPD-ENTI-Autostart đang chạy; tp-9router StartedAt 2026-12-09T08:34:33.172599791Z / RestartCount 0; local 9router HTTP 200. Không truy cập VM/C:\VMs\admin; không reboot/restart host/Docker Desktop/WSL/Hyper-V/mạng chung. Postflight PENDING.

Trình duyệt Cốc Cốc hiện có bị công cụ Computer Use chặn vì chưa hỗ trợ URL policy trên browser Windows này; đã dừng phiên Computer Use. Các kiểm browser trên test/DEV dùng Playwright riêng; không mạo nhận đã thao tác UI Production đang đăng nhập.

## Correction CHG-20261211-003 trước phát hành

Ca bổ sung tái hiện: pending selection preview → mở roster → đóng roster → preview trả lời. Với generation dùng chung, callback cập nhật parent bị bỏ (actual 0, expected 1). Tách _rosterSeq độc lập, chặn response theo cả roster epoch và selection epoch; đóng roster không vô hiệu hóa lựa chọn. Bản tp_personal_tools 20.0.2.4.2: 15/15 lifecycle tests PASS, trước sửa ca mới FAIL (roster-before.log). Không đổi backend/quyền/ghi dữ liệu.

rel-20261211-001 / bb985f2a **NOT_RELEASED**: dừng đúng docker.exe build PID 17100 theo command line đã xác minh, release exit 1 trước release-manifest / module upgrade / image switch. Production vẫn rel-20261210-004 / 97bef045 healthy. Backup 001 prod-env/20261211T003902 (dump 10 707 511, TOC 17 427, SHA C29992A550FF8A6EA5A2515686BB9953FD5AF55FE6559151E19B12AE28329A65; filestore 2BB2BBFE7B827125338FAD2E99BE427A7BD1666EB4C76404637ABEBA7B28985E), pause 36.17s; không dùng để bỏ backup lần mới. Giữ tag/build để truy vết. Final tag dự kiến rel-20261211-002 sau DEV source cuối; mục chuẩn bị tag 001 ở trên là lịch sử, không là release receipt.

## Final package CHG-20261211-004

- Source cuối DEV `255fea6e5188f32cdd96e0922ff7a02814636054`, tp_personal_tools 20.0.2.4.2, health 200 / dev-review. Deferred lifecycle **15/15 PASS**; source cuối browser focused hai QA contexts, **20 lần lịch↔phòng/context** với latency/bus, mode/search/dialog/3 tab picker/offline/reconnect, 390/1440: **0 lỗi ứng dụng**. Forced offline resource errors vẫn lưu riêng. Result/ảnh ở `.local/async-lifecycle/dev-final-focused/`; trace broad ở `dev-regression/`. Lượt focused đầu bị ngắt trước khi xuất kết quả, không được ghi PASS; retry không ghi trace để giữ bộ thu bằng chứng gọn, giữ nguyên assertion.
- Bộ broad **21 module/role cases** + 360/390/768/1440 + F5/deep link/Back/Forward đã đạt trên 3047176b; correction chỉ đổi generation của roster picker, không đổi các module còn lại. Không trình bày lượt focused như chạy lại mọi nghiệp vụ.
- Gói main có runtime source và scripts bằng DEV 255fea6e, khác SHA do lịch sử branch/tài liệu seal; test source checksum/diff và 15 lifecycle tests được kiểm lại trên gói main. Tag final rel-20261211-002, 001 NOT_RELEASED; backup mới bắt buộc. Release receipt PENDING.

## Biên nhận CHG-20261211-005

**CHG-20261211-005 — ASYNC-LIFECYCLE-001 — rel-20261211-002 DEPLOYED; kiểm thử bổ sung booking/calendar IN_PROGRESS.**

- Production thực tế: `rel-20261211-002` / `33de02653488c49338016e2507f964f8f530bf37`, căn cứ `USER-STANDING-20261208-TPD-AUTO`. Public/origin health 200; asset `/web/assets/31e5951/web.assets_web.min.js` GET 200, 10 749 012 bytes, có model guard và `_rosterSeq`, không còn subscribe callback chung. Tag 001 NOT_RELEASED.
- Backup `C:\TANPHAT-backups\prod-env\20261211T005836`: dump 10 708 031 bytes / 17 427 TOC, SHA256 `BB129904F511BBBAA971D38D78B4C3BF2EF95AD2EDB0E3A966D14FD4A277CCA2`; filestore `EBDF41DA930AD51A987E95FE3490B81854C0967BA68888A7182EAEAB4A68F0BC`; kiểm hash độc lập đạt. Image rollback rel-20261210-004 còn.
- Postflight: nhân viên/users/request/event = 45/33/32/4; chấm công trước 10/12 = 1520/932/771/6560.44, MD5 `ff1ddfd061374d4527da37ee4fea0022`, khớp preflight; meeting mail 0, Production QA actor 0. Năm version đúng gói; log ERROR/CRITICAL 0. ORM read-only room board/calendar smoke đạt; chưa là nghiệm thu UI Production đã đăng nhập.
- VM admin Running/Operating normally, 6 GiB/2 vCPU; ENTI 16080, ServerWatchdog 1812 và autostart Running. Server tp-9router giữ StartedAt 09/12 08:34:33Z/restart 0; local router 20128 PID 24196. Chỉ đọc trạng thái, không can thiệp hạ tầng bảo vệ. QA actors test/DEV đã inactive, phòng QA DEV đã xóa sau kiểm.
- Yêu cầu bổ sung giữ task mở: kiểm ghi/sửa/hủy thực, participant/email, các race độc lập, >=30 điều hướng có delay 0.5–3s, lỗi mạng và tài nguyên, 360/390/tablet/1366/1920. [Sổ lỗi và coverage](demo/MEETING_CALENDAR_002_ISSUE_LEDGER.md). Nghi vấn token write_date chỉ chính xác đến giây đang chờ tái hiện, chưa gọi là lỗi Production đã xác minh.
- Next action: tái sử dụng test_room_booking/test_meeting_participants_and_email/concurrency trên DB test chuẩn; bổ sung ca còn thiếu, walkthrough QA và sửa finding có bằng chứng. Không tạo lịch hay thông báo thử trên Production.
