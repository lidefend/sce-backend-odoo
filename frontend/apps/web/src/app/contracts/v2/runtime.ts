import type {
  ContractV2ActionRule,
  ContractV2Dictionary,
  ContractV2NormalizedStore,
  ContractV2RuntimeContract,
  ContractV2Snapshot,
} from './types';

export interface ContractV2RuntimeActionPlan {
  action: ContractV2ActionRule;
  params: ContractV2Dictionary;
}

export interface ContractV2RuntimeDataSourcePlan {
  dataKey: string;
  source: ContractV2Dictionary;
  params: ContractV2Dictionary;
}

/**
 * A snapshot policy explicitly permits local snapshot reuse. `etag` requires a
 * server revalidation round-trip and `none` forbids reuse, so neither may enter
 * the in-memory snapshot cache.
 */
export function permitsContractV2SnapshotReuse(runtime: ContractV2RuntimeContract): boolean {
  return runtime.cachePolicy === 'snapshot';
}

export function requiresContractV2EtagRevalidation(runtime: ContractV2RuntimeContract): boolean {
  return runtime.cachePolicy === 'etag';
}

export interface ContractV2EtagRevalidationRequest {
  actionId: number;
  viewId?: number;
  viewType?: string;
  recordId?: number;
  renderProfile?: string;
  hasConfigurationPreview: boolean;
}

function normalizedCollectionViewType(value: unknown): 'tree' | '' {
  const normalized = String(value || '').trim().toLowerCase();
  return normalized === 'tree' || normalized === 'list' ? 'tree' : '';
}

function usableContractEtag(value: unknown): string {
  const etag = String(value || '').trim();
  if (!etag || etag.length > 512) return '';
  for (const char of etag) {
    const code = char.charCodeAt(0);
    if (code <= 0x20 || code === 0x7f) return '';
  }
  return etag;
}

export function supportsContractV2SceneCreateRevalidation(
  snapshot: ContractV2Snapshot,
  request: ContractV2EtagRevalidationRequest,
): boolean {
  if (!requiresContractV2EtagRevalidation(snapshot.runtimeContract) || !usableContractEtag(snapshot.meta?.etag)) return false;
  if (request.recordId || request.hasConfigurationPreview || request.viewId) return false;
  if (request.viewType && request.viewType !== 'form') return false;
  if (request.renderProfile && request.renderProfile !== 'create') return false;
  const target = snapshot.sceneEnvelope?.nativeTarget;
  return Boolean(target && target.actionId > 0 && target.menuId > 0
    && snapshot.pageInfo.viewType === 'form' && snapshot.pageInfo.model === target.model
    && snapshot.statusContract.globalStatus.effectiveRenderProfile === 'create'
    && !snapshot.dataContract.mainData?.id);
}

/**
 * First-batch collection admission is deliberately narrower than
 * `!recordId`: the action identity, active native view, collection role,
 * renderer readiness, revision policy and preview context must all agree.
 */
export function supportsContractV2CollectionEtagRevalidation(
  snapshot: ContractV2Snapshot,
  request: ContractV2EtagRevalidationRequest,
): boolean {
  if (!requiresContractV2EtagRevalidation(snapshot.runtimeContract)) return false;
  if (!usableContractEtag(snapshot.meta?.etag)) return false;
  if (!Number.isInteger(request.actionId) || request.actionId <= 0) return false;
  if (Number(request.recordId || 0) > 0) return false;
  if (['create', 'edit'].includes(String(request.renderProfile || '').trim().toLowerCase())) return false;
  if (request.hasConfigurationPreview) return false;

  const requestedView = normalizedCollectionViewType(request.viewType);
  if (request.viewType && !requestedView) return false;
  if (!normalizedCollectionViewType(snapshot.pageInfo?.viewType)) return false;

  const native = snapshot.nativeActionContract;
  if (!native || native.identity?.actionType !== 'ir.actions.act_window') return false;
  if (Number(native.identity.actionId || 0) !== request.actionId) return false;
  if (String(native.identity.model || '').trim() !== String(snapshot.pageInfo.model || '').trim()) {
    return false;
  }

  const activeView = normalizedCollectionViewType(native.viewSet?.activeViewType);
  if (!activeView || (requestedView && requestedView !== activeView)) return false;
  const active = native.viewSet.orderedViews.find(
    (view) => normalizedCollectionViewType(view.viewType) === activeView,
  );
  if (
    !active
    || active.surfaceRole !== 'collection'
    || active.projectionStatus !== 'ready'
    || active.rendererStatus !== 'ready'
    || active.selectable !== true
  ) {
    return false;
  }
  if (Number(request.viewId || 0) > 0 && Number(active.viewId || 0) !== Number(request.viewId)) {
    return false;
  }
  return true;
}

export function resolveContractV2ActionPlan(
  store: ContractV2NormalizedStore,
  actionId: string,
  params: ContractV2Dictionary = {},
): ContractV2RuntimeActionPlan | null {
  const action = store.actionsById.get(actionId);
  if (!action) return null;
  return { action, params };
}

export function resolveContractV2DataSourcePlan(
  store: ContractV2NormalizedStore,
  dataKey: string,
  params: ContractV2Dictionary = {},
): ContractV2RuntimeDataSourcePlan | null {
  const source = store.snapshot.dataContract.dataSource[dataKey];
  if (!source) return null;
  return { dataKey, source, params };
}
