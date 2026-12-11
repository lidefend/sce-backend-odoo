import type { ProjectionRefreshPolicy } from '../../sceneActionProtocol';
import type { SavedSearchDeleteAction } from '../../runtime/savedSearchSubmission';
export type ActionPageStatus = 'loading' | 'ok' | 'empty' | 'error';

export type FocusActionVM = {
  label: string;
  to: string;
  query?: Record<string, string>;
};

export type ChipVM = {
  deleteAction?: SavedSearchDeleteAction | null;
  key: string;
  label: string;
  field?: string;
};

export type ChipGroupVM = {
  visible: boolean;
  primary: ChipVM[];
  overflow: ChipVM[];
};

export type ActionButtonVM = {
  key: string;
  label: string;
  enabled?: boolean;
  hint?: string;
  kind?: string;
  selection?: 'none' | 'single' | 'multi';
  actionId?: number | null;
  methodName?: string;
  model?: string;
  target?: string;
  url?: string;
  visibleProfiles?: string[];
  context?: Record<string, unknown>;
  domainRaw?: string;
  mutation?: Record<string, unknown>;
  refreshPolicy?: ProjectionRefreshPolicy;
};

export type ActionGroupVM = {
  key: string;
  label: string;
  actions: ActionButtonVM[];
};

export type GroupSummaryVM = {
  visible: boolean;
  items: Array<Record<string, unknown>>;
};

export type AdvancedContentVM = {
  title: string;
  hint: string;
  rows: Array<{
    key: string;
    title: string;
    meta: string;
  }>;
};

export type ActionPageVM = {
  page: {
    title: string;
    status: ActionPageStatus;
    statusLabel: string;
    subtitle: string;
    traceId?: string;
    errorMessage?: string;
    sceneKey?: string;
    pageMode?: string;
    viewMode: string;
    availableViewModes: string[];
  };
  header: {
    actions: ActionButtonVM[];
  };
  filters: {
    routePreset?: {
      label: string;
      source?: string;
      clearable: boolean;
    };
    quickFilters: ChipGroupVM;
    savedFilters: ChipGroupVM;
    groupBy: ChipGroupVM;
  };
  focus: {
    title: string;
    summary: string;
    actions: FocusActionVM[];
  };
  groupSummary?: GroupSummaryVM;
  actions: {
    primaryTier: ActionButtonVM[];
    overflowGroups: ActionGroupVM[];
  };
  content: {
    kind: 'list' | 'kanban' | 'advanced';
    advanced?: AdvancedContentVM;
  };
  empty?: {
    title: string;
    hint: string;
    reason?: string;
    primaryAction: FocusActionVM;
    secondaryAction?: FocusActionVM;
  };
  hud?: {
    visible: boolean;
    title: string;
    entries: Array<{ label: string; value: unknown }>;
  };
  sections: {
    quickFilters: boolean;
    savedFilters: boolean;
    groupBy: boolean;
    focus: boolean;
    groupSummary: boolean;
    quickActions: boolean;
    hud: boolean;
  };
};
