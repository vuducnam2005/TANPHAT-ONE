# ANN-ADMIN-003 — Nghiệm thu: thanh bên Thông báo, sửa cuộn chuột, quản trị chỉ Admin gốc

Phạm vi: `custom_addons/tp_digital_office` `20.0.2.1.0 → 20.0.2.2.0`. Quyết định: [DEC-075](../DECISIONS.md).
Triển khai và rollback: [runbook](../../ops/runbooks/ANN_ADMIN_003_DEPLOY_AND_ROLLBACK.md).

Mọi kiểm thử dưới đây chạy trên DB thử cục bộ `tp_tanphat_test` (`:18079`). Dùng tài khoản giả `annx.*`, phòng ban giả "Phòng Thử nghiệm TB A/B (ANN-ADMIN-003)" và tệp giả. Không phát tới nhân viên thật, không cấp hay thu quyền của người thật. DB thử được khôi phục từ bản dump trước kiểm thử.

## 1. Thanh bên và trang

| Nhóm | Mục (URL `?muc=`) | Ai thấy | Badge |
| --- | --- | --- | --- |
| Thông báo | `+ Soạn thông báo` | Người có quyền phát (Admin gốc, người được cấp, Admin ủy quyền còn quyền phát của mình) | — |
| Hộp thư | Thông báo nhận (`nhan`) · Cần xác nhận (`can-xac-nhan`) | Mọi nhân viên | Chưa đọc · Chờ xác nhận (đỏ khi có quá hạn) |
| Phát thông báo | Bản nháp (`ban-nhap`) · Đã phát (`da-phat`) | Người có quyền phát, hoặc người đã mất quyền nhưng còn lịch sử (chỉ đọc) | Số bản nháp |
| Quản trị | Toàn bộ thông báo (`toan-bo`) · Quyền phát thông báo (`quyen-phat`) · Nhật ký quản trị (`nhat-ky`) | **Chỉ Admin gốc** | Số mục cần tiếp quản |
| Liên quan | Biên bản họp · Về trang chủ | Mọi nhân viên | — |

Hành vi thanh bên:

- Nhóm rỗng thì ẩn.
- Mục đang mở được tô sáng và có `aria-current`.
- Máy tính:
  - Thanh bên hiện đầy đủ, thu gọn được thành rail.
  - Trạng thái thu gọn được ghi nhớ (`tp_do_ann.prefs.v1`).
  - Ở chế độ rail có tooltip và badge nhỏ.
- Tablet (768–1199 px): thanh bên dạng rail, mở rộng thành ngăn kéo.
- Di động (< 768 px):
  - Thanh menu dính đầu trang, có ngăn kéo với backdrop.
  - Esc đóng ngăn kéo và trả focus về nút menu; Tab bị giữ trong ngăn kéo.
- Không bao giờ có hai thanh bên.
- Menu người dùng nằm ở chân thanh bên. Tab ngang và menu người dùng của navbar bị ẩn bằng `body:has(.tp-ann-shell)`.

Các trang:

- **Thông báo nhận:** tab Tất cả / Chưa đọc / Đã xem.
- **Cần xác nhận:** tab Chờ / Quá hạn / Đã xác nhận.
- **Bản nháp:** Tiếp tục soạn / Xem trước / Xóa nháp.
- **Đã phát:** tab Tất cả / Đang hiệu lực / Đã thu hồi / Đã thay thế; cột Tiếp nhận ghi "Đã xem X/Y" và "Đã xác nhận X/Y".
- **Toàn bộ:** tab Tất cả / Đang hiệu lực / Bản nháp / Đã thu hồi / Cần tiếp quản; có cột Người phát và nút Tiếp quản.
- **Quyền phát:**
  - Cột: Người được cấp, Phạm vi, Phòng ban, Hiệu lực, Người cấp, Trạng thái.
  - Thao tác: Sửa phạm vi (bắt buộc Lý do thay đổi), Gia hạn (chỉ quyền có hạn; bắt buộc lý do), Thu hồi (bắt buộc lý do), Lịch sử.
- **Nhật ký quản trị:** chỉ đọc; lọc người thực hiện, hành động, khoảng ngày.
- **Chi tiết:**
  - Thứ tự hiển thị: Tiêu đề → người phát/thời gian → nội dung → tài liệu → xác nhận.
  - Người phát và Admin gốc thấy thêm tab Nội dung / Người nhận / Lịch sử & phiên bản.

Trạng thái rỗng được phân biệt rõ: chưa có dữ liệu / đã đọc hết / không khớp bộ lọc / không có quyền / lỗi tải (có nút Tải lại).

## 2. Ma trận quyền (đã kiểm)

| Vai trò (tài khoản giả) | Thanh bên | `toan-bo` / `quyen-phat` / `nhat-ky` qua URL | RPC trực tiếp (`call_kw`) |
| --- | --- | --- | --- |
| Admin gốc `annx.sysadmin` | Đủ 5 nhóm | Mở được, có dữ liệu (32 thông báo, 2 quyền, 30 dòng nhật ký) | `list_data(mode=all)` OK, `admin_log` OK |
| Admin ủy quyền `annx.deleg` | Không có nhóm Quản trị | Trạng thái "Bạn không có quyền xem mục này" | `list_data(all)`, `admin_log`, `tp_save_announcement_grant({})` → **AccessError**; `search_read` sổ quyền → `[]`; chỉ đếm được 2 thông báo của chính mình |
| Người được cấp `annx.sender` | Soạn · Hộp thư · Phát thông báo | Không có quyền | `list_data(all)`, `admin_log`, `save_grant` → **AccessError**; chỉ đọc được quyền của chính mình (id 16) |
| Người vừa bị thu quyền `annx.lost` | Hộp thư · Phát thông báo (chỉ đọc) | Không có quyền | Cảnh báo "Bạn hiện không có quyền phát thông báo… (chỉ đọc)" |
| Nhân viên `annx.recv1` | Hộp thư · Liên quan | Không có quyền (kể cả `ban-nhap`, `da-phat`) | `list_data(all)`, `admin_log`, `save_grant` → **AccessError** |

Odoo `tp_digital_office`: **`0 failed, 0 error(s) of 27 tests`**. Trong đó `tests/test_announcement_admin.py` có 10 test:

- tách quyền gốc/ủy quyền;
- chặn RPC quản trị, kể cả payload rỗng và lịch sử quyền;
- chặn đọc thông báo riêng của người khác;
- giữ quyền phát của Admin ủy quyền;
- Admin gốc đọc được tất cả, nhưng hộp thư vẫn riêng từng người;
- can thiệp có lý do và ghi log;
- tiếp quản bản nháp của người mất quyền;
- sổ quyền ghi log và bắt buộc lý do;
- tab và quá hạn xác nhận;
- phạm vi của người được cấp.

Luồng giao diện đã kiểm (Playwright, 1366×768, không lỗi console):

| Luồng | Kết quả |
| --- | --- |
| Soạn: bố cục 2/3–1/3 | `main 697 px`, `side 349 px`, hai cột cùng hàng |
| Rời trang soạn khi chưa lưu | Hộp xác nhận "Rời trang soạn thông báo?". Chọn Ở lại → vẫn ở trang soạn. Chọn Rời → về `?muc=da-phat` |
| F5 / Back / Forward | F5 giữ `?muc=da-phat`. Mở chi tiết `/thong-bao/498?muc=da-phat`. Back về danh sách, Forward về chi tiết |
| Chi tiết của người phát | 3 tab: Nội dung · Người nhận (2) · Lịch sử & phiên bản |
| Tiếp quản bản nháp (Admin gốc) | Thiếu lý do → báo lỗi. Có lý do → mở trang soạn "Sửa bản nháp"; Nhật ký ghi "Tiếp quản bản nháp" |
| Can thiệp thông báo của Admin ủy quyền | Cảnh báo "…với quyền Admin hệ thống" và nút "Can thiệp: phiên bản mới" / "Can thiệp: thu hồi" |
| Sửa phạm vi quyền | Thiếu "Lý do thay đổi" → báo lỗi. Có lý do → lưu |
| Gia hạn quyền | Thiếu lý do → báo lỗi. Có lý do → hiệu lực "Đến 30/06/2028 17:00". Lịch sử quyền có 2 mục |
| Hộp thoại | Mở là focus vào ô đầu. Esc đóng; Tab giữ trong hộp; đóng xong trả focus về nút đã mở |

## 3. Bằng chứng cuộn bằng con lăn chuột thật

**Trước khi sửa** (`page.mouse.wheel` 6×400 px trên danh sách, 1366×768): ảnh trước và sau khi lăn trùng nhau (SHA-256 `80bc33264d6c756a…` cho cả hai). Không có phần tử nào cuộn được. Nguyên nhân: `.o_action_manager` là `overflow:hidden`, còn shell cũ dùng `min-height: calc(100vh - 48px)` nên cao theo nội dung.

**Sau khi sửa** (`scroll_matrix.cjs`, Chromium, lăn chuột thật):

- Mỗi ô ghi `scrollTop` của `main.tp-ann-main` theo dạng trước→sau / mức tối đa.
- 5 lần lăn × 400 px. Riêng chi tiết là 6 lần.
- Danh sách và chi tiết đo bằng tài khoản `annx.recv1`; chi tiết dùng thông báo dài #496. Bảng rộng đo bằng `annx.sysadmin` ở mục Toàn bộ.
- Zoom 125/150 % được giả lập bằng khung nhìn CSS 1093×614 và 911×512 với `deviceScaleFactor` 1,25 và 1,5.

| Khung nhìn | Danh sách | Chi tiết dài | Bảng rộng (Toàn bộ) | Ngăn kéo di động | `window.scrollY` | Vùng cuộn |
| --- | --- | --- | --- | --- | --- | --- |
| 360 | 0→2000 / 2326 | 0→2400 / 5933 | 0→2000 / 5090 | main 0→0, Esc đóng, focus về nút menu | 0 | `tp-ann-main` |
| 390 | 0→2000 / 2202 | 0→2400 / 5769 | 0→2000 / 4986 | main 0→0, Esc đóng, focus về nút menu | 0 | `tp-ann-main` |
| 768 | 0→1008 / 1008 | 0→2400 / 3540 | 0→861 / 861 | — | 0 | `tp-ann-main` |
| 1024 | 0→1136 / 1136 | 0→2400 / 3549 | 0→1117 / 1117 | — | 0 | `tp-ann-main` |
| 1366 | 0→1142 / 1142 | 0→2400 / 3555 | 0→1123 / 1123 | — | 0 | `tp-ann-main` |
| 1440 | 0→1010 / 1010 | 0→2400 / 3459 | 0→991 / 991 | — | 0 | `tp-ann-main` |
| 1366 @125 % | 0→1290 / 1290 | 0→2400 / 3703 | 0→1271 / 1271 | — | 0 | `tp-ann-main` |
| 1366 @150 % | 0→1392 / 1392 | 0→2400 / 3823 | 0→1373 / 1373 | — | 0 | `tp-ann-main` |

Ghi chú:

- Lăn chuột trên bảng rộng (bảng có cuộn ngang riêng) vẫn cuộn trang dọc.
- Thanh bên của Admin gốc có thể là vùng cuộn thứ hai (`tp-ann-sb-nav`) khi màn hình thấp; điều này đúng thiết kế.
- Không có listener wheel toàn cục, không `body overflow !important`, không chặn wheel/touchmove.

## 4. Không ảnh hưởng module khác

- CSS mới nằm dưới `.tp-ann-shell` hoặc `body:has(.tp-ann-shell)`. Biên bản họp vẫn dùng `.tp-do-shell` và quy tắc navbar cũ trong `tp_web_home`.
- Không sửa Request, Nhân sự, Kho, Chấm công. Không sửa `odoo/`, `addons/`.
- Hồi quy `tp_digital_office` + `tp_admin_delegation` + `tp_web_home` (chuông/KPI): `0 failed, 0 error(s) of 91 tests`, xem `CHANGELOG` CHG-20261203-007.
- Playwright kiểm chéo (1366×768, Admin gốc thử nghiệm, DB test đã khôi phục sau đó):

  | Trang | `.tp-ann-shell` | Menu người dùng | Lỗi console |
  |---|---|---|---|
  | `/app/van-phong-so/bien-ban-hop` | 0 | hiện | 0 |
  | `/app/de-nghi/tong-quan` | 0 | theo thiết kế riêng của Đề nghị | 0 |
  | `/app/nhan-su/nhan-vien` | 0 | hiện | 0 |
  | `/app/thiet-bi/phieu-nhap-kho` | 0 | hiện | 0 |
  | `/app/cham-cong/tong-quan` | 0 | theo thiết kế riêng của Chấm công | 0 |
  | `/app/khkd/san-luong` | 0 | hiện | 0 |

  Đề nghị và Chấm công vẫn cuộn bằng con lăn như trước. Từ Thông báo bấm "Biên bản họp" ở thanh bên: shell Thông báo gỡ khỏi DOM, navbar và menu người dùng hiện lại; Back quay về `?muc=nhan`.

## 5. Chưa kiểm hoặc giới hạn

- Zoom trình duyệt thật 125/150 % được giả lập bằng `deviceScaleFactor`, không phải thao tác Ctrl+/− trên Chrome của người dùng.
- Trình đọc màn hình (NVDA/VoiceOver) chưa kiểm thủ công; đã kiểm `aria-current`, `role=dialog`, `aria-modal` và giữ focus.
- Trên server thật chỉ kiểm bằng tài khoản Admin gốc hiện có và giao dịch ORM hoàn tác. Không tạo tài khoản giả trên `tp_tanphat_dev`.
