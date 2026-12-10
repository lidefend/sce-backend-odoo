import { validateSceneRegistry } from './sceneRegistryCore';
import { logger } from '../../utils/logger';

export interface SceneTarget {
  intent?: string;
  entry_intent?: string;
  [key: string]: unknown;
  menu_id?: number;
  menu_xmlid?: string;
  action_id?: number;
  action_xmlid?: string;
  model?: string;
  view_mode?: string;
  view_xmlid?: string;
  record_id?: number | string;
  record_id_from?: string;
  record_entry?: unknown;
  route?: string;
}

export interface SceneTile {
  key?: string;
  title?: string;
  subtitle?: string;
  icon?: string;
  status?: string;
  state?: 'READY' | 'LOCKED' | 'PREVIEW' | string;
  reason?: string;
  reason_code?: string;
  route?: string;
  intent?: string;
  payload?: Record<string, unknown>;
  capabilities?: string[];
  required_capabilities?: string[];
  requiredCapabilities?: string[];
}

export interface SceneListProfile {
  columns?: string[];
  fact_columns?: string[];
  hidden_columns?: string[];
  column_labels?: Record<string, string>;
  preference_policy?: {
    scope?: 'ui_only' | string;
    allow_visibility?: boolean;
    allow_order?: boolean;
    allow_width?: boolean;
    locked_columns?: string[];
    must_request_columns?: string[];
  };
  row_primary?: string;
  row_secondary?: string;
  show_row_number?: boolean;
  status_field?: string;
  cross_device_critical_columns?: string[];
  selection_policy?: {
    enabled?: boolean;
    mode?: 'multiple' | string;
    scope?: 'current_page' | string;
    requires_batch_action?: boolean;
    action_source?: 'batch_policy.available_actions' | string;
  };
  metric_fields?: string[];
  batch_policy?: {
    enabled?: boolean;
    active_field?: string;
    assignee_field?: string;
    archive_value?: boolean | null;
    activate_value?: boolean | null;
    assignee_options?: {
      model?: string;
      fields?: string[];
      domain?: unknown[];
      order?: string;
      limit?: number;
    } | null;
    delete_mode?: string;
    available_actions?: string[];
    execution_intents?: Record<string, string>;
    execution_operations?: Record<string, string>;
  };
  grouping?: {
    sample_limits?: number[];
    default_sample_limit?: number;
    sort?: {
      key?: string;
      default_direction?: 'asc' | 'desc' | string;
      directions?: string[];
    };
  };
}

export interface SceneLayout {
  kind: 'list' | 'record' | 'workspace' | 'ledger';
  sidebar: 'fixed' | 'scroll';
  header: 'compact' | 'full';
}

/**
 * Product navigation projection published by system.init.
 *
 * Page content, validation, actions and record semantics belong to Contract V2
 * loaded by /p/:sceneKey. This registry intentionally carries navigation facts
 * only; it must not grow a second page runtime payload.
 */
export interface Scene {
  [key: string]: unknown;
  key: string;
  label: string;
  icon?: string;
  route: string;
  target: SceneTarget;
  capabilities?: string[];
  breadcrumbs?: Array<{ label: string; to?: string }>;
  tiles?: SceneTile[];
  list_profile?: SceneListProfile;
  filters?: unknown[];
  default_sort?: string;
  page?: Record<string, unknown>;
  layout?: SceneLayout;
}

export const DEFAULT_SCENE_LAYOUT: SceneLayout = {
  kind: 'workspace',
  sidebar: 'fixed',
  header: 'full',
};

let sceneRegistry: Scene[] = [];
let errors: Array<{ index: number; key?: string | null; route?: string | null; issues: string[] }> = [];

const SCENE_ROUTE_OVERRIDES: Record<string, string> = {
  'workspace.home': '/s/workspace.home',
  'my_work.workspace': '/my-work',
};

function resolveSceneRoute(code: string, route: string): string {
  const override = SCENE_ROUTE_OVERRIDES[code];
  if (override) return override;
  return route;
}

function normalizeDeliverySceneRoute(sceneKey: string, route: string): string {
  const raw = String(route || '').trim();
  if (raw === '/my-work' || raw === '/s/workspace.home') return raw;
  return `/p/${sceneKey}`;
}

function normalizeSceneLayout(layout?: Partial<SceneLayout> | null): SceneLayout {
  if (!layout || typeof layout !== 'object') {
    return { ...DEFAULT_SCENE_LAYOUT };
  }
  return {
    kind: layout?.kind ?? DEFAULT_SCENE_LAYOUT.kind,
    sidebar: layout?.sidebar ?? DEFAULT_SCENE_LAYOUT.sidebar,
    header: layout?.header ?? DEFAULT_SCENE_LAYOUT.header,
  };
}

function coerceSceneSource(source: Scene[]) {
  return source
    .map((scene) => {
      if (scene && typeof scene === 'object' && 'key' in scene && 'route' in scene) {
        const route = normalizeDeliverySceneRoute(scene.key, scene.route);
        return {
          ...scene,
          route,
          target: {
            ...(scene.target || {}),
            route: normalizeDeliverySceneRoute(scene.key, String(scene.target?.route || route)),
          },
          layout: normalizeSceneLayout(scene.layout),
        };
      }
      const raw = scene as unknown as {
        code?: string;
        name?: string;
        route?: string;
        target?: SceneTarget;
        layout?: Partial<SceneLayout>;
        icon?: string;
        capabilities?: string[];
        breadcrumbs?: Array<{ label: string; to?: string }>;
        tiles?: SceneTile[];
        list_profile?: SceneListProfile;
        filters?: unknown[];
        default_sort?: string;
      };
      if (!raw?.code) return null;
      const resolvedRoute = normalizeDeliverySceneRoute(
        raw.code,
        resolveSceneRoute(raw.code, raw.route || raw.target?.route || `/s/${raw.code}`),
      );
      const target =
        raw.target && typeof raw.target === 'object' && (
          raw.target.action_id
          || raw.target.menu_id
          || raw.target.model
          || raw.target.route
        )
          ? { ...raw.target, route: resolvedRoute }
          : { route: resolvedRoute };
      return {
        key: raw.code,
        label: raw.name || raw.code,
        icon: raw.icon,
        route: resolvedRoute,
        target,
        capabilities: raw.capabilities ?? [],
        breadcrumbs: raw.breadcrumbs ?? [],
        tiles: raw.tiles ?? [],
        list_profile: raw.list_profile,
        filters: raw.filters,
        default_sort: raw.default_sort,
        layout: normalizeSceneLayout(raw.layout),
      } as Scene;
    })
    .filter((scene): scene is Scene => Boolean(scene));
}

function buildSceneRegistry(source: Scene[]) {
  const normalized = coerceSceneSource(source);
  const validation = validateSceneRegistry(normalized as Scene[]);
  const nextErrors = validation.errors as Array<{ index: number; key?: string | null; route?: string | null; issues: string[] }>;
  if (nextErrors.length && import.meta.env.DEV) {
    // eslint-disable-next-line no-console
    logger.warn('[scene-registry] invalid scenes detected', nextErrors);
  }
  errors = nextErrors;
  sceneRegistry = validation.validScenes as Scene[];
  return sceneRegistry;
}

export function declaredSceneRecordEntry(target: SceneTarget | null | undefined): unknown {
  if (!target) return undefined;
  if (Object.prototype.hasOwnProperty.call(target, 'record_entry')) {
    return target.record_entry;
  }
  return undefined;
}

buildSceneRegistry([]);

export function getSceneRegistryDiagnostics() {
  return { errors };
}

export function setSceneRegistry(scenes?: Scene[] | null) {
  const source = Array.isArray(scenes) ? scenes : [];
  return buildSceneRegistry(source);
}

export function getSceneByKey(key: string) {
  return sceneRegistry.find((scene) => scene.key === key) || null;
}

export function getSceneRegistry() {
  return sceneRegistry;
}

export function resolveSceneLayout(scene?: Scene | null) {
  return normalizeSceneLayout(scene?.layout);
}
