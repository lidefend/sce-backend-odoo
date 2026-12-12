from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.verify.frontend_contract_projection_authority_guard import (
    BLOCKS,
    CLIENT,
    PAGE_ROUTE,
    REQUIRED_BLOCK_TOKENS,
    REQUIRED_SCENE_TOKENS,
    RETIRED_MODULES,
    ROOT,
    SHARED_RUNTIME_TESTS,
    validate,
)


class ContractProjectionAuthorityGuardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path, tokens in REQUIRED_SCENE_TOKENS.items():
            self.write(path, "\n".join(tokens))
        for path, tokens in BLOCKS.items():
            self.write(path, "\n".join((*REQUIRED_BLOCK_TOKENS, *tokens)))
        for path in SHARED_RUNTIME_TESTS:
            self.write(path, "fixture")

    def write(self, path: Path, text: str):
        target = self.root / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def append(self, path: Path, text: str):
        with (self.root / path.relative_to(ROOT)).open("a", encoding="utf-8") as stream:
            stream.write("\n" + text)

    def test_canonical_consumers_pass(self):
        self.assertEqual(validate(self.root), [])

    def test_scene_client_must_verify_returned_identity(self):
        self.write(CLIENT, "\n".join(
            token for token in REQUIRED_SCENE_TOKENS[CLIENT] if "envelope.identity.key" not in token
        ))
        self.assertTrue(any("must consume the Scene contract: envelope.identity.key" in item for item in validate(self.root)))

    def test_page_cannot_restore_a_parallel_consumer(self):
        for token in ("runtime_fetch_hints", "intentRequest", "PageRenderer"):
            self.append(PAGE_ROUTE, token)
        self.assertEqual(3, sum("parallel contract path" in item for item in validate(self.root)))

    def test_removed_modules_cannot_return(self):
        for path in RETIRED_MODULES:
            self.write(path, "")
        self.assertEqual(2, sum("retired Scene runtime module" in item for item in validate(self.root)))

    def test_product_fixture_fact_fails(self):
        self.append(SHARED_RUNTIME_TESTS[0], "pageId: 'project.management'")
        self.assertTrue(any("hardcodes product fixture fact" in item for item in validate(self.root)))

    def test_product_runtime_fact_and_context_fail(self):
        self.append(PAGE_ROUTE, "const project_id = route.query.project_id; const model = 'project.project';")
        errors = validate(self.root)
        self.assertTrue(any("hardcodes product fact literal" in item for item in errors))
        self.assertTrue(any("hardcodes product context key" in item for item in errors))

    def test_readonly_blocks_require_own_resolver(self):
        for path in BLOCKS:
            self.write(path, "\n".join(REQUIRED_BLOCK_TOKENS))
        self.assertEqual(4, sum("must consume its declared readonly request" in item for item in validate(self.root)))

    def test_readonly_blocks_reject_route_state_and_raw_dispatch(self):
        for path in BLOCKS:
            self.append(path, "const route = useRoute(); intentRequest(payload);")
        self.assertEqual(4, sum("bypasses the readonly request boundary" in item for item in validate(self.root)))


if __name__ == "__main__":
    unittest.main()
