"""Synthetic records for HR-ATTENDANCE-001 tests (no real names or hours).

ATT-PRUNE-001: the Excel import is gone; days are seeded the way production gets them, as a stored
device day projected onto the canonical board (``seed``).
"""
from odoo import Command
from odoo.tests import TransactionCase

from odoo.addons.tp_hr_attendance.models.attendance_common import DEFAULT_TZ, internal
from odoo.addons.tp_hr_attendance.models.enti_day import _parse_time_str
from odoo.addons.tp_organization.models.hr_employee import _ROSTER_WRITE


class AttendanceCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Explicit synthetic codes move the (non-transactional) TP code sequence: restore it after the class.
        sequence = cls.env['hr.employee']._tp_code_sequence()
        cls.cr.execute('SELECT last_value, is_called FROM ir_sequence_%03d' % sequence.id)
        cls.addClassCleanup(cls._restore_code_sequence, sequence.id, *cls.cr.fetchone())
        cls.company = cls.env['res.company'].create({'name': 'Synthetic Attendance Company'})
        cls.dept = cls.env['hr.department'].create({'name': 'Synthetic Attendance Dept', 'company_id': cls.company.id})
        cls.dept_other = cls.env['hr.department'].create({'name': 'Synthetic Attendance Other', 'company_id': cls.company.id})

        def user(login, *groups):
            return cls.env['res.users'].create({
                'name': login, 'login': login, 'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
                'group_ids': [Command.set([cls.env.ref(group).id for group in groups])],
            })

        cls.viewer = user('att001.synthetic.viewer', 'base.group_user')
        cls.colleague = user('att001.synthetic.colleague', 'base.group_user')
        cls.officer = user('att001.synthetic.officer', 'base.group_user')
        cls.manager = user('att001.synthetic.manager', 'hr.group_hr_manager')
        # Source codes are written only through the reviewed roster path (tp_organization guard).
        Employee = cls.env['hr.employee'].with_company(cls.company).with_context(_tp_roster_write=_ROSTER_WRITE)
        cls.emp_a = Employee.create({'name': 'Synthetic Người Một', 'company_id': cls.company.id, 'department_id': cls.dept.id,
                                     'tp_source_code': '991', 'tp_employee_code': 'TP991', 'user_id': cls.viewer.id})
        cls.emp_b = Employee.create({'name': 'Synthetic Người Hai', 'company_id': cls.company.id, 'department_id': cls.dept_other.id,
                                     'tp_source_code': '992', 'tp_employee_code': 'TP992', 'user_id': cls.colleague.id})

    @classmethod
    def _restore_code_sequence(cls, sequence_id, last_value, is_called):
        with cls.registry.cursor() as cr:
            cr.execute('SELECT setval(%s, %s, %s)', ['ir_sequence_%03d' % sequence_id, last_value, is_called])

    def env_for(self, user):
        return self.env(user=user, context=dict(self.env.context, allowed_company_ids=[self.company.id]))

    def seed_source(self):
        """The company's device source (one per test class company), created on first use."""
        source = self.env['tp.hr.attendance.source'].sudo().search(
            [('company_id', '=', self.company.id), ('kind', '=', 'enti_api')], limit=1)
        if not source:
            source = internal(self.env['tp.hr.attendance.source']).create({
                'name': 'Synthetic device', 'namespace': f'synthetic-device-{self.company.id}', 'kind': 'enti_api',
                'company_id': self.company.id, 'timezone': DEFAULT_TZ, 'state': 'ready', 'live_enabled': True})
        return source

    def seed(self, employee, work_date, clock_in, clock_out, late=None):
        """One device day for ``employee`` projected to the board; ``late`` = device late minutes (diMuon)."""
        source = self.seed_source()
        key = f'synthetic-{employee.id}'
        vals = {'source_id': source.id, 'key_nv': key, 'work_date': work_date, 'employee_id': employee.id}
        for text_field, moment_field, clock in (('vao_dau', 'check_in_dt', clock_in), ('ra_cuoi', 'check_out_dt', clock_out)):
            vals[text_field], vals[moment_field] = _parse_time_str(clock, work_date)
        if late is not None:
            vals['di_muon'] = late
        EntiDay = self.env['tp.hr.attendance.enti.day'].sudo()
        record = EntiDay.search([('source_id', '=', source.id), ('key_nv', '=', key), ('work_date', '=', work_date)])
        if record:
            record.write(vals)
        else:
            record = EntiDay.create(vals)
        record._tp_project_to_canonical()
        return self.day(employee, work_date)

    def day(self, employee, work_date):
        return self.env['tp.hr.attendance.day'].sudo().search([('employee_id', '=', employee.id), ('work_date', '=', work_date)])
