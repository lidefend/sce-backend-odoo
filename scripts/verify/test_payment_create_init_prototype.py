from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.verify.payment_create_init_prototype import browser_json, compare_handlers, different_paths


class PaymentCreateInitializationPrototypeTests(unittest.TestCase):
    def test_strict_diffs_cover_warning_and_modifier_absence(self):
        self.assertEqual(
            different_paths(
                {"values": {"a": False, "b": None, "c": ""}, "warnings": ["old"]},
                {"values": {"a": 0, "b": False}, "warnings": ["new"]},
            ),
            [("values", "a"), ("values", "b"), ("values", "c"), ("warnings", 0)],
        )

    def test_line_command_order_and_shape_are_significant(self):
        self.assertEqual(different_paths({"lines": [[0, False], [1, 1]]},
                                         {"lines": [[1, 1], [0, False]]}),
                         [("lines", 0, 0), ("lines", 0, 1),
                          ("lines", 1, 0), ("lines", 1, 1)])
        self.assertEqual(different_paths({"lines": []}, {"lines": [[]]}), [("lines",)])

    def test_browser_number_serialization_keeps_wire_type_boundaries(self):
        candidate = browser_json({"items": (False, 0.0, None, "", 1.25)})
        self.assertEqual(different_paths({"items": [False, 0, None, "", 1.25]}, candidate), [])
        self.assertEqual(different_paths({"items": [0, False, None, "", 1.25]}, candidate),
                         [("items", 0), ("items", 1)])

    def test_record_or_missing_patch_is_rejected_before_execution(self):
        create = {"source_type": "scene_contract", "render_profile": "create",
                  "view_type": "form", "scene_key": "fixture"}
        draft = {"model": "payment.request", "include_v2_patch": True, "changed_fields": ["amount"]}
        for unsafe in ({"record_id": 9}, {"include_v2_patch": False}, {"changed_fields": []}):
            with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                compare_handlers(None, None, None, create, {**draft, **unsafe})


    def test_real_comparison_seam_reuses_only_one_bound_authority(self):
        class AccessError(Exception):
            pass

        exceptions = ModuleType("odoo.exceptions")
        exceptions.AccessError = AccessError
        scene = "fixture"
        original_context = {"allowed_company_ids": [1]}
        actor = SimpleNamespace(cr=object(), uid=7, su=False,
                                company=SimpleNamespace(id=1), companies=SimpleNamespace(ids=[1]))
        params = {"scene_key": scene, "view_id": 5, "action_id": 9, "menu_id": 11,
                  "context": original_context}
        form = {
            "pageInfo": {"viewType": "form", "model": "payment.request"},
            "sceneEnvelope": {"admission": {"mode": "scene"}, "identity": {"key": scene},
                              "nativeTarget": {"actionId": 9, "menuId": 11}},
            "dataContract": {"dataMeta": {"sourceContext": {"formViewId": 5}}},
        }

        class CreateRecord:
            _name = "payment.request"

            def __bool__(self):
                return False

        class ContractHandler:
            def __init__(self, env):
                self.env = env

            def handle(self, _payload):
                ui._authority.seal_runtime_contract(self, form, {"proof": "server"})
                return SimpleNamespace(ok=True, data=form)

            def project_onchange_authorization(self, request, record):
                self._onchange_authorization_request = (record, request["view_id"])
                self._capture_onchange_authorization(form, {"proof": "server"})
                return self._onchange_authorization_result

            def _capture_onchange_authorization(self, admitted, source):
                self._onchange_authorization_result = admitted, source, {"amount"}

        class Onchange:
            def __init__(self, env):
                self.env = env

            def handle(self, payload):
                request = {**params, "context": payload["params"].get("context", {})}
                try:
                    _, source, fields = ContractHandler(self.env).project_onchange_authorization(
                        request, CreateRecord())
                except AccessError:
                    return {"ok": False, "error": {"code": 403}}
                return {"ok": True, "data": {"applied_fields": sorted(fields), "fixture": source["proof"]}}

        ui = SimpleNamespace(UiContractV2Handler=ContractHandler,
                             _authority=SimpleNamespace(seal_runtime_contract=lambda *_: None))
        create = {"source_type": "scene_contract", "render_profile": "create",
                  "scene_key": scene}
        draft = {"model": "payment.request", "include_v2_patch": True,
                 "changed_fields": ["amount"], "view_id": 5, "context": original_context}
        with patch.dict("sys.modules", {"odoo.exceptions": exceptions}):
            result = compare_handlers(ui, Onchange, actor, create, draft)
        self.assertEqual(result, {"result": "PASS", "reference_contract_authorization_calls": 1,
                                  "reused_request_local_authorities": 1, "different_paths": [],
                                  "input_difference_paths": [], "default_difference_paths": [],
                                  "browser_output_difference_paths": [], "authority_difference_paths": []})

        form["sceneEnvelope"]["nativeTarget"]["menuId"] = 29
        with patch.dict("sys.modules", {"odoo.exceptions": exceptions}):
            rejected = compare_handlers(ui, Onchange, actor, create, draft)
        self.assertEqual(rejected["result"], "FAIL")
        self.assertEqual(rejected["reused_request_local_authorities"], 0)
