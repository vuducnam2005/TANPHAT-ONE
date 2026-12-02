# ANN-UI-002 — Thiết kế lại Trung tâm Thông báo (đọc, soạn, người nhận, nhiều tệp)

Ngày: 02/12/2026. Kế thừa `tp_digital_office` (SYS-ANNOUNCE-001, DEC-073).
Không tạo module/DB/hệ thống lưu tệp thứ hai; giữ quyền admin gốc, admin ủy quyền,
sổ quyền phát, snapshot người nhận, phiên bản, realtime bus, chuông chung, KPI Trang chủ
và Biên bản họp trong cùng addon.

## 1. Nguyên tắc giao diện

- Dùng lại khung `tp-do-shell` (sidebar Văn phòng số, header Odoo), nền `#F4F7FB`,
  vùng nội dung trắng, chữ chính `#16345B`/`#0F172A`, chữ phụ `#475569` (≥ 4.5:1).
- Màu: xanh thương hiệu `#1766C0` cho thao tác chính và chưa đọc; cam `#C2410C`
  (nền `#FFF7ED`) cho Quan trọng (luôn kèm icon + nhãn); xanh lá `#15803D` cho
  đã xác nhận/hoàn tất; đỏ `#B91C1C` chỉ cho lỗi và thu hồi.
- Một bộ icon nét (stroke 2px, 24 grid) có `aria-label`/`title`.
- Không gradient, bóng chỉ 1px; danh sách là các hàng phân cách mảnh, không mỗi hàng
  một thẻ lớn. Không thêm biểu đồ trang trí.
- Animation 150–200 ms cho hover/focus, đổi tab, thêm/bỏ tệp, mở xem trước, đổi trạng thái
  tải; tắt khi `prefers-reduced-motion`. CSS chỉ nằm dưới `.tp-ann-shell`.

## 2. Màn hình A — Danh sách

```
Thông báo                                   [● 2 chưa đọc]  [+ Soạn thông báo]
Thông báo nội bộ từ ban điều hành và các phòng ban.
[Thông báo của tôi 2] [Đã gửi] [Quản lý toàn bộ] [Quyền phát]    ← chỉ hiện tab có quyền
[🔍 Tìm…] [Tất cả|Chưa đọc|Đã xem] [Xác nhận ▼] [⚙ Bộ lọc nâng cao (2)]
  └ panel: Nhóm · Mức độ · Người phát · Từ ngày · Đến ngày · Trạng thái
Đang lọc: [Quan trọng ×] [Từ 01/12 ×]  Xóa bộ lọc            3 thông báo
● Tiêu đề đậm (Quan trọng ⚠)                         02/12 21:07  [Chưa đọc]
  trích đoạn tối đa 2 dòng…
  Người phát · Đơn vị · Nhóm · 📎 4 tệp                [Cần xác nhận]
```

- Hàng chưa đọc: chấm xanh + nền `#F5F9FF` + tiêu đề 700; đã đọc giữ chữ đậm 600 màu
  chính (không giảm opacity). Thu hồi: nhãn đỏ “Đã thu hồi”, không làm mờ toàn hàng.
- Bộ lọc/phân trang/scroll lưu `sessionStorage`; quay lại từ chi tiết, F5, Back/Forward giữ nguyên.
- Không tự mở và đánh dấu đọc thông báo đầu tiên. Màn hình hẹp: hàng xếp dọc, chip
  trạng thái xuống dưới; danh sách và chi tiết là hai trang (không chia cột).
- Tab **Đã gửi / Quản lý toàn bộ** là bảng: Tiêu đề | Đối tượng | Thời gian phát |
  Tệp | Tiếp nhận (đã xem/tổng, xác nhận) | Trạng thái | Thao tác. Mobile chuyển thành
  hàng thẻ gọn. Tiêu đề chiếm cột rộng nhất, đối tượng rút gọn + “+N”.

## 3. Màn hình B — Soạn thông báo và đính kèm

Trang rộng (không popup). Desktop ≥ 1100 px: lưới 2/3 – 1/3, một vùng cuộn duy nhất
(trang); thanh thao tác dính đáy trong vùng main. Mobile: một cột, thanh thao tác ở cuối
form (không cố định đè bàn phím).

Cột chính: Tiêu đề * · Nhóm · Nội dung * (toolbar B / I / U / danh sách / số / liên kết
an toàn, editor ≥ 260 px, chữ 15 px, line-height 1.6; dán từ Word được làm sạch về
thẻ cho phép, server lọc lại bằng `sanitize_announcement_content`) · **Tài liệu đính kèm**.

Cột phụ: Người phát/đơn vị (hệ thống xác định) · Người nhận (Cá nhân / Phòng ban /
Toàn công ty) với tìm theo tên, mã NV, phòng ban; chip bỏ chọn; số người nhận hợp lệ;
“Xem danh sách người nhận”; cảnh báo nhân sự không nhận được (chưa có/không hợp lệ
tài khoản) · Mức độ · Yêu cầu xác nhận + hạn.

Thanh thao tác: trạng thái lưu trung thực (Chưa lưu / Đang lưu… / Đã lưu nháp HH:MM /
Còn N tệp chưa tải) · Lưu nháp · Xem trước · **Phát thông báo**. Cảnh báo rời trang
(`beforeunload` + chuyển màn trong app) khi còn thay đổi hoặc tệp chưa lưu.

### Tài liệu đính kèm

```
Tài liệu đính kèm                                    3 tệp · 12,4 MB / 100 MB
┌───────────────────────────────────────────────────────────────┐
│  📎  Kéo thả tệp vào đây hoặc  [Chọn tệp]                        │
│  PDF, Word, Excel, PowerPoint, ảnh PNG/JPG/WebP và tệp văn phòng │
│  khác · tối đa 20 MB/tệp · 20 tệp · 100 MB/thông báo             │
└───────────────────────────────────────────────────────────────┘
[PDF] Quy-dinh-an-toan…-2026.pdf   PDF · 1,2 MB   ✓ Đã tải lên   [Xem] [Bỏ]
[W ]  Biên bản họp…cuối cùng.docx  Word · 32 KB   ▓▓▓▓░ 64 %      [Hủy]
[🖼]  So-do-mat-bang.png (thumb)   Ảnh · 2,1 MB   Chờ tải         [Bỏ]
[X ]  Bang-luong.xlsx              Excel · 21 MB  ⚠ Vượt 20 MB    [Bỏ]
```

- Chọn/kéo nhiều tệp, nhiều đợt; tệp mới **cộng thêm** vào hàng đợi.
- Trạng thái: Chờ tải · Đang tải (phần trăm thật từ `xhr.upload.onprogress`, nếu trình
  duyệt không báo tổng thì chỉ ghi “Đang tải…”) · Đã tải lên · Tải thất bại (lý do + Thử lại)
  · Đã hủy. Lỗi hiện ngay trên dòng tệp: vượt 20 MB, rỗng, định dạng bị chặn, mất kết
  nối, hết quyền. Một tệp lỗi không ảnh hưởng tệp khác.
- Tên dài: cắt giữa, giữ đuôi (`Biên bản họp…cuối cùng.docx`), `title` = tên đầy đủ.
- Icon riêng PDF / Word / Excel / PowerPoint / ảnh (thumbnail) / tệp nén / khác.
- Trùng tên+dung lượng trong hàng đợi: cảnh báo trên dòng, không ghi đè; server báo trùng
  nội dung (checksum) với tệp đã đính kèm — chỉ cảnh báo, người dùng tự bỏ.
- Chọn tệp trước khi có tiêu đề/nội dung: tệp nằm ở hàng đợi “Chờ tải — sẽ tải khi
  lưu nháp”; không báo lỗi. Khi đủ điều kiện, “Lưu nháp” hoặc “Phát” lưu đúng bản nháp
  (idempotent bằng `draft_token`) rồi tải tệp vào bản nháp đó. Bản nháp đã có `id`: tệp
  tải ngay khi chọn. Tối đa 2 tải đồng thời.

### Luồng Phát

1. Kiểm tra tiêu đề, nội dung, người nhận, hạn xác nhận (client + server).
2. Chặn nếu còn tệp Chờ/Đang tải mà không tải được, hoặc tệp lỗi chưa Thử lại/Bỏ.
3. Lưu nháp (cùng `draft_token`) → tải hết tệp còn chờ → nếu lỗi dừng tại đây.
4. `tp_announcement_publish_check`: server xác minh tệp thuộc đúng bản nháp, còn dữ liệu,
   số lượng/tổng dung lượng, quyền phát hiện hành; trả tóm tắt người nhận + danh sách tệp.
5. Hộp xác nhận: “Phát tới N người · K tệp (tên)”; cảnh báo người không nhận được.
6. `action_publish(publish_token, expected_signature, expected_attachment_ids)`; lệch người
   nhận → hiện danh sách mới và xác nhận lại; lệch tệp → chặn, báo tệp nào.
7. Chỉ sau phản hồi thành công mới báo “Đã phát”, mở chi tiết ở tab Đã gửi. Mất phản hồi:
   gửi lại cùng `publish_token` (server trả `already_published`, không tạo trùng).

Tải lại sau mất kết nối: trước khi gửi lại tệp, hỏi server `tp_announcement_upload_status`
theo `upload_key`; nếu tệp đã có thì đánh dấu Đã tải lên, không tạo bản thứ hai.

## 4. Màn hình C — Đọc chi tiết

```
← Thông báo                                         [Cập nhật phiên bản] [Thu hồi]
⚠ Quan trọng  · Quy định / Chính sách · TBNB-2026-0472 · v2
Tiêu đề lớn 24–26 px
TB Người phát · Phòng … · 02/12/2026 21:07 · Phiên bản 2 (cập nhật 03/12)
────────────────────────────────────────────────
Nội dung (max-width 72ch, 16 px, line-height 1.6)
────────────────────────────────────────────────
Tài liệu đính kèm (4)
[PDF] Quy-dinh…pdf  1,2 MB   [Xem trước] [Tải xuống]    ← lưới 2 cột desktop, 1 cột mobile
[W]   Biên bản…docx 32 KB    Chưa hỗ trợ xem trước · [Tải xuống]
────────────────────────────────────────────────
[✓ Xác nhận đã đọc phiên bản v2]   hạn 10/12 17:00
```

- PDF: trình xem PDF.js nội bộ của Odoo (`/web/static/lib/pdfjs`), cuộn/phóng to qua
  `FileViewer`; ảnh: lightbox `FileViewer` (phóng to/xoay). Word/Excel/PowerPoint/khác:
  ghi rõ “Chưa hỗ trợ xem trước — tải xuống để mở”, không mở khung trắng, không gửi ra
  dịch vụ xem tệp bên ngoài. Đóng xem trước giữ nguyên vị trí cuộn.
- Nút Tải xuống là thẻ `<a download>` riêng, không lồng trong vùng bấm của hàng.
- Người gửi/admin: thêm khối Theo dõi tiếp nhận (lọc chưa xem/đã xem/chưa xác nhận, thời
  điểm), Lịch sử phiên bản (tệp từng phiên bản), Nhật ký.

## 5. Màn hình D — Đã gửi, người nhận, quyền phát

- Bảng đã gửi/quản lý như mục 2; thao tác Xem · Sửa nháp · Phát (nháp) · Thu hồi.
- **Cập nhật phiên bản**: tiêu đề, nội dung (cùng editor), lý do; tệp hiện có là danh
  sách có công tắc Giữ / Bỏ ở bản mới; vùng thêm tệp mới dùng cùng hộp tải (staging
  theo đúng thông báo). Bản cũ giữ bản sao tệp trong lịch sử phiên bản.
- **Quyền phát**: dải trạng thái có số (Tất cả / Hiệu lực / Chưa đến / Hết hạn / Thu hồi)
  thay thẻ KPI; bảng Người được cấp | Phạm vi | Phòng ban | Hiệu lực | Trạng thái | Thao
  tác; ghi chú “Quyền phát thông báo không phải quyền quản trị (admin)”. Form cấp quyền:
  chọn người có tìm kiếm, phạm vi dạng ô chọn có mô tả, phòng ban dạng chip, hiệu lực.

## 6. Giới hạn tệp (một nguồn — backend)

| Giới hạn | Giá trị | Nơi áp |
| --- | --- | --- |
| Dung lượng/tệp | 20 MB | client trước khi tải; route `max_content_length` 21 MB; đọc luồng tối đa 20 MB + 1 byte |
| Số tệp/thông báo | 20 | upload, revise, publish |
| Tổng/thông báo | 100 MB | upload, revise, publish |
| Odoo request mặc định | 128 MiB | lớn hơn giới hạn tuyến; Cloudflare 100 MB/request không bị chạm |

Định dạng: theo chính sách hiện hành (chặn HTML/SVG/XML/script/tệp thực thi). MIME xác
định lại từ nội dung (`guess_mimetype`), không tin MIME/đuôi client; đuôi PDF/ảnh/OOXML
mà nội dung không khớp bị từ chối. Ảnh lưu nguyên bản (`image_no_postprocess`), không resize.
Chỉ PDF/PNG/JPEG/WebP/GIF được phục vụ inline; còn lại `attachment` + `nosniff`.

## 7. Bảo mật

- Upload/tải/xem/xóa nháp/phát kiểm quyền ở backend (`_tp_can_manage`, quyền phát live).
- Tải qua route riêng chỉ khi tệp **đang** thuộc thông báo (`attachment_ids`) hoặc thuộc
  phiên bản; tệp đã bỏ được xóa bản ghi (filestore GC Odoo tự giữ tệp khi phiên bản
  khác còn tham chiếu). `/web/content` đi qua `_inaccessible_comodel_records`.
- Staging phiên bản gắn `tp_ann_stage_id` + người tải; chỉ đúng thông báo/người đó dùng.
- Thu hồi: người nhận thường không xem/tải tệp (kể cả tệp phiên bản cũ).
- Bus chỉ mang loại sự kiện, ID, phiên bản, trạng thái.

## 8. Ghi chú triển khai (khác hoặc bổ sung so với bản thiết kế)

- **Không chia đôi danh sách/chi tiết** trên desktop: danh sách và chi tiết là hai trang
  có URL riêng (`/app/van-phong-so/thong-bao`, `/thong-bao/<id>`, `/thong-bao/tao-moi`),
  tránh tự mở thông báo đầu tiên và giữ Back/Forward tự nhiên.
- **Đồng bộ URL** qua `props.updateActionState({resId})` của client action (không tự
  `router.pushState` lần đầu): action service đưa `resId` vào URL nên F5 tại
  `/tao-moi` hoặc `/<id>` mở lại đúng màn. Back/Forward do web client gọi
  `loadRouterState()` (mount lại), không bắt `ROUTE_CHANGE` riêng — tránh hai hộp hỏi.
- **Rời trang**: `useSetupAction({beforeLeave, beforeUnload})`; hủy rời trang trả URL về
  đúng màn đang soạn. Bản nháp đang soạn được nhớ theo phiên (`sessionStorage`) để F5
  tại `/tao-moi` mở lại đúng bản nháp.
- **Không lồng template literal** trong JS: bộ rút gọn asset của Odoo (`rjsmin`) xử lý sai
  chuỗi lồng và làm mất khoảng trắng trong thông điệp.
- Bộ tải dùng `XMLHttpRequest` tới `/tp_digital_office/upload_attachment` (CSRF), tối đa 2
  luồng; `upload_key` theo tệp, `draft_token` theo bản nháp, `publish_token` theo lần phát.
  Server trả số người nhận và số tệp thật để thông báo thành công không dựa vào số dự kiến.
