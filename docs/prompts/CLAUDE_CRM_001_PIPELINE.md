# CRM-001 — CRM gọn theo nghiệp vụ TPD: dọn app gốc, phễu cơ hội trước dự án, chuyển sang KH-KD

Ngày 12/12/2026. Trạng thái **PROMPT_READY — chưa triển khai**.
Kế hoạch gốc: [CRM_001_PLAN.md](../ui/CRM_001_PLAN.md). Đọc hết kế hoạch trước khi làm;
prompt này là phần giao việc, kế hoạch là phần lý do và wireframe.

## 1. Mục tiêu và cách tiếp nhận

Làm việc trong `C:\TANPHAT ONE`. Biến app CRM gốc Odoo (ảnh người dùng: kanban rỗng, menu
Bán hàng/Báo cáo/Cấu hình, nút `Tạo tự động`, dropdown `Tất cả đội nhóm`, 6 kiểu xem) thành
**phễu cơ hội trước dự án của TPD**: gọn, tiếng Việt, đúng quyền, và khi thắng thì chuyển
thẳng sang "Hồ sơ dự án và hồ sơ thầu" của KH-KD **trên cùng bản ghi `crm.lead`**.

Kết quả phải khác rõ màn cũ: menu còn 5 mục, không còn công cụ thừa, kanban/form đúng trường
TPD dùng. Không chỉ đổi nhãn rồi báo xong.

Được sửa application code trong phạm vi prompt. Làm theo vertical slice, giai đoạn
**P1 → P2 → P3**; mỗi giai đoạn hoàn tất thì kiểm, commit/push `dev`, deploy DEV rồi
`release-prod` theo `USER-STANDING-20261208-TPD-AUTO` (AGENTS.md, chỉ thị 08/12/2026).

**Cổng quyết định:** P1 làm ngay. Trước P2, kiểm mục 9 của kế hoạch: nếu người dùng đã chốt thì
theo câu trả lời; nếu chưa, dừng sau P1 và hỏi đúng các câu còn mở. Chỉ dùng "mặc định" ở mục 6
khi người dùng nói rõ chấp nhận mặc định.

## 2. Đọc và kiểm baseline

Đọc `AGENTS.md`, `docs/PROJECT_STATUS.md`, mục mới nhất `docs/CHANGELOG.md`,
`docs/AI_CHANGE_WORKFLOW.md`, `docs/DECISIONS.md`, `.agents/skills/tanphat-odoo-delivery/SKILL.md`,
`docs/ui/TP_TABLE_FILTER_STANDARD.md`, `docs/ui/TP_FORM_VALIDATION_STANDARD.md`,
`docs/architecture/TP_KD_MEETING_REFINEMENT_20261109.md` (phần CRM–Project), acceptance
KD-ACCESS-001 (gap "CRM/cơ hội chưa mở").

Đọc source và caller:

- `custom_addons/tp_kd_workspace/models/workspace.py` (class `Opportunity`, `_INTERNAL`,
  `kd_bid_state`), `models/opportunity_access.py` (`OpportunityMoney`, `kd_accessible`, team
  KH-KD, `_kd_scoped`), `models/department_role.py`, `security/ir.access.csv`,
  `security/staff_scope.xml`, `views/workspace.xml` (opportunity list/form/search/action),
  `views/opportunity_money.xml`, `static/src/table/*`, `tests/test_opportunity_access.py`.
- `custom_addons/tp_crm_project_bridge/` (`tp_project_id` và ràng buộc công ty/khách hàng).
- `custom_addons/tp_web_home/static/src/navigation/nav_catalog.js` (thẻ CRM, CHG-20261211-008).
- Odoo gốc chỉ để đọc: `addons/crm/views/*.xml`, `addons/crm/data/crm_stage_data.xml`,
  `addons/crm/static/src/views/crm_kanban/`, `crm_list/`, `crm_search_model.js`,
  `components/lead_generation_dropdown/`, `components/team_switcher/`.

Đã xác minh khi lập kế hoạch (kiểm lại trước khi code):

- Nút `Tạo tự động` = `LeadGenerationDropdown` (nút "Generate"), được nhúng bởi js_class
  `crm_kanban` và `crm_list`; nó còn mời **cài thêm module** (`crm_iap_mine`…). Dropdown
  `Tất cả đội nhóm` = team switcher của `crm_search_model.js`.
- DB DEV `tp_tanphat_review`: 0 `crm.lead`; 4 stage gốc; team id 4 `KH-KD — Cơ hội được giao`
  (phòng 18, 4 thành viên); team `Bán hàng` active 1 thành viên; `crm.iap.lead.enrich.setting=auto`;
  PLS bật. Chỉ `crm`, `sales_team`, `calendar`, `phone_validation` cài — không có `sale`/IAP.
- **Đếm lại trên Production bằng truy vấn chỉ đọc** (`crm_lead` theo type/active/tp_project_id,
  `crm_stage`, `crm_team`) trước khi đổi stage/menu. Nếu Production có dữ liệu cơ hội, dừng và báo
  trước khi đổi tên/xếp lại stage.

Kiểm `git status`, `scripts/ai_workflow.py` checkpoint đang mở, module/version trên DEV/Prod,
release-history và tiến trình `tp_env_ctl` đang chạy (tránh trùng version/CHG với phiên song song).
Working tree đang có **foreign diff** (`tp_kd_workspace/static/src/sidebar/sidebar.js`,
`tp_reporting/*`, `docs/prompts/README.md`…): không stage, không revert, không phát hành chúng.
Không tắt router `localhost:20128`, không đụng VPS admin.

## 3. Nơi đặt code

> **Cập nhật sau P1 (CHG-20261212-002):** action/menu/setup CRM nằm trong `tp_crm_project_bridge`, không
> trong `tp_kd_workspace` — `tp_hr_workspace/controllers/workspace_scope.py` chặn action có xmlid thuộc
> `tp_kd_workspace` với người không có workspace KH-KD. P2 giữ action/menu ở bridge.

- Code CRM đặt trong **`tp_kd_workspace`** (đã sở hữu phần mở rộng `crm.lead`, quyền đội/dự án,
  bảo vệ tiền): `models/crm_pipeline.py`, `views/crm_pipeline.xml`, `data/crm_cleanup.xml`,
  `static/src/crm/*` (nếu cần OWL/SCSS), test `tests/test_crm_pipeline.py`. Nâng version manifest.
- `tp_crm_project_bridge` giữ mỏng; chỉ sửa nếu ràng buộc liên kết dự án cần.
- Không tạo addon mới, không sửa `odoo/`/`addons/`, không cài/gỡ module Odoo.
- Native views/action; SCSS scope `.tp_crm_*`; tái dùng `table_tools`, `status_badge`, filter
  profiles, presenter validation có sẵn. Không frontend riêng.

## 4. P1 — Dọn gọn (làm ngay)

1. **Action/menu mới** dưới `crm.crm_menu_root`: `Cơ hội`, `Khách hàng`, `Hoạt động`,
   `Báo cáo` (Trưởng phòng KH-KD/lãnh đạo/admin), `Cấu hình` (Trưởng phòng KH-KD/admin) gồm
   Giai đoạn, Thẻ, Lý do thua, Đội & thành viên. Ở P1, `Báo cáo` có thể tạm trỏ pivot/graph của
   action mới; P3 hoàn thiện.
2. **Ẩn menu gốc** (bằng ghi `active`/`group_ids` trên bản ghi menu `crm.*` trong data XML của
   addon, có thể đảo ngược; ghi danh sách xmlid vào README/runbook để rollback): Lead, Nhập & đồng
   bộ, Dự báo, Quy trình của tôi gốc, Hoạt động của tôi gốc, báo cáo Quy trình/Lead/Hoạt động,
   Bộ phận (team pipeline), Khách hàng gốc, Kế hoạch định kỳ, Loại hoạt động, Kế hoạch hoạt động,
   Cài đặt (chỉ admin). Kiểm lại bằng cây menu thực tế vì tên có thể khác danh sách này.
3. **Kanban/list riêng không dùng js_class `crm_kanban`/`crm_list`** (hoặc patch scoped đúng
   action TPD) để bỏ `Tạo tự động` và team switcher. Không patch toàn cục làm hỏng CRM gốc nếu
   ai đó mở action gốc.
4. **Kiểu xem** action Cơ hội: kanban, list, activity. Bỏ calendar/pivot/graph/cohort ở màn làm
   việc.
5. **Cấu hình:** tắt enrichment (`crm.iap.lead.enrich.setting` → `manual` hoặc tương đương tắt),
   tắt PLS/xác suất tự động, đảm bảo không bật nhóm `crm.group_use_lead` và doanh thu định kỳ.
   Dùng `res.config.settings`/tham số hệ thống đúng cách Odoo 20, không SQL trực tiếp.
6. **Giai đoạn:** ghi trên các bản ghi stage hiện có (không xóa): Tiếp cận, Tìm hiểu nhu cầu,
   Gửi đề xuất, Chờ quyết định, Thắng (`is_won`). Chỉ làm nếu Production 0 cơ hội hoặc người dùng
   đồng ý ánh xạ.
7. **Trạng thái rỗng**: "Chưa có cơ hội nào. Bấm **Mới** để ghi nhận cơ hội đầu tiên."
   Mặc định bộ lọc: Đang mở.
8. Thẻ Trang chủ CRM vẫn trỏ `crm.crm_menu_root`; root mở action Cơ hội mới.
9. Không hiện CRM cho người không thuộc KH-KD/lãnh đạo/admin: kiểm `groups` của menu root và
   ACL hiện có; không cấp nhóm cho tài khoản thật.

**Đạt P1:** menu CRM đúng 5 mục theo vai trò; không còn Generate/team switcher/Lead/Dự báo;
enrichment/PLS tắt; nhân viên phòng khác không thấy thẻ/menu; KH-KD "Hồ sơ dự án và hồ sơ thầu"
không đổi hành vi. Ảnh trước/sau cùng tài khoản, 1440 và 390.

## 5. P2 — Lõi nghiệp vụ (sau cổng quyết định)

1. **Form** theo wireframe mục 4.2 của kế hoạch: Tên*, Khách hàng*, Người phụ trách*, người liên
   hệ/điện thoại/email, Hình thức (`kd_route`), Loại dịch vụ (nếu chốt), Tỉnh/thành (`state_id`),
   Giá trị dự kiến (qua cơ chế tiền hiện có, hiển thị `kd_money_display` cho người không có quyền),
   Khả năng thắng % (nhập tay), Hạn quyết định (`date_deadline`), Nguồn (`kd_source`), Thẻ;
   tab Phạm vi & ghi chú (`kd_scope`, `description`); tab Dự án khi đã có `tp_project_id`;
   chatter. Ẩn UTM, website, chức vụ, ngôn ngữ, doanh thu định kỳ, khối địa chỉ, lead tương tự.
2. **Kanban card**: tên, khách hàng, loại dịch vụ + hình thức, giá trị (theo quyền), ưu tiên,
   avatar phụ trách, hạn quyết định (đỏ khi quá hạn), hoạt động. Tổng giá trị đầu cột chỉ khi
   người xem có quyền tiền; **kiểm `OpportunityMoney.to_sql` không ném AccessError** với nhân viên
   đội và không lộ tổng của người ngoài phạm vi.
3. **Chuyển thành dự án** (method backend + wizard): chọn dự án TP có sẵn hợp lệ (bridge đã ràng
   buộc công ty/khách hàng) hoặc lập dự án qua đúng quy trình/quyền tạo dự án hiện có; ghi
   `tp_project_id`, chuyển stage `is_won`, ghi chatter, trong một transaction. Thiếu quyền → lỗi
   rõ, không tự cấp. Sau đó bản ghi hiện trong action `tp_kd_workspace.action_opportunities`.
4. **Đánh dấu thua** (wizard lý do gốc, lý do bắt buộc, lưu trữ) và **Mở lại**.
5. **Chặn vào Thắng ngoài nút 3**: kéo thả, write/RPC/import đặt stage `is_won` phải bị backend từ
   chối (dùng context nội bộ kiểu `_INTERNAL` đã có). Không xóa vật lý cơ hội đã có trao đổi đối
   với người không phải admin.
6. **List + bộ lọc** theo quy chuẩn DEC-044: Đang mở/Thắng/Thua, Của tôi, Quá hạn quyết định,
   Không có hoạt động kế tiếp, nhóm theo giai đoạn/loại dịch vụ/hình thức/nguồn/tỉnh/phụ trách,
   khoảng ngày; count/phân trang/export nhất quán; cập nhật `docs/ui/TP_TABLE_FILTER_INVENTORY.md`.
7. **Validation** theo FORM-VALIDATION-001 (khối lỗi trong form, không toast đỏ).
8. **Khách hàng**: danh sách đối tác có cơ hội, smart button số cơ hội/dự án/hợp đồng chỉ đếm bản
   ghi người xem đọc được. **Hoạt động**: `mail.activity` gốc, rút loại hoạt động còn Gọi điện,
   Gặp/làm việc, Gửi hồ sơ năng lực/đề xuất, Theo dõi kết quả (ẩn/lưu trữ loại khác, không xóa).
9. **Quyền** theo bảng mục 6 kế hoạch (hoặc câu trả lời người dùng): tái dùng
   `tp.kd.department.role`, team KH-KD, rule `kd_accessible`; mọi kiểm tra ở backend.

**Đạt P2:** luồng Tạo → chăm sóc → Chuyển thành dự án (hiện ở Hồ sơ dự án KH-KD, giữ chatter)
→ Thua có lý do → Mở lại chạy được bằng UI; kéo vào Thắng bị chặn; test quyền/tiền PASS; ảnh
desktop/mobile cho kanban, list, form, rỗng, lỗi validation.

## 6. Mặc định đề xuất (chỉ dùng khi người dùng chấp nhận)

1. Giai đoạn như P1 bước 6; Thua = lưu trữ + lý do.
2. Người dùng CRM: phòng KH-KD + lãnh đạo + admin.
3. Nhân viên thấy cơ hội của cả đội KH-KD (đúng rule hiện có).
4. Có Loại dịch vụ: model danh mục nhỏ cấu hình được, many2many trên `crm.lead`, dữ liệu khởi tạo
   Khảo sát, Thiết kế, Thẩm tra, Giám sát, Tư vấn QLDA.
5. Thắng bắt buộc gắn/lập dự án ngay.
6. Không lưu trữ team `Bán hàng`, chỉ ẩn khỏi lựa chọn; người dùng tự quyết sau.

## 7. P3 — Báo cáo

Graph/pivot trên `crm.lead` có kiểm quyền tiền: Phễu theo giai đoạn (số + giá trị), Thắng/thua
theo tháng–quý và tỷ lệ thắng, theo loại dịch vụ/nguồn/tỉnh/người phụ trách, lý do thua. KPI Trang
chủ "Cơ hội đang mở" / "Giá trị phễu" chỉ cho người có quyền (tái dùng cơ chế KPI của
`tp_web_home`). **Đạt:** số khớp truy vấn kiểm độc lập; người không quyền tiền không thấy giá trị.

## 8. Kiểm thử bắt buộc

- Odoo tests (`tests/test_crm_pipeline.py` + mở rộng `test_opportunity_access.py`): nhân viên đội /
  không thuộc đội / phòng khác / trưởng phòng / admin; đọc, tạo, sửa, aggregate tiền (kanban
  read_group), chuyển dự án hợp lệ/không hợp lệ/thiếu quyền, chặn `is_won` qua write/RPC, thua có
  và không có lý do, mở lại. Chạy trên DB test/clone theo runbook, **không chạy suite tạo fixture
  trên Production**.
- XML/asset: upgrade module trên DEV sạch log; `node --check` cho JS; `git diff --check`.
- Browser (Playwright, session riêng, evidence trong `.local/crm-001/`): trước/sau cùng tài khoản,
  1440 và 390, bàn phím/focus; chờ phần tử Odoo đã load, không dựa `networkidle`. Sau khi sửa JS
  nhớ restart/warm bundle và xác nhận marker bundle (memory: asset cache).
- Kiểm DEV ở `127.0.0.1:8079` qua ssh, đọc header `X-TP-Env` (tpone có thể đang trỏ Production).

## 9. Phát hành và bàn giao

- `ai_workflow.py start` trước lần sửa đầu; mỗi giai đoạn: cập nhật `docs/PROJECT_STATUS.md`,
  `docs/CHANGELOG.md` (CHG mới, không trùng phiên song song), trạng thái trong
  `docs/ui/CRM_001_PLAN.md`; `ai_workflow.py finish/check`.
- Commit chỉ các file của task (không `git add .`), push `dev`, `tp_env_ctl.ps1 deploy-dev`, kiểm
  DEV; rồi gói main/tag `rel-YYYYMMDD-NNN`, `release-prod` có backup, chỉ nâng `tp_kd_workspace`
  (và `tp_web_home`/bridge nếu thực sự đổi); warm assets, kiểm public health/bundle/log; ghi biên
  nhận với `USER-STANDING-20261208-TPD-AUTO`. Ghi trạng thái VPS trước/sau bằng kiểm chỉ đọc.
- Rollback: tag/image trước + danh sách menu/cấu hình đã ẩn/tắt trong runbook
  `ops/runbooks/CRM_001_DEPLOY_AND_ROLLBACK.md`.
- Báo cuối: đã làm gì, file chính, test đã/chưa chạy, ảnh evidence, việc còn mở. Phân biệt rõ
  kiểm kỹ thuật với nghiệm thu nghiệp vụ của người dùng.

## 10. Không làm

- Không cài `sale`, IAP, marketing, SMS; không gửi mail/cron mới.
- Không xóa stage/team/lý do/thẻ/cơ hội; không SQL ghi trực tiếp.
- Không cấp nhóm/quyền cho tài khoản thật, không seed dữ liệu giả trên Production.
- Không đổi hành vi "Hồ sơ dự án và hồ sơ thầu" KH-KD ngoài việc nhận cơ hội đã thắng.
- Không phát hành foreign diff hay code dở.
