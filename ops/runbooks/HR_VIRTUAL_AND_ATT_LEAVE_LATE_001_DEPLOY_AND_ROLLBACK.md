# Runbook Triển khai & Rollback — Phòng ảo Nhân sự & Đơn nghỉ phép / Đi muộn trong Chấm công (`DEC-080`, `CHG-20261207-001`)

> **Chính sách phát hành (`DEC-077`):** Hạng mục này mới được triển khai trên **DEV/REVIEW (`tp-dev-odoo`, `127.0.0.1:8079`, DB `tp_tanphat_review`, nhánh `dev`)**. **Tuyệt đối không phát hành lên PRODUCTION (`tpdholding.vn`, `tp-prod-odoo`, `tp_tanphat_dev`)** cho đến khi người dùng nghiệm thu đạt trên DEV và ra lệnh rõ ràng **`"deploy tpd"`**.

---

## 1. Phạm vi kỹ thuật & Migration

- **Các addon nâng cấp:**
  - `tp_organization` → `20.0.2.4.0` (cột `hr_department.tp_department_kind`, default `'standard'`, không đổi dữ liệu 13 phòng ban hiện hữu).
  - `tp_hr_workspace` → `20.0.1.25.0` (view/search/filter/hierarchy/overview/export cho Phòng ảo).
  - `tp_hr_attendance` → `20.0.4.0.16` (tích hợp nghỉ phép nửa ngày/cả ngày, đi muộn có phép vs vượt phép, nhóm sidebar `Yêu cầu chấm công`, nút tạo đơn nhanh tại `Công của tôi`).
  - `tp_request` → `20.0.2.6.0` (mẫu `HR_LATE_ARRIVAL`, chuẩn hóa bước duyệt 1 cấp `direct_manager_and_system_admins` / `any_one` cho `HR_LEAVE` & `HR_LATE_ARRIVAL` qua `migrations/20.0.2.6.0/post-migrate.py`, không đổi workflow bất kỳ loại đề nghị nào khác).
  - `tp_branding` → `20.0.2.8.0` (đăng ký route `/app/cham-cong/don-cua-toi`, `/app/cham-cong/can-duyet`, `/app/cham-cong/da-xu-ly`).
  - `tp_enterprise_ops` → `20.0.1.1.3` (cầu nối nghỉ phép/đi muộn an toàn cho báo cáo/đối soát).
- **Biên bản đã triển khai lên DEV/REVIEW (`07/12/2026`):**
  - Commit triển khai: `45542785` trên nhánh `dev`.
  - Lệnh đã chạy trên `server-pc`:
    ```powershell
    powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_organization,tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding,tp_enterprise_ops
    ```
  - Kết quả xác minh thực tế trên DEV:
    - `http://127.0.0.1:8079/web/health` → `200`, `X-TP-Env: dev-review`, `X-TP-Release: 45542785`.
    - `tp_tanphat_review`: `database.is_neutralized = True`; 6/6 addon `installed` đúng phiên bản; `hr_department` giữ nguyên `13` phòng ban ở trạng thái `standard`; `HR_LEAVE` và `HR_LATE_ARRIVAL` đều active với đúng 1 bước `(10, direct_manager_and_system_admins, any_one)`; đủ 4 menu `Yêu cầu chấm công`; `0` dòng `ERROR`/`Traceback`/`CRITICAL` trong log `tp-dev-odoo`.
    - `tp-prod-odoo` (`rel-20261206-002`, `20a7117b`), `tp-9router`, laptop `9router` (`localhost:20128`) và `retail_ai_*` hoàn toàn không bị tác động.

---

## 2. Cổng Cloudflare cần hoàn tất để truy cập bản DEV qua `https://tpone.tadic.vn`

Kiểm tra thực tế `http://127.0.0.1:20241/config` trên `PAC-PC` ngày `07/12/2026`:
- `tpone.tadic.vn` hiện vẫn trỏ `http://localhost:8069` (Production).
- `tpdholding.vn` trỏ `http://127.0.0.1:8069` (Production).

Để review bản DEV trực tiếp trên `https://tpone.tadic.vn`:
1. Đăng nhập Cloudflare Zero Trust → **Networks → Tunnels → `tpone` → Public Hostname**.
2. Sửa mục `tpone.tadic.vn` từ `http://localhost:8069` sang `http://127.0.0.1:8079` (giữ nguyên `tpdholding.vn -> http://127.0.0.1:8069`).
3. Xác minh `https://tpone.tadic.vn/web/health` trả `X-TP-Env: dev-review` và `X-TP-Release: 45542785`.

---

## 3. Quy trình phát hành lên PRODUCTION (CHỈ chạy khi có lệnh `"deploy tpd"`)

1. Xác nhận nghiệm thu nghiệp vụ đạt trên DEV/REVIEW và người dùng ra lệnh rõ ràng `"deploy tpd"`.
2. Merge có kiểm soát từ `dev` sang `main`, tạo tag `rel-YYYYMMDD-NNN` và push `origin main --tags`.
3. Chạy lệnh phát hành chuẩn trên `server-pc` (tự động backup Production DB + filestore + tạo image bất biến trước khi nâng cấp schema, **tuyệt đối không chép dữ liệu DEV sang Production**):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 release-prod `
     -ReleaseTag rel-YYYYMMDD-NNN `
     -CommitSha <sha_tren_main> `
     -ApprovedBy "Admin he thong (deploy tpd)" `
     -Modules tp_organization,tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding,tp_enterprise_ops
   ```
4. Xác minh hậu phát hành trên `https://tpdholding.vn`: `/web/health` (`200`, `X-TP-Env=production`), `HR_LEAVE`/`HR_LATE_ARRIVAL` active với bước `direct_manager_and_system_admins`, `13` phòng ban hiện hữu bảo toàn ở `standard`, cron ENTI & `tp-9router` hoạt động bình thường, `0` lỗi log.

---

## 4. Quy trình Rollback

### 4.1. Rollback DEV/REVIEW
- **Hoàn nguyên mã:** revert commit trên nhánh `dev`, push `origin dev` và chạy lại `deploy-dev`.
- **Hoàn nguyên dữ liệu DEV sạch từ Production (nếu cần làm mới):** chạy `scripts/tp_env_ctl.ps1 refresh-dev` (nhân bản online từ `tp_tanphat_dev` sang `tp_tanphat_review` kèm `odoo-bin neutralize`, `0s` downtime Production).

### 4.2. Rollback PRODUCTION (sau khi đã từng phát hành bằng `release-prod`)
- Dùng `scripts/tp_env_ctl.ps1 rollback -Target prod -ReleaseTag rel-20261206-002` để quay về image bất biến trước đó (`tanphat-one-prod:rel-20261206-002`); nếu cần khôi phục DB, chỉ thực hiện sau khi báo và được sự đồng ý của Admin hệ thống từ bản backup tự động tại `C:\TANPHAT-backups\prod-env\<timestamp>\`.
