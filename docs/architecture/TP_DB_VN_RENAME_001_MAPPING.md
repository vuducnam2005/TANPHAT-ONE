# DB-VN-RENAME-001 — Bảng ánh xạ đầy đủ (sinh tự động)

Sinh bởi `scripts/db_vn_rename/report.py` từ `custom_addons/tp_core/migration_tools/db_vn_rename_map.json` (map v2) và inventory chỉ đọc chụp **trước** migration. Số dòng là `count(*)` chính xác; dung lượng là heap+TOAST+index (KB).

## Tổng quan theo môi trường (trước migration)

| Môi trường | PostgreSQL | Tổng bảng public | Bảng `tp_` | Bảng `tp_` có dữ liệu | Tổng dòng `tp_` | Dung lượng `tp_` (KB) | DB size (KB) |
|---|---|---:|---:|---:|---:|---:|---:|
| Production | 16.9 (Debian 16.9-1.pgdg110+1) | 769 | 238 | 86 | 9,546 | 17,576 | 113,412 |
| DEV-REVIEW | 16.9 (Debian 16.9-1.pgdg110+1) | 769 | 238 | 79 | 7,843 | 14,704 | 99,388 |
| Laptop-test | 18.1 | 770 | 239 | 85 | 6,022 | 19,688 | 142,502 |
| Laptop-dev | 18.1 | 663 | 164 | 41 | 7,350 | 15,208 | 112,198 |

## Ánh xạ bảng (đổi tên, giữ nguyên dữ liệu, id, cột, khóa)

`—` = bảng không tồn tại ở môi trường đó (module chưa cài) → `NOT_APPLICABLE`, không tạo bảng rỗng.

| # | Tên cũ | Tên mới | Loại | Module | Model / field | Production dòng | Production KB | DEV-REVIEW dòng | DEV-REVIEW KB | Laptop-test dòng | Laptop-test KB | Laptop-dev dòng | Laptop-dev KB |
|---:|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `tp_admin_delegation` | `tp_uy_quyen_quan_tri` | model | tp_admin_delegation | tp.admin.delegation | 10 | 80 | 9 | 80 | 11 | 120 | 0 | 40 |
| 2 | `tp_admin_delegation_history` | `tp_lich_su_uy_quyen_quan_tri` | model | tp_admin_delegation | tp.admin.delegation.history | 3 | 48 | 1 | 48 | 0 | 64 | — | — |
| 3 | `tp_admin_delegation_wizard` | `tp_tam_uy_quyen_quan_tri` | transient | tp_admin_delegation | tp.admin.delegation.wizard | 29 | 32 | 25 | 32 | 0 | 32 | 20 | 32 |
| 4 | `tp_hr_delegated_profile_wizard` | `tp_tam_cap_nhat_ho_so_ngoai_phong` | transient | tp_admin_delegation | tp.hr.delegated.profile.wizard | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 5 | `tp_approval_reference` | `tp_tham_chieu_phe_duyet` | model | tp_contract | tp.approval.reference | 0 | 56 | 0 | 56 | 0 | 144 | 0 | 112 |
| 6 | `tp_approval_reference_amount` | `tp_gia_tri_tham_chieu_phe_duyet` | model | tp_contract | tp.approval.reference.amount | 0 | 48 | 0 | 48 | 0 | 112 | 0 | 96 |
| 7 | `tp_contract` | `tp_hop_dong` | model | tp_contract | tp.contract | 0 | 56 | 0 | 56 | 0 | 128 | 0 | 112 |
| 8 | `tp_contract_audit` | `tp_nhat_ky_hop_dong` | model | tp_contract | tp.contract.audit | 0 | 64 | 0 | 64 | 0 | 160 | 0 | 128 |
| 9 | `tp_contract_audit_amount` | `tp_gia_tri_nhat_ky_hop_dong` | model | tp_contract | tp.contract.audit.amount | 0 | 40 | 0 | 40 | 0 | 128 | 0 | 40 |
| 10 | `tp_contract_document` | `tp_tai_lieu_hop_dong` | model | tp_contract | tp.contract.document | 0 | 48 | 0 | 48 | 0 | 112 | 0 | 96 |
| 11 | `tp_contract_idempotency` | `tp_khoa_chong_lap_hop_dong` | model | tp_contract | tp.contract.idempotency | 0 | 32 | 0 | 32 | 0 | 72 | 0 | 96 |
| 12 | `tp_contract_line` | `tp_dong_hop_dong` | model | tp_contract | tp.contract.line | 0 | 64 | 0 | 64 | 0 | 144 | 0 | 128 |
| 13 | `tp_contract_line_amount` | `tp_gia_tri_dong_hop_dong` | model | tp_contract | tp.contract.line.amount | 0 | 56 | 0 | 56 | 0 | 128 | 0 | 112 |
| 14 | `tp_contract_native_amendment` | `tp_tam_phu_luc_hop_dong` | transient | tp_contract | tp.contract.native.amendment | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 16 |
| 15 | `tp_contract_native_amount_input` | `tp_tam_nhap_gia_tri_hop_dong` | transient | tp_contract | tp.contract.native.amount.input | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 32 |
| 16 | `tp_contract_native_draft` | `tp_tam_soan_hop_dong` | transient | tp_contract | tp.contract.native.draft | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 32 |
| 17 | `tp_contract_native_draft_line` | `tp_tam_dong_soan_hop_dong` | transient | tp_contract | tp.contract.native.draft.line | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 32 |
| 18 | `tp_contract_native_return` | `tp_tam_tra_lai_hop_dong` | transient | tp_contract | tp.contract.native.return | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 32 |
| 19 | `tp_contract_native_return_issue` | `tp_tam_van_de_tra_lai_hop_dong` | transient | tp_contract | tp.contract.native.return.issue | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 16 |
| 20 | `tp_contract_native_rework` | `tp_tam_lam_lai_hop_dong` | transient | tp_contract | tp.contract.native.rework | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 32 |
| 21 | `tp_contract_native_submit` | `tp_tam_trinh_hop_dong` | transient | tp_contract | tp.contract.native.submit | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 32 |
| 22 | `tp_contract_outbox` | `tp_hang_doi_thong_bao_hop_dong` | model | tp_contract | tp.contract.outbox | 0 | 72 | 0 | 72 | 0 | 160 | 0 | 144 |
| 23 | `tp_contract_revision` | `tp_phien_ban_hop_dong` | model | tp_contract | tp.contract.revision | 0 | 56 | 0 | 56 | 0 | 120 | 0 | 112 |
| 24 | `tp_contract_submission` | `tp_lan_trinh_hop_dong` | model | tp_contract | tp.contract.submission | 0 | 80 | 0 | 80 | 0 | 216 | 0 | 192 |
| 25 | `tp_contract_submission_amount` | `tp_gia_tri_lan_trinh_hop_dong` | model | tp_contract | tp.contract.submission.amount | 0 | 56 | 0 | 56 | 0 | 152 | 0 | 112 |
| 26 | `tp_work_item` | `tp_danh_muc_cong_viec` | model | tp_core | tp.work.item | 6 | 64 | 6 | 64 | 6 | 64 | 6 | 64 |
| 27 | `tp_crm_convert_project` | `tp_tam_chuyen_co_hoi_thanh_du_an` | transient | tp_crm_project_bridge | tp.crm.convert.project | 0 | 16 | 0 | 16 | 0 | 48 | — | — |
| 28 | `tp_crm_service_type` | `tp_loai_dich_vu` | model | tp_crm_project_bridge | tp.crm.service.type | 5 | 48 | 5 | 48 | 5 | 48 | — | — |
| 29 | `tp_data_admin_log` | `tp_nhat_ky_quan_tri_du_lieu` | model | tp_data_admin | tp.data.admin.log | 23 | 176 | 0 | 72 | 0 | 152 | — | — |
| 30 | `tp_data_admin_wizard` | `tp_tam_quan_tri_du_lieu` | transient | tp_data_admin | tp.data.admin.wizard | 29 | 128 | 0 | 16 | 0 | 32 | — | — |
| 31 | `tp_data_trash` | `tp_thung_rac_du_lieu` | model | tp_data_admin | tp.data.trash | 23 | 224 | 0 | 96 | 0 | 240 | — | — |
| 32 | `tp_announcement` | `tp_thong_bao` | model | tp_digital_office | tp.announcement | 1 | 240 | 1 | 240 | 25 | 264 | — | — |
| 33 | `tp_announcement_ack` | `tp_xac_nhan_doc_thong_bao` | model | tp_digital_office | tp.announcement.ack | 0 | 56 | 0 | 56 | 0 | 56 | — | — |
| 34 | `tp_announcement_attachment_rel` | `tp_lk_thong_bao_tep` | relation | tp_digital_office | tp.announcement.attachment_ids | 0 | 40 | 0 | 16 | 0 | 16 | — | — |
| 35 | `tp_announcement_grant` | `tp_quyen_phat_thong_bao` | model | tp_digital_office | tp.announcement.grant | 1 | 80 | 0 | 40 | 1 | 80 | — | — |
| 36 | `tp_announcement_grant_dept_rel` | `tp_lk_quyen_phat_thong_bao_phong_ban` | relation | tp_digital_office | tp.announcement.grant.department_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 37 | `tp_announcement_history` | `tp_lich_su_thong_bao` | model | tp_digital_office | tp.announcement.history | 3 | 128 | 2 | 128 | 26 | 160 | — | — |
| 38 | `tp_announcement_recipient` | `tp_nguoi_nhan_thong_bao` | model | tp_digital_office | tp.announcement.recipient | 11 | 128 | 11 | 128 | 25 | 176 | — | — |
| 39 | `tp_announcement_target_dept_rel` | `tp_lk_thong_bao_phong_ban_nhan` | relation | tp_digital_office | tp.announcement.target_department_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 40 | `tp_announcement_target_user_rel` | `tp_lk_thong_bao_nguoi_dung_nhan` | relation | tp_digital_office | tp.announcement.target_user_ids | 0 | 40 | 0 | 16 | 25 | 40 | — | — |
| 41 | `tp_announcement_version` | `tp_phien_ban_thong_bao` | model | tp_digital_office | tp.announcement.version | 1 | 64 | 1 | 64 | 25 | 64 | — | — |
| 42 | `tp_announcement_version_att_rel` | `tp_lk_phien_ban_thong_bao_tep` | relation | tp_digital_office | tp.announcement.version.attachment_ids | 0 | 40 | 0 | 16 | 0 | 16 | — | — |
| 43 | `tp_meeting_action_item` | `tp_dau_viec_bien_ban_hop` | model | tp_digital_office | tp.meeting.action.item | 0 | 40 | 0 | 40 | 0 | 40 | — | — |
| 44 | `tp_meeting_minute` | `tp_bien_ban_hop` | model | tp_digital_office | tp.meeting.minute | 0 | 96 | 0 | 96 | 0 | 192 | — | — |
| 45 | `tp_meeting_minute_attachment_rel` | `tp_lk_bien_ban_hop_tep` | relation | tp_digital_office | tp.meeting.minute.attachment_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 46 | `tp_meeting_minute_attendee_rel` | `tp_lk_bien_ban_hop_nguoi_tham_du` | relation | tp_digital_office | tp.meeting.minute.attendee_user_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 47 | `tp_financial_summary_entry` | `tp_chi_tieu_tai_chinh_quan_tri` | model | tp_enterprise_governance | tp.financial.summary.entry | 0 | 64 | 0 | 64 | 0 | 64 | — | — |
| 48 | `tp_nas_folder_job` | `tp_tac_vu_thu_muc_nas` | model | tp_enterprise_governance | tp.nas.folder.job | 0 | 56 | 0 | 56 | 0 | 56 | — | — |
| 49 | `tp_project_baseline` | `tp_ban_chup_ke_hoach_du_an` | model | tp_enterprise_governance | tp.project.baseline | 0 | 32 | 0 | 32 | 0 | 32 | — | — |
| 50 | `tp_project_dossier` | `tp_ho_so_giao_nop_du_an` | model | tp_enterprise_governance | tp.project.dossier | 0 | 72 | 0 | 72 | 0 | 144 | — | — |
| 51 | `tp_project_dossier_version` | `tp_phien_ban_ho_so_giao_nop_du_an` | model | tp_enterprise_governance | tp.project.dossier.version | 0 | 40 | 0 | 40 | 0 | 40 | — | — |
| 52 | `tp_project_milestone_log` | `tp_nhat_ky_moc_tien_do_du_an` | model | tp_enterprise_governance | tp.project.milestone.log | 0 | 32 | 0 | 32 | 0 | 32 | — | — |
| 53 | `tp_task_cpm_dep_rel` | `tp_lk_cong_viec_phu_thuoc` | relation | tp_enterprise_governance | project.task.tp_predecessor_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 54 | `tp_ai_audit_log` | `tp_nhat_ky_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.audit.log | 41 | 112 | 25 | 80 | 12 | 112 | — | — |
| 55 | `tp_ai_conversation` | `tp_hoi_thoai_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.conversation | 2 | 112 | 1 | 80 | 11 | 80 | — | — |
| 56 | `tp_ai_knowledge_chunk` | `tp_muc_kien_thuc_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.knowledge.chunk | 22 | 216 | 22 | 184 | 22 | 192 | — | — |
| 57 | `tp_ai_knowledge_doc` | `tp_tai_lieu_kien_thuc_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.knowledge.doc | 1 | 160 | 1 | 160 | 1 | 160 | — | — |
| 58 | `tp_ai_message` | `tp_tin_nhan_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.message | 8 | 192 | 4 | 112 | 16 | 176 | — | — |
| 59 | `tp_ai_usage_counter` | `tp_dem_su_dung_tro_ly_ai` | model | tp_enterprise_ops | tp.ai.usage.counter | 12 | 88 | 5 | 88 | 2 | 120 | — | — |
| 60 | `tp_applicant_evaluation` | `tp_danh_gia_ung_vien` | model | tp_enterprise_ops | tp.applicant.evaluation | 0 | 40 | 0 | 40 | 0 | 40 | — | — |
| 61 | `tp_field_checkin` | `tp_cham_cong_hien_truong` | model | tp_enterprise_ops | tp.field.checkin | 0 | 32 | 0 | 32 | 0 | 32 | — | — |
| 62 | `tp_payroll_input_line` | `tp_dong_dau_vao_luong` | model | tp_enterprise_ops | tp.payroll.input.line | 39 | 128 | 39 | 80 | 60 | 112 | — | — |
| 63 | `tp_payroll_input_sheet` | `tp_bang_dau_vao_luong` | model | tp_enterprise_ops | tp.payroll.input.sheet | 1 | 80 | 1 | 80 | 1 | 80 | — | — |
| 64 | `tp_payroll_policy` | `tp_quy_che_luong` | model | tp_enterprise_ops | tp.payroll.policy | 1 | 48 | 1 | 48 | 1 | 48 | — | — |
| 65 | `tp_recruitment_requisition` | `tp_de_xuat_tuyen_dung` | model | tp_enterprise_ops | tp.recruitment.requisition | 0 | 48 | 0 | 48 | 0 | 48 | — | — |
| 66 | `tp_eq_quick_assign_rel` | `tp_lk_tam_thao_tac_nhanh_gan_thiet_bi` | relation | tp_equipment | tp.equipment.quick.action.assign_equipment_ids | 0 | 40 | 0 | 16 | 0 | 16 | 0 | 16 |
| 67 | `tp_eq_quick_return_rel` | `tp_lk_tam_thao_tac_nhanh_tra_thiet_bi` | relation | tp_equipment | tp.equipment.quick.action.return_equipment_ids | 0 | 40 | 0 | 16 | 0 | 16 | 0 | 16 |
| 68 | `tp_equipment_import_alias` | `tp_ten_nguon_thiet_bi_da_xac_nhan` | model | tp_equipment | tp.equipment.import.alias | 0 | 24 | 0 | 24 | 0 | 24 | 0 | 24 |
| 69 | `tp_equipment_import_batch` | `tp_dot_doi_chieu_nguon_thiet_bi` | model | tp_equipment | tp.equipment.import.batch | 2 | 64 | 2 | 64 | 0 | 32 | 2 | 64 |
| 70 | `tp_equipment_import_column` | `tp_anh_xa_cot_nguon_thiet_bi` | model | tp_equipment | tp.equipment.import.column | 27 | 32 | 27 | 32 | 0 | 16 | 27 | 32 |
| 71 | `tp_equipment_import_line` | `tp_dong_doi_chieu_nguon_thiet_bi` | model | tp_equipment | tp.equipment.import.line | 120 | 336 | 120 | 336 | 0 | 16 | 120 | 504 |
| 72 | `tp_equipment_inventory` | `tp_kiem_ke_thiet_bi` | model | tp_equipment | tp.equipment.inventory | 0 | 32 | 0 | 32 | 0 | 32 | 0 | 32 |
| 73 | `tp_equipment_inventory_adjust` | `tp_tam_dieu_chinh_kiem_ke_thiet_bi` | transient | tp_equipment | tp.equipment.inventory.adjust | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 74 | `tp_equipment_inventory_adjust_tp_equipment_inventory_line_rel` | `tp_lk_tam_dieu_chinh_kiem_ke_thiet_bi_dong` | relation | tp_equipment | tp.equipment.inventory.adjust.line_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 75 | `tp_equipment_inventory_line` | `tp_dong_kiem_ke_thiet_bi` | model | tp_equipment | tp.equipment.inventory.line | 0 | 48 | 0 | 48 | 0 | 48 | 0 | 48 |
| 76 | `tp_equipment_inventory_tp_equipment_location_rel` | `tp_lk_kiem_ke_thiet_bi_vi_tri` | relation | tp_equipment | tp.equipment.inventory.location_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 77 | `tp_equipment_location` | `tp_vi_tri_thiet_bi` | model | tp_equipment | tp.equipment.location | 8 | 40 | 8 | 40 | 0 | 24 | 8 | 40 |
| 78 | `tp_equipment_meter` | `tp_chi_so_thiet_bi` | model | tp_equipment | tp.equipment.meter | 0 | 24 | 0 | 24 | 0 | 24 | 0 | 24 |
| 79 | `tp_equipment_move` | `tp_phieu_ban_giao_thiet_bi` | model | tp_equipment | tp.equipment.move | 57 | 176 | 57 | 176 | 0 | 128 | 55 | 184 |
| 80 | `tp_equipment_move_line` | `tp_dong_phieu_ban_giao_thiet_bi` | model | tp_equipment | tp.equipment.move.line | 57 | 88 | 57 | 88 | 0 | 88 | 55 | 128 |
| 81 | `tp_equipment_move_reverse` | `tp_tam_dao_phieu_thiet_bi` | transient | tp_equipment | tp.equipment.move.reverse | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 82 | `tp_equipment_proposal` | `tp_de_xuat_thiet_bi` | model | tp_equipment | tp.equipment.proposal | 1 | 96 | 1 | 96 | 0 | 96 | 1 | 96 |
| 83 | `tp_equipment_proposal_approval` | `tp_tam_duyet_de_xuat_thiet_bi` | transient | tp_equipment | tp.equipment.proposal.approval | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 84 | `tp_equipment_proposal_approval_rel` | `tp_lk_de_xuat_thiet_bi_tep_duyet` | relation | tp_equipment | tp.equipment.proposal.approval_attachment_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 85 | `tp_equipment_proposal_approval_tp_equipment_proposal_line_rel` | `tp_lk_tam_duyet_de_xuat_thiet_bi_dong` | relation | tp_equipment | tp.equipment.proposal.approval.line_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 86 | `tp_equipment_proposal_line` | `tp_dong_de_xuat_thiet_bi` | model | tp_equipment | tp.equipment.proposal.line | 5 | 72 | 5 | 72 | 0 | 72 | 5 | 72 |
| 87 | `tp_equipment_proposal_review` | `tp_nhat_ky_ra_soat_de_xuat_thiet_bi` | model | tp_equipment | tp.equipment.proposal.review | 0 | 24 | 0 | 24 | 0 | 24 | 0 | 24 |
| 88 | `tp_equipment_quick_action` | `tp_tam_thao_tac_nhanh_thiet_bi` | transient | tp_equipment | tp.equipment.quick.action | 0 | 32 | 0 | 16 | 0 | 16 | 0 | 16 |
| 89 | `tp_equipment_reason_wizard` | `tp_tam_ly_do_thiet_bi` | transient | tp_equipment | tp.equipment.reason.wizard | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 90 | `tp_equipment_receipt` | `tp_phieu_nhap_thiet_bi` | model | tp_equipment | tp.equipment.receipt | 0 | 40 | 0 | 40 | 0 | 40 | 0 | 40 |
| 91 | `tp_equipment_receipt_line` | `tp_dong_phieu_nhap_thiet_bi` | model | tp_equipment | tp.equipment.receipt.line | 0 | 32 | 0 | 32 | 0 | 32 | 0 | 32 |
| 92 | `tp_equipment_software` | `tp_phan_mem_thiet_bi` | model | tp_equipment | tp.equipment.software | 58 | 80 | 58 | 80 | 0 | 24 | 58 | 80 |
| 93 | `tp_hr_att_correction_all_reviewer_rel` | `tp_lk_dieu_chinh_cham_cong_tat_ca_nguoi_duyet` | relation | tp_hr_attendance | tp.hr.attendance.correction.all_reviewer_user_ids | 124 | 40 | 77 | 40 | 0 | 48 | — | — |
| 94 | `tp_hr_att_correction_reviewer_rel` | `tp_lk_dieu_chinh_cham_cong_nguoi_duyet` | relation | tp_hr_attendance | tp.hr.attendance.correction.reviewer_user_ids | 123 | 40 | 77 | 40 | 46 | 72 | 0 | 16 |
| 95 | `tp_hr_attendance_correction` | `tp_dieu_chinh_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.correction | 32 | 264 | 16 | 232 | 21 | 248 | 0 | 64 |
| 96 | `tp_hr_attendance_day` | `tp_cham_cong_ngay` | model | tp_hr_attendance | tp.hr.attendance.day | 1,715 | 1,240 | 1,326 | 560 | 538 | 296 | 365 | 320 |
| 97 | `tp_hr_attendance_enti_config_wizard` | `tp_tam_ket_noi_may_cham_cong` | transient | tp_hr_attendance | tp.hr.attendance.enti.config.wizard | 2 | 32 | 2 | 32 | 0 | 16 | 0 | 16 |
| 98 | `tp_hr_attendance_enti_day` | `tp_du_lieu_may_cham_cong_ngay` | model | tp_hr_attendance | tp.hr.attendance.enti.day | 1,716 | 1,608 | 1,326 | 1,112 | 558 | 432 | 0 | 80 |
| 99 | `tp_hr_attendance_enti_employee_image` | `tp_anh_nhan_vien_may_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.enti.employee.image | 39 | 480 | 39 | 312 | 0 | 296 | — | — |
| 100 | `tp_hr_attendance_event` | `tp_su_kien_cham_cong_tho` | model | tp_hr_attendance | tp.hr.attendance.event | 0 | 80 | 0 | 80 | 0 | 176 | 0 | 80 |
| 101 | `tp_hr_attendance_review_wizard` | `tp_tam_duyet_dieu_chinh_cham_cong` | transient | tp_hr_attendance | tp.hr.attendance.review.wizard | 2 | 32 | 2 | 32 | 12 | 32 | 0 | 16 |
| 102 | `tp_hr_attendance_rule` | `tp_quy_tac_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.rule | 1 | 32 | 0 | 16 | 0 | 32 | 0 | 16 |
| 103 | `tp_hr_attendance_session` | `tp_phien_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.session | 850 | 608 | 684 | 400 | 369 | 248 | 299 | 304 |
| 104 | `tp_hr_attendance_source` | `tp_nguon_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.source | 1 | 168 | 1 | 64 | 1 | 96 | 0 | 32 |
| 105 | `tp_hr_attendance_source_code` | `tp_ma_nhan_vien_nguon_cham_cong` | model | tp_hr_attendance | tp.hr.attendance.source.code | 39 | 80 | 39 | 80 | 26 | 112 | 0 | 40 |
| 106 | `tp_hr_attendance_withdraw_wizard` | `tp_tam_thu_hoi_dieu_chinh_cham_cong` | transient | tp_hr_attendance | tp.hr.attendance.withdraw.wizard | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 107 | `tp_bank` | `tp_ngan_hang` | model | tp_hr_bank | tp.bank | 76 | 96 | 76 | 96 | 76 | 96 | — | — |
| 108 | `tp_hr_account_wizard` | `tp_tam_tai_khoan_nhan_vien` | transient | tp_hr_workspace | tp.hr.account.wizard | 107 | 32 | 104 | 32 | 81 | 64 | 65 | 32 |
| 109 | `tp_hr_audit_cleanup` | `tp_tam_xoa_nhat_ky_nhan_su` | transient | tp_hr_workspace | tp.hr.audit.cleanup | 5 | 24 | 5 | 24 | 3 | 24 | — | — |
| 110 | `tp_hr_audit_cleanup_tp_hr_employee_audit_rel` | `tp_lk_tam_xoa_nhat_ky_nhan_su_nhat_ky` | relation | tp_hr_workspace | tp.hr.audit.cleanup.audit_ids | 172 | 40 | 172 | 40 | 3 | 40 | — | — |
| 111 | `tp_hr_contract_document` | `tp_hop_dong_nhan_su` | model | tp_hr_workspace | tp.hr.contract.document | 1 | 32 | 1 | 32 | 4 | 64 | 1 | 32 |
| 112 | `tp_hr_identity_wizard` | `tp_tam_doi_chieu_danh_tinh_nhan_vien` | transient | tp_hr_workspace | tp.hr.identity.wizard | 24 | 64 | 24 | 64 | 10 | 64 | 32 | 72 |
| 113 | `tp_hr_role_wizard` | `tp_tam_vai_tro_nhan_vien` | transient | tp_hr_workspace | tp.hr.role.wizard | 19 | 72 | 14 | 64 | 7 | 104 | 9 | 64 |
| 114 | `tp_acceptance` | `tp_nghiem_thu` | model | tp_kd_workspace | tp.acceptance | 0 | 32 | 0 | 32 | 0 | 80 | 0 | 120 |
| 115 | `tp_acceptance_amount` | `tp_gia_tri_nghiem_thu` | model | tp_kd_workspace | tp.acceptance.amount | 0 | 24 | 0 | 24 | 0 | 48 | 0 | 48 |
| 116 | `tp_acceptance_event` | `tp_lich_su_nghiem_thu` | model | tp_kd_workspace | tp.acceptance.event | 0 | 16 | 0 | 16 | 0 | 72 | 0 | 96 |
| 117 | `tp_acceptance_event_amount` | `tp_gia_tri_lich_su_nghiem_thu` | model | tp_kd_workspace | tp.acceptance.event.amount | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 32 |
| 118 | `tp_allocation` | `tp_giao_khoan` | model | tp_kd_workspace | tp.allocation | 0 | 32 | 0 | 32 | 0 | 80 | 0 | 112 |
| 119 | `tp_allocation_amount` | `tp_gia_tri_giao_khoan` | model | tp_kd_workspace | tp.allocation.amount | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 48 |
| 120 | `tp_allocation_event` | `tp_lich_su_giao_khoan` | model | tp_kd_workspace | tp.allocation.event | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 88 |
| 121 | `tp_allocation_event_amount` | `tp_gia_tri_lich_su_giao_khoan` | model | tp_kd_workspace | tp.allocation.event.amount | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 32 |
| 122 | `tp_bid_package` | `tp_goi_thau` | model | tp_kd_workspace | tp.bid.package | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 24 |
| 123 | `tp_bid_package_amount` | `tp_gia_tri_goi_thau` | model | tp_kd_workspace | tp.bid.package.amount | 0 | 24 | 0 | 24 | 0 | 48 | 0 | 24 |
| 124 | `tp_credential` | `tp_ho_so_nang_luc` | model | tp_kd_workspace | tp.credential | 0 | 40 | 0 | 40 | 0 | 96 | 0 | 104 |
| 125 | `tp_credential_event` | `tp_lich_su_ho_so_nang_luc` | model | tp_kd_workspace | tp.credential.event | 0 | 16 | 0 | 16 | 0 | 80 | 0 | 88 |
| 126 | `tp_crm_credential_rel` | `tp_lk_co_hoi_ho_so_nang_luc` | relation | tp_kd_workspace | crm.lead.kd_credential_link_ids | 0 | 16 | 0 | 16 | 0 | 56 | 0 | 40 |
| 127 | `tp_kd_dataset` | `tp_bo_du_lieu_mau_kinh_doanh` | model | tp_kd_workspace | tp.kd.dataset | 2 | 48 | 2 | 48 | 2 | 48 | 2 | 48 |
| 128 | `tp_kd_dataset_entry` | `tp_ban_ghi_du_lieu_mau_kinh_doanh` | model | tp_kd_workspace | tp.kd.dataset.entry | 1,815 | 760 | 1,815 | 760 | 1,815 | 760 | 1,815 | 1,248 |
| 129 | `tp_kd_document` | `tp_ho_so_kinh_doanh` | model | tp_kd_workspace | tp.kd.document | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 16 |
| 130 | `tp_kd_grant` | `tp_quyen_kinh_doanh` | model | tp_kd_workspace | tp.kd.grant | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 120 |
| 131 | `tp_kd_head_command` | `tp_tam_dieu_hanh_phong_kinh_doanh` | transient | tp_kd_workspace | tp.kd.head.command | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 32 |
| 132 | `tp_kd_head_event` | `tp_lich_su_dieu_hanh_phong_kinh_doanh` | model | tp_kd_workspace | tp.kd.head.event | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 16 |
| 133 | `tp_kd_opportunity_money` | `tp_tam_gia_tri_co_hoi_kinh_doanh` | transient | tp_kd_workspace | tp.kd.opportunity.money | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 16 |
| 134 | `tp_kd_overview` | `tp_tam_tong_quan_kinh_doanh` | transient | tp_kd_workspace | tp.kd.overview | 2 | 32 | 2 | 32 | 2 | 64 | 2 | 32 |
| 135 | `tp_kd_report_center` | `tp_tam_bao_cao_kinh_doanh` | transient | tp_kd_workspace | tp.kd.report.center | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 136 | `tp_kd_transition` | `tp_tam_chuyen_trang_thai_kinh_doanh` | transient | tp_kd_workspace | tp.kd.transition | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 40 |
| 137 | `tp_obligation` | `tp_nghia_vu_ho_so` | model | tp_kd_workspace | tp.obligation | 0 | 32 | 0 | 32 | 0 | 64 | 0 | 96 |
| 138 | `tp_obligation_event` | `tp_lich_su_nghia_vu_ho_so` | model | tp_kd_workspace | tp.obligation.event | 0 | 16 | 0 | 16 | 0 | 64 | 0 | 80 |
| 139 | `tp_payment_request` | `tp_de_nghi_thanh_toan` | model | tp_kd_workspace | tp.payment.request | 0 | 32 | 0 | 32 | 0 | 80 | 0 | 136 |
| 140 | `tp_payment_request_amount` | `tp_gia_tri_de_nghi_thanh_toan` | model | tp_kd_workspace | tp.payment.request.amount | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 56 |
| 141 | `tp_payment_request_event` | `tp_lich_su_de_nghi_thanh_toan` | model | tp_kd_workspace | tp.payment.request.event | 0 | 16 | 0 | 16 | 0 | 88 | 0 | 112 |
| 142 | `tp_payment_request_event_amount` | `tp_gia_tri_lich_su_de_nghi_thanh_toan` | model | tp_kd_workspace | tp.payment.request.event.amount | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 40 |
| 143 | `tp_periodic_plan` | `tp_ke_hoach_dinh_ky` | model | tp_kd_workspace | tp.periodic.plan | 0 | 40 | 0 | 40 | 0 | 96 | 0 | 136 |
| 144 | `tp_periodic_plan_amount` | `tp_gia_tri_ke_hoach_dinh_ky` | model | tp_kd_workspace | tp.periodic.plan.amount | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 56 |
| 145 | `tp_periodic_plan_event` | `tp_lich_su_ke_hoach_dinh_ky` | model | tp_kd_workspace | tp.periodic.plan.event | 0 | 16 | 0 | 16 | 0 | 72 | 0 | 88 |
| 146 | `tp_periodic_plan_event_amount` | `tp_gia_tri_lich_su_ke_hoach_dinh_ky` | model | tp_kd_workspace | tp.periodic.plan.event.amount | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 40 |
| 147 | `tp_production` | `tp_san_luong` | model | tp_kd_workspace | tp.production | 0 | 32 | 0 | 32 | 0 | 80 | 0 | 128 |
| 148 | `tp_production_amount` | `tp_gia_tri_san_luong` | model | tp_kd_workspace | tp.production.amount | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 48 |
| 149 | `tp_production_event` | `tp_lich_su_san_luong` | model | tp_kd_workspace | tp.production.event | 0 | 16 | 0 | 16 | 0 | 64 | 0 | 104 |
| 150 | `tp_production_event_amount` | `tp_gia_tri_lich_su_san_luong` | model | tp_kd_workspace | tp.production.event.amount | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 32 |
| 151 | `tp_project_command` | `tp_tam_cap_nhat_du_an` | transient | tp_kd_workspace | tp.project.command | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 152 | `tp_project_participation` | `tp_ben_tham_gia_du_an` | model | tp_kd_workspace | tp.project.participation | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 24 |
| 153 | `tp_project_perspective` | `tp_tam_tong_quan_du_an` | transient | tp_kd_workspace | tp.project.perspective | 0 | 8 | 0 | 8 | 0 | 8 | 0 | 8 |
| 154 | `tp_project_update` | `tp_nhat_ky_du_an` | model | tp_kd_workspace | tp.project.update | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 24 |
| 155 | `tp_task_command` | `tp_tam_cap_nhat_cong_viec` | transient | tp_kd_workspace | tp.task.command | 0 | 16 | 0 | 16 | 0 | 48 | 0 | 16 |
| 156 | `tp_task_update` | `tp_lich_su_cong_viec` | model | tp_kd_workspace | tp.task.update | 0 | 24 | 0 | 24 | 0 | 64 | 0 | 24 |
| 157 | `tp_hr_employee_audit` | `tp_nhat_ky_ho_so_nhan_vien` | model | tp_organization | tp.hr.employee.audit | 503 | 384 | 190 | 272 | 880 | 840 | 3 | 128 |
| 158 | `tp_hr_import_batch` | `tp_dot_nhap_nhan_su` | model | tp_organization | tp.hr.import.batch | 2 | 120 | 2 | 120 | 2 | 160 | 2 | 152 |
| 159 | `tp_hr_import_line` | `tp_dong_nhap_nhan_su` | model | tp_organization | tp.hr.import.line | 78 | 72 | 78 | 72 | 78 | 80 | 78 | 128 |
| 160 | `tp_partner_document` | `tp_tai_lieu_nang_luc_doi_tac` | model | tp_partner | tp.partner.document | 0 | 32 | 0 | 32 | 3 | 96 | — | — |
| 161 | `tp_partner_evaluation` | `tp_danh_gia_nha_thau_phu` | model | tp_partner | tp.partner.evaluation | 0 | 32 | 0 | 32 | 4 | 96 | — | — |
| 162 | `tp_partner_import_batch` | `tp_dot_nhap_doi_tac` | model | tp_partner | tp.partner.import.batch | 2 | 96 | 2 | 96 | 2 | 96 | — | — |
| 163 | `tp_partner_import_line` | `tp_dong_nhap_doi_tac` | model | tp_partner | tp.partner.import.line | 476 | 256 | 476 | 256 | 476 | 368 | — | — |
| 164 | `tp_partner_import_wizard` | `tp_tam_nhap_doi_tac` | transient | tp_partner | tp.partner.import.wizard | — | — | — | — | — | — | — | — |
| 165 | `tp_partner_region_state_rel` | `tp_lk_doi_tac_tinh_thanh` | relation | tp_partner | res.partner.tp_region_state_ids | 0 | 16 | 0 | 16 | 1 | 40 | — | — |
| 166 | `tp_partner_role` | `tp_vai_tro_doi_tac` | model | tp_partner | tp.partner.role | 6 | 48 | 6 | 48 | 6 | 48 | — | — |
| 167 | `tp_partner_role_rel` | `tp_lk_doi_tac_vai_tro` | relation | tp_partner | res.partner.tp_partner_role_ids | 223 | 40 | 223 | 40 | 9 | 72 | — | — |
| 168 | `tp_partner_specialty` | `tp_linh_vuc_doi_tac` | model | tp_partner | tp.partner.specialty | 9 | 32 | 9 | 32 | 9 | 32 | — | — |
| 169 | `tp_partner_specialty_rel` | `tp_lk_doi_tac_linh_vuc` | relation | tp_partner | res.partner.tp_specialty_ids | 228 | 72 | 228 | 72 | 7 | 72 | — | — |
| 170 | `tp_calendar_event_invited_employee_rel` | `tp_lk_lich_nhan_vien_duoc_moi` | relation | tp_personal_tools | calendar.event.tp_invited_employee_ids | 3 | 40 | 0 | 16 | 23 | 56 | — | — |
| 171 | `tp_meeting_room` | `tp_phong_hop` | model | tp_personal_tools | tp.meeting.room | 1 | 80 | 0 | 80 | 9 | 112 | — | — |
| 172 | `tp_personal_operation_log` | `tp_nhat_ky_chong_lap_cong_cu_ca_nhan` | model | tp_personal_tools | tp.personal.operation.log | 6 | 96 | 7 | 96 | 83 | 160 | — | — |
| 173 | `tp_kd_department_role` | `tp_trach_nhiem_phong_kinh_doanh` | model | tp_project | tp.kd.department.role | 3 | 112 | 3 | 112 | 1 | 144 | 2 | 112 |
| 174 | `tp_kd_department_role_event` | `tp_lich_su_trach_nhiem_phong_kinh_doanh` | model | tp_project | tp.kd.department.role.event | 11 | 80 | 11 | 80 | 1 | 80 | 5 | 48 |
| 175 | `tp_project_assignment` | `tp_phan_cong_du_an` | model | tp_project | tp.project.assignment | 0 | 48 | 0 | 48 | 1 | 128 | 0 | 104 |
| 176 | `tp_project_grant` | `tp_quyen_du_an` | model | tp_project | tp.project.grant | 0 | 56 | 0 | 56 | 0 | 128 | 0 | 120 |
| 177 | `tp_report_assignment` | `tp_phan_quyen_bao_cao` | model | tp_reporting | tp.report.assignment | 0 | 16 | 0 | 16 | 23 | 64 | 0 | 16 |
| 178 | `tp_report_carry_work` | `tp_tam_chuyen_viec_ton_bao_cao` | transient | tp_reporting | tp.report.carry.work | 0 | 16 | 0 | 16 | 0 | 32 | 0 | 16 |
| 179 | `tp_report_copy_plan` | `tp_tam_sao_chep_co_cau_bao_cao` | transient | tp_reporting | tp.report.copy.plan | 0 | 8 | 0 | 8 | 0 | 24 | 0 | 8 |
| 180 | `tp_report_directive` | `tp_chi_dao_bao_cao` | model | tp_reporting | tp.report.directive | 0 | 48 | 0 | 48 | 0 | 96 | 0 | 48 |
| 181 | `tp_report_directive_attachment_rel` | `tp_lk_chi_dao_bao_cao_minh_chung` | relation | tp_reporting | tp.report.directive.evidence_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 182 | `tp_report_document` | `tp_ho_so_bao_cao` | model | tp_reporting | tp.report.document | 0 | 96 | 0 | 96 | 14 | 224 | 0 | 96 |
| 183 | `tp_report_document_dependency_rel` | `tp_lk_ho_so_bao_cao_phu_thuoc` | relation | tp_reporting | tp.report.document.dependency_ids | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 16 |
| 184 | `tp_report_event` | `tp_lich_su_bao_cao` | model | tp_reporting | tp.report.event | 0 | 56 | 0 | 56 | 36 | 144 | 0 | 56 |
| 185 | `tp_report_line` | `tp_dong_ket_qua_bao_cao` | model | tp_reporting | tp.report.line | 0 | 56 | 0 | 56 | 147 | 272 | 0 | 56 |
| 186 | `tp_report_line_attachment_rel` | `tp_lk_dong_ket_qua_bao_cao_minh_chung` | relation | tp_reporting | tp.report.line.evidence_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 187 | `tp_report_line_collaborator_rel` | `tp_lk_dong_ket_qua_bao_cao_nguoi_phoi_hop` | relation | tp_reporting | tp.report.line.collaborator_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 188 | `tp_report_line_tp_report_reason_rel` | `tp_lk_tam_ly_do_tra_lai_bao_cao_dong` | relation | tp_reporting | tp.report.reason.line_ids | 0 | 16 | 0 | 16 | 2 | 40 | 0 | 16 |
| 189 | `tp_report_metric` | `tp_chi_tieu_tai_chinh_bao_cao` | model | tp_reporting | tp.report.metric | 0 | 24 | 0 | 24 | 1 | 48 | 0 | 24 |
| 190 | `tp_report_obligation` | `tp_nghia_vu_nop_bao_cao` | model | tp_reporting | tp.report.obligation | 0 | 48 | 0 | 48 | 4 | 96 | 0 | 48 |
| 191 | `tp_report_plan` | `tp_ke_hoach_bao_cao` | model | tp_reporting | tp.report.plan | 0 | 80 | 0 | 80 | 9 | 192 | 0 | 80 |
| 192 | `tp_report_plan_collaborator_rel` | `tp_lk_ke_hoach_bao_cao_nguoi_phoi_hop` | relation | tp_reporting | tp.report.plan.collaborator_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 193 | `tp_report_priority` | `tp_muc_uu_tien_bao_cao` | model | tp_reporting | tp.report.priority | 4 | 48 | 4 | 48 | 4 | 48 | 4 | 48 |
| 194 | `tp_report_rating` | `tp_muc_danh_gia_bao_cao` | model | tp_reporting | tp.report.rating | 5 | 48 | 5 | 48 | 5 | 48 | 5 | 48 |
| 195 | `tp_report_reason` | `tp_tam_ly_do_tra_lai_bao_cao` | transient | tp_reporting | tp.report.reason | 0 | 16 | 0 | 16 | 2 | 32 | 0 | 16 |
| 196 | `tp_report_review` | `tp_nhan_xet_bao_cao` | model | tp_reporting | tp.report.review | 0 | 40 | 0 | 40 | 21 | 80 | 0 | 40 |
| 197 | `tp_report_schedule` | `tp_lich_bao_cao` | model | tp_reporting | tp.report.schedule | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 198 | `tp_report_section` | `tp_phan_mau_bao_cao` | model | tp_reporting | tp.report.section | 5 | 32 | 5 | 32 | 5 | 32 | 5 | 32 |
| 199 | `tp_report_section_content` | `tp_noi_dung_phan_mau_bao_cao` | model | tp_reporting | tp.report.section.content | 0 | 24 | 0 | 24 | 0 | 48 | 0 | 24 |
| 200 | `tp_report_snapshot` | `tp_phien_ban_bao_cao` | model | tp_reporting | tp.report.snapshot | 0 | 48 | 0 | 48 | 11 | 152 | 0 | 48 |
| 201 | `tp_report_snapshot_dependency_rel` | `tp_lk_phien_ban_bao_cao_phu_thuoc` | relation | tp_reporting | tp.report.snapshot.dependency_ids | 0 | 16 | 0 | 16 | 0 | 16 | 0 | 16 |
| 202 | `tp_report_template` | `tp_mau_bao_cao` | model | tp_reporting | tp.report.template | 5 | 64 | 5 | 64 | 5 | 64 | 5 | 64 |
| 203 | `tp_report_value` | `tp_gia_tri_tai_chinh_bao_cao` | model | tp_reporting | tp.report.value | 0 | 48 | 0 | 48 | 3 | 96 | 0 | 48 |
| 204 | `tp_report_value_attachment_rel` | `tp_lk_gia_tri_tai_chinh_bao_cao_minh_chung` | relation | tp_reporting | tp.report.value.evidence_ids | 0 | 16 | 0 | 16 | 3 | 40 | 0 | 16 |
| 205 | `tp_report_value_snapshot_rel` | `tp_lk_gia_tri_tai_chinh_bao_cao_phien_ban` | relation | tp_reporting | tp.report.value.snapshot_ids | 0 | 16 | 0 | 16 | 0 | 40 | 0 | 16 |
| 206 | `tp_req_delegation_dept_rel` | `tp_lk_uy_quyen_phe_duyet_phong_ban` | relation | tp_request | tp.request.delegation.department_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 207 | `tp_req_delegation_type_rel` | `tp_lk_uy_quyen_phe_duyet_loai_yeu_cau` | relation | tp_request | tp.request.delegation.type_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 208 | `tp_req_inst_step_user_rel` | `tp_lk_buoc_duyet_yeu_cau_nguoi_duyet` | relation | tp_request | tp.request.step.eligible_user_ids | 54 | 40 | 27 | 40 | 12 | 72 | — | — |
| 209 | `tp_req_step_user_rel` | `tp_lk_buoc_duyet_loai_yeu_cau_nguoi_duyet` | relation | tp_request | tp.request.type.step.approver_user_ids | 0 | 16 | 0 | 16 | 0 | 40 | — | — |
| 210 | `tp_req_type_def_follower_rel` | `tp_lk_loai_yeu_cau_nguoi_theo_doi` | relation | tp_request | tp.request.type.default_follower_user_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 211 | `tp_req_type_dept_rel` | `tp_lk_loai_yeu_cau_phong_ban` | relation | tp_request | tp.request.type.allowed_department_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 212 | `tp_req_type_exec_user_rel` | `tp_lk_loai_yeu_cau_nguoi_thuc_hien` | relation | tp_request | tp.request.type.executor_user_ids | 0 | 16 | 0 | 16 | 0 | 40 | — | — |
| 213 | `tp_req_type_follower_rule_user_rel` | `tp_lk_quy_tac_theo_doi_loai_yeu_cau_nguoi_dung` | relation | tp_request | tp.request.type.follower.rule.user_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 214 | `tp_req_type_user_rel` | `tp_lk_loai_yeu_cau_nguoi_dung` | relation | tp_request | tp.request.type.allowed_user_ids | 0 | 16 | 0 | 16 | 0 | 16 | — | — |
| 215 | `tp_request` | `tp_yeu_cau` | model | tp_request | tp.request | 42 | 648 | 19 | 632 | 14 | 616 | — | — |
| 216 | `tp_request_all_approver_rel` | `tp_lk_yeu_cau_tat_ca_nguoi_duyet` | relation | tp_request | tp.request.all_approver_ids | 152 | 40 | 90 | 40 | 50 | 72 | — | — |
| 217 | `tp_request_attachment_rel` | `tp_lk_yeu_cau_tep` | relation | tp_request | tp.request.attachment_ids | 1 | 40 | 0 | 16 | 0 | 40 | — | — |
| 218 | `tp_request_bookmark` | `tp_danh_dau_yeu_cau` | model | tp_request | tp.request.bookmark | 0 | 72 | 0 | 32 | 0 | 32 | — | — |
| 219 | `tp_request_cur_approver_rel` | `tp_lk_yeu_cau_nguoi_duyet_hien_tai` | relation | tp_request | tp.request.current_approver_ids | 0 | 40 | 1 | 40 | 4 | 72 | — | — |
| 220 | `tp_request_delegation` | `tp_uy_quyen_phe_duyet` | model | tp_request | tp.request.delegation | 0 | 64 | 0 | 64 | 0 | 64 | — | — |
| 221 | `tp_request_equip_move_rel` | `tp_lk_yeu_cau_phieu_ban_giao_thiet_bi` | relation | tp_request | tp.request.equipment_move_ids | 0 | 16 | 0 | 16 | 0 | 40 | — | — |
| 222 | `tp_request_executor_rel` | `tp_lk_yeu_cau_nguoi_thuc_hien` | relation | tp_request | tp.request.executor_user_ids | 11 | 40 | 11 | 40 | 21 | 72 | — | — |
| 223 | `tp_request_follower_rel` | `tp_lk_yeu_cau_nguoi_theo_doi` | relation | tp_request | tp.request.follower_user_ids | 1 | 40 | 1 | 40 | 0 | 16 | — | — |
| 224 | `tp_request_history` | `tp_lich_su_yeu_cau` | model | tp_request | tp.request.history | 85 | 160 | 37 | 112 | 33 | 152 | — | — |
| 225 | `tp_request_history_change` | `tp_chi_tiet_lich_su_yeu_cau` | model | tp_request | tp.request.history.change | 0 | 40 | 0 | 40 | 0 | 80 | — | — |
| 226 | `tp_request_selected_admin_rel` | `tp_lk_yeu_cau_quan_tri_duoc_chon` | relation | tp_request | tp.request.selected_admin_ids | 1 | 40 | 1 | 40 | 2 | 40 | — | — |
| 227 | `tp_request_step` | `tp_buoc_duyet_yeu_cau` | model | tp_request | tp.request.step | 18 | 80 | 7 | 80 | 12 | 112 | — | — |
| 228 | `tp_request_step_decision` | `tp_quyet_dinh_buoc_duyet` | model | tp_request | tp.request.step.decision | 36 | 128 | 9 | 128 | 6 | 160 | — | — |
| 229 | `tp_request_step_field_value` | `tp_gia_tri_truong_buoc_duyet` | model | tp_request | tp.request.step.field.value | 0 | 72 | 0 | 72 | 0 | 72 | — | — |
| 230 | `tp_request_type` | `tp_loai_yeu_cau` | model | tp_request | tp.request.type | 24 | 224 | 24 | 176 | 24 | 168 | — | — |
| 231 | `tp_request_type_favorite` | `tp_loai_yeu_cau_ghim` | model | tp_request | tp.request.type.favorite | 0 | 32 | 0 | 32 | 0 | 32 | — | — |
| 232 | `tp_request_type_field` | `tp_truong_loai_yeu_cau` | model | tp_request | tp.request.type.field | 16 | 112 | 16 | 80 | 16 | 80 | — | — |
| 233 | `tp_request_type_follower_rule` | `tp_quy_tac_theo_doi_loai_yeu_cau` | model | tp_request | tp.request.type.follower.rule | 0 | 24 | 0 | 24 | 0 | 24 | — | — |
| 234 | `tp_request_type_history` | `tp_lich_su_loai_yeu_cau` | model | tp_request | tp.request.type.history | 0 | 32 | 0 | 32 | 0 | 32 | — | — |
| 235 | `tp_request_type_step` | `tp_buoc_duyet_loai_yeu_cau` | model | tp_request | tp.request.type.step | 35 | 48 | 35 | 48 | 35 | 48 | — | — |
| 236 | `tp_request_version` | `tp_phien_ban_yeu_cau` | model | tp_request | tp.request.version | 17 | 152 | 9 | 112 | 0 | 160 | — | — |
| 237 | `tp_user_active_session` | `tp_phien_dang_nhap_hieu_luc` | raw | tp_web_login |  | 9 | 56 | 3 | 24 | 44 | 24 | 1 | 24 |

## Bảng xóa (legacy, đã chứng minh không còn dùng)

| Bảng | Module | Điều kiện xóa (kiểm lại lúc chạy) | Production dòng | DEV-REVIEW dòng | Laptop-test dòng | Laptop-dev dòng |
|---|---|---|---:|---:|---:|---:|
| `tp_announcement_dept_rel` | tp_digital_office | 0 dòng, không model/field, không FK vào, không view; không CASCADE | 0 | 0 | 0 | — |
| `tp_announcement_user_rel` | tp_digital_office | 0 dòng, không model/field, không FK vào, không view; không CASCADE | 0 | 0 | 0 | — |

## Bảng quan hệ ngoài tiền tố `tp_` được ghim tên cũ (không đổi)

- `hr_department_tp_equipment_inventory_rel`
- `hr_department_tp_hr_attendance_rule_rel`
- `ir_attachment_tp_equipment_proposal_approval_rel`
- `maintenance_equipment_category_tp_equipment_inventory_rel`
- `res_users_tp_report_schedule_rel`
