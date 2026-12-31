from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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

    def test_odoo_acl_csv_model_id_reference_is_inventoried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "addons/mod/security/ir.model.access.csv"
            path.parent.mkdir(parents=True)
            path.write_text(
                'id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n'
                "access_sc_product_config,sc.product.config,"
                "model_sc_product_config,base.group_user,1,0,0,0\n"
                "access_ir_sequence,ir.sequence.read,base.model_ir_sequence,"
                "base.group_user,1,0,0,0\n",
                encoding="utf-8",
            )
            facts = audit.parse_csv_file(root, "mod", path)
        self.assertEqual(len(facts), 2)
        self.assertEqual({fact.model for fact in facts}, {"ir.model.access"})
        self.assertIn("target_model=sc.product.config", facts[0].issues)
        self.assertIn("target_model=ir.sequence", facts[1].issues)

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
                {"module": "product", "model": "res.company", "xmlid": "base.main_company"},
            ],
        }
        runtime = {
            "module_state": {
                "product": {"state": "installed"},
                "smart_construction_demo": {"state": "installed"},
            },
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
        self.assertEqual(
            result["forbidden_installed_modules"],
            ["smart_construction_demo"],
        )
        status_by_xmlid = {
            row["xmlid"]: row["reconciliation_status"]
            for row in result["record_facts"]
        }
        self.assertEqual(status_by_xmlid["product.one"], "installed")
        self.assertEqual(status_by_xmlid["product.missing"], "missing")
        self.assertEqual(status_by_xmlid["base.main_company"], "cross_module_overlay")

    def test_initialization_source_digest_includes_python_hook_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module_root = root / "addons/mod"
            (module_root / "models").mkdir(parents=True)
            (root / "config/tenant").mkdir(parents=True)
            manifest_path = module_root / "__manifest__.py"
            manifest_path.write_text(
                "{'name': 'm', 'data': []}\n",
                encoding="utf-8",
            )
            hook = module_root / "hooks.py"
            hook.write_text("INITIAL_VALUE = 1\n", encoding="utf-8")
            (root / "config/tenant/module_sets.v1.json").write_text(
                '{"product_modules":["mod"],"demo_modules":["mod"],'
                '"acceptance_modules":["mod"]}',
                encoding="utf-8",
            )
            manifest = audit.read_manifest(root, "mod")
            files = audit.initialization_source_files(root, {"mod": manifest}, ["mod"])
            first = audit.initialization_source_digest(root, files)
            hook.write_text("INITIAL_VALUE = 2\n", encoding="utf-8")
            second = audit.initialization_source_digest(root, files)
        self.assertIn("addons/mod/hooks.py", files)
        self.assertNotEqual(first, second)

    def test_payment_terms_are_reference_configuration(self) -> None:
        fact = self.fact("payment_60", "60天")
        fact.model = "account.payment.term"
        fact.source_file = "addons/smart_construction_core/data/default_payment_terms.xml"
        audit.apply_classification([fact])
        self.assertEqual(fact.data_layer, "L1")

    def test_forbidden_module_query_covers_pollution_surfaces(self) -> None:
        self.assertEqual(
            audit.forbidden_modules_for_mode("standard"),
            ["smart_construction_acceptance_fixture", "smart_construction_demo"],
        )
        self.assertEqual(
            audit.forbidden_modules_for_mode("demo"),
            ["smart_construction_acceptance_fixture"],
        )

    def test_demo_template_requires_installed_link_to_declared_variant(self):
        module = "smart_construction_demo"
        xmlid = module + ".rebar"
        static = {
            "identity": {"source_digest": "sample"},
            "module_sets": {"demo_modules": [module]},
            "facts": [{"module": module, "model": "product.product", "xmlid": xmlid}],
        }
        template = {"module": module, "name": "rebar_product_template", "model": "product.template", "res_id": 2}
        runtime = {
            "module_state": {module: {"state": "installed"}},
            "xmlids": [
                {"module": module, "name": "rebar", "model": "product.product", "product_tmpl_id": 2},
                template,
            ],
            "model_facts": [],
        }
        self.assertEqual(audit._reconcile("demo", static, runtime)["unexplained_database_orphan_xmlids"], [])
        template["res_id"] = 3
        self.assertEqual(audit._reconcile("demo", static, runtime)["unexplained_database_orphan_xmlids"],
                         [xmlid + "_product_template"])

    def test_disposable_demo_runs_release_before_profile_and_surfaces_seed_failure(self):
        with patch.object(audit, "_run", return_value=1) as run:
            result = audit._run_demo_seed(
                {"COMPOSE_PROJECT_NAME": "sc-local-clean"}, {},
                "sc_demo_init_audit_0123456789ab", Path("example"),
            )
        self.assertEqual(result, "failed")
        command = run.call_args.args[0]
        self.assertIn("SC_DEMO_SEED_STAGES=release_seed,profile", command)
        self.assertIn("SC_DEMO_SEED_PROFILE=demo_full", command)
        self.assertIn("DB_NAME=sc_demo_init_audit_0123456789ab", command)
        self.assertEqual(run.call_args.kwargs["stdin_text"], audit._demo_seed_plan()[1])
        program = audit._capture_program({"mode": "demo"}, "readback.json")
        compile(program, "<demo_readback>", "exec")
        self.assertIn("document.with_user(submitter).sudo(False).search_count", program)
        for section in ("daily_contracts", "demo_prices", "demo_documents", "demo_downloads", "demo_images",
                        "demo_showroom", "demo_role_history"):
            self.assertIn(f'payload["{section}"]', program)

    def test_disposable_demo_filestore_spans_install_seed_and_capture_only(self):
        db = "sc_demo_init_audit_0123456789ab"
        profile = {"COMPOSE_PROJECT_NAME": "sc-local-clean", "DB_USER": "sc_clean_odoo"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(audit, "_run", return_value=0) as run:
            output = Path(tmp)
            audit._install(profile, {}, mode="demo", database=db, modules=["base"], output=output)
            audit._run_demo_seed(profile, {}, db, output)
            (output / "capture-output").mkdir()
            (output / "capture-output/readback.json").write_text("{}")
            audit._capture_runtime(profile, {}, db, {"mode": "demo"}, output)
            for call in run.call_args_list:
                self.assertIn("--data-dir=/var/lib/odoo/" + db + " ", call.args[0][-1])
            self.assertEqual(audit._drop_database(profile, {}, db, output), "removed")
            self.assertEqual(run.call_args.args[0][-1], "/var/lib/odoo/" + db)
            run.reset_mock()
            with self.assertRaises(ValueError):
                audit._drop_database(profile, {}, "sc_demo", output)
            run.assert_not_called()
            run.side_effect = [0, 1]
            self.assertEqual(audit._drop_database(profile, {}, db, output), "failed")

    def test_demo_reuse_needs_completed_current_seed_chain(self):
        plan = dict(mode="demo", modules=["smart_construction_demo"], source_digest="d" * 64)
        readback = dict(mode="demo", expected_modules=plan["modules"], source_digest=plan["source_digest"],
                        cleanup="removed", seed_complete=True, seed_status="passed")
        self.assertFalse(audit.reusable_runtime_readback(readback, **plan))
        readback["demo_seed"] = audit._demo_seed_plan()[0]
        self.assertTrue(audit.reusable_runtime_readback(readback, **plan))
        readback["seed_complete"] = False
        readback["seed_status"] = "failed"
        self.assertFalse(audit.reusable_runtime_readback(readback, **plan))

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

    def test_static_check_never_rewrites_outputs_and_fails_on_drift(self) -> None:
        payload = {
            "schema": "sce.init_data_fact_inventory.v1",
            "identity": {"source_digest": "source-digest"},
            "facts": [],
            "summary": {
                "fact_rows": 0,
                "xml_records": 0,
                "csv_records": 0,
                "hook_producers": 0,
                "seed_producers": 0,
                "migration_producers": 0,
                "model_logic_producers": 0,
                "dynamic_unknown_count": 0,
                "initialization_source_files": 0,
                "by_layer": {},
                "by_recommendation": {},
                "by_module": {},
                "issue_counts": {},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(audit, "static_payload", return_value=payload):
                audit.write_static_outputs(root)
                paths = (
                    root / audit.STATIC_CSV.relative_to(audit.ROOT),
                    root / audit.STATIC_JSON.relative_to(audit.ROOT),
                    root / audit.STATIC_MD.relative_to(audit.ROOT),
                )
                before = {path: path.read_bytes() for path in paths}
                self.assertEqual(audit.check_static_outputs(root), payload)
                self.assertEqual(
                    {path: path.read_bytes() for path in paths},
                    before,
                )

                drifted = dict(payload)
                drifted["identity"] = {"source_digest": "changed"}
                with patch.object(audit, "static_payload", return_value=drifted):
                    with self.assertRaisesRegex(RuntimeError, "stale static outputs"):
                        audit.check_static_outputs(root)
                self.assertEqual(
                    {path: path.read_bytes() for path in paths},
                    before,
                )

    def test_static_commands_keep_check_and_write_boundaries(self) -> None:
        payload = {"summary": {"fact_rows": 0, "by_layer": {}, "by_recommendation": {}}}
        with patch.object(audit, "check_static_outputs", return_value=payload) as check, \
                patch.object(audit, "write_static_outputs", return_value=payload) as write, \
                patch("sys.stdout"):
            self.assertEqual(audit.main(["static"]), 0)
            check.assert_called_once_with()
            write.assert_not_called()
            check.reset_mock()
            self.assertEqual(audit.main(["write-static"]), 0)
            write.assert_called_once_with()
            check.assert_not_called()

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
