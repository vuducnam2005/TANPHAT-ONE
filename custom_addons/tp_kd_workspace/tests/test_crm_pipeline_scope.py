"""CRM-001 P2: KH-KD staff use the CRM pipeline — team-wide read, owner-only edit, no money."""
from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user

STAFF = 'tp_kd_workspace.group_scoped_staff'


@tagged('post_install', '-at_install')
class TestCrmPipelineScope(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        cls.department = cls.env['hr.department'].create({'name': 'Synthetic CRM002 KD', 'company_id': company.id})
        cls.partner = cls.env['res.partner'].create({'name': 'Synthetic CRM002 KD client', 'is_company': True})
        cls.alice = new_test_user(cls.env, login='crm002_alice', groups=STAFF)
        cls.bob = new_test_user(cls.env, login='crm002_bob', groups=STAFF)
        cls.outsider = new_test_user(cls.env, login='crm002_outsider', groups=STAFF)
        cls.head = new_test_user(cls.env, login='crm002_head', groups=STAFF)
        # Explicit unused codes: the allocator issues max+1 and long-lived test databases reach TP999.
        cls.env.cr.execute("""SELECT n FROM generate_series(1, 999) n WHERE 'TP' || lpad(n::text, 3, '0') NOT IN (
            SELECT tp_employee_code FROM hr_employee WHERE tp_employee_code IS NOT NULL
            UNION SELECT employee_code FROM tp_nhat_ky_ho_so_nhan_vien WHERE employee_code IS NOT NULL
            UNION SELECT new_code FROM tp_nhat_ky_ho_so_nhan_vien WHERE new_code IS NOT NULL) ORDER BY n LIMIT 3""")
        codes = ['TP%03d' % row[0] for row in cls.env.cr.fetchall()]
        for user, code in zip((cls.alice, cls.bob, cls.head), codes):
            cls.env['hr.employee'].create({'name': user.name, 'user_id': user.id, 'company_id': company.id,
                'department_id': cls.department.id, 'tp_employee_code': code})
        cls.env['tp.kd.department.role'].create({'user_id': cls.head.id, 'company_id': company.id,
            'department_id': cls.department.id, 'reason': 'Synthetic CRM002 HEAD'})
        # The outsider is on the team but not an employee of the department: membership alone grants nothing.
        cls.team = cls.env['crm.team'].create({'name': 'Synthetic CRM002 team', 'company_id': company.id,
            'kd_department_id': cls.department.id,
            'member_ids': [Command.set((cls.alice | cls.bob | cls.outsider | cls.head).ids)]})
        cls.stages = cls.env['crm.stage'].search([('is_won', '=', False)], order='sequence', limit=2)

    def make(self, user, **extra):
        return self.env['crm.lead'].with_user(user).create({'name': 'Synthetic CRM002 KD opportunity',
            'type': 'opportunity', 'team_id': self.team.id, 'partner_id': self.partner.id, **extra})

    def test_team_reads_owner_edits(self):
        lead = self.make(self.alice)
        self.assertEqual(lead.user_id, self.alice)
        self.assertIn(lead.id, self.env['crm.lead'].with_user(self.bob).search([]).ids)
        self.assertNotIn(lead.id, self.env['crm.lead'].with_user(self.outsider).search([]).ids)
        self.env.cr.flush()
        messages = self.env['mail.message'].sudo()
        before = messages.search_count([('model', '=', 'crm.lead'), ('res_id', '=', lead.id)])
        lead.write({'stage_id': self.stages[1].id, 'priority': '2',
            'tp_service_type_id': self.env.ref('tp_crm_project_bridge.service_type_survey').id})
        self.env.cr.flush()  # runs the stage tracking (precommit) as the owner
        self.assertGreater(messages.search_count([('model', '=', 'crm.lead'), ('res_id', '=', lead.id)]), before)
        with self.assertRaises(AccessError):
            lead.with_user(self.bob).write({'stage_id': self.stages[0].id})
        with self.assertRaises(AccessError):
            lead.write({'user_id': self.bob.id})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self.make(self.outsider)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self.make(self.alice, user_id=self.bob.id)

    def test_quick_create_in_stage_column(self):
        lead = self.env['crm.lead'].with_user(self.alice).with_context(
            default_type='opportunity', default_stage_id=self.stages[1].id, default_team_id=self.team.id,
        ).create({'name': 'Synthetic CRM002 quick', 'partner_id': self.partner.id, 'activity_ids': [],
                  'lead_properties': [], 'lost_reason_id': False, 'utm_reference': False,
                  'email_from': False, 'phone': False, 'priority': '0', 'contact_name': 'Synthetic',
                  'country_id': False, 'state_id': False, 'city': False, 'street': False, 'street2': False,
                  'zip': False, 'website': False, 'function': False, 'partner_name': False,
                  'tp_service_type_id': self.env.ref('tp_crm_project_bridge.service_type_design').id})
        self.assertEqual(lead.stage_id, self.stages[1])

    def test_mark_lost_owner_only(self):
        lead = self.make(self.alice)
        reason = self.env['crm.lost.reason'].search([], limit=1) or self.env['crm.lost.reason'].create({'name': 'Synthetic'})
        with self.assertRaises(AccessError):
            self.env['crm.lead.lost'].with_user(self.bob).create({
                'lead_ids': [Command.set(lead.ids)], 'lost_reason_id': reason.id}).action_lost_reason_apply()
        self.env['crm.lead.lost'].with_user(self.alice).create({
            'lead_ids': [Command.set(lead.ids)], 'lost_reason_id': reason.id}).action_lost_reason_apply()
        self.env.cr.flush()
        self.assertFalse(lead.sudo().active)
        self.assertEqual(lead.sudo().won_status, 'lost')
        self.assertEqual(lead.sudo().lost_reason_id, reason)
        with self.assertRaises(AccessError):
            lead.with_user(self.bob).action_restore()
        lead.action_restore()
        self.assertTrue(lead.sudo().active)
        self.assertEqual(lead.sudo().won_status, 'pending')

    def test_reminder_filters(self):
        lead = self.make(self.alice, date_deadline='2000-01-01')
        crm = self.env['crm.lead'].with_user(self.bob)
        self.assertIn(lead.id, crm.search([('activity_ids', '=', False), ('won_status', '=', 'pending')]).ids)
        self.assertIn(lead.id, crm.search([('date_deadline', '<', fields.Date.today()), ('won_status', '=', 'pending')]).ids)

    def test_won_and_convert(self):
        lead = self.make(self.alice)
        won = self.env['crm.stage'].search([('is_won', '=', True)], limit=1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            lead.write({'stage_id': won.id})
        with self.assertRaises(AccessError):
            lead.with_user(self.bob).action_tp_crm_open_convert()
        action = lead.action_tp_crm_open_convert()
        wizard = self.env[action['res_model']].with_user(self.alice).browse(action['res_id'])
        self.assertFalse(wizard.can_create)
        wizard.write({'mode': 'create', 'code': 'CRM002-STAFF', 'name': 'Forged'})
        with self.assertRaises(AccessError):
            wizard.action_confirm()
        # The department HEAD can open a project for a team opportunity through the audited command.
        action = lead.with_user(self.head).action_tp_crm_open_convert()
        wizard = self.env[action['res_model']].with_user(self.head).browse(action['res_id'])
        self.assertTrue(wizard.can_create)
        wizard.write({'mode': 'create', 'code': 'crm002-head', 'name': 'Synthetic CRM002 HEAD project'})
        wizard.action_confirm()
        lead.invalidate_recordset()
        project = lead.sudo().tp_project_id
        self.assertEqual(project.tp_code, 'CRM002-HEAD')
        self.assertEqual(project.tp_department_id, self.department)
        self.assertEqual(lead.sudo().won_status, 'won')
        self.assertTrue(self.env['tp.kd.head.event'].sudo().search_count([('project_id', '=', project.id)]))

    def test_crm_views_never_load_money_for_staff(self):
        action = self.env.ref('tp_crm_project_bridge.action_crm_pipeline')
        views = {v.view_mode: v.view_id for v in action.view_ids}
        views['quick'] = self.env.ref('tp_crm_project_bridge.crm_pipeline_quick_create')
        for mode, view in views.items():
            view_type = 'form' if mode == 'quick' else mode
            arch = self.env['crm.lead'].with_user(self.alice).get_view(view.id, view_type)['arch']
            for name in ('expected_revenue', 'recurring_revenue_monthly', 'prorated_revenue'):
                self.assertNotIn(name, arch, f'{mode} view loads {name} for KH-KD staff')
        lead = self.make(self.alice)
        kanban = self.env['crm.lead'].with_user(self.alice)
        fields = kanban.get_views([(views['kanban'].id, 'kanban')])['models']['crm.lead']['fields']
        kanban.web_search_read([('id', '=', lead.id)], {name: {} for name in fields
            if kanban._fields[name].type not in ('one2many', 'many2many', 'properties')})
        kanban.web_read_group([('type', '=', 'opportunity')], ['stage_id'], ['__count'])

    def test_staff_menus(self):
        root = self.env.ref('crm.crm_menu_root')
        menus = self.env['ir.ui.menu'].with_user(self.alice)
        self.assertIn(root.id, menus.search([('id', '=', root.id)])._filter_visible_menus().ids)
        visible = menus.search([('parent_id', '=', root.id)])._filter_visible_menus()
        names = set(visible.mapped(lambda m: m.get_external_id()[m.id]))
        # CRM-002: the pipeline menus are archived; the app now opens "Khách hàng & Đối tác" (tp_partner).
        self.assertFalse(names & {'crm.menu_crm_opportunities', 'crm.res_partner_menu_customer',
            'crm.crm_lead_menu_my_activities'})
