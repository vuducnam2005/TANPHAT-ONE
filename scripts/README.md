# scripts/

Chỉ giữ công cụ đang dùng cho vận hành, phát hành, nhập dữ liệu có kiểm soát và kiểm thử hồi quy.

| Script | Dùng cho |
| --- | --- |
| `dev.py`, `dev.ps1` | Khởi động/dừng runtime local (PostgreSQL 55432, Odoo 18069/18079) |
| `tp_env_ctl.ps1`, `tp_dev_refresh.py` | Tách môi trường DEV/PROD, đồng bộ DEV, backup và phát hành Production (`DEC-077`); tự dọn `releases\<tag>\source` sau khi đóng image bất biến |
| `tp_clean_cache.py` | Dọn cache (`__pycache__`, `.ruff_cache`, `.playwright-cli`, `frontend/dist`, `.vite`) & staging `releases\rel-*\source` theo allowlist; mặc định `--dry-run`, bảo vệ DB/filestore/secrets/backups/symlink và xuất manifest JSON |
| `tp_partner_import.py` | CLI nhập danh bạ Khách hàng & Đối tác từ Excel KH-KD (dry-run preview, apply idempotent, rollback theo batch) |
| `ai_workflow.py` | Checkpoint `start/finish/check` theo `AGENTS.md` |
| `backup_restore.py` | Backup/diễn tập khôi phục local ([runbook](../ops/runbooks/BACKUP_RESTORE.md)) |
| `check_contract.py` | Kiểm OpenAPI `contracts/` |
| `check_vi_catalog.py` | Kiểm catalog tiếng Việt `tp_i18n_vi` |
| `verify_public_urls.py` | Kiểm URL công khai Production / DEV |
| `tests/` | Bộ kiểm thử đơn vị và hồi quy trình duyệt (auth, RBAC, admin policy, chấm công, lịch/phòng họp, HR, backup/ops) |

## Script đã dọn

- **14/12/2026:** gỡ 7 script probe một lần đã được thay bằng bộ hồi quy chuẩn (`enti_att002_export_check.py`, `enti_att002_live.cjs`, `enti_att002_live_punch.py`, `enti_att002_ui.cjs`, `hr001_hoot.cjs`, `hr_auth_focus009.cjs`, `hr_dash002_checks.cjs`) và 3 script probe phiên cũ trong `scripts/tests/` (`test_hr_attendance_latest_ui.cjs`, `test_hr_attendance_mine_ui.cjs`, `test_hr_attendance_scroll.cjs`).
- **01/12/2026 (SOURCE-CLEANUP-002):** gỡ 83 script chạy thử lịch sử (`git checkout archive/scripts-20261201 -- scripts/<tên tệp>`) và `ui_demo.py` (`archive/demo-workspace-20261201`).

Không thêm script dùng một lần vào thư mục này; đặt trong `.local/<task-id>/`.
