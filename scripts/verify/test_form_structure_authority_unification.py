from __future__ import annotations

import unittest
import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PARTNER_VIEWS = ROOT / "addons/smart_construction_core/views/support/account_extend_views.xml"
DECISION = ROOT / "docs/architecture/native_first_form_structure_authority_v1.md"


def _form(record_id: str) -> ET.Element:
    root = ET.parse(PARTNER_VIEWS).getroot()
    record = root.find(f".//record[@id='{record_id}']")
    if record is None:
        raise AssertionError(f"missing view record: {record_id}")
    arch = record.find("field[@name='arch']")
    if arch is None:
        raise AssertionError(f"missing arch: {record_id}")
    form = arch.find("form")
    if form is None:
        raise AssertionError(f"missing form: {record_id}")
    return form


class FormStructureAuthorityUnificationTest(unittest.TestCase):
    def _run_bridge_guard(self, changed_path=None, replacement=None):
        import contextlib
        import io
        import runpy
        import sys
        from unittest import mock

        original_read = Path.read_text

        def read(path, *args, **kwargs):
            if path == changed_path:
                return replacement
            return original_read(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read), mock.patch.object(sys, "path", [str(ROOT / "scripts/verify"), *sys.path]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(ROOT / "scripts/verify/frontend_scene_component_bridge_guard.py"), run_name="__main__")

    def test_native_surface_guard_accepts_current_extracted_bridge(self):
        self._run_bridge_guard()

    def test_native_surface_guard_rejects_broken_bridge_bindings(self):
        folder = ROOT / "frontend/apps/web/src/pages/contractForm"
        for file, original, broken in (
            ("ContractFormDriverHost.vue", ':native-bridge="nativeBridge"', ':native-bridge="null"'),
            ("ContractFormDriverHost.vue", ':render-mode="renderModel.identity.mode"', ':render-mode="\'edit\'"'),
            ("ContractFormDriverHost.vue", ':section-links="workspaceSectionLinks"', ':section-links="[]"'),
            ("ContractFormDriverHost.vue", '@action-ref="emit(\'action-ref\', $event)"', '@action-ref="undefined"'),
            ("CanonicalNativeFormSurface.vue", ':nodes="nativeBridge.subordinateNodes"', ':nodes="nativeBridge.primaryNodes"'),
            ("CanonicalNativeFormSurface.vue", ':is-node-visible="nativeBridge.nodeVisible"', ':is-node-visible="() => true"'),
            ("CanonicalNativeFormSurface.vue", ':native-action-state-resolver="nativeBridge.actionStateForNode"', ':native-action-state-resolver="undefined"'),
            ("CanonicalNativeFormSurface.vue", "if (action) emit('action-ref', action)", "emit('action-ref', payload)"),
        ):
            with self.subTest(file=file, binding=original):
                path = folder / file
                source = path.read_text()
                # For host action forwarding, mutate only the extracted surface call.
                start = source.index("<CanonicalNativeFormSurface") if file == "ContractFormDriverHost.vue" else 0
                prefix, tail = source[:start], source[start:]
                self.assertIn(original, tail)
                changed = prefix + tail.replace(original, broken, 1)
                with self.assertRaisesRegex(SystemExit, "governed native surface bridge"):
                    self._run_bridge_guard(path, changed)

    def test_structure_policy_guard_accepts_formal_enum_but_rejects_legacy_aliases(self):
        import contextlib
        import io
        from unittest import mock
        from scripts.verify import frontend_v2_policy_projection_guard as guard

        source = guard.STRICT_SCHEMA.read_text(encoding="utf-8")
        backend_schema = guard.BACKEND_SCHEMA.read_text(encoding="utf-8")
        self.assertIn('"const": "container_tree"', backend_schema)
        # The retired implementation-era spelling must not survive as a formal enum.
        self.assertNotIn("container_tree_authority", backend_schema)
        self.assertNotIn("container_tree_authority", source)
        for value in guard.FORM_STRUCTURE_STRUCTURE_SOURCE_VALUES:
            self.assertIn(value, source)
        for value in guard.FORM_STRUCTURE_STRUCTURE_AUTHORITY_VALUES:
            self.assertIn(value, source)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(guard.main(), 0)
            # The structure-fact enum is bound to the backend schema: a drifted
            # authority value must fail the guard instead of passing silently.
            with mock.patch.object(guard, "FORM_STRUCTURE_STRUCTURE_AUTHORITY_VALUES", ("container_tree",)):
                self.assertEqual(guard.main(), 1)
            for forbidden in ("raw.container_tree", "root.form_structure_contract"):
                with self.subTest(forbidden=forbidden), mock.patch.object(guard, "STRICT_SCHEMA", wraps=guard.STRICT_SCHEMA) as schema:
                    schema.read_text.return_value = source + "\nconst invalid = " + forbidden + ";\n"
                    self.assertEqual(guard.main(), 1)

    def test_tender_groups_preserve_contents_without_promoting_internal_titles(self):
        root = ET.parse(ROOT / "addons/smart_construction_core/views/support/tender_views.xml")
        form = root.find(".//record[@id='view_tender_bid_form']/field[@name='arch']/form")
        sheet = form.find("sheet")
        sections = [g for g in sheet.findall("group") if g.get("invisible") != "1"]
        self.assertEqual([g.get("string") for g in sections],
                         ["投标信息", "中标事实确认", "清单", "投标过程", "资料与备注"])
        for anchor, fields in {
            "tender-process": {"doc_purchase_ids", "survey_ids", "review_ids", "opening_ids", "guarantee_ids"},
            "tender-materials": {"tech_attachment_ids", "biz_attachment_ids", "note"},
        }.items():
            section = next(g for g in sections if g.get("data-sc-anchor") == anchor)
            children = section.findall("group")
            self.assertEqual({f.get("name") for g in children for f in g.findall("field")}, fields)
            self.assertTrue(all(g.get("data-sc-navigation-role") == "subordinate" for g in children))
            self.assertTrue(all(g.get("data-sc-anchor") and g.get("col") == "1" for g in children))
        source = form.find(".//field[@name='award_opening_id']")
        self.assertEqual(source.get("domain"), "[('bid_id','=',id),('result','=','won')]")
        self.assertEqual(source.get("readonly"), "award_confirmed_at")

    def test_opening_result_label_is_native_in_inline_list_and_record_views(self):
        root = ET.parse(ROOT / "addons/smart_construction_core/views/support/tender_views.xml")
        for view in ("view_tender_bid_form", "view_tender_opening_tree", "view_tender_opening_form", "view_tender_opening_search"):
            result = root.find(f".//record[@id='{view}']/field[@name='arch']/.//field[@name='result']")
            self.assertIsNotNone(result, view)
            self.assertEqual(result.get("string"), "开标结果", view)

    def test_customer_native_sections_are_the_only_page_level_business_groups(self) -> None:
        form = _form("view_sc_customer_partner_form")
        sheet = form.find("sheet")
        self.assertIsNotNone(sheet)
        direct_groups = sheet.findall("group")  # type: ignore[union-attr]
        actual = [
            (group.get("data-sc-anchor"), group.get("string"), group.get("col"))
            for group in direct_groups
        ]
        self.assertEqual(
            actual,
            [
                ("customer-basic", "基本资料", "3"),
                ("customer-registration", "工商信息", "3"),
                ("customer-contact-details", "联系方式", "3"),
                ("customer-finance", "账户与财务", "3"),
                ("customer-contacts", "联系人", "1"),
                ("customer-bank-accounts", "账户明细", "1"),
                ("customer-notes", "附件与备注", "1"),
            ],
        )
        self.assertNotIn("业务信息", {group.get("string") for group in form.iter("group")})
        self.assertNotIn("关联业务明细", {group.get("string") for group in form.iter("group")})

    def test_customer_relation_collections_keep_full_width_native_ownership(self) -> None:
        form = _form("view_sc_customer_partner_form")
        expected = {
            "child_ids": "customer-contacts",
            "bank_ids": "customer-bank-accounts",
        }
        for field_name, anchor in expected.items():
            field = form.find(f".//field[@name='{field_name}']")
            self.assertIsNotNone(field)
            owning_group = next(
                group
                for group in form.iter("group")
                if group.get("data-sc-anchor") == anchor
            )
            self.assertEqual(owning_group.get("col"), "1")
            self.assertIn(field, list(owning_group))

    def test_customer_business_groups_preserve_distinct_authorities(self) -> None:
        form = _form("view_sc_customer_partner_form")
        groups = {g.get("data-sc-anchor"): {f.get("name") for f in g.findall("field")}
                  for g in form.find("sheet").findall("group")}
        self.assertEqual(groups["customer-basic"], {"name", "company_type", "is_company", "active", "user_id", "category_id"})
        self.assertIn("vat", groups["customer-registration"])
        self.assertIn("phone", groups["customer-contact-details"])
        self.assertTrue({"sc_bank_account", "sc_default_tax_rate", "sc_default_tax_rate_text"}.issubset(groups["customer-finance"]))
        self.assertEqual(groups["customer-bank-accounts"], {"bank_ids"})

    def test_material_request_native_tree_and_inbound_configured_slots(self):
        import ast
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch

        core_tests = ROOT / "addons/smart_core/tests"
        product = ROOT / "addons/smart_construction_core"

        def node(element):
            return {"type": element.tag, "name": element.get("name"), "children": [node(c) for c in element]}

        with patch.dict(sys.modules), patch.object(sys, "path", [str(core_tests), *sys.path]):
            import test_view_orchestrator as views
            import test_ui_contract_v2_boundaries as v2
            orchestrator = views._load_orchestrator()
            handler = v2._load_handler().UiContractV2Handler(env={})
            from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import (
                _project_form_structure_to_layout, normalize_form_structure_contract_roles,
            )
            from odoo.addons.smart_core.core.unified_page_contract_v2_runtime import find_form_structure_contract_issues

            forms = ET.parse(product / "views/core/material_acceptance_views.xml")
            for model, expected in (("sc.material.purchase.request", "container_tree"),
                                    ("sc.material.inbound", "task_sections")):
                with self.subTest(model=model):
                    xmlid = "view_" + model.replace(".", "_") + "_form"
                    form = forms.find(f".//record[@id='{xmlid}']/field[@name='arch']/form")
                    layout = [node(child) for child in form]
                    configs = []
                    for filename in ("view_orchestration_form_section_contract_data.xml",
                                     "remaining_p3_form_productization_contract.xml"):
                        for row in ET.parse(product / "data" / filename).findall(".//record"):
                            if row.findtext("field[@name='model']") != model:
                                continue
                            payload = ast.literal_eval(row.find("field[@name='contract_json']").get("eval"))
                            config = views._Config(payload)
                            config.id, config.name = len(configs) + 1, row.get("id")
                            configs.append(config)
                    names = orchestrator({})._layout_field_names(layout)
                    fields = {name: {"string": name, "type": "char"} for name in names}
                    env = {
                        model: SimpleNamespace(_fields=fields, fields_get=lambda: fields),
                        "ui.business.config.contract": SimpleNamespace(
                            _effective_view_orchestration_contracts=lambda *a, **kw: configs),
                    }
                    out = orchestrator(env).compose({"layout": layout}, model_name=model, view_type="form", view_id=1)
                    projection = out["governance"]["view_orchestration"]["form_structure_projection"]
                    contract = handler._build_form_structure_contract(
                        model=model, profile={"common_fields": sorted(names)}, field_type=lambda name: "char",
                        unique=lambda items: list(dict.fromkeys(items)), field_label=str, governance=projection,
                    )
                    normalize_form_structure_contract_roles(contract)
                    contract = _project_form_structure_to_layout(contract, out["layout"], names)
                    self.assertEqual(contract["structureAuthority"], expected)
                    self.assertEqual(find_form_structure_contract_issues({"formStructureContract": contract}), [])
                    if expected == "container_tree":
                        self.assertEqual(out["layout"], layout)
                        self.assertTrue({"line_ids", "supplier_id", "source_material_plan_id"} <= names)
                        self.assertFalse(contract["slots"])
                    else:
                        self.assertTrue(contract["slots"])
                        self.assertIn("line_ids", contract["fieldRoles"])

    def test_uc1_contract_native_declarations_and_semantic_opt_in(self):
        import ast
        data = ROOT / "addons/smart_construction_core/data"
        declarations = ET.parse(data / "view_orchestration_contract_data.xml")
        views = ET.parse(ROOT / "addons/smart_construction_core/views/core/contract_views.xml")
        for direction, xmlid in (("income", "business_config_contract_income_contract_form_structure"),
                                 ("expense", "business_config_contract_expense_contract_native_form")):
            record = declarations.find(f".//record[@id='{xmlid}']")
            payload = ast.literal_eval(record.find("field[@name='contract_json']").get("eval"))
            self.assertEqual(payload["view_orchestration"]["views"]["form"],
                             {"composition_mode": "native_semantic_surface"})
            form = views.find(f".//record[@id='view_construction_contract_{direction}_form']/field[@name='arch']/form")
            groups = form.find("sheet").findall("group")
            primary = [g for g in groups if g.get("data-sc-navigation-role") != "subordinate"]
            self.assertEqual([g.get("string") for g in primary],
                             ["合同身份", "合同范围", "合同明细与金额", "说明与附件", "履约信息", "来源与系统追溯"])
            detail = next(g for g in groups if g.get("data-sc-anchor") == direction + "-contract-detail-amount")
            self.assertEqual(detail.get("col"), "1")
            self.assertIsNotNone(detail.find("field[@name='line_ids']/tree[@editable='bottom']"))
            self.assertTrue(form.find("header/button[@name='action_confirm']").get("groups"))

    def test_compatibility_retirement_has_a_measurable_terminal_condition(self) -> None:
        text = DECISION.read_text(encoding="utf-8")
        self.assertIn("正式89入口的旧路径有清单和终点", text)
        self.assertIn("消费者归零后删除重复解释路径，保留合法配置的统一后端合成", text)
        self.assertIn("禁止无明确退役日期地新增", text)
        self.assertIn("分别记录旧结构路径退出状态和低代码链路验证状态", text)


def load_tests(loader, tests, pattern):
    # Existing owning-layer suites, reused under this registered focused entry.
    for name in ("test_view_orchestrator", "test_ui_contract_v2_boundaries"):
        path = ROOT / "addons/smart_core/tests" / (name + ".py")
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        tests.addTests(loader.loadTestsFromModule(module))
    path = ROOT / "scripts/verify/test_local_dev_candidate_frontend.py"
    spec = importlib.util.spec_from_file_location("candidate_frontend_tests", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tests.addTests(loader.loadTestsFromModule(module))
    return tests


if __name__ == "__main__":
    unittest.main()
