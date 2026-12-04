# TANPHAT ONE — Kiến trúc tách hai môi trường & Quy trình phát hành (ENV-SPLIT-001)

Tài liệu vận hành chính thức cho mô hình tách độc lập **PRODUCTION** (`https://tpdholding.vn`) và **DEV/REVIEW** (`https://tpone.tadic.vn`) trên máy chủ `PAC-PC` (`server-pc`).

---

## 1. Chính sách phát hành hiện hành (thay thế quy tắc đẩy thẳng mọi commit lên bản chính)

- **DEV/REVIEW (`https://tpone.tadic.vn` — nhánh `dev`):** áp dụng nguyên tắc *“Làm đến đâu deploy đến đó”* cho đội phát triển và nhóm người dùng được cấp quyền review. Môi trường này cách ly hoàn toàn về ứng dụng, database, filestore, session, role DB và cấu hình; dữ liệu nhân sự/lương/CCCD/ngân hàng/ảnh đã ẩn danh và mọi tích hợp tác động thật (ENTI, AI, email, push, webhook) mặc định bị khóa.
- **PRODUCTION (`https://tpdholding.vn` — nhánh `main` + tag `rel-YYYYMMDD-NNN`):** dành cho lãnh đạo và nhân viên sử dụng chính thức, chứa dữ liệu nghiệp vụ thật và đồng bộ chấm công ENTI thật. **Chỉ nhận phiên bản cụ thể (tag/SHA) đã kiểm tra đạt trên DEV/REVIEW và được xác nhận chốt phát hành.** Tuyệt đối không tự đẩy working tree chưa commit hoặc đẩy mọi thay đổi đang review sang Production.

---

## 2. Sơ đồ kiến trúc hai môi trường

```mermaid
flowchart LR
    subgraph CF["Cloudflare Edge & Zero Trust Tunnel (tpone)"]
        CF_PROD["https://tpdholding.vn<br/>(Người dùng chính thức)"]
        CF_DEV["https://tpone.tadic.vn<br/>(Cloudflare Access + Origin Gate)"]
    end

    CF_SVC["Windows Service: Cloudflared<br/>(c681f2f0-62f2-4928-8632-433afe74dbab)"]
    CF_PROD --> CF_SVC
    CF_DEV --> CF_SVC

    subgraph PROD["PRODUCTION — C:\\TANPHAT-prod (tanphat-prod-net)"]
        PROD_ODOO["tp-prod-odoo<br/>127.0.0.1:8069 -> 8069<br/>Image bất biến: tanphat-one-prod:&lt;tag&gt;<br/>Mem: 4 GB · CPU: 2.5"]
        PROD_PG["tp-postgres (PG 16)<br/>127.0.0.1:5433 -> 5432<br/>DB: tp_tanphat_dev (dữ liệu thật)<br/>Vol: tanphat-one_tp_pgdata"]
        PROD_FS["C:\\TANPHAT-prod\\data\\{filestore,sessions}<br/>C:\\TANPHAT-prod\\secrets (ENTI + AI thật)"]
        PROD_ODOO --> PROD_PG
        PROD_ODOO --- PROD_FS
    end

    subgraph DEV["DEV/REVIEW — C:\\TANPHAT-dev (tanphat-dev-net)"]
        DEV_ODOO["tp-dev-odoo<br/>127.0.0.1:8079 -> 8069<br/>Mount RO: C:\\Projects\\TANPHAT-ONE (nhánh dev)<br/>Mem: 2 GB · CPU: 1.2"]
        DEV_PG["tp-dev-postgres (PG 16)<br/>127.0.0.1:5434 -> 5432<br/>DB: tp_tanphat_review (role tp_dev_app, NOSUPERUSER)<br/>Vol: tanphat-dev_tp_dev_pgdata"]
        DEV_FS["C:\\TANPHAT-dev\\data\\{filestore,sessions}<br/>Dữ liệu ẩn danh · Neutralized · ENTI/AI/Mail OFF"]
        DEV_ODOO --> DEV_PG
        DEV_ODOO --- DEV_FS
    end

    CF_SVC -->|"tpdholding.vn -> http://127.0.0.1:8069"| PROD_ODOO
    CF_SVC -->|"tpone.tadic.vn -> http://127.0.0.1:8079"| DEV_ODOO
```

---

## 3. Danh mục dịch vụ, thư mục, cổng và cơ sở dữ liệu trên `PAC-PC`

| Thành phần | PRODUCTION (`tpdholding.vn`) | DEV/REVIEW (`tpone.tadic.vn`) | Ghi chú cách ly |
| --- | --- | --- | --- |
| **URL công khai** | `https://tpdholding.vn` | `https://tpone.tadic.vn` | Tách cookie theo domain độc lập; `web.base.url.freeze = True` |
| **Origin nội bộ** | `http://127.0.0.1:8069` | `http://127.0.0.1:8079` | Chỉ bind loopback `127.0.0.1`, không mở cổng ra LAN/Internet |
| **Thư mục runtime** | `C:\TANPHAT-prod` | `C:\TANPHAT-dev` | Tách biệt ACL; DEV không mount `C:\TANPHAT-prod` hoặc `C:\TANPHAT-backups` |
| **Nguồn mã chạy** | Image bất biến `tanphat-one-prod:<release_tag>` đóng từ `C:\TANPHAT-prod\releases\<tag>\source` (`chmod a-w`) | `C:\Projects\TANPHAT-ONE` (nhánh `dev`), mount chỉ đọc (`:ro`) vào `/workspace` | Sửa file hoặc `git pull` ở DEV không thể làm đổi code/bundle của Production |
| **Container ứng dụng** | `tp-prod-odoo` (`4g` RAM, `2.5` CPU) | `tp-dev-odoo` (`2g` RAM, `1.2` CPU) | Dừng/restart DEV không ảnh hưởng Production |
| **Container PostgreSQL** | `tp-postgres` (`127.0.0.1:5433`, `3g` RAM) | `tp-dev-postgres` (`127.0.0.1:5434`, `1g` RAM) | Hai instance PG 16 riêng, 2 Docker bridge network riêng |
| **Database & Role** | `tp_tanphat_dev` (`dbfilter = ^tp_tanphat_dev$`, `list_db = False`) | `tp_tanphat_review` (`dbfilter = ^tp_tanphat_review$`, `list_db = False`, role `tp_dev_app` `NOSUPERUSER`) | Giữ nguyên tên kỹ thuật `tp_tanphat_dev` cho DB thật theo nguyên tắc bảo toàn |
| **Filestore & Session** | `C:\TANPHAT-prod\data\filestore\tp_tanphat_dev` & `data\sessions` | `C:\TANPHAT-dev\data\filestore\tp_tanphat_review` & `data\sessions` | Không dùng chung filestore, session hay `database.secret` |
| **Tích hợp ngoài** | ENTI thật bật (`live_enabled=True`), AI & cấu hình thật tại `C:\TANPHAT-prod\secrets` | `odoo-bin neutralize` + khóa cứng ENTI, AI, SMTP (`127.0.0.1:9`), push, webhook, cron ngoài | Chặn cả ở cấu hình, dữ liệu lẫn guard code (`_is_enti_neutralized`, `_tp_check_ai_not_neutralized`) |
| **Nhận diện môi trường** | Giao diện chuẩn `TANPHAT ONE`, header `X-TP-Env: production` | Thanh băng rôn cam `MÔI TRƯỜNG PHÁT TRIỂN / REVIEW` + phiên bản, tiêu đề `[DEV/REVIEW]`, `/robots.txt` `Disallow: /`, `X-Robots-Tag: noindex`, tiền tố xuất file `DEV-REVIEW_` & watermark PDF/XLSX | Ngăn nhầm lẫn màn hình và hồ sơ xuất thử với hồ sơ chính thức |

*Dịch vụ dùng chung máy giữ nguyên không can thiệp:* `retail_ai_web` (`127.0.0.1:13100`), `retail_ai_api` (`127.0.0.1:18100`), `retail_ai_postgres` (`127.0.0.1:5440`), `retail_ai_cloudflared`, Quick Tunnel cổng `8080` (metrics `20242`), và `9router` trên máy phát triển (`localhost:20128`). Container `tp-tunnel` (`localtunnel` cũ) đã gỡ bỏ để đóng đường vòng qua Cloudflare.

---

## 4. Quy trình Git và Vận hành chuẩn (`scripts/tp_env_ctl.ps1`)

Mọi thao tác vận hành trên `server-pc` thực hiện qua công cụ có rào bảo vệ `C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1`:

### 4.1. Kiểm tra trạng thái tổng thể
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 status
```

### 4.2. Deploy lên DEV/REVIEW (`tpone.tadic.vn`)
1. Commit thay đổi đúng phạm vi trên nhánh `dev` và `git push origin dev` (không đẩy working tree dở).
2. Trên `server-pc`, chạy:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules "<ds_module_neu_co>"
   ```
   Script kiểm tra working tree sạch, fast-forward nhánh `dev`, cập nhật `TP_DEV_SHA`, chạy migration trên `tp_tanphat_review` (nếu có `-Modules`), khởi động lại **chỉ `tp-dev-odoo`** và xác minh `X-TP-Env: dev-review` tại `127.0.0.1:8079`.

### 4.3. Phát hành lên PRODUCTION (`tpdholding.vn`)
1. Sau khi kiểm tra đạt chức năng, phân quyền và giao diện trên DEV/REVIEW, chốt commit phát hành trên `main` và gắn tag `rel-YYYYMMDD-NNN`, push lên `origin`.
2. Ghi nhận người duyệt phát hành (`-ApprovedBy`) và chạy lệnh phát hành tường minh trên `server-pc`:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 release-prod `
       -ReleaseTag rel-YYYYMMDD-NNN `
       -CommitSha <full_or_short_sha> `
       -ApprovedBy "<nguoi_xac_nhan>" `
       -Modules "<ds_module_can_upgrade_neu_co>"
   ```
   Quy trình tự động thực hiện tuần tự:
   - Sao lưu nhất quán Production (`C:\TANPHAT-backups\prod-env\<timestamp>\` gồm dump + filestore + cấu hình + kiểm TOC + `manifest.json`).
   - Trích xuất sạch `git archive` từ đúng `<CommitSha>` vào `C:\TANPHAT-prod\releases\<ReleaseTag>\source` và đóng image bất biến `tanphat-one-prod:<ReleaseTag>`.
   - Chạy nâng cấp module được chỉ định (`--no-http --stop-after-init --max-cron-threads=0`), cập nhật `.env` Production, khởi động `tp-prod-odoo`, kiểm `/web/health` == `200` + `X-TP-Env: production` và ghi sổ `C:\TANPHAT-prod\releases\release-history.jsonl`.
   - **Tuyệt đối không sao chép database DEV sang Production.**

### 4.4. Làm mới dữ liệu DEV an toàn (`refresh-dev`)
Khi cần cập nhật lại dữ liệu cấu trúc từ Production sang DEV để kiểm thử:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 refresh-dev
```
*(Có thể truyền `-DumpPath "C:\TANPHAT-backups\...\tp_tanphat_dev.dump"` để dùng bản sao lưu có sẵn mà không cần dừng `tp-prod-odoo`).*
- Script khóa cứng mục tiêu chỉ cho phép `tp_tanphat_review` trên `tp-dev-postgres:5434` (`scripts/tp_dev_refresh.py` chặn mọi kết nối tới `tp_tanphat_dev` / `tp-postgres` / `5433`).
- Dừng `tp-dev-odoo` hoàn toàn trước khi nạp dump, chạy `odoo-bin neutralize`, xóa ảnh hồ sơ/CCCD/lương/ngân hàng/passkey/session/hàng đợi mail, ẩn danh toàn bộ tên nhân viên sang `Nhân sự thử nghiệm TPxxx` và cấp lại 4 tài khoản review (`dev.sysadmin`, `dev.admin`, `dev.manager`, `dev.staff` trong `C:\TANPHAT-dev\secrets\review_accounts.json`) rồi mới mở lại cổng `8079`.

---

## 5. Kế hoạch Rollback & Xử lý sự cố

1. **Lỗi ở môi trường DEV/REVIEW:**
   - Chỉ dừng/sửa `tp-dev-odoo` (`cd C:\TANPHAT-dev; docker compose stop odoo`) hoặc chạy lại `refresh-dev`.
   - **Tuyệt đối không** restart, restore hay đụng tới `tp-prod-odoo` / `tp-postgres` để chữa lỗi của DEV.
2. **Rollback Route Cloudflare:**
   - Trong Cloudflare Zero Trust (`Networks -> Tunnels -> tpone -> Public Hostname`): đảm bảo `tpdholding.vn -> http://127.0.0.1:8069`. Nếu DEV bảo trì, có thể tạm trỏ `tpone.tadic.vn` sang trang bảo trì hoặc dừng `tp-dev-odoo` (Cloudflare trả 502 cho riêng `tpone.tadic.vn`, Production không bị ảnh hưởng).
3. **Rollback Ứng dụng Production (khi schema tương thích ngược):**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease <tag_truoc_do>
   ```
   Chuyển `tp-prod-odoo` tức thì về image `tanphat-one-prod:<tag_truoc_do>` đã lưu sẵn trên máy chủ.
4. **Khôi phục Database & Filestore Production (chỉ khi thật sự cần thiết):**
   - **Không tự ý chạy restore đè lên Production nếu sau thời điểm backup đã có nhân viên phát sinh dữ liệu mới.**
   - Quy trình bắt buộc: (a) dừng `tp-prod-odoo` để ngắt ghi; (b) chụp backup trạng thái hiện tại trước; (c) đối soát các bản ghi phát sinh sau mốc backup (`tp_hr_attendance_day`, `tp_request`, `tp_announcement`, ...); (d) sau khi có quyết định phê duyệt rõ ràng, chạy `rollback -Target prod -Mode data -FromBackup "<thu_muc_backup>" -ConfirmDataLoss "<ly_do_duoc_duyet>"`.

---

## 6. Tự khởi động & Theo dõi dung lượng

- **Cloudflare Connector:** Windows Service `Cloudflared` (`StartMode = Auto`) tự chạy ở mức dịch vụ hệ thống ngay khi Windows khởi động (đã kiểm chứng thực tế sau sự kiện khởi động lại máy lúc `18:29:54` ngày 04/12/2026: `Cloudflared` tự lên trạng thái `Running`).
- **Docker & Hai cụm Odoo:** Khảo sát phát hiện tác vụ `RunDocker` trước đây chỉ gắn trigger một lần (`2026-11-16T23:59:00`) nên khi máy khởi động lại Docker Desktop chưa tự bật. Đã cập nhật `C:\Projects\TANPHAT-ONE\start_docker.bat` (tự khởi chạy `Docker Desktop.exe`, chờ daemon sẵn sàng rồi `docker compose up -d` tuần tự `C:\TANPHAT-prod` và `C:\TANPHAT-dev`) và gắn trigger `AtLogOn` cho `RunDocker` (không thay đổi chính sách tài khoản hay auto-login Windows; đã kích hoạt thử nghiệm qua Task Scheduler xác nhận cả 8 container lên `Healthy`).
- **Giới hạn Log & Dung lượng:** Toàn bộ container dùng logging driver `local` có xoay vòng tự động (`50m × 5` cho Production, `20m–30m × 3` cho DEV). Kiểm tra dung lượng ổ `C:` định kỳ qua lệnh `status`; không tự xóa các thư mục trong `C:\TANPHAT-backups` khi chưa có quy định retention được phê duyệt.
