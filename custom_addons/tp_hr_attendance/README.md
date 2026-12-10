# TANPHAT ONE — Chấm công (`tp_hr_attendance`)

Version `20.0.5.2.0` · ATT-PRUNE-001 (`CHG-20261210-001`): máy chấm công qua API là nguồn công tự động duy nhất;
đã **gỡ hẳn** 10 tính năng cũ (chốt kỳ, nhật ký đồng bộ, nhật ký chấm công, lịch sử nhập Excel, dòng nhập công,
tổng đi muộn theo kỳ, bảng dữ liệu theo file, đối chiếu nhân viên theo tên, mã máy Excel, phân công xử lý công) cả
code, dữ liệu lẫn URL. Kiểm kê và nghiệm thu: [ATT_PRUNE_001_ACCEPTANCE.md](../../docs/demo/ATT_PRUNE_001_ACCEPTANCE.md) ·
policy: [HR_ATTENDANCE_001_POLICY.md](../../docs/security/HR_ATTENDANCE_001_POLICY.md) (§10).

Điều chỉnh công (ATTENDANCE-CORRECTION-003): `tp_save_and_submit(vals, correction_id=False, submit=True,
operation_token=False)`; token 16 ký tự hex ổn định cho một thao tác, retry trả cùng phiếu, đổi payload với token đã
dùng bị từ chối, lỗi lưu/gửi rollback qua savepoint. Duyệt theo Quản lý trực tiếp (DEC-081); Admin hệ thống sửa/xóa
trực tiếp có snapshot trước/sau trên phiếu (DEC-068/078).

Module nhỏ cùng DB, dùng hồ sơ `hr.employee`, tài khoản và phòng ban hiện có. Không cài
`hr_attendance` native (route token, systray check-in, cron vắng mặt/tăng ca — xem policy §6).

## Mô hình

| Model | Vai trò | Ghi |
| --- | --- | --- |
| `tp.hr.attendance.session` | Phiên vào-ra (UTC) | Chỉ server (đồng bộ/điều chỉnh) |
| `tp.hr.attendance.day` | Ngày công: giờ vào/ra, tình trạng dữ liệu; RPC tổng quan/bảng công | Chỉ server |
| `tp.hr.attendance.source` / `.source.code` / `.event` | Nguồn máy; **mã nhân viên trên máy** (duy nhất theo nguồn, định danh duy nhất — không ghép theo tên); sự kiện thô | Chỉ server; mã do Quản lý nhân sự khai báo |
| `tp.hr.attendance.enti.day` / `.enti.employee.image` / `.enti.config.wizard` | Ngày công lấy từ API máy (gồm phút đi muộn `di_muon`), ảnh hồ sơ, cấu hình kết nối | Cron/server; cấu hình: HR manager |
| `tp.hr.attendance.rule` / `.correction` (+ wizard duyệt/thu hồi) | Quy tắc công, phiếu điều chỉnh / xóa công | Như 001 |

Giờ tham chiếu `08:30–17:00` (`ir.config_parameter` `tp_hr_attendance.reference_hours`) **chỉ để
hiển thị**; số phút đi muộn lấy nguyên từ máy chấm công, module không tự tính đi muộn từ giờ vào.
Thứ tự ưu tiên khi ghi ngày công: điều chỉnh/xóa đã duyệt > máy chấm công; ngày đã xóa không bị đồng bộ
khôi phục; lỗi đồng bộ không xóa dữ liệu công đã có. Không còn nhập tệp Excel (xuất Excel giữ nguyên, dùng `openpyxl`).

## Tổng quan chấm công (`/odoo/cham-cong`)

Thứ tự: tiêu đề + trạng thái *Tự động đồng bộ* (giờ đồng bộ thành công thật) → bộ lọc (Ngày/Tuần/Tháng,
phòng ban, tìm) → 6 KPI (Tổng nhân viên · Có giờ vào · Có giờ ra · Thiếu giờ/cần kiểm tra · Đi muộn: số
người + tổng phút · Vắng) → biểu đồ chính (2/3) + **10 nhân viên có giờ vào/ra gần nhất** (1/3) → xu hướng
→ bảng cần kiểm tra. Biểu đồ Chart.js nạp lười, bấm lát donut để lọc, tôn trọng giảm chuyển động; mobile
một cột. Phân biệt *Chưa có dữ liệu* / *Thiếu giờ* / *Chưa chấm công* / *Nghỉ đã xác nhận* / *Vắng theo
lịch*. Vắng không tính Chủ nhật, ngày tương lai, ngoài thời gian làm việc, nghỉ đã duyệt; chỉ một lần chấm
không phải vắng. Màn hình tự làm mới qua bus `tp_hr_attendance/updated` khi đồng bộ có thay đổi (bộ lọc giữ
nguyên). RPC `tp.hr.attendance.day.tp_overview`.

## Bảng chấm công (`/odoo/bang-cong`)

- **Ngày**: Nhân viên (tên + mã), Phòng ban, Thứ/ngày, Giờ vào, Giờ ra; thiếu giờ hiện `—`.
- **Tuần / Tháng / Khoảng ngày**: mỗi người một dòng với Số lần đi muộn, Tổng phút muộn (cộng từ phút đi muộn
  máy báo từng ngày); không còn bảng theo file hay tổng đi muộn theo kỳ.
- Bấm người → chi tiết kỳ, 2 chỉ số muộn và bảng Thứ/ngày – Giờ vào – Giờ ra. Lọc phòng/tìm, pager
  10/20/50/100, xuất Excel theo mẫu *Bảng chấm công* (2 dòng Vào/Ra mỗi người, cột ngày thật của kỳ, tổng
  đi muộn/vắng, sheet *Chi tiết*; giờ là kiểu thời gian thật; chặn công thức).

RPC `tp_sheet / tp_person / tp_export_sheet`; **Công của tôi** (`/odoo/cong-cua-toi`) dùng `tp_mine /
tp_export_mine`, nhân viên lấy từ session.

## Nguồn dữ liệu & kết nối máy chấm công (`/app/cham-cong/quan-tri`)

Máy chủ Odoo (không phải trình duyệt) gọi API máy chấm công: cron *Đồng bộ chấm công tự động* mỗi 1 phút, một
lượt đồng bộ có khóa, đủ phân trang, làm mới token, thử lại khi mạng/timeout/429/5xx; chỉ phát bus khi dữ liệu thật
sự đổi. Không trả dữ liệu thô, token hay cookie cho giao diện. Trang hiện tình trạng kết nối, lần đồng bộ thành công
cuối, lỗi gần nhất, dữ liệu đến ngày và **người máy báo nhưng chưa khai báo mã** (trạng thái tối thiểu: khóa, số
ngày chờ, ngày gần nhất). Khai báo mã trên form nguồn (`source.code`) đưa ngay các ngày đang chờ lên bảng công.
Định danh kỹ thuật giữ nguyên (`enti_*`, `kind='enti_api'`); giao diện dùng nhãn nghiệp vụ.

`tp.hr.attendance.source.tp_ingest(events, watermark)` vẫn là điểm vào chung cho adapter máy khác (gọi từ code server).

## Menu

- Chấm công: Tổng quan chấm công · Bảng chấm công · Công của tôi.
- Quản trị chấm công: Tổng quan quản trị · Xử lý điều chỉnh · Ảnh hồ sơ · Sự kiện thô máy chấm công.
- Cấu hình chấm công: Kết nối chấm công · Nguồn API máy chấm công · Quy tắc công.

URL của tính năng đã gỡ chuyển về `/app/cham-cong/tong-quan`.

## Kiểm thử

Test thuần (không ORM): `test_logic`. Test ORM: `test_access`, `test_correction`, `test_admin_delete`,
`test_directory_privacy`, `test_enti_attendance_002`, `test_enti_sync`, `test_enti_image_sync`,
`test_overview_rollover`, `test_prune` (gỡ tính năng + migration lặp lại an toàn) — chỉ chạy trên DB test riêng,
không chạy trên DB đang dùng:

```bash
.venv/Scripts/python.exe odoo-bin -c .local/test/odoo.conf -d tp_tanphat_test -i tp_hr_attendance --test-tags /tp_hr_attendance --stop-after-init --no-http
```

Chỉ dùng dữ liệu tổng hợp (synthetic); không đưa tên, giờ công hay tệp thật vào Git.
