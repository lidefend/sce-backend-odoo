import type { InjectionKey } from 'vue';
import type { ExecuteButtonRequest } from '@sc/schema';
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

export function createRecordFieldActions(options: {
  getContext: () => FieldActionContext | null;
  identity: () => string;
  confirm: (prompt: { actionLabel: string; message: string }) => Promise<boolean>;
  requestReason: (presentation: ReasonPresentation) => Promise<string | null>;
  dismissConfirmation?: () => void;
  dismissReason?: () => void;
  refresh: (policy: ProjectionRefreshPolicy | undefined, ownsOperation: () => boolean) => Promise<void>;
}) {
  let pendingPrompt: { dismiss?: () => void } | undefined;
  async function withPrompt<T>(openDialog: () => Promise<T>, dismiss?: () => void): Promise<T> {
    const promptOwner = { dismiss };
    pendingPrompt = promptOwner;
    try {
      return await openDialog();
    } finally {
      if (pendingPrompt === promptOwner) pendingPrompt = undefined;
    }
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
    reference: FieldActionReference,
    params: Dict,
    ownsOperation: () => boolean,
    refreshAfterSuccess = false,
  ): Promise<{ value: T; refreshFailed: boolean } | undefined> {
    if (!ownsOperation()) return;
    const { rule, context, nativeReference } = resolveFieldAction(options.getContext(), reference);
    const stillAuthorized = () => ownsOperation()
      && options.getContext()?.snapshot === context.snapshot;
    const prompt = { ...readActionPromptDeclaration({ ...rule }), label: rule.label };
    const confirmation = contractActionConfirmationPrompt(prompt);
    if (confirmation && !await withPrompt(() => options.confirm(confirmation), options.dismissConfirmation)) return;
    if (!stillAuthorized()) return;
    const supplied = await collectActionParams({
      ...prompt,
      requiredParams: missingRecordActionParams(prompt, params),
    }, (failure) => {
      throw new Error(failure === 'unsupported_params'
        ? '当前动作缺少已声明的必填参数'
        : failure === 'missing_contract' ? '当前动作缺少原因输入声明' : '请填写操作原因');
    }, (presentation) => withPrompt(() => options.requestReason(presentation), options.dismissReason));
    if (supplied === null || !stillAuthorized()) return;

    const value = await executeNativeRecordAction<T>({
      reference: nativeReference, rule, params: { ...params, ...supplied }, context: context.context, meta: context.meta,
    });
    if (!ownsOperation()) return;
    let refreshFailed = false;
    if (refreshAfterSuccess) {
      try {
        await options.refresh(nativeRecordActionRefresh(rule), ownsOperation);
      } catch {
        refreshFailed = true;
      }
    }
    return { value, refreshFailed };
  }
  return { identity: options.identity, cancelPrompt: () => pendingPrompt?.dismiss?.(), disabledReason, run };
}
