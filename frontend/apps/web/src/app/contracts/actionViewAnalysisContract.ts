import { resolveUnifiedPageContractV2 } from './unifiedPageContractV2';
import type { ChartDatasetViewModel, ChartSeriesView, ChartType } from '../presentation/chartDataset';
import { FIELD_VALUE_EMPTY_TEXT, FIELD_VALUE_FALSE_TEXT, FIELD_VALUE_TRUE_TEXT } from '../../utils/fieldSemantics';
import { parseAnalysisGroupBy, validMetadata, type AnalysisField } from './analysisFieldMetadata';

export type { AnalysisField } from './analysisFieldMetadata';

type Dict = Record<string, unknown>;
export type AnalysisViewType = 'pivot' | 'graph';
export type AnalysisPanelValue = string | number;
export type AnalysisPanelSection = {
  id: string;
  label: string;
  select: 'one' | 'multi';
  status: 'available' | 'unavailable';
  activeValues: AnalysisPanelValue[];
  values: { id: AnalysisPanelValue; label: string; count?: number; depth: number }[];
  hierarchical: boolean;
  reasonCode: string;
};
type Value = number | boolean | string | null;
type BooleanLabels = { boolean_true: string; boolean_false: string };
const analysisEmptyText = FIELD_VALUE_EMPTY_TEXT;
const measureFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 12 });
export type AnalysisDrilldownPage = {
  groupKey: string;
  recordCount: number;
  recordIds: number[];
  offset: number;
  previousOffset: number | null;
  nextOffset: number | null;
};

export type PivotAxis = 'row' | 'column';
export type PivotBranchQuery = { axis: PivotAxis; path: { key: string; offset: number }[]; offset: number };
export type PivotAxes = Record<PivotAxis, string[]>;
export type PivotLayout = {
  swapped: boolean; depths: Record<PivotAxis, number | undefined>; axes?: PivotAxes; measures?: string[];
};
export type PivotOptions = { dimensions: AnalysisField[]; measures: AnalysisField[]; axes: PivotAxes };
export type PivotEdit = { axes?: PivotAxes; measures?: string[] };
export type PivotSelection = { scene: string; revision: string; layout: PivotLayout };
type PivotMargins = Record<PivotAxis, Map<string, Record<string, Value>>>;

export type AnalysisRequest = {
  scene_key: string;
  query_revision: string;
  view_type: AnalysisViewType;
  dimensions: string[];
  measures: string[];
  context: Dict;
  offset?: number;
  search_filter?: string;
  search_filters?: string[];
  search_periods?: Record<string, string[]>;
  search_panel?: Record<string, AnalysisPanelValue[]>;
  favorite_filter?: string;
  filters?: { field: unknown; operator: unknown; value: unknown }[];
  search_term?: string;
  search_group?: string;
  drilldown?: string;
  pivot_axes?: PivotAxes;
  pivot_layout?: PivotAxes;
  pivot_branch?: PivotBranchQuery;
  pivot_window?: Record<PivotAxis, number>;
  intervals?: Record<string, string>;
};

type AnalysisInterval = { field: AnalysisField; value: string; options: string[] };
export type AnalysisIntervalSelection = {
  scene: string; revision: string; view: AnalysisViewType; search: string; values: Record<string, string>;
};

type AnalysisPoint = { key: string; keys: string[]; labels: string[]; axisKeys?: Record<PivotAxis, string>; measures: Record<string, Value> };
export type AnalysisSurfaceModel = {
  viewType: AnalysisViewType;
  booleanLabels: BooleanLabels;
  rowAxisSize: number;
  pivotMargins: PivotMargins | null;
  pivotOptions?: PivotOptions;
  pivotExport: boolean;
  pivotLinks: Record<PivotAxis, Record<string, string>>;
  pivotWindow?: Record<PivotAxis, { offset: number; previousOffset: number | null; nextOffset: number | null }>;
  pivotAxisEntries?: Record<PivotAxis, { key: string; label: string }[]>;
  pivotLevels: { row: AnalysisField[]; column: AnalysisField[] } | null;
  dimensionCount: number;
  measures: AnalysisField[];
  intervals: AnalysisInterval[];
  searchGroups: { key: string; label: string }[];
  selectedSearchGroups: string[];
  defaultFilters: string[];
  activeFilters: string[];
  dateFilters: { key: string; label: string; activePeriods: string[]; options: { key: string; label: string }[] }[];
  panel: AnalysisPanelSection[];
  measureOptions: AnalysisField[];
  groups: AnalysisPoint[];
  totals: Record<string, Value>;
  recordCount: number;
  nextOffset: number | null;
  drilldownAllowed: boolean;
  graphType: ChartType | null;
  stacked: boolean;
};

export type AnalysisBranchState = {
  id: string;
  label: string;
  query: PivotBranchQuery;
  previous: number[];
  model: AnalysisSurfaceModel | null;
  loading: boolean;
  error: string;
};

export function analysisDictionary(value: unknown): Dict {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Dict : {};
}

function requiredText(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) throw new Error('ANALYSIS_CONTRACT_INCOMPLETE');
  return value;
}

function names(value: unknown): string[] {
  if (!Array.isArray(value)) throw new Error('ANALYSIS_CONTRACT_INCOMPLETE');
  return value.map(requiredText);
}

function groupFields(value: unknown, dimensions: Dict[]): string[] {
  if (!Array.isArray(value)) throw new Error('ANALYSIS_GROUPING_UNAVAILABLE');
  return value.map((item) => {
    const group = parseAnalysisGroupBy(item, dimensions);
    if (!group) throw new Error('ANALYSIS_GROUPING_UNAVAILABLE');
    return group.field;
  });
}

function viewProfile(contract: unknown, type: AnalysisViewType) {
  const page = resolveUnifiedPageContractV2(contract);
  const profile = type === 'pivot' ? page?.layoutContract?.pivotProfile : page?.layoutContract?.graphProfile;
  if (!profile || !profile.defaults || !Array.isArray(profile.measures)
    || !Array.isArray(profile.dimensions) || page?.pageInfo.viewType !== type) {
    throw new Error('ANALYSIS_CONTRACT_INCOMPLETE');
  }
  const authority = analysisDictionary(profile.sourceAuthority);
  if (authority.kind !== `native_${type}_view_projection`
    || authority.runtime_carrier !== `ui.contract.v2.layoutContract.${type}Profile`
    || authority.projection_only !== true || authority.no_business_fact_authority !== true) {
    throw new Error('ANALYSIS_SOURCE_AUTHORITY_MISSING');
  }
  return {
    profile,
    search: page.searchContract,
    declaredMeasures: profile.measures.map(analysisDictionary),
    declaredDimensions: profile.dimensions.map(analysisDictionary),
    defaults: analysisDictionary(profile.defaults),
  };
}

export function pivotLevelLimits(contract: unknown, layout: PivotLayout): Record<PivotAxis, number> {
  const { declaredDimensions, defaults } = viewProfile(contract, 'pivot');
  const row = layout.axes?.row.length ?? groupFields(defaults.rowGroupBy, declaredDimensions).length;
  const column = layout.axes?.column.length ?? groupFields(defaults.columnGroupBy, declaredDimensions).length;
  const { swapped } = layout;
  return swapped ? { row: column, column: row } : { row, column };
}

export function analysisSearchIdentity(search: Pick<AnalysisRequest,
  'search_filter' | 'search_filters' | 'favorite_filter' | 'search_group' | 'search_periods' | 'search_panel'
>): string {
  const filters = search.search_filters ?? (search.search_filter ? [search.search_filter] : null);
  return JSON.stringify([
    filters, search.favorite_filter || '', search.search_group, search.search_periods, search.search_panel,
  ]);
}

export function buildAnalysisRequest(
  contract: unknown, viewType: AnalysisViewType, context: Dict, filter: {
    searchFilters?: string[];
    periods?: Record<string, string[]>;
    panel?: Record<string, AnalysisPanelValue[]>;
    favorite: string;
    term: string;
    domain: unknown[];
    hasUnsupportedDomain: boolean;
    measure?: string;
    pivot?: PivotSelection;
    intervals?: AnalysisIntervalSelection;
    searchGroup?: string;
  },
): AnalysisRequest {
  const { profile, declaredMeasures, declaredDimensions, defaults } = viewProfile(contract, viewType);
  if (filter.hasUnsupportedDomain) throw new Error('ANALYSIS_FILTER_UNAVAILABLE');
  const filters = filter.domain.map((item) => {
    if (!Array.isArray(item) || item.length !== 3) throw new Error('ANALYSIS_FILTER_UNAVAILABLE');
    const [field, operator, value] = item;
    return { field, operator, value };
  });
  const snapshot = analysisDictionary(analysisDictionary(contract).snapshot ?? contract);
  const identity = analysisDictionary(analysisDictionary(snapshot.sceneEnvelope).identity);
  const scene = requiredText(identity.key);
  const revision = requiredText(profile.queryRevision);
  const pivot = filter.pivot?.scene === scene && filter.pivot.revision === revision ? filter.pivot.layout : undefined;
  let axes: PivotAxes | undefined;
  let orderedLayout: PivotAxes | undefined;
  if (viewType === 'pivot') {
    const row = pivot?.axes?.row ?? groupFields(defaults.rowGroupBy, declaredDimensions);
    const column = pivot?.axes?.column ?? groupFields(defaults.columnGroupBy, declaredDimensions);
    const active = pivot?.swapped ? { row: column, column: row } : { row, column };
    if (pivot?.axes) orderedLayout = active;
    axes = {
      row: active.row.slice(0, pivot?.depths.row ?? active.row.length),
      column: active.column.slice(0, pivot?.depths.column ?? active.column.length),
    };
  }
  const dimensions = axes ? [...axes.row, ...axes.column] : groupFields(defaults.groupBy, declaredDimensions);
  if (new Set(dimensions).size !== dimensions.length) throw new Error('ANALYSIS_GROUPING_UNAVAILABLE');
  const selection = filter.intervals;
  const searchGroup = filter.searchGroup;
  const searchKey = analysisSearchIdentity({
    search_filters: filter.searchFilters,
    favorite_filter: filter.favorite,
    search_group: searchGroup,
    search_periods: filter.periods,
    search_panel: filter.panel,
  });
  const intervals = selection?.scene === scene && selection.revision === revision && selection.view === viewType
    && selection.search === searchKey ? selection.values : {};
  const defaultMeasure = viewType === 'graph' ? requiredText(defaults.measure) : '';
  const selected = viewType === 'graph' && filter.measure
    && (filter.measure === defaultMeasure || declaredMeasures.some((item) => item.name === filter.measure && !item.invisible))
    ? filter.measure : defaultMeasure;
  return {
    scene_key: scene,
    query_revision: revision,
    view_type: viewType,
    dimensions,
    ...(axes ? { pivot_axes: axes } : {}),
    ...(orderedLayout ? { pivot_layout: orderedLayout } : {}),
    ...(Object.keys(intervals).length ? { intervals } : {}),
    measures: viewType === 'pivot' ? pivot?.measures ?? names(defaults.measures) : [selected],
    context,
    ...(filter.searchFilters !== undefined
      ? filter.searchFilters.length === 1
        ? { search_filter: filter.searchFilters[0] }
        : { search_filters: filter.searchFilters }
      : {}),
    ...(filter.periods ? { search_periods: filter.periods } : {}),
    ...(filter.panel ? { search_panel: filter.panel } : {}),
    ...(filter.favorite ? { favorite_filter: filter.favorite } : {}),
    ...(filter.term ? { search_term: filter.term } : {}),
    ...(searchGroup !== undefined ? { search_group: searchGroup } : {}),
    ...(filters.length ? { filters } : {}),
  };
}

function decodeField(value: unknown): AnalysisField {
  const field = analysisDictionary(value);
  if (!validMetadata(field)) throw new Error('ANALYSIS_FIELD_METADATA_INVALID');
  return {
    name: field.name, label: field.label, fieldType: field.fieldType,
    ...(typeof field.operator === 'string' ? { operator: field.operator } : {}),
    ...(field.fieldType === 'selection' ? { selection: field.selection } : {}),
  };
}

function booleanLabel(value: boolean, labels: BooleanLabels) {
  return labels[value ? 'boolean_true' : 'boolean_false'];
}

export function formatAnalysisMeasure(value: Value | undefined, labels: BooleanLabels): string {
  if (typeof value === 'number') return measureFormatter.format(value);
  if (typeof value === 'boolean') return booleanLabel(value, labels);
  return value ?? analysisEmptyText;
}

function displayValue(value: unknown, field: AnalysisField, booleanLabels: BooleanLabels): string {
  if (field.fieldType === 'boolean') {
    if (typeof value === 'boolean') return booleanLabel(value, booleanLabels);
    if (value == null || value === '') return analysisEmptyText;
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  if (value === null || value === undefined || value === false || value === '') return FIELD_VALUE_EMPTY_TEXT;
  if (field.fieldType === 'selection') {
    const label = field.selection?.find(([key]) => key === value)?.[1];
    if (!label) throw new Error('ANALYSIS_FIELD_METADATA_INVALID');
    return label;
  }
  if (field.fieldType === 'many2one') {
    if (Array.isArray(value) && value.length === 2 && Number.isSafeInteger(value[0]) && value[0] > 0
        && typeof value[1] === 'string' && value[1].trim()) return value[1];
    throw new Error('ANALYSIS_FIELD_METADATA_INVALID');
  }
  if (typeof value === 'object') throw new Error('ANALYSIS_RESULT_INVALID');
  return String(value);
}

function measureValues(raw: unknown, fields: AnalysisField[]): Record<string, Value> {
  const values = analysisDictionary(raw);
  return Object.fromEntries(fields.map(({ name }) => {
    const value = values[name];
    if (value === null || typeof value === 'boolean' || typeof value === 'string' || (typeof value === 'number' && Number.isFinite(value))) {
      return [name, value as Value] as const;
    }
    throw new Error('ANALYSIS_RESULT_INVALID');
  }));
}

export function isAnalysisPanelValue(value: unknown): value is AnalysisPanelValue {
  return typeof value === 'string' ? value.length > 0
    : typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function decodeAnalysisPanelSection(item: unknown): AnalysisPanelSection {
  const row = analysisDictionary(item);
  if ((row.select !== 'one' && row.select !== 'multi')
    || (row.status !== 'available' && row.status !== 'unavailable')
    || !Array.isArray(row.activeValues) || !row.activeValues.every(isAnalysisPanelValue)) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const values = Array.isArray(row.values) ? row.values.map((item) => {
    const value = analysisDictionary(item);
    const parentId = isAnalysisPanelValue(value.parentId) ? value.parentId : null;
    if (!isAnalysisPanelValue(value.id) || (value.parentId != null && parentId === null)) {
      throw new Error('ANALYSIS_RESULT_INVALID');
    }
    return { id: value.id, label: requiredText(value.label), parentId,
      count: typeof value.count === 'number' && Number.isSafeInteger(value.count) && value.count >= 0 ? value.count : undefined };
  }) : [];
  const ordered: AnalysisPanelSection['values'] = [];
  const hierarchical = row.hierarchical === true;
  if (hierarchical) {
    const children = new Map<AnalysisPanelValue | null, typeof values>();
    for (const value of values) {
      const siblings = children.get(value.parentId) ?? [];
      siblings.push(value);
      children.set(value.parentId, siblings);
    }
    const append = (parentId: AnalysisPanelValue | null, depth: number) => {
      const siblings = children.get(parentId) ?? [];
      children.delete(parentId);
      for (const { id, label, count } of siblings) {
        ordered.push({ id, label, count, depth });
        append(id, depth + 1);
      }
    };
    append(null, 0);
    if (ordered.length !== values.length) throw new Error('ANALYSIS_RESULT_INVALID');
  } else {
    for (const { id, label, count } of values) ordered.push({ id, label, count, depth: 0 });
  }
  return { id: requiredText(row.id), label: requiredText(row.label), select: row.select,
    status: row.status, activeValues: row.activeValues, values: ordered, hierarchical, reasonCode: String(row.reason_code ?? '') };
}

export function resolveAnalysisSurfaceModel(contract: unknown, request: AnalysisRequest, payload: unknown): AnalysisSurfaceModel {
  const { defaults, profile, declaredMeasures, search: searchContract } = viewProfile(contract, request.view_type);
  const displayLabels = {
    ...analysisDictionary(searchContract?.ui_labels), ...analysisDictionary(analysisDictionary(searchContract?.custom).ui_labels),
  };
  const displayLabel = (value: unknown, fallback: string) => typeof value === 'string' && value.trim() ? value.trim() : fallback;
  const booleanLabels = {
    boolean_true: displayLabel(displayLabels.boolean_true, FIELD_VALUE_TRUE_TEXT),
    boolean_false: displayLabel(displayLabels.boolean_false, FIELD_VALUE_FALSE_TEXT),
  };
  const response = analysisDictionary(payload);
  const totals = analysisDictionary(response.totals);
  if (response.scope !== 'filtered_dataset' || !Array.isArray(response.groups)
    || !Array.isArray(response.dimensions) || !Array.isArray(response.measures)
    || typeof totals.recordCount !== 'number' || !Number.isSafeInteger(totals.recordCount) || totals.recordCount < 0
    || (response.nextOffset !== null && (typeof response.nextOffset !== 'number'
      || !Number.isSafeInteger(response.nextOffset) || response.nextOffset <= (request.pivot_branch?.offset ?? request.offset ?? 0)))) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const search = analysisDictionary(response.search);
  const selectedSearchGroups = search.selectedGroups === undefined ? [] : names(search.selectedGroups);
  const defaultFilters = search.defaultFilters === undefined ? [] : names(search.defaultFilters);
  const activeFilters = search.activeFilters === undefined
    ? request.search_filters ?? (request.search_filter ? [request.search_filter] : [])
    : names(search.activeFilters);
  const searchGroups = Array.isArray(search.groups) ? search.groups.map((item) => {
    const row = analysisDictionary(item);
    return { key: requiredText(row.key), label: requiredText(row.label) };
  }) : [];
  if (selectedSearchGroups.some((key) => !searchGroups.some((group) => group.key === key))) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const dateFilters = Array.isArray(search.dateFilters) ? search.dateFilters.map((item) => {
    const row = analysisDictionary(item);
    if (!Array.isArray(row.options)) throw new Error('ANALYSIS_RESULT_INVALID');
    const options = row.options.map((item) => {
      const option = analysisDictionary(item);
      return { key: requiredText(option.key), label: requiredText(option.label) };
    });
    const activePeriods = names(row.activePeriods);
    if (activePeriods.some((key) => !options.some((option) => option.key === key))) {
      throw new Error('ANALYSIS_RESULT_INVALID');
    }
    return { key: requiredText(row.key), label: requiredText(row.label), options, activePeriods };
  }) : [];
  const panel = Array.isArray(search.panel) ? search.panel.map(decodeAnalysisPanelSection) : [];
  const nativeGrouping = selectedSearchGroups.length > 0;
  const branch = analysisDictionary(response.pivotBranch);
  if (request.pivot_branch) {
    const requested = request.pivot_branch;
    if (branch.axis !== requested.axis || branch.offset !== requested.offset || !Array.isArray(branch.path)
      || branch.path.length !== requested.path.length || branch.path.some((item, index) => {
        const segment = analysisDictionary(item);
        return segment.key !== requested.path[index].key || segment.offset !== requested.path[index].offset;
      })) throw new Error('ANALYSIS_RESULT_INVALID');
  } else if (response.pivotBranch !== undefined) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const effectiveAxes = analysisDictionary(request.pivot_branch ? branch.axes : search.pivotAxes);
  const axes = (request.pivot_branch || nativeGrouping) && request.view_type === 'pivot'
    ? { row: names(effectiveAxes.row), column: names(effectiveAxes.column) }
    : request.pivot_axes;
  const dimensions = response.dimensions.map(decodeField);
  const measures = response.measures.map(decodeField);
  const intervals = response.dimensions.flatMap((dimension, index) => {
    const row = analysisDictionary(dimension);
    const field = dimensions[index];
    const requested = request.intervals?.[field.name];
    if (requested && requested !== row.interval) throw new Error('ANALYSIS_RESULT_INVALID');
    if (row.intervalOptions === undefined) return [];
    const value = requiredText(row.interval);
    const options = names(row.intervalOptions);
    if (!['date', 'datetime'].includes(field.fieldType) || !options.includes(value)
      || options.length !== new Set(options).size) throw new Error('ANALYSIS_RESULT_INVALID');
    return [{ field, value, options }];
  });
  const expectedDimensions = axes ? [...axes.row, ...axes.column] : nativeGrouping ? null : request.dimensions;
  if ((expectedDimensions && JSON.stringify(dimensions.map(({ name }) => name)) !== JSON.stringify(expectedDimensions))
    || JSON.stringify(measures.map(({ name }) => name)) !== JSON.stringify(request.measures)) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  if (request.view_type === 'pivot' && !axes) throw new Error('ANALYSIS_RESULT_INVALID');
  const rawMargins = analysisDictionary(response.pivotMargins);
  const decodeMargins = (axis: PivotAxis) => {
    const entries = rawMargins[axis];
    if (!Array.isArray(entries)) throw new Error('ANALYSIS_RESULT_INVALID');
    const margins = new Map(entries.map((item) => {
      const entry = analysisDictionary(item);
      return [requiredText(entry.key), measureValues(entry.measures, measures)] as const;
    }));
    if (margins.size !== entries.length) throw new Error('ANALYSIS_RESULT_INVALID');
    return margins;
  };
  const pivotMargins = axes ? { row: decodeMargins('row'), column: decodeMargins('column') } : null;
  const rawLinks = analysisDictionary(response.pivotLinks);
  const decodeLinks = (axis: PivotAxis) => Object.fromEntries(
    Object.entries(analysisDictionary(rawLinks[axis])).map(([key, value]) => [key, requiredText(value)]),
  );
  const pivotLinks = { row: decodeLinks('row'), column: decodeLinks('column') };
  const axisEntries = analysisDictionary(response.pivotAxisEntries);
  const decodeAxisEntries = (axis: PivotAxis, fields: AnalysisField[]) => {
    const rows = axisEntries[axis];
    if (!Array.isArray(rows)) throw new Error('ANALYSIS_RESULT_INVALID');
    return rows.map((item) => {
      const row = analysisDictionary(item);
      const values = row.values;
      if (!Array.isArray(values) || values.length !== fields.length) throw new Error('ANALYSIS_RESULT_INVALID');
      return { key: requiredText(row.key), label: fields.map((field, index) => displayValue(values[index], field, booleanLabels)).join(' / ') };
    });
  };
  const pivotAxisEntries = (request.pivot_branch || request.pivot_window) && axes ? {
    row: decodeAxisEntries('row', dimensions.slice(0, axes.row.length)),
    column: decodeAxisEntries('column', dimensions.slice(axes.row.length)),
  } : undefined;
  const windows = analysisDictionary(response.pivotWindow);
  const axisWindow = (axis: PivotAxis) => {
    const entry = analysisDictionary(windows[axis]);
    const offset = request.pivot_window?.[axis];
    if (offset === undefined || entry.offset !== offset
      || (entry.previousOffset !== null && (!Number.isSafeInteger(entry.previousOffset) || Number(entry.previousOffset) < 0 || Number(entry.previousOffset) >= offset))
      || (entry.nextOffset !== null && (!Number.isSafeInteger(entry.nextOffset) || Number(entry.nextOffset) <= offset))) {
      throw new Error('ANALYSIS_RESULT_INVALID');
    }
    return { offset, previousOffset: entry.previousOffset as number | null, nextOffset: entry.nextOffset as number | null };
  };
  const pivotWindow = request.pivot_window && !request.pivot_branch ? { row: axisWindow('row'), column: axisWindow('column') } : undefined;
  const groups = response.groups.map((row) => {
    const group = analysisDictionary(row);
    const values = group.values;
    if (!Array.isArray(values) || values.length !== dimensions.length) throw new Error('ANALYSIS_RESULT_INVALID');
    const ranges = analysisDictionary(group.ranges);
    const keys = analysisDictionary(group.axisKeys);
    const axisKeys = axes ? { row: requiredText(keys.row), column: requiredText(keys.column) } : undefined;
    if (axisKeys && (!pivotMargins?.row.has(axisKeys.row) || !pivotMargins.column.has(axisKeys.column))) {
      throw new Error('ANALYSIS_RESULT_INVALID');
    }
    return {
      key: requiredText(group.key),
      axisKeys,
      keys: dimensions.map((field, index) => {
        const interval = analysisDictionary(response.dimensions[index]).interval;
        const range = interval ? ranges[`${field.name}:${interval}`] : null;
        const value = values[index];
        return JSON.stringify(range || (Array.isArray(value) ? value[0] : value));
      }),
      labels: dimensions.map((field, index) => displayValue(values[index], field, booleanLabels)),
      measures: measureValues(group.measures, measures),
    };
  });
  if (new Set(groups.map((group) => JSON.stringify(group.keys))).size !== groups.length) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const options = analysisDictionary(response.pivotOptions);
  let pivotOptions: PivotOptions | undefined;
  if (request.view_type === 'pivot' && response.pivotOptions !== undefined) {
    const configured = analysisDictionary(options.axes);
    if (!Array.isArray(options.dimensions) || !Array.isArray(options.measures)) throw new Error('ANALYSIS_RESULT_INVALID');
    pivotOptions = {
      dimensions: options.dimensions.map(decodeField), measures: options.measures.map(decodeField),
      axes: { row: names(configured.row), column: names(configured.column) },
    };
  }
  const graphType = profile.typeDefault;
  if (request.view_type === 'graph' && graphType !== 'bar' && graphType !== 'line' && graphType !== 'pie') {
    throw new Error('ANALYSIS_GRAPH_TYPE_UNSUPPORTED');
  }
  return {
    groups, measures, booleanLabels, intervals, searchGroups, selectedSearchGroups, defaultFilters, activeFilters, dateFilters, panel, viewType: request.view_type, totals: measureValues(totals.measures, measures),
    measureOptions: request.view_type === 'graph'
      ? [...declaredMeasures.filter((item) => !item.invisible).map(decodeField), ...measures.filter((item) => item.name === '__count')]
      : [],
    recordCount: totals.recordCount, nextOffset: typeof response.nextOffset === 'number' ? response.nextOffset : null,
    rowAxisSize: axes?.row.length ?? 0,
    pivotMargins, pivotLinks, pivotAxisEntries, pivotWindow, pivotOptions, pivotExport: response.pivotExport === 'xlsx',
    pivotLevels: axes ? {
      row: dimensions.slice(0, axes.row.length),
      column: dimensions.slice(axes.row.length),
    } : null,
    dimensionCount: dimensions.length,
    graphType: request.view_type === 'graph' && defaults.cumulated === false ? graphType as ChartType : null,
    stacked: defaults.stacked === true, drilldownAllowed: defaults.disableLinking === false,
  };
}

export function buildPivotMatrix(model: AnalysisSurfaceModel) {
  const buildRow = (key: string, label: string) => ({
    key, label, cells: new Map<string, AnalysisPoint>(), totals: model.pivotMargins?.row.get(key) ?? {},
  });
  const buildColumn = (key: string, label: string) => ({
    key, label, totals: model.pivotMargins?.column.get(key) ?? {},
  });
  const rows = new Map(model.pivotAxisEntries?.row.map(({ key, label }) => [key, buildRow(key, label)] as const));
  const columns = new Map(model.pivotAxisEntries?.column.map(({ key, label }) => [key, buildColumn(key, label)] as const));
  for (const point of model.groups) {
    if (!point.axisKeys) throw new Error('ANALYSIS_RESULT_INVALID');
    const { row: rowKey, column: columnKey } = point.axisKeys;
    const row = rows.get(rowKey) ?? buildRow(rowKey, point.labels.slice(0, model.rowAxisSize).join(' / '));
    if (row.cells.has(columnKey)) throw new Error('ANALYSIS_RESULT_INVALID');
    row.cells.set(columnKey, point);
    rows.set(rowKey, row);
    if (!columns.has(columnKey)) {
      columns.set(columnKey, buildColumn(columnKey, point.labels.slice(model.rowAxisSize).join(' / ')));
    }
  }
  return { rows: [...rows.values()], columns: [...columns.values()] };
}

export function supportsAnalysisChartMeasure(measure: AnalysisField): boolean {
  if (measure.operator === 'count' || measure.operator === 'count_distinct') return true;
  if (measure.operator === 'bool_and' || measure.operator === 'bool_or') return false;
  return ['integer', 'float', 'monetary'].includes(measure.fieldType);
}

export function buildAnalysisChart(model: AnalysisSurfaceModel, title: string, totalLabel: string): ChartDatasetViewModel | null {
  const measure = model.measures[0];
  if (!model.graphType || !measure || !supportsAnalysisChartMeasure(measure)) return null;
  const pie = model.graphType === 'pie';
  const categories = new Map<string, string>();
  const series = new Map<string, ChartSeriesView>();
  const values = model.groups.length ? model.groups : !model.dimensionCount && model.recordCount && model.totals[measure.name] !== null
    ? [{ key: '', keys: [], labels: [], measures: model.totals }] : [];
  for (const point of values) {
    const value = point.measures[measure.name];
    if (value === null) continue;
    if (typeof value !== 'number' || (pie && value < 0)) return null;
    const category = JSON.stringify(pie ? point.keys : point.keys.slice(0, 1));
    categories.set(category, (pie ? point.labels.join(' / ') : point.labels[0]) || totalLabel);
    const key = pie ? '' : JSON.stringify(point.keys.slice(1));
    const line = series.get(key) ?? {
      name: (pie ? '' : point.labels.slice(1).join(' / ')) || measure.label,
      metricKey: measure.name, metricLabel: measure.label, dimensionKey: '', dimensionLabel: '', points: [],
    };
    line.points.push({ dimensionValue: category, value, groupKey: point.key });
    series.set(key, line);
  }
  return {
    viewState: series.size ? 'ready' : 'empty', readonly: true, schema: '', chartKey: '',
    chartType: model.graphType, title, unit: '', series: [...series.values()],
    categories: [...categories.keys()], categoryLabels: Object.fromEntries(categories), stacked: model.stacked,
    errorCode: null, errorMessage: null, suggestedAction: null, stateMessage: '',
  };
}
