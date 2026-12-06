"""V3 failure-closed contract tests; no production evidence is minted here."""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.ops import evidence_scope as scope


NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
LOG = b"Ran 2 tests\nOK\n"


def identity():
    return {"schema": scope.IDENTITY_SCHEMA, "check_id": "check.example",
            "base_sha": "a" * 40, "candidate_sha": "b" * 40, "tree_sha": "c" * 40,
            "stage": "local", "dependency_closure": "resolved",
            "assertions": ["behavior.positive", "behavior.negative"],
            "assertion_set_sha256": scope.identity_digest(["behavior.negative", "behavior.positive"]),
            "command": ["make", "verify.example"], "tool_versions": {"python": "3.12.1"},
            "inputs": {group: {group + "/input": {"sha256": "d" * 64, "executable": False}}
                       for group in scope.INPUT_GROUPS}, "not_applicable": {},
            "environment": {"runtime_sha256": "e" * 64, "configuration_sha256": "f" * 64,
                            "database": {"kind": "none", "reason": "offline unit check"}}}


def receipt(source=None):
    return {"schema": scope.EXECUTION_SCHEMA, "identity": source or identity(),
            "status": "passed", "execution_kind": "executed", "exit_code": 0, "test_count": 2,
            "executed_assertions": ["behavior.positive", "behavior.negative"],
            "log_sha256": hashlib.sha256(LOG).hexdigest(),
            "issued_at": NOW.isoformat(), "expires_at": (NOW + timedelta(hours=24)).isoformat()}


def encode(value):
    return json.dumps(value, sort_keys=True).encode()


def trusted_test_origin(original):
    """Fake external authority pins bytes before untrusted mutation in tests."""
    raw = encode(original)
    observation = {"authority": "test-fixture-origin",
                   "receipt_sha256": hashlib.sha256(raw).hexdigest(),
                   "log_sha256": hashlib.sha256(LOG).hexdigest(),
                   "identity_sha256": scope.identity_digest(original["identity"])}
    return lambda submitted, log: copy.deepcopy(observation)


class UnifiedIdentityTests(unittest.TestCase):
    def decide(self, current=None, previous=None, **kwargs):
        previous = receipt() if previous is None else previous
        return scope.decide_evidence(current or identity(), encode(previous), LOG,
                                     verify_origin=trusted_test_origin(previous), now=NOW, **kwargs)

    def test_unchanged_inputs_reuse_existing_scope_engine(self):
        with patch.object(scope, "plan_units", wraps=scope.plan_units) as engine:
            result = self.decide()
        self.assertEqual(result["decision"], "REUSE")
        engine.assert_called_once()
        self.assertFalse(result["test_pass_claim"])

    def test_missing_evidence_runs(self):
        self.assertEqual(scope.decide_evidence(identity(), None, None)["decision"], "RUN")

    def test_expiry_runs_without_refreshing_original_ttl(self):
        old = receipt()
        result = scope.decide_evidence(identity(), encode(old), LOG,
                                      verify_origin=trusted_test_origin(old), now=NOW + timedelta(days=1))
        self.assertEqual(result["decision"], "RUN")
        self.assertEqual(self.decide()["expires_at"], old["expires_at"])

    def test_each_source_input_group_invalidates(self):
        for group in scope.INPUT_GROUPS:
            with self.subTest(group=group):
                current = identity()
                current["inputs"][group][group + "/input"]["sha256"] = "0" * 64
                self.assertEqual(self.decide(current)["decision"], "RUN")

    def test_dependency_path_and_file_mode_invalidate(self):
        for change in ("path", "mode"):
            with self.subTest(change=change):
                current = identity()
                entry = current["inputs"]["dependencies"]
                if change == "path":
                    entry["new/path"] = entry.pop("dependencies/input")
                else:
                    entry["dependencies/input"]["executable"] = True
                self.assertEqual(self.decide(current)["decision"], "RUN")

    def test_environment_configuration_tools_command_and_stage_invalidate(self):
        for field in ("runtime_sha256", "configuration_sha256", "version", "command", "stage"):
            with self.subTest(field=field):
                current = identity()
                if field.endswith("sha256"):
                    current["environment"][field] = "0" * 64
                elif field == "version":
                    current["tool_versions"]["python"] = "3.13"
                elif field == "command":
                    current["command"].append("FLAG=1")
                else:
                    current["stage"] = "release"
                self.assertEqual(self.decide(current)["decision"], "RUN")

    def test_database_identity_data_and_schema_invalidate(self):
        previous = receipt()
        previous["identity"]["environment"]["database"] = {
            "kind": "snapshot", "identity": "isolated-db-1", "data_sha256": "1" * 64,
            "schema_sha256": "2" * 64}
        for key, value in (("identity", "isolated-db-2"), ("data_sha256", "3" * 64),
                           ("schema_sha256", "4" * 64)):
            with self.subTest(key=key):
                current = copy.deepcopy(previous["identity"])
                current["environment"]["database"][key] = value
                self.assertEqual(self.decide(current, previous)["decision"], "RUN")

    def test_assertion_change_runs_but_missing_execution_coverage_blocks(self):
        current = identity()
        current["assertions"].append("behavior.extra")
        current["assertion_set_sha256"] = scope.identity_digest(sorted(current["assertions"]))
        self.assertEqual(self.decide(current)["decision"], "RUN")
        previous = receipt()
        previous["executed_assertions"].pop()
        self.assertEqual(self.decide(previous=previous)["decision"], "BLOCK")

    def test_duplicate_assertions_and_claimed_digest_block(self):
        current = identity()
        current["assertions"].append(current["assertions"][0])
        self.assertEqual(self.decide(current)["decision"], "BLOCK")
        current = identity()
        current["assertion_set_sha256"] = "0" * 64
        self.assertEqual(self.decide(current)["decision"], "BLOCK")

    def test_revisions_are_provenance_never_merge_or_release_authority(self):
        current = identity()
        for key in ("base_sha", "candidate_sha", "tree_sha"):
            current[key] = "9" * 40
        result = self.decide(current)
        self.assertEqual(result["decision"], "REUSE")
        self.assertEqual(result["source_candidate"], "b" * 40)
        self.assertEqual(result["candidate"], "9" * 40)
        self.assertFalse(result["merge_eligible"])
        self.assertFalse(result["release_eligible"])

    def test_unknown_inputs_block_even_without_receipt(self):
        for key in ("dependency_closure", "environment", "inputs", "tool_versions"):
            with self.subTest(key=key):
                current = identity(); current.pop(key)
                self.assertEqual(scope.decide_evidence(current, None, None)["decision"], "BLOCK")

    def test_missing_or_conflicting_authority_blocks(self):
        previous = receipt()
        for verifier in (None, lambda raw, log: {"verified": True}, lambda raw, log: {}):
            self.assertEqual(scope.decide_evidence(identity(), encode(previous), LOG,
                                                  verify_origin=verifier, now=NOW)["decision"], "BLOCK")

    def test_recomputed_attacker_receipt_hash_cannot_replace_authenticated_origin(self):
        previous = receipt(); origin = trusted_test_origin(previous)
        forged = copy.deepcopy(previous); forged["identity"]["candidate_sha"] = "9" * 40
        self.assertEqual(scope.decide_evidence(identity(), encode(forged), LOG,
                                              verify_origin=origin, now=NOW)["decision"], "BLOCK")

    def test_wrong_check_and_log_block(self):
        current = identity(); current["check_id"] = "check.other"
        self.assertEqual(self.decide(current)["decision"], "BLOCK")
        previous = receipt()
        self.assertEqual(scope.decide_evidence(identity(), encode(previous), b"tampered",
                                              verify_origin=trusted_test_origin(previous), now=NOW)["decision"], "BLOCK")

    def test_failed_zero_boolean_and_plan_receipts_never_pass(self):
        for key, value in (("status", "failed"), ("status", "declared"), ("status", "reused"),
                           ("execution_kind", "reused"), ("exit_code", False), ("exit_code", 1),
                           ("test_count", 0), ("test_count", True), ("schema", scope.UNITS_SCHEMA)):
            with self.subTest(key=key, value=value):
                previous = receipt(); previous[key] = value
                self.assertEqual(self.decide(previous=previous)["decision"], "BLOCK")

    def test_bad_dates_block(self):
        for key, value in (("expires_at", (NOW + timedelta(days=2)).isoformat()),
                           ("expires_at", NOW.isoformat()), ("issued_at", (NOW + timedelta(hours=1)).isoformat()),
                           ("issued_at", "2026-12-06T00:00:00"), ("issued_at", "invalid")):
            previous = receipt(); previous[key] = value
            self.assertEqual(self.decide(previous=previous)["decision"], "BLOCK")

    def test_empty_manifests_need_explicit_na(self):
        current = identity(); current["inputs"]["fixtures"] = {}
        self.assertEqual(self.decide(current)["decision"], "BLOCK")
        current["not_applicable"]["fixtures"] = {"reason": "No fixture inputs", "reverse_condition": "Fixture is added"}
        self.assertEqual(self.decide(current)["decision"], "RUN")
        current["inputs"]["tests"] = {}
        current["not_applicable"]["tests"] = current["not_applicable"]["fixtures"]
        self.assertEqual(self.decide(current)["decision"], "BLOCK")

    def test_fingerprint_deterministic_order(self):
        current = identity(); current["assertions"].reverse()
        self.assertEqual(scope.reuse_fingerprint(current), scope.reuse_fingerprint(identity()))

    def test_real_file_hash_changes_and_path_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); file = root / "test.py"; file.write_text("before")
            before = scope.fingerprint_files(root, ["test.py"])
            file.write_text("after")
            self.assertNotEqual(before, scope.fingerprint_files(root, ["test.py"]))
            (root / "link").symlink_to(file)
            for paths in (["missing"], ["../escape"], [str(file)], ["link"], ["test.py", "test.py"]):
                with self.subTest(paths=paths), self.assertRaises(scope.ScopeError):
                    scope.fingerprint_files(root, paths)

    def test_real_input_manifests_reuse_then_invalidate_each_changed_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            current = identity()
            for group in scope.INPUT_GROUPS:
                (root / group).write_text("original " + group)
                current["inputs"][group] = scope.fingerprint_files(root, [group])
            previous = receipt(copy.deepcopy(current))
            self.assertEqual(self.decide(current, previous)["decision"], "REUSE")
            for group in scope.INPUT_GROUPS:
                with self.subTest(group=group):
                    changed = copy.deepcopy(current)
                    (root / group).write_text("changed " + group)
                    changed["inputs"][group] = scope.fingerprint_files(root, [group])
                    self.assertEqual(self.decide(changed, previous)["decision"], "RUN")

    def test_malformed_and_duplicate_receipt_fields_block(self):
        for raw in (b"null", b"[]", b"{", b'{"schema":"first","schema":"second"}'):
            self.assertEqual(scope.decide_evidence(identity(), raw, LOG)["decision"], "BLOCK")

    def test_authority_io_failure_blocks(self):
        def unavailable(raw, log):
            raise OSError("origin unavailable")
        self.assertEqual(scope.decide_evidence(identity(), encode(receipt()), LOG,
                                              verify_origin=unavailable, now=NOW)["decision"], "BLOCK")

    def test_unexpected_authority_error_blocks_but_cancellation_propagates(self):
        for error in (RuntimeError("secret must not leak"), AssertionError("bad verifier")):
            def failed(raw, log):
                raise error
            result = scope.decide_evidence(identity(), encode(receipt()), LOG,
                                           verify_origin=failed, now=NOW)
            self.assertEqual(result["decision"], "BLOCK")
            self.assertNotIn("secret", result["reason"])
        for error in (KeyboardInterrupt(), SystemExit(2)):
            def cancelled(raw, log):
                raise error
            with self.assertRaises(type(error)):
                scope.decide_evidence(identity(), encode(receipt()), LOG,
                                      verify_origin=cancelled, now=NOW)

    def test_unknown_database_and_unbound_identity_block(self):
        current = identity(); current["environment"]["database"] = {"kind": "live"}
        self.assertEqual(self.decide(current)["decision"], "BLOCK")
        previous = receipt(); origin = trusted_test_origin(previous)
        def wrong_identity(raw, log):
            observed = origin(raw, log); observed["identity_sha256"] = "0" * 64
            return observed
        self.assertEqual(scope.decide_evidence(identity(), encode(previous), LOG,
                                              verify_origin=wrong_identity, now=NOW)["decision"], "BLOCK")


if __name__ == "__main__":
    unittest.main()
