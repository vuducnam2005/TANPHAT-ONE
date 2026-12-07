# Runbook triển khai & khôi phục — REL-PRUNE-001 (`DEC-084`, `CHG-20261207-008`)

## 1. Phạm vi phát hành cô lập

- **Mục tiêu:** Thu hồi các module/chức năng con chưa hoàn thiện hoặc chưa phát hành khỏi **PRODUCTION (`https://tpdholding.vn`, `127.0.0.1:8069`, DB `tp_tanphat_dev`)** mà **không gỡ addon, không xóa bảng, không xóa dữ liệu thật, không sửa phân quyền nhóm**, đồng thời giữ nguyên khả năng xem xét trên **DEV/REVIEW (`127.0.0.1:8079`, DB `tp_tanphat_review`)**.
- **Quy tắc cô lập nhánh Git (`DEC-077`):**
  - Nhánh `dev` hiện có hạng mục `DEC-083` (`69cf6772`, ghi chú đơn chấm công Excel) chưa được lệnh `"deploy tpd"`.
  - **Không** fast-forward `dev -> main`. Chỉ cherry-pick duy nhất commit `REL-PRUNE-001` lên `origin/main` và gắn tag `rel-20261207-003`.
- **Phân hệ nâng cấp (`-Modules`):**
  `tp_branding,tp_web_home,tp_admin_delegation,tp_hr_workspace,tp_digital_office,tp_enterprise_governance,tp_enterprise_ops,tp_reporting,tp_web_login`

---

## 2. Triển khai & xác minh trên DEV/REVIEW trước (`127.0.0.1:8079`)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 `
    deploy-dev -Ref origin/dev `
    -Modules "tp_branding,tp_web_home,tp_admin_delegation,tp_hr_workspace,tp_digital_office,tp_enterprise_governance,tp_enterprise_ops,tp_reporting,tp_web_login"
```

Kiểm chứng DEV:
1. `http://127.0.0.1:8079/dang-nhap` trả `200`, header `X-TP-Env: dev-review`.
2. Odoo shell chỉ đọc (`cr.rollback()`) xác nhận `get_release_mode(env) == 'dev_review'` và các feature đang phát triển (`reporting.workspace`, `enterprise_governance.workspace`, `digital_office.meeting_minutes`, `enterprise_ops.recruitment`) vẫn khả dụng cho việc review trên DEV.
3. `docker logs tp-dev-odoo --tail 80` không có `ERROR` / `CRITICAL` / `Traceback`.

---

## 3. Phát hành Production cô lập (`rel-20261207-003`)

1. Ghi snapshot chỉ đọc trước phát hành (`PRE_SNAP`) trên `tp-postgres` (`tp_tanphat_dev`): đếm bản ghi `hr_department`, `hr_employee`, `tp_hr_attendance_day`, `tp_request`, `maintenance_equipment`, `tp_announcement`, `ir_attachment`, `res_users`, cùng checksum `md5(string_agg(gid||':'||uid, ',' ORDER BY gid, uid))` trên `res_groups_users_rel`.
2. Chạy lệnh phát hành chính thức (`tp_env_ctl.ps1 release-prod` tự động tạo backup trước khi build image bất biến và chạy `-u`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 `
    release-prod -ReleaseTag rel-20261207-003 -CommitSha <main_sha> `
    -ApprovedBy "User direct order REL-PRUNE-001" `
    -Modules "tp_branding,tp_web_home,tp_admin_delegation,tp_hr_workspace,tp_digital_office,tp_enterprise_governance,tp_enterprise_ops,tp_reporting,tp_web_login"
```

3. Kiểm chứng sau phát hành Production:
   - Xác minh thư mục backup tại `C:\TANPHAT-backups\prod-env\<timestamp>\` có đủ `manifest.json`, `tp_tanphat_dev.dump`, `filestore.tar.gz`.
   - `tp-prod-odoo` chạy image `tanphat-one-prod:rel-20261207-003`, `http://127.0.0.1:8069/web/health` trả `200` + `X-TP-Env: production`.
   - `POST_SNAP == PRE_SNAP` 100% (bao gồm checksum `res_groups_users_rel`).
   - Chạy shell chỉ đọc kiểm chứng cả 5 tài khoản thật đại diện 5 tầng quyền (`admin`, `namvd`, `thuannv`, `anhctt`, `yendh`) trong `cr.rollback()`: `0` menu thu hồi lọt ra ngoài, nhãn `Thông báo nội bộ` chính xác, `base.menu_management` chỉ hiện cho System/Supreme Admin, `hr.department` thật còn nguyên, các URL thu hồi đều trả action `tp_branding.feature_unreleased`.

---

## 4. Quy trình Rollback (3 cấp độ, không mất dữ liệu)

### Cấp 1 — Mở lại tức thì từng tính năng đơn lẻ (không cần dựng lại container)
Sử dụng tham số hệ thống `tp_release.production_overrides` trên Production (chỉ System Admin / Admin tối cao được ghi theo `tp_admin_delegation`; tự động xóa cả ormcache `'default'` và `'stable'` nhờ `TpReleaseConfigParameter`):

```python
# Ví dụ mở khẩn cấp lại digital_office.meeting_minutes hoặc reporting.workspace:
env['ir.config_parameter'].sudo().set_str(
    'tp_release.production_overrides',
    '{"digital_office.meeting_minutes": true}',
)
env.cr.commit()
```

Để khôi phục hoàn toàn trạng thái thu hồi, đặt lại chuỗi rỗng `''`.

### Cấp 2 — Rollback toàn bản phát hành về `rel-20261207-002` (khuyến nghị khi cần lùi code, không mất dữ liệu mới phát sinh)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 `
    rollback -Target prod -Mode app -ToRelease rel-20261207-002
```

### Cấp 3 — Khôi phục dữ liệu từ bản sao lưu (chỉ dùng khi xảy ra sự cố dữ liệu nghiêm trọng có lý do duyệt)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 `
    rollback -Target prod -Mode data `
    -FromBackup "C:\TANPHAT-backups\prod-env\<timestamp>" `
    -ConfirmDataLoss "<Ly_do_phe_duyet>"
```
