/* eslint-disable @typescript-eslint/no-unused-vars, @typescript-eslint/no-explicit-any */
<template>
  <ScPage class="page sc-page sc-product-workspace-stack" data-product-page-mode="list" data-semantic-component="ActionView" :data-collection-state="status" :data-can-create="canCreateRecord" :data-can-edit="canEditRecord" :aria-busy="status === 'loading' || undefined" :content-layout="actionContentLayoutMode">
    <ProductPageHeader :title="vm.page.title || '业务列表'" :subtitle="vm.page.subtitle" :presentation-mode="viewMode === 'dashboard' ? 'dashboard' : 'collection'" render-profile="readonly">
      <template v-if="!standardListOperationsInCard" #actions>
        <ScLinkButton v-if="contextReturnHref" :href="contextReturnHref" variant="ghost">{{ contextReturnLabel }}</ScLinkButton>
        <ScButton data-page-action="reload" variant="secondary" size="small" type="button" :disabled="isUiBusy" @click="reload"><ScIcon name="refresh" :size="16" />{{ toolbarUiLabel('refresh', '刷新') }}</ScButton>
        <ScButton v-if="canCreateRecord" variant="primary" size="small" type="button" @click="openCreateRecord"><ScIcon name="plus" :size="16" />{{ toolbarUiLabel('create', '新建') }}</ScButton>
        <ScButton v-for="action in vm.header.actions" :key="`header-${action.key}`" variant="ghost" size="small" type="button" @click="executeHeaderAction(action.key)">{{ action.label || action.key }}</ScButton>
      </template>
    </ProductPageHeader>
    <component :is="viewMode === 'dashboard' ? DashboardPattern : CollectionPattern">
    <!-- Page intent: 在列表场景中先判断状态，再给出下一步可执行动作。 -->
    <StatusPanel
      v-if="surfaceDisplayState === 'render-error'"
      title="页面渲染失败"
      :message="renderErrorMessage"
      :contract-defect="renderErrorDefect"
      variant="error"
      :on-retry="reload"
    />
    <StatusPanel
      v-else-if="surfaceDisplayState === 'load-error'"
      title="页面加载失败"
      :message="vm.page.errorMessage"
      :error-code="pageError?.code"
      :reason-code="pageError?.reasonCode"
      :error-category="pageError?.errorCategory"
      :retryable="pageError?.retryable"
      :error-details="pageError?.details"
      :contract-defect="pageError?.contractDefect"
      variant="error"
      :on-retry="reload"
    />
    <ProductLoadingSkeleton
      v-else-if="surfaceDisplayState === 'contract-pending'"
      :title="vm.page.title || '业务列表'"
      :loading-label="`正在载入${vm.page.title || '业务列表'}`"
    />
    <ActionSurfaceRendererHost
      v-else
      :descriptor="surfaceRendererDescriptor"
      :action-meta="{ action_id: actionId, menu_id: menuId }"
      :preference-scope="String(actionId || 'default')"
      @open-record="handleRowClick"
      @open-action="openHierarchyAction"
      @driver-change="handleSceneDriverChange"
    >
    <template #standard>
    <SceneBlocksRenderer
      v-if="showSceneBlocksDebug && sceneReadyListSurface.sceneBlocks.length"
      :blocks="sceneReadyListSurface.sceneBlocks"
      @action="handleSceneBlockAction"
    />
    <section v-if="isSectionVisible('route_preset', { defaultEnabled: pageSectionEnabled('route_preset', false), tag: 'section', vmVisible: Boolean(vm.filters.routePreset) })" class="route-preset" :style="getSectionStyle('route_preset')">
      <p>
        {{ t('route_preset_applied_prefix', '已应用推荐筛选：') }}{{ vm.filters.routePreset?.label }}
        <span v-if="vm.filters.routePreset?.source">（{{ t('route_preset_source_prefix', '来源：') }}{{ vm.filters.routePreset?.source }}）</span>
      </p>
      <ScButton class="clear-btn" appearance="info-action" variant="ghost" size="small" type="button" @click="clearRoutePreset">{{ t('route_preset_clear', '清除推荐') }}</ScButton>
    </section>
    <section v-if="isSectionVisible('focus_strip', { defaultEnabled: pageSectionEnabled('focus_strip', false), tag: 'section', vmVisible: vm.sections.focus })" class="focus-strip" :style="getSectionStyle('focus_strip')">
      <div>
        <p class="focus-intent">{{ vm.focus.title }}</p>
        <p class="focus-summary">{{ vm.focus.summary }}</p>
      </div>
      <div class="focus-actions">
        <ScButton v-for="item in vm.focus.actions" :key="`focus-${item.label}`" variant="ghost" size="small" type="button" @click="openFocusAction(item)">
          {{ item.label }}
        </ScButton>
      </div>
    </section>
    <section v-if="vm.sections.strictAlert && vm.strictAlert" class="contract-missing-alert">
      <p class="contract-missing-title">{{ vm.strictAlert.title }}</p>
      <p class="contract-missing-summary">{{ vm.strictAlert.summary }}</p>
      <p v-if="vm.strictAlert.defaultsSummary" class="contract-missing-defaults">{{ vm.strictAlert.defaultsSummary }}</p>
    </section>
    <section v-if="batchMessage && !standardListOperationsInCard" class="contract-block batch-feedback" role="status" aria-live="polite">
      <p>{{ batchMessage }}</p>
    </section>
    <section v-if="showStandaloneQuickFilters" class="contract-block" :style="getSectionStyle('quick_filters')">
      <p class="contract-label">{{ t('label.quick_filters', '快速筛选') }}</p>
      <div class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.quickFilters.primary"
          :key="`contract-filter-${chip.key}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeContractFilterKey === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applyContractFilter(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="activeContractFilterKey"
          class="contract-chip ghost"
          appearance="toolbar-chip"
          :disabled="isBusyDisabled()"
          @activate="clearContractFilter"
        >
          {{ t('chip_action_clear', '清除') }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="vm.filters.quickFilters.overflow.length"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @activate="toggleMoreContractFilters"
        >
          {{
            showMoreContractFilters
              ? t('chip_more_filters_collapse', '收起更多筛选')
              : `${t('chip_more_filters_expand', '更多筛选')} (${vm.filters.quickFilters.overflow.length})`
          }}
        </CollectionFilterChip>
      </div>
      <div v-if="showMoreContractFilters && vm.filters.quickFilters.overflow.length" class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.quickFilters.overflow"
          :key="`contract-filter-overflow-${chip.key}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeContractFilterKey === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applyContractFilter(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
      </div>
    </section>
    <section v-if="showStandaloneSavedFilters" class="contract-block" :style="getSectionStyle('saved_filters')">
      <p class="contract-label">{{ t('label.saved_filters', '已保存筛选') }}</p>
      <div class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.savedFilters.primary"
          :key="`saved-filter-${chip.key}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeSavedFilterKey === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applySavedFilter(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="activeSavedFilterKey"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @activate="clearSavedFilter"
        >
          {{ t('chip_action_clear', '清除') }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="vm.filters.savedFilters.overflow.length"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @activate="toggleMoreSavedFilters"
        >
          {{
            showMoreSavedFilters
              ? t('chip_more_filters_collapse', '收起更多筛选')
              : `${t('chip_more_filters_expand', '更多筛选')} (${vm.filters.savedFilters.overflow.length})`
          }}
        </CollectionFilterChip>
      </div>
      <div v-if="showMoreSavedFilters && vm.filters.savedFilters.overflow.length" class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.savedFilters.overflow"
          :key="`saved-filter-overflow-${chip.key}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeSavedFilterKey === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applySavedFilter(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
      </div>
    </section>
    <section v-if="showStandaloneGroupView" class="contract-block" :style="getSectionStyle('group_view')">
      <p class="contract-label">{{ t('label.group_view', '分组查看') }}</p>
      <div class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.groupBy.primary"
          :key="`group-by-${chip.field}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeGroupByField === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applyGroupBy(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="activeGroupByField"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @activate="clearGroupBy"
        >
          {{ t('chip_action_clear', '清除') }}
        </CollectionFilterChip>
        <CollectionFilterChip
          v-if="vm.filters.groupBy.overflow.length"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @activate="toggleMoreGroupBy"
        >
          {{
            showMoreGroupBy
              ? t('chip_more_group_collapse', '收起更多分组')
              : `${t('chip_more_group_expand', '更多分组')} (${vm.filters.groupBy.overflow.length})`
          }}
        </CollectionFilterChip>
      </div>
      <div v-if="showMoreGroupBy && vm.filters.groupBy.overflow.length" class="contract-chips">
        <CollectionFilterChip
          v-for="chip in vm.filters.groupBy.overflow"
          :key="`group-by-overflow-${chip.field}`"
          class="contract-chip"
          :filter-key="chip.key"
          :active="activeGroupByField === chip.key"
          :disabled="isBusyDisabled()"
          @activate="applyGroupBy(chip.key)"
        >
          {{ chip.label }}
        </CollectionFilterChip>
      </div>
    </section>
    <GroupSummaryBar
      v-if="isSectionVisible('group_summary', { defaultEnabled: pageSectionEnabled('group_summary', false), tag: 'section', vmVisible: vm.sections.groupSummary && Boolean(vm.groupSummary?.visible) })"
      :style="getSectionStyle('group_summary')"
      :items="vm.groupSummary?.items || []"
      :group-by-label="activeGroupByLabel"
      :active-key="activeGroupSummaryKey"
      :window-offset="groupWindowOffset"
      :window-count="groupWindowCount"
      :window-total="groupWindowTotal ?? undefined"
      :window-start="groupWindowStart ?? undefined"
      :window-end="groupWindowEnd ?? undefined"
      :can-prev-window="groupWindowPrevOffset !== null"
      :can-next-window="groupWindowNextOffset !== null"
      :on-pick="handleGroupSummaryPick"
      :on-clear="clearGroupSummaryDrilldown"
      :on-prev-window="handleGroupWindowPrev"
      :on-next-window="handleGroupWindowNext"
    />
    <section v-if="isSectionVisible('quick_actions', { defaultEnabled: pageSectionEnabled('quick_actions', false), tag: 'section', vmVisible: vm.sections.quickActions && Boolean(vm.actions.primary.length || vm.actions.overflowGroups.length) })" class="contract-block" :style="getSectionStyle('quick_actions')">
      <p class="contract-label">{{ t('label.quick_actions', '快捷操作') }}</p>
      <div class="contract-chips">
        <ScButton v-for="btn in vm.actions.primary"
          :key="`contract-action-${btn.key}`"
          variant="secondary" size="small" type="button"
          :disabled="isContractActionDisabled({ enabled: btn.enabled })"
          :title="btn.hint"
          @click="runContractAction(btn)"
        >
          {{ btn.label }}
        </ScButton>
        <ScButton
          v-if="vm.actions.overflowGroups.length"
          class="contract-chip ghost"
          :disabled="isBusyDisabled()"
          @click="toggleMoreContractActions"
        >
          {{
            showMoreContractActions
              ? t('chip_more_actions_collapse', '收起更多操作')
              : `${t('chip_more_actions_expand', '更多操作')} (${vm.actions.overflowGroups.length})`
          }}
        </ScButton>
      </div>
      <div v-if="showMoreContractActions && vm.actions.overflowGroups.length" class="contract-groups">
        <section
          v-for="group in vm.actions.overflowGroups"
          :key="`contract-group-${group.key}`"
          class="contract-group"
        >
          <p class="contract-group-label">{{ group.label }}</p>
          <div class="contract-chips">
            <ScButton v-for="btn in group.actions"
              :key="`contract-group-action-${group.key}-${btn.key}`"
              variant="secondary" size="small" type="button"
              :disabled="isContractActionDisabled({ enabled: btn.enabled })"
              :title="btn.hint"
              @click="runContractAction(btn)"
            >
              {{ btn.label }}
            </ScButton>
          </div>
        </section>
      </div>
    </section>
    <section v-if="vm.content.kind === 'kanban' && hasLedgerOverviewStrip && (vm.content.kanban?.overviewItems || []).length" class="ledger-overview-strip">
      <ScCard v-for="item in vm.content.kanban?.overviewItems || []" :key="item.key" class="ledger-overview-card" :class="`tone-${item.tone}`" appearance="metric">
        <p class="ledger-overview-label">{{ item.label }}</p>
        <p class="ledger-overview-value">{{ item.value }}</p>
      </ScCard>
    </section>
    <KanbanPage
      v-if="vm.content.kind === 'kanban'"
      :title="vm.page.title"
      :status="vm.page.status"
      :loading="isUiBusy"
      :error-message="vm.page.errorMessage"
      :trace-id="vm.page.traceId"
      :error="pageError"
      :records="records"
      :fields="kanbanFields"
      :primary-fields="kanbanPrimaryFields"
      :secondary-fields="kanbanSecondaryFields"
      :status-fields="kanbanStatusFields"
      :field-labels="kanbanFieldLabels"
      :field-selections="kanbanFieldSelections"
      :column-options="listColumnOptions"
      :status-field="listProfile?.status_field || ''"
      :title-field="kanbanTitleField"
      :subtitle="vm.page.subtitle"
      :status-label="vm.page.statusLabel"
      :scene-key="vm.page.sceneKey"
      :page-mode="vm.page.pageMode"
      :list-total-count="listTotalCount"
      :list-offset="listOffset"
      :list-limit="contractLimit"
      :on-reload="reload"
      :on-card-click="handleCollectionRowClick"
      :on-page-change="handleListPageChange"
      :presentation-semantic="collectionPresentation.semantic" :group-field="collectionPresentation.groupField"
    >
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          :loading="isUiBusy"
          :total-count="listTotalCount"
          :show-view-switch="showViewSwitch"
          :view-label="toolbarUiLabel('view_switch', '视图')"
          :view-modes="vm.page.availableViewModes"
          :current-view-mode="vm.page.viewMode"
          :view-mode-labels="toolbarViewModeLabels"
          :search-value="toolbarSearchDraft"
          :search-placeholder="toolbarUiLabel('search_placeholder', '搜索关键字')"
          :clear-label="t('chip_action_clear', '清除')"
          :show-filter="showToolbarFilter"
          :filter-label="toolbarUiLabel('filters', '筛选')"
          :filter-primary="vm.filters.quickFilters.primary"
          :filter-overflow="vm.filters.quickFilters.overflow"
          :active-filter-key="activeContractFilterKey"
          :show-saved-filter="showToolbarSavedFilter"
          :saved-filter-label="toolbarUiLabel('saved_filters', '收藏夹')"
          :saved-filter-primary="vm.filters.savedFilters.primary"
          :saved-filter-overflow="vm.filters.savedFilters.overflow"
          :active-saved-filter-key="activeSavedFilterKey"
          :sort-label="toolbarUiLabel('sort', '排序')"
          :sort-options="displaySortOptions"
          :sort-value="sortValue"
          :show-group="showToolbarGroup"
          :group-label="toolbarUiLabel('group_by', '分组方式')"
          :group-primary="vm.filters.groupBy.primary"
          :group-overflow="vm.filters.groupBy.overflow"
          :custom-filter-enabled="customSearchCapabilities.filterEnabled"
          :custom-filter-label="customSearchCapabilities.filterLabel"
          :custom-filter-fields="customFilterFields"
          :custom-group-enabled="customSearchCapabilities.groupEnabled"
          :custom-group-label="customSearchCapabilities.groupLabel"
          :custom-group-fields="customGroupByChips"
          :favorite-save-enabled="customSearchCapabilities.favoriteSaveEnabled"
          :favorite-save-visible="customSearchCapabilities.favoriteSaveVisible"
          :favorite-shared-enabled="customSearchCapabilities.favoriteSharedEnabled"
          :favorite-disabled-reason="customSearchCapabilities.favoriteDisabledReason"
          :favorite-save-label="customSearchCapabilities.favoriteLabel"
          :active-custom-filter-label="activeCustomFilterLabel"
          :active-group-label="activeGroupByDisplayLabel || activeGroupByLabel"
          :active-group-key="toolbarActiveGroupKey"
          :can-create-record="false"
          :create-label="toolbarUiLabel('create', '新建')"
          :ui-labels="toolbarUiLabels"
          @switch-view="switchViewMode"
          @search-composition-start="onToolbarSearchCompositionStart"
          @search-composition-end="onToolbarSearchCompositionEnd"
          @search-input="onToolbarSearchInput"
          @search-submit="submitToolbarSearch"
          @clear-search="clearToolbarSearch"
          @filter="applyContractFilter"
          @clear-filter="clearContractFilter"
          @saved-filter="applySavedFilter"
          @clear-saved-filter="clearSavedFilter"
          @sort="handleSort"
          @group="applyGroupBy"
          @custom-group="applyCustomGroupBy"
          @clear-group="clearGroupBy"
          @custom-filter="applyCustomFilter"
          @clear-custom-filter="clearCustomFilter"
          :submit-favorite="handleSaveFavorite"
          :delete-favorite="handleDeleteFavorite"
          :favorite-context-key="String(actionId)"
          @create="openCreateRecord"
        />
      </template>
    </KanbanPage>
    <ListPage
      v-else-if="vm.content.kind === 'list'"
      class="action-list-surface"
      :title="vm.page.title"
      :model="model"
      :status="vm.page.status"
      :loading="isUiBusy"
      :error-message="vm.page.errorMessage"
      :trace-id="vm.page.traceId"
      :error="pageError"
      :columns="columns"
      :records="records"
      :list-total-count="listTotalCount"
      :list-offset="listOffset"
      :list-limit="contractLimit"
      :list-aggregates="listAggregates"
      :column-labels="contractColumnLabels"
      :column-options="listColumnOptions"
      :column-visibility="listColumnVisibility"
      :column-order="listColumnOrder"
      :column-widths="listColumnWidths"
      :column-save-status="listColumnSaveStatus"
      :sort-label="sortLabel"
      :sort-options="displaySortOptions"
      :sort-value="sortValue"
      :filter-value="filterValue"
      :status-label="vm.page.statusLabel"
      :search-term="searchTerm"
      :subtitle="vm.page.subtitle"
      :scene-key="vm.page.sceneKey"
      :enable-summary-strip="pageSectionEnabled('summary_strip', false)"
      :enable-grouped-rows="listGroupedRowsEnabled"
      :summary-items="vm.content.list?.summaryItems || []"
      :selected-ids="selectedIds"
      :selection-enabled="selectionEnabled"
      :selection-actions="selectionActions"
      :batch-message="batchMessage"
      :list-profile="listProfile"
      :contract-page-type="contractPageType"
      :ui-labels="toolbarUiLabels"
      :show-plain-search="!showTopActionToolbar"
      :has-active-conditions="toolbarActiveConditionCount > 0"
      :on-clear-conditions="clearAllListConditions"
      :grouped-rows="currentPageGroupedRows"
      :group-window-offset="groupWindowOffset"
      :group-window-count="groupWindowCount"
      :group-window-total="groupWindowTotal ?? undefined"
      :group-window-start="groupWindowStart ?? undefined"
      :group-window-end="groupWindowEnd ?? undefined"
      :can-group-window-prev="groupWindowPrevOffset !== null"
      :can-group-window-next="groupWindowNextOffset !== null"
      :on-group-window-prev="handleGroupWindowPrev"
      :on-group-window-next="handleGroupWindowNext"
      :can-create-record="canCreateRecord"
      :create-label="toolbarUiLabel('create', '新建')"
      :on-open-group="handleOpenGroupedRows"
      :group-sample-limit="groupSampleLimit"
      :on-group-sample-limit-change="handleGroupSampleLimitChange"
      :group-sort="groupSort"
      :on-group-sort-change="handleGroupSortChange"
      :collapsed-group-keys="collapsedGroupKeys"
      :on-group-collapsed-change="handleGroupCollapsedChange"
      :on-group-page-change="handleGroupedRowsPageChange"
      :on-reload="reload"
      :on-search="handleSearch"
      :on-sort="handleSort"
      :on-filter="handleFilter"
      :on-toggle-selection="handleToggleSelection"
      :on-toggle-selection-all="handleToggleSelectionAll"
      :on-run-selection-action="handleSelectionAction"
      :on-clear-selection="clearSelection"
      :on-toggle-record-favorite="handleToggleRecordFavorite"
      :on-row-click="handleCollectionRowClick"
      :on-page-change="handleListPageChange"
      :on-page-limit-change="handleListPageLimitChange"
      :page-size-options="listPageSizeOptions"
      :page-size-range="listPageSizeRange"
      :on-create="openCreateRecord"
      @column-visibility-change="handleListColumnVisibilityChange"
      @column-order-change="handleListColumnOrderChange"
      @column-widths-change="handleListColumnWidthsChange"
      @column-preferences-reset="handleListColumnPreferencesReset"
    >
      <template #leading>
        <ScLinkButton v-if="standardListOperationsInCard && contextReturnHref" :href="contextReturnHref" variant="ghost">{{ contextReturnLabel }}</ScLinkButton>
        <ScButton v-if="canCreateRecord" variant="primary" size="small" type="button" @click="openCreateRecord"><ScIcon name="plus" :size="16" />{{ toolbarUiLabel('create', '新建') }}</ScButton>
        <ScButton
          v-for="action in collectionToolbarActions"
          :key="`collection-toolbar-${action.key}`"
          :data-page-action="`collection-toolbar-${action.key}`"
          variant="secondary"
          size="small"
          type="button"
          :disabled="isUiBusy || !action.enabled"
          :title="action.hint || undefined"
          @click="runContractAction(action)"
        >{{ action.label }}</ScButton>
        <ScButton
          v-for="action in collectionActions"
          :key="`collection-${action.action}`"
          :data-page-action="`collection-${action.action}`"
          variant="secondary"
          size="small"
          type="button"
          :disabled="isUiBusy || !action.enabled"
          :title="action.hint || undefined"
          @click="handleCollectionAction(action.key)"
        >{{ action.label }}</ScButton>
        <ScButton data-page-action="reload" variant="secondary" size="small" type="button" :disabled="isUiBusy" @click="reload"><ScIcon name="refresh" :size="16" />{{ toolbarUiLabel('refresh', '刷新') }}</ScButton>
        <ScButton v-for="action in vm.header.actions" :key="`header-${action.key}`" variant="ghost" size="small" type="button" @click="executeHeaderAction(action.key)">{{ action.label || action.key }}</ScButton>
      </template>
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          :loading="isUiBusy"
          :total-count="listTotalCount"
          :show-view-switch="showViewSwitch"
          :view-label="toolbarUiLabel('view_switch', '视图')"
          :view-modes="vm.page.availableViewModes"
          :current-view-mode="vm.page.viewMode"
          :view-mode-labels="toolbarViewModeLabels"
          :search-value="toolbarSearchDraft"
          :search-placeholder="toolbarUiLabel('search_placeholder', '搜索关键字')"
          :clear-label="t('chip_action_clear', '清除')"
          :show-filter="showToolbarFilter"
          :filter-label="toolbarUiLabel('filters', '筛选')"
          :filter-primary="vm.filters.quickFilters.primary"
          :filter-overflow="vm.filters.quickFilters.overflow"
          :active-filter-key="activeContractFilterKey"
          :show-saved-filter="showToolbarSavedFilter"
          :saved-filter-label="toolbarUiLabel('saved_filters', '收藏夹')"
          :saved-filter-primary="vm.filters.savedFilters.primary"
          :saved-filter-overflow="vm.filters.savedFilters.overflow"
          :active-saved-filter-key="activeSavedFilterKey"
          :sort-label="toolbarUiLabel('sort', '排序')"
          :sort-options="displaySortOptions"
          :sort-value="sortValue"
          :show-group="showToolbarGroup"
          :group-label="toolbarUiLabel('group_by', '分组方式')"
          :group-primary="vm.filters.groupBy.primary"
          :group-overflow="vm.filters.groupBy.overflow"
          :custom-filter-enabled="customSearchCapabilities.filterEnabled"
          :custom-filter-label="customSearchCapabilities.filterLabel"
          :custom-filter-fields="customFilterFields"
          :custom-group-enabled="customSearchCapabilities.groupEnabled"
          :custom-group-label="customSearchCapabilities.groupLabel"
          :custom-group-fields="customGroupByChips"
          :favorite-save-enabled="customSearchCapabilities.favoriteSaveEnabled"
          :favorite-save-visible="customSearchCapabilities.favoriteSaveVisible"
          :favorite-shared-enabled="customSearchCapabilities.favoriteSharedEnabled"
          :favorite-disabled-reason="customSearchCapabilities.favoriteDisabledReason"
          :favorite-save-label="customSearchCapabilities.favoriteLabel"
          :active-custom-filter-label="activeCustomFilterLabel"
          :active-group-label="activeGroupByDisplayLabel || activeGroupByLabel"
          :active-group-key="toolbarActiveGroupKey"
          :can-create-record="false"
          :create-label="toolbarUiLabel('create', '新建')"
          :active-condition-count="toolbarActiveConditionCount"
          :ui-labels="toolbarUiLabels"
          @switch-view="switchViewMode"
          @search-composition-start="onToolbarSearchCompositionStart"
          @search-composition-end="onToolbarSearchCompositionEnd"
          @search-input="onToolbarSearchInput"
          @search-submit="submitToolbarSearch"
          @clear-search="clearToolbarSearch"
          @filter="applyContractFilter"
          @clear-filter="clearContractFilter"
          @saved-filter="applySavedFilter"
          @clear-saved-filter="clearSavedFilter"
          @sort="handleSort"
          @group="applyGroupBy"
          @custom-group="applyCustomGroupBy"
          @clear-group="clearGroupBy"
          @custom-filter="applyCustomFilter"
          @clear-custom-filter="clearCustomFilter"
          @clear-all="clearAllListConditions"
          :submit-favorite="handleSaveFavorite"
          :delete-favorite="handleDeleteFavorite"
          :favorite-context-key="String(actionId)"
          @create="openCreateRecord"
        />
      </template>
    </ListPage>
    <CalendarPage
      v-else-if="viewMode === 'calendar'"
      :title="vm.page.title"
      :loading="isUiBusy"
      :model="calendarSurfaceModel"
      :labels="{
        eyebrow: t('calendar_surface_eyebrow', '原生日历视图'),
        previous: t('calendar_surface_previous', '上一月'),
        today: t('calendar_surface_today', '本月'),
        next: t('calendar_surface_next', '下一月'),
        loading: t('calendar_surface_loading', '正在加载日历记录...'),
        unavailable: t('calendar_surface_unavailable', '日历视图契约不可用'),
        emptyTitle: t('calendar_surface_empty_title', '暂无日历记录'),
        emptyHint: t('calendar_surface_empty_hint', '当前筛选范围内没有可显示的数据。'),
        invalidDates: t('calendar_surface_invalid_dates', '有日期缺失的记录已跳过：'),
      }"
      @open-record="handleCollectionRowClick"
    >
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          :loading="isUiBusy"
          :total-count="listTotalCount"
          :show-view-switch="showViewSwitch"
          :view-label="toolbarUiLabel('view_switch', '视图')"
          :view-modes="vm.page.availableViewModes"
          :current-view-mode="vm.page.viewMode"
          :view-mode-labels="toolbarViewModeLabels"
          :search-value="toolbarSearchDraft"
          :search-placeholder="toolbarUiLabel('search_placeholder', '搜索关键字')"
          :clear-label="t('chip_action_clear', '清除')"
          :show-filter="showToolbarFilter"
          :filter-label="toolbarUiLabel('filters', '筛选')"
          :filter-primary="vm.filters.quickFilters.primary"
          :filter-overflow="vm.filters.quickFilters.overflow"
          :active-filter-key="activeContractFilterKey"
          :show-saved-filter="showToolbarSavedFilter"
          :saved-filter-label="toolbarUiLabel('saved_filters', '收藏夹')"
          :saved-filter-primary="vm.filters.savedFilters.primary"
          :saved-filter-overflow="vm.filters.savedFilters.overflow"
          :active-saved-filter-key="activeSavedFilterKey"
          :sort-label="toolbarUiLabel('sort', '排序')"
          :sort-options="displaySortOptions"
          :sort-value="sortValue"
          :show-group="showToolbarGroup"
          :group-label="toolbarUiLabel('group_by', '分组方式')"
          :group-primary="vm.filters.groupBy.primary"
          :group-overflow="vm.filters.groupBy.overflow"
          :custom-filter-enabled="customSearchCapabilities.filterEnabled"
          :custom-filter-label="customSearchCapabilities.filterLabel"
          :custom-filter-fields="customFilterFields"
          :custom-group-enabled="customSearchCapabilities.groupEnabled"
          :custom-group-label="customSearchCapabilities.groupLabel"
          :custom-group-fields="customGroupByChips"
          :favorite-save-enabled="false"
          :submit-favorite="handleSaveFavorite"
          :delete-favorite="handleDeleteFavorite"
          :favorite-context-key="String(actionId)"
          :favorite-save-label="customSearchCapabilities.favoriteLabel"
          :active-custom-filter-label="activeCustomFilterLabel"
          :active-group-label="activeGroupByDisplayLabel || activeGroupByLabel"
          :active-group-key="toolbarActiveGroupKey"
          :can-create-record="false"
          :create-label="toolbarUiLabel('create', '新建')"
          :active-condition-count="toolbarActiveConditionCount"
          :ui-labels="toolbarUiLabels"
          @switch-view="switchViewMode"
          @search-composition-start="onToolbarSearchCompositionStart"
          @search-composition-end="onToolbarSearchCompositionEnd"
          @search-input="onToolbarSearchInput"
          @search-submit="submitToolbarSearch"
          @clear-search="clearToolbarSearch"
          @filter="applyContractFilter"
          @clear-filter="clearContractFilter"
          @saved-filter="applySavedFilter"
          @clear-saved-filter="clearSavedFilter"
          @sort="handleSort"
          @group="applyGroupBy"
          @custom-group="applyCustomGroupBy"
          @clear-group="clearGroupBy"
          @custom-filter="applyCustomFilter"
          @clear-custom-filter="clearCustomFilter"
          @clear-all="clearAllListConditions"
        />
      </template>
    </CalendarPage>
    <ActivityPage
      v-else-if="viewMode === 'activity'"
      :title="vm.page.title"
      :loading="isUiBusy"
      :model="activitySurfaceModel"
      :labels="{
        eyebrow: t('activity_surface_eyebrow', '原生活动视图'),
        countSuffix: t('activity_surface_count_suffix', '条'),
        loading: t('activity_surface_loading', '正在加载活动记录...'),
        unavailable: t('activity_surface_unavailable', '活动视图契约不可用'),
        record: t('activity_surface_record', '记录'),
        emptyTitle: t('activity_surface_empty_title', '暂无活动记录'),
        emptyHint: t('activity_surface_empty_hint', '当前筛选范围内没有可显示的数据。'),
      }"
      @open-record="handleCollectionRowClick"
    >
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          :loading="isUiBusy"
          :total-count="listTotalCount"
          :show-view-switch="showViewSwitch"
          :view-label="toolbarUiLabel('view_switch', '视图')"
          :view-modes="vm.page.availableViewModes"
          :current-view-mode="vm.page.viewMode"
          :view-mode-labels="toolbarViewModeLabels"
          :search-value="toolbarSearchDraft"
          :search-placeholder="toolbarUiLabel('search_placeholder', '搜索关键字')"
          :clear-label="t('chip_action_clear', '清除')"
          :show-filter="showToolbarFilter"
          :filter-label="toolbarUiLabel('filters', '筛选')"
          :filter-primary="vm.filters.quickFilters.primary"
          :filter-overflow="vm.filters.quickFilters.overflow"
          :active-filter-key="activeContractFilterKey"
          :show-saved-filter="showToolbarSavedFilter"
          :saved-filter-label="toolbarUiLabel('saved_filters', '收藏夹')"
          :saved-filter-primary="vm.filters.savedFilters.primary"
          :saved-filter-overflow="vm.filters.savedFilters.overflow"
          :active-saved-filter-key="activeSavedFilterKey"
          :sort-label="toolbarUiLabel('sort', '排序')"
          :sort-options="displaySortOptions"
          :sort-value="sortValue"
          :show-group="showToolbarGroup"
          :group-label="toolbarUiLabel('group_by', '分组方式')"
          :group-primary="vm.filters.groupBy.primary"
          :group-overflow="vm.filters.groupBy.overflow"
          :custom-filter-enabled="customSearchCapabilities.filterEnabled"
          :custom-filter-label="customSearchCapabilities.filterLabel"
          :custom-filter-fields="customFilterFields"
          :custom-group-enabled="customSearchCapabilities.groupEnabled"
          :custom-group-label="customSearchCapabilities.groupLabel"
          :custom-group-fields="customGroupByChips"
          :favorite-save-enabled="false"
          :submit-favorite="handleSaveFavorite"
          :delete-favorite="handleDeleteFavorite"
          :favorite-context-key="String(actionId)"
          :favorite-save-label="customSearchCapabilities.favoriteLabel"
          :active-custom-filter-label="activeCustomFilterLabel"
          :active-group-label="activeGroupByDisplayLabel || activeGroupByLabel"
          :active-group-key="toolbarActiveGroupKey"
          :can-create-record="false"
          :create-label="toolbarUiLabel('create', '新建')"
          :active-condition-count="toolbarActiveConditionCount"
          :ui-labels="toolbarUiLabels"
          @switch-view="switchViewMode"
          @search-composition-start="onToolbarSearchCompositionStart"
          @search-composition-end="onToolbarSearchCompositionEnd"
          @search-input="onToolbarSearchInput"
          @search-submit="submitToolbarSearch"
          @clear-search="clearToolbarSearch"
          @filter="applyContractFilter"
          @clear-filter="clearContractFilter"
          @saved-filter="applySavedFilter"
          @clear-saved-filter="clearSavedFilter"
          @sort="handleSort"
          @group="applyGroupBy"
          @custom-group="applyCustomGroupBy"
          @clear-group="clearGroupBy"
          @custom-filter="applyCustomFilter"
          @clear-custom-filter="clearCustomFilter"
          @clear-all="clearAllListConditions"
        />
      </template>
    </ActivityPage>
    <AnalysisPage
      v-else-if="viewMode === 'pivot' || viewMode === 'graph'"
      :title="vm.page.title"
      :model="analysisSurfaceModel"
      :labels="{
        pivotEyebrow: t('analysis_pivot_eyebrow', '原生透视分析'),
        graphEyebrow: t('analysis_graph_eyebrow', '原生图表分析'),
        groupSuffix: t('analysis_group_suffix', '个分组'),
        unavailable: t('analysis_unavailable', '分析视图契约不可用'),
        emptyTitle: t('analysis_empty_title', '暂无分析数据'),
        emptyHint: t('analysis_empty_hint', '当前筛选范围内没有可汇总的数据。'),
      }"
    >
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          :loading="isUiBusy"
          :total-count="listTotalCount"
          :show-view-switch="showViewSwitch"
          :view-label="toolbarUiLabel('view_switch', '视图')"
          :view-modes="vm.page.availableViewModes"
          :current-view-mode="vm.page.viewMode"
          :view-mode-labels="toolbarViewModeLabels"
          :search-value="toolbarSearchDraft"
          :search-placeholder="toolbarUiLabel('search_placeholder', '搜索关键字')"
          :clear-label="t('chip_action_clear', '清除')"
          :show-filter="false"
          :filter-label="toolbarUiLabel('filters', '筛选')"
          :filter-primary="[]"
          :filter-overflow="[]"
          :show-saved-filter="false"
          :saved-filter-label="toolbarUiLabel('saved_filters', '收藏夹')"
          :saved-filter-primary="[]"
          :saved-filter-overflow="[]"
          :sort-label="toolbarUiLabel('sort', '排序')"
          :sort-options="[]"
          :show-group="false"
          :group-label="toolbarUiLabel('group_by', '分组方式')"
          :group-primary="[]"
          :group-overflow="[]"
          :custom-filter-enabled="false"
          :custom-filter-fields="[]"
          :active-filter-key="''"
          :active-saved-filter-key="''"
          :sort-value="''"
          :custom-filter-label="toolbarUiLabel('custom_filter', '自定义筛选')"
          :custom-group-label="toolbarUiLabel('custom_group', '自定义分组')"
          :favorite-save-label="toolbarUiLabel('favorite_save', '收藏')"
          :active-custom-filter-label="''"
          :active-group-label="''"
          :active-group-key="''"
          :can-create-record="false"
          :create-label="toolbarUiLabel('create', '新建')"
          :custom-group-enabled="false"
          :custom-group-fields="[]"
          :favorite-save-enabled="false"
          :submit-favorite="handleSaveFavorite"
          :delete-favorite="handleDeleteFavorite"
          :favorite-context-key="String(actionId)"
          :active-condition-count="0"
          :ui-labels="toolbarUiLabels"
          @switch-view="switchViewMode"
          @search-composition-start="onToolbarSearchCompositionStart"
          @search-composition-end="onToolbarSearchCompositionEnd"
          @search-input="onToolbarSearchInput"
          @search-submit="submitToolbarSearch"
          @clear-search="clearToolbarSearch"
        />
      </template>
    </AnalysisPage>
    <section v-else-if="isSectionVisible('advanced_view', { defaultEnabled: pageSectionEnabled('advanced_view', true), tag: 'section' })" class="advanced-view" :style="getSectionStyle('advanced_view')">
      <header class="advanced-view-head">
        <h3>{{ vm.content.advanced?.title }}</h3>
        <p>{{ vm.content.advanced?.hint }}</p>
      </header>
      <div class="advanced-contract">
        <p class="contract-label">{{ t('label.contract_summary', '配置摘要') }}</p>
        <p>view_type={{ contractViewType || '-' }} · mode={{ vm.page.viewMode || '-' }} · records={{ records.length }}</p>
      </div>
      <div v-if="vm.content.advanced?.rows.length" class="advanced-list">
        <article v-for="row in vm.content.advanced?.rows || []" :key="row.key" class="advanced-item">
          <p class="advanced-item-title">{{ row.title }}</p>
          <p class="advanced-item-meta">{{ row.meta }}</p>
        </article>
      </div>
      <section v-else class="empty-next">
        <p class="empty-next-title">{{ vm.empty?.title || vm.focus.title }}</p>
        <p class="empty-next-hint">{{ vm.content.advanced?.hint }}</p>
      </section>
    </section>
    <section v-if="showGlobalEmptyNext" class="empty-next" :style="getSectionStyle('empty_next')">
      <p class="empty-next-title">{{ vm.empty.title }}</p>
      <p class="empty-next-hint">{{ vm.empty.hint }}</p>
      <p class="empty-next-reason">{{ vm.empty.reason }}</p>
      <div class="focus-actions">
        <ScButton variant="primary" size="small" type="button" @click="openFocusAction(vm.empty.primaryAction)">{{ vm.empty.primaryAction.label }}</ScButton>
        <ScButton
          v-if="vm.empty.secondaryAction"
          variant="ghost"
          size="small"
          type="button"
          @click="openFocusAction(vm.empty.secondaryAction)"
        >
          {{ vm.empty.secondaryAction.label }}
        </ScButton>
      </div>
    </section>
    <DevContextPanel
      :visible="isSectionVisible('dev_context', { defaultEnabled: pageSectionEnabled('dev_context', true), tag: 'div', vmVisible: vm.sections.hud && Boolean(vm.hud?.visible) })"
      :style="getSectionStyle('dev_context')"
      :title="vm.hud?.title || 'View Context'"
      :entries="vm.hud?.entries || []"
    />
    <ScDialog
      :open="businessCategoryCreatePickerVisible"
      title="选择办理类型"
      :description="actionMetaName || vm.page.title || '新建业务'"
      panel-class="business-category-picker"
      @close="closeBusinessCategoryCreatePicker"
    >
      <div class="business-category-picker-list" data-semantic-component="BusinessCategoryPickerOptions">
        <ScButton
          v-for="(option, optionIndex) in businessCategoryCreateOptions"
          :key="option.code"
          class="business-category-picker-option"
          appearance="menu-item"
          type="button"
          :data-dialog-primary="optionIndex === 0 ? '' : undefined"
          variant="secondary"
          @click="openCreateRecordWithBusinessCategory(option.code)"
        >
          <span>{{ option.label }}</span>
        </ScButton>
      </div>
    </ScDialog>
    </template>
    </ActionSurfaceRendererHost>
    </component>
    <IntentConfirmationDialog ref="batchConfirmationRef" />
    <NativeImportWizard ref="importWizardRef" />
  </ScPage>
</template>
<script setup lang="ts">
import { shouldHydrateSceneContent } from '../app/sceneEntryContract';
import { collectColumnSelections } from '../app/presentation/collectionStatusPresentation';
import { listColumnVisibilityBlockReason } from '../pages/listPage/listColumnVisibility';
import { FIELD_VALUE_FALSE_TEXT, FIELD_VALUE_TRUE_TEXT } from '../utils/fieldSemantics.ts';
import { computed, inject, onActivated, onBeforeUnmount, onDeactivated, onErrorCaptured, onMounted, ref, watch, type Ref } from 'vue';
import { logger } from '../utils/logger';
import { applyBusinessListGroup, clearBusinessListGroup, clearBusinessListQueryState, countBusinessListConditions } from '../app/runtime/businessListQueryRuntime';
import {
  buildActionViewFieldFilter,
  parseActionViewFieldFilter,
  sameActionViewFieldFilter,
  serializeActionViewFieldFilter,
  type ActionViewFieldFilter,
  type ActionViewFieldFilterPayload,
} from '../app/runtime/actionViewFieldFilterRuntime';
import { useRoute, useRouter } from 'vue-router';
import type { ContractV2NormalizedStore } from '../app/contracts/v2';
import ScButton from '../components/design-system/ScButton.vue';
import ScLinkButton from '../components/design-system/ScLinkButton.vue';
import ScCard from '../components/design-system/ScCard.vue';
import ScDialog from '../components/design-system/ScDialog.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import ScPage from '../components/design-system/ScPage.vue';
import IntentConfirmationDialog from '../components/business/IntentConfirmationDialog.vue';
import NativeImportWizard from '../components/business/NativeImportWizard.vue';
import ProductPageHeader from '../components/product-page-header/ProductPageHeader.vue';
import CollectionPattern from '../components/product-page-patterns/CollectionPattern.vue';
import CollectionFilterChip from '../components/product-list/CollectionFilterChip.vue';
import ProductLoadingSkeleton from '../components/product-list/ProductLoadingSkeleton.vue';
import DashboardPattern from '../components/product-page-patterns/DashboardPattern.vue';
import { contractContentLayoutMode, resolveContentLayoutMode } from '../components/design-system/pageWidth';
import {
  consumerComponentTrace,
  consumerErrorDefect,
  consumerDefectFromError,
  type ContractConsumerDefectRef,
} from '../app/contract/contractGap';
import { getUserViewPreference, setUserViewPreference, type ListColumnPreference } from '../api/preferences';
import { readStoredListPreference, projectStoredListPreference } from '../app/runtime/listPreferenceProjection';
import { resolveListColumnPreferenceScope } from '../app/runtime/listPreferenceScope';
import { createScopedPreferenceRuntime, enqueuePreferenceWrite } from '../app/runtime/scopedPreferenceRuntime';
import { currentContextEpoch } from '../app/contextEpoch';
import { executeButton } from '../api/executeButton';
import { trackUsageEvent } from '../api/usage';
import { resolveAction } from '../app/resolvers/actionResolver';
import { resolveMenuAction } from '../app/resolvers/menuResolver';
import { loadActionContractStore } from '../api/contract';
import { config } from '../config';
import { intentRequest } from '../api/intents';
import { useSessionStore } from '../stores/session';
import ListPage from '../pages/ListPage.vue';
import KanbanPage from '../pages/KanbanPage.vue';
import CalendarPage from '../pages/CalendarPage.vue';
import { resolveCalendarSurfaceModel } from '../app/contracts/actionViewCalendarContract';
import ActivityPage from '../pages/ActivityPage.vue';
import { resolveActivitySurfaceModel } from '../app/contracts/actionViewActivityContract';
import AnalysisPage from '../pages/AnalysisPage.vue';
import { resolveAnalysisSurfaceModel } from '../app/contracts/actionViewAnalysisContract';
import StatusPanel from '../components/StatusPanel.vue';
import DevContextPanel from '../components/DevContextPanel.vue';
import GroupSummaryBar from '../components/GroupSummaryBar.vue';
import SceneBlocksRenderer from '../components/scene/SceneBlocksRenderer.vue';
import ActionSurfaceToolbar from '../components/action/ActionSurfaceToolbar.vue';
import ActionSurfaceRendererHost from '../components/action/ActionSurfaceRendererHost.vue';
import { useActionViewSceneComponentDriverRuntime } from '../app/action_runtime/useActionViewSceneComponentDriverRuntime';
import { deriveListStatus } from '../app/view_state';
import { isHudEnabled, isSceneBlocksDebugEnabled } from '../config/debug';
import { ErrorCodes } from '../app/error_codes';
import { evaluateCapabilityPolicy } from '../app/capabilityPolicy';
import { useStatus } from '../composables/useStatus';
import { parseContractContextRaw, resolveContractAccessPolicy, resolveContractReadRight, resolveContractViewMode } from '../app/contractActionRuntime';
import { contextOperationAllowed } from '../app/actionViewContextPolicy';
import { resolveStandardPageTypeFromStore, type StandardPageTypeDecision } from '../app/presentation/standardPageType';
import { detectObjectMethodFromActionKey, normalizeActionKind, toPositiveInt } from '../app/contractRuntime';
import { grantButtonNavigationAuthority } from '../app/buttonNavigationAuthority';
import { findActionMeta, findMenuNode } from '../app/menu';
import { getSceneByKey, type Scene, type SceneListProfile } from '../app/resolvers/sceneRegistry';
import { findSceneReadyEntry, resolveCollectionSceneReady } from '../app/resolvers/sceneReadyResolver';
import { normalizeSceneActionProtocol, type MutationContract, type ProjectionRefreshPolicy } from '../app/sceneActionProtocol';
import { executeProjectionRefresh } from '../app/projectionRefreshRuntime';
import { executeSceneMutation } from '../app/sceneMutationRuntime';
import { useActionViewActionRuntime } from '../app/action_runtime/useActionViewActionRuntime';
import { useActionViewSelectionRuntime } from '../app/action_runtime/useActionViewSelectionRuntime';
import { useActionViewSelectionActionRuntime, type ActionBatchPolicy } from '../app/action_runtime/useActionViewSelectionActionRuntime';
import { useActionViewCollectionActionRuntime } from '../app/action_runtime/useActionViewCollectionActionRuntime';
import {
  resolveDeclaredCapabilities,
  resolveDeclaredSelectionCapability,
  type CollectionCapabilities,
} from '../app/runtime/actionViewCollectionCapabilityRuntime';
import { useActionViewTriggerRuntime } from '../app/action_runtime/useActionViewTriggerRuntime';
import { useActionViewGroupedRowsRuntime } from '../app/action_runtime/useActionViewGroupedRowsRuntime';
import { useActionViewRoutePresetRuntime } from '../app/action_runtime/useActionViewRoutePresetRuntime';
import { useActionViewFilterGroupRuntime } from '../app/action_runtime/useActionViewFilterGroupRuntime';
import { useActionViewHeaderRuntime } from '../app/action_runtime/useActionViewHeaderRuntime';
import { useActionViewNavigationRuntime } from '../app/action_runtime/useActionViewNavigationRuntime';
import { useActionViewRequestContextRuntime } from '../app/action_runtime/useActionViewRequestContextRuntime';
import { useActionViewContractShapeRuntime } from '../app/action_runtime/useActionViewContractShapeRuntime';
import { useActionViewActionMetaRuntime } from '../app/action_runtime/useActionViewActionMetaRuntime';
import { useActionViewSceneIdentityRuntime } from '../app/action_runtime/useActionViewSceneIdentityRuntime';
import { useActionViewModeRuntime } from '../app/action_runtime/useActionViewModeRuntime';
import { useCollectionViewContextRuntime } from '../app/action_runtime/useCollectionViewContextRuntime';
import { useActionViewCollectionMetricRuntime } from '../app/action_runtime/useActionViewCollectionMetricRuntime';
import { useActionViewContractActionButtonRuntime } from '../app/action_runtime/useActionViewContractActionButtonRuntime';
import { useActionViewActionGroupingRuntime } from '../app/action_runtime/useActionViewActionGroupingRuntime';
import { useActionViewDisplayComputedRuntime } from '../app/action_runtime/useActionViewDisplayComputedRuntime';
import { useActionViewFilterComputedRuntime } from '../app/action_runtime/useActionViewFilterComputedRuntime';
import { useActionViewLoadLifecycleRuntime } from '../app/action_runtime/useActionViewLoadLifecycleRuntime';
import { useActionViewLoadBeginInputRuntime } from '../app/action_runtime/useActionViewLoadBeginInputRuntime';
import { useActionViewLoadBeginPhaseRuntime } from '../app/action_runtime/useActionViewLoadBeginPhaseRuntime';
import { useActionViewLoadPreflightRuntime } from '../app/action_runtime/useActionViewLoadPreflightRuntime';
import { useActionViewLoadPreflightApplyRuntime } from '../app/action_runtime/useActionViewLoadPreflightApplyRuntime';
import { useActionViewLoadPreflightApplyBoundRuntime } from '../app/action_runtime/useActionViewLoadPreflightApplyBoundRuntime';
import { useActionViewLoadPreflightInputRuntime } from '../app/action_runtime/useActionViewLoadPreflightInputRuntime';
import { useActionViewLoadPreflightPhaseRuntime } from '../app/action_runtime/useActionViewLoadPreflightPhaseRuntime';
import { useActionViewLoadRequestRuntime } from '../app/action_runtime/useActionViewLoadRequestRuntime';
import { useActionViewLoadRequestGuardRuntime } from '../app/action_runtime/useActionViewLoadRequestGuardRuntime';
import { useActionViewLoadRequestBlockedApplyRuntime } from '../app/action_runtime/useActionViewLoadRequestBlockedApplyRuntime';
import { useActionViewLoadRequestDynamicInputRuntime } from '../app/action_runtime/useActionViewLoadRequestDynamicInputRuntime';
import { useActionViewLoadRequestInputRuntime } from '../app/action_runtime/useActionViewLoadRequestInputRuntime';
import { useActionViewLoadMainPhaseRuntime } from '../app/action_runtime/useActionViewLoadMainPhaseRuntime';
import { useActionViewLoadMainPhaseInputRuntime } from '../app/action_runtime/useActionViewLoadMainPhaseInputRuntime';
import { useActionViewLoadMainBoundRuntime } from '../app/action_runtime/useActionViewLoadMainBoundRuntime';
import { useActionViewLoadBoundRuntime } from '../app/action_runtime/useActionViewLoadBoundRuntime';
import { useActionViewSectionRuntime } from '../app/action_runtime/useActionViewSectionRuntime';
import { useActionViewTemplateStateRuntime } from '../app/action_runtime/useActionViewTemplateStateRuntime';
import { useActionViewTemplateInteractionRuntime } from '../app/action_runtime/useActionViewTemplateInteractionRuntime';
import { useActionViewTextRuntime } from '../app/action_runtime/useActionViewTextRuntime';
import { useActionViewTemplateUiStateRuntime } from '../app/action_runtime/useActionViewTemplateUiStateRuntime';
import { useActionViewFilterUiStateRuntime } from '../app/action_runtime/useActionViewFilterUiStateRuntime';
import { useActionViewPageDisplayStateRuntime } from '../app/action_runtime/useActionViewPageDisplayStateRuntime';
import { buildActionPageIdentity, resolveRoutePageIdentity } from '../app/pageIdentityAdapters';
import { resolveProductPageIdentity } from '../app/pageIdentity';
import { usePublishedPageIdentity } from '../app/usePublishedPageIdentity';
import { useActionViewHudEntriesRuntime } from '../app/action_runtime/useActionViewHudEntriesRuntime';
import { useActionViewHudEntriesInputRuntime } from '../app/action_runtime/useActionViewHudEntriesInputRuntime';
import { useActionViewSurfaceIntentRuntime } from '../app/action_runtime/useActionViewSurfaceIntentRuntime';
import { useActionViewAdvancedDisplayRuntime } from '../app/action_runtime/useActionViewAdvancedDisplayRuntime';
import { useActionViewContentDisplayRuntime } from '../app/action_runtime/useActionViewContentDisplayRuntime';
import { useActionViewLoadRequestPhaseRuntime } from '../app/action_runtime/useActionViewLoadRequestPhaseRuntime';
import { useActionViewLoadCatchPhaseRuntime } from '../app/action_runtime/useActionViewLoadCatchPhaseRuntime';
import { useActionViewLoadSuccessDynamicInputRuntime } from '../app/action_runtime/useActionViewLoadSuccessDynamicInputRuntime';
import { useActionViewLoadSuccessPhaseInputRuntime } from '../app/action_runtime/useActionViewLoadSuccessPhaseInputRuntime';
import { useActionViewLoadSuccessRuntime } from '../app/action_runtime/useActionViewLoadSuccessRuntime';
import { useActionViewLoadSuccessPhaseRuntime } from '../app/action_runtime/useActionViewLoadSuccessPhaseRuntime';
import { useActionViewLoadFacadeRuntime } from '../app/action_runtime/useActionViewLoadFacadeRuntime';
import { useActionViewActionPresentationRuntime } from '../app/action_runtime/useActionViewActionPresentationRuntime';
import { settleSavedSearchSubmission, settleSavedSearchDeletion } from '../app/runtime/savedSearchSubmission';
import {
  listActionViewRecordsRaw,
  saveActionViewSearchFavorite,
  writeActionViewRecord,
} from '../app/runtime/actionViewDataRuntime';
import {
  normalizeGroupPageOffset,
  parseGroupPageOffsets,
} from '../app/runtime/actionViewGroupWindowRuntime';
import {
  mergeSceneDomain,
  readTotalFromListResult,
  resolveRequestedFields,
  uniqueFields,
} from '../app/runtime/actionViewRequestRuntime';
import { resolvePreferredActionViewMode, resolveRouteSelectionState } from '../app/runtime/actionViewContractLoadRuntime';
import { resolveActionViewPageSizeOptions, resolveActionViewPageSizeRange } from '../app/runtime/actionViewListPageSizeRuntime';
import { resolveActionViewSurfaceDisplayState } from '../app/runtime/actionViewSurfaceGateRuntime';
import {
  resolveActionViewResolvedModel,
} from '../app/runtime/actionViewLoadGuardRuntime';
import {
  resolveLoadPreflightContractFlags,
  resolveLoadPreflightContractLimit,
  resolveLoadPreflightFieldFlags,
  resolveLoadPreflightSortValue,
} from '../app/runtime/actionViewLoadPreflightRuntime';
import {
  resolveLoadCapabilityRedirectPayload,
  resolveLoadContractReadRedirectPayload,
  resolveLoadFormActionResId,
  resolveLoadMissingModelRedirectDecision,
  resolveLoadMissingResolvedModelErrorState,
} from '../app/runtime/actionViewLoadBranchRuntime';
import {
  resolveLoadGroupRouteSyncPatch,
  resolveLoadGroupRouteSyncPlan,
} from '../app/runtime/actionViewLoadRouteRequestRuntime';
import { resolveActionViewGroupPagingState } from '../app/runtime/actionViewGroupPagingRuntime';
import {
  resolveLoadCatchState,
  resolveLoadMissingActionIdErrorState,
  resolveLoadMissingContractViewTypeErrorState,
  resolveLoadMissingTreeColumnsErrorState,
} from '../app/runtime/actionViewLoadErrorRuntime';
import {
  resolveLoadCatchLatencyState,
  resolveLoadCatchListTotalState,
  resolveLoadCatchStatusApplyInput,
  resolveLoadCatchTraceApplyState,
} from '../app/runtime/actionViewLoadCatchApplyRuntime';
import {
  resolveLoadSuccessGroupedRowsState,
  resolveLoadSuccessGroupSummaryState,
  resolveLoadSuccessRecordsState,
  resolveLoadSuccessWindowApplyState,
} from '../app/runtime/actionViewLoadSuccessApplyRuntime';
import {
  resolveLoadFinalizeColumnsState,
  resolveLoadFinalizeSelectedIdsState,
  resolveLoadFinalizeStatusState,
  resolveLoadFinalizeSummaryKeyState,
  resolveLoadFinalizeTraceTimingState,
} from '../app/runtime/actionViewLoadFinalizeRuntime';
import { resolveReloadTriggerPlan } from '../app/runtime/actionViewLoadTriggerRuntime';
import {
  buildContractActionRouteTarget,
  buildContractActionButtonRequest,
  applyActionViewV2ButtonStatus,
  resolveContractActionCounters,
  resolveContractActionExecIds,
  resolveContractActionDoneMessage,
  resolveContractActionMissingModelMessage,
  resolveContractActionMissingOpenTargetMessage,
  resolveContractActionOpenNavigation,
  resolveContractActionResponseNavigation,
  resolveContractActionRequiresRecordContextMessage,
  resolveContractActionRunIds,
  resolveContractActionSelectionBlockMessage,
  shouldNavigateContractAction,
} from '../app/runtime/actionViewContractActionRuntime';
import { applyActionViewLoadResetState } from '../app/runtime/actionViewLoadResetRuntime';
import {
  resolveContractFlagApplyState,
  resolveGroupPagingIdentityApplyState,
  resolveRouteSelectionApplyState,
  resolveWindowMetricsApplyState,
} from '../app/runtime/actionViewLoadStateApplyRuntime';
import {
  resolveCapabilityMissingRedirectTarget,
  resolveLoadMissingActionApplyState,
  resolveLoadMissingResolvedModelApplyState,
  resolveLoadMissingViewTypeApplyState,
  resolveMissingModelRedirectTarget,
} from '../app/runtime/actionViewLoadRedirectErrorRuntime';
import {
  resolveLoadKanbanFieldApplyState,
  resolveLoadMissingColumnsApplyState,
  resolveLoadRequestedFieldsApplyState,
} from '../app/runtime/actionViewLoadViewFieldStateRuntime';
import {
  resolveLoadContextStateApply,
  resolveLoadDomainStateApply,
  resolveLoadRequestPayloadState,
} from '../app/runtime/actionViewLoadDomainContextRequestRuntime';
import {
  resolveLoadFinalizeApplyState,
  resolveLoadGroupedRowsApplyState,
  resolveLoadGroupSummaryApplyState,
  resolveLoadListTotalApplyState,
  resolveLoadTraceApplyState,
} from '../app/runtime/actionViewLoadSuccessStateApplyRuntime';
import {
  resolveLoadRouteResetApplyState,
  resolveLoadRouteSyncApplyState,
} from '../app/runtime/actionViewLoadRouteApplyRuntime';
import {
  resolveFocusActionPushState,
  resolvePortalSelfRedirectState,
  resolveReplaceCurrentRouteState,
  resolveUrlUnsupportedRedirectState,
} from '../app/runtime/actionViewNavigationApplyRuntime';
import {
  buildActionViewClearedPresetQuery,
  buildActionViewPatchedRouteQuery,
  buildActionActivityRouteKey,
  isActionPageIdentityOwner,
  buildActivityRuntimeRouteState,
  normalizeActivityRuntimeRouteQuery,
  normalizeActionViewRouteQuery,
  resolveActionViewRouteSnapshot,
  buildActionViewSyncedRouteQuery,
  buildModelFormRouteTarget,
  buildPathRouteTarget,
  buildWorkbenchRouteTarget,
} from '../app/runtime/actionViewRouteRuntime';
import { buildCanonicalSceneRouteTarget, buildEntryTargetRouteTarget } from '../app/routeQuery';
import { buildBusinessCategoryCreateNavQuery, buildBusinessEntryNavQuery, buildBusinessEntryRequestContext, contextReturnHref as resolveContextReturnHref } from '../app/navigationContext';
import {
  hasRoutePresetGroupPageStateChanged,
  resolveRoutePresetActiveFilterValue,
  resolveRoutePresetAppliedLabel,
  resolveRoutePresetGroupPageState,
  resolveRoutePresetGroupSummaryResetState,
  resolveRoutePresetGroupVisualState,
  resolveRoutePresetGroupWindowState,
  resolveRoutePresetSavedFilterValue,
  resolveRoutePresetSearchTerm,
  resolveRoutePresetTrackingState,
} from '../app/runtime/actionViewRoutePresetRuntime';
import {
  buildActionViewRouteSyncStatePayload,
  resolveRouteSyncExtra,
  resolveRouteSyncShouldAwaitLoad,
} from '../app/runtime/actionViewRouteSyncStateRuntime';
import {
  createActionViewGroupRuntimeCapsule,
} from '../app/runtime/actionViewGroupRuntimeState';
import { useActionViewGroupRuntime } from '../app/runtime/useActionViewGroupRuntime';
import { useActionViewFavoriteRuntime } from '../app/runtime/useActionViewFavoriteRuntime';
import { useActionViewMenuRedirectRuntime } from '../app/runtime/useActionViewMenuRedirectRuntime';
import {
  extractActionResId,
  resolveActionViewType,
} from '../app/runtime/actionViewMetaRuntime';
import { usePageContract } from '../app/pageContract';
import { executePageContractAction } from '../app/pageContractActionRuntime';
import { resolvePageMode } from '../app/pageMode';
import { useActionViewStrictContractBundle } from '../app/contracts/actionViewStrictContract';
import {
  normalizeActionViewMode,
  resolveActionCollectionPresentation,
  resolveGroupedCollectionPresentation,
  resolveActionViewAvailableModes,
  resolveActionViewDefaultMode,
  resolveRenderableActionViewMode,
  resolveActionViewModeLabel,
  resolveActionViewSurfaceIntent,
  type SurfaceIntentContract,
} from '../app/contracts/actionViewSurfaceContract';
import {
  collectContractV2ButtonStatusById,
  resolveContractV2ActionRules,
  resolveContractV2EffectiveFormCapabilities,
  resolveContractV2GlobalStatus,
  resolveContractV2SurfacePolicies,
} from '../app/contracts/v2';
import {
  mapProjectionMetricItems,
} from '../app/contracts/actionViewProjectionContract';
import {
  hasActionViewNoiseMarker,
  isActionViewNumericToken,
} from '../app/contracts/actionViewContractSanitizer';
import {
  resolveActionViewAdvancedHint,
  resolveActionViewAdvancedTitle,
} from '../app/contracts/actionViewAdvancedContract';
import {
  resolveCollectionCreateAuthority,
  resolveCollectionCreateEntry,
  resolveCollectionWriteAuthority,
} from '../app/runtime/actionViewInteractionRuntime';
import { useActionPageModel } from '../app/assemblers/action/useActionPageModel';
import {
  isActionViewLoadLeaseCurrent,
  shouldCaptureActionViewRouteLease,
} from '../app/actionViewRouteLeaseCore.js';
const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const RECORD_CONTEXT_CHANGED_EVENT = 'sc:record-context-changed';
const {
  resolveSceneCode,
} = useActionViewSceneIdentityRuntime();
const pageContract = usePageContract('action');
const pageText = pageContract.text;
const pageSectionEnabled = pageContract.sectionEnabled;
const pageSectionStyle = pageContract.sectionStyle;
const pageSectionTagIs = pageContract.sectionTagIs;
let latestLoadGeneration = 0;
let loadPageInvoker: (loadGeneration: number) => Promise<void> = async () => {};
function requestLoadPage(): Promise<void> { latestLoadGeneration += 1; return loadPageInvoker(latestLoadGeneration); }
function currentActionActivityRouteKey(): string { return buildActionActivityRouteKey({ actionId: route.params.actionId, queryActionId: route.query.action_id, menuId: route.query.menu_id }); }
function settleCurrentActionActivityPage(requestedRouteFullPath: string): void {
  if (!isComponentActive.value || route.name !== 'action' || route.fullPath !== requestedRouteFullPath
    || status.value === 'idle' || status.value === 'loading') return;
  session.settleActionActivityPage(resolveCurrentRouteActionId(), Number(route.query.menu_id || 0));
}
function resolveCurrentRouteActionId(): number {
  const fromParam = Number(route.params.actionId || 0);
  if (Number.isFinite(fromParam) && fromParam > 0) return fromParam;
  const fromQuery = Number(route.query.action_id || 0);
  return Number.isFinite(fromQuery) && fromQuery > 0 ? fromQuery : 0;
}
let clearSelectionInvoker: () => void = () => {};
function clearSelection(): void { clearSelectionInvoker(); }
const { t } = useActionViewTextRuntime({ pageText });
const pageActionIntent = pageContract.actionIntent;
const pageActionTarget = pageContract.actionTarget;
const pageGlobalActions = pageContract.globalActions;
const {
  isSectionVisible,
  getSectionStyle,
} = useActionViewSectionRuntime({
  pageSectionEnabled,
  pageSectionTagIs,
  pageSectionStyle,
});
const status = ref<'idle' | 'loading' | 'ok' | 'empty' | 'error'>('idle');
const isComponentActive = ref(true);
const instanceActivityRouteKey = ref(currentActionActivityRouteKey());
const instanceRouteActionId = ref(resolveCurrentRouteActionId());
const instanceRouteMenuId = ref(Number(route.query.menu_id || 0));
const instanceRouteQueryMap = ref<Record<string, unknown>>(normalizeActionViewRouteQuery(route.query));
const routeQueryMap = computed<Record<string, unknown>>(() => instanceRouteQueryMap.value);
const retainedRouteFullPath = ref('');
const renderErrorMessage = ref('');
const renderErrorDefect = ref<ContractConsumerDefectRef | null>(null);
const traceId = ref('');
const lastTraceId = ref('');
const records = ref<Array<Record<string, unknown>>>([]);
const activitySurfaceModel = computed(() => resolveActivitySurfaceModel(actionContract.value, records.value));
const calendarSurfaceModel = computed(() => resolveCalendarSurfaceModel(actionContract.value, records.value));
const analysisSurfaceModel = computed(() => resolveAnalysisSurfaceModel(
  actionContract.value,
  viewMode.value === 'graph' ? 'graph' : 'pivot',
  records.value,
));
const listTotalCount = ref<number | null>(null);
const listOffset = ref(Math.max(0, Math.trunc(Number(route.query.list_offset || 0))));
const listLimitOverride = ref(0);
const listAggregates = ref<Record<string, Record<string, unknown>>>({});
const searchTerm = ref('');
const toolbarSearchDraft = ref('');
const toolbarSearchComposing = ref(false);
const activeCustomFilter = ref<ActionViewFieldFilter | null>(
  parseActionViewFieldFilter(route.query.field_filter),
);
const activeCustomFilterDomain = computed(() => activeCustomFilter.value?.domain || []);
const activeCustomFilterLabel = computed(() => activeCustomFilter.value?.label || '');
const activeGroupByDisplayLabel = ref('');
const sortValue = ref('');
const filterValue = ref<'all' | 'active' | 'archived'>('all');
const columns = ref<string[]>([]);
const kanbanFields = ref<string[]>([]);
const kanbanPrimaryFields = ref<string[]>([]);
const kanbanSecondaryFields = ref<string[]>([]);
const kanbanStatusFields = ref<string[]>([]);
const kanbanMetricFields = ref<string[]>([]);
const kanbanQuickActionCount = ref(0);
const kanbanTitleFieldHint = ref('');
const hasActiveField = ref(false);
const hasAssigneeField = ref(false);
const selectedAssigneeId = ref<number | null>(null);
const selectedIds = ref<number[]>([]);
const batchMessage = ref('');
const groupRuntimeCapsule = createActionViewGroupRuntimeCapsule();

function captureInstanceRouteSnapshot(): boolean {
  if (!shouldCaptureActionViewRouteLease(instanceActivityRouteKey.value, currentActionActivityRouteKey())) return false;
  instanceRouteActionId.value = resolveCurrentRouteActionId();
  instanceRouteMenuId.value = Number(route.query.menu_id || 0);
  instanceRouteQueryMap.value = normalizeActionViewRouteQuery(route.query);
  return true;
}
const { state: groupRuntimeState } = groupRuntimeCapsule;
const {
  groupSummaryItems,
  groupedRows,
  groupSampleLimit,
  groupSort,
  collapsedGroupKeys,
  groupPageOffsets,
  activeGroupSummaryKey,
  activeGroupSummaryDomain,
  groupWindowOffset,
  groupWindowCount,
  groupWindowTotal,
  groupWindowStart,
  groupWindowEnd,
  groupWindowId,
  groupQueryFingerprint,
  groupWindowDigest,
  groupWindowIdentityKey,
  groupWindowPrevOffset,
  groupWindowNextOffset,
  showMoreGroupBy,
} = groupRuntimeState;
const headerActions = computed(() => pageGlobalActions.value);
const advancedFields = ref<string[]>([]);
const batchBusy = ref(false);
const batchConfirmationRef = ref<InstanceType<typeof IntentConfirmationDialog> | null>(null);
const importWizardRef = ref<InstanceType<typeof NativeImportWizard> | null>(null);
const {
  isUiBusy,
  isBusyDisabled,
  isContractActionDisabled,
} = useActionViewTemplateStateRuntime({
  status,
  batchBusy,
});
const lastIntent = ref('');
const lastWriteMode = ref('');
const lastLatencyMs = ref<number | null>(null);
const appliedPresetLabel = ref('');
const routeContextSource = ref('');
const lastTrackedPreset = ref('');
const statusApi = useStatus?.();
type StatusErrorLike = { code?: unknown; message?: string };
const error = statusApi?.error ?? ref<StatusErrorLike | null>(null);
const pageError = error as unknown as ReturnType<typeof useStatus>['error'];
const clearError = statusApi?.clearError ?? (() => {});
const setError = statusApi?.setError ?? (() => {});
type ContractColumnSchema = { name?: string };
type ContractViewBlock = {
  columns?: string[];
  columnsSchema?: ContractColumnSchema[];
  columns_schema?: ContractColumnSchema[];
  fields?: string[];
  kanban_profile?: {
    title_field?: string;
    primary_fields?: string[];
    secondary_fields?: string[];
    status_fields?: string[];
    metric_fields?: string[];
    quick_action_count?: number;
    max_meta?: number;
  };
  model?: string;
  order?: string;
};
type ActionViewRuntimeContract = ContractV2NormalizedStore;
type ContractActionSelection = 'none' | 'single' | 'multi';
type ContractActionButton = {
  key: string;
  label: string;
  kind: string;
  level: string;
  actionId: number | null;
  contractActionId?: string;
  backendIdentity?: string;
  sourceWidgetId?: string;
  sourceChannel?: string;
  methodName: string;
  model: string;
  target: string;
  url: string;
  selection: ContractActionSelection;
  visibleProfiles: string[];
  context: Record<string, unknown>;
  domainRaw: string;
  enabled: boolean;
  hint: string;
  mutation?: MutationContract;
  refreshPolicy?: ProjectionRefreshPolicy;
};
type ContractActionGroupRaw = {
  key?: string;
  label?: string;
  actions?: Array<Record<string, unknown>>;
  overflow_actions?: Array<Record<string, unknown>>;
  overflow_count?: number;
};
type BusinessCategoryCreateOption = {
  code: string;
  label: string;
  categoryId?: number;
  defaultValues: Record<string, unknown>;
};
const actionId = computed(() => instanceRouteActionId.value);
const actionMeta = computed(() => session.currentAction);
function resolveActionCollectionScopeContext(): Record<string, unknown> {
  const meta = actionMeta.value as Record<string, unknown> | null;
  const requestContext = meta?.collection_request_context || meta?.request_context;
  return requestContext && typeof requestContext === 'object' && !Array.isArray(requestContext)
    ? { ...(requestContext as Record<string, unknown>) }
    : {};
}
const businessCategoryCreatePickerVisible = ref(false);
const menuId = computed(() => instanceRouteMenuId.value);
const keepSceneRoute = computed(() => String(route.name || '').toLowerCase() === 'scene');
const sceneKey = computed(() => {
  const metaKey = route.meta?.sceneKey as string | undefined;
  if (metaKey) return metaKey;
  const paramKey = typeof route.params.sceneKey === 'string' ? route.params.sceneKey : '';
  if (paramKey) return paramKey;
  const actionSceneKey =
    findActionMeta(session.menuTree, actionId.value)?.scene_key
    || findActionMeta(session.menuTree, actionId.value)?.sceneKey
    || session.currentAction?.scene_key
    || session.currentAction?.sceneKey;
  return actionSceneKey ? String(actionSceneKey) : '';
});
const sceneContextEnabled = computed(() => keepSceneRoute.value || Boolean(sceneKey.value));
const scene = computed<Scene | null>(() => {
  if (!sceneKey.value) return null;
  return session.scenes.find((item: Scene) => item.key === sceneKey.value || resolveSceneCode(item) === sceneKey.value) || null;
});
const declaredSceneLabel = computed(() => String(scene.value?.label || '').trim());
const pageMode = computed(() => resolvePageMode(sceneKey.value, String(scene.value?.layout?.kind || '')));
const hasLedgerOverviewStrip = computed(() => String(scene.value?.layout?.kind || '').trim().toLowerCase() === 'ledger');

const listProfile = computed<SceneListProfile | null>(() => {
  return extractListProfile(actionContract.value);
});
const batchPolicy = computed<ActionBatchPolicy>(() => {
  // Action capability is behaviour contract: the declared surface publishes it,
  // and the list profile describes presentation.  Reading it from the profile
  // first made the two carriers an arbitration the page had to perform.
  const surfacePolicies = resolveContractV2SurfacePolicies(actionContract.value);
  return (surfacePolicies.batch_policy as ActionBatchPolicy | undefined) || {};
});
/**
 * The declared selection capability, consumed from the same surface policy set
 * so the page never decides it and never defaults it to enabled.
 */
const selectionEnabled = computed<boolean>(() => resolveDeclaredSelectionCapability(
  resolveContractV2SurfacePolicies(actionContract.value),
));
/**
 * The contract's single declared action list for this surface.  Every consumer
 * routes a declared action from its declared scope and looks up the executor for
 * its declared intent; no surface decides for itself which actions exist.
 */
const collectionCapabilities = computed<CollectionCapabilities>(() => resolveDeclaredCapabilities(
  resolveContractV2SurfacePolicies(actionContract.value),
));
const activeField = computed(() => String(batchPolicy.value.active_field || '').trim());
const allowedBatchActions = computed(() =>
  Array.isArray(batchPolicy.value.available_actions)
    ? batchPolicy.value.available_actions.map((item) => String(item || '').trim()).filter(Boolean)
    : [],
);
/**
 * This page's own responsibility, read from the effective contract that the
 * load preflight already resolved. It is the single classification the list
 * surface publishes, so the surface never decides from a route name, a model
 * name or a renderer preference what it is.
 */
const contractPageType = computed<StandardPageTypeDecision>(() => resolveStandardPageTypeFromStore(actionContract.value));
const listColumnOptions = computed(() => resolveListColumnOptions(actionContract.value, listProfile.value));
const listColumnVisibility = ref<Record<string, boolean>>({});
const listColumnOrder = ref<string[]>([]);
const listColumnWidths = ref<Record<string, number>>({});
const listColumnSaveStatus = ref<'idle' | 'saving' | 'saved' | 'error'>('idle');
const listColumnPreferenceScope = computed(() => {
  return resolveListColumnPreferenceScope({
    actionId: actionId.value,
    model: resolvedModelRef.value || model.value,
  });
});
const sceneReadyEntry = computed<Record<string, unknown> | null>(() => {
  if (!sceneContextEnabled.value || !sceneKey.value) return null;
  return findSceneReadyEntry(session.sceneReadyContract, sceneKey.value);
});
const sceneReadyCollectionMode = computed<'list' | 'kanban'>(() => {
  const raw = String(route.query.view_mode || '').trim().toLowerCase();
  return raw === 'kanban' ? 'kanban' : 'list';
});
const sceneReadyListSurface = computed(() => resolveCollectionSceneReady(sceneReadyEntry.value, sceneReadyCollectionMode.value));
const sceneReadyHydrateRequested = ref(false);
function handleSceneBlockAction(payload: { action?: { target?: Record<string, unknown> } }) {
  const target = payload?.action?.target && typeof payload.action.target === 'object'
    ? payload.action.target
    : {};
  const targetKind = String(target.kind || '').trim();
  if (targetKind === 'quick_filter') {
    const filterKey = String(target.filter_key || '').trim();
    if (filterKey) {
      applyContractFilter(filterKey);
      return;
    }
  }
  if (targetKind === 'view_mode') {
    const mode = String(target.view_mode || '').trim();
    if (mode) {
      switchViewMode(mode);
      return;
    }
  }
  const route = String(target.route || '').trim();
  if (route) {
    void router.push(route);
    return;
  }
  const sceneKey = String(target.scene_key || '').trim();
  if (sceneKey) {
    void router.push({ name: 'scene', params: { sceneKey } });
  }
}
watch(
  () => [sceneKey.value, sceneReadyListSurface.value.sceneBlocks.length],
  async ([sceneKeyValue, blockCount]) => {
    const meta = sceneReadyEntry.value?.meta as Record<string, unknown> | undefined;
    if (!sceneKeyValue || !shouldHydrateSceneContent(meta?.content_kind, Number(blockCount || 0) > 0) || sceneReadyHydrateRequested.value) return;
    sceneReadyHydrateRequested.value = true;
    try {
      const result = await intentRequest<Record<string, unknown>>({
        intent: 'system.init',
        params: {
          scene: 'web',
          with_preload: false,
          scene_ready_mode: 'full',
          with: ['workspace_home'],
          ...(config.startupRootXmlid ? { root_xmlid: config.startupRootXmlid } : {}),
          scene_key: sceneKeyValue,
        },
        meta: { startup_chain_bypass: true },
      });
      const contract = result.scene_ready_contract;
      if (contract && typeof contract === 'object' && Array.isArray((contract as Record<string, unknown>).scenes)) {
        session.sceneReadyContract = contract as never;
      }
    } catch (err) {
      void err;
    }
  },
  { immediate: true },
);
const {
  strictContractMode,
  strictSurfaceContract,
  strictProjectionContract,
  strictContractMissingSummary,
  strictContractDefaultsSummary,
  strictAdvancedViewContract,
  strictViewModeLabelMap,
} = useActionViewStrictContractBundle({
  sceneKey: computed(() => (sceneContextEnabled.value ? sceneKey.value : '')),
  sceneReadyEntry,
  pageText,
});

const model = computed(() => actionMeta.value?.model ?? '');
const injectedTitle = inject('pageTitle', computed(() => ''));
const currentMenuTitle = computed(() => {
  const node = findMenuNode(session.menuTree, Number(menuId.value || 0));
  const nodeActionId = Number(node?.meta?.action_id || 0);
  if (nodeActionId && nodeActionId !== actionId.value) return '';
  return String(node?.label || node?.name || node?.title || '').trim();
});
const contractViewType = ref('');
const contractReadAllowed = ref(true);
const contractWarningCount = ref(0);
const contractDegraded = ref(false);
const actionContract = ref<ActionViewRuntimeContract | null>(null);
const actionContentLayoutMode = computed(() => resolveContentLayoutMode({ contractContentLayout: contractContentLayoutMode(actionContract.value), pageKind: 'list' }));
const resolvedModelRef = ref('');
const activeGroupByField = ref('');
const {
  activeContractFilterKey,
  activeSavedFilterKey,
  contractLimit, preferredViewMode,
} = useActionViewFilterUiStateRuntime();
preferredViewMode.value = normalizeActionViewMode(route.query.view_mode) || '';
const {
  showMoreContractActions,
  showMoreContractFilters,
  showMoreSavedFilters,
} = useActionViewTemplateUiStateRuntime();
const {
  toggleMoreContractFilters,
  toggleMoreSavedFilters,
  toggleMoreGroupBy,
  toggleMoreContractActions,
} = useActionViewTemplateInteractionRuntime({
  showMoreContractFilters,
  showMoreSavedFilters,
  showMoreGroupBy,
  showMoreContractActions,
});

function routeContextOperationAllowed(operation: string): boolean {
  return contextOperationAllowed(routeQueryMap.value.context_raw, operation);
}

function resolveWriteRight(contract: ActionViewRuntimeContract | null): boolean {
  const globalStatus = resolveContractV2GlobalStatus(contract);
  // The action contract is loaded without a record while rendering a
  // collection.  Its effectiveRecordCapabilities therefore reflects the
  // empty record context and may report write=false even when the user has
  // model-level write authority.  Use that authority only to choose the
  // editable row route; the /f form contract rechecks record-level rights.
  return resolveCollectionWriteAuthority({ modelRights: globalStatus?.modelRights });
}

const canEditRecord = computed(() => resolveWriteRight(actionContract.value) && routeContextOperationAllowed('edit'));

const canCreateRecord = computed(() => {
  if (status.value === 'loading') return false;
  return resolveCollectionCreateAuthority({
    effectiveCreate: resolveContractV2EffectiveFormCapabilities(actionContract.value)?.create,
    entry: resolveCollectionCreateEntry(actionContract.value),
    actionId: actionId.value,
  });
});
const standardListOperationsInCard = computed(() => vm.value.content.kind === 'list' && surfaceRendererDescriptor.value.outlet === 'standard' && !renderErrorMessage.value);
const isKanbanContent = computed(() => vm.value.content.kind === 'kanban');
const canRenderActionSurfaceToolbar = computed(() => isKanbanContent.value || vm.value.content.kind === 'list');
const showViewSwitch = computed(() =>
  isSectionVisible('view_switch', {
    defaultEnabled: true,
    tag: 'section',
    vmVisible: canRenderActionSurfaceToolbar.value && vm.value.page.availableViewModes.length > 0,
  }),
);
const toolbarViewModeLabels = computed(() =>
  vm.value.page.availableViewModes.reduce<Record<string, string>>((acc, mode) => {
    acc[mode] = mode === 'kanban' ? resolveGroupedCollectionPresentation(resolveActionCollectionPresentation(actionContract.value, mode), route.query.group_by).label : viewModeLabel(mode);
    return acc;
  }, {}),
);
const showToolbarSearch = computed(() => canRenderActionSurfaceToolbar.value);
const quickFiltersVisible = computed(() =>
  isSectionVisible('quick_filters', {
    defaultEnabled: pageSectionEnabled('quick_filters', true),
    tag: 'section',
    vmVisible: vm.value.sections.quickFilters && vm.value.filters.quickFilters.visible,
  }),
);
const savedFiltersVisible = computed(() =>
  isSectionVisible('saved_filters', {
    defaultEnabled: pageSectionEnabled('saved_filters', true),
    tag: 'section',
    vmVisible: vm.value.sections.savedFilters && vm.value.filters.savedFilters.visible,
  }),
);
const groupViewVisible = computed(() =>
  isSectionVisible('group_view', {
    defaultEnabled: pageSectionEnabled('group_view', true),
    tag: 'section',
    vmVisible: vm.value.sections.groupBy && vm.value.filters.groupBy.visible,
  }),
);
const showToolbarFilter = computed(() => canRenderActionSurfaceToolbar.value && quickFiltersVisible.value);
const showToolbarSavedFilter = computed(() => canRenderActionSurfaceToolbar.value && savedFiltersVisible.value);
const showToolbarGroup = computed(() => canRenderActionSurfaceToolbar.value && groupViewVisible.value);
const toolbarActiveConditionCount = computed(() => countBusinessListConditions([searchTerm.value, filterValue.value !== 'all' ? filterValue.value : '', activeContractFilterKey.value, activeSavedFilterKey.value, activeCustomFilter.value?.label, activeGroupByField.value]));
const listGroupedRowsEnabled = computed(() =>
  Boolean(activeGroupByField.value && groupViewVisible.value),
);
function normalizeGroupCell(field: string, value: unknown) {
  const option = listColumnOptions.value.find((column) => column.name === field);
  if (Array.isArray(value)) {
    const rawValue = value.length ? value[0] : null;
    const label = value.length > 1 && value[1] !== null && value[1] !== undefined
      ? String(value[1])
      : String(rawValue ?? pageText('group_label_unset', '未设置'));
    return { value: rawValue, label };
  }
  if (value === null || value === undefined || value === '') {
    return { value: null, label: pageText('group_label_unset', '未设置') };
  }
  if (typeof value === 'boolean') {
    return { value, label: pageText(value ? 'boolean_true' : 'boolean_false', value ? FIELD_VALUE_TRUE_TEXT : FIELD_VALUE_FALSE_TEXT) };
  }
  const key = String(value ?? '').trim();
  const selectionLabel = Array.isArray(option?.selection)
    ? option.selection.find((item) => item.value === key)?.label
    : '';
  return { value, label: selectionLabel || key || pageText('group_label_unset', '未设置') };
}
const currentPageGroupedRows = computed(() => {
  const field = String(activeGroupByField.value || '').trim();
  if (!field || !groupViewVisible.value) return [];
  if (groupedRows.value.length) return groupedRows.value;
  const groups = new Map<string, {
    key: string;
    label: string;
    count: number;
    sampleRows: Array<Record<string, unknown>>;
    domain: unknown[];
    pageOffset: number;
    pageLimit: number;
    pageCurrent: number;
    pageTotal: number;
    pageRangeStart: number;
    pageRangeEnd: number;
    pageHasPrev: boolean;
    pageHasNext: boolean;
  }>();
  records.value.forEach((row) => {
    const normalized = normalizeGroupCell(field, row[field]);
    const key = buildGroupKey(field, normalized.value, normalized.label);
    const existing = groups.get(key);
    if (existing) {
      existing.sampleRows.push(row);
      existing.count = existing.sampleRows.length;
      existing.pageLimit = existing.count || 1;
      existing.pageRangeEnd = existing.count;
      return;
    }
    groups.set(key, {
      key,
      label: normalized.label,
      count: 1,
      sampleRows: [row],
      domain: [[field, '=', normalized.value]],
      pageOffset: 0,
      pageLimit: 1,
      pageCurrent: 1,
      pageTotal: 1,
      pageRangeStart: 1,
      pageRangeEnd: 1,
      pageHasPrev: false,
      pageHasNext: false,
    });
  });
  return Array.from(groups.values()).map((group) => ({
    ...group,
    count: group.sampleRows.length,
    pageLimit: group.sampleRows.length || 1,
    pageRangeStart: group.sampleRows.length ? 1 : 0,
    pageRangeEnd: group.sampleRows.length,
  }));
});
const showStandaloneQuickFilters = computed(() => quickFiltersVisible.value && !showToolbarFilter.value);
const showStandaloneSavedFilters = computed(() => savedFiltersVisible.value && !showToolbarSavedFilter.value);
const showStandaloneGroupView = computed(() => groupViewVisible.value && !showToolbarGroup.value);
const toolbarActiveGroupKey = computed(() =>
  activeGroupByField.value || (activeGroupByDisplayLabel.value ? '__active_custom_group__' : String(route.query.group_by || '').trim()),
);
const showTopActionToolbar = computed(() =>
  showViewSwitch.value
  || showToolbarSearch.value
  || showToolbarFilter.value
  || showToolbarSavedFilter.value
  || showToolbarGroup.value
  || canCreateRecord.value,
);
const showGlobalEmptyNext = computed(() =>
  isSectionVisible('empty_next', {
    defaultEnabled: pageSectionEnabled('empty_next', true),
    tag: 'section',
    vmVisible: Boolean(vm.value.empty) && vm.value.content.kind !== 'list',
  }),
);

const businessCategoryCreateOptions = computed<BusinessCategoryCreateOption[]>(() => {
  const meta = actionMeta.value as Record<string, unknown> | null;
  const rawOptions = Array.isArray(meta?.business_category_options) ? meta.business_category_options : [];
  const seen = new Set<string>();
  return rawOptions
    .map((raw) => {
      const row = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw as Record<string, unknown> : {};
      const code = String(row.code || '').trim();
      const label = String(row.label || '').trim();
      const defaultValuesRaw = row.default_values || row.defaultValues;
      const defaultValues = defaultValuesRaw && typeof defaultValuesRaw === 'object' && !Array.isArray(defaultValuesRaw)
        ? defaultValuesRaw as Record<string, unknown>
        : {};
      const categoryIdRaw = Number(row.category_id || row.categoryId || 0);
      const categoryId = Number.isFinite(categoryIdRaw) && categoryIdRaw > 0 ? categoryIdRaw : undefined;
      if (!code || seen.has(code)) return null;
      seen.add(code);
      const option: BusinessCategoryCreateOption = { code, label, defaultValues };
      if (categoryId) option.categoryId = categoryId;
      return option;
    })
    .filter((row): row is BusinessCategoryCreateOption => Boolean(row));
});

function closeBusinessCategoryCreatePicker() { businessCategoryCreatePickerVisible.value = false; }

function createRouteQueryForBusinessCategory(categoryCode = '') {
  const code = String(categoryCode || '').trim();
  const option = code ? businessCategoryCreateOptions.value.find((row) => row.code === code) : undefined;
  return resolveCarryQuery(buildBusinessCategoryCreateNavQuery({
    categoryCode: code,
    option,
    fallbackLabel: actionMeta.value?.name || currentMenuTitle.value || '办理类型',
  }));
}

async function openCreateRecordWithBusinessCategory(categoryCode = '') {
  const entry = resolveCollectionCreateEntry(actionContract.value);
  const targetModel = String(entry.target.model || '').trim();
  if (!targetModel || !canCreateRecord.value) return;
  closeBusinessCategoryCreatePicker();
  await router.push({
    path: `/f/${encodeURIComponent(targetModel)}/new`,
    query: createRouteQueryForBusinessCategory(categoryCode),
  } as never);
}

async function openCreateRecord() {
  if (!canCreateRecord.value) return;
  const entry = resolveCollectionCreateEntry(actionContract.value);
  const targetType = String(entry.target.type || '').trim();
  if (targetType === 'action') {
    const targetActionId = toPositiveInt(entry.target.action_id);
    const targetMenuId = toPositiveInt(entry.target.menu_id);
    if (!targetActionId || !targetMenuId) return;
    openHierarchyAction({ action_id: targetActionId, menu_id: targetMenuId });
    return;
  }
  if (targetType !== 'record_create') return;
  const targetModel = String(entry.target.model || '').trim();
  if (!targetModel) return;
  const existingCategoryCode = String(route.query.default_business_category_code || route.query.current_business_category_code || '').trim();
  if (!existingCategoryCode && businessCategoryCreateOptions.value.length > 1) {
    businessCategoryCreatePickerVisible.value = true;
    return;
  }
  await openCreateRecordWithBusinessCategory(existingCategoryCode || businessCategoryCreateOptions.value[0]?.code || '');
}
const availableViewModes = computed(() => resolveActionViewAvailableModes({ contractViewTypeRaw: contractViewType.value,
  metaViewModesRaw: (actionMeta.value as { view_modes?: unknown } | null)?.view_modes,
  contract: actionContract.value }));
const viewMode = computed(() => {
  // A contract that is already loaded owns the currently renderable surface.
  // The native action's default view may differ (for example Apps defaults to
  // kanban); only a user-selected preferred mode may supersede the loaded
  // contract and trigger a new surface request.
  const loadedContractMode = normalizeActionViewMode(actionContract.value?.snapshot.pageInfo.viewType)
    || resolveActionViewDefaultMode(actionContract.value);
  const fallbackMode = loadedContractMode
    || (resolvedModelRef.value || Number(route.query.action_id || 0) > 0 ? 'tree' : '');
  return resolveRenderableActionViewMode(
    preferredViewMode.value,
    availableViewModes.value,
    fallbackMode,
    Boolean(actionContract.value?.snapshot.nativeActionContract),
  );
});
const collectionPresentation = computed(() => resolveGroupedCollectionPresentation(resolveActionCollectionPresentation(
  actionContract.value, viewMode.value), route.query.group_by));
const {
  viewModeLabel,
  switchViewMode,
} = useActionViewModeRuntime({
  strictContractMode,
  strictViewModeLabelMap,
  pageText,
  preferredViewMode,
  viewMode,
  availableViewModes,
  normalizeActionViewMode,
  resolveActionViewModeLabel,
  contract: actionContract,
  persistMode: (mode) => persistCollectionMode(mode),
  load: requestLoadPage,
});
const {
  contractColumnLabels,
  extractListProfile,
  resolveListColumnOptions,
  extractColumnsFromContract,
  extractListOrderFromContract,
  buildListSortOptions,
  convergeColumnsForSurface,
  extractKanbanFields,
  extractKanbanProfile,
  extractAdvancedViewFields,
  extractViewFieldLabels,
  advancedRowTitle,
  advancedRowMeta,
  buildGroupKey,
  resolveModelFromContract,
} = useActionViewContractShapeRuntime({
  pageText,
  actionContract,
  advancedFields,
  activeGroupByField,
});
const { surfaceRendererDescriptor, handleSceneDriverChange } = useActionViewSceneComponentDriverRuntime({
  actionContract: () => actionContract.value,
  records: () => records.value,
  columnLabels: () => contractColumnLabels.value,
  totalCount: () => Number(listTotalCount.value ?? records.value.length),
  actionId: () => Number(actionId.value || 0),
  model: () => String(resolvedModelRef.value || model.value || ''),
  sceneKey: () => String(sceneKey.value || ''),
  viewMode: () => viewMode.value,
  menuTitle: () => String(currentMenuTitle.value || ''),
  actionName: () => String(actionMeta.value?.name || ''),
  companyName: () => String(session.user?.company_name || session.user?.company?.display_name || session.user?.company?.name || ''),
  roleName: () => String(session.roleSurface?.role_label || session.roleSurface?.role_code || ''),
  featureFlag: () => session.featureFlags.scene_component_drivers_v1,
  previewKit: () => typeof route.query.scene_ui_kit === 'string' ? route.query.scene_ui_kit : '',
  preferenceScope: () => listColumnPreferenceScope.value,
  collectionPresentation: () => collectionPresentation.value,
});
const kanbanFieldLabels = computed<Record<string, string>>(() => ({
  ...contractColumnLabels.value,
  ...extractViewFieldLabels(actionContract.value, 'kanban'),
  ...(listProfile.value?.column_labels || {}),
}));
const kanbanFieldSelections = computed(() => collectColumnSelections(listColumnOptions.value));
const sortLabel = computed(() => sortValue.value || 'id asc');
const {
  subtitle,
  statusLabel,
  pageStatus,
} = useActionViewDisplayComputedRuntime({
  actionContract,
  records,
  sortLabel,
  status,
  listTotalCount,
  pageText,
  buildListSortOptions,
});
const displaySortOptions = computed(() => {
  return [];
});

const {
  metricFields: resolveCollectionMetricFields,
  resolveCollectionStateCell,
  resolveCollectionAmount,
  isCompletedState,
} = useActionViewCollectionMetricRuntime({
  listProfile,
  listColumnOptions,
});

const {
  ledgerOverviewItems,
  listSummaryItems,
  kanbanTitleField,
} = useActionViewContentDisplayRuntime({
  strictProjectionContract,
  mapProjectionMetricItems,
  kanbanTitleFieldHint,
  kanbanFields,
});
const {
  advancedViewTitle,
  advancedViewHint,
} = useActionViewAdvancedDisplayRuntime({
  strictContractMode,
  strictAdvancedViewContract,
  viewMode,
  pageText,
  resolveActionViewAdvancedTitle,
  resolveActionViewAdvancedHint,
});
const {
  surfaceIntent,
} = useActionViewSurfaceIntentRuntime({
  actionContract,
  strictContractMode,
  strictSurfaceContract,
  pageText,
  resolveActionViewSurfaceIntent,
});
const actionMetaName = computed(() => String(actionMeta.value?.name || '').trim());
const baseErrorMessage = computed(() => (error.value?.code ? `code=${error.value.code} · ${error.value.message}` : error.value?.message || ''));
const {
  emptyReasonText,
  showHud,
  errorMessage,
} = useActionViewPageDisplayStateRuntime({
  sceneLabel: declaredSceneLabel,
  menuTitle: currentMenuTitle,
  actionContract,
  injectedTitle,
  actionMetaName,
  t,
  searchTerm,
  activeContractFilterKey,
  errorMessage: baseErrorMessage,
  route,
  isHudEnabled,
});
const actionIdentityInput = computed(() => buildActionPageIdentity({
    action: actionMeta.value, breadcrumbs: resolveRoutePageIdentity(route, session.menuTree, session.pageContracts).breadcrumbs,
    actionContractTitle: actionContract.value?.snapshot.pageInfo.pageName || actionMetaName.value,
    menuName: currentMenuTitle.value, sceneLabel: scene.value?.label,
    modelName: resolvedModelRef.value || model.value, status: status.value, subtitle: subtitle.value,
}));
const pageIdentity = usePublishedPageIdentity(actionIdentityInput, { routeKey: () => route.fullPath,
  active: () => isActionPageIdentityOwner({ routeName: route.name, active: isComponentActive.value,
    instanceRouteKey: instanceActivityRouteKey.value, currentRouteKey: currentActionActivityRouteKey() }),
  onTitle: (title) => session.updateActiveActivityTitle(title, route.fullPath), immediate: true });
const pageTitle = computed(() => pageIdentity.value.title);
const showSceneBlocksDebug = computed(() => isSceneBlocksDebugEnabled(route));
function resolveContractActionCountForHud() {
  const contract = actionContract.value;
  if (!contract) return 0;

  return resolveContractV2ActionRules(contract).length;
}

const { buildHudEntriesInput } = useActionViewHudEntriesInputRuntime({
  staticInput: () => ({
    actionId: actionId.value,
    menuId: menuId.value,
    sceneKey: sceneKey.value,
    model: model.value,
    viewMode: viewMode.value,
    contractViewType: contractViewType.value,
    activeContractFilterKey: activeContractFilterKey.value,
    activeSavedFilterKey: activeSavedFilterKey.value,
    activeGroupByField: activeGroupByField.value,
    listOffset: listOffset.value,
    groupWindowOffset: groupWindowOffset.value,
    groupWindowId: groupWindowId.value,
    groupQueryFingerprint: groupQueryFingerprint.value,
    groupWindowDigest: groupWindowDigest.value,
    groupWindowIdentityKey: groupWindowIdentityKey.value,
    routeGroupFp: String(route.query.group_fp || '').trim(),
    routeGroupWid: String(route.query.group_wid || '').trim(),
    routeGroupWdg: String(route.query.group_wdg || '').trim(),
    routeGroupWik: String(route.query.group_wik || '').trim(),
    contractActionCount: resolveContractActionCountForHud(),
    contractLimit: contractLimit.value,
    contractReadAllowed: contractReadAllowed.value,
    contractWarningCount: contractWarningCount.value,
    contractDegraded: contractDegraded.value,
    sortLabel: sortLabel.value,
    lastIntent: lastIntent.value,
    lastWriteMode: lastWriteMode.value,
    traceId: traceId.value,
    lastTraceId: lastTraceId.value,
    lastLatencyMs: lastLatencyMs.value,
    routeFullPath: route.fullPath,
  }),
});
const { buildHudEntries } = useActionViewHudEntriesRuntime({
  buildHudEntriesInput,
});
const hudEntries = computed(() => buildHudEntries());
const {
  contractFilterChips,
  contractPrimaryFilterChips,
  contractOverflowFilterChips,
  contractSavedFilterChips,
  savedFilterPrimaryChips,
  savedFilterOverflowChips,
  customFilterFields,
  customGroupByChips,
  routeGroupByChips,
  customSearchCapabilities,
  groupByPrimaryChips,
  groupByOverflowChips,
  activeGroupByLabel,
} = useActionViewFilterComputedRuntime({
  actionContract,
  activeGroupByField,
  parseContractContextRaw,
  isActionViewNumericToken,
  hasActionViewNoiseMarker,
});
const toolbarUiLabels = computed<Record<string, string>>(() => {
  const rows = customSearchCapabilities.value.uiLabels || {};
  return Object.entries(rows).reduce<Record<string, string>>((acc, [key, value]) => {
    const normalizedKey = String(key || '').trim();
    const label = String(value || '').trim();
    if (normalizedKey && label) acc[normalizedKey] = label;
    return acc;
  }, {});
});

function toolbarUiLabel(key: string, fallback: string) { return toolbarUiLabels.value[key] || fallback; }

const contextReturnTarget = computed(() => resolveContextReturnHref(route.query as Record<string, unknown>));
const contextReturnHref = computed(() => {
  const target = contextReturnTarget.value;
  return target ? router.resolve(target).href : '';
});
const contextReturnLabel = computed(() => {
  const target = contextReturnTarget.value;
  if (!target) return '返回';
  const resolved = router.resolve(target);
  const identity = resolveProductPageIdentity(
    resolveRoutePageIdentity(resolved, session.menuTree, session.pageContracts),
  );
  return `返回${identity.title}`;
});

const {
  toContractActionButton,
} = useActionViewContractActionButtonRuntime({
  selectedIds,
  resolvedModelRef,
  modelRef: model,
  pageText,
  isActionViewNumericToken,
  hasActionViewNoiseMarker,
  normalizeSceneActionProtocol,
  parseContractContextRaw,
  normalizeActionKind,
  toPositiveInt,
  detectObjectMethodFromActionKey,
});
const {
  resolveContractActionPresentation,
} = useActionViewActionGroupingRuntime();
const {
  contractActionButtons,
  collectionToolbarActions,
  contractPrimaryActions,
  contractOverflowActionGroups,
} = useActionViewActionPresentationRuntime({
  actionContract,
  strictContractMode,
  toContractActionButton: (row, dedup) => applyActionViewV2ButtonStatus(
    toContractActionButton(row, dedup) as ContractActionButton | null,
    collectContractV2ButtonStatusById(actionContract.value),
  ),
  resolveContractActionPresentation,
  pageText,
});

const advancedRows = computed(() => {
  return records.value.slice(0, 20).map((row, idx) => {
    const rowId = String((row as Record<string, unknown>).id || idx).trim() || String(idx);
    return {
      key: `adv-${idx}-${rowId}`,
      title: advancedRowTitle(row),
      meta: advancedRowMeta(row),
    };
  });
});

const { vm } = useActionPageModel({
  page: {
    title: pageTitle,
    status: pageStatus,
    statusLabel,
    subtitle,
    traceId,
    errorMessage,
    sceneKey,
    pageMode,
    viewMode,
    availableViewModes,
  },
  headerActions,
  routePreset: {
    label: appliedPresetLabel,
    source: routeContextSource,
  },
  filters: {
    quickPrimary: contractPrimaryFilterChips,
    quickOverflow: contractOverflowFilterChips,
    savedPrimary: savedFilterPrimaryChips,
    savedOverflow: savedFilterOverflowChips,
    groupByPrimary: groupByPrimaryChips,
    groupByOverflow: groupByOverflowChips,
  },
  focus: {
    surfaceIntent,
  },
  strict: {
    missingSummary: strictContractMissingSummary,
    defaultsSummary: strictContractDefaultsSummary,
    title: computed(() => t('strict_contract_missing_title', '配置缺口提示')),
  },
  groupSummary: {
    items: groupSummaryItems,
  },
  actions: {
    primary: contractPrimaryActions,
    overflowGroups: contractOverflowActionGroups,
  },
  content: {
    listSummaryItems,
    kanbanOverviewItems: ledgerOverviewItems,
    advancedTitle: advancedViewTitle,
    advancedHint: advancedViewHint,
    advancedRows,
  },
  empty: {
    reasonText: emptyReasonText,
  },
  hud: {
    visible: showHud,
    entries: hudEntries,
  },
});

// surface 的展示形态与全部展示数据都来自契约投影：契约未就绪前不渲染任何依赖
// 契约声明的 surface（停机等契约），否则会在 store 为 null 时消费声明并停机整页。
const surfaceDisplayState = computed(() => resolveActionViewSurfaceDisplayState({
  renderError: renderErrorMessage.value,
  hasContract: actionContract.value !== null,
  loadError: vm.value.page.errorMessage || '',
}));
const {
  resolveWorkspaceContextQuery,
  resolveCarryQuery,
  resolveWorkbenchQuery,
  handleRowClick,
} = useActionViewNavigationRuntime({
  routeQueryMap,
  showHud,
  menuId,
  actionId,
  actionContract,
  canEditRecord,
  collectionSemantic: computed(() => collectionPresentation.value.semantic),
  resolvedModelRef,
  modelRef: model,
  routerPush: (target) => router.push(target as never),
});
const { handleRowClick: handleCollectionRowClick, persistMode: persistCollectionMode,
  persistOffset: persistCollectionOffset, restoreScroll: restoreCollectionScroll } = useCollectionViewContextRuntime({
  actionId, menuId, listOffset, currentPath: () => route.path,
  currentQuery: () => route.query as Record<string, unknown>,
  replaceRoute: (target) => { void router.replace(target as never); }, openRow: handleRowClick,
});

function resolveMenuCarryQuery(meta?: Record<string, unknown> | null, extra?: Record<string, unknown>) {
  return resolveCarryQuery({
    ...buildBusinessEntryNavQuery(meta || {}),
    ...(extra || {}),
  });
}

const suppressNextRouteReload = ref(false);
const routePresetRuntime = useActionViewRoutePresetRuntime({
  routeQueryMap,
  pageText,
  showHud,
  menuId,
  actionId,
  searchTerm,
  sortValue,
  filterValue,
  activeSavedFilterKey,
  activeGroupByField,
  groupWindowOffset,
  groupQueryFingerprint,
  groupWindowId,
  groupWindowDigest,
  groupWindowIdentityKey,
  listOffset,
  activeGroupSummaryKey,
  activeGroupSummaryDomain,
  groupSampleLimit,
  groupSort,
  listProfile,
  collapsedGroupKeys,
  groupPageOffsets,
  appliedPresetLabel,
  routeContextSource,
  lastTrackedPreset,
  resolveWorkspaceContextQuery,
  replaceCurrentRouteQuery: (query) => {
    const routeState = resolveReplaceCurrentRouteState({ routePath: route.path, query });
    return router.replace(routeState.target as never).catch(() => {});
  },
  trackUsageEvent,
  load: requestLoadPage,
  resolveActionViewRouteSnapshot,
  resolveRoutePresetSearchTerm,
  resolveRoutePresetAppliedLabel: (input) => {
    const preset = String(input.preset || '').trim();
    const presetFilter = String(input.presetFilter || '').trim();
    const savedFilter = String(input.savedFilter || '').trim();
    return resolveRoutePresetAppliedLabel({
      preset,
      presetFilter,
      presetFilterLabel: contractFilterChips.value.find(
        (chip) => chip.key === presetFilter,
      )?.label,
      savedFilter,
      savedFilterLabel: contractSavedFilterChips.value.find(
        (chip) => chip.key === savedFilter,
      )?.label,
      text: pageText,
    });
  },
  resolveRoutePresetActiveFilterValue,
  resolveRoutePresetSavedFilterValue,
  resolveRoutePresetGroupWindowState,
  resolveRoutePresetGroupSummaryResetState,
  resolveRoutePresetGroupVisualState,
  parseGroupPageOffsets,
  hasRoutePresetGroupPageStateChanged,
  resolveRoutePresetGroupPageState,
  resolveRoutePresetTrackingState,
  buildActionViewClearedPresetQuery,
  buildActionViewPatchedRouteQuery,
  buildActionViewRouteSyncStatePayload,
  buildActionViewSyncedRouteQuery,
  resolveRouteSyncExtra: (extra) => resolveRouteSyncExtra({
    field_filter: serializeActionViewFieldFilter(activeCustomFilter.value),
    ...(extra || {}),
  }),
  resolveRouteSyncShouldAwaitLoad,
});

const {
  applyRoutePreset,
  clearRoutePreset,
} = routePresetRuntime;

function applyRoutePatchAndReload(patch: Record<string, unknown>): void {
  suppressNextRouteReload.value = true;
  routePresetRuntime.applyRoutePatchAndReload(patch);
}

function updateActivityRuntimeQueryFromRoute(): void {
  if (route.name !== 'action') return;
  const nextFieldFilter = parseActionViewFieldFilter(route.query.field_filter);
  if (!sameActionViewFieldFilter(activeCustomFilter.value, nextFieldFilter)) {
    activeCustomFilter.value = nextFieldFilter;
  }
  session.updateActiveActivityRuntimeQuery(normalizeActivityRuntimeRouteQuery(route.query));
}

function syncRouteListState(extra?: Record<string, unknown>): void {
  suppressNextRouteReload.value = true;
  const routeExtra = {
    ...(extra || {}),
    field_filter: serializeActionViewFieldFilter(activeCustomFilter.value),
  };
  routePresetRuntime.syncRouteListState(routeExtra);
  session.updateActiveActivityRuntimeQuery(buildActivityRuntimeRouteState({
    currentQuery: route.query,
    searchTerm: searchTerm.value,
    filterValue: filterValue.value,
    savedFilter: activeSavedFilterKey.value,
    groupBy: activeGroupByField.value,
    groupSampleLimit: groupSampleLimit.value,
    groupSort: groupSort.value,
    extra: routeExtra,
  }));
}

function syncRouteStateAndReload(extra?: Record<string, unknown>): void {
  suppressNextRouteReload.value = true;
  routePresetRuntime.syncRouteStateAndReload(extra);
}

function restartLoadWithRouteSync(extra?: Record<string, unknown>): Promise<void> | void {
  suppressNextRouteReload.value = true;
  return routePresetRuntime.restartLoadWithRouteSync(extra) as Promise<void> | void;
}

const {
  handleGroupSummaryPick,
  handleOpenGroupedRows,
  clearGroupSummaryDrilldown,
  handleGroupWindowPrev,
  handleGroupWindowNext,
  handleGroupSampleLimitChange,
  handleGroupSortChange,
  handleGroupCollapsedChange,
} = useActionViewGroupRuntime({
  activeGroupSummaryKey,
  activeGroupSummaryDomain,
  activeGroupByField,
  searchTerm,
  listOffset,
  listLimitOverride,
  contractLimit,
  groupWindowOffset,
  groupWindowPrevOffset,
  groupWindowNextOffset,
  groupSampleLimit,
  groupSort,
  listProfile,
  collapsedGroupKeys,
  groupPageOffsets,
  syncRouteStateAndReload,
  syncRouteListState,
  applyRoutePatchAndReload,
  applyGroupSharedState: (state) => {
    groupRuntimeCapsule.applySharedState(state);
  },
});

const {
  applyContractFilter,
  applySavedFilter,
  clearContractFilter,
  clearSavedFilter,
  applyGroupBy: applyGroupByRuntime,
  clearGroupBy: clearGroupByRuntime,
} = useActionViewFilterGroupRuntime({
  activeContractFilterKey,
  showMoreContractFilters,
  activeSavedFilterKey,
  showMoreSavedFilters,
  activeGroupByField,
  clearSelection,
  applyRoutePatchAndReload,
  applyGroupSharedState: (state) => {
    groupRuntimeCapsule.applySharedState(state);
  },
});

function applyGroupBy(field: string) {
  const normalized = String(field || '').trim();
  const found = routeGroupByChips.value.find((chip) => String((chip as Record<string, unknown>).field || '') === normalized) as Record<string, unknown> | undefined;
  const label = String(found?.label || '').trim();
  if (!label) return;
  activeGroupByDisplayLabel.value = label;
  applyGroupByRuntime(field);
}

function applyCustomGroupBy(payload: { key: string; label: string }) {
  applyBusinessListGroup(payload, activeGroupByDisplayLabel, applyGroupByRuntime);
}

function clearGroupBy() {
  clearBusinessListGroup(activeGroupByDisplayLabel, clearGroupByRuntime);
}

function applyCustomFilter(payload: ActionViewFieldFilterPayload) {
  activeCustomFilter.value = buildActionViewFieldFilter(payload);
  listOffset.value = 0;
  groupWindowOffset.value = 0;
  clearSelection();
  syncRouteStateAndReload();
}

function clearCustomFilter() {
  if (!activeCustomFilter.value) return;
  activeCustomFilter.value = null;
  listOffset.value = 0;
  groupWindowOffset.value = 0;
  clearSelection();
  syncRouteStateAndReload();
}

function clearAllListConditions() {
  clearBusinessListQueryState({ composing: toolbarSearchComposing, searchDraft: toolbarSearchDraft, searchTerm, filterValue, contractFilterKey: activeContractFilterKey, showMoreContractFilters, savedFilterKey: activeSavedFilterKey, showMoreSavedFilters, customFilter: activeCustomFilter, groupByField: activeGroupByField, groupByLabel: activeGroupByDisplayLabel, listOffset, groupWindowOffset, clearSelection, syncRoute: () => syncRouteListState({ preset_filter: undefined }), reload: () => void requestLoadPage() });
}

const {
  resolveEffectiveFilterDomain,
  resolveEffectiveFilterDomainRaw,
  resolveEffectiveRequestContext,
  resolveEffectiveRequestContextRaw,
  mergeContext,
  mergeActiveFilterDomain,
} = useActionViewRequestContextRuntime({
  routeDomainRaw: () => String(routeQueryMap.value.domain_raw || '').trim(),
  routeContextRaw: () => String(routeQueryMap.value.context_raw || '').trim(),
  routeContext: () => ({
    ...buildBusinessEntryRequestContext(routeQueryMap.value),
    ...resolveActionCollectionScopeContext(),
  }),
  menuId,
  activeField,
  filterValue,
  contractFilterChips,
  activeContractFilterKey,
  contractSavedFilterChips,
  activeSavedFilterKey,
  activeCustomFilterDomain,
  activeGroupSummaryDomain,
  contractGroupByChips: routeGroupByChips,
  activeGroupByField,
});
const { handleDeleteFavorite, handleSaveFavorite } = useActionViewFavoriteRuntime({
  actionId,
  actionContract,
  sceneKey,
  menuId,
  activeSavedFilterKey,
  resolvedModelRef,
  model,
  sortValue,
  customSearchCapabilities,
  contractSavedFilterChips,
  clearSavedFilter,
  requestLoadPage,
  resolveEffectiveFilterDomain,
  resolveEffectiveRequestContext,
});

const {
  handleGroupedRowsPageChange,
  hydrateGroupedRowsByOffset,
  normalizeGroupedRouteState,
} = useActionViewGroupedRowsRuntime({
  activeGroupByField,
  groupWindowOffset,
  collapsedGroupKeys,
  groupPageOffsets,
  groupedRows,
  groupSummaryItems,
  activeGroupSummaryKey,
  activeGroupSummaryDomain,
  groupSampleLimit,
  columns,
  listProfile,
  sortLabel,
  sortValue,
  routeQueryMap,
  resolvedModelRef,
  modelRef: model,
  actionMetaContext: () => {
    const context = actionMeta.value?.context;
    return context && typeof context === 'object' ? context as Record<string, unknown> : {};
  },
  resolveEffectiveRequestContext,
  resolveEffectiveRequestContextRaw,
  mergeContext,
  syncRouteListState,
  listRecordsRaw: listActionViewRecordsRaw,
});

const {
  reload,
  openFocusAction,
  executeHeaderAction,
} = useActionViewHeaderRuntime({
  batchMessage,
  pageText,
  syncRouteListState,
  load: requestLoadPage,
  resolveReloadTriggerPlan,
  resolveFocusActionPushState,
  resolveWorkspaceContextQuery,
  routerPush: (target) => router.push(target as never),
  executePageContractAction,
  router,
  pageActionIntent,
  pageActionTarget,
});

function openHierarchyAction(action: { key?: string; action_id?: number; menu_id?: number; route?: string }) {
  const routePath = String(action.route || '').trim();
  if (routePath) {
    void router.push(routePath);
    return;
  }
  const targetActionId = toPositiveInt(action.action_id);
  if (targetActionId) {
    void router.push({
      name: 'action',
      params: { actionId: targetActionId },
      query: { ...resolveWorkspaceContextQuery(), menu_id: toPositiveInt(action.menu_id) || undefined },
    });
    return;
  }
  if (action.key) void executeHeaderAction(action.key);
}

const {
  getActionType,
  isClientAction,
  isUrlAction,
  resolveNavigationUrl,
  redirectUrlAction,
  isWindowAction,
} = useActionViewActionMetaRuntime({
  actionUnsupportedCode: ErrorCodes.ACT_UNSUPPORTED_TYPE,
  configApiBaseUrl: config.apiBaseUrl,
  menuId,
  actionId,
  buildWorkbenchRouteTarget,
  resolveWorkbenchQuery,
  buildPathRouteTarget,
  resolveCarryQuery,
  resolveUrlUnsupportedRedirectState,
  resolvePortalSelfRedirectState,
  routerReplace: async (target) => router.replace(target as never),
  openWindow: (url, target) => {
    window.open(url, target, 'noopener,noreferrer');
  },
  assignLocation: (url) => {
    window.location.assign(url);
  },
});

const { runContractAction } = useActionViewActionRuntime({
  selectedIds,
  batchBusy,
  batchMessage,
  pageText,
  load: requestLoadPage,
  sessionLoadAppInit: () => session.loadAppInit(),
  recordIntentTrace: (payload) => session.recordIntentTrace(payload),
  resolveActionContextRecordId: () => {
    const fromRoute = toPositiveInt(route.query.res_id);
    if (fromRoute) return fromRoute;
    const fromContract = toPositiveInt(actionContract.value?.snapshot.dataContract.mainData.id);
    if (fromContract) return fromContract;
    return null;
  },
  resolveOpenNavigation: (input) => resolveContractActionOpenNavigation({ actionId: input.actionId, url: input.url }),
  buildRouteTarget: (navigation) => buildContractActionRouteTarget({
    nextActionId: typeof navigation === 'number' ? navigation : navigation.nextActionId,
    entryTarget: typeof navigation === 'number' ? null : navigation.entryTarget,
    carryQuery: resolveCarryQuery(),
    currentModel: resolvedModelRef.value || model.value || '',
    responseQuery: typeof navigation === 'number' ? null : navigation.query,
    menuId: menuId.value,
    keepSceneRoute: keepSceneRoute.value,
    routePath: route.path,
  }),
  routerPush: async (target) => {
    const resolved = router.resolve(target as never);
    const rawActionId = resolved.query.action_id ?? resolved.params.actionId;
    const navActionId = toPositiveInt(typeof rawActionId === 'string' ? rawActionId : '');
    if (navActionId) grantButtonNavigationAuthority(navActionId, resolved.fullPath);
    return router.push(target as never);
  },
  resolveNavigationUrl,
  openWindow: (url, target) => {
    window.open(url, target, 'noopener,noreferrer');
  },
  resolveMissingOpenTargetMessage: (text) => resolveContractActionMissingOpenTargetMessage(text),
  resolveExecIds: resolveContractActionExecIds,
  resolveRunIds: resolveContractActionRunIds,
  resolveCounters: resolveContractActionCounters,
  resolveDoneMessage: resolveContractActionDoneMessage,
  resolveRequiresRecordContextMessage: resolveContractActionRequiresRecordContextMessage,
  resolveSelectionBlockMessage: resolveContractActionSelectionBlockMessage,
  resolveMissingModelMessage: resolveContractActionMissingModelMessage,
  executeProjectionRefresh: async (payload) => {
    await executeProjectionRefresh(payload as unknown as {
      policy: ProjectionRefreshPolicy;
      refreshScene: () => Promise<void>;
      refreshWorkbench: () => Promise<void>;
      refreshRoleSurface: () => Promise<void>;
      recordTrace: (input: { intent: string; writeMode: string; latencyMs?: number }) => void;
    });
  },
  executeSceneMutation,
  executeButton,
  buildButtonRequest: buildContractActionButtonRequest,
  resolveResponseNavigation: resolveContractActionResponseNavigation,
  shouldNavigate: shouldNavigateContractAction,
});

const loadAssigneeOptions = async () => {};

const {
  beginActionViewLoad,
  handleActionViewLoadCatch,
} = useActionViewLoadLifecycleRuntime();

const {
  buildLoadBeginInput,
} = useActionViewLoadBeginInputRuntime({
  staticInput: () => ({
    applyActionViewLoadResetState,
    resetInput: {
      showMoreContractActions,
      showMoreSavedFilters,
      showMoreGroupBy,
      status,
      traceId,
      lastIntent,
      lastWriteMode,
      lastLatencyMs,
      contractViewType,
      actionContract,
      resolvedModelRef,
      contractLimit,
      records,
      groupedRows,
      groupSummaryItems,
      groupWindowCount,
      groupWindowTotal,
      groupWindowStart,
      groupWindowEnd,
      groupWindowId,
      groupQueryFingerprint,
      groupWindowDigest,
      groupWindowIdentityKey,
      groupWindowPrevOffset,
      groupWindowNextOffset,
      columns,
      kanbanFields,
      kanbanPrimaryFields,
      kanbanSecondaryFields,
      kanbanStatusFields,
      kanbanTitleFieldHint,
      advancedFields,
    },
    clearError,
    actionId,
    resolveLoadMissingActionIdErrorState,
    resolveLoadMissingActionApplyState,
    currentErrorMessage: () => error.value?.message || '',
    setError,
    deriveListStatus,
    status,
  }),
});

const {
  executeLoadBeginPhase,
} = useActionViewLoadBeginPhaseRuntime({
  beginActionViewLoad: beginActionViewLoad as (input: Record<string, unknown>) => { startedAt: number; shouldReturn: boolean },
  buildLoadBeginInput,
});

const {
  executeLoadDataRequest,
} = useActionViewLoadRequestRuntime();

const {
  applyLoadSuccess,
} = useActionViewLoadSuccessRuntime();

const {
  executeLoadSuccessPhase,
} = useActionViewLoadSuccessPhaseRuntime({
  applyLoadSuccess: applyLoadSuccess as (input: Record<string, unknown>) => Promise<void>,
  staticInput: {
    resolveEffectiveFilterDomainRaw,
    pageText,
    restartLoadWithRouteSync,
    syncRouteListState,
    normalizeGroupedRouteState,
    hydrateGroupedRowsByOffset,
    deriveListStatus,
    readTotalFromListResult,
    buildGroupKey,
    normalizeGroupPageOffset,
    resolveActionViewGroupPagingState,
    resolveGroupPagingIdentityApplyState,
    resolveActionViewRouteSnapshot,
    resolveLoadGroupRouteSyncPlan,
    resolveLoadRouteResetApplyState,
    resolveLoadGroupRouteSyncPatch,
    resolveLoadRouteSyncApplyState,
    resolveLoadListTotalApplyState,
    resolveLoadSuccessRecordsState,
    resolveLoadGroupSummaryApplyState,
    resolveLoadSuccessGroupSummaryState,
    resolveLoadSuccessWindowApplyState,
    resolveWindowMetricsApplyState,
    resolveLoadGroupedRowsApplyState,
    resolveLoadSuccessGroupedRowsState,
    resolveLoadFinalizeApplyState,
    resolveLoadFinalizeSummaryKeyState,
    resolveLoadFinalizeSelectedIdsState,
    resolveLoadFinalizeColumnsState,
    resolveLoadFinalizeStatusState,
    resolveLoadTraceApplyState,
    resolveLoadFinalizeTraceTimingState,
    groupWindowOffsetRef: groupWindowOffset,
    groupWindowIdRef: groupWindowId,
    groupQueryFingerprintRef: groupQueryFingerprint,
    groupWindowDigestRef: groupWindowDigest,
    groupWindowIdentityKeyRef: groupWindowIdentityKey,
    groupPageOffsetsRef: groupPageOffsets,
    collapsedGroupKeysRef: collapsedGroupKeys,
    listTotalCountRef: listTotalCount,
    listAggregatesRef: listAggregates,
    recordsRef: records,
    groupSummaryItemsRef: groupSummaryItems,
    groupWindowCountRef: groupWindowCount,
    groupWindowStartRef: groupWindowStart,
    groupWindowEndRef: groupWindowEnd,
    groupWindowTotalRef: groupWindowTotal,
    groupWindowNextOffsetRef: groupWindowNextOffset,
    groupWindowPrevOffsetRef: groupWindowPrevOffset,
    groupedRowsRef: groupedRows,
    activeGroupSummaryKeyRef: activeGroupSummaryKey,
    selectedIdsRef: selectedIds,
    columnsRef: columns,
    statusRef: status,
    traceIdRef: traceId,
    lastTraceIdRef: lastTraceId,
    lastLatencyMsRef: lastLatencyMs,
  },
});

const {
  executeLoadCatchPhase,
} = useActionViewLoadCatchPhaseRuntime({
  handleActionViewLoadCatch,
  staticInput: {
    setError,
    errorMessage: () => error.value?.message || '',
    errorTraceId: () => (error.value as { traceId?: string } | null)?.traceId || '',
    resolveLoadCatchState,
    resolveLoadCatchListTotalState,
    resolveLoadCatchTraceApplyState,
    resolveLoadCatchStatusApplyInput,
    resolveLoadCatchLatencyState,
    deriveListStatus,
    listTotalCount,
    traceId,
    lastTraceId,
    status,
    lastLatencyMs,
  },
});

const {
  executeLoadPreflight,
} = useActionViewLoadPreflightRuntime();

const {
  applyLoadPreflightContinueState,
  applyLoadPreflightBlockedState,
} = useActionViewLoadPreflightApplyRuntime();

const {
  buildLoadPreflightInput,
} = useActionViewLoadPreflightInputRuntime({
  staticInput: () => ({
    sessionMenuTree: session.menuTree,
    routeViewModeRaw: routeQueryMap.value.view_mode,
    routeFilterRaw: routeQueryMap.value.preset_filter,
    routeSavedFilterRaw: routeQueryMap.value.saved_filter,
    routeGroupByRaw: routeQueryMap.value.group_by,
    routeGroupClearedRaw: routeQueryMap.value.group_by_cleared,
    routeGroupValueRaw: routeQueryMap.value.group_value,
    sceneReadyDefaultSortRaw: '',
    sceneDefaultSortRaw: '',
    sessionCapabilities: session.capabilities,
    sessionCapabilityCatalog: session.capabilityCatalog,
    currentSortRaw: sortValue.value,
    activeContractFilterKey: activeContractFilterKey.value,
    activeSavedFilterKey: activeSavedFilterKey.value,
    activeGroupByField: activeGroupByField.value,
    contractSavedFilterChips: contractSavedFilterChips.value,
    contractGroupByChips: routeGroupByChips.value,
    currentPreferredViewModeRaw: preferredViewMode.value,
    buildWorkbenchRouteTarget,
    resolveWorkbenchQuery,
    buildModelFormRouteTarget,
    resolveCarryQuery,
    extractActionResId,
    resolveAction: (menuTree, nextActionId, currentAction) => resolveAction(
      menuTree,
      nextActionId,
      { ...(currentAction || {}), menu_id: menuId.value || currentAction?.menu_id },
      {
        sceneKey: sceneKey.value || undefined,
        menuId: menuId.value || currentAction?.menu_id,
        viewType: String(routeQueryMap.value.view_mode || '').trim() || undefined,
        contextRaw: String(routeQueryMap.value.context_raw || '').trim() || undefined,
        previewToken: String(routeQueryMap.value.preview_token || '').trim() || undefined,
        previewRoleKey: String(routeQueryMap.value.preview_role_key || '').trim() || undefined,
      },
    ),
    setActionMeta: (meta: Record<string, unknown>) => session.setActionMeta(meta),
    resolveContractViewMode,
    resolveActionViewType,
    resolvePreferredActionViewMode,
    resolveRouteSelectionState,
    resolveRouteSelectionApplyState,
    resolveContractAccessPolicy,
    resolveContractReadRight,
    resolveLoadPreflightContractFlags,
    resolveContractFlagApplyState,
    resolveLoadContractReadRedirectPayload,
    resolveCapabilityMissingRedirectTarget,
    isUrlAction,
    redirectUrlAction,
    extractListOrderFromContract,
    resolveLoadPreflightSortValue,
    resolveLoadPreflightContractLimit,
    evaluateCapabilityPolicy,
    resolveLoadCapabilityRedirectPayload,
    resolveModelFromContract,
    resolveActionViewResolvedModel,
    isClientAction,
    isWindowAction,
    getActionType,
    resolveLoadMissingModelRedirectDecision,
    resolveMissingModelRedirectTarget,
    resolveLoadFormActionResId,
    resolveLoadMissingContractViewTypeErrorState,
    resolveLoadMissingViewTypeApplyState,
    resolveLoadMissingResolvedModelErrorState,
    resolveLoadMissingResolvedModelApplyState,
    capabilityMissingCode: ErrorCodes.CAPABILITY_MISSING,
  }),
});

const {
  applyLoadPreflightContinue,
  applyLoadPreflightBlocked,
} = useActionViewLoadPreflightApplyBoundRuntime({
  applyLoadPreflightContinueState,
  applyLoadPreflightBlockedState,
  contractViewTypeRef: contractViewType,
  actionContractRef: actionContract,
  preferredViewModeRef: preferredViewMode,
  activeContractFilterKeyRef: activeContractFilterKey,
  activeSavedFilterKeyRef: activeSavedFilterKey,
  activeGroupByFieldRef: activeGroupByField,
  contractReadAllowedRef: contractReadAllowed,
  contractWarningCountRef: contractWarningCount,
  contractDegradedRef: contractDegraded,
  contractLimitRef: contractLimit,
  sortValueRef: sortValue,
  resolvedModelRef,
  setActionMeta: (payload) => {
    session.setActionMeta(payload);
  },
  setError,
  deriveListStatus: deriveListStatus as (input: string) => 'loading' | 'ok' | 'empty' | 'error',
  statusRef: status as unknown as Ref<'loading' | 'ok' | 'empty' | 'error'>,
});

const {
  executeLoadPreflightPhase,
} = useActionViewLoadPreflightPhaseRuntime({
  executeLoadPreflight: executeLoadPreflight as (input: Record<string, unknown>) => Promise<Record<string, unknown>>,
  buildLoadPreflightInput,
  applyLoadPreflightBlocked,
  applyLoadPreflightContinue,
  handleRedirect: async (target) => {
    await router.replace(target as never);
  },
});

const {
  applyLoadRequestBlockedState,
} = useActionViewLoadRequestGuardRuntime();

const {
  applyLoadRequestBlocked,
} = useActionViewLoadRequestBlockedApplyRuntime({
  applyLoadRequestBlockedState,
  setError,
  deriveListStatus,
  statusRef: status,
});

const {
  buildLoadRequestDynamicInput,
} = useActionViewLoadRequestDynamicInputRuntime();

const {
  executeLoadRequestPhase,
} = useActionViewLoadRequestPhaseRuntime();

const {
  executeLoadMainPhase,
} = useActionViewLoadMainPhaseRuntime();

const {
  buildLoadMainPhaseInput,
} = useActionViewLoadMainPhaseInputRuntime({
  staticInput: () => ({
    isLoadCurrent: (loadGeneration: number) => isActionViewLoadLeaseCurrent({
      loadGeneration,
      latestLoadGeneration,
      isComponentActive: isComponentActive.value,
      instanceActivityRouteKey: instanceActivityRouteKey.value,
      currentActivityRouteKey: currentActionActivityRouteKey(),
    }),
    actionId: actionId.value,
    actionMeta: actionMeta.value as Record<string, unknown> | null,
    routeQueryMap: routeQueryMap.value,
    viewMode: viewMode.value,
    searchTerm: searchTerm.value,
    sortLabel: sortLabel.value,
    activeGroupByField: activeGroupByField.value,
    listOffset: listOffset.value,
    groupWindowOffset: groupWindowOffset.value,
    groupSampleLimit: groupSampleLimit.value,
    contractLimit: contractLimit.value,
    groupPageOffsets: groupPageOffsets.value,
    sceneFiltersRaw: scene.value?.filters,
    executeLoadPreflightPhase,
    executeLoadRequestPhase,
    executeLoadDataRequest,
    buildLoadRequestInput,
    buildLoadRequestDynamicInput,
    resolveLoadDynamicState: () => ({
      viewMode: viewMode.value,
      searchTerm: searchTerm.value,
      sortLabel: sortLabel.value,
      activeGroupByField: activeGroupByField.value,
      listOffset: listOffset.value,
      groupWindowOffset: groupWindowOffset.value,
      groupSampleLimit: groupSampleLimit.value,
      contractLimit: listLimitOverride.value > 0 ? listLimitOverride.value : contractLimit.value,
      groupPageOffsets: groupPageOffsets.value,
    }),
    applyLoadRequestBlocked,
    executeLoadSuccessPhase,
    executeLoadCatchPhase,
    buildLoadSuccessDynamicInput,
    buildLoadSuccessPhaseInput,
  }),
});

const {
  buildLoadRequestInput,
} = useActionViewLoadRequestInputRuntime({
  staticInput: () => ({
    sceneReadyColumns: [],
    listProfile: listProfile.value,
    actionId: actionId.value,
    resolveEffectiveFilterDomainRaw,
    resolveEffectiveFilterDomain,
    resolveEffectiveRequestContext,
    resolveEffectiveRequestContextRaw,
    mergeSceneDomain,
    mergeActiveFilterDomain,
    mergeContext,
    extractColumnsFromContract,
    convergeColumnsForSurface,
    extractKanbanFields,
    extractKanbanProfile,
    extractAdvancedViewFields,
    resolveRequestedFields,
    uniqueFields,
    resolveLoadKanbanFieldApplyState,
    resolveLoadPreflightFieldFlags,
    loadAssigneeOptions,
    resolveLoadRequestedFieldsApplyState,
    resolveLoadMissingTreeColumnsErrorState,
    resolveLoadMissingColumnsApplyState,
    resolveLoadDomainStateApply,
    resolveLoadContextStateApply,
    resolveLoadRequestPayloadState,
    listRecordsRaw: listActionViewRecordsRaw,
    currentErrorMessage: () => error.value?.message || '',
    warn: (message: string, payload: Record<string, unknown>) => {
      logger.warn(message, payload);
    },
    advancedFieldsRef: advancedFields,
    kanbanFieldsRef: kanbanFields,
    kanbanTitleFieldHintRef: kanbanTitleFieldHint,
    kanbanPrimaryFieldsRef: kanbanPrimaryFields,
    kanbanSecondaryFieldsRef: kanbanSecondaryFields,
    kanbanStatusFieldsRef: kanbanStatusFields,
    kanbanMetricFieldsRef: kanbanMetricFields,
    kanbanQuickActionCountRef: kanbanQuickActionCount,
    hasActiveFieldRef: hasActiveField,
    hasAssigneeFieldRef: hasAssigneeField,
  }),
});

const {
  buildLoadSuccessDynamicInput,
} = useActionViewLoadSuccessDynamicInputRuntime({
  staticInput: () => ({
    isLoadCurrent: (loadGeneration: number) => isActionViewLoadLeaseCurrent({
      loadGeneration,
      latestLoadGeneration,
      isComponentActive: isComponentActive.value,
      instanceActivityRouteKey: instanceActivityRouteKey.value,
      currentActivityRouteKey: currentActionActivityRouteKey(),
    }),
    routeQueryMap: routeQueryMap.value,
    routeGroupValueRaw: routeQueryMap.value.group_value,
    activeGroupByField: activeGroupByField.value,
    groupSampleLimit: groupSampleLimit.value,
  }),
});
const {
  buildLoadSuccessPhaseInput,
} = useActionViewLoadSuccessPhaseInputRuntime();
const {
  executeLoadMainBound,
} = useActionViewLoadMainBoundRuntime({
  buildLoadMainPhaseInput: (input) => buildLoadMainPhaseInput(input),
  executeLoadMainPhase: (input) => executeLoadMainPhase(input as Parameters<typeof executeLoadMainPhase>[0]),
});
const {
  executeLoad,
} = useActionViewLoadBoundRuntime({
  executeLoadBeginPhase,
  executeLoadMainBound,
});

const {
  loadPage,
} = useActionViewLoadFacadeRuntime({
  executeLoad,
});
loadPageInvoker = loadPage;

const {
  handleSearch,
  handleSort,
  handleFilter,
} = useActionViewTriggerRuntime({
  searchTerm,
  sortValue,
  filterValue,
  listOffset,
  groupWindowOffset,
  syncRouteListState,
  load: requestLoadPage,
  clearSelection,
});

function onToolbarSearchInput(value: string): void {
  toolbarSearchDraft.value = String(value || '');
}

function onToolbarSearchCompositionStart(): void {
  toolbarSearchComposing.value = true;
}

/**
 * Resolves the committed composition text from a DOM `CompositionEvent` or a `{ e }`
 * context wrapper. An unresolvable shape returns `null` so the draft is kept: a bad
 * event must never clear text the user just committed.
 */
function toolbarCompositionCommittedValue(event: unknown): string | null {
  if (typeof event === 'string') return event;
  const record = (event ?? null) as { target?: unknown; e?: { target?: unknown } } | null;
  for (const candidate of [record?.target, record?.e?.target]) {
    if (candidate && typeof candidate === 'object' && typeof (candidate as HTMLInputElement).value === 'string') {
      return (candidate as HTMLInputElement).value;
    }
  }
  return null;
}

function onToolbarSearchCompositionEnd(event: unknown): void {
  toolbarSearchComposing.value = false;
  const value = toolbarCompositionCommittedValue(event);
  if (value !== null) toolbarSearchDraft.value = value;
}

function submitToolbarSearch(): void {
  if (toolbarSearchComposing.value) return;
  handleSearch(toolbarSearchDraft.value || '');
}

function clearToolbarSearch(): void {
  toolbarSearchComposing.value = false;
  toolbarSearchDraft.value = '';
  handleSearch('');
}

watch(
  searchTerm,
  (value) => {
    if (toolbarSearchComposing.value) return;
    toolbarSearchDraft.value = value || '';
  },
  { immediate: true },
);

function handleListPageChange(offset: number): void {
  persistCollectionOffset(offset);
  clearSelection();
}

const listPageSizeOptions = computed(() => resolveActionViewPageSizeOptions(actionContract.value));
const listPageSizeRange = computed(() => resolveActionViewPageSizeRange(actionContract.value));

function handleListPageLimitChange(limit: number): void {
  const normalized = Math.trunc(Number(limit));
  // 可选集合由契约声明；前端只接受声明内的值，不自造范围或夹取。
  if (!Number.isFinite(normalized) || !listPageSizeOptions.value.includes(normalized)) return;
  listLimitOverride.value = normalized;
  contractLimit.value = normalized;
  listOffset.value = 0;
  clearSelection();
  void requestLoadPage();
}

let listColumnSaveSeq = 0;
let listColumnSaveQueue: Promise<void> = Promise.resolve();
let listColumnSaveStatusTimer: number | null = null;

function setListColumnSaveStatus(status: 'idle' | 'saving' | 'saved' | 'error') {
  listColumnSaveStatus.value = status;
  if (listColumnSaveStatusTimer) {
    window.clearTimeout(listColumnSaveStatusTimer);
    listColumnSaveStatusTimer = null;
  }
  if (status === 'saved') {
    listColumnSaveStatusTimer = window.setTimeout(() => {
      if (listColumnSaveStatus.value === 'saved') {
        listColumnSaveStatus.value = 'idle';
      }
      listColumnSaveStatusTimer = null;
    }, 2500);
  }
}

function listColumnPreferenceAuthorityIdentity() {
  return JSON.stringify([currentContextEpoch(), session.user?.id, session.recordContext, session.roleSurface]);
}

function clearListColumnPreference() {
  setListColumnSaveStatus('idle');
  listColumnVisibility.value = {};
  listColumnOrder.value = [];
  listColumnWidths.value = {};
}

function applyListColumnPreference(stored: ListColumnPreference) {
  const preference = projectStoredListPreference(stored, listProfile.value?.preference_policy, listColumnOptions.value.map(column => column.name));
  const visible = Array.isArray(preference.visible_columns) ? preference.visible_columns.map((item) => String(item || '').trim()).filter(Boolean) : [];
  const hidden = Array.isArray(preference.hidden_columns) ? preference.hidden_columns.map((item) => String(item || '').trim()).filter(Boolean) : [];
  const columnOrder = Array.isArray(preference.column_order) ? preference.column_order.map((item) => String(item || '').trim()).filter(Boolean) : [];
  const columnWidthsRaw = preference.column_widths && typeof preference.column_widths === 'object' ? preference.column_widths as Record<string, unknown> : {};
  const columnWidths = Object.entries(columnWidthsRaw).reduce<Record<string, number>>((acc, [name, width]) => {
    const normalizedName = String(name || '').trim();
    const normalizedWidth = normalizeListColumnWidth(width);
    if (normalizedName && normalizedWidth) acc[normalizedName] = normalizedWidth;
    return acc;
  }, {});
  const preferencePolicy = listProfile.value?.preference_policy || {};
  const allowVisibility = preferencePolicy.allow_visibility !== false;
  const allowOrder = preferencePolicy.allow_order !== false;
  const allowWidth = preferencePolicy.allow_width !== false;
  const lockedColumns = new Set(
    (Array.isArray(preferencePolicy.locked_columns) ? preferencePolicy.locked_columns : [])
      .map((item) => String(item || '').trim())
      .filter(Boolean),
  );
  const next: Record<string, boolean> = {};
  if (allowVisibility) {
    visible.forEach((name) => { next[name] = true; });
    hidden.forEach((name) => {
      if (!lockedColumns.has(name)) {
        next[name] = false;
      }
    });
  }
  listColumnVisibility.value = next;
  listColumnOrder.value = allowOrder ? columnOrder : [];
  listColumnWidths.value = allowWidth ? columnWidths : {};
}

const listColumnPreferenceRuntime = createScopedPreferenceRuntime({
  waitForWrites: () => listColumnSaveQueue.catch(() => {}),
  load: async (scope: typeof listColumnPreferenceScope.value) => {
    const result = await getUserViewPreference(scope, 'stored');
    return readStoredListPreference(result);
  },
  apply: applyListColumnPreference,
  clear: clearListColumnPreference,
  onError: (err) => setError(err instanceof Error ? err : new Error(String(err)), String(err)),
});

function normalizeListColumnWidth(value: unknown) {
  const parsed = Number(value || 0);
  if (!Number.isFinite(parsed) || parsed <= 0) return 0;
  return Math.min(Math.max(Math.trunc(parsed), 80), 640);
}

function buildListColumnPreference(visibility: Record<string, boolean>, columnOrder: string[], columnWidths: Record<string, number>) {
  const preferencePolicy = listProfile.value?.preference_policy || {};
  const allowVisibility = preferencePolicy.allow_visibility !== false;
  const allowOrder = preferencePolicy.allow_order !== false;
  const allowWidth = preferencePolicy.allow_width !== false;
  const columnNames = listColumnOptions.value.map((column) => column.name);
  const columnNameSet = new Set(columnNames);
  const visibleColumns = allowVisibility ? columnNames.filter((name) => visibility[name] === true) : [];
  const hiddenColumns = allowVisibility ? columnNames.filter((name) => visibility[name] === false) : [];
  const orderedColumns = (allowOrder ? columnOrder : [])
    .map((name) => String(name || '').trim())
    .filter((name, index, rows) => Boolean(name) && columnNameSet.has(name) && rows.indexOf(name) === index);
  const normalizedWidths = (allowWidth ? Object.entries(columnWidths || {}) : []).reduce<Record<string, number>>((acc, [name, width]) => {
    const normalizedName = String(name || '').trim();
    const normalizedWidth = normalizeListColumnWidth(width);
    if (normalizedName && columnNameSet.has(normalizedName) && normalizedWidth) acc[normalizedName] = normalizedWidth;
    return acc;
  }, {});
  return {
    visible_columns: visibleColumns,
    hidden_columns: hiddenColumns,
    column_order: orderedColumns,
    column_widths: normalizedWidths,
  };
}

async function handleListColumnVisibilityChange(payload: { visibility: Record<string, boolean> }): Promise<void> {
  const next = payload.visibility || {};
  const policy = listProfile.value?.preference_policy;
  if (policy?.allow_visibility === false || Object.keys(next).some((field) =>
    next[field] !== listColumnVisibility.value[field] && listColumnVisibilityBlockReason(policy, field))) return;
  listColumnVisibility.value = { ...next };
  await persistListColumnPreference('[list-columns] failed to save preference');
}

async function handleListColumnOrderChange(payload: { columnOrder: string[] }): Promise<void> {
  if (listProfile.value?.preference_policy?.allow_order === false) return;
  const next = Array.isArray(payload.columnOrder) ? payload.columnOrder.map((item) => String(item || '').trim()).filter(Boolean) : [];
  listColumnOrder.value = next;
  await persistListColumnPreference('[list-columns] failed to save column order preference');
}

async function handleListColumnWidthsChange(payload: { columnWidths: Record<string, number> }): Promise<void> {
  const next = Object.entries(payload.columnWidths || {}).reduce<Record<string, number>>((acc, [name, width]) => {
    const normalizedName = String(name || '').trim();
    const normalizedWidth = normalizeListColumnWidth(width);
    if (normalizedName && normalizedWidth) acc[normalizedName] = normalizedWidth;
    return acc;
  }, {});
  listColumnWidths.value = next;
  await persistListColumnPreference('[list-columns] failed to save column width preference');
}

async function persistListColumnPreference(errorMessage: string): Promise<void> {
  const saveSeq = ++listColumnSaveSeq;
  const preference = buildListColumnPreference(listColumnVisibility.value, listColumnOrder.value, listColumnWidths.value);
  listColumnPreferenceRuntime.edit(preference);
  const owner = listColumnPreferenceRuntime.capture();
  setListColumnSaveStatus('saving');
  const authority = listColumnPreferenceAuthorityIdentity();
  const request = enqueuePreferenceWrite(
    listColumnSaveQueue,
    () => setUserViewPreference(owner.scope, preference),
    () => listColumnPreferenceAuthorityIdentity() === authority,
  );
  listColumnSaveQueue = request;
  try {
    await request;
    if (owner.isCurrent() && saveSeq === listColumnSaveSeq) {
      setListColumnSaveStatus('saved');
    }
  } catch (err) {
    if (owner.isCurrent() && saveSeq === listColumnSaveSeq) {
      setListColumnSaveStatus('error');
    }
    logger.warn(errorMessage, err);
  }
}

async function handleListColumnPreferencesReset(): Promise<void> {
  listColumnVisibility.value = {};
  listColumnOrder.value = [];
  listColumnWidths.value = {};
  await persistListColumnPreference('[list-columns] failed to reset column preferences');
}

async function handleToggleRecordFavorite(row: Record<string, unknown>, field: string, nextValue: boolean): Promise<void> {
  const targetModel = String(resolvedModelRef.value || model.value || '').trim();
  const recordId = Number(row.id || 0);
  const option = listColumnOptions.value.find((column) => column.name === field);
  const mutation = option?.mutation || {};
  const mutationOperation = String(mutation.operation || '').trim();
  const mutationField = String(mutation.field || field || '').trim();
  if (!targetModel || !recordId || mutationOperation !== 'record_write' || mutationField !== field) return;
  const previousValue = row[field];
  row[field] = nextValue;
  try {
    await writeActionViewRecord({
      model: targetModel,
      ids: [recordId],
      vals: { [mutationField]: nextValue },
      context: {},
    });
  } catch (err) {
    row[field] = previousValue;
    logger.warn('[list-field-mutation] failed to save field state', err);
  }
}

watch(
  () => ({
    identity: isComponentActive.value ? JSON.stringify([
      listColumnPreferenceScope.value,
      listColumnPreferenceAuthorityIdentity(),
    ]) : '',
    scope: { ...listColumnPreferenceScope.value },
    contractKey: listProfile.value ? JSON.stringify([
      listColumnOptions.value.map((column) => column.name),
      listProfile.value.preference_policy,
    ]) : null,
  }),
  ({ identity, scope, contractKey }) => {
    listColumnPreferenceRuntime.sync(scope.action_id || scope.model ? identity : '', scope, contractKey);
  },
  { immediate: true },
);

const {
  clearSelection: selectionRuntimeClearSelection,
  handleToggleSelection,
  handleToggleSelectionAll,
  buildIfMatchMap,
  buildIdempotencyKey,
} = useActionViewSelectionRuntime({
  selectedIds,
  selectedAssigneeId,
  records,
  resolveTargetModel: () => resolvedModelRef.value || model.value || '',
});
clearSelectionInvoker = selectionRuntimeClearSelection;

const {
  selectionActions,
  handleSelectionAction,
} = useActionViewSelectionActionRuntime({
  capabilities: collectionCapabilities,
  allowedBatchActions,
  batchPolicy,
  activeField,
  selectedIds,
  batchBusy,
  batchMessage,
  batchConfirmationRef,
  columns,
  listColumnOptions,
  listColumnVisibility,
  contractColumnLabels,
  contractActions: contractActionButtons,
  text: toolbarUiLabel,
  resolveTargetModel: () => resolvedModelRef.value || model.value || '',
  resolveEffectiveRequestContext,
  buildIfMatchMap,
  buildIdempotencyKey,
  clearSelection,
  reload: () => requestLoadPage(),
  runDeclaredAction: (action) => { void runContractAction(action); },
});

const {
  collectionActions,
  handleCollectionAction,
} = useActionViewCollectionActionRuntime({
  capabilities: collectionCapabilities,
  busy: batchBusy,
  message: batchMessage,
  importWizardRef,
  text: toolbarUiLabel,
  resolveTargetModel: () => resolvedModelRef.value || model.value || '',
  resolveEffectiveRequestContext,
  buildIdempotencyKey,
  reload: () => requestLoadPage(),
});

const { redirectMenuOnlyRouteIfNeeded } = useActionViewMenuRedirectRuntime({
  actionId,
  menuId,
  route,
  router,
  session,
  keepSceneRoute,
  resolveMenuCarryQuery,
});

onMounted(async () => {
  const requestedRouteFullPath = route.fullPath;
  captureInstanceRouteSnapshot();
  renderErrorMessage.value = '';
  applyRoutePreset();
  if (await redirectMenuOnlyRouteIfNeeded()) {
    return;
  }
  await requestLoadPage();
  settleCurrentActionActivityPage(requestedRouteFullPath);
  retainedRouteFullPath.value = requestedRouteFullPath;
  restoreCollectionScroll();
  if (typeof window !== 'undefined') {
    window.addEventListener(RECORD_CONTEXT_CHANGED_EVENT, handleRecordContextChanged);
  }
});

onActivated(() => {
  isComponentActive.value = true;
  if (!captureInstanceRouteSnapshot()) return;
  restoreCollectionScroll();
  // A kept-alive action tab can be reopened with a different domain/context
  // (for example from a record-level object action).  Its route watcher runs
  // while deactivated and intentionally does no work, so refresh the contract
  // on activation when the authoritative route changed.
  if (instanceActivityRouteKey.value && retainedRouteFullPath.value !== route.fullPath) {
    const requestedRouteFullPath = route.fullPath;
    renderErrorMessage.value = '';
    clearSelection();
    applyRoutePreset();
    updateActivityRuntimeQueryFromRoute();
    void Promise.resolve(requestLoadPage()).then(() => {
      settleCurrentActionActivityPage(requestedRouteFullPath);
      retainedRouteFullPath.value = requestedRouteFullPath;
    });
  } else if (retainedRouteFullPath.value && status.value !== 'loading') void requestLoadPage();
});

onDeactivated(() => {
  isComponentActive.value = false;
});

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener(RECORD_CONTEXT_CHANGED_EVENT, handleRecordContextChanged);
  }
  if (listColumnSaveStatusTimer) {
    window.clearTimeout(listColumnSaveStatusTimer);
    listColumnSaveStatusTimer = null;
  }
});

onErrorCaptured((err, instance, info) => {
  const message = err instanceof Error ? err.message : String(err || 'unknown render error');
  renderErrorDefect.value = consumerDefectFromError(err) || consumerErrorDefect(err, {
    stage: info,
    consumer: 'ActionView',
    componentTrace: consumerComponentTrace(instance),
  });
  renderErrorMessage.value = `ActionView render error: ${message}`;
  logger.error('[ActionView] render failed', err);
  return false;
});

watch(
  () => [route.fullPath, status.value] as const,
  ([requestedRouteFullPath]) => {
    settleCurrentActionActivityPage(requestedRouteFullPath);
  },
  { immediate: true },
);

watch(
  () => route.fullPath,
  async () => {
    const requestedRouteFullPath = route.fullPath;
    const currentKey = currentActionActivityRouteKey();
    if (instanceActivityRouteKey.value && currentKey !== instanceActivityRouteKey.value) return;
    if (!isComponentActive.value) return;
    captureInstanceRouteSnapshot();
    if (suppressNextRouteReload.value) {
      suppressNextRouteReload.value = false;
      applyRoutePreset();
      updateActivityRuntimeQueryFromRoute();
      retainedRouteFullPath.value = requestedRouteFullPath;
      return;
    }
    if (retainedRouteFullPath.value === requestedRouteFullPath && status.value !== 'idle' && status.value !== 'loading') {
      applyRoutePreset();
      updateActivityRuntimeQueryFromRoute();
      return;
    }
    renderErrorMessage.value = '';
    listOffset.value = Math.max(0, Math.trunc(Number(route.query.list_offset || 0)));
    clearSelection();
    applyRoutePreset();
    updateActivityRuntimeQueryFromRoute();
    if (await redirectMenuOnlyRouteIfNeeded()) {
      return;
    }
    void Promise.resolve(requestLoadPage()).then(() => {
      settleCurrentActionActivityPage(requestedRouteFullPath);
      retainedRouteFullPath.value = requestedRouteFullPath;
    });
  },
);

watch(
  () => route.query,
  () => {
    const currentKey = currentActionActivityRouteKey();
    if (instanceActivityRouteKey.value && currentKey !== instanceActivityRouteKey.value) return;
    if (!isComponentActive.value) return;
    captureInstanceRouteSnapshot();
    updateActivityRuntimeQueryFromRoute();
  },
  { deep: true, immediate: true },
);

watch(
  () => Number(session.recordContext?.selected?.id || 0),
  () => {
    if (!isComponentActive.value) return;
    refreshForRecordContextChange();
  },
);

function handleRecordContextChanged(): void {
  if (!isComponentActive.value) return;
  refreshForRecordContextChange();
}
function refreshForRecordContextChange(): void {
  renderErrorMessage.value = '';
  listOffset.value = 0;
  clearSelection();
  void requestLoadPage();
}
</script>

<style scoped>
.page {
  display: grid; align-content: start;
  gap: var(--sc-space-xs);
  width: 100%;
  box-sizing: border-box;
}

@media (min-width: 761px) {
  .page[data-product-page-mode='list'] {
    min-height: 100%; height: auto;
    overflow: visible; display: flex; flex-direction: column;
  }
  .action-list-surface { flex: 0 0 auto; min-height: 0; }
}

.page-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.route-preset {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--sc-app-info-border);
  border-radius: var(--sc-component-panel-radius);
  background: var(--sc-app-info-bg);
}

.route-preset p {
  margin: 0;
  color: var(--sc-app-info-text);
  font-size: 13px;
}

.contract-block {
  display: grid;
  gap: 8px;
}

.focus-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--sc-app-info-border);
  border-radius: var(--sc-component-panel-radius);
  background: var(--sc-app-info-bg);
  padding: 10px 12px;
}

.focus-intent {
  margin: 0;
  color: var(--sc-app-text-primary);
  font-size: 14px;
  font-weight: 700;
}

.focus-summary {
  margin: 4px 0 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}

.focus-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.contract-missing-alert {
  border: 1px solid var(--sc-app-danger-border);
  border-radius: var(--sc-component-panel-radius);
  background: var(--sc-app-danger-bg);
  padding: 10px 12px;
}

.contract-missing-title {
  margin: 0;
  color: var(--sc-app-danger-text);
  font-size: 13px;
  font-weight: 700;
}

.contract-missing-summary,
.contract-missing-defaults {
  margin: 4px 0 0;
  color: var(--sc-app-danger-text);
  font-size: 12px;
}

.empty-next {
  border: 1px dashed var(--sc-app-border-strong);
  border-radius: var(--sc-component-panel-radius);
  background: var(--sc-app-muted-bg);
  padding: 12px;
  display: grid;
  gap: 8px;
}

.empty-next p {
  margin: 0;
  color: var(--sc-app-text-secondary);
  font-size: 13px;
}

.empty-next-title {
  color: var(--sc-app-text-primary);
  font-weight: 700;
}

.empty-next-hint {
  color: var(--sc-app-text-secondary);
}

.empty-next-reason {
  color: var(--sc-semantic-text-muted);
  font-size: 12px;
}

.contract-label {
  margin: 0;
  font-size: 13px;
  color: var(--sc-app-text-secondary);
  white-space: nowrap;
}

.contract-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.contract-groups {
  display: grid;
  gap: 8px;
}

.contract-group {
  display: grid;
  gap: 6px;
}

.contract-group-label {
  margin: 0;
  font-size: 12px;
  color: var(--sc-semantic-text-muted);
}


.advanced-view {
  border: 1px solid var(--sc-app-border);
  border-radius: var(--sc-component-panel-radius);
  background: var(--sc-app-panel);
  padding: 12px;
  display: grid;
  gap: 10px;
}

.advanced-view-head h3 {
  margin: 0;
  font-size: 15px;
  color: var(--sc-app-text-primary);
}

.advanced-view-head p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--sc-semantic-text-muted);
}

.advanced-contract {
  border: 1px dashed var(--sc-app-border-strong);
  border-radius: var(--sc-component-panel-radius);
  padding: 8px 10px;
  background: var(--sc-app-muted-bg);
  display: grid;
  gap: 4px;
}

.advanced-contract p {
  margin: 0;
  font-size: 12px;
  color: var(--sc-app-text-secondary);
}

.advanced-list {
  display: grid;
  gap: 8px;
}

.advanced-item {
  border: 1px solid var(--sc-app-border);
  border-radius: var(--sc-component-panel-radius);
  padding: 8px 10px;
  display: grid;
  gap: 4px;
}

.advanced-item-title {
  margin: 0;
  font-size: 13px;
  color: var(--sc-app-text-primary);
  font-weight: 600;
}

.advanced-item-meta {
  margin: 0;
  font-size: 12px;
  color: var(--sc-semantic-text-muted);
}

.ledger-overview-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.ledger-overview-card {
  min-width: 0;
}

.ledger-overview-label {
  margin: 0;
  font-size: 12px;
  color: var(--sc-semantic-text-muted);
}

.ledger-overview-value {
  margin: 6px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.ledger-overview-card.tone-danger { background: var(--sc-app-danger-bg); border-color: var(--sc-app-danger-border); color: var(--sc-app-danger-text); }
.ledger-overview-card.tone-success { background: var(--sc-app-success-bg); border-color: var(--sc-app-success-border); color: var(--sc-app-success-text); }
.ledger-overview-card.tone-info { background: var(--sc-app-info-bg); border-color: var(--sc-app-info-border); color: var(--sc-app-info-text); }
.ledger-overview-card.tone-neutral { background: var(--sc-app-muted-bg); border-color: var(--sc-app-border); color: var(--sc-app-text-secondary); }

@media (max-width: 760px) {
  .focus-strip {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
<style scoped src="./actionView/businessCategoryPicker.css"></style>
