# Read-only: run inside `odoo-bin shell`; prints JSON describing tp_ tables in the loaded registry.
import json, sys
out = {"models": [], "m2m": [], "raw_tables": []}
for name, M in sorted(env.registry.items()):  # noqa: F821 (odoo shell provides env)
    if M._abstract:
        continue
    tbl = M._table
    rec = {"model": name, "table": tbl, "auto": bool(M._auto), "transient": bool(M._transient),
           "module": M._original_module, "explicit_table": "_table" in vars(type(M).__mro__[0]) }
    # where is _table defined explicitly?
    defs = [c.__module__ for c in type(M).__mro__ if '_table' in vars(c) and getattr(c, '_name', None) == name and vars(c)['_table']]
    rec["table_defined_in"] = defs
    if tbl and tbl.startswith("tp_"):
        out["models"].append(rec)
    for fname, f in M._fields.items():
        if f.type == "many2many" and f.store and (f.relation or "").startswith("tp_") or (f.type == "many2many" and f.store and name.startswith("tp.")):
            args = getattr(f, "_args__", None) or getattr(f, "args", None) or {}
            out["m2m"].append({"model": name, "field": fname, "relation": f.relation, "column1": f.column1,
                               "column2": f.column2, "comodel": f.comodel_name, "module": f._module,
                               "explicit_relation": getattr(f, "_explicit", True),
                               "inherited": bool(f.inherited)})
sys.stdout.write("REGISTRY_JSON=" + json.dumps(out) + "\n")
