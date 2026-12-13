from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from scripts.audit import init_data_fact_inventory as audit


class InitDataFactInventoryTests(unittest.TestCase):
    def test_xml_records_preserve_noupdate_identity_and_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "addons/mod/data/items.xml"
            path.parent.mkdir(parents=True)
            path.write_text(
                """
<odoo>
  <data noupdate="1">
    <record id="contract_out" model="sc.dictionary.item">
      <field name="name">支出合同</field>
      <field name="code">BASE_CONTRACT_OUT</field>
    </record>
  </data>
</odoo>
""",
                encoding="utf-8",
            )
            facts, _ = audit.parse_xml_file(root, "mod", path)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].xmlid, "mod.contract_out")
        self.assertEqual(facts[0].name, "支出合同")
        self.assertEqual(facts[0].code, "BASE_CONTRACT_OUT")
        self.assertTrue(facts[0].noupdate)

    def test_xml_menu_template_and_explicit_module_identity_are_inventoried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "addons/mod/views/menu.xml"
            path.parent.mkdir(parents=True)
            path.write_text(
                """
<odoo>
  <record id="base.main_company" model="res.company">
    <field name="name">Company</field>
  </record>
  <menuitem id="menu_projects" name="项目" action="action_projects"/>
  <template id="login_page" name="Login Page"><div>Login</div></template>
</odoo>
""",
                encoding="utf-8",
            )
            facts, _ = audit.parse_xml_file(root, "mod", path)
        by_id = {fact.xmlid: fact for fact in facts}
        self.assertIn("base.main_company", by_id)
        self.assertEqual(by_id["mod.menu_projects"].model, "ir.ui.menu")
        self.assertEqual(by_id["mod.login_page"].model, "ir.ui.view")

    def test_csv_record_model_id_and_name_are_inventoried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "addons/mod/data/access.csv"
            path.parent.mkdir(parents=True)
            path.write_text(
                "id,name,model,group_id\naccess_one,Read project,project.project,base.group_user\n",
                encoding="utf-8",
            )
            facts = audit.parse_csv_file(root, "mod", path)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].xmlid, "mod.access_one")
        self.assertEqual(facts[0].model, "project.project")

    def test_seed_profile_and_step_are_discovered_without_importing_odoo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_root = root / "addons/seedmod"
            (module_root / "seed/steps").mkdir(parents=True)
            (module_root / "__manifest__.py").write_text(
                "{'name': 'seed', 'post_init_hook': 'post_init_hook', 'data': []}\n",
                encoding="utf-8",
            )
            (module_root / "hooks.py").write_text(
                "def post_init_hook(env):\n    env['sc.dictionary.item'].create({'name': 'x'})\n",
                encoding="utf-8",
            )
            (module_root / "seed/registry.py").write_text(
                "_PROFILES = {'base': ['dictionary_min']}\n",
                encoding="utf-8",
            )
            (module_root / "seed/steps/step_dictionary.py").write_text(
                "def run(env):\n    env['sc.dictionary.item'].create({'name': 'x'})\n"
                "register(SeedStep(name='dictionary_min', description='x', run=run))\n",
                encoding="utf-8",
            )
            manifest = audit.ModuleManifest("seedmod", module_root / "__manifest__.py", {
                "name": "seed",
                "post_init_hook": "post_init_hook",
                "data": [],
            })
            hooks = audit.hook_facts(root, manifest)
            seeds = audit.seed_facts(root, manifest)
        self.assertEqual(hooks[0].model, "sc.dictionary.item")
        self.assertEqual(seeds[0].model, "sc.dictionary.item")
        self.assertEqual(seeds[0].generation_time, "explicit_seed_execution")

    def test_placeholder_and_duplicate_rows_receive_provisional_remediation(self) -> None:
        facts = [
            self.fact("one", "基础项目类别"),
            self.fact("two", "基础项目类别"),
        ]
        audit.apply_classification(facts)
        self.assertEqual(facts[0].recommendation, "MERGE")
        self.assertIn("duplicate_model_name", facts[0].issues)
        self.assertIn("placeholder_name", facts[0].issues)

    def test_demo_and_acceptance_are_isolated_and_never_standard_layers(self) -> None:
        demo = self.fact("demo", "示例项目", module="smart_construction_demo")
        fixture = self.fact("fixture", "验收项目", module="smart_construction_acceptance_fixture")
        audit.apply_classification([demo, fixture])
        self.assertEqual((demo.data_layer, demo.recommendation), ("L5", "ISOLATE"))
        self.assertEqual((fixture.data_layer, fixture.recommendation), ("L6", "ISOLATE"))

    def test_ascii_only_business_label_is_flagged_for_normalization(self) -> None:
        fact = self.fact("days", "60 Days")
        audit.apply_classification([fact])
        self.assertIn("ascii_only_user_label", fact.issues)
        self.assertEqual(fact.recommendation, "NORMALIZE")

    def test_dynamic_producer_symbols_are_not_treated_as_user_labels(self) -> None:
        fact = self.fact("dynamic", "model.create")
        fact.generation_method = "model_initialization_logic"
        fact.name = "model.create"
        fact.xmlid = ""
        audit.apply_classification([fact])
        self.assertNotIn("ascii_only_user_label", fact.issues)
        self.assertNotEqual(fact.recommendation, "NORMALIZE")

    def test_model_logic_scanner_distinguishes_defaults_from_create_logic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_root = root / "addons/mod"
            (module_root / "models").mkdir(parents=True)
            (module_root / "__manifest__.py").write_text(
                "{'name': 'm', 'data': []}\n", encoding="utf-8"
            )
            (module_root / "models/item.py").write_text(
                "class Item:\n"
                "    _name = 'x.item'\n"
                "    def _default_name(self):\n"
                "        return 'x'\n"
                "    def create(self, vals):\n"
                "        return super().create(vals)\n",
                encoding="utf-8",
            )
            manifest = audit.read_manifest(root, "mod")
            facts = audit.model_logic_facts(root, {"mod": manifest}, ["mod"])
        methods = {fact.generation_method for fact in facts}
        self.assertIn("default_get_or_default_method", methods)
        self.assertIn("model_initialization_logic", methods)

    def test_generated_xmlid_bindings_are_inventoried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_root = root / "demo_addons/demo"
            module_root.mkdir(parents=True)
            (module_root / "__manifest__.py").write_text(
                "{'name': 'demo', 'data': []}\n", encoding="utf-8"
            )
            (module_root / "loader.py").write_text(
                "def load(env, record):\n"
                "    _bind_generated_demo_xmlid(env, 'generated_record', record)\n",
                encoding="utf-8",
            )
            manifest = audit.read_manifest(root, "demo")
            xmlids = audit.expected_generated_xmlids(root, manifest)
        self.assertEqual(xmlids, ["demo.generated_record"])

    def test_runtime_reconciliation_fails_closed_on_missing_and_foreign_xmlids(self) -> None:
        static = {
            "identity": {"head": "a", "source_digest": "b"},
            "module_sets": {
                "product_modules": ["product"],
                "demo_modules": ["product", "demo"],
            },
            "facts": [
                {"module": "product", "model": "x.item", "xmlid": "product.one"},
                {"module": "product", "model": "x.missing", "xmlid": "product.missing"},
            ],
        }
        runtime = {
            "module_state": {"product": {"state": "installed"}},
            "xmlids": [
                {"module": "product", "name": "one", "model": "x.item"},
                {"module": "smart_construction_demo", "name": "foreign", "model": "x.item"},
            ],
            "model_facts": [],
        }
        result = audit._reconcile("standard", static, runtime)
        self.assertFalse(result["summary"]["audit_complete"])
        self.assertFalse(result["summary"]["reconciliation_clean"])
        self.assertEqual(result["missing_source_xmlids"], ["product.missing"])
        self.assertEqual(
            result["forbidden_installed_xmlids"],
            ["smart_construction_demo.foreign"],
        )

    def test_runtime_readback_reuse_binds_source_data_not_commit_sha(self) -> None:
        readback = {
            "mode": "standard",
            "source_head": "a" * 40,
            "source_digest": "b" * 64,
            "expected_modules": ["product"],
            "cleanup": "removed",
        }
        self.assertTrue(
            audit.reusable_runtime_readback(
                readback,
                mode="standard",
                modules=["product"],
                source_digest="b" * 64,
            )
        )
        self.assertFalse(
            audit.reusable_runtime_readback(
                readback,
                mode="standard",
                modules=["product"],
                source_digest="c" * 64,
            )
        )

    def test_static_outputs_are_deterministic_for_same_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "addons/product"
            (module / "data").mkdir(parents=True)
            (root / "config/tenant").mkdir(parents=True)
            (module / "__manifest__.py").write_text(
                "{'name': 'p', 'data': ['data/item.xml']}\n",
                encoding="utf-8",
            )
            (module / "data/item.xml").write_text(
                "<odoo><record id='item' model='sc.dictionary.item'><field name='name'>项目</field></record></odoo>",
                encoding="utf-8",
            )
            (root / "config/tenant/module_sets.v1.json").write_text(
                '{"product_modules":["product"],"demo_modules":["product"],"acceptance_modules":["product"]}',
                encoding="utf-8",
            )
            # Source identity uses Git in the repository; only exercise the pure
            # inventory half here.
            facts, generated = audit.collect_static_facts(root)
        self.assertEqual([fact.xmlid for fact in facts], ["product.item"])
        self.assertEqual(generated["module_sets"]["product_modules"], ["product"])

    @staticmethod
    def fact(record_id: str, name: str, *, module: str = "smart_construction_core") -> audit.SourceFact:
        return audit.SourceFact(
            fact_id=record_id,
            module=module,
            model="sc.dictionary.item",
            xmlid=f"{module}.{record_id}",
            name=name,
            code="",
            source_file=f"addons/{module}/data/items.xml",
            source_ref=record_id,
            generation_method="xml",
            generation_time="module_install_and_upgrade",
            declared_count=1,
            installed_count=None,
            noupdate=False,
            effective_scope="model_declared",
            business_usage="",
            user_maintenance_entry="",
            upgrade_strategy="module_owned_update_on_upgrade",
            data_layer="",
            recommendation="",
        )


if __name__ == "__main__":
    unittest.main()
