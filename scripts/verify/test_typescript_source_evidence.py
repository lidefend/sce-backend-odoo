from __future__ import annotations

import unittest

from scripts.verify.typescript_source_evidence import (
    contains_source_evidence,
    strip_source_comments,
)


class TestTypescriptSourceEvidence(unittest.TestCase):
    def test_line_and_block_comments_do_not_supply_evidence(self):
        source = """
// resolveContractV2PageAccessVerdict(v2ContractStore.value)
/* resolveContractV2ActionRules(store) */
const executable = true;
"""
        self.assertFalse(contains_source_evidence(source, "resolveContractV2PageAccessVerdict"))
        self.assertFalse(contains_source_evidence(source, "resolveContractV2ActionRules"))
        self.assertTrue(contains_source_evidence(source, "const executable = true"))

    def test_vue_comments_do_not_supply_evidence(self):
        source = """
<template>
  <!-- normalizeV2ActionRows -->
  <div :data-ready="ready" />
</template>
"""
        self.assertFalse(contains_source_evidence(source, "normalizeV2ActionRows"))
        self.assertTrue(contains_source_evidence(source, ':data-ready="ready"'))

    def test_strings_and_template_expressions_remain_source(self):
        source = """
const policy = "cachePolicy === 'etag'";
const marker = `resolveContractV2PrimaryDataSource(contract)`;
"""
        stripped = strip_source_comments(source)
        self.assertIn("cachePolicy === 'etag'", stripped)
        self.assertIn("resolveContractV2PrimaryDataSource(contract)", stripped)

    def test_multiline_block_comment_does_not_leave_a_prefix(self):
        source = "/*\ncollectContractV2ButtonStatusById\n*/\nconst safe = 1;"
        self.assertFalse(contains_source_evidence(source, "collectContractV2ButtonStatusById"))
        self.assertTrue(contains_source_evidence(source, "const safe = 1"))


if __name__ == "__main__":
    unittest.main()
