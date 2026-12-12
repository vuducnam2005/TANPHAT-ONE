# CRM-001 — Triển khai và rollback

Phạm vi P1 (CHG-20261212-001, sửa ở CHG-20261212-002): `tp_crm_project_bridge 20.0.1.1.0`.
Code CRM **không** đặt trong `tp_kd_workspace`: `tp_hr_workspace/controllers/workspace_scope.py` chặn mọi
action có xmlid thuộc `tp_kd_workspace` với người không có workspace KH-KD, nên người dùng CRM thường sẽ
gặp "Không tìm thấy trang". `tp_kd_workspace` giữ nguyên `20.0.1.11.6` trong source. Kế hoạch: [CRM_001_PLAN.md](../../docs/ui/CRM_001_PLAN.md).

## Thay đổi P1

- Action mới: `tp_crm_project_bridge.action_crm_pipeline` (path `crm-co-hoi`), `action_crm_activities`,
  `action_crm_customers`, `action_crm_report_pipeline`. Không có context `show_lead_gen_button`/
  `show_team_switcher` nên không còn nút "Tạo tự động" (Generate) và dropdown "Tất cả đội nhóm".
- Menu gốc dùng lại (đổi cha/action/nhãn): `crm.menu_crm_opportunities` (Cơ hội — thẻ Trang chủ
  vẫn trỏ menu này), `crm.res_partner_menu_customer` (Khách hàng), `crm.crm_lead_menu_my_activities`
  (Hoạt động), `crm.crm_menu_report` (Báo cáo, chỉ `sales_team.group_sale_manager`),
  `crm.crm_opportunity_report_menu` (Phễu cơ hội), `crm.crm_menu_config` (Cấu hình); Giai đoạn,
  Thẻ, Lý do thua chuyển thẳng vào Cấu hình; Thành viên đội mở cho Quản lý bán hàng.
- Menu gốc **lưu trữ** (`active=False`, không xóa): `crm.crm_menu_sales`,
  `crm.sales_team_menu_team_pipeline`, `crm.crm_menu_leads`, `crm.menu_import_crm`,
  `crm.crm_menu_forecast`, `crm.crm_opportunity_report_menu_lead`, `crm.crm_activity_report_menu`,
  `crm.menu_crm_config_opportunity`, `crm.menu_crm_config_lead`,
  `crm.crm_team_menu_config_activities`, `crm.crm_team_menu_config_activity_types`,
  `crm.mail_activity_plan_menu_config_lead`, `crm.crm_recurring_plan_menu_config`.
- Nhãn tiếng Việt ghi cho mọi ngôn ngữ đã cài ở mỗi lần cài/nâng cấp (`_tp_crm_apply_menus`).
- Migration một lần `tp_crm_project_bridge/migrations/20.0.1.1.0/post-migrate.py`: `crm.iap.lead.enrich.setting=manual`,
  `crm.lead_mining_in_pipeline=False`; nếu **0 cơ hội** thì đổi tên 4 giai đoạn gốc thành Tiếp cận /
  Tìm hiểu nhu cầu / Gửi đề xuất / Thắng và thêm "Chờ quyết định" (sequence 4). Có dữ liệu thì giữ
  nguyên tên giai đoạn. Kiểm 12/12/2026: DEV và Production đều 0 cơ hội.

## Thay đổi P2 + P3 (CHG-20261212-005)

Module: `tp_crm_project_bridge 20.0.1.3.0`, `tp_kd_workspace 20.0.1.12.1` (cả hai cùng nâng). Không có migration;
chỉ thêm bảng `tp_crm_service_type`, cột `crm_lead.tp_service_type_id`, cột lưu `crm_lead.tp_win_rate` (tính lúc nâng cấp) và view/menu/quyền.

- P3: action `action_crm_report_result` (Thắng / thua), `action_crm_report_lost` (Lý do thua), view graph/pivot riêng cho Phễu; cả ba action chỉ `sales_team.group_sale_manager`.

- Bridge: model `tp.crm.service.type` + 5 loại mặc định (noupdate), trường `tp_service_type_id`, ràng buộc
  "cơ hội Thắng phải có dự án", wizard `tp.crm.convert.project` (nút **Chuyển thành dự án**), view riêng cho CRM
  (form/list/kanban/quick create/activity, `mode=primary` — view gốc và màn KH-KD không đổi), menu Cấu hình →
  Loại dịch vụ.
- KH-KD: `_kd_preproject_teams('prepare')` thêm đội KH-KD mà người dùng **vừa là thành viên vừa là nhân sự HR
  của phòng** đó; cơ hội trước dự án của đội đọc được cho cả đội (trước: chỉ owner), sửa vẫn chỉ owner/HEAD;
  thêm trường CRM gốc vào danh sách được sửa; `action_set_lost` cho owner (ghi bằng quyền hệ thống sau khi kiểm);
  chuyển dự án: owner/HEAD; HEAD lập dự án qua `tp.kd.head.command` (có nhật ký `tp.kd.head.event`);
  menu CRM mở cho `group_scoped_staff`; quyền đọc thẻ và wizard thua; view mở rộng ẩn cột tiền với nhóm này.
- Triển khai: DEV `deploy-dev -Modules tp_crm_project_bridge,tp_kd_workspace`; Production `release-prod -Modules
  tp_crm_project_bridge,tp_kd_workspace` (có backup).
- Rollback P2: view CRM mới tham chiếu trường `tp_service_type_id`, nên **không** chỉ đổi image. Dùng cả hai
  bước của `tp_env_ctl.ps1 rollback -Target prod`: `-Mode data -FromBackup <thư mục backup trước phát hành P2>`
  rồi `-Mode app -ToRelease rel-20261212-001`. Nếu chỉ cần tạm đóng CRM với nhân viên KH-KD (không rollback):
  bỏ nhóm `tp_kd_workspace.group_scoped_staff` khỏi menu `crm.crm_menu_root`.

## Triển khai

1. DEV: commit/push `dev`, `scripts/tp_env_ctl.ps1 deploy-dev -Modules tp_crm_project_bridge,tp_kd_workspace`
   (DEV từng nhận bản `tp_kd_workspace 20.0.1.12.0` của CHG-001; nâng lại KH-KD để xóa 4 action cũ của nó). Kiểm
   `127.0.0.1:8079` (`X-TP-Env: dev-review`), menu CRM, kanban không có Generate/team switcher.
2. Production: gói trên `origin/main` mới nhất, `release-prod` có backup, chỉ nâng
   `tp_crm_project_bridge` (Production chưa từng nhận bản KH-KD 20.0.1.12.0); warm assets, kiểm health/log, ghi biên nhận `USER-STANDING-20261208-TPD-AUTO`.

## Rollback

- Code: phát hành lại image/tag trước (`rel-…` liền trước trong `release-history.jsonl`).
- Dữ liệu menu (nếu chỉ cần mở lại menu gốc, không rollback image): trong odoo shell
  `env.ref('<xmlid>').active = True` cho các menu lưu trữ ở trên; trả cha/action gốc bằng
  `-u crm` (crm ghi lại menu của nó; sau đó **không** nâng `tp_crm_project_bridge` hoặc gỡ file
  `views/crm_pipeline.xml` khỏi manifest của bridge trước).
- Giai đoạn: đổi tên lại trong CRM › Cấu hình › Giai đoạn; xóa "Chờ quyết định" nếu chưa có cơ hội.
- Cài đặt làm giàu lead: `crm.iap.lead.enrich.setting=auto` (không cần vì `crm_iap_enrich` chưa cài).
