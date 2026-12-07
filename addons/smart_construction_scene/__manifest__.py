# -*- coding: utf-8 -*-
{
    "name": "Smart Construction Scene Orchestration",
    "version": "17.0.0.4",
    "summary": "Scene orchestration source for portal shell",
    "author": "Leedefend",
    "depends": [
        "smart_scene",
        "smart_construction_core",
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/sc_scene_company_enablement_rules.xml",
        "views/enterprise_scenario_activation_views.xml",
        "views/scene_governance_views.xml",
        "data/scene_delivery_params.xml",
        "data/sc_scene_orchestration.xml",
        "data/sc_scene_layout.xml",
        "data/sc_scene_tiles.xml",
        "data/sc_scene_list_profile.xml",
        "data/project_management_scene.xml",
        "data/menu_action_group_parity.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
}
