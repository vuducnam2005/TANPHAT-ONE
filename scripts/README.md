# scripts/

Chỉ giữ công cụ đang dùng cho vận hành, kiểm thử và bàn giao.

| Script | Dùng cho |
| --- | --- |
| `dev.py`, `dev.ps1` | Khởi động/dừng runtime local (PostgreSQL 55432, Odoo 18069/18079) |
| `ai_workflow.py` | Checkpoint `start/finish/check` theo `AGENTS.md` |
| `backup_restore.py` | Backup/diễn tập khôi phục local ([runbook](../ops/runbooks/BACKUP_RESTORE.md)) |
| `check_contract.py` | Kiểm OpenAPI `contracts/` |
| `check_vi_catalog.py` | Kiểm catalog tiếng Việt `tp_i18n_vi` |
| `verify_public_urls.py` | Kiểm URL công khai `https://tpone.tadic.vn` |
| `hr001_hoot.cjs` | Chạy test JS (HOOT) trên 18079; chọn module bằng `HOOT_MODULES=tp_kd_workspace,tp_web_home` |
| `hr_auth_focus009.cjs`, `hr_dash002_checks.cjs` | Kiểm trình duyệt được runbook HR nhắc tới |
| `enti_att002_*` | Kiểm tích hợp chấm công ENTI |
| `tests/` | Test của các script trên và test giao diện HR/chấm công |

## Script đã lưu trữ

83 script chạy thử của các task đã đóng (`kd_*`, `ui_home00x*`, `dash_ui001*`,
`native_data003*`, `native_stabilize001*`, `mobile001*`, `ctr_native001*`,
`ui_shell_auth001*`, deploy một lần…) đã gỡ ngày 01/12/2026 (SOURCE-CLEANUP-002
giai đoạn 2). Chúng nhắm vào các DB clone đã drop. Tài liệu cũ nhắc tên các
script này để ghi lại bằng chứng lịch sử.

Lấy lại một script:

```powershell
git checkout archive/scripts-20261201 -- scripts/<tên tệp>
```

`ui_demo.py` (workspace demo đã ngừng) gỡ ở giai đoạn 3, lấy lại từ tag
`archive/demo-workspace-20261201`.

Không thêm script dùng một lần vào thư mục này; đặt trong `.local/<task-id>/`.
