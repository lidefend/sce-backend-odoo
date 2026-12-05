from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.verify import scene_declaration_ownership_guard as guard


def _write_declarations(root: Path, payloads: list[tuple[str, str, str]]) -> None:
    data_dir = root / "addons" / "smart_construction_scene" / "data"
    data_dir.mkdir(parents=True)
    version_records = []
    active_records = []
    for version_id, scene_id, payload in payloads:
        version_records.append(
            f"""
            <record id="{version_id}" model="sc.scene.version">
                <field name="payload_json" eval="{payload}"/>
            </record>
            """
        )
        active_records.append(
            f"""
            <record id="{scene_id}" model="sc.scene">
                <field name="active_version_id" ref="{version_id}"/>
            </record>
            """
        )
    (data_dir / "scenes.xml").write_text(
        "<odoo><data>" + "".join(version_records + active_records) + "</data></odoo>"
    )


class SceneDeclarationOwnershipGuardTest(unittest.TestCase):
    def test_valid_atomic_scene_is_native_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [(
                "version_project_management",
                "scene_project_management",
                """
                {
                    'code': 'project.management',
                    'scene_type': 'atomic',
                    'target': {
                        'menu_xmlid': 'demo.menu_project_management',
                        'action_xmlid': 'demo.action_project_dashboard',
                        'model': 'project.project',
                        'view_xmlid': 'demo.view_project_dashboard',
                        'view_type': 'form',
                        'record_id_from': 'project_id'
                    }
                }
                """,
            )])
            self.assertEqual(guard.audit(root), [])

    def test_atomic_scene_rejects_composition_and_entry_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [(
                "version_project_management",
                "scene_project_management",
                """
                {
                    'code': 'project.management',
                    'scene_type': 'atomic',
                    'blocks': [{'key': 'summary'}],
                    'target': {
                        'menu_xmlid': 'demo.menu_project_management',
                        'action_xmlid': 'demo.action_project_dashboard',
                        'entry_intent': 'project.dashboard.enter',
                        'model': 'project.project',
                        'view_type': 'form'
                    }
                }
                """,
            )])
            errors = guard.audit(root)
            self.assertTrue(any("page/composition facts" in row for row in errors))
            self.assertTrue(any("entry intent" in row for row in errors))

    def test_atomic_scene_requires_native_target_and_context_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [(
                "version_project_management",
                "scene_project_management",
                """
                {
                    'code': 'project.management',
                    'scene_type': 'atomic',
                    'target': {
                        'model': 'project.project',
                        'record_id_from': 'Project ID'
                    }
                }
                """,
            )])
            errors = guard.audit(root)
            self.assertTrue(any("native Menu or Action" in row for row in errors))
            self.assertTrue(any("native view type" in row for row in errors))
            self.assertTrue(any("record_id_from" in row for row in errors))

    def test_dormant_version_is_not_treated_as_the_active_atomic_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [
                (
                    "version_old",
                    "scene_project_management",
                    """
                    {
                        'code': 'project.management',
                        'page': {'blocks': []},
                        'target': {'action_xmlid': 'demo.action_old'}
                    }
                    """,
                ),
                (
                    "version_current",
                    "scene_project_management",
                    """
                    {
                        'code': 'project.management',
                        'scene_type': 'atomic',
                        'target': {
                            'menu_xmlid': 'demo.menu_project_management',
                            'action_xmlid': 'demo.action_project_dashboard',
                            'model': 'project.project',
                            'view_type': 'form',
                            'record_id_from': 'project_id'
                        }
                    }
                    """,
                ),
            ])
            self.assertEqual(guard.audit(root), [])

    def test_active_atomic_scene_cannot_retain_a_page_producing_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [(
                "version_project_management",
                "scene_project_management",
                """
                {
                    'code': 'project.management',
                    'scene_type': 'atomic',
                    'target': {
                        'menu_xmlid': 'demo.menu_project_management',
                        'action_xmlid': 'demo.action_project_dashboard',
                        'model': 'project.project',
                        'view_type': 'form',
                        'record_id_from': 'project_id'
                    }
                }
                """,
            )])
            asset = root / guard.SCENES_ROOT / "projects" / "project.management.scene.yaml"
            asset.parent.mkdir(parents=True)
            asset.write_text(
                "scene_key: project.management\n"
                "scene_type: workspace\n"
                "page:\n"
                "  zones: []\n",
                encoding="utf-8",
            )
            errors = guard.audit(root)
            self.assertTrue(
                any("must not retain a page-producing Scene asset" in row for row in errors)
            )

    def test_duplicate_native_target_and_dormant_compiler_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_declarations(root, [
                (
                    "version_one",
                    "scene_one",
                    """
                    {
                        'code': 'project.management',
                        'scene_type': 'atomic',
                        'target': {
                            'menu_xmlid': 'demo.menu_project_management',
                            'action_xmlid': 'demo.action_project_dashboard',
                            'model': 'project.project',
                            'view_type': 'form',
                            'record_id_from': 'project_id'
                        }
                    }
                    """,
                ),
                (
                    "version_two",
                    "scene_two",
                    """
                    {
                        'code': 'project.dashboard',
                        'target': {
                            'menu_xmlid': 'demo.menu_project_management',
                            'action_xmlid': 'demo.action_project_dashboard'
                        }
                    }
                    """,
                ),
            ])
            compiler = root / guard.COMPILER_PATH
            compiler.parent.mkdir(parents=True)
            compiler.write_text("# dormant compiler\n")
            provider_registry = root / guard.SCENE_PROVIDER_REGISTRY_PATH
            provider_registry.parent.mkdir(parents=True)
            provider_registry.write_text("project_dashboard_scene_content.py\n")
            errors = guard.audit(root)
            self.assertTrue(any("compiler must not exist" in row for row in errors))
            self.assertTrue(any("page provider fallback" in row for row in errors))
            self.assertTrue(any("shares native target" in row for row in errors))


if __name__ == "__main__":
    unittest.main()
