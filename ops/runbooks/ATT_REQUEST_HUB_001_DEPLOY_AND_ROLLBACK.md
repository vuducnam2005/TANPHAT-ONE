# Runbook triển khai và khôi phục — ATT-REQUEST-HUB-001 (`DEC-082`, `CHG-20261207-004`)

## 1. Phạm vi thay đổi

- **Nhánh Git:** `dev` (commit code `36ee4142`, đồng bộ `b7ac4062` trên DEV/REVIEW).
- **Phân hệ cập nhật:**
  - `tp_request` (`20.0.2.6.0` → `20.0.2.7.0`, có migration idempotent `migrations/20.0.2.7.0/post-migrate.py`).
  - `tp_hr_attendance` (`20.0.4.0.16` → `20.0.4.0.17`, bổ sung cột `direct_manager_user_id`, `supplement_kind`, `all_reviewer_user_ids`, `invalidated_*` & ACL đọc theo quản lý trực tiếp).
  - `tp_branding` (`20.0.2.8.0` → `20.0.2.9.0`, đăng ký route `/app/cham-cong/yeu-cau`, giữ tương thích route cũ).
  - `tp_hr_workspace` (hook badge `leafBadge` gọn cho sidebar dùng chung).
- **Môi trường đã triển khai:** **DEV/REVIEW (`tp-dev-odoo`, `127.0.0.1:8079`, DB `tp_tanphat_review`)**.
- **PRODUCTION (`https://tpdholding.vn`, `127.0.0.1:8069`, DB `tp_tanphat_dev`):** **KHÔNG chạm tới** cho tới khi người dùng kiểm duyệt trên DEV và ra lệnh rõ **`"deploy tpd"`**.

---

## 2. Quy trình triển khai DEV/REVIEW (đã thực thi ngày 07/12/2026)

```powershell
# Trên PAC-PC (server-pc) qua PowerShell -EncodedCommand:
& C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 deploy-dev `
    -Ref origin/dev `
    -Modules 'tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding'
```

### Kiểm chứng sau triển khai DEV

1. `http://127.0.0.1:8079/web/health` → `200`, `X-TP-Env=dev-review`.
2. `http://127.0.0.1:8079/app/cham-cong/yeu-cau` (ẩn danh) → `303 /dang-nhap?redirect=%2Fapp%2Fcham-cong%2Fyeu-cau%3F`.
3. Kiểm SQL chỉ đọc trên `tp_tanphat_review`:
   - `database.is_neutralized = True`.
   - 8 loại đơn chấm công (`HR_LEAVE`, `HR_LATE_ARRIVAL`, `HR_EARLY_LEAVE`, `HR_ATT_SUPPLEMENT`, `ATT_CORRECTION`, `HR_BUSINESS_TRIP`, `HR_OVERTIME`, `HR_SHIFT_SWAP`) đều `active=t`, đúng 1 bước `(10, direct_manager_and_system_admins, any_one)`, `allow_reject=t`.
   - `EQUIP_ASSIGN`, `FIN_EXPENSE_ADVANCE`, `IT_SUPPORT` giữ nguyên quy trình cũ.
   - Đúng 1 menu sidebar `tp_request.menu_att_requests_hub` (`active=t`, `sequence=18`); 4 menu cũ không còn active.
4. `docker logs --since 10m tp-dev-odoo` không có `ERROR` / `CRITICAL` / `Traceback`.
5. `http://127.0.0.1:8069/web/health` (`tp-prod-odoo`) vẫn `200`, `X-TP-Env=production`, `X-TP-Release=d7b5817a` (không bị khởi động lại).

---

## 3. Khi người dùng ra lệnh `"deploy tpd"` (phát hành Production sau nghiệm thu DEV)

Chỉ thực hiện khi có lệnh trực tiếp **`"deploy tpd"`**:

1. Hợp nhất fast-forward `dev → main`, gắn tag phát hành `rel-YYYYMMDD-NNN`, push `main` và tag.
2. Chạy `scripts/tp_env_ctl.ps1 release-prod` trên `server-pc` (tự động sao lưu `tp_tanphat_dev.dump` + `filestore.tar.gz` có SHA256 trước khi dựng image bất biến và nâng cấp `-u tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding`).
3. **Tuyệt đối không chép ngược dữ liệu từ `tp_tanphat_review` sang `tp_tanphat_dev`.**

---

## 4. Rollback DEV/REVIEW

- **Rollback mã:** revert commit trên nhánh `dev`, push `origin/dev`, chạy lại `scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules 'tp_hr_workspace,tp_hr_attendance,tp_request,tp_branding'`.
- **Khôi phục sạch dữ liệu DEV từ Production (không ảnh hưởng Production):** chạy `scripts/tp_env_ctl.ps1 refresh-dev` để nhân bản lại bản sao sạch đã neutralize của `tp_tanphat_review`.
- **Không tác động** `tp-prod-odoo`, `tp-postgres`, `tp-9router`, laptop `9router` (`localhost:20128`) hoặc cụm `retail_ai_*`.
