from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from native_selection_declaration_guard import validate, violations


class NativeSelectionDeclarationGuardTest(unittest.TestCase):
    def source(self, body: str) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "models.py"
        path.write_text(
            "from odoo import fields\n" + body,
            encoding="utf-8",
        )
        return path

    def test_tuple_constant_is_rejected(self):
        path = self.source(
            "STATES = (('draft', 'Draft'), ('done', 'Done'))\n"
            "value = fields.Selection(STATES)\n"
        )
        self.assertIn("resolves to tuple", violations(path)[0][1])

    def test_tuple_literal_is_rejected(self):
        path = self.source(
            "value = fields.Selection((('draft', 'Draft'), ('done', 'Done')))\n"
        )
        self.assertIn("tuple literal", violations(path)[0][1])

    def test_list_constant_and_list_projection_are_accepted(self):
        path = self.source(
            "STATES = [('draft', 'Draft'), ('done', 'Done')]\n"
            "one = fields.Selection(STATES)\n"
            "two = fields.Selection(list(STATES))\n"
            "three = fields.Selection([('a', 'A')])\n"
        )
        self.assertEqual(violations(path), [])

    def test_callable_or_string_selection_is_accepted(self):
        path = self.source(
            "one = fields.Selection('_selection_value')\n"
            "two = fields.Selection(lambda self: [('a', 'A')])\n"
        )
        self.assertEqual(violations(path), [])

    def test_repository_has_no_runtime_tuple_selection_declarations(self):
        self.assertEqual(validate(), [])


if __name__ == "__main__":
    unittest.main()
