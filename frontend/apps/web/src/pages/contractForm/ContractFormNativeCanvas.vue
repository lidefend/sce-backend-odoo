<template>
  <section v-if="!adoptedDetail && !designerMode && (showDefaultSectionTitle || mode === 'create')" class="native-default-section-head">
    <div>
      <h3>{{ mode === 'create' ? '填写业务信息' : mode === 'edit' ? '编辑业务信息' : '基本信息' }}</h3>
      <p v-if="mode !== 'readonly'">
        {{ mode === 'create' ? '按业务顺序填写，带 * 为必填；只读及计算字段将在保存后更新。' : '修改仅在保存成功后更新业务记录；只读及计算字段不可直接修改。' }}
      </p>
    </div>
  </section>
  <section
    v-if="useNativeFormTree"
    ref="canvasRef"
    class="contract-form-canvas-shell"
    data-form-canvas
    data-semantic-component="ContractFormNativeCanvas"
    :data-state="mode"
    :class="{ 'contract-form-designer-canvas': designerMode }"
    aria-label="表单配置画布"
  >
    <header v-if="designerMode" class="contract-form-canvas-head">
      <div>
        <strong>表单画布</strong>
        <span :title="selectedFieldRowLabel ? `正在编辑：${selectedFieldRowLabel}` : '点选字段后在右侧调整属性'">{{ selectedFieldRowLabel ? `正在编辑：${selectedFieldRowLabel}` : '点选字段后在右侧调整属性' }}</span>
      </div>
      <em>{{ rootColumns }} 栏布局</em>
    </header>
    <div
      v-if="!adoptedDetail && sectionItems.length > 2"
      class="form-section-nav-shell"
      :class="{ 'has-more-before': sectionHasMoreBefore, 'has-more-after': sectionHasMoreAfter }"
    >
      <nav ref="sectionNavRef" class="form-section-nav" aria-label="表单章节导航" @scroll="updateSectionOverflow">
        <span class="form-section-nav-label">章节</span>
        <ScButton
          v-for="item in sectionItems"
          :key="item.identity"
          type="button"
          variant="ghost"
          size="small"
          appearance="section-tab"
          :data-section-tab="item.title"
          :data-section-key="item.identity"
          :class="{ 'is-active': activeSection === item.identity, 'has-error': item.hasError }"
          :aria-current="activeSection === item.identity ? 'location' : undefined"
          @click="scrollToSection(item.identity)"
        >{{ item.title }}<span v-if="item.hasError" class="section-error-dot" aria-label="本章节存在错误"></span></ScButton>
      </nav>
      <label class="form-section-nav-mobile">
        <span>当前章节</span>
        <ScSelect
          data-mobile-section-selector
          :model-value="activeSection"
          :options="sectionItems.map((item) => ({ value: item.identity, label: `${item.title}${item.hasError ? '（有错误）' : ''}` }))"
          aria-label="选择表单章节"
          @change="scrollToSection(String($event))"
        />
      </label>
      <span class="form-section-progress" aria-live="polite">
        {{ activeSectionIndex + 1 }}/{{ sectionItems.length }}<span v-if="sectionHasMoreBefore || sectionHasMoreAfter"> · 横向滑动</span>
      </span>
    </div>
    <NativeFormTreeRenderer
      :key="layoutVisibilityRevision"
      class="contract-form-canvas-body"
      :nodes="layoutNodes"
      :prefer-readonly-facts="adoptedDetail"
      :field-schemas-for-nodes="fieldSchemasForNodes"
      :is-node-visible="isNodeVisible"
      :button-label-resolver="buttonLabelResolver"
      :native-action-handler="nativeActionHandler"
      :native-action-state-resolver="nativeActionStateResolver"
      :relation-adapter="relationAdapter"
      :field-actions="fieldActions"
      :field-order-editable="fieldOrderEditable"
      :field-order-index="fieldOrderIndex"
      :field-order-count="fieldOrderCount"
      :field-order-dragging-key="fieldOrderDraggingKey"
      :field-order-drop-target-key="fieldOrderDropTargetKey"
      :field-order-drop-placement="fieldOrderDropPlacement"
      :field-config-editable="fieldConfigEditable"
      :field-selection-mode="fieldSelectionMode"
      :selected-field-key="selectedFieldKey"
      :columns="rootColumns"
      @field-change="emit('field-change', $event)"
      @field-action="emit('field-action', $event)"
      @field-order-move="emit('field-order-move', $event)"
      @field-order-drag-start="emit('field-order-drag-start', $event)"
      @field-order-drag-over="emit('field-order-drag-over', $event)"
      @field-order-drag-leave="emit('field-order-drag-leave', $event)"
      @field-order-drop="emit('field-order-drop', $event)"
      @field-order-group-drop="emit('field-order-group-drop', $event)"
      @field-order-drag-end="emit('field-order-drag-end', $event)"
      @field-label-change="emit('field-label-change', $event)"
      @field-add-after="emit('field-add-after', $event)"
      @field-select="emit('field-select', $event)"
      @group-rename="emit('group-rename', $event)"
      @group-add-field="emit('group-add-field', $event)"
      @native-action="emit('native-action', $event)"
    >
      <template #readonly="{ field }">
        <div class="form-readonly-value" :class="{ 'form-readonly-value--empty': isEmptyValue(field.value, field.type) }">
          <span v-if="isEmptyValue(field.value, field.type)">{{ resolveReadonlyEmptyText(field) }}</span>
          <ScRichText
            v-else-if="field.type === 'html'"
            class="form-readonly-html"
            policy="readonly"
            :content="field.value"
          />
          <FieldValue
            v-else
            :value="field.value"
            :fold-multiline="field.type === 'text'"
            :field="field.descriptor"
            :component-key="field.componentKey"
            :widget="field.widget"
            :digits="field.digits"
            :currency-field="field.currencyField"
            :currency-label="field.currencyLabel"
          />
        </div>
      </template>
      <template #chatter>
        <component
          :is="adoptedDetail ? ScCard : 'div'" v-if="showCollaborationPanel"
          :bordered="adoptedDetail ? false : undefined" :data-detail-card="adoptedDetail ? 'collaboration' : undefined">
        <NativeCollaborationPanel
          v-if="showCollaborationPanel"
          v-bind="collaborationPanelProps"
          v-on="collaborationPanelListeners"
        />
        </component>
      </template>
    </NativeFormTreeRenderer>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, onUpdated, ref, watch } from 'vue';
import { useOptionalStandardDetailComposition } from './standardDetailCompositionRuntime';
import ScCard from '../../components/design-system/ScCard.vue';
import ScRichText from '../../components/content/ScRichText.vue';
import FieldValue from '../../components/FieldValue.vue';
import ScButton from '../../components/design-system/ScButton.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import NativeFormTreeRenderer, { type NativeFormLayoutNode } from '../../components/template/NativeFormTreeRenderer.vue';
import type {
  FormSectionFieldAction,
  FormSectionFieldActionPayload,
  FormSectionFieldChange,
  FormSectionFieldSchema,
} from '../../components/template/formSection.types';
import type { RelationFieldAdapter } from '../../components/template/relationField.types';
import { resolveReadonlyEmptyText } from '../../components/professional-fields/professionalBaseFieldModel';
import NativeCollaborationPanel, {
  type NativeCollaborationPanelListeners,
  type NativeCollaborationPanelProps,
} from './NativeCollaborationPanel.vue';
import {
  declaredSectionNavigationEntries,
  declaredSectionNavigationIdentity,
  type DeclaredSectionNavigationEntry,
  type DeclaredSectionNavigationOccurrence,
} from './nativeSectionNavigation';

type NativeColumns = 1 | 2 | 3;
type FieldOrderPlacement = 'before' | 'after' | '';

const detailComposition = useOptionalStandardDetailComposition();
const adoptedDetail = computed(() => detailComposition?.adopted.value === true && !props.designerMode);

const props = defineProps<{
  mode: 'create' | 'edit' | 'readonly';
  dirty: boolean;
  showDefaultSectionTitle: boolean;
  useNativeFormTree: boolean;
  designerMode: boolean;
  selectedFieldRowLabel: string;
  rootColumns: NativeColumns;
  layoutVisibilityRevision: number;
  layoutNodes: NativeFormLayoutNode[];
  fieldSchemasForNodes: (nodes: NativeFormLayoutNode[]) => FormSectionFieldSchema[];
  isNodeVisible: (node: NativeFormLayoutNode) => boolean;
  buttonLabelResolver: (node: NativeFormLayoutNode) => string | undefined;
  nativeActionHandler: (payload: Record<string, unknown>) => void | Promise<void>;
  nativeActionStateResolver: (payload: Record<string, unknown>) => {
    disabled?: boolean;
    loading?: boolean;
    title?: string;
  } | null | undefined;
  relationAdapter: RelationFieldAdapter;
  fieldActions: (field: FormSectionFieldSchema) => FormSectionFieldAction[];
  fieldOrderEditable: boolean;
  fieldOrderIndex: (field: FormSectionFieldSchema) => number;
  fieldOrderCount: number;
  fieldOrderDraggingKey: string;
  fieldOrderDropTargetKey: string;
  fieldOrderDropPlacement: FieldOrderPlacement;
  fieldConfigEditable: boolean;
  fieldSelectionMode: boolean;
  selectedFieldKey: string;
  showCollaborationPanel: boolean;
  collaborationPanelProps: NativeCollaborationPanelProps;
  collaborationPanelListeners: NativeCollaborationPanelListeners;
}>();

type SectionItem = DeclaredSectionNavigationEntry;
const canvasRef = ref<HTMLElement | null>(null);
const sectionNavRef = ref<HTMLElement | null>(null);
const sectionItems = ref<SectionItem[]>([]);
const activeSection = ref('');
const sectionHasMoreBefore = ref(false);
const sectionHasMoreAfter = ref(false);
const activeSectionIndex = computed(() => Math.max(0, sectionItems.value.findIndex((item) => item.identity === activeSection.value)));
let sectionObserver: IntersectionObserver | null = null;
let sectionMutationObserver: MutationObserver | null = null;
let sectionNavResizeObserver: ResizeObserver | null = null;
let formShell: HTMLElement | null = null;
let refreshQueued = false;

function visibleSectionElements() {
  return [...(canvasRef.value?.querySelectorAll<HTMLElement>('[data-group-title]') || [])]
    .filter((element) => element.dataset.sectionNavigationRole !== 'subordinate')
    .filter((element) => Boolean(element.dataset.groupTitle?.trim()) && element.getClientRects().length > 0);
}

function sectionNavigationOccurrence(element: HTMLElement): DeclaredSectionNavigationOccurrence {
  return {
    title: element.dataset.groupTitle,
    navigationRole: element.dataset.sectionNavigationRole,
    sourceIdentity: element.dataset.sectionSourceIdentity,
    formTarget: element.dataset.formSectionTarget,
    contractContainerId: element.dataset.contractContainerId,
    canonicalNodeId: element.dataset.canonicalNodeId,
    hasError: Boolean(element.querySelector('[aria-invalid="true"], .field-error-text')),
  };
}

function sectionNavigationIdentity(element: HTMLElement, index: number): string {
  return declaredSectionNavigationIdentity(sectionNavigationOccurrence(element), index);
}

function refreshSectionNavigation() {
  const elements = visibleSectionElements();
  const next = declaredSectionNavigationEntries(elements.map(sectionNavigationOccurrence));
  if (JSON.stringify(next) !== JSON.stringify(sectionItems.value)) sectionItems.value = next;
  if (!next.some((item) => item.identity === activeSection.value)) {
    activeSection.value = next[0]?.identity || '';
  }
  sectionObserver?.disconnect();
  sectionObserver = new IntersectionObserver((entries) => {
    const visible = entries.filter((entry) => entry.isIntersecting).sort((left, right) => left.boundingClientRect.top - right.boundingClientRect.top)[0];
    const target = visible?.target as HTMLElement | undefined;
    if (!target) return;
    const index = Math.max(0, elements.indexOf(target));
    activeSection.value = sectionNavigationIdentity(target, index);
  }, { rootMargin: '-18% 0px -70% 0px', threshold: 0 });
  elements.forEach((element) => sectionObserver?.observe(element));
  void nextTick(() => {
    const navShell = sectionNavRef.value?.closest<HTMLElement>('.form-section-nav-shell');
    if (navShell) sectionNavResizeObserver?.observe(navShell);
    syncSectionNavHeight();
    scrollActiveSectionTabIntoView(false);
    updateSectionOverflow();
  });
}

function queueSectionRefresh() {
  if (refreshQueued) return;
  refreshQueued = true;
  void nextTick(() => {
    refreshQueued = false;
    refreshSectionNavigation();
  });
}

function scrollToSection(identity: string) {
  const elements = visibleSectionElements();
  const target = elements.find((element, index) => sectionNavigationIdentity(element, index) === identity);
  if (!target) return;
  activeSection.value = identity;
  target.setAttribute('tabindex', '-1');
  target.focus({ preventScroll: true });
  const commandBottom = document.querySelector<HTMLElement>('.contract-form-command-bar')?.getBoundingClientRect().bottom || 0;
  const stickyNav = sectionNavRef.value?.closest<HTMLElement>('.form-section-nav-shell');
  const navStyle = stickyNav ? getComputedStyle(stickyNav) : null;
  const navBottom = navStyle?.position === 'sticky' ? stickyNav?.getBoundingClientRect().bottom || 0 : 0;
  const obstructionBottom = Math.max(commandBottom, navBottom);
  const targetTop = target.getBoundingClientRect().top;
  const scrollHost = (() => {
    let parent = target.parentElement;
    while (parent) {
      const style = getComputedStyle(parent);
      if (/(auto|scroll)/.test(style.overflowY) && parent.scrollHeight > parent.clientHeight + 1) return parent;
      parent = parent.parentElement;
    }
    return null;
  })();
  const delta = targetTop - obstructionBottom - 12;
  if (scrollHost) scrollHost.scrollBy({ top: delta, behavior: 'auto' });
  else window.scrollBy({ top: delta, behavior: 'auto' });
  void nextTick(() => scrollActiveSectionTabIntoView(true));
}

function updateSectionOverflow() {
  const nav = sectionNavRef.value;
  if (!nav) return;
  sectionHasMoreBefore.value = nav.scrollLeft > 2;
  sectionHasMoreAfter.value = nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 2;
}

function syncSectionNavHeight() {
  const navShell = sectionNavRef.value?.closest<HTMLElement>('.form-section-nav-shell');
  formShell = navShell?.closest<HTMLElement>('.contract-form-native-shell') || null;
  formShell?.style.setProperty('--sc-form-section-nav-height', `${Math.ceil(navShell?.getBoundingClientRect().height || 0)}px`);
}

function scrollActiveSectionTabIntoView(smooth: boolean) {
  const nav = sectionNavRef.value;
  const active = nav?.querySelector<HTMLElement>('[aria-current="location"]');
  if (!nav || !active) return;
  const left = Math.max(0, active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2);
  nav.scrollTo({ left, behavior: smooth ? 'smooth' : 'auto' });
  window.setTimeout(updateSectionOverflow, smooth ? 220 : 0);
}

function isEmptyValue(value: unknown, type: unknown) {
  if (Array.isArray(value)) return value.length === 0;
  const normalizedType = String(type || '').trim().toLowerCase();
  if (normalizedType === 'boolean') return value === null || value === undefined;
  const normalizedValue = String(value ?? '').trim().toLowerCase();
  return value === null || value === undefined || value === false || normalizedValue === '' || normalizedValue === 'false';
}

onMounted(() => {
  sectionMutationObserver = new MutationObserver(queueSectionRefresh);
  if (canvasRef.value) {
    sectionMutationObserver.observe(canvasRef.value, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['aria-invalid', 'class'],
    });
  }
  sectionNavResizeObserver = new ResizeObserver(syncSectionNavHeight);
  void nextTick(() => {
    const navShell = sectionNavRef.value?.closest<HTMLElement>('.form-section-nav-shell');
    if (navShell) sectionNavResizeObserver?.observe(navShell);
    syncSectionNavHeight();
  });
  queueSectionRefresh();
});
onUpdated(queueSectionRefresh);
watch(() => [props.layoutVisibilityRevision, props.layoutNodes], queueSectionRefresh);
watch(activeSection, () => void nextTick(() => scrollActiveSectionTabIntoView(true)));
onBeforeUnmount(() => {
  sectionObserver?.disconnect();
  sectionMutationObserver?.disconnect();
  sectionNavResizeObserver?.disconnect();
  formShell?.style.removeProperty('--sc-form-section-nav-height');
});

const emit = defineEmits<{
  'field-change': [payload: FormSectionFieldChange];
  'field-action': [payload: FormSectionFieldActionPayload];
  'field-order-move': [payload: { field: FormSectionFieldSchema; delta: number }];
  'field-order-drag-start': [payload: { field: FormSectionFieldSchema; event: DragEvent }];
  'field-order-drag-over': [payload: { field: FormSectionFieldSchema; groupTitle?: string; placement?: FieldOrderPlacement }];
  'field-order-drag-leave': [payload: { field: FormSectionFieldSchema; groupTitle?: string }];
  'field-order-drop': [payload: { field: FormSectionFieldSchema; groupTitle?: string; placement?: FieldOrderPlacement }];
  'field-order-group-drop': [payload: { groupTitle: string; groupIndex: number }];
  'field-order-drag-end': [payload: { field: FormSectionFieldSchema }];
  'field-label-change': [payload: { field: FormSectionFieldSchema; label: string }];
  'field-add-after': [payload: { field: FormSectionFieldSchema; groupTitle: string }];
  'field-select': [payload: { field: FormSectionFieldSchema; groupTitle: string }];
  'group-rename': [payload: { oldTitle: string; newTitle: string }];
  'group-add-field': [payload: { groupTitle: string }];
  'native-action': [payload: Record<string, unknown>];
}>();
</script>

<style scoped>
.form-section-nav-shell {
  position: sticky;
  top: calc(var(--sc-form-command-bar-height, 72px) + var(--sc-form-sticky-gap, 8px));
  z-index: 8;
  min-width: 0;
  border: 1px solid var(--sc-app-border);
  border-radius: 6px;
  background: color-mix(in srgb, var(--sc-app-panel) 97%, transparent);
  overflow: hidden;
}

.form-section-nav {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  padding: 6px 62px 6px 7px;
  overflow-x: auto;
  scrollbar-width: thin;
}

.form-section-progress {
  position: absolute;
  top: 50%;
  right: 7px;
  z-index: 2;
  transform: translateY(-50%);
  padding-left: 18px;
  background: linear-gradient(90deg, transparent, var(--sc-app-panel) 16px);
  color: var(--sc-app-text-muted);
  font-size: 10px;
  line-height: 28px;
  white-space: nowrap;
  pointer-events: none;
}

.form-section-nav-label {
  flex: 0 0 auto;
  padding: 0 6px;
  color: var(--sc-app-text-muted);
  font-size: 11px;
  font-weight: 600;
}

.form-section-nav-mobile { display: none; }

.section-error-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-left: 5px;
  border-radius: 999px;
  background: var(--sc-app-danger-text);
  vertical-align: 1px;
}

.form-readonly-value {
  min-width: 0;
  line-height: 22px;
  overflow-wrap: anywhere;
}

.form-readonly-value--empty {
  color: var(--sc-app-text-muted);
  font-weight: 400;
}

.form-readonly-html {
  width: 100%;
  line-height: 1.65;
}

.form-readonly-html :deep(ul),
.form-readonly-html :deep(ol) {
  margin: 0;
  padding-inline-start: 20px;
}

.form-readonly-html :deep(p) {
  margin: 0 0 6px;
}

@media (max-width: 860px) {
  .form-section-nav-shell {
    position: relative;
    top: auto;
    border-inline: 0;
    border-radius: 0;
  }

  .form-section-nav {
    padding-right: 7px;
  }

  .form-section-progress {
    position: static;
    display: block;
    transform: none;
    padding: 0 8px 4px;
    background: none;
    line-height: 16px;
    text-align: right;
  }
}

@media (max-width: 520px) {
  .form-section-nav { display: none; }
  .form-section-nav-mobile {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    align-items: center;
    gap: 8px;
    padding: 7px 8px 2px;
    color: var(--sc-app-text-secondary);
    font-size: 11px;
    font-weight: 600;
  }
  .form-section-nav-mobile :deep(.sc-select) {
    width: 100%;
    min-width: 0;
  }
  .form-section-progress { text-align: left; }
  .form-section-progress span { display: none; }
}
</style>
