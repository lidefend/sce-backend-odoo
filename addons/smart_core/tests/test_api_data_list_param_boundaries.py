# -*- coding: utf-8 -*-
from contextlib import contextmanager
import importlib
import importlib.util
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch
from pathlib import Path


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, payload=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.payload = payload or {}
        self.context = context or {}


def _install_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _load_handler():
    root = Path(__file__).resolve().parents[1]

    _install_module("odoo")
    _install_module("odoo.tools")
    _install_module("odoo.tools.safe_eval", safe_eval=lambda value, *args, **kwargs: value)
    user_error = type("UserError", (Exception,), {})
    _install_module("odoo.exceptions", UserError=user_error, AccessError=type("AccessError", (user_error,), {}),
                    MissingError=type("MissingError", (Exception,), {}),
                    ValidationError=type("ValidationError", (Exception,), {}))
    _install_module("odoo.http", request=None)
    _install_module(
        "odoo.osv.expression",
        AND=lambda domains: sum(domains, []),
        normalize_domain=lambda domain: domain,
        is_operator=lambda term: isinstance(term, str) and term in ("&", "|", "!"),
        is_leaf=lambda term: isinstance(term, (list, tuple)) and len(term) == 3,
    )

    smart_core_mod = _install_module("odoo.addons.smart_core")
    handlers_mod = _install_module("odoo.addons.smart_core.handlers")
    core_mod = _install_module("odoo.addons.smart_core.core")
    utils_mod = _install_module("odoo.addons.smart_core.utils")
    _install_module("odoo.addons")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]

    _install_module("odoo.addons.smart_core.core.base_handler", BaseIntentHandler=_BaseIntentHandler)
    _install_module(
        "odoo.addons.smart_core.core.api_data_execution_policy",
        authoritative_context_default_fields=lambda context, fields: tuple(
            sorted(
                key[len("default_") :]
                for key in (context or {})
                if key.startswith("default_") and key[len("default_") :] in fields
            )
        ),
        client_requested_sudo=lambda params: False,
        merge_orm_create_defaults=lambda model, vals, **kwargs: dict(vals or {}),
        resolve_api_data_sudo=lambda params: False,
    )
    _install_module(
        "odoo.addons.smart_core.core.project_context",
        apply_business_scope_domain=lambda env_model, domain, params=None, context=None: (domain, {"applied": False}),
        apply_project_scope_domain=lambda env_model, domain, project_id: (domain, {"applied": False}),
        selected_record_context_id_from_context=lambda params, context: None,
        record_in_business_scope=lambda *args: (True, {}),
        selected_project_id_from_context=lambda params, context: None,
    )
    _install_module(
        "odoo.addons.smart_core.utils.extension_hooks",
        call_extension_hook_first=lambda *args, **kwargs: None,
    )
    reason_mod = _install_module("odoo.addons.smart_core.utils.reason_codes")
    reason_mod.REASON_CONFLICT = "CONFLICT"
    reason_mod.REASON_BUSINESS_RULE_FAILED = "BUSINESS_RULE_FAILED"
    reason_mod.REASON_CURRENCY_FIELD_MISSING = "CURRENCY_FIELD_MISSING"
    reason_mod.REASON_CURRENCY_FIELD_NOT_READABLE = "CURRENCY_FIELD_NOT_READABLE"
    reason_mod.REASON_CURRENCY_SCOPE_UNVERIFIED = "CURRENCY_SCOPE_UNVERIFIED"
    reason_mod.REASON_INTERNAL_ERROR = "INTERNAL_ERROR"
    reason_mod.REASON_MULTI_CURRENCY_AGGREGATION_PROHIBITED = "MULTI_CURRENCY_AGGREGATION_PROHIBITED"
    reason_mod.REASON_NOT_FOUND = "NOT_FOUND"
    reason_mod.REASON_OK = "OK"
    reason_mod.REASON_PERMISSION_DENIED = "PERMISSION_DENIED"
    reason_mod.REASON_PROJECT_SCOPE_DENIED = "PROJECT_SCOPE_DENIED"
    reason_mod.REASON_READONLY_PROJECTION_MUTATION_DENIED = "READONLY_PROJECTION_MUTATION_DENIED"
    reason_mod.REASON_RECORD_VERSION_CONFLICT = "RECORD_VERSION_CONFLICT"
    reason_mod.REASON_USER_ERROR = "USER_ERROR"
    reason_mod.failure_meta_for_reason = lambda reason: {"reason_code": reason}

    request_params_name = "odoo.addons.smart_core.core.request_params"
    sys.modules.pop(request_params_name, None)
    request_params_spec = importlib.util.spec_from_file_location(
        request_params_name, root / "core" / "request_params.py"
    )
    request_params_module = importlib.util.module_from_spec(request_params_spec)
    sys.modules[request_params_name] = request_params_module
    request_params_spec.loader.exec_module(request_params_module)

    module_name = "odoo.addons.smart_core.handlers.api_data"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "api_data.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestApiDataListParamBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()
        self.handler = self.module.ApiDataHandler(env={})

    def test_one2many_creation_keeps_readonly_company_under_native_owner(self):
        company = types.SimpleNamespace(related="version_id.company_id", readonly=True)
        partner = types.SimpleNamespace(related=None, readonly=False)
        child = Mock()
        child.with_context.return_value = child
        child._fields = {"company_id": company, "partner_id": partner}
        self.handler.env = type("ContextEnv", (dict,), {"context": {}})({"x.line": child})
        self.handler._prepare_create_vals = Mock(side_effect=lambda model, vals: vals)
        self.handler._record_field_value_for_child = Mock(
            side_effect=lambda parent, field: {"company_id": 3, "partner_id": 5}.get(field),
        )
        relation = types.SimpleNamespace(comodel_name="x.line", inverse_name=None)
        record = types.SimpleNamespace(id=7)

        incoming = {"group_xmlid": "x.group"}
        self.assertEqual(
            self.handler._prepare_one2many_create_vals(record, relation, incoming),
            {"group_xmlid": "x.group", "partner_id": 5},
        )
        self.handler._record_field_value_for_child.assert_called_once_with(record, "partner_id")
        self.assertEqual(
            self.handler._prepare_one2many_create_vals(record, relation, {"company_id": 9}),
            {"company_id": 9, "partner_id": 5},
        )

    def test_one2many_creation_leaves_computed_schedule_to_native_create(self):
        child = Mock()
        child.with_context.return_value = child
        planned_date = types.SimpleNamespace(compute="_compute_native_schedule")
        child._fields = {"date_planned": planned_date}
        self.handler.env = type("ContextEnv", (dict,), {"context": {}})({"x.line": child})
        self.handler._prepare_create_vals = Mock(side_effect=lambda model, vals: vals)
        self.handler._record_field_value_for_child = Mock(return_value="2026-12-29 09:30:00")
        relation = types.SimpleNamespace(comodel_name="x.line", inverse_name=None)
        record = types.SimpleNamespace(id=7)

        for incoming in ({}, {"date_planned": False}, {"date_planned": "2027-01-11 09:30:00"}):
            with self.subTest(incoming=incoming):
                self.assertEqual(
                    self.handler._prepare_one2many_create_vals(record, relation, incoming),
                    incoming,
                )
        self.handler._record_field_value_for_child.assert_not_called()

        planned_date.compute = None
        self.assertEqual(
            self.handler._prepare_one2many_create_vals(record, relation, {}),
            {"date_planned": "2026-12-29 09:30:00"},
        )
        self.handler._record_field_value_for_child.assert_called_once_with(record, "date_order")

    def test_create_defaults_do_not_materialize_unsupplied_readonly_fields(self):
        policy_path = Path(__file__).resolve().parents[1] / "core" / "api_data_execution_policy.py"
        spec = importlib.util.spec_from_file_location("create_default_policy_under_test", policy_path)
        policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(policy)

        class _Field:
            def __init__(self, readonly):
                self.readonly = readonly

        class _Model:
            _name = "x.model"
            _fields = {
                "name": _Field(False),
                "state": _Field(True),
                "source_kind": _Field(True),
                "description": _Field(False),
                "lifecycle": _Field(False),
                "user_id": _Field(True),
            }
            env = types.SimpleNamespace(uid=7)

            def default_get(self, names):
                self.requested_defaults = set(names)
                defaults = {
                    "state": "enabled", "source_kind": "enterprise",
                    "description": "Default description", "lifecycle": "draft",
                }
                return {name: defaults[name] for name in names if name in defaults}

        original = self.module.merge_orm_create_defaults
        self.module.merge_orm_create_defaults = policy.merge_orm_create_defaults
        self.addCleanup(setattr, self.module, "merge_orm_create_defaults", original)
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *args: ["lifecycle"]
        self.addCleanup(setattr, self.module, "call_extension_hook_first", original_hook)
        for explicit in ({}, {"state": "disabled"}, {"source_kind": False}, {"lifecycle": "submitted"}):
            with self.subTest(explicit=explicit):
                model = _Model()
                vals = {"name": "Role", **explicit}
                self.assertEqual(
                    self.handler._prepare_create_vals(model, vals),
                    {**vals, "description": "Default description"},
                )
                self.assertEqual(model.requested_defaults, {"description"})
                self.assertEqual(vals, {"name": "Role", **explicit})

        for protected in ("state", "source_kind", "user_id", "lifecycle"):
            with self.subTest(retry_field=protected):
                vals = {"name": "Role"}
                self.assertFalse(self.handler._fill_not_null_column_fallback(_Model(), vals, protected))
                self.assertEqual(vals, {"name": "Role"})

    def test_invalid_limit_returns_bad_request(self):
        result = self.handler._op_list("x.model", {"limit": "bad"}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "limit 无效")

    def test_list_field_semantics_validate_formal_source_and_translate_order(self):
        field = lambda field_type: types.SimpleNamespace(type=field_type)

        class _Model:
            _fields = {
                "visible_amount": field("char"),
                "amount": field("monetary"),
            }

        model = _Model()
        self.handler._filter_readable_fields = lambda _model, names: list(names)
        semantics = self.handler._normalize_list_field_semantics(
            model,
            [{
                "display_field": "visible_amount",
                "value_field": "amount",
                "aggregation_field": "amount",
                "sort_field": "amount",
                "filter_field": "amount",
                "export_field": "amount",
                "data_type": "monetary",
                "aggregate": "sum",
            }],
            ["visible_amount"],
        )

        self.assertEqual(semantics["visible_amount"]["aggregation_field"], "amount")
        self.assertEqual(
            self.handler._translate_semantic_order("visible_amount desc, id asc", semantics),
            "amount desc, id asc",
        )

    def test_list_field_semantics_reject_unrequested_or_non_numeric_sum(self):
        field = lambda field_type: types.SimpleNamespace(type=field_type)

        class _Model:
            _fields = {
                "visible_name": field("char"),
                "name": field("char"),
                "amount": field("monetary"),
            }

        model = _Model()
        self.handler._filter_readable_fields = lambda _model, names: list(names)
        semantics = self.handler._normalize_list_field_semantics(
            model,
            [
                {
                    "display_field": "missing_display",
                    "value_field": "amount",
                    "aggregation_field": "amount",
                    "aggregate": "sum",
                },
                {
                    "display_field": "visible_name",
                    "value_field": "name",
                    "aggregation_field": "name",
                    "aggregate": "sum",
                },
            ],
            ["visible_name"],
        )

        self.assertNotIn("missing_display", semantics)
        self.assertEqual(semantics["visible_name"]["aggregate"], "none")
        self.assertEqual(semantics["visible_name"]["aggregation_field"], "")

    def test_selection_labels_stay_bound_to_each_authorized_value(self):
        model = types.SimpleNamespace(_fields={
            "phase": types.SimpleNamespace(type="selection"),
            "other": types.SimpleNamespace(type="selection"),
            "name": types.SimpleNamespace(type="char"),
        })
        model.browse = lambda ids: model
        def labels(names):
            self.assertEqual(names, {"phase", "other"})
            return {4: {"phase": {"value": "a", "label": "First", "private": 1},
                        "other": {"value": "a", "label": "Hidden"}},
                    5: {"phase": {"value": "b", "label": "Stale"}},
                    6: {"phase": {"value": "a", "label": "Second"}},
                    7: {"phase": {"value": "a", "label": "Absent"}}}
        model._sc_selection_display_values = labels
        rows = [{"id": 4, "phase": "a", "name": "sample"}, {"id": 5, "phase": "a"},
                {"id": 6, "phase": "a", "other": "b"}]
        result = self.handler._attach_relation_display_values(model, rows)
        self.assertEqual(result[0]["__display_values"], {"phase": {"value": "a", "label": "First"}})
        self.assertNotIn("__display_values", result[1])
        self.assertEqual(result[2]["__display_values"]["phase"]["label"], "Second")
        self.assertEqual([row["phase"] for row in rows], ["a"] * 3)

    def test_x2many_list_values_receive_backend_owned_display_projection(self):
        field = lambda field_type, comodel_name="": types.SimpleNamespace(
            type=field_type,
            comodel_name=comodel_name,
        )

        class _RelatedRecords:
            def __init__(self, ids):
                self.ids = ids

            def exists(self):
                return self

            def read(self, fields):
                self.requested_fields = fields
                labels = {11: "项目经理", 12: "财务复核"}
                return [{"id": item, "display_name": labels[item]} for item in self.ids if item in labels]

        class _RelatedModel:
            _fields = {"display_name": field("char")}

            def browse(self, ids):
                return _RelatedRecords(ids)

        class _Model:
            _name = "x.user"
            _fields = {
                "role_ids": field("many2many", "x.role"),
                "name": field("char"),
            }

        model = _Model()
        model.env = {"x.role": _RelatedModel()}
        self.handler._filter_readable_fields = lambda _model, names: list(names)
        rows = [
            {"id": 1, "name": "A", "role_ids": [12, 11]},
            {"id": 2, "name": "B", "role_ids": []},
        ]

        result = self.handler._attach_relation_display_values(
            model,
            rows,
            {"role_ids": {"value_field": "role_ids", "presentation": "relation_tags"}},
        )

        self.assertEqual(
            result[0]["__display_values"]["role_ids"],
            [
                {"id": 12, "label": "财务复核"},
                {"id": 11, "label": "项目经理"},
            ],
        )
        self.assertNotIn("__display_values", result[1])

    def test_attachment_display_is_bound_to_readable_members_of_each_role_field(self):
        attachment_field = types.SimpleNamespace(type="many2many", comodel_name="ir.attachment")
        other_field = types.SimpleNamespace(type="many2many", comodel_name="x.other")
        attachments = Mock()
        attachments._rec_name = "name"

        def browse(ids):
            result = Mock()
            rows = {11: "Technical attachment", 33: "Business attachment"}

            def read(fields):
                if 22 in ids:
                    raise self.module.AccessError("Attachment is outside the caller's access")
                return [{"id": item, "name": rows[item]} for item in ids]

            result.exists.return_value.read.side_effect = read
            return result

        attachments.browse.side_effect = browse
        model = Mock(_name="tender.bid", _fields={
            "tech_attachment_ids": attachment_field, "biz_attachment_ids": attachment_field, "other_ids": other_field,
        }, env={"ir.attachment": attachments})
        self.handler._filter_readable_fields = lambda _model, _names: ["id", "name"]
        rows = [{"id": 1, "tech_attachment_ids": [11, 22], "biz_attachment_ids": [33], "other_ids": [44]}]
        self.handler._attach_relation_display_values(model, rows, {}, attachment_fields=list(model._fields))
        self.assertEqual(rows[0]["__display_values"], {
            "tech_attachment_ids": [{"id": 11, "label": "Technical attachment"}],
            "biz_attachment_ids": [{"id": 33, "label": "Business attachment"}],
        })
        attachments.assert_not_called()
        self.assertEqual(rows[0]["tech_attachment_ids"], [11, 22])

    def test_reference_model_companion_is_native_and_field_authorized(self):
        model = Mock(_fields={
            "source_id": types.SimpleNamespace(type="many2one_reference", model_field="source_model"),
            "source_model": types.SimpleNamespace(type="char"),
            "other_field": types.SimpleNamespace(type="char"),
        })
        model.check_field_access_rights.return_value = ["source_id", "source_model", "other_field"]
        self.assertEqual(self.handler._read_fields_with_reference_models(model, ["source_id", "id"]),
                         ["source_id", "id", "source_model"])
        self.assertEqual(self.handler._read_fields_with_reference_models(model, ["source_id", "source_model"]),
                         ["id", "source_id", "source_model"])
        model.check_field_access_rights.return_value = ["source_id", "other_field"]
        self.assertEqual(self.handler._read_fields_with_reference_models(model, ["source_id"]), ["id", "source_id"])

    def test_read_projection_preserves_allowed_fields_and_checks_comodel_once(self):
        def relation(field_type, comodel, **overrides):
            return types.SimpleNamespace(**{
                "type": field_type, "comodel_name": comodel,
                "store": True, "compute": None, "related": None, **overrides,
            })

        restricted = Mock()
        restricted.check_access_rights.return_value = False
        allowed = Mock()
        allowed.check_access_rights.return_value = True
        model = Mock(_fields={
            "name": object(),
            "private_note": object(),
            "tags": relation("many2many", "x.tag"),
            "lines": relation("one2many", "x.restricted"),
            "other_lines": relation("many2many", "x.restricted"),
            "computed_lines": relation("one2many", "x.restricted", compute="_compute_lines"),
            "related_lines": relation("many2many", "x.restricted", related="other_id.line_ids"),
            "owner": relation("many2one", "x.restricted"),
        }, env={"x.restricted": restricted, "x.tag": allowed})
        model.check_field_access_rights.return_value = [name for name in model._fields if name != "private_note"]

        self.assertEqual(
            self.handler._read_fields_with_reference_models(model, list(model._fields)),
            ["id", "name", "tags", "computed_lines", "related_lines", "owner"],
        )
        model.check_field_access_rights.assert_called_once_with("read", None)
        restricted.check_access_rights.assert_called_once_with("read", raise_exception=False)
        allowed.check_access_rights.assert_called_once_with("read", raise_exception=False)

    def test_detail_projects_only_native_readable_many2many_labels(self):
        tags = Mock()
        tags._rec_name = "name"
        tags.search.return_value.read.return_value = [{"id": 5, "name": "Available tag"}]
        model = types.SimpleNamespace(
            _fields={
                "tag_ids": types.SimpleNamespace(type="many2many", comodel_name="x.tag"),
                "line_ids": types.SimpleNamespace(type="one2many", comodel_name="x.tag"),
            },
            env={"x.tag": tags},
        )
        self.handler._filter_readable_fields = Mock(return_value=["id", "name"])
        rows = [{"tag_ids": [5, 6], "line_ids": [5]}, {"tag_ids": []}]
        self.handler._attach_relation_display_values(model, rows, attachment_fields=model._fields)

        tags.search.assert_called_once_with([("id", "in", [5, 6])])
        tags.browse.assert_not_called()
        self.assertEqual(rows[0]["__display_values"], {"tag_ids": [{"id": 5, "label": "Available tag"}]})
        self.assertEqual(rows[0]["tag_ids"], [5, 6])
        self.assertNotIn("__display_values", rows[1])

    def test_read_and_list_share_filtered_projection_and_fail_closed(self):
        for operation in ("read", "versioned_read", "list"):
            with self.subTest(operation=operation):
                handler, records = self._versioned_read_fixture()
                model = handler.env["x.model"]
                model._fields["lines"] = types.SimpleNamespace(
                    type="one2many", comodel_name="x.order.line",
                    store=True, compute=None, related=None,
                )
                model.env["x.order.line"].check_access_rights.return_value = False
                model.search.return_value = records
                params = {"ids": [1], "fields": ["amount", "lines"]}
                invoke = handler._op_list if operation == "list" else handler._op_read
                token = self.module.TOKEN_FIELD
                if operation == "versioned_read":
                    params["fields"].append(token)

                records.read.return_value = [{"id": 1, "amount": 100}]
                with patch.object(self.module, "read_row_version", return_value="row:ok"):
                    data, meta = invoke("x.model", params, {}, False)
                row, = data["records"]
                self.assertEqual(list(row), meta["fields"])
                self.assertEqual(set(row), {"id", "amount", token} if operation == "versioned_read" else {"id", "amount"})
                records.read.assert_called_once_with(["id", "amount"])

                records.read.reset_mock()
                records.read.side_effect = self.module.AccessError("unexpected native denial")
                with patch.object(self.module, "read_row_version", return_value="row:ok"):
                    error = invoke("x.model", params, {}, False)
                self.assertEqual(error["error"]["code"], 403)
                records.read.assert_called_once_with(["id", "amount"])

    def test_x2many_display_projection_requires_relation_tag_semantics(self):
        field = lambda field_type, comodel_name="": types.SimpleNamespace(
            type=field_type,
            comodel_name=comodel_name,
        )
        model = types.SimpleNamespace(
            _fields={
                "role_ids": field("many2many", "x.role"),
                "user_ids": field("many2many", "res.users"),
                "attachment_ids": field("many2many", "ir.attachment"),
            },
        )
        self.handler._filter_readable_fields = lambda _model, names: list(names)

        semantics = self.handler._normalize_list_field_semantics(
            model,
            [
                {"display_field": "role_ids", "value_field": "role_ids", "widget": "many2many_tags"},
                {"display_field": "user_ids", "value_field": "user_ids", "widget": "many2many_avatar_user"},
                {"display_field": "attachment_ids", "value_field": "attachment_ids", "widget": "many2many_binary"},
            ],
            ["role_ids", "user_ids", "attachment_ids"],
        )

        self.assertEqual(semantics["role_ids"]["presentation"], "relation_tags")
        self.assertEqual(semantics["user_ids"]["presentation"], "relation_tags")
        self.assertEqual(semantics["attachment_ids"]["presentation"], "default")

    def test_x2many_display_projection_fails_closed_without_related_read_access(self):
        field = lambda field_type, comodel_name="": types.SimpleNamespace(
            type=field_type,
            comodel_name=comodel_name,
        )

        model = types.SimpleNamespace(
            _name="x.user",
            _fields={"role_ids": field("many2many", "x.role")},
            env={"x.role": types.SimpleNamespace(_fields={"display_name": field("char")})},
        )
        self.handler._filter_readable_fields = lambda _model, _names: []
        rows = [{"id": 1, "role_ids": [11]}]

        result = self.handler._attach_relation_display_values(
            model,
            rows,
            {"role_ids": {"value_field": "role_ids", "presentation": "relation_tags"}},
        )

        self.assertNotIn("__display_values", result[0])

    def test_x2many_display_projection_uses_rec_name_for_virtual_display_name(self):
        field = lambda field_type, comodel_name="": types.SimpleNamespace(
            type=field_type,
            comodel_name=comodel_name,
        )

        class _RelatedRecords:
            def __init__(self):
                self.requested_fields = []

            def exists(self):
                return self

            def read(self, fields):
                self.requested_fields = fields
                return [{"id": 1, "name": "四川智汇某某建设集团有限公司"}]

        records = _RelatedRecords()

        class _RelatedModel:
            _fields = {"name": field("char")}
            _rec_name = "name"

            def browse(self, ids):
                return records

        model = types.SimpleNamespace(
            _name="res.users",
            _fields={"company_ids": field("many2many", "res.company")},
            env={"res.company": _RelatedModel()},
        )
        self.handler._filter_readable_fields = lambda _model, names: [
            name for name in names if name in {"id", "name"}
        ]
        rows = [{"id": 1, "company_ids": [1]}]

        result = self.handler._attach_relation_display_values(
            model,
            rows,
            {"company_ids": {"value_field": "company_ids", "presentation": "relation_tags"}},
        )

        self.assertEqual(
            result[0]["__display_values"]["company_ids"],
            [{"id": 1, "label": "四川智汇某某建设集团有限公司"}],
        )
        self.assertEqual(records.requested_fields, ["name"])

    def test_x2many_display_projection_keeps_individually_readable_records(self):
        access_error = sys.modules["odoo.exceptions"].AccessError
        field = lambda field_type, comodel_name="": types.SimpleNamespace(
            type=field_type,
            comodel_name=comodel_name,
        )

        class _RelatedRecords:
            def __init__(self, ids):
                self.ids = ids

            def exists(self):
                return self

            def read(self, fields):
                if self.ids == [1, 2]:
                    raise access_error("record rule denied the mixed batch")
                return [{"id": 1, "name": "Visible company"}]

        class _RelatedModel:
            _fields = {"name": field("char")}
            _rec_name = "name"

            def browse(self, ids):
                return _RelatedRecords(ids)

        model = types.SimpleNamespace(
            _name="res.users",
            _fields={"company_ids": field("many2many", "res.company")},
            env={"res.company": _RelatedModel()},
        )
        self.handler._filter_readable_fields = lambda _model, names: list(names)
        rows = [{"id": 1, "company_ids": [1, 2]}]

        result = self.handler._attach_relation_display_values(
            model,
            rows,
            {"company_ids": {"value_field": "company_ids", "presentation": "relation_tags"}},
        )

        self.assertEqual(
            result[0]["__display_values"]["company_ids"],
            [{"id": 1, "label": "Visible company"}],
        )

    def test_semantic_aggregates_return_authoritative_page_and_filtered_sums(self):
        class _Model:
            _fields = {"currency_id": object()}

            def read_group(self, domain, fields, group_by, lazy=False):
                self.last_currency_domain = domain
                return [{"currency_id": [1, "CNY"], "currency_id_count": 240}]

        model = _Model()
        calls = []
        self.handler._filter_readable_fields = lambda _model, names: list(names)

        def numeric(_model, domain, fields):
            calls.append((domain, fields))
            return {"amount": {"sum": 4790.0 if ("id", "in", [1, 2]) in domain else 83272.5}}

        self.handler._build_numeric_aggregates = numeric
        self.handler._filter_readable_fields = lambda _model, names: list(names)
        result = self.handler._build_semantic_aggregates(
            model,
            [("company_id", "=", 1)],
            [{"id": 1}, {"id": 2}],
            {
                "visible_amount": {
                    "value_field": "amount",
                    "aggregation_field": "amount",
                    "data_type": "monetary",
                    "currency_field": "currency_id",
                    "aggregate": "sum",
                },
            },
        )

        self.assertEqual(result["visible_amount"]["page_sum"], 4790.0)
        self.assertEqual(result["visible_amount"]["sum"], 83272.5)
        self.assertEqual(result["visible_amount"]["currency_id"], 1)
        self.assertEqual(calls[0][0], [("company_id", "=", 1)])
        self.assertIn(("id", "in", [1, 2]), calls[1][0])

    def test_semantic_aggregates_fail_closed_for_multiple_currencies(self):
        class _Model:
            _fields = {"currency_id": object()}

            def read_group(self, domain, fields, group_by, lazy=False):
                return [
                    {"currency_id": [1, "CNY"]},
                    {"currency_id": [2, "USD"]},
                ]

        self.handler._filter_readable_fields = lambda _model, names: list(names)
        result = self.handler._build_semantic_aggregates(
            _Model(),
            [],
            [{"id": 1}],
            {
                "visible_amount": {
                    "value_field": "amount",
                    "aggregation_field": "amount",
                    "data_type": "monetary",
                    "currency_field": "currency_id",
                    "aggregate": "sum",
                },
            },
        )

        self.assertEqual(result["visible_amount"]["aggregate"], "none")
        self.assertEqual(
            result["visible_amount"]["reason_code"],
            "MULTI_CURRENCY_AGGREGATION_PROHIBITED",
        )

    def test_negative_offset_returns_bad_request(self):
        result = self.handler._op_list("x.model", {"offset": -1}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "offset 无效")

    def test_invalid_group_paging_returns_bad_request(self):
        cases = [
            ("group_offset", -1),
            ("group_page_size", "bad"),
            ("group_limit", 0),
            ("group_sample_limit", "bad"),
        ]
        for field, value in cases:
            with self.subTest(field=field):
                result = self.handler._op_list("x.model", {field: value}, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], 400)
                self.assertEqual(result["error"]["message"], f"{field} 无效")

    def test_group_paging_reaches_its_partial_last_page(self):
        model = types.SimpleNamespace(_name="x.model", _fields={})
        group = {"domain": [("kind", "=", "active")], "field": "kind", "value": "active"}
        key = self.handler._build_group_key("kind", "active")

        for count, requested, applied, expected in (
            (5, 0, 0, [1, 2, 3]),
            (5, 3, 3, [4, 5]),
            (5, 6, 3, [4, 5]),
            (6, 3, 3, [4, 5, 6]),
            (0, 3, 0, []),
        ):
            with self.subTest(count=count, requested=requested):
                rows = [{"id": record_id} for record_id in range(1, count + 1)]

                def read(_model, _domain, _fields, _order, limit, offset):
                    return rows[offset:offset + limit], None, False

                with patch.object(self.handler, "_search_read_with_order", side_effect=read):
                    page, = self.handler._build_grouped_rows(
                        model, [], "kind", ["id"], group_page_size=3,
                        group_page_offsets={key: requested}, group_summary=[{**group, "count": count}],
                    )
                self.assertEqual([row["id"] for row in page["sample_rows"]], expected)
                self.assertEqual(page["page_applied_offset"], applied)
                self.assertEqual(page["page_max_offset"], 3 if count > 3 else 0)
                self.assertEqual(page["page_clamped"], requested != applied)
                self.assertEqual(page["page_has_next"], applied + 3 < count)

    def test_invalid_group_page_offsets_returns_bad_request(self):
        cases = [
            {"group:1": "bad"},
            {"": 0},
            "group%3A1:bad",
            "malformed",
            ["group:1", 0],
        ]
        for value in cases:
            with self.subTest(value=value):
                result = self.handler._op_list("x.model", {"group_page_offsets": value}, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], 400)
                self.assertEqual(result["error"]["message"], "group_page_offsets 无效")

    def test_draft_candidate_context_and_native_domain_use_the_same_requirement(self):
        from xml.etree import ElementTree
        from odoo.addons.smart_core.core import native_relation_context as native

        project_field = Mock(type="many2one", comodel_name="x.project")
        parent = MagicMock(_name="x.parent", _fields={
            "project_id": project_field,
            "target_id": Mock(type="many2one", comodel_name="x.target"),
        })
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 7
        target = MagicMock(_fields={"project_id": project_field})
        project = MagicMock()

        parent.env.__getitem__.side_effect = {"x.target": target, "x.project": project}.__getitem__
        reference = {"model": "x.parent", "record_id": 0, "view_id": 2,
                     "field": "target_id", "locator": "/form[1]/field[1]"}
        domain = "[('project_id', '=', project_id)]"
        occurrence = ElementTree.Element("field", {"context": "{}", "domain": domain})
        self.assertEqual(native.candidate_dependency_status(parent, 0, "target_id", "{}", domain), (
            "requires_draft_values", {"parent_field": "project_id", "target_field": "project_id", "operator": "="},
        ))
        self.assertEqual(native.candidate_dependency_status(parent, 0, "target_id", "{}", "[('project_id', '=', 7)]"),
                         ("independent", None))
        with patch.object(native, "candidate_source", return_value=(parent, occurrence)):
            result = self.handler._op_list("x.target", {
                "relation_context": reference, "fields": ["id"], "values": {"project_id": 99},
            }, {}, False)
            self.assertEqual(result["error"]["code"], 422)
            self.assertEqual(result["error"]["reason_code"], "RELATION_DRAFT_CONTEXT_REQUIRED")

            query = [("project_id", "=", 7)]
            scope = Mock(return_value=(True, {}))
            self.assertEqual(native.resolve_candidate_query(parent, occurrence, "target_id", {}, scope, query),
                             [["project_id", "=", 7]])
            project.browse.assert_called_once_with(7)
            scope.assert_called_once_with(project, 7, {}, {})
            project.browse.return_value.exists.return_value.check_access_rule.assert_called_once_with("read")

            with self.assertRaises(native.NativeRelationDraftContextRequired):
                native.resolve_candidate_query(parent, occurrence, "target_id", {}, scope, query + [("project_id", "=", 8)])
            with self.assertRaisesRegex(native.NativeRelationContextError, "draft relation source unavailable"):
                native.resolve_candidate_query(parent, occurrence, "target_id", {}, Mock(return_value=(False, {})), query)

    def test_draft_project_binds_with_server_default_company(self):
        from xml.etree import ElementTree
        from odoo.addons.smart_core.core import native_relation_context as native

        project_field = Mock(type="many2one", comodel_name="x.project")
        company_field = Mock(type="many2one", comodel_name="res.company")
        fields = {
            "project_id": project_field,
            "company_id": company_field,
            "target_id": Mock(type="many2one", comodel_name="x.target"),
        }
        parent = MagicMock(_name="x.parent", _fields=fields)
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 7
        parent.env["x.target"]._fields = fields

        class Draft:
            _fields = fields

            def __getitem__(self, name):
                return types.SimpleNamespace(id=3) if name == "company_id" else False

        parent.new.return_value = Draft()
        domain = "[('project_id','=',project_id),('company_id','=',company_id)]"
        policy = {}
        native.declare_parent_dependency(
            policy, "candidate_query",
            *native.candidate_dependency_status(parent, 0, "target_id", "{}", domain),
        )
        declared = policy["relationDraftPolicy"]["candidate_query"]
        self.assertTrue(declared["accepts_draft_values"])
        self.assertEqual(declared["draft_defaults"], {"company_id": 3})
        self.assertEqual(declared["draft_input"], {
            "carrier": "domain", "parent_field": "project_id", "target_field": "project_id", "operator": "=",
        })
        occurrence = ElementTree.Element("field", {"domain": domain})
        allowed = Mock(return_value=(True, {}))
        self.assertEqual(native.resolve_candidate_query(
            parent, occurrence, "target_id", {}, allowed, [("project_id", "=", 77), ("company_id", "=", 9)],
        ), [["project_id", "=", 77], ["company_id", "=", 3]])
        with self.assertRaises(native.NativeRelationDraftContextRequired):
            native.resolve_candidate_query(parent, occurrence, "target_id", {}, allowed, [])
        with self.assertRaises(native.NativeRelationContextError):
            native.resolve_candidate_query(
                parent, occurrence, "target_id", {}, Mock(return_value=(False, {})), [("project_id", "=", 77)],
            )
        self.assertEqual(native.candidate_dependency_status(
            parent, 0, "target_id", "{}", "['|',('project_id','=',project_id),('company_id','=',company_id)]",
        ), ("requires_saved_parent", None))

    def test_relation_query_keeps_native_domain_without_client_domain(self):
        from xml.etree import ElementTree

        from odoo.addons.smart_core.core import native_relation_context as native

        fields = {"company_id": types.SimpleNamespace(type="many2one", comodel_name="res.company")}
        parent = MagicMock(_name="x.parent", _fields=fields)
        parent.env.context = {}
        parent.env.uid = 7
        parent.read.return_value = [{"company_id": [8, "Assigned company"]}]
        for record_id, domain, expected in (
            (0, "[('state', '=', 'enabled')]", [["state", "=", "enabled"]]),
            (0, "[('id', '!=', uid), ('active', '=', True)]", [["id", "!=", 7], ["active", "=", True]]),
            (12, "[('company_id', '=', company_id)]", [["company_id", "=", 8]]),
        ):
            with self.subTest(record_id=record_id, domain=domain):
                parent.__bool__.return_value = bool(record_id)
                parent.id = record_id
                occurrence = ElementTree.Element("field", {"domain": domain})
                self.assertEqual(native.resolve_candidate_query(
                    parent, occurrence, "target_id", {}, Mock(), [],
                ), expected)
        parent.read.assert_called_once_with(["company_id"])

    def test_virtual_draft_defaults_resolve_native_many2one_domains_without_saving(self):
        from odoo.addons.smart_core.core import native_relation_context as native

        fields = {
            "project_id": types.SimpleNamespace(type="many2one", comodel_name="x.project"),
            "company_id": types.SimpleNamespace(type="many2one", comodel_name="res.company"),
        }
        parent = MagicMock(_name="x.parent", _fields=fields)
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 7

        class DraftRecord:
            _fields = fields

            def __getitem__(self, name):
                if name == "company_id":
                    return types.SimpleNamespace(id=7)
                raise KeyError(name)

        parent.new.return_value = DraftRecord()
        domain = (
            "(company_id and ['|', ('company_id', '=', False), "
            "('company_id', 'in', [company_id])] or [('company_id', '=', False)])"
        )
        status = native.candidate_dependency_status(parent, 0, "project_id", "{}", domain)
        self.assertEqual(status, ("independent", {"draft_defaults": {"company_id": 7}}))
        policy = {}
        native.declare_parent_dependency(policy, "candidate_query", *status)
        self.assertEqual(policy["relationDraftPolicy"]["candidate_query"], {
            "parent_field_authority": "draft_record_defaults",
            "accepts_draft_values": False,
            "dependency_status": "independent",
            "dependency_required_code": native.RELATION_DRAFT_CONTEXT_REQUIRED,
            "draft_defaults": {"company_id": 7},
        })
        self.assertEqual(native.resolve_candidate_domain(parent, "project_id", domain), [
            "|", ["company_id", "=", False], ["company_id", "in", [7]],
        ])
        parent.check_field_access_rights.assert_called_with("read", ["company_id"])

    def test_virtual_draft_domain_remains_blocked_when_no_native_default_exists(self):
        from odoo.addons.smart_core.core import native_relation_context as native

        fields = {
            "project_id": types.SimpleNamespace(type="many2one", comodel_name="x.project"),
            "company_id": types.SimpleNamespace(type="many2one", comodel_name="res.company"),
        }
        parent = MagicMock(_name="x.parent", _fields=fields)
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 7

        class EmptyDraftRecord:
            _fields = fields

            def __getitem__(self, name):
                if name == "company_id":
                    return False
                raise KeyError(name)

        parent.new.return_value = EmptyDraftRecord()
        domain = "[('company_id', '=', company_id)]"
        self.assertEqual(
            native.candidate_dependency_status(parent, 0, "project_id", "{}", domain),
            ("requires_saved_parent", None),
        )
        with self.assertRaises(native.NativeRelationDraftContextRequired):
            native.resolve_candidate_domain(parent, "project_id", domain)

    def test_candidate_policy_handles_unconfigured_native_draft_without_weakening_requests(self):
        from odoo.exceptions import AccessError, UserError
        from odoo.addons.smart_core.core import native_relation_context as native

        fields = {
            "journal_id": types.SimpleNamespace(type="many2one", comodel_name="account.journal"),
            "company_id": types.SimpleNamespace(type="many2one", comodel_name="res.company"),
        }
        parent = MagicMock(_name="account.move", _fields=fields)
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 7
        draft = MagicMock(_fields=fields)
        parent.new.return_value = draft
        domain = "[('company_id', 'in', [company_id])]"

        draft.__getitem__.side_effect = UserError("No journal could be found")
        self.assertEqual(
            native.candidate_dependency_status(parent, 0, "journal_id", "{}", domain),
            ("requires_saved_parent", None),
        )
        with self.assertRaisesRegex(UserError, "No journal could be found"):
            native.resolve_candidate_domain(parent, "journal_id", domain)

        draft.__getitem__.side_effect = AccessError("field access denied")
        self.assertEqual(
            native.candidate_dependency_status(parent, 0, "journal_id", "{}", domain),
            ("unresolved", None),
        )
        draft.__getitem__.side_effect = RuntimeError("unexpected compute failure")
        with self.assertRaisesRegex(RuntimeError, "unexpected compute failure"):
            native.candidate_dependency_status(parent, 0, "journal_id", "{}", domain)

    def test_read_rejects_invalid_ids(self):
        cases = [
            "bad",
            "[1, 'bad']",
            [1, "bad"],
            [0],
        ]
        for value in cases:
            with self.subTest(value=value):
                result = self.handler._op_read("x.model", {"ids": value}, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], 400)
                self.assertEqual(result["error"]["message"], "ids 无效")

    def _versioned_read_fixture(self):
        model = MagicMock(_auto=True, _log_access=True, _fields={"write_date": object()})
        model.with_context.return_value = model
        records = model.browse.return_value.exists.return_value
        records.env = model.env
        record = Mock(id=1)
        records.__iter__.side_effect = lambda: iter([record])
        handler = self.module.ApiDataHandler(env={"x.model": model})
        handler._ensure_records_in_record_scope = Mock(return_value=None)
        handler._apply_record_scope = Mock(return_value=([], {"project_id": 4}))
        model._fields["amount"] = object()
        model.check_field_access_rights.side_effect = lambda operation, fields: list(model._fields)
        handler._normalize_display_rows = Mock(side_effect=lambda model, rows: rows)
        return handler, records

    def test_versioned_read_returns_data_and_token_from_the_same_revision(self):
        handler, records = self._versioned_read_fixture()
        records.read.return_value = [{"id": 1, "amount": 100}]
        with patch.object(self.module, "read_row_version", return_value="row:old") as version:
            data, _ = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(data["records"], [{"id": 1, "amount": 100, self.module.TOKEN_FIELD: "row:old"}])
        self.assertEqual(version.call_count, 2)
        records.env.invalidate_all.assert_called_once_with()
        records.check_access_rule.assert_called_once_with("read")

    def test_versioned_read_discards_old_data_when_revision_changes_after_read(self):
        handler, records = self._versioned_read_fixture()
        amount = 100

        def read(_fields):
            nonlocal amount
            row = {"id": 1, "amount": amount}
            amount = 200  # A concurrent commit after the row values were read.
            return [row]

        records.read.side_effect = read
        with patch.object(self.module, "read_row_version", side_effect=lambda *_: f"row:{amount}"):
            data, _ = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(data["records"], [{"id": 1, "amount": 200, self.module.TOKEN_FIELD: "row:200"}])
        self.assertEqual(records.read.call_count, 2)
        self.assertEqual(handler._ensure_records_in_record_scope.call_count, 4)
        self.assertEqual(records.env.invalidate_all.call_count, 3)

    def test_versioned_read_returns_conflict_if_both_reads_change_revision(self):
        handler, records = self._versioned_read_fixture()
        records.read.side_effect = ([{"id": 1, "amount": 100}], [{"id": 1, "amount": 200}])
        with patch.object(self.module, "read_row_version", side_effect=["row:1", "row:2", "row:2", "row:3"]):
            result = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(result["error"]["code"], 409)
        self.assertEqual(result["error"]["reason_code"], "RECORD_VERSION_CONFLICT")
        self.assertNotIn("data", result)
        self.assertEqual(records.read.call_count, 2)

    def test_versioned_read_never_issues_token_on_native_denial(self):
        handler, records = self._versioned_read_fixture()
        records.check_access_rule.side_effect = self.module.AccessError("denied")
        with patch.object(self.module, "read_row_version") as version:
            result = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(result["error"]["code"], 403)
        self.assertNotIn("data", result)
        records.read.assert_not_called()
        version.assert_not_called()

    def test_versioned_read_rechecks_scope_inside_revision_window(self):
        handler, records = self._versioned_read_fixture()
        denied = handler._record_scope_denied("范围变化", {})
        handler._ensure_records_in_record_scope.side_effect = [None, denied]
        with patch.object(self.module, "read_row_version", return_value="row:new") as version:
            result = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(result, denied)
        records.read.assert_not_called()
        version.assert_called_once()

    def test_versioned_read_rechecks_scope_before_retry(self):
        handler, records = self._versioned_read_fixture()
        denied = handler._record_scope_denied("范围变化", {})
        handler._ensure_records_in_record_scope.side_effect = [None, None, denied]
        records.read.return_value = [{"id": 1, "amount": 100}]
        with patch.object(self.module, "read_row_version", side_effect=["row:old", "row:new"]) as version:
            result = handler._op_read("x.model", {"ids": [1], "fields": ["amount", self.module.TOKEN_FIELD]}, {}, False)

        self.assertEqual(result, denied)
        records.read.assert_called_once()
        self.assertEqual(version.call_count, 2)

    def test_write_rejects_invalid_ids(self):
        result = self.handler._op_write("x.model", {"ids": [1, "bad"], "vals": {"name": "A"}}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "ids 无效")

    def _collection_action_fixture(self):
        from odoo.addons.smart_core.utils.contract_governance_registry import (
            register_legacy_field_presentation,
            _LEGACY_FIELD_PRESENTATION_REGISTRY,
        )

        field = "is_favorite"
        model_name = "x.model"
        handler, records = self._versioned_read_fixture()
        model = handler.env[model_name]
        model._name = model_name
        model._fields[field] = object()
        model.fields_get.return_value = {field: {"type": "boolean", "readonly": False}}
        records.ids = [1]
        records.__len__.return_value = 1
        records.read.return_value = [{"id": 1, field: False}]
        handler._filter_readable_fields = Mock(return_value=["id", field])
        self.enterContext(patch.dict(_LEGACY_FIELD_PRESENTATION_REGISTRY))
        register_legacy_field_presentation(model_name, field, {
            "mutation": {
                "type": "field_toggle",
                "operation": "record_write",
                "field": field,
                "value_type": "boolean",
            },
        })
        return handler, model, records, field

    def test_collection_action_uses_declared_read_write_and_receipt(self):
        from odoo.addons.smart_core.core.collection_field_action import collection_field_actions

        handler, model, records, field = self._collection_action_fixture()
        [action] = collection_field_actions(handler.env, model._name, [field, "secret"]).values()
        binding = {action["action_param"]: field, "ids": [1]}
        version_field = action["version_policy"]["token_field"]
        context = {"current_project_id": 4}
        with patch.object(self.module, "read_row_version", return_value="row:old"):
            data, _ = handler._op_read(
                model._name, {**binding, "fields": action["read"]["fields"]}, context, False,
            )
        self.assertEqual(data["records"], [{"id": 1, field: False, version_field: "row:old"}])
        records.check_access_rule.assert_any_call("write")

        records.read.return_value = [{"id": 1, field: True}]
        params = {
            **binding, "vals": {field: True}, "if_match": data["records"][0][version_field],
            "return_fields": action["return_fields"],
        }
        with (
            patch.object(self.module, "read_row_version", side_effect=["row:old", "row:new"]) as revision,
            patch.object(self.module, "NativeOperationProxy") as proxy,
        ):
            receipt, meta = handler._op_write(model._name, params, context, False)
        self.assertEqual(receipt, {
            "ids": [1], "record": {"id": 1, field: True}, "record_status": "available",
            "record_version": "row:new", "field_results": [{"status": "available"}],
        })
        self.assertEqual(revision.call_args_list[0].kwargs, {"lock": True})
        self.assertEqual(meta["record_scope"]["project_id"], 4)
        proxy.return_value.write.assert_called_once_with(records, {field: True})
        with (
            patch.object(self.module, "read_row_version", return_value="row:new"),
            patch.object(self.module, "NativeOperationProxy") as proxy,
        ):
            self.assertEqual(handler._op_write(model._name, params, context, False)["error"]["code"], 409)
            proxy.return_value.write.assert_not_called()

    def test_collection_action_denies_unwritable_records_before_reading(self):
        handler, model, records, field = self._collection_action_fixture()
        records.check_access_rule.side_effect = [None, self.module.AccessError("denied")]
        with patch.object(self.module, "read_row_version", return_value="row:old"):
            result = handler._op_read(model._name, {
                "ids": [1], "field_action": field, "fields": ["id", field, self.module.TOKEN_FIELD],
            }, {}, False)
        self.assertEqual(result["error"]["code"], 403)
        records.read.assert_not_called()

    def test_collection_action_rejects_other_fields_and_non_boolean_values(self):
        handler, model, records, field = self._collection_action_fixture()
        params = {"ids": [1], "field_action": field, "if_match": "row:old", "return_fields": [field]}
        with patch.object(self.module, "NativeOperationProxy") as proxy:
            for vals in ({field: 1}, {field: False, "secret": "extra"}, {"secret": False}):
                with self.subTest(vals=vals):
                    self.assertEqual(handler._op_write(model._name, {**params, "vals": vals}, {}, False)["error"]["code"], 400)

            result = handler._op_write(model._name, {
                **params, "field_action": "secret", "vals": {"secret": False}, "return_fields": ["secret"],
            }, {}, False)
            self.assertEqual(result["error"]["code"], 403)
            proxy.return_value.write.assert_not_called()

    def test_versioned_write_returns_scoped_rows_and_new_version(self):
        model = MagicMock(_auto=True, _log_access=True, _fields={"write_date": object()})
        recs = model.browse.return_value.exists.return_value
        recs.ids = [1]
        recs.__len__.return_value = 1
        recs.read.return_value = [{"id": 1, "line_ids": [17, 23], "total": 12}]
        handler = self.module.ApiDataHandler(env={"x.model": model})
        model.with_context.return_value = model
        handler._check_mutation_policy = Mock(return_value=None)
        handler._ensure_records_in_record_scope = Mock(return_value=None)
        handler._apply_record_scope = Mock(return_value=([], {}))
        handler._prepare_write_vals = Mock(return_value={"name": "A"})
        handler._filter_readable_fields = Mock(return_value=["id", "line_ids", "total"])
        handler._normalize_display_rows = Mock(side_effect=lambda model, rows: rows)
        params = {
            "ids": [1], "vals": {"name": "A"}, "if_match": "row:x.model:1:10",
            "return_fields": ["line_ids", "total", "secret"],
        }
        invalid_requests = [
            {key: value for key, value in params.items() if key != "if_match"},
            {**params, "if_match": "2026-08-27 10:00:00"},
            {**params, "return_fields": []},
            {**params, "ids": [1, 2]},
        ]
        for invalid in invalid_requests:
            with self.subTest(invalid=invalid):
                result = handler._op_write("x.model", invalid, {}, False)
                self.assertEqual(result["error"]["code"], 400)

        recs.check_access_rule.reset_mock()
        with (
            patch.object(self.module, "read_row_version", side_effect=[
                "row:x.model:1:10", "row:x.model:1:11",
            ]) as versions,
            patch.object(self.module, "NativeOperationProxy") as proxy,
        ):
            data, _meta = handler._op_write("x.model", params, {}, False)
        self.assertEqual(data, {
            "ids": [1], "record_version": "row:x.model:1:11", "record_status": "available",
            "record": {"id": 1, "line_ids": [17, 23], "total": 12},
            "field_results": [
                {"status": "available"}, {"status": "available"},
                {"status": "omitted", "reason": "unavailable"},
            ],
        })
        self.assertEqual(handler._ensure_records_in_record_scope.call_count, 5)
        recs.read.assert_called_once_with(["id", "line_ids", "total"])
        recs.check_access_rule.assert_called_once_with("write")
        self.assertEqual(versions.call_args_list[0].kwargs, {"lock": True})
        proxy.return_value.write.assert_called_once_with(recs, {"name": "A"})

        for lock_result in [
            {"return_value": "row:x.model:1:11"},
            {"side_effect": type("ConcurrentWrite", (Exception,), {"pgcode": "40001"})()},
        ]:
            with (
                patch.object(self.module, "read_row_version", **lock_result),
                patch.object(self.module, "NativeOperationProxy") as proxy,
            ):
                result = handler._op_write("x.model", params, {}, False)
            self.assertEqual(result["error"]["code"], 409)
            proxy.return_value.write.assert_not_called()

    def test_row_version_binds_scope_and_uses_a_lock_for_comparison(self):
        record = Mock(_table="x_model", _name="x.model", id=1, _auto=True, _log_access=True, _inherits={}, _fields={"write_date": Mock()})
        record.env.uid = 2
        record.env.company.id = 3
        record.env.companies.ids = [3, 5]
        record.env.cr.fetchone.return_value = ("10", "2026-08-27 10:00:00")
        scope = {"company_id": 3, "project_id": 4, "operation_strategy": "general"}

        with patch("odoo.tools.SQL", create=True) as sql:
            baseline = self.module.read_row_version(record, scope)
            locked = self.module.read_row_version(record, scope, lock=True)
            self.assertIn("FOR UPDATE NOWAIT", sql.call_args.args[0])
            self.assertEqual(locked, baseline)
            self.assertNotEqual(self.module.read_row_version(record, {**scope, "project_id": 9}), baseline)
            record.env.uid = 8
            self.assertNotEqual(self.module.read_row_version(record, scope), baseline)
            record.env.uid = 2
            record.env.cr.fetchone.return_value = ("11", "2026-08-27 10:00:00")
            self.assertNotEqual(self.module.read_row_version(record, scope), baseline)

    def test_delegated_row_version_tracks_parent_changes_and_locks_both_rows(self):
        record = Mock(
            _table="x_user", _name="x.user", id=1,
            _auto=True, _log_access=True, _inherits={"x.contact": "contact_id"},
            _fields={"write_date": Mock(), "contact_id": Mock(store=True, type="many2one", comodel_name="x.contact")},
        )
        parent = Mock(
            _table="x_contact", _name="x.contact", id=7,
            _auto=True, _log_access=True, _inherits={}, _fields={"write_date": Mock()},
        )
        record.env = MagicMock(uid=2)
        record.env.company.id = 3
        record.env.companies.ids = [3]
        record.env.__getitem__.return_value = parent
        parent.browse.return_value = parent
        parent.env = record.env
        record.env.cr.fetchone.side_effect = [
            ("10", "2026-08-27 10:00:00", 7), ("20", "2026-08-27 10:00:00"),
            ("10", "2026-08-27 10:00:00", 7), ("21", "2026-08-27 10:00:00"),
        ]

        with patch("odoo.tools.SQL", create=True) as sql:
            before = self.module.read_row_version(record, {})
            after = self.module.read_row_version(record, {}, lock=True)
        self.assertNotEqual(before, after)
        record.env.__getitem__.assert_called_with("x.contact")
        self.assertEqual(sum(
            "FOR UPDATE NOWAIT" in call.args[0] for call in sql.call_args_list
        ), 2)

    def test_version_support_matches_the_complete_delegated_storage_plan(self):
        contact_link = Mock(store=True, type="many2one", comodel_name="x.contact")
        record = Mock(
            _name="x.user", _auto=True, _log_access=True, _inherits={"x.contact": "contact_id"},
            _fields={"write_date": Mock(), "contact_id": contact_link},
        )
        contact = Mock(_name="x.contact", _auto=True, _log_access=False, _inherits={}, _fields={})
        record.env = MagicMock()
        record.env.__getitem__.return_value = contact
        self.assertTrue(self.module.supports_record_version(record))
        for invalid_case in ("non_table_parent", "nonstored_link", "audit_field_missing", "cycle", "missing_model"):
            with self.subTest(invalid_case=invalid_case):
                contact._auto = invalid_case != "non_table_parent"
                contact_link.store = invalid_case != "nonstored_link"
                contact._log_access = invalid_case == "audit_field_missing"
                contact._inherits = {"x.user": "owner"} if invalid_case == "cycle" else {}
                contact._fields = {"owner": Mock(store=True, type="many2one", comodel_name="x.user")}
                contact.env = record.env
                record.env.__getitem__.side_effect = KeyError if invalid_case == "missing_model" else None
                self.assertFalse(self.module.supports_record_version(record))
                self.assertEqual(self.module.read_row_version(record, {}, lock=True), "")
                record.env.cr.execute.assert_not_called()

    def test_field_projection_reports_requested_positions_without_exposing_hidden_fields(self):
        handler = self.handler
        handler._ensure_records_in_record_scope = Mock(return_value=None)
        handler._normalize_display_rows = Mock(side_effect=lambda model, rows: rows)
        records = Mock(ids=[1])
        records._fields = {
            "name": Mock(groups=""),
            "missing": Mock(groups=""),
            "restricted": Mock(groups="test.secret_group"),
            "unrequested": Mock(groups=""),
        }
        records.env.user.has_group.return_value = False
        records.read.return_value = [{
            "id": 1, "name": False, "restricted": "private", "unrequested": "outside request",
        }]
        fields = ["restricted", "name", "unknown", "missing", "name"]
        self.assertEqual(handler._write_record_projection(records, fields, {}, {}), {
            "record_status": "available",
            "record": {"id": 1, "name": False},
            "field_results": [
                {"status": "omitted", "reason": "unavailable"},
                {"status": "available"},
                {"status": "omitted", "reason": "unavailable"},
                {"status": "omitted", "reason": "not_projected"},
                {"status": "available"},
            ],
        })
        records.read.assert_called_once_with(["id", "name", "missing"])
        handler._normalize_display_rows.assert_called_once_with(records, [{"id": 1, "name": False}])

    def test_field_projection_omits_metadata_when_native_read_cannot_return_requested_record(self):
        handler = self.handler
        handler._ensure_records_in_record_scope = Mock(return_value=None)
        handler._filter_readable_fields = Mock(return_value=["id", "name"])
        for rows in ([], [{"id": 2, "name": "outside scope"}]):
            with self.subTest(rows=rows):
                records = Mock(ids=[1])
                records.read.return_value = rows
                self.assertEqual(
                    handler._write_record_projection(records, ["name"], {}, {}),
                    {"record_status": "unavailable"},
                )
        records = Mock(ids=[1])
        records.read.side_effect = self.module.AccessError("denied")
        self.assertEqual(
            handler._write_record_projection(records, ["name"], {}, {}),
            {"record_status": "unavailable"},
        )

    def test_record_projection_never_reads_a_record_that_left_scope(self):
        handler = self.handler
        handler._ensure_records_in_record_scope = Mock(return_value={"ok": False})
        records = Mock(ids=[1])
        self.assertEqual(
            handler._write_record_projection(records, ["name"], {}, {}),
            {"record_status": "unavailable"},
        )
        records.read.assert_not_called()

    def test_export_rejects_invalid_limit(self):
        result = self.handler._op_export_csv("x.model", {"limit": "bad"}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "limit 无效")

    def test_export_rejects_invalid_ids(self):
        result = self.handler._op_export_csv("x.model", {"ids": [1, "bad"]}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "ids 无效")

    def test_list_rejects_invalid_domain_raw(self):
        result = self.handler._op_list("x.model", {"domain_raw": "bad expression"}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "domain_raw 无效")

    def test_list_composes_raw_filter_domains_with_native_and(self):
        model = MagicMock()
        model._name = "x.model"
        model._fields = {"id": types.SimpleNamespace(type="integer", groups="", store=True)}
        model.with_context.return_value = model
        model.search.return_value.read.return_value = [{"id": 1}]
        self.handler.env = {"x.model": model}

        structured = [("id", ">", 0)]
        route = [("user_id", "=", 15)]
        preset = ["|", ("state", "=", "active"), ("state", "=", "pending")]
        saved = [("role_id", "in", [7, 8])]
        combined = ["&", "&", "&", *structured, *route, *preset, *saved]
        and_domains = Mock(return_value=combined)
        self.handler._safe_eval_with_runtime = Mock(side_effect=[route, preset, saved])
        with patch.object(sys.modules["odoo.osv.expression"], "AND", and_domains):
            result = self.handler._op_list("x.model", {
                "fields": ["id"],
                "domain": structured,
                "domain_raw": "[('user_id', '=', 15)]",
                "filter_domain_raw": [
                    "['|', ('state', '=', 'active'), ('state', '=', 'pending')]",
                    "[]",
                    "[('role_id', 'in', active_ids)]",
                ],
            }, {}, False)
        self.assertIsInstance(result, tuple)
        and_domains.assert_called_once_with([structured, route, preset, [], saved])
        self.assertEqual(model.search.call_args.args[0], combined)
        self.assertTrue(result[1]["domain_raw_applied"])

    def test_list_binds_native_filter_input_before_intersecting_domains(self):
        model = MagicMock()
        model._name = "x.model"
        model._fields = {"id": types.SimpleNamespace(type="integer", groups="", store=True)}
        model.with_context.return_value = model
        model.search.return_value.read.return_value = [{"id": 1}]
        self.handler.env = {"x.model": model}
        fixed_domain = [("type", "=", "pay")]
        expression = "[('name', 'ilike', self)]"
        value = "Q'4"
        bound_domain = [("name", "ilike", value)]

        reference = {"action_id": 12, "view_id": 8, "field": "name", "occurrence_key": "name@/search[1]/field[1]", "value": value}
        self.handler._resolve_native_field_filter = Mock(return_value=(expression, repr(fixed_domain)))
        self.handler._safe_eval_with_runtime = Mock(side_effect=[bound_domain, fixed_domain])
        combined = ["&", "&", *fixed_domain, *fixed_domain, *bound_domain]
        with patch.object(sys.modules["odoo.osv.expression"], "AND", return_value=combined) as and_domains:
            result = self.handler._op_list("x.model", {
                "fields": ["id"],
                "domain": fixed_domain,
                "filter_domain_raw": [reference],
            }, {}, False)
        self.assertIsInstance(result, tuple)
        self.handler._resolve_native_field_filter.assert_called_once_with("x.model", reference)
        self.assertEqual(self.handler._safe_eval_with_runtime.call_args_list[0].kwargs, {"search_input": value})
        and_domains.assert_called_once_with([fixed_domain, fixed_domain, bound_domain])

    def test_list_never_evaluates_filter_expression_from_request_or_unavailable_identity(self):
        reference = {"action_id": 12, "view_id": 8, "field": "name", "occurrence_key": "name@/search[1]/field[1]", "value": "Q"}
        self.handler._resolve_native_field_filter = Mock(side_effect=ValueError("search view changed"))
        self.handler._safe_eval_with_runtime = Mock()
        for layer, code in ((reference, 422), ({**reference, "expression": "[]"}, 400)):
            result = self.handler._op_list("x.model", {"filter_domain_raw": [layer]}, {}, False)
            self.assertEqual(result["error"]["code"], code)
        self.handler._resolve_native_field_filter.assert_called_once_with("x.model", reference)
        self.handler._safe_eval_with_runtime.assert_not_called()

    def test_list_rejects_invalid_filter_domain_expressions(self):
        for value in ("[]", [False], ["{'not': 'a domain'}"], [{"expression": "[]"}],
                      [{"expression": "[]", "value": {"self": 1}}]):
            with self.subTest(value=value):
                result = self.handler._op_list("x.model", {"filter_domain_raw": value}, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["message"], "filter_domain_raw 无效")

    def test_list_rejects_invalid_context_raw(self):
        result = self.handler._op_list("x.model", {"context_raw": "bad expression"}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "context_raw 无效")

    def test_list_applies_context_layers_in_request_order(self):
        model = MagicMock()
        model._name = "x.model"
        model._fields = {"id": types.SimpleNamespace(type="integer", groups="", store=True)}
        model.with_context.return_value = model
        model.search.return_value.read.return_value = [{"id": 1}]
        model.read_group.return_value = []
        self.handler.env = {"x.model": model}
        self.handler._safe_eval_with_runtime = Mock(side_effect=[
            {"native": 11, "route": 15, "winner": "route"},
            {"active_test": False, "winner": "preserved until saved"},
            {"saved_uid": 11},
            {"winner": "group"},
        ])
        result = self.handler._op_list("x.model", {
            "fields": ["id"],
            "context_raw": "{**({'native': uid}), **({'route': 15, 'winner': 'route'})}",
            "filter_context": [
                {"preset_only": 7, "winner": "preset", "filter_priority": "preset"},
                "{'active_test': False, 'winner': 'preserved until saved'}",
                "{}",
                {"saved_only": 8, "winner": "saved", "filter_priority": "saved"},
                "{'saved_uid': uid}",
                '{"group_only": true, "winner": "structured group"}',
                "{'winner': 'group'}",
            ],
        }, {"menu_id": 6}, False)
        self.assertIsInstance(result, tuple)
        model.with_context.assert_called_once_with({
            "menu_id": 6, "native": 11, "route": 15, "active_test": False,
            "preset_only": 7, "saved_only": 8, "saved_uid": 11, "group_only": True, "winner": "group",
            "filter_priority": "saved",
        })
        self.assertTrue(result[1]["context_raw_applied"])

    def test_list_rejects_non_dictionary_context_layers(self):
        for value in ({"winner": "object without layer list"}, [123], ["[]"]):
            with self.subTest(value=value):
                result = self.handler._op_list("x.model", {"filter_context": value}, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["message"], "filter_context 无效")

    def test_search_term_param_accepts_legacy_aliases(self):
        self.assertEqual(self.handler._read_search_term_param({"searchTerm": " 绵阳 "}), "绵阳")
        self.assertEqual(self.handler._read_search_term_param({"search": " 项目 "}), "项目")
        self.assertEqual(self.handler._read_search_term_param({"keyword": " 保证金 "}), "保证金")
        self.assertEqual(self.handler._read_search_term_param({"q": " 收款 "}), "收款")
        self.assertEqual(
            self.handler._read_search_term_param({"search_term": "正式", "search": "通用参数", "searchTerm": "旧参数"}),
            "正式",
        )

    def test_existing_relation_queries_native_names_in_authorized_order(self):
        from xml.etree import ElementTree
        from odoo.addons.smart_core.core import native_relation_context as native
        model = MagicMock(_name="x.target", _fields={
            "id": types.SimpleNamespace(type="integer"), "display_name": types.SimpleNamespace(type="char"),
        })
        model.with_context.return_value = model
        model.name_search.return_value = [(2, "甲"), (7, "乙")]
        self.handler.env = type("Env", (dict,), {"context": {}, "lang": "zh_CN"})({"x.target": model})
        parent = MagicMock(id=5, _fields={"target_ids": types.SimpleNamespace(type="many2many")})
        node = ElementTree.Element("field", {"widget": "many2many_checkboxes"})
        params = {"fields": ["id", "display_name"], "limit": 100, "order": "id desc",
                  "relation_context": {"field": "target_ids"}}
        domain = [("id", "!=", 5), ("company_id", "=", 1)]
        with patch.object(native, "candidate_source", return_value=(parent, node)), \
                patch.object(native, "record_context", return_value={"lang": "zh_CN"}), \
                patch.object(native, "resolve_candidate_query", return_value=domain), \
                patch.object(self.handler, "_apply_record_scope", side_effect=lambda m, d, p, c: (d, {})), \
                patch.object(self.handler, "_search_read_with_order", return_value=(
                    [{"id": 7, "display_name": "B"}, {"id": 2, "display_name": "A"}], None, False,
                )) as read:
            result = self.handler._op_list("x.target", params, {}, False)
            model.name_search.assert_called_once_with(name="", args=domain, operator="ilike", limit=100)
            self.assertIn(("id", "in", [2, 7]), read.call_args.args[1])
            self.assertEqual(result[0]["records"], [{"id": 2, "display_name": "甲"}, {"id": 7, "display_name": "乙"}])
            model.name_search.reset_mock()
            model.name_search.return_value = [(i, str(i)) for i in range(10, 110)]
            read.return_value = ([{"id": i} for i in range(109, 9, -1)], None, False)
            rows, _ = self.handler._op_list("x.target", {**params, "limit": 101}, {}, False)
            self.assertEqual([row["id"] for row in rows["records"]], list(range(10, 110)))
            model.name_search.assert_called_once_with(name="", args=domain, operator="ilike", limit=100)
            model.name_search.reset_mock()
            read.return_value = ([{"id": 12}], None, False)
            rows, _ = self.handler._op_list("x.target", {**params, "search_term": "1"}, {}, False)
            self.assertEqual(rows["records"], [{"id": 12}])
            model.name_search.assert_called_once_with(name="1", args=domain, operator="ilike", limit=100)
            node.set("widget", "many2many_tags")
            self.handler._op_list("x.target", params, {}, False)
            model.name_search.assert_called_once()

    def test_list_applies_search_term_alias_to_domain(self):
        field = lambda field_type, store=True, groups="", string="": types.SimpleNamespace(
            type=field_type,
            store=store,
            groups=groups,
            string=string,
        )

        class _Recordset:
            def read(self, fields):
                return [{"id": 1, "name": "绵阳项目"}]

        class _Model:
            _name = "x.model"
            _rec_name = "name"

            def __init__(self):
                self.env = None
                self._fields = {
                    "id": field("integer"),
                    "name": field("char"),
                }
                self.search_domains = []

            def with_context(self, ctx):
                self.context = ctx
                return self

            def check_field_access_rights(self, operation, fields):
                return list(self._fields)

            def search(self, domain, order=None, limit=None, offset=0):
                self.search_domains.append(list(domain or []))
                return _Recordset()

            def search_count(self, domain):
                return 1

            def read_group(self, domain, fields, groupby, **kwargs):
                return []

        class _Env(dict):
            pass

        user = types.SimpleNamespace(has_group=lambda group: True)
        env = _Env()
        env.user = user
        env.context = {}
        env.lang = "zh_CN"
        model = _Model()
        model.env = env
        env["x.model"] = model
        handler = _load_handler().ApiDataHandler(env=env)

        result = handler._op_list("x.model", {"searchTerm": "绵阳", "need_total": True}, {}, False)

        self.assertIsInstance(result, tuple)
        self.assertIn(("name", "ilike", "绵阳"), model.search_domains[0])

    def test_count_applies_search_term_alias_to_domain(self):
        field = lambda field_type, store=True, groups="": types.SimpleNamespace(
            type=field_type,
            store=store,
            groups=groups,
        )

        class _Model:
            _name = "x.model"
            _rec_name = "name"

            def __init__(self):
                self.env = None
                self._fields = {"id": field("integer"), "name": field("char")}
                self.count_domains = []

            def with_context(self, ctx):
                self.context = ctx
                return self

            def search_count(self, domain):
                self.count_domains.append(list(domain or []))
                return 7

        class _Env(dict):
            pass

        user = types.SimpleNamespace(has_group=lambda group: True)
        env = _Env()
        env.user = user
        env.context = {}
        model = _Model()
        model.env = env
        env["x.model"] = model
        handler = _load_handler().ApiDataHandler(env=env)

        data, meta = handler._op_count("x.model", {"keyword": "绵阳"}, {}, False)

        self.assertEqual(data["total"], 7)
        self.assertTrue(meta["search_term_applied"])
        self.assertIn(("name", "ilike", "绵阳"), model.count_domains[0])

    def test_export_csv_applies_search_term_alias_to_domain(self):
        field = lambda field_type, store=True, groups="", string="": types.SimpleNamespace(
            type=field_type,
            store=store,
            groups=groups,
            string=string,
        )

        class _Recordset:
            def read(self, fields):
                return [{"id": 1, "name": "绵阳项目"}]

        class _Model:
            _name = "x.model"
            _rec_name = "name"

            def __init__(self):
                self.env = None
                self._fields = {"id": field("integer", string="ID"), "name": field("char", string="Name")}
                self.search_domains = []
                self.metadata_calls = []

            def with_context(self, ctx):
                self.context = ctx
                return self

            def fields_get(self, fields, attributes):
                self.metadata_calls.append((fields, attributes, self.context["lang"]))
                labels = {"id": "标识", "name": "名称"}
                return {name: {"string": labels[name]} for name in fields}

            def search(self, domain, order=None, limit=None):
                self.search_domains.append(list(domain or []))
                return _Recordset()

        class _Env(dict):
            pass

        user = types.SimpleNamespace(has_group=lambda group: True)
        env = _Env()
        env.user = user
        env.context = {}
        env.lang = "zh_CN"
        model = _Model()
        model.env = env
        env["x.model"] = model
        handler = _load_handler().ApiDataHandler(env=env)

        import base64
        import csv
        import io

        cases = (
            ({}, ["标识", "名称"], ["id", "name"]),
            ({"column_labels": {}}, ["标识", "名称"], ["id", "name"]),
            ({"column_labels": {"name": "项目名称"}}, ["标识", "项目名称"], ["id"]),
            ({"column_labels": {"id": "记录ID", "name": "项目名称"}}, ["记录ID", "项目名称"], []),
        )
        for options, expected, missing in cases:
            with self.subTest(options=options):
                model.metadata_calls.clear()
                data, meta = handler._op_export_csv(
                    "x.model", {"q": "绵阳", "fields": ["id", "name"], **options},
                    {"lang": "zh_CN"}, False,
                )
                self.assertEqual(data["count"], 1)
                self.assertEqual(meta["count"], 1)
                self.assertEqual(data["column_labels"], dict(zip(["id", "name"], expected)))
                csv_text = base64.b64decode(data["content_b64"]).decode("utf-8-sig")
                self.assertEqual(list(csv.reader(io.StringIO(csv_text))), [expected, ["1", "绵阳项目"]])
                expected_calls = [(missing, ["string"], "zh_CN")] if missing else []
                self.assertEqual(model.metadata_calls, expected_calls)
                self.assertIn(("name", "ilike", "绵阳"), model.search_domains[-1])

    def test_import_compatible_export_uses_native_ids_and_scoped_records(self):
        self_test = self
        field = lambda field_type, store=True, groups="", string="": types.SimpleNamespace(
            type=field_type,
            store=store,
            groups=groups,
            string=string,
        )

        class _Recordset:
            def read(self, fields):
                raise AssertionError("import-compatible export must use the native exporter")

            def export_data(self, fields):
                self_test.assertEqual(fields, ["id", "name"])
                return {"datas": [["__export__.x_model_1", "绵阳项目"]]}

        class _Model:
            _name = "x.model"
            _rec_name = "name"

            def __init__(self):
                self.env = None
                self._fields = {"id": field("integer", string="标识"), "name": field("char", string="名称")}
                self.search_domains = []

            def with_context(self, ctx):
                self.context = ctx
                return self

            def search(self, domain, order=None, limit=None):
                self.search_domains.append(list(domain or []))
                return _Recordset()

        class _Env(dict):
            pass

        user = types.SimpleNamespace(has_group=lambda group: True)
        env = _Env()
        env.user = user
        env.context = {}
        env.lang = "zh_CN"
        model = _Model()
        model.env = env
        env["x.model"] = model
        handler = _load_handler().ApiDataHandler(env=env)

        data, meta = handler._op_export_csv(
            "x.model",
            {"ids": [], "q": "绵阳", "fields": ["name"], "import_compatible": True, "column_labels": {"name": "项目名称"}},
            {},
            False,
        )

        self.assertEqual(data["count"], 1)
        self.assertEqual(meta["count"], 1)
        self.assertEqual(data["column_labels"], {"id": "id", "name": "name"})
        import base64
        self.assertTrue(base64.b64decode(data["content_b64"]).decode("utf-8-sig").startswith("id,name"))
        self.assertIn(("name", "ilike", "绵阳"), model.search_domains[0])

        self.assertIn("__export__.x_model_1", base64.b64decode(data["content_b64"]).decode("utf-8-sig"))
        denied = {"ok": False, "error": {"code": "DENIED_BY_RECORD_SCOPE"}}
        handler._ensure_records_in_record_scope = lambda *args: denied
        self.assertEqual(handler._op_export_csv("x.model", {"ids": [99], "fields": ["name"], "import_compatible": True}, {}, False), denied)

    def test_safe_eval_runtime_supports_allowed_company_ids(self):
        module = _load_handler()

        def fake_safe_eval(value, runtime_env):
            if value == "[('company_id', '=', allowed_company_ids[0])]":
                return [("company_id", "=", runtime_env["allowed_company_ids"][0])]
            if value == "{'default_company_id': allowed_company_ids[0]}":
                return {"default_company_id": runtime_env["allowed_company_ids"][0]}
            if value == "{'search_default_project_id': context.get('default_project_id')}":
                return {"search_default_project_id": runtime_env["context"].get("default_project_id")}
            return value

        module.safe_eval = fake_safe_eval
        env = types.SimpleNamespace(uid=7, context={"allowed_company_ids": [42, 43], "default_project_id": 99}, user=None)
        handler = module.ApiDataHandler(env=env)

        self.assertEqual(
            handler._safe_eval_with_runtime("[('company_id', '=', allowed_company_ids[0])]"),
            [("company_id", "=", 42)],
        )
        self.assertEqual(
            handler._safe_eval_with_runtime("{'default_company_id': allowed_company_ids[0]}"),
            {"default_company_id": 42},
        )
        self.assertEqual(
            handler._safe_eval_with_runtime("{'search_default_project_id': context.get('default_project_id')}"),
            {"search_default_project_id": 99},
        )

    def test_request_context_preserves_env_lang_when_client_context_is_sparse(self):
        module = _load_handler()
        env = types.SimpleNamespace(uid=7, context={"lang": "zh_CN", "tz": "Asia/Shanghai"}, user=None)
        handler = module.ApiDataHandler(env=env)

        context = handler._request_context({"context": {"active_test": True}})

        self.assertEqual(context["lang"], "zh_CN")
        self.assertEqual(context["tz"], "Asia/Shanghai")
        self.assertIs(context["active_test"], True)

    def test_request_context_allows_explicit_client_lang_override(self):
        module = _load_handler()
        env = types.SimpleNamespace(uid=7, context={"lang": "zh_CN", "tz": "Asia/Shanghai"}, user=None)
        handler = module.ApiDataHandler(env=env)

        context = handler._request_context({"context": {"lang": "en_US", "active_test": False}})

        self.assertEqual(context["lang"], "en_US")
        self.assertEqual(context["tz"], "Asia/Shanghai")
        self.assertIs(context["active_test"], False)

    def test_request_context_preserves_operation_defaults_over_envelope_context(self):
        module = _load_handler()
        env = types.SimpleNamespace(
            uid=7,
            context={"lang": "zh_CN", "allowed_company_ids": [8]},
            user=None,
        )
        handler = module.ApiDataHandler(
            env=env,
            params={
                "context": {
                    "default_settlement_id": 15,
                    "default_contract_id": 10,
                    "lang": "zh_CN",
                }
            },
            context={"company_id": 8, "lang": "en_US"},
        )

        context = handler._request_context(
            {
                "context": {"company_id": 8, "lang": "en_US"},
                "params": {
                    "context": {
                        "default_settlement_id": 15,
                        "default_contract_id": 10,
                        "lang": "zh_CN",
                    }
                },
            }
        )

        self.assertEqual(context["default_settlement_id"], 15)
        self.assertEqual(context["default_contract_id"], 10)
        self.assertEqual(context["lang"], "zh_CN")
        self.assertEqual(context["company_id"], 8)

    def test_request_context_matches_dispatcher_payload_shape(self):
        module = _load_handler()
        env = types.SimpleNamespace(context={"lang": "zh_CN"}, uid=7, user=None)
        operation_params = {
            "op": "default_get",
            "model": "res.partner",
            "fields": ["name"],
            "context": {"default_name": "operation value"},
        }
        payload = {
            "intent": "api.data",
            "params": operation_params,
            "context": {"default_name": "envelope value"},
        }
        handler = module.ApiDataHandler(
            env=env,
            params=operation_params,
            payload=payload,
            context=payload["context"],
        )

        collected = handler._collect_params(
            {
                "payload": payload,
                "params": operation_params,
                "ctx": payload["context"],
                "context": payload["context"],
                "env": env,
            }
        )

        self.assertEqual(handler._request_context(collected)["default_name"], "operation value")

    def test_default_get_receives_merged_operation_context(self):
        module = _load_handler()

        class _Model:
            _fields = {
                "settlement_id": object(),
                "settlement_period_start": object(),
            }

            def __init__(self):
                self.context = {}

            def with_context(self, context):
                self.context = dict(context)
                return self

            def default_get(self, names):
                self.requested = tuple(names)
                if self.context.get("default_settlement_id") == 15:
                    return {
                        "settlement_id": 15,
                        "settlement_period_start": "2026-07-01",
                    }
                return {}

        class _Env(dict):
            pass

        env = _Env()
        env.context = {"lang": "zh_CN"}
        env.uid = 7
        env.user = types.SimpleNamespace(has_group=lambda _group: True)
        model = _Model()
        env["x.payment"] = model
        handler = module.ApiDataHandler(
            env=env,
            params={"context": {"default_settlement_id": 15}},
            context={"company_id": 8},
        )
        handler._filter_readable_fields = lambda _model, names: list(names)
        handler._apply_record_scope = lambda _model, domain, params, context: (
            domain,
            {"applied": False},
        )
        params = {
            "context": {"company_id": 8},
            "params": {"context": {"default_settlement_id": 15}},
        }

        data, meta = handler._op_default_get(
            "x.payment",
            {"fields": ["settlement_id", "settlement_period_start"]},
            handler._request_context(params),
            False,
        )

        self.assertEqual(
            data["record"],
            {"settlement_id": 15, "settlement_period_start": "2026-07-01"},
        )
        self.assertEqual(meta["op"], "default_get")

    def test_list_rejects_invalid_fields_domain_and_group_by(self):
        cases = [
            ({"fields": 7}, "fields 无效"),
            ({"fields": "['name'"}, "fields 无效"),
            ({"domain": "bad"}, "domain 无效"),
            ({"domain": "{'bad': True}"}, "domain 无效"),
            ({"group_by": {"field": "state"}}, "group_by 无效"),
        ]
        for params, message in cases:
            with self.subTest(params=params):
                result = self.handler._op_list("x.model", params, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], 400)
                self.assertEqual(result["error"]["message"], message)

    def test_search_term_domain_skips_non_searchable_computed_fields(self):
        field = lambda field_type, store=True, search=None: types.SimpleNamespace(
            type=field_type,
            store=store,
            search=search,
        )
        env_model = types.SimpleNamespace(
            _rec_name="name",
            _fields={
                "name": field("char"),
                "computed_label": field("char", store=False),
                "computed_searchable": field("char", store=False, search=lambda *args: []),
                "partner_id": field("many2one"),
                "amount": field("float"),
            },
        )

        domain = self.handler._build_search_term_domain(
            env_model,
            "ABC",
            ["computed_label", "computed_searchable", "partner_id", "amount"],
        )

        self.assertIn(("name", "ilike", "ABC"), domain)
        self.assertIn(("computed_searchable", "ilike", "ABC"), domain)
        self.assertIn(("partner_id", "ilike", "ABC"), domain)
        self.assertNotIn(("computed_label", "ilike", "ABC"), domain)
        self.assertNotIn(("amount", "ilike", "ABC"), domain)

    def test_search_term_domain_includes_search_view_fields_for_projection_lists(self):
        field = lambda field_type, store=True, search=None, groups="": types.SimpleNamespace(
            type=field_type,
            store=store,
            search=search,
            groups=groups,
        )
        user = types.SimpleNamespace(has_group=lambda group: group == "allowed.group")
        env_model = types.SimpleNamespace(
            _name="x.receipt",
            _rec_name="name",
            env=types.SimpleNamespace(user=user),
            _fields={
                "name": field("char"),
                "p1_visible_project": field("char", store=False),
                "legacy_project_name": field("char"),
                "project_id": field("many2one"),
                "restricted_note": field("char", groups="blocked.group"),
            },
        )
        self.handler._search_view_field_names = lambda model: [
            "legacy_project_name",
            "project_id",
            "restricted_note",
        ]

        domain = self.handler._build_search_term_domain(
            env_model,
            "绵阳",
            ["p1_visible_project"],
        )

        self.assertIn(("legacy_project_name", "ilike", "绵阳"), domain)
        self.assertIn(("project_id", "ilike", "绵阳"), domain)
        self.assertNotIn(("p1_visible_project", "ilike", "绵阳"), domain)
        self.assertNotIn(("restricted_note", "ilike", "绵阳"), domain)

    def test_free_text_does_not_invoke_implicit_virtual_search_filters(self):
        def field(store=True, search=None):
            return types.SimpleNamespace(type="char", store=store, search=search)
        model = types.SimpleNamespace(_rec_name="name", env=types.SimpleNamespace(user=types.SimpleNamespace(has_group=lambda group: False)), _fields={
            "name": field(), "phone": field(),
            "virtual_phone_filter": field(False, lambda *args: []),
        })
        self.handler._search_view_field_names = lambda model: ["virtual_phone_filter", "phone"]
        self.handler._extension_search_field_names = lambda model: []
        domain = self.handler._build_search_term_domain(model, "AB", ["name"])
        self.assertIn(("name", "ilike", "AB"), domain)
        self.assertIn(("phone", "ilike", "AB"), domain)
        self.assertNotIn(("virtual_phone_filter", "ilike", "AB"), domain)
        self.handler._extension_search_field_names = lambda model: ["virtual_phone_filter"]
        explicit = self.handler._build_search_term_domain(model, "123", ["name"])
        self.assertIn(("virtual_phone_filter", "ilike", "123"), explicit)

    def test_search_term_domain_includes_extension_projection_source_fields(self):
        field = lambda field_type, store=True, search=None, groups="": types.SimpleNamespace(
            type=field_type,
            store=store,
            search=search,
            groups=groups,
        )
        user = types.SimpleNamespace(has_group=lambda group: True)
        env_model = types.SimpleNamespace(
            _name="x.guarantee",
            _rec_name="",
            env=types.SimpleNamespace(user=user),
            _fields={
                "p1_visible_remark": field("char", store=False),
                "remark": field("char"),
                "amount": field("monetary"),
            },
        )
        self.handler._extension_search_field_names = lambda model: ["remark", "amount"]

        domain = self.handler._build_search_term_domain(
            env_model,
            "保证金",
            ["p1_visible_remark"],
        )

        self.assertIn(("remark", "ilike", "保证金"), domain)
        self.assertNotIn(("p1_visible_remark", "ilike", "保证金"), domain)
        self.assertNotIn(("amount", "ilike", "保证金"), domain)

    def test_search_term_domain_falls_back_to_model_text_fields_when_projection_has_no_source(self):
        field = lambda field_type, store=True, search=None, groups="": types.SimpleNamespace(
            type=field_type,
            store=store,
            search=search,
            groups=groups,
        )
        user = types.SimpleNamespace(has_group=lambda group: group == "allowed.group")
        env_model = types.SimpleNamespace(
            _name="x.receipt",
            _rec_name="",
            env=types.SimpleNamespace(user=user),
            _fields={
                "id": field("integer"),
                "p1_visible_project": field("char", store=False),
                "project_name": field("char"),
                "remark": field("text"),
                "restricted_note": field("char", groups="blocked.group"),
                "amount": field("monetary"),
            },
        )
        self.handler._search_view_field_names = lambda model: []
        self.handler._extension_search_field_names = lambda model: []

        domain = self.handler._build_search_term_domain(
            env_model,
            "绵阳",
            ["p1_visible_project"],
        )

        self.assertIn(("project_name", "ilike", "绵阳"), domain)
        self.assertIn(("remark", "ilike", "绵阳"), domain)
        self.assertNotIn(("p1_visible_project", "ilike", "绵阳"), domain)
        self.assertNotIn(("restricted_note", "ilike", "绵阳"), domain)
        self.assertNotIn(("amount", "ilike", "绵阳"), domain)
        self.assertNotEqual(domain, [("id", "=", 0)])

    def test_search_term_domain_includes_many2one_display_source_fields(self):
        field = lambda field_type, store=True, search=None, groups="", comodel_name="": types.SimpleNamespace(
            type=field_type,
            store=store,
            search=search,
            groups=groups,
            comodel_name=comodel_name,
        )
        user = types.SimpleNamespace(has_group=lambda group: True)
        contract_model = types.SimpleNamespace(
            _rec_name="name",
            _fields={
                "name": field("char"),
                "legacy_visible_title": field("char"),
                "amount_total": field("float"),
            },
        )

        class Env(dict):
            pass

        env = Env({"construction.contract": contract_model})
        env.user = user
        env_model = types.SimpleNamespace(
            _name="payment.request",
            _rec_name="name",
            env=env,
            _fields={
                "name": field("char"),
                "contract_id": field("many2one", comodel_name="construction.contract"),
            },
        )

        domain = self.handler._build_search_term_domain(
            env_model,
            "场外墙",
            ["contract_id"],
        )

        self.assertIn(("contract_id", "ilike", "场外墙"), domain)
        self.assertIn(("contract_id.name", "ilike", "场外墙"), domain)
        self.assertIn(("contract_id.legacy_visible_title", "ilike", "场外墙"), domain)
        self.assertNotIn(("contract_id.amount_total", "ilike", "场外墙"), domain)

    def test_python_order_sorts_date_text_chronologically(self):
        rows = [
            {"apply_date": "2024-10-01"},
            {"apply_date": "2024-2-01"},
            {"apply_date": ""},
            {"apply_date": "2023年12月31日"},
        ]

        asc = self.handler._sort_rows_by_python_clause(rows, "apply_date", "asc")
        desc = self.handler._sort_rows_by_python_clause(rows, "apply_date", "desc")

        self.assertEqual([row["apply_date"] for row in asc], ["2023年12月31日", "2024-2-01", "2024-10-01", ""])
        self.assertEqual([row["apply_date"] for row in desc], ["2024-10-01", "2024-2-01", "2023年12月31日", ""])

    def test_read_rejects_invalid_fields(self):
        result = self.handler._op_read("x.model", {"ids": [1], "fields": 7}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "fields 无效")

    def test_count_rejects_invalid_domain(self):
        result = self.handler._op_count("x.model", {"domain": "bad"}, {}, False)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], 400)
        self.assertEqual(result["error"]["message"], "domain 无效")

    def test_export_rejects_invalid_fields_and_domain(self):
        cases = [
            ({"fields": 7}, "fields 无效"),
            ({"domain": "bad"}, "domain 无效"),
            ({"column_labels": []}, "column_labels 无效"),
        ]
        for params, message in cases:
            with self.subTest(params=params):
                result = self.handler._op_export_csv("x.model", params, {}, False)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], 400)
                self.assertEqual(result["error"]["message"], message)



class TestRelationQuickCreate(unittest.TestCase):
    def setUp(self):
        module = _load_handler()
        _install_module("odoo.osv")
        _install_module("odoo.osv.expression", AND=lambda domains: sum(domains, []))
        sys.modules["odoo.addons.smart_core.core.project_context"].record_in_business_scope = lambda *a: (True, {})
        self.quick = importlib.import_module("odoo.addons.smart_core.core.relation_quick_create")
        self.handler = module.ApiDataHandler(env=MagicMock())
        self.handler.env.__contains__.return_value = True
        self.target = self.handler.env["x.target"].with_context.return_value
        self.target._fields = {"name": types.SimpleNamespace(store=True)}
        self.handler._apply_record_scope = Mock(return_value=([("company_id", "=", 5)], {"company_id": 5}))
        self.target.env.companies.ids = [5]
        self.events = []

        @contextmanager
        def savepoint():
            self.events.append("begin")
            try:
                yield
            except Exception:
                self.events.append("rollback")
                raise
            self.events.append("commit")

        self.handler._mutation_savepoint = savepoint
        self.handler.env.cr.execute.side_effect = lambda *args: self.events.append("fence")
        self.source = {"model": "x.parent", "record_id": 7, "field": "target_id", "occurrence_key": "native/field",
                       "kind": "menu", "action_id": 3, "menu_id": 4}
        self.params = {"model": "x.target", "op": "relation_quick_create", "source": self.source, "keyword": " ABC "}
        self.parent = Mock()
        self.handler._op_create = Mock(return_value=({"id": 10}, {}))
        self.target.search.return_value.id = 10
        self.target.search.return_value.read.return_value = [{"display_name": "ABC"}]

    def execute(self):
        policy = {"match": self.quick.POLICY["match"], "match_field": "name"}
        with patch.object(self.quick, "_load_occurrence", return_value=(self.parent, {}, {}, policy)), \
             patch.object(self.quick, "_conditions", return_value=([], {"kind": "authorized"}, {})):
            return self.handler.handle(**self.params)

    def test_operation_is_write_on_readable_subject(self):
        self.assertEqual(self.handler.execution_policy_for(self.params), "read_subject_mutation")
        self.assertEqual(self.handler.machine_access_for(self.params), "write")

    def test_exact_match_reuses_candidate_without_creating(self):
        matches = MagicMock()
        matches.__len__.return_value = 1
        matches.id = 10
        self.target.sudo.return_value.search.return_value = matches
        result, _ = self.execute()
        self.assertEqual(result, {"id": 10, "label": "ABC", "outcome": "matched"})
        self.assertEqual(self.events, ["begin", "fence", "commit"])
        self.handler._op_create.assert_not_called()
        self.target.sudo.return_value.search.assert_called_once()
        self.assertIn(("name", "=ilike", "ABC"), self.target.sudo.return_value.search.call_args.args[0])

    def test_uses_literal_contains_and_creates_with_authorized_defaults(self):
        self.params.update(keyword=" a%_ ", vals={"kind": "forged"})
        self.target.sudo.return_value.search.return_value = []
        result, _ = self.execute()
        self.assertEqual(result["outcome"], "created")
        self.assertEqual(self.events, ["begin", "fence", "commit"])
        self.assertIn(("name", "ilike", r"a\%\_"), self.target.sudo.return_value.search.call_args.args[0])
        self.handler._op_create.assert_called_once_with(
            "x.target", {"vals": {"kind": "authorized", "name": "a%_"}, "op": "relation_quick_create"}, {}, False,
        )

    def test_canonical_value_match_uses_creation_company(self):
        policy = {"match": "exact_value", "match_field": "amount"}
        self.handler._apply_record_scope.return_value = ([], {})
        self.target._fields = {"amount": types.SimpleNamespace(store=True),
                               "company_id": types.SimpleNamespace(comodel_name="res.company")}
        self.target.env.companies.ids = [5, 6]
        self.target._sc_relation_quick_create_match.return_value = ([("amount", "=", 9)], {"name": "9%"})
        lookup = self.target.sudo.return_value.with_context.return_value.search
        lookup.return_value.__len__.return_value = 1
        lookup.return_value.id = 10
        with patch.object(self.quick, "_load_occurrence", return_value=(self.parent, {}, {}, policy)), \
             patch.object(self.quick, "_conditions", return_value=([], {"company_id": 5}, {})):
            result, _ = self.handler.handle(**self.params)
        self.assertEqual(result["outcome"], "matched")
        self.assertIn(("company_id", "=", 5), lookup.call_args.args[0])
        self.assertIn(("amount", "=", 9), lookup.call_args.args[0])
        self.assertIn(("company_id", "=", 5), self.target.search.call_args.args[0])
        self.handler._op_create.assert_not_called()

    def test_hidden_match_blocks_without_leaking_the_candidate(self):
        matches = MagicMock()
        matches.__len__.return_value = 1
        matches.id = 99
        self.target.sudo.return_value.search.return_value = matches
        self.target.search.return_value = []
        result = self.execute()
        self.assertEqual(result["error"]["reason_code"], "RELATION_QUICK_CREATE_CONFLICT")
        self.assertNotIn("data", result)
        self.handler._op_create.assert_not_called()
        self.assertEqual(self.events[-1], "rollback")

    def test_failed_projection_rolls_back_creation(self):
        self.target.sudo.return_value.search.return_value = []
        self.target.search.return_value = []
        self.assertEqual(self.execute()["error"]["code"], 409)
        self.handler._op_create.assert_called_once()
        self.assertEqual(self.events[-1], "rollback")

    def test_stale_snapshot_retries_before_matching_or_creating(self):
        self.handler.env.cr.execute.side_effect = type("SerializationFailure", (Exception,), {"pgcode": "40001"})()
        result = self.execute()
        self.assertEqual(result["error"]["reason_code"], "RELATION_QUICK_CREATE_RETRY")
        self.target.sudo.assert_not_called()
        self.handler._op_create.assert_not_called()
        self.assertEqual(self.events, ["begin", "rollback"])

    def test_unrecognized_occurrence_cannot_start_a_create(self):
        self.params["source"] = {**self.source, "occurrence_key": "unpublished"}
        parent = self.handler.env["x.parent"].with_context.return_value.browse.return_value.exists.return_value
        parent.id = 7
        _install_module(
            "odoo.addons.smart_core.handlers.ui_contract_v2_authority",
            native_relation_scene_key=lambda *args: "entry.test.menu",
        )
        self.handler.execute_intent = Mock(return_value={"ok": True, "data": {}})
        result = self.handler.handle(**self.params)
        self.assertEqual(result["error"]["reason_code"], "RELATION_QUICK_CREATE_DENIED")
        self.assertEqual(self.events, ["begin", "rollback"])
        self.target.sudo.assert_not_called()
        params = self.handler.execute_intent.call_args.kwargs["payload"]["params"]
        self.assertEqual(params["scene_key"], "entry.test.menu")

    def test_draft_dependent_default_is_explicitly_rejected(self):
        parent = MagicMock()
        parent.__bool__.return_value = False
        with self.assertRaises(self.quick.NativeRelationDraftContextRequired):
            self.quick._conditions(parent, {}, {"relation_entry": {"default_from_fields": {"company_id": "company_id"}}}, {})

    def test_only_editable_delivered_occurrence_can_publish(self):
        target = MagicMock()
        target._fields = {"name": types.SimpleNamespace(type="char", store=True)}
        target._sc_relation_quick_create_match = None
        parent = Mock(_name="x.parent", id=7, _fields={
            "target_id": types.SimpleNamespace(type="many2one", comodel_name="x.target"),
        }, env={"x.target": target})
        info = {"relation_entry": {"can_read": True, "can_create": True, "model": "x.target", "inline_create": {
            "enabled": True, "name_field": "name", "create_on_no_match": True,
        }}}
        node = {"type": "field", "name": "target_id", "widgetId": "field.target_id", "fieldInfo": info,
                "nativeIdentity": {"authoritative": True, "occurrenceKey": "native/field"}}
        widget = {"widgetId": "field.target_id", "visible": True, "auth": "read"}
        contract = {"pageInfo": {"model": "x.parent", "viewType": "form"},
                    "layoutContract": {"containerTree": [node]},
                    "statusContract": {"globalStatus": {"effectiveRecordCapabilities": {"write": True}},
                                       "widgetStatus": [widget]}}
        authority = [{"model": "x.parent", "action_id": 3, "menu_id": 4}]
        kwargs = {"parent": parent, "action_id": 3, "menu_id": 4, "published_entries": authority}
        self.quick.project_quick_create(contract, **kwargs)
        self.assertNotIn("relationQuickCreate", info)
        widget["auth"] = "edit"
        self.quick.project_quick_create(contract, **kwargs)
        self.assertEqual(info["relationQuickCreate"]["source"], self.source)

        self.assertEqual(info["relationDraftPolicy"]["quick_create"]["dependency_status"], "saved_parent")

        draft = MagicMock(_name="x.parent", _fields=parent._fields)
        draft.__bool__.return_value = False
        draft.env.context = {}
        draft.env.__getitem__.return_value = target
        draft.fields_get.return_value = {}
        global_state = contract["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]
        global_state["create"] = True
        self.quick.project_quick_create(contract, **{**kwargs, "parent": draft})
        self.assertEqual(info["relationDraftPolicy"]["quick_create"]["dependency_status"], "independent")
        info["relation_entry"]["default_from_fields"] = {"team": "team_id"}
        self.quick.project_quick_create(contract, **{**kwargs, "parent": draft})
        self.assertEqual(info["relationDraftPolicy"]["quick_create"], {
            "parent_field_authority": "saved_record", "accepts_draft_values": False,
            "dependency_status": "requires_saved_parent",
            "dependency_required_code": "RELATION_DRAFT_CONTEXT_REQUIRED",
        })
        self.params.update(source=info["relationQuickCreate"]["source"], vals={"team_id": 12})
        with patch.object(self.quick, "_load_occurrence", return_value=(draft, node, info, info["relationQuickCreate"])):
            result = self.handler.handle(**self.params)
        self.assertEqual(result["error"]["code"], 422)
        self.assertEqual(result["error"]["reason_code"], "RELATION_DRAFT_CONTEXT_REQUIRED")
        self.assertEqual(self.events, ["begin", "rollback"])
        self.handler._op_create.assert_not_called()


class TestNativeRelationSearch(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()
        _install_module("odoo.osv")
        _install_module("odoo.osv.expression", AND=lambda domains: ("and", domains), OR=lambda domains: ("or", domains))
        sys.modules["odoo"]._ = lambda label: label
        sys.modules["odoo"].fields = None
        sys.modules["odoo.tools.safe_eval"].safe_eval = lambda expression, scope: eval(expression, {}, scope)
        sys.modules.pop("odoo.addons.smart_core.core.native_relation_search", None)
        self.search = importlib.import_module("odoo.addons.smart_core.core.native_relation_search")
        scope = patch.object(self.search, "_search_scope", return_value={})
        scope.start()
        self.addCleanup(scope.stop)
        self.target = Mock(_name="x.target")
        self.target.env.context = {}
        self.target._fields = {name: Mock(store=True, type=kind) for name, kind in (
            ("kind", "selection"), ("company_id", "many2one"), ("opened", "date"),
        )}
        self.target.fields_get.return_value = {
            name: {"type": field.type, "string": name} for name, field in self.target._fields.items()
        }
        self.target.get_view.return_value = {"id": 8, "arch": """<search>
            <filter name="A" domain="[('kind', '=', 'a')]"/>
            <filter name="B" domain="[('kind', '=', 'b')]"/>
            <separator/>
            <filter name="Company" domain="[('company_id', '=', 7)]"/>
            <filter name="Date" date="opened" default_period="last_month,this_year"/>
            <group><filter name="Grouping" context="{'group_by': 'opened:month'}"/></group>
            <searchpanel>
                <field name="company_id" string="Company" enable_counters="1" limit="25" hierarchize="0"/>
                <field name="company_id" string="Hidden" invisible="1"/>
                <field name="kind" string="Kind" expand="1"/>
            </searchpanel>
        </search>"""}

    def test_filter_combination_and_declared_dimensions(self):
        view, token, filters, groups, facets = self.search.compile_relation_search(self.target)
        self.assertEqual(view, 8)
        self.assertEqual(len(token), 64)
        selected = [{"id": key} for key in ("/search/0", "/search/1", "/search/3")]
        self.assertEqual(self.search._select_filters(self.target, selected, filters), (
            "and", [("or", [[("kind", "=", "a")], [("kind", "=", "b")]]),
                    ("or", [[("company_id", "=", 7)]])],
        ))
        self.assertEqual(filters["/search/4"][0]["default_periods"], ["last_month", "this_year"])
        self.assertEqual(groups["/search/5/0/0"]["field"], "opened:month")
        self.assertTrue(facets["/search/6/0"]["count"])
        self.assertEqual(facets["/search/6/0"]["limit"], 25)
        self.assertNotIn("/search/6/1", facets)
        self.assertFalse(facets["/search/6/2"]["available"])

    def test_facet_values_and_counts_share_candidate_domain(self):
        _, _, _, _, facets = self.search.compile_relation_search(self.target)
        facet = facets["/search/6/0"]
        selected = {facet["id"]: [7]}
        scoped = [("company_id", "=", 7), ("id", "in", [12, 14])]
        self.target.search_panel_select_range.return_value = {
            "values": [{"id": 7, "display_name": "Company 7", "__count": 2}],
        }
        self.target._fields["company_id"].comodel_name = "res.company"
        related = Mock()
        related.search.return_value.ids = [7]
        self.target.env = MagicMock(__getitem__=Mock(return_value=related))
        result = self.search.select_facet_domain(self.target, facets, selected)
        self.assertEqual(result, [("company_id", "in", [7])])
        for denied_value in (True, 9):
            with self.assertRaisesRegex(self.search.RelationSearchError, "FACET_UNAVAILABLE"):
                related.search.return_value.ids = [] if denied_value == 9 else [7]
                self.search.select_facet_domain(self.target, facets, {facet["id"]: [denied_value]})
        related.search.return_value.ids = [7]
        self.target.search_panel_select_range.return_value["values"].append(
            {"id": 9, "display_name": "Unavailable company", "__count": 1}
        )
        actual, = self.search.facet_results(self.target, [facet], scoped)
        self.target.search_panel_select_range.assert_called_once_with(
            "company_id", search_domain=scoped, enable_counters=True, expand=False, hierarchize=False, limit=25,
        )
        self.assertEqual(actual, {"id": facet["id"], "status": "available", "values": [
            {"id": 7, "label": "Company 7", "count": 2},
        ]})

    def test_list_rejects_alternative_execution_inputs_and_unknown_presets(self):
        handler = self.module.ApiDataHandler()
        for conflict in (
            {"context_raw": "{}"}, {"filter_context": [{"active_test": False}]},
            {"relation_context": {}}, {"group_by": "kind"}, {"domain_raw": "[]"}, {"filter_domain_raw": ["[]"]},
        ):
            result = handler._op_list("x.target", {"relation_search": {}, **conflict}, {}, False)
            self.assertEqual(result["error"]["reason_code"], "RELATION_SEARCH_CONFLICT")
        with self.assertRaisesRegex(self.search.RelationSearchError, "FILTER_UNAVAILABLE"):
            self.search._select_filters(self.target, [{"id": "missing"}], {})

    def test_group_control_splits_adjacent_preset_groups(self):
        self.target.get_view.return_value = {"id": 8, "arch": """<search>
            <filter name="A" domain="[('kind', '=', 'a')]"/>
            <filter name="Grouping" context="{'group_by': 'opened'}"/>
            <filter name="B" domain="[('kind', '=', 'b')]"/>
        </search>"""}
        _, _, filters, groups, _ = self.search.compile_relation_search(self.target)
        result = self.search._select_filters(self.target, [{"id": "/search/0"}, {"id": "/search/2"}], filters)
        self.assertEqual(result, ("and", [
            ("or", [[("kind", "=", "a")]]), ("or", [[("kind", "=", "b")]]),
        ]))
        self.assertEqual(groups["/search/1/0"]["field"], "opened:month")

    def test_hierarchical_category_reports_unsupported(self):
        category = Mock(_parent_name="parent_id", _fields={"parent_id": Mock()})
        self.target.env = MagicMock(__getitem__=Mock(return_value=category))
        self.target._fields["company_id"].comodel_name = "res.company"
        self.target.get_view.return_value = {"id": 8, "arch": """<search><searchpanel>
            <field name="company_id" string="Hierarchical category"/>
        </searchpanel></search>"""}
        _, _, _, _, facets = self.search.compile_relation_search(self.target)
        self.assertEqual(facets["/search/0/0"]["reason_code"], "RELATION_SEARCH_FACET_UNSUPPORTED")

    def test_occurrence_context_agrees_for_projection_and_execution(self):
        from xml.etree import ElementTree
        self.target.get_view.return_value = {"id": 8, "arch": """<search>
            <filter name="Customer" domain="[('kind', '=', 'a')]"
                    invisible="context.get('search_mode') != 'customer'"/>
        </search>"""}
        target = self.target
        parent = Mock(_name="x.parent", id=7, _fields={"target_id": Mock(comodel_name="x.target")})

        def apply_context(context):
            parent.env = MagicMock(context=context, uid=6, __getitem__=Mock(return_value=target))
            return parent

        parent.with_context.side_effect = apply_context
        apply_context({})
        target.with_context.side_effect = lambda context: setattr(target.env, "context", context) or target
        self.search._search_scope.side_effect = lambda current: {"context": current.env.context}
        source = {"model": "x.parent", "field": "target_id", "record_id": 7, "view_id": 4, "locator": "/form[1]/field[1]"}
        info = {"relationContext": source, "relation_entry": {"can_read": True, "model": "x.target", "search_dialog": {}}}
        raw = "{'search_mode': 'customer'}"
        node = {"type": "field", "fieldInfo": info, "attributes": {"context": raw}}
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [node]},
                    "statusContract": {"globalStatus": {"effectiveRecordCapabilities": {"read": True}}}}
        contract["dataContract"] = {
            "dataMeta": {"sourceContext": {"context": {"default_direction": "out"}}},
        }
        self.assertTrue(self.search.project_relation_search(contract, parent, action_id=0, menu_id=0, published_entries=[]))
        entry = info["relation_entry"]
        spec = entry["search_dialog"]["execution"]
        self.assertTrue(spec["filters"][0]["available"])
        native = ElementTree.Element("field", {
            "context": raw,
            "domain": "[('direction', '=', context.get('default_direction', 'unset'))]",
        })
        params = {"source": spec["source"], "view_token": spec["view_token"], "filters": [{"id": "/search/0"}]}
        handler = self.module.ApiDataHandler()
        from odoo.addons.smart_core.core import native_relation_context
        with patch.object(self.search, "_load_source", return_value=(contract, parent, native, entry, spec)), \
                patch.object(native_relation_context, "candidate_source") as reopen:
            for request_context in ({}, {"default_direction": "in"}, {"default_direction": "out"}):
                with self.subTest(request_context=request_context):
                    apply_context(request_context)
                    returned, domain, *_ = self.search.prepare_relation_search(
                        handler, "x.target", params, {}, request_context,
                    )
                    self.assertEqual(returned.env.context["search_mode"], "customer")
                    self.assertEqual(domain[1][0], [["direction", "=", "out"]])
                    self.assertEqual(
                        native_relation_context.resolve_candidate_query(
                            parent, native, "target_id", {}, Mock(), [],
                        ),
                        domain[1][0],
                    )
            reopen.assert_not_called()
            native.set("context", "{'search_mode': 'supplier'}")
            with self.assertRaisesRegex(self.search.RelationSearchError, "RELATION_SEARCH_CHANGED"):
                self.search.prepare_relation_search(handler, "x.target", params, {}, {})

    def test_search_declares_a_native_domain_that_needs_a_saved_parent(self):
        target = self.target
        parent = MagicMock(_name="x.parent", _fields={
            "target_id": Mock(comodel_name="x.target"),
            "company_id": Mock(type="many2one"),
        })
        parent.__bool__.return_value = False
        parent.env.context = {}
        parent.env.uid = 6
        parent.env.__getitem__.return_value = target
        parent.with_context.return_value = parent
        source = {"model": "x.parent", "field": "target_id", "record_id": 0, "view_id": 4, "locator": "/form[1]/field[1]"}
        info = {"relationContext": source, "relation_entry": {"can_read": True, "model": "x.target", "search_dialog": {}}}
        node = {"type": "field", "fieldInfo": info, "attributes": {"domain": "[('company_id', '=', company_id)]"}}
        contract = {"pageInfo": {"viewType": "form"}, "layoutContract": {"containerTree": [node]},
                    "statusContract": {"globalStatus": {"effectiveRecordCapabilities": {"create": True}}}}
        self.assertTrue(self.search.project_relation_search(contract, parent, action_id=0, menu_id=0, published_entries=[]))
        spec = info["relation_entry"]["search_dialog"]["execution"]
        self.assertFalse(spec["available"])
        self.assertEqual(spec["reason_code"], "RELATION_DRAFT_CONTEXT_REQUIRED")
        target.get_view.assert_not_called()

    def test_native_auxiliary_action_relation_search_replays_final_form_authority(self):
        from copy import deepcopy
        from xml.etree.ElementTree import Element
        from odoo.exceptions import AccessError
        from odoo.addons.smart_core.core import native_relation_context

        prefix = "odoo.addons.smart_core."
        action_id = 1002
        action_xmlid = "x.action_line_item"
        route = {"kind": "action", "action_id": action_id, "menu_id": 0}
        reference = {
            "model": "x.line", "record_id": 7, "view_id": 4,
            "field": "target_id", "locator": "/form[1]/field[1]",
        }
        scene = {"identity": {"sourceAuthority": "scene_shell_final_contract_projection"},
                 "context": {"companyId": 1},
                 "nativeTarget": {"actionId": action_id, "menuId": 0, "model": "x.line", "viewType": ""}}
        native = {"identity": {"actionId": action_id, "actionXmlId": action_xmlid,
                               "model": "x.line", "actionType": "ir.actions.act_window"},
                  "projectionAvailability": {"status": "available"},
                  "actionScope": {"sourceAuthority": {"kind": "ir.actions.act_window"},
                                  "domain": [["ready", "=", True]],
                                  "context": {"allowed_company_ids": [2]}}}
        contract = {
            "sceneEnvelope": scene, "nativeActionContract": native, "runtimeContract": {"actionTarget": "new"},
            "pageInfo": {"viewType": "form", "model": "x.line"},
            "statusContract": {"globalStatus": {"effectiveRecordCapabilities": {"read": True}}},
            "layoutContract": {"containerTree": [{"type": "field", "fieldInfo": {
                "relationContext": reference,
                "relation_entry": {"model": "x.target", "can_read": True, "search_dialog": {},
                                   "domain": [["eligible", "=", True]]},
            }}]},
        }
        action = Mock(id=action_id, target="new", res_model="x.line", context="{}", domain="[('ready', '=', True)]")
        action.views = [(4, "form")]
        env = MagicMock(context={"allowed_company_ids": [1]}, uid=9, company=Mock(id=1))
        env.__getitem__.side_effect = {
            "ir.actions.act_window": Mock(**{"sudo.return_value.browse.return_value.exists.return_value": action}),
            "x.target": self.target,
        }.__getitem__
        parent = Mock(_name="x.line", id=7, env=env, _fields={"target_id": Mock(comodel_name="x.target")})
        parent.with_context.return_value = parent
        parent.search_count.return_value = 1
        self.target.with_context.return_value = self.target
        authority = {"principal_scope": {"company_id": 1}, "denied_actions": []}
        runtime = types.SimpleNamespace(published_route_authority=Mock(return_value=authority))
        window = types.SimpleNamespace(
            scene_native_target_admitted=Mock(
                side_effect=lambda facts, company, menu, action: (
                    facts["principal_scope"]["company_id"] == company and (menu, action) == (0, action_id)
                ),
            ),
            native_relation_scene_key=Mock(return_value="entry.x.action_line_item"),
        )
        project = types.SimpleNamespace(
            apply_business_scope_domain=Mock(side_effect=lambda model, domain, params, context: (domain, {})),
            record_in_business_scope=Mock(return_value=(True, {})),
        )

        def issued(page=contract, entries=()):
            result = deepcopy(page)
            self.search.project_relation_search(result, parent, action_id=action_id, menu_id=0,
                                                published_entries=entries)
            return result

        def execution(result):
            return result["layoutContract"]["containerTree"][0]["fieldInfo"]["relation_entry"]["search_dialog"]["execution"]

        with patch.dict(sys.modules, {
            prefix + "delivery.runtime_route_authority": runtime,
            prefix + "handlers.ui_contract_v2_authority": window,
            prefix + "core.project_context": project,
        }):
            for uid in (2, 9):
                with self.subTest(active_actor=uid):
                    env.uid = uid
                    self.assertTrue(execution(issued())["available"])
                    self.assertEqual(execution(issued())["source"]["entry"], route)
            self.assertEqual(parent.search_count.call_args.args[0], (
                "and", [[["ready", "=", True]], [("id", "=", 7)]],
            ))
            project.apply_business_scope_domain.assert_called_with(
                parent, [["ready", "=", True]], {"company_id": 1}, {"allowed_company_ids": [1]},
            )
            env.__getitem__.assert_any_call("x.target")
            self.assertNotIn(("ir.actions.act_window",), [call.args for call in env.__getitem__.call_args_list])
            list_page = deepcopy(contract)
            list_page["pageInfo"]["viewType"] = "list"
            list_page["sceneEnvelope"]["nativeTarget"]["viewType"] = "form"
            list_field = issued(list_page)["layoutContract"]["containerTree"][0]["fieldInfo"]
            self.assertNotIn("execution", list_field["relation_entry"]["search_dialog"])
            denied = {"available": False, "reason_code": "RELATION_SEARCH_SOURCE_UNAVAILABLE"}
            env.uid = 17
            forbidden = deepcopy(contract)
            forbidden["nativeActionContract"]["projectionAvailability"] = {"status": "blocked"}
            self.assertEqual(execution(issued(forbidden)), denied)
            env.uid = 9
            parent.search_count.return_value = 0
            self.assertEqual(execution(issued()), denied)
            parent.search_count.return_value = 1
            window.scene_native_target_admitted.side_effect = Mock(return_value=False)
            self.assertEqual(execution(issued()), denied)
            window.scene_native_target_admitted.side_effect = (
                lambda facts, company, menu, action: facts["principal_scope"]["company_id"] == company
            )
            authority["denied_actions"] = [{"action_id": action_id, "menu_id": 0,
                                            "reason_code": "PRODUCT_ENTRY_NOT_RELEASED"}]
            self.assertEqual(execution(issued()), denied)
            authority["denied_actions"] = []
            row = {"action_id": action_id, "menu_id": 0, "model": "x.line", "allowed_operation": "read"}
            self.assertEqual(execution(issued(entries=[row, row])), denied)
            self.assertEqual(execution(issued(entries=[{**row, "context_requirements": {"record_model": "x.other"}}])),
                             denied)
            wrong_model = deepcopy(contract)
            wrong_model["nativeActionContract"]["identity"]["model"] = "x.other"
            self.assertEqual(execution(issued(wrong_model)), denied)
            env.company.id = 2
            self.assertEqual(execution(issued()), denied)
            env.company.id = 1

            spec = execution(issued())
            handler = Mock(env=env)
            handler.execute_intent.side_effect = lambda *_args, **_kwargs: {"ok": True, "data": issued()}
            node = Element("field", {"name": "target_id"})
            with patch.object(native_relation_context, "candidate_source", return_value=(parent, node)), \
                    patch.object(self.search, "resolve_candidate_query", return_value=[["company_id", "=", 1]]):
                _, domain, *_ = self.search.prepare_relation_search(
                    handler, "x.target", {"source": spec["source"], "view_token": spec["view_token"]}, {}, {},
                )
                replayed = handler.execute_intent.call_args.kwargs["payload"]["params"]
                self.assertEqual((replayed["action_id"], replayed["menu_id"], replayed["record_id"], replayed["view_id"]),
                                 (action_id, 0, reference["record_id"], reference["view_id"]))
                self.assertEqual(domain[1][:2], [[["company_id", "=", 1]], [["eligible", "=", True]]])
                for delta in ({"record_id": 8}, {"view_id": 5}, {"locator": "/form[1]/field[2]"},
                              {"field": "different_id"}, {"entry": {**route, "action_id": 999}},
                              {"entry": {**route, "context": {"company_id": 2}}}):
                    with self.subTest(delta=delta), self.assertRaisesRegex(AccessError, "RELATION_SEARCH_SOURCE_DENIED"):
                        self.search._load_source(handler, {**spec["source"], **delta}, "x.target", {}, {})
            with patch.object(native_relation_context, "candidate_source", return_value=(parent, node)):
                handler.execute_intent.return_value = {"ok": False}
                handler.execute_intent.side_effect = None
                with self.assertRaisesRegex(AccessError, "RELATION_SEARCH_SOURCE_DENIED"):
                    self.search._load_source(handler, spec["source"], "x.target", {}, {})
                handler.execute_intent.side_effect = lambda *_args, **_kwargs: {"ok": True, "data": issued()}
                env.company.id = 2
                with self.assertRaisesRegex(AccessError, "RELATION_SEARCH_SOURCE_DENIED"):
                    self.search._load_source(handler, spec["source"], "x.target", {}, {})

    def test_native_date_period_and_year_intersect(self):
        from datetime import date
        date_bounds = importlib.import_module("odoo.addons.smart_core.core.native_search_periods")._date_bounds
        self.assertEqual(list(date_bounds(date(2026, 1, 15), ("last_month",))), [
            (date(2025, 12, 1), date(2026, 1, 1)),
        ])
        self.assertEqual(list(date_bounds(date(2026, 1, 15), ("first_quarter", "last_year"))), [
            (date(2025, 1, 1), date(2025, 4, 1)),
        ])


    def test_native_datetime_period_uses_local_midnight_across_dst(self):
        from datetime import date
        date_domain = importlib.import_module("odoo.addons.smart_core.core.native_search_periods")._date_domain
        self.target._fields["opened"].type = "datetime"
        self.target.env.context["tz"] = "America/New_York"
        fake_fields = Mock()
        fake_fields.Datetime.to_string.side_effect = lambda value: value.isoformat(sep=" ")
        with patch.object(sys.modules["odoo"], "fields", fake_fields):
            self.assertEqual(date_domain(self.target, "opened", date(2026, 3, 1), date(2026, 4, 1)), [
                ("opened", ">=", "2026-03-01 05:00:00"),
                ("opened", "<", "2026-04-01 04:00:00"),
            ])


if __name__ == "__main__":
    unittest.main()
