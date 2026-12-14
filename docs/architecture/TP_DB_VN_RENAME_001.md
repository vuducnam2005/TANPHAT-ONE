# DB-VN-RENAME-001 — Đổi tên bảng `tp_` sang tiếng Việt không dấu

Trạng thái: xem mục **10. Kết quả theo môi trường**. Ánh xạ đầy đủ 236 bảng (số dòng và dung lượng từng môi trường):
[TP_DB_VN_RENAME_001_MAPPING.md](TP_DB_VN_RENAME_001_MAPPING.md).

## 1. Phạm vi và nguyên tắc

- Đổi **tên vật lý** của bảng custom `tp_*` (và bảng quan hệ many2many của model `tp.*`) sang tiếng Việt không dấu, chữ thường, snake_case, giữ tiền tố `tp_`, mọi tên ≤ 63 ký tự. Không chứa tên công ty, người hay năm.
- Đây là `ALTER TABLE … RENAME` trên dữ liệu thật, không phải view mang tên mới. Dữ liệu, `id`, cột, sequence, khóa, quyền, lịch sử và tệp đính kèm giữ nguyên.
- Giữ nguyên: model `_name`, XML ID, route, API/RPC, mã nghiệp vụ, giao diện và luồng nghiệp vụ. Odoo vẫn là nền tảng duy nhất.
- Không đổi tên bảng lõi Odoo. Các bảng quan hệ do lõi đặt tên (`hr_department_tp_…_rel`, …) được ghim tên cũ (xem mục 6).
- Quy ước tên:
  - `tp_tam_` = model tạm (transient/wizard).
  - `tp_lk_` = bảng liên kết many2many.
  - `tp_lich_su_` = lịch sử sự kiện.
  - `tp_nhat_ky_` = nhật ký kiểm toán.
  - `tp_gia_tri_` = bảng số tiền tách riêng theo quyền.
  - ENTI gọi là `may_cham_cong`.

## 2. Thành phần mã

| Thành phần | Vai trò |
|---|---|
| `custom_addons/tp_core/migration_tools/db_vn_rename_map.json` | Ánh xạ có phiên bản (map v2, baseline `467ae756`): 237 mục. 236 bảng đang tồn tại (153 model, 35 transient, 47 quan hệ, 1 bảng raw). Mục thứ 237 là `tp_partner_import_wizard` → `tp_tam_nhap_doi_tac`, transient mới của CRM-003 (`490cede9`); bảng này được Odoo tạo thẳng bằng tên mới (`not_applicable` ở mọi DB). Thêm 2 bảng legacy cần xóa và 5 bảng ngoài `tp_` được ghim. Sinh bởi `scripts/db_vn_rename/build_map.py` từ `names.py`; script kiểm phủ đủ, duy nhất, regex, ≤ 63 ký tự và không đụng tên cũ. |
| `custom_addons/tp_core/migration_tools/db_vn_rename.py` | Helper dùng chung cho preflight / apply / drop_legacy / postcheck. Đổi tên bảng cùng mọi constraint, index, sequence sở hữu theo đúng quy tắc đặt tên của Odoo (`make_identifier`, cắt tên > 63 ký tự bằng crc32) để Odoo không tạo index/constraint trùng. Cập nhật thêm `ir_model_fields.relation_table`, `ir_model_relation.name`, `ir_model_constraint.name`. |
| `tp_core/migrations/20.0.1.1.0/pre-migrate.py` | Chạy apply rồi postcheck trong cùng giao dịch nâng cấp; postcheck lỗi thì nâng cấp dừng và rollback. |
| `tp_digital_office/migrations/20.0.2.4.2/pre-migrate.py` | Xóa 2 bảng legacy (chỉ khi đúng điều kiện ở mục 5). |
| `tp_core/models/db_naming_guard.py` | Chặn Odoo tạo **bảng mới rỗng** khi code mới chạy trên DB chưa migrate: `_auto_init` báo lỗi "Upgrade tp_core (-u tp_core)" nếu bảng mới chưa có mà bảng cũ còn. |
| Model `tp.*` | `_table = '<tên mới>'` trên lớp định nghĩa (188 model). Bảng quan hệ many2many được ghim `relation` / `column1` / `column2` (53 field), vì đổi `_table` làm đổi tên mặc định. |
| SQL thô | 132 chỗ tham chiếu đổi sang tên mới (`scripts/db_vn_rename/sql_refs.py`), gồm `LOCK TABLE`, neutralize DEV, trash, báo cáo và test. `tp_web_login/session_guard.py` tự đổi `tp_user_active_session` → `tp_phien_dang_nhap_hieu_luc` (giữ dữ liệu). `scripts/tp_dev_refresh.py` hiểu cả tên cũ lẫn tên mới. |
| `scripts/db_vn_rename/db_vn_rename_cli.py` | Công cụ ngoài Odoo, chỉ đọc: `preflight`, `dry-run`, `postcheck`, `snapshot` (đếm dòng + md5 danh sách id theo thứ tự). `rehearse` chạy thật rồi ROLLBACK và bắt buộc `--confirm-db`. Dùng biến môi trường libpq, không in thông tin đăng nhập. |
| `scripts/db_vn_rename/inventory.sql`, `registry_dump.py`, `report.py` | Inventory chỉ đọc (đếm chính xác bằng `count(*)`, không dùng `n_live_tup`), dump registry Odoo, sinh phụ lục ánh xạ. |

Phiên bản module được nâng (để migration chạy và Odoo nạp lại định nghĩa):

- tp_core 20.0.1.1.0
- tp_admin_delegation 20.0.3.1.1
- tp_contract 20.0.1.3.2
- tp_crm_project_bridge 20.0.1.4.1
- tp_data_admin 20.0.1.3.1
- tp_digital_office 20.0.2.4.2
- tp_enterprise_governance 20.0.1.0.6
- tp_enterprise_ops 20.0.1.2.4
- tp_equipment 20.0.1.7.9
- tp_hr_attendance 20.0.5.2.4
- tp_hr_bank 20.0.1.1.3
- tp_hr_workspace 20.0.1.32.6
- tp_kd_workspace 20.0.1.12.2
- tp_organization 20.0.2.6.1
- tp_partner 20.0.2.0.1
- tp_personal_tools 20.0.2.4.4
- tp_project 20.0.1.1.3
- tp_reporting 20.0.1.2.1
- tp_request 20.0.2.9.5
- tp_web_login 20.0.2.4.4

Danh sách `-Modules` khi phát hành gồm đúng 20 module trên (không dùng `-u all`).

## 3. Xử lý trạng thái từng bảng (cùng một bộ migration cho laptop và server)

| Trạng thái | Xử lý |
|---|---|
| Chỉ có tên cũ | `rename` |
| Chỉ có tên mới | `done` (idempotent, chạy lại không làm gì) |
| Có cả hai | `conflict`: dừng trước mọi DDL. Không bao giờ ghi vào hai bảng. |
| Không có cả hai (module chưa cài) | `not_applicable`: không tạo bảng rỗng |
| Phiên bản module đã cài thấp hơn baseline | Dừng, vì migration cũ của module có thể còn dùng tên cũ. DB cũ phải nâng lên baseline trước. |

`SET LOCAL lock_timeout = '15s'`. Toàn bộ chạy trong giao dịch nâng cấp của Odoo, nên lỗi ở bất kỳ đâu sẽ rollback toàn bộ.

## 4. Gộp bảng: đã phân tích, **không gộp bảng nào**

Không có cặp bảng nào được chứng minh là trùng lặp thực sự. Vì vậy không có ERD trước/sau cho gộp bảng.

| Nhóm ứng viên | Lý do giữ tách |
|---|---|
| 16 bảng số tiền (`tp_*_amount` → `tp_gia_tri_*`) | Tách theo quyền: bảng chính ai cũng đọc, số tiền chỉ nhóm có quyền tiền đọc (spec cấm gộp dữ liệu khác quyền). |
| Lịch sử sự kiện theo nghiệp vụ (`tp_*_event` → `tp_lich_su_*`) | Mỗi bảng có FK thật tới chứng từ riêng. Gộp phải dùng `res_model/res_id` đa hình và mất toàn vẹn FK. |
| Nhật ký (`tp_contract_audit`, `tp_hr_employee_audit`, `tp_ai_audit_log`, `tp_data_admin_log`, …) | Khác cột, khác người được xem, khác thời hạn lưu. |
| Lô nhập (`tp_equipment_import_*`, `tp_hr_import_*`, `tp_partner_import_*`) | Khác cấu trúc dòng và khác quy tắc đối chiếu. |
| Ngày công / phiên chấm công, yêu cầu / bước duyệt, thông báo / người nhận, đầu phiếu / dòng | Spec cấm gộp. |
| `tp_request_type_favorite` / `tp_request_bookmark` | Khác thực thể: ghim loại yêu cầu và đánh dấu một yêu cầu. |
| 35 model tạm `tp_tam_*` | Model riêng; gộp phải đổi `_name`, ngoài phạm vi mặc định. |

## 5. Bảng xóa

Chỉ xóa 2 bảng quan hệ legacy `tp_announcement_dept_rel` và `tp_announcement_user_rel` (tp_digital_office). Điều kiện, kiểm lại ngay lúc chạy:

- Bảng tồn tại và có 0 dòng (`count(*)`).
- Không còn `ir_model_fields` nào trỏ tới.
- Không có FK nào trỏ vào và không có view nào dùng.
- Sau khi `DROP TABLE` (không CASCADE), xóa `ir_model_relation` và 4 `ir_model_constraint` liên quan.

Không xóa bảng chỉ vì rỗng; mọi bảng rỗng của model đang sống đều được giữ.

## 6. Giữ nguyên / chưa xử lý

- 5 bảng quan hệ tên lõi được ghim tên cũ: `hr_department_tp_equipment_inventory_rel`, `maintenance_equipment_category_tp_equipment_inventory_rel`, `ir_attachment_tp_equipment_proposal_approval_rel`, `hr_department_tp_hr_attendance_rule_rel`, `res_users_tp_report_schedule_rel`. Chúng không bắt đầu bằng `tp_`; đổi tên phải tính riêng cùng bảng lõi.
- Đề xuất riêng (không làm trong đợt này): bảng lõi Odoo, field custom `x_`/`tp_` trên bảng lõi và tên cột giữ nguyên.
- `tp_meeting_employee_rel`: chỉ có trên laptop `tp_tanphat_test` (rác của phiên song song, không có trong registry hay production). Không đụng.

## 7. Backup và rollback

- **Trước migration:**
  - Laptop: dump `pg_dump -Fc` + SHA-256 + phiên bản module + snapshot.
  - Server: `tp_env_ctl.ps1 release-prod` tự backup DB + filestore + SHA, và còn chụp snapshot chỉ đọc trước/sau.
  - Dump không vào Git. PG18 (laptop) không restore lên PG16 (server).
- **Rollback mã:** release trước (`tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease <tag trước>`) chỉ dùng được **kèm** rollback schema. Mã cũ đọc tên bảng cũ, còn `db_naming_guard` không có trong mã cũ nên mã cũ sẽ tạo bảng rỗng tên cũ. Vì vậy:
  1. **Chưa có dữ liệu mới:** restore backup trước nâng cấp (DB + filestore), rồi chạy image release trước.
  2. **Đã có dữ liệu mới:** không restore đè. Dừng `tp-prod-odoo`, đổi tên ngược bằng cùng helper với map đảo (`old`↔`new`: `apply(..., check_baseline=False)` trên map đảo), đặt lại phiên bản module trong `ir_module_module` về baseline, rồi chạy image cũ. Dữ liệu phát sinh vẫn nằm nguyên trong bảng (chỉ đổi tên). Phải diễn tập trên DEV trước.
- Filestore không đổi (migration chỉ đổi tên bảng/metadata). Asset bundle tự sinh lại.

## 8. Đối soát

`db_vn_rename_cli.py snapshot` trước/sau, quy đổi tên cũ → tên mới, so từng bảng:

- `count(*)`.
- md5 của danh sách `id` theo thứ tự.

`postcheck` kiểm:

- Không còn bảng tên cũ.
- Constraint, index và sequence mang tiền tố tên mới.
- Metadata không còn tên cũ.
- Không còn bảng legacy.
- Không có index trùng định nghĩa.

Bổ sung theo môi trường: tổng dòng, số bảng, `ir_attachment`, xác nhận `X-TP-Release`.

## 9. Kiểm thử

Xem mục 10 cho từng môi trường. Công cụ:

- `ruff`, `git diff --check`.
- `scripts/tests/test_auth_session_001.py`, `test_backup_restore.py`, `test_env_ops_guards.py`.
- Odoo `--test-tags` cho 20 module.
- Smoke HTTP công khai.

Không chạy ghi thử hàng loạt trên production.

`tp_hr_attendance/tests/test_prune.py::test_migration_scripts_are_repeatable` được `skip` có lý do: test này phát lại migration `20.0.5.2.0` vốn viết cho tên bảng cũ. Migration đó đã chạy xong ở mọi môi trường đang dùng.

## 10. Kết quả theo môi trường

| Môi trường | PG | Trước → sau (bảng `tp_` / tổng bảng public) | Kết quả | Biên nhận |
|---|---|---|---|---|
| Laptop `tp_tanphat_test` (18079) | 18.1 | 239 / 770 → 237 / 768 (−2 legacy; còn `tp_meeting_employee_rel` rác cục bộ) | rename 236, objects 3345, metadata 95; snapshot 6012 dòng trùng khớp; idempotent; diễn tập rollback đạt | CHG-20261214-003 |
| Laptop `tp_tanphat_dev` (18069) | 18.1 | 164 / 663 → 155 / 651 (17 bảng do migration baseline DB-SLIM-001/ATT-PRUNE-001 xóa) | nâng baseline rồi rename 155, `not_applicable` 81; snapshot 3101 dòng trùng khớp | CHG-20261214-003 |
| DEV/REVIEW `tp_tanphat_review` | 16.9 | 238 / 769 → 237 / 768 | rename 237 (gồm wizard CRM-003), objects 2212, metadata 95; snapshot 7845 dòng trùng khớp; ORM smoke 189 OK | CHG-20261214-004 |
| Production `tp_tanphat_dev` (`rel-20261214-002 / a1fc6051`) | 16.9 | 238 / 769 → 236 / 767 | rename 236, `not_applicable` 1, objects 2203, metadata 95; snapshot 9546 dòng trùng khớp (trừ bảng phiên đăng nhập đang chạy); health 200 | CHG-20261214-004 |
