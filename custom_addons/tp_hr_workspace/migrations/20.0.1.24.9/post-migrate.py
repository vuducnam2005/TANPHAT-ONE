# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""DB-SLIM-001: drop the two tables left behind by the removed reason-only delete wizard.

The model ``tp.hr.employee.delete.wizard`` was removed from the source (HR-DELETE-010) but
Odoo does not drop tables of a model that disappears from a still-installed module.
Only these two fixed tables are dropped, link table first, without CASCADE, and only
while no registry model, ir.model row or XML ID still claims them.
"""
import logging

_logger = logging.getLogger(__name__)

MODEL = "tp.hr.employee.delete.wizard"
TABLES = ("hr_employee_tp_hr_employee_delete_wizard_rel", "tp_hr_employee_delete_wizard")


def migrate(cr, version):
    if not version:
        return
    cr.execute("SELECT count(*) FROM ir_model WHERE model = %s", (MODEL,))
    in_ir_model = cr.fetchone()[0]
    cr.execute("SELECT count(*) FROM ir_model_data WHERE model = %s", (MODEL,))
    in_imd = cr.fetchone()[0]
    if in_ir_model or in_imd:
        _logger.warning("DB-SLIM-001: %s still registered (ir_model=%s, imd=%s); tables kept", MODEL, in_ir_model, in_imd)
        return
    for table in TABLES:
        cr.execute("SELECT to_regclass(%s)", (table,))
        if cr.fetchone()[0] is None:
            continue
        cr.execute("SELECT count(*) FROM %s" % table)  # fixed identifier from TABLES
        rows = cr.fetchone()[0]
        cr.execute("DROP TABLE %s" % table)  # no CASCADE: fails loudly if anything else depends on it
        _logger.info("DB-SLIM-001: dropped orphan table %s (%s rows)", table, rows)
