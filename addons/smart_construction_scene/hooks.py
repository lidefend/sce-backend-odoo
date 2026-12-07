# -*- coding: utf-8 -*-


def register_extension_module(env):
    params = env["ir.config_parameter"].sudo()
    key = "sc.core.extension_modules"
    modules = [
        item.strip()
        for item in str(params.get_param(key, default="") or "").split(",")
        if item.strip()
    ]
    if "smart_construction_scene" not in modules:
        params.set_param(
            key,
            ",".join(dict.fromkeys(modules + ["smart_construction_scene"])),
        )


def post_init_hook(env):
    register_extension_module(env)


def uninstall_hook(env):
    from odoo.addons.smart_core.core.extension_loader import unregister_extension_module

    unregister_extension_module(env, "smart_construction_scene")
