<template>
  <section class="analysis-page" :data-analysis-view="viewType" :data-analysis-state="model ? 'ready' : 'unavailable'">
    <slot name="toolbar" />
    <div v-if="!model" class="analysis-pivot-controls">
      <ScInlineState state="error" :label="error || labels.chartUnavailable" />
      <ScButton
v-if="viewType === 'pivot' && pivotCustomized" type="button" size="small" variant="secondary"
        @click="emit('pivotReset')">{{ labels.resetLayout }}</ScButton>
    </div>
    <template v-else>
    <ScInlineState v-if="error" class="analysis-runtime-error" state="error" :label="error" />
    <label v-if="model.measureOptions.length > 1" class="analysis-measure">
      {{ labels.measure }}
      <ScNativeSelect :value="model.measures[0]?.name" @change="selectMeasure">
        <option v-for="option in model.measureOptions" :key="option.name" :value="option.name">{{ option.label }}</option>
      </ScNativeSelect>
    </label>
    <label v-if="model.searchGroups.length" class="analysis-measure">
      {{ labels.searchGroup }}
      <ScNativeSelect data-analysis-search-group :value="model.selectedSearchGroups.length > 1 ? null : model.selectedSearchGroups[0] ?? ''" @change="selectSearchGroup">
        <option v-if="model.selectedSearchGroups.length > 1" :value="null" disabled>{{ labels.defaultGrouping }}</option>
        <option value="">{{ labels.viewGrouping }}</option>
        <option v-for="group in model.searchGroups" :key="group.key" :value="group.key">{{ group.label }}</option>
      </ScNativeSelect>
    </label>
    <p v-if="model.defaultFilters.length" class="analysis-default-filters">
      {{ labels.defaultFilters }} {{ model.defaultFilters.join('、') }}
    </p>
    <div v-if="model.dateFilters.length" class="analysis-pivot-controls">
      <ScDisclosure
v-for="filter in model.dateFilters" :key="filter.key" :data-analysis-date-filter="filter.key"
        :title="dateFilterTitle(filter)" :open="expandedDateFilter === filter.key"
        @update:open="emit('toggleDateFilter', filter.key)">
        <div class="analysis-period-options" role="group" :aria-label="filter.label">
          <ScCheckbox
v-for="option in filter.options" :key="option.key" :label="option.label"
            :checked="filter.activePeriods.includes(option.key)"
            @change="emit('searchPeriod', filter.key, option.key, $event)" />
        </div>
      </ScDisclosure>
    </div>
    <ScDisclosure
v-if="model.panel.length" :title="labels.searchPanel" :open="searchPanelOpen" data-analysis-search-panel
      @update:open="emit('toggleSearchPanel')">
      <fieldset v-for="section in model.panel" :key="section.id" :data-panel-section="section.id" class="analysis-facet">
        <legend>{{ section.label }}</legend>
        <span v-if="section.status !== 'available'">
          {{ section.reasonCode === 'RELATION_SEARCH_FACET_LIMIT' ? labels.panelLimit : labels.panelUnavailable }}
        </span>
        <template v-else>
          <div class="analysis-period-options" :class="{ 'analysis-facet-tree': section.hierarchical }">
            <div
v-for="option in section.values" :key="option.id"
              :style="section.hierarchical ? { marginInlineStart: `${option.depth * 1.25}rem` } : undefined">
              <ScRadio
v-if="section.select === 'one'" :value="option.id" :name="section.id"
                :label="panelOptionLabel(option)" :checked="section.activeValues.includes(option.id)"
                @change="selectPanelValue(section, option.id, $event)"
              >{{ panelOptionLabel(option) }}</ScRadio>
              <ScCheckbox
v-else :label="panelOptionLabel(option)" :checked="section.activeValues.includes(option.id)"
                @change="selectPanelValue(section, option.id, $event)" />
            </div>
          </div>
          <ScButton
v-if="section.activeValues.length" type="button" size="small" variant="ghost"
            @click="emit('searchPanel', section.id, [])">{{ labels.panelClear }}</ScButton>
        </template>
      </fieldset>
    </ScDisclosure>
    <AnalysisPivotControls
v-if="model.pivotOptions" :options="model.pivotOptions"
      :measures="activeMeasureNames" :axis-locked="model.selectedSearchGroups.length > 0"
      :customized="pivotCustomized" :labels="labels" @apply="emit('pivotEdit', $event)" @reset="emit('pivotReset')"
    />
    <div v-if="model.intervals.length" class="analysis-pivot-controls">
      <label v-for="item in model.intervals" :key="item.field.name" class="analysis-measure">
        {{ item.field.label }}{{ labels.interval }}
        <ScNativeSelect :data-analysis-interval="item.field.name" :value="item.value" @change="selectInterval(item.field.name, $event)">
          <option v-for="option in item.options" :key="option" :value="option">{{ labels.intervalLabels[option] ?? option }}</option>
        </ScNativeSelect>
      </label>
    </div>
    <div v-if="model.pivotLevels && !model.selectedSearchGroups.length && (pivotLimits.row || pivotLimits.column)" class="analysis-pivot-controls">
      <ScButton type="button" size="small" variant="secondary" @click="emit('transpose')">{{ labels.transpose }}</ScButton>
      <div v-for="axis in pivotAxes" v-show="pivotLimits[axis]" :key="axis" class="analysis-pivot-axis" :data-analysis-axis="axis">
        <span>{{ axis === 'row' ? labels.rowGroup : labels.columnGroup }}</span>
        <span v-if="model.pivotLevels[axis].length">{{ model.pivotLevels[axis].map(({ label }) => label).join(' / ') }}</span>
        <ScButton type="button" size="small" variant="ghost" :disabled="model.pivotLevels[axis].length === 0" @click="emit('pivotLevel', axis, -1)">{{ labels.collapse }}</ScButton>
        <ScButton type="button" size="small" variant="ghost" :disabled="model.pivotLevels[axis].length >= pivotLimits[axis]" @click="emit('pivotLevel', axis, 1)">{{ labels.expand }}</ScButton>
      </div>
    </div>
    <div v-if="model.pivotExport" class="analysis-pivot-controls">
      <ScButton type="button" size="small" variant="secondary" :disabled="exporting || !model.recordCount" @click="emit('exportPivot')">
        {{ labels.exportPivot }}
      </ScButton>
      <ScInlineState v-if="exportError" state="error" :label="exportError" />
    </div>
    <dl class="analysis-totals" :aria-label="labels.totalLabel" data-analysis-totals>
      <div><dt>{{ labels.recordCount }}</dt><dd>{{ model.recordCount }}</dd></div>
      <div v-for="measure in model.measures" :key="measure.name">
        <dt>{{ measure.label }}</dt><dd>{{ formatAnalysisMeasure(model.totals[measure.name], model.booleanLabels) }}</dd>
      </div>
    </dl>
    <ScInlineState
      v-if="model.viewType === 'graph' && model.measures[0] && !supportsAnalysisChartMeasure(model.measures[0])"
      state="error" :label="labels.chartNumericMeasureRequired"
    />
    <ScEmptyState v-else-if="!model.recordCount" :title="labels.emptyTitle" :description="labels.emptyHint" />
    <AnalysisPivotTable
v-else-if="model.viewType === 'pivot' && (model.groups.length || (model.dimensionCount && model.pivotAxisEntries?.row.length))"
      :title="title" :model="model" :labels="labels" :expanded="expanded"
      @branch="(axis, key, label) => emit('branch', axis, key, label)"
      @drilldown="emit('drilldown', $event)"
    />
    <ChartDatasetPanel v-else-if="chart" :model="chart" @point="openChartGroup" />
    <ScInlineState v-else-if="model.viewType === 'graph'" state="error" :label="labels.chartUnavailable" />
    <template v-if="model.pivotWindow">
      <div
v-for="axis in pivotAxes" v-show="model.pivotWindow[axis].previousOffset !== null || model.pivotWindow[axis].nextOffset !== null"
        :key="axis" class="analysis-pagination" :data-analysis-axis-page="axis"
      >
        <span>{{ axis === 'row' ? labels.rowGroup : labels.columnGroup }} {{ labels.axisPage }}</span>
        <ScButton
v-if="model.pivotWindow[axis].previousOffset !== null" type="button" size="small" variant="secondary"
          @click="emit('pivotPage', axis, model.pivotWindow[axis].previousOffset)"
        >{{ labels.previous }}</ScButton>
        <ScButton
v-if="model.pivotWindow[axis].nextOffset !== null" type="button" size="small" variant="secondary"
          @click="emit('pivotPage', axis, model.pivotWindow[axis].nextOffset)"
        >{{ labels.next }}</ScButton>
      </div>
    </template>
    <div v-else-if="offset || model.nextOffset !== null" class="analysis-pagination">
      <ScButton v-if="offset" type="button" size="small" variant="secondary" @click="emit('page', previousOffset)">
        {{ labels.previous }}
      </ScButton>
      <ScButton v-if="model.nextOffset !== null" type="button" size="small" variant="secondary" @click="emit('page', model.nextOffset)">
        {{ labels.next }}
      </ScButton>
    </div>
    <section
v-for="branch in branches" :key="branch.id" class="analysis-branch"
      :data-analysis-branch="branch.query.axis" :aria-busy="branch.loading"
    >
      <header class="analysis-branch-header">
        <h3>{{ branch.label }}</h3>
        <ScButton
v-if="branch.model?.pivotExport" type="button" size="small" variant="secondary"
          :disabled="exporting || !branch.model.recordCount" @click="emit('exportPivot', branch.id)"
        >{{ labels.exportBranch }}</ScButton>
        <ScButton type="button" size="small" variant="ghost" @click="emit('closeBranch', branch.id)">
          {{ labels.closeBranch }}
        </ScButton>
      </header>
      <p v-if="branch.loading" role="status">{{ labels.loadingBranch }}</p>
      <ScInlineState v-else-if="branch.error" state="error" :label="branch.error" />
      <template v-else-if="branch.model">
        <AnalysisPivotTable
:title="branch.label" :model="branch.model" :labels="labels" :expanded="expanded"
          @branch="(axis, key, label) => emit('branch', axis, key, label, branch.id)"
          @drilldown="emit('drilldown', $event, branch.id)"
        />
        <div v-if="branch.previous.length || branch.model.nextOffset !== null" class="analysis-pagination">
          <ScButton
v-if="branch.previous.length" type="button" size="small" variant="secondary"
            @click="emit('branchPage', branch.id, branch.previous[branch.previous.length - 1])"
          >{{ labels.previous }}</ScButton>
          <ScButton
v-if="branch.model.nextOffset !== null" type="button" size="small" variant="secondary"
            @click="emit('branchPage', branch.id, branch.model.nextOffset)"
          >{{ labels.next }}</ScButton>
        </div>
      </template>
    </section>
    <section v-if="drilldown || drilldownError || drilling" ref="details" class="analysis-drilldown" aria-live="polite" tabindex="-1" @keydown.esc.stop="emit('closeDrilldown')" data-analysis-drilldown>
      <ScButton type="button" size="small" variant="ghost" @click="emit('closeDrilldown')">{{ labels.close }}</ScButton>
      <p v-if="drilling">{{ labels.loading }}</p>
      <ScInlineState v-else-if="drilldownError" state="error" :label="drilldownError" />
      <template v-else-if="drilldown">
        <p>{{ labels.recordCount }} {{ drilldown.recordCount }}</p>
        <ul v-if="recordEntryAvailable && drilldown.recordIds.length">
          <li v-for="id in drilldown.recordIds" :key="id">
            <ScButton type="button" size="small" variant="ghost" @click="emit('openRecord', id)">
              {{ drilldown.recordLabels[id] }}
            </ScButton>
          </li>
        </ul>
      </template>
      <div v-if="recordEntryAvailable && !drilldownError && drilldown && (drilldown.previousOffset !== null || drilldown.nextOffset !== null)" class="analysis-pagination">
        <ScButton
          v-if="drilldown.previousOffset !== null" type="button" size="small" variant="secondary" :disabled="drilling"
          @click="emit('drilldownPage', drilldown.previousOffset)"
        >{{ labels.previousRecords }}</ScButton>
        <ScButton
          v-if="drilldown.nextOffset !== null" type="button" size="small" variant="secondary" :disabled="drilling"
          @click="emit('drilldownPage', drilldown.nextOffset)"
        >{{ labels.nextRecords }}</ScButton>
      </div>
    </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import AnalysisPivotControls from './AnalysisPivotControls.vue';
import AnalysisPivotTable from './AnalysisPivotTable.vue';
import ChartDatasetPanel from '../components/chart/ChartDatasetPanel.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScCheckbox from '../components/design-system/ScCheckbox.vue';
import ScDisclosure from '../components/design-system/ScDisclosure.vue';
import ScNativeSelect from '../components/design-system/ScNativeSelect.vue';
import ScRadio from '../components/design-system/ScRadio.vue';
import ScEmptyState from '../components/design-system/ScEmptyState.vue';
import ScInlineState from '../components/design-system/ScInlineState.vue';
import { buildAnalysisChart, formatAnalysisMeasure, supportsAnalysisChartMeasure, type AnalysisBranchState, type AnalysisDrilldownPage, type AnalysisPanelSection, type AnalysisPanelValue, type AnalysisSurfaceModel, type AnalysisViewType, type PivotAxis, type PivotEdit } from '../app/contracts/actionViewAnalysisContract';

const props = defineProps<{
  title: string;
  model: AnalysisSurfaceModel | null;
  expandedDateFilter: string;
  searchPanelOpen: boolean;
  viewType: AnalysisViewType;
  error: string;
  offset: number;
  previousOffset: number;
  drilling: boolean;
  drilldown: (AnalysisDrilldownPage & { recordLabels: Record<number, string> }) | null;
  drilldownError: string;
  recordEntryAvailable: boolean;
  branches: AnalysisBranchState[];
  pivotLimits: Record<PivotAxis, number>;
  pivotCustomized: boolean;
  exporting: boolean;
  exportError: string;
  labels: {
    searchPanel: string;
    panelUnavailable: string;
    panelLimit: string;
    panelClear: string;
    totalLabel: string; measure: string; rowGroup: string; recordCount: string; emptyTitle: string; emptyHint: string;
    searchGroup: string; viewGrouping: string; defaultGrouping: string; defaultFilters: string;
    axisPage: string; interval: string; intervalLabels: Record<string, string>;
    exportPivot: string; exportBranch: string;
    pivotLayout: string; addDimension: string; moveUp: string; moveDown: string; removeDimension: string;
    applyLayout: string; resetLayout: string;
    columnGroup: string; transpose: string; collapse: string; expand: string;
    expandBranch: string; closeBranch: string; loadingBranch: string;
    chartUnavailable: string; chartNumericMeasureRequired: string; previous: string; next: string; record: string; loading: string; close: string;
    previousRecords: string; nextRecords: string;
  };
}>();
const details = ref<HTMLElement | null>(null);
let origin: HTMLElement | null = null;
watch(details, panel => {
  if (panel) {
    origin = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panel.focus();
  } else {
    if (origin?.isConnected && document.activeElement === document.body) origin.focus();
    origin = null;
  }
}, { flush: 'post' });
const pivotAxes = ['row', 'column'] as const;
const emit = defineEmits<{ toggleSearchPanel: []; searchPanel: [key: string, values: AnalysisPanelValue[]]; toggleDateFilter: [key: string]; searchPeriod: [key: string, period: string, checked: boolean]; searchGroup: [key: string]; interval: [field: string, interval: string]; transpose: []; pivotEdit: [edit: PivotEdit]; pivotReset: []; exportPivot: [branchId?: string]; pivotLevel: [axis: PivotAxis, step: number]; page: [offset: number]; measure: [name: string]; drilldown: [key: string, branchId?: string]; branch: [axis: PivotAxis, key: string, label: string, parentId?: string]; closeBranch: [id: string]; branchPage: [id: string, offset: number]; pivotPage: [axis: PivotAxis, offset: number]; closeDrilldown: []; drilldownPage: [offset: number]; openRecord: [id: number] }>();
const activeMeasureNames = computed(() => props.model?.measures.map(({ name }) => name) ?? []);
const expanded = computed(() => props.branches.map(({ id }) => id));
const chart = computed(() => props.model?.viewType === 'graph' ? buildAnalysisChart(props.model, props.title, props.labels.totalLabel) : null);

function dateFilterTitle(filter: AnalysisSurfaceModel['dateFilters'][number]) {
  const labels = filter.options.filter(({ key }) => filter.activePeriods.includes(key)).map(({ label }) => label);
  return labels.length ? `${filter.label} · ${labels.join('、')}` : filter.label;
}

function panelOptionLabel(option: AnalysisPanelSection['values'][number]) {
  return option.count === undefined ? option.label : `${option.label}（${option.count}）`;
}

function selectPanelValue(section: AnalysisPanelSection, value: AnalysisPanelValue, checked: boolean) {
  const selected = new Set(section.select === 'one' ? [] : section.activeValues);
  if (checked) selected.add(value);
  else selected.delete(value);
  emit('searchPanel', section.id, [...selected]);
}

function selectMeasure(event: Event) {
  const field = (event.target as HTMLSelectElement).value;
  if (props.model?.measureOptions.some(({ name }) => name === field)) emit('measure', field);
}

function selectSearchGroup(event: Event) {
  emit('searchGroup', (event.target as HTMLSelectElement).value);
}

function selectInterval(field: string, event: Event) {
  emit('interval', field, (event.target as HTMLSelectElement).value);
}

function openChartGroup(point: { seriesIndex: number; dataIndex: number }) {
  if (!props.model?.drilldownAllowed || !chart.value) return;
  const series = chart.value.series[point.seriesIndex];
  const item = chart.value.chartType === 'pie' ? series?.points[point.dataIndex]
    : series?.points.find(({ dimensionValue }) => dimensionValue === chart.value?.categories[point.dataIndex]);
  if (item?.groupKey) emit('drilldown', item.groupKey);
}
</script>

<style scoped>
.analysis-default-filters { margin: 0; color: var(--sc-text-secondary); }
.analysis-page { display: grid; gap: 16px; min-width: 0; }
.analysis-totals { display: flex; flex-wrap: wrap; gap: 16px 28px; margin: 0; }
.analysis-totals dt { color: var(--sc-text-secondary); font-size: 13px; }
.analysis-totals dd { margin: 4px 0 0; font-variant-numeric: tabular-nums; }
.analysis-measure { display: flex; align-items: center; gap: 8px; }
.analysis-pivot-controls, .analysis-pivot-axis { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
.analysis-period-options { display: flex; flex-wrap: wrap; gap: 8px 16px; padding: 8px 0; }
.analysis-facet-tree { flex-direction: column; align-items: flex-start; }
.analysis-facet { border: 0; margin: 8px 0; padding: 0; }
.analysis-branch { display: grid; gap: 8px; border-top: 1px solid var(--sc-border-secondary); padding-top: 12px; }
.analysis-branch-header { display: flex; align-items: center; justify-content: space-between; }
.analysis-branch-header h3 { margin: 0; }
.analysis-pagination { display: flex; justify-content: flex-end; gap: 8px; }
.analysis-drilldown ul { display: flex; flex-wrap: wrap; gap: 8px; padding: 0; list-style: none; }
</style>
