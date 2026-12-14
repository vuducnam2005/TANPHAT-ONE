"""DB-VN-RENAME-001: rename every mapped tp_ table to its Vietnamese name before any owner module loads.

tp_core is a dependency (direct or transitive) of every module that owns a mapped model or relation
table, so this runs before their ``_auto_init``: Odoo never sees a missing table and never creates an
empty one. Idempotent; refuses to run on conflicts or below the baseline versions recorded in the map.
"""
import importlib.util
import logging
import os

_logger = logging.getLogger(__name__)


def _helper():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "migration_tools", "db_vn_rename.py")
    spec = importlib.util.spec_from_file_location("tp_core_db_vn_rename", os.path.normpath(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def migrate(cr, version):
    if not version:
        return
    helper = _helper()
    mapping = helper.load_map()
    helper.ensure_names_safe(mapping)
    summary = helper.apply(cr, mapping, log=_logger.info)
    _logger.info(
        "DB-VN-RENAME-001: renamed=%d already=%d not_applicable=%d objects=%d metadata=%d",
        len(summary["renamed"]), len(summary["already"]), len(summary["not_applicable"]),
        summary["objects"], summary["metadata"],
    )
    problems = [p for p in helper.postcheck(cr, mapping) if not p.startswith("legacy droppable")]
    if problems:
        raise helper.RenameError("DB-VN-RENAME-001 postcheck failed: " + "; ".join(problems[:20]))
