# Nghiệm thu REQ-ROUTE-001 — Tuyến yêu cầu theo cấp quản lý, chọn Admin nhận xử lý, logo về Trang chủ

Quyết định: [DEC-066](../DECISIONS.md). Runbook: [triển khai & rollback](../../ops/runbooks/REQ_ROUTE_001_DEPLOY_AND_ROLLBACK.md).
Module: `tp_request` 20.0.2.1.0 (backend + OWL), `tp_web_home` (asset tĩnh, không đổi version).

## 1. Luồng trước / sau

| | Trước | Sau |
| --- | --- | --- |
| Cấp/Đổi/Sửa thiết bị, Hỗ trợ IT | Gửi thẳng **toàn bộ** Admin gốc + Admin ủy quyền (`live_admin_users`) | Trưởng phòng duyệt; có thể **Chuyển lên admin** cho admin được chọn; Kho/IT thực hiện sau duyệt như cũ |
| Nghỉ phép, Công tác | Trưởng phòng (`manager_id`); trưởng phòng tự gửi bị chặn “tự duyệt” | Trưởng phòng (đối chiếu `manager_id` + bổ nhiệm Trưởng phòng); trưởng phòng tự gửi → chọn admin |
| Mua thiết bị, Tạm ứng/Thanh toán | Trưởng phòng → **toàn bộ** admin | Trưởng phòng → admin do trưởng phòng **chọn khi duyệt** (hoặc Admin hệ thống) |
| Điều chỉnh công | Admin gốc + ủy quyền (DEC-061) | Giữ nguyên DEC-061 (quy định chuyên biệt, hiển thị rõ trên form) |
| Thiếu trưởng phòng | Chặn, không có lối đi | Báo rõ phòng nào thiếu gì, giữ dữ liệu; người gửi có thể chủ động “Gửi admin hệ thống xử lý” |
| Admin hệ thống | Nhận vì nằm trong “toàn bộ admin” | Luôn nhận khi gửi / chuyển lên admin / có kết quả; có Giám sát toàn hệ thống, Cần can thiệp, can thiệp có lý do |
| Logo TANPHAT ONE | Không bấm được | Logo + chữ là một liên kết “Về Trang chủ TANPHAT ONE” → `/app/trang-chu` |

## 2. Quyền xem / nhận / xử lý

Xem bảng vai trò trong [kiến thức nghiệp vụ Request §5.1](../architecture/TP_BASE_REQUEST_BUSINESS_KNOWLEDGE.md).
Quyền xem toàn hệ thống của admin ủy quyền (DEC-053) giữ nguyên; quyền xử lý chỉ phát sinh khi được chọn.

## 3. Phiếu đang chờ / dữ liệu cũ

- Server trước triển khai: 5 phiếu, 1 phiếu đang chờ là **Điều chỉnh công** (DEC-061, không chuyển tuyến); 0 phiếu đang chờ ở tuyến “toàn bộ admin” khác → migration không chuyển tuyến phiếu nào trên server.
- Migration idempotent: phiếu chờ ở tuyến cũ (nếu có) → Admin hệ thống điều phối, cờ “Cần xác nhận tuyến”, lịch sử `reroute`, không gửi lại thông báo; không tự chọn admin ủy quyền.
- Phiếu đã kết thúc giữ nguyên kết quả, người duyệt, thời điểm, lịch sử, liên kết.

## 4. Kết quả kiểm chứng

Nhãn: **AUTO** = Odoo test tự động trên DB test local `tp_tanphat_test` (giao dịch rollback);
**BROWSER** = trình duyệt local trên DB test với dữ liệu giả lập; **PUBLIC** = `https://tpone.tadic.vn` chỉ đọc;
**SOURCE** = đọc mã; **CHƯA** = chưa chạy.

| # | Ca | Kết quả | Bằng chứng |
| --- | --- | --- | --- |
| 1 | Nhân viên gửi → trưởng phòng nhận, Admin hệ thống nhận, admin ủy quyền chưa chọn không nhận | PASS (AUTO) | `test_01_employee_goes_to_head_and_system_admin_monitors` |
| 2 | Phó phòng đi trưởng phòng, không tự duyệt | PASS (AUTO) | `test_02_deputy_*` |
| 3 | Trưởng phòng duyệt → kết quả đúng, không thêm bước admin | PASS (AUTO) | `test_03_*`; `test_11_12_13` thiết bị |
| 4 | Trưởng phòng chuyển phiếu Doanh cho Nam | PASS (AUTO) | `test_04_head_forwards_to_nam_only`; `test_06_17` |
| 5 | Trưởng phòng tự gửi chọn Thuận | PASS (AUTO) | `test_05_head_self_submits_choosing_thuan` |
| 6 | Chọn nhiều admin → một quyết định | PASS (AUTO) | `test_06_many_admins_one_decision` |
| 7 | Admin ủy quyền không được chọn không xử lý qua UI/RPC | PASS (AUTO) | `test_07_*` (approve/return/reject/intervene/escalate/transfer + quyền chi tiết) |
| 8 | Admin hệ thống thấy phiếu chờ trưởng phòng, can thiệp có lịch sử, không trùng | PASS (AUTO) | `test_08_*` |
| 9 | Chống tự duyệt, kể cả trưởng phòng kiêm admin | PASS (AUTO) | `test_09_*`, `test_05_07_08_09_18` |
| 10 | Thu hồi grant người nhận → mất quyền ngay, cảnh báo Admin hệ thống, chuyển giao | PASS (AUTO) | `test_10_*`, `test_06_17_*` |
| 11 | Thiếu / xung đột trưởng phòng → không chọn ngẫu nhiên | PASS (AUTO) | `test_11_*`, `test_11b_*`, `test_01_02_03` |
| 12 | Hai người thao tác gần nhau → một kết quả | PASS (AUTO, tuần tự với version cũ) | `test_12_*`, `test_06_*`; khóa `FOR UPDATE NOWAIT` hiện có |
| 13 | Giả mạo requester/department/approvers/state/choice qua RPC | PASS (AUTO) | `test_13_rpc_spoofing_is_refused` |
| 14 | Thu hồi/gửi lại đúng tuyến, đóng việc chờ cũ, không nhân bước | PASS (AUTO) | `test_14_*` |
| 15 | Counter & “Chờ tôi duyệt” | PASS (AUTO) | `test_01` (to_approve head=1, admin=0), `test_10` (intervene) |
| 16 | Bridge chấm công/thiết bị nhất quán | PASS (AUTO) | `test_16_attendance_*`, `test_10_attendance_*`, `test_11_12_13_equipment_*` |
| 17 | Dữ liệu cũ: không mất lịch sử, không chuyển sai người | PASS (AUTO) | `test_17_migration_*`; log migration DB test |
| 18–20 | Logo / form chưa lưu / mobile, F5, Back, public | Xem §5 | |

## 5. Kiểm trình duyệt và public

Cập nhật trong lượt triển khai — xem mục “Kiểm chứng” của CHG-20261130-001 trong
[PROJECT_STATUS](../PROJECT_STATUS.md); ảnh lưu ngoài Git tại `.local/req-route001/evidence/`.
