#!/usr/bin/env python3
"""Operational CLI runner for TPD KH-KD Excel partner import (preview / apply / rollback).

Never stores or prints raw customer lists into Git; emits concise aggregate metrics and
unresolved items to stdout and optional detailed JSON report to an out-of-repo path.
"""
import argparse
import hashlib
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="TPD Holding KH-KD Excel partner importer CLI")
    parser.add_argument("--config", "-c", required=True, help="Path to odoo.conf")
    parser.add_argument("--database", "-d", required=True, help="Target PostgreSQL database name")
    parser.add_argument("--mode", choices=("preview", "apply", "rollback"), required=True)
    parser.add_argument("--file", help="Path to read-only KH-KD Excel workbook (.xlsm/.xlsx)")
    parser.add_argument("--expected-sha256", help="Optional expected SHA-256 hex digest to verify before reading")
    parser.add_argument("--batch-code", help="Explicit batch code for apply or rollback")
    parser.add_argument("--report", help="Optional path (outside Git) to write detailed JSON report")
    args = parser.parse_args()

    if args.mode in ("preview", "apply"):
        if not args.file or not os.path.isfile(args.file):
            print(f"ERROR: Excel source file not found: {args.file}", file=sys.stderr)
            return 2
        actual_sha = _sha256_file(args.file)
        if args.expected_sha256 and actual_sha.lower() != args.expected_sha256.strip().lower():
            print(
                f"ERROR: SHA-256 mismatch! expected={args.expected_sha256} actual={actual_sha}",
                file=sys.stderr,
            )
            return 3
    elif args.mode == "rollback" and not args.batch_code:
        print("ERROR: --batch-code is required for --mode rollback", file=sys.stderr)
        return 2

    import odoo
    import odoo.api
    import odoo.tools
    from odoo.modules.registry import Registry

    odoo.tools.config.parse_config(["-c", args.config, "-d", args.database, "--max-cron-threads=0"])
    odoo.modules.module.initialize_sys_path()
    registry = Registry(args.database)

    with registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {})
        Batch = env["tp.partner.import.batch"]

        if args.mode == "preview":
            result = Batch.preview_excel_import(args.file)
            cr.rollback()  # strict zero-write guarantee
        elif args.mode == "apply":
            result = Batch.apply_excel_import(args.file, batch_code=args.batch_code)
            cr.commit()
        else:
            batch = Batch.search([("batch_code", "=", args.batch_code)], limit=1)
            if not batch:
                print(f"ERROR: Batch '{args.batch_code}' not found.", file=sys.stderr)
                return 4
            result = batch.action_rollback_batch()
            cr.commit()

    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)

    # Print concise, safe operational summary (no bulk PII dump)
    safe_summary = {
        "mode": args.mode,
        "database": args.database,
        "batch_code": result.get("batch_code"),
        "file_info": result.get("file_info"),
        "sheet_count": len(result.get("sheets", [])) if "sheets" in result else None,
        "formula_issue_count": len(result.get("formula_issues", [])) if "formula_issues" in result else None,
        "rows_read_by_sheet": result.get("rows_read_by_sheet"),
        "counts": result.get("counts"),
        "unresolved_count": len(result.get("unresolved_items", [])) if "unresolved_items" in result else None,
        "unresolved_items": result.get("unresolved_items"),
        "preserved_conflict_count": len(result.get("preserved_conflicts", [])) if "preserved_conflicts" in result else None,
        "rollback": result if args.mode == "rollback" else None,
    }
    print(json.dumps(safe_summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
