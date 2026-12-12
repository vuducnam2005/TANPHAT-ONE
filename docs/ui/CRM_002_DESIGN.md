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

Cột mặc định: Mã, Tên, Vai trò (chip màu), Tỉnh, Liên hệ chính, Điện thoại, Trạng thái, Người phụ trách. Lĩnh vực có từ P2.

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
- Tab **Khoán/thầu phụ** và **Đánh giá** có từ P2.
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
| `/app/doi-tac/nguoi-lien-he`, `/viec-can-lam`, `/ho-so-nang-luc`, `/vai-tro`, `/the` | Màn hình phụ |

Ô Trang chủ "Khách hàng & Đối tác" mở `crm.crm_menu_root`, tức trang Tổng quan. P3 thêm thẻ "Đối tác" lên Home qua hook `_tp_home_extra_cards`.

## 7. Giai đoạn

- **P1** (bản này):
  - khung, sidebar, vai trò, mã, trạng thái, người phụ trách;
  - danh sách và hồ sơ với các tab Thông tin, Liên hệ, Dự án, Hợp đồng, Năng lực;
  - 6 KPI thật, bấm được;
  - lưu trữ menu phễu; đổi tên app, ô Trang chủ và URL.
- **P2**:
  - lĩnh vực chuyên môn, khu vực;
  - cron nhắc hồ sơ sắp hết hạn;
  - đánh giá thầu phụ;
  - tab Khoán/thầu phụ.
- **P3**:
  - đủ bộ lọc dashboard, 4 biểu đồ, 3 bảng, hoạt động gần đây;
  - Báo cáo pivot/graph;
  - thẻ "Đối tác" trên Home.
