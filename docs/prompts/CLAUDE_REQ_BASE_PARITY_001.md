# REQ-BASE-PARITY-001 — Đưa Yêu cầu phê duyệt TANPHAT ONE đạt năng lực BASE Request đang dùng

Làm việc trong `C:\TANPHAT ONE`. Phân hệ: **Yêu cầu phê duyệt** (`custom_addons/tp_request`).

**Trạng thái prompt:** `PROMPT_READY_NOT_IMPLEMENTED` — viết ngày 01/12/2026 từ khảo sát thực tế
[TP_BASE_REQUEST_ADMIN_SURVEY_20261201.md](../architecture/TP_BASE_REQUEST_ADMIN_SURVEY_20261201.md)
(`REF-BASE-REQUEST-20261201`). Đọc kỹ tài liệu khảo sát trước khi code; prompt này chỉ tóm tắt.

## 1. Mục tiêu

Công ty đang duyệt đề xuất trên BASE Request với 14 nhóm hoạt động. Bổ sung cho `tp_request`
những năng lực BASE có và người dùng đang dùng thật, nhưng **giữ các kiểm soát TANPHAT ONE đã có**:
snapshot cấu hình/tuyến, phiên bản, lý do bắt buộc khi trả lại/từ chối, chống tự duyệt,
định tuyến theo DEC-066, bước thực hiện sau duyệt và đối chiếu thực chi.

Thứ tự ưu tiên theo mức dùng thật trên BASE (56 phiếu khảo sát): đề xuất trực tiếp (19),
tạm ứng/thanh toán (19 trên 3 nhóm), IT help desk (9), mua thiết bị (5), duyệt công văn (3).

Kết quả phải **thấy được trên UI native Odoo** (OWL trong `tp_request`), có test và bằng chứng,
không chỉ sửa tài liệu.

## 2. Căn cứ và ranh giới bắt buộc

- `AGENTS.md`, `.agents/skills/tanphat-odoo-delivery/SKILL.md`, `docs/PROJECT_STATUS.md`,
  `docs/AI_CHANGE_WORKFLOW.md`, `docs/DECISIONS.md` (nhất là **DEC-013, DEC-053/054, DEC-061,
  DEC-062, DEC-066, DEC-068**), `docs/ROADMAP.md`, `docs/HANDOFF_TEMPLATE.md`.
- [Kiến thức nghiệp vụ Request](../architecture/TP_BASE_REQUEST_BUSINESS_KNOWLEDGE.md) §5.1 (tuyến
  DEC-066 đã triển khai) và [sổ nghiên cứu](../architecture/TP_REFERENCE_RESEARCH_AND_HANDOFF.md).
- [Quy chuẩn bộ lọc DEC-044](../ui/TP_TABLE_FILTER_STANDARD.md) + inventory;
  [FORM-VALIDATION-001](../ui/TP_FORM_VALIDATION_STANDARD.md) (OWL dùng `InlineErrors` + `saveError`).
- **DEC-013 vẫn hiệu lực:** việc bổ sung năng lực không tự biến TPONE thành nơi duyệt chính thức thay
  BASE. Không xây connector/API BASE, không nhập phiếu thật từ BASE.
- **DEC-066 là mặc định:** nhân viên/phó phòng không tự chọn người duyệt; Admin ủy quyền chỉ xử lý
  khi được chọn; Admin hệ thống (admin gốc) luôn nhận và giám sát; chống tự duyệt. Mọi tính năng mới
  phải giữ các bất biến này, trừ khi người dùng mở cổng Q2 ở mục 3.
- Điều chỉnh công (`attendance_correction`) giữ luồng riêng (DEC-060/061/068), **không** áp
  chuyển tiếp, duyệt đồng thời, nhân bản hay vô hiệu lực cho loại này.
- Mọi quyền nằm ở backend; ẩn nút không phải bảo mật. Không đưa tên người, login, email hay
  số tiền thật vào seed, test, ảnh hay tài liệu.

## 3. Cổng quyết định của người dùng

Prompt chạy được với **mặc định an toàn** dưới đây. Nếu người dùng đã chốt khác thì làm theo chốt
mới và ghi DEC. Không tự mở cổng thay người dùng.

| Mã | Câu hỏi | Mặc định khi chưa chốt |
| --- | --- | --- |
| Q1 | TPONE có thay BASE làm nơi duyệt chính thức không, từ ngày nào? | Chưa. Xây năng lực, DEC-013 giữ nguyên |
| Q2 | Người gửi có được tự chọn người duyệt như "Đề xuất trực tiếp"/khối linh hoạt của BASE không? | **Không** (DEC-066). Không làm mục 5.3-c |
| Q3 | Ai được nhận chuyển tiếp? | Người dùng nội bộ đang hoạt động cùng công ty của phiếu, trừ người gửi và chính người chuyển |
| Q4 | Ai được vô hiệu lực phiếu đã duyệt? | Chỉ Admin hệ thống, bắt buộc lý do, chặn khi đã đối chiếu thực chi |
| Q5 | Có làm ủy quyền duyệt theo khoảng ngày không? | Chưa (Đợt 3) |
| Q6 | Ba nhóm thanh toán theo đơn vị (TADIC / Tấn Phát / TACICO) gộp hay tách? | Tách 3 loại, để **không hoạt động** đến khi Admin gán người duyệt |
| Q7 | Chuỗi duyệt thật của Tạm ứng/Thanh toán (hướng dẫn BASE ghi 3 cấp, cấu hình 2 khối) | Trưởng phòng (DEC-066) → bước "Tổng giám đốc" để trống chờ gán; không tự thêm GĐ dự án |

## 4. Baseline trước khi sửa

1. `git status`: working tree đang có đợt **`tp_request` 20.0.2.2.0 chưa commit** của phiên khác
   (danh mục `request_types_catalog.xml`, `custom_fields/`, `migrations/20.0.2.2.0/`,
   `tests/test_request_v22.py`, SLA theo lịch làm việc, xuất xlsx). **Không ghi đè, không commit thay.**
   Nếu đợt đó chưa được chủ phiên commit/phát hành, dừng và báo người dùng; chỉ làm tiếp khi
   người dùng xác nhận đợt 20.0.2.2.0 đã chốt (đã commit hoặc giao lại cho phiên này).
2. Chạy `scripts/ai_workflow.py start`; nếu còn checkpoint của phiên khác thì không xóa/ghi đè.
3. Đọc `models/request_common.py` (enum), `models/request_type.py`
   (`_tp_resolve_route_preview`, `_tp_resolve_approvers`), `models/request_record.py`
   (`action_approve_step`, `action_return`, `action_reject`, `action_escalate_to_admin`,
   `action_transfer_approver`, `action_clone_from_rejected`, `tp_detail_data`, `tp_list_data`,
   `tp_sidebar_counts`), OWL `detail/`, `list/`, `admin/`, `create/`.
4. Chạy test hiện có của `tp_request` làm baseline (route DEC-066 + v22) và ghi số pass.

## 5. Phạm vi

### 5.1 Đợt 1 — bắt buộc trong prompt này

**A. Duyệt đồng thời "tất cả phải chấp thuận"** (BASE: Duyệt công văn)

- Thêm `approval_policy = 'all_required'` bên cạnh `any_one`. Lưu quyết định **từng người** trên bước
  bằng model con mới (ví dụ `tp.request.step.decision`: step, user, decision, note, decided_at,
  acting_for_user_id để dành cho ủy quyền sau này).
- Bước xong khi mọi người được giao (snapshot lúc bước kích hoạt) đều chấp thuận. **Một người từ chối →
  cả phiếu từ chối ngay**; một người trả lại → phiếu về "Trả lại bổ sung" nếu loại cho phép. Quyết định
  còn chờ của người khác ghi `skipped`. Mỗi người chỉ quyết định một lần cho mỗi phiên bản hồ sơ.
- Console cấu hình loại cho chọn cơ chế theo bước. Cảnh báo cấu hình khi `all_required` chỉ có 1 người.
- Dữ liệu cũ mặc định `any_one`, hành vi không đổi.

**B. Chuyển tiếp và "Chấp thuận và chuyển tiếp"** (BASE: nút Chuyển tiếp)

- `action_forward(user_ids, note, approve=False, expected_version=None)` cho người đang đến lượt
  (hoặc Admin hệ thống can thiệp có lý do, ghi `admin_intervene`). Người nhận theo Q3, kiểm ở backend.
- **Chuyển tiếp (không duyệt)** ở bước `any_one`: chèn một bước "Chuyển tiếp" ngay sau và cho chạy
  trước; bước của người chuyển trở lại chờ, được kích hoạt lại khi bước chuyển tiếp chấp thuận
  (đúng hành vi đã thấy trên BASE: người nhận duyệt trước, người chuyển duyệt sau).
- **Chấp thuận và chuyển tiếp**: ghi chấp thuận của người chuyển, chèn bước chuyển tiếp ngay sau rồi
  đi tiếp tuyến cũ.
- Ở bước `all_required`: người nhận được thêm làm thành viên bắt buộc của **cùng bước**; người chuyển
  giữ trạng thái chờ (Chuyển tiếp) hoặc đã chấp thuận (Chấp thuận và chuyển tiếp).
- Người nhận từ chối → phiếu từ chối; trả lại theo cấu hình loại. Giới hạn độ sâu chuyển tiếp mỗi
  phiên bản (mặc định 3), chặn trùng người đang chờ, chặn người gửi, chính mình, tài khoản khóa/ngoài.
- Bước chèn dùng rule instance-only mới (ví dụ `forwarded_user`), **không** xuất hiện trong console
  cấu hình. "Chuyển lên admin" của trưởng phòng (DEC-066) giữ nguyên, không gộp.
- Cờ loại `allow_forward` (mặc định bật, tắt cứng cho `attendance_correction`). Lịch sử `forward`
  / `approve_forward` ghi người nhận, ý kiến, có duyệt hay không; thông báo người nhận.

**C. Người theo dõi mặc định và theo điều kiện** (BASE: followers + conditional followers)

- Trên loại: `default_follower_user_ids` và luật theo dõi theo **phòng ban người gửi** (department →
  users). Áp lúc gửi, lưu vào phiếu và đánh dấu nguồn (thủ công / mặc định / theo luật) để audit.
- `follower_edit_policy`: người gửi và người duyệt / chỉ người duyệt / khóa; kiểm ở backend.
- Người theo dõi chỉ đọc; không được duyệt; giữ nguyên rule hiện có về xem số tiền và tệp, không nới quyền.

**D. Ý kiến phê duyệt và tiến trình người duyệt**

- Hộp thoại Chấp thuận luôn có ô "Ý kiến phê duyệt". Cờ loại `require_note_on` (chấp thuận /
  chuyển tiếp) bắt buộc ý kiến khi bật; trả lại/từ chối vẫn bắt buộc lý do như hiện tại.
- Ý kiến hiện trong lịch sử, trong khối thảo luận ("Ý kiến người duyệt") và trong tiến trình.
- Popup/khối **Tiến trình người duyệt** trên chi tiết: từng bước và từng người: trạng thái, thời điểm
  quyết định, **thực tế/SLA (giờ làm việc, dùng bộ tính SLA của 20.0.2.2.0)**, hạn, Trong hạn/Quá hạn,
  ý kiến. Dòng danh sách hiển thị chuỗi người duyệt với dấu trạng thái như BASE.

**E. Danh mục loại khớp 14 nhóm BASE** (chỉ cấu hình, không dữ liệu thật)

Cập nhật seed/catalog (noupdate, migration an toàn) theo bảng dưới. Bước cần người cụ thể dùng
`specific_users` **để trống** → `is_config_ready = False` + cảnh báo, Admin gán trong console.
Không hard-code login. Không tạo `res.company` mới; nếu đơn vị TADIC/TACICO chưa có phòng ban/công ty
tương ứng trên TPONE thì để loại không hoạt động và ghi rõ trong bàn giao.

| Nhóm BASE | Loại TPONE | Tuyến đề xuất (giữ DEC-066 ở bước đầu) | Trường cần có |
| --- | --- | --- | --- |
| Đề xuất trực tiếp | `INTERNAL_GENERAL` | Trưởng phòng → (Chuyển tiếp khi cần) | Tiêu đề, nội dung, tệp |
| Đơn từ | `HR_LEAVE` | Trưởng phòng | Loại nghỉ, từ/đến ngày, lý do, người nắm việc |
| Đề nghị đi công tác | `HR_BUSINESS_TRIP` | Trưởng phòng → bước "Ban Giám đốc" (trống chờ gán) | Đề nghị, lý do, từ/đến ngày, phương tiện, yêu cầu khác |
| Photo, in ấn, chuyển phát nhanh | `ADMIN_PRINT_DELIVERY` | Trưởng phòng → "Phó phòng Kế toán" (trống) | Đề nghị cụ thể, thời gian, giao sản phẩm |
| Mua sắm văn phòng phẩm | `ADMIN_STATIONERY` | Trưởng phòng → "Phó phòng Kế toán" (trống) | Đề nghị, cụ thể, lý do, vấn đề khác |
| Phiếu giao việc | `PROJ_TASK_ASSIGN` | Trưởng phòng → "Tổng giám đốc" → "Lãnh đạo phụ trách" (trống) | Số phiếu, ngày giao, dự án, bước, CĐT, lãnh đạo phụ trách, GĐDA, chủ trì/thầu phụ TK, chủ trì/thầu phụ KS, tiến độ, ghi chú |
| Tạm ứng, thanh toán tiền | `FIN_EXPENSE_ADVANCE` | Theo Q7 | Đề nghị cụ thể, lý do, số tiền (Monetary), tệp |
| [TADIC] / [Tấn Phát] / [TACICO] thanh toán | 3 loại tài chính theo Q6 | "GĐ đơn vị" → "Phó TGĐ"/"TGĐ"/"GĐ TACICO" (trống) | Như trên |
| Duyệt công văn | `ADMIN_DISPATCH` | Bước `all_required` "Khối quản lý" (trống) + cho chuyển tiếp; nếu có dự án thì `project_lead` | Nơi nhận, cần đóng dấu, tệp |
| Mượn con dấu | `ADMIN_SEAL` | Trưởng phòng → "Phó phòng Kế toán" (trống) | Văn bản cần đóng dấu, số bản |
| Mượn xe công tác | `ADMIN_VEHICLE` | Trưởng phòng → "Phó phòng Kế toán/Tài chính" (trống) | Đi/về, tuyến |
| Mua phần mềm & thiết bị điện tử | `EQUIP_PURCHASE` | Tuyến thiết bị hiện có → "Phó TGĐ" (trống) | Giữ trường thiết bị hiện có |
| IT help desk | `IT_SUPPORT` | Tuyến IT hiện có | Bộ phận, nội dung, mức ưu tiên 3 mức (1–2 ngày / 3–4 ngày / trong tuần → SLA), mã điều khiển từ xa, ảnh lỗi |
| Đặt vé máy bay (đã tắt) | — | Không chuyển | — |

**Bảo mật IT help desk:** không có trường mật khẩu. Trường "Mã điều khiển từ xa" ghi rõ "không nhập
mật khẩu". Backend chặn lưu khi nội dung/trường khớp mẫu khai mật khẩu (ví dụ `pass`, `mật khẩu`, `mk`
đi kèm `:` hoặc `=`), báo lỗi qua `InlineErrors`. Không log giá trị bị chặn.

**F. Danh sách và bộ lọc ngang BASE** (DEC-044)

Kiểm và bổ sung còn thiếu: phạm vi Gửi đến tôi / Tôi gửi / Đang theo dõi; tab Đến lượt tôi, Quá hạn,
Chờ xử lý, Đã duyệt, Từ chối, Trả lại, Đã đánh dấu, Nháp; bộ lọc tên, loại, trạng thái, người gửi,
**tạo từ/đến, hoàn thành từ/đến, hạn từ/đến**. Count, phân trang và xuất xlsx dùng cùng domain đã kiểm quyền.
Cập nhật inventory bộ lọc.

### 5.2 Đợt 2 — làm sau khi Đợt 1 phát hành và kiểm xong

- **Nhân bản** từ mọi phiếu của chính mình (mở rộng `action_clone_from_rejected`): tạo nháp mới, copy
  tiêu đề/loại/trường/nội dung/người theo dõi thủ công; không copy quyết định, lịch sử, tệp của người khác;
  lịch sử `duplicate` có liên kết nguồn.
- **Rút về sửa** khi đang chờ và **chưa có quyết định nào** ở phiên bản hiện tại: về nháp, tăng
  `version`, báo người đang được giao; khác "Rút/hủy". Không sửa tại chỗ như BASE.
- **Vô hiệu lực sau duyệt** theo Q4: `invalidated_at/by/reason`, không xóa; hủy bước thực hiện chưa xong
  với lý do; chặn khi `financial_settlement_state` đã đối chiếu; loại khỏi đếm "Đã duyệt", có bộ lọc riêng;
  lịch sử `invalidate`.
- **Giá trị được duyệt có cấu trúc** cho loại tài chính: mỗi bước chấp thuận có thể nhập số được duyệt
  (Monetary, cùng tiền tệ). Phiếu hiển thị "Số đề nghị / Số được duyệt". Giữ khác biệt null/0, theo quyền
  xem tiền hiện có. BASE đang để thông tin này trong ý kiến tự do; TPONE không suy từ ý kiến.

### 5.3 Đợt 3 — chỉ làm khi người dùng mở cổng tương ứng

- a. **Ủy quyền duyệt tạm thời** (Q5): `tp.request.delegation` (người ủy quyền, người nhận, từ/đến ngày,
  công ty, lý do, hiệu lực). Trong khoảng ngày, người nhận xử lý thay; lịch sử ghi "X thay mặt Y";
  không ủy quyền chuỗi, không ủy quyền cho người gửi phiếu; bước cấp admin chỉ ủy quyền cho admin hợp lệ.
- b. **In phiếu PDF** theo QWeb: thông tin phiếu theo snapshot, trường, chuỗi duyệt (người, thời điểm,
  ý kiến), dấu "Chưa duyệt" khi chưa xong; QR trỏ URL nội bộ cần đăng nhập kèm mã kiểm phiên bản;
  cờ loại "chỉ in sau khi duyệt".
- c. **Người gửi chọn người duyệt** (chỉ khi Q2 = có): danh sách ứng viên giới hạn theo loại, số lượng
  tối thiểu/tối đa, không chọn chính mình, có lịch sử; vị trí so với bước trưởng phòng theo chốt của người dùng.
- d. Trường do người duyệt điền tại bước của họ.

## 6. Yêu cầu kỹ thuật

- Vertical slice: model/action → security (`ir.access.csv`, record rule cho model mới) → OWL → test.
  Tăng version module sau mốc 20.0.2.2.0; migration đặt mặc định cho dữ liệu cũ.
- Mọi thao tác qua method model có `check_access`, `expected_version`, khóa dòng như
  `_tp_lock_with_corrections`; OWL không ghi state trực tiếp.
- Bổ sung `HISTORY_ACTIONS` (`forward`, `approve_forward`, `duplicate`, `recall_to_draft`, `invalidate`, …)
  và nhãn `STEP_STATES` phù hợp ("Đã chuyển tiếp" tách khỏi "Đã chuyển lên admin").
- Admin hệ thống tiếp tục nhận thông báo khi gửi, khi chuyển lên admin và khi có kết quả (DEC-066);
  chuyển tiếp hiện trong "Giám sát toàn hệ thống".
- UI dùng component/thiết kế hiện có của `tp_request`; không tạo filter engine mới; mobile 360px.

## 7. Kiểm thử và nghiệm thu

Test Odoo mới (ví dụ `tests/test_request_base_parity.py`), dữ liệu giả chỉ trong test:

- `all_required`: 2/3 duyệt vẫn chờ; đủ 3 → sang bước sau; 1 từ chối → phiếu từ chối, người còn lại
  `skipped`; chặn quyết định hai lần; chặn tự duyệt.
- Chuyển tiếp không duyệt: bước người nhận chạy trước, người chuyển được kích hoạt lại; chấp thuận và
  chuyển tiếp; người nhận từ chối; chặn người gửi/chính mình/tài khoản khóa/ngoài công ty; giới hạn độ sâu;
  lệch `expected_version`; RPC trực tiếp bị chặn khi không phải người đến lượt.
- Người theo dõi: mặc định + luật phòng ban áp lúc gửi; chính sách sửa kiểm ở backend; người theo dõi
  không duyệt được.
- Bắt buộc ý kiến theo cấu hình; dữ liệu tiến trình trả đúng thực tế/SLA.
- Catalog: loại thiếu người duyệt ở trạng thái chưa sẵn sàng; không có user hard-code.
- IT help desk: chặn mẫu khai mật khẩu.
- Hồi quy: toàn bộ test `tp_request` hiện có (route DEC-066, v22) và điều chỉnh công vẫn đạt.
- Kiểm trình duyệt: nhân viên, trưởng phòng, admin ủy quyền được chọn/không được chọn, Admin hệ thống;
  ảnh trước/sau cho Chi tiết (nút Chuyển tiếp, Tiến trình), Danh sách, Console cấu hình.

Tạo `docs/demo/REQ_BASE_PARITY_001_ACCEPTANCE.md` (đạt/chưa đạt theo từng mục 5.1).

## 8. Không được làm

- Không gọi API BASE, không lưu cookie/token BASE, không nhập phiếu hay người dùng thật từ BASE.
- Không bỏ lý do bắt buộc khi trả lại/từ chối, không bỏ "Rút/hủy", không cho xóa vật lý phiếu đã gửi.
- Không coi "Đã duyệt" là đã chi tiền hay đã ký; không đổi quyền admin ngoài `tp_request`.
- Không sửa `odoo/`, `addons/`; không chạy suite tạo fixture trên main/server; không gộp diff của phiên khác.

## 9. Bàn giao

Theo `AGENTS.md` (quy tắc 17/11): mỗi đợt hoàn tất thì cập nhật `PROJECT_STATUS.md`, `CHANGELOG.md`,
DEC mới cho duyệt đồng thời, chuyển tiếp, người theo dõi theo luật (và Q đã chốt), §5.1 của tài liệu kiến thức
Request, inventory bộ lọc; `ai_workflow.py finish`; commit đúng phạm vi, push, backup và deploy PC server,
kiểm nhanh public. Báo: commit SHA, version module, backup, test đã/chưa chạy, cổng Q nào còn mở.
