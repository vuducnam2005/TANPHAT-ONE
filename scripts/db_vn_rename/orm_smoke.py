# Read-only ORM smoke for DB-VN-RENAME-001: run inside `odoo-bin shell` (stdin). ASCII only.
# For every mapped model: the registry points at the new table, the ORM can search/read it,
# and the ORM count (active_test=False, sudo) equals SELECT count(*) of the table.
# Prints ORM_SMOKE_JSON=... ; always rolls back.
import json
import os

from odoo.modules.module import get_module_path

with open(os.path.join(get_module_path("tp_core"), "migration_tools", "db_vn_rename_map.json"), encoding="utf-8") as fh:
    mapping = json.load(fh)
out = {"ok": 0, "problems": [], "rows": 0}
for t in mapping["tables"]:
    if t["kind"] not in ("model", "transient"):
        continue
    Model = env.registry.get(t["model"])  # noqa: F821
    if Model is None:
        continue
    if Model._table != t["new"]:
        out["problems"].append([t["model"], "table", Model._table])
        continue
    try:
        with env.cr.savepoint():  # noqa: F821
            recs = env[t["model"]].sudo().with_context(active_test=False)  # noqa: F821
            n = recs.search_count([])
            env.cr.execute('SELECT count(*) FROM "%s"' % t["new"])  # noqa: F821
            raw = env.cr.fetchone()[0]  # noqa: F821
            sample = recs.search([], limit=3, order="id desc")
            sample.read([f for f, fld in recs._fields.items() if fld.store and fld.type not in ("binary",)][:25])
        if n != raw:
            out["problems"].append([t["model"], "count", n, raw])
        else:
            out["ok"] += 1
            out["rows"] += raw
    except Exception as exc:  # report, keep going
        out["problems"].append([t["model"], type(exc).__name__, str(exc)[:200]])
env.cr.rollback()  # noqa: F821
print("ORM_SMOKE_JSON=" + json.dumps(out))
