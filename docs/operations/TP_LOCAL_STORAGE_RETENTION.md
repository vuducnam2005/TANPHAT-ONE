# Lưu trữ local, bằng chứng và retention (SOURCE-CLEANUP-002)

Áp dụng từ 01/12/2026 cho máy phát triển `C:\TANPHAT ONE`. Không thay quy trình
backup/deploy của PC server (`C:\TANPHAT-backups`, `docker_data\filestore`).
Không tạo tác vụ xóa tự động; dọn theo đợt có manifest như mô tả dưới đây.

## 1. Tách vùng

| Vùng | Đường dẫn | Ghi chú |
| --- | --- | --- |
| Source dự án | `custom_addons/`, `scripts/`, `ops/`, `docs/`, `frontend/` | Theo Git |
| Upstream Odoo | `addons/`, `odoo/`, `setup/`, `debian/`, `doc/` | Theo Git (commit `82e9ea27`), không sửa |
| Dependency | `.venv/`, `frontend/node_modules/` | Cài lại từ `requirements.txt`, `ops/requirements-*.txt`, `frontend/package-lock.json` |
| Runtime local | `.local/postgres/data`, `.local/odoo` (data_dir 18069), `.local/test/data` (data_dir 18079), `.local/odoo.conf`, `.local/test/odoo.conf`, `.local/*secrets*.json` | Không xóa/di chuyển bằng filesystem |
| Log runtime chung | `.local/logs/` | Chỉ dọn log đã đóng |
| Bằng chứng theo task | `.local/<task-id>/` | Helper, ảnh, JSON kiểm, credential test |
| Archive ngoài workspace | `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\<timestamp>\` | ACL riêng; không đưa vào Git |

## 2. Thư mục chuẩn cho output mới

Trong `.local/<task-id>/` dùng: `browser/` (ảnh, DOM, trace), `logs/`,
`exports/` (Excel/Word/PDF sinh ra), `test-reports/`,
`backup-<db>-<UTC timestamp>/` (dump + filestore + manifest SHA256),
`candidate/` (source cô lập đang chạy thử). Test có sẵn ghi vào
`.local/<task>/browser` giữ nguyên đường dẫn hiện có.

## 3. Quy tắc retention

- **Backup DB/filestore local:** mỗi DB giữ trong `.local` bộ mới nhất và bộ
  đầy đủ (dump + filestore đủ) mới nhất; bộ cũ hơn chuyển archive theo §4.
  Không xóa bộ backup tốt cuối cùng. Danh sách đang giữ: xem
  [nghiệm thu SOURCE-CLEANUP-002](../demo/SOURCE_CLEANUP_002_ACCEPTANCE.md).
- **Không chụp lại cả cây upstream** (`addons/`, `odoo/`, ~50.000 tệp/1,1 GB)
  vào snapshot task; upstream đã khóa trong Git. Snapshot chỉ gồm
  `custom_addons/`, tài liệu và cấu hình thật sự thay đổi, kèm commit SHA.
- **Clone DB diễn tập:** khi DB đã drop, thư mục `data/`/`odoo-data/` của clone
  chuyển archive trong đợt dọn kế tiếp.
- **Profile trình duyệt** (Chromium user-data, có cookie phiên): xóa khi task
  đóng, trừ profile được giữ có chủ đích và ghi trong status.
- **Log:** không truncate/xóa log đang được process ghi; log task đã đóng > 5 MB
  chuyển archive.
- **Không** tạo backup toàn bộ workspace sau mỗi sửa nhỏ.

## 4. Đợt dọn có kiểm chứng

Công cụ một lần của SOURCE-CLEANUP-002 nằm tại
`D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514\_work\cleanup002.py`
(bản sao: `.local/source-cleanup002/`). Mặc định dry-run; chỉ thao tác tệp
trong manifest, kiểm lại size/mtime và ranh giới thư mục, không đi theo junction.

1. Liệt kê (`filelist.py`) → phân loại (`plan`) → xem `units.tsv`/`kept.tsv`.
2. `archive --execute`: chép sang archive, nội dung trùng dùng hardlink NTFS,
   zip filestore lưu dạng giải nén + `*.zipmeta.json`; kiểm SHA256/CRC.
3. `verify`: đọc lại toàn bộ nội dung archive.
4. `restore --dest-root <thư mục thử>`: khôi phục mẫu và so sánh.
5. `purge --group B --execute`: chỉ xóa bản gốc đã có bản archive xác minh.

Khôi phục một thư mục về vị trí cũ:

```powershell
.\.venv\Scripts\python.exe D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514\_work\cleanup002.py restore --archive D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514 --prefix ".local/<task>/<thư mục>" --dest-root "C:\TANPHAT ONE" --execute
```

Tệp upstream đã xóa khỏi snapshot task (giống hệt Git) tái tạo bằng
`git archive 82e9ea27 addons odoo setup debian doc`.
