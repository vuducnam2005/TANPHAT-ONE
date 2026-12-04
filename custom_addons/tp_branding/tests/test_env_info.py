# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from odoo.tests import HttpCase, tagged

from odoo.addons.tp_branding.env_info import (
    check_dev_origin_access,
    get_tp_env_payload,
    is_dev_review_env,
    prefix_dev_export_filename,
    rewrite_export_content_disposition,
)


@tagged('post_install', '-at_install')
class TestEnvInfo(HttpCase):
    """Verify DEV/REVIEW vs Production identity, robots block, export filename tagging, and CF Access gate."""

    def test_production_default_untouched(self):
        with patch.dict(os.environ, {'TP_ENV_MODE': 'production', 'TP_GIT_SHA': '665e5585abcd'}, clear=False):
            self.assertFalse(is_dev_review_env(self.env))
            payload = get_tp_env_payload(self.env)
            self.assertEqual(payload['mode'], 'production')
            self.assertFalse(payload['is_dev_review'])
            self.assertEqual(payload['short_sha'], '665e5585')

            resp = self.url_open('/dang-nhap')
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get('X-TP-Env'), 'production')
            self.assertNotIn('X-Robots-Tag', resp.headers)
            self.assertNotIn('MÔI TRƯỜNG PHÁT TRIỂN / REVIEW', resp.text)

    def test_dev_review_banner_robots_and_headers(self):
        with patch.dict(os.environ, {'TP_ENV_MODE': 'dev_review', 'TP_BUILD_VERSION': 'dev-665e5585', 'TP_GIT_SHA': '665e5585'}, clear=False):
            self.assertTrue(is_dev_review_env(self.env))
            resp = self.url_open('/dang-nhap')
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get('X-TP-Env'), 'dev-review')
            self.assertEqual(resp.headers.get('X-Robots-Tag'), 'noindex, nofollow, noarchive')
            self.assertIn('[DEV/REVIEW]', resp.text)
            self.assertIn('MÔI TRƯỜNG PHÁT TRIỂN / REVIEW', resp.text)
            self.assertIn('dev-665e5585', resp.text)

            robots = self.url_open('/robots.txt')
            self.assertEqual(robots.status_code, 200)
            self.assertIn('Disallow: /', robots.text)

    def test_export_filename_tagging_skips_raw_attachments(self):
        self.assertEqual(prefix_dev_export_filename('bao_cao.xlsx'), 'DEV-REVIEW_bao_cao.xlsx')
        self.assertEqual(prefix_dev_export_filename('DEV-REVIEW_bao_cao.xlsx'), 'DEV-REVIEW_bao_cao.xlsx')

        cd = 'attachment; filename="bao_cao_yeu_cau.xlsx"'
        rewritten = rewrite_export_content_disposition('/tp_request/export/reports', cd)
        self.assertIn('DEV-REVIEW_bao_cao_yeu_cau.xlsx', rewritten)

        raw_cd = 'attachment; filename="hop_dong_goc.pdf"'
        untouched = rewrite_export_content_disposition('/web/content/123', raw_cd)
        self.assertEqual(untouched, raw_cd)

    def test_dev_origin_cloudflare_access_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            pol_file = Path(tmp) / 'policy.json'
            pol_file.write_text(
                json.dumps({'require_access': True, 'allowed_emails': ['reviewer@tadic.vn']}),
                encoding='utf-8',
            )
            with patch.dict(os.environ, {'TP_DEV_ACCESS_POLICY_FILE': str(pol_file)}, clear=False):
                # Local healthcheck / loopback without CF-Connecting-IP passes
                local_req = Request(EnvironBuilder(path='/dang-nhap').get_environ())
                self.assertTrue(check_dev_origin_access(local_req)[0])

                # External CF visitor without Access headers is blocked
                anon_cf_req = Request(
                    EnvironBuilder(path='/dang-nhap', headers={'CF-Connecting-IP': '203.0.113.10'}).get_environ(),
                )
                self.assertFalse(check_dev_origin_access(anon_cf_req)[0])

                # Authenticated CF Access visitor not in allowlist is blocked
                unauth_cf_req = Request(
                    EnvironBuilder(
                        path='/dang-nhap',
                        headers={
                            'CF-Connecting-IP': '203.0.113.10',
                            'Cf-Access-Authenticated-User-Email': 'other@example.com',
                            'Cf-Access-Jwt-Assertion': 'eyJ.dummy.jwt',
                        },
                    ).get_environ(),
                )
                self.assertFalse(check_dev_origin_access(unauth_cf_req)[0])

                # Allowlisted CF Access reviewer passes
                ok_cf_req = Request(
                    EnvironBuilder(
                        path='/dang-nhap',
                        headers={
                            'CF-Connecting-IP': '203.0.113.10',
                            'Cf-Access-Authenticated-User-Email': 'Reviewer@tadic.vn',
                            'Cf-Access-Jwt-Assertion': 'eyJ.valid.jwt',
                        },
                    ).get_environ(),
                )
                self.assertTrue(check_dev_origin_access(ok_cf_req)[0])
