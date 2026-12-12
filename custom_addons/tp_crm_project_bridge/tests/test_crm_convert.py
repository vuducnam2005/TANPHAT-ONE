"""CRM-001 P2: service type, won requires a project, convert wizard, dedicated views."""
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from odoo.tools.safe_eval import safe_eval


@tagged('post_install', '-at_install')
class TestCrmConvert(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Synthetic CRM002 client', 'is_company': True})
        cls.project = cls.env['project.project'].create({'name': 'Synthetic CRM002 project', 'tp_managed': True,
            'tp_code': 'CRM002-LINK', 'company_id': cls.env.company.id, 'partner_id': cls.partner.id})
        cls.manager = new_test_user(cls.env, login='crm002_manager',
            groups='sales_team.group_sale_manager,tp_core.group_manager')
        cls.salesman = new_test_user(cls.env, login='crm002_salesman', groups='sales_team.group_sale_salesman_all_leads')

    def make(self, user=None, **extra):
        return self.env['crm.lead'].with_user(user or self.manager).create({
            'name': 'Synthetic CRM002 opportunity', 'type': 'opportunity', 'partner_id': self.partner.id, **extra})

    def wizard(self, lead, **vals):
        action = lead.action_tp_crm_open_convert()
        wizard = self.env[action['res_model']].with_user(lead.env.user).browse(action['res_id'])
        wizard.write(vals)
        return wizard

    def test_default_service_types(self):
        names = self.env['tp.crm.service.type'].search([]).mapped('name')
        for name in ('Khảo sát', 'Thiết kế', 'Thẩm tra', 'Giám sát', 'Tư vấn QLDA'):
            self.assertIn(name, names)
        with self.assertRaises(AccessError):
            self.env['tp.crm.service.type'].with_user(self.salesman).create({'name': 'Synthetic forged type'})

    def test_won_requires_project(self):
        lead = self.make()
        won = self.env['crm.stage'].search([('is_won', '=', True)], limit=1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            lead.write({'stage_id': won.id})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            lead.action_set_won()

    def test_convert_link_existing_project(self):
        lead = self.make(tp_service_type_id=self.env.ref('tp_crm_project_bridge.service_type_design').id)
        wizard = self.wizard(lead, mode='link', project_id=self.project.id)
        self.assertTrue(wizard.can_create)
        wizard.action_confirm()
        self.assertEqual(lead.tp_project_id, self.project)
        self.assertEqual(lead.won_status, 'won')
        self.assertTrue(lead.stage_id.is_won)

    def test_convert_create_project_needs_rights(self):
        lead = self.make()
        self.wizard(lead, mode='create', code='crm002-new', name='Synthetic CRM002 new').action_confirm()
        self.assertEqual(lead.tp_project_id.tp_code, 'CRM002-NEW')
        self.assertEqual(lead.tp_project_id.partner_id, self.partner)
        other = self.make(self.salesman)
        wizard = self.wizard(other, mode='create', code='CRM002-FORGED', name='Forged')
        self.assertFalse(wizard.can_create)
        with self.assertRaises(AccessError):
            wizard.action_confirm()
        self.assertFalse(other.tp_project_id)

    def test_convert_requires_customer_and_pending(self):
        lead = self.make(partner_id=False)
        with self.assertRaises(UserError):
            lead.action_tp_crm_open_convert()
        lead.partner_id = self.partner
        lead.action_set_lost()
        with self.assertRaises(UserError):
            lead.action_tp_crm_open_convert()

    def test_pipeline_views(self):
        action = self.env.ref('tp_crm_project_bridge.action_crm_pipeline')
        views = dict((v.view_mode, v.view_id) for v in action.view_ids)
        form = self.env['crm.lead'].with_user(self.manager).get_view(views['form'].id, 'form')['arch']
        self.assertIn('action_tp_crm_open_convert', form)
        self.assertIn('tp_service_type_id', form)
        kanban = self.env['crm.lead'].with_user(self.manager).get_view(views['kanban'].id, 'kanban')['arch']
        self.assertIn('crm_pipeline_quick_create', kanban)
        self.assertIn('expected_revenue', kanban)
        lst = self.env['crm.lead'].with_user(self.manager).get_view(views['list'].id, 'list')['arch']
        self.assertNotIn('name="probability"', lst)


@tagged('post_install', '-at_install')
class TestCrmReports(TransactionCase):
    """CRM-001 P3: report figures match an independent SQL count; reports are manager-only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Synthetic CRM003 client', 'is_company': True})
        cls.manager = new_test_user(cls.env, login='crm003_manager',
            groups='sales_team.group_sale_manager,tp_core.group_manager')
        cls.reason = cls.env['crm.lost.reason'].create({'name': 'Synthetic CRM003 giá cao'})
        Lead = cls.env['crm.lead'].with_user(cls.manager)
        cls.leads = Lead.create([{'name': f'Synthetic CRM003 {i}', 'type': 'opportunity', 'partner_id': cls.partner.id,
            'expected_revenue': 1000 * (i + 1)} for i in range(4)])
        for i, lead in enumerate(cls.leads[:2]):
            project = cls.env['project.project'].create({'name': f'Synthetic CRM003 P{i}', 'tp_managed': True,
                'tp_code': f'CRM003-{i}', 'company_id': cls.env.company.id, 'partner_id': cls.partner.id})
            lead._tp_crm_mark_won(project)
        cls.leads[2].action_set_lost(lost_reason_id=cls.reason.id)

    def read_group(self, xmlid, groupby, aggregates):
        action = self.env.ref(xmlid)
        domain = safe_eval(action.domain) + [("id", "in", self.leads.ids)]
        return self.env['crm.lead'].with_user(self.manager).with_context(active_test=False)._read_group(
            domain, groupby, aggregates)

    def test_win_rate_matches_sql(self):
        rows = self.read_group('tp_crm_project_bridge.action_crm_report_result', [], ['__count', 'tp_win_rate:avg'])
        self.env.cr.execute("""SELECT count(*), avg(CASE WHEN won_status = 'won' THEN 100.0 ELSE 0 END)
            FROM crm_lead WHERE id IN %s AND won_status IN ('won', 'lost')""", [tuple(self.leads.ids)])
        count, rate = self.env.cr.fetchone()
        self.assertEqual(rows[0][0], count)
        self.assertEqual(count, 3)
        self.assertAlmostEqual(rows[0][1], float(rate), places=2)
        self.assertAlmostEqual(rows[0][1], 200 / 3, places=2)

    def test_funnel_and_lost_match_sql(self):
        rows = self.read_group('tp_crm_project_bridge.action_crm_report_pipeline', [], ['__count', 'expected_revenue:sum'])
        self.assertEqual(rows[0][0], 4)  # the action has no won/lost restriction; the default filter adds it
        lost = self.read_group('tp_crm_project_bridge.action_crm_report_lost', ['lost_reason_id'], ['__count'])
        self.assertEqual([(reason, count) for reason, count in lost], [(self.reason, 1)])

    def test_reports_are_manager_only(self):
        staff = new_test_user(self.env, login='crm003_user', groups='sales_team.group_sale_salesman_all_leads')
        for xmlid in ('action_crm_report_pipeline', 'action_crm_report_result', 'action_crm_report_lost'):
            action = self.env.ref('tp_crm_project_bridge.' + xmlid)
            self.assertEqual(action.group_ids, self.env.ref('sales_team.group_sale_manager'))
            self.assertFalse(action.group_ids & staff.all_group_ids)
        report = self.env.ref('crm.crm_menu_report')
        self.assertFalse(self.env['ir.ui.menu'].with_user(staff).search([('id', '=', report.id)])._filter_visible_menus())
