# Biên bản nghiệm thu SOURCE-CLEANUP-003 — Dọn sâu DB, filestore, retention `.local` và gỡ module dư

- **Mã thay đổi:** `CHG-20261202-001`
- **Ngày thực hiện:** 01–02/12/2026 (`Asia/Saigon`)
- **Phạm vi:** Workspace laptop `C:\TANPHAT ONE`, cluster PostgreSQL cục bộ `127.0.0.1:55432` (`tp_tanphat_dev` HTTP `18069`, `tp_tanphat_test` HTTP `18079`), module Việt hóa `tp_i18n_vi` và danh sách mặc định `scripts/dev.py`.
- **Không thay đổi:** Tuyệt đối không đụng PC server (`192.168.1.73` / DB production), không tắt hoặc sửa `9router` tại `localhost:20128`, không đụng dịch vụ PostgreSQL hệ thống, không sửa `odoo/` hay `addons/`, không xóa `frontend/`/`tp_api` (`DEC-030`), không chạm diff của phiên khác (`AGENTS.md`, `tp_reporting`, `tp_kd_workspace`, `tp_hr_attendance`, `tp_enterprise_ops`, `docs/ROADMAP.md`, v.v.).

---

## 1. Bảng tổng hợp Trước / Sau

| Hạng mục | Trước (`01/12/2026`, `.local/source-cleanup003/READONLY_FINDINGS.md`) | Sau (`02/12/2026`, đo trực tiếp) | Chênh lệch / Ghi chú |
| --- | ---: | ---: | --- |
| Workspace `C:\TANPHAT ONE` (logical) | `22.669.822.099 B` (`21,11 GiB`, `182.966` tệp) | `2.878.771.787 B` (`2,68 GiB`, `90.607` tệp) | **-19,79 GiB** logical (`-18,43 GiB` ròng gồm cả backup mới trong `.local/ops-001/`) |
| Thư mục `.local/` | `20.854.549.681 B` (`19,42 GiB`) | `1.029.590.051 B` (`981,89 MB`, `15.993` tệp) | **-18,46 GiB** (đã giữ 2 bộ backup sau dọn `~88,2 MB` tại `.local/ops-001/`) |
| Ngoài `.local/` (source, `.git`, `.venv`, `addons`, `frontend`) | `1.815.272.418 B` (`1,69 GiB`) | `1.849.181.736 B` (`1,72 GiB`, `74.614` tệp) | Tỉ trọng lớn: `addons/` (`1.031,85 MB`), `.git/` (`341,01 MB`), `.venv/` (`172,40 MB`), `frontend/` (`123,00 MB`), `odoo/` (`61,23 MB`), `custom_addons/` (`19,48 MB`, đủ `25` addon) |
| Dung lượng trống ổ `C:\` | `124.83 GiB` (tính từ trước đợt 4–5: `133,20 GB` sau đợt 5) | `147.880.906.752 B` (`137,72 GiB`) | Tăng trống `~21+ GiB` so với trước cleanup 003 |
| PostgreSQL `127.0.0.1:55432` | 5 DB (`tp_tanphat_dev`, `tp_tanphat_test`, `postgres`, `template0`, `template1`) | 5 DB như trên (0 DB thử nghiệm dư) | Đạt yêu cầu giữ đúng 1 DB chính + 1 DB test + 3 DB hệ thống |
| `tp_tanphat_dev` (`18069`) | `117.339.839 B` (`112 MiB`), `101` module, `703` bảng public | `115.065.359 B` (`110 MB`), **`72` module**, **`663` bảng public** (`unanalyzed=0`) | Gỡ **29** module dư, giảm **40** bảng; `bus_bus`: `13.012 → 38`; giữ nguyên `39` nhân sự, `9` user active trước test |
| `tp_tanphat_test` (`18079`) | `148.682.431 B` (`142 MiB`), `112` module, `797` bảng public | `162.038.287 B` (`155 MB`), **`82` module**, **`757` bảng public** (`unanalyzed=0`) | Gỡ **30** module dư, giảm **40** bảng; `bus_bus`: `16.457 → 770`; kích thước tăng nhẹ do giữ lịch sử log test 448 ca; giữ nguyên `47` user / `71` nhân sự ban đầu |
| Filestore `tp_tanphat_dev` (`.local/odoo/filestore/tp_tanphat_dev`) | `2.861.833.168 B` (`2,66 GiB`), `2,51 GiB` không khớp DB | **`158/158` blob khớp SHA-1, `0` thiếu, `0` lệch, `0 non_db` (`0 B`)** | Cách ly `513` tệp không khớp DB + GC chính thức `28` mục hết hạn grace |
| Filestore `tp_tanphat_test` (`.local/test/data/filestore/tp_tanphat_test`) | `6.864.444.402 B` (`6,39 GiB`), `2.000` tệp `.__gc`, **thiếu 11 blob DB** | **`229/229` blob khớp SHA-1, `0` thiếu, `0` lệch, `0 non_db` (`0 B`)** | Phục hồi đủ `11/11` blob trước khi dọn; dọn sạch `.__gc` & checklist mồ côi |
| Bản sao filestore test dư (`.local/odoo/filestore/tp_tanphat_test`, `wave1_test_datadir`, `test_data*`) | `2,45 GiB` + `155 MiB` + `129,6 MiB` | `0 B` tại `C:\TANPHAT ONE` (đã chuyển sang archive `D:\`) | Không xóa cấu hình chuẩn; chỉ lưu trữ phần dư lịch sử có manifest SHA-256 |
| `custom_addons/tp_i18n_vi` | `64` depends, `5.247` mục `vi.po` | **`43` depends (`-21`), `4.970` mục `vi.po` (`-277` mục chỉ thuộc module đã gỡ)** | `check_vi_catalog.py`: `10.224` mục, `0` lỗi; `8/8` test Odoo PASS |

---

## 2. Khôi phục blob thiếu, GC filestore và lưu trữ an toàn sang `D:\TANPHAT_ARCHIVE`

### 2.1. Backup trước dọn & Khôi phục 11 blob thiếu trên `tp_tanphat_test`

- **Pre-cleanup backup (`D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_PRE_BACKUP\20261201T201103`):**
  - `tp_tanphat_dev`: `15.941` mục TOC (`11.059.607 B`), `186` blob + `12` tệp `upload/`.
  - `tp_tanphat_test`: `18.081` mục TOC (`11.702.878 B`), `238` blob sẵn có + phát hiện `11` blob thiếu.
  - Cả hai dump kiểm `pg_restore --list` exit `0`.
- **Khôi phục `11/11` blob thiếu của `tp_tanphat_test` (`.local/source-cleanup003/batch2_restore_receipt.json`):**
  - `10` blob từ `.local/odoo/filestore/tp_tanphat_test` (gồm `web.assets_web.min.js`, `project.webclient.min.js`, `mail.assets_public.min.js`, `web.assets_unit_tests*.min.*`, icon menu `ir.ui.menu` id `64750` `fe/fea170a89175533bc09cf0b0ba93ae37e99ea077` `3.098 B`, v.v.).
  - `1` blob (`c5/c5920f06529ae7fdcf844de357a5b88a5b1cbf0b`, `web.report_assets_common.min.css`, `426.333 B`, id `77421`) từ `.local/wave1_test_datadir/filestore/tp_tanphat_test`.
  - Xác minh SHA-1 + kích thước trước và sau khôi phục: `249/249` khớp (`missing=0, mismatched=0`).

### 2.2. GC filestore & Lưu trữ cách ly sang `D:\`

1. **Cách ly GC / mồ côi trước xóa (`D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_GC_QUARANTINE\20261201T201535`):**
   - `tp_tanphat_test`: `2.221` tệp (`6.830.133.942 B` logical / `6.797.338.782 B` unique).
   - `tp_tanphat_dev`: `513` tệp (`2.697.181.659 B` logical / `2.615.788.682 B` unique).
   - Gỡ thuộc tính Windows `ReadOnly` chặn `os.unlink`/`os.replace` (`WinError 5`), chạy `ir.attachment._gc_file_store()` của Odoo và dọn `1.909` tệp `.__gc`/mồ côi cũ ngoài `checklist` trên `test` (`6.768.788.664 B`), sau đó dọn thêm `175` tệp `.__gc` (`13.984.357 B`, quarantine tại `20261201T2226_test_gc`) sinh ra khi chạy test rollback + `28` mục hết hạn grace trên `dev`.
   - Tổng vật lý tại `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_GC_QUARANTINE`: `2.650` unique inodes = `9.099.748.175 B` (`8,47 GiB`; `5.384` logical links).
2. **Đợt 4 & Đợt 5 — Dữ liệu test trùng + thư mục backup/bằng chứng đã đóng từ `<= 28/11/2026` (`D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T212152_003`):**
   - Đợt 4: `2.573` tệp (`2.924.235.134 B` = `2,72 GiB`): `.local/odoo/filestore/tp_tanphat_test`, `.local/wave1_test_datadir`, `.local/ui-system-audit/20261127T210000_ICT/test_data` & `test_data_clean`.
   - Đợt 5: `85.419` tệp (`7.608.238.335 B` = `7,09 GiB`): `361` thư mục/backup task đã đóng `<= 28/11/2026` (gồm `attendance-correction003`, `hr-login-rename-fix016`, `git-baselines`, `validation002`, `native-stabilize001`, v.v.); giữ nguyên `.local/postgres`, `.local/odoo` dev, `.local/test`, mọi tệp `*secrets*.json`, `.local/ai-workflow`, `.local/.playwright-cli`, `.local/source-cleanup002`/`003`, và toàn bộ thư mục phiên từ `29/11–01/12/2026`.
   - Tổng chuyển sang `20261201T212152_003`: `87.992` tệp (`10.532.473.469 B` logical = `18.466` unique SHA-256 = `9.347.866.061 B` vật lý), đọc kiểm SHA-256 `100%` + thử khôi phục `5/5` đạt; xử lý `1` junction `node_modules` qua `os.rmdir` không theo target.
   - *(Lưu ý kỹ thuật `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP`: do dùng NTFS hardlink khử trùng giữa các mốc 002 và 003, tổng logical `125,71 GB` ứng với dung lượng vật lý thực tế `25.392.705.663 B` / `23,65 GiB` across `27.731` unique inodes; ổ `D:\` còn trống `16.002.334.720 B` = `14,90 GiB`).*

---

## 3. Rà soát module dư, phụ thuộc `tp_i18n_vi` và các bảng kế toán

### 3.1. Phân loại toàn bộ nhóm module ưu tiên và biên giới

Phân loại theo 3 nhóm yêu cầu:
- **Nhóm 1:** Module cần cho tính năng đang sử dụng.
- **Nhóm 2:** Module dư chỉ bị kéo vào bởi khai báo `depends` rộng (nhất là `tp_i18n_vi`) hoặc `auto_install=True` / `STANDARD_MODULES` cũ, không có dữ liệu giao dịch riêng và không làm mất tính năng đang dùng khi gỡ.
- **Nhóm 3:** Module/cụm có bảng dữ liệu gần như trống nhưng đang dính phụ thuộc cứng từ module custom active (`tp_dashboard_privacy`, `tp_admin_delegation`, `tp_hr_workspace`, `tp_organization`), chưa đủ điều kiện gỡ an toàn nếu chưa tách module custom.

| Module | Tính năng sử dụng | Bên phụ thuộc (installed trước/sau) | Dữ liệu hiện có (trên `dev` & `test`) | Lý do được cài | Nhóm & Quyết định |
| --- | --- | --- | --- | --- | --- |
| `l10n_vn` | Bản địa hóa hệ thống tài khoản VN | Trước: `[]` custom, chỉ `tp_i18n_vi` (`vi.po` còn file phụ `supplements/l10n_vn.po`) | `0` hóa đơn (`account_move=0`); dữ liệu hệ thống tài khoản `account_account=301`, `account_tax=31` thuộc model `account` | `auto_install` (`account` + quốc gia VN) & `tp_i18n_vi` | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test` bằng `button_immediate_uninstall()`; bỏ khỏi `tp_i18n_vi.__manifest__` (giữ `supplements/l10n_vn.po` phòng server/tương lai) |
| `project_account`, `project_hr_expense` | Tab chi phí / hạch toán gắn dự án Odoo chuẩn | Không module `tp_*` nào gọi nghiệp vụ (`ir.embedded.actions` 4 bản ghi từ view project chuẩn) | `0` bút toán chi phí dự án | `auto_install` (`project` + `account`/`hr_expense`), `tp_i18n_vi` và `scripts/dev.py` (`project_hr_expense`) | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test`, bỏ khỏi `tp_i18n_vi` & `scripts/dev.py`; dọn sạch `4` bản ghi `ir.embedded.actions` mồ côi (`id 9, 10, 13, 14`) |
| `account_payment`, `payment`, `account_edi_ubl_cii`, `account_qr_code_emv`, `account_qr_code_sepa` | Thanh toán online, hóa đơn UBL/EDI, QR SEPA/EMV | Không module `tp_*` sử dụng | `account_payment=0`; `payment` chỉ có `28` icon provider (`ir.attachment`) | `auto_install` của `account` + `tp_i18n_vi` | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test` |
| `spreadsheet_account`, `spreadsheet_dashboard_account` | Bảng tính / Dashboard Kế toán Odoo | `spreadsheet_dashboard` chỉ dùng `(2, 'Project', True)` từ `spreadsheet_dashboard_hr_timesheet` | `0` báo cáo tài chính spreadsheet | `auto_install` (`spreadsheet` + `account`) | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test` |
| `crm_iap_enrich`, `crm_iap_mine`, `iap`, `iap_crm`, `iap_mail`, `partner_autocomplete` | Gợi ý/mua credit IAP Odoo | Không module `tp_*` sử dụng | `0` dữ liệu nghiệp vụ | `auto_install` (`crm` + `iap`) & `tp_i18n_vi` | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test` |
| `calendar_sms`, `crm_sms`, `project_sms`, `sms`, `hr_recruitment_sms` (`test`) | Gửi SMS IAP qua lịch/CRM/dự án/tuyển dụng | Không tích hợp SMS trong hệ thống | `0` SMS thực tế | `auto_install` + `tp_i18n_vi` | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` (`4`) & `test` (`5`) |
| `crm_mail_plugin`, `google_gmail`, `mail_plugin`, `microsoft_outlook`, `mysubscription`, `portal_discuss`, `project_mail_plugin`, `web_unsplash`, `api_doc` | Tiện ích Gmail/Outlook/Unsplash/Portal Discuss/API doc chuẩn | Không dùng (TANPHAT dùng `/dang-nhap`, `tp_api` riêng và `tp_personal_tools`) | `0` cấu hình/dữ liệu sử dụng | `auto_install` + `tp_i18n_vi` | **Nhóm 2 — ĐÃ GỠ** khỏi `dev` & `test` |
| `account` | Kế toán tổng hợp chuẩn | `hr_expense` (qua `tp_dashboard_privacy`), cùng tham chiếu code ở `tp_dashboard_privacy/models/dashboard_report.py` (`account.move`), `tp_admin_delegation`, `tp_hr_workspace` (`account.group_account_manager`), `tp_web_home` (`account.menu_finance`), `tp_dashboard_privacy/tests/test_dashboard_report.py` (`AccountTestInvoicingCommon`) | `account_move=0`, `account_move_line=0`, `account_payment=0`; **còn dữ liệu danh mục seed:** `account_account=301`, `account_journal=8`, `account_tax=31`, `account_tax_repartition_line=124`, `account_incoterms=11`, `account_payment_term=10`, `account_reconcile_model=2`, `account_report=3` | Khai báo trực tiếp từ `hr_expense` → `tp_dashboard_privacy` và `scripts/dev.py` | **Nhóm 1/3 — PHẢI GIỮ** hiện tại; muốn gỡ về sau cần tách/refactor `tp_dashboard_privacy` (`DASH-UI-001`) và dọn tham chiếu `account.*` khỏi các addon `tp_*` |
| `hr_expense` | Chi phí nhân viên chuẩn | `tp_dashboard_privacy` khai báo `depends: ['hr_expense']` và dùng model `hr.expense` trong `dashboard_report.py` + `tp_organization/models/employee_delete_plan.py` | `hr_expense=0` (`hr_expense_sheet` không tồn tại); kéo `product` (`7` bản ghi `product_template` gồm `6` seed chi phí + id `8` `Dịch vụ tư vấn khảo sát và thiết kế`) | `tp_dashboard_privacy` & `scripts/dev.py` | **Nhóm 1/3 — PHẢI GIỮ** cho tới khi refactor `tp_dashboard_privacy` & `employee_delete_plan.py` |
| `product`, `onboarding`, `digest`, `uom` | Danh mục sản phẩm/đơn vị tính/tiện ích kèm `account`/`hr_timesheet` | `account` → `product`/`onboarding`/`digest`; `hr_timesheet` → `uom`; `tp_admin_delegation` tham chiếu `product.group_product_manager` | `product_template=7`, `uom_uom=30`, `digest_digest=1`, `onboarding_onboarding=2` | Phụ thuộc bắc cầu của `account`, `hr_timesheet`, `crm`, `hr`, `project` | **Nhóm 1 — PHẢI GIỮ** cùng `account`/`hr_timesheet` |
| `analytic`, `hr_timesheet` | Phân tích dự án & bảng chấm công dự án | `tp_timesheet_scope`, `tp_project`, `tp_dashboard_privacy`, `tp_kd_workspace` | `account_analytic_account`: `1` (`dev`) / `9` (`test`), `account_analytic_plan=1` (`account_analytic_account` thuộc module `analytic`, không phải module `account`) | `tp_timesheet_scope` & `scripts/dev.py` | **Nhóm 1 — PHẢI GIỮ** |
| `base_install_request`, `portal_rating`, `rating` | Bắt buộc bắc cầu của `crm` & `project` | `crm` → `base_install_request`; `project` → `portal_rating` → `rating` | `rating_rating=0` | Phụ thuộc cứng trong manifest chuẩn của `crm`/`project` | **Nhóm 1 — PHẢI GIỮ** |
| `tp_i18n_vi` | Việt hóa toàn hệ thống | Không bị addon khác trỏ ngược; bản thân chỉ được `depends` tới 43 module đang dùng | `4.970` chuỗi `vi.po`, `10.224` bản dịch xác minh | Đáp ứng quy chuẩn Việt hóa TANPHAT ONE | **Nhóm 1 — PHẢI GIỮ** (đã thu gọn `depends` 64 → 43, giữ nguyên 100% bản dịch tính năng active) |

### 3.2. Kiểm kê bảng và dọn phần dư sau uninstall

- **Tổng số bảng `account*` / `hr_expense*` sau uninstall:** `90` bảng (`71` bảng có `0` dòng thuộc `account`/`hr_expense` đang giữ do phụ thuộc `tp_dashboard_privacy`; `19` bảng có dữ liệu gồm seed COA `301` tài khoản / `31` thuế / `8` sổ nhật ký và `account_analytic_*` của `analytic`). Không DROP trực tiếp bất kỳ bảng nào thuộc module đang `installed`; không dùng `DROP ... CASCADE`.
- **Phần dư đã xử lý hợp lệ sau `button_immediate_uninstall()`:**
  - `project_account` / `project_hr_expense` để lại `4` bản ghi `ir.embedded.actions` (`id 9, 10, 13, 14`) có `ir.model.data` còn sót → đã `unlink()` sạch qua ORM Odoo trên cả `tp_tanphat_test` và `tp_tanphat_dev` (`uninstalled_imd = []` trên cả 2 DB).
  - Bảng `tp_hr_employee_delete_wizard`, `tp_user_active_session` (TransientModel / session table) được kiểm tra và giữ đúng thiết kế hệ thống.
  - Đã chạy `ir.autovacuum` (`bus_bus` giảm `16.457 → 770` ở `test`, `13.012 → 38` ở `dev`), `VACUUM ANALYZE` và `ANALYZE` (`stat_unanalyzed = 0/663` ở `dev`, `0/757` ở `test`).

---

## 4. Thay đổi mã nguồn trong phạm vi

Chỉ sửa đúng `4` tệp code/tài liệu kỹ thuật sau (kèm tài liệu bàn giao `docs/`):
1. [custom_addons/tp_i18n_vi/__manifest__.py](../../custom_addons/tp_i18n_vi/__manifest__.py): thu gọn `depends` từ `64` còn `43` module thực sự dùng/được phép phụ thuộc (giữ `account`, `hr_expense`, `product`, `onboarding`, `digest`, `base_install_request`, `portal_rating`, `rating`).
2. [custom_addons/tp_i18n_vi/i18n/vi.po](../../custom_addons/tp_i18n_vi/i18n/vi.po): loại bỏ `277` mục dịch chỉ thuộc `21` module đã gỡ và cắt gọn `391` vị trí tham chiếu tương ứng (`5.247 → 4.970` mục); vẫn giữ nguyên mọi thuật ngữ của các tính năng đang dùng và tệp bổ sung [l10n_vn.po](../../custom_addons/tp_i18n_vi/i18n/supplements/l10n_vn.po).
3. [scripts/dev.py](../../scripts/dev.py): bỏ `project_hr_expense` khỏi `STANDARD_MODULES` (còn `'crm,account,hr_timesheet,hr_expense'`).
4. [custom_addons/tp_hr_bank/README.md](../../custom_addons/tp_hr_bank/README.md): sửa ví dụ lệnh test dùng `-c .local\test\odoo.conf` cho đúng DB `tp_tanphat_test`.

---

## 5. Kiểm chứng thực tế sau chỉnh sửa

1. **Lint, compile, bộ dịch & unit test scripts:**
   - `.\.venv\Scripts\ruff.exe check custom_addons/tp_i18n_vi scripts/dev.py` → `All checks passed!`
   - `.\.venv\Scripts\python.exe scripts\check_vi_catalog.py` → `{"entries": 10224, "failures": [], "hook": "PASS idempotent/native-preserved/en_US/placeholders"}`
   - `.\.venv\Scripts\python.exe -m py_compile custom_addons/tp_i18n_vi/__manifest__.py scripts/dev.py` → exit `0`.
   - `.\.venv\Scripts\python.exe -m unittest discover -s scripts/tests -v` → `Ran 63 tests in 2.197s`, `62 PASS`, `1 ERROR` có sẵn từ trước của nhánh Attendance (`test_hr_attendance_s3.GuardTests.test_review_capability_is_checked_for_foreign_owner`: `NameError: name 'require_correction_admin' is not defined`, đã ghi nhận sẵn tại [PROJECT_STATUS.md](../PROJECT_STATUS.md)).
2. **Odoo test suite sau khi gỡ 30 module trên `tp_tanphat_test` (`task-639`):**
   - Chạy 16 custom tags (`/tp_i18n_vi,/tp_request,/tp_hr_attendance,/tp_equipment,/tp_enterprise_ops,/tp_admin_delegation,/tp_hr_bank,/tp_personal_tools,/tp_digital_office,/tp_enterprise_governance,/tp_organization,/tp_contract,/tp_branding,/tp_web_home,/tp_crm_project_bridge,/tp_timesheet_scope`):
   - **15/16 custom module + `web` đạt 100% (`0 failed, 0 errors`):** `tp_admin_delegation` (`68`), `tp_branding` (`34`), `tp_contract` (`81`), `tp_crm_project_bridge` (`9`), `tp_digital_office` (`6`), `tp_enterprise_governance` (`9`), `tp_enterprise_ops` (`34`), `tp_equipment` (`13`), `tp_hr_attendance` (`160`), `tp_hr_bank` (`12`), `tp_i18n_vi` (`8`), `tp_personal_tools` (`15`), `tp_request` (`55`), `tp_timesheet_scope` (`7`), `tp_web_home` (`26`), `web` (`6`).
   - Kết quả tổng `odoo.tests.result`: `2 failed, 4 error(s) of 448 tests` — toàn bộ `6` lỗi đều nằm ở `tp_organization` (`TestEmployeeCorrection` ×5, `TestHrRoster` ×1) do trạng thái dữ liệu tích lũy sẵn trên `tp_tanphat_test` (đã dùng hết dải mã `TP001–TP999`, mã `TP901` đã khóa, bản ghi `tp.hr.employee.audit` cũ và guard admin gốc), **không liên quan `tp_i18n_vi` hay 30 module đã gỡ**.
   - *(Đợt chạy rà trước đó trên `tp_dashboard_privacy.test_dashboard_privacy` đạt; `TestConnectedDashboard` 1 lỗi + `tp_project` 3 lỗi do guard admin gốc có sẵn; `MobileWebSuite` bỏ qua vì thiếu `websocket-client`).*
3. **Kiểm chứng HTTP, tệp đính kèm SHA-1 và trình duyệt headless Chromium (`.local/source-cleanup003/http_browser_receipt.json`):**
   - **`tp_tanphat_test` (`18079`):** `/web/health` `200 {"status": "pass"}`, `/dang-nhap` `200`; đăng nhập `admin` (`vi_VN`), menu gốc giữ nguyên nhãn tiếng Việt (`Trang chủ`, `Điều hành & Dự án`, `Kế hoạch Kinh doanh`, `TP HR`, `Chấm công`, `Yêu cầu phê duyệt`, `Văn phòng số`, `Kho thiết bị văn phòng`, ...); **13/13 tệp đính kèm** qua HTTP `/web/content/<id>` trả `200` đúng byte & khớp `SHA-1` DB (gồm `web.assets_web.min.js` `9.778.363 B`, `web.assets_web.min.css` `1.927.052 B`, `77421 web.report_assets_common.min.css` `426.333 B` và `64750 ir.ui.menu` `3.098 B` vừa khôi phục, `86855 Tanphat_Noi quy lam viec.pdf` `5.897.198 B`, `5` icon menu và `3` ảnh đại diện nhân viên).
   - **Headless Chromium trên `tp_tanphat_test` (`18079`):** `/dang-nhap`, `/app/trang-chu`, `/app/de-nghi` → `/app/de-nghi/tong-quan`, `/app/nhan-su` → `/app/nhan-su/tong-quan`, `/app/cham-cong` → `/app/cham-cong/tong-quan`, `/app/kho-thiet-bi` → `/app/thiet-bi/danh-sach`, `/app/khkd` → `/app/khkd/tong-quan`, tải lại `F5` trên `/app/de-nghi/tong-quan`, Back (`/app/trang-chu`) / Forward (`/app/khkd/tong-quan`) đều đạt `200`, `brokenImgs: []`, **`consoleErrors: []`**, **`pageErrors: []`**, **`httpErrors: []`**.
   - **`tp_tanphat_dev` (`18069`, chỉ đọc public HTTP vì không đặt lại mật khẩu DB dev):** khởi động `72` module trong `2,42s` (`0` queries), `/web/health` `200 {"status": "pass"}`, `/dang-nhap` `200`, `8/8` tài nguyên tĩnh/bundle (`favicon.ico`, 2 font woff2, `web.assets_frontend.min.*`, `tp_web_login.assets_login.min.css`, `tp_logo_mark.png`) trả `200`. *(Ghi nhận sẵn từ trước: 14 addon `tp_*` trên DB `tp_tanphat_dev` local có phiên bản cũ hơn source disk nên chưa chạy test/nâng cấp tự động trên `dev`).*
4. **Backup sau dọn & diễn tập phục hồi trên cluster cô lập (`.local/ops-001/`):**
   - `latest_dev/`: `tp_tanphat_dev.dump` (`10.350.323 B`, `15.159` TOC, SHA-256 `2ddd0507...`) + `tp_tanphat_dev_filestore.zip` (`32.846.067 B`, SHA-256 `50b932a6...`).
   - `latest_test/`: `tp_tanphat_test.dump` (`11.101.925 B`, `17.299` TOC, SHA-256 `c7a2cc63...`) + `tp_tanphat_test_filestore.zip` (`38.131.199 B`, SHA-256 `72b8cd8c...`).
   - **Diễn tập phục hồi cô lập (PostgreSQL port `55439` + Odoo HTTP `18089`, không chạm `55432`):** restore `tp_tanphat_dev.dump` đạt `72|39|158` (modules | nhân sự | blob duy nhất), giải nén filestore, `/web/health` → `200 {"status": "pass"}`, `/dang-nhap` → `200`; restore `tp_tanphat_test.dump` đạt `82|75|229`. Dọn sạch cluster tạm sau diễn tập.

---

## 6. Khả năng phục hồi (Rollback)

1. **Khôi phục DB + filestore về thời điểm trước `SOURCE-CLEANUP-003`:**
   - Dùng `pg_restore` từ `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_PRE_BACKUP\20261201T201103\tp_tanphat_dev.dump` / `tp_tanphat_test.dump` và giải nén thư mục filestore + blobs từ `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_PRE_BACKUP\20261201T201103\` hoặc bộ mới nhất tại `.local/ops-001/latest_dev/` & `latest_test/`.
2. **Khôi phục từng tệp `.local` / GC đã chuyển đi:**
   - `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T212152_003` và `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP_003_GC_QUARANTINE\20261201T201535` (cùng `20261201T2226_test_gc`) đều có `manifest.json` ánh xạ đường dẫn gốc và `SHA-256`.
3. **Khôi phục code `tp_i18n_vi` / `scripts/dev.py`:** `git revert <commit>` (hoặc khôi phục `vi.po` / `__manifest__.py` từ commit trước đó).

---

## 7. Việc chưa làm / giới hạn còn lại

- **PC server (`192.168.1.73`) cố ý chưa thay đổi gì:** theo quy định nhiệm vụ, kế hoạch dọn laptop không áp lên PC server; nếu muốn gỡ module dư hoặc dọn filestore/backup trên server về sau phải lập baseline và manifest riêng cho server.
- **Nhóm `account` / `hr_expense` (`5`–`6` module: `account`, `hr_expense`, `product`, `onboarding`, `digest`, `uom`):** chưa thể gỡ khi [tp_dashboard_privacy](../../custom_addons/tp_dashboard_privacy/__manifest__.py) còn khai báo `hr_expense` + model `account.move`/`hr.expense` và các file `tp_*` còn tham chiếu `account.group_account_manager` / `product.group_product_manager` / `account.menu_finance`.
- **`tp_tanphat_dev` local:** `14` addon `tp_*` trên DB `dev` local hiện cũ hơn source disk (`tp_hr_attendance`, `tp_request`, v.v.); chưa tự ý chạy `-u all` vì không thuộc phạm vi cleanup.
