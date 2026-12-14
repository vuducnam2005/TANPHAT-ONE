# DB-CONSOLIDATE-001 — Kiểm kê và quyết định từng bảng `tp_`

Tệp sinh tự động bởi `scripts/db_consolidate/report.py` từ ảnh chụp chỉ đọc ngày 2026-12-14. Không sửa tay; chạy lại script khi cần cập nhật.

## 1. Số bảng theo môi trường

| Môi trường | Database | PostgreSQL | Bảng `tp_` | Model lưu | Tạm (wizard) | Quan hệ n-n | SQL thuần | View/MV `tp_` | Partition | Bảng public | Dung lượng `tp_` (KB) | Database (MB) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Laptop dev | `tp_tanphat_dev` | 18.1 | 155 | 101 | 34 | 19 | 1 | 0 | 0 | 651 | 10488 | 107 |
| Laptop test | `tp_tanphat_test` | 18.1 | 238 | 153 | 36 | 47 | 2 | 0 | 0 | 769 | 21216 | 143 |
| DEV/REVIEW | `tp_tanphat_review` | 16.9 | 237 | 153 | 36 | 47 | 1 | 0 | 0 | 768 | 15840 | 104 |
| Production | `tp_tanphat_dev` | 16.9 | 237 | 153 | 36 | 47 | 1 | 0 | 0 | 768 | 17712 | 112 |

Số bảng khác nhau do module cài đặt, không do migration: laptop dev chưa cài tp_data_admin, tp_digital_office, tp_enterprise_governance, tp_enterprise_ops, tp_hr_bank, tp_partner, tp_personal_tools, tp_request. Laptop test, DEV và Production cài cùng bộ module, cùng phiên bản. Laptop test có thêm `tp_meeting_employee_rel` (bảng quan hệ cũ không còn model, chỉ có trên DB thử; không thuộc migration).

## 2. Phân loại (Production)

| Nhóm | Số bảng |
|---|---:|
| A. Nghiệp vụ chính | 56 |
| B. Chi tiết / quan hệ | 80 |
| C. Lịch sử / nhật ký | 38 |
| D. Tạm / đồng bộ / kỹ thuật | 60 |
| E. Có thể gộp | 0 |
| F. Có thể loại bỏ | 0 |
| G. Chờ quyết định nghiệp vụ | 3 |
| **Tổng** | **237** |

Nhóm E và F rỗng: không bảng nào đủ bằng chứng để gộp hay xóa an toàn theo quy tắc của nhiệm vụ (xem `TP_DB_CONSOLIDATE_001.md`).

## 3. Từng bảng

Cột dòng: Laptop dev / Laptop test / DEV / Production (`–` = không có bảng). KB = Production (heap / TOAST / index). FK vào = khóa ngoại từ bảng khác. Field vào = field many2one/many2many lưu trữ trỏ tới model. SQL = số dòng mã Python (ngoài test, migration) nhắc tên bảng.

### tp_admin_delegation (4)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_lich_su_uy_quyen_quan_tri` | `tp.admin.delegation.history` | Lịch sử cấp, chuyển cấp và thu hồi quyền quản trị | Model | C | 0 / 0 / 1 / 3 | 8 / 0 / 32 | 0 | 0 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_tam_cap_nhat_ho_so_ngoai_phong` | `tp.hr.delegated.profile.wizard` | Cập nhật hồ sơ nhân sự ngoài phòng | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_uy_quyen_quan_tri` | `tp.admin.delegation.wizard` | Cấp, thay đổi cấp hoặc thu hồi quyền quản trị | Tạm (wizard) | D | 20 / 0 / 25 / 29 | 8 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_uy_quyen_quan_tri` | `tp.admin.delegation` | Sổ cấp và thu hồi quyền quản trị toàn hệ thống | Model | A | 0 / 11 / 9 / 10 | 8 / 0 / 64 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 9 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_contract (21)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_dong_hop_dong` | `tp.contract.line` | Tan Phat Contract Scope Line | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 56 | 2 | 2 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_gia_tri_dong_hop_dong` | `tp.contract.line.amount` | Tan Phat Contract Line Amount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 1 · menu 0 · cron 0 · view 7 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lan_trinh_hop_dong` | `tp.contract.submission.amount` | Tan Phat Contract Submission Amounts | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_nhat_ky_hop_dong` | `tp.contract.audit.amount` | Protected contract intervention financial snapshots | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_tham_chieu_phe_duyet` | `tp.approval.reference.amount` | Tan Phat BASE Approved Amount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 40 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_hang_doi_thong_bao_hop_dong` | `tp.contract.outbox` | Tan Phat Contract Notification Outbox | Model | D | 0 / 0 / 0 / 0 | 0 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Hàng đợi thông báo hợp đồng (outbox). |
| `tp_hop_dong` | `tp.contract` | Tan Phat Contract | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 22 | 24 | act 1 · menu 1 · cron 0 · view 8 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_khoa_chong_lap_hop_dong` | `tp.contract.idempotency` | Tan Phat Contract Workflow Idempotency Key | Model | D | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Khóa chống lặp thao tác hợp đồng. |
| `tp_lan_trinh_hop_dong` | `tp.contract.submission` | Tan Phat Contract Review Submission | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 72 | 4 | 4 | act 0 · menu 0 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_nhat_ky_hop_dong` | `tp.contract.audit` | Tan Phat Contract Workflow Audit | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 56 | 2 | 2 | act 1 · menu 0 · cron 0 · view 8 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_phien_ban_hop_dong` | `tp.contract.revision` | Tan Phat Contract Revision | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 20 | 22 | act 1 · menu 0 · cron 0 · view 9 | 1 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_tai_lieu_hop_dong` | `tp.contract.document` | Tan Phat Contract Document | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 40 | 1 | 1 | act 1 · menu 0 · cron 0 · view 6 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tam_dong_soan_hop_dong` | `tp.contract.native.draft.line` | Draft scope metadata input | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_lam_lai_hop_dong` | `tp.contract.native.rework` | Begin contract rework | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_nhap_gia_tri_hop_dong` | `tp.contract.native.amount.input` | New financial input, never a baseline copy | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_phu_luc_hop_dong` | `tp.contract.native.amendment` | Create draft amendment | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_soan_hop_dong` | `tp.contract.native.draft` | Create or edit contract draft | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 2 | 2 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_tra_lai_hop_dong` | `tp.contract.native.return` | Return contract for revision | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_trinh_hop_dong` | `tp.contract.native.submit` | Submit contract for review | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_van_de_tra_lai_hop_dong` | `tp.contract.native.return.issue` | Return review issue input | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tham_chieu_phe_duyet` | `tp.approval.reference` | Tan Phat BASE Approval Reference | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 2 | 2 | act 0 · menu 0 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_core (1)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_danh_muc_cong_viec` | `tp.work.item` | Tan Phat Work Item Catalog | Model | A | 6 / 6 / 6 / 6 | 8 / 0 / 48 | 1 | 1 | act 1 · menu 1 · cron 0 · view 4 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_crm_project_bridge (2)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_loai_dich_vu` | `tp.crm.service.type` | Loại dịch vụ CRM | Model | A | 5 / 5 / 5 / 5 | 8 / 0 / 32 | 1 | 1 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tam_chuyen_co_hoi_thanh_du_an` | `tp.crm.convert.project` | Chuyển cơ hội thành dự án | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |

### tp_data_admin (3)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_nhat_ky_quan_tri_du_lieu` | `tp.data.admin.log` | Nhật ký quản trị dữ liệu (bất biến) | Model | C | – / 0 / 0 / 23 | 16 / 0 / 128 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_tam_quan_tri_du_lieu` | `tp.data.admin.wizard` | Xem trước và xác nhận thao tác quản trị dữ liệu | Tạm (wizard) | D | – / 0 / 0 / 29 | 80 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_thung_rac_du_lieu` | `tp.data.trash` | Thùng rác dữ liệu nghiệp vụ | Model | A | – / 0 / 0 / 23 | 16 / 0 / 176 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_digital_office (15)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_bien_ban_hop` | `tp.meeting.minute` | Biên bản họp TPD Holding | Model | B | – / 0 / 0 / 0 | 0 / 0 / 88 | 3 | 1 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_dau_viec_bien_ban_hop` | `tp.meeting.action.item` | Đầu việc kết luận từ Biên bản họp | Model | B | – / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_lich_su_thong_bao` | `tp.announcement.history` | Lịch sử thao tác thông báo | Model | C | – / 26 / 2 / 3 | 8 / 0 / 112 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lk_bien_ban_hop_nguoi_tham_du` | `tp.meeting.minute.attendee_user_ids` | Thành phần tham dự | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_bien_ban_hop_tep` | `tp.meeting.minute.attachment_ids` | Tệp đính kèm | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_phien_ban_thong_bao_tep` | `tp.announcement.version.attachment_ids` | Tệp đính kèm phiên bản | Quan hệ n-n | B | – / 0 / 0 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_quyen_phat_thong_bao_phong_ban` | `tp.announcement.grant.department_ids` | Phòng ban được phép gửi | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_thong_bao_nguoi_dung_nhan` | `tp.announcement.target_user_ids` | Người nhận cụ thể | Quan hệ n-n | B | – / 25 / 0 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_thong_bao_phong_ban_nhan` | `tp.announcement.target_department_ids` | Phòng ban nhận | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_thong_bao_tep` | `tp.announcement.attachment_ids` | Tài liệu đính kèm | Quan hệ n-n | B | – / 0 / 0 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_nguoi_nhan_thong_bao` | `tp.announcement.recipient` | Người nhận thông báo (Snapshot) | Model | B | – / 25 / 11 / 11 | 8 / 0 / 112 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phien_ban_thong_bao` | `tp.announcement.version` | Phiên bản thông báo nội bộ | Model | C | – / 25 / 1 / 1 | 8 / 0 / 48 | 1 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_quyen_phat_thong_bao` | `tp.announcement.grant` | Quyền phát thông báo nội bộ | Model | B | – / 1 / 0 / 1 | 8 / 0 / 64 | 2 | 1 | act 0 · menu 0 · cron 0 · view 0 | 4 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_thong_bao` | `tp.announcement` | Thông báo nội bộ | Model | A | – / 25 / 1 / 1 | 8 / 0 / 224 | 8 | 5 | act 0 · menu 0 · cron 0 · view 0 | 7 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_xac_nhan_doc_thong_bao` | `tp.announcement.ack` | Xác nhận đã đọc thông báo theo phiên bản | Model | C | – / 0 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |

### tp_enterprise_governance (7)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_ban_chup_ke_hoach_du_an` | `tp.project.baseline` | Snapshot Baseline Kế hoạch & Đường găng Dự án | Model | C | – / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_chi_tieu_tai_chinh_quan_tri` | `tp.financial.summary.entry` | Chỉ tiêu Tài chính Quản trị có nguồn chứng minh (11 khái niệm tách biệt) | Model | A | – / 0 / 0 / 0 | 0 / 0 / 56 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_ho_so_giao_nop_du_an` | `tp.project.dossier` | Hồ sơ giao nộp Dự án theo Giai đoạn & Phiên bản | Model | A | – / 0 / 0 / 0 | 0 / 0 / 64 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 5 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lk_cong_viec_phu_thuoc` | `project.task.tp_predecessor_ids, project.task.tp_successor_ids` | Hạng mục tiền nhiệm (DAG) | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 2 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_nhat_ky_moc_tien_do_du_an` | `tp.project.milestone.log` | Nhật ký điều chỉnh mốc tiến độ dự án | Model | C | – / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_phien_ban_ho_so_giao_nop_du_an` | `tp.project.dossier.version` | Phiên bản tệp Hồ sơ dự án | Model | C | – / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_tac_vu_thu_muc_nas` | `tp.nas.folder.job` | Tác vụ khởi tạo cây thư mục NAS theo Mã dự án cố định | Model | D | – / 0 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Hàng đợi tác vụ tạo thư mục NAS. |

### tp_enterprise_ops (12)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_bang_dau_vao_luong` | `tp.payroll.input.sheet` | Bảng đối soát dữ liệu đầu vào tiền lương theo kỳ (chưa giả lập công thức lương) | Model | A | – / 1 / 1 / 1 | 8 / 0 / 64 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_cham_cong_hien_truong` | `tp.field.checkin` | Chấm công hiện trường GPS/Selfie (chờ kích hoạt theo quy chế) | Model | G | – / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tính năng chấm công GPS/Selfie đã dựng sẵn nhưng bị khóa bằng tham số `tp_attendance.field_gps_enabled` cho tới khi có quy chế; 0 dòng ở mọi môi trường. Xóa = bỏ tính năng: cần quyết định nghiệp vụ. |
| `tp_danh_gia_ung_vien` | `tp.applicant.evaluation` | Phiếu đánh giá phỏng vấn ứng viên (bảo mật nội bộ tuyển dụng) | Model | A | – / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_de_xuat_tuyen_dung` | `tp.recruitment.requisition` | Đề xuất nhu cầu tuyển dụng phòng ban | Model | A | – / 0 / 0 / 0 | 0 / 0 / 40 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_dem_su_dung_tro_ly_ai` | `tp.ai.usage.counter` | Bộ đếm giới hạn tần suất sử dụng Trợ lý AI | Model | D | – / 2 / 5 / 12 | 8 / 0 / 80 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 1 | Giữ. Bộ đếm giới hạn tần suất Trợ lý AI. |
| `tp_dong_dau_vao_luong` | `tp.payroll.input.line` | Dòng đối soát đầu vào tiền lương từng nhân viên | Model | B | – / 60 / 39 / 39 | 24 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_hoi_thoai_tro_ly_ai` | `tp.ai.conversation` | Phiên hội thoại Trợ lý AI TPD Holding | Model | A | – / 11 / 1 / 2 | 8 / 0 / 64 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_muc_kien_thuc_tro_ly_ai` | `tp.ai.knowledge.chunk` | Điều / Mục kiến thức nội bộ cho Trợ lý AI TPD Holding | Model | B | – / 22 / 22 / 22 | 72 / 8 / 96 | 0 | 0 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_nhat_ky_tro_ly_ai` | `tp.ai.audit.log` | Nhật ký chẩn đoán kỹ thuật Trợ lý AI (Chỉ Admin gốc) | Model | C | – / 12 / 25 / 41 | 16 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_quy_che_luong` | `tp.payroll.policy` | Quy chế & Tham số Tính lương (Chờ phê duyệt chính thức) | Model | A | – / 1 / 1 / 1 | 8 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tai_lieu_kien_thuc_tro_ly_ai` | `tp.ai.knowledge.doc` | Tài liệu nguồn kiến thức nội bộ cho Trợ lý AI TPD Holding | Model | A | – / 1 / 1 / 1 | 8 / 0 / 144 | 1 | 1 | act 2 · menu 1 · cron 0 · view 4 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tin_nhan_tro_ly_ai` | `tp.ai.message` | Tin nhắn hội thoại Trợ lý AI TPD Holding | Model | B | – / 16 / 4 / 8 | 56 / 0 / 96 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |

### tp_equipment (27)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_anh_xa_cot_nguon_thiet_bi` | `tp.equipment.import.column` | Ánh xạ cột nguồn thiết bị | Model | D | 27 / 0 / 27 / 27 | 8 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Ánh xạ cột tệp nguồn thiết bị. |
| `tp_chi_so_thiet_bi` | `tp.equipment.meter` | Chỉ số đếm thiết bị | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_de_xuat_thiet_bi` | `tp.equipment.proposal` | Đề xuất mua sắm / sửa chữa thiết bị | Model | A | 1 / 0 / 1 / 1 | 8 / 0 / 80 | 6 | 5 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_dong_de_xuat_thiet_bi` | `tp.equipment.proposal.line` | Dòng đề xuất thiết bị | Model | B | 5 / 0 / 5 / 5 | 8 / 0 / 56 | 6 | 6 | act 0 · menu 0 · cron 0 · view 3 | 1 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_dong_doi_chieu_nguon_thiet_bi` | `tp.equipment.import.line` | Dòng đối chiếu nguồn thiết bị | Model | D | 120 / 0 / 120 / 120 | 288 / 0 / 16 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Dòng đối chiếu nguồn thiết bị (có màn hình riêng). |
| `tp_dong_kiem_ke_thiet_bi` | `tp.equipment.inventory.line` | Dòng kiểm kê thiết bị | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 40 | 1 | 1 | act 1 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_dong_phieu_ban_giao_thiet_bi` | `tp.equipment.move.line` | Dòng phiếu bàn giao thiết bị | Model | B | 55 / 0 / 57 / 57 | 8 / 0 / 72 | 0 | 0 | act 1 · menu 1 · cron 0 · view 2 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_dong_phieu_nhap_thiet_bi` | `tp.equipment.receipt.line` | Dòng phiếu nhập thiết bị | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_dot_doi_chieu_nguon_thiet_bi` | `tp.equipment.import.batch` | Nhập và đối chiếu nguồn thiết bị | Model | D | 2 / 0 / 2 / 2 | 8 / 0 / 48 | 3 | 3 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Đợt đối chiếu nguồn thiết bị. |
| `tp_kiem_ke_thiet_bi` | `tp.equipment.inventory` | Kỳ kiểm kê thiết bị | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 6 | 3 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lk_de_xuat_thiet_bi_tep_duyet` | `tp.equipment.proposal.approval_attachment_ids` | Tệp căn cứ duyệt | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_kiem_ke_thiet_bi_vi_tri` | `tp.equipment.inventory.location_ids` | Vị trí / kho | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_tam_dieu_chinh_kiem_ke_thiet_bi_dong` | `tp.equipment.inventory.adjust.line_ids` | Chênh lệch điều chỉnh | Quan hệ n-n | D | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_lk_tam_duyet_de_xuat_thiet_bi_dong` | `tp.equipment.proposal.approval.line_ids` | Dòng được duyệt | Quan hệ n-n | D | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_lk_tam_thao_tac_nhanh_gan_thiet_bi` | `tp.equipment.quick.action.assign_equipment_ids` | Thiết bị trong kho | Quan hệ n-n | D | 0 / 0 / 0 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_lk_tam_thao_tac_nhanh_tra_thiet_bi` | `tp.equipment.quick.action.return_equipment_ids` | Thiết bị trả về kho | Quan hệ n-n | D | 0 / 0 / 0 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_nhat_ky_ra_soat_de_xuat_thiet_bi` | `tp.equipment.proposal.review` | Nhật ký rà soát đề xuất | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_phan_mem_thiet_bi` | `tp.equipment.software` | Phần mềm trên thiết bị | Model | B | 58 / 0 / 58 / 58 | 16 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phieu_ban_giao_thiet_bi` | `tp.equipment.move` | Phiếu bàn giao / thu hồi thiết bị | Model | A | 55 / 0 / 57 / 57 | 24 / 0 / 120 | 6 | 6 | act 2 · menu 2 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_phieu_nhap_thiet_bi` | `tp.equipment.receipt` | Phiếu nhập thiết bị | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 32 | 1 | 1 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tam_dao_phieu_thiet_bi` | `tp.equipment.move.reverse` | Đảo phiếu thiết bị | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_dieu_chinh_kiem_ke_thiet_bi` | `tp.equipment.inventory.adjust` | Điều chỉnh hồ sơ sau kiểm kê | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_duyet_de_xuat_thiet_bi` | `tp.equipment.proposal.approval` | Ghi nhận kết quả duyệt đề xuất | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 2 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_ly_do_thiet_bi` | `tp.equipment.reason.wizard` | Kho thiết bị — nhập lý do | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_thao_tac_nhanh_thiet_bi` | `tp.equipment.quick.action` | Gán / đổi / trả thiết bị | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 8 / 0 / 16 | 2 | 0 | act 1 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_ten_nguon_thiet_bi_da_xac_nhan` | `tp.equipment.import.alias` | Tên nguồn đã xác nhận theo ID | Model | D | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Tên nguồn đã xác nhận theo ID (chống ghép sai). |
| `tp_vi_tri_thiet_bi` | `tp.equipment.location` | Vị trí đặt thiết bị | Model | A | 8 / 0 / 8 / 8 | 8 / 0 / 24 | 10 | 10 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_hr_attendance (14)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_anh_nhan_vien_may_cham_cong` | `tp.hr.attendance.enti.employee.image` | Đồng bộ ảnh hồ sơ nhân viên | Model | D | 0 / 0 / 39 / 39 | 232 / 0 / 208 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Trạng thái đồng bộ ảnh từ máy chấm công theo khóa máy; ảnh nằm ở ir_attachment. |
| `tp_cham_cong_ngay` | `tp.hr.attendance.day` | Ngày công | Model | A | 365 / 538 / 1326 / 1715 | 696 / 0 / 504 | 2 | 2 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Ngày công hiệu lực sau điều chỉnh, nguồn của bảng công/Excel. Prod: 20/1715 ngày lấy theo điều chỉnh đã duyệt, khác giá trị gốc của máy: không gộp với dữ liệu gốc. |
| `tp_dieu_chinh_cham_cong` | `tp.hr.attendance.correction` | Đề nghị điều chỉnh công | Model | A | 0 / 21 / 16 / 32 | 32 / 0 / 192 | 7 | 5 | act 2 · menu 2 · cron 0 · view 5 | 2 | Giữ. Đề nghị điều chỉnh/nghỉ/muộn: giá trị trước/sau, người duyệt, lý do, liên kết `tp.request`, thùng rác và nhật ký quản trị dữ liệu trỏ tới. |
| `tp_du_lieu_may_cham_cong_ngay` | `tp.hr.attendance.enti.day` | Dữ liệu chấm công theo ngày từ máy chấm công | Model | D | 0 / 558 / 1326 / 1716 | 968 / 0 / 600 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 1 | Giữ. Dữ liệu gốc theo ngày từ máy chấm công (raw, hash, trạng thái áp dụng). |
| `tp_lk_dieu_chinh_cham_cong_nguoi_duyet` | `tp.hr.attendance.correction.reviewer_user_ids` | Người nhận duyệt | Quan hệ n-n | B | 0 / 46 / 77 / 123 | 8 / 0 / 32 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_dieu_chinh_cham_cong_tat_ca_nguoi_duyet` | `tp.hr.attendance.correction.all_reviewer_user_ids` | Lịch sử người nhận duyệt | Quan hệ n-n | B | 0 / 0 / 77 / 124 | 8 / 0 / 32 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_ma_nhan_vien_nguon_cham_cong` | `tp.hr.attendance.source.code` | Mã nhân viên trên nguồn API | Model | D | 0 / 26 / 39 / 39 | 8 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Ánh xạ mã trên máy -> nhân viên đã được quản trị xác nhận. |
| `tp_nguon_cham_cong` | `tp.hr.attendance.source` | Nguồn dữ liệu chấm công (API máy) | Model | D | 0 / 1 / 1 / 1 | 80 / 0 / 48 | 4 | 4 | act 1 · menu 1 · cron 1 · view 2 | 3 | Giữ. Cấu hình nguồn máy chấm công và cron đồng bộ. |
| `tp_phien_cham_cong` | `tp.hr.attendance.session` | Phiên vào - ra | Model | A | 299 / 369 / 684 / 850 | 216 / 0 / 352 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Các lần vào/ra theo ngày (nhiều phiên/ngày được hỗ trợ), giữ phiên bị thay thế (`superseded_by_id`, `active`) làm lịch sử điều chỉnh. |
| `tp_quy_tac_cham_cong` | `tp.hr.attendance.rule` | Quy tắc tính công | Model | A | 0 / 0 / 0 / 1 | 8 / 0 / 16 | 2 | 1 | act 1 · menu 1 · cron 0 · view 2 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_su_kien_cham_cong_tho` | `tp.hr.attendance.event` | Sự kiện chấm công thô (API máy) | Model | D | 0 / 0 / 0 / 0 | 0 / 0 / 72 | 0 | 0 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Sự kiện vào/ra thô nhận qua API máy (đường nhận dữ liệu thứ hai). |
| `tp_tam_duyet_dieu_chinh_cham_cong` | `tp.hr.attendance.review.wizard` | Duyệt / trả đề nghị điều chỉnh công | Tạm (wizard) | D | 0 / 12 / 2 / 2 | 8 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_ket_noi_may_cham_cong` | `tp.hr.attendance.enti.config.wizard` | Kết nối chấm công | Tạm (wizard) | D | 0 / 0 / 2 / 2 | 8 / 0 / 16 | 0 | 0 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_thu_hoi_dieu_chinh_cham_cong` | `tp.hr.attendance.withdraw.wizard` | Thu hồi đề nghị điều chỉnh công | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |

### tp_hr_bank (1)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_ngan_hang` | `tp.bank` | Ngân hàng (danh mục NAPAS/VietQR) | Model | A | – / 76 / 76 / 76 | 16 / 0 / 48 | 1 | 1 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_hr_workspace (6)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_hop_dong_nhan_su` | `tp.hr.contract.document` | Hồ sơ hợp đồng nhân sự | Model | A | 1 / 4 / 1 / 1 | 8 / 0 / 16 | 1 | 1 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lk_tam_xoa_nhat_ky_nhan_su_nhat_ky` | `tp.hr.audit.cleanup.audit_ids` | Audit | Quan hệ n-n | D | 0 / 3 / 172 / 172 | 8 / 0 / 32 | 0 | 0 | field Many2many | 0 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_tam_doi_chieu_danh_tinh_nhan_vien` | `tp.hr.identity.wizard` | Đối chiếu danh tính tài khoản nhân viên | Tạm (wizard) | D | 32 / 10 / 24 / 24 | 16 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_tai_khoan_nhan_vien` | `tp.hr.account.wizard` | Tài khoản cá nhân của nhân viên | Tạm (wizard) | D | 65 / 81 / 104 / 107 | 8 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_vai_tro_nhan_vien` | `tp.hr.role.wizard` | Thay đổi vai trò nghiệp vụ nhân viên | Tạm (wizard) | D | 9 / 7 / 14 / 19 | 24 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_xoa_nhat_ky_nhan_su` | `tp.hr.audit.cleanup` | Xác nhận xóa nhật ký khỏi danh sách | Tạm (wizard) | D | 0 / 3 / 5 / 5 | 8 / 0 / 16 | 1 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |

### tp_kd_workspace (43)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_ban_ghi_du_lieu_mau_kinh_doanh` | `tp.kd.dataset.entry` | Durable ownership registry; no business record deletion bypass | Model | G | 1815 / 1815 / 1815 / 1815 | 448 / 0 / 272 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Như `tp.kd.dataset`. |
| `tp_ben_tham_gia_du_an` | `tp.project.participation` | Các bên tham gia dự án theo vai trò | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 1 | 1 | act 0 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_bo_du_lieu_mau_kinh_doanh` | `tp.kd.dataset` | Synthetic dataset provenance; technical operators only | Model | G | 2 / 2 / 2 / 2 | 8 / 0 / 32 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bộ dữ liệu mẫu KD (2 bộ, tạo 2026-11-06) còn trên Production; nhiều dòng đăng ký trỏ tới bản ghi mẫu đã bị xóa. Dọn dữ liệu mẫu là việc riêng, cần quyết định. |
| `tp_de_nghi_thanh_toan` | `tp.payment.request` | Đề nghị thanh toán và đối chiếu | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 2 | 2 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_gia_tri_de_nghi_thanh_toan` | `tp.payment.request.amount` | PaymentRequestAmount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_giao_khoan` | `tp.allocation.amount` | Giá trị hồ sơ khoán có quyền riêng | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_goi_thau` | `tp.bid.package.amount` | Giá gói, giá chào và phần việc công ty tách biệt | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 3 | 1 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_ke_hoach_dinh_ky` | `tp.periodic.plan.amount` | PeriodicPlanAmount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lich_su_de_nghi_thanh_toan` | `tp.payment.request.event.amount` | PaymentRequestEventAmount | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lich_su_giao_khoan` | `tp.allocation.event.amount` | Giá trị bất biến tại lần trình khoán | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lich_su_ke_hoach_dinh_ky` | `tp.periodic.plan.event.amount` | PeriodicPlanEventAmount | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lich_su_nghiem_thu` | `tp.acceptance.event.amount` | AcceptanceEventAmount | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_lich_su_san_luong` | `tp.production.event.amount` | ProductionEventAmount | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_nghiem_thu` | `tp.acceptance.amount` | AcceptanceAmount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_gia_tri_san_luong` | `tp.production.amount` | ProductionAmount | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp. |
| `tp_giao_khoan` | `tp.allocation` | Hồ sơ giao khoán | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 4 | 4 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_goi_thau` | `tp.bid.package` | Gói thầu thuộc dự án | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 5 | 5 | act 1 · menu 1 · cron 0 · view 4 | 2 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_ho_so_kinh_doanh` | `tp.kd.document` | Versioned typed dossier evidence | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_ho_so_nang_luc` | `tp.credential` | Hồ sơ năng lực và chứng chỉ tổng hợp | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 32 | 2 | 2 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_ke_hoach_dinh_ky` | `tp.periodic.plan` | Kế hoạch tháng quý năm | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 32 | 2 | 2 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lich_su_cong_viec` | `tp.task.update` | Lịch sử thực hiện công việc append-only | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_de_nghi_thanh_toan` | `tp.payment.request.event` | PaymentRequestEvent | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_dieu_hanh_phong_kinh_doanh` | `tp.kd.head.event` | Department management immutable journal | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_giao_khoan` | `tp.allocation.event` | Lịch sử giao khoán bất biến | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_ho_so_nang_luc` | `tp.credential.event` | Lịch sử hồ sơ năng lực | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_ke_hoach_dinh_ky` | `tp.periodic.plan.event` | PeriodicPlanEvent | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_nghia_vu_ho_so` | `tp.obligation.event` | Lịch sử checklist nghĩa vụ | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_nghiem_thu` | `tp.acceptance.event` | AcceptanceEvent | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_san_luong` | `tp.production.event` | ProductionEvent | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lk_co_hoi_ho_so_nang_luc` | `crm.lead.kd_credential_link_ids` | Kd Credential Link | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_nghia_vu_ho_so` | `tp.obligation` | Checklist nghĩa vụ và hồ sơ còn thiếu | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 1 | 1 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_nghiem_thu` | `tp.acceptance` | Hồ sơ đợt nghiệm thu nội bộ | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 3 | 3 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_nhat_ky_du_an` | `tp.project.update` | Nhật ký quản trị dự án append-only | Model | C | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 2 | 2 | act 0 · menu 0 · cron 0 · view 3 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_quyen_kinh_doanh` | `tp.kd.grant` | KD synthetic-scope capability; Q2 not authorized for real users | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_san_luong` | `tp.production` | Hồ sơ sản lượng theo kỳ | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 24 | 3 | 3 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tam_bao_cao_kinh_doanh` | `tp.kd.report.center` | Trung tâm Báo cáo KH-KD | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 1 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_cap_nhat_cong_viec` | `tp.task.command` | Thao tác WBS, giao việc, tiến độ theo capability riêng | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_cap_nhat_du_an` | `tp.project.command` | Cập nhật dự án theo capability | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_chuyen_trang_thai_kinh_doanh` | `tp.kd.transition` | Thao tác hồ sơ KH-KD | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 1 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_dieu_hanh_phong_kinh_doanh` | `tp.kd.head.command` | Scoped department management command | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 1 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_gia_tri_co_hoi_kinh_doanh` | `tp.kd.opportunity.money` | Sửa giá trị hồ sơ dự án dự kiến theo quyền hiện hành | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_tong_quan_du_an` | `tp.project.perspective` | Tổng quan thực hiện và quản trị dự án | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 2 · menu 2 · cron 0 · view 2 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_tong_quan_kinh_doanh` | `tp.kd.overview` | Tổng quan Kế hoạch Kinh doanh | Tạm (wizard) | D | 2 / 2 / 2 / 2 | 8 / 0 / 16 | 0 | 0 | act 1 · menu 2 · cron 0 · view 9 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |

### tp_organization (3)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_dong_nhap_nhan_su` | `tp.hr.import.line` | TP HR roster preview row | Model | D | 78 / 78 / 78 / 78 | 24 / 0 / 16 | 0 | 0 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Dòng xem trước/đã áp dụng của đợt nhập nhân sự: bằng chứng tạo/bỏ qua, chống nhập trùng. |
| `tp_dot_nhap_nhan_su` | `tp.hr.import.batch` | TP HR roster import | Model | D | 2 / 2 / 2 / 2 | 8 / 56 / 16 | 2 | 2 | act 1 · menu 1 · cron 0 · view 4 | 1 | Giữ. Đợt nhập Excel nhân sự: giữ tệp gốc, checksum, kết quả; nhân viên trỏ về đợt nhập. |
| `tp_nhat_ky_ho_so_nhan_vien` | `tp.hr.employee.audit` | Nhật ký xóa hồ sơ và sửa mã nhân viên | Model | C | 42 / 880 / 200 / 503 | 216 / 0 / 128 | 1 | 1 | act 1 · menu 1 · cron 0 · view 3 | 3 | Giữ. Nhật ký xóa hồ sơ và sửa mã nhân viên (503 dòng Prod). |

### tp_partner (10)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_danh_gia_nha_thau_phu` | `tp.partner.evaluation` | Đánh giá nhà thầu phụ | Model | A | – / 4 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 2 · menu 2 · cron 0 · view 5 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_dong_nhap_doi_tac` | `tp.partner.import.line` | Dòng truy vết nhập danh bạ CRM | Model | D | – / 476 / 476 / 476 | 200 / 0 / 168 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Dòng truy vết nhập CRM, gồm dòng chờ đối chiếu; không nhập lại Excel. |
| `tp_dot_nhap_doi_tac` | `tp.partner.import.batch` | Đợt nhập danh bạ CRM từ Excel | Model | D | – / 2 / 2 / 2 | 8 / 0 / 80 | 3 | 3 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đợt nhập danh bạ CRM: giữ tệp, kết quả, truy vết. |
| `tp_linh_vuc_doi_tac` | `tp.partner.specialty` | Lĩnh vực chuyên môn của đối tác | Model | A | – / 9 / 9 / 9 | 8 / 0 / 16 | 1 | 1 | act 1 · menu 1 · cron 0 · view 2 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lk_doi_tac_linh_vuc` | `res.partner.tp_specialty_ids` | Lĩnh vực | Quan hệ n-n | B | – / 7 / 228 / 228 | 16 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_doi_tac_tinh_thanh` | `res.partner.tp_region_state_ids` | Khu vực hoạt động | Quan hệ n-n | B | – / 1 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_doi_tac_vai_tro` | `res.partner.tp_partner_role_ids` | Vai trò | Quan hệ n-n | B | – / 9 / 224 / 224 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_tai_lieu_nang_luc_doi_tac` | `tp.partner.document` | Tài liệu năng lực của đối tác | Model | A | – / 3 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 1 · menu 1 · cron 1 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_tam_nhap_doi_tac` | `tp.partner.import.wizard` | Trợ lý nhập danh bạ CRM từ Excel (xem trước & áp dụng an toàn) | Tạm (wizard) | D | – / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_vai_tro_doi_tac` | `tp.partner.role` | Vai trò đối tác | Model | A | – / 7 / 7 / 7 | 8 / 0 / 32 | 1 | 1 | act 1 · menu 1 · cron 0 · view 2 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_personal_tools (3)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_lk_lich_nhan_vien_duoc_moi` | `calendar.event.tp_invited_employee_ids` | Nhân sự được mời họp | Quan hệ n-n | B | – / 23 / 0 / 3 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_nhat_ky_chong_lap_cong_cu_ca_nhan` | `tp.personal.operation.log` | Nhật ký chống lặp thao tác Công cụ cá nhân | Model | C | – / 83 / 7 / 6 | 8 / 0 / 80 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_phong_hop` | `tp.meeting.room` | Phòng họp nội bộ TPD Holding | Model | A | – / 9 / 0 / 1 | 8 / 0 / 64 | 2 | 2 | act 0 · menu 0 · cron 0 · view 0 | 4 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_project (4)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_lich_su_trach_nhiem_phong_kinh_doanh` | `tp.kd.department.role.event` | Department Responsibility Provisioning History | Model | C | 5 / 1 / 11 / 11 | 16 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_phan_cong_du_an` | `tp.project.assignment` | Tan Phat Project Assignment | Model | B | 0 / 1 / 0 / 0 | 0 / 0 / 40 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_quyen_du_an` | `tp.project.grant` | Tan Phat Project Capability Grant | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_trach_nhiem_phong_kinh_doanh` | `tp.kd.department.role` | KH-KD Department Head Responsibility | Model | A | 2 / 1 / 3 / 3 | 8 / 0 / 96 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 2 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |

### tp_reporting (29)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_chi_dao_bao_cao` | `tp.report.directive` | Chỉ đạo và việc cần xử lý | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 40 | 1 | 0 | act 1 · menu 1 · cron 0 · view 3 | 3 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_chi_tieu_tai_chinh_bao_cao` | `tp.report.metric` | Chỉ tiêu tài chính — định nghĩa riêng | Model | A | 0 / 1 / 0 / 0 | 0 / 0 / 16 | 1 | 1 | act 1 · menu 1 · cron 0 · view 3 | 1 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_dong_ket_qua_bao_cao` | `tp.report.line` | Dòng kết quả báo cáo | Model | B | 0 / 147 / 0 / 0 | 0 / 0 / 48 | 7 | 5 | act 2 · menu 0 · cron 0 · view 4 | 3 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_gia_tri_tai_chinh_bao_cao` | `tp.report.value` | Giá trị tài chính có nguồn — quyền tách biệt | Model | B | 0 / 3 / 0 / 0 | 0 / 0 / 40 | 2 | 0 | act 2 · menu 1 · cron 0 · view 3 | 3 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_ho_so_bao_cao` | `tp.report.document` | Hồ sơ báo cáo | Model | A | 0 / 14 / 0 / 0 | 0 / 0 / 88 | 10 | 9 | act 5 · menu 4 · cron 0 · view 6 | 6 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_ke_hoach_bao_cao` | `tp.report.plan` | Mục tiêu và kế hoạch | Model | A | 0 / 9 / 0 / 0 | 0 / 0 / 72 | 7 | 6 | act 2 · menu 1 · cron 0 · view 3 | 4 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lich_bao_cao` | `tp.report.schedule` | Lịch báo cáo — cấu hình kỹ thuật | Model | A | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 1 | 0 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_lich_su_bao_cao` | `tp.report.event` | Lịch sử báo cáo | Model | C | 0 / 36 / 0 / 0 | 0 / 0 / 48 | 0 | 0 | act 3 · menu 0 · cron 0 · view 3 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lk_chi_dao_bao_cao_minh_chung` | `tp.report.directive.evidence_ids` | Evidence | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_dong_ket_qua_bao_cao_minh_chung` | `tp.report.line.evidence_ids` | Evidence | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_dong_ket_qua_bao_cao_nguoi_phoi_hop` | `tp.report.line.collaborator_ids` | Collaborator | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_gia_tri_tai_chinh_bao_cao_minh_chung` | `tp.report.value.evidence_ids` | Evidence | Quan hệ n-n | B | 0 / 3 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_gia_tri_tai_chinh_bao_cao_phien_ban` | `tp.report.value.snapshot_ids` | Snapshot | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 2 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_ho_so_bao_cao_phu_thuoc` | `tp.report.document.dependency_ids` | Dependency | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_ke_hoach_bao_cao_nguoi_phoi_hop` | `tp.report.plan.collaborator_ids` | Collaborator | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_phien_ban_bao_cao_phu_thuoc` | `tp.report.snapshot.dependency_ids` | Dependency | Quan hệ n-n | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_tam_ly_do_tra_lai_bao_cao_dong` | `tp.report.reason.line_ids` | Đầu việc cần bổ sung | Quan hệ n-n | D | 0 / 2 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. Quan hệ của hộp thoại: theo hộp thoại. |
| `tp_mau_bao_cao` | `tp.report.template` | Mẫu báo cáo | Model | A | 5 / 5 / 5 / 5 | 8 / 0 / 48 | 2 | 2 | act 1 · menu 1 · cron 0 · view 3 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_muc_danh_gia_bao_cao` | `tp.report.rating` | Danh mục mức đánh giá của cấp trên | Model | A | 5 / 5 / 5 / 5 | 8 / 0 / 32 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_muc_uu_tien_bao_cao` | `tp.report.priority` | Danh mục mức ưu tiên dùng chung | Model | A | 4 / 4 / 4 / 4 | 8 / 0 / 32 | 2 | 2 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_nghia_vu_nop_bao_cao` | `tp.report.obligation` | Nghĩa vụ nộp báo cáo | Model | A | 0 / 4 / 0 / 0 | 0 / 0 / 40 | 0 | 0 | act 2 · menu 1 · cron 0 · view 3 | 2 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_nhan_xet_bao_cao` | `tp.report.review` | Nhận xét, phản hồi và đính chính bất biến | Model | C | 0 / 21 / 0 / 0 | 0 / 0 / 32 | 2 | 2 | act 4 · menu 0 · cron 0 · view 3 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_noi_dung_phan_mau_bao_cao` | `tp.report.section.content` | Nội dung từng phần mẫu báo cáo | Model | B | 0 / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | act 1 · menu 0 · cron 0 · view 3 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phan_mau_bao_cao` | `tp.report.section` | Phần mẫu báo cáo | Model | B | 5 / 5 / 5 / 5 | 8 / 0 / 16 | 1 | 1 | act 2 · menu 1 · cron 0 · view 3 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phan_quyen_bao_cao` | `tp.report.assignment` | Phân quyền báo cáo có phạm vi | Model | B | 0 / 23 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 1 · menu 1 · cron 0 · view 3 | 2 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phien_ban_bao_cao` | `tp.report.snapshot` | Phiên bản báo cáo bất biến | Model | C | 0 / 11 / 0 / 0 | 0 / 0 / 40 | 7 | 6 | act 2 · menu 0 · cron 0 · view 3 | 5 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_tam_chuyen_viec_ton_bao_cao` | `tp.report.carry.work` | Chuyển đầu việc tồn sang kỳ sau | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_ly_do_tra_lai_bao_cao` | `tp.report.reason` | Lý do trả lại/điều chỉnh | Tạm (wizard) | D | 0 / 2 / 0 / 0 | 0 / 0 / 8 | 1 | 0 | act 0 · menu 0 · cron 0 · view 1 | 0 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |
| `tp_tam_sao_chep_co_cau_bao_cao` | `tp.report.copy.plan` | Sao chép cơ cấu sang kỳ mới | Tạm (wizard) | D | 0 / 0 / 0 / 0 | 0 / 0 / 8 | 0 | 0 | act 0 · menu 0 · cron 0 · view 1 | 1 | Giữ. Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại. |

### tp_request (31)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_buoc_duyet_loai_yeu_cau` | `tp.request.type.step` | Bước duyệt trong loại đề nghị | Model | B | – / 35 / 35 / 35 | 8 / 0 / 32 | 1 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_buoc_duyet_yeu_cau` | `tp.request.step` | Bước duyệt thực tế của hồ sơ đề nghị | Model | B | – / 12 / 7 / 18 | 8 / 0 / 64 | 4 | 3 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_chi_tiet_lich_su_yeu_cau` | `tp.request.history.change` | Chi tiết thay đổi từng trường dữ liệu của đề nghị | Model | C | – / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_danh_dau_yeu_cau` | `tp.request.bookmark` | Đánh dấu hồ sơ cá nhân | Model | B | – / 0 / 0 / 0 | 8 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_gia_tri_truong_buoc_duyet` | `tp.request.step.field.value` | Giá trị trường dữ liệu do người duyệt / thực hiện nhập | Model | B | – / 0 / 0 / 0 | 0 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_lich_su_loai_yeu_cau` | `tp.request.type.history` | Lịch sử thay đổi cấu hình mẫu yêu cầu phê duyệt | Model | C | – / 0 / 0 / 0 | 0 / 0 / 24 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lich_su_yeu_cau` | `tp.request.history` | Lịch sử bất biến của hồ sơ đề nghị | Model | C | – / 33 / 37 / 85 | 24 / 0 / 96 | 1 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_lk_buoc_duyet_loai_yeu_cau_nguoi_duyet` | `tp.request.type.step.approver_user_ids` | Người duyệt cụ thể | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_buoc_duyet_yeu_cau_nguoi_duyet` | `tp.request.step.eligible_user_ids` | Người được phép duyệt | Quan hệ n-n | B | – / 12 / 27 / 54 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_loai_yeu_cau_nguoi_dung` | `tp.request.type.allowed_user_ids` | Người dùng được phép gửi | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_loai_yeu_cau_nguoi_theo_doi` | `tp.request.type.default_follower_user_ids` | Người theo dõi mặc định | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_loai_yeu_cau_nguoi_thuc_hien` | `tp.request.type.executor_user_ids` | Người thực hiện cụ thể | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_loai_yeu_cau_phong_ban` | `tp.request.type.allowed_department_ids` | Phòng ban được phép gửi | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_quy_tac_theo_doi_loai_yeu_cau_nguoi_dung` | `tp.request.type.follower.rule.user_ids` | Người theo dõi tự động | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_uy_quyen_phe_duyet_loai_yeu_cau` | `tp.request.delegation.type_ids` | Loại đề nghị áp dụng | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_uy_quyen_phe_duyet_phong_ban` | `tp.request.delegation.department_ids` | Phòng ban áp dụng (tùy chọn) | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_nguoi_duyet_hien_tai` | `tp.request.current_approver_ids` | Người đang đến lượt duyệt | Quan hệ n-n | B | – / 4 / 1 / 0 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_nguoi_theo_doi` | `tp.request.follower_user_ids` | Người theo dõi | Quan hệ n-n | B | – / 0 / 1 / 1 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_nguoi_thuc_hien` | `tp.request.executor_user_ids` | Người được phép thực hiện | Quan hệ n-n | B | – / 21 / 11 / 11 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_phieu_ban_giao_thiet_bi` | `tp.request.equipment_move_ids` | Phiếu bàn giao / thu hồi liên kết | Quan hệ n-n | B | – / 0 / 0 / 0 | 0 / 0 / 16 | 0 | 0 | field Many2many | 0 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_quan_tri_duoc_chon` | `tp.request.selected_admin_ids` | Admin được chọn xử lý | Quan hệ n-n | B | – / 2 / 1 / 1 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_tat_ca_nguoi_duyet` | `tp.request.all_approver_ids` | Tất cả người trong tuyến duyệt | Quan hệ n-n | B | – / 50 / 90 / 152 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_lk_yeu_cau_tep` | `tp.request.attachment_ids` | Tệp đính kèm | Quan hệ n-n | B | – / 0 / 0 / 1 | 8 / 0 / 32 | 0 | 0 | field Many2many | 1 | Giữ. ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ. |
| `tp_loai_yeu_cau` | `tp.request.type` | Loại đề nghị & cấu hình quy trình | Model | A | – / 24 / 24 / 24 | 72 / 0 / 112 | 11 | 7 | act 0 · menu 0 · cron 0 · view 2 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_loai_yeu_cau_ghim` | `tp.request.type.favorite` | Mẫu đề nghị ghim cá nhân | Model | B | – / 0 / 0 / 0 | 0 / 0 / 32 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_phien_ban_yeu_cau` | `tp.request.version` | Bản chụp phiên bản bất biến của hồ sơ đề nghị | Model | C | – / 0 / 9 / 17 | 56 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp. |
| `tp_quy_tac_theo_doi_loai_yeu_cau` | `tp.request.type.follower.rule` | Luật người theo dõi mặc định theo phòng ban | Model | B | – / 0 / 0 / 0 | 0 / 0 / 24 | 1 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_quyet_dinh_buoc_duyet` | `tp.request.step.decision` | Quyết định từng người trên bước duyệt | Model | A | – / 6 / 9 / 36 | 8 / 0 / 112 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_truong_loai_yeu_cau` | `tp.request.type.field` | Trường dữ liệu động của loại đề nghị | Model | B | – / 16 / 16 / 16 | 16 / 0 / 64 | 0 | 0 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines. |
| `tp_uy_quyen_phe_duyet` | `tp.request.delegation` | Ủy quyền phê duyệt tạm thời | Model | A | – / 0 / 0 / 0 | 0 / 0 / 56 | 3 | 1 | act 0 · menu 0 · cron 0 · view 0 | 0 | Giữ. Đối tượng nghiệp vụ riêng có màn hình/quyền riêng. |
| `tp_yeu_cau` | `tp.request` | Hồ sơ Yêu cầu phê duyệt | Model | A | – / 14 / 19 / 42 | 80 / 0 / 528 | 16 | 9 | act 0 · menu 0 · cron 1 · view 3 | 0 | Giữ. Hồ sơ yêu cầu phê duyệt; 23/42 dòng Prod đang ở thùng rác (ẩn khỏi ORM theo nghiệp vụ). |

### tp_web_login/tp_core (2)

| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |
|---|---|---|---|---|---|---|---:|---:|---|---:|---|
| `tp_meeting_employee_rel` | `(SQL thuần)` | Bảng không có model | Kỹ thuật | D | – / 10 / – / – | 8 / 0 / 32 | 0 | 0 | session guard | 0 | Giữ. Không còn model sở hữu; chỉ có trên môi trường thử, xem mục bảng lạ. |
| `tp_phien_dang_nhap_hieu_luc` | `(SQL thuần)` | Phiên đăng nhập đang hiệu lực (một phiên mỗi tài khoản) | Kỹ thuật | D | 1 / 44 / 5 / 9 | 8 / 0 / 16 | 0 | 0 | session guard | 8 | Giữ. Tạo bằng SQL trong cơ chế một phiên đăng nhập; không phải model. |

