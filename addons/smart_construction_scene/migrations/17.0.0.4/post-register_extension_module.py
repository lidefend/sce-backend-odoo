from odoo import SUPERUSER_ID, api

from odoo.addons.smart_construction_scene.hooks import register_extension_module


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    register_extension_module(env)
