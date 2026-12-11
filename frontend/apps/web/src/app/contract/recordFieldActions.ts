import type { InjectionKey } from 'vue';
import type { ExecuteButtonRequest } from '@sc/schema';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import { currentContextEpoch, isCurrentContextEpoch } from '../contextEpoch';
import type { ContractV2Snapshot } from '../contracts/v2/types';
import type { ProjectionRefreshPolicy } from '../sceneActionProtocol';
import { assertNativeRecordActionEntry, executeNativeRecordAction, missingRecordActionParams, nativeRecordActionRefresh, resolveNativeRecordAction } from './nativeRecordAction';
import {
  collectActionParams,
  contractActionConfirmationPrompt,
  readActionPromptDeclaration,
  type ReasonPresentation,
} from './actionPrompt';

type Dict = Record<string, unknown>;

type FieldActionReference = {
  model: string;
  field: string;
  method: string;
};

type FieldActionContext = {
  snapshot: ContractV2Snapshot;
  recordId: number;
  context?: Dict;
  meta: NonNullable<ExecuteButtonRequest['meta']>;
};

export const recordFieldActions: InjectionKey<ReturnType<typeof createRecordFieldActions>> = Symbol('recordFieldActions');

function resolveFieldAction(context: FieldActionContext | null, reference: FieldActionReference) {
  if (!context) throw new Error('当前页面缺少已保存记录的动作契约');
  assertNativeRecordActionEntry(context.meta);
  const nativeReference = { ...reference, recordId: context.recordId, sourceWidgetId: `field.${reference.field}` };
  const rule = resolveNativeRecordAction(context.snapshot, nativeReference);
  return { rule, context, nativeReference };
}

function scopeKey(context: FieldActionContext) {
  return JSON.stringify(canonicalIntentRequestValue({
    recordId: context.recordId, model: context.snapshot.pageInfo.model,
    context: context.context, meta: context.meta,
  }));
}

type FieldActionInvocation = {
  owns: () => boolean;
  promptOwner: object;
  refreshAfterSuccess?: boolean;
};

export function createRecordFieldActions(options: {
  getContext: () => FieldActionContext | null;
  identity: () => string;
  confirm: (prompt: { actionLabel: string; message: string }, token: object) => Promise<boolean>;
  requestReason: (presentation: ReasonPresentation, token: object) => Promise<string | null>;
  dismissConfirmation?: (token: object) => void;
  dismissReason?: (token: object) => void;
  refresh: (policy: ProjectionRefreshPolicy | undefined, ownsOperation: () => boolean) => Promise<void>;
}) {
  let pendingPrompt: { owner: object; token: object; dismiss?: (token: object) => void } | undefined;

  async function withPrompt<T>(
    owner: object, openDialog: (token: object) => Promise<T>, cancelled: T, dismiss?: (token: object) => void,
  ): Promise<T> {
    if (pendingPrompt) return cancelled;
    const lease = { owner, token: {}, dismiss };
    pendingPrompt = lease;
    try {
      const result = await openDialog(lease.token);
      return pendingPrompt === lease ? result : cancelled;
    } finally {
      if (pendingPrompt === lease) pendingPrompt = undefined;
    }
  }

  function cancelPrompt(owner: object) {
    const lease = pendingPrompt;
    if (lease?.owner !== owner) return;
    pendingPrompt = undefined;
    lease.dismiss?.(lease.token);
  }

  function disabledReason(reference: FieldActionReference): string {
    try {
      resolveFieldAction(options.getContext(), reference);
      return '';
    } catch (error) {
      return error instanceof Error ? error.message : '当前契约未授予此操作';
    }
  }

  async function run<T>(
    reference: FieldActionReference, params: Dict, invocation: FieldActionInvocation,
  ): Promise<{ value: T; refreshFailed: boolean } | undefined> {
    const surface = options.identity();
    const epoch = currentContextEpoch();
    const ownsSurface = () => Boolean(surface) && invocation.owns() && isCurrentContextEpoch(epoch)
      && options.identity() === surface;
    if (!ownsSurface()) return;
    const { rule, context, nativeReference } = resolveFieldAction(options.getContext(), reference);
    const scope = scopeKey(context);
    const ownsContext = (current: FieldActionContext | null) => current !== null && scopeKey(current) === scope;
    const declaredRule = JSON.stringify(canonicalIntentRequestValue(rule));
    const requestRule = JSON.parse(declaredRule) as typeof rule;
    const request = JSON.parse(JSON.stringify({ params, meta: context.meta, context: context.context })) as {
      params: Dict; meta: FieldActionContext['meta']; context?: Dict;
    };

    const canProceed = () => {
      if (!ownsSurface()) return false;
      const current = options.getContext();
      if (!ownsContext(current) || current?.snapshot !== context.snapshot) return false;
      const liveRule = resolveFieldAction(current, reference).rule;
      if (JSON.stringify(canonicalIntentRequestValue(liveRule)) !== declaredRule) {
        throw new Error('动作契约已更新，请核对后重试。');
      }
      return true;
    };

    const prompt = { ...readActionPromptDeclaration({ ...requestRule }), label: requestRule.label };
    const confirmation = contractActionConfirmationPrompt(prompt);
    if (confirmation) {
      const confirmed = await withPrompt(
        invocation.promptOwner, (token) => options.confirm(confirmation, token), false, options.dismissConfirmation,
      );
      if (!confirmed || !canProceed()) return;
    }
    const requiredParams = missingRecordActionParams(prompt, request.params);
    const supplied = requiredParams.length ? await collectActionParams({ ...prompt, requiredParams }, (failure) => {
      throw new Error(failure === 'unsupported_params'
        ? '当前动作缺少已声明的必填参数'
        : failure === 'missing_contract' ? '当前动作缺少原因输入声明' : '请填写操作原因');
    }, (presentation) => withPrompt(
      invocation.promptOwner, (token) => options.requestReason(presentation, token), null, options.dismissReason,
    )) : {};
    if (supplied === null || (requiredParams.length && !canProceed())) return;

    const refreshPolicy = invocation.refreshAfterSuccess ? nativeRecordActionRefresh(requestRule) : undefined;
    const ownsReceipt = () => ownsSurface() && ownsContext(options.getContext());
    let value: T;
    try {
      value = await executeNativeRecordAction<T>({
        reference: nativeReference, rule: requestRule, params: { ...request.params, ...supplied }, context: request.context, meta: request.meta,
      });
    } catch (error) {
      if (!ownsReceipt()) return;
      throw error;
    }
    if (!ownsReceipt()) return;
    let refreshFailed = false;
    if (refreshPolicy?.on_success.length) {
      // The declared scene refresh can temporarily clear the current contract.
      const ownsRefresh = () => {
        if (!ownsSurface()) return false;
        const current = options.getContext();
        return current === null || ownsContext(current);
      };
      try {
        await options.refresh(refreshPolicy, ownsRefresh);
      } catch {
        refreshFailed = true;
      }
      if (!ownsRefresh()) return;
    }
    return { value, refreshFailed };
  }
  return { identity: options.identity, cancelPrompt, disabledReason, run };
}
