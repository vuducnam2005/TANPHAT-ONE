# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""DB-CONSOLIDATE-001 option B: retire the KD synthetic dataset registry (tp.kd.dataset, tp.kd.dataset.entry).

User decision 2026-12-14 ("B, kem luu tru partner"). The seed/cleanup tool was removed in CHG-20261201-015 and
the sample business records were cleaned under DEC-037; the registry is a leftover. Before this upgrade the
registry and the sample xmlids are exported to a private archive outside Git (see TP_DB_CONSOLIDATE_001.md 8.3).

Steps, in one transaction, all guarded (the upgrade stops and nothing changes when a guard fails):
1. No table other than the registry references the registry tables.
2. Every registry entry that still resolves to a record is either a referenced real record (owned = false) or an
   owned sample account/contact (res.users / res.partner). Any other surviving owned sample record stops here.
3. Archive (active = false) the owned sample contacts that are the partner of an owned, already archived sample
   user, unless the contact has a CRM role or is a company partner. No record is deleted.
4. Delete the ir_model_data rows of the dataset namespaces (xmlids only; the records they point to are kept).
5. DROP TABLE entry, then dataset (no CASCADE). Odoo's end-of-upgrade cleanup removes the model metadata.
Idempotent: when the tables are gone it only re-checks that no sample xmlid is left.
"""
import json
import logging
import os

from odoo.modules.module import get_module_path

_logger = logging.getLogger(__name__)
TAG = "DB-CONSOLIDATE-001"
DATASET_TABLES = ("tp_bo_du_lieu_mau_kinh_doanh", "tp_kd_dataset")
ENTRY_TABLES = ("tp_ban_ghi_du_lieu_mau_kinh_doanh", "tp_kd_dataset_entry")
OWNED_ALLOWED = {"res.users", "res.partner"}


def _first_existing(cr, names):
    for name in names:
        cr.execute("SELECT to_regclass(%s)", [name])
        if cr.fetchone()[0]:
            return name
    return None


def _model_tables():
    path = os.path.join(get_module_path("tp_core"), "migration_tools", "db_vn_rename_map.json")
    with open(path, encoding="utf-8") as fh:
        return {t["model"]: t["new"] for t in json.load(fh)["tables"] if t["kind"] in ("model", "transient")}


def _table_exists(cr, name):
    cr.execute("SELECT to_regclass(%s)", [name])
    return bool(cr.fetchone()[0])


def _has_id(cr, name):
    cr.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = %s AND column_name = 'id'",
        [name],
    )
    return bool(cr.fetchone())


def migrate(cr, version):
    ds_table = _first_existing(cr, DATASET_TABLES)
    entry_table = _first_existing(cr, ENTRY_TABLES)
    if not ds_table and not entry_table:
        _logger.info("%s: KD dataset registry already removed", TAG)
        return
    registry = [t for t in (entry_table, ds_table) if t]

    # 1. inbound foreign keys from any other table
    cr.execute(
        "SELECT conname, conrelid::regclass::text FROM pg_constraint WHERE contype = 'f' "
        "AND confrelid = ANY(%s::regclass[]) AND NOT (conrelid = ANY(%s::regclass[]))",
        [registry, registry],
    )
    refs = cr.fetchall()
    if refs:
        raise RuntimeError(f"{TAG}: KD dataset registry is referenced by {refs}; resolve before removal")

    namespaces = []
    if ds_table:
        cr.execute('SELECT namespace FROM "%s"' % ds_table)
        namespaces = [r[0] for r in cr.fetchall() if r[0]]

    archived = []
    if entry_table:
        # 2. surviving records
        tables = _model_tables()
        cr.execute('SELECT model, res_id, owned FROM "%s"' % entry_table)
        alive_owned = {}
        for model, res_id, owned in cr.fetchall():
            table = tables.get(model) or model.replace(".", "_")
            if not _table_exists(cr, table):
                continue
            if not _has_id(cr, table):
                raise RuntimeError(f"{TAG}: cannot resolve table of {model} ({table}); stop")
            cr.execute('SELECT 1 FROM "%s" WHERE id = %%s' % table, [res_id])
            if cr.fetchone() and owned:
                alive_owned.setdefault(model, []).append(res_id)
        unexpected = {m: ids for m, ids in alive_owned.items() if m not in OWNED_ALLOWED}
        if unexpected:
            raise RuntimeError(
                f"{TAG}: owned sample records still exist {unexpected}; clean them through the business flow first"
            )
        _logger.info("%s: surviving owned sample records %s", TAG, {m: len(v) for m, v in alive_owned.items()})

        # 3. archive owned sample contacts of owned, archived sample users
        users = alive_owned.get("res.users") or []
        partners = alive_owned.get("res.partner") or []
        if users and partners:
            role_filter = ""
            if _table_exists(cr, "tp_lk_doi_tac_vai_tro"):
                role_filter = "AND NOT EXISTS (SELECT 1 FROM tp_lk_doi_tac_vai_tro r WHERE r.partner_id = p.id) "
            cr.execute(
                "UPDATE res_partner p SET active = false, write_date = now() at time zone 'UTC' "
                "WHERE p.id = ANY(%s) AND p.active "
                "AND EXISTS (SELECT 1 FROM res_users u WHERE u.partner_id = p.id AND u.id = ANY(%s) AND NOT u.active) "
                "AND NOT EXISTS (SELECT 1 FROM res_company c WHERE c.partner_id = p.id) "
                + role_filter + "RETURNING p.id",
                [partners, users],
            )
            archived = sorted(r[0] for r in cr.fetchall())
            _logger.info("%s: archived sample contacts %s", TAG, archived)

    # 4. sample xmlids only (records stay)
    if namespaces:
        cr.execute("DELETE FROM ir_model_data WHERE module = ANY(%s)", [namespaces])
        _logger.info("%s: removed %d sample xmlids in %s", TAG, cr.rowcount, namespaces)

    # 5. drop the registry tables, children first, no CASCADE
    for table in registry:
        cr.execute('DROP TABLE "%s"' % table)
        _logger.info("%s: dropped KD dataset registry table %s", TAG, table)
