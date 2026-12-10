# ATT-BOARD-CSS-001 — Khôi phục định dạng Bảng chấm công

Yêu cầu trực tiếp ngày `10/12/2026`: hoàn tất gói 5 hạng mục trước, sau đó kiểm tra và sửa giao diện `/app/cham-cong/bang-cong` theo ảnh người dùng. Gói trước đã phát hành tại `rel-20261210-003`; hạng mục này là sửa lỗi riêng, không mở tính năng chấm công mới.

## Nguyên nhân và phạm vi

- ATT-PRUNE-001 đã xóa `static/src/matrix/matrix.scss` cùng asset khi gỡ màn hình cũ. `board.xml` vẫn dùng các class grid/wrapper/nút tên được định nghĩa trong stylesheet đó, nên thanh lọc còn style nhưng bảng trở thành HTML không định dạng.
- Bản `tp_hr_attendance 20.0.5.2.1` thêm `board/board.scss` cho phần bảng đang dùng, đăng ký trước `attendance.scss`. Scope `:where(.o_tp_att_board)` giữ style trong đúng màn hình và để các màu nghỉ/ghi chú đã duyệt hiện có tiếp tục có ưu tiên.
- Khôi phục viền, header hai tầng, nhóm phòng ban, tên không có viền button mặc định, cột STT/mã/tên ghim với chiều rộng/offset nhất quán, cuộn nội bộ và bỏ ghim cột trên mobile. Không đưa lại UI/model matrix/compare đã gỡ.
- Không đổi XML/JS của bảng, model, API, quyền, domain/filter/count/pager, công thức công hoặc xuất Excel. Không có migration dữ liệu/schema cho bản `20.0.5.2.1`.

## Kiểm chứng thực chạy

- Sass compile standalone: `BOARD_SCSS_COMPILE_OK 5860`; Node syntax check đạt.
- Nâng module trên DB test chuẩn `tp_tanphat_test`: exit `0`. Chỉ một tác vụ ghi test; kiểm trước không có client test active khác hoặc listener 18079. Không tạo database theo task.
- Dùng actor HR QA riêng trên test, cùng 69 dòng để so sánh. Baseline dùng asset list thiếu stylesheet (tái hiện trạng thái lỗi), test thất bại đúng `ATTENDANCE_TABLE_STYLE_MISSING: internal scrollport`: overflow `visible`, border `0px`, header `static`, border nút tên `2px`.
- Sau đăng ký stylesheet, chạy `scripts/tests/test_attendance_board_styles.cjs` trên Microsoft Edge headless (Chromium được gói với Playwright chưa có binary ở máy, tái sử dụng Edge đã cài): **12/12 ca đạt**, 1440/1920/768/390 × Ngày/Tuần/Tháng. Mỗi ca vẫn 69 dòng, `overflow=auto`, grid border `1px`, date header sticky, border nút tên `0px`, cột tên sticky trên desktop / static trên mobile, overlap `0`, document overflow `0`, pageerror `0`; kiểm cuộn ngang khi bảng rộng hơn khung.
- Ảnh đã xem trực tiếp: desktop trước/sau và mobile; ảnh sau chờ animation hoàn tất. Artifact nằm ở `.local/att-board-css-001/before/` và `after/` trong worktree, không đưa ảnh/dữ liệu HR hoặc credentials vào Git.
- Tài khoản QA chỉ được tạo trong DB test và đã vô hiệu hóa sau kiểm; HTTP test do phiên này mở đã dừng. Không thay mật khẩu/quyền của tài khoản thật, không viết fixture vào Production hoặc DEV.
- Test read-only nhận `TP_ATT_BOARD_LOGIN_FILE` trỏ JSON private (db/login/password) và chỉ chấp nhận DB `tp_tanphat_test`; có thể đặt `TP_PLAYWRIGHT_MODULE` khi chạy ở worktree chưa có node_modules, `TP_ATT_BOARD_OUTPUT` cho artifact riêng.

## Coverage và giới hạn

- Inventory [ATT-SHEET01](../ui/TP_TABLE_FILTER_INVENTORY.md) giữ tiêu chí, backend scope/count/pager/export cũ; N/A bộ lọc mới vì đây chỉ là sửa stylesheet. Không thêm form lưu nên quy tắc validation backend/InlineErrors giữ nguyên.
- Không chạy lại suite nghiệp vụ/model hoặc bộ React legacy vì không đổi logic đó. Chưa thử trên thiết bị di động vật lý hoặc làm lại UAT đầy đủ filter/export; viewport/mobile ở đây là kiểm tra kỹ thuật.
- Phát hành DEV/Production còn là bước kế tiếp của CHG-20261210-009; chỉ ghi hoàn tất sau khi kiểm đúng SHA, bundle công khai, dữ liệu và trạng thái VPS/router theo runbook.

## Phát hành `rel-20261210-004` (CHG-20261210-010)

- DEV `51c90c80` (`127.0.0.1:8079`, `dev-review`); Production `97bef045` — health `200`, `X-TP-Env: production`.
- Backup `C:\TANPHAT-backups\prod-env\20261210T174646` (dump SHA-256 `E664C356…B90B6D`, filestore `331DA781…9CF95E`); image rollback `tanphat-one-prod:rel-20261210-003` giữ nguyên. Không có migration ở bản này: rollback ứng dụng bằng `TP_RELEASE_TAG=rel-20261210-003`.
- Bundle công khai `web.assets_web.min.css` (`d1bcf05`, tạo sau nâng cấp) `200`, 47 quy tắc `.o_tp_att_board`: khung `overflow: auto`, lưới viền `1px`, header/cột ghim.
- Dữ liệu, log, đồng bộ và hạ tầng: xem CHG-20261210-010 trong [trạng thái dự án](../PROJECT_STATUS.md).
- Còn lại: nghiệm thu bằng mắt `/app/cham-cong/bang-cong` trên tài khoản thật (`Ctrl+F5`), vì phiên kiểm không có đăng nhập TPD.
