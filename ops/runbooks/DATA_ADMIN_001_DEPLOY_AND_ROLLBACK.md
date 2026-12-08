# DATA-ADMIN-001 — Runbook triển khai & rollback `tp_data_admin`

- **Phạm vi:** cài addon mới `tp_data_admin` (`20.0.1.0.0`) — Thùng rác, Nhật ký quản trị dữ liệu,
  hành động Chuyển vào thùng rác / Khôi phục / Xóa vĩnh viễn / Ghi chú quản trị cho Admin hệ thống
  tối cao và Admin hệ thống. Không đổi addon khác, không migration dữ liệu, không xóa dữ liệu khi cài.
- **Phụ thuộc:** `tp_admin_delegation`, `tp_hr_attendance`, `tp_request`, `tp_personal_tools` (đều đã
  cài trên DEV và Production).
- **Thay đổi script:** `scripts/tp_env_ctl.ps1` có thêm tham số `-InstallModules` (chạy `-i <addon>`
  trước `-u <Modules>` trong cùng lệnh). Không đổi hành vi khi không truyền tham số này.

## 1. Kiểm thử cô lập (không chạm DB DEV/Production)

Chạy trên server, DB rỗng riêng `tp_da001_test` trên `tp-dev-postgres`, mount source read-only:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\TANPHAT-backups\data-admin-001\run_tests.ps1
```

Script tạo lại `tp_da001_test`, chạy
`odoo-bin -d tp_da001_test -i tp_data_admin --test-tags /tp_data_admin --stop-after-init`
và in dòng tổng kết. Xóa DB test sau khi xong (`DROP DATABASE tp_da001_test`).

## 2. DEV/REVIEW (`127.0.0.1:8079`, DB `tp_tanphat_review`)

Lần đầu (script trên server còn bản cũ chưa có `-InstallModules`): deploy để server có source mới,
sau đó chạy lại với tham số cài đặt.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 deploy-dev -Ref origin/dev
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 deploy-dev -Ref origin/dev -InstallModules tp_data_admin
```

Kiểm tra: `health=200`, `ir_module_module.state='installed'` cho `tp_data_admin`, menu
`Thiết lập › Quản trị dữ liệu › Thùng rác` chỉ hiện với tài khoản cấp `system_admin`, log không có
`ERROR|CRITICAL|Traceback`.

## 3. Production (`https://tpdholding.vn`, 8069, DB `tp_tanphat_dev`)

1. Cherry-pick riêng commit DATA-ADMIN-001 lên `origin/main` mới nhất, tag `rel-YYYYMMDD-NNN`.
2. Snapshot chỉ đọc trước (`prod_snap.ps1`) và `Get-VM admin`.
3. Phát hành (script tự backup DB + filestore trước nâng cấp):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 release-prod -ReleaseTag rel-YYYYMMDD-NNN -CommitSha <sha> -ApprovedBy USER-STANDING-20261208-TPD-AUTO -InstallModules tp_data_admin
```

4. Snapshot sau: số liệu nghiệp vụ (nhân sự, người dùng, đơn, ngày công, lịch, phòng họp) phải
   giữ nguyên; chỉ tăng ACL/menu/action của addon mới; `tp_data_trash` và `tp_data_admin_log` rỗng.
5. Public `https://tpdholding.vn/web/health` `200`; `Get-VM admin` vẫn `Running`; không đụng 9router.

## 4. Rollback

Không rollback image trực tiếp khi addon còn `installed`: view kế thừa (`correction_form`) và
menu/action của addon tham chiếu field/model chỉ có trong addon. Thứ tự an toàn:

1. Trong Thùng rác, khôi phục những mục cần giữ lại (mục đang ở trạng thái *Trong thùng rác* là bản
   ghi đã lưu trữ/ẩn; sau khi gỡ addon chúng vẫn ở trạng thái lưu trữ, không mất).
2. Gỡ cài đặt addon khi còn đang chạy bản có addon (odoo shell, ASCII-only):
   `env['ir.module.module'].search([('name','=','tp_data_admin')]).button_immediate_uninstall()`.
   Odoo xóa bảng `tp_data_trash`, `tp_data_admin_log`, các cột `tp_trashed`, `tp_history_hidden`,
   `tp_admin_note*` — dòng lịch sử đã ẩn sẽ hiện lại, không đổi kết quả công.
3. `tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease <tag trước>`.

Bản ghi đã *xóa vĩnh viễn* chỉ phục hồi được từ backup trước phát hành
(`rollback -Mode data -FromBackup ... -ConfirmDataLoss ...`, mất dữ liệu phát sinh sau backup).
