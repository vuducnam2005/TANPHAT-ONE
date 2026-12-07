# Nghiệm thu HR-DEPT-ORDER-001 — Kéo thả sắp xếp thứ tự phòng ban (`tp_hr_workspace 20.0.1.26.1`, `DEC-081`, 07/12/2026)

## 1. Phạm vi & mục tiêu

Triển khai chức năng **kéo thả sắp xếp thứ tự hiển thị phòng ban ngay trên danh sách nhân viên nhóm theo phòng ban** (`hr.employee` và danh bạ `hr.employee.public`) trong `custom_addons/tp_hr_workspace`:

- Trên máy tính, người có quyền trỏ chuột vào **bất kỳ vùng trống/chữ trên thanh màu xanh tiêu đề phòng ban** (`tr.o_group_header`, đổi sang con trỏ `grab` và sáng nhẹ `#b7ecf2`) hoặc tay nắm `o_tp_hr_dept_drag_handle` để kéo thả đổi vị trí cả nhóm phòng ban (bao gồm Phòng Ảo `tp_department_kind='virtual'` hoạt động giống hệt phòng ban thường), tự lưu vào `hr.department.tp_sequence` không cần bấm Lưu/xác nhận; bấm nhanh (`< 6px`) vẫn mở/thu gọn nhóm bình thường, bấm `⚙️` vẫn mở menu như cũ. Trên thiết bị chạm, giữ nguyên tay nắm `42px` + giữ `160ms` và menu `⚙️` để vuốt cuộn trang không bị cướp thao tác.
- Giữ nguyên cơ cấu nhân sự: không đổi `parent_id`, `manager_id`, `company_id`, `tp_department_kind`, `employee.department_id`, `employee.parent_id`, `employee.job_id` và thứ tự nhân viên `hr.employee.sequence` bên trong mỗi phòng ban.
- Áp dụng môi trường **DEV/REVIEW** (`dev`, `tpone.tadic.vn` / `127.0.0.1:8079`); giữ nguyên **PRODUCTION** (`tpdholding.vn`, `rel-20261207-001`) theo `DEC-077`.

## 2. Kiến trúc & tái sử dụng

| Thành phần | Triển khai | Tệp chính |
| --- | --- | --- |
| Trường & thứ tự chuẩn | Tái sử dụng `hr.department.tp_sequence` (`aggregator=None`, `_order = 'tp_sequence, id'`) | [hr_ui.py](../../custom_addons/tp_hr_workspace/models/hr_ui.py) |
| API & khóa đồng thời | `HrDepartmentOrder.tp_get_department_order_meta()`, `tp_reorder_department()` khóa `pg_advisory_xact_lock(761102, company_id)` + `UPDATE res_company` + `FOR UPDATE OF d` + `expected_version`; `IrHttpDepartmentOrder.session_info()` cung cấp `tp_hr_can_reorder_departments` | [department_order.py](../../custom_addons/tp_hr_workspace/models/department_order.py) |
| Pure rules JS | `analyzeDepartmentReorderState`, `computeDepartmentDropSlot`, `computeStepAnchors`, `isDepartmentDropPointerValid` (`48px` margin), `computeEdgeScrollDelta` | [department_reorder_rules.js](../../custom_addons/tp_hr_workspace/static/src/table/department_reorder_rules.js) |
| Pointer drag controller | `DepartmentDragController` tách biệt hoàn toàn với `useSortable` sắp xếp nhân viên; ngưỡng `6px` chuột / `160ms` giữ chạm trên thiết bị di động (`>= 40px` tay nắm, chuẩn `42px`), tự cuộn mép trên/dưới trong `.o_list_renderer`, dọn listener khi unmount | [department_reorder_drag.js](../../custom_addons/tp_hr_workspace/static/src/table/department_reorder_drag.js) |
| Giao diện OWL & CSS | Kéo trực tiếp từ toàn bộ thanh xanh `tr.o_group_header` trên desktop (`onDeptHeaderPointerDown`, `#b7ecf2`, `grab`/`grabbing`, trừ nút `⚙️`/pager/caret/liên kết) kết hợp tay nắm đầu hàng nhóm (ẩn với nhóm `Chưa khai báo phòng ban` `deptId=0`, `< 2` phòng hợp lệ, khi đang sort/lọc không trọn bộ); pill xem trước gọn; vạch thả xanh; tạm thu gọn nhóm kéo `o_tp_hr_dept_temp_collapsed`; FLIP `190ms` tôn trọng `prefers-reduced-motion`; `InlineErrors` + nút thử lại giữ nguyên cuộn & gập mở; `GroupConfigMenu` `Di chuyển lên`/`xuống`; phím `ArrowUp`/`ArrowDown` + vùng thông báo ARIA; gọi `rpcBus.trigger("CLEAR-CACHES", ["web_read_group", "web_search_read", "formatted_read_group"])` sau lưu/xung đột để F5 không đọc cache IndexedDB cũ | [table.js](../../custom_addons/tp_hr_workspace/static/src/table/table.js), [table.xml](../../custom_addons/tp_hr_workspace/static/src/table/table.xml), [table.scss](../../custom_addons/tp_hr_workspace/static/src/table/table.scss) |

## 3. Ma trận phân quyền & ràng buộc backend (`department_order.py`)

| Nhóm / vai trò | Quyền hiển thị tay nắm & gọi `tp_reorder_department` | Ràng buộc bổ sung |
| --- | --- | --- |
| Admin hệ thống tối cao (`group_supreme_admin`) | Có | Theo phạm vi công ty đang chọn (`self.env.companies`) |
| Admin hệ thống (`system_admin` / `group_original_admin`) | Có | Kiểm tra sống quyền + quyền đọc/ghi đủ mọi phòng ban trong công ty |
| Admin nghiệp vụ (`admin` / `group_full_admin`) | Có | Kiểm tra quyền sống + đầy đủ phòng ban trong công ty |
| HR Manager / HR Officer (`hr.group_hr_manager`, `hr.group_hr_user`) / `tp_core.group_manager` | Có **nếu** có `write` trên `hr.department` và nhìn thấy đủ toàn bộ phòng ban active của công ty | Bị chặn `AccessError` nếu bị giới hạn record rule chỉ xem 1 phần phòng ban hoặc mất quyền ghi |
| Trưởng phòng thường không có quyền HR / Nhân viên / Chỉ xem (`action_directory`) | Không (0 tay nắm, 0 mục menu di chuyển) | Mọi RPC ghi bị backend chặn `AccessError` |
| Dữ liệu đặc biệt | `deptId = 0`, phòng không tồn tại/inactive, chéo công ty, `expected_version` cũ | Chặn `ValidationError`/`AccessError`; trả `conflict=True` + `ordered_ids` chuẩn khi sai `order_version` |

## 4. Kết quả kiểm chứng

### Kiểm tra tĩnh & unit test thuần
- `py_compile` + `ruff check` trên 7 tệp Python (`__manifest__.py`, `models/__init__.py`, `models/hr_ui.py`, `models/department_order.py`, `tests/__init__.py`, `tests/test_department_order_pure.py`, `tests/test_department_order.py`): `All checks passed!`.
- `node --check` trên 6 tệp JS/CJS (`department_reorder_rules.js`, `department_reorder_drag.js`, `table.js`, `department_reorder.test.js`, `test_hr_department_order.cjs`, `test_hr_department_order_browser.cjs`): đạt; phân tích XML `table.xml`: `XML_OK`.
- Python pure unit test: `test_department_order_pure.py` (**6/6 OK**), `test_employee_order_pure.py` (**12/12 OK**).
- Node lifecycle/rules unit suite (`node scripts\tests\test_hr_department_order.cjs`): **PASS**.

### Kiểm thử Odoo & Playwright Live Chromium (`tp_tanphat_test`, `-u tp_hr_workspace`)
- Lệnh: `.\.venv\Scripts\python.exe odoo-bin -c .local\test\odoo.conf -d tp_tanphat_test -u tp_hr_workspace --test-tags /tp_hr_workspace:TestDepartmentOrder,/tp_hr_workspace:TestDepartmentOrderHttp,/tp_hr_workspace:TestVirtualDepartment,/tp_hr_workspace:TestEmployeeExport,/tp_hr_workspace:TestHrWorkspace --stop-after-init --without-demo=True --max-cron-threads=0`
- Kết quả: **`0 failed, 0 error(s) of 22 tests`** (`tp_hr_workspace: 32 tests`, 0 lỗi biên dịch SCSS).
- `TestDepartmentOrderHttp` + Playwright E2E ([test_hr_department_order_browser.cjs](../../scripts/tests/test_hr_department_order_browser.cjs)): `"ok": true`, 17 nhóm kiểm tra bao phủ đầy đủ 20 kịch bản (desktop `1440×900` + mobile `390×844`), `"errors": []`, xác nhận thứ tự xuất Excel khớp hoàn toàn DB & danh bạ chỉ xem; 7 ảnh bằng chứng (`.local/hr-dept-order-001/browser/01..07*.png`) đã kiểm tra trực quan sạch sẽ.
- Ghi chú trung thực phạm vi test sẵn có: `TestHrUi.test_hierarchy_orders_leadership_first_and_filters_department` trên `tp_tanphat_test` hiện vướng cạn dải mã nhân viên `TP001–TP999` tồn tại từ trước và không nằm trong thay đổi này.
