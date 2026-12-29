# -*- coding: utf-8 -*-
import importlib.util
import ast
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch


class _ElementWrapper:
    def __init__(self, element, parent=None):
        self._element = element
        self._parent = parent
        self.tag = element.tag
        self.attrib = element.attrib

    @property
    def text(self):
        return self._element.text

    @property
    def tail(self):
        return self._element.tail

    def get(self, key, default=None):
        return self._element.get(key, default)

    def itertext(self):
        return self._element.itertext()

    def getparent(self):
        return self._parent

    def __iter__(self):
        return iter([_ElementWrapper(item, self) for item in list(self._element)])

    def iter(self):
        rows = []

        def visit(element, parent=None):
            current = _ElementWrapper(element, parent)
            rows.append(current)
            for child in list(element):
                visit(child, current)

        visit(self._element, self._parent)
        return iter(rows)

    def __eq__(self, other):
        return isinstance(other, _ElementWrapper) and self._element is other._element

    def __hash__(self):
        return hash(self._element)

    def xpath(self, expr):
        if expr.startswith("./") and not expr.startswith(".//"):
            tag = expr[2:]
            attr = None
            if "[@" in tag and tag.endswith("]"):
                tag, attr = tag[:-1].split("[@", 1)
            return [
                _ElementWrapper(item, self)
                for item in list(self._element)
                if item.tag == tag and (not attr or item.get(attr) is not None)
            ]
        if expr.startswith(".//"):
            tag = expr[3:]
            attr = None
            if "[@" in tag and tag.endswith("]"):
                tag, attr = tag[:-1].split("[@", 1)
            rows = []

            def visit(element, parent):
                for child in list(element):
                    wrapper = _ElementWrapper(child, parent)
                    if child.tag == tag and (not attr or child.get(attr) is not None):
                        rows.append(wrapper)
                    visit(child, wrapper)

            visit(self._element, self)
            return rows
        return []


def _parse_test_xml(raw):
    return sys.modules["lxml"].etree.fromstring(raw)


def _install_lxml_shim():
    if "lxml" in sys.modules:
        return
    try:
        import lxml  # noqa: F401
        return
    except Exception:
        pass

    etree = types.SimpleNamespace()
    etree.fromstring = lambda raw: _ElementWrapper(ET.fromstring(raw.decode("utf-8") if isinstance(raw, bytes) else raw))
    etree.tostring = lambda node, encoding="unicode": ET.tostring(node._element, encoding=encoding)
    lxml_mod = types.ModuleType("lxml")
    lxml_mod.etree = etree
    sys.modules["lxml"] = lxml_mod
    sys.modules["lxml.etree"] = etree


def _install_odoo_shim():
    if "odoo" in sys.modules:
        core_mod = sys.modules.get("odoo.addons.smart_core.core")
        if core_mod is not None:
            core_mod.__path__ = [str(Path(__file__).resolve().parents[1] / "core")]
        return
    odoo_mod = types.ModuleType("odoo")
    odoo_mod._ = lambda message, *args: message % args if args else message
    odoo_mod.models = types.SimpleNamespace()
    odoo_mod.api = types.SimpleNamespace()
    tools_mod = types.ModuleType("odoo.tools")
    safe_eval_mod = types.ModuleType("odoo.tools.safe_eval")
    safe_eval_mod.safe_eval = lambda value, *_args, **_kwargs: ast.literal_eval(value)
    descriptor_module_name = "odoo.addons.smart_core.utils.native_field_descriptor"
    descriptor_path = Path(__file__).resolve().parents[1] / "utils" / "native_field_descriptor.py"
    descriptor_spec = importlib.util.spec_from_file_location(descriptor_module_name, descriptor_path)
    descriptor_mod = importlib.util.module_from_spec(descriptor_spec)
    descriptor_spec.loader.exec_module(descriptor_mod)
    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    utils_mod = types.ModuleType("odoo.addons.smart_core.utils")
    native_modifier_module_name = "odoo.addons.smart_core.utils.native_modifier"
    native_modifier_path = Path(__file__).resolve().parents[1] / "utils" / "native_modifier.py"
    native_modifier_spec = importlib.util.spec_from_file_location(native_modifier_module_name, native_modifier_path)
    native_modifier_mod = importlib.util.module_from_spec(native_modifier_spec)
    native_modifier_spec.loader.exec_module(native_modifier_mod)
    native_action_scope_module_name = "odoo.addons.smart_core.utils.native_action_scope"
    native_action_scope_path = Path(__file__).resolve().parents[1] / "utils" / "native_action_scope.py"
    native_action_scope_spec = importlib.util.spec_from_file_location(
        native_action_scope_module_name,
        native_action_scope_path,
    )
    native_action_scope_mod = importlib.util.module_from_spec(native_action_scope_spec)
    native_action_scope_spec.loader.exec_module(native_action_scope_mod)
    native_collection_module_name = "odoo.addons.smart_core.utils.native_collection_presentation"
    native_collection_path = Path(__file__).resolve().parents[1] / "utils" / "native_collection_presentation.py"
    native_collection_spec = importlib.util.spec_from_file_location(
        native_collection_module_name,
        native_collection_path,
    )
    native_collection_mod = importlib.util.module_from_spec(native_collection_spec)
    native_collection_spec.loader.exec_module(native_collection_mod)
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    root = Path(__file__).resolve().parents[1]
    smart_core_mod.__path__ = [str(root)]
    utils_mod.__path__ = [str(root / "utils")]
    core_mod.__path__ = [str(root / "core")]
    contract_runtime_mod = types.ModuleType("odoo.addons.smart_core.core.contract_runtime")
    contract_runtime_path = Path(__file__).resolve().parents[1] / "core" / "contract_runtime"
    generated_modules = {}
    for name in ("semantic_registry_generated", "domain_field_semantics_generated"):
        module_name = f"odoo.addons.smart_core.core.contract_runtime.{name}"
        spec = importlib.util.spec_from_file_location(module_name, contract_runtime_path / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        generated_modules[name] = module
    semantic_resolver_name = "odoo.addons.smart_core.core.contract_runtime.semantic_resolver"
    semantic_resolver_spec = importlib.util.spec_from_file_location(
        semantic_resolver_name,
        contract_runtime_path / "semantic_resolver.py",
    )
    semantic_resolver_mod = importlib.util.module_from_spec(semantic_resolver_spec)
    sys.modules["odoo"] = odoo_mod
    sys.modules["odoo.tools"] = tools_mod
    sys.modules["odoo.tools.safe_eval"] = safe_eval_mod
    sys.modules["odoo.addons"] = addons_mod
    sys.modules["odoo.addons.smart_core"] = smart_core_mod
    sys.modules["odoo.addons.smart_core.utils"] = utils_mod
    sys.modules["odoo.addons.smart_core.core"] = core_mod
    sys.modules["odoo.addons.smart_core.core.contract_runtime"] = contract_runtime_mod
    sys.modules[descriptor_module_name] = descriptor_mod
    sys.modules[native_modifier_module_name] = native_modifier_mod
    sys.modules[native_action_scope_module_name] = native_action_scope_mod
    sys.modules[native_collection_module_name] = native_collection_mod
    extension_hooks_mod = types.ModuleType(
        "odoo.addons.smart_core.utils.extension_hooks"
    )
    extension_hooks_mod.call_extension_hook_first = (
        lambda *_args, **_kwargs: None
    )
    sys.modules["odoo.addons.smart_core.utils.extension_hooks"] = extension_hooks_mod
    sys.modules[semantic_resolver_name] = semantic_resolver_mod
    semantic_resolver_spec.loader.exec_module(semantic_resolver_mod)


def _load_calendar_mixin():
    _install_lxml_shim()
    _install_odoo_shim()
    root = Path(__file__).resolve().parents[1]
    module_path = root / "app_config_engine" / "services" / "view_Parser" / "parsers_Calendar_Gantt Activity.py"
    spec = importlib.util.spec_from_file_location("calendar_gantt_activity_parser_probe", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._CalendarGanttActivitySearchParserMixin


def _load_kanban_mixin():
    _install_lxml_shim()
    _install_odoo_shim()
    root = Path(__file__).resolve().parents[1]
    module_path = root / "app_config_engine" / "services" / "view_Parser" / "parsers Kanban Pivot Graph.py"
    spec = importlib.util.spec_from_file_location("kanban_pivot_graph_parser_probe", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._KanbanPivotGraphParserMixin


def _load_hierarchy_qweb_mixin():
    _install_lxml_shim()
    _install_odoo_shim()
    root = Path(__file__).resolve().parents[1]
    module_path = root / "app_config_engine" / "services" / "view_Parser" / "parsers_hierarchy_qweb.py"
    spec = importlib.util.spec_from_file_location("hierarchy_qweb_parser_probe", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._HierarchyQwebParserMixin


def _load_tree_form_mixin():
    _install_lxml_shim()
    _install_odoo_shim()
    root = Path(__file__).resolve().parents[1]
    module_path = root / "app_config_engine" / "services" / "view_Parser" / "parsers Tree Form.py"
    spec = importlib.util.spec_from_file_location("tree_form_parser_probe", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._TreeFormParserMixin


def _load_base_mixin():
    _install_lxml_shim()
    _install_odoo_shim()
    root = Path(__file__).resolve().parents[1]
    module_path = root / "app_config_engine" / "services" / "view_Parser" / "base.py"
    spec = importlib.util.spec_from_file_location("base_view_parser_probe", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._BaseViewParserMixin


class _ParserProbe(_load_calendar_mixin()):
    def _safe_eval_expr(self, expr):
        try:
            return eval(expr, {"__builtins__": {}}, {})
        except Exception:
            return None


class _KanbanParserProbe(_load_kanban_mixin()):
    def _safe_eval_expr(self, expr):
        return expr

    def _button_to_action(self, _button, level='header'):
        return None


class _TreeFormParserProbe(_load_tree_form_mixin()):
    def _safe_eval_expr(self, expr):
        try:
            return ast.literal_eval(expr)
        except Exception:
            return None

    def _normalize_modifier_value(self, value):
        return super()._normalize_modifier_value(value)

    def _resolve_action_label(self, button, name):
        return button.get("string") or button.get("title") or name

    def _button_action_safety(self, **_kwargs):
        return {"classification": "safe", "requires_confirm": False, "reason_code": "TEST"}

    def _has_class(self, element, class_name):
        return class_name in (element.get("class") or "").split()

    def _layout_type(self, tag):
        return tag

    def _field_info_for_layout(self, name, fields_info):
        return super()._field_info_for_layout(name, fields_info)

    def _view_bool_attr(self, element, name, default=False):
        value = element.get(name)
        return default if value is None else self._normalize_modifier_value(value)

    def _field_widget_semantics(self, *args):
        return super()._field_widget_semantics(*args)


class _BaseParserProbe(_load_base_mixin()):
    pass


class TestNativeViewParserSurfaces(unittest.TestCase):
    def setUp(self):
        self.parser = _ParserProbe()
        self.kanban_parser = _KanbanParserProbe()
        self.tree_form_parser = _TreeFormParserProbe()
        self.base_parser = _BaseParserProbe()

    def test_normalize_toolbar_preserves_action_and_print_semantics(self):
        toolbar = self.base_parser._normalize_toolbar({
            "action": [{
                "id": 12,
                "type": "ir.actions.act_window",
                "name": "Open records",
                "binding_type": "action",
                "binding_view_types": "list,form",
                "groups_id": "smart_construction_core.group_sc_role_project_manager,base.group_user",
            }],
            "print": [{
                "id": 21,
                "type": "ir.actions.report",
                "name": "Payment request",
                "binding_type": "report",
                "binding_view_types": "form,list",
                "groups_id": "smart_construction_core.group_sc_role_finance_user",
                "report_name": "smart_construction_core.report_payment_request",
                "report_type": "qweb-pdf",
            }],
        })

        self.assertEqual([row["kind"] for row in toolbar["header"]], ["open", "report"])
        self.assertEqual([row["source_group"] for row in toolbar["header"]], ["action", "print"])
        action_payload = toolbar["header"][0]["payload"]
        self.assertEqual(action_payload["native_type"], "ir.actions.act_window")
        self.assertEqual(action_payload["binding_type"], "action")
        self.assertEqual(action_payload["binding_view_types"], ["list", "form"])
        self.assertEqual(action_payload["groups_xmlids"], [
            "smart_construction_core.group_sc_role_project_manager",
            "base.group_user",
        ])
        report_payload = toolbar["header"][1]["payload"]
        self.assertEqual(report_payload["native_type"], "ir.actions.report")
        self.assertEqual(report_payload["binding_type"], "report")
        self.assertEqual(report_payload["binding_view_types"], ["form", "list"])
        self.assertEqual(report_payload["report_name"], "smart_construction_core.report_payment_request")
        self.assertEqual(report_payload["report_type"], "qweb-pdf")

    def test_safe_get_view_data_requests_native_toolbar_with_get_views(self):
        class _NativeViewModel:
            _name = "demo.native.view"

            def __init__(self):
                self.get_views_calls = []

            def get_views(self, views, options=None):
                self.get_views_calls.append((views, options))
                return {
                    "views": {
                        "form": {
                            "id": 77,
                            "model": self._name,
                            "arch": "<form><field name=\"name\"/></form>",
                            "toolbar": {
                                "print": [{
                                    "id": 21,
                                    "type": "ir.actions.report",
                                    "name": "Payment request",
                                    "binding_view_types": "form,list",
                                }],
                            },
                        },
                    },
                    "models": {
                        self._name: {
                            "name": {"type": "char", "string": "Name"},
                        },
                    },
                }

            def get_view(self, *args, **kwargs):
                raise AssertionError("get_view must not bypass Odoo 17 toolbar-aware get_views")

        model = _NativeViewModel()
        self.base_parser.env = types.SimpleNamespace(context={})
        result = self.base_parser._safe_get_view_data(model, "form")

        self.assertEqual(model.get_views_calls, [
            ([(False, "form")], {"toolbar": True}),
        ])
        self.assertEqual(result["_source_view_id"], 77)
        self.assertEqual(result["fields"]["name"]["type"], "char")
        self.assertEqual(result["toolbar"]["print"][0]["id"], 21)

    def test_tree_requests_odoo_list_toolbar_key(self):
        class NativeList:
            def get_views(self, views, options=None):
                key = views[0][1]
                toolbar = {"print": [{"id": 21}]} if key == "list" and options.get("toolbar") else {}
                return {"views": {key: {"arch": "<tree/>", "type": "tree", "toolbar": toolbar}}}

        self.base_parser.env = types.SimpleNamespace(context={})
        result = self.base_parser._safe_get_view_data(NativeList(), "tree")
        self.assertEqual(result["toolbar"]["print"], [{"id": 21}])

    def test_analysis_fields_use_native_metadata_and_xml_label_precedence(self):
        metadata = {
            "state": {"string": "状态", "type": "selection", "selection": [("draft", "草稿")]},
            "amount": {"string": "金额", "type": "monetary"},
        }
        for view_type in ("pivot", "graph"):
            with self.subTest(view_type=view_type):
                result = getattr(self.kanban_parser, "_parse_" + view_type + "_view")(
                    '<%s><field name="state"/><field name="amount" type="measure"/>'
                    '<measure name="amount" string="自定义金额"/></%s>' % (view_type, view_type), metadata)
                dimension = result["dimensions"][0]
                self.assertEqual(dimension["label"], "状态")
                self.assertEqual(dimension["fieldType"], "selection")
                self.assertEqual(dimension["selection"], metadata["state"]["selection"])
                self.assertEqual(result["measures"][0]["label"], "金额")
                self.assertEqual(result["measures"][0]["fieldType"], "monetary")
                self.assertEqual(result["measures"][1]["label"], "自定义金额")
                missing = getattr(self.kanban_parser, "_parse_" + view_type + "_view")(
                    '<%s><field name="unknown"/></%s>' % (view_type, view_type), {})
                self.assertIsNone(missing["dimensions"][0]["label"])
                self.assertIsNone(missing["dimensions"][0]["fieldType"])

    def test_calendar_parser_preserves_native_slots_and_fields(self):
        result = self.parser._parse_calendar_view(
            """
            <calendar date_start="planned_start" date_stop="planned_stop" color="user_id" mode="week">
                <field name="name" string="Title"/>
                <field name="user_id" string="Owner"/>
            </calendar>
            """
        )

        self.assertEqual(result["date_slots"]["start"], "planned_start")
        self.assertEqual(result["date_slots"]["stop"], "planned_stop")
        self.assertEqual(result["color_slots"]["color"], "user_id")
        self.assertEqual([row["name"] for row in result["fields"]], ["name", "user_id"])
        self.assertEqual(result["default_scale"], "week")
        self.assertEqual(result["mode"], "week")

    def test_gantt_parser_preserves_dependency_and_resource_slots(self):
        result = self.parser._parse_gantt_view(
            """
            <gantt date_start="start_date" date_stop="end_date" default_group_by="employee_id" dependency_field="depends_on_ids">
                <field name="name"/>
                <field name="employee_id"/>
            </gantt>
            """
        )

        self.assertEqual(result["date_slots"]["start"], "start_date")
        self.assertEqual(result["resource_slots"]["group_by"], "employee_id")
        self.assertEqual(result["dependency_slots"]["dependency_field"], "depends_on_ids")
        self.assertEqual([row["name"] for row in result["fields"]], ["name", "employee_id"])

    def test_search_parser_preserves_search_fields_and_group_by_metadata(self):
        result = self.parser._parse_search_from_arch(
            """
            <search>
                <field name="partner_id" string="Customer" operator="ilike"/>
                <filter name="mine" string="Mine" domain="[('user_id', '=', uid)]"/>
                <filter name="by_user" string="By User" context="{'group_by': 'user_id'}"/>
            </search>
            """
        )

        self.assertEqual(result["search_fields"][0]["name"], "partner_id")
        self.assertEqual(result["search_fields"][0]["native_locator"], "/search[1]/field[1]")
        self.assertEqual(result["search_fields"][0]["occurrence_index"], 1)
        self.assertEqual(result["group_by_fields"][0]["native_locator"], "/search[1]/filter[2]")
        self.assertEqual(result["filters"][0]["name"], "mine")
        self.assertEqual(result["group_by"], ["user_id"])
        self.assertEqual(result["group_by_fields"][0]["field"], "user_id")

    @patch.dict(sys.modules)
    def test_treasury_action_defaults_survive_native_search_projection(self):
        from test_page_assembler_view_orchestration_versions import _load_page_assembler

        assembler_class = _load_page_assembler()
        from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import assemble_unified_page_contract_v2

        assembler = assembler_class.__new__(assembler_class)
        xml = ET.parse(
            Path(__file__).resolve().parents[3] / "addons/smart_construction_core/views/projection/treasury_ledger_views.xml"
        )
        for action_id, direction in (
            ("action_sc_treasury_ledger_income", "in"),
            ("action_sc_treasury_ledger_payment", "out"),
        ):
            with self.subTest(action=action_id):
                action = xml.find(f".//record[@id='{action_id}']")
                search_id = action.find("field[@name='search_view_id']").get("ref")
                arch = xml.find(f".//record[@id='{search_id}']/field[@name='arch']/search")
                native_search = self.parser._parse_search_from_arch(ET.tostring(arch, encoding="unicode"))
                raw_filter = next(row for row in native_search["filters"] if row["name"] == f"direction_{direction}")
                self.assertNotIn("key", raw_filter)
                domain = ast.literal_eval(action.findtext("field[@name='domain']"))
                context = ast.literal_eval(action.findtext("field[@name='context']"))
                model = action.findtext("field[@name='res_model']")
                data = {
                    "views": {},
                    "model": model,
                    "view_type": "tree",
                    "domain": domain,
                    "context": context,
                    "action_identity": {"action_id": 1, "action_xmlid": f"smart_construction_core.{action_id}"},
                    "action_view_set": {
                        "complete": True,
                        "orderedViews": [
                            {"viewType": view_type, "projectionStatus": "ready"}
                            for view_type in action.findtext("field[@name='view_mode']").split(",")
                        ],
                    },
                }
                assembler._inject_search_view_orchestration(
                    data, env={"app.view.config": None}, model=model,
                    view_context={}, search_contract={"search": native_search},
                )
                assembler._apply_action_search_defaults(data, context)
                contract = assemble_unified_page_contract_v2(data, source_type="ui.contract")
                projected = contract["searchContract"]
                self.assertEqual([row["key"] for row in projected["filters"] if row.get("default")], [f"direction_{direction}"])
                self.assertEqual([row["field"] for row in projected["group_by"] if row.get("default")], ["project_id"])
                self.assertEqual(contract["nativeActionContract"]["actionScope"]["domain"], [("direction", "=", direction)])

    @patch.dict(sys.modules)
    def test_contract_worksheets_project_the_native_contract_number(self):
        from test_page_assembler_view_orchestration_versions import _load_page_assembler

        root = Path(__file__).resolve().parents[2] / "smart_construction_core"
        views = ET.parse(root / "views/core/contract_views.xml")
        profiles = ET.parse(root / "data/contract_execution_component_profile_data.xml")
        assembler_class = _load_page_assembler()
        assembler = assembler_class.__new__(assembler_class)
        assembler.env = {}
        for direction, contract_type in (("income", "out"), ("expense", "in")):
            with self.subTest(direction=direction):
                selector = f".//record[@id='action_construction_contract_{direction}']"
                action = views.find(selector)
                context = ast.literal_eval(profiles.find(f"{selector}/field[@name='context']").get("eval"))
                view_id = action.find("field[@name='view_id']").get("ref")
                arch = views.find(f".//record[@id='{view_id}']/field[@name='arch']/tree")
                fields_info = {node.get("name"): {"type": "char"} for node in arch.findall("field")}
                tree = self.tree_form_parser._parse_tree_view(ET.tostring(arch, encoding="unicode"), fields_info)
                data = {
                    "head": {"model": action.findtext("field[@name='res_model']")},
                    "domain": ast.literal_eval(action.findtext("field[@name='domain']")),
                    "fields": fields_info,
                    "views": {"tree": tree},
                }
                assembler._inject_native_collection_presentation(data, context)

                sheet = tree["collection_presentation"]["config"]["sheet"]
                self.assertIn("name", sheet["fields"])
                self.assertEqual(next(col["label"] for col in sheet["columns"] if col["field"] == "name"), "平台合同编号")
                self.assertEqual(sheet["domain"], [("type", "=", contract_type)])

    def test_search_parser_separates_search_panel_and_duplicate_group_by_occurrences(self):
        result = self.parser._parse_search_from_arch("""
            <search>
                <filter name="by_partner" string="Partner A" context="{'group_by': 'partner_id'}"/>
                <filter name="by_partner" string="Partner B" context="{'group_by': 'partner_id'}"/>
                <field name="name" string="Name"/>
                <searchpanel><field name="company_id" string="Company" hierarchize="1"/></searchpanel>
            </search>
        """)

        self.assertEqual(len(result["group_by_fields"]), 2)
        self.assertEqual([row["occurrence_index"] for row in result["group_by_fields"]], [1, 2])
        self.assertEqual([row["name"] for row in result["search_fields"]], ["name"])
        self.assertEqual(result["search_panel"]["sections"][0]["field"], "company_id")
        self.assertEqual(result["search_panel"]["sections"][0]["native_locator"], "/search[1]/searchpanel[1]/field[1]")
        merged = self.parser._merge_search(result, {})
        self.assertEqual(len(merged["group_by_fields"]), 2)
        self.assertEqual(len(merged["search_panel"]["sections"]), 1)
    def test_workflow_board_requires_group_semantics(self):
        result = self.kanban_parser._parse_kanban_view(
            '<kanban default_group_by="state"><field name="name"/><field name="state"/></kanban>',
            {"name": {}, "state": {}},
        )
        presentation = result["collection_presentation"]
        self.assertEqual(presentation["semantic"], "workflow_board")
        self.assertEqual(presentation["group_field"], "state")
        self.assertTrue(presentation["capabilities"]["grouped_lanes"])

    def test_unknown_kanban_semantic_fails_safe(self):
        result = self.kanban_parser._parse_kanban_view(
            '<kanban><field name="name"/></kanban>',
            {"name": {}},
        )
        presentation = result["collection_presentation"]
        self.assertEqual(presentation["semantic"], "card")
        self.assertFalse(presentation["capabilities"]["grouped_lanes"])

    def test_kanban_template_is_projected_into_shared_semantics(self):
        result = self.kanban_parser._parse_kanban_view(
            """
            <kanban>
              <field name="name"/>
              <field name="amount"/>
              <templates>
                <t t-name="kanban-box">
                  <span t-esc="record.name.value"/>
                  <span t-out="record.amount.value"/>
                </t>
              </templates>
            </kanban>
            """,
            {"name": {"type": "char", "string": "Name"}, "amount": {"type": "monetary", "string": "Amount"}},
        )

        semantics = result["template_semantics"]
        self.assertEqual(semantics["displayFieldNames"], ["name", "amount"])
        self.assertEqual(
            [row["name"] for row in semantics["displayFieldOccurrences"]],
            ["name", "amount"],
        )
        self.assertEqual(semantics["fieldNames"], ["name", "amount"])
        self.assertEqual(semantics["fieldOccurrences"][0]["label"], "Name")
        self.assertTrue(semantics["execution"]["contractSemanticExecution"])
        self.assertFalse(semantics["execution"]["rawTemplateExecution"])

    def test_project_dashboard_kanban_uses_display_order_and_keeps_dependencies(self):
        dashboard_path = (
            Path(__file__).resolve().parents[2]
            / "smart_construction_core"
            / "views"
            / "projection"
            / "project_dashboard_kanban.xml"
        )
        metadata = {
            "name": {"type": "char", "string": "项目名称"},
            "project_code": {"type": "char", "string": "项目编号"},
            "manager_id": {"type": "many2one", "string": "项目经理"},
            "lifecycle_state": {"type": "selection", "string": "项目阶段"},
            "location": {"type": "char", "string": "项目地点"},
            "contract_no": {"type": "char", "string": "合同编号"},
            "dashboard_revenue_actual": {"type": "monetary", "string": "实际收入"},
            "dashboard_cost_actual": {"type": "monetary", "string": "实际成本"},
            "dashboard_profit_actual": {"type": "monetary", "string": "实际毛利"},
            "dashboard_invoice_amount": {"type": "monetary", "string": "开票金额"},
            "dashboard_payment_in": {"type": "monetary", "string": "收款金额"},
            "dashboard_payment_out": {"type": "monetary", "string": "付款金额"},
            "budget_active_cost_target": {"type": "monetary", "string": "成本目标"},
            "budget_active_revenue_target": {"type": "monetary", "string": "收入目标"},
            "cost_ledger_amount_actual": {"type": "monetary", "string": "成本台账金额"},
            "cost_budget_gap": {"type": "monetary", "string": "成本偏差"},
            "dashboard_progress_rate": {"type": "float", "string": "执行进度"},
            "progress_entry_count": {"type": "integer", "string": "进度填报数"},
            "document_completion_rate": {"type": "float", "string": "资料完整率"},
            "document_missing_count": {"type": "integer", "string": "缺失资料数"},
            "document_required_count": {"type": "integer", "string": "所需资料数"},
            "plan_percent": {"type": "float", "string": "计划进度"},
            "actual_percent": {"type": "float", "string": "实际进度"},
        }
        parsed = self.kanban_parser._parse_kanban_view(
            "",
            metadata,
            root=_parse_test_xml(dashboard_path.read_bytes()),
        )
        semantics = parsed["template_semantics"]

        self.assertEqual(
            semantics["displayFieldNames"][:5],
            ["name", "project_code", "lifecycle_state", "manager_id", "dashboard_revenue_actual"],
        )
        self.assertEqual(
            semantics["fieldOccurrences"][0]["label"],
            "项目名称",
        )
        self.assertIn("progress_entry_count", semantics["dependencyFieldNames"])
        self.assertIn("document_missing_count", semantics["dependencyFieldNames"])
        self.assertEqual(
            parsed["collection_presentation"]["semantic"],
            "workflow_board",
        )
        self.assertEqual(
            parsed["collection_presentation"]["group_field"],
            "lifecycle_state",
        )
        self.assertTrue(parsed["collection_presentation"]["capabilities"]["grouped_lanes"])

    def test_project_lifecycle_kanbans_keep_all_declared_display_fields(self):
        lifecycle_path = (
            Path(__file__).resolve().parents[2]
            / "smart_construction_core"
            / "views"
            / "core"
            / "project_lifecycle_kanban_views.xml"
        )
        metadata = {
            "name": {"type": "char", "string": "项目名称"},
            "project_code": {"type": "char", "string": "项目编号"},
            "manager_id": {"type": "many2one", "string": "项目经理"},
            "lifecycle_state": {"type": "selection", "string": "项目阶段"},
            "end_date": {"type": "date", "string": "结束日期"},
        }
        root = _parse_test_xml(lifecycle_path.read_bytes())
        views = root.xpath(".//kanban")
        self.assertEqual(len(views), 2)
        self.assertEqual(
            self.kanban_parser._parse_kanban_view("", metadata, root=views[0])[
                "template_semantics"
            ]["displayFieldNames"],
            ["name", "project_code", "manager_id", "lifecycle_state", "end_date"],
        )
        self.assertEqual(
            self.kanban_parser._parse_kanban_view("", metadata, root=views[1])[
                "template_semantics"
            ]["displayFieldNames"],
            ["name", "lifecycle_state"],
        )

    def test_primary_arch_root_is_reused_across_view_projections(self):
        root = _parse_test_xml(
            '<tree default_order="name"><field name="name" readonly="1"/></tree>'
        )

        structure = self.base_parser._lossless_parse_xml(root)
        modifiers = self.base_parser._collect_modifiers('', root=root)
        tree = self.tree_form_parser._parse_tree_view('', {"name": {"type": "char"}}, root=root)
        search = self.parser._parse_search_from_arch('', root=root)

        self.assertEqual(structure["tag"], "tree")
        self.assertEqual(modifiers["name"]["readonly"][0]["raw"], "1")
        self.assertEqual(tree["columns"], ["name"])
        self.assertEqual(tree["default_order"], "name")
        self.assertEqual(search["filters"], [])

    def test_tree_edit_capability_is_distinct_from_inline_edit_mode(self):
        for edit, expected in (("false", False), ("0", False), ("true", True)):
            with self.subTest(edit=edit):
                result = self.tree_form_parser._parse_tree_view(
                    '<tree edit="%s" editable="bottom"><field name="name"/></tree>' % edit,
                    {"name": {"type": "char"}},
                )
                self.assertIs(result["capabilities"]["can_write"], expected)
                self.assertTrue(result["capabilities"]["inline_edit"])

    def test_tree_header_and_row_buttons_retain_their_native_regions(self):
        root = _parse_test_xml(
            """
            <tree>
                <header>
                    <button name="button_immediate_install" type="object" string="Activate"/>
                </header>
                <field name="name"/>
                <button name="row_action" type="object" string="Row action"/>
            </tree>
            """
        )

        tree = self.tree_form_parser._parse_tree_view(
            "",
            {"name": {"type": "char"}},
            root=root,
        )

        self.assertEqual(
            [row["name"] for row in tree["header_buttons"]],
            ["button_immediate_install"],
        )
        self.assertEqual(
            [row["name"] for row in tree["row_actions"]],
            ["row_action", "open_form"],
        )
        header = tree["header_buttons"][0]
        self.assertEqual(header["level"], "toolbar")
        self.assertEqual(header["source_widget_id"], "page.header")
        self.assertEqual(
            header["native_identity"]["canonical_region"],
            "header_buttons",
        )
        self.assertEqual(
            header["native_identity"]["projection_region"],
            "header_buttons",
        )
        self.assertTrue(header["native_identity"]["authoritative"])

    def test_private_arch_root_is_not_serialized_into_contract(self):
        root = _parse_test_xml('<form><field name="name"/></form>')
        serialized = self.base_parser._serialize_odoo_view({
            "arch": '<form><field name="name"/></form>',
            "fields": {"name": {"type": "char"}},
            "_arch_root": root,
        })

        self.assertNotIn("_arch_root", serialized)
        self.assertEqual(serialized["fields"]["name"]["type"], "char")

    def test_form_parser_preserves_field_occurrence_source_positions(self):
        layout = self.tree_form_parser._extract_form_layout_dom(
            _parse_test_xml(
                '<form><sheet><group>'
                '<field name="name" readonly="1"/>'
                '<field name="name" required="1"/>'
                '</group></sheet></form>'
            ),
            {"name": {"type": "char", "string": "Name"}},
        )

        fields = layout[0]["children"][0]["children"]
        self.assertEqual([row["source_position"] for row in fields], [3, 4])
        self.assertEqual([row["occurrence_index"] for row in fields], [1, 2])
        self.assertNotEqual(fields[0]["native_locator"], fields[1]["native_locator"])

    def test_form_parser_preserves_explicit_root_capability_attributes(self):
        arch = '<form create="0" edit="false" delete="1"><sheet><field name="name"/></sheet></form>'
        result = self.tree_form_parser._parse_form_view(
            arch,
            {"name": {"type": "char", "string": "Name"}},
            "x.model",
            root=_parse_test_xml(arch),
            parsed_structure={},
        )

        self.assertEqual(result["capabilities"]["native_root_attributes"], {
            "create": "0", "edit": "false", "delete": "1",
        })
        self.assertIs(result["capabilities"]["can_create"], False)
        self.assertIs(result["capabilities"]["can_write"], False)
        self.assertIs(result["capabilities"]["can_delete"], True)

    def test_primary_tree_parser_projects_registered_native_collection_semantics(self):
        expected = {
            "smart_hierarchy_browser": "hierarchy_browser",
            "smart_hierarchy_planner": "hierarchy_planner",
            "smart_hierarchical_worksheet": "hierarchical_worksheet",
        }

        for js_class, semantic in expected.items():
            with self.subTest(js_class=js_class):
                result = self.tree_form_parser._parse_tree_view(
                    f'<tree js_class="{js_class}"><field name="name"/></tree>',
                    {"name": {"type": "char", "string": "Name"}},
                )
                self.assertEqual(
                    result["collection_presentation"],
                    {"semantic": semantic, "source": "native_view_derived"},
                )

    def test_primary_tree_parser_does_not_guess_unknown_collection_semantic(self):
        result = self.tree_form_parser._parse_tree_view(
            '<tree js_class="customer_special_tree"><field name="name"/></tree>',
            {"name": {"type": "char", "string": "Name"}},
        )

        self.assertNotIn("collection_presentation", result)

    def test_tree_parser_preserves_duplicate_field_behavior_occurrences(self):
        result = self.tree_form_parser._parse_tree_view(
            """
            <tree>
                <field name="partner_id" readonly="1" can_write="0"/>
                <field name="partner_id" invisible="state == 'done'" can_write="1"/>
            </tree>
            """,
            {"partner_id": {"type": "many2one", "string": "Partner"}},
        )

        self.assertEqual(result["columns"], ["partner_id"])
        self.assertEqual(len(result["column_occurrences"]), 2)
        self.assertEqual(result["column_occurrences"][0]["source_position"], 0)
        self.assertEqual(result["column_occurrences"][0]["field_type"], "many2one")
        self.assertEqual(result["column_occurrences"][1]["source_position"], 1)
        self.assertEqual(result["column_occurrences"][0]["occurrence_index"], 1)
        self.assertEqual(result["column_occurrences"][1]["occurrence_index"], 2)
        self.assertEqual(result["column_occurrences"][0]["modifiers"], {"readonly": True})
        self.assertEqual(result["column_occurrences"][0]["relation_active_actions"], {"write": False})
        self.assertNotIn("can_write", result["column_occurrences"][0]["attributes"])
        self.assertEqual(result["column_occurrences"][1]["modifiers"], {
            "invisible": {
                "kind": "field_compare",
                "field": "state",
                "operator": "==",
                "value": "done",
                "semantics": "python",
                "raw": "state == 'done'",
            }
        })
        self.assertEqual(result["column_occurrences"][1]["relation_active_actions"], {"write": True})
        self.assertNotIn("can_write", result["column_occurrences"][1]["attributes"])

    def test_tree_parser_projects_selection_labels_to_field_occurrences(self):
        result = self.tree_form_parser._parse_tree_view(
            '<tree><field name="state"/></tree>',
            {"state": {"type": "selection", "string": "Status", "selection": [("draft", "Draft"), ("won", "Won")]}},
        )

        self.assertEqual(result["column_occurrences"][0]["selection"], [["draft", "Draft"], ["won", "Won"]])

    def test_tree_occurrence_attrs_modifiers_are_canonical_ast(self):
        result = self.tree_form_parser._parse_tree_view(
            """
            <tree>
                <field name="name" attrs="{'readonly': [('state', '=', 'done')]}"/>
            </tree>
            """,
            {"name": {"type": "char", "string": "Name"}},
        )

        self.assertEqual(result["column_occurrences"][0]["modifiers"]["readonly"], {
            "kind": "field_compare",
            "field": "state",
            "operator": "==",
            "value": "done",
        })

    def test_inline_nodes_preserve_identity_conditions_and_text_order(self):
        root = _parse_test_xml('<form><div>开始<span invisible="not until">结束于'
                               '<b readonly="True">日期</b>（包含）</span>'
                               '<a href="#outstanding">未结清项</a>尾注</div></form>')
        div = self.tree_form_parser._node_to_layout_from_dom(list(root)[0], {})
        span, anchor, tail = div["children"]
        self.assertEqual(span["native_locator"], "/form[1]/div[1]/span[1]")
        self.assertEqual(span["occurrence_index"], 1)
        self.assertEqual(span["modifiers"]["invisible"], {"kind": "not", "expr": {"kind": "field_truthy", "field": "until"}, "raw": "not until"})
        self.assertEqual(span["text"], "结束于")
        self.assertEqual(span["children"][0]["text"], "日期")
        self.assertTrue(span["children"][0]["modifiers"]["readonly"])
        self.assertEqual(span["children"][1]["text"], "（包含）")
        self.assertEqual(anchor["native_locator"], "/form[1]/div[1]/a[1]")
        self.assertEqual(anchor["attributes"]["href"], "#outstanding")
        self.assertEqual(tail["text"], "尾注")

    def test_embedded_widgets_preserve_identity_options_and_modifiers(self):
        root = _parse_test_xml(
            '<form>'
            '<widget name="web_ribbon" title="Paid" options="{\'bg_color\': \'text-bg-success\'}" '
            'invisible="state == \'done\'"/>'
            '<widget name="web_ribbon" title="Draft" options="False"/>'
            '<widget name="sc_stage_requirements" options="deferred_options()"/>'
            '</form>'
        )
        source_nodes = list(root.iter())
        first, second, unsupported = [
            self.tree_form_parser._node_to_layout_from_dom(child, {}, source_nodes)
            for child in list(root)
        ]

        self.assertEqual([first["occurrence_index"], second["occurrence_index"]], [1, 2])
        self.assertNotEqual(first["native_locator"], second["native_locator"])
        self.assertEqual(first["name"], "web_ribbon")
        self.assertEqual(first["label"], "Paid")
        self.assertEqual(first["options"], {"bg_color": "text-bg-success"})
        self.assertEqual(first["options_resolution"], "parsed")
        self.assertIn("invisible", first["modifiers"])
        self.assertIs(second["options"], False)
        self.assertEqual(second["options_resolution"], "parsed")
        self.assertEqual(unsupported["name"], "sc_stage_requirements")
        self.assertEqual(unsupported["options_raw"], "deferred_options()")
        self.assertIsNone(unsupported["options"])
        self.assertEqual(unsupported["options_resolution"], "unsupported")
        self.assertEqual([first["source_position"], second["source_position"], unsupported["source_position"]], [1, 2, 3])

    def test_ribbon_text_alias_matches_odoo_without_inventing_a_title(self):
        for attributes, expected in (
            ({"name": "web_ribbon", "text": "Legacy invoice"}, "Legacy invoice"),
            ({"name": "web_ribbon", "text": "Legacy", "title": "Paid"}, "Paid"),
            ({"name": "web_ribbon"}, ""),
            ({"name": "other_widget", "text": "Not a ribbon"}, ""),
        ):
            with self.subTest(attributes=attributes):
                root = _parse_test_xml('<form><widget ' + ' '.join(
                    '%s="%s"' % item for item in attributes.items()) + '/></form>')
                projected = self.tree_form_parser._node_to_layout_from_dom(list(root)[0], {}, list(root.iter()))
                compatibility = self.tree_form_parser._convert_node_to_layout({
                    "tag": "widget", "attributes": attributes, "children": [],
                }, {})
                self.assertEqual(projected["label"], expected)
                self.assertEqual(compatibility["label"], expected)
                self.assertEqual(projected["attributes"], attributes)

    def test_compatibility_widget_path_preserves_existing_identity_without_manufacturing_one(self):
        parser = self.tree_form_parser
        identified = parser._convert_node_to_layout({
            "tag": "widget",
            "attributes": {
                "name": "web_ribbon",
                "title": "Archived",
                "options": "{}",
                "invisible": "state == 'archived'",
            },
            "native_locator": "/form[1]/widget[1]",
            "occurrence_index": 1,
            "source_position": 4,
            "children": [],
        }, {})
        missing = parser._convert_node_to_layout({
            "tag": "widget",
            "attributes": {"name": "sc_next_actions"},
            "children": [],
        }, {})

        self.assertEqual(identified["native_locator"], "/form[1]/widget[1]")
        self.assertEqual(identified["occurrence_index"], 1)
        self.assertEqual(identified["source_position"], 4)
        self.assertEqual(identified["options"], {})
        self.assertIn("invisible", identified["modifiers"])
        self.assertNotIn("native_locator", missing)
        self.assertNotIn("occurrence_index", missing)

    def test_embedded_widget_options_preserve_false_zero_and_empty_mapping(self):
        for raw, expected in (("False", False), ("0", 0), ("{}", {})):
            with self.subTest(raw=raw):
                node = self.tree_form_parser._native_widget_options(raw)
                self.assertIs(type(node["options"]), type(expected))
                self.assertEqual(node["options"], expected)
                self.assertEqual(node["options_resolution"], "parsed")

    def test_native_behavior_mapping_accepts_non_dict_mapping_carriers(self):
        modifiers, relation = self.tree_form_parser._native_behavior_from_mapping(
            types.MappingProxyType({
                "invisible": "not active",
                "can_create": "0",
            }),
            {"type": "many2one"},
        )
        self.assertEqual(modifiers["invisible"], {
            "kind": "not",
            "expr": {"kind": "field_truthy", "field": "active"},
            "raw": "not active",
        })
        self.assertIs(relation["create"], False)

    def test_native_button_static_body_label_and_explicit_precedence(self):
        parser = self.tree_form_parser
        resolve = super(_TreeFormParserProbe, parser)._resolve_action_label
        for arch, expected in (
            ('<button name="activate">启用<span>货币</span></button>', '启用货币'),
            ('<button name="activate" string="显式">正文</button>', '显式'),
            ('<button name="activate" title="标题">正文</button>', '标题'),
            ('<button name="activate">金额<field name="amount"/></button>', ''),
            ('<button name="activate">提示<widget name="dynamic"/></button>', ''),
            ('<button name="activate">前缀<span invisible="hidden">动态文字</span></button>', ''),
            ('<button name="activate"><span t-if="value">动态文字</span></button>', ''),
            ('<button name="activate"><span hidden="hidden">隐藏</span></button>', ''),
            ('<button name="activate"><span style="display:none">隐藏</span></button>', ''),
            ('<button name="activate"><span class="d-none">隐藏</span></button>', ''),
        ):
            with self.subTest(arch=arch):
                self.assertEqual(resolve(_parse_test_xml(arch), "activate"), expected)

    def test_child_form_only_data_declaration_keeps_type_and_scope(self):
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: {
            "name": {"type": "char"}, "internal_note": {"type": "char"},
        }
        root = _parse_test_xml('<form><field name="line_ids"><tree><field name="name"/></tree>'
                               '<form><group><field name="internal_note" invisible="1" readonly="1" force_save="1"/></group></form>'
                               '</field></form>')
        entry = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root, {"line_ids": {"type": "one2many", "relation": "test.line"}},
        )["line_ids"]
        node = entry["form"]["layout"][0]["children"][0]
        self.assertEqual(node["name"], "internal_note")
        self.assertEqual(node["fieldInfo"]["type"], "char")
        self.assertEqual(node["attributes"]["force_save"], "1")
        self.assertNotIn("internal_note", [row.get("name") if isinstance(row, dict) else row for row in entry["tree"]["columns"]])

    def test_tree_hidden_force_save_is_declared_without_becoming_editable(self):
        result = self.tree_form_parser._parse_tree_view(
            '<tree><field name="hidden_value" invisible="1" readonly="1" force_save="1"/></tree>',
            {"hidden_value": {"type": "char"}},
        )
        self.assertIn("hidden_value", result["columns"])
        occurrence = result["column_occurrences"][0]
        self.assertEqual(occurrence["attributes"]["force_save"], "1")
        self.assertTrue(occurrence["modifiers"]["readonly"])
        self.assertTrue(occurrence["modifiers"]["invisible"])

    def test_tree_open_form_is_additive_and_respects_open_form_view(self):
        fields = {
            "name": {"type": "char", "string": "Name"},
        }
        enabled = self.tree_form_parser._parse_tree_view(
            '<tree open_form_view="1">'
            '<field name="name"/>'
            '<button name="mark_checked" type="object" string="Check"/>'
            '</tree>',
            fields,
        )
        actions = enabled["row_actions"]
        self.assertEqual(
            [row["name"] for row in actions],
            ["mark_checked", "open_form"],
        )
        self.assertEqual(actions[0]["payload"]["method"], "mark_checked")
        self.assertEqual(actions[1], {
            "name": "open_form",
            "label": "打开",
            "kind": "open",
            "level": "row",
            "selection": "single",
            "trigger": "row_click",
            "display_mode": "row_click",
            "intent": "open",
            "payload": {"ref": None, "view_mode": "form"},
        })

        disabled = self.tree_form_parser._parse_tree_view(
            '<tree open_form_view="0">'
            '<field name="name"/>'
            '<button name="mark_checked" type="object" string="Check"/>'
            '</tree>',
            fields,
        )
        self.assertEqual(
            [row["name"] for row in disabled["row_actions"]],
            ["mark_checked"],
        )

    def test_form_field_keeps_raw_and_normalized_modifier_values(self):
        element = _parse_test_xml(
            '<field name="partner_id" modifiers="{\'readonly\': true}" can_create="0"/>'
        )
        node = self.tree_form_parser._node_to_layout_from_dom(
            element,
            {"partner_id": {"type": "many2one"}},
            list(element.iter()),
        )

        self.assertEqual(node["attributes"]["modifiers"], "{'readonly': true}")
        self.assertEqual(node["relation_active_actions"], {"create": False})

    def test_form_relation_active_actions_preserve_dynamic_many2one_and_tags_access(self):
        partner = _parse_test_xml(
            '<field name="partner_id" can_create="state == \'draft\'" '
            'can_write="state != \'done\'"/>'
        )
        partner_node = self.tree_form_parser._node_to_layout_from_dom(
            partner,
            {"partner_id": {"type": "many2one"}},
            list(partner.iter()),
        )
        tags = _parse_test_xml(
            '<field name="tag_ids" widget="many2many_tags" can_create="1" can_write="0"/>'
        )
        tags_node = self.tree_form_parser._node_to_layout_from_dom(
            tags,
            {"tag_ids": {"type": "many2many"}},
            list(tags.iter()),
        )

        self.assertEqual(
            partner_node["relation_active_actions"],
            {
                "create": {
                    "kind": "field_compare",
                    "semantics": "python",
                    "field": "state",
                    "operator": "==",
                    "value": "draft",
                    "raw": "state == 'draft'",
                },
                "write": {
                    "kind": "field_compare",
                    "semantics": "python",
                    "field": "state",
                    "operator": "!=",
                    "value": "done",
                    "raw": "state != 'done'",
                },
            },
        )
        self.assertEqual(
            tags_node["relation_active_actions"],
            {"create": True, "write": False},
        )
        self.assertNotIn("can_create", partner_node["attributes"])
        self.assertNotIn("can_write", partner_node["attributes"])
        self.assertNotIn("can_create", tags_node["attributes"])
        self.assertNotIn("can_write", tags_node["attributes"])

    def test_field_widget_semantics_preserves_date_range_and_semantic_feature(self):
        semantics = self.tree_form_parser._field_widget_semantics(
            "date_start",
            "daterange",
            {
                "end_field": "date_end",
                "sc_semantic_feature": "settlement_line_introduce",
                "sc_readonly_empty_text": "尚未生成",
            },
        )

        self.assertEqual(
            semantics,
            {
                "kind": "date_range",
                "start_field": "date_start",
                "end_field": "date_end",
                "feature": "settlement_line_introduce",
                "readonly_empty_text": "尚未生成",
            },
        )

    def test_native_analytic_widget_declares_readonly_weighted_relation(self):
        expected = {'kind': 'weighted_relation', 'version': 1,
                    'relation_model': 'account.analytic.account', 'label_field': 'display_name',
                    'key_encoding': 'csv_ids', 'value_unit': '%', 'mode': 'readonly', 'empty_text': '未分配'}
        self.assertEqual(self.tree_form_parser._field_widget_semantics('any_field', 'analytic_distribution', {}), expected)
        schema = self.tree_form_parser._tree_column_schema('any_field', {'type': 'json'}, {'widget': 'analytic_distribution'})
        self.assertEqual(schema['widget_semantics'], expected)
        self.assertNotIn('kind', self.tree_form_parser._field_widget_semantics('analytic_distribution', '', {}))
        tree = self.tree_form_parser._parse_tree_view(
            '<tree><field name="same" widget="analytic_distribution"/><field name="same" widget="json"/></tree>',
            {'same': {'type': 'json', 'string': '分配'}},
        )
        self.assertEqual(tree['column_occurrences'][0]['widget_semantics'], expected)
        self.assertNotIn('widget_semantics', tree['column_occurrences'][1])


    def test_root_analytic_semantics_without_options_and_occurrence_isolation(self):
        fields = {'same': {'type': 'json', 'string': 'Allocation'}}
        for widget in ('analytic_distribution', 'json'):
            element = _parse_test_xml(f'<field name="same" widget="{widget}"/>')
            dom = self.tree_form_parser._node_to_layout_from_dom(element, fields, list(element.iter()))
            converted = self.tree_form_parser._convert_node_to_layout(
                {'tag': 'field', 'attributes': {'name': 'same', 'widget': widget}}, fields)
            for layout in (dom, converted):
                semantics = layout['fieldInfo'].get('widget_semantics', {})
                self.assertEqual(semantics.get('kind'), 'weighted_relation' if widget == 'analytic_distribution' else None)
        self.assertNotIn('widget_semantics', fields['same'])

    def test_field_widget_semantics_rejects_invalid_readonly_empty_text(self):
        for value in ("", " " * 4, 42, "x" * 81):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "sc_readonly_empty_text"):
                    self.tree_form_parser._field_widget_semantics(
                        "reference",
                        "",
                        {"sc_readonly_empty_text": value},
                    )

    def test_monetary_occurrences_preserve_currency_field_and_digits(self):
        fields_info = {
            "amount_total": {
                "type": "monetary",
                "string": "Total",
                "currency_field": "company_currency_id",
                "digits": (16, 2),
            }
        }
        tree = self.tree_form_parser._parse_tree_view(
            '<tree><field name="amount_total" widget="monetary"/></tree>',
            fields_info,
        )
        form_element = _parse_test_xml('<field name="amount_total" widget="monetary"/>')
        form = self.tree_form_parser._node_to_layout_from_dom(
            form_element,
            fields_info,
            list(form_element.iter()),
        )

        self.assertEqual(tree["column_occurrences"][0]["currency_field"], "company_currency_id")
        self.assertEqual(tree["column_occurrences"][0]["digits"], [16, 2])
        self.assertEqual(form["fieldInfo"]["currency_field"], "company_currency_id")
        self.assertEqual(form["fieldInfo"]["digits"], [16, 2])
        base_info = self.base_parser._field_info_for_layout("amount_total", fields_info)
        self.assertEqual(base_info["currency_field"], "company_currency_id")
        self.assertEqual(base_info["digits"], [16, 2])

    def test_float_occurrences_preserve_declared_digits_and_percentage_identity(self):
        fields_info = {
            "workload_ratio": {
                "type": "float",
                "string": "Workload",
                "widget": "percentage",
                "digits": (16, 4),
            }
        }
        tree = self.tree_form_parser._parse_tree_view(
            '<tree><field name="workload_ratio" widget="percentage"/></tree>',
            fields_info,
        )

        occurrence = tree["column_occurrences"][0]
        schema = tree["columns_schema"][0]
        self.assertEqual(occurrence["digits"], [16, 4])
        self.assertEqual(occurrence["semantic_type"], "percentage")
        self.assertEqual(schema["semantic_type"], "percentage")
        base_info = self.base_parser._field_info_for_layout("ratio_without_widget", {
            "ratio_without_widget": {"type": "float", "string": "Ratio", "digits": (16, 6)},
        })
        self.assertEqual(base_info["digits"], [16, 6])
        self.assertNotIn("currency_field", base_info)

    def test_widget_source_distinguishes_xml_from_type_derivation(self):
        derived = self.base_parser._field_info_for_layout(
            "amount_total",
            {"amount_total": {"type": "monetary", "string": "Total"}},
        )
        self.assertEqual(derived["widget"], "monetary")
        self.assertEqual(derived["widget_source"], "model_metadata_derived")

        element = _parse_test_xml('<field name="amount_total" widget="percentage"/>')
        form = self.tree_form_parser._node_to_layout_from_dom(
            element,
            {"amount_total": {"type": "float", "string": "Rate"}},
            list(element.iter()),
        )
        self.assertEqual(form["fieldInfo"]["widget"], "percentage")
        self.assertEqual(form["fieldInfo"]["widget_source"], "native_explicit")

    def test_native_view_domain_is_preserved_in_field_descriptors(self):
        raw = "[('project_id', '=', project_id)]"
        context = "{'default_project_id': project_id}"
        options = "{'no_create': True}"
        fields_info = {
            "contract_id": {
                "type": "many2one",
                "string": "合同",
                "relation": "x.contract",
            }
        }
        tree = self.tree_form_parser._parse_tree_view(
            f'<tree><field name="contract_id" domain="{raw}" context="{context}" options="{options}"/></tree>',
            fields_info,
        )
        self.assertEqual(tree["modifiers"]["contract_id"]["domain"], raw)
        self.assertEqual(tree["modifiers"]["contract_id"]["context"], context)
        self.assertEqual(tree["modifiers"]["contract_id"]["widget_options"], {"no_create": True})

        form_element = _parse_test_xml(
            f'<field name="contract_id" domain="{raw}" context="{context}" options="{options}"/>'
        )
        form = self.tree_form_parser._node_to_layout_from_dom(
            form_element,
            fields_info,
            list(form_element.iter()),
        )
        self.assertEqual(form["fieldInfo"]["domain"], raw)
        self.assertEqual(form["fieldInfo"]["context"], context)
        self.assertEqual(form["fieldInfo"]["widget_options"], {"no_create": True})

    def test_reference_field_type_is_not_declared_as_a_widget_spelling(self):
        # A field type is not a widget alias. ``many2one_reference`` used to be
        # passed through as if the view had declared it, so the contract bound a
        # text input that only accepts ``char`` and the client refused the page.
        # The reference spellings must stay undeclared while the declared type and
        # the target-model pointer survive.
        info = self.base_parser._field_info_for_layout(
            "sc_source_res_id",
            {"sc_source_res_id": {
                "type": "many2one_reference", "string": "来源记录",
                "model_field": "sc_source_model",
            }},
        )
        self.assertEqual(info["widget"], "")
        self.assertEqual(info["type"], "many2one_reference")
        self.assertEqual(info.get("model_field"), "sc_source_model")

        reference_info = self.base_parser._field_info_for_layout(
            "resource_ref",
            {"resource_ref": {"type": "reference", "string": "资源"}},
        )
        self.assertEqual(reference_info["widget"], "")
        self.assertEqual(reference_info["type"], "reference")

    def test_native_field_capabilities_are_projected_from_orm_metadata(self):
        info = self.base_parser._field_info_for_layout(
            "project_code",
            {"project_code": {
                "type": "char",
                "string": "项目编码",
                "help": "项目唯一编码",
                "change_default": True,
                "definition_record": "project_id",
                "definition_record_field": "code",
                "group_operator": "count",
                "searchable": True,
                "sortable": False,
                "store": True,
                "translate": True,
                "trim": True,
                "size": 64,
                "related": ["project_id.code"],
                "sc_ui_usage": "fact",
            }},
        )
        self.assertEqual(info["help"], "项目唯一编码")
        self.assertIs(info["change_default"], True)
        self.assertEqual(info["definition_record"], "project_id")
        self.assertEqual(info["definition_record_field"], "code")
        self.assertEqual(info["group_operator"], "count")
        self.assertIs(info["searchable"], True)
        self.assertIs(info["sortable"], False)
        self.assertIs(info["store"], True)
        self.assertIs(info["translate"], True)
        self.assertIs(info["trim"], True)
        self.assertEqual(info["size"], 64)
        self.assertEqual(info["related"], ["project_id.code"])
        self.assertEqual(info["sc_ui_usage"], "fact")

    def test_unmapped_non_reference_types_keep_the_previous_widget_passthrough(self):
        # The reference fix must not silently change unrelated rendering: the
        # legacy form path treats a many2many with no declared widget as the tag
        # renderer, so these spellings must keep their historical value.
        for field_type, expected in (
            ("char", "char"),
            ("selection", "selection"),
            ("many2many", "many2many"),
            ("monetary", "monetary"),
        ):
            with self.subTest(field_type=field_type):
                info = self.base_parser._field_info_for_layout(
                    "probe_field", {"probe_field": {"type": field_type}}
                )
                self.assertEqual(info["widget"], expected)

    def test_non_relational_can_create_remains_raw_without_fake_active_action(self):
        element = _parse_test_xml('<field name="reference" can_create="0"/>')
        node = self.tree_form_parser._node_to_layout_from_dom(
            element,
            {"reference": {"type": "char"}},
            list(element.iter()),
        )

        self.assertEqual(node["attributes"]["can_create"], "0")
        self.assertNotIn("relation_active_actions", node)

    def test_button_action_preserves_native_identity_without_aliasing(self):
        element = _parse_test_xml(
            '<button id="approve_button" type="object" name="approve" string="Approve" title="Approval" '
            'help="Help text" data-hotkey="a" special="save" context="{\'x\': 1}" '
            'domain="[(\'state\', \'=\', \'draft\')]" confirm="Confirm" icon="fa-check"/>'
        )
        action = self.tree_form_parser._button_to_action(element, level="body")

        self.assertEqual(action["native_identity"]["name"], "approve")
        self.assertEqual(action["native_identity"]["id"], "approve_button")
        self.assertEqual(action["native_identity"]["title"], "Approval")
        self.assertEqual(action["native_identity"]["data_hotkey"], "a")
        self.assertEqual(action["native_identity"]["special"], "save")
        self.assertEqual(action["native_identity"]["confirm_raw"], "Confirm")
        self.assertEqual(action["native_identity"]["icon"], "fa-check")
        self.assertEqual(action["presentation"]["icon"], "fa-check")
        self.assertEqual(action["native_identity"]["occurrence_index"], 1)
        self.assertEqual(action["native_identity"]["canonical_region"], "layout")
        self.assertTrue(action["native_identity"]["authoritative"])

    def test_button_help_does_not_manufacture_native_confirmation(self):
        element = _parse_test_xml(
            '<button type="object" name="action_open_help" string="Help" help="Descriptive help only"/>'
        )

        action = self.tree_form_parser._button_to_action(element, level="header")

        self.assertEqual(action["native_identity"]["help"], "Descriptive help only")
        self.assertIsNone(action["native_identity"]["confirm_raw"])
        self.assertFalse(action["action_safety"]["requires_confirm"])
        self.assertEqual(action["payload"]["confirm"], "")

    def test_header_secondary_button_remains_a_direct_secondary_action(self):
        element = _parse_test_xml(
            '<button type="object" name="action_submit" string="Submit" class="btn-secondary"/>'
        )

        action = self.tree_form_parser._button_to_action(element, level="header")

        self.assertEqual(action["presentation"]["tier"], "secondary")

    def test_object_button_projects_declared_public_parameters(self):
        for key in ("document_layout", "_private", "invalid.name"):
            options = repr({"required_params": [key]})
            element = _parse_test_xml(f'<button type="object" name="action_settings" string="Settings" options="{options}"/>')
            action = self.tree_form_parser._button_to_action(element, level="header")
            self.assertEqual(action.get("required_params", []), [key] if key == "document_layout" else [])

    def test_smart_button_projects_to_authoritative_stat_region(self):
        element = _parse_test_xml(
            '<button class="oe_stat_button" type="object" name="action_open_lines" string="Lines"/>'
        )

        action = self.tree_form_parser._button_to_action(element, level="smart")

        identity = action["native_identity"]
        self.assertEqual(identity["canonical_region"], "stat_buttons")
        self.assertEqual(identity["projection_region"], "stat_buttons")
        self.assertTrue(identity["authoritative"])
        self.assertEqual(action["level"], "smart")
        self.assertEqual(action["visible_profiles"], ["edit", "readonly"])

    def test_record_bound_stat_window_action_excludes_create_profile(self):
        element = _parse_test_xml(
            '<button class="oe_stat_button" type="action" name="%(action_payment_ledger)d" '
            'string="Ledger" context="{\'default_request_id\': context.get(\'active_id\')}"/>'
        )

        action = self.tree_form_parser._button_to_action(element, level="smart")

        self.assertEqual(action["visible_profiles"], ["edit", "readonly"])

    def test_independent_stat_window_action_preserves_create_profile(self):
        element = _parse_test_xml(
            '<button class="oe_stat_button" type="action" name="%(action_quick_create_wizard)d" '
            'string="Quick create"/>'
        )

        action = self.tree_form_parser._button_to_action(element, level="smart")

        self.assertEqual(action["visible_profiles"], ["create", "edit", "readonly"])

    def test_record_bound_stat_action_expression_detection_is_structural(self):
        self.assertTrue(self.tree_form_parser._native_expr_references_current_record("{'x': id}"))
        self.assertTrue(
            self.tree_form_parser._native_expr_references_current_record(
                "[('request_id', '=', context['active_id'])]"
            )
        )
        self.assertFalse(
            self.tree_form_parser._native_expr_references_current_record(
                "{'default_manager_id': uid, 'label': 'active_id'}"
            )
        )
        self.assertTrue(
            self.tree_form_parser._native_expr_references_current_record(
                "{'default_request_id': context.get('active_id')"
            )
        )


    def test_x2many_inline_tree_reuses_occurrence_aware_parser(self):
        relation_fields = {
            "partner_id": {"type": "many2one", "relation": "res.partner", "string": "Partner"},
            "amount": {"type": "float", "string": "Amount"},
        }
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: relation_fields
        root = _parse_test_xml(
            """
            <form>
                <field name="line_ids">
                    <tree>
                        <field name="partner_id" can_write="0" readonly="1"/>
                        <field name="partner_id" can_write="1" invisible="state == 'done'"/>
                        <group><button name="open_partner" type="object" string="Open"/></group>
                        <field name="amount"/>
                    </tree>
                </field>
            </form>
            """
        )

        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root,
            {"line_ids": {"type": "one2many", "relation": "test.line"}},
        )
        tree = result["line_ids"]["tree"]
        partner_occurrences = [
            row for row in tree["column_occurrences"] if row["name"] == "partner_id"
        ]
        self.assertEqual(len(partner_occurrences), 2)
        self.assertEqual([row["occurrence_index"] for row in partner_occurrences], [1, 2])
        self.assertEqual(partner_occurrences[0]["relation_active_actions"], {"write": False})
        self.assertEqual(partner_occurrences[1]["relation_active_actions"], {"write": True})
        self.assertEqual(partner_occurrences[0]["modifiers"], {"readonly": True})
        self.assertEqual(partner_occurrences[1]["modifiers"], {
            "invisible": {
                "kind": "field_compare",
                "field": "state",
                "operator": "==",
                "value": "done",
                "semantics": "python",
                "raw": "state == 'done'",
            }
        })
        self.assertEqual(
            [action["name"] for action in tree["row_actions"]],
            ["open_partner", "open_form"],
        )
        self.assertEqual(tree["row_actions"][0]["payload"]["method"], "open_partner")
        self.assertEqual(tree["row_actions"][1]["trigger"], "row_click")
        self.assertEqual(
            [row["name"] for row in tree["columns"]],
            ["partner_id", "amount"],
        )
        self.assertEqual(result["line_ids"]["policies"]["ui_labels"]["remove"], "删除")
        self.assertEqual(result["line_ids"]["policies"]["ui_labels"]["cancel_create"], "取消新增")
        self.assertEqual(result["line_ids"]["policies"]["ui_labels"]["restore"], "撤销删除")

    def test_many2many_unlink_and_explicit_deactivate_remain_distinct(self):
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: {
            "name": {"type": "char", "string": "Name"},
        }
        root = _parse_test_xml(
            """
            <form>
                <field name="tag_ids">
                    <tree delete="0">
                        <field name="name"/>
                        <button name="action_deactivate" type="object" string="停用"/>
                    </tree>
                </field>
            </form>
            """
        )

        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root,
            {"tag_ids": {"type": "many2many", "relation": "test.tag"}},
        )
        entry = result["tag_ids"]
        self.assertFalse(entry["policies"]["can_unlink"])
        self.assertEqual(entry["policies"]["ui_labels"]["remove"], "解除关联")
        self.assertEqual(entry["policies"]["ui_labels"]["cancel_create"], "取消新增")
        self.assertEqual(entry["tree"]["row_actions"][0]["label"], "停用")
        self.assertEqual(entry["tree"]["row_actions"][0]["payload"]["method"], "action_deactivate")

        explicit = {"ui_labels": {"remove": "停用", "restore": "恢复启用"}}
        self.tree_form_parser._merge_x2many_ui_labels(explicit, "one2many")
        self.assertEqual(explicit["ui_labels"]["remove"], "停用")
        self.assertEqual(explicit["ui_labels"]["cancel_create"], "取消新增")
        self.assertEqual(explicit["ui_labels"]["restore"], "恢复启用")
        self.assertEqual(explicit["ui_labels"]["pending_removal"], "待删除")

    def test_x2many_policies_preserve_native_create_edit_and_delete_capabilities(self):
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: {
            "name": {"type": "char", "string": "Name"},
        }
        root = _parse_test_xml(
            """
            <form>
                <field name="line_ids">
                    <tree editable="bottom" create="false" delete="false">
                        <field name="name"/>
                    </tree>
                </field>
            </form>
            """
        )

        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root,
            {"line_ids": {"type": "one2many", "relation": "test.line"}},
        )

        policies = result["line_ids"]["policies"]
        self.assertTrue(policies["inline_edit"])
        self.assertFalse(policies["can_create"])
        self.assertFalse(policies["can_unlink"])

    def test_x2many_business_columns_consume_native_visibility_contract(self):
        relation_fields = {
            "sequence": {"type": "integer", "string": "Sequence"},
            "technical_id": {"type": "many2one", "relation": "test.technical", "string": "Technical"},
            "source_id": {"type": "many2one", "relation": "test.source", "string": "Source"},
            "name": {"type": "char", "string": "Name"},
            "auxiliary": {"type": "char", "string": "Auxiliary"},
        }
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: relation_fields
        root = _parse_test_xml(
            """
            <form>
                <field name="line_ids">
                    <tree editable="bottom">
                        <field name="sequence" widget="handle"/>
                        <field name="technical_id" invisible="1"/>
                        <field name="source_id" invisible="state == 'done'"/>
                        <field name="name"/>
                        <field name="auxiliary" optional="hide"/>
                    </tree>
                </field>
            </form>
            """
        )

        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root,
            {"line_ids": {"type": "one2many", "relation": "test.line"}},
        )
        tree = result["line_ids"]["tree"]

        self.assertEqual([row["name"] for row in tree["columns"]], ["source_id", "name"])
        schema = {row["name"]: row for row in tree["columns_schema"]}
        self.assertTrue(schema["technical_id"]["invisible"])
        self.assertEqual(schema["auxiliary"]["optional"], "hide")
        self.assertEqual(schema["source_id"]["invisible"]["field"], "state")

    def test_x2many_business_columns_include_only_native_autosave_tags(self):
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: {
            "name": {"type": "char"},
            "tags": {"type": "many2many", "relation": "test.tag"},
            "other_tags": {"type": "many2many", "relation": "test.tag"},
        }
        root = _parse_test_xml("""
            <form><field name="lines"><tree editable="bottom">
                <field name="name"/>
                <field name="tags" widget="autosave_many2many_tags" optional="hide"/>
                <field name="other_tags" widget="many2many_tags"/>
            </tree></field></form>
        """)
        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root, {"lines": {"type": "one2many", "relation": "test.line"}},
        )
        self.assertEqual([column["name"] for column in result["lines"]["tree"]["columns"]], ["name", "tags"])
        root.xpath(".//tree")[0].attrib["edit"] = "false"
        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root, {"lines": {"type": "one2many", "relation": "test.line"}},
        )
        self.assertEqual([column["name"] for column in result["lines"]["tree"]["columns"]], ["name"])

    def test_duplicate_x2many_host_occurrence_fails_closed(self):
        self.tree_form_parser._safe_relation_fields_for_subview = lambda _relation: {
            "name": {"type": "char", "string": "Name"},
        }
        root = _parse_test_xml(
            """
            <form>
                <field name="line_ids"><tree><field name="name"/></tree></field>
                <group><field name="line_ids"><tree><field name="name"/></tree></field></group>
            </form>
            """
        )
        result = self.tree_form_parser._collect_x2many_subviews_from_dom(
            root,
            {"line_ids": {"type": "one2many", "relation": "test.line"}},
        )
        entry = result["line_ids"]
        self.assertTrue(entry["host_occurrence_ambiguous"])
        self.assertEqual(entry["host_occurrence_count"], 2)
        self.assertFalse(entry["policies"]["inline_edit"])
        self.assertEqual(entry["policies"]["reason_code"], "AMBIGUOUS_NATIVE_HOST_OCCURRENCE")


class ActivitySurfaceParserTests(unittest.TestCase):
    def _parser(self):
        mixin = _load_calendar_mixin()

        class Parser(mixin):
            @staticmethod
            def _safe_eval_expr(value):
                return {"kind": "raw", "value": value}

        return Parser()

    def test_activity_occurrences_preserve_fields_decorations_template_and_actions(self):
        parsed = self._parser()._parse_activity_view("""
            <activity activity_type="x_kind" date_deadline="x_due" user_id="x_owner">
              <field name="company_currency_id"/>
              <field name="x_subject" string="Subject"/>
              <field name="x_subject" string="Subject copy" decoration-info="state == 'new'"/>
              <templates><t t-name="activity-box"><div><field name="x_due" widget="date"/><field name="x_partner"/><field name="x_amount" widget="monetary"/></div></t></templates>
              <button type="object" name="open_item" string="Open"/>
              <button type="button" name="client_only" string="Client"/>
              <button type="object" string="Missing name"/>
            </activity>
        """, {
            "company_currency_id": {"type": "many2one", "relation": "res.currency", "string": "Currency"},
            "x_subject": {"type": "char", "string": "Subject"},
            "x_due": {"type": "date", "string": "Due"},
            "x_partner": {"type": "many2one", "relation": "res.partner", "string": "Partner"},
            "x_amount": {"type": "monetary", "currency_field": "company_currency_id", "digits": [16, 2], "string": "Amount"},
        })
        self.assertEqual(parsed["activity_type_slots"], {"type": "x_kind"})
        self.assertEqual(parsed["deadline_slots"], {"deadline": "x_due"})
        self.assertEqual(parsed["assignee_slots"], {"assignee": "x_owner"})
        subjects = [row for row in parsed["field_occurrences"] if row["name"] == "x_subject"]
        self.assertEqual([row["occurrence_index"] for row in subjects], [1, 2])
        self.assertEqual([row["name"] for row in parsed["fields"]].count("x_subject"), 1)
        self.assertEqual(subjects[1]["decorations"][0]["class"], "info")
        occurrences = {row["name"]: row for row in parsed["field_occurrences"] if row["name"] != "x_subject"}
        self.assertEqual(occurrences["company_currency_id"]["label"], "Currency")
        self.assertEqual(occurrences["x_due"]["label"], "Due")
        self.assertEqual(occurrences["x_partner"]["field_type"], "many2one")
        self.assertEqual(occurrences["x_amount"]["field_type"], "monetary")
        self.assertEqual(occurrences["x_amount"]["currency_field"], "company_currency_id")
        self.assertEqual(occurrences["x_amount"]["digits"], [16, 2])
        self.assertEqual(parsed["template"]["names"], ["activity-box"])
        self.assertEqual(
            parsed["template_semantics"]["fieldNames"],
            ["x_due", "x_partner", "x_amount"],
        )
        self.assertTrue(parsed["template_semantics"]["execution"]["contractSemanticExecution"])
        self.assertTrue(parsed["template"]["nodes"])
        self.assertNotIn("open_item", str(parsed["template"]))
        self.assertEqual(len(parsed["actions"]), 1)
        self.assertEqual(parsed["actions"][0]["native_identity"]["name"], "open_item")
        self.assertTrue(parsed["actions"][0]["native_identity"]["authoritative"])

    def test_activity_parser_fails_closed_without_activity_root(self):
        parser = self._parser()
        with self.assertRaises(ValueError):
            parser._parse_activity_view("")
        with self.assertRaises(ValueError):
            parser._parse_activity_view("<form><field name='x'/></form>")
        with self.assertRaises(Exception):
            parser._parse_activity_view("<activity>")


class HierarchyQwebSurfaceParserTests(unittest.TestCase):
    def _parser(self):
        return _load_hierarchy_qweb_mixin()()

    def test_hierarchy_parser_preserves_parent_child_template_fields_and_actions(self):
        parsed = self._parser()._parse_hierarchy_view(
            """
            <hierarchy child_field="child_ids" draggable="1" icon="fa-users">
              <field name="name"/>
              <field name="name" string="Name copy"/>
              <field name="manager_id" widget="many2one_avatar"/>
              <templates>
                <t t-name="hierarchy-box">
                  <field name="name"/>
                  <button type="action" name="216" string="Employees"/>
                </t>
              </templates>
            </hierarchy>
            """,
            {
                "name": {"type": "char", "string": "Name"},
                "manager_id": {
                    "type": "many2one",
                    "relation": "hr.employee",
                    "string": "Manager",
                },
            },
            order="name asc",
        )

        self.assertEqual(parsed["parent_field"], "parent_id")
        self.assertEqual(parsed["child_field"], "child_ids")
        self.assertEqual(parsed["label_field"], "name")
        self.assertTrue(parsed["draggable"])
        self.assertEqual(parsed["icon"], "fa-users")
        self.assertEqual(parsed["order"], "name asc")
        self.assertEqual(
            [row["occurrence_index"] for row in parsed["fields"] if row["name"] == "name"],
            [1, 2, 3],
        )
        self.assertEqual(parsed["template_names"], ["hierarchy-box"])
        self.assertEqual(parsed["actions"][0]["name"], "216")
        self.assertTrue(parsed["node_occurrences"])
        self.assertTrue(parsed["source_authority"]["no_business_fact_authority"])

    def test_qweb_parser_projects_executable_semantics_through_contract(self):
        parsed = self._parser()._parse_qweb_view(
            """
            <t t-name="example.contact">
              <t t-set="heading" t-value="'Contact'"/>
              <div t-if="object" t-attf-class="contact-{{ object.id }}">
                <t t-foreach="lines" t-as="line">
                  <span t-field="line.name"/>
                </t>
                <t t-call="base.contact_name"/>
                <button type="object" name="open_contact" string="Open"/>
              </div>
            </t>
            """,
            identity={
                "view_id": 91,
                "xml_id": "base.example_contact",
                "name": "example.contact",
                "model": "res.partner",
            },
        )

        self.assertEqual(parsed["template_names"], ["example.contact"])
        self.assertEqual(parsed["root_tag"], "t")
        self.assertFalse(parsed["raw_template_execution"])
        self.assertTrue(parsed["contract_semantic_execution"])
        self.assertTrue(parsed["semantics"]["execution"]["contractSemanticExecution"])
        self.assertTrue(parsed["source_authority"]["projection_only"])
        self.assertEqual(parsed["identity"]["view_id"], 91)
        self.assertTrue(parsed["node_occurrences"])
        self.assertTrue(parsed["expression_occurrences"])
        self.assertEqual(parsed["field_occurrences"][0]["attributes"]["t-field"], "line.name")
        self.assertEqual(parsed["include_occurrences"][0]["attributes"]["t-call"], "base.contact_name")
        self.assertEqual(parsed["action_occurrences"][0]["attributes"]["name"], "open_contact")
        self.assertIn("name", parsed["semantics"]["fieldNames"])
        self.assertEqual(parsed["semantics"]["actionOccurrences"][0]["name"], "open_contact")
        self.assertEqual(parsed["semantics"]["includeOccurrences"][0]["name"], "base.contact_name")


if __name__ == "__main__":
    unittest.main()
