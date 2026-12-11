<template>
  <PageRenderer
    v-if="useUnifiedWorkbenchRenderer"
    data-semantic-component="WorkbenchView"
    data-state="unified"
    :contract="workbenchOrchestrationContract"
    :datasets="workbenchOrchestrationDatasets"
    @action="handleWorkbenchBlockAction"
  />

  <section v-else class="workbench" data-semantic-component="WorkbenchView" data-state="fallback">
    <header v-if="pageSectionEnabled('header', true) && pageSectionTagIs('header', 'header')" class="header" :style="pageSectionStyle('header')">
      <div>
        <p v-if="showHud" class="diagnostic">{{ pageText('diagnostic_hint', '诊断页仅用于排查，不作为正式产品界面。') }}</p>
        <h2>{{ pageText('header_title', '页面暂时无法打开') }}</h2>
        <p class="meta">{{ pageText('header_subtitle', '我们已为你保留可继续操作的入口。') }}</p>
        <p v-if="hasContext" class="context-line">
          {{ pageText('context_prefix', '推荐上下文：') }}{{ workspaceContextSummary }}
          <ScButton class="ghost mini" appearance="outline-action" variant="ghost" size="small" @click="clearWorkspaceContext">{{ pageText('action_clear_context', '清除') }}</ScButton>
        </p>
      </div>
      <div class="actions">
        <ScButton
          v-for="action in headerActions"
          :key="action.key"
          class="ghost"
          appearance="outline-action"
          variant="ghost"
          @click="handleHeaderAction(action.key)"
        >
          {{ action.label }}
        </ScButton>
      </div>
    </header>

    <StatusPanel
      v-if="pageSectionEnabled('status_panel', true) && pageSectionTagIs('status_panel', 'section')"
      :title="pageText('panel_title', '页面暂时无法打开')"
      :message="message"
      :variant="panelVariant"
      :style="pageSectionStyle('status_panel')"
    />

    <section v-if="pageSectionEnabled('tiles', true) && pageSectionTagIs('tiles', 'section') && showTiles" class="tiles" :style="pageSectionStyle('tiles')">
      <ScButton
        v-for="tile in tiles.rows"
        :key="tile.id"
        class="tile"
        appearance="surface-tile"
        variant="ghost"
        :class="{ disabled: !tile.actionable }"
        :disabled="!tile.actionable"
        :title="tile.unavailableReason"
        type="button"
        @click="openWorkbenchTile(tile.key)"
      >
        <div class="tile-icon">
          <span v-if="tile.icon">{{ tile.icon }}</span>
          <ScIcon v-else name="apps" :size="18" />
        </div>
        <div class="tile-body">
          <div class="tile-title">{{ tile.title }}</div>
          <div class="tile-subtitle">{{ tile.hint }}</div>
        </div>
      </ScButton>
    </section>

    <div v-if="pageSectionEnabled('hud_details', true) && pageSectionTagIs('hud_details', 'div') && showHud" class="details" :style="pageSectionStyle('hud_details')">
      <div class="detail">
        <span class="label">{{ pageText('hud_label_reason', '原因') }}</span>
        <span class="value">{{ reasonLabel }}</span>
      </div>
      <div class="detail">
        <span class="label">{{ pageText('hud_label_menu', '菜单') }}</span>
        <span class="value">{{ menuId || pageText('hud_value_na', 'N/A') }}</span>
      </div>
      <div v-if="showHud" class="detail">
        <span class="label">{{ pageText('hud_label_action', '动作') }}</span>
        <span class="value">{{ actionId || pageText('hud_value_na', 'N/A') }}</span>
      </div>
      <div class="detail">
        <span class="label">{{ pageText('hud_label_route', '路由') }}</span>
        <span class="value">{{ route.fullPath }}</span>
      </div>
      <div v-if="diag" class="detail">
        <span class="label">{{ pageText('hud_label_diag', '诊断') }}</span>
        <span class="value">{{ diag }}</span>
      </div>
      <div v-if="showHud && diagActionType" class="detail">
        <span class="label">{{ pageText('hud_label_action_type', '动作类型') }}</span>
        <span class="value">{{ diagActionType }}</span>
      </div>
      <div v-if="showHud && diagContractType" class="detail">
        <span class="label">{{ pageText('hud_label_contract_type', '契约类型') }}</span>
        <span class="value">{{ diagContractType }}</span>
      </div>
      <div v-if="showHud && diagContractUrl" class="detail">
        <span class="label">{{ pageText('hud_label_contract_url', '契约链接') }}</span>
        <span class="value">{{ diagContractUrl }}</span>
      </div>
      <div v-if="showHud && diagMetaUrl" class="detail">
        <span class="label">{{ pageText('hud_label_meta_url', '元信息链接') }}</span>
        <span class="value">{{ diagMetaUrl }}</span>
      </div>
      <div v-if="showHud" class="detail">
        <span class="label">{{ pageText('hud_label_last_intent', '最近意图') }}</span>
        <span class="value">{{ lastIntent || pageText('hud_value_na', 'N/A') }}</span>
      </div>
      <div v-if="showHud" class="detail">
        <span class="label">{{ pageText('hud_label_trace_id', '追踪 ID') }}</span>
        <span class="value">
          {{ lastTraceId || pageText('hud_value_na', 'N/A') }}
          <ScButton v-if="lastTraceId" class="ghost mini" appearance="outline-action" variant="ghost" size="small" @click="copyTrace">{{ pageText('action_copy', '复制') }}</ScButton>
        </span>
      </div>
      <div v-if="showHud" class="detail">
        <span class="label">{{ pageText('hud_label_data_source', '数据源协议') }}</span>
        <span class="value">
          {{ hasStatusPanelDataSource ? pageText('hud_value_ready', '就绪') : pageText('hud_value_missing', '缺失') }}
          （type={{ statusPanelDataSourceType || pageText('hud_value_na', 'N/A') }}）
        </span>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router';
import StatusPanel from '../components/StatusPanel.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import { ErrorCodes } from '../app/error_codes';
import { useSessionStore } from '../stores/session';
import { isHudEnabled } from '../config/debug';
import { hasWorkspaceContext as hasWorkspaceContextValue, readWorkspaceContext, stripWorkspaceContext } from '../app/workspaceContext';
import { normalizeEmbeddedSceneQuery, parseSceneKeyFromQuery } from '../app/routeQuery';
import { buildPageRouteTarget } from '../app/contracts/v2/pageEntry';
import { usePageContract } from '../app/pageContract';
import { executePageContractAction } from '../app/pageContractActionRuntime';
import PageRenderer from '../components/page/PageRenderer.vue';
import type { PageBlockActionEvent, PageOrchestrationContract } from '../app/pageOrchestration';
import type { Scene } from '../app/resolvers/sceneRegistry';
import type { NavNode } from '@sc/schema';
import {
  resolveWorkbenchBlockAction,
  projectWorkbenchTiles,
  WORKBENCH_TILE_ACTION,
  WORKBENCH_TILES_SOURCE,
} from '../app/action_runtime/workbenchNavigation';

type UnknownDict = Record<string, unknown>;

function asObject(value: unknown): UnknownDict | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as UnknownDict;
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function resolveSceneCode(scene: Scene): string {
  return asText(asObject(scene)?.code);
}

// Workbench is a diagnostic-only surface and must not be used as product UI.
const route = useRoute();
const router = useRouter();

const reason = computed(() => String(route.query.reason || ''));
const menuId = computed(() => Number(route.query.menu_id || 0) || undefined);
const menuLabel = computed(() => String(route.query.label || '').trim());
const actionId = computed(() => Number(route.query.action_id || 0) || undefined);
const sceneKey = computed(() => parseSceneKeyFromQuery(route.query as LocationQueryRaw));
const session = useSessionStore();
const pageContract = usePageContract('workbench');
const pageText = pageContract.text;
const pageActionText = pageContract.actionText;
const pageActionIntent = pageContract.actionIntent;
const pageActionTarget = pageContract.actionTarget;
const pageActionVisible = pageContract.actionVisible;
const pageHasDataSource = pageContract.hasDataSource;
const pageDataSourceType = pageContract.dataSourceType;
const pageGlobalActions = pageContract.globalActions;
const pageSectionEnabled = pageContract.sectionEnabled;
const pageSectionStyle = pageContract.sectionStyle;
const pageSectionTagIs = pageContract.sectionTagIs;

const workbenchOrchestrationContract = computed<PageOrchestrationContract>(() => {
  const raw = pageContract.contract.value?.page_orchestration;
  if (!raw || typeof raw !== 'object') return {};
  const contract = raw as unknown as PageOrchestrationContract;
  const page = contract.page;
  return {
    ...contract,
    ...(Array.isArray(page?.global_actions) ? {
      page: { ...page, global_actions: page.global_actions.filter((action) => pageActionVisible(action.key)) },
    } : {}),
    zones: contract.zones?.map((zone) => ({
      ...zone,
      blocks: zone.blocks?.filter((block) => block.payload?.enabled !== false).map((block) => ({
        ...block,
        actions: block.actions?.filter((action) => pageActionVisible(action.key)),
      })),
    })),
  };
});
const useUnifiedWorkbenchRenderer = computed(() => {
  const contract = workbenchOrchestrationContract.value || {};
  const isCanonical = asText(contract.contract_version) === '2.0.0';
  const zones = Array.isArray(contract.zones) ? contract.zones : [];
  return isCanonical && zones.length > 0;
});
const showHud = computed(() => isHudEnabled(route));
const lastTraceId = computed(() => session.lastTraceId || '');
const lastIntent = computed(() => session.lastIntent || '');
const diag = computed(() => String(route.query.diag || ''));
const diagActionType = computed(() => String(route.query.diag_action_type || ''));
const diagContractType = computed(() => String(route.query.diag_contract_type || ''));
const diagContractUrl = computed(() => String(route.query.diag_contract_url || ''));
const diagMetaUrl = computed(() => String(route.query.diag_meta_url || ''));
const workspaceContextQuery = computed(() => {
  return readWorkspaceContext(route.query as Record<string, unknown>);
});
const hasContext = computed(() => hasWorkspaceContextValue(workspaceContextQuery.value));
const workspaceContextSummary = computed(() => {
  const parts = [];
  if (workspaceContextQuery.value.preset) parts.push(`preset=${workspaceContextQuery.value.preset}`);
  if (workspaceContextQuery.value.search) parts.push(`search=${workspaceContextQuery.value.search}`);
  if (workspaceContextQuery.value.ctx_source) parts.push(`source=${workspaceContextQuery.value.ctx_source}`);
  return parts.join(' · ');
});
const scene = computed<Scene | null>(() => {
  if (!sceneKey.value) return null;
  return (
    session.scenes.find((item) => item.key === sceneKey.value || resolveSceneCode(item) === sceneKey.value) || null
  );
});
const showTiles = computed(() => reason.value === ErrorCodes.CAPABILITY_MISSING && tiles.value.rows.length > 0);
const statusPanelDataSourceType = computed(() => pageDataSourceType('ds_section_status_panel'));
const hasStatusPanelDataSource = computed(() => pageHasDataSource('ds_section_status_panel') && statusPanelDataSourceType.value === 'scene_context');
const workbenchOrchestrationDatasets = computed<Record<string, unknown>>(() => {
  const headerSummary = [
    { key: 'reason', label: pageText('hud_label_reason', '原因'), value: reasonLabel.value, tone: 'info' },
    { key: 'menu', label: pageText('hud_label_menu', '菜单'), value: menuId.value || pageText('hud_value_na', 'N/A'), tone: 'neutral' },
    { key: 'action', label: pageText('hud_label_action', '动作'), value: actionId.value || pageText('hud_value_na', 'N/A'), tone: 'neutral' },
  ];
  const panelSummary = [
    { key: 'panel', label: pageText('panel_title', '页面暂时无法打开'), value: message.value || '-', tone: panelVariant.value === 'error' ? 'danger' : 'warning' },
  ];
  const tileEntries = tiles.value.rows.map((tile) => ({
    id: tile.id,
    title: tile.title,
    hint: tile.hint,
    action_key: tile.actionable ? WORKBENCH_TILE_ACTION : undefined,
    tile_key: tile.actionable ? tile.key : undefined,
  }));
  const hudEntries = [
    { id: 'route', title: pageText('hud_label_route', '路由'), description: route.fullPath, tone: 'info' },
    { id: 'trace', title: pageText('hud_label_trace_id', '追踪 ID'), description: lastTraceId.value || pageText('hud_value_na', 'N/A'), tone: 'neutral' },
    { id: 'intent', title: pageText('hud_label_last_intent', '最近意图'), description: lastIntent.value || pageText('hud_value_na', 'N/A'), tone: 'neutral' },
  ];
  return {
    ds_section_header: headerSummary,
    ds_section_status_panel: panelSummary,
    [WORKBENCH_TILES_SOURCE]: tileEntries,
    ds_section_hud_details: hudEntries,
  };
});
const headerActions = computed(() => {
  if (Array.isArray(workbenchOrchestrationContract.value.page?.global_actions)) {
    return pageGlobalActions.value;
  }
  return [
    { key: 'open_workbench', label: pageActionText('open_workbench', pageText('action_go_workbench', '返回角色首页')), intent: 'ui.contract' },
    { key: 'open_menu', label: pageActionText('open_menu', pageText('action_open_menu', '打开菜单')), intent: 'ui.contract' },
    { key: 'refresh_page', label: pageActionText('refresh_page', pageText('action_refresh', '刷新')), intent: 'api.data' },
  ];
});
const tiles = computed(() => projectWorkbenchTiles(
  Array.isArray(scene.value?.tiles) ? scene.value.tiles : [],
  {
    available: session.capabilities,
    catalog: session.capabilityCatalog,
    query: workspaceContextQuery.value,
    unavailableLabel: pageText('tile_entry_unavailable', '当前入口不可用'),
  },
));

const reasonLabel = computed(() => {
  switch (reason.value) {
    case ErrorCodes.NAV_MENU_NO_ACTION:
      return pageText('reason_nav_menu_no_action', '菜单分组（无可执行动作）');
    case ErrorCodes.ACT_NO_MODEL:
      return pageText('reason_act_no_model', '动作未绑定模型');
    case ErrorCodes.ACT_UNSUPPORTED_TYPE:
      return pageText('reason_act_unsupported_type', '动作类型暂不支持');
    case ErrorCodes.CONTRACT_CONTEXT_MISSING:
      return pageText('reason_contract_context_missing', '页面上下文缺失');
    case ErrorCodes.CAPABILITY_MISSING:
      return pageText('reason_capability_missing', '缺少能力权限');
    default:
      return reason.value || pageText('reason_unknown', '未知原因');
  }
});

const message = computed(() => {
  switch (reason.value) {
    case ErrorCodes.NAV_MENU_NO_ACTION:
      return pageText('message_nav_menu_no_action', '当前菜单是目录，暂时没有可进入的子菜单。');
    case ErrorCodes.ACT_NO_MODEL:
      return pageText('message_act_no_model', '当前动作对应的是自定义工作区，未绑定数据模型。');
    case ErrorCodes.ACT_UNSUPPORTED_TYPE:
      return pageText('message_act_unsupported_type', '');
    case ErrorCodes.CONTRACT_CONTEXT_MISSING:
      return pageText('message_contract_context_missing', '当前入口缺少页面所需上下文（例如 action_id）。');
    case ErrorCodes.CAPABILITY_MISSING:
      return pageText('message_capability_missing', '');
    default:
      return pageText('message_default', '你可以返回角色首页或打开菜单继续操作。');
  }
});

const panelVariant = computed(() => {
  if (reason.value === ErrorCodes.CAPABILITY_MISSING) {
    return 'forbidden_capability';
  }
  return 'error';
});

const firstReachableMenuId = computed(() => findFirstReachableMenuId(session.menuTree));
const currentReachableMenuId = computed(() => {
  if (reason.value !== ErrorCodes.NAV_MENU_NO_ACTION || !menuId.value) return null;
  const node = findMenuNodeById(session.menuTree, menuId.value);
  return node && isReachableMenuNode(node) ? menuId.value : null;
});
const navNoActionMenuHidden = computed(() => {
  return reason.value === ErrorCodes.NAV_MENU_NO_ACTION
    && !!menuId.value
    && session.menuTree.length > 0
    && !findMenuNodeById(session.menuTree, menuId.value)
    && !findMenuNodeByLabel(session.menuTree, menuLabel.value);
});

onMounted(() => {
  const normalized = normalizeEmbeddedSceneQuery(route.query as LocationQueryRaw);
  if (normalized.changed) {
    router.replace({ path: route.path, query: normalized.query }).catch(() => {});
    return;
  }
  if (currentReachableMenuId.value) {
    router.replace({ path: `/m/${currentReachableMenuId.value}`, query: workspaceContextQuery.value }).catch(() => {});
    return;
  }
  if (navNoActionMenuHidden.value) {
    const fallbackMenuId = firstReachableMenuId.value;
    if (fallbackMenuId) {
      router.replace({ path: `/m/${fallbackMenuId}`, query: workspaceContextQuery.value }).catch(() => {});
      return;
    }
    router.replace({ path: session.resolveLandingPath('/'), query: workspaceContextQuery.value }).catch(() => {});
    return;
  }
  if (reason.value === ErrorCodes.NAV_MENU_NO_ACTION && menuLabel.value) {
    const visibleGroup = findMenuNodeByLabel(session.menuTree, menuLabel.value);
    const childMenuId = visibleGroup ? findFirstReachableMenuId(visibleGroup.children || []) : null;
    if (childMenuId) {
      router.replace({ path: `/m/${childMenuId}`, query: workspaceContextQuery.value }).catch(() => {});
      return;
    }
  }
  if (!reason.value) {
    if (sceneKey.value) {
      router.replace(buildPageRouteTarget(sceneKey.value, workspaceContextQuery.value) as never).catch(() => {});
      return;
    }
    router.replace({ path: '/', query: workspaceContextQuery.value }).catch(() => {});
  }
});

function refresh() {
  window.location.reload();
}

async function goToLandingPage() {
  await router.push({ path: session.resolveLandingPath('/'), query: workspaceContextQuery.value });
}

async function openFirstReachableMenu() {
  if (firstReachableMenuId.value) {
    await router.push({ path: `/m/${firstReachableMenuId.value}`, query: workspaceContextQuery.value });
    return;
  }
  await router.push({ path: session.resolveLandingPath('/'), query: workspaceContextQuery.value });
}

async function executeWorkbenchAction(actionKey: string) {
  if (!pageActionVisible(actionKey)) return;
  await executePageContractAction({
    actionKey,
    router,
    actionIntent: pageActionIntent,
    actionTarget: pageActionTarget,
    query: workspaceContextQuery.value,
    onRefresh: refresh,
    onOpenMenuFirstReachable: async () => {
      if (!firstReachableMenuId.value) return false;
      await openFirstReachableMenu();
      return true;
    },
  });
}

async function handleHeaderAction(actionKey: string) {
  if (Array.isArray(workbenchOrchestrationContract.value.page?.global_actions)) {
    await handleWorkbenchBlockAction({ actionKey, blockKey: '', zoneKey: '' });
  } else if (actionKey === 'open_workbench') {
    await goToLandingPage();
  } else if (actionKey === 'open_menu') {
    await openFirstReachableMenu();
  } else if (actionKey === 'refresh_page') {
    refresh();
  }
}

async function openWorkbenchTile(tileKey: string) {
  const target = tiles.value.targets.get(tileKey);
  if (target) await router.push(target);
}

async function handleWorkbenchBlockAction(event: PageBlockActionEvent) {
  const action = resolveWorkbenchBlockAction(workbenchOrchestrationContract.value, event);
  if (action?.kind === 'tile') {
    await openWorkbenchTile(action.key);
  } else if (action?.kind === 'action') {
    await executeWorkbenchAction(action.key);
  }
}

async function copyTrace() {
  if (!lastTraceId.value) return;
  try {
    await navigator.clipboard.writeText(lastTraceId.value);
  } catch {
    // noop
  }
}

function clearWorkspaceContext() {
  const nextQuery = stripWorkspaceContext(route.query as Record<string, unknown>);
  router.replace({ path: route.path, query: nextQuery }).catch(() => {});
}

function resolveNodeSceneKey(node: NavNode): string {
  return asText((node as NavNode & { scene_key?: string; sceneKey?: string }).scene_key)
    || asText((node as NavNode & { scene_key?: string; sceneKey?: string }).sceneKey)
    || asText(node.meta?.scene_key);
}

function findMenuNodeById(nodes: NavNode[], targetMenuId: number): NavNode | null {
  if (!Array.isArray(nodes)) {
    return null;
  }
  for (const node of nodes) {
    if (!node) {
      continue;
    }
    const nodeMenuId = Number(node.menu_id || node.id || 0) || 0;
    if (nodeMenuId === targetMenuId) {
      return node;
    }
    const nested = findMenuNodeById(node.children || [], targetMenuId);
    if (nested) {
      return nested;
    }
  }
  return null;
}

function resolveNodeLabel(node: NavNode): string {
  return asText((node as NavNode & { title?: string; label?: string; name?: string }).title)
    || asText((node as NavNode & { title?: string; label?: string; name?: string }).label)
    || asText((node as NavNode & { title?: string; label?: string; name?: string }).name);
}

function findMenuNodeByLabel(nodes: NavNode[], targetLabel: string): NavNode | null {
  const normalized = targetLabel.trim();
  if (!normalized || !Array.isArray(nodes)) {
    return null;
  }
  for (const node of nodes) {
    if (!node) {
      continue;
    }
    if (resolveNodeLabel(node) === normalized) {
      return node;
    }
    const nested = findMenuNodeByLabel(node.children || [], normalized);
    if (nested) {
      return nested;
    }
  }
  return null;
}

function findFirstReachableMenuId(nodes: NavNode[]): number | null {
  if (!Array.isArray(nodes)) {
    return null;
  }
  for (const node of nodes) {
    if (!node) {
      continue;
    }
    const menuId = Number(node.menu_id || node.id || 0) || 0;
    if (menuId && isReachableMenuNode(node)) {
      return menuId;
    }
    const nested = findFirstReachableMenuId(node.children || []);
    if (nested) {
      return nested;
    }
  }
  return null;
}

function isReachableMenuNode(node: NavNode): boolean {
  return Boolean(node?.meta?.action_id || resolveNodeSceneKey(node));
}
</script>

<style scoped>
.workbench {
  display: grid;
  gap: 16px;
}

.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.actions {
  display: flex;
  gap: 8px;
}

.meta {
  color: var(--sc-semantic-text-muted);
  font-size: 14px;
}

.diagnostic {
  margin: 0 0 6px;
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--sc-app-warning-text);
}

.context-line {
  margin: 8px 0 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.details {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
}

.tiles {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
}

.tile {
  display: flex;
  align-items: center;
  gap: 12px;
}

.tile.disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.tile-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--sc-app-muted-bg);
  display: grid;
  place-items: center;
  font-weight: 700;
  color: var(--sc-app-text-secondary);
}

.tile-title {
  font-weight: 600;
  color: var(--sc-app-text-primary);
}

.tile-subtitle {
  font-size: 12px;
  color: var(--sc-semantic-text-muted);
}

.detail {
  padding: 12px;
  border-radius: 12px;
  background: var(--sc-app-panel);
  border: 1px solid var(--sc-app-border);
  display: grid;
  gap: 4px;
}

.ghost.mini {
  margin-left: 8px;
  padding: 4px 8px;
  font-size: 12px;
}

.label {
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--sc-semantic-text-muted);
}

.value {
  font-weight: 600;
}

</style>
