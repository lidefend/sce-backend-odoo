from pathlib import Path
import ast
import json
import runpy
import shutil
import subprocess
import tempfile
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from xml.etree import ElementTree

try:
    from scripts.ci import contract_mechanism_impact as impact, ci_risk_classifier as risk
except ImportError:
    import contract_mechanism_impact as impact
    import ci_risk_classifier as risk
from scripts.test.product_fact_scope_transport import decode_scope


class ContractMechanismImpactTests(unittest.TestCase):
    def test_withdrawn_action_group_overlay_and_retired_acl_have_distinct_obligations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            git("init", "-q")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "CI")
            module = Path("addons/smart_construction_core")
            owner = module / "views/actions.xml"
            overlay = module / "security/action_groups_patch.xml"
            acl = module / "security/ir.model.access.csv"
            for path in (owner, overlay, acl):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / module / "__manifest__.py").write_text(
                repr({"data": [str(path.relative_to(module)) for path in (owner, acl, overlay)]})
            )
            owning_source = (
                '<odoo><record id="window" model="ir.actions.act_window">'
                '<field name="res_model">sc.fixture</field>'
                '<field name="groups_id" eval="[(6, 0, [ref(\'group_current\')])]"/>'
                '</record></odoo>'
            )
            (root / owner).write_text(owning_source)
            callback = '<record id="callback" model="ir.actions.server"><field name="groups_id" eval="[]"/></record>'
            sync = '<function model="sc.approval.policy" name="sync_all_tier_definitions"/>'
            (root / overlay).write_text(
                '<odoo><data><record id="window" model="ir.actions.act_window">'
                '<field name="groups_id" eval="[(4, ref(\'group_old\'))]"/>'
                f'</record>{callback}{sync}</data></odoo>'
            )
            header = "id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n"
            current = "current,Current,model_fixture,group_current,1,0,0,0\n"
            old = "retired,Retired,model_fixture,group_old,1,1,1,1\n"
            (root / acl).write_text(header + current + old)
            git("add", ".")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD")
            (root / overlay).write_text(f"<odoo><data>{callback}{sync}</data></odoo>")
            (root / acl).write_text(header + current)
            paths = [str(overlay), str(acl)]
            scope = impact.native_configuration_scope(paths, root=root, base=base)
            self.assertNotIn("unresolved_fact_scope", scope)
            self.assertEqual(scope["selectors"], [impact.CONFIG_TEST_SELECTOR])
            self.assertEqual(scope["record_identities"][str(overlay)], [["callback", "ir.actions.server"]])
            self.assertEqual(scope["initialization_functions"][str(overlay)][0]["name"], "sync_all_tier_definitions")
            restored, = scope["restored_action_groups"][str(overlay)]
            self.assertEqual((restored["identity"], restored["owner_path"]), ("window", str(owner)))
            self.assertEqual(scope["retired_acls"][str(acl)], [{
                "identity": "retired", "model_ref": "model_fixture", "group_ref": "group_old",
            }])
            for broken_owner in ("<odoo/>", owning_source.replace("(6, 0, [ref('group_current')])", "(4, ref('group_current'))")):
                (root / owner).write_text(broken_owner)
                negative = impact.native_configuration_scope(paths, root=root, base=base)
                self.assertIn("record lifecycle requires explicit presence/absence mapping", negative["unresolved_fact_scope"])

    def test_removed_duplicate_is_scoped_when_a_later_complete_declaration_owns_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(root), *args],
                    text=True,
                ).strip()

            git("init", "-q")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "CI")
            module = Path("addons/smart_construction_core")
            earlier = module / "views/earlier.xml"
            owner = module / "views/owner.xml"
            for path in (earlier, owner):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / module / "__manifest__.py").write_text(repr({
                "data": [
                    str(earlier.relative_to(module)),
                    str(owner.relative_to(module)),
                ],
            }))
            complete_menu = """
              <menuitem id="shared" name="Shared"
                        parent="smart_construction_core.menu_sc_business_config_center"
                        action="smart_construction_core.action_sc_product_scenario_business_scope"
                        sequence="30"
                        groups="smart_construction_core.group_sc_cap_business_config_admin"/>
            """
            other_record = """
              <record id="other" model="ir.actions.server">
                <field name="name">Other</field>
              </record>
            """
            group_overlay = """
              <record id="shared" model="ir.ui.menu">
                <field name="groups_id"
                       eval="[(6, 0, [ref('smart_construction_core.group_sc_cap_business_config_admin')])]"/>
              </record>
            """
            (root / earlier).write_text(
                "<odoo>"
                + complete_menu
                + group_overlay
                + other_record
                + "</odoo>"
            )
            (root / owner).write_text("<odoo>" + complete_menu + "</odoo>")
            git("add", ".")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD")
            (root / earlier).write_text("<odoo>" + other_record + "</odoo>")

            scope = impact.native_configuration_scope(
                [str(earlier)],
                root=root,
                base=base,
            )
            self.assertNotIn("unresolved_fact_scope", scope)
            self.assertEqual(
                scope["record_identities"][str(earlier)],
                [["other", "ir.actions.server"]],
            )

            (root / owner).write_text(
                '<odoo><record id="shared" model="ir.ui.menu">'
                '<field name="groups_id" eval="[]"/>'
                '</record></odoo>'
            )
            rejected = impact.native_configuration_scope(
                [str(earlier)],
                root=root,
                base=base,
            )
            self.assertIn(
                "record lifecycle requires explicit presence/absence mapping",
                rejected["unresolved_fact_scope"],
            )

    def test_view_requires_its_exact_consumer_among_same_model_menus(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            select = runpy.run_path(str(module / "tests/configuration_fact_reconciliation.py"))[
                "select_configuration_consumer_rows"
            ]
        rows = [
            {"menu_xmlid": "demo.project", "action_xmlid": "demo.projects", "model": "project.project"},
            {"menu_xmlid": "demo.admin", "action_xmlid": "demo.settings", "model": "demo.requirement"},
        ]
        req = {"source": {"record_model": "ir.ui.view", "xmlid": "demo.read", "native_view_id": 17},
               "models": ["demo.requirement"]}
        with self.assertRaisesRegex(ValueError, "demo.read"):
            select(rows, requirements=[req], verified_native_views={18})
        self.assertEqual(select(rows, requirements=[req], verified_native_views={17})[1], [])
        req["menus"] = ["demo.project"]
        self.assertEqual(select(rows, requirements=[req])[1], rows[:1])

    def test_static_method_action_references_cover_helpers_and_declared_relations(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            extract = runpy.run_path(
                str(module / "tests/configuration_fact_reconciliation.py")
            )["static_method_action_references"]

        refs, helpers, related = extract(
            """
            def action_open_wbs(self):
                return self.action_open_exec_wbs()
            """
        )
        self.assertEqual(refs, frozenset())
        self.assertIn("action_open_exec_wbs", helpers)
        self.assertEqual(related, frozenset())

        refs, helpers, related = extract(
            """
            def _exec_structure_action(self):
                window = self.env.ref(
                    "smart_construction_core.action_exec_structure_wbs"
                )
                return self.project_id._action_open_related(
                    "smart_construction_core.action_project_wbs"
                )
            """
        )
        self.assertEqual(refs, frozenset({
            "smart_construction_core.action_exec_structure_wbs",
            "smart_construction_core.action_project_wbs",
        }))
        self.assertEqual(helpers, frozenset())
        self.assertEqual(related, frozenset())

        refs, helpers, related = extract(
            """
            def action_open_wbs_planning(self):
                return self.project_id.with_context(
                    boq_version_id=self.id
                ).action_open_wbs_planning()
            """
        )
        self.assertEqual(refs, frozenset())
        self.assertEqual(helpers, frozenset())
        self.assertIn(("project_id", "action_open_wbs_planning"), related)

        refs, helpers, related = extract(
            """
            def unrelated_same_model_navigation(self):
                return self.env["construction.work.breakdown"].search([])
            """
        )
        self.assertEqual((refs, helpers, related), (
            frozenset(),
            frozenset(),
            frozenset(),
        ))

    def test_button_consumption_binds_the_formal_source_page(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            namespace = runpy.run_path(
                str(module / "tests/configuration_fact_reconciliation.py")
            )
        mixin = namespace["ConfigurationFactReconciliationMixin"]

        target_action = SimpleNamespace(
            _name="ir.actions.act_window",
            id=31,
            ids=(31,),
            res_model="construction.work.breakdown",
        )
        target_menu = SimpleNamespace(
            _name="ir.ui.menu",
            active=True,
            action=target_action,
        )
        page_action = SimpleNamespace(
            _name="ir.actions.act_window",
            id=11,
            ids=(11,),
            res_model="project.project",
        )
        page_menu = SimpleNamespace(
            _name="ir.ui.menu",
            active=True,
            action=page_action,
        )
        unrelated_action = SimpleNamespace(
            _name="ir.actions.act_window",
            id=41,
            ids=(41,),
            res_model="construction.work.breakdown",
        )
        unrelated_menu = SimpleNamespace(
            _name="ir.ui.menu",
            active=True,
            action=unrelated_action,
        )
        records = {
            "smart_construction_core.menu_project":
                page_menu,
            "smart_construction_core.action_project":
                page_action,
            "smart_construction_core.menu_unrelated":
                unrelated_menu,
            "smart_construction_core.action_unrelated":
                unrelated_action,
            "smart_construction_core.menu_project_wbs":
                target_menu,
            "smart_construction_core.action_project_wbs":
                target_action,
        }

        class Probe:
            pass

        probe = Probe()
        probe.env = SimpleNamespace(
            ref=lambda xmlid, **kwargs: records.get(xmlid, False),
        )
        probe._configuration_resolve_action_reference = (
            mixin._configuration_resolve_action_reference.__get__(probe)
        )
        probe._configuration_optional_ref = (
            mixin._configuration_optional_ref.__get__(probe)
        )
        rows = [
            {
                "menu_xmlid": "smart_construction_core.menu_project",
                "action_xmlid": "smart_construction_core.action_project",
                "model": "project.project",
            },
            {
                "menu_xmlid": "smart_construction_core.menu_unrelated",
                "action_xmlid": "smart_construction_core.action_unrelated",
                "model": "construction.work.breakdown",
            },
        ]
        probe._configuration_button_reference_index = lambda: {}
        probe._configuration_button_source_pages = (
            lambda pages, *, action_ids=(), view_ids=(),
                   menu_action_ids=(), reference_index=None:
            [pages[0][0]]
            if (
                target_action.id in action_ids
                or 77 in view_ids
                or target_action.id in menu_action_ids
            )
            else []
        )
        requirements = [
            {
                "source": {
                    "record_model": "ir.actions.act_window",
                    "xmlid": "smart_construction_core.action_project_wbs",
                },
                "actions": ["smart_construction_core.action_project_wbs"],
                "menus": [],
            },
            {
                "source": {
                    "record_model": "ir.ui.view",
                    "xmlid": "smart_construction_core.view_project_wbs",
                    "native_view_id": 77,
                },
                "actions": [],
                "menus": [],
            },
            {
                "source": {
                    "record_model": "ir.ui.menu",
                    "xmlid": "smart_construction_core.menu_project_wbs",
                },
                "actions": [],
                "menus": ["smart_construction_core.menu_project_wbs"],
            },
            {
                "source": {
                    "record_model": "ir.ui.view",
                    "xmlid": "smart_construction_core.view_unreferenced",
                    "native_view_id": 99,
                },
                "actions": [],
                "menus": [],
            },
        ]
        mixin._resolve_button_action_consumers(probe, requirements, rows)
        self.assertEqual(
            requirements[0]["menus"],
            ["smart_construction_core.menu_project"],
        )
        self.assertEqual(
            requirements[1]["menus"],
            ["smart_construction_core.menu_project"],
        )
        self.assertIn(
            "smart_construction_core.menu_project",
            requirements[2]["menus"],
        )
        self.assertEqual(requirements[3]["menus"], [])

    def test_changed_action_compiles_without_menu_consumer(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            namespace = runpy.run_path(
                str(module / "tests/configuration_fact_reconciliation.py")
            )
        mixin = namespace["ConfigurationFactReconciliationMixin"]
        action = SimpleNamespace(
            _name="ir.actions.act_window",
            id=91,
            res_model="construction.work.breakdown",
            get_external_id=lambda: {
                91: "smart_construction_core.action_unlisted",
            },
        )
        probe = SimpleNamespace(
            env=SimpleNamespace(
                ref=lambda xmlid, **kwargs: action
                if xmlid == "smart_construction_core.action_unlisted"
                else False,
            )
        )
        probe._configuration_resolve_action_reference = (
            mixin._configuration_resolve_action_reference.__get__(probe)
        )
        probe._configuration_optional_ref = (
            mixin._configuration_optional_ref.__get__(probe)
        )
        requirements = [{
            "source": {
                "record_model": "ir.actions.act_window",
                "xmlid": "smart_construction_core.action_unlisted",
            },
            "actions": ["smart_construction_core.action_unlisted"],
            "menus": [],
        }]
        rows = mixin._configuration_add_changed_action_rows(
            probe,
            requirements,
            [],
        )
        self.assertEqual(rows, [{
            "menu_xmlid": (
                "action:smart_construction_core.action_unlisted"
            ),
            "action_xmlid": "smart_construction_core.action_unlisted",
            "model": "construction.work.breakdown",
        }])
        self.assertEqual(requirements[0]["menus"], [])

    def test_locked_configuration_mechanism_inherits_final_contract_result(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            helper = runpy.run_path(
                str(module / "tests/configuration_fact_reconciliation.py")
            )["configuration_mechanism_is_locked"]
        locked = {
            "reason": "native_configuration_facts_with_locked_mechanism",
            "mechanism_changed": False,
            "contract_generation_changed": False,
            "runtime_dispatch_changed": False,
            "mechanism_evidence_status": "reuse_confirmed_mechanism_baseline",
            "alignment": "inherited_locked_mechanism",
        }
        self.assertTrue(helper(locked))
        for key, value in (
            ("mechanism_changed", True),
            ("contract_generation_changed", True),
            ("runtime_dispatch_changed", True),
            ("mechanism_evidence_status", "unverified"),
            ("alignment", "revalidation_required"),
        ):
            changed = dict(locked)
            changed[key] = value
            self.assertFalse(helper(changed))
        for key in (
            "runtime_dispatch_changed",
            "mechanism_evidence_status",
        ):
            missing = dict(locked)
            missing.pop(key)
            self.assertFalse(helper(missing))
        self.assertFalse(helper({"reason": "mechanism_changed"}))
        self.assertFalse(helper(None))

    def test_noncanonical_test_helper_does_not_trigger_product_fact_orm(self):
        self.assertIsNone(impact.product_fact_closure_scope([
            (
                "addons/smart_construction_core/tests/"
                "configuration_fact_reconciliation.py"
            ),
        ]))

    def test_product_fact_consumers_ignore_native_and_scenario_menus(self):
        module = impact.ROOT / "addons/smart_construction_core"
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
        }):
            namespace = runpy.run_path(
                str(module / "tests/configuration_fact_reconciliation.py")
            )
        mixin = namespace["ConfigurationFactReconciliationMixin"]
        action = SimpleNamespace(
            _name="ir.actions.act_window",
            id=71,
            res_model="construction.wbs.plan",
            get_external_id=lambda: {
                71: "smart_construction_core.action_construction_wbs_plan",
            },
        )

        def menu(menu_id, xmlid):
            return SimpleNamespace(
                id=menu_id,
                _name="ir.ui.menu",
                active=True,
                action=action,
                get_external_id=lambda: {menu_id: xmlid},
            )

        menus = [
            menu(81, "smart_construction_core.menu_sc_wbs_plan_version"),
            menu(82, "project.menu_project_wbs_plan"),
            menu(83, "smart_construction_scene.menu_scene_wbs_plan"),
            menu(84, "sce_customer_sample.menu_customer_wbs_plan"),
        ]

        class MenuModel:
            @staticmethod
            def search(_domain):
                return menus

        probe = SimpleNamespace(
            env={"ir.ui.menu": MenuModel()},
            assertEqual=self.assertEqual,
            assertTrue=self.assertTrue,
        )
        rows = mixin._configuration_product_fact_rows(probe)
        self.assertEqual(
            rows,
            [
                {
                    "menu_xmlid": (
                        "smart_construction_core."
                        "menu_sc_wbs_plan_version"
                    ),
                    "action_xmlid": (
                        "smart_construction_core."
                        "action_construction_wbs_plan"
                    ),
                    "model": "construction.wbs.plan",
                },
                {
                    "menu_xmlid": (
                        "sce_customer_sample.menu_customer_wbs_plan"
                    ),
                    "action_xmlid": (
                        "smart_construction_core."
                        "action_construction_wbs_plan"
                    ),
                    "model": "construction.wbs.plan",
                },
            ],
        )

    def test_material_auxiliary_windows_select_only_their_formal_parent_action(self):
        module = impact.ROOT / "addons/smart_construction_core"
        source = "views/core/material_acceptance_views.xml"
        views = ElementTree.parse(module / source)
        menus = ElementTree.parse(module / "views/menu_business_taxonomy.xml")
        prefix = "smart_construction_core."
        records = {}
        for record in views.findall("record"):
            records[prefix + record.get("id")] = SimpleNamespace(
                model=record.findtext("field[@name='model']"),
                res_model=record.findtext("field[@name='res_model']"), id=record.get("id"),
            )
        for menu in menus.findall(".//menuitem[@action]"):
            if menu.get("action") in records:
                records[prefix + menu.get("id")] = SimpleNamespace(action=records[menu.get("action")])
        # Use the installed selector and real entry matrix, with XML records in place of the ORM.
        with patch.dict(sys.modules, {
            "lxml": SimpleNamespace(etree=ElementTree),
            "odoo.addons.smart_core.delivery.edition_release_snapshot_service": SimpleNamespace(
                EditionReleaseSnapshotService=Mock(),
            ),
            "odoo.tools.safe_eval": SimpleNamespace(safe_eval=Mock()),
            "odoo.modules.module": SimpleNamespace(get_module_path=lambda name: str(module)),
        }):
            namespace = runpy.run_path(str(module / "tests/configuration_fact_reconciliation.py"))
            mixin = namespace["ConfigurationFactReconciliationMixin"]
            probe = type("Probe", (mixin, unittest.TestCase), {})()
            probe.env = SimpleNamespace(ref=records.__getitem__)
            mapping = namespace["CONFIGURATION_AUXILIARY_CONSUMERS"]
            formal_parent_menus = {
                prefix + "menu_sc_material_inbound",
                prefix + "menu_sc_material_purchase_request",
                prefix + "menu_sc_material_rfq",
                prefix + "menu_sc_funding_plan_summary",
                prefix + "menu_payment_ledger",
            }

            def product_fact_rows():
                rows = []
                for menu_xmlid, menu in records.items():
                    if menu_xmlid not in formal_parent_menus:
                        continue
                    action = getattr(menu, "action", None)
                    if not action:
                        continue
                    action_xmlid = next(
                        (
                            key
                            for key, value in records.items()
                            if value is action
                        ),
                        "",
                    )
                    model = getattr(action, "res_model", None)
                    if not action_xmlid or not model:
                        continue
                    rows.append({
                        "menu_xmlid": menu_xmlid,
                        "action_xmlid": action_xmlid,
                        "model": model,
                    })
                return rows

            probe._configuration_product_fact_rows = product_fact_rows
            probe._configuration_add_changed_action_rows = (
                lambda requirements, rows: rows
            )

            def selected(identity, model):
                _, rows = probe._configuration_consumer_rows({}, [(source, identity, model)])
                return [(row["menu_xmlid"], row["action_xmlid"]) for row in rows]

            for parent, children in (
                ("inbound", ("warehouse_receipt_form", "backorder_form")),
                ("purchase_request", ("purchase_request_line_item",)),
                ("rfq", ("rfq_line_item",)),
            ):
                menu_id = "menu_sc_material_" + parent
                menu, = menus.findall(f".//menuitem[@id='{menu_id}']")
                expected = [(prefix + menu_id, menu.get("action"))]
                for suffix in children:
                    view_id = "view_sc_material_" + suffix
                    sources = [(view_id, "ir.ui.view")]
                    window = "action_sc_material_" + suffix.removesuffix("_form")
                    binding, = views.findall(f"record[@id='{window}']/field[@name='view_id']")
                    self.assertEqual(binding.get("ref"), view_id)
                    self.assertEqual(records[prefix + window].res_model, records[prefix + view_id].model)
                    sources.append((window, "ir.actions.act_window"))
                    rule = mapping[records[prefix + view_id].model]
                    for identity, model in sources:
                        with self.subTest(source=identity):
                            self.assertEqual(selected(identity, model), expected)
                            with patch.dict(rule, sources=()), self.assertRaisesRegex(AssertionError, identity):
                                selected(identity, model)
                            wrong = "rfq" if parent != "rfq" else "purchase_request"
                            with patch.dict(rule, parent_action=prefix + "action_sc_material_" + wrong):
                                with self.assertRaisesRegex(AssertionError, identity):
                                    selected(identity, model)

            source = "wizard/funding_authority_wizard_views.xml"
            wizards = ElementTree.parse(module / source)
            ledger = ElementTree.parse(module / "views/core/payment_ledger_views.xml")
            for parent, menu_id, window in (
                (menus, "menu_sc_funding_plan_summary", "action_project_funding_baseline_transition_wizard"),
                (ledger, "menu_payment_ledger", "action_payment_ledger_funding_allocation_wizard"),
            ):
                menu, = parent.findall(f".//menuitem[@id='{menu_id}']")
                action_id = prefix + menu.get("action").removeprefix(prefix)
                node, = wizards.findall(f"record[@id='{window}']")
                model = node.findtext("field[@name='res_model']")
                records[action_id] = SimpleNamespace(
                    id=action_id,
                    res_model=model,
                )
                records[prefix + menu_id] = SimpleNamespace(
                    action=records[action_id],
                )
                records[prefix + window] = SimpleNamespace(id=window, res_model=model)
                self.assertEqual(selected(window, "ir.actions.act_window"), [(prefix + menu_id, action_id)])
                with patch.dict(mapping[model], sources=()), self.assertRaisesRegex(AssertionError, window):
                    selected(window, "ir.actions.act_window")

    def test_large_configuration_scope_survives_real_child_process(self):
        from scripts.test.product_fact_scope_transport import encode_scope
        root = Path(__file__).resolve().parents[2]
        source = root / "addons/smart_construction_core/tests/configuration_fact_reconciliation.py"
        reader = next(node for node in ast.parse(source.read_text()).body
                      if isinstance(node, ast.FunctionDef) and node.name == "configuration_fact_scope")
        raw = json.dumps({"paths": ["配置审批"] * 20000}, ensure_ascii=False)
        wire = encode_scope(raw)
        self.assertGreater(len(raw.encode()), 131072)
        self.assertLess(len(wire.encode()), 65536)
        driver = root / "scripts/test/odoo_ordered_tests.py"
        # Execute the actual driver with a stub CLI. Process creation would
        # raise E2BIG if the driver re-exported the uncompressed value.
        code = """
import json, os, runpy, subprocess, sys, types
sys.path.insert(0, os.path.dirname(sys.argv[1]))
def main():
    assert configuration_fact_scope() == {"paths": ["配置审批"] * 20000}
    subprocess.run([sys.executable, "-c", "pass"], check=True)
odoo = types.ModuleType("odoo")
odoo.cli = types.ModuleType("odoo.cli")
odoo.cli.main = main
sys.modules.update({"odoo": odoo, "odoo.cli": odoo.cli})
runpy.run_path(sys.argv[1], run_name="__main__")
"""
        subprocess.run([sys.executable, "-c", ast.unparse(reader) + "\n" + code, str(driver)],
                       env={"SC_CONFIGURATION_FACT_SCOPE": wire, "SC_TEST_ORDER": "forward",
                            "SC_TEST_ORDER_SEED": "1"}, check=True)

    def test_native_widget_scope_follows_installed_record_types_and_manifest(self):
        self.assertIsNone(impact.product_fact_closure_scope(["docs/product/notes.md"]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(["git", *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()

            git("init", "-q")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "CI")
            module = "addons/smart_construction_core"
            manifest = root / module / "__manifest__.py"
            files = {
                "views/purchase.xml": ("fixture_purchase", "ir.actions.act_window", "purchase.order"),
                "wizard/organization.xml": ("fixture_org_wizard", "ir.ui.view", "sc.organization.template.wizard"),
                "wizard/rfq.xml": ("fixture_rfq_wizard", "ir.ui.view", "material.plan.to.rfq.wizard"),
                "wizard/rfq_action.xml": ("fixture_rfq_action", "ir.actions.act_window", "material.plan.to.rfq.wizard"),
                "native/inherited.xml": ("fixture_inherited", "ir.ui.view", "purchase.order"),
            }
            def write_manifest(names):
                manifest.write_text(repr({"data": names}))

            def write_xml(relative, label):
                identity, model, value = files[relative]
                path = root / module / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    f'<odoo><record id="{identity}" model="{model}">'
                    f'<field name="name">{label}</field><field name="model">{value}</field>'
                    '</record></odoo>'
                )

            first = list(files)[:-1]
            for path in files:
                write_xml(path, "before")
            write_manifest(first)
            git("add", ".")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD")

            for changed, manifest_data, expected, expanded in (
                ([first[0]], first, {"fixture_purchase"}, False),
                ([first[1]], first, {"fixture_org_wizard"}, False),
                (first[:2], first, {"fixture_purchase", "fixture_org_wizard"}, False),
                ([first[2]], first, {"fixture_rfq_wizard"}, False),
                ([first[3]], first, {"fixture_rfq_action"}, False),
                ([first[0], first[2]], first, {"fixture_purchase", "fixture_rfq_wizard"}, False),
                ([], list(files), {"fixture_inherited"}, False),
                ([], [first[1], first[0], *first[2:]], {"fixture_purchase", "fixture_org_wizard"}, False),
                ([], [first[0], *first[2:]], {"fixture_org_wizard"}, True),
            ):
                with self.subTest(changed=changed, manifest_data=manifest_data):
                    for path in files:
                        write_xml(path, "after" if path in changed else "before")
                    write_manifest(manifest_data)
                    paths = [f"{module}/{path}" for path in changed]
                    if manifest_data != first:
                        paths.append(f"{module}/__manifest__.py")
                    scope = impact.product_fact_closure_scope(paths, root=root, base=base)
                    self.assertEqual(scope["selectors"], [impact.CONFIG_TEST_SELECTOR])
                    configuration = scope["configuration_fact_scope"]
                    self.assertEqual(configuration["target"], impact.CONFIG_TARGET)
                    widget = configuration["native_widget_impact"]
                    self.assertEqual({row[0].split(".")[-1] for row in widget["records"]}, expected)
                    self.assertEqual(bool(widget.get("expand")), expanded)

            (root / module / first[1]).write_text("<invalid")
            paths = [f"{module}/{first[0]}", f"{module}/{first[1]}"]
            write_manifest(first)
            scope = impact.product_fact_closure_scope(paths, root=root, base=base)
            self.assertEqual(scope["configuration_fact_scope"]["native_widget_impact"]["expand"],
                             "unmapped_native_configuration")

    def test_new_module_native_widget_scope_uses_only_installed_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", "-c", "user.email=ci@example.invalid",
                                                "-c", "user.name=CI", *args], cwd=root, text=True).strip()

            git("init", "-q")
            git("commit", "--allow-empty", "-qm", "before addon")
            base = git("rev-parse", "HEAD")
            module = root / "addons/partner_extra"
            module.mkdir(parents=True)
            manifest = module / "__manifest__.py"
            manifest.write_text(repr({"depends": ["base"], "data": ["views.xml"]}))
            (module / "views.xml").write_text("""<odoo>
                <menuitem id="contacts" action="base.action_partner_form"/>
                <record id="view_tags" model="ir.ui.view">
                    <field name="model">res.partner</field>
                    <field name="inherit_id" ref="base.view_partner_form"/>
                    <field name="arch" type="xml">
                        <field name="name" position="after"><field name="category_id" widget="many2many_tags"/></field>
                    </field>
                </record>
            </odoo>""")
            (module / "unused.xml").write_text('<odoo><menuitem id="unused"/></odoo>')
            git("add", ".")
            git("commit", "-qm", "install partner extension")
            paths = git("diff", "--name-only", base, "HEAD").splitlines()
            for head in ("WORKTREE", git("rev-parse", "HEAD")):
                plan = impact.product_fact_closure_scope(paths, root=root, base=base, head=head)
                self.assertEqual(plan["selectors"], [impact.CONFIG_TEST_SELECTOR])
                self.assertEqual(plan["configuration_fact_scope"]["native_widget_impact"], {
                    "records": [["partner_extra.contacts", "ir.ui.menu"], ["partner_extra.view_tags", "ir.ui.view"]],
                })
            for baseline, data in (("f" * 40, ["views.xml"]), (base, "views.xml")):
                manifest.write_text(repr({"data": data}))
                scope = impact.native_widget_impact(None, paths, root=root, base=baseline)
                self.assertEqual(scope["native_widget_impact"]["expand"], "unmapped_native_configuration")

    def test_composed_scene_checks_external_window_effective_view(self):
        selector = self._widget_selector()
        menu = "partner_extra.contacts"
        view = "partner_extra.view_tags"
        scope = {"native_widget_impact": {"records": [[menu, "ir.ui.menu"], [view, "ir.ui.view"]]}}
        action = SimpleNamespace(id=9, type="ir.actions.act_window", _name="ir.actions.act_window",
                                 res_model="res.partner", views=[(False, "form")], exists=lambda: True,
                                 get_external_id=lambda: {9: "base.action_partner_form"})
        records = {
            menu: SimpleNamespace(id=7, _name="ir.ui.menu", action=action, exists=lambda: True),
            view: SimpleNamespace(_name="ir.ui.view", model="res.partner", exists=lambda: True),
            "base.action_partner_form": action,
        }
        env = MagicMock()
        env.ref.side_effect = lambda key, **kw: records.get(key, False)
        partner = SimpleNamespace(_fields={}, _transient=False, get_view=Mock())
        env.registry.models = {"res.partner": partner}
        actions = Mock()
        actions.sudo.return_value.browse.return_value = action
        policy = MagicMock()
        policy.__len__.return_value = 1
        policy.to_runtime_dict.return_value = {"product_key": "construction.standard", "menu_groups": [
            {"menus": [{"menu_key": "unrelated", "menu_xmlid": "other.unrelated"}]},
        ]}
        policies = Mock()
        policies.search.return_value = policy
        models = {"sc.product.policy": policies, "ir.actions.actions": actions,
                  "ir.actions.act_window": actions, "res.partner": partner}
        env.__getitem__.side_effect = models.__getitem__
        env.__contains__.side_effect = models.__contains__
        probe = SimpleNamespace(env=env, assertEqual=self.assertEqual, assertTrue=self.assertTrue,
                                assertFalse=self.assertFalse)
        composition = {"scenarios": [{"key": "directory", "bindings": [{"menu_key": menu}]}]}
        # Only substitute installed inputs. Use the release service's real selection and registry.
        with patch.dict(sys.modules):
            bridge = runpy.run_path(str(impact.ROOT / "addons/smart_core/tests/test_release_preflight_target_validation.py"))
            hooks = bridge["COMPOSITION"]
            service = bridge["TARGET"].EditionReleaseSnapshotService
            with patch.object(hooks, "normalize_product_policy_for_env", side_effect=lambda env, row: row), \
                    patch.object(hooks, "call_extension_hook_first", return_value=composition), \
                    patch.object(service, "_project_release_action_view", return_value=None) as projection:
                partner.get_view.return_value = {"id": 77, "arch": '<form><field name="name"/></form>'}
                result = selector(probe, scope)
                self.assertEqual((result["mode"], result["menus"], result["total"]), ("incremental", [menu], 2))
                partner.get_view.assert_called_once_with(view_id=False, view_type="form", action_id=9)
                for widget, error in (("many2many_tags", "SOURCE_ACTION_CONTRACT_UNRESOLVED"),
                                      ("unknown_partner_widget", "SOURCE_ACTION_WIDGET_UNSUPPORTED")):
                    partner.get_view.return_value = {
                        "id": 77, "arch": f'<form><field name="category_id" widget="{widget}"/></form>',
                    }
                    with self.assertRaisesRegex(AssertionError, error):
                        selector(probe, scope)
                projection.assert_called_once_with(env, action, "form")
                receipt = json.loads(selector.__globals__["print"].call_args.args[0].split("=", 1)[1])
                self.assertEqual(receipt["source_modules"], ["partner_extra"])
                issue, = receipt["issues"]
                self.assertTrue(issue["blocking"])
                self.assertIn("res.partner / form(77)", issue["message"])
                self.assertIn("category_id unknown_partner_widget", issue["message"])
                self.assertEqual(issue["menu_xmlid"], menu)
                self.assertEqual(issue["action_xmlid"], "base.action_partner_form")
                self.assertEqual(issue["scene_keys"], ["directory"])
                partner.get_view.side_effect = LookupError()
                with self.assertRaisesRegex(AssertionError, "SOURCE_ACTION_VIEW_UNRESOLVED"):
                    selector(probe, scope)
                partner.get_view.side_effect = None
                del records[view]
                with self.assertRaisesRegex(AssertionError, "unresolved_installed_record"):
                    selector(probe, scope)

                partner.get_view.reset_mock()
                del records[menu]
                with self.assertRaisesRegex(AssertionError, "unresolved_installed_record"):
                    selector(probe, {"native_widget_impact": {"records": [[menu, "ir.ui.menu"]]}})
                partner.get_view.assert_not_called()

    def _widget_selector(self):
        # Run the installed selector with an in-memory recordset boundary; no new
        # ORM selector is needed to exercise the scope decision.
        path = impact.ROOT / "addons/smart_construction_core/tests/configuration_fact_reconciliation.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        mixin = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                     and node.name == "ConfigurationFactReconciliationMixin")
        entry = next(node for node in mixin.body if isinstance(node, ast.FunctionDef)
                     and node.name == "assert_incremental_native_widget_support")
        scope = {"perf_counter": lambda: 0, "json": json, "CONFIGURATION_MODULE": impact.CONFIG_MODULE,
                 "CONFIGURATION_AUXILIARY_CONSUMERS": {},
                 "print": Mock()}
        exec(compile(ast.Module(body=[entry], type_ignores=[]), str(path), "exec"), scope)
        return scope[entry.name]

    def test_widget_scope_never_expands_unresolved_targets_to_all_pages(self):
        selector = self._widget_selector()
        purchase = "fixture.purchase"
        home = "fixture.home"
        unknown = "fixture.missing"
        action = SimpleNamespace(_name="ir.actions.act_window", res_model="purchase.order")
        menus = {
            purchase: SimpleNamespace(_name="ir.ui.menu", action=action, exists=lambda: True),
            home: SimpleNamespace(_name="ir.ui.menu", action=False, exists=lambda: True),
        }
        env = MagicMock()
        env.ref.side_effect = lambda xmlid, **kwargs: menus.get(xmlid, False)
        policy = MagicMock()
        policy.__len__.return_value = 1
        policy.to_runtime_dict.return_value = {}
        env.__getitem__.return_value.search.return_value = policy
        wizard_model = "material.plan.to.rfq.wizard"
        wizard_view = "smart_construction_core.view_material_plan_to_rfq_wizard"
        wizard_action = "smart_construction_core.action_material_plan_to_rfq_wizard"
        rfq = SimpleNamespace(_name="ir.actions.act_window", id=98, res_model=wizard_model,
                              exists=lambda: True, get_external_id=lambda: {98: wizard_action})
        menus[wizard_action] = rfq
        menus[wizard_view] = SimpleNamespace(_name="ir.ui.view", model=wizard_model, exists=lambda: True)
        env.registry.models = {}
        env.__contains__.side_effect = lambda model: model == wizard_model
        env[wizard_model]._transient = True
        action_model = Mock()
        action_model.search.return_value = [rfq]
        env.__getitem__.side_effect = lambda model: (
            action_model if model == "ir.actions.act_window" else env.__getitem__.return_value
        )
        service = Mock()
        service._widget_release_targets.return_value = [{"menu_xmlid": purchase}, {"menu_xmlid": home}]
        service._source_target_issues.return_value = []
        renderer = "odoo.addons.smart_core.delivery.edition_release_snapshot_service"
        with patch.dict(sys.modules, {renderer: SimpleNamespace(EditionReleaseSnapshotService=lambda env: service)}):
            for inputs, records, expected, standalone in (
                ([purchase], [], ("incremental", 1), []),
                ([unknown], [], ("no_formal_consumer", 0), []),
                ([purchase, unknown], [], ("incremental", 1), []),
                ([purchase, home], [], ("incremental", 1), []),
                ([home], [], ("no_formal_consumer", 0), []),
                ([], [[wizard_view, "ir.ui.view"]], ("incremental", 1), [wizard_action]),
                ([], [[wizard_action, "ir.actions.act_window"]], ("incremental", 1), [wizard_action]),
                ([purchase], [[wizard_view, "ir.ui.view"]], ("incremental", 2), [wizard_action]),
            ):
                with self.subTest(inputs=inputs, records=records):
                    probe = SimpleNamespace(env=env, assertEqual=self.assertEqual,
                                            assertTrue=self.assertTrue, assertFalse=self.assertFalse)
                    result = selector(probe, {"native_widget_impact": {"menus": inputs, "records": records}})
                    self.assertEqual((result["mode"], result["entries"]), expected)
                    self.assertEqual(result["standalone_actions"], standalone)
            action_model.search.return_value = []
            with self.assertRaisesRegex(AssertionError, "unresolved_wizard_action"):
                selector(probe, {"native_widget_impact": {
                    "menus": [purchase], "records": [[wizard_view, "ir.ui.view"]],
                }})
            menus.pop(wizard_action)
            with self.assertRaisesRegex(AssertionError, f"{wizard_action}.*unresolved_installed_record"):
                selector(probe, {"native_widget_impact": {
                    "menus": [purchase], "records": [[wizard_action, "ir.actions.act_window"]],
                }})

    def test_new_or_changed_formal_entry_selects_its_menu_identity(self):
        from xml.sax.saxutils import quoteattr

        def declaration(rows):
            return ("<odoo><data><function name='sync_construction_menu_product_policies'>"
                    f"<value eval={quoteattr(repr({'entries': rows}))}/></function></data></odoo>")

        one = {"menu_xmlid": "fixture.first", "release_state": "preview"}
        same = {"menu_xmlid": "fixture.unchanged", "release_state": "released"}
        new = {"menu_xmlid": "fixture.new", "release_state": "released"}
        before = declaration([one, same])
        after = declaration([same, {**one, "release_state": "released"}, new])
        self.assertEqual(impact._widget_entry_changes(before, after), ["fixture.first", "fixture.new"])

    def test_business_regressions_follow_changed_owners_only(self):
        def selected(*paths):
            closure = impact.product_fact_closure_scope(
                ["addons/smart_construction_core/" + path for path in paths],
            )
            self.assertEqual(closure["selectors"], [impact.CONFIG_TEST_SELECTOR])
            return set((closure["configuration_fact_scope"] or {}).get("business_regressions", []))

        self.assertEqual(selected("tests/test_scenario_direct_entry_initialization.py"), set())
        self.assertEqual(selected("tests/contract_duties.py"), {"contract_duties"})
        self.assertEqual(selected("models/core/hr_payroll_document.py"), {"payroll"})
        self.assertEqual(selected("views/core/payment_request_report.xml"), {"payment_amount", "payment_print"})
        self.assertEqual(selected("models/core/payment_request_line.py"), {"payment_amount"})
        self.assertEqual(selected("models/support/runtime_user_management.py", "models/core/hr_payroll_document.py"),
                         {"employee", "enterprise", "payroll"})
        self.assertIn("roles", selected("models/support/business_role.py"))
        self.assertTrue(
            {"roles", "approval", "payment_amount", "contract_duties", "settlement_authority"}
            <= selected("security/sc_capability_groups.xml")
        )
        self.assertEqual(selected("views/core/settlement_views.xml"), set())
        self.assertEqual(selected("models/core/office_admin_document.py"), {"documents"})
        for path in (
            "models/support/approval_reviewer_guard.py",
            "services/review_work_item_service.py",
            "tests/test_approval_contract_closure.py",
        ):
            self.assertEqual(selected(path), {"approval", "payment_reject"})

        # Keep the two real small-diff shapes as negative controls for future routing changes.
        with patch.object(impact, "_changed_methods", return_value={"_compute_contract_candidate_type"}):
            self.assertEqual(selected("models/core/settlement_order.py", "views/core/settlement_views.xml",
                                      "tests/test_daily_contract_settlement.py"), set())
        self.assertIsNone(impact.product_fact_closure_scope([
            "addons/smart_core/tests/native_model_field_reconciliation.py",
        ]))
        self.assertIsNone(impact.product_fact_closure_scope([
            (
                "addons/smart_construction_core/tests/"
                "configuration_fact_reconciliation.py"
            ),
        ]))
        self.assertIsNone(impact.product_fact_closure_scope(["scripts/ci/product_fact_closure_evidence.py"]))

    def test_settlement_candidate_only_diff_skips_duty_checks(self):
        path = "addons/smart_construction_core/models/core/settlement_order.py"
        required = ["contract_duties", "settlement_authority"]
        original = (
            "class Order:\n"
            "    _IMMUTABLE_FACT_STATES = ('approve', 'done')\n"
            "    def action_approve(self): return True\n"
            "    def write(self, vals):\n"
            "        if 'state' in vals: raise AccessError()\n"
        )
        for after, expected in (
            (original + (
                "    contract_candidate_type = fields.Char(compute='_compute_contract_candidate_type')\n"
                "    def _compute_contract_candidate_type(self): return []\n"
            ), []),
            (original.replace("True", "False"), required),
            (original.replace("'state' in vals", "'state' not in vals"), required),
            (original.replace("('approve', 'done')", "('done',)"), required),
            (original + "    def _lifecycle_permission_source(self): return False\n", required),
        ):
            with patch.object(impact, "_git", side_effect=[original, after]):
                self.assertEqual(impact._business_regressions([path], None, root=impact.ROOT,
                                                            base="a" * 40, head="b" * 40), expected)

    def test_git_import_and_assertion_edits_keep_companion_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", "-C", directory, *args], text=True).strip()

            git("init", "-q")
            git("config", "user.name", "CI")
            git("config", "user.email", "ci@example.invalid")
            carrier = root / impact.CONFIG_TEST_PATH
            carrier.parent.mkdir(parents=True)
            (carrier.parents[1] / "__manifest__.py").write_text("{}")
            original = (
                "import json\n"
                "class TestScenarioDirectInitialization:\n"
                "    policy = 1\n"
                "    def _assert_payment_amount_permission_safety(self): return 1\n"
                "    def _assert_payment_print_contract(self): return 2\n"
            )
            carrier.write_text(original)
            git("add", ".")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD")
            added = "from time import perf_counter\n" + original
            amount = added.replace("return 1", "return perf_counter()")
            printing = added.replace("return 2", "return perf_counter()")
            for source, expected, analysis in (
                (amount, ["payment_amount"], False),
                (printing, ["payment_amount", "payment_print"], False),
                (amount.replace("policy = 1", "policy = 2"), ["payment_amount"], True),
                (printing.replace("import json", "import csv"), ["payment_amount", "payment_print"], True),
                (original.replace("policy = 1", "policy = 2"), [], True),
            ):
                carrier.write_text(source)
                git("commit", "-qam", "edit carrier")
                for head in (git("rev-parse", "HEAD"), "WORKTREE"):
                    with self.subTest(head=head, expected=expected, analysis=analysis):
                        closure = impact.product_fact_closure_scope(
                            [impact.CONFIG_TEST_PATH], root=root, base=base, head=head,
                        )
                        self.assertEqual(closure["selectors"], [impact.CONFIG_TEST_SELECTOR])
                        scope = closure["configuration_fact_scope"]
                        self.assertEqual(scope.get("business_regressions", []), expected)
                        self.assertEqual(bool(scope.get("native_analysis_required")), analysis)

    def test_payment_and_helper_edits_select_only_the_changed_obligation(self):
        path = "addons/smart_construction_core/models/core/payment_request.py"
        for method, printing in (("_payment_print_documents", True), ("_check_project_funding_gate", False)):
            with patch.object(impact, "_changed_methods", return_value={method}):
                checks = impact._business_regressions([path], None, root=impact.ROOT, base="", head="")
                self.assertEqual("payment_print" in checks, printing)
                self.assertIn("payment_amount", checks)
        for method, expected in (("_assert_payment_print_contract", ["payment_amount", "payment_print"]),
                                 ("_assert_document_admin_state_requirements", ["documents"]),
                                 ("_assert_installed_report_aggregation", [])):
            with patch.object(impact, "_method_delta", return_value=({method}, False)):
                scope = impact.product_fact_closure_scope([impact.CONFIG_TEST_PATH])["configuration_fact_scope"]
                self.assertEqual(scope["target"], impact.CONFIG_TARGET)
                self.assertEqual(scope["selectors"], [impact.CONFIG_TEST_SELECTOR])
                self.assertEqual(scope["paths"], [])
                self.assertEqual(scope.get("business_regressions", []), expected)
                self.assertEqual(bool(scope.get("native_analysis_required")), not expected)

    def test_product_fact_closure_is_the_sole_product_iteration_proof(self):
        paths = [
            'addons/smart_construction_core/models/support/business_role.py',
            'addons/smart_core/delivery/scene_identity.py',
            'frontend/apps/web/src/pages/ActionView.vue',
        ]
        scope = impact.product_fact_closure_scope(
            paths,
            root=impact.ROOT,
            base='a' * 40,
            head='b' * 40,
        )
        self.assertEqual('verify.product.fact_closure.orm', scope['target'])
        self.assertEqual(
            ['*/smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract'],
            scope['selectors'],
        )
        self.assertEqual(
            [
                'addons/smart_construction_core/models/support/business_role.py',
                'addons/smart_core/delivery/scene_identity.py',
            ],
            scope['paths'],
        )
        self.assertEqual(
            ['database_installation', 'installed_facts_to_generated_contract'],
            scope['evidence_obligations'],
        )
        impact.assert_product_fact_closure_selectors(scope, scope['selectors'])
        with self.assertRaisesRegex(ValueError, 'Odoo native or unrelated validation is forbidden'):
            impact.assert_product_fact_closure_selectors(
                scope,
                [scope['selector'], '*/smart_construction_core:TestBusinessRole'],
            )
        self.assertIsNone(
            impact.product_fact_closure_scope(
                ['docs/ops/iterations/example.md'],
                root=impact.ROOT,
                base='a' * 40,
            )
        )

    def test_configuration_test_accepts_remote_scope_json(self):
        scope = {
            'module': impact.CONFIG_MODULE,
            'target': impact.CONFIG_TARGET,
            'selector': f'*/{impact.CONFIG_MODULE}:{impact.CONFIG_TEST_CLASS}',
            'selectors': [
                f'*/{impact.CONFIG_MODULE}:{impact.CONFIG_TEST_CLASS}.test_installed_native_configuration_facts'
            ],
            'paths': ['addons/smart_construction_core/data/example.xml'],
            'padding': 'scope-' * 22000,
            'base': 'a' * 40,
            'head': 'b' * 40,
            'evidence_obligations': ['database_installation', 'installed_facts_to_generated_contract'],
        }
        from types import SimpleNamespace
        with patch(
            'sys.argv',
            [
                'contract_mechanism_impact.py',
                '--configuration-test',
                '--scope-json',
                json.dumps(scope),
            ],
        ), patch.object(
            impact,
            '_run_local_test_with_evidence',
            return_value=0,
        ) as run:
            with self.assertRaises(SystemExit) as raised:
                impact.main()
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(
            run.call_args.args[0],
            ['make', '--no-print-directory', 'verify.product.fact_closure.orm'],
        )
        env = run.call_args.args[1]
        self.assertTrue(
            env['SC_CONFIGURATION_FACT_SCOPE'].startswith('zlib-base64:')
        )
        self.assertEqual(
            json.loads(decode_scope(env['SC_CONFIGURATION_FACT_SCOPE'])),
            scope,
        )
        self.assertEqual(
            run.call_args.kwargs['expected_selectors'],
            [impact.product_fact_closure_policy()['selector']],
        )

    def test_field_test_dispatches_through_the_sole_product_closure(self):
        scope = {
            'schema_version': 'native-model-field-scope/v1',
            'mapping_status': 'ready',
            'blocked_reasons': [],
            'base': 'a' * 40,
            'head': 'b' * 40,
            'modules': [{
                'module': 'smart_construction_core',
                'fields': [{
                    'path': 'addons/smart_construction_core/models/demo.py',
                    'model': 'demo.record',
                    'field': 'name',
                    'class': 'Demo',
                    'field_type': 'char',
                    'properties': {'string': 'Display Name'},
                }],
            }],
        }
        from types import SimpleNamespace
        with patch(
            'sys.argv',
            [
                'contract_mechanism_impact.py',
                '--field-test',
                '--scope-json',
                json.dumps(scope),
            ],
        ), patch.object(
            impact,
            '_run_local_test_with_evidence',
            return_value=0,
        ) as run:
            with self.assertRaises(SystemExit) as raised:
                impact.main()
        self.assertEqual(raised.exception.code, 0)
        command = run.call_args.args[0]
        env = run.call_args.args[1]
        self.assertEqual(
            command,
            ['make', '--no-print-directory', 'verify.product.fact_closure.orm'],
        )
        self.assertEqual(
            json.loads(decode_scope(env['SC_NATIVE_FIELD_SCOPE'])),
            scope,
        )
        self.assertEqual(
            run.call_args.kwargs['expected_selectors'],
            [impact.product_fact_closure_policy()['selector']],
        )

    def test_explicit_generation_baseline_dispatches_guarded_target_and_preserves_failure(self):
        from types import SimpleNamespace
        with patch('sys.argv', ['contract_mechanism_impact.py', '--generation-baseline']), \
                patch.object(impact.subprocess, 'run', return_value=SimpleNamespace(returncode=7)) as run:
            with self.assertRaises(SystemExit) as raised:
                impact.main()
        self.assertEqual(raised.exception.code, 7)
        run.assert_called_once_with(
            ['make', '--no-print-directory', 'verify.contract.generation.baseline'], cwd=impact.ROOT)

    def test_reviewed_baseline_binds_product_inputs_and_base_not_branch_or_sha_churn(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            source = root / 'addons/core/handler.py'
            source.parent.mkdir(parents=True)
            source.write_text('before')
            git('add', '.'); git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            source.write_text('reviewed generation cleanup')
            git('add', '.'); git('commit', '-qm', 'reviewed')
            anchor = git('rev-parse', 'HEAD')
            policy = root / 'config/ci/contract_generation_mechanisms_v1.json'
            policy.parent.mkdir(parents=True)
            policy.write_text(json.dumps({'reviewed_baselines': [{
                'id': 'test', 'base': base, 'reviewed_input_head': anchor}]}))
            git('add', '.'); git('commit', '-qm', 'register obligation')
            candidate = git('rev-parse', 'HEAD')
            scope = impact.reviewed_generation_baseline(root=root, base=base, head=candidate)
            self.assertEqual(len(scope['selectors']), 3)
            self.assertIsNotNone(impact.reviewed_generation_baseline(root=root, base=base, head='WORKTREE'))
            source.write_text('dirty unreviewed mechanism')
            self.assertIsNone(impact.reviewed_generation_baseline(root=root, base=base, head='WORKTREE'))
            source.write_text('reviewed generation cleanup')
            added = root / 'addons/core/untracked.py'
            added.write_text('new dependency')
            self.assertIsNone(impact.reviewed_generation_baseline(root=root, base=base, head='WORKTREE'))
            added.unlink()
            self.assertIsNotNone(impact.reviewed_generation_baseline(root=root, base=base, head='WORKTREE'))

            self.assertIsNone(impact.reviewed_generation_baseline(root=root, base=anchor, head=candidate))
            for path in ('addons/core/handler.py', 'addons/core/new.py',
                         'contracts/protocol.json', 'scripts/test/test.sh'):
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                old = file.read_text() if file.exists() else None
                file.write_text('unreviewed input')
                git('add', '.'); git('commit', '-qm', 'change input')
                self.assertIsNone(impact.reviewed_generation_baseline(
                    root=root, base=base, head=git('rev-parse', 'HEAD')), path)
                if old is None:
                    file.unlink()
                else:
                    file.write_text(old)
                git('add', '.'); git('commit', '-qm', 'restore input')
                self.assertIsNotNone(impact.reviewed_generation_baseline(
                    root=root, base=base, head=git('rev-parse', 'HEAD')))

    def test_acl_csv_maps_only_changed_permission_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            path = 'addons/smart_construction_core/security/ir.model.access.csv'
            file = root / path
            file.parent.mkdir(parents=True)
            header = 'id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n'
            original = header + 'acl,Access,model_x,base.group_user,1,1,0,0\nother,Other,model_y,,1,0,0,0\n'
            file.write_text(original)
            carrier = root / impact.CONFIG_TEST_PATH
            carrier.parent.mkdir(parents=True)
            carrier.write_text('class TestScenarioDirectInitialization: pass\n')
            (file.parents[1] / '__manifest__.py').write_text(repr({'data': ['security/ir.model.access.csv']}))
            git('add', '.')
            git('commit', '-qm', 'baseline')
            base = git('rev-parse', 'HEAD')
            file.write_text(original.replace('base.group_user,1,1', ',1,0'))
            scope = impact.native_configuration_scope([path], root=root, base=base)
            self.assertNotIn('unresolved_fact_scope', scope)
            self.assertEqual([['acl', 'ir.model.access']], scope['record_identities'][path])
            self.assertEqual({'group_id', 'perm_write'}, set(scope['changed_values'][path]['acl']))
            self.assertEqual([path], scope['authorization_paths'])
            with patch.object(risk, 'ROOT', root):
                result = risk.classify([path], event_name='pull_request', base=base, head='WORKTREE')
            self.assertEqual('configuration', result.professional_mode)
            self.assertEqual('skip', result.frontend_mode)
            self.assertFalse(result.backend_runtime_changed)
            with patch.object(risk, 'ROOT', root):
                mixed = risk.classify([path, 'scripts/ci/backend_suite_plan.py'],
                                      event_name='pull_request', base=base, head='WORKTREE')
            self.assertEqual('configuration', mixed.professional_mode)
            self.assertEqual([path], mixed.configuration_fact_scope['paths'])
            self.assertFalse(mixed.managed_orm_required)
            self.assertEqual('skip', mixed.frontend_mode)
            for invalid in (original.replace('1,1,0,0', '1,maybe,0,0'),
                            original + 'acl,Duplicate,model_x,,1,0,0,0\n'):
                file.write_text(invalid)
                self.assertIn('unresolved_fact_scope', impact.native_configuration_scope([path], root=root, base=base))

    def test_repeated_native_record_declarations_follow_update_semantics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            path = 'addons/smart_construction_core/views/repeated.xml'
            file = root / path
            file.parent.mkdir(parents=True)
            (file.parents[1] / '__manifest__.py').write_text(
                repr({'data': ['views/repeated.xml']}),
                encoding='utf-8',
            )
            original = (
                '<odoo>'
                '<record id="action" model="ir.actions.act_window">'
                '<field name="name">Repeated action</field>'
                '<field name="res_model">x.model</field>'
                '</record>'
                '<record id="action" model="ir.actions.act_window">'
                '<field name="context">{"search_default_active": 1}</field>'
                '</record>'
                '</odoo>'
            )
            file.write_text(original, encoding='utf-8')
            git('add', '.')
            git('commit', '-qm', 'baseline')
            base = git('rev-parse', 'HEAD')

            file.write_text(
                original.replace('search_default_active', 'search_default_archived'),
                encoding='utf-8',
            )
            scope = impact.native_configuration_scope([path], root=root, base=base)

            self.assertNotIn('unresolved_fact_scope', scope)
            self.assertEqual(
                [['action', 'ir.actions.act_window'], ['action', 'ir.actions.act_window']],
                scope['record_identities'][path],
            )
            self.assertEqual({'context'}, set(scope['changed_values'][path]['action']))

            file.write_text(
                original.replace(
                    '</odoo>',
                    '<record id="action" model="ir.ui.view"><field name="name">Conflict</field></record></odoo>',
                ),
                encoding='utf-8',
            )
            self.assertIn(
                'unresolved_fact_scope',
                impact.native_configuration_scope([path], root=root, base=base),
            )

    def test_native_model_field_declarations_do_not_select_orm(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()
            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            (root / 'addons/smart_core').mkdir(parents=True)
            (root / 'addons/smart_core/__manifest__.py').write_text(
                repr({'depends': ['base', 'web']})
            )
            path = 'addons/smart_construction_core/models/demo_record.py'
            file = root / path
            file.parent.mkdir(parents=True)
            (file.parents[1] / '__manifest__.py').write_text(
                repr({'depends': ['smart_core']})
            )
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char(string="Name")\n'
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char(string="Display Name")\n'
            )
            self.assertEqual(
                impact.native_model_field_declaration_only(
                    [path],
                    root=root,
                    base=base,
                    head='WORKTREE',
                ),
                [path],
            )
            with patch.object(risk, 'ROOT', root):
                label_result = risk.classify(
                    [path],
                    event_name='pull_request',
                    base=base,
                    head='WORKTREE',
                )
            self.assertFalse(label_result.backend_runtime_changed)
            self.assertFalse(label_result.orm_required)
            self.assertEqual('false', label_result.outputs()['ownership_blocked'])
            self.assertEqual(
                'ready',
                label_result.native_field_scope['mapping_status'],
            )
            self.assertEqual(
                'Display Name',
                label_result.native_field_scope['modules'][0]['fields'][0][
                    'properties'
                ]['string'],
            )
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char(string="Display Name")\n'
                '    reference = fields.Many2one("res.partner", string="Reference")\n'
            )
            self.assertEqual(
                impact.native_model_field_declaration_only(
                    [path],
                    root=root,
                    base=base,
                    head='WORKTREE',
                ),
                [path],
            )
            with patch.object(risk, 'ROOT', root):
                result = risk.classify(
                    [path],
                    event_name='pull_request',
                    base=base,
                    head='WORKTREE',
                )
            self.assertFalse(result.backend_runtime_changed)
            self.assertFalse(result.orm_required)
            self.assertIn('native_model_field_declaration_only', result.reasons)
            self.assertEqual('false', result.outputs()['ownership_blocked'])
            self.assertEqual('ready', result.native_field_scope['mapping_status'])
            self.assertEqual(
                'res.partner',
                result.native_field_scope['modules'][0]['fields'][-1][
                    'properties'
                ]['relation'],
            )
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char(string="Display Name")\n'
                '    reference = fields.Many2one(\n'
                '        "res.partner", string="Reference", domain=lambda self: [])\n'
            )
            with patch.object(risk, 'ROOT', root):
                dynamic = risk.classify(
                    [path],
                    event_name='pull_request',
                    base=base,
                    head='WORKTREE',
                )
            self.assertEqual('blocked', dynamic.native_field_scope['mapping_status'])
            self.assertEqual('true', dynamic.outputs()['ownership_blocked'])
            self.assertIn(
                'native_model_field_projection_mapping_required',
                dynamic.reasons,
            )
            file.write_text(file.read_text() + '    def _compute_reference(self):\n        self.reference = False\n')
            self.assertIsNone(
                impact.native_model_field_declaration_only(
                    [path],
                    root=root,
                    base=base,
                    head='WORKTREE',
                )
            )

    def test_native_default_scope_requires_a_provable_declaration(self):
        def properties(expr, previous=None, identity='_name = "demo.record"'):
            def row(call):
                return impact._declared_fields(
                    f"class Demo:\n    {identity}\n    mode = fields.{call}\n", "demo.py",
                )[("Demo", "mode")]

            new = row(expr)
            return impact._field_change_properties(
                row(previous)["call"] if previous else None, new["call"],
                field_name="mode", owns_model=new["owns_model"],
            )[1:]

        choices = '[("store", "Store"), ("site", "Site")]'
        for args in (choices, 'selection=' + choices):
            values, reasons = properties(f'Selection({args}, default="store")')
            self.assertEqual(reasons, [])
            self.assertEqual(values["default"], "store")
            previous = f'Selection({args}, default="store")'
            self.assertEqual(properties(f'Selection({args})', previous), ({"default": None}, []))
        current = f'Selection({choices})'
        previous = f'Selection({choices}, default="store")'
        for expr, prior in (
            (current, f'Selection({choices}, default="unknown")'),
            (current, f'Selection({choices}, default=lambda self: "store")'),
            (current, f'Selection({choices}, default="store", **opts)'),
            ('Selection("_modes")', 'Selection("_modes", default="store")'),
            (current.replace("Site", "Other"), previous),
            (f'Selection({choices}, selection_add=[("other", "Other")])', previous),
            (f'Selection({choices}, default=False)', previous),
        ):
            with self.subTest(expr=expr, prior=prior):
                _, reasons = properties(expr, prior)
                self.assertIn("field semantic mapping required: default", reasons)
        old = 'Many2one("stock.warehouse", default=lambda self: self._warehouse())'
        values, reasons = properties('Many2one("stock.warehouse")', old)
        self.assertEqual(reasons, [])
        self.assertEqual(values, {"default": None})
        for expr in (
            f'Selection({choices}, default="unknown")',
            f'Selection({choices}, default=lambda self: "store")',
            f'Selection({choices}, default=False)',
            'Selection("_get_modes", default="store")',
            'Selection([("store", "Store"), ("store", "Other")], default="store")',
            'Selection(selection_add=[("store", "Store")], default="store")',
            'Many2one("stock.warehouse", default=1)',
            'Char(default="unknown")',
        ):
            with self.subTest(expr=expr):
                _, reasons = properties(expr)
                self.assertIn("field semantic mapping required: default", reasons)
        for identity in ('_inherit = "demo.record"', '_name = "demo.record"; _inherit = "demo.record"',
                         '_name = "demo.record"; _inherit = dynamic_parents'):
            with self.subTest(identity=identity):
                _, reasons = properties(current, previous, identity)
                self.assertIn("field semantic mapping required: default", reasons)
                _, reasons = properties('Many2one("stock.warehouse")', old, identity)
                self.assertIn("field semantic mapping required: default", reasons)

    def test_new_extension_default_requires_a_new_industry_field(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ["git", *args], cwd=root, check=True, text=True, capture_output=True,
                ).stdout.strip()

            git("init", "-q")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "CI")
            path = "addons/smart_construction_core/models/location.py"
            file = root / path
            file.parent.mkdir(parents=True)
            (file.parent.parent / "__manifest__.py").write_text(repr({"depends": ["smart_core"]}))
            core = root / "addons/smart_core"
            core.mkdir()
            (core / "__manifest__.py").write_text(repr({"depends": ["base"]}))
            header = 'class Location:\n    _inherit = "stock.location"\n'
            choices = '[("ordinary", "Ordinary"), ("protected", "Protected")]'
            file.write_text(header + f'    sc_existing = fields.Selection({choices})\n')
            old_copy = file.parent / "location_legacy.py"
            old_copy.write_text(header + f'    sc_old_other_file = fields.Selection({choices})\n')
            git("add", ".")
            git("commit", "-qm", "field baseline")
            base = git("rev-parse", "HEAD")

            def scope():
                return impact.native_model_field_scope([path], root=root, base=base)

            original = file.read_text()
            file.write_text(original + f'    sc_material_storage_state = fields.Selection({choices}, default="ordinary")\n')
            ready = scope()
            self.assertEqual(ready["mapping_status"], "ready", ready["blocked_reasons"])
            field = ready["modules"][0]["fields"][0]
            self.assertEqual(field["field"], "sc_material_storage_state")
            self.assertEqual(field["added_field_provider"], "smart_construction_core")
            self.assertEqual(field["properties"]["default"], "ordinary")

            for name, value in (
                ("sc_existing", '"ordinary"'),
                ("sc_old_other_file", '"ordinary"'),
                ("storage_state", '"ordinary"'),
                ("sc_new_dynamic", 'lambda self: "ordinary"'),
                ("sc_unknown_value", '"unknown"'),
            ):
                with self.subTest(field=name, default=value):
                    source = header if name == "sc_existing" else original
                    file.write_text(source + f'    {name} = fields.Selection({choices}, default={value})\n')
                    self.assertEqual(scope()["mapping_status"], "blocked")

    def test_compute_sudo_needs_a_boolean_literal_and_an_explicit_compute(self):
        def properties(expr, previous=None):
            def call(declaration):
                return impact._declared_fields(
                    f'class Demo:\n    _name = "demo.record"\n    items = fields.{declaration}\n',
                    "demo.py",
                )[("Demo", "items")]["call"]

            return impact._field_change_properties(
                call(previous) if previous else None, call(expr), field_name="items",
            )[1:]

        for value in (False, True):
            with self.subTest(compute_sudo=value):
                values, reasons = properties(f'Many2many("product.product", compute="_compute_items", compute_sudo={value})')
                self.assertIs(values["compute_sudo"], value)
                self.assertEqual(reasons, [])
        for expr, previous in (
            ('Many2many("product.product", compute_sudo=False)', None),
            ('Many2many("product.product", related="parent_id.items", compute_sudo=False)', None),
            ('Many2many("product.product", compute=resolve_compute(), compute_sudo=False)', None),
            ('Many2many("product.product", compute="_compute_items", compute_sudo=0)', None),
            ('Many2many("product.product", compute="_compute_items", compute_sudo=do_sudo)', None),
            ('Many2many("product.product", compute="_compute_items", compute_sudo=False, **options)', None),
            ('Many2many("product.product", compute="_compute_items")',
             'Many2many("product.product", compute="_compute_items", compute_sudo=False)'),
        ):
            with self.subTest(declaration=expr, previous=previous):
                values, reasons = properties(expr, previous)
                self.assertNotIn("compute_sudo", values)
                self.assertIn("compute_sudo requires a boolean literal on an explicit computed field", reasons)

    def test_only_explicit_disabled_monetary_aggregation_is_mapped(self):
        for declaration, supported in (
            ("Monetary(group_operator=False)", True),
            ("Monetary(group_operator=True)", False),
            ("Monetary(group_operator=0)", False),
            ("Monetary(group_operator=resolve_operator())", False),
            ('Monetary(group_operator="sum")', False),
            ("Float(group_operator=False)", False),
        ):
            with self.subTest(declaration=declaration):
                source = f'class Demo:\n    _name = "demo.record"\n    amount = fields.{declaration}\n'
                call = impact._declared_fields(source, "demo.py")[("Demo", "amount")]["call"]
                _, properties, reasons = impact._field_change_properties(None, call, field_name="amount")
                if supported:
                    self.assertIs(properties["group_operator"], False)
                    self.assertEqual(reasons, [])
                else:
                    self.assertNotIn("group_operator", properties)
                    self.assertTrue(reasons)

    def test_installed_monetary_group_operator_requires_boolean_identity(self):
        field = SimpleNamespace(type="monetary", group_operator=False)
        model = Mock(_fields={"amount": field})
        model.fields_get.return_value = {"amount": {}}
        imports = {
            "odoo.addons.smart_core.core.field_presentation_usage": Mock(),
            "odoo.addons.smart_core.core.unified_page_contract_v2_assembler": Mock(),
            "odoo.addons.smart_core.utils.native_field_descriptor": Mock(),
        }
        assembler = imports["odoo.addons.smart_core.core.unified_page_contract_v2_assembler"]
        assembler._strict_field_descriptor.return_value = {"fieldCode": "amount", "fieldType": "monetary"}
        projector = imports["odoo.addons.smart_core.utils.native_field_descriptor"]
        projector.project_native_field_descriptor.return_value = {"sc_ui_usage": "display"}
        path = impact.ROOT / "addons/smart_core/tests/native_model_field_reconciliation.py"
        with patch.dict(sys.modules, imports):
            mixin = runpy.run_path(str(path))["NativeModelFieldReconciliationMixin"]

        class Case(mixin, unittest.TestCase):
            env = {"demo.record": model}

        scope = {
            "schema_version": "native-model-field-scope/v1",
            "mapping_status": "ready",
            "fields": [{"model": "demo.record", "field": "amount", "field_type": "monetary",
                        "change": "modified", "properties": {"group_operator": False}}],
        }
        Case().assert_native_model_field_reconciliation(scope)
        for invalid in (0, 0.0, None, True, "sum"):
            with self.subTest(installed=repr(invalid)), self.assertRaises(AssertionError):
                field.group_operator = invalid
                Case().assert_native_model_field_reconciliation(scope)

    def test_check_company_needs_a_many2one_boolean_literal(self):
        def properties(expr, previous=None):
            def call(declaration):
                return impact._declared_fields(
                    f'class Demo:\n    _inherit = "stock.location"\n    project_id = fields.{declaration}\n',
                    "demo.py",
                )[("Demo", "project_id")]["call"]

            return impact._field_change_properties(
                call(previous) if previous else None, call(expr), field_name="project_id",
            )[1:]

        for expected in (True, False):
            with self.subTest(expected=expected):
                values, reasons = properties(
                    f'Many2one("project.project", check_company={expected})',
                    f'Many2one("project.project", check_company={not expected})',
                )
                self.assertEqual(values, {"check_company": expected})
                self.assertEqual(reasons, [])
        for invalid in (
            'Many2one("project.project", check_company=needs_company_check)',
            'Many2one("project.project", check_company=1)',
            'Many2one("project.project", check_company="True")',
            'Many2many("project.project", check_company=True)',
            'Char(check_company=True)',
        ):
            with self.subTest(invalid=invalid):
                values, reasons = properties(invalid)
                self.assertNotIn("check_company", values)
                self.assertIn("check_company requires a boolean literal on Many2one", reasons)

    def test_native_field_positional_semantics_and_unknowns_block_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            (root / 'addons/smart_core').mkdir(parents=True)
            (root / 'addons/smart_core/__manifest__.py').write_text(
                repr({'depends': ['base', 'web']})
            )
            module = root / 'addons/smart_construction_core'
            module.mkdir()
            (module / '__manifest__.py').write_text(
                repr({'depends': ['smart_core']})
            )
            path = 'addons/smart_construction_core/models/demo_record.py'
            file = root / path
            file.parent.mkdir()
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char("Old Name")\n'
                '    children = fields.One2many("demo.child", "parent_id")\n'
                '    state = fields.Selection([("draft", "Draft")])\n'
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            file.write_text(
                'from odoo import fields, models\n'
                'class Demo(models.Model):\n'
                '    _name = "demo.record"\n'
                '    name = fields.Char("New Name")\n'
                '    children = fields.One2many("demo.child", "owner_id")\n'
                '    state = fields.Selection([("draft", "Draft"), ("done", "Done")])\n'
                '    guidance = fields.Json(compute="_compute_guidance", copy=False, sc_ui_usage="interaction")\n'
            )
            scope = impact.native_model_field_scope(
                [path], root=root, base=base, head='WORKTREE'
            )
            self.assertEqual('ready', scope['mapping_status'], scope)
            fields = {
                row['field']: row['properties']
                for row in scope['modules'][0]['fields']
            }
            self.assertEqual({'string': 'New Name'}, fields['name'])
            self.assertEqual({'inverse_name': 'owner_id'}, fields['children'])
            self.assertEqual(
                {'compute': '_compute_guidance', 'copy': False, 'sc_ui_usage': 'interaction'},
                fields['guidance'],
            )
            self.assertEqual(
                {'selection': [('draft', 'Draft'), ('done', 'Done')]},
                fields['state'],
            )

            file.write_text(
                file.read_text().replace(
                    'fields.Char("New Name")',
                    'fields.Char("New Name", "unexpected")',
                )
            )
            unsupported = impact.native_model_field_scope(
                [path], root=root, base=base, head='WORKTREE'
            )
            self.assertEqual('blocked', unsupported['mapping_status'])
            self.assertTrue(
                any(
                    'unsupported positional field argument index: 1' in reason
                    for reason in unsupported['blocked_reasons']
                )
            )

            file.write_text(
                file.read_text().replace(
                    'fields.Char("New Name", "unexpected")',
                    'fields.Char(runtime_label)',
                )
            )
            dynamic = impact.native_model_field_scope(
                [path], root=root, base=base, head='WORKTREE'
            )
            self.assertEqual('blocked', dynamic['mapping_status'])
            self.assertTrue(
                any(
                    'dynamic positional field argument' in reason
                    for reason in dynamic['blocked_reasons']
                )
            )

            file.write_text(
                file.read_text().replace(
                    'fields.Char(runtime_label)',
                    'fields.Char(string="New Name")',
                )
            )
            refactored = impact.native_model_field_scope(
                [path], root=root, base=base, head='WORKTREE'
            )
            self.assertEqual('ready', refactored['mapping_status'], refactored)
            name_field = next(
                row
                for row in refactored['modules'][0]['fields']
                if row['field'] == 'name'
            )
            self.assertEqual({'string': 'New Name'}, name_field['properties'])

            file.write_text(
                file.read_text().replace(
                    'fields.Char(string="New Name")',
                    'fields.Char(string="New Name", groups="demo.group_user")',
                )
            )
            grouped = impact.native_model_field_scope(
                [path], root=root, base=base, head='WORKTREE'
            )
            self.assertEqual('ready', grouped['mapping_status'], grouped)
            grouped_name = next(
                row
                for row in grouped['modules'][0]['fields']
                if row['field'] == 'name'
            )
            self.assertEqual(
                {'string': 'New Name', 'groups': 'demo.group_user'},
                grouped_name['properties'],
            )

            customer_path = 'customer_addons/customer_a/models/demo_record.py'
            customer_file = root / customer_path
            customer_file.parent.mkdir(parents=True)
            customer_file.write_text(
                'from odoo import fields, models\n'
                'class CustomerDemo(models.Model):\n'
                '    _name = "customer.demo"\n'
                '    name = fields.Char("Old Name")\n'
            )
            customer_manifest = root / 'customer_addons/customer_a/__manifest__.py'
            customer_manifest.write_text(repr({'depends': ['smart_core']}))
            git('add', '.')
            git('commit', '-qm', 'customer field baseline')
            customer_base = git('rev-parse', 'HEAD')
            customer_file.write_text(
                customer_file.read_text().replace('Old Name', 'New Name')
            )
            self.assertEqual(
                {'smart_core', 'customer_a'},
                impact.module_dependency_closure('customer_a', root=root),
            )
            customer_manifest.unlink()
            missing_manifest = impact.native_model_field_scope(
                [customer_path],
                root=root,
                base=customer_base,
                head='WORKTREE',
            )
            self.assertEqual('blocked', missing_manifest['mapping_status'])
            self.assertIn(
                'customer_a: dependency closure is not statically resolvable',
                missing_manifest['blocked_reasons'],
            )

    def test_static_tracking_mapping_and_native_default(self):
        def properties(before, after):
            return impact._field_change_properties(
                ast.parse(before, mode="eval").body,
                ast.parse(after, mode="eval").body,
                field_name="conclusion",
            )[1:]

        plain = 'fields.Text("Conclusion")'
        tracked = 'fields.Text("Conclusion", tracking=True)'
        for value in (True, False, 0, 17):
            with self.subTest(tracking=value):
                expected, reasons = properties(plain, f'fields.Text("Conclusion", tracking={value!r})')
                self.assertEqual(reasons, [])
                self.assertEqual(expected, {"tracking": value})
                self.assertIs(type(expected["tracking"]), type(value))
        self.assertEqual(properties(tracked, plain), ({"tracking": False}, []))
        self.assertEqual(properties(plain, plain), ({}, []))

        for expression in ('-1', '1.5', '"true"', 'None', '[]'):
            with self.subTest(tracking=expression):
                self.assertEqual(
                    properties(plain, f'fields.Text("Conclusion", tracking={expression})'),
                    ({}, ["tracking requires a boolean or non-negative integer"]),
                )
        self.assertEqual(
            properties(plain, 'fields.Text("Conclusion", tracking=runtime_flag)'),
            ({}, ["dynamic field declaration requires explicit mapping: tracking"]),
        )

    def test_added_modified_and_deleted_model_files_have_explicit_field_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            smart_core = root / 'addons/smart_core/__manifest__.py'
            smart_core.parent.mkdir(parents=True)
            smart_core.write_text(
                repr({'depends': ['base', 'web']}),
                encoding='utf-8',
            )
            core = root / 'addons/smart_construction_core'
            (core / 'models').mkdir(parents=True)
            (core / '__manifest__.py').write_text(
                repr({
                    'depends': ['smart_core'],
                    'data': [],
                }),
                encoding='utf-8',
            )
            init_path = (
                'addons/smart_construction_core/models/__init__.py'
            )
            model_path = (
                'addons/smart_construction_core/models/'
                'project_extension.py'
            )
            (root / init_path).write_text('', encoding='utf-8')
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')

            (root / model_path).write_text(
                'from odoo import fields, models\n'
                'class ProjectExtension(models.Model):\n'
                '    _inherit = "project.project"\n'
                '    x_code = fields.Char(string="新增编码")\n',
                encoding='utf-8',
            )
            (root / init_path).write_text(
                'from . import project_extension\n',
                encoding='utf-8',
            )
            added = impact.native_model_field_scope(
                [model_path, init_path],
                root=root,
                base=base,
                head='WORKTREE',
            )
            self.assertEqual('ready', added['mapping_status'], added)
            self.assertEqual([model_path], added['source_paths'])
            self.assertEqual([model_path], added['added_paths'])
            self.assertIn(
                init_path,
                added['non_field_changed_paths'],
            )
            self.assertEqual(
                {
                    'path': model_path,
                    'model': 'project.project',
                    'field': 'x_code',
                    'class': 'ProjectExtension',
                    'field_type': 'char',
                    'change': 'added',
                    'properties': {'string': '新增编码'},
                },
                added['modules'][0]['fields'][0],
            )
            closure = impact.product_fact_closure_scope(
                [model_path, init_path],
                root=root,
                base=base,
                head='WORKTREE',
            )
            self.assertEqual(
                added,
                closure['native_field_scope'],
            )
            self.assertIn(init_path, closure['residual_runtime_paths'])
            self.assertFalse(closure['product_fact_only'])

            with (root / model_path).open('a', encoding='utf-8') as handle:
                handle.write(
                    '    def action_probe(self):\n'
                    '        return self.x_code\n'
                )
            with_logic = impact.native_model_field_scope(
                [model_path, init_path],
                root=root,
                base=base,
                head='WORKTREE',
            )
            self.assertEqual('ready', with_logic['mapping_status'], with_logic)
            self.assertEqual(
                sorted([init_path, model_path]),
                with_logic['non_field_changed_paths'],
            )

            unreadable_base = impact.native_model_field_scope(
                [model_path],
                root=root,
                base='f' * 40,
                head='WORKTREE',
            )
            self.assertEqual(
                'blocked',
                unreadable_base['mapping_status'],
            )
            self.assertTrue(
                any(
                    'model source presence could not be read' in reason
                    and 'CalledProcessError' in reason
                    for reason in unreadable_base['blocked_reasons']
                )
            )

            git('add', '.')
            git('commit', '-qm', 'add extension')
            added_base = git('rev-parse', 'HEAD')
            (root / model_path).unlink()
            (root / init_path).write_text('', encoding='utf-8')
            removed = impact.native_model_field_scope(
                [model_path, init_path],
                root=root,
                base=added_base,
                head='WORKTREE',
            )
            self.assertEqual('blocked', removed['mapping_status'], removed)
            self.assertEqual([model_path], removed['deleted_paths'])
            self.assertTrue(
                any(
                    'field removal requires an explicit '
                    'result-mapping obligation' in reason
                    for reason in removed['blocked_reasons']
                )
            )
            self.assertEqual(
                'removed',
                removed['modules'][0]['fields'][0]['change'],
            )
            field = removed["modules"][0]["fields"][0]
            policy = root / impact.POLICY
            policy.parent.mkdir(parents=True, exist_ok=True)
            policy.write_text(json.dumps({
                "native_field_removals": {
                    model_path: {field["model"]: {field["field"]: {"replacement": "name"}}}
                }
            }))
            mapped = impact.native_model_field_scope(
                [model_path, init_path], root=root, base=added_base, head="WORKTREE",
            )
            self.assertEqual("ready", mapped["mapping_status"], mapped)
            self.assertEqual(
                {"replacement": "name"},
                mapped["modules"][0]["fields"][0]["removed_field_result"],
            )

            fallback = {
                "native_fallback": {
                    "properties": {"string": "Code", "store": True},
                    "labels": {"zh_CN": "代码"},
                }
            }
            for result, expected in (
                ({"replacement": None}, "ready"),
                ({"replacement": "amount", "replacement_type": "monetary"}, "ready"),
                ({"replacement": "amount", "replacement_type": "float"}, "blocked"),
                ({"replacement": None, "replacement_type": "monetary"}, "blocked"),
                ({"replacement": field["field"], "replacement_type": "monetary"}, "blocked"),
                (fallback, "ready"),
                ({"replacement": field["field"]}, "blocked"),
                ({**fallback, "replacement": None}, "blocked"),
                ({"native_fallback": {"properties": {}, "labels": {}}}, "blocked"),
                ({"native_fallback": {"properties": {"string": "Code", "typo": True}, "labels": {}}}, "blocked"),
            ):
                with self.subTest(result=result):
                    policy.write_text(json.dumps({
                        "native_field_removals": {
                            model_path: {field["model"]: {field["field"]: result}},
                        }
                    }))
                    scope = impact.native_model_field_scope(
                        [model_path, init_path], root=root, base=added_base, head="WORKTREE",
                    )
                    self.assertEqual(scope["mapping_status"], expected, scope)
                    scoped_field = scope["modules"][0]["fields"][0]
                    if expected == "ready":
                        self.assertEqual(scoped_field["removed_field_result"], result)
                    else:
                        self.assertNotIn("removed_field_result", scoped_field)


    def test_facts_are_inputs_not_mechanism_changes(self):
        paths = ['addons/smart_construction_core/views/core/project_views.xml',
                 'addons/smart_construction_core/actions/execution_structure_actions_base.xml',
                 'addons/smart_construction_core/data/business_categories.xml',
                 'addons/smart_construction_core/data/product_policy_menu_sync.xml',
                 'addons/smart_construction_core/data/product_menu_source.json',
                 'config/product_menu_contract_v1.json']
        result = impact.assess(paths)
        self.assertFalse(result['mechanism_changed'])
        self.assertEqual(sorted(paths[:4]), result['configuration_facts'])
        self.assertEqual(sorted(paths[4:]), result['configuration_artifacts'])
        self.assertEqual('inherited_locked_mechanism', result['alignment'])
        self.assertFalse(result['tests_executed'])
        self.assertFalse(risk.classify(paths, event_name='pull_request').frontend_contract_release_required)
        # Configuration may still need native ORM validation; alignment reuse is
        # neither a permission bypass nor a claim that those tests have passed.
        self.assertTrue(risk.classify(paths, event_name='pull_request').orm_required)

    def test_mechanism_factors_are_independent_and_mixed_changes_cannot_mask_them(self):
        for path in ('addons/smart_core/core/native_view_projection.py',
                     'addons/smart_core/app_config_engine/services/native_parse_service.py',
                     'frontend/apps/web/src/app/contracts/v2/schema.ts',
                     'frontend/apps/web/src/app/contracts/onchangeFeedbackEvaluation.ts',
                     'frontend/apps/web/src/app/contracts/unifiedPageContractV2.ts',
                     'frontend/apps/web/src/pages/contractForm/one2manyUtils.ts',
                     'addons/smart_construction_core/core_extension_contract_normalizers.py',
                     'frontend/pnpm-lock.yaml'):
            with self.subTest(path=path):
                result = impact.assess([path, 'addons/example/views/form.xml'])
                self.assertTrue(result['mechanism_changed'])
                self.assertIn(path, result['factor_hits'])
                self.assertEqual('revalidation_required', result['alignment'])

    def test_tools_and_tests_do_not_change_production_conversion(self):
        result = impact.assess(['scripts/ci/contract_mechanism_impact.py',
                                'addons/smart_core/tests/test_ui_contract_v2.py'])
        self.assertFalse(result['mechanism_changed'])
        self.assertEqual(['scripts/ci/contract_mechanism_impact.py'], result['assessment_inputs'])

    def test_dispatch_and_generation_have_independent_ci_responsibilities(self):
        dispatch = 'addons/smart_core/core/native_operation_proxy.py'
        generation = 'addons/smart_core/core/native_view_projection.py'
        for paths, expected in (([dispatch], (False, True)), ([generation], (True, False)),
                                ([dispatch, generation], (True, True))):
            result = impact.assess(paths)
            self.assertEqual(expected, (result['contract_generation_changed'], result['runtime_dispatch_changed']))
        result = risk.classify([dispatch], event_name='pull_request')
        self.assertFalse(result.frontend_contract_release_required)
        self.assertTrue(result.orm_required)
        self.assertEqual('true', result.outputs()['runtime_dispatch_changed'])

    def test_invalid_paths_do_not_inherit_alignment(self):
        for path in ('../x', '/absolute', 'a\\b', ''):
            self.assertTrue(impact.assess([path])['mechanism_changed'])

    def test_verification_policy_does_not_turn_configuration_into_mechanism(self):
        result = impact.assess(['config/ci/contract_mechanism_impact_v1.json',
                                'addons/example/views/form.xml'])
        self.assertFalse(result['mechanism_changed'])
        self.assertEqual(['config/ci/contract_mechanism_impact_v1.json'], result['assessment_inputs'])
        self.assertEqual(['addons/example/views/form.xml'], result['configuration_facts'])

    def test_local_plan_and_remote_consume_the_same_factor_decision(self):
        from scripts.verify.frontend_dev_incremental import remote_scope_projection
        for paths in (['addons/example/views/form.xml'],
                      ['addons/smart_core/core/native_view_projection.py']):
            local = remote_scope_projection(paths)['contractMechanismImpact']
            remote = risk.classify(paths, event_name='pull_request').mechanism_impact
            self.assertEqual(local, remote)

    def test_permission_data_changes_neither_mechanism(self):
        paths = ['addons/smart_construction_core/security/ir.model.access.csv',
                 'addons/smart_construction_core/security/sc_record_rules.xml']
        result = impact.assess(paths)
        self.assertEqual(paths, result['configuration_facts'])
        self.assertFalse(result['contract_generation_changed'])
        self.assertFalse(result['runtime_dispatch_changed'])

    def test_manifest_data_is_fact_but_depends_and_hooks_are_mechanisms(self):
        old = repr({'depends': ['base'], 'data': ['views/a.xml']})
        self.assertTrue(impact.manifest_data_only(old, repr({'depends': ['base'], 'data': ['views/b.xml']})))
        for value in ({'depends': ['web'], 'data': ['views/b.xml']},
                      {'depends': ['base'], 'post_init_hook': 'hook', 'data': ['views/b.xml']},
                      {'depends': ['base'], 'data': ['code.py']}):
            self.assertFalse(impact.manifest_data_only(old, repr(value)))

    def test_vue_style_proof_rejects_rules_and_bindings(self):
        old = '<template><div>{{ label }}</div></template>\n<script setup>const label = 1</script>\n<style scoped>div { color: red; }</style>\n'
        self.assertTrue(impact.style_only(old, old.replace('red', 'blue')))
        for new in (old.replace('label = 1', 'label = 2'),
                    old.replace('{{ label }}', '{{ other }}'),
                    old.replace('scoped', ''), old.replace('red', 'v-bind(color)'),
                    old.replace('red', '@import "other.css"'),
                    old.replace('red', '</STYLE><SCRIPT>bad()</SCRIPT><STYLE>'),
                    old.replace('red', '@use "other.scss"'),
                    old + '<script>bad()</script>', old):
            with self.subTest(new=new):
                self.assertFalse(impact.style_only(old, new))

    def test_real_git_style_diff_narrows_remote_but_script_edit_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q'); git('config', 'user.email', 'ci@example.invalid'); git('config', 'user.name', 'CI')
            path = 'frontend/apps/web/src/components/design-system/ScDialog.vue'
            file = root / path; file.parent.mkdir(parents=True)
            file.write_text('<template><div/></template>\n<style scoped>div { color: red; }</style>\n')
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            file.write_text(file.read_text().replace('red', 'blue'))
            git('add', '.'); git('commit', '-qm', 'style'); head = git('rev-parse', 'HEAD')
            with patch.object(risk, 'ROOT', root):
                result = risk.classify([path], event_name='pull_request', base=base, head=head)
            self.assertFalse(result.frontend_contract_release_required)
            self.assertEqual('standard', result.frontend_mode)
            self.assertEqual(1, len(result.mechanism_impact['semantic_proofs']))
            local = impact.assess([path], root=root, base=base, head='WORKTREE')
            self.assertEqual(result.mechanism_impact['factor_hits'], local['factor_hits'])
            self.assertEqual(result.mechanism_impact['semantic_proofs'], local['semantic_proofs'])
            file.write_text(file.read_text().replace('<div/>', '<div v-if="allowed"/>'))
            git('add', '.'); git('commit', '-qm', 'interpreter'); head = git('rev-parse', 'HEAD')
            self.assertTrue(impact.assess([path], root=root, base=base, head=head)['mechanism_changed'])
            self.assertTrue(impact.assess([path], root=root)['mechanism_changed'])

    def test_product_iteration_keeps_owned_logic_with_only_one_orm(self):
        from scripts.verify import frontend_dev_incremental as local
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q'); git('config', 'user.email', 'ci@example.invalid'); git('config', 'user.name', 'CI')
            path = 'addons/smart_construction_core/views/core/contract_views.xml'
            file = root / path; file.parent.mkdir(parents=True)
            carrier = root / impact.CONFIG_TEST_PATH; carrier.parent.mkdir(parents=True)
            carrier.write_text('class TestScenarioDirectInitialization: pass\n')
            (root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').write_text(repr({'data': ['views/core/contract_views.xml']}))
            original = '<odoo><record id="view" model="ir.ui.view"><field name="arch" type="xml"><form><group col="2"><field name="name"/></group></form></field></record></odoo>'
            file.write_text(original)
            git('add', '.'); git('commit', '-qm', 'baseline'); base = git('rev-parse', 'HEAD')
            file.write_text(original.replace('col="2"', 'col="4"'))
            selected = local.select_iteration_targets([path], root=root)
            self.assertIn('verify.product.fact_closure.orm', selected)
            self.assertIn(
                'verify.product_view_structure.contract.unit',
                selected,
            )
            self.assertFalse(any(
                p.endswith(('.module_baseline', '.orm'))
                and p != 'verify.product.fact_closure.orm'
                for p in selected
            ))
            git('add', '.'); git('commit', '-qm', 'layout'); head = git('rev-parse', 'HEAD')
            remote = impact.native_configuration_scope([path], root=root, base=base, head=head)
            self.assertEqual(remote, json.loads(json.dumps(remote)))
            self.assertEqual(impact.CONFIG_MODULE, remote['module'])
            self.assertEqual([path], remote['paths'])
            mixed_scope = impact.native_configuration_scope(
                [path, 'addons/smart_core/core/native_view_projection.py'],
                root=root,
                base=base,
                head=head,
            )
            self.assertIsNotNone(mixed_scope)
            self.assertEqual([path], mixed_scope['paths'])
            for permission in (original.replace('col="2"', 'groups="base.group_system"'),
                               original.replace('name="name"', 'name="name" domain="[]"')):
                file.write_text(permission)
                permission_scope = impact.native_configuration_scope([path], root=root, base=base)
                self.assertIsNotNone(permission_scope)
                self.assertEqual([path], permission_scope['authorization_paths'])
                self.assertEqual(['database_installation', 'installed_facts_to_generated_contract'], permission_scope['evidence_obligations'])
                with patch.object(risk, 'ROOT', root):
                    config_risk = risk.classify([path], event_name='pull_request', base=base, head='WORKTREE')
                self.assertEqual((), config_risk.orm_scopes)
                self.assertFalse(config_risk.orm_required)
                self.assertEqual('skip', config_risk.frontend_mode)
                self.assertEqual('configuration', config_risk.professional_mode)
                self.assertFalse(config_risk.backend_runtime_changed)
                self.assertFalse(config_risk.managed_orm_required)
                self.assertFalse(config_risk.frontend_contract_release_required)
            file.write_text(original.replace('</odoo>', '<record id="added" model="ir.ui.view"><field name="name">Added view</field></record></odoo>'))
            added_scope = impact.native_configuration_scope([path], root=root, base=base)
            self.assertNotIn('unresolved_fact_scope', added_scope)
            self.assertIn('name', added_scope['changed_values'][path]['added'])
            dictionary_path = f'addons/{impact.CONFIG_MODULE}/data/new_dictionary.xml'
            dictionary_file = root / dictionary_path
            dictionary_file.parent.mkdir(parents=True, exist_ok=True)
            dictionary_file.write_text(
                '<odoo noupdate="1"><record id="document_type" model="sc.dictionary">'
                '<field name="name">Drawing</field></record></odoo>'
            )
            manifest = root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py'
            old_manifest = manifest.read_text()
            manifest.write_text(repr({'data': ['views/core/contract_views.xml', 'data/new_dictionary.xml']}))
            dictionary_scope = impact.native_configuration_scope([dictionary_path], root=root, base=base)
            self.assertNotIn('unresolved_fact_scope', dictionary_scope)
            self.assertEqual([['document_type', 'sc.dictionary']], dictionary_scope['record_identities'][dictionary_path])
            self.assertIn('name', dictionary_scope['changed_values'][dictionary_path]['document_type'])
            manifest.write_text(old_manifest)
            dictionary_file.unlink()
            approval_scope_path = (
                f'addons/{impact.CONFIG_MODULE}/data/approval_scope_seed.xml'
            )
            approval_scope_file = root / approval_scope_path
            approval_scope_file.write_text(
                '<odoo noupdate="1"><record id="approval_scope_project_manager" '
                'model="sc.approval.scope"><field name="note">Project owner only</field>'
                '</record><record id="approval_policy_project_contract" '
                'model="sc.approval.policy"><field name="company_id" eval="False"/>'
                '</record><record id="approval_step_project_contract_10" '
                'model="sc.approval.step"><field name="name">Contract review</field>'
                '</record></odoo>'
            )
            manifest.write_text(repr({
                'data': [
                    'views/core/contract_views.xml',
                    'data/approval_scope_seed.xml',
                ],
            }))
            approval_scope = impact.native_configuration_scope(
                [approval_scope_path],
                root=root,
                base=base,
            )
            self.assertNotIn('unresolved_fact_scope', approval_scope)
            self.assertEqual(
                [
                    ['approval_scope_project_manager', 'sc.approval.scope'],
                    ['approval_policy_project_contract', 'sc.approval.policy'],
                    ['approval_step_project_contract_10', 'sc.approval.step'],
                ],
                approval_scope['record_identities'][approval_scope_path],
            )
            self.assertIn(
                'note',
                approval_scope['changed_values'][approval_scope_path][
                    'approval_scope_project_manager'
                ],
            )
            manifest.write_text(old_manifest)
            approval_scope_file.unlink()
            for invalid in (original.replace('model="ir.ui.view"', 'model="unknown.configuration"'),
                            original.replace('id="view"', 'id="new_view"'),
                            '<odoo><function model="x" name="write"/></odoo>'):
                file.write_text(invalid)
                self.assertIn('unresolved_fact_scope', impact.native_configuration_scope([path], root=root, base=base))
            file.write_text(original.replace('col="2"', 'col="4"'))
            json_path = 'addons/smart_construction_core/data/example.json'
            (root / json_path).parent.mkdir(parents=True, exist_ok=True)
            (root / json_path).write_text('{}')
            (root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').write_text(repr({'data': ['views/core/contract_views.xml', 'data/example.json']}))
            git('add', '.'); git('commit', '-qm', 'json fact baseline'); json_base = git('rev-parse', 'HEAD')
            (root / json_path).write_text('{"value": 1}')
            unresolved = impact.native_configuration_scope([json_path], root=root, base=json_base)
            self.assertIn('unresolved_fact_scope', unresolved)
            self.assertEqual(
                {'verify.product.fact_closure.orm'},
                set(local.select_iteration_targets([json_path], root=root)),
            )
            (root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').write_text(repr({'data': ['views/core/contract_views.xml']}))
            carrier.write_text('changed carrier\n')
            self.assertIsNotNone(
                impact.native_configuration_scope(
                    [path],
                    root=root,
                    base=base,
                )
            )
            artifact_path = (
                'addons/smart_construction_core/data/'
                'product_menu_source.json'
            )
            artifact = root / artifact_path
            artifact.write_text('{"schema": "test-artifact"}', encoding='utf-8')
            git('add', '.')
            git('commit', '-qm', 'generated artifact baseline')
            artifact_base = git('rev-parse', 'HEAD')
            artifact.write_text('{"schema": "changed-artifact"}', encoding='utf-8')
            file.write_text(original.replace('col="2"', 'col="6"'))
            artifact_scope = impact.native_configuration_scope(
                [path, artifact_path],
                root=root,
                base=artifact_base,
            )
            self.assertNotIn(
                'unresolved_fact_scope',
                artifact_scope,
            )
            self.assertEqual([path], artifact_scope['paths'])

    def test_initialization_function_files_have_scoped_obligations(self):
        for path, expected_names in (
            (
                'addons/smart_construction_core/data/menu_config_runtime_params.xml',
                {
                    'set_param',
                },
            ),
            (
                'addons/smart_construction_core/data/product_scenario_seed.xml',
                {
                    'initialize_navigation_entry_exemptions',
                    'import_scenario_product_surface',
                    'initialize_external_navigation_centers',
                    'validate_handling_admission',
                },
            ),
            (
                'addons/smart_construction_core/data/product_policy_menu_sync.xml',
                {
                    'sync_construction_menu_product_policies',
                    'protect_product_menu_records',
                },
            ),
        ):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)

                def git(*args):
                    return subprocess.run(
                        ['git', *args],
                        cwd=root,
                        check=True,
                        text=True,
                        capture_output=True,
                    ).stdout.strip()

                git('init', '-q')
                git('config', 'user.email', 'ci@example.invalid')
                git('config', 'user.name', 'CI')
                target = root / path
                target.parent.mkdir(parents=True)
                original = (impact.ROOT / path).read_text(encoding='utf-8')
                target.write_text(original, encoding='utf-8')
                (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                    repr({'data': [path.split('/', 2)[2]]})
                )
                git('add', '.')
                git('commit', '-qm', 'base')
                base = git('rev-parse', 'HEAD')
                target.write_text(original + '\n', encoding='utf-8')
                scope = impact.native_configuration_scope(
                    [path],
                    root=root,
                    base=base,
                )
                self.assertNotIn('unresolved_fact_scope', scope)
                self.assertEqual([path], scope['initialization_paths'])
                self.assertEqual(
                    expected_names,
                    {
                        row['name']
                        for row in scope['initialization_functions'][path]
                    },
                )
                self.assertEqual(
                    [impact.CONFIG_TEST_SELECTOR],
                    scope['selectors'],
                )
                closure = impact.product_fact_closure_scope(
                    [path],
                    root=root,
                    base=base,
                )
                self.assertEqual(
                    {
                        **scope,
                        'mechanism_changed': False,
                        'contract_generation_changed': False,
                        'runtime_dispatch_changed': False,
                        'mechanism_evidence_status': (
                            'reuse_confirmed_mechanism_baseline'
                        ),
                        'alignment': 'inherited_locked_mechanism',
                    },
                    closure['configuration_fact_scope'],
                )
                self.assertTrue(closure['product_fact_only'])

                removable = scope['initialization_functions'][path][0]
                tree = ElementTree.parse(target)
                data = tree.find('data')
                for node in list(data):
                    if (
                        node.get('model') == removable['model']
                        and node.get('name')
                        == removable['name']
                    ):
                        data.remove(node)
                        break
                target.write_text(
                    ElementTree.tostring(
                        tree.getroot(),
                        encoding='unicode',
                    ),
                    encoding='utf-8',
                )
                removed = impact.native_configuration_scope(
                    [path],
                    root=root,
                    base=base,
                )
                self.assertIn(
                    'removed initialization fact function',
                    removed['unresolved_fact_scope'],
                )

    def test_configuration_scope_cannot_mask_a_simultaneous_mechanism_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            module = Path('addons/smart_construction_core')
            relative = Path('views/core/mechanism-boundary.xml')
            target = root / module / relative
            target.parent.mkdir(parents=True)
            (root / module / '__manifest__.py').write_text(
                repr({'data': [str(relative)]}),
                encoding='utf-8',
            )
            target.write_text(
                '<odoo><record id="view_fixture" model="ir.ui.view">'
                '<field name="name">Before</field>'
                '<field name="model">project.project</field>'
                '<field name="arch" type="xml">'
                '<form><field name="name"/></form>'
                '</field></record></odoo>',
                encoding='utf-8',
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            target.write_text(
                target.read_text(encoding='utf-8').replace(
                    'Before',
                    'After',
                ),
                encoding='utf-8',
            )
            fact_path = str(module / relative)
            mechanism_path = (
                'addons/smart_core/core/native_view_projection.py'
            )
            assessment_path = 'scripts/ci/contract_mechanism_impact.py'
            for paths, expected in (
                ([fact_path], False),
                ([fact_path, mechanism_path], True),
                ([fact_path, '../unclassified'], True),
                ([fact_path, assessment_path], False),
            ):
                with self.subTest(paths=paths):
                    closure = impact.product_fact_closure_scope(
                        paths,
                        root=root,
                        base=base,
                    )
                    configuration = closure['configuration_fact_scope']
                    self.assertIs(
                        expected,
                        configuration['mechanism_changed'],
                    )
                    self.assertEqual(
                        expected,
                        configuration['alignment']
                        == 'revalidation_required',
                    )

    def test_initialization_function_parameter_change_keeps_identity(self):
        path = (
            'addons/smart_construction_core/data/'
            'product_policy_menu_sync.xml'
        )
        candidate = (impact.ROOT / path).read_text(encoding='utf-8')
        self.assertEqual(candidate.count('维护成本科目。'), 1)
        baseline = candidate.replace(
            '维护成本科目。',
            '维护预算类型。',
            1,
        )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            target = root / path
            target.parent.mkdir(parents=True)
            target.write_text(baseline, encoding='utf-8')
            (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                repr({
                    'data': ['data/product_policy_menu_sync.xml'],
                }),
                encoding='utf-8',
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            target.write_text(candidate, encoding='utf-8')

            scope = impact.native_configuration_scope(
                [path],
                root=root,
                base=base,
            )
            self.assertNotIn('unresolved_fact_scope', scope)
            functions = scope['initialization_functions'][path]
            self.assertEqual(
                [
                    ['sc.product.policy', 'sync_construction_menu_product_policies'],
                    ['sc.product.policy', 'protect_product_menu_records'],
                ],
                [row['identity'] for row in functions],
            )
            self.assertTrue(
                any(
                    '维护成本科目。' in argument
                    for argument in functions[0]['arguments']
                )
            )

    def test_existing_material_menu_reloads_only_its_adjacent_permission_fact(self):
        path = f'addons/{impact.CONFIG_MODULE}/views/menu_product_contract_completion_v1.xml'
        menu_id = 'menu_sc_material_center'
        sources = ast.literal_eval(
            (impact.ROOT / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').read_text()
        )['data']
        self.assertLess(
            sources.index(path.split('/', 2)[2]),
            sources.index('data/product_policy_menu_sync.xml'),
        )
        tree = ElementTree.parse(impact.ROOT / path)
        declaration = tree.find(f".//record[@id='{menu_id}']")
        function = tree.find(".//function[@model='ir.model.data']")
        record = ElementTree.tostring(declaration, encoding='unicode').strip()
        unlock = ElementTree.tostring(function, encoding='unicode').strip()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()

            target = root / path
            target.parent.mkdir(parents=True)
            alternate = target.with_name('other_menu.xml')
            menu_a = '<menuitem id="menu_sc_fixture_a" name="A" groups="smart_construction_core.group_old"/>'
            menu_b = '<menuitem id="menu_sc_fixture_b" name="B" groups="smart_construction_core.group_old"/>'
            baseline = f'<odoo><data>{record}{menu_a}{menu_b}</data></odoo>'
            for candidate in (target, alternate):
                candidate.write_text(baseline)
            (root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').write_text(repr({
                'data': [path.split('/', 2)[2], 'views/other_menu.xml'],
            }))
            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            git('add', '.')
            git('commit', '-qm', 'baseline')
            base = git('rev-parse', 'HEAD')

            candidate = f'<odoo><data>{unlock}{record}{menu_a}{menu_b}</data></odoo>'
            target.write_text(candidate)
            plan = impact.product_fact_closure_scope([path], root=root, base=base)
            self.assertEqual(plan['selectors'], [impact.CONFIG_TEST_SELECTOR])
            scope = plan['configuration_fact_scope']
            self.assertNotIn('unresolved_fact_scope', scope)
            self.assertEqual(scope['authorization_paths'], [path])
            self.assertEqual(
                scope['initialization_functions'][path][0]['identity'], ['ir.model.data', 'write'],
            )
            self.assertEqual(scope['changed_values'][path][menu_id], {})

            invalid = {
                'wrong XMLID': candidate.replace("('name', '=', 'menu_sc_material_center')",
                                                 "('name', 'like', 'menu_sc_%')"),
                'arbitrary write': candidate.replace("{'noupdate': False}", "{'noupdate': False, 'res_id': 7}"),
                'metadata value': candidate.replace("{'noupdate': False}", "{'noupdate': 0}"),
                'missing adjacent carrier': f'<odoo><data>{record}{unlock}</data></odoo>',
                'adjacent structure write': candidate.replace(
                    '</record>', '<field name="sequence" eval="2"/></record>', 1,
                ),
                'disabled by loader mode': candidate.replace('<data>', '<data noupdate="1">'),
            }
            for label, source in invalid.items():
                with self.subTest(label=label):
                    self.assertNotEqual(source, candidate)
                    target.write_text(source)
                    rejected = impact.native_configuration_scope([path], root=root, base=base)
                    self.assertIn('unresolved_fact_scope', rejected)
            batch_unlock = unlock.replace(
                "('name', '=', 'menu_sc_material_center')",
                "('name', 'in', ['menu_sc_fixture_a', 'menu_sc_fixture_b'])",
            )
            patched_a = menu_a.replace("group_old", "group_new")
            patched_b = menu_b.replace("group_old", "group_new")
            batch = f'<odoo><data>{record}{batch_unlock}{patched_a}{patched_b}</data></odoo>'
            target.write_text(batch)
            result = impact.native_configuration_scope([path], root=root, base=base)
            self.assertNotIn('unresolved_fact_scope', result)
            changes = result['changed_values'][path]
            self.assertEqual(changes['menu_sc_fixture_a'], {'groups': 'smart_construction_core.group_new'})
            self.assertEqual(changes['menu_sc_fixture_b'], {'groups': 'smart_construction_core.group_new'})
            for invalid_batch in (
                batch.replace(patched_a + patched_b, patched_b + patched_a),
                batch.replace('name="A"', 'name="Changed name"'),
                batch.replace("'menu_sc_fixture_a', 'menu_sc_fixture_b'", "'menu_sc_fixture_a', 'menu_sc_fixture_a'"),
                batch.replace(patched_b, ''),
            ):
                with self.subTest(invalid_batch=invalid_batch):
                    target.write_text(invalid_batch)
                    invalid_scope = impact.native_configuration_scope([path], root=root, base=base)
                    self.assertIn('unresolved_fact_scope', invalid_scope)
            alternate.write_text(candidate)
            rejected = impact.native_configuration_scope(
                ['addons/smart_construction_core/views/other_menu.xml'], root=root, base=base,
            )
            self.assertIn('unsupported native menu XMLID reload', rejected['unresolved_fact_scope'])

    def test_initialization_function_identity_preserves_key_and_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            def scope_for(path, baseline, candidate):
                target = root / path
                target.parent.mkdir(parents=True)
                target.write_text(baseline, encoding='utf-8')
                manifest = (
                    root
                    / 'addons/smart_construction_core/__manifest__.py'
                )
                manifest.write_text(
                    repr({'data': [path.split('/', 2)[2]]}),
                    encoding='utf-8',
                )
                git('add', '.')
                git('commit', '-qm', 'base')
                base = git('rev-parse', 'HEAD')
                target.write_text(candidate, encoding='utf-8')
                return impact.native_configuration_scope(
                    [path],
                    root=root,
                    base=base,
                )

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')

            menu_path = (
                'addons/smart_construction_core/data/'
                'menu_config_runtime_params.xml'
            )
            menu_baseline = (
                impact.ROOT / menu_path
            ).read_text(encoding='utf-8')
            renamed_key = menu_baseline.replace(
                'smart_core.nav.user_menu_config.enabled',
                'smart_core.nav.user_menu_config.renamed',
                1,
            )
            key_scope = scope_for(
                menu_path,
                menu_baseline,
                renamed_key,
            )
            self.assertIn(
                'removed initialization fact function',
                key_scope['unresolved_fact_scope'],
            )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            path = (
                'addons/smart_construction_core/data/'
                'product_policy_menu_sync.xml'
            )
            function = (
                '<function model="sc.product.policy" '
                'name="protect_product_menu_records"/>'
            )
            baseline = f'<odoo><data>{function}{function}</data></odoo>'
            candidate = f'<odoo><data>{function}</data></odoo>'
            target = root / path
            target.parent.mkdir(parents=True)
            target.write_text(baseline, encoding='utf-8')
            (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                repr({'data': ['data/product_policy_menu_sync.xml']}),
                encoding='utf-8',
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            target.write_text(candidate, encoding='utf-8')
            count_scope = impact.native_configuration_scope(
                [path],
                root=root,
                base=base,
            )
            self.assertIn(
                'removed initialization fact function',
                count_scope['unresolved_fact_scope'],
            )

    def test_menu_taxonomy_deletes_are_explicit_and_fact_scoped(self):
        path = 'addons/smart_construction_core/views/menu_business_taxonomy.xml'
        tree = ElementTree.parse(impact.ROOT / path)
        deletions = tree.findall('.//delete')
        self.assertEqual(len(deletions), 6)
        for node in deletions:
            self.assertEqual(set(node.attrib), {'model', 'search'})
            self.assertEqual(node.get('model'), 'ir.ui.menu')

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            target = root / path
            target.parent.mkdir(parents=True)
            original = (impact.ROOT / path).read_text(encoding='utf-8')
            target.write_text(original, encoding='utf-8')
            (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                repr({'data': ['views/menu_business_taxonomy.xml']}),
                encoding='utf-8',
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            target.write_text(original + '\n', encoding='utf-8')
            scope = impact.native_configuration_scope(
                [path],
                root=root,
                base=base,
            )
            self.assertNotIn('unresolved_fact_scope', scope)
            self.assertEqual(6, len(scope['deletions'][path]))
            self.assertEqual(
                ['write'],
                [
                    row['name']
                    for row in scope['initialization_functions'][path]
                ],
            )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            target = root / path
            target.parent.mkdir(parents=True)
            original = (
                '<odoo><data><menuitem id="current" name="当前菜单" '
                'parent="parent" action="action"/></data></odoo>'
            )
            target.write_text(original, encoding='utf-8')
            (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                repr({'data': ['views/menu_business_taxonomy.xml']}),
                encoding='utf-8',
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            search = (
                "[('name', 'in', ['旧菜单']), "
                "('id', 'not in', [ref('smart_construction_core.current')])]"
            )
            target.write_text(
                original.replace(
                    '</data>',
                    f'<delete model="ir.ui.menu" search="{search}"/></data>',
                ),
                encoding='utf-8',
            )
            scope = impact.native_configuration_scope(
                [path],
                root=root,
                base=base,
            )
            self.assertNotIn('unresolved_fact_scope', scope)
            self.assertEqual(
                [{'model': 'ir.ui.menu', 'search': search}],
                scope['deletions'][path],
            )
            self.assertNotIn(
                path,
                scope.get('initialization_functions', {}),
            )

            invalid = {
                'unsupported-model': (
                    '<delete model="res.partner" '
                    'search="[(\'name\', \'=\', \'旧值\')]"/>'
                ),
                'extra-attribute': (
                    '<delete model="ir.ui.menu" '
                    'search="[(\'name\', \'=\', \'旧值\')]" '
                    'method="unlink"/>'
                ),
                'dynamic-search': (
                    '<delete model="ir.ui.menu" '
                    'search="__import__(\'os\').system(\'true\')"/>'
                ),
            }
            for label, directive in invalid.items():
                with self.subTest(label=label):
                    target.write_text(
                        original.replace('</data>', directive + '</data>'),
                        encoding='utf-8',
                    )
                    failed = impact.native_configuration_scope(
                        [path],
                        root=root,
                        base=base,
                    )
                    self.assertIn('unresolved_fact_scope', failed)

    def test_initialization_function_parser_rejects_bypasses(self):
        valid = (
            '<odoo><data>'
            '<function model="sc.product.policy" '
            'name="protect_product_menu_records"/>'
            '</data></odoo>'
        )
        self.assertEqual(
            [{
                'model': 'sc.product.policy',
                'name': 'protect_product_menu_records',
                'argument_count': 0,
                'arguments': [],
                'identity': [
                    'sc.product.policy',
                    'protect_product_menu_records',
                ],
            }],
            impact.initialization_function_declarations(
                'data/example.xml',
                valid,
            ),
        )
        invalid = {
            'extra-block': (
                '<odoo><data>...</data><data/></odoo>',
                None,
            ),
            'record': (
                '<odoo><data><record id="x" '
                'model="ir.ui.menu"/></data></odoo>',
                None,
            ),
            'unknown-function': (
                '<odoo><data><function model="sc.product.policy" '
                'name="unknown"/></data></odoo>',
                None,
            ),
            'wrong-arguments': (
                '<odoo><data><function model="sc.product.policy" '
                'name="protect_product_menu_records">'
                '<value eval="1"/></function></data></odoo>',
                None,
            ),
            'non-literal': (
                '<odoo><data><function model="sc.product.policy" '
                'name="sync_construction_menu_product_policies">'
                '<value eval="unsafe()"/></function></data></odoo>',
                None,
            ),
            'nested-wrong-model': (
                '<odoo><data><function model="ir.ui.menu" name="write" '
                'context="{\'lang\': \'en_US\'}">'
                '<function model="ir.model.data" name="search">'
                '<value eval="[]"/></function>'
                '<value eval="{\'name\': \'成本科目\'}"/>'
                '</function></data></odoo>',
                'same-model search argument',
            ),
            'nested-dynamic-search': (
                '<odoo><data><function model="ir.ui.menu" name="write" '
                'context="{\'lang\': \'en_US\'}">'
                '<function model="ir.ui.menu" name="search">'
                '<value eval="unsafe()"/></function>'
                '<value eval="{\'name\': \'成本科目\'}"/>'
                '</function></data></odoo>',
                'native reference call requires one XML-ID string',
            ),
            'config-param-dynamic': (
                '<odoo><data><function model="ir.config_parameter" '
                'name="set_param"><value>key</value>'
                '<value eval="unsafe()"/></function></data></odoo>',
                None,
            ),
        }
        for label, (text, reason) in invalid.items():
            with self.subTest(label=label):
                with self.assertRaises(
                    (ValueError, SyntaxError)
                ) as raised:
                    impact.initialization_function_declarations(
                        'data/example.xml',
                        text,
                    )
                if reason is not None:
                    self.assertRegex(str(raised.exception), reason)

    def test_mixed_config_field_and_auxiliary_changes_keep_both_scopes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            view = (
                'addons/smart_construction_core/views/core/'
                'project_search_views.xml'
            )
            model = (
                'addons/smart_construction_core/models/core/'
                'payment_request.py'
            )
            auxiliary = '.agent/active-runs.json'
            business = (
                'addons/smart_construction_core/services/'
                'payment_review_logic.py'
            )
            for relative in (view, model):
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(impact.ROOT / relative, target)
            (root / auxiliary).parent.mkdir(parents=True, exist_ok=True)
            (root / auxiliary).write_text('{}\n', encoding='utf-8')
            (root / business).parent.mkdir(parents=True, exist_ok=True)
            (root / business).write_text('VALUE = 1\n', encoding='utf-8')
            (root / 'addons/smart_core/__manifest__.py').parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            (root / 'addons/smart_core/__manifest__.py').write_text(
                repr({'depends': ['base', 'web']})
            )
            (root / 'addons/smart_construction_core/__manifest__.py').write_text(
                repr({
                    'depends': ['smart_core'],
                    'data': ['views/core/project_search_views.xml'],
                })
            )
            git('add', '.')
            git('commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')

            view_file = root / view
            view_file.write_text(
                view_file.read_text(encoding='utf-8').replace(
                    '<search string="项目台账">',
                    '<search string="项目台账查询">',
                ),
                encoding='utf-8',
            )
            model_file = root / model
            model_file.write_text(
                model_file.read_text(encoding='utf-8').replace(
                    'fields.Char(string="申请单号"',
                    'fields.Char(string="付款申请单号"',
                ),
                encoding='utf-8',
            )
            (root / auxiliary).write_text(
                '{"active":"task"}\n',
                encoding='utf-8',
            )
            field_only = impact.native_model_field_scope(
                [model, auxiliary],
                root=root,
                base=base,
            )
            self.assertEqual(
                'ready',
                field_only['mapping_status'],
            )
            self.assertEqual([model], field_only['source_paths'])
            with patch.object(risk, 'ROOT', root):
                combined = risk.classify(
                    [view, model, auxiliary],
                    event_name='pull_request',
                    base=base,
                    head='WORKTREE',
                )
            self.assertEqual([view], combined.configuration_fact_scope['paths'])
            self.assertEqual([model], combined.native_field_scope['source_paths'])
            self.assertTrue(combined.product_fact_only)
            (root / business).write_text(
                'VALUE = 2\n',
                encoding='utf-8',
            )
            with patch.object(risk, 'ROOT', root):
                mixed = risk.classify(
                    [view, model, auxiliary, business],
                    event_name='pull_request',
                    base=base,
                    head='WORKTREE',
                )
            self.assertEqual([view], mixed.configuration_fact_scope['paths'])
            self.assertEqual([model], mixed.native_field_scope['source_paths'])
            self.assertFalse(mixed.product_fact_only)
            self.assertTrue(mixed.backend_runtime_changed)

    def test_mixed_configuration_and_native_analysis_keeps_analysis_in_the_sole_orm(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.run(
                    ['git', *args],
                    cwd=root,
                    check=True,
                    text=True,
                    capture_output=True,
                ).stdout.strip()

            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI')
            core = root / 'addons/smart_construction_core'
            smart_core = root / 'addons/smart_core'
            core.mkdir(parents=True)
            smart_core.mkdir(parents=True)
            (core / '__manifest__.py').write_text(
                repr({'data': ['views/report.xml']}),
                encoding='utf-8',
            )
            (smart_core / '__manifest__.py').write_text(
                repr({'data': []}),
                encoding='utf-8',
            )
            view_path = 'addons/smart_construction_core/views/report.xml'
            analysis_path = 'addons/smart_core/handlers/api_data_aggregate.py'
            view = root / view_path
            view.parent.mkdir(parents=True)
            view.write_text(
                '<odoo><record id="report_view" model="ir.ui.view">'
                '<field name="name">Report before</field>'
                '</record></odoo>',
                encoding='utf-8',
            )
            analysis = root / analysis_path
            analysis.parent.mkdir(parents=True)
            analysis.write_text('VALUE = 1\n', encoding='utf-8')
            git('add', '.')
            git('commit', '-qm', 'baseline')
            base = git('rev-parse', 'HEAD')

            view.write_text(
                view.read_text(encoding='utf-8').replace('Report before', 'Report after'),
                encoding='utf-8',
            )
            analysis.write_text('VALUE = 2\n', encoding='utf-8')
            closure = impact.product_fact_closure_scope(
                [view_path, analysis_path],
                root=root,
                base=base,
            )

            configuration = closure['configuration_fact_scope']
            self.assertEqual([view_path], configuration['paths'])
            self.assertIs(True, configuration['native_analysis_required'])
            self.assertIs(True, closure['native_analysis_required'])
            self.assertFalse(closure['product_fact_only'])
            self.assertEqual([analysis_path], closure['residual_runtime_paths'])


if __name__ == '__main__':
    unittest.main()
