import unittest

from scripts.verify.frontend_action_view_page_actions_guard import (
    ACTION_VIEW,
    EXPECTED_SC_BUTTON_PROJECTIONS,
    validate,
)


class ActionViewPageActionsGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ACTION_VIEW.read_text(encoding="utf-8")

    def test_repository_contract_passes(self):
        self.assertEqual(validate(self.source), [])

    def test_header_action_cannot_regress_to_legacy_button(self):
        altered = self.source.replace('<ScButton v-for="action in vm.header.actions"', '<button v-for="action in vm.header.actions"')
        self.assertIn("ActionView retains a generic legacy page action", validate(altered))

    def test_empty_primary_must_remain_primary(self):
        altered = self.source.replace('<ScButton v-if="vm.empty.primaryAction.label && vm.empty.primaryAction.to" variant="primary" size="small" type="button" @click="openFocusAction(vm.empty.primaryAction)"', '<ScButton v-if="vm.empty.primaryAction.label && vm.empty.primaryAction.to" variant="ghost" size="small" type="button" @click="openFocusAction(vm.empty.primaryAction)"')
        self.assertTrue(any("empty.primaryAction" in error for error in validate(altered)))

    def test_retired_business_category_picker_cannot_return(self):
        altered = self.source.replace(
            '</template>',
            '<div class="business-category-picker"></div>\n</template>',
            1,
        )
        self.assertIn("ActionView retains a generic legacy page action", validate(altered))

    def test_standard_list_keeps_context_return_control(self):
        altered = self.source.replace(
            '<ScLinkButton v-if="standardListOperationsInCard && contextReturnHref"',
            '<ScLinkButton v-if="false"',
        )
        self.assertTrue(
            any("contextReturnHref" in error for error in validate(altered))
        )

    def test_stateful_filter_chip_cannot_be_erased(self):
        altered = self.source.replace('v-for="chip in vm.filters.quickFilters.primary"', 'v-for="item in genericActions"')
        self.assertTrue(any("stateful native control" in error for error in validate(altered)))

    def test_row_actions_keep_row_authority(self):
        altered = self.source.replace('resolveCollectionRowActions(row)', 'collectionRowActions', 1)
        self.assertTrue(any('resolveCollectionRowActions(row)' in error for error in validate(altered)))

    def test_projection_count_rejects_parallel_action(self):
        altered = self.source.replace('</template>', '<ScButton>parallel</ScButton>\n</template>', 1)
        self.assertTrue(
            any(f"expected {EXPECTED_SC_BUTTON_PROJECTIONS}" in error for error in validate(altered))
        )

    def test_create_decision_uses_shared_contract_authority(self):
        self.assertIn("resolveCollectionCreateAuthority", self.source)
        self.assertIn("resolveCollectionCreateEntry", self.source)
        self.assertNotIn("effective?.create !== true", self.source)


if __name__ == "__main__":
    unittest.main()
