from __future__ import annotations

import unittest

from scripts.verify.unified_page_contract_v2_web_consumer_guard import require_tokens


class TestUnifiedPageContractV2WebConsumerGuard(unittest.TestCase):
    def test_comments_cannot_supply_required_tokens(self):
        errors: list[str] = []
        require_tokens(
            errors,
            "// resolveContractV2PageAccessVerdict(store)\n"
            "/* normalizeV2ActionRows */\n"
            "<!-- collectContractV2ButtonStatusById -->\n",
            "fixture",
            (
                "resolveContractV2PageAccessVerdict(store)",
                "normalizeV2ActionRows",
                "collectContractV2ButtonStatusById",
            ),
        )
        self.assertEqual(3, len(errors))

    def test_executable_tokens_remain_accepted(self):
        errors: list[str] = []
        require_tokens(
            errors,
            "const verdict = resolveContractV2PageAccessVerdict(store);\n",
            "fixture",
            ("resolveContractV2PageAccessVerdict(store)",),
        )
        self.assertEqual([], errors)


if __name__ == "__main__":
    unittest.main()
