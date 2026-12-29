<template>
  <ScPage class="approvals" :aria-busy="busy" data-semantic-component="ApprovalView">
    <ProductPageHeader
      v-if="workspace && page.sectionEnabled('hero', true)" :title="workspace.presentation.title"
      :subtitle="workspace.presentation.description" presentation-mode="dashboard" render-profile="readonly">
      <template #actions><ScButton variant="secondary" :disabled="busy" @click="refresh()">刷新</ScButton></template>
    </ProductPageHeader>
    <StatusPanel
      v-if="linkError" variant="error" title="无法定位审批事项" :message="linkError"
      retry-label="返回审批清单" :on-retry="() => router.replace({ path: route.path })" />
    <StatusPanel v-else-if="error" variant="error" title="审批加载失败" :message="error" :on-retry="refresh" />
    <StatusPanel v-else-if="!workspace" variant="info" title="正在读取审批事项" busy />
    <div v-else class="split" :class="{ focused }">
      <aside>
        <nav>
          <ScButton
            v-for="tab in workspace.sections" :key="tab.key"
            :variant="tab.key === workspace.section ? 'primary' : 'ghost'"
            :aria-pressed="tab.key === workspace.section" @click="filter(tab.key)">
            {{ tab.label }} {{ workspace.counts[tab.key] }}
          </ScButton>
        </nav>
        <form @submit.prevent="filter()">
          <ScInput
            v-model="query.search" type="search" :placeholder="workspace.presentation.search_placeholder"
            :aria-label="workspace.presentation.search_label" />
          <div class="pair">
            <ScSelect v-model="query.business_type" aria-label="业务类型" :options="options(workspace.facets.business_type, '全部业务')" />
            <ScSelect v-model="query.project" aria-label="项目" :options="options(workspace.facets.project, '全部项目')" />
          </div>
          <div class="pair">
            <ScInput v-model="query.since" type="date" aria-label="提交开始日期" />
            <ScInput v-model="query.until" type="date" aria-label="提交截至日期" />
          </div>
          <div class="pair">
            <ScButton type="button" variant="ghost" @click="reset">清空筛选</ScButton>
            <ScButton type="submit" variant="secondary">查询</ScButton>
          </div>
        </form>
        <p v-if="notice && !current" role="status">{{ notice }}</p>
        <div ref="list" class="queue">
          <ScEmptyState v-if="!items.length" title="当前范围没有符合条件的审批" />
          <ScButton
            v-for="item in items" :key="approvalSelectionKey(item)" type="button" class="entry" appearance="structured-content" variant="ghost"
            :data-review-step="item.target.work_item_origin?.id" :data-record-id="item.target.record_id" :data-model="item.target.model"
            :disabled="busy" :aria-current="approvalSelectionKey(item) === chosen" @click="select(item)">
            <span class="entry-copy" :class="{ selected: approvalSelectionKey(item) === chosen }">
              <span>{{ item.business_type }} · {{ date(item.submitted) }}</span>
              <strong>{{ item.record.label }}</strong>
              <small>{{ item.applicant }} · {{ item.state.label }}</small>
              <b v-for="fact in item.facts.filter(f => f.money)" :key="fact.key">{{ display(fact) }}</b>
            </span>
          </ScButton>
        </div>
        <nav v-if="workspace.total > workspace.page_size">
          <ScButton variant="ghost" :disabled="workspace.page <= 1 || busy" @click="turn(-1)">上一页</ScButton>
          {{ workspace.page }} / {{ Math.ceil(workspace.total / workspace.page_size) }}
          <ScButton variant="ghost" :disabled="workspace.page * workspace.page_size >= workspace.total || busy" @click="turn(1)">下一页</ScButton>
        </nav>
      </aside>
      <article
        v-if="current" ref="detail" :data-review-step="current.target.work_item_origin?.id"
        :data-record-id="current.target.record_id" :data-model="current.target.model">
        <ScButton class="back" variant="ghost" @click="focused = false">‹ 返回清单</ScButton>
        <p v-if="notice" role="status">{{ notice }}</p>
        <header><h2>{{ current.record.label }}</h2><b>{{ current.state.label }}</b></header>
        <p>{{ current.business_type }} · {{ current.applicant }} · {{ date(current.submitted) }}</p>
        <p v-if="current.business_state && current.business_state !== current.state.label">原单当前状态 · {{ current.business_state }}</p>
        <dl v-if="current.facts.length">
          <div v-for="fact in current.facts" :key="fact.key">
            <dt>{{ fact.label }}</dt><dd>{{ display(fact) }}</dd>
          </div>
        </dl>
        <p v-if="!current.target.work_item_origin">摘要和附件按原单当前内容展示，审批意见按本轮记录展示。</p>
        <h3>本轮审批进度</h3>
        <ol>
          <li v-for="step in current.steps" :key="step.id">
            <header><strong>{{ step.name }}</strong><b>{{ step.label }}</b></header>
            <small>{{ step.actor }} {{ date(step.at) }}</small>
            <p v-if="step.comment">{{ step.comment }}</p>
          </li>
        </ol>
        <MyWorkApprovalWorkspace
          v-if="!busy && !replacingLink && (current.target.work_item_origin || current.section !== 'todo')" :key="approvalSelectionKey(current)"
          :inline-item="current" :workspace="workspace" @refresh="afterDecision" />
      </article>
    </div>
  </ScPage>
</template>

<script setup lang="ts">
import { computed, inject, nextTick, ref, watch } from 'vue';
import { usePageContract } from '../app/pageContract';
import { useRoute, useRouter } from 'vue-router';
import { fetchApprovals, type ApprovalItem, type ApprovalQuery, type ApprovalWorkspace, type ProductMyWorkFact } from '../api/myWork';
import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { approvalSelectionKey, formatProductMyWorkFact, readApprovalFocus, resolveApprovalSelection } from '../app/presentation/productMyWorkPresentation';
import { useRuntimeTimeZone } from '../app/runtimeTimeZone';
import { useSessionStore } from '../stores/session';
import MyWorkApprovalWorkspace from '../components/business/MyWorkApprovalWorkspace.vue';
import ProductPageHeader from '../components/product-page-header/ProductPageHeader.vue';
import StatusPanel from '../components/StatusPanel.vue';
import ScPage from '../components/design-system/ScPage.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScEmptyState from '../components/design-system/ScEmptyState.vue';
import ScSelect from '../components/design-system/ScSelect.vue';
import ScInput from '../components/design-system/ScInput.vue';

const page = usePageContract('my_work');
const session = useSessionStore();
const route = useRoute();
const router = useRouter();
const refreshCount = inject<() => Promise<void>>('refreshApprovalCount');
const linkError = ref('');
const zone = useRuntimeTimeZone();
const workspace = ref<ApprovalWorkspace>();
const emptyFilters = () => ({ search: '', project: '', business_type: '', since: '', until: '' });
const query = ref(emptyFilters());
let applied: ApprovalQuery = {};
const list = ref<HTMLElement>();
const detail = ref<HTMLElement>();
const chosen = ref('');
const busy = ref(false);
const focused = ref(false);
const error = ref('');
const notice = ref('');
let request = 0;
const items = computed(() => (workspace.value?.sections.find(s => s.key === workspace.value?.section)?.items || []) as ApprovalItem[]);
const current = computed(() => items.value.find(item => approvalSelectionKey(item) === chosen.value));
const display = (fact: ProductMyWorkFact) => formatProductMyWorkFact(fact, zone.value);
const date = (value: string) => value ? display({ key: 'time', label: '', value, display_role: 'datetime' }) : '';
const options = (labels: string[], all: string) => [{ value: '', label: all }, ...labels.map(label => ({ value: label, label }))];

// The inline contract captures fullPath. Mount it only after step navigation settles.
const replacingLink = ref('');
function syncLink(step?: number) {
  if (route.query.work_item_id === undefined || String(step) === route.query.work_item_id) return;
  const next = { ...route.query };
  delete next.work_item_source;
  if (step) next.work_item_id = String(step);
  else delete next.work_item_id;
  const target = { path: route.path, query: next, hash: route.hash };
  const path = router.resolve(target).fullPath;
  replacingLink.value = path;
  void router.replace(target).finally(() => {
    if (replacingLink.value === path) replacingLink.value = '';
  });
}

function select(item: ApprovalItem) {
  syncLink(item.target.work_item_origin?.id);
  delete applied.focus_step;
  chosen.value = approvalSelectionKey(item);
  focused.value = true;
  notice.value = '';
  if (detail.value) detail.value.scrollTop = 0;
  void nextTick(() => detail.value?.scrollIntoView({ block: 'nearest' }));
}

function refresh() {
  void refreshCount?.();
  return load();
}

async function load() {
  const ticket = ++request;
  const epoch = currentContextEpoch();
  const index = items.value.findIndex(item => approvalSelectionKey(item) === chosen.value);
  const position = list.value?.scrollTop || 0;
  busy.value = true;
  error.value = '';
  try {
    const result = await fetchApprovals({ ...applied });
    if (request !== ticket || !isCurrentContextEpoch(epoch)) return;
    workspace.value = result;
    const selected = resolveApprovalSelection(items.value, chosen.value, index, applied, result.outcome?.step_id);
    if (selected && applied.focus_step) select(selected);
    else if (!selected && (applied.focus_step || (chosen.value && (!applied.result_step || result.outcome?.step_id !== applied.result_step)))) {
      // Keep the old identity as a guard against auto-selecting on the next refresh.
      notice.value = '该步骤已处理或当前不可办理，请从清单选择其他事项。';
      focused.value = false;
    } else {
      chosen.value = selected ? approvalSelectionKey(selected) : '';
      if (applied.result_step) syncLink(selected?.target.work_item_origin?.id);
    }
    delete applied.result_step;
    applied.page = result.page;
    applied.section = result.section;
    if (!chosen.value) focused.value = false;
    await nextTick();
    if (list.value) list.value.scrollTop = position;
  } catch (e) {
    if (request === ticket && isCurrentContextEpoch(epoch)) error.value = e instanceof Error ? e.message : '审批读取失败';
  } finally {
    if (request === ticket) busy.value = false;
  }
}
function filter(section = applied.section) {
  applied = { ...query.value, section, page: 1 };
  turn(0);
}
function reset() {
  query.value = emptyFilters();
  filter();
}
function turn(delta: number) {
  if (delta) delete applied.focus_step;
  if (!applied.focus_step) syncLink();
  applied.page = (applied.page || 1) + delta;
  chosen.value = '';
  notice.value = '';
  if (list.value) list.value.scrollTop = 0;
  void load();
}
async function afterDecision(failure?: string) {
  const previous = current.value;
  applied.result_step = previous?.target.work_item_origin?.id;
  const sequence = request + 1;
  await load();
  if (sequence === request && previous && !error.value) {
    if (detail.value) detail.value.scrollTop = 0;
    const outcome = workspace.value?.outcome;
    const result = outcome?.step_id === previous.target.work_item_origin?.id ? outcome : undefined;
    notice.value = previous.record.label + ' · ' + (result
      ? [...new Set([result.decision, result.flow, result.business].filter(Boolean))].join(' · ')
      : failure || '未能回读本人决策，请核对审批记录。');
  }
}
watch([() => session.token, () => session.recordContext?.company_id, () => session.recordContext?.selected?.id,
  () => session.roleSurface?.role_code, () => route.name, () => route.query.work_item_id, () => route.query.work_item_source],
(now, before) => {
  if (route.name !== 'scene-my-approval') {
    ++request;
    return;
  }
  if (replacingLink.value === route.fullPath && now.slice(0, 5).every((value, i) => value === before[i])) return;
  ++request;
  workspace.value = undefined;
  applied = {};
  focused.value = false;
  linkError.value = '';
  error.value = '';
  try {
    applied.focus_step = readApprovalFocus(route.query.work_item_id, route.query.work_item_source);
  } catch (e) {
    linkError.value = e instanceof Error ? e.message : '审批步骤链接无效。';
    return;
  }
  query.value = emptyFilters();
  if (session.token) turn(0);
}, { immediate: true });
</script>

<style scoped>
.approvals { display: grid; gap: 16px; }
.split { display: grid; grid-template-columns: minmax(320px, 35%) minmax(0, 1fr); gap: 18px; align-items: start; }
aside, article { min-width: 0; padding: 18px; border-radius: var(--sc-product-radius-panel); background: var(--sc-app-panel); border: 1px solid var(--sc-app-border); }
aside, form, .queue { display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); }
nav, header { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.pair, dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.queue { max-height: 48dvh; overflow: auto; }
.entry :deep(.sc-btn__content) { display: grid; gap: 6px; white-space: normal; }
.entry { display: grid; height: auto; min-width: 0; }
.entry-copy { display: grid; gap: 6px; text-align: left; border: 1px solid transparent; border-radius: 10px; padding: 15px; color: inherit; background: var(--sc-app-subtle-bg); cursor: pointer; font: inherit; }
.entry-copy:hover, .entry-copy.selected { border-color: var(--sc-app-selected-border); background: var(--sc-app-selected-bg); }
.entry strong, article { overflow-wrap: anywhere; }
small, dt, .entry-copy > span, p { color: var(--sc-app-text-secondary); }
b { color: var(--sc-app-primary); }
article { max-height: 74dvh; overflow: auto; }
h2, dd, p { margin: 6px 0; }
dl { background: var(--sc-app-subtle-bg); padding: 18px; border-radius: 12px; gap: 18px; }
dd, li p { white-space: pre-wrap; }
ol { padding-left: 24px; }
li { padding: 10px; border-bottom: 1px solid var(--sc-app-border); }
.back { display: none; }
@media (max-width: 760px) {
  .split { display: block; }
  .focused aside, .split:not(.focused) article { display: none; }
  .back { display: inline-flex; }
  article { max-height: none; padding-bottom: 96px; }
  dl { grid-template-columns: 1fr; }
}
</style>
