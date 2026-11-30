from odoo.tests.common import TransactionCase, tagged

from ..models.platform_namespace import LIFECYCLE_STATES


@tagged("post_install", "-at_install", "selection_reflection_metadata")
class TestSelectionReflectionMetadata(TransactionCase):
    def test_smart_core_selection_fields_use_reflected_list_form(self):
        offenders = []
        for model_name, model in self.env.registry.models.items():
            for field_name, field in model._fields.items():
                if (
                    field._module == "smart_core"
                    and field.type in {"selection", "reference"}
                    and isinstance(field.selection, tuple)
                ):
                    offenders.append(f"{model_name}.{field_name}")
        self.assertEqual(offenders, [])

    def test_platform_namespace_lifecycle_selection_is_reflected(self):
        expected = [list(pair) for pair in LIFECYCLE_STATES]
        model = self.env["sc.platform.namespace"]
        self.assertEqual(
            model.fields_get(["lifecycle_state"])["lifecycle_state"]["selection"],
            expected,
        )
        field = self.env["ir.model.fields"]._get(
            "sc.platform.namespace",
            "lifecycle_state",
        )
        self.assertEqual(
            [[row.value, row.name] for row in field.selection_ids],
            expected,
        )
