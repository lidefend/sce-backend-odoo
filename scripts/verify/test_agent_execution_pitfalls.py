from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.ops.agent_execution_pitfalls import (
    PitfallError,
    ensure_failure_recorded,
    existing_entry,
    record_entry,
    require_acknowledged,
    source_digest,
    write_receipt,
)


class AgentExecutionPitfallsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q", "-b", "fix/pitfalls")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.root / "source").mkdir()
        (self.root / "source/a.py").write_text("source\n", encoding="utf-8")
        self.write_source(self.document())
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args],
            text=True,
        ).strip()

    def write_source(self, text: str) -> None:
        path = self.root / ".agent/EXECUTION_PITFALLS.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def document(self) -> str:
        return (
            "# Pitfalls\n\n"
            "- Schema: `sce.agent.execution_pitfalls.v1`\n"
            "- Reading entry: `make agent.pitfalls.read`\n\n"
            "### PIT-001 — Existing pitfall\n\n"
            "- 现象：symptom\n"
            "- 根因：root cause\n"
            "- 必须：rule\n"
            "- 验证：verify\n"
            "- 来源：`source/a.py`\n"
        )

    def test_read_receipt_is_required_and_bound_to_source(self):
        with self.assertRaisesRegex(PitfallError, "NOT_READ"):
            require_acknowledged(self.root)
        receipt = write_receipt(
            self.root,
            "fix/pitfalls",
            action="read",
        )
        self.assertEqual(
            require_acknowledged(self.root)["source_sha256"],
            receipt["source_sha256"],
        )
        with (self.root / ".agent/EXECUTION_PITFALLS.md").open(
            "a", encoding="utf-8"
        ) as stream:
            stream.write("\nchanged\n")
        with self.assertRaisesRegex(PitfallError, "CHANGED"):
            require_acknowledged(self.root)

    def test_receipt_head_must_remain_in_current_history(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        path = (
            self.root
            / ".runtime/agent-pitfalls"
            / f"{hashlib.sha256('fix/pitfalls'.encode()).hexdigest()[:20]}.json"
        )
        payload = json.loads(path.read_text())
        payload["head"] = "f" * 40
        path.write_text(json.dumps(payload))
        with self.assertRaisesRegex(PitfallError, "STALE"):
            require_acknowledged(self.root)

    def test_record_allocates_id_appends_entry_and_refreshes_receipt(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        (self.root / "evidence.log").write_text("evidence\n", encoding="utf-8")
        result = record_entry(
            self.root,
            title="New pitfall",
            symptom="observed",
            root_cause="actual cause",
            rule="required rule",
            verification="required verification",
            source="`evidence.log`",
        )
        self.assertEqual(result["entry_id"], "PIT-002")
        text = (self.root / ".agent/EXECUTION_PITFALLS.md").read_text()
        self.assertIn("### PIT-002 — New pitfall", text)
        self.assertEqual(
            require_acknowledged(self.root)["source_sha256"],
            source_digest(self.root),
        )
        self.assertEqual(
            existing_entry(self.root, "PIT-002")["title"],
            "New pitfall",
        )

    def test_record_rejects_pending_root_cause(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        (self.root / "evidence.log").write_text("evidence\n", encoding="utf-8")
        with self.assertRaisesRegex(PitfallError, "pending"):
            record_entry(
                self.root,
                title="Incomplete",
                symptom="observed",
                root_cause="PENDING: investigate",
                rule="required rule",
                verification="required verification",
                source="`evidence.log`",
            )

    def test_unknown_reference_is_rejected(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        self.assertEqual(
            existing_entry(self.root, "PIT-001")["status"],
            "referenced",
        )
        with self.assertRaisesRegex(PitfallError, "unknown"):
            existing_entry(self.root, "PIT-999")

    def test_failed_check_can_reference_known_pitfall(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        result = ensure_failure_recorded(
            self.root,
            check="verify.example",
            pitfall_id="PIT-001",
            title="",
            symptom="",
            root_cause="",
            rule="",
            verification="",
            source="",
        )
        self.assertEqual(result["status"], "referenced")
        self.assertEqual(result["check"], "verify.example")

    def test_failed_check_without_lesson_is_rejected(self):
        write_receipt(self.root, "fix/pitfalls", action="read")
        with self.assertRaisesRegex(PitfallError, "title is required"):
            ensure_failure_recorded(
                self.root,
                check="verify.example",
                pitfall_id="",
                title="",
                symptom="",
                root_cause="",
                rule="",
                verification="",
                source="",
            )


if __name__ == "__main__":
    unittest.main()
