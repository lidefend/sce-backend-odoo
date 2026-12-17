# -*- coding: utf-8 -*-
"""Scene delivery facts contributed to enterprise initialization D-12."""
from odoo import models

from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
    load_published_runtime_surface,
    load_runtime_surface,
    runtime_menu_scope,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    company_delivery_selection,
    effective_business_scene_keys,
)
from odoo.addons.smart_core.core.native_action_view_set import (
    ACTION_VIEW_RENDERER_CAPABILITIES,
)


class ScEnterpriseInitializationDiagnosis(models.AbstractModel):
    _inherit = "sc.enterprise.initialization.diagnosis"

    def _evaluate_scenario_domain(self, company):
        env = self.env
        installed_surface = load_runtime_surface(env)
        published_surface = load_published_runtime_surface(env)
        published_keys = {
            str(row.get("key") or "").strip()
            for row in (published_surface or {}).get("scenarios") or []
            if str(row.get("key") or "").strip()
        }
        installed_keys = {
            str(row.get("key") or "").strip()
            for row in installed_surface.get("scenarios") or []
            if str(row.get("key") or "").strip()
        }
        index, _by_id, _by_action = runtime_menu_scope(env, installed_surface)
        company_enabled, _choices, _scoped_index = (
            company_delivery_selection(
                env,
                company.id,
                installed_surface,
                index,
            )
        )
        enabled_keys = effective_business_scene_keys(
            installed_surface,
            index,
            company_enabled,
        )
        visible_menu_ids = set(
            env["ir.ui.menu"].with_user(env.user)._visible_menu_ids()
        )
        supported_types = set(ACTION_VIEW_RENDERER_CAPABILITIES)
        scenario_by_key = {
            str(row.get("key") or ""): row
            for row in installed_surface.get("scenarios") or []
        }
        bindings_by_scenario = {
            scenario_key: [
                row for row in scenario.get("bindings") or []
                if int(row.get("menu_id") or 0) in visible_menu_ids
            ]
            for scenario_key, scenario in scenario_by_key.items()
        }
        authorized_keys = {
            key for key, rows in bindings_by_scenario.items()
            if rows and key in enabled_keys
        }
        renderable_keys = set()
        for key in authorized_keys:
            for binding in bindings_by_scenario.get(key) or []:
                menu = env["ir.ui.menu"].sudo().browse(
                    int(binding.get("menu_id") or 0)
                ).exists()
                action = menu.action if menu else False
                modes = (
                    str(getattr(action, "view_mode", "") or "").split(",")
                    if action
                    else []
                )
                if any(
                    mode.strip() in supported_types
                    for mode in modes
                    if mode.strip()
                ):
                    renderable_keys.add(key)
                    break
        facts = [
            self._initialization_fact(
                "published_scenes",
                "已发布场景",
                "satisfied" if published_keys else "missing",
                len(published_keys),
                "企业只能启用已经发布的产品场景。",
                "published runtime surface",
                action_key="scenario.enablement",
            ),
            self._initialization_fact(
                "installed_scenes",
                "已安装场景",
                "satisfied" if installed_keys else "missing",
                len(installed_keys),
                "当前安装只提供实际存在的场景声明。",
                "installed runtime surface",
                action_key="scenario.enablement",
            ),
            self._initialization_fact(
                "company_enabled_scenes",
                "当前公司已启用场景",
                (
                    "not_applicable"
                    if not published_keys
                    else "satisfied" if enabled_keys else "missing"
                ),
                len(enabled_keys),
                "当前公司尚未启用可办理业务场景。",
                "sc.scene.company.enablement",
                action_key="scenario.enablement",
            ),
            self._initialization_fact(
                "authorized_scenes",
                "当前用户已授权场景",
                (
                    "not_applicable"
                    if not enabled_keys
                    else "satisfied" if authorized_keys else "missing"
                ),
                len(authorized_keys),
                "公司启用场景后，当前用户仍需获得对应入口授权。",
                "ir.ui.menu visible + company enablement",
                action_key="scenario.enablement",
            ),
            self._initialization_fact(
                "renderable_scenes",
                "当前用户可交付场景",
                (
                    "not_applicable"
                    if not authorized_keys
                    else "invalid" if not renderable_keys else "satisfied"
                ),
                len(renderable_keys),
                "场景关联动作至少需要一个当前 Web 客户端支持的视图类型。",
                "ir.actions.act_window.view_mode + client capabilities",
                action_key="scenario.enablement",
            ),
        ]
        return self._initialization_domain_result(
            company,
            "D-12",
            facts,
            "发布、安装、公司启用、用户授权和可渲染性分别核对，不生成全量页面契约。",
        )
