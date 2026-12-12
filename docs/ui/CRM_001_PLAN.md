# CRM-001 — Kế hoạch chức năng và giao diện CRM (gọn theo nghiệp vụ TPD)

> **Thay thế 12/12/2026:** người dùng bỏ hướng phễu cơ hội; CRM làm lại thành Khách hàng & Đối tác theo [CRM-002](../prompts/CLAUDE_CRM_002_PARTNER_DIRECTORY.md); thiết kế: [CRM_002_DESIGN.md](CRM_002_DESIGN.md). Menu phễu đã được lưu trữ (model và dữ liệu giữ nguyên).

Ngày 12/12/2026. Trạng thái **P1 `rel-20261212-001`, P2+P3 `rel-20261212-002` DEPLOYED_PRODUCTION — CHG-20261212-001/002 (`tp_crm_project_bridge 20.0.1.1.0`); P2+P3_IMPLEMENTED — CHG-20261212-005 (`tp_crm_project_bridge 20.0.1.3.0`, `tp_kd_workspace 20.0.1.12.1`) theo các câu 2–5 đã chốt ở mục 9; KPI Trang chủ của P3 chờ người dùng đồng ý đổi bố cục Trang chủ**.
Runbook: [CRM_001_DEPLOY_AND_ROLLBACK.md](../../ops/runbooks/CRM_001_DEPLOY_AND_ROLLBACK.md).
Yêu cầu: "lên kế hoạch viết chức năng và giao diện cho CRM, bỏ những thứ không cần thiết".
Ảnh người dùng gửi: màn `CRM — Cơ hội kinh doanh` (kanban rỗng, menu Bán hàng/Báo cáo/Cấu hình,
nút `Tạo tự động`, dropdown `Tất cả đội nhóm`, 6 kiểu xem).
Tài liệu này chỉ là kế hoạch: chưa sửa code, DB hay runtime.
Prompt thực thi: [CLAUDE_CRM_001_PIPELINE.md](../prompts/CLAUDE_CRM_001_PIPELINE.md).

## 1. Hiện trạng đã kiểm chứng

Nguồn: source `custom_addons/` và truy vấn **chỉ đọc** DB DEV `tp_tanphat_review` ngày 12/12/2026.

- CRM đang là **app CRM gốc của Odoo** (`crm`, `sales_team`, `calendar`, `phone_validation`), chưa
  có giao diện TPD riêng. Thẻ CRM ở Trang chủ vừa thêm ở CHG-20261211-008 trỏ `crm.crm_menu_root`.
- Cùng model `crm.lead` đã được KH-KD dùng làm **"Hồ sơ dự án và hồ sơ thầu"**
  (`tp_kd_workspace.action_opportunities`), có trường `kd_route`, `kd_source`, `kd_scope`,
  `kd_deadline`, `kd_bid_state`, liên kết dự án `tp_project_id` (`tp_crm_project_bridge`), quyền theo
  dự án/đội (`opportunity_access.py`: chặn đọc/aggregate tiền, rule `kd_accessible`, chặn
  `crm.activity.report` với nhân viên phạm vi).
- Quy tắc truy cập đã hỗ trợ cơ hội **chưa có dự án** cho thành viên đội `KH-KD — Cơ hội được giao`
  (team id 4, gắn phòng 18, 4 thành viên).
- Dữ liệu: **0 cơ hội** (DEV là bản sao Production; cần đếm lại Production khi triển khai).
  4 giai đoạn mặc định (Mới / Đủ điều kiện / Đề xuất / Đạt), 3 lý do thua, 4 thẻ, team `Bán hàng`
  mặc định còn active (1 thành viên).
- Cài đặt đáng lưu ý: `crm.iap.lead.enrich.setting = auto` (làm giàu lead qua dịch vụ ngoài của
  Odoo), dự đoán xác suất tự động (PLS) đang bật.
- Menu gốc hiện có 26 mục: Lead, Nhập & đồng bộ, Dự báo, Quy trình/Lead/Hoạt động (báo cáo),
  Bộ phận, Bộ phận sales, Thành viên, Kế hoạch định kỳ, Giai đoạn, Thẻ, Lý do mất, Loại hoạt động,
  Kế hoạch hoạt động, Cài đặt…
- KD-ACCESS-001 từng ghi "CRM/cơ hội chưa mở vì owner/prepare-submit/tiền gap" — kế hoạch này
  phải đóng các khoảng đó cho phần trước dự án, không mở thêm quyền ngầm.

## 2. Định vị CRM trong TANPHAT ONE

```text
  CRM (trước dự án)                                   KH-KD (sau khi có dự án)
  ┌──────────────────────────────────────────┐       ┌───────────────────────────────┐
  │ Tiếp cận → Tìm hiểu nhu cầu → Gửi đề xuất │ Thắng │ Hồ sơ dự án / hồ sơ thầu      │
  │ → Chờ quyết định                          │──────▶│ WBS, phân bổ, sản lượng,      │
  │                     └─ Thua (lý do)       │       │ nghiệm thu, thanh toán        │
  └──────────────────────────────────────────┘       └───────────────────────────────┘
           cùng một bản ghi crm.lead — không nhân đôi dữ liệu, không model mới
```

- CRM = **phễu khách hàng/cơ hội trước khi có dự án** (`tp_project_id` trống).
- Khi thắng: gắn/lập dự án TP Projects → bản ghi xuất hiện ở "Hồ sơ dự án và hồ sơ thầu" của KH-KD
  với toàn bộ lịch sử trao đổi. KH-KD không phải nhập lại.
- Không làm bán hàng/báo giá/đơn hàng (`sale`), không marketing email/SMS, không chấm điểm lead.

## 3. Những thứ bỏ đi

Nguyên tắc: **ẩn bằng dữ liệu/view trong addon TPD, không gỡ module Odoo, không xóa dữ liệu**;
mọi mục ẩn có thể bật lại.

| Thành phần | Xử lý | Lý do |
|---|---|---|
| Menu `Lead` + bước Lead→Cơ hội | Ẩn; chỉ dùng loại Cơ hội | TPD không có lượng lead lớn cần sàng lọc riêng |
| Nút `Tạo tự động` (sinh/làm giàu lead) | Bỏ khỏi thanh công cụ; xác minh đúng nguồn nút khi làm | Phụ thuộc dịch vụ ngoài/IAP, không dùng |
| Cài đặt làm giàu lead `auto` | Tắt | Tránh gửi dữ liệu khách hàng ra dịch vụ ngoài |
| Dự đoán xác suất tự động (PLS) | Tắt, xác suất nhập tay | Không đủ dữ liệu, số tự sinh gây hiểu nhầm |
| `Nhập & đồng bộ`, `Dự báo`, `Kế hoạch định kỳ`/doanh thu định kỳ | Ẩn | Không dùng |
| Báo cáo `Lead`, `Hoạt động`, bảng `Bộ phận` (team pipeline) | Ẩn; thay bằng mục Báo cáo mới (mục 6) | Trùng/không đúng nghiệp vụ; activity report đã bị chặn với nhân viên |
| Dropdown `Tất cả đội nhóm` | Bỏ khi chỉ có một đội KH-KD | Thêm một lựa chọn vô nghĩa |
| Kiểu xem Lịch, Pivot, Biểu đồ trong màn làm việc | Bỏ; giữ Kanban + Danh sách + Hoạt động | Pivot/biểu đồ chuyển sang Báo cáo |
| Trường form: UTM (chiến dịch/phương tiện/nguồn), website, chức vụ, ngôn ngữ, doanh thu định kỳ, khối địa chỉ đầy đủ, "lead tương tự" | Ẩn | Không dùng trong nghiệp vụ tư vấn cầu đường |
| Team `Bán hàng` mặc định | Không xóa; đề xuất lưu trữ sau khi chuyển thành viên (xác nhận ở mục 9) | Tránh hai đội song song |
| `Cấu hình` | Giữ, chỉ hiện cho Trưởng phòng KH-KD/Admin, rút còn: Giai đoạn, Thẻ, Lý do thua, Đội & thành viên | Bớt menu kỹ thuật |

## 4. Menu và màn hình mới

```text
CRM — Cơ hội kinh doanh
  Cơ hội          (màn chính, mặc định: Đang mở + của tôi/đội tôi)
  Khách hàng      (chủ đầu tư / ban QLDA / nhà thầu đã có cơ hội)
  Hoạt động       (việc chăm sóc đến hạn/quá hạn của tôi)
  Báo cáo         (Trưởng phòng / Lãnh đạo)
  Cấu hình        (Trưởng phòng / Admin)
```

### 4.1 Kanban "Cơ hội"

```text
[Mới] [Tìm kiếm… (Đang mở) (Của tôi)]                         [Kanban][Danh sách][Hoạt động]
┌ Tiếp cận  12 · 3,2 tỷ ┐┌ Tìm hiểu nhu cầu ┐┌ Gửi đề xuất ┐┌ Chờ quyết định ┐┌ Thắng ┐
│ ┌───────────────────┐ ││                  ││             ││                ││       │
│ │ Cầu Rạch Miễu 3    │ ││                  ││             ││                ││       │
│ │ Ban QLDA Bến Tre   │ ││                  ││             ││                ││       │
│ │ Thiết kế · Đấu thầu│ ││                  ││             ││                ││       │
│ │ 1,2 tỷ   ★★☆  (Ava)│ ││                  ││             ││                ││       │
│ │ ⏰ Hạn 20/12 (đỏ nếu quá hạn)│            ││             ││                ││       │
│ └───────────────────┘ ││                  ││             ││                ││       │
```

- Thẻ: tên, khách hàng, loại dịch vụ + hình thức, giá trị (dùng `kd_money_display`, người không có
  quyền tiền thấy "Không có quyền xem tiền"), mức ưu tiên, người phụ trách, hạn quyết định, biểu
  tượng hoạt động.
- Tiêu đề cột: số cơ hội + tổng giá trị (chỉ khi người xem có quyền tiền; kiểm `OpportunityMoney`
  không ném lỗi aggregate).
- Kéo thả giữa các giai đoạn mở; **không kéo vào Thắng** — phải qua nút "Chuyển thành dự án".
- Trạng thái rỗng thay chữ gốc: "Chưa có cơ hội nào. Bấm **Mới** để ghi nhận cơ hội đầu tiên."

### 4.2 Form cơ hội

```text
[Chuyển thành dự án] [Đánh dấu thua]        Tiếp cận > Tìm hiểu > Gửi đề xuất > Chờ quyết định > Thắng
Tên cơ hội *                                         ★★☆
Khách hàng *  [Ban QLDA ...]       Người phụ trách *  [ ... ]
Người liên hệ / Điện thoại / Email Hạn quyết định    [ ../../.. ]
Hình thức     (Đấu thầu | Giao trực tiếp)  Giá trị dự kiến   [ ... ] VND
Loại dịch vụ  [Khảo sát, Thiết kế…]        Khả năng thắng %  [ .. ]
Tỉnh/Thành    [ ... ]                      Nguồn thông tin   [ ... ]
Thẻ           [ ... ]
─ Tab "Phạm vi & ghi chú": Phạm vi/gói thầu, Ghi chú
─ Tab "Dự án" (chỉ khi đã thắng): Dự án thực hiện → mở hồ sơ dự án KH-KD
Chatter: trao đổi, hoạt động (gọi, gặp, gửi hồ sơ năng lực), tệp đính kèm
```

- Báo thiếu thông tin theo [quy chuẩn validation](TP_FORM_VALIDATION_STANDARD.md), không toast đỏ.
- Hủy/xóa: không xóa vật lý cơ hội đã có trao đổi; dùng "Đánh dấu thua" (lưu trữ + lý do) hoặc
  "Mở lại".

### 4.3 Danh sách, Khách hàng, Hoạt động

- Danh sách: Tên, Khách hàng, Giai đoạn, Loại dịch vụ, Giá trị, Hạn quyết định, Phụ trách, Hoạt
  động kế tiếp. Bộ lọc theo [quy chuẩn bộ lọc](TP_TABLE_FILTER_STANDARD.md): Đang mở / Thắng / Thua,
  Của tôi, Quá hạn, Không có hoạt động, theo giai đoạn/loại dịch vụ/hình thức/nguồn/tỉnh/phụ trách,
  khoảng ngày; cập nhật [inventory](TP_TABLE_FILTER_INVENTORY.md).
- Khách hàng: danh sách đối tác đã có cơ hội, smart button số cơ hội/dự án/hợp đồng (chỉ đếm
  bản ghi người xem có quyền).
- Hoạt động: dùng `mail.activity` gốc; loại hoạt động rút còn Gọi điện, Gặp/làm việc, Gửi hồ sơ
  năng lực/đề xuất, Theo dõi kết quả.

## 5. Chức năng (backend)

| # | Chức năng | Ghi chú thiết kế |
|---|---|---|
| F1 | Giai đoạn TPD | Đổi tên/thêm trên bản ghi `crm.stage` hiện có: Tiếp cận, Tìm hiểu nhu cầu, Gửi đề xuất, Chờ quyết định, Thắng (`is_won`). 0 cơ hội nên an toàn; vẫn kiểm Production trước khi áp |
| F2 | Trường bổ sung | Tái dùng `kd_route`, `kd_source`, `kd_scope`, `date_deadline`, `state_id`, `priority`, `probability` (nhập tay). Thêm duy nhất **Loại dịch vụ** (danh mục cấu hình được, nhiều lựa chọn) nếu được chốt |
| F3 | Chuyển thành dự án | Nút backend: chọn dự án TP có sẵn (cùng công ty + khách hàng — ràng buộc bridge đã có) hoặc lập dự án mới **qua đúng quy trình/quyền tạo dự án hiện có**; ghi `tp_project_id`, chuyển giai đoạn Thắng, ghi chatter. Thiếu quyền tạo dự án → báo rõ, không tự cấp |
| F4 | Đánh dấu thua / Mở lại | Wizard lý do thua gốc của Odoo (bắt buộc lý do), lưu trữ; Mở lại về giai đoạn trước |
| F5 | Chặn ghi state trực tiếp | Không ghi giai đoạn Thắng bằng kéo thả/RPC; chỉ qua F3 (theo AGENTS mục 5) |
| F6 | Nhắc việc | Cơ hội mở không có hoạt động kế tiếp hoặc quá hạn quyết định → bộ lọc + chỉ báo trên thẻ (không gửi mail/cron mới ở bản đầu) |
| F7 | Dọn cấu hình | Tắt enrichment/PLS/lead, ẩn menu (mục 3) bằng dữ liệu XML có thể đảo ngược |

## 6. Quyền và báo cáo

Đề xuất (chờ chốt mục 9):

| Vai trò | Cơ hội | Tiền | Cấu hình | Báo cáo |
|---|---|---|---|---|
| Nhân viên KH-KD (thành viên đội) | Xem/sửa cơ hội của đội; tạo mới | Theo quyền tiền hiện có | Không | Của tôi |
| Trưởng phòng KH-KD | Toàn bộ, giao người phụ trách | Có | Có | Toàn phòng |
| Lãnh đạo / Admin | Xem toàn bộ | Có | Admin | Toàn công ty |
| Phòng khác | Không thấy menu/thẻ Trang chủ | — | — | — |

- Tái dùng `tp.kd.department.role`, team KH-KD và rule `kd_accessible`; rule nằm ở backend.
- Báo cáo (graph/pivot gốc trên `crm.lead`, có kiểm quyền tiền): Phễu theo giai đoạn, Thắng/thua
  theo tháng–quý và tỷ lệ thắng, theo loại dịch vụ/nguồn/tỉnh/người phụ trách, lý do thua.
- Trang chủ (giai đoạn sau): KPI "Cơ hội đang mở" và "Giá trị phễu" cho người có quyền.

## 7. Kỹ thuật

- **Cập nhật khi làm P1:** action/menu/setup CRM đặt trong **`tp_crm_project_bridge`** (`models/crm_pipeline.py`,
  `views/crm_pipeline.xml`), không đặt trong `tp_kd_workspace`, vì `tp_hr_workspace` chặn mọi action có
  xmlid thuộc `tp_kd_workspace` với người không có workspace KH-KD. View dùng trường `kd_*` ở P2 vẫn có
  thể kế thừa trong `tp_kd_workspace`, nhưng action/menu CRM giữ ở bridge. Không tạo addon mới, không sửa `odoo/`/`addons/`.
- Giao diện native: action/kanban/list/form kế thừa view `crm`, SCSS scoped `.tp_crm_*`, tái dùng
  `table_tools`, `status_badge`, filter profiles của KH-KD. Không frontend riêng.
- Ẩn menu gốc: ghi đè `groups_id`/`active` trên menu `crm.*` trong dữ liệu addon; ghi danh sách để
  rollback.
- Test: mở rộng `tests/test_opportunity_access.py` (đội/không đội/phòng khác, tiền, aggregate cột
  kanban), test F3/F4/F5; JS unit cho widget nếu có; Playwright desktop 1440 + mobile 390 với
  trước/sau cùng tài khoản.
- Phát hành: deploy DEV kiểm → `release-prod` có backup theo `USER-STANDING-20261208-TPD-AUTO`
  sau mỗi giai đoạn hoàn tất.

## 8. Lộ trình

| Giai đoạn | Nội dung | Tiêu chí đạt |
|---|---|---|
| **P1 — Dọn gọn** | F7 + F1 + menu mới + bỏ nút/dropdown/kiểu xem thừa + trạng thái rỗng | Menu CRM còn đúng 5 mục; không còn `Tạo tự động`/Lead/Dự báo; enrichment/PLS tắt; nhân viên phòng khác không thấy CRM |
| **P2 — Lõi nghiệp vụ** | Form/kanban/list mới, F2–F6, bộ lọc, validation, quyền | Tạo → chăm sóc → thắng (gắn dự án, hiện ở Hồ sơ dự án KH-KD) → thua có lý do; test quyền/tiền PASS; ảnh desktop/mobile |
| **P3 — Báo cáo** | Mục Báo cáo + KPI Trang chủ | Số liệu khớp truy vấn kiểm, không lộ tiền cho người không có quyền |

Ước lượng: P1 nhỏ (1 lượt), P2 lớn nhất, P3 trung bình. Có thể phát hành P1 ngay sau khi chốt.

## 9. Cần người dùng chốt

1. **Các giai đoạn**: Tiếp cận → Tìm hiểu nhu cầu → Gửi đề xuất → Chờ quyết định → Thắng (+ Thua)
   có đúng cách TPD làm việc không?
2. **Ai dùng CRM**: chỉ phòng KH-KD + lãnh đạo, hay thêm phòng/chi nhánh khác?
3. **Nhân viên thấy cơ hội của cả đội** hay chỉ cơ hội mình phụ trách?
4. **Loại dịch vụ** có cần không; nếu có, danh mục (Khảo sát, Thiết kế, Thẩm tra, Giám sát, Tư vấn
   QLDA…)?
5. **Thắng mà chưa có dự án**: bắt buộc gắn/lập dự án ngay, hay cho phép "Thắng — chờ lập dự án"?
6. Lưu trữ team `Bán hàng` mặc định, gom về một đội KH-KD?

### 9.1 Người dùng đã chốt (12/12/2026, cho P2)

| Câu | Quyết định | Cách làm trong P2 |
|---|---|---|
| 2. Ai dùng | **KH-KD + lãnh đạo** | Menu CRM (Cơ hội, Khách hàng, Hoạt động) mở cho nhóm `KH-KD scoped staff`; Báo cáo/Cấu hình vẫn chỉ Quản lý bán hàng. Phòng khác không thấy CRM. |
| 3. Phạm vi xem | **Cả đội KH-KD** | Nhân viên thấy mọi cơ hội trước dự án của đội KH-KD mình; **chỉ sửa cơ hội mình phụ trách**. "Đội" = vừa là thành viên đội KH-KD, vừa là nhân sự của phòng KH-KD đó trong HR — chỉ là thành viên đội thì không đủ (giữ nguyên nguyên tắc bảo mật KH-KD). Tiền vẫn theo quyền tài chính KH-KD: màn CRM không tải cột tiền cho nhân viên KH-KD. |
| 4. Loại dịch vụ | **Có, danh mục mặc định** | Trường `Loại dịch vụ` (Khảo sát, Thiết kế, Thẩm tra, Giám sát, Tư vấn QLDA); sửa danh mục tại Cấu hình → Loại dịch vụ (Quản lý bán hàng). |
| 5. Khi thắng | **Bắt buộc gắn dự án** | Không kéo/đặt được giai đoạn Thắng khi chưa có dự án; nút **Chuyển thành dự án** chọn dự án có sẵn (cùng công ty, cùng khách hàng) hoặc lập dự án mới. Lập mới: quản trị nền tảng, hoặc trưởng phòng KH-KD qua lệnh tạo dự án có nhật ký. |
| 1, 6 | Chưa hỏi lại | Giữ giai đoạn của P1; không đổi team `Bán hàng`. |

Giới hạn P2: nhân viên KH-KD không tạo khách hàng mới từ CRM (giữ quyền đối tác hiện có); xác
suất PLS vẫn được Odoo tính ngầm nhưng đã ẩn khỏi form/danh sách CRM.

### 9.2 P3 — Báo cáo (12/12/2026)

- Menu **Báo cáo** (chỉ Quản lý bán hàng/lãnh đạo; action có `group_ids`): **Phễu cơ hội** (cột theo giai đoạn,
  pivot giai đoạn × loại dịch vụ, số lượng + giá trị dự kiến, mặc định cơ hội đang mở), **Thắng / thua** (theo
  tháng/quý tạo cơ hội; số lượng, **Tỷ lệ thắng (%)** = trung bình trên cơ hội đã kết thúc, giá trị), **Lý do thua**
  (biểu đồ tròn, pivot lý do × loại dịch vụ). Nhóm thêm theo Nguồn, Tỉnh/thành, Loại dịch vụ, Người phụ trách.
- Tỷ lệ thắng dùng trường lưu `tp_win_rate` (100 khi thắng, 0 khi khác) với phép gộp trung bình; test so với truy
  vấn SQL độc lập.
- Nhân viên KH-KD không có menu/action báo cáo; tiền vẫn theo quyền gốc.
- Thẻ KPI Trang chủ (người dùng chọn "Thêm cho lãnh đạo", CHG-20261212-008): thẻ thứ 5 **Cơ hội đang mở** kèm giá trị phễu,
  chỉ cho Quản lý bán hàng; lưới 5 cột trên desktop.
