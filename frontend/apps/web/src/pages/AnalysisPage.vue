<template>
  <section class="analysis-page" :data-analysis-view="viewType" :data-analysis-state="model ? 'ready' : 'unavailable'">
    <slot name="toolbar" />
    <ScInlineState v-if="!model" state="error" :label="error || labels.chartUnavailable" />
    <template v-else>
    <label v-if="model.measureOptions.length > 1" class="analysis-measure">
      {{ labels.measure }}
      <select :value="model.measures[0]?.name" @change="selectMeasure">
        <option v-for="option in model.measureOptions" :key="option.name" :value="option.name">{{ option.label }}</option>
      </select>
    </label>
    <label v-if="model.searchGroups.length" class="analysis-measure">
      {{ labels.searchGroup }}
      <select data-analysis-search-group :value="model.selectedSearchGroups.length > 1 ? null : model.selectedSearchGroups[0] ?? ''" @change="selectSearchGroup">
        <option v-if="model.selectedSearchGroups.length > 1" :value="null" disabled>{{ labels.defaultGrouping }}</option>
        <option value="">{{ labels.viewGrouping }}</option>
        <option v-for="group in model.searchGroups" :key="group.key" :value="group.key">{{ group.label }}</option>
      </select>
    </label>
    <p v-if="model.defaultFilters.length" class="analysis-default-filters">
      {{ labels.defaultFilters }} {{ model.defaultFilters.join('、') }}
    </p>
    <div v-if="model.intervals.length" class="analysis-pivot-controls">
      <label v-for="item in model.intervals" :key="item.field.name" class="analysis-measure">
        {{ item.field.label }}{{ labels.interval }}
        <select :data-analysis-interval="item.field.name" :value="item.value" @change="selectInterval(item.field.name, $event)">
          <option v-for="option in item.options" :key="option" :value="option">{{ labels.intervalLabels[option] ?? option }}</option>
        </select>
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
    <dl class="analysis-totals" :aria-label="labels.totalLabel" data-analysis-totals>
      <div><dt>{{ labels.recordCount }}</dt><dd>{{ model.recordCount }}</dd></div>
      <div v-for="measure in model.measures" :key="measure.name">
        <dt>{{ measure.label }}</dt><dd>{{ displayMeasure(model.totals[measure.name]) }}</dd>
      </div>
    </dl>
    <ScEmptyState v-if="!model.recordCount" :title="labels.emptyTitle" :description="labels.emptyHint" />
    <div v-else-if="matrix?.rows.length" class="analysis-table-wrap">
      <table class="analysis-table" :aria-label="title">
        <thead>
          <tr>
            <th scope="col" :rowspan="2">{{ labels.rowGroup }}</th>
            <th v-for="column in matrix.columns" :key="column.key" scope="colgroup" :colspan="model.measures.length">
              {{ column.label || labels.totalLabel }}
            </th>
            <th v-if="model.pivotLevels?.column.length" scope="colgroup" :colspan="model.measures.length">{{ labels.totalLabel }}</th>
          </tr>
          <tr>
            <template v-for="column in matrix.columns" :key="column.key">
              <th v-for="measure in model.measures" :key="measure.name" scope="col">{{ measure.label }}</th>
            </template>
            <template v-if="model.pivotLevels?.column.length">
              <th v-for="measure in model.measures" :key="measure.name" scope="col">{{ measure.label }}</th>
            </template>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in matrix.rows" :key="row.key">
            <th scope="row">{{ row.label || labels.totalLabel }}</th>
            <template v-for="column in matrix.columns" :key="column.key">
              <td v-for="measure in model.measures" :key="measure.name">
                <button
                  v-if="model.drilldownAllowed && row.cells.has(column.key)"
                  class="analysis-cell"
                  type="button"
                  @click="emit('drilldown', row.cells.get(column.key)!.key)"
                >{{ displayMeasure(row.cells.get(column.key)?.measures[measure.name]) }}</button>
                <span v-else>{{ displayMeasure(row.cells.get(column.key)?.measures[measure.name]) }}</span>
              </td>
            </template>
            <template v-if="model.pivotLevels?.column.length">
              <td v-for="measure in model.measures" :key="measure.name" data-analysis-row-total>{{ displayMeasure(row.totals[measure.name]) }}</td>
            </template>
          </tr>
        </tbody>
        <tfoot v-if="model.pivotLevels?.row.length">
          <tr>
            <th scope="row">{{ labels.totalLabel }}</th>
            <template v-for="column in matrix.columns" :key="column.key">
              <td v-for="measure in model.measures" :key="measure.name" data-analysis-column-total>{{ displayMeasure(column.totals[measure.name]) }}</td>
            </template>
            <template v-if="model.pivotLevels?.column.length">
              <td v-for="measure in model.measures" :key="measure.name" data-analysis-grand-total>{{ displayMeasure(model.totals[measure.name]) }}</td>
            </template>
          </tr>
        </tfoot>
      </table>
    </div>
    <ChartDatasetPanel v-else-if="chart" :model="chart" @point="openChartGroup" />
    <ScInlineState v-else-if="model.viewType === 'graph'" state="error" :label="labels.chartUnavailable" />
    <div v-if="offset || model.nextOffset !== null" class="analysis-pagination">
      <ScButton v-if="offset" type="button" size="small" variant="secondary" @click="emit('page', previousOffset)">
        {{ labels.previous }}
      </ScButton>
      <ScButton v-if="model.nextOffset !== null" type="button" size="small" variant="secondary" @click="emit('page', model.nextOffset)">
        {{ labels.next }}
      </ScButton>
    </div>
    <section v-if="drilldown || drilldownError || drilling" class="analysis-drilldown" aria-live="polite" data-analysis-drilldown>
      <ScButton type="button" size="small" variant="ghost" @click="emit('closeDrilldown')">{{ labels.close }}</ScButton>
      <p v-if="drilling">{{ labels.loading }}</p>
      <ScInlineState v-else-if="drilldownError" state="error" :label="drilldownError" />
      <template v-else-if="drilldown">
        <p>{{ labels.recordCount }} {{ drilldown.recordCount }}</p>
        <ul v-if="drilldown.recordIds.length">
          <li v-for="id in drilldown.recordIds" :key="id">
            <ScButton v-if="recordEntryAvailable" type="button" size="small" variant="ghost" @click="emit('openRecord', id)">
              {{ labels.record }} #{{ id }}
            </ScButton>
            <span v-else>{{ labels.record }} #{{ id }}</span>
          </li>
        </ul>
      </template>
    </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ChartDatasetPanel from '../components/chart/ChartDatasetPanel.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScEmptyState from '../components/design-system/ScEmptyState.vue';
import ScInlineState from '../components/design-system/ScInlineState.vue';
import { buildAnalysisChart, buildPivotMatrix, type AnalysisSurfaceModel, type AnalysisViewType, type PivotAxis } from '../app/contracts/actionViewAnalysisContract';

const props = defineProps<{
  title: string;
  model: AnalysisSurfaceModel | null;
  viewType: AnalysisViewType;
  error: string;
  offset: number;
  previousOffset: number;
  drilling: boolean;
  drilldown: { recordIds: number[]; recordCount: number } | null;
  drilldownError: string;
  recordEntryAvailable: boolean;
  pivotLimits: Record<PivotAxis, number>;
  labels: {
    totalLabel: string; measure: string; rowGroup: string; recordCount: string; emptyTitle: string; emptyHint: string;
    searchGroup: string; viewGrouping: string; defaultGrouping: string; defaultFilters: string;
    interval: string; intervalLabels: Record<string, string>;
    columnGroup: string; transpose: string; collapse: string; expand: string;
    chartUnavailable: string; previous: string; next: string; record: string; loading: string; close: string;
  };
}>();
const pivotAxes = ['row', 'column'] as const;
const emit = defineEmits<{ searchGroup: [key: string]; interval: [field: string, interval: string]; transpose: []; pivotLevel: [axis: PivotAxis, step: number]; page: [offset: number]; measure: [name: string]; drilldown: [key: string]; closeDrilldown: []; openRecord: [id: number] }>();
const matrix = computed(() => props.model?.viewType === 'pivot' ? buildPivotMatrix(props.model) : null);
const chart = computed(() => props.model?.viewType === 'graph' ? buildAnalysisChart(props.model, props.title, props.labels.totalLabel) : null);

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

function displayMeasure(value: unknown): string {
  if (typeof value === 'number') return new Intl.NumberFormat(undefined, { maximumFractionDigits: 12 }).format(value);
  return typeof value === 'string' ? value : '—';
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
.analysis-table tfoot td, .analysis-table td[data-analysis-row-total] { font-weight: 600; }
.analysis-table-wrap { overflow: auto; }
.analysis-table { width: 100%; border-collapse: collapse; }
.analysis-table th, .analysis-table td { padding: 8px 12px; border: 1px solid var(--sc-border-secondary); text-align: end; white-space: nowrap; }
.analysis-table th { background: var(--sc-bg-secondary); }
.analysis-table th:first-child { text-align: start; }
.analysis-cell { padding: 0; border: 0; background: transparent; color: var(--sc-semantic-surface-interactive); font: inherit; cursor: pointer; }
.analysis-pagination { display: flex; justify-content: flex-end; gap: 8px; }
.analysis-drilldown ul { display: flex; flex-wrap: wrap; gap: 8px; padding: 0; list-style: none; }
</style>
