# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import base64
import uuid
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.tp_equipment.models.common import INTERNAL
from odoo.addons.tp_hr_workspace.tests.test_hr_workspace import BaseHrWorkspace


_TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
).decode()


@tagged("post_install", "-at_install")
class TestEquipmentRedesign001(BaseHrWorkspace):
    """End-to-end backend, RBAC, concurrency & utility verification for EQUIP-REDESIGN-001."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dept_tech = cls.env["hr.department"].with_company(cls.company).create({
            "name": "Phòng Kỹ thuật Cầu đường",
            "company_id": cls.company.id,
        })
        cls.cat_laptop = cls.env["maintenance.equipment.category"].with_company(cls.company).create({
            "name": "Laptop Thiết kế",
            "company_id": cls.company.id,
        })
        cls.loc_main = cls.env["tp.equipment.location"].with_company(cls.company).create({
            "name": "Kho tầng 3",
            "company_id": cls.company.id,
        })
        cls.staff_a = cls.env["res.users"].create({
            "name": "Nhân viên Thiết bị A",
            "login": f"eq_redesign_a_{uuid.uuid4().hex[:6]}",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "group_ids": [Command.set([cls.env.ref("base.group_user").id])],
        })
        cls.staff_b = cls.env["res.users"].create({
            "name": "Nhân viên Thiết bị B",
            "login": f"eq_redesign_b_{uuid.uuid4().hex[:6]}",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "group_ids": [Command.set([cls.env.ref("base.group_user").id])],
        })
        cls.emp_a = cls.env["hr.employee"].with_company(cls.company).create({
            "name": "Nguyễn Văn An",
            "company_id": cls.company.id,
            "department_id": cls.dept_tech.id,
            "user_id": cls.staff_a.id,
        })
        cls.emp_b = cls.env["hr.employee"].with_company(cls.company).create({
            "name": "Trần Thị Bình",
            "company_id": cls.company.id,
            "department_id": cls.dept_tech.id,
            "user_id": cls.staff_b.id,
        })

    def _make_equipment(self, name, *, custody="stock", tech="good", verification="verified",
                        employee=False, serial=None, warranty_end=False, active_lifecycle=True):
        vals = {
            "name": name,
            "category_id": self.cat_laptop.id,
            "company_id": self.company.id,
            "tp_custody": custody,
            "tp_employee_id": employee.id if employee else False,
            "tp_location_id": self.loc_main.id,
            "tp_technical_state": tech,
            "tp_verification": verification,
            "tp_ownership": "company",
            "tp_asset_class": "device",
            "serial_no": serial if serial is not None else f"SN-{uuid.uuid4().hex[:8].upper()}",
        }
        if warranty_end:
            vals["tp_warranty_basis"] = "date"
            vals["warranty_date"] = warranty_end
        eq = self.env["maintenance.equipment"].with_user(self.admin).with_company(self.company).create(vals)
        if active_lifecycle:
            eq.with_context(tp_equipment_move=INTERNAL).write({
                "tp_lifecycle": "active",
                "tp_registered_date": fields.Datetime.now(),
                "tp_registered_by_id": self.admin.id,
            })
        return eq

    def test_01_five_item_sidebar_and_rbac(self):
        """Sidebar has exactly 5 visible top-level items; legacy menus preserved inactive; staff denied."""
        root = self.env.ref("tp_equipment.menu_root")
        active_children = root.child_id.filtered("active").sorted("sequence")
        expected_xmlids = [
            "tp_equipment.menu_overview",
            "tp_equipment.menu_equipment_all",
            "tp_equipment.menu_handover_hub",
            "tp_equipment.menu_requests_repairs_hub",
            "tp_equipment.menu_inventory_reports_hub",
        ]
        self.assertEqual(len(active_children), 5)
        self.assertEqual(active_children.ids, [self.env.ref(x).id for x in expected_xmlids])

        # Legacy menu XML IDs stay preserved (inactive) so old references never break
        for legacy_xmlid in (
            "tp_equipment.menu_moves", "tp_equipment.menu_repairs",
            "tp_equipment.menu_inventories", "tp_equipment.menu_proposals",
        ):
            rec = self.env.ref(legacy_xmlid)
            self.assertFalse(rec.active, f"{legacy_xmlid} should be inactive")

        # Sidebar state RPC returns meaningful badges (Mục 3 & 4 only) and footer config capabilities
        dash_admin = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        sb = dash_admin.get_sidebar_state()
        self.assertEqual(set(sb["badges"].keys()), {"handover", "requests_repairs"})
        self.assertTrue(sb["can_config"])
        self.assertTrue(sb["can_system_config"])
        self.assertTrue(sb["can_import"])
        self.assertTrue(sb["can_inventory"])
        self.assertFalse(sb["is_delegated"])

        # Regular staff strictly denied
        dash_staff = self.env["tp.equipment.dashboard"].with_user(self.staff_a).with_company(self.company)
        with self.assertRaises(AccessError):
            dash_staff.get_sidebar_state()
        with self.assertRaises(AccessError):
            dash_staff.get_overview_v2()

    def test_02_overview_distinguishes_in_stock_vs_ready_and_segment_search(self):
        """Unverified stock is NEVER counted as 'available'; accent-free dept search works."""
        eq_ready = self._make_equipment("Laptop Sẵn Sàng 01", custody="stock", tech="good", verification="verified")
        eq_unverified = self._make_equipment("Laptop Chưa Kiểm Tra", custody="stock", tech="good", verification="source")
        eq_broken = self._make_equipment("Laptop Đang Hỏng", custody="stock", tech="broken", verification="verified")
        eq_in_use = self._make_equipment("Laptop Đang Dùng", custody="employee", employee=self.emp_a, verification="verified")

        dash = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        ov = dash.get_overview_v2({"company_id": self.company.id})
        kpi_map = {k["key"]: k["value"] for k in ov["kpis"]}
        self.assertEqual(len(ov["kpis"]), 4)
        self.assertEqual(kpi_map["managed"], 4)
        self.assertEqual(kpi_map["in_use"], 1)
        self.assertEqual(kpi_map["available"], 1)  # ONLY eq_ready!

        bd = {b["key"]: b["count"] for b in ov["stock_breakdown"]}
        self.assertEqual(bd["in_stock"], 3)
        self.assertEqual(bd["available"], 1)
        self.assertEqual(bd["unverified"], 1)
        self.assertEqual(bd["broken"], 1)

        # Mục 2 summary preserves legacy keys + adds 5-segment keys
        Eq = self.env["maintenance.equipment"].with_user(self.admin).with_company(self.company)
        summary = Eq.tp_main_summary()
        for legacy_k in ("total", "in_use", "stock", "free", "cleanup"):
            self.assertIn(legacy_k, summary)
        self.assertEqual(summary["available"], 1)
        self.assertEqual(summary["in_use_all"], 1)
        self.assertGreaterEqual(summary["attention"], 2)

        # Accent-insensitive department search via tp_search matches eq_in_use
        found = Eq.search([("company_id", "=", self.company.id), ("tp_search", "ilike", "ky thuat cau duong")])
        self.assertIn(eq_in_use.id, found.ids)
        self.assertNotIn(eq_ready.id, found.ids)
        self.assertEqual(eq_in_use.tp_holder_kind, "employee")
        self.assertEqual(eq_ready.tp_holder_kind, "stock")
        self.assertEqual(eq_unverified.tp_holder_kind, "stock")
        self.assertEqual(eq_broken.tp_holder_kind, "stock")

    def test_03_multi_device_handover_atomic_swap_concurrency_and_idempotency(self):
        """Multi-device assign, idempotency, stale version, double-assign block, atomic swap, bulk return."""
        eq1 = self._make_equipment("Laptop Bulk 01", custody="stock", tech="good", verification="verified")
        eq2 = self._make_equipment("Laptop Bulk 02", custody="stock", tech="good", verification="verified")
        eq_broken = self._make_equipment("Laptop Hỏng Block", custody="stock", tech="broken", verification="verified")
        eq3 = self._make_equipment("Laptop Đổi Mới", custody="stock", tech="good", verification="verified")

        dash = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        cands = dash.get_bulk_candidates("assign", self.emp_a.id, "")
        cmap = {r["id"]: r for r in cands["items"]}
        self.assertTrue(cmap[eq1.id]["eligible"])
        self.assertTrue(cmap[eq2.id]["eligible"])
        self.assertFalse(cmap[eq_broken.id]["eligible"])
        self.assertTrue(cmap[eq_broken.id]["blocking_reason"])

        Eq = self.env["maintenance.equipment"].with_user(self.admin).with_company(self.company)
        req_key = uuid.uuid4().hex
        payload = {
            "mode": "assign",
            "employee_id": self.emp_a.id,
            "equipment_ids": [eq1.id, eq2.id],
            "expected_versions": {str(eq1.id): eq1.tp_version, str(eq2.id): eq2.tp_version},
            "note": "Cấp phát bộ đôi test",
            "request_key": req_key,
        }
        res1 = Eq.tp_quick_action(payload)
        self.assertEqual(eq1.tp_employee_id, self.emp_a)
        self.assertEqual(eq2.tp_employee_id, self.emp_a)

        # Idempotent retry with identical key + payload returns same move without duplicating
        move_count_before = self.env["tp.equipment.move"].search_count([("company_id", "=", self.company.id)])
        res2 = Eq.tp_quick_action(payload)
        self.assertEqual(res2["move_ids"], res1["move_ids"])
        self.assertEqual(self.env["tp.equipment.move"].search_count([("company_id", "=", self.company.id)]), move_count_before)

        # Reusing key with mutated payload is rejected
        with self.assertRaises(UserError):
            Eq.tp_quick_action({**payload, "employee_id": self.emp_b.id})

        # Double-assigning already-held eq1 to emp_b is blocked
        with self.assertRaises(UserError):
            Eq.tp_quick_action({
                "mode": "assign",
                "employee_id": self.emp_b.id,
                "equipment_ids": [eq1.id],
                "expected_versions": {str(eq1.id): eq1.tp_version},
                "request_key": uuid.uuid4().hex,
            })

        # Stale expected_version is blocked
        with self.assertRaises(UserError):
            Eq.tp_quick_action({
                "mode": "assign",
                "employee_id": self.emp_b.id,
                "equipment_ids": [eq3.id],
                "expected_versions": {str(eq3.id): eq3.tp_version + 99},
                "request_key": uuid.uuid4().hex,
            })

        # Atomic swap failure (broken replacement) rolls back completely — eq1 stays with emp_a!
        with self.assertRaises(UserError):
            Eq.tp_quick_action({
                "mode": "swap",
                "employee_id": self.emp_a.id,
                "old_equipment_id": eq1.id,
                "new_equipment_id": eq_broken.id,
                "expected_versions": {str(eq1.id): eq1.tp_version, str(eq_broken.id): eq_broken.tp_version},
                "request_key": uuid.uuid4().hex,
            })
        self.assertEqual(eq1.tp_employee_id, self.emp_a)

        # Valid atomic swap returns eq1 to stock and assigns eq3 to emp_a
        Eq.tp_quick_action({
            "mode": "swap",
            "employee_id": self.emp_a.id,
            "old_equipment_id": eq1.id,
            "new_equipment_id": eq3.id,
            "expected_versions": {str(eq1.id): eq1.tp_version, str(eq3.id): eq3.tp_version},
            "request_key": uuid.uuid4().hex,
        })
        self.assertEqual(eq1.tp_custody, "stock")
        self.assertFalse(eq1.tp_employee_id)
        self.assertEqual(eq3.tp_employee_id, self.emp_a)

        # Bulk return both eq2 and eq3 in one transaction
        Eq.tp_quick_action({
            "mode": "return",
            "employee_id": self.emp_a.id,
            "equipment_ids": [eq2.id, eq3.id],
            "reason": "other",
            "expected_versions": {str(eq2.id): eq2.tp_version, str(eq3.id): eq3.tp_version},
            "request_key": uuid.uuid4().hex,
        })
        self.assertEqual(eq2.tp_custody, "stock")
        self.assertEqual(eq3.tp_custody, "stock")

        # Handover hub lists moves and PDF url
        hub = dash.get_handover_hub({"tab": "handover"})
        self.assertGreaterEqual(len(hub["rows"]), 2)
        self.assertTrue(any(r["can_print_pdf"] and "/handover.pdf" in r["pdf_url"] for r in hub["rows"]))

    def test_04_requests_repairs_hub_and_explicit_repair_close_guard(self):
        """Mục 4 unifies requests & repairs; closing repair via quick transition is blocked."""
        eq = self._make_equipment("Laptop Bảo Trì", custody="employee", employee=self.emp_a)
        team = self.env["maintenance.team"].with_user(self.admin).with_company(self.company).create({
            "name": "Đội kỹ thuật Test",
            "company_id": self.company.id,
        })
        rep = self.env["maintenance.request"].with_user(self.admin).with_company(self.company).create({
            "name": "Màn hình nhấp nháy",
            "equipment_id": eq.id,
            "company_id": self.company.id,
            "maintenance_team_id": team.id,
            "tp_kind": "fault",
            "tp_symptom": "Sọc dọc màn hình",
        })
        dash = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        hub = dash.get_requests_repairs_hub({"tab": "repairs", "repair_state": "open"})
        self.assertEqual(hub["repair_counts"]["open"], 1)
        self.assertTrue(any(r["id"] == rep.id and r["can_start"] for r in hub["repair_rows"]))
        # Export domain matches active filter!
        self.assertIn(("tp_state", "in", ["new", "in_progress", "vendor"]), hub["repair_export_domain"])

        # Start repair via hub transition
        dash.run_repair_transition(rep.id, "start")
        self.assertEqual(rep.tp_state, "in_progress")
        # Attempting to bypass explicit result/state_after close is forbidden
        with self.assertRaises(ValidationError):
            dash.run_repair_transition(rep.id, "done")

    def test_05_inventory_qr_dedup_evidence_reports_and_reconciliation(self):
        """QR inventory scan deduplicates rescans; evidence photo blocked after close; 6 reports + xlsx + reconciliation."""
        eq_in = self._make_equipment("Laptop Kiểm Kê A", custody="stock", serial=f"SN-KKA-{uuid.uuid4().hex[:6]}", verification="verified")
        eq_extra = self._make_equipment("Laptop Ngoài Phạm Vi", custody="employee", employee=self.emp_a, serial=f"SN-KKB-{uuid.uuid4().hex[:6]}", verification="source")
        self._make_equipment("Laptop Thiếu Serial", custody="stock", serial="", verification="source")

        Inv = self.env["tp.equipment.inventory"].with_user(self.admin).with_company(self.company)
        inv = Inv.create({
            "title": "Kiểm kê thử nghiệm Q4",
            "company_id": self.company.id,
            "scope": "location",
            "location_ids": [Command.set([self.loc_main.id])],
        })
        # Move eq_extra out of loc_main so it is genuinely out-of-scope for the location snapshot
        loc_other = self.env["tp.equipment.location"].with_company(self.company).create({
            "name": "Phòng dự án B",
            "company_id": self.company.id,
        })
        eq_extra.with_context(tp_equipment_move=INTERNAL).write({"tp_location_id": loc_other.id})
        inv.action_start()
        self.assertEqual(inv.state, "counting")

        # 1. Scan in-scope device by QR token -> counted
        r1 = Inv.tp_scan_inventory_code(inv.id, eq_in.tp_qr_token)
        self.assertEqual(r1["status"], "counted")
        line_count_1 = len(inv.line_ids)

        # 2. Rescan same token -> already_counted, ZERO duplicate lines!
        r2 = Inv.tp_scan_inventory_code(inv.id, eq_in.tp_qr_token)
        self.assertEqual(r2["status"], "already_counted")
        self.assertEqual(len(inv.line_ids), line_count_1)

        # 3. Scan out-of-scope active device -> extra_added, rescan -> already_counted
        r3 = Inv.tp_scan_inventory_code(inv.id, eq_extra.tp_code)
        self.assertEqual(r3["status"], "extra_added")
        r4 = Inv.tp_scan_inventory_code(inv.id, eq_extra.tp_code)
        self.assertEqual(r4["status"], "already_counted")

        # 4. Non-admin cannot scan inventory
        with self.assertRaises(AccessError):
            self.env["tp.equipment.inventory"].with_user(self.staff_a).tp_scan_inventory_code(inv.id, eq_in.tp_code)

        # 5. Evidence photo allowed during counting, stamps counted_by_id, blocked after close
        in_line = inv.line_ids.filtered(lambda l: l.equipment_id == eq_in)
        in_line.write({"evidence_image": _TINY_PNG_B64, "evidence_note": "Ảnh tem tài sản"})
        self.assertEqual(in_line.counted_by_id, self.admin)
        self.assertTrue(in_line.counted_date)

        inv.action_close()
        self.assertEqual(inv.state, "closed")
        with self.assertRaises(UserError):
            in_line.write({"evidence_note": "Sửa sau khi chốt"})

        # 6. All 6 reports + scope-matched XLSX work
        dash = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        reports_svc = self.env["tp.equipment.reports"].with_user(self.admin).with_company(self.company)
        for rep_key in (
            "by_department", "by_holder", "in_stock_ready",
            "handover_history", "repairs_warranty", "inventory_discrepancies",
        ):
            rdata = dash.get_report_data(rep_key, {"category_id": self.cat_laptop.id})
            self.assertEqual(rdata["report_key"], rep_key)
            self.assertTrue(rdata["columns"])
            xbytes = reports_svc._report_xlsx(rep_key, {"category_id": self.cat_laptop.id})
            self.assertEqual(xbytes[:2], b"PK")

        # 7. Reconciliation catches missing serial and unverified records without mutating them
        recon = dash.get_reconciliation_data({"category": "all"})
        self.assertGreaterEqual(recon["counts"]["unverified"], 2)
        self.assertGreaterEqual(recon["counts"]["serial_issue"], 1)
        self.assertEqual(eq_extra.tp_verification, "source")  # Never mutated!

    def test_06_reminders_config_dedup_and_zero_external_email(self):
        """Reminders use real dates, dedup in-app notifications, create ZERO mail.mail, system-admin config."""
        soon = fields.Date.context_today(self) + timedelta(days=10)
        eq_war = self._make_equipment("Laptop Sắp Hết BH", custody="stock", warranty_end=soon)

        dash_admin = self.env["tp.equipment.dashboard"].with_user(self.admin).with_company(self.company)
        cfg = dash_admin.save_reminder_config({
            "enabled": True,
            "warranty_warning_days": 30,
            "maintenance_warning_days": 14,
            "loan_overdue_enabled": True,
        })
        self.assertEqual(cfg["warranty_warning_days"], 30)

        # Staff cannot change reminder config
        with self.assertRaises(AccessError):
            self.env["tp.equipment.dashboard"].with_user(self.staff_a).save_reminder_config({"warranty_warning_days": 5})

        mail_count_before = self.env["mail.mail"].sudo().search_count([])
        run1 = dash_admin.run_reminder_check_now()
        self.assertGreaterEqual(run1["created"], 1)
        self.assertTrue(self.env["tp.equipment.reminder.log"].search([
            ("res_model", "=", "maintenance.equipment"),
            ("res_id", "=", eq_war.id),
            ("kind", "=", "warranty_expiring"),
        ]))
        # ZERO external emails queued!
        self.assertEqual(self.env["mail.mail"].sudo().search_count([]), mail_count_before)

        # Second run same day is fully deduplicated
        run2 = dash_admin.run_reminder_check_now()
        self.assertEqual(run2["created"], 0)

    def test_07_import_preview_counters(self):
        """Import batch computes valid/pending/duplicate/applied counts and summary HTML."""
        eq_existing = self._make_equipment("Laptop Đã Có Sẵn", custody="stock")
        batch = self.env["tp.equipment.import.batch"].with_user(self.admin).with_company(self.company).create({
            "name": "IMP-TEST-001",
            "company_id": self.company.id,
            "kind": "equipment",
            "file_name": "test.xlsx",
            "file_hash": uuid.uuid4().hex * 2,
        })
        self.env["tp.equipment.import.line"].with_user(self.admin).with_context(
            tp_import_internal=INTERNAL
        ).create([
            {"batch_id": batch.id, "sheet_name": "Sheet1", "row_number": 2, "disposition": "equipment", "name": "Laptop Mới Hợp Lệ", "mapping_confirmed": True},
            {"batch_id": batch.id, "sheet_name": "Sheet1", "row_number": 3, "disposition": "missing", "name": "Dòng Thiếu Thông Tin", "resolution_note": "Thiếu người giữ"},
            {"batch_id": batch.id, "sheet_name": "Sheet1", "row_number": 4, "disposition": "wait", "name": "Laptop Nghi Trùng", "match_equipment_id": eq_existing.id, "identity_resolution": "existing"},
        ])
        self.assertEqual(batch.total_line_count, 3)
        self.assertEqual(batch.valid_ready_count, 1)
        self.assertEqual(batch.pending_count, 2)
        self.assertEqual(batch.duplicate_suspect_count, 1)
        self.assertIn("hợp lệ / sẵn sàng", str(batch.preview_summary_html or ""))

    def test_08_my_equipment_self_service_isolation_and_ai_tool(self):
        """Staff sees ONLY their own assigned device in My Profile; zero warehouse access; AI tool accurate."""
        eq_a = self._make_equipment("Laptop Của An", custody="employee", employee=self.emp_a)
        eq_b = self._make_equipment("Laptop Của Bình", custody="employee", employee=self.emp_b)
        eq_stock_ready = self._make_equipment("Laptop Kho Sẵn", custody="stock", verification="verified")
        eq_stock_unv = self._make_equipment("Laptop Kho Chưa Kiểm", custody="stock", verification="source")

        # Staff A sees ONLY eq_a in My Profile / tp_get_my_equipment
        profile_a = self.env["res.users"].with_user(self.staff_a).with_company(self.company).tp_get_my_profile()
        self.assertTrue(profile_a["has_employee"])
        my_eq = profile_a["my_equipment"]
        self.assertEqual([i["id"] for i in my_eq["items"]], [eq_a.id])
        self.assertNotIn(eq_b.id, [i["id"] for i in my_eq["items"]])
        self.assertNotIn(eq_stock_ready.id, [i["id"] for i in my_eq["items"]])

        # Staff A still has ZERO visibility on maintenance.equipment (ir.rule returns empty; direct read & scan denied)
        self.assertFalse(self.env["maintenance.equipment"].with_user(self.staff_a).search([]))
        with self.assertRaises(AccessError):
            self.env["maintenance.equipment"].with_user(self.staff_a).browse(eq_a.id).read(["name"])
        with self.assertRaises(AccessError):
            self.env["maintenance.equipment"].with_user(self.staff_a).tp_scan_lookup(eq_a.tp_code)

        # AI assistant tool (8.8) when tp_enterprise_ops is installed
        if "tp.ai.assistant.service" in self.env:
            ai = self.env["tp.ai.assistant.service"].with_user(self.admin).with_company(self.company)
            res = ai._tool_get_equipment_information({"scope": "available"})
            self.assertEqual(res["summary"]["available"], 1)
            self.assertEqual(res["summary"]["stock_need_check"], 1)
            self.assertEqual([r["code"] for r in res["equipments"]], [eq_stock_ready.tp_code])
            self.assertNotIn(eq_stock_unv.tp_code, [r["code"] for r in res["equipments"]])
