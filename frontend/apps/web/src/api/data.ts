import type { RelationQuickCreateSource } from '../../../../packages/schema/src/nativeRelationQuickCreate';
export type { RelationQuickCreateSource } from '../../../../packages/schema/src/nativeRelationQuickCreate';
import { intentRequest, intentRequestRaw } from './intents';
import type {
  ContractFailureMeta,
  ContractIdempotencyMeta,
} from './contractTypes';
import type {
  ApiDataListResult,
  ApiDataReadResult,
  ApiDataListRequest,
  ApiDataListContextLayer,
  ApiDataReadRequest,
} from '@sc/schema';

export async function listRecords(params: {
  model: string;
  fields?: string[] | '*';
  domain?: unknown[];
  domain_raw?: string;
  need_total?: boolean;
  need_aggregates?: boolean;
  group_by?: string | string[];
  group_offset?: number;
  need_group_total?: boolean;
  group_sample_limit?: number;
  group_limit?: number;
  group_page_size?: number;
  limit?: number;
  offset?: number;
  order?: string;
  search_term?: string;
  search_mode?: ApiDataListRequest['search_mode'];
  context?: Record<string, unknown>;
  fieldSemantics?: Array<Record<string, unknown>>;
  columnLabels?: Record<string, string>;
  context_raw?: string;
  relation_context?: ApiDataListRequest['relation_context'];
  relation_search?: ApiDataListRequest['relation_search'];
  group_page_offsets?: ApiDataListRequest['group_page_offsets'];
  silentErrors?: boolean;
}) {
  const payload: ApiDataListRequest = {
    op: 'list',
    model: params.model,
    fields: params.fields ?? ['id', 'name'],
    domain: params.domain ?? [],
    domain_raw: params.domain_raw ?? '',
    need_total: params.need_total,
    need_aggregates: params.need_aggregates,
    field_semantics: params.fieldSemantics ?? [],
    group_by: params.group_by,
    group_offset: params.group_offset,
    need_group_total: params.need_group_total,
    group_sample_limit: params.group_sample_limit,
    group_limit: params.group_limit,
    group_page_size: params.group_page_size,
    group_page_offsets: params.group_page_offsets,
    limit: params.limit,
    offset: params.offset ?? 0,
    order: params.order ?? '',
    search_term: params.search_term,
    search_mode: params.search_mode,
    context: params.context ?? {},
    context_raw: params.context_raw ?? '',
    ...(params.relation_context ? { relation_context: params.relation_context } : {}),
    ...(params.relation_search ? { relation_search: params.relation_search } : {}),
  };
  return intentRequest<ApiDataListResult>({
    intent: 'api.data',
    params: payload,
    silentErrors: Boolean(params.silentErrors),
  });
}

export async function listRecordsRaw(params: {
  model: string;
  fields?: string[] | '*';
  domain?: unknown[];
  domain_raw?: string;
  filter_domain_raw?: ApiDataListRequest['filter_domain_raw'];
  need_total?: boolean;
  need_aggregates?: boolean;
  field_semantics?: Array<Record<string, unknown>>;
  group_by?: string | string[];
  group_offset?: number;
  need_group_total?: boolean;
  group_sample_limit?: number;
  group_limit?: number;
  group_page_size?: number;
  limit?: number;
  offset?: number;
  order?: string;
  search_term?: string;
  context?: Record<string, unknown>;
  context_raw?: string;
  filter_context?: ApiDataListContextLayer[];
}) {
  const payload: ApiDataListRequest = {
    op: 'list',
    model: params.model,
    fields: params.fields ?? ['id', 'name'],
    domain: params.domain ?? [],
    domain_raw: params.domain_raw ?? '',
    filter_domain_raw: params.filter_domain_raw,
    need_total: params.need_total,
    need_aggregates: params.need_aggregates,
    field_semantics: params.field_semantics ?? [],
    group_by: params.group_by,
    group_offset: params.group_offset,
    need_group_total: params.need_group_total,
    group_sample_limit: params.group_sample_limit,
    group_limit: params.group_limit,
    group_page_size: params.group_page_size,
    limit: params.limit,
    offset: params.offset ?? 0,
    order: params.order ?? '',
    search_term: params.search_term,
    context: params.context ?? {},
    context_raw: params.context_raw ?? '',
    filter_context: params.filter_context,
  };
  return intentRequestRaw<ApiDataListResult>({
    intent: 'api.data',
    params: payload,
  });
}

export async function readRecord(params: {
  model: string;
  ids: number[];
  fields?: string[] | '*';
  context?: Record<string, unknown>;
  fieldAction?: string;
}) {
  const payload: ApiDataReadRequest = {
    op: 'read',
    model: params.model,
    ids: params.ids,
    fields: params.fields ?? ['id', 'name'],
    context: params.context ?? {},
    ...(params.fieldAction !== undefined ? { field_action: params.fieldAction } : {}),
  };
  return intentRequest<ApiDataReadResult>({
    intent: 'api.data',
    params: payload,
  });
}

export async function defaultRecord(params: {
  model: string;
  fields?: string[] | '*';
  context?: Record<string, unknown>;
}) {
  return intentRequest<{ record: Record<string, unknown> }>({
    intent: 'api.data',
    params: {
      op: 'default_get',
      model: params.model,
      fields: params.fields ?? ['id', 'name'],
      context: params.context ?? {},
    },
  });
}

export async function readRecordRaw(params: {
  model: string;
  ids: number[];
  fields?: string[] | '*';
  context?: Record<string, unknown>;
}) {
  const payload: ApiDataReadRequest = {
    op: 'read',
    model: params.model,
    ids: params.ids,
    fields: params.fields ?? ['id', 'name'],
    context: params.context ?? {},
  };
  return intentRequestRaw<ApiDataReadResult>({
    intent: 'api.data',
    params: payload,
  });
}

export async function createRecord(params: {
  model: string;
  vals: Record<string, unknown>;
  context?: Record<string, unknown>;
}) {
  const context = params.context ?? {};
  return intentRequest<{ id: number }>({
    intent: 'api.data',
    context,
    params: {
      op: 'create',
      model: params.model,
      vals: params.vals,
      context,
    },
  });
}

type RecordWriteVersionRequest =
  | { ifMatch: string; returnFields: readonly [string, ...string[]]; fieldAction?: string }
  | { ifMatch?: never; returnFields?: never; fieldAction?: never };

export async function writeRecord(params: {
  model: string;
  ids: number[];
  vals: Record<string, unknown>;
  context?: Record<string, unknown>;
} & RecordWriteVersionRequest) {
  return intentRequest<{
    ids: number[];
    record_version?: string;
    record_status?: 'available' | 'unavailable';
    record?: Record<string, unknown>;
    field_results?: unknown;
  }>({
    intent: 'api.data',
    params: {
      op: 'write',
      model: params.model,
      ids: params.ids,
      vals: params.vals,
      context: params.context ?? {},
      ...(params.ifMatch !== undefined ? { if_match: params.ifMatch, return_fields: params.returnFields } : {}),
      ...(params.fieldAction !== undefined ? { field_action: params.fieldAction } : {}),
    },
  });
}

export async function unlinkRecord(params: {
  model: string;
  ids: number[];
  context?: Record<string, unknown>;
  requestId?: string;
  idempotencyKey?: string;
  dryRun?: boolean;
}) {
  return intentRequest<ApiDataUnlinkContract>({
    intent: 'api.data.unlink',
    params: {
      model: params.model,
      ids: params.ids,
      context: params.context ?? {},
      request_id: params.requestId,
      idempotency_key: params.idempotencyKey,
      dry_run: Boolean(params.dryRun),
    },
  });
}

export type ApiDataImportMessage = {
  row_label?: string;
  type: string;
  message: string;
  record?: Record<string, unknown> | null;
};

export type NativeImportField = {
  id: string; name?: string; string: string; type: string;
  required?: boolean; fields?: NativeImportField[];
};
export type ApiDataImportContract = {
  phase?: 'describe' | 'inspect' | 'validate' | 'execute';
  native_fields?: NativeImportField[];
  idempotency_policy?: unknown;
  receipt_status?: 'available' | 'restricted';
  native_templates?: Array<{ label: string; template: string; file_name?: string }>;
  native_options?: Record<string, unknown>;
  update_export?: { enabled: boolean; fields: string[]; import_compatible: boolean; label: string; empty_label: string };
  option_fields?: Array<{ name: string; label: string; type: "boolean" | "text" }>;
  wizard?: Record<string, string>;
  model: string;
  file_name: string;
  file_digest: string;
  headers: string[];
  mapping: Array<string | false>;
  preview: string[][];
  file_length: number;
  advanced_mode: boolean;
  dry_run: boolean;
  ids: number[];
  imported_count: number;
  messages: ApiDataImportMessage[];
  error_count: number;
  valid: boolean;
} & ApiIdempotencyContract;

export async function importRecords(params: {
  model: string;
  fileName: string;
  fileBase64: string;
  fileType?: string;
  fields?: Array<string | false>;
  columns?: string[];
  dryRun?: boolean;
  phase?: 'describe' | 'inspect' | 'validate' | 'execute';
  hasHeaders?: boolean;
  options?: Record<string, unknown>;
  context?: Record<string, unknown>;
  requestId?: string;
  idempotencyKey?: string;
  signal?: AbortSignal;
}) {
  return intentRequest<ApiDataImportContract>({
    intent: 'api.data.import',
    params: {
      model: params.model,
      file_name: params.fileName,
      file: params.fileBase64,
      file_type: params.fileType ?? '',
      fields: params.fields,
      columns: params.columns,
      dry_run: Boolean(params.dryRun),
      phase: params.phase,
      has_headers: params.hasHeaders,
      options: params.options ?? {},
      context: params.context ?? {},
      request_id: params.requestId,
      ...(params.phase === 'execute' ? { idempotency_key: params.idempotencyKey } : {}),
    },
  }, { signal: params.signal });
}

export async function saveSearchFavorite(params: {
  model: string;
  name: string;
  domain?: unknown[];
  context?: Record<string, unknown>;
  order?: string;
  action_id?: number;
  is_default?: boolean;
  is_shared?: boolean;
  isShared?: boolean;
}) {
  return intentRequest<{ id: number; name: string; model: string; is_shared: boolean; is_default?: boolean; search_version?: number }>({
    intent: 'search.favorite.set',
    params: {
      model: params.model,
      name: params.name,
      domain: params.domain ?? [],
      context: params.context ?? {},
      order: params.order ?? '',
      action_id: params.action_id,
      is_default: Boolean(params.is_default),
      is_shared: Boolean(params.is_shared ?? params.isShared),
    },
  });
}

export type ApiIdempotencyContract = ContractIdempotencyMeta;
export type ApiFailureMeta = ContractFailureMeta;

export type ApiDataWriteContract = {
  id: number;
  model: string;
  written_fields: string[];
  values: Record<string, unknown>;
  dry_run?: boolean;
} & ApiIdempotencyContract;

export type ApiDataUnlinkContract = {
  ids: number[];
  deleted_count?: number;
  model?: string;
  dry_run?: boolean;
} & ApiIdempotencyContract;

export type ApiDataExportCsvResult = {
  file_name: string;
  mime_type: string;
  content_b64: string;
  count: number;
  fields: string[];
  column_labels?: Record<string, string>;
};

export type ApiDataBatchResult = {
  model: string;
  action: string;
  succeeded: number;
  failed: number;
  batch_id: string;
  expires_at: string;
} & ApiIdempotencyContract;

export async function writeRecordV6(params: {
  model: string;
  id: number;
  values: Record<string, unknown>;
  context?: Record<string, unknown>;
  requestId?: string;
  idempotencyKey?: string;
}) {
  return intentRequest<ApiDataWriteContract>({
    intent: 'api.data.write',
    params: {
      model: params.model,
      id: params.id,
      values: params.values,
      context: params.context ?? {},
      request_id: params.requestId,
      idempotency_key: params.idempotencyKey,
    },
  });
}

export async function writeRecordV6Raw(params: {
  model: string;
  id: number;
  values: Record<string, unknown>;
  context?: Record<string, unknown>;
  ifMatch?: string;
  requestId?: string;
  idempotencyKey?: string;
}) {
  return intentRequestRaw<ApiDataWriteContract>({
    intent: 'api.data.write',
    params: {
      model: params.model,
      id: params.id,
      values: params.values,
      context: params.context ?? {},
      if_match: params.ifMatch,
      request_id: params.requestId,
      idempotency_key: params.idempotencyKey,
    },
  });
}

export async function exportRecordsCsv(params: {
  model: string;
  importCompatible?: boolean;
  fields?: string[] | '*';
  domain?: unknown[];
  ids?: number[];
  order?: string;
  limit?: number;
  context?: Record<string, unknown>;
  fieldSemantics?: Array<Record<string, unknown>>;
  columnLabels?: Record<string, string>;
  signal?: AbortSignal;
}) {
  return intentRequest<ApiDataExportCsvResult>({
    intent: 'api.data',
    params: {
      op: 'export_csv',
      import_compatible: params.importCompatible ?? false,
      model: params.model,
      fields: params.fields ?? ['id', 'name'],
      domain: params.domain ?? [],
      ids: params.ids ?? [],
      order: params.order ?? '',
      limit: params.limit,
      context: params.context ?? {},
      field_semantics: params.fieldSemantics ?? [],
      column_labels: params.columnLabels ?? {},
    },
  }, { signal: params.signal });
}

export async function batchUpdateRecords(params: {
  model: string;
  ids: number[];
  action?: 'archive' | 'activate' | 'assign' | string;
  assigneeId?: number;
  vals?: Record<string, unknown>;
  ifMatchMap?: Record<number, string> | Record<string, string>;
  idempotencyKey?: string;
  context?: Record<string, unknown>;
}) {
  return intentRequest<ApiDataBatchResult>({
    intent: 'api.data.batch',
    params: {
      model: params.model,
      ids: params.ids,
      action: params.action ?? '',
      assignee_id: params.assigneeId,
      vals: params.vals ?? {},
      if_match_map: params.ifMatchMap ?? {},
      idempotency_key: params.idempotencyKey ?? '',
      context: params.context ?? {},
    },
  });
}

export function queryBatchResult(input: {
  model: string;
  batchId: string;
  context: Record<string, unknown>;
} & ({ op: 'read'; cursor?: string; limit: number } | { op: 'export_csv' })) {
  return intentRequest<Record<string, unknown>>({
    intent: 'batch.result.query',
    params: {
      op: input.op, model: input.model, batch_id: input.batchId, context: input.context,
      ...(input.op === 'read' ? { limit: input.limit, ...(input.cursor !== undefined ? { cursor: input.cursor } : {}) } : {}),
    },
  });
}

export function quickCreateRecordRelation(input: {
  model: string; source: RelationQuickCreateSource; keyword: string; context: Record<string, unknown>;
}) {
  return intentRequest<{ id: number; label: string; outcome: 'matched' | 'created' }>({
    intent: 'api.data',
    params: { op: 'relation_quick_create', ...input },
  });
}
