# CRM-002 — Làm lại CRM thành "Khách hàng & Đối tác": khách hàng, đối tác, nhà thầu phụ

Ngày 12/12/2026. Trạng thái **PROMPT_READY — chưa triển khai**. Thay thế hướng "phễu cơ hội"
của [CRM-001](CLAUDE_CRM_001_PIPELINE.md) / [CRM_001_PLAN.md](../ui/CRM_001_PLAN.md).

## 1. Yêu cầu người dùng (nguyên văn ý chính, 12/12/2026)

Xem ảnh màn `CRM — Cơ hội kinh doanh` (kanban rỗng, menu Cơ hội/Khách hàng/Hoạt động/Báo cáo/
Cấu hình trên thanh ngang) sau `rel-20261212-003`, người dùng nói:

1. "Đồng bộ giao diện màu sắc như các module khác, thanh sidebar giống như Nhân sự hành chính
   hay các module khác — như này khác gì mặc định đâu."
2. "CRM tôi muốn là **quản lý khách hàng, đối tác, nhà thầu phụ**, chứ không phải cơ hội kinh
   doanh. Sửa lại toàn bộ."

Hiểu đúng: app CRM trở thành **danh bạ và hồ sơ quan hệ đối tác** của TPD (ai là khách hàng/chủ
đầu tư, ai là tổng thầu/liên danh, ai là nhà thầu phụ, nhà cung cấp; liên hệ, năng lực, lịch sử
hợp tác, đánh giá). **Không** còn phễu cơ hội, giai đoạn, thắng/thua trong app này. Dự án tiềm
năng trước hợp đồng đã có ở KH-KD (`/app/khkd/du-an-tiem-nang`, cùng `crm.lead`) nên không nhân
đôi ở CRM.

Kết quả phải nhìn khác hẳn màn hiện tại: có sidebar trái cùng kiểu Nhân sự/KH-KD/Kho thiết bị,
cùng bảng màu, bảng dữ liệu dùng chuẩn bảng TP. Đổi nhãn rồi báo xong là **không đạt**.

## 2. Hiện trạng cần biết (đã kiểm 12/12/2026)

- Production `rel-20261212-003 / 6781d632`: `crm_lead` **0** bản ghi; `res_partner` công ty
  đang dùng **0**; 58 partner cá nhân (chủ yếu gắn user/nhân viên); 0 `res_partner_category`;
  chưa có `tp_contract` hay `tp_project_participation`. Không phải chuyển dữ liệu; vẫn backup.
- CRM-001 đã phát hành (`tp_crm_project_bridge 20.0.1.3.0`, `tp_kd_workspace 20.0.1.12.1`,
  `tp_web_home 20.0.3.4.6`):
  - P1: dọn app gốc, đổi nhãn menu trong `models/crm_pipeline.py`, `views/crm_pipeline.xml`.
  - P2: `tp.crm.service.type`, `tp_win_rate`, ràng buộc Thắng phải gắn dự án, wizard
    `tp.crm.convert.project`, `views/crm_pipeline_p2.xml`; ở KD có
    `models/crm_pipeline_access.py`, `views/crm_pipeline_views.xml`, test
    `test_crm_pipeline_scope.py`.
  - P3: `views/crm_reports.xml` (Phễu, Thắng/thua, Lý do thua), thẻ Trang chủ "Cơ hội đang
    mở" (`_tp_home_kpi_crm` trong `tp_web_home/models/home_dashboard.py`).
  - Ô CRM trên Trang chủ trỏ `crm.menu_crm_opportunities` (CHG-20261211-011).
- Nguồn đối tác đã có trong hệ thống, dùng lại, **không** tạo bảng song song:
  - `res.partner`;
  - `tp.contract.partner_id` + `contract_type` (owner / general_contractor / subcontractor);
  - `tp.project.participation` (role: investor, inviter, counterparty, consortium_lead,
    consortium_member, coordinator, subcontractor);
  - phân bổ khoán KD `allocation_kind = subcontract` + `partner_id`
    (`tp_kd_workspace/models/allocation.py`).
- Bảng màu sidebar chung: `#17324d` / `#22476a` (`tp_hr_workspace/static/src/sidebar/sidebar.scss`,
  `tp_kd_workspace/static/src/sidebar/sidebar.scss`). Mẫu shell mới nhất, gọn nhất:
  `tp_equipment/static/src/sidebar/*` + `prefs.js` (gắn `WebClient.components`, nhận app qua
  `menu.getCurrentApp().xmlid`, rail thu gọn, drawer mobile, tìm kiếm, footer tùy chọn, menu
  tài khoản `TpUserAccountMenu`).

## 3. Đọc trước khi code

`AGENTS.md` và thứ tự đọc bắt buộc; `docs/PROJECT_STATUS.md`; mục mới nhất `docs/CHANGELOG.md`;
`docs/AI_CHANGE_WORKFLOW.md`; `.agents/skills/tanphat-odoo-delivery/SKILL.md`;
`docs/ui/TP_TABLE_FILTER_STANDARD.md`; `docs/ui/TP_FORM_VALIDATION_STANDARD.md`;
`docs/ui/TP_URL_NAMING_STANDARD.md`, `docs/ui/TP_URL_ROUTE_INVENTORY.md`;
`docs/ui/UI_BACK_001_STANDARD.md`; `docs/ui/NAV_GROUPS_001_DESIGN.md`; `docs/ui/KD_UI_007_DESIGN.md`.
Source: sidebar/prefs/table của `tp_equipment` và `tp_kd_workspace`; `tp_contract/models/tp_contract.py`;
`tp_kd_workspace/models/project_restructure.py` (`tp.project.participation`), `models/allocation.py`;
toàn bộ `tp_crm_project_bridge`; `tp_web_home` (ô app CRM, `_tp_home_kpi_crm`).

## 4. Quyết định cần chốt với người dùng (hỏi một lần, trước P1)

Hỏi bằng AskUserQuestion, mỗi câu có lựa chọn (Recommended) đầu tiên. Chưa có câu trả lời thì
không code phần phụ thuộc.

| # | Câu hỏi | Đề xuất (Recommended) |
|---|---|---|
| Q1 | Ai được dùng app Khách hàng & Đối tác? | Mọi nhân viên nội bộ **xem** danh bạ cơ bản; KH-KD + lãnh đạo + quản trị **tạo/sửa**; đánh giá nhà thầu phụ và danh sách đen chỉ lãnh đạo/quản trị sửa |
| Q2 | Một đối tác có thể giữ nhiều vai trò (vừa khách hàng vừa nhà thầu phụ)? | Có — nhiều vai trò trên cùng một hồ sơ |
| Q3 | Danh mục vai trò mặc định | Khách hàng / Chủ đầu tư; Tổng thầu; Đối tác liên danh; Nhà thầu phụ; Nhà cung cấp; Đơn vị tư vấn |
| Q4 | Phễu cơ hội CRM-001 (P2/P3) xử lý thế nào? | Gỡ khỏi app CRM: ẩn menu Cơ hội/Hoạt động/Báo cáo phễu, bỏ thẻ Trang chủ "Cơ hội đang mở". Giữ model/field ở DB, không xóa cột (0 dữ liệu, rollback dễ). Dự án tiềm năng tiếp tục ở KH-KD |
| Q5 | Thẻ Trang chủ cho lãnh đạo | Thay bằng thẻ **Đối tác**: số đối tác đang hợp tác + nhãn "N hồ sơ năng lực sắp hết hạn" |

## 5. Thiết kế đích

### 5.1 Tên, điều hướng, URL

- App: **Khách hàng & Đối tác** (giữ `crm.crm_menu_root` để ô Trang chủ/quyền không gãy; đổi
  nhãn, icon). Ô Trang chủ trỏ menu Tổng quan mới.
- URL theo chuẩn: `/app/doi-tac` (tổng quan), `/app/doi-tac/danh-ba`, `/app/doi-tac/khach-hang`,
  `/app/doi-tac/thau-phu`, `/app/doi-tac/<id>`. Bỏ `/app/crm-co-hoi` khỏi điều hướng; giữ
  redirect cũ nếu chuẩn URL yêu cầu. Cập nhật `TP_URL_ROUTE_INVENTORY.md`.
- Sidebar trái (không còn menu ngang kiểu Odoo gốc), nhóm và icon Material như module khác:
  - **Tổng quan**
  - **Danh bạ**: Tất cả đối tác · Khách hàng / Chủ đầu tư · Tổng thầu & Liên danh ·
    Nhà thầu phụ · Nhà cung cấp & Tư vấn · Người liên hệ
  - **Theo dõi**: Việc cần làm (activity trên đối tác) · Hồ sơ năng lực sắp hết hạn ·
    Đánh giá nhà thầu phụ
  - **Báo cáo** (lãnh đạo)
  - **Cấu hình** (quản trị): Vai trò đối tác · Lĩnh vực chuyên môn · Thẻ
  Mục không có quyền thì ẩn, không để khoảng trống.

### 5.2 Giao diện — đồng bộ với các module khác

- Shell + sidebar: sao theo mẫu `tp_equipment` (cùng cấu trúc `prefs.js`, `sidebar.js/xml/scss`,
  body class riêng `o_tp_partner_*`), **dùng đúng token màu `#17324d`/`#22476a`**, cùng độ rộng
  264px / rail 68px, cùng tìm kiếm không dấu, rail, drawer mobile, footer mật độ/chuyển động, menu
  tài khoản. Không tự chế bảng màu mới. Nếu thấy chỗ nên dùng chung với module khác, ghi vào
  CHANGELOG làm việc sau; không refactor sidebar của module khác trong việc này.
- Danh sách: bảng chuẩn TP (bộ lọc gọn, cột chọn được, lưu tùy chọn, phân trang) như bảng thiết bị
  / dự án KD. Cột mặc định: Mã · Tên đối tác · Vai trò (chip màu) · Lĩnh vực · Tỉnh/thành ·
  Người liên hệ chính · Điện thoại · Trạng thái hợp tác · Người phụ trách.
  Thẻ tóm tắt đầu trang (số theo vai trò) bấm được để lọc.
- Hồ sơ đối tác (form): header gồm tên, mã, chip vai trò, trạng thái, nút gọi/email. Các tab:
  - **Thông tin**: pháp nhân, MST, địa chỉ, ngân hàng nếu có quyền.
  - **Người liên hệ** (child contacts).
  - **Dự án tham gia**: `tp.project.participation` + vai trò.
  - **Hợp đồng**: `tp.contract` theo loại, giá trị chỉ khi có quyền tài chính.
  - **Khoán / thầu phụ**: phân bổ `subcontract`.
  - **Năng lực & tài liệu**: giấy phép, chứng chỉ năng lực, hồ sơ năng lực, có ngày hết hạn.
  - **Đánh giá** (nhà thầu phụ).
  Chatter + activity ở cạnh phải. Validation theo `TP_FORM_VALIDATION_STANDARD`.
- Tổng quan: số đối tác theo vai trò, đối tác mới trong tháng, hồ sơ năng lực sắp hết hạn
  (30 ngày), nhà thầu phụ đánh giá thấp, việc cần làm quá hạn. Dùng cùng kiểu thẻ/biểu đồ của
  KD Overview.

### 5.3 Dữ liệu

Mở rộng `res.partner`, không tạo model đối tác song song:

- `tp_partner_role_ids` (M2M → `tp.partner.role`, danh mục cấu hình được, có màu chip).
- `tp_partner_code`: sequence `DT-0001`, chỉ công ty/đối tác chính.
- `tp_specialty_ids`: lĩnh vực chuyên môn. Đổi tên/chuyển `tp.crm.service.type` thành danh mục
  lĩnh vực nếu hợp lý, nếu không thì tạo `tp.partner.specialty` với cùng 5 mục.
- `tp_cooperation_state`: Tiềm năng / Đang hợp tác / Tạm ngưng / Ngừng hợp tác (danh sách đen).
  Chuyển sang danh sách đen phải ghi lý do, tracking.
- `tp_owner_user_id`: người phụ trách nội bộ.
- `tp_region_state_ids`: khu vực hoạt động.
- `tp.partner.document`: loại, số, ngày cấp, ngày hết hạn, file đính kèm; cron nhắc trước
  30 ngày bằng activity cho người phụ trách.
- `tp.partner.evaluation`: đối tác, dự án (tùy chọn), điểm 1–5 theo tiêu chí (chất lượng, tiến
  độ, an toàn, hợp tác), nhận xét, người đánh giá, ngày. Điểm trung bình lưu trên partner.
- Số liệu "đã hợp tác" (số dự án, số hợp đồng, tổng giá trị hợp đồng có quyền) là compute từ
  nguồn thật ở mục 2, không nhập tay.

Danh bạ **chỉ** lấy đối tác bên ngoài: loại partner gắn user nội bộ/nhân viên/công ty của hệ
thống (domain trên `user_ids`, `employee_ids`, `company_id` của `res.company.partner_id`).
58 partner cá nhân hiện có không được hiện thành "khách hàng".

### 5.4 Quyền

- Theo câu trả lời Q1. Ghi rõ ma trận nhóm → đọc/tạo/sửa/xóa/đánh giá/danh sách đen trong
  `docs/security/CRM_002_SCHEMA_AND_ACCESS.md`.
- Tài chính (giá trị hợp đồng, ngân hàng) đi theo quyền tài chính hiện có; không mở thêm.
- Không gán quyền cho tài khoản thật. Chỉ cấu hình nhóm/menu bằng code.
- Không cho xóa cứng đối tác đã có hợp đồng/dự án; dùng lưu trữ (archive).

### 5.5 Gỡ phễu cơ hội (theo Q4)

- Ẩn/đổi menu `crm.menu_crm_opportunities`, `crm.crm_lead_menu_my_activities`, báo cáo phễu,
  Thắng/thua, Lý do thua, cấu hình Giai đoạn/Lý do thua/Loại dịch vụ khỏi app.
- Bỏ thẻ "Cơ hội đang mở" ở Trang chủ (thay theo Q5).
- Giữ model/field/cột DB, ràng buộc và test cũ nếu không cản. Test nào kiểm menu cơ hội thì sửa
  theo thiết kế mới, ghi lý do. Không đụng màn "Dự án tiềm năng"/"Hồ sơ thầu" của KH-KD.

## 6. Nơi đặt code

- Module mới `tp_partner` ("TPD Holding — Khách hàng & Đối tác"): model, view, sidebar, tổng
  quan, quyền, data, test. Depends tối thiểu: `contacts`, `crm`, `tp_web_home`, `tp_contract`,
  `tp_crm_project_bridge`. Tab dự án/khoán phụ thuộc `tp_kd_workspace`: hoặc thêm depends nếu
  không tạo vòng, hoặc đặt phần đó trong `tp_kd_workspace` (extension view). Chọn một, ghi lý do.
- Ẩn menu cơ hội: sửa tại nơi đang định nghĩa (`tp_crm_project_bridge`, `tp_kd_workspace`).
  Thẻ Trang chủ sửa ở `tp_web_home`.
- Tăng version mọi module chạm tới. Kiểm `release-history` trước khi phát hành để tránh trùng
  version/CHG với agent khác.

## 7. Giai đoạn

- **P1 — Khung và danh bạ.** Shell + sidebar đồng màu; vai trò + mã + trạng thái + người phụ
  trách; danh sách bảng chuẩn TP + form hồ sơ (Thông tin, Người liên hệ, Dự án, Hợp đồng); gỡ menu
  cơ hội; đổi tên app/ô Trang chủ/URL.
- **P2 — Nhà thầu phụ và hồ sơ năng lực.** Lĩnh vực, khu vực, tài liệu có hạn + cron nhắc, đánh
  giá, danh sách đen có lý do, tab Khoán/thầu phụ, mục "Theo dõi".
- **P3 — Tổng quan, báo cáo, Trang chủ.** Trang tổng quan, báo cáo (theo vai trò, lĩnh vực, khu
  vực, điểm đánh giá), thẻ Trang chủ theo Q5.

Mỗi giai đoạn: test → commit/push `dev` → `deploy-dev` → `release-prod` có backup theo
`USER-STANDING-20261208-TPD-AUTO` → biên nhận. Có đổi JS/CSS thì warm `web.assets_web` sau
phát hành và grep marker trong bundle.

## 8. Kiểm thử bắt buộc

- Backend:
  - vai trò nhiều-nhiều;
  - domain danh bạ loại user/nhân viên;
  - mã sequence;
  - danh sách đen bắt lý do;
  - đánh giá → điểm trung bình;
  - cron nhắc hết hạn;
  - compute số dự án/hợp đồng đúng nguồn;
  - ma trận quyền Q1 (xem / tạo / sửa / đánh giá / tài chính);
  - không xóa cứng đối tác đang được dùng;
  - menu cơ hội không còn trong app;
  - thẻ Trang chủ đúng người.
- Chạy lại test `tp_crm_project_bridge`, `tp_kd_workspace`, `tp_web_home`, `tp_contract`.
- Trình duyệt (local, tài khoản QA, không dùng tài khoản thật), 1440×900 và 390×844:
  - sidebar cùng màu/kích thước với Nhân sự và KH-KD (chụp cạnh nhau);
  - rail, drawer, tìm kiếm, F5/Back/Forward, deep link `/app/doi-tac/<id>`;
  - tạo khách hàng và nhà thầu phụ, thêm liên hệ, thêm tài liệu, đánh giá;
  - không tràn ngang đến 320px; console không lỗi.
  Khởi động lại server sau khi sửa JS và xác nhận marker trong bundle trước khi QA.

## 9. Không làm

- Không phễu, giai đoạn, xác suất, doanh thu kỳ vọng, thắng/thua trong app này.
- Không tạo model đối tác song song với `res.partner`; không nhập lại dữ liệu đã có ở hợp đồng/dự án.
- Không đổi sidebar/màu của module khác; không đụng VPS `admin`, 9router (`localhost:20128`),
  Docker Desktop/WSL; không copy dữ liệu DEV lên Production; không `git add .`, không đưa secret/dump vào Git.
- Không xóa cột/model CRM-001 trong việc này (để rollback dễ); dọn hẳn là việc riêng khi người dùng đồng ý.

## 10. Bàn giao

- Cập nhật `docs/ui/CRM_002_DESIGN.md` (wireframe sidebar + danh sách + hồ sơ),
  `docs/security/CRM_002_SCHEMA_AND_ACCESS.md`, `ops/runbooks/CRM_002_DEPLOY_AND_ROLLBACK.md`
  (rollback app về `rel-20261212-003`; có schema mới thì restore data từ backup trước nâng cấp).
- Ghi `CRM_001_PLAN.md`: phễu cơ hội đã được thay bằng CRM-002.
- PROJECT_STATUS/CHANGELOG qua `scripts/ai_workflow.py`.
- Báo cáo tiếng Việt: đã làm gì, ảnh trước/sau, cái gì chưa kiểm trên Production.
