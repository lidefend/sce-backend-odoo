# -*- coding: utf-8 -*-
"""Scene delivery facts contributed to enterprise initialization D-12."""
from odoo import models

from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
    load_published_runtime_surface,
    load_maintained_runtime_surface,
    runtime_menu_scope,
)
from odoo.addons.smart_construction_core.services.enterprise_initialization_diagnosis import (
    _initialization_request_cache,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    BUSINESS_SCOPE,
    BUSINESS_PREFIX,
    CENTER_SCOPE,
    company_delivery_selection,
    effective_business_scene_keys,
)
from odoo.addons.smart_construction_scene.services.workspace_scenario_projection import (
    authorized_scene_candidates,
)
from odoo.addons.smart_core.core.native_action_view_set import (
    ACTION_VIEW_RENDERER_CAPABILITIES,
    build_action_view_set,
)
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    published_pairs,
    published_route_authority,
)


class ScEnterpriseInitializationDiagnosis(models.AbstractModel):
    _inherit = "sc.enterprise.initialization.diagnosis"

    def _company_delivery_scope(self, company):
        cache = _initialization_request_cache()
        if cache is not None and "company_delivery_scope" in cache:
            return cache["company_delivery_scope"]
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
        selection_confirmed = any(
            key.startswith(BUSINESS_PREFIX)
            or key.startswith(CENTER_SCOPE + ":")
            for key in choices
        )
        scope = {
            "installed_surface": installed_surface,
            "published_surface": published_surface,
            "published_keys": published_keys,
            "installed_keys": installed_keys,
            "index": index,
            "scoped_index": scoped_index,
            "company_enabled": company_enabled,
            "choices": choices,
            "enabled_keys": enabled_keys,
            "selection_confirmed": selection_confirmed,
        }
        if cache is not None:
            cache["company_delivery_scope"] = scope
        return scope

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
        if not scope["selection_confirmed"]:
            return {
                "scene_keys": (),
                "models": (),
            }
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
        selection_recorded = scope["selection_confirmed"]
        published_keys = scope["published_keys"]
        employee_users = self.env["hr.employee"].sudo().search([
            ("company_id", "=", company.id),
            ("active", "=", True),
            ("user_id", "!=", False),
            ("user_id.active", "=", True),
            ("user_id.company_ids", "in", [company.id]),
        ]).mapped("user_id").filtered(
            lambda user: user.has_group("base.group_user")
        )
        assignments = self.env["sc.user.role.assignment"].sudo().search([
            ("company_id", "=", company.id),
            ("state", "=", "active"),
            ("user_id", "in", employee_users.ids),
            ("user_id.active", "=", True),
            ("user_id.company_ids", "in", [company.id]),
            ("role_id.state", "=", "enabled"),
            ("role_id.current_version_id.state", "=", "published"),
            ("version_id.state", "=", "published"),
        ])
        assigned_user_ids = set(assignments.mapped("user_id").ids)
        qualified_users = employee_users.filtered(
            lambda user: user.id in assigned_user_ids
        )
        published_authorities = []
        for user in qualified_users:
            try:
                published_authorities.append(
                    published_route_authority(
                        self.env(
                            user=user.id,
                            context={
                                **self.env.context,
                                "allowed_company_ids": company.ids,
                                "company_id": company.id,
                            },
                        )
                    )
                )
            except Exception:
                # Route authority is fail-closed: one unreadable user cannot
                # manufacture an enterprise-ready result.
                continue
        scene_entries = []
        menu_refs = {}
        for location in scoped_index.values():
            placements = self._locations(location)
            if not placements:
                continue
            menu_id = int(location.get("menu_id") or 0)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            if not menu:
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
            menu_ref = "menu:%s" % menu.id
            menu_refs[menu_ref] = menu
            for key in sorted(active_keys):
                scene_entries.append({
                    "code": key,
                    "target": {"menu_xmlid": menu_ref},
                })
        authorized_keys = set()
        authorized_pairs = set()

        def resolve_menu_reference(reference, raise_if_not_found=False):
            del raise_if_not_found
            return menu_refs.get(reference, False)

        for authority in published_authorities:
            authorized_pairs.update(
                published_pairs(authority)
            )
            authorized_keys.update(
                authorized_scene_candidates(
                    entries=scene_entries,
                    authority=authority,
                    resolve_ref=resolve_menu_reference,
                )
            )
        authorized_keys &= enabled_keys
        renderability_by_key = {}
        for location in scoped_index.values():
            placements = self._locations(location)
            if not placements:
                continue
            menu_id = int(location.get("menu_id") or 0)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            action = menu.action if menu else False
            action_id = int(getattr(action, "id", 0) or 0)
            if (
                not action_id
                or (menu_id, action_id) not in authorized_pairs
            ):
                continue
            active_keys = {
                placement.get("scenario_key")
                for placement in placements
                if placement.get("scenario_key") in authorized_keys
                and placement.get("company_center_enabled", True)
                and placement.get("company_menu_enabled", True)
            }
            if not active_keys:
                continue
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
        invalid_renderable_keys = (
            authorized_keys - renderable_keys - unproven_keys
        )
        renderable_requirement = (
            "已分配员工权限的业务入口可以正常打开。"
            if authorized_keys
            and authorized_keys <= renderable_keys
            else "已分配员工权限的部分业务入口仍需检查能否正常打开。"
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
                "人员已覆盖的业务",
                (
                    "not_applicable"
                    if not enabled_keys
                    else (
                        "satisfied"
                        if enabled_keys <= authorized_keys
                        else "missing"
                    )
                ),
                {
                    "required": len(enabled_keys),
                    "available": len(enabled_keys & authorized_keys),
                    "missing": sorted(enabled_keys - authorized_keys),
                },
                {
                    "satisfied": (
                        "已选择业务均至少有一名实际员工具备办理权限。"
                    ),
                    "missing": (
                        "部分已选择业务还没有分配给实际员工。"
                        "请给员工分配对应业务角色，再检查业务入口。"
                    ),
                    "not_applicable": (
                        "当前公司尚未选择业务，暂不需要核对员工授权。"
                    ),
                },
                (
                    "active sc.user.role.assignment -> "
                    "assigned user native menu authority"
                ),
                action_key="user.role.assignment",
                issue_title="部分业务尚未分配给员工",
            ),
            self._initialization_fact(
                "renderable_scenes",
                "已分配业务可打开",
                (
                    "not_applicable"
                    if not authorized_keys
                    else "invalid"
                    if invalid_renderable_keys
                    else "runtime_dependent"
                    if unproven_keys
                    else (
                        "satisfied"
                        if authorized_keys <= renderable_keys
                        else "invalid"
                    )
                ),
                {
                    "renderable": len(renderable_keys),
                    "runtime_dependent": len(unproven_keys),
                    "invalid": len(invalid_renderable_keys),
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
                        "目前没有分配给员工并已覆盖的业务。"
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
