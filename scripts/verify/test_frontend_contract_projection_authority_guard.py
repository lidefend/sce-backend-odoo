from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.verify.frontend_contract_projection_authority_guard import (
    COMPOSITE_VIEW,
    PROJECTION,
    ROOT,
    RUNTIME_SOURCES,
    SHARED_RUNTIME_TESTS,
    validate,
)


class ContractProjectionAuthorityGuardTests(unittest.TestCase):
    def _write_fixture(self, root: Path, *, projection: str, composite: str, tests: str = "fixture") -> None:
        for path in RUNTIME_SOURCES:
            target = root / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(projection if path == PROJECTION else composite, encoding="utf-8")
        for path in SHARED_RUNTIME_TESTS:
            target = root / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(tests, encoding="utf-8")

    @staticmethod
    def _valid_projection() -> str:
        return "\n".join((
            "widget.componentConfig?.blockType",
            "widget.componentConfig?.dataSource",
            "container.zone",
            "container.styleToken",
            "snapshot.pageInfo.viewType",
            "snapshot.pageInfo.layoutType",
            "rule.sourceWidgetId",
            "rule.actionKey",
            "global_actions",
        ))

    def test_valid_projection_uses_only_declared_facts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(root, projection=self._valid_projection(), composite="PageRenderer")
            self.assertEqual(validate(root), [])

    def test_literal_page_semantics_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection() + "\npage_type: 'dashboard'",
                composite="PageRenderer",
            )
            self.assertTrue(any("hardcodes page semantics" in item for item in validate(root)))

    def test_fallback_semantics_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection() + "\ntitle: text(widget.label) || key",
                composite="PageRenderer",
            )
            self.assertTrue(any("fallback semantics" in item for item in validate(root)))

    def test_product_fixture_fact_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection(),
                composite="PageRenderer",
                tests="pageId: 'project.management'",
            )
            self.assertTrue(any("hardcodes product fixture fact" in item for item in validate(root)))

    def test_product_runtime_fact_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection(),
                composite="model: 'project.project'",
            )
            self.assertTrue(any("hardcodes product fact literal" in item for item in validate(root)))

    def test_product_context_key_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection(),
                composite="const project_id = route.query.project_id;",
            )
            self.assertTrue(any("hardcodes product context key" in item for item in validate(root)))

    def test_frontend_runtime_fetch_or_synthesis_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write_fixture(
                root,
                projection=self._valid_projection(),
                composite="runtime_fetch_hints",
            )
            self.assertTrue(any("forbidden frontend production" in item for item in validate(root)))


if __name__ == "__main__":
    unittest.main()
