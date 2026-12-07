# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Invalidate ORM menu/session caches immediately when release/env parameters change."""

from odoo import api, models

_RELEASE_ENV_PARAM_KEYS = frozenset({
    'tp_env.mode',
    'tp_release.production_overrides',
    'database.is_neutralized',
})


class TpReleaseConfigParameter(models.Model):
    _inherit = 'ir.config_parameter'

    def _tp_invalidate_release_caches(self):
        self.env.transaction.invalidate_ormcache('default')
        self.env.transaction.invalidate_ormcache('stable')

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if any(v.get('key') in _RELEASE_ENV_PARAM_KEYS for v in vals_list):
            self._tp_invalidate_release_caches()
        return records

    def write(self, vals):
        should_clear = vals.get('key') in _RELEASE_ENV_PARAM_KEYS or any(
            k in _RELEASE_ENV_PARAM_KEYS for k in self.mapped('key')
        )
        res = super().write(vals)
        if should_clear:
            self._tp_invalidate_release_caches()
        return res

    def unlink(self):
        should_clear = any(k in _RELEASE_ENV_PARAM_KEYS for k in self.mapped('key'))
        res = super().unlink()
        if should_clear:
            self._tp_invalidate_release_caches()
        return res
