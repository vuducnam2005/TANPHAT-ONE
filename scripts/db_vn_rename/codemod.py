"""One-shot source update for DB-VN-RENAME-001 (kept for provenance; idempotent).

- adds ``_table = "<new>"`` to the class that defines each mapped model;
- pins ``relation`` / ``column1`` / ``column2`` on many2many fields so relation tables get the new
  ``tp_lk_*`` name (or keep their non-tp_ name) and columns keep their existing names.

Usage: python codemod.py <registry_dump.txt>
Verify afterwards with a fresh registry dump: verify_registry.py.
"""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDONS = ROOT / "custom_addons"
MAP = json.loads((ADDONS / "tp_core" / "migration_tools" / "db_vn_rename_map.json").read_text(encoding="utf-8"))
T_NEW = {t["old"]: t["new"] for t in MAP["tables"]}
MODEL_OLD_TABLE = {t["model"]: t["old"] for t in MAP["tables"] if t["kind"] in ("model", "transient")}


def _const(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _class_models(cls):
    name, inherit = None, []
    for st in cls.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            tgt = st.targets[0].id
            if tgt == "_name":
                name = _const(st.value)
            elif tgt == "_inherit":
                if isinstance(st.value, (ast.List, ast.Tuple)):
                    inherit = [_const(e) for e in st.value.elts]
                else:
                    inherit = [_const(st.value)]
    return name, inherit


def _py_files(module):
    return sorted(p for p in (ADDONS / module).rglob("*.py") if "migrations" not in p.parts and "tests" not in p.parts)


def add_tables(models):
    edits = 0
    for m in models:
        if m["table"] not in T_NEW:
            continue
        new = T_NEW[m["table"]]
        hits = []
        for path in _py_files(m["module"]):
            src = rd(path)
            if m["model"] not in src:
                continue
            tree = ast.parse(src)
            for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
                name, inherit = _class_models(cls)
                if name == m["model"] and m["model"] not in inherit:
                    hits.append((path, cls))
        if len(hits) != 1:
            raise SystemExit(f"{m['model']}: expected one defining class in {m['module']}, found {len(hits)}")
        path, cls = hits[0]
        lines = rd(path).splitlines(keepends=True)
        existing = [st for st in cls.body if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name)
                    and st.targets[0].id == "_table"]
        if existing:
            if _const(existing[0].value) != new:
                raise SystemExit(f"{m['model']} already has _table={_const(existing[0].value)}")
            continue
        name_stmt = next(st for st in cls.body if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name)
                         and st.targets[0].id == "_name")
        indent = lines[name_stmt.lineno - 1][: name_stmt.col_offset]
        eol = "\r\n" if lines[name_stmt.end_lineno - 1].endswith("\r\n") else "\n"
        lines.insert(name_stmt.end_lineno, f'{indent}_table = "{new}"{eol}')
        wr(path, "".join(lines))
        edits += 1
    return edits


def _field_calls(model, field):
    """All `field = fields.Many2many(...)` definitions for model.field in custom_addons."""
    out = []
    for path in sorted(ADDONS.rglob("*.py")):
        if "migrations" in path.parts or "tests" in path.parts:
            continue
        src = rd(path)
        if field not in src or "Many2many" not in src:
            continue
        tree = ast.parse(src)
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            name, inherit = _class_models(cls)
            if model != name and model not in inherit:
                continue
            for st in cls.body:
                if (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)
                        and st.targets[0].id == field and isinstance(st.value, ast.Call)
                        and getattr(st.value.func, "attr", "") == "Many2many"):
                    out.append((path, st.value))
    return out


def _offset(lines, lineno, col):
    # ast offsets are UTF-8 byte offsets within the line
    return sum(len(x) for x in lines[: lineno - 1]) + len(lines[lineno - 1].encode("utf-8")[:col].decode("utf-8"))


def rd(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def wr(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def pin_m2m(m2m):
    edits = 0
    for x in m2m:
        rel, c1, c2 = x["relation"], x["column1"], x["column2"]
        old_model_table = MODEL_OLD_TABLE.get(x["model"])
        involved = rel in T_NEW or old_model_table or any(c.endswith("_id") and c[:-3] in T_NEW for c in (c1, c2))
        if not involved:
            continue
        want_rel = T_NEW.get(rel, rel)
        calls = _field_calls(x["model"], x["field"])
        if not calls:
            raise SystemExit(f"{x['model']}.{x['field']}: definition not found")
        # the definition carrying the relation, else the first one found
        def gives_rel(call):
            return len(call.args) >= 2 or any(k.arg == "relation" for k in call.keywords)
        chosen = next(((p, c) for p, c in calls if gives_rel(c)), calls[0])
        path, call = chosen
        src = rd(path)
        lines = src.splitlines(keepends=True)
        repl = []  # (start, end, text)

        def node_span(node):
            return _offset(lines, node.lineno, node.col_offset), _offset(lines, node.end_lineno, node.end_col_offset)

        kw = {k.arg: k for k in call.keywords}
        add = []
        # relation
        if len(call.args) >= 2:
            if _const(call.args[1]) != want_rel:
                s, e = node_span(call.args[1])
                repl.append((s, e, f'"{want_rel}"'))
        elif "relation" in kw:
            if _const(kw["relation"].value) != want_rel:
                s, e = node_span(kw["relation"].value)
                repl.append((s, e, f'"{want_rel}"'))
        else:
            add.append(f'relation="{want_rel}"')
        # columns: pin when not given explicitly
        if not (len(call.args) >= 3 or "column1" in kw):
            add.append(f'column1="{c1}"')
        if not (len(call.args) >= 4 or "column2" in kw):
            add.append(f'column2="{c2}"')
        if add:
            end = _offset(lines, call.end_lineno, call.end_col_offset) - 1  # position of ')'
            assert src[end] == ")", (path, x)
            before = src[:end].rstrip()
            sep = " " if before.endswith(",") else ", "
            if before.endswith("("):
                sep = ""
            repl.append((len(before), end, sep + ", ".join(add)))
        if not repl:
            continue
        for s, e, text in sorted(repl, reverse=True):
            src = src[:s] + text + src[e:]
        wr(path, src)
        edits += 1
    return edits


def main():
    dump = Path(sys.argv[1]).read_text(encoding="utf-8")
    reg = json.loads(dump.split("REGISTRY_JSON=", 1)[1].strip().splitlines()[0])
    print("m2m edits", pin_m2m(reg["m2m"]))
    print("_table edits", add_tables(reg["models"]))


if __name__ == "__main__":
    main()
