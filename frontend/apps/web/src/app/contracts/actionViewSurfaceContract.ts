import { resolveContractV2ListProfile } from './v2/store';
import type { ContractV2NormalizedStore } from './v2/types';
import { contractGapError } from '../contract/contractGap';

type Dict = Record<string, unknown>;

export type FocusNavAction = {
  label: string;
  to: string;
  query?: Record<string, string>;
};

export type SurfaceIntent = {
  title: string;
  summary: string;
  actions: FocusNavAction[];
  emptyTitle: string;
  emptyHint: string;
  primaryAction: FocusNavAction;
  secondaryAction?: FocusNavAction;
};

export type SurfaceIntentContract = {
  title?: string;
  summary?: string;
  actions?: FocusNavAction[];
  empty_title?: string;
  empty_hint?: string;
  primary_action?: FocusNavAction;
  secondary_action?: FocusNavAction;
};

function asDict(value: unknown): Dict {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Dict;
}

function parseViewModes(raw: unknown): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  const push = (value: unknown) => {
    const mode = normalizeActionViewMode(value);
    if (!mode || seen.has(mode)) return;
    seen.add(mode);
    out.push(mode);
  };
  if (Array.isArray(raw)) {
    raw.forEach(push);
    return out;
  }
  String(raw || '').split(',').forEach(push);
  return out;
}

function collectContractViewModes(contract: ContractV2NormalizedStore | null): string[] {
  if (!contract) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  const addMode = (raw: unknown) => {
    const mode = normalizeActionViewMode(raw);
    if (!mode || seen.has(mode)) return;
    seen.add(mode);
    out.push(mode);
  };
  const addModes = (raw: unknown) => {
    parseViewModes(raw).forEach((mode) => addMode(mode));
  };

  addModes(contract?.snapshot?.pageInfo?.viewType);
  return out;
}

function declaredNativeActionViews(contract: ContractV2NormalizedStore | null) {
  const nativeActionContract = contract?.snapshot.nativeActionContract;
  if (!nativeActionContract) return null;
  const orderedViews = nativeActionContract.viewSet?.orderedViews;
  if (!Array.isArray(orderedViews) || !orderedViews.length) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'nativeActionContract.viewSet.orderedViews',
      requiredDeclarationLayer: 'P0: smart_core native Action View Set projection',
    }, 'Native Action Contract requires an ordered View Set');
  }
  return orderedViews;
}

export function normalizeActionViewMode(raw: unknown): string {
  const mode = String(raw || '').trim().toLowerCase();
  if (!mode) return '';
  if (mode === 'list') return 'tree';
  return mode;
}

export type ActionCollectionPresentation = {
  semantic: 'table' | 'card' | 'workflow_board' | 'hierarchy_browser' | 'hierarchy_planner' | 'hierarchical_worksheet' | 'pivot' | 'graph' | 'calendar' | 'gantt' | 'activity' | 'dashboard';
  label: string;
  groupField: string;
  groupedLanes: boolean;
  config: Dict;
};

export function resolveActionCollectionPresentation(
  contract: ContractV2NormalizedStore | null,
  modeRaw: unknown,
): ActionCollectionPresentation {
  const mode = normalizeActionViewMode(modeRaw);
  if (mode === 'hierarchy') {
    const hierarchy = asDict(resolveContractV2ListProfile(contract).collection_presentation);
    if (hierarchy.semantic !== 'hierarchy_browser' || hierarchy.enabled !== true) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'layoutContract.listProfile.collection_presentation',
        requiredDeclarationLayer: 'P0: native hierarchy view projection',
      }, '层级视图缺少原生展示契约，前端不猜测父子字段或节点模板');
    }
    return {
      semantic: 'hierarchy_browser',
      label: String(hierarchy.label || '').trim() || '层级',
      groupField: '',
      groupedLanes: false,
      config: asDict(hierarchy.config),
    };
  }
  if (mode === 'tree') {
    const listProfile = resolveContractV2ListProfile(contract);
    const formalPresentation = asDict(listProfile.collection_presentation);
    const formalSemantic = String(formalPresentation.semantic || '').trim();
    if (['hierarchy_browser', 'hierarchy_planner', 'hierarchical_worksheet'].includes(formalSemantic)
      && formalPresentation.enabled === true) {
      return {
        semantic: formalSemantic as ActionCollectionPresentation['semantic'],
        label: String(formalPresentation.label || '').trim() || '层级',
        groupField: '',
        groupedLanes: false,
        config: asDict(formalPresentation.config),
      };
    }
    return { semantic: 'table', label: '表格', groupField: '', groupedLanes: false, config: {} };
  }
  if (['pivot', 'graph', 'calendar', 'gantt', 'activity', 'dashboard'].includes(mode)) {
    return {
      semantic: mode as ActionCollectionPresentation['semantic'],
      label: String(modeRaw || ''),
      groupField: '',
      groupedLanes: false,
      config: {},
    };
  }
  if (mode !== 'kanban') {
    return { semantic: 'card', label: String(modeRaw || ''), groupField: '', groupedLanes: false, config: {} };
  }
  const presentation = asDict(resolveContractV2ListProfile(contract).collection_presentation);
  const capabilities = asDict(presentation.capabilities);
  const semantic = String(presentation.semantic || '').trim().toLowerCase();
  const groupField = String(presentation.group_field || '').trim();
  const groupedLanes = capabilities.grouped_lanes === true;
  if (semantic === 'workflow_board' && groupField && groupedLanes) {
    return {
      semantic: 'workflow_board',
      label: String(presentation.label || '').trim() || '流程看板',
      groupField,
      groupedLanes: true,
      config: {},
    };
  }
  return {
    semantic: 'card',
    label: semantic === 'card' ? String(presentation.label || '').trim() || '卡片' : '卡片',
    groupField: '',
    groupedLanes: false,
    config: {},
  };
}

export function resolveGroupedCollectionPresentation(
  presentation: ActionCollectionPresentation,
  activeGroupFieldRaw: unknown,
): ActionCollectionPresentation {
  const groupField = String(activeGroupFieldRaw || '').trim();
  if (presentation.semantic !== 'card' || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(groupField)) return presentation;
  return { semantic: 'workflow_board', label: '流程看板', groupField, groupedLanes: true, config: {} };
}

export type ActionCollectionViewOption = {
  mode: string;
  available: boolean;
  fallback: boolean;
  reasonCode: string;
};

export function resolveNativeCollectionViewOptions(
  contract: ContractV2NormalizedStore | null,
): ActionCollectionViewOption[] | null {
  const views = declaredNativeActionViews(contract);
  if (!views) return null;
  const options: ActionCollectionViewOption[] = [];
  const seen = new Set<string>();
  for (const view of views) {
    const mode = normalizeActionViewMode(view.viewType);
    if (!mode || view.surfaceRole !== 'collection' || mode === 'form' || seen.has(mode)) continue;
    seen.add(mode);
    const navigable = view.projectionStatus === 'ready'
      || (view.projectionStatus === 'unresolved' && view.viewId > 0
        && view.reasonCode === 'ACTION_VIEW_PROJECTION_DEFERRED');
    const available = view.selectable && navigable && ['ready', 'fallback'].includes(view.rendererStatus);
    options.push({
      mode,
      available,
      fallback: available && view.rendererStatus === 'fallback',
      reasonCode: view.reasonCode,
    });
  }
  return options;
}

export function resolveActionViewAvailableModes(options: {
  contractViewTypeRaw: unknown;
  metaViewModesRaw: unknown;
  metaViewsRaw?: unknown;
  contract: ContractV2NormalizedStore | null;
}): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  const addMode = (raw: unknown) => {
    const mode = normalizeActionViewMode(raw);
    if (!mode || mode === 'form' || seen.has(mode)) return;
    seen.add(mode);
    out.push(mode);
  };
  const addModes = (raw: unknown) => {
    parseViewModes(raw).forEach((mode) => addMode(mode));
  };
  const nativeOptions = resolveNativeCollectionViewOptions(options.contract);
  if (nativeOptions) return nativeOptions.filter((option) => option.available).map((option) => option.mode);
  addModes(options.contractViewTypeRaw);
  addModes(options.metaViewModesRaw);
  addModes(options.metaViewsRaw);
  collectContractViewModes(options.contract).forEach((mode) => addMode(mode));
  return out;
}

export function resolveActionViewDefaultMode(contract: ContractV2NormalizedStore | null): string {
  const nativeActionViews = declaredNativeActionViews(contract);
  const mode = normalizeActionViewMode(
    nativeActionViews ? contract?.snapshot.nativeActionContract?.viewSet.defaultViewType : '',
  );
  return mode === 'list' ? 'tree' : mode;
}

export function resolveRenderableActionViewMode(
  preferredRaw: unknown,
  modes: string[],
  fallback: string,
  exclusiveModes = false,
): string {
  const preferred = normalizeActionViewMode(preferredRaw);
  const normalizedFallback = normalizeActionViewMode(fallback);
  const mode = exclusiveModes
    ? (modes.includes(preferred) ? preferred : (modes.includes(normalizedFallback) ? normalizedFallback : modes[0] || normalizedFallback))
    : preferred || modes[0] || normalizedFallback;
  if (mode === 'list' || mode === 'tree') return 'tree';
  if (['kanban', 'pivot', 'graph', 'calendar', 'gantt', 'hierarchy', 'activity', 'dashboard'].includes(mode)) return mode;
  return '';
}

export function resolveActionViewModeLabel(options: {
  mode: string;
  pageText: (key: string, fallback: string) => string;
  contract?: ContractV2NormalizedStore | null;
}): string {
  const normalized = normalizeActionViewMode(options.mode);
  if (normalized === 'tree' || normalized === 'kanban' || normalized === 'hierarchy') {
    return resolveActionCollectionPresentation(options.contract || null, normalized).label;
  }
  if (normalized === 'pivot') return options.pageText('view_mode_pivot', '透视');
  if (normalized === 'graph') return options.pageText('view_mode_graph', '图表');
  if (normalized === 'calendar') return options.pageText('view_mode_calendar', '日历');
  if (normalized === 'gantt') return options.pageText('view_mode_gantt', '甘特');
  if (normalized === 'activity') return options.pageText('view_mode_activity', '活动');
  if (normalized === 'dashboard') return options.pageText('view_mode_dashboard', '仪表板');
  return options.mode;
}

export function resolveActionViewSurfaceIntent(options: {
  contractSurfaceIntent: SurfaceIntentContract;
  pageText: (key: string, fallback: string) => string;
}): SurfaceIntent {
  const intentSource = asDict(options.contractSurfaceIntent);
  const primaryAction = asDict(intentSource.primary_action);
  const secondaryAction = asDict(intentSource.secondary_action);
  const actions = Array.isArray(intentSource.actions) ? (intentSource.actions as FocusNavAction[]) : [];
  const secondaryTarget = String(secondaryAction.target || '').trim();

  return {
    title: String(intentSource.title || '').trim(),
    summary: String(intentSource.summary || '').trim(),
    actions,
    emptyTitle: String(intentSource.empty_title || '').trim(),
    emptyHint: String(intentSource.empty_hint || '').trim() || options.pageText('empty_hint_default', ''),
    primaryAction: {
      label: String(primaryAction.label || '').trim(),
      to: String(primaryAction.target || '').trim(),
    },
    secondaryAction: Object.keys(secondaryAction).length && secondaryTarget
      ? {
          label: String(secondaryAction.label || '').trim(),
          to: secondaryTarget,
        }
      : undefined,
  };
}
