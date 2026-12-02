# Biên bản kiểm chứng `REQ-LIST-UI-001` (`tp_request 20.0.2.3.1`)

- **Mã thay đổi:** `CHG-20261202-003` (`tp_request` `20.0.2.3.0 → 20.0.2.3.1`)
- **Phạm vi:** Component danh sách dùng chung [`TpRequestList`](../../custom_addons/tp_request/static/src/list/request_list.js) (`mine`, `to_approve`, `handled`, `to_execute`, `watching`, `monitor`, `intervene`, `admin_all`), các bảng phụ dùng chung `.tp_req_table` ([`dashboard.xml`](../../custom_addons/tp_request/static/src/dashboard/dashboard.xml), [`request_admin.xml`](../../custom_addons/tp_request/static/src/admin/request_admin.xml), modal Tiến trình trong [`request_detail.xml`](../../custom_addons/tp_request/static/src/detail/request_detail.xml)), metadata người xử lý [`request_record.py`](../../custom_addons/tp_request/models/request_record.py) và [`request.scss`](../../custom_addons/tp_request/static/src/styles/request.scss).
- **Bảo toàn bắt buộc:** Không xóa trường backend hoặc khỏi `/tp_request/export.xlsx`, không đổi định nghĩa trạng thái/workflow/domain DEC-044, không dùng CSS toàn cục ngoài `.tp_req_*`, không chạy seed/cleanup vào DB dev hoặc DB production.

## 1. Nguyên nhân đã xác định & thay đổi tương ứng

| Hạng mục | Nguyên nhân gốc trước khi sửa | Khắc phục đã triển khai |
| --- | --- | --- |
| Cột `Người xử lý` | Nối `current_approvers.join(', ')` kèm toàn bộ chip dọc `approver_chain` mọi bước; thiếu khử trùng theo ID; phiếu 4–10 người cao `450–634 px`. | Bổ sung [`_tp_processor_summary()`](../../custom_addons/tp_request/models/request_record.py) và `_tp_prefetch_user_info()` / `_tp_prefetch_serialize_rows()` gộp tải user tránh N+1; cô lập đúng bước hiện tại, khử trùng theo `user_id`, phân biệt `any_one` (`Chờ 1 trong N người`) / `all_required` (`Đã duyệt X/Y`). Bảng hiện 1 dòng bước + tối đa 1–2 người chờ + nút `+N` mở popover cố định ngoài vùng cuộn bảng (`max-height: 280 px`, Esc trả focus về nút mở, không chứa nút duyệt, dừng nổi bọt click hàng). |
| Kích thước cột & `Mã / Tiêu đề` | Bảng có 11 cột không `<colgroup>`, `.tp_req_type_tag` / `.tp_req_badge` để `white-space: nowrap` đẩy `Loại / Nhóm` tới `480 px`, `Trạng thái` tới `289 px` (`tblW = 1906 px`), ép `Mã / Tiêu đề` còn `155 px` (bẻ mã giữa dòng, tiêu đề 6 dòng). | Áp dụng `<colgroup>` (`table-layout: fixed`, `min-width: 860 px` cho 7 cột mặc định: `Mã / Tiêu đề` có sao đánh dấu + nút mở rộng đọc nguyên văn, `Loại / Nhóm`, `Người gửi / Phòng ban`, `Đang chờ xử lý`, `Hạn xử lý`, `Trạng thái`, `Thao tác`), thêm `Cột hiển thị` (`Ngày gửi`, `Hoàn thành` bật mặc định ở `handled`, `Ưu tiên`) lưu `sessionStorage` theo `db/uid/mode`. Không dùng `word-break: break-all` cho tiếng Việt thường (`is-unbroken` chỉ bật khi chuỗi liền dài `>= 24` ký tự không khoảng trắng). |
| Cột sticky & cuộn lồng | `&:last-child` làm dính nhầm cột `Ý kiến` ở modal Tiến trình (`request_detail.xml`), giao điểm `z-index` lệch và `max-height: 72vh` gây cuộn dọc lồng nhau. | Thay `&:last-child` bằng class tường minh `.tp_req_col_actions` (`th` `z-index: 6`, `td` `z-index: 3`, `thead th` `z-index: 4`) trên list, dashboard queue và admin types; bỏ `max-height: 72vh` trên bảng chính; giữ `border-collapse: separate; border-spacing: 0`. |
| Bộ lọc & Responsive | 9 `<select>` dồn một hàng cắt chữ `Tất cả loại đề n...`; mobile `390×844` thanh lọc cao `704 px` che hết dữ liệu; DOM giữ song song cả `<table>` lẫn card mobile. | Chia 3–4 select trực tiếp có `<label>` rõ + panel `Bộ lọc nâng cao (N)` + drawer mobile `<= 680 px`, phân tách trạng thái đang nhập (`hasPendingFilters`) và đã bấm Áp dụng; `matchMedia('(max-width: 680px)')` chỉ mount bảng desktop hoặc card mobile tương ứng. |

## 2. Kết quả kiểm chứng local (sau lần sửa cuối)

- **Kiểm tĩnh:** `node --check` (`prefs.js`, `request_list.js`, `dashboard.js`) đạt; kiểm XML & OWL3 `t-key` trên toàn bộ mẫu `custom_addons/tp_request/static/src/**/*.xml` đạt; `ruff check` sạch trên `request_record.py` và `test_request_base_parity.py`.
- **Odoo backend & integration tests (DB `tp_tanphat_test` sạch sau restore `pre_ui_test.dump` và `-u tp_request`):**
  - `.\.venv\Scripts\python.exe odoo-bin -c .local\test\odoo.conf -d tp_tanphat_test --test-enable --test-tags /tp_request,/tp_web_home,/tp_branding --stop-after-init --no-http`
  - Kết quả: **`0 failed, 0 error(s) of 94 tests`** (`tp_request`: `56` tests gồm `test_06_processor_summary_dedup_policies_and_step_isolation`, `tp_branding`: `34`, `tp_web_home`: `26`, `web`: `6`).
- **Playwright Chromium BEFORE → AFTER (trên bộ dữ liệu giả lập đa tình huống ở cổng `18079`):**
  - Toàn bộ 16 kịch bản `capture_ui.cjs` (`errors=0`):
    - `mine_bookmarked_1440` (phiếu 10 người duyệt & 4 người duyệt + tên dài): `maxRowH` giảm **`634 px → 124 px`** (ở 1920×1080 còn `108 px` và `107 px`), `docOvf=False`.
    - `to_approve_1440`: `maxRowH` **`257 px → 92 px`**; `handled_1440`: **`182 px → 108 px`**; `to_execute_1440`: **`224 px → 107 px`**; `monitor_1366`: **`148 px → 108 px`**.
    - `monitor_1024`: `tblW=872 / boxW=874` vừa khít 7 cột mặc định không cuộn ngang bảng.
    - `monitor_390`: chiều cao vùng lọc giảm **`704 px → 126 px`**, `tables=0` (không nhân đôi DOM desktop trên mobile).
  - Bộ kiểm tương tác `verify_after_all.cjs` (`errors=0`): bật/tắt cột tùy chọn giữ sau F5, popover `+N` mở bằng bàn phím `Enter` (`10` mục, cuộn `280/570 px`, `0` nút duyệt, Esc trả focus về nút mở, không điều hướng hàng), mở rộng đọc nguyên văn trên dòng, tách lọc nháp vs Áp dụng, trạng thái rỗng `0` dòng / `20` dòng / `1` dòng + Back khôi phục từ khóa + tải `/tp_request/export.xlsx` HTTP `200`, zoom `150%` `docOvf=False`, drawer bộ lọc mobile + Esc, không tràn màn hình Nhân sự.
- **Khôi phục sạch local:** `tp_tanphat_test` đã restore về snapshot `pre_ui_test.dump` trước khi hoàn tất bàn giao.

## 3. Triển khai PC Server & Kiểm chứng Public (`https://tpone.tadic.vn`)

- **Commit mã nguồn triển khai:** `86e20b52be4859d0888576dde0bcee60cde05910` (`origin/main`, đúng 16 tệp phạm vi; giữ nguyên diff ngoại lai `custom_addons/tp_reporting/static/src/shell.js`).
- **Sao lưu trước deploy:** `C:\TANPHAT-backups\req-list-ui-001\20261202T114300\` gồm `tp_tanphat_dev.dump` (`10.591.736` bytes, SHA256 `AF2A0AD5E5F730610F065A3B31AA6E8D1699B79B7639FF7A314130A6BE761392`, `18.089` dòng TOC) và `source-pre.tar.gz`.
- **Nâng cấp & bảo toàn dữ liệu:** `-u tp_request` trên `tp_tanphat_dev` đạt `UPGRADE_RC=0`, chỉ restart `tp-odoo` (`tp-postgres`, `tp-tunnel` giữ nguyên `Up 3 days`); `PRE_SNAP == POST_SNAP` (`39` nhân sự, `12` internal users, `9` đề nghị, `6` bước duyệt, `tp_request installed:20.0.2.3.1`); `0` lỗi trong `docker logs tp-odoo --since 2m`; kiểm ORM chỉ đọc với `base.user_admin` (`cr.rollback()`) xác nhận `PROD_TOTAL=9`.
- **Kiểm công khai (`https://tpone.tadic.vn`):** `/web/health` `200 {"status": "pass"}`, `/dang-nhap` `200`, 4 tuyến `/app/de-nghi/*` ẩn danh chuyển `303 -> /dang-nhap`; `/web/assets/fb1bceb/web.assets_web.min.css` (`1.944.093` B) và `/web/assets/9467007/web.assets_web.min.js` (`9.909.040` B) trả `200` mang đủ marker mới (`processor_summary`, `tp_req_pop_dialog`, `tp_req_col_actions`, `tp_req_filter_drawer`, `splitDateTime`, `openApproverPopover`).

