# Nghiệm thu `HOME-LAYOUT-EDIT-001` — Chỉnh sửa giao diện Trang chủ (`tp_web_home 20.0.4.0.0`)

- **Hạng mục:** `HOME-LAYOUT-EDIT-001` (`DEC-092`)
- **Addon nâng cấp:** `custom_addons/tp_web_home` (`20.0.3.6.0` → `20.0.4.0.0`)
- **Ngày hoàn tất kiểm thử cục bộ:** `16/12/2026`
- **Căn cứ phát hành Production:** `USER-STANDING-20261208-TPD-AUTO`

---

## 1. Hướng dẫn sử dụng nhanh (Admin tối cao & Admin hệ thống)

1. Mở **Trang chủ** (`/app/trang-chu`). Bên cạnh nút **Tất cả ứng dụng** có nút gọn **Chỉnh sửa trang chủ** (chỉ hiển thị với Admin tối cao và Admin hệ thống).
2. Bấm **Chỉnh sửa trang chủ** để bật thanh công cụ sửa trực tiếp trên Trang chủ:
   - **Kéo thả sắp xếp:** Giữ tay nắm (hoặc kéo trực tiếp thẻ trên máy tính) rồi di chuyển tới vị trí mong muốn; các thẻ xung quanh tự dịch chuyển mượt (FLIP). Nhấn `Esc` giữa lúc kéo để hủy.
   - **Gom ứng dụng thành nhóm (như thư mục điện thoại):**
     - *Cách 1:* Kéo một thẻ vào **vùng giữa** thẻ khác và giữ ~0,35 giây cho tới khi hiện viền nhấn **"Thả vào nhóm"**, rồi thả.
     - *Cách 2:* Bấm **📁 Tạo nhóm**, đặt tên nhóm và chọn các ứng dụng cần gom.
   - **Quản lý bên trong nhóm:** Bấm thẻ nhóm để mở popup → sửa trực tiếp tên nhóm, bấm `+ Thêm` để thêm ứng dụng vào nhóm, kéo đổi thứ tự hoặc kéo thẻ ra ngoài khung popup (hoặc bấm `↗`) để đưa về lưới chính, hoặc bấm **Giải tán nhóm** (có thể Hoàn tác).
   - **Thêm ứng dụng / lối tắt chưa ghim:** Bấm **+ Thêm ứng dụng** để mở ngăn danh mục bên phải → tìm không dấu (ví dụ `cham cong`, `phong hop`, `yeu cau`), lọc theo phân loại, rồi bấm **+ Thêm** hoặc kéo trực tiếp ra lưới.
   - **Đổi tên, biểu tượng, màu & kích thước thẻ:** Bấm nút `⋯` (hoặc click thẻ trong chế độ sửa) để mở hộp **Tùy chỉnh thẻ ứng dụng**: đổi nhãn hiển thị (giữ nguyên tên gốc, tìm kiếm được theo cả tên mới và tên gốc), chọn kích thước (`Nhỏ` / `Vừa` / `Lớn`), chọn bảng màu thương hiệu chuẩn tương phản, chọn biểu tượng từ bộ icon nội bộ, di chuyển bằng nút không cần kéo thả, hoặc bỏ thẻ khỏi Trang chủ / khôi phục hiển thị mặc định.
   - **Tùy chỉnh đồng loạt & Bố cục khối:** Bấm **📐 Kích thước ▾** để chỉnh tỷ lệ icon, kích thước thẻ đồng loạt, số cột desktop và mật độ khoảng cách. Bấm **⋯ Khác** để:
     - **Sắp xếp khối Trang chủ** (đổi thứ tự/độ rộng 4 khối: Ứng dụng, Công việc hôm nay, Tình hình công việc, Tỷ lệ công việc).
     - **Kiểm tra ứng dụng không khả dụng** (quét lối tắt bị gỡ/thu hồi/nhóm trống).
     - **Lịch sử bố cục** (xem trước và khôi phục phiên bản cũ).
     - **Khôi phục mặc định** (quay về bố cục chuẩn ban đầu, vẫn lưu phiên bản cũ để hoàn nguyên).
   - **Hoàn tác / Làm lại & Xem trước:** Dùng `Hoàn tác` (`Ctrl+Z`), `Làm lại` (`Ctrl+Shift+Z` / `Ctrl+Y`), bật **👁 Xem trước** để kiểm tra khung hình Máy tính / Tablet / Điện thoại và mô phỏng góc nhìn theo vai trò (Admin hệ thống / Admin nghiệp vụ / Nhân viên chuẩn).
   - **Lưu nháp vs Lưu và áp dụng:** **Lưu nháp** lưu riêng trên máy chủ mà chưa ảnh hưởng nhân viên; **Lưu và áp dụng** ghi nguyên tử lên bố cục chung công ty và đồng bộ tức thời sang các thiết bị đang mở qua Odoo Bus.
   - **Bàn phím:** Focus vào thẻ trong chế độ sửa và nhấn `Alt + Mũi tên` để đổi vị trí mà vẫn giữ focus; nhấn `Delete` để gỡ thẻ; nhấn `Esc` để đóng popup/hủy kéo.

---

## 2. Kiến trúc dữ liệu, Schema & Phân quyền Backend

### 2.1. Bảng PostgreSQL (tuân thủ `DB-VN-RENAME-001`)

| Model Odoo | Bảng PostgreSQL | Mục đích & Ràng buộc |
|---|---|---|
| `tp.home.layout` | `tp_bo_cuc_trang_chu` | Cấu hình bố cục **dùng chung theo công ty** (`UNIQUE(company_id)`): `published_json`, `revision`, `published_by_id`, `published_at`, `published_summary`, `published_hash`, `draft_json`, `draft_base_revision`, `draft_by_id`, `draft_updated_at`. |
| `tp.home.layout.revision` | `tp_lich_su_bo_cuc_trang_chu` | Lịch sử phiên bản (`UNIQUE(layout_id, revision)`): `config_json`, `config_hash`, `action_kind` (`publish`/`restore`/`reset`), `summary`, `created_by_id`, `created_at`. Giới hạn tối đa **30 phiên bản/công ty**, chống lưu trùng hash liên tiếp. |

- **Migration ban đầu:** tạo mới 2 bảng trống (`0` dòng) → mọi công ty giữ nguyên 100% bố cục 6 thẻ `NAV_HOME_ORDER` và 4 khối hiện hành; không tự gom nhóm hay đổi tên hàng loạt khi deploy.
- **Định danh bền vững:** chỉ dùng khóa catalog `target_key` (`nav_group:*`, `nav_section:*`, `menu:*`) và ID ổn định của thẻ/nhóm/vùng; **không lưu numeric menu ID** và **không chấp nhận URL tự nhập**.

### 2.2. Kiểm quyền & Chặn vượt quyền (`DEC-076`)

- Capability duy nhất: `res.users._tp_home_can_edit_layout()` ủy quyền sang `_tp_is_system_admin()` (chỉ `supreme_admin` & `system_admin`, tuyệt đối không dựa login/ID/`base.group_system` đơn lẻ/biến client).
- ACL `security/ir.access.csv` + ORM guard trên cả 2 model (`_search`, `read`, `search_read`, `create`, `write`, `unlink`) chặn mọi truy cập trực tiếp từ Admin nghiệp vụ (`admin_level='admin'`), nhân viên và cả tài khoản chỉ có `base.group_system`.
- Kiểm quyền sống ở mọi RPC (`get_editor_state`, `save_draft`, `discard_draft`, `publish_layout`, `get_revision_preview`, `restore_revision`, `reset_to_default`, `preview_for_role`). Thu hồi quyền giữa phiên chỉnh sửa lập tức bị từ chối khi lưu.

### 2.3. Chính sách áp dụng chung theo công ty & Release Guard

- Công thức hiển thị cuối cùng cho từng tài khoản:
  $$\text{Trang chủ hiển thị} = \text{Bố cục công ty đã áp dụng} \cap \text{Quyền menu sống của tài khoản} \cap \text{Release Registry môi trường}$$
- Backend lọc trực tiếp trong `get_published_layout()` (`filter_layout_for_user`): thẻ không đủ quyền hoặc bị khóa ở `tp_branding/release_registry.py` (chưa phát hành / đã thu hồi Production) bị loại sạch; nhóm không còn ứng dụng hợp lệ bị gỡ bỏ hoàn toàn — **không trả metadata ứng dụng bị hạn chế về client rồi mới ẩn bằng CSS**.
- Danh mục thêm ứng dụng phân biệt rõ 5 trạng thái: `available` (A), `no_access` (B), `unreleased` (C), `withdrawn` (D), `undeveloped` (E) — chỉ A được ghim. Nút **Tất cả ứng dụng** và menu 9 chấm luôn giữ đường vào ứng dụng hợp lệ kể cả khi gỡ thẻ khỏi lưới chính.

---

## 3. Kết quả kiểm thử thực tế

### 3.1. Kiểm thử tĩnh & Backend Odoo (`tp_tanphat_test`)

- Static: `py_compile` (`10/10`), `ruff check --select E9,F,B` (`0` lỗi), `ElementTree` XML (`21/21`), `node --check` (`16/16`), `git diff --check` (`0` lỗi).
- Odoo Test Suite (`--test-tags "/tp_web_home"`): **`35` tests (`TestHomeMenu`, `TestHomeLayout`, `TestHomeDashboard`, `TestHomeHttp` + biên dịch toàn bộ bundle CSS/JS `web.assets_backend` & `web.assets_unit_tests`) — `0 failed, 0 error(s)` (`EXIT=0`)**.
  - `TestHomeLayout` kiểm đủ: RBAC Supreme/System Admin vs Regular Admin vs Employee vs fake `base.group_system`; chặn ORM trực tiếp; thu hồi quyền giữa phiên; từ chối XSS/HTML/URL/lồng nhóm/trùng khóa; Production release guard khóa module chưa phát hành/đã thu hồi; zero-metadata-leak projection; role preview không leo thang quyền; tách nháp/áp dụng; xung đột tương tranh `expected_revision`; lịch sử/xem trước/khôi phục/khôi phục mặc định/giới hạn 30 bản; cách ly đa công ty.

### 3.2. Kiểm thử HOOT Frontend (`@tp_web_home`)

- `HOME-LAYOUT-EDIT-001` (`4/4` tests, `23` assertions) + hồi quy `HomeLauncher` (`Admin mode`, `Employee mode`, `menu reload`, `3/3` tests, `33` assertions) = **`7/7` tests (`56` assertions) PASS, `0` lỗi**.

### 3.3. Kiểm thử Playwright E2E, Animation FPS, Ảnh chụp & Video

- **Môi trường đo thực tế:** Laptop Windows 11, Chromium `159.0.8154.6` (Playwright headless), Node `v24.15.0`, máy chủ Odoo 20 cục bộ `127.0.0.1:18079` (`tp_tanphat_test`).
- **Kết quả:** **`22/22` kiểm mục PASS (`E2E_EXIT=0`, `0` `pageerror`, `0` `"Component is destroyed"`, `0` lỗi log máy chủ `TASK422_ERRORS=0`)**:
  - **Phân quyền live:** Admin nghiệp vụ & Nhân viên không thấy nút chỉnh sửa và bị chặn toàn bộ RPC giả lập; Admin hệ thống & Admin tối cao chỉnh và lưu thành công.
  - **Kéo thả & Animation thực đo (`requestAnimationFrame`):**
    - Kéo sắp xếp lần 1 + FLIP: **`84.0 fps`** trung bình (`p95 = 22.1 ms`, `70` khung hình), **`0` RPC trong lúc kéo**.
    - Kéo liên tiếp + Hoàn tác/Làm lại: **`82.2 fps`** trung bình, **`0` RPC trong lúc kéo**.
    - Kéo giữ lõi `340ms` gom thành nhóm: **`88.2 fps`** trung bình.
    - Nhấn `Esc` giữa lúc kéo hủy sạch bóng kéo, giữ nguyên thứ tự gốc.
  - **Nhóm ứng dụng & Danh mục & Tùy chỉnh thẻ:** đổi tên tiếng Việt `"Vận hành TPD"`, chặn `<script>` bằng `InlineErrors`, thêm `"Đặt phòng họp"` & `"Chấm công"` tìm không dấu, đổi thứ tự/đưa con ra ngoài, tạo nhóm `"Quản trị nhanh"`, giải tán nhóm + Hoàn tác, tùy chỉnh `"Chấm công nhanh"` (`size-lg`, màu `Vàng hổ phách`, icon đồng hồ), xem trước Desktop/Tablet/Mobile + vai trò Nhân viên ẩn nhóm quản trị.
  - **Đồng bộ realtime & Tương tranh & Lịch sử:** F5 giữ đúng cấu hình; tìm kiếm kép ra cả `"Chấm công nhanh"` và `"Chấm công"`; tab Nhân viên tự cập nhật qua WebSocket Bus **không cần F5** và JSON/DOM chứa **0 metadata** nhóm `"Quản trị nhanh"`; 2 Admin mở sửa song song kích hoạt cảnh báo live & hộp thoại xung đột không ghi đè âm thầm; xem trước `v1` & khôi phục tạo `v3`; `Alt+ArrowRight` giữ nguyên focus trên thẻ di chuyển; kiểm tra hình học tự động không tràn thẻ hay đè biểu đồ.
  - **Responsive & Tương thích:** Desktop `1440×900` & `1920×1080`, Tablet `768×1024`, Mobile `390×844` (kéo qua tay nắm thành công, `size-lg` kẹp gọn `342px <= 390px`, `fabOverlap=false`) & `360×800` đều `overflowX=false`; `prefers-reduced-motion: reduce` và stress mở/đóng chế độ sửa `0` lỗi; khôi phục mặc định sạch về 6 thẻ gốc.
- **Bằng chứng cục bộ (ngoài Git):**
  - 15 ảnh chụp: `.local/home-layout-edit-001/screenshots/01-desktop-1440-normal.png` … `14-mobile-360-edit.png`.
  - 2 video animation: `.local/home-layout-edit-001/videos/01-desktop-drag-folder-resize.webm` (`8.46 MB`) & `02-mobile-390-touch-edit.webm` (`720 KB`).

---

## 4. Biên nhận triển khai DEV & Production

### 4.1. DEV/REVIEW (`127.0.0.1:8079`, `tp_tanphat_review`, commit `7b063b05`)

- Deploy qua `scripts/tp_env_ctl.ps1 deploy-dev -Ref origin/dev -Modules "tp_web_home"` (`DEPLOY_DEV_EXIT=0`).
- `/web/health` → `200` (`X-TP-Env: dev-review`, `X-TP-Release: 7b063b05`), `/dang-nhap` → `200`, `DEV_ERR_COUNT=0`.
- SQL: `tp_web_home 20.0.4.0.0 installed`, `database.is_neutralized=True`, `tp_bo_cuc_trang_chu=0`, `tp_lich_su_bo_cuc_trang_chu=0`.
- Kiểm ORM rollback quyền thật: Admin `can_edit=True, rev=0, is_custom=False, tiles=6, catalog=30`; Nhân viên (`uid=34`) `can_edit=False, blocked=True (AccessError), tiles=5`.

### 4.2. Production (`https://tpdholding.vn`, `rel-20261216-002 / 1d54b24c`)

- **Căn cứ ủy quyền:** `USER-STANDING-20261208-TPD-AUTO` (cây `custom_addons/` trùng 100% với bản DEV `7b063b05`).
- **Backup tự động xác thực trước nâng cấp:** `C:\TANPHAT-backups\prod-env\20261216T141538`
  - `dump_bytes = 11,177,967`
  - `dump_sha256 = F960D4093E3AF110A45966F87134CF136544DDE16623B0B33EE9CF48A94ED588`
  - `toc_lines = 17,737`
  - `filestore_sha256 = 349526BCDB344DD9A293A3439432F46CC658BB0A77E8F2C109F6E6DE66A94851`
  - `pause_seconds = 35.07`
- **Image bất biến & nâng cấp:** `tanphat-one-prod:rel-20261216-002` (`955933595f38`), nâng cấp duy nhất `-u tp_web_home` (`20.0.3.6.0` → `20.0.4.0.0`, `RELEASE_PROD_EXIT=0`, container `2b997d270bad`, `RESTART=0`).
- **Kiểm tra công khai `https://tpdholding.vn` & bundle biên dịch:**
  - `/web/health` → `200` (`X-TP-Env: production`, `X-TP-Release: 1d54b24c`), `/dang-nhap` → `200`, `/app/trang-chu` ẩn danh → `303`.
  - CSS `/web/assets/2d62d0a/web.assets_web.min.css` (`200`, `2,305,699` B, `tp-apps-edit-link=True`, `tp-home-edit-bar=True`, `CSS error message=False`).
  - JS `/web/assets/1b437f6/web.assets_web.min.js` (`200`, `11,099,628` B, `TpHomeFolderPopup=True`, `HomeDragController=True`, `tp_web_home/layout_updated=True`).
  - Nhật ký `tp-prod-odoo`: 0 lỗi ứng dụng/CSS (chỉ 2 dòng retry `SERIALIZATION_FAILURE` chuẩn của Odoo khi khởi tạo đồng thời 2 asset frontend lúc chuyển bản).
- **Kiểm tra chỉ-đọc ORM rollback & đối soát SQL trên `tp_tanphat_dev` (`0` mất mát dữ liệu):**
  - Admin: `can_edit=True, rev=0, is_custom=False, tiles=6, catalog=27`, **`blocked_release_items=7`** (release guard Production đang khóa cứng toàn bộ 7 mục chưa phát hành/đã thu hồi).
  - Nhân viên thực (`uid=69`): `can_edit=False, blocked=True (AccessError), tiles=5`.
  - SQL trước → sau: `tp_web_home 20.0.4.0.0 installed`, `is_neutralized=False`, `tp_bo_cuc_trang_chu=0`, `tp_lich_su_bo_cuc_trang_chu=0`, `hr_employee 52→52`, `res_users 72→72`, `tp_yeu_cau 44→44`, `tp_thong_bao 1→1`, `tp_cham_cong_ngay 1793→1793`, `maintenance_equipment 57→57`, `project_task 51→51`, `calendar_event 4→4`.
- **Bảo vệ hạ tầng & VPS Hyper-V `admin` (kiểm chỉ-đọc trước → sau):**
  - VM `admin`: `Running / Operating normally` (`Uptime 4.23:36:41 → 5.00:40:34`, `2 vCPU`, `6 GiB RAM`).
  - PID không đổi: `Enti (12388)`, `ServerWatchdog (7696)`, `cloudflared (3368/4148)`, `vmms (2272)`, `vmwp (4760/13176)`.
  - Container nền (`tp-9router`, `tp-postgres`, `tp-dev-postgres`, `tp-dev-odoo`, `retail_ai_*`) healthy; `9router` laptop (`http://localhost:20128/`) `HTTP 307`; ổ `C:` `server-pc` trống `32.96 GB`.
- **Rollback:** `scripts/tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261216-001` (hoặc khôi phục DB + filestore từ `C:\TANPHAT-backups\prod-env\20261216T141538`).

---

## 5. Mở rộng Giai đoạn 2 — Chỉnh sửa toàn bộ Trang chủ (`HOME-LAYOUT-EDIT-002`, `DEC-093`, `tp_web_home 20.0.5.0.0`)

Theo yêu cầu bổ sung trực tiếp ngày 16/12/2026 (*“chỉnh cả những thanh mục này nữa tóm lại là chỉnh toàn bộ trang chủ được”*), hệ thống được nâng cấp lên **Schema v2** (tương thích ngược 100% với v1, không thay đổi cấu trúc bảng PostgreSQL):

- **Banner thương hiệu (`banner`):** chuyển kiểu Đầy đủ / Thu gọn (`compact`), đổi tiêu đề (`<= 60` văn bản thuần) & khẩu hiệu (`<= 120` văn bản thuần), kéo thả vị trí toàn trang hoặc ẩn/bật lại (không đổi tên pháp nhân công ty).
- **Thanh thẻ chỉ số KPI (`kpi_bar`):** kéo thả trực tiếp từng thẻ KPI (GPU + FLIP, `0` RPC khi kéo, bàn phím `Alt+Mũi tên`), tùy chỉnh tiêu đề từng thẻ (`<= 40`), chọn 8 màu thương hiệu WCAG (`blue`, `purple`, `green`, `amber`, `teal`, `rose`, `indigo`, `slate`) và 37 biểu tượng SVG nội bộ, ẩn/bật lại từng thẻ (hỗ trợ cả 4 thẻ Admin lẫn 4 thẻ Nhân viên trong trình quản lý), chỉnh số cột (`Tự động / 2 / 3 / 4`) và kích thước (`Nhỏ / Vừa / Lớn`) — **giữ nguyên 100% số liệu thật, công thức đếm, drilldown và tách biệt quyền backend** (nhân viên chỉ nhận đúng 4 thẻ cá nhân, không rò rỉ KPI Admin).
- **Đủ 6 khối cấp trang (`banner`, `kpi_bar`, `apps`, `agenda`, `bar_chart`, `donut_chart`):** mỗi khối có thanh điều khiển chỉnh sửa trực tiếp (`.tp-block-edit-bar`) gồm tay nắm kéo thả `⋮⋮`, đổi độ rộng nhanh `40% / 50% / 60% / 100%`, mũi tên `↑ / ↓`, nút `✎ Tùy chỉnh` (`TpHomeSectionInspector` với `InlineErrors` + `saveError`: đổi tiêu đề, bật/tắt phụ đề, kỳ mặc định biểu đồ `Tuần/Tháng/Quý`, số mục hiển thị `Công việc hôm nay` `3..10`) và nút `Ẩn` (trừ khối `Ứng dụng` luôn bắt buộc hiển thị). Thanh công cụ bổ sung nút **Bố cục toàn trang** và menu **Đang ẩn N mục ▾** khôi phục 1 bấm.
- **Kiểm thử tự động Giai đoạn 2 (`tp_tanphat_test`, đã dọn sạch tài khoản QA tạm & khôi phục hash gốc):**
  - Static: `py_compile` (`10/10`), `ruff` (`0` lỗi), XML (`22/22`, `0` constructor JS trần), `node --check` (`16/16`), `git diff --check` (`0` lỗi).
  - Odoo tests (`--test-tags "/tp_web_home"`): **`36` tests (`TestHomeLayout` 7/7 gồm `test_07_whole_home_banner_kpi_and_blocks_v2`, `TestHomeMenu`, `TestHomeDashboard`, `TestHomeHttp` + biên dịch sạch CSS/JS) — `0 failed, 0 error(s)`**.
  - HOOT unit tests: `HOME-LAYOUT-EDIT-001` (**`5/5` tests, `36` assertions**) + hồi quy `HomeLauncher` (`3/3`) = **`8/8` tests (`69` assertions) PASS**.
  - Playwright E2E (`scripts/tests/test_home_layout_editor_e2e.cjs`): **`24/24` checks PASS (`0` lỗi console/page, `0` lỗi log máy chủ, `0` RPC trong mọi thao tác kéo)** — bổ sung xác minh kéo thả trực tiếp thẻ KPI (`38.2 fps`), đổi tên/màu KPI `Đội ngũ TPD (teal)`, ẩn/bật KPI, Banner thu gọn + đổi tên, đổi tên & tỷ lệ `50%/50%` biểu đồ, **kéo thả trực tiếp đổi vị trí khối `Tỷ lệ công việc` ↔ `Tiến độ công việc TPD` (`61.7 fps`, `0` RPC)**, ẩn/bật `Công việc hôm nay` từ thanh công cụ, F5 bền vững và đồng bộ Bus sang Nhân viên không rò rỉ KPI Admin; xuất **17 ảnh chụp** + **2 video `.webm`** tại `.local/home-layout-edit-001/`.
- **Biên nhận phát hành DEV & Production (`CHG-20261216-006`, `USER-STANDING-20261208-TPD-AUTO`):**
  - **DEV (`127.0.0.1:8079`, commit `5863d981`):** `/web/health` `200` (`dev-review`), `/dang-nhap` `200`, `tp_web_home 20.0.5.0.0 installed`, `is_neutralized=True`, `DEV_ERR_COUNT=0`.
  - **Production (`https://tpdholding.vn`, tag `rel-20261216-003`, commit `0bfb47ac20584301cde13b0d0df4ee9b204a632e`, `custom_addons/` trùng 100% DEV):**
    - Backup xác thực trước switchover: `C:\TANPHAT-backups\prod-env\20261216T180231` (`11,225,815` B, SHA-256 `9C4271FC…8804A85`, `17,801` TOC, filestore SHA-256 `274EA497…5EDCF4E`) + bản lạnh trước build `20261216T170500` (`11,223,481` B, SHA-256 `F7876DA9…4898EF3E`, `17,801` TOC).
    - Image bất biến `tanphat-one-prod:rel-20261216-003` (`16e115a4bffb`, `4.51 GB`, archive SHA-256 `0DB0CA09…BAA4694`); nâng cấp `-u tp_web_home` (`20.0.4.0.0` → `20.0.5.0.0`, `UPGRADE_RC=0`, `163.51s`), container `527e4efc34a5` (`RestartCount=0`, `healthy`, `is_neutralized=False`, `FINAL_PROD_LOG_ERR=0`).
    - Kiểm công khai HTTPS: `/web/health` `200` (`production`, `0bfb47ac`), `/dang-nhap` `200`, `/app/trang-chu` ẩn danh `303`; CSS `/web/assets/3c24b25/web.assets_web.min.css` (`200`, `2,315,002` B, `tp-block-edit-bar=True`, `tp-kpi-edit-chrome=True`, `is-compact=True`, `0` CSS error), JS `/web/assets/7533c34/web.assets_web.min.js` (`200`, `11,238,214` B, `TpHomeSectionInspector=True`, `ensureWholeHomeConfig=True`, `onBlockPointerDown=True`, `updateKpiBarConfig=True`).
    - Kiểm chỉ-đọc ORM rollback & SQL (`0` mất mát dữ liệu): Admin (`can_edit=True`, `rev=2`, `v=2`, `banner=True`, `kpi_bar=True`, `blocks=6`, `kpi_themes=8`, `blocked_rel=7` — bảo toàn 100% bố cục `rev=2` đang chạy trên Production), Nhân viên thực `uid=69` (`blocked=True`, `v=2`, `blocks=6`, `tiles=5`); SQL `tp_bo_cuc_trang_chu 1→1`, `tp_lich_su_bo_cuc_trang_chu 2→2`, `hr_employee 52→52`, `res_users 72→72`, `tp_yeu_cau 44→44`, `tp_cham_cong_ngay 1793→1793`, `maintenance_equipment 57→57`.
    - Hạ tầng bảo vệ (chỉ-đọc trước → sau): VPS Hyper-V `admin` `Running / Operating normally` (`Uptime 5.02:06:16 → 5.03:36:41`, `2 vCPU`, `6 GiB`), PID `Enti (12388)`, `ServerWatchdog (7696)`, `cloudflared (3368/4148)`, `vmms (2272)`, `vmwp (4760/13176)` không đổi, mọi container nền `healthy`, laptop `9router` `HTTP 307`, `C:` trống `31.79 GB`.
    - **Rollback:** `scripts/tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261216-002` (hoặc phục hồi dữ liệu từ `C:\TANPHAT-backups\prod-env\20261216T180231`).

---

## 6. Giới hạn còn tồn tại & Lưu ý trung thực

1. **Cảm ứng trên thiết bị di động thật:** Kéo thả mobile `390×844` / `360×800` đã kiểm chứng qua Playwright mobile emulation (`hasTouch: true`, `isMobile: true`, kéo tay nắm và ghi video) và mã nguồn có xử lý `pointerType === 'touch'` (giữ tay nắm `70ms` / thân thẻ `220ms`, tự hủy nếu cuộn trang `> 9px`); chưa đo trực tiếp trên điện thoại vật lý iOS Safari / Android Chrome.
2. **FPS phụ thuộc phần cứng trình duyệt:** Kết quả `54–66 fps` cho kéo thẻ/khối và `38 fps` cho kéo thẻ KPI (đo trên Chromium 159 / laptop Windows 11 khi đồng thời ghi hình video Playwright); không suy diễn cố định cho thiết bị di động cấu hình thấp, song chuyển động hoàn toàn dùng GPU `transform/opacity` và tôn trọng `prefers-reduced-motion`.
3. **2 bài test cũ trong `home_launcher.test.js`:** Khi chạy toàn bộ `home_launcher.test.js` trên nhánh nền `origin/dev`, có 2 test `catalog & chart specs` và 2 test `5-tier HomeLauncher` kỳ vọng thứ tự cũ trước `NAV-GROUPS-001` (không thuộc phạm vi thay đổi lần này); toàn bộ 5 test mới của `HOME-LAYOUT-EDIT-001/002` và các bài hồi quy `HomeLauncher` đều đạt 100%.
4. **Phạm vi một cấp nhóm & không cá nhân hóa theo nhân viên:** Đúng thiết kế yêu cầu (1 cấp thư mục, bố cục dùng chung toàn công ty theo quyền từng tài khoản); không mở rộng nhóm đa tầng hay bố cục riêng từng cá nhân.
