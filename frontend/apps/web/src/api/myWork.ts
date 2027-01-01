import { routeAuthorityEntries, type RouteAuthorityContract } from '../app/routeAuthority';
import { prepareModelAction } from './executeModelAction';
import { contractGapError } from '../app/contract/contractGap';
import type { NativeRecordActionEntry } from '../app/contract/nativeRecordAction';
import { intentRequest } from './intents';
import type {
  ContractFailureMeta,
  ContractIdempotencyMeta,
  ContractReasonCount,
  ContractReasonedFailure,
} from './contractTypes';

export type MyWorkSummaryItem = {
  key: 'todo' | 'owned' | 'mentions' | 'following' | string;
  label: string;
  count: number;
  scene_key: string;
};

export type MyWorkSection = {
  key: 'todo' | 'owned' | 'mentions' | 'following' | string;
  label: string;
  scene_key: string;
};

export type MyWorkRecordItem = {
  id: number;
  title: string;
  model: string;
  record_id: number;
  deadline?: string;
  scene_key: string;
  section?: string;
  section_label?: string;
  source?: string;
  action_label?: string;
  action_key?: string;
  reason_code?: string;
  priority?: 'high' | 'medium' | 'low' | string;
  target?: {
    kind?: 'record' | 'scene' | 'action' | string;
    scene_key?: string;
    model?: string;
    record_id?: number;
    action_id?: number;
    menu_id?: number;
    route?: string;
  };
};

export type FailureMeta = ContractFailureMeta;
export type IdempotencyMeta = ContractIdempotencyMeta;

export type MyWorkSummaryResponse = {
  generated_at: string;
  sections?: MyWorkSection[];
  summary: MyWorkSummaryItem[];
  items: MyWorkRecordItem[];
  filters?: {
    section: string;
    source: string;
    reason_code: string;
    search: string;
    filtered_count: number;
    total_before_filter: number;
    sort_by?: string;
    sort_dir?: 'asc' | 'desc' | string;
    page?: number;
    page_size?: number;
    total_pages?: number;
  };
  status?: {
    state: 'READY' | 'EMPTY' | 'FILTER_EMPTY' | string;
    reason_code: string;
    message: string;
    hint: string;
  };
  facets?: {
    source_counts?: Array<{ key: string; count: number }>;
    reason_code_counts?: Array<{ key: string; count: number }>;
    section_counts?: Array<{ key: string; count: number }>;
    section_counts_filtered?: Array<{ key: string; count: number }>;
    priority_counts?: Array<{ key: string; count: number }>;
  };
  visibility?: {
    partial_data_hidden?: boolean;
    message?: string;
    restricted_sources?: Array<{
      model: string;
      readable: boolean;
      reason: string;
    }>;
  };
  product_workspace?: ProductMyWorkWorkspace;
};

export type ProductMyWorkAction = {
  key: string;
  label: string;
  intent: string;
  params: Record<string, unknown>;
  requires_reason?: boolean;
  reason_label?: string;
  reason_help?: string;
  next_state?: string;
  presentation?: {
    tier?: 'primary' | 'secondary' | 'overflow' | string;
    semantic?: 'default' | 'destructive' | string;
    requires_confirmation?: boolean;
    requires_reason?: boolean;
  };
};

export type ProductMyWorkMoney = {
  value: number | null;
  currency: string;
  currency_symbol?: string;
  digits?: number;
};

export type ProductMyWorkFact = {
  key: string;
  label: string;
  value?: string;
  field_group?: 'business' | 'audit' | string;
  display_role?: 'text' | 'money' | 'datetime' | string;
  money?: ProductMyWorkMoney;
};

export type ReviewDecision = { method: string; purpose: 'approve' | 'reject'; source_key: string };
export type ProductMyWorkItem = {
  decisions?: ReviewDecision[];
  key: string;
  scene_key?: string;
  section: 'todo' | 'initiated' | 'completed' | string;
  business_type: string;
  record: { label: string };
  state: { key: string; label: string };
  create_uid?: { id: number; label: string };
  create_date?: string;
  write_uid?: { id: number; label: string };
  write_date?: string;
  facts: ProductMyWorkFact[];
  search_text: string;
  sort_values: Record<string, string | number | null>;
  actions: ProductMyWorkAction[];
  completed_event?: { code?: string; label?: string; at?: string };
  target: {
    route: string;
    scene_key?: string;
    model: string;
    record_id: number;
    work_item_origin?: NativeRecordActionEntry['work_item_origin'];
    action_ref?: string;
    action_xmlid?: string;
    menu_xmlid?: string;
    action_id?: number;
    menu_id?: number;
  };
  source_authority: string;
};

export type ProductMyWorkWorkspace = {
  version: string;
  query_scope: Record<string, unknown>;
  sections: Array<{ key: string; label: string; count: number; items: ProductMyWorkItem[] }>;
  counts: Record<string, number>;
  total: number;
  completed_unavailable_reason?: string;
  presentation: {
    description: string;
    search_label: string;
    search_placeholder: string;
    default_sort: string;
    sort_options: Array<{ key: string; label: string; kind: 'text_desc' | 'text_asc' | 'number_desc' | 'number_asc' | string }>;
    quick_links: Array<{ key: string; label: string; detail?: string; route: string; scene_key?: string }>;
  };
  source_authority: string;
};

export async function prepareProductMyWorkAction(
  item: ProductMyWorkItem, action: ProductMyWorkAction, ownsOperation: () => boolean,
  routeAuthority: RouteAuthorityContract | null = null,
) {
  type Result = { success?: boolean; message?: string };
  if (action.intent !== 'execute_button') {
    return {
      requiresReason: action.requires_reason === true,
      optionalReason: false,
      confirmationMessage: '',
      reasonPresentation: undefined,
      refreshPolicy: { on_success: ['scene_projection'] },
      execute: async (reason: string) => ({ value: await intentRequest<Result>({
        intent: action.intent,
        params: { ...action.params, ...(action.requires_reason ? { reason } : {}) },
      }) }),
    };
  }
  const button = action.params.button as Record<string, unknown> | undefined;
  const model = String(action.params.model || '');
  const recordId = Number(action.params.res_id || 0);
  if (button?.type !== 'object' || !button.name || model !== item.target.model || recordId !== item.target.record_id) {
    throw contractGapError({ kind: 'contract_defect', missing: 'workItem.action.target',
      requiredDeclarationLayer: 'P0/P1: work item action projection' }, '工作项缺少对应记录的动作身份');
  }
  const source = action.params.meta as NativeRecordActionEntry | undefined;
  let sceneKey = source?.work_item_origin
    ? ''
    : String(source?.scene_key || item.target.scene_key || item.scene_key || '').trim();
  if (!sceneKey && source?.action_id && source.menu_id && !source.work_item_origin) {
    const keys = new Set(routeAuthorityEntries(routeAuthority).filter(entry =>
      entry.model === model && entry.action_id === Number(source.action_id)
      && entry.menu_id === Number(source.menu_id) && entry.allowed_operation === 'read' && entry.scene_key,
    ).map(entry => entry.scene_key));
    if (keys.size === 1) sceneKey = [...keys][0] || '';
  }
  const prepared = await prepareModelAction({
    model, recordId, method: String(button.name),
    actionId: String(button.action_id || '') || undefined,
    backendIdentity: String(button.backend_identity || '') || undefined,
    sourceWidgetId: String(button.source_widget_id || '') || undefined,
    sourceActionKey: String(button.source_action_key || '') || undefined,
    meta: { ...source, ...(sceneKey ? { scene_key: sceneKey } : {}) },
  }, ownsOperation);
  if (!prepared) return;
  if (prepared.prompt.requiredParams?.some(key => key !== 'reason')) {
    throw contractGapError({ kind: 'contract_defect', missing: 'action.required_params',
      requiredDeclarationLayer: 'P0/P1: work item input contract' }, '工作项缺少动作声明的必填参数');
  }
  const requiresReason = action.requires_reason === true || prepared.prompt.requiresReason === true
    || prepared.prompt.requiredParams?.includes('reason') === true;
  return {
    requiresReason,
    optionalReason: !requiresReason && prepared.prompt.optionalReason === true,
    confirmationMessage: prepared.confirmation?.message || '',
    reasonPresentation: prepared.prompt.reasonPresentation,
    refreshPolicy: prepared.refreshPolicy,
    execute: (reason: string) => prepared.execute<Result>(
      requiresReason || (prepared.prompt.optionalReason && reason.trim()) ? { reason: reason.trim() } : {},
    ),
  };
}

/**
 * `limit` / `limit_each` / `pageSize` 均为声明层（`my.work.summary`）缺省值：
 * 前端不持有产品取数规模，未显式传入时由后端声明缺省决定。
 */
export async function fetchMyWorkSummary(
  limit?: number,
  limitEach?: number,
  options?: {
    page?: number;
    pageSize?: number;
    sortBy?: string;
    sortDir?: 'asc' | 'desc';
    section?: string;
    source?: string;
    reasonCode?: string;
    search?: string;
  },
) {
  const params = {
    product_workspace: 'global',
    limit,
    limit_each: limitEach,
    page: options?.page ?? 1,
    page_size: options?.pageSize ?? limit,
    sort_by: options?.sortBy ?? 'id',
    sort_dir: options?.sortDir ?? 'desc',
    section: options?.section ?? 'all',
    source: options?.source ?? 'all',
    reason_code: options?.reasonCode ?? 'all',
    search: options?.search ?? '',
  };
  return intentRequest<MyWorkSummaryResponse>({
    intent: 'my.work.summary',
    params,
  });
}

export type MyWorkCompleteResult = {
  id: number;
  source: string;
  success: boolean;
  reason_code: string;
  message: string;
  done_at: string;
} & FailureMeta &
  IdempotencyMeta;

export async function completeMyWorkItem(params: {
  id: number;
  source: string;
  note?: string;
  request_id?: string;
  idempotency_key?: string;
}) {
  return intentRequest<MyWorkCompleteResult>({
    intent: 'my.work.complete',
    params,
  });
}

export type MyWorkBatchFailedItem = {
  id: number;
} & ContractReasonedFailure;

export type MyWorkCompleteBatchResult = {
  execution_mode?: 'full' | 'retry' | string;
  source: string;
  success: boolean;
  reason_code: string;
  message: string;
  done_count: number;
  failed_count: number;
  completed_ids: number[];
  failed_items: MyWorkBatchFailedItem[];
  failed_retry_ids?: number[];
  failed_groups?: Array<{
    reason_code: string;
    count: number;
    retryable_count: number;
    suggested_action?: string;
    sample_ids?: number[];
  }>;
  retry_request?: {
    intent: 'my.work.complete_batch' | string;
    params?: {
      source?: string;
      retry_ids?: number[];
      note?: string;
      request_id?: string;
    };
  } | null;
  failed_reason_summary: ContractReasonCount[];
  failed_retryable_summary?: { retryable: number; non_retryable: number };
  todo_remaining?: number;
  done_at: string;
} & IdempotencyMeta;

export async function completeMyWorkItemsBatch(params: {
  ids: number[];
  retry_ids?: number[];
  source: string;
  note?: string;
  request_id?: string;
  idempotency_key?: string;
}) {
  return intentRequest<MyWorkCompleteBatchResult>({
    intent: 'my.work.complete_batch',
    params,
  });
}

export type ApprovalItem = ProductMyWorkItem & {
  applicant: string;
  submitted: string;
  business_state: string;
  steps: Array<{ id: number; name: string; label: string; actor: string; at: string; comment: string }>;
};

export type ApprovalQuery = {
  section?: string; page?: number; search?: string; business_type?: string;
  focus_step?: number; result_step?: number;
  project?: string; since?: string; until?: string; count_only?: boolean;
};

export type ApprovalWorkspace = ProductMyWorkWorkspace & {
  section: string;
  page: number;
  page_size: number;
  facets: { business_type: string[]; project: string[] };
  presentation: { title: string };
  outcome?: { step_id: number; decision: string; flow: string; business: string };
};

export async function fetchApprovals(query: ApprovalQuery) {
  const data = await intentRequest<MyWorkSummaryResponse>({
    intent: 'my.work.summary', params: { ...query, product_workspace: 'approvals' },
  });
  const result = data.product_workspace as ApprovalWorkspace | undefined;
  if (result?.version !== 'approval-workspace-v1' || !result.presentation?.title
    || !Number.isSafeInteger(result.total) || (!query.count_only && (!result.page_size || !result.facets
      || !result.sections.some(section => section.key === result.section)))) {
    throw contractGapError({ kind: 'contract_defect', missing: 'product_workspace.approvals',
      requiredDeclarationLayer: 'P1: my.work.summary' }, '审批工作台声明不完整');
  }
  return result;
}

export type ApprovalEntry = { title: string; route: string; count?: number };
