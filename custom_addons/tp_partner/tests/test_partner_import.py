"""Tests for read-only KH-KD Excel partner importer (dry-run, idempotency, guards, rollback)."""
import base64
import importlib.util
import os
import tempfile
from unittest.mock import patch

import openpyxl

from odoo.exceptions import AccessError, UserError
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
        ("SYN-001", "Công ty CP Khảo sát Mẫu A", "Khảo sát địa hình, Khảo sát địa chất",
         "Giám đốc Nguyễn Văn A: 0918.505.383", "DA-01, DA-02", "Có hóa đơn VAT"),
        # Company with multi-contacts separated by ';' + secondary phone '/'
        ("SYN-002", "Trung tâm Thí nghiệm Mẫu B (LAS-XD99)", "Thí nghiệm, Kiểm định cầu",
         "A Liêm PGĐ: 0903202404/0987694610; Chị Lan TP: 0945887996", "DA-01", None),
        # Company with direct phone only
        ("SYN-003", "Cty TNHH Xây dựng Mẫu C", "Thiết kế cầu, BIM", "0913653954", None, None),
        # Individual with leading zero phone
        ("SYN-004", "Trần Văn Cá Nhân", "Dự toán, Thẩm tra", "035 9523999", "DA-03", "Chịu thuế TNCN"),
        # Individual with referral contact name (no phone)
        ("SYN-005", "Lê Văn Giới Thiệu", "Khảo sát", "Anh Kiên", None, None),
        # Ambiguous duplicate names across two different source keys -> MUST quarantine both!
        ("SYN-087", "Phạm Trùng Tên", "Kỹ thuật khoan ĐC", None, "DA-X", None),
        ("SYN-230", "Phạm Trùng Tên", "Khảo sát địa hình", "0967867589", "DA-Y", None),
    ]
    if internal_collision_name:
        rows.append(("SYN-099", internal_collision_name, "Khảo sát", "0911111111", None, None))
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

        # Isolate from any pre-existing real DATA-D8-CDT import on shared review databases (rolled back after test)
        self.env["tp.partner.import.line"].sudo().search([("source_key", "=", "DATA-D8-CDT")]).write({"source_key": "DATA-D8-CDT-PRE"})
        Partner.search([("ref", "=", "DATA-D8-CDT")]).write({"ref": "DATA-D8-CDT-PRE"})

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

            # Verify leading-zero phones, contacts, specialties, roles, and protected tax notes
            p_cdt = Partner.search([("ref", "=", "DATA-D8-CDT")], limit=1)
            self.assertTrue(p_cdt.is_company)
            self.assertEqual(set(p_cdt.tp_partner_role_ids.mapped("code")), {"customer", "investor"})
            self.assertEqual(p_cdt.tp_cooperation_state, "active")
            self.assertIn("2026-SYN-01", p_cdt.tp_source_projects or "")

            p1 = Partner.search([("ref", "=", "SYN-001")], limit=1)
            self.assertTrue(p1.is_company)
            self.assertEqual(p1.phone, "0918505383")
            self.assertEqual(p1.tp_main_contact_id.name, "Nguyễn Văn A")
            self.assertEqual(p1.tp_main_contact_id.function, "Giám đốc")
            self.assertEqual(p1.tp_main_contact_id.phone, "0918505383")
            self.assertIn("Khảo sát", p1.tp_specialty_ids.mapped("name"))
            self.assertEqual(p1.tp_source_projects, "DA-01, DA-02")
            self.assertEqual(p1.tp_tax_note, "Có hóa đơn VAT")
            self.assertNotIn("Có hóa đơn VAT", p1.comment or "")

            p2 = Partner.search([("ref", "=", "SYN-002")], limit=1)
            self.assertEqual(len(p2.child_ids), 2)
            self.assertEqual(p2.tp_main_contact_id.function, "Phó Giám đốc")
            self.assertIn("0987694610", p2.tp_main_contact_id.comment or "")
            self.assertIn("Thí nghiệm", p2.tp_specialty_ids.mapped("name"))
            self.assertIn("Kiểm định", p2.tp_specialty_ids.mapped("name"))

            p4 = Partner.search([("ref", "=", "SYN-004")], limit=1)
            self.assertFalse(p4.is_company)
            self.assertEqual(p4.phone, "0359523999")
            self.assertIn("Dự toán", p4.tp_specialty_ids.mapped("name"))
            self.assertIn("Thẩm tra", p4.tp_specialty_ids.mapped("name"))

            p5 = Partner.search([("ref", "=", "SYN-005")], limit=1)
            self.assertFalse(p5.is_company)
            self.assertIn("Anh Kiên", p5.comment or "")

            # User edits p1's phone -> 2nd run MUST NOT overwrite user's edited value!
            p1.write({"phone": "0999888777"})

            # 3. Idempotent 2nd run: zero duplicates, zero overwrite of user edits, no duplicate pending unresolved rows
            preview2 = Batch.preview_excel_import(xlsx)
            self.assertTrue(preview2["existing_batches"])
            self.assertEqual(preview2["existing_batches"][0]["batch_code"], "TEST-IMP-001")
            res2 = Batch.apply_excel_import(xlsx, batch_code="TEST-IMP-002")
            self.assertEqual(res2["counts"]["created"], 0)
            self.assertEqual(res2["counts"]["updated"], 0)
            self.assertEqual(res2["counts"]["linked"], 6)
            self.assertEqual(res2["counts"]["contacts_created"], 0)
            self.assertEqual(len(p2.child_ids), 2)
            p1.invalidate_recordset()
            self.assertEqual(p1.phone, "0999888777")
            self.assertTrue(any(c["source_key"] == "SYN-001" for c in res2["preserved_conflicts"]))
            pending_lines = self.env["tp.partner.import.line"].sudo().search([
                ("batch_id.batch_code", "in", ["TEST-IMP-001", "TEST-IMP-002"]),
                ("action", "=", "unresolved"),
                ("resolution_state", "=", "pending"),
            ])
            # Strictly 4 pending lines from batch 1; batch 2 did not duplicate them into pending!
            self.assertEqual(len(pending_lines), 4)

            # 3b. Unresolved reconciliation workflow + RBAC
            line_tq87 = pending_lines.filtered(lambda l: l.source_key == "SYN-087")
            line_tq230 = pending_lines.filtered(lambda l: l.source_key == "SYN-230")
            with self.assertRaises(AccessError):
                line_tq87.with_user(self.viewer).action_resolve_create_separate()
            with self.assertRaises(AccessError):
                line_tq87.with_user(self.editor).action_resolve_ignore()
            # Create separate partner for SYN-087
            line_tq87.with_user(self.leader).action_resolve_create_separate()
            self.assertEqual(line_tq87.resolution_state, "created_separate")
            self.assertTrue(line_tq87.target_partner_id)
            self.assertEqual(line_tq87.target_partner_id.ref, "SYN-087")
            # Candidate detection on SYN-230 now surfaces SYN-087's partner for human review
            line_tq230.invalidate_recordset()
            self.assertIn(line_tq87.target_partner_id, line_tq230.candidate_partner_ids)
            # Ignore SYN-230 requires mandatory reason
            with self.assertRaises(UserError):
                line_tq230.with_user(self.leader).action_resolve_ignore()
            line_tq230.with_user(self.leader).write({"resolution_note": "Trùng hồ sơ SYN-087 đã xác minh"})
            line_tq230.with_user(self.leader).action_resolve_ignore()
            self.assertEqual(line_tq230.resolution_state, "ignored")

            # 3c. UI Import Wizard preview detects already-imported file + blocks unauthorized users
            with open(xlsx, "rb") as fh:
                b64_data = base64.b64encode(fh.read()).decode("ascii")
            with self.assertRaises(AccessError):
                self.env["tp.partner.import.wizard"].with_user(self.editor).create({
                    "file_data": b64_data, "file_name": "synthetic_13_sheets.xlsx",
                })
            wiz = self.env["tp.partner.import.wizard"].with_user(self.leader).create({
                "file_data": b64_data, "file_name": "synthetic_13_sheets.xlsx",
            })
            wiz.action_preview()
            self.assertEqual(wiz.state, "preview")
            self.assertTrue(wiz.already_imported)
            self.assertTrue(wiz.existing_batch_id)
            self.assertEqual(wiz.to_create, 0)

            # 4. Batch rollback: protect partner with business doc, cleanly remove unreferenced ones (incl. SYN-087 created_separate)
            self.env["tp.partner.document"].sudo().create({
                "partner_id": p1.id,
                "doc_type": "construction_capability",
                "number": "CC-001",
            })
            batch1 = Batch.search([("batch_code", "=", "TEST-IMP-001")], limit=1)
            rb = batch1.action_rollback_batch()
            self.assertEqual(batch1.state, "rolled_back")
            self.assertEqual(rb["deleted_partners"], 6)
            self.assertEqual(len(rb["kept_referenced"]), 1)
            self.assertEqual(rb["kept_referenced"][0]["source_key"], "SYN-001")
            self.assertTrue(p1.exists())
            self.assertFalse(Partner.search([("ref", "=", "SYN-004")]))

    def test_concurrent_import_lock_blocks_second_session(self):
        Batch = self.env["tp.partner.import.batch"].with_user(self.leader)
        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx = os.path.join(tmpdir, "lock_test.xlsx")
            _build_synthetic_workbook(xlsx)
            with patch.object(
                type(Batch), "_acquire_import_lock",
                side_effect=UserError("Đang có một phiên nhập hoặc hoàn tác CRM khác đang xử lý."),
            ):
                with self.assertRaises(UserError):
                    Batch.apply_excel_import(xlsx, batch_code="TEST-LOCK-01")

    def test_post_migrate_20_0_3_0_0_is_idempotent_and_preserves_ids(self):
        """Simulate pre-CRM-003 data and confirm post-migrate upgrades safely without losing IDs or duplicating."""
        mig_path = os.path.normpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "migrations", "20.0.3.0.0", "post-migrate.py"
        ))
        spec = importlib.util.spec_from_file_location("tp_partner_post_migrate_20_0_3_0_0", mig_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Simulate legacy partner imported before CRM-003
        legacy_cdt = self._partner("Ban QLDA Legacy", roles=("customer",))
        legacy_sub = self._partner(
            "Sub Legacy", roles=("subcontractor",),
            comment="Nguồn nhập: Excel KH-KD\nDự án đã tham gia (nguồn): DA-Legacy\nGhi chú nguồn (hóa đơn/thuế): Hóa đơn VAT 8%\nGhi chú tay của người dùng",
        )
        orig_cdt_id, orig_cdt_code = legacy_cdt.id, legacy_cdt.tp_partner_code
        batch = self.env["tp.partner.import.batch"].sudo().create({
            "batch_code": "TEST-MIG-BATCH-01",
            "source_filename": "S04.xlsm",
            "source_sha256": "abc123mig",
            "state": "applied",
        })
        self.env["tp.partner.import.line"].sudo().create([
            {"batch_id": batch.id, "sheet_name": "DATA", "source_row": 8, "source_key": "DATA-D8-CDT",
             "source_name": "Ban QLDA Legacy", "action": "create", "target_partner_id": legacy_cdt.id},
            {"batch_id": batch.id, "sheet_name": "DanhBa_ThauPhu", "source_row": 98, "source_key": "TQ-087",
             "source_name": "Dup A", "action": "unresolved", "resolution_state": "not_applicable"},
            {"batch_id": batch.id, "sheet_name": "DanhBa_ThauPhu", "source_row": 98, "source_key": "TQ-087",
             "source_name": "Dup A", "action": "unresolved", "resolution_state": "not_applicable"},
        ])

        # Run migration twice to prove strict idempotency
        mod.migrate(self.env.cr, "20.0.2.0.0")
        mod.migrate(self.env.cr, "20.0.2.0.0")
        self.env.invalidate_all()

        self.assertEqual((legacy_cdt.id, legacy_cdt.tp_partner_code), (orig_cdt_id, orig_cdt_code))
        self.assertEqual(set(legacy_cdt.tp_partner_role_ids.mapped("code")), {"customer", "investor"})
        self.assertEqual(legacy_sub.tp_source_projects, "DA-Legacy")
        self.assertEqual(legacy_sub.tp_tax_note, "Hóa đơn VAT 8%")
        self.assertIn("Ghi chú tay của người dùng", legacy_sub.comment or "")
        self.assertNotIn("Hóa đơn VAT 8%", legacy_sub.comment or "")
        pending_dup = self.env["tp.partner.import.line"].sudo().search([
            ("batch_id", "=", batch.id), ("source_key", "=", "TQ-087"), ("resolution_state", "=", "pending"),
        ])
        self.assertEqual(len(pending_dup), 1)
