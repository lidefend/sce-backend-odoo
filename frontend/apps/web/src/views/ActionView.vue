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
      :action-meta="{ action_id: actionId, menu_id: menuId, scene_key: actionContract?.snapshot.sceneEnvelope?.identity?.key || sceneKey }"
      :preference-scope="String(actionId || 'default')"
      :collection-actions="collectionActions"
      @open-record="handleRowClick"
      @open-action="openHierarchyAction"
      @collection-action="handleCollectionAction"
      @driver-change="handleSceneDriverChange"
    >
    <template #standard>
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
    <section v-if="batchMessage && (!standardListOperationsInCard || status === 'error')" class="contract-block batch-feedback" role="status" aria-live="polite">
      <p>{{ batchMessage }}</p>
    </section>
    <BatchFailureResult
      :available="batchResultRuntime.available.value"
      :state="batchResultRuntime.state.value"
      @open="batchResultRuntime.open" @close="batchResultRuntime.close" @retry="batchResultRuntime.retry"
      @previous="batchResultRuntime.previousPage" @next="batchResultRuntime.nextPage" @export="batchResultRuntime.exportCsv"
    />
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
    <section v-if="isSectionVisible('quick_actions', { defaultEnabled: pageSectionEnabled('quick_actions', false), tag: 'section', vmVisible: vm.sections.quickActions && Boolean(vm.actions.primaryTier.length || vm.actions.overflowGroups.length) })" class="contract-block" :style="getSectionStyle('quick_actions')">
      <p class="contract-label">{{ t('label.quick_actions', '快捷操作') }}</p>
      <div class="contract-chips">
        <ScButton v-for="btn in vm.actions.primaryTier"
          :key="`contract-action-${btn.key}`"
          variant="secondary" size="small" type="button"
          :disabled="isContractActionDisabled({ enabled: btn.enabled })"
          :title="btn.hint"
          @click="runPresentedContractAction(btn.key)"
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
              @click="runPresentedContractAction(btn.key)"
            >
              {{ btn.label }}
            </ScButton>
          </div>
        </section>
      </div>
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
      :collaboration="actionContract?.snapshot.runtimeContract.collaboration"
      :record-model="resolvedModelRef || model"
      :status-field="listProfile?.status_field || ''"
      :title-field="kanbanTitleField"
      :subtitle="vm.page.subtitle"
      :status-label="vm.page.statusLabel"
      :scene-key="vm.page.sceneKey"
      :page-mode="vm.page.pageMode"
      :list-total-count="listTotalCount"
      :list-offset="listOffset"
      :list-limit="effectiveListLimit"
      :on-reload="reload"
      :on-card-click="handleCollectionRowClick"
      :record-open-available="rowOpenAvailable"
      :on-page-change="handleListPageChange"
      :presentation-semantic="collectionPresentation.semantic" :group-field="collectionPresentation.groupField"
    >
      <template v-if="showTopActionToolbar" #toolbar>
        <ActionSurfaceToolbar
          v-bind="collectionQueryToolbarProps"
          v-on="collectionQueryToolbarEvents"
          :favorite-save-enabled="customSearchCapabilities.favoriteSaveEnabled"
          :favorite-save-visible="customSearchCapabilities.favoriteSaveVisible"
          :favorite-shared-enabled="customSearchCapabilities.favoriteSharedEnabled"
          :favorite-disabled-reason="customSearchCapabilities.favoriteDisabledReason"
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
      :list-limit="effectiveListLimit"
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
      :selected-ids="selectedIds"
      :selection-enabled="selectionEnabled"
      :selection-actions="selectionActions"
      :batch-message="batchMessage"
      :favorite-message="collectionFieldRuntime.message.value"
      :favorite-disabled-reason="collectionFavoriteDisabledReason"
      :on-toggle-favorite="collectionFieldRuntime.toggle"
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
      :on-row-click="handleCollectionRowClick"
      :on-page-change="handleListPageChange"
      :on-page-limit-change="handleListPageLimitChange"
      :page-size-options="listPageSizeOptions"
      :on-create="openCreateRecord"
      @column-visibility-change="handleListColumnVisibilityChange"
      @column-order-change="handleListColumnOrderChange"
      @column-widths-change="handleListColumnWidthsChange"
      @column-preferences-reset="handleListColumnPreferencesReset"
    >
      <template v-if="collectionRowActions.length" #row-actions="{ row }">
        <ScButton
          v-for="action in resolveCollectionRowActions(row)"
          :key="action.key"
          :data-page-action="action.key"
          variant="secondary"
          size="small"
          type="button"
          :disabled="isUiBusy"
          @click.stop="runCollectionRowAction(action, row)"
        >{{ action.label }}</ScButton>
      </template>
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
          @click="runPresentedContractAction(action.key)"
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
          v-bind="collectionQueryToolbarProps"
          v-on="collectionQueryToolbarEvents"
          :favorite-save-enabled="customSearchCapabilities.favoriteSaveEnabled"
          :favorite-save-visible="customSearchCapabilities.favoriteSaveVisible"
          :favorite-shared-enabled="customSearchCapabilities.favoriteSharedEnabled"
          :favorite-disabled-reason="customSearchCapabilities.favoriteDisabledReason"
          :active-condition-count="toolbarActiveConditionCount"
          @clear-all="clearAllListConditions"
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
          v-bind="collectionQueryToolbarProps"
          v-on="collectionQueryToolbarEvents"
          :favorite-save-enabled="false"
          :active-condition-count="toolbarActiveConditionCount"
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
          v-bind="collectionQueryToolbarProps"
          v-on="collectionQueryToolbarEvents"
          :favorite-save-enabled="false"
          :active-condition-count="toolbarActiveConditionCount"
          @clear-all="clearAllListConditions"
        />
      </template>
    </ActivityPage>
    <template v-else-if="viewMode === 'pivot' || viewMode === 'graph'">
      <AnalysisPage
        v-if="status !== 'loading'"
        :title="vm.page.title"
        :model="analysisModel"
        :expanded-date-filter="expandedAnalysisDateFilter"
        :search-panel-open="analysisPanelOpen"
        :view-type="viewMode"
        :error="analysisError"
        :offset="analysisRequest?.offset || 0"
        :previous-offset="analysisPageHistory.at(-1) || 0"
        :drilling="analysisDrilling"
        :drilldown="analysisDrilldown"
        :drilldown-error="analysisDrilldownError"
        :record-entry-available="analysisRecordEntryAvailable"
        :pivot-limits="analysisPivotLimits"
        :pivot-customized="analysisPivotCustomized"
        :exporting="analysisExporting"
        :export-error="analysisExportError"
        :branches="analysisBranches"
        :labels="{
          totalLabel: t('analysis_total', '合计'),
          searchPanel: t('analysis_search_panel', '筛选面板'),
          panelUnavailable: t('analysis_search_panel_unavailable', '该筛选暂不可用'),
          panelLimit: t('analysis_search_panel_limit', '候选过多，请缩小查询范围'),
          panelClear: t('analysis_search_panel_clear', '清除选择'),
          measure: t('analysis_measure', '度量'),
          rowGroup: t('analysis_row_group', '行分组'),
          columnGroup: t('analysis_column_group', '列分组'),
          transpose: t('analysis_transpose', '交换行列'),
          pivotLayout: t('analysis_pivot_layout', '配置透视'),
          addDimension: t('analysis_add_dimension', '添加维度'),
          removeDimension: t('analysis_remove_dimension', '移除'),
          moveUp: t('analysis_move_up', '上移'),
          moveDown: t('analysis_move_down', '下移'),
          applyLayout: t('analysis_apply_layout', '应用'),
          resetLayout: t('analysis_reset_layout', '恢复视图设置'),
          exportPivot: t('analysis_export_window', '导出当前窗口'),
          exportBranch: t('analysis_export_branch', '导出分支窗口'),
          expandBranch: t('analysis_expand_branch', '展开分支'),
          closeBranch: t('analysis_close_branch', '收起分支'),
          loadingBranch: t('analysis_loading_branch', '正在读取分支'),
          expand: t('analysis_expand_level', '展开下一层'),
          collapse: t('analysis_collapse_level', '折叠一层'),
          interval: t('analysis_date_interval', '日期粒度'),
          searchGroup: t('analysis_search_group', '搜索分组'),
          viewGrouping: t('analysis_view_grouping', '使用视图分组'),
          defaultGrouping: t('analysis_default_grouping', '使用默认搜索分组'),
          defaultFilters: t('analysis_default_filters', '默认筛选'),
          intervalLabels: {
            year: t('analysis_interval_year', '年'), quarter: t('analysis_interval_quarter', '季度'),
            month: t('analysis_interval_month', '月'), week: t('analysis_interval_week', '周'),
            day: t('analysis_interval_day', '日'),
          },
          recordCount: t('analysis_record_count', '记录数'),
          emptyTitle: t('analysis_empty_title', '暂无分析数据'),
          emptyHint: t('analysis_empty_hint', '当前筛选范围内没有可汇总的数据。'),
          chartUnavailable: t('analysis_chart_unavailable', '当前数据无法按已声明的图型展示'),
          chartNumericMeasureRequired: t('analysis_chart_numeric_measure_required', '图表仅支持数值度量，请选择数值指标或切换到透视表。'),
          axisPage: t('analysis_axis_page', '分组分页'),
          previous: t('analysis_previous_groups', '上一组结果'),
          next: t('analysis_next_groups', '下一组结果'),
          previousRecords: t('pagination_prev', '上一页'),
          nextRecords: t('pagination_next', '下一页'),
          record: t('analysis_record', '记录'),
          loading: t('analysis_drilldown_loading', '正在读取分组记录'),
          close: t('analysis_close_drilldown', '关闭明细'),
        }"
        @page="pageAnalysis"
        @measure="selectAnalysisMeasure"
        @pivot-level="changePivotLevel"
        @pivot-edit="editPivotLayout"
        @pivot-reset="resetPivotLayout"
        @export-pivot="exportAnalysisPivot"
        @branch="openAnalysisBranch"
        @close-branch="closeAnalysisBranch"
        @branch-page="pageAnalysisBranch"
        @pivot-page="pagePivotAxis"
        @transpose="transposePivot"
        @interval="selectAnalysisInterval"
        @search-group="selectAnalysisSearchGroup"
        @search-period="selectAnalysisPeriod"
        @toggle-date-filter="toggleAnalysisDateFilter"
        @toggle-search-panel="analysisPanelOpen = !analysisPanelOpen"
        @search-panel="chooseAnalysisPanelValues"
        @drilldown="openAnalysisDrilldown"
        @drilldown-page="pageAnalysisDrilldown"
        @close-drilldown="clearAnalysisDrilldown"
        @open-record="openAnalysisRecord"
      >
        <template v-if="showTopActionToolbar" #toolbar>
          <ActionSurfaceToolbar
            v-bind="collectionQueryToolbarProps"
            v-on="analysisQueryToolbarEvents"
            :total-count="analysisModel?.recordCount ?? null"
            :show-filter="contractFilterChips.length > 0"
            :active-filter-keys="analysisModel?.activeFilters ?? []"
            :filter-primary="contractPrimaryFilterChips"
            :filter-overflow="contractOverflowFilterChips"
            :show-saved-filter="contractSavedFilterChips.length > 0"
            :saved-filter-primary="savedFilterPrimaryChips"
            :saved-filter-overflow="savedFilterOverflowChips"
            :sort-options="[]"
            :show-group="false"
            :custom-group-enabled="false"
            :favorite-save-enabled="false"
            :active-condition-count="toolbarActiveConditionCount - Number(Boolean(activeContractFilterKey)) + (analysisModel?.activeFilters.length ?? 0) + (analysisModel?.panel.filter((section) => section.activeValues.length).length ?? 0)"
            @clear-all="clearAllListConditions"
          />
        </template>
      </AnalysisPage>
      <ProductLoadingSkeleton v-else :title="vm.page.title" :loading-label="t('analysis_loading', '正在读取分析结果')" />
    </template>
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
        <ScButton v-if="vm.empty.primaryAction.label && vm.empty.primaryAction.to" variant="primary" size="small" type="button" @click="openFocusAction(vm.empty.primaryAction)">{{ vm.empty.primaryAction.label }}</ScButton>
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
    </template>
    </ActionSurfaceRendererHost>
    </component>
    <IntentConfirmationDialog ref="batchConfirmationRef" />
    <ContractReasonDialog ref="contractReasonDialogRef" />
    <NativeImportWizard ref="importWizardRef" />
  </ScPage>
</template>
<script setup lang="ts">
import { collectColumnSelections } from '../app/presentation/collectionStatusPresentation';
import { listColumnVisibilityBlockReason } from '../pages/listPage/listColumnVisibility';
import { FIELD_VALUE_FALSE_TEXT, FIELD_VALUE_TRUE_TEXT } from '../utils/fieldSemantics.ts';
import { computed, inject, onActivated, onBeforeUnmount, onDeactivated, onErrorCaptured, onMounted, provide, ref, shallowRef, watch, type Ref } from 'vue';
import { logger } from '../utils/logger';
import {
  buildActionViewFieldFilter,
  parseActionViewFieldFilter,
  resolveBoundActionViewFieldFilter,
  sameActionViewFieldFilter,
  serializeActionViewFieldFilter,
  type ActionViewFieldFilter,
  type ActionViewFieldFilterPayload,
} from '../app/runtime/actionViewFieldFilterRuntime';
import { useRoute, useRouter } from 'vue-router';
import type { ContractV2NormalizedStore } from '../app/contracts/v2';
import { resolveContractV2SearchContract } from '../app/contracts/v2/store';
import ScButton from '../components/design-system/ScButton.vue';
import ScLinkButton from '../components/design-system/ScLinkButton.vue';
import ScCard from '../components/design-system/ScCard.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import ScPage from '../components/design-system/ScPage.vue';
import IntentConfirmationDialog from '../components/business/IntentConfirmationDialog.vue';
import ContractReasonDialog from '../components/business/ContractReasonDialog.vue';
import NativeImportWizard from '../components/business/NativeImportWizard.vue';
import { resolveNativeImportPolicy } from '../app/action_runtime/nativeImportLifecycle';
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
import { currentContextEpoch, isCurrentContextEpoch, onContextEpochChange } from '../app/contextEpoch';
import { routeContextNavigationPending } from '../app/routeContextNavigation';
import { executeButton } from '../api/executeButton';
import { collectionFieldReadScope, resolveCollectionFieldAction, useActionViewCollectionFieldRuntime } from '../app/action_runtime/useActionViewCollectionFieldRuntime';
import { trackUsageEvent } from '../api/usage';
import { resolveAction, resolveActionFromContract } from '../app/resolvers/actionResolver';
import { resolveMenuAction } from '../app/resolvers/menuResolver';
import { loadActionContractStore } from '../api/contract';
import { config } from '../config';
import { useSessionStore } from '../stores/session';
import ListPage from '../pages/ListPage.vue';
import KanbanPage from '../pages/KanbanPage.vue';
import CalendarPage from '../pages/CalendarPage.vue';
import { resolveCalendarSurfaceModel } from '../app/contracts/actionViewCalendarContract';
import ActivityPage from '../pages/ActivityPage.vue';
import { resolveActivitySurfaceModel } from '../app/contracts/actionViewActivityContract';
import AnalysisPage from '../pages/AnalysisPage.vue';
import { previewContractReport } from '../utils/filePreview';
import { downloadBase64 } from '../app/runtime/actionViewSelectionExportRuntime';
import {
  analysisSearchIdentity,
  buildAnalysisRequest,
  pivotLevelLimits, resolveAnalysisSurfaceModel, type AnalysisPanelValue, type AnalysisRequest, type PivotAxis, type PivotEdit, type PivotSelection,
  type AnalysisBranchState, type AnalysisDrilldownPage, type AnalysisIntervalSelection, type AnalysisSurfaceModel, type AnalysisViewType,
} from '../app/contracts/actionViewAnalysisContract';
import { intentRequest } from '../api/intents';
import StatusPanel from '../components/StatusPanel.vue';
import DevContextPanel from '../components/DevContextPanel.vue';
import GroupSummaryBar from '../components/GroupSummaryBar.vue';
import ActionSurfaceToolbar from '../components/action/ActionSurfaceToolbar.vue';
import ActionSurfaceRendererHost from '../components/action/ActionSurfaceRendererHost.vue';
import { useActionViewSceneComponentDriverRuntime } from '../app/action_runtime/useActionViewSceneComponentDriverRuntime';
import { ACTION_SURFACE_RENDERER_REGISTRY } from '../app/renderers/actionSurfaceRendererRegistry';
import { deriveListStatus } from '../app/view_state';
import { isHudEnabled } from '../config/debug';
import { ErrorCodes } from '../app/error_codes';
import { useStatus } from '../composables/useStatus';
import { parseContractContextRaw, resolveContractAccessPolicy, resolveContractReadRight, resolveContractViewMode } from '../app/contractActionRuntime';
import { contextOperationAllowed } from '../app/actionViewContextPolicy';
import { resolveStandardPageTypeFromStore, type StandardPageTypeDecision } from '../app/presentation/standardPageType';
import { detectObjectMethodFromActionKey, normalizeActionKind, toPositiveInt } from '../app/contractRuntime';
import { grantButtonNavigationAuthority } from '../app/buttonNavigationAuthority';
import { findActionMeta, findMenuNode } from '../app/menu';
import { getSceneByKey, type Scene, type SceneListProfile } from '../app/resolvers/sceneRegistry';
import { normalizeSceneActionProtocol } from '../app/sceneActionProtocol';
import { executeProjectionRefresh } from '../app/projectionRefreshRuntime';
import { executeSceneMutation } from '../app/sceneMutationRuntime';
import { useActionViewActionRuntime } from '../app/action_runtime/useActionViewActionRuntime';
import { hierarchyCommandSurface } from '../app/action_runtime/useHierarchyCommandRuntime';
import { canonicalIntentRequestValue } from '../api/intentRequestIdentity';
import { useActionViewSelectionRuntime } from '../app/action_runtime/useActionViewSelectionRuntime';
import { useActionViewSelectionActionRuntime, type ActionBatchPolicy } from '../app/action_runtime/useActionViewSelectionActionRuntime';
import { useActionViewCollectionActionRuntime } from '../app/action_runtime/useActionViewCollectionActionRuntime';
import { useActionViewBatchResultRuntime } from '../app/action_runtime/useActionViewBatchResultRuntime';
import { resolveBatchResultPolicy } from '../app/runtime/actionViewBatchResultProtocol';
import BatchFailureResult from '../components/action/BatchFailureResult.vue';
import {
  resolveDeclaredCapabilities,
  resolveDeclaredSelectionCapability,
  type CollectionCapabilities,
} from '../app/runtime/actionViewCollectionCapabilityRuntime';
import { useActionViewGroupedRowsRuntime } from '../app/action_runtime/useActionViewGroupedRowsRuntime';
import { useActionViewRoutePresetRuntime } from '../app/action_runtime/useActionViewRoutePresetRuntime';
import { useActionViewHeaderRuntime } from '../app/action_runtime/useActionViewHeaderRuntime';
import { useActionViewNavigationRuntime } from '../app/action_runtime/useActionViewNavigationRuntime';
import { useActionViewRequestContextRuntime } from '../app/action_runtime/useActionViewRequestContextRuntime';
import { useActionViewContractShapeRuntime } from '../app/action_runtime/useActionViewContractShapeRuntime';
import { useActionViewActionMetaRuntime } from '../app/action_runtime/useActionViewActionMetaRuntime';
import {
  resolveActionViewSceneKey,
  useActionViewSceneIdentityRuntime,
} from '../app/action_runtime/useActionViewSceneIdentityRuntime';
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
  readAnalysisRecordLabels,
  saveActionViewSearchFavorite,
} from '../app/runtime/actionViewDataRuntime';
import {
  normalizeGroupPageOffset,
  parseGroupPageOffsets,
} from '../app/runtime/actionViewGroupWindowRuntime';
import {
  mergeSceneDomain,
  readTotalFromListResult,
  resolveListContextPayload,
  resolveRequestedFields,
  uniqueFields,
} from '../app/runtime/actionViewRequestRuntime';
import { resolvePreferredActionViewMode, resolveRouteSelectionState } from '../app/runtime/actionViewContractLoadRuntime';
import { resolveActionViewPageSizeOptions, resolveActionViewSelectedPageSize } from '../app/runtime/actionViewListPageSizeRuntime';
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
  createActionViewQueryNavigation,
  resolveFocusActionPushState,
  resolvePortalSelfRedirectState,
  resolveUrlUnsupportedRedirectState,
} from '../app/runtime/actionViewNavigationApplyRuntime';
import {
  buildActionViewClearedPresetQuery,
  buildActionViewClearListConditionsPatch,
  buildActionViewFilterPatch,
  buildActionViewListControlPatch,
  buildActionViewModeSwitchState,
  buildActionViewPatchedRouteQuery,
  buildActionActivityRouteKey,
  isActionPageIdentityOwner,
  normalizeActionViewRouteQuery,
  resolveActionViewRouteSnapshot,
  resolveActionViewFilterSelection,
  routeAnalysisPanel,
  routeAnalysisPeriods,
  buildActionViewSyncedRouteQuery,
  buildGroupByPatch,
  buildSavedFilterPatch,
  buildScenePageRouteTarget,
  buildPathRouteTarget,
  buildWorkbenchRouteTarget,
} from '../app/runtime/actionViewRouteRuntime';
import { buildCanonicalSceneRouteTarget, buildEntryTargetRouteTarget } from '../app/routeQuery';
import { scopedActivityTitle } from '../app/activityPageCacheIdentity';
import { buildBusinessEntryNavQuery, buildBusinessEntryRequestContext, contextReturnHref as resolveContextReturnHref, pickCurrentPageContractNavQuery } from '../app/navigationContext';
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
import { buildActionViewRouteSyncStatePayload } from '../app/runtime/actionViewRouteSyncStateRuntime';
import {
  createActionViewGroupRuntimeState,
} from '../app/runtime/actionViewGroupRuntimeState';
import { useActionViewGroupRuntime } from '../app/runtime/useActionViewGroupRuntime';
import { useActionViewFavoriteRuntime } from '../app/runtime/useActionViewFavoriteRuntime';
import { useActionViewMenuRedirectRuntime } from '../app/runtime/useActionViewMenuRedirectRuntime';
import {
  extractActionResId,
  resolveActionViewType,
} from '../app/runtime/actionViewMetaRuntime';
import { usePageContract } from '../app/pageContract';
import { readActivityListOffset } from '../app/activityRuntimeQuery';
import { normalizeScenePageViewType, resolveScenePageKey, useOwnedPageContractActivityKey, usePageContractBootstrap, useScenePageContractReader } from '../app/contracts/v2/pageEntry';
import { buildPageRouteTarget } from '../app/contracts/v2/pageEntry';
import { executePageContractAction } from '../app/pageContractActionRuntime';
import { resolvePageMode } from '../app/pageMode';
import {
  normalizeActionViewMode,
  resolveActionCollectionPresentation,
  resolveGroupedCollectionPresentation,
  resolveActionViewAvailableModes,
  resolveNativeCollectionViewOptions,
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
  hasActionViewNoiseMarker,
  isActionViewNumericToken,
} from '../app/contracts/actionViewContractSanitizer';
import {
  resolveActionViewAdvancedHint,
  resolveActionViewAdvancedTitle,
} from '../app/contracts/actionViewAdvancedContract';
import { resolveDeclaredKanbanTitleField } from '../app/runtime/actionViewKanbanTitleField';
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
const pageContractBootstrap = usePageContractBootstrap();
const readScenePageContract = useScenePageContractReader();
const session = useSessionStore();
const ownedActivityKey = useOwnedPageContractActivityKey(pageContractBootstrap, () => session.recordContext?.selected?.id);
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
let latestLoadContextEpoch = currentContextEpoch();
let latestLoadRevalidatesContract = true;
let loadPageInvoker: (loadGeneration: number) => Promise<void> = async () => {};
function requestLoadPage(revalidateContract = true): Promise<void> {
  if (routeContextNavigationPending.value) return Promise.resolve();
  latestLoadContextEpoch = currentContextEpoch();
  latestLoadRevalidatesContract = revalidateContract;
  latestLoadGeneration += 1;
  return loadPageInvoker(latestLoadGeneration);
}
function isListLoadCurrent(loadGeneration: number): boolean {
  if (pageContractBootstrap && (!ownedActivityKey.value
    || normalizeScenePageViewType(route.query.view_mode) !== pageContractBootstrap.value?.requestedViewType)) return false;
  return isActionViewLoadLeaseCurrent({
    loadGeneration,
    latestLoadGeneration,
    loadContextEpoch: latestLoadContextEpoch,
    currentContextEpoch: currentContextEpoch(),
    isComponentActive: isComponentActive.value && !routeContextNavigationPending.value,
    instanceActivityRouteKey: instanceActivityRouteKey.value,
    currentActivityRouteKey: currentActionActivityRouteKey(),
  });
}
function currentActionActivityRouteKey(): string {
  return buildActionActivityRouteKey({
    actionId: pageContractBootstrap?.value?.actionId,
    menuId: pageContractBootstrap?.value?.menuId,
  });
}
function resolveCurrentRouteActionId(): number {
  return Number(pageContractBootstrap?.value?.actionId || 0);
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
const isComponentActive = ref(false);
const scrollRestorePending = ref(false);
const instanceActivityRouteKey = ref(currentActionActivityRouteKey());
const instanceRouteActionId = ref(resolveCurrentRouteActionId());
const instanceRouteMenuId = ref(Number(pageContractBootstrap?.value?.menuId || 0));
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
const analysisModel = ref<AnalysisSurfaceModel | null>(null);
const expandedAnalysisDateFilter = ref('');
const analysisPanelOpen = ref(false);
const analysisExporting = ref(false);
const analysisExportError = ref('');
const analysisBranches = shallowRef<AnalysisBranchState[]>([]);
const analysisError = ref('');
const analysisRequest = ref<AnalysisRequest | null>(null);
const analysisPageHistory = ref<number[]>([]);
const analysisDrilldown = ref<(AnalysisDrilldownPage & { recordLabels: Record<number, string> }) | null>(null);
let analysisDrilldownSelection: { key: string; branchId?: string } | null = null;
const analysisDrilling = ref(false);
const analysisDrilldownError = ref('');
let analysisDrilldownOwner = 0;
let pendingPivotWindow: Record<PivotAxis, number> | undefined;
let pendingAnalysisOffset: number | undefined;
let selectedAnalysisMeasure = '';
let analysisPivot: PivotSelection | undefined;
const analysisIntervals: Partial<Record<AnalysisViewType, AnalysisIntervalSelection>> = {};
const analysisPivotCustomized = ref(false);
const analysisPivotLimits = ref<Record<PivotAxis, number>>({ row: 0, column: 0 });
const listTotalCount = ref<number | null>(null);
const listOffset = ref(readActivityListOffset(route.query.list_offset));
const listAggregates = ref<Record<string, Record<string, unknown>>>({});
const searchTerm = ref('');
const toolbarSearchDraft = ref('');
const toolbarSearchComposing = ref(false);
const activeCustomFilter = ref<ActionViewFieldFilter | null>(
  parseActionViewFieldFilter(route.query.field_filter),
);
const activeCustomFilterDomain = computed(() => activeCustomFilter.value?.domain || []);
const activeCustomFilterLabel = computed(() => activeCustomFilter.value?.label || '');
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
const selectedIds = ref<number[]>([]);
const batchMessage = ref('');

function captureInstanceRouteSnapshot(): boolean {
  if (!shouldCaptureActionViewRouteLease(instanceActivityRouteKey.value, currentActionActivityRouteKey())) return false;
  instanceRouteActionId.value = resolveCurrentRouteActionId();
  instanceRouteMenuId.value = Number(pageContractBootstrap?.value?.menuId || 0);
  instanceRouteQueryMap.value = normalizeActionViewRouteQuery(route.query);
  return true;
}
const groupRuntimeState = createActionViewGroupRuntimeState();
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
const contractReasonDialogRef = ref<InstanceType<typeof ContractReasonDialog> | null>(null);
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
type ContractActionGroupRaw = {
  key?: string;
  label?: string;
  actions?: Array<Record<string, unknown>>;
  overflow_actions?: Array<Record<string, unknown>>;
  overflow_count?: number;
};
const actionId = computed(() => instanceRouteActionId.value || Number(pageContractBootstrap?.value?.actionId || 0));
const actionMeta = computed(() => session.currentAction);
const actionContract = ref<ActionViewRuntimeContract | null>(null);
function resolveActionCollectionScopeContext(): Record<string, unknown> {
  const meta = actionMeta.value as Record<string, unknown> | null;
  const requestContext = meta?.collection_request_context || meta?.request_context;
  return requestContext && typeof requestContext === 'object' && !Array.isArray(requestContext)
    ? { ...(requestContext as Record<string, unknown>) }
    : {};
}
const menuId = computed(() => instanceRouteMenuId.value || Number(pageContractBootstrap?.value?.menuId || 0));
const keepSceneRoute = computed(() => ['page', 'scene'].includes(String(route.name || '').toLowerCase()));
const sceneKey = computed(() => {
  if (route.name === 'page') return resolveScenePageKey(route.params.sceneKey);
  const actionSceneKey =
    findActionMeta(session.menuTree, actionId.value)?.scene_key
    || findActionMeta(session.menuTree, actionId.value)?.sceneKey
    || session.currentAction?.scene_key
    || session.currentAction?.sceneKey;
  return resolveActionViewSceneKey({
    metaKey: route.meta?.sceneKey,
    paramKey: route.params.sceneKey,
    query: route.query as Record<string, unknown>,
    contractKey: actionContract.value?.snapshot.sceneEnvelope?.identity?.key,
    actionKey: actionSceneKey,
  });
});
const sceneContextEnabled = computed(() => keepSceneRoute.value || Boolean(sceneKey.value));
const scene = computed<Scene | null>(() => {
  if (!sceneKey.value) return null;
  return session.scenes.find((item: Scene) => item.key === sceneKey.value || resolveSceneCode(item) === sceneKey.value) || null;
});
const declaredSceneLabel = computed(() => String(scene.value?.label || '').trim());
const pageMode = computed(() => resolvePageMode(sceneKey.value, String(scene.value?.layout?.kind || '')));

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
const nativeCollectionViewOptions = computed(() => resolveNativeCollectionViewOptions(actionContract.value));
const toolbarViewModes = computed(() => nativeCollectionViewOptions.value?.map((option) => option.mode)
  ?? vm.value.page.availableViewModes);
const toolbarViewStatus = computed(() => Object.fromEntries(
  (nativeCollectionViewOptions.value || []).map((option) => {
    const renderer = ACTION_SURFACE_RENDERER_REGISTRY[option.mode];
    return [option.mode, {
      available: option.available,
      fallback: option.available && (option.fallback || renderer?.status === 'fallback'),
      reasonCode: option.reasonCode || renderer?.reasonCode || '',
    }];
  }),
));
const showViewSwitch = computed(() =>
  isSectionVisible('view_switch', {
    defaultEnabled: true,
    tag: 'section',
    vmVisible: toolbarViewModes.value.length > 1,
  }),
);
const toolbarViewModeLabels = computed(() =>
  toolbarViewModes.value.reduce<Record<string, string>>((acc, mode) => {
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
const toolbarActiveConditionCount = computed(() => [
  searchTerm.value, filterValue.value !== 'all', activeContractFilterKey.value,
  activeSavedFilterKey.value, activeCustomFilter.value?.label, activeGroupByField.value,
].filter(Boolean).length);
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

async function openCreateRecordForTarget() {
  const entry = resolveCollectionCreateEntry(actionContract.value);
  const targetModel = String(entry.target.model || '').trim();
  if (!targetModel || !canCreateRecord.value) return;
  const targetSceneKey = String(entry.target.scene_key || sceneKey.value || '').trim();
  await router.push(buildPageRouteTarget(targetSceneKey, {
    ...resolveCarryQuery({}),
    render_profile: 'create',
  }) as never);
}

async function openCreateRecord() {
  if (!canCreateRecord.value) return;
  const entry = resolveCollectionCreateEntry(actionContract.value);
  const targetType = String(entry.target.type || '').trim();
  if (targetType === 'action') {
    const targetActionId = toPositiveInt(entry.target.action_id);
    const targetMenuId = toPositiveInt(entry.target.menu_id);
    if (!targetActionId || !targetMenuId) return;
    openHierarchyAction({
      action_id: targetActionId,
      menu_id: targetMenuId,
      scene_key: String(entry.target.scene_key || '').trim(),
    });
    return;
  }
  if (targetType !== 'record_create') return;
  const targetModel = String(entry.target.model || '').trim();
  if (!targetModel) return;
  await openCreateRecordForTarget();
}
const availableViewModes = computed(() => resolveActionViewAvailableModes({ contractViewTypeRaw: contractViewType.value,
  metaViewModesRaw: route.name === 'page' ? undefined : (actionMeta.value as { view_modes?: unknown } | null)?.view_modes,
  contract: actionContract.value }));
const viewMode = computed(() => {
  // A contract that is already loaded owns the currently renderable surface.
  // The native action's default view may differ (for example Apps defaults to
  // kanban); only a user-selected preferred mode may supersede the loaded
  // contract and trigger a new surface request.
  const loadedContractMode = normalizeActionViewMode(actionContract.value?.snapshot.pageInfo.viewType)
    || resolveActionViewDefaultMode(actionContract.value);
  if (route.name === 'page') return loadedContractMode || pageContractBootstrap?.value?.viewType || '';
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
  pageText,
  viewMode,
  availableViewModes,
  normalizeActionViewMode,
  resolveActionViewModeLabel,
  contract: actionContract,
  navigateToView: (mode) => {
    const hasEffectiveAnalysisSelection = analysisModel.value?.panel.some((section) => section.activeValues.length)
      || analysisModel.value?.dateFilters.some((filter) => filter.activePeriods.length);
    const state = buildActionViewModeSwitchState(routeQueryMap.value, mode, Boolean(hasEffectiveAnalysisSelection));
    if (state.blocked) {
      analysisError.value = t(
        'analysis_filter_combination_view_unavailable',
        '当前目标视图无法保留全部筛选条件。请清除分析搜索面板或日期周期筛选，并只保留一个普通筛选后再切换。',
      );
      return;
    }
    void replaceQuery(pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, state.patch));
  },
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
  actionContract,
  listProfile,
  listColumnOptions,
});

const kanbanTitleField = computed(() => resolveDeclaredKanbanTitleField(
  kanbanTitleFieldHint.value,
  kanbanFields.value,
));
const {
  advancedViewTitle,
  advancedViewHint,
} = useActionViewAdvancedDisplayRuntime({
  viewMode,
  pageText,
  resolveActionViewAdvancedTitle,
  resolveActionViewAdvancedHint,
});
const {
  surfaceIntent,
} = useActionViewSurfaceIntentRuntime({
  actionContract,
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
  active: () => Boolean(ownedActivityKey.value) && isActionPageIdentityOwner({ routeName: route.name, active: isComponentActive.value,
    instanceRouteKey: instanceActivityRouteKey.value, currentRouteKey: currentActionActivityRouteKey() }),
  onTitle: (title) => session.updateActivityPageTitle(ownedActivityKey.value, scopedActivityTitle(route.query) || title), immediate: true });
const pageTitle = computed(() => pageIdentity.value.title);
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
const contractButtonStatusById = computed(() => collectContractV2ButtonStatusById(actionContract.value));
const {
  contractActionButtons,
  collectionToolbarActions,
  collectionRowActions,
  resolveCollectionRowActions,
  contractPrimaryTierActions,
  contractOverflowActionGroups,
} = useActionViewActionPresentationRuntime({
  actionContract,
  toContractActionButton: (row, dedup) => applyActionViewV2ButtonStatus(
    toContractActionButton(row, dedup),
    contractButtonStatusById.value,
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
  groupSummary: {
    items: groupSummaryItems,
  },
  actions: {
    primaryTier: contractPrimaryTierActions,
    overflowGroups: contractOverflowActionGroups,
  },
  content: {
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
  rowOpenAvailable,
} = useActionViewNavigationRuntime({
  routeQueryMap,
  showHud,
  menuId,
  actionId,
  sceneKey,
  actionContract,
  canEditRecord,
  collectionSemantic: computed(() => collectionPresentation.value.semantic),
  resolvedModelRef,
  modelRef: model,
  routerPush: (target) => router.push(target as never),
});
const { handleRowClick: handleCollectionRowClick, restoreScroll: restoreCollectionScroll } = useCollectionViewContextRuntime({
  actionId, menuId, openRow: handleRowClick,
});

function resolveMenuCarryQuery(meta?: Record<string, unknown> | null, extra?: Record<string, unknown>) {
  return resolveCarryQuery({
    ...buildBusinessEntryNavQuery(meta || {}),
    ...(extra || {}),
  });
}

const { replaceQuery, consumeCallerOwnedReload } = createActionViewQueryNavigation(router);
const {
  applyRoutePreset,
  clearRoutePreset,
  applyRoutePatchAndReload,
  syncRoutePatch,
  syncRouteListState,
  syncRouteStateAndReload,
} = useActionViewRoutePresetRuntime({
  routeQueryMap,
  pageText,
  showHud,
  menuId,
  actionId,
  searchTerm,
  sortValue,
  filterValue,
  activeContractFilterKey,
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
  replaceCurrentRouteQuery: replaceQuery,
  trackUsageEvent,
  load: () => requestLoadPage(false),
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
  resolveRouteSyncExtra: (extra) => ({
    field_filter: serializeActionViewFieldFilter(activeCustomFilter.value),
    ...(extra || {}),
  }),
});

function updateActivityRuntimeQueryFromRoute(): void {
  const activityKey = ownedActivityKey.value;
  if (!activityKey) return;
  listOffset.value = readActivityListOffset(route.query.list_offset);
  const nextFieldFilter = parseActionViewFieldFilter(route.query.field_filter);
  if (!sameActionViewFieldFilter(activeCustomFilter.value, nextFieldFilter)) {
    activeCustomFilter.value = nextFieldFilter;
  }
  session.updateActivityPageRuntimeQuery(activityKey, route.query);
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
  groupWindowPrevOffset,
  groupWindowNextOffset,
  listProfile,
  syncRoutePatch,
  applyRoutePatchAndReload,
});

function replaceAnalysisFilters(keys: string[], periods = analysisRequest.value?.search_periods ?? {}) {
  const selection = Object.fromEntries(Object.entries(periods).filter(([key]) => keys.includes(key)));
  analysisError.value = '';
  void replaceQuery(pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, {
    ...buildActionViewFilterPatch(keys),
    analysis_periods: Object.keys(selection).length ? JSON.stringify(selection) : undefined,
  }));
}

function toggleAnalysisFilter(key: string) {
  if (!contractFilterChips.value.some((chip) => chip.key === key)) return;
  const previous = analysisModel.value?.activeFilters ?? [];
  replaceAnalysisFilters(previous.includes(key) ? previous.filter((item) => item !== key) : [...previous, key]);
}

function removeAnalysisFilter(key?: string) {
  replaceAnalysisFilters(key ? (analysisModel.value?.activeFilters ?? []).filter((item) => item !== key) : []);
}

function chooseAnalysisPanelValues(key: string, values: AnalysisPanelValue[]) {
  const sections = analysisModel.value?.panel ?? [];
  if (!sections.some((section) => section.id === key && section.status === 'available')) return;
  const selection = Object.fromEntries(sections.filter((section) => section.id !== key && section.activeValues.length)
    .map((section) => [section.id, section.activeValues]));
  if (values.length) selection[key] = values;
  void replaceQuery(pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, {
    analysis_panel: JSON.stringify(selection),
  }));
}

function toggleAnalysisDateFilter(key: string) {
  expandedAnalysisDateFilter.value = expandedAnalysisDateFilter.value === key ? '' : key;
}

function selectAnalysisPeriod(key: string, period: string, checked: boolean) {
  const model = analysisModel.value;
  const filter = model?.dateFilters.find((item) => item.key === key);
  if (!model || !filter?.options.some((item) => item.key === period)) return;
  const selected = new Set(filter.activePeriods);
  if (checked) selected.add(period);
  else selected.delete(period);
  const keys = model.activeFilters.filter((item) => item !== key);
  if (selected.size) keys.push(key);
  replaceAnalysisFilters(keys, { ...analysisRequest.value?.search_periods, [key]: [...selected] });
}

function applyContractFilter(key: string) {
  if (!key.trim()) return;
  showMoreContractFilters.value = false;
  applyListControl({
    ...buildActionViewFilterPatch([key.trim()]),
    analysis_periods: undefined,
    analysis_panel: '{}',
  });
}

function clearContractFilter() {
  showMoreContractFilters.value = false;
  applyListControl({
    ...buildActionViewFilterPatch([]),
    analysis_periods: undefined,
    analysis_panel: '{}',
  });
}

function applySavedFilter(key: string) {
  if (!key.trim()) return;
  showMoreSavedFilters.value = false;
  applyListControl(buildSavedFilterPatch(key.trim()));
}

function clearSavedFilter() {
  showMoreSavedFilters.value = false;
  applyListControl(buildSavedFilterPatch());
}

function applyGroupBy(field: string) {
  const key = field.trim();
  if (routeGroupByChips.value.some((chip) => chip?.field === key)) applyListControl(buildGroupByPatch(key));
}

function applyCustomGroupBy(payload: { key: string }) {
  applyGroupBy(payload.key);
}

function clearGroupBy() {
  applyListControl(buildGroupByPatch());
}

function applyCustomFilter(payload: ActionViewFieldFilterPayload) {
  applyListControl({ field_filter: serializeActionViewFieldFilter(buildActionViewFieldFilter(payload)) });
}

function clearCustomFilter() {
  if (!activeCustomFilter.value) return;
  applyListControl({ field_filter: undefined });
}

function clearAllListConditions() {
  void applyRoutePatchAndReload({
    ...buildActionViewClearListConditionsPatch(),
  }, () => {
    toolbarSearchComposing.value = false;
    toolbarSearchDraft.value = searchTerm.value;
    showMoreContractFilters.value = false;
    clearSelection();
  });
}

const {
  resolveEffectiveFilterDomain,
  resolveFilterDomainExpressions,
  resolveEffectiveRequestContext,
  resolveRouteRequestContext,
  resolveFilterContextLayers,
  mergeContext,
  mergeActiveFilterDomain,
} = useActionViewRequestContextRuntime({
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
function clearAnalysisDrilldown() {
  analysisDrilldownOwner += 1;
  analysisDrilldownSelection = null;
  analysisDrilldown.value = null;
  analysisDrilldownError.value = '';
  analysisDrilling.value = false;
}

const analysisRecordEntryAvailable = computed(() =>
  actionContract.value?.snapshot.nativeActionContract?.viewSet.orderedViews.some(
    (entry) => entry.viewType === 'form' && entry.projectionStatus === 'ready' && entry.rendererStatus === 'ready',
  ) === true,
);

function openAnalysisRecord(id: number) {
  if (!analysisRecordEntryAvailable.value || !analysisDrilldown.value?.recordIds.includes(id)) return;
  void router.push(buildPageRouteTarget(analysisRequest.value?.scene_key, {
    ...resolveWorkspaceContextQuery(), record_id: id, view_mode: 'form', render_profile: 'readonly', return_url: route.fullPath,
  }) as never);
}

function openAnalysisDrilldown(key: string, branchId?: string) {
  clearAnalysisDrilldown();
  analysisDrilldownSelection = { key, branchId };
  void loadAnalysisDrilldown(key, 0, branchId);
}

function pageAnalysisDrilldown(offset: number) {
  const page = analysisDrilldown.value;
  if (!analysisDrilldownSelection || !page || analysisDrilling.value
      || (offset !== page.previousOffset && offset !== page.nextOffset)) return;
  const { key, branchId } = analysisDrilldownSelection;
  void loadAnalysisDrilldown(key, offset, branchId);
}

async function loadAnalysisDrilldown(key: string, offset: number, branchId?: string) {
  const query = analysisRequest.value;
  const branch = analysisBranches.value.find(({ id }) => id === branchId);
  if (!query || !analysisModel.value?.drilldownAllowed || (branchId && !branch?.model)) return;
  const limit = 25;
  const owner = ++analysisDrilldownOwner;
  const generation = latestLoadGeneration;
  analysisDrilling.value = true;
  analysisDrilldownError.value = '';
  const active = () => owner === analysisDrilldownOwner && isListLoadCurrent(generation);
  try {
    const reply = await intentRequest<AnalysisDrilldownPage>({
      intent: 'api.data.aggregate', params: {
        ...query, ...(branch ? { pivot_branch: branch.query } : {}),
        drilldown: key, drilldown_page: { offset, limit },
      }, silentErrors: true,
    });
    if (!active()) return;
    if (reply.groupKey !== key || reply.offset !== offset
      || !Number.isSafeInteger(reply.recordCount) || reply.recordCount < 0
      || !Array.isArray(reply.recordIds) || reply.recordIds.length > limit
      || reply.recordIds.some((id, index, ids) => !Number.isSafeInteger(id) || id <= (ids[index - 1] ?? 0))
      || reply.previousOffset !== (offset ? Math.max(0, offset - limit) : null)
      || reply.nextOffset !== (offset + limit < reply.recordCount ? offset + limit : null)) {
      throw new Error('ANALYSIS_DRILLDOWN_RESULT_INVALID');
    }
    const recordLabels = analysisRecordEntryAvailable.value
      ? await readAnalysisRecordLabels(resolvedModelRef.value || model.value, reply.recordIds, query.context) : {};
    if (active()) analysisDrilldown.value = { ...reply, recordLabels };
  } catch {
    if (active()) analysisDrilldownError.value = t('analysis_detail_unavailable', '无法加载明细，请关闭后重试。');
  } finally {
    if (active()) analysisDrilling.value = false;
  }
}

function closeAnalysisBranch(id: string) {
  analysisBranches.value = analysisBranches.value.filter(({ query }) => !query.path.some(({ key }) => key === id));
  clearAnalysisDrilldown();
}

async function fetchAnalysisBranch(branch: AnalysisBranchState) {
  const query = analysisRequest.value;
  const contract = actionContract.value;
  if (!query || !contract) return;
  const generation = latestLoadGeneration;
  const payload = { ...query, pivot_branch: branch.query };
  const replace = (finished: AnalysisBranchState) => {
    if (isListLoadCurrent(generation) && analysisBranches.value.includes(branch)) {
      analysisBranches.value = analysisBranches.value.map((item) => item === branch ? finished : item);
    }
  };
  try {
    const response = await intentRequest<unknown>({ intent: 'api.data.aggregate', params: payload, silentErrors: true });
    replace({ ...branch, model: resolveAnalysisSurfaceModel(contract, payload, response), loading: false });
  } catch (err) {
    replace({ ...branch, error: err instanceof Error ? err.message : String(err), loading: false });
  }
}

function openAnalysisBranch(axis: PivotAxis, id: string, label: string, parentId?: string) {
  if (analysisBranches.value.some((branch) => branch.id === id)) {
    closeAnalysisBranch(id);
    return;
  }
  const parent = analysisBranches.value.find((branch) => branch.id === parentId);
  if (parentId && (!parent?.model || parent.query.axis !== axis)) return;
  const branch: AnalysisBranchState = {
    id, label, query: {
      axis, path: [...(parent?.query.path ?? []), { key: id, offset: parent?.query.offset ?? 0 }], offset: 0,
    },
    previous: [], model: null, loading: true, error: '',
  };
  analysisBranches.value = [...analysisBranches.value, branch];
  void fetchAnalysisBranch(branch);
}

function pageAnalysisBranch(id: string, offset: number) {
  const branch = analysisBranches.value.find((item) => item.id === id);
  if (!branch?.model || (offset !== branch.model.nextOffset && offset !== branch.previous.at(-1))) return;
  const updated = {
    ...branch, query: { ...branch.query, offset }, model: null, loading: true, error: '',
    previous: offset > branch.query.offset ? [...branch.previous, branch.query.offset] : branch.previous.slice(0, -1),
  };
  clearAnalysisDrilldown();
  analysisBranches.value = analysisBranches.value.filter((item) =>
    item === branch || !item.query.path.some(({ key }) => key === id),
  ).map((item) => item === branch ? updated : item);
  void fetchAnalysisBranch(updated);
}

async function exportAnalysisPivot(branchId?: string) {
  const query = analysisRequest.value;
  const branch = analysisBranches.value.find(({ id }) => id === branchId);
  const model = branchId ? branch?.model : analysisModel.value;
  if (!query || !model?.pivotExport || !model.recordCount || analysisExporting.value) return;
  const generation = latestLoadGeneration;
  const ownsExport = () => isListLoadCurrent(generation);
  analysisExporting.value = true;
  analysisExportError.value = '';
  try {
    const file = await intentRequest<{ file_name: string; mime_type: string; content_b64: string }>({
      intent: 'api.data.aggregate',
      params: { ...query, ...(branch ? { pivot_branch: branch.query } : {}), pivot_export: 'xlsx' },
      silentErrors: true,
    });
    if (!ownsExport() || (branch && !analysisBranches.value.includes(branch))) return;
    if (typeof file.file_name !== 'string' || !file.file_name.endsWith('.xlsx')
      || file.mime_type !== 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
      || typeof file.content_b64 !== 'string' || !file.content_b64) throw new Error('ANALYSIS_EXPORT_RESULT_INVALID');
    downloadBase64(file.file_name, file.mime_type, file.content_b64);
  } catch (err) {
    if (ownsExport()) analysisExportError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (ownsExport()) analysisExporting.value = false;
  }
}

function pagePivotAxis(axis: PivotAxis, offset: number) {
  const windows = analysisModel.value?.pivotWindow;
  if (!windows || (offset !== windows[axis].previousOffset && offset !== windows[axis].nextOffset)) return;
  pendingPivotWindow = { row: windows.row.offset, column: windows.column.offset, [axis]: offset };
  void requestLoadPage(false);
}

function pageAnalysis(offset: number) {
  pendingAnalysisOffset = offset;
  void requestLoadPage(false);
}

function selectAnalysisMeasure(name: string) {
  selectedAnalysisMeasure = name;
  void requestLoadPage(false);
}

function transposePivot() {
  if (!analysisPivot || !analysisRequest.value?.pivot_axes || analysisModel.value?.selectedSearchGroups.length) return;
  const { swapped, depths } = analysisPivot.layout;
  analysisPivot.layout = { ...analysisPivot.layout, swapped: !swapped, depths: { row: depths.column, column: depths.row } };
  void requestLoadPage(false);
}

function editPivotLayout(edit: PivotEdit) {
  if (!analysisPivot || !analysisRequest.value?.pivot_axes) return;
  if (edit.axes && !analysisModel.value?.selectedSearchGroups.length) {
    analysisPivot.layout.axes = edit.axes;
    analysisPivot.layout.swapped = false;
    analysisPivot.layout.depths = { row: undefined, column: undefined };
    delete analysisIntervals.pivot;
  }
  if (edit.measures?.length) analysisPivot.layout.measures = edit.measures;
  analysisPivotCustomized.value = true;
  void requestLoadPage(false);
}

function resetPivotLayout() {
  if (!analysisPivot) return;
  analysisPivot.layout = { swapped: false, depths: { row: undefined, column: undefined } };
  delete analysisIntervals.pivot;
  void requestLoadPage(false);
}

function changePivotLevel(axis: PivotAxis, step: number) {
  const active = analysisRequest.value?.pivot_axes?.[axis];
  if (!analysisPivot || !active || analysisModel.value?.selectedSearchGroups.length) return;
  const depth = active.length + step;
  if (depth < 0 || depth > analysisPivotLimits.value[axis]) return;
  analysisPivot.layout.depths[axis] = depth;
  delete analysisIntervals.pivot;
  void requestLoadPage(false);
}

function selectAnalysisSearchGroup(key: string) {
  const query = analysisRequest.value;
  if (!query || (key && !analysisModel.value?.searchGroups.some((group) => group.key === key))) return;
  delete analysisIntervals.pivot;
  delete analysisIntervals.graph;
  void replaceQuery(pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, {
    analysis_group: key || undefined,
    analysis_group_cleared: key ? undefined : '1',
  }));
}

function selectAnalysisInterval(field: string, interval: string) {
  const query = analysisRequest.value;
  if (!query || !analysisModel.value?.intervals.some(({ field: item, options }) =>
    item.name === field && options.includes(interval))) return;
  const previous = analysisIntervals[query.view_type];
  const search = analysisSearchIdentity(query);
  const values = previous?.scene === query.scene_key && previous.revision === query.query_revision && previous.search === search
    ? previous.values : {};
  analysisIntervals[query.view_type] = {
    scene: query.scene_key, revision: query.query_revision, view: query.view_type, search,
    values: { ...values, [field]: interval },
  };
  void requestLoadPage(false);
}

async function loadAnalysis(contract: unknown, type: AnalysisViewType, generation: number) {
  const offset = pendingAnalysisOffset ?? 0;
  pendingAnalysisOffset = undefined;
  const pivotWindow = pendingPivotWindow ?? { row: 0, column: 0 };
  pendingPivotWindow = undefined;
  clearAnalysisDrilldown();
  analysisBranches.value = [];
  analysisExporting.value = false;
  analysisExportError.value = '';
  analysisError.value = '';
  try {
    const query = buildAnalysisRequest(contract, type, resolveEffectiveRequestContext(), {
      searchFilters: resolveActionViewFilterSelection(routeQueryMap.value),
      periods: routeAnalysisPeriods(routeQueryMap.value),
      panel: routeAnalysisPanel(routeQueryMap.value),
      favorite: activeSavedFilterKey.value,
      term: searchTerm.value,
      measure: selectedAnalysisMeasure,
      pivot: analysisPivot,
      intervals: analysisIntervals[type],
      searchGroup: typeof routeQueryMap.value.analysis_group === 'string'
        ? routeQueryMap.value.analysis_group : routeQueryMap.value.analysis_group_cleared === '1' ? '' : undefined,
      domain: mergeActiveFilterDomain([...activeCustomFilterDomain.value, ...activeGroupSummaryDomain.value]),
      hasUnsupportedDomain: Boolean(activeCustomFilter.value?.queryMode === 'filter_domain'
        || routeQueryMap.value.domain_raw || routeQueryMap.value.context_raw
        || (Array.isArray(scene.value?.filters) && scene.value.filters.length)),
    });
    if (type === 'pivot' && (analysisPivot?.scene !== query.scene_key || analysisPivot.revision !== query.query_revision)) {
      analysisPivot = {
        scene: query.scene_key, revision: query.query_revision,
        layout: { swapped: false, depths: { row: undefined, column: undefined } },
      };
    }
    const payload = { ...query, offset, ...(type === 'pivot' ? { pivot_window: pivotWindow } : {}) };
    const response = await intentRequest<unknown>({ intent: 'api.data.aggregate', params: payload });
    if (!isListLoadCurrent(generation)) return;
    const previous = analysisRequest.value?.offset ?? 0;
    analysisPageHistory.value = offset === 0 ? [] : offset > previous
      ? [...analysisPageHistory.value, previous] : analysisPageHistory.value.slice(0, -1);
    analysisModel.value = resolveAnalysisSurfaceModel(contract, payload, response);
    analysisRequest.value = payload;
    if (type === 'pivot' && analysisPivot) {
      analysisPivotLimits.value = pivotLevelLimits(contract, analysisPivot.layout);
      analysisPivotCustomized.value = Boolean(analysisPivot.layout.axes || analysisPivot.layout.measures);
    }
  } catch (err) {
    if (!isListLoadCurrent(generation)) return;
    analysisModel.value = null;
    analysisRequest.value = null;
    const message = err instanceof Error ? err.message : String(err);
    analysisError.value = message === 'ANALYSIS_FILTER_UNAVAILABLE'
      ? t('analysis_filter_unavailable', '分析暂不能继承当前筛选。请清除筛选或切回表格。')
      : message;
  }
  status.value = 'ok';
}

const collectionOperationOwner = computed(() => {
  if (!isComponentActive.value || routeContextNavigationPending.value || !ownedActivityKey.value) return '';
  return JSON.stringify([
    ownedActivityKey.value,
    route.path,
    route.query.view_mode,
    route.query.render_profile,
    route.query.context_raw,
    route.query.preview_token,
    route.query.preview_role_key,
  ]);
});
const favoriteContextKey = ref(0);
watch(collectionOperationOwner, () => { favoriteContextKey.value += 1; }, { flush: 'sync' });

function captureCollectionOperation() {
  const owner = favoriteContextKey.value;
  const epoch = currentContextEpoch();
  return () => Boolean(collectionOperationOwner.value)
    && owner === favoriteContextKey.value && isCurrentContextEpoch(epoch);
}

let collectionQueryGeneration = 0;
watch([() => route.fullPath, collectionOperationOwner], () => {
  collectionQueryGeneration += 1;
  batchMessage.value = '';
  batchConfirmationRef.value?.cancel();
  contractReasonDialogRef.value?.dismiss();
  importWizardRef.value?.dismiss();
}, { flush: 'sync' });

function captureCollectionQueryOperation() {
  const ownsCollection = captureCollectionOperation();
  const routeGeneration = collectionQueryGeneration;
  const contextKey = JSON.stringify(canonicalIntentRequestValue(resolveEffectiveRequestContext()));
  return () => ownsCollection() && routeGeneration === collectionQueryGeneration
    && contextKey === JSON.stringify(canonicalIntentRequestValue(resolveEffectiveRequestContext()));
}

const batchResultPolicy = computed(() => resolveBatchResultPolicy(resolveContractV2SurfacePolicies(actionContract.value)));
const batchResultRuntime = useActionViewBatchResultRuntime();
watch([() => route.fullPath, collectionOperationOwner], batchResultRuntime.reset, { flush: 'sync' });
const unregisterBatchResultEpoch = onContextEpochChange(batchResultRuntime.reset);
onBeforeUnmount(unregisterBatchResultEpoch);

const listReadScope = shallowRef<{
  generation: number;
  actor: number | null;
  scopeKey: string;
  scope: NonNullable<ReturnType<typeof collectionFieldReadScope>>;
} | null>(null);

function collectionSessionScopeKey() {
  return JSON.stringify(canonicalIntentRequestValue(session.recordContext?.request_context ?? {}));
}

function captureListReadScope(payload: Record<string, unknown>, generation: number) {
  const scope = collectionFieldReadScope(payload);
  listReadScope.value = scope ? {
    generation, actor: session.user?.id ?? null, scopeKey: collectionSessionScopeKey(), scope,
  } : null;
}

function currentListRead(modelName: string) {
  const read = listReadScope.value;
  return read && isListLoadCurrent(read.generation) && read.scope.model === modelName
    && read.actor === (session.user?.id ?? null) && read.scopeKey === collectionSessionScopeKey() ? read : null;
}

function collectionRowIsVisible(row: Record<string, unknown>) {
  return currentPageGroupedRows.value.length
    ? currentPageGroupedRows.value.some(group => !group.loading && group.sampleRows.includes(row))
    : records.value.includes(row);
}

const collectionFavoriteActions = computed(() => {
  const policies = resolveContractV2SurfacePolicies(actionContract.value);
  return new Map(listColumnOptions.value.flatMap(column => {
    if (column.widget !== 'boolean_favorite') return [];
    const action = resolveCollectionFieldAction(policies, column.name);
    return action ? [[column.name, action] as const] : [];
  }));
});

function collectionFavoriteDisabledReason(row: Record<string, unknown>, field: string) {
  if (!collectionFavoriteActions.value.has(field)) {
    return '当前列表未发布收藏写入所需的协议';
  }
  if (routeQueryMap.value.preview_token || routeQueryMap.value.preview_role_key) return '预览模式下不可修改收藏';
  if (typeof row[field] !== 'boolean') return '当前记录缺少收藏状态';
  if (collectionFieldRuntime.busy.value) return '正在更新收藏';
  if (isUiBusy.value || status.value !== 'ok' || !collectionOperationOwner.value || !collectionRowIsVisible(row)) {
    return '等待列表读取完成';
  }
  return currentListRead(resolvedModelRef.value || model.value) ? '' : '当前列表缺少可用于收藏的读取范围';
}

const collectionFieldRuntime = useActionViewCollectionFieldRuntime({
  bind: (row, field) => {
    if (collectionFavoriteDisabledReason(row, field)) return null;
    const id = row.id;
    const value = row[field];
    const read = currentListRead(resolvedModelRef.value || model.value);
    const action = collectionFavoriteActions.value.get(field);
    if (typeof id !== 'number' || !Number.isSafeInteger(id) || id <= 0 || typeof value !== 'boolean' || !read || !action) return null;
    const queryOwner = captureCollectionQueryOperation();
    const actor = session.user?.id;
    const ownsSurface = () => queryOwner() && session.user?.id === actor && read.scopeKey === collectionSessionScopeKey();
    const ownsDispatch = () => ownsSurface() && !isUiBusy.value && status.value === 'ok'
      && currentListRead(resolvedModelRef.value || model.value) === read
      && row[field] === value && collectionRowIsVisible(row)
      && collectionFavoriteActions.value.get(field) === action;
    return { scope: read.scope, action, id, value, ownsSurface, ownsDispatch };
  },
  refresh: async () => {
    const pending = requestLoadPage(false);
    const generation = latestLoadGeneration;
    await pending;
    return isListLoadCurrent(generation) && (status.value === 'ok' || status.value === 'empty');
  },
});
watch([() => route.fullPath, collectionOperationOwner], collectionFieldRuntime.clearMessage, { flush: 'sync' });

function captureFavoriteRefresh() {
  const ownsRefresh = captureCollectionOperation();

  return async (deletedKey?: string) => {
    if (!ownsRefresh()) return;
    if (deletedKey && activeSavedFilterKey.value === deletedKey) {
      const result = await syncRoutePatch(buildActionViewListControlPatch(buildSavedFilterPatch()));
      if (!ownsRefresh()) return;
      if (result === 'failed') throw new Error('Failed to clear the deleted saved filter');
      showMoreSavedFilters.value = false;
    }
    const load = requestLoadPage();
    const generation = latestLoadGeneration;
    await load;
    if (ownsRefresh() && isListLoadCurrent(generation) && status.value === 'error') {
      throw new Error('Failed to refresh the collection after updating a saved filter');
    }
  };
}
const { handleDeleteFavorite, handleSaveFavorite } = useActionViewFavoriteRuntime({
  actionId,
  resolvedModelRef,
  model,
  sortValue,
  customSearchCapabilities,
  contractSavedFilterChips,
  captureRefresh: captureFavoriteRefresh,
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
  sortValue,
  routeQueryMap,
  resolvedModelRef,
  modelRef: model,
  resolveListContext: () => resolveListContextPayload(
    actionContract.value?.primaryDataSource?.params,
    mergeContext(
      actionMeta.value?.context && typeof actionMeta.value.context === 'object' ? actionMeta.value.context : {},
      resolveRouteRequestContext(),
    ),
    String(routeQueryMap.value.context_raw || '').trim(),
    resolveFilterContextLayers(),
  ),
  syncRouteListState,
  syncRoutePatch,
  isPageActive: () => isComponentActive.value && !routeContextNavigationPending.value && isCurrentContextEpoch(latestLoadContextEpoch),
  loadGeneration: () => latestLoadGeneration,
  collectionReadScope: (modelName) => collectionFavoriteActions.value.size
    ? currentListRead(modelName)?.scope ?? null : null,
  listRecordsRaw: listActionViewRecordsRaw,
});

const {
  reload,
  openFocusAction,
  executeHeaderAction,
} = useActionViewHeaderRuntime({
  batchMessage,
  pageText,
  load: requestLoadPage,
  resolveFocusActionPushState,
  resolveWorkspaceContextQuery,
  routerPush: (target) => router.push(target as never),
  executePageContractAction,
  router,
  pageActionIntent,
  pageActionTarget,
});

function openHierarchyAction(action: {
  key?: string;
  action_id?: number;
  menu_id?: number;
  route?: string;
  scene_key?: string;
}) {
  const routePath = String(action.route || '').trim();
  if (routePath) {
    void router.push(routePath);
    return;
  }
  const targetSceneKey = String(action.scene_key || '').trim();
  if (targetSceneKey) {
    void router.push(buildPageRouteTarget(targetSceneKey, resolveWorkspaceContextQuery()) as never);
    return;
  }
  const targetActionId = toPositiveInt(action.action_id);
  if (targetActionId) {
    void router.push(buildPageRouteTarget(sceneKey.value, resolveWorkspaceContextQuery()) as never);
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

function runPresentedContractAction(key: string) {
  const currentAction = contractActionButtons.value.find(action => action.key === key);
  if (currentAction) void runContractAction(currentAction);
}

function runCollectionRowAction(
  action: (typeof collectionRowActions.value)[number],
  row: Record<string, unknown>,
) {
  const recordId = toPositiveInt(row.id);
  if (!recordId || isUiBusy.value) return;
  const ownsCollectionQuery = captureCollectionQueryOperation();
  const canDispatch = () => ownsCollectionQuery()
    && collectionRowIsVisible(row) && resolveCollectionRowActions(row).includes(action);
  void runContractAction(action, {
    recordId,
    isCurrent: ownsCollectionQuery,
    canDispatch,
    refreshScene: async (ownsOperation) => {
      if (ownsOperation()) await requestLoadPage(false);
    },
  });
}

const { runContractAction } = useActionViewActionRuntime({
  downloadReport: (id, ids, owns) => previewContractReport(actionContract.value?.snapshot, id, ids, owns),
  isActionCurrent: (action) => contractActionButtons.value.some(current => current === action),
  requestConfirmation: (prompt) => batchConfirmationRef.value?.confirm(prompt) ?? Promise.resolve(false),
  requestReason: (prompt) => contractReasonDialogRef.value?.request(prompt) ?? Promise.resolve(null),
  selectedIds,
  batchBusy,
  batchMessage,
  pageText,
  captureOperation: captureCollectionQueryOperation,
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
  resolveOpenNavigation: (input) => resolveContractActionOpenNavigation({
    actionId: input.actionId,
    url: input.url,
    entryTarget: input.entryTarget,
    sceneKey: input.sceneKey,
  }),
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
  executeProjectionRefresh,
  executeSceneMutation,
  executeButton: (payload) => executeButton({
    ...payload,
    meta: {
      action_id: actionId.value || undefined,
      menu_id: menuId.value || undefined,
      scene_key: sceneKey.value || undefined,
    },
  }),
  buildButtonRequest: buildContractActionButtonRequest,
  resolveResponseNavigation: resolveContractActionResponseNavigation,
  shouldNavigate: shouldNavigateContractAction,
});

provide(hierarchyCommandSurface, {
  actions: computed(() => actionId.value && menuId.value ? contractActionButtons.value : []),
  busy: batchBusy,
  feedback: batchMessage,
  run: runContractAction,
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
    pageText,
    restartLoadWithRouteSync: syncRouteStateAndReload,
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
    routeFilterClearedRaw: routeQueryMap.value.analysis_filters_cleared,
    routeSavedFilterRaw: routeQueryMap.value.saved_filter,
    routeSavedFilterClearedRaw: routeQueryMap.value.saved_filter_cleared,
    routeGroupByRaw: routeQueryMap.value.group_by,
    routeGroupClearedRaw: routeQueryMap.value.group_by_cleared,
    routeGroupValueRaw: routeQueryMap.value.group_value,
    sceneDefaultSortRaw: '',
    currentSortRaw: sortValue.value,
    activeContractFilterKey: activeContractFilterKey.value,
    activeSavedFilterKey: activeSavedFilterKey.value,
    activeGroupByField: activeGroupByField.value,
    contractSavedFilterChips: contractSavedFilterChips.value,
    contractGroupByChips: routeGroupByChips.value,
    currentPreferredViewModeRaw: preferredViewMode.value,
    buildWorkbenchRouteTarget,
    resolveWorkbenchQuery,
  buildScenePageRouteTarget,
    resolveCarryQuery,
    extractActionResId,
    resolveAction: async (menuTree, nextActionId, currentAction) => {
      if (route.name === 'page') {
        const bootstrap = await readScenePageContract(latestLoadRevalidatesContract);
        if (!bootstrap) return null;
        return resolveActionFromContract(
          menuTree,
          bootstrap.actionId,
          { ...(currentAction || {}), menu_id: bootstrap.menuId },
          bootstrap.store,
          bootstrap.menuId,
        );
      }
      return resolveAction(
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
      );
    },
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
    isLoadCurrent: isListLoadCurrent,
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
      contractLimit: effectiveListLimit.value,
      groupPageOffsets: groupPageOffsets.value,
    }),
    applyLoadRequestBlocked,
    executeLoadSuccessPhase,
    executeLoadCatchPhase,
    buildLoadSuccessDynamicInput,
    buildLoadSuccessPhaseInput,
    captureListReadScope,
    loadAnalysis,
  }),
});

const {
  buildLoadRequestInput,
} = useActionViewLoadRequestInputRuntime({
  staticInput: () => ({
    listProfile: listProfile.value,
    actionId: actionId.value,
    resolveFilterDomainExpressions: (contract: ContractV2NormalizedStore) => {
      const expressions = resolveFilterDomainExpressions();
      const bound = resolveBoundActionViewFieldFilter(
        activeCustomFilter.value, resolveContractV2SearchContract(contract),
      );
      return bound === null ? expressions : [...expressions, bound];
    },
    resolveEffectiveFilterDomain,
    resolveRouteRequestContext,
    resolveFilterContextLayers,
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
    isLoadCurrent: isListLoadCurrent,
    routeQueryMap: routeQueryMap.value,
    routeGroupValueRaw: routeQueryMap.value.group_value,
    activeGroupByField: activeGroupByField.value,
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

function applyListControl(patch: Record<string, unknown>): void {
  void applyRoutePatchAndReload(buildActionViewListControlPatch(patch));
}

function handleSearch(value: string): void {
  applyListControl({ search: value.trim() || undefined });
}

function handleSort(value: string): void {
  applyListControl({ order: value.trim() || undefined });
}

function handleFilter(value: 'all' | 'active' | 'archived'): void {
  applyListControl({ active_filter: value === 'all' ? undefined : value });
}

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

const collectionToolbarProps = computed(() => ({
  loading: isUiBusy.value,
  totalCount: vm.value.content.kind === 'list' ? undefined : listTotalCount.value,
  showViewSwitch: showViewSwitch.value,
  viewLabel: toolbarUiLabel('view_switch', '视图'),
  viewModes: toolbarViewModes.value,
  viewModeStatus: toolbarViewStatus.value,
  currentViewMode: vm.value.page.viewMode,
  viewModeLabels: toolbarViewModeLabels.value,
  searchValue: toolbarSearchDraft.value,
  searchPlaceholder: toolbarUiLabel('search_placeholder', '搜索关键字'),
  clearLabel: t('chip_action_clear', '清除'),
  filterLabel: toolbarUiLabel('filters', '筛选'),
  savedFilterLabel: toolbarUiLabel('saved_filters', '收藏夹'),
  sortLabel: toolbarUiLabel('sort', '排序'),
  groupLabel: toolbarUiLabel('group_by', '分组方式'),
  canCreateRecord: false,
  createLabel: toolbarUiLabel('create', '新建'),
  uiLabels: toolbarUiLabels.value,
  submitFavorite: async (payload) => activeCustomFilter.value?.queryMode === 'filter_domain'
    ? { saved: false, message: '请先清除原生字段筛选，再保存收藏。' }
    : handleSaveFavorite(payload),
  deleteFavorite: handleDeleteFavorite,
  favoriteContextKey: String(favoriteContextKey.value),
}));
const collectionToolbarEvents = {
  switchView: switchViewMode,
  searchCompositionStart: onToolbarSearchCompositionStart,
  searchCompositionEnd: onToolbarSearchCompositionEnd,
  searchInput: onToolbarSearchInput,
  searchSubmit: submitToolbarSearch,
  clearSearch: clearToolbarSearch,
};
const collectionQueryToolbarProps = computed(() => ({
  ...collectionToolbarProps.value,
  showFilter: showToolbarFilter.value,
  filterPrimary: vm.value.filters.quickFilters.primary,
  filterOverflow: vm.value.filters.quickFilters.overflow,
  activeFilterKey: activeContractFilterKey.value,
  showSavedFilter: showToolbarSavedFilter.value,
  savedFilterPrimary: vm.value.filters.savedFilters.primary,
  savedFilterOverflow: vm.value.filters.savedFilters.overflow,
  activeSavedFilterKey: activeSavedFilterKey.value,
  sortOptions: displaySortOptions.value,
  sortValue: sortValue.value,
  showGroup: showToolbarGroup.value,
  groupPrimary: vm.value.filters.groupBy.primary,
  groupOverflow: vm.value.filters.groupBy.overflow,
  customFilterEnabled: customSearchCapabilities.value.filterEnabled,
  customFilterLabel: customSearchCapabilities.value.filterLabel,
  customFilterFields: customFilterFields.value,
  customGroupEnabled: customSearchCapabilities.value.groupEnabled,
  customGroupLabel: customSearchCapabilities.value.groupLabel,
  customGroupFields: customGroupByChips.value,
  favoriteSaveLabel: customSearchCapabilities.value.favoriteLabel,
  activeCustomFilterLabel: activeCustomFilterLabel.value,
  activeGroupLabel: activeGroupByLabel.value,
  activeGroupKey: activeGroupByField.value,
}));
const collectionQueryToolbarEvents = {
  ...collectionToolbarEvents,
  filter: applyContractFilter,
  clearFilter: clearContractFilter,
  savedFilter: applySavedFilter,
  clearSavedFilter: clearSavedFilter,
  sort: handleSort,
  group: applyGroupBy,
  customGroup: applyCustomGroupBy,
  clearGroup: clearGroupBy,
  customFilter: applyCustomFilter,
  clearCustomFilter: clearCustomFilter,
};

const analysisQueryToolbarEvents = {
  ...collectionQueryToolbarEvents,
  filter: toggleAnalysisFilter,
  clearFilter: removeAnalysisFilter,
};

watch(
  searchTerm,
  (value) => {
    if (toolbarSearchComposing.value) return;
    toolbarSearchDraft.value = value || '';
  },
  { immediate: true },
);

function handleListPageChange(offset: number): void {
  const nextOffset = readActivityListOffset(offset);
  if (nextOffset === listOffset.value) return;
  void applyRoutePatchAndReload({ list_offset: nextOffset || undefined });
}

const listPageSizeOptions = computed(() => resolveActionViewPageSizeOptions(actionContract.value));
const effectiveListLimit = computed(() =>
  resolveActionViewSelectedPageSize(actionContract.value, routeQueryMap.value.list_limit) ?? contractLimit.value,
);

function handleListPageLimitChange(limit: number): void {
  const size = resolveActionViewSelectedPageSize(actionContract.value, limit);
  if (size === undefined || size === effectiveListLimit.value) return;
  applyListControl({ list_limit: size });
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
  const context = session.recordContext;
  return JSON.stringify([
    currentContextEpoch(),
    session.user?.id,
    session.roleSurface?.role_code,
    context?.company_id,
    context?.operation_strategy,
    context?.selected?.id,
    context?.request_context,
  ]);
}

function clearListColumnPreference() {
  setListColumnSaveStatus('idle');
  listColumnVisibility.value = {};
  listColumnOrder.value = [];
  listColumnWidths.value = {};
}

function applyListColumnPreference(stored: ListColumnPreference) {
  const preference = projectStoredListPreference(stored, listProfile.value?.preference_policy, listColumnOptions.value.map(column => column.name));
  const visibility: Record<string, boolean> = {};
  for (const name of preference.visible_columns || []) visibility[name] = true;
  for (const name of preference.hidden_columns || []) visibility[name] = false;
  const widths: Record<string, number> = {};
  for (const [name, width] of Object.entries(preference.column_widths || {})) {
    const normalizedWidth = normalizeListColumnWidth(width);
    if (normalizedWidth) widths[name] = normalizedWidth;
  }
  listColumnVisibility.value = visibility;
  listColumnOrder.value = preference.column_order || [];
  listColumnWidths.value = widths;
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
  const allowVisibility = preferencePolicy.allow_visibility === true;
  const allowOrder = preferencePolicy.allow_order === true;
  const allowWidth = preferencePolicy.allow_width === true;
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
  if (policy?.allow_visibility !== true || Object.keys(next).some((field) =>
    next[field] !== listColumnVisibility.value[field] && listColumnVisibilityBlockReason(policy, field))) return;
  listColumnVisibility.value = { ...next };
  await persistListColumnPreference('[list-columns] failed to save preference');
}

async function handleListColumnOrderChange(payload: { columnOrder: string[] }): Promise<void> {
  if (listProfile.value?.preference_policy?.allow_order !== true) return;
  const next = Array.isArray(payload.columnOrder) ? payload.columnOrder.map((item) => String(item || '').trim()).filter(Boolean) : [];
  listColumnOrder.value = next;
  await persistListColumnPreference('[list-columns] failed to save column order preference');
}

async function handleListColumnWidthsChange(payload: { columnWidths: Record<string, number> }): Promise<void> {
  if (listProfile.value?.preference_policy?.allow_width !== true) return;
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
  const policy = listProfile.value?.preference_policy;
  if (![policy?.allow_visibility, policy?.allow_order, policy?.allow_width].includes(true)) return;
  listColumnVisibility.value = {};
  listColumnOrder.value = [];
  listColumnWidths.value = {};
  await persistListColumnPreference('[list-columns] failed to reset column preferences');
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
    ]) : status.value === 'loading' && !actionContract.value ? undefined : null,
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
  records,
  resolveTargetModel: () => resolvedModelRef.value || model.value || '',
});
clearSelectionInvoker = selectionRuntimeClearSelection;

const {
  selectionActions,
  handleSelectionAction,
} = useActionViewSelectionActionRuntime({
  capabilities: collectionCapabilities,
  selectionEnabled,
  batchPolicy,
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
  resolveBatchWriteContext: () => currentListRead(resolvedModelRef.value || model.value)?.scope.context ?? null,
  resultPolicy: batchResultPolicy,
  retainBatchResult: batchResultRuntime.retain,
  buildIfMatchMap,
  buildIdempotencyKey,
  clearSelection,
  captureOperation: captureCollectionQueryOperation,
  reload: async () => {
    await requestLoadPage();
    return status.value === 'ok' || status.value === 'empty';
  },
  runDeclaredAction: (action) => runPresentedContractAction(action.key),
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
  resolveImportContext: () => currentListRead(resolvedModelRef.value || model.value)?.scope.context ?? null,
  importPolicy: computed(() => resolveNativeImportPolicy(resolveContractV2SurfacePolicies(actionContract.value).import_idempotency)),
  captureOperation: captureCollectionQueryOperation,
  reload: async () => {
    await requestLoadPage();
    return status.value === 'ok' || status.value === 'empty';
  },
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

function activateCollection(): void {
  if (isComponentActive.value) return;
  scrollRestorePending.value = true;
  isComponentActive.value = true;
}

onMounted(() => {
  activateCollection();
  if (!pageContractBootstrap && typeof window !== 'undefined') {
    window.addEventListener(RECORD_CONTEXT_CHANGED_EVENT, handleRecordContextChanged);
  }
});

onActivated(activateCollection);

onDeactivated(() => {
  isComponentActive.value = false;
});

onBeforeUnmount(() => {
  isComponentActive.value = false;
  if (!pageContractBootstrap && typeof window !== 'undefined') {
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
  () => [isComponentActive.value && !routeContextNavigationPending.value, route.fullPath] as const,
  async ([active, requestedPath], [wasActive], onCleanup) => {
    if (!active) return;
    if (route.name === 'page' && (!ownedActivityKey.value
      || normalizeScenePageViewType(route.query.view_mode) !== pageContractBootstrap?.value?.requestedViewType)) return;
    if (instanceActivityRouteKey.value && !captureInstanceRouteSnapshot()) return;
    updateActivityRuntimeQueryFromRoute();
    if (route.name !== 'page') listOffset.value = readActivityListOffset(route.query.list_offset);
    if (consumeCallerOwnedReload(requestedPath)) {
      applyRoutePreset(true);
      retainedRouteFullPath.value = requestedPath;
      return;
    }
    const activating = !wasActive;
    if (!activating && retainedRouteFullPath.value === requestedPath && status.value !== 'idle' && status.value !== 'loading') {
      applyRoutePreset(true);
      return;
    }
    latestLoadGeneration += 1;
    let current = true;
    onCleanup(() => { current = false; });
    const epoch = currentContextEpoch();
    const ownsRoute = () => current && isComponentActive.value && !routeContextNavigationPending.value
      && route.fullPath === requestedPath && isCurrentContextEpoch(epoch);
    renderErrorMessage.value = '';
    if (retainedRouteFullPath.value !== requestedPath) clearSelection();
    applyRoutePreset();
    if (await redirectMenuOnlyRouteIfNeeded() || !ownsRoute()) return;
    await requestLoadPage();
    if (!ownsRoute()) return;
    retainedRouteFullPath.value = requestedPath;
  },
);

watch(
  () => [isComponentActive.value, scrollRestorePending.value, status.value] as const,
  ([active, pending, loadStatus]) => {
    if (!active || !pending || loadStatus === 'idle' || loadStatus === 'loading'
      || (route.name === 'page' && !ownedActivityKey.value)) return;
    const path = route.fullPath;
    const epoch = currentContextEpoch();
    scrollRestorePending.value = false;
    restoreCollectionScroll(() => isComponentActive.value && route.fullPath === path && isCurrentContextEpoch(epoch));
  },
  { flush: 'post' },
);

function handleRecordContextChanged(): void {
  if (!isComponentActive.value) return;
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
