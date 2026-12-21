import { intentRequestRaw } from '../../../api/intents';
import { resolveModelContractRenderProfile } from '../../../api/modelContractProfile';
import { hasConfigurationPreviewContext } from '../../../api/configurationPreview';
import { currentContextEpoch, isCurrentContextEpoch } from '../../contextEpoch';
import { useSessionStore } from '../../../stores/session';
import { decodeContractV2Snapshot } from './schema';
import { createContractV2Store } from './store';
import { markCreateTiming } from '../../performance/startupTiming';
import { CONTRACT_V2_CLIENT_CAPABILITIES } from './clientCapabilities';
import {
  decodeContractCarrierCapabilities,
  type ContractCarrierCapabilities,
} from './carrierCapabilities';
import {
  permitsContractV2SnapshotReuse,
  requiresContractV2EtagRevalidation,
  supportsContractV2CollectionEtagRevalidation,
  supportsContractV2SceneCreateRevalidation,
} from './runtime';
import type { ContractV2Dictionary, ContractV2NormalizedStore, ContractV2Snapshot } from './types';

export interface ContractV2LoadOptions {
  workItemOrigin?: { source: string; id: number };
  actionId?: number | null;
  sceneKey?: string | null;
  menuId?: number | null;
  viewId?: number | null;
  recordId?: number;
  viewType?: string;
  renderProfile?: 'create' | 'edit' | 'readonly';
  surface?: 'user' | 'native' | 'hud';
  sourceMode?: string;
  context?: ContractV2Dictionary;
  contextRaw?: string;
  previewToken?: string | null;
  previewRoleKey?: string | null;
  initializeCreate?: boolean;
}

export interface ContractV2LoadResult {
  snapshot: ContractV2Snapshot;
  store: ContractV2NormalizedStore;
  traceId: string;
  rawBody?: unknown;
  carrierCapabilities?: ContractCarrierCapabilities;
}

type CachedContractV2LoadResult = Omit<ContractV2LoadResult, 'store'>;
type ContractCacheEntry =
  | { policy: 'snapshot'; expiresAt: number; result: CachedContractV2LoadResult }
  | { policy: 'etag'; etag: string; result: CachedContractV2LoadResult };
type ContractV2LoadResponse =
  | { kind: 'full'; result: ContractV2LoadResult }
  | { kind: 'notModified'; traceId: string; etag: string };

const CREATE_CONTRACT_CACHE_TTL_MS = 30_000;
const CREATE_CONTRACT_CACHE_MAX_ENTRIES = 16;
const contractCache = new Map<string, ContractCacheEntry>();

export function clearContractV2Cache(): void {
  contractCache.clear();
}

function cloneJson<T>(value: T): T {
  if (value === undefined || value === null) return value;
  return JSON.parse(JSON.stringify(value)) as T;
}

function restoreCachedResult(result: CachedContractV2LoadResult, traceId = result.traceId): ContractV2LoadResult {
  const snapshot = cloneJson(result.snapshot);
  return {
    snapshot,
    store: createContractV2Store(snapshot),
    traceId,
    rawBody: cloneJson(result.rawBody),
    carrierCapabilities: result.carrierCapabilities ? cloneJson(result.carrierCapabilities) : undefined,
  };
}

function createContractCacheKey(params: ContractV2Dictionary): string {
  const session = useSessionStore();
  return [
    session.sessionDb,
    session.token || '',
    currentContextEpoch(),
    JSON.stringify(params),
  ].join('|');
}

function pruneContractCache(now: number): void {
  for (const [key, entry] of contractCache) {
    if (entry.policy === 'snapshot' && entry.expiresAt <= now) contractCache.delete(key);
  }
  while (contractCache.size >= CREATE_CONTRACT_CACHE_MAX_ENTRIES) {
    const oldestKey = contractCache.keys().next().value;
    if (typeof oldestKey !== 'string') break;
    contractCache.delete(oldestKey);
  }
}

function normalizedRecordId(value: unknown): number {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : 0;
}

function applyCommonOptions(params: ContractV2Dictionary, options: ContractV2LoadOptions = {}): ContractV2Dictionary {
  const recordId = normalizedRecordId(options.recordId);
  if (recordId) params.record_id = recordId;
  if (options.viewType) params.view_type = options.viewType;
  if (options.renderProfile) params.render_profile = options.renderProfile;
  if (options.surface) params.contract_surface = options.surface;
  if (options.sourceMode) params.source_mode = options.sourceMode;
  if (options.context && typeof options.context === 'object' && !Array.isArray(options.context)) {
    params.context = options.context;
  }
  if (options.contextRaw) params.context_raw = options.contextRaw;
  if (options.sceneKey) params.scene_key = options.sceneKey;
  if (normalizedRecordId(options.menuId)) params.menu_id = normalizedRecordId(options.menuId);
  if (normalizedRecordId(options.viewId)) params.view_id = normalizedRecordId(options.viewId);
  if (options.previewToken) params.preview_token = options.previewToken;
  if (options.previewRoleKey) params.preview_role_key = options.previewRoleKey;
  params.delivery_profile = 'full';
  params.client_type = 'web_pc';
  params.accepted_contract_versions = ['2.7.x'];
  params.client_contract_capabilities = [...CONTRACT_V2_CLIENT_CAPABILITIES];
  return params;
}

async function loadContractV2(
  params: ContractV2Dictionary,
  ifNoneMatch = '',
): Promise<ContractV2LoadResponse> {
  const response = await intentRequestRaw<ContractV2Dictionary>({
    intent: 'ui.contract.v2',
    params,
  }, ifNoneMatch ? {
    headers: { 'If-None-Match': ifNoneMatch },
  } : {});
  const expectsInitialization = params.create_initialization === true;
  if (expectsInitialization && response.status !== 200) {
    throw new Error('Create initialization requires a complete HTTP 200 response');
  }
  if (response.notModified) {
    return { kind: 'notModified', traceId: response.traceId, etag: response.etag };
  }
  if (expectsInitialization) markCreateTiming('body_parsed');
  const snapshot = decodeContractV2Snapshot(response.data);
  if (expectsInitialization) markCreateTiming('contract_decoded');
  if (expectsInitialization !== Boolean(snapshot.createInitialization)) {
    throw new Error('Create initialization response does not match the request');
  }
  const negotiation = response.meta?.contract_negotiation;
  const carrierCapabilities = negotiation
    ? decodeContractCarrierCapabilities(negotiation)
    : undefined;
  const store = createContractV2Store(snapshot);
  if (expectsInitialization) markCreateTiming('store_built');
  return {
    kind: 'full',
    result: {
      snapshot,
      store,
      traceId: response.traceId,
      rawBody: response.rawBody,
      ...(carrierCapabilities ? { carrierCapabilities } : {}),
    },
  };
}

async function requireContractV2Load(params: ContractV2Dictionary): Promise<ContractV2LoadResult> {
  const response = await loadContractV2(params);
  if (response.kind === 'notModified') {
    throw new Error('ui.contract.v2 returned 304 without a conditional cache candidate');
  }
  return response.result;
}

function cachedContractResult(result: ContractV2LoadResult): CachedContractV2LoadResult {
  return {
    snapshot: cloneJson(result.snapshot),
    traceId: result.traceId,
    rawBody: cloneJson(result.rawBody),
    carrierCapabilities: result.carrierCapabilities ? cloneJson(result.carrierCapabilities) : undefined,
  };
}

function cachedEtagCandidate(result: ContractV2LoadResult): CachedContractV2LoadResult {
  return {
    snapshot: cloneJson(result.snapshot),
    traceId: result.traceId,
    carrierCapabilities: result.carrierCapabilities ? cloneJson(result.carrierCapabilities) : undefined,
  };
}

function cacheCreateContractResult(
  key: string,
  result: ContractV2LoadResult,
  now: number,
): void {
  // A create response may arrive after collection requests have already filled
  // the shared map. Enforce the capacity at every write, not only before the
  // network request.
  pruneContractCache(now);
  const cachedResult = cachedContractResult(result);
  if (permitsContractV2SnapshotReuse(result.snapshot.runtimeContract)) {
    contractCache.set(key, {
      policy: 'snapshot',
      expiresAt: now + CREATE_CONTRACT_CACHE_TTL_MS,
      result: cachedResult,
    });
    return;
  }
  const etag = String(result.snapshot.meta.etag || '').trim();
  if (requiresContractV2EtagRevalidation(result.snapshot.runtimeContract) && etag) {
    contractCache.set(key, { policy: 'etag', etag, result: cachedResult });
    return;
  }
  contractCache.delete(key);
}

function collectionAdmission(options: ContractV2LoadOptions) {
  return {
    viewId: normalizedRecordId(options.viewId),
    viewType: options.viewType,
    recordId: normalizedRecordId(options.recordId),
    renderProfile: options.renderProfile,
    hasConfigurationPreview: hasConfigurationPreviewContext(options.previewToken) || Boolean(options.previewRoleKey),
  };
}

function loadEtagContractV2(
  params: ContractV2Dictionary,
  admits: (snapshot: ContractV2Snapshot) => boolean,
): Promise<ContractV2LoadResult> {
  const requestEpoch = currentContextEpoch();
  const key = createContractCacheKey(params);
  let candidate = contractCache.get(key);
  if (
    candidate?.policy === 'etag'
    && !admits(candidate.result.snapshot)
  ) {
    contractCache.delete(key);
    candidate = undefined;
  }
  const conditionalEtag = candidate?.policy === 'etag' ? candidate.etag : '';

  return loadContractV2(params, conditionalEtag).then((response) => {
    if (response.kind === 'notModified') {
      if (!candidate || candidate.policy !== 'etag' || !conditionalEtag) {
        throw new Error('ui.contract.v2 returned 304 without a conditional cache candidate');
      }
      if (!isCurrentContextEpoch(requestEpoch)) {
        throw new Error('ui.contract.v2 revalidation completed outside its context');
      }
      return restoreCachedResult(candidate.result, response.traceId);
    }
    if (!isCurrentContextEpoch(requestEpoch)) {
      throw new Error('ui.contract.v2 load completed outside its context');
    }
    const result = response.result;
    if (admits(result.snapshot)) {
      pruneContractCache(Date.now());
      contractCache.set(key, {
        policy: 'etag',
        etag: String(result.snapshot.meta.etag || '').trim(),
        result: cachedEtagCandidate(result),
      });
    } else {
      contractCache.delete(key);
    }
    return result;
  }).catch((error: unknown) => {
    contractCache.delete(key);
    throw error;
  });
}

export function loadActionContractV2(actionId: number, options: ContractV2LoadOptions = {}): Promise<ContractV2LoadResult> {
  const normalizedActionId = normalizedRecordId(actionId);
  const params = applyCommonOptions({
    op: 'action_open',
    action_id: normalizedActionId,
  }, options);
  const admission = { ...collectionAdmission(options), actionId: normalizedActionId };
  return loadEtagContractV2(params, (snapshot) =>
    supportsContractV2CollectionEtagRevalidation(snapshot, admission));
}

export function loadSceneContractV2(
  sceneKey: string,
  options: ContractV2LoadOptions = {},
): Promise<ContractV2LoadResult> {
  const key = String(sceneKey || '').trim();
  if (!key) {
    return Promise.reject(new Error('loadSceneContractV2 requires sceneKey'));
  }
  const params = applyCommonOptions({ source_type: 'scene_contract' }, { ...options, sceneKey: key });
  const admission = collectionAdmission(options);
  const assertScene = (snapshot: ContractV2Snapshot) => {
    const envelope = snapshot.sceneEnvelope;
    if (envelope?.admission.mode !== 'scene' || envelope.identity.key !== key) {
      throw new Error('ui.contract.v2 returned a different Scene identity');
    }
    return envelope;
  };
  if (options.initializeCreate && options.renderProfile === 'create' && !admission.recordId
    && !admission.hasConfigurationPreview && (!admission.viewType || admission.viewType === 'form')) {
    return requireContractV2Load({ ...params, create_initialization: true }).then((result) => {
      assertScene(result.snapshot);
      return result;
    });
  }
  return loadEtagContractV2(params, (snapshot) => {
    const envelope = assertScene(snapshot);
    const request = { ...admission, actionId: envelope.nativeTarget.actionId };
    return supportsContractV2SceneCreateRevalidation(snapshot, request)
      || supportsContractV2CollectionEtagRevalidation(snapshot, request);
  });
}

export function loadModelContractV2(model: string, options: ContractV2LoadOptions = {}): Promise<ContractV2LoadResult> {
  const renderProfile = resolveModelContractRenderProfile({
    viewType: options.viewType,
    recordId: options.recordId,
    renderProfile: options.renderProfile,
  });
  const params = applyCommonOptions({
    op: 'model',
    model: String(model || '').trim(),
    view_type: options.viewType || 'form',
  }, { ...options, renderProfile: renderProfile || undefined });
  const actionId = normalizedRecordId(options.actionId);
  if (actionId) params.action_id = actionId;
  if (options.workItemOrigin) params.work_item_origin = options.workItemOrigin;
  const cacheable = renderProfile === 'create'
    && !normalizedRecordId(options.recordId)
    && !hasConfigurationPreviewContext(options.previewToken);
  if (!cacheable) return requireContractV2Load(params);

  const now = Date.now();
  pruneContractCache(now);
  const key = createContractCacheKey(params);
  const requestEpoch = currentContextEpoch();
  const cached = contractCache.get(key);
  if (cached?.policy === 'snapshot' && cached.expiresAt > now) {
    return Promise.resolve(restoreCachedResult(cached.result));
  }

  const load = async () => {
    if (cached?.policy === 'etag') {
      const revalidated = await loadContractV2(params, cached.etag);
      if (revalidated.kind === 'notModified') {
        if (!isCurrentContextEpoch(requestEpoch)) {
          throw new Error('ui.contract.v2 revalidation completed outside its context');
        }
        return restoreCachedResult(cached.result, revalidated.traceId);
      }
      if (!isCurrentContextEpoch(requestEpoch)) {
        throw new Error('ui.contract.v2 load completed outside its context');
      }
      cacheCreateContractResult(key, revalidated.result, Date.now());
      return revalidated.result;
    }
    const result = await requireContractV2Load(params);
    if (!isCurrentContextEpoch(requestEpoch)) {
      throw new Error('ui.contract.v2 load completed outside its context');
    }
    cacheCreateContractResult(key, result, Date.now());
    return result;
  };

  return load().catch((error: unknown) => {
    contractCache.delete(key);
    throw error;
  });
}
