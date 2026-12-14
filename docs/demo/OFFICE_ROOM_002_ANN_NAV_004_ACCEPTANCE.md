# Nghiệm thu ANN-NAV-004 + OFFICE-ROOM-002 (CHG-20261209-005)

Phạm vi: **Văn phòng số › Thông báo** chuyển điều hướng ngang vào thanh bên nhóm, và **Đặt phòng họp** hoàn chỉnh trên `tp.meeting.room` + `calendar.event` (không tạo model đặt phòng mới).

Module: `tp_personal_tools 20.0.2.3.0`, `tp_digital_office 20.0.2.4.0`, `tp_web_home` (`nav_catalog.js`), `tp_branding` (route/registry), `tp_hr_workspace` (chỉ `static/src/sidebar/group_sidebar.js`).

## 1. Thông báo trong thanh bên “Văn phòng số”

| Mục con | Tab trong trang | Ai thấy |
|---|---|---|
| Thông báo nhận | Tất cả thông báo của tôi · Chưa đọc · Cần xác nhận · Quá hạn xác nhận · Đã xác nhận · Đã xem (số đếm thật) | Mọi nhân viên nội bộ |
| Thông báo đã tạo | Bản nháp · Đã phát · Đang hiệu lực · Đã thu hồi · Đã thay thế; nút **Soạn thông báo** | Người có quyền phát (`show_publish_group`) |
| Toàn bộ thông báo | Tất cả · Đang hiệu lực · Bản nháp · Đã thu hồi · Cần tiếp quản | Admin thông báo (Admin gốc/Admin hệ thống — `is_announcement_admin`) |
| Quản trị thông báo | Quyền phát thông báo · Nhật ký quản trị | Chỉ Admin gốc/Admin hệ thống; backend kiểm lại (`can_manage_grants`/`can_view_audit`) |

- Thanh điều hướng ngang cũ đã bỏ; trang dùng một dải tab (`role=tablist`, phím ←/→/Home/End).
- Mục bị ẩn chỉ là trình bày: URL trực tiếp (`?muc=quyen-phat`) với người không có quyền hiện trang “không có quyền”, mọi RPC vẫn kiểm trên server.
- Nhóm thu gọn mặc định khi vào từ ô ứng dụng; URL trực tiếp/F5/Back/Forward mở đúng nhánh và đánh dấu `aria-current`. Hiệu ứng 180 ms, tắt khi `prefers-reduced-motion`; nút nhóm có `aria-expanded` + `aria-controls`.
- Liên kết chuông (`/app/van-phong-so/thong-bao/<id>`) mở chi tiết, nhánh “Thông báo nhận” sáng kèm số chưa đọc.
- Đang soạn mà bấm mục khác: hộp “Rời trang soạn thông báo?” (chỉ khi thật sự chuyển trang).
- Mobile: ngăn kéo tự đóng sau khi chọn mục.
- **Lỗi cuộn:** `.tp-ann-tabs` chỉ khai báo `overflow-x: auto` nên `overflow-y` thành `auto`; viền tab `-1px` khiến dải tab cuộn dọc 1–2px và “nuốt” con lăn/vuốt — trang không cuộn khi con trỏ nằm trên dải tab. Sửa đúng gốc bằng `overflow-y: hidden` (cùng cho bảng `.tp-ann-table-wrap`, dải tab/ô lưới đặt phòng), dải tab trang gắn `data-tp-hscroll` (quy tắc HR-SCROLL-001).

## 2. Đặt phòng họp (`/app/van-phong-so/dat-phong-hop`)

- Bảng ngày: phòng × giờ, lọc địa điểm/sức chứa, ô trống bấm để đặt, khối đã đặt, vạch giờ hiện tại, chú thích, lịch của tôi được đánh dấu, lịch riêng tư người khác chỉ hiện “Khung giờ bận” (không lộ tiêu đề/người tổ chức/người dự). Mobile: danh sách theo phòng với các đoạn trống/bận.
- “Lịch đã đặt của tôi”: Sắp tới / Đã qua / Đã hủy; Sửa, Hủy (lưu lịch sử, báo người dự).
- Form: thời lượng 30 phút / 1 giờ / 1 giờ 30 / 2 giờ / Tùy chỉnh; “Kết thúc lúc …” tự tính (qua nửa đêm ghi ngày); gợi ý giờ/phòng khác khi trùng.
- Quy tắc trùng (mọi đường ghi: create, write, copy, lặp lại, đổi phòng/giờ, cả ngày): `existing.start < proposed.end AND existing.end > proposed.start`; khóa `SELECT … FOR UPDATE` + tăng phiên bản phòng trong cùng giao dịch, giao dịch chờ khóa bị `SerializationFailure` và được Odoo thử lại trên snapshot mới → trả lỗi nghiệp vụ, không bao giờ tạo hai lịch chồng.
- Realtime: bus `tp_personal_tools/room_booking_updated` (gửi sau commit) + thăm dò 20 s; trạng thái mất mạng và tự tải lại.
- **Sửa thêm:** tiêu đề lịch *công khai* của người khác bị hiện “Bận” khi trên bảng có lịch riêng tư — `_fetch_query` gốc của calendar ghi “Busy/Bận” vào cache dùng chung của giao dịch. Nay các trường cần đọc được nạp bằng superuser trong một truy vấn trước khi kiểm quyền (`_tp_sudo_prefetch`), áp dụng cho bảng phòng, thông báo trùng, kiểm phòng trống và cảnh báo trùng lịch.

## 3. Kiểm chứng local (`tp_tanphat_test`, 127.0.0.1:18079)

- `py_compile`, `ET.parse`, `node --check`, `git diff --check` PASS; `ruff` file mới sạch, file cũ không tăng lỗi so với `HEAD`.
- `-u tp_personal_tools,tp_digital_office,tp_web_home,tp_branding` + `--test-tags /tp_personal_tools,/tp_digital_office,/tp_web_home,/tp_branding`: **111/116 subtest PASS**; 2 test `tp_branding.TestBrandingHttp` (5 subtest) lỗi do tiền tố tiêu đề `[DEV/REVIEW]` của môi trường test local trên route HR — có sẵn, không thuộc phạm vi (file test và `env_info.py` không đổi).
- `TestRoomBooking` 11/11 (gồm `test_11` hồi quy tiêu đề công khai — xác nhận FAIL khi bỏ bản sửa), `TestPersonalToolsSuite` 13/13, `TestNavGroups` PASS; `scripts/tests/*.mjs` 10/10.
- **Đồng thời 2 kết nối thật** (`scripts/tests/room_booking_concurrency.py`, hai cursor/hai luồng, giữ khóa 1.5 s): cùng phòng cùng giờ ×3, chồng một phần, khác phòng → đúng 1 thành công/1 bị từ chối (khác phòng: 2 thành công), `overlapping_confirmed_after_commit = 0`.
- **Giao diện (Playwright Chromium headless)** — vai trò: người nhận, người phát (được cấp quyền), Admin ủy quyền, Admin gốc/hệ thống; khung 360, 390, 768, 1366, 1920:
  - sidebar đúng quyền từng vai trò, F5/Back/Forward giữ trang, URL cấm hiện trang không có quyền, thu/mở `aria-expanded`, cảnh báo nháp chưa lưu, ngăn kéo mobile tự đóng, không tràn ngang;
  - cuộn: con lăn ở tiêu đề/dải tab/danh sách đều cuộn `.tp-ann-main`; vuốt cảm ứng (CDP touch) trên dải tab và danh sách cuộn 285px;
  - đặt phòng: hai người cùng mở form cùng khung giờ → người thứ hai nhận thông báo trùng, giữ dữ liệu đã nhập + gợi ý; người khác thấy lịch mới sau 0,7 s và thấy lịch hủy biến mất sau 0,6 s; mất mạng hiện cảnh báo và tự phục hồi; lịch riêng tư không lộ tiêu đề.
  - Bằng chứng: `.local/office-room-002/ui-final/` (ảnh + `qa_ui_results_*.json`, `qa_rt_results.json`), không đưa vào Git.

## 4. Giới hạn đã biết

- Cảm ứng mới kiểm bằng sự kiện chạm giả lập (CDP), chưa kiểm trên thiết bị thật.
- “Admin hệ thống” trong phân quyền thông báo là Admin gốc (`tp_admin_delegation.group_original_admin`, ANN-ADMIN-003); `base.group_system` hay Admin ủy quyền không có trang Toàn bộ/Quản trị.

## 5. DEV/REVIEW & Production

- DEV/REVIEW `002c4063`: `deploy-dev` OK, test đồng thời 2 kết nối 5/5, bundle `0` lỗi.
- Production `rel-20261209-003` (`9cf6c8e3`): `PRODUCTION RELEASED OK` sau một lần bị Windows Update khởi động lại máy chủ giữa chừng; backup `C:\TANPHAT-backups\prod-env\20261209T153511`; health `200`, log `0` lỗi sau nâng cấp — biên nhận đầy đủ: CHG-20261209-006 trong [CHANGELOG](../CHANGELOG.md).
- Chưa kiểm tra giao diện đăng nhập trên Production bằng tài khoản thật (không dùng tài khoản thật để thử); Production chưa có phòng họp nào.
