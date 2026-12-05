"""Pure unit tests for DEV/PROD environment safety guards (no DB connection required)."""
import inspect
import unittest

from scripts.tp_dev_refresh import assert_safe_dev_target, run_dev_sanitization_in_odoo


class TestEnvOpsGuards(unittest.TestCase):

    def test_blocks_production_database_name(self):
        with self.assertRaisesRegex(RuntimeError, 'BLOCKED'):
            assert_safe_dev_target(
                dbname='tp_tanphat_dev',
                db_host='tp-dev-postgres',
                db_port='5432',
                env_mode='dev_review',
            )

    def test_blocks_production_db_host_and_port(self):
        with self.assertRaisesRegex(RuntimeError, 'BLOCKED'):
            assert_safe_dev_target(
                dbname='tp_tanphat_review',
                db_host='tp-postgres',
                db_port='5432',
                env_mode='dev_review',
            )
        with self.assertRaisesRegex(RuntimeError, 'BLOCKED'):
            assert_safe_dev_target(
                dbname='tp_tanphat_review',
                db_host='tp-dev-postgres',
                db_port='5433',
                env_mode='dev_review',
            )

    def test_blocks_production_env_mode_and_filestore(self):
        with self.assertRaisesRegex(RuntimeError, 'BLOCKED'):
            assert_safe_dev_target(
                dbname='tp_tanphat_review',
                db_host='tp-dev-postgres',
                db_port='5432',
                env_mode='production',
            )
        with self.assertRaisesRegex(RuntimeError, 'BLOCKED'):
            assert_safe_dev_target(
                dbname='tp_tanphat_review',
                db_host='tp-dev-postgres',
                db_port='5432',
                env_mode='dev_review',
                filestore_root=r'C:\TANPHAT-prod\data\filestore',
            )

    def test_allows_valid_isolated_dev_target(self):
        assert_safe_dev_target(
            dbname='tp_tanphat_review',
            db_host='tp-dev-postgres',
            db_port='5432',
            env_mode='dev_review',
            filestore_root='/var/lib/odoo/filestore',
        )

    def test_default_dev_refresh_mode_is_mirror_without_pii_anonymization(self):
        sig = inspect.signature(run_dev_sanitization_in_odoo)
        self.assertIn('anonymize_pii', sig.parameters)
        self.assertIs(sig.parameters['anonymize_pii'].default, False)


if __name__ == '__main__':
    unittest.main()
