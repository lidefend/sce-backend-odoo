import { inject, provide, type Ref } from 'vue';
import type { ContractV2NormalizedStore } from './types';
import { contractGapError } from '../../contract/contractGap';

export type PageContractRenderKind = 'collection' | 'form';

export type PageContractBootstrap = {
  sceneKey: string;
  actionId: number;
  menuId: number;
  model: string;
  recordId: number | null;
  viewType: string;
  renderKind: PageContractRenderKind;
  store: ContractV2NormalizedStore;
  snapshot: ContractV2NormalizedStore['snapshot'];
  traceId: string;
};

const PAGE_CONTRACT_BOOTSTRAP = Symbol('page-contract-bootstrap');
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
    'activity',
    'dashboard',
  ].includes(normalized)) {
    return 'collection';
  }
  return null;
}

export function resolveScenePageKey(value: unknown): string {
  const key = text(value);
  if (!key) return '';
  if (key.startsWith('/p/')) return key.replace(/^\/p\//, '').split(/[/?#]/, 1)[0];
  return key;
}

export function pageContractQueryHasLegacyIdentity(query: Record<string, unknown>): boolean {
  return PAGE_ROUTE_IDENTITY_QUERY_KEYS.some((key) => Object.prototype.hasOwnProperty.call(query, key));
}

export function sanitizePageContractQuery(query: Record<string, unknown>): Record<string, unknown> {
  const pageQuery = { ...query };
  PAGE_ROUTE_IDENTITY_QUERY_KEYS.forEach((key) => {
    delete pageQuery[key];
  });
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
): void {
  provide(PAGE_CONTRACT_BOOTSTRAP, bootstrap);
}

export function usePageContractBootstrap(): Ref<PageContractBootstrap | null> | null {
  return inject<Ref<PageContractBootstrap | null> | null>(PAGE_CONTRACT_BOOTSTRAP, null);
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
