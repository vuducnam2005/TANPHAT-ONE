# DB-CONSOLIDATE-001 — Quy hoạch tinh gọn bảng custom `tp_`

Trạng thái: **khảo sát và quyết định xong; đã gỡ 1 bảng nhóm G theo quyết định của người dùng (CHG-20261214-008, `rel-20261214-004`)**. Ngày 2026-12-14.
Kiểm kê từng bảng: [TP_DB_CONSOLIDATE_001_INVENTORY.md](TP_DB_CONSOLIDATE_001_INVENTORY.md).
Đổi tên tiếng Việt đã làm trước đó: [TP_DB_VN_RENAME_001.md](TP_DB_VN_RENAME_001.md).

## 1. Kết luận

- **Mục tiêu khoảng 20 bảng custom không đạt được** nếu vẫn giữ đủ dữ liệu, tính năng, giao diện và phân quyền như hiện nay. Báo cáo này không tuyên bố đạt mục tiêu.
- Lúc kiểm kê, Production và DEV/REVIEW đều có **237 bảng `tp_`**. Sau CHG-20261214-008 còn **236** (đã xóa `tp_cham_cong_hien_truong`). Thành phần lúc kiểm kê:
  - 153 bảng model lưu dữ liệu lâu dài.
  - 36 bảng tạm của hộp thoại (TransientModel).
  - 47 bảng quan hệ nhiều-nhiều.
  - 1 bảng SQL thuần cho phiên đăng nhập.
  - Không có view, materialized view hay partition `tp_`.
- **Gộp: 0 bảng. Xóa: 1 bảng** (nhóm G, theo quyết định nghiệp vụ, mục 8.1). Tôi đã xét từng nhóm (mục 5) và phân tích sâu ba ví dụ bắt buộc (mục 6). Không phép gộp hay xóa nào vừa có bằng chứng an toàn, vừa không rơi vào các trường hợp nhiệm vụ cấm:
  - Các cặp bị cấm gộp: công ngày/phiên công, hiện hành/lịch sử, yêu cầu/bước duyệt, thông báo/người nhận, header/lines.
  - Dữ liệu khác quyền truy cập.
  - Bảng đang rỗng.
  - Tính năng đang bị ẩn hoặc tắt.
- **Số bảng tối thiểu có căn cứ với bộ module hiện tại: 236.** Chỉ còn có thể giảm thêm 2 bảng (sổ dữ liệu mẫu KD, mục 8), và việc đó cần một quyết định nghiệp vụ riêng. Muốn xuống khoảng 20 bảng thì phải gỡ khoảng 216 bảng, tức là gỡ module hoặc tính năng, nằm ngoài phạm vi.
- Mức giảm thật đã có trước nhiệm vụ này:
  - DB-SLIM-001 và ATT-PRUNE-001 đã xóa 17 bảng cũ.
  - DB-VN-RENAME-001 đã xóa 2 bảng quan hệ cũ trên server (238 → 236 trên Production).
  - Sau đó CRM-003 thêm bảng tạm `tp_tam_nhap_doi_tac`, nên Production lên 237.
- Phần kiểm kê chỉ đọc trên server. Thay đổi schema duy nhất là CHG-20261214-008: có backup Production `C:\TANPHAT-backups\prod-env\20261214T160718`, xem mục 8.1.

## 2. Môi trường đã xác minh (2026-12-14)

| Môi trường | Database | PostgreSQL | Code đang chạy |
|---|---|---|---|
| Laptop dev | `tp_tanphat_dev` (55432) | 18.1 | đã migrate DB-VN-RENAME-001 |
| Laptop test | `tp_tanphat_test` (55432) | 18.1 | đã migrate DB-VN-RENAME-001 + CRM-003 |
| DEV/REVIEW | `tp_tanphat_review` (`tp-dev-postgres`) | 16.9 | `dev 9b7da8e9` (`C:\Projects\TANPHAT-ONE` ở `f4db2ee0`) |
| Production | `tp_tanphat_dev` (`tp-postgres`) | 16.9 | `rel-20261214-003` (image `tanphat-one-prod:rel-20261214-003`) |

- Lúc kiểm kê không có `tp_env_ctl` hay container `odoo-run` nào đang chạy.
- Không đụng vào các worktree `C:\TANPHAT-polish-20261214` và các worktree Codex/Kilo.

**Phân biệt bốn mức** (chỉ mức 4 được dùng làm bằng chứng):

1. Kế hoạch: các tài liệu kiến trúc.
2. Code migration: `tp_core 20.0.1.1.0`.
3. Migration đã chạy: biên nhận CHG-20261214-004.
4. Schema thực tế: đọc trực tiếp `pg_class` và registry Odoo của từng database.

## 3. Cách đếm

- Đếm mọi bảng vật lý trong schema `public` có tên bắt đầu bằng `tp_`, gồm:
  - Bảng model lưu dữ liệu.
  - Bảng tạm (wizard).
  - Bảng quan hệ nhiều-nhiều.
  - Bảng SQL thuần.
  - Bảng cũ còn sót lại.
- View và materialized view được liệt kê riêng: không có. Partition: không có.
- Không coi các việc sau là giảm bảng: chuyển schema, đổi tiền tố, đổi tên thành `_old`, ẩn menu, hay tạo view.
- Công cụ, tất cả chạy với `default_transaction_read_only=on`:
  - `scripts/db_consolidate/registry_inventory.py`: chạy trong `odoo-bin shell`, luôn rollback. Lấy model, addon, field trỏ tới, action, view, menu, cron, quyền và tham chiếu `res_model`.
  - `scripts/db_consolidate/inventory_sizes.sql`: lấy số dòng chính xác, dung lượng heap/TOAST/index, constraint, khóa ngoại, sequence và view phụ thuộc.

## 4. Tổng hợp theo addon (Production)

| Addon | Model lưu | Tạm | Quan hệ n-n | Tổng | Dòng (model lưu) |
|---|---:|---:|---:|---:|---:|
| tp_kd_workspace | 34 | 8 | 1 | 43 | 1817 |
| tp_request | 15 | 0 | 16 | 31 | 273 |
| tp_reporting | 17 | 3 | 9 | 29 | 19 |
| tp_equipment | 16 | 5 | 6 | 27 | 335 |
| tp_contract | 13 | 8 | 0 | 21 | 0 |
| tp_digital_office | 8 | 0 | 7 | 15 | 17 |
| tp_hr_attendance | 9 | 3 | 2 | 14 | 4393 |
| tp_enterprise_ops | 12 | 0 | 0 | 12 | 127 |
| tp_partner | 6 | 1 | 3 | 10 | 494 |
| tp_enterprise_governance | 6 | 0 | 1 | 7 | 0 |
| tp_hr_workspace | 1 | 4 | 1 | 6 | 1 |
| tp_admin_delegation | 2 | 2 | 0 | 4 | 13 |
| tp_project | 4 | 0 | 0 | 4 | 14 |
| tp_organization | 3 | 0 | 0 | 3 | 583 |
| tp_data_admin | 2 | 1 | 0 | 3 | 46 |
| tp_personal_tools | 2 | 0 | 1 | 3 | 7 |
| tp_crm_project_bridge | 1 | 1 | 0 | 2 | 5 |
| tp_core | 1 | 0 | 0 | 1 | 6 |
| tp_hr_bank | 1 | 0 | 0 | 1 | 76 |
| Bảng phiên đăng nhập (SQL) | | | | 1 | 9 |
| **Tổng** | **153** | **36** | **47** | **237** | |

Bảng trên là số lúc kiểm kê. Sau CHG-20261214-008, `tp_enterprise_ops` còn 11 model lưu; tổng còn 152 model lưu và 236 bảng.

Ba loại bảng không thể giảm nếu không đổi tính năng:

- **36 bảng tạm:** Odoo tạo một bảng cho mỗi TransientModel và tự dọn dữ liệu. Bỏ bảng là bỏ hộp thoại (tạo hợp đồng, duyệt công, cấp tài khoản…), tức là đổi giao diện.
- **47 bảng quan hệ nhiều-nhiều:** ORM cần một bảng cho mỗi field Many2many lưu trữ. Gộp hai field vào một bảng sẽ trộn hai tập quan hệ khác nghĩa, ví dụ người đang duyệt với tất cả người từng duyệt.
- **16 bảng giá trị tiền** (`tp_gia_tri_*`): tách khỏi bản ghi chính để người xem hồ sơ không thấy số tiền. Đây là dữ liệu khác quyền truy cập, nhiệm vụ cấm gộp.

## 5. Đánh giá theo nhóm nghiệp vụ

| Nhóm | Bảng `tp_` liên quan | Quyết định | Căn cứ chính |
|---|---|---|---|
| Nhân sự và tổ chức | `tp_nhat_ky_ho_so_nhan_vien`, `tp_hop_dong_nhan_su`, `tp_dot_nhap_nhan_su`, `tp_dong_nhap_nhan_su`, 5 bảng tạm, `tp_lk_tam_xoa_nhat_ky_nhan_su_nhat_ky` | Giữ | Hồ sơ chính nằm ở `hr_employee` / `hr_version` / `hr_department` của Odoo, kèm các cột `tp_*` (mã NV, trạng thái tài khoản, ảnh…). Bảng `tp_` chỉ chứa nhật ký, hợp đồng và truy vết nhập. Không tạo bảng sao chép `hr_employee`. |
| Chấm công | 9 model, 2 quan hệ, 3 bảng tạm | Giữ | Mục 6.2 và 6.3. |
| Yêu cầu / phê duyệt | 15 model, 16 quan hệ | Giữ | Loại yêu cầu và bước mẫu (cấu hình) khác vòng đời với hồ sơ và bước thực tế. Lịch sử, phiên bản, chi tiết thay đổi và quyết định từng người là các bảng bất biến. Ghim và đánh dấu là dữ liệu cá nhân. Nhiệm vụ cấm gộp yêu cầu với bước duyệt. |
| Thông báo, biên bản họp | 8 model, 7 quan hệ | Giữ | Thông báo, phiên bản, người nhận (snapshot), xác nhận đã đọc và lịch sử thao tác khác nhau về số dòng mỗi thông báo và về quyền. Nhiệm vụ cấm gộp thông báo với người nhận và cuộc họp với người dự. |
| Lịch và phòng họp | `tp_phong_hop`, `tp_lk_lich_nhan_vien_duoc_moi` (lịch nằm ở `calendar_event`) | Giữ | Chỉ có 2 bảng, đều cần cho chức năng đặt phòng và chống trùng lịch. |
| Công việc cá nhân | `tp_nhat_ky_chong_lap_cong_cu_ca_nhan`, `tp_lich_su_cong_viec`, `tp_lk_cong_viec_phu_thuoc` (việc nằm ở `project_task`) | Giữ | Nhật ký chống lặp, lịch sử append-only, và quan hệ phụ thuộc (đã dùng chung một bảng cho trước/sau). |
| Kho và thiết bị | 16 model, 5 bảng tạm, 6 quan hệ | Giữ | Các cặp header/lines (đề xuất, bàn giao, nhập, kiểm kê, đối chiếu nguồn), vị trí, phần mềm, chỉ số. |
| CRM | `tp_vai_tro_doi_tac`, `tp_linh_vuc_doi_tac`, `tp_tai_lieu_nang_luc_doi_tac`, `tp_danh_gia_nha_thau_phu`, `tp_dot_nhap_doi_tac`, `tp_dong_nhap_doi_tac`, 3 quan hệ trên `res_partner`, `tp_loai_dich_vu` | Giữ | Danh bạ nằm ở `res_partner`. Các dòng nhập là truy vết, kể cả dòng chờ đối chiếu. Không nhập lại Excel. |
| Kế hoạch, báo cáo, KD, quản trị dự án | `tp_reporting` 29, `tp_kd_workspace` 43, `tp_enterprise_governance` 7, `tp_project` 4 | Giữ | Đa số rỗng trên Production nhưng là tính năng đang cài, có màn hình, quyền và test. Bảng rỗng không phải căn cứ để xóa. |
| Hợp đồng | 13 model, 8 bảng tạm | Giữ | Hợp đồng, phiên bản, lần trình, nhật ký, outbox, khóa chống lặp, cùng 5 bảng giá trị tiền tách quyền. |
| Khác | Ủy quyền quản trị (hiện hành/lịch sử), thùng rác và nhật ký quản trị dữ liệu, Trợ lý AI (6), đầu vào lương (4), tuyển dụng (2), danh mục ngân hàng, danh mục công việc | Giữ | Hiện hành/lịch sử không gộp. Thùng rác và nhật ký khác vòng đời. Dữ liệu AI và lương có quyền riêng. |

## 6. Phân tích sâu các ví dụ bắt buộc

### 6.1 Dữ liệu nhập nhân sự (`tp_dot_nhap_nhan_su`, `tp_dong_nhap_nhan_su`)

- **Chức năng:** đây là bảng truy vết, không phải nguồn hồ sơ chính. Hồ sơ nằm ở `hr_employee`, và `hr_employee.tp_import_batch_id` trỏ về đợt nhập.
  - Đợt nhập lưu tệp gốc, checksum, số dòng, người áp dụng và kết quả.
  - Mỗi dòng lưu ô nguồn, phòng/chức danh gốc, hành động (`create`/`skip`/…) và chi tiết.
- **Bằng chứng trên Production:** có 2 đợt đã áp dụng, mỗi đợt 78 dòng nguồn. Đợt đầu có 39 dòng `create`, đợt sau có 39 dòng `skip`: cùng một tệp nhập lại, hệ thống nhận ra đã tồn tại nên không tạo trùng. 39 nhân viên trỏ về đợt nhập, 0 dòng trỏ tới nhân viên đã mất.
- **Quyết định: giữ cả hai bảng.**
  - Các dòng là bằng chứng của việc tạo, bỏ qua và chống nhập trùng.
  - Gộp dòng vào đợt nhập sẽ nhét danh sách vào JSON hoặc gộp header/lines, cả hai đều bị cấm.
  - Không có dữ liệu nhân sự nào chỉ nằm ở bảng dòng (đã áp dụng hết), nhưng xóa các dòng sẽ mất khả năng đối chiếu và mất bằng chứng chống trùng.

### 6.2 Công ngày, phiên công, điều chỉnh công

| Bảng | Vai trò | Production |
|---|---|---|
| `tp_du_lieu_may_cham_cong_ngay` | **Dữ liệu gốc** từ máy ENTI. Khóa `(source_id, key_nv, work_date)`; có cả dòng chưa ghép được nhân viên (`pending_map`). Lưu giờ vào/ra máy ghi, phút muộn, về sớm, công do máy tính, ký hiệu ca, JSON thô và `raw_hash` để chỉ ghi lại khi máy đổi số liệu. | 1716 dòng: 1713 `applied`, 3 `superseded_correction` |
| `tp_cham_cong_ngay` | **Công ngày hiệu lực**. Khóa theo nhân viên và ngày. Lưu đơn vị công, giờ ghi nhận/kế hoạch, ghi chú, địa điểm, `source_kind`, `version` (dùng cho realtime). Đây là nguồn của bảng công và Excel. | 1715 dòng: 1695 lấy từ máy, 20 lấy từ điều chỉnh |
| `tp_phien_cham_cong` | Từng lần vào/ra. Model cho phép nhiều phiên mỗi ngày. Phiên bị thay thế được giữ lại (`superseded_by_id`, `active=false`) làm lịch sử. | 850 dòng; hiện tối đa 1 phiên hiệu lực/ngày |
| `tp_dieu_chinh_cham_cong` | Đề nghị điều chỉnh, bổ sung, nghỉ hoặc muộn. Lưu giá trị trước/sau, người duyệt, lý do, liên kết `tp.request`, trạng thái thu hồi/vô hiệu. Thùng rác và nhật ký quản trị dữ liệu trỏ tới bảng này. | 32 dòng |

**Quyết định: giữ cả bốn bảng.** Lý do:

- Nhiệm vụ yêu cầu giữ cả "dữ liệu gốc và dữ liệu hiệu lực". Hai bảng ngày dùng khóa khác nhau (khóa máy so với nhân viên) và trạng thái khác nhau.
- Với 20 ngày đã điều chỉnh, giá trị máy và giá trị hiệu lực khác nhau. Gộp lại sẽ ghi đè một trong hai.
- Màn hình tổng quan đọc phút muộn và công của máy từ bảng gốc (`attendance_overview.py`). Bảng công hiệu lực có cột `version` phục vụ cập nhật realtime.
- Phiên công giữ được nhiều lần vào/ra và lịch sử thay thế. Gộp vào công ngày sẽ mất các lần vào/ra hoặc phải nhét vào JSON.
- Nhiệm vụ cấm gộp công ngày với phiên công.
- `tp_su_kien_cham_cong_tho` (0 dòng) là đường nhận sự kiện thô qua API. Nó có màn hình và cron nguồn, nên vẫn là tính năng đang cài, không xóa.

### 6.3 Ảnh nhân viên từ máy chấm công (`tp_anh_nhan_vien_may_cham_cong`)

- **Phân biệt các loại dữ liệu ảnh:**
  - **Avatar hiển thị** nằm ở `hr_employee.image_1920` và ảnh của partner tài khoản, lưu trong `ir_attachment` của các model đó.
  - **Ảnh nguồn từ máy** là `enti_image_1920`, cũng lưu dưới dạng `ir_attachment` gắn với bảng này: 38 tệp trên Production.
  - **Metadata và trạng thái** gồm khóa/mã/tên/bộ phận trên máy, URL nguồn, hash ảnh, hash đã áp dụng vào Odoo, kích thước, MIME, trạng thái ghép (`mapping_state`) và trạng thái đồng bộ.
  - Production có 39 dòng: 38 `mapped/unchanged` và 1 `mapped/no_image`.
- **Cơ chế ảnh của Odoo đã được tái sử dụng sẵn:** tệp ảnh đã nằm trong `ir_attachment`. Bảng custom chỉ giữ metadata và trạng thái, thứ `ir_attachment` không có. `applied_odoo_hash` là cơ chế chống ghi đè avatar mà người dùng đã chỉnh tay.
- **Không gộp với `tp_ma_nhan_vien_nguon_cham_cong`:**
  - Bảng mã khóa theo `(source_id, external_code)`, bắt buộc có nhân viên, là ánh xạ do quản trị xác nhận.
  - Bảng ảnh khóa theo `(source_id, key_nv)`, cho phép dòng chưa ghép, và có kiểm quyền ảnh riêng (`check_enti_image_access`).
  - Gộp sẽ phải đổi `res_model`/`res_id` của 38 tệp ảnh và trộn hai luồng quyền. Rủi ro gắn ảnh sai người lớn hơn lợi ích bớt 1 bảng.
- **Quyết định: giữ.**

## 7. Mapping trước → sau

- Không có bảng nào gộp, xóa hay đổi tên trong nhiệm vụ này. Mọi bảng có quyết định "Giữ", kèm căn cứ trong [TP_DB_CONSOLIDATE_001_INVENTORY.md](TP_DB_CONSOLIDATE_001_INVENTORY.md).
- Các cột mapping field, xử lý ID, xử lý quan hệ và rollback không phát sinh, vì không có dữ liệu di chuyển.
- Tên bảng đã là tiếng Việt không dấu từ DB-VN-RENAME-001. Bảng đối chiếu tên cũ/mới nằm ở [TP_DB_VN_RENAME_001_MAPPING.md](TP_DB_VN_RENAME_001_MAPPING.md).
- Technical model name, XML ID, route và API giữ nguyên.

## 8. Nhóm G — chỉ giảm được nếu có quyết định nghiệp vụ

| Bảng | Hiện trạng | Muốn bỏ thì cần |
|---|---|---|
| `tp_cham_cong_hien_truong` (`tp.field.checkin`) — **đã quyết định gỡ 2026-12-14, CHG-20261214-008** | Chấm công GPS/Selfie dựng sẵn, bị khóa bằng tham số `tp_attendance.field_gps_enabled` cho tới khi công ty có quy chế dữ liệu vị trí. 0 dòng ở mọi môi trường, không có màn hình. | Công ty quyết định không dùng chấm công hiện trường. Sau đó gỡ model, quyền và bảng bằng migration có kiểm tra rỗng. Giảm 1 bảng. |
| `tp_bo_du_lieu_mau_kinh_doanh`, `tp_ban_ghi_du_lieu_mau_kinh_doanh` (`tp.kd.dataset*`) | Sổ đăng ký hai bộ dữ liệu mẫu KD tạo ngày 2026-11-06, vẫn còn trên Production (2 bộ, 1815 dòng). Nhiều dòng trỏ tới bản ghi mẫu đã bị xóa, ví dụ `tp.kd.grant` còn 0 dòng. | Quyết định riêng về dữ liệu mẫu trên Production: kiểm tra còn bản ghi mẫu thật hay không, dọn theo quy trình dữ liệu, rồi mới xét gỡ công cụ seed. Giảm tối đa 2 bảng. |

Sau khi gỡ chấm công GPS/Selfie, Production còn 236 bảng. Nếu dọn thêm sổ dữ liệu mẫu KD thì còn 234 bảng.

### 8.1 Gỡ chấm công GPS/Selfie (CHG-20261214-008)

- **Quyết định:** người dùng chọn "Bỏ, xóa bảng" ngày 2026-12-14.
- **Code:**
  - Xóa model `tp.field.checkin` khỏi `tp_enterprise_ops/models/attendance_leave_bridge.py`.
  - Xóa 4 dòng quyền trong `security/ir.access.csv`.
  - Nâng `tp_enterprise_ops` từ `20.0.1.2.4` lên `20.0.1.3.0`.
- **Migration** `tp_enterprise_ops/migrations/20.0.1.3.0/pre-migrate.py`:
  - Chỉ `DROP TABLE` (không CASCADE) khi bảng tồn tại, có 0 dòng, không có khóa ngoại nào từ bảng khác trỏ vào và không có `ir_attachment` nào gắn `tp.field.checkin`. Nếu không thỏa thì dừng nâng cấp.
  - Bảng đã vắng thì bỏ qua, nên chạy lại an toàn.
  - Xử lý cả tên cũ `tp_field_checkin`.
  - Xóa tham số `tp_attendance.field_gps_enabled` nếu có.
  - Sau đó Odoo tự dọn `ir.model`, 15 field và 4 quyền.
- **Đã kiểm tra trước trên Production và DEV (chỉ đọc):** bảng có 0 dòng, 0 khóa ngoại trỏ vào, 0 tệp đính kèm, tham số chưa tồn tại.
- **Diễn tập trên `tp_tanphat_test`:**
  - Thoát 0, không có ERROR.
  - Không còn sót model, field, xmlid hay sequence.
  - Kiểm tra sau đổi tên DB-VN-RENAME không phát hiện vấn đề.
  - Snapshot các bảng khác (6013 dòng) trùng khớp.
  - Nâng cấp lần hai không làm gì thêm.
  - Test `/tp_enterprise_ops`: 25 test, 1 fail có sẵn (`TestAiAnswerScope001.test_07`, mã gốc cũng fail y hệt).
- **DEV/REVIEW (`dev f177fd29`):**
  - `deploy-dev -Modules tp_enterprise_ops`: bảng rỗng bị xóa, 0 lỗi, health 200.
  - Không còn sót model, field hay xmlid.
  - Bảng `tp_`/public: 237/768 → 236/767. Kiểm tra ORM: 188 model OK.
- **Production `rel-20261214-004 / 15e2d8e1`:**
  - Cây mã = `dev f177fd29`. Căn cứ phát hành `USER-STANDING-20261208-TPD-AUTO`. Chỉ nâng `tp_enterprise_ops`.
  - Backup trước nâng cấp `C:\TANPHAT-backups\prod-env\20261214T160718`: dump `11,169,620` B, TOC `17,716`, SHA `33B5541C…7E7657395`; filestore SHA `C9478E32…D6BC3356`. Hệ thống tạm dừng `46.8` s để backup.
  - Kết quả: 0 ERROR/CRITICAL trong log nâng cấp và log ứng dụng. Không còn sót model, field hay xmlid. Bảng `tp_`/public: 237/768 → 236/767.
  - Postcheck đổi tên sạch.
  - Snapshot 236 bảng: 9548 dòng trước và sau, trùng khớp. Khác biệt duy nhất là bảng rỗng đã xóa.
  - Kiểm tra ORM: 187/188 model. `tp.request` vẫn 19/42 vì 23 yêu cầu đang ở thùng rác, giống trước.
  - `https://tpdholding.vn/web/health` 200, `X-TP-Release: 15e2d8e1`; `/web/login` và `/odoo` 302.
- **Rollback:**
  - Nếu chưa có dữ liệu mới, restore backup `20261214T160718` rồi chạy image `rel-20261214-003`.
  - Nếu đã có dữ liệu mới, chỉ cần chạy image `rel-20261214-003` với `-u tp_enterprise_ops`. Odoo sẽ tạo lại bảng rỗng và model; không có dữ liệu nào cần khôi phục.

### 8.2 Khảo sát dọn sổ dữ liệu mẫu KD (CHG-20261214-010, chỉ đọc)

Công cụ: `scripts/db_consolidate/kd_dataset_survey.py` (chạy trong `odoo-bin shell` với `default_transaction_read_only`, luôn rollback). Chạy trên Production, DEV, laptop dev và laptop test; **kết quả giống nhau ở cả 4 database**.

**Nguồn gốc**

- Hai bộ mẫu `KD_NATIVE_001_REALISTIC_V1` và `KD_NATIVE_001_UI_PROBES_V1` được seed ngày 2026-11-06 vào `tp_tanphat_dev`. Database này sau đó trở thành Production, nên bộ mẫu theo sang.
- DEC-037 (10/11/2026) là quyết định của người dùng: xóa dữ liệu nghiệp vụ mẫu, giữ tài khoản, quyền và cấu hình. Đợt dọn đó đã chạy, nên hầu hết bản ghi mẫu đã mất.
- Công cụ seed/dọn `scripts/kd_native001_dataset.py` đã bị gỡ ở CHG-20261201-015. Hiện **không còn code nào ghi vào sổ**.
- Chỉ còn hai chỗ đọc tới sổ:
  - Test `tp_kd_workspace/tests/test_dataset.py`.
  - Danh sách `dedicated_models` trong `tp_branding/release_registry.py`.
- Model được thiết kế bất biến (cấm `write`/`unlink`) để "giữ provenance kể cả khi bản ghi đã được dọn".

**Hiện trạng (Production)**

| Hạng mục | Số liệu |
|---|---|
| Dòng trong sổ | 1815 (2 bộ). Trạng thái ghi trong sổ: 1337 `unlinked`, 478 `present` |
| Bản ghi được trỏ tới còn tồn tại | **11** |
| Bản ghi đã mất | 1804, kể cả 467 dòng vẫn ghi `present`: trạng thái trong sổ đã sai |
| 3 bản ghi thật, sổ chỉ tham chiếu (không sở hữu) | `res.company` chính, `res.currency`, một `hr.department`. Dữ liệu thật trỏ vào chúng (nhân sự, công, yêu cầu…) |
| 4 tài khoản mẫu (sở hữu) | `kd_native001_editor` / `reviewer` / `metadata` / `planner`. **Đã lưu trữ** (`active=false`), không đăng nhập được; mỗi tài khoản đăng nhập 1 lần vào 7–8/11. Tài khoản `planner` vẫn mang nhóm "Quản trị nền tảng" |
| 4 partner của các tài khoản đó | "KH-KD — lập hồ sơ / rà soát / hỗ trợ hồ sơ / điều phối tổng hợp". **Vẫn đang hoạt động**, không có vai trò CRM, là thành viên của 4 kênh chat (OdooBot) |
| Xmlid trong namespace `tp_kd_native001_*` | 477: 466 trỏ tới bản ghi đã mất, 11 còn sống. 3 trong số đó là **bí danh trỏ vào công ty, tiền tệ và phòng ban thật** |
| Khóa ngoại từ bảng khác trỏ vào 2 bảng sổ | 0 |
| Dung lượng 2 bảng | 808 KB |

**Phương án**

| Phương án | Việc làm | Kết quả | Rủi ro |
|---|---|---|---|
| A. Giữ nguyên | Không làm gì | 236 bảng | Sổ tiếp tục ghi trạng thái sai; xmlid bí danh vào công ty thật vẫn còn |
| **B. Gỡ sổ, giữ bản ghi thật** (đề xuất nếu muốn dọn) | 1) Xuất 2 bảng và 477 xmlid ra tệp lưu trữ riêng ngoài Git, có SHA (thay cho chức năng provenance). 2) Gỡ 2 model, test và mục `release_registry`. 3) Migration `tp_kd_workspace`: kiểm tra số bản ghi còn sống đúng 11 như khảo sát (khác thì dừng), không có khóa ngoại trỏ vào, rồi `DROP TABLE` không CASCADE. 4) Xóa 477 dòng `ir_model_data` mẫu. Chỉ xóa xmlid; công ty, tiền tệ, phòng ban, tài khoản và partner không bị xóa | 234 bảng (−2), −1815 dòng sổ, −477 xmlid | Mất provenance trong DB (có tệp lưu trữ thay thế); đảo thiết kế "giữ provenance" của KD-NATIVE-001 |
| B + tùy chọn | Thêm: lưu trữ (`active=false`) 4 partner mẫu; bỏ nhóm "Quản trị nền tảng" khỏi tài khoản mẫu đã lưu trữ | Như B; danh bạ không còn 4 partner mẫu | Là thay đổi dữ liệu và quyền trên Production, cần đồng ý riêng. Không xóa tài khoản vì còn bị tham chiếu (lịch sử, kênh chat) |

Không phương án nào xóa tài khoản người dùng, công ty, tiền tệ hay phòng ban. Không dùng CASCADE, không dọn theo tiền tố tên.

## 9. Tra cứu dữ liệu nghiệp vụ

Bốn truy vấn dưới đây đã chạy thử chỉ đọc trên Production. Chạy trong psql của database Production hoặc DEV bằng tài khoản quản trị DB. Không dán kết quả có dữ liệu cá nhân vào Git hay chat công khai.

**Danh sách nhân sự.** Nguồn chính là `hr_employee`. Phòng ban và chức danh lấy qua `hr_version` (phiên bản hồ sơ hiện hành).

```sql
SELECT e.tp_employee_code AS ma_nv, e.name AS ho_ten,
       COALESCE(d.name->>'vi_VN', d.name->>'en_US') AS phong_ban, v.job_title AS chuc_danh,
       m.name AS quan_ly_truc_tiep, u.login AS tai_khoan, e.tp_account_status AS trang_thai_tai_khoan
FROM hr_employee e
LEFT JOIN hr_version v ON v.id = e.current_version_id
LEFT JOIN hr_department d ON d.id = v.department_id
LEFT JOIN hr_employee m ON m.id = e.parent_id
LEFT JOIN res_users u ON u.id = e.user_id
WHERE e.active
ORDER BY phong_ban, ho_ten;
```

**Phòng ban và số nhân sự:**

```sql
SELECT d.tp_code AS ma_phong, COALESCE(d.name->>'vi_VN', d.name->>'en_US') AS phong_ban,
       COALESCE(p.name->>'vi_VN', p.name->>'en_US') AS truc_thuoc, mg.name AS truong_phong,
       count(e.id) FILTER (WHERE e.active) AS so_nhan_su
FROM hr_department d
LEFT JOIN hr_department p ON p.id = d.parent_id
LEFT JOIN hr_employee mg ON mg.id = d.manager_id
LEFT JOIN hr_version v ON v.department_id = d.id
LEFT JOIN hr_employee e ON e.current_version_id = v.id
WHERE d.active
GROUP BY 1, 2, 3, 4
ORDER BY 2;
```

**Bảng công theo tháng** (công hiệu lực; dữ liệu gốc của máy nằm ở `tp_du_lieu_may_cham_cong_ngay`):

```sql
SELECT e.tp_employee_code AS ma_nv, e.name AS ho_ten, count(*) AS so_ngay,
       sum(c.units) AS tong_cong, round(sum(c.recorded_hours)::numeric, 2) AS tong_gio
FROM tp_cham_cong_ngay c
JOIN hr_employee e ON e.id = c.employee_id
WHERE c.work_date >= DATE '2026-11-01' AND c.work_date < DATE '2026-12-01'
GROUP BY 1, 2
ORDER BY 2;
```

**Yêu cầu phê duyệt** (bỏ qua yêu cầu trong thùng rác):

```sql
SELECT r.code AS ma_yeu_cau, t.name AS loai, r.requester_name_snap AS nguoi_de_nghi,
       r.department_name_snap AS phong_ban, r.approval_state AS trang_thai_duyet,
       r.execution_state AS trang_thai_thuc_hien, r.submitted_at
FROM tp_yeu_cau r
JOIN tp_loai_yeu_cau t ON t.id = r.type_id
WHERE NOT COALESCE(r.tp_trashed, false)
ORDER BY r.submitted_at DESC NULLS LAST;
```

Bảng chi tiết liên quan:

- Phiên vào/ra: `tp_phien_cham_cong`.
- Điều chỉnh công: `tp_dieu_chinh_cham_cong`.
- Bước duyệt và quyết định: `tp_buoc_duyet_yeu_cau`, `tp_quyet_dinh_buoc_duyet`.
- Lịch sử yêu cầu: `tp_lich_su_yeu_cau`.
- Nhật ký hồ sơ nhân viên: `tp_nhat_ky_ho_so_nhan_vien`.

## 10. Migration, backup, rollback

- Không có thay đổi schema, nên không có migration, không phát hành và không cần backup hay rollback mới.
- Lần thay đổi schema gần nhất là DB-VN-RENAME-001. Backup và phương án quay lui của nó nằm ở [TP_DB_VN_RENAME_001.md](TP_DB_VN_RENAME_001.md) mục 7: backup Production `C:\TANPHAT-backups\prod-env\20261214T132301` và lệnh `reverse-apply`.
- Nếu sau này có quyết định cho nhóm G, mỗi việc phải đi một change riêng, theo đúng trình tự của DB-VN-RENAME-001: preflight → backup → diễn tập trên `tp_tanphat_test` → DEV → backup Production → phát hành → đối soát.

## 11. Kiểm tra đã chạy

- **Kiểm kê registry**, chỉ đọc và rollback, chạy trên 4 database: laptop dev và test, DEV, Production.
- **Kiểm kê dung lượng và constraint**, với `default_transaction_read_only`, chạy trên cả 4 database.
- **Truy vấn chỉ đọc trên Production:**
  - Dữ liệu nhập nhân sự.
  - Trạng thái dữ liệu gốc và công hiệu lực, cùng nguồn của từng ngày công.
  - Số phiên công tối đa mỗi ngày.
  - Trạng thái đồng bộ ảnh.
  - Sổ dữ liệu mẫu KD.
  - Bốn truy vấn tra cứu ở mục 9.
- **Rà mã nguồn** (code `origin/dev` `f4db2ee0`): tham chiếu từng model không có dữ liệu và không có giao diện. 5 model chỉ được nhắc ở file định nghĩa; 4 trong số đó vẫn được code ghi/đọc qua One2many, còn `tp.field.checkin` là tính năng bị khóa.
- **Không chạy test Odoo**, vì không có thay đổi code hay schema để kiểm thử. Không ghi gì lên DEV hay Production.

## 12. Hạ tầng

- VM `admin`: chỉ đọc bằng `Get-VM`.
  - Trước: `Running / Operating normally`, uptime `3.00:21`.
  - Sau kiểm kê: `Running / Operating normally`, uptime `3.00:35` (chạy liên tục).
  - Sau phát hành `rel-20261214-004`: `Running / Operating normally`, uptime `3.02:03` (chạy liên tục). ENTI và ServerWatchdog giữ nguyên tiến trình.
- Ổ C: trống `17.8 GB` → `16.5 GB` (thêm backup và image mới).
- Không dừng hay khởi động lại container nào.
- Các thành phần sau không bị đụng tới: `tp-9router`, `retail_ai_*`, ENTI và 9router local.
