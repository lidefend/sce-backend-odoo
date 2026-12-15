import { resolveUnifiedPageContractV2 } from './unifiedPageContractV2';
import type { ChartDatasetViewModel, ChartSeriesView, ChartType } from '../presentation/chartDataset';
import { FIELD_VALUE_EMPTY_TEXT } from '../../utils/fieldSemantics';

type Dict = Record<string, unknown>;
export type AnalysisViewType = 'pivot' | 'graph';
type Value = number | boolean | string | null;
export type AnalysisField = { name: string; label: string; fieldType: string; selection?: unknown };

export type AnalysisRequest = {
  scene_key: string;
  query_revision: string;
  view_type: AnalysisViewType;
  dimensions: string[];
  measures: string[];
  context: Dict;
  offset?: number;
  search_filter?: string;
  favorite_filter?: string;
  filters?: { field: unknown; operator: unknown; value: unknown }[];
  search_term?: string;
  drilldown?: string;
};

type AnalysisPoint = { key: string; keys: string[]; labels: string[]; measures: Record<string, Value> };
export type AnalysisSurfaceModel = {
  viewType: AnalysisViewType;
  rowAxisSize: number;
  dimensionCount: number;
  measures: AnalysisField[];
  measureOptions: AnalysisField[];
  groups: AnalysisPoint[];
  totals: Record<string, Value>;
  recordCount: number;
  nextOffset: number | null;
  drilldownAllowed: boolean;
  graphType: ChartType | null;
  stacked: boolean;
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

function viewProfile(contract: unknown, type: AnalysisViewType) {
  const page = resolveUnifiedPageContractV2(contract);
  const profile = type === 'pivot' ? page?.layoutContract?.pivotProfile : page?.layoutContract?.graphProfile;
  if (!profile || !profile.defaults || !Array.isArray(profile.measures) || page?.pageInfo.viewType !== type) {
    throw new Error('ANALYSIS_CONTRACT_INCOMPLETE');
  }
  const authority = analysisDictionary(profile.sourceAuthority);
  if (authority.kind !== `native_${type}_view_projection`
    || authority.runtime_carrier !== `ui.contract.v2.layoutContract.${type}Profile`
    || authority.projection_only !== true || authority.no_business_fact_authority !== true) {
    throw new Error('ANALYSIS_SOURCE_AUTHORITY_MISSING');
  }
  return { profile, declaredMeasures: profile.measures.map(analysisDictionary), defaults: analysisDictionary(profile.defaults) };
}

export function buildAnalysisRequest(
  contract: unknown, viewType: AnalysisViewType, context: Dict, filter: {
    preset: string;
    favorite: string;
    term: string;
    domain: unknown[];
    hasUnsupportedDomain: boolean;
    measure?: string;
  },
): AnalysisRequest {
  const { profile, declaredMeasures, defaults } = viewProfile(contract, viewType);
  if (filter.hasUnsupportedDomain) throw new Error('ANALYSIS_FILTER_UNAVAILABLE');
  const filters = filter.domain.map((item) => {
    if (!Array.isArray(item) || item.length !== 3) throw new Error('ANALYSIS_FILTER_UNAVAILABLE');
    const [field, operator, value] = item;
    return { field, operator, value };
  });
  const grouping = viewType === 'pivot'
    ? [...names(defaults.rowGroupBy), ...names(defaults.columnGroupBy)] : names(defaults.groupBy);
  const dimensions = grouping.map((item) => item.split(':')[0]);
  if (new Set(dimensions).size !== dimensions.length) throw new Error('ANALYSIS_GROUPING_UNAVAILABLE');
  const defaultMeasure = viewType === 'graph' ? requiredText(defaults.measure) : '';
  const selected = viewType === 'graph' && filter.measure
    && (filter.measure === defaultMeasure || declaredMeasures.some((item) => item.name === filter.measure && !item.invisible))
    ? filter.measure : defaultMeasure;
  const snapshot = analysisDictionary(analysisDictionary(contract).snapshot ?? contract);
  const identity = analysisDictionary(analysisDictionary(snapshot.sceneEnvelope).identity);
  return {
    scene_key: requiredText(identity.key),
    query_revision: requiredText(profile.queryRevision),
    view_type: viewType,
    dimensions,
    measures: viewType === 'pivot' ? names(defaults.measures) : [selected],
    context,
    ...(filter.preset ? { search_filter: filter.preset } : {}),
    ...(filter.favorite ? { favorite_filter: filter.favorite } : {}),
    ...(filter.term ? { search_term: filter.term } : {}),
    ...(filters.length ? { filters } : {}),
  };
}

function decodeField(value: unknown): AnalysisField {
  const field = analysisDictionary(value);
  return {
    name: requiredText(field.name), label: requiredText(field.label),
    fieldType: requiredText(field.fieldType), selection: field.selection,
  };
}

function displayValue(value: unknown, field: AnalysisField): string {
  if (value === null || value === undefined || value === false || value === '') return FIELD_VALUE_EMPTY_TEXT;
  if (Array.isArray(value)) return requiredText(value[1]);
  if (field.fieldType === 'selection' && Array.isArray(field.selection)) {
    return requiredText(field.selection.find((pair) => Array.isArray(pair) && pair[0] === value)?.[1]);
  }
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

export function resolveAnalysisSurfaceModel(contract: unknown, request: AnalysisRequest, payload: unknown): AnalysisSurfaceModel {
  const { defaults, profile, declaredMeasures } = viewProfile(contract, request.view_type);
  const response = analysisDictionary(payload);
  const totals = analysisDictionary(response.totals);
  if (response.scope !== 'filtered_dataset' || !Array.isArray(response.groups)
    || !Array.isArray(response.dimensions) || !Array.isArray(response.measures)
    || typeof totals.recordCount !== 'number' || !Number.isSafeInteger(totals.recordCount) || totals.recordCount < 0
    || (response.nextOffset !== null && (typeof response.nextOffset !== 'number'
      || !Number.isSafeInteger(response.nextOffset) || response.nextOffset <= (request.offset ?? 0)))) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const dimensions = response.dimensions.map(decodeField);
  const measures = response.measures.map(decodeField);
  if (JSON.stringify(dimensions.map(({ name }) => name)) !== JSON.stringify(request.dimensions)
    || JSON.stringify(measures.map(({ name }) => name)) !== JSON.stringify(request.measures)) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const groups = response.groups.map((row) => {
    const group = analysisDictionary(row);
    const values = group.values;
    if (!Array.isArray(values) || values.length !== dimensions.length) throw new Error('ANALYSIS_RESULT_INVALID');
    const ranges = analysisDictionary(group.ranges);
    return {
      key: requiredText(group.key),
      keys: dimensions.map((field, index) => {
        const interval = analysisDictionary(response.dimensions[index]).interval;
        const range = interval ? ranges[`${field.name}:${interval}`] : null;
        const value = values[index];
        return JSON.stringify(range || (Array.isArray(value) ? value[0] : value));
      }),
      labels: dimensions.map((field, index) => displayValue(values[index], field)),
      measures: measureValues(group.measures, measures),
    };
  });
  if (new Set(groups.map((group) => JSON.stringify(group.keys))).size !== groups.length) {
    throw new Error('ANALYSIS_RESULT_INVALID');
  }
  const graphType = profile.typeDefault;
  if (request.view_type === 'graph' && graphType !== 'bar' && graphType !== 'line' && graphType !== 'pie') {
    throw new Error('ANALYSIS_GRAPH_TYPE_UNSUPPORTED');
  }
  return {
    groups, measures, viewType: request.view_type, totals: measureValues(totals.measures, measures),
    measureOptions: request.view_type === 'graph'
      ? [...declaredMeasures.filter((item) => !item.invisible).map(decodeField), ...measures.filter((item) => item.name === '__count')]
      : [],
    recordCount: totals.recordCount, nextOffset: typeof response.nextOffset === 'number' ? response.nextOffset : null,
    rowAxisSize: request.view_type === 'pivot' ? names(defaults.rowGroupBy).length : 0,
    dimensionCount: dimensions.length,
    graphType: request.view_type === 'graph' && defaults.cumulated === false ? graphType as ChartType : null,
    stacked: defaults.stacked === true, drilldownAllowed: defaults.disableLinking === false,
  };
}

export function buildPivotMatrix(model: AnalysisSurfaceModel) {
  const rows = new Map<string, { key: string; label: string; cells: Map<string, AnalysisPoint> }>();
  const columns = new Map<string, string>();
  for (const point of model.groups) {
    const rowKey = JSON.stringify(point.keys.slice(0, model.rowAxisSize));
    const columnKey = JSON.stringify(point.keys.slice(model.rowAxisSize));
    const row = rows.get(rowKey) ?? {
      key: rowKey, label: point.labels.slice(0, model.rowAxisSize).join(' / '), cells: new Map(),
    };
    if (row.cells.has(columnKey)) throw new Error('ANALYSIS_RESULT_INVALID');
    row.cells.set(columnKey, point);
    rows.set(rowKey, row);
    columns.set(columnKey, point.labels.slice(model.rowAxisSize).join(' / '));
  }
  return { rows: [...rows.values()], columns: [...columns].map(([key, label]) => ({ key, label })) };
}

export function buildAnalysisChart(model: AnalysisSurfaceModel, title: string, totalLabel: string): ChartDatasetViewModel | null {
  const measure = model.measures[0];
  if (!model.graphType || !measure) return null;
  const pie = model.graphType === 'pie';
  const categories = new Map<string, string>();
  const series = new Map<string, ChartSeriesView>();
  const values = model.groups.length ? model.groups : !model.dimensionCount && model.recordCount && model.totals[measure.name] !== null
    ? [{ key: '', keys: [], labels: [], measures: model.totals }] : [];
  for (const point of values) {
    const value = point.measures[measure.name];
    if (value === null || value === false) continue;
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
