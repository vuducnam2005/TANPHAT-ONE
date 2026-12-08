# DATA-ADMIN-001 — Kiểm kê dữ liệu, ma trận quyền và cơ chế Thùng rác (`tp_data_admin`)

Phạm vi: các phân hệ **đã phát hành** theo `tp_branding/release_registry.py` (Nhân sự & chấm công,
Đơn từ, Thiết bị, Thông báo, Trợ lý AI, Việc cá nhân, Lịch & phòng họp, Quản trị kỹ thuật).
KH-KD, hợp đồng, báo cáo, biên bản họp chưa phát hành → ngoài phạm vi. Tài liệu này **không** khẳng
định đã phủ toàn hệ thống; phần chưa làm ghi ở mục 6.

## 1. Năng lực dùng để cấp quyền

- Chỉ **Admin hệ thống tối cao** (`supreme_admin`) và **Admin hệ thống** (`admin_level=system_admin`)
  qua năng lực chính thức `tp_admin_delegation` (`res.users._tp_is_system_admin`,
  `is_original_admin(env, company)`), kiểm lại **trên server ở mọi lần gọi** (preview, execute, mở
  wizard, xác nhận) và khóa dòng ủy quyền khi thực thi. Không dựa vào login, ID người dùng,
  `base.group_system`, context hay payload từ trình duyệt.
- Cấp `admin` (Admin nghiệp vụ), Trưởng phòng, HR, nhân viên: **không đổi** quyền cũ, không thấy
  menu/hành động mới; gọi RPC trực tiếp bị `AccessError` và được ghi nhật ký từ chối.
- Phạm vi công ty: chỉ công ty mà admin đang được ủy quyền quản trị; lô trộn nhiều công ty bị từ chối
  nếu thiếu quyền ở bất kỳ công ty nào.

## 2. Kiểm kê model và xử lý

| Phân hệ | Model | Chặn sẵn có (create/write/unlink) | Xử lý DATA-ADMIN-001 |
|---|---|---|---|
| Chấm công – Lịch sử chỉnh sửa/Đối chiếu | `tp.hr.attendance.correction` | Ghi/xóa chỉ qua luồng nội bộ (`internal()`), bản đã duyệt là **nguồn hiệu lực** của ngày công | Ẩn khỏi lịch sử (cờ `tp_history_hidden`, không xóa) · Khôi phục · Xóa vĩnh viễn có **bảo toàn hiệu lực** (mục 4) · Ghi chú quản trị (không đổi giờ công) |
| Chấm công – Ngày công | `tp.hr.attendance.day` (bảng tổng hợp, SQL/compute) | Chỉ đọc, tính lại từ nguồn | Không sửa trực tiếp. "Xóa" = dùng luồng có sẵn `tp_admin_delete_day` (tombstone `clear_day`, DEC-078); "Hoàn tác công" = vô hiệu tombstone + làm mới. Không có xóa vĩnh viễn |
| Chấm công – Nhật ký nguồn/đồng bộ | `tp.hr.attendance.log` | Chặn unlink | Ẩn/khôi phục/xóa vĩnh viễn (nhật ký thuần, không đổi kết quả) |
| Chấm công – Kết quả chọn nguồn | `tp.hr.attendance.resolution` | Chặn unlink | Chỉ bản **không phải mới nhất**; bản mới nhất bị chặn kèm hướng dẫn |
| Chấm công – Lịch sử nhập file | `tp.hr.attendance.batch` (+ tệp nguồn) | Chặn unlink | Ẩn hiển thị; xóa vĩnh viễn bị chặn nếu còn phiên công/kết quả tham chiếu; xóa tệp nguồn qua guard riêng, không xóa blob còn dùng |
| Đơn từ | `tp.request` | Chặn theo trạng thái | Chỉ đơn `draft/returned/withdrawn/rejected/invalidated`; đơn chờ duyệt/đã duyệt (đang ảnh hưởng công/phép) và đơn chiếu từ đối chiếu chấm công bị chặn kèm hướng dẫn dùng luồng Hủy/Thu hồi |
| Đơn từ – Lịch sử duyệt | `tp.request.history` | Chặn unlink | Ẩn/khôi phục/xóa vĩnh viễn (nhật ký) |
| Lịch | `calendar.event` | Native | Lưu trữ; chặn sự kiện lặp; khôi phục **không** tự đặt lại phòng hay gửi lại lời mời |
| Phòng họp | `tp.meeting.room` (danh mục) | Native | Lưu trữ; chặn khi còn lịch sắp tới đã xác nhận; xóa vĩnh viễn bắt buộc **chọn phòng thay thế** cùng công ty |
| Việc cá nhân | `project.task` (không thuộc dự án) | Native | Lưu trữ/khôi phục/xóa; chặn khi còn việc con hoặc chấm giờ |
| Nhân viên | `hr.employee` | HR-DELETE-010 (lưu trữ, xóa vĩnh viễn có xác thực lại mật khẩu, thu hồi thiết bị) | **Giữ luồng có sẵn**, không đưa vào Thùng rác chung |
| Thông báo | `tp.announcement` | Luồng Thu hồi | Giữ luồng Thu hồi có sẵn |
| Thiết bị | `tp.equipment*` | Luồng chuyển/hoàn tác | Giữ luồng có sẵn |
| Tài khoản & quyền | `res.users`, `res.groups`, `res.partner`, `res.company`, `hr.version`, `tp.admin.delegation*`, `ir.*` (ACL, rule, model, view, menu, config, cron, attachment), API key/passkey/identity check, `tp.data.admin.log` | — | **Cấm** trong cơ chế mới (`FORBIDDEN_MODELS`), kể cả khi gọi RPC tùy ý |

Bảng tổng hợp/SQL/computed (ngày công, tổng quan, báo cáo) không sửa trực tiếp: hành động trên
nguồn (đối chiếu, nhật ký, đơn) rồi hệ thống tự tính lại.

## 3. Ma trận quyền trước / sau

| Hành động | Admin tối cao | Admin hệ thống | Admin (nghiệp vụ) | Trưởng phòng / HR | Nhân viên |
|---|---|---|---|---|---|
| Thùng rác, Nhật ký quản trị dữ liệu | Trước: — · **Sau: có** | Trước: — · **Sau: có** | Không | Không | Không |
| Chuyển vào thùng rác / Khôi phục (model trong mục 2) | **Mới** | **Mới** | Không | Không | Không |
| Xóa vĩnh viễn (gõ `XÓA VĨNH VIỄN` + lý do) | **Mới** | **Mới** | Không | Không | Không |
| Ghi chú quản trị lịch sử chấm công | **Mới** | **Mới** | Không | Không | Không |
| Xóa công ngày / Hoàn tác công | Có (luồng cũ) + Hoàn tác mới | Có + Hoàn tác mới | Như cũ | Như cũ | Không |
| Quản lý tài khoản, cấp/thu quyền, mật khẩu, passkey, API key | Như cũ | Như cũ | Như cũ | Như cũ | Như cũ |
| CRUD metadata Odoo, ACL/rule, secret, DB/schema, file hệ thống, container/VM | Không qua cơ chế này | Không | Không | Không | Không |

## 4. Bảo toàn hiệu lực chấm công khi xóa lịch sử

- **Ghi chú hiển thị ≠ nguồn hiệu lực.** Nguồn hiệu lực của một ngày = bản đối chiếu **đã duyệt mới
  nhất** (`reviewed_at desc, id desc`), gồm cả tombstone `clear_day`, có ưu tiên hơn dữ liệu ENTI,
  phiên công (`sessions`) và cầu nối `tp.request`.
- **Ẩn/Chuyển vào thùng rác** một dòng lịch sử: chỉ bật cờ hiển thị; giờ công không đổi.
- **Ghi chú quản trị:** ghi `tp_admin_note` + người/thời điểm; không đổi giờ công, không giả mạo người duyệt.
- **Xóa vĩnh viễn bản đã duyệt:** trong một giao dịch, (1) khóa dòng + advisory lock công ty (từ chối
  nếu ENTI đang đồng bộ), (2) chụp "dấu vân tay" kết quả ngày (giờ vào/ra, công, trạng thái, phiên),
  (3) tạo **bản đối chiếu mang hiệu lực** (carrier) với cùng giá trị, `reviewed_at` giữ nguyên, người
  duyệt = admin thực hiện, lý do ghi rõ nguồn gốc, chuyển phiên công sang carrier, (4) xóa bản cũ
  + chứng cứ + đơn chiếu, (5) làm mới và so dấu vân tay — lệch là rollback toàn bộ.
- **ENTI không tạo lại ngày đã xóa:** projection ENTI tôn trọng tombstone/đối chiếu đã duyệt; test 10.
- **Hoàn tác công** là hành động riêng: có xem trước, kiểm tra kỳ khóa (cần quyền mở khóa kỳ), chỉ
  hoàn tác tombstone còn là bản mới nhất, khôi phục phiên đã bị thay thế, chiếu lại ENTI, ghi nhật ký.

## 5. Cơ chế chung

- Bảng `tp.data.trash` (một dòng / bản ghi đang trong thùng; chỉ mục duy nhất
  `(res_model,res_id) WHERE state='trashed'`): người/lúc/lý do xóa, ảnh hưởng, chi tiết, người khôi
  phục/xóa vĩnh viễn. Không sửa/xóa qua ORM ngoài dịch vụ (sentinel nội bộ).
- `tp.data.admin.log` bất biến: ai, cấp, thao tác, model/ID/số lượng, công ty, lý do, kết quả
  (ok/noop/denied/error), thông điệp; không ghi secret.
- Adapter riêng từng model (đăng ký tường minh), không monkey-patch `BaseModel`, không `sudo().unlink()`
  model tùy ý từ client. Xem trước trả số lượng, loại, phạm vi, ảnh hưởng, chặn và **digest**; thực
  thi kiểm digest (phát hiện thay đổi đồng thời), khóa `FOR UPDATE NOWAIT`, khóa đồng bộ ENTI, chống
  bấm đúp bằng `operation_key` (gọi lại trả kết quả cũ), tối đa 200 bản ghi / lô.
- Không có dọn dẹp tự động theo lịch; không xóa dữ liệu khi cài đặt/nâng cấp.

## 6. Chưa làm / giới hạn

- Nhân viên, Thông báo, Thiết bị: dùng luồng có sẵn, chưa hợp nhất vào Thùng rác chung.
- Chưa có nút "Thêm/Sửa" mới cho các bảng lịch sử bị chặn (thêm mới lịch sử là giả mạo nguồn; sửa
  chỉ cho phép qua Ghi chú quản trị). Thêm/sửa nghiệp vụ dùng form native sẵn có theo quyền cũ.
- Khôi phục không tự đặt lại phòng, không gửi lại lời mời lịch, không khôi phục tài khoản/quyền
  hay tích hợp ngoài.
