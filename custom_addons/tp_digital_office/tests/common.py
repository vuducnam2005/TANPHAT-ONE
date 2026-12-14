from odoo.addons.tp_organization.models.code_format import (
    CODE_MAX,
    CODE_MIN,
    code_aliases,
    format_code,
)


def free_employee_code(env):
    """Return one unused, never-retired TPnnn code for a synthetic test employee.

    Shared test databases can reach TP999; taking a free gap keeps the fixtures
    independent of the sequence high-water mark (same rule as tp_admin_delegation).
    """
    employee_model = env['hr.employee'].sudo().with_context(active_test=False)
    candidates = list(range(max(CODE_MIN, 100), CODE_MAX + 1)) + list(range(CODE_MIN, min(100, CODE_MAX + 1)))
    for num in candidates:
        code = format_code(num)
        aliases = tuple(code_aliases(code))
        if employee_model.search_count([('tp_employee_code', 'in', aliases)]):
            continue
        env.cr.execute(
            'SELECT 1 FROM tp_nhat_ky_ho_so_nhan_vien WHERE employee_code IN %s OR new_code IN %s LIMIT 1',
            [aliases, aliases],
        )
        if env.cr.fetchone() or employee_model._tp_code_retired(code):
            continue
        return code
    msg = 'No free employee code in TP001..TP999 for test setup.'
    raise AssertionError(msg)
