"""Pure unit tests for DEV/PROD environment safety guards (no DB connection required)."""
import unittest

from scripts.tp_dev_refresh import assert_safe_dev_target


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


if __name__ == '__main__':
    unittest.main()
