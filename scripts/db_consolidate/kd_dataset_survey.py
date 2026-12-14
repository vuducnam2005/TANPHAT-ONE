# DB-CONSOLIDATE-001 read-only survey of the KD synthetic dataset registry. Run inside `odoo-bin shell`.
# For every registry entry: does the referenced record still exist (raw SQL on the model table)?
# For records that still exist: created by seed or changed later, and referenced by records outside the registry?
# Prints KD_SURVEY_JSON=... ; always rolls back. ASCII only.
import json
from collections import defaultdict

cr = env.cr  # noqa: F821
reg = env.registry  # noqa: F821
cr.execute("SELECT id, name, namespace, anchor_date::text, create_date::text FROM tp_bo_du_lieu_mau_kinh_doanh ORDER BY id")
datasets = [dict(zip(("id", "name", "namespace", "anchor_date", "created"), r)) for r in cr.fetchall()]
cr.execute("SELECT dataset_id, model, res_id, owned, status, category FROM tp_ban_ghi_du_lieu_mau_kinh_doanh")
entries = cr.fetchall()
by = defaultdict(lambda: {"entries": 0, "owned": 0, "present_flag": 0, "exists": 0, "exists_owned": 0, "ids": []})
missing_models = set()
for ds, model, res_id, owned, status, category in entries:
    k = (ds, model)
    b = by[k]
    b["entries"] += 1
    b["owned"] += bool(owned)
    b["present_flag"] += status == "present"
    M = reg.get(model)
    if M is None or M._abstract or not M._table:
        missing_models.add(model)
        continue
    cr.execute('SELECT 1 FROM "%s" WHERE id=%%s' % M._table, [res_id])
    if cr.fetchone():
        b["exists"] += 1
        b["exists_owned"] += bool(owned)
        b["ids"].append(res_id)

# for surviving records: modified after creation, and inbound many2one references from records not in the registry
registry_ids = defaultdict(set)
for (ds, model), b in by.items():
    registry_ids[model].update(b["ids"])
inbound = defaultdict(lambda: defaultdict(int))
for name, M in reg.items():
    if M._abstract or not M._auto or not M._table:
        continue
    for fname, f in M._fields.items():
        if f.type != "many2one" or not f.store or f.comodel_name not in registry_ids or not registry_ids[f.comodel_name]:
            continue
        if fname in ("create_uid", "write_uid"):
            continue
        ids = sorted(registry_ids[f.comodel_name])
        own = sorted(registry_ids.get(name, ()))
        try:
            with cr.savepoint():
                cr.execute('SELECT count(*) FROM "%s" WHERE "%s" = ANY(%%s) AND NOT (id = ANY(%%s))'
                           % (M._table, fname), [ids, own or [0]])
                n = cr.fetchone()[0]
        except Exception:
            continue
        if n:
            inbound[f.comodel_name][name + "." + fname] += n
modified = {}
for model, ids in registry_ids.items():
    M = reg.get(model)
    if not ids or M is None or not M._log_access:
        continue
    with cr.savepoint():
        cr.execute('SELECT count(*) FILTER (WHERE write_date > create_date + interval \'1 minute\'), '
                   'min(create_date)::text, max(write_date)::text FROM "%s" WHERE id = ANY(%%s)' % M._table,
                   [sorted(ids)])
        modified[model] = cr.fetchone()
out = {"database": cr.dbname, "datasets": datasets, "entries": len(entries),
       "by_model": [{"dataset": k[0], "model": k[1], **{x: y for x, y in v.items() if x != "ids"}}
                    for k, v in sorted(by.items())],
       "models_not_in_registry": sorted(missing_models),
       "surviving_modified": {m: list(v) for m, v in modified.items()},
       "inbound_from_outside": {m: dict(v) for m, v in inbound.items()}}
cr.rollback()
print("KD_SURVEY_JSON=" + json.dumps(out, default=str))
