# -*- coding: utf-8 -*-

from odoo import models


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    def _register_hook(self):
        """Finalize construction defaults after account's chart template hook."""
        result = super()._register_hook()
        if {
            "smart_construction_bundle",
            "smart_construction_core",
        }.intersection(self.env.registry.updated_modules or ()):
            # Installing account schedules its chart-template auto-install for
            # a registry hook. Odoo then applies the fiscal country's currency,
            # after every module's post_init_hook has already run.
            self.env["res.company"]._sc_ensure_cny_currency()
        return result
