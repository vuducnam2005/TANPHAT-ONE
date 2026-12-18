"""Unit tests for scripts/tp_clean_cache.py safety guards, dry-run default, and release-staging cleanup."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.tp_clean_cache import _is_protected, discover_targets, execute_cleanup, main


class TestTpCleanCache(unittest.TestCase):
    def test_dry_run_default_preserves_files_and_apply_deletes_only_allowlisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / ".ruff_cache").mkdir(parents=True)
            (repo / ".ruff_cache" / "cache.bin").write_bytes(b"x" * 2048)
            (repo / "custom_addons" / "tp_demo" / "__pycache__").mkdir(parents=True)
            (repo / "custom_addons" / "tp_demo" / "__pycache__" / "a.pyc").write_bytes(b"y" * 1024)
            # Protected directories MUST NEVER be discovered or deleted
            (repo / ".local" / "postgres").mkdir(parents=True)
            (repo / ".local" / "postgres" / "PG_VERSION").write_text("16", encoding="utf-8")
            (repo / ".local" / "odoo" / "filestore" / "tp_tanphat_dev").mkdir(parents=True)
            (repo / ".local" / "odoo" / "filestore" / "tp_tanphat_dev" / "blob").write_bytes(b"real")
            (repo / "custom_addons" / "tp_demo" / "keep.py").write_text("# keep\n", encoding="utf-8")

            # Dry-run by default via CLI
            manifest_path = Path(tmp) / "manifest.json"
            rc = main(["--repo", str(repo), "--manifest", str(manifest_path)])
            self.assertEqual(rc, 0)
            self.assertTrue((repo / ".ruff_cache" / "cache.bin").exists())
            self.assertTrue((repo / "custom_addons" / "tp_demo" / "__pycache__" / "a.pyc").exists())
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data), 2)
            self.assertTrue(all(r["result"] == "DRY_RUN" for r in data))

            # Apply deletes ONLY allowlisted caches; protected paths stay intact
            rc2 = main(["--repo", str(repo), "--apply", "--manifest", str(manifest_path)])
            self.assertEqual(rc2, 0)
            self.assertFalse((repo / ".ruff_cache").exists())
            self.assertFalse((repo / "custom_addons" / "tp_demo" / "__pycache__").exists())
            self.assertTrue((repo / ".local" / "postgres" / "PG_VERSION").exists())
            self.assertTrue((repo / ".local" / "odoo" / "filestore" / "tp_tanphat_dev" / "blob").exists())
            self.assertTrue((repo / "custom_addons" / "tp_demo" / "keep.py").exists())

    def test_releases_staging_requires_manifest_and_keeps_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            rel_root = Path(tmp) / "releases"
            # Completed release WITH manifest -> source cleaned, manifest kept
            rel_ok = rel_root / "rel-20261218-007"
            (rel_ok / "source").mkdir(parents=True)
            (rel_ok / "source" / "big.bin").write_bytes(b"z" * 4096)
            (rel_ok / "release-manifest.json").write_text('{"release_tag":"rel-20261218-007"}', encoding="utf-8")
            # In-progress release WITHOUT manifest -> NOT touched!
            rel_wip = rel_root / "rel-20261218-999"
            (rel_wip / "source").mkdir(parents=True)
            (rel_wip / "source" / "wip.bin").write_bytes(b"w" * 1024)

            targets = discover_targets(releases_root=rel_root)
            self.assertEqual(len(targets), 1)
            self.assertTrue(targets[0]["path"].endswith("rel-20261218-007\\source") or targets[0]["path"].endswith("rel-20261218-007/source"))
            res = execute_cleanup(targets, apply=True)
            self.assertEqual(res[0]["result"], "DELETED")
            self.assertFalse((rel_ok / "source").exists())
            self.assertTrue((rel_ok / "release-manifest.json").exists())
            self.assertTrue((rel_wip / "source" / "wip.bin").exists())

    def test_protected_path_guards(self):
        self.assertTrue(_is_protected(Path(r"C:\TANPHAT-prod\data\filestore\tp_tanphat_dev")))
        self.assertTrue(_is_protected(Path(r"C:\TANPHAT ONE\.local\postgres\data")))
        self.assertTrue(_is_protected(Path(r"C:\TANPHAT-backups\prod-env")))
        self.assertTrue(_is_protected(Path(r"C:\VMs\admin\disk.vhdx")))
        self.assertTrue(_is_protected(Path(r"C:\TANPHAT-prod\releases\rel-20261218-007\release-manifest.json")))


if __name__ == "__main__":
    unittest.main()
