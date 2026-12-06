# AI-CONNECT-001 — Runbook Triển khai, Vận hành & Rollback Kết nối AI thật (DEC-079)

> **Nguyên tắc bảo mật bắt buộc:** Tuyệt đối không đặt khóa API thật (`sk-...`, `AQ...`, mật khẩu dashboard gateway) vào mã nguồn Git, tài liệu, Docker image, bundle JS/XML hay log.

---

## 1. Kiến trúc triển khai độc lập laptop trên `PAC-PC` (`server-pc`)

```mermaid
flowchart LR
    U["Người dùng (Trình duyệt / Điện thoại)<br/>https://tpdholding.vn"] -->|"HTTPS (không có API key)"| CF["Cloudflare Tunnel (tpone)"]
    CF -->|"127.0.0.1:8069"| ODOO["tp-prod-odoo (Odoo 20)<br/>tanphat-one-prod:rel-20261206-002<br/>Đọc /run/tp-secrets/ai_secrets.json"]
    ODOO -->|"HTTP nội bộ Docker (tanphat-prod-net)<br/>http://tp-9router:20128/v1<br/>Bearer gateway key, stream=False"| GW["tp-9router (decolua/9router:latest)<br/>Bind loopback: 127.0.0.1:20128<br/>Data: C:\\TANPHAT-prod\\ai-gateway-data"]
    GW -->|"Upstream provider trên server"| UP["Nhà cung cấp AI upstream"]
```

- **Độc lập hoàn toàn với laptop:** `tp-9router` chạy trực tiếp dưới dạng container Docker bền vững trên `PAC-PC` (`C:\TANPHAT-prod\docker-compose.yml`, `restart: unless-stopped`, tự khởi chạy theo `C:\Projects\TANPHAT-ONE\start_docker.bat` qua Task Scheduler `RunDocker`). Tắt laptop không ảnh hưởng kết nối AI của `https://tpdholding.vn`.
- **Không phơi bày cổng quản trị ra mạng công khai:** `tp-9router` chỉ lắng nghe `127.0.0.1:20128` trên Windows host và phục vụ nội bộ trên mạng Docker `tanphat-prod-net` (`http://tp-9router:20128/v1`); không mở Cloudflare Tunnel cho gateway. Bắt buộc xác thực API key (`requireApiKey=true`, gọi thiếu/sai key trả `HTTP 401`) và bắt buộc đăng nhập dashboard (`requireLogin=true`).
- **Không có phụ thuộc cứng khởi động ERP:** `tp-prod-odoo` không khóa `depends_on` lên `tp-9router`; nếu gateway tạm gián đoạn, ERP vẫn khởi động và hoạt động bình thường.

---

## 2. Vị trí lưu trữ bí mật (ngoài Git, bền vững qua deploy/recreate)

| Thành phần | Đường dẫn trên `PAC-PC` | Mount trong container | Ghi chú cách ly |
| --- | --- | --- | --- |
| Cấu hình & khóa gateway của Production Odoo | `C:\TANPHAT-prod\secrets\ai_secrets.json` | `/run/tp-secrets/ai_secrets.json` (RW, `chmod 600`) | Biến `TP_AI_SECRETS_FILE=/run/tp-secrets/ai_secrets.json`; không dùng `ir.config_parameter`, không bake vào image bất biến; source `/workspace/custom_addons` giữ `chmod a-w` |
| Dữ liệu & SQLite của gateway `tp-9router` | `C:\TANPHAT-prod\ai-gateway-data\db\data.sqlite` | `/app/data` trong `tp-9router` | Tách hẳn khỏi `C:\TANPHAT-prod\secrets` nên `tp-prod-odoo` không có quyền đọc tệp DB nội bộ của gateway |
| Mật khẩu dashboard `tp-9router` | `C:\TANPHAT-prod\.env` (`TP_9ROUTER_INITIAL_PASSWORD`) | ENV `INITIAL_PASSWORD` của `tp-9router` | ACL Windows chỉ cấp `SYSTEM`, `Administrators`, tài khoản vận hành |
| Cấu hình DEV/REVIEW | `C:\TANPHAT-dev\secrets\` (không có `ai_secrets.json`) | `/run/tp-dev-secrets:ro` trong `tp-dev-odoo` | Tách biệt hoàn toàn; DB `tp_tanphat_review` chạy `neutralize` (`tp_ai.neutralized=True`, `tp_ai.enabled=False`, `TP_ENV_MODE=dev_review`) và nằm trên mạng `tanphat-dev-net` riêng |

---

## 3. Model đã kiểm chứng trên `tp-9router` (`PAC-PC`)

- **Base URL nội bộ (Production):** `http://tp-9router:20128/v1` (mã nguồn tự chuẩn hóa chống lặp `/v1/v1` hoặc `/chat/completions`, luôn gửi `stream: false`).
- **Model ưu tiên (đã kiểm chứng chat + tool-calling thật):** `gemini/gemini-3.5-flash-lite`
- **Model dự phòng (đã kiểm chứng chat + tool-calling thật):** `gemini/gemini-3-flash-preview`
- *(Các model chậm/timeout khi kiểm chứng thực tế như `gemini/gemini-3.6-flash`, `gemini/gemini-3.7-flash`, `gemini/gemini-3.8-flash` không được đặt làm fallback cho đến khi có upstream phù hợp.)*

---

## 4. Hướng dẫn xoay vòng khóa, kiểm tra kết nối & thêm tài khoản upstream trên server

### 4.1. Thay khóa API hoặc đổi model từ giao diện quản trị TANPHAT ONE
1. Đăng nhập tài khoản **Admin hệ thống** tại `https://tpdholding.vn` (nhấn `Ctrl+F5` nếu vừa nâng cấp).
2. Mở **Trợ lý AI TANPHAT ONE** → bấm biểu tượng **Cấu hình kỹ thuật** (chỉ Admin hệ thống mới thấy và gọi được).
3. Kiểm tra dải trạng thái (môi trường, nguồn cấu hình `Tệp bí mật`, đường dẫn `/run/tp-secrets/ai_secrets.json (ghi được)`).
4. Nhập khóa mới vào ô **Khóa truy cập (API Key)** (ô dạng `password`, không trả key thô về trình duyệt) → bấm **Lưu cấu hình** (ghi atomic vào `/run/tp-secrets/ai_secrets.json`).
5. Bấm **Lấy danh sách model từ cổng** để chọn model ưu tiên/dự phòng, sau đó bấm **Kiểm tra kết nối** để xác nhận đủ 4 bước (**Key · Mạng · Xác thực · Model**), độ trễ (`ms`) và mã truy vết (`request_id`).

### 4.2. Đăng nhập thêm tài khoản OAuth hoặc thêm khóa upstream trên `tp-9router` của `PAC-PC`
`tp-9router` trên server không sao chép phiên OAuth cá nhân từ laptop. Khi muốn gắn thêm tài khoản upstream (OAuth hoặc thêm API key dự phòng) trực tiếp trên server:
1. Từ máy quản trị, mở đường hầm SSH chỉ về loopback (không mở cổng công khai):
   ```powershell
   ssh -L 20129:127.0.0.1:20128 server-pc
   ```
2. Mở trình duyệt tại `http://localhost:20129/dashboard`, đăng nhập bằng `TP_9ROUTER_INITIAL_PASSWORD` lưu trong `C:\TANPHAT-prod\.env`.
3. Vào **Providers** để tự đăng nhập OAuth hoặc thêm khóa upstream, sau đó đóng đường hầm SSH.

### 4.3. Kiểm thử AI có kiểm soát trên DEV/REVIEW (khi cần)
- Mặc định DEV/REVIEW luôn chặn gọi AI ngoài (`error_code = disabled_dev`).
- Không sao chép khóa Production sang DEV. Nếu cần kiểm thử AI thật trên DEV, cấp một khóa sandbox riêng có giới hạn mức dùng trong `C:\TANPHAT-dev\secrets\ai_secrets.json` và bật có chủ đích `ir.config_parameter` `tp_ai.allow_dev_sandbox = 1` (vẫn giữ nguyên khóa ENTI/SMTP/cron của `neutralize`), sau khi thử xong tắt lại `tp_ai.allow_dev_sandbox = 0`.

---

## 5. Rollback

1. **Rollback ứng dụng `tp_enterprise_ops` trên Production:**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261205-001
   ```
2. **Rollback cấu hình AI về cấu hình trước khi chuyển sang `tp-9router` (nếu cần):**
   Khôi phục tệp sao lưu tại `C:\TANPHAT-backups\ai-connect-001\pre_20261206\ai_secrets.json.bak` về `C:\TANPHAT-prod\secrets\ai_secrets.json` (không cần rebuild image hay khởi động lại DB).
3. **Tắt khẩn cấp gọi AI ngoài mà vẫn giữ nguyên ERP:**
   Mở hộp thoại **Cấu hình kỹ thuật** → bỏ tích **Bật kết nối AI bên ngoài** → **Lưu cấu hình** (hoặc đặt `"enabled": false` trong `C:\TANPHAT-prod\secrets\ai_secrets.json`). ERP và các phân hệ nghiệp vụ tiếp tục hoạt động bình thường.
