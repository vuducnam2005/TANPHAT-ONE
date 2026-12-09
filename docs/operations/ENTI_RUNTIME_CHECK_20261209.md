# ENTI — Kiểm tra runtime trên PAC-PC ngày 09/12/2026

> **Bổ sung sau khi người dùng làm rõ:** lượt kiểm tra dưới đây chỉ xác minh tầng TPD/Odoo trong Docker, chưa bao phủ ứng dụng ENTI Windows. Sau đó phát hiện `D:\enti.vn\Enti.exe` cần chạy riêng và đã cấu hình tự khởi động S4U; xem [biên bản 17:24–17:35](ENTI_WINDOWS_AUTOSTART_20261209.md). Giới hạn khởi động Docker trước đăng nhập vẫn còn riêng biệt.

Phạm vi: kiểm tra chỉ đọc lúc **17:16–17:19 giờ Việt Nam**. Không thay đổi cấu hình, credential, dữ liệu nghiệp vụ, container hoặc dịch vụ host. Không reboot để thử tự khởi động.

## Kết quả thực tế

- SSH `server-pc` trả hostname `PAC-PC`.
- Production `tp-prod-odoo` chạy image `tanphat-one-prod:rel-20261209-003`, SHA `9cf6c8e3`; health tại origin và `https://tpdholding.vn/web/health` đều `200`, environment `production`.
- Client trong image gọi trực tiếp `https://enti.vn`. Credential tồn tại trong secrets của production được mount vào container; chỉ kiểm tra tình trạng có/không, không in hoặc sao chép giá trị.
- Nguồn ENTI id 3: `ready`, `live_enabled=true`; cron id 32 active, interval một phút, `failure_count=0`. Bên trong mỗi lượt cron có vòng đọc nhanh; log 17:15–17:17 cho thấy khoảng cách khoảng 5,25 giây giữa các lần đọc thành công.
- 39 nhân viên ENTI đều đã ghép; ngày 09/12 có 39 bản ghi nguồn, 29 có giờ vào và 14 có giờ ra tại thời điểm quan sát. Đây là snapshot, không phải số liệu cố định.
- `last_success_at` tiến từ 17:17:32 đến 17:19:02 khi kiểm tra, chứng minh đồng bộ tự chạy; không bấm đồng bộ tay hoặc mở phiên trình duyệt để kích hoạt.
- Các lỗi gần nhất lúc 16:14:55, 16:30:59, 16:47:07, 17:03:15 và 17:07:52 có thông báo “Máy chủ ENTI phản hồi lỗi HTTP 502”. Sau đó có lượt thủ công thành công lúc 17:09:16 và các lượt tự động thành công. Không suy diễn nguyên nhân sâu bên trong hạ tầng ENTI từ mã HTTP này.
- `tp-prod-odoo`, `tp-postgres` và `tp-dev-odoo` có restart policy `unless-stopped`. Chính sách này phục hồi container khi Docker daemon hoạt động; không khởi động Docker daemon thay Windows.
- DEV vẫn neutralized: không có nguồn ENTI live, `database.is_neutralized=True`, `tp_hr_attendance.enti_neutralized=True`.

## Giới hạn vận hành

- `127.0.0.1:8069` là origin nội bộ trên PAC-PC để Cloudflare chuyển tiếp tới Docker, không phải laptop người dùng. Luồng đồng bộ hiện tại không đòi hỏi mở tab localhost.
- Tác vụ `RunDocker` hiện dùng trigger đăng nhập (`MSFT_TaskLogonTrigger`) và tài khoản tương tác `Admin`. Sau reboot, không được cam kết Docker tự chạy trước khi có phiên đăng nhập Windows.
- Chưa thử đăng xuất Windows, reboot, kill Docker hoặc ngắt mạng; không coi việc kiểm tra cấu hình là kiểm thử thực tế các tình huống này.
- ENTI/mạng ngoài có thể gián đoạn; chạy Docker không bảo đảm nguồn ENTI luôn trả dữ liệu. Ứng dụng hiện có retry/backoff và đã có các lượt thành công sau lỗi.
- Nếu cần phục hồi tự động trước đăng nhập sau mất điện/reboot, phải thiết kế và được cho phép riêng thay đổi cơ chế runtime/khởi động cấp host. Không tự sửa Windows auto-login, credential, Hyper-V, mạng hoặc dịch vụ Docker dùng chung trong lượt kiểm tra này.

## Bảo vệ hệ thống

- VM `admin` Running cả trước và sau, RAM giữ nguyên 6 GiB; uptime tăng khoảng 3 phút. Không thao tác bên trong VM, tài nguyên hoặc file VM.
- Ổ C còn khoảng 28,43 GiB và RAM vật lý trống khoảng 14,07 GiB khi kết thúc; không build hoặc backup phát sinh thêm.
- Không restart Odoo, Docker Desktop, WSL, Cloudflared, 9router hoặc các container `retail_ai_*`.
- Chỉ ghi biên bản và cập nhật PROJECT_STATUS; không cần release ứng dụng cho kiểm tra chỉ đọc. Checkpoint/WIP của batch đang mở được giữ nguyên, không chạy `finish` thay công việc chưa nghiệm thu.
