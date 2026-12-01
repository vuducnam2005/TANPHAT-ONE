# SOURCE-CLEANUP-002 — Biên bản dọn workspace (01/12/2026)

CHG-20261201-012. Phạm vi: máy phát triển `C:\TANPHAT ONE`. Không đụng PC server,
không chạy SQL, không đổi dữ liệu nghiệp vụ, quyền, cấu hình runtime hay 9router.
Quy tắc lưu trữ từ nay: [TP_LOCAL_STORAGE_RETENTION](../operations/TP_LOCAL_STORAGE_RETENTION.md).

## 1. Trước / sau (đo bằng liệt kê không đi theo junction, logical size)

| | Trước (16:15) | Sau (19:00) |
| --- | --- | --- |
| Dung lượng | 98,99 GiB | 21,14 GiB |
| Số tệp | 789.332 | 182.900 |
| Số thư mục | 167.110 | 35.509 |
| `.local` | 97,27 GiB / 713.812 tệp | 19,45 GiB / 110.641 tệp |
| Ổ C: trống | 16,06 GiB | 111,57 GiB |
| Ổ D: trống | 40,87 GiB | 25,83 GiB (archive 15,0 GiB) |

Allocated size ước tính lớn hơn logical ~1,7% (cluster 4 KiB). 0 lỗi truy cập khi
liệt kê. 2 junction (`.local/hr001/node_modules`, `.local/kd-report-ui002/node_modules`
→ cache Codex ngoài workspace) không đi theo, không xóa.

Workspace giảm 77,86 GiB (A 11,27 + B 66,59). Ổ C trống thêm 95,5 GiB trong cùng
khung giờ: phần vượt 77,86 GiB đến từ hoạt động khác trên máy (thư mục `%TEMP%`
bị dọn lúc 16:13), không tính là kết quả cleanup. Thực trống thêm toàn máy
(C + D) do cleanup ≈ 62,8 GiB vì 15,0 GiB đã chuyển sang D.

98,99 GiB ban đầu không phải code: source dự án (custom_addons/scripts/docs/ops)
~29 MB; upstream Odoo 1,07 GiB; dependency `.venv`+`node_modules` 0,29 GiB;
runtime PostgreSQL/filestore 11,9 GiB; còn lại là backup, snapshot, profile và
bằng chứng theo task trong `.local`. Dọn không làm web chạy nhanh hơn.

## 2. Đã xử lý

**Nhóm A — xóa thật, tái tạo được (548.788 tệp, 11,27 GiB):**

| Loại | Tệp | Dung lượng | Bằng chứng / cách tái tạo |
| --- | --- | --- | --- |
| Bản sao upstream `addons/odoo/setup/doc` trong 11 snapshot task | 539.718 | 11,00 GiB | Băm SHA-256 từng tệp = tệp tracked trong repo (git status sạch, commit `82e9ea27`); `git archive 82e9ea27 ...` |
| `__pycache__` (custom_addons trừ `tp_request` đang sửa, scripts, addons, odoo, `.local`) | 7.748 | 0,10 GiB | Python tự sinh lại |
| Profile Chromium của audit đã đóng (6 thư mục zoom-profile) | 1.238 | 0,17 GiB | Chứa cookie; Playwright tạo mới |
| `.ruff_cache` | 84 | ~0 | ruff tự sinh |

**Nhóm B — chuyển archive rồi gỡ khỏi workspace (57.714 tệp, 66,59 GiB, 281 đơn vị):**
backup DB/filestore lịch sử (`backup-*`, `main-/test-backup-*`, `database-archives`,
`ops-001` rehearsals/backups), snapshot filestore + dump của các DB diễn tập đã drop
(cụm chỉ còn `tp_tanphat_dev`, `tp_tanphat_test`), thư mục `data/`, `odoo-data/` của
clone đã drop, tệp lịch sử > 5 MB đã đóng (dump, `preserve-*.json`, git index copy,
`latest_deploy_full*.sql/.dump`, `filestore_deploy.tar.gz`) và tệp rỗng `=` ở gốc.

- Archive: `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514` (ACL riêng), hướng
  dẫn `RESTORE.md`, mapping `recovery-mapping.jsonl` (đường dẫn gốc → archive, SHA-256).
- Nội dung trùng lưu một lần (hardlink): 66,59 GiB nguồn → 14,86 GiB, 8.630 nội dung.
- Zip filestore lưu giải nén + `*.zipmeta.json`; dựng lại trùng từng byte bản gốc.
- Kiểm chứng: `verify` băm lại 8.630 nội dung, 91.884 đường dẫn, 0 lỗi; khôi phục thử
  2 lượt 1.111 tệp + 6 zip, 100% trùng SHA-256/mtime; xóa nguồn chỉ khi mapping
  đã xác minh và size/mtime chưa đổi (0 bỏ qua, 0 tệp khóa; 27.103 blob có cờ
  ReadOnly được bỏ cờ ngay trước khi xóa).

## 3. Giữ nguyên (nhóm C) và lý do

- Runtime: `.local/postgres/data`, `.local/odoo` (data_dir 18069), `.local/test`
  (data_dir 18079), `odoo.conf`, `*secrets*.json`, `.local/logs`, `.local/ai-workflow`,
  `.local/.playwright-cli`, `.local/git-baselines` (bundle phục hồi Git chưa kiểm).
- Điểm khôi phục local mới nhất: test `attendance-correction003/verify-backup-20261123T165743`
  (đầy đủ), `attendance-workspace003/test-backup-20261120T093609`; dev
  `validation002/main-backup-20261119T193650`, `hr-login-rename-fix016/main-backup-20261119T140631`
  (filestore đầy đủ).
- Mọi thư mục/tệp có thay đổi từ 24/11 (phiên đang làm, kể cả
  `base-request-research-20261201`, `wave1_test_datadir`), mọi đường dẫn `.local`
  mà code/test/script tham chiếu, helper `ops.py`/`runtime.ps1`, `candidate*`,
  `rollback*`, ảnh/JSON bằng chứng nhỏ.
- Source, upstream, `.venv`, `frontend/node_modules`, `deliverables/` (tài liệu bàn giao).
- Code: đồ thị import AST cho thấy mọi module Python không phải test trong
  `custom_addons` đều được import; không có code chết đủ bằng chứng để xóa.

## 4. Chưa đủ bằng chứng (nhóm D) — giữ và ghi nhận

1. `docs/prompts/` (23 prompt, 0,5 MB): `README.md` đang có sửa đổi chưa commit của
   phiên khác và cột trạng thái đã cũ; cần đối chiếu từng prompt với status/changelog.
2. Kho của SOURCE-CLEANUP-001 (`C:\TANPHAT ONE ARCHIVE\...`) **không còn tồn tại**:
   25/35 prompt lưu trữ năm 12/11 không còn bản; 10 prompt khôi phục được từ Git
   (`git show c62377a2^:docs/prompts/<tên>`). Link trong `docs/prompts/README.md` đã hỏng.
3. `tp_equipment/static/src/dashboard/*` không nạp asset nhưng manifest ghi cố ý giữ;
   `tp_web_login/data/ir_config_parameter_data.xml` giữ làm lịch sử AUTH-002.
4. DB test thiếu blob có sẵn từ trước: 12 trong `.local/test/data`, 65 trong
   `.local/odoo/filestore/tp_tanphat_test` (31 bản có trong archive). Dev: 0 thiếu.
5. `.local/hr-auth-focus009/chrome-profile` (hồ sơ có mật khẩu test, giữ có chủ đích),
   profile zoom trong `native-stabilize001/ctr-native001` (script tham chiếu).
6. 33 tệp upstream trong snapshot khác kích thước với repo — không xóa.
7. `docker-compose.yml` đang chứa mật khẩu DB dạng rõ trong Git — ngoài phạm vi,
   cần đổi mật khẩu trên server nếu xử lý.
8. Dọn file trên PC server chưa làm: cần kiểm kê/manifest riêng theo cấu hình server.

## 5. Kiểm chứng chức năng

- Danh sách tệp trước/sau: vùng PostgreSQL, filestore 18069/18079, cấu hình, secret,
  git-baselines, `custom_addons`, `scripts`, `docs`, `ops`, `addons`, `odoo`, `.venv`,
  `frontend`, `deliverables`: 0 tệp mất, 0 tệp đổi; `git ls-files -d` = 0.
- PostgreSQL 55432 (đang dừng do phiên Request tắt lúc 16:12) được khởi động lại
  bằng lệnh như `scripts/dev.py` để kiểm và để chạy; DB: chỉ dev/test.
- Odoo `--stop-after-init`: test 112 module, dev 101 module, 0 ERROR/CRITICAL.
- 18079 tạm thời (không cron): `/web/health` 200, `/web/login` → `/dang-nhap` 200,
  4 bundle frontend 200; bundle `web.assets_backend` biên dịch trong shell (3.297 tệp,
  JS 9,87 MB, CSS 1,93 MB, có `tp_request`/`tp_equipment`/`tp_hr_*`/`tp_reporting`),
  rollback, không đăng nhập. Đã tắt tiến trình 18079 tự khởi động.
- Attachment dev: 683 bản ghi, 0 blob thiếu. Đếm: 39 nhân viên, 28 user, 55 thiết bị.
- `https://tpone.tadic.vn/web/health` 200, đăng nhập 200 (server không bị tác động).
- 9router `:20128` giữ nguyên PID 21872, HTTP 200.
- Chưa kiểm: thao tác nghiệp vụ trên trình duyệt (HR, chấm công, Kho, Request, Báo cáo,
  Trợ lý AI) vì cleanup không đổi source/runtime của các phần này; không đăng nhập
  để tránh đá văng phiên (một phiên/tài khoản).

## 6. Push và PC server (CHG-20261201-013)

- Commit `131f4d33` đã push lên `origin/main` (chỉ 7 tệp cleanup; diff dở của
  phiên khác không đưa vào).
- Đồng bộ 7 tệp đó lên `C:\Projects\TANPHAT-ONE` trên PC server: baseline khớp
  `60b51265`/`64437c79`; backup bản cũ `C:\TANPHAT-backups\source-cleanup002\20261201T192100\source-pre.tar.gz`
  (4 tệp, SHA256 `5e7f3dae97cb352b3ee793cd6ebb57c5f00b61ae1aa3c3d964914438a3077929`);
  7/7 SHA256 khớp sau khi giải nén.
- Không restart/upgrade: container giữ nguyên trạng thái, `tp-odoo` 0 ERROR trong
  10 phút, `docker compose config` hợp lệ, `https://tpone.tadic.vn` health/đăng nhập 200.
- Không áp manifest dọn của laptop lên server; dọn file server cần kiểm kê riêng.

## 7. Chống phình lại

- `.gitignore`: bỏ qua `docker_data/`, `latest_deploy_full*`, `*.dump`,
  `test-results/`, `playwright-report/`; cho phép theo dõi `.dockerignore`
  (kiểm `git ls-files -i -c --exclude-standard` = 0 tệp tracked bị ẩn).
- `.dockerignore`: build context chỉ còn `requirements.txt` (Dockerfile chỉ COPY tệp
  này; source/filestore mount lúc chạy). Áp dụng ở lần `docker compose build` tới.
- Công cụ một lần: `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514\_work\cleanup002.py`
  (bản sao `.local/source-cleanup002/tools/`), mặc định dry-run; không tạo tác vụ xóa định kỳ.

## 8. Giai đoạn 1 — Đồng bộ Git ↔ PC server (CHG-20261201-014)

Không restart, không upgrade, không đổi DB. Backup và nhật ký:
`C:\TANPHAT-backups\source-cleanup002-phase1\20261201T193610` (thư mục `.git`
trước thay đổi `git-dir.tar` 244.770.304 B SHA256 `f5db3388…`, trạng thái
trước/sau, bản cũ của tệp được đồng bộ, `init-db.sh` CRLF cũ).

| Hạng mục | Trước | Sau |
| --- | --- | --- |
| HEAD Git server | `fbcdbb39` (16/11), 325 M + 174 ?? | `f9a66d34` = `origin/main`, chỉ còn 1 tệp lệch |
| Lệch nội dung thật | 22 tệp + 54 tệp thiếu | 21 tệp + 54 tệp không chạy ở production (test, docs, script, runbook) đồng bộ theo `main` |
| Code đang chạy | — | Trùng `main`, trừ `tp_reporting/static/src/shell.js` = bản chưa commit của phiên Báo cáo, giữ nguyên |
| 5 tệp chỉ khác CRLF/LF | — | chuẩn hóa theo `main` (đã chứng minh `--ignore-cr-at-eol` rỗng) |
| Tệp lạ gốc repo | 10 tệp 310,8 MB | chuyển `C:\TANPHAT-backups\quarantine\20261201T193610-repo-root\` (10/10 SHA256, `manifest.json`), gồm `reset_db.sql` (DROP DATABASE production) và `custom_addons/update.tar.gz` |
| Tệp vận hành server | hiện là untracked | giữ tại chỗ (Task Scheduler `RunDocker`, `RunCloudflared`), ẩn bằng `.git/info/exclude` |
| `ops/docker/init-db.sh` | CRLF (lỗi bash khi khởi tạo lại volume) | LF trùng `main`; `.gitattributes` `*.sh text eol=lf` |
| Docker build cache | 6,28 GB | 1,59 GB (thu hồi 4,69 GB trong ổ ảo Docker; dung lượng Windows không đổi khi chưa nén VHDX) |
| `C:\TANPHAT-backups` | 2,94 GB, 79 thư mục | giữ nguyên, chưa có quy tắc retention được duyệt |

Kiểm sau thay đổi: container `tp-odoo`/`tp-postgres`/`tp-tunnel` giữ trạng thái;
`tp-odoo` 0 ERROR/CRITICAL 30 phút; `docker compose config` hợp lệ; 2 tác vụ
Task Scheduler và tunnel cloudflared còn nguyên; `https://tpone.tadic.vn`
health 200, `/dang-nhap` 200, 3 bundle frontend 200.

Ghi chú: trong lượt làm đã thử `core.autocrlf=false` cục bộ trên server rồi trả
về mặc định vì bản checkout gốc có 49.045 tệp CRLF (Odoo chạy bình thường với
CRLF); không ghi lại hàng loạt tệp đang chạy. Quy trình deploy bằng Git từ nay:
[chính sách giao bản](../operations/TP_CONTINUOUS_DELIVERY_POLICY.md).

## 9. Giai đoạn 2 — Gỡ script dùng một lần (CHG-20261201-015)

- Tag lưu trữ `archive/scripts-20261201` (trên `8d830341`, đã push) chứa đủ 125 tệp
  `scripts/`. Lấy lại: `git checkout archive/scripts-20261201 -- scripts/<tệp>`.
- Gỡ 83 tệp: họ `kd_*`, `ui_home00x*`, `dash_ui001*` (+ `dashboard_templates.py`),
  `native_data003*`, `native_stabilize001*`, `mobile001*`, `ctr_native001*`,
  `ui_shell_auth001*`, `hr001_ui`, `hr_dash001_*`, `hr_ui_002_job_verify`, script
  deploy/áp dữ liệu một lần (`deploy_fast_sync_001`, `deploy_system_url_001`,
  `apply_enti_live`, `migrate_hr_job_dev`) và 3 test của các harness đó.
- Bằng chứng: đồ thị tham chiếu (tên tệp, `import`, `require`) cho thấy không
  runbook, `AGENTS/CLAUDE`, code addon, test hay script được giữ nào gọi tới 83 tệp;
  chúng nhắm vào DB clone đã drop; không tiến trình nào đang dùng. 37 tài liệu chỉ
  nhắc tên dạng chữ (0 liên kết Markdown hỏng); `scripts/README.md` chỉ cách lấy lại.
- Giữ 42 tệp: `dev.py/.ps1`, `ai_workflow.py`, `backup_restore.py`, `check_contract.py`,
  `check_vi_catalog.py`, `verify_public_urls.py`, `hr001_hoot.cjs`, `hr_auth_focus009.cjs`,
  `hr_dash002_checks.cjs`, `enti_att002_*`, `ui_demo.py` (chờ quyết định giai đoạn 3) và
  27 test. `hr001_hoot.cjs` nhận `HOOT_MODULES` (mặc định như cũ) thay 3 bản sao
  `kd_access002_hoot`, `kd_report001_hoot`, `ui_home004_hoot`.
- Kiểm: `py_compile` 19/19, `node --check` 22/22; unittest `ai_workflow` 11, `backup_restore` 10,
  `enti_pure` 6, `hr_attendance_metrics` 5, `auth_session_001` 8, `hr_employee_export` 5 đạt.
  Có sẵn từ trước (không do dọn, tệp test và code liên quan không đổi):
  `test_hr_attendance_s3` 1 lỗi `NameError require_correction_admin`; HOOT
  `tp_kd_workspace` trên 18079 chạy qua bộ chạy mới nhưng 2 test không đạt
  (quá thời gian 5 s; kích thước trang 20/100).

## 10. Giai đoạn 3 — Code không dùng trong addon (CHG-20261201-016)

Tag lưu trữ `archive/demo-workspace-20261201` (trên `c741965c`, đã push).

| Gỡ | Bằng chứng |
| --- | --- |
| `custom_addons/tp_demo_workspace` (49 tệp), `scripts/ui_demo.py`, `scripts/tests/test_ui_demo.py` | `ir_module_module` = `uninstalled`, không phiên bản, 0 XML ID ở dev, test và production; không module nào phụ thuộc; môi trường demo đã ngừng 02/11 (runbook `UI_DEMO_001` ghi `RUNTIME_RETIRED_ARCHIVED`) |
| `tp_equipment/static/src/dashboard/{js,xml,scss}` | Không nằm trong bundle nào (giải glob của mọi manifest; 0 bản ghi `ir_asset`); manifest ghi đã thay bằng `redirect.js` |
| `tp_web_login/data/ir_config_parameter_data.xml` | Không khai báo trong manifest (README ghi “không nạp”) |

Rà method Python không ai gọi (AST, loại decorator/compute/onchange/constraint/
action/cron/override upstream/tên chuỗi trong XML-JS-Python): 13 ứng viên, **không
gỡ method nào** — 7 của `tp_contract` được gọi động `getattr(self, f'_tp_{action}')`;
`_tp_assert_delegated_account_target`, `_tp_checked_account` là chốt chặn/ngữ cảnh
bảo mật; `_tp_record_error`, `EntiClient.get_departments` là bề mặt API tích hợp;
`_tp_draft_schema` (Request) và `_has_submission` (Báo cáo) thuộc phiên khác đang làm.
Mọi module Python không phải test đều được import; chỉ 3 tệp static không nạp.

Kiểm: manifest `tp_equipment` hợp lệ; registry test 112/dev 101 module 0 ERROR;
`web.assets_backend` 3.297 tệp, JS 9.872.142 B, CSS 1.929.068 B — trùng từng byte
trước khi gỡ (giao diện không đổi). Không cần restart server.

## 11. Giai đoạn 4 — Tài liệu (CHG-20261201-017, CHG-20261201-018)

| Hạng mục | Kết quả |
| --- | --- |
| `docs/PROJECT_STATUS.md` | 752 → 57 KB (kích thước trong Git); mục trước 28/11/2026 và các bảng tổng quan/Next action/Blocker cũ chuyển nguyên văn sang [`docs/history/`](../history/README.md) |
| `docs/CHANGELOG.md` | 716 → 60 KB (kích thước trong Git); mục 28/10–27/11/2026 chuyển nguyên văn sang `docs/history/CHANGELOG_TO_20261127.md` |
| `ops/runbooks/` | 39 tệp → 9 runbook, [README](../../ops/runbooks/README.md) và `history/` (24 runbook của hạng mục đã đóng) |
| 6 `ops/runbooks/deploy-*.ps1` | Gỡ; lưu ở tag `archive/runbook-scripts-20261201` (`c1f620e9`, đã push) |
| Liên kết | 618 liên kết trong phần chuyển đi trỏ đúng tệp như trước; sửa 8 liên kết viết sai gốc; 27 tệp tham chiếu runbook đã cập nhật. Quét Markdown toàn repo: 430 → 422 link hỏng, không phát sinh mới |

Link hỏng còn lại là liên kết lịch sử tới prompt đã xóa/mất và tới bằng chứng
`.local` đã chuyển ra archive; cách tra trong [docs/history/README.md](../history/README.md).

Chưa làm:

- Gom `docs/prompts/` và sửa link trong `docs/prompts/README.md`, `docs/ROADMAP.md`:
  hai tệp đang có thay đổi chưa commit của phiên khác.
- Rút gọn `AGENTS.md`: cần người dùng duyệt, và tệp cũng đang có thay đổi chưa commit.

Checker: phiên SOURCE-CLEANUP-003 đang giữ `.local/ai-workflow/active.json`. Giai
đoạn này dùng checkpoint riêng `source-cleanup002-p4a/p4b.json` qua cùng logic
`scripts/ai_workflow.py`, nên không chạm checkpoint kia (SHA256 trước và sau như nhau).
`check` đạt khi bỏ qua checkpoint đang mở đó.

PC server: `git merge --ff-only 20907c7c` từ `8df4e380`, rc=0; 64 tệp, 0 tệp runtime.
`git status` sau deploy chỉ còn `custom_addons/tp_reporting/static/src/shell.js`
(bản chưa commit của phiên Báo cáo). Container không restart, `tp-odoo` 0 ERROR
trong 10 phút. Public: `/web/health` 200, `/dang-nhap` 200, `/web/login` 302 sang
`/dang-nhap`.
