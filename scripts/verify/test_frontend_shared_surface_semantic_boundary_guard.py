from __future__ import annotations

import unittest

from scripts.verify import frontend_shared_surface_semantic_boundary_guard as guard


class FrontendSharedSurfaceSemanticBoundaryGuardTest(unittest.TestCase):
    def test_model_identity_reconciliation_is_not_a_business_branch(self):
        findings = guard.findings_for_text(
            "frontend/apps/web/src/api/myWork.ts",
            "\n".join((
                "if (button.type !== 'object' || model !== item.target.model) throw gap;",
                "const entry = rows.find(candidate => candidate.model === model);",
                "const same = entry.model === item.target.model;",
            )),
        )
        self.assertEqual(findings, [])

    def test_business_model_literal_comparison_fails_closed(self):
        for text in (
            "if (model === 'project.project') return special;",
            "if ('payment.request' === res_model) return special;",
            "if (model.startsWith('sc.payment.')) return special;",
            "if (['project.project'].includes(model)) return special;",
        ):
            with self.subTest(text=text):
                findings = guard.findings_for_text("frontend/apps/web/src/shared.ts", text)
                self.assertTrue(any(rule_id == "model-branch" for rule_id, *_ in findings))

    def test_field_name_literal_branch_fails_closed(self):
        for text in (
            "if (field.name === 'attachment_ids') return linked;",
            "if (props.field.name !== 'name') return fallback;",
            "if (descriptor.name == 'title') return title;",
        ):
            with self.subTest(text=text):
                findings = guard.findings_for_text("frontend/apps/web/src/shared-form.ts", text)
                self.assertTrue(any(rule_id == "field-name-literal-branch" for rule_id, *_ in findings))


if __name__ == "__main__":
    unittest.main()
