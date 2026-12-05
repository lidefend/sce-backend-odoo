<template>
  <section
    class="scene-contract-v2-view"
    :data-contract-sections="pageSectionsFingerprint"
    data-semantic-component="SceneContractBlockGridView"
    :data-state="status"
  >
    <h1 v-if="shouldRenderSceneContractFallbackHeading(status)" class="sc-visually-hidden">
      {{ semanticTitle || '业务场景' }}
    </h1>
    <StatusPanel v-if="status === 'loading'" title="正在加载场景..." variant="info" />
    <StatusPanel
      v-else-if="status === 'error'"
      title="场景加载失败"
      :message="errorMessage"
      :contract-defect="errorDefect"
      variant="error"
    />
    <PageRenderer
      v-else-if="projectedView"
      :contract="projectedView.contract"
      :datasets="projectedView.datasets"
      @action="handleAction"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue';
import type { NavNode } from '@sc/schema';
import { useRoute, useRouter } from 'vue-router';
import StatusPanel from '../components/StatusPanel.vue';
import PageRenderer from '../components/page/PageRenderer.vue';
import { useSessionStore } from '../stores/session';
import { getSceneByKey } from '../app/resolvers/sceneRegistry';
import type { PageBlockActionEvent } from '../app/pageOrchestration';
import { usePageContract } from '../app/pageContract';
import { shouldRenderSceneContractFallbackHeading } from '../app/activityPageTitle';
import { loadSceneContractV2 } from '../app/contracts/v2/client';
import { projectContractV2PageRendererView } from '../app/contracts/v2/pageRendererProjection';
import type { ContractV2NormalizedStore } from '../app/contracts/v2/types';
import { contractDefectFromError, type ContractDefectRef } from '../app/contract/contractGap';
import { resolveDeclaredSceneRecordId } from '../app/sceneEntryContract';

const props = defineProps<{
  sceneKey: string;
  semanticTitle?: string;
}>();

const route = useRoute();
const router = useRouter();
const session = useSessionStore();
const runtimePageContract = usePageContract('scene_contract_v2');
const pageSectionStyle = runtimePageContract.sectionStyle;
const pageSectionsFingerprint = computed(() => JSON.stringify([pageSectionStyle('main')]));

const status = ref<'loading' | 'error' | 'idle'>('loading');
const errorMessage = ref('');
const errorDefect = ref<ContractDefectRef | null>(null);
const contractStore = shallowRef<ContractV2NormalizedStore | null>(null);
let loadToken = 0;

function asText(value: unknown) {
  return String(value || '').trim();
}

function positiveRouteInt(...keys: string[]) {
  for (const key of keys) {
    const parsed = Number(route.query[key] || 0);
    if (Number.isFinite(parsed) && parsed > 0) return Math.trunc(parsed);
  }
  return 0;
}

function parseRouteTarget(rawRoute: string) {
  const raw = asText(rawRoute);
  if (!raw) return null;
  const [path, queryRaw] = raw.split('?', 2);
  const query: Record<string, string> = {};
  if (queryRaw) {
    new URLSearchParams(queryRaw).forEach((value, key) => {
      if (key) query[key] = value;
    });
  }
  return { path: path || raw, query };
}

function findActionNodeByXmlid(nodes: NavNode[], xmlid: string): NavNode | null {
  const wanted = asText(xmlid);
  if (!wanted) return null;
  for (const node of nodes) {
    const nodeXmlid = asText(node.meta?.action_xmlid);
    if (nodeXmlid === wanted && node.meta?.action_id) return node;
    if (node.children?.length) {
      const found = findActionNodeByXmlid(node.children, wanted);
      if (found) return found;
    }
  }
  return null;
}

function findMenuNodeByXmlid(nodes: NavNode[], xmlid: string): NavNode | null {
  const wanted = asText(xmlid);
  if (!wanted) return null;
  for (const node of nodes) {
    const nodeXmlid = asText((node as NavNode & { xmlid?: string }).xmlid || node.meta?.menu_xmlid);
    if (nodeXmlid === wanted) return node;
    if (node.children?.length) {
      const found = findMenuNodeByXmlid(node.children, wanted);
      if (found) return found;
    }
  }
  return null;
}

async function openTarget(target: Record<string, unknown>) {
  const sceneKey = asText(target.scene_key || target.sceneKey);
  if (sceneKey) {
    const scene = getSceneByKey(sceneKey);
    const rawRoute = asText(target.route || scene?.target?.route || scene?.route || `/s/${sceneKey}`);
    const parsed = parseRouteTarget(rawRoute);
    if (parsed) {
      await router.push({ path: parsed.path, query: { ...route.query, ...parsed.query } });
      return;
    }
  }
  const routePath = asText(target.route);
  if (routePath) {
    const parsed = parseRouteTarget(routePath);
    await router.push({ path: parsed?.path || routePath, query: { ...route.query, ...(parsed?.query || {}) } });
    return;
  }
  const actionNode = findActionNodeByXmlid(session.menuTree, asText(target.action_xmlid));
  if (actionNode?.meta?.action_id) {
    await router.push({
      path: `/a/${actionNode.meta.action_id}`,
      query: {
        ...route.query,
        action_id: String(actionNode.meta.action_id),
        menu_id: actionNode.menu_id ? String(actionNode.menu_id) : undefined,
      },
    });
    return;
  }
  const menuNode = findMenuNodeByXmlid(session.menuTree, asText(target.menu_xmlid));
  if (menuNode?.meta?.action_id) {
    await router.push({
      path: `/a/${menuNode.meta.action_id}`,
      query: {
        ...route.query,
        action_id: String(menuNode.meta.action_id),
        menu_id: menuNode.menu_id ? String(menuNode.menu_id) : undefined,
      },
    });
  } else if (menuNode?.menu_id) {
    await router.push({ path: `/m/${menuNode.menu_id}` });
  }
}

function handleAction(event: PageBlockActionEvent) {
  const target = event.target && Object.keys(event.target).length
    ? event.target
    : event.item?.target && typeof event.item.target === 'object'
      ? event.item.target as Record<string, unknown>
      : {};
  void openTarget(target);
}

const projectedView = shallowRef<ReturnType<typeof projectContractV2PageRendererView> | null>(null);
async function loadContract() {
  const token = ++loadToken;
  status.value = 'loading';
  errorMessage.value = '';
  errorDefect.value = null;
  contractStore.value = null;
  projectedView.value = null;
  const sceneTarget = getSceneByKey(props.sceneKey)?.target || {};
  const recordIdFrom = asText(sceneTarget.record_id_from);
  const recordId = positiveRouteInt('record_id');
  const declaredRecordId = recordIdFrom
    ? resolveDeclaredSceneRecordId({
        recordIdFrom,
        query: route.query as Record<string, unknown>,
        explicitRecordId: recordId || undefined,
      })
    : undefined;
  try {
    const result = await loadSceneContractV2(props.sceneKey, {
      recordId: recordId || undefined,
      context: {
        scene_key: props.sceneKey,
        record_id: recordId || undefined,
        ...(recordIdFrom && declaredRecordId !== undefined && declaredRecordId !== null
          ? { [recordIdFrom]: declaredRecordId }
          : {}),
      },
    });
    if (token !== loadToken) return;
    contractStore.value = result.store;
    projectedView.value = projectContractV2PageRendererView(contractStore.value.snapshot);
    status.value = 'idle';
  } catch (error) {
    if (token !== loadToken) return;
    errorDefect.value = contractDefectFromError(error);
    errorMessage.value = error instanceof Error ? error.message : 'unknown error';
    status.value = 'error';
  }
}

watch(
  () => [props.sceneKey, route.fullPath],
  () => { void loadContract(); },
  { immediate: true },
);
onUnmounted(() => { loadToken += 1; });
</script>

<style scoped>
.scene-contract-v2-view {
  display: grid;
  gap: 12px;
  padding: 12px;
}
</style>
