#!/usr/bin/env python3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def validate() -> list[str]:
    failures: list[str] = []
    patterns = {
        "TaskFormPattern.vue": ("task-form", "task"),
        "WorkspaceFormPattern.vue": ("workspace-form", "workspace"),
        "CollectionPattern.vue": ("collection", "collection"),
        "DashboardPattern.vue": ("dashboard", "dashboard"),
    }
    for filename, (key, mode) in patterns.items():
        body = source(f"frontend/apps/web/src/components/product-page-patterns/{filename}")
        for marker in (
            f'data-product-page-pattern="{key}"', f'data-presentation-mode="{mode}"', "<slot />",
            "align-content: start", "container-type: inline-size",
        ):
            if marker not in body:
                failures.append(f"{filename} missing {marker}")
    if "var(--sc-product-workspace-stack-gap)" not in source("frontend/apps/web/src/components/product-page-patterns/CollectionPattern.vue"):
        failures.append("collection pattern must retain compact continuous-surface density")
    if "var(--sc-content-form-max)" not in source("frontend/apps/web/src/components/product-page-patterns/TaskFormPattern.vue"):
        failures.append("task pattern must retain the focused form width authority")
    if "var(--sc-content-record-max)" not in source("frontend/apps/web/src/components/product-page-patterns/WorkspaceFormPattern.vue"):
        failures.append("workspace pattern must retain the professional record width authority")
    driver = source("frontend/apps/web/src/pages/contractForm/ContractFormDriverHost.vue")
    for marker in ('<TaskFormPattern v-if="renderModel.identity.presentationMode === \'task\'"', '<WorkspaceFormPattern v-else', ':render-profile="renderModel.identity.mode"'):
        if marker not in driver:
            failures.append(f"form driver bypasses formal pattern: {marker}")
    task_page = source("frontend/apps/web/src/pages/contractForm/ObjectTaskPage.vue")
    for marker in (
        'data-floorplan-region="supplementary-input"',
        'data-supplementary-presentation="direct"',
        'data-floorplan-region="overflow-context"',
        'role="region"',
        'data-contract-classification-gap="unclassified-readonly-fields"',
        'data-form-feedback-scope="page"',
        'governedFormStructureSectionNavigationItems',
    ):
        if marker not in task_page:
            failures.append(f"task floorplan bypasses governed information organization: {marker}")
    if 'data-form-section-target="floorplan:current-task"' in task_page:
        failures.append("task floorplan exposes page feedback as a business section target")
    if "floorplanSection('current-task'" in task_page:
        failures.append("task floorplan exposes page feedback in section navigation")
    for marker in (
        ":region-titles=\"floorplan.regionTitles\"",
        "regionTitle('summary')",
        "regionTitle('decisionInput')",
        "regionTitle('coreInput')",
        "regionTitle('conditionInput')",
        "regionTitle('context')",
        "regionTitle('risk')",
        "regionTitle('relation')",
        "regionTitle('subordinate')",
    ):
        if marker not in driver and marker not in task_page:
            failures.append(f"task floorplan invents a business region title instead of consuming declaration: {marker}")
    for forbidden_title in ('data-section-title="概览"', 'data-section-title="关键金额"', 'data-section-title="基本信息"', 'data-section-title="办理条件"', 'data-section-title="关系明细"', 'data-section-title="附件与辅助信息"'):
        if forbidden_title in task_page:
            failures.append(f"task floorplan retains a platform-authored business title: {forbidden_title}")
    navigation = source("frontend/apps/web/src/pages/contractForm/nativeSectionNavigation.ts")
    if "field.label || '关系明细'" in navigation:
        failures.append("relation navigation invents the platform-authored label 关系明细 when the contract declares none")
    if "props.postRelationInputTitle || '补充信息'" in task_page:
        failures.append("supplemental navigation invents the platform-authored label 补充信息 when no title is declared")
    section_presentation = source("frontend/apps/web/src/components/template/sectionPresentation.mapper.ts")
    if "rawTitle || '信息分组'" in section_presentation:
        failures.append("section presentation invents the platform-authored label 信息分组 when no title is declared")
    detail_layout = source("frontend/apps/web/src/app/runtime/detailLayoutRuntime.ts")
    if "|| '信息页签'" in detail_layout:
        failures.append("notebook presentation invents the platform-authored label 信息页签 when no title is declared")
    product_header = source("frontend/apps/web/src/pages/contractForm/ContractFormProductHeader.vue")
    if "?.label || '未设置'" in product_header:
        failures.append("form header invents the platform-authored status label 未设置 when no state label is declared")
    supplementary_block = task_page.split('data-floorplan-region="supplementary-input"', 1)[0].rsplit("<", 1)[-1]
    if supplementary_block.startswith("ScDisclosure"):
        failures.append("task floorplan hides editable supplementary inputs in a disclosure")
    if task_page.index('data-floorplan-region="supplementary-input"') > task_page.index('data-floorplan-region="relation"'):
        failures.append("task floorplan places editable supplementary facts after relation details")
    action_view = source("frontend/apps/web/src/views/ActionView.vue")
    if '<component :is="viewMode === \'dashboard\' ? DashboardPattern : CollectionPattern">' not in action_view:
        failures.append("ActionView does not select dashboard/collection pattern from formal view mode")
    metric_row = source("frontend/apps/web/src/components/page/blocks/BlockMetricRow.vue")
    for marker in ("normalizeMetricTone", ":data-metric-count", ":data-interactive", "<ScEmptyState"):
        if marker not in metric_row:
            failures.append(f"dashboard metric block missing deterministic presentation state: {marker}")
    model = source("frontend/apps/web/src/app/presentation/productPagePattern.ts")
    for marker in ("PRODUCT_PAGE_PATTERN_MODE_MISMATCH", "PRODUCT_PAGE_PATTERN_PROFILE_MISMATCH"):
        if marker not in model:
            failures.append(f"page pattern model missing fail-closed invariant {marker}")
    return failures


if __name__ == "__main__":
    errors = validate()
    if errors:
        print("[frontend_product_page_pattern_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print("[frontend_product_page_pattern_guard] PASS patterns=4")
