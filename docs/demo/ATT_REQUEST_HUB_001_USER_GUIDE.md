# Hướng dẫn sử dụng — Mục “Yêu cầu” trong Chấm công (TANPHAT ONE)

## 1. Cách truy cập

- Vào phân hệ **Chấm công** → chọn mục **Yêu cầu** trên thanh bên trái (đường dẫn `/app/cham-cong/yeu-cau`).
  - Các đường dẫn cũ (`/app/cham-cong/don-cua-toi`, `/app/cham-cong/can-duyet`, `/app/cham-cong/da-xu-ly`) vẫn tự động mở đúng tab tương ứng.
  - Trên mục **Yêu cầu** hiển thị **số đếm màu đỏ** nếu bạn có đơn đang chờ bạn phê duyệt hoặc đơn của bạn bị yêu cầu bổ sung.
- Bạn cũng có thể bấm nút **Tạo yêu cầu** ngay từ màn hình **Công của tôi** (hoặc ngay tại dòng của từng ngày công để tự điền sẵn ngày).

## 2. 8 loại yêu cầu chấm công đang hoạt động

Khi bấm **+ Tạo yêu cầu**, hệ thống hiển thị 3 nhóm rõ ràng:

1. **Nghỉ và thời gian làm việc**
   - **Xin nghỉ phép** (cả ngày, nửa sáng, nửa chiều hoặc nhiều ngày — tự loại ngày nghỉ tuần & ngày lễ công ty).
   - **Xin đi muộn** (chọn ngày và giờ dự kiến có mặt; tự tính số phút xin muộn theo ca).
   - **Xin về sớm** (chọn ngày và giờ dự kiến về; tự tính số phút xin về sớm theo ca).
2. **Bổ sung và điều chỉnh**
   - **Bổ sung chấm công** (chọn hình thức: Quên chấm vào / Quên chấm ra / Quên chấm cả hai).
   - **Điều chỉnh công** (đề nghị chỉnh giờ vào/ra đã ghi nhận sai lệch).
3. **Công tác và lịch làm**
   - **Công tác / Làm việc ngoài văn phòng** (chọn hình thức Công tác hoặc Làm việc ngoài VP, nhập địa điểm/tuyến, dự án nếu có).
   - **Đăng ký tăng ca** (chọn ngày và khung giờ tăng ca, nội dung công việc).
   - **Đổi ca / Làm bù** (đổi khung giờ ca trong ngày hoặc hoán đổi ngày làm việc sang ngày nghỉ/làm bù).

## 3. Quy tắc gửi và phê duyệt

- **Bắt buộc có Quản lý trực tiếp cho mọi cấp gửi đơn** (Nhân viên, Trưởng/phó phòng, Admin nghiệp vụ, Admin hệ thống, Admin tối cao).
  - Quản lý trực tiếp lấy tự động từ hồ sơ Nhân sự (`Người quản lý` trên hồ sơ nhân viên, dự phòng `Trưởng phòng` nếu hồ sơ chưa điền và người gửi không phải chính trưởng phòng).
  - Nếu hồ sơ chưa cấu hình Quản lý trực tiếp hợp lệ, hệ thống hiển thị cảnh báo rõ ở cuối biểu mẫu, **vẫn cho bấm “Lưu nháp”** và khóa nút **“Gửi yêu cầu”** cho đến khi Nhân sự / Admin hệ thống cập nhật Quản lý trực tiếp.
- **Tập người cùng nhận xử lý (duyệt 1 cấp ANY/OR):**
  - Đơn gửi đồng thời tới **Quản lý trực tiếp** + các **Admin hệ thống** + **Admin tối cao** (tự loại người gửi để không tự duyệt; Admin nghiệp vụ chỉ nhận nếu chính họ là Quản lý trực tiếp).
  - **Chỉ cần 1 người có quyền phê duyệt là đơn có hiệu lực ngay.** Những người còn lại tự động không cần xử lý tiếp và xem được kết quả ai đã duyệt lúc nào.

## 4. Cách theo dõi, thu hồi, sửa bổ sung và phê duyệt

- **Người gửi đơn (tab “Đơn của tôi”):**
  - Bấm vào dòng đơn để mở **Chi tiết yêu cầu** ngay trong màn hình Chấm công (giữ nguyên thanh bên và hỗ trợ `F5` / nút `Quay lại` của trình duyệt).
  - Khi đơn đang **Chờ duyệt**: có thể bấm **Thu hồi** (trừ khi kỳ công đã chốt).
  - Khi đơn ở trạng thái **Cần bổ sung** hoặc **Bản nháp**: bấm **Sửa & gửi** để chỉnh thông tin và gửi lại.
- **Người có quyền duyệt (tab “Cần tôi duyệt” & “Đã xử lý”):**
  - Chỉ hiển thị với Quản lý trực tiếp có nhân viên dưới quyền và Admin hệ thống / Admin tối cao.
  - Có thể xử lý trực tiếp trên dòng hoặc trong Chi tiết đơn: **Phê duyệt**, **Yêu cầu bổ sung** (bắt buộc nhập nội dung cần bổ sung), **Từ chối** (bắt buộc nhập lý do).
  - Riêng **Admin hệ thống / Admin tối cao** có nút chuyển **Giám sát toàn công ty** trong tab **Đã xử lý** và quyền **Vô hiệu lực** đơn đã duyệt (bắt buộc lý do) khi cần đính chính.

## 5. Tác động lên dữ liệu chấm công

- Trước khi được phê duyệt, đơn **không thay đổi** giờ công thực tế hay bảng công.
- Sau khi được phê duyệt:
  - **Nghỉ phép / Công tác / Làm ngoài VP:** ghi nhận căn cứ trên bảng công, giữ nguyên lịch sử máy chấm công (không tạo giờ vào/ra giả; nếu có quẹt thẻ trong ngày nghỉ phép sẽ hiện cảnh báo để rà soát).
  - **Đi muộn / Về sớm:** giữ nguyên giờ chấm máy thực tế, tách rõ số phút thực tế / được phép / vượt phạm vi.
  - **Bổ sung chấm công / Điều chỉnh công:** cập nhật phiên giờ công được duyệt vào bảng công, lưu dấu vết giờ gốc và được bảo vệ trước đồng bộ máy chấm công.
  - **Đăng ký tăng ca:** ghi nhận khung giờ được phép tăng ca và đối chiếu trung thực với giờ chấm công thực tế (chưa áp hệ số lương tự động).
  - **Đổi ca / Làm bù:** áp dụng riêng cho đúng nhân viên và đúng ngày đã duyệt (không sửa lịch làm chung công ty và không tính công 2 lần).
