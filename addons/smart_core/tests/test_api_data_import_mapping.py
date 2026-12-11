"""Host regression for the native import preview adapter (no copied logic)."""
import ast
from pathlib import Path
import unittest
from typing import Any, List
from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace
import base64

SOURCE = Path(__file__).resolve().parents[1] / 'handlers/api_data_import.py'
module = ast.parse(SOURCE.read_text())
handler = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == 'ApiDataImportHandler')
method = next(node for node in handler.body if isinstance(node, ast.FunctionDef) and node.name == '_suggested_fields')
method.decorator_list = []
namespace = {'Any': Any, 'List': List}
exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(SOURCE), 'exec'), namespace)
suggest = namespace['_suggested_fields']


class NativeImportMappingTests(unittest.TestCase):
    def test_native_integer_column_positions(self):
        self.assertEqual(suggest(['id', 'name'], {0: ['id'], 1: ['name']}), ['id', 'name'])

    def test_json_positions_and_duplicate_headers(self):
        self.assertEqual(suggest(['Name', 'Name'], {'0': ['name'], '1': ['parent_id', 'name']}), ['name', 'parent_id/name'])

    def test_missing_matches_are_not_guessed_from_headers(self):
        self.assertEqual(suggest(['name', 'unknown'], {0: ['name']}), ['name', False])
        self.assertEqual(suggest(['name'], {'name': ['name']}), [False])
        self.assertEqual(suggest(['name'], False), [False])


class NativeImportPhaseTests(unittest.TestCase):
    def setUp(self):
        # Execute the real adapter with a fake ORM, parser and transaction boundary.
        tree = ast.parse(SOURCE.read_text())
        tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom)
                     or (node.level == 0 and node.module in {"typing", "pathlib", "uuid"})]
        protocol = SOURCE.parents[1] / "core" / "import_idempotency_protocol.py"
        namespace = {"__name__": "native_import_adapter_test"}
        exec(compile(protocol.read_text(), str(protocol), "exec"), namespace)
        request_params = SOURCE.parents[1] / "core" / "request_params.py"
        request_namespace = {"__name__": "native_import_request_params_test"}
        exec(compile(request_params.read_text(), str(request_params), "exec"), request_namespace)
        namespace.update({
            "BaseIntentHandler": object, "_": lambda text: text, "parse_bool": request_namespace["parse_bool"],
            "parse_positive_int": request_namespace["parse_positive_int"],
            "normalize_request_id": lambda value, prefix: value or prefix,
            "failure_meta_for_reason": lambda reason: {},
            "apply_idempotency_identity": lambda data, **kw: {**data, **kw},
            "build_idempotency_conflict_response": lambda **kw: {"ok": False, "code": 409,
                "error": {"reason_code": "IDEMPOTENCY_CONFLICT"}},
            "build_idempotency_in_flight_response": lambda **kw: {"ok": False, "code": 409,
                "error": {"reason_code": "IDEMPOTENCY_IN_FLIGHT"}},
        })
        for name in ["AccessError", "UserError", "ValidationError"]:
            namespace[name] = type(name, (Exception,), {})
        for name in ["REASON_MISSING_PARAMS", "REASON_NOT_FOUND", "REASON_PERMISSION_DENIED",
                     "REASON_SYSTEM_ERROR", "REASON_UNSUPPORTED_SOURCE", "REASON_BUSINESS_RULE_FAILED"]:
            namespace[name] = name
        self.calls = []
        self.durable = {}
        self.executions = []
        self.rolled_back = 0
        self.visible_ids = [1, 2]
        self.parser_result = {"ids": [1, 2]}
        self.preview = {"headers": ["id", "name"], "matches": {0: ["id"], 1: ["name"]},
                        "fields": [{"id": "name", "string": "名称", "type": "char"}],
                        "preview": [["external"], ["Example"]], "file_length": 3, "options": {}}

        @contextmanager
        def savepoint():
            before = deepcopy(self.durable)
            try:
                yield
            except Exception:
                self.durable = before
                self.rolled_back += 1
                raise

        def claim(env, *, company_id, idempotency_key, fingerprint, **kwargs):
            identity = (company_id, idempotency_key)
            self.calls.append(("claim", company_id, fingerprint))
            row = self.durable.get(identity)
            if row and row["fingerprint"] != fingerprint:
                return {"mode": "conflict"}
            if row:
                return {"mode": "replay", "replay_payload": row["receipt"]}
            self.durable[identity] = {"fingerprint": fingerprint}
            return {"mode": "claimed", "record_id": 7}

        def complete(env, *, company_id, idempotency_key, result, private_result, **kwargs):
            self.calls.append(("complete", private_result))
            self.durable[company_id, idempotency_key]["receipt"] = result
            return {"record_id": 7, "recorded": True}

        def selected(params, context):
            return {key: params.get(key) or (params.get("context") or {}).get(key) or context.get(key)
                    for key in ("company_id", "project_id", "operation_strategy")}

        namespace.update({
            "claim_write_idempotency": claim,
            "complete_write_idempotency": complete,
            "selected_business_scope_from_context": selected,
            "apply_business_scope_domain": lambda model, domain, params, context:
                (domain + ([("project_id", "=", context["current_project_id"])]
                           if "current_project_id" in context else []), {}),
        })
        exec(compile(tree, str(SOURCE), "exec"), namespace)
        self.boundary = namespace
        self.handler = namespace["ApiDataImportHandler"]()
        self.handler.params = {}
        self.handler.context = {}

        def execute(*args, **kwargs):
            self.executions.append((args, kwargs))
            return self.parser_result

        def parse_preview(options, count):
            self.parser_context = dict(self.model.env.context)
            return self.preview

        importer = SimpleNamespace(parse_preview=parse_preview, execute_import=execute)
        class Env(dict):
            is_admin = lambda self: False
            user = SimpleNamespace(has_group=lambda xmlid: xmlid == "base.group_allow_export")
            uid = 4
            context = {}
        env = Env({"base_import.import": SimpleNamespace(
            create=lambda values: importer, get_fields_tree=lambda model: self.preview["fields"],
        )})
        env.cr = SimpleNamespace(savepoint=savepoint)
        self.model = SimpleNamespace(
            _name="x.sample", _rec_name="name", _fields={"project_id": object(), "name": object()},
            check_access_rights=lambda operation, **kwargs: True,
            search=lambda domain: SimpleNamespace(ids=self.visible_ids),
        )

        def with_context(context=None, **kwargs):
            effective = {**(context if context is not None else self.model.env.context), **kwargs}
            scoped = Env(env)
            scoped.context = effective
            companies = effective.get("allowed_company_ids") or [2]
            scoped.company = SimpleNamespace(id=companies[0])
            scoped.companies = SimpleNamespace(ids=companies)
            self.model.env = scoped
            return self.model

        self.model.with_context = with_context
        env["x.sample"] = self.model
        with_context({})
        self.handler.env = env
        self.payload = {"params": {"model": "x.sample", "file_name": "sample.csv",
                                   "file": base64.b64encode(b"id,name\na,A\nb,B\n").decode(), "phase": "inspect"}}

    def test_describe_needs_no_file_and_does_not_execute_rows(self):
        result = self.handler.handle({'params': {'model': 'x.sample', 'phase': 'describe'}})
        self.assertTrue(result['ok'])
        self.assertEqual(result['data']['native_fields'], self.preview['fields'])
        self.assertTrue(result['data']['native_options']['has_headers'])
        self.assertIn('has_headers', [field['name'] for field in result['data']['option_fields']])
        self.assertEqual(self.executions, [])

    def test_update_export_requires_native_export_authority(self):
        describe = lambda: self.handler.handle({'params': {'model': 'x.sample', 'phase': 'describe'}})
        self.assertTrue(describe()['data']['update_export']['enabled'])
        self.handler.env.user = SimpleNamespace(has_group=lambda xmlid: False)
        self.assertFalse(describe()['data']['update_export']['enabled'])
        self.handler.env.is_admin = lambda: True
        self.assertTrue(describe()['data']['update_export']['enabled'])

    def test_describe_preserves_native_templates(self):
        templates = [{'label': 'Template', 'template': '/sample/static/template.xlsx'}]
        self.handler.env['x.sample'].get_import_templates = lambda: templates
        result = self.handler.handle({'params': {'model': 'x.sample', 'phase': 'describe'}})
        self.assertEqual(result['data']['native_templates'], templates)

    def test_no_header_file_has_mappable_columns_and_correct_count(self):
        self.preview.update(headers=False, matches=False, file_length=2)
        self.payload['params']['options'] = {'has_headers': False}
        result = self.handler.handle(self.payload)
        self.assertEqual(result['data']['headers'], ['列 1', '列 2'])
        self.assertEqual(result['data']['mapping'], [False, False])
        self.assertEqual(result['data']['file_length'], 2)

    def test_inspect_exposes_native_fields_without_executing_rows(self):
        result = self.handler.handle(self.payload)
        self.assertTrue(result['ok'])
        self.assertEqual(result['data']['mapping'], ['id', 'name'])
        self.assertEqual(result['data']['native_fields'], self.preview['fields'])
        self.assertEqual(result['data']['file_length'], 2)
        self.assertFalse(result['data']['valid'])
        self.assertEqual(self.executions, [])

    def test_execute_cannot_override_explicit_dry_run(self):
        self.payload['params'].update(phase='execute', dry_run=True)
        self.assertFalse(self.handler.handle(self.payload)['ok'])
        self.assertEqual(self.executions, [])

    def test_native_row_location_retains_file_header_offset(self):
        result = self.handler._kernel_result({'messages': [{'type': 'error', 'message': 'required',
            'rows': {'from': 1, 'to': 1}, 'field': 'name'}]}, row_offset=2)
        self.assertEqual(result['messages'][0]['row_label'], '第 3 行')
        self.assertEqual(result['messages'][0]['field'], 'name')
        self.assertEqual(result['messages'][0]['message'], 'required')

    def test_unmatched_columns_can_be_mapped_before_validation(self):
        self.preview['matches'] = False
        result = self.handler.handle(self.payload)
        self.assertTrue(result['ok'])
        self.assertEqual(result['data']['mapping'], [False, False])
        self.payload['params'].update(phase='validate', fields=['id', 'name'])
        result = self.handler.handle(self.payload)
        self.assertTrue(result['data']['valid'])
        self.assertEqual(len(self.executions), 1)
        self.assertTrue(self.executions[0][1]['dryrun'])


    def _execute(self, **overrides):
        params = {**self.payload["params"], "phase": "execute", "idempotency_key": "import:v2:one", **overrides}
        return self.handler.handle({"params": params})

    def test_identity_uses_resolved_mapping_and_effective_option_values(self):
        opts = {"separator": ";", "encoding": "utf8", "has_headers": "true"}
        first = self._execute(options=opts)
        replay = self._execute(options={"has_headers": True, "encoding": "UTF-8", "separator": ";"})
        self.assertTrue(first["data"]["valid"], first)
        self.assertTrue(replay["data"]["idempotent_replay"], replay)
        self.assertEqual(len(self.executions), 1)
        self.assertEqual(self.executions[0][0][2]["encoding"], "utf-8")
        self.assertEqual(self.executions[0][0][0], ["id", "name"])
        self.assertEqual([call[0] for call in self.calls], ["claim", "complete", "claim"])
        self.assertEqual(self.calls[1], ("complete", True))
        self.assertNotIn("preview", replay["data"])
        self.assertEqual(replay["data"]["ids"], [1, 2])

    def test_effective_parser_defaults_are_passed_to_execution(self):
        self.preview["options"] = {"separator": ";", "sheet": "Actual"}
        result = self._execute()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.executions[0][0][2]["separator"], ";")
        self.assertEqual(self.executions[0][0][2]["sheet"], "Actual")

    def test_same_key_conflicts_on_parser_mapping_or_project_changes(self):
        base = {"options": {"separator": ","}, "context": {"project_id": 12}}
        self.assertTrue(self._execute(**base)["ok"])
        for updates in (
            {"options": {"separator": ";"}},
            {"fields": [False, "name"]},
            {"columns": ["External ID", "Name"]},
            {"file": base64.b64encode(b"id,name\na,Different\n").decode()},
            {"file_type": "application/vnd.ms-excel"},
            {"context": {"project_id": 13}},
            {"context": {"project_id": 12, "default_name": "Changed default"}},
        ):
            with self.subTest(updates=updates):
                result = self._execute(**{**base, **updates})
                self.assertEqual(result["error"]["reason_code"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(len(self.executions), 1)
        self.assertEqual(self.parser_context["current_project_id"], 12)

    def test_effective_company_partitions_keys_and_drives_native_context(self):
        first = self._execute(context={"allowed_company_ids": [2]})
        second = self._execute(context={"allowed_company_ids": [8]})
        self.assertTrue(first["ok"] and second["ok"], (first, second))
        self.assertFalse(second["data"]["idempotent_replay"])
        self.assertEqual(self.parser_context["allowed_company_ids"], [8])
        self.assertEqual({call[1] for call in self.calls if call[0] == "claim"}, {2, 8})
        self.assertEqual(len(self.executions), 2)

    def test_replay_rechecks_record_read_access_and_preserves_committed_count(self):
        self.assertTrue(self._execute()["ok"])
        self.visible_ids = [2]
        replay = self._execute()
        self.assertEqual(replay["data"]["receipt_status"], "restricted")
        self.assertEqual(replay["data"]["ids"], [2])
        self.assertEqual(replay["data"]["imported_count"], 2)
        self.assertEqual(len(self.executions), 1)

    def test_validation_does_not_claim_and_execution_failure_releases_claim(self):
        validation = self.handler.handle({"params": {**self.payload["params"], "phase": "validate",
                                                       "idempotency_key": "import:v2:one"}})
        self.assertTrue(validation["data"]["valid"])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.rolled_back, 1)
        self.parser_result = {"ids": [1], "messages": [{"type": "error", "message": "invalid row"}]}
        failed = self._execute()
        self.assertFalse(failed["data"]["valid"])
        self.assertEqual(failed["data"]["ids"], [])
        self.assertEqual(self.durable, {})
        self.assertEqual(self.rolled_back, 2)
        self.parser_result = {"ids": [4]}
        self.assertTrue(self._execute()["data"]["valid"])
        self.assertEqual(len(self.durable), 1)

    def test_in_flight_and_legacy_keys_never_execute_native_writes(self):
        original = self.boundary["claim_write_idempotency"]
        self.boundary["claim_write_idempotency"] = lambda *a, **kw: {"mode": "in_flight"}
        try:
            self.assertEqual(self._execute()["error"]["reason_code"], "IDEMPOTENCY_IN_FLIGHT")
        finally:
            self.boundary["claim_write_idempotency"] = original
        for key in (None, "previous-import-key"):
            self.assertEqual(self._execute(idempotency_key=key)["code"], 400)
        self.assertEqual(self.executions, [])

    def test_unique_claim_collision_without_visible_winner_is_retryable(self):
        class UniqueClaimConflict(Exception):
            pgcode = "23505"
            diag = SimpleNamespace(constraint_name="sc_idempotency_record_key_unique")

        def collide(*args, **kwargs):
            raise UniqueClaimConflict()

        self.boundary["claim_write_idempotency"] = collide
        result = self._execute()
        self.assertEqual(result["error"]["reason_code"], "IDEMPOTENCY_IN_FLIGHT")
        self.assertEqual(self.executions, [])
        self.assertEqual(self.rolled_back, 1)

    def test_receipt_storage_failure_rolls_back_the_claim_and_business_result(self):
        original = self.boundary["complete_write_idempotency"]
        self.boundary["complete_write_idempotency"] = lambda *a, **kw: {"recorded": False}
        try:
            self.assertEqual(self._execute()["code"], 500)
            self.assertEqual(self.durable, {})
        finally:
            self.boundary["complete_write_idempotency"] = original
        self.assertTrue(self._execute()["ok"])


if __name__ == '__main__':
    unittest.main()
