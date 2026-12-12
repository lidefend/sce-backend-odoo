<template>
  <section
    v-if="(loading && !bootstrap) || (routeContextNavigationPending && bootstrap?.renderKind === 'collection')"
    data-product-page-mode="contract"
    data-state="loading"
    aria-busy="true"
  >
    <ProductFormLoadingSkeleton loading-label="正在载入业务页面" />
  </section>
  <section v-else-if="errorMessage" data-state="error">
    <ScErrorState title="业务页面加载失败" :description="errorMessage">
      <template #actions>
        <ScButton @click="reload">重新加载页面</ScButton>
      </template>
    </ScErrorState>
  </section>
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
import ScButton from '../components/design-system/ScButton.vue';
import ScErrorState from '../components/design-system/ScErrorState.vue';
import { loadSceneContractV2 } from '../app/contracts/v2/client';
import { sceneNavigationOptions, takeSceneNavigationRead } from '../app/contracts/v2/pageNavigationRead';
import { pageRendererLoaders } from '../app/contracts/v2/pageRenderers';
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
const errorMessage = ref('');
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
  const options = sceneNavigationOptions(route.query);
  return {
    sceneKey: ownSceneKey,
    options,
    key: JSON.stringify([ownSceneKey, options, contextEpoch.value]),
  };
});

function errorText(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return String(error || '业务页面加载失败');
}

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

  errorMessage.value = '';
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
    const takeCreateDefaultsRead = renderKind === 'form' && !bootstrap.value && !identity.options.recordId
      && !identity.options.previewToken && !identity.options.previewRoleKey && !route.query.config_mode
      ? prepareSceneCreateDefaults(result.store) : undefined;
    await pageRendererLoaders[renderKind]();
    if (!requestOwnsPage()) return null;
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
    reusable = true;
    return resolved;
  }).catch((error: unknown) => {
    if (!requestOwnsPage()) return null;
    reusable = false;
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

function reload(): void {
  const key = pageIdentity.value?.key;
  void loadPageContract().catch((error: unknown) => {
    if (pageIdentity.value?.key === key) errorMessage.value = errorText(error);
  });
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
