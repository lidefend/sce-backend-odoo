# -*- coding: utf-8 -*-

import json
from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.reason_codes import (
    REASON_IDEMPOTENCY_CONFLICT,
)
from odoo.addons.smart_core.handlers.api_data_batch import ApiDataBatchHandler, ApiDataBatchResultHandler
from odoo.addons.smart_core.utils.idempotency import (
    apply_replay_evidence,
    find_latest_audit_entry,
    has_latest_fingerprint_match,
    resolve_idempotency_decision,
)


@tagged("sc_smoke", "api_data_batch_backend")
class TestApiDataBatchContractBackend(TransactionCase):
    def _create_audit(self, *, event_code, model, idem_key, actor_uid, company_id):
        Audit = self.env.get("sc.audit.log")
        return Audit.sudo().create(
            {
                "event_code": event_code,
                "action": "test",
                "model": model,
                "res_id": 0,
                "actor_uid": int(actor_uid),
                "actor_login": "tester",
                "after_json": json.dumps(
                    {
                        "idempotency_key": idem_key,
                        "idempotency_fingerprint": "fp",
                        "result": {"ok": True},
                    },
                    ensure_ascii=True,
                ),
                "trace_id": "trace_test",
                "company_id": int(company_id) if company_id else False,
            }
        )

    def test_idempotency_fingerprint_normalizes_id_order(self):
        partners = self.env["res.partner"].create([{"name": "Batch A"}, {"name": "Batch B"}])
        handler = ApiDataBatchHandler(self.env, payload={})
        params = {
            "model": "res.partner", "action": "archive", "ids": partners.ids,
            "request_id": "req-batch-order",
        }
        first = handler.handle({"params": params})
        replay = handler.handle({"params": {**params, "ids": list(reversed(partners.ids))}})
        self.assertTrue(first.get("ok"), first)
        self.assertTrue(replay.get("ok"), replay)
        self.assertEqual(replay["data"]["batch_id"], first["data"]["batch_id"])
        self.assertTrue(replay["data"]["idempotent_replay"])

    def test_find_latest_audit_entry_extra_domain_applies(self):
        Audit = self.env.get("sc.audit.log")
        if Audit is None:
            self.skipTest("sc.audit.log not available")
        key = "req-audit-domain-1"
        self._create_audit(
            event_code="API_DATA_BATCH",
            model="res.partner",
            idem_key=key,
            actor_uid=self.env.user.id,
            company_id=self.env.user.company_id.id,
        )
        self._create_audit(
            event_code="API_DATA_BATCH",
            model="project.project",
            idem_key=key,
            actor_uid=self.env.user.id,
            company_id=self.env.user.company_id.id,
        )
        entry = find_latest_audit_entry(
            self.env,
            event_code="API_DATA_BATCH",
            idempotency_key=key,
            extra_domain=[("model", "=", "res.partner")],
        )
        self.assertTrue(bool(entry))
        payload = entry.get("payload") or {}
        self.assertEqual(str(payload.get("idempotency_key") or ""), key)

    def test_find_latest_audit_entry_enforces_actor_and_company(self):
        Audit = self.env.get("sc.audit.log")
        if Audit is None:
            self.skipTest("sc.audit.log not available")
        key = "req-audit-scope-1"
        other_user = self.env["res.users"].sudo().search([("id", "!=", self.env.user.id)], limit=1)
        other_company = self.env["res.company"].sudo().search([("id", "!=", self.env.user.company_id.id)], limit=1)
        if not other_user or not other_company:
            self.skipTest("requires another user and company")
        self._create_audit(
            event_code="API_DATA_BATCH",
            model="res.partner",
            idem_key=key,
            actor_uid=other_user.id,
            company_id=other_company.id,
        )
        entry = find_latest_audit_entry(
            self.env,
            event_code="API_DATA_BATCH",
            idempotency_key=key,
        )
        self.assertFalse(bool(entry))

    def test_has_latest_fingerprint_match_enforces_scope(self):
        Audit = self.env.get("sc.audit.log")
        if Audit is None:
            self.skipTest("sc.audit.log not available")
        key = "req-fingerprint-scope-1"
        other_user = self.env["res.users"].sudo().search([("id", "!=", self.env.user.id)], limit=1)
        other_company = self.env["res.company"].sudo().search([("id", "!=", self.env.user.company_id.id)], limit=1)
        if not other_user or not other_company:
            self.skipTest("requires another user and company")
        self._create_audit(
            event_code="API_DATA_BATCH",
            model="res.partner",
            idem_key=key,
            actor_uid=other_user.id,
            company_id=other_company.id,
        )
        self.assertFalse(
            has_latest_fingerprint_match(
                self.env,
                event_code="API_DATA_BATCH",
                idempotency_key=key,
                fingerprint="fp",
                extra_domain=[("model", "=", "res.partner")],
            )
        )

    def test_resolve_idempotency_decision_returns_stable_empty_shape(self):
        decision = resolve_idempotency_decision(
            self.env,
            event_code="API_DATA_BATCH",
            idempotency_key="",
            fingerprint="fp",
            window_seconds=30,
        )
        self.assertEqual(
            decision,
            {
                "conflict": False,
                "replay_entry": None,
                "replay_payload": None,
                "replay_window_expired": False,
            },
        )

    def test_apply_replay_evidence_shape_and_defaults(self):
        base = apply_replay_evidence({"x": 1}, enabled=False)
        self.assertEqual(base, {"x": 1})
        enabled = apply_replay_evidence({"x": 1}, enabled=True)
        self.assertEqual(enabled.get("replay_from_audit_id"), 0)
        self.assertEqual(enabled.get("replay_original_trace_id"), "")
        self.assertEqual(enabled.get("replay_age_ms"), 0)
        replay = apply_replay_evidence(
            {"x": 1},
            enabled=True,
            idempotent_replay=True,
            replay_entry={"audit_id": 9, "trace_id": "t1"},
        )
        self.assertEqual(replay.get("replay_from_audit_id"), 9)
        self.assertEqual(replay.get("replay_original_trace_id"), "t1")
        self.assertTrue(int(replay.get("replay_age_ms") or 0) >= 0)

    def _read_failures(self, batch_id):
        return ApiDataBatchResultHandler(self.env, payload={}).handle({"params": {
            "model": "res.partner", "batch_id": batch_id, "op": "read",
        }})

    def test_not_found_failure_has_structured_contract(self):
        result = ApiDataBatchHandler(self.env, payload={}).handle({"params": {
            "model": "res.partner", "ids": [999999999], "action": "archive",
            "request_id": "req-batch-001",
        }})
        self.assertTrue(result.get("ok"), result)
        data = result["data"]
        self.assertEqual(data["failed"], 1)
        self.assertNotIn("results", data)
        self.assertNotIn("failures", data)
        result = self._read_failures(data["batch_id"])
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result["data"]["failures"], [{
            "id": None, "reason_code": "BATCH_ROW_UNAVAILABLE", "retryable": False,
        }])
        self.assertIsNone(result["data"]["next_cursor"])

    def test_conflict_is_retryable_and_collected_for_retry(self):
        partner = self.env["res.partner"].create({"name": "Batch Conflict Contract"})
        result = ApiDataBatchHandler(self.env, payload={}).handle({"params": {
            "model": "res.partner", "ids": [partner.id], "action": "archive",
            "request_id": "req-batch-002",
            "if_match_map": {str(partner.id): "2000-01-01 00:00:00"},
        }})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result["data"]["failed"], 1)
        result = self._read_failures(result["data"]["batch_id"])
        self.assertTrue(result.get("ok"), result)
        [row] = result["data"]["failures"]
        self.assertEqual(row["id"], partner.id)
        self.assertEqual(row["reason_code"], "CONFLICT")
        self.assertTrue(row["retryable"])
        self.assertEqual(row["error_category"], "conflict")
        self.assertEqual(row["suggested_action"], "reload_then_retry")

    def test_expired_details_remain_replayable_but_cannot_be_queried(self):
        partner = self.env["res.partner"].create({"name": "Batch Retention"})
        handler = ApiDataBatchHandler(self.env, payload={})
        payload = {"params": {
            "model": "res.partner", "ids": [partner.id], "action": "archive",
            "request_id": "req-batch-retention",
        }}
        first = handler.handle(payload)
        self.assertTrue(first.get("ok"), first)
        batch_id = first["data"]["batch_id"]
        snapshot = self.env["sc.api.data.batch.result"].sudo().search([("batch_id", "=", batch_id)])
        snapshot.write({"expires_at": fields.Datetime.now() - timedelta(seconds=1)})
        self.assertEqual(self._read_failures(batch_id)["error"]["reason_code"], "BATCH_RESULT_UNAVAILABLE")
        second = handler.handle(payload)
        self.assertTrue(second.get("ok"), second)
        self.assertTrue(second["data"]["idempotent_replay"])
        self.assertEqual(second["data"]["batch_id"], batch_id)

    def test_idempotent_replay_includes_original_receipt_identity(self):
        partner = self.env["res.partner"].create({"name": "Batch Replay Evidence"})
        handler = ApiDataBatchHandler(self.env, payload={})
        payload = {"params": {
            "model": "res.partner", "ids": [partner.id], "action": "archive",
            "request_id": "req-batch-replay-evidence-1",
        }}
        first = handler.handle(payload)
        self.assertTrue(first.get("ok"), first)
        second = handler.handle(payload)
        self.assertTrue(second.get("ok"), second)
        self.assertEqual(second["data"], {**first["data"], "idempotent_replay": True})

    def test_idempotency_conflict_returns_409(self):
        handler = ApiDataBatchHandler(self.env, payload={})
        first = handler.handle(
            {
                "params": {
                    "model": "res.partner",
                    "ids": [999999991],
                    "action": "archive",
                    "request_id": "req-batch-idem-conflict-1",
                }
            }
        )
        self.assertTrue(first.get("ok"))
        conflict = handler.handle(
            {
                "params": {
                    "model": "res.partner",
                    "ids": [999999992],
                    "action": "archive",
                    "request_id": "req-batch-idem-conflict-1",
                }
            }
        )
        self.assertFalse(conflict.get("ok"))
        self.assertEqual(int(conflict.get("code") or 0), 409)
        err = conflict.get("error") or {}
        self.assertEqual(err.get("reason_code"), REASON_IDEMPOTENCY_CONFLICT)
        self.assertFalse(bool(err.get("retryable")))
        self.assertEqual(err.get("error_category"), "conflict")
        self.assertEqual(err.get("suggested_action"), "use_new_request_id")

    def test_failure_cursor_preserves_original_order(self):
        partners = self.env["res.partner"].create([{"name": "Failure A"}, {"name": "Failure B"}])
        result = ApiDataBatchHandler(self.env, payload={}).handle({"params": {
            "model": "res.partner", "ids": partners.ids, "action": "archive", "request_id": "req-batch-cursor",
            "if_match_map": {str(partner.id): "2000-01-01 00:00:00" for partner in partners},
        }})
        self.assertTrue(result.get("ok"), result)
        reader = ApiDataBatchResultHandler(self.env, payload={})
        params = {"model": "res.partner", "batch_id": result["data"]["batch_id"], "limit": 1}
        first = reader.handle({"params": params})
        self.assertTrue(first.get("ok"), first)
        self.assertEqual([row["id"] for row in first["data"]["failures"]], partners.ids[:1])
        second = reader.handle({"params": {**params, "cursor": first["data"]["next_cursor"]}})
        self.assertTrue(second.get("ok"), second)
        self.assertEqual([row["id"] for row in second["data"]["failures"]], partners.ids[1:])
        self.assertIsNone(second["data"]["next_cursor"])
