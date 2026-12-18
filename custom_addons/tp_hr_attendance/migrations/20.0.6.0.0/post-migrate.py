"""Post-migration for tp_hr_attendance 20.0.6.0.0: retire ENTI live sync & initialize face profiles."""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})

    # 1. Disable legacy ENTI cloud sync cron cleanly (never drops historical attendance).
    cron = env.ref("tp_hr_attendance.ir_cron_enti_attendance_sync", raise_if_not_found=False)
    if cron:
        cron.sudo().write({
            "active": False,
            "name": "Đồng bộ chấm công tự động (ENTI cũ — đã ngừng)",
        })

    # 2. Mark legacy ENTI sources as retired historical sources (NEVER unlink — preserves historical FK links!).
    cr.execute("""
        UPDATE tp_nguon_cham_cong
           SET live_enabled = false,
               state = 'retired',
               credential_ref = NULL
         WHERE kind = 'enti_api'
    """)

    # 3. Fix any ASCII-corrupted UTF-8 display name on direct SenseFace gateway source.
    cr.execute("""
        UPDATE tp_nguon_cham_cong
           SET name = 'Máy chấm công trực tiếp (SenseFace 7B)'
         WHERE kind = 'device_gateway'
           AND name LIKE '%?%'
    """)

    # 4. Purge residual ENTI credentials from ir_config_parameter (keep non-secret history intact).
    cr.execute("""
        DELETE FROM ir_config_parameter
         WHERE key IN (
             'tp_hr_attendance.enti_phone',
             'tp_hr_attendance.enti_password',
             'tp_hr_attendance.enti_app_key',
             'tp_hr_attendance.enti_token',
             'tp_hr_attendance.enti_secret'
         )
    """)

    # 5. Clean up retired ENTI wizard/image menu & action metadata if still present.
    retired_xmlids = (
        "menu_enti_config",
        "menu_admin_enti_images",
        "action_enti_config",
        "action_enti_employee_images",
        "enti_config_wizard_view",
        "enti_employee_image_list",
        "enti_employee_image_form",
        "enti_employee_image_search",
        "access_att_enti_wizard_manager",
        "access_att_enti_wizard_admin",
        "rule_att_enti_wizard_own",
    )
    for xmlid in retired_xmlids:
        rec = env.ref(f"tp_hr_attendance.{xmlid}", raise_if_not_found=False)
        if rec:
            try:
                rec.sudo().unlink()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("Could not unlink retired XMLID %s: %s", xmlid, exc)

    # Remove obsolete transient wizard model entry if present.
    wiz_model = env["ir.model"].sudo().search([("model", "=", "tp.hr.attendance.enti.config.wizard")], limit=1)
    if wiz_model:
        try:
            env["ir.access"].sudo().search([("model_id", "=", wiz_model.id)]).unlink()
            env["ir.ui.view"].sudo().search([("model", "=", "tp.hr.attendance.enti.config.wizard")]).unlink()
            wiz_model.unlink()
        except Exception as exc:  # noqa: BLE001
            _logger.warning("Deferred cleanup of retired wizard model: %s", exc)

    # 6. Pre-populate initial unverified face profiles for existing mapped employees on device_gateway sources.
    if "tp.hr.attendance.face.profile" in env:
        env["tp.hr.attendance.face.profile"].sudo()._tp_ensure_profiles_for_gateway_sources()

    _logger.info("tp_hr_attendance 20.0.6.0.0 migration completed: ENTI retired, historical data preserved.")
