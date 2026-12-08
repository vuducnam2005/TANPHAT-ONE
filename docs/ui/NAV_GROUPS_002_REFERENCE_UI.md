# NAV-GROUPS-002 — Trang nhóm theo ảnh tham chiếu

- Yêu cầu trực tiếp ngày 08/12/2026: thiết kế Trang nhóm đúng ảnh người dùng gửi, làm xong phát hành lên `tpdholding.vn`. Đây là chỉ thị triển khai và phát hành cho riêng thay đổi giao diện này (`DEC-087`, `CHG-20261208-004`).
- Ảnh tham chiếu 1672 × 941 được giữ ngoài Git tại `.local/nav-groups-002/reference.png`. Chỉ lấy các mảng minh họa sạch chữ làm WebP; giao diện, nội dung, liên kết và trạng thái vẫn là thành phần OWL thật.
- Kế thừa [NAV-GROUPS-001](NAV_GROUPS_001_DESIGN.md), không mở lại chức năng đã thu hồi (`DEC-085`), không đổi quyền, model, action/URL hay dữ liệu nghiệp vụ.

## Bố cục và hình thức

- Desktop: sidebar navy khoảng 308 px chạy suốt chiều cao; header khoảng 87 px ở cột nội dung. Giữ chế độ rail 68 px và drawer mobile.
- Bảng màu theo ảnh: navy `#04173b`, nền `#f7f8fd`, cyan `#00c5cf`, chữ `#0c101e`, chữ phụ slate, đường viền `#e4e9f6`; dùng font sản phẩm hiện hành và tỷ lệ chữ theo ảnh.
- Banner nhóm HR cao khoảng 253 px: minh họa nhân sự bên trái, tên và mô tả nhóm ở giữa, thành phố phía phải, liên kết Trang chủ dạng pill. Artwork trang trí có `alt` rỗng, không chứa chữ hay số liệu giả.
- Năm mục HR: Nhân sự, Chấm công, Lương ở hàng trên; Tuyển dụng và Đánh giá ở hàng dưới tại kích thước ảnh mẫu. Với kích thước nhỏ hoặc tài khoản ít quyền, lưới tự sắp xếp theo số mục thực tế.
- Các nhóm khác dùng cùng ngôn ngữ trình bày với tên, mô tả và trạng thái từ catalog; không gán nội dung HR sang nhóm khác. Phạm vi chrome mới giới hạn ở Trang nhóm, màn hình nghiệp vụ và trang trạng thái giữ hành vi hiện có.

## Nối với chức năng thật

- Dùng `TpNavPage`, `TpGroupSidebar` và navbar hiện có. Không tạo shell hay hệ thống điều hướng thứ hai.
- Tìm chức năng dùng chính trạng thái tìm kiếm của sidebar, đặt trong header ở desktop và trong drawer ở mobile. Hamburger thu/mở sidebar; Escape, bàn phím và focus vẫn hoạt động.
- Header Trang nhóm không hiện nút 9 chấm để theo mẫu; người dùng về Trang chủ để mở Tất cả ứng dụng hoặc đổi nhóm. Hamburger chỉ điều khiển sidebar, không gộp hai hành vi.
- Tài khoản, Trợ lý AI, chuông và badge lấy từ native component/capability hiện có. Không sao chép Administrator, avatar A hay số thông báo trong ảnh thành dữ liệu cố định. Trao đổi vẫn bị thu hồi trên Production.
- Số mục còn lại tính từ menu đã lọc quyền. Liên kết mở qua menu/action service; giữ F5, Back/Forward, liên kết sâu và kiểm tra form chưa lưu của Odoo.
- Không thêm bảng dữ liệu hoặc form: quy chuẩn bộ lọc và validation là N/A cho thay đổi này.

## Tiêu chí kiểm chứng

1. So hình ở 1672 × 941 và 1440 × 900; kiểm 390 × 844 và màn hình nhỏ hơn không tràn ngang, chữ và thẻ không chồng nhau.
2. Kiểm thực tế nút sidebar, tìm kiếm không dấu/xóa/Escape, liên kết nghiệp vụ/trạng thái/Trang chủ, rail và drawer đóng sau khi chọn.
3. Tài khoản ít quyền không thấy liên kết bị chặn, không tạo lỗ cố định trong lưới; các nhãn Chưa phát hành/Chưa phát triển vẫn theo release gate.
4. Kiểm XML, cú pháp JS, Sass, template OWL; xem console/asset lỗi trong trình duyệt. Phân biệt harness mô phỏng với kiểm tích hợp Odoo thật.
5. Phát hành cô lập thay đổi này trên nền Production `985d5ee4`; không đưa `DEC-083` hoặc foreign diff Reporting vào bản mới. Backup Production trước phát hành, đối soát số đếm dữ liệu/quyền và trạng thái VPS/dịch vụ trước/sau. Không đổi Cloudflare tunnel, Docker Desktop/WSL hoặc VPS `admin`.

Rollback ứng dụng về `rel-20261208-002`, không restore database cho thay đổi giao diện này. Quy trình vận hành theo [runbook hai môi trường](../operations/TP_ENVIRONMENT_SPLIT_AND_RELEASE_RUNBOOK.md).
