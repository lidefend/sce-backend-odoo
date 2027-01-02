"""Scoped configuration-fact assertions reused by the sole product closure test."""

import ast
import hashlib
import inspect
import json
import os
import re
import textwrap
from pathlib import Path
from time import perf_counter

from lxml import etree

from odoo.tools.safe_eval import safe_eval


CONFIGURATION_MODULE = "smart_construction_core"
CONFIGURATION_PREFIX = "addons/smart_construction_core/"
LOCKED_CONFIGURATION_MECHANISM_REASON = (
    "native_configuration_facts_with_locked_mechanism"
)
PRODUCT_FACT_MODULES = frozenset({
    "smart_core",
    CONFIGURATION_MODULE,
})
CUSTOMER_FACT_MODULE_PREFIX = "sce_customer_"
NATIVE_CONFIGURATION_MODELS = {
    "ir.ui.view",
    "ir.ui.menu",
    "ir.actions.act_window",
    "ir.actions.act_window.view",
    "ir.actions.server",
    "ui.business.config.contract",
    "ir.model.access",
    "ir.rule",
    "res.groups",
    "sc.dictionary",
    "sc.approval.scope",
    "sc.approval.policy",
    "sc.approval.step",
}
SCENARIO_INITIALIZATION_PATH = (
    f"{CONFIGURATION_PREFIX}data/product_scenario_seed.xml"
)
POLICY_INITIALIZATION_PATH = (
    f"{CONFIGURATION_PREFIX}data/product_policy_menu_sync.xml"
)
INITIALIZATION_FUNCTIONS = {
    "sc.approval.policy": {
        "sync_all_tier_definitions": 0,
    },
    "ir.config_parameter": {
        "set_param": ("literal", "literal"),
    },
    "ir.ui.menu": {
        "write": ("search", "literal"),
    },
    "ir.model.data": {
        "write": ("search", "literal"),
    },
    "sc.product.scenario": {
        "initialize_navigation_entry_exemptions": 1,
        "import_scenario_product_surface": 1,
        "initialize_external_navigation_centers": 1,
        "validate_handling_admission": 0,
    },
    "sc.product.policy": {
        "sync_construction_menu_product_policies": 1,
        "protect_product_menu_records": 0,
    },
}
MATERIAL_LEGACY_INVENTORY_VIEW = "smart_construction_core.view_quant_inventory_sc_material_storage"
CONFIGURATION_AUXILIARY_CONSUMERS = {
    "stock.location": {
        "sources": ("smart_construction_core.view_location_sc_material_storage",),
        "parent_menu": "smart_construction_core.menu_sc_warehouse_settings",
        "parent_action": "stock.action_warehouse_form",
        "window_action": "stock.action_location_form",
        "reason": "仓库设置的仓库储位按钮打开本仓真实储位及其保护操作。",
    },
    "stock.quant": {
        "sources": (
            "smart_construction_core.view_sc_material_storage_count_form",
            "smart_construction_core.action_sc_material_storage_inventory",
            "smart_construction_core.action_sc_material_storage_inventory_tree",
            "smart_construction_core.action_sc_material_storage_inventory_form",
        ),
        "parent_menu": "smart_construction_core.menu_sc_warehouse_settings",
        "parent_action": "stock.action_warehouse_form",
        "window_action": "smart_construction_core.action_sc_material_storage_inventory",
        "native_editor_source": MATERIAL_LEGACY_INVENTORY_VIEW,
        "window_views": (
            ("stock.view_stock_quant_tree_simple", "tree"),
            ("smart_construction_core.view_sc_material_storage_count_form", "form"),
        ),
        "reason": "仓库设置的实际受保护储位通过库存盘点按钮打开已绑定的盘点窗口。",
    },
    "project.funding.baseline.transition.wizard": {
        "sources": ("smart_construction_core.view_project_funding_baseline_transition_wizard",
                    "smart_construction_core.action_project_funding_baseline_transition_wizard"),
        "parent_menu": "smart_construction_core.menu_sc_funding_plan_summary",
        "parent_action": "smart_construction_core.action_project_funding_baseline_summary",
        "reason": "资金计划汇总的原生表单通过修订、关闭共用基线操作向导。",
    },
    "payment.ledger.funding.allocation.wizard": {
        "sources": ("smart_construction_core.view_payment_ledger_funding_allocation_wizard",
                    "smart_construction_core.action_payment_ledger_funding_allocation_wizard"),
        "parent_menu": "smart_construction_core.menu_payment_ledger",
        "parent_action": "smart_construction_core.action_payment_ledger",
        "reason": "支付台账的分配和纠正按钮共用资金分配向导。",
    },
    "stock.picking": {
        "sources": ("smart_construction_core.view_sc_material_warehouse_receipt_form",
                    "smart_construction_core.action_sc_material_warehouse_receipt"),
        "parent_menu": "smart_construction_core.menu_sc_material_inbound",
        "parent_action": "smart_construction_core.action_sc_material_inbound_handling",
        "reason": "入库单通过办理仓库收货打开来源采购收货单。",
    },
    "stock.backorder.confirmation": {
        "sources": ("smart_construction_core.view_sc_material_backorder_form",
                    "smart_construction_core.action_sc_material_backorder"),
        "parent_menu": "smart_construction_core.menu_sc_material_inbound",
        "parent_action": "smart_construction_core.action_sc_material_inbound_handling",
        "reason": "入库单的部分收货打开原生欠单向导，保留待收后返回原入库单。",
    },
    "sc.material.purchase.request.line": {
        "sources": ("smart_construction_core.view_sc_material_purchase_request_line_item",
                    "smart_construction_core.action_sc_material_purchase_request_line_item"),
        "parent_menu": "smart_construction_core.menu_sc_material_purchase_request",
        "parent_action": "smart_construction_core.action_sc_material_purchase_request",
        "reason": "采购申请生成采购订单时打开来源申请行确认品项。",
    },
    "sc.material.rfq.line": {
        "sources": ("smart_construction_core.view_sc_material_rfq_line_item",
                    "smart_construction_core.action_sc_material_rfq_line_item"),
        "parent_menu": "smart_construction_core.menu_sc_material_rfq",
        "parent_action": "smart_construction_core.action_sc_material_rfq",
        "reason": "询比价生成采购订单时打开来源询价行确认品项。",
    },
    "construction.contract": {
        "models": ("construction.contract.income", "construction.contract.expense", "sc.contract.change"),
        "reason": "收支合同通过 contract_id 委托原合同，合同变更通过 contract_id 引用同一主记录。",
    },
    "purchase.order": {
        "models": ("project.material.plan", "sc.material.acceptance"),
        "reason": "材料计划的采购单按钮及材料进场验收的来源采购单均读取原生订单。",
    },
    "purchase.order.line": {
        "models": ("sc.material.acceptance",),
        "reason": "材料进场验收的明细通过来源采购明细字段读取原生采购订单行。",
    },
    "sc.settlement.order.line": {
        "models": ("sc.settlement.order",),
        "reason": "收支合同结算与结算单的原生表单通过 line_ids 读取并编辑明细。",
    },
    "project.budget": {
        "models": ("project.project",),
        "reason": "项目详情通过项目预算快捷动作呈现当前项目的预算版本。",
    },
    "project.cost.compare": {
        "models": ("sc.comprehensive.cost.summary",),
        "reason": "实际成本报表按项目及币种打开预算与实际对比。",
    },
    "sc.product.system.parameter.change": {
        "models": ("sc.product.system.settings",),
        "reason": (
            "受管系统参数通过系统参数页对应的受管变更集写入，"
            "该审计模型不拥有独立产品页面。"
        ),
    },
    "project.boq.analysis.resource.line": {
        "models": ("project.cost.plan",),
        "reason": (
            "清单分析资源行由成本计划编制的从清单分析生成流程读取，"
            "该子模型不拥有独立产品页面。"
        ),
    },
    "project.boq.version": {
        "models": ("project.cost.plan",),
        "reason": (
            "清单版本通过成本计划来源关系和分析生成被消费，"
            "该模型不进入本轮正式产品页面矩阵。"
        ),
    },
    "sc.business.role.assignment.wizard": {
        "models": ("sc.business.role",),
        "reason": "企业业务角色详情的分配人员操作打开原生向导，承接选人及授权确认。",
    },
    "sc.organization.template.department": {
        "models": ("hr.department", "hr.job"),
        "reason": "组织架构和岗位管理中的模板采用向导读取并保存当前公司的部门匹配。",
    },
    "sc.organization.template.wizard": {
        "models": ("hr.department", "hr.job"),
        "reason": "组织架构和岗位管理的列表操作打开同一个原生采用向导。",
    },
    "sc.organization.template.line": {
        "models": ("hr.department", "hr.job"),
        "reason": "两处模板采用入口使用向导明细预览部门和岗位、确认选择及已有部门匹配。",
    },
    "project.boq.import.wizard": {
        "models": ("project.cost.plan",),
        "reason": (
            "工程量清单导入向导由成本计划编制入口启动，"
            "向导本身不拥有独立产品页面。"
        ),
    },
}

METHOD_ACTION_REFERENCE_HELPERS = frozenset({
    "_action_open_related",
    "_for_xml_id",
    "ref",
})
METHOD_CHAIN_IGNORED_CALLS = frozenset({
    "browse",
    "create",
    "ensure_one",
    "exists",
    "filtered",
    "mapped",
    "read",
    "search",
    "sorted",
    "sudo",
    "with_context",
    "write",
})


def static_method_action_references(source):
    """Return static action refs and local calls from one Python method.

    This proves the existence of a consumption reference without executing a
    business button. Odoo remains responsible for whether the referenced
    action, view and button are faithfully contractized.
    """
    tree = ast.parse(textwrap.dedent(source))
    constants = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            constants[node.targets[0].id] = node.value.value

    def string_value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return constants.get(node.id)
        return None

    def self_relation_field(node):
        for child in ast.walk(node):
            if (
                isinstance(child, ast.Attribute)
                and isinstance(child.value, ast.Name)
                and child.value.id == "self"
            ):
                return child.attr
        return None

    refs = set()
    self_methods = set()
    related_methods = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        if name in METHOD_ACTION_REFERENCE_HELPERS:
            for argument in node.args:
                value = string_value(argument)
                if value:
                    refs.add(value)
        if not isinstance(node.func, ast.Attribute):
            continue
        owner = node.func.value
        if isinstance(owner, ast.Name) and owner.id == "self":
            if name not in METHOD_CHAIN_IGNORED_CALLS and name not in METHOD_ACTION_REFERENCE_HELPERS:
                self_methods.add(name)
            continue
        if name in METHOD_CHAIN_IGNORED_CALLS or name in METHOD_ACTION_REFERENCE_HELPERS:
            continue
        field_name = self_relation_field(owner)
        if field_name:
            related_methods.add((field_name, name))
    return frozenset(refs), frozenset(self_methods), frozenset(related_methods)


def configuration_page_key(page):
    menu_xmlid = page.get("menu_xmlid")
    if menu_xmlid:
        return menu_xmlid
    action = page.get("action_xmlid") or page.get("action_id")
    return f"action:{action}"


def configuration_fact_scope():
    raw = os.environ.get("SC_CONFIGURATION_FACT_SCOPE", "")
    if raw.startswith("zlib-base64:"):
        # Supplied alongside the governed order driver. Plain Odoo test runs
        # without a transported scope have no dependency on runner scripts.
        from product_fact_scope_transport import decode_scope
        raw = decode_scope(raw)
    return json.loads(raw) if raw else None


def configuration_mechanism_is_locked(scope):
    scope = scope or {}
    return (
        str(scope.get("reason") or "").strip()
        == LOCKED_CONFIGURATION_MECHANISM_REASON
        and scope.get("mechanism_changed") is False
        and scope.get("contract_generation_changed") is False
        and scope.get("runtime_dispatch_changed") is False
        and scope.get("mechanism_evidence_status")
        == "reuse_confirmed_mechanism_baseline"
        and scope.get("alignment") == "inherited_locked_mechanism"
    )


def select_configuration_consumer_rows(
    all_rows,
    *,
    requirements=None,
    models=(),
    actions=(),
    menus=(),
    verified_native_views=(),
):
    """Resolve published consumers and accept directly verified native views without one."""
    all_rows = list(all_rows or ())
    identities = [row.get("menu_xmlid", "") for row in all_rows]
    if not identities or any(not identity for identity in identities):
        raise ValueError("product entry declarations must be nonempty")
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate product entry declarations")
    if any(
        not row.get("action_xmlid") or not row.get("model")
        for row in all_rows
    ):
        raise ValueError(
            "product entry action/model declaration is missing"
        )
    if requirements is None:
        requirements = [{
            "source": {
                "path": "",
                "xmlid": "",
                "record_model": "",
                "target_model": "",
            },
            "models": models,
            "actions": actions,
            "menus": menus,
        }]
    if not isinstance(requirements, (list, tuple)) or not requirements:
        raise ValueError("configuration consumer requirements must be nonempty")
    selected_menus = set()
    unresolved = []
    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise ValueError("invalid configuration consumer requirement")
        source = requirement.get("source") or {}
        if not isinstance(source, dict):
            source = {"path": str(source)}
        requirement_models = set(requirement.get("models") or ())
        if source.get("record_model") == "ir.ui.view":
            requirement_models.clear()
        requirement_actions = set(requirement.get("actions") or ())
        requirement_menus = set(requirement.get("menus") or ())
        if source.get("record_model") == "ir.ui.view":
            rows = [
                row
                for row in all_rows
                if (
                    row["menu_xmlid"].startswith("action:")
                    and row["action_xmlid"] in requirement_actions
                )
                or row["menu_xmlid"] in requirement_menus
            ]
        else:
            rows = [
                row
                for row in all_rows
                if row["model"] in requirement_models
                or row["action_xmlid"] in requirement_actions
                or row["menu_xmlid"] in requirement_menus
            ]
        if not rows:
            if (
                source.get("record_model") == "ir.ui.view"
                and source.get("native_view_id") in verified_native_views
            ):
                continue
            unresolved.append(
                {
                    "source": (
                        f"{source.get('path') or '<scope>'}::"
                        f"{source.get('xmlid') or '<record>'}"
                    ),
                    "record_model": source.get("record_model") or "",
                    "target_model": source.get("target_model") or "",
                    "models": sorted(requirement_models),
                    "actions": sorted(requirement_actions),
                    "menus": sorted(requirement_menus),
                }
            )
            continue
        selected_menus.update(row["menu_xmlid"] for row in rows)
    if unresolved:
        details = "; ".join(
            (
                f"{item['source']} "
                f"record_model={item['record_model'] or '-'} "
                f"target_model={item['target_model'] or '-'} "
                f"models={item['models']} "
                f"actions={item['actions']} "
                f"menus={item['menus']}"
            )
            for item in unresolved
        )
        raise ValueError(
            "configuration projection has no declared consumer for: "
            + details
        )
    selected = [
        row for row in all_rows if row["menu_xmlid"] in selected_menus
    ]
    return all_rows, selected


class ConfigurationFactReconciliationMixin:
    """Reconcile only the changed installed configuration declarations."""

    def setUp(self):
        super().setUp()
        if self._testMethodName != "test_installed_database_facts_match_contract":
            return

        # Only instrument this test. Keep the P4 plan, order, savepoints and
        # FACT_WORK totals unchanged. Charge nested calls to the outer operation.
        from functools import wraps
        from unittest.mock import patch

        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from . import test_scenario_direct_entry_initialization as scenario

        measuring = False

        def observe(owner, method, category):
            original = getattr(owner, method)

            @wraps(original)
            def measured(*args, **kwargs):
                nonlocal measuring
                if measuring:
                    return original(*args, **kwargs)
                measuring = True
                before = self.env.cr.sql_log_count
                started = perf_counter()
                try:
                    return original(*args, **kwargs)
                finally:
                    elapsed = perf_counter() - started
                    queries = self.env.cr.sql_log_count - before
                    measuring = False
                    print(f"FACT_DETAIL={category} sql={queries} seconds={elapsed:.6f}", flush=True)

            probe = patch.object(owner, method, measured)
            probe.start()
            self.addCleanup(probe.stop)

        for method in ("_assert_approval_uses_actual_tier_review", "_assert_payment_reject_action_inputs"):
            observe(self, method, "approval")
        for method in ("_assert_product_default_role_materialization", "_assert_employee_role_shortcut_action_identity",
                       "_assert_configurable_role_amount_access", "_assert_office_admin_document_scope"):
            observe(self, method, "roles")
        observe(scenario, "load_maintained_runtime_surface", "scene_contract")
        observe(UiContractV2Handler, "handle", "scene_contract")

    def _widget_action_uses_relation_models(self, action, changed_models):
        def contains_relation(model, root):
            for element in root:
                field = model._fields.get(element.get("name")) if element.tag == "field" else None
                if field and field.type in {"one2many", "many2many"}:
                    if field.comodel_name in changed_models:
                        return True
                    for subview in element:
                        if subview.tag in {"form", "tree", "list", "kanban"} and contains_relation(
                            self.env[field.comodel_name], subview
                        ):
                            return True
                elif contains_relation(model, element):
                    return True
            return False

        model = self.env[action.res_model]
        for view_id, view_type in action.views:
            if view_type in {"form", "tree", "list", "kanban"}:
                try:
                    resolved = model.get_view(view_id=view_id, view_type=view_type, action_id=action.id)
                    arch = etree.fromstring(resolved["arch"].encode())
                except (ValueError, KeyError, etree.XMLSyntaxError):
                    # View resolution remains an obligation of release preflight.
                    return True
                if contains_relation(model, arch):
                    return True
        return False

    def _registered_auxiliary_window(self, record, xmlid):
        if record._name == "ir.ui.view":
            model = record.model
        elif record._name == "ir.actions.act_window":
            model = record.res_model
        elif record._name == "ir.actions.act_window.view":
            model = record.act_window_id.res_model
        else:
            return None
        auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS.get(model, {})
        if not auxiliary.get("window_action") or xmlid not in auxiliary["sources"]:
            return None
        action = self.env.ref(auxiliary["window_action"])
        self.assertEqual(action._name, "ir.actions.act_window", xmlid)
        self.assertEqual(action.res_model, model, xmlid)
        if record._name == "ir.actions.act_window":
            self.assertEqual(record, action, xmlid)
        elif record._name == "ir.actions.act_window.view":
            self.assertEqual(record.act_window_id, action, xmlid)
            self.assertIn((record.view_id.id, record.view_mode), action.views, xmlid)
        if auxiliary.get("window_views"):
            self.assertEqual(
                action.views,
                [(self.env.ref(view).id, mode) for view, mode in auxiliary["window_views"]],
                xmlid,
            )
        return auxiliary, action

    def _assert_native_inventory_editor(self, extension):
        # This is the Odoo inventory server action. The formal protected count
        # window above deliberately uses the simple tree and a separate form.
        server = self.env.ref("stock.action_view_inventory_tree")
        native_tree = self.env.ref("stock.view_stock_quant_tree_inventory_editable")
        self.assertEqual(server._name, "ir.actions.server")
        self.assertEqual(server.model_id.model, "stock.quant")
        self.assertIn(self.env.ref("stock.group_stock_user"), server.groups_id)
        self.assertEqual(extension.inherit_id, native_tree)
        target = server.run()
        self.assertEqual(target["res_model"], "stock.quant")
        self.assertEqual(target["view_id"], native_tree.id)
        stock = self.env["stock.quant"].with_context(**target["context"])
        arch = etree.fromstring(stock.get_view(
            view_id=target["view_id"], view_type="tree",
        )["arch"].encode())
        self.assertTrue(arch.xpath("//field[@name='inventory_quantity'][@widget='counted_quantity_widget']"))
        self.assertTrue(arch.xpath("//field[@name='sc_material_inventory_origin_id']"))
        return extension.id

    def assert_incremental_native_widget_support(self, scope):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
            EditionReleaseSnapshotService,
        )

        impact = (scope or {}).get("native_widget_impact") or {}
        if not impact:
            return None
        started = perf_counter()
        product = self.env["sc.product.policy"].search([
            ("product_key", "=", "construction.standard"), ("active", "=", True),
        ])
        self.assertEqual(len(product), 1, "canonical formal product policy is unavailable")
        service = EditionReleaseSnapshotService(self.env)
        policy = service._compose_policy_draft(product.to_runtime_dict())
        pages = service._widget_release_targets(service._draft_pages_from_policy(policy), policy)
        reason = impact.get("expand")
        declarations = set()
        for identity, expected_model in impact.get("records", ()):
            xmlid = identity if "." in identity else f"{CONFIGURATION_MODULE}.{identity}"
            declarations.add((expected_model, xmlid))
        requirements = declarations | {("ir.ui.menu", xmlid) for xmlid in impact.get("menus", ())}

        installed_pages = []
        for page in pages:
            xmlid = page.get("menu_xmlid")
            menu = self.env.ref(xmlid, raise_if_not_found=False) if xmlid else False
            action = menu.action if menu and menu._name == "ir.ui.menu" else False
            installed_pages.append((page, action))
        def page_key(page):
            menu_xmlid = page.get("menu_xmlid")
            if menu_xmlid:
                return menu_xmlid
            action = page.get("action_xmlid") or page.get("action_id")
            return f"action:{action}"
        button_reference_index = None

        def add_button_consumers(
            matches,
            *,
            action=None,
            view_id=None,
            menu_action=None,
        ):
            nonlocal button_reference_index
            if not any((action, view_id, menu_action)):
                return matches
            source_pages = getattr(
                self,
                "_configuration_button_source_pages",
                None,
            )
            build_index = getattr(
                self,
                "_configuration_button_reference_index",
                None,
            )
            if source_pages is None or build_index is None:
                return matches
            if button_reference_index is None:
                button_reference_index = build_index()
            button_matches = source_pages(
                installed_pages,
                action_ids=(action.id,) if action else (),
                view_ids=(view_id,) if view_id else (),
                menu_action_ids=(
                    (menu_action.id,)
                    if menu_action
                    else ()
                ),
                reference_index=button_reference_index,
            )
            known = {
                page_key(page)
                for page in matches
            }
            for page in button_matches:
                key = page_key(page)
                if key not in known:
                    matches.append(page)
                    known.add(key)
            return matches

        parents_by_model = {}
        if any(model in {"ir.ui.view", "ui.business.config.contract"} for model, _ in requirements):
            for name, model in self.env.registry.models.items():
                for field in model._fields.values():
                    if field.type in {"one2many", "many2many"}:
                        parents_by_model.setdefault(field.comodel_name, set()).add(name)

        targets = {}
        relation_cache = {}
        resolutions = []
        unresolved_native_targets = []
        for expected_model, xmlid in sorted(requirements):
            record = self.env.ref(xmlid, raise_if_not_found=False)
            matches = []
            native_actions = []
            native_problem = None
            detail = "unresolved_installed_record"
            if record and record.exists() and record._name == expected_model:
                owns_auxiliary_window = any(
                    declaration.get("window_action") and xmlid in declaration["sources"]
                    for declaration in CONFIGURATION_AUXILIARY_CONSUMERS.values()
                )
                if owns_auxiliary_window:
                    auxiliary_window = self._registered_auxiliary_window(record, xmlid)
                    self.assertTrue(auxiliary_window, xmlid)
                    auxiliary, action = auxiliary_window
                    parent_action = self.env.ref(auxiliary["parent_action"])
                    matches = [
                        page for page, installed in installed_pages
                        if page.get("menu_xmlid") == auxiliary["parent_menu"] and installed == parent_action
                    ]
                    self.assertTrue(matches, xmlid)
                    native_actions = [action]
                elif xmlid == CONFIGURATION_AUXILIARY_CONSUMERS.get("stock.quant", {}).get("native_editor_source"):
                    self._assert_native_inventory_editor(record)
                    detail = "no_formal_consumer"
                elif expected_model == "ir.ui.menu":
                    declared = [page for page, _ in installed_pages if page.get("menu_xmlid") == xmlid]
                    if record.action and record.action._name == "ir.actions.act_window":
                        matches = add_button_consumers(
                            declared,
                            menu_action=record.action,
                        )
                        detail = "window_menu_without_formal_binding"
                    elif record.action or not any(
                        page.get("action_xmlid") or page.get("action_id")
                        or str(page.get("route") or "").startswith("/a/")
                        for page in declared
                    ):
                        detail = "no_formal_consumer"
                    else:
                        detail = "unresolved_formal_action"
                elif expected_model in {"ir.actions.act_window", "ir.actions.act_window.view"}:
                    action = record if expected_model == "ir.actions.act_window" else record.act_window_id
                    matches = [page for page, installed in installed_pages if installed == action]
                    if not action or action.res_model not in self.env:
                        native_problem = "unresolved_window_action"
                    elif not matches and xmlid in CONFIGURATION_AUXILIARY_CONSUMERS.get(
                        action.res_model, {}
                    ).get("sources", ()):
                        auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS[action.res_model]
                        self.assertIn(action.view_id.get_external_id().get(action.view_id.id), auxiliary["sources"])
                        self.assertEqual(action.view_id.model, action.res_model)
                        native_actions = [action]
                        matches = [
                            page for page, installed in installed_pages
                            if page.get("menu_xmlid") == auxiliary["parent_menu"]
                            and installed == self.env.ref(auxiliary["parent_action"])
                        ]
                        self.assertTrue(matches, xmlid)
                    elif not matches and self.env[action.res_model]._transient:
                        native_actions = [action]
                        auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS.get(action.res_model, {})
                        matches = [
                            page for page, installed in installed_pages
                            if installed and installed._name == "ir.actions.act_window"
                            and installed.res_model in auxiliary.get("models", ())
                        ]
                    if action and action.res_model in self.env:
                        matches = add_button_consumers(matches, action=action)
                    detail = "action_without_proven_formal_consumer"
                elif record.model:
                    model = record.model
                    auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS.get(model, {})
                    possible_parents = {model}
                    pending = [model]
                    while pending:
                        parents = parents_by_model.get(pending.pop(), set()) - possible_parents
                        possible_parents.update(parents)
                        pending.extend(parents)
                    for page, action in installed_pages:
                        if not action:
                            declared_model = page.get("res_model")
                            if (page.get("action_xmlid") or page.get("action_id")) and (
                                not declared_model or declared_model in possible_parents
                            ):
                                reason = reason or "unresolved_formal_action"
                            continue
                        if action._name != "ir.actions.act_window":
                            continue
                        if action.res_model == model or action.res_model in auxiliary.get("models", ()):
                            matches.append(page)
                        elif action.res_model in possible_parents:
                            key = (action.id, model)
                            if key not in relation_cache:
                                relation_cache[key] = self._widget_action_uses_relation_models(action, {model})
                            if relation_cache[key]:
                                matches.append(page)
                    if expected_model == "ir.ui.view" and not matches:
                        matches = add_button_consumers(
                            matches,
                            view_id=getattr(record, "id", False),
                        )
                    detail = "view_without_proven_formal_consumer"
                    if model not in self.env:
                        native_problem = "unresolved_view_model"
                    elif self.env[model]._transient:
                        native_actions = self.env["ir.actions.act_window"].search([("res_model", "=", model)])
                        if not native_actions:
                            native_problem = "unresolved_wizard_action"
                else:
                    detail = "unresolved_view_model"
                    if expected_model == "ir.ui.view":
                        native_problem = detail
            elif (expected_model, xmlid) in declarations and (
                expected_model != "ir.ui.menu" or not impact.get("expand")
            ):
                # A declared record must exist. Menu hints alone can also describe removals.
                native_problem = detail

            for page in matches:
                key = page.get("menu_xmlid") or f"action:{page.get('action_id')}"
                targets[key] = page
            for action in native_actions:
                action_xmlid = action.get_external_id().get(action.id)
                key = f"action:{action.id}"
                targets[key] = {
                    "page_key": action_xmlid or key,
                    "action_xmlid": action_xmlid,
                    "action_id": action.id,
                    "res_model": action.res_model,
                }
            status = "mapped" if matches else detail
            resolution = {"xmlid": xmlid, "model": expected_model, "status": status}
            if native_actions:
                resolution["window_action_ids"] = [action.id for action in native_actions]
            if native_problem:
                unresolved_native_targets.append({**resolution, "reason": native_problem})
            resolutions.append(resolution)
            if status not in {"mapped", "no_formal_consumer"}:
                reason = reason or status

        mode = "incremental" if targets else "no_formal_consumer"
        if unresolved_native_targets:
            mode = "blocked"
        targets = list(targets.values())
        issues = (
            service._source_target_issues(
                self.env,
                targets,
                validate_widgets=True,
            )
            if targets
            else []
        )
        if issues:
            actions = {page.get("menu_xmlid"): action for page, action in installed_pages if action}
            scenarios = (policy.get("business_scene_composition") or {}).get("scenarios", ())
            for issue in issues:
                menu = issue.get("menu_xmlid")
                action = actions.get(menu)
                if action and action.id == issue.get("action_id") and not issue.get("action_xmlid"):
                    issue["action_xmlid"] = action.get_external_id().get(action.id)
                issue["scene_keys"] = sorted({
                    row["key"] for row in scenarios if row.get("active", True) and row.get("key")
                    for binding in row.get("bindings", ())
                    if menu and (binding.get("menu_xmlid") or binding.get("menu_key")) == menu
                })
        result = {
            "mode": mode,
            "source_modules": sorted({xmlid.split(".", 1)[0] for _, xmlid in requirements}),
            "reason": reason or "installed_native_consumers",
            "resolutions": resolutions,
            "entries": len(targets),
            "total": len(pages),
            "menus": [page.get("menu_xmlid") for page in targets],
            "standalone_actions": [page["page_key"] for page in targets if not page.get("menu_xmlid")],
            "unresolved_native_targets": unresolved_native_targets,
            "elapsed_ms": round((perf_counter() - started) * 1000, 1),
            "issues": issues,
        }
        print("NATIVE_WIDGET_IMPACT=" + json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
        self.assertFalse(unresolved_native_targets, json.dumps(unresolved_native_targets, ensure_ascii=False))
        self.assertFalse(issues, json.dumps(issues, ensure_ascii=False, sort_keys=True))
        return result

    def assert_scoped_configuration_facts(self, scope, *, verified_native_views=(), company_actor=None):
        scope = scope or {}
        if scope.get("unresolved_fact_scope"):
            self.fail(
                "configuration result mapping required: "
                + str(scope["unresolved_fact_scope"])
            )
        if scope.get("module") != CONFIGURATION_MODULE or not scope.get("paths"):
            self.fail("invalid configuration fact scope")

        root = Path(__file__).resolve().parents[1]
        manifest = ast.literal_eval((root / "__manifest__.py").read_text())
        checked = 0
        changed_records = []
        initialization_functions = scope.get("initialization_functions") or {}
        previous_scope = getattr(self, "fact_scope", None)
        self.fact_scope = scope
        self._installed_tier_callback_groups = {}
        try:
            for path in scope["paths"]:
                if not path.startswith(CONFIGURATION_PREFIX):
                    self.fail("configuration path is outside its owning module: " + path)
                relative = path.removeprefix(CONFIGURATION_PREFIX)
                if relative not in manifest["data"] or ".." in Path(relative).parts:
                    self.fail("configuration path is not installed: " + path)
                source = root / relative
                if (
                    hashlib.sha256(source.read_bytes()).hexdigest()
                    != scope["source_sha256"][path]
                ):
                    self.fail("configuration source changed after planning: " + path)

                if path in initialization_functions:
                    checked += self._assert_initialization_functions(
                        path,
                        initialization_functions[path],
                    )
                    if path in scope.get("initialization_paths", []):
                        continue
                identities = scope.get("record_identities", {}).get(path, [])
                if relative.endswith(".csv"):
                    for retired in scope.get("retired_acls", {}).get(path, []):
                        identity = retired["identity"]
                        xmlid = identity if "." in identity else f"{CONFIGURATION_MODULE}.{identity}"
                        self.assertFalse(self.env.ref(xmlid, raise_if_not_found=False), xmlid)
                        model_ref = retired["model_ref"]
                        group_ref = retired["group_ref"]
                        def resolve_ref(value):
                            return self.env.ref(value if "." in value else f"{CONFIGURATION_MODULE}.{value}").id

                        remaining = self.env["ir.model.access"].sudo().with_context(active_test=False).search([
                            ("model_id", "=", resolve_ref(model_ref)),
                            ("group_id", "=", resolve_ref(group_ref) if group_ref else False),
                        ])
                        self.assertFalse(remaining, (xmlid, "retired ACL model and group remain", remaining.ids))
                        checked += 1
                    for identity, model in identities:
                        xmlid = (
                            identity
                            if "." in identity
                            else CONFIGURATION_MODULE + "." + identity
                        )
                        record = self.env.ref(xmlid)
                        self.assertEqual(record._name, model)
                        self._assert_source_values(
                            relative,
                            identity,
                            record,
                        )
                        checked += 1
                        if scope.get("changed_values", {}).get(path, {}).get(
                            identity
                        ):
                            changed_records.append((path, identity, model))
                    continue

                if not relative.endswith(".xml"):
                    continue
                tree = etree.parse(str(source))
                declared_identities = []
                for declaration in tree.xpath(
                    "//record[@id] | //menuitem[@id]"
                ):
                    model = (
                        "ir.ui.menu"
                        if declaration.tag == "menuitem"
                        else declaration.get("model")
                    )
                    if model not in NATIVE_CONFIGURATION_MODELS:
                        continue
                    identity = declaration.get("id")
                    declared_identities.append([identity, model])
                    xmlid = (
                        identity
                        if "." in identity
                        else CONFIGURATION_MODULE + "." + identity
                    )
                    record = self.env.ref(xmlid, raise_if_not_found=False)
                    self.assertTrue(
                        record and record.exists(),
                        "missing configured fact: " + xmlid,
                    )
                    self.assertEqual(model, record._name)
                    self._assert_source_values(relative, identity, record)
                    if model == "ir.ui.view":
                        record._check_xml()
                    elif model == "ir.actions.act_window":
                        self.assertIn(record.res_model, self.env)
                        self.assertTrue(record.view_mode)
                    elif model == "ir.actions.act_window.view":
                        self.assertTrue(record.act_window_id)
                    checked += 1
                    if scope.get("changed_values", {}).get(path, {}).get(
                        identity
                    ):
                        changed_records.append((path, identity, model))
                self.assertEqual(
                    sorted(declared_identities),
                    sorted(identities),
                    (path, "installed record identities differ from plan"),
                )
                for restored in scope.get("restored_action_groups", {}).get(path, []):
                    owner_path = restored["owner_path"]
                    self.assertTrue(owner_path.startswith(CONFIGURATION_PREFIX), restored)
                    owner = owner_path.removeprefix(CONFIGURATION_PREFIX)
                    self.assertIn(owner, manifest["data"], restored)
                    owner_bytes = (root / owner).read_bytes()
                    self.assertEqual(hashlib.sha256(owner_bytes).hexdigest(), restored["owner_sha256"], owner)
                    identity = restored["owner_identity"]
                    group, = etree.fromstring(owner_bytes).xpath(
                        "//record[@id=$identity and @model='ir.actions.act_window']/field[@name='groups_id']",
                        identity=identity,
                    )
                    xmlid = identity if "." in identity else f"{CONFIGURATION_MODULE}.{identity}"
                    record = self.env.ref(xmlid)
                    self.assertEqual(record._name, "ir.actions.act_window", xmlid)
                    self._assert_source_values(owner, identity, record, {"groups_id": etree.tostring(group, encoding="unicode")})
                    changed_records.append((owner_path, identity, record._name))
                    checked += 1
                declared_deletions = []
                for declaration in tree.xpath("//delete"):
                    self.assertEqual(
                        set(declaration.attrib),
                        {"model", "search"},
                        (path, "delete declaration attributes"),
                    )
                    self.assertEqual(
                        declaration.get("model"),
                        "ir.ui.menu",
                        (path, "delete declaration model"),
                    )
                    self.assertEqual(
                        len(declaration),
                        0,
                        (path, "delete declaration children"),
                    )
                    search = safe_eval(
                        declaration.get("search"),
                        {
                            "ref": lambda xmlid: self.env.ref(xmlid).id,
                        },
                    )
                    self.assertIsInstance(search, list)
                    rows = self.env[
                        declaration.get("model")
                    ].sudo().with_context(active_test=False).search(search)
                    self.assertFalse(
                        rows,
                        (
                            path,
                            "installed records remain after delete declaration",
                            rows.ids,
                        ),
                    )
                    declared_deletions.append({
                        "model": declaration.get("model"),
                        "search": declaration.get("search"),
                    })
                    checked += 1
                self.assertEqual(
                    declared_deletions,
                    scope.get("deletions", {}).get(path, []),
                    (path, "delete declarations differ from plan"),
                )
        finally:
            if previous_scope is None:
                if hasattr(self, "fact_scope"):
                    del self.fact_scope
            else:
                self.fact_scope = previous_scope

        if changed_records and not configuration_mechanism_is_locked(scope):
            checked += self._assert_configuration_consumers(
                scope, changed_records, verified_native_views, company_actor=company_actor,
            )
        self.assertGreater(
            checked,
            0,
            "no installed native configuration facts checked",
        )

    def _configuration_consumer_rows(self, scope, changed_records, verified_native_views=()):
        requirements = []
        for path, identity, model in dict.fromkeys(changed_records):
            xmlid = (
                identity
                if "." in identity
                else CONFIGURATION_MODULE + "." + identity
            )
            record = self.env.ref(xmlid)
            models = set()
            actions = set()
            menus = set()
            target_model = ""
            if model in {"ir.ui.view", "ui.business.config.contract"}:
                if record.model:
                    models.add(record.model)
                    target_model = record.model
            elif model in {"sc.dictionary", "sc.approval.scope", "sc.approval.policy"}:
                models.add(model)
                target_model = model
            elif model in {"ir.model.access", "ir.rule", "ir.actions.server"}:
                if record.model_id:
                    models.add(record.model_id.model)
                    target_model = record.model_id.model
            elif model == "res.groups":
                # Role and capability groups are security facts consumed by
                # the generated role catalog and native ACL/menu bindings.
                # The closure test verifies that consumption separately; they
                # do not own a page-matrix target by themselves.
                continue
            elif model == "ir.actions.act_window":
                actions.add(xmlid)
                target_model = record.res_model or ""
                if xmlid == "smart_construction_core.action_sc_enterprise_company":
                    menus.add("smart_construction_core.menu_sc_enterprise_initialization")
                if xmlid == "smart_construction_core.action_sc_site_variation":
                    # The auxiliary native action uses the same model and views as
                    # the formally delivered general variation action.
                    actions.add("smart_construction_core.action_sc_product_site_variation_v1")
                if xmlid == "smart_construction_core.action_sc_employee_work_phone":
                    menus.add("smart_construction_core.menu_sc_employee_management")
            elif model == "ir.actions.act_window.view":
                action_xmlids = {
                    value
                    for value in record.act_window_id.get_external_id().values()
                    if value
                }
                actions.update(action_xmlids)
                target_model = record.act_window_id.res_model or ""
            elif model == "ir.ui.menu":
                menus.add(xmlid)
                target_model = (
                    record.action.res_model
                    if record.action and hasattr(record.action, "res_model")
                    else ""
                )
            else:
                self.fail("unsupported configuration consumer source: " + model)
            if not (models or actions or menus):
                self.fail(
                    "configuration consumer source has no stable target: "
                    + xmlid
                )
            auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS.get(
                target_model,
                {},
            )
            if xmlid in auxiliary.get("sources", ()):
                parent = self.env.ref(auxiliary["parent_menu"])
                self.assertEqual(parent.action, self.env.ref(auxiliary["parent_action"]), xmlid)
                actions.add(auxiliary["parent_action"])
                menus.add(auxiliary["parent_menu"])
            models.update(auxiliary.get("models") or ())
            if auxiliary and not auxiliary.get("reason"):
                self.fail(
                    "auxiliary configuration consumer requires a reason: "
                    + target_model
                )
            requirements.append({
                "source": {
                    "path": path,
                    "xmlid": xmlid,
                    "record_model": model,
                    "target_model": target_model,
                    "native_view_id": record.id if model == "ir.ui.view" else None,
                },
                "models": sorted(models),
                "actions": sorted(actions),
                "menus": sorted(menus),
            })

        all_rows = self._configuration_product_fact_rows()
        for requirement in requirements:
            source = requirement["source"]
            if source["record_model"] != "ir.ui.view":
                continue
            view = self.env.ref(source["xmlid"])
            if requirement["actions"]:
                # Explicit auxiliary parent bindings are checked against the installed action above.
                continue
            for row in all_rows:
                if row["model"] != view.model:
                    continue
                menu = self.env.ref(row["menu_xmlid"])
                window = self.env.ref(row["action_xmlid"])
                if not menu.active or menu.action != window or window._name != "ir.actions.act_window":
                    continue
                for view_id, mode in window.views:
                    if mode != view.type:
                        continue
                    effective = self.env[view.model].get_view(view_id=view_id, view_type=mode, action_id=window.id)
                    selected = self.env["ir.ui.view"].browse(effective["id"])
                    # An action may select an extension directly. Its declared
                    # parents also participate in the architecture Odoo builds.
                    ancestor = selected
                    while ancestor and ancestor != view:
                        ancestor = ancestor.inherit_id
                    if ancestor or (view.mode == "extension" and view in selected._get_inheriting_views()):
                        requirement["menus"].append(row["menu_xmlid"])
        self._resolve_related_menu_consumers(requirements, all_rows)
        all_rows = self._configuration_add_changed_action_rows(
            requirements,
            all_rows,
        )
        self._resolve_button_action_consumers(requirements, all_rows)
        verified_native_views = set(verified_native_views)
        verified_native_views.update(self._assert_contract_ledger_native_consumers(requirements))
        verified_native_views.update(self._assert_material_storage_native_consumers(requirements))
        try:
            return select_configuration_consumer_rows(
                all_rows,
                requirements=requirements,
                verified_native_views=verified_native_views,
            )
        except ValueError as exc:
            self.fail(str(exc))

    def _configuration_product_fact_rows(self):
        """Read window-entry references owned by product fact modules."""
        rows = []
        for menu in self.env["ir.ui.menu"].search([("active", "=", True)]):
            menu_xmlid = str(
                menu.get_external_id().get(menu.id) or ""
            ).strip()
            module_name = menu_xmlid.split(".", 1)[0]
            if not menu_xmlid or (
                module_name not in PRODUCT_FACT_MODULES
                and not module_name.startswith(
                    CUSTOMER_FACT_MODULE_PREFIX
                )
            ):
                continue
            action = menu.action
            if not action or action._name != "ir.actions.act_window":
                continue
            action_xmlid = str(
                action.get_external_id().get(action.id) or ""
            ).strip()
            model = str(action.res_model or "").strip()
            if not action_xmlid or not model:
                continue
            rows.append({
                "menu_xmlid": menu_xmlid,
                "action_xmlid": action_xmlid,
                "model": model,
            })
        self.assertTrue(
            rows,
            "product fact menus are unavailable",
        )
        return rows

    def _configuration_add_changed_action_rows(self, requirements, rows):
        """Ensure changed actions/views have a contract target with or without menus."""
        rows = list(rows)
        known_actions = {
            row["action_xmlid"]
            for row in rows
        }

        def ensure_action(action, requirement):
            if not action or action._name != "ir.actions.act_window":
                return
            action_xmlid = str(
                action.get_external_id().get(action.id) or ""
            ).strip()
            if not action_xmlid or not action.res_model:
                return
            if action_xmlid not in requirement["actions"]:
                requirement["actions"].append(action_xmlid)
            if action_xmlid in known_actions:
                return
            rows.append({
                "menu_xmlid": f"action:{action_xmlid}",
                "action_xmlid": action_xmlid,
                "model": action.res_model,
            })
            known_actions.add(action_xmlid)

        reference_index = {
            "displaying": {},
            "view_cache": {},
        }
        for requirement in requirements:
            source = requirement["source"]
            model = source.get("record_model")
            if model in {
                "ir.actions.act_window",
                "ir.actions.act_window.view",
            }:
                for action_xmlid in requirement.get("actions") or ():
                    ensure_action(
                        self._configuration_resolve_action_reference(
                            action_xmlid
                        ),
                        requirement,
                    )
            elif model == "ir.ui.menu":
                menu = self._configuration_optional_ref(source["xmlid"])
                ensure_action(
                    menu.action
                    if menu
                    and getattr(menu, "_name", "") == "ir.ui.menu"
                    else False,
                    requirement,
                )
            elif model == "ir.ui.view" and source.get("native_view_id"):
                for action in self._configuration_actions_displaying_view(
                    source["native_view_id"],
                    reference_index,
                ):
                    ensure_action(action, requirement)
        return rows

    def _configuration_resolve_action_reference(self, reference):
        raw = str(reference or "").strip()
        if not raw:
            return self.env["ir.actions.act_window"]
        placeholder = re.fullmatch(r"%\(([^()]+)\)d", raw)
        if placeholder:
            raw = placeholder.group(1)
        if raw.isdecimal():
            record = self.env["ir.actions.actions"].browse(int(raw)).exists()
        elif "." in raw:
            record = self._configuration_optional_ref(raw)
        else:
            record = self._configuration_optional_ref(
                f"{CONFIGURATION_MODULE}.{raw}"
            )
        if record and record._name == "ir.actions.act_window":
            return record
        return self.env["ir.actions.act_window"]

    def _configuration_optional_ref(self, xmlid):
        try:
            return self.env.ref(xmlid, raise_if_not_found=False)
        except TypeError:
            try:
                return self.env.ref(xmlid)
            except (KeyError, ValueError):
                return False

    def _configuration_method_action_references(
        self,
        model_name,
        method_name,
        *,
        seen=None,
        parsed_cache=None,
    ):
        """Read action references from method source without executing it."""
        seen = set() if seen is None else seen
        parsed_cache = {} if parsed_cache is None else parsed_cache
        identity = (model_name, method_name)
        if identity in seen or model_name not in self.env:
            return self.env["ir.actions.act_window"]
        seen.add(identity)

        model = self.env[model_name]
        owner = next(
            (
                cls
                for cls in type(model).__mro__
                if method_name in cls.__dict__
            ),
            None,
        )
        if owner is None or not callable(getattr(model, method_name, None)):
            return self.env["ir.actions.act_window"]
        if identity not in parsed_cache:
            try:
                source = inspect.getsource(owner.__dict__[method_name])
            except (OSError, TypeError):
                parsed_cache[identity] = (frozenset(), frozenset(), frozenset())
            else:
                parsed_cache[identity] = static_method_action_references(source)
        raw_references, self_methods, related_methods = parsed_cache[identity]

        actions = self.env["ir.actions.act_window"]
        for reference in raw_references:
            action = self._configuration_resolve_action_reference(reference)
            if action:
                actions |= action
        for nested_method in self_methods:
            actions |= self._configuration_method_action_references(
                model_name,
                nested_method,
                seen=seen,
                parsed_cache=parsed_cache,
            )
        for field_name, nested_method in related_methods:
            field = model._fields.get(field_name)
            if (
                not field
                or field.type != "many2one"
                or field.comodel_name not in self.env
            ):
                continue
            actions |= self._configuration_method_action_references(
                field.comodel_name,
                nested_method,
                seen=seen,
                parsed_cache=parsed_cache,
            )
        return actions

    @staticmethod
    def _configuration_action_context(action):
        raw = action.context
        if not isinstance(raw, str):
            return dict(raw or {})
        try:
            value = safe_eval(
                raw,
                {
                    "active_id": False,
                    "active_ids": [],
                    "active_model": action.res_model,
                    "context": {},
                    "uid": action.env.uid,
                },
            )
        except (NameError, SyntaxError, TypeError, ValueError):
            return {}
        return dict(value) if isinstance(value, dict) else {}

    @staticmethod
    def _configuration_view_family(selected, cache):
        if not selected:
            return frozenset()
        if selected.id in cache:
            return cache[selected.id]
        family = set()
        ancestor = selected
        while ancestor:
            family.add(ancestor.id)
            ancestor = ancestor.inherit_id
        for inherited in selected._get_inheriting_views():
            family.add(
                inherited.id
                if hasattr(inherited, "id")
                else int(inherited)
            )
        cache[selected.id] = frozenset(family)
        return cache[selected.id]

    def _configuration_action_view_families(self, action, cache):
        if action._name != "ir.actions.act_window":
            return frozenset()
        specifications = [
            (view_id, str(view_type).strip())
            for view_id, view_type in action.views
            if str(view_type).strip()
        ]
        if not any(mode == "search" for _, mode in specifications):
            specifications.append((
                action.search_view_id.id if action.search_view_id else False,
                "search",
            ))
        families = set()
        for view_id, mode in specifications:
            if view_id:
                selected = self.env["ir.ui.view"].browse(view_id)
            else:
                fallback_key = (action.id, mode)
                selected = cache.get(fallback_key)
                if selected is None:
                    model = self.env[action.res_model].with_context(
                        **self._configuration_action_context(action)
                    )
                    resolved_mode = (
                        "tree"
                        if mode == "list"
                        else mode
                    )
                    native = model.get_view(
                        view_id=False,
                        view_type=resolved_mode,
                        action_id=action.id,
                    )
                    selected = self.env["ir.ui.view"].browse(
                        int(native.get("id") or native.get("view_id") or 0)
                    )
                    cache[fallback_key] = selected
            families.update(self._configuration_view_family(selected, cache))
        return frozenset(families)

    def _configuration_view_button_action_references(
        self,
        model_name,
        arch,
        *,
        method_cache=None,
    ):
        actions = self.env["ir.actions.act_window"]
        for button in arch.xpath("//button[@type='action' or @type='object']"):
            invisible = str(button.get("invisible") or "").strip()
            if invisible in {"1", "True", "true"}:
                continue
            if button.get("type") == "action":
                action = self._configuration_resolve_action_reference(
                    button.get("name")
                )
                if action:
                    actions |= action
                continue
            method = button.get("name")
            if method:
                actions |= self._configuration_method_action_references(
                    model_name,
                    method,
                    parsed_cache=method_cache,
                )
        return actions

    def _configuration_button_reference_index(self):
        """Index installed view buttons by the actions they statically reference."""
        method_cache = {}
        references = {}
        views = self.env["ir.ui.view"].search([
            ("active", "=", True),
            ("type", "in", ("form", "tree", "list", "kanban", "search")),
        ])
        for view in views:
            if not view.model or not view.arch:
                continue
            arch = etree.fromstring(view.arch.encode())
            actions = self._configuration_view_button_action_references(
                view.model,
                arch,
                method_cache=method_cache,
            )
            for action in actions:
                references.setdefault(action.id, set()).add(view)
        return {
            "references": references,
            "displaying": {},
            "view_cache": {},
        }

    def _configuration_actions_displaying_view(
        self,
        view_id,
        reference_index,
    ):
        cached = reference_index["displaying"].get(view_id)
        if cached is not None:
            return cached
        view = self.env["ir.ui.view"].browse(view_id)
        if not view:
            reference_index["displaying"][view_id] = self.env["ir.actions.act_window"]
            return reference_index["displaying"][view_id]
        actions = self.env["ir.actions.act_window"].search([
            ("res_model", "=", view.model),
        ])
        matches = self.env["ir.actions.act_window"]
        for action in actions:
            if view.id in self._configuration_action_view_families(
                action,
                reference_index["view_cache"],
            ):
                matches |= action
        reference_index["displaying"][view_id] = matches
        return matches

    def _configuration_button_source_pages(
        self,
        pages,
        *,
        action_ids=(),
        view_ids=(),
        menu_action_ids=(),
        reference_index=None,
    ):
        """Trace only modified targets back to their formal source pages."""
        reference_index = (
            reference_index
            if reference_index is not None
            else self._configuration_button_reference_index()
        )
        pages_by_action = {}
        for page, action in pages:
            if action and action._name == "ir.actions.act_window":
                pages_by_action.setdefault(action.id, []).append(page)

        pending = set(action_ids) | set(menu_action_ids)
        for view_id in view_ids:
            pending.update(
                self._configuration_actions_displaying_view(
                    view_id,
                    reference_index,
                ).ids
            )
        matched = {}
        visited = set()
        while pending:
            action_id = pending.pop()
            if action_id in visited:
                continue
            visited.add(action_id)
            for page in pages_by_action.get(action_id, ()):
                matched[configuration_page_key(page)] = page
            for view in reference_index["references"].get(action_id, ()):
                for owner in self._configuration_actions_displaying_view(
                    view.id,
                    reference_index,
                ):
                    if owner.id not in visited:
                        pending.add(owner.id)
        return list(matched.values())

    def _resolve_button_action_consumers(self, requirements, rows):
        """Add the formal source page for statically button-referenced targets."""
        formal_menus = {
            row["menu_xmlid"]
            for row in rows
        }
        pending = [
            requirement
            for requirement in requirements
            if not set(requirement["menus"]).intersection(formal_menus)
        ]
        if not pending:
            return
        pages = []
        for row in rows:
            menu = self._configuration_optional_ref(row["menu_xmlid"])
            action = self._configuration_optional_ref(row["action_xmlid"])
            if (
                menu
                and getattr(menu, "active", True)
                and action
                and menu.action == action
                and getattr(action, "_name", "") == "ir.actions.act_window"
            ):
                pages.append((row, action))
        if not pages:
            return
        reference_index = self._configuration_button_reference_index()
        for requirement in pending:
            source = requirement["source"]
            target_actions = set()
            for xmlid in requirement.get("actions") or ():
                action = self._configuration_resolve_action_reference(xmlid)
                if action:
                    target_actions.update(action.ids)
            target_view_id = source.get("native_view_id")
            menu_action_id = 0
            if source.get("record_model") == "ir.ui.menu":
                menu = self.env.ref(source["xmlid"])
                if (
                    menu
                    and menu.action
                    and menu.action._name == "ir.actions.act_window"
                ):
                    menu_action_id = menu.action.id
            for page in self._configuration_button_source_pages(
                pages,
                action_ids=target_actions,
                view_ids=(
                    (target_view_id,)
                    if target_view_id
                    else ()
                ),
                menu_action_ids=(
                    (menu_action_id,)
                    if menu_action_id
                    else ()
                ),
                reference_index=reference_index,
            ):
                if page["menu_xmlid"] not in requirement["menus"]:
                    requirement["menus"].append(page["menu_xmlid"])

    def _assert_material_storage_native_consumers(self, requirements):
        sources = {requirement["source"]["xmlid"] for requirement in requirements}
        observed = set()
        if MATERIAL_LEGACY_INVENTORY_VIEW in sources:
            observed.add(self._assert_native_inventory_editor(self.env.ref(MATERIAL_LEGACY_INVENTORY_VIEW)))
        auxiliary = CONFIGURATION_AUXILIARY_CONSUMERS["stock.location"]
        inventory = CONFIGURATION_AUXILIARY_CONSUMERS["stock.quant"]
        if not sources.intersection((*auxiliary["sources"], *inventory["sources"])):
            return observed

        from odoo.exceptions import ValidationError

        from .material_stock_fixtures import protected_material_storage

        parent = self.env.ref(auxiliary["parent_menu"])
        warehouse_action = self.env.ref(auxiliary["parent_action"])
        self.assertTrue(parent.active)
        self.assertEqual(parent.action, warehouse_action)
        self.assertIn(self.env.ref("stock.group_stock_manager"), parent.parent_id.groups_id)
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        self.assertTrue(warehouse, "formal warehouse settings have no company warehouse")
        warehouse_form = {mode: view for view, mode in warehouse_action.views}["form"]
        warehouse_view = etree.fromstring(warehouse.get_view(
            view_id=warehouse_form, view_type="form", action_id=warehouse_action.id,
        )["arch"].encode())
        self.assertTrue(warehouse_view.xpath("//button[@name='action_sc_material_locations'][@type='object']"))
        target = warehouse.action_sc_material_locations()
        location_action = self.env.ref(auxiliary["window_action"])
        self.assertEqual(target["id"], location_action.id)
        self.assertEqual(target["res_model"], "stock.location")
        self.assertIn(("company_id", "=", warehouse.company_id.id), target["domain"])
        location_form = {mode: view for view, mode in location_action.views}["form"]
        location_view = etree.fromstring(self.env["stock.location"].get_view(
            view_id=location_form, view_type="form", action_id=location_action.id,
        )["arch"].encode())
        self.assertTrue(location_view.xpath("//button[@name='action_sc_material_storage_inventory'][@type='object']"))
        with self.assertRaisesRegex(ValidationError, "已启用项目材料保护"):
            warehouse.lot_stock_id.action_sc_material_storage_inventory()
        location = protected_material_storage(self.env, warehouse)
        count = location.action_sc_material_storage_inventory()
        self.assertEqual(count["id"], self.env.ref(inventory["window_action"]).id)
        self.assertEqual(count["res_model"], "stock.quant")
        self.assertEqual(count["views"], [(self.env.ref(view).id, mode) for view, mode in inventory["window_views"]])
        self.assertIn(("location_id", "=", location.id), count["domain"])
        return observed

    def _assert_contract_ledger_native_consumers(self, requirements):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
            EditionReleaseSnapshotService,
        )

        observed = set()
        service = EditionReleaseSnapshotService(self.env)
        for direction in ("income", "expense"):
            model_name = f"sc.{direction}.contract.ledger"
            changed_views = {
                source["native_view_id"]
                for requirement in requirements
                for source in (requirement["source"],)
                if source["target_model"] == model_name and source["record_model"] == "ir.ui.view"
            }
            if not changed_views:
                continue
            menu_xmlid = f"{CONFIGURATION_MODULE}.menu_sc_contract_{direction}"
            action_xmlid = f"{CONFIGURATION_MODULE}.action_sc_{direction}_contract_ledger"
            menu = self.env.ref(menu_xmlid)
            action = self.env.ref(action_xmlid)
            self.assertTrue(menu.active, menu_xmlid)
            self.assertEqual(menu.action, action, menu_xmlid)
            self.assertEqual(action.res_model, model_name, action_xmlid)
            effective_views = set()
            for view_id, view_type in action.views:
                native = self.env[model_name].get_view(
                    view_id=view_id, view_type=view_type, action_id=action.id,
                )
                effective_views.add(native.get("id") or native.get("view_id"))
            if action.search_view_id:
                effective_views.add(action.search_view_id.id)
            self.assertFalse(changed_views - effective_views, (action_xmlid, changed_views, effective_views))
            target = {
                "page_key": menu_xmlid,
                "menu_id": menu.id,
                "menu_xmlid": menu_xmlid,
                "action_id": action.id,
                "action_xmlid": action_xmlid,
                "res_model": model_name,
            }
            issues = service._source_target_issues(self.env, [target], validate_widgets=True)
            self.assertFalse(issues, (action_xmlid, issues))
            observed.update(changed_views)
        return observed

    def _resolve_related_menu_consumers(self, requirements, rows):
        """Match containers and alternate menus against installed entry facts.

        A shared model alone does not prove shared access. Require the exact
        action and groups for an alias, or an actual ancestor for a container.
        Leave unresolved requirements intact for the strict selector.
        """
        formal = {row["menu_xmlid"] for row in rows}
        for requirement in requirements:
            source = requirement["source"]
            xmlid = source["xmlid"]
            if source["record_model"] != "ir.ui.menu" or xmlid in formal:
                continue
            menu = self.env.ref(xmlid)
            consumers = set()
            for row in rows:
                entry = self.env.ref(row["menu_xmlid"])
                if menu.action:
                    if entry.action != menu.action or entry.groups_id != menu.groups_id:
                        continue
                    self.assertEqual(entry.action, self.env.ref(row["action_xmlid"]))
                else:
                    parent = entry.parent_id
                    while parent and parent != menu:
                        parent = parent.parent_id
                    if not parent:
                        continue
                consumers.add(row["menu_xmlid"])
            requirement["menus"] = sorted(set(requirement["menus"]) | consumers)

    def _assert_configuration_consumers(self, scope, changed_records, verified_native_views=(), *, company_actor=None):
        import unittest

        from .test_product_capability_contract_matrix import (
            ProductCapabilityContractFacts,
        )

        from odoo.addons.smart_construction_scene.profiles.scene_registry_content import list_scene_entries
        from odoo.addons.smart_construction_scene.services.product_scene_entry_projection import scene_entry_declarations
        from ..services.scenario_surface_projection import load_maintained_runtime_surface, runtime_menu_scope

        # A designed scene can be the sole consumer of a leaf without an
        # act_window. Prove its installed placement and generated route here.
        declarations = {row["menu_xmlid"]: row for row in scene_entry_declarations()}
        archived = set()
        for path, identity, model in changed_records:
            active = scope.get("changed_values", {}).get(path, {}).get(identity, {}).get("active")
            if model == "ir.ui.menu" and active and not self.env.ref(
                identity if "." in identity else f"{CONFIGURATION_MODULE}.{identity}"
            ).active:
                archived.add(identity)
        matrix_records = []
        scenes = set()
        for path, identity, model in dict.fromkeys(changed_records):
            xmlid = identity if "." in identity else CONFIGURATION_MODULE + "." + identity
            if model == "ir.ui.menu" and identity in archived:
                from odoo.addons.smart_core.delivery.runtime_route_authority import published_menu_ids, published_route_authority
                from odoo.addons.smart_construction_scene.services.capability_scene_targets import native_capability_targets_by_menu

                menu = self.env.ref(xmlid)
                published = published_menu_ids(published_route_authority(self.env))
                self.assertTrue(published, "published navigation evidence is empty")
                self.assertNotIn(menu.id, published, xmlid)
                self.assertNotIn(xmlid, native_capability_targets_by_menu(self.env), xmlid)
                self.assertNotIn(xmlid, declarations)
                continue
            if model != "ir.ui.menu" or xmlid not in declarations or self.env.ref(xmlid).action:
                matrix_records.append((path, identity, model))
                continue
            menu = self.env.ref(xmlid)
            self.assertTrue(menu.active, xmlid)
            key = declarations[xmlid]["scene_key"]
            # Installation checks the maintained facts. The active release
            # may predate this installation and is reconciled separately.
            installed = load_maintained_runtime_surface(self.env)
            location = runtime_menu_scope(self.env, surface=installed)[0][xmlid]
            self.assertEqual(location["menu_id"], menu.id, xmlid)
            self.assertIn(key, {row["scenario_key"] for row in location["scenario_locations"]}, xmlid)
            entries = [row for row in list_scene_entries() if row["code"] == key]
            self.assertEqual(entries, [{"code": key, "name": declarations[xmlid]["name"],
                                        "target": {"route": "/s/" + key}}])
            scenes.add(key)
        if not matrix_records:
            return len(scenes) + len(archived)
        all_rows, rows = self._configuration_consumer_rows(
            scope,
            matrix_records,
            verified_native_views,
        )
        if not rows:
            return len(scenes) + len(archived)
        adapter = type(
            "_ScopedConfigurationConsumerAudit",
            (ProductCapabilityContractFacts,),
            {},
        )
        def audit(env, user, selected):
            probe = adapter.__new__(adapter)
            unittest.TestCase.__init__(probe, "runTest")
            probe.env = env
            probe.audit_user = user
            probe.fact_scope = scope
            probe._matrix_rows = lambda: (all_rows, selected)
            probe._audit_all_product_handling_capabilities_align_with_contract_facts()
            probe._audit_all_product_action_controls_align_with_native_contract_facts()

        root = self.env.ref("base.user_root")
        if company_actor is None:
            audit(self.env, root, rows)
            return len(rows) + len(scenes) + len(archived)

        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_menu_ids, published_route_authority,
        )

        authorized = published_menu_ids(published_route_authority(self.env(user=root.id)))
        root_rows = [
            row
            for row in rows
            if (
                row["menu_xmlid"].startswith("action:")
                or self.env.ref(row["menu_xmlid"]).id in authorized
            )
        ]
        if root_rows:
            audit(self.env, root, root_rows)
        company_rows = [row for row in rows if row not in root_rows]
        if company_rows:
            with self.env.cr.savepoint() as fixture:
                actor = company_actor()
                audit(self.env(context=actor.context), actor.user, company_rows)
                fixture.rollback()
        return len(rows) + len(scenes) + len(archived)

    def _assert_initialization_functions(self, path, expected):
        relative = path.removeprefix(CONFIGURATION_PREFIX)
        root = Path(__file__).resolve().parents[1]
        tree = etree.parse(str(root / relative))
        pure_functions = path in getattr(
            self,
            "fact_scope",
            {},
        ).get("initialization_paths", [])
        if pure_functions:
            self.assertFalse(
                tree.xpath("//record[@id] | //menuitem[@id] | //delete"),
                path + " mixes initialization functions with record declarations",
            )
        functions = []
        checked = 0
        for node in tree.xpath("/odoo/function | /odoo/data/function"):
            model = node.get("model")
            name = node.get("name")
            allowed = INITIALIZATION_FUNCTIONS.get(model, {})
            self.assertIn(
                name,
                allowed,
                "unregistered initialization function",
            )
            required_attributes = {"model", "name"}
            self.assertTrue(
                required_attributes.issubset(node.attrib)
                and set(node.attrib) - required_attributes
                in (set(), {"context"}),
                (path, model, name, "function attributes"),
            )
            if model == "ir.ui.menu" and name == "write":
                self.assertEqual(
                    ast.literal_eval(node.get("context", "{}")),
                    {"lang": "en_US"},
                    (path, model, name, "menu correction context"),
                )
            else:
                self.assertNotIn(
                    "context",
                    node.attrib,
                    (path, model, name, "function context"),
                )
            values = list(node)
            argument_kinds = (
                allowed[name]
                if isinstance(allowed[name], tuple)
                else ("literal",) * allowed[name]
            )
            self.assertEqual(
                len(values),
                len(argument_kinds),
                (path, model, name, "argument count"),
            )
            args = []
            argument_signatures = []
            for value, kind in zip(values, argument_kinds):
                if kind == "search":
                    self.assertEqual(
                        value.tag,
                        "function",
                        (path, model, name, "search argument required"),
                    )
                    self.assertEqual(
                        value.get("model"),
                        model,
                        (path, model, name, "search model"),
                    )
                    self.assertEqual(
                        value.get("name"),
                        "search",
                        (path, model, name, "search method"),
                    )
                    self.assertEqual(
                        set(value.attrib),
                        {"model", "name"},
                        (path, model, name, "search attributes"),
                    )
                    operands = list(value)
                    self.assertTrue(
                        1 <= len(operands) <= 2,
                        (path, model, name, "search operand count"),
                    )
                    operand = operands[0]
                    self.assertEqual(
                        operand.tag,
                        "value",
                        (path, model, name, "search domain"),
                    )
                    self.assertEqual(
                        set(operand.attrib),
                        {"eval"},
                        (path, model, name, "search domain eval"),
                    )
                    args.append(safe_eval(
                        operand.get("eval"),
                        {
                            "ref": lambda xmlid: self.env.ref(xmlid).id,
                        },
                    ))
                    signature = "search:" + operand.get("eval")
                    if len(operands) == 2:
                        context = operands[1]
                        self.assertEqual(
                            context.tag,
                            "value",
                            (path, model, name, "search context"),
                        )
                        self.assertEqual(
                            set(context.attrib),
                            {"name", "eval"},
                            (path, model, name, "search context attributes"),
                        )
                        self.assertEqual(
                            context.get("name"),
                            "context",
                            (path, model, name, "search context name"),
                        )
                        self.assertEqual(
                            ast.literal_eval(context.get("eval")),
                            {
                                "active_test": False,
                                "ir.ui.menu.full_list": True,
                            },
                            (
                                path,
                                model,
                                name,
                                "search context differs",
                            ),
                        )
                        signature += ";context:" + context.get("eval")
                    argument_signatures.append(signature)
                    continue
                self.assertEqual(value.tag, "value", (path, model, name))
                self.assertTrue(
                    set(value.attrib) == {"eval"}
                    or (
                        not value.attrib
                        and value.text is not None
                    ),
                    (path, model, name, "literal argument required"),
                )
                args.append(
                    ast.literal_eval(value.get("eval"))
                    if value.get("eval") is not None
                    else value.text
                )
                argument_signatures.append(
                    "eval:" + value.get("eval")
                    if value.get("eval") is not None
                    else "text:" + value.text
                )
            functions.append({
                "model": model,
                "name": name,
                "argument_count": len(values),
                "arguments": argument_signatures,
                "identity": (
                    [model, name, argument_signatures[0]]
                    if (model, name)
                    == ("ir.config_parameter", "set_param")
                    else [model, name]
                ),
            })
            if model == "ir.config_parameter" and name == "set_param":
                self.assertEqual(
                    self.env["ir.config_parameter"].sudo().get_param(args[0]),
                    args[1],
                    (path, model, name, "installed parameter differs"),
                )
                checked += 1
            elif model == "ir.ui.menu" and name == "write":
                target = self.env.ref(
                    "smart_construction_core.menu_sc_project_cost_code"
                )
                self.assertEqual(
                    args[0],
                    [
                        ("id", "=", target.id),
                        ("name", "=", "预算类型"),
                    ],
                    (path, model, name, "menu correction scope differs"),
                )
                self.assertEqual(
                    args[1],
                    {"name": "成本科目"},
                    (path, model, name, "menu correction fields differ"),
                )
                checked += 1
            elif model == "ir.model.data" and name == "write":
                self.assertEqual(len(args[0]), 4, path)
                module, names_domain, model_domain, noupdate = args[0]
                self.assertEqual(module, ("module", "=", CONFIGURATION_MODULE), path)
                self.assertEqual(model_domain, ("model", "=", "ir.ui.menu"), path)
                self.assertEqual(noupdate[:2], ("noupdate", "="), path)
                self.assertIs(noupdate[2], True, path)
                field, operator, selection = names_domain
                self.assertEqual(field, "name", path)
                self.assertIn(operator, ("=", "in"), path)
                identities = [selection] if operator == "=" else selection
                self.assertIsInstance(identities, list, path)
                self.assertTrue(identities, path)
                self.assertEqual(len(set(identities)), len(identities), path)
                self.assertEqual(args[1], {"noupdate": False}, path)
                self.assertIs(args[1]["noupdate"], False, path)
                adjacent = node.xpath("following-sibling::*")[:len(identities)]
                self.assertEqual([declaration.get("id") for declaration in adjacent], identities, path)
                for identity, declaration in zip(identities, adjacent):
                    self.assertRegex(identity, r"^menu_sc_[a-z0-9_]+$", path)
                    if declaration.tag == "menuitem":
                        self.assertTrue(declaration.get("groups"), identity)
                        groups = {"groups": declaration.get("groups")}
                    else:
                        self.assertEqual(declaration.tag, "record", path)
                        self.assertEqual(declaration.get("model"), "ir.ui.menu", identity)
                        self.assertEqual([field.get("name") for field in declaration], ["groups_id"], identity)
                        groups = {"groups_id": etree.tostring(declaration[0], encoding="unicode")}
                    data = self.env["ir.model.data"].sudo().search([
                        module, ("name", "=", identity), model_domain,
                    ]).ensure_one()
                    menu = self.env.ref(f"{CONFIGURATION_MODULE}.{identity}")
                    self.assertEqual(data.res_id, menu.id, identity)
                    self.assertTrue(data.noupdate, (identity, "product menu protection was not reapplied"))
                    self._assert_source_values(relative, identity, menu, groups)
                    checked += 1
            elif model == "sc.product.scenario" and name == (
                "initialize_navigation_entry_exemptions"
            ):
                checked += self._assert_direct_platform_declarations(args[0])
            elif model == "sc.product.scenario" and name == (
                "import_scenario_product_surface"
            ):
                checked += self._assert_scenario_product_surface(args[0])
            elif model == "sc.product.scenario" and name == (
                "initialize_external_navigation_centers"
            ):
                checked += self._assert_external_navigation_centers(args[0])
            elif model == "sc.product.scenario" and name == (
                "validate_handling_admission"
            ):
                result = self.env[
                    "sc.product.scenario"
                ].sudo().validate_handling_admission()
                self.assertEqual(result.get("status"), "ok", result)
                checked += 1
            elif model == "sc.product.policy" and name == (
                "sync_construction_menu_product_policies"
            ):
                checked += self._assert_construction_policy_source(args[0])
            elif model == "sc.product.policy" and name == (
                "protect_product_menu_records"
            ):
                rows = self.env["ir.model.data"].sudo().search([
                    ("model", "=", "ir.ui.menu"),
                    ("module", "=", CONFIGURATION_MODULE),
                    ("name", "=like", "menu_sc_%"),
                ])
                self.assertTrue(rows)
                self.assertTrue(all(rows.mapped("noupdate")))
                checked += len(rows)
            elif model == "sc.approval.policy" and name == "sync_all_tier_definitions":
                checked += self._assert_synced_tier_definitions()
        self.assertEqual(
            functions,
            expected,
            (path, "initialization functions differ from plan"),
        )
        self.assertGreater(checked, 0)
        return checked

    def _assert_synced_tier_definitions(self):
        policies = self.env["sc.approval.policy"].sudo().search([])
        steps = self.env["sc.approval.step"].sudo()
        pending = self.env["tier.review"].sudo().search([
            ("model", "in", policies.mapped("target_model")),
            ("status", "in", ["waiting", "pending"]),
            ("reviewer_group_id", "!=", False),
        ])
        for model in sorted(set(policies.mapped("target_model"))):
            callbacks = policies._tier_server_action_xmlids(model)
            if not callbacks[0]:
                continue
            groups = steps.search([
                ("policy_id.target_model", "=", model),
                ("approve_group_id", "!=", False),
            ]).mapped("approve_group_id")
            groups |= pending.filtered(lambda review: review.model == model).mapped("reviewer_group_id")
            if groups:
                for xmlid in callbacks:
                    action = self.env.ref(xmlid, raise_if_not_found=False) if xmlid else False
                    if action:
                        self._installed_tier_callback_groups[action.id] = set(groups.ids)

        for action_id, groups in self._installed_tier_callback_groups.items():
            action = self.env["ir.actions.server"].browse(action_id)
            self.assertEqual(set(action.groups_id.ids), groups, (action.name, "installed tier callback groups"))

        for policy in policies:
            policy_steps = steps.with_context(active_test=False).search(
                [("policy_id", "=", policy.id)], order="sequence, id",
            )
            if not policy._tier_sync_supported():
                self.assertFalse(policy_steps.mapped("tier_definition_id").filtered("active"), policy.code)
                continue
            self.assertEqual(policy.runtime_state, "tier_validation", policy.code)
            active_steps = policy_steps.filtered(lambda step: step.active and step.approve_group_id)
            self.assertFalse((policy_steps - active_steps).mapped("tier_definition_id"), policy.code)
            for index, run in enumerate(policy._coalesced_tier_step_runs(active_steps), start=1):
                definition, = {step.tier_definition_id for step in run}
                self.assertTrue(definition, policy.code)
                expected = policy._tier_definition_vals(run[0], tier_index=index)
                self.assertEqual(definition.active, expected["active"], policy.code)
                self.assertFalse(policy._tier_definition_semantics_changed(definition, expected), policy.code)
        return len(policies) + len(self._installed_tier_callback_groups)

    def _assert_direct_platform_declarations(self, declarations):
        self.assertIsInstance(declarations, list)
        self.assertTrue(declarations)
        for declaration in declarations:
            self.assertIsInstance(declaration, dict)
            xmlid = declaration["menu_xmlid"]
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            self.assertTrue(menu and menu._name == "ir.ui.menu", xmlid)
            self.assertEqual(
                menu.sc_direct_platform_kind,
                declaration["kind"],
                (xmlid, "direct platform kind"),
            )
            self.assertTrue(menu.sc_scenario_exempt, xmlid)
        return len(declarations)

    def _scenario_binding_rows(self, scenario):
        bindings = scenario.get("bindings")
        if isinstance(bindings, list) and bindings:
            rows = [
                (
                    binding.get("menu_key"),
                    binding.get("intent"),
                    binding.get("sequence"),
                )
                for binding in bindings
                if isinstance(binding, dict)
            ]
        else:
            rows = [
                (menu_xmlid, intent, 10)
                for intent, menu_xmlids in (
                    scenario.get("intents") or {}
                ).items()
                for menu_xmlid in menu_xmlids or []
            ]
        return sorted(
            (
                str(menu_xmlid),
                intent if intent in {
                    "handle", "view", "approve", "report", "master_data"
                } else "view",
                int(sequence or 10),
            )
            for menu_xmlid, intent, sequence in rows
        )

    def _assert_scenario_product_surface(self, surface):
        from ..services.scenario_surface_projection import (
            load_maintained_runtime_surface,
        )

        self.assertIsInstance(surface, dict)
        Scenario = self.env[
            "sc.product.scenario"
        ].sudo().with_context(active_test=False)
        Entry = self.env["sc.product.scenario.entry"].sudo()
        maintained = load_maintained_runtime_surface(self.env)
        generated = {
            row["key"]: row
            for row in maintained.get("scenarios") or []
        }
        scenarios = surface.get("scenarios")
        self.assertIsInstance(scenarios, list)
        self.assertTrue(scenarios)
        checked = 0
        for scenario in scenarios:
            code = str(scenario.get("key") or "").strip()
            self.assertTrue(code)
            record = Scenario.search([("code", "=", code)], limit=1)
            self.assertEqual(len(record), 1, code)
            expected_values = {
                "name": str(scenario.get("name") or code).strip(),
                "description": str(scenario.get("description") or "").strip(),
                "sequence": int(scenario.get("sequence") or 10),
                "enablement_scope": str(
                    scenario.get("enablement_scope") or ""
                ).strip(),
                "owner_center": str(
                    scenario.get("owner_center") or ""
                ).strip(),
            }
            for field_name, expected in expected_values.items():
                self.assertEqual(
                    record[field_name],
                    expected,
                    (code, field_name),
                )
            expected_bindings = self._scenario_binding_rows(scenario)
            actual_bindings = sorted(
                (
                    entry.menu_xmlid,
                    entry.intent,
                    entry.sequence,
                )
                for entry in Entry.search([("scenario_id", "=", record.id)])
            )
            self.assertEqual(
                actual_bindings,
                expected_bindings,
                (code, "installed scenario bindings"),
            )
            if expected_bindings:
                self.assertIn(code, generated, code)
                row = generated[code]
                self.assertEqual(row["name"], expected_values["name"], code)
                self.assertEqual(
                    row["owner_center"],
                    expected_values["owner_center"],
                    code,
                )
                self.assertTrue(row["active"], code)
                self.assertEqual(
                    row["sequence"],
                    expected_values["sequence"],
                    code,
                )
                self.assertEqual(
                    row.get("enablement_scope", ""),
                    expected_values["enablement_scope"],
                    code,
                )
                expected_intents = {}
                for menu_xmlid, intent, _sequence in expected_bindings:
                    expected_intents.setdefault(intent, []).append(menu_xmlid)
                self.assertEqual(
                    {
                        intent: sorted(values)
                        for intent, values in row["intents"].items()
                    },
                    {
                        intent: sorted(values)
                        for intent, values in expected_intents.items()
                    },
                    (code, "generated scenario intents"),
                )
                self.assertEqual(
                    sorted(
                        (
                            binding["menu_key"],
                            binding["intent"],
                            binding["sequence"],
                        )
                        for binding in row["bindings"]
                    ),
                    expected_bindings,
                    (code, "generated scenario bindings"),
                )
            checked += 1

        generated_pages = {
            row["menu_xmlid"]: row
            for row in maintained.get("direct_platform_pages") or []
        }
        for declaration in surface.get("direct_platform_pages") or []:
            xmlid = declaration["menu_xmlid"]
            self.assertIn(xmlid, generated_pages)
            self.assertEqual(
                generated_pages[xmlid]["kind"],
                declaration["kind"],
                xmlid,
            )
            checked += 1
        return checked

    def _assert_external_navigation_centers(self, declarations):
        self.assertIsInstance(declarations, list)
        checked = 0
        for declaration in declarations:
            placement = declaration.get("external_presentation")
            if not placement:
                continue
            menu = self.env.ref(
                declaration["menu_xmlid"],
                raise_if_not_found=False,
            )
            center = self.env.ref(
                placement["center_xmlid"],
                raise_if_not_found=False,
            )
            self.assertTrue(menu and center)
            self.assertEqual(menu.sc_product_center_id, center)
            checked += 1
        self.assertGreater(checked, 0)
        return checked

    def _assert_construction_policy_source(self, source):
        from ..services.locked_menu_policy_contract import (
            load_locked_menu_policy_contract,
        )
        from ..services.product_menu_source import (
            project,
            resolve_native_source,
        )

        self.assertIsInstance(source, dict)
        _, publication = project(resolve_native_source(source))
        generated = load_locked_menu_policy_contract()
        self.assertEqual(generated["payload"], publication)
        products = {
            row["product_key"]: row
            for row in publication.get("products") or []
            if isinstance(row, dict)
        }
        self.assertEqual(
            set(products),
            {"construction.standard", "construction.preview"},
        )
        Policy = self.env["sc.product.policy"].sudo().with_context(
            active_test=False
        )
        checked = 1
        for product_key in ("construction.standard", "construction.preview"):
            product = products[product_key]
            record = Policy.search(
                [("product_key", "=", product_key)],
                limit=1,
            )
            self.assertEqual(len(record), 1, product_key)
            desired = Policy._policy_values_from_product(
                product_key,
                product,
            )
            desired.update(
                role_catalog=publication["role_catalog"],
                role_surface=product["role_surface"],
            )
            for field_name, expected in desired.items():
                actual = record[field_name]
                # Odoo's Json field cache represents empty containers as
                # False; the production projection maps that back to the
                # declared []/{}. Preserve strict comparison for every
                # non-empty value and every other field type.
                if (
                    record._fields[field_name].type == "json"
                    and actual is False
                    and expected in ([], {})
                ):
                    actual = expected
                self.assertEqual(
                    actual,
                    expected,
                    (product_key, field_name),
                )
                checked += 1
        return checked

    def _assert_source_values(self, relative, identity, record, changes=None):
        if not self.fact_scope:
            return
        path = CONFIGURATION_PREFIX + relative
        if changes is None:
            changes = self.fact_scope["changed_values"][path][identity]
        for name, source in changes.items():
            if record._name == "ir.actions.server" and name == "groups_id":
                groups = getattr(self, "_installed_tier_callback_groups", {}).get(record.id)
                if groups is not None:
                    self.assertEqual(set(record.groups_id.ids), groups, identity)
                    continue
            if record._name == "ir.ui.menu" and not source.startswith("<field"):
                field_name = {"parent": "parent_id"}.get(name, name)
                expected = source
                if name in ("parent", "action"):
                    xmlid = (
                        source
                        if "." in source
                        else CONFIGURATION_MODULE + "." + source
                    )
                    expected = self.env.ref(xmlid)
                elif name == "groups":
                    for token in source.split(","):
                        excluded = token.startswith("-")
                        xmlid = token.lstrip("-")
                        self.assertEqual(
                            self.env.ref(xmlid) in record.groups_id,
                            not excluded,
                        )
                    continue
                elif name == "sequence":
                    expected = int(source)
                elif name == "active":
                    expected = source.lower() not in ("false", "0")
            else:
                field = etree.fromstring(source.encode())
                field_name = name
                if field.get("ref"):
                    xmlid = field.get("ref")
                    expected = self.env.ref(
                        xmlid
                        if "." in xmlid
                        else CONFIGURATION_MODULE + "." + xmlid
                    )
                elif field.get("type") == "xml":
                    expected = "".join(
                        etree.tostring(child, encoding="unicode")
                        for child in field
                    )
                    expected = re.sub(
                        r"%\(([^)]+)\)d",
                        lambda match: str(
                            self.env.ref(
                                match.group(1)
                                if "." in match.group(1)
                                else CONFIGURATION_MODULE + "." + match.group(1)
                            ).id
                        ),
                        expected,
                    )
                    # The Odoo loader stores the view without source comments.
                    parser = etree.XMLParser(remove_blank_text=True, remove_comments=True)
                    actual = record.with_context(lang=None)[name]
                    actual_root = etree.fromstring(
                        ("<root>" + actual + "</root>").encode(), parser
                    )
                    expected_root = etree.fromstring(
                        ("<root>" + expected + "</root>").encode(), parser
                    )
                    actual_nodes = list(actual_root)
                    expected_nodes = list(expected_root)
                    if (
                        len(actual_nodes) == 1
                        and actual_nodes[0].tag == "data"
                    ):
                        actual_nodes = list(actual_nodes[0])
                    self.assertEqual(
                        [
                            etree.tostring(node, with_tail=False)
                            for node in actual_nodes
                        ],
                        [
                            etree.tostring(node, with_tail=False)
                            for node in expected_nodes
                        ],
                        (identity, name, "installed XML differs from source"),
                    )
                    continue
                elif field.get("eval") is not None:
                    expected = safe_eval(
                        field.get("eval"),
                        {
                            "ref": lambda value: self.env.ref(
                                value
                                if "." in value
                                else CONFIGURATION_MODULE + "." + value
                            ).id
                        },
                    )
                    if (
                        isinstance(expected, (list, tuple))
                        and record._fields[name].type
                        in ("many2many", "one2many")
                    ):
                        if expected and expected[0] == (5, 0, 0):
                            creates = expected[1:]
                            if not creates:
                                self.assertFalse(
                                    record[name],
                                    (identity, name, "expected empty relation"),
                                )
                                continue
                            if any(
                                not isinstance(command, (list, tuple))
                                or len(command) != 3
                                or command[0] != 0
                                or not isinstance(command[2], dict)
                                for command in creates
                            ):
                                self.fail(
                                    "unsupported relational result obligation: "
                                    + repr(expected)
                                )
                            actual_rows = list(record[name])
                            self.assertEqual(
                                len(actual_rows),
                                len(creates),
                                (identity, name, "created relation count"),
                            )
                            remaining = list(actual_rows)
                            for command in creates:
                                values = command[2]

                                def matches(row):
                                    for field_name, expected_value in values.items():
                                        actual_value = row[field_name]
                                        field_type = row._fields[field_name].type
                                        if field_type == "many2one":
                                            actual_value = actual_value.id
                                        elif field_type in ("many2many", "one2many"):
                                            actual_value = set(actual_value.ids)
                                            expected_value = set(expected_value or [])
                                        if actual_value != expected_value:
                                            return False
                                    return True

                                matched = [row for row in remaining if matches(row)]
                                self.assertEqual(
                                    len(matched),
                                    1,
                                    (identity, name, command),
                                )
                                remaining.remove(matched[0])
                            self.assertFalse(
                                remaining,
                                (identity, name, "unexpected relation rows"),
                            )
                            continue
                        for command in expected:
                            if command[0] == 6:
                                self.assertEqual(
                                    set(record[name].ids),
                                    set(command[2]),
                                    (identity, name, "installed relation differs from source"),
                                )
                            elif command[0] in (3, 4):
                                self.assertEqual(
                                    command[1] in record[name].ids,
                                    command[0] == 4,
                                )
                            else:
                                self.fail(
                                    "unsupported relational result obligation: "
                                    + repr(command)
                                )
                        continue
                    if (
                        record._name == "ir.actions.act_window"
                        and name == "context"
                        and isinstance(expected, dict)
                    ):
                        # Native window actions store the evaluated context as text.
                        self.assertEqual(
                            ast.literal_eval(record.with_context(lang=None).context),
                            expected,
                            (identity, name, "installed action context differs from source"),
                        )
                        continue
                    if (
                        isinstance(expected, (list, tuple, dict))
                        and record._fields[name].type != "json"
                    ):
                        self.fail(
                            "structured value requires explicit result comparison"
                        )
                else:
                    expected = field.text or False
                    descriptor = record._fields[name]
                    if descriptor.type == "integer":
                        expected = int(expected)
                    elif descriptor.type == "boolean":
                        expected = str(expected).lower() not in ("false", "0", "")
            actual = record.with_context(lang=None)[field_name]
            if record._fields[field_name].type == "many2one" and expected is False:
                actual = bool(actual)
            self.assertEqual(
                actual,
                expected,
                (
                    identity,
                    field_name,
                    "installed value differs from changed declaration",
                ),
            )
