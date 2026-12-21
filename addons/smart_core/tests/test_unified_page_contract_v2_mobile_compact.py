# -*- coding: utf-8 -*-
import importlib.util
import json
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path
from unittest import mock


CORE_DIR = Path(__file__).resolve().parents[1] / "core"
REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class _FixtureElement:
    def __init__(self, element, parent=None):
        self._element = element
        self._parent = parent
        self.tag = element.tag
        self.attrib = element.attrib
        self.text = element.text
        self.tail = element.tail
        self._children = [_FixtureElement(child, self) for child in element]

    def __iter__(self):
        return iter(self._children)

    def iter(self):
        yield self
        for child in self:
            yield from child.iter()

    def get(self, key, default=None):
        return self._element.get(key, default)

    def getparent(self):
        return self._parent

    def xpath(self, expr):
        if "contains(" in expr:
            return []
        if expr == ".//header//button":
            return [
                _FixtureElement(button, self)
                for header in self._element.iter("header")
                for button in header.iter("button")
            ]
        descendant = expr.startswith(".//")
        direct = expr.startswith("./") and not descendant
        query = expr[3:] if descendant else expr[2:] if direct else expr
        if "/" in query or " and " in query:
            return []
        attr_name = ""
        attr_value = None
        tag = query
        if "[@" in query and query.endswith("]"):
            tag, predicate = query[:-1].split("[@", 1)
            if "=" in predicate:
                attr_name, raw_value = predicate.split("=", 1)
                attr_value = raw_value.strip().strip("'\"")
            else:
                attr_name = predicate
        candidates = list(self._element) if direct else list(self._element.iter())
        rows = []
        for candidate in candidates:
            if candidate is self._element:
                continue
            if tag not in ("*", candidate.tag):
                continue
            if attr_name and candidate.get(attr_name) is None:
                continue
            if attr_value is not None and candidate.get(attr_name) != attr_value:
                continue
            rows.append(_FixtureElement(candidate, self))
        return rows


def _install_lxml_fixture_shim():
    if "lxml" in sys.modules:
        return
    etree = types.SimpleNamespace(
        fromstring=lambda raw: _FixtureElement(ET.fromstring(raw.decode("utf-8") if isinstance(raw, bytes) else raw)),
        tostring=lambda node, encoding="unicode": ET.tostring(node._element, encoding=encoding),
    )
    lxml_module = types.ModuleType("lxml")
    lxml_module.etree = etree
    sys.modules["lxml"] = lxml_module
    sys.modules["lxml.etree"] = etree


sys.modules.setdefault("odoo", types.ModuleType("odoo"))
sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
smart_core_pkg.__path__ = [str(CORE_DIR.parent)]
core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
core_pkg.__path__ = [str(CORE_DIR)]
smart_core_pkg.core = core_pkg
contract_runtime_pkg = sys.modules.setdefault(
    "odoo.addons.smart_core.core.contract_runtime",
    types.ModuleType("odoo.addons.smart_core.core.contract_runtime"),
)
contract_runtime_pkg.__path__ = [str(CORE_DIR / "contract_runtime")]
core_pkg.contract_runtime = contract_runtime_pkg
odoo_pkg = sys.modules["odoo"]
odoo_pkg._ = lambda value: value
_install_lxml_fixture_shim()
utils_pkg = sys.modules.setdefault("odoo.addons.smart_core.utils", types.ModuleType("odoo.addons.smart_core.utils"))
utils_pkg.__path__ = [str(CORE_DIR.parent / "utils")]
_load_module(
    "odoo.addons.smart_core.utils.native_modifier",
    CORE_DIR.parent / "utils" / "native_modifier.py",
)
tree_form_parser = _load_module(
    "smart_core_tree_form_fixture_parser",
    CORE_DIR.parent / "app_config_engine" / "services" / "view_Parser" / "parsers Tree Form.py",
)

assembler = _load_module(
    "odoo.addons.smart_core.core.unified_page_contract_v2_assembler",
    CORE_DIR / "unified_page_contract_v2_assembler.py",
)
action_guidance = _load_module("odoo.addons.smart_core.core.action_guidance", CORE_DIR / "action_guidance.py")
form_structure_roles = sys.modules[
    "odoo.addons.smart_core.core.unified_page_contract_v2_form_structure"
]
status_projection = _load_module(
    "odoo.addons.smart_core.core.unified_page_contract_v2_status",
    CORE_DIR / "unified_page_contract_v2_status.py",
)
client = _load_module(
    "odoo.addons.smart_core.core.unified_page_contract_v2_client",
    CORE_DIR / "unified_page_contract_v2_client.py",
)


class _FixtureRelationModel:
    def sudo(self):
        return self

    def fields_get(self):
        return {"display_name": {"name": "display_name", "type": "char", "string": "Name"}}


class _NativeTreeFormFixtureParser(tree_form_parser._TreeFormParserMixin):
    env = {"res.groups": _FixtureRelationModel()}

    def _lossless_parse_xml(self, _xml_content):
        # The production parser prefers the DOM result.  The lossless branch is
        # an independent fallback and is not needed by these fixture-chain tests.
        return {}


def _native_view_fixture_arch(relative_path: str, record_id: str) -> str:
    path = CORE_DIR.parents[2] / relative_path
    root = ET.parse(path).getroot()
    record = root.find(f".//record[@id='{record_id}']")
    if record is None:
        raise AssertionError(f"missing native view fixture record: {record_id}")
    arch = record.find("./field[@name='arch']")
    if arch is None or not list(arch):
        raise AssertionError(f"missing native arch fixture: {record_id}")
    return ET.tostring(list(arch)[0], encoding="unicode")


class TestUnifiedPageContractV2MobileCompact(unittest.TestCase):
    def test_native_row_permission_uses_current_action_and_read_authority(self):
        permission = _load_module(
            "odoo.addons.smart_core.core.native_action_permission", CORE_DIR / "native_action_permission.py",
        )
        row = {
            "actionId": "action.open_form", "actionKey": "open_form", "sourceWidgetId": "page.row",
            "sourceChannel": "contract_tree_row_action", "intent": "open",
            "target": {"model": "x.document", "action_id": 42, "record_entry": {
                "model": "x.document", "action_id": 42, "record_id": "${id}", "entry_intent": "open",
                "model_write_authority": False,
            }},
        }
        template = {
            "actionContract": {"actionRuleList": [row]},
            "statusContract": {"globalStatus": {"pageVisible": True, "pageAuth": "read"}, "buttonStatus": []},
            "nativeActionContract": {
                "identity": {"actionType": "ir.actions.act_window", "actionId": 42, "model": "x.document"},
                "projectionAvailability": {"status": "available"},
            },
        }
        model = mock.Mock()
        for case in ("read", "denied_acl", "other_action", "denied_projection", "disabled", "denied_status"):
            with self.subTest(case=case):
                candidate = deepcopy(template)
                command = candidate["actionContract"]["actionRuleList"][0]
                if case == "other_action":
                    command["target"]["record_entry"]["action_id"] = 43
                elif case == "denied_projection":
                    candidate["nativeActionContract"]["projectionAvailability"]["status"] = "unavailable"
                elif case == "disabled":
                    command["enabled"] = False
                elif case == "denied_status":
                    candidate["statusContract"]["buttonStatus"].append({
                        "btnId": "btn.open_form", "visible": True, "disabled": True, "reasonCode": "EXPLICIT_DENIAL",
                    })
                model.reset_mock()
                model.check_access_rights.return_value = case != "denied_acl"
                permission.apply_native_action_permission_verdicts({"x.document": model}, candidate, model="x.document")
                self.assertIs(command.get("enabled", False), case == "read")
                if case == "denied_status":
                    self.assertEqual(candidate["statusContract"]["buttonStatus"][0]["reasonCode"], "EXPLICIT_DENIAL")
                    self.assertTrue(candidate["statusContract"]["buttonStatus"][0]["disabled"])
                self.assertIs(command["target"]["record_entry"]["model_write_authority"], False)
                if case in {"read", "denied_acl"}:
                    model.check_access_rights.assert_called_once_with("read", raise_exception=False)
                else:
                    model.check_access_rights.assert_not_called()


    def test_tree_row_buttons_keep_the_native_default_open_form_action(self):
        parser = _NativeTreeFormFixtureParser()
        fields = {
            "name": {"name": "name", "type": "char", "string": "Name"},
            "amount": {"name": "amount", "type": "float", "string": "Amount"},
        }
        parsed = parser._parse_tree_view(
            '<tree open_form_view="1">'
            '<field name="name"/><field name="amount"/>'
            '<button name="mark_checked" type="object" string="Check"/>'
            '</tree>',
            fields,
        )
        actions = parsed["row_actions"]
        self.assertEqual([row["name"] for row in actions], ["mark_checked", "open_form"])
        self.assertEqual(actions[-1]["intent"], "open")
        self.assertEqual(actions[-1]["payload"], {"ref": None, "view_mode": "form"})

        disabled = parser._parse_tree_view(
            '<tree open_form_view="0">'
            '<field name="name"/>'
            '<button name="mark_checked" type="object" string="Check"/>'
            '</tree>',
            fields,
        )
        self.assertEqual([row["name"] for row in disabled["row_actions"]], ["mark_checked"])

    def test_native_collection_row_open_publishes_complete_record_entry(self):
        source = {
            "model": "x.document",
            "view_type": "tree",
            "title": "Documents",
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "permissions": {"read": True, "write": True},
            "context": {"active_menu_id": 42},
            "action_identity": {
                "action_id": 91,
                "model": "x.document",
                "action_xmlid": "x.action_documents",
            },
            "action_view_set": {
                "complete": True,
                "defaultViewType": "tree",
                "orderedViews": [
                    {
                        "viewType": "tree",
                        "viewId": 101,
                        "viewXmlId": "x.view_document_tree",
                        "rendererStatus": "ready",
                        "projectionStatus": "ready",
                    },
                    {
                        "viewType": "form",
                        "viewId": 102,
                        "viewXmlId": "x.view_document_form",
                        "rendererStatus": "ready",
                        "projectionStatus": "ready",
                    },
                ],
            },
            "action_entry_refs": [{
                "kind": "menu",
                "menuId": 42,
                "menuXmlId": "x.menu_documents",
            }],
            "views": {
                "tree": {
                    "row_actions": [{
                        "key": "open_form",
                        "intent": "open",
                        "payload": {"view_mode": "form"},
                    }],
                    "columns": ["name"],
                },
                "form": {
                    "capabilities": {
                        "modelRights": {
                            "read": True,
                            "write": True,
                            "create": True,
                            "unlink": False,
                        },
                    },
                },
            },
        }
        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.row.record-entry",
        )
        row_actions = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row"
        ]
        self.assertEqual(len(row_actions), 1)
        target = row_actions[0]["target"]
        self.assertEqual(target["model"], "x.document")
        self.assertEqual(target["action_id"], 91)
        self.assertEqual(target["menu_id"], 42)
        self.assertEqual(target["record_entry"], {
            "model": "x.document",
            "record_id": "${id}",
            "entry_intent": "open",
            "model_write_authority": True,
            "action_id": 91,
            "menu_id": 42,
        })
        readonly_source = deepcopy(source)
        # The current collection authority denies write even though the
        # supplied form model capabilities still declare it.
        readonly_source["permissions"]["write"] = False
        readonly_contract = assembler.assemble_unified_page_contract_v2(
            readonly_source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.row.record-entry-readonly",
        )
        readonly_target = next(
            row["target"]
            for row in readonly_contract["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row"
        )
        global_status = readonly_contract["statusContract"]["globalStatus"]
        self.assertIs(global_status["modelRights"]["write"], True)
        self.assertIs(global_status["effectiveRecordCapabilities"]["write"], False)
        self.assertIs(readonly_target["record_entry"]["model_write_authority"], False)

        for wire in (contract, readonly_contract):
            action = wire["actionContract"]
            native_entry = next(row for row in action["actionRuleList"] if row["sourceWidgetId"] == "page.row")
            checks = [{"actionId": f"action.check_{index}", "sourceWidgetId": "page.row", "intent": "execute_button"}
                      for index in range(5)]
            action["actionRuleList"] = [*checks, native_entry]
            action["dependencyGraph"] = {"page.row": [row["actionId"] for row in action["actionRuleList"]]}
            for reason in ("available", "disabled", "hidden", "denied_by_status", "closed", "already_delivered"):
                with self.subTest(reason=reason, write=native_entry["target"]["record_entry"]["model_write_authority"]):
                    candidate = deepcopy(wire)
                    candidate_action = candidate["actionContract"]
                    entry = candidate_action["actionRuleList"][-1]
                    if reason == "disabled":
                        entry["enabled"] = False
                    elif reason == "hidden":
                        entry["visible"] = False
                    elif reason == "denied_by_status":
                        candidate["statusContract"]["buttonStatus"].append({
                            "btnId": "btn.open_form", "visible": True, "disabled": True,
                        })
                    elif reason == "closed":
                        candidate_action["actionRuleList"].pop()
                    elif reason == "already_delivered":
                        candidate_action["actionRuleList"].insert(1, candidate_action["actionRuleList"].pop())
                    result = client.trim_unified_page_contract_v2(candidate, client_type="harmony_h5")
                    expected = [*checks[:3], native_entry] if reason == "available" else checks[:4]
                    if reason == "already_delivered":
                        expected = [checks[0], native_entry, *checks[1:3]]
                    delivered = result["actionContract"]
                    self.assertEqual(delivered["actionRuleList"], expected)
                    expected_ids = {row["actionId"] for row in expected}
                    original_graph = candidate_action["dependencyGraph"]["page.row"]
                    self.assertEqual(delivered["dependencyGraph"]["page.row"],
                                     [action_id for action_id in original_graph if action_id in expected_ids])
                    self.assertEqual(result["meta"]["deliveryTrim"]["delivered"]["actions"], 4)
                    full = client.trim_unified_page_contract_v2(candidate, client_type="web_pc")
                    self.assertEqual(full["actionContract"]["actionRuleList"], candidate_action["actionRuleList"])

    def test_native_collection_row_open_uses_page_action_when_action_contract_is_absent(self):
        source = {
            "model": "project.project",
            "view_type": "tree",
            "action_id": 676,
            "menu_id": 473,
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "permissions": {"read": True, "write": True},
            "context": {"active_menu_id": 473},
            "views": {
                "tree": {
                    "row_actions": [{
                        "key": "open_form",
                        "intent": "open",
                        "payload": {"view_mode": "form"},
                    }],
                    "columns": ["name"],
                },
                "form": {
                    "capabilities": {
                        "modelRights": {
                            "read": True,
                            "write": True,
                            "create": True,
                            "unlink": False,
                        },
                    },
                },
            },
        }

        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.row.record-entry-page-action",
        )
        row_action = next(
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row"
        )
        self.assertEqual(
            row_action["target"]["record_entry"],
            {
                "model": "project.project",
                "record_id": "${id}",
                "entry_intent": "open",
                "model_write_authority": True,
                "action_id": 676,
                "menu_id": 473,
            },
        )

    def test_native_relation_domain_wire_and_rejection(self):
        from odoo.addons.smart_core.core.native_relation_domain import compile_relation_domain
        fixture = json.loads((REPO_ROOT / "frontend/apps/web/scripts/fixtures/native_relation_domain.json").read_text())
        self.assertEqual(compile_relation_domain(fixture["raw"]), fixture["expression"])
        self.assertEqual(compile_relation_domain(fixture["parentRaw"]), fixture["parentExpression"])
        widget = assembler._field_widget({"name": "account_id", "type": "many2one", "relation": "x.account", "domain": fixture["raw"]}, layout_type="form")
        self.assertEqual(widget["fieldDescriptor"]["domain_expression"], fixture["expression"])
        for raw in ["evil()", "record.env", "__import__('os')", "x[0]", "[('id', '=', 1e999)]"]:
            self.assertEqual(compile_relation_domain(raw)["kind"], "unsupported")
        self.assertEqual(compile_relation_domain("[('id', '=', -1)]")["tree"]["kind"], "sequence")
        self.assertEqual(compile_relation_domain("[('id', '=', parent.project_id)]")["dependencies"], ["parent.project_id"])

    def test_native_subview_relation_domains_compile_for_their_own_occurrence(self):
        from odoo.addons.smart_core.core.native_relation_domain import compile_relation_domain

        fixture = json.loads((REPO_ROOT / "frontend/apps/web/scripts/fixtures/native_relation_domain.json").read_text())
        subview = {
            "fields": {
                "project_id": {
                    "name": "project_id",
                    "type": "many2one",
                    "relation": "project.project",
                    "domain": fixture["raw"],
                },
                "company_id": {
                    "name": "company_id",
                    "type": "many2one",
                    "relation": "res.company",
                    "domain": "[('active', '=', True)]",
                },
            },
            "tree": {
                "columns_schema": [
                    {"name": "project_id", "type": "many2one", "label": "Project"},
                ],
                "column_occurrences": [
                    {"name": "project_id", "field_type": "many2one"},
                ],
            },
        }
        container_status = []
        widget_status = []
        nodes = assembler._normalize_native_layout_nodes(
            [{
                "type": "field",
                "name": "child_ids",
                "fieldInfo": {
                    "name": "child_ids",
                    "type": "one2many",
                    "relation": "project.task",
                },
                "children": [],
            }],
            {
                "child_ids": {
                    "name": "child_ids",
                    "type": "one2many",
                    "relation": "project.task",
                    "string": "Subtasks",
                },
            },
            layout_type="form",
            form_subviews={"child_ids": subview},
            container_status=container_status,
            widget_status=widget_status,
        )

        projected = nodes[0]["fieldInfo"]["subview"]
        self.assertEqual(
            projected["fields"]["project_id"]["domain_expression"],
            compile_relation_domain(fixture["raw"]),
        )
        self.assertEqual(
            projected["fields"]["company_id"]["domain_expression"],
            compile_relation_domain("[('active', '=', True)]"),
        )
        self.assertNotIn("domain_expression", subview["fields"]["project_id"])

    def test_monetary_descriptor_preserves_native_currency_precision(self):
        monetary_field = types.SimpleNamespace(type="monetary", get_currency_field=lambda model: "currency_id")
        widget_source = {"name": "amount", "type": "monetary", "currency_field": "currency_id"}
        for precision, expected in ((0, [16, 0]), (3, [16, 3]), (None, None)):
            with self.subTest(precision=precision):
                record = mock.MagicMock()
                record.exists.return_value = record
                record.__getitem__.return_value = types.SimpleNamespace(decimal_places=precision)
                model = mock.Mock(_fields={"amount": monetary_field})
                model.browse.return_value = record
                widget = assembler._field_widget(widget_source, layout_type="form")
                snapshot = {
                    "pageInfo": {"model": "payment.request"},
                    "dataContract": {"mainData": {"id": 42}},
                    "layoutContract": {"containerTree": [{"widgetList": [widget]}]},
                }
                wire = assembler._upgrade_contract_v2_field_descriptors(snapshot, env={"payment.request": model})
                descriptor = wire["layoutContract"]["containerTree"][0]["widgetList"][0]["fieldDescriptor"]
                self.assertEqual(descriptor["currencyField"], "currency_id")
                self.assertEqual(descriptor.get("digits"), expected)

    def test_compiled_relation_domain_survives_final_wire_projection(self):
        from odoo.addons.smart_core.core.native_relation_domain import compile_relation_domain
        for raw in ["[('id', 'not child_of', id)]", "[('company_id', '=', company_id)]", "evil()"]:
            with self.subTest(raw=raw):
                widget = assembler._field_widget({
                    "name": "parent_id", "type": "many2one", "relation": "hr.department", "domain": raw,
                }, layout_type="form")
                snapshot = {"layoutContract": {"containerTree": [{"widgetList": [widget]}]},
                            "pageInfo": {"model": "hr.department"}}
                wire = assembler._upgrade_contract_v2_field_descriptors(snapshot)
                descriptor = wire["layoutContract"]["containerTree"][0]["widgetList"][0]["fieldDescriptor"]
                self.assertEqual(descriptor["domain"], raw)
                self.assertEqual(descriptor["domainExpression"], compile_relation_domain(raw))
                self.assertNotIn("domain_expression", descriptor)
                if raw == "[('id', 'not child_of', id)]":
                    fixture = json.loads((REPO_ROOT / "frontend/apps/web/scripts/fixtures/native_relation_domain.json").read_text())
                    self.assertEqual(descriptor, fixture["finalWireDescriptor"])
                # The final wire, not the pre-normalization widget, is what the
                # client consumes. Unsupported expressions must survive too.
                if raw == "evil()":
                    self.assertEqual(descriptor["domainExpression"]["kind"], "unsupported")

    def test_source_context_preserves_selected_form_identity(self):
        ui = {"views": {"form": {"meta": {"projection_identity": {"source_view_id": 731}}}}}
        self.assertEqual(assembler._ui_source_context({"view_id": 42}, ui)["formViewId"], 731)
        self.assertNotIn("formViewId", assembler._ui_source_context({"view_id": 42}, {}))
        self.assertEqual(assembler._ui_source_context({"view_ids_by_type": {"form": 732, "list": 42}}, {})["formViewId"], 732)
        self.assertEqual(assembler._ui_source_context({"view_ids_by_type": {"form": 732}}, ui)["formViewId"], 732)

    def test_context_operand_is_bound_for_final_layout_status_without_ast_folding(self):
        modifier = {"kind": "value_truthy", "semantics": "python",
                    "value_expr": {"kind": "context_get", "key": "lock", "default": True}}
        node = {"type": "field", "name": "amount", "widgetId": "field.amount.occ.context",
                "modifiers": {"readonly": modifier}}
        for context, expected in (({}, True), ({"lock": False}, False), ({"lock": None}, False)):
            contract = {"layoutContract": {"containerTree": [deepcopy(node)]},
                        "statusContract": {"widgetStatus": [{"widgetId": node["widgetId"], "auth": "edit"}]},
                        "dataContract": {"mainData": {"amount": 1, "$native.context": {"lock": not expected}},
                                         "dataMeta": {"sourceContext": {"context": context}}}}
            assembler.hydrate_final_layout_modifier_status(contract)
            status = contract['statusContract']['widgetStatus'][0]
            self.assertEqual(status['readonly'], expected)
            self.assertFalse(status['disabled'])
            self.assertEqual(contract['layoutContract']['containerTree'][0], node)
        del contract['dataContract']['dataMeta']['sourceContext']
        assembler.hydrate_final_layout_modifier_status(contract)
        self.assertTrue(contract['statusContract']['widgetStatus'][0]['disabled'])
        self.assertEqual(contract['statusContract']['widgetStatus'][0]['reasonCode'], 'NATIVE_MODIFIER_UNRESOLVED')
        compiled = {"kind": "value_compare", "semantics": "python", "operator": "==",
                    "left": {"kind": "context_get", "key": "lock", "default": None},
                    "right": {"kind": "literal", "value": ""}}
        original = {"attributes": {"invisible": "context.get('lock') == ''"}, "modifiers": {"invisible": compiled}}
        candidate = deepcopy(original)
        self.assertIsNone(assembler._apply_contextual_invisible_modifier(candidate, {"lock": False}))
        self.assertEqual(candidate, original, 'legacy raw folding cannot erase the compiled context AST')

    def test_kanban_object_fields_and_published_columns_preserve_selection(self):
        source = {
            "fields": {
                "title": {"name": "title", "type": "char", "string": "名称"},
                "strategy": {"name": "strategy", "type": "selection", "selection": [["direct", "公司直营"], ["joint", "联营项目"]]},
            },
            "views": {"kanban": {"fields": [{"name": "title", "type": "char"}]}},
            "list_profile": {"columns": ["title", "strategy"]},
        }
        for with_meta in (False, True):
            candidate = deepcopy(source)
            if with_meta:
                candidate["meta_fields"] = [candidate["fields"]["title"]]
            rows = assembler._field_rows(candidate, candidate, view_type="kanban")
            self.assertEqual([row["name"] for row in rows], ["title", "strategy"])
            self.assertEqual(rows[1]["selection"], source["fields"]["strategy"]["selection"])
            self.assertEqual(candidate["views"]["kanban"]["fields"], source["views"]["kanban"]["fields"])
            candidate.update(model="test.document", view_type="kanban")
            full = assembler.assemble_unified_page_contract_v2(candidate, source_type="ui.contract", client_type="web_pc", request_id="kanban.selection")
            widgets = {w["fieldCode"]: w for c in full["layoutContract"]["containerTree"] for w in c["widgetList"]}
            self.assertEqual(set(widgets), {"title", "strategy"})
            self.assertEqual(widgets["strategy"]["componentConfig"]["selection"], source["fields"]["strategy"]["selection"])

    def test_kanban_profile_field_without_authorized_descriptor_is_rejected(self):
        source = {"fields": {"title": {"name": "title", "type": "char"}},
                  "views": {"kanban": {"fields": ["title"]}},
                  "list_profile": {"columns": ["title", "private_field"]}}
        for with_meta in (False, True):
            for descriptor in (None, "invalid", []):
                candidate = deepcopy(source)
                if with_meta:
                    candidate["meta_fields"] = [candidate["fields"]["title"]]
                candidate["fields"]["private_field"] = descriptor
                with self.subTest(meta=with_meta, descriptor=descriptor):
                    with self.assertRaisesRegex(ValueError, "missing authorized descriptor: private_field"):
                        assembler._field_rows(candidate, candidate, view_type="kanban")


    def test_full_profile_trim_isolates_the_input_contract(self):
        contract = {
            "pageInfo": {"clientType": "web_pc", "deliveryProfile": "full"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "root",
                    "children": [{
                        "containerId": "child",
                        "widgetList": [{"widgetId": "field.name", "value": "original"}],
                    }],
                }],
                "componentRegistry": {"field.name": {"componentKey": "display.text"}},
            },
            "statusContract": {"widgetStatus": [{"widgetId": "field.name", "visible": True}]},
            "actionContract": {"actionRuleList": []},
        }
        before = deepcopy(contract)
        trimmed = client.trim_unified_page_contract_v2(
            contract,
            client_type="web_pc",
            delivery_profile="full",
        )
        self.assertEqual(contract, before)
        trimmed["layoutContract"]["containerTree"][0]["children"][0]["widgetList"][0]["value"] = "changed"
        self.assertEqual(contract, before)
        self.assertEqual(
            trimmed["layoutContract"]["containerTree"][0]["children"][0]["widgetList"][0]["widgetId"],
            "field.name",
        )

    def test_compact_trim_does_not_mutate_the_input_contract(self):
        contract = {
            "pageInfo": {"clientType": "harmony_h5", "deliveryProfile": "mobile_compact"},
            "layoutContract": {
                "containerTree": [
                    {"containerId": f"c{index}", "widgetList": [{"widgetId": f"field.f{index}"}]}
                    for index in range(4)
                ],
            },
            "statusContract": {"widgetStatus": []},
            "actionContract": {"actionRuleList": []},
        }
        before = deepcopy(contract)
        trimmed = client.trim_unified_page_contract_v2(
            contract,
            client_type="harmony_h5",
            delivery_profile="mobile_compact",
        )
        self.assertEqual(contract, before)
        self.assertLessEqual(len(trimmed["layoutContract"]["containerTree"]), 4)

    def test_request_owned_full_delivery_retains_layout_facts_and_detaches_mutated_sections(self):
        field = {"widgetId": "field.current", "componentConfig": {"label": "Current"}}
        root = {
            "containerId": "root",
            "children": [None, {"widgetList": [field, None]}],
            "tabs": [{"widgetList": [{"widgetId": "field.legacy"}]}],
        }
        contract = {
            "pageInfo": {"viewType": "form"},
            "layoutContract": {"containerTree": [root]},
            "statusContract": {"widgetStatus": [
                {"widgetId": key, "visible": True}
                for key in ("field.current", "field.legacy", "field.missing")
            ]},
            "searchContract": {"saved_filters": [{"id": 8}]},
        }
        before = deepcopy(contract)
        ordinary = client.trim_unified_page_contract_v2(contract, client_type="web_pc")
        owned = client.trim_unified_page_contract_v2(
            contract, client_type="web_pc", reuse_request_layout=True,
        )
        self.assertEqual(owned, ordinary)
        self.assertEqual(owned["meta"]["deliveryTrim"]["delivered"]["widgets"], 1)
        self.assertEqual(len(owned["statusContract"]["widgetStatus"]), 2)
        owned_root = owned["layoutContract"]["containerTree"][0]
        self.assertIs(owned_root["children"][0]["widgetList"][0], field)
        owned_root["children"].clear()
        owned["searchContract"]["saved_filters"].clear()
        owned["statusContract"]["widgetStatus"].clear()
        self.assertEqual(contract, before)

    def test_compact_trims_native_relation_field_and_widget_together(self):
        field = {
            "containerId": "native-partner", "type": "field", "widgetId": "field.partner_id",
            "fieldInfo": {
                "relationContext": {
                    "model": "project.project", "field": "partner_id", "record_id": 7,
                    "view_id": 19, "locator": "/form[1]/field[1]",
                },
            },
        }
        widget = {"widgetId": "field.partner_id", "ownerContainerId": "native-partner"}
        independent = {"widgetId": "display.summary", "ownerContainerId": "root"}
        contract = {
            "layoutContract": {"containerTree": [{
                "containerId": "root",
                "children": [
                    *[{"containerId": f"group-{index}", "type": "group"} for index in range(5)],
                    field,
                ],
                "widgetList": [independent, widget],
            }]},
            "statusContract": {"widgetStatus": [{"widgetId": widget["widgetId"], "visible": True}]},
        }
        for container_limit, widget_limit, expected in ((6, 2, False), (7, 1, False), (7, 2, True)):
            with self.subTest(containers=container_limit, widgets=widget_limit):
                trimmed = client.trim_unified_page_contract_v2(
                    contract, client_type="harmony_h5", delivery_profile="mobile_compact",
                    max_containers=container_limit, max_widgets=widget_limit,
                )
                root, = trimmed["layoutContract"]["containerTree"]
                self.assertIn(independent, root["widgetList"])
                self.assertEqual(widget in root["widgetList"], expected)
                self.assertEqual(field["containerId"] in [child["containerId"] for child in root["children"]], expected)
                self.assertEqual(len(trimmed["statusContract"]["widgetStatus"]), int(expected))
                if expected:
                    self.assertEqual(root["children"][-1]["fieldInfo"], field["fieldInfo"])
        ordinary = client.trim_unified_page_contract_v2(
            contract, client_type="web_pc", delivery_profile="full", max_containers=1, max_widgets=1,
        )
        root, = ordinary["layoutContract"]["containerTree"]
        self.assertIn(widget, root["widgetList"])
        self.assertEqual(root["children"][-1]["fieldInfo"], field["fieldInfo"])

    def test_compact_trims_a_root_native_relation_when_its_own_widget_is_omitted(self):
        relation = {
            "containerId": "field.partner_id", "type": "field", "widgetId": "field.partner_id",
            "fieldInfo": {"relationContext": {"field": "partner_id"}},
            "widgetList": [{"widgetId": "field.partner_id", "ownerContainerId": "field.partner_id"}],
        }
        contract = {
            "layoutContract": {"containerTree": [
                {"containerId": "intro", "widgetList": [{"widgetId": "intro", "ownerContainerId": "intro"}]},
                relation,
                {"containerId": "footer", "widgetList": []},
            ]},
            "statusContract": {"widgetStatus": [{"widgetId": "field.partner_id", "visible": True}]},
        }
        trimmed = client.trim_unified_page_contract_v2(
            contract, client_type="harmony_h5", delivery_profile="mobile_compact",
            max_containers=2, max_widgets=1,
        )
        self.assertEqual([row["containerId"] for row in trimmed["layoutContract"]["containerTree"]],
                         ["intro", "footer"])
        self.assertEqual(trimmed["statusContract"]["widgetStatus"], [])

    def test_complex_view_types_remain_explicit_in_v2_contract(self):
        for view_type in ("pivot", "graph", "calendar", "gantt", "hierarchy", "activity", "dashboard"):
            with self.subTest(view_type=view_type):
                source = {"model": "x.report", "view_type": view_type, "fields": {}}
                if view_type == "calendar":
                    source["fields"] = {
                        "name": {"name": "name", "type": "char"},
                        "date_start": {"name": "date_start", "type": "datetime"},
                        "date_stop": {"name": "date_stop", "type": "datetime"},
                    }
                    source["views"] = {"calendar": {
                        "date_slots": {"start": "date_start", "stop": "date_stop"},
                        "color_slots": {"color": ""},
                        "fields": [
                            {"name": "name"},
                            {"name": "date_start"},
                            {"name": "date_stop"},
                        ],
                        "native_attrs": {"default_scale": "month"},
                    }}
                elif view_type == "hierarchy":
                    source["fields"] = {
                        "name": {"name": "name", "type": "char"},
                        "parent_id": {"name": "parent_id", "type": "many2one"},
                    }
                    source["views"] = {"hierarchy": {
                        "parent_field": "parent_id",
                        "child_field": "child_ids",
                        "label_field": "name",
                        "order": "name asc",
                        "fields": [
                            {
                                "name": "name",
                                "label": "Name",
                                "field_type": "char",
                                "fieldDescriptor": {"type": "char", "label": "Name"},
                            },
                            {
                                "name": "parent_id",
                                "label": "Parent",
                                "field_type": "many2one",
                                "fieldDescriptor": {"type": "many2one", "label": "Parent"},
                            },
                        ],
                        "node_occurrences": [],
                        "template_names": ["hierarchy-box"],
                        "actions": [],
                        "native_attrs": {},
                    }}
                elif view_type == "activity":
                    root = {"tag": "activity", "native_locator": "activity", "occurrence_index": 1,
                            "source_position": 0, "attributes": {"string": "Activities"}, "text": "", "tail": ""}
                    templates = {"tag": "templates", "native_locator": "activity/templates", "occurrence_index": 1,
                                 "source_position": 1, "attributes": {}, "text": "", "tail": ""}
                    field = {"tag": "field", "name": "x_subject", "label": "Subject",
                             "native_locator": "activity/templates/field[name=x_subject]", "occurrence_index": 1,
                             "source_position": 2, "attributes": {"name": "x_subject", "t-name": "activity-box"}, "text": "", "tail": ""}
                    source["views"] = {"activity": {"activity": {
                        "field_occurrences": [field], "node_occurrences": [root, templates, field],
                        "native_attrs": root["attributes"], "actions": [],
                        "template": {"native_locator": "activity/templates", "occurrence_index": 1,
                                     "names": ["activity-box"], "nodes": [{**field, "children": []}]},
                    }}}
                contract = assembler.assemble_unified_page_contract_v2(
                    source,
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.complex.{view_type}",
                )
                self.assertEqual(contract["pageInfo"]["viewType"], view_type)
                self.assertEqual(contract["pageInfo"]["layoutType"], view_type)
                self.assertEqual(contract["layoutContract"]["layoutType"], view_type)

    def test_joined_view_type_cannot_publish_a_token_the_schema_does_not_enumerate(self):
        """A declared view list must resolve to the one active view type.

        `page_assembler` publishes `head.view_type` as the requested list
        (`"tree,form"`) because a model carries several views.  A page contract
        declares one page, and `pageInfo.viewType` is enumerated by the schema.
        Emitting the joined string produced a token the schema does not hold and
        left `layoutType` describing a different page kind (`form`) than the
        `viewType` it was paired with.
        """
        schema = json.loads(
            (
                REPO_ROOT
                / "docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json"
            ).read_text(encoding="utf-8")
        )
        page_info = schema["$defs"]["pageInfo"]["properties"]
        for declared, expected_view, expected_layout in (
            ("tree,form", "list", "table"),
            ("form,tree", "form", "form"),
            ("tree", "list", "table"),
            ("form", "form", "form"),
        ):
            with self.subTest(view_type=declared):
                contract = assembler.assemble_unified_page_contract_v2(
                    {"model": "x.document", "view_type": declared, "fields": {}},
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.joined.view.{declared}",
                )
                self.assertEqual(contract["pageInfo"]["viewType"], expected_view)
                self.assertEqual(contract["pageInfo"]["layoutType"], expected_layout)
                self.assertIn(contract["pageInfo"]["viewType"], page_info["viewType"]["enum"])
                self.assertIn(contract["pageInfo"]["layoutType"], page_info["layoutType"]["enum"])
                self.assertEqual(
                    contract["layoutContract"]["layoutType"],
                    contract["pageInfo"]["layoutType"],
                )

    def test_legacy_finalizer_publishes_one_active_view_for_the_consumer(self):
        """The invariant the assembler boundary relies on must stay pinned.

        Chain: `page_assembler` publishes `head.view_type` as the requested view
        list -> `resolve_primary_view_type` takes the first token ->
        `inject_primary_view_projection` rewrites both the head and the top-level
        field to that single token.  If that rewrite is ever dropped, consumers
        (including `_assemble_ui_contract`) start seeing the joined list, so this
        test fails here instead of surfacing as a misclassified page.
        """
        projection = _load_module(
            "smart_core_native_view_contract_projection",
            CORE_DIR / "native_view_contract_projection.py",
        )
        for published, expected in (("tree,form", "tree"), ("kanban,tree,form", "kanban"), ("form,tree", "form")):
            with self.subTest(published=published):
                data = {
                    "head": {"view_type": published},
                    "views": {"form": {"layout": []}, "tree": {"layout": []}, "kanban": {"layout": []}},
                }
                projection.inject_primary_view_projection(data, requested_view_type=None)
                self.assertEqual(data["head"]["view_type"], expected)
                self.assertEqual(data["view_type"], expected)

    def test_assembler_active_view_resolution_agrees_with_the_native_view_finalizer(self):
        """One active-view convention, not two.

        `native_view_contract_projection.resolve_primary_view_type` is the
        platform's existing rule: a requested view list (`"tree,form"`, what
        `page_assembler` publishes in `head.view_type`) resolves to its first
        token.  The legacy `ui.contract` finalizer already applies it, so a page
        does not publish the joined list today.  The assembler's own boundary
        normalization must agree with that rule instead of inventing a second
        one, and must still produce a schema-enumerated page token.
        """
        projection = _load_module(
            "smart_core_native_view_contract_projection",
            CORE_DIR / "native_view_contract_projection.py",
        )
        for declared in ("tree,form", "form,tree", "kanban,tree,form", "tree,form,pivot,graph", "tree", "list", "form", ""):
            with self.subTest(view_type=declared):
                head = {"view_type": declared} if declared else {}
                first_token = declared.split(",")[0].strip()
                self.assertEqual(
                    projection.resolve_primary_view_type(declared or None, head, {}),
                    first_token or "form",
                )
                contract = assembler.assemble_unified_page_contract_v2(
                    {"model": "x.document", "view_type": declared, "fields": {}},
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.active.view.parity.{declared}",
                )
                self.assertEqual(
                    contract["pageInfo"]["viewType"],
                    "list" if first_token in {"tree", "list"} else (first_token or "form"),
                )

    def test_mobile_compact_preserves_create_business_context_outside_compat(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {
                "render_profile": "create",
                "permissions": {
                    "read": True,
                    "write": True,
                    "create": True,
                },
                "context": {
                    "default_manager_id": 43,
                    "default_user_id": 43,
                    "default_phase_key": "initiation",
                    "sc_return_to_overview": 1,
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char"},
                "manager_id": {"name": "manager_id", "type": "many2one"},
                "user_id": {"name": "user_id", "type": "many2one"},
                "phase_key": {"name": "phase_key", "type": "selection"},
            },
            "context_raw": "{'default_manager_id': uid, 'default_phase_key': 'initiation'}",
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="harmony_h5",
            request_id="test.mobile.compact.create",
        )
        trimmed = client.trim_unified_page_contract_v2(
            full,
            client_type="harmony_h5",
            delivery_profile="mobile_compact",
        )

        data_contract = trimmed["dataContract"]
        source_context = data_contract["dataMeta"]["sourceContext"]
        self.assertEqual(source_context["renderProfile"], "create")
        self.assertEqual(source_context["context"]["default_phase_key"], "initiation")
        self.assertEqual(data_contract["mainData"]["manager_id"], 43)
        self.assertEqual(data_contract["mainData"]["user_id"], 43)
        self.assertEqual(data_contract["mainData"]["phase_key"], "initiation")
        self.assertEqual(trimmed["statusContract"]["globalStatus"]["pageAuth"], "edit")

    def test_main_data_many2one_values_receive_authoritative_labels(self):
        class _Record:
            display_name = "项目经理"

            def exists(self):
                return self

        class _Env:
            def __contains__(self, model):
                return model == "res.users"

            def __getitem__(self, model):
                self.asserted_model = model
                return types.SimpleNamespace(browse=lambda record_id: _Record())

        projected = assembler._project_default_relation_values(
            {"manager_id": 43, "user_id": [44, "已有名称"]},
            fields_by_name={
                "manager_id": {"type": "many2one", "relation": "res.users"},
                "user_id": {"type": "many2one", "relation": "res.users"},
            },
            model="project.project",
            fact_env=_Env(),
        )
        self.assertEqual(projected["manager_id"], [43, "项目经理"])
        self.assertEqual(projected["user_id"], [44, "已有名称"])

    def test_ui_contract_v2_edit_form_page_auth_follows_write_permission(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {
                "render_profile": "edit",
                "permissions": {
                    "read": True,
                    "write": True,
                    "create": True,
                    "unlink": False,
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char", "readonly": False},
                "partner_id": {"name": "partner_id", "type": "many2one", "readonly": False},
            },
            "record_id": 771,
            "render_profile": "edit",
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.edit.auth",
        )

        self.assertEqual(full["statusContract"]["globalStatus"]["pageAuth"], "edit")
        self.assertEqual(full["statusContract"]["globalStatus"]["effectiveRenderProfile"], "edit")
        self.assertTrue(full["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]["write"])
        save = next(row for row in full["actionContract"]["actionRuleList"] if row["actionId"] == "form.save")
        self.assertEqual(save["backendIdentity"], "contract_action:form.save")
        self.assertEqual(save["visibleProfiles"], ["edit"])
        self.assertTrue(save["entitlementEvaluated"])
        self.assertNotIn("entitlement_evaluated", save)

    def test_layout_dsl_normalizes_one_child_carrier_and_binds_widget_owner(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "views": {"form": {"layout": [{
                "type": "sheet",
                "tabs": [{
                    "type": "field",
                    "name": "name",
                    "native_locator": "/form[1]/sheet[1]/field[1]",
                    "occurrence_index": 1,
                    "source_position": 3,
                    "relation_entry": {"can_read": True, "can_open": False, "can_create": False},
                    "relation_active_actions": {"create": False, "write": True},
                }],
            }]}},
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            request_id="test.layout.dsl.single.child.carrier",
        )
        root = full["layoutContract"]["containerTree"][0]
        self.assertNotIn("tabs", root)
        field_node = root["children"][0]
        self.assertEqual(field_node["type"], "field")
        self.assertEqual(field_node["nativeLocator"], "/form[1]/sheet[1]/field[1]")
        self.assertEqual(field_node["occurrenceIndex"], 1)
        self.assertEqual(field_node["sourcePosition"], 3)
        self.assertNotIn("native_locator", field_node)
        self.assertNotIn("occurrence_index", field_node)
        self.assertNotIn("source_position", field_node)
        self.assertNotIn("relation_entry", field_node)
        self.assertNotIn("relation_active_actions", field_node)
        self.assertEqual(
            field_node["componentConfig"]["relationEntry"],
            {"can_read": True, "can_open": False, "can_create": False},
        )
        self.assertNotIn("relationActiveActions", field_node["componentConfig"])
        self.assertNotIn("relation_active_actions", field_node["componentConfig"])
        widgets = [
            widget
            for node in full["layoutContract"]["containerTree"]
            for widget in node.get("widgetList", [])
        ]
        # The recursive field projection owns its widget even when the widget
        # is carried by an ancestor container.
        all_widgets = []

        def collect(nodes):
            for node in nodes:
                all_widgets.extend(node.get("widgetList", []))
                collect(node.get("children", []))

        collect(full["layoutContract"]["containerTree"])
        self.assertGreater(len(all_widgets), len(widgets) - 1)
        self.assertEqual(all_widgets[0]["ownerContainerId"], root["children"][0]["containerId"])
        self.assertEqual(
            all_widgets[0]["fieldDescriptor"]["relationActiveActions"],
            {"create": False, "write": True},
        )

    def test_layout_dsl_projects_relation_active_actions_per_occurrence_descriptor(self):
        dynamic_create = {
            "kind": "all",
            "exprs": [
                {
                    "kind": "field_compare",
                    "semantics": "python",
                    "field": "state",
                    "operator": "==",
                    "value": "draft",
                },
                {
                    "kind": "not",
                    "expr": {"kind": "field_truthy", "field": "locked"},
                },
            ],
            "raw": "state == 'draft' and not locked",
        }
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {
                "partner_id": {
                    "name": "partner_id",
                    "type": "many2one",
                    "relation": "res.partner",
                    "string": "Partner",
                },
                "tag_ids": {
                    "name": "tag_ids",
                    "type": "many2many",
                    "relation": "res.partner.category",
                    "string": "Tags",
                },
            },
            "views": {"form": {"layout": [{
                "type": "sheet",
                "children": [
                    {
                        "type": "field",
                        "name": "partner_id",
                        "native_locator": "/form[1]/sheet[1]/field[1]",
                        "occurrence_index": 1,
                        "source_position": 1,
                        "relation_active_actions": {"create": False, "write": True},
                    },
                    {
                        "type": "field",
                        "name": "partner_id",
                        "native_locator": "/form[1]/sheet[1]/field[2]",
                        "occurrence_index": 2,
                        "source_position": 2,
                        "relation_active_actions": {"create": dynamic_create},
                    },
                    {
                        "type": "field",
                        "name": "tag_ids",
                        "native_locator": "/form[1]/sheet[1]/field[3]",
                        "occurrence_index": 3,
                        "source_position": 3,
                        "attributes": {"widget": "many2many_tags"},
                        "relation_active_actions": {"create": True, "write": False},
                    },
                ],
            }]}},
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            request_id="test.layout.dsl.relation.active.actions",
        )

        widgets = []

        def collect(nodes):
            for node in nodes:
                widgets.extend(node.get("widgetList", []))
                collect(node.get("children", []))

        collect(full["layoutContract"]["containerTree"])
        by_locator = {
            widget["nativeLocator"]: widget
            for widget in widgets
            if widget.get("nativeLocator")
        }
        first = by_locator["/form[1]/sheet[1]/field[1]"]
        second = by_locator["/form[1]/sheet[1]/field[2]"]
        tags = by_locator["/form[1]/sheet[1]/field[3]"]
        self.assertEqual(
            first["fieldDescriptor"]["relationActiveActions"],
            {"create": False, "write": True},
        )
        self.assertEqual(
            second["fieldDescriptor"]["relationActiveActions"],
            {"create": dynamic_create},
        )
        self.assertNotIn("write", second["fieldDescriptor"]["relationActiveActions"])
        self.assertEqual(
            tags["fieldDescriptor"]["relationActiveActions"],
            {"create": True, "write": False},
        )
        for widget in (first, second, tags):
            self.assertNotIn("relationActiveActions", widget["componentConfig"])
            self.assertNotIn("relation_active_actions", widget["componentConfig"])

    def test_layout_dsl_root_field_owns_its_strict_widget_descriptor(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {
                "analytic_account_id": {
                    "name": "analytic_account_id",
                    "type": "many2one",
                    "relation": "account.analytic.account",
                    "string": "Analytic Account",
                },
            },
            "views": {"form": {"layout": [{
                "type": "field",
                "name": "analytic_account_id",
                "native_locator": "/form[1]/field[1]",
                "occurrence_index": 1,
                "source_position": 9,
            }]}},
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            request_id="test.layout.dsl.root.field.owner",
        )

        field_node = full["layoutContract"]["containerTree"][0]
        self.assertEqual(field_node["type"], "field")
        self.assertEqual(len(field_node["widgetList"]), 1)
        widget = field_node["widgetList"][0]
        self.assertEqual(widget["widgetId"], field_node["widgetId"])
        self.assertEqual(widget["ownerContainerId"], field_node["containerId"])
        self.assertEqual(widget["fieldDescriptor"]["fieldCode"], "analytic_account_id")
        self.assertEqual(widget["fieldDescriptor"]["fieldType"], "many2one")
        self.assertNotIn("componentKey", widget["fieldDescriptor"])

    def test_layout_dsl_rejects_parallel_child_carriers(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char"},
                "subject": {"name": "subject", "type": "char"},
            },
            "views": {"form": {"layout": [{
                "type": "sheet",
                "children": [{"type": "field", "name": "name"}],
                "tabs": [{"type": "field", "name": "subject"}],
            }]}},
        }
        with self.assertRaisesRegex(ValueError, "parallel child carriers"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="ui.contract",
                request_id="test.layout.dsl.parallel.child.carriers",
            )

    def test_form_structure_projects_only_fields_owned_by_final_layout(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char"},
                "computed_summary": {"name": "computed_summary", "type": "char"},
            },
            "views": {"form": {"layout": [{
                "type": "sheet",
                "children": [{"type": "field", "name": "name"}],
            }]}},
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "structureVersion": "1.0",
                "model": "x.document",
                "viewType": "form",
                "mode": "readonly",
                "structureSource": "native_view", "structureAuthority": "native_form_slots",
                "objectProfile": {"titleField": "name", "stateField": "", "factAuthority": "orm"},
                "navigation": {"title": "Document"},
                "slots": [{
                    "slot": "body", "title": "Body", "role": "context",
                    "fieldRefs": ["name", "computed_summary"], "groups": [],
                }],
                "fieldRoles": {
                    "name": {"role": "context", "slot": "body", "group": "body"},
                    "computed_summary": {"role": "context", "slot": "body", "group": "body"},
                },
                "sourceAuthority": {
                    "kind": "form_structure_contract",
                    "authorities": ["ir.ui.view"],
                    "projectionOnly": True,
                    "noBusinessFactAuthority": True,
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", request_id="test.form.structure.layout.ownership",
        )

        structure = full["formStructureContract"]
        self.assertEqual(structure["slots"][0]["fieldRefs"], ["name"])
        self.assertEqual(set(structure["fieldRoles"]), {"name"})

    def test_native_authority_projects_explicit_occurrence_label(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "模型名称"},
            },
            "views": {"form": {"layout": [{
                "type": "sheet",
                "children": [{"type": "field", "name": "name", "label": "单据名称"}],
            }]}},
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "structureVersion": "1.0",
                "model": "x.document",
                "viewType": "form",
                "mode": "native_structured_form",
                "structureSource": "native_view", "structureAuthority": "native_form_slots",
                "objectProfile": {"titleField": "name", "stateField": "", "factAuthority": "orm"},
                "navigation": {"title": "Document"},
                "slots": [{
                    "slot": "body",
                    "title": "Body",
                    "role": "context",
                    "fieldRefs": ["name"],
                    "groups": [{
                        "name": "identity",
                        "title": "Identity",
                        "role": "context",
                        "fieldRefs": ["name"],
                        "fieldLabels": {"name": "旧结构标签"},
                    }],
                }],
                "fieldLabels": {"name": "旧结构标签"},
                "fieldRoles": {
                    "name": {"role": "context", "slot": "body", "group": "identity"},
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            request_id="test.form.structure.native.label.authority",
        )

        structure = full["formStructureContract"]
        self.assertEqual(structure["fieldLabels"]["name"], "单据名称")
        self.assertEqual(
            structure["slots"][0]["groups"][0]["fieldLabels"]["name"],
            "单据名称",
        )
        sheet = full["layoutContract"]["containerTree"][0]
        self.assertEqual(sheet["widgetList"][0]["label"], "单据名称")

    def test_configured_structure_keeps_explicit_field_label(self):
        structure = {
            "structureSource": "business_orchestration", "structureAuthority": "task_sections",
            "slots": [{
                "slot": "body",
                "fieldRefs": ["name"],
                "groups": [{
                    "name": "identity",
                    "fieldRefs": ["name"],
                    "fieldLabels": {"name": "配置名称"},
                }],
            }],
            "fieldLabels": {"name": "配置名称"},
            "fieldRoles": {
                "name": {"role": "context", "slot": "body", "group": "identity"},
            },
        }

        projected = assembler._project_form_structure_to_layout(
            structure,
            [{"type": "field", "name": "name", "label": "原生名称", "children": []}],
            {"name"},
        )

        self.assertEqual(projected["fieldLabels"]["name"], "配置名称")
        self.assertEqual(
            projected["slots"][0]["groups"][0]["fieldLabels"]["name"],
            "配置名称",
        )
        self.assertEqual(
            projected["fieldLabels"]["name"],
            "配置名称",
        )

    def test_form_structure_rejects_unknown_field_reference(self):
        structure = {
            "slots": [{"slot": "body", "fieldRefs": ["missing"], "groups": []}],
            "fieldRoles": {"missing": {"role": "context", "slot": "body", "group": "body"}},
        }
        with self.assertRaisesRegex(ValueError, "references unknown field: missing"):
            assembler._project_form_structure_to_layout(
                structure,
                [{"type": "field", "name": "name", "children": []}],
                {"name"},
            )

    def test_layout_dsl_rejects_non_object_child_without_filtering_it(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {"name": {"name": "name", "type": "char"}},
            "views": {"form": {"layout": [{
                "type": "sheet",
                "children": [{"type": "field", "name": "name"}, "invalid-child"],
            }]}},
        }
        with self.assertRaisesRegex(ValueError, "children must contain objects"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="ui.contract",
                request_id="test.layout.dsl.non.object.child",
            )

    def test_layout_dsl_rejects_duplicate_widget_identity_with_same_owner(self):
        widget = {
            "widgetId": "field.name",
            "fieldCode": "name",
            "ownerContainerId": "sheet.root",
        }
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "containerId": "sheet.root",
                    "containerType": "section",
                    "children": [],
                    "widgetList": [deepcopy(widget), deepcopy(widget)],
                }],
            },
        }
        with self.assertRaisesRegex(ValueError, "duplicate layout widgetId: field.name"):
            assembler._finalize_layout_dsl(contract)

    def test_contract_derived_row_navigation_does_not_claim_native_authority(self):
        contract = {
            "pageInfo": {"viewType": "tree"},
            "actionContract": {
                "actionRuleList": [],
                "dependencyGraph": {},
            },
            "statusContract": {"buttonStatus": []},
        }
        ui = {
            "permissions": {"effective": {"rights": {"write": True}}},
            "views": {
                "tree": {
                    "row_actions": [{
                        "key": "open_form",
                        "name": "open_form",
                        "label": "打开",
                        "intent": "open",
                        "kind": "open",
                        "trigger": "row_click",
                        "level": "row",
                        "target": {"view_type": "form"},
                    }],
                },
            },
        }
        assembler._append_ui_contract_row_actions(contract, ui, source={})
        rule = contract["actionContract"]["actionRuleList"][0]
        self.assertEqual(rule["sourceChannel"], "contract_tree_row_action")
        self.assertNotIn("nativeIdentity", rule)

    def test_relation_subview_creation_authority_reaches_every_contract_carrier(self):
        for subview in (
            {"policies": {"can_create": False}},
            {"capabilities": {"can_create": False}},
            {"tree": {"capabilities": {"can_create": False}}},
            {"tree": {"attributes": {"create": "false"}}},
        ):
            with self.subTest(subview=subview):
                relation_entry = {
                    "can_read": True,
                    "can_create": True,
                    "create_mode": "page",
                }
                contract = {
                    "layoutContract": {
                        "containerTree": [{
                            "type": "field",
                            "name": "line_ids",
                            "containerId": "field.line_ids",
                            "fieldInfo": {
                                "relation_entry": deepcopy(relation_entry),
                                "subview": deepcopy(subview),
                            },
                            "componentConfig": {
                                "relationEntry": deepcopy(relation_entry),
                                "subview": deepcopy(subview),
                            },
                            "widgetList": [{
                                "widgetId": "field.line_ids",
                                "componentConfig": {
                                    "relationEntry": deepcopy(relation_entry),
                                },
                                "fieldDescriptor": {
                                    "relationEntry": deepcopy(relation_entry),
                                },
                            }],
                        }],
                    },
                }
                assembler._finalize_layout_dsl(contract)
                node = contract["layoutContract"]["containerTree"][0]
                carriers = (
                    node["fieldInfo"]["relation_entry"],
                    node["componentConfig"]["relationEntry"],
                    node["widgetList"][0]["componentConfig"]["relationEntry"],
                    node["widgetList"][0]["fieldDescriptor"]["relationEntry"],
                )
                for carrier in carriers:
                    self.assertFalse(carrier["can_create"])
                    self.assertEqual(carrier["create_mode"], "disabled")
                    self.assertEqual(
                        carrier["reason_code"],
                        "RELATION_ENTRY_CREATE_DENIED_BY_SUBVIEW",
                    )

    def test_relation_subview_edit_denial_does_not_deny_creation(self):
        relation_entry = {
            "can_read": True,
            "can_create": True,
            "create_mode": "page",
        }
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "field",
                    "name": "line_ids",
                    "containerId": "field.line_ids",
                    "fieldInfo": {
                        "relation_entry": deepcopy(relation_entry),
                        "subview": {
                            "tree": {
                                "attributes": {"edit": "false"},
                                "capabilities": {
                                    "can_create": True,
                                    "can_write": False,
                                },
                            },
                        },
                    },
                    "componentConfig": {
                        "relationEntry": deepcopy(relation_entry),
                    },
                }],
            },
        }
        assembler._finalize_layout_dsl(contract)
        self.assertTrue(
            contract["layoutContract"]["containerTree"][0]["componentConfig"][
                "relationEntry"
            ]["can_create"]
        )

    def test_form_structure_source_roles_normalize_to_canonical_wire_roles(self):
        for source_role, canonical_role in form_structure_roles.FORM_STRUCTURE_SOURCE_ROLE_MAP.items():
            with self.subTest(source_role=source_role):
                source = {
                    "model": "x.document",
                    "view_type": "form",
                    "fields": {"name": {"name": "name", "type": "char"}},
                    "form_structure_contract": {
                        "source": "ui.contract.v2.form_structure_contract",
                        "viewType": "form",
                        "slots": [{
                            "slot": "governed",
                            "title": "Governed",
                            "role": source_role,
                            "fieldRefs": ["name"],
                        }],
                        "fieldRoles": {
                            "name": {"role": source_role, "slot": "governed", "group": "governed"},
                        },
                    },
                }
                full = assembler.assemble_unified_page_contract_v2(
                    source,
                    source_type="ui.contract",
                    request_id="test.form.structure.role.%s" % source_role,
                )
                structure = full["formStructureContract"]
                self.assertEqual(structure["slots"][0]["role"], canonical_role)
                self.assertEqual(structure["fieldRoles"]["name"]["role"], canonical_role)

    def test_form_structure_canonical_roles_match_json_schema(self):
        schema = json.loads(
            (
                REPO_ROOT
                / "docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json"
            ).read_text(encoding="utf-8")
        )
        schema_roles = schema["$defs"]["formStructureRoleName"]["enum"]
        self.assertEqual(
            list(form_structure_roles.CANONICAL_FORM_STRUCTURE_ROLES),
            schema_roles,
        )

    def test_ui_contract_v2_create_form_publishes_save_only_from_explicit_create_right(self):
        base = {
            "model": "x.document",
            "view_type": "form",
            "head": {"render_profile": "create"},
            "fields": {"name": {"name": "name", "type": "char"}},
        }
        allowed = assembler.assemble_unified_page_contract_v2(
            {**base, "permissions": {"read": True, "write": False, "create": True}},
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.save.allowed",
        )
        denied = assembler.assemble_unified_page_contract_v2(
            {**base, "permissions": {"read": True, "write": True, "create": False}},
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.save.denied",
        )
        missing = assembler.assemble_unified_page_contract_v2(
            base,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.save.unresolved",
        )

        save = next(row for row in allowed["actionContract"]["actionRuleList"] if row["actionId"] == "form.save")
        self.assertEqual(save["label"], "保存")
        self.assertEqual(save["actionSemantics"], {
            "kind": "persistence", "purpose": "save", "executor": "record.save",
            "origin": "platform_form_action", "operation": "create",
        })
        self.assertEqual(save["target"], {"model": "x.document", "operation": "create"})
        self.assertEqual(save["visibleProfiles"], ["create"])
        self.assertEqual(save["sourceTrace"][0]["requiredRight"], "create")
        self.assertNotIn("form.save", {row["actionId"] for row in denied["actionContract"]["actionRuleList"]})
        self.assertNotIn("form.save", {row["actionId"] for row in missing["actionContract"]["actionRuleList"]})

    def test_ui_contract_v2_create_form_uses_explicit_governed_primary_label(self):
        full = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "head": {"render_profile": "create"},
                "permissions": {"read": True, "write": False, "create": True},
                "form_governance": {"primary_action_label": "创建业务对象"},
                "fields": {"name": {"name": "name", "type": "char"}},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.governed-primary",
        )

        save = next(row for row in full["actionContract"]["actionRuleList"] if row["actionId"] == "form.save")
        # The assembler consumes the declared label: a governed entry says what
        # saving means on that page. 22ee5391 narrowed this assertion to the
        # generic draft wording while hardcoding the same wording into the
        # producer, which left every declared label unimplemented; the invariant
        # is "the assembler honours the declaration, it does not invent business".
        self.assertEqual(save["label"], "创建业务对象")
        self.assertEqual(save["actionSemantics"]["purpose"], "save")
        self.assertEqual(save["presentation"]["tier"], "primary")

    def test_ui_contract_v2_create_form_uses_declared_persistence_purpose(self):
        full = assembler.assemble_unified_page_contract_v2(
            {
                "model": "sc.business.role",
                "view_type": "form",
                "head": {"render_profile": "create"},
                "permissions": {"read": True, "write": False, "create": True},
                "form_governance": {
                    "primary_action_label": "保存",
                    "primary_action_purpose": "save",
                },
                "fields": {"name": {"name": "name", "type": "char"}},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.persisted-save",
        )

        save = next(row for row in full["actionContract"]["actionRuleList"] if row["actionId"] == "form.save")
        self.assertEqual(save["label"], "保存")
        self.assertEqual(save["actionSemantics"], {
            "kind": "persistence", "purpose": "save", "executor": "record.save",
            "origin": "platform_form_action", "operation": "create",
        })
        self.assertNotIn("submit", {
            (row.get("actionSemantics") or {}).get("purpose")
            for row in full["actionContract"]["actionRuleList"]
        })

        with self.assertRaisesRegex(ValueError, "FORM_PERSISTENCE_PURPOSE_UNSUPPORTED"):
            assembler.assemble_unified_page_contract_v2(
                {
                    "model": "sc.business.role",
                    "view_type": "form",
                    "head": {"render_profile": "create"},
                    "permissions": {"read": True, "create": True},
                    "form_governance": {"primary_action_purpose": "submit"},
                    "fields": {"name": {"name": "name", "type": "char"}},
                },
                source_type="ui.contract",
                client_type="web_pc",
                request_id="test.web.create.invalid-persistence-purpose",
            )

    def test_declared_business_semantics_survive_runtime_projection_and_conflict(self):
        import ast
        source = REPO_ROOT / "addons/smart_construction_core/services/payment_request_action_projection.py"
        tree = ast.parse(source.read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        specs = next(ast.literal_eval(node.value) for node in cls.body
                     if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "_ACTION_SPECS" for t in node.targets))
        contract = assembler.assemble_unified_page_contract_v2({
            "model": "payment.request", "view_type": "form", "head": {"render_profile": "edit"},
            "permissions": {"read": True, "write": True},
            "form_governance": {"primary_action_purpose": "save_draft"},
            "fields": {"name": {"name": "name", "type": "char"}},
        }, source_type="ui.contract", client_type="web_pc", request_id="act.business")
        contract["runtimeContract"]["businessActions"] = [
            {**spec, "kind": "mutation", "allowed": True, "enabled": True}
            for spec in specs if spec.get("action_semantics")
        ]
        assembler.project_runtime_business_actions(contract)
        actions = contract["actionContract"]["actionRuleList"]
        purposes = {row["actionSemantics"]["purpose"] for row in actions if row.get("actionSemantics")}
        self.assertEqual(purposes, {"save_draft", "submit", "approve", "reject", "complete"})
        submit = next(row for row in actions if row.get("actionSemantics", {}).get("purpose") == "submit")
        self.assertEqual(submit["button"]["name"], "action_submit")
        self.assertEqual(submit["actionSemantics"]["executor"], "contract.action")
        finished = next(row for row in actions if row.get("actionSemantics", {}).get("purpose") == "complete")
        self.assertEqual(finished["button"]["name"], "action_done")
        self.assertEqual(finished["actionSemantics"], {
            "kind": "business", "purpose": "complete", "executor": "contract.action",
            "origin": "payment_available_actions",
        })
        duplicate = deepcopy(submit)
        duplicate["actionSemantics"]["purpose"] = "approve"
        actions.append(duplicate)
        assembler._merge_action_rules_by_backend_identity(contract)
        merged = next(row for row in contract["actionContract"]["actionRuleList"] if row["backendIdentity"] == submit["backendIdentity"])
        self.assertEqual(merged["actionSemantics"], {"conflict": True})
        self.assertEqual(merged["button"]["name"], "action_submit")

    def test_runtime_visibility_booleans_normalize_without_native_counterpart(self):
        for visible in (True, False):
            with self.subTest(visible=visible):
                contract = {"actionContract": {"actionRuleList": [{
                    "actionId": "action.review", "actionKey": "review", "button": {"type": "object", "name": "review"},
                    "visible": visible, "allowed": False, "enabled": False,
                }], "dependencyGraph": {}}, "statusContract": {"buttonStatus": [{
                    "btnId": "btn.review", "visible": visible, "disabled": True,
                }]}}
                assembler._merge_action_rules_by_backend_identity(contract)
                rule = contract["actionContract"]["actionRuleList"][0]
                self.assertEqual(rule["visible"], {"attrs": {"invisible": {"kind": "static", "value": not visible}}})
                self.assertFalse(rule["allowed"])
                self.assertEqual(contract["statusContract"]["buttonStatus"][0]["visible"], visible)
                self.assertTrue(contract["statusContract"]["buttonStatus"][0]["disabled"])
                assembler._merge_action_rules_by_backend_identity(contract)
                self.assertEqual(contract["actionContract"]["actionRuleList"][0]["visible"], rule["visible"])
                self.assertEqual(contract["statusContract"]["buttonStatus"][0]["visible"], visible)

    def test_ui_contract_v2_readonly_form_never_publishes_save(self):
        full = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "head": {"render_profile": "readonly"},
                "permissions": {"read": True, "write": True, "create": True},
                "fields": {"name": {"name": "name", "type": "char"}},
                "record_id": 19,
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.readonly.no.save",
        )

        self.assertNotIn("form.save", {row["actionId"] for row in full["actionContract"]["actionRuleList"]})

    def test_nested_effective_rights_keep_page_and_editable_field_authority_consistent(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "render_profile": "edit",
            "head": {"render_profile": "edit"},
            "permissions": {
                "effective": {
                    "rights": {
                        "read": True,
                        "write": True,
                        "create": True,
                        "unlink": False,
                    }
                }
            },
            "fields": {"note": {"name": "note", "type": "text", "readonly": False}},
            "meta_fields": [{"name": "note", "type": "text", "readonly": False}],
            "record_id": 19,
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.edit.nested.rights",
        )
        status = status_projection.build_status_contract_v2(source, render_profile="edit")

        self.assertEqual(full["statusContract"]["globalStatus"]["pageAuth"], "edit")
        self.assertEqual(status["globalStatus"]["pageAuth"], "edit")
        note = next(row for row in status["widgetStatus"] if row["widgetId"] == "field.note")
        self.assertEqual(note["auth"], "edit")
        self.assertFalse(note["readonly"])

    def test_nested_effective_read_only_and_denied_rights_remain_fail_closed(self):
        readonly = {"permissions": {"effective": {"rights": {"read": True, "write": False, "create": False}}}}
        denied = {"permissions": {"effective": {"rights": {"read": False, "write": False, "create": False}}}}

        self.assertEqual(
            status_projection.build_status_contract_v2(readonly)["globalStatus"]["pageAuth"],
            "read",
        )
        self.assertEqual(
            status_projection.build_status_contract_v2(denied)["globalStatus"]["pageAuth"],
            "none",
        )

    def test_ui_contract_v2_uses_head_title_as_page_name(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {"title": "项目"},
            "fields": {
                "name": {"name": "name", "type": "char", "string": "项目名称"},
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.head.title",
        )

        self.assertEqual(full["pageInfo"]["pageName"], "项目")

    def test_top_level_header_buttons_project_to_form_header(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {"title": "项目"},
            "fields": {
                "name": {"name": "name", "type": "char", "string": "项目名称"},
            },
            "header_buttons": [
                {
                    "name": "action_submit",
                    "label": "提交",
                    "kind": "object",
                    "payload": {"method": "action_submit", "type": "object"},
                    "presentation": {"tier": "primary", "icon": "fa-check"},
                }
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.top.level.header.buttons",
        )

        header = full["layoutContract"]["containerTree"][0]
        self.assertEqual(header["type"], "header")
        self.assertEqual(header["children"][0]["type"], "button")
        self.assertEqual(header["children"][0]["name"], "action_submit")
        self.assertEqual(header["children"][0]["label"], "提交")

        action_rule = full["actionContract"]["actionRuleList"][0]
        self.assertEqual(action_rule["actionKey"], "action_submit")
        self.assertEqual(action_rule["button"], {"name": "action_submit", "type": "object"})
        self.assertEqual(action_rule["presentation"]["icon"], "fa-check")
        self.assertEqual(action_rule["targetScope"], "page")
        self.assertNotIn(action_rule["targetScope"], {"header", "toolbar", "smart", "row"})

    def test_tree_header_buttons_keep_native_selection_and_toolbar_channel(self):
        source = {
            "model": "ir.module.module",
            "view_type": "tree",
            "head": {"title": "Apps"},
            "fields": {
                "name": {"name": "name", "type": "char", "string": "Module Name"},
            },
            "views": {
                "tree": {
                    "columns": ["name"],
                    "header_buttons": [{
                        "key": "button_immediate_install",
                        "name": "button_immediate_install",
                        "label": "Activate",
                        "kind": "object",
                        "level": "toolbar",
                        "selection": "multi",
                        "execution_scope": "record",
                        "source_widget_id": "page.header",
                        "payload": {
                            "method": "button_immediate_install",
                            "type": "object",
                        },
                        "native_identity": {
                            "nativeLocator": "/tree[1]/header[1]/button[1]",
                            "projectionRegion": "header_buttons",
                        },
                        "entitlement_evaluated": True,
                    }],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.tree.header.selection",
        )

        action_rule = next(
            row
            for row in full["actionContract"]["actionRuleList"]
            if row.get("actionKey") == "button_immediate_install"
        )
        self.assertEqual(action_rule["sourceWidgetId"], "page.header")
        self.assertEqual(
            action_rule["sourceChannel"],
            "native_tree_toolbar_action",
        )
        self.assertEqual(action_rule["selection"], "multi")
        self.assertEqual(action_rule["executionScope"], "record")
        self.assertEqual(
            action_rule["nativeIdentity"]["nativeLocator"],
            "/tree[1]/header[1]/button[1]",
        )

    def test_tree_header_window_action_does_not_require_record_selection(self):
        parser = _NativeTreeFormFixtureParser()
        tree = _FixtureElement(ET.fromstring(
            '<tree><header>'
            '<button name="607" string="导入工程量清单" type="action"/>'
            '<button name="action_export" string="导出" type="object"/>'
            '</header></tree>'
        ))
        buttons = list(list(tree)[0])
        window_action = parser._button_to_action(buttons[0], level="toolbar")
        record_action = parser._button_to_action(buttons[1], level="toolbar")

        self.assertEqual(window_action["selection"], "none")
        self.assertEqual(window_action["level"], "toolbar")
        self.assertEqual(record_action["selection"], "multi")
        self.assertEqual(record_action["level"], "toolbar")

    def test_tree_header_window_action_projects_as_navigation(self):
        source = {
            "model": "project.cost.plan",
            "view_type": "tree",
            "head": {"title": "成本计划"},
            "fields": {"name": {"name": "name", "type": "char", "string": "名称"}},
            "views": {
                "tree": {
                    "columns": ["name"],
                    "header_buttons": [{
                        "key": "607",
                        "name": "607",
                        "label": "导入工程量清单",
                        "kind": "open",
                        "level": "toolbar",
                        "selection": "none",
                        "execution_scope": "record",
                        "source_widget_id": "page.header",
                        "payload": {"method": "607", "type": "action"},
                        "native_identity": {
                            "nativeLocator": "/tree[1]/header[1]/button[1]",
                            "projectionRegion": "header_buttons",
                        },
                    }],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.tree.header.navigation",
        )
        action_rule = full["actionContract"]["actionRuleList"][0]
        self.assertEqual(action_rule["selection"], "none")
        self.assertEqual(action_rule["executionScope"], "navigation")
        self.assertEqual(action_rule["button"], {"name": "607", "type": "action"})
        self.assertEqual(
            action_rule["sourceChannel"],
            "native_tree_toolbar_action",
        )

    def test_authoritative_stat_button_reaches_action_contract_once(self):
        parser = _NativeTreeFormFixtureParser()
        fields = {"name": {"name": "name", "type": "char", "string": "Name"}}
        parsed_action = parser._button_to_action(
            _FixtureElement(
                ET.fromstring(
                    '<button name="action_open_lines" string="Lines" type="object" class="oe_stat_button"/>'
                )
            ),
            level="smart",
        )
        source = {
            "model": "x.record",
            "view_type": "form",
            "fields": fields,
            "views": {"form": {"layout": [], "stat_buttons": [parsed_action]}},
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.stat.button.identity",
        )

        rules = [
            row for row in full["actionContract"]["actionRuleList"]
            if row.get("backendIdentity")
            == "native_button:object:action_open_lines:/button[1]:1"
        ]
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["label"], "Lines")
        self.assertEqual(rules[0]["visibleProfiles"], ["edit", "readonly"])

    def test_stat_window_action_profiles_survive_parser_to_contract(self):
        parser = _NativeTreeFormFixtureParser()
        fields = {"name": {"name": "name", "type": "char", "string": "Name"}}
        cases = (
            (
                "addons/smart_construction_core/views/core/payment_request_views.xml",
                "view_payment_request_form",
                ["edit", "readonly"],
            ),
            (
                "addons/smart_construction_core/views/core/project_views.xml",
                "view_project_create_form",
                ["create", "edit", "readonly"],
            ),
        )
        for index, (relative_path, record_id, expected_profiles) in enumerate(cases):
            with self.subTest(record_id=record_id):
                arch = ET.fromstring(_native_view_fixture_arch(relative_path, record_id))
                button = arch.find(".//button[@class='oe_stat_button']")
                self.assertIsNotNone(button)
                parsed_action = parser._button_to_action(
                    _FixtureElement(button),
                    level="smart",
                )
                full = assembler.assemble_unified_page_contract_v2(
                    {
                        "model": "x.record",
                        "view_type": "form",
                        "fields": fields,
                        "views": {"form": {"layout": [], "stat_buttons": [parsed_action]}},
                    },
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.web.form.stat.window.profile.{index}",
                )
                rules = full["actionContract"]["actionRuleList"]
                self.assertEqual(len(rules), 1)
                self.assertEqual(rules[0]["visibleProfiles"], expected_profiles)

    def test_object_button_payload_method_is_preserved_in_v2_action_contract(self):
        source = {
            "model": "sc.norm.import.wizard",
            "view_type": "form",
            "head": {"title": "导入定额", "render_profile": "create"},
            "fields": {
                "data_file": {"name": "data_file", "type": "binary", "required": True},
            },
            "meta_fields": [
                {"name": "data_file", "type": "binary", "required": True},
            ],
            "views": {
                "form": {
                    "layout": [
                        {"type": "group", "children": [{"type": "field", "name": "data_file"}]},
                    ],
                    "header_buttons": [
                        {
                            "key": "obj_action_import_导入",
                            "label": "导入",
                            "kind": "object",
                            "payload": {"method": "action_import", "type": "object"},
                        }
                    ],
                }
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.binary.object.action",
        )

        self.assertNotIn("componentRegistry", full["layoutContract"])
        action_rule = full["actionContract"]["actionRuleList"][0]
        self.assertEqual(action_rule["actionKey"], "obj_action_import_导入")
        self.assertEqual(action_rule["button"], {"name": "action_import", "type": "object"})

    def test_native_object_button_visibility_is_preserved_in_v2_action_contract(self):
        visible = {
            "states": [],
            "attrs": {"invisible": ["state", "!=", "upload"]},
        }
        source = {
            "model": "sc.norm.import.wizard",
            "view_type": "form",
            "head": {"title": "导入定额", "render_profile": "create"},
            "fields": {
                "state": {"name": "state", "type": "selection"},
                "data_file": {"name": "data_file", "type": "binary", "required": True},
            },
            "views": {
                "form": {
                    "layout": [{"type": "group", "children": [{"type": "field", "name": "data_file"}]}],
                    "header_buttons": [{
                        "key": "obj_action_preflight_预检",
                        "label": "预检",
                        "kind": "object",
                        "payload": {"method": "action_preflight", "type": "object"},
                        "visible": visible,
                    }],
                }
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.native.button.visibility",
        )

        action_rule = full["actionContract"]["actionRuleList"][0]
        self.assertEqual(action_rule["visible"], visible)

    def test_actions_with_same_backend_method_merge_fail_closed_and_keep_trace(self):
        source = {
            "model": "x.approval",
            "view_type": "form",
            "fields": {"state": {"name": "state", "type": "selection"}},
            "views": {"form": {"layout": [], "header_buttons": [{
                "key": "native_submit",
                "label": "原生提交",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "!=", "value": "draft"}}},
                "visible_profiles": ["edit", "readonly"],
                "allowed": True,
                "enabled": True,
                "business_available": True,
                "authorization_allowed": True,
                "entitlement_evaluated": True,
                "required_groups": ["base.group_user"],
                "action_safety": {"classification": "safe", "requires_confirm": False},
            }]},},
            "business_actions": [{
                "key": "semantic_submit",
                "label": "提交审批",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "=", "value": "cancel"}}},
                "visible_profiles": ["readonly"],
                "allowed": True,
                "enabled": False,
                "allowed_role_codes": ["approver"],
                "presentation": {"tier": "primary"},
                "action_safety": {"classification": "danger", "requires_confirm": True},
            }],
            "buttons": [{
                "key": "compat_submit",
                "label": "兼容提交",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
            }],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.identity.merge"
        )

        rules = full["actionContract"]["actionRuleList"]
        submit_rules = [row for row in rules if row.get("backendIdentity") == "button:object:action_submit"]
        self.assertEqual(len(submit_rules), 1)
        rule = submit_rules[0]
        self.assertEqual(rule["label"], "提交审批")
        self.assertEqual(rule["presentationAuthority"], "product_contract")
        self.assertEqual(rule["visibleProfiles"], ["readonly"])
        self.assertEqual(rule["presentation"]["tier"], "primary")
        self.assertEqual(rule["actionSafety"]["classification"], "danger")
        self.assertTrue(rule["actionSafety"]["requires_confirm"])
        self.assertFalse(rule["enabled"])
        self.assertEqual(rule["permissionConstraints"]["policy"], "all_sources_must_allow")
        self.assertEqual(len(rule["permissionConstraints"]["clauses"]), 2)
        self.assertEqual(len(rule["sourceTrace"]), 3)
        self.assertEqual(rule["visible"]["attrs"]["invisible"]["kind"], "any")
        graph_targets = [
            target
            for targets in full["actionContract"]["dependencyGraph"].values()
            for target in targets
        ]
        self.assertEqual(graph_targets.count(rule["actionId"]), 1)
        submit_statuses = [
            row for row in full["statusContract"]["buttonStatus"]
            if row.get("backendIdentity") == "button:object:action_submit"
        ]
        self.assertEqual(len(submit_statuses), 1)
        self.assertTrue(submit_statuses[0]["disabled"])

    def test_same_label_with_different_backend_methods_does_not_merge(self):
        source = {
            "model": "x.approval",
            "view_type": "form",
            "fields": {},
            "business_actions": [
                {"key": "approve_one", "label": "批准", "kind": "object", "payload": {"method": "action_approve", "type": "object"}},
                {"key": "approve_two", "label": "批准", "kind": "object", "payload": {"method": "action_set_approved", "type": "object"}},
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.label.not.identity"
        )

        identities = [row.get("backendIdentity") for row in full["actionContract"]["actionRuleList"]]
        self.assertIn("button:object:action_approve", identities)
        self.assertIn("button:object:action_set_approved", identities)
        self.assertEqual(len(identities), 2)

    def test_disabled_source_keeps_canonical_action_visible_with_reason(self):
        source = {
            "model": "x.approval",
            "view_type": "form",
            "fields": {},
            "views": {"form": {"layout": [], "header_buttons": [{
                "key": "submit_native",
                "label": "提交",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": True,
                "enabled": False,
                "reason_code": "WAITING_FOR_REQUIRED_FACTS",
            }]}},
            "business_actions": [{
                "key": "submit_product",
                "label": "提交审批",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": True,
                "enabled": True,
                "business_available": True,
                "authorization_allowed": True,
                "entitlement_evaluated": True,
                "presentation": {"tier": "primary"},
            }],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.disabled.visible"
        )

        rules = full["actionContract"]["actionRuleList"]
        self.assertEqual(len(rules), 1)
        rule = rules[0]
        self.assertEqual(rule["backendIdentity"], "button:object:action_submit")
        self.assertTrue(rule["allowed"])
        self.assertFalse(rule["enabled"])
        self.assertFalse(rule.get("disabled", False))
        self.assertNotEqual(
            ((rule.get("visible") or {}).get("attrs") or {}).get("invisible"),
            {"kind": "static", "value": True},
        )
        statuses = [
            row for row in full["statusContract"]["buttonStatus"]
            if row.get("backendIdentity") == "button:object:action_submit"
        ]
        self.assertEqual(len(statuses), 1)
        self.assertTrue(statuses[0]["visible"])
        self.assertTrue(statuses[0]["disabled"])
        self.assertEqual(statuses[0]["reasonCode"], "WAITING_FOR_REQUIRED_FACTS")

    def test_denied_product_action_keeps_visibility_separate_from_executability(self):
        source = {
            "model": "x.approval",
            "view_type": "form",
            "fields": {},
            "business_actions": [{
                "key": "submit_product",
                "label": "Submit",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": False,
                "enabled": False,
                "disabled": True,
                "visible": True,
                "reason_code": "WAITING_FOR_REQUIRED_FACTS",
                "business_available": False,
                "authorization_allowed": True,
                "entitlement_evaluated": True,
                "presentation": {"tier": "primary"},
            }],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc",
            request_id="test.action.denied.visible",
        )

        rule = full["actionContract"]["actionRuleList"][0]
        status = next(
            row for row in full["statusContract"]["buttonStatus"]
            if row.get("backendIdentity") == rule["backendIdentity"]
        )
        self.assertFalse(rule["allowed"])
        self.assertTrue(status["visible"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "WAITING_FOR_REQUIRED_FACTS")

    def test_runtime_model_action_preserves_declared_inputs_without_workflow_semantics(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {"model": "x.document", "view_type": "form", "views": {"form": {"layout": []}}},
            source_type="ui.contract", client_type="web_pc", request_id="test.model.inputs",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "apply_lines", "method": "action_apply_lines", "kind": "object",
            "allowed": True, "enabled": True, "required_params": ["selection"],
        }]
        assembler.project_runtime_business_actions(contract)
        rule = next(row for row in contract["actionContract"]["actionRuleList"]
                    if row.get("actionKey") == "apply_lines")
        self.assertEqual(rule["required_params"], ["selection"])
        self.assertNotIn("actionSemantics", rule)

    def test_runtime_business_action_is_promoted_to_normalized_authority(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "views": {"form": {"layout": []}},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "open_followup",
            "label": "Open follow-up",
            "kind": "open",
            "level": "header",
            "source_widget_id": "page.header",
            "target": "self",
            "url": "/f/x.followup/new",
            "visible_profiles": ["readonly"],
            "presentation": {"tier": "secondary"},
            "allowed": True,
            "enabled": True,
        }]

        assembler.project_runtime_business_actions(contract)
        promoted = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("actionKey") == "open_followup"
        ]

        self.assertEqual(len(promoted), 1)
        self.assertEqual(promoted[0]["target"]["url"], "/f/x.followup/new")
        self.assertEqual(promoted[0]["target"]["target"], "self")
        self.assertEqual(promoted[0]["sourceChannel"], "runtime_business_action")
        self.assertEqual(promoted[0]["presentationAuthority"], "runtime_action_state")
        self.assertEqual(promoted[0]["label"], "Open follow-up")
        self.assertEqual(promoted[0]["visibleProfiles"], ["readonly"])
        self.assertEqual(promoted[0]["targetScope"], "page")

        assembler.project_runtime_business_actions(contract)
        promoted_again = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("actionKey") == "open_followup"
        ]
        self.assertEqual(len(promoted_again), 1)

    def test_a_runtime_declared_purpose_is_projected_through_the_pairing(self):
        """The runtime action channel is a producer too, so it is checked too.

        Copying `action_semantics` verbatim let this channel publish a
        `(kind, purpose, executor)` combination every terminal drops: the rule
        looked declared while nothing could read it.  A declaration outside the
        pairing must stay undeclared; one inside it must survive unchanged.
        """
        contract = assembler.assemble_unified_page_contract_v2(
            {"model": "x.document", "view_type": "form", "views": {"form": {"layout": []}}},
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action.semantics.pairing",
        )
        contract["runtimeContract"]["businessActions"] = [
            {
                "key": "probe_dropped",
                "label": "Probe dropped",
                "kind": "mutation",
                "method": "action_probe_dropped",
                "allowed": True,
                "enabled": True,
                "action_semantics": {
                    "kind": "business",
                    "purpose": "return",
                    "executor": "client.back",
                    "origin": "runtime.row.probe",
                },
            },
            {
                "key": "probe_published",
                "label": "Probe published",
                "kind": "mutation",
                "method": "action_probe_published",
                "allowed": True,
                "enabled": True,
                "action_semantics": {
                    "kind": "business",
                    "purpose": "start_execution",
                    "executor": "contract.action",
                    "origin": "runtime.row.probe",
                },
            },
        ]

        assembler.project_runtime_business_actions(contract)
        rules = {row["actionKey"]: row for row in contract["actionContract"]["actionRuleList"]}

        self.assertNotIn("actionSemantics", rules["probe_dropped"])
        self.assertEqual(
            rules["probe_published"]["actionSemantics"],
            {
                "kind": "business",
                "purpose": "start_execution",
                "executor": "contract.action",
                "origin": "runtime.row.probe",
            },
        )

    def test_runtime_business_action_without_explicit_permission_fails_closed(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {"model": "x.document", "view_type": "form", "views": {"form": {"layout": []}}},
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action.permission",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "open_followup",
            "label": "Open follow-up",
            "kind": "open",
            "url": "/f/x.followup/new",
        }]

        assembler.project_runtime_business_actions(contract)
        rule = next(row for row in contract["actionContract"]["actionRuleList"] if row["actionKey"] == "open_followup")
        status = next(row for row in contract["statusContract"]["buttonStatus"] if row.get("backendIdentity") == rule["backendIdentity"])

        self.assertFalse(rule["allowed"])
        self.assertFalse(rule["enabled"])
        self.assertTrue(rule["disabled"])
        self.assertFalse(status["visible"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "ACTION_PERMISSION_UNRESOLVED")

    def test_runtime_business_action_key_collision_remains_idempotent(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "views": {"form": {"layout": [], "header_buttons": [{
                    "key": "approve",
                    "label": "Native approve",
                    "kind": "object",
                    "payload": {"method": "action_native", "type": "object"},
                    "allowed": True,
                    "enabled": True,
                }]}},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action.key.collision",
        )
        contract["runtimeContract"]["businessActions"] = [
            {"key": "approve", "label": "Runtime approve", "kind": "object", "method": "action_runtime", "allowed": True, "enabled": True},
            {"key": "approve", "label": "Duplicate key", "kind": "object", "method": "action_duplicate", "allowed": True, "enabled": True},
        ]

        assembler.project_runtime_business_actions(contract)
        assembler.project_runtime_business_actions(contract)

        runtime_rules = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("backendIdentity") == "button:object:action_runtime"
        ]
        self.assertEqual(len(runtime_rules), 1)
        runtime_trace = [
            row for row in runtime_rules[0]["sourceTrace"]
            if row.get("sourceChannel") == "runtime_business_action"
        ]
        self.assertEqual(len(runtime_trace), 1)
        self.assertEqual(runtime_trace[0]["sourceActionKey"], "approve")
        self.assertFalse(any(
            row.get("backendIdentity") == "button:object:action_duplicate"
            for row in contract["actionContract"]["actionRuleList"]
        ))

    def test_runtime_business_action_merges_three_sources_fail_closed(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "views": {"form": {"layout": [], "header_buttons": [{
                "key": "native_submit",
                "label": "Submit",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": True,
                "enabled": True,
                "business_available": True,
                "authorization_allowed": True,
                "entitlement_evaluated": True,
            }]}},
            "business_actions": [{
                "key": "semantic_submit",
                "label": "Submit document",
                "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": True,
                "enabled": True,
                "business_available": True,
                "authorization_allowed": True,
                "entitlement_evaluated": True,
                "presentation": {"tier": "primary"},
            }],
        }
        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action.merge",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "runtime_submit",
            "label": "Submit safely",
            "kind": "object",
            "method": "action_submit",
            "allowed": True,
            "enabled": False,
            "business_available": True,
            "authorization_allowed": True,
            "reason_code": "RUNTIME_PRECONDITION_BLOCKED",
            "presentation": {"tier": "primary"},
            "action_safety": {"classification": "danger", "requires_confirm": True},
        }]

        assembler.project_runtime_business_actions(contract)
        rules = [row for row in contract["actionContract"]["actionRuleList"] if row.get("backendIdentity") == "button:object:action_submit"]

        self.assertEqual(len(rules), 1)
        self.assertFalse(rules[0]["enabled"])
        self.assertEqual(rules[0]["actionSafety"]["classification"], "danger")
        self.assertTrue(rules[0]["actionSafety"]["requires_confirm"])
        self.assertEqual(len(rules[0]["sourceTrace"]), 3)
        self.assertEqual(rules[0]["label"], "Submit document")
        self.assertTrue(all(
            trace.get("authorizationAllowed") is True
            for trace in rules[0]["sourceTrace"]
        ), rules[0]["sourceTrace"])
        primary = [
            row for row in contract["actionContract"]["actionRuleList"]
            if (row.get("presentation") or {}).get("tier") == "primary"
        ]
        self.assertEqual(len(primary), 1)
        status = next(row for row in contract["statusContract"]["buttonStatus"] if row.get("backendIdentity") == "button:object:action_submit")
        self.assertTrue(status["visible"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "RUNTIME_PRECONDITION_BLOCKED")
        dependency_targets = {
            target
            for targets in contract["actionContract"]["dependencyGraph"].values()
            for target in targets
        }
        self.assertEqual(dependency_targets, {rules[0]["actionId"]})

    def test_runtime_action_requires_explicit_authority_to_override_presentation(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "business_actions": [{
                "key": "submit_product", "label": "Submit for approval", "kind": "object",
                "payload": {"method": "action_submit", "type": "object"},
                "allowed": True, "enabled": True,
                "presentation": {"tier": "primary"},
            }],
        }
        contract = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.runtime.presentation.explicit"
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "submit_runtime", "label": "Runtime override", "kind": "object",
            "method": "action_submit", "allowed": True, "enabled": True,
            "presentation_authority": "product_contract",
            "presentation_priority": 400,
        }]
        assembler.project_runtime_business_actions(contract)
        rule = next(
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("backendIdentity") == "button:object:action_submit"
        )
        self.assertEqual(rule["label"], "Runtime override")
        self.assertEqual(rule["presentationAuthority"], "product_contract")

    def test_runtime_action_merges_with_entitled_native_payload_button(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "views": {"form": {"layout": [], "header_buttons": [{
                "key": "payment_submit",
                "label": "Submit for approval",
                "kind": "object",
                "payload": {
                    "method": "action_submit",
                    "type": "object",
                    "groups_xmlids": ["x.group_finance_user"],
                },
            }]}},
            "action_policies": {
                "payment_submit": {
                    "enabled": True,
                    "entitlement_evaluated": True,
                    "visible_profiles": ["create", "edit", "readonly"],
                    "enabled_when": {"required_groups": ["x.group_finance_user"]},
                },
            },
        }
        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.entitled.native.payload",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "payment_submit",
            "label": "Submit",
            "kind": "mutation",
            "method": "action_submit",
            "level": "header",
            "source_widget_id": "page.header",
            "target_scope": "page",
            "visible_profiles": ["edit", "readonly"],
            "allowed": True,
            "enabled": True,
            "disabled": False,
            "presentation": {"tier": "primary"},
        }]

        assembler.project_runtime_business_actions(contract)
        rules = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("backendIdentity") == "button:object:action_submit"
        ]
        statuses = [
            row for row in contract["statusContract"]["buttonStatus"]
            if row.get("backendIdentity") == "button:object:action_submit"
        ]

        self.assertEqual(len(rules), 1)
        self.assertTrue(rules[0]["allowed"])
        self.assertTrue(rules[0]["enabled"])
        self.assertFalse(rules[0]["disabled"])
        self.assertEqual(rules[0]["label"], "Submit for approval")
        self.assertEqual(rules[0]["visibleProfiles"], ["edit", "readonly"])
        self.assertEqual(len(statuses), 1)
        self.assertTrue(statuses[0]["visible"])
        self.assertFalse(statuses[0]["disabled"])

    def test_runtime_action_is_absorbed_by_authoritative_native_occurrence(self):
        native_identity = {
            "authoritative": True,
            "canonical_region": "form.header",
            "native_locator": "/form[1]/header[1]/button[1]",
            "occurrence_index": 1,
            "type": "object",
            "name": "action_submit",
        }
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "views": {"form": {"layout": [], "header_buttons": [{
                    "key": "native_submit",
                    "label": "Submit",
                    "kind": "object",
                    "payload": {"method": "action_submit", "type": "object"},
                    "native_identity": native_identity,
                    "allowed": True,
                    "enabled": True,
                    "entitlement_evaluated": True,
                }]}},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.native.occurrence.absorption",
        )
        contract["runtimeContract"]["businessActions"] = [{
            "key": "runtime_submit",
            "label": "Submit safely",
            "kind": "mutation",
            "method": "action_submit",
            "allowed": True,
            "enabled": False,
            "reason_code": "RUNTIME_PRECONDITION_BLOCKED",
        }]

        assembler.project_runtime_business_actions(contract)
        matching = [
            row for row in contract["actionContract"]["actionRuleList"]
            if (row.get("button") or {}).get("name") == "action_submit"
        ]

        self.assertEqual(len(matching), 1)
        self.assertEqual(
            matching[0]["backendIdentity"],
            "native_button:object:action_submit:/form[1]/header[1]/button[1]:1",
        )
        self.assertFalse(matching[0]["enabled"])
        self.assertEqual(
            {trace.get("sourceChannel") for trace in matching[0]["sourceTrace"]},
            {"native_form_header", "runtime_business_action"},
        )
        self.assertFalse(any(
            row.get("backendIdentity") == "button:object:action_submit"
            for row in contract["actionContract"]["actionRuleList"]
        ))

    def test_assigned_work_item_retains_one_identity_across_three_native_occurrences(self):
        method = "action_approval_decision"
        headers = [{
            "key": f"approve_{index}", "label": "Approve", "kind": "object",
            "payload": {"method": method, "type": "object"},
            "native_identity": {
                "authoritative": True, "type": "object", "name": method,
                "canonical_region": "form.header", "native_locator": f"/form[1]/header[1]/button[{index}]",
                "occurrence_index": index,
            },
            "allowed": True, "enabled": True, "entitlement_evaluated": True,
        } for index in range(1, 4)]
        for work_item in (False, True):
            with self.subTest(work_item=work_item):
                contract = assembler.assemble_unified_page_contract_v2(
                    {"model": "x.document", "view_type": "form",
                     "views": {"form": {"layout": [], "header_buttons": headers}}},
                    source_type="ui.contract", client_type="web_pc", request_id="test.work.item.action",
                )
                contract["runtimeContract"]["businessActions"] = [{
                    "key": "payment_approve", "work_item_action_key": "payment_work_item_approve",
                    "label": "Approve", "kind": "object", "method": method, "intent": "execute_button",
                    "allowed": True, "enabled": True,
                }]
                assembler.project_runtime_business_actions(contract, work_item=work_item)
                rules = contract["actionContract"]["actionRuleList"]
                native_rules = [row for row in rules if (row.get("nativeIdentity") or {}).get("name") == method]
                self.assertEqual(len(native_rules), 3, native_rules)
                self.assertTrue(all(any(trace.get("sourceActionKey") == "payment_approve"
                                        for trace in row["sourceTrace"]) for row in native_rules))
                assigned = [row for row in rules if row.get("sourceChannel") == "assigned_work_item_action"]
                self.assertEqual(len(assigned), int(work_item), assigned)
                if assigned:
                    self.assertEqual(assigned[0]["backendIdentity"], "assigned_work_item:payment_work_item_approve")
                    self.assertIs(assigned[0]["entitlementEvaluated"], True)

    def test_runtime_business_action_identity_matrix_and_final_seal(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {"model": "x.document", "view_type": "form", "views": {"form": {"layout": []}}},
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.runtime.business.action.identity",
        )
        contract["runtimeContract"]["businessActions"] = [
            {"key": "window", "label": "Open", "kind": "open", "action_id": 81, "allowed": True, "enabled": True},
            {"key": "object_a", "label": "Review", "kind": "object", "method": "action_review_a", "allowed": True, "enabled": True},
            {"key": "object_b", "label": "Review", "kind": "object", "method": "action_review_b", "allowed": True, "enabled": True},
            {"key": "url", "label": "Open", "kind": "open", "url": "/x/status", "allowed": True, "enabled": True},
            {"key": "client", "label": "Configure", "kind": "client", "target": {"mode": "configure"}, "allowed": True, "enabled": True},
        ]

        assembler.project_runtime_business_actions(contract)
        identities = {row["backendIdentity"] for row in contract["actionContract"]["actionRuleList"]}
        self.assertIn("window_action:81", identities)
        self.assertIn("button:object:action_review_a", identities)
        self.assertIn("button:object:action_review_b", identities)
        self.assertIn("url:/x/status", identities)
        self.assertTrue(any(identity.startswith("target:") for identity in identities))

        sealed = assembler.seal_unified_page_contract(
            contract,
            source_payload={"model": "x.document"},
            source_type="ui.contract",
            request_id="test.runtime.business.action.identity.sealed",
            trace_id="trace.runtime.business.action.identity",
            client_type="web_pc",
            stage="runtime_delivery",
            generator="test.runtime",
            generator_version="2.2.0",
            source_authority=assembler.source_authority_contract(),
        )
        digest = sealed["meta"]["lifecycle"]["integrity"]["contractSha256"]
        semantic = {key: value for key, value in sealed.items() if key != "meta"}
        self.assertEqual(digest, assembler.payload_sha256(semantic))
        self.assertTrue(any(row.get("actionKey") == "window" for row in sealed["actionContract"]["actionRuleList"]))

    def test_same_action_key_with_different_backend_methods_keeps_both_sources(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {},
            "views": {"form": {"layout": [], "header_buttons": [
                {"key": "approve", "label": "原生批准", "kind": "object", "payload": {"method": "action_approve", "type": "object"}},
            ]}},
            "business_actions": [
                {"key": "approve", "label": "升级批准", "kind": "object", "payload": {"method": "action_escalate_approve", "type": "object"}},
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.same.key"
        )

        rules = full["actionContract"]["actionRuleList"]
        self.assertEqual(len(rules), 2)
        self.assertEqual(len({row["actionId"] for row in rules}), 2)
        self.assertEqual(
            {row["backendIdentity"] for row in rules},
            {"button:object:action_approve", "button:object:action_escalate_approve"},
        )

    def test_resolved_action_policy_is_normalized_fail_closed(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {},
            "business_actions": [
                {"key": "publish", "label": "发布", "kind": "object", "payload": {"method": "action_publish", "type": "object"}},
                {
                    "key": "export", "label": "导出", "kind": "object",
                    "payload": {"method": "action_export", "type": "object"},
                    "required_role_key": "auditor", "allowed": True, "enabled": True,
                },
            ],
            "action_policies": {
                "publish": {
                    "enabled": False,
                    "allowed": False,
                    "reason_code": "ACTION_GROUP_ACCESS_DENIED",
                    "entitlement_evaluated": True,
                    "enabled_when": {"required_groups": ["base.group_system"]},
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.policy.fail.closed"
        )

        rules = {row["backendIdentity"]: row for row in full["actionContract"]["actionRuleList"]}
        rule = rules["button:object:action_publish"]
        self.assertFalse(rule["allowed"])
        self.assertFalse(rule["enabled"])
        self.assertEqual(
            rule["permissionConstraints"]["clauses"][0]["requiredGroups"],
            ["base.group_system"],
        )
        statuses = {row["backendIdentity"]: row for row in full["statusContract"]["buttonStatus"]}
        status = statuses["button:object:action_publish"]
        self.assertFalse(status["visible"])
        self.assertNotEqual(status.get("reasonCode"), "OK")
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "ACTION_GROUP_ACCESS_DENIED")
        unresolved = rules["button:object:action_export"]
        self.assertTrue(unresolved["allowed"])
        self.assertTrue(unresolved["enabled"])
        unresolved_status = statuses["button:object:action_export"]
        self.assertFalse(unresolved_status["disabled"])

    def test_window_and_url_actions_use_stable_distinct_identity(self):
        source = {
            "model": "x.collection",
            "view_type": "tree",
            "fields": {},
            "business_actions": [
                {"key": "open_records", "label": "打开", "kind": "open", "action_id": 81, "payload": {"action_id": 81}},
                {"key": "open_help", "label": "帮助", "kind": "open", "payload": {"url": "https://example.invalid/help"}},
                {"key": "open_route", "label": "内部帮助", "kind": "open", "payload": {"route": "/help/product"}},
                {"key": "server_refresh", "label": "服务端刷新", "kind": "server", "payload": {"server_action_id": 91}},
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.target.identity"
        )

        identities = {row["backendIdentity"] for row in full["actionContract"]["actionRuleList"]}
        self.assertEqual(identities, {
            "window_action:81",
            "url:https://example.invalid/help",
            "route:/help/product",
            "server_action:91",
        })

    def test_model_bound_window_action_preserves_record_execution_identity(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {},
            "buttons": [{
                "key": "x.share_action",
                "label": "Share",
                "kind": "open",
                "payload": {
                    "action_id": 338,
                    "xml_id": "x.share_action",
                    "type": "action",
                    "context_raw": "{'dialog_size': 'medium'}",
                },
                "allowed": True,
                "enabled": True,
                "disabled": False,
                "entitlement_evaluated": True,
                "source_authority": {
                    "kind": "odoo_native_bound_action_projection",
                },
            }],
        }

        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.model.bound.window.action",
        )

        rule = next(
            row
            for row in contract["actionContract"]["actionRuleList"]
            if row["backendIdentity"] == "window_action:338"
        )
        self.assertEqual(rule["sourceChannel"], "bound_model_action")
        self.assertEqual(rule["intent"], "execute_button")
        self.assertEqual(rule["button"], {"name": "338", "type": "action"})
        self.assertEqual(rule["target"]["action_id"], 338)

    def test_window_action_xmlid_refs_do_not_collapse_without_numeric_id(self):
        source = {
            "model": "res.partner",
            "view_type": "form",
            "fields": {},
            "business_actions": [
                {"key": "open_partner", "kind": "open", "label": "Partner", "payload": {"ref": "base.action_partner_form"}},
                {"key": "open_project", "kind": "open", "label": "Project", "payload": {"xml_id": "project.open_view_project_all"}},
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.xmlid.identity"
        )
        rules = full["actionContract"]["actionRuleList"]
        self.assertEqual(len(rules), 2)
        self.assertEqual(
            {row["backendIdentity"] for row in rules},
            {
                "window_action_ref:base.action_partner_form",
                "window_action_ref:project.open_view_project_all",
            },
        )

    def test_generic_open_keys_remain_distinct_contract_actions_without_explicit_ref(self):
        source = {
            "model": "x.collection",
            "view_type": "tree",
            "fields": {},
            "business_actions": [
                {"key": "open_primary", "kind": "open", "label": "Primary"},
                {"key": "open_secondary", "kind": "open", "label": "Secondary"},
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.generic.open.identity"
        )

        rules = full["actionContract"]["actionRuleList"]
        self.assertEqual(len(rules), 2)
        self.assertEqual(len({row["backendIdentity"] for row in rules}), 2)
        self.assertTrue(all(row["backendIdentity"].startswith("contract_action:") for row in rules))

    def test_evaluated_entitlement_without_explicit_verdict_fails_closed(self):
        for constraint_key, constraint_value in (
            ("required_groups", ["base.group_system"]),
            ("required_user_id", 42),
        ):
            with self.subTest(constraint=constraint_key):
                source = {
                    "model": "x.document",
                    "view_type": "form",
                    "fields": {},
                    "business_actions": [{
                        "key": "review",
                        "kind": "object",
                        "label": "Review",
                        "payload": {"method": "action_review", "type": "object"},
                        constraint_key: constraint_value,
                        "entitlement_evaluated": True,
                    }],
                }

                full = assembler.assemble_unified_page_contract_v2(
                    source,
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.action.entitlement.no.verdict.{constraint_key}",
                )

                rule = full["actionContract"]["actionRuleList"][0]
                self.assertFalse(rule["allowed"])
                self.assertFalse(rule["enabled"])
                status = full["statusContract"]["buttonStatus"][0]
                self.assertTrue(status["disabled"])
                self.assertEqual(status["reasonCode"], "ACTION_PERMISSION_UNRESOLVED")

    def test_role_hint_is_advisory_and_does_not_create_permission_constraint(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {},
            "business_actions": [{
                "key": "submit",
                "kind": "object",
                "label": "Submit",
                "payload": {"method": "action_submit", "type": "object"},
                "required_role_key": "finance",
                "allowed": True,
                "enabled": True,
            }],
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.action.role.hint.advisory",
        )
        rule = full["actionContract"]["actionRuleList"][0]
        self.assertTrue(rule["allowed"])
        self.assertTrue(rule["enabled"])
        self.assertFalse(rule.get("permissionConstraints", {}).get("clauses"))

    def test_three_generic_page_samples_preserve_platform_boundaries(self):
        parser = _NativeTreeFormFixtureParser()
        policy_fields = {
            "company_id": {"name": "company_id", "type": "many2one"},
            "menu_id": {"name": "menu_id", "type": "many2one"},
            "role_group_ids": {"name": "role_group_ids", "type": "many2many", "relation": "res.groups"},
            "visible": {"name": "visible", "type": "boolean"},
            "active": {"name": "active", "type": "boolean"},
            "custom_label": {"name": "custom_label", "type": "char"},
            "effect_summary": {"name": "effect_summary", "type": "char"},
        }
        policy_form_arch = _native_view_fixture_arch(
            "addons/smart_core/views/ui_menu_config_policy_views.xml",
            "view_ui_menu_config_policy_form",
        )
        policy_tree_arch = _native_view_fixture_arch(
            "addons/smart_core/views/ui_menu_config_policy_views.xml",
            "view_ui_menu_config_policy_tree",
        )
        route_fields = {
            "active": {"name": "active", "type": "boolean"},
            "sequence": {"name": "sequence", "type": "integer"},
            "login": {"name": "login", "type": "char"},
            "target_db": {"name": "target_db", "type": "char"},
            "entry_kind": {"name": "entry_kind", "type": "selection"},
            "product_key": {"name": "product_key", "type": "char"},
            "label": {"name": "label", "type": "char"},
            "note": {"name": "note", "type": "text"},
        }
        route_form_arch = _native_view_fixture_arch(
            "addons/smart_core/views/platform_company_access_views.xml",
            "view_sc_login_route_form",
        )
        samples = [
            {
                "model": "ui.menu.config.policy",
                "view_type": "form",
                "fields": policy_fields,
                "views": {"form": parser._parse_form_view(policy_form_arch, policy_fields, "ui.menu.config.policy")},
                "expected": "第一步：选择要调整的菜单",
            },
            {
                "model": "sc.login.route",
                "view_type": "form",
                "fields": route_fields,
                "views": {"form": parser._parse_form_view(route_form_arch, route_fields, "sc.login.route")},
                "expected": "路由信息",
            },
            {
                "model": "ui.menu.config.policy",
                "view_type": "tree",
                "fields": policy_fields,
                "views": {"tree": parser._parse_tree_view(policy_tree_arch, policy_fields)},
                "expected": "menu_id",
            },
        ]

        for index, source in enumerate(samples):
            with self.subTest(model=source["model"]):
                full = assembler.assemble_unified_page_contract_v2(
                    source,
                    source_type="ui.contract",
                    client_type="web_pc",
                    request_id=f"test.generic.sample.{index}",
                )
                self.assertEqual(full["pageInfo"]["model"], source["model"])
                self.assertTrue(full["layoutContract"]["containerTree"])
                self.assertIn(source["expected"], str(full["layoutContract"]["containerTree"]))

    def test_production_tree_parser_row_object_action_consumes_method_and_groups_payload(self):
        parser = _NativeTreeFormFixtureParser()
        fields = {"name": {"name": "name", "type": "char", "string": "Name"}}
        parsed = parser._parse_tree_view(
            """
            <tree>
              <field name="name"/>
              <button name="action_review" string="Review" type="object" groups="base.group_system"/>
            </tree>
            """,
            fields,
        )
        source = {
            "model": "x.document",
            "view_type": "tree",
            "fields": fields,
            "views": {"tree": parsed},
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.tree.row.parser.payload"
        )

        rule = full["actionContract"]["actionRuleList"][0]
        self.assertEqual(
            rule["backendIdentity"],
            "native_button:object:action_review:/tree[1]/button[1]:1",
        )
        self.assertEqual(
            rule["permissionConstraints"]["clauses"][0]["requiredGroups"],
            ["base.group_system"],
        )
        self.assertFalse(rule["allowed"])
        self.assertFalse(rule["enabled"])
        status = full["statusContract"]["buttonStatus"][0]
        self.assertFalse(status["visible"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "ACTION_PERMISSION_UNRESOLVED")
        trace = rule["sourceTrace"][0]
        self.assertEqual(trace["sourceChannel"], "native_tree_row_action")
        self.assertIn("base.group_system", str(trace["permissionConstraints"]))

    def test_only_one_primary_is_effective_for_current_record_state(self):
        source = {
            "model": "x.approval",
            "view_type": "form",
            "record": {"state": "draft"},
            "fields": {"state": {"name": "state", "type": "selection"}},
            "business_actions": [
                {
                    "key": "submit",
                    "label": "提交",
                    "kind": "object",
                    "payload": {"method": "action_submit", "type": "object"},
                    "presentation": {"tier": "primary"},
                    "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "!=", "value": "draft"}}},
                },
                {
                    "key": "approve",
                    "label": "批准",
                    "kind": "object",
                    "payload": {"method": "action_approve", "type": "object"},
                    "presentation": {"tier": "primary"},
                    "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "!=", "value": "waiting"}}},
                },
                {
                    "key": "duplicate_draft_primary",
                    "label": "草稿主动作二",
                    "kind": "object",
                    "payload": {"method": "action_prepare", "type": "object"},
                    "presentation": {"tier": "primary"},
                    "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "!=", "value": "draft"}}},
                },
            ],
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.action.single.primary"
        )

        rules = full["actionContract"]["actionRuleList"]
        tiers = {row["backendIdentity"]: (row.get("presentation") or {}).get("tier") for row in rules}
        self.assertEqual(tiers["button:object:action_submit"], "primary")
        self.assertEqual(tiers["button:object:action_approve"], "primary")
        self.assertEqual(tiers["button:object:action_prepare"], "secondary")
        resolution = full["actionContract"]["primaryResolution"]
        self.assertEqual(resolution["winner"], "button:object:action_submit")

    def test_single_primary_prefers_declared_presentation_authority(self):
        contract = {
            "actionContract": {
                "actionRuleList": [
                    {
                        "actionId": "action.native",
                        "backendIdentity": "button:object:action_continue",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentationPriority": 100,
                        "presentation": {"tier": "primary"},
                    },
                    {
                        "actionId": "action.product",
                        "backendIdentity": "button:object:action_view_result",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentationPriority": 360,
                        "presentation": {"tier": "primary"},
                    },
                ]
            },
            "statusContract": {"buttonStatus": []},
            "dataContract": {"mainData": {}},
        }

        assembler._enforce_single_effective_primary_action(contract)

        tiers = {
            row["backendIdentity"]: row["presentation"]["tier"]
            for row in contract["actionContract"]["actionRuleList"]
        }
        self.assertEqual(tiers["button:object:action_continue"], "secondary")
        self.assertEqual(tiers["button:object:action_view_result"], "primary")
        self.assertEqual(
            contract["actionContract"]["primaryResolution"]["winner"],
            "button:object:action_view_result",
        )

    def test_single_primary_prefers_header_workflow_over_layout_tool_on_equal_authority(self):
        contract = {
            "actionContract": {
                "actionRuleList": [
                    {
                        "actionId": "action.import_lines",
                        "backendIdentity": "button:object:action_import_lines",
                        "sourceChannel": "native_form_layout_button",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentationPriority": 100,
                        "presentation": {"tier": "primary"},
                    },
                    {
                        "actionId": "action.submit",
                        "backendIdentity": "button:object:action_submit",
                        "sourceChannel": "native_form_header",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentationPriority": 100,
                        "presentation": {"tier": "primary"},
                    },
                ]
            },
            "statusContract": {"buttonStatus": []},
            "dataContract": {"mainData": {}},
        }

        assembler._enforce_single_effective_primary_action(contract)

        self.assertEqual(
            contract["actionContract"]["primaryResolution"]["winner"],
            "button:object:action_submit",
        )
        tiers = {
            row["backendIdentity"]: row["presentation"]["tier"]
            for row in contract["actionContract"]["actionRuleList"]
        }
        self.assertEqual(tiers["button:object:action_submit"], "primary")
        self.assertEqual(tiers["button:object:action_import_lines"], "secondary")

    def test_final_modifier_hydration_recomputes_status_and_primary_from_complete_record(self):
        contract = {
            "actionContract": {
                "actionRuleList": [
                    {
                        "actionId": "action.create_execution",
                        "actionKey": "create_execution",
                        "backendIdentity": "button:object:action_create_execution",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentation": {"tier": "primary"},
                    },
                    {
                        "actionId": "action.validate_tier",
                        "actionKey": "validate_tier",
                        "backendIdentity": "button:object:validate_tier",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentation": {"tier": "primary"},
                        "visible": {"attrs": {"invisible": {
                            "kind": "any",
                            "exprs": [
                                {"kind": "not", "expr": {"kind": "field_truthy", "field": "can_review"}},
                                {"kind": "field_compare", "field": "validation_status", "operator": "not in", "value": ["waiting", "pending"]},
                            ],
                        }}},
                    },
                    {
                        "actionId": "action.view_execution",
                        "actionKey": "view_execution",
                        "backendIdentity": "button:object:action_view_execution",
                        "allowed": True,
                        "enabled": True,
                        "disabled": False,
                        "presentation": {"tier": "primary"},
                        "visible": {"attrs": {"invisible": {
                            "kind": "not",
                            "expr": {"kind": "field_truthy", "field": "has_active_execution"},
                        }}},
                    },
                ],
            },
            "statusContract": {
                "buttonStatus": [
                    {"btnId": "btn.create_execution", "visible": True, "disabled": False},
                    {"btnId": "btn.validate_tier", "visible": True, "disabled": False},
                    {"btnId": "btn.view_execution", "visible": True, "disabled": False},
                ],
            },
            "dataContract": {
                "mainData": {
                    "can_review": False,
                    "validation_status": "validated",
                    "has_active_execution": False,
                },
            },
        }

        assembler.hydrate_final_action_modifier_status(contract)

        statuses = {
            row["btnId"]: row for row in contract["statusContract"]["buttonStatus"]
        }
        self.assertTrue(statuses["btn.create_execution"]["visible"])
        self.assertFalse(statuses["btn.validate_tier"]["visible"])
        self.assertFalse(statuses["btn.view_execution"]["visible"])
        effective_primary = [
            row for row in contract["actionContract"]["actionRuleList"]
            if (row.get("presentation") or {}).get("tier") == "primary"
            and statuses[f"btn.{row['actionKey']}"]["visible"]
            and not statuses[f"btn.{row['actionKey']}"]["disabled"]
        ]
        self.assertEqual(
            [row["backendIdentity"] for row in effective_primary],
            ["button:object:action_create_execution"],
        )

    def test_final_modifier_hydration_fails_closed_when_dependency_is_missing(self):
        contract = {
            "actionContract": {"actionRuleList": [{
                "actionId": "action.approve",
                "actionKey": "approve",
                "backendIdentity": "button:object:action_approve",
                "allowed": True,
                "enabled": True,
                "disabled": False,
                "presentation": {"tier": "primary"},
                "visible": {"attrs": {"invisible": {
                    "kind": "field_compare",
                    "field": "restricted_state",
                    "operator": "!=",
                    "value": "ready",
                }}},
            }]},
            "statusContract": {"buttonStatus": []},
            "dataContract": {"mainData": {}},
        }

        assembler.hydrate_final_action_modifier_status(contract)

        self.assertEqual(contract["statusContract"]["buttonStatus"], [{
            "btnId": "btn.approve",
            "visible": False,
            "disabled": True,
            "reasonCode": "ACTION_VISIBILITY_UNRESOLVED",
        }])
        self.assertNotIn("primaryResolution", contract["actionContract"])

    def test_final_modifier_hydration_restores_authorized_action_after_dependency_arrives(self):
        contract = {
            "actionContract": {"actionRuleList": [{
                "actionId": "action.submit",
                "actionKey": "submit",
                "backendIdentity": "button:object:action_submit",
                "allowed": False,
                "enabled": False,
                "disabled": True,
                "businessAvailable": False,
                "entitlementEvaluated": True,
                "sourceChannel": "native_form_header",
                "button": {"name": "action_submit", "type": "object"},
                "nativeIdentity": {"native_locator": "/form[1]/header[1]/button[1]"},
                "sourceTrace": [{
                    "entitlementEvaluated": True,
                    "authorizationAllowed": True,
                    "businessAvailable": False,
                }],
                "presentation": {"tier": "primary"},
                "visible": {"attrs": {"invisible": {
                    "kind": "field_compare",
                    "field": "state",
                    "operator": "not in",
                    "value": ["draft", "rejected"],
                }}},
            }]},
            "statusContract": {"buttonStatus": [{
                "btnId": "btn.submit",
                "visible": False,
                "disabled": True,
                "reasonCode": "ACTION_NOT_ALLOWED",
            }]},
            "dataContract": {"mainData": {"state": "draft"}},
        }

        assembler.hydrate_final_action_modifier_status(contract)

        action = contract["actionContract"]["actionRuleList"][0]
        status = contract["statusContract"]["buttonStatus"][0]
        self.assertTrue(action["businessAvailable"])
        self.assertTrue(action["allowed"])
        self.assertTrue(action["enabled"])
        self.assertFalse(action["disabled"])
        self.assertTrue(status["visible"])
        self.assertFalse(status["disabled"])
        self.assertNotIn("reasonCode", status)

    def test_final_modifier_hydration_records_entitlement_for_state_hidden_native_action(self):
        """A state-derived hide is not a permission denial.

        The native header object button was authorized by Odoo itself
        (allowed/enabled/disabled are all resolved), but its declared
        ``not project_id`` modifier is empty at contract-fetch time, so the
        state verdict hides it.  The status must stay fail-closed while the
        entitlement fact is recorded, otherwise the frontend
        ``explicitAuthority`` check can never re-evaluate the button against
        live form values.
        """

        def contract(extra):
            row = {
                "actionId": "action.action_project_borrow_company",
                "actionKey": "action_project_borrow_company",
                "backendIdentity": "native_button:object:action_project_borrow_company:/form[1]/header[1]/button[1]:1",
                "sourceChannel": "native_form_header",
                "button": {"name": "action_project_borrow_company", "type": "object"},
                "nativeIdentity": {"native_locator": "/form[1]/header[1]/button[1]"},
                "allowed": True,
                "enabled": True,
                "disabled": False,
                "presentation": {"tier": "primary"},
                "visible": {"attrs": {"invisible": {
                    "kind": "not",
                    "expr": {"kind": "field_truthy", "field": "project_id"},
                }}},
            }
            row.update(extra)
            return {
                "actionContract": {"actionRuleList": [row]},
                "statusContract": {"buttonStatus": [{
                    "btnId": "btn.action_project_borrow_company",
                    "visible": False,
                    "disabled": False,
                    "reasonCode": "ACTION_NOT_VISIBLE_IN_STATE",
                }]},
                "dataContract": {"mainData": {"project_id": False}},
            }

        hidden = contract({})
        assembler.hydrate_final_action_modifier_status(hidden)
        hidden_row = hidden["actionContract"]["actionRuleList"][0]
        hidden_status = hidden["statusContract"]["buttonStatus"][0]
        self.assertIs(hidden_status["visible"], False)
        self.assertIs(hidden_status["disabled"], False)
        self.assertEqual(hidden_status["reasonCode"], "ACTION_NOT_VISIBLE_IN_STATE")
        self.assertIs(hidden_row["entitlementEvaluated"], True)
        self.assertIs(hidden_row["allowed"], True)
        self.assertIs(hidden_row["enabled"], True)
        self.assertIs(hidden_row["disabled"], False)

        resolved = contract({})
        resolved["dataContract"]["mainData"]["project_id"] = 12
        assembler.hydrate_final_action_modifier_status(resolved)
        resolved_row = resolved["actionContract"]["actionRuleList"][0]
        resolved_status = resolved["statusContract"]["buttonStatus"][0]
        self.assertIs(resolved_status["visible"], True)
        self.assertNotIn("reasonCode", resolved_status)
        self.assertIs(resolved_row["entitlementEvaluated"], True)

        # A row without native header authority must not claim entitlement.
        unauthorized = contract({
            "sourceChannel": "contract_header",
            "button": {},
            "nativeIdentity": {},
        })
        unauthorized["actionContract"]["actionRuleList"][0].pop("entitlementEvaluated", None)
        assembler.hydrate_final_action_modifier_status(unauthorized)
        self.assertNotIn(
            "entitlementEvaluated",
            unauthorized["actionContract"]["actionRuleList"][0],
        )

    def test_final_modifier_hydration_does_not_override_runtime_business_unavailability(self):
        contract = {
            "actionContract": {"actionRuleList": [{
                "actionId": "action.payment_execution",
                "actionKey": "payment_execution",
                "sourceChannel": "runtime_business_action",
                "button": {"name": "action_create_payment_execution", "type": "object"},
                "allowed": False,
                "enabled": False,
                "disabled": True,
                "businessAvailable": False,
                "authorizationAllowed": True,
                "entitlementEvaluated": True,
                "visible": {"attrs": {"invisible": {"kind": "static", "value": False}}},
            }]},
            "statusContract": {"buttonStatus": []},
            "dataContract": {"mainData": {"state": "approved"}},
        }

        assembler.hydrate_final_action_modifier_status(contract)

        action = contract["actionContract"]["actionRuleList"][0]
        self.assertFalse(action["businessAvailable"])
        self.assertFalse(action["allowed"])
        self.assertFalse(action["enabled"])
        self.assertTrue(action["disabled"])

    def test_final_modifier_hydration_applies_runtime_business_authority_to_native_occurrence(self):
        contract = {
            "actionContract": {"actionRuleList": [
                {
                    "actionId": "action.native_submit",
                    "actionKey": "native_submit",
                    "backendIdentity": "native_button:object:action_submit:/form[1]/header[1]/button[1]:1",
                    "sourceChannel": "native_form_header",
                    "button": {"name": "action_submit", "type": "object"},
                    "nativeIdentity": {"native_locator": "/form[1]/header[1]/button[1]"},
                    "allowed": False,
                    "enabled": False,
                    "disabled": True,
                    "businessAvailable": False,
                    "authorizationAllowed": True,
                    "entitlementEvaluated": True,
                    "sourceTrace": [{
                        "entitlementEvaluated": True,
                        "authorizationAllowed": True,
                        "businessAvailable": False,
                    }],
                    "visible": {"attrs": {"invisible": {
                        "kind": "field_compare",
                        "field": "state",
                        "operator": "not in",
                        "value": ["draft", "rejected"],
                    }}},
                },
                {
                    "actionId": "action.business_submit",
                    "actionKey": "business_submit",
                    "backendIdentity": "button:object:action_submit",
                    "sourceChannel": "runtime_business_action",
                    "button": {"name": "action_submit", "type": "object"},
                    "allowed": False,
                    "enabled": False,
                    "disabled": True,
                    "businessAvailable": False,
                    "authorizationAllowed": True,
                    "entitlementEvaluated": True,
                    "actionSafety": {
                        "classification": "danger",
                        "requires_confirm": True,
                        "confirm_message": "确认提交？",
                    },
                    "refreshPolicy": {"on_success": ["scene_projection"], "mode": "reload_record"},
                },
            ]},
            "statusContract": {"buttonStatus": [{
                "btnId": "btn.native_submit",
                "backendIdentity": "native_button:object:action_submit:/form[1]/header[1]/button[1]:1",
                "visible": False,
                "disabled": True,
                "reasonCode": "ACTION_NOT_ALLOWED",
            }]},
            "dataContract": {"mainData": {"state": "draft"}},
        }

        assembler.hydrate_final_action_modifier_status(contract)

        native_action = contract["actionContract"]["actionRuleList"][0]
        native_status = contract["statusContract"]["buttonStatus"][0]
        self.assertTrue(native_status["visible"])
        self.assertTrue(native_status["disabled"])
        self.assertFalse(native_action["businessAvailable"])
        self.assertFalse(native_action["allowed"])
        self.assertFalse(native_action["enabled"])
        self.assertTrue(native_action["disabled"])
        self.assertEqual(native_action["actionSafety"]["confirm_message"], "确认提交？")
        self.assertEqual(native_action["refreshPolicy"]["mode"], "reload_record")

    def test_form_field_modifiers_are_attached_to_native_field_status(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {"location": {"name": "location", "type": "char"}},
                "views": {"form": {
                    "layout": [{"type": "sheet", "children": [
                        {"type": "field", "name": "location"},
                    ]}],
                    "field_modifiers": {"location": {"readonly": 1, "invisible": 1}},
                }},
                "record": {"location": "secret"},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.field.modifier",
        )

        status = next(
            row for row in contract["statusContract"]["widgetStatus"]
            if row["widgetId"] == "field.location"
        )
        self.assertFalse(status["visible"])
        self.assertTrue(status["readonly"])

    def test_onchange_draft_reaches_authorized_dependents_without_self_unlock(self):
        handlers = types.ModuleType("odoo.addons.smart_core.handlers")
        handlers.__path__ = [str(CORE_DIR.parent / "handlers")]
        sys.modules.setdefault("odoo.addons.smart_core.handlers", handlers)
        projection = _load_module(
            "odoo.addons.smart_core.handlers.ui_contract_v2_projection",
            CORE_DIR.parent / "handlers/ui_contract_v2_projection.py",
        )

        def widget(name, dependency=None):
            readonly = False if dependency is None else {
                "kind": "field_compare", "field": dependency, "operator": "!=", "value": "yes",
            }
            return {"type": "field", "name": name, "widgetId": f"field.{name}.occ.test",
                    "modifiers": {"readonly": readonly}}

        nodes = [widget("category"), widget("detail", "category"), widget("summary", "detail"),
                 widget("self_locked", "self_locked"), widget("computed"), widget("final", "computed")]
        contract = {
            "layoutContract": {"layoutType": "form", "containerTree": nodes},
            "statusContract": {"widgetStatus": [{"widgetId": node["widgetId"]} for node in nodes]},
            "dataContract": {"mainData": {"category": "no", "detail": "no", "self_locked": "no", "computed": "no"}},
        }
        assembler.hydrate_final_layout_modifier_status(contract)
        fields = {"detail", "summary", "self_locked", "final"}
        writes = {"category", "detail", "summary", "self_locked", "final"}
        draft = {"category": "yes", "detail": "yes", "self_locked": "yes", "computed": "yes"}
        states, accepted = projection.project_onchange_widget_status(contract, {}, fields, draft, writes)
        self.assertEqual(accepted, {"category", "detail"})
        self.assertEqual({key: rows[0]["auth"] for key, rows in states.items()},
                         {"detail": "edit", "summary": "edit", "self_locked": "read", "final": "read"})

        policy = {"field_policies": {"detail": {"readonly": True}}}
        states, accepted = projection.project_onchange_widget_status(contract, policy, fields, draft, writes)
        self.assertEqual(accepted, {"category"})
        self.assertEqual(states["summary"][0]["auth"], "read")

        states, accepted = projection.project_onchange_widget_status(
            contract, {}, fields, draft, writes, native_values={"computed": "yes"},
        )
        self.assertEqual(accepted, {"category", "detail"})
        self.assertEqual(states["final"][0]["auth"], "edit")
        self.assertEqual(contract["dataContract"]["mainData"]["computed"], "no")

    def test_onchange_draft_retracts_fields_revoked_by_an_admitted_controller(self):
        projection = sys.modules.get("odoo.addons.smart_core.handlers.ui_contract_v2_projection")
        if projection is None:
            handlers = types.ModuleType("odoo.addons.smart_core.handlers")
            handlers.__path__ = [str(CORE_DIR.parent / "handlers")]
            sys.modules.setdefault("odoo.addons.smart_core.handlers", handlers)
            projection = _load_module(
                "odoo.addons.smart_core.handlers.ui_contract_v2_projection",
                CORE_DIR.parent / "handlers/ui_contract_v2_projection.py",
            )
        fields = {"lock", "amount", "dependent"}
        closed = {"kind": "field_compare", "field": "lock", "operator": "==", "value": True}
        for modifier in ("invisible", "readonly"):
            nodes = [
                {"type": "field", "name": "lock", "widgetId": "field.lock.occ.test"},
                {"type": "field", "name": "amount", "widgetId": "field.amount.occ.test",
                 "modifiers": {modifier: closed}},
                {"type": "field", "name": "dependent", "widgetId": "field.dependent.occ.test",
                 "modifiers": {"readonly": {"kind": "field_compare", "field": "amount",
                                            "operator": "!=", "value": 20}}},
            ]
            for draft in ({"amount": 20, "lock": True, "dependent": 1},
                          {"dependent": 1, "lock": True, "amount": 20}):
                with self.subTest(modifier=modifier, draft=draft):
                    form = {
                        "layoutContract": {"layoutType": "form", "containerTree": nodes},
                        "statusContract": {"widgetStatus": [{"widgetId": n["widgetId"]} for n in nodes]},
                        "dataContract": {"mainData": {"lock": False, "amount": 10}},
                    }
                    assembler.hydrate_final_layout_modifier_status(form)
                    facts, admitted = projection.resolve_form_draft_facts(form, {}, draft, fields)
                    self.assertEqual(admitted, {"lock": True})
                    states, accepted = projection.project_onchange_widget_status(
                        form, {}, fields, draft, fields, {"amount": 20}, draft_facts=facts,
                    )
                    self.assertEqual(accepted, {"lock"})
                    self.assertEqual(states["dependent"][0]["auth"], "edit")
                    self.assertEqual(form["dataContract"]["mainData"]["amount"], 10)

    def test_payment_state_occurrences_cannot_govern_forged_create_or_edit_drafts(self):
        view_file = REPO_ROOT / "addons/smart_construction_core/views/core/payment_request_views.xml"
        form = ET.parse(view_file).find(".//record[@id='view_payment_request_form']/field[@name='arch']/form")
        self.assertIsNotNone(form)
        header_state = form.find("header/field[@name='state'][@widget='statusbar']")
        body_state = form.find("sheet/group/group/field[@name='state']")
        handlers = types.ModuleType("odoo.addons.smart_core.handlers")
        handlers.__path__ = [str(CORE_DIR.parent / "handlers")]
        sys.modules.setdefault("odoo.addons.smart_core.handlers", handlers)
        projection = _load_module(
            "odoo.addons.smart_core.handlers.ui_contract_v2_projection",
            CORE_DIR.parent / "handlers/ui_contract_v2_projection.py",
        )
        nodes = [
            {"type": "field", "name": "state", "widgetId": f"field.state.occ.{location}",
             "modifiers": {"readonly": field.get("readonly") == "1", "invisible": location == "body"}}
            for location, field in (("header", header_state), ("body", body_state))
        ]
        nodes.append({
            "type": "field", "name": "amount", "widgetId": "field.amount.occ.body",
            "modifiers": {"readonly": {
                "kind": "field_compare", "field": "state", "operator": "not in", "value": ["draft", "rejected"],
            }},
        })
        for profile, state in (("create", "draft"), ("edit", "rejected")):
            with self.subTest(profile=profile):
                contract = {
                    "layoutContract": {"layoutType": "form", "containerTree": nodes},
                    "statusContract": {"widgetStatus": [{"widgetId": node["widgetId"]} for node in nodes]},
                    "dataContract": {"mainData": {"state": state, "amount": 1}},
                }
                assembler.hydrate_final_layout_modifier_status(contract)
                fields = {"state", "amount"}
                baseline = projection.project_onchange_widget_status(contract, {}, fields, {"amount": 2}, fields)
                result = projection.project_onchange_widget_status(
                    contract, {}, fields, {"state": "approved", "amount": 2}, fields,
                )
                self.assertEqual(result, baseline)
                self.assertEqual(result[1], {"amount"})
                self.assertEqual(len(result[0]["state"]), 2)
                self.assertTrue(all(row["readonly"] for row in result[0]["state"]))
                self.assertFalse(result[0]["amount"][0]["readonly"])

    def test_onchange_patch_uses_authorized_occurrences_and_preserves_revocation(self):
        unlocked = {"widgetId": "field.description.occ.first", "visible": True, "readonly": False, "auth": "edit"}
        read_only = {"widgetId": "field.description.occ.second", "visible": True, "readonly": True, "auth": "read"}
        status = {"description": [unlocked, read_only], "undelivered": []}
        base = {"description": {"readonly": False}, "undelivered": {"readonly": False}}
        patch = assembler.assemble_unified_page_patch_v2({
            "modifiers_patch": base, "authorized_widget_status": status,
        })
        self.assertEqual(patch["statusPatch"]["widgetStatus"], [unlocked, read_only])

        patch = assembler.assemble_unified_page_patch_v2({
            "modifiers_patch": {"description": {"invisible": True, "readonly": True}},
            "authorized_widget_status": status,
        })
        for row in patch["statusPatch"]["widgetStatus"]:
            self.assertEqual((row["visible"], row["readonly"], row["auth"]), (False, True, "none"))
        self.assertEqual(unlocked["auth"], "edit")

        [legacy] = assembler.assemble_unified_page_patch_v2({
            "modifiers_patch": {"description": {"readonly": False, "auth": "edit"}},
        })["statusPatch"]["widgetStatus"]
        self.assertNotIn("auth", legacy)

    def test_form_field_occurrences_keep_distinct_identity_and_dynamic_status(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {
                    "state": {"name": "state", "type": "selection"},
                    "amount": {"name": "amount", "type": "float"},
                },
                "views": {"form": {"layout": [{"type": "sheet", "children": [
                    {"type": "field", "name": "amount", "native_locator": "form/sheet/field[name=amount][1]", "occurrence_index": 1, "source_position": 1,
                     "modifiers": {"invisible": {"kind": "field_compare", "field": "state", "operator": "=", "value": "draft"}, "readonly": {"kind": "field_compare", "field": "state", "operator": "=", "value": "draft"}, "required": False}},
                    {"type": "field", "name": "amount", "native_locator": "form/sheet/field[name=amount][2]", "occurrence_index": 2, "source_position": 2,
                     "modifiers": {"readonly": False, "required": {"kind": "field_compare", "field": "state", "operator": "=", "value": "draft"}}},
                ]}]}},
                "record": {"state": "draft", "amount": 10},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.field.occurrence.modifier",
        )

        nodes = contract["layoutContract"]["containerTree"][0]["children"]
        self.assertEqual(len({row["widgetId"] for row in nodes}), 2)
        self.assertEqual(
            [row["containerId"] for row in nodes],
            [row["widgetId"] for row in nodes],
        )
        self.assertEqual([row["type"] for row in nodes], ["field", "field"])
        self.assertTrue(all("containerType" not in row for row in nodes))
        statuses = {row["widgetId"]: row for row in contract["statusContract"]["widgetStatus"]}
        self.assertEqual(set(statuses), {row["widgetId"] for row in nodes})
        self.assertNotIn("field.amount", statuses)
        self.assertNotIn("field.state", statuses)
        first, second = (statuses[row["widgetId"]] for row in nodes)
        self.assertFalse(first["visible"])
        self.assertTrue(second["visible"])
        self.assertTrue(first["readonly"])
        self.assertFalse(first["required"])
        self.assertFalse(second["readonly"])
        self.assertTrue(second["required"])

    def test_unresolved_required_modifier_never_grants_edit_auth(self):
        for hidden in (False, True):
            with self.subTest(hidden=hidden):
                contract = {
                    "layoutContract": {"containerTree": [{
                        "type": "field", "name": "date_start", "widgetId": "field.date_start.occ.test",
                        "modifiers": {"invisible": hidden, "required": {"kind": "field_truthy", "field": "date"}},
                    }]},
                    "statusContract": {"widgetStatus": [{"widgetId": "field.date_start.occ.test"}]},
                    "dataContract": {"mainData": {}},
                }
                assembler.hydrate_final_layout_modifier_status(contract)
                status = contract["statusContract"]["widgetStatus"][0]
                self.assertTrue(status["disabled"])
                self.assertEqual(status["auth"], "none" if hidden else "read")
                contract["dataContract"]["mainData"]["date"] = False
                assembler.hydrate_final_layout_modifier_status(contract)
                self.assertFalse(status["disabled"])
                self.assertEqual(status["auth"], "none" if hidden else "edit")

    def test_final_layout_modifier_hydration_fails_closed_for_unknown_field_modifier(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "field", "name": "amount", "widgetId": "field.amount.occ.test",
                "modifiers": {"readonly": {"kind": "unsupported"}, "required": {"kind": "unsupported"}},
            }]},
            "statusContract": {
                "containerStatus": [],
                "widgetStatus": [{"widgetId": "field.amount.occ.test", "visible": True, "readonly": False, "required": False, "disabled": False}],
            },
            "dataContract": {"mainData": {"amount": 10}},
        }
        assembler.hydrate_final_layout_modifier_status(contract)
        status = contract["statusContract"]["widgetStatus"][0]
        self.assertTrue(status["readonly"])
        self.assertTrue(status["required"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "NATIVE_MODIFIER_UNRESOLVED")

    def test_final_layout_modifier_hydration_releases_resolved_fail_closed_status(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "field",
                "name": "workflow_state",
                "widgetId": "field.workflow_state.occ.test",
                "modifiers": {
                    "invisible": False,
                    "column_invisible": False,
                    "readonly": False,
                    "required": False,
                },
            }]},
            "statusContract": {
                "containerStatus": [],
                "widgetStatus": [{
                    "widgetId": "field.workflow_state.occ.test",
                    "visible": True,
                    "readonly": True,
                    "required": True,
                    "disabled": True,
                    "auth": "read",
                    "reasonCode": "NATIVE_MODIFIER_UNRESOLVED",
                }],
            },
            "dataContract": {"mainData": {"workflow_state": "draft"}},
        }

        assembler.hydrate_final_layout_modifier_status(contract)

        status = contract["statusContract"]["widgetStatus"][0]
        self.assertFalse(status["readonly"])
        self.assertFalse(status["required"])
        self.assertFalse(status["disabled"])
        self.assertEqual(status["auth"], "edit")
        self.assertNotIn("reasonCode", status)

    def test_final_layout_modifier_hydration_fails_closed_for_malformed_comparisons(self):
        for modifier in (
            {"kind": "field_compare", "field": "amount", "operator": "unsupported", "value": 10},
            {"kind": "field_compare", "field": "amount", "operator": ">", "value": "not-a-number"},
            {"kind": "static", "value": "false"},
        ):
            contract = {
                "layoutContract": {"containerTree": [{
                    "type": "field", "name": "amount", "widgetId": "field.amount.occ.test",
                    "modifiers": {"invisible": modifier, "readonly": modifier, "required": modifier},
                }]},
                "statusContract": {"containerStatus": [], "widgetStatus": [{
                    "widgetId": "field.amount.occ.test", "visible": True, "readonly": False,
                    "required": False, "disabled": False,
                }]},
                "dataContract": {"mainData": {"amount": 10}},
            }
            assembler.hydrate_final_layout_modifier_status(contract)
            status = contract["statusContract"]["widgetStatus"][0]
            self.assertFalse(status["visible"])
            self.assertTrue(status["readonly"])
            self.assertTrue(status["required"])
            self.assertTrue(status["disabled"])

    def test_native_form_layout_buttons_enter_canonical_action_authority(self):
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {"state": {"name": "state", "type": "selection"}},
                "views": {"form": {"layout": [{"type": "sheet", "children": [
                    {"type": "button", "name": "91", "action": {
                        "name": "91", "label": "Open Lines", "kind": "open", "intent": "open",
                        "payload": {"ref": "91", "type": "action"},
                    }},
                    {"type": "button", "name": "91", "action": {
                        "name": "91", "label": "Open Lines Again", "kind": "open", "intent": "open",
                        "payload": {"ref": "91", "type": "action"},
                    }},
                    {"type": "button", "name": "action_approve", "action": {
                        "name": "action_approve", "label": "Approve", "kind": "object", "intent": "execute",
                        "payload": {"method": "action_approve", "type": "object"},
                    }},
                ]}]}},
                "record": {"state": "ready"},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.layout.actions",
        )

        identities = {
            row["backendIdentity"]
            for row in contract["actionContract"]["actionRuleList"]
        }
        self.assertEqual(identities, {"window_action:91", "button:object:action_approve"})
        body_nodes = contract["layoutContract"]["containerTree"][0]["children"]
        self.assertEqual(len({node["containerId"] for node in body_nodes}), 3)
        self.assertEqual(
            [node["action"]["backendIdentity"] for node in body_nodes],
            ["window_action:91", "window_action:91", "button:object:action_approve"],
        )
        self.assertTrue(all(node["action"]["actionId"] for node in body_nodes))
        open_rule = next(row for row in contract["actionContract"]["actionRuleList"] if row["backendIdentity"] == "window_action:91")
        self.assertEqual(len(open_rule["sourceTrace"]), 2)
        self.assertEqual(
            {trace["sourceWidgetId"] for trace in open_rule["sourceTrace"]},
            {body_nodes[0]["containerId"], body_nodes[1]["containerId"]},
        )

    def test_native_layout_button_publishes_its_authority_verdict(self):
        """A declared native layout button must carry a consumable verdict.

        The button reaches the contract because the native view composition kept
        it for the acting user, so the projection owns its entitlement fact.
        Without ``allowed``/``enabled``/``disabled`` plus ``entitlementEvaluated``
        the consumer's declared-consistency gate can only drop the action and a
        button the native client renders disappears from the product surface.
        A node without native authority, or one that still declares a group
        restriction, stays unentitled instead of being authorized by
        assumption.
        """
        def layout_button(name, action_extra=None, level="body"):
            action = {
                "name": name,
                "label": name,
                "kind": "object",
                "intent": "execute",
                "level": level,
                "groups": [],
                "payload": {"method": name, "type": "object", "groups_xmlids": []},
                "visible": {"domain": [], "states": [], "attrs": {}},
            }
            action.update(action_extra or {})
            return {"type": "button", "name": name, "action": action}

        native_identity = {
            "authoritative": True,
            "canonical_region": "layout",
            "projection_region": "layout",
            "native_locator": "/form[1]/sheet[1]/div[1]/button[1]",
            "occurrence_index": 1,
            "name": "action_sc_submit",
            "type": "object",
        }
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {"state": {"name": "state", "type": "selection"}},
                "views": {"form": {"layout": [{"type": "sheet", "children": [
                    layout_button("action_sc_submit", {"native_identity": dict(native_identity)}),
                    layout_button("undeclared_occurrence"),
                    layout_button("grouped_button", {
                        "native_identity": dict(
                            native_identity,
                            name="grouped_button",
                            native_locator="/form[1]/sheet[1]/div[1]/button[3]",
                        ),
                        "payload": {
                            "method": "grouped_button", "type": "object",
                            "groups_xmlids": ["base.group_system"],
                        },
                    }),
                ]}]}},
                "record": {"state": "ready"},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.layout.button.authority",
        )

        rules = {
            row["actionKey"]: row
            for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceChannel") == "native_form_layout_button"
        }
        declared = rules["action_sc_submit"]
        self.assertIs(declared["entitlementEvaluated"], True)
        self.assertIs(declared["authorizationAllowed"], True)
        self.assertIs(declared["allowed"], True)
        self.assertIs(declared["enabled"], True)
        self.assertIs(declared["disabled"], False)

        # The consumer's declared-consistency gate consumes an action only when
        # entitlementEvaluated is True and allowed/enabled/disabled are all
        # booleans.  Neither a declared group restriction nor a node without
        # native authority may satisfy that condition by assumption, so the
        # projection must leave them unconsumable rather than inventing a
        # permission verdict.  Assert the gate's actual inputs, not whether an
        # optional key happens to be present.
        grouped = rules["grouped_button"]
        self.assertIsNot(grouped.get("entitlementEvaluated"), True)
        self.assertIsNot(grouped.get("allowed"), True)
        undeclared = rules["undeclared_occurrence"]
        self.assertIsNot(undeclared.get("entitlementEvaluated"), True)
        self.assertNotIsInstance(undeclared.get("allowed"), bool)
        self.assertNotIsInstance(undeclared.get("enabled"), bool)
        self.assertNotIsInstance(undeclared.get("disabled"), bool)

        # A declared deny owned by the declaration survives the projection.
        denied = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {"state": {"name": "state", "type": "selection"}},
                "views": {"form": {"layout": [{"type": "sheet", "children": [
                    layout_button("action_denied", {
                        "native_identity": dict(
                            native_identity,
                            name="action_denied",
                            native_locator="/form[1]/sheet[1]/div[1]/button[9]",
                        ),
                        "allowed": False,
                        "enabled": False,
                    }),
                ]}]}},
                "record": {"state": "ready"},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.layout.button.authority.deny",
        )
        denied_rule = next(
            row for row in denied["actionContract"]["actionRuleList"]
            if row.get("sourceChannel") == "native_form_layout_button"
        )
        self.assertIs(denied_rule["entitlementEvaluated"], True)
        self.assertIs(denied_rule["authorizationAllowed"], False)
        self.assertIs(denied_rule["allowed"], False)
        self.assertIs(denied_rule["disabled"], True)

    def test_native_layout_window_action_button_publishes_its_execution_shape(self):
        """A native ``<button type="action">`` must declare its executable shape.

        Odoo resolves ``type="action"`` on a form button to a window action and
        runs it against the current record.  The governed backend adapter for
        that construct is ``execute_button`` with ``button.type="action"``: it
        re-authorizes the requested action against this very contract rule and
        rejects the call unless the row's ``target`` names the same action
        reference.  Publishing the row with an empty ``button`` and intent
        ``ui.contract`` therefore promised a window action that no adapter could
        resolve: the consumer derived ``kind='open'``, found no authorized menu
        route for a button that is not a route at all, and dropped the row, so
        the renderer refused the whole form with
        ``CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING``.

        The fix belongs to the projection: the *declared native button type* is
        the authority for the execution shape, on every native form carrier.
        This test locks the consumable outcome (kind-resolving ``button.type``,
        matching action reference, unchanged backend identity) instead of any
        string occurrence.  An ``object`` button keeps its method shape, and a
        numeric ``object`` method is never re-typed as a window action.
        """
        def layout_button(name, action_extra=None):
            action = {
                "name": name,
                "label": name,
                "kind": "object",
                "intent": "execute",
                "level": "body",
                "groups": [],
                "payload": {"method": name, "type": "object", "groups_xmlids": []},
                "visible": {"domain": [], "states": [], "attrs": {}},
            }
            action.update(action_extra or {})
            return {"type": "button", "name": name, "action": action}

        def native_identity(name, button_type, locator):
            return {
                "authoritative": True,
                "canonical_region": "layout",
                "projection_region": "layout",
                "native_locator": locator,
                "occurrence_index": 1,
                "name": name,
                "type": button_type,
            }

        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "project.project",
                "view_type": "form",
                "fields": {"state": {"name": "state", "type": "selection"}},
                "views": {"form": {"layout": [{"type": "sheet", "children": [
                    layout_button("556", {
                        "kind": "open",
                        "intent": "open",
                        "native_identity": native_identity(
                            "556", "action", "/form[1]/sheet[1]/div[1]/button[1]"),
                        "payload": {
                            "method": None, "ref": "556", "url": "",
                            "confirm": "", "groups_xmlids": [], "type": "action",
                        },
                    }),
                    layout_button("action_view_my_tasks", {
                        "native_identity": native_identity(
                            "action_view_my_tasks", "object",
                            "/form[1]/sheet[1]/div[1]/button[2]"),
                    }),
                    layout_button("556", {
                        "native_identity": native_identity(
                            "556", "object", "/form[1]/sheet[1]/div[1]/button[3]"),
                    }),
                ]}]}},
                "record": {"state": "ready"},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.layout.window.action.button",
        )

        rules = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceChannel") == "native_form_layout_button"
        ]
        by_locator = {
            (row.get("nativeIdentity") or {}).get("native_locator"): row for row in rules
        }

        # The declared window-action button resolves to the governed
        # execute_button adapter: button.type is what derives kind='action', and
        # the action reference must equal the published button name, because the
        # adapter re-authorizes the request by comparing exactly those two.
        window_action = by_locator["/form[1]/sheet[1]/div[1]/button[1]"]
        self.assertEqual(window_action["intent"], "execute_button")
        self.assertEqual(window_action["button"], {"name": "556", "type": "action"})
        self.assertEqual(window_action["target"]["action_ref"], "556")
        self.assertEqual(
            window_action["button"]["name"],
            str(window_action["target"]["action_ref"]),
        )
        # The published identity is the native occurrence, and stays stable:
        # the layout node is bound to the rule by exactly this identity.
        self.assertEqual(
            window_action["backendIdentity"],
            "native_button:action:556:/form[1]/sheet[1]/div[1]/button[1]:1",
        )
        # The declared layout node and the action rule share one identity, so the
        # renderer and the adapter resolve the same declaration.
        nodes = []

        def collect(node):
            if isinstance(node, list):
                for item in node:
                    collect(item)
                return
            if not isinstance(node, dict):
                return
            if str(node.get("type") or node.get("kind")).lower() == "button":
                nodes.append(node)
                return
            for key in ("children", "pages", "tabs", "nodes", "items"):
                collect(node.get(key))

        collect(contract["layoutContract"]["containerTree"])
        bound = {
            (node.get("action") or {}).get("backendIdentity"): (node.get("action") or {})
            for node in nodes
        }
        self.assertIn(window_action["backendIdentity"], bound)
        self.assertEqual(
            bound[window_action["backendIdentity"]]["actionId"],
            window_action["actionId"],
        )

        # An object button keeps its declared method shape and intent.
        object_button = by_locator["/form[1]/sheet[1]/div[1]/button[2]"]
        self.assertEqual(object_button["intent"], "execute")
        self.assertEqual(
            object_button["button"],
            {"name": "action_view_my_tasks", "type": "object"},
        )

        # A numeric method name does not turn an object button into a window
        # action: the declared native type, not the name shape, is the authority.
        numeric_object = by_locator["/form[1]/sheet[1]/div[1]/button[3]"]
        self.assertEqual(numeric_object["intent"], "execute")
        self.assertEqual(numeric_object["button"], {"name": "556", "type": "object"})
        self.assertEqual(numeric_object["backendIdentity"],
                         "native_button:object:556:/form[1]/sheet[1]/div[1]/button[3]:1")

    def test_explicit_form_view_rejects_non_native_action_overlays(self):
        native_action = {
            "name": "action_native", "label": "Native", "kind": "object", "intent": "execute",
            "payload": {"method": "action_native", "type": "object"},
        }
        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {"name": {"name": "name", "type": "char"}},
                "views": {"form": {
                    "meta": {"projection_identity": {"source_view_id": 1700}},
                    "layout": [{"type": "sheet", "children": [
                        {"type": "button", "name": "action_native", "action": native_action},
                    ]}],
                }},
                "buttons": [{"name": "action_overlay", "kind": "object", "intent": "execute"}],
                "toolbar": {"footer": [{"name": "action_toolbar", "kind": "object", "intent": "execute"}]},
                "action_groups": [{"actions": [{"name": "action_grouped", "kind": "object", "intent": "execute"}]}],
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.explicit.native.actions",
        )

        identities = [row["backendIdentity"] for row in contract["actionContract"]["actionRuleList"]]
        self.assertEqual(identities, ["button:object:action_native"])

    def test_native_navigation_action_publishes_its_resolved_scene_target(self):
        class Action:
            id = 965
            _name = "ir.actions.act_window"
            res_model = "res.company"
            view_mode = "tree,form"

            def exists(self):
                return self

            def get_external_id(self):
                return {965: "smart_construction_core.action_sc_enterprise_company"}

        class ActionModel:
            def sudo(self):
                return self

            def browse(self, action_id):
                return Action() if action_id == 965 else None

        class Env:
            def __getitem__(self, model_name):
                if model_name == "ir.actions.act_window":
                    return ActionModel()
                if model_name == "res.company":
                    return type("CompanyModel", (), {"_fields": {}})()
                raise AssertionError(model_name)

            def ref(self, _xmlid, raise_if_not_found=False):
                del raise_if_not_found
                return None

        source = {
            "model": "res.company",
            "view_type": "form",
            "fields": {},
            "views": {"form": {"layout": [{"type": "sheet", "children": [{
                "type": "button",
                "name": "965",
                "action": {
                    "name": "965",
                    "label": "企业信息",
                    "kind": "open",
                    "intent": "open",
                    "native_identity": {
                        "authoritative": True,
                        "canonical_region": "layout",
                        "projection_region": "layout",
                        "native_locator": "/form[1]/sheet[1]/group[1]/button[1]",
                        "occurrence_index": 1,
                        "name": "965",
                        "type": "action",
                    },
                    "payload": {
                        "ref": "965",
                        "type": "action",
                        "groups_xmlids": [],
                    },
                },
            }]}]}},
            "record": {},
        }
        with mock.patch.object(
            assembler,
            "_extension_scene_maps",
            return_value={
                "action_xmlid_scene_map": {},
                "model_view_scene_map": {
                    ("res.company", "list"): "enterprise.company",
                    ("res.company", "form"): "enterprise.company",
                },
            },
        ):
            contract = assembler.assemble_unified_page_contract_v2(
                source,
                source_type="ui.contract",
                client_type="web_pc",
                request_id="test.native.navigation.target",
                node_actor_env=Env(),
            )
        rule = contract["actionContract"]["actionRuleList"][0]
        self.assertEqual(rule["executionScope"], "navigation")
        self.assertEqual(rule["target"]["action_id"], 965)
        self.assertEqual(rule["target"]["model"], "res.company")
        self.assertEqual(rule["target"]["view_modes"], ["tree", "form"])
        self.assertEqual(
            rule["target"]["entry_target"],
            {
                "type": "scene",
                "scene_key": "enterprise.company",
                "route": "/s/enterprise.company",
                "compatibility_refs": {
                    "action_id": 965,
                    "model": "res.company",
                    "view_modes": ["tree", "form"],
                },
            },
        )

    def test_native_server_action_button_publishes_context_execution_identity(self):
        class ServerAction:
            id = 7
            _name = "ir.actions.server"

            def exists(self):
                return self

            def get_external_id(self):
                return {7: "x_product.action_native_server"}

        class EmptyActionModel:
            def sudo(self):
                return self

            def browse(self, action_id):
                del action_id
                return type("MissingAction", (), {"exists": lambda self: False})()

        class ServerActionModel:
            def sudo(self):
                return self

            def browse(self, action_id):
                return ServerAction() if action_id == 7 else None

        class Env:
            def __getitem__(self, model_name):
                if model_name == "ir.actions.act_window":
                    return EmptyActionModel()
                if model_name == "ir.actions.server":
                    return ServerActionModel()
                if model_name == "x.document":
                    return type("DocumentModel", (), {"_fields": {}})()
                raise AssertionError(model_name)

            def ref(self, _xmlid, raise_if_not_found=False):
                del raise_if_not_found
                return None

        contract = assembler.assemble_unified_page_contract_v2(
            {
                "model": "x.document",
                "view_type": "form",
                "fields": {},
                "views": {"form": {"layout": [{"type": "sheet", "children": [{
                    "type": "button",
                    "name": "7",
                    "action": {
                        "name": "7",
                        "label": "服务端动作",
                        "kind": "open",
                        "intent": "open",
                        "native_identity": {
                            "authoritative": True,
                            "canonical_region": "layout",
                            "projection_region": "layout",
                            "native_locator": "/form[1]/sheet[1]/group[1]/button[1]",
                            "occurrence_index": 1,
                            "name": "7",
                            "type": "action",
                        },
                        "payload": {
                            "ref": "7",
                            "type": "action",
                            "groups_xmlids": [],
                        },
                    },
                }]}]}},
                "record": {},
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.native.server.action",
            node_actor_env=Env(),
        )
        rule = contract["actionContract"]["actionRuleList"][0]
        self.assertEqual(rule["executionScope"], "context")
        self.assertEqual(rule["intent"], "execute_button")
        self.assertEqual(
            rule["button"],
            {
                "name": "7",
                "type": "server_action",
                "server_action_id": 7,
                "xml_id": "x_product.action_native_server",
            },
        )
        self.assertEqual(rule["target"], {})

    def test_ambiguous_model_view_uses_exact_native_delegate_scene(self):
        class Action:
            id = 965

            def get_external_id(self):
                return {965: "smart_construction_core.action_sc_enterprise_company"}

        with mock.patch.object(
            assembler,
            "_extension_scene_maps",
            return_value={
                "action_xmlid_scene_map": {},
                "model_view_scene_map": {
                    ("res.company", "list"): "enterprise.company",
                    ("res.company", "form"): "enterprise.form",
                },
            },
        ), mock.patch.object(assembler, "resolve_scene_key", return_value=""):
            scene_key = assembler._resolve_native_action_scene_key(
                object(),
                action=Action(),
                action_id=965,
                model="res.company",
                view_modes=["tree", "form"],
            )
        self.assertEqual(
            scene_key,
            "entry.smart_construction_core.action_sc_enterprise_company",
            "ambiguous product mappings must not invent a scene; the exact action identity remains authoritative",
        )

    def test_final_layout_modifier_hydration_hides_native_ancestor_from_record(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "container",
                "containerId": "cost.present",
                "attributes": {"modifiers": {"invisible": {
                    "kind": "field_compare",
                    "field": "cost_count",
                    "operator": "==",
                    "value": 0,
                }}},
                "children": [{"type": "field", "name": "cost_count", "widgetId": "field.cost_count"}],
            }]},
            "statusContract": {
                "containerStatus": [{"containerId": "cost.present", "visible": True, "disabled": False}],
                "widgetStatus": [{"widgetId": "field.cost_count", "visible": True, "disabled": False}],
            },
            "dataContract": {"mainData": {"cost_count": 0}},
        }

        assembler.hydrate_final_layout_modifier_status(contract)

        self.assertFalse(contract["statusContract"]["containerStatus"][0]["visible"])
        self.assertEqual(
            contract["statusContract"]["containerStatus"][0]["reasonCode"],
            "NATIVE_MODIFIER_INVISIBLE",
        )

    def test_final_layout_modifier_hydration_fails_closed_when_dependency_missing(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "container",
                "containerId": "restricted",
                "attributes": {"modifiers": {"invisible": {
                    "kind": "field_truthy",
                    "field": "restricted",
                }}},
            }]},
            "statusContract": {
                "containerStatus": [{"containerId": "restricted", "visible": True, "disabled": False}],
                "widgetStatus": [],
            },
            "dataContract": {"mainData": {}},
        }

        assembler.hydrate_final_layout_modifier_status(contract)

        self.assertFalse(contract["statusContract"]["containerStatus"][0]["visible"])
        self.assertTrue(contract["statusContract"]["containerStatus"][0]["disabled"])
        self.assertEqual(
            contract["statusContract"]["containerStatus"][0]["reasonCode"],
            "NATIVE_MODIFIER_UNRESOLVED",
        )

    def test_entry_semantic_surface_layout_wins_while_native_modifiers_and_relations_survive(self):
        source = {
            "model": "x.business.document",
            "view_type": "form",
            "governance": {"view_orchestration": {"applied": True, "form_structure_authority": "entry_semantic_surface"}},
            "source_trace": {"view_orchestration": {"form_structure_authority": "entry_semantic_surface"}},
            "fields": {
                "name": {"name": "name", "type": "char", "required": True},
                "line_ids": {"name": "line_ids", "type": "one2many", "readonly": True},
            },
            "views": {"form": {"layout": [
                {"type": "group", "string": "业务主信息", "children": [{"type": "field", "name": "name", "required": True}]},
                {"type": "notebook", "string": "从属关系", "tabs": [{"type": "page", "string": "明细", "children": [{"type": "field", "name": "line_ids", "readonly": True}]}]},
            ]}},
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "slots": [{"slot": "primary_facts", "title": "分类模板", "groups": [{"name": "fallback", "title": "分类模板", "fieldRefs": ["name"]}]}],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc", request_id="test.semantic.surface.precedence"
        )

        tree = full["layoutContract"]["containerTree"]
        self.assertIn("业务主信息", str(tree))
        self.assertIn("从属关系", str(tree))
        self.assertIn("line_ids", str(tree))
        self.assertNotIn("分类模板", str(tree))
        statuses = {row["widgetId"]: row for row in full["statusContract"]["widgetStatus"]}
        self.assertTrue(statuses["field.name"]["required"])
        self.assertTrue(statuses["field.line_ids"]["readonly"])

    def test_runtime_form_governance_restores_semantic_authority_when_root_trace_is_absent(self):
        source = {
            "model": "x.business.document",
            "view_type": "form",
            "business_operation_profile": {
                "form_structure_governance": {
                    "form_structure_authority": "entry_semantic_surface",
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char"},
                "line_ids": {"name": "line_ids", "type": "one2many", "readonly": True},
            },
            "views": {"form": {"layout": [
                {"type": "group", "string": "产品主信息", "children": [{"type": "field", "name": "name"}]},
                {"type": "notebook", "string": "从属关系", "tabs": [{
                    "type": "page",
                    "string": "明细",
                    "children": [{"type": "field", "name": "line_ids", "readonly": True}],
                }]},
            ]}},
            "form_structure_contract": {
                "source": "ui.contract.v2.native_structure",
                "slots": [{
                    "slot": "legacy_group",
                    "title": "旧分类模板",
                    "groups": [{"name": "legacy_group", "title": "旧分类模板", "fieldRefs": ["name"]}],
                }],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.semantic.runtime.authority",
        )

        tree = full["layoutContract"]["containerTree"]
        self.assertIn("产品主信息", str(tree))
        self.assertIn("从属关系", str(tree))
        self.assertIn("line_ids", str(tree))
        self.assertNotIn("旧分类模板", str(tree))

    def test_data_source_and_formal_metadata_projection_carry_source_authority(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {"title": "项目"},
            "fields": {
                "name": {"name": "name", "type": "char", "string": "项目名称"},
            },
            "business_operation_profile": {
                "source": "test",
                "common_fields": ["name"],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.data.source.authority",
        )

        primary = full["dataContract"]["dataSource"]["primary"]
        self.assertEqual(primary["sourceAuthority"]["runtime_carrier"], "ui.contract.v2.dataContract.dataSource")
        self.assertTrue(primary["sourceAuthority"]["projection_only"])
        self.assertTrue(primary["sourceAuthority"]["no_business_fact_authority"])
        profile = full["dataContract"]["dataMeta"]["businessOperationProfile"]
        self.assertEqual(profile["sourceAuthority"]["runtime_carrier"], "ui.contract.v2.dataMeta.businessOperationProfile")
        self.assertTrue(profile["sourceAuthority"]["projection_only"])
        self.assertTrue(profile["sourceAuthority"]["no_business_fact_authority"])
        self.assertTrue(profile["sourceAuthority"]["formal_projection"])
        self.assertNotIn("legacyContractProjection", full["dataContract"]["dataMeta"])

    def test_form_capability_verdict_is_projected_without_frontend_recomputation(self):
        form_capabilities = {
            "can_create": True,
            "can_write": False,
            "can_delete": True,
            "can_duplicate": False,
            "modelRights": {"read": True, "write": True, "create": True, "unlink": True, "duplicate": True},
            "recordRights": {"read": True, "write": True, "create": True, "unlink": True, "duplicate": True},
            "viewCapabilities": {"read": True, "write": False, "create": True, "unlink": True, "duplicate": False},
            "entryCapabilities": {"read": True, "write": True, "create": True, "unlink": True, "duplicate": True},
            "effectiveRecordCapabilities": {"read": True, "write": False, "create": True, "unlink": True, "duplicate": False},
            "effectiveRenderProfile": "readonly",
        }
        source = {
            "model": "project.project",
            "view_type": "form",
            "record_id": 42,
            "fields": {"name": {"name": "name", "type": "char", "string": "项目名称"}},
            "views": {
                "form": {
                    "capabilities": form_capabilities,
                    "layout": [{"type": "sheet", "children": [{"type": "field", "name": "name"}]}],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.form.capability.verdict.projection",
        )

        status = full["statusContract"]["globalStatus"]
        for key in (
            "modelRights",
            "recordRights",
            "viewCapabilities",
            "entryCapabilities",
            "effectiveRecordCapabilities",
        ):
            self.assertEqual(status[key], form_capabilities[key])
        self.assertEqual(status["effectiveRenderProfile"], "readonly")
        self.assertNotIn("formCapabilities", full["dataContract"]["dataMeta"])

    def test_collection_create_intersects_entry_and_native_views(self):
        for view_type in ("tree", "list", "kanban", "pivot", "graph"):
            for context, form_create, list_create, model_create, expected in (
                ({}, True, True, True, True),
                ({"create": False}, True, True, True, False),
                ({"create": "false"}, True, True, True, False),
                ({"create": True, "no_create": True}, True, True, True, False),
                ({}, False, True, True, False),
                ({}, True, False, True, False),
                ({}, True, True, False, False),
            ):
                with self.subTest(view_type=view_type, context=context, form=form_create, collection=list_create, acl=model_create):
                    source = {
                        "model": "res.partner", "view_type": view_type, "context": context,
                        "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
                        "head": {"permissions": {"read": True, "write": True, "create": model_create, "unlink": True}},
                        "views": {
                            view_type: {"capabilities": {"can_create": list_create}, "columns": ["name"]},
                            "form": {"capabilities": {"can_create": form_create}},
                        },
                    }
                    original = deepcopy(source)
                    full = assembler.assemble_unified_page_contract_v2(source, source_type="ui.contract", client_type="web_pc", request_id="test.collection.create")
                    rights = full["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]
                    self.assertIs(rights["create"], expected)
                    self.assertIs(rights["read"], True)
                    self.assertIs(rights["write"], True)
                    self.assertEqual(source, original)

    def test_form_native_can_write_false_publishes_page_readonly(self):
        source = {
            "model": "res.partner",
            "view_type": "form",
            "record_id": 7,
            "render_profile": "edit",
            "context": {},
            "fields": {
                "name": {
                    "name": "name",
                    "type": "char",
                    "string": "Name",
                },
            },
            "head": {
                "permissions": {
                    "read": True,
                    "write": True,
                    "create": True,
                    "unlink": True,
                },
            },
            "views": {
                "form": {
                    "capabilities": {
                        "can_create": True,
                        "can_write": False,
                        "can_delete": True,
                    },
                    "layout": [],
                },
            },
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.form.native.edit.false",
        )
        status = full["statusContract"]["globalStatus"]
        self.assertIs(
            status["effectiveRecordCapabilities"]["write"],
            False,
        )
        self.assertEqual(status["effectiveRenderProfile"], "readonly")

    def test_form_native_create_false_without_record_is_a_readonly_launcher(self):
        source = {
            "model": "res.company",
            "view_type": "form",
            "render_profile": "create",
            "context": {"create": False, "no_create": True},
            "fields": {
                "name": {"name": "name", "type": "char", "string": "企业名称"},
            },
            "head": {
                "permissions": {
                    "read": True,
                    "write": True,
                    "create": False,
                    "unlink": False,
                },
            },
            "views": {
                "form": {
                    "capabilities": {
                        "can_create": False,
                        "can_write": False,
                        "can_delete": False,
                        "viewCapabilities": {
                            "read": True,
                            "write": False,
                            "create": False,
                            "unlink": False,
                            "duplicate": False,
                        },
                        "entryCapabilities": {
                            "read": True,
                            "write": False,
                            "create": False,
                            "unlink": False,
                            "duplicate": False,
                        },
                        "effectiveRecordCapabilities": {
                            "read": True,
                            "write": False,
                            "create": False,
                            "unlink": False,
                            "duplicate": False,
                        },
                        "effectiveRenderProfile": "create",
                    },
                    "layout": [],
                },
            },
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.form.native.create.false.launcher",
        )
        status = full["statusContract"]["globalStatus"]
        self.assertEqual(status["effectiveRenderProfile"], "readonly")
        self.assertTrue(status["pageVisible"])
        self.assertFalse(status["effectiveRecordCapabilities"]["create"])
        self.assertFalse(status["effectiveRecordCapabilities"]["write"])
        self.assertNotIn(
            "FORM_CREATE_NOT_ALLOWED",
            status.get("reasonCode", ""),
        )
        self.assertNotIn(
            "form.save",
            [row["actionId"] for row in full["actionContract"]["actionRuleList"]],
        )

    def test_collection_create_preserves_effective_verdict_and_tree_alias(self):
        source = {
            "model": "res.partner", "view_type": "list", "context": {"create": True},
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "views": {
                "tree": {"capabilities": {"can_create": False}, "columns": ["name"]},
                "form": {"capabilities": {"can_create": True, "effectiveRecordCapabilities": {
                    "read": True, "create": True, "write": False, "unlink": False, "duplicate": False,
                }}},
            },
        }
        for tree_create, context in ((False, {"create": True}), (True, {"no_create": True})):
            source["views"]["tree"]["capabilities"]["can_create"] = tree_create
            source["context"] = context
            full = assembler.assemble_unified_page_contract_v2(source, source_type="ui.contract", client_type="web_pc", request_id="test.collection.effective")
            self.assertEqual(full["statusContract"]["globalStatus"]["effectiveRecordCapabilities"], {
                "read": True, "create": False, "write": False, "unlink": False, "duplicate": False,
            })

    def test_collection_import_consumes_the_same_effective_create_verdict(self):
        def contract_for(create_allowed):
            return {
                "statusContract": {
                    "globalStatus": {
                        "effectiveRecordCapabilities": {
                            "read": True,
                            "write": True,
                            "create": create_allowed,
                            "unlink": False,
                        },
                    },
                },
                "actionContract": {
                    "surfacePolicies": {
                        "collection_capabilities": {
                            "enabled": True,
                            "actions": [
                                {
                                    "action": "export",
                                    "scope": "selection",
                                    "intent": "api.data",
                                    "available": True,
                                },
                                {
                                    "action": "import",
                                    "scope": "collection",
                                    "intent": "api.data.import",
                                    "available": True,
                                },
                            ],
                        },
                    },
                },
            }

        denied = contract_for(False)
        assembler.align_collection_import_with_effective_create(
            denied,
            denied["statusContract"]["globalStatus"]["effectiveRecordCapabilities"],
        )
        denied_capabilities = (
            denied["actionContract"]["surfacePolicies"]["collection_capabilities"]
        )
        self.assertEqual(
            [row["action"] for row in denied_capabilities["actions"]],
            ["export"],
        )
        self.assertIs(denied_capabilities["enabled"], True)
        self.assertIs(
            denied["statusContract"]["globalStatus"]
            ["effectiveRecordCapabilities"]["create"],
            False,
        )

        allowed = contract_for(True)
        assembler.align_collection_import_with_effective_create(
            allowed,
            allowed["statusContract"]["globalStatus"]["effectiveRecordCapabilities"],
        )
        allowed_capabilities = (
            allowed["actionContract"]["surfacePolicies"]["collection_capabilities"]
        )
        self.assertEqual(
            [row["action"] for row in allowed_capabilities["actions"]],
            ["export", "import"],
        )

    def test_collection_create_entry_action_projects_default_target_and_authorization(self):
        # The default direct-create target is authorized by the collection's own
        # effective create capability, never by a producer-side ACL guess.
        base = {
            "model": "res.partner", "context": {"create": True},
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "head": {"permissions": {"read": True, "write": True, "create": True, "unlink": True}},
            "views": {
                "tree": {"capabilities": {"can_create": True}, "columns": ["name"]},
                "form": {"capabilities": {"can_create": True}},
            },
            "collectionCreateEntry": {"kind": "record_create", "model": "res.partner", "label": "新建"},
        }
        for view_type in ("tree", "list", "kanban"):
            source = deepcopy(base)
            source["view_type"] = view_type
            with self.subTest(view_type=view_type):
                full = assembler.assemble_unified_page_contract_v2(
                    source, source_type="ui.contract", client_type="web_pc",
                    request_id="test.list.create.default",
                )
                rule = next(
                    row for row in full["actionContract"]["actionRuleList"]
                    if row["actionId"] == "action.list.create"
                )
                self.assertEqual(rule["target"], {"type": "record_create", "model": "res.partner"})
                self.assertIs(rule["allowed"], True)
                self.assertIs(rule["authorizationAllowed"], True)
                self.assertIs(rule["entitlementEvaluated"], True)

        denied_cases = (
            ("acl_denied", lambda s: s["head"]["permissions"].update({"create": False})),
            ("context_denied", lambda s: s.update({"context": {"create": False}})),
            ("no_create_denied", lambda s: s.update({"context": {"create": True, "no_create": True}})),
            ("view_denied", lambda s: s["views"]["tree"]["capabilities"].update({"can_create": False})),
        )
        tree_source = deepcopy(base)
        tree_source["view_type"] = "tree"
        for label, mutate in denied_cases:
            denied = deepcopy(tree_source)
            mutate(denied)
            with self.subTest(denied=label):
                full = assembler.assemble_unified_page_contract_v2(
                    denied, source_type="ui.contract", client_type="web_pc",
                    request_id="test.list.create.default.denied",
                )
                rule = next(
                    row for row in full["actionContract"]["actionRuleList"]
                    if row["actionId"] == "action.list.create"
                )
                self.assertEqual(rule["target"], {"type": "record_create", "model": "res.partner"})
                self.assertIs(rule["allowed"], False)
                self.assertIs(rule["authorizationAllowed"], False)
                self.assertIs(rule["entitlementEvaluated"], True)

    def test_collection_create_entry_action_projects_delegated_target_and_authorization(self):
        source = {
            "model": "project.project", "view_type": "tree", "context": {"create": False},
            "fields": {"name": {"name": "name", "type": "char", "string": "项目名称"}},
            "head": {"permissions": {"read": True, "write": True, "create": False, "unlink": True}},
            "views": {
                "tree": {"capabilities": {"can_create": False}, "columns": ["name"]},
                "form": {"capabilities": {"can_create": True}},
            },
            "collectionCreateEntry": {
                "kind": "action", "model": "project.project",
                "action_id": 339, "action_xmlid": "smart_construction_core.action_project_initiation",
                "menu_id": 501, "menu_xmlid": "smart_construction_core.menu_sc_project_initiation",
                "label": "项目立项",
                "authorizationAllowed": True, "entitlementEvaluated": True,
                "requiredGroups": ["smart_construction_core.group_sc_cap_project_user"],
            },
        }
        full = assembler.assemble_unified_page_contract_v2(
            source, source_type="ui.contract", client_type="web_pc",
            request_id="test.list.create.delegated",
        )
        rule = next(
            row for row in full["actionContract"]["actionRuleList"]
            if row["actionId"] == "action.list.create"
        )
        self.assertEqual(rule["target"]["type"], "action")
        self.assertEqual(rule["target"]["action_id"], 339)
        self.assertEqual(rule["target"]["action_xmlid"], "smart_construction_core.action_project_initiation")
        self.assertEqual(rule["target"]["menu_id"], 501)
        self.assertIs(rule["allowed"], True)
        self.assertIs(rule["authorizationAllowed"], True)
        self.assertIs(rule["entitlementEvaluated"], True)
        self.assertEqual(
            rule["permissionConstraints"]["clauses"][0]["requiredGroups"],
            ["smart_construction_core.group_sc_cap_project_user"],
        )

        for mutate in (
            {"authorizationAllowed": False},
            {"authorizationAllowed": True, "action_id": 0},
        ):
            denied = deepcopy(source)
            denied["collectionCreateEntry"].update(mutate)
            with self.subTest(delegated_denied=mutate):
                full = assembler.assemble_unified_page_contract_v2(
                    denied, source_type="ui.contract", client_type="web_pc",
                    request_id="test.list.create.delegated.denied",
                )
                rule = next(
                    row for row in full["actionContract"]["actionRuleList"]
                    if row["actionId"] == "action.list.create"
                )
                self.assertIs(rule["allowed"], False)
                if mutate.get("authorizationAllowed") is False:
                    self.assertIs(rule["authorizationAllowed"], False)
                if mutate.get("action_id") == 0:
                    self.assertEqual(rule["target"], {})

    def test_denied_create_is_explicitly_rejected_instead_of_rendered_readonly(self):
        denied = {"read": True, "write": False, "create": False, "unlink": False, "duplicate": False}
        source = {
            "model": "project.project",
            "view_type": "form",
            "render_profile": "create",
            "effective_render_profile": "create",
            "fields": {"name": {"name": "name", "type": "char", "string": "项目名称"}},
            "views": {
                "form": {
                    "capabilities": {
                        "modelRights": denied,
                        "recordRights": {"read": True, "write": False, "create": True, "unlink": False, "duplicate": False},
                        "viewCapabilities": {"read": True, "write": True, "create": True, "unlink": True, "duplicate": True},
                        "entryCapabilities": {"read": True, "write": True, "create": True, "unlink": True, "duplicate": True},
                        "effectiveRecordCapabilities": denied,
                        "effectiveRenderProfile": "create",
                    },
                    "layout": [{"type": "sheet", "children": [{"type": "field", "name": "name"}]}],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.denied.create.explicit.access.rejection",
        )

        status = full["statusContract"]["globalStatus"]
        self.assertEqual(status["effectiveRenderProfile"], "create")
        self.assertEqual(status["pageAuth"], "none")
        self.assertFalse(status["pageVisible"])
        self.assertEqual(status["reasonCode"], "FORM_CREATE_NOT_ALLOWED")
        self.assertNotIn("form.save", [row["actionId"] for row in full["actionContract"]["actionRuleList"]])

    def test_form_data_source_keeps_deep_form_fields(self):
        fields = {
            f"field_{index}": {
                "name": f"field_{index}",
                "type": "char",
                "string": f"字段{index}",
            }
            for index in range(70)
        }
        source = {
            "model": "construction.contract.income",
            "view_type": "form",
            "fields": fields,
            "record_id": 991,
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.form.deep.fields",
        )

        requested_fields = full["dataContract"]["dataSource"]["primary"]["params"]["fields"]
        self.assertIn("field_69", requested_fields)
        self.assertGreater(len(requested_fields), 40)

    def test_ui_contract_v2_readonly_form_page_auth_stays_read(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {
                "render_profile": "readonly",
                "permissions": {
                    "read": True,
                    "write": True,
                    "create": True,
                    "unlink": False,
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char", "readonly": False},
            },
            "record_id": 771,
            "render_profile": "readonly",
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.readonly.auth",
        )

        self.assertEqual(full["statusContract"]["globalStatus"]["pageAuth"], "read")

    def test_source_context_page_auth_uses_reconciled_readonly_profile(self):
        denied = {
            "read": True,
            "write": False,
            "create": False,
            "unlink": False,
            "duplicate": False,
        }
        source = {
            "model": "res.company",
            "view_type": "form",
            "render_profile": "create",
            "effective_render_profile": "create",
            "context": {"create": False},
            "head": {
                "render_profile": "create",
                "permissions": denied,
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "公司名称"},
            },
            "views": {
                "form": {
                    "capabilities": {
                        "modelRights": denied,
                        "recordRights": {
                            **denied,
                            "write": True,
                            "create": True,
                        },
                        "viewCapabilities": {
                            **denied,
                            "write": True,
                            "create": False,
                        },
                        "entryCapabilities": {
                            **denied,
                            "write": True,
                            "create": False,
                        },
                        "effectiveRecordCapabilities": denied,
                        "effectiveRenderProfile": "create",
                    },
                    "layout": [
                        {
                            "type": "sheet",
                            "children": [{"type": "field", "name": "name"}],
                        }
                    ],
                }
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.source-context.readonly.auth",
        )

        status = full["statusContract"]["globalStatus"]
        self.assertEqual(status["effectiveRenderProfile"], "readonly")
        self.assertEqual(status["pageAuth"], "read")
        self.assertTrue(status["pageVisible"])
        self.assertNotIn(
            "form.save",
            [row["actionId"] for row in full["actionContract"]["actionRuleList"]],
        )

    def _source_with_form_structure_summary(self, render_profile):
        return {
            "model": "tender.doc.purchase",
            "view_type": "form",
            "render_profile": render_profile,
            "head": {"render_profile": render_profile},
            "fields": {
                "invoice_no": {"name": "invoice_no", "type": "char", "string": "发票号/凭证号"},
                "amount": {"name": "amount", "type": "monetary", "string": "金额", "readonly": False},
                "bid_id": {"name": "bid_id", "type": "many2one", "string": "投标", "readonly": False},
                "receipt_partner_name": {"name": "receipt_partner_name", "type": "char", "string": "历史/快照收款单位", "readonly": True},
                "legacy_state": {"name": "legacy_state", "type": "char", "string": "历史状态", "readonly": True},
                "legacy_source_user": {"name": "legacy_source_user", "type": "char", "string": "历史录入人", "readonly": True},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "viewType": "form",
                "slots": [
                    {
                        "slot": "overview",
                        "title": "办理总览",
                        "fieldRefs": ["invoice_no", "amount"],
                    },
                    {
                        "slot": "primary_facts",
                        "title": "主业务事实",
                        "groups": [
                            {"name": "identity", "title": "申请信息", "fieldRefs": ["bid_id", "receipt_partner_name"]},
                        ],
                    },
                    {
                        "slot": "amount_progress",
                        "title": "金额与进度",
                        "groups": [
                            {"name": "amounts", "title": "金额信息", "fieldRefs": ["amount"]},
                        ],
                    },
                    {
                        "slot": "details_source",
                        "title": "明细与来源",
                        "groups": [
                            {
                                "name": "history_check",
                                "title": "历史核对信息",
                                "role": "history_check",
                                "fieldRefs": ["legacy_state", "legacy_source_user"],
                            },
                        ],
                    },
                ],
            },
        }

    def test_form_structure_create_does_not_rebuild_fallback_native_layout(self):
        full = assembler.assemble_unified_page_contract_v2(
            self._source_with_form_structure_summary("create"),
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.create.form.no.summary.first",
        )

        group = full["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(
            [node.get("name") for node in group.get("children", [])],
            ["invoice_no", "amount", "bid_id", "receipt_partner_name", "legacy_state", "legacy_source_user"],
        )
        self.assertNotIn("办理总览", str(full["layoutContract"]["containerTree"]))

    def test_form_structure_readonly_does_not_infer_summary_or_notebook(self):
        full = assembler.assemble_unified_page_contract_v2(
            self._source_with_form_structure_summary("readonly"),
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.readonly.form.summary.first",
        )

        tree = full["layoutContract"]["containerTree"]
        group = tree[0]["children"][0]
        self.assertEqual(
            [node.get("name") for node in group.get("children", [])],
            ["invoice_no", "amount", "bid_id", "receipt_partner_name", "legacy_state", "legacy_source_user"],
        )
        self.assertNotIn("notebook", [node.get("type") for node in tree])

    def test_ui_contract_v2_preserves_tree_column_optional_hide(self):
        source = {
            "model": "hr.department",
            "view_type": "tree",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "部门名称"},
                "create_uid": {"name": "create_uid", "type": "many2one", "string": "创建人"},
                "create_date": {"name": "create_date", "type": "datetime", "string": "创建日期"},
            },
            "views": {
                "tree": {
                    "columns": ["name", "create_uid", "create_date"],
                    "columns_schema": [
                        {"name": "name", "string": "部门名称", "type": "char"},
                        {
                            "name": "create_uid",
                            "string": "创建人",
                            "type": "many2one",
                            "optional": "hide",
                        },
                        {
                            "name": "create_date",
                            "string": "创建日期",
                            "type": "datetime",
                            "optional": "hide",
                        },
                    ],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.tree.optional.hide",
        )

        widgets = [
            widget
            for container in full["layoutContract"]["containerTree"]
            for widget in container["widgetList"]
        ]
        by_field = {widget["fieldCode"]: widget for widget in widgets}
        self.assertEqual(by_field["create_uid"]["componentConfig"]["optional"], "hide")
        self.assertEqual(by_field["create_date"]["componentConfig"]["optional"], "hide")
        status = {row["widgetId"]: row for row in full["statusContract"]["widgetStatus"]}
        self.assertTrue(status[by_field["create_uid"]["widgetId"]]["visible"])
        self.assertTrue(status[by_field["create_date"]["widgetId"]]["visible"])

    def test_ui_contract_v2_preserves_tree_column_value_semantics(self):
        source = {
            "model": "tender.doc.purchase",
            "view_type": "tree",
            "fields": {
                "visible_amount": {
                    "name": "visible_amount",
                    "type": "char",
                    "string": "金额",
                },
            },
            "views": {
                "tree": {
                    "columns": ["visible_amount"],
                    "columns_schema": [{
                        "name": "visible_amount",
                        "string": "金额",
                        "type": "char",
                        "display_field": "visible_amount",
                        "value_field": "amount",
                        "aggregation_field": "amount",
                        "data_type": "monetary",
                        "currency_field": "currency_id",
                        "aggregate": "sum",
                        "aggregate_label": "报名费合计",
                        "sort_field": "amount",
                        "filter_field": "amount",
                        "export_field": "amount",
                    }],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.tree.value.semantics",
        )

        widget = full["layoutContract"]["containerTree"][0]["widgetList"][0]
        config = widget["componentConfig"]
        self.assertEqual(config["display_field"], "visible_amount")
        self.assertEqual(config["value_field"], "amount")
        self.assertEqual(config["aggregation_field"], "amount")
        self.assertEqual(config["data_type"], "monetary")
        self.assertEqual(config["currency_field"], "currency_id")
        self.assertEqual(config["aggregate"], "sum")
        self.assertEqual(config["sort_field"], "amount")
        self.assertEqual(config["filter_field"], "amount")
        self.assertEqual(config["export_field"], "amount")

    def test_ui_contract_v2_preserves_tree_selection_options(self):
        source = {
            "model": "project.project",
            "view_type": "tree",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "operation_strategy": {
                    "name": "operation_strategy",
                    "type": "selection",
                    "string": "经营方式",
                    "selection": [["direct", "公司直营"], ["joint", "联营项目"]],
                },
                "lifecycle_state": {
                    "name": "lifecycle_state",
                    "type": "selection",
                    "string": "项目状态",
                    "selection": [["draft", "草稿"], ["in_progress", "在建"]],
                },
            },
            "views": {
                "tree": {
                    "columns": ["name", "operation_strategy", "lifecycle_state"],
                    "columns_schema": [
                        {"name": "name", "string": "名称", "type": "char"},
                        {"name": "operation_strategy", "string": "经营方式", "type": "selection"},
                        {"name": "lifecycle_state", "string": "项目状态", "type": "selection"},
                    ],
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.tree.selection.options",
        )

        widgets = [
            widget
            for container in full["layoutContract"]["containerTree"]
            for widget in container["widgetList"]
        ]
        by_field = {widget["fieldCode"]: widget for widget in widgets}
        self.assertEqual(
            by_field["operation_strategy"]["componentConfig"]["selection"],
            [["direct", "公司直营"], ["joint", "联营项目"]],
        )
        self.assertEqual(
            by_field["lifecycle_state"]["componentConfig"]["selection"],
            [["draft", "草稿"], ["in_progress", "在建"]],
        )

    def test_web_pc_drops_source_compat_when_not_requested(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.no.compat",
        )
        trimmed = client.trim_unified_page_contract_v2(
            full,
            client_type="web_pc",
            delivery_profile="full",
        )
        self.assertNotIn("compat", trimmed["meta"])

    def test_web_pc_prunes_widget_status_without_delivered_widget(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
            },
        }
        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.status.reference.integrity",
        )
        full["statusContract"]["widgetStatus"].append({
            "widgetId": "field.off_view_model_field",
            "visible": True,
            "readonly": False,
            "required": False,
            "disabled": False,
            "auth": "edit",
        })
        occurrence_widget_id = "field.name.occ.test"
        full["layoutContract"]["containerTree"][0]["pages"] = [{
            "containerId": "page.test",
            "containerType": "page",
            "type": "page",
            "children": [{
                "containerId": occurrence_widget_id,
                "containerType": "field",
                "type": "field",
                "name": "name",
                "widgetId": occurrence_widget_id,
                "children": [],
                "widgetList": [],
            }],
            "widgetList": [],
        }]
        full["statusContract"]["widgetStatus"].append({
            "widgetId": occurrence_widget_id,
            "visible": True,
            "readonly": False,
            "required": False,
            "disabled": False,
            "auth": "edit",
        })

        trimmed = client.trim_unified_page_contract_v2(
            full,
            client_type="web_pc",
            delivery_profile="full",
        )

        delivered_widget_ids = set(client._collect_widget_ids(trimmed["layoutContract"]["containerTree"]))
        status_widget_ids = {
            row["widgetId"] for row in trimmed["statusContract"]["widgetStatus"]
        }
        self.assertEqual(status_widget_ids, delivered_widget_ids)
        self.assertNotIn("field.off_view_model_field", status_widget_ids)
        self.assertIn(occurrence_widget_id, status_widget_ids)

    def test_ui_contract_v2_preserves_native_form_layout_tree(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "header",
                            "name": "project_header",
                            "children": [
                                {
                                    "type": "button",
                                    "name": "action_submit",
                                    "label": "提交",
                                    "buttonType": "object",
                                }
                            ],
                        },
                        {
                            "type": "sheet",
                            "name": "project_sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "project_core",
                                    "string": "基础信息",
                                    "children": [
                                        {"type": "field", "name": "name"},
                                        {"type": "field", "name": "manager_id", "fieldInfo": {"label": "项目经理"}},
                                    ],
                                },
                                {
                                    "type": "div",
                                    "name": "project_risk_alert",
                                    "class": "native-business-note",
                                    "modifiers": {"invisible": [["risk_note", "=", False]]},
                                    "children": [{"type": "field", "name": "risk_note"}],
                                },
                                {
                                    "type": "notebook",
                                    "name": "project_tabs",
                                    "tabs": [
                                        {
                                            "type": "page",
                                            "name": "settings_page",
                                            "string": "设置",
                                            "children": [
                                                {
                                                    "type": "group",
                                                    "name": "settings_group",
                                                    "children": [
                                                        {"type": "field", "name": "company_id"},
                                                        {"type": "field", "name": "task_ids"},
                                                    ],
                                                }
                                            ],
                                        }
                                    ],
                                },
                            ],
                        },
                        {"type": "attachment", "name": "project_attachments", "children": []},
                        {"type": "chatter", "name": "project_chatter", "children": []},
                    ]
                }
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "manager_id": {"name": "manager_id", "type": "many2one", "string": "项目经理"},
                "company_id": {"name": "company_id", "type": "many2one", "string": "公司"},
                "risk_note": {"name": "risk_note", "type": "char", "string": "风险说明"},
                "task_ids": {"name": "task_ids", "type": "one2many", "string": "任务"},
            },
        }

        legacy_feedback = deepcopy(source)
        legacy_feedback["views"]["form"]["layout"][1]["children"][1]["class"] = "alert alert-warning"
        # 解析不改变原生语义：div.alert 是布局节点，应原样组合进契约，
        # 反馈呈现交给前端按 sc_ui_usage="interaction" 处理。
        feedback_contract = assembler.assemble_unified_page_contract_v2(
            legacy_feedback, source_type="ui.contract", client_type="web_pc",
            request_id="test.native.feedback.composed",
        )
        feedback_div = feedback_contract["layoutContract"]["containerTree"][1]["children"][1]
        self.assertEqual(feedback_div["type"], "div")
        self.assertEqual(feedback_div["class"], "alert alert-warning")

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.native.form.tree",
        )

        tree = full["layoutContract"]["containerTree"]
        self.assertEqual([node["type"] for node in tree], ["header", "sheet", "attachment", "chatter"])
        self.assertEqual(tree[0]["title"], "")
        self.assertEqual(tree[1]["title"], "")
        self.assertEqual(tree[1]["children"][0]["type"], "group")
        self.assertEqual(tree[1]["children"][0]["title"], "基础信息")
        self.assertEqual(tree[1]["children"][1]["title"], "")
        self.assertEqual(tree[1]["children"][1]["type"], "div")
        self.assertEqual(tree[1]["children"][1]["modifiers"], {"invisible": [["risk_note", "=", False]]})
        self.assertEqual(tree[1]["children"][2]["type"], "notebook")
        self.assertEqual(tree[1]["children"][2]["children"][0]["type"], "page")
        core_group = tree[1]["children"][0]
        self.assertEqual([node["name"] for node in core_group["children"]], ["name", "manager_id"])
        self.assertEqual([widget["fieldCode"] for widget in core_group["widgetList"]], ["name", "manager_id"])
        page_group = tree[1]["children"][2]["children"][0]["children"][0]
        self.assertEqual([node["name"] for node in page_group["children"]], ["company_id", "task_ids"])
        self.assertEqual(page_group["children"][0]["fieldInfo"]["label"], "公司")
        self.assertEqual(page_group["children"][1]["fieldInfo"]["type"], "one2many")

    def test_form_structure_contract_annotates_without_rebuilding_native_layout(self):
        source = {
            "model": "construction.contract.income",
            "view_type": "form",
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "header",
                            "name": "contract_header",
                            "children": [{"type": "button", "name": "action_confirm", "label": "提交"}],
                        },
                        {
                            "type": "sheet",
                            "name": "native_sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "native_group",
                                    "attributes": {
                                        "data-sc-anchor": "contract-identity",
                                        "data-sc-form-structure-group": "identity",
                                    },
                                    "children": [{"type": "field", "name": "name"}],
                                },
                                {
                                    "type": "group",
                                    "name": "native_unbound_group",
                                    "attributes": {"data-sc-anchor": "contract-unbound"},
                                    "children": [{"type": "field", "name": "subject"}],
                                },
                            ],
                        },
                        {
                            "type": "group",
                            "name": "hidden_native_group",
                            "children": [
                                {
                                    "type": "field",
                                    "name": "hidden_internal_note",
                                    "invisible": True,
                                    "modifiers": {"invisible": True},
                                }
                            ],
                        },
                    ]
                }
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "编号"},
                "subject": {"name": "subject", "type": "char", "string": "标题"},
                "project_id": {"name": "project_id", "type": "many2one", "string": "项目"},
                "visible_contract_amount": {"name": "visible_contract_amount", "type": "monetary", "string": "合同金额"},
                "line_ids": {"name": "line_ids", "type": "one2many", "string": "明细"},
                "hidden_internal_note": {"name": "hidden_internal_note", "type": "char", "string": "隐藏内部说明"},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "mode": "business_task_form",
                "presentationMode": "task",
                "navigation": {"title": "业务办理"},
                "fieldRoles": {
                    "name": {"role": "identity", "slot": "primary_facts", "group": "identity"},
                    "subject": {"role": "identity", "slot": "primary_facts", "group": "identity"},
                    "line_ids": {"role": "detail", "slot": "details_source", "group": "details"},
                },
                "slots": [
                    {
                        "slot": "overview",
                        "title": "办理总览",
                        "readonly": True,
                        "fieldRefs": ["subject", "project_id", "visible_contract_amount"],
                    },
                    {
                        "slot": "primary_facts",
                        "title": "主业务事实",
                        "groups": [
                            {"name": "identity", "title": "业务识别", "fieldRefs": ["name", "subject"]},
                            {"name": "other_facts", "title": "其他事实", "fieldRefs": ["hidden_internal_note"]},
                        ],
                    },
                    {
                        "slot": "details_source",
                        "title": "明细与来源",
                        "groups": [
                            {"name": "details", "title": "业务明细", "fieldRefs": ["line_ids"]},
                        ],
                    },
                ],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.structure",
        )

        self.assertEqual(full["formStructureContract"]["source"], "ui.contract.v2.form_structure_contract")
        tree = full["layoutContract"]["containerTree"]
        self.assertEqual([node["type"] for node in tree], ["header", "sheet", "group"])
        self.assertEqual(tree[1]["name"], "native_sheet")
        native_name = tree[1]["children"][0]["children"][0]
        self.assertEqual(native_name["name"], "name")
        self.assertEqual(native_name["formStructureRole"]["role"], "context")
        self.assertEqual(
            tree[1]["children"][0]["formStructureRole"],
            {"role": "context", "slot": "primary_facts", "group": "identity"},
        )
        self.assertNotIn("formStructureRole", tree[1]["children"][1])
        self.assertEqual(tree[2]["name"], "hidden_native_group")
        self.assertNotIn("formStructureRole", tree[2])
        self.assertEqual(tree[2]["children"][0]["name"], "hidden_internal_note")
        self.assertNotIn("visible_contract_amount", str(tree))
        self.assertNotIn("line_ids", str(tree))
        self.assertNotIn("business_orchestrated_sheet", str(tree))

    def test_readonly_form_structure_does_not_manufacture_subordinate_notebook(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "render_profile": "readonly",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "编号"},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "mode": "business_task_form",
                "presentationMode": "task",
                "navigation": {"title": "关联信息"},
                "slots": [
                    {
                        "slot": "primary_facts",
                        "title": "业务事实",
                        "groups": [
                            {"name": "identity", "title": "业务识别", "fieldRefs": ["name"]},
                        ],
                    },
                ],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.readonly.subordinate.notebook",
        )

        self.assertNotIn("notebook", str(full["layoutContract"]["containerTree"]))
        self.assertIn("name", str(full["layoutContract"]["containerTree"]))

    def test_governed_form_layout_overlay_takes_precedence_over_form_structure(self):
        source = {
            "model": "res.partner",
            "view_type": "form",
            "governance": {
                "view_orchestration": {
                    "applied": True,
                    "form_layout_overlay": True,
                }
            },
            "source_trace": {
                "view_orchestration": {
                    "form_layout_overlay": True,
                    "business_config_contracts": [{"id": 261, "name": "partner customer preference"}],
                }
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "name": "sc_custom_partner_form_sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "sc_custom_partner_flat_fields",
                                    "columns": 3,
                                    "children": [
                                        {"type": "field", "name": "name", "label": "客户名称"},
                                        {"type": "field", "name": "company_type", "label": "客户类型"},
                                        {"type": "field", "name": "vat", "label": "统一社会信用代码"},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "company_type": {"name": "company_type", "type": "selection", "string": "客户类型"},
                "vat": {"name": "vat", "type": "char", "string": "税号"},
                "category_id": {"name": "category_id", "type": "many2many", "string": "标签"},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "mode": "business_task_form",
                "presentationMode": "task",
                "fieldRoles": {
                    "category_id": {"role": "identity", "slot": "primary_facts", "group": "identity"},
                    "name": {"role": "identity", "slot": "primary_facts", "group": "identity"},
                },
                "slots": [
                    {
                        "slot": "primary_facts",
                        "title": "主业务事实",
                        "groups": [
                            {"name": "identity", "title": "业务识别", "fieldRefs": ["category_id", "name"]},
                        ],
                    },
                ],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.layout.overlay.precedence",
        )

        self.assertEqual(full["formStructureContract"]["source"], "ui.contract.v2.form_structure_contract")
        group = full["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(group["name"], "sc_custom_partner_flat_fields")
        self.assertEqual(group["columns"], 3)
        self.assertEqual(
            [node["name"] for node in group["children"]],
            ["name", "company_type", "vat"],
        )

    def test_form_structure_contract_preserves_configured_group_columns(self):
        source = {
            "model": "res.partner",
            "view_type": "form",
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "native_group",
                                    "cols": 2,
                                    "children": [
                                        {"type": "field", "name": "name"},
                                        {"type": "field", "name": "company_type"},
                                        {"type": "field", "name": "vat"},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "company_type": {"name": "company_type", "type": "selection", "string": "客户类型"},
                "vat": {"name": "vat", "type": "char", "string": "税号"},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "mode": "business_task_form",
                "presentationMode": "task",
                "slots": [
                    {
                        "slot": "configured_form",
                        "title": "表单字段",
                        "groups": [
                            {
                                "name": "configured_group_1",
                                "title": "基础信息",
                                "cols": 3,
                                "fieldRefs": ["name", "company_type", "vat"],
                            },
                        ],
                    },
                ],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.structure.configured.columns",
        )

        group = full["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(group["name"], "native_group")
        self.assertEqual(group["cols"], 2)
        self.assertNotIn("attributes", group)

    def test_form_structure_columns_apply_to_governed_form_layout(self):
        source = {
            "model": "res.partner",
            "view_type": "form",
            "governance": {
                "view_orchestration": {
                    "applied": True,
                    "form_layout_overlay": True,
                }
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "configured_business_fields",
                                    "string": "业务配置字段",
                                    "columns": 3,
                                    "children": [
                                        {"type": "field", "name": "name"},
                                        {"type": "field", "name": "company_type"},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "company_type": {"name": "company_type", "type": "selection", "string": "客户类型"},
            },
            "form_structure_contract": {
                "source": "ui.contract.v2.form_structure_contract",
                "mode": "business_task_form",
                "presentationMode": "task",
                "columns": 2,
                "slots": [
                    {
                        "slot": "configured_form",
                        "title": "表单字段",
                        "groups": [
                            {
                                "name": "configured_group_1",
                                "title": "业务配置字段",
                                "fieldRefs": ["name", "company_type"],
                            },
                        ],
                    },
                ],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.form.structure.columns.overlay",
        )

        group = full["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(group["label"], "业务配置字段")
        self.assertNotIn("cols", group)
        self.assertEqual(group["columns"], 3)
        self.assertNotIn("attributes", group)

    def test_ui_contract_v2_preserves_relation_entry_search_dialog(self):
        search_dialog = {
            "columns": [
                {"name": "display_name", "label": "名称", "type": "char"},
                {"name": "phone", "label": "电话", "type": "char"},
            ],
            "read_fields": ["id", "display_name", "phone"],
            "order": "display_name asc",
            "limit": 120,
            "source": "relation_target_native_view",
        }
        source = {
            "model": "project.project",
            "view_type": "form",
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "name": "project_sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "name": "project_core",
                                    "children": [{"type": "field", "name": "partner_id"}],
                                }
                            ],
                        }
                    ]
                }
            },
            "fields": {
                "partner_id": {
                    "name": "partner_id",
                    "type": "many2one",
                    "string": "客户",
                    "relation": "res.partner",
                    "relation_entry": {
                        "model": "res.partner",
                        "can_read": True,
                        "can_create": True,
                        "create_mode": "page",
                        "search_dialog": search_dialog,
                    },
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.relation.search.dialog",
        )

        field_node = full["layoutContract"]["containerTree"][0]["children"][0]["children"][0]
        self.assertEqual(
            field_node["fieldInfo"]["relation_entry"]["search_dialog"]["source"],
            "relation_target_native_view",
        )
        self.assertEqual(
            field_node["componentConfig"]["relationEntry"]["search_dialog"]["columns"][1]["name"],
            "phone",
        )
        widget = full["layoutContract"]["containerTree"][0]["children"][0]["widgetList"][0]
        self.assertEqual(
            widget["componentConfig"]["relationEntry"]["search_dialog"]["read_fields"],
            ["id", "display_name", "phone"],
        )

    def test_ui_contract_v2_uses_button_badge_display_label(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "record": {
                "tender_count": 0,
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "name": "project_sheet",
                            "children": [
                                {
                                    "type": "button",
                                    "name": "564",
                                    "label": "投标管理",
                                    "buttonType": "action",
                                    "action": {
                                        "name": "564",
                                        "label": "投标管理",
                                        "kind": "open",
                                        "level": "smart",
                                        "selection": "none",
                                        "intent": "open",
                                        "payload": {
                                            "ref": "564",
                                            "type": "action",
                                        },
                                        "badge": {
                                            "kind": "statinfo",
                                            "field": "tender_count",
                                            "label": "投标",
                                        },
                                    },
                                },
                            ],
                        },
                    ]
                }
            },
            "fields": {
                "tender_count": {"name": "tender_count", "type": "integer", "string": "投标"},
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.button.badge.label",
        )

        button = full["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(button["label"], "投标管理")
        self.assertEqual(button["displayLabel"], "0投标")
        self.assertEqual(button["action"]["displayLabel"], "0投标")

    def test_ui_contract_v2_preserves_search_filters_and_group_by(self):
        source = {
            "model": "project.project",
            "view_type": "tree",
            "views": {
                "tree": {
                    "fields": ["name", "manager_id", "lifecycle_state"],
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char"},
                "manager_id": {"name": "manager_id", "type": "many2one", "relation": "res.users"},
                "lifecycle_state": {"name": "lifecycle_state", "type": "selection"},
            },
            "search": {
                "default_sort": "write_date desc",
                "filters": [
                    {"key": "filter_my_projects", "label": "我的项目", "domain_raw": "[('manager_id', '=', uid)]"},
                ],
                "saved_filters": [
                    {
                        "id": 7,
                        "name": "用户收藏",
                        "domain": [],
                        "context": {},
                        "owner": 16,
                        "is_shared": False,
                    },
                ],
                "group_by": [
                    {
                        "key": "group_manager",
                        "label": "按项目经理",
                        "field": "manager_id",
                        "context_raw": "{'group_by': 'manager_id'}",
                    },
                ],
                "fields": [{"field": "name", "label": "名称"}],
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.search.contract",
        )

        self.assertEqual(full["searchContract"]["filters"][0]["key"], "filter_my_projects")
        self.assertEqual(full["searchContract"]["saved_filters"][0]["name"], "用户收藏")
        self.assertEqual(full["searchContract"]["group_by"][0]["field"], "manager_id")
        self.assertEqual(full["searchContract"]["default_sort"], "write_date desc")
        self.assertNotIn("search", full["dataContract"])

    def test_primary_order_uses_effective_collection_view_before_model_search_default(self):
        source = {
            "model": "project.project",
            "view_type": "tree",
            "views": {
                "tree": {
                    "fields": ["name"],
                    "default_order": "sequence asc, id asc",
                },
            },
            "fields": {
                "name": {"name": "name", "type": "char", "string": "Name"},
            },
            "search": {
                "fields": [{"field": "name", "label": "Name"}],
                "defaults": {"limit": 20, "order": "write_date desc"},
                "default_order": "write_date desc",
                "default_sort": "write_date desc",
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.search.effective-order",
        )

        primary_order = full["dataContract"]["dataSource"]["primary"]["params"]["order"]
        self.assertEqual(primary_order, "sequence asc, id asc")
        self.assertEqual(full["searchContract"]["defaults"]["order"], primary_order)
        self.assertEqual(full["searchContract"]["default_order"], primary_order)
        self.assertEqual(full["searchContract"]["default_sort"], primary_order)

        source["order"] = "name desc"
        explicit = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.search.explicit-order",
        )
        self.assertEqual(
            explicit["dataContract"]["dataSource"]["primary"]["params"]["order"],
            "name desc",
        )
        self.assertEqual(explicit["searchContract"]["defaults"]["order"], "name desc")

    def test_intake_autosave_policy_is_preserved_only_for_valid_create_input(self):
        policy = {
            "schemaVersion": "intake_autosave_policy.v1",
            "policyVersion": 1,
            "enabled": True,
            "appliesTo": ["create"],
            "scope": "project_intake_standard",
            "storage": {
                "kind": "browser_local_storage",
                "keyPrefix": "sc:intake:autosave",
                "payloadVersion": 1,
            },
            "retention": {"seconds": 86400, "basis": "last_valid_input"},
            "recovery": {
                "strategy": "prompt_restore_or_discard",
                "actions": ["restore", "discard"],
            },
            "identity": {
                "requiredScopes": [
                    "tenant", "user", "company", "menu", "action",
                    "form_view", "entry_scope", "form_instance",
                ],
            },
            "fields": [{
                "name": "name",
                "label": "项目名称",
                "type": "char",
                "relation": "",
                "inputKind": "text",
                "required": True,
                "readonly": False,
                "allowEmpty": True,
                "source": "effective_create_form",
                "constraints": {},
            }],
            "coverage": {
                "fields": True,
                "attachments": False,
                "binary": False,
                "unsavedChildRecords": False,
                "workflowState": False,
                "serverDefaults": False,
            },
        }
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {"render_profile": "create"},
            "fields": {"name": {"name": "name", "type": "char", "string": "项目名称"}},
            "views": {"form": {"layout": [{"type": "field", "name": "name"}], "autosave": policy}},
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.intake.autosave.valid-create",
        )

        self.assertEqual(full["runtimeContract"]["intakeAutosave"], policy)
        source["head"]["render_profile"] = "edit"
        with self.assertRaisesRegex(ValueError, "non-create"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="ui.contract",
                client_type="web_pc",
                request_id="test.intake.autosave.edit",
            )

    def test_enabled_intake_autosave_requires_a_complete_policy(self):
        source = {
            "model": "project.project",
            "view_type": "form",
            "head": {"render_profile": "create"},
            "fields": {"name": {"name": "name", "type": "char"}},
            "views": {
                "form": {
                    "layout": [{"type": "field", "name": "name"}],
                    "autosave": {"enabled": True},
                },
            },
        }

        with self.assertRaisesRegex(ValueError, "intakeAutosave policy missing"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="ui.contract",
                client_type="web_pc",
                request_id="test.intake.autosave.incomplete",
            )

    def test_search_native_identity_is_canonicalized_at_v2_boundary(self):
        source = {
            "model": "project.project",
            "view_type": "tree",
            "fields": {
                "name": {"name": "name", "type": "char", "string": "Name"},
            },
            "search": {
                "native_identity": {
                    "model": "project.project",
                    "action_id": 590,
                    "view_id": 1508,
                    "view_xmlid": "smart_construction_core.view_project_project_search_sc_business",
                    "authority": "action_search_view",
                    "source_locator": "ir.actions.act_window.search_view_id",
                },
            },
        }

        full = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="ui.contract",
            client_type="web_pc",
            request_id="test.web.search.native-identity",
        )

        self.assertEqual(
            full["searchContract"]["nativeIdentity"],
            {
                "model": "project.project",
                "actionId": 590,
                "viewId": 1508,
                "viewXmlId": "smart_construction_core.view_project_project_search_sc_business",
                "authority": "action_search_view",
                "sourceLocator": "ir.actions.act_window.search_view_id",
            },
        )

    def test_activity_projection_requires_complete_native_carrier(self):
        occurrence = {
            "tag": "activity", "native_locator": "activity", "occurrence_index": 1,
            "source_position": 0, "attributes": {"string": "Activities"}, "text": "", "tail": "",
        }
        templates = {
            "tag": "templates", "native_locator": "activity/templates", "occurrence_index": 1,
            "source_position": 1, "attributes": {}, "text": "", "tail": "",
        }
        field = {
            "name": "x_subject", "label": "Subject", "native_locator": "activity/templates/field[name=x_subject]",
            "occurrence_index": 1, "source_position": 2, "attributes": {"name": "x_subject", "t-name": "activity-box"},
            "text": "", "tail": "", "field_type": "char",
        }
        source = {
            "model": "x.activity", "view_type": "activity", "fields": {"x_subject": {"type": "char"}},
            "views": {"activity": {"activity": {
                "activity_type_slots": {}, "deadline_slots": {}, "assignee_slots": {},
                "field_occurrences": [field], "native_attrs": occurrence["attributes"],
                "node_occurrences": [occurrence, templates, {**field, "tag": "field"}],
                "template": {"native_locator": "activity/templates", "occurrence_index": 1,
                             "names": ["activity-box"], "nodes": [{"tag": "field", **field, "children": []}]},
                "template_qweb": "<templates/>", "actions": [],
            }}},
        }
        full = assembler.assemble_unified_page_contract_v2(source, source_type="ui.contract")
        self.assertEqual(full["layoutContract"]["activityProfile"]["actionCount"], 0)
        broken = dict(source)
        broken["views"] = {"activity": {"activity": {**source["views"]["activity"]["activity"], "field_occurrences": {}}}}
        with self.assertRaisesRegex(ValueError, "field_occurrences"):
            assembler.assemble_unified_page_contract_v2(broken, source_type="ui.contract")
        mismatched = dict(source)
        bad_template = {**source["views"]["activity"]["activity"]["template"]}
        bad_template["nodes"] = [{**bad_template["nodes"][0], "source_position": 9}]
        mismatched["views"] = {"activity": {"activity": {
            **source["views"]["activity"]["activity"], "template": bad_template,
        }}}
        with self.assertRaisesRegex(ValueError, "template occurrence evidence mismatch"):
            assembler.assemble_unified_page_contract_v2(mismatched, source_type="ui.contract")
        button = {
            "tag": "button", "native_locator": "activity/button[name=open_item]", "occurrence_index": 1,
            "source_position": 3, "attributes": {"type": "object", "name": "open_item"}, "text": "", "tail": "",
        }
        omitted_action = dict(source)
        omitted_action["views"] = {"activity": {"activity": {
            **source["views"]["activity"]["activity"],
            "node_occurrences": [*source["views"]["activity"]["activity"]["node_occurrences"], button],
        }}}
        with self.assertRaisesRegex(ValueError, "action occurrence parity mismatch"):
            assembler.assemble_unified_page_contract_v2(omitted_action, source_type="ui.contract")

    def test_analysis_projection_requires_authoritative_named_semantics(self):
        for view_type, native_analysis in (
            ("pivot", {
                "measures": [{"name": "amount", "label": "Amount", "fieldType": "monetary"}],
                "dimensions": [{"name": "date", "label": "Date", "fieldType": "date", "axis": "col"}],
                "defaults": {"expanded": False},
            }),
            ("graph", {
                "measures": [{"name": "amount", "label": "Amount", "fieldType": "monetary"}],
                "dimensions": [{"name": "state", "label": "状态", "fieldType": "selection", "selection": [["draft", "草稿"]]}],
                "type_default": "line",
            }),
        ):
            with self.subTest(view_type=view_type):
                source = {
                    "model": "x.analysis",
                    "view_type": view_type,
                    "fields": {"amount": {"type": "float"}, "date": {"type": "date"}},
                    "views": {view_type: {view_type: native_analysis}},
                }
                full = assembler.assemble_unified_page_contract_v2(source, source_type="ui.contract")
                profile = full["layoutContract"][f"{view_type}Profile"]
                self.assertEqual(profile["measures"], native_analysis["measures"])
                self.assertEqual(profile["dimensions"], native_analysis["dimensions"])
                self.assertEqual(
                    profile["sourceAuthority"]["runtime_carrier"],
                    f"ui.contract.v2.layoutContract.{view_type}Profile",
                )
                if view_type == "pivot":
                    self.assertEqual(profile["defaults"], native_analysis["defaults"])
                else:
                    self.assertEqual(profile["typeDefault"], "line")

                for measures in (native_analysis["measures"], []):
                    total = deepcopy(source)
                    total["views"][view_type][view_type].update(dimensions=[], measures=measures)
                    total_profile = assembler.assemble_unified_page_contract_v2(
                        total, source_type="ui.contract",
                    )["layoutContract"][f"{view_type}Profile"]
                    self.assertEqual(total_profile["dimensions"], [])
                    self.assertEqual(total_profile["measures"], measures)

                invalid_dimensions = (None, {}, [{"name": "state", "label": "状态", "fieldType": "selection"}],
                                      [{"name": "state", "label": "", "fieldType": "char"}])
                for dimensions in invalid_dimensions:
                    broken = deepcopy(source)
                    broken["views"][view_type][view_type]["dimensions"] = dimensions
                    with self.assertRaisesRegex(ValueError, f"native {view_type} dimensions"):
                        assembler.assemble_unified_page_contract_v2(broken, source_type="ui.contract")

    def test_native_form_projection_requires_explicit_authority_and_resolved_layout(self):
        source = {
            "model": "x.document",
            "view_type": "form",
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "views": {"form": {"layout": [{
                "type": "field", "name": "name",
                "native_locator": "form/field[name=name]",
                "occurrence_index": 1, "source_position": 0,
            }]}},
            "nativeFormProjection": {
                "schemaVersion": "2.0",
                "model": "x.document",
                "viewType": "form",
                "fieldDescriptors": {"name": {"name": "name", "type": "char", "string": "Name"}},
                "layout": [{
                    "type": "field", "name": "name",
                    "native_locator": "form/field[name=name]",
                    "occurrence_index": 1, "source_position": 0,
                }],
                "capabilities": {},
                "subviews": {},
                "headerButtons": [],
                "sourceAuthority": {
                    "kind": "native_form_projection",
                    "authorities": ["ir.ui.view", "ir.model.fields", "ir.model.access", "ir.rule"],
                    "projectionOnly": True,
                    "noBusinessFactAuthority": True,
                    "runtimeCarrier": "app_config_engine.page_assembler.form",
                },
            },
        }
        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="native_form_projection",
        )
        self.assertEqual(contract["meta"]["sourceType"], "native_form_projection")

        source["nativeFormProjection"]["page"] = {"formViewId": 731}
        projected = assembler.assemble_unified_page_contract_v2(source, source_type="native_form_projection")
        self.assertEqual(projected["dataContract"]["dataMeta"]["sourceContext"]["formViewId"], 731)

        camel_identity = deepcopy(source)
        camel_field = camel_identity["nativeFormProjection"]["layout"][0]
        camel_field["nativeLocator"] = camel_field.pop("native_locator")
        camel_field["occurrenceIndex"] = camel_field.pop("occurrence_index")
        camel_field["sourcePosition"] = camel_field.pop("source_position")
        camel_contract = assembler.assemble_unified_page_contract_v2(
            camel_identity,
            source_type="native_form_projection",
        )
        self.assertEqual(camel_contract["meta"]["sourceType"], "native_form_projection")

        invalid_position = deepcopy(camel_identity)
        invalid_position["nativeFormProjection"]["layout"][0]["sourcePosition"] = -1
        with self.assertRaisesRegex(ValueError, "source_position is invalid"):
            assembler.assemble_unified_page_contract_v2(
                invalid_position,
                source_type="native_form_projection",
            )

        missing_authority = deepcopy(source)
        missing_authority["nativeFormProjection"] = {}
        with self.assertRaisesRegex(ValueError, "schemaVersion"):
            assembler.assemble_unified_page_contract_v2(
                missing_authority,
                source_type="native_form_projection",
            )

        missing_layout = deepcopy(source)
        missing_layout["nativeFormProjection"].pop("layout")
        with self.assertRaisesRegex(ValueError, "resolved layout"):
            assembler.assemble_unified_page_contract_v2(
                missing_layout,
                source_type="native_form_projection",
            )

    def test_native_form_projection_owns_canonical_graph_without_copying_aliases(self):
        source = self._native_form_projection_source()
        source_before = deepcopy(source)
        contract = assembler.assemble_unified_page_contract_v2(
            source,
            source_type="native_form_projection",
        )
        self.assertEqual(source, source_before)

        contract_before = deepcopy(contract)
        source["nativeFormProjection"]["layout"][0]["string"] = "source-only change"
        source["nativeFormProjection"]["fieldDescriptors"]["name"]["string"] = "source-only field"
        source["views"]["form"]["layout"][0]["name"] = "source-only-name"
        self.assertEqual(contract, contract_before)

        contract["layoutContract"]["containerTree"][0]["name"] = "contract-only change"
        self.assertEqual(source["nativeFormProjection"]["layout"][0]["name"], "name")
        self.assertEqual(source["views"]["form"]["layout"][0]["name"], "source-only-name")

    @staticmethod
    def _native_form_projection_source():
        return {
            "model": "x.document",
            "view_type": "form",
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "views": {"form": {"layout": [{
                "type": "field", "name": "name",
                "native_locator": "form/field[name=name]",
                "occurrence_index": 1, "source_position": 0,
            }]}},
            "nativeFormProjection": {
                "schemaVersion": "2.0",
                "model": "x.document",
                "viewType": "form",
                "fieldDescriptors": {"name": {"name": "name", "type": "char", "string": "Name"}},
                "layout": [{
                    "type": "field", "name": "name",
                    "native_locator": "form/field[name=name]",
                    "occurrence_index": 1, "source_position": 0,
                }],
                "capabilities": {},
                "subviews": {},
                "headerButtons": [],
                "sourceAuthority": {
                    "kind": "native_form_projection",
                    "authorities": ["ir.ui.view", "ir.model.fields", "ir.model.access", "ir.rule"],
                    "projectionOnly": True,
                    "noBusinessFactAuthority": True,
                    "runtimeCarrier": "app_config_engine.page_assembler.form",
                },
            },
        }

    def test_native_form_projection_rejects_layout_field_without_descriptor(self):
        """A layout reference without an authoritative field descriptor must fail."""
        source = self._native_form_projection_source()
        source["nativeFormProjection"]["layout"][0]["name"] = "ghost"
        with self.assertRaisesRegex(ValueError, "field descriptor identity mismatch"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="native_form_projection",
            )

    def test_native_form_projection_rejects_synthesized_field_without_identity(self):
        """A synthesised occurrence with an empty locator must fail closed.

        This is the 5xx shape: a field overlay rebuilt field nodes from the
        flat configuration and dropped the native position identity, so the
        projection carried ``locator=''`` and the whole page was rejected.
        """
        source = self._native_form_projection_source()
        broken = source["nativeFormProjection"]["layout"][0]
        broken["native_locator"] = ""
        broken["occurrence_index"] = 0
        broken.pop("source_position", None)
        with self.assertRaisesRegex(ValueError, "field occurrence identity is incomplete"):
            assembler.assemble_unified_page_contract_v2(
                source,
                source_type="native_form_projection",
            )


    # ------------------------------------------------------------------
    # A declared action purpose is bound to the occurrence that declares the
    # same method.  The platform carries the declaration; it never derives one.
    # ------------------------------------------------------------------
    @staticmethod
    def _semantics_contract(available: list, rules: list) -> dict:
        return {
            "workflowContract": {"availableActions": available},
            "actionContract": {"actionRuleList": rules},
        }

    @staticmethod
    def _method_rule(method: str, semantics: dict | None = None, button_type: str = "object") -> dict:
        rule = {"actionKey": method, "button": {"name": method, "type": button_type}}
        if semantics is not None:
            rule["actionSemantics"] = semantics
        return rule

    def test_declared_workflow_purpose_binds_to_the_occurrence_declaring_the_method(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_confirm",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [self._method_rule("action_confirm"), self._method_rule("validate_tier")],
        )
        assembler.project_workflow_action_semantics(contract)
        bound, undeclared = contract["actionContract"]["actionRuleList"]
        self.assertEqual(bound["actionSemantics"], {
            "kind": "business", "purpose": "submit",
            "executor": "contract.action", "origin": "workflow.contract.service",
        })
        self.assertNotIn("actionSemantics", undeclared)

    def test_declared_workflow_input_contract_binds_to_the_same_action_occurrence(self):
        reason_input = {
            "title": "驳回付款申请",
            "label": "拒绝原因",
            "help": "请说明拒绝原因。",
            "submit_label": "确认驳回",
            "cancel_label": "取消",
        }
        contract = self._semantics_contract(
            [{
                "key": "reject",
                "method": "action_approval_reject",
                "action_semantics": {
                    "kind": "business", "purpose": "reject",
                    "executor": "contract.action", "origin": "payment_available_actions",
                },
                "required_params": ["reason"],
                "requires_reason": True,
                "presentation": {
                    "tier": "secondary",
                    "semantic": "destructive",
                    "requires_reason": True,
                    "reason_input": reason_input,
                },
            }],
            [{
                **self._method_rule("action_approval_reject"),
                "presentation": {"tier": "overflow"},
            }],
        )
        assembler.project_workflow_action_semantics(contract)
        rule = contract["actionContract"]["actionRuleList"][0]
        self.assertEqual(rule["required_params"], ["reason"])
        self.assertIs(rule["requires_reason"], True)
        self.assertEqual(rule["presentation"], {
            "tier": "overflow",
            "requires_reason": True,
            "reason_input": reason_input,
        }, "the invocation input contract must not replace native presentation authority")

    def test_undeclared_method_is_never_given_a_purpose_by_resemblance(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_confirm",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [self._method_rule("action_set_approved")],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertNotIn("actionSemantics", contract["actionContract"]["actionRuleList"][0])

    def test_unavailable_declared_action_keeps_semantics_without_changing_availability(self):
        rule = self._method_rule("action_sc_start")
        rule.update({"enabled": False, "visible": False})
        contract = self._semantics_contract([], [rule])
        contract["workflowContract"]["actions"] = [{
            "method": "action_sc_start",
            "action_semantics": {"kind": "business", "purpose": "start_execution", "executor": "contract.action", "origin": "workflow.contract.service"},
        }]
        assembler.project_workflow_action_semantics(contract)
        self.assertEqual(rule["actionSemantics"]["purpose"], "start_execution")
        self.assertFalse(rule["enabled"])
        self.assertFalse(rule["visible"])
        self.assertEqual(contract["workflowContract"]["availableActions"], [])

    def test_disagreeing_conflicting_declarations_stay_explicit(self):
        approve = {
            "kind": "business", "purpose": "approve",
            "executor": "contract.action", "origin": "workflow.contract.service",
        }
        contract = self._semantics_contract(
            [
                {"key": "approve", "method": "validate_tier", "action_semantics": approve},
                {"key": "reject", "method": "validate_tier", "action_semantics": {
                    "kind": "business", "purpose": "reject",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                }},
            ],
            [self._method_rule("validate_tier")],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertEqual(
            contract["actionContract"]["actionRuleList"][0]["actionSemantics"],
            {"conflict": True},
        )

    def test_an_occurrence_declaring_another_purpose_is_not_overwritten(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_confirm",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [self._method_rule("action_confirm", {
                "kind": "business", "purpose": "approve",
                "executor": "contract.action", "origin": "other.authority",
            })],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertEqual(
            contract["actionContract"]["actionRuleList"][0]["actionSemantics"],
            {"conflict": True},
        )

    def test_corroborated_purposes_from_two_authorities_are_not_a_conflict(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_submit",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [self._method_rule("action_submit", {
                "kind": "business", "purpose": "submit",
                "executor": "contract.action", "origin": "payment_available_actions",
            })],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertEqual(
            contract["actionContract"]["actionRuleList"][0]["actionSemantics"],
            {
                "kind": "business", "purpose": "submit",
                "executor": "contract.action", "origin": "payment_available_actions",
            },
        )
        self.assertEqual(
            assembler.declared_action_meaning(
                {"kind": "business", "purpose": "submit", "executor": "contract.action", "origin": "a"}
            ),
            assembler.declared_action_meaning(
                {"kind": "business", "purpose": "submit", "executor": "contract.action", "origin": "b"}
            ),
        )

    def test_platform_persistence_keeps_the_purpose_the_platform_declared(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_submit",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [{
                "actionKey": "form.save",
                "button": {},
                "actionSemantics": {
                    "kind": "persistence", "purpose": "save_draft",
                    "executor": "record.save", "origin": "platform_form_action",
                    "operation": "write",
                },
            }],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertEqual(
            contract["actionContract"]["actionRuleList"][0]["actionSemantics"]["purpose"],
            "save_draft",
        )

    def test_a_declaration_outside_the_published_vocabulary_is_not_carried(self):
        self.assertIsNone(assembler.declared_action_semantics({
            "kind": "business", "purpose": "approve_v2",
            "executor": "contract.action", "origin": "workflow.contract.service",
        }))
        self.assertIsNone(assembler.declared_action_semantics({
            "kind": "business", "purpose": "submit", "executor": "contract.action",
        }))
        self.assertEqual(
            assembler.declared_action_semantics({"conflict": True}),
            {"conflict": True},
        )
        self.assertEqual(
            assembler.declared_action_semantics({
                "kind": "persistence", "purpose": "save_draft",
                "executor": "record.save", "origin": "platform_form_action",
                "operation": "write",
            }),
            {
                "kind": "persistence", "purpose": "save_draft",
                "executor": "record.save", "origin": "platform_form_action",
                "operation": "write",
            },
        )

    def test_a_non_method_button_is_not_bound_by_a_shared_name(self):
        contract = self._semantics_contract(
            [{
                "key": "submit",
                "method": "action_confirm",
                "action_semantics": {
                    "kind": "business", "purpose": "submit",
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            }],
            [self._method_rule("action_confirm", button_type="server_action")],
        )
        assembler.project_workflow_action_semantics(contract)
        self.assertNotIn("actionSemantics", contract["actionContract"]["actionRuleList"][0])

    def test_lifecycle_purposes_are_published_for_the_declaring_owner(self):
        """`start_execution` / `complete` / `reopen` are declarable, not inferred.

        A lifecycle transition that carries no published purpose used to reach the
        Web as an undeclared action.  These three purposes stay declarations: each
        one is accepted only when the owning module states it, and each one still
        binds to the method that owner declared.
        """
        for purpose in ("start_execution", "complete", "reopen"):
            self.assertEqual(
                assembler.declared_action_semantics({
                    "kind": "business", "purpose": purpose,
                    "executor": "contract.action", "origin": "workflow.contract.service",
                }),
                {
                    "kind": "business", "purpose": purpose,
                    "executor": "contract.action", "origin": "workflow.contract.service",
                },
            )
        contract = self._semantics_contract(
            [
                {"key": "activate", "method": "action_set_running", "action_semantics": {
                    "kind": "business", "purpose": "start_execution",
                    "executor": "contract.action", "origin": "workflow.contract.service"}},
                {"key": "complete", "method": "action_close", "action_semantics": {
                    "kind": "business", "purpose": "complete",
                    "executor": "contract.action", "origin": "workflow.contract.service"}},
                {"key": "reopen", "method": "action_reset_draft", "action_semantics": {
                    "kind": "business", "purpose": "reopen",
                    "executor": "contract.action", "origin": "workflow.contract.service"}},
            ],
            [
                self._method_rule("action_set_running"),
                self._method_rule("action_close"),
                self._method_rule("action_reset_draft"),
                self._method_rule("action_done"),
            ],
        )
        assembler.project_workflow_action_semantics(contract)
        rules = contract["actionContract"]["actionRuleList"]
        self.assertEqual(
            [rule.get("actionSemantics", {}).get("purpose") for rule in rules],
            ["start_execution", "complete", "reopen", None],
        )

    def test_a_lifecycle_method_reaching_an_undeclared_owner_stays_undeclared(self):
        for method in ("action_set_running", "action_done", "action_close", "action_reopen"):
            contract = self._semantics_contract([], [self._method_rule(method)])
            assembler.project_workflow_action_semantics(contract)
            self.assertNotIn("actionSemantics", contract["actionContract"]["actionRuleList"][0])


    @staticmethod
    def _workflow_denial_contract():
        def rule(method):
            return {
                "actionId": "action." + method, "actionKey": method,
                "backendIdentity": "button:object:" + method,
                "button": {"type": "object", "name": method},
                "sourceChannel": "native_form_header",
                "nativeIdentity": {"native_locator": "/form[1]/header[1]/" + method},
                "allowed": True, "enabled": True, "disabled": False,
                "authorizationAllowed": True, "entitlementEvaluated": True,
                "sourceTrace": [{"authorizationAllowed": True, "entitlementEvaluated": True}],
                "presentation": {"tier": "primary"},
                "visible": {"attrs": {"invisible": {"kind": "field_compare", "field": "state", "operator": "!=", "value": "approved"}}},
            }
        return {
            "pageInfo": {"model": "test.document", "viewType": "form"},
            "dataContract": {"mainData": {"id": 43, "state": "approved"}},
            "workflowContract": {"model": "test.document", "record_id": 43, "availableActions": [{
                "method": "action_confirm", "enabled": False, "reason_code": "SOURCE_ALREADY_COMPLETED",
                "blocked_message": "来源已完成办理。", "target": {"model": "test.document", "id": 43, "method": "action_confirm"},
                "action_semantics": {"kind": "business", "purpose": "complete", "executor": "contract.action", "origin": "workflow.contract.service"},
            }]},
            "actionContract": {"actionRuleList": [rule("action_confirm"), rule("action_cancel")]},
            "statusContract": {"buttonStatus": [
                {"btnId": "btn.action_confirm", "visible": True, "disabled": False},
                {"btnId": "btn.action_cancel", "visible": True, "disabled": False},
            ]},
        }

    def test_native_button_options_publish_guidance_without_config_rule_engine(self):
        parser = _NativeTreeFormFixtureParser()
        node = _FixtureElement(ET.fromstring("""<button name="action_confirm" type="object" string="Confirm"
            options="{'action_guidance': {'field': 'native_fact', 'profiles': ['edit', 'readonly'], 'trigger': 'invoke'}}"/>"""))
        action = parser._button_to_action(node)
        self.assertEqual(action["presentation"]["action_guidance"],
                         {"field": "native_fact", "profiles": ["edit", "readonly"], "trigger": "invoke"})

    def test_native_guidance_fact_is_exact_read_and_tightening_only(self):
        for blocking, confirm in ((False, False), (False, True), (True, False)):
            contract = self._workflow_denial_contract()
            contract["statusContract"]["globalStatus"] = {"effectiveRenderProfile": "edit"}
            action = contract["actionContract"]["actionRuleList"][0]
            action["presentation"] = {"action_guidance": {"field": "native_fact", "profiles": ["edit", "readonly"], "trigger": "invoke"}}
            fact = {"method": "action_confirm", "blocking": blocking, "requires_confirmation": confirm,
                    "message": "原生业务事实。" if blocking or confirm else "", "reason_code": "NATIVE_FACT" if blocking or confirm else "",
                    "severity": "error" if blocking else "warning" if confirm else "none"}
            reads = []
            action_guidance.project_native_action_guidance(contract, lambda field: (reads.append(field), fact)[1])
            self.assertEqual(reads, ["native_fact"])
            self.assertEqual(action["enabled"], not blocking)
            self.assertIs(action["authorizationAllowed"], True)
            self.assertEqual(action["presentation"].get("requires_confirmation", False), confirm)
            self.assertNotIn("action_guidance", contract["actionContract"]["actionRuleList"][1].get("presentation", {}))
            if confirm:
                self.assertEqual(action["presentation"]["warning_message"], fact["message"])
            if blocking:
                self.assertEqual(action["reasonMessage"], fact["message"])
                self.assertIs(action["businessAvailable"], False)
                self.assertEqual(contract["statusContract"]["buttonStatus"][0]["reasonMessage"], fact["message"])

    def test_native_fact_reader_checks_computed_field_and_actor_read(self):
        import ast
        path = CORE_DIR.parent / "handlers/ui_contract_v2.py"
        node = next(n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.FunctionDef) and n.name == "read_action_fact")
        calls = []
        model = types.SimpleNamespace(_fields={"fact": types.SimpleNamespace(type="json", compute=False)})
        model.check_field_access_rights = lambda mode, fields: calls.append((mode, fields))
        model.browse = lambda record_id: types.SimpleNamespace(read=lambda fields: [{"fact": {"native": record_id}}])
        ns = {"self": types.SimpleNamespace(env={"test.model": model}), "contract_v2": {"pageInfo": {"model": "test.model"}, "dataContract": {"mainData": {"id": 1}}}}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), "exec"), ns)
        with self.assertRaises(ValueError): ns["read_action_fact"]("fact")
        self.assertEqual(calls, [])
        model._fields["fact"].compute = "_compute_fact"
        self.assertEqual(ns["read_action_fact"]("fact"), {"native": 1})
        self.assertEqual(calls, [("read", ["fact"])])
        model.check_field_access_rights = lambda *_: (_ for _ in ()).throw(PermissionError("denied"))
        with self.assertRaises(PermissionError): ns["read_action_fact"]("fact")

    def test_native_guidance_rejects_bad_declarations_and_facts(self):
        base = self._workflow_denial_contract()
        base["statusContract"]["globalStatus"] = {"effectiveRenderProfile": "edit"}
        base["actionContract"]["actionRuleList"][0]["presentation"] = {
            "action_guidance": {"field": "native_fact", "profiles": ["edit"], "trigger": "invoke"}}
        fact = {"method": "action_confirm", "blocking": False, "requires_confirmation": True,
                "message": "Review", "reason_code": "REVIEW", "severity": "warning"}
        for patch in ({"method": "other"}, {"message": ""}, {"blocking": "false"}, {"unexpected": 1}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                action_guidance.project_native_action_guidance(deepcopy(base), lambda _: {**fact, **patch})
        for patch in ({"trigger": "load"}, {"when": []}, {"field": "partner.name"}):
            contract = deepcopy(base)
            contract["actionContract"]["actionRuleList"][0]["presentation"]["action_guidance"].update(patch)
            with self.assertRaises(ValueError):
                action_guidance.project_native_action_guidance(contract, lambda _: fact)
        for target in ({"method": "action_cancel"}, {"id": True}, {"id": 1.0}):
            contract = deepcopy(base)
            contract["actionContract"]["actionRuleList"][0]["target"] = target
            if "id" in target:
                contract["dataContract"]["mainData"]["id"] = 1
            with self.assertRaises(ValueError):
                action_guidance.project_native_action_guidance(contract, lambda _: fact)
        with self.assertRaisesRegex(PermissionError, "field denied"):
            action_guidance.project_native_action_guidance(deepcopy(base), lambda _: (_ for _ in ()).throw(PermissionError("field denied")))
        base["statusContract"]["globalStatus"]["effectiveRenderProfile"] = "create"
        action_guidance.project_native_action_guidance(base, lambda _: self.fail("create is explicitly outside binding profiles"))

    def test_native_guidance_collection_does_not_read_single_record_fact(self):
        base = self._workflow_denial_contract()
        base["statusContract"]["globalStatus"] = {"effectiveRenderProfile": "readonly"}
        base["dataContract"]["mainData"] = {}
        base["actionContract"]["actionRuleList"][0]["presentation"] = {
            "action_guidance": {"field": "native_fact", "profiles": ["edit", "readonly"], "trigger": "invoke"}}
        for view_type in ("list", "tree", "kanban"):
            contract = deepcopy(base)
            contract["pageInfo"]["viewType"] = view_type
            self.assertEqual(action_guidance.project_native_action_guidance(
                contract, lambda _: self.fail("collection must not read a record fact")), base | {"pageInfo": contract["pageInfo"]})
        for view_type in ("form", None):
            contract = deepcopy(base)
            contract["pageInfo"]["viewType"] = view_type
            with self.assertRaises(ValueError):
                action_guidance.project_native_action_guidance(contract, lambda _: self.fail("invalid identity must fail before reading"))

    def test_workflow_veto_survives_semantics_and_final_visible_native_hydration(self):
        contract = self._workflow_denial_contract()
        assembler.project_workflow_action_semantics(contract)
        assembler.hydrate_final_action_modifier_status(contract)
        rule, other = contract["actionContract"]["actionRuleList"]
        status = contract["statusContract"]["buttonStatus"][0]
        self.assertFalse(rule["enabled"])
        self.assertFalse(rule["allowed"])
        self.assertFalse(rule["businessAvailable"])
        self.assertTrue(rule["disabled"])
        self.assertTrue(rule["authorizationAllowed"])
        self.assertEqual(rule["reasonCode"], "SOURCE_ALREADY_COMPLETED")
        self.assertTrue(status["visible"])
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], rule["reasonCode"])
        self.assertEqual(rule["reasonMessage"], "来源已完成办理。")
        self.assertEqual(status["reasonMessage"], rule["reasonMessage"])
        self.assertTrue(other["enabled"])
        effective_primary = [row for row in contract["actionContract"]["actionRuleList"]
                             if row.get("enabled") and row.get("presentation", {}).get("tier") == "primary"]
        self.assertEqual(effective_primary, [other])
        self.assertEqual(contract["workflowContract"]["availableActions"][0]["blocked_message"], "来源已完成办理。")
        assembler.hydrate_final_action_modifier_status(contract)
        self.assertFalse(rule["enabled"])
        self.assertEqual(rule["reasonCode"], "SOURCE_ALREADY_COMPLETED")

    def test_workflow_denial_preserves_stricter_acl_reason_and_visibility(self):
        for workflow_enabled in (False, True):
            contract = self._workflow_denial_contract()
            contract["workflowContract"]["availableActions"][0]["enabled"] = workflow_enabled
            rule = contract["actionContract"]["actionRuleList"][0]
            rule.update(allowed=False, enabled=False, disabled=True, authorizationAllowed=False, reasonCode="ACL_DENIED", reasonMessage="角色不可办理")
            rule["sourceTrace"] = [{"authorizationAllowed": False, "entitlementEvaluated": True}]
            status = contract["statusContract"]["buttonStatus"][0]
            status.update(disabled=True, reasonCode="ACL_DENIED", reasonMessage="角色不可办理")
            assembler.hydrate_final_action_modifier_status(contract)
            self.assertFalse(rule["enabled"])
            self.assertFalse(rule["authorizationAllowed"])
            self.assertEqual(rule["reasonCode"], "ACL_DENIED")
            self.assertFalse(status["visible"])
            self.assertTrue(status["disabled"])
            self.assertEqual(status["reasonCode"], "ACL_DENIED")
            self.assertEqual(rule["reasonMessage"], "角色不可办理")
            self.assertEqual(status["reasonMessage"], "角色不可办理")

    def test_action_authorization_hides_but_business_denial_stays_visible(self):
        contract = {
            "actionContract": {"actionRuleList": [], "dependencyGraph": {}},
            "statusContract": {"buttonStatus": []},
        }
        base = {
            "button": {"type": "object", "name": "action_test"},
            "target": {},
            "presentation": {"tier": "secondary"},
            "visible": True,
            "entitlement_evaluated": True,
            "allowed": False,
            "enabled": False,
            "disabled": True,
        }
        assembler._append_action_schema(contract, {
            "actor_denied": {
                **base,
                "label": "Actor denied",
                "authorization_allowed": False,
                "business_available": True,
                "reason_code": "ACL_DENIED",
            },
            "business_denied": {
                **base,
                "label": "Business denied",
                "authorization_allowed": True,
                "business_available": False,
                "reason_code": "ACTION_NOT_AVAILABLE_IN_STATE",
                "blocked_message": "当前业务状态不允许执行。",
            },
        }, source_widget_id="page.header")
        statuses = {row["btnId"]: row for row in contract["statusContract"]["buttonStatus"]}
        self.assertFalse(statuses["btn.actor_denied"]["visible"])
        self.assertEqual(statuses["btn.actor_denied"]["reasonCode"], "ACTION_NOT_AUTHORIZED")
        self.assertTrue(statuses["btn.business_denied"]["visible"])
        self.assertTrue(statuses["btn.business_denied"]["disabled"])
        self.assertEqual(statuses["btn.business_denied"]["reasonCode"], "ACTION_NOT_AVAILABLE_IN_STATE")
        self.assertEqual(statuses["btn.business_denied"]["reasonMessage"], "当前业务状态不允许执行。")

    def test_workflow_authorization_denial_does_not_rewrite_business_availability(self):
        contract = self._workflow_denial_contract()
        declaration = contract["workflowContract"]["availableActions"][0]
        rule = contract["actionContract"]["actionRuleList"][0]
        rule["businessAvailable"] = True
        declaration.update({
            "authorization_allowed": False,
            "enabled": False,
            "reason_code": "ROLE_HANDOFF_REQUIRED",
            "blocked_message": "请由具有办理权限的人员执行。",
        })

        assembler.hydrate_final_action_modifier_status(contract)

        self.assertIs(rule["authorizationAllowed"], False)
        self.assertIs(rule["entitlementEvaluated"], True)
        self.assertIs(rule["businessAvailable"], True)
        self.assertIs(rule["enabled"], False)
        self.assertIs(contract["statusContract"]["buttonStatus"][0]["visible"], False)
        self.assertEqual(rule["reasonCode"], "ROLE_HANDOFF_REQUIRED")

        contract = self._workflow_denial_contract()
        declaration = contract["workflowContract"]["availableActions"][0]
        rule = contract["actionContract"]["actionRuleList"][0]
        declaration.update({
            "authorization_allowed": True,
            "enabled": False,
            "reason_code": "STATE_NOT_ADVANCEABLE",
            "blocked_message": "当前业务状态不允许推进。",
        })

        assembler.hydrate_final_action_modifier_status(contract)

        self.assertIs(rule["authorizationAllowed"], True)
        self.assertIs(rule["businessAvailable"], False)
        self.assertIs(rule["enabled"], False)
        self.assertIs(contract["statusContract"]["buttonStatus"][0]["visible"], True)

    @staticmethod
    def _runtime_business_visibility_contract(modifier):
        return {
            "pageInfo": {"model": "test.document", "viewType": "form"},
            "dataContract": {"mainData": {
                "id": 43,
                "state": "draft",
                "payment_allowed": False,
            }},
            "actionContract": {"actionRuleList": [{
                "actionId": "action.payment_execution",
                "actionKey": "payment_execution",
                "backendIdentity": "button:object:action_create_payment_execution",
                "button": {"type": "object", "name": "action_create_payment_execution"},
                "sourceChannel": "native_form_header",
                "sourceTrace": [
                    {"sourceChannel": "native_form_header"},
                    {"sourceChannel": "runtime_business_action"},
                ],
                "nativeIdentity": {
                    "native_locator": "/form[1]/header[1]/button[1]",
                    "authoritative": True,
                },
                "visible": {"attrs": {"invisible": modifier}},
                "authorizationAllowed": True,
                "businessAvailable": False,
                "entitlementEvaluated": True,
                "allowed": False,
                "enabled": False,
                "disabled": True,
                "reasonCode": "PAYMENT_REQUEST_NOT_APPROVED",
                "reasonMessage": "付款申请必须处于已批准状态。",
            }]},
            "statusContract": {"buttonStatus": [{
                "btnId": "btn.payment_execution",
                "backendIdentity": "button:object:action_create_payment_execution",
                "visible": False,
                "disabled": True,
                "reasonCode": "ACTION_NOT_VISIBLE_IN_STATE",
            }]},
        }

    def test_runtime_business_state_denial_stays_visible_after_native_modifier(self):
        contract = self._runtime_business_visibility_contract({
            "kind": "field_compare",
            "field": "state",
            "operator": "!=",
            "value": "approved",
        })

        assembler.hydrate_final_action_modifier_status(contract)

        status = contract["statusContract"]["buttonStatus"][0]
        self.assertIs(status["visible"], True)
        self.assertIs(status["disabled"], True)
        self.assertEqual(status["visibilityExplanation"], "business_state")
        self.assertEqual(status["reasonCode"], "PAYMENT_REQUEST_NOT_APPROVED")
        self.assertEqual(status["reasonMessage"], "付款申请必须处于已批准状态。")

    def test_runtime_business_reason_cannot_explain_composite_native_hidden_condition(self):
        contract = self._runtime_business_visibility_contract({
            "kind": "any",
            "exprs": [
                {
                    "kind": "field_compare",
                    "field": "state",
                    "operator": "!=",
                    "value": "approved",
                },
                {
                    "kind": "field_compare",
                    "field": "payment_allowed",
                    "operator": "==",
                    "value": False,
                },
            ],
        })

        assembler.hydrate_final_action_modifier_status(contract)

        status = contract["statusContract"]["buttonStatus"][0]
        self.assertIs(status["visible"], False)
        self.assertIs(status["disabled"], True)
        self.assertNotIn("visibilityExplanation", status)
        self.assertEqual(status["reasonCode"], "ACTION_NOT_VISIBLE_IN_STATE")

    def test_runtime_business_reason_cannot_explain_static_native_hide(self):
        contract = self._runtime_business_visibility_contract({"kind": "static", "value": True})

        assembler.hydrate_final_action_modifier_status(contract)

        status = contract["statusContract"]["buttonStatus"][0]
        self.assertIs(status["visible"], False)
        self.assertNotIn("visibilityExplanation", status)

    def test_action_reason_message_survives_backend_identity_merge(self):
        contract = {
            "actionContract": {"actionRuleList": [{
                "actionId": "action.payment_execution",
                "actionKey": "payment_execution",
                "backendIdentity": "button:object:action_create_payment_execution",
                "button": {"type": "object", "name": "action_create_payment_execution"},
                "allowed": False,
                "enabled": False,
                "disabled": True,
                "reasonCode": "PAYEE_ACCOUNT_INCOMPLETE",
                "reasonMessage": "请先补全收款户名、开户行和账号。",
                "visible": {"attrs": {"invisible": {"kind": "static", "value": False}}},
            }]},
            "statusContract": {"buttonStatus": [{
                "btnId": "btn.payment_execution",
                "backendIdentity": "button:object:action_create_payment_execution",
                "visible": True,
                "disabled": True,
                "reasonCode": "PAYEE_ACCOUNT_INCOMPLETE",
            }]},
        }

        assembler._merge_action_rules_by_backend_identity(contract)

        status = contract["statusContract"]["buttonStatus"][0]
        self.assertEqual(status["reasonMessage"], "请先补全收款户名、开户行和账号。")

    def test_existing_same_reason_receives_its_current_message(self):
        contract = self._workflow_denial_contract()
        rule = contract["actionContract"]["actionRuleList"][0]
        status = contract["statusContract"]["buttonStatus"][0]
        rule.update(enabled=False, allowed=False, disabled=True, reasonCode="SOURCE_ALREADY_COMPLETED")
        status.update(disabled=True, reasonCode="SOURCE_ALREADY_COMPLETED")
        assembler._tighten_workflow_action_denials(contract)
        self.assertEqual(rule["reasonMessage"], "来源已完成办理。")
        self.assertEqual(status["reasonMessage"], rule["reasonMessage"])

    def test_workflow_reason_message_never_borrows_other_action_or_record(self):
        contract = self._workflow_denial_contract()
        contract["workflowContract"]["record_id"] = 44
        assembler._tighten_workflow_action_denials(contract)
        self.assertNotIn("reasonMessage", contract["actionContract"]["actionRuleList"][0])
        contract = self._workflow_denial_contract()
        contract["workflowContract"]["availableActions"][0].pop("blocked_message")
        rule = contract["actionContract"]["actionRuleList"][0]
        rule["reasonMessage"] = "旧的不相关消息"
        assembler._tighten_workflow_action_denials(contract)
        self.assertNotIn("reasonMessage", rule)
        self.assertNotIn("reasonMessage", contract["statusContract"]["buttonStatus"][0])
        self.assertNotIn("reasonMessage", contract["actionContract"]["actionRuleList"][1])

    def test_cross_record_or_unknown_workflow_identity_cannot_restrict_this_record(self):
        for patch in [{"model": "other.document"}, {"record_id": 44}, {"record_id": 43.5}, {"record_id": None}]:
            with self.subTest(patch=patch):
                contract = self._workflow_denial_contract()
                contract["workflowContract"].update(patch)
                assembler.hydrate_final_action_modifier_status(contract)
                self.assertTrue(contract["actionContract"]["actionRuleList"][0]["enabled"])
        for record_id in (None, False, 0, "43"):
            contract = self._workflow_denial_contract()
            contract["dataContract"]["mainData"]["id"] = record_id
            assembler.hydrate_final_action_modifier_status(contract)
            self.assertTrue(contract["actionContract"]["actionRuleList"][0]["enabled"])

    def test_workflow_veto_requires_exact_object_method_and_matching_target(self):
        for patch in [{"type": "action"}, {"type": "server_action"}, {"type": ""}, {"name": "action_confirm_other"}]:
            contract = self._workflow_denial_contract()
            rule = contract["actionContract"]["actionRuleList"][0]
            rule["button"].update(patch)
            assembler.hydrate_final_action_modifier_status(contract)
            self.assertTrue(rule["enabled"])
        for owner in ("declaration", "rule"):
            for target in [{"model": "other.document"}, {"id": 44}, {"id": 43.5}, {"method": "another_method"}]:
                contract = self._workflow_denial_contract()
                rule = contract["actionContract"]["actionRuleList"][0]
                item = rule if owner == "rule" else contract["workflowContract"]["availableActions"][0]
                item["target"] = target
                assembler.hydrate_final_action_modifier_status(contract)
                self.assertTrue(rule["enabled"])

    def test_workflow_catalog_absence_unknown_flags_and_record_save_do_not_change_authority(self):
        for enabled in (True, None, "false", 0):
            contract = self._workflow_denial_contract()
            contract["workflowContract"]["availableActions"][0]["enabled"] = enabled
            assembler.hydrate_final_action_modifier_status(contract)
            self.assertTrue(contract["actionContract"]["actionRuleList"][0]["enabled"])
        contract = self._workflow_denial_contract()
        contract["workflowContract"]["actions"] = contract["workflowContract"].pop("availableActions")
        assembler.hydrate_final_action_modifier_status(contract)
        self.assertTrue(contract["actionContract"]["actionRuleList"][0]["enabled"])
        contract = self._workflow_denial_contract()
        rule = contract["actionContract"]["actionRuleList"][0]
        rule["actionSemantics"] = {"executor": "record.save"}
        assembler.hydrate_final_action_modifier_status(contract)
        self.assertTrue(rule["enabled"])

    def test_workflow_duplicate_allow_cannot_cancel_a_declared_denial_and_missing_status_is_sealed(self):
        contract = self._workflow_denial_contract()
        contract["workflowContract"]["availableActions"].insert(0, {"method": "action_confirm", "enabled": True})
        contract["statusContract"]["buttonStatus"] = []
        rule = contract["actionContract"]["actionRuleList"][0]
        rule.pop("visible")
        assembler.hydrate_final_action_modifier_status(contract)
        self.assertFalse(rule["enabled"])
        status = next(row for row in contract["statusContract"]["buttonStatus"] if row["btnId"] == "btn.action_confirm")
        self.assertTrue(status["disabled"])
        self.assertEqual(status["reasonCode"], "SOURCE_ALREADY_COMPLETED")


if __name__ == "__main__":
    unittest.main()
