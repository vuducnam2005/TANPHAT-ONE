# DB-CONSOLIDATE-001 read-only registry inventory. Run inside `odoo-bin shell` (stdin). ASCII only.
# For every physical table starting with tp_ (model, transient or many2many relation) it reports
# owner, purpose, rows, incoming relational fields, UI/automation usage and polymorphic references.
# Prints INVENTORY_JSON=... and always rolls back.
import json

cr = env.cr  # noqa: F821
reg = env.registry  # noqa: F821


def q(sql, params=None):
    if params is None:
        cr.execute(sql)
    else:
        cr.execute(sql, params)
    return cr.fetchall()


tables = {r[0] for r in q("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'tp\\_%'")}
rows = {}
for t in tables:
    rows[t] = q('SELECT count(*) FROM "%s"' % t)[0][0]

has = lambda t: bool(q("SELECT to_regclass(%s)", (t,))[0][0])  # noqa: E731
# polymorphic res_model columns in the whole schema (ir_attachment, mail_message, tp trash, audit...)
poly = q("""SELECT c.table_name, c.column_name FROM information_schema.columns c
            JOIN pg_tables t ON t.tablename=c.table_name AND t.schemaname='public'
            WHERE c.table_schema='public' AND c.column_name IN ('res_model','model','res_model_name')
              AND c.data_type IN ('character varying','text')""")


def poly_counts(model):
    out = {}
    for tbl, col in poly:
        try:
            with cr.savepoint():
                n = q('SELECT count(*) FROM "%s" WHERE "%s"=%%s' % (tbl, col), (model,))[0][0]
        except Exception:
            continue
        if n and tbl not in ("ir_model", "ir_model_fields", "ir_model_data", "ir_model_constraint",
                             "ir_model_relation", "ir_model_access", "ir_ui_view", "ir_model_fields_selection",
                             "ir_model_inherit"):
            out[tbl + "." + col] = n
    return out


incoming = {}
m2m_tables = {}
for name, M in reg.items():
    for fname, f in M._fields.items():
        if f.type in ("many2one", "many2many", "one2many") and f.comodel_name:
            incoming.setdefault(f.comodel_name, []).append(
                [name, fname, f.type, bool(f.store), f._module or ""])
        if f.type == "many2many" and f.store and (f.relation or "").startswith("tp_"):
            m2m_tables.setdefault(f.relation, []).append(
                {"model": name, "field": fname, "comodel": f.comodel_name, "column1": f.column1,
                 "column2": f.column2, "module": f._module or "", "string": f.string})
        if f.type in ("many2one_reference", "reference"):
            incoming.setdefault("*poly*", []).append([name, fname, f.type, bool(f.store), f._module or ""])

models = []
for name, M in sorted(reg.items()):
    if M._abstract or not M._auto or not (M._table or "").startswith("tp_"):
        continue
    mid = q("SELECT id FROM ir_model WHERE model=%s", (name,))
    mid = mid[0][0] if mid else None
    fields_stored = sorted(fn for fn, f in M._fields.items() if f.store and f.column_type)
    rec = {
        "table": M._table, "model": name, "module": M._original_module,
        "modules": sorted({f._module for f in M._fields.values() if f._module} - {None}),
        "description": M._description, "transient": bool(M._transient),
        "inherits": dict(M._inherits),
        "rec_name": M._rec_name, "order": M._order, "log_access": bool(M._log_access),
        "rows": rows.get(M._table), "columns": fields_stored,
        "incoming": sorted(incoming.get(name, [])),
        "actions": q("SELECT count(*) FROM ir_act_window WHERE res_model=%s", (name,))[0][0],
        "views": q("SELECT count(*) FROM ir_ui_view WHERE model=%s", (name,))[0][0],
        "menus": q("""SELECT count(*) FROM ir_ui_menu m JOIN ir_act_window a ON m.action=('ir.actions.act_window,'||a.id)
                      WHERE a.res_model=%s""", (name,))[0][0],
        "server_actions": q("SELECT count(*) FROM ir_act_server WHERE model_id=%s", (mid,))[0][0] if mid else 0,
        "crons": q("""SELECT count(*) FROM ir_cron c JOIN ir_act_server s ON s.id=c.ir_actions_server_id
                      WHERE s.model_id=%s""", (mid,))[0][0] if mid else 0,
        "reports": q("SELECT count(*) FROM ir_act_report_xml WHERE model=%s", (name,))[0][0],
        "access": dict(q("SELECT CASE WHEN group_id IS NULL THEN 'global' ELSE 'group' END, count(*) FROM ir_access WHERE model_id=%s GROUP BY 1", (mid,))) if mid else {},
        "xmlid_records": q("SELECT count(*) FROM ir_model_data WHERE model=%s", (name,))[0][0],
        "poly": poly_counts(name),
    }
    models.append(rec)

rels = []
for t, defs in sorted(m2m_tables.items()):
    rels.append({"table": t, "rows": rows.get(t), "defs": defs})

known = {m["table"] for m in models} | set(m2m_tables)
orphans = sorted((t, rows[t]) for t in tables - known)
mods = dict(q("SELECT name, latest_version FROM ir_module_module WHERE state='installed' AND name LIKE 'tp\\_%'"))
out = {"database": cr.dbname, "server_version": q("SHOW server_version")[0][0],
       "tp_tables": len(tables), "public_tables": q("SELECT count(*) FROM pg_tables WHERE schemaname='public'")[0][0],
       "models": models, "relations": rels, "unowned_tables": orphans, "modules": mods,
       "poly_fields": incoming.get("*poly*", []),
       "tp_views": [r[0] for r in q("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND relkind IN ('v','m') AND relname LIKE 'tp\\_%'")],
       "partitions": q("SELECT count(*) FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid WHERE c.relname LIKE 'tp\\_%'")[0][0]}
cr.rollback()
print("INVENTORY_JSON=" + json.dumps(out, default=str))
