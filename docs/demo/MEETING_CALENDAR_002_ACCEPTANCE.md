# MEETING-CALENDAR-002 — Kiểm toàn quy trình và bản sửa bổ sung

Ngày 11/12/2026, Asia/Saigon. Người dùng cho phép trực tiếp sửa và triển khai. Căn cứ phát hành `USER-STANDING-20261208-TPD-AUTO`. **CHG-20261211-008 — local QA VERIFIED (backend 38/38, concurrency 10/10, lifecycle 24/24, browser V12 18/18 exit 0). DEV/Production: xem mục Phát hành.** Không coi health 200 là nghiệm thu UI.

## Phạm vi và kết quả đã xác minh

- Bản sửa lifecycle ban đầu đã phát hành `rel-20261211-002 / 33de0265`; nguyên nhân callback bus và chuỗi `reloadCurrentView → model.load → fetchFilters → ORM.searchRead` của scope chết tại [biên nhận ban đầu](ASYNC_LIFECYCLE_001_ACCEPTANCE.md). Public asset cũ `f87ad9d` thực thuộc release `97bef045`, không quy lỗi cho cache. Hai thời điểm báo lỗi: 10/12 16:30:33 và 16:37:12.
- Gói bổ sung: `tp_personal_tools 20.0.2.4.3`, `tp_hr_workspace 20.0.1.32.4` (32.3 đã được CHG-20261211-006 dùng song song, nên nâng tiếp). Token phiên bản giữ microsecond; chặn sửa lịch đã hủy, cancel lặp không notify lại; fingerprint create gồm đầy đủ event/roster, legacy token đọc lại event cũ, summary replay lấy dữ liệu thật và chặn event đã bỏ phòng.
- Form/room directory có epoch riêng cho response/catch/finally; kết quả cũ không đóng form mới hoặc mở lại directory đã đóng. Derived duration/end và binding form cập nhật đúng với thay đổi nhanh. Picker không chặn prop commit khi đợi RPC và không gọi preview cho phòng cũ.
- Timeout XHR được giới hạn 20s và chuyển về lỗi core RPC trong transport cục bộ, giữ nguyên scoped ORM guard. Không sửa core/global RPC; không dùng unscoped ORM hoặc tự phát lại write. Mất response sau commit giữ token cho thao tác retry rõ ràng, không giả định abort = rollback. Nút đọc lại khả dụng dùng cơ chế available-offline native; nút ghi vẫn được native offline guard bảo vệ.
- Native Calendar của nhân viên có hồ sơ HR không còn prefetch 3 metadata ảnh riêng tư. Chỉ đổi `prefetch=False`, không mở ACL hoặc thêm field vào public profile. Quyền organizer/invitee/company/privacy giữ nguyên.

## Bằng chứng kiểm thử

| Kiểm | Kết quả thực chạy | Giới hạn |
| --- | --- | --- |
| Odoo personal tools + Avatar/Org class | `meeting-backend-38-final.log`: **38, 0 failed/error**, gồm participant/email, overlap/adjacency, privacy, no side effects khi save fail, legacy/full replay, cancel retry, worklocation và metadata denied | DB local test, fixture transaction rollback; không là UI Production |
| Hai kết nối độc lập | `concurrency-v10.log` chạy lại trên source cuối: **10/10**, 0 overlap confirmed, cleanup 10 events/2 rooms; book/book, edit/book, cancel/book, edit/edit và stale edit/cancel cùng giây | Same-second dùng timestamp transaction kiểm soát để tái hiện xác định |
| Lifecycle/transport | **24/24** (thêm 2 ca KeepLast thật: trước sửa 2/2 FAIL, sau PASS); trước đó `lifecycle-22-final.log` / `rpc-timeout-unit2.log` 22/22, dùng component thật, core bus/RPC/protectMethod thật, deferred promises và XHR events | Self-review kỹ thuật, không gọi independent audit |
| Browser V2 | 2 account/context, **30 transitions mỗi context**, delay 500/1500/3000ms, bus; listener/timer về 0 ở Home, node ổn định sau warmup | Source trước correction CALC/props/timeout; final DEV phải chạy lại |
| Browser V7 | 14 nhóm thao tác đạt, 0 app errors, 7 injected resource errors riêng; có 360/390/768/1366/1920, form/roster scroll/focus, company 23, private và overnight | Ca cancel cuối chọn nhầm tên chứa cùng chuỗi trong test; không ghi toàn lượt PASS |
| Browser V8 | Mine >10 rows: trạng thái/pagination/không trùng trang/show on board đạt; tới ca timeout | Native offline guard giữ retry button disabled; V9 dùng read-only native available-offline đúng scope |
| Browser V9 | 14/15 nhóm đạt; **FAIL** "tạo từ Lịch làm việc": event đã lưu nhưng dialog giữ busy 30s | Lỗi thật CAL-SAVE-18 (KeepLast), không phải harness |
| Browser V10 | Cùng FAIL | Server test chưa restart nên bundle cũ, không có bản sửa; không tính là bằng chứng của bản sửa |
| Browser V11 | 17/18; ca Calendar **PASS** sau bản sửa; ca hủy FAIL do assertion so tiêu đề kèm khoảng trắng của icon | Lỗi harness, sửa bằng `.trim()` |
| Browser V12 cuối | **`MEETING_BROWSER_OK 18`, exit 0, 18/18**, 0 app errors, 7 injected resource errors | Bundle `58eff23` xác minh có bản sửa; DB `tp_tanphat_test` |
| Static | Ruff E9/F, manifest AST, XML, JS harness và diff-check đạt | Chạy lại sau thay đổi cuối trước seal |

Không gộp các lượt trước sửa có FAIL thành một báo cáo xanh. Một số failure là lỗi harness đã xác định (chờ filter, route pattern, selector title hoặc click nút native-disabled); lỗi CALC thực đã được tách rõ qua probe riêng sau 30s. Chi tiết từng lỗi và bước tái hiện: [sổ lỗi riêng](MEETING_CALENDAR_002_ISSUE_LEDGER.md).

## Inventory nút và thao tác

| Khu vực | Nút/thao tác thực tế | Coverage |
| --- | --- | --- |
| Header | Phòng họp (admin), Đặt phòng | Form/directory, system vs staff |
| Lịch phòng | Ngày trước/sau, Hôm nay, chọn ngày; địa điểm/sức chứa/Xóa lọc | V7; không có control lọc phòng riêng ngoài chọn phòng trong form |
| Timeline/mobile | Ô trống, block bận/riêng tư, card mobile | Prefill ngày/phòng/giờ; private mask; overnight; viewport snapshots |
| My bookings | Sắp tới/Đã qua/Đã hủy, Trang trước/sau, Xem trên lịch phòng | V8 pagination trên 14 seed events; edit/cancel dùng cùng backend/form với board |
| Chi tiết | X, Mở Lịch làm việc, Sửa, Hủy lịch họp | Shared event ID, edit/reopen; final cancel selector được hiệu đính |
| Form | Title, room/date/time; presets 30/60/90/120, custom giờ/phút; notes/privacy/reminder | 60/90/120/custom, giờ kết thúc/overnight, missing validation; reminder policy qua backend. Không thay rule bắt buộc |
| Đóng form | X, Escape, Hủy bỏ; giữ nhập/bỏ nội dung | Dirty confirmation, giữ nội dung sau conflict/errors, epoch late callbacks |
| Người tham dự | Phòng ban/Cá nhân/Toàn công ty; chọn/bỏ/chips/roster/search/Xóa chọn | Dedup, cùng tên khác mã/phòng, accountless, inactive/foreign excluded; company save 23 active staff |
| Xung đột/lỗi | Suggestion cùng/khác phòng; Kiểm tra lại; lỗi tải/reconnect | Suggestion đang kiểm lại ở V9; timeout real-core/probe; no automatic write replay |
| Danh mục phòng | Thêm/Sửa/Quay lại/Lưu/X/active checkbox; name/code/location/capacity/equipment | V7 add/edit/validation/archive, Back xóa lỗi form cũ; history delete guard qua backend |
| Calendar | Ngày/Tuần/Tháng/Danh sách/search; mở/create/dialog/X/Hủy | Broad regression ban đầu + final V9 thêm Calendar→room write; không coi open/cancel là full write acceptance |

## Dữ liệu và môi trường

QA writes dùng `tp_tanphat_test`; fixture riêng có 2 công ty QA, 24 nhân viên trong công ty chính (23 active), 1 foreign employee, 14 phòng ban chính, 2 phòng active + 1 inactive, 14 seed events cho pagination. Hai account QA thuộc phạm vi công ty fixture; không chọn nhân viên thật từ bản sao công ty khác. Có fixture cùng tên/khác tài khoản, accountless và inactive; email/notification được kiểm bằng backend và record counts. Không có meeting hoặc QA account trên Production do task này tạo.

Cleanup toàn fixture local/DEV và đối soát trước/sau: **PENDING**. Artifact riêng ở worktree `.local/async-lifecycle/`: logs, screenshots desktop/mobile, trace, JSON kết quả và credential fixture (không commit). Đã xem ảnh desktop sau sửa end 14:30 và mobile 360 roster; avatar compact, không tràn document.

## Phát hành và giới hạn

DEV origin thật `8079`; cả domain TPD và `tpone.tadic.vn` có thể trỏ Production, không dùng domain review để QA write khi chưa xác minh route. New DEV/release SHA, backup, tag mới, rollback image, public asset/log/data/protected-service postflight: **PENDING**. Không reuse tag002; Production mới nhất quan sát là tag003/e2f65a25 của đợt đổi nhãn org riêng.

Đã quan sát biến động hạ tầng ngoài các lệnh của phiên: uptime VM admin và StartedAt 9router/ENTI đổi sau 07:31Z; chỉ ghi dữ kiện, không quy người/nguyên nhân. Phiên này không reboot host hoặc restart Docker Desktop/WSL/Hyper-V/9router, không truy cập VM hay `C:\VMs\admin`. Cần baseline mới trước/sau release bổ sung.

Authenticated UI Production chưa kiểm được: Computer Use dừng vì URL policy chưa hỗ trợ Cốc Cốc trên Windows. Không dùng health/ORM smoke làm thay thế UI acceptance. Browser emulation không thay kiểm máy/điện thoại vật lý; các addon ngoài phạm vi vẫn ở mức source review/smoke như biên nhận ban đầu. Business acceptance thuộc người dùng.
