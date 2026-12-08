<template>
  <section
    v-if="loading && !bootstrap"
    data-product-page-mode="contract"
    data-state="loading"
    aria-busy="true"
  >
    <ProductFormLoadingSkeleton loading-label="正在载入业务页面" />
  </section>
  <section v-else-if="errorMessage" class="contract-page-route__error" data-state="error">
    <ScErrorState title="业务页面加载失败" :description="errorMessage">
      <template #actions>
        <ScButton @click="reload">重新加载页面</ScButton>
      </template>
    </ScErrorState>
  </section>
  <ActionViewShell v-else-if="bootstrap?.renderKind === 'collection'" />
  <ContractFormPage v-else-if="bootstrap?.renderKind === 'form'" />
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import ActionViewShell from '../views/ActionViewShell.vue';
import ContractFormPage from './ContractFormPage.vue';
import ProductFormLoadingSkeleton from '../components/product-record/ProductFormLoadingSkeleton.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScErrorState from '../components/design-system/ScErrorState.vue';
import { loadSceneContractV2 } from '../app/contracts/v2/client';
import {
  providePageContractBootstrap,
  resolvePageContractRenderKind,
  resolveScenePageKey,
  sceneContractActionIdentity,
  type PageContractBootstrap,
} from '../app/contracts/v2/pageEntry';
import { contractGapError } from '../app/contract/contractGap';

const route = useRoute();
const bootstrap = shallowRef<PageContractBootstrap | null>(null);
const loading = ref(false);
const errorMessage = ref('');
let generation = 0;

providePageContractBootstrap(bootstrap);

const sceneKey = computed(() => resolveScenePageKey(route.params.sceneKey));

function queryText(key: string): string {
  const raw = route.query[key];
  return String(Array.isArray(raw) ? raw[0] ?? '' : raw ?? '').trim();
}

function errorText(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return String(error || '业务页面加载失败');
}

async function loadPageContract(): Promise<void> {
  const currentGeneration = ++generation;
  bootstrap.value = null;
  loading.value = true;
  errorMessage.value = '';
  try {
    if (!sceneKey.value) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'route.params.sceneKey',
        requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
      }, '产品页面缺少已生效的场景身份');
    }
    const result = await loadSceneContractV2(sceneKey.value, {
      recordId: Number(queryText('record_id') || 0) || undefined,
      renderProfile: (queryText('render_profile') || undefined) as 'create' | 'edit' | 'readonly' | undefined,
      contextRaw: queryText('context_raw') || undefined,
      previewToken: queryText('preview_token') || undefined,
      previewRoleKey: queryText('preview_role_key') || undefined,
    });
    if (currentGeneration !== generation) return;
    const viewType = String(result.snapshot.pageInfo.viewType || '').trim().toLowerCase();
    const renderKind = resolvePageContractRenderKind(viewType);
    if (!renderKind) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: `pageInfo.viewType:${viewType || '<empty>'}`,
        requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
      }, `页面契约声明了未支持的渲染类型：${viewType || '<empty>'}`);
    }
    const identity = sceneContractActionIdentity(result.snapshot);
    bootstrap.value = {
      sceneKey: sceneKey.value,
      actionId: identity.actionId,
      menuId: identity.menuId,
      model: identity.model || queryText('model'),
      recordId: Number(queryText('record_id') || 0) || null,
      viewType,
      renderKind,
      store: result.store,
      snapshot: result.snapshot,
      traceId: String(result.traceId || '').trim(),
    };
  } catch (error) {
    if (currentGeneration !== generation) return;
    errorMessage.value = errorText(error);
  } finally {
    if (currentGeneration === generation) loading.value = false;
  }
}

function reload(): void {
  void loadPageContract();
}

watch(
  () => route.fullPath,
  () => { void loadPageContract(); },
  { immediate: true },
);
</script>

<style scoped>
.contract-page-route__error {
  max-width: 640px;
}
</style>
