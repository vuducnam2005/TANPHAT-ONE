# CRM-003 — Biên bản nghiệm thu tinh chỉnh ứng dụng CRM TPD Holding

- **Phạm vi:** Chuyển đổi ứng dụng *Khách hàng & Đối tác* hiện có (`tp_partner`) thành ứng dụng **CRM** thống nhất của TPD Holding (*Quản lý khách hàng, đối tác và các bên hợp tác*), tách 4 nhóm nghiệp vụ trên cùng nguồn chuẩn `res.partner`, nâng cấp điều hướng/route `/app/crm/...`, danh sách, hồ sơ chi tiết, tổng quan CRM, hoàn thiện luồng nhập Excel 13 sheet có đối chiếu thủ công và phát hành sạch lên `https://tpdholding.vn`.
- **Module nâng cấp:** `tp_branding 20.0.2.12.0`, `tp_web_home 20.0.3.6.0`, `tp_partner 20.0.3.0.1` (tương thích hoàn toàn `DB-VN-RENAME-001` — giữ nguyên tên bảng tiếng Việt `tp_vai_tro_doi_tac`, `tp_dot_nhap_doi_tac`, `tp_dong_nhap_doi_tac`, `tp_tam_nhap_doi_tac`, `tp_lk_doi_tac_vai_tro`, ...).
- **Không nằm trong phạm vi:** Không xây dựng lại CRM độc lập, không tạo danh bạ song song, không thêm phễu bán hàng/báo giá/đơn hàng/marketing, không nhập lại từ đầu làm trùng 223 hồ sơ đã nhập, không khôi phục thẻ KPI *"Đối tác"* phía trên Trang chủ.

---

## 1. Đổi tên ứng dụng & điều hướng thống nhất

| Hạng mục | Kết quả triển khai |
| --- | --- |
| Tên ứng dụng thống nhất | **CRM** — *Quản lý khách hàng, đối tác và các bên hợp tác* trên Trang chủ, App Switcher, header, sidebar (`CRM`), breadcrumb, tìm kiếm chức năng, mobile drawer, aria-label, `APP_LABEL` và `_tp_partner_apply_labels()`. |
| Một lối vào duy nhất | 1 thẻ `CRM` duy nhất trong lưới `Ứng dụng` Trang chủ; không khôi phục thẻ KPI *"Đối tác"* phía trên (giữ đúng 4 thẻ KPI Trang chủ). |
| Cấu trúc sidebar CRM | `Tổng quan` · `Danh bạ` (`Tất cả hồ sơ`, `Khách hàng`, `Đối tác`, `Nhà thầu phụ`, `Chủ đầu tư`, `Người liên hệ`) · `Theo dõi` (`Việc cần làm`, `Hồ sơ năng lực`, `Đánh giá nhà thầu phụ`) · `Nhập dữ liệu` (`Nhập Excel / Các đợt nhập`, `Dòng cần đối chiếu`) · `Báo cáo` (`Báo cáo danh bạ`, `Đánh giá nhà thầu phụ`) · `Cấu hình` (`Vai trò`, `Lĩnh vực chuyên môn`, `Thẻ`, `Tùy chọn hiển thị`). |
| Route chuẩn & tương thích ngược | Chuẩn hóa sang `/app/crm`, `/app/crm/tat-ca`, `/app/crm/khach-hang`, `/app/crm/doi-tac`, `/app/crm/nha-thau-phu`, `/app/crm/chu-dau-tu`, `/app/crm/nguoi-lien-he`, `/app/crm/nhap-du-lieu`, `/app/crm/doi-chieu`, `/app/crm/<id>`; giữ alias/redirect cho toàn bộ bookmark cũ `/app/doi-tac/...` và `/app/doi-tac/<id>` (kiểm chứng Python/JS 100% đồng bộ + F5/Back/Forward). |

---

## 2. Bốn nhóm nghiệp vụ & tách Khách hàng / Chủ đầu tư

Một hồ sơ `res.partner` duy nhất mang nhiều vai trò qua `tp_partner_role_ids` (M2M `tp_lk_doi_tac_vai_tro`); **không nhân bản bản ghi** và **tuyệt đối không gộp tài khoản/nhân sự/công ty nội bộ vào danh bạ ngoài**:

1. **Khách hàng (`customer`)**: Đổi nhãn từ *"Khách hàng / Chủ đầu tư"* thành **"Khách hàng"** — bên sử dụng/đặt dịch vụ của TPD. Không tự động gắn nhãn Chủ đầu tư cho mọi khách hàng.
2. **Đối tác (`general_contractor`, `consortium`, `supplier`, `consultant`)**: Bộ lọc nghiệp vụ cho các bên hợp tác (Tổng thầu, Đối tác liên danh, Nhà cung cấp, Đơn vị tư vấn). Mục *"Tất cả hồ sơ"* mới là toàn bộ danh bạ ngoài (`tp_partner_role_ids != False`, `parent_id = False`, `active = True`).
3. **Nhà thầu phụ (`subcontractor`)**: Hỗ trợ cả tổ chức và cá nhân làm thầu phụ độc lập; quản lý lĩnh vực, khu vực, người liên hệ, hồ sơ năng lực, dự án/khoán liên quan và đánh giá theo quyền.
4. **Chủ đầu tư (`investor`)**: Bổ sung vai trò độc lập `tp_partner.role_investor` (*"Chủ đầu tư"*). Sửa ánh xạ `PARTICIPATION_ROLE["investor"]` và importer `DATA!D8` để chỉ gán `investor` khi có căn cứ xác minh (`DATA-D8-CDT` hoặc `tp.project.participation` `role='investor'`). Một tổ chức có thể đồng thời mang cả `customer` và `investor` trên **một bản ghi duy nhất** (ví dụ `Ban Quản lý dự án Mỹ Thuận`, mã `DT-0001`, mã nguồn `DATA-D8-CDT`).

---

## 3. Giao diện Danh sách, Hồ sơ chi tiết, Tổng quan & Nhập liệu

- **Danh sách CRM (`tp_partner_table`):** 11 cột chính (`Mã CRM`, `Mã nguồn`, `Tên`, `Loại`, `Vai trò`, `Lĩnh vực`, `Liên hệ chính`, `Điện thoại`, `Khu vực`, `Phụ trách`, `Trạng thái`) + cột phụ bật/tắt (`Email`, `Website`, `Ngày cập nhật`, `Tình trạng hồ sơ`, `Số dự án`, `Hợp đồng`, `Điểm TB` theo quyền). Tìm kiếm tiếng Việt có/không dấu qua `tp_search_query` / `tp_search_folded` (tên, mã CRM, mã nguồn, SĐT, MST theo quyền). Bộ lọc đầy đủ theo `DEC-044` (đã cập nhật [TP_TABLE_FILTER_INVENTORY.md](../ui/TP_TABLE_FILTER_INVENTORY.md)).
- **Hồ sơ chi tiết:** 5 nhóm tab rõ ràng (`Thông tin chung`, `Người liên hệ`, `Năng lực & tài liệu`, `Dự án / Hợp đồng / Khoán`, `Theo dõi & lịch sử` + `Lịch sử nhập nguồn` cho lãnh đạo/admin). Tách ghi chú nhạy cảm hóa đơn/thuế (`tp_tax_note`, chỉ `group_partner_editor`+) khỏi `comment` công khai; tách tham chiếu dự án từ Excel (`tp_source_projects`, chỉ đọc, không tự tạo bản ghi dự án/hợp đồng giả); chưa có đánh giá hiển thị `"Chưa đánh giá"` (không có điểm mẫu); avatar giới hạn `88×88px`; hỗ trợ Lưu trữ / Khôi phục theo quyền.
- **Tổng quan CRM (`/app/crm`):** 8 thẻ KPI bấm được (`Tổng hồ sơ`, `Khách hàng`, `Đối tác`, `Nhà thầu phụ`, `Chủ đầu tư`, `Cần bổ sung`, `Hồ sơ năng lực sắp hết hạn`, `Việc đến hạn / quá hạn`) — không cộng gộp vai trò thành tổng danh bạ; thay biểu đồ tròn bằng **Biểu đồ thanh ngang theo vai trò** (`Phân bổ theo vai trò`, hiển thị `<1%` thay vì `0%` khi có số liệu nhỏ) kèm ghi chú vai trò chồng lấn; bổ sung bảng xử lý (`Hồ sơ thiếu thông tin`, `Hồ sơ năng lực sắp hết hạn`, `Dòng nguồn chưa đối chiếu`, `Nhà thầu phụ cần lưu ý`, `Top dự án/hợp đồng`). Mọi KPI/bảng không có quyền đều bị cắt ngay ở payload backend.
- **Hoàn thiện nhập liệu từ Excel 13 sheet (`DA Temp.xlsm` / `S04.xlsm`, `381,570` B, SHA-256 `b09872dd439f199e5f80818d6f91e79d54966728c93b10792a50d126bd173db7`):**
  - Tái sử dụng `tp.partner.import.batch` / `tp.partner.import.line` cùng migration idempotent `20.0.3.0.0/post-migrate.py`.
  - Bổ sung khóa PostgreSQL advisory lock (`pg_try_advisory_xact_lock`) chống bấm đúp/chạy đồng thời; wizard 3 bước (`Chọn tệp → Xem trước & kiểm tra → Hoàn tất`) nhận diện SHA-256 đã nhập; giải mã chuẩn `BinaryValue` của Odoo 20.
  - Màn hình **Dòng cần đối chiếu** (`/app/crm/doi-chieu`) hiển thị nguồn sheet/dòng/mã/lý do và danh sách ứng viên tham khảo, hỗ trợ 3 thao tác có kiểm quyền manager (`Liên kết hồ sơ đã chọn`, `Tạo hồ sơ riêng`, `Bỏ qua có lý do bắt buộc`).
  - Bảo toàn tuyệt đối 13 dòng nội bộ (`NB-01..NB-13`) ngoài danh bạ, không gửi email/portal invitation, không chạy import từ install/upgrade hook.

---

## 4. Kết quả kiểm thử (DEV/REVIEW `tp_tanphat_review`)

### 4.1. Bộ test tự động Odoo

| Suite | Kết quả | Chi tiết |
| --- | --- | --- |
| `/tp_branding:TestBrandUrls` | **15/15 PASS** | 100% parity route Python/JS `/app/crm/...` và alias ngược `/app/doi-tac/...` |
| `/tp_partner` (`TestPartnerDirectory`, `TestPartnerDashboard`, `TestPartnerP2`, `TestPartnerP3`, `TestPartnerImport`) | **35/35 PASS** | Đa vai trò, tách Customer/Investor, tìm không dấu, RBAC viewer/editor/manager (UI + RPC + `tp_tax_note`), wizard xem trước/áp dụng, idempotency, đối chiếu unresolved, advisory lock, rollback bảo toàn hồ sơ đã dùng, migration `20.0.3.0.0` idempotent |
| `/tp_web_home` (`TestHomeDashboard`, `TestHomeMenu`) | **18/18 PASS** | Thẻ Trang chủ `CRM`, đúng 4 KPI trên Trang chủ (không có thẻ Đối tác phía trên) |

### 4.2. Kiểm thử trình duyệt Playwright & Responsive (DEV/REVIEW)

- **Cổng/viewport đã kiểm:** `1920px`, `1366px`, `768px`, `390px`, `360px` (`0px` tràn ngang trên mọi trang, `0` lỗi console/page/asset).
- **Chức năng đã kiểm thực tế trên UI:** Trang chủ (`1` ô `CRM`, `4` KPI, không còn nhãn cũ và không còn thẻ Đối tác phía trên); Tổng quan CRM (`8` KPI khớp DB, `7` thanh ngang vai trò, không còn Donut); danh sách Tất cả (`223`), Chủ đầu tư (`1`), Đối tác (`0`), Người liên hệ (`40/40`); tìm kiếm không dấu `"My Thuan"` ra `DT-0001 Ban Quản lý dự án Mỹ Thuận`; hồ sơ chi tiết có đủ chip `Khách hàng` + `Chủ đầu tư`, avatar `88×88px`, nhà thầu phụ hiển thị `"Chưa đánh giá"`; `/app/crm/nhap-du-lieu` (`2` đợt) và `/app/crm/doi-chieu` (`2` dòng chờ đối chiếu `TQ-087`, `TQ-230`); URL cũ `/app/doi-tac` và `/app/doi-tac/159` tự chuyển `/app/crm` và `/app/crm/159` + F5 giữ nguyên; Mobile drawer `360px` mở/cuộn mượt; tài khoản chỉ xem (`viewer`) chỉ thấy nhóm `Danh bạ`, KPI năng lực/việc bị khóa, không thấy nút `+ Thêm hồ sơ`/`Lưu trữ`, không thấy `tp_tax_note` và các tab nhạy cảm.

### 4.3. Đối soát dữ liệu thật & kiểm tra chạy lại importer (DEV/REVIEW)

- **Dữ liệu sau migration `20.0.3.0.0`:** Bảo toàn trọn vẹn **`223`** hồ sơ danh bạ (`81` tổ chức + `142` cá nhân) và **`40`** người liên hệ con (giữ nguyên ID & mã `DT-*`, `0` bản ghi trùng). `Ban Quản lý dự án Mỹ Thuận` (`ID 159`, `DT-0001`, `DATA-D8-CDT`) mang đồng thời `customer,investor` trên 1 hồ sơ. Di chuyển `67` ghi chú thuế/hóa đơn từ `comment` sang `tp_tax_note` (chỉ editor+) và `214` dòng dự án tham chiếu sang `tp_source_projects`; đánh chỉ mục `223/223` vào `tp_search_folded`; giữ đúng **`2`** dòng chờ đối chiếu (`TQ-087` dòng 102 & `TQ-230` dòng 241 — `Phạm Chí Thành`).
- **Kiểm tra xem trước (zero-write preview) trên đúng file `S04.xlsm`:** nhận diện `SHA-256` khớp đợt cũ (`DEV-S04-20261214-01/02`), `rows_read=255`, `entities_unique=223`, **`to_create=0`, `to_link=223`, `to_update=0`, `contacts_to_create=0`, `skipped_internal=13`, `unresolved=2`, `errors=0`**.

---

## 5. Biên nhận phát hành Production (`https://tpdholding.vn`)

- **Release:** `rel-20261214-003` (`main` SHA `fc422d93a8ccc410fd280ce29357dbb41a28f8a5`, trùng cây mã `dev 1b9016f3` trên nền `a1fc6051` DB-VN-RENAME-001; căn cứ ủy quyền `USER-STANDING-20261208-TPD-AUTO`).
- **Backup tự động trước nâng cấp:** `C:\TANPHAT-backups\prod-env\20261214T141405` (`dump_bytes=11,130,562`, `toc_lines=17,665`, dump SHA-256 `D7858332CBA4070B17CAE18B2CF693F8C21E46C363DDBC344490E75A06C4BCD8`, filestore SHA-256 `47464532893687B0460B75FE27B913A0193877F1DCB662D6B48841C71C73789D`).
- **Image & module nâng cấp:** `tanphat-one-prod:rel-20261214-003` (`4.52 GB`); nâng đúng 3 module (`tp_branding 20.0.2.12.0`, `tp_web_home 20.0.3.6.0`, `tp_partner 20.0.3.0.1`), `post-migrate 20.0.3.0.0` chạy sạch (`directory=223, investor_linked=1, extracted_notes=218`).
- **Kiểm công khai & tài sản:** `https://tpdholding.vn/web/health` `200` (`X-TP-Env: production`, `X-TP-Release: fc422d93`); `/app/crm` & `/app/doi-tac` `303`; warm `/web/assets/24ad0b5/web.assets_web.min.css` (`200`, `2,239,238` B) & `/web/assets/ff6b2b4/web.assets_web.min.js` (`200`, `10,831,850` B); log `tp-prod-odoo` `0 ERROR/CRITICAL`.
- **Đối soát SQL chỉ đọc (trước → sau):** `223` hồ sơ (`81` tổ chức + `142` cá nhân) + `40` người liên hệ trùng khớp MD5 100% (`bb387f79ad5c284e92957f12bc1bb5e7` / `7bc25cb34293884713183108c70914f0`); `ID 209 DT-0001` mang `customer,investor`; `67` `tp_tax_note`, `214` `tp_source_projects`, `223/223` `tp_search_folded`, `156` hồ sơ thiếu thông tin; đúng `2` dòng chờ đối chiếu (`TQ-087`, `TQ-230`); `mail_mail` giữ `490`, `0` hồ sơ năng lực giả, `0` đối tác nội bộ bị chạm.
- **Bảo vệ hạ tầng (đọc trước → sau):** VM Hyper-V `admin` `Running / Operating normally` (`2.23:40:37 → 3.00:14:54`), `Enti` (`PID 12388`), `ServerWatchdog` (`PID 7696`), `cloudflared` (`3368/4148`), `TPD-ENTI-Autostart` (`Running`), `tp-9router` (`Up 3 days healthy`), `9router` laptop (`HTTP 307`).
- **Giới hạn đã nêu rõ:** Kiểm thử tương tác trình duyệt (Playwright) thực hiện trên bản sao y hệt DEV/REVIEW (`tp_tanphat_review`); không tạo tài khoản thử nghiệm hay dữ liệu giả trên Production.
