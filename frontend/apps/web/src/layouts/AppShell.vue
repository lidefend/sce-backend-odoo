<template>
  <ProductAppShell
    class="shell layout-shell"
    data-component="LayoutShell"
    :class="{
      'shell--configuration': isConfigurationRoute,
      'shell--sidebar-compact': !mobileViewport && sidebarCompact,
      'shell--mobile-sidebar-open': mobileViewport && mobileSidebarOpen,
    }"
    :data-layout-kind="activeLayout.kind"
    :data-sidebar-mode="activeLayout.sidebar"
    :data-header-mode="activeLayout.header"
    :data-page-identity-source="pageIdentity.identity.value.source"
    :data-page-identity-title="pageTitle"
  >
    <a class="skip-link" href="#main-content">跳至主要内容</a>
    <ProductMobileNavigationDrawer
      :visible="sidebarVisible"
      :mobile="mobileViewport"
      surface-id="primary-sidebar"
      class="sidebar sidebar-nav"
      :class="sidebarClass"
      data-component="SidebarNav"
      aria-label="主导航"
      @close="closeMobileSidebar"
    >
      <nav class="workspace-activity-rail" aria-label="工作空间切换">
        <span class="workspace-activity-brand" aria-hidden="true">{{ shellLogoText }}</span>
        <ScIconButton label="业务导航" appearance="activity-rail" :class="{ active: workspacePanelMode === 'navigation' }" @click="openWorkspacePanel('navigation')">
          <ScIcon name="apps" :size="20" />
        </ScIconButton>
        <ScIconButton v-if="showPublishedApps" label="平台应用" appearance="activity-rail" :class="{ active: workspacePanelMode === 'catalog' }" @click="openWorkspacePanel('catalog')">
          <ScIcon name="briefcase" :size="20" />
        </ScIconButton>
        <ScIconButton label="公司空间：切换公司" appearance="activity-rail" :class="{ active: workspacePanelMode === 'company' }" @click="openWorkspacePanel('company')">
          <ScIcon name="building" :size="20" />
        </ScIconButton>
        <ScIconButton :label="`${recordContextSpaceLabel}：${switchRecordContextLabel}`" appearance="activity-rail" :class="{ active: workspacePanelMode === 'record' }" :disabled="!showRecordContext" @click="openWorkspacePanel('record')">
          <ScIcon :name="recordContextIcon" :size="20" />
        </ScIconButton>
      </nav>

      <div class="workspace-sidebar-panel">
        <ProductIdentity
          :logo-text="shellLogoText"
          :title="rootTitle"
          :subtitle="sidebarSubtitle"
          :show-logo="true"
          :show-close="mobileViewport"
          @close="closeMobileSidebar"
        />

        <section v-if="workspacePanelMode === 'company'" class="workspace-scope-panel" aria-labelledby="company-space-title">
          <header>
            <div><small>数据范围</small><h2 id="company-space-title">公司空间</h2></div>
            <span>{{ filteredCompanyOptions.length }}</span>
          </header>
          <ScInput v-model="companySearch" class="workspace-scope-search sc-search" appearance="navigation-search" type="search" placeholder="搜索公司" aria-label="搜索公司" />
          <div class="workspace-scope-options">
            <ScButton
              v-for="company in filteredCompanyOptions"
              :key="`company-space-${company.company_id}`"
              type="button"
              variant="ghost"
              appearance="scope-option"
              :class="{ active: company.company_id === selectedCompanyId }"
              :aria-current="company.company_id === selectedCompanyId ? 'true' : undefined"
              @click="selectCompanyScope(company.company_id)"
            >
              <span>{{ company.company_name || `公司 ${company.company_id}` }}</span>
              <small v-if="company.company_id === selectedCompanyId">当前公司</small>
            </ScButton>
            <ScInlineState v-if="!filteredCompanyOptions.length" class="record-context-empty" state="empty" label="无匹配公司" />
          </div>
        </section>

        <section v-else-if="workspacePanelMode === 'record'" class="workspace-scope-panel" aria-labelledby="record-context-space-title">
          <header>
            <div><small>{{ currentCompanyLabel || '全部公司' }}</small><h2 id="record-context-space-title">{{ recordContextSpaceLabel }}</h2></div>
            <ScButton v-if="selectedRecordContext" class="workspace-scope-clear" appearance="context-action" type="button" variant="ghost" size="small" @click="clearRecordContextSelection">{{ recordContextAllLabel }}</ScButton>
          </header>
          <div v-if="operationOptions.length" class="business-scope-segments" role="group" :aria-label="recordContextLabel">
            <ScButton
              v-for="operation in operationOptions"
              :key="`operation-${operation.operation_strategy || 'all'}`"
              type="button"
              variant="ghost"
              size="small"
              appearance="scope-segment"
              :class="{ active: operation.operation_strategy === selectedOperationStrategy }"
              :disabled="operation.disabled"
              :title="operation.disabled_reason || operationScopeLabel(operation)"
              @click.stop="changeOperationScope(operation.operation_strategy)"
            >{{ operationScopeLabel(operation) }}</ScButton>
          </div>
          <ScInput
            v-model="recordContextSearch"
            class="workspace-scope-search sc-search"
            appearance="navigation-search"
            type="search"
            :aria-label="recordContextSearchPlaceholder"
            :placeholder="recordContextSearchPlaceholder"
            @input="queueRecordContextSearch"
            @keydown.enter.prevent="submitRecordContextSearch"
          />
          <div class="workspace-scope-options">
            <ScButton
              v-for="option in recordContextOptions"
              :key="`record-context-space-${option.id}`"
              type="button"
              variant="ghost"
              appearance="scope-option"
              :class="{ active: option.id === selectedRecordContext?.id }"
              :aria-current="option.id === selectedRecordContext?.id ? 'true' : undefined"
              @click="selectRecordContext(option)"
            >
              <span>{{ recordContextOptionLabel(option) }}</span>
              <small v-if="option.code">{{ option.code }}</small>
            </ScButton>
            <ScInlineState v-if="recordContextSearching" class="record-context-empty" state="loading" label="搜索中..." />
            <ScInlineState v-else-if="recordContextError" class="record-context-empty" state="error" :label="recordContextError" />
            <ScInlineState v-else-if="!recordContextOptions.length" class="record-context-empty" state="empty" :label="recordContextEmptyText" />
          </div>
        </section>

        <section v-else-if="workspacePanelMode === 'catalog'" class="workspace-scope-panel published-apps" data-platform-app-catalog="true" aria-labelledby="platform-app-catalog-title">
          <header>
            <div><small>可访问应用</small><h2 id="platform-app-catalog-title">平台应用</h2></div>
            <span>{{ visiblePublishedApps.length }}</span>
          </header>
          <div class="published-apps__list">
            <ScButton
              v-for="app in visiblePublishedApps"
              :key="app.key"
              class="published-app"
              appearance="menu-item"
              :class="{ active: app.appId === activeAppId, 'published-app--loading': app.appId === openingAppId }"
              type="button"
              variant="ghost"
              :disabled="Boolean(openingAppId)"
              :title="app.label"
              :aria-label="app.label"
              @click="openPublishedApp(app)"
            >
              <span class="published-app__content">
                <span class="published-app__mark">{{ appMark(app) }}</span>
                <span class="published-app__label">{{ app.label }}</span>
                <small v-if="appBadge(app)">{{ appBadge(app) }}</small>
              </span>
            </ScButton>
            <ScInlineState v-if="appCatalogLoading" state="loading" label="正在同步平台应用" />
            <ScInlineState v-else-if="appCatalogError" state="error" :label="appCatalogError" />
          </div>
        </section>

        <div
          v-if="workspacePanelMode === 'navigation'"
          class="nav-shell"
          :aria-busy="initStatus === 'loading'"
          :data-navigation-state="navigationReady ? 'ready' : initStatus === 'error' ? 'error' : 'loading'"
        >
        <div v-if="!navigationReady" class="navigation-loading" role="status">
          <strong>{{ initStatus === 'error' ? '导航加载失败' : '正在加载导航...' }}</strong>
          <span>{{ initStatus === 'error' ? '请重试初始化，业务入口仍保持关闭。' : '业务入口将在权限与导航完成校验后开放。' }}</span>
        </div>
        <div v-else-if="canonicalNavigationBroken" class="navigation-loading" role="status">
          <strong>导航配置不可用</strong>
          <span>业务菜单未能完成校验，业务入口保持关闭。</span>
        </div>
        <EnterpriseSidebarCatalog
          v-else
          v-slot="{ menuSearchNodes, hasNavigation }"
          :navigation="navigationNodes"
          :search="query"
        >
          <div v-if="!hasNavigation" class="navigation-loading" role="status">
            <strong>暂无可用业务入口</strong>
            <span>当前账号或公司未获得可用的业务菜单，请联系管理员维护授权后刷新。</span>
          </div>
          <div v-else class="menu">
            <ProductSideNavigation
              :nodes="menuSearchNodes"
              :active-menu-id="activeMenuId"
              :collapsed="sidebarCompact"
              :search="query"
              :expanded-keys="session.menuExpandedKeys"
              @select="handleCanonicalSelect"
              @toggle="session.toggleMenuExpanded"
              @ensure-expanded="session.ensureMenuExpanded"
              @update:search="query = $event"
            />
          </div>
        </EnterpriseSidebarCatalog>
      </div>

        <ProductShellSidebarFooter
          :product-version="session.productVersion"
          :source-revision="session.sourceRevision"
          :compact="sidebarCompact" :show-refresh="showRefresh" :mobile="mobileViewport"
          @toggle-compact="toggleSidebarCompact" @refresh="refreshInit" @logout="logout"
        />
      </div>
    </ProductMobileNavigationDrawer>

    <ScLayout
      class="content"
      :class="{ 'content--with-activity-tabs': activityPages.length > 1 }"
      :inert="mobileViewport && mobileSidebarOpen ? true : undefined"
    >
      <ScHeader
        class="topbar sc-toolbar"
        :class="{ 'topbar--compact': activeLayout.header === 'compact', 'topbar--minimal': useMinimalTopbar, 'topbar--single-heading': showTopbarHeadline && displayBreadcrumb.length <= 1 }"
      >
        <div class="topbar-main">
          <p v-if="!useMinimalTopbar" class="eyebrow">{{ config.appBrand.name }}</p>
          <div class="topbar-title-row">
            <h1 v-if="showTopbarHeadline" class="headline">{{ pageTitle }}</h1>
          </div>
          <p v-if="!useMinimalTopbar && topbarSubtitle" class="headline-subtitle">{{ topbarSubtitle }}</p>
        </div>
        <div class="topbar-actions">
          <WorkspaceContextIndicator
            :company-label="currentCompanyLabel || '全部公司'"
            :record-subject="recordContextSubject"
            :record-label="currentRecordContextLabel"
            :record-action-label="switchRecordContextLabel"
            :record-icon="recordContextIcon"
            :show-record="showRecordContext"
            @company="openWorkspacePanel('company')"
            @record="openWorkspacePanel('record')"
          />
          <div class="topbar-account" @click.stop>
            <ScButton
              ref="roleContextTrigger"
              class="topbar-context topbar-context-trigger"
              :appearance="useMinimalTopbar ? 'account-context-compact' : 'account-context'"
              type="button"
              variant="ghost"
              size="small"
              aria-haspopup="true"
              :aria-label="`账户与岗位：${roleLabel}`"
              :title="`账户与岗位：${roleLabel}`"
              :aria-expanded="roleContextOpen"
              aria-controls="role-context-panel"
              @click="toggleRoleContext"
            >
              <ScIcon name="user" :size="16" />
              <span class="topbar-context-kicker">当前岗位</span>
              <strong>{{ roleLabel }}</strong>
              <ScIcon name="chevron-right" :size="14" class="topbar-context-caret" />
            </ScButton>
            <section
              v-if="roleContextOpen"
              id="role-context-panel"
              ref="roleContextPanel"
              class="topbar-account-panel"
              role="region"
              aria-label="当前账户信息"
              tabindex="-1"
            >
              <p class="topbar-account-name">{{ userName }}</p>
              <dl>
                <div>
                  <dt>当前岗位</dt>
                  <dd>{{ roleLabel }}</dd>
                </div>
                <div v-if="currentCompanyLabel">
                  <dt>当前公司</dt>
                  <dd>{{ currentCompanyLabel }}</dd>
                </div>
              </dl>
              <ScButton variant="ghost" size="small" type="button" @click="openApiKeyManagement">
                集成与 API Key
              </ScButton>
              <ScButton variant="ghost" size="small" type="button" @click="logout">
                退出登录
              </ScButton>
            </section>
          </div>
          <ScButton
            v-if="approvalEntry" variant="ghost" size="small" :title="approvalEntry.title"
            :aria-label="approvalEntry.title" @click="router.push(approvalEntry.route)">
            {{ approvalEntry.title }} <strong v-if="approvalEntry.count !== undefined">{{ approvalEntry.count }}</strong>
          </ScButton>
          <GlobalMessagePanel />
          <ScButton
            v-if="showMobileWorkShortcut"
            class="mobile-work-shortcut sc-btn sc-btn-sm"
            type="button"
            variant="ghost"
            size="small"
            title="我的工作"
            aria-label="我的工作"
            @click="router.push('/my-work')"
          >
            <ScIcon name="briefcase" :size="16" />
            <span class="topbar-tool-label">我的工作</span>
          </ScButton>
          <ScButton
            v-if="mobileViewport"
            ref="sidebarToggleButton"
            class="sidebar-toggle sc-btn sc-btn-sm"
            appearance="outline-action"
            type="button"
            variant="ghost"
            size="small"
            :title="mobileSidebarOpen ? '关闭菜单' : '菜单'"
            :aria-label="mobileSidebarOpen ? '关闭菜单' : '菜单'"
            aria-controls="primary-sidebar"
            :aria-expanded="sidebarVisible"
            @click="toggleSidebar"
          >
            <ScIcon name="panel-left" :size="16" />
            <span class="topbar-tool-label">{{ mobileSidebarOpen ? '关闭菜单' : '菜单' }}</span>
          </ScButton>
          <ScButton
            v-if="isConfigurationRoute"
            class="config-return sc-btn sc-btn-sm"
            type="button"
            variant="ghost"
            size="small"
            @click="returnToBusinessSurface"
          >
            返回业务办理
          </ScButton>
          <ScButton class="theme-switch" appearance="outline-action" variant="ghost" size="small" type="button" :title="`切换主题，当前${themeLabel}`" :aria-label="`切换主题，当前${themeLabel}`" @click="toggleTheme">
            <ScIcon name="sun" :size="16" />
            <span class="topbar-tool-label">主题</span>
          </ScButton>
          <ScDropdown
            :items="themeProfileOptions"
            placement="bottom-right"
            @select="(item) => setThemeProfile(item.value as ScThemeProfile)"
          >
            <template #trigger>
              <ScButton class="scene-style-trigger" variant="ghost" size="small" :title="`切换界面风格，当前${profileLabel}`" :aria-label="`切换界面风格，当前${profileLabel}`">
                <span class="scene-style-trigger__label">{{ profileLabel }}</span>
                <ScIcon name="chevron-down" :size="14" class="scene-style-picker__caret" />
              </ScButton>
            </template>
          </ScDropdown>
        </div>
      </ScHeader>

      <ScContent class="shell-content-surface">

      <ActivityPageTabs
        :pages="activityPages"
        :active-key="['home', 'scene-home'].includes(String(route.name || '')) ? '' : activeActivityPageKey"
        :activate-page="activateActivityPage"
        @activate="activateActivityPage"
        @close="closeActivityPage"
        @focus-exit="focusMainContent"
      />
      <IntentConfirmationDialog ref="activityCloseConfirmationRef" />

      <div v-if="displayBreadcrumb.length > 1" class="content-breadcrumb-row">
        <NavigationBreadcrumb :items="displayBreadcrumb" />
      </div>

      <StatusPanel
        v-if="initStatus === 'loading'"
        title="正在初始化角色首页..."
        variant="info"
      />
      <StatusPanel
        v-else-if="initStatus === 'error'"
        title="初始化失败"
        :message="initError || '未知错误'"
        :trace-id="initTraceId || undefined"
        variant="error"
        :on-retry="refreshInit"
      />
      <StatusPanel
        v-else-if="showSceneErrors"
        title="场景注册异常"
        :message="sceneErrorMessage"
        variant="error"
      />
      <StatusPanel
        v-else-if="initStatus === 'ready' && !menuCount && !routeAllowsEmptyMenu"
        title="暂无导航数据"
        message="菜单树为空，请尝试刷新初始化。"
        variant="error"
        :on-retry="refreshInit"
      />

      <main v-else id="main-content" ref="mainContentRef" class="router-host" tabindex="-1">
        <slot />
        <ProductShellContentFooter />
      </main>

      <DevContextPanel
        :visible="showHud"
        title="页面上下文"
        :entries="hudEntries"
        :actions="hudActions"
        :message="hudMessage"
      />
      </ScContent>
    </ScLayout>
  </ProductAppShell>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, ref, watch } from 'vue';
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router';
import EnterpriseSidebarCatalog from '../components/product-shell/EnterpriseSidebarCatalog.vue';
import ProductSideNavigation from '../components/product-shell/ProductSideNavigation.vue';
import { createNavigationSelectionSnapshot } from '../app/navigationSelectionCore';
import ProductAppShell from '../components/product-shell/ProductAppShell.vue';
import ProductMobileNavigationDrawer from '../components/product-shell/ProductMobileNavigationDrawer.vue';
import NavigationBreadcrumb from '../components/product-shell/NavigationBreadcrumb.vue';
import WorkspaceContextIndicator from '../components/product-shell/WorkspaceContextIndicator.vue';
import ProductIdentity from '../components/product-shell/ProductIdentity.vue';
import ActivityPageTabs from '../components/product-shell/ActivityPageTabs.vue';
import ProductShellContentFooter from '../components/product-shell/ProductShellContentFooter.vue';
import ProductShellSidebarFooter from '../components/product-shell/ProductShellSidebarFooter.vue';
import IntentConfirmationDialog from '../components/business/IntentConfirmationDialog.vue';
import StatusPanel from '../components/StatusPanel.vue';
import DevContextPanel from '../components/DevContextPanel.vue';
import GlobalMessagePanel from '../components/GlobalMessagePanel.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScDropdown from '../components/design-system/ScDropdown.vue';
import ScIcon from '../components/design-system/ScIcon.vue';
import ScIconButton from '../components/design-system/ScIconButton.vue';
import ScInput from '../components/design-system/ScInput.vue';
import ScInlineState from '../components/design-system/ScInlineState.vue';
import ScLayout from '../components/design-system/ScLayout.vue';
import ScHeader from '../components/design-system/ScHeader.vue';
import ScContent from '../components/design-system/ScContent.vue';
import { useSessionStore, type ActivityPage } from '../stores/session';
import { intentRequest } from '../api/intents';
import { getSceneByKey, getSceneRegistryDiagnostics, resolveSceneLayout } from '../app/resolvers/sceneRegistry';
import { isDeliveryModeEnabled, isHudEnabled } from '../config/debug';
import { parseSceneKeyFromQuery } from '../app/routeQuery';
import { buildRuntimeNavigationRegistry } from '../app/navigationRegistry';
import { mergeActivityRuntimeRouteQuery } from '../app/activityRuntimeQuery';
import { clearPageIdentity, usePageIdentityRuntime } from '../app/pageIdentityRuntime';
import { fetchApprovals, type ApprovalEntry } from '../api/myWork';
import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { collectionRouteAfterContextChange, holdRouteForContextNavigation, routeRequiresScopeExit } from '../app/routeContextNavigation';
import {
  applyTheme,
  nextTheme,
  persistTheme,
  type ScTheme,
  SCENE_THEME_PROFILES,
  isSceneThemeProfile,
  type ScThemeProfile,
  applyThemeProfile,
  persistThemeProfile,
} from '../styles/theme';
import { config } from '../config';
import { openAction } from '../services/action_service';
import { routeAuthorityContextAllowed, routeAuthorityEntries } from '../app/routeAuthority';
import { isAuthorizedSceneSurfaceRoute, isRecordWorkItemNavigation, resolveActionWebRoute } from '../services/actionRoutePolicy';
import { buildPageRouteTarget } from '../app/contracts/v2/pageEntry';
import { contractGapError } from '../app/contract/contractGap';
import type { BusinessScopeOperationOption, CanonicalNavigationNode, NavNode, RecordContextOption } from '@sc/schema';
import {
  exportSuggestedActionTraces,
  TRACE_BUFFER_MAX_ENTRIES,
  getLatestSuggestedActionTrace,
  getTraceUpdateEventName,
  rankSuggestedActionKinds,
  summarizeSuggestedActionTraceFilter,
} from '../services/trace';

type UnknownDict = Record<string, unknown>;
type SceneAwareNavNode = NavNode & {
  scene_key?: string;
  sceneKey?: string;
};
type PublishedApp = {
  key: string;
  label: string;
  appId: string;
  category: string;
  badges: Record<string, unknown>;
};
type WorkspacePanelMode = 'navigation' | 'catalog' | 'company' | 'record';
const RECORD_CONTEXT_CHANGED_EVENT = 'sc:record-context-changed';
const SIDEBAR_COMPACT_STORAGE_KEY = 'sc_shell_sidebar_compact';

function asDict(value: unknown): UnknownDict | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as UnknownDict;
}

function asText(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value : undefined;
}

function asInteger(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) {
    return Math.trunc(value);
  }
  const text = String(value ?? '').trim();
  if (!text) return undefined;
  const parsed = Number(text);
  if (Number.isFinite(parsed) && parsed > 0) {
    return Math.trunc(parsed);
  }
  return undefined;
}

function resolveSceneKeyFromNode(node: NavNode): string | undefined {
  const sceneNode = node as SceneAwareNavNode;
  return asText(sceneNode.scene_key) || asText(sceneNode.sceneKey) || asText(node.meta?.scene_key);
}

const session = useSessionStore();
const route = useRoute();
const router = useRouter();
const approvalEntry = ref<ApprovalEntry>();
const publishedApproval = computed(() => {
  const target = router.resolve({ name: 'scene-my-approval' });
  const entries = session.scenarioSurface?.centers.flatMap(center =>
    [...center.entries, ...center.scenarios.flatMap(scenario => scenario.entries)]) || [];
  const entry = entries.find(row => row.scene_key === target.meta.sceneKey || row.route === target.path);
  return entry && { title: entry.label, route: target.path };
});
let approvalRequest = 0;
async function refreshApprovalCount() {
  const request = ++approvalRequest;
  const epoch = currentContextEpoch();
  const entry = session.isReady && session.token ? publishedApproval.value : undefined;
  approvalEntry.value = entry;
  if (!entry) return;
  try {
    const result = await fetchApprovals({ count_only: true });
    if (request !== approvalRequest || !isCurrentContextEpoch(epoch)) return;
    approvalEntry.value = { title: result.presentation.title, route: entry.route, count: result.total };
  } catch {
    // The published menu remains usable when the count cannot be refreshed.
  }
}
watch([() => publishedApproval.value?.route, () => publishedApproval.value?.title,
  () => session.isReady, () => session.token, () => session.roleSurface?.role_code,
  () => session.recordContext?.company_id, () => session.recordContext?.selected?.id],
  refreshApprovalCount, { immediate: true });
provide('refreshApprovalCount', refreshApprovalCount);
provide('approvalEntry', approvalEntry);
const query = ref('');
const sidebarCompact = ref(false);
const mobileViewport = ref(false);
const mobileSidebarOpen = ref(false);
const sidebarToggleButton = ref<HTMLButtonElement | null>(null);
const roleContextTrigger = ref<HTMLButtonElement | null>(null);
const roleContextPanel = ref<HTMLElement | null>(null);
const workspacePanelMode = ref<WorkspacePanelMode>('navigation');
const companySearch = ref('');
const roleContextOpen = ref(false);
const recordContextSearch = ref('');
const recordContextSearching = ref(false);
const recordContextError = ref('');
const appCatalog = ref<PublishedApp[]>([]);
const appCatalogLoading = ref(false);
const appCatalogError = ref('');
const openingAppId = ref('');
let recordContextSearchTimer: ReturnType<typeof setTimeout> | null = null;
let scopeRefreshTimer: ReturnType<typeof setTimeout> | null = null;
let mobileMediaQuery: MediaQueryList | null = null;
let recordContextSearchRequestSequence = 0;
let appCatalogRequestSequence = 0;

const menuTree = computed(() => session.menuTree);
const navigationNodes = computed(() => session.navigationModel?.nodes || []);
const roleSurface = computed(() => session.roleSurface);
const shellLogoText = computed(() => config.appBrand.shellLogoText || 'SC');
const rootNode = computed(() => (menuTree.value.length === 1 ? menuTree.value[0] : null));
const navigationRootNode = computed(() => (navigationNodes.value.length === 1 ? navigationNodes.value[0] : null));
const visibleNavigationNodes = computed(() => navigationRootNode.value?.children ?? navigationNodes.value);
const menuCount = computed(() => visibleNavigationNodes.value.length);

const routeAllowsEmptyMenu = computed(() => {
  const actionId = asInteger(route.params.actionId || route.query.action_id) || 0;
  const explicitActionRoute = route.name !== 'page' && actionId > 0 && routeAuthorityEntries(session.routeAuthority).some((entry) => (
    entry.action_id === actionId && entry.menu_id === 0
  ));
  return route.meta?.adminOnly === true
    || route.path.startsWith('/admin/')
    || route.name === 'api-key-management'
    || route.name === 'page'
    || ['my-work', 'scene-my-work'].includes(String(route.name || ''))
    || isRecordWorkItemNavigation(route.name, route.params, route.query)
    || explicitActionRoute;
});
const rootTitle = computed(() => {
  const root = rootNode.value;
  const rawTitle = normalizeDeliveryText(root?.title || root?.name || root?.label || '');
  if (!rawTitle || rawTitle === '系统菜单') return config.appBrand.name || '业务工作平台';
  return rawTitle;
});
const userName = computed(() => session.user?.name ?? '访客');
const sidebarSubtitle = computed(() => {
  const context = [currentCompanyLabel.value, roleLabel.value]
    .map((item) => normalizeDeliveryText(String(item || '').trim()))
    .filter(Boolean);
  return context.join(' · ') || normalizeDeliveryText(String(config.appBrand.subtitle || '').trim()) || '企业业务工作台';
});
const roleLabel = computed(() => {
  const label = String(roleSurface.value?.role_label || '').trim();
  const code = String(roleSurface.value?.role_code || '').trim();
  if (label) return normalizeDeliveryText(label);
  if (code) return normalizeDeliveryText(code.toUpperCase());
  return '当前用户';
});
const currentCompanyLabel = computed(() => String(
  recordContext.value?.company_name
  || recordContext.value?.selected?.company_name
  || '',
).trim());
const recordContext = computed(() => session.recordContext);
const recordContextEnabled = computed(() => Boolean(recordContext.value?.enabled));
const recordContextReasonCode = computed(() => String(recordContext.value?.reason_code || '').trim());
const showRecordContext = computed(() =>
  recordContextEnabled.value || recordContextReasonCode.value !== 'RECORD_CONTEXT_MODEL_NOT_INSTALLED'
);
const selectedRecordContext = computed(() => recordContext.value?.selected ?? null);
const recordContextOptions = computed(() => recordContext.value?.options ?? []);
const companyOptions = computed(() => recordContext.value?.company_options ?? []);
const filteredCompanyOptions = computed(() => {
  const keyword = companySearch.value.trim().toLowerCase();
  if (!keyword) return companyOptions.value;
  return companyOptions.value.filter((company) => (
    String(company.company_name || company.company_id || '').toLowerCase().includes(keyword)
  ));
});
const operationOptions = computed(() => recordContext.value?.operation_options ?? []);
const selectedCompanyId = computed(() =>
  Number(recordContext.value?.company_id || selectedRecordContext.value?.company_id || 0) || 0,
);
const selectedOperationStrategy = computed(() =>
  String(recordContext.value?.operation_strategy || '').trim(),
);
const recordContextLabel = computed(() =>
  String(recordContext.value?.selector?.label || '当前范围').trim() || '当前范围'
);
const recordContextSubject = computed(() => recordContextLabel.value.replace(/^当前/, '') || '记录');
const recordContextSpaceLabel = computed(() => `${recordContextSubject.value}空间`);
const switchRecordContextLabel = computed(() => `切换${recordContextSubject.value}`);
const recordContextAllLabel = computed(() => String(recordContext.value?.selector?.all_label || '全部').trim() || '全部');
const recordContextEmptyText = computed(() => `无匹配${recordContextSubject.value}`);
const recordContextIcon = computed<'briefcase' | 'file-text' | 'folder' | 'project'>(() => {
  const icon = String(recordContext.value?.selector?.icon || '').trim();
  return ['briefcase', 'file-text', 'folder', 'project'].includes(icon)
    ? icon as 'briefcase' | 'file-text' | 'folder' | 'project'
    : 'folder';
});
const currentRecordContextLabel = computed(() => {
  if (!recordContextEnabled.value) {
    return recordContext.value?.message || '未启用';
  }
  const selected = selectedRecordContext.value;
  if (!selected) return recordContextAllLabel.value;
  return recordContextNameLabel(selected);
});
const recordContextSearchPlaceholder = computed(() =>
  String(recordContext.value?.selector?.placeholder || `搜索${recordContextSubject.value}名称`).trim()
    || `搜索${recordContextSubject.value}名称`,
);
const roleLandingPath = computed(() => session.resolveLandingPath('/'));
const initMeta = computed(() => asDict(session.initMeta));
const isTenantConfigAdmin = computed(() => session.user?.is_tenant_config_admin === true);
const isPlatformAdmin = computed(() => session.user?.is_platform_admin === true);
const visiblePublishedApps = computed(() => (isTenantConfigAdmin.value ? appCatalog.value : []));
const showPublishedApps = computed(() => isTenantConfigAdmin.value && (visiblePublishedApps.value.length > 0 || appCatalogLoading.value));
const activeAppId = computed(() => {
  return String(route.meta?.appId || '').trim();
});
const effectiveDb = computed(() => asText(initMeta.value?.effective_db) ?? 'N/A');
const navVersion = computed(() => {
  const meta = initMeta.value;
  const navMeta = asDict(meta?.nav_meta);
  const parts = asDict(meta?.parts);
  return asText(meta?.nav_version) || asText(navMeta?.menu) || asText(parts?.nav) || 'N/A';
});
const suggestedActionStamp = ref(0);
const hudMessage = ref('');
const showExtractionStats = ref(false);

const initStatus = computed(() => session.initStatus);
const navigationReady = computed(() => (
  session.isReady
  && session.initStatus === 'ready'
  && Boolean(session.routeAuthority)
));
const canonicalNavigationBroken = computed(() => navigationReady.value && !session.navigationModel);
const initError = computed(() => session.initError);
const initTraceId = computed(() => session.initTraceId);
const showSceneErrors = computed(() => import.meta.env.DEV && sceneRegistryErrors.length > 0);
const sceneRegistryErrors = getSceneRegistryDiagnostics().errors;
const routeSceneKey = computed(() => {
  const metaSceneKey = route.meta?.sceneKey as string | undefined;
  const paramSceneKey = typeof route.params.sceneKey === 'string' ? route.params.sceneKey : '';
  return metaSceneKey || paramSceneKey || parseSceneKeyFromQuery(route.query as LocationQueryRaw);
});
const routeScene = computed(() => {
  const key = routeSceneKey.value;
  if (!key) return null;
  return getSceneByKey(key);
});
const routeSceneCapabilityKeys = computed(() => {
  const scene = routeScene.value as { capabilities?: unknown } | null;
  if (!scene || !Array.isArray(scene.capabilities)) return [];
  return scene.capabilities.map((item) => String(item || "").trim()).filter(Boolean);
});
const routeSceneCapabilityGroups = computed(() => {
  const catalog = session.capabilityCatalog || {};
  const groups = new Set<string>();
  routeSceneCapabilityKeys.value.forEach((key) => {
    const meta = catalog[key];
    const groupKey = String(meta?.group_key || "").trim();
    if (groupKey) groups.add(groupKey);
  });
  return [...groups];
});
const activeLayout = computed(() => {
  const sceneKey = routeSceneKey.value;
  const scene = sceneKey ? getSceneByKey(sceneKey) : null;
  return resolveSceneLayout(scene);
});
// Canonical scene routes and legacy action routes represent the same business
// surface. Keep their shell density identical so moving navigation authority
// across one scene-key page identity cannot re-expand company, role and tool text.
const businessRouteUsesCompactTopbar = computed(() => ['scene', 'action', 'record', 'model-form'].includes(String(route.name || '')));
const routeUsesMinimalTopbar = computed(() => route.meta?.shellDensity === 'minimal');
const useMinimalTopbar = computed(() =>
  route.name === 'workbench'
  || routeUsesMinimalTopbar.value
  || isConfigurationRoute.value
  || businessRouteUsesCompactTopbar.value,
);
const compactRouteKeepsHeadline = computed(() => [
  'home',
  'menu',
  'access-denied',
].includes(String(route.name || '')));
const contentOwnsPageHeading = computed(() => route.meta?.pageHeadingOwner === 'content');
const showTopbarHeadline = computed(
  () => !contentOwnsPageHeading.value
    && !businessRouteUsesCompactTopbar.value
    && (!useMinimalTopbar.value || compactRouteKeepsHeadline.value),
);
const sidebarClass = computed(() => [
  activeLayout.value.sidebar === 'scroll' ? 'sidebar--scroll' : 'sidebar--fixed',
  sidebarCompact.value ? 'sidebar--compact' : 'sidebar--expanded',
]);
const sceneErrorMessage = computed(() => {
  if (!sceneRegistryErrors.length) {
    return '';
  }
  const sample = sceneRegistryErrors.slice(0, 3).map((err) => {
    const key = err.key ? `key=${err.key}` : `index=${err.index}`;
    return `${key} (${err.issues.join(', ')})`;
  });
  const suffix = sceneRegistryErrors.length > 3 ? ` +${sceneRegistryErrors.length - 3} more` : '';
  return `场景注册校验失败：${sample.join(' | ')}${suffix}`;
});

const menuLabel = computed(() => {
  const menuId = activeMenuId.value;
  if (!menuId) {
    return '';
  }
  const menuPath = findMenuPath(menuTree.value, menuId);
  const node = menuPath[menuPath.length - 1];
  return node?.title || node?.name || node?.label || '';
});

const hudEnabled = computed(() => isHudEnabled(route));
const isDeliveryMode = computed(() => isDeliveryModeEnabled());

function normalizeDeliveryText(input: string) {
  const source = String(input || '').trim();
  if (!source) return '';
  return source.replace(/\s*\(\d+\)\s*$/g, '');
}

function recordContextOptionLabel(option: RecordContextOption | null | undefined) {
  if (!option) return '';
  const label = recordContextNameLabel(option);
  const scope = String(option.operation_strategy_label || option.operation_strategy || '').trim();
  return scope ? `${label} · ${scope}` : label;
}

function recordContextNameLabel(option: RecordContextOption | null | undefined) {
  if (!option) return '';
  return String(option.display_name || option.name || `记录 ${option.id}`).trim();
}

function operationScopeLabel(option: BusinessScopeOperationOption | null | undefined) {
  return String(option?.operation_strategy_label || option?.operation_strategy || '').trim() || '全部';
}

function normalizePublishedApps(raw: unknown): PublishedApp[] {
  const row = asDict(raw);
  const source = Array.isArray(row?.apps) ? row.apps : [];
  return source
    .map((item, index) => {
      const app = asDict(item) || {};
      const meta = asDict(app.meta) || {};
      const appId = asText(meta.app_id) || String(app.key || '').replace(/^app:/, '').trim();
      const key = asText(app.key) || `app:${appId || index + 1}`;
      const label = resolvePublishedAppLabel(appId, asText(app.label), key);
      return {
        key,
        label,
        appId,
        category: asText(meta.category) || '',
        badges: asDict(app.badges) || {},
      };
    })
    .filter((app) => app.appId && app.label);
}

function resolvePublishedAppLabel(appId: string, rawLabel: string | undefined, key: string) {
  const backendLabel = String(rawLabel || '').trim();
  return backendLabel || String(appId || '').trim() || key;
}

async function loadPublishedApps() {
  const requestSequence = ++appCatalogRequestSequence;
  if (!session.token || session.initStatus !== 'ready' || session.user?.is_tenant_config_admin !== true) {
    appCatalog.value = [];
    appCatalogLoading.value = false;
    return;
  }
  appCatalogLoading.value = true;
  appCatalogError.value = '';
  try {
    const result = await intentRequest<unknown>({
      intent: 'app.catalog',
      params: { scene: 'web' },
      silentErrors: true,
    });
    if (requestSequence === appCatalogRequestSequence) appCatalog.value = normalizePublishedApps(result);
  } catch (err) {
    if (requestSequence === appCatalogRequestSequence) {
      appCatalog.value = [];
      appCatalogError.value = err instanceof Error ? err.message : '平台应用目录不可用';
    }
  } finally {
    if (requestSequence === appCatalogRequestSequence) appCatalogLoading.value = false;
  }
}

function appMark(app: PublishedApp) {
  const label = String(app.label || '').trim();
  return label.slice(0, 1) || '应';
}

function appBadge(app: PublishedApp) {
  const todo = Number(app.badges.todo || 0);
  if (Number.isFinite(todo) && todo > 0) return String(Math.trunc(todo));
  return '';
}

function pushRoute(path: string) {
  if (!path || !navigationReady.value) return;
  router.push(path).catch(() => {});
}

function openAppTarget(target: unknown, fallbackAppId: string) {
  const data = asDict(target);
  if (!data) return;
  const subject = String(data.subject || '').trim();
  const routePath = asText(data.route);
  if (subject === 'ui.contract' && routePath) {
    pushRoute(routePath);
    return;
  }
  if (subject === 'menu') {
    const menuId = asInteger(data.id) || asInteger(data.menu_id);
    if (menuId) pushRoute(`/m/${menuId}`);
    return;
  }
  const actionId = asInteger(data.action_id) || asInteger(data.id);
  if (subject === 'action' || actionId) {
    openAction(router, data as never, undefined);
    return;
  }
  if (fallbackAppId === 'workspace') {
    pushRoute('/');
  }
}

async function openPublishedApp(app: PublishedApp) {
  const appId = String(app.appId || '').trim();
  if (!appId || openingAppId.value) return;
  openingAppId.value = appId;
  try {
    const result = await intentRequest<unknown>({
      intent: 'app.open',
      params: {
        app: appId,
        client_type: 'web',
      },
    });
    openAppTarget(result, appId);
  } catch (err) {
    appCatalogError.value = err instanceof Error ? err.message : '应用打开失败';
  } finally {
    openingAppId.value = '';
  }
}

async function loadRecordContextOptions() {
  if (!recordContextEnabled.value) return;
  const requestSequence = ++recordContextSearchRequestSequence;
  recordContextSearching.value = true;
  recordContextError.value = '';
  try {
    await session.searchRecordContext(recordContextSearch.value);
  } catch (err) {
    if (requestSequence === recordContextSearchRequestSequence) {
      recordContextError.value = err instanceof Error ? err.message : '记录搜索失败';
    }
  } finally {
    if (requestSequence === recordContextSearchRequestSequence) recordContextSearching.value = false;
  }
}

function queueRecordContextSearch() {
  if (recordContextSearchTimer) {
    clearTimeout(recordContextSearchTimer);
  }
  recordContextSearchTimer = setTimeout(() => {
    recordContextSearchTimer = null;
    void loadRecordContextOptions();
  }, 260);
}

async function submitRecordContextSearch(event: KeyboardEvent) {
  if (event.isComposing) return;
  const target = event.currentTarget;
  if (target instanceof HTMLInputElement) {
    recordContextSearch.value = target.value;
  }
  if (recordContextSearchTimer) {
    clearTimeout(recordContextSearchTimer);
    recordContextSearchTimer = null;
  }
  await loadRecordContextOptions();
}

async function openWorkspacePanel(mode: WorkspacePanelMode) {
  if (mode === 'company') cancelScheduledScopeRefresh();
  workspacePanelMode.value = mode;
  if (mobileViewport.value) mobileSidebarOpen.value = true;
  else if (sidebarCompact.value) {
    sidebarCompact.value = false;
    persistSidebarCompact(false);
  }
  if (mode === 'company') companySearch.value = '';
  if (mode === 'record' && recordContextEnabled.value) {
    recordContextSearch.value = '';
    await loadRecordContextOptions();
  }
}

async function selectRecordContext(option: RecordContextOption) {
  const previousRecordContextId = Number(selectedRecordContext.value?.id || 0) || 0;
  const nextRecordContextId = Number(option?.id || 0) || 0;
  if (previousRecordContextId === nextRecordContextId) return;
  if (!await applyContextAndResetCollectionRoute(() => session.selectRecordContext(option))) return;
  emitRecordContextChanged(previousRecordContextId);
  workspacePanelMode.value = 'navigation';
}

async function applyContextAndResetCollectionRoute(apply: () => Promise<boolean | void>): Promise<boolean> {
  const sourceRoute = router.currentRoute.value;
  const resetRoute = collectionRouteAfterContextChange(sourceRoute);
  const release = resetRoute ? holdRouteForContextNavigation() : undefined;
  try {
    const change = apply();
    const epoch = currentContextEpoch();
    const applied = await change;
    if (applied === false || !isCurrentContextEpoch(epoch) || !session.isReady) return false;
    if (resetRoute && router.currentRoute.value === sourceRoute) {
      const resetsQuery = router.resolve(resetRoute).fullPath !== sourceRoute.fullPath;
      const failedReset = await router.replace(resetRoute).then(Boolean, () => true);
      if (failedReset && resetsQuery && isCurrentContextEpoch(epoch) && router.currentRoute.value === sourceRoute) {
        await router.replace({ ...resetRoute, query: sourceRoute.query }).catch(() => undefined);
      }
    }
    return isCurrentContextEpoch(epoch);
  } finally {
    release?.();
  }
}

async function leaveScopeSensitiveRoute(): Promise<string | null> {
  if (!routeRequiresScopeExit(route)) return '';
  const previousRoute = route.fullPath;
  await router.replace('/my-work');
  return routeRequiresScopeExit(router.currentRoute.value) ? null : previousRoute;
}

async function selectCompanyScope(companyIdValue: number) {
  cancelScheduledScopeRefresh();
  const companyId = Number(companyIdValue || 0) || null;
  if (companyId === selectedCompanyId.value) {
    workspacePanelMode.value = 'navigation';
    return;
  }
  const previousRecordContextId = Number(selectedRecordContext.value?.id || 0) || 0;
  const previousRoute = await leaveScopeSensitiveRoute();
  if (previousRoute === null) return;
  const applied = await applyContextAndResetCollectionRoute(() => session.selectBusinessScope({
    company_id: companyId,
    operation_strategy: selectedOperationStrategy.value,
  }));
  if (applied === false) {
    if (previousRoute) await router.replace(previousRoute);
    return;
  }
  workspacePanelMode.value = 'navigation';
  await nextTick();
  scheduleScopeContextChanged(previousRecordContextId);
}

async function changeOperationScope(operationStrategy: string) {
  cancelScheduledScopeRefresh();
  const normalized = String(operationStrategy || '').trim();
  if (normalized === selectedOperationStrategy.value) return;
  const previousRecordContextId = Number(selectedRecordContext.value?.id || 0) || 0;
  const previousRoute = await leaveScopeSensitiveRoute();
  if (previousRoute === null) return;
  const applied = await applyContextAndResetCollectionRoute(() => session.selectBusinessScope({
    company_id: selectedCompanyId.value || null,
    operation_strategy: normalized,
  }));
  if (applied === false) {
    if (previousRoute) await router.replace(previousRoute);
    return;
  }
  workspacePanelMode.value = 'navigation';
  await nextTick();
  scheduleScopeContextChanged(previousRecordContextId);
}

async function clearRecordContextSelection() {
  const previousRecordContextId = Number(selectedRecordContext.value?.id || 0) || 0;
  if (!previousRecordContextId) return;
  if (!await applyContextAndResetCollectionRoute(() => session.selectRecordContext(null))) return;
  emitRecordContextChanged(previousRecordContextId);
  workspacePanelMode.value = 'navigation';
}

const pageIdentity = usePageIdentityRuntime();
const pageTitle = computed(() => pageIdentity.title.value);
const topbarSubtitle = computed(() => pageIdentity.subtitle.value);

provide('pageTitle', pageTitle);
const showHud = computed(() => isPlatformAdmin.value && hudEnabled.value && !isDeliveryMode.value);
const themeMode = ref<ScTheme>('system');
const themeLabel = computed(() => (themeMode.value === 'system' ? '跟随系统' : themeMode.value === 'dark' ? '暗色' : '亮色'));
const profileMode = ref<ScThemeProfile>('enterprise-neutral');
const profileLabel = computed(() => SCENE_THEME_PROFILES.find((p) => p.id === profileMode.value)?.label ?? '企业中性');
const themeProfileOptions = computed(() => SCENE_THEME_PROFILES.map((p) => ({ value: p.id, label: p.label })));

function loadThemeProfile(): ScThemeProfile {
  try {
    const raw = localStorage.getItem('sc_theme_profile');
    if (isSceneThemeProfile(raw)) return raw;
  } catch { /* ignore */ }
  return 'enterprise-neutral';
}

function setThemeProfile(profile: ScThemeProfile): void {
  if (profile !== profileMode.value) {
    profileMode.value = profile;
    persistThemeProfile(profile);
  }
}

function loadThemeMode(): ScTheme {
  try {
    const raw = localStorage.getItem('sc_theme');
    if (raw === 'light' || raw === 'dark' || raw === 'system') return raw;
  } catch { /* ignore */ }
  return 'system';
}

function toggleTheme(): void {
  themeMode.value = nextTheme(themeMode.value);
  persistTheme(themeMode.value);
}

function loadSidebarCompact(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_COMPACT_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

function persistSidebarCompact(compact: boolean): void {
  try {
    localStorage.setItem(SIDEBAR_COMPACT_STORAGE_KEY, compact ? '1' : '0');
  } catch { /* ignore */ }
}

const sidebarVisible = computed(() => mobileViewport.value ? mobileSidebarOpen.value : true);
const showMobileWorkShortcut = computed(() => mobileViewport.value && !['my-work', 'scene-my-work'].includes(String(route.name || '')));

async function toggleRoleContext(): Promise<void> {
  roleContextOpen.value = !roleContextOpen.value;
  if (roleContextOpen.value) {
    await nextTick();
    roleContextPanel.value?.focus();
  }
}

async function closeRoleContext(restoreFocus = false): Promise<void> {
  if (!roleContextOpen.value) return;
  roleContextOpen.value = false;
  if (restoreFocus) {
    await nextTick();
    roleContextTrigger.value?.focus();
  }
}

async function closeMobileSidebar(): Promise<void> {
  const wasOpen = mobileSidebarOpen.value;
  mobileSidebarOpen.value = false;
  if (wasOpen) {
    await nextTick();
    sidebarToggleButton.value?.focus();
  }
}

function syncMobileViewport(event?: MediaQueryListEvent): void {
  const matches = event?.matches ?? mobileMediaQuery?.matches ?? false;
  mobileViewport.value = matches;
  if (!matches) mobileSidebarOpen.value = false;
}

function handleShellEscape(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return;
  if (roleContextOpen.value) void closeRoleContext(true);
  if (mobileSidebarOpen.value) closeMobileSidebar();
}

function toggleSidebar(): void {
  if (mobileViewport.value) {
    mobileSidebarOpen.value = !mobileSidebarOpen.value;
    return;
  }
  toggleSidebarCompact();
}

function toggleSidebarCompact(): void {
  sidebarCompact.value = !sidebarCompact.value;
  persistSidebarCompact(sidebarCompact.value);
}

const runtimeNavigationRegistry = computed(() =>
  buildRuntimeNavigationRegistry({
    scenes: session.scenes || [],
    capabilityCatalog: session.capabilityCatalog || {},
  })
);
const currentEntrySource = computed(() => {
  if (routeSceneKey.value) return 'scene';
  return '-';
});
const roleSceneCoverage = computed(() => {
  const candidates = Array.isArray(roleSurface.value?.scene_candidates) ? roleSurface.value?.scene_candidates || [] : [];
  const normalizedCandidates = candidates.map((item) => String(item || '').trim()).filter(Boolean);
  const sceneSet = new Set(runtimeNavigationRegistry.value.sceneEntries.map((entry) => String(entry.sceneKey || '').trim()).filter(Boolean));
  const matched = normalizedCandidates.filter((key) => sceneSet.has(key));
  const missing = normalizedCandidates.filter((key) => !sceneSet.has(key));
  return {
    total: normalizedCandidates.length,
    matchedCount: matched.length,
    missingCount: missing.length,
    missingPreview: missing.slice(0, 6).join(',') || '-',
  };
});
const latestSuggestedAction = computed(() => {
  const stamp = suggestedActionStamp.value;
  void stamp;
  return getLatestSuggestedActionTrace();
});
const latestSuggestedActionTs = computed(() => {
  const ts = latestSuggestedAction.value?.ts;
  if (!ts) return '-';
  try {
    return new Date(ts).toISOString();
  } catch {
    return String(ts);
  }
});
const extractionStats = computed(() => {
  const workspace = (session.workspaceHome && typeof session.workspaceHome === 'object')
    ? session.workspaceHome as Record<string, unknown>
    : {};
  const diagnostics = (workspace.diagnostics && typeof workspace.diagnostics === 'object')
    ? workspace.diagnostics as Record<string, unknown>
    : {};
  const stats = (diagnostics.extraction_stats && typeof diagnostics.extraction_stats === 'object')
    ? diagnostics.extraction_stats as Record<string, unknown>
    : {};
  return stats;
});

const sceneGovernanceSnapshot = computed(() => {
  const value = session.sceneGovernance;
  if (!value || typeof value !== 'object') {
    return null;
  }
  return value as Record<string, unknown>;
});

const sceneGovernanceGatesSummary = computed(() => {
  const gates = asDict(sceneGovernanceSnapshot.value?.gates);
  if (!gates) return '-';
  return [
    `orchestrator=${Boolean(gates.orchestrator_applied)}`,
    `governance=${Boolean(gates.governance_applied)}`,
    `delivery=${Boolean(gates.delivery_policy_applied)}`,
    `nav_policy_ok=${Boolean(gates.nav_policy_validation_ok)}`,
    `auto_degrade=${Boolean(gates.auto_degrade_triggered)}`,
  ].join(' | ');
});

const sceneGovernanceReasonsSummary = computed(() => {
  const reasons = asDict(sceneGovernanceSnapshot.value?.reasons);
  if (!reasons) return '-';
  const autoCodes = Array.isArray(reasons.auto_degrade_reason_codes)
    ? reasons.auto_degrade_reason_codes.map((item) => String(item || '')).filter(Boolean)
    : [];
  const resolveCodes = Array.isArray(reasons.resolve_error_codes)
    ? reasons.resolve_error_codes.map((item) => String(item || '')).filter(Boolean)
    : [];
  return `auto=[${autoCodes.join(',') || '-'}] resolve=[${resolveCodes.join(',') || '-'}]`;
});

const sceneGovernanceConsumptionSummary = computed(() => {
  const consumption = asDict(sceneGovernanceSnapshot.value?.scene_ready_consumption);
  if (!consumption) return '-';
  const enabled = Boolean(consumption.enabled);
  const sceneTypes = Number(consumption.scene_type_count || 0);
  const scenes = Number(consumption.scene_count || 0);
  const aggregate = asDict(consumption.aggregate);
  const baseRate = asDict(aggregate?.base_fact_consumption_rate);
  const surfaceRate = asDict(aggregate?.surface_nonempty_rate);
  const searchBase = Number(baseRate?.search || 0).toFixed(2);
  const actionSurface = Number(surfaceRate?.action_surface || 0).toFixed(2);
  return `enabled=${enabled} types=${sceneTypes} scenes=${scenes} base.search=${searchBase} surface.action=${actionSurface}`;
});

const hudEntries = computed(() => {
  const entries = [
  { label: 'scene_key', value: routeSceneKey.value || '-' },
  { label: 'entry_source', value: currentEntrySource.value },
  { label: 'nav_entry_total', value: runtimeNavigationRegistry.value.entries.length || 0 },
  { label: 'nav_scene_entries', value: runtimeNavigationRegistry.value.sceneEntries.length || 0 },
  { label: 'nav_cap_entries', value: runtimeNavigationRegistry.value.capabilityEntries.length || 0 },
  { label: 'role_scene_candidates', value: roleSceneCoverage.value.total || 0 },
  { label: 'role_scene_matched', value: roleSceneCoverage.value.matchedCount || 0 },
  { label: 'role_scene_missing', value: roleSceneCoverage.value.missingCount || 0 },
  { label: 'role_scene_missing_keys', value: roleSceneCoverage.value.missingPreview },
  { label: 'role_scope', value: String(roleSurface.value?.role_code || '-') },
  { label: 'requested_surface', value: String(route.query.surface || '-') },
  { label: 'scene_capability_count', value: routeSceneCapabilityKeys.value.length || 0 },
  { label: 'scene_capabilities', value: routeSceneCapabilityKeys.value.slice(0, 8).join(',') || '-' },
  { label: 'scene_capability_groups', value: routeSceneCapabilityGroups.value.join(',') || '-' },
  { label: 'menu_id', value: activeMenuId.value || '-' },
  { label: 'menu_label', value: menuLabel.value || '-' },
  { label: 'route', value: route.fullPath },
  { label: 'user', value: userName.value || '-' },
  { label: 'db', value: effectiveDb.value || '-' },
  { label: 'product_version', value: asText(initMeta.value?.product_version) || '-' },
  { label: 'source_revision', value: asText(initMeta.value?.source_revision) || '-' },
  { label: 'nav_version', value: navVersion.value || '-' },
  { label: 'model', value: asText(asDict(session.currentAction)?.model) || '-' },
  { label: 'sa_kind', value: latestSuggestedAction.value?.suggested_action_kind || '-' },
  { label: 'sa_success', value: String(latestSuggestedAction.value?.suggested_action_success ?? '-') },
  { label: 'sa_ts', value: latestSuggestedActionTs.value },
  ];
  if (sceneGovernanceSnapshot.value) {
    entries.push(
      { label: 'governance.scene_channel', value: String(sceneGovernanceSnapshot.value.scene_channel || '-') },
      { label: 'governance.runtime_source', value: String(sceneGovernanceSnapshot.value.runtime_source || '-') },
      { label: 'governance.gates', value: sceneGovernanceGatesSummary.value },
      { label: 'governance.reasons', value: sceneGovernanceReasonsSummary.value },
      { label: 'governance.scene_ready_consumption', value: sceneGovernanceConsumptionSummary.value },
    );
  }
  if (showExtractionStats.value) {
    entries.push(
      { label: 'extract.business_collections', value: String(extractionStats.value.business_collections ?? '-') },
      { label: 'extract.business_rows_total', value: String(extractionStats.value.business_rows_total ?? '-') },
      { label: 'extract.today_business', value: String(extractionStats.value.today_actions_business ?? '-') },
      { label: 'extract.today_fallback', value: String(extractionStats.value.today_actions_fallback ?? '-') },
      { label: 'extract.risk_business', value: String(extractionStats.value.risk_actions_business ?? '-') },
      { label: 'extract.risk_fallback', value: String(extractionStats.value.risk_actions_fallback ?? '-') },
    );
  }
  return entries;
});
const defaultKindActions = ['open_record', 'copy_trace', 'refresh'];
const hudActions = computed(() => [
  {
    key: 'toggle-extract-stats',
    label: showExtractionStats.value ? 'Hide extract stats' : 'Show extract stats',
    onClick: () => {
      showExtractionStats.value = !showExtractionStats.value;
      hudMessage.value = showExtractionStats.value
        ? 'Extraction stats are visible in HUD.'
        : 'Extraction stats are hidden.';
    },
  },
  { key: 'export-sa-all', label: 'Export SA all', onClick: () => exportSuggestedActionJson() },
  { key: 'export-sa-ok', label: 'Export SA ok', onClick: () => exportSuggestedActionJson({ success: true }, 'ok') },
  { key: 'export-sa-fail', label: 'Export SA fail', onClick: () => exportSuggestedActionJson({ success: false }, 'fail') },
  { key: 'export-sa-1h', label: 'Export SA 1h', onClick: () => exportSuggestedActionJson({ since_ts: sinceTsFromHours(1) }, '1h') },
  { key: 'export-sa-24h', label: 'Export SA 24h', onClick: () => exportSuggestedActionJson({ since_ts: sinceTsFromHours(24) }, '24h') },
  ...resolveKindExportActions(),
]);

function resolveKindExportActions() {
  const rankedKinds = rankSuggestedActionKinds(3).map((item) => item.kind);
  const chosenKinds = [...new Set([...rankedKinds, ...defaultKindActions])].slice(0, 3);
  return chosenKinds.map((kind) => ({
    key: `export-sa-kind-${kind}`,
    label: `Export SA ${kind}`,
    onClick: () => exportSuggestedActionJson({ kind }, `kind-${kind}`),
  }));
}

function handleTraceUpdate() {
  suggestedActionStamp.value = Date.now();
}

function closeRecordContextMenu() {
  roleContextOpen.value = false;
}

function emitRecordContextChanged(previousRecordContextId = 0, scopeChanged = false) {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(RECORD_CONTEXT_CHANGED_EVENT, {
    detail: {
      previous_record_context_id: previousRecordContextId || null,
      selected_record_context_id: selectedRecordContext.value?.id || null,
      scope_changed: scopeChanged,
    },
  }));
}

function cancelScheduledScopeRefresh() {
  if (!scopeRefreshTimer) return;
  clearTimeout(scopeRefreshTimer);
  scopeRefreshTimer = null;
}

function scheduleScopeContextChanged(previousRecordContextId = 0) {
  cancelScheduledScopeRefresh();
  // Coalesce a rapid scope switch so one page is not reloaded once per
  // intermediate company, while keeping the emitted event contract unchanged.
  scopeRefreshTimer = setTimeout(() => {
    scopeRefreshTimer = null;
    emitRecordContextChanged(previousRecordContextId, true);
  }, 500);
}

function downloadTextAsFile(filename: string, content: string, mimeType = 'application/json') {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function sanitizeExportSuffix(value: string) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '') || 'all';
}

function sinceTsFromHours(hours: number) {
  const safeHours = Math.max(1, Number(hours || 1));
  return Date.now() - safeHours * 60 * 60 * 1000;
}

function exportSuggestedActionJson(filter: { success?: boolean; kind?: string; since_ts?: number } = {}, suffix = 'all') {
  try {
    const content = exportSuggestedActionTraces({ ...filter, limit: TRACE_BUFFER_MAX_ENTRIES });
    const now = new Date().toISOString().replace(/[:.]/g, '-');
    downloadTextAsFile(`suggested-action-traces-${sanitizeExportSuffix(suffix)}-${now}.json`, content);
    const filterSummary = summarizeSuggestedActionTraceFilter(filter);
    const details = [suffix, filterSummary].filter(Boolean).join(', ');
    hudMessage.value = `Exported suggested_action traces (${details}).`;
  } catch {
    hudMessage.value = 'Failed to export suggested_action traces.';
  }
}

onMounted(() => {
  themeMode.value = loadThemeMode();
  sidebarCompact.value = loadSidebarCompact();
  applyTheme(themeMode.value);
  profileMode.value = loadThemeProfile();
  applyThemeProfile(profileMode.value);
  showExtractionStats.value = String(route.query.hud_stats || '').trim() === '1';
  void loadPublishedApps();
  if (typeof window === 'undefined') return;
  mobileMediaQuery = window.matchMedia('(max-width: 960px)');
  syncMobileViewport();
  mobileMediaQuery.addEventListener('change', syncMobileViewport);
  window.addEventListener('keydown', handleShellEscape);
  window.addEventListener(getTraceUpdateEventName(), handleTraceUpdate as (event: Event) => void);
  window.addEventListener('click', closeRecordContextMenu);
  handleTraceUpdate();
});

watch(
  () => [session.initStatus, session.token, session.recordContext?.selected?.id],
  () => {
    void loadPublishedApps();
  },
);

onUnmounted(() => {
  if (typeof window === 'undefined') return;
  mobileMediaQuery?.removeEventListener('change', syncMobileViewport);
  mobileMediaQuery = null;
  window.removeEventListener('keydown', handleShellEscape);
  window.removeEventListener(getTraceUpdateEventName(), handleTraceUpdate as (event: Event) => void);
  window.removeEventListener('click', closeRecordContextMenu);
  if (recordContextSearchTimer) {
    clearTimeout(recordContextSearchTimer);
    recordContextSearchTimer = null;
  }
  cancelScheduledScopeRefresh();
});

function findMenuPath(nodes: NavNode[], menuId?: number): NavNode[] {
  if (!menuId) {
    return [];
  }
  const walk = (items: NavNode[], parents: NavNode[] = []): NavNode[] | null => {
    for (const node of items) {
      const nextParents = [...parents, node];
      if (node.menu_id === menuId || node.id === menuId) {
        return nextParents;
      }
      if (node.children?.length) {
        const found = walk(node.children, nextParents);
        if (found) {
          return found;
        }
      }
    }
    return null;
  };
  return walk(menuTree.value, []) || [];
}

function findMenuIdBySceneKey(nodes: NavNode[], sceneKey?: string): number | undefined {
  const target = String(sceneKey || '').trim();
  if (!target) return undefined;
  const walk = (items: NavNode[]): number | undefined => {
    for (const node of items) {
      const currentSceneKey = resolveSceneKeyFromNode(node);
      if (currentSceneKey === target) {
        return asInteger(node.menu_id) || asInteger(node.id);
      }
      if (node.children?.length) {
        const matched = walk(node.children);
        if (matched) return matched;
      }
    }
    return undefined;
  };
  return walk(nodes);
}

const displayBreadcrumb = computed(() => {
  const appName = String(config.appBrand.name || '').trim();
  const seen = new Set<string>();
  const breadcrumbs = pageIdentity.breadcrumbs.value.filter((item) => {
    const label = String(item.label || '').trim();
    if (!label || label === appName || seen.has(label)) return false;
    seen.add(label);
    return true;
  });
  if (useMinimalTopbar.value && breadcrumbs.length > 1 && !breadcrumbs[0]?.to) {
    return breadcrumbs.slice(1);
  }
  return breadcrumbs;
});

const showRefresh = computed(
  () => !isDeliveryMode.value && (import.meta.env.DEV || localStorage.getItem('DEBUG_INTENT') === '1'),
);

const activeMenuId = computed(() => {
  if (route.name === 'menu') {
    return Number(route.params.menuId ?? 0) || undefined;
  }
  const fromQuery = asInteger(route.query.menu_id);
  if (fromQuery) return fromQuery;

  const activeSceneKey = String(routeSceneKey.value || '').trim();
  const fromScene = findMenuIdBySceneKey(menuTree.value, activeSceneKey);
  if (fromScene) return fromScene;

  return undefined;
});

const isConfigurationRoute = computed(() => route.path.startsWith('/admin/'));
const activityPages = computed(() => (
  isConfigurationRoute.value ? [] : session.activityPages.filter((page) => !page.settling)
));
const activeActivityPageKey = computed(() => (isConfigurationRoute.value ? '' : session.activeActivityPageKey));
const activityCloseConfirmationRef = ref<InstanceType<typeof IntentConfirmationDialog> | null>(null);
const mainContentRef = ref<HTMLElement | null>(null);

function focusMainContent() {
  void nextTick(() => mainContentRef.value?.focus());
}

function handleCanonicalSelect(node: CanonicalNavigationNode) {
  if (!navigationReady.value) return;
  if (node.state !== 'enabled' || !node.route) return;
  const route = node.route;
  const selection = createNavigationSelectionSnapshot(node.source, session.routeAuthority);
  if (!selection) return;
  const target = router.resolve(route);
  const scope = {
    companyId: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || null,
    selectedRecordId: Number(session.recordContext?.selected?.id || 0) || null,
  };
  if (!routeAuthorityContextAllowed(selection.authority, target.query, scope)) return;
  const sceneKey = String(
    selection.authority.entry_target?.scene_key
    || selection.authority.scene_key
    || selection.sceneKey
    || '',
  ).trim();
  let nextTarget: Parameters<typeof router.push>[0] = route;
  const adminRoute = resolveActionWebRoute(selection.authority);
  if (adminRoute) {
    if (target.path !== adminRoute) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'navigation.entry.admin_surface.route_consistency',
        requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
      }, `产品入口与管理面授权的路由不一致：${node.label}`);
    }
  } else if (sceneKey) {
    if (!isAuthorizedSceneSurfaceRoute(selection.authority, target)) {
      nextTarget = buildPageRouteTarget(sceneKey, target.query) as never;
    }
  } else if (node.actionId && !target.path.startsWith('/admin/')) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'navigation.entry.scene_key',
      requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
    }, `产品入口缺少已生效场景身份：${node.label}`);
  }
  query.value = '';
  closeMobileSidebar();
  router.push(nextTarget as never).catch(() => {});
}

function returnToBusinessSurface() {
  router.push(roleLandingPath.value || '/').catch(() => {});
}

async function openApiKeyManagement() {
  await closeRoleContext();
  router.push('/account/api-keys').catch(() => {});
}

let activityNavigationPending = false;

async function pushActivityRoute(target: string, authorizeDirtyPage: boolean): Promise<boolean> {
  const expected = router.resolve(target).fullPath;
  if (route.fullPath === expected) return true;
  if (authorizeDirtyPage) session.authorizeActivityPageNavigation();
  try {
    const failure = await router.push(target);
    return !failure && route.fullPath === expected;
  } catch {
    return false;
  } finally {
    if (authorizeDirtyPage) session.clearActivityPageNavigationAuthorization();
  }
}

async function navigateToActivityPage(page: ActivityPage): Promise<boolean> {
  const sourceRoute = router.currentRoute.value;
  const sourceContext = session.currentActivityRecordContextSnapshot();
  const sourceEpoch = currentContextEpoch();
  const switchingFromDirtyPage = page.key !== activeActivityPageKey.value
    && Boolean(session.activityPages.find((item) => item.key === activeActivityPageKey.value)?.dirty);
  const scopeSwitch = session.applyActivityRecordContext(page.record_context);
  const destinationEpoch = currentContextEpoch();
  const release = destinationEpoch !== sourceEpoch ? holdRouteForContextNavigation() : undefined;
  let arrived = false;
  try {
    const applied = await scopeSwitch;
    if (!applied || router.currentRoute.value !== sourceRoute || !isCurrentContextEpoch(destinationEpoch)) return false;
    arrived = await pushActivityRoute(mergeActivityRuntimeRouteQuery(page.route, page.runtime_query), switchingFromDirtyPage);
    if (arrived && session.activityPages.some((item) => item.key === page.key)) {
      session.markActivityPageActive(page.key);
    }
    return arrived;
  } finally {
    try {
      if (!arrived && destinationEpoch !== sourceEpoch && isCurrentContextEpoch(destinationEpoch)
        && router.currentRoute.value === sourceRoute) {
        await session.applyActivityRecordContext(sourceContext);
      }
    } finally {
      release?.();
    }
  }
}

async function activateActivityPage(page: ActivityPage) {
  if (activityNavigationPending || !page?.key || !page.route) return;
  activityNavigationPending = true;
  try {
    await navigateToActivityPage(page);
  } finally {
    activityNavigationPending = false;
  }
}

async function closeActivityPage(page: ActivityPage) {
  if (activityNavigationPending || !page?.key) return;
  activityNavigationPending = true;
  try {
    if (page.dirty) {
      const confirmed = await activityCloseConfirmationRef.value?.confirm({
        actionLabel: '关闭页面',
        message: `“${page.title || '当前页面'}”存在未保存修改。关闭后这些修改将丢失，是否继续？`,
      }) ?? false;
      if (!confirmed) return;
    }
    if (page.key === activeActivityPageKey.value) {
      const sourceRoute = router.currentRoute.value;
      const successor = session.nextActivityPageAfterClose(page.key);
      const arrived = successor
        ? await navigateToActivityPage(successor)
        : await pushActivityRoute(roleLandingPath.value || '/', Boolean(page.dirty));
      if (!arrived || (!successor && router.currentRoute.value === sourceRoute)) return;
    }
    session.closeActivityPage(page.key);
  } finally {
    activityNavigationPending = false;
  }
}

async function refreshInit() {
  await session.loadAppInit();
}

async function logout() {
  await session.logout();
  clearPageIdentity();
  router.push('/login');
}
</script>

<style scoped src="./AppShell.css"></style>
