# AI-FLOATING-001 — Trợ lý AI dạng icon nổi kéo thả (thiết kế & nghiệm thu)

Hành vi người dùng đã chốt: **“Bấm mở thì icon trở về góc mặc định, popup ở phía trên.”**
Phạm vi chỉ là lớp giao diện (launcher, kéo thả, vị trí popup, bố cục). Kết nối AI, model/cấu hình/
credential, quyền, công cụ truy vấn, lịch sử, trích dẫn, bản xem trước đề nghị và Markdown an toàn giữ
nguyên; không có backend/chatbot thứ hai; không thêm lại câu hỏi gợi ý.

## 1. File chính

| File | Vai trò |
| --- | --- |
| `tp_enterprise_ops/static/src/ai/ai_assistant_service.js` | Service `tp_ai_assistant` (duy nhất): máy trạng thái `collapsed / dragging / returning / open`, **một nguồn vị trí** `state.launcher`, chống bootstrap trùng, giữ hội thoại/draft/lượt đang chờ khi chuyển trang |
| `tp_enterprise_ops/static/src/ai/ai_launcher_geometry.js` | Luật thuần: ngưỡng drag 7px, kẹp viewport (visualViewport), đọc vị trí lưu, kích thước 58/50px, khoảng cách dock 24/14px |
| `tp_enterprise_ops/static/src/ai/ai_drawer.js / .xml / .scss` | `TpAiAssistantDrawer` (main_components, 1 lần): icon logo nổi + popup không modal neo trên icon; khung chat dùng lại `TpAiChatPanel` (bản `is-floating` gọn) |
| `scripts/tests/test_ai_launcher_geometry.mjs` | Test Node cho luật thuần |

## 2. Hành vi

1. **Collapsed:** icon logo công ty (`tp_web_home/static/img/brand/tp_logo_mark.png`, nền sáng, badge “AI”)
   ở góc phải dưới (desktop 24px, mobile 14px + safe-area + bàn phím ảo). Tooltip “Trợ lý AI TANPHAT ONE /
   Kéo để di chuyển” (hover/focus).
2. **Kéo:** Pointer Events + pointer capture chỉ trên icon (`touch-action: none` riêng icon, không phủ lớp
   trong suốt, không khóa cuộn trang). < 7px = click; vượt ngưỡng = drag; click phát sinh sau drag bị chặn.
   Không gọi RPC/ghi DB theo từng `pointermove`. Thả → icon ở đúng chỗ thả, chat không tự mở. Kéo khi
   popup đang mở → popup thu gọn, giữ hội thoại và câu đang nhập; thả không tự mở lại.
3. **Bấm mở:** click (chuột, Enter, Space, nút “Trợ lý AI” ở HR/Chấm công) → `returning`: icon chuyển về
   dock (FLIP 220ms bằng Web Animations, một promise duy nhất), xong mới `open` và popup hiện ngay phía trên
   icon. Bấm liên tục khi đang về dock không tạo popup/request trùng. Reduced motion / tab ẩn → mở thẳng.
   Đang ở dock → mở trực tiếp. Vị trí hiệu lực + localStorage cập nhật thành dock.
4. **Open:** popup không modal (không backdrop, không `aria-modal`), 410×≤580px desktop (mở rộng
   760×≤820px theo nút sẵn có), cạnh phải thẳng cạnh phải icon, cách icon 12px; mobile rộng màn hình trừ lề,
   ≤640px, chiều cao theo `visualViewport` để ô nhập không bị bàn phím che. Bảng rộng cuộn ngang trong khung
   bảng. Esc trong widget → thu gọn và trả focus về icon.
5. **Đóng:** icon ở lại dock; hội thoại, draft, lượt đang trả lời giữ nguyên; có thể kéo lại.

Lưu trữ: `localStorage["tp_ai_launcher.v1.<db>.<uid>"]` chỉ chứa `{docked}` hoặc `{docked:false,x,y}`;
dữ liệu đọc vào được kiểm số hữu hạn/giới hạn và kẹp lại khi resize/xoay; storage hỏng → dùng state bộ nhớ.

Lớp hiển thị: icon và popup `z-index: 1030` (mức “fixed” của Bootstrap) — trên nội dung, dưới sidebar
mobile/app switcher (1035+) và dưới mọi backdrop modal (1050) nên dialog xác thực/cấu hình luôn che widget.
Logo navbar vẫn là liên kết về Trang chủ (BRAND-HOME-001); icon AI chỉ mở/đóng chat, không điều hướng.
Trang “Trợ lý AI Nội bộ (RBAC)” của Điều hành vẫn là một trang làm việc (khung nhúng + tra cứu nhanh hồ sơ)
dùng chung service; không phải modal thứ hai.

## 3. Kiểm chứng (30/11/2026)

Nhãn: **AUTO-NODE** test thuần; **BROWSER-LOCAL** Playwright Chromium headless trên DB test local
`tp_tanphat_test` (18079) với tài khoản và hội thoại giả lập; **PUBLIC** xem mục triển khai trong
PROJECT_STATUS; **CHƯA** = chưa kiểm.

| # | Ca | Kết quả |
| --- | --- | --- |
| 1, 2, 28 | Một icon sau đăng nhập; chuyển Đề nghị → Chấm công → Trang chủ → Cần duyệt, Back/Forward, F5 không nhân đôi | PASS (BROWSER-LOCAL) |
| 3, 4, 5 | Kéo 4 góc + giữa + ra ngoài: luôn trong viewport, thả không mở chat | PASS |
| 6, 7 | Bấm icon đã kéo → về dock rồi popup neo phía trên (sai lệch ≤2px, khoảng cách 12px) | PASS (1440/1280/1024/390/360) |
| 8, 9 | Đóng: icon ở dock, focus về icon; kéo lại được | PASS |
| 10 | Bấm 3 lần khi đang về dock: 1 popup, bootstrap ≤1 lần | PASS |
| 11, 12 | Enter/Space mở; Esc thu gọn | PASS |
| 13, 14 | Draft + lịch sử giữ khi đóng/mở và khi kéo lúc đang mở; câu trả lời đang chạy: 1 request, kết quả về đúng hội thoại sau khi mở lại | PASS (lượt trả lời được giả lập bằng route) |
| 15 | Nút “Trợ lý AI” trang Chấm công mở cùng popup qua cùng quy trình dock | PASS |
| 16 | Logo navbar về Trang chủ; icon AI không điều hướng | PASS |
| 17, 22 | Popup trong viewport, không tràn ngang; bảng rộng cuộn trong khung bảng | PASS |
| 18 | Dialog chặn che icon (elementFromPoint) | PASS |
| 19 | Mobile: `touch-action:none` chỉ trên icon, trang không cuộn khi kéo; vùng chạm ≥44px | PASS (giả lập Chromium; **chưa** thiết bị thật) |
| 20 | Resize/thu nhỏ cửa sổ kẹp icon vào màn hình | PASS; xoay/zoom: kiểm bằng test thuần |
| 21 | Bàn phím ảo không che ô nhập | **CHƯA** trên thiết bị thật; logic `visualViewport` + kẹp kiểm bằng test thuần |
| 23, 24 | Nguồn/nút thao tác giữ nguyên; popup không chứa tên gateway/provider/model/key | PASS (vai trò nhân viên) |
| 25 | Không RPC nào phát sinh khi kéo | PASS |
| 26 | Không đổi backend AI/chấm công | Mã nguồn: chỉ static asset + danh sách asset |
| 27 | Reduced motion: không animation, mở thẳng | PASS |

Tổng: AUTO-NODE 5/5, BROWSER-LOCAL 84/84 kiểm, 0 lỗi trang. Ảnh trước/sau lưu ngoài Git tại
`.local/ai-floating001/evidence/` (dữ liệu giả lập, không đưa lên Git).

## 4. Triển khai PC server (CHG-20261130-008)

| Mục | Kết quả |
| --- | --- |
| Commit | `503b93c6ebf2902db5021e1175549d94ea838a63`, release 10 file, 10/10 SHA256 |
| Nâng cấp / restart | Không `-u`; chỉ restart `tp-odoo` |
| Backup | `C:\TANPHAT-backups\ai-floating001\20261130T154353` (`tp_tanphat_dev.dump` 10.408.303 B, 17.817 dòng TOC; `source-pre.tar.gz`) |
| Dữ liệu / cấu hình AI | `PRE_SNAP == POST_SNAP`; cấu hình AI 5/5 mục vẫn từ secret file server |
| Bundle public | JS `0a327a2` / CSS `ba4c201` 200, có marker launcher mới, không backdrop, popup không `aria-modal` (PUBLIC) |
| Tương tác UI trên public | **CHƯA** — không có phiên đăng nhập sẵn; không tạo phiên mới |

Rollback: giải nén `source-pre.tar.gz` vào `C:\Projects\TANPHAT-ONE`, cập nhật mtime static
`tp_enterprise_ops`, `docker restart tp-odoo`, prewarm. Không cần restore DB.
