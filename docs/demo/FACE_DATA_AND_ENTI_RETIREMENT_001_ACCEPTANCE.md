# Nghiệm thu & Hướng dẫn vận hành — Thay thế hoàn toàn ENTI bằng TPD & Quản lý dữ liệu khuôn mặt (`CHG-20261218-004 → 006` / `rel-20261218-005 → 007`)

Ngày: 18/12/2026
Bản phát hành Production mới nhất: **`rel-20261218-007`** (commit ứng dụng `6dcb71fa83324a4b9629e0296f4649caab836bf4`, triển khai tại **https://tpdholding.vn** theo ủy quyền `USER-STANDING-20261208-TPD-AUTO`, nối tiếp `rel-20261218-005` & `rel-20261218-006`).
Phạm vi nâng cấp: `services/tp_device_gateway` (`tp-device-gateway:rel-20261218-005`), `custom_addons/tp_hr_attendance` (`20.0.5.4.1 → 20.0.6.0.2`), `tp_branding`, `tp_web_home`, `tp_admin_delegation`, thiết kế lại toàn bộ giao diện 8 cột + 3 thao tác Thêm/Sửa/Xóa + cảnh báo chưa có mặt trên Tổng quan chấm công, và dọn tích hợp ENTI trên `PAC-PC` (`192.168.1.162`).

## 0. Kết quả Kiểm thử Toàn luồng Mục 12 (`rel-20261218-007` — 18/12/2026)

| Nhóm kiểm tra | Kết quả | Bằng chứng thực tế |
|---|---|---|
| Gateway trực tiếp | **PASS** | `tp-device-gateway:rel-20261218-005` `http://127.0.0.1:8092/health` `200 ok` (`queue_depth=0`), unit test `13/13 PASS`, SenseFace 7B `SN=8116244400150` (`ZAM70-NF70VA-Ver3.0.5`) online, 4 route nội bộ qua Cloudflare trả `403`. |
| Quét vào thật | **CHƯA ĐỦ LƯỢT ĐẦU NGÀY (Simulator + Unit PASS)** | Cutover sang gateway diễn ra lúc `15:07` (18/12/2026) khi nhân viên đã có giờ vào buổi sáng; chưa có lượt quét mới đầu ngày trên máy thật sau cutover (sẽ tự kiểm nhận vào sáng ngày làm việc kế tiếp). Đường tạo `in_time` đã PASS ở `TestDeviceGateway.test_01` & `dev_e2e_sim.py`. |
| Quét ra thật | **PASS** | **26 lượt quét thật** liên tục qua `tp-device-gateway` khi `Enti.exe` tắt hoàn toàn (VD `TP062`: `T0=11:22:22Z`, `T1=11:22:24Z`, `T2=11:22:24.545Z` → `T1-T0=2.0s`, `T2-T1=0.545s`, `T2-T0=2.545s`; `TP009`: `T1-T0=2.0s`, `T2-T1=0.835s`; `TP060`: `T1-T0=2.0s`, `T2-T1=0.626s`; đều `≪ 5s`), cập nhật đúng `out_time` vào `tp_cham_cong_ngay`. |
| Thêm khuôn mặt | **PASS (DEV/Sim + Hardware `PIN=99901`); CHƯA QUÉT NGƯỜI THẬT** | Modal 3 bước (`FaceAddDialog`), chặn chọn người đã có mặt (`mode="add"`), kiểm tệp lỗi inline (`InlineErrors`), trích xuất thật `BIODATA v40.1` trên SenseFace 7B với `PIN=99901`. Chưa có người thật đứng quét trực tiếp trước máy sau khi tải ảnh từ TPD. |
| Sửa khuôn mặt | **PASS (DEV/Sim + Odoo); CHƯA QUÉT NGƯỜI THẬT** | Modal song song (`FaceEditDialog`), giữ ảnh cũ hoạt động (`rollback` + `?slot=active`), Odoo `test_02` + `test_07` PASS, giữ nguyên `48/48` mặt thật không ghi đè dữ liệu nhân viên. Chưa quét người thật trực tiếp sau khi đổi ảnh. |
| Xóa khuôn mặt | **PASS (DEV/Sim + Hardware `PIN=99901`); CHƯA QUÉT NGƯỜI THẬT** | Modal xác nhận gõ mã/tên (`FaceDeleteDialog`), xóa trên máy thật với `PIN=99901` đọc lại `BIODATA=0`, bảo toàn `1,871` ngày công & `48/48` khuôn mặt nhân viên; nhân viên bị xóa/chưa có mặt được báo `Chưa có dữ liệu khuôn mặt` (`reason='no_face'`). |
| Lưu trữ / khôi phục | **PASS (DEV/Sim + Odoo)** | `test_03` + `dev_e2e_sim.py` PASS: lưu trữ → gỡ mẫu trên máy giữ kho bảo vệ; bỏ lưu trữ → tự khôi phục đúng PIN; không khôi phục dữ liệu đã xóa vĩnh viễn. |
| Ba nhóm admin | **PASS** | Kiểm chứng Odoo `test_01` + DEV Playwright Chrome trên cả 3 tài khoản: Admin tối cao (`admin`), Admin hệ thống (`namvd`), Admin phân quyền (`dongtp` — thấy `3` hàng admin bảo vệ `Được bảo vệ` theo DEC-062/076). |
| Nhân viên thường bị chặn | **PASS** | `anhctt` bị ẩn tab trên sidebar, chặn mở URL trực tiếp `/app/cham-cong/du-lieu-khuon-mat`, `/tp/attendance/face/photo/1` trả `403`, RPC `tp_face_overview` trả `odoo.exceptions.AccessError`. |
| Không mất dữ liệu | **PASS** | Đối soát SQL Production PRE→POST: `hr_employee 52→52`, `hr_department 11→11`, `tp_cham_cong_ngay 1871→1871`, `tp_phien_cham_cong 950→950`, `tp_dieu_chinh_cham_cong 37→37`, `tp_yeu_cau 47→47`, `tp_du_lieu_khuon_mat 39→39`, `48/48` khuôn mặt máy thật nguyên vẹn. |
| ENTI đã loại khỏi runtime | **PASS** | `ENTI_PROCS=0`, `\TPD-ENTI-Autostart=Disabled`, `ir_cron_enti_attendance_sync active=f`, nguồn `enti_api retired`, đã gỡ `enti_client.py`/`enti_sync.py`/`enti_wizard.py`/`enti_secrets.json`, nhận `26` lượt chấm thật không có ENTI. |
| Giao diện responsive | **PASS** | DEV Playwright 5 viewport (`1440`, `1280`, `820`, `390`, `375`): `0px` tràn ngang, `38/38` ảnh thật tải đủ (`0` vỡ) + `14` monogram TPD, thẻ di động sạch, `0` lỗi console/page/`Component is destroyed`. |
| Realtime không F5 | **PASS** | Odoo Bus `tp_hr_attendance/face_updated` + `tp_hr_attendance/updated` + `dev_e2e_sim.py` xác nhận cập nhật trực tiếp không cần F5, giữ bộ lọc và vị trí cuộn. |
| Production health | **PASS** | `https://tpdholding.vn/web/health` `200`, `/dang-nhap` `200`, `tanphat-one-prod:rel-20261218-007` `healthy`, `PROD_ODOO_ERRS=0`, backup `C:\TANPHAT-backups\prod-env\20261218T182853` (`11,061,034` B, SHA-256 `297F976D…4D9033`). |

---

## 1. Tóm tắt mức độ hoàn thành & Ghi nhận trung thực

| Hạng mục | Trạng thái | Ghi chú trung thực & Bằng chứng |
|---|---|---|
| Độc lập hoàn toàn khỏi ENTI trong vận hành | **HOÀN TẤT** | Cron ENTI (`ir_cron_enti_attendance_sync`) đã tắt vĩnh viễn (`active=false`), nguồn `enti_api` đánh dấu `retired` (`live_enabled=false`), toàn bộ UI/client/wizard/test ENTI đã gỡ khỏi `tp_hr_attendance`, `TP_ENTI_SECRETS_FILE` và `enti_secrets.json` đã gỡ khỏi Production; trên `PAC-PC` đã tắt `\TPD-ENTI-Autostart` (`Disabled`), dừng `Enti.exe` & `ServerWatchdog.exe` (`0` tiến trình), tắt firewall rule `{A4432FA0-3AB8-4317-B2CE-DC5349355ADD}`, di chuyển 2 tệp nhị phân ENTI sang thư mục sao lưu. |
| Bảo toàn 100% dữ liệu lịch sử & 48 khuôn mặt sẵn có | **HOÀN TẤT** | Đối soát SQL PRE→POST: `0` mất mát ở mọi bảng nhân sự, công ngày, phiên chấm công, điều chỉnh công, yêu cầu, ảnh lịch sử (`hr_employee 52→52`, `tp_cham_cong_ngay 1871→1871`, `tp_dieu_chinh_cham_cong 37→37`, `tp_yeu_cau 47→47`, `tp_anh_nhan_vien_may_cham_cong 39→39`, sự kiện thô tăng thực tế `5→13`). Trên máy thật SenseFace 7B, toàn bộ **`48/48` tài khoản và `48/48` mẫu khuôn mặt cũ được giữ nguyên 100%**. |
| Kiểm chứng thực nghiệm khả năng ghi khuôn mặt từ xa trên SenseFace 7B | **HOÀN TẤT (phần trích xuất mẫu trên máy)** | Đã xác minh trên đúng máy thật `192.168.1.74` (`SN=8116244400150`, firmware `ZAM70-NF70VA-Ver3.0.5`) với mã kiểm thử cô lập `PIN=99901`: gửi ảnh `480×640 JPEG` qua `DATA UPDATE BIOPHOTO` (`Format=1`, URL nội bộ ngắn hạn) → máy tự trích xuất mẫu Visible Light `BIODATA Type=9, MajorVer=40, MinorVer=1` xác minh bằng `DATA QUERY BIODATA`; xóa mặt, gỡ tạm/khôi phục và xóa tài khoản đều xác minh sạch, khôi phục đúng nền `48/48`. |
| **Nghiệm thu quét mặt thật trực tiếp trước máy cho người vừa tải ảnh từ TPD** | **CHƯA THỰC HIỆN (cần người thật tại thiết bị)** | **Ghi nhận trung thực:** Đã chứng minh máy tự trích xuất thành công mẫu `BIODATA v40.1` từ ảnh JPEG gửi qua TPD, nhưng chưa có nhân sự thật đứng trực tiếp trước máy gắn tường SenseFace 7B để quét mặt xác nhận nhận diện vật lý sau khi đăng ký từ TPD. Phần nghiệm thu nhận diện vật lý cần thực hiện tại văn phòng với 1 người thử nghiệm được phép. |
| Tab mới **“Dữ liệu khuôn mặt”** & Phân quyền 3 nhóm Admin | **HOÀN TẤT** | Đã triển khai `/app/cham-cong/du-lieu-khuon-mat` trong sidebar Chấm công với đủ 10 cột, đủ 10 trạng thái tách biệt, đầy đủ bộ lọc, nút xóa tách vùng nguy hiểm có xác nhận rõ phạm vi, kho ảnh bảo vệ tách biệt tuyệt đối với avatar, đồng bộ vòng đời lưu trữ/bỏ lưu trữ/xóa tài khoản. Đã kiểm thử thực tế trên DEV bằng Playwright & Odoo test cho cả **Admin tối cao**, **Admin hệ thống**, **Admin phân quyền** và **Nhân viên thường** (bị chặn HTTP `403` & RPC `AccessError`). |

---

## 2. Bảng Capability thực nghiệm — ZKTeco SenseFace 7B (`SN=8116244400150`)

Kiểm chứng trực tiếp ngày 18/12/2026 trên thiết bị thật tại `192.168.1.74` qua `tp-device-gateway` (`192.168.1.162:8091`), sử dụng mã kiểm thử cô lập `PIN=99901` (ngoài dải nhân viên thật `1..69`), và khôi phục hoàn toàn về đúng `UserCount=48, FaceCount=48`:

- **Model / Serial:** ZKTeco SenseFace 7B / `8116244400150`
- **Firmware:** `ZAM70-NF70VA-Ver3.0.5`
- **Giao thức đẩy:** ZKTeco iClock / ADMS PUSH HTTP (`PushVersion: Ver 3.0.4S-20240809`, `User-Agent: iClock Proxy/1.09`)
- **Yêu cầu giấy phép/SDK trả phí:** **Không cần** giấy phép hoặc SDK hãng riêng cho các thao tác đã kiểm chứng qua giao thức ADMS chuẩn.

| Khả năng | Hỗ trợ trên `Ver3.0.5` | Lệnh ADMS thực tế đã kiểm chứng | Bằng chứng & Giới hạn quan trọng |
|---|---|---|---|
| Tạo / cập nhật người dùng | **CÓ** | `DATA UPDATE USERINFO PIN=<pin>\tName=<ascii>\tPri=0\tPasswd=\tCard=\tGrp=1\tTZ=0000000100000000` | Trả `Return=0`; đọc lại bằng `DATA QUERY USERINFO PIN=<pin>` xác nhận tồn tại. |
| Đăng ký khuôn mặt từ ảnh chân dung (qua URL LAN) | **CÓ (bắt buộc đúng chuẩn)** | `DATA UPDATE BIOPHOTO PIN=<pin>\tNo=0\tIndex=0\tType=9\tSize=<bytes>\tFormat=1\tUrl=http://192.168.1.162:8091/iclock/photo/<token>?SN=...&PostBackTmpFlag=1` | Ảnh JPEG chuẩn hóa **`480×640`** (tỉ lệ chân dung 3:4, rõ mặt chính diện): thiết bị tải ảnh qua URL nội bộ ngắn hạn (`120s`, chỉ IP thiết bị + đúng SN + dùng một lần), trả `Return=0` và tự trích xuất mẫu **Visible Light `BIODATA Type=9, MajorVer=40, MinorVer=1`**. |
| Đăng ký ảnh inline (`Format=0`) hoặc ảnh độ phân giải thấp (`360×480`) | **KHÔNG ĐẠT** | `DATA UPDATE BIOPHOTO ... Format=0 Content=<base64>` hoặc ảnh `360×480` | **Giới hạn firmware cực kỳ quan trọng:** thiết bị vẫn trả `Return=0` nhưng **KHÔNG** trích xuất `BIODATA` (kết quả đọc lại `DATA QUERY BIODATA` trống)! Vì vậy TPD bắt buộc chuẩn hóa ảnh `480×640 JPEG`, phát qua `Format=1` URL tạm thời, và **không bao giờ coi `Return=0` là thành công** mà bắt buộc bước đọc lại `DATA QUERY BIODATA Type=9` xác nhận có mẫu sinh trắc. |
| Đọc lại người dùng & số mẫu khuôn mặt | **CÓ** | `INFO`, `DATA QUERY USERINFO PIN=<pin>`, `DATA QUERY BIODATA Type=9\tPin=<pin>` | Trả `USER` và `BIODATA` qua `POST /iclock/querydata`; `tp-device-gateway` chỉ giữ metadata (`biodata_face_count`, `MajorVer=40`, `MinorVer=1`), **không ghi chuỗi `Tmp` sinh trắc vào log hay bảng công khai**. |
| Đọc lại `BIOPHOTO` | **KHÔNG** | `DATA QUERY BIOPHOTO ...` | Firmware trả `Return=-1` (không hỗ trợ). Xác minh luôn dùng `DATA QUERY BIODATA Type=9`. |
| Xóa riêng dữ liệu khuôn mặt (giữ thẻ / vân tay / user) | **CÓ** | `DATA DELETE BIOPHOTO PIN=<pin>` + `DATA DELETE BIODATA Pin=<pin>\tType=9` | Trả `Return=0`; đọc lại `DATA QUERY BIODATA Type=9` xác nhận `0` mẫu trong khi `USERINFO` (và thẻ/vân tay nếu có) vẫn giữ nguyên. |
| Vô hiệu hóa tạm thời (Lưu trữ tài khoản) & Khôi phục (Bỏ lưu trữ) | **CÓ** | Lưu trữ: xóa mẫu `BIOPHOTO` + `BIODATA Type=9` trên máy, giữ ảnh trong kho bảo vệ `tp_anh_khuon_mat_bao_ve`. Bỏ lưu trữ: gửi lại `USERINFO` + `BIOPHOTO` (URL tạm) + xác minh `BIODATA`. | Firmware `Ver3.0.5` không có cờ `face_disabled` riêng không mất mẫu, nên gỡ mẫu khỏi thiết bị là cách đảm bảo chắc chắn người đã lưu trữ không còn chấm được bằng khuôn mặt; khi bỏ lưu trữ TPD tự khôi phục nếu ảnh bảo vệ còn và chưa bị xóa vĩnh viễn. |
| Xóa tài khoản khỏi máy (khi xóa hồ sơ TPD) | **CÓ** | `DATA DELETE BIOPHOTO` + `DATA DELETE BIODATA Type=9` + `DATA DELETE USERINFO PIN=<pin>` | Khi xóa hồ sơ trên Odoo, TPD lưu tombstone (`employee_name_snap`, `employee_code_snap`, `pin`) để hoàn tất gỡ trên thiết bị kể cả khi máy đang ngoại tuyến, và khóa tái sử dụng `PIN` cho đến khi tác vụ gỡ hoàn tất & xác minh xong. |

---

## 3. Hướng dẫn sử dụng tab “Dữ liệu khuôn mặt”

- **Đường dẫn:** Sidebar **Chấm công → Dữ liệu khuôn mặt** (`/app/cham-cong/du-lieu-khuon-mat`).
- **Tách biệt ảnh đại diện:** Ảnh đăng ký tại tab này lưu trong kho bảo vệ nội bộ (`tp_anh_khuon_mat_bao_ve`, chỉ phục vụ qua `/tp/attendance/face/photo/<id>` với `Cache-Control: no-store, private` và kiểm quyền backend). Đổi avatar hồ sơ **không** làm thay đổi khuôn mặt trên máy chấm công, và tải ảnh khuôn mặt **không** ghi đè avatar.
- **Các cột hiển thị (10 cột):** Nhân viên, Mã NV TPD, Phòng ban, Mã PIN, Thiết bị, Trạng thái mong muốn trên TPD, Trạng thái đã xác nhận trên thiết bị, Đồng bộ thành công cuối, Lỗi gần nhất, Thao tác.
- **10 trạng thái tách biệt (không gộp chung một nhãn “Đã đồng bộ”):**
  1. `Chưa đăng ký` (`unregistered`)
  2. `Chờ gửi` (`pending_send`)
  3. `Đang xử lý` (`processing`)
  4. `Đã xác nhận trên thiết bị` (`confirmed` — chỉ chuyển khi đã đọc lại `BIODATA ≥ 1` từ máy)
  5. `Chờ gỡ tạm thời` (`pending_suspend`)
  6. `Đã gỡ tạm thời` (`suspended`)
  7. `Chờ xóa` (`pending_delete`)
  8. `Đã xác nhận xóa` (`deleted_confirmed`)
  9. `Đồng bộ lỗi` (`error`)
  10. `Chưa xác minh được trạng thái thiết bị` (`unverified`)
- **Bộ lọc:** Tìm tên / mã NV / PIN, Phòng ban, Thiết bị, Trạng thái thiết bị, Trạng thái nhân sự (Tất cả / Đang hoạt động / Đã lưu trữ / Hồ sơ đã xóa chờ gỡ), và công tắc **Chỉ bản ghi cần xử lý**.
- **Thao tác chính:**
  - **Thêm dữ liệu khuôn mặt / Đổi ảnh:** Chọn nhân viên → kiểm tra mã NV & PIN ghép chính xác → chọn ảnh JPG/PNG/WEBP (tối thiểu `320×320 px`, tối đa `5 MB`, tự chuẩn hóa xem trước `480×640 JPEG`) → bấm **Đăng ký lên máy**. Khi thay ảnh, hệ thống tăng phiên bản dữ liệu (`data_version`) và giữ bản ảnh dự phòng (`rollback`) để khôi phục nếu máy thất bại.
  - **Làm mới trạng thái:** Gửi lệnh chỉ-đọc `INFO` + `DATA QUERY USERINFO`/`BIODATA` để đối soát trạng thái thật trên máy (không ghi/xóa bất kỳ khuôn mặt nào).
  - **Thử lại thao tác lỗi:** Gửi lại các tác vụ lỗi/timeout trong phạm vi quyền của Admin hiện tại.
  - **Gỡ tạm / Khôi phục / Xóa mặt:** Nút **Xóa mặt** được tách riêng sau đường ngăn vùng nguy hiểm, luôn mở hộp thoại xác nhận ghi rõ tên nhân viên, mã PIN, thiết bị và phạm vi (chỉ xóa khuôn mặt + xóa sạch ảnh trong kho bảo vệ, giữ nguyên lịch sử chấm công & thẻ/vân tay).

---

## 4. Ma trận phân quyền 3 nhóm Admin & Nhân viên thường

| Chức năng / Endpoint | Admin tối cao (`supreme_admin`) | Admin hệ thống (`system_admin`) | Admin phân quyền (`admin`) | Nhân viên thường (`user`) |
|---|---|---|---|---|
| Thấy tab **Dữ liệu khuôn mặt** trong sidebar | Có | Có | Có | **Ẩn** |
| Xem danh sách, chi tiết, lịch sử thao tác (`tp_face_list`, `tp_face_detail`) | Có | Có | Có | **Chặn (`AccessError`)** |
| Xem ảnh bảo vệ (`GET /tp/attendance/face/photo/<id>`) | Có (`200`) | Có (`200`) | Có với NV thường & chính mình (`200`); chặn hồ sơ Admin khác (`403`) | **Chặn (`403`)** |
| Thêm / đổi / gỡ tạm / khôi phục / xóa khuôn mặt nhân viên thường | Có | Có | Có | **Chặn (`AccessError`)** |
| Thao tác khuôn mặt trên hồ sơ **Admin tối cao** | Có | **Chặn** (bảo vệ cấp Tối cao, DEC-076) | **Chặn** | **Chặn** |
| Thao tác khuôn mặt trên hồ sơ **Admin hệ thống / Admin phân quyền khác** | Có | Có (trừ Tối cao) | **Chặn** (bảo vệ ngang cấp, DEC-062) | **Chặn** |
| Quản trị kỹ thuật Gateway, cấu hình bí mật, xem log thô Gateway, cấp/thu quyền Admin | Có | Có | **Chặn** (chỉ Admin hệ thống / Tối cao) | **Chặn** |
| Ghi trực tiếp ORM (`create`/`write`/`unlink`) vào bảng `face.profile` / `face.blob` / `face.task` / `face.audit` | **Chặn (`deny_direct`)** — mọi thay đổi đi qua RPC nghiệp vụ đã kiểm khóa & ghi nhật ký | **Chặn** | **Chặn** | **Chặn** |

---

## 5. Kiểm kê thành phần ENTI đã gỡ bỏ & thành phần lịch sử được giữ

### 5.1. Thành phần ENTI đã gỡ / ngừng hoàn toàn

| Tầng | Thành phần | Hành động đã thực hiện | Bản sao lưu |
|---|---|---|---|
| Odoo `tp_hr_attendance` | `models/enti_client.py`, `models/enti_sync.py`, `models/enti_wizard.py`, `views/enti_views.xml`, `tests/test_enti_sync.py`, `tests/test_enti_image_sync.py`, `tests/test_enti_attendance_002.py` | Gỡ khỏi mã nguồn (`81424ede`); tách lớp dùng chung sang `models/attendance_sync_base.py`. | Lịch sử Git (`35b9232b`) |
| Odoo Cron & Nguồn | `tp_hr_attendance.ir_cron_enti_attendance_sync` (`id=32`), nguồn `enti_api` (`id=3`) | Cron tắt (`active=false`, hàm cron đổi thành no-op an toàn); nguồn chuyển `state='retired'`, `live_enabled=false`, chặn `unlink` để bảo toàn khóa ngoại lịch sử. | Backup DB `20261218T170224` |
| Docker / Biến môi trường | `TP_ENTI_SECRETS_FILE` trong `C:\TANPHAT-prod\docker-compose.yml`, `ops/config/docker-compose.prod.yml`, `ops/config/docker-compose.dev.yml` và tệp sống `C:\TANPHAT-prod\secrets\enti_secrets.json` | Gỡ khỏi compose và xóa tệp secret sống trên Production; bổ sung `TP_DEVICE_GATEWAY_SECRETS_FILE`. | `C:\TANPHAT-backups\enti-retire-20261218\enti_secrets.json.bak` & `docker-compose.yml.pre` |
| PAC-PC Windows | Tác vụ `\TPD-ENTI-Autostart`, tiến trình `Enti.exe` (`PID 10332`) & `ServerWatchdog.exe` (`PID 14576`), Firewall rule `{A4432FA0-3AB8-4317-B2CE-DC5349355ADD}` (`enti`) | Tắt tác vụ (`Disabled`), dừng chỉ 2 tiến trình ENTI (`0` tiến trình chạy), tắt riêng firewall rule ENTI, di chuyển `D:\enti.vn\Enti.exe` & `ServerWatchdog.exe` vào kho sao lưu. Không đụng thư mục cha, runtime dùng chung, `tp-9router`, Docker Desktop hay Hyper-V. | `C:\TANPHAT-backups\enti-retire-20261218\` (`enti-bin/`, `enti-db/DB.FDB`, `enti-cfg/`, `TPD-ENTI-Autostart.xml`, `enti-firewall-rule.json`) |

### 5.2. Thành phần lịch sử được giữ nguyên có chủ đích

- `tp.hr.attendance.day` (`tp_cham_cong_ngay`, `1,871` bản ghi), `tp.hr.attendance.enti.day` (`tp_du_lieu_may_cham_cong_ngay`, `1,883` bản ghi — bảng lớp dùng chung được giữ nguyên tên bảng/ID để tránh di dời rủi ro), `tp.hr.attendance.session` (`tp_phien_cham_cong`, `940` bản ghi), `tp.hr.attendance.correction` (`tp_dieu_chinh_cham_cong`, `37` bản ghi), `tp.request` (`tp_yeu_cau`, `47` bản ghi), `tp.hr.attendance.enti.employee.image` (`tp_anh_nhan_vien_may_cham_cong`, `39` bản ghi — giữ ở chế độ chỉ đọc để đối chiếu lịch sử, không dùng cho luồng đăng ký khuôn mặt mới).
- Bản ghi nguồn `tp.hr.attendance.source` (`id=3`, `kind='enti_api'`, `state='retired'`, `live_enabled=false`) được giữ lại để truy vết nguồn gốc các bản ghi công trước ngày 18/12/2026.

---

## 6. Kết quả kiểm thử & Biên nhận phát hành Production (`rel-20261218-005`)

### 6.1. Kiểm thử cục bộ & DEV (`tp_tanphat_test` & `tp-dev-odoo` / `tp-dev-device-gateway`)
- **Gateway unit tests (`services/tp_device_gateway/tests/test_gateway.py`):** **`13/13 PASS`** (gồm hàng đợi lệnh hai chiều, chống trùng/thay thế phiên bản, từ chối serial sai, cấp URL ảnh ngắn hạn lúc gửi & xóa sạch ảnh tạm ngay khi kết thúc, xác minh đọc lại `BIODATA` rỗng vs có mẫu, chống race condition callback `sent` → `succeeded`).
- **Odoo automated tests (`tp_tanphat_test`):** **`42/42 PASS`** (`0 failed, 0 errors`, gồm `tp_face_data`, `tp_device_gateway`, `TestAttendanceAccess`, `TestAttendanceLogic`, `TestBrandUrls`, `TestAttendanceCorrection`, `att_prune`, `tp_att_rollover`).
- **DEV Live Simulator E2E (`tp-dev-odoo` ↔ `tp-dev-device-gateway` ↔ ADMS Simulator):** **`PASS 100%`** — đăng ký ảnh `480×640` tải `12,580 B` JPEG qua URL tạm → xác minh `BIODATA v40.1` → `confirmed`; chấm công `ATTLOG` đồng thời thành công; lưu trữ nhân viên → `suspend_archive` → `suspended` (giữ ảnh trong kho bảo vệ); bỏ lưu trữ → `restore_unarchive` → `confirmed`; xóa vĩnh viễn → `delete_face` → `deleted_confirmed` & xóa sạch kho ảnh (`0` blob); chặn spoof Cloudflare `403`.
- **Playwright Chrome E2E 4 vai trò trên DEV (`pw_face_dev_verify.mjs`):** **`ok: true`** (`0` console errors, `0` page errors, `0px` tràn ngang mobile `390×844`):
  - Admin tối cao (`admin`), Admin hệ thống (`namvd`), Admin phân quyền (`dongtp`): đều thấy tab **Dữ liệu khuôn mặt**, đủ 10 cột vừa khung `1440×900`, tải ảnh bảo vệ `HTTP 200` (`Cache-Control: no-store, no-cache, must-revalidate, private`), modal tải ảnh báo lỗi tiếng Việt `InlineErrors` khi chọn tệp sai và hiện bản xem trước `480×640 JPEG` khi chọn ảnh hợp lệ, trang **Quản trị chấm công** không còn nút đồng bộ ENTI.
  - Nhân viên thường (`anhctt`): ẩn tab khuôn mặt (`0`), `GET /tp/attendance/face/photo/21` → **`403`**, RPC `tp_face_list` → **`AccessError`**.

### 6.2. Biên nhận phát hành Production (`https://tpdholding.vn`)
- **Tag / Commit:** `rel-20261218-005` / `1f22cb8a4745e3efac6f632c4c6c8acd0ef5d54a` (căn cứ `USER-STANDING-20261208-TPD-AUTO`).
- **Backup DB + Filestore tự động trước nâng cấp:** `C:\TANPHAT-backups\prod-env\20261218T170224` (`dump_bytes=10,966,276`, `dump_sha256=03C397E329D784060E35737F8F1FEF87A7B5136F97D414320DED2F49C0AB5953`, `toc_lines=17,864`, `filestore_sha256=29C5FAC056C32A909AE253CD3C9B975B8FA4C1B1C0CC0BAF7C2B954DF37178F1`).
- **Backup ENTI & cấu hình PAC-PC:** `C:\TANPHAT-backups\enti-retire-20261218\` (`DB.FDB`, `enti-cfg/`, `enti-bin/`, `enti_secrets.json.bak`, `docker-compose.yml.pre`, `gateway_queue.db.pre`, `TPD-ENTI-Autostart.xml`, `enti-firewall-rule.json`).
- **Images bất biến đang chạy:** `tanphat-one-prod:rel-20261218-005` (`healthy`) & `tp-device-gateway:rel-20261218-005` (`healthy`).
- **Kiểm công khai & bảo mật:** `https://tpdholding.vn/web/health` → `200`, `/dang-nhap` → `200`, cả 3 route `/tp/internal/device-gateway/{ingest,command-result,device-data}` qua Cloudflare → **`403`**, `ODOO_ERROR_LINES=0`.
- **Kiểm đối soát trực tiếp máy SenseFace 7B khi ENTI đã tắt (`ENTI_PROCS=0`):** chạy lệnh chỉ-đọc `tp_face_refresh_status` trên Production đọc lại trực tiếp từ máy thật `192.168.1.74` (`SN=8116244400150`, `ZAM70-NF70VA-Ver3.0.5`, `Ver 3.0.4S-20240809`) → **`39/39` tác vụ đọc lại hoàn tất (`verified=39`)**, tự động xác nhận **`38` nhân viên “Đã xác nhận trên thiết bị”** và **`1` nhân viên “Chưa đăng ký”**, đồng thời giữ nguyên 100% **`48` tài khoản / `48` mẫu khuôn mặt** sẵn có trên máy.
- **Bảo vệ hạ tầng (chỉ-đọc trước/sau):** `tp-9router` (`Up 7 hours (healthy)`, không restart), `tp-postgres` (`Up 7 hours (healthy)`), laptop `http://localhost:20128/` (`HTTP 200`), `vmms` (`Running`), `Get-VM -Name admin` (`not found` giống nhau trước/sau), ổ `C:` còn trống `39.24 GB`.

### 6.3. Phương án Rollback an toàn (không phát lại lệnh khuôn mặt cũ & không mất dữ liệu mới)
1. **Chặn phát lại lệnh khuôn mặt cũ trước khi rollback:**
   ```powershell
   docker exec tp-device-gateway python3 -c "import sqlite3; c=sqlite3.connect('/data/gateway_queue.db'); c.execute(\"UPDATE device_commands SET status='cancelled', pending_photo_b64='' WHERE status IN ('queued','sent')\"); c.commit()"
   ```
2. **Lùi image ứng dụng (không restore DB đè dữ liệu mới phát sinh):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\Projects\TANPHAT-ONE\scripts\tp_env_ctl.ps1 rollback -Target prod -Mode app -ToRelease rel-20261218-004
   ```
3. **Chỉ khôi phục ENTI dự phòng khi thật sự cần:** sao chép lại `Enti.exe`/`ServerWatchdog.exe` từ `C:\TANPHAT-backups\enti-retire-20261218\enti-bin\` về `D:\enti.vn\`, bật lại rule `{A4432FA0-3AB8-4317-B2CE-DC5349355ADD}` và đổi cổng SenseFace 7B từ `8091` về `8081`. Không bao giờ restore DB cũ đè lên công và đơn đã phát sinh sau thời điểm backup `20261218T170224`.
