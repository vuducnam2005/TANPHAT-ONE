"""Tests for read-only KH-KD Excel partner importer (dry-run, idempotency, guards, rollback)."""
import os
import tempfile

import openpyxl

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import PartnerCommon


def _build_synthetic_workbook(path, *, include_formula_error=False, internal_collision_name=None):
    """Build a synthetic 13-sheet workbook matching DA Temp.xlsm structure (no real PII)."""
    wb = openpyxl.Workbook()
    ws_data = wb.active
    ws_data.title = "DATA"
    ws_data["A6"] = "Mã dự án (*)"
    ws_data["D6"] = "2026-SYN-01"
    ws_data["A7"] = "Tên dự án / gói thầu (*)"
    ws_data["D7"] = "Dự án thử nghiệm đường bộ"
    ws_data["A8"] = "Chủ đầu tư (*)"
    ws_data["D8"] = "Ban Quản lý Dự án Thử Nghiệm"

    ws_cdt = wb.create_sheet("ChuDauTu")
    ws_cdt["C9"] = 1500000000

    ws_tp = wb.create_sheet("Thauphu")
    ws_tp["B11"] = "SYNCO"
    ws_tp["C11"] = 500000000

    ws_db = wb.create_sheet("DanhBa_ThauPhu")
    ws_db["A4"] = "ID"
    ws_db["B4"] = "Tên thầu phụ / đơn vị nội bộ"
    ws_db["C4"] = "Nhóm / lĩnh vực"
    ws_db["D4"] = "Liên hệ"
    ws_db["E4"] = "Dự án đã làm"
    ws_db["F4"] = "Ghi chú (hóa đơn, thuế...)"

    rows = [
        # Internal rows -> must be skipped
        ("NB-01", "Phòng Thiết kế (nội bộ)", "Nội bộ", None, "DA-01", "Đơn vị nội bộ"),
        ("NB-02", "Nhân sự nội bộ mẫu", "Nội bộ", "0900000001", None, "Nhân viên nội bộ"),
        # Company with single contact + leading zero + title
        ("TQ-001", "Công ty CP Khảo sát Mẫu A", "Khảo sát địa hình, Khảo sát địa chất",
         "Giám đốc Nguyễn Văn A: 0918.505.383", "DA-01, DA-02", "Có hóa đơn VAT"),
        # Company with multi-contacts separated by ';' + secondary phone '/'
        ("TQ-002", "Trung tâm Thí nghiệm Mẫu B (LAS-XD99)", "Thí nghiệm, Kiểm định cầu",
         "A Liêm PGĐ: 0903202404/0987694610; Chị Lan TP: 0945887996", "DA-01", None),
        # Company with direct phone only
        ("TQ-003", "Cty TNHH Xây dựng Mẫu C", "Thiết kế cầu, BIM", "0913653954", None, None),
        # Individual with leading zero phone
        ("TQ-004", "Trần Văn Cá Nhân", "Dự toán, Thẩm tra", "035 9523999", "DA-03", "Chịu thuế TNCN"),
        # Individual with referral contact name (no phone)
        ("TQ-005", "Lê Văn Giới Thiệu", "Khảo sát", "Anh Kiên", None, None),
        # Ambiguous duplicate names across two different source keys -> MUST quarantine both!
        ("TQ-087", "Phạm Trùng Tên", "Kỹ thuật khoan ĐC", None, "DA-X", None),
        ("TQ-230", "Phạm Trùng Tên", "Khảo sát địa hình", "0967867589", "DA-Y", None),
    ]
    if internal_collision_name:
        rows.append(("TQ-099", internal_collision_name, "Khảo sát", "0911111111", None, None))
    for idx, vals in enumerate(rows, start=5):
        for col, v in enumerate(vals, start=1):
            ws_db.cell(row=idx, column=col, value=v)
    if include_formula_error:
        ws_db["B20"] = "#REF!"

    for extra in ("HDSD", "TU_DIEN", "Dashboard", "DM_HangMuc", "NHAT_KY_TC", "NHAT_KY", "TEMPLATE_TP", "TP_SYNCO", "TP_NoiBo"):
        ws = wb.create_sheet(extra)
        if extra in ("HDSD", "TU_DIEN", "TEMPLATE_TP"):
            ws.sheet_state = "hidden"
    wb.save(path)


@tagged("post_install", "-at_install")
class TestPartnerImport(PartnerCommon):

    def test_preview_apply_idempotency_guards_and_rollback(self):
        Batch = self.env["tp.partner.import.batch"].with_user(self.leader)
        Partner = self.env["res.partner"].sudo().with_context(active_test=False)
        Mail = self.env["mail.mail"].sudo()

        internal_partner = self.viewer.partner_id
        internal_orig_name = internal_partner.name
        internal_orig_phone = internal_partner.phone
        before_partner_count = Partner.search_count([])
        before_mail_count = Mail.search_count([])
        before_user_count = self.env["res.users"].sudo().with_context(active_test=False).search_count([])

        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx = os.path.join(tmpdir, "synthetic_13_sheets.xlsx")
            _build_synthetic_workbook(
                xlsx, include_formula_error=True, internal_collision_name=internal_orig_name,
            )

            # 0. Access check: viewer/editor cannot run import
            with self.assertRaises(AccessError):
                self.env["tp.partner.import.batch"].with_user(self.viewer).preview_excel_import(xlsx)
            with self.assertRaises(AccessError):
                self.env["tp.partner.import.batch"].with_user(self.editor).apply_excel_import(xlsx)

            # 1. Preview dry-run writes ZERO records and detects formula error + unresolved
            preview = Batch.preview_excel_import(xlsx)
            self.assertEqual(preview["file_info"]["sheet_count"], 13)
            self.assertEqual(len(preview["formula_issues"]), 1)
            self.assertEqual(preview["counts"]["skipped_internal"], 2)
            # 2 ambiguous dup names + 1 internal name collision + 1 #REF! missing-ID row = 4 unresolved
            self.assertEqual(preview["counts"]["unresolved"], 4)
            # 1 customer (DATA!D8) + 5 unique valid subcontractors = 6 to_create
            self.assertEqual(preview["counts"]["to_create"], 6)
            self.assertEqual(Partner.search_count([]), before_partner_count)

            # 2. First apply
            res1 = Batch.apply_excel_import(xlsx, batch_code="TEST-IMP-001")
            self.assertEqual(res1["counts"]["created"], 6)
            self.assertEqual(res1["counts"]["skipped_internal"], 2)
            self.assertEqual(res1["counts"]["unresolved"], 4)
            self.assertEqual(res1["counts"]["errors"], 0)
            self.assertEqual(res1["counts"]["contacts_created"], 3)  # 1 on TQ-001 + 2 on TQ-002

            # Zero outbound mail, zero users created, zero mutation to internal partner
            self.assertEqual(Mail.search_count([]), before_mail_count)
            self.assertEqual(
                self.env["res.users"].sudo().with_context(active_test=False).search_count([]),
                before_user_count,
            )
            internal_partner.invalidate_recordset()
            self.assertEqual(internal_partner.name, internal_orig_name)
            self.assertEqual(internal_partner.phone, internal_orig_phone)
            self.assertFalse(internal_partner.tp_partner_code)

            # Verify leading-zero phones, contacts, specialties, roles
            p_cdt = Partner.search([("ref", "=", "DATA-D8-CDT")], limit=1)
            self.assertTrue(p_cdt.is_company)
            self.assertIn("customer", p_cdt.tp_partner_role_ids.mapped("code"))
            self.assertEqual(p_cdt.tp_cooperation_state, "active")

            p1 = Partner.search([("ref", "=", "TQ-001")], limit=1)
            self.assertTrue(p1.is_company)
            self.assertEqual(p1.phone, "0918505383")
            self.assertEqual(p1.tp_main_contact_id.name, "Nguyễn Văn A")
            self.assertEqual(p1.tp_main_contact_id.function, "Giám đốc")
            self.assertEqual(p1.tp_main_contact_id.phone, "0918505383")
            self.assertIn("Khảo sát", p1.tp_specialty_ids.mapped("name"))

            p2 = Partner.search([("ref", "=", "TQ-002")], limit=1)
            self.assertEqual(len(p2.child_ids), 2)
            self.assertEqual(p2.tp_main_contact_id.function, "Phó Giám đốc")
            self.assertIn("0987694610", p2.tp_main_contact_id.comment or "")
            self.assertIn("Thí nghiệm", p2.tp_specialty_ids.mapped("name"))
            self.assertIn("Kiểm định", p2.tp_specialty_ids.mapped("name"))

            p4 = Partner.search([("ref", "=", "TQ-004")], limit=1)
            self.assertFalse(p4.is_company)
            self.assertEqual(p4.phone, "0359523999")
            self.assertIn("Dự toán", p4.tp_specialty_ids.mapped("name"))
            self.assertIn("Thẩm tra", p4.tp_specialty_ids.mapped("name"))

            p5 = Partner.search([("ref", "=", "TQ-005")], limit=1)
            self.assertFalse(p5.is_company)
            self.assertIn("Anh Kiên", p5.comment or "")

            # User edits p1's phone -> 2nd run MUST NOT overwrite user's edited value!
            p1.write({"phone": "0999888777"})

            # 3. Idempotent 2nd run: zero duplicates, zero overwrite of user edits
            res2 = Batch.apply_excel_import(xlsx, batch_code="TEST-IMP-002")
            self.assertEqual(res2["counts"]["created"], 0)
            self.assertEqual(res2["counts"]["updated"], 0)
            self.assertEqual(res2["counts"]["linked"], 6)
            self.assertEqual(res2["counts"]["contacts_created"], 0)
            self.assertEqual(len(p2.child_ids), 2)
            p1.invalidate_recordset()
            self.assertEqual(p1.phone, "0999888777")
            self.assertTrue(any(c["source_key"] == "TQ-001" for c in res2["preserved_conflicts"]))

            # 4. Batch rollback: protect partner with business doc, cleanly remove unreferenced ones
            self.env["tp.partner.document"].sudo().create({
                "partner_id": p1.id,
                "doc_type": "construction_capability",
                "number": "CC-001",
            })
            batch1 = Batch.search([("batch_code", "=", "TEST-IMP-001")], limit=1)
            rb = batch1.action_rollback_batch()
            self.assertEqual(batch1.state, "rolled_back")
            self.assertEqual(rb["deleted_partners"], 5)
            self.assertEqual(len(rb["kept_referenced"]), 1)
            self.assertEqual(rb["kept_referenced"][0]["source_key"], "TQ-001")
            self.assertTrue(p1.exists())
            self.assertFalse(Partner.search([("ref", "=", "TQ-004")]))
