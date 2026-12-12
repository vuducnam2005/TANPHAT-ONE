"""CRM-001 P1: native CRM app trimmed to the TPD pre-project pipeline.

Menu structure lives in ``views/crm_pipeline.xml``. Labels of the reused native
records are written here for every installed language, because the CRM module
already ships Vietnamese translations that an en_US-only XML value would not
replace. Nothing is deleted: hidden menus are archived and can be re-activated.
"""
from odoo import api, models

# Native CRM menus reused by CRM-001, with their TPD label (re-applied on every upgrade).
MENU_LABELS = {
    "crm.menu_crm_opportunities": "Cơ hội",
    "crm.res_partner_menu_customer": "Khách hàng",
    "crm.crm_lead_menu_my_activities": "Hoạt động",
    "crm.crm_menu_report": "Báo cáo",
    "crm.crm_opportunity_report_menu": "Phễu cơ hội",
    "crm.crm_menu_config": "Cấu hình",
    "crm.crm_config_settings_menu": "Cài đặt",
    "crm.menu_crm_lead_stage_act": "Giai đoạn",
    "crm.menu_crm_lead_categ": "Thẻ",
    "crm.menu_crm_lost_reason": "Lý do thua",
    "crm.crm_team_config": "Đội kinh doanh",
    "crm.crm_team_member_config": "Thành viên đội",
}

# One-time rename of the four default stages (CRM-001 checked 0 opportunities on DEV and Production).
STAGE_LABELS = {
    "crm.stage_lead1": "Tiếp cận",
    "crm.stage_lead2": "Tìm hiểu nhu cầu",
    "crm.stage_lead3": "Gửi đề xuất",
    "crm.stage_lead4": "Thắng",
}
# Added between "Gửi đề xuất" (3) and the won stage (70).
NEW_STAGE = {"name": "Chờ quyết định", "sequence": 4}


class CrmLeadPipelineSetup(models.Model):
    _inherit = "crm.lead"

    @api.model
    def _tp_crm_langs(self):
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        return langs or ["en_US"]

    @api.model
    def _tp_crm_write_label(self, record, label):
        for lang in self._tp_crm_langs():
            record.with_context(lang=lang).write({"name": label})

    @api.model
    def _tp_crm_apply_menus(self):
        """Called from data XML on every install/upgrade of tp_crm_project_bridge."""
        for xmlid, label in MENU_LABELS.items():
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu:
                self._tp_crm_write_label(menu.sudo(), label)
        return True

    @api.model
    def _tp_crm_initial_setup(self):
        """One-time setup (migration 20.0.1.1.0): stages and outbound enrichment off.

        Stages are only renamed while no opportunity exists, so an unexpected live
        pipeline is never relabelled silently.
        """
        env = self.env
        env["ir.config_parameter"].sudo().set_str("crm.iap.lead.enrich.setting", "manual")
        env["ir.config_parameter"].sudo().set_bool("crm.lead_mining_in_pipeline", False)
        if env["crm.lead"].sudo().with_context(active_test=False).search_count([]):
            return False
        Stage = env["crm.stage"].sudo()
        for xmlid, label in STAGE_LABELS.items():
            stage = env.ref(xmlid, raise_if_not_found=False)
            if stage:
                self._tp_crm_write_label(stage, label)
        if not Stage.search([("sequence", "=", NEW_STAGE["sequence"]), ("is_won", "=", False)], limit=1):
            stage = Stage.create({"name": NEW_STAGE["name"], "sequence": NEW_STAGE["sequence"]})
            self._tp_crm_write_label(stage, NEW_STAGE["name"])
        return True
