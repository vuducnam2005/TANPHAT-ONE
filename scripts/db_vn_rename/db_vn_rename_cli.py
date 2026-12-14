"""DB-VN-RENAME-001 operations CLI (shares tp_core/migration_tools/db_vn_rename.py with the Odoo migration).

Modes (JSON report on stdout, no credentials printed):
  preflight  read-only: baseline, per-table state and exact row counts, conflicts, legacy, foreign SQL
  dry-run    read-only: lists every rename the migration would run
  rehearse   runs the real rename + postcheck inside a transaction, then ROLLBACK (test/DEV copies only)
  postcheck  read-only: verifies the renamed state
  snapshot   read-only: per-table row count + md5 of the ordered id list (for before/after reconciliation)
  reverse-apply  ROLLBACK TOOL, writes and COMMITs: renames new -> old with the same helper (reversed map),
             resets the installed versions of the mapped modules to the map baseline so the previous
             release image can run. Odoo must be stopped. Requires --confirm-db and --confirm-reverse.

Connection: libpq environment (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE) or --dsn.
The forward rename is done only by Odoo (-u tp_core ...) inside the release, never by this CLI.
"""
import argparse
import importlib.util
import json
import os
import sys

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.normpath(os.path.join(HERE, "..", "..", "custom_addons", "tp_core", "migration_tools",
                                       "db_vn_rename.py"))


def _helper(path):
    spec = importlib.util.spec_from_file_location("db_vn_rename", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def reversed_map(mapping):
    rev = dict(mapping, id=mapping["id"] + "-REVERSE", legacy_drop=[])
    rev["tables"] = [dict(t, old=t["new"], new=t["old"]) for t in mapping["tables"]]
    return rev


def snapshot(cr, mapping):
    out = {}
    for t in mapping["tables"]:
        for name in (t["old"], t["new"]):
            cr.execute("SELECT to_regclass(%s) IS NOT NULL", [name])
            if not cr.fetchone()[0]:
                continue
            cr.execute("""SELECT count(*) FROM information_schema.columns
                          WHERE table_schema = current_schema() AND table_name = %s AND column_name = 'id'""", [name])
            has_id = cr.fetchone()[0]
            if has_id:
                cr.execute(f'SELECT count(*), md5(coalesce(string_agg(id::text, \',\' ORDER BY id), \'\')) FROM "{name}"')  # noqa: S608
            else:
                cr.execute(f'SELECT count(*), md5(coalesce(string_agg(t::text, \',\' ORDER BY t::text), \'\')) FROM "{name}" t')  # noqa: S608
            n, digest = cr.fetchone()
            out[t["new"]] = {"rows": n, "md5": digest, "as": name}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["preflight", "dry-run", "rehearse", "postcheck", "snapshot", "reverse-apply"])
    ap.add_argument("--dsn", default="")
    ap.add_argument("--helper", default=HELPER)
    ap.add_argument("--map", default=None)
    ap.add_argument("--confirm-db", default=None, help="rehearse/reverse-apply: database name that must match")
    ap.add_argument("--confirm-reverse", action="store_true", help="reverse-apply: required acknowledgement")
    args = ap.parse_args()
    h = _helper(args.helper)
    mapping = h.load_map(args.map) if args.map else h.load_map()
    h.ensure_names_safe(mapping)
    conn = psycopg2.connect(args.dsn)
    conn.autocommit = False
    cr = conn.cursor()
    cr.execute("SET TRANSACTION READ ONLY") if args.mode not in ("rehearse", "reverse-apply") else None
    cr.execute("SELECT current_database(), current_setting('server_version')")
    db, ver = cr.fetchone()
    report = {"mode": args.mode, "database": db, "server_version": ver, "map": f'{mapping["id"]} v{mapping["map_version"]}'}
    log = []
    try:
        if args.mode == "preflight":
            report.update(h.preflight(cr, mapping))
        elif args.mode == "dry-run":
            report["summary"] = h.apply(cr, mapping, log=log.append, dry_run=True)
            report["log"] = log
        elif args.mode == "postcheck":
            report["problems"] = h.postcheck(cr, mapping)
        elif args.mode == "snapshot":
            report["tables"] = snapshot(cr, mapping)
        elif args.mode == "rehearse":
            if args.confirm_db != db:
                sys.exit(f"refusing to rehearse: --confirm-db must equal {db!r}")
            before = snapshot(cr, mapping)
            report["summary"] = h.apply(cr, mapping, log=log.append)
            report["legacy"] = h.drop_legacy(cr, mapping, log=log.append)
            report["problems"] = h.postcheck(cr, mapping)
            after = snapshot(cr, mapping)
            report["reconciliation_diff"] = {k: (before.get(k), after.get(k)) for k in set(before) | set(after)
                                             if (before.get(k) or {}).get("md5") != (after.get(k) or {}).get("md5")
                                             or (before.get(k) or {}).get("rows") != (after.get(k) or {}).get("rows")}
            report["log_lines"] = len(log)
        elif args.mode == "reverse-apply":
            if args.confirm_db != db or not args.confirm_reverse:
                sys.exit(f"refusing reverse-apply: needs --confirm-db {db!r} and --confirm-reverse")
            rev = reversed_map(mapping)
            before = snapshot(cr, mapping)
            report["summary"] = h.apply(cr, rev, log=log.append, check_baseline=False)
            report["problems"] = h.postcheck(cr, rev)
            if report["problems"]:
                raise RuntimeError(f"reverse postcheck failed: {report['problems'][:5]}")
            versions = mapping.get("baseline_versions", {})
            for module in sorted({t["module"] for t in mapping["tables"]}):
                if versions.get(module):
                    cr.execute("UPDATE ir_module_module SET latest_version = %s WHERE name = %s AND state = 'installed'",
                               [versions[module], module])
            after = snapshot(cr, mapping)
            report["reconciliation_diff"] = {k: (before.get(k), after.get(k)) for k in set(before) | set(after)
                                             if (before.get(k) or {}).get("md5") != (after.get(k) or {}).get("md5")}
            conn.commit()
            report["committed"] = True
    finally:
        conn.rollback()
        conn.close()
    json.dump(report, sys.stdout, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
