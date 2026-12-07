# Hướng dẫn sử dụng — Phòng ảo trong Nhân sự & Đơn nghỉ phép / Đi muộn tích hợp Chấm công (`DEC-080`)

Tài liệu dành cho **Nhân sự (HR)**, **Quản lý trực tiếp**, **Admin hệ thống**, **Admin hệ thống tối cao** và **Nhân viên** trên **TANPHAT ONE**.

---

## 1. Phòng ảo trong Phân hệ Nhân sự (`TP HR`)

### 1.1. Phòng ảo là gì?
**Phòng ảo** là một **phòng ban chính thức của công ty** (cùng mô hình `hr.department`), có tên, đơn vị cấp trên (nếu có), Trưởng phòng, danh sách nhân viên và cơ cấu báo cáo giống hệt phòng ban thông thường. Phòng ảo **không phải** văn phòng cho thuê, phòng họp, nhóm chat hay công ty/CSDL tách rời, và **không đếm trùng** nhân sự.

### 1.2. Cách tạo và quản lý Phòng ảo (chỉ HR / Admin)
1. Vào **Nhân sự → Tổ chức → Phòng ban và đơn vị** (`/app/nhan-su/phong-ban`).
2. Bấm **+ Thêm phòng ban** (hoặc mở phòng ban sẵn có).
3. Tại trường **Loại phòng ban**, chọn:
   - **Thông thường** (mặc định).
   - **Phòng ảo** (hiển thị nhãn xanh `Phòng ảo` xuyên suốt danh sách, chi tiết, tổng quan, danh bạ và sơ đồ quản lý).
4. Khai báo **Người quản lý (Trưởng phòng)** và các trường khác như phòng ban bình thường, sau đó bấm **Lưu**.
5. **Điều chuyển nhân viên vào/ra Phòng ảo:** mở chi tiết nhân viên → dùng tác vụ chính thức **Đổi phòng / chức vụ** (wizard `tp.hr.role.wizard`). Khi nhân viên chuyển phòng hoặc đổi quản lý trực tiếp, mọi **đơn nghỉ phép / đi muộn đang chờ duyệt** sẽ tự động cập nhật người duyệt theo tuyến mới mà không bị kẹt ở quản lý cũ.
6. **Bộ lọc nhanh (`DEC-044`):** trên **Phòng ban và đơn vị**, **Danh sách nhân viên** và **Danh bạ nhân sự**, dùng ô lọc **Loại phòng ban** (`Tất cả` / `Thông thường` / `Phòng ảo`) để tách riêng phòng ảo hoặc xem gộp toàn công ty.

---

## 2. Gửi đơn xin nghỉ phép & xin đi muộn trực tiếp trong Chấm công

### 2.1. Vị trí thao tác
- Tại màn hình **Chấm công → Công của tôi** (`/app/cham-cong/cua-toi`): bấm trực tiếp nút **Xin nghỉ phép** hoặc **Xin đi muộn** trên thanh đầu trang (hoặc mở chi tiết một ngày công cụ thể và bấm tạo đơn cho đúng ngày đó).
- Tại nhóm menu mới **Yêu cầu chấm công** trên thanh bên Chấm công:
  - **Đơn của tôi** (`/app/cham-cong/don-cua-toi`): xem toàn bộ đơn xin nghỉ phép, xin đi muộn, điều chỉnh công của bản thân; lọc theo trạng thái (`Tất cả`, `Chờ duyệt`, `Đã duyệt`, `Cần bổ sung`, `Từ chối`, `Đã thu hồi / hủy`, `Bản nháp`), loại đơn, khoảng ngày và từ khóa.
  - **Cần tôi duyệt** (`/app/cham-cong/can-duyet`): chỉ hiển thị cho người có phạm vi phê duyệt (Quản lý trực tiếp, Admin hệ thống, Admin hệ thống tối cao). Nhân viên không có quyền duyệt sẽ không thấy mục này.
  - **Đã xử lý** (`/app/cham-cong/da-xu-ly`): lịch sử các đơn bạn đã xử lý hoặc cùng nhận xử lý. **Admin hệ thống** có thêm nút chuyển **Giám sát toàn công ty (Admin hệ thống)** để theo dõi toàn bộ đơn trong công ty.

### 2.2. Lập Đơn xin nghỉ phép
1. Bấm **Xin nghỉ phép**.
2. Kiểm tra phần thông tin tự động hiển thị đầu hộp thoại:
   - Họ tên, mã NV, phòng ban (có nhãn `Phòng ảo` nếu thuộc phòng ảo).
   - **Quản lý trực tiếp** (lấy từ hồ sơ nhân viên `parent_id`, dự phòng Trưởng phòng ban nếu hồ sơ chưa khai báo quản lý trực tiếp; có cảnh báo rõ nếu chưa cấu hình).
   - **Cơ chế duyệt:** `Chỉ cần 1 người duyệt là đủ` kèm danh sách người nhận xử lý đồng thời.
3. Chọn **Loại nghỉ phép** (`Nghỉ phép năm`, `Nghỉ ốm`, `Nghỉ việc riêng`, `Nghỉ không lương`, `Nghỉ chế độ / khác`), **Hình thức nghỉ** (`Cả ngày`, `Nửa ngày sáng`, `Nửa ngày chiều`), **Từ ngày**, **Đến ngày**.
   - Hệ thống tự động tính **số ngày làm việc** theo lịch công ty (loại trừ ngày nghỉ cuối tuần & ngày lễ công ty).
   - *Lưu ý nửa ngày:* chỉ gửi được khi công ty đã xác nhận khung giờ nghỉ trưa / ca sáng–chiều trong **Quy tắc công** (`tp.hr.attendance.rule`) hoặc lịch làm việc (`resource.calendar`). Nếu chưa cấu hình, hệ thống báo rõ và không tự đoán giờ nghỉ trưa.
   - *Lưu ý quỹ phép:* hệ thống thông báo rõ nếu chưa thiết lập quỹ số dư phép năm; không tự bịa số ngày phép còn lại.
4. Nhập **Lý do xin nghỉ** (bắt buộc), tùy chọn người bàn giao, ghi chú bàn giao và tệp đính kèm.
5. Bấm **Lưu nháp** (chưa gửi duyệt) hoặc **Gửi đơn**.

### 2.3. Lập Đơn xin đi muộn
1. Bấm **Xin đi muộn**.
2. Chọn **Ngày xin đi muộn** và **Giờ dự kiến có mặt** (định dạng 24 giờ `HH:MM`).
   - Hệ thống tự hiển thị **Giờ bắt đầu ca theo lịch** (nếu cùng ngày đã có đơn **nghỉ nửa ngày sáng đã duyệt**, mốc tính đi muộn tự dịch sang giờ bắt đầu ca chiều) và tự tính **Số phút xin đi muộn**.
   - Nhắc nhở quan trọng: **đơn xin đi muộn không thay thế việc chấm công thực tế**. Nếu không chấm công, ngày công vẫn giữ trạng thái vắng / chưa chấm công.
3. Nhập **Lý do xin đi muộn** (bắt buộc), đính kèm tệp nếu có, rồi bấm **Lưu nháp** hoặc **Gửi đơn**.

### 2.4. Thu hồi hoặc bổ sung đơn
- Khi đơn đang **Chờ duyệt** hoặc **Cần bổ sung**, người gửi có thể bấm **Thu hồi** (tại `Đơn của tôi` hoặc trong chi tiết ngày tại `Công của tôi`) hoặc bấm **Chi tiết** để bổ sung thông tin và gửi lại.
- Mọi đơn gửi từ Chấm công đều dùng chung **một bản ghi duy nhất (`tp.request`)** với phân hệ **Đề nghị phê duyệt** (`/app/de-nghi/ho-so/<id>`), không tạo đơn trùng.

---

## 3. Luồng phê duyệt một cấp (`Chỉ cần 1 người duyệt là đủ`)

1. Khi nhân viên gửi **Đơn xin nghỉ phép** hoặc **Đơn xin đi muộn**, hệ thống gửi đồng thời đến:
   - **Quản lý trực tiếp** của nhân viên;
   - Toàn bộ **Admin hệ thống** đang hiệu lực;
   - **Admin hệ thống tối cao**.
   *(Tự động loại trùng nếu cùng một người giữ nhiều vai trò; tự động loại người gửi để chống tự duyệt; **Admin nghiệp vụ thông thường** không nhận duyệt trừ khi chính họ là Quản lý trực tiếp của nhân viên đó).*
2. **Chỉ cần MỘT người** trong nhóm trên bấm **Duyệt**, **Từ chối** hoặc **Bổ sung**:
   - Nếu **Duyệt**: đơn chuyển ngay sang **Đã duyệt** và có hiệu lực tức thời trên **Công của tôi**, **Bảng chấm công**, **Tổng quan chấm công** và **Xuất Excel**.
   - Đơn tự động biến mất khỏi mục **Cần tôi duyệt** của tất cả những người còn lại.
   - Những người còn lại nhìn thấy rõ tại mục **Đã xử lý** và trong **Chi tiết đơn**: *"Đã được [Tên người duyệt] phê duyệt lúc [Thời gian]"* — không phải duyệt bước thứ hai.
   - Nếu hai người cùng mở hộp thoại duyệt một lúc, người thao tác sau nhận thông báo rõ ai đã duyệt trước đó và không ghi đè dữ liệu.

---

## 4. Tác động lên Chấm công & Kỳ công đã chốt

- **Nghỉ phép cả ngày đã duyệt:** ngày công hiển thị trạng thái **Nghỉ đã xác nhận**. Nếu máy chấm công ENTI vẫn ghi nhận giờ quẹt thẻ vào ngày nghỉ đã duyệt, hệ thống giữ nguyên giờ ENTI gốc và gắn cảnh báo xung đột để rà soát.
- **Nghỉ nửa ngày sáng đã duyệt + Đi muộn ca chiều:** mốc đi muộn tính từ giờ bắt đầu ca chiều thay vì 08:30.
- **Đơn xin đi muộn đã duyệt:**
  - Giữ nguyên tuyệt đối giờ vào/ra gốc từ máy chấm công ENTI.
  - Tách bạch rõ trên `Công của tôi`, `Bảng chấm công`, `Chi tiết nhân viên` và `Xuất Excel`:
    - **Đi muộn thực tế** (`late_actual`);
    - **Đi muộn có phép** (`late_excused = min(thực tế, số phút được duyệt)`);
    - **Đi muộn không phép / vượt phép** (`late_unexcused = max(0, thực tế - số phút được duyệt)`).
- **Vô hiệu lực đơn đã duyệt (chỉ Admin hệ thống):** khi cần hủy hiệu lực một đơn đã duyệt (có lý do bắt buộc), Admin hệ thống bấm **Vô hiệu lực**; hiệu lực trên bảng công và số phút có phép được hoàn tác ngay lập tức, vẫn giữ lịch sử kiểm toán.
- **Kỳ công đã chốt:** nhân viên không thể gửi mới và Quản lý trực tiếp không thể duyệt đơn rơi vào kỳ công đã chốt. Chỉ **Admin hệ thống** mới được xử lý bổ sung/vô hiệu lực trong kỳ đã chốt với **lý do bắt buộc**, giữ nguyên trạng thái `Đã chốt` của kỳ công và ghi nhật ký `period_amend`.
