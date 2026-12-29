import importlib.util
import sys
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "delivery" / "scene_shell_compiler.py"
SPEC = importlib.util.spec_from_file_location("scene_shell_compiler_under_test", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
SceneShellCompiler = MODULE.SceneShellCompiler
IDENTITY_PATH = (
    Path(__file__).resolve().parents[1] / "delivery" / "scene_identity.py"
)
IDENTITY_SPEC = importlib.util.spec_from_file_location(
    "scene_identity_under_test",
    IDENTITY_PATH,
)
IDENTITY = importlib.util.module_from_spec(IDENTITY_SPEC)
sys.modules[IDENTITY_SPEC.name] = IDENTITY
IDENTITY_SPEC.loader.exec_module(IDENTITY)
HANDLING_PATH = (
    Path(__file__).resolve().parents[1]
    / "delivery"
    / "handling_capability_authority.py"
)
HANDLING_SPEC = importlib.util.spec_from_file_location(
    "handling_capability_authority_under_test",
    HANDLING_PATH,
)
HANDLING = importlib.util.module_from_spec(HANDLING_SPEC)
sys.modules[HANDLING_SPEC.name] = HANDLING
HANDLING_SPEC.loader.exec_module(HANDLING)


def _leaf(
    menu_id,
    action_id,
    *,
    label,
    menu_xmlid,
    action_xmlid,
    route,
    scene_key="",
):
    return {
        "key": f"menu_{menu_id}",
        "label": label,
        "menu_id": menu_id,
        "action_id": action_id,
        "route": route,
        "scene_key": scene_key,
        "meta": {
            "menu_id": menu_id,
            "menu_xmlid": menu_xmlid,
            "action_id": action_id,
            "action_xmlid": action_xmlid,
            "model": "project.project",
            "view_modes": ["list", "form"],
            "route": route,
            "scene_key": scene_key,
        },
        "children": [],
    }


class SceneShellCompilerTests(unittest.TestCase):
    def setUp(self):
        self.compiler = SceneShellCompiler()

    def test_designed_scene_keeps_its_explicit_contract(self):
        nav = [{
            "key": "group:workspace",
            "label": "工作台",
            "children": [
                _leaf(
                    719,
                    962,
                    label="我的工作",
                    menu_xmlid="smart_construction_core.menu_sc_my_work",
                    action_xmlid="smart_construction_core.action_sc_my_work",
                    route="/a/962?menu_id=719",
                    scene_key="my_work.workspace",
                )
            ],
        }]
        result = self.compiler.compile(nav, designed_scene_keys={"my_work.workspace"})
        node = result.nav[0]["children"][0]
        self.assertEqual(node["scene_key"], "my_work.workspace")
        self.assertEqual(node["route"], "/s/my_work.workspace")
        self.assertEqual(node["content_kind"], "designed_scene")
        self.assertEqual(result.scene_shell_rows, [])

    def test_ordinary_action_page_gets_native_delegate_shell(self):
        nav = [{
            "key": "group:project",
            "label": "项目中心",
            "children": [
                _leaf(
                    379,
                    506,
                    label="项目台账",
                    menu_xmlid="smart_construction_core.menu_sc_project_project",
                    action_xmlid="smart_construction_core.action_sc_project_project",
                    route="/a/506?menu_id=379",
                )
            ],
        }]
        result = self.compiler.compile(nav, designed_scene_keys=set())
        node = result.nav[0]["children"][0]
        self.assertEqual(
            node["scene_key"],
            "entry.smart_construction_core.menu_sc_project_project",
        )
        self.assertEqual(
            node["route"],
            "/s/entry.smart_construction_core.menu_sc_project_project",
        )
        self.assertEqual(node["content_kind"], "native_delegate")
        self.assertEqual(
            node["entry_target"]["native_target"]["action_id"],
            506,
        )
        self.assertEqual(
            node["entry_target"]["native_target"]["menu_id"],
            379,
        )
        self.assertEqual(len(result.scene_shell_rows), 1)
        shell = result.scene_shell_rows[0]
        self.assertEqual(shell["target"]["action_id"], 506)
        self.assertEqual(shell["target"]["menu_id"], 379)
        self.assertNotIn("entry_intent", shell["target"])
        self.assertEqual(shell["meta"]["content_kind"], "native_delegate")

    def test_exact_native_delegate_scene_key_uses_native_delegate_path(self):
        leaf = _leaf(
            719,
            962,
            label="我的工作",
            menu_xmlid="smart_construction_core.menu_sc_my_work",
            action_xmlid="smart_construction_core.action_sc_my_work",
            route="/a/962?menu_id=719",
            scene_key="entry.smart_construction_core.menu_sc_my_work",
        )
        result = self.compiler.compile([leaf], designed_scene_keys=set())
        node = result.nav[0]
        self.assertEqual(
            node["scene_key"],
            "entry.smart_construction_core.menu_sc_my_work",
        )
        self.assertEqual(
            node["route"],
            "/s/entry.smart_construction_core.menu_sc_my_work",
        )
        self.assertEqual(node["content_kind"], "native_delegate")
        self.assertEqual(
            result.native_delegate_scene_keys,
            ["entry.smart_construction_core.menu_sc_my_work"],
        )
        self.assertEqual(len(result.scene_shell_rows), 1)

    def test_native_delegate_scene_key_for_another_target_fails_closed(self):
        leaf = _leaf(
            719,
            962,
            label="我的工作",
            menu_xmlid="smart_construction_core.menu_sc_my_work",
            action_xmlid="smart_construction_core.action_sc_my_work",
            route="/a/962?menu_id=719",
            scene_key=MODULE.native_delegate_scene_key(
                menu_id=720,
                action_id=963,
                menu_xmlid="smart_construction_core.menu_sc_other_work",
                action_xmlid="smart_construction_core.action_sc_other_work",
            ),
        )
        with self.assertRaisesRegex(ValueError, "explicitly designed scene contract"):
            self.compiler.compile([leaf], designed_scene_keys=set())

    def test_native_delegate_preserves_formal_record_entry(self):
        leaf = _leaf(
            719,
            966,
            label="企业初始化",
            menu_xmlid="smart_construction_core.menu_sc_enterprise_initialization",
            action_xmlid="smart_construction_core.action_sc_enterprise_initialization",
            route="/r/res.company/1",
        )
        record_entry = {
            "model": "res.company",
            "record_id": 1,
            "entry_intent": "explicit_readonly",
            "model_write_authority": True,
            "action_id": 966,
            "menu_id": 719,
        }
        leaf["entry_target"] = {
            "type": "compatibility",
            "route": "/r/res.company/1",
            "record_entry": record_entry,
        }
        result = self.compiler.compile([leaf], designed_scene_keys=set())
        node = result.nav[0]
        self.assertEqual(
            node["entry_target"]["record_entry"],
            record_entry,
        )
        self.assertEqual(
            node["entry_target"]["native_target"]["record_entry"],
            record_entry,
        )
        self.assertEqual(
            result.scene_shell_rows[0]["target"]["record_entry"],
            record_entry,
        )

    def test_consumer_contract_keeps_one_target_carrier_per_surface(self):
        entry_target = {"type": "scene", "scene_key": "entry.test"}
        scene_target = {"route": "/s/entry.test", "record_entry": {"record_id": 1}}
        nav, scene_ready = self.compiler.normalize_consumer_target_carriers(
            [{
                "menu_id": 719,
                "entry_target": entry_target,
                "meta": {"entry_target": entry_target},
            }],
            {
                "scenes": [{
                    "scene": {"key": "entry.test"},
                    "target": scene_target,
                    "meta": {"target": scene_target},
                }],
            },
        )
        self.assertEqual(nav[0]["entry_target"], entry_target)
        self.assertNotIn("entry_target", nav[0]["meta"])
        self.assertEqual(scene_ready["scenes"][0]["target"], scene_target)
        self.assertNotIn("target", scene_ready["scenes"][0]["meta"])

    def test_consumer_contract_rejects_conflicting_target_carriers(self):
        with self.assertRaisesRegex(ValueError, "conflicting entry_target carriers"):
            self.compiler.normalize_consumer_target_carriers(
                [{
                    "menu_id": 719,
                    "entry_target": {"type": "scene", "scene_key": "entry.one"},
                    "meta": {"entry_target": {"type": "scene", "scene_key": "entry.two"}},
                }],
                {},
            )
        with self.assertRaisesRegex(ValueError, "conflicting target carriers"):
            self.compiler.normalize_consumer_target_carriers(
                [],
                {
                    "scenes": [{
                        "target": {"route": "/s/entry.one"},
                        "meta": {"target": {"route": "/s/entry.two"}},
                    }],
                },
            )

    def test_directory_has_no_published_path(self):
        nav = [{
            "key": "group:project",
            "label": "项目中心",
            "menu_id": 305,
            "route": "/m/305",
            "entry_target": {"type": "compatibility", "route": "/m/305"},
            "children": [
                _leaf(
                    379,
                    506,
                    label="项目台账",
                    menu_xmlid="smart_construction_core.menu_sc_project_project",
                    action_xmlid="smart_construction_core.action_sc_project_project",
                    route="/a/506?menu_id=379",
                )
            ],
        }]
        result = self.compiler.compile(nav, designed_scene_keys=set())
        directory = result.nav[0]
        self.assertEqual(directory["content_kind"], "container")
        self.assertNotIn("route", directory)
        self.assertNotIn("scene_key", directory)
        self.assertEqual(directory["children"][0]["content_kind"], "native_delegate")

    def test_unknown_scene_target_fails_closed(self):
        nav = [
            _leaf(
                714,
                962,
                label="我的工作",
                menu_xmlid="smart_construction_core.menu_sc_my_work",
                action_xmlid="smart_construction_core.action_sc_my_work",
                route="/a/962?menu_id=714",
                scene_key="my_work.workspace",
            )
        ]
        with self.assertRaisesRegex(ValueError, "explicitly designed scene contract"):
            self.compiler.compile(nav, designed_scene_keys=set())

    def test_generated_scene_key_is_deterministic(self):
        nav = [
            _leaf(
                379,
                506,
                label="项目台账",
                menu_xmlid="smart_construction_core.menu_sc_project_project",
                action_xmlid="smart_construction_core.action_sc_project_project",
                route="/a/506?menu_id=379",
            )
        ]
        first = self.compiler.compile(nav, designed_scene_keys=set())
        second = self.compiler.compile(nav, designed_scene_keys=set())
        self.assertEqual(first.nav[0]["scene_key"], second.nav[0]["scene_key"])

    def test_scene_envelope_metadata_is_generic_and_deterministic(self):
        atomic = {
            "code": "entry.smart_construction_core.menu_sc_project_initiation",
            "target": {
                "menu_xmlid": "smart_construction_core.menu_sc_project_initiation",
                "action_xmlid": "smart_construction_core.action_sc_project_initiation",
            },
        }
        composite = {
            "code": "project.management",
            "scene_type": "workspace",
            "target": {
                "menu_xmlid": "smart_construction_core.menu_sc_project_dashboard",
                "action_xmlid": "smart_construction_core.action_project_dashboard",
            },
            "page": {"zones": [{"name": "main", "blocks": ["scene.workspace"]}]},
            "providers": [{"key": "project.dashboard"}],
        }
        self.assertEqual(MODULE.scene_declaration_organization(atomic), "atomic")
        self.assertEqual(MODULE.scene_declaration_organization(composite), "composite")
        self.assertEqual(MODULE.scene_provider_refs(composite), ["project.dashboard"])
        self.assertEqual(
            MODULE.scene_definition_fingerprint(atomic),
            MODULE.scene_definition_fingerprint(dict(atomic)),
        )
        self.assertNotEqual(
            MODULE.scene_composition_fingerprint(atomic),
            MODULE.scene_composition_fingerprint(composite),
        )
        self.assertEqual(
            MODULE.scene_declaration_organization({
                **atomic,
                "scene_type": "atomic",
                "related_scenes": ["projects.list"],
                "tiles": [{"key": "projects"}],
            }),
            "atomic",
            "navigation relations and tiles do not turn a native Scene into a page composition",
        )
        self.assertEqual(
            MODULE.scene_declaration_organization({
                "code": "legacy.page",
                "page": {"key": "legacy.page"},
            }),
            "composite",
            "an untyped legacy page declaration remains a page producer",
        )

    def test_native_delegate_scene_key_is_shared_with_the_compiler(self):
        key = MODULE.native_delegate_scene_key(
            menu_id=379,
            action_id=796,
            menu_xmlid="smart_construction_core.menu_sc_project_initiation",
            action_xmlid="smart_construction_core.action_sc_project_initiation",
        )
        result = self.compiler.compile([
            _leaf(
                379,
                796,
                label="新项目立项",
                menu_xmlid="smart_construction_core.menu_sc_project_initiation",
                action_xmlid="smart_construction_core.action_sc_project_initiation",
                route="/a/796?menu_id=379",
            )
        ], designed_scene_keys=set())
        self.assertEqual(result.nav[0]["scene_key"], key)
        target = MODULE.native_delegate_target(
            scene_key=key,
            menu_id=379,
            action_id=796,
            model="project.project",
            view_type="form",
        )
        self.assertEqual(target["action_id"], 796)
        self.assertEqual(target["menu_id"], 379)
        self.assertEqual(target["route"], f"/s/{key}")

    def test_native_delegate_scene_key_reverses_exact_action_reference(self):
        reference = IDENTITY.native_delegate_reference_from_scene_key(
            "entry.smart_construction_core.action_sc_enterprise_company"
        )
        self.assertEqual(
            reference["xmlid"],
            "smart_construction_core.action_sc_enterprise_company",
        )
        menu = IDENTITY.native_delegate_reference_from_scene_key("entry.smart_core.menu_example")
        self.assertEqual(menu["xmlid"], "smart_core.menu_example")
        self.assertNotIn("action_xmlid", menu)
        self.assertEqual(reference["menu_id"], 0)
        self.assertEqual(reference["action_id"], 0)
        self.assertEqual(
            IDENTITY.native_delegate_reference_from_scene_key(
                "entry.runtime.menu_0_action_965"
            ),
            {"menu_id": 0, "action_id": 965, "action_xmlid": ""},
        )
        self.assertEqual(
            IDENTITY.native_delegate_reference_from_scene_key(
                "entry.runtime.menu_12.action_"
                + "736d6172742e616374696f6e5f74657374"
            )["action_xmlid"],
            "smart.action_test",
        )
        for invalid in ("", "project.management", "entry.", "entry.runtime.action_1"):
            self.assertEqual(
                IDENTITY.native_delegate_reference_from_scene_key(invalid),
                {},
            )

    def native_leaf(self, xmlid="module.menu", action_id=20):
        return _leaf(10, action_id, label="Same label", menu_xmlid=xmlid,
                     action_xmlid="module.action", route=f"/a/{action_id}")

    def test_lossy_xmlids_have_distinct_stable_routes(self):
        nodes = [self.native_leaf(value) for value in
                 ("module.Menu", "module.menu", "module.a-b", "module.a_b", "module.x0_4d")]
        result = self.compiler.compile(nodes, designed_scene_keys=set())
        self.assertEqual(len({r["scene_key"] for r in result.nav}), len(nodes))
        reverse = self.compiler.compile(list(reversed(nodes)), designed_scene_keys=set())
        self.assertEqual({r["scene_key"] for r in result.nav}, {r["scene_key"] for r in reverse.nav})

    def test_same_native_target_can_be_reused_but_conflicting_target_cannot(self):
        node = self.native_leaf()
        result = self.compiler.compile([node, node], designed_scene_keys=set())
        self.assertEqual(len(result.nav), 2)
        self.assertEqual(len(result.scene_shell_rows), 1)
        with self.assertRaisesRegex(ValueError, "conflicting native targets"):
            self.compiler.compile([node, self.native_leaf(action_id=21)], designed_scene_keys=set())

    def test_database_local_menus_sharing_an_xmlid_action_remain_distinct(self):
        first = self.native_leaf("")
        second = self.native_leaf("")
        second["menu_id"] = 11
        second["meta"]["menu_id"] = 11
        result = self.compiler.compile([first, second], designed_scene_keys=set())
        self.assertEqual(len(set(result.native_delegate_scene_keys)), 2)

    def test_scene_ready_merge_rejects_a_designed_native_collision(self):
        result = self.compiler.compile([self.native_leaf()], designed_scene_keys=set())
        key = result.native_delegate_scene_keys[0]
        with self.assertRaisesRegex(ValueError, "conflicting execution meaning"):
            self.compiler.merge_scene_ready_contract({"scenes": [{"scene": {"key": key}, "target": {"action_id": 99}}]}, result.scene_shell_rows)

    def test_designed_native_collision_rejected_in_both_orders(self):
        native = self.native_leaf()
        designed = self.native_leaf("module.designed")
        designed["scene_key"] = "entry.module.menu"
        for nodes in ([native, designed], [designed, native]):
            with self.assertRaisesRegex(ValueError, "conflicting execution kinds"):
                self.compiler.compile(nodes, designed_scene_keys={"entry.module.menu"})

    def test_generated_shell_rows_merge_into_scene_ready_contract(self):
        nav = [
            _leaf(
                379,
                506,
                label="项目台账",
                menu_xmlid="smart_construction_core.menu_sc_project_project",
                action_xmlid="smart_construction_core.action_sc_project_project",
                route="/a/506?menu_id=379",
            )
        ]
        result = self.compiler.compile(nav, designed_scene_keys=set())
        contract = self.compiler.merge_scene_ready_contract(
            {"scenes": [], "meta": {"scene_count": 0}},
            result.scene_shell_rows,
        )
        self.assertEqual(len(contract["scenes"]), 1)
        self.assertEqual(contract["meta"]["scene_shell_count"], 1)
        self.assertEqual(contract["scenes"][0]["target"]["action_id"], 506)

    def test_authority_only_native_actions_use_the_same_scene_shell(self):
        result = self.compiler.compile_native_action_carriers([{
            "route_kind": "ADMIN_ROUTE",
            "menu_id": 0,
            "action_id": 102,
            "action_xmlid": "smart_core.action_sc_platform_tenant_onboard_wizard",
            "name": "新建租户",
            "model": "sc.platform.tenant.onboard.wizard",
            "view_modes": ["form"],
        }])
        self.assertEqual(
            result.native_delegate_scene_keys,
            ["entry.smart_core.action_sc_platform_tenant_onboard_wizard"],
        )
        self.assertEqual(
            result.nav[0]["route"],
            "/s/entry.smart_core.action_sc_platform_tenant_onboard_wizard",
        )
        self.assertEqual(len(result.scene_shell_rows), 1)
        self.assertEqual(result.scene_shell_rows[0]["target"]["action_id"], 102)
        self.assertEqual(
            result.scene_shell_rows[0]["target"]["route"],
            "/s/entry.smart_core.action_sc_platform_tenant_onboard_wizard",
        )

    def test_explicit_admin_surface_is_not_converted_to_a_scene_shell(self):
        result = self.compiler.compile([{
            "menu_id": 431,
            "action_id": 808,
            "menu_xmlid": "smart_construction_core.menu_sc_business_config_workbench",
            "route": "/s/entry.smart_construction_core.menu_sc_business_config_workbench",
            "scene_key": "entry.smart_construction_core.menu_sc_business_config_workbench",
            "entry_target": {
                "type": "admin_surface",
                "surface": "business_config",
                "route": "/admin/business-config",
            },
            "meta": {
                "menu_id": 431,
                "action_id": 808,
                "scene_key": "entry.smart_construction_core.menu_sc_business_config_workbench",
            },
        }], designed_scene_keys={
            "entry.smart_construction_core.menu_sc_business_config_workbench",
        })

        node = result.nav[0]
        self.assertEqual(node["route"], "/admin/business-config")
        self.assertEqual(node["entry_target"]["type"], "admin_surface")
        self.assertNotIn("scene_key", node)
        self.assertEqual(result.scene_shell_rows, [])


class HandlingCapabilityAuthorityTests(unittest.TestCase):
    def test_scene_capability_resolves_to_native_groups(self):
        catalog = HANDLING.prepare_handling_catalog([{
            "key": "project.quality",
            "native_capability_group_xmlids": [
                "demo.group_quality_read",
                "demo.group_quality_user",
            ],
            "industry_capabilities": ["quality.view", "quality.rectify"],
            "entry_scene_keys": ["entry.demo.quality_issue"],
        }])
        result = HANDLING.resolve_handling_capabilities(
            catalog,
            ["project.quality"],
        )
        self.assertEqual(
            result["native_capability_group_xmlids"],
            ["demo.group_quality_read", "demo.group_quality_user"],
        )
        self.assertEqual(
            result["industry_capabilities"],
            ["quality.rectify", "quality.view"],
        )

    def test_unselectable_and_unknown_handling_capabilities_fail_closed(self):
        catalog = HANDLING.prepare_handling_catalog([{
            "key": "project.public",
            "native_capability_group_xmlids": [],
            "industry_capabilities": [],
            "entry_scene_keys": ["entry.demo.public"],
        }])
        with self.assertRaisesRegex(
            HANDLING.HandlingCapabilityAuthorityError,
            "WITHOUT_NATIVE_GROUPS",
        ):
            HANDLING.resolve_handling_capabilities(catalog, ["project.public"])
        with self.assertRaisesRegex(
            HANDLING.HandlingCapabilityAuthorityError,
            "UNKNOWN",
        ):
            HANDLING.resolve_handling_capabilities(catalog, ["project.missing"])

    def test_product_entries_require_scene_admission(self):
        result = HANDLING.validate_handling_admission(
            product_entry_scenes={
                "demo.menu_a": "entry.demo.menu_a",
                "demo.menu_b": "",
                "demo.menu_c": "entry.demo.menu_c",
            },
            admitted_menu_xmlids={"demo.menu_a", "demo.orphan"},
        )
        self.assertEqual(result["missing_scene_identity"], ["demo.menu_b"])
        self.assertEqual(
            result["unadmitted_product_entries"],
            ["demo.menu_b", "demo.menu_c"],
        )
        self.assertEqual(result["admitted_non_product_entries"], ["demo.orphan"])


if __name__ == "__main__":
    unittest.main()
