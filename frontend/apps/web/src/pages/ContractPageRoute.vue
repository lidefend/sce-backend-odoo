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
import { findActionNodeBySceneKey } from '../app/sceneActionTarget';
import {
  providePageContractBootstrap,
  normalizeScenePageViewType,
  resolveScenePageView,
  resolvePageContractRenderKind,
  resolveScenePageKey,
  sceneContractActionIdentity,
  type PageContractBootstrap,
} from '../app/contracts/v2/pageEntry';

const loadCollectionRenderer = () => import('../views/ActionView.vue').then(module => module.default);
const loadFormRenderer = () => import('./ContractFormPage.vue').then(module => module.default);
const rendererLoaders = { collection: loadCollectionRenderer, form: loadFormRenderer };
const ActionView = defineAsyncComponent(loadCollectionRenderer);
const ContractFormPage = defineAsyncComponent(loadFormRenderer);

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

function queryText(key: string): string {
  const raw = route.query[key];
  return String(Array.isArray(raw) ? raw[0] ?? '' : raw ?? '').trim();
}

const pageIdentity = computed(() => {
  if (routeContextNavigationPending.value || !session.isReady || route.name !== 'page' || resolveScenePageKey(route.params.sceneKey) !== ownSceneKey
    || activityKey.value !== ownActivityKey) {
    return null;
  }
  const recordId = queryText('record_id');
  const renderProfile = queryText('render_profile');
  const viewType = normalizeScenePageViewType(route.query.view_mode);
  const contextRaw = queryText('context_raw');
  const previewToken = queryText('preview_token');
  const previewRoleKey = queryText('preview_role_key');
  return {
    sceneKey: ownSceneKey,
    recordId: recordId ? Number(recordId) || undefined : undefined,
    renderProfile: renderProfile || undefined,
    viewType,
    contextRaw: contextRaw || undefined,
    previewToken: previewToken || undefined,
    previewRoleKey: previewRoleKey || undefined,
    key: JSON.stringify([
      ownSceneKey,
      recordId,
      renderProfile,
      viewType,
      contextRaw,
      previewToken,
      previewRoleKey,
      contextEpoch.value,
    ]),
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

  // Navigation metadata can warm the component chunk. The admitted Page
  // Contract still selects the renderer, including after a stale navigation.
  const entry = identity.viewType ? null : findActionNodeBySceneKey(session.menuTree, identity.sceneKey);
  const renderHint = resolvePageContractRenderKind(identity.viewType || entry?.meta?.view_modes?.[0]);
  if (renderHint) void rendererLoaders[renderHint]().catch(() => {});

  const promise = loadSceneContractV2(identity.sceneKey, {
    recordId: identity.recordId,
    viewType: identity.viewType || undefined,
    renderProfile: identity.renderProfile as 'create' | 'edit' | 'readonly' | undefined,
    contextRaw: identity.contextRaw,
    previewToken: identity.previewToken,
    previewRoleKey: identity.previewRoleKey,
  }).then(async (result) => {
    if (!requestOwnsPage()) return null;
    const { viewType, renderKind } = resolveScenePageView(result.snapshot, identity.viewType);
    const actionIdentity = sceneContractActionIdentity(result.snapshot);
    await rendererLoaders[renderKind]();
    if (!requestOwnsPage()) return null;
    const resolved: PageContractBootstrap = {
      activityKey: ownActivityKey,
      sceneKey: identity.sceneKey,
      actionId: actionIdentity.actionId,
      menuId: actionIdentity.menuId,
      model: actionIdentity.model,
      recordId: identity.recordId || null,
      viewType,
      requestedViewType: identity.viewType,
      renderKind,
      store: result.store,
      snapshot: result.snapshot,
      traceId: String(result.traceId || '').trim(),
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
