<template>
  <PageHeaderTemplate
    class="contract-form-command-bar"
    data-semantic-component="ContractFormProductHeader"
    :data-state="busy ? 'loading' : mode"
    :title="identityTitle"
    :subtitle="identitySubtitle || undefined"
    :hide-title="hideTitle"
    :presentation-mode="presentationMode"
    :render-profile="mode"
    :dirty-state="headerDirtyState"
    :primary-actions="headerPrimaryActions"
    :overflow-actions="headerOverflowModelActions"
    :exit-action="headerExitAction"
    :data-professional-workflow-component="canonicalWorkflowAuthority.actionCount ? 'action-bar' : undefined"
    :data-workflow-action-count="canonicalWorkflowAuthority.actionCount || undefined"
    :data-workflow-disabled-count="canonicalWorkflowAuthority.disabledCount || undefined"
    :data-workflow-primary-key="canonicalWorkflowAuthority.primaryKey || undefined"
  >
    <template #meta>
      <slot name="notice" />
      <p v-if="showHud" class="meta">model={{ model }} · id={{ recordIdDisplay }} · action={{ actionId || '-' }}</p>
      <p v-if="showHud && contractMetaLine" class="meta">{{ contractMetaLine }}</p>
    </template>
    <template #status>
      <div class="record-header-status">
        <div class="record-header-context" aria-label="页面模式与保存状态" aria-live="polite">
          <strong>{{ modeLabel }}</strong>
          <span v-if="busyKind === 'save'">正在保存…</span>
          <span v-else-if="busy">正在处理…</span>
          <span v-else-if="dirty">{{ changedFieldCount > 0 ? `有未保存修改（${changedFieldCount} 项）` : '有未保存修改' }}</span>
          <span v-else-if="mode !== 'readonly'">尚未修改</span>
        </div>
        <div v-if="intakeMode" class="record-header-intake">
          <p class="header-status-item">当前进度：{{ intakeRequiredSummary }}</p>
          <p class="header-status-item" :class="{ 'header-status-item--danger': intakeMissingSummary !== '无' }">缺少：{{ intakeMissingSummary }}</p>
        </div>
        <section
          v-else-if="statusbar.visible"
          class="native-statusbar native-statusbar--header"
          aria-label="业务状态"
          data-professional-workflow-component="statusbar"
          :data-workflow-current="workflowStatusAuthority.current"
          :data-workflow-readonly="String(mode === 'readonly' || !statusInteractive || workflowStatusAuthority.readonly)"
          :data-workflow-state-count="workflowStatusAuthority.stateCount"
        >
          <div class="native-statusbar-current">
            <span>当前状态</span>
            <ScStatusBadge :value="statusbar.current" :label="currentStatusLabel" />
          </div>
          <ScSelect
            v-if="mode !== 'readonly' && statusInteractive"
            class="native-statusbar-edit-control"
            aria-label="编辑业务状态"
            :model-value="statusbar.current"
            :options="statusbar.states.map((item) => ({ value: String(item.value), label: item.label }))"
            :disabled="busy"
            :readonly="statusbar.readonly"
            size="small"
            @change="activateStatus(String($event))"
          />
        </section>
      </div>
    </template>
    <template #actions>
      <span v-if="showBack !== false || showReturn" class="form-header-navigation-actions">
        <ScButton
          v-if="showBack !== false"
          class="form-header-back-action"
          variant="ghost"
          size="small"
          :disabled="busy"
          type="button"
          :aria-label="backLabel"
          :data-form-secondary-action="backSemanticIdentity"
          :data-command-id="formClientCommands.back.actionId"
          @click="$emit(formClientCommands.back.event)"
        ><ScIcon v-if="backSemanticIdentity === 'return-list'" name="arrow-left" :size="16" /> {{ backLabel }}</ScButton>
        <ScButton v-if="showReturn" variant="ghost" size="small" :disabled="busy" type="button" @click="$emit('return-workbench')">返回工作台</ScButton>
      </span>
      <span v-if="showEdit || showDraftSave || showPrimaryFormAction || directActions.length || canonicalDirectActions.length" class="form-header-primary-actions">
        <ScButton v-if="showEdit" variant="secondary" size="small" type="button" data-form-edit :disabled="busy" @click="$emit('edit-record')">编辑</ScButton>
        <ScButton v-if="showDraftSave" variant="ghost" size="small" :disabled="draftSaveDisabled" type="button" data-form-draft-save="save-draft" @click="$emit('save-draft')">{{ draftSaveLabel }}</ScButton>
        <ScPopover v-if="showPrimaryFormAction" trigger="click" :disabled="!primaryFormActionDisabled || !primaryFormActionHint">
          <template #trigger><span :tabindex="primaryFormActionDisabled && primaryFormActionHint ? 0 : undefined" :role="primaryFormActionDisabled && primaryFormActionHint ? 'button' : undefined" :aria-label="primaryFormActionDisabled ? primaryFormActionHint : undefined" :class="{ 'form-action-denial-trigger': primaryFormActionDisabled && primaryFormActionHint }" @keydown="activateWorkflowReasonTrigger"><ScButton data-product-primary-action v-bind="actionEvidenceAttributes(primaryAction)" variant="primary" size="small" :disabled="primaryFormActionDisabled" :title="primaryFormActionHint || undefined" type="button" @click="!primaryFormActionDisabled && !busy && $emit('run-primary')">{{ submitLabel }}</ScButton></span></template>
          {{ primaryFormActionHint }}
        </ScPopover>
        <ScPopover v-for="action in presentedDirectActions" :key="`hdr-${action.key}`" trigger="click" :disabled="!(!action.enabled ? action.hint : '')">
          <template #trigger><span :tabindex="(!action.enabled ? action.hint : '') ? 0 : undefined" :role="(!action.enabled ? action.hint : '') ? 'button' : undefined" :aria-label="(!action.enabled ? action.hint : '') || undefined" :class="{ 'form-action-denial-trigger': Boolean(!action.enabled ? action.hint : '') }" @keydown="activateWorkflowReasonTrigger"><ScButton v-bind="actionEvidenceAttributes(action)" :data-product-primary-action="action.presentationTier === 'primary' || undefined" :variant="buttonVariant(action)" size="small" :disabled="busy || !action.enabled" :title="action.hint" type="button" @click="!busy && action.enabled && $emit('run-action', action)">{{ action.label }}</ScButton></span></template>
          {{ !action.enabled ? action.hint : '' }}
        </ScPopover>
        <ScPopover v-for="action in canonicalPresentedDirectActions" :key="`canonical-hdr-${action.key}`" trigger="click" :disabled="!(workflowDisabledReason(action))">
          <template #trigger><span :tabindex="(workflowDisabledReason(action)) ? 0 : undefined" :role="(workflowDisabledReason(action)) ? 'button' : undefined" :aria-label="(workflowDisabledReason(action)) || undefined" :class="{ 'form-action-denial-trigger': Boolean(workflowDisabledReason(action)) }" @keydown="activateWorkflowReasonTrigger"><ScButton v-bind="canonicalActionEvidenceAttributes(action)" :data-product-primary-action="action.tier === 'primary' || undefined" :variant="canonicalButtonVariant(action)" :loading="action.loading" size="small" :disabled="busy || !action.enabled" :title="workflowDisabledReason(action) || undefined" type="button" @click="!busy && action.enabled && $emit('canonical-action', action)">{{ action.label }}</ScButton></span></template>
          {{ workflowDisabledReason(action) }}
        </ScPopover>
      </span>
      <ScDropdown v-if="headerOverflowItems.length && !isNarrowViewport" class="form-header-more-actions" :items="headerOverflowItems" @select="selectHeaderOverflow">
        <template #trigger><ScButton variant="ghost" size="small">更多操作</ScButton></template>
      </ScDropdown>
      <span v-if="recordActions.length && !isNarrowViewport" class="form-header-record-actions" data-record-actions>
        <ScButton v-for="action in recordActions" :key="`hdr-record-${action.key}`" class="form-header-record-action" :data-record-action="action.key" variant="danger" appearance="context-action" size="small" :disabled="busy || !action.enabled" :title="action.reason || undefined" type="button" @click="dispatchDropdownAction(`record:${action.key}`)">{{ action.label }}</ScButton>
      </span>
      <span v-if="configActions.length" class="form-header-action-separator" aria-hidden="true" />
      <ScButton v-for="action in configActions" :key="`hdr-config-${action.key}`" v-bind="actionEvidenceAttributes(action)" class="form-header-config-action" appearance="context-action" variant="ghost" size="small" :disabled="busy || !action.enabled" :title="action.hint" type="button" @click="$emit('run-action', action)">{{ action.label }}</ScButton>
      <ScButton v-if="showDiscard" :data-command-id="formClientCommands.discard.actionId" class="form-header-desktop-secondary-action" variant="ghost" size="small" :disabled="busy" type="button" @click="$emit(formClientCommands.discard.event)">{{ discardLabel }}</ScButton>
      <ScButton v-if="showDebug && !intakeMode" class="form-header-desktop-secondary-action" variant="ghost" size="small" :disabled="busy || !contractPresent" type="button" @click="$emit('copy')">复制配置</ScButton>
      <ScButton v-if="showDebug && !intakeMode" class="form-header-desktop-secondary-action" variant="ghost" size="small" :disabled="busy || !contractPresent" type="button" @click="$emit('export')">导出配置</ScButton>
      <ScButton v-if="showDebug && !intakeMode" class="form-header-desktop-secondary-action" variant="ghost" size="small" :disabled="busy" type="button" @click="$emit('reload')">{{ reloadLabel }}</ScButton>
      <ScDropdown v-if="mobileActionAuthority.count && isNarrowViewport" class="form-header-mobile-actions" aria-label="更多页面操作" :data-mobile-action-count="mobileActionAuthority.count" :data-mobile-action-keys="mobileActionAuthority.keys.join(',')" :items="mobileActionItems" @select="selectMobileAction">
        <template #trigger><ScButton variant="secondary" size="small" aria-label="打开更多页面操作">更多</ScButton></template>
      </ScDropdown>
    </template>
  </PageHeaderTemplate>
</template>

<script setup lang="ts">
import { formClientCommands, normalizeActionSemantics } from '@sc/schema';
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import PageHeaderTemplate from '../../components/template/PageHeader.vue';
import ScPopover from '../../components/design-system/ScPopover.vue';
import ScButton from '../../components/design-system/ScButton.vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import ScDropdown, { type ScDropdownItem } from '../../components/design-system/ScDropdown.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import ScStatusBadge from '../../components/design-system/ScStatusBadge.vue';
import type { ProductPageHeaderAction, ProductPagePresentationMode } from '../../app/presentation/productPageHeader';
import type { CanonicalFormAction } from '../../app/presentation/canonicalFormRenderModel';
import type { BusyKind, ContractAction, NativeStatusbarVm } from './types';
import { resolveWorkflowActionBarAuthority, resolveWorkflowStatusAuthority, workflowDisabledReason } from './professionalWorkflowModel';
import { resolveActionInteractionState, useActionExecutionIdentity } from './actionInteractionState';
import { resolveMobileFormActionAuthority } from './mobileFormActionSettlement';
import { activateWorkflowReasonTrigger } from './workflowReasonTrigger';

/**
 * A record-scoped operation the contract declares for this record.  The surface
 * renders it as-is; it never derives the operation from a label or a route.
 */
export type RecordHeaderAction = { key: string; label: string; enabled: boolean; reason?: string };

const props = defineProps<{
  title: string; subtitle: string; preferPageTitle?: boolean; hideTitle: boolean; showHud: boolean; model: string; recordIdDisplay: string;
  actionId: number | null; contractMetaLine: string; intakeMode: boolean; intakeRequiredSummary: string;
  intakeMissingSummary: string; statusbar: NativeStatusbarVm; busy: boolean; busyKind: BusyKind; showReturn: boolean;
  mode: 'create' | 'edit' | 'readonly'; modeLabel: string; dirty: boolean; changedFieldCount: number;
  presentationMode: ProductPagePresentationMode;
  showBack?: boolean;
  backLabel: string;
  backSemanticIdentity: 'return-list' | 'cancel-edit';
  statusInteractive?: boolean;
  showEdit?: boolean; showDraftSave: boolean; draftSaveDisabled: boolean; draftSaveLabel: string; showPrimaryFormAction: boolean;
  primaryFormActionDisabled: boolean; primaryFormActionHint: string; submitLabel: string; primaryAction: ContractAction | null;
  directActions: ContractAction[]; overflowActions: ContractAction[];
  canonicalDirectActions: CanonicalFormAction[]; canonicalOverflowActions: CanonicalFormAction[];
  configActions: ContractAction[]; showDiscard: boolean; showDebug: boolean; contractPresent: boolean;
  discardLabel: string; reloadLabel: string;
  recordActions?: RecordHeaderAction[];
}>();
const workflowStatusAuthority = computed(() => resolveWorkflowStatusAuthority(props.statusbar));

/** 窄屏（<=520px）才展示移动端全收敛「更多」下拉，desktop 由「更多操作」收纳 overflow。 */
const narrowViewportQuery = typeof window !== 'undefined' ? window.matchMedia('(max-width: 520px)') : null;
const isNarrowViewport = ref(Boolean(narrowViewportQuery?.matches));
if (narrowViewportQuery) {
  const applyNarrow = () => { isNarrowViewport.value = Boolean(narrowViewportQuery.matches); };
  narrowViewportQuery.addEventListener('change', applyNarrow);
  onBeforeUnmount(() => narrowViewportQuery.removeEventListener('change', applyNarrow));
}

const currentStatusIndex = computed(() => props.statusbar.states.findIndex((item) => String(item.value) === props.statusbar.current));
const currentStatusLabel = computed(() => props.statusbar.states[currentStatusIndex.value]?.label || '');
const headerDirtyState = computed(() => props.busyKind === 'save' ? 'saving' : props.dirty ? 'dirty' : 'clean');

/**
 * 页面身份：记录业务名称优先作为标题，入口标签已由面包屑承载。
 * 同一条记录名称不再同时出现在标题与副标题两处。
 */
const businessIdentity = computed(() => (props.subtitle || '').trim());
const identityTitle = computed(() => props.preferPageTitle ? props.title : businessIdentity.value || props.title);
const identitySubtitle = computed(() => props.preferPageTitle ? businessIdentity.value : '');

const builtInPrimaryClaimed = computed(() => props.showPrimaryFormAction);
const presentedDirectActions = computed(() => builtInPrimaryClaimed.value
  ? props.directActions.filter((action) => action.presentationTier !== 'primary' && action.semantic !== 'primary_action')
  : props.directActions);

const presentedOverflowActions = computed(() => {
  const displaced = builtInPrimaryClaimed.value
    ? props.directActions.filter((action) => action.presentationTier === 'primary' || action.semantic === 'primary_action')
    : [];
  return [...displaced, ...props.overflowActions];
});
const headerPrimaryActions = computed<ProductPageHeaderAction[]>(() => {
  if (props.showPrimaryFormAction) return [{ key: props.primaryAction?.key || 'save', label: props.submitLabel, semantic: props.primaryAction ? 'other' : 'save', enabled: !props.primaryFormActionDisabled }];
  const action = presentedDirectActions.value.find((item) => item.presentationTier === 'primary' || item.semantic === 'primary_action');
  if (action) return [{ key: action.key, label: action.label, semantic: 'other', enabled: action.enabled }];
  const canonical = props.canonicalDirectActions.find((item) => item.tier === 'primary');
  return canonical ? [{ key: canonical.key, label: canonical.label, semantic: 'other', enabled: canonical.enabled }] : [];
});
const actionExecutionIdentity = useActionExecutionIdentity();
const canonicalPresentedDirectActions = computed(() => props.canonicalDirectActions.map((action) => {
  const state = resolveActionInteractionState(action, actionExecutionIdentity.value);
  return {
    ...action,
    loading: action.loading === true || state.loading,
    ...(builtInPrimaryClaimed.value && action.tier === 'primary' ? { tier: 'secondary' as const } : {}),
  };
}));

const mobilePresentedDirectActions = computed(() => presentedDirectActions.value.filter((action) => action.presentationTier !== 'primary' && action.semantic !== 'primary_action'));
const mobileCanonicalDirectActions = computed(() => canonicalPresentedDirectActions.value.filter((action) => action.tier !== 'primary'));
const canonicalPresentedOverflowActions = computed(() => props.canonicalOverflowActions);
const mobileActionAuthority = computed(() => resolveMobileFormActionAuthority({
  showBack: props.showBack !== false,
  showReturn: props.showReturn,
  showDraftSave: props.showDraftSave,
  draftSaveDisabled: props.draftSaveDisabled,
  businessDirect: mobilePresentedDirectActions.value,
  businessOverflow: presentedOverflowActions.value,
  canonicalDirect: mobileCanonicalDirectActions.value,
  canonicalOverflow: canonicalPresentedOverflowActions.value,
  config: props.configActions,
  record: props.recordActions || [],
  showDiscard: props.showDiscard,
  busy: props.busy,
}));
const canonicalWorkflowAuthority = computed(() => resolveWorkflowActionBarAuthority(
  canonicalPresentedDirectActions.value,
  canonicalPresentedOverflowActions.value,
  props.canonicalDirectActions.find((action) => action.tier === 'primary')?.key || '',
));
const headerOverflowModelActions = computed<ProductPageHeaderAction[]>(() => [
  ...presentedOverflowActions.value.map((action) => ({ key: action.key, label: action.label, semantic: 'other' as const, enabled: action.enabled })),
  ...canonicalPresentedOverflowActions.value.map((action) => ({ key: action.key, label: action.label, semantic: 'other' as const, enabled: action.enabled })),
]);
const headerOverflowItems = computed<ScDropdownItem[]>(() => [
  ...presentedOverflowActions.value.map((action) => ({ value: `business:${action.key}`, label: action.label, reasonMessage: !action.enabled ? action.hint : '', disabled: props.busy || !action.enabled })),
  ...canonicalPresentedOverflowActions.value.map((action) => {
    const state = resolveActionInteractionState(action, actionExecutionIdentity.value);
    return { value: `canonical:${action.key}`, label: action.label, reasonMessage: workflowDisabledReason(action), disabled: props.busy || state.disabled, loading: state.loading };
  }),
]);
const mobileActionItems = computed<ScDropdownItem[]>(() => [
  ...(mobileActionAuthority.value.keys.includes('back:form.back') ? [{ value: 'builtin:back', label: props.backLabel, disabled: props.busy }] : []),
  ...(props.showReturn ? [{ value: 'builtin:return', label: '返回工作台', disabled: props.busy }] : []),
  ...(props.showDraftSave ? [{ value: 'builtin:draft', label: props.draftSaveLabel, disabled: props.draftSaveDisabled }] : []),
  ...mobilePresentedDirectActions.value.map((action) => ({ value: `business:${action.key}`, label: action.label, reasonMessage: !action.enabled ? action.hint : '', disabled: props.busy || !action.enabled })),
  ...presentedOverflowActions.value.map((action) => ({ value: `business:${action.key}`, label: action.label, reasonMessage: !action.enabled ? action.hint : '', disabled: props.busy || !action.enabled })),
  ...mobileCanonicalDirectActions.value.map((action) => {
    const state = resolveActionInteractionState(action, actionExecutionIdentity.value);
    return { value: `canonical:${action.key}`, label: action.label, reasonMessage: workflowDisabledReason(action), disabled: props.busy || state.disabled, loading: state.loading };
  }),
  ...canonicalPresentedOverflowActions.value.map((action) => {
    const state = resolveActionInteractionState(action, actionExecutionIdentity.value);
    return { value: `canonical:${action.key}`, label: action.label, reasonMessage: workflowDisabledReason(action), disabled: props.busy || state.disabled, loading: state.loading };
  }),
  ...props.configActions.map((action) => ({ value: `business:${action.key}`, label: action.label, reasonMessage: !action.enabled ? action.hint : '', disabled: props.busy || !action.enabled })),
  ...(props.recordActions || []).map((action) => ({ value: `record:${action.key}`, label: action.label, reasonMessage: !action.enabled ? action.reason : '', disabled: props.busy || !action.enabled })),
  ...(props.showDiscard ? [{ value: 'builtin:discard', label: props.discardLabel, disabled: props.busy }] : []),
]);
const headerExitAction = computed<ProductPageHeaderAction>(() => ({ key: props.backSemanticIdentity, label: props.backLabel, semantic: 'exit', enabled: !props.busy }));
let commandBarResizeObserver: ResizeObserver | null = null;
let commandBarShell: HTMLElement | null = null;

const emit = defineEmits<{
  back: []; 'set-status': [value: string]; 'return-workbench': []; 'save-draft': []; 'run-primary': [];
  'run-action': [action: ContractAction]; discard: []; copy: []; export: []; reload: [];
  'canonical-action': [action: CanonicalFormAction]; 'canonical-save': [];
  'record-action': [key: string]; 'edit-record': [];
}>();

function actionEvidenceAttributes(action: ContractAction | null) {
  if (!action) return {};
  return {
    'data-action-key': action.key,
    'data-backend-identity': action.backendIdentity || '',
    'data-action-method': action.methodName || '',
    'data-action-enabled': String(action.enabled),
    'data-action-allowed': String(action.authorizationAllowed !== false),
    'data-visible-profiles': action.visibleProfiles.join(','),
  };
}

/** The executor the contract declared for this action, verbatim.
 *
 * Journeys and guards bind to this declared identity instead of the action's
 * current copy, so a label change (保存修改 -> 保存草稿) stops being reported as
 * a product regression.
 */
function declaredActionExecutor(action: CanonicalFormAction): string {
  if (action.actionRef.actionSemanticsInvalid) return '';
  const declared = action.actionRef.actionSemantics || normalizeActionSemantics(action.actionRef);
  return declared?.executor || '';
}

function canonicalActionEvidenceAttributes(action: CanonicalFormAction) {
  return {
    'data-action-ref': action.actionRef.actionId,
    'data-action-key': action.key,
    'data-backend-identity': action.actionRef.backendIdentity,
    'data-action-method': action.actionRef.button?.name || action.actionRef.button?.method || '',
    'data-action-executor': declaredActionExecutor(action),
    'data-action-enabled': String(action.enabled),
    'data-action-allowed': String(action.actionRef.allowed === true),
  };
}

function selectHeaderOverflow(item: ScDropdownItem) {
  dispatchDropdownAction(String(item.value));
}

function selectMobileAction(item: ScDropdownItem) {
  const value = String(item.value);
  if (value === 'builtin:back') return emit(formClientCommands.back.event);
  if (value === 'builtin:return') return emit('return-workbench');
  if (value === 'builtin:draft') return emit('save-draft');
  if (value === 'builtin:discard') return emit(formClientCommands.discard.event);
  dispatchDropdownAction(value);
}

function dispatchDropdownAction(value: string) {
  const separator = value.indexOf(':');
  const kind = value.slice(0, separator);
  const key = value.slice(separator + 1);
  if (kind === 'record') {
    const recordAction = (props.recordActions || []).find((candidate) => candidate.key === key);
    if (!props.busy && recordAction?.enabled) emit('record-action', recordAction.key);
    return;
  }
  if (kind === 'canonical') {
    const action = [...mobileCanonicalDirectActions.value, ...canonicalPresentedOverflowActions.value].find((candidate) => candidate.key === key);
    if (action && !props.busy && !resolveActionInteractionState(action, actionExecutionIdentity.value).disabled) {
      emit('canonical-action', action);
    }
    return;
  }
  const action = [...mobilePresentedDirectActions.value, ...presentedOverflowActions.value, ...props.configActions].find((candidate) => candidate.key === key);
  if (action?.enabled) emit('run-action', action);
}

function activateStatus(value: string) {
  if (props.busy || props.statusbar.readonly) return;
  emit('set-status', value);
}

function syncCommandBarHeight() {
  const commandBar = document.querySelector<HTMLElement>('.contract-form-command-bar');
  if (!commandBar) return;
  // The measured height is the shared sticky offset for every sub-surface that
  // pins below the command bar (the section navigation and the section scroll
  // margin).  Both form render paths mount the same page root, but only the
  // native tree adds `contract-form-native-shell`; resolving the carrier from
  // the native shell alone left the contract-v2 driver path with no published
  // height, so its section navigation pinned at the static 72px fallback while
  // the real command bar is 117px (1088) / 159px (390) tall and covered the
  // header action row.  Resolve the carrier from the page root so the publisher
  // is independent of which renderer owns the body.
  commandBarShell = commandBar.closest<HTMLElement>('.contract-form-native-shell, .sc-page')
    || document.documentElement;
  commandBarShell.style.setProperty('--sc-form-command-bar-height', `${Math.ceil(commandBar.getBoundingClientRect().height)}px`);
}

onMounted(() => {
  void nextTick(() => {
    const commandBar = document.querySelector<HTMLElement>('.contract-form-command-bar');
    syncCommandBarHeight();
    commandBarResizeObserver = new ResizeObserver(syncCommandBarHeight);
    if (commandBar) commandBarResizeObserver.observe(commandBar);
  });
});
onBeforeUnmount(() => {
  commandBarResizeObserver?.disconnect();
  commandBarShell?.style.removeProperty('--sc-form-command-bar-height');
  commandBarShell = null;
});

function buttonVariant(action: ContractAction): 'danger' | 'primary' | 'ghost' {
  return action.destructive ? 'danger' : action.presentationTier === 'primary' || action.semantic === 'primary_action' ? 'primary' : 'ghost';
}

function canonicalButtonVariant(action: CanonicalFormAction): 'primary' | 'ghost' {
  return action.tier === 'primary' ? 'primary' : 'ghost';
}

</script>

<style scoped>
.meta { margin: 1px 0; color: var(--sc-semantic-text-muted); font-size: 12px; }
.header-status-item { margin: 0; color: var(--sc-semantic-text-muted); font-size: 12px; line-height: 1.3; }
.header-status-item--danger { color: var(--sc-app-warning-text); }
.record-header-status { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px 12px; min-width: 0; }
.record-header-context { display: flex; align-items: center; justify-content: flex-end; gap: 8px; min-height: 30px; color: var(--sc-app-text-secondary); font-size: 12px; white-space: nowrap; }
.record-header-context strong { padding: 4px 8px; border: 1px solid var(--sc-app-border); border-radius: 999px; background: var(--sc-app-panel-muted); color: var(--sc-app-text-primary); font-size: 12px; }
.record-header-context span { font-weight: 600; }
.record-header-intake { display: flex; flex-wrap: wrap; gap: 2px 12px; min-width: 0; }
.form-header-action-separator { align-self: center; width: 1px; height: 16px; background: var(--sc-app-border); }
.form-header-navigation-actions,
.form-header-primary-actions { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.form-header-mobile-actions { display: none; }
.native-statusbar--header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: end;
  gap: 8px;
  max-width: 100%;
  min-width: 0;
}
.native-statusbar-current {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  min-width: 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}
.native-statusbar-edit-control { flex: 0 1 14rem; width: 14rem; max-width: 100%; min-width: 0; }
@container page-header-status (max-width: 14rem) {
  .record-header-status { flex-direction: column; align-items: flex-start; justify-content: flex-start; }
  .record-header-context,
  .native-statusbar-current { justify-content: flex-start; }
  .native-statusbar--header { justify-content: start; }
}
@media (max-width: 860px) {
  .record-header-status { width: auto; }
  .record-header-context { justify-content: flex-start; }
  .native-statusbar--header { width: auto; }
}
@media (max-width: 520px) {
  .record-header-status { gap: 6px; }
  .record-header-context { min-height: 24px; }
  .record-header-context strong { padding: 3px 7px; }
  .native-statusbar-current { justify-content: flex-start; }
  .form-header-navigation-actions,
  .form-header-more-actions,
  .form-header-action-separator,
  .form-header-config-action,
  .form-header-desktop-secondary-action { display: none; }
  .form-header-primary-actions { order: 1; flex: 1 1 auto; }
  .form-header-primary-actions > .sc-btn:not([data-product-primary-action], [data-form-edit]) { display: none; }
  .form-header-mobile-actions { display: block; order: 2; margin-left: auto; }
}
</style>

<style scoped>
.form-action-denial-trigger:focus-visible {
  outline: var(--sc-component-button-focus-ring-width) solid var(--sc-semantic-focus-ring);
  outline-offset: var(--sc-component-button-focus-inset-offset);
}
.form-action-denial-trigger :deep(button:disabled) { pointer-events: none; }
</style>
