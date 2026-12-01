import { dictOrEmpty } from './recordUtils';
import {
  activityFieldLabel,
  labelFromMap,
  nativeChatterActionLabel,
  normalizeLabelMap,
} from './uiLabels';
import type {
  ContractV2CollaborationTimelineIntent,
  ContractV2CollaborationTimelineScope,
} from '../../app/contracts/v2/types';
import type { NativeChatterAction } from './types';
import {
  resolveNativeCollaborationEventsContract,
  type NativeCollaborationEventsContract,
} from './collaborationRealtime';

export { resolveNativeCollaborationEventsContract };
export type { NativeCollaborationEventsContract };

export function resolveRuntimeCollaborationContract(
  v2RuntimeContract: unknown,
  legacyRuntimeContract: unknown,
) {
  const fromV2Store = dictOrEmpty(v2RuntimeContract);
  const fromLegacy = dictOrEmpty(legacyRuntimeContract);
  return dictOrEmpty(Object.keys(fromV2Store).length ? fromV2Store.collaboration : fromLegacy.collaboration);
}

export function resolveNativeChatterContract(runtimeCollaborationContract: unknown) {
  return dictOrEmpty(dictOrEmpty(runtimeCollaborationContract).chatter);
}

export function resolveNativeAttachmentContract(runtimeCollaborationContract: unknown) {
  return dictOrEmpty(dictOrEmpty(runtimeCollaborationContract).attachments);
}

export type NativeTimelineContract = {
  enabled: true;
  intent: ContractV2CollaborationTimelineIntent;
  includeAudit: boolean;
  pageSize: number;
  scopes: ContractV2CollaborationTimelineScope[];
  defaultScope: ContractV2CollaborationTimelineScope;
};

export function resolveNativeTimelineContract(
  runtimeCollaborationContract: unknown,
): NativeTimelineContract | null {
  const raw = dictOrEmpty(dictOrEmpty(runtimeCollaborationContract).timeline);
  const intent = raw.intent;
  const pageSize = raw.page_size;
  const rawScopes = raw.scopes;
  const defaultScope = raw.default_scope;
  const allowedScopes = new Set(['activity', 'todo', 'attachments', 'audit']);
  if (
    raw.enabled !== true
    || typeof intent !== 'string'
    || intent.trim() !== 'chatter.timeline'
    || typeof raw.include_audit !== 'boolean'
    || typeof pageSize !== 'number'
    || !Number.isInteger(pageSize)
    || pageSize < 1
    || pageSize > 120
    || !Array.isArray(rawScopes)
    || rawScopes.length === 0
    || rawScopes.some((scope) => typeof scope !== 'string' || !allowedScopes.has(scope))
    || new Set(rawScopes).size !== rawScopes.length
    || typeof defaultScope !== 'string'
    || !rawScopes.includes(defaultScope)
  ) return null;
  const declaredIntent = intent as ContractV2CollaborationTimelineIntent;
  const declaredDefaultScope = defaultScope as ContractV2CollaborationTimelineScope;
  return {
    enabled: true,
    intent: declaredIntent,
    includeAudit: raw.include_audit,
    pageSize,
    scopes: rawScopes as ContractV2CollaborationTimelineScope[],
    defaultScope: declaredDefaultScope,
  };
}

export type NativeFollowerContract = {
  enabled: true;
  label: string;
  listIntent: string;
  updateIntent: string;
  actions: {
    follow: { label: string; enabled: boolean };
    unfollow: { label: string; enabled: boolean };
  };
};

export function resolveNativeFollowerContract(runtimeCollaborationContract: unknown): NativeFollowerContract | null {
  const raw = dictOrEmpty(dictOrEmpty(runtimeCollaborationContract).followers);
  if (raw.enabled !== true) return null;
  const actions = dictOrEmpty(raw.actions);
  const follow = dictOrEmpty(actions.follow);
  const unfollow = dictOrEmpty(actions.unfollow);
  const listIntent = String(raw.list_intent || '').trim();
  const updateIntent = String(raw.update_intent || '').trim();
  if (listIntent !== 'chatter.followers.list' || updateIntent !== 'chatter.followers.update') return null;
  return {
    enabled: true,
    label: String(raw.label || '关注者').trim() || '关注者',
    listIntent,
    updateIntent,
    actions: {
      follow: { label: String(follow.label || '关注').trim() || '关注', enabled: follow.enabled === true },
      unfollow: { label: String(unfollow.label || '取消关注').trim() || '取消关注', enabled: unfollow.enabled === true },
    },
  };
}

export function resolveNativeCollaborationUserSearchIntent(
  runtimeCollaborationContract: unknown,
): 'collaboration.users.search' | null {
  const intent = String(dictOrEmpty(runtimeCollaborationContract).user_search_intent || '').trim();
  return intent === 'collaboration.users.search' ? intent : null;
}

export function nativeChatterActionsFromContract(
  chatter: Record<string, unknown>,
  context: { recordId: number; model: string },
): NativeChatterAction[] {
  if (!chatter || chatter.enabled !== true) return [];
  const actions = Array.isArray(chatter.actions) ? chatter.actions as Array<Record<string, unknown>> : [];
  return actions
    .map((row) => {
      const key = String(row.key || row.label || '').trim();
      const intent = String(row.intent || row.kind || key).trim().toLowerCase();
      const payload = row.payload && typeof row.payload === 'object' && !Array.isArray(row.payload)
        ? row.payload as Record<string, unknown>
        : {};
      const mode = String(payload.mode || intent || key).trim().toLowerCase();
      const expectedExecuteIntent = mode === 'activity'
        ? 'chatter.activity.schedule'
        : mode === 'message' || mode === 'note'
          ? 'chatter.post'
          : '';
      return {
        key,
        label: nativeChatterActionLabel(mode, row),
        intent,
        mode,
        payload,
        enabled: Boolean(context.recordId)
          && Boolean(context.model)
          && Boolean(expectedExecuteIntent)
          && payload.execute_intent === expectedExecuteIntent,
        hint: intent,
      };
    })
    .filter((row) => row.key && row.label);
}

export function nativeAttachmentContractOrNull(raw: Record<string, unknown>) {
  if (!raw || raw.enabled !== true) return null;
  return raw;
}

export function nativeAttachmentLabelsFromContract(raw: Record<string, unknown> | null | undefined) {
  return normalizeLabelMap(raw?.ui_labels);
}

export function nativeAttachmentLabel(labels: Record<string, string>, key: string, fallback: string) {
  return labelFromMap(labels, key, fallback);
}

export function nativeAttachmentMaxBytes(raw: Record<string, unknown> | null | undefined) {
  const upload = raw?.upload;
  const value = upload && typeof upload === 'object' && !Array.isArray(upload)
    ? Number((upload as Record<string, unknown>).max_bytes || 0)
    : 0;
  return Number.isFinite(value) && value > 0 ? value : 0;
}

export function nativeAttachmentAcceptedTypes(raw: Record<string, unknown> | null | undefined): string[] | null {
  const upload = raw?.upload;
  if (!upload || typeof upload !== 'object' || Array.isArray(upload)) return null;
  const values = (upload as Record<string, unknown>).accepted_types;
  if (!Array.isArray(values)) return null;
  const normalized = values
    .filter((value): value is string => typeof value === 'string')
    .map((value) => value.trim().toLowerCase())
    .filter(Boolean);
  if (normalized.length !== values.length) return null;
  return Array.from(new Set(normalized));
}

export function nativeAttachmentMimetypeAllowed(mimetype: string, acceptedTypes: string[]) {
  const raw = String(mimetype || '');
  const parameterIndex = raw.indexOf(';');
  const candidate = (parameterIndex >= 0 ? raw.slice(0, parameterIndex) : raw).trim().toLowerCase();
  if (!acceptedTypes.length) return true;
  return acceptedTypes.some((rule) => (
    rule === candidate
    || (rule.endsWith('/*') && candidate.startsWith(rule.slice(0, -1)))
  ));
}

export function nativeAttachmentUploadEnabled(raw: Record<string, unknown> | null | undefined) {
  const upload = raw?.upload;
  return Boolean(
    upload
    && typeof upload === 'object'
    && !Array.isArray(upload)
    && (upload as Record<string, unknown>).enabled === true
    && (upload as Record<string, unknown>).intent === 'file.upload'
    && nativeAttachmentMaxBytes(raw) > 0
    && nativeAttachmentAcceptedTypes(raw) !== null,
  );
}

export function nativeActivityFieldLabel(
  action: NativeChatterAction | null | undefined,
  name: string,
  fallback: string,
) {
  return activityFieldLabel(action?.payload, name, fallback);
}

/**
 * Read the create-flow declaration the contract carries under
 * `runtimeContract.governance.form_governance`.  A page whose create step is not
 * an ordinary draft (for example a transient dispatch workspace) declares its own
 * primary-action label and its dispatch create-flow mode there, so the renderer
 * does not have to hard-code product semantics per model.
 */
export function resolveDeclaredFormGovernance(v2RuntimeContract: unknown) {
  const governance = dictOrEmpty(dictOrEmpty(v2RuntimeContract).governance);
  return dictOrEmpty(governance.form_governance);
}

/**
 * A declared create flow that dispatches to a formal document instead of keeping
 * a draft only owns the handling context: the row is recycled and the fact lives
 * in the document the carrier opens.  Its declared label therefore keeps applying
 * after the context row is written, and the entry renders no collaboration of its
 * own - the collaboration belongs to the formal document.
 */
export function isDispatchContextGovernance(formGovernance: unknown) {
  return String(dictOrEmpty(formGovernance).create_flow_mode || '').trim() === 'transient_dispatch';
}

export function nativeCollaborationUnavailableMessage(params: {
  recordId: number;
  model: string;
  renderProfile: string;
  hasAttachments: boolean;
  saveLabel: string;
  authorityDenied?: boolean;
}) {
  if (params.authorityDenied) return '当前记录不在所选业务范围内，暂不显示协作日志。';
  if (params.recordId && params.model) return '';
  if (params.renderProfile === 'create') {
    const submitText = `${params.saveLabel}或提交`;
    return params.hasAttachments
      ? `${submitText}生成单据后，可记录沟通、记录备注和安排计划；附件会随${submitText}一起上传。`
      : `${submitText}生成单据后，可记录沟通、记录备注和安排计划。`;
  }
  return '当前记录尚未加载完成，暂不能写入协作日志。';
}

export function activeChatterSubmitLabel(mode: string, activityLabel: string) {
  if (mode === 'activity') return String(activityLabel || '').trim() || '安排计划';
  if (mode === 'note') return '记录备注';
  return '记录沟通';
}

export function activeChatterPostingLabel(mode: string) {
  return mode === 'activity' ? '安排中...' : '发布中...';
}

export function activeChatterPlaceholder(mode: string) {
  return mode === 'note' ? '输入备注内容' : '输入沟通内容';
}
