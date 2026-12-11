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
  <ActionView v-else-if="bootstrap?.renderKind === 'collection'" />
  <ContractFormPage v-else-if="bootstrap?.renderKind === 'form'" />
</template>

<script setup lang="ts">
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useSessionStore } from '../stores/session';
import { resolveActivityRouteKey } from '../app/activityPageCacheIdentity';
import { currentContextEpoch, isCurrentContextEpoch, onContextEpochChange } from '../app/contextEpoch';
import { routeContextNavigationPending } from '../app/routeContextNavigation';
import ActionView from '../views/ActionView.vue';
import ContractFormPage from './ContractFormPage.vue';
import ProductFormLoadingSkeleton from '../components/product-record/ProductFormLoadingSkeleton.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScErrorState from '../components/design-system/ScErrorState.vue';
import { loadSceneContractV2 } from '../app/contracts/v2/client';
import {
  providePageContractBootstrap,
  normalizeScenePageViewType,
  resolveScenePageView,
  resolveScenePageKey,
  sceneContractActionIdentity,
  type PageContractBootstrap,
} from '../app/contracts/v2/pageEntry';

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
onScopeDispose(onContextEpochChange(() => { contextEpoch.value = currentContextEpoch(); }));
const bootstrap = shallowRef<PageContractBootstrap | null>(null);
const loading = ref(false);
const errorMessage = ref('');
const ownSceneKey = resolveScenePageKey(route.params.sceneKey);
const loadedIdentity = ref('');
let generation = 0;

providePageContractBootstrap(bootstrap);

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

async function loadPageContract(
  identity: NonNullable<typeof pageIdentity.value> | null = pageIdentity.value,
): Promise<void> {
  if (!identity) return;
  const currentGeneration = ++generation;
  const requestEpoch = currentContextEpoch();
  const requestOwnsPage = () => currentGeneration === generation
    && !routeContextNavigationPending.value
    && pageIdentity.value?.key === identity.key
    && isCurrentContextEpoch(requestEpoch);
  errorMessage.value = '';
  if (identity.key !== loadedIdentity.value) bootstrap.value = null;
  loading.value = true;
  try {
    const result = await loadSceneContractV2(identity.sceneKey, {
      recordId: identity.recordId,
      viewType: identity.viewType || undefined,
      renderProfile: identity.renderProfile as 'create' | 'edit' | 'readonly' | undefined,
      contextRaw: identity.contextRaw,
      previewToken: identity.previewToken,
      previewRoleKey: identity.previewRoleKey,
    });
    if (!requestOwnsPage()) return;
    const { viewType, renderKind } = resolveScenePageView(result.snapshot, identity.viewType);
    const actionIdentity = sceneContractActionIdentity(result.snapshot);
    bootstrap.value = {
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
    loadedIdentity.value = identity.key;
  } catch (error) {
    if (!requestOwnsPage()) return;
    loadedIdentity.value = '';
    errorMessage.value = errorText(error);
  } finally {
    if (currentGeneration === generation) loading.value = false;
  }
}

function reload(): void {
  void loadPageContract(pageIdentity.value);
}

watch(
  () => pageIdentity.value?.key || '',
  (identityKey) => {
    if (!identityKey || (identityKey === loadedIdentity.value && bootstrap.value)) return;
    void loadPageContract(pageIdentity.value);
  },
  { immediate: true },
);
</script>
