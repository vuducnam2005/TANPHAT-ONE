# EQUIP-REDESIGN-001 — Thiết kế lại toàn bộ module Kho thiết bị (`tp_equipment`)

Ngày lập: 16/12/2026  
Phạm vi: `custom_addons/tp_equipment` (kèm cầu nối tương thích `tp_branding`, `tp_enterprise_ops`)  
Nền tảng: Odoo 20 native UI + OWL 3 + QWeb + SCSS (không xây frontend độc lập, không sửa core Odoo)

---

## 1. Kết quả khảo sát bản đang chạy (Production & DEV)

### 1.1. Dữ liệu thật đối soát (chỉ đọc ngày 16/12/2026)

| Chỉ số | Production (`tp_tanphat_dev`) | DEV/REVIEW (`tp_tanphat_review`) | Ý nghĩa thiết kế |
|---|---:|---:|---|
| Phiên bản `tp_equipment` | `20.0.1.7.9` | `20.0.1.7.9` | Khớp phiên bản |
| Thiết bị đang quản lý (`active`) | **57** (0 nháp, 0 ngừng quản lý) | **55** (54 vật lý) | Bảng & bộ đếm phải khớp từng bản ghi |
| Giao nhân viên / dùng chung / ở kho | 27 nhân viên · 21 vị trí/dùng chung · **9 ở kho** | 27 nhân viên · 20 vị trí/dùng chung · **7 ở kho** | Phải tách rõ `Đang sử dụng (cá nhân + dùng chung)` với `Trong kho` |
| Khả dụng `available` vs `check` trong kho | **0** `available` · **9** `check` (`tp_verification='source'`) | **0** `available` · **7** `check` | **Tuyệt đối không đánh đồng 9 máy "ở kho" là "sẵn sàng cấp phát"** |
| Phiếu bàn giao (`tp.equipment.move`) | 63 (57 `opening`, 3 `assign`, 3 `return`) | 57 (55 `opening`, 1 `assign`, 1 `return`) | Biểu đồ biến động dùng dữ liệu thật, không bịa |
| Đề xuất kho (`tp.equipment.proposal`) | 1 (`DX-00001`, 5 dòng, Nháp) | 1 (`DX-00001`) | Phải hợp nhất hiển thị cùng `tp.request` thiết bị |
| Đề nghị thiết bị (`tp.request`) | 2 (`DN-202611-0001`, `DN-202611-0004`) | 2 | Giữ 1 luồng phê duyệt duy nhất từ `tp_request` |
| Sửa chữa (`maintenance.request`) / Kiểm kê / Phiếu nhập | 0 / 0 / 0 | 0 / 0 / 0 | Trạng thái rỗng (empty state) phải gọn, rõ tiếng Việt |
| Đợt nhập nguồn & dòng chờ bổ sung | 2 đợt · **9 dòng chờ bổ sung** | 2 đợt · **9 dòng chờ bổ sung** | Đưa 9 dòng chờ vào mục **Đối chiếu dữ liệu** |
| Giá trị mua xác nhận / Ngày bảo hành / Serial | 0/57 · 0/57 · 0/57 | 0/55 · 0/55 · 0/55 | Không vẽ biểu đồ tài chính giả; hiển thị `"Chưa có thông tin"` |

### 1.2. Các điểm nghẽn UI/UX ghi nhận trực tiếp trên bản đang chạy (ảnh BEFORE)

1. **Điều hướng ẩn sâu & sai trạng thái chọn**: Sidebar chỉ còn 2 mục (`Thiết bị`, `Yêu cầu đề xuất`), trong khi **19 chức năng thường ngày** bị nhồi vào menu thả xuống phẳng `"Phạm vi nâng cao"`. Khi mở `Phiếu bàn giao`, `Sửa chữa`, `Kiểm kê`, `Nhập dữ liệu`, `Quét mã QR`, sidebar highlight sai sang `Yêu cầu đề xuất`.
2. **Không có trang Tổng quan**: `action_dashboard` bị chuyển hướng cứng sang danh sách `Thiết bị` (`redirect.js`). Quản lý vào Kho không thấy ngay việc cần xử lý.
3. **Thanh công cụ chồng 4 tầng trên danh sách Thiết bị**: Trên desktop chiếm nhiều diện tích dọc; trên mobile 390px phần đầu trang + bộ lọc chiếm tới ~75% màn hình trước khi thấy dòng dữ liệu đầu tiên.
4. **Cột bảng Thiết bị chưa tối ưu**: Không tách cột `Loại`; cột `Người sử dụng` để trống với máy dùng chung/đặt tại vị trí; cột `Ghi chú` bị cắt chữ làm hẹp cột tên/mã thiết bị (`TB-0000...`); thao tác lặp nút `Xem` + nhiều nút cạnh nhau.
5. **Chi tiết thiết bị lặp thông tin 3 tầng**: Hero + Dải tóm tắt + Thẻ `Ai đang sử dụng / Đang ở đâu` lặp lại cùng thông tin người giữ/phòng ban/vị trí, đẩy thanh tab xuống dưới mép màn hình 900px.
6. **Phân mảnh Yêu cầu**: `tp.request` (yêu cầu cấp/đổi/sửa/mua thiết bị từ nhân viên) tách hoàn toàn khỏi Kho; quản trị phải chuyển qua lại hai phân hệ.
7. **Thiếu tiện ích thực tế**: `Quét mã QR` chỉ có ô nhập text (chưa hỗ trợ camera HTTPS); chưa có cấu hình/nhắc hạn bảo hành-bảo trì-mượn quá hạn; chưa có ảnh bằng chứng kiểm kê; chưa có trung tâm Báo cáo & Đối chiếu dữ liệu; nhân viên chưa xem được danh sách thiết bị mình đang giữ ngay trong `Hồ sơ của tôi`.

---

## 2. Bảng ánh xạ đầy đủ chức năng (Không bỏ sót chức năng nào)

| # | Chức năng hiện tại | Vị trí cũ | Vị trí mới (5 mục / Thiết lập kho) | Quyền truy cập | Action / Model nguồn |
|---|---|---|---|---|---|
| 1 | Tổng quan kho thiết bị | Ẩn (`active=False`, `redirect.js` đẩy sang Thiết bị) | **Mục 1 — Tổng quan** (mặc định khi mở Kho) | Admin / Admin ủy quyền theo scope (`check_admin`) | `tp_equipment.action_dashboard` / `tp.equipment.dashboard` |
| 2 | Danh sách Thiết bị (đang quản lý) | Sidebar → `Thiết bị` | **Mục 2 — Thiết bị** (bộ lọc nhanh `Tất cả`) | Admin / Admin ủy quyền | `tp_equipment.action_equipment` / `maintenance.equipment` |
| 3 | Thiết bị đang sử dụng (cá nhân & dùng chung) | Segment `Đang sử dụng` + Phạm vi nâng cao (`Dùng chung`) | **Mục 2 — Thiết bị** (bộ lọc nhanh `Đang sử dụng` + lọc chi tiết Nơi giữ) | Admin / Admin ủy quyền | `action_equipment` (`seg_in_use`), giữ `action_equipment_in_use`, `action_equipment_shared` |
| 4 | Thiết bị tồn kho / Sẵn sàng cấp phát | Segment `Trong kho` + Phạm vi nâng cao (`Tồn kho`) | **Mục 2 — Thiết bị** (bộ lọc nhanh `Sẵn sàng cấp phát` + lọc `Trong kho`) & **Mục 1** | Admin / Admin ủy quyền (free stock picker) | `action_equipment` (`seg_available`, `seg_stock`), giữ `action_equipment_stock`, `action_equipment_available` |
| 5 | Thiết bị cần xử lý (hỏng, cần kiểm tra, sửa, NV nghỉ) | Ẩn (`action_equipment_attention`) | **Mục 2 — Thiết bị** (bộ lọc nhanh `Cần xử lý`) & **Mục 1 — Cần xử lý** | Admin / Admin ủy quyền | `action_equipment` (`seg_attention`), giữ `action_equipment_attention` |
| 6 | Hồ sơ nháp / Ngừng quản lý / Tất cả hồ sơ | Phạm vi nâng cao | **Mục 2 — Thiết bị** (`Ngừng quản lý` trực tiếp; `Hồ sơ nháp` & `Tất cả hồ sơ` trong menu phụ của Mục 2 & Đối chiếu) | Admin (`base.group_system`) | `action_equipment` (`seg_retired`), giữ `action_equipment_draft`, `action_equipment_all_records`, `action_equipment_retired` |
| 7 | Thêm thiết bị / Sửa hồ sơ / Xác minh thực tế / In nhãn QR | Header & menu `⋮` danh sách Thiết bị | **Mục 2 — Thiết bị** (nút chính `Thêm thiết bị`, menu `⋮`, chi tiết 4 tab) | Admin (`base.group_system`) | `action_equipment_quick_add`, `action_tp_quick_edit`, `action_tp_mark_verified`, `action_tp_print_labels` |
| 8 | Quét mã QR thiết bị | Nút trên Thiết bị + Phạm vi nâng cao | **Mục 2 — Thiết bị** (nút công cụ `Quét QR`), **Mục 5 — Kiểm kê** (camera QR kiểm đếm) & **Thiết lập kho** | Admin / Admin ủy quyền đọc (`check_admin`) | `tp_equipment.action_scan` / `/tp_equipment/qr/<token>` |
| 9 | Cấp phát / Đổi máy / Thu hồi nhanh (nhiều thiết bị) | Nút `Gán thiết bị` + nút dòng | **Mục 3 — Cấp phát và thu hồi** (Luồng tạo phiếu nhiều thiết bị có xem trước điều kiện) + nút nhanh ở Mục 1 & Mục 2 | Admin / Admin ủy quyền (theo `equipment_handover.py`) | `tp_equipment.action_handover_hub`, `action_quick_assign`, `tp_quick_action` |
| 10 | Phiếu bàn giao, điều chuyển, cho mượn, gửi sửa ngoài | Phạm vi nâng cao → `Phiếu bàn giao / thu hồi`, `Phiếu chờ bàn giao` | **Mục 3 — Cấp phát và thu hồi** → Tab `Bàn giao và điều chuyển` (badge số phiếu chờ trên sidebar) | Admin / Admin ủy quyền | `action_handover_hub`, giữ `action_moves`, `action_moves_pending` / `tp.equipment.move` |
| 11 | Phiếu thu hồi, hoàn mượn, nhận lại sau sửa, trả máy thuê | Phạm vi nâng cao → `Phiếu bàn giao / thu hồi` | **Mục 3 — Cấp phát và thu hồi** → Tab `Thu hồi` | Admin / Admin ủy quyền | `action_handover_hub`, giữ `action_moves` / `tp.equipment.move` |
| 12 | Biên bản bàn giao PDF | Trong form phiếu bàn giao | **Mục 3 — Cấp phát và thu hồi** (nút trực tiếp trên dòng & form phiếu) + Tab `Sử dụng & bàn giao` ở chi tiết TB | Admin (`tp.equipment.move` read) | `/tp_equipment/move/<id>/handover.pdf` / `tp.equipment.pdf` |
| 13 | Lịch sử bàn giao theo thiết bị | Phạm vi nâng cao → `Lịch sử bàn giao` | **Mục 2 — Chi tiết thiết bị** (Tab `Sử dụng & bàn giao`) + **Mục 5 — Báo cáo** (`Lịch sử bàn giao/thu hồi`) | Admin / Admin ủy quyền | Giữ `action_move_lines` / `tp.equipment.move.line` |
| 14 | Phiếu nhập thiết bị (mua mới, thuê, kiểm kê phát hiện) | Phạm vi nâng cao → `Phiếu nhập thiết bị` | **Mục 3 — Cấp phát và thu hồi** → Tab `Nhập thiết bị` | Admin (`base.group_system`) | `action_handover_hub`, giữ `action_receipts` / `tp.equipment.receipt` |
| 15 | Đề nghị thiết bị từ nhân viên (`tp.request`: cấp/đổi/sửa/mua) | Chỉ nằm ở module `Yêu cầu` (`tp_request`) | **Mục 4 — Yêu cầu và sửa chữa** → Tab `Yêu cầu thiết bị` (đồng bộ 1 luồng duyệt gốc, không nhân đôi) | Quyền `tp.request` hiện hành (người duyệt / thực hiện / theo dõi) | `tp.request` (`handler_kind` in `equipment_*`) |
| 16 | Đề xuất mua / nâng cấp thiết bị kho (`tp.equipment.proposal`) | Sidebar → `Yêu cầu đề xuất` | **Mục 4 — Yêu cầu và sửa chữa** → Tab `Yêu cầu thiết bị` (badge số việc đang chờ trên sidebar) | Admin / Admin ủy quyền | `action_requests_repairs_hub`, giữ `action_proposals` / `tp.equipment.proposal` |
| 17 | Phiếu sửa chữa / bảo trì / nâng cấp / bảo hành | Phạm vi nâng cao → `Sửa chữa / bảo trì` | **Mục 4 — Yêu cầu và sửa chữa** → Tab `Sửa chữa và bảo trì` | Admin / Admin ủy quyền | `action_requests_repairs_hub`, giữ `action_repairs` / `maintenance.request` |
| 18 | Kỳ kiểm kê thiết bị & điều chỉnh sau kiểm kê | Phạm vi nâng cao → `Kiểm kê thiết bị` | **Mục 5 — Kiểm kê và báo cáo** → Phần `Đợt kiểm kê` (có QR camera + ảnh bằng chứng + tổng hợp chênh lệch) | Admin (`base.group_system`) | `action_inventory_reports_hub`, giữ `action_inventories`, `action_inventory_lines` / `tp.equipment.inventory` |
| 19 | Báo cáo & Xuất Excel theo phạm vi lọc | Rải rác nút `Xuất Excel` từng bảng | **Mục 5 — Kiểm kê và báo cáo** → Phần `Báo cáo` (6 báo cáo chuẩn + Xuất Excel khớp bộ lọc) + Xuất Excel từng danh sách | Admin / Admin ủy quyền | `/tp_equipment/export.xlsx`, `/tp_equipment/report.xlsx` / `tp.equipment.reports` |
| 20 | Dòng nguồn chờ bổ sung & đối chiếu sai lệch dữ liệu | Phạm vi nâng cao → `Dòng nguồn chờ bổ sung` | **Mục 5 — Kiểm kê và báo cáo** → Phần `Đối chiếu dữ liệu` (gộp dòng nhập chờ, chưa xác minh, serial lỗi, xung đột người giữ/kho) | Admin (`base.group_system`) | `action_inventory_reports_hub`, giữ `action_import_pending` |
| 21 | Phân loại thiết bị | Phạm vi nâng cao → `Phân loại thiết bị` | Chân sidebar → **Thiết lập kho** → `Phân loại thiết bị` | Admin (`base.group_system`) | `tp_equipment.action_category` / `maintenance.equipment.category` |
| 22 | Vị trí lưu giữ / đặt máy | Phạm vi nâng cao → `Vị trí đặt thiết bị` | Chân sidebar → **Thiết lập kho** → `Vị trí lưu giữ` | Admin (`base.group_system`) | `tp_equipment.action_location` / `tp.equipment.location` |
| 23 | Nhập nguồn Excel có xem trước & Ánh xạ tên nguồn | Phạm vi nâng cao → `Nhập nguồn`, `Ánh xạ tên` | Chân sidebar → **Thiết lập kho** (`Nhập nguồn Excel`, `Ánh xạ tên nguồn`) & thao tác phụ ở Mục 2 | Admin (`base.group_system`) | `tp_equipment.action_import`, `tp_equipment.action_import_alias` |
| 24 | Cấu hình nhắc bảo hành / bảo trì / trả mượn *(mới)* | Chưa có giao diện (chỉ 1 tham số tĩnh 30 ngày) | Chân sidebar → **Thiết lập kho** → `Cấu hình nhắc việc` | Admin hệ thống (`_tp_is_system_admin`) | `tp.equipment.dashboard` (`get/save_reminder_config`) + `ir.cron` |
| 25 | Thiết bị của bản thân (nhân viên) *(mới)* | Chỉ là dropdown chọn máy khi tạo `tp.request` | **Hồ sơ của tôi** (`MyProfile`) → Tab `Thiết bị của tôi` (gửi báo hỏng/đổi qua `tp.request`, không mở quyền Kho) | Mọi nhân viên nội bộ (chỉ thấy máy của chính mình) | `res.users.tp_get_my_profile()` + `tp.request.tp_my_equipment_options()` |
| 26 | Cầu nối Trang chủ, HR & Trợ lý AI | `tp_web_home`, `tp_hr_workspace`, `tp_enterprise_ops` | Giữ nguyên tương thích 100%; sửa bộ lọc đề xuất & tách rõ máy sẵn sàng cấp trong AI tool | Theo quyền gốc từng phân hệ | `tp_main_summary()`, `action_tp_open_equipment()`, `get_equipment_information()` |

---

## 3. Phân loại tiện ích mục 8 (Minh bạch đã có / hoàn thiện / làm mới)

| Hạng mục | Phân loại thực tế | Chi tiết triển khai |
|---|---|---|
| **8.4 Biên bản bàn giao PDF** | **Đã có sẵn — đưa ra vị trí dễ dùng** | Tái sử dụng `/tp_equipment/move/<id>/handover.pdf`; gắn nút in trực tiếp trên Mục 3 (bảng & form) và Tab lịch sử chi tiết thiết bị. |
| **8.1 Tra cứu & kiểm kê bằng QR** | **Đã có nền — hoàn thiện** | Giữ backend token/RBAC/in 24 nhãn; bổ sung quét camera trực tiếp trên HTTPS (`getUserMedia` + `BarcodeDetector` + fallback nhập tay/máy quét), tích hợp thẳng vào kiểm kê (chống nhân đôi khi quét lại). |
| **8.2 Cấp phát/thu hồi nhiều thiết bị** | **Đã có nền — hoàn thiện** | Giữ RPC khóa `FOR UPDATE NOWAIT` + `expected_version` + `request_key` + đổi máy nguyên tử; bổ sung giao diện lập phiếu nhiều máy trong Mục 3 hiển thị rõ trạng thái từng máy, đủ điều kiện/lý do chặn và chính sách nguyên tử trước khi xác nhận. |
| **8.5 Import Excel có xem trước** | **Đã có nền — hoàn thiện** | Giữ importer bộ nhớ + chống trùng SHA-256 + không gộp mờ; bổ sung bảng tổng hợp xem trước (hợp lệ / lỗi thiếu cột / nghi trùng / đã áp dụng) và hướng dẫn sửa rõ cột lỗi. |
| **8.6 Kiểm kê có bằng chứng & đối chiếu** | **Đã có nền — hoàn thiện** | Giữ snapshot + điều chỉnh qua wizard; bổ sung ảnh bằng chứng (`evidence_image`) từng dòng kiểm kê, bảng phân loại chênh lệch trước khi chốt, quét QR camera và lịch sử phiếu điều chỉnh. |
| **8.8 Tra cứu bằng trợ lý AI** | **Đã có nền — hoàn thiện** | Giữ tool `get_equipment_information` chỉ đọc theo quyền; sửa lỗi lọc `review_state`, bổ sung tách số liệu `sẵn sàng cấp phát` vs `ở kho chờ kiểm tra` khi hỏi `"Kho còn laptop nào sẵn sàng cấp?"`. |
| **8.3 Nhắc bảo hành, bảo trì & trả mượn** | **Chưa có — phát triển mới** | Cấu hình ngưỡng nhắc trong Thiết lập kho, hiển thị trên Tổng quan và gửi thông báo nội bộ Odoo theo quyền có chống trùng (tuyệt đối không gửi email ra ngoài). |
| **8.7 Theo dõi thiết bị của bản thân** | **Chưa có giao diện xem — phát triển mới** | Đồng bộ đúng nguồn `tp_my_equipment_options`, hiển thị tab `Thiết bị của tôi` trong `Hồ sơ của tôi` kèm nút mở luồng `tp.request` báo hỏng/đổi máy; không mở quyền Kho. |

---

## 4. Hệ thống Design Tokens (Thương hiệu TPD Holding, phạm vi cô lập module)

Mọi biến và rule CSS chỉ nằm trong `body.o_tp_eq_shell`, `.o_tp_eq_*`, `.tp_eq_*` — không ảnh hưởng bảng/popup ở phân hệ khác.

- **Bảng màu**:
  - Brand primary: `#1766c0` (hover `#12539e`, soft `#ebf3fc`, border `#bfd9f8`)
  - Sidebar shell (đồng bộ TPD Holding): nền `#17324d`, active `#22476a`, thanh nhấn `#60a5fa`, chữ `#dce6f0`, chữ phụ `#9fb3c8`
  - Canvas & bề mặt: nền trang `#f4f7fb`, thẻ bề mặt `#ffffff`, viền chuẩn `#dce4ef`, viền đậm `#cbd5e1`
  - Chữ: chính `#0f172a`, nội dung `#1e293b`, phụ `#52627a`, mờ `#64748b`
  - Trạng thái (luôn kèm chữ rõ nghĩa, không chỉ dựa vào màu):
    - Sẵn sàng / Tốt / Hoàn tất: `#15803d` trên `#f0fdf4` (viền `#bbf7d0`)
    - Đang sử dụng / Chờ bàn giao: `#1d4ed8` trên `#eff6ff` (viền `#bfdbfe`)
    - Trong kho (chưa kiểm tra) / Dùng chung: `#0f766e` trên `#f0fdfa` (viền `#99f6e4`) & `#475569` trên `#f1f5f9`
    - Cần kiểm tra / Hạn chế / Sắp hết hạn: `#b45309` trên `#fff7ed` (viền `#fed7aa`)
    - Hỏng / Quá hạn / Lỗi: `#b91c1c` trên `#fef2f2` (viền `#fecaca`)
    - Nháp / Ngừng quản lý / Chưa có thông tin: `#64748b` trên `#f8fafc` (viền `#e2e8f0`)
- **Typography**:
  - Font: hệ thống TPD Holding (`Inter`, `Segoe UI`, `system-ui`, `sans-serif`), số dùng `font-variant-numeric: tabular-nums`
  - Tiêu đề trang: `24px` (mobile `20px`), `font-weight: 700`, `line-height: 1.25`
  - Tiêu đề khối: `15px–16px`, `font-weight: 700`
  - Nội dung bảng & thẻ: `14px`, phụ chú `12.5px–13px`
- **Bố cục & khoảng cách**:
  - Sidebar desktop: `244px` (thu gọn rail: `68px` có tooltip từng mục); mobile drawer `296px` (`max-width: 86vw`)
  - Thang khoảng cách: `4 / 8 / 12 / 16 / 20 / 24px`
  - Chiều cao dòng bảng: `48px` (thoáng), `40px` (gọn)
  - Bo góc: thẻ `12px`, nút/ô nhập `8px`, badge `999px`
  - Chuyển động: `150–200ms cubic-bezier(0.2, 0, 0, 1)`; tôn trọng `prefers-reduced-motion` và tùy chọn `Giảm chuyển động`; không hiệu ứng nhấp nháy.

---

## 5. Wireframe 5 mục chính

```text
+--------------------+--------------------------------------------------------------------+
| [TB] Kho thiết bị  | MỤC 1 — TỔNG QUAN KHO            [Cập nhật: 10:15 16/12/2026]      |
|  [< Thu gọn]       | [Phòng ban v] [Loại TB v] [Vị trí v]    [Quét QR] [+ Cấp phát/TH]  |
|--------------------|--------------------------------------------------------------------|
| 1. Tổng quan    *  | [Đang quản lý: 57] [Đang dùng: 48] [Sẵn sàng: 0] [Cần xử lý: 12]   |
| 2. Thiết bị        | Tình trạng kho: Ở kho 9 · Sẵn sàng 0 · Chưa kiểm 55 · Chờ BG 0 ... |
| 3. Cấp phát & TH 2 |----------------------------------+---------------------------------|
| 4. Yêu cầu & SC  3 | CẦN XỬ LÝ (ưu tiên & mở ngay)    | PHÂN BỔ THIẾT BỊ [Loại|Phòng]   |
| 5. Kiểm kê & BC    | • [Cao] NV nghỉ còn máy  [Mở]    | Máy tính bàn  ██████████  24    |
|                    | • [TB]  9 dòng nhập chờ  [Mở]    | Laptop        █████       11    |
|                    | • [TB]  DX-00001 rà soát [Mở]    | Thiết bị mạng ████         8    |
|                    |----------------------------------+---------------------------------|
|                    | BIẾN ĐỘNG BÀN GIAO / THU HỒI     | HOẠT ĐỘNG GẦN ĐÂY               |
|--------------------| [Biểu đồ cột theo tháng]         | • PBG-2026-0057 Thu hồi  [Xem]  |
| [User Account]     |                                  | • PBG-2026-0056 Cấp phát [Xem]  |
| [⚙ Thiết lập kho]^ |                                  |                                 |
+--------------------+--------------------------------------------------------------------+
   ^ Popover Thiết lập kho (theo quyền): Phân loại | Vị trí | Cấu hình nhắc | Nhập Excel | Ánh xạ | Tùy chọn hiển thị
```

- **Mục 2 — Thiết bị**:
  ```text
  [Thiết bị (57)]  [🔍 Tìm tên, mã, serial, người giữ, phòng ban...]   [+ Thêm thiết bị] [Thao tác v]
  [Tất cả 57 | Đang sử dụng 48 | Sẵn sàng cấp phát 0 | Cần xử lý 11 | Ngừng quản lý 0]   [Bộ lọc v]
  | Thiết bị (ảnh+tên+mã) | Loại | Người đang giữ (cá nhân/dùng chung/kho) | Phòng ban | Trạng thái SD | Tình trạng KT | Thao tác |
  | [img] Máy chủ NAS...  | NAS  | [Vị trí] Phòng mạng                     | —         | Đặt tại vị trí| Tốt           | Thu hồi ⋮|
  ```
  - Chi tiết thiết bị: 1 khối đầu gọn (ảnh, mã, tên, 4 badge + người giữ/phòng/vị trí) → 4 tab: `Thông tin thiết bị` | `Sử dụng và bàn giao` | `Sửa chữa & bảo hành` | `Tài liệu & lịch sử`.

- **Mục 3 — Cấp phát và thu hồi**:
  ```text
  [Cấp phát và thu hồi]                                    [+ Tạo phiếu / Cấp phát nhiều máy]
  [Bàn giao và điều chuyển (n) | Thu hồi (n) | Nhập thiết bị (n)]
  [Tìm kiếm...] [Loại phiếu v] [Trạng thái v] [Từ-đến ngày] [Xuất Excel]
  | Mã phiếu | Loại | Từ → Đến | Số TB | Ngày | Phụ trách | Trạng thái | Thao tác tiếp theo |
  ```
  - Luồng tạo phiếu nhiều thiết bị: Bước 1 chọn nghiệp vụ → Bước 2 chọn người/đơn vị & đánh dấu nhiều thiết bị (hiện rõ `Đủ điều kiện` / `Bị chặn: <lý do>`) → Bước 3 xem trước nguyên tử toàn bộ & xác nhận.

- **Mục 4 — Yêu cầu và sửa chữa**:
  ```text
  [Yêu cầu và sửa chữa]                                    [+ Tạo đề xuất / + Ghi nhận sửa chữa]
  [Yêu cầu thiết bị (n) | Sửa chữa và bảo trì (n)]
  [Cần tôi xử lý | Đang xử lý | Đã hoàn thành | Từ chối/Hủy] [Loại v] [Tìm kiếm...]
  | Mã | Nguồn & Loại | Người gửi / Phòng | Nội dung & TB | Ngày gửi | Trạng thái | Người xử lý / Vai trò | Hạn | Thao tác |
  ```

- **Mục 5 — Kiểm kê và báo cáo**:
  ```text
  [Kiểm kê và báo cáo]                                     [+ Tạo đợt kiểm kê]
  [Đợt kiểm kê | Báo cáo (6 mẫu) | Đối chiếu dữ liệu (n)]
  - Đợt kiểm kê: bảng đợt + tiến độ % + chênh lệch; vào chi tiết có Quét QR camera + ảnh bằng chứng + tổng hợp chênh lệch trước chốt.
  - Báo cáo: 6 thẻ chọn báo cáo + bộ lọc chung + xem trước bảng + Xuất Excel đúng phạm vi đang lọc.
  - Đối chiếu dữ liệu: danh sách vấn đề thật (dòng nhập chờ, chưa xác minh, serial, xung đột người giữ/kho) + mô tả + hướng xử lý + mở bản ghi.
  ```

---

## 6. Tự kiểm tra thiết kế theo nghiệp vụ thực tế TPD Holding

1. **Dữ liệu 9 máy ở kho đều `chưa xác minh`**: Tổng quan & Mục 2 tách riêng `Trong kho (9)` và `Sẵn sàng cấp phát (0)`, giúp quản trị thấy ngay cần kiểm tra thực tế thay vì hiểu nhầm có 9 máy sẵn sàng giao.
2. **Dữ liệu giá trị & bảo hành chưa có (0/57)**: Không hiện thẻ "Tổng giá trị kho = 0 ₫" hay biểu đồ chi phí giả; hiện rõ `"Chưa có thông tin"`.
3. **Bảo toàn hợp đồng liên module**:
   - Giữ `<page name="info">` + `<group class="tp_eq_form_cards">` trong `equipment_form` (phục vụ `tp_enterprise_ops/views/survey_equipment_views.xml`).
   - Giữ `tp_main_summary()` với đầy đủ khóa cũ (`total`, `in_use`, `stock`, `free`, `cleanup`) + `seg_stock`/`seg_in_use` (phục vụ `tp_web_home/models/home_dashboard.py`).
   - Giữ mọi XML ID action/menu cũ (`active="False"` cho menu cũ) và route `/app/thiet-bi/*` (phục vụ bookmark, AI citations, `back_fallbacks.js`).
   - Giữ 100% cơ chế phân quyền `check_admin`, `tp_admin_delegation` (`DEC-076` + scoped delegation), `FOR UPDATE NOWAIT`, `expected_version`, `tp_request_key` + hash.
