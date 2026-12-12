from . import models


def post_init_hook(env):
    """Register external partners already used by contracts / project parties (CRM-002 §8)."""
    env["res.partner"]._tp_partner_register_existing()
