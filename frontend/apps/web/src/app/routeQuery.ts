import type { LocationQueryRaw } from 'vue-router';
import { contractGapError } from './contract/contractGap';
import { buildPageRouteTarget } from './contracts/v2/pageEntry';
import { decodeFormalRecordEntry } from './runtime/recordEntryContract';
import { recordEntryRenderProfile } from '../../../../packages/schema/src/recordEntryWire';
import { activityScope } from './activityPageCacheIdentity';
import { pickContractNavQuery } from './navigationContext';

type QueryLike = LocationQueryRaw;
type SceneRouteSource = {
  route?: unknown;
  label?: unknown;
  default_sort?: unknown;
  target?: {
    route?: unknown;
    menu_id?: unknown;
    action_id?: unknown;
    default_order?: unknown;
    order?: unknown;
  };
};

type CanonicalSceneRouteOptions = {
  scene?: SceneRouteSource | null;
  query?: QueryLike;
  menuId?: unknown;
  actionId?: unknown;
  order?: unknown;
};

type EntryTargetRouteOptions = {
  query?: QueryLike;
  menuId?: unknown;
  actionId?: unknown;
  keepSceneRoute?: boolean;
  routePath?: string;
};

const SCENE_QUERY_KEYS = ['scene', 'scene_key', 'sceneKey'] as const;
const SCENE_PRESENTATION_QUERY_KEYS = ['scene_label'] as const;
const LEGACY_EMBEDDED_QUERY_KEYS = ['menu_id', 'action_id', 'view_id'] as const;
const WORKBENCH_PATH = '/workbench';

export function firstQueryValue(raw: unknown): string {
  if (Array.isArray(raw)) {
    return raw.length ? String(raw[0] ?? '').trim() : '';
  }
  return String(raw ?? '').trim();
}

export function parseSceneKeyFromQuery(query: QueryLike): string {
  for (const key of SCENE_QUERY_KEYS) {
    const raw = firstQueryValue(query[key]);
    if (!raw) continue;
    const [scene] = raw.split('?', 2);
    const normalized = String(scene || '').trim();
    if (normalized) return normalized;
  }
  return '';
}

export function normalizeEmbeddedSceneQuery(query: QueryLike): { query: QueryLike; changed: boolean } {
  const nextQuery: QueryLike = { ...query };
  let changed = false;
  for (const key of SCENE_QUERY_KEYS) {
    const raw = firstQueryValue(nextQuery[key]);
    if (!raw || !raw.includes('?')) continue;
    const [sceneValue, nestedQuery] = raw.split('?', 2);
    const normalizedScene = String(sceneValue || '').trim();
    if (normalizedScene && normalizedScene !== raw) {
      nextQuery[key] = normalizedScene;
      changed = true;
    }
    if (!nestedQuery) continue;
    const params = new URLSearchParams(nestedQuery);
    params.forEach((value, nestedKey) => {
      const existing = firstQueryValue(nextQuery[nestedKey]);
      if (!existing && value) {
        nextQuery[nestedKey] = value;
        changed = true;
      }
    });
  }
  for (const key of LEGACY_EMBEDDED_QUERY_KEYS) {
    const raw = firstQueryValue(nextQuery[key]);
    const expanded = raw.replace(/%26/gi, '&');
    if (!expanded || !expanded.includes('&')) continue;
    const [primaryValue, ...nestedParts] = expanded.split('&');
    const normalizedPrimary = String(primaryValue || '').trim();
    if (normalizedPrimary && normalizedPrimary !== raw) {
      nextQuery[key] = normalizedPrimary;
      changed = true;
    }
    const nestedQuery = nestedParts.join('&');
    if (!nestedQuery) continue;
    const params = new URLSearchParams(nestedQuery);
    params.forEach((value, nestedKey) => {
      const existing = firstQueryValue(nextQuery[nestedKey]);
      if (!existing && value) {
        nextQuery[nestedKey] = value;
        changed = true;
      }
    });
  }
  return { query: nextQuery, changed };
}

export function normalizeLegacyWorkbenchPath(rawPath: string): string {
  const candidate = String(rawPath || '').trim();
  if (!candidate.startsWith(WORKBENCH_PATH)) {
    return candidate;
  }
  const [pathname, queryString = ''] = candidate.split('?', 2);
  if (pathname !== WORKBENCH_PATH) {
    return candidate;
  }
  if (!queryString) {
    return '/';
  }
  const params = new URLSearchParams(queryString);
  const reason = firstQueryValue(params.get('reason'));
  if (reason) {
    return candidate;
  }

  let sceneKey = '';
  for (const key of SCENE_QUERY_KEYS) {
    const current = firstQueryValue(params.get(key));
    if (!current) continue;
    sceneKey = current.split('?', 2)[0]?.trim() || '';
    if (sceneKey) break;
  }

  for (const key of SCENE_QUERY_KEYS) {
    params.delete(key);
  }
  const nestedQuery = params.toString();
  if (!sceneKey) {
    return nestedQuery ? `/?${nestedQuery}` : '/';
  }
  return nestedQuery ? `/p/${sceneKey}?${nestedQuery}` : `/p/${sceneKey}`;
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = Number(value || 0);
  if (!Number.isFinite(parsed) || parsed <= 0) return undefined;
  return Math.trunc(parsed);
}

function compactQuery(query: QueryLike): LocationQueryRaw {
  const next: LocationQueryRaw = {};
  Object.entries(query || {}).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    next[key] = value as LocationQueryRaw[string];
  });
  return next;
}

export function stripCanonicalSceneIdentityQuery(query: QueryLike): LocationQueryRaw {
  const next: LocationQueryRaw = { ...query };
  for (const key of [...SCENE_QUERY_KEYS, ...SCENE_PRESENTATION_QUERY_KEYS]) {
    delete next[key];
  }
  return compactQuery(next);
}

function stripPageRouteIdentityQuery(query: QueryLike): LocationQueryRaw {
  return compactQuery(pickContractNavQuery(query as Record<string, unknown>));
}

function entryTargetRefs(entryTarget: Record<string, unknown> | null | undefined): Record<string, unknown> {
  const refs = entryTarget?.compatibility_refs;
  return refs && typeof refs === 'object' && !Array.isArray(refs)
    ? refs as Record<string, unknown>
    : {};
}

function entryTargetRecordEntry(entryTarget: Record<string, unknown> | null | undefined): Record<string, unknown> {
  const recordEntry = entryTarget?.record_entry;
  return recordEntry && typeof recordEntry === 'object' && !Array.isArray(recordEntry)
    ? recordEntry as Record<string, unknown>
    : {};
}

export function entryTargetType(entryTarget: Record<string, unknown> | null | undefined): string {
  return String(entryTarget?.type || '').trim();
}

export function entryTargetSceneKey(entryTarget: Record<string, unknown> | null | undefined): string {
  return String(entryTarget?.scene_key || '').trim();
}

export function entryTargetActionId(entryTarget: Record<string, unknown> | null | undefined): number | undefined {
  const refs = entryTargetRefs(entryTarget);
  const recordEntry = entryTargetRecordEntry(entryTarget);
  return positiveInteger(refs.action_id) ?? positiveInteger(recordEntry.action_id);
}

export function resolveCanonicalScenePath(sceneKey: string, scene?: SceneRouteSource | null): string {
  const key = String(sceneKey || '').trim();
  const rawPath = String(scene?.target?.route || scene?.route || '').trim();
  const normalized = normalizeLegacyWorkbenchPath(rawPath);
  const pathOnly = normalized.split('?', 2)[0] || '';
  if (key && pathOnly === `/p/${key}`) return pathOnly;
  return key ? `/p/${key}` : '/';
}

export function resolveSceneDefaultOrder(sceneKey: string, scene?: SceneRouteSource | null): string {
  void sceneKey;
  const explicit = String(scene?.default_sort || '').trim();
  if (explicit) return explicit;
  const targetOrder = String(scene?.target?.default_order || scene?.target?.order || '').trim();
  if (targetOrder) return targetOrder;
  return '';
}

export function buildCanonicalSceneRouteTarget(sceneKey: string, options: CanonicalSceneRouteOptions = {}) {
  const key = String(sceneKey || '').trim();
  const normalizedQuery = normalizeEmbeddedSceneQuery(options.query || {}).query;
  const query = stripPageRouteIdentityQuery(normalizedQuery);
  const scene = options.scene || null;
  const explicitOrder = firstQueryValue(query.order) || firstQueryValue(query.sort);
  const order = String(options.order || explicitOrder || resolveSceneDefaultOrder(key, scene)).trim();

  return buildPageRouteTarget(key, compactQuery({
    ...query,
    order: order || undefined,
  })) as never;
}

export function buildEntryTargetRouteTarget(
  entryTarget: Record<string, unknown> | null | undefined,
  options: EntryTargetRouteOptions = {},
) {
  const type = entryTargetType(entryTarget);
  const normalizedQuery = normalizeEmbeddedSceneQuery(options.query || {}).query;
  const refs = entryTargetRefs(entryTarget);
  const menuId = positiveInteger(options.menuId) ?? positiveInteger(refs.menu_id);
  const actionId = positiveInteger(options.actionId) ?? entryTargetActionId(entryTarget);
  const viewId = positiveInteger(refs.view_id) ?? positiveInteger(normalizedQuery.view_id);
  const domainRaw = firstQueryValue(normalizedQuery.domain_raw) || firstQueryValue(refs.domain_raw);
  const contextRaw = firstQueryValue(normalizedQuery.context_raw) || firstQueryValue(refs.context_raw);
  const presentation = entryTarget?.presentation as Record<string, unknown> | undefined;
  const scope = presentation?.title_authority === 'odoo_action_result'
    ? activityScope(presentation.activity_scope) : '';
  const scopedActivityQuery = scope ? {
    activity_scope: scope,
    activity_title: firstQueryValue(presentation?.title),
  } : {};
  const recordEntry = decodeFormalRecordEntry(entryTarget?.record_entry);
  const recordId = positiveInteger(recordEntry?.recordId);
  if (recordEntry && (!recordId || !Number.isSafeInteger(Number(recordEntry.recordId)))) {
    throw contractGapError({
      kind: 'contract_defect', missing: 'entry_target.record_entry.record_id',
      requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
    }, '正式记录入口缺少有效记录编号');
  }
  const recordQuery = {
    record_id: recordId,
    render_profile: recordEntry ? recordEntryRenderProfile(recordEntry.entryIntent, recordEntry.modelWriteAuthority) : undefined,
  };
  if (type === 'scene') {
    const sceneKey = entryTargetSceneKey(entryTarget);
    const carriedQuery = stripPageRouteIdentityQuery(normalizedQuery);
    return buildPageRouteTarget(sceneKey, {
      ...carriedQuery,
      ...scopedActivityQuery,
      ...(recordEntry ? recordQuery : {}),
    }) as never;
  }
  const query = compactQuery({
    ...normalizedQuery,
    menu_id: menuId,
    action_id: actionId,
    view_id: viewId,
    domain_raw: domainRaw || undefined,
    context_raw: contextRaw || undefined,
    ...scopedActivityQuery,
  });
  delete query.entry_title;
  const route = String(entryTarget?.route || '').trim();
  if (type === 'admin_surface') {
    const surface = String(entryTarget?.surface || '').trim();
    if (!surface || !route.startsWith('/')) {
      throw contractGapError(
        {
          kind: 'contract_defect',
          missing: 'entry_target.admin_surface.route',
          requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target.build_web_surface_entry_target',
        },
        '契约声明了 admin_surface 但缺少 surface 或合法 route：前端不停机兜底',
      );
    }
    const rootMenuXmlid = String(entryTarget?.root_menu_xmlid || '').trim();
    return {
      path: route,
      query: compactQuery({ ...query, root_menu_xmlid: rootMenuXmlid || undefined }),
    };
  }
  const declaredSceneKey = entryTargetSceneKey(entryTarget);
  if (declaredSceneKey) {
    const opensCreateForm = !recordEntry && /^\/f\/[a-z_][a-z0-9_.]*\/new$/.test(route);
    const carriedQuery = stripPageRouteIdentityQuery(query);
    return buildPageRouteTarget(declaredSceneKey, {
      ...carriedQuery,
      ...recordQuery,
      ...(opensCreateForm ? { render_profile: 'create' } : {}),
    }) as never;
  }
  if (type === 'compatibility' && !recordEntry && String(entryTarget?.url || '').trim()) {
    return { path: String(entryTarget?.url || '').trim(), query };
  }
  throw contractGapError(
    {
      kind: 'contract_defect',
      missing: 'entry_target.scene_key',
      requiredDeclarationLayer: 'P0:smart_core:navigation_entry_target',
    },
    '产品动作目标缺少已生效场景身份：前端不得回退到原生 Action/Form 路由',
  );
}
