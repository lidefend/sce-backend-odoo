"""Scoped native-field assertions reused by the sole product closure test."""

from odoo.addons.smart_core.core.field_presentation_usage import field_presentation_usage
from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import (
    _field_widget,
    _strict_field_descriptor,
)
from odoo.addons.smart_core.utils.native_field_descriptor import (
    project_native_field_descriptor,
)


def _json_value(value):
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _json_value(item)
            for key, item in value.items()
        }
    return value


class NativeModelFieldReconciliationMixin:
    """Reconcile changed declarations with installed fields and descriptors."""

    def assert_native_model_field_reconciliation(self, scope):
        if scope is None:
            return
        if scope.get("schema_version") != "native-model-field-scope/v1":
            self.fail("invalid native field scope schema")
        if scope.get("mapping_status") != "ready":
            self.fail("native field scope is not executable")

        declarations = []
        if isinstance(scope.get("fields"), list):
            declarations.extend(scope["fields"])
        modules = scope.get("modules")
        if isinstance(modules, list):
            for module_scope in modules:
                declarations.extend(module_scope.get("fields") or [])
        if not declarations:
            self.fail("native field scope is empty")

        for declaration in declarations:
            model_name = declaration["model"]
            field_name = declaration["field"]
            expected_type = declaration["field_type"]
            properties = declaration.get("properties") or {}
            self.assertIn(model_name, self.env)
            model = self.env[model_name]
            removed_result = declaration["removed_field_result"] if declaration["change"] == "removed" else {}
            fallback = removed_result.get("native_fallback")
            if fallback is not None:
                properties = fallback["properties"]
                model = model.with_context(lang="en_US")
            elif declaration["change"] == "removed":
                replacement = removed_result["replacement"]
                self.assertNotIn(field_name, model._fields)
                metadata = model.fields_get([field_name] + ([replacement] if replacement else []))
                self.assertNotIn(field_name, metadata)
                if replacement:
                    native = project_native_field_descriptor(replacement, metadata[replacement])
                    descriptor = _strict_field_descriptor(_field_widget(native, layout_type="form"), model_name=model_name)
                    self.assertEqual(descriptor["fieldCode"], replacement)
                    self.assertEqual(descriptor["fieldType"], removed_result.get("replacement_type", expected_type))
                continue
            self.assertIn(field_name, model._fields)
            field = model._fields[field_name]
            self.assertEqual(field.type, expected_type)
            added_provider = declaration.get("added_field_provider")
            if added_provider is not None:
                self.assertEqual(declaration["change"], "added")
                self.assertTrue(field_name.startswith("sc_"))
                definitions = [
                    declared for klass in reversed(model._model_classes__)
                    for declared in klass.__dict__.get("_field_definitions", ())
                    if declared.name == field_name
                ]
                self.assertEqual([declared._module for declared in definitions], [added_provider],
                                 (model_name, field_name))
                self.assertEqual(field._module, added_provider, (model_name, field_name))
                self.assertEqual(set(field._modules or ()), {added_provider}, (model_name, field_name))
                self.assertFalse(field.related or field.inherited or field.manual, (model_name, field_name))
                self.assertEqual(
                    model.with_context({}).default_get([field_name]).get(field_name),
                    properties["default"], (model_name, field_name, "default_get"),
                )
            metadata = model.fields_get([field_name])[field_name]
            for key, expected in properties.items():
                if key == "default":
                    # Native setup wraps a literal in a callable. A removed default
                    # must have no provider, even if a provider would return False.
                    if expected is None:
                        self.assertIn(field.type, ("many2one", "selection"))
                        self.assertIsNone(field.default, (model_name, field_name))
                        if field.type == "selection":
                            actual = model.with_context({}).default_get([field_name]).get(field_name)
                            self.assertTrue(actual is None or actual is False, (model_name, field_name, actual))
                        continue
                    self.assertEqual(field.type, "selection")
                    self.assertIsInstance(expected, str)
                    self.assertIn(expected, dict(metadata["selection"]))
                    self.assertTrue(callable(field.default), (model_name, field_name))
                    actual = field.default(model)
                elif key in {"compute_sudo", "group_operator"}:
                    self.assertIs(getattr(field, key), expected, (model_name, field_name, key))
                    continue
                elif key == "relation":
                    actual = field.comodel_name
                elif key == "selection":
                    actual = metadata.get("selection")
                elif key in {
                    "compute",
                    "inverse",
                    "related",
                    "inverse_name",
                    "relation",
                    "column1",
                    "column2",
                }:
                    actual = getattr(field, key)
                    if not actual:
                        actual = None if expected is None else ""
                elif key == "sc_ui_usage":
                    actual = metadata["sc_ui_usage"]
                    expected = field_presentation_usage(expected)
                elif key == "help":
                    actual = field.help or ""
                    expected = expected or ""
                elif key == "tracking":
                    actual = getattr(field, "tracking", False) or False
                else:
                    actual = getattr(field, key)
                self.assertEqual(
                    _json_value(actual),
                    _json_value(expected),
                    (model_name, field_name, key),
                )

            native = project_native_field_descriptor(field_name, metadata)
            if native["sc_ui_usage"] == "interaction":
                native["invisible"] = True
            descriptor = _strict_field_descriptor(
                _field_widget(native, layout_type="form"),
                model_name=model_name,
            )
            self.assertIsInstance(descriptor, dict)
            self.assertEqual(descriptor["fieldCode"], field_name)
            self.assertEqual(descriptor["fieldType"], expected_type)
            if "sc_ui_usage" in properties:
                self.assertEqual(descriptor["uiUsage"], field_presentation_usage(properties["sc_ui_usage"]))
            if "string" in properties:
                self.assertEqual(descriptor["label"], properties["string"])
            if "relation" in properties:
                self.assertEqual(
                    descriptor["relation"],
                    properties["relation"],
                )
            if fallback is not None:
                if "domain" in properties:
                    self.assertEqual(
                        _json_value(descriptor["domain"]), properties["domain"],
                        (model_name, field_name, "contract domain"),
                    )
                for lang, label in fallback["labels"].items():
                    localized = model.with_context(lang=lang).fields_get([field_name])[field_name]
                    self.assertEqual(localized["string"], label, (model_name, field_name, lang))
                    native = project_native_field_descriptor(field_name, localized)
                    localized_descriptor = _strict_field_descriptor(
                        _field_widget(native, layout_type="form"), model_name=model_name,
                    )
                    self.assertEqual(localized_descriptor["label"], label, (model_name, field_name, lang))
