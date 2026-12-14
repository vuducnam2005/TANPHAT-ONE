# CRM-002 — Triển khai và rollback "Khách hàng & Đối tác"

## Module và phiên bản (P1)

| Module | Trước | Sau |
| :--- | :--- | :--- |
| `tp_partner` (mới) | — | 20.0.1.0.0 |
| `tp_crm_project_bridge` | 20.0.1.3.0 | 20.0.1.4.0 (lưu trữ menu phễu) |
| `tp_web_home` | 20.0.3.4.6 | 20.0.3.4.7 (bỏ thẻ "Cơ hội đang mở", đổi nhãn app) |
| `tp_branding` | 20.0.2.10.3 | 20.0.2.10.4 (route `/app/doi-tac`, `detail_base`) |
| `tp_kd_workspace` | 20.0.1.12.1 | không đổi (chỉ sửa test menu, không cần nâng) |

## Triển khai

```powershell
scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -InstallModules tp_partner -Modules tp_crm_project_bridge,tp_web_home,tp_branding
scripts/tp_env_ctl.ps1 release-prod -ReleaseTag <tag> -CommitSha <sha> -ApprovedBy USER-STANDING-20261208-TPD-AUTO -InstallModules tp_partner -Modules tp_crm_project_bridge,tp_web_home,tp_branding
```

`tp_partner` là module mới, nên truyền qua `-InstallModules` (`tp_env_ctl` chạy `-i`); Production đã có sẵn mọi phụ thuộc (`crm`, `contacts`, `tp_contract`, `tp_kd_workspace 20.0.1.12.1`, `tp_crm_project_bridge`) nên chỉ cài thêm `tp_partner`. Khi cài, hook đăng ký đối tác từ hợp đồng, quan hệ dự án và khoán thầu phụ đã có: có ghi dữ liệu, nên phải có bản sao lưu trước khi nâng cấp (release-prod tự làm).

Sau khi phát hành:

1. Warm bundle `web.assets_web` và grep marker `o_tp_partner_sidebar`, `tp_partner.dashboard`.
2. Mở `/app/doi-tac` bằng tài khoản QA: thấy sidebar và 6 thẻ KPI; Home có ô "Khách hàng & Đối tác".
3. Log: 0 ERROR; header `X-TP-Release` đúng tag.

## Rollback

1. Đưa app về `rel-20261212-003` (bản trước CRM-002) bằng quy trình rollback tiêu chuẩn của `tp_env_ctl`.
2. Gỡ `tp_partner` không xóa model gốc. Nếu không gỡ được ngay, mở lại menu phễu (dữ liệu và action vẫn còn):

   ```sql
   -- Chỉ khi cần mở lại phễu CRM-001 mà chưa rollback code
   UPDATE ir_ui_menu SET active = true WHERE id IN (
     SELECT res_id FROM ir_model_data WHERE model = 'ir.ui.menu' AND (module, name) IN (
       ('crm','menu_crm_opportunities'),('crm','res_partner_menu_customer'),('crm','crm_lead_menu_my_activities'),
       ('crm','crm_menu_report'),('crm','crm_opportunity_report_menu'),('crm','crm_menu_config'),
       ('crm','menu_crm_lead_stage_act'),('crm','menu_crm_lead_categ'),('crm','menu_crm_lost_reason'),
       ('crm','crm_team_config'),('crm','crm_team_member_config'),('crm','crm_config_settings_menu'),
       ('tp_crm_project_bridge','menu_crm_service_types'),('tp_crm_project_bridge','menu_crm_report_result'),
       ('tp_crm_project_bridge','menu_crm_report_lost')));
   ```

3. Schema có thay đổi: cột mới trên `res_partner` (`tp_partner_code`, `tp_cooperation_state`, `tp_blacklist_reason`, `tp_owner_user_id`, `tp_main_contact_id`, `tp_in_directory`), bảng `tp_partner_role`, `tp_partner_role_rel`, `tp_partner_document`. Code cũ bỏ qua các cột này. Nếu cần trả dữ liệu nguyên trạng, khôi phục từ bản sao lưu trước nâng cấp mà release-prod ghi trong receipt.
4. Không xóa cột hoặc model CRM-001. Không chép dữ liệu DEV lên Production.

## P2 — nhà thầu phụ và hồ sơ năng lực

| Module | Trước (P1) | Sau (P2) |
| :--- | :--- | :--- |
| `tp_partner` | 20.0.1.0.0 | 20.0.1.1.0 (lĩnh vực, khu vực, đánh giá, cron nhắc hạn, tab Khoán) |
| `tp_branding` | 20.0.2.10.4 | 20.0.2.10.5 (route `/app/doi-tac/danh-gia`, `/app/doi-tac/linh-vuc`) |

```powershell
scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_partner,tp_branding
scripts/tp_env_ctl.ps1 release-prod -ReleaseTag <tag> -CommitSha <sha> -ApprovedBy USER-STANDING-20261208-TPD-AUTO -Modules tp_partner,tp_branding
```

Nâng cấp tạo bảng `tp_partner_specialty`, `tp_partner_specialty_rel`, `tp_partner_region_state_rel`, `tp_partner_evaluation`; thêm cột `res_partner.tp_evaluation_score`, `tp_evaluation_count`, `tp_partner_document.reminder_expiry_date`; nạp 5 lĩnh vực mặc định và cron `Khách hàng & Đối tác: nhắc hồ sơ năng lực sắp hết hạn` (hằng ngày). Không đổi dữ liệu có sẵn.

Sau khi phát hành: warm bundle và grep marker `partner_evaluations`, `tp_specialty_ids`; kiểm cron có mặt và đang bật; log 0 ERROR.

Rollback P2: đưa app về bản P1 `rel-20261212-004` bằng `tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261212-004`. Bảng/cột mới để lại, code P1 bỏ qua; cron P2 trỏ tới phương thức không còn nên phải tắt: `UPDATE ir_cron SET active = false WHERE id = (SELECT res_id FROM ir_model_data WHERE module = 'tp_partner' AND name = 'ir_cron_document_expiry_reminder');`. Cần trả dữ liệu nguyên trạng thì khôi phục backup trước nâng cấp ghi trong biên nhận.

## P3 — dashboard đầy đủ, báo cáo, thẻ Trang chủ

| Module | Trước (P2) | Sau (P3) |
| :--- | :--- | :--- |
| `tp_partner` | 20.0.1.1.0 | 20.0.1.2.0 (biểu đồ, bảng, hoạt động gần đây, Báo cáo pivot/graph, thẻ Home) |
| `tp_branding` | 20.0.2.10.5 | 20.0.2.10.6 (route `/app/doi-tac/bao-cao`, `/app/doi-tac/bao-cao-danh-gia`) |

```powershell
scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules tp_partner,tp_branding
scripts/tp_env_ctl.ps1 release-prod -ReleaseTag <tag> -CommitSha <sha> -ApprovedBy USER-STANDING-20261208-TPD-AUTO -Modules tp_partner,tp_branding
```

Nâng cấp thêm 4 cột lưu `tp_partner_evaluation.value_*` (tính lại từ điểm sẵn có), view pivot/graph, 2 action và menu Báo cáo. Không đổi dữ liệu nghiệp vụ. `tp_web_home` không đổi: thẻ đi qua hook `_tp_home_extra_cards` đã có.

Sau khi phát hành: warm bundle và grep marker `o_tp_pd_columns`, `action_tp_partner_open_segment`; log 0 ERROR.

Rollback P3: `tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease <tag P2>`; các cột `value_*` để lại, code P2 bỏ qua; menu Báo cáo và view pivot đánh giá còn trong DB nhưng view đó dùng cột `value_*` mà code P2 không khai báo, nên lưu trữ menu Báo cáo: `UPDATE ir_ui_menu SET active=false WHERE id IN (SELECT res_id FROM ir_model_data WHERE module='tp_partner' AND name IN ('menu_group_reports','menu_report_partners','menu_report_evaluations'));`.

## Biên nhận P1

- DEV `e721c90a` (CHG-20261212-012): health 200, log deploy 0 ERROR.
- Production `rel-20261212-004 / b8cb94ca` (CHG-20261212-014): backup `C:\TANPHAT-backups\prod-env\20261212T190048`, health 200, `X-TP-Release: b8cb94ca`, log 0 ERROR, bundle `cd6f58f` có code mới.

## Biên nhận P2

- Production `rel-20261212-005 / c439c1c6` (= `main b8cb94ca` + CRM-002 P2, trùng DEV `7a2c31ea`): backup trước nâng cấp `C:\TANPHAT-backups\prod-env\20261212T232144` (dump 10 885 962 bytes / 17 542 TOC, SHA C9800A20…54AB077F; filestore SHA 8421470B…3ACF972); nâng `tp_partner 20.0.1.1.0`, `tp_branding 20.0.2.10.5`. `tpdholding.vn/web/health` 200, `X-TP-Env: production`, `X-TP-Release: c439c1c6`; log phát hành và log container 20 phút: 0 ERROR/CRITICAL. Kiểm chỉ đọc: 5 lĩnh vực mặc định, 0 đánh giá, cron `ir_cron_document_expiry_reminder` đang bật (1 ngày), 2 menu mới. Warm bundle: `/web/assets/fbf8fa2/web.assets_web.min.js` 200 (chứa `partner_evaluations`, `tp_specialty_ids`, `tp_region_state_ids`), `/web/assets/1baa37e/web.assets_web.min.css` 200. Rollback: `tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261212-004` rồi tắt cron P2 (runbook CRM-002). Căn cứ `USER-STANDING-20261208-TPD-AUTO`. Chưa xem bằng trình duyệt trên Production.

## Biên nhận P3

- DEV `3f162502` (CHG-20261212-018): health 200, log deploy 0 ERROR.
- Production `rel-20261212-006 / c10ce836` (= `main c439c1c6` + CRM-002 P3, trùng DEV `3f162502`): backup trước nâng cấp `C:\TANPHAT-backups\prod-env\20261213T001931` (dump 10 920 348 bytes / 17 606 TOC, SHA 0963B8AB…89EC0079; filestore SHA C8E15BAB…B40C95); nâng `tp_partner 20.0.1.2.0`, `tp_branding 20.0.2.10.6`. `tpdholding.vn/web/health` 200, `X-TP-Env: production`, `X-TP-Release: c10ce836`; log phát hành và log container 30 phút: 0 ERROR/CRITICAL. Kiểm chỉ đọc: 3 menu Báo cáo đang bật, 4 cột `value_*` trên `tp_partner_evaluation`, 0 đánh giá. Warm bundle: `/web/assets/ff3afbb/web.assets_web.min.js` 200 (chứa `o_tp_pd_columns`, `action_tp_partner_open_segment`, route `bao-cao-danh-gia`), `/web/assets/2bca790/web.assets_web.min.css` 200 (chứa `o_tp_pd_columns`). Rollback: `tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261212-005` rồi lưu trữ menu Báo cáo (runbook CRM-002). Căn cứ `USER-STANDING-20261208-TPD-AUTO`. Chưa xem bằng trình duyệt trên Production.
