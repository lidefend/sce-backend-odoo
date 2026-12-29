<template>
  <ProductWorkspaceSurface class="product-work" aria-label="我的工作事项" data-semantic-component="MyWorkApprovalWorkspace" :data-state="busy ? 'loading' : 'ready'" :aria-busy="busy || undefined">
    <template v-if="!inlineItem" #summary>
    <div class="product-work__counts" aria-label="工作项汇总">
      <ScButton
        v-for="section in workspace.sections"
        :key="section.key"
        appearance="metric"
        variant="ghost"
        type="button"
        class="count-card"
        :data-section-key="section.key"
        :class="{ active: activeSection === section.key }"
        :aria-pressed="activeSection === section.key"
        @click="activeSection = section.key"
      >
        <span>{{ section.label }}</span>
        <strong>{{ section.count }}</strong>
      </ScButton>
    </div>

    </template>
    <template v-if="!inlineItem" #query>
    <section class="product-work__filters" aria-label="筛选和排序工作事项">
      <ScField v-slot="{ controlId, describedBy }" :label="workspace.presentation.search_label" field-key="my-work-search">
        <ScInput :id="controlId" v-model="searchText" appearance="form-field" type="search" :described-by="describedBy" :placeholder="workspace.presentation.search_placeholder" />
      </ScField>
      <ScField v-slot="{ controlId, describedBy }" label="排序方式" field-key="my-work-sort">
        <ScSelect :id="controlId" v-model="sortMode" appearance="form-field" :described-by="describedBy" :options="workspace.presentation.sort_options.map((option) => ({ value: option.key, label: option.label }))" />
      </ScField>
      <ScButton v-if="searchText" variant="ghost" @click="searchText = ''">清除查找</ScButton>
    </section>

    </template>
    <p v-if="feedback" class="feedback" :class="{ error: feedbackError }" role="status">{{ feedback }}</p>

    <ScSection v-for="section in visibleSections" :key="section.key" class="work-section" :title="`${section.label} ${section.count}`" :data-section-key="section.key">
      <ScEmptyState v-if="!section.items.length" :title="searchText ? '没有符合当前查找条件的事项。' : `当前范围内没有${section.label}事项。`" />
      <ScCard v-for="item in section.items" :key="item.key" appearance="record" body-class-name="work-card__body" class="work-card" :data-review-step="item.target.work_item_origin?.id" :data-work-item-key="item.key" :data-record-id="item.target.record_id" :data-work-item-state="item.state.key">
        <div class="work-card__main">
          <div class="work-card__identity">
            <span class="business-type">{{ item.business_type }}</span>
            <ScStatusBadge :value="item.state.key" :label="item.state.label" :semantic="statusBadgeSemantic(item.state.key)" />
          </div>
          <h3 :title="item.record.label">{{ itemIdentity(item) }}</h3>
          <dl class="work-card__summary" aria-label="关键事实">
            <div v-for="entry in primaryFacts(item)" :key="entry.key" :data-primary-fact-key="entry.fact.key">
              <dt>{{ entry.fact.label }}</dt>
              <dd><ScMoney v-if="entry.fact.display_role === 'money'" :display="entry.display" :label="entry.fact.label" /><template v-else>{{ entry.display }}</template></dd>
            </div>
          </dl>
          <ScDisclosure v-if="supplementaryFacts(item).length" class="work-card__disclosure" :title="`查看其余 ${supplementaryFacts(item).length} 项信息`">
            <dl class="work-card__supplementary">
              <div class="work-card__full-identity">
                <dt>完整事项身份</dt>
                <dd data-work-item-full-identity>{{ item.record.label }}</dd>
              </div>
              <div v-for="entry in supplementaryFacts(item)" :key="entry.key" :data-supplementary-fact-key="entry.fact.key">
                <dt>{{ entry.fact.label }}</dt>
                <dd><ScMoney v-if="entry.fact.display_role === 'money'" :display="entry.display" :label="entry.fact.label" /><template v-else>{{ entry.display }}</template></dd>
              </div>
            </dl>
          </ScDisclosure>
        </div>
        <ScActionBar class="work-card__actions" :label="`${item.record.label}操作`">
          <ScButton variant="ghost" @click="openItem(item)">打开详情</ScButton>
          <ScButton
            v-if="approvalEntry && resolveProductMyWorkDetail(item) && approvalStepRoute(approvalEntry, item.target.work_item_origin)"
            variant="secondary" :disabled="busy" @click="router.push(approvalStepRoute(approvalEntry, item.target.work_item_origin))">
            {{ approvalEntry.title }}
          </ScButton>
          <ScButton
            v-if="primaryAction(item)"
            variant="primary"
            :disabled="busy"
            @click="beginAction(item, primaryAction(item)!)"
          >
            {{ primaryAction(item)?.label }}
          </ScButton>
          <ScButton
            v-for="action in secondaryActions(item)"
            :key="action.key"
            variant="secondary"
            :disabled="busy"
            @click="beginAction(item, action)"
          >{{ action.label }}</ScButton>
          <ScDropdown
            v-if="overflowActions(item).length"
            class="more-actions"
            :items="overflowActions(item).map((action) => ({ value: action.key, label: action.label, disabled: busy }))"
            @select="(selected) => selectOverflowAction(item, selected.value)"
          >
            <template #trigger><ScButton variant="ghost" :disabled="busy">更多操作</ScButton></template>
          </ScDropdown>
        </ScActionBar>
      </ScCard>
    </ScSection>

    <template v-if="inlineItem">
      <p v-if="busy && !dialogOpen" role="status">正在读取原单及授权信息…</p>
      <p v-if="dialogError && !dialogOpen" role="alert">{{ dialogError }}</p>
      <template v-if="reviewDetail">
        <div v-if="attachments.length" class="files">
          <ScButton
            v-for="file in attachments" :key="file.id" variant="ghost"
            @click="viewer?.open({ id: file.id! }, file.name)">{{ file.name }}</ScButton>
        </div>
        <p v-if="fileError" role="alert">{{ fileError }}</p>
        <AttachmentViewer ref="viewer" />
        <ScDisclosure :title="inlineItem.target.work_item_origin ? '查看原始单据' : '查看当前原单（只读）'">
          <CanonicalNativeFormSurface
            :native-bridge="reviewDetail.bridge"
            :section-links="reviewDetail.bridge.sectionLinks" render-mode="readonly"
            :visible-actions="[]" :direct-actions="[]" :overflow-actions="[]" effective-primary-key="" />
        </ScDisclosure>
        <ScActionBar v-if="reviewDetail.decisions.length" class="review-actions" label="审批操作">
          <ScButton
            v-for="action in reviewDetail.decisions" :key="action.key" :disabled="busy || dialogOpen"
            :data-decision="action.purpose"
            :variant="action.presentation?.tier === 'primary' ? 'primary' : 'secondary'"
            @click="beginAction(inlineItem, action)">{{ action.label }}</ScButton>
        </ScActionBar>
        <p v-else-if="inlineItem.target.work_item_origin" role="status">当前没有可执行的审批动作，请刷新核对步骤。</p>
      </template>
    </template>

    <ScDialog :open="dialogOpen" :title="pendingAction?.label || pendingItem?.record.label || '工作事项详情'" appearance="workspace" panel-class="intent-dialog" :dismissible="!submitting" @close="closeDialog">
      <template v-if="pendingItem && !pendingAction">
        <p v-if="busy" role="status">正在加载事项详情…</p>
        <p v-if="dialogError" class="feedback error" role="alert">{{ dialogError }}</p>
        <CanonicalNativeFormSurface
          v-if="reviewDetail"
          :native-bridge="reviewDetail.bridge"
          :section-links="reviewDetail.bridge.sectionLinks"
          render-mode="readonly"
          :visible-actions="[]"
          :direct-actions="[]"
          :overflow-actions="[]"
          effective-primary-key=""
        />
        <ScActionBar v-if="reviewDetail?.decisions.length" label="审批操作">
          <ScButton v-for="action in reviewDetail.decisions" :key="action.key" variant="secondary" @click="beginAction(pendingItem, action)">
            {{ action.label }}
          </ScButton>
        </ScActionBar>
      </template>
      <form v-else method="dialog" @submit.prevent>
        <p v-if="pendingItem">{{ confirmationSummary(pendingItem) }}</p>
        <p v-if="preparedAction?.confirmationMessage">{{ preparedAction.confirmationMessage }}</p>
        <label v-if="preparedAction?.requiresReason || preparedAction?.optionalReason">
          {{ preparedAction.reasonPresentation?.label || pendingAction?.reason_label || '操作原因' }}
          <ScTextarea ref="reasonRef" v-model="reason" :rows="3" :required="preparedAction.requiresReason" described-by="reason-help" />
          <small id="reason-help">{{ preparedAction.reasonPresentation?.help || pendingAction?.reason_help || '请说明本次操作原因。' }}</small>
        </label>
        <p v-if="dialogError" class="feedback error" role="alert">{{ dialogError }}</p>
        <ScActionBar class="dialog-actions" label="确认操作">
          <ScButton variant="ghost" :disabled="submitting" @click="closeDialog">取消</ScButton>
          <ScButton variant="primary" :disabled="busy || !preparedAction" :loading="busy" autofocus @click="confirmAction">
            {{ busy ? '提交中…' : `确认${pendingAction?.label || ''}` }}
          </ScButton>
        </ScActionBar>
      </form>
    </ScDialog>
  </ProductWorkspaceSurface>
</template>

<script setup lang="ts">
import AttachmentViewer from '../attachment/AttachmentViewer.vue';
import { fetchChatterTimeline, type ChatterAttachment } from '../../api/chatter';
import { canDownloadAttachment } from '../../pages/contractForm/professionalCollaborationModel';
import { computed, inject, type Ref, nextTick, onBeforeUnmount, onDeactivated, ref, shallowRef, watch } from 'vue';
import { useRouter } from 'vue-router';
import { resolveNativeRecordAction } from '../../app/contract/nativeRecordAction';
import { loadModelContractV2 } from '../../app/contracts/v2/client';
import { createContractV2Store } from '../../app/contracts/v2/store';
import { presentContractV2Form } from '../../app/presentation/contractFormPresenter';
import { buildCanonicalNativeFormBridge } from '../../pages/contractForm/canonicalNativeFormBridge';
import CanonicalNativeFormSurface from '../../pages/contractForm/CanonicalNativeFormSurface.vue';
import { prepareProductMyWorkAction, type ApprovalEntry, type ApprovalItem, type ProductMyWorkAction, type ProductMyWorkFact, type ProductMyWorkItem, type ProductMyWorkWorkspace } from '../../api/myWork';
import { createContextRequestOwner, currentContextEpoch, isCurrentContextEpoch, onContextEpochChange } from '../../app/contextEpoch';
import { executeProjectionRefresh } from '../../app/projectionRefreshRuntime';
import { useSessionStore } from '../../stores/session';
import {
  approvalStepRoute,
  matchesReviewDecision,
  formatProductMyWorkFact,
  partitionProductMyWorkFacts,
  productMyWorkIdentityDisplay,
  productMyWorkSearchMatches,
  resolveProductMyWorkDetail,
} from '../../app/presentation/productMyWorkPresentation';
import { statusBadgeSemantic } from '../../app/presentation/businessValuePresentation';
import { useRuntimeTimeZone } from '../../app/runtimeTimeZone';
import ScActionBar from '../design-system/ScActionBar.vue';
import ScButton from '../design-system/ScButton.vue';
import ScDialog from '../design-system/ScDialog.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';
import ScDropdown, { type ScDropdownItem } from '../design-system/ScDropdown.vue';
import ScEmptyState from '../design-system/ScEmptyState.vue';
import ScField from '../design-system/ScField.vue';
import ScMoney from '../design-system/ScMoney.vue';
import ScCard from '../design-system/ScCard.vue';
import ProductWorkspaceSurface from '../product-page-patterns/ProductWorkspaceSurface.vue';
import ScSection from '../design-system/ScSection.vue';
import ScSelect from '../design-system/ScSelect.vue';
import ScStatusBadge from '../design-system/ScStatusBadge.vue';
import ScInput from '../design-system/ScInput.vue';
import ScTextarea from '../design-system/ScTextarea.vue';

const props = defineProps<{ workspace: ProductMyWorkWorkspace; inlineItem?: ApprovalItem }>();
const viewer = ref<InstanceType<typeof AttachmentViewer>>();
const attachments = ref<ChatterAttachment[]>([]);
const fileError = ref('');
const approvalEntry = inject<Ref<ApprovalEntry | undefined>>('approvalEntry');
const refreshCount = inject<() => Promise<void>>('refreshApprovalCount');
const emit = defineEmits<{ refresh: [failure?: string] }>();
const router = useRouter();
const timeZone = useRuntimeTimeZone();
const activeSection = ref('todo');
const searchText = ref('');
const sortMode = ref(props.workspace.presentation.default_sort);
const busy = ref(false);
const submitting = ref(false);
const session = useSessionStore();
const feedback = ref('');
const feedbackError = ref(false);
const dialogError = ref('');
const reason = ref('');
const pendingItem = ref<ProductMyWorkItem | null>(null);
const pendingAction = ref<ProductMyWorkAction | null>(null);
const dialogOpen = ref(false);
const reasonRef = ref<{ focus: () => void } | null>(null);
let actionTrigger: HTMLElement | null = null;
const preparedAction = shallowRef<Awaited<ReturnType<typeof prepareProductMyWorkAction>>>();
type DecisionAction = ProductMyWorkAction & { purpose: string };
const reviewDetail = shallowRef<{
  bridge: ReturnType<typeof buildCanonicalNativeFormBridge>;
  decisions: DecisionAction[];
}>();
const actionOwner = createContextRequestOwner(() => ({
  page: router.currentRoute.value.fullPath,
  item: pendingItem.value?.key,
  action: pendingAction.value?.key,
}));
let ownsAction: (() => boolean) | undefined;
const detachContextListener = onContextEpochChange(() => closeDialog());
onDeactivated(() => closeDialog());
onBeforeUnmount(() => { actionOwner.dispose(); detachContextListener(); });
watch(() => router.currentRoute.value.fullPath, () => closeDialog(), { flush: 'sync' });

function selectOverflowAction(item: ProductMyWorkItem, value: ScDropdownItem['value']) {
  const action = overflowActions(item).find((candidate) => candidate.key === String(value));
  if (action) beginAction(item, action);
}

const visibleSections = computed(() => {
  if (props.inlineItem) return [];
  const selected = props.workspace.sections.find((row) => row.key === activeSection.value);
  const sections = selected ? [selected] : props.workspace.sections;
  const query = searchText.value.trim();
  return sections.map((section) => {
    const items = section.items.filter((item) => {
      if (!query) return true;
      return productMyWorkSearchMatches(item.search_text, query);
    });
    const option = props.workspace.presentation.sort_options.find((row) => row.key === sortMode.value);
    items.sort((left, right) => {
      const leftValue = left.sort_values?.[sortMode.value];
      const rightValue = right.sort_values?.[sortMode.value];
      if (option?.kind === 'number_desc') return Number(rightValue || 0) - Number(leftValue || 0);
      if (option?.kind === 'number_asc') return Number(leftValue || 0) - Number(rightValue || 0);
      if (option?.kind === 'text_asc') return String(leftValue || '').localeCompare(String(rightValue || ''));
      return String(rightValue || '').localeCompare(String(leftValue || ''));
    });
    return { ...section, items };
  });
});

watch(
  () => props.workspace.query_scope,
  () => {
    if (dialogOpen.value) closeDialog();
    searchText.value = '';
    sortMode.value = props.workspace.presentation.default_sort;
    const first = props.workspace.sections.find((section) => section.key === 'todo') || props.workspace.sections[0];
    activeSection.value = first?.key || 'todo';
  },
  { deep: true },
);

function formatFact(fact: ProductMyWorkFact) {
  return formatProductMyWorkFact(fact, timeZone.value);
}

function itemIdentity(item: ProductMyWorkItem) {
  return productMyWorkIdentityDisplay(
    item.record.label,
    item.facts.find((fact) => fact.display_role === 'money'),
    timeZone.value,
  );
}

function primaryFacts(item: ProductMyWorkItem) {
  return partitionProductMyWorkFacts(item.facts, 1, timeZone.value).primary;
}

function supplementaryFacts(item: ProductMyWorkItem) {
  return partitionProductMyWorkFacts(item.facts, 1, timeZone.value).supplementary;
}

function confirmationSummary(item: ProductMyWorkItem) {
  const highlighted = item.facts.find((fact) => fact.display_role === 'money');
  const origin = item.target.work_item_origin;
  const step = props.inlineItem?.steps.find(row => row.id === origin?.id);
  return [item.record.label, highlighted && formatFact(highlighted), step?.name].filter(Boolean).join(' · ');
}

function primaryAction(item: ProductMyWorkItem) {
  return item.actions.find((action) => action.presentation?.tier === 'primary');
}

function secondaryActions(item: ProductMyWorkItem) {
  return item.actions
    .filter((action) => action.presentation?.tier === 'secondary')
    .slice(0, 2);
}

function overflowActions(item: ProductMyWorkItem) {
  const primary = primaryAction(item);
  const secondary = new Set(secondaryActions(item).map((action) => action.key));
  return item.actions.filter((action) => action.key !== primary?.key && !secondary.has(action.key));
}

async function openItem(item: ProductMyWorkItem) {
  const route = !props.inlineItem && (resolveProductMyWorkDetail(item)?.route
    || approvalStepRoute(approvalEntry?.value, item.target.work_item_origin));
  if (route) {
    void router.push(route);
    return;
  }
  if (busy.value || dialogOpen.value) return;
  const { model, record_id: recordId, work_item_origin: origin } = item.target;
  const history = props.inlineItem === item && !origin && ['completed', 'initiated'].includes(item.section);
  if (item.scene_key || item.target.scene_key || !model || !Number.isSafeInteger(recordId) || recordId <= 0
    || (!history && (origin?.source !== 'tier.review' || !Number.isSafeInteger(origin.id) || origin.id <= 0))) {
    feedback.value = '当前事项的详情入口不可用。';
    feedbackError.value = true;
    return;
  }
  actionTrigger = document.activeElement as HTMLElement | null;
  pendingItem.value = item;
  pendingAction.value = null;
  dialogError.value = '';
  dialogOpen.value = !props.inlineItem;
  busy.value = true;
  const ticket = actionOwner.begin('work-detail');
  const owns = () => (props.inlineItem === item || dialogOpen.value) && actionOwner.isCurrent(ticket);
  try {
    const { snapshot } = await loadModelContractV2(model, {
      recordId, viewType: 'form', renderProfile: 'readonly', workItemOrigin: origin,
    });
    if (!owns()) return;
    if (snapshot.pageInfo.model !== model || Number(snapshot.dataContract.mainData.id) !== recordId) {
      throw new Error('当前事项的详情与审批记录不一致。');
    }
    const decisions: DecisionAction[] = [];
    for (const rule of origin ? snapshot.actionContract.actionRuleList : []) {
      const method = rule.button?.name;
      const declared = matchesReviewDecision(item, rule);
      if (typeof method !== 'string' || !declared) continue;
      const reference = { model, recordId, method, actionId: rule.actionId, backendIdentity: rule.backendIdentity };
      try {
        const decision = resolveNativeRecordAction(snapshot, reference);
        decisions.push({
          key: decision.actionId, purpose: declared.purpose, label: decision.label, intent: 'execute_button',
          presentation: decision.presentation,
          params: { model, res_id: recordId, button: {
            type: 'object', name: method, action_id: decision.actionId, backend_identity: decision.backendIdentity,
          }, meta: { work_item_origin: origin } },
        });
      } catch {
        // The current contract does not grant this action on the reviewed record.
      }
    }
    const form = presentContractV2Form(createContractV2Store(snapshot), 'readonly');
    reviewDetail.value = { bridge: buildCanonicalNativeFormBridge({ ...form, actionBar: [] }), decisions };
    const collaboration = snapshot.runtimeContract.collaboration;
    const timeline = collaboration?.timeline;
    if (props.inlineItem && collaboration?.attachments?.enabled && collaboration.attachments.download?.enabled
      && timeline?.enabled && timeline.scopes.includes('attachments')) {
      try {
        let anchor: string | undefined;
        let offset = 0;
        while (owns()) {
          const result = await fetchChatterTimeline({ intent: timeline.intent, model, res_id: recordId,
            limit: timeline.page_size, offset, attachment_page_anchor: anchor, scope: 'attachments',
            include_audit: timeline.include_audit });
          if (!owns()) return;
          for (const row of result.items) {
            if (row.attachment && canDownloadAttachment(row.attachment)) attachments.value.push(row.attachment);
          }
          const paging = result.paging;
          if (!paging?.has_more) break;
          if (paging.next_attachment_page_anchor && paging.next_attachment_page_anchor !== anchor) {
            anchor = paging.next_attachment_page_anchor;
          } else if (paging.next_offset && paging.next_offset > offset) offset = paging.next_offset;
          else throw new Error();
        }
      } catch {
        if (owns()) fileError.value = '附件未能完整加载，请刷新重试。';
      }
    }
  } catch (error) {
    if (owns()) dialogError.value = error instanceof Error ? error.message : '当前事项的详情不可用。';
  } finally {
    if (owns()) busy.value = false;
  }
}

watch(() => props.inlineItem, item => {
  if (!item) return;
  closeDialog();
  actionOwner.invalidate();
  reviewDetail.value = undefined;
  attachments.value = [];
  fileError.value = '';
  busy.value = false;
  void openItem(item);
}, { immediate: true });

async function beginAction(item: ProductMyWorkItem, action: ProductMyWorkAction) {
  if (busy.value) return;
  if (dialogOpen.value) {
    if (!reviewDetail.value || pendingItem.value?.key !== item.key) return;
    closeDialog();
  }
  actionTrigger = document.activeElement as HTMLElement | null;
  pendingItem.value = item;
  pendingAction.value = action;
  reason.value = '';
  dialogError.value = '';
  preparedAction.value = undefined;
  dialogOpen.value = true;
  const ticket = actionOwner.begin('work-action');
  const owns = () => dialogOpen.value && actionOwner.isCurrent(ticket);
  ownsAction = owns;
  busy.value = true;
  try {
    const prepared = await prepareProductMyWorkAction(item, action, owns, session.routeAuthority);
    if (!prepared || !owns()) return;
    preparedAction.value = prepared;
    await nextTick();
    if (owns() && prepared.requiresReason) reasonRef.value?.focus();
  } catch (error) {
    if (owns()) dialogError.value = error instanceof Error ? error.message : '当前操作不可用';
  } finally {
    if (owns()) busy.value = false;
  }
}

function closeDialog() {
  if (!dialogOpen.value) return;
  actionOwner.invalidate();
  dialogOpen.value = false;
  busy.value = false;
  submitting.value = false;
  preparedAction.value = undefined;
  if (!props.inlineItem) reviewDetail.value = undefined;
  actionTrigger?.focus();
  actionTrigger = null;
}

async function confirmAction() {
  const item = pendingItem.value;
  const action = pendingAction.value;
  const prepared = preparedAction.value;
  const owns = ownsAction;
  if (!item || !action || !prepared || !owns?.() || busy.value) return;
  const inputReason = reason.value.trim();
  if (prepared.requiresReason && !inputReason) {
    dialogError.value = `请填写${prepared.reasonPresentation?.label || action.reason_label || '操作原因'}。`;
    reasonRef.value?.focus();
    return;
  }
  busy.value = true;
  submitting.value = true;
  dialogError.value = '';
  try {
    const outcome = await prepared.execute(inputReason);
    if (!owns() || !outcome) return;
    if (outcome.value?.success === false) throw new Error(outcome.value.message || '操作失败');
    void refreshCount?.();
    feedback.value = outcome.value?.message || `${item.record.label}已${action.label}。`;
    feedbackError.value = false;
    const route = router.currentRoute.value.fullPath;
    const epoch = currentContextEpoch();
    const stillOnPage = () => route === router.currentRoute.value.fullPath && isCurrentContextEpoch(epoch);
    closeDialog();
    if (props.inlineItem) emit('refresh');
    await executeProjectionRefresh({
      policy: prepared.refreshPolicy, ownsOperation: stillOnPage,
      refreshScene: () => { if (!props.inlineItem) emit('refresh'); }, refreshSession: () => session.loadAppInit(),
    }).catch(() => {
      if (!stillOnPage()) return;
      feedback.value = '操作已完成，工作事项刷新失败。';
      feedbackError.value = true;
    });
  } catch (error) {
    if (!owns()) return;
    dialogError.value = error instanceof Error ? error.message : '操作失败，请稍后重试。';
    feedback.value = dialogError.value;
    feedbackError.value = true;
    if (props.inlineItem) {
      closeDialog();
      void refreshCount?.();
      emit('refresh', dialogError.value);
    }
    // A retry must confirm the currently delivered rule again.
    preparedAction.value = undefined;
  } finally {
    if (owns()) {
      busy.value = false;
      submitting.value = false;
    }
  }
}

</script>

<style scoped>
.files { display: flex; flex-wrap: wrap; }
.review-actions { position: sticky; bottom: 0; background: var(--sc-app-panel); padding: 14px; z-index: var(--sc-component-overlay-local-action-z-index); }
@media (max-width: 760px) {
  .review-actions { position: fixed; inset: auto 0 0; padding-bottom: calc(14px + env(safe-area-inset-bottom)); box-shadow: var(--sc-app-shadow-md); }
}

.product-work__counts { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; }
.product-work__filters { display: grid; grid-template-columns: minmax(240px, 1fr) minmax(180px, auto) auto; gap: 12px; align-items: end; padding: var(--sc-product-space-2); border: 0; border-radius: var(--sc-product-radius-panel); background: var(--sc-app-subtle-bg); }
.product-work__filters label { display: grid; gap: 6px; color: var(--sc-app-text-secondary); font-size: var(--sc-product-text-sm); }
.product-work__filters :deep(.sc-input), .product-work__filters :deep(.sc-select) { width: 100%; min-height: var(--sc-product-control-height); }
.work-section { display: grid; gap: 10px; }
.work-section h2 { margin: 0; font-size: 20px; }
.work-section h2 span { color: var(--sc-app-text-secondary); font-weight: 500; }
.work-card { min-width: 0; }
.work-card__main { display: grid; grid-template-columns: minmax(0, 1fr) minmax(120px, max-content); grid-template-areas: 'identity identity' 'title summary' 'disclosure disclosure'; align-items: center; min-width: 0; flex: 1; gap: 3px 16px; }
.work-card__identity { grid-area: identity; display: flex; gap: 8px; align-items: center; }
.business-type, .status-badge { display: inline-flex; padding: 3px 8px; border-radius: var(--sc-component-tag-radius); background: var(--sc-app-info-bg); color: var(--sc-app-info-text); font-size: var(--sc-product-text-sm); }
.business-type { white-space: nowrap; }
.status-badge { background: var(--sc-app-subtle-bg); color: var(--sc-app-text-primary); }
.work-card h3 { grid-area: title; min-width: 0; margin: 2px 0; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; white-space: normal; }
.work-card :deep(.work-card__body) { grid-template-columns: minmax(0, 1fr) auto; align-items: end; }
.work-card dl { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 20px; margin: 0; }
.work-card dl.work-card__summary { grid-area: summary; grid-template-columns: minmax(0, 1fr); }
.work-card dl div { min-width: 0; }
.work-card dt { color: var(--sc-app-text-secondary); font-size: var(--sc-product-text-sm); }
.work-card dd { margin: 3px 0 0; overflow-wrap: anywhere; }
.work-card__disclosure { grid-area: disclosure; margin-top: 0; }
.work-card__supplementary { padding-top: 8px; border-top: 1px solid var(--sc-app-border); }
.work-card__full-identity { grid-column: 1 / -1; }
.work-card__full-identity dd { white-space: normal; }
.work-card__actions { display: flex; max-width: 100%; flex-wrap: wrap; align-self: end; justify-self: end; gap: 8px; }
.more-actions { position: relative; }
.more-actions summary { cursor: pointer; min-height: var(--sc-product-control-height); display: inline-flex; align-items: center; padding: 0 12px; border: 1px solid var(--sc-app-border); border-radius: var(--sc-product-radius-control); }
.more-actions[open] { display: grid; gap: 8px; }
.empty { padding: var(--sc-product-space-3); border: 1px dashed var(--sc-app-border); border-radius: var(--sc-product-radius-panel); color: var(--sc-app-text-secondary); }
.feedback { margin: 0; padding: 10px 12px; border-radius: var(--sc-product-radius-control); background: var(--sc-app-success-bg); color: var(--sc-app-success-text); }
.feedback.error { background: var(--sc-app-danger-bg); color: var(--sc-app-danger-text); }
:deep(.intent-dialog) { width: min(480px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); overflow: auto; }
:deep(.intent-dialog label) { display: grid; gap: 6px; }
:deep(.intent-dialog .sc-textarea) { width: 100%; box-sizing: border-box; }
.dialog-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
@media (min-width: 641px) and (max-width: 1200px) {
  .work-card :deep(.work-card__body) { gap: 12px 16px; }
}
@media (max-width: 640px) {

  .product-work__counts { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .product-work__filters { grid-template-columns: 1fr; padding: 12px; --sc-component-input-form-height: 44px; }
  .work-card__main { grid-template-columns: minmax(0, 1fr); grid-template-areas: 'identity' 'title' 'summary' 'disclosure'; gap: 8px; }
  .work-card h3 { display: -webkit-box; margin: 9px 0 12px; overflow: hidden; font-size: 17px; line-height: 1.3; white-space: normal; overflow-wrap: anywhere; -webkit-box-orient: vertical; -webkit-line-clamp: 4; }
  .work-card dl { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; }
  .work-card :deep(.work-card__body) { grid-template-columns: minmax(0, 1fr); }
  .work-card dt { font-size: 11px; }
  .work-card dd { font-size: 13px; }
  .work-card__actions { justify-self: start; }
}
</style>
