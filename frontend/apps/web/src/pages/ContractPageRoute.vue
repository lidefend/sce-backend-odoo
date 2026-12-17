<template>
  <section
    v-if="(loading && !bootstrap) || (routeContextNavigationPending && bootstrap?.renderKind === 'collection')"
    data-product-page-mode="contract"
    data-state="loading"
    aria-busy="true"
  >
    <ProductFormLoadingSkeleton loading-label="正在载入业务页面" />
  </section>
  <StatusPanel
    v-else-if="routeError"
    variant="error"
    title="业务页面加载失败"
    :message="routeError.contractDefect ? routeError.message : undefined"
    :error-code="routeError.code"
    :trace-id="routeError.traceId"
    :reason-code="routeError.reasonCode"
    :error-category="routeError.errorCategory"
    :error-details="routeError.details"
    :retryable="routeError.retryable"
    :contract-defect="routeError.contractDefect"
    :on-retry="reload"
  />
  <ActionView v-else-if="bootstrap?.renderKind === 'collection'" :key="rendererIdentity" />
  <ContractFormPage v-else-if="bootstrap?.renderKind === 'form'" :key="rendererIdentity" />
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useSessionStore } from '../stores/session';
import { resolveActivityRouteKey } from '../app/activityPageCacheIdentity';
import { currentContextEpoch, isCurrentContextEpoch, onContextEpochChange } from '../app/contextEpoch';
import { routeContextNavigationPending } from '../app/routeContextNavigation';
import ProductFormLoadingSkeleton from '../components/product-record/ProductFormLoadingSkeleton.vue';
import StatusPanel from '../components/StatusPanel.vue';
import { buildStatusError, type StatusError } from '../composables/useStatus';
import { loadSceneContractV2 } from '../app/contracts/v2/client';
import { sceneNavigationOptions, takeSceneNavigationRead } from '../app/contracts/v2/pageNavigationRead';
import { pageRendererLoaders } from '../app/contracts/v2/pageRenderers';
import { markCreateTiming } from '../app/performance/startupTiming';
import { prepareSceneCreateDefaults } from './contractForm/prepareSceneCreateDefaults';
import {
  providePageContractBootstrap,
  resolveScenePageView,
  resolveScenePageKey,
  sceneContractActionIdentity,
  type PageContractBootstrap,
} from '../app/contracts/v2/pageEntry';

const ActionView = defineAsyncComponent(pageRendererLoaders.collection);
const ContractFormPage = defineAsyncComponent(pageRendererLoaders.form);

const route = useRoute();
const session = useSessionStore();
const activityKey = computed(() => resolveActivityRouteKey({
  routeName: route.name,
  params: route.params,
  query: route.query,
  selectedRecordId: session.recordContext?.selected?.id,
}));
const ownActivityKey = activityKey.value;
const contextEpoch = ref(currentContextEpoch());
const releaseEpochListener = onContextEpochChange(() => { contextEpoch.value = currentContextEpoch(); });
const bootstrap = shallowRef<PageContractBootstrap | null>(null);
const loading = ref(false);
const routeError = shallowRef<StatusError | null>(null);
const ownSceneKey = resolveScenePageKey(route.params.sceneKey);
const loadedIdentity = ref('');
let reusable = false;
let generation = 0;
let pending: { key: string; promise: Promise<PageContractBootstrap | null> } | null = null;

const rendererIdentity = computed(() => {
  const current = bootstrap.value;
  return current ? JSON.stringify([current.sceneKey, current.actionId, current.menuId, current.model]) : '';
});

const pageIdentity = computed(() => {
  if (routeContextNavigationPending.value || !session.isReady || route.name !== 'page' || resolveScenePageKey(route.params.sceneKey) !== ownSceneKey
    || activityKey.value !== ownActivityKey) {
    return null;
  }
  const options = sceneNavigationOptions(route.query, ownSceneKey);
  return {
    sceneKey: ownSceneKey,
    options,
    key: JSON.stringify([ownSceneKey, options, contextEpoch.value]),
  };
});

function loadPageContract(revalidate = true): Promise<PageContractBootstrap | null> {
  const identity = pageIdentity.value;
  if (!identity) return Promise.resolve(null);
  if (pending?.key === identity.key) return pending.promise;
  if (!revalidate && reusable && loadedIdentity.value === identity.key && bootstrap.value) {
    return Promise.resolve(bootstrap.value);
  }

  const currentGeneration = ++generation;
  const requestEpoch = currentContextEpoch();
  const requestOwnsPage = () => currentGeneration === generation
    && pageIdentity.value?.key === identity.key
    && isCurrentContextEpoch(requestEpoch);

  routeError.value = null;
  if (identity.key !== loadedIdentity.value) {
    loadedIdentity.value = '';
    reusable = false;
    bootstrap.value = null;
  }
  loading.value = true;

  const read = takeSceneNavigationRead(route.meta)
    ?? loadSceneContractV2(identity.sceneKey, identity.options);
  const promise = read.then(async (result) => {
    if (!requestOwnsPage()) return null;
    const requestedViewType = identity.options.viewType || '';
    const { viewType, renderKind } = resolveScenePageView(result.snapshot, requestedViewType);
    const actionIdentity = sceneContractActionIdentity(result.snapshot);
    const takeCreateDefaultsRead = renderKind === 'form' && !result.snapshot.createInitialization
      && !bootstrap.value && !identity.options.recordId
      && !identity.options.previewToken && !identity.options.previewRoleKey && !route.query.config_mode
      ? prepareSceneCreateDefaults(result.store) : undefined;
    const initializing = renderKind === 'form' && Boolean(result.snapshot.createInitialization);
    if (initializing) markCreateTiming('renderer_loading');
    await pageRendererLoaders[renderKind]();
    if (!requestOwnsPage()) return null;
    if (initializing) markCreateTiming('renderer_loaded');
    const resolved: PageContractBootstrap = {
      activityKey: ownActivityKey,
      sceneKey: identity.sceneKey,
      actionId: actionIdentity.actionId,
      menuId: actionIdentity.menuId,
      model: actionIdentity.model,
      recordId: identity.options.recordId || null,
      viewType,
      requestedViewType,
      renderKind,
      store: result.store,
      snapshot: result.snapshot,
      traceId: String(result.traceId || '').trim(),
      takeCreateDefaultsRead,
    };
    bootstrap.value = resolved;
    loadedIdentity.value = identity.key;
    reusable = !result.snapshot.createInitialization;
    return resolved;
  }).catch((error: unknown) => {
    if (!requestOwnsPage()) return null;
    reusable = false;
    const facts = buildStatusError(error, '业务页面加载失败');
    if (facts.reasonCode === 'REQUEST_CANCELLED' || facts.reasonCode === 'REQUEST_CONTEXT_CHANGED') return null;
    // After bootstrap, the owning renderer presents failures from its own refresh.
    if (!bootstrap.value) routeError.value = facts;
    throw error;
  }).finally(() => {
    if (currentGeneration === generation) {
      pending = null;
      loading.value = false;
    }
  });

  pending = { key: identity.key, promise };
  return promise;
}

providePageContractBootstrap(bootstrap, loadPageContract);

function releasePendingRead() {
  if (!pending) return;
  generation += 1;
  pending = null;
  loading.value = false;
}

async function reload(): Promise<void> {
  // The owning request has already supplied the route's error facts.
  await loadPageContract().catch(() => null);
}

watch(
  () => pageIdentity.value?.key || '',
  (identityKey) => {
    if (!identityKey) {
      releasePendingRead();
      return;
    }
    if (identityKey !== loadedIdentity.value || !bootstrap.value) reload();
  },
  { immediate: true },
);

onScopeDispose(() => {
  releasePendingRead();
  releaseEpochListener();
});
</script>
