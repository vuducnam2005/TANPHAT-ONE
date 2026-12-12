# CRM-002 — Thiết kế "Khách hàng & Đối tác"

> Thay thế [CRM_001_PLAN.md](CRM_001_PLAN.md) (phễu cơ hội). Module `tp_partner`. Ngày 12/12/2026.

## 1. Mục tiêu

App quản lý **khách hàng, đối tác và nhà thầu phụ** của TPD Holding: danh bạ có vai trò, mã, trạng thái hợp tác và người phụ trách. Số dự án và hợp đồng lấy từ dữ liệu thật. App không có phễu, giai đoạn, xác suất, doanh thu kỳ vọng hay thắng/thua.

## 2. Khung và điều hướng

Sidebar bên trái theo đúng chuẩn HR / KH-KD / Thiết bị:

- màu `#17324d` / `#22476a`, rộng 264px, thu gọn còn 68px (rail), dạng drawer trên mobile;
- tìm kiếm không dấu, chân sidebar có mật độ/hiệu ứng và `TpUserAccountMenu`;
- code port từ `tp_equipment/static/src/sidebar` và `prefs.js`, đổi tiền tố `o_tp_partner_*`.

```
┌──────────────────────┬─────────────────────────────────────────────────────────┐
│ ĐT Khách hàng &      │  Tổng quan Khách hàng & Đối tác   Cập nhật lúc 10:42    │
│    Đối tác           │  [Tôi | Tất cả]            [+ Thêm đối tác] [⟳ Làm mới] │
│ [🔍 Tìm menu…]       ├─────────┬─────────┬─────────┬─────────┬────────┬────────┤
│ ▣ Tổng quan          │ Đang    │ Khách   │ Nhà thầu│ NCC &   │ Hồ sơ  │ Việc   │
│ ▾ Danh bạ            │ hợp tác │ hàng/CĐT│ phụ     │ Tư vấn  │ sắp hết│ quá hạn│
│   Tất cả đối tác     │  128    │   54    │   37    │   22    │ hạn  6 │   3    │
│   Khách hàng / CĐT   │ +4 mới  │         │         │         │ 2 hết  │        │
│   Tổng thầu & LD     ├─────────┴─────────┴─────────┴─────────┴────────┴────────┤
│   Nhà thầu phụ       │  (P3) biểu đồ mới theo tháng · donut vai trò            │
│   NCC & Tư vấn       │  (P3) thầu phụ theo lĩnh vực · top 10 tỉnh              │
│   Người liên hệ      │  (P3) bảng hồ sơ sắp hết hạn · thầu phụ cần lưu ý ·     │
│ ▾ Theo dõi (*)       │       đối tác hàng đầu · hoạt động gần đây              │
│ ▾ Báo cáo (P3)       │                                                         │
│ ▾ Cấu hình (admin)   │                                                         │
│ ─────────────        │                                                         │
│ ⚙ Mật độ · 👤 Tài khoản│                                                        │
└──────────────────────┴─────────────────────────────────────────────────────────┘
(*) chỉ người tạo/sửa đối tác
```

Lưới KPI có 6 cột; ≤1200px còn 3, ≤900px còn 2, ≤640px còn 1. Không tràn ngang ở 320px.

## 3. Trạng thái dashboard

| Trạng thái | Hiển thị |
| :--- | :--- |
| Đang tải | Skeleton 6 thẻ |
| Rỗng (danh bạ chưa có ai) | "Chưa có đối tác nào", nút "Thêm đối tác" chỉ cho người có quyền tạo |
| Lỗi RPC | "Không tải được, thử làm mới" kèm nút Làm mới |
| Không quyền một thẻ | Số "—" và nhãn "Không có quyền"; payload không chứa số |

Mỗi thẻ là một nút mở danh sách với đúng domain đã đếm (`action_tp_partner_open_kpi`). Bộ lọc lưu theo người dùng trong `localStorage` (`tp_partner_dash:v1:<db>:<uid>`).

## 4. Danh sách

Theo chuẩn bảng TP (`TP_TABLE_FILTER_STANDARD`):

- bộ lọc gọn `q_mine`, `q_active`, `q_potential`, `q_suspended`, `q_blacklisted`;
- chọn cột, lưu tùy chọn, phân trang;
- xuất Excel cho người có `base.group_allow_export`.

Đầu danh sách có chip đếm theo vai trò, bấm để lọc.

Cột mặc định: Mã, Tên, Vai trò (chip màu), Lĩnh vực (chip màu, P2), Tỉnh, Liên hệ chính, Điện thoại, Trạng thái, Người phụ trách. Cột tùy chọn: Khu vực hoạt động, Email, MST, Điểm đánh giá (chỉ người sửa danh bạ), Ngày tạo. Bộ lọc thêm Lĩnh vực và Khu vực hoạt động.

## 5. Hồ sơ đối tác

```
┌──────────────────────────────────────────────────────────────┬──────────────┐
│ [Tiềm năng › Đang hợp tác › Tạm ngưng › Danh sách đen]       │   Chatter    │
│ ◉ Pháp nhân   CÔNG TY CP XÂY DỰNG A          DT-0012         │   (theo dõi  │
│ [Khách hàng/CĐT] [Nhà thầu phụ]   ☎ 0901…   ✉ a@…            │   thay đổi   │
│ ┌ Thông tin ┬ Người liên hệ ┬ Dự án ┬ Hợp đồng ┬ Năng lực ┐  │   trạng thái,│
│ │ MST, web, thẻ │ Hợp tác: trạng thái, lý do, người phụ trách,│   lý do,     │
│ │ liên hệ chính, số dự án/hợp đồng │ Địa chỉ (tỉnh) │ Ngân hàng*│   phụ trách)│
│ └──────────────────────────────────────────────────────────┘  │              │
└──────────────────────────────────────────────────────────────┴──────────────┘
* chỉ người tạo/sửa đối tác
```

- Tab **Dự án** và **Hợp đồng** là danh sách chỉ đọc. Cột giá trị hợp đồng chỉ hiện khi có quyền tài chính.
- P2: dưới vai trò có chip **Lĩnh vực**; nhóm Hợp tác thêm Khu vực hoạt động, Số hồ sơ khoán và Điểm đánh giá (hai mục sau chỉ hiện với nhà thầu phụ).
- Tab **Khoán / thầu phụ** (P2, chỉ nhà thầu phụ): danh sách chỉ đọc các hồ sơ giao khoán loại "Thầu phụ" của KH-KD (mã, tên, dự án, hợp đồng nguồn, ngày, trạng thái), theo quyền dự án; không hiện giá trị khoán.
- Tab **Đánh giá** (P2, chỉ nhà thầu phụ, người sửa danh bạ xem): ngày, dự án, 4 điểm, trung bình (đỏ < 3, xanh ≥ 4), người đánh giá. Chỉ lãnh đạo thêm/sửa; người khác thấy chỉ đọc.
- Kiểm tra dữ liệu theo `TP_FORM_VALIDATION_STANDARD`:
  - phải có ít nhất một vai trò;
  - danh sách đen phải có lý do;
  - liên hệ chính phải là người liên hệ của chính đối tác;
  - mã số thuế không trùng trong danh bạ.

## 6. URL

| URL | Màn hình |
| :--- | :--- |
| `/app/doi-tac` | Tổng quan |
| `/app/doi-tac/danh-ba`, `/khach-hang`, `/tong-thau-lien-danh`, `/thau-phu`, `/nha-cung-cap-tu-van` | Danh sách theo vai trò |
| `/app/doi-tac/<id>`, `/app/doi-tac/tao-moi` | Hồ sơ đối tác (dùng chung cho mọi danh sách) |
| `/app/doi-tac/nguoi-lien-he`, `/viec-can-lam`, `/ho-so-nang-luc`, `/danh-gia` (P2), `/vai-tro`, `/linh-vuc` (P2), `/the` | Màn hình phụ |

Ô Trang chủ "Khách hàng & Đối tác" mở `crm.crm_menu_root`, tức trang Tổng quan. P3 thêm thẻ "Đối tác" lên Home qua hook `_tp_home_extra_cards`.

## 7. Giai đoạn

- **P1** (bản này):
  - khung, sidebar, vai trò, mã, trạng thái, người phụ trách;
  - danh sách và hồ sơ với các tab Thông tin, Liên hệ, Dự án, Hợp đồng, Năng lực;
  - 6 KPI thật, bấm được;
  - lưu trữ menu phễu; đổi tên app, ô Trang chủ và URL.
- **P2** (`tp_partner 20.0.1.1.0`):
  - lĩnh vực chuyên môn (danh mục `tp.partner.specialty`, 5 mục), khu vực hoạt động;
  - cron hằng ngày nhắc hồ sơ năng lực sắp hết hạn (việc To-Do cho người phụ trách, mỗi ngày hết hạn một lần);
  - đánh giá nhà thầu phụ (`tp.partner.evaluation`, 4 tiêu chí 1–5, điểm trung bình lưu trên đối tác);
  - tab Khoán / thầu phụ; nhóm Theo dõi thêm "Đánh giá nhà thầu phụ"; Cấu hình thêm "Lĩnh vực chuyên môn";
  - danh sách đen có lý do đã có từ P1 (constraint + chỉ lãnh đạo + tracking).
- **P3** (`tp_partner 20.0.1.2.0`):
  - bộ lọc Kỳ (tháng / quý / năm / tùy chọn), Vai trò, Lĩnh vực, Tỉnh/thành, Người phụ trách (Tất cả chỉ cho lãnh đạo); lưu theo người dùng;
  - hàng 2: cột chồng đối tác mới 12 tháng theo vai trò; donut theo vai trò (bấm lát hoặc chú giải mở danh sách);
  - hàng 3: nhà thầu phụ theo lĩnh vực (số lượng, điểm TB cho người đọc được đánh giá); top 10 tỉnh/thành; mỗi thanh mở danh sách;
  - hàng 4: hồ sơ sắp/đã hết hạn (editor), nhà thầu phụ cần lưu ý (lãnh đạo: điểm < 3, tạm ngưng, danh sách đen kèm lý do), đối tác nhiều dự án/hợp đồng (cột giá trị chỉ khi có quyền tài chính); mỗi bảng 5 dòng, "Xem tất cả";
  - hàng 5: 10 hoạt động gần nhất (thêm đối tác, đổi trạng thái hợp tác lấy từ dòng tracking trong chatter, đánh giá và tài liệu cho editor);
  - màu biểu đồ dùng bảng màu thẻ Odoo theo `color` của vai trò/lĩnh vực, không thêm bảng màu mới;
  - menu Báo cáo (lãnh đạo): pivot/graph đối tác theo vai trò, lĩnh vực, tỉnh, trạng thái, người phụ trách, tháng thêm; pivot/graph đánh giá theo nhà thầu phụ × tiêu chí (4 cột điểm) × dự án × kỳ; Excel bằng nút tải xlsx của pivot và Xuất của danh sách;
  - thẻ "Đối tác" trên Home cho editor/lãnh đạo/admin: số đang hợp tác (KPI 1) và "N hồ sơ năng lực sắp hết hạn" (KPI 5), cùng hàm `_tp_dash_home_summary`; bấm mở `/app/doi-tac`. Người chỉ xem không có thẻ.
