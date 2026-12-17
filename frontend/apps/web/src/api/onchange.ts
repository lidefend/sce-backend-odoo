import { intentRequest, intentRequestRaw } from './intents';
import type { FeedbackDescribeRequest, FeedbackEvaluateRequest } from '../app/contracts/onchangeFeedbackEvaluation';

export type OnchangeWarning = {
  title?: string;
  message?: string;
  reason_code?: string;
  type?: 'dialog' | 'notification';
};

export type OnchangeLinePatch = {
  field: string;
  row_key?: string;
  row_id?: number;
  patch?: Record<string, unknown>;
  modifiers_patch?: Record<string, Record<string, unknown>>;
  warnings?: OnchangeWarning[];
  row_state?: 'create' | 'update' | 'remove' | 'keep' | string;
  command_hint?: number[];
  domain?: unknown[];
};

export type OnchangeResponse = {
  schema_version?: string;
  patch?: Record<string, unknown>;
  modifiers_patch?: Record<string, Record<string, unknown>>;
  line_patches?: OnchangeLinePatch[];
  warnings?: OnchangeWarning[];
  applied_fields?: string[];
  feedback_evaluation?: unknown;
  unified_page_patch_v2?: unknown;
};

export async function triggerOnchange(params: {
  model: string;
  res_id?: number | null;
  view_id?: unknown;
  values: Record<string, unknown>;
  changed_fields: string[];
  context?: Record<string, unknown>;
  child_initialization?: { field: string; fields: string[]; values: Record<string, unknown> };
  child_onchange?: { field: string; fields: string[]; values: Record<string, unknown>; changed_fields: string[]; record_id: number };
  feedback_evaluation?: FeedbackDescribeRequest | FeedbackEvaluateRequest;
  client_contract_capabilities?: string[];
  includeV2Patch?: boolean;
}) {
  const request = {
    intent: 'api.onchange',
    params: {
      model: params.model,
      res_id: params.res_id || undefined,
      view_id: params.view_id,
      values: params.values,
      changed_fields: params.changed_fields,
      context: params.context || {},
      ...(params.includeV2Patch ? { include_v2_patch: true } : {}),
      ...(params.child_initialization ? { child_initialization: params.child_initialization } : {}),
      ...(params.child_onchange ? { child_onchange: params.child_onchange } : {}),
      ...(params.feedback_evaluation ? { feedback_evaluation: params.feedback_evaluation } : {}),
      ...(params.client_contract_capabilities
        ? { client_contract_capabilities: params.client_contract_capabilities }
        : {}),
    },
  };
  if (!params.includeV2Patch) return intentRequest<OnchangeResponse>(request);
  const { data, rawBody } = await intentRequestRaw<OnchangeResponse>(request);
  return {
    ...data,
    unified_page_patch_v2: (rawBody as OnchangeResponse | undefined)?.unified_page_patch_v2
      ?? data.unified_page_patch_v2,
  };
}
