# BIZ-001 — Workflow và ma trận quyền Kế hoạch Kinh doanh

**IDENTITY-ORG-001, 12/11/2026:** primary workspace từ HR hiện hành có CRM mapping
theo ID; HEAD/kiêm nhiệm đã đối chiếu vẫn độc lập với phòng chính. Scoped group
chung không đủ mở dashboard/report/action KH-KD. Assignment/grant quyết định
dữ liệu/tiền/tệp. Chuyển phòng qua admin preview mặc định revoke HEAD và kết thúc
assignment/grant/CRM active trong company; giữ lịch sử. Quyền cấp riêng chỉ giữ
khi admin xác nhận rõ. Phiên cũ hết hiệu lực; menu/action kiểm backend. Không đổi
cổng duyệt/ký/hiệu lực/thực trả. [Nguồn danh tính](TP_IDENTITY_ORG_001.md),
[guide](../demo/IDENTITY_ORG_001_USER_GUIDE.md).

**KD-HEAD-001, 10/11/2026 — riêng HEAD:** DEC-033 cho quản lý nghiệp vụ KH-KD
toàn phòng, gồm dự án mới và hồ sơ nhân viên khác. Dev18069 đã áp
role company/phòng có thời hạn, scope động; command can thiệp nháp/
phân công/nhận reviewer lưu actor, reason, version và trước–sau; không tự cấp
grant, tự review nội dung cùng vòng gửi hoặc mở BASE/ký/hiệu lực/thực trả.
Contract giữ reviewer gốc và reviewer hiện hành, báo cáo/inbox theo hiện hành;
file đã gửi vẫn khóa sau rework. Chi tiết ở [workflow native](TP_KD_NATIVE_001_WORKFLOW.md#delta-head-kd-head-001--source-bản-riêng-ngày10112026)
và [ma trận HEAD](../security/KD_ACCESS_002_ROLE_MATRIX.md).
**Full211/211 và dev apply/preservation đã đạt**, xem
[acceptance](../demo/KD_HEAD_001_ACCEPTANCE.md). Bốn vai khác giữ hiện hữu;
toàn V2/business acceptance/pilot chưa được delta này duyệt. Các ghi nhận
09/11 và CTR dưới đây giữ làm lịch sử, không thay verdict KD-HEAD-001.

**Hậu kiểm runtime09/11/2026, CHG-20261109-004:** KD-ACCESS-002 chưa đạt (`KD_ACCESS_002_INDEPENDENT_AUDIT.md`, đã lưu lịch sử Git)
do3lỗi quyền file/chatter native đã tái hiện trên clone. Quyền đọc metadata/tiền
và luồng đã có qua hồi quy, nhưng chưa nghiệm thu toàn bộ. Sửa F1–F3 trước
Project/WBS hoặc pilot; không thay các cổng nghiệp vụ bên dưới.

**Runtime dev09/11/2026:** [KD-ACCESS-002](../demo/KD_ACCESS_002_ACCEPTANCE.md)
đã mở quyền CRM cho5account theo [ma trận từng vai](../security/KD_ACCESS_002_ROLE_MATRIX.md),
giữ typed/contract scope/owner/reviewer cũ. Đây là cấu hình dev được giao trực tiếp,
không biến ma trận đề xuất/nghiệp vụ/BASE/thẩm quyền bên dưới thành Q2 hoặc pilot.

**Phiên bản:** 1.0 — baseline phân tích ngày 28/10/2026 (Asia/Saigon).  
**Phạm vi:** Ban Kinh doanh/Kế hoạch và các bên phối hợp.  
**Kết quả:** đủ đầu vào để thiết kế TP Contracts đọc hồ sơ; chưa phải biên bản nghiệm thu nghiệp vụ hoặc văn bản ủy quyền ký/duyệt.

Model/field đọc của CTR-001 đã có runtime theo mục 4.4; capability/command ghi mới dưới đây vẫn là **đề xuất triển khai**, chưa có action runtime. Quy tắc quan sát từ tài liệu có mã E01–E18 tại [Nguồn và ca nghiệm thu](TP_KD_EVIDENCE_AND_ACCEPTANCE.md). Quyết định trực tiếp của người dùng được ghi riêng; không coi hướng dẫn trong tài liệu là lệnh thay đổi source.

**Ưu tiên BIZ-002:** [bộ thiết kế toàn công ty](TP_BIZ002_DESIGN_PACKAGE.md) mở rộng A–M, RACI, dữ liệu/quyền, tích hợp/KPI và readiness. Tài liệu KD này tiếp tục là nguồn của mapping contract và Q1–Q8; phần C trong workflow A–E bổ sung đề xuất hủy/correction có điều kiện. Chưa chuyển sang code cho đến khi người dùng quyết định giai đoạn tiếp theo.

## 1. Quyết định hiện hành

1. **BASE vẫn là nơi phê duyệt chính thức ở giai đoạn đầu.** TANPHAT ONE quản trị hồ sơ, rà soát nội bộ và ghi nhận kết quả BASE. Chưa có tích hợp BASE được kiểm chứng; không tự tuyên bố đồng bộ hoặc xây luồng duyệt ngang BASE.
2. **Người quản trị dự án được giao, Trưởng ban, QT-TC và lãnh đạo được xem số tiền đúng phạm vi.** Nhân sự hỗ trợ/kỹ thuật cần cấp riêng. Giao task hoặc xem metadata không tự cấp quyền đọc hợp đồng có giá trị.
3. **Chưa biết hạn mức ký/duyệt.** Không đặt ngưỡng giả hoặc gán quyền ký từ tên chức danh. Ngưỡng đối chiếu 1.000 VND trong Master không phải hạn mức phê duyệt.

S01/S02 giúp xác định người chuẩn bị, kiểm tra và điều phối; trách nhiệm không tự trở thành quyền ký pháp lý hoặc quyền xem toàn bộ dữ liệu.

## 2. Luồng vận hành và điểm bàn giao

KD điều phối từ tiếp cận cơ hội đến hợp đồng, kế hoạch, nghiệm thu và thanh quyết toán (E01–E04):

~~~mermaid
flowchart TD
    A[Cơ hội / đánh giá tham gia] --> B[Chuẩn bị và nộp hồ sơ thầu]
    B --> C[Trúng thầu / được giao trực tiếp]
    C --> D[Đàm phán, rà soát, ký hợp đồng]
    D --> E[Kế hoạch, giao việc và giao khoán]
    E --> F[Khảo sát / thiết kế / BIM / KCS]
    F --> G[Nghiệm thu theo phạm vi và đợt]
    G --> H[Đề nghị thanh toán, hóa đơn, thu chi và đối chiếu]
    H --> I[Hoàn thành / thanh lý / lưu hồ sơ]
    J[Quyết định chính thức trên BASE] -.-> A
    J -.-> B
    J -.-> D
    J -.-> H
~~~

Đây là trình tự điển hình, không phải chuỗi bắt buộc mọi hồ sơ: project có thể lập từ dự thầu; có đường giao trực tiếp; nghiệm thu nhiều đợt; tạm ứng có thể trước nghiệm thu. Không đặt thiết kế/khảo sát trước mọi hợp đồng hoặc buộc có hóa đơn mới ghi nhận tạm ứng.

| Công đoạn | Đầu mối | Phối hợp | Đầu ra / điều kiện bàn giao |
| --- | --- | --- | --- |
| Cơ hội/dự thầu | KD/Trưởng ban | Kỹ thuật, BIM-QC, các phòng chuyên môn | Đánh giá, quyết định tham gia, hồ sơ và bằng chứng nộp/kết quả |
| Hợp đồng/phụ lục | Chủ trì dự án KD | QT-TC, kỹ thuật, người có thẩm quyền | Phạm vi, giá trị, điều khoản; kết quả duyệt và bản ký là bằng chứng riêng |
| Kế hoạch/giao việc | Chủ trì KD và phòng nhận | Các phòng thực hiện | Một owner mỗi task, đầu ra/hạn, tham chiếu BASE (E01) |
| Giao khoán/thầu phụ | KD | Phòng nhận khoán, QT-TC, lãnh đạo | Phạm vi, loại cấp 1/2, cha-con, căn cứ được phép thực hiện |
| Sản lượng/KCS | Phòng thực hiện/chủ trì chuyên môn | KD, BIM-QC/KCS | Khối lượng/kỳ, hồ sơ kỹ thuật đã kiểm tra; chưa đồng nhất nghiệm thu tiền |
| Nghiệm thu | KD/Kế hoạch điều phối | Chủ trì, đối tác, phòng thực hiện, QT-TC | Biên bản theo bên/phạm vi; xác nhận chuyên môn khác duyệt chi |
| Đề nghị chi/thu tiền/đối chiếu | KD chuẩn bị, QT-TC kiểm tra | Người có thẩm quyền trên BASE, kế toán | Request, quyết định, hóa đơn/tiền thực tế và đối chiếu là các record riêng |
| Thanh lý/lưu | KD và QT-TC | Đối tác/phòng thực hiện | Hồ sơ thanh lý, nghĩa vụ/giữ lại còn tồn hoặc lý do, lịch sử truy xuất được |

Duyệt chi trên BASE không thay nghiệm thu chuyên môn, chữ ký hai bên hoặc hạch toán. Giao việc trong TANPHAT ONE giai đoạn đầu phản ánh hồ sơ/kết quả và tham chiếu BASE; không mặc định thay công cụ giao việc chính thức hiện có.

## 3. Bốn lớp trạng thái

| Câu hỏi | Nơi lưu đề xuất | Không được suy ra |
| --- | --- | --- |
| Hồ sơ đã rà soát nội bộ chưa? | Review của đúng version hồ sơ | Reviewer là approver trên BASE |
| BASE quyết định gì, bằng chứng đã được kiểm tra chưa? | Approval reference + evidence verification | Bấm trình = approved; upload ảnh = verified |
| Hợp đồng đã ký/có hiệu lực/đang thực hiện ra sao? | Bản ký, ngày/điều kiện hiệu lực và lifecycle | BASE approved = signed/effective |
| Bản/sự kiện nào được tính ở ngày báo cáo? | Revision/reversal, business/effective date, recorded time | ID lớn nhất/dòng Excel cuối luôn đúng |

Không tạo workflow engine tổng quát hoặc bảng transaction chứa mọi trường tiền. Dùng model có kiểu nghiệp vụ: contract/revision, allocation, production, acceptance, payment request và bridge kế toán. Nhật ký Excel chỉ là staging/provenance khi import.

## 4. Hợp đồng và BASE

### 4.1. Review một phiên bản hồ sơ

| Từ → đến | Command / capability | Guard và đầu ra |
| --- | --- | --- |
| Mới → draft | create_draft / contract.draft_edit | Company/project/owner/loại/đối tác; tiền chưa xác nhận không điền 0 |
| draft → in_review | submit_review / contract.submit | Scope, currency, giá trị/basis, ngày, hồ sơ, version; đóng băng bản gửi |
| in_review → returned | return_review / reviewer của checklist | Lý do, mục thiếu; owner nhận thông báo; sửa tạo version mới liên kết bản trước |
| in_review → review_complete | complete_review / reviewer phù hợp | Đủ mục thương mại/tài chính/kỹ thuật áp dụng; kết luận, actor, thời gian; chưa phải phê duyệt |
| review_complete → BASE pending | register_base_submission / base_reference.record | ID/link hoặc chứng cứ gửi; ràng buộc version, scope, amount/currency và checksum hồ sơ |
| BASE pending → approved/rejected/cancelled | record_external_decision / base_result.record | Ghi kết quả được khai báo từ BASE, người/ngày/evidence, lý do từ chối/hủy; verification vẫn pending |
| Evidence pending → verified/disputed | verify_external_evidence / base_result.verify | Đối chiếu nguồn, phiên bản, actor/thời gian/giá trị; disputed không dùng cho action chốt |

Review thuộc hồ sơ; pending/approved thuộc approval reference; verified thuộc evidence. Bảng không gộp chúng vào một state. Action nào cũng kiểm company/project scope và lưu actor, trước/sau, reason/evidence, request ID, version. Owner nhận thông báo trả lại/kết quả/tranh chấp; lượt phân tích này không gửi thông báo.

### 4.2. Ràng buộc approval reference

Lưu tối thiểu:

- company/project, loại đối tượng cụ thể, ID/version hồ sơ bất biến và mục đích quyết định;
- BASE task/approval ID nếu có, URL nguồn; chưa chuẩn hóa ID thì tham chiếu thủ công có provenance, không giả ID;
- decision, identity người quyết định trên BASE, decided_at, lý do;
- evidence/hash, hash hồ sơ trình, approved amount/currency khi áp dụng;
- recorded_by/at khác decided_by/at; verification_state pending/verified/disputed và verified_by/at;
- authority_status unconfirmed/confirmed cùng nguồn ủy quyền; correction/revocation liên kết bản trước, ngày tác động và audit.

Chép trạng thái hoặc thêm file chỉ tạo kết quả đã khai báo. Chỉ decision approved + evidence verified + authority phù hợp + hồ sơ chưa đổi được dùng cho command đòi quyết định chính thức. Thiếu căn cứ thẩm quyền hiển thị “chưa xác minh”, không tự hợp thức hóa.

Không dùng approval cũ cho bản đổi giá/phạm vi. Thu hồi/tranh chấp evidence chặn action mới phụ thuộc nó và mở việc xử lý; không xóa hoặc tự đảo kế toán đã posted. Đề xuất người record và verify khác nhau cho action chốt: đây là kiểm soát kỹ thuật đề xuất, chưa khẳng định công ty đã ban hành quy chế bốn mắt.

### 4.3. Chữ ký, hiệu lực và thực hiện

| Action / chuyển tiếp | Capability bổ sung | Guard |
| --- | --- | --- |
| record_signature / chưa có → ghi bản ký | legal_evidence.record | Bản ký, bên ký, ngày/người nhập; thiếu căn cứ quyền ký vẫn authority_pending |
| confirm_effectivity / signed → effective | contract.effectivity_confirm | Đủ chữ ký/điều kiện hợp đồng; effective_date, căn cứ thẩm quyền; BASE verified nếu quy trình yêu cầu |
| suspend/resume / effective ↔ suspended | contract.lifecycle_manage | Quyết định/bằng chứng, ngày, lý do; không sửa tiền bản ký |
| complete_execution / effective → execution_completed | contract.lifecycle_manage | Căn cứ hoàn thành; liệt kê nghĩa vụ tiền/giữ lại còn tồn; không tự đánh dấu đã trả |
| record_liquidation / execution_completed → liquidated | contract.lifecycle_manage | Hồ sơ thanh lý, đối chiếu, xử lý nghĩa vụ còn lại; không tự xóa công nợ |
| terminate / effective hoặc suspended → terminated | contract.lifecycle_manage | Quyết định/bằng chứng, ngày, lý do; rà soát tác động chứng từ riêng |

Các action ghi nhận hiệu lực theo bằng chứng, không tự tạo hiệu lực pháp lý. Hồ sơ lịch sử thiếu căn cứ vẫn lưu/đọc với legacy_unverified; không bịa approval để làm sạch báo cáo.

### 4.4. Ánh xạ sang giá trị trong code (CTR-001)

Tên ở 4.1–4.3 là tên nghiệp vụ. CTR-001 đã có các field dưới đây ở dạng chỉ đọc, chưa có action chuyển trạng thái; giá trị do dữ liệu dev/superuser đặt và chỉ bị chặn bởi constraint. Từ CTR-002, action, API và test dùng đúng field/giá trị này; đổi tên giá trị cần migration và cập nhật OpenAPI.

| Lớp (mục 3) | Field | Giá trị trong code | Tương ứng 4.1–4.3 | Ràng buộc hiện có / điểm cần chốt |
| --- | --- | --- | --- | --- |
| Review hồ sơ | `tp.contract.revision.review_state` | `draft`, `in_review`, `returned`, `review_complete`, `cancelled` | draft → in_review → returned/review_complete | `cancelled` có trong code nhưng 4.1 chưa có transition hủy. Bản `cancelled` không được ghi nhận hiệu lực và không vào snapshot. Ai được hủy và lý do bắt buộc: chốt khi làm CTR-002 |
| Kết quả BASE | `tp.approval.reference.decision` | `pending`, `approved`, `rejected`, `cancelled` | review_complete → BASE pending → approved/rejected/cancelled | “BASE pending” là approval reference có `decision = pending`. Khác `pending` cần người quyết định và thời điểm trên BASE; `rejected`/`cancelled` cần lý do. Model chưa buộc revision phải `review_complete` trước khi có reference; CTR-002 kiểm trong action |
| Xác minh evidence | `tp.approval.reference.verification_state` | `pending`, `verified`, `disputed` | Evidence pending → verified/disputed | Khác `pending` cần người kiểm và thời điểm |
| Thẩm quyền quyết định | `tp.approval.reference.authority_status` | `unconfirmed`, `confirmed` | “authority phù hợp” ở 4.2 | `confirmed` cần nguồn ủy quyền. API trả `verified_result = true` (nhãn “Kết quả BASE đã xác minh”) chỉ khi decision khác `pending`, `verified` và `confirmed` |
| Chữ ký | `tp.contract.revision.signature_status` | `unsigned`, `signed_recorded` | record_signature; “signed” ở 4.3 | `signed_recorded` là đã ghi nhận bản ký, không phải xác nhận pháp lý; cần `signed_date` |
| Thẩm quyền ký | `tp.contract.revision.signature_authority_status` | `pending`, `confirmed` | authority_pending ở 4.3 | authority_pending tương ứng `pending` |
| Hiệu lực của bản | `tp.contract.revision.effectivity_status` | `not_effective`, `effective_recorded` | confirm_effectivity, phía revision | `effective_recorded` cần `signed_recorded`, `effective_date` và bản không `cancelled`. Chỉ bản này được chọn cho snapshot theo ngày; BASE approved không làm bản có hiệu lực |
| Lifecycle hợp đồng | `tp.contract.lifecycle_state` | `not_effective`, `effective`, `suspended`, `execution_completed`, `liquidated`, `terminated` | confirm_effectivity phía hợp đồng; suspend/resume, complete_execution, record_liquidation, terminate | Khác `not_effective` cần ít nhất một bản `effective_recorded`. Chưa ràng buộc thứ tự chuyển giữa các giá trị |

**CTR-002a (CHG-20261028-014, chỉ test theo DEC-020):** `review_state` đã có action backend `draft` → `in_review` (submit), `in_review` → `returned` (return, lý do bắt buộc) và `returned` → `draft` (begin rework, giữ lịch sử lần gửi). `review_complete` và `cancelled` vẫn chưa có action; ghi `review_state` ngoài workflow bị chặn ở ORM. Các lớp BASE, xác minh, chữ ký, hiệu lực và lifecycle giữ nguyên chỉ đọc. Mỗi lần gửi là một `tp.contract.submission` bất biến; capability theo project + phòng ban trên `tp.project.grant` (chi tiết ở [readiness 7.1.3](TP_BIZ002_ACCEPTANCE_AND_READINESS.md#713-đặc-tả-chuẩn-bị-ctr-002a-p1--đã-code-trên-test)).

“signed → effective” ở 4.3 gộp hai lớp mà code tách riêng: `effectivity_status` của từng bản và `lifecycle_state` của hợp đồng. Cách confirm_effectivity cập nhật hai field này trong cùng transaction được chốt khi thiết kế action, sau khi Q1–Q3 có câu trả lời.

## 5. Revision, dữ liệu tiền và ngày báo cáo

### 5.1. Phụ lục và sửa sai

S03 ghi giá cập nhật là tổng mới của hạng mục/đơn vị được cập nhật, còn sản lượng/nghiệm thu/hóa đơn/tiền là phát sinh lần ghi (E05–E08). Không cộng giá mới vào giá cũ.

Đề xuất contract revision là snapshot đầy đủ sau phụ lục, có previous_revision và tài liệu nguồn. Phụ lục sửa một hạng mục thì dựng snapshot từ bản trước + thay hạng mục đó, giữ nguyên nguồn. Không thay tổng hợp đồng bằng giá trị chỉ thuộc một hạng mục.

- Chọn revision theo effective_date/chuỗi thay thế đã xác nhận; không theo dòng cuối hoặc giá dương cuối.
- Tổng mới có thể giảm/bằng 0 khi có căn cứ. Số âm chỉ cho loại điều chỉnh/đảo được quy định, không mở tùy tiện bản gốc.
- Phát hiện mâu thuẫn/trùng hiệu lực, không tự chọn ID lớn nhất. Bản tương lai chưa thay số hiện tại.
- Sửa lỗi nhập tạo correction/version; phụ lục thay đổi pháp lý có tài liệu/ngày hiệu lực riêng.
- Void loại đóng góp đúng sự kiện và giữ lịch sử. Kế toán posted dùng đảo/credit note chuẩn.
- ID Excel chỉ duy nhất trong file/sổ; khóa import gồm source binding + loại sổ + ID/root.

### 5.2. Thời gian và nguồn

Lưu riêng signed_date, effective_date, business_date/period, recorded_at và source_snapshot_at. Datetime UTC, hiển thị Asia/Ho_Chi_Minh; không reset ngày nghiệp vụ thành hôm nay khi sửa.

Báo cáo ghi rõ “hiệu lực tại ngày X, dựa trên dữ liệu biết tại Y”. Ghi hồi tố vẫn phải truy được báo cáo đã biết lúc Y. Kỳ kế toán khóa theo kế toán; không copy hành vi reset ngày sửa của macro.

### 5.3. Chỉ tiêu

| Chỉ tiêu | Ý nghĩa / giới hạn |
| --- | --- |
| Contract original/effective | Giữ giá gốc; snapshot hiệu lực đúng scope/ngày |
| Production | Phần thực hiện; chưa nhập là chưa xác nhận |
| Acceptance | Theo biên bản/bên/phạm vi; khác dòng tiền |
| Invoiced | Hóa đơn đã xuất thực tế; khác nghĩa vụ cần xuất (E07) |
| Cash received/paid | Theo chứng từ tiền, có thể gồm tạm ứng; request không tạo tiền |
| Retention | Theo điều khoản/đợt; giải tỏa riêng, không trừ hai lần |
| Acceptance trừ cash | Chênh lệch quản trị cùng basis/currency; chưa đủ để gọi công nợ đến hạn |
| Acceptance trừ invoice | Chênh lệch kiểm tra; nghĩa vụ xuất hóa đơn theo kế toán/thuế |
| NT chính trừ NT cấp 1 | Chỉ số quản trị, chưa phải lợi nhuận kế toán đầy đủ (E13) |

Không cộng khác currency hoặc gross/net. Basis thuế chưa biết phải ghi unknown. Đối chiếu PKH–KT theo company/project mapping/chứng từ/kỳ/currency/nguồn; thiếu KT là missing_source. Ngưỡng 1.000 VND chỉ dùng đối chiếu, không duyệt chi.

Giữ đồng thời các cảnh báo, kèm primary summary; không để nhãn ưu tiên che cảnh báo khác. “Năm” từ mã dự án trong Master là cohort, khác kỳ hạch toán. Freshness phải theo nguồn/project, không dùng lần import mới để làm mọi project có vẻ mới (E12–E16).

## 6. Project, task, giao khoán và nghiệm thu

| Đối tượng | Luồng đề xuất | Guard chính |
| --- | --- | --- |
| Project | draft → review → active ↔ on_hold → completed/cancelled | Mã/company/phòng/owner/assignment; reopen cần quyền đặc biệt/lý do |
| Task/kế hoạch | draft → assigned → in_progress → result_submitted → completed/returned/cancelled | Một owner, hạn/đầu ra/scope, tham chiếu BASE; xong task không tạo acceptance tiền |
| Allocation | draft → in_review → ready_for_execution → executing → completed/terminated | Loại cấp 1/2, cha, scope, currency/giá trị và căn cứ được phép thực hiện |
| Production | draft → submitted → confirmed/returned | Kỳ/khối lượng/evidence, người xác nhận chuyên môn; tiền cần capability riêng |
| Acceptance | draft → reviewed → signed_recorded → confirmed/void | Biên bản/chấp thuận, bên/phạm vi/kỳ; rà soát chuyên môn khác thương mại |
| Payment request | draft → finance_review → ready_for_base → awaiting_base → externally_approved/rejected/withdrawn | QT-TC kiểm tra; BASE đúng bản; tách trạng thái thực trả |
| Invoice/receipt/payment | Theo account.move/account.payment khi bridge triển khai | Kế toán posting/reconcile; trước đó chỉ observation có nhãn chưa đối chiếu |

Tạm ứng có thể có request theo hợp đồng chưa có nghiệm thu; không tạo nghiệm thu giả. Một request trả nhiều lần, một payment phân bổ nhiều request; theo dõi links/phân bổ tiền riêng. Trạng thái đã trả/đối chiếu tính từ links này, không từ action duyệt request.

Quy tắc cấp khoán (E09):

- external_subcontract (thầu phụ công ty) và internal_allocation (khoán nội bộ) là cấp 1.
- department_subcontract là cấp 2; cha bắt buộc internal_allocation cùng company/project, đúng phòng nhận, không vòng lặp.
- Tổng công ty chỉ cộng cấp 1. Cấp 2 phục vụ quản trị phòng, không cộng khoản con lần nữa.
- Hợp đồng thầu phụ giữ danh tính/revision riêng; allocation liên kết scope, không tạo hai nghĩa vụ cho cùng hồ sơ.
- Khoán nội bộ không tạo vendor bill/PO giả. Lương/cá nhân nhận khoán thuộc HR/Finance và cần quy chế.
- Vượt khoán mẹ là cảnh báo quan sát được; hard block chưa chốt. Policy tương lai phải minh thị và lưu cách xử lý.

## 7. Ma trận quyền đề xuất

### 7.1. Role preset và capability

Đây chưa phải XML ID/group runtime. Mỗi grant có user, capability, company, project/department scope, thời hạn, người cấp, lý do và audit. Company membership/cùng phòng không tự cho xem tất cả project.

| Role | Scope mặc định | Lưu ý |
| --- | --- | --- |
| KD_HEAD | Hồ sơ KD trong company được giao | Không tự có quyền ký/duyệt BASE |
| PROJECT_OWNER | Project được giao quản trị | Khác coordinator chỉ đọc hiện tại |
| PLANNING | Project/task được giao | Tiền cần grant riêng hoặc kiêm PROJECT_OWNER |
| SUPPORT | Metadata/task/tài liệu được giao | Không tiền mặc định |
| TECHNICAL | Hạng mục/task/phần kỹ thuật được giao | Không tiền mặc định |
| FINANCE | Finance scope được giao | Posting theo quyền kế toán chuẩn |
| EXECUTIVE | Company/project được ủy quyền đọc | Đọc không tự thành quyền thao tác |

✓ = cấp mặc định trong scope; — = không cấp mặc định. Quyền ghi vẫn phải thỏa state/field/cổng BASE. Tiền đọc khác tiền sửa.

| Capability | KD_HEAD | PROJECT_OWNER | PLANNING | SUPPORT | TECHNICAL | FINANCE | EXECUTIVE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| project.metadata_read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| document.metadata_prepare | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| financial.read | ✓ | ✓ | — | — | — | ✓ | ✓ |
| contract.draft_edit / contract.submit | ✓ | ✓ | — | — | — | — | — |
| contract.review_commercial | ✓ | — | — | — | — | — | — |
| financial.draft_edit | ✓ | ✓ | — | — | — | — | — |
| work_plan.prepare | ✓ | ✓ | ✓ | — | — | — | — |
| task.result_submit / production.quantity_prepare | — | ✓ | ✓ | — | ✓ | — | — |
| allocation.prepare / acceptance.prepare / payment_request.prepare | ✓ | ✓ | — | — | — | — | — |
| technical.review | — | — | — | — | ✓ | — | — |
| finance.review / reconciliation.record | — | — | — | — | — | ✓ | — |
| audit.read_scoped | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

Capability bổ sung phải cấp rõ, không tự suy từ chức danh:

| Capability | Điều kiện/giới hạn |
| --- | --- |
| financial.read | PLANNING/SUPPORT/TECHNICAL có phân công cụ thể; đúng project/hạng mục, không kéo quyền sửa |
| financial.draft_edit | Cần financial.read và quyền prepare đúng domain; dự toán, hợp đồng, nghiệm thu phân biệt |
| base_reference.record | Chỉ metadata/evidence được xem; support không upload/read evidence tiền chưa được cấp |
| base_result.record / base_result.verify | Người chỉ định riêng; cần financial.read nếu kết quả có tiền; verify không tạo thẩm quyền |
| legal_evidence.record / contract.effectivity_confirm | Căn cứ phân công/thẩm quyền; chưa cấp mặc định khi Q1/Q2 chưa đóng |
| revision.propose / revision.confirm / record.void | Đúng domain/state/reason, kiểm tác động; proposer không tự xác nhận hiệu lực pháp lý |
| contract.lifecycle_manage | Đình chỉ, hoàn thành, thanh lý/chấm dứt và căn cứ thẩm quyền |
| financial.export | Cấp riêng; xem không tự cho xuất toàn bảng |
| project.scope_manage / grant.manage | Người được chỉ định, theo quyết định chủ nghiệp vụ; không tự cấp tiền cho mình |

Không có capability “phê duyệt chính thức trong Odoo” ở giai đoạn đầu. Người duyệt trên BASE do BASE/văn bản ủy quyền quyết định.

### 7.2. Field, file và kênh rò rỉ

- Metadata read không cho amount, rate, cost, margin, công nợ, retention; DTO thiếu quyền không có trường tiền, không điền 0.
- Metadata prepare chỉ sửa allowlist không nhạy cảm; không sửa tiền, review/BASE result, hash evidence đã chốt.
- Hợp đồng ký, phụ lục giá, biên bản tiền, năng lực tài chính là file financial. Cần grant hoặc bản che tiền cho support; không cấp download chỉ vì có project.
- Chatter/filename/notification/audit before-after, search/group_by/aggregate, related fields, export và preview phải cùng policy.
- Upload file chưa phân loại vào vùng hạn chế; link/copy sang task không hạ mức nhạy cảm. Không public attachment/token để né quyền.
- Áp dụng cả native Odoo/RPC và API/report/export; chỉ lọc DTO web riêng chưa đủ.

### 7.3. Thực thi Odoo và quyền quản trị

ACL kiểm model; global rules giới hạn company/project; action checks giới hạn state/capability. Tiền theo grant từng project cần lớp dữ liệu tài chính có scope riêng hoặc cơ chế ORM tương đương được kiểm chứng; một field group financial toàn cục không đủ khi cùng user được xem metadata project A nhưng chỉ xem tiền project B. Ưu tiên record tài chính được bảo vệ riêng; chốt schema cụ thể ở CTR-001 và kiểm native read/search/read_group/export/RPC, không chỉ React. **Đã áp dụng ở CTR-001 (DEC-017):** số tiền nằm ở `tp.contract.line.amount`/`tp.approval.reference.amount`, tài liệu có `confidentiality`, access domain đòi grant `tp.project.grant` (`financial_read`) còn hiệu lực của đúng project; các ca read/search/`read_group`/export/API/tải tệp/thu hồi đã có test.

ACL/group rules cộng quyền; global rules giao nhau, group rules có thể hợp nhau. Không giả định role hạn chế hơn tự thắng. Người SUPPORT kiêm FINANCE có thể xem tiền đúng finance scope; đánh giá grant theo từng project. Thu hồi grant phải có hiệu lực request sau cả API/tệp.

Runtime hiện có Project Reader/Platform Manager và assignment reader/coordinator; coordinator chỉ đọc. Không ánh xạ chúng thành quyền ghi/tiền. Platform Manager quản lý metadata/assignment hiện tại, không mặc nhiên thành reviewer/approver nghiệp vụ.

System administrator/superuser và quản trị database có khả năng truy cập kỹ thuật. Dùng tài khoản quản trị riêng, break-glass và audit; không hứa họ không thể xem tiền. API nghiệp vụ không dùng sudo để né quyền caller.

### 7.4. Ma trận Q2-P1 — trách nhiệm và quyền cần xác nhận

**Phiên bản ma trận:** Q2-P1, 28/10/2026 (Asia/Saigon). Đây là đề xuất để chủ nghiệp vụ review, không phải phân công đã ban hành và không có dòng nào được coi là `accepted`. Các mã dưới đây là **vai trò chức năng chưa bổ nhiệm cho cá nhân**: `KD-PREP` (lập hồ sơ), `KD-OWNER` (chịu trách nhiệm hồ sơ/điều phối), `REVIEW-C/F/T` (review thương mại/tài chính/kỹ thuật), `BASE-REC` (nhập kết quả BASE), `BASE-VER` (đối chiếu bằng chứng BASE), `ACCESS-REQ` (đề nghị grant), `ACCESS-DEC` (quyết định grant/revoke), `ACCESS-OPS` (thao tác kỹ thuật grant/revoke), `HR-HANDOVER` (đầu mối bàn giao nhân sự). `A` dưới đây là chịu trách nhiệm của quy trình, **không phải người ký hoặc người phê duyệt pháp lý**; C/P/Dp lần lượt là company/project/department. Cùng một người có thể hoặc không thể giữ hai vai trò chỉ được xác định sau khi công ty trả lời Q2; ma trận này không tự đặt quy tắc bốn mắt.

| Hành động | R / A chức năng đề xuất | Scope tối thiểu | Guard và điều kiện | Dữ liệu/file được xem hoặc sửa | Căn cứ phân công/ủy quyền cần có | Bằng chứng/lịch sử phải lưu | Trạng thái |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Lập và sửa hồ sơ hợp đồng nháp | R: `KD-PREP`; A: `KD-OWNER` | C/P/Dp của hồ sơ và project được giao | Draft, đúng company/project/partner; amount chưa xác nhận giữ `null`; không sửa bản đã submit | Metadata, scope, bản nháp và file được phân loại; amount/file financial cần `financial.read` + capability sửa riêng | Assignment/project scope; ủy quyền sửa nếu làm thay owner | Version, previous revision, actor/time, reason khi sửa, hash file, request ID | D — đề xuất; Q2 chưa xác nhận |
| Gửi rà soát | R: `KD-PREP`; A: `KD-OWNER` | C/P/Dp của hồ sơ | Đủ checklist, currency/basis/ngày và file; đóng băng version/hash; không gửi trực tiếp state từ frontend | Đọc toàn bộ field cần review; không sửa sau submit | Assignment và quyền submit theo loại hồ sơ; không suy từ chức danh | Submission version/hash, checklist, actor/time, scope, request/idempotency key | D — đề xuất; Q2/Q4 còn mở |
| Rà soát và trả lại hồ sơ | R: `REVIEW-C/F/T` theo phần; A: `KD-OWNER` về kết luận điều phối | C/P/Dp của review assignment | Chỉ review đúng checklist/scope; return bắt buộc reason và issue; không biến return thành BASE reject | Review metadata/checklist/comment; không sửa dữ liệu gốc hoặc amount nếu không có capability draft | Review assignment/ủy quyền chuyên môn; reviewer không tự là BASE approver | Kết luận, issue/reason, before/after state, version reviewed, actor/time, notification | D — đề xuất; Q2 chưa xác nhận reviewer/segregation |
| Ghi nhận kết quả phê duyệt từ BASE | R: `BASE-REC`; A: người được chỉ định cho việc record | C/P/Dp của revision và reference | Đúng revision/hash/mục đích; chỉ ghi kết quả khai báo; `approved` không thành signed/effective/paid; reject/cancel cần reason | BASE reference, decision, decided identity/time, evidence metadata; amount chỉ khi có grant | Chỉ định/ủy quyền record theo Q1–Q3; BASE là nơi quyết định chính thức | Reference/URL/provenance, submitted/evidence hash, decision, actor record khác actor BASE nếu có, audit | D/Q — đề xuất, cần xác nhận Q2 và bằng chứng Q3 |
| Xác minh kết quả và bằng chứng BASE | R: `BASE-VER`; A: owner xác minh được chỉ định | C/P/Dp của revision/reference | Đối chiếu nguồn, version/hash, actor/time, amount/currency; thiếu căn cứ giữ `pending`; sai lệch là `disputed` | Evidence/hash và metadata verification; không sửa quyết định BASE hoặc hồ sơ nguồn | Phân công verify và nguồn chứng cứ được phép; không tự tạo authority | verified/disputed, reason, evidence/hash, actor/time, known_at, request ID | D/Q — đề xuất; cần Q2/Q3, chưa quy chế bốn mắt |
| Đề nghị cấp quyền xem tiền theo dự án | R: `ACCESS-REQ`; A: `KD-OWNER` hoặc owner scope được chỉ định | C/P/Dp và đúng project/company của người nhận | Người nhận đang làm việc, lý do/scope/thời hạn; không đề nghị quyền sửa/xuất/grant nếu chưa nêu riêng | Chỉ metadata assignment và lý do; không cần mở amount/file để lập đề nghị | Assignment/HR status và căn cứ nhu cầu công việc; không suy từ chức danh | Request ID, target user, capability, scope, reason, start/end đề xuất, actor/time | D/Q — đề xuất; cần Q2/Q11 |
| Quyết định cấp quyền | R: `ACCESS-DEC`; A: chủ sở hữu capability được công ty chỉ định | Exact C/P/Dp, user/project/capability | Kiểm conflict, duplicate, company/project, least scope; quyết định không tự tạo grant runtime | Request/evidence/decision metadata; không sửa hồ sơ hợp đồng hay amount | Quyết định/phân công có hiệu lực; `grant.manage` chưa phải quyền mặc định | Decision, approver, reason/evidence, effective range, before/after, audit | D/Q — đề xuất; Q2 chưa xác nhận người quyết định |
| Thực hiện cấp quyền trên hệ thống | R: `ACCESS-OPS`; A: `ACCESS-DEC` về kết quả provision | Exact C/P/Dp đã được quyết định | Chỉ provision đúng decision; active grant unique; transaction/audit; không self-grant; kiểm lại user/company | Grant record và ACL/cache; không sửa contract/BASE/financial record | Quyết định cấp quyền liên kết; quyền kỹ thuật vận hành riêng, không phải authority nghiệp vụ | Grant ID, actor/time, decision link, scope/capability, reason, request/correlation ID, audit | D/R — thiết kế; runtime hiện chỉ superuser fixture dev/test |
| Quyết định thu hồi quyền | R: `ACCESS-DEC`; A: chủ sở hữu capability/HR theo căn cứ | Exact C/P/Dp của grant | Departure/role change/expiry/vi phạm; reason/evidence bắt buộc; không khôi phục grant cũ tự động | Grant metadata và evidence; không xóa lịch sử hoặc đổi hồ sơ nguồn | HR/assignment decision hoặc quyết định security có hiệu lực | Revoke decision, reason/evidence, effective time, affected scope, actor/time, audit case | D/Q — đề xuất; cần Q2/Q11 |
| Thực hiện thu hồi quyền | R: `ACCESS-OPS`; A: `ACCESS-DEC` về việc hoàn tất | Exact scope của grant | Revoke/invalidate cache ở request kế tiếp; chặn API/file/export; không xóa audit; retry idempotent | Grant active/status, ACL/cache và audit; không sửa amount/state nghiệp vụ | Revoke decision liên kết; thao tác kỹ thuật không thay quyết định thu hồi | revoked/expired, actor/time, reason, grant/decision IDs, denied follow-up nếu có | D/R — thiết kế; runtime revoke hiện là active=false/unlink bởi superuser |
| Bàn giao trách nhiệm khi nghỉ/điều chuyển | R: `HR-HANDOVER` + owner cũ/mới; A: `KD-OWNER`/HR owner theo case | Company/department/project và các record được bàn giao | Inventory open task/doc/grant; người nhận xác nhận; giữ actor lịch sử; thu hồi/provision grant qua action riêng | Danh mục hồ sơ, task, assignment, grant metadata đúng scope; không chuyển file/tiền vượt quyền | Quyết định nhân sự, assignment/handover và ủy quyền tạm thời nếu có | Handover checklist/ack, effective date, open items, old/new owner, grant revoke/provision links, audit/notify | D/Q — đề xuất; cần Q2/Q9/Q11 |

**Ranh giới quyền trong ma trận.** `financial.read` chỉ cho xem số tiền/tệp financial trong project scope; không cho sửa. `contract.draft_edit`/`financial.draft_edit` chỉ cho sửa đúng allowlist ở draft; không cho cấp grant. `financial.export` là capability riêng, không suy từ đọc tiền. `grant.manage`/`access.provision`/`access.revoke` là quản trị quyền, không suy từ `financial.read`, chức danh, project assignment hoặc quyền admin kỹ thuật. Người quyết định (`ACCESS-DEC`) và người thao tác (`ACCESS-OPS`) là hai trách nhiệm được tách trong thiết kế; công ty chưa xác nhận chúng bắt buộc là hai cá nhân khác nhau. Tương tự, record/verify BASE là hai vai trò đề xuất và chưa phải quy chế bốn mắt.

**Lý do và khuyến nghị.** Đề xuất trên giữ việc KD điều phối hồ sơ, tách review khỏi quyết định BASE và không suy quyền từ chức danh theo các quan sát E03/E18; đây là lý do thiết kế, không phải quyết định công ty. Hướng đề xuất là capability cấp rõ theo scope; mẫu vai trò chỉ giúp phân công, không tự sinh quyền từ title. Chủ nghiệp vụ được ủy quyền quyết định quyền theo nhu cầu công việc; IT thực hiện và kiểm lại đúng quyết định. Có thể giao cùng một người hai trách nhiệm khi công ty cho phép; trước khi xác nhận không tự cấm hoặc cho phép. Tận dụng Odoo/action theo domain, không xây engine quyền/duyệt mới ngoài nhu cầu slice.

**Backlog xác nhận theo hai nhóm.** Người dùng đã giao tiếp tục phân tích kỹ và đề xuất hướng phù hợp; phản hồi này chưa chỉ định vai trò/cá nhân, scope hoặc quy tắc cùng/khác người. Hai nhóm sau vẫn là backlog nghiệp vụ; khi có đầu mối và căn cứ công ty, ghi câu trả lời vào [readiness mục 7.1](TP_BIZ002_ACCEPTANCE_AND_READINESS.md):

1. **Q2-A — BASE:** công ty chỉ định vai trò nào cho lập/soát/ghi nhận/xác minh kết quả BASE; phạm vi company/project/department nào; căn cứ ủy quyền và evidence tối thiểu nào; có cho cùng người giữ nhiều vai trò hay không?
2. **Q2-B — Grant và bàn giao:** ai tiếp nhận/duyệt đề nghị, ai quyết định cấp/thu hồi, ai thao tác kỹ thuật; trường hợp nghỉ/điều chuyển lấy quyết định HR nào làm căn cứ; quyền xem tiền, sửa, xuất và quản trị grant có owner riêng không?

Cho đến khi có câu trả lời và evidence tương ứng, các dòng trên giữ `D`/`Q`, không chuyển `accepted`, không cấp grant người dùng thật/pilot, không đặt hạn mức ký/duyệt hoặc quy tắc bốn mắt. Nhật ký Q2 và các bundle B01–B03/CTR-002a ở readiness 7.1 phải ghi mã câu hỏi, vai trò xác nhận, phạm vi/môi trường, mã evidence/hash, ngày/phiên bản và gap/bước tiếp theo.

### 7.5. Chính sách đã chọn cho CTR-002a trên test — DEC-021

Người dùng giao AI quyết định vai trò và việc kiểm tra tiền cho luồng nháp. Quyết định này áp dụng cho test fixture, không sửa trạng thái đề xuất của Q2-P1 đối với người thật/BASE/grant/pilot ở mục 7.4.

| Vai trò chức năng | Action/capability | Scope và kiểm soát |
| --- | --- | --- |
| Người lập KD | Tạo/sửa/mở lại nháp: `contract_draft_edit`; gửi/gửi lại: `contract_submit` + `financial_read` | Assignment cùng company/project/department; chỉ draft được sửa; sửa/xóa tiền thêm `financial_draft_edit`; không tự cấp grant |
| Người rà soát thương mại | Reviewer được gán, `contract_review_commercial` + `financial_read`; return cần reason, issue chi tiết optional | Reviewer phải khác người gửi của từng submission/resubmission; kiểm cả backend và picker; không sửa payload gốc |
| Người hỗ trợ/reader | Chỉ đọc metadata trong scope được giao | Không tự có tiền, quyền submit/review hoặc file financial; title không tự tạo capability |

Review thương mại bao gồm kiểm số tiền nên sender/reviewer phải có `financial_read`; không yêu cầu `financial_draft_edit` chỉ để gửi/rá soát. S1/S2 và lịch sử người gửi/reviewer giữ bất biến. Không suy chính sách này thành thẩm quyền BASE/ký/hiệu lực/thanh toán hoặc quy tắc bốn mắt toàn công ty. **CHG-20261028-020 đã triển khai self-review guard ở backend và reviewer picker**: người gửi không xuất hiện trong danh sách reviewer của chính submission/resubmission; gọi trực tiếp vẫn bị từ chối. Guard này chỉ áp dụng cho fixture CTR-002a-P1, không thêm state/capability và không cấp quyền người thật. Kết quả acceptance nằm ở [Ready for Code mục 2.2–2.3](TP_READY_FOR_CODE_GATE.md#22-handoff-đã-thực-hiện-cho-ctr-002a1).

## 8. API, audit và đồng thời

Mọi transition phải có actor/capability, scope, state trước/sau, guard, reason/evidence, audit và người nhận thông báo. Các slice ngoài hợp đồng ở mục 6 phải chi tiết hóa action matrix trước khi code action.

- Actor lấy từ session; không tin company/grant/state/total/approval do frontend quyết định.
- Validate cùng company/project/currency, source scope, parent-child và ID. Cross-scope dùng 403/404 thống nhất, không lộ sự tồn tại hồ sơ.
- Draft sửa theo quyền; đã submit/chốt cần version/revision bất biến. Chặn direct state write cả ORM/RPC.
- Transaction nguyên tử, optimistic version, khóa/constraint khi đổi revision để tránh hai bản mâu thuẫn.
- Idempotency theo actor/project/command/key + payload hash; retry payload khác bị từ chối.
- Audit bảo vệ before/after theo field policy; có actor/time/reason/evidence/version/request ID; chatter không thay toàn bộ audit.
- Tiền theo currency/rounding Odoo, DTO decimal string + currency + basis/verification; JavaScript không tính tiền chính thức.
- Request không tạo tiền thực tế, ghi BASE không auto-post kế toán.

**Sau baseline được phép:** read-only vertical slice cho tp.contract, tp.contract.revision, tp.contract.line và tp.approval.reference; chưa mở command ghi/chốt pháp lý khi Q1/Q2 chưa đóng. CTR-001 đã làm phần này với 4 endpoint GET; actor lấy từ session, ngoài scope trả 404, `no-store`. CTR-002a (CHG-014, chỉ test) thêm command ghi draft/submit/return/rework với CSRF same-origin, `expected_version`, idempotency key, audit và outbox trong cùng transaction; command chốt pháp lý/BASE vẫn chưa mở.

## 9. Câu hỏi còn mở và cổng triển khai

| Mã | Cần xác minh / đầu mối | Tạm thời | Chặn phần nào |
| --- | --- | --- | --- |
| Q1 | Văn bản ký/duyệt/ủy quyền, hạn mức theo loại hồ sơ | authority_pending, không ngưỡng giả | Auto-routing, xác nhận thẩm quyền/action chốt pháp lý |
| Q2 | Phân tách lập/soát/record/verify, người cấp grant | Đề xuất tách record/verify | Cấp quyền ghi/xác minh/chốt cho pilot |
| Q3 | BASE ID/bằng chứng một quyết định thực tế | Manual reference, verification pending | Đồng bộ và dùng evidence chốt |
| Q4 | Thuế/gross-net/currency, ngày hiệu lực/hồi tố/kỳ khóa | Tách date/basis, unknown không suy tính | Tính công nợ/thuế/as-of chính thức, import thật |
| Q5 | Work item/design stage | Catalog riêng, mapping duyệt | Import/báo cáo xuyên hồ sơ |
| Q6 | Invoice/thu/chi chính thức và lịch đối chiếu | Observation chưa đối chiếu | Finance bridge/số liệu chính thức |
| Q7 | Vượt khoán mẹ | Cảnh báo | Policy activate/close allocation |
| Q8 | Sửa/void sau thanh lý, giữ lại/tạm ứng | Không xóa/không tự đảo sổ | Ngoại lệ/nghiệm thu pilot |

Thiếu Q1 không ngăn đọc hồ sơ/thiết kế schema hoặc draft development trên test. Nó ngăn tự nhận thẩm quyền/phát hành quyết định. Không cần người dùng biết mọi hạn mức ngay; khi đến cổng liên quan, đối chiếu văn bản/hồ sơ với đầu mối.

| Giai đoạn | Làm tiếp được | Điều kiện qua cổng |
| --- | --- | --- |
| CTR-001 đọc | Model/revision/line, quyền, DTO, màn hình, BASE reference có nhãn xác minh; dữ liệu giả | Security/API/UI tests, không import thật/action chốt. **Đạt trên dev (CHG-20261028-006);** chờ chủ nghiệp vụ nghiệm thu và Q2 người cấp grant |
| CTR-002a draft | Phát triển draft/submit/return trên test | Capability/CSRF/version/idempotency/audit, negative tests; grant xác nhận trước pilot |
| CTR-002b evidence/pháp lý | Record/verify BASE, chữ ký, hiệu lực | Q1–Q3 và phần Q4/Q8 liên quan; chưa đủ giữ cổng đóng |
| ALC/STL/FIN/IMP | Mỗi nghiệp vụ theo slice | Q4–Q8 liên quan, hồ sơ khử dữ liệu, reconcile, tests và owner nghiệm thu |

## 10. Kết quả và bước tiếp theo

Đã đọc năm nguồn, đối chiếu dạng phụ lục/sửa sai/khoán cấp 2/tiền và lập [ca nghiệm thu giả lập](TP_KD_EVIDENCE_AND_ACCEPTANCE.md). Đây là hoàn tất baseline phân tích BIZ-001.

Chưa có chủ nghiệp vụ ký xác nhận ma trận cho người thật, chưa có văn bản hạn mức, chưa đối chiếu 2–3 bộ hợp đồng/biên bản/phiếu duyệt thực tế đầy đủ. CTR-001 đã chạy trên dev; CTR-002a T1–T6 đã code/kiểm trên test theo DEC-020; CHG-20261028-020 đã bổ sung V01/V02 và self-review guard, với 79 Odoo tests, 22 Vitest và 3 E2E mock cùng 2 E2E live đạt. Các domain còn lại vẫn là thiết kế; kết quả test không thay nghiệm thu công ty.

**Bước tiếp theo:** maintenance CTR-002a.1 đã đạt technical acceptance trên test. Hoàn thiện Q2/hồ sơ khử dữ liệu/owner trước pilot; thu thập Q1–Q4/Q8 liên quan trước action xác minh/chốt pháp lý. Không mở action hoặc phân hệ mới từ kết quả kỹ thuật của test slice.



## KD-PROJECT-RESTRUCTURE-001 — implementation theo capability

CHG-20261109-014 đã thêm hai góc nhìn cùng project ID trên dev20.0.1.8.0;
project lifecycle/investor, gói/lần tham gia, quan hệ vai trò, ba nghĩa tiền và
command WBS/assign/progress có version/lock/retry/history. Quyền mục tiêu kiểm
bằng fixture; grant/owner/reviewer và account5vai trên dev giữ nguyên, V2/TASK-001
vẫn chưa tự duyệt. F1–F3/public-token correction đã hậu kiểm theo scope; không
nhận đây là audit các batch ngoài phạm vi. Xem [workflow chi tiết](TP_KD_PROJECT_RESTRUCTURE_001_WORKFLOW.md)
và [acceptance](../demo/KD_PROJECT_RESTRUCTURE_001_ACCEPTANCE.md).
