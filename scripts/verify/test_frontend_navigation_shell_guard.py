from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.verify.frontend_navigation_shell_guard import COMPONENTS, ROOT, validate


PATHS = (
    "frontend/apps/web/src/layouts/AppShell.vue",
    "frontend/apps/web/src/layouts/AppShell.css",
    "frontend/apps/web/src/components/MenuTree.vue",
    "frontend/apps/web/src/components/design-system/tdesignPrimitiveBridge.ts",
    "frontend/apps/web/src/components/product-shell/CanonicalNavigationMenuNode.vue",
    "frontend/apps/web/src/components/product-shell/ActivityPageTabs.vue",
    "frontend/packages/ui/src/primitives.ts",
    "frontend/packages/ui/src/kits/tdesign/theme.css",
    "frontend/apps/web/src/stores/session.ts",
    "frontend/apps/web/src/app/canonicalNavigation.ts",
    "addons/smart_core/delivery/menu_service.py",
    "addons/smart_core/delivery/navigation_contract_compiler.py",
    "addons/smart_core/delivery/published_scene_surface_service.py",
    "addons/smart_core/handlers/system_init.py",
    *(f"frontend/apps/web/src/components/product-shell/{component}.vue" for component in COMPONENTS),
)


class FrontendNavigationShellGuardTest(unittest.TestCase):
    def fixture(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        for relative in PATHS:
            source = ROOT / relative
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        return temporary, root

    def test_repository_candidate_passes(self):
        self.assertEqual(validate(), [])

    def test_scenario_selection_cannot_bypass_authority(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.vue"
        path.write_text(path.read_text().replace("createNavigationSelectionSnapshot(node.source, session.routeAuthority)", "unchecked(node)"))
        self.assertTrue(any("immutable authority snapshot" in error for error in validate(root)))

    def test_scenario_selection_cannot_bypass_context(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.vue"
        path.write_text(path.read_text().replace(
            "routeAuthorityContextAllowed(selection.authority, target.query, scope)",
            "true",
        ))
        self.assertTrue(any("checked authority snapshot" in error for error in validate(root)))

    def test_missing_component_identity_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ProductAppShell.vue"
        path.write_text(path.read_text().replace('data-semantic-component="ProductAppShell"', ''), encoding="utf-8")
        self.assertTrue(any("exact semantic identity" in error for error in validate(root)))

    def test_menu_tree_session_authority_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/MenuTree.vue"
        path.write_text(path.read_text() + "\n// useSessionStore\n", encoding="utf-8")
        self.assertTrue(any("presentation-only" in error for error in validate(root)))

    def test_hand_built_menu_tree_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/MenuTree.vue"
        path.write_text(path.read_text() + "\n<template><ul><li><button>legacy</button></li></ul></template>\n", encoding="utf-8")
        self.assertTrue(any("hand-built menu" in error for error in validate(root)))

    def test_missing_standard_menu_driver_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/design-system/tdesignPrimitiveBridge.ts"
        path.write_text(path.read_text().replace("TDesignSubmenu,", ""), encoding="utf-8")
        self.assertTrue(any("project bridge: TDesignSubmenu" in error for error in validate(root)))

    def test_parallel_navigation_component_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/PrimaryNavigation.vue"
        path.write_text("<template><nav /></template>\n", encoding="utf-8")
        self.assertTrue(any("parallel shell authority" in error for error in validate(root)))

    def test_business_identity_in_shell_component_fails(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ProductSideNavigation.vue"
        path.write_text(path.read_text() + "\n<!-- project.project -->\n", encoding="utf-8")
        self.assertTrue(any("business-specific identity" in error for error in validate(root)))

    def test_backend_projection_order_fails_closed(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "addons/smart_core/delivery/navigation_contract_compiler.py"
        path.write_text(path.read_text().replace("project_canonical_navigation(", "removed_projection("), encoding="utf-8")
        self.assertTrue(any("filter authority" in error for error in validate(root)))

    def test_system_init_must_not_reintroduce_navigation_assembly(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "addons/smart_core/handlers/system_init.py"
        path.write_text(
            path.read_text().replace(
                'data["navigation"] = _compiled_navigation',
                'data["navigation"] = {"nav": data["nav"]}',
            ),
            encoding="utf-8",
        )
        self.assertTrue(any("consume the sealed delivery navigation" in error for error in validate(root)))

    def test_system_init_cannot_construct_a_second_navigation_compiler(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "addons/smart_core/handlers/system_init.py"
        path.write_text(
            path.read_text()
            + "\nNavigationContractCompiler(None).compile()\n",
            encoding="utf-8",
        )
        self.assertTrue(any("constructing a second compiler" in error for error in validate(root)))

    def test_published_scene_surface_must_own_navigation_compilation(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "addons/smart_core/delivery/published_scene_surface_service.py"
        path.write_text(
            path.read_text().replace("NavigationContractCompiler(", "removed_compiler("),
            encoding="utf-8",
        )
        self.assertTrue(any("single navigation compiler" in error for error in validate(root)))

    def test_sidebar_child_root_must_keep_bounded_scroll_style(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        path.write_text(path.read_text().replace(".shell :deep(.sidebar)", ".sidebar"), encoding="utf-8")
        self.assertTrue(any("deep boundary" in error for error in validate(root)))

    def test_desktop_sidebar_must_not_restore_parallel_activity_rail(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        source = path.read_text().replace(
            "grid-template-columns: minmax(0, 1fr);\n    border-right-color",
            "grid-template-columns: 48px minmax(0, 1fr);\n    border-right-color",
        )
        path.write_text(source, encoding="utf-8")
        self.assertTrue(any("single-column" in error for error in validate(root)))

    def test_desktop_sidebar_must_not_shrink_below_its_public_width(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        path.write_text(
            path.read_text().replace(
                "    flex: 0 0 var(--sc-shell-sidebar-width);\n",
                "",
            ),
            encoding="utf-8",
        )
        self.assertTrue(any("public width contract" in error for error in validate(root)))

    def test_navigation_labels_must_remain_single_line(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/CanonicalNavigationMenuNode.vue"
        path.write_text(
            path.read_text().replace("  white-space: nowrap;\n", "  white-space: normal;\n"),
            encoding="utf-8",
        )
        self.assertTrue(any("readable deep-label projection" in error for error in validate(root)))

    def test_navigation_nodes_must_be_keyboard_reachable(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/CanonicalNavigationMenuNode.vue"
        path.write_text(
            path.read_text().replace(':tabindex="blocked ? -1 : 0"', ""),
            encoding="utf-8",
        )
        self.assertTrue(any("readable deep-label projection" in error for error in validate(root)))

    def test_company_context_must_remain_visible_after_activity_rail_retirement(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.vue"
        path.write_text(
            path.read_text().replace(
                "          <WorkspaceContextIndicator\n",
                '          <WorkspaceContextIndicator\n            v-if="showRecordContext"\n',
            ),
            encoding="utf-8",
        )
        self.assertTrue(any("company context authority visible" in error for error in validate(root)))

    def test_published_apps_must_use_owned_content_markup(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        path.write_text(
            path.read_text() + "\n.published-app > .t-button__text { display: grid; }\n",
            encoding="utf-8",
        )
        self.assertTrue(any("vendor internals" in error for error in validate(root)))

    def test_responsive_topbar_must_not_cover_activity_page_tabs(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        path.write_text(path.read_text().replace("  flex-shrink: 0;\n", "", 1), encoding="utf-8")
        self.assertIn("responsive topbar must not shrink over the activity page tabs", validate(root))

    def test_activity_tabs_must_remain_reachable_on_narrow_viewports(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ActivityPageTabs.vue"
        path.write_text(path.read_text().replace("overflow-x: auto;", "overflow-x: hidden;"), encoding="utf-8")
        self.assertTrue(any("narrow reachability" in error for error in validate(root)))

    def test_activity_tab_close_must_not_pollute_tablist_accessibility(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ActivityPageTabs.vue"
        path.write_text(
            path.read_text().replace('            aria-hidden="true"\n', "", 1),
            encoding="utf-8",
        )
        self.assertTrue(any("narrow reachability" in error for error in validate(root)))

    def test_active_path_expansion_must_not_reapply_after_user_collapse(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/MenuTree.vue"
        path.write_text(path.read_text().replace("activePathKey !== lastAppliedActiveKey", "true"), encoding="utf-8")
        self.assertTrue(any("canonical interaction token" in error for error in validate(root)))

    def test_navigation_search_must_use_the_input_prefix_adapter(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ProductSideNavigation.vue"
        path.write_text(
            path.read_text().replace(
                '<template #prefix><ScIcon name="search" :size="16" /></template>',
                '',
            ).replace("        clearable\n", ""),
            encoding="utf-8",
        )
        self.assertTrue(any("canonical rendering detail" in error for error in validate(root)))

    def test_navigation_search_visual_chrome_cannot_return_to_the_page_component(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ProductSideNavigation.vue"
        path.write_text(path.read_text() + "\n<style>.x { border-color: red; }</style>\n", encoding="utf-8")
        self.assertIn("ProductSideNavigation must not own ScInput visual chrome", validate(root))

    def test_vendor_fixed_menu_width_must_be_overridden(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/MenuTree.vue"
        path.write_text(
            path.read_text().replace(".sc-navigation-menu.t-default-menu", ".sc-navigation-menu"),
            encoding="utf-8",
        )
        self.assertTrue(any("vendor fixed width" in error for error in validate(root)))

    def test_vendor_menu_cannot_own_a_nested_scroll_region(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/MenuTree.vue"
        path.write_text(
            path.read_text().replace("  overflow: visible !important;\n", "", 1),
            encoding="utf-8",
        )
        self.assertTrue(any("vendor fixed width" in error for error in validate(root)))

    def test_vendor_child_scroll_must_be_delegated_to_the_focusable_tree(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ProductSideNavigation.vue"
        scroll_selector = ":deep(." + "t-menu--scroll)"
        path.write_text(
            path.read_text() + f"\n<style>{scroll_selector} {{ overflow: auto; }}</style>\n",
            encoding="utf-8",
        )
        self.assertTrue(any("must not select vendor menu internals" in error for error in validate(root)))

    def test_activity_tabs_must_not_select_vendor_internals(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/components/product-shell/ActivityPageTabs.vue"
        tabs_selector = ":deep(." + "t-tabs__nav)"
        path.write_text(
            path.read_text() + f"\n<style>{tabs_selector} {{ min-width: 0; }}</style>\n",
            encoding="utf-8",
        )
        self.assertTrue(any("must not select vendor tab internals" in error for error in validate(root)))

    def test_menu_host_must_not_reintroduce_horizontal_scroll(self):
        temporary, root = self.fixture()
        self.addCleanup(temporary.cleanup)
        path = root / "frontend/apps/web/src/layouts/AppShell.css"
        source = path.read_text().replace(
            ".menu {\n  min-width: 0;\n  overflow: hidden;",
            ".menu {\n  min-width: 0;\n  overflow: auto;",
        )
        path.write_text(source, encoding="utf-8")
        self.assertTrue(any("tree owns vertical scrolling" in error for error in validate(root)))


if __name__ == "__main__":
    unittest.main()
