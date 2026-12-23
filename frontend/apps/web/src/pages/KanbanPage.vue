<template>
  <section
    class="page sc-page sc-product-workspace-stack"
    data-product-page-mode="list"
    data-semantic-component="KanbanPage"
    :data-collection-state="status"
    :aria-busy="loading || undefined"
  >
    <PageHeader v-if="status === 'error'" :title="title" :subtitle="subtitle" />

    <ProductLoadingSkeleton
      v-if="loading && !hasRetainedContent"
      :title="title"
      mode="kanban"
      loading-label="正在载入数据"
    />
    <StatusPanel
      v-else-if="status === 'error'"
      :title="errorCopy.title"
      :message="errorCopy.message"
      :trace-id="error?.traceId || traceId"
      :error-code="error?.code || errorCode"
      :reason-code="error?.reasonCode"
      :error-category="error?.errorCategory"
      :error-details="error?.details"
      :retryable="error?.retryable"
      :hint="errorCopy.hint || errorHint"
      :suggested-action="error?.suggestedAction"
      variant="error"
      :on-retry="onReload"
    />
    <StatusPanel
      v-else-if="status === 'empty'"
      :title="emptyCopy.title"
      :message="emptyCopy.message"
      variant="info"
      :on-retry="onReload"
    />

    <template v-else>
      <slot name="toolbar"></slot>

      <section
        class="grid sc-product-main-surface"
        :class="{ 'is-refreshing': loading, 'is-workflow-board': workflowBoard }"
        :data-collection-presentation="workflowBoard ? 'workflow_board' : 'explicit_card'"
        :aria-busy="loading || undefined"
      >
        <span v-if="loading" class="refresh-status">正在刷新数据</span>
        <CollectionKanbanLane
          v-for="lane in displayLanes"
          :key="lane.key"
          :lane-key="lane.key"
          :label="lane.label"
          :record-count="lane.records.length"
          :show-header="workflowBoard"
        >
          <div v-for="(row, index) in lane.records" :key="String(row.id ?? index)">
            <CollectionKanbanRecordCard
              :record-key="String(row.id ?? index)"
              :title="rowTitle(row)"
              :tone="rowTone(row)"
              :statuses="cardStatuses(row)"
              :primary-facts="cardFacts(row, primaryMetaFields)"
              :secondary-facts="cardFacts(row, secondaryMetaFields)"
              open-label="打开记录"
              :disabled="recordOpenAvailable === false"
              @open="handleCard(row)"
            />
            <ScButton
              v-if="activityColumn && collaboration && Number(row.id) > 0"
              variant="ghost"
              size="small"
              @click="openActivities(row)"
            >
              <ScIcon name="calendar" :size="16" />
              {{ activityLabel(row) }}
            </ScButton>
          </div>
        </CollectionKanbanLane>
      </section>

      <KanbanRecordActivities
        v-if="activeActivityRecord"
        :key="activeActivityRecord.id"
        :record-id="activeActivityRecord.id"
        :record-title="activeActivityRecord.title"
        :model="recordModel || ''"
        :collaboration="collaboration"
        @close="closeActivities"
        @changed="activitiesChanged = true"
      />

      <CollectionPaginationFooter
        :mode="showPagination ? 'paged' : 'count'"
        :record-count-text="paginationTotalText"
        :loading="loading"
        :list-limit="listLimit"
        :current-page="currentPage"
        :total-records="listTotal ?? records.length"
        :show-page-size="false"
        :labels="paginationLabels"
        @page-select="selectPage"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import KanbanRecordActivities from './contractForm/KanbanRecordActivities.vue';
import { requireDeclaredNumber } from '../app/contract/contractGap';
import { resolveCollectionPageOffset } from '../app/presentation/collectionPaginationPresentation';
import StatusPanel from '../components/StatusPanel.vue';
import PageHeader from '../components/page/PageHeader.vue';
import ProductLoadingSkeleton from '../components/product-list/ProductLoadingSkeleton.vue';
import CollectionKanbanRecordCard, { type CollectionKanbanFact, type CollectionKanbanStatus } from '../components/product-list/CollectionKanbanRecordCard.vue';
import CollectionPaginationFooter from '../components/product-list/CollectionPaginationFooter.vue';
import CollectionKanbanLane from '../components/product-list/CollectionKanbanLane.vue';
import { resolveEmptyCopy, resolveErrorCopy, type StatusError } from '../composables/useStatus';
import { groupCollectionRecords } from '../app/runtime/collectionViewRuntime';
import {
  presentCollectionKanbanCell,
  presentCollectionKanbanTitle,
  type CollectionKanbanFieldOption,
} from '../app/presentation/collectionKanbanPresentation';
import { useRuntimeTimeZone } from '../app/runtimeTimeZone';

const props = defineProps<{
  title: string;
  status: 'loading' | 'ok' | 'empty' | 'error';
  loading: boolean;
  errorMessage?: string;
  traceId?: string;
  errorCode?: number | null;
  errorHint?: string;
  error?: StatusError | null;
  records: Array<Record<string, unknown>>;
  fields: string[];
  primaryFields?: string[];
  secondaryFields?: string[];
  statusFields?: string[];
  statusField?: string;
  fieldLabels?: Record<string, string>;
  fieldSelections?: Record<string, Array<{ value: string; label: string }>>;
  columnOptions?: Array<CollectionKanbanFieldOption & {
    activityPreviewFields?: { summary?: string; state?: string; exception?: string };
  }>;
  collaboration?: unknown;
  recordModel?: string;
  titleField: string;
  onReload: () => void;
  onCardClick: (row: Record<string, unknown>) => void;
  recordOpenAvailable?: boolean;
  subtitle: string;
  statusLabel: string;
  pageMode?: string;
  sceneKey?: string;
  listTotalCount?: number | null;
  listOffset?: number;
  listLimit?: number;
  onPageChange?: (offset: number) => void;
  presentationSemantic?: 'card' | 'workflow_board' | string;
  groupField?: string;
}>();
const activityColumn = computed(() => props.columnOptions?.find((column) => column.widget === 'kanban_activity'));
const activeActivityRecord = ref<{ id: number; title: string } | null>(null);
const activitiesChanged = ref(false);

function openActivities(row: Record<string, unknown>) {
  activeActivityRecord.value = { id: Number(row.id), title: rowTitle(row) };
  activitiesChanged.value = false;
}

function closeActivities() {
  activeActivityRecord.value = null;
  if (activitiesChanged.value) props.onReload();
  activitiesChanged.value = false;
}

function activityLabel(row: Record<string, unknown>) {
  const fields = activityColumn.value?.activityPreviewFields;
  const summary = fields?.summary ? row[fields.summary] : null;
  const severity = fields?.exception ? row[fields.exception] : null;
  const state = fields?.state ? row[fields.state] : null;
  const prefix = severity === 'danger' ? '异常待办' : severity === 'warning' ? '告警待办' : state === 'overdue' ? '逾期待办' : '待办';
  return typeof summary === 'string' && summary ? `${prefix} · ${summary}` : prefix;
}

const timeZone = useRuntimeTimeZone();
const errorCopy = computed(() =>
  resolveErrorCopy(
    props.error || null,
    props.errorMessage || 'Card load failed',
  ),
);
const emptyCopy = computed(() => resolveEmptyCopy('card'));
const hasRetainedContent = computed(() => props.records.length > 0 && props.fields.length > 0);
const workflowBoard = computed(() => props.presentationSemantic === 'workflow_board' && Boolean(props.groupField));
const displayLanes = computed(() => {
  if (!workflowBoard.value || !props.groupField) {
    return groupCollectionRecords(props.records, '');
  }
  return groupCollectionRecords(props.records, props.groupField, (value) => semanticCell(props.groupField!, value).text);
});

function normalizedFieldName(raw: unknown): string {
  if (typeof raw === 'string' || typeof raw === 'number') {
    const text = String(raw || '').trim();
    if (/^[A-Za-z_][A-Za-z0-9_]*$/.test(text)) return text;
    return text.match(/(?:^|[,{])\s*name\s*[:.]\s*\.?([A-Za-z_][A-Za-z0-9_]*)/i)?.[1] || '';
  }
  const row = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw as Record<string, unknown> : {};
  for (const candidate of [row.name, row.field_name, row.field_code, row.fieldCode, row.field]) {
    const name = candidate === raw ? '' : normalizedFieldName(candidate);
    if (name) return name;
  }
  return '';
}
const normalizedFields = computed(() => props.fields.map(normalizedFieldName).filter(Boolean));
const technicalFields = new Set(['id', 'create_uid', 'create_date', 'write_uid', 'write_date', '__last_update']);
const businessMetaField = (field: string) => field && field !== props.titleField
  && field !== activityColumn.value?.name && !technicalFields.has(field);
const fallbackMetaFields = computed(() => normalizedFields.value.filter(businessMetaField));
const statusMetaFields = computed(() => {
  const nativeLabels = (props.columnOptions || [])
    .filter((column) => column.widget === 'label_selection')
    .map((column) => column.name);
  const preferred = [...new Set([...nativeLabels, ...(props.statusFields || []).map(normalizedFieldName)])]
    .filter(businessMetaField);
  if (preferred.length) return preferred.slice(0, Math.max(2, nativeLabels.length));
  const declared = normalizedFieldName(props.statusField);
  return declared && businessMetaField(declared) ? [declared] : [];
});
const primaryMetaFields = computed(() => {
  const preferred = (props.primaryFields || []).map(normalizedFieldName).filter(
    (field) => businessMetaField(field) && !statusMetaFields.value.includes(field),
  );
  if (preferred.length) return preferred.slice(0, 2);
  return fallbackMetaFields.value.filter((field) => !statusMetaFields.value.includes(field)).slice(0, 2);
});
const secondaryMetaFields = computed(() => {
  const preferred = (props.secondaryFields || []).map(normalizedFieldName).filter(
    (field) =>
      businessMetaField(field)
      && !statusMetaFields.value.includes(field)
      && !primaryMetaFields.value.includes(field),
  );
  if (preferred.length) return preferred.slice(0, 3);
  return fallbackMetaFields.value
    .filter((field) => !statusMetaFields.value.includes(field) && !primaryMetaFields.value.includes(field))
    .slice(0, 3);
});

const paginationLabels = { region: '卡片分页' };
const listLimit = computed(() => requireDeclaredNumber(props.listLimit, {
  missing: 'search.defaults.limit',
  requiredDeclarationLayer: 'P0:smart_core:app_search_config.get_search_contract',
}));
const listTotal = computed(() => {
  if (props.listTotalCount === null || typeof props.listTotalCount === 'undefined') return null;
  const raw = Number(props.listTotalCount);
  if (!Number.isFinite(raw) || raw < 0) return null;
  return Math.trunc(raw);
});
const listOffset = computed(() => {
  const offset = Number(props.listOffset || 0);
  if (!Number.isFinite(offset) || offset <= 0) return 0;
  return Math.trunc(offset);
});
const totalPages = computed(() => {
  const total = listTotal.value || 0;
  return Math.max(1, Math.ceil(total / listLimit.value));
});
const currentPage = computed(() => Math.min(totalPages.value, Math.floor(listOffset.value / listLimit.value) + 1));
const showPagination = computed(() => listTotal.value !== null && props.status !== 'empty');
const paginationTotalText = computed(() => `共 ${listTotal.value ?? props.records.length} 条`);
function semanticCell(field: string, value: unknown, row: Record<string, unknown> = {}) {
  const presentation = presentCollectionKanbanCell({
    field,
    value,
    row,
    statusFields: statusMetaFields.value,
    fieldSelections: props.fieldSelections,
    columnOptions: props.columnOptions,
    timeZone: timeZone.value,
  });
  return { text: presentation.text, tone: presentation.tone, badgeSemantic: presentation.badgeSemantic };
}

function rowTone(row: Record<string, unknown>) {
  const field = statusMetaFields.value[0];
  return field ? semanticCell(field, row[field]).tone : 'neutral';
}

function rowTitle(row: Record<string, unknown>): string {
  return presentCollectionKanbanTitle({
    titleField: props.titleField,
    value: row[props.titleField],
    columnOptions: props.columnOptions,
  });
}

function cardFacts(row: Record<string, unknown>, fields: string[]): CollectionKanbanFact[] {
  return fields.map((field) => {
    const option = props.columnOptions?.find((column) => column.name === field);
    const avatar = Boolean(row[field]) && (
      option?.widget === 'many2one_avatar_employee' || option?.widget === 'many2one_avatar_user'
    );
    return { key: field, label: fieldLabel(field), value: semanticCell(field, row[field], row).text, avatar };
  });
}

function cardStatuses(row: Record<string, unknown>): CollectionKanbanStatus[] {
  return statusMetaFields.value.map((field) => {
    const cell = semanticCell(field, row[field], row);
    return {
      key: field,
      label: fieldLabel(field),
      value: cell.text,
      semantic: cell.badgeSemantic,
    };
  });
}

function fieldLabel(name: string) {
  const labels = props.fieldLabels || {};
  return labels[name] || name;
}

function handleCard(row: Record<string, unknown>) {
  props.onCardClick(row);
}

function selectPage(page: number) {
  props.onPageChange?.(resolveCollectionPageOffset({
    requestedOffset: (page - 1) * listLimit.value,
    total: listTotal.value,
    limit: listLimit.value,
  }));
}

</script>

<style scoped>
.page {
  display: grid;
  gap: var(--sc-product-workspace-stack-gap);
}


.grid {
  position: relative;
  display: grid;
  gap: 16px;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
}

.grid:not(.is-workflow-board) :deep(.collection-kanban-lane__cards) {
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
}

.grid.is-workflow-board {
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  align-items: start;
}

.grid.is-refreshing {
  pointer-events: none;
}

.grid.is-refreshing::before {
  position: absolute;
  z-index: 2;
  top: 0;
  right: 0;
  left: 0;
  height: 3px;
  background: linear-gradient(90deg, transparent 0%, var(--sc-semantic-surface-interactive) 45%, transparent 100%);
  background-size: 45% 100%;
  content: '';
  animation: kanban-refresh-progress 1.15s ease-in-out infinite;
}

.refresh-status {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

@keyframes kanban-refresh-progress {
  from { background-position: -80% 0; }
  to { background-position: 180% 0; }
}

@media (prefers-reduced-motion: reduce) {
  .grid.is-refreshing::before {
    animation: none;
    background: var(--sc-semantic-surface-interactive);
  }
}

</style>
