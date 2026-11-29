#!/usr/bin/env python3
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    from scripts.ci import native_view_label_scope
except ImportError:  # Direct script execution adds scripts/ci to sys.path.
    import native_view_label_scope


class NativeViewLabelScopeTests(unittest.TestCase):
    def test_native_view_string_labels_are_label_only(self) -> None:
        old = (
            '<odoo><record id="view" model="ir.ui.view"><field name="arch">'
            '<form><group name="identity" string="Old group">'
            '<field name="vat"/></group></form></field></record></odoo>'
        )
        new = (
            '<odoo><record id="view" model="ir.ui.view"><field name="arch">'
            '<form><group name="identity" string="New group">'
            '<field name="vat" string="New field"/></group></form></field></record></odoo>'
        )
        self.assertTrue(native_view_label_scope.is_label_only_xml(old, new))
        for changed in (
            new.replace('name="vat"', 'name="phone"'),
            new.replace('name="identity"', 'name="contact"'),
            new.replace('name="vat" string="New field"', 'name="vat" readonly="1"'),
            new.replace(
                '<field name="vat"',
                '<field name="phone"/><field name="vat"',
            ),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(
                    native_view_label_scope.is_label_only_xml(old, changed)
                )
        text_old = '<odoo><field name="domain">[("id", "=", 1)]</field></odoo>'
        text_new = '<odoo><field name="domain">[("id", "=", 2)]</field></odoo>'
        self.assertFalse(
            native_view_label_scope.is_label_only_xml(text_old, text_new)
        )

    def test_native_inherited_view_string_attribute_is_label_only(self) -> None:
        old = (
            '<odoo><record id="view" model="ir.ui.view"><field name="arch">'
            '<xpath expr="//field[@name=\'vat\']" position="attributes">'
            '<attribute name="string">Old label</attribute>'
            '</xpath></field></record></odoo>'
        )
        new = old.replace("Old label", "Unified code")
        self.assertTrue(native_view_label_scope.is_label_only_xml(old, new))
        self.assertFalse(
            native_view_label_scope.is_label_only_xml(
                old,
                new.replace('position="attributes"', 'position="after"'),
            )
        )
        self.assertFalse(
            native_view_label_scope.is_label_only_xml(
                old,
                new.replace('name="string"', 'name="class"'),
            )
        )

    def test_mixed_content_tail_change_is_not_label_only(self) -> None:
        old = (
            '<odoo><record id="view" model="ir.ui.view"><field name="arch">'
            '<form><field name="vat" string="Old label"/>Visible old text'
            '</form></field></record></odoo>'
        )
        new = old.replace("Old label", "New label").replace(
            "Visible old text",
            "Visible new text",
        )
        self.assertFalse(native_view_label_scope.is_label_only_xml(old, new))

    def test_string_attribute_outside_native_view_is_not_label_only(self) -> None:
        old = '<odoo><record id="rule" model="ir.rule" string="Old"/></odoo>'
        new = '<odoo><record id="rule" model="ir.rule" string="New"/></odoo>'
        self.assertFalse(native_view_label_scope.is_label_only_xml(old, new))

    def test_native_view_label_scope_uses_real_git_identity(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            path = repo / "addons/example/views/sample.xml"
            path.parent.mkdir(parents=True)
            path.write_text(
                '<odoo><record id="r" model="ir.ui.view"><field name="arch">'
                '<form><field name="vat"/></form></field></record></odoo>',
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.email", "ci@example.invalid"],
                cwd=repo,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "CI"],
                cwd=repo,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, check=True)
            base = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                text=True,
                stdout=subprocess.PIPE,
                check=True,
            ).stdout.strip()
            path.write_text(
                '<odoo><record id="r" model="ir.ui.view"><field name="arch">'
                '<form><field name="vat" string="Unified code"/></form>'
                "</field></record></odoo>",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "head"], cwd=repo, check=True)
            head = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                text=True,
                stdout=subprocess.PIPE,
                check=True,
            ).stdout.strip()
            result = native_view_label_scope.qualify_change(
                repo,
                base=base,
                head=head,
                paths=("addons/example/views/sample.xml",),
            )
        self.assertTrue(result.qualified, result)

    def test_native_label_scope_rejects_agent_authority_changes(self) -> None:
        result = native_view_label_scope.qualify_change(
            Path("."),
            base="a" * 40,
            head="b" * 40,
            paths=(
                "addons/example/views/sample.xml",
                ".agent/context.yaml",
            ),
        )
        self.assertFalse(result.qualified)
        self.assertEqual(result.reason, "non_view_product_path")

    def test_native_label_scope_rejects_agent_filename_prefix(self) -> None:
        result = native_view_label_scope.qualify_change(
            Path("."),
            base="a" * 40,
            head="b" * 40,
            paths=(
                "addons/example/views/sample.xml",
                ".agent/active-runs.json.bak",
            ),
        )
        self.assertFalse(result.qualified)
        self.assertEqual(result.reason, "non_view_product_path")

    def test_native_label_scope_rejects_non_exact_git_identity(self) -> None:
        result = native_view_label_scope.qualify_change(
            Path("."),
            base="HEAD",
            head="b" * 40,
            paths=("addons/example/views/sample.xml",),
        )
        self.assertFalse(result.qualified)
        self.assertEqual(result.reason, "invalid_base_or_head_identity")


if __name__ == "__main__":
    unittest.main()
