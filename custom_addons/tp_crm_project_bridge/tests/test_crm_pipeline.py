"""CRM-001 P1: trimmed CRM app (menus, actions, one-time setup); menus archived by CRM-002."""
from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from ..models.crm_pipeline import MENU_LABELS

HIDDEN = (
    'crm.crm_menu_sales', 'crm.sales_team_menu_team_pipeline', 'crm.crm_menu_leads', 'crm.menu_import_crm',
    'crm.crm_menu_forecast', 'crm.crm_opportunity_report_menu_lead', 'crm.crm_activity_report_menu',
    'crm.menu_crm_config_opportunity', 'crm.menu_crm_config_lead', 'crm.crm_team_menu_config_activities',
    'crm.crm_recurring_plan_menu_config',
)
# Archived by CRM-002 (formerly the CRM-001 top bar, reports and configuration).
PIPELINE_MENUS = (
    'crm.menu_crm_opportunities', 'crm.res_partner_menu_customer', 'crm.crm_lead_menu_my_activities',
    'crm.crm_menu_report', 'crm.crm_opportunity_report_menu', 'crm.crm_menu_config',
    'crm.menu_crm_lead_stage_act', 'crm.menu_crm_lead_categ', 'crm.menu_crm_lost_reason',
    'crm.crm_team_config', 'crm.crm_team_member_config', 'crm.crm_config_settings_menu',
    'tp_crm_project_bridge.menu_crm_service_types', 'tp_crm_project_bridge.menu_crm_report_result',
    'tp_crm_project_bridge.menu_crm_report_lost',
)
ACTIONS = ('action_crm_pipeline', 'action_crm_activities', 'action_crm_customers', 'action_crm_report_pipeline')


@tagged('post_install', '-at_install')
class TestCrmPipeline(TransactionCase):

    def visible_children(self, user, parent_xmlid):
        root = self.env.ref(parent_xmlid)
        menus = self.env['ir.ui.menu'].with_user(user).search([('parent_id', '=', root.id)])
        return menus._filter_visible_menus().sorted('sequence')

    def test_pipeline_menus_are_archived_by_crm002(self):
        # CRM-002 (12/12/2026): the app is "Khách hàng & Đối tác" (tp_partner); the CRM-001 pipeline
        # menus are archived where they are defined. Records stay so the rollback only re-activates them.
        admin = self.env.ref('base.user_admin')
        visible = set()
        for parent in ('crm.crm_menu_root', 'crm.crm_menu_report', 'crm.crm_menu_config'):
            visible |= set(self.visible_children(admin, parent).mapped(lambda m: m.get_external_id().get(m.id, '')))
        for xmlid in PIPELINE_MENUS:
            self.assertFalse(self.env.ref(xmlid).active, xmlid)
            self.assertNotIn(xmlid, visible)

    def test_hidden_menus_are_archived_not_deleted(self):
        for xmlid in HIDDEN:
            menu = self.env.ref(xmlid)
            self.assertFalse(menu.active, xmlid)

    def test_actions_drop_lead_generation_and_team_switcher(self):
        for name in ACTIONS:
            action = self.env.ref('tp_crm_project_bridge.' + name)
            context = safe_eval(action.context or '{}', {'uid': self.env.uid})
            self.assertFalse(context.get('show_lead_gen_button'), name)
            self.assertFalse(context.get('show_team_switcher'), name)
        pipeline = self.env.ref('tp_crm_project_bridge.action_crm_pipeline')
        self.assertEqual(pipeline.view_mode, 'kanban,list,activity,form')
        self.assertEqual(self.env.ref('crm.menu_crm_opportunities').action, pipeline)

    def test_labels_are_vietnamese_in_every_installed_language(self):
        self.env['crm.lead']._tp_crm_apply_menus()
        for code, _name in self.env['res.lang'].get_installed():
            for xmlid, label in MENU_LABELS.items():
                self.assertEqual(self.env.ref(xmlid).with_context(lang=code).name, label, (code, xmlid))

    def test_initial_setup_renames_empty_pipeline_and_disables_enrichment(self):
        self.env['crm.lead'].with_context(active_test=False).search([]).unlink()
        params = self.env['ir.config_parameter'].sudo()
        params.set_str('crm.iap.lead.enrich.setting', 'auto')
        self.assertTrue(self.env['crm.lead']._tp_crm_initial_setup())
        self.assertEqual(params.get_str('crm.iap.lead.enrich.setting'), 'manual')
        stages = self.env['crm.stage'].search([], order='sequence').mapped('name')
        for name in ('Tiếp cận', 'Tìm hiểu nhu cầu', 'Gửi đề xuất', 'Chờ quyết định', 'Thắng'):
            self.assertIn(name, stages)
        self.assertEqual(stages.count('Chờ quyết định'), 1)
        self.env['crm.lead']._tp_crm_initial_setup()  # idempotent
        self.assertEqual(self.env['crm.stage'].search_count([('name', '=', 'Chờ quyết định')]), 1)

    def test_initial_setup_keeps_stage_names_when_pipeline_has_data(self):
        stage = self.env.ref('crm.stage_lead1')
        stage.name = 'Tên do người dùng đặt'
        self.env['crm.lead'].create({'name': 'CRM001 synthetic', 'type': 'opportunity'})
        self.assertFalse(self.env['crm.lead']._tp_crm_initial_setup())
        self.assertEqual(stage.name, 'Tên do người dùng đặt')
