"""Build custom_addons/tp_core/migration_tools/db_vn_rename_map.json from names.py + a registry dump.

Usage: python build_map.py <registry_dump.txt> [baseline_ref]
The registry dump is produced by registry_dump.py inside `odoo-bin shell` on a DB with every tp_ module.
Baseline versions are read from the manifests at ``baseline_ref`` (git) so the map records the source
state the rename was written against.
"""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from names import LEGACY_DROP, MODEL_TABLES, RAW_TABLES, RELATION_TABLES  # noqa: E402

OUT = ROOT / "custom_addons" / "tp_core" / "migration_tools" / "db_vn_rename_map.json"
NAME_RE = re.compile(r"^tp_[a-z0-9]+(?:_[a-z0-9]+)*$")


def main():
    dump = Path(sys.argv[1]).read_text(encoding="utf-8")
    ref = sys.argv[2] if len(sys.argv) > 2 else "origin/dev"
    reg = json.loads(dump.split("REGISTRY_JSON=", 1)[1].strip().splitlines()[0])
    models = {m["table"]: m for m in reg["models"]}
    m2m = reg["m2m"]
    errors = []

    reg_tables = set(models)
    missing = sorted(reg_tables - set(MODEL_TABLES))
    extra = sorted(set(MODEL_TABLES) - reg_tables)
    if missing:
        errors.append(f"registry model tables without a new name: {missing}")
    if extra:
        errors.append(f"names for tables absent from the registry: {extra}")
    rel_tp = {x["relation"] for x in m2m if x["relation"].startswith("tp_")}
    if rel_tp - set(RELATION_TABLES):
        errors.append(f"tp_ relation tables without a new name: {sorted(rel_tp - set(RELATION_TABLES))}")
    if set(RELATION_TABLES) - rel_tp:
        errors.append(f"relation names absent from the registry: {sorted(set(RELATION_TABLES) - rel_tp)}")

    all_new = list(MODEL_TABLES.values()) + list(RELATION_TABLES.values()) + [v[0] for v in RAW_TABLES.values()]
    all_old = set(MODEL_TABLES) | set(RELATION_TABLES) | set(RAW_TABLES) | set(LEGACY_DROP)
    dup = sorted({n for n in all_new if all_new.count(n) > 1})
    if dup:
        errors.append(f"duplicate new names: {dup}")
    for n in all_new:
        if not NAME_RE.match(n) or len(n) > 63:
            errors.append(f"invalid new name: {n}")
        if n in all_old:
            errors.append(f"new name collides with an old name: {n}")

    # owner of each relation table = module defining the (first) field using it
    rel_owner = {}
    for x in m2m:
        if x["relation"] in RELATION_TABLES:
            rel_owner.setdefault(x["relation"], (x["module"], x["model"], x["field"]))

    tables = []
    for old, new in sorted(MODEL_TABLES.items()):
        m = models[old]
        tables.append({"old": old, "new": new, "kind": "transient" if m["transient"] else "model",
                       "model": m["model"], "module": m["module"]})
    for old, new in sorted(RELATION_TABLES.items()):
        mod, model, field = rel_owner[old]
        tables.append({"old": old, "new": new, "kind": "relation", "model": model, "field": field, "module": mod})
    for old, (new, mod) in sorted(RAW_TABLES.items()):
        tables.append({"old": old, "new": new, "kind": "raw", "module": mod})

    kept = sorted({x["relation"] for x in m2m if not x["relation"].startswith("tp_")})

    baseline = {}
    for man in sorted((ROOT / "custom_addons").glob("tp_*/__manifest__.py")):
        mod = man.parent.name
        try:
            text = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{ref}:custom_addons/{mod}/__manifest__.py"],
                                           text=True, encoding="utf-8")
        except subprocess.CalledProcessError:
            continue
        baseline[mod] = ast.literal_eval(text)["version"]

    if errors:
        print("\n".join(errors))
        sys.exit(1)
    data = {
        "id": "DB-VN-RENAME-001",
        "map_version": 2,  # v2: + tp_partner_import_wizard (CRM-003)
        "baseline_ref": subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", ref], text=True).strip(),
        "baseline_versions": baseline,
        "tables": tables,
        "legacy_drop": [{"name": k, "module": v} for k, v in sorted(LEGACY_DROP.items())],
        "kept_non_tp_relations": kept,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} tables={len(tables)} legacy_drop={len(LEGACY_DROP)} kept={len(kept)}")


if __name__ == "__main__":
    main()
