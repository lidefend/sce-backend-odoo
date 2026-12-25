<template>
  <div
    class="o2m-cell-editor"
    data-semantic-component="One2ManyCellEditor"
    :data-validation-target="validationTarget"
    :data-relation-query-diagnostic="relationQueryDiagnostic || undefined"
  >
    <NativeWeightedRelationDisplay
      v-if="column.widget === 'analytic_distribution' || column.widgetSemantics?.kind === 'weighted_relation'"
      :declaration="column.widgetSemantics" :value="value" :context="adapter.readContext"
    />
    <NativeColorPicker
      v-else-if="column.widget === 'color_picker'"
      :control-id="controlId"
      :label="column.label"
      :value="value"
      :readonly="column.readonly || !adapter.one2manyCanInlineEdit(fieldName)"
      :disabled="adapter.busy"
      :invalid="invalid"
      :described-by="describedBy"
      @update:value="$emit('update', $event)"
    />
    <ScCheckbox
      v-else-if="column.ttype === 'boolean'"
      :id="controlId"
      class="input-checkbox"
      :disabled="column.readonly || !adapter.one2manyCanInlineEdit(fieldName) || adapter.busy"
      :checked="Boolean(value)"
      :invalid="invalid"
      :described-by="describedBy"
      :label="column.label"
      @change="$emit('update', $event)"
    />
    <div v-else-if="column.widget === 'autosave_many2many_tags'" class="o2m-autosave-tags">
      <span v-for="tag in selectedTags" :key="tag.id">
        <ScButton
          v-if="!column.readonly"
          type="button"
          variant="ghost"
          size="small"
          :disabled="!canEditRelation"
          :aria-label="`移除 ${tag.label}`"
          @click="toggleTag(tag.id, false)"
        >
          {{ tag.label }}
          <ScIcon name="close" :size="14" />
        </ScButton>
        <template v-else>{{ tag.label }}</template>
      </span>
      <ScRelationField
        v-if="!column.readonly"
        :id="controlId"
        :aria-label="column.label"
        model-value=""
        :options="availableTags"
        :invalid="invalid"
        :described-by="describedBy"
        :disabled="!canEditRelation"
        :loading="relationLoading"
        :empty-text="relationEmptyText"
        :placeholder="relationPlaceholder"
        @update:model-value="toggleTag(Number($event), true)"
        @update:query-value="$emit('search', $event)"
        @popup-visible-change="$emit('popup-change', { ...$event, ownerId: popupOwnerId })"
      />
    </div>
    <div v-else-if="column.widget === 'many2one_barcode'">
      <ScRelationField
        :id="controlId"
        ref="barcodeRelation"
        :aria-label="column.label"
        :model-value="relationValue"
        :query-value="barcodeQuery"
        :options="relationOptions"
        :invalid="invalid"
        :described-by="describedBy"
        :disabled="!canEditRelation"
        :loading="relationLoading"
        :empty-text="relationEmptyText"
        :placeholder="relationPlaceholder"
        @update:model-value="$emit('update', $event)"
        @update:query-value="queryBarcode"
        @popup-visible-change="$emit('popup-change', { ...$event, ownerId: popupOwnerId })"
      />
      <NativeRelationBarcodeScan :disabled="!canEditRelation" @scan="selectBarcode" />
    </div>
    <ScSelect
      v-else-if="column.ttype === 'many2one'"
      :id="controlId"
      :aria-label="column.label"
      :model-value="relationValue"
      :options="relationOptions"
      :required="column.required"
      :invalid="invalid"
      :described-by="describedBy"
      :disabled="column.readonly || !adapter.one2manyCanInlineEdit(fieldName) || adapter.busy"
      filterable
      :loading="relationLoading"
      :empty-text="relationEmptyText"
      :placeholder="relationPlaceholder"
      :title="column.disabledReason || relationDisplayLabel"
      @update:model-value="$emit('update', $event)"
      @search="$emit('search', $event)"
      @popup-visible-change="$emit('popup-change', { ...$event, ownerId: popupOwnerId })"
    />
    <ScSelect
      v-else-if="column.ttype === 'selection'"
      :id="controlId"
      :aria-label="column.label"
      :disabled="column.readonly || !adapter.one2manyCanInlineEdit(fieldName) || adapter.busy"
      :required="column.required"
      :invalid="invalid"
      :described-by="describedBy"
      :model-value="String(value ?? '')"
      :placeholder="adapter.selectPlaceholder(column.label)"
      :options="(column.selection || []).map((option) => ({ value: String(option[0]), label: String(option[1]) }))"
      :title="selectionDisplayLabel"
      @update:model-value="$emit('update', $event)"
    />
    <ScTextarea
      v-else-if="column.widget === 'section_and_note_text' && rowDisplayType !== 'line_section'"
      :id="controlId"
      :aria-label="column.label"
      :disabled="column.readonly || !adapter.one2manyCanInlineEdit(fieldName) || adapter.busy"
      :required="column.required"
      :status="invalid ? 'error' : 'default'"
      :described-by="describedBy"
      :model-value="String(value ?? '')"
      :placeholder="column.label"
      :rows="2"
      @update:model-value="$emit('update', $event)"
    />
    <ScInput
      v-else
      :id="controlId"
      :aria-label="column.label"
      :appearance="amount ? 'numeric-entry' : 'default'"
      :align="amount ? 'right' : 'left'"
      :type="adapter.one2manyColumnInputType(column)"
      :disabled="column.readonly || !adapter.one2manyCanInlineEdit(fieldName) || adapter.busy"
      :required="column.required"
      :status="invalid ? 'error' : 'default'"
      :described-by="describedBy"
      :title="column.disabledReason || readonlyReason || cellDisplayValue"
      :model-value="adapter.one2manyColumnInputValue(column, value)"
      :placeholder="column.label"
      @update:model-value="$emit('update', $event)"
    />
    <span v-if="errorText" :id="errorId" class="o2m-cell-error" role="alert">{{ errorText }}</span>
    <span v-if="relationError" :id="relationErrorId" class="o2m-relation-failure" role="alert" data-relation-query-state="error">
      <span>{{ relationError }}</span>
      <ScButton type="button" variant="ghost" size="small" @click="$emit('retry')">重试</ScButton>
    </span>
    <span v-else-if="showReadonlyReason && (column.disabledReason || readonlyReason)" class="o2m-disabled-reason">
      {{ column.disabledReason || readonlyReason }}
    </span>
  </div>
</template>

<script setup lang="ts">
import NativeColorPicker from './NativeColorPicker.vue';
import NativeWeightedRelationDisplay from './NativeWeightedRelationDisplay.vue';
import { computed, getCurrentInstance, onBeforeUnmount, reactive, ref, watch, watchEffect } from 'vue';
import ScButton from '../design-system/ScButton.vue';
import ScCheckbox from '../design-system/ScCheckbox.vue';
import ScIcon from '../design-system/ScIcon.vue';
import ScInput from '../design-system/ScInput.vue';
import ScTextarea from '../design-system/ScTextarea.vue';
import ScSelect from '../design-system/ScSelect.vue';
import ScRelationField from '../design-system/ScRelationField.vue';
import NativeRelationBarcodeScan from '../professional-fields/NativeRelationBarcodeScan.vue';
import { parseMany2oneDisplay } from '../../pages/contractForm/fieldUtils';
import { one2manyTagIds } from '../../pages/contractForm/one2manyUtils';
import type { RelationFieldAdapter, RelationFieldColumn } from './relationField.types';

const props = withDefaults(defineProps<{
  adapter: RelationFieldAdapter;
  fieldName: string;
  rowKey: string;
  rowDisplayType?: unknown;
  column: RelationFieldColumn;
  value: unknown;
  amount?: boolean;
  error?: string;
  relationError?: string;
  controlId: string;
  errorId: string;
  validationTarget: string;
  relationOptions?: ReadonlyArray<{ value: string | number; label: string; disabled?: boolean }>;
  relationLoading?: boolean;
  relationEmptyText?: string;
  relationPlaceholder?: string;
  relationQueryDiagnostic?: string;
  showReadonlyReason?: boolean;
}>(), {
  amount: false,
  error: '',
  relationError: '',
  rowDisplayType: undefined,
  relationOptions: () => [],
  relationLoading: false,
  relationEmptyText: '暂无可选内容',
  relationPlaceholder: '',
  relationQueryDiagnostic: '',
  showReadonlyReason: false,
});

const emit = defineEmits<{
  update: [value: unknown];
  search: [keyword: string];
  'popup-change': [event: { visible: boolean; ownerId: string; trigger: string }];
  retry: [];
}>();

const barcodeQuery = ref('');
const barcodeRelation = ref<{ open: () => void } | null>(null);
const canEditRelation = computed(() => !props.column.readonly
  && props.adapter.one2manyCanInlineEdit(props.fieldName) && !props.adapter.busy);
const tagIds = computed(() => one2manyTagIds(props.value));
const knownTagLabels = reactive(new Map<number, string>());
watch(() => props.adapter.relationRuntimeGeneration?.(), () => knownTagLabels.clear(), { flush: 'sync' });
watchEffect(() => {
  if (props.column.widget !== 'autosave_many2many_tags') return;
  const items = Array.isArray(props.value) ? props.value : [];
  for (const item of items) {
    const option = parseMany2oneDisplay(item);
    if (option) knownTagLabels.set(option.id, option.label);
  }
  for (const option of props.relationOptions) knownTagLabels.set(Number(option.value), option.label);
});
const selectedTags = computed(() => tagIds.value.flatMap(id => {
    const label = knownTagLabels.get(id);
    return label ? [{ id, label }] : [];
}));
const availableTags = computed(() => props.relationOptions.filter(option => !tagIds.value.includes(Number(option.value))));

function toggleTag(id: number, add: boolean) {
  if (!canEditRelation.value || !Number.isSafeInteger(id) || id <= 0) return;
  if (add && !availableTags.value.some(option => Number(option.value) === id)) return;
  emit('update', add ? [...tagIds.value, id] : tagIds.value.filter(tag => tag !== id));
}

function queryBarcode(keyword: string) {
  barcodeQuery.value = keyword;
  emit('search', keyword);
}

function selectBarcode(code: string) {
  if (!canEditRelation.value) return;
  queryBarcode(code);
  barcodeRelation.value?.open();
}

const popupOwnerId = `o2m-editor-${getCurrentInstance()?.uid ?? 'unknown'}`;

onBeforeUnmount(() => emit('popup-change', { visible: false, ownerId: popupOwnerId, trigger: 'owner-unmount' }));

const errorText = computed(() => props.error);
const relationErrorId = computed(() => `${props.errorId}-relation`);
const describedBy = computed(() => [
  errorText.value ? props.errorId : '',
  props.relationError ? relationErrorId.value : '',
].filter(Boolean).join(' ') || undefined);
const invalid = computed(() => Boolean(errorText.value || props.relationError));
const relationValue = computed(() => {
  const raw = Array.isArray(props.value) ? props.value[0] : props.value;
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : '';
});
const readonlyReason = computed(() => props.column.readonly ? '此字段目前仅供查看' : '');
const cellDisplayValue = computed(() => props.adapter.one2manyColumnDisplayValue(props.column, props.value));
const relationDisplayLabel = computed(() => {
  const selected = props.relationOptions.find((option) => String(option.value) === String(relationValue.value));
  return String(selected?.label || cellDisplayValue.value || '');
});
const selectionDisplayLabel = computed(() => {
  const selected = (props.column.selection || []).find((option) => String(option[0]) === String(props.value ?? ''));
  return String(selected?.[1] || cellDisplayValue.value || '');
});
</script>

<style scoped>
.o2m-cell-editor { min-width: 0; }
.o2m-cell-error,
.o2m-disabled-reason { display: block; margin-top: 4px; font-size: 12px; line-height: 1.35; }
.o2m-cell-error { color: var(--sc-app-danger-text); }
.o2m-disabled-reason { color: var(--sc-app-text-secondary); }
.o2m-relation-failure { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 4px; color: var(--sc-app-danger-text); font-size: 12px; line-height: 1.35; }
</style>
