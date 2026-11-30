# Runbook triển khai & rollback — REQ-ROUTE-001 (DEC-066)

Phạm vi: `custom_addons/tp_request` **20.0.2.1.0** (tuyến quản lý, chọn admin nhận xử lý,
Admin hệ thống luôn nhận, migration `20.0.2.1.0/post-migrate.py`) và asset tĩnh
`custom_addons/tp_web_home` (logo/chữ TANPHAT ONE về Trang chủ — không đổi version, không cần
upgrade DB). Môi trường: PC server `192.168.1.73`, `C:\Projects\TANPHAT-ONE`, container `tp-odoo`
+ `tp-postgres`, DB `tp_tanphat_dev`, public `https://tpone.tadic.vn`. Không chạm `tp-tunnel`,
DNS hoặc domain. Không đưa thư mục `tests/` lên server.

## 1. Trước triển khai

1. Xác minh baseline: hash các tệp `tp_request`/`tp_web_home` sẽ thay trên server khớp bản đã
   deploy trước (`ca0f4c1f`); module `tp_request` đang `20.0.2.0.3 installed`.
2. Kiểm kê chỉ đọc phiếu đang chờ: `SELECT code, handler_kind, approval_state, current_step_id`
   và quy tắc bước hiện tại. Phiếu điều chỉnh công (DEC-061) không bị migration chạm.
3. Backup trong `C:\TANPHAT-backups\req-route001\<timestamp>\`: `pg_dump -Fc` + `pg_restore --list`
   (đếm TOC, SHA256), tar nguồn `custom_addons/tp_request` + `custom_addons/tp_web_home` hiện có,
   snapshot đếm (nhân viên, user, request, step, history, loại yêu cầu, version module).

## 2. Triển khai

1. Giải nén gói phát hành tạo bằng `git archive` từ commit đã push (chỉ tệp trong phạm vi, không
   `tests/`), kiểm SHA256 từng tệp sau giải nén.
2. Đóng dấu `LastWriteTime` = thời điểm triển khai cho static của `tp_request` và `tp_web_home`
   (Odoo tính URL bundle theo mtime).
3. `docker exec -w /workspace tp-odoo python3 odoo-bin -c /workspace/docker.odoo.conf -d tp_tanphat_dev -u tp_request --without-demo=True --no-http --stop-after-init --max-cron-threads=0`
   → yêu cầu `rc=0`, `0` dòng ERROR/CRITICAL; đọc log `REQ-ROUTE-001 inventory before / types
   aligned / rerouted / waiting ...`.
4. Chỉ `docker restart tp-odoo`; chờ `/web/health` 200; prewarm `web.assets_web`.
5. Snapshot sau triển khai: số request/history không giảm; chỉ thay đổi dự kiến là bước của 4 loại
   mặc định (Cấp/Đổi/Sửa thiết bị, Hỗ trợ IT) chuyển `admin_group` → `department_manager` nếu
   loại chưa bị tùy chỉnh.

## 3. Kiểm sau triển khai (public)

- Bundle mới đúng nội dung (`tp_req_admin_picker`, `onTpBrandClick` trong JS phục vụ thật).
- `/app/de-nghi/cua-toi`, `/app/de-nghi/can-duyet`, `/app/de-nghi/theo-doi` không lỗi; form tạo
  hiện “Người duyệt” / “Admin hệ thống — Tự động nhận”; logo/chữ về `/app/trang-chu`.
- Không tạo phiếu giả, không đổi quyền người thật để thử trên server.

## 4. Rollback

1. `docker stop tp-odoo`.
2. Khôi phục nguồn: `tar -xzf <backup>\source-pre.tar.gz -C C:\Projects\TANPHAT-ONE` (xóa thư mục
   mới `tp_request/static/src/route`, `tp_request/migrations/20.0.2.1.0`,
   `tp_web_home/static/src/home/brand_home_link.js` nếu có).
3. Khôi phục DB: `pg_restore --clean --if-exists -U tp_odoo -d tp_tanphat_dev` từ
   `tp_tanphat_dev.dump` của lần backup này (mất mọi phiếu tạo sau mốc backup — chỉ làm khi lỗi
   nghiêm trọng và đã báo người dùng).
4. `docker start tp-odoo`, kiểm `/web/health` và `/app/de-nghi/cua-toi`.

Rollback chỉ mã (giữ dữ liệu): khôi phục nguồn và chạy lại `-u tp_request` với nguồn cũ không đảo
ngược migration; các bước `selected_admin/system_admin` và cờ `route_needs_review` sẽ hiển thị như
quy tắc lạ trên mã cũ. Vì vậy ưu tiên sửa tiến (fix-forward) nếu DB đã có phiếu mới.

## 5. Biên bản phát hành 30/11/2026 — CHG-20261130-002

Bản `dcfffb03` đã push và triển khai; backup `C:\TANPHAT-backups\req-route001\20261130T104159`, dump 10.318.216 bytes, SHA256 `49493ce64c37feb0f843a806aa82cc1b7020ea56b8893502df4ec7d4ef54e429`, TOC 17.689 dòng; nguồn cũ `source-pre.tar.gz`. Release 29/29 SHA256; `-u tp_request` rc=0/0 ERROR, chỉ restart `tp-odoo`. Module mới 20.0.2.1.0; invariant dữ liệu không đổi; chỉ 4 rule loại mặc định đổi theo DEC-066.

Lưu ý prewarm: `parse_config(..., setup_logging=False)` tránh DeprecationWarning. PowerShell 5 có thể biến stderr native thành NativeCommandError dù tiến trình còn chạy; bắt stdout/stderr riêng, kiểm exit code thật. Nếu sinh bundle ngoài HTTP gặp SerializationFailure do web worker cùng dọn asset, không chạy lại migration, không xóa attachment bằng SQL. Kiểm các bundle live hiện tại trước; bản phát hành này đã có JS `/web/assets/bf35eb7/web.assets_web.min.js` và CSS `/web/assets/52263c1/web.assets_web.min.css`, cùng HTTP 200/đủ marker mới. Đã thu post snapshot bằng `.local/req-route001/capture_post_snapshot.ps1` và kiểm HTTP/ORM qua `.local/req-route001/verify_deployed_readonly.py`.

Giữ giới hạn kiểm public: HTTP/assets + ORM server theo 4 vai trò đã kiểm; không gửi/duyệt phiếu thật hoặc tạo phiên đăng nhập cạnh tranh. Hồ sơ chi tiết `.local/req-route001/deployment-receipt.json`. Tài liệu receipt đồng bộ riêng sau commit; không cần restart/upgrade Odoo thêm.
