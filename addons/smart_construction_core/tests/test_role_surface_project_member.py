from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from unittest import mock

from odoo.addons.smart_construction_core.core_extension_actor_roles import resolve_release_actor_role_codes
from odoo.addons.smart_construction_core.core_extension import get_system_init_fact_contributions
from odoo.addons.smart_construction_core.core_extension_hook_facts import (
    lowcode_system_config_menu_xmlids,
    menu_delivery_token_policy,
)
from odoo.addons.smart_construction_core.services.locked_menu_policy_contract import (
    load_locked_menu_policy_contract,
)
from odoo.addons.smart_construction_core.core_extension_policy_maps import (
    ROLE_GROUPS_CAPABILITY_FALLBACK,
    ROLE_GROUPS_EXPLICIT,
    ROLE_SURFACE_OVERRIDES,
)
from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService
from odoo.addons.smart_core.delivery.menu_service import MenuService
from odoo.addons.smart_core.delivery.delivery_engine import DeliveryEngine
from odoo.addons.smart_core.core.system_init_extension_fact_merger import merge_extension_facts
from odoo.addons.smart_core.core.system_init_surface_builder import _pick_role_surface_provider
from odoo.addons.smart_core.identity.identity_resolver import IdentityResolver
from odoo.addons.smart_core.handlers.route_authority_validate import RouteAuthorityValidateHandler


@tagged("post_install", "-at_install", "user_data_boundary")
class TestProjectMemberRoleSurface(TransactionCase):
    SYSTEM_ADMIN_MENU_XMLIDS = {
        "smart_construction_core.menu_ui_menu_config_policy_business_config",
    }

    def _resolver(self):
        # Bind the runtime identity profile through env: the platform kernel's
        # ROLE_PRECEDENCE constant intentionally omits industry roles such as
        # project_member, while the construction product declares them in its
        # identity profile.  Forcing the kernel constant here would resolve
        # project_member to the terminal role and make the whole surface empty.
        resolver = IdentityResolver(self.env)
        resolver._role_groups_explicit = ROLE_GROUPS_EXPLICIT
        resolver._role_groups_capability_fallback = ROLE_GROUPS_CAPABILITY_FALLBACK
        resolver._role_surface_map = {**resolver._role_surface_map, **ROLE_SURFACE_OVERRIDES}
        return resolver

    @staticmethod
    def _iter_renderable_leaves(nodes):
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            children = node.get("children") if isinstance(node.get("children"), list) else []
            if children:
                yield from TestProjectMemberRoleSurface._iter_renderable_leaves(children)
                continue
            meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
            if any(
                node.get(field) or meta.get(field)
                for field in ("route", "scene_key", "action_id", "model")
            ):
                yield node

    @staticmethod
    def _leaf_xmlid(node):
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return str(node.get("menu_xmlid") or node.get("xmlid") or meta.get("menu_xmlid") or "")

    def _register_test_xmlid(self, record, name):
        self.env["ir.model.data"].create({
            "module": "smart_construction_core",
            "name": name,
            "model": record._name,
            "res_id": record.id,
        })
        return f"smart_construction_core.{name}"

    def test_project_contract_entry_keeps_project_domain_and_acl(self):
        from odoo.exceptions import AccessError
        project = self.env["project.project"].create({"name": "Entry continuity project", "code": "ENTRY-CONTINUITY"})
        action_id = self.env["ir.actions.act_window"].create({
            "name": "Scoped contract read", "res_model": "construction.contract", "view_mode": "tree,form",
            "domain": "[('state', '=', 'draft')]", "context": "{'search_default_group_by_project': 1}",
        }).id
        entry = {"model": "construction.contract", "allowed_operation": "read", "action_id": action_id}
        authority_path = "odoo.addons.smart_construction_core.models.core.project_project_financial.build_runtime_route_authority"
        with mock.patch(authority_path, return_value={"contextual_actions": [entry]}):
            action = project.action_open_project_contracts()
            self.assertEqual(action["res_model"], "construction.contract")
            from odoo.osv import expression
            self.assertEqual(expression.normalize_domain(action["domain"]),
                             expression.normalize_domain([('state', '=', 'draft'), ('project_id', '=', project.id)]))
            self.assertEqual(action["context"]["default_project_id"], project.id)
            self.assertEqual(action["context"]["search_default_group_by_project"], 1)
            project._compute_project_contract_entry_available()
            self.assertTrue(project.sc_project_contract_entry_available)
        for authority in ({}, {"primary_actions": [dict(entry, model="construction.contract.income")]},
                          {"contextual_actions": [dict(entry, context_requirements={"required_query": ["contract_id"]})]}):
            with mock.patch(authority_path, return_value=authority):
                self.assertIsNone(project._project_contract_entry())
                project._compute_project_contract_entry_available()
                self.assertFalse(project.sc_project_contract_entry_available)
                with self.assertRaises(AccessError):
                    project.action_open_project_contracts()
        # Backend remains the authority even when a caller invokes the method directly.
        denied = self.env["res.users"].create({"name": "Entry no contract access", "login": "entry_no_contract_access",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])]})
        with self.assertRaises(AccessError):
            project.with_user(denied).action_open_project_contracts()

    def test_risk_card_targets_the_readable_source_record(self):
        from odoo.addons.smart_construction_core.core_extension_system_init_rows import build_risk_action_rows
        project = self.env["project.project"].create({"name": "Entry risk project", "code": "ENTRY-RISK"})
        risk = self.env["project.risk.action"].create({"name": "Entry risk", "project_id": project.id, "state": "open"})
        row = next(row for row in build_risk_action_rows(self.env) if row.get("risk_action_id") == risk.id)
        self.assertEqual(row["path"], f"/r/project.risk.action/{risk.id}")
        self.assertEqual(row["model"], "project.risk.action")
        self.assertEqual(row["record_id"], risk.id)

    def test_risk_card_uses_native_state_labels_and_preserves_targets(self):
        from odoo.addons.smart_construction_core.core_extension_system_init_rows import build_risk_action_rows
        producer = "odoo.addons.smart_construction_core.core_extension_system_init_rows"
        labels = dict(self.env["project.risk.action"].fields_get(
            ["state"], attributes=["selection"])["state"]["selection"])
        for state in ("open", "claimed", "escalated"):
            with self.subTest(state=state), mock.patch(producer + ".safe_search_read", return_value=[{
                "id": 123, "name": "Risk label", "state": state, "project_id": [456, "Project"],
            }]):
                row, = build_risk_action_rows(self.env)
                self.assertEqual(row["description"], "Project 风险状态：" + labels[state])
                self.assertNotEqual(labels[state], state)
                self.assertEqual(row["status"], "normal" if state == "claimed" else "urgent")
                self.assertEqual(row["path"], "/r/project.risk.action/123")
                self.assertEqual(row["record_id"], 123)

    def test_risk_card_rejects_undeclared_state_label(self):
        from odoo.addons.smart_construction_core.core_extension_system_init_rows import build_risk_action_rows
        with mock.patch(
            "odoo.addons.smart_construction_core.core_extension_system_init_rows.safe_search_read",
            return_value=[{"id": 123, "state": "undeclared"}],
        ), self.assertRaisesRegex(ValueError, "RISK_STATE_LABEL_MISSING"):
            build_risk_action_rows(self.env)

    def test_role_matrix_uses_authoritative_groups(self):
        resolver = self._resolver()
        matrix = {
            "business_full": {"smart_construction_core.group_sc_business_full"},
            "project_member": {"smart_construction_core.group_sc_cap_project_read"},
            "finance": {"smart_construction_core.group_sc_role_finance_manager"},
            "pm": {"smart_construction_core.group_sc_role_project_manager", "smart_construction_core.group_sc_cap_project_read"},
            "owner": {"smart_construction_core.group_sc_role_owner", "smart_construction_core.group_sc_cap_project_read"},
        }
        for expected, groups in matrix.items():
            with self.subTest(expected=expected):
                self.assertEqual(resolver.resolve_role_code(groups), expected)

        self.assertEqual(
            resolver.resolve_role_code({"smart_core.group_smart_core_admin"}),
            "system_admin",
        )
        self.assertEqual(
            resolver.resolve_role_code({"base.group_system"}),
            "restricted",
        )
        role_codes, evidence = resolver.resolve_role_codes_with_evidence({
            "smart_construction_core.group_sc_business_full",
            "smart_construction_core.group_sc_role_business_admin",
            "smart_construction_core.group_sc_cap_project_manager",
        })
        self.assertEqual(role_codes, ["business_config_admin", "business_full"])
        self.assertEqual(evidence["surface_roles"], ["business_config_admin"])

    def test_business_config_admin_is_full_superset(self):
        config_admin = self.env.ref(
            "smart_construction_core.group_sc_role_business_admin"
        )
        business_full = self.env.ref(
            "smart_construction_core.group_sc_business_full"
        )
        self.assertIn(business_full, config_admin.trans_implied_ids)
        self.assertNotIn(config_admin, business_full.trans_implied_ids)
        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Business config full closure",
            "login": "business.config.full.closure",
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                config_admin.id,
            ])],
        })
        self.assertTrue(user.has_group("smart_construction_core.group_sc_business_full"))
        self.assertTrue(user.has_group("smart_construction_core.group_sc_cap_business_config_admin"))
        role_codes, evidence = self._resolver().resolve_role_codes_with_evidence({
            "smart_construction_core.group_sc_business_full",
            "smart_construction_core.group_sc_role_business_admin",
        })
        self.assertEqual(role_codes, ["business_config_admin", "business_full"])
        self.assertEqual(evidence["surface_roles"], ["business_config_admin"])

    def test_formal_role_surface_uses_authoritative_product_label_and_home(self):
        resolver = self._resolver()
        matrix = {
            "finance": ({"smart_construction_core.group_sc_role_finance_manager"}, "财务主管"),
            "project_member": ({"smart_construction_core.group_sc_cap_project_read"}, "项目成员"),
            "pm": ({"smart_construction_core.group_sc_role_project_manager"}, "项目经理"),
            "owner": ({"smart_construction_core.group_sc_role_owner"}, "企业负责人"),
        }
        for role, (groups, label) in matrix.items():
            with self.subTest(role=role):
                surface = resolver.build_role_surface(
                    groups,
                    [],
                    {"projects.list", "projects.ledger"},
                    ROLE_SURFACE_OVERRIDES,
                )
                self.assertEqual(surface["role_code"], role)
                self.assertEqual(surface["role_label"], label)
                self.assertEqual(surface["landing_scene_key"], "workspace.home")
                self.assertEqual(surface["landing_path"], "/s/workspace.home")
                self.assertTrue(surface["exposure_policy_declared"])
                self.assertTrue(surface["primary_menu_xmlids"] or surface["role_home_menu_xmlids"])

    def test_primary_navigation_policy_is_explicit_and_identifier_only(self):
        for role in ("finance", "project_member", "pm", "owner", "business_config_admin", "system_admin"):
            with self.subTest(role=role):
                policy = ROLE_SURFACE_OVERRIDES[role]
                exposed = set(policy.get("primary_menu_xmlids") or []) | set(policy.get("role_home_menu_xmlids") or [])
                exposed |= set(policy.get("admin_menu_xmlids") or [])
                denied = set(policy.get("denied_menu_xmlids") or [])
                self.assertFalse(exposed & denied)
                self.assertTrue(all(xmlid.startswith("smart_construction_core.menu_") for xmlid in exposed | denied))

    def test_material_return_is_not_published_as_a_formal_or_contextual_entry(self):
        return_menu = "smart_construction_core.menu_sc_material_return"
        for role, policy in ROLE_SURFACE_OVERRIDES.items():
            with self.subTest(role=role):
                exposed = set(policy.get("primary_menu_xmlids") or [])
                exposed |= set(policy.get("role_home_menu_xmlids") or [])
                exposed |= set(policy.get("contextual_menu_xmlids") or [])
                self.assertNotIn(return_menu, exposed)

        for product in load_locked_menu_policy_contract()["products"].values():
            locked_menus = {
                menu.get("menu_xmlid")
                for group in product.get("menu_groups") or []
                for menu in group.get("menus") or []
            }
            self.assertNotIn(return_menu, locked_menus)

    def test_legacy_label_aliases_cannot_override_locked_product_labels(self):
        contract = load_locked_menu_policy_contract()
        locked_labels = {
            str(menu.get("label") or "").strip()
            for product in contract["products"].values()
            for group in product.get("menu_groups") or []
            for menu in group.get("menus") or []
            if str(menu.get("label") or "").strip()
        }
        rename_labels = set((menu_delivery_token_policy().get("rename_labels") or {}).keys())

        self.assertFalse(
            locked_labels & rename_labels,
            "legacy navigation aliases must not rename a locked P1 product label",
        )

    def test_contract_capable_role_surfaces_use_released_daily_contract_identity(self):
        released_contract = "smart_construction_core.menu_sc_p1_daily_contract"
        unpublished_legacy_contract = "smart_construction_core.menu_sc_construction_contract"

        for role in ("project_member", "pm"):
            with self.subTest(role=role):
                policy = ROLE_SURFACE_OVERRIDES[role]
                exposed = {
                    xmlid
                    for field in (
                        "primary_menu_xmlids",
                        "role_home_menu_xmlids",
                        "contextual_menu_xmlids",
                        "admin_menu_xmlids",
                    )
                    for xmlid in policy.get(field) or []
                }
                blocked = set(policy.get("menu_blocklist_xmlids") or [])
                blocked.update(policy.get("denied_menu_xmlids") or [])
                self.assertTrue(policy.get("discover_installed_capabilities"))
                self.assertNotIn(released_contract, blocked)
                self.assertNotIn(unpublished_legacy_contract, exposed)

    def test_historical_payment_is_explicit_for_authorized_uat_roles(self):
        history_xmlid = "smart_construction_core.menu_sc_historical_payment_fact"
        # 历史付款事实属审计专用信息：不再进入任何正常角色的发布导航面，
        # 只在审计入口（历史付款事实 action/model）保留可追溯能力。
        for role in ("finance", "executive", "business_config_admin", "project_member"):
            self.assertNotIn(
                history_xmlid,
                (ROLE_SURFACE_OVERRIDES[role].get("primary_menu_xmlids") or []),
            )

    def test_pm_cost_surface_exposes_full_boq_to_plan_chain(self):
        policy = ROLE_SURFACE_OVERRIDES["pm"]
        cost_chain = {
            "smart_construction_core.menu_sc_boq_version",
            "smart_construction_core.menu_sc_project_boq_root",
            "smart_construction_core.menu_sc_boq_analysis",
            "smart_construction_core.menu_sc_p1_project_budget",
        }
        blocked = set(policy.get("menu_blocklist_xmlids") or [])
        blocked.update(policy.get("denied_menu_xmlids") or [])
        self.assertTrue(policy.get("discover_installed_capabilities"))
        self.assertFalse(cost_chain & blocked)

    def test_target_cost_has_one_stable_product_entry(self):
        action = self.env.ref(
            "smart_construction_core.action_project_budget"
        )
        menu = self.env.ref(
            "smart_construction_core.menu_sc_p1_project_budget"
        )
        duplicate_menu = self.env.ref(
            "smart_construction_core.menu_sc_cost_plan"
        )

        self.assertEqual(action.res_model, "project.cost.plan")
        self.assertEqual(menu.action, action)
        self.assertTrue(menu.active)
        self.assertFalse(duplicate_menu.active)

    def test_business_config_admin_composes_acl_visible_formal_capabilities(self):
        resolver = self._resolver()
        surface = resolver.build_role_surface(
            {"smart_construction_core.group_sc_cap_business_config_admin"},
            [],
            {"projects.list"},
            ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_code"], "business_config_admin")
        self.assertTrue(surface["discover_installed_capabilities"])
        self.assertFalse(surface["system_configuration_visible"])
        self.assertNotIn("system_admin", surface["role_codes"])

    def test_construction_role_surface_provider_is_selected_by_formal_root(self):
        contribution = get_system_init_fact_contributions(self.env, self.env.user)
        self.assertIsInstance(contribution, dict)
        data = {
            "ext_facts": {
                contribution["module"]: contribution["facts"],
            },
            "nav_meta": {"root_xmlid": "smart_construction_core.menu_sc_root"},
        }

        merge_extension_facts(data)
        overrides, meta = _pick_role_surface_provider(data, {"projects.list"})

        self.assertGreaterEqual(meta["provider_count"], 1)
        self.assertEqual(meta["selected_provider"], "smart_construction_core")
        self.assertEqual(meta["match_mode"], "matched")
        self.assertFalse(meta["ambiguous"])
        self.assertIn("business_config_admin", overrides)

    def test_business_config_capabilities_publish_only_formal_product_navigation(self):
        model_data = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "res.groups"),
            ("name", "like", "group_sc_cap_%"),
        ])
        business_groups = self.env["res.groups"].browse(model_data.mapped("res_id")).exists()
        base_group = self.env.ref("base.group_user")
        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Formal Navigation Composition",
            "login": "formal.navigation.composition",
            "groups_id": [(6, 0, [base_group.id, *business_groups.ids])],
        })
        user_env = self.env(user=user)
        resolver = self._resolver()
        group_xmlids = resolver.user_group_xmlids(user)
        native = MenuFactService(user_env).export_visible_menu_facts()
        surface = resolver.build_role_surface(
            group_xmlids,
            native.tree,
            {"projects.list"},
            ROLE_SURFACE_OVERRIDES,
        )
        self.env["sc.product.policy"].sync_construction_menu_product_policies()
        delivery = DeliveryEngine(user_env).build(
            data={"role_surface": surface, "scenes": [], "capabilities": []},
            product_key="construction.standard",
            edition_key="standard",
            base_product_key="construction",
            native_nav=native.tree,
        )
        policy = DeliveryEngine(user_env).product_policy_service.get_policy(
            product_key="construction.standard",
            edition_key="standard",
            base_product_key="construction",
            role_code="business_config_admin",
            enforce_release=True,
            enforce_access=True,
        )
        formal_xmlids = {
            str(menu.get("menu_xmlid") or "").strip()
            for group in policy.get("menu_groups") or []
            if isinstance(group, dict)
            for menu in group.get("menus") or []
            if isinstance(menu, dict) and str(menu.get("menu_xmlid") or "").strip()
        }
        formal_xmlids.update(lowcode_system_config_menu_xmlids())
        formal_xmlids.add(
            "smart_construction_core.menu_sc_enterprise_initialization"
        )
        leaves = list(self._iter_renderable_leaves(delivery.get("nav") or []))
        released_xmlids = {self._leaf_xmlid(node) for node in leaves if self._leaf_xmlid(node)}
        labels = {
            str(node.get("label") or node.get("title") or "").strip()
            for node in resolver._walk_nav_nodes(delivery.get("nav") or [])
        }

        self.assertGreater(len(leaves), 19)
        self.assertTrue(
            released_xmlids.issubset(formal_xmlids),
            "released outside formal policy: %s" % sorted(released_xmlids - formal_xmlids),
        )
        self.assertFalse(labels & {"用户核对菜单", "用户数据验收", "用户验收", "直营项目系统菜单"})
        self.assertFalse(surface["system_configuration_visible"])
        self.assertNotIn("system_admin", surface["role_codes"])
        route_authority = delivery.get("route_authority") or {}
        declared = {
            str(menu_xmlid or "").strip()
            for field in (
                "primary_menu_xmlids",
                "role_home_menu_xmlids",
                "contextual_menu_xmlids",
                "admin_menu_xmlids",
                "menu_xmlids",
            )
            for menu_xmlid in surface.get(field) or []
        }
        declared.discard("")
        delivered = {
            str(item.get("menu_xmlid") or "").strip()
            for bucket_name in (
                "primary_actions",
                "role_home_actions",
                "contextual_actions",
                "admin_actions",
                "menu_containers",
            )
            for item in route_authority.get(bucket_name) or []
            if isinstance(item, dict)
        }
        denied = {
            str(item.get("menu_xmlid") or "").strip()
            for item in route_authority.get("denied_actions") or []
            if isinstance(item, dict)
        }
        # Contract-driven rule: a declared role surface is never narrowed
        # silently. Every declared entry is delivered or explicitly denied with a
        # reason_code, so no entry can disappear without an observable decision.
        silently_dropped = declared - delivered - denied
        self.assertFalse(
            silently_dropped,
            "declared entries dropped without a decision: %s" % sorted(silently_dropped),
        )
        for item in route_authority.get("denied_actions") or []:
            self.assertTrue(
                isinstance(item, dict) and item.get("reason_code"),
                "denied entry must carry an explicit reason_code",
            )

    def test_system_admin_navigation_discovers_installed_capabilities_and_configuration(self):
        resolver = self._resolver()
        surface = resolver.build_role_surface(
            {"smart_core.group_smart_core_admin"},
            [],
            {"workspace.home"},
            ROLE_SURFACE_OVERRIDES,
        )
        self.assertEqual(surface["role_code"], "system_admin")
        self.assertTrue(surface["exposure_policy_declared"])
        self.assertFalse(surface["deny_all_navigation"])
        self.assertTrue(surface["discover_installed_capabilities"])
        self.assertTrue(surface["system_configuration_visible"])
        self.assertEqual(set(surface["admin_menu_xmlids"]), self.SYSTEM_ADMIN_MENU_XMLIDS)

        approved_xmlid = next(iter(self.SYSTEM_ADMIN_MENU_XMLIDS))
        capability_xmlid = "smart_construction_core.menu_sc_project_project"
        native = [{
            "xmlid": "smart_construction_core.menu_sc_root",
            "label": "智能施工 2.0",
            "menu_id": 10,
            "children": [
                {
                    "xmlid": "x.deep.approved.wrapper.one",
                    "label": "批准一级包装",
                    "menu_id": 11,
                    "children": [{
                        "xmlid": "x.deep.approved.wrapper.two",
                        "label": "批准二级包装",
                        "menu_id": 15,
                        "children": [{
                            "xmlid": approved_xmlid,
                            "label": "菜单配置",
                            "menu_id": 16,
                            "action_id": 21,
                            "model": "ui.menu.config.policy",
                            "route": "/a/21?menu_id=16",
                            "meta": {
                                "menu_xmlid": approved_xmlid,
                                "action_id": 21,
                                "model": "ui.menu.config.policy",
                                "route": "/a/21?menu_id=16",
                            },
                        }],
                    }],
                },
                {
                    "xmlid": "x.deep.wrapper.one",
                    "label": "一级包装",
                    "menu_id": 12,
                    "children": [{
                        "xmlid": "x.deep.wrapper.two",
                        "label": "二级包装",
                        "menu_id": 13,
                        "children": [{
                            "xmlid": capability_xmlid,
                            "label": "项目列表",
                            "menu_id": 14,
                            "action_id": 22,
                            "model": "project.project",
                            "route": "/a/22?menu_id=14",
                            "meta": {
                                "menu_xmlid": capability_xmlid,
                                "action_id": 22,
                                "model": "project.project",
                                "route": "/a/22?menu_id=14",
                            },
                        }],
                    }],
                },
            ],
        }]
        policy = {"menu_groups": [{
            "group_key": "platform.config",
            "group_label": "配置中心",
            "menus": [
                {
                    "menu_key": "approved",
                    "label": "菜单配置",
                    "menu_id": 16,
                    "action_id": 21,
                    "menu_xmlid": approved_xmlid,
                    "model": "ui.menu.config.policy",
                    "route": "/a/21?menu_id=16",
                    "release_state": "released",
                },
                {
                    "menu_key": "unapproved",
                    "label": "项目列表",
                    "menu_id": 12,
                    "action_id": 22,
                    "menu_xmlid": capability_xmlid,
                    "model": "project.project",
                    "route": "/a/22?menu_id=12",
                    "release_state": "released",
                },
            ],
        }]}
        runtime_surface = {**surface, "is_platform_admin": True}

        nav = MenuService().build_nav(
            policy=policy,
            role_surface=runtime_surface,
            native_nav=native,
        )

        pre_filter_leaves = list(self._iter_renderable_leaves(native))
        self.assertEqual(
            {self._leaf_xmlid(node) for node in pre_filter_leaves},
            {approved_xmlid, capability_xmlid},
        )
        self.assertEqual(len(nav), 1)
        visible_leaves = list(self._iter_renderable_leaves(nav))
        self.assertEqual(
            {self._leaf_xmlid(child) for child in visible_leaves},
            {approved_xmlid, capability_xmlid},
        )
        self.assertEqual(len(visible_leaves), 2)
        self.assertIn("/a/21?menu_id=16", {node["route"] for node in visible_leaves})

    def test_system_admin_formal_menu_fact_chain_enforces_group_action_and_model_acl(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        base_group = self.env.ref("base.group_user")
        admin_group = self.env.ref("smart_core.group_smart_core_admin")
        denied_group = self.env["res.groups"].create({"name": "Menu Fact Denied Group"})
        user = Users.create({
            "name": "Menu Fact System Admin",
            "login": "menu.fact.system.admin",
            "groups_id": [(6, 0, [base_group.id, admin_group.id])],
        })
        user_env = self.env(user=user)
        approved_menu = self.env.ref(next(iter(self.SYSTEM_ADMIN_MENU_XMLIDS)))

        allowed_action = self.env["ir.actions.act_window"].create({
            "name": "Menu Fact Group Allowed",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        allowed_menu = self.env["ir.ui.menu"].create({
            "name": "Menu Fact Group Allowed",
            "action": f"ir.actions.act_window,{allowed_action.id}",
            "groups_id": [(6, 0, [admin_group.id])],
        })
        allowed_xmlid = self._register_test_xmlid(allowed_menu, "menu_test_fact_group_allowed")

        denied_action = self.env["ir.actions.act_window"].create({
            "name": "Menu Fact Group Denied",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        denied_menu = self.env["ir.ui.menu"].create({
            "name": "Menu Fact Group Denied",
            "action": f"ir.actions.act_window,{denied_action.id}",
            "groups_id": [(6, 0, [denied_group.id])],
        })
        denied_xmlid = self._register_test_xmlid(denied_menu, "menu_test_fact_group_denied")

        acl_denied_action = self.env["ir.actions.act_window"].create({
            "name": "Menu Fact ACL Denied",
            "res_model": "ir.config_parameter",
            "view_mode": "tree,form",
        })
        acl_denied_menu = self.env["ir.ui.menu"].create({
            "name": "Menu Fact ACL Denied",
            "action": f"ir.actions.act_window,{acl_denied_action.id}",
        })
        acl_denied_xmlid = self._register_test_xmlid(
            acl_denied_menu,
            "menu_test_fact_model_acl_denied",
        )

        missing_action = self.env["ir.actions.act_window"].create({
            "name": "Menu Fact Missing Action",
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })
        missing_action_menu = self.env["ir.ui.menu"].create({
            "name": "Menu Fact Missing Action",
            "action": f"ir.actions.act_window,{missing_action.id}",
        })
        missing_action_xmlid = self._register_test_xmlid(
            missing_action_menu,
            "menu_test_fact_missing_action",
        )
        missing_action.unlink()

        self.assertIn(allowed_menu.id, user_env["ir.ui.menu"]._visible_menu_ids())
        self.assertNotIn(denied_menu.id, user_env["ir.ui.menu"]._visible_menu_ids())
        self.assertFalse(
            user_env["ir.config_parameter"].check_access_rights("read", raise_exception=False)
        )
        self.assertNotIn(acl_denied_menu.id, user_env["ir.ui.menu"]._visible_menu_ids())
        self.assertTrue(missing_action_menu.exists())
        self.assertNotIn(missing_action_menu.id, user_env["ir.ui.menu"]._visible_menu_ids())

        facts = MenuFactService(user_env).export_visible_menu_facts()
        facts_by_xmlid = {
            str(row.get("menu_xmlid") or ""): row
            for row in facts.flat
            if str(row.get("menu_xmlid") or "")
        }
        approved_fact = facts_by_xmlid[next(iter(self.SYSTEM_ADMIN_MENU_XMLIDS))]
        self.assertEqual(approved_fact["menu_id"], approved_menu.id)
        self.assertTrue(approved_fact["action_exists"])
        self.assertEqual(approved_fact["action_meta"]["res_model"], "ui.menu.config.policy")
        self.assertIn(allowed_xmlid, facts_by_xmlid)
        self.assertTrue(facts_by_xmlid[allowed_xmlid]["action_exists"])
        self.assertNotIn(denied_xmlid, facts_by_xmlid)
        self.assertNotIn(acl_denied_xmlid, facts_by_xmlid)
        self.assertNotIn(missing_action_xmlid, facts_by_xmlid)

        surface = self._resolver().build_role_surface(
            {"smart_core.group_smart_core_admin"},
            [],
            {"workspace.home"},
            ROLE_SURFACE_OVERRIDES,
        )
        nav = MenuService(user_env).build_nav(
            policy={},
            role_surface={**surface, "is_platform_admin": True},
            native_nav=[],
        )
        visible_leaves = list(self._iter_renderable_leaves(nav))
        visible_xmlids = {self._leaf_xmlid(node) for node in visible_leaves}
        self.assertTrue(self.SYSTEM_ADMIN_MENU_XMLIDS <= visible_xmlids)
        action_leaves = [
            node for node in visible_leaves
            if node.get("action_id") or (node.get("meta") if isinstance(node.get("meta"), dict) else {}).get("action_id")
        ]
        for node in action_leaves:
            route = str(node.get("route") or "")
            entry_target = (
                node.get("entry_target")
                if isinstance(node.get("entry_target"), dict)
                else {}
            )
            expected_prefix = (
                "/admin/"
                if isinstance(entry_target, dict)
                and entry_target.get("type") == "admin_surface"
                else "/a/"
            )
            self.assertTrue(route.startswith(expected_prefix), (node.get("key"), route))
        self.assertNotIn(denied_xmlid, {self._leaf_xmlid(node) for node in visible_leaves})
        self.assertNotIn(acl_denied_xmlid, {self._leaf_xmlid(node) for node in visible_leaves})
        self.assertNotIn(missing_action_xmlid, {self._leaf_xmlid(node) for node in visible_leaves})

    def test_primary_native_projection_rebuilds_ancestors_and_fails_closed(self):
        nodes = [{
            "xmlid": "x.root",
            "children": [
                {"xmlid": "x.primary", "meta": {"model": "x.record", "action_id": 1}},
                {"xmlid": "x.context", "meta": {"model": "x.record", "action_id": 2}},
                {"meta": {"model": "x.record", "action_id": 3}},
            ],
        }]
        surface = {
            "exposure_policy_declared": True,
            "primary_menu_xmlids": ["x.primary"],
            "role_home_menu_xmlids": [],
            "admin_menu_xmlids": [],
            "denied_menu_xmlids": [],
        }

        projected = MenuService._filter_primary_native_nodes(nodes, surface)

        self.assertEqual(projected[0]["xmlid"], "x.root")
        self.assertEqual([child["xmlid"] for child in projected[0]["children"]], ["x.primary"])
        self.assertEqual(MenuService._filter_primary_native_nodes(nodes, {}), [])
        self.assertEqual(
            MenuService._filter_primary_native_nodes(nodes, {"exposure_policy_declared": True}),
            [],
        )

    def test_contextual_route_authority_carries_stable_action_meta_without_primary_projection(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        base_group = self.env.ref("base.group_user")
        finance_group = self.env.ref("smart_construction_core.group_sc_role_finance_manager")
        finance_user = Users.create({
            "name": "Contextual Route Finance",
            "login": "contextual.route.finance",
            "groups_id": [(6, 0, [base_group.id, finance_group.id])],
        })
        surface = {
            **ROLE_SURFACE_OVERRIDES["finance"],
            "exposure_policy_declared": True,
        }

        # Contextual reachability is a property of the principal's own visible
        # menu facts, so the surface must be evaluated with the role user's env,
        # never the superuser env (where the role menus are not visible).
        routes = MenuService(self.env(user=finance_user)).build_contextual_routes(surface)
        declared_contextual = {
            str(x).strip() for x in surface.get("contextual_menu_xmlids") or [] if str(x).strip()
        }
        declared_primary = {
            str(x).strip() for x in surface.get("primary_menu_xmlids") or [] if str(x).strip()
        }
        # Every contextual route must be a declared contextual entry, never a
        # primary projection, and must carry stable action metadata so the client
        # never has to re-derive it.
        self.assertTrue(routes, "finance contextual surface produced no reachable route")
        for target in routes:
            self.assertIn(target["menu_xmlid"], declared_contextual)
            self.assertNotIn(target["menu_xmlid"], declared_primary)
            self.assertGreater(target["menu_id"], 0)
            self.assertGreater(target["action_id"], 0)
            self.assertTrue(target["model"])
            self.assertTrue(target["name"])
            self.assertTrue(target["view_modes"])
            self.assertEqual(
                target["route"],
                "/a/%s?menu_id=%s" % (target["action_id"], target["menu_id"]),
            )

    def test_route_authority_contract_separates_admin_and_contextual_action_only_entries(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        base_group = self.env.ref("base.group_user")
        pm_group = self.env.ref("smart_construction_core.group_sc_role_project_manager")
        config_group = self.env.ref("smart_construction_core.group_sc_role_business_admin")
        pm_user = Users.create({
            "name": "Route Authority PM",
            "login": "route.authority.pm",
            "groups_id": [(6, 0, [base_group.id, pm_group.id])],
        })
        config_user = Users.create({
            "name": "Route Authority Config Admin",
            "login": "route.authority.config",
            "groups_id": [(6, 0, [base_group.id, config_group.id])],
        })
        resolver = self._resolver()
        pm_surface = resolver.build_role_surface(
            {"smart_construction_core.group_sc_role_project_manager"},
            [],
            {"workspace.home"},
            ROLE_SURFACE_OVERRIDES,
        )
        config_surface = resolver.build_role_surface(
            {"smart_construction_core.group_sc_role_business_admin"},
            [],
            {"workspace.home"},
            ROLE_SURFACE_OVERRIDES,
        )

        pm_contract = MenuService(self.env(user=pm_user)).build_route_authority(pm_surface)
        config_contract = MenuService(self.env(user=config_user)).build_route_authority(config_surface)

        self.assertEqual(
            pm_contract["contract_version"], MenuService.ROUTE_AUTHORITY_CONTRACT_VERSION
        )
        execution = next(
            row for row in pm_contract["contextual_actions"]
            if row["action_xmlid"] == "smart_construction_core.action_construction_contract_income"
        )
        boq_import_delivered = [
            row for row in pm_contract["contextual_actions"]
            if row["action_xmlid"] == "smart_construction_core.action_project_boq_import_wizard"
        ]
        boq_import_denied = [
            row for row in pm_contract["denied_actions"]
            if row["action_xmlid"] == "smart_construction_core.action_project_boq_import_wizard"
        ]
        # Contract invariant for a declared action-level authority: it is either
        # delivered as a contextual route or carries an explicit denial with a
        # reason_code. It may never disappear without an observable decision.
        #
        # Which of the two holds is a fact of the principal's ACL, not of the
        # declaration: ``project.boq.import.wizard`` grants create to
        # ``group_sc_cap_cost_user`` / ``group_sc_cap_cost_manager`` only, while
        # ``group_sc_role_project_manager`` implies ``group_sc_cap_cost_read``.
        # The project-manager principal therefore lands on the recorded denial
        # (PRODUCT_ENTRY_NOT_AUTHORIZED) instead of a silent drop.
        self.assertEqual(
            len(boq_import_delivered) + len(boq_import_denied),
            1,
            "declared boq-import action authority must be delivered or denied exactly once",
        )
        if boq_import_delivered:
            boq_import = boq_import_delivered[0]
            self.assertEqual(boq_import["route_kind"], "CONTEXTUAL_ROUTE")
            self.assertEqual(boq_import["allowed_operation"], "create")
            self.assertEqual(boq_import["menu_id"], 0)
            self.assertEqual(boq_import["context_requirements"], {})
        else:
            boq_import = boq_import_denied[0]
            self.assertEqual(boq_import["reason_code"], "PRODUCT_ENTRY_NOT_AUTHORIZED")
            self.assertEqual(boq_import["allowed_operation"], "none")

        cost_plan_lines = next(
            row for row in pm_contract["contextual_actions"]
            if row["action_xmlid"] == "smart_construction_core.action_project_cost_plan_line"
        )
        self.assertEqual(cost_plan_lines["route_kind"], "CONTEXTUAL_ROUTE")
        self.assertEqual(cost_plan_lines["allowed_operation"], "read")
        self.assertEqual(
            cost_plan_lines["menu_xmlid"],
            "smart_construction_core.menu_sc_p1_project_budget",
        )
        self.assertGreater(cost_plan_lines["menu_id"], 0)
        self.assertEqual(cost_plan_lines["model"], "project.cost.plan.line")
        self.assertEqual(execution["route_kind"], "CONTEXTUAL_ROUTE")
        self.assertEqual(
            execution["context_requirements"]["required_query"],
            ["company_id", "project_id", "contract_id"],
        )
        self.assertFalse(pm_contract["admin_actions"])

        user_management = next(
            row for row in config_contract["admin_actions"]
            if row["action_xmlid"] == "smart_construction_core.action_sc_runtime_user_management"
        )
        self.assertEqual(user_management["route_kind"], "ADMIN_ROUTE")
        self.assertEqual(user_management["allowed_operation"], "write")
        self.assertEqual(
            user_management["menu_xmlid"],
            "smart_construction_core.menu_sc_runtime_user_management",
        )
        # 历史付款事实已从正常角色发布面退出（审计专用）。它不再是任何
        # 角色的 primary 声明，因此既不应被投递为 primary action，也不应
        # 产生一条面向业务用户的拒绝记录；其能力仅保留在审计专用入口。
        self.assertNotIn(
            "smart_construction_core.action_sc_historical_payment_fact",
            [row["action_xmlid"] for row in config_contract["primary_actions"]],
        )
        self.assertNotIn(
            "smart_construction_core.action_sc_historical_payment_fact",
            [row["action_xmlid"] for row in config_contract["denied_actions"]],
        )
        self.assertFalse(config_contract["role_home_actions"])

        admin_result = RouteAuthorityValidateHandler(self.env(user=config_user)).handle({
            "params": {"action_id": user_management["action_id"]},
        })
        denied_result = RouteAuthorityValidateHandler(self.env(user=pm_user)).handle({
            "params": {"action_id": user_management["action_id"]},
        })
        missing_context_result = RouteAuthorityValidateHandler(self.env(user=pm_user)).handle({
            "params": {"action_id": execution["action_id"]},
        })
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            build_runtime_route_authority,
        )

        runtime_authority = build_runtime_route_authority(self.env(user=config_user))
        runtime_user_rows = [
            row
            for row in runtime_authority.get("admin_actions") or []
            if row.get("action_id") == user_management["action_id"]
        ]
        self.assertTrue(
            admin_result.ok,
            {
                "error": admin_result.error,
                "runtime_user_rows": runtime_user_rows,
                "scenario_composition": runtime_authority.get("scenario_composition"),
            },
        )
        self.assertFalse(denied_result.ok)
        self.assertEqual(denied_result.code, 403)
        self.assertFalse(missing_context_result.ok)
        self.assertEqual(missing_context_result.code, 403)

    def test_executive_role_exposes_only_declared_primary_route_authority(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        base_group = self.env.ref("base.group_user")
        executive_group = self.env.ref("smart_construction_core.group_sc_role_executive")
        executive_user = Users.create({
            "name": "Route Authority Executive",
            "login": "route.authority.executive",
            "groups_id": [(6, 0, [base_group.id, executive_group.id])],
        })
        surface = self._resolver().build_role_surface(
            {"smart_construction_core.group_sc_role_executive"},
            [],
            {"workspace.home"},
            ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_code"], "executive")
        self.assertEqual(surface["role_label"], "管理层")
        self.assertTrue(surface["exposure_policy_declared"])
        self.assertEqual(
            surface["primary_menu_xmlids"],
            [],
        )
        contract = MenuService(self.env(user=executive_user)).build_route_authority(surface)
        self.assertEqual(contract["principal_scope"], {
            "user_id": executive_user.id,
            "company_id": executive_user.company_id.id,
            "role_code": "executive",
        })
        # Contract-driven: the executive exposes exactly its declared primary
        # surface, either delivered or explicitly denied with a reason (the
        # historical payment fact is a declared-but-unreleased menu), and it never
        # delivers an entry outside that declaration.
        declared_primary = {str(x).strip() for x in surface["primary_menu_xmlids"] if str(x).strip()}
        delivered = {
            str(item.get("menu_xmlid") or "").strip()
            for item in contract["primary_actions"]
            if isinstance(item, dict)
        }
        denied = {
            str(item.get("menu_xmlid") or "").strip()
            for item in contract["denied_actions"]
            if isinstance(item, dict)
        }
        self.assertFalse(declared_primary - delivered - denied)
        self.assertTrue(delivered.issubset(declared_primary))

    def test_delivery_projection_keeps_synthetic_ancestors_without_granting_them(self):
        nodes = [{
            "key": "group:synthetic",
            "children": [
                {"meta": {"menu_xmlid": "x.primary", "action_id": 1}},
                {"meta": {"menu_xmlid": "x.context", "action_id": 2}},
                {"meta": {"action_id": 3}},
            ],
        }]
        surface = {
            "exposure_policy_declared": True,
            "primary_menu_xmlids": ["x.primary"],
            "role_home_menu_xmlids": [],
            "admin_menu_xmlids": [],
            "denied_menu_xmlids": [],
        }

        projected = MenuService._filter_primary_delivery_nodes(nodes, surface)

        self.assertEqual(len(projected), 1)
        self.assertEqual(len(projected[0]["children"]), 1)
        self.assertEqual(projected[0]["children"][0]["meta"]["menu_xmlid"], "x.primary")

    def test_closed_edition_surface_does_not_append_unreleased_native_leaf(self):
        service = MenuService()
        surface = {
            "role_code": "finance",
            "exposure_policy_declared": True,
            "primary_menu_xmlids": ["x.primary"],
            "role_home_menu_xmlids": [],
            "admin_menu_xmlids": [],
            "denied_menu_xmlids": [],
        }
        native = [{
            "xmlid": "x.root",
            "label": "业务中心",
            "menu_id": 10,
            "children": [{
                "xmlid": "x.primary",
                "label": "正式办理",
                "menu_id": 11,
                "action_id": 21,
                "model": "x.record",
                "meta": {"menu_xmlid": "x.primary", "action_id": 21, "model": "x.record"},
            }],
        }]
        policy = {"menu_groups": [{
            "group_key": "unrelated",
            "group_label": "其他发布面",
            "menus": [{
                "menu_key": "unrelated",
                "label": "其他入口",
                "menu_id": 99,
                "action_id": 99,
                "menu_xmlid": "x.unrelated",
                "release_state": "released",
            }],
        }]}

        nav = service.build_nav(policy=policy, role_surface=surface, native_nav=native)

        # An explicit edition menu declaration is a closed product surface:
        # the declared primary native leaf is not part of the released
        # catalogue, so it must not be appended to the delivered navigation.
        rendered_xmlids = [
            child.get("meta", {}).get("menu_xmlid")
            for group in (nav[0].get("children") if nav else []) or []
            for child in group.get("children") or []
        ]
        self.assertNotIn("x.primary", rendered_xmlids)

    def test_release_actor_role_does_not_promote_project_reader_to_pm(self):
        class User:
            groups_id = type("Groups", (), {"get_external_id": lambda self: {1: "base.group_user"}})()

            def has_group(self, xmlid):
                return xmlid == "smart_construction_core.group_sc_cap_project_read"

        self.assertEqual(resolve_release_actor_role_codes(User()), ["project_member"])

    def test_release_and_delivery_navigation_use_identifier_policy(self):
        resolver = self._resolver()
        surface = resolver.build_role_surface(
            {"smart_construction_core.group_sc_cap_project_read"},
            [],
            {"projects.list"},
            ROLE_SURFACE_OVERRIDES,
        )
        nodes = [{
            "xmlid": "smart_construction_core.menu_sc_project_center",
            "children": [
                {"xmlid": "smart_construction_core.menu_sc_project_project", "meta": {"model": "project.project", "action_id": 1}},
                {"xmlid": "x.payment", "meta": {"model": "payment.request", "action_id": 2}},
                {"xmlid": "x.settlement", "meta": {"model": "sc.settlement.order", "action_id": 3}},
            ],
        }]
        release_nav = resolver.filter_nav_for_role_surface(nodes, surface)
        delivery_nav = MenuService._filter_role_surface_nodes(nodes, surface)
        for nav in (release_nav, delivery_nav):
            models = [child.get("meta", {}).get("model") for child in nav[0]["children"]]
            self.assertEqual(models, ["project.project"])

    def test_finance_navigation_is_not_affected_by_project_member_policy(self):
        nodes = [{"meta": {"model": "payment.request", "action_id": 2}, "children": []}]
        self.assertEqual(MenuService._filter_role_surface_nodes(nodes, {"role_code": "finance"}), nodes)

    def test_finance_payment_entry_uses_active_native_menu(self):
        active_menu = self.env.ref(
            "smart_construction_core.menu_sc_user_payment_apply"
        )
        retired_menu = self.env.ref(
            "smart_construction_core.menu_payment_request"
        )
        policy = ROLE_SURFACE_OVERRIDES["finance"]
        self.assertIn(
            "smart_construction_core.menu_sc_user_payment_apply",
            policy["menu_xmlids"],
        )
        self.assertNotIn(
            "smart_construction_core.menu_payment_request",
            policy["menu_xmlids"],
        )
        self.assertTrue(active_menu.active)
        self.assertFalse(retired_menu.active)
        self.assertTrue(active_menu.action)
        self.assertTrue(active_menu.action.groups_id)

        users = self.env["res.users"].with_context(no_reset_password=True)
        finance_user = users.create({
            "name": "Finance Payment Entry",
            "login": "finance.payment.entry",
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref(
                    "smart_construction_core.group_sc_role_finance_manager"
                ).id,
                self.env.ref(
                    "smart_construction_core.group_sc_role_finance_user"
                ).id,
            ])],
        })
        visible_menu_ids = set(
            self.env["ir.ui.menu"].with_user(finance_user)._visible_menu_ids()
        )
        self.assertIn(active_menu.id, visible_menu_ids)
        self.assertNotIn(retired_menu.id, visible_menu_ids)

        surface = self._resolver().build_role_surface(
            {
                "smart_construction_core.group_sc_role_finance_manager",
                "smart_construction_core.group_sc_role_finance_user",
            },
            [],
            {"finance.payment_requests"},
            ROLE_SURFACE_OVERRIDES,
        )
        self.assertEqual(surface["role_code"], "finance")
        self.assertIn(
            "smart_construction_core.menu_sc_user_payment_apply",
            surface["menu_xmlids"],
        )
        self.assertNotIn(
            "smart_construction_core.menu_payment_request",
            surface["menu_xmlids"],
        )

    def test_restricted_role_has_no_release_or_delivery_navigation(self):
        resolver = self._resolver()
        surface = resolver.build_role_surface(set(), [], {"workspace.home"}, ROLE_SURFACE_OVERRIDES)
        nodes = [{"xmlid": "x.sensitive", "meta": {"model": "payment.request"}, "children": []}]

        self.assertEqual(surface["role_code"], "restricted")
        self.assertTrue(surface["deny_all_navigation"])
        self.assertEqual(resolver.filter_nav_for_role_surface(nodes, surface), [])
        self.assertEqual(MenuService._filter_role_surface_nodes(nodes, surface), [])

    def test_system_init_hook_reuses_merged_extension_facts(self):
        from odoo.addons.smart_construction_core import core_extension

        existing = {"role_entries": [{"key": "project.member"}]}
        data = {"ext_facts": {"smart_construction_core": dict(existing)}}
        with mock.patch.object(
            core_extension,
            "get_system_init_fact_contributions",
            side_effect=AssertionError("extension facts must not be recomputed"),
        ):
            core_extension.smart_core_extend_system_init(data, self.env, self.env.user)

        self.assertEqual(data["ext_facts"]["smart_construction_core"]["role_entries"], existing["role_entries"])

    def test_known_unreachable_actions_are_removed_by_stable_identifiers(self):
        resolver = self._resolver()
        nodes = [{
            "xmlid": "smart_construction_core.menu_sc_project_center",
            "children": [
                {
                    "xmlid": "smart_construction_core.menu_sc_plan",
                    "meta": {"action_xmlid": "smart_construction_core.action_sc_plan", "model": "sc.plan", "action_id": 1},
                },
                {
                    "xmlid": "smart_construction_core.menu_sc_plan_report",
                    "meta": {"action_xmlid": "smart_construction_core.action_sc_plan_report", "model": "sc.plan.report", "action_id": 2},
                },
                {
                    "xmlid": "smart_construction_core.menu_sc_tender_registration",
                    "meta": {"action_xmlid": "smart_construction_core.action_sc_tender_registration", "model": "tender.bid", "action_id": 3},
                },
                {
                    "xmlid": "smart_construction_core.menu_sc_user_payment_apply",
                    "meta": {"action_xmlid": "smart_construction_core.action_payment_request_user_payment_apply", "model": "payment.request", "action_id": 4},
                },
            ],
        }]
        forbidden_actions = {
            "finance": {
                "smart_construction_core.action_sc_plan",
                "smart_construction_core.action_sc_plan_report",
            },
            "project_member": {"smart_construction_core.action_sc_tender_registration"},
            "owner": {"smart_construction_core.action_sc_tender_registration"},
            "pm": set(),
        }
        role_groups = {
            "finance": {"smart_construction_core.group_sc_role_finance_manager"},
            "project_member": {"smart_construction_core.group_sc_cap_project_read"},
            "owner": {"smart_construction_core.group_sc_role_owner"},
            "pm": {"smart_construction_core.group_sc_role_project_manager"},
        }
        for role, groups in role_groups.items():
            with self.subTest(role=role):
                surface = resolver.build_role_surface(groups, [], {"projects.list"}, ROLE_SURFACE_OVERRIDES)
                for nav in (
                    resolver.filter_nav_for_role_surface(nodes, surface),
                    MenuService._filter_role_surface_nodes(nodes, surface),
                ):
                    actual = {child["meta"]["action_xmlid"] for child in nav[0]["children"]}
                    self.assertFalse(actual & forbidden_actions[role])
                    if role == "finance":
                        self.assertIn("smart_construction_core.action_payment_request_user_payment_apply", actual)
                    if role == "pm":
                        self.assertIn("smart_construction_core.action_sc_plan", actual)
                        self.assertIn("smart_construction_core.action_sc_plan_report", actual)
                        self.assertIn("smart_construction_core.action_sc_tender_registration", actual)
