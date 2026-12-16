# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Backend security, release guard, concurrency, history, and projection tests for HOME-LAYOUT-EDIT-001."""

from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.tp_web_home.models.home_layout_catalog import (
    MAX_REVISIONS_PER_COMPANY,
    default_home_layout_config,
)


@tagged("post_install", "-at_install")
class TestHomeLayout(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company_b = cls.env["res.company"].sudo().create({"name": "TPD Subsidiary B"})
        cls.supreme_admin = cls.env.ref("base.user_admin")
        if "tp.admin.delegation" in cls.env:
            cls.env["tp.admin.delegation"]._migrate_admin_full_001()

        cls.system_admin = new_test_user(
            cls.env,
            login="homelayout.sysadmin",
            name="Admin Hệ Thống B",
            groups="base.group_user",
            company_id=cls.company.id,
        )
        cls.regular_admin = new_test_user(
            cls.env,
            login="homelayout.regadmin",
            name="Admin Phân Quyền",
            groups="base.group_user",
            company_id=cls.company.id,
        )
        cls.employee = new_test_user(
            cls.env,
            login="homelayout.employee",
            name="Nhân Viên Chuẩn",
            groups="base.group_user",
            company_id=cls.company.id,
        )
        cls.portal_user = new_test_user(
            cls.env,
            login="homelayout.portal",
            name="Cổng Ngoài",
            groups="base.group_portal",
            company_id=cls.company.id,
        )

        if "tp.admin.delegation" in cls.env:
            Deleg = cls.env["tp.admin.delegation"].with_user(cls.supreme_admin)
            Deleg._change(
                cls.system_admin,
                cls.company,
                "grant",
                "Test HOME-LAYOUT-EDIT-001 system admin",
                admin_level="system_admin",
            )
            Deleg._change(
                cls.regular_admin,
                cls.company,
                "grant",
                "Test HOME-LAYOUT-EDIT-001 regular delegated admin",
                admin_level="admin",
            )

        # Clean any pre-existing layout row for test isolation
        cls.env["tp.home.layout"].sudo().search([("company_id", "in", [cls.company.id, cls.company_b.id])]).unlink()

    def _layout_model(self, user, company=None):
        ctx = {"allowed_company_ids": [company.id]} if company else {}
        return self.env["tp.home.layout"].with_user(user).with_context(**ctx)

    def _sample_custom_config(self):
        cfg = default_home_layout_config()
        cfg["grid"]["icon_scale"] = "lg"
        cfg["grid"]["density"] = "compact"
        # Reorder & rename + add a folder + pin a direct shortcut (Chấm công)
        cfg["sections"] = [
            {
                "id": "sec_main",
                "title": "Ứng dụng ưu tiên",
                "items": [
                    {
                        "id": "item_office",
                        "kind": "shortcut",
                        "target_key": "nav_group:office",
                        "label": "Không gian văn phòng",
                        "icon": "office",
                        "palette": "office",
                        "size": "lg",
                    },
                    {
                        "id": "fld_ops",
                        "kind": "folder",
                        "label": "Vận hành",
                        "icon": "folder",
                        "palette": "hr-admin",
                        "size": "md",
                        "children": [
                            {
                                "id": "item_att",
                                "kind": "shortcut",
                                "target_key": "nav_section:hr_admin:attendance",
                                "label": "Chấm công nhanh",
                                "icon": "clock",
                                "palette": "attendance",
                            },
                            {
                                "id": "item_settings",
                                "kind": "shortcut",
                                "target_key": "menu:base.menu_administration",
                                "label": "",
                                "icon": "",
                                "palette": "",
                            },
                        ],
                    },
                    {
                        "id": "fld_admin_only",
                        "kind": "folder",
                        "label": "Quản trị kỹ thuật",
                        "icon": "shield",
                        "palette": "all-apps",
                        "size": "sm",
                        "children": [
                            {
                                "id": "item_apps_mgmt",
                                "kind": "shortcut",
                                "target_key": "menu:base.menu_management",
                                "label": "",
                                "icon": "",
                                "palette": "",
                            },
                        ],
                    },
                ],
            },
        ]
        return cfg

    # ------------------------------------------------------------------
    # A. Authorization & RBAC (including direct ORM & revocation)
    # ------------------------------------------------------------------
    def test_01_rbac_supreme_and_system_admin_only(self):
        # Supreme Admin and System Admin both have capability
        self.assertTrue(self.supreme_admin._tp_home_can_edit_layout(company=self.company))
        if "tp.admin.delegation" in self.env:
            self.assertTrue(self.system_admin._tp_home_can_edit_layout(company=self.company))
            self.assertFalse(self.regular_admin._tp_home_can_edit_layout(company=self.company))
        self.assertFalse(self.employee._tp_home_can_edit_layout(company=self.company))
        self.assertFalse(self.portal_user._tp_home_can_edit_layout(company=self.company))

        # Portal user rejected even on read
        with self.assertRaises(AccessError):
            self._layout_model(self.portal_user).get_published_layout()

        # Inactive user rejected on read
        inactive = new_test_user(
            self.env, login="homelayout.inactive", groups="base.group_user", company_id=self.company.id,
        )
        inactive.sudo().active = False
        with self.assertRaises(AccessError):
            self._layout_model(inactive).get_published_layout()

        # Employee & Regular Admin can read published layout, with can_edit=False
        for non_editor in (self.employee, self.regular_admin):
            res = self._layout_model(non_editor).get_published_layout()
            self.assertFalse(res["can_edit"], non_editor.login)
            self.assertFalse(res["has_draft"], non_editor.login)

            model = self._layout_model(non_editor)
            with self.assertRaises(AccessError):
                model.get_editor_state()
            with self.assertRaises(AccessError):
                model.save_draft(default_home_layout_config(), 0)
            with self.assertRaises(AccessError):
                model.discard_draft()
            with self.assertRaises(AccessError):
                model.publish_layout(default_home_layout_config(), 0)
            with self.assertRaises(AccessError):
                model.restore_revision(1, 0)
            with self.assertRaises(AccessError):
                model.reset_to_default(0)
            with self.assertRaises(AccessError):
                model.get_revision_preview(1)
            with self.assertRaises(AccessError):
                model.preview_for_role(default_home_layout_config(), "employee")
            # Direct ORM RPC bypass MUST ALSO be blocked even though regular_admin has base.group_system!
            with self.assertRaises(AccessError):
                model.search([])
            with self.assertRaises(AccessError):
                model.search_read([], ["id"])
            with self.assertRaises(AccessError):
                model.create({"company_id": self.company.id})
            with self.assertRaises(AccessError):
                self.env["tp.home.layout.revision"].with_user(non_editor).search([])

    def test_02_revocation_mid_edit_blocks_save_and_publish(self):
        if "tp.admin.delegation" not in self.env:
            return
        # System admin opens editor while still authorized
        state = self._layout_model(self.system_admin).get_editor_state()
        self.assertEqual(state["revision"], 0)

        # Supreme admin revokes system_admin mid-edit
        self.env["tp.admin.delegation"].with_user(self.supreme_admin)._change(
            self.system_admin, self.company, "revoke", "Revoke mid-edit test",
        )
        self.assertFalse(self.system_admin._tp_home_can_edit_layout(company=self.company))
        with self.assertRaises(AccessError):
            self._layout_model(self.system_admin).save_draft(self._sample_custom_config(), 0)
        with self.assertRaises(AccessError):
            self._layout_model(self.system_admin).publish_layout(self._sample_custom_config(), 0)
        with self.assertRaises(AccessError):
            self._layout_model(self.system_admin).reset_to_default(0)

    # ------------------------------------------------------------------
    # B. Validation, Security, Folders & Release Guard
    # ------------------------------------------------------------------
    def test_03_validation_blocks_unsafe_nested_duplicate_and_urls(self):
        model = self._layout_model(self.supreme_admin)

        # Nested folder rejected
        bad_nested = default_home_layout_config()
        bad_nested["sections"][0]["items"] = [{
            "id": "fld_outer",
            "kind": "folder",
            "label": "Ngoài",
            "children": [{
                "id": "fld_inner",
                "kind": "folder",
                "label": "Trong",
                "children": [],
            }],
        }]
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_nested, 0)

        # XSS / HTML label rejected
        bad_xss = default_home_layout_config()
        bad_xss["sections"][0]["items"][0]["label"] = "<script>alert(1)</script>"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_xss, 0)

        # Client-provided arbitrary URL rejected
        bad_url = default_home_layout_config()
        bad_url["sections"][0]["items"][0]["url"] = "https://evil.example"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_url, 0)

        # Duplicate ID rejected
        bad_dup_id = default_home_layout_config()
        bad_dup_id["sections"][0]["items"][1]["id"] = bad_dup_id["sections"][0]["items"][0]["id"]
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_dup_id, 0)

        # Duplicate target_key rejected
        bad_dup_target = default_home_layout_config()
        bad_dup_target["sections"][0]["items"][1]["target_key"] = bad_dup_target["sections"][0]["items"][0]["target_key"]
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_dup_target, 0)

        # Invalid icon / palette / size rejected
        bad_icon = default_home_layout_config()
        bad_icon["sections"][0]["items"][0]["icon"] = "evil-svg"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_icon, 0)

        bad_pal = default_home_layout_config()
        bad_pal["sections"][0]["items"][0]["palette"] = "#ff00ff"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_pal, 0)

        bad_size = default_home_layout_config()
        bad_size["sections"][0]["items"][0]["size"] = "xxl"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_size, 0)

        # Hiding core `apps` block rejected
        bad_block = default_home_layout_config()
        bad_block["blocks"][0]["visible"] = False
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_block, 0)

        # Numeric menu ID rejected
        bad_num = default_home_layout_config()
        bad_num["sections"][0]["items"][0]["target_key"] = "menu:12345"
        with self.assertRaises(ValidationError):
            model.publish_layout(bad_num, 0)

    def test_04_release_guard_blocks_unreleased_and_withdrawn_in_production(self):
        fake_prod_release = {
            "is_production": True,
            "features": {
                "home.core": True,
                "home.navigation_groups": True,
                "hr.workspace": True,
                "hr.attendance": True,
                "request.workspace": True,
                "equipment.workspace": True,
                "digital_office.announcements": True,
                "personal_tools.todo": True,
                "personal_tools.calendar": True,
                "admin.technical": True,
                "kd.workspace": False,
                "personal_tools.discuss": False,
                "reporting.workspace": False,
                "digital_office.meeting_minutes": False,
                "enterprise_ops.recruitment": False,
            },
            "unreleased_menu_xmlids": [
                "tp_kd_workspace.menu_kd",
                "mail.menu_root_discuss",
                "tp_reporting.menu_root",
                "tp_reporting.menu_plans",
                "tp_digital_office.menu_digital_office_minutes",
                "tp_enterprise_ops.menu_recruitment_pipeline",
            ],
        }
        model = self._layout_model(self.supreme_admin)
        with patch(
            "odoo.addons.tp_web_home.models.home_layout_catalog._release_info",
            return_value=fake_prod_release,
        ):
            for blocked_key in (
                "menu:tp_kd_workspace.menu_kd",
                "menu:mail.menu_root_discuss",
                "nav_section:planning:plans",
                "menu:tp_digital_office.menu_digital_office_minutes",
                "menu:tp_enterprise_ops.menu_recruitment_pipeline",
            ):
                cfg = default_home_layout_config()
                cfg["sections"][0]["items"].append({
                    "id": "item_blocked",
                    "kind": "shortcut",
                    "target_key": blocked_key,
                    "label": "",
                    "icon": "",
                    "palette": "",
                    "size": "md",
                })
                with self.assertRaises(ValidationError, msg=f"{blocked_key} must be blocked in Production"):
                    model.publish_layout(cfg, 0)

            # Released shortcut (`nav_section:hr_admin:attendance`) MUST succeed in Production
            ok_cfg = default_home_layout_config()
            ok_cfg["sections"][0]["items"].append({
                "id": "item_att_pin",
                "kind": "shortcut",
                "target_key": "nav_section:hr_admin:attendance",
                "label": "Chấm công",
                "icon": "clock",
                "palette": "attendance",
                "size": "md",
            })
            res = model.publish_layout(ok_cfg, 0)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["revision"], 1)

    # ------------------------------------------------------------------
    # C. Permission Projection & Zero Metadata Leak for Non-Editors
    # ------------------------------------------------------------------
    def test_05_non_editor_receives_filtered_layout_and_zero_restricted_metadata(self):
        cfg = self._sample_custom_config()
        pub = self._layout_model(self.supreme_admin).publish_layout(cfg, 0)
        self.assertEqual(pub["status"], "ok")

        # Employee loads published layout
        emp_res = self._layout_model(self.employee).get_published_layout()
        self.assertEqual(emp_res["revision"], 1)
        self.assertFalse(emp_res["can_edit"])

        items = emp_res["layout"]["sections"][0]["items"]
        item_ids = [it["id"] for it in items]

        # Admin-only folder `fld_admin_only` MUST NOT appear at all for employee!
        self.assertNotIn("fld_admin_only", item_ids)
        self.assertIn("fld_ops", item_ids)

        # Inside `fld_ops`, `base.menu_administration` MUST be stripped before reaching client!
        ops_folder = next(it for it in items if it["id"] == "fld_ops")
        child_targets = [c["target_key"] for c in ops_folder["children"]]
        self.assertNotIn("menu:base.menu_administration", child_targets)
        self.assertEqual(ops_folder["visible_count"], len(ops_folder["children"]))

        # Verify zero leak anywhere in serialized employee JSON
        serialized = str(emp_res)
        self.assertNotIn("Quản trị kỹ thuật", serialized)
        self.assertNotIn("base.menu_administration", serialized)
        self.assertNotIn("base.menu_management", serialized)

        # Role preview safely simulates employee view for admin
        preview = self._layout_model(self.supreme_admin).preview_for_role(cfg, "employee")
        preview_ids = [it["id"] for it in preview["layout"]["sections"][0]["items"]]
        self.assertNotIn("fld_admin_only", preview_ids)

    # ------------------------------------------------------------------
    # D. Draft Isolation, Concurrency, History, Restore, Reset, Dedup, Company Scope
    # ------------------------------------------------------------------
    def test_06_draft_isolation_concurrency_history_restore_and_reset(self):
        sys_a = self._layout_model(self.supreme_admin)
        sys_b = self._layout_model(self.system_admin)

        # 1. Draft does NOT affect published layout seen by employees
        draft_cfg = self._sample_custom_config()
        dres = sys_a.save_draft(draft_cfg, 0)
        self.assertEqual(dres["status"], "ok")
        emp_before = self._layout_model(self.employee).get_published_layout()
        self.assertEqual(emp_before["revision"], 0)
        self.assertFalse(emp_before["is_customized"])

        # 2. Admin A publishes v1
        p1 = sys_a.publish_layout(draft_cfg, 0, summary="Sắp xếp đợt 1")
        self.assertEqual(p1["status"], "ok")
        self.assertEqual(p1["revision"], 1)

        # 3. Company B stays completely unaffected (company-scoped!)
        self.supreme_admin.sudo().company_ids |= self.company_b
        comp_b_res = self._layout_model(self.supreme_admin, company=self.company_b).get_published_layout()
        self.assertEqual(comp_b_res["revision"], 0)
        self.assertFalse(comp_b_res["is_customized"])

        # 4. Concurrent edit conflict: Admin B tries to publish with stale expected_revision=0
        cfg_b = default_home_layout_config()
        cfg_b["sections"][0]["items"][0]["label"] = "Nhãn mới của Admin B"
        conflict = sys_b.publish_layout(cfg_b, 0)
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["current_revision"], 1)
        # Verify Admin A's v1 was NOT overwritten
        after_conflict = sys_a.get_editor_state()
        self.assertEqual(after_conflict["revision"], 1)
        self.assertEqual(after_conflict["published_config"]["sections"][0]["items"][0]["label"], "Không gian văn phòng")

        # 5. Admin B publishes cleanly on revision 1 -> v2
        p2 = sys_b.publish_layout(cfg_b, 1, summary="Đổi nhãn đợt 2")
        self.assertEqual(p2["status"], "ok")
        self.assertEqual(p2["revision"], 2)

        # 6. Identical snapshot deduplicated (no revision bloat)
        p_dup = sys_b.publish_layout(cfg_b, 2)
        self.assertEqual(p_dup["status"], "unchanged")
        self.assertEqual(p_dup["revision"], 2)

        # 7. Preview & Restore v1 creates v3 (preserving v2 in history)
        prev = sys_a.get_revision_preview(1)
        self.assertEqual(prev["revision"], 1)
        restored = sys_a.restore_revision(1, 2)
        self.assertEqual(restored["status"], "ok")
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["published_config"]["sections"][0]["items"][0]["label"], "Không gian văn phòng")

        # 8. Reset to default creates v4 (preserving v3 so admin can still undo reset)
        reset_res = sys_a.reset_to_default(3)
        self.assertEqual(reset_res["status"], "ok")
        self.assertEqual(reset_res["revision"], 4)
        self.assertEqual(len(reset_res["history"]), 4)
        self.assertEqual(reset_res["history"][0]["action_kind"], "reset")
        self.assertEqual(reset_res["history"][1]["action_kind"], "restore")

        # 9. Revision history bounded to MAX_REVISIONS_PER_COMPANY
        rev_num = 4
        for i in range(MAX_REVISIONS_PER_COMPANY + 3):
            cfg_loop = default_home_layout_config()
            cfg_loop["sections"][0]["items"][0]["label"] = f"Bản {i}"
            r = sys_a.publish_layout(cfg_loop, rev_num)
            self.assertEqual(r["status"], "ok")
            rev_num = r["revision"]
        count = self.env["tp.home.layout.revision"].sudo().search_count([("company_id", "=", self.company.id)])
        self.assertLessEqual(count, MAX_REVISIONS_PER_COMPANY)
