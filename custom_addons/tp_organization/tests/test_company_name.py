"""TPD-COMPANY-NAME-001: one canonical company name, edited from Tổ chức, separate from location and address."""
import json
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

from odoo.addons.tp_organization.models.work_location import COMPANY_NAME_AUDIT_KEY


@tagged('post_install', '-at_install', 'tp_company_name')
class TestCompanyName(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env['res.company'].create({'name': 'Synthetic Name Co A', 'vat': 'SYN-A-0001'})
        cls.company_b = cls.env['res.company'].create({'name': 'Synthetic Name Co B'})

        def user(login, companies, *groups):
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'company_id': companies[0].id,
                'company_ids': [Command.set([c.id for c in companies])],
                'group_ids': [Command.set([cls.env.ref(g).id for g in groups])],
            })

        cls.hr_a = user('syn.name.hr.a', [cls.company_a], 'hr.group_hr_manager')
        cls.staff_a = user('syn.name.staff.a', [cls.company_a], 'base.group_user')
        cls.both = user('syn.name.staff.both', [cls.company_a, cls.company_b], 'base.group_user')
        cls.location = cls.env['hr.work.location'].create({
            'name': 'Synthetic Văn phòng chính', 'company_id': cls.company_a.id, 'location_type': 'office',
            'tp_specific_address': 'Synthetic Hà Đông'})

    def as_user(self, user, company):
        return self.env(user=user, context=dict(self.env.context, allowed_company_ids=[company.id]))

    def test_hr_renames_own_company_from_organization_and_ids_stay(self):
        partner, vat = self.company_a.partner_id, self.company_a.vat
        sent = []
        with patch.object(type(self.env['bus.bus']), '_sendone',
                          lambda _bus, target, kind, payload: sent.append((target, kind, payload))):
            res = self.as_user(self.hr_a, self.company_a)['res.company'].tp_update_company_name(
                self.company_a.id, '  Công ty   Synthetic   Mới ')
        self.assertEqual(res, {'company_id': self.company_a.id, 'name': 'Công ty Synthetic Mới'})
        self.assertEqual(self.company_a.name, 'Công ty Synthetic Mới')
        self.assertEqual((self.company_a.partner_id, self.company_a.vat), (partner, vat))
        self.assertEqual(self.location.name, 'Synthetic Văn phòng chính')
        self.assertEqual(self.location.tp_specific_address, 'Synthetic Hà Đông')
        names = {payload['name'] for _t, kind, payload in sent if kind == 'tp_organization/work_info_updated'}
        self.assertEqual(names, {'Công ty Synthetic Mới'})
        # Every internal user of that company is told (session switcher + screens), nobody outside it.
        told = {target.id for target, kind, _p in sent if kind == 'tp_organization/work_info_updated'}
        self.assertTrue({self.hr_a.id, self.staff_a.id, self.both.id} <= told)
        # The same name from the work-location form (Tổ chức > Nơi làm việc).
        loc = self.as_user(self.hr_a, self.company_a)['hr.work.location'].browse(self.location.id)
        self.assertEqual(loc.tp_company_name, 'Công ty Synthetic Mới')
        loc.write({'tp_company_name': 'Công ty Synthetic Mới Hơn'})
        self.assertEqual(self.company_a.name, 'Công ty Synthetic Mới Hơn')

    def test_employee_and_other_company_are_refused(self):
        with self.assertRaises(AccessError):
            self.as_user(self.staff_a, self.company_a)['res.company'].tp_update_company_name(self.company_a.id, 'Hack')
        with self.assertRaises(AccessError):
            self.as_user(self.both, self.company_b)['res.company'].tp_update_company_name(self.company_b.id, 'Hack')
        # An HR manager of company A cannot rename company B (not in the session's companies).
        with self.assertRaises(AccessError):
            self.as_user(self.hr_a, self.company_a)['res.company'].tp_update_company_name(self.company_b.id, 'Hack')
        with self.assertRaises(AccessError):
            loc = self.as_user(self.staff_a, self.company_a)['hr.work.location'].browse(self.location.id)
            loc.write({'tp_company_name': 'Hack'})
        with self.assertRaises(ValidationError):
            self.as_user(self.hr_a, self.company_a)['res.company'].tp_update_company_name(self.company_a.id, '   ')
        self.assertEqual((self.company_a.name, self.company_b.name), ('Synthetic Name Co A', 'Synthetic Name Co B'))

    def test_migration_takes_declared_name_once_and_keeps_addresses(self):
        Param = self.env['ir.config_parameter'].sudo()
        Param.set_str(COMPANY_NAME_AUDIT_KEY, False)
        self.company_a.write({'tp_shared_work_address': 'Công ty cổ phần Synthetic Tấn'})
        self.company_b.write({'tp_shared_work_address': 'Số 1 Đường Synthetic, Hà Nội'})
        moved = self.env['res.company']._tp_migrate_company_name_from_shared()
        self.assertIn(self.company_a.id, moved)
        self.assertNotIn(self.company_b.id, moved)
        self.assertEqual((self.company_a.name, self.company_a.tp_shared_work_address), ('Công ty cổ phần Synthetic Tấn', False))
        self.assertEqual((self.company_b.name, self.company_b.tp_shared_work_address),
                         ('Synthetic Name Co B', 'Số 1 Đường Synthetic, Hà Nội'))
        audit = json.loads(Param.get_str(COMPANY_NAME_AUDIT_KEY))
        self.assertEqual(audit[str(self.company_a.id)]['name'], 'Synthetic Name Co A')
        # Second run: nothing left to move, the audit keeps the first values.
        self.assertNotIn(self.company_a.id, self.env['res.company']._tp_migrate_company_name_from_shared())
        self.assertEqual(self.company_a.name, 'Công ty cổ phần Synthetic Tấn')
        self.assertEqual(json.loads(Param.get_str(COMPANY_NAME_AUDIT_KEY)), audit)
