<template>
  <TDesignConfigProvider :global-config="tdesignGlobalConfig">
    <ScPanel v-if="isPublicAuthPage && !session.token && session.publicPageContractStatus === 'error'" role="alert">
      账号入口配置加载失败，请重试。
      <ScButton @click="session.loadPublicPageContracts(true)">重试加载</ScButton>
    </ScPanel>
    <ScPanel v-else-if="isPublicAuthPage && !session.token && session.publicPageContractStatus === 'loading'" role="status">
      正在加载账号入口…
    </ScPanel>
    <RouterView v-slot="{ Component, route: slotRoute }">
      <AppShell
        v-if="shellComposition.adopted"
        :data-shell-composition="shellComposition.composition"
        :data-shell-composition-reason="shellComposition.reason"
      >
        <KeepAlive :max="6">
          <component
            :is="Component"
            v-if="activityCacheKey"
            :key="activityCacheKey"
          />
        </KeepAlive>
        <component
          :is="Component"
          v-if="!activityCacheKey"
          :key="slotRoute.fullPath"
        />
      </AppShell>
      <component :is="Component" v-else />
    </RouterView>
  </TDesignConfigProvider>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, h, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { isEmbeddedRelationDialog, resolveStandardShellComposition } from './app/presentation/standardShellComposition';
import { PRODUCT_APP_TITLE } from './app/pageIdentity';
import { usePageIdentityRuntime } from './app/pageIdentityRuntime';
import { TDesignConfigProvider } from './components/design-system/tdesignPrimitiveBridge';
import { loadAppShell } from './layouts/loadAppShell';
import ScPanel from './components/design-system/ScPanel.vue';
import ScInlineState from './components/design-system/ScInlineState.vue';
import ScButton from './components/design-system/ScButton.vue';
import { useSessionStore } from './stores/session';
import { tdesignGlobalConfig } from './styles/tdesignGlobalConfig';
import { useThemeApplicationRuntime } from './styles/themeApplicationRuntime';
import { resolveActivityCacheKey } from './app/activityPageCacheIdentity';
import { provideRuntimeTimeZone } from './app/runtimeTimeZone';
import { provideRuntimeLocale } from './app/runtimeLocale';

const AppShell = defineAsyncComponent({
  loader: loadAppShell,
  loadingComponent: () => h(ScInlineState, { state: 'loading', label: '正在加载工作区…' }),
  errorComponent: () => h(ScInlineState, { state: 'error', label: '工作区加载失败，请刷新页面后重试。' }),
});

const session = useSessionStore();
provideRuntimeTimeZone(() => session.user?.tz);
provideRuntimeLocale(() => session.user?.lang);
const pageIdentity = usePageIdentityRuntime();
const retainedActivityActorId = ref(0);

useThemeApplicationRuntime();

const route = useRoute();
const isPublicAuthPage = computed(() => route.meta.publicAuth === true);
watch([isPublicAuthPage, () => session.token], ([isPublic, token]) => {
  if (isPublic && !token) void session.loadPublicPageContracts();
}, { immediate: true });

// The shell adoption decision is a pure presentation policy, resolved here so
// the shell gate and its published identity cannot drift apart. A route that is
// not adopted renders its page component exactly as it did before.
const shellComposition = computed(() => resolveStandardShellComposition({
  layout: route.meta?.layout,
  embeddedRelationDialog: isEmbeddedRelationDialog(route.query),
}));

watch(
  () => positiveInteger(session.user?.id),
  (userId) => {
    // clearSession() runs before the router leaves a protected page. Retain
    // the last authenticated actor through that short transition so logout
    // cannot remount the current record under an anonymous cache key.
    if (userId > 0) retainedActivityActorId.value = userId;
  },
  { immediate: true },
);

watch(
  [() => pageIdentity.identity.value.documentTitle, () => session.token],
  ([documentTitle, token]) => {
    document.title = token ? documentTitle : `登录 - ${PRODUCT_APP_TITLE}`;
  },
  { immediate: true },
);

function positiveInteger(value: unknown): number {
  const parsed = Number(value || 0);
  if (!Number.isFinite(parsed) || parsed <= 0) return 0;
  return Math.trunc(parsed);
}

const activityCacheKey = computed(() => {
  if (!shellComposition.value.adopted) return '';
  return resolveActivityCacheKey({
    routeName: route.name,
    params: route.params,
    query: route.query,
    meta: route.meta,
    selectedRecordId: session.recordContext?.selected?.id,
  }, session.activityPageCacheEpochs, retainedActivityActorId.value);
});
</script>
