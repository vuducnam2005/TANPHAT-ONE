# DATA-ADMIN-001 — Hướng dẫn Thùng rác, Khôi phục, Xóa vĩnh viễn

Dành cho **Admin hệ thống tối cao** và **Admin hệ thống**. Các cấp khác không thấy menu/nút.

## 1. Ba khái niệm khác nhau

| Nút | Ý nghĩa | Hoàn tác được? |
|---|---|---|
| **Lưu trữ** (native Odoo) | Ẩn bản ghi khỏi danh sách, không qua Thùng rác | Có, bằng bộ lọc *Đã lưu trữ* |
| **Xóa (đưa vào thùng rác)** | Lưu trữ/ẩn có ghi người, lúc, lý do, ảnh hưởng; xuất hiện trong *Thùng rác* | Có, bằng **Khôi phục** |
| **Xóa vĩnh viễn** | Xóa hẳn sau khi phân tích phụ thuộc, gõ `XÓA VĨNH VIỄN` + lý do | **Không** (chỉ từ backup) |

## 2. Chuyển vào thùng rác

1. Mở danh sách (ví dụ *Đơn từ*, *Lịch sử chỉnh sửa chấm công*, *Phòng họp*), chọn một hoặc nhiều
   dòng (tối đa 200) hoặc mở chi tiết bản ghi.
2. Menu **Hành động (⚙)** → **Xóa (đưa vào thùng rác)**.
3. Hộp thoại *Xem trước* hiển thị số lượng, loại, công ty, ảnh hưởng và **lý do bị chặn** (nếu có,
   ghi rõ mã/tên bản ghi và cách xử lý — ví dụ "đơn đang chờ duyệt: hãy Hủy/Thu hồi trước").
4. Nhập **Lý do** → **Xác nhận**. Nếu dữ liệu vừa bị người khác thay đổi, hệ thống báo xung đột và
   yêu cầu **Xem trước lại**; lựa chọn và lý do đã nhập được giữ nguyên.

**Trên màn *Chấm công › Yêu cầu chấm công*** (`tp_data_admin 20.0.1.1.0`): mỗi dòng có thêm nút **Xóa**
(chỉ Admin hệ thống tối cao / Admin hệ thống thấy). Nút mở cùng hộp thoại *Xem trước* ở trên:
- Đơn **Điều chỉnh công** được xóa qua phiếu công gốc (ẩn cả phiếu lẫn đơn, giờ công không đổi).
  Đơn đang **chờ duyệt** phải duyệt/trả lại/thu hồi trước.
- Đơn khác (nghỉ phép, đi muộn/về sớm…) **đã duyệt** đang có hiệu lực: bấm **Vô hiệu lực** trước rồi
  mới **Xóa**, để công/phép không bị lệch.

## 3. Thùng rác

*Thiết lập › Quản trị dữ liệu › Thùng rác* (`/odoo/thung-rac`). Cột: loại, mã/tên, công ty, người
xóa, thời điểm, lý do, trạng thái, hành động. Lọc theo phân hệ, loại, thời gian, người xóa, công ty,
từ khóa; nhóm theo phân hệ/loại/người xóa.

- **Khôi phục** (một hoặc nhiều dòng): kiểm tra liên kết và trùng lặp trước; nếu một dòng không khôi
  phục được thì **cả lô không đổi** (không khôi phục nửa chừng). Không tự khôi phục tài khoản/quyền,
  không đặt lại phòng, không gửi lại lời mời lịch, không gọi tích hợp ngoài.
- **Xóa vĩnh viễn**: xem phụ thuộc → gõ chính xác `XÓA VĨNH VIỄN` → nhập lý do → **Xóa vĩnh viễn**.
  Phòng họp còn được dùng phải chọn **phòng thay thế**. Sau khi xóa, dòng chuyển trạng thái *Đã xóa
  vĩnh viễn* và không còn nút Khôi phục.
- Không có dọn thùng rác tự động.

## 4. Chấm công

- **Ẩn một dòng lịch sử chỉnh sửa** (Chuyển vào thùng rác) chỉ ẩn ghi chú hiển thị — **giờ công
  không đổi**.
- **Ghi chú quản trị** (Hành động → **Ghi chú quản trị (không đổi giờ công)**): thêm ghi chú có người/thời điểm; không đổi giờ.
- **Xóa vĩnh viễn bản đối chiếu đã duyệt**: hệ thống tự tạo bản mang hiệu lực (ghi rõ "Bảo toàn hiệu
  lực của … khi xóa vĩnh viễn") để kết quả ngày công giữ nguyên; nếu không giữ được → hủy toàn bộ.
- **Xóa công ngày** dùng hành động xóa ngày sẵn có; mục xuất hiện trong Thùng rác. **Khôi phục** mục
  này = **Hoàn tác công** (có xem trước; kỳ đã khóa cần quyền mở khóa kỳ). Đồng bộ ENTI không tự
  tạo lại ngày đã xóa.
- Khi ENTI đang đồng bộ cho công ty, thao tác bị từ chối với thông báo "đang được đồng bộ" — thử lại sau.

## 5. Nhật ký quản trị dữ liệu

*Thiết lập › Quản trị dữ liệu › Nhật ký quản trị dữ liệu*: mọi lần thực thi của tài khoản quản trị (thành công, không thay đổi, bị từ chối, lỗi) với
người thực hiện, cấp, thao tác, model, ID, số lượng, công ty, lý do, kết quả. Không sửa/xóa được.
Lần gọi trái phép từ tài khoản không có quyền bị từ chối và chỉ ghi cảnh báo vào log máy chủ
(không cho phép tài khoản thường ghi vào nhật ký quản trị).
