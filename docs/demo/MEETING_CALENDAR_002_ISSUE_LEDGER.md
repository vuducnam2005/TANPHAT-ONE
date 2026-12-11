# MEETING-CALENDAR-002 — Sổ lỗi và coverage bổ sung

Ngày 11/12/2026, Asia/Saigon. IN_PROGRESS. Phạm vi theo văn bản bổ sung của người dùng; QA writes chỉ trên DB test/DEV biệt lập. Production hiện rel-20261211-002 / 33de0265. Technical verification, nghiệm thu nghiệp vụ và UI Production được ghi riêng.

## Sổ lỗi đã xác minh

| ID / mức | Màn hình, bước tái hiện | Mong đợi / thực tế, nguyên nhân | File/hàm, bản sửa | Test/bằng chứng | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| CAL-01 / P1 | Calendar↔room, bus trong khi điều hướng, 20 lượt có delay | Không gọi model chết / callback chung ghi đè wrapper của BusPlugin, cleanup bỏ sót, bus tái tạo timer gọi fetchFilters | calendar view/model, callback identity riêng và scope guards | Bản trước 121 console errors + 121 rejection đúng stack; regression 15/15; DEV 2 context 20 lượt/context | FIXED, Production 002; chưa authenticated UI Production |
| BUS-02 / P1 | Bus sau đóng room/Home/HR/nav/attendance | Listener phải dọn / cùng callback nhiều topic | Mỗi topic callback riêng, onWillDestroy | Actual core subscribe/unsubscribe + listener count và DEV browser | FIXED, Production 002 |
| ASYNC-03 / P1 | Đóng view/dialog trước await hoặc trước mount | Không gọi service/state/callback hết hiệu lực / continuation chưa chặn | Scope guards tại entry/await/catch/finally, cleanup timer/dialog | Deferred tests + DEV browser | FIXED, Production 002 |
| RACE-04 / P2 | Đổi tìm kiếm/ngày/phòng/form trước response | Kết quả mới giữ nguyên / epoch không mất hiệu lực ngay khi đổi | Form/search/slot/mine/selection epochs | Deferred stale-response tests, browser open/cancel | FIXED, Production 002; write walkthrough mở rộng pending |
| LIVE-05 / P2 | Reconnect Home/Request | Refresh count / tên event sai và handler chưa dọn | BUS:CONNECT/BUS:RECONNECT, cleanup/count epoch | Count 1→7, late 99 bỏ qua | FIXED, Production 002 |
| ERR-06 / P2 | Picker/bootstrap/popover tải lỗi | Hiện lỗi tải / catch biến lỗi thành rỗng | Inline error và giữ dữ liệu đã biết | Deferred failure paths | FIXED, Production 002; fault browser mở rộng pending |
| ROSTER-07 / P2 | Selection preview đang chờ → mở/đóng roster → response | Parent nhận selection / epoch dùng chung bỏ callback | meeting_participant_picker.js, `_rosterSeq` | Trước fail 0/1 callback, sau 15/15 PASS | FIXED trước Production 002 |

Nghi vấn đang kiểm: optimistic token write_date bị cắt phần microsecond ở save/cancel/form/card. Chưa kết luận có mất cập nhật; cần regression bằng transaction độc lập. Lỗi fixture mã nhân viên retired và test giả định môi trường đã nêu riêng trong acceptance, không phải lỗi runtime Production.

## Coverage bắt buộc

PASS dưới đây chỉ áp dụng bằng chứng ghi cụ thể. PENDING không đồng nghĩa lỗi.

| Nhóm / thao tác nhìn thấy | Bằng chứng hiện có | Phần còn phải kiểm |
| --- | --- | --- |
| Mở Home/sidebar/direct URL, Back/Forward/F5; ngày/mode/search | Broad smoke 21 module/role, DEV 3047176b; focused 255fea6e | Nút sidebar thực, chọn ngày trước/sau/today, room filters, midnight |
| Room board/mine, phòng trống/nhiều phòng/qua ngày, loading/error | Backend room tests 27 tổng personal tools; smoke room form | UI QA dataset nhiều phòng/sự kiện, lọc/empty/error, reload |
| Đặt phòng/nút ô trống, prefill, tiêu đề/giờ/thời lượng/nội dung | Open/cancel smoke, backend validation/idempotency | Ghi thật QA, double submit, tính giờ kết thúc, thiếu/sai trường |
| Đóng form dirty, X/Hủy/Escape/điều hướng | Smoke clean cancel; deferred teardown | Dirty confirmation, giữ nội dung sau lỗi |
| Phòng ban/Cá nhân/Toàn công ty/mixed, dedup/roster/count | 3 tab smoke và deferred stale generation | Reuse participant/email tests; accountless/inactive/same name/foreign; UI chọn/bỏ/roster |
| Sửa đổi phòng/ngày/giờ/người, cancel edit/cancel booking/reopen | Backend self-edit/cancel/privacy | UI writes + stale edit/cancel; cùng event room/calendar |
| Quản lý phòng list/add/edit/archive, validation, quyền | Source room ACL và test | UI admin/staff, popup pending, bảo vệ lịch khi archive/delete |
| Overlap exact/head/tail/cover/inside/adjacent/different room | test_room_booking + 5 two-cursor book/book cases PASS trước đó | Chạy lại suite; race edit/book, cancel/book, edit/edit độc lập |
| Privacy, invitee RPC denied, foreign IDs | Backend personal tools suite PASS trước đó | Participant/email suite và race thất bại không phát notification/roster |
| Không email, inbox đúng người và một event | Source policy + tests có sẵn | Chạy participant/email suite hiện tại, đối soát before/after QA |
| Delay 0.5–3s, out-of-order, timeout/offline save, 403/409/5xx | Deferred tests; browser 350ms/offline/reconnect read-only | Browser faults khi ghi, backend saved/response lost rồi retry đúng token |
| >=30 navigations, request/timer/listener/memory | 20/context, listener về 0 trên DEV; baseline lỗi tái hiện | 30+ mỗi context, timer/request counts/heap có GC, hai tài khoản |
| 360/390/tablet/1366/1920, focus/scroll/long names | 360/390/768/1440 smoke/ảnh | 1366/1920 + QA long dataset, popup/dropdown/drawer/timeline |
| Production health/asset/log/data/backup/protected services | Postflight 002 PASS, read-only ORM PASS | Authenticated public UI gây lỗi; không dùng health thay nghiệm thu |

## Bằng chứng

Artifacts nhạy cảm ở worktree `.local/async-lifecycle/`, không commit cookie/login/trace/dump. Release/postflight logs, prod asset proof và checksum được nêu tại [acceptance](ASYNC_LIFECYCLE_001_ACCEPTANCE.md). Hai thời điểm báo lỗi người dùng: 10/12/2026 16:30:33 và 16:37:12, cùng asset f87ad9d của release cũ 97bef045 đã GET đối chiếu; không quy lỗi cho cache.
