import { computed, inject, provide, type Ref } from 'vue';
import { useRoute } from 'vue-router';
import { resolveActivityRouteKey } from '../../activityPageCacheIdentity';
import type { ContractV2NormalizedStore } from './types';
import { contractGapError, frontendCapabilityGap } from '../../contract/contractGap';
import type { TakeCreateDefaultsRead } from '../../runtime/contractFormDataRuntime';

export type PageContractRenderKind = 'collection' | 'form';

export type PageContractBootstrap = {
  activityKey: string;
  sceneKey: string;
  actionId: number;
  menuId: number;
  model: string;
  recordId: number | null;
  viewType: string;
  requestedViewType?: string;
  renderKind: PageContractRenderKind;
  store: ContractV2NormalizedStore;
  snapshot: ContractV2NormalizedStore['snapshot'];
  traceId: string;
  takeCreateDefaultsRead?: TakeCreateDefaultsRead;
};

type ScenePageContractRead = (revalidate?: boolean) => Promise<PageContractBootstrap | null>;

const PAGE_CONTRACT_BOOTSTRAP = Symbol('page-contract-bootstrap');
const SCENE_PAGE_CONTRACT_READ = Symbol('scene-page-contract-read');
const PAGE_ROUTE_IDENTITY_QUERY_KEYS = [
  'scene',
  'scene_key',
  'sceneKey',
  'scene_label',
  'menu_id',
  'action_id',
  'model',
  'view_id',
  'viewId',
] as const;

function text(value: unknown): string {
  if (Array.isArray(value)) return String(value[0] ?? '').trim();
  return String(value ?? '').trim();
}

function positiveInteger(value: unknown): number {
  const parsed = Number(value || 0);
  if (!Number.isFinite(parsed) || parsed <= 0) return 0;
  return Math.trunc(parsed);
}

export function resolvePageContractRenderKind(viewType: unknown): PageContractRenderKind | null {
  const normalized = text(viewType).toLowerCase();
  if (normalized === 'form') return 'form';
  if ([
    'list',
    'tree',
    'kanban',
    'pivot',
    'graph',
    'calendar',
    'gantt',
    'hierarchy',
    'activity',
    'dashboard',
  ].includes(normalized)) {
    return 'collection';
  }
  return null;
}

export function normalizeScenePageViewType(value: unknown): string {
  const type = text(value).toLowerCase();
  return type === 'list' ? 'tree' : type;
}

// This hint is for warming code only. The admitted contract selects the view.
export function resolveSceneRendererWarmHint(query: Record<string, unknown>): string {
  return hasRecordPageRequest(query) ? 'form' : normalizeScenePageViewType(query.view_mode);
}

export function resolveScenePageView(
  snapshot: PageContractBootstrap['snapshot'],
  requestedViewType = '',
): { viewType: string; renderKind: PageContractRenderKind } {
  const viewType = normalizeScenePageViewType(snapshot.pageInfo.viewType);
  const requested = normalizeScenePageViewType(requestedViewType);
  if (!viewType || (requested && viewType !== requested)) {
    throw contractGapError({
      kind: 'contract_defect',
      failureClass: 'contract_mismatch',
      missing: 'pageInfo.viewType',
      requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
    }, `页面契约视图与当前入口请求不一致：${requested || '<default>'} → ${viewType || '<empty>'}`);
  }
  const renderKind = resolvePageContractRenderKind(viewType);
  const viewSet = snapshot.nativeActionContract?.viewSet;
  const active = viewSet?.orderedViews.find((row) => normalizeScenePageViewType(row.viewType) === viewType);
  if (viewSet && (!active || active.projectionStatus !== 'ready')) {
    throw contractGapError({
      kind: 'contract_defect',
      failureClass: 'contract_mismatch',
      missing: 'nativeActionContract.viewSet.orderedViews',
      requiredDeclarationLayer: 'P0:smart_core:native_action_view_set',
    }, `视图 ${viewType} 暂无可用契约投影${active?.reasonCode ? `（${active.reasonCode}）` : ''}`);
  }
  if (!renderKind || active?.rendererStatus === 'unsupported' || active?.rendererStatus === 'unknown') {
    throw frontendCapabilityGap({
      semanticType: viewType,
      missing: `renderer:${viewType}`,
      requiredImplementationLayer: 'P0:frontend:implementation_registry',
    }, `当前 Web 端暂不能呈现视图 ${viewType}${active?.reasonCode ? `（${active.reasonCode}）` : ''}`);
  }
  return { viewType, renderKind };
}

export function resolveScenePageKey(value: unknown): string {
  const key = text(value);
  if (!key) return '';
  if (key.startsWith('/p/')) return key.replace(/^\/p\//, '').split(/[/?#]/, 1)[0];
  return key;
}

export function pageContractQueryHasLegacyIdentity(query: Record<string, unknown>): boolean {
  return PAGE_ROUTE_IDENTITY_QUERY_KEYS.some((key) => Object.prototype.hasOwnProperty.call(query, key))
    || (normalizeScenePageViewType(query.view_mode) !== '' && hasRecordPageRequest(query));
}

export function workItemActionOrigin(query: Record<string, unknown>) {
  if (query.work_item_id === undefined && query.work_item_source === undefined) return undefined;
  return { source: String(query.work_item_source || ''), id: Number(query.work_item_id || 0) };
}

export function hasRecordPageRequest(query: Record<string, unknown>): boolean {
  return Boolean(text(query.record_id))
    || ['create', 'edit', 'readonly'].includes(text(query.render_profile));
}

export function sanitizePageContractQuery(query: Record<string, unknown>): Record<string, unknown> {
  const pageQuery = { ...query };
  PAGE_ROUTE_IDENTITY_QUERY_KEYS.forEach((key) => {
    delete pageQuery[key];
  });
  // A carried collection preference cannot select the view of a record page.
  if (hasRecordPageRequest(pageQuery)) delete pageQuery.view_mode;
  return pageQuery;
}

export function buildPageRouteTarget(sceneKey: unknown, query: Record<string, unknown> = {}) {
  const key = resolveScenePageKey(sceneKey);
  if (!key) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'navigation.entry.scene_key',
      requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
    }, '产品页面目标缺少已生效场景身份');
  }
  return {
    name: 'page',
    params: { sceneKey: key },
    query: sanitizePageContractQuery(query),
  };
}

export function buildPagePath(sceneKey: unknown, query?: unknown): string {
  const pageQuery: Record<string, unknown> = {};
  if (typeof query === 'string') {
    const raw = query.trim().replace(/^\?+/, '');
    if (raw) {
      new URLSearchParams(raw).forEach((value, key) => {
        const current = pageQuery[key];
        if (current === undefined) pageQuery[key] = value;
        else if (Array.isArray(current)) current.push(value);
        else pageQuery[key] = [String(current), value];
      });
    }
  } else if (query && typeof query === 'object' && !Array.isArray(query)) {
    Object.assign(pageQuery, query);
  }
  const target = buildPageRouteTarget(sceneKey, pageQuery) as {
    name: string;
    params: { sceneKey: string };
    query: Record<string, unknown>;
  };
  const basePath = `/p/${encodeURIComponent(target.params.sceneKey)}`;
  const params = new URLSearchParams();
  Object.entries(target.query).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    if (Array.isArray(value)) {
      value.forEach((item) => {
        if (item !== undefined && item !== null && item !== '') params.append(key, String(item));
      });
      return;
    }
    params.set(key, String(value));
  });
  const serialized = params.toString();
  return serialized ? `${basePath}?${serialized}` : basePath;
}

export function providePageContractBootstrap(
  bootstrap: Ref<PageContractBootstrap | null>,
  read: ScenePageContractRead,
): void {
  provide(PAGE_CONTRACT_BOOTSTRAP, bootstrap);
  provide(SCENE_PAGE_CONTRACT_READ, read);
}

export function usePageContractBootstrap(): Ref<PageContractBootstrap | null> | null {
  return inject<Ref<PageContractBootstrap | null> | null>(PAGE_CONTRACT_BOOTSTRAP, null);
}

export function useScenePageContractReader(): ScenePageContractRead {
  const bootstrap = usePageContractBootstrap();
  const read = inject<ScenePageContractRead | null>(SCENE_PAGE_CONTRACT_READ, null);
  let consumed: PageContractBootstrap | null = null;

  return async (revalidate = true) => {
    const current = bootstrap?.value;
    if (!current || !read) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'scene.page.bootstrap',
        requiredDeclarationLayer: 'P0:frontend:ContractPageRoute',
      }, '当前页面缺少 Scene 契约');
    }
    const snapshot = current === consumed ? await read(revalidate) : current;
    if (snapshot) consumed = snapshot;
    return snapshot;
  };
}

export function useOwnedPageContractActivityKey(
  bootstrap: Ref<PageContractBootstrap | null> | null,
  selectedRecordId: () => unknown,
) {
  const route = useRoute();
  return computed(() => {
    const owner = bootstrap?.value?.activityKey;
    if (!owner) return '';
    const current = resolveActivityRouteKey({
      routeName: route.name,
      params: route.params,
      query: route.query,
      meta: route.meta,
      selectedRecordId: selectedRecordId(),
    });
    return current === owner ? owner : '';
  });
}

export function sceneContractActionIdentity(snapshot: ContractV2NormalizedStore['snapshot']): {
  actionId: number;
  menuId: number;
  model: string;
} {
  const envelope = snapshot.sceneEnvelope;
  const nativeTarget = (
    envelope?.nativeTarget && typeof envelope.nativeTarget === 'object'
      ? envelope.nativeTarget
      : {}
  ) as Record<string, unknown>;
  const model = text(snapshot.pageInfo.model);
  const nativeModel = text(nativeTarget.model);
  if (text(snapshot.pageInfo.viewType).toLowerCase() === 'form' && (!model || (nativeModel && nativeModel !== model))) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'pageInfo.model',
      requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
    }, '表单契约模型缺失或与原生动作目标不一致');
  }
  return {
    actionId: positiveInteger(nativeTarget.actionId || nativeTarget.action_id),
    menuId: positiveInteger(nativeTarget.menuId || nativeTarget.menu_id),
    model,
  };
}
