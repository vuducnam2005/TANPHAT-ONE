"""DB-VN-RENAME-001: drop the legacy announcement relation tables no field uses any more.

``tp_announcement_dept_rel`` / ``tp_announcement_user_rel`` were superseded by the *_target_* relations.
Dropped only when present, empty and unreferenced by ir_model_fields, foreign keys and views; otherwise
kept and logged. Shares the tp_core helper, so the rules are the same as the ops CLI.
"""
import importlib.util
import logging
import os

from odoo.modules.module import get_module_path

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    path = os.path.join(get_module_path("tp_core"), "migration_tools", "db_vn_rename.py")
    spec = importlib.util.spec_from_file_location("tp_core_db_vn_rename_legacy", path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    result = helper.drop_legacy(cr, helper.load_map(), module="tp_digital_office", log=_logger.info)
    _logger.info("DB-VN-RENAME-001 legacy relation tables: %s", result)
