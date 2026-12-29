<template>
  <ScPage
    class="my-work-page sc-product-workspace-stack"
    data-product-page-mode="dashboard"
    data-semantic-component="MyWorkView"
    :data-state="loading ? 'loading' : errorMessage ? 'error' : workspace ? 'ready' : 'empty'"
    :aria-busy="loading || undefined"
    data-my-work-renderer="product-workspace"
    :data-hero-enabled="pageSectionEnabled('hero', true)"
    :data-retry-panel-open-default="pageSectionOpenDefault('retry_panel', false)"
    :content-layout="myWorkContentLayoutMode"
    :style="pageSectionStyle('hero')"
  >
    <ProductPageHeader :title="pageTitle" :subtitle="workspace?.presentation.description || pageSubtitle" presentation-mode="dashboard" render-profile="readonly">
      <template #actions>
        <ScButton v-if="approvalEntry" variant="primary" size="small" @click="router.push(approvalEntry.route)">
          {{ approvalEntry.title }} {{ approvalEntry.count }}
        </ScButton>
        <ScButton variant="secondary" size="small" :disabled="loading" @click="load">刷新</ScButton></template>
    </ProductPageHeader>
    <DashboardPattern>
      <StatusPanel v-if="loading" title="正在加载工作事项" message="正在读取当前账号可处理的业务事项。" variant="info" busy />
      <StatusPanel
        v-else-if="errorMessage && pageSectionEnabled('retry_panel', true) && pageSectionTagIs('retry_panel', 'details')"
        title="工作事项加载失败"
        :message="errorMessage"
        variant="error"
        :on-retry="load"
        :style="pageSectionStyle('retry_panel')"
      />
      <MyWorkApprovalWorkspace
        v-else-if="workspace
          && pageSectionEnabled('hero', true)
          && pageSectionTagIs('hero', 'header')
          && (
            (pageSectionEnabled('todo_focus', true) && pageSectionTagIs('todo_focus', 'section'))
            || (pageSectionEnabled('list_main', true) && pageSectionTagIs('list_main', 'section'))
          )"
        :workspace="workspace"
        :style="[pageSectionStyle('todo_focus'), pageSectionStyle('list_main')]"
        @refresh="load"
      />
      <StatusPanel
        v-else
        title="当前没有工作事项"
        message="当前账号与业务范围内没有需要处理的事项。"
        variant="info"
        :on-retry="load"
        retry-label="刷新"
      />
    </DashboardPattern>
  </ScPage>
</template>

<script setup lang="ts">
import { computed, inject, onActivated, onDeactivated, ref, watch, type Ref } from 'vue';
import { useRouter } from 'vue-router';
import { fetchMyWorkSummary, type ApprovalEntry, type ProductMyWorkWorkspace } from '../api/myWork';
import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { usePageContract } from '../app/pageContract';
import { usePageIdentityRuntime } from '../app/pageIdentityRuntime';
import MyWorkApprovalWorkspace from '../components/business/MyWorkApprovalWorkspace.vue';
import StatusPanel from '../components/StatusPanel.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScPage from '../components/design-system/ScPage.vue';
import DashboardPattern from '../components/product-page-patterns/DashboardPattern.vue';
import ProductPageHeader from '../components/product-page-header/ProductPageHeader.vue';
import { contractContentLayoutMode, resolveContentLayoutMode } from '../components/design-system/pageWidth';
import { useSessionStore } from '../stores/session';

const router = useRouter();
const approvalEntry = inject<Ref<ApprovalEntry | undefined>>('approvalEntry');
const session = useSessionStore();
const { title: pageTitle, subtitle: pageSubtitle } = usePageIdentityRuntime();
const pageContract = usePageContract('my_work');
const pageSectionEnabled = pageContract.sectionEnabled;
const pageSectionOpenDefault = pageContract.sectionOpenDefault;
const pageSectionTagIs = pageContract.sectionTagIs;
const pageSectionStyle = pageContract.sectionStyle;
const workspace = ref<ProductMyWorkWorkspace | null>(null);
const myWorkContentLayoutMode = computed(() => resolveContentLayoutMode({
  contractContentLayout: contractContentLayoutMode(workspace.value),
  pageKind: 'workbench',
}));
const loading = ref(false);
const errorMessage = ref('');
let requestSequence = 0;
let returning = false;
onDeactivated(() => { returning = true; });
onActivated(() => {
  if (returning && session.token) void load();
  returning = false;
});

async function load() {
  const sequence = ++requestSequence;
  const epoch = currentContextEpoch();
  if (!session.token) {
    workspace.value = null;
    loading.value = false;
    errorMessage.value = '';
    return;
  }
  loading.value = true;
  errorMessage.value = '';
  workspace.value = null;
  try {
    const result = await fetchMyWorkSummary(undefined, undefined, {
      page: 1,
      sortBy: 'write_date',
      sortDir: 'desc',
    });
    if (sequence !== requestSequence || !isCurrentContextEpoch(epoch) || !session.token) return;
    workspace.value = result.product_workspace || null;
  } catch {
    if (sequence !== requestSequence || !isCurrentContextEpoch(epoch) || !session.token) return;
    errorMessage.value = '当前无法读取工作事项，请检查网络后重试。';
  } finally {
    if (sequence === requestSequence && isCurrentContextEpoch(epoch)) loading.value = false;
  }
}

watch(
  [
    () => session.token,
    () => session.recordContext?.company_id,
    () => session.recordContext?.selected?.id,
    () => session.roleSurface?.role_code,
  ],
  () => { void load(); },
  { immediate: true },
);
</script>

<style scoped>
.my-work-page {
  display: grid;
  gap: var(--sc-product-space-3);
}
</style>
