# Nghiệm thu thiết kế lại toàn bộ Kho thiết bị — `EQUIP-REDESIGN-001`

- **Mã thay đổi:** `CHG-20261216-001` (triển khai & kiểm chứng DEV `fbd26faf`), phát hành Production `rel-20261216-001` theo căn cứ ủy quyền `USER-STANDING-20261208-TPD-AUTO`.
- **Phạm vi module (đúng 3 module):**
  - `custom_addons/tp_equipment`: `20.0.1.7.9` → `20.0.2.0.0`
  - `custom_addons/tp_branding`: `20.0.2.12.0` → `20.0.2.13.0`
  - `custom_addons/tp_enterprise_ops`: `20.0.2.0.0` → `20.0.2.1.0`
- **Thiết kế & Mapping chi tiết:** [EQUIP_REDESIGN_001_DESIGN.md](../ui/EQUIP_REDESIGN_001_DESIGN.md)

## 1. Cấu trúc thanh bên 5 mục chính

1. **Tổng quan** (`tp_equipment.menu_overview` · `/app/thiet-bi/tong-quan`, alias `/app/thiet-bi`)
2. **Thiết bị** (`tp_equipment.menu_equipment_all` · `/app/thiet-bi/danh-sach`)
3. **Cấp phát và thu hồi** (`tp_equipment.menu_handover_hub` · `/app/thiet-bi/cap-phat-thu-hoi`, badge thực phiếu chờ / nháp)
4. **Yêu cầu và sửa chữa** (`tp_equipment.menu_requests_repairs_hub` · `/app/thiet-bi/yeu-cau-sua-chua`, badge thực yêu cầu thiết bị / sửa chữa đang mở)
5. **Kiểm kê và báo cáo** (`tp_equipment.menu_inventory_reports_hub` · `/app/thiet-bi/kiem-ke-bao-cao`)

Các mục quản trị ít dùng (**Phân loại thiết bị**, **Vị trí lưu giữ**, **Cấu hình nhắc việc**, **Import Excel có xem trước**, **Ánh xạ tên nguồn**, **Quét mã QR thiết bị**, **Tùy chọn hiển thị**) nằm trong menu **Thiết lập kho** ở chân thanh bên theo đúng quyền backend — không tạo mục cấp một thứ sáu. Toàn bộ XML ID menu/action cũ được giữ lại (`active="False"` trên menu phụ) để không gãy bookmark, link hay bridge cũ.

## 2. Phân loại trung thực 8 tiện ích mục 8

| Mục | Tiện ích | Phân loại thực tế | Chi tiết triển khai |
| --- | --- | --- | --- |
| `8.1` | Tra cứu và kiểm kê bằng QR | **Cải thiện + bổ sung camera** | Bổ sung `QrCameraController` (`getUserMedia` + `BarcodeDetector` trên HTTPS) kèm fallback nhập tay/máy quét trên `/app/thiet-bi/quet-ma` và widget kiểm kê `tp_eq_inventory_qr_scan` gọi RPC `tp_scan_inventory_code` chống nhân đôi khi quét lặp; kiểm quyền chặt ở backend. |
| `8.2` | Cấp phát/thu hồi nhiều thiết bị | **Cải thiện mạnh giao diện + giữ lõi nguyên tử** | Hộp thoại 3 bước `TpEquipmentBulkHandoverDialog` gọi `get_bulk_candidates` hiển thị rõ từng máy đủ điều kiện / lý do bị chặn + chính sách nguyên tử toàn bộ, gọi `tp_quick_action` với khóa dòng, `expected_versions` và `request_key` idempotency. |
| `8.3` | Nhắc bảo hành, bảo trì và trả mượn | **Bổ sung mới** | Model `tp.equipment.reminder.log` (`tp_nhat_ky_nhac_thiet_bi`, unique index chống trùng), dịch vụ `tp.equipment.reminder.service`, hộp thoại cấu hình chỉ Admin hệ thống (`DEC-076`), cron ngày `data/cron.xml`, chỉ dựa ngày hạn thật, chỉ gửi thông báo nội bộ (`mail_notify_noemail=True`), **0 email ra ngoài**. |
| `8.4` | Biên bản bàn giao | **Đã có — đưa ra vị trí dễ dùng** | Nút **Biên bản (PDF)** trực tiếp trên từng dòng Mục 3 và lịch sử bàn giao trong chi tiết thiết bị (`TpEquipmentMoveLine.action_print_handover`), xuất trực tiếp từ phiếu đã lưu (`/tp_equipment/move/<id>/handover.pdf`). |
| `8.5` | Import Excel có xem trước | **Cải thiện xem trước & hướng dẫn sửa** | Giữ nguyên importer SHA-256 chống trùng và nguyên tắc không tự gộp gần giống; bổ sung bộ đếm tổng hợp (`total_line_count`, `valid_ready_count`, `pending_count`, `duplicate_suspect_count`, `applied_count`) và thẻ `preview_summary_html` chỉ rõ sheet/dòng/cách sửa. |
| `8.6` | Kiểm kê có bằng chứng và đối chiếu | **Cải thiện + bổ sung ảnh bằng chứng & QR** | Bổ sung `evidence_image` + `evidence_note` (khóa ghi sau khi chốt kỳ), popup `inventory_line_form`, widget QR chống trùng, tóm tắt phân loại chênh lệch trước khi chốt; giữ nguyên nguyên tắc không tự sửa hồ sơ tài sản gốc. |
| `8.7` | Theo dõi thiết bị của bản thân | **Bổ sung mới (đồng bộ nguồn Request)** | Thêm `res.users.tp_get_my_equipment()` & tab **Thiết bị của tôi** trong `Hồ sơ của tôi` (`/app/nhan-su/ho-so-cua-toi`), chỉ đọc máy đang bàn giao cho đúng nhân viên đăng nhập và yêu cầu thiết bị của chính họ; **không** mở quyền xem Kho. |
| `8.8` | Tra cứu bằng trợ lý AI hiện có | **Cải thiện tool hiện có** | Giữ nguyên `get_equipment_information` trong `tp_enterprise_ops`, sửa lỗi field `review_state`, bổ sung `scope="available"` tách rõ `available` vs `stock_need_check`; chỉ đọc, giữ nguyên RBAC. |

## 3. Kết quả kiểm thử tự động & trình duyệt

### 3.1. Kiểm tra tĩnh
- `py_compile` 71 tệp Python (`tp_equipment`, `tp_branding`, `tp_enterprise_ops`): **PASS**.
- `xml.etree.ElementTree.parse` 30 tệp XML: **PASS**.
- `node --check` 20 tệp JavaScript: **PASS**.
- `git diff --check`: **0 lỗi**.

### 3.2. Kiểm thử Odoo trên `tp_tanphat_test`
- Lượt 1 (`tp_equipment`, `tp_hr_workspace:TestDirectoryReadonly`, `tp_web_home`):
  - `tp_hr_workspace`: **11 tests PASS** (`0 failed, 0 error`).
  - `tp_web_home`: **27 tests PASS** (`0 failed, 0 error`).
- Lượt 2 xác nhận tổng hợp (`--test-tags "/tp_equipment,/tp_admin_delegation:TestFullAdminEquipmentScope,/tp_enterprise_ops:TestAiAnswerScope001"`):
  - `tp_equipment`: **23 tests PASS** (`TestEquipmentRedesign001` 8/8, `TestEquipmentQrAndRepairs` 3/3, `TestEmployeeDeleteAssetReturn` 6/6).
  - `tp_admin_delegation` (`TestFullAdminEquipmentScope`): **3 tests PASS**.
  - `tp_enterprise_ops` (`TestAiAnswerScope001`): **9 tests PASS**.
  - `web`: **6 tests PASS**.
  - **Tổng kết:** `0 failed, 0 error(s) of 27 tests` (cộng hồi quy `tp_hr_workspace` & `tp_web_home` = **79 test PASS, 0 lỗi**).

### 3.3. Kiểm thử trình duyệt Playwright trên DEV (`fbd26faf`, `127.0.0.1:8079`)
- **Desktop `1440×900` & Wide `1920×1080`:**
  - Sidebar đúng **5 mục**, icon Material Odoo 20 sắc nét, badge thực (`1` ở Mục 4), nút **Thiết lập kho** chứa đủ 6 công cụ quản trị + Tùy chọn hiển thị; chế độ thu gọn 68px có đầy đủ tooltip.
  - Mục 1 (**Tổng quan**): 4 KPI (`54` quản lý, `47` đang dùng, `0` sẵn sàng cấp phát / `7` ở kho chờ kiểm tra, `2` cần xử lý), dải 6 trạng thái thực tế, khối **Cần xử lý** (mở thẳng bản ghi), biểu đồ cột ngang theo loại/phòng ban.
  - Mục 2 (**Thiết bị**): đúng 7 cột mặc định, 5 chip lọc nhanh (`Tất cả 54 / Đang sử dụng 47 / Sẵn sàng cấp phát 0 / Cần xử lý 9 / Ngừng quản lý 0`), ẩn placeholder ảnh rỗng khi thiết bị chưa có ảnh, chi tiết thiết bị gọn với hero + 4 tab (`Thông tin thiết bị`, `Sử dụng và bàn giao`, `Sửa chữa & bảo hành`, `Tài liệu & lịch sử`).
  - Mục 3 (**Cấp phát và thu hồi**): 3 tab (`Bàn giao và điều chuyển 1`, `Thu hồi 1`, `Nhập thiết bị 0`), nút **Biên bản (PDF)**, hộp thoại nhiều thiết bị 3 bước.
  - Mục 4 (**Yêu cầu và sửa chữa**): 2 tab (`Yêu cầu thiết bị 3` gồm `DX-00001` + `DN-202611-0004` + `DN-202611-0001`, `Sửa chữa và bảo trì 0`), hiển thị rõ vai trò (`Rà soát & thực hiện` / `Theo dõi`).
  - Mục 5 (**Kiểm kê và báo cáo**): 3 tab (`Đợt kiểm kê 0`, `Báo cáo 6` mẫu với bảng xem trước 10 nhóm + tải `/tp_equipment/report.xlsx` HTTP **200**, `Đối chiếu dữ liệu 115` vấn đề thực tế).
  - Trang Quét QR (`/app/thiet-bi/quet-ma`): nút **Quét bằng camera** + nhập mã thủ công.
  - Chuyển nhanh qua lại liên tục 5 mục + F5 tải lại trang: **`0` lỗi console, `0` lỗi trang, `0` lỗi `"Component is destroyed"`**.
- **Tablet `768×1024`, Mobile `390×844` & `360×800`:** `overflowX = false`, drawer mở/đóng mượt, bảng cuộn ngang trong vùng bảng.
- **RBAC Nhân viên thường (`qa_equip_redesign_staff`, đã vô hiệu hóa sau test):** không thấy Kho thiết bị trên Trang chủ (`homeHasEquip = false`), bị chặn HTTP **403** ở `/tp_equipment/report.xlsx`, mở được tab **Thiết bị của tôi** trong `Hồ sơ của tôi` (`myTabVisible = true`, `0` lỗi).

## 3.4. Phát hành và kiểm chứng trực tiếp Production (`https://tpdholding.vn`, `rel-20261216-001 / 070225a5`)

- **Căn cứ phát hành:** `USER-STANDING-20261208-TPD-AUTO` (cây `custom_addons/` trùng 100% bản DEV `fbd26faf` đã kiểm thử).
- **Backup trước nâng cấp:**
  - `C:\TANPHAT-backups\prod-env\20261216T124654` (chụp ngay trước switchover): `dump_bytes = 11,160,417`, `dump_sha256 = 73B02845A2F69E396E9991D98800BF9F1E9FA412F638C5474ED2F52056E83ACE`, `toc_lines = 17,707`, `filestore_sha256 = FD24CB9E71644408DF6E3241F8FD2014DDC607AC8E36212FA4FA8E5959E18AA6`.
  - Bản đầu phiên: `C:\TANPHAT-backups\prod-env\20261216T112302` (`11,122,643` B, `toc_lines = 17,707`).
- **Image & nâng cấp:** `tanphat-one-prod:rel-20261216-001` (`08c94e30ce66`, `4.51 GB`, build bằng Docker BuildKit); nâng cấp `-u tp_equipment,tp_branding,tp_enterprise_ops` hoàn tất sau `95.37s` (`UPGRADE_RC = 0`, `PROD_ERR_COUNT = 0`, `database.is_neutralized = False`).
- **Phiên bản module sau nâng cấp:** `tp_equipment 20.0.2.0.0`, `tp_branding 20.0.2.13.0`, `tp_enterprise_ops 20.0.2.1.0` (`installed`).
- **Kiểm công khai `https://tpdholding.vn` & bundle Production:**
  - `/web/health`: `HTTP 200` (`X-TP-Env: production`, `X-TP-Release: 070225a5`); `/dang-nhap`: `HTTP 200`; 4 bundle frontend/login `HTTP 200`.
  - Các route `/app/thiet-bi`, `/app/thiet-bi/tong-quan`, `/app/thiet-bi/cap-phat-thu-hoi`, `/app/thiet-bi/yeu-cau-sua-chua`, `/app/thiet-bi/kiem-ke-bao-cao` và `/tp_equipment/report.xlsx?report_key=by_department` khi chưa đăng nhập trả `HTTP 303` chuyển về đăng nhập.
  - Bundle `web.assets_web`: CSS `/web/assets/d66002b/web.assets_web.min.css` (`2,266,095` B, đủ `o_tp_eq_kpi_card`, `o_tp_eq_my_tab`, `o_tp_eq_bar_fill`) và JS `/web/assets/18741a8/web.assets_web.min.js` (`10,950,452` B, đủ `tp_equipment.handover_hub`, `tp_equipment.requests_repairs_hub`, `tp_equipment.inventory_reports_hub`, `TpEquipmentBulkHandoverDialog`, `o_tp_eq_my_tab`).
- **Kiểm menu & service chỉ-đọc trên `tp_tanphat_dev` (rollback, 0 ghi):**
  - Đúng **5 menu cấp 1 hoạt động** dưới `tp_equipment.menu_root`: `Tổng quan`, `Thiết bị`, `Cấp phát và thu hồi`, `Yêu cầu và sửa chữa`, `Kiểm kê và báo cáo`; 3 menu cũ giữ nguyên XML ID với `active = False`.
  - Chỉ số hub thực tế: `managed = 56`, `in_use = 47`, `available = 0`, `attention = 2`, `badges = {'handover': 0, 'requests_repairs': 1}`, `handover = 3`, `return = 3`, `report_dept_rows = 10`.
- **Đối soát dữ liệu SQL trước → sau (`tp_tanphat_dev`, `0` mất mát):**

| Bảng dữ liệu | Trước phát hành | Sau phát hành | Kết luận |
| --- | ---: | ---: | --- |
| `maintenance_equipment` | 57 | 57 | Bảo toàn 100% |
| `maintenance_equipment_category` | 13 | 13 | Bảo toàn 100% |
| `maintenance_request` | 0 | 0 | Bảo toàn 100% |
| `tp_phieu_ban_giao_thiet_bi` / `_dong_` | 63 / 63 | 63 / 63 | Bảo toàn 100% |
| `tp_de_xuat_thiet_bi` / `_dong_` | 1 / 5 | 1 / 5 | Bảo toàn 100% |
| `tp_phan_mem_thiet_bi` | 58 | 58 | Bảo toàn 100% |
| `tp_dot_doi_chieu_nguon_thiet_bi` / `_dong_` | 2 / 120 | 2 / 120 | Bảo toàn 100% |
| `tp_kiem_ke_thiet_bi` / `_dong_` | 0 / 0 | 0 / 0 | Bảo toàn 100% |
| `tp_vi_tri_thiet_bi` | 8 | 8 | Bảo toàn 100% |
| `tp_nhat_ky_nhac_thiet_bi` (bảng mới) | — | 0 | Tạo mới sạch |
| `tp_yeu_cau` | 44 | 44 | Bảo toàn 100% |
| `hr_employee` | 52 | 52 | Bảo toàn 100% |

- **Kiểm tra chỉ-đọc hạ tầng bảo vệ (trước → sau):**
  - Hyper-V VM `admin`: `Running / Operating normally`, Uptime `4.20:47:46` → `4.22:22:37`, RAM `6,442,450,944` B (`6 GiB`), `2` vCPU (không gián đoạn).
  - Tiến trình bảo vệ nguyên PID: `Enti (12388)`, `ServerWatchdog (7696)`, `cloudflared (3368, 4148)`, `vmms (2272)`, `vmwp (4760, 13176)`.
  - Container bảo vệ: `tp-9router` (`Up 4 days healthy`), `retail_ai_*` (healthy), `tp-postgres` (`Up 4 days healthy`), `tp-dev-postgres` (`Up 4 days healthy`), `tp-prod-odoo` (`tanphat-one-prod:rel-20261216-001`, healthy); `C:` trống `34.21 GB`; laptop `9router` (`http://localhost:20128/`) trả `HTTP 307`.

## 4. Giới hạn còn lại

- Tính năng giải mã QR trực tiếp bằng camera (`BarcodeDetector`) phụ thuộc trình duyệt hỗ trợ trên kết nối HTTPS (Chrome/Edge Android/Desktop); với trình duyệt chưa hỗ trợ (ví dụ Safari iOS cũ), giao diện báo rõ lý do tiếng Việt và giữ nguyên chế độ nhập mã/máy quét thủ công.
- Dữ liệu thiết bị hiện tại trên Production chưa có ngày hết bảo hành, số Serial và giá trị mua (0/57 bản ghi có giá trị/bảo hành); hệ thống hiển thị trung thực `"Chưa xác định"` / `"Chưa có thông tin"` và cảnh báo đối chiếu, không tự bịa số liệu.
- Kiểm thử quét camera vật lý trên điện thoại cần người dùng xác nhận trực tiếp trên HTTPS `https://tpdholding.vn/app/thiet-bi/quet-ma`.

## 5. Rollback

- Rollback ứng dụng Production: `scripts/tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261215-001`.
- Backup dữ liệu trước phát hành Production được ghi trong biên nhận `CHG-20261216-002` tại `docs/PROJECT_STATUS.md` và `docs/CHANGELOG.md`.
