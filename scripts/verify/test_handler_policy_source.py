"""Source audits share declared effects and fail closed on unresolved facts."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("handler_policy_source_test", ROOT / "addons/smart_core/tools/handler_policy_source.py")
source = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source)


class HandlerPolicySourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.handlers = self.root / "addons/example/handlers"
        self.handlers.mkdir(parents=True)

    def rows(self, text):
        (self.handlers / "example.py").write_text(text)
        return source.handler_policy_rows(self.root)

    def test_name_and_retry_hint_do_not_invent_mutations(self):
        rows = self.rows("class H:\n INTENT_TYPE='delete.everything'\n EXECUTION_POLICIES=('read',)\n NON_IDEMPOTENT_ALLOWED='retry rationale'\n")
        self.assertFalse(rows[0]["is_write"])

    def test_dynamic_possible_mutation_and_inherited_admission(self):
        rows = self.rows("class Parent:\n REQUIRED_GROUPS=['base.group_user']\n ACL_MODE='explicit_check'\nclass H(Parent):\n INTENT_TYPE='read.entry'\n EXECUTION_POLICIES=('read','create')\n @classmethod\n def execution_policy_for(cls, params): return 'read'\n")
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["is_write"])
        self.assertEqual(rows[0]["required_groups"], ['base.group_user'])
        self.assertEqual(rows[0]["acl_mode"], 'explicit_check')

    def test_unresolved_and_missing_facts_fail_closed(self):
        cases = [
            "INTENT_TYPE=unknown; EXECUTION_POLICIES=('read',)",
            "INTENT_TYPE='x'",
            "INTENT_TYPE='x'; EXECUTION_POLICIES=('unknown',)",
            "INTENT_TYPE='x'; EXECUTION_POLICIES=('read','write')",
            "INTENT_TYPE='x'; EXECUTION_POLICIES=('write',); REQUIRED_GROUPS=unknown",
            "INTENT_TYPE='x'; EXECUTION_POLICIES=('write',); ACL_MODE=unknown",
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises((ValueError, RuntimeError)):
                self.rows('class H: '+case+'\n')

    def test_duplicate_concrete_owners_are_not_silently_deduplicated(self):
        with self.assertRaisesRegex(ValueError, 'duplicate source intent'):
            self.rows("class A:\n INTENT_TYPE='x'\n EXECUTION_POLICIES=('read',)\nclass B:\n INTENT_TYPE='x'\n EXECUTION_POLICIES=('write',)\n")

    def test_new_concrete_intent_cannot_inherit_operation_policy(self):
        with self.assertRaises(RuntimeError):
            self.rows("class Parent:\n EXECUTION_POLICIES=('read',)\nclass H(Parent):\n INTENT_TYPE='x'\n")

    def test_imported_boundary_identity_is_resolved_without_importing_odoo(self):
        boundary = self.root / 'addons/smart_core/utils/backend_contract_boundaries.py'
        boundary.parent.mkdir(parents=True)
        boundary.write_text("BOUNDARY={'intent':'read.entry'}\n")
        rows = self.rows("from imaginary.backend_contract_boundaries import BOUNDARY as B\nclass H:\n INTENT_TYPE=B['intent']\n EXECUTION_POLICIES=('read_subject_mutation',)\n")
        self.assertEqual(rows[0]['intent_type'], 'read.entry')
        self.assertTrue(rows[0]['is_write'])

    def test_explicit_empty_scope_does_not_expand_to_all_handlers(self):
        self.rows("class H:\n INTENT_TYPE='x'\n EXECUTION_POLICIES=('read',)\n")
        self.assertEqual(source.handler_policy_rows(self.root, []), [])


if __name__ == '__main__':
    unittest.main()
