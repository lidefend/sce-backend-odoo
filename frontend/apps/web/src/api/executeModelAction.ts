import { currentContextEpoch, isCurrentContextEpoch } from '../app/contextEpoch';
import { contractActionConfirmationPrompt, readActionPromptDeclaration } from '../app/contract/actionPrompt';
import { contractGapError } from '../app/contract/contractGap';
import {
  assertNativeRecordActionEntry, executeNativeRecordAction, missingRecordActionParams, nativeRecordActionRefresh,
  resolveNativeRecordAction, type NativeRecordActionEntry, type NativeRecordActionReference,
} from '../app/contract/nativeRecordAction';
import { loadModelContractV2 } from '../app/contracts/v2/client';

type Dict = Record<string, unknown>;

export async function prepareModelAction(input: NativeRecordActionReference & {
  context?: Dict;
  meta?: NativeRecordActionEntry;
}, ownsOperation: () => boolean = () => true) {
  const epoch = currentContextEpoch();
  const owns = () => ownsOperation() && isCurrentContextEpoch(epoch);
  if (!owns()) return;
  const meta = input.meta || {};
  assertNativeRecordActionEntry(meta);
  const scopedOrigin = Boolean(meta.work_item_origin || meta.relation_origin);
  const sceneKey = String(meta.scene_key || '').trim();
  const entryGap = () => contractGapError({
    kind: 'contract_defect', missing: 'sceneEnvelope.nativeTarget', requiredDeclarationLayer: 'P0: record action entry',
  }, '当前动作缺少匹配的已生效场景入口');
  if (!scopedOrigin && !sceneKey) throw entryGap();
  const { snapshot } = await loadModelContractV2(input.model, {
    recordId: input.recordId, viewType: 'form', renderProfile: 'readonly',
    ...(scopedOrigin ? {} : {
      actionId: Number(meta.action_id || 0) || undefined,
      menuId: Number(meta.menu_id || 0) || undefined,
      sceneKey,
    }),
    workItemOrigin: meta.work_item_origin,
    context: input.context,
  });
  if (!owns()) return;
  if (!scopedOrigin) {
    const scene = snapshot.sceneEnvelope;
    if (scene?.identity.key !== sceneKey || scene.nativeTarget.actionId !== Number(meta.action_id)
      || (meta.menu_id && scene.nativeTarget.menuId !== Number(meta.menu_id))) throw entryGap();
  }
  const rule = resolveNativeRecordAction(snapshot, input);
  const prompt = { ...readActionPromptDeclaration({ ...rule }), label: rule.label };
  const confirmation = contractActionConfirmationPrompt(prompt);
  let sent = false;
  return {
    confirmation,
    prompt,
    refreshPolicy: nativeRecordActionRefresh(rule),
    async execute<T>(params: Dict): Promise<{ value: T | undefined } | undefined> {
      if (sent || !owns()) return;
      const missing = missingRecordActionParams(prompt, params);
      if (missing.length) throw contractGapError({
        kind: 'contract_defect', missing: 'action.required_params', requiredDeclarationLayer: 'P0: record action input',
      }, '当前动作缺少已声明的必填参数');
      sent = true;
      return { value: await executeNativeRecordAction<T>({ reference: input, rule, params, context: input.context, meta }) };
    },
  };
}
