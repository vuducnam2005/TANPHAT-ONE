"""CRM-001: release the action path of the short-lived tp_kd_workspace 20.0.1.12.0 CRM actions.

Those actions (DEV/test only, never on Production) are removed when tp_kd_workspace is upgraded;
until then their `path` would collide with the bridge action that replaces them.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE ir_act_window SET path = NULL
         WHERE id IN (SELECT res_id FROM ir_model_data
                       WHERE module = 'tp_kd_workspace' AND model = 'ir.actions.act_window'
                         AND name LIKE 'action_crm_%%')
    """)
