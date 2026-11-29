import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class CollaborationRealtimeUserJourneyToolingTest(unittest.TestCase):
    def test_python_fixture_sources_parse(self):
        for path in (
            "scripts/verify/local_dev_collaboration_realtime_ids.py",
            "scripts/verify/local_dev_collaboration_realtime_fixture.py",
        ):
            with self.subTest(path=path):
                ast.parse(read(path), filename=path)

    def test_runtime_is_bound_to_the_registered_local_dev_identity(self):
        script = read("scripts/verify/local_dev_collaboration_realtime_user_journey.sh")
        for marker in (
            'COMPOSE_PROJECT_NAME:-}" == "sc-local-dev"',
            'DB_NAME:-}" == "sc_dev_demo"',
            "SC_DEMO_USER_PASSWORD",
            "CANDIDATE_GIT_HEAD",
        ):
            self.assertIn(marker, script)
        self.assertNotIn("sc_frontend_acceptance", script)
        self.assertNotIn("sc-production", script)

    def test_target_resolution_uses_two_real_users_and_shared_records(self):
        source = read("scripts/verify/local_dev_collaboration_realtime_ids.py")
        for marker in (
            'SENDER_LOGIN = "pm1"',
            'RECIPIENT_LOGIN = "ct1"',
            'check_access_rights(operation)',
            'check_access_rule(operation)',
            'no pair of shared project projects is accessible to both users',
        ):
            self.assertIn(marker, source)

    def test_fixture_restores_notification_and_proves_message_cleanup(self):
        source = read("scripts/verify/local_dev_collaboration_realtime_fixture.py")
        for marker in (
            '"notification_type": "inbox"',
            "previous_notification_type",
            "messages.unlink()",
            "realtime collaboration cleanup incomplete",
            "recipient.write({\"notification_type\": restore_type})",
        ):
            self.assertIn(marker, source)

    def test_browser_journey_checks_visibility_route_and_record_identity(self):
        source = read("scripts/verify/local_dev_collaboration_realtime_user_journey.mjs")
        for marker in (
            "Object.defineProperty(document, 'visibilityState'",
            "left route continued polling the collaboration adapter",
            "signal.model === record.model",
            "Number(signal.res_id) === Number(record.id)",
            "unrelatedTimelineRereads",
            "sustainedPollGapsMs",
        ):
            self.assertIn(marker, source)

    def test_runtime_and_remote_tooling_targets_are_registered(self):
        source = read("make/dev.mk")
        for marker in (
            "verify.local.dev.collaboration_realtime.user_journey:",
            "verify.collaboration_realtime.user_acceptance.unit:",
        ):
            self.assertIn(marker, source)


if __name__ == "__main__":
    unittest.main()
