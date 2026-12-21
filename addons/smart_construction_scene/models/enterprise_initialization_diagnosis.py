# -*- coding: utf-8 -*-
"""Scene delivery facts contributed to enterprise initialization D-12."""
from odoo import models

from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
    load_published_runtime_surface,
    load_maintained_runtime_surface,
    runtime_menu_scope,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    BUSINESS_SCOPE,
    BUSINESS_PREFIX,
    CENTER_SCOPE,
    company_delivery_selection,
    effective_business_scene_keys,
)
from odoo.addons.smart_core.core.native_action_view_set import (
    ACTION_VIEW_RENDERER_CAPABILITIES,
    build_action_view_set,
)


class ScEnterpriseInitializationDiagnosis(models.AbstractModel):
    _inherit = "sc.enterprise.initialization.diagnosis"

    def _company_delivery_scope(self, company):
        env = self.env
        installed_surface = load_maintained_runtime_surface(env)
        published_surface = load_published_runtime_surface(env)
        published_keys = {
            str(row.get("key") or "").strip()
            for row in (published_surface or {}).get("scenarios") or []
            if str(row.get("key") or "").strip()
            and str(row.get("enablement_scope") or BUSINESS_SCOPE)
            == BUSINESS_SCOPE
        }
        installed_keys = {
            str(row.get("key") or "").strip()
            for row in installed_surface.get("scenarios") or []
            if str(row.get("key") or "").strip()
            and str(row.get("enablement_scope") or BUSINESS_SCOPE)
            == BUSINESS_SCOPE
        }
        index, _by_id, _by_action = runtime_menu_scope(
            env,
            installed_surface,
        )
        company_enabled, choices, scoped_index = company_delivery_selection(
            env,
            company.id,
            installed_surface,
            index,
        )
        # Company selection and native menu resolution are evaluated only on
        # installed declarations. A scene becomes applicable only when the
        # same scene identity is also present in the published product and has
        # at least one placement in the resolved/scoped index.
        enabled_keys = (
            effective_business_scene_keys(
                installed_surface,
                scoped_index,
                company_enabled,
            )
            & published_keys
            & installed_keys
        )
        return {
            "installed_surface": installed_surface,
            "published_surface": published_surface,
            "published_keys": published_keys,
            "installed_keys": installed_keys,
            "index": index,
            "scoped_index": scoped_index,
            "company_enabled": company_enabled,
            "choices": choices,
            "enabled_keys": enabled_keys,
        }

    @staticmethod
    def _locations(location):
        candidates = location.get("scenario_locations")
        if isinstance(candidates, list) and candidates:
            return [
                row for row in candidates
                if isinstance(row, dict)
            ]
        if location.get("location") == "scenario":
            return [location]
        return []

    def _company_business_scope(self, company):
        scope = self._company_delivery_scope(company)
        enabled_keys = scope["enabled_keys"]
        models = set()
        for location in scope["scoped_index"].values():
            placements = self._locations(location)
            if not placements:
                continue
            if not any(
                placement.get("scenario_key") in enabled_keys
                and placement.get("company_center_enabled", True)
                and placement.get("company_menu_enabled", True)
                for placement in placements
            ):
                continue
            menu = self.env["ir.ui.menu"].sudo().browse(
                int(location.get("menu_id") or 0)
            ).exists()
            action = menu.action if menu else False
            model_name = str(
                getattr(action, "res_model", "")
                or getattr(getattr(action, "model_id", False), "model", "")
                or ""
            )
            if model_name:
                models.add(model_name)
        return {
            "scene_keys": tuple(sorted(enabled_keys)),
            "models": tuple(sorted(models)),
        }

    @staticmethod
    def _action_renderability(action):
        if not action or action._name != "ir.actions.act_window":
            return "runtime_dependent"
        view_set = build_action_view_set(
            views=action.views,
            view_mode=action.view_mode,
            action_view_id=action.view_id.id if action.view_id else 0,
            action_view_type=action.view_id.type if action.view_id else "",
        )
        supported_types = set(ACTION_VIEW_RENDERER_CAPABILITIES)
        if any(
            row.get("source") == "action_views"
            and row.get("viewType") in supported_types
            for row in view_set.get("orderedViews") or []
        ):
            return "renderable"
        return "invalid"

    def _evaluate_scenario_domain(self, company):
        scope = self._company_delivery_scope(company)
        installed_surface = scope["installed_surface"]
        published_surface = scope["published_surface"]
        scoped_index = scope["scoped_index"]
        enabled_keys = scope["enabled_keys"]
        selection_recorded = any(
            key.startswith(BUSINESS_PREFIX)
            or key.startswith(CENTER_SCOPE + ":")
            for key in scope["choices"]
        )
        published_keys = scope["published_keys"]
        visible_menu_ids = set(
            self.env["ir.ui.menu"].with_user(self.env.user)._visible_menu_ids()
        )
        authorized_keys = set()
        renderability_by_key = {}
        for location in scoped_index.values():
            placements = self._locations(location)
            if not placements:
                continue
            menu_id = int(location.get("menu_id") or 0)
            if menu_id not in visible_menu_ids:
                continue
            active_keys = {
                placement.get("scenario_key")
                for placement in placements
                if placement.get("scenario_key") in enabled_keys
                and placement.get("company_center_enabled", True)
                and placement.get("company_menu_enabled", True)
            }
            if not active_keys:
                continue
            authorized_keys.update(active_keys)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            action = menu.action if menu else False
            status = self._action_renderability(action)
            for key in active_keys:
                current = renderability_by_key.get(key)
                rank = {
                    "invalid": 0,
                    "runtime_dependent": 1,
                    "renderable": 2,
                }
                if current and rank[current] >= rank[status]:
                    continue
                renderability_by_key[key] = status
        renderable_keys = {
            key
            for key, status in renderability_by_key.items()
            if status == "renderable"
        }
        unproven_keys = {
            key
            for key, status in renderability_by_key.items()
            if status == "runtime_dependent"
        }
        renderable_requirement = (
            "当前用户已授权的场景均可交付。"
            if authorized_keys
            and len(renderable_keys) == len(authorized_keys)
            else "当前用户已授权的场景中有部分具备交付能力，其余仍需核对。"
        )
        installed_business_keys = scope["installed_keys"]
        facts = [
            self._initialization_fact(
                "published_scenes",
                "已发布场景",
                "satisfied" if published_keys else "missing",
                len(published_keys),
                {
                    "satisfied": "已发布产品场景可供交付。",
                    "missing": "当前没有已发布场景，无法启用业务入口。",
                },
                "published runtime surface",
            ),
            self._initialization_fact(
                "installed_scenes",
                "已安装场景",
                "satisfied" if installed_business_keys else "missing",
                len(installed_business_keys),
                {
                    "satisfied": "当前安装包含可核对的业务场景声明。",
                    "missing": "当前安装未提供可交付的业务场景声明。",
                },
                "maintained installed runtime surface",
            ),
            self._initialization_fact(
                "company_enabled_scenes",
                "企业业务范围",
                (
                    "not_applicable"
                    if not published_keys
                    else (
                        "satisfied"
                        if selection_recorded and enabled_keys
                        else "missing"
                    )
                ),
                len(enabled_keys),
                {
                    "satisfied": "企业已选择准备使用的业务。",
                    "missing": (
                        "请先选择企业准备使用的业务中心。"
                    ),
                    "not_applicable": (
                        "当前没有可发布的业务场景，无需启用。"
                    ),
                },
                "sc.scene.company.enablement",
                action_key="scenario.enablement",
                observed_label=(
                    "已选择 %s 项业务" % len(enabled_keys)
                    if selection_recorded
                    else "尚未选择企业业务范围"
                ),
                issue_title="尚未选择企业业务范围",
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
                {
                    "satisfied": "当前用户已获得已启用场景的入口授权。",
                    "missing": (
                        "企业已选择业务，但还没有给员工分配对应角色。"
                        "请先分配角色，再检查业务入口。"
                    ),
                    "not_applicable": (
                        "当前公司尚未启用场景，暂不需要核对用户授权。"
                    ),
                },
                "ir.ui.menu visible + company enablement",
                action_key="user.role.assignment",
            ),
            self._initialization_fact(
                "renderable_scenes",
                "当前用户可交付场景",
                (
                    "not_applicable"
                    if not authorized_keys
                    else "satisfied"
                    if renderable_keys
                    else "runtime_dependent"
                    if unproven_keys
                    else "invalid"
                ),
                {
                    "renderable": len(renderable_keys),
                    "runtime_dependent": len(unproven_keys),
                    "authorized": len(authorized_keys),
                },
                {
                    "satisfied": renderable_requirement,
                    "invalid": (
                        "已授权场景没有可渲染的有效 Action View。"
                    ),
                    "runtime_dependent": (
                        "部分已授权场景需要结合办理时视图解析，"
                        "当前不能静态确认全部交付能力。"
                    ),
                    "not_applicable": (
                        "当前用户没有已授权场景，暂不需要核对交付能力。"
                    ),
                },
                "ir.actions.act_window.views + client capabilities",
            ),
        ]
        return self._initialization_domain_result(
            company,
            "D-12",
            facts,
            "确认企业选择了哪些业务，以及员工是否已有对应业务入口。",
        )
