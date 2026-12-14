# ENTI Windows — Tự khởi động trên PAC-PC

Thực hiện **09/12/2026, 17:24–17:35 giờ Việt Nam** theo yêu cầu người dùng không phải mở ENTI thủ công sau mỗi lần bật máy. Đây là thay đổi riêng tác vụ Windows của ENTI, không phải release Odoo.

## Nguyên nhân

- Ngoài cron trong Odoo/Docker còn có `D:\enti.vn\Enti.exe`, ứng dụng .NET Framework dùng SDK thiết bị và Firebird. Lượt kiểm tra 17:19 chưa bao phủ ứng dụng này.
- `config.cfg` có `runServerWithWindows=false`; trước thay đổi không có service/startup entry/scheduled task ENTI. ENTI và watchdog đều ở Session 1, mở thủ công.
- Launcher/watchdog chính hãng có cơ chế kiểm tra tiến trình và gọi `Enti.exe /hidestartup`. Đã kiểm metadata/IL, không chạy ứng dụng bằng reflection. Không chuyển ứng dụng/SDK Windows này sang Docker Linux.

## Cấu hình đã áp dụng

| Thuộc tính | Giá trị |
| --- | --- |
| Task | `\TPD-ENTI-Autostart` |
| Action | `D:\enti.vn\ServerWatchdog.exe` |
| Working directory | `D:\enti.vn` |
| Tài khoản | `PAC-PC\Admin` |
| Logon / Run level | S4U / Highest; không lưu mật khẩu, không yêu cầu phiên đăng nhập tương tác |
| Trigger | Khi Windows khởi động +30 giây; một time trigger lặp mỗi phút, không kết thúc |
| Nhiều lượt gọi | IgnoreNew: không tạo lượt thứ hai khi đang chạy |
| Thời hạn | PT0S: không tự dừng sau 72 giờ |
| Thử lại lỗi | 3 lần, cách một phút; time trigger tiếp tục thử nếu tác vụ đã dừng |
| Điều kiện | StartWhenAvailable; không chặn bởi pin hoặc việc chưa có mạng lúc khởi động |

Không sửa binary, file cấu hình, credential, thông tin thiết bị hoặc nội dung database hãng. Cờ autorun của hãng được giữ nguyên để không bật thêm đường khởi động thứ hai. Không mở trình duyệt bằng tác vụ.

## Backup và bằng chứng

- Backup: `C:\ProgramData\TPD-ENTI\backups\20261209T173145`, ACL chỉ SYSTEM/Administrators.
- Có cấu hình trước, log trước và `DB.FDB.offline-before` **24.350.720 byte**, sao chép khi ENTI dừng, trước lần khởi động nền.
- `TPD-ENTI-Autostart.enabled.xml` là export tác vụ đã bật, không chứa mật khẩu Windows hoặc credential ENTI.
- Đã chuẩn bị tác vụ recovery Interactive tạm, không trigger, trước kiểm tra; sau khi thành công đã gỡ riêng tác vụ tạm.
- Chỉ dừng đúng tiến trình hãng theo PID/path. Khởi động đầu qua tác vụ S4U khỏe sau **4,42 giây**: watchdog PID 1812, ENTI PID 15264, cả hai **Session 0**.
- Thử dừng riêng ENTI: watchdog giữ nguyên, ENTI tự tạo lại PID 16080 trong Session 0, khỏe sau **6,27 giây**.
- Gọi task lần nữa trong khi chạy: PID không đổi, vẫn một ENTI và một watchdog.
- Lượt gọi mới bị IgnoreNew từ chối có thể để LastTaskResult `0x800710E0`; trong kiểm tra tác vụ hiện hữu vẫn Running, PID giữ nguyên, health 200. Phải đối chiếu State/process/health, không dùng riêng mã lượt gọi bị từ chối để kết luận app dừng.
- Lúc **17:35:24**: ENTI local health **200**, public TPD health **200**, release Odoo vẫn `9cf6c8e3`. Nguồn ENTI ready/live, thành công lúc **17:35:18**, chưa phát sinh lỗi mới sau 17:07:52. Hash `config.cfg` trước/sau giống nhau.

## Kiểm tra và rollback

```powershell
Get-ScheduledTask -TaskName 'TPD-ENTI-Autostart'
Get-ScheduledTaskInfo -TaskName 'TPD-ENTI-Autostart'
Get-CimInstance Win32_Process |
    Where-Object { $_.Name -in @('Enti.exe', 'ServerWatchdog.exe') } |
    Select-Object Name, ProcessId, SessionId, ExecutablePath
Invoke-WebRequest 'http://127.0.0.1:8081/api/healthz' -UseBasicParsing
```

Mong đợi task Running, mỗi executable đúng một tiến trình Session 0, health 200, `last_success_at` trong TPD tiếp tục tăng. Nếu hãng đổi đường dẫn/cổng thì cập nhật cấu hình kiểm tra tương ứng.

Để bỏ tự khởi động cho lần bật máy sau: `Disable-ScheduledTask -TaskName 'TPD-ENTI-Autostart'`. Lệnh này không dừng ứng dụng hiện đang chạy. Không restore Firebird chỉ để rollback tác vụ: có thể mất phát sinh sau backup. Nếu cần chuyển lại phiên tương tác, thực hiện riêng việc dừng đúng watchdog/ENTI và mở launcher hãng; không chạy hai watchdog đồng thời.

## Giới hạn và bảo vệ hệ thống

- Chưa reboot, đăng xuất Windows, thử mất điện hoặc tạo một lượt chấm máy mới. Đã kiểm chứng chạy nền S4U thực tế ở Session 0 và API/cron TPD sau chuyển; không gọi đó là thử sau reboot.
- Tác vụ giải quyết ENTI Windows. Docker Desktop vẫn khởi động theo đăng nhập Windows; chưa thay đổi cơ chế đó. Muốn toàn bộ TPD lên trước mọi đăng nhập sau reboot phải xử lý Docker riêng theo quy định bảo vệ host.
- Không bảo đảm điện/mạng/API ngoài luôn sẵn sàng; vẫn cần retry/reconnect của hãng và Odoo.
- VM `admin` Running trước/sau, RAM 6 GiB, uptime tăng 01:50:23 → 02:01:13. Không reboot PAC-PC, sửa VM/Hyper-V/WSL/Docker Desktop/mạng/firewall hoặc tài nguyên VPS. Container TPD/DEV/9router/retail không bị restart. Không đóng checkpoint hoặc release WIP HR/Request ngoài phạm vi.
