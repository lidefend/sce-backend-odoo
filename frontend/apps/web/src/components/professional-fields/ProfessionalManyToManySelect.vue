<template>
  <div
    ref="fieldRoot"
    class="professional-m2m-select"
    data-semantic-component="ProfessionalManyToManySelect"
    data-semantic-layer="professional-field"
    :data-readonly="field.readonly || undefined"
    :data-busy="adapter.busy || undefined"
  >
    <ScTable
      v-if="nativeColorTree"
      :data="nativeColorRows"
      :columns="nativeColorColumns"
      row-key="id"
      size="small"
      appearance="relation-detail"
      :label="field.label"
    >
      <template #color="{ row }">
        <NativeColorPicker v-if="typeof row.color === 'number'" :value="row.color" :label="nativeColorTree.colorLabel" readonly />
        <span v-else>—</span>
      </template>
    </ScTable>
    <div v-else-if="field.readonly" class="m2m-readonly">
      <span
        v-for="option in selectedDisplayOptions"
        :key="`m2m-ro-${field.name}-${option.id}`"
        class="m2m-readonly-tag"
        :style="tagColorStyle(option.color)"
      >{{ option.label }}</span>
      <span v-if="!selectedDisplayOptions.length" class="m2m-readonly-empty">暂无</span>
    </div>

    <!-- 编辑态：TDesign Select 多选 -->
    <TDesignSelect
      v-if="!field.readonly"
      data-focus-ring-owner="component"
      :model-value="selectedIds"
      :options="selectOptions"
      multiple
      filterable
      :placeholder="field.inputPlaceholder || `选择${field.label || ''}`"
      :disabled="adapter.busy"
      :clearable="false"
      :min-collapsed-num="collapsedTagLimit"
      size="medium"
      class="m2m-select"
      :popup-props="popupProps"
      :tag-input-props="tagInputProps"
      @search="onSearch"
      @change="onChange"
      @popup-visible-change="onPopupVisibleChange"
    >
      <template v-if="hasMissingCandidate" #valueDisplay="{ onClose }">
        <TDesignTag
          v-for="(option, index) in selectedDisplayOptions.slice(0, collapsedTagLimit)"
          :key="option.id"
          :data-selected-option-id="option.id"
          :closable="!adapter.busy"
          @close="({ e }) => { e.stopPropagation(); onClose(index); }"
        >{{ option.label }}</TDesignTag>
      </template>
      <template v-if="candidateMessage" #empty>
        <span role="status">{{ candidateMessage }}</span>
        <ScButton v-if="candidateStatus === 'failed'" variant="ghost" size="small"
          @mousedown.prevent @click.stop="retrySearch">重试查询</ScButton>
      </template>
      <!-- 自定义选项模板：支持颜色标识 -->
      <template #option="{ option }">
        <div class="m2m-option" :class="{ 'm2m-option-create': option.isCreate }">
          <span v-if="option.color !== undefined" class="m2m-option-swatch" :style="tagColorStyle(option.color)" />
          <span class="m2m-option-label" :title="option.label">{{ option.label }}</span>
          <span v-if="option.isCreate" class="m2m-option-hint">回车创建</span>
        </div>
      </template>
    </TDesignSelect>
    <ScNativeDisclosure v-if="!field.readonly && selectedIds.length > collapsedTagLimit"
      class="m2m-review" :title="`核对全部 ${selectedIds.length} 个已选项`">
      <ul>
        <li v-for="(option, index) in selectedDisplayOptions" :key="option.id" tabindex="-1">
          <span>{{ option.label }}</span>
          <ScButton size="small" variant="ghost" :aria-label="`移除${option.label}`" :disabled="adapter.busy"
            @click="removeReviewedOption(option.id, index, $event)">移除</ScButton>
        </li>
      </ul>
    </ScNativeDisclosure>
    <span v-if="selectedHasDuplicateLabel" role="status" class="m2m-readonly-empty">
      已选记录有同名项，仅凭名称无法区分。
    </span>
    <span v-if="!field.readonly && unresolvedCount" role="status" class="m2m-readonly-empty">
      有 {{ unresolvedCount }} 个已选项的名称待核对
    </span>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue';
import { nativeRelationColorTree } from '../../app/presentation/nativeRelationColorTree';
import ScButton from '../design-system/ScButton.vue';
import ScNativeDisclosure from '../design-system/ScNativeDisclosure.vue';
import ScTable from '../design-system/ScTable.vue';
import NativeColorPicker from '../template/NativeColorPicker.vue';
import { TDesignSelect, TDesignTag } from '../design-system/tdesignPrimitiveBridge';
import type { FormSectionFieldSchema } from '../template/formSection.types';
import type { RelationFieldAdapter } from '../template/relationField.types';

interface RelationOption {
  id: number;
  label: string;
  color?: unknown;
}

interface SelectOption {
  value: string;
  label: string;
  color?: unknown;
  content?: string;
  isCreate?: boolean;
  disabled?: boolean;
}

const props = defineProps<{
  field: FormSectionFieldSchema;
  adapter: RelationFieldAdapter;
}>();

const nativeColorTree = computed(() => nativeRelationColorTree(props.field.descriptor));
const nativeColorColumns = computed(() => {
  const projection = nativeColorTree.value;
  if (!projection) return [];
  const name = { colKey: 'label', title: projection.nameLabel };
  const color = { colKey: 'color', title: projection.colorLabel };
  return projection.colorFirst ? [color, name] : [name, color];
});

const fieldRoot = ref<HTMLElement | null>(null);
const selectedIds = computed(() => props.adapter.relationIds(props.field.name).map(String));
const collapsedTagLimit = 3;
let popupOpen = false;

const selectedOptions = computed<RelationOption[]>(() =>
  props.adapter.selectedRelationOptions(props.field.name) || [],
);
const nativeColorRows = computed(() => selectedOptions.value.map(({ id, label, color }) => ({ id, label, color })));


const candidateOptions = computed<RelationOption[]>(() =>
  props.adapter.relationOptionsForField(props.field.name, props.field.key) || [],
);

// Keep the selection order even when a lookup returns only some of its labels.
const knownOptions = computed(() => new Map(
  [...selectedOptions.value, ...candidateOptions.value].map(option => [option.id, option]),
));
const duplicateLabels = computed(() => {
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  for (const { label } of knownOptions.value.values()) {
    if (seen.has(label)) duplicates.add(label);
    seen.add(label);
  }
  return duplicates;
});
const selectedHasDuplicateLabel = computed(() => selectedIds.value.some(value => {
  const option = knownOptions.value.get(Number(value));
  return option && duplicateLabels.value.has(option.label);
}));
const unresolvedCount = computed(() => selectedIds.value.filter(value => !knownOptions.value.has(Number(value))).length);
const candidateStatus = computed(() => props.adapter.relationCandidateStatus?.(props.field.name, props.field.key));
const candidateMessage = computed(() => {
  switch (candidateStatus.value) {
    case 'loading': return '正在查询可选记录…';
    case 'failed': return '未能完成查询，请重试。';
    case 'denied': return '当前账号无权读取候选列表。';
    case 'unavailable': return '当前条件下无法查询候选记录。';
    case 'empty': return props.adapter.relationKeyword(props.field.name, props.field.key).trim()
      ? '未找到匹配项，可更换关键词。' : '当前范围内没有可选记录。';
    default: return '';
  }
});
const hasMissingCandidate = computed(() => {
  if (candidateMessage.value && selectedIds.value.length) return true;
  const candidates = new Set(candidateOptions.value.map(option => option.id));
  return selectedIds.value.some(value => !candidates.has(Number(value)));
});
const selectedDisplayOptions = computed<RelationOption[]>(() => {
  return selectedIds.value.map((value, index) => {
    const id = Number(value);
    return knownOptions.value.get(id) ?? { id, label: `第 ${index + 1} 个已选项（名称待核对）` };
  });
});

const canInlineCreate = computed(() =>
  Boolean(props.adapter.canInlineCreateRelation?.(props.field.name, props.field.key)),
);

// The official panel is at least as wide as its content (`useOverlayInnerStyle`
// matchWidthFunc, capped at 1000px), so a long relation label would otherwise
// push the whole document wider than a 390px viewport. Constrain it through the
// official `popupProps.overlayInnerStyle` channel: the object has no `width`, so
// the official width calculation stays in charge and only gains a ceiling.
const popupProps = { overlayInnerStyle: { maxWidth: 'calc(100vw - 16px)' } };

// official-enter-keyword: the text typed here is a search keyword, never a new
// tag for this field. In the installed official Select (tdesign-vue-next
// 1.20.5) Enter is delivered through TagInput, and with a non-empty input
// TagInput first appends that text as a tag (`es/tag-input/hooks/useTagList.mjs`,
// onInnerEnter). The Select then answers with `removeTag`, which calls
// `e.stopPropagation()` on the same keydown (`es/select/select.mjs`), so the
// event never reaches the official keyboard handler that owns the highlight
// (`es/select/hooks/useKeyboardControl.mjs`, bound on the input wrap) and the
// highlighted option could not be committed with Enter. The official channel for
// this is TagInput's own `max`: once its limit is reached TagInput skips the
// append, the keydown keeps propagating and the official Enter branch commits
// the highlighted option. `max: -1` therefore means "this input never creates
// tags"; selection, panel, highlight and keyboard stay with the official
// component, and neither the candidate list nor the field value changes.
// official-enter-keyword-exit: remove this prop once the pinned version routes
// Enter to its keyboard handler while a keyword is present; re-run the many2many
// keyboard scenarios on every version change.
const tagInputProps = { max: -1 };

const createOption = computed<SelectOption | null>(() => {
  if (!canInlineCreate.value) return null;
  if (props.adapter.relationCandidateStatus && candidateStatus.value !== 'empty' && candidateStatus.value !== 'ready') return null;
  const keyword = props.adapter.relationKeyword(props.field.name, props.field.key)?.trim();
  if (!keyword) return null;
  // 搜索无精确匹配时显示创建选项
  const exactMatch = candidateOptions.value.some(
    (opt) => opt.label.trim().toLowerCase() === keyword.toLowerCase(),
  );
  if (exactMatch) return null;
  return {
    value: `__create__${keyword}`,
    label: `创建「${keyword}」`,
    isCreate: true,
  };
});

const selectOptions = computed<SelectOption[]>(() => {
  const options: SelectOption[] = (candidateMessage.value ? [] : candidateOptions.value).map((opt) => ({
    value: String(opt.id),
    label: opt.label,
    ...(duplicateLabels.value.has(opt.label) && { content: `${opt.label}（同名选项）` }),
    color: opt.color,
  }));
  if (createOption.value) {
    options.push(createOption.value);
  }
  return options;
});

async function removeReviewedOption(id: number, index: number, event: MouseEvent) {
  if (props.adapter.busy || props.field.readonly) return;
  const { name, key } = props.field;
  const restoreFocus = event.currentTarget === document.activeElement;
  props.adapter.setRelationIds(name, props.adapter.relationIds(name).filter(selected => selected !== id), key);
  if (!restoreFocus) return;
  await nextTick();
  if (!fieldRoot.value || document.activeElement !== document.body) return;
  const rows = fieldRoot.value.querySelectorAll<HTMLElement>('.m2m-review li');
  const target = rows[Math.min(index, rows.length - 1)] ?? fieldRoot.value.querySelector<HTMLInputElement>('.m2m-select input');
  target?.focus();
}

function retrySearch() {
  const { name, key } = props.field;
  props.adapter.setRelationKeyword(name, props.adapter.relationKeyword(name, key), key);
}

function onSearch(keyword: string) {
  if (popupOpen) props.adapter.setRelationKeyword(props.field.name, keyword || '', props.field.key);
}

function onPopupVisibleChange(visible: boolean) {
  popupOpen = visible;
  if (visible) onSearch('');
  else props.adapter.closeRelationCandidatePanel(props.field.name, props.field.key);
}

function onChange(value: (string | number)[], context?: { trigger?: string }) {
  // 检查是否选择了创建选项
  const createVal = value.find((v) => String(v).startsWith('__create__'));
  if (createVal) {
    const keyword = String(createVal).replace('__create__', '');
    if (keyword && canInlineCreate.value) {
      props.adapter.quickCreateRelationMany?.(props.field.name, keyword, props.field.key);
    }
    return;
  }
  // 普通选择：同步到 adapter
  const numericIds = value.map((id) => Number(id)).filter((id) => Number.isFinite(id));
  props.adapter.setRelationIds(props.field.name, numericIds, props.field.key);
  // Select clears the keyword on a check without emitting a search event.
  if (context?.trigger === 'check') onSearch('');
}

// ===== 工具函数 =====
function tagColorStyle(color: unknown): Record<string, string> {
  const idx = Number(color);
  if (!Number.isFinite(idx)) return {};
  const palette = [
    'var(--sc-app-muted-bg)',
    'var(--sc-app-danger-bg)',
    'var(--sc-app-warning-bg)',
    'var(--sc-app-info-bg)',
    'var(--sc-app-success-bg)',
    'var(--sc-app-subtle-bg)',
    'var(--sc-app-hover-bg)',
  ];
  const bg = palette[Math.abs(Math.trunc(idx)) % palette.length];
  return { '--tag-bg': bg, backgroundColor: bg };
}
</script>

<style scoped>
.professional-m2m-select {
  width: 100%;
  min-width: 0;
}

.m2m-select {
  width: 100%;
}

.m2m-review :deep([data-disclosure-trigger]) {
  padding-block: var(--sc-product-space-2);
}
.m2m-review ul {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 18rem;
  overflow-y: auto;
}
.m2m-review li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sc-product-space-2);
  overflow-wrap: anywhere;
}
.m2m-review li:focus-visible {
  outline: 2px solid var(--sc-semantic-focus-ring);
  outline-offset: -2px;
}
.m2m-review li button {
  flex: none;
}

/* 只读态 */
.m2m-readonly {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 32px;
  align-items: center;
}

.m2m-readonly-tag {
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 13px;
  line-height: 1.6;
  background: var(--sc-app-muted-bg);
  color: var(--sc-app-text-primary);
}

.m2m-readonly-empty {
  font-size: 13px;
  color: var(--sc-app-text-secondary);
}

/* 选项样式 */
.m2m-option {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.m2m-option-swatch {
  width: 10px;
  height: 10px;
  border-radius: 2px;
  flex-shrink: 0;
}

.m2m-option-label {
  display: -webkit-box;
  flex: 1;
  overflow: hidden;
  overflow-wrap: anywhere;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.m2m-option-create {
  border-top: 1px solid var(--sc-app-border);
  padding-top: 8px;
  margin-top: 4px;
}

.m2m-option-hint {
  font-size: 12px;
  color: var(--sc-app-text-secondary);
  flex-shrink: 0;
}

</style>
