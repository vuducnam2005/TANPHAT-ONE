# tp_partner — TPD Holding · Khách hàng & Đối tác (CRM-002)

Danh bạ khách hàng, đối tác và nhà thầu phụ trên `res.partner`. Module thay phễu cơ hội CRM-001 trong app `crm.crm_menu_root`.

- Thiết kế: [docs/ui/CRM_002_DESIGN.md](../../docs/ui/CRM_002_DESIGN.md)
- Lược đồ và quyền: [docs/security/CRM_002_SCHEMA_AND_ACCESS.md](../../docs/security/CRM_002_SCHEMA_AND_ACCESS.md)
- Triển khai và rollback: [ops/runbooks/CRM_002_DEPLOY_AND_ROLLBACK.md](../../ops/runbooks/CRM_002_DEPLOY_AND_ROLLBACK.md)

## Thành phần

| Thư mục | Nội dung |
| :--- | :--- |
| `models/res_partner.py` | Mã `DT-xxxx`, vai trò, trạng thái hợp tác, người phụ trách, loại trừ đối tác nội bộ, số dự án/hợp đồng, giá trị hợp đồng (chỉ khi có quyền tài chính), chặn xóa khi đã có lịch sử |
| `models/partner_role.py` | `tp.partner.role` (6 vai trò mặc định) |
| `models/partner_document.py` | `tp.partner.document` (hồ sơ năng lực, hạn hiệu lực) và cron `_cron_expiry_reminder` nhắc người phụ trách trước 30 ngày |
| `models/partner_specialty.py` | `tp.partner.specialty` (lĩnh vực chuyên môn, 5 mục mặc định) — P2 |
| `models/partner_evaluation.py` | `tp.partner.evaluation` (đánh giá nhà thầu phụ, 4 tiêu chí 1–5) — P2 |
| `models/dashboard.py` | `get_tp_partner_dashboard` (KPI, biểu đồ, bảng, hoạt động gần đây), `action_tp_partner_open_kpi`, `action_tp_partner_open_segment`, `action_tp_partner_open_record`, `get_tp_partner_role_counts` |
| `models/home_card.py` | Thẻ "Đối tác" trên Trang chủ qua hook `_tp_home_extra_cards` của `tp_web_home` — P3 |
| `views/report_views.xml` | Menu Báo cáo: pivot/graph đối tác và đánh giá — P3 |
| `static/src/sidebar` | Sidebar port từ `tp_equipment` |
| `static/src/list` | Danh sách theo chuẩn bảng TP, chip vai trò, xuất Excel |
| `static/src/dashboard` | Dashboard OWL `tp_partner.dashboard` |

## Test

```powershell
python odoo-bin -c <conf> -d <test_db> -u tp_partner --test-tags /tp_partner --stop-after-init
```
