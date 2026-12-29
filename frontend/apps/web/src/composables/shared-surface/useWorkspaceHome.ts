import { computed, inject, type Ref, onScopeDispose, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import type { NavNode } from '@sc/schema';
import { fetchMyWorkSummary, type ApprovalEntry, type ProductMyWorkItem, type ProductMyWorkWorkspace } from '../../api/myWork';
import { currentContextEpoch, isCurrentContextEpoch } from '../../app/contextEpoch';
import { usePageContract } from '../../app/pageContract';
import { activityPageBelongsToCompany } from '../../app/activityPageRetention';
import { mergeWorkspaceNavigationLinks, resolveWorkspaceNavigationLink } from '../../app/workspaceHomeNavigation';
import { buildPagePath } from '../../app/contracts/v2/pageEntry';
import { resolveProductMyWorkDetail } from '../../app/presentation/productMyWorkPresentation';
import {
  isProductCapabilityCatalogGap,
  projectLoginHomeBlocks,
} from '../../app/productCapabilityCatalogProjection';
import type { ProductCapabilityLoginHomeBlock } from '../../api/productCapabilityCatalog';
import { useSessionStore } from '../../stores/session';

type SurfaceLink = { key: string; label: string; detail: string; route: string };
type SurfaceTask = SurfaceLink & { kind: string; recordId: number; state: ProductMyWorkItem['state']; facts: ProductMyWorkItem['facts']; amount?: ProductMyWorkItem['facts'][number] };
type SurfaceCount = { key: string; label: string; value: number };
type HomeRiskItem = { key: string; label: string; detail: string; route: string; tone: string; actionLabel: string };
type HomeObjectItem = {
  key: string;
  label: string;
  detail: string;
  route: string;
  state: string;
  reason: string;
  kind: string;
  model: string;
  recordId: number;
  amountDisplay: string;
};

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function productRoute(sceneKey: unknown, route: unknown, query: Record<string, unknown> = {}): string {
  const key = text(sceneKey);
  if (key) return buildPagePath(key, query);
  const raw = text(route);
  if (raw.startsWith('/p/') || raw.startsWith('/admin/') || raw.startsWith('/m/') || raw === '/my-work' || raw === '/') return raw;
  return '';
}

function topNodes(nodes: NavNode[]): NavNode[] {
  return nodes.length === 1 && nodes[0]?.children?.length ? nodes[0].children : nodes;
}

function taskLink(item: ProductMyWorkItem, approval?: ApprovalEntry): SurfaceTask | null {
  const detail = resolveProductMyWorkDetail(item);
  const origin = item.target?.work_item_origin;
  const route = origin && approval ? approval.route + '?work_item_id=' + origin.id : detail?.route || '/my-work';
  const label = text(item.record?.label);
  if (!label) return null;
  return {
    key: text(item.key) || route,
    label,
    detail: [text(item.business_type), text(item.state?.label)].filter(Boolean).join(' · '),
    route,
    kind: text(item.business_type),
    recordId: detail?.recordId || 0,
    state: item.state,
    facts: [],
    amount: (item.facts || []).find((fact) => fact.field_group !== 'audit' && fact.display_role === 'money'),
  };
}

export function useWorkspaceHome() {
  const router = useRouter();
  const approval = inject<Ref<ApprovalEntry | undefined>>('approvalEntry');
  const session = useSessionStore();
  const pageContract = usePageContract('home');
  const loading = ref(false);
  const error = ref('');
  const unsupported = ref(false);
  const workWorkspace = ref<ProductMyWorkWorkspace | null>(null);
  const catalogLoading = ref(false);
  const catalogError = ref('');
  const catalogGap = ref('');
  const loginBlocks = ref<ProductCapabilityLoginHomeBlock[]>([]);
  let loadRequestSequence = 0;
  let catalogRequestSequence = 0;
  let disposed = false;

  const pageProfile = computed(() => pageContract.contract.value?.page_orchestration?.page || {});
  const title = computed(() => text(pageProfile.value.title) || pageContract.text('title', '首页'));
  const subtitle = computed(() => text(pageProfile.value.subtitle) || pageContract.text('subtitle', '查看当前账号可处理的事项和可用入口。'));
  const taskSection = computed(() => workWorkspace.value?.sections.find((section) => section.key === 'todo') || null);
  const tasks = computed<SurfaceTask[]>(() => (taskSection.value?.items || [])
    .map(item => taskLink(item, approval?.value))
    .filter((item): item is SurfaceTask => Boolean(item))
    .slice(0, 3));
  const summaries = computed<SurfaceCount[]>(() => (workWorkspace.value?.sections || [])
    .map((section) => ({ key: section.key, label: section.label, value: section.count }))
    .slice(0, 4));
  const quickLinks = computed<SurfaceLink[]>(() => {
    const workspaceLinks = (workWorkspace.value?.presentation.quick_links || [])
      .map((item) => ({
        key: text(item.key) || text(item.route),
        label: text(item.label),
        detail: text(item.detail),
        route: productRoute(item.scene_key, item.route),
      }))
      .filter((item) => text(item.route) && text(item.label));
    // The server surface already combines publication, company enablement and
    // native authority. Business keys must not be filtered by the legacy entry registry.
    if (session.scenarioSurface) {
      const navigationLinks = session.scenarioSurface.centers.flatMap(center => center.scenarios)
        .flatMap(scenario => {
          const entry = scenario.entries[0];
          return entry ? [{ key: scenario.key, label: scenario.name, detail: entry.label, route: productRoute(entry.scene_key, entry.route) }] : [];
        });
      const horizontalLinks = session.scenarioSurface.centers.flatMap(center => center.entries).map(entry => ({
        key: entry.menu_xmlid, label: entry.label, detail: '', route: productRoute(entry.scene_key, entry.route),
      }));
      return mergeWorkspaceNavigationLinks([...navigationLinks, ...horizontalLinks], workspaceLinks).slice(0, 7);
    }
    const candidateSceneKeys = new Set(scenarioCandidateSceneKeys.value);
    const navigationLinks = topNodes(session.menuTree)
      .filter((node) => {
        if (!scenarioProjectionLoaded.value) return false;
        const meta = node.meta && typeof node.meta === 'object' ? node.meta as Record<string, unknown> : {};
        const sceneKey = text(node.scene_key || node.sceneKey || meta.scene_key || meta.sceneKey);
        if (!sceneKey) return true;
        return candidateSceneKeys.has(sceneKey);
      })
      .map(resolveWorkspaceNavigationLink)
      .filter((item): item is SurfaceLink => Boolean(item));
    return mergeWorkspaceNavigationLinks(navigationLinks, workspaceLinks)
      .slice(0, 7);
  });
  const recentItems = computed<SurfaceLink[]>(() => {
    const companyId = Number(session.recordContext?.company_id || 0);
    return session.activityPages
      .filter((page) => page.route && page.title && activityPageBelongsToCompany(page, companyId))
      .sort((left, right) => right.last_active_at - left.last_active_at)
      .slice(0, 4)
      .map((page) => ({ key: page.key, label: page.title, detail: '', route: page.route }));
  });
  const riskItems = computed<HomeRiskItem[]>(() => session.workspaceRiskAlertRows
    .map((row) => ({
      key: row.id,
      label: row.title,
      detail: row.description,
      route: productRoute(row.sceneKey, row.path, row.query),
      tone: row.tone,
      actionLabel: row.actionLabel,
    }))
    .filter((item) => Boolean(item.label))
    .slice(0, 4));
  const objectItems = computed<HomeObjectItem[]>(() => session.workspaceHomeObjectRows
    .map((row) => ({
      key: row.key || row.id,
      label: row.title,
      detail: [row.kindLabel, row.subtitle, row.stateLabel, row.amountDisplay].filter(Boolean).join(' · '),
      route: productRoute(row.sceneKey, row.route, { record_id: row.recordId || undefined }),
      state: row.state,
      reason: row.reason,
      kind: row.kind,
      model: row.model,
      recordId: row.recordId,
      amountDisplay: row.amountDisplay,
    }))
    .filter((item) => Boolean(item.label))
    .slice(0, 6));
  const myObjectsTitle = computed(() => text(session.workspaceHome?.layout?.texts?.['my_objects.title']));
  const myObjectsEmpty = computed(() => text(session.workspaceHome?.layout?.texts?.['my_objects.empty']));
  const scenarioCandidateSceneKeys = computed<string[]>(() => {
    if (session.scenarioSurface) {
      return session.scenarioSurface.centers.flatMap(center => center.scenarios.map(scenario => scenario.key));
    }
    const projection = session.workspaceScenarioProjection;
    if (!projection) return [];
    return projection.rows
      .filter((row) => row.workspace_candidate)
      .map((row) => row.scene_key)
      .filter(Boolean);
  });
  const scenarioProjectionLoaded = computed(() => session.workspaceScenarioProjection !== null);

  async function loadCatalog() {
    const request = ++catalogRequestSequence;
    const epoch = currentContextEpoch();
    const token = session.token;
    const current = () => !disposed && request === catalogRequestSequence
      && token === session.token && isCurrentContextEpoch(epoch);
    if (!session.token || session.initStatus !== 'ready') {
      loginBlocks.value = [];
      return;
    }
    catalogLoading.value = true;
    catalogError.value = '';
    catalogGap.value = '';
    try {
      const catalog = await session.loadProductCapabilityHomeCatalog();
      if (!current()) return;
      loginBlocks.value = projectLoginHomeBlocks(catalog);
    } catch (err) {
      if (!current()) return;
      loginBlocks.value = [];
      if (isProductCapabilityCatalogGap(err)) {
        catalogGap.value = String(err.message || '');
      } else {
        catalogError.value = pageContract.text('load_error', '当前页面暂时无法加载，请稍后重试。');
      }
    } finally {
      if (current()) catalogLoading.value = false;
    }
  }

  async function load() {
    const requestSequence = ++loadRequestSequence;
    const catalogRequest = ++catalogRequestSequence;
    catalogLoading.value = false;
    catalogError.value = '';
    catalogGap.value = '';
    if (!session.token || session.initStatus !== 'ready') {
      session.invalidateWorkspaceScenarioProjection();
      workWorkspace.value = null;
      loginBlocks.value = [];
      loading.value = false;
      error.value = '';
      return;
    }
    const navMeta = ((session.initMeta as Record<string, unknown> | null)?.nav_meta ?? {}) as Record<string, unknown>;
    if (navMeta.platform_minimum_surface === true) {
      workWorkspace.value = null;
      error.value = '';
      unsupported.value = true;
      loginBlocks.value = [];
      return;
    }
    const requestEpoch = currentContextEpoch();
    const ownsLoad = () => !disposed && requestSequence === loadRequestSequence
      && isCurrentContextEpoch(requestEpoch);
    loading.value = true;
    catalogLoading.value = true;
    error.value = '';
    unsupported.value = false;
    workWorkspace.value = null;
    if (!session.scenarioSurface) {
      void session.loadWorkspaceScenarioProjection().catch(() => {
        // Fail-closed: a failed projection must not expand home entries.
      });
    }
    try {
      const [result] = await Promise.all([
        fetchMyWorkSummary(undefined, undefined, { page: 1, sortBy: 'priority', sortDir: 'desc' }),
        session.loadWorkspaceHomeOnDemand(),
      ]);
      if (ownsLoad()) workWorkspace.value = result.product_workspace || null;
    } catch (err) {
      if (ownsLoad()) {
        if (text((err as { reasonCode?: unknown } | null)?.reasonCode) === 'INTENT_NOT_FOUND') {
          unsupported.value = true;
        } else {
          error.value = pageContract.text('load_error', '当前页面暂时无法加载，请稍后重试。');
        }
      }
    } finally {
      if (ownsLoad()) {
        loading.value = false;
        // The access catalogue only feeds the secondary home section. Keep it
        // behind the first home read and discard pending work on navigation.
        if (catalogRequest === catalogRequestSequence) void loadCatalog();
      }
    }
  }

  async function navigate(route: string) {
    if (route) await router.push(route);
  }

  watch(
    [
      () => session.token,
      () => session.initStatus,
      () => session.recordContext?.company_id,
      () => session.recordContext?.selected?.id,
    ],
    () => { void load(); },
    { immediate: true },
  );

  onScopeDispose(() => {
    disposed = true;
    loadRequestSequence += 1;
    catalogRequestSequence += 1;
  });

  return {
    title,
    subtitle,
    tasks,
    summaries,
    quickLinks,
    scenarioCandidateSceneKeys,
    recentItems,
    riskItems,
    objectItems,
    myObjectsTitle,
    myObjectsEmpty,
    loading,
    error,
    unsupported,
    loginBlocks,
    catalogLoading,
    catalogError,
    catalogGap,
    load,
    loadCatalog,
    navigate,
  };
}
