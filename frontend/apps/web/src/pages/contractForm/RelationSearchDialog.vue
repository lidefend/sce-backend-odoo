<template>
  <ScDialog
    :open="dialog.open"
    :title="dialog.title"
    :close-label="dialog.labels.close || '关闭'"
    size="wide"
    panel-class="relation-dialog"
    appearance="workspace"
    data-professional-relation-lifecycle="search"
    @close="$emit('close')"
  >
      <div class="relation-dialog-search" role="search">
        <ScInput
          ref="searchInputRef"
          class="relation-dialog-search__input"
          type="search"
          autofocus
          :model-value="dialog.keyword"
          :placeholder="dialog.labels.search_placeholder || '输入名称搜索'"
          :aria-busy="dialog.loading || undefined"
          :aria-label="dialog.labels.search_placeholder || '输入名称搜索'"
          @update:model-value="updateKeyword"
          @keydown.enter.prevent="!dialog.loading && $emit('search')"
        />
        <ScButton :disabled="dialog.loading" @click="$emit('search')">
          {{ dialog.labels.search || '搜索' }}
        </ScButton>
      </div>
    <div class="relation-dialog-content">
      <RelationSearchControlsPanel
        :controls="dialog.controls" :selection="dialog.selection" :result="dialog.result"
        :show-counts="!pendingSearch && !dialog.loading && !dialog.error && !dialog.scopeChanged"
        :disabled="busy || dialog.loading || dialog.scopeChanged"
        @selection-change="updateSelection"
      />
      <div v-if="dialog.result?.groups.length && !dialog.error" class="relation-dialog-search">
        <ScSelect
          :model-value="dialog.activeGroup"
          :options="dialog.result.groups.map(group => ({ value: group.key, label: group.label }))"
          aria-label="当前分组"
          :disabled="dialog.loading"
          @update:model-value="emit('active-group', $event)"
        />
        <ScButton
          v-if="dialog.result.previousWindow !== undefined" :disabled="dialog.loading" variant="ghost"
          @click="changeGroupWindow(dialog.result.previousWindow)"
        >上一批分组</ScButton>
        <ScButton
          v-if="dialog.result.nextWindow !== undefined" :disabled="dialog.loading" variant="ghost"
          @click="changeGroupWindow(dialog.result.nextWindow)"
        >下一批分组</ScButton>
        <ScButton
          v-if="currentGroup?.prev !== undefined" :disabled="dialog.loading" variant="ghost"
          @click="changeGroupPage(currentGroup.prev)"
        >分组上一页</ScButton>
        <ScButton
          v-if="currentGroup?.next !== undefined" :disabled="dialog.loading" variant="ghost"
          @click="changeGroupPage(currentGroup.next)"
        >分组下一页</ScButton>
      </div>
      <div v-if="dialog.result?.page && !dialog.loading && !dialog.error && !pendingSearch
        && (dialog.result.page.previous !== undefined || dialog.result.page.next !== undefined)" class="relation-dialog-search">
        <ScButton v-if="dialog.result.page.previous !== undefined" variant="ghost"
          @click="emit('page', dialog.result.page.previous)">上一页</ScButton>
        <ScButton v-if="dialog.result.page.next !== undefined" variant="ghost"
          @click="emit('page', dialog.result.page.next)">下一页</ScButton>
      </div>
      <p v-if="currentGroup?.pageNotice" role="status">{{ currentGroup.pageNotice }}</p>
      <p v-if="dialog.error" class="validation-error" role="alert">{{ dialog.error }}</p>
      <p v-if="pendingSearch && !dialog.error" role="status">按回车或点击“搜索”查看结果</p>
      <ScLoading v-if="dialog.loading" class="relation-dialog-loading" :label="dialog.labels.loading || '正在加载关系记录'" />
      <div v-if="!dialog.loading && !dialog.error && !pendingSearch" class="relation-dialog-table-wrap">
        <ScTable
          v-if="dialog.rows.length"
          class="relation-dialog-table" appearance="flush" :aria-busy="dialog.loading || undefined"
          :label="dialog.title" :data="relationTableRows" :columns="relationTableColumns" row-key="id" size="small"
          role="listbox"
          :row-class-name="relationRowClassName" :row-attributes="relationRowAttributes"
          @row-click="onTableSelect" @row-dblclick="onTableConfirm" />
        <ScEmptyState v-if="!dialog.loading && !dialog.rows.length" :title="emptyPageLabel" />
      </div>
      <div v-if="!dialog.loading && !dialog.error && !pendingSearch" class="relation-dialog-mobile-results" role="listbox" :aria-label="dialog.title" :aria-busy="dialog.loading || undefined">
        <div
          v-for="row in dialog.rows"
          :key="`rel-card-${row.id}`"
          class="relation-dialog-result-card"
          :class="{ 'relation-dialog-result-card--active': dialog.selectedId === row.id }"
          data-semantic-component="RelationSearchResult"
          data-semantic-layout="mobile-card"
          :data-record-id="row.id"
          role="option"
          :tabindex="row.id === tabStopId ? 0 : -1"
          :aria-selected="dialog.selectedId === row.id"
          @click="$emit('select-row', row)"
          @dblclick="$emit('confirm', row)"
          @keydown.space.prevent="$emit('select-row', row)"
          @keydown.enter.prevent="$emit('confirm', row)"
          @keydown="navigateResult($event, row)"
        >
          <span aria-hidden="true"><ScIcon v-if="dialog.selectedId === row.id" name="check" :size="16" /></span>
          <span class="relation-dialog-result-content">
            <span class="relation-dialog-result-head">
              <strong>{{ relationSearchPrimaryText(row) }}</strong>
              <span v-if="dialog.selectedId === row.id">已选择</span>
            </span>
            <span v-if="dialog.columns.length > 1" class="relation-dialog-result-facts">
              <span v-for="column in dialog.columns.slice(1)" :key="`${row.id}-card-${column.name}`">
                <small>{{ column.label }}</small>
                <em>{{ relationSearchCell(row, column) || FIELD_VALUE_EMPTY_TEXT }}</em>
              </span>
            </span>
          </span>
        </div>
        <ScEmptyState v-if="!dialog.loading && !dialog.rows.length" :title="emptyPageLabel" />
      </div>
    </div>
      <footer class="relation-dialog-footer">
        <span v-if="!dialog.error && !pendingSearch && !dialog.loading" class="relation-dialog-count">{{ recordCountLabel }}</span>
        <span class="relation-dialog-footer-spacer"></span>
        <span class="relation-dialog-footer-actions">
          <ScButton variant="ghost" :disabled="busy" @click="$emit('close')">
            {{ dialog.labels.cancel || '取消' }}
          </ScButton>
          <ScButton
            v-if="dialog.createMode !== 'none'"
            variant="secondary"
            :disabled="busy || dialog.loading || dialog.scopeChanged"
            @click="$emit('create')"
          >
            {{ dialog.labels.create || '新建' }}
          </ScButton>
          <ScButton
            variant="primary"
            :disabled="busy || dialog.loading || Boolean(dialog.error) || !dialog.selectedId"
            @click="$emit('confirm')"
          >
            {{ dialog.labels.select || '选择' }}
          </ScButton>
        </span>
      </footer>
  </ScDialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import {
  FIELD_VALUE_EMPTY_TEXT,
  FIELD_VALUE_FALSE_TEXT,
  FIELD_VALUE_TRUE_TEXT,
  formatTemporalFieldValue,
} from '../../utils/fieldSemantics.ts';
import { useRuntimeTimeZone } from '../../app/runtimeTimeZone';
import ScButton from '../../components/design-system/ScButton.vue';
import ScTable from '../../components/design-system/ScTable.vue';
import ScDialog from '../../components/design-system/ScDialog.vue';
import ScEmptyState from '../../components/design-system/ScEmptyState.vue';
import ScInput from '../../components/design-system/ScInput.vue';
import ScLoading from '../../components/design-system/ScLoading.vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import { relationSearchText } from './relationDescriptor';
import RelationSearchControlsPanel from './RelationSearchControlsPanel.vue';
import type { RelationSearchControls, RelationSearchResult, RelationSearchSelection } from './relationSearchControls';
import type { RelationSearchColumn, RelationSearchRow, RelationUiLabels } from './types';

export type RelationSearchDialogState = {
  open: boolean;
  fieldName: string;
  occurrenceKey?: string;
  title: string;
  keyword: string;
  loading: boolean;
  error: string;
  scopeChanged: boolean;
  rows: RelationSearchRow[];
  columns: RelationSearchColumn[];
  selectedId: number | null;
  controls?: RelationSearchControls;
  selection: RelationSearchSelection;
  result?: RelationSearchResult;
  activeGroup: string;
  createMode: 'none' | 'quick' | 'page' | 'dialog';
  labels: RelationUiLabels;
};

const timeZone = useRuntimeTimeZone();
const props = defineProps<{
  dialog: RelationSearchDialogState;
  busy: boolean;
}>();

const emptyPageLabel = computed(() => props.dialog.result?.page?.previous !== undefined
  ? '本页已无记录，可返回上一页。' : props.dialog.labels.empty || '未找到匹配记录');

const recordCountLabel = computed(() => {
  const page = props.dialog.result?.page;
  if (page) {
    const count = props.dialog.rows.length;
    const position = count > 1 ? `${page.offset + 1}–${page.offset + count}` : String(page.offset + 1);
    const range = count ? `显示第 ${position} 条` : '本页显示 0 条';
    return page.total === undefined ? range : `${range}，共 ${page.total} 条`;
  }
  const template = props.dialog.labels.record_count || '%s 条记录';
  const count = String(props.dialog.rows.length);
  return '当前显示 ' + (template.includes('%s') ? template.replace('%s', count) : `${count} ${template}`.trim());
});

const emit = defineEmits<{
  close: [];
  search: [];
  page: [offset: number];
  create: [];
  confirm: [row?: RelationSearchRow];
  'select-row': [row: RelationSearchRow];
  'keyword-change': [keyword: string];
  'selection-change': [selection: RelationSearchSelection];
  'group-page': [selection: RelationSearchSelection];
  'active-group': [key: string];
}>();

const pendingSearch = ref(false);
function updateSelection(selection: RelationSearchSelection) {
  pendingSearch.value = true;
  emit('selection-change', selection);
}
function updateKeyword(value: string | number) {
  if (String(value) === props.dialog.keyword) return;
  pendingSearch.value = true;
  emit('keyword-change', String(value));
}
watch(() => props.dialog.loading, loading => {
  if (loading) pendingSearch.value = false;
}, { flush: 'sync' });
const currentGroup = computed(() => props.dialog.result?.groups.find(row => row.key === props.dialog.activeGroup));

function changeGroupWindow(offset: number) {
  emit('group-page', { ...props.dialog.selection, groupOffset: offset, rowOffsets: {} });
}
function changeGroupPage(offset: number) {
  emit('group-page', {
    ...props.dialog.selection, rowOffsets: { ...props.dialog.selection.rowOffsets, [props.dialog.activeGroup]: offset },
  });
}

const searchInputRef = ref<InstanceType<typeof ScInput> | null>(null);
const relationTableRows = computed(() => props.dialog.rows.map((row) => ({ ...row.values, ...row, id: row.id })));
const relationTableColumns = computed(() => props.dialog.columns.map((column) => ({
  colKey: column.name,
  title: column.label,
  cell: (_h: unknown, { row }: { row: RelationSearchRow }) => relationSearchCell(row, column),
})));

function tableRow(context: unknown): RelationSearchRow | null {
  if (!context || typeof context !== 'object') return null;
  const row = (context as { row?: unknown }).row;
  return row && typeof row === 'object' && 'id' in row ? row as RelationSearchRow : null;
}
function relationRowClassName(context: unknown) {
  const row = tableRow(context);
  return row?.id === props.dialog.selectedId ? 'relation-dialog-row--active' : '';
}
const tabStopId = computed(() => props.dialog.selectedId ?? props.dialog.rows[0]?.id);
function navigateResult(event: KeyboardEvent, row: RelationSearchRow) {
  const rows = props.dialog.rows;
  const index = rows.findIndex(item => item.id === row.id);
  if (index < 0) return;
  let targetIndex: number;
  switch (event.key) {
    case 'ArrowDown': targetIndex = Math.min(index + 1, rows.length - 1); break;
    case 'ArrowUp': targetIndex = Math.max(index - 1, 0); break;
    case 'Home': targetIndex = 0; break;
    case 'End': targetIndex = rows.length - 1; break;
    default: return;
  }
  event.preventDefault();
  const target = rows[targetIndex];
  emit('select-row', target);
  const option = event.currentTarget as HTMLElement;
  option.closest('[role="listbox"]')?.querySelector<HTMLElement>(`[role="option"][data-record-id="${target.id}"]`)?.focus();
}
function relationRowAttributes(context: unknown): Record<string, unknown> {
  const row = tableRow(context);
  return {
    'data-semantic-component': 'RelationSearchResult',
    'data-semantic-layout': 'table-row',
    'data-record-id': row?.id,
    role: 'option',
    tabindex: row?.id === tabStopId.value ? 0 : -1,
    'aria-selected': row?.id === props.dialog.selectedId,
    onKeydown: (event: KeyboardEvent) => {
      if (!row) return;
      if (event.key === ' ') { event.preventDefault(); emit('select-row', row); }
      else if (event.key === 'Enter') { event.preventDefault(); emit('confirm', row); }
      else navigateResult(event, row);
    },
  };
}
function onTableSelect(context: unknown) { const row = tableRow(context); if (row) emit('select-row', row); }
function onTableConfirm(context: unknown) {
  const row = tableRow(context);
  if (row) emit('confirm', row);
}

watch(
  () => props.dialog.open,
  async (open) => {
    pendingSearch.value = false;
    if (!open) return;
    await nextTick();
    searchInputRef.value?.focus();
  },
  { immediate: true },
);

function relationSearchCell(row: RelationSearchRow, column: RelationSearchColumn) {
  const value = row.values[column.name];
  if (value === null || value === undefined) return '';
  if (value === false) return column.type === 'boolean' ? FIELD_VALUE_FALSE_TEXT : '';
  if (column.temporalKind) {
    return formatTemporalFieldValue(value, column.temporalKind, 'compact', timeZone.value);
  }
  if (typeof value === 'object' || typeof value === 'string') return relationSearchText(row, column.name, props.dialog.columns);
  if (value === true) return FIELD_VALUE_TRUE_TEXT;
  return String(value);
}

function relationSearchPrimaryText(row: RelationSearchRow) {
  const primaryColumn = props.dialog.columns[0];
  return (primaryColumn && relationSearchCell(row, primaryColumn)) || row.label;
}
</script>

<style scoped src="./RelationSearchDialog.css"></style>
