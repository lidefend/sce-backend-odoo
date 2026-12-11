<template>
  <div
    class="professional-m2m-select"
    data-semantic-component="ProfessionalManyToManySelect"
    data-semantic-layer="professional-field"
    :data-readonly="field.readonly || undefined"
    :data-busy="adapter.busy || undefined"
  >
    <!-- 只读态：标签展示 -->
    <div v-if="field.readonly" class="m2m-readonly">
      <span
        v-for="option in selectedOptions"
        :key="`m2m-ro-${field.name}-${option.id}`"
        class="m2m-readonly-tag"
        :style="tagColorStyle(option.color)"
      >{{ option.label }}</span>
      <span v-if="!selectedOptions.length && adapter.relationIds(field.name).length" class="m2m-readonly-summary">
        已关联 {{ adapter.relationIds(field.name).length }} 条
      </span>
      <span v-else-if="!selectedOptions.length" class="m2m-readonly-empty">暂无</span>
    </div>

    <!-- 编辑态：TDesign Select 多选 -->
    <TDesignSelect
      v-else
      ref="selectRef"
      v-model="selectedIds"
      :options="selectOptions"
      multiple
      filterable
      :placeholder="field.inputPlaceholder || `选择${field.label || ''}`"
      :disabled="adapter.busy"
      :clearable="false"
      :min-collapsed-num="3"
      size="medium"
      class="m2m-select"
      :popup-props="popupProps"
      :tag-input-props="tagInputProps"
      @search="onSearch"
      @change="onChange"
      @popup-visible-change="onPopupVisibleChange"
    >
      <!-- 自定义选项模板：支持颜色标识 -->
      <template #option="{ option }">
        <div class="m2m-option" :class="{ 'm2m-option-create': option.isCreate }">
          <span v-if="option.color !== undefined" class="m2m-option-swatch" :style="tagColorStyle(option.color)" />
          <span class="m2m-option-label" :title="option.label">{{ option.label }}</span>
          <span v-if="option.isCreate" class="m2m-option-hint">回车创建</span>
        </div>
      </template>
    </TDesignSelect>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { TDesignSelect } from '../design-system/tdesignPrimitiveBridge';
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
  isCreate?: boolean;
  disabled?: boolean;
}

const props = defineProps<{
  field: FormSectionFieldSchema;
  adapter: RelationFieldAdapter;
}>();

const selectRef = ref<InstanceType<typeof TDesignSelect> | null>(null);

// ===== 数据适配 =====
const selectedIds = computed<(string | number)[]>({
  get: () => props.adapter.relationIds(props.field.name).map(String),
  set: (ids) => {
    const numericIds = ids.map((id) => Number(id)).filter((id) => Number.isFinite(id));
    props.adapter.setRelationIds(props.field.name, numericIds, props.field.key);
  },
});

const selectedOptions = computed<RelationOption[]>(() =>
  props.adapter.selectedRelationOptions(props.field.name) || [],
);

const candidateOptions = computed<RelationOption[]>(() =>
  props.adapter.relationOptionsForField(props.field.name, props.field.key) || [],
);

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
  const options: SelectOption[] = candidateOptions.value.map((opt) => ({
    value: String(opt.id),
    label: opt.label,
    color: opt.color,
  }));
  if (createOption.value) {
    options.push(createOption.value);
  }
  return options;
});

// ===== 事件处理 =====
// The official Select owns input, highlight, selection and the popup; this
// control only mirrors the official search/check/close signals into the runtime
// keyword (see the official-enter-keyword note above for the one TagInput
// configuration this control has to set).
function onSearch(keyword: string) {
  props.adapter.setRelationKeyword(props.field.name, keyword || '', props.field.key);
}

// The installed official Select (tdesign-vue-next 1.20.5) resets its own keyword
// without reporting it as a search: a check selection clears the input because
// `reserveKeyword` defaults to false (`es/select/select.mjs`, `setInnerValue`),
// and a closed panel renders an empty input (`inputValue` is emptied when the
// popup is hidden). `search` is emitted only for typing, so these two official
// signals are the reset sources the runtime keyword follows; without them the
// candidate list stays filtered by a keyword the input no longer shows.
function resetKeyword() {
  props.adapter.setRelationKeyword(props.field.name, '', props.field.key);
}

function onPopupVisibleChange(visible: boolean) {
  if (!visible) resetKeyword();
}

function onChange(value: (string | number)[], context?: { trigger?: string }) {
  // 检查是否选择了创建选项
  const createVal = value.find((v) => String(v).startsWith('__create__'));
  if (createVal) {
    const keyword = String(createVal).replace('__create__', '');
    // 移除创建选项，触发快速创建
    const normalIds = value.filter((v) => !String(v).startsWith('__create__'));
    selectedIds.value = normalIds;
    if (keyword && canInlineCreate.value) {
      props.adapter.quickCreateRelationMany?.(props.field.name, keyword, props.field.key);
    }
    return;
  }
  // 普通选择：同步到 adapter
  const numericIds = value.map((id) => Number(id)).filter((id) => Number.isFinite(id));
  props.adapter.setRelationIds(props.field.name, numericIds, props.field.key);
  if (String(context?.trigger || '') === 'check') resetKeyword();
}

// 组件挂载时预加载选项数据（空状态字段不会在 hydrate 时加载）
onMounted(() => {
  if (!props.field.readonly) {
    props.adapter.setRelationKeyword(props.field.name, '', props.field.key);
  }
});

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

// 当 adapter 外部更新 relationIds 时，确保 v-model 同步
watch(
  () => props.adapter.relationIds(props.field.name),
  () => {
    // selectedIds 是 computed，自动响应
  },
);
</script>

<style scoped>
.professional-m2m-select {
  width: 100%;
  min-width: 0;
}

.m2m-select {
  width: 100%;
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

.m2m-readonly-summary,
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
