# AI-ASSISTANT-HR-ATT-001 — Runbook Triển khai & Rollback Trợ lý AI TANPHAT ONE

## 1. Phạm vi & Kiến trúc
- **Tên sản phẩm UI:** `Trợ lý AI TANPHAT ONE` — `Hỗ trợ tra cứu nhân sự và chấm công`.
- **Addon chính:** `custom_addons/tp_enterprise_ops` (`20.0.1.0.5`), tích hợp nút mở không phụ thuộc vòng trên `custom_addons/tp_hr_workspace` (`20.0.1.24.7`), `custom_addons/tp_hr_attendance` (`20.0.4.0.5`) và khóa tham số bí mật trên `custom_addons/tp_admin_delegation`.
- **Giao tiếp AI:** chỉ đi từ backend Odoo qua OpenAI-compatible HTTP endpoint cấu hình ở server (`TP_AI_BASE_URL`, `TP_AI_API_KEY`, `TP_AI_MODEL_PRIMARY`, `TP_AI_MODEL_FALLBACK`), không gọi trực tiếp từ trình duyệt, không đặt khóa truy cập trong Git/JS/XML/URL query string hay `ir.config_parameter` plaintext.
- **Bảo mật cấu hình & nhật ký kỹ thuật:** chỉ **Admin gốc** (`tp_admin_delegation.group_original_admin`) có quyền mở hộp thoại `Cấu hình kỹ thuật`, kiểm tra kết nối và đọc `tp.ai.audit.log`. Admin ủy quyền (`DEC-054`/`DEC-062`), HR và nhân viên thường bị chặn ở backend (`AccessError`).

## 2. Cấu hình bí mật trên Server (Out-of-band, ngoài Git)
Đặt cấu hình qua biến môi trường container `tp-odoo` hoặc tệp JSON ngoài Git tại `/workspace/.local/ai_secrets.json` (tương ứng `C:\Projects\TANPHAT-ONE\.local\ai_secrets.json` trên PC server):

```json
{
  "enabled": true,
  "base_url": "<VERIFIED_OPENAI_COMPAT_BASE_URL>",
  "api_key": "<SERVER_SECRET_KEY>",
  "model_primary": "<VERIFIED_PRIMARY_MODEL>",
  "model_fallback": "<VERIFIED_FALLBACK_MODEL>",
  "timeout_seconds": 18,
  "max_turns_per_min": 20,
  "retention_days": 30
}
```

> **Lưu ý:** Không bao giờ commit `.local/ai_secrets.json` vào Git. Nếu xoay vòng API key, cập nhật qua màn hình `Cấu hình kỹ thuật` (Admin gốc) hoặc thay trong `.local/ai_secrets.json` trên server mà không đưa vào source code.

## 3. Triển khai lên PC Server (`192.168.1.73`)
1. **Backup trước khi nâng cấp:**
   - `pg_dump` CSDL `tp_tanphat_dev` từ container `tp-postgres` ra `C:\Projects\backups\`.
   - Sao lưu bản source hiện tại (`custom_addons` trọng yếu) trước khi giải nén commit mới.
2. **Đồng bộ source sạch & kiểm tra hash:**
   - Giải nén `git archive` từ đúng commit đã push trên `main`, đối chiếu SHA-256 trên 4 addon thay đổi.
   - Đánh dấu lại `mtime` toàn bộ `custom_addons/*/static/` theo chuẩn Odoo `assets` invalidation để tránh trình duyệt/server dùng bundle cũ.
3. **Nạp `.local/ai_secrets.json` an toàn:**
   - Đặt quyền/tệp ngoài Git tại `C:\Projects\TANPHAT-ONE\.local\ai_secrets.json`.
4. **Upgrade module & khởi động lại Odoo:**
   - Chạy `-u tp_admin_delegation,tp_hr_workspace,tp_hr_attendance,tp_enterprise_ops --stop-after-init`.
   - `docker restart tp-odoo` (tuyệt đối không tắt/ảnh hưởng `tp-postgres`, `tp-tunnel` hoặc tiến trình `9router` nếu đang chạy trên máy trạm khác).
5. **Kiểm chứng public trên `https://tpone.tadic.vn`:**
   - `/web/health` trả `200 pass`.
   - Asset mới biên dịch sạch trên DB live.
   - Kiểm tra hiển thị UI, quyền ẩn thông tin kỹ thuật với người thường, quyền Cấu hình kỹ thuật cho Admin gốc và kịch bản tra cứu/xem trước điều chỉnh công thực tế.

## 4. Rollback
1. Dừng cập nhật nếu lỗi phát sinh; khôi phục bản `custom_addons` đã backup (hoặc checkout commit trước đó) về `C:\Projects\TANPHAT-ONE`.
2. Nếu schema bảng `tp_ai_conversation` / `tp_ai_message` / `tp_ai_audit_log` ảnh hưởng, restore bản `pg_dump` đã chụp ở bước 1.
3. Chạy `-u tp_admin_delegation,tp_hr_workspace,tp_hr_attendance,tp_enterprise_ops --stop-after-init` trên bản code cũ và `docker restart tp-odoo`, kiểm tra lại `/web/health` và đăng nhập thực tế.
