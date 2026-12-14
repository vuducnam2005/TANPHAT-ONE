"""DB-VN-RENAME-001 guard: never let Odoo create an empty table under a new name while data is still
in the old table (e.g. code upgraded with ``-u <module>`` before ``tp_core`` ran its migration)."""
import functools
import importlib.util
import os

from odoo import models
from odoo.tools import sql

_MAP_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migration_tools",
                         "db_vn_rename.py")


@functools.cache
def _new_to_old():
    spec = importlib.util.spec_from_file_location("tp_core_db_vn_rename_guard", _MAP_FILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {t["new"]: t["old"] for t in mod.load_map()["tables"]}


class Base(models.AbstractModel):
    _inherit = "base"

    def _auto_init(self):
        mapping = _new_to_old()
        cr = self.env.cr
        names = [self._table] + [f.relation for f in self._fields.values()
                                 if f.type == "many2many" and f.store and f.relation]
        for new in names:
            old = mapping.get(new)
            if old and not sql.table_exists(cr, new) and sql.table_exists(cr, old):
                raise RuntimeError(
                    f"DB-VN-RENAME-001: table {old!r} must be renamed to {new!r} before {self._name} is "
                    "initialised. Upgrade tp_core (-u tp_core) so its migration renames the tables first."
                )
        return super()._auto_init()
