<template>
  <div v-if="matrix.rows.length" class="analysis-table-wrap">
    <ScSemanticTable class="analysis-table" :aria-label="title">
      <thead>
        <tr>
          <th scope="col" :rowspan="2">{{ labels.rowGroup }}</th>
          <th v-for="column in matrix.columns" :key="column.key" scope="colgroup" :colspan="model.measures.length">
            {{ column.label || labels.totalLabel }}
            <ScButton v-if="model.pivotLinks.column[column.key]" type="button" size="small" variant="ghost"
              :aria-label="branchLabel('column', column.key, column.label)"
              :aria-expanded="isExpanded('column', column.key)" data-analysis-expand="column"
              @click="openBranch('column', column.key, column.label)"
            >{{ isExpanded('column', column.key) ? labels.closeBranch : labels.expandBranch }}</ScButton>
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
            <th scope="row">
            {{ row.label || labels.totalLabel }}
              <ScButton v-if="model.pivotLinks.row[row.key]" type="button" size="small" variant="ghost"
                :aria-label="branchLabel('row', row.key, row.label)"
                :aria-expanded="isExpanded('row', row.key)" data-analysis-expand="row"
                @click="openBranch('row', row.key, row.label)"
              >{{ isExpanded('row', row.key) ? labels.closeBranch : labels.expandBranch }}</ScButton>
          </th>
            <template v-for="column in matrix.columns" :key="column.key">
              <td v-for="measure in model.measures" :key="measure.name">
                <ScButton
                  v-if="model.drilldownAllowed && row.cells.has(column.key)"
                  class="analysis-cell" type="button" variant="ghost" appearance="metric" size="small"
                  @click="emit('drilldown', row.cells.get(column.key)!.key)"
                >{{ displayMeasure(row.cells.get(column.key)?.measures[measure.name]) }}</ScButton>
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
      </ScSemanticTable>
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScSemanticTable from '../components/design-system/ScSemanticTable.vue';
import { buildPivotMatrix, type AnalysisSurfaceModel, type PivotAxis } from '../app/contracts/actionViewAnalysisContract';

const props = defineProps<{
  title: string;
  model: AnalysisSurfaceModel;
  labels: { rowGroup: string; totalLabel: string; expandBranch: string; closeBranch: string };
  expanded: string[];
}>();
const emit = defineEmits<{
  drilldown: [key: string];
  branch: [axis: PivotAxis, key: string, label: string];
}>();
const matrix = computed(() => buildPivotMatrix(props.model));
const formatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 12 });

function isExpanded(axis: PivotAxis, key: string): boolean {
  return props.expanded.includes(props.model.pivotLinks[axis][key]);
}

function branchLabel(axis: PivotAxis, key: string, label: string): string {
  const action = isExpanded(axis, key) ? props.labels.closeBranch : props.labels.expandBranch;
  return `${action} ${label || props.labels.totalLabel}`;
}

function openBranch(axis: PivotAxis, key: string, label: string) {
  const identity = props.model.pivotLinks[axis][key];
  if (identity) emit('branch', axis, identity, label || props.labels.totalLabel);
}

function displayMeasure(value: unknown): string {
  if (typeof value === 'number') return formatter.format(value);
  return typeof value === 'string' ? value : '—';
}
</script>

<style scoped>
.analysis-table-wrap { overflow: auto; }
.analysis-table { width: 100%; border-collapse: collapse; }
.analysis-table th, .analysis-table td { padding: 8px 12px; border: 1px solid var(--sc-border-secondary); text-align: end; white-space: nowrap; }
.analysis-table th { background: var(--sc-bg-secondary); }
.analysis-table th:first-child { text-align: start; }
.analysis-table tfoot td, .analysis-table td[data-analysis-row-total] { font-weight: 600; }
.analysis-cell { padding: 0; border: 0; background: transparent; color: var(--sc-semantic-surface-interactive); font: inherit; cursor: pointer; }
</style>
