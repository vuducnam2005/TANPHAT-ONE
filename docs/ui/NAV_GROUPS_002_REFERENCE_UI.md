# NAV-GROUPS-002 — Nội dung Trang nhóm theo ảnh, giữ sidebar cũ

- Yêu cầu trực tiếp ngày 08/12/2026: thiết kế Trang nhóm theo ảnh người dùng gửi, làm xong phát hành lên `tpdholding.vn` (`DEC-087`, `CHG-20261208-004/005`).
- **Chỉ thị tiếp theo có ưu tiên:** “thanh side bar thì vẫn giữ nguyên như cũ ko cần chỉnh sửa, tôi muốn chỉnh icon AI thôi còn đâu side bar giữ nguyên”. Phạm vi hình thức theo ảnh chỉ áp dụng phần nội dung Trang nhóm. Sidebar và header/khung điều hướng giữ bản trước `0ab29d17`, chỉ thay SVG Trợ lý AI trong sidebar.
- Ảnh 1672×941 giữ ngoài Git tại `.local/nav-groups-002/reference.png`; chỉ tách 5 mảng minh họa sạch chữ thành WebP. Không dùng ảnh chụp làm giao diện, không lấy tên tài khoản hay số badge giả.
- Kế thừa [NAV-GROUPS-001](NAV_GROUPS_001_DESIGN.md), giữ catalog, RBAC/release gate, action/URL, model, dữ liệu và workflow; không mở lại chức năng thu hồi ở DEC-085.

## Bố cục

- Giữ nguyên màu, độ rộng, vị trí, tìm kiếm, rail/drawer, footer và account của sidebar cũ. Giữ menu 9 chấm, logo, systray và các thao tác header cũ; không portal input sang header, không thêm wallpaper hoặc brand block cho sidebar.
- Nội dung nhóm dùng nền sáng, banner minh họa, tiêu đề và mô tả thật, liên kết Trang chủ; HR có minh họa nhân sự và thành phố, các thẻ có màu và artwork theo ảnh. Font sản phẩm hiện hành giữ nguyên.
- Năm mục HR ở desktop: Nhân sự, Chấm công, Lương trên; Tuyển dụng, Đánh giá dưới. Lưới tự xếp lại theo quyền và kích thước, không tạo khoảng trống cho mục bị ẩn. Kích thước phần nội dung thích ứng với sidebar cũ.
- Các nhóm khác dùng cùng ngôn ngữ trình bày nhưng lấy tên/nội dung của chính nhóm. Trang trạng thái và màn hình nghiệp vụ giữ hành vi cũ.
- Icon AI đổi sang biểu tượng lấp lánh, cùng vị trí/kích thước SVG và cùng callback/capability cũ; không đổi nút AI nổi.

## Chức năng và kiểm chứng

- Dùng `TpNavPage`, `TpGroupSidebar` và menu/action service hiện có. Số mục còn lại và các nhãn trạng thái lấy từ nguồn đã lọc quyền; không cố định Administrator/avatar A/số 3 trong ảnh.
- Kiểm sidebar JS/SCSS và navbar XML/SCSS khớp bản cũ; sidebar XML chỉ khác SVG path của AI. Tìm kiếm không dấu/Escape/focus, rail, drawer chọn mục đóng, liên kết sâu và F5/Back/Forward phải giữ hoạt động.
- So desktop 1672×941/1440×900 và mobile 390×844; kiểm không tràn ngang đến 320 px. Phân biệt harness menu/service mô phỏng với kiểm Odoo đã đăng nhập thật.
- Kiểm XML/JS/Sass/OWL, lỗi console/asset và các liên kết; không thêm bảng dữ liệu/form nên bộ lọc/validation là N/A.
- Phát hành chỉ source cuối từ nền Production `985d5ee4`; không đưa DEC-083/foreign diff Reporting lên bản mới. Backup Production, đối soát dữ liệu/quyền và VPS/dịch vụ trước/sau. Không đổi Cloudflare tunnel, Docker Desktop/WSL, VPS `admin` hay 9router.

Rollback ứng dụng về `rel-20261208-002`, không restore database cho thay đổi UI này. Theo [runbook hai môi trường](../operations/TP_ENVIRONMENT_SPLIT_AND_RELEASE_RUNBOOK.md).
