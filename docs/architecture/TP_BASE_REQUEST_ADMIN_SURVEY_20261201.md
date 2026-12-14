# TANPHAT ONE — Khảo sát BASE Request bằng tài khoản quản trị (01/12/2026)

**Mã provenance:** `REF-BASE-REQUEST-20261201` — khảo sát đọc-only, bổ sung cho
`REF-BASE-REQUEST-20261029` trong [kiến thức nghiệp vụ Request](TP_BASE_REQUEST_BUSINESS_KNOWLEDGE.md).
**Người yêu cầu:** người dùng, trực tiếp trong phiên làm việc ngày 01/12/2026.
**Cách làm:** trình duyệt dựng sẵn trong Claude desktop, phiên do người dùng tự đăng nhập.
Chỉ xem, đọc DOM, đọc JSON trang đã nhúng sẵn (`Client.pageData`, `Client.groups`) và đọc
mã JavaScript phía client của BASE (không gọi hàm thao tác). Không tạo, gửi, lưu, duyệt,
từ chối, trả lại, chuyển tiếp, thu hồi, bình luận hay thay đổi dữ liệu. Popup "Ủy quyền tạm thời"
được mở để xem trường rồi đóng bằng **Hủy bỏ**. Việc mở chi tiết phiếu có thể làm BASE đánh dấu
thông báo là đã đọc với tài khoản này; đó là hiệu ứng phụ không tránh được khi xem.

**Không ghi vào tài liệu này:** tên người, username, email, số điện thoại, token, số tiền,
nội dung phiếu thật hay tệp đính kèm. Người duyệt được ghi theo **chức danh/vai trò** hiển thị
trên BASE; chức danh nào không hiển thị thì ghi "chưa xác minh".

## 0. Nhãn bằng chứng

| Nhãn | Nghĩa |
| --- | --- |
| `Observed-UI` | Nhìn thấy trên giao diện BASE trong phiên này |
| `Observed-JSON` | Đọc từ JSON trang BASE đã nhúng (cấu hình nhóm, dữ liệu phiếu) |
| `Client-code` | Đọc mã JS phía client của BASE; mô tả điều kiện hiển thị, **không** chứng minh backend BASE |
| `Not-observed` | Không xem được do quyền hoặc không có dữ liệu |
| `Proposed-TP` | Đề xuất cho TANPHAT ONE, chưa phải code |

## 1. Phạm vi và giới hạn của tài khoản khảo sát

- Tài khoản có vai trò **System Admin** của BASE (`Observed-JSON`), chức danh hiển thị
  "GĐ TADIC". Tài khoản **không phải quản trị app Request** và **không phải System owner**.
- Hệ quả: **không mở được trang cài đặt nhóm** (`groups/show/{id}` báo "Bạn không có quyền truy cập
  vào trang này", kể cả 2 nhóm tài khoản là chủ nhóm). Cấu hình nhóm trong tài liệu này đọc từ JSON
  mà BASE nhúng sẵn trong trang danh sách nhóm, nên đầy đủ trường nhưng chưa thấy màn hình chỉnh sửa.
- Danh sách phiếu chỉ gồm phiếu tài khoản này **được thấy** (người tạo, người duyệt, người theo dõi):
  **56 phiếu**, tạo từ 10/03/2026 đến 12/11/2026. Không đại diện toàn công ty.
- App Request trong Base Account: gói `REQUEST.STARTER`, hết hạn 25/01/2027, quản trị bởi
  System owners và một quản trị app (`Observed-UI`).

### 1.1 Cơ cấu đơn vị trên BASE (`Observed-JSON`)

Gốc `TANPHATJSC` và 10 đơn vị: Ban Giám đốc, Ban Quản trị – Tài chính, Ban Kinh Doanh,
Phòng Kỹ thuật, Phòng Thiết kế, Phòng BIM-QC, TADIC, TACICO, Nhà máy gạch 22/12,
Công ty CP Tafco Hà Nội. Có 51 tài khoản người dùng. Quan hệ "Quản lý trực tiếp" khai báo ở hồ sơ
Base Account; kiểu người duyệt `direct_manager` của Request lấy từ quan hệ này.

## 2. Danh sách đề xuất

### 2.1 Điều hướng và bộ lọc (`Observed-UI`, `Observed-JSON`)

- **Theo vai trò:** Tất cả · Gửi đến tôi (`role=receiving`) · Tôi gửi đi (`role=sending`) ·
  Đang theo dõi (`role=following`).
- **Theo nhóm:** nhóm được xếp vào "bộ" (Quan trọng, Hỗ trợ IT, TADIC, Các nhóm khác), có đánh sao
  ưu tiên; "Đề xuất trực tiếp" là nhóm đặc biệt.
- **Tab trạng thái** (tham số `s`): Tất cả · Đến lượt duyệt (`turn`) · Quá hạn (`overdue`) ·
  Chờ xử lý (`pending`) · Đã chấp thuận (`approved`) · Đã từ chối (`rejected`) ·
  Đã trả lại (`returned`) · Đã đánh dấu (`bookmark`) · Đã lưu nháp (`draft`).
- **Bảng Bộ lọc:** Tên · Nhóm · Trạng thái hiện tại · Tạo bởi (@) · Hoàn thành từ/đến ngày ·
  Thời hạn từ/đến ngày · Tạo từ/đến ngày · nút Cập nhật.
- **Một dòng:** sao đánh dấu · tiêu đề + tên nhóm + xem trước nội dung (các trường form nối
  "Nhãn: giá trị ·") · nhãn trạng thái · người tạo · chuỗi ảnh người duyệt có dấu ✓/✗ · ngày tạo
  (tooltip giờ) · chấm chưa đọc. Menu dòng: sao chép liên kết, mở tab mới. 20 dòng/trang.

### 2.2 Số liệu ẩn danh trên 56 phiếu nhìn thấy (`Observed-JSON`)

Trạng thái: 49 đã chấp thuận, 5 chờ xử lý, 2 từ chối, 0 trả lại, 0 nháp, 0 quá hạn;
1 phiếu đến lượt tài khoản này.

| Nhóm | Số phiếu | Trung vị giờ tạo → duyệt xong | Có ý kiến người duyệt | Có sửa sau tạo | Có chuyển tiếp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Đề xuất trực tiếp | 19 | 1,2 | 4 | 4 | 0 |
| Tạm ứng, thanh toán tiền | 9 | 0,6 | 3 | 1 | 0 |
| IT help desk | 9 | 1,7 | 1 | 0 | 0 |
| [TADIC] Tạm ứng, thanh toán | 8 | 21,2 | 3 | 1 | 0 |
| Mua phần mềm & thiết bị điện tử | 5 | 0,7 | 1 | 0 | 0 |
| Duyệt công văn | 3 | 4,9 | 1 | 0 | 2 |
| [Tấn Phát] Tạm ứng, thanh toán | 2 | 2,1 | 0 | 1 | 0 |
| Đề nghị đi công tác | 1 | 141,9 | 0 | 0 | 0 |

Nhận xét: "Đề xuất trực tiếp" (người tạo tự chọn người duyệt) chiếm tỷ trọng lớn nhất; tài chính và
IT là hai nhóm cấu hình dùng nhiều nhất. Hầu hết phiếu có 1–2 người duyệt.

## 3. Mô hình dữ liệu phiếu (`Observed-JSON`)

| Thành phần | Quan sát |
| --- | --- |
| Định danh | `id` số; mã đề xuất hiển thị = `id`; bộ đếm tự động (`counter`) **tắt** ở mọi nhóm |
| Nhóm | `group_id` (`0` = Đề xuất trực tiếp) |
| Trạng thái | `status`: `0` Chờ xử lý · `10` Đã chấp thuận · `-10` Đã từ chối · `-1` Đã trả lại (enum trong client code); nháp là danh sách riêng |
| Người duyệt | `owners[]` với `approved` = `1` đã duyệt · `0` chờ · `-1` từ chối; `approvals[]`, `rejecters[]` |
| Khối duyệt | `data.block_approvers[]` (id, type, workflow, name) và cặp `approver_<khối>` / `origin_approver_<khối>` (người thực tế so với người gốc, dùng khi chuyển quyền) |
| Kết quả duyệt | `data.list_approved[]` (người, thời điểm, **ý kiến**), `data.final_approved` |
| Thời hạn | `deadline` (epoch, `0` = không có) = thời điểm tạo + SLA nhóm; cờ `overdue`, `urgent` |
| Khác | `invalidate` (vô hiệu lực), `bookmark`, `following/sending/receiving`, `tags`, `files`, `posts` |
| Dòng thời gian | `results[]`: `action`, `since`, người, `note`, `data` |

Hành động thấy trong lịch sử thật: `request:created` (56), `approved` (93, có thể kèm ý kiến),
`request:edited` (12, người tạo sửa khi chưa ai duyệt), `forward` (2, `data.approved` = 0/1 và
`forwarder[]`), `request:failed` (2, tức từ chối; **lý do không bắt buộc**, 1/2 phiếu không có lý do).

API client có thêm (`Client-code`): `returned` (trả lại, có lý do), `transfer.approver` (chuyển quyền
duyệt, bắt buộc chọn người + ý kiến; người chuyển mất quyền với phiếu trừ khi là người theo dõi),
`invalidate`, `remove` / `remove.owner`, `duplicate`, `edit`, `draft`, `resend`, `approve.auto`,
`forward.sla`, `import.table`, `sign/generate.*`, `group/approval.reorder`.

## 4. Chi tiết phiếu

### 4.1 Bố cục (`Observed-UI`)

Ba cột: danh sách bên trái · nội dung giữa · bảng điều phối bên phải.

- **Đầu phiếu:** tiêu đề, trạng thái, sao đánh dấu, menu ▾.
- **THÔNG TIN ĐỀ XUẤT:** Mã đề xuất · Người tạo (kèm chức danh/vai trò) · Nhóm (kèm kiểu luồng
  "Duyệt lần lượt" / "Duyệt đồng thời") · Thời gian tạo · Cập nhật gần nhất · Thời hạn ·
  Nội dung (khi nhóm không có form).
- **THÔNG TIN KHÁC (MẪU ĐĂNG KÝ ĐỀ XUẤT):** các trường form đánh số, dấu `*` bắt buộc.
- **TÀI LIỆU ĐÍNH KÈM:** tên, dung lượng, thời điểm, Tải xuống, Tải xuống tất cả.
- **CÔNG VIỆC:** tạo việc ngay từ phiếu, gắn @ để giao (liên thông Base Wework).
- **LIÊN KẾT:** thêm liên kết tới nhiệm vụ/đề xuất/công việc khác.
- **THẢO LUẬN:** ô bình luận + đính kèm; luồng gồm cả sự kiện hệ thống ("X đã duyệt") kèm
  "Approver comments", nút Thích, số trả lời, "Tải thêm thảo luận trước".
- **Cột phải:** NGƯỜI XÉT DUYỆT (chức danh, biểu tượng trạng thái, số ý kiến) · nút
  "Tiến trình của người duyệt" · "Xem N ý kiến của người duyệt" · NGƯỜI THEO DÕI (thêm, Bỏ theo dõi) ·
  HÀNH ĐỘNG CHÍNH (dòng thời gian tạo/duyệt/từ chối) · LỊCH SỬ HOẠT ĐỘNG (nhật ký chi tiết, ví dụ
  thêm người theo dõi).
- **Popup Tiến trình người duyệt:** tổng số người duyệt, kiểu luồng; mỗi dòng: trạng thái,
  người duyệt + chức danh, trạng thái thời gian ("Trong thời hạn"), **Thực tế/SLA (giờ)**, thời hạn.

### 4.2 Nút thao tác khi đến lượt duyệt (`Observed-UI` + `Client-code`)

| Nút | Popup | Ghi chú |
| --- | --- | --- |
| **Chấp thuận** | "Ý kiến phê duyệt" + các trường form gắn riêng cho khối duyệt đó | Nút xác nhận "Bạn đã chấp thuận đề xuất này" |
| **Chuyển tiếp** | Chọn người nhận (+ SLA giờ nếu nhóm bật), Ý kiến | Hai lựa chọn: **Chuyển tiếp** (chưa duyệt) / **Chấp thuận và chuyển tiếp** |
| **Từ chối** | Ý kiến + trường form gắn cho hành động từ chối | Lý do chỉ bắt buộc khi nhóm bật |
| Hoàn trả | "Trả đề xuất" kèm ý kiến | Chỉ hiện khi nhóm bật trả lại **và** phiếu đã có ít nhất một người duyệt (`Client-code`); **mọi nhóm hiện tắt** |
| Chuyển quyền duyệt | Chọn người duyệt mới + ý kiến bắt buộc | **Mọi nhóm hiện tắt** |

### 4.3 Menu ▾ theo vai trò (`Observed-UI` + `Client-code`)

| Mục | Ai thấy / điều kiện |
| --- | --- |
| Sao chép đường dẫn, Xem ở tab mới | Mọi người xem được phiếu |
| In đề xuất · In đề xuất và thảo luận | Mọi người, trừ khi nhóm tắt |
| In theo mẫu Word/PDF | Nhóm có mẫu; tùy nhóm chỉ cho in sau khi duyệt xong |
| In theo mẫu với QR · In file đính kèm (.doc/.docx/.pdf) với QR | Chỉ khi **đã chấp thuận** |
| Đánh dấu / Bỏ đánh dấu | Người đang theo dõi phiếu |
| Nhân bản đề xuất | **Người tạo** |
| Chỉnh sửa đề xuất | Người tạo, **chưa ai duyệt**, trạng thái chờ hoặc trả lại |
| Xóa đề xuất | Người tạo khi chờ và chưa ai duyệt; System owner trong trường hợp khác |
| Vô hiệu lực đề xuất | **Quản trị app**, phiếu đã chấp thuận và chưa vô hiệu lực |
| Lịch sử webhook · Lịch sử chuyển tiếp | Nhóm có cấu hình / phiếu đã kết thúc |
| Thêm nhiều người theo dõi | Theo quyền sửa người theo dõi của nhóm |
| Tạo file trình ký | Chỉ khi bật ký số (**mọi nhóm tắt**) |

### 4.4 Hành vi luồng đã thấy trên dữ liệu thật (`Observed-JSON`)

- **Tuần tự:** người duyệt lần lượt; ý kiến lưu theo từng người; người cuối là `final_approved`.
- **Đồng thời (song song):** tất cả người duyệt phải chấp thuận (ví dụ 3/3); **một người từ chối
  thì cả phiếu bị từ chối ngay**, kể cả khi người khác chưa xử lý.
- **Chuyển tiếp:** người duyệt thêm người duyệt mới vào phiếu, có thể kèm chấp thuận; lịch sử ghi
  "đã chấp thuận và chuyển tiếp tới …".
- **Sửa phiếu** trước khi có người duyệt được ghi `request:edited`; JSON danh sách không giữ bản
  trước/sau (chưa thấy diff).
- Người duyệt dùng ý kiến để **điều chỉnh số tiền/điều kiện** khi chấp thuận; BASE không có trường
  có cấu trúc cho "số được duyệt", tức kết quả duyệt thực chất nằm trong văn bản tự do.

## 5. Cấu hình nhóm (biểu mẫu, quy trình, người duyệt)

### 5.1 Các thuộc tính cấu hình BASE hỗ trợ (`Observed-JSON` + `Client-code`)

- **Kiểu người duyệt:** `direct_manager` (quản lý trực tiếp) · `fixed_approver` (một người cố định,
  có tên vai trò) · `fixed_approvers` (nhiều người) · `flexible_approver` (người tạo chọn, có tên khối,
  bắt buộc hay không, danh sách giới hạn) · `conditional_approver` · `role_approver`.
- **Luồng:** `sequential` (lần lượt) · `parallel` (đồng thời) · `complex` (theo khối);
  `approval_flow_priority_order` = first/last; `supreme` (người duyệt tối cao).
- **SLA:** giờ theo nhóm, SLA từng người, theo bảng công, có tính Chủ nhật hay không, cho người tạo sửa SLA.
- **Form tùy chỉnh:** kiểu `text`, `textarea`, `int`, `date`, `select`, `filebox`, bảng nhập, công thức,
  điều kiện hiển thị; trường có thể gắn cho **khối duyệt** hoặc **hành động** (chấp thuận/từ chối).
- **Người theo dõi:** cố định theo nhóm + **theo điều kiện** (ví dụ phòng ban người tạo = X thì thêm Y);
  quyền sửa người theo dõi: mọi người / chỉ người duyệt.
- **Khác:** bắt buộc ý kiến theo hành động (approve/reject/forward), cho trả lại, cho chuyển quyền,
  mẫu in Word + vị trí QR, chỉ in mẫu sau duyệt, khóa sửa bình luận sau duyệt, cho người theo dõi/người duyệt
  xuất Excel, giới hạn nhóm theo đơn vị (`teams`), bộ đếm số phiếu, webhook, ký số, tự duyệt kèm lý do.

### 5.2 Cấu hình thực tế của 15 nhóm (`Observed-JSON`)

Mọi nhóm đang có: trả lại **tắt**, chuyển quyền **tắt**, ký số **tắt**, bắt buộc ý kiến **tắt**,
bộ đếm **tắt**, duyệt hàng loạt **tắt**, không có webhook.

| Nhóm BASE | Luồng | SLA | Chuỗi người duyệt cấu hình | Biểu mẫu | Mẫu in | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- |
| Đề xuất trực tiếp | Đồng thời | — | Người tạo @tag người duyệt + người theo dõi | Tiêu đề, nội dung, tệp | — | Nhóm dùng nhiều nhất |
| Đơn từ | Lần lượt | 24h | Quản lý trực tiếp | Họ tên*, Bộ phận*, Lý do nghỉ*, Ngày bắt đầu*, Ngày kết thúc*, Người nắm việc* | Word | Hướng dẫn: QLTT là trưởng phòng → lãnh đạo phụ trách; 4 luật theo dõi theo phòng ban |
| Đề nghị đi công tác | Lần lượt | 24h | 3 khối người tạo chọn: (khối 1) → "Người duyệt" → "Ban Giám đốc" | Họ tên*, Bộ phận*, Đề nghị*, Lý do*, Ngày bắt đầu*, Ngày kết thúc, Phương tiện*, Yêu cầu khác | Word | 4 luật theo dõi |
| Photo, in ấn, chuyển phát nhanh | Lần lượt | 24h | "Quản lý trực tiếp" (người tạo chọn) → Phó phòng Kế toán | Họ tên*, Bộ phận*, Đề nghị cụ thể*, Thời gian*, Giao sản phẩm* | Word | Khóa sửa bình luận sau duyệt |
| Mua sắm văn phòng phẩm | Lần lượt | 24h | Quản lý trực tiếp → Phó phòng Kế toán | Họ tên*, Bộ phận*, Đề nghị*, Cụ thể, Lý do*, Vấn đề khác | Word | |
| Phiếu giao việc | Lần lượt | 24h | Quản lý trực tiếp → Tổng giám đốc → lãnh đạo cố định (chức danh chưa xác minh) | Số phiếu, Ngày giao, Dự án*, Bước*, CĐT, Lãnh đạo phụ trách*, GĐDA*, Chủ trì TK*, Thầu phụ TK, Chủ trì KS*, Thầu phụ KS, Ghi chú*, Tiến độ chung* | Word | Không thông báo tuần tự |
| Tạm ứng, thanh toán tiền | Lần lượt | 24h | "Người duyệt" (người tạo chọn) → Tổng giám đốc | Họ tên*, Bộ phận*, Đề nghị cụ thể*, Lý do* | Word | **Hướng dẫn ghi 3 cấp** (Chủ trì → GĐ dự án → TGĐ) **khác cấu hình 2 khối**; 4 luật theo dõi |
| [TADIC] Tạm ứng, thanh toán | Lần lượt | — | GĐ TADIC → Phó TGĐ | Tự do | — | Giới hạn đơn vị TADIC |
| [Tấn Phát] Tạm ứng, thanh toán | Lần lượt | — | GĐ TADIC → Tổng giám đốc | Tự do | — | |
| [TACICO] Đề nghị thanh toán | Lần lượt | — | Người duyệt cố định (chức danh chưa xác minh) → Giám đốc TACICO | Tự do | — | |
| Duyệt công văn | **Đồng thời** | 12h | "Khối quản lý" (người tạo chọn nhiều người) | Tự do | — | Hướng dẫn: trình TGĐ trước khi GĐ dự án ký; QLTT là GĐ dự án; chỉ người duyệt sửa người theo dõi |
| Phiếu yêu cầu mượn con dấu | Lần lượt | — | Quản lý trực tiếp → Phó phòng Kế toán | 1 trường văn bản* | — | Chỉ in mẫu sau duyệt |
| Đề xuất mượn xe công tác | Lần lượt | — | "Trưởng phòng" (người tạo chọn) → Phó phòng Kế toán | Tự do | — | Hướng dẫn: Trưởng phòng phụ trách → Phó phòng Tài chính; 6 luật theo dõi |
| Mua phần mềm & thiết bị điện tử | Lần lượt | — | Quản lý trực tiếp → Phó TGĐ | Tự do | — | |
| IT help desk | Lần lượt | 24h | Quản lý trực tiếp → GĐ TADIC | Bộ phận* (8 lựa chọn), Nội dung cần hỗ trợ*, Mức ưu tiên* (Khẩn cấp 1–2 ngày / Cao 3–4 ngày / Thường trong tuần), ID điều khiển từ xa, Ảnh chụp lỗi (tệp) | — | **Rủi ro: người dùng nhập ID kèm mật khẩu điều khiển từ xa vào văn bản tự do** |
| Đề nghị đặt vé máy bay (bộ HAAN) | — | — | Quản lý trực tiếp → cố định | — | — | **Đã tắt** (`status=-1`) |

### 5.3 Ủy quyền và phân quyền

- **Phân quyền app** (`Observed-UI`, `Client-code`): System owner > quản trị app Request (sửa/nhân bản/xóa
  nhóm, xuất Excel, webhook, mở trang cài đặt nhóm, vô hiệu lực phiếu) > chủ nhóm (danh sách
  `owners` của nhóm; **tài khoản khảo sát là chủ 2 nhóm nhưng vẫn không vào được trang cài đặt**) >
  người duyệt / người theo dõi / người tạo theo từng phiếu. Mọi nhóm `privacy=0`.
- **Ủy quyền tạm thời** (Base Account, `Observed-UI`): popup gồm "Ủy quyền cho" (@người), Từ ngày,
  Đến ngày; nút Lưu tùy chọn. Chưa xác minh cách Request áp dụng ủy quyền này (`Not-observed`).
- **Chuyển quyền duyệt trên từng phiếu:** có trong client code nhưng mọi nhóm tắt.

## 6. Đối chiếu với `tp_request` hiện có

Đối chiếu với source `tp_request` 20.0.2.1.0 đã phát hành (`dcfffb03`) và đợt 20.0.2.2.0 **đang
có trong working tree, chưa commit** (danh mục loại, trường tùy chỉnh có điều kiện và phiên bản,
SLA theo lịch làm việc, bookmark, xuất xlsx, việc liên kết).

| Năng lực | BASE | `tp_request` | Khoảng trống |
| --- | --- | --- | --- |
| Nhiều bước duyệt cố định theo loại | Có | Có (`step_ids`, `specific_users`, `direct_manager`, `department_manager`, `project_lead`, `admin_group`) | Cần cấu hình chuỗi theo chức danh như BASE |
| Duyệt đồng thời "tất cả phải duyệt" | Có | Chỉ `any_one` | **Thiếu** |
| Người tạo tự chọn người duyệt | Có (đề xuất trực tiếp, khối linh hoạt) | Không; DEC-066 cấm nhân viên tự chọn | **Xung đột quyết định**, cần người dùng chốt |
| Chuyển tiếp / Chấp thuận và chuyển tiếp | Có | Chỉ "Chuyển lên admin" của trưởng phòng | **Thiếu** chuyển tiếp tổng quát |
| Trả lại bổ sung | Có (đang tắt) | Có, lý do bắt buộc | TP mạnh hơn |
| Từ chối | Lý do tùy chọn | Lý do bắt buộc | Giữ TP |
| Rút/hủy trước khi xong | Xóa phiếu | Rút có lý do + lịch sử | Giữ TP |
| Sửa khi chưa ai duyệt | Có, sửa tại chỗ | Chỉ nháp/trả lại | Cần "Rút về sửa" có phiên bản |
| Nhân bản | Từ mọi phiếu của mình | Chỉ từ phiếu bị từ chối | **Thiếu** |
| Ý kiến khi chấp thuận | Có, có thể bắt buộc | `note` tùy chọn | Thiếu cấu hình bắt buộc theo loại |
| Trường do người duyệt điền | Có | Không | P3 |
| Tiến trình người duyệt + Thực tế/SLA | Có | Có `due_at`/`sla_hours` theo bước | **Thiếu** màn hình tiến trình |
| Người theo dõi mặc định / theo phòng ban người gửi | Có | Chỉ chọn tay trên phiếu | **Thiếu** |
| Gửi đến tôi / Tôi gửi / Đang theo dõi + tab trạng thái + bộ lọc ngày | Có | Phần lớn có (sidebar/tab/filter) | Kiểm đủ "Hoàn thành từ/đến", "Thời hạn từ/đến" |
| In phiếu theo mẫu + QR xác thực | Có | Không | **Thiếu** |
| Vô hiệu lực sau duyệt | Có (quản trị app) | Không | **Thiếu**, cần chốt |
| Ủy quyền duyệt theo khoảng ngày | Có (Base Account) | Chỉ Admin hệ thống chuyển giao | **Thiếu**, cần chốt |
| Thảo luận, tệp, việc liên kết | Có | Có bình luận, tệp, một việc liên kết | Đủ dùng |
| Bước thực hiện sau duyệt, đối chiếu thực chi | Không | Có | TP mạnh hơn |
| Snapshot cấu hình/tuyến, phiên bản, idempotent | Không thấy | Có | TP mạnh hơn |

## 7. Kết luận phân tích

1. BASE mạnh ở **cấu hình nhanh theo nhóm** (chuỗi người duyệt theo chức danh, người theo dõi theo
   điều kiện, mẫu in) và **thao tác của người duyệt** (chuyển tiếp, ý kiến, tiến trình SLA). TPONE
   mạnh ở **kiểm soát** (snapshot, phiên bản, lý do bắt buộc, chống tự duyệt, bước thực hiện, đối chiếu
   thực chi, phân quyền backend).
2. Thói quen thực tế của công ty dựa nhiều vào **"Đề xuất trực tiếp" do người tạo chọn người duyệt**.
   DEC-066 hiện chặn điều này. Đây là điểm cần người dùng quyết định rõ trước khi thay BASE.
3. Một số quy trình thực tế **lệch giữa hướng dẫn và cấu hình** (ví dụ tạm ứng/thanh toán ghi 3 cấp nhưng
   cấu hình 2 khối). Khi đưa vào TPONE phải chốt lại chuỗi duyệt thật với chủ quy trình, không chép
   máy móc cấu hình BASE.
4. Kết quả duyệt (số tiền được duyệt, điều kiện) đang nằm trong ý kiến tự do. TPONE nên có trường có
   cấu trúc cho "giá trị được duyệt" ở loại tài chính, không suy từ ý kiến.
5. Biểu mẫu IT help desk đang thu mật khẩu điều khiển từ xa dạng văn bản. TPONE không được có trường
   mật khẩu và nên cảnh báo khi phát hiện mẫu chuỗi giống mật khẩu.
6. DEC-013 (BASE là nơi duyệt chính thức giai đoạn đầu) vẫn hiệu lực. Bổ sung năng lực cho
   `tp_request` không tự đổi nơi duyệt chính thức; việc chuyển hẳn sang TPONE cần quyết định riêng.

Prompt triển khai: REQ-BASE-PARITY-001 (`CLAUDE_REQ_BASE_PARITY_001.md`, đã lưu lịch sử Git).
