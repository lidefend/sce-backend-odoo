import { resolveActionConfirmationMessage } from '../../../../../packages/schema/src/actionConfirmationWire';
import { parseMaybeJsonRecord } from '../contractRuntime';
import { contractGapError } from './contractGap';

export type ActionSafetyDeclaration = {
  classification: 'safe' | 'danger';
  requiresConfirm: boolean;
  confirmMessage: string;
  reasonCode: string;
};

export type ReasonPresentation = {
  optional?: boolean;
  title: string;
  label: string;
  help: string;
  submitLabel: string;
  cancelLabel: string;
};

export type ActionPromptDeclaration = {
  label?: string;
  hint?: string;
  confirmationMessage?: string;
  requiresConfirmation?: boolean;
  actionSafety?: ActionSafetyDeclaration;
  requiredParams?: string[];
  requiresReason?: boolean;
  optionalReason?: boolean;
  reasonPresentation?: ReasonPresentation;
};

export function readActionPromptDeclaration(row: Record<string, unknown>): ActionPromptDeclaration {
  const presentation = parseMaybeJsonRecord(row.presentation);
  const reason = parseMaybeJsonRecord(presentation.reason_input || presentation.reasonInput);
  return {
    confirmationMessage: String(presentation.warning_message || row.warning_message || '').trim(),
    requiresConfirmation: presentation.requires_confirmation === true,
    actionSafety: normalizeActionSafety(row.actionSafety ?? row.action_safety),
    requiredParams: [...new Set([
      ...normalizeRequiredParams(row.required_params),
      ...normalizeRequiredParams(row.requiredParams),
    ])],
    requiresReason: row.requires_reason === true || row.requiresReason === true
      || presentation.requires_reason === true || presentation.requiresReason === true,
    optionalReason: presentation.requires_reason === false && typeof reason.label === 'string'
      && Boolean(reason.label.trim()),
    reasonPresentation: {
      title: String(reason.title || '').trim(),
      label: String(reason.label || '').trim(),
      help: String(reason.help || '').trim(),
      submitLabel: String(reason.submit_label || reason.submitLabel || '').trim(),
      cancelLabel: String(reason.cancel_label || reason.cancelLabel || '').trim(),
    },
  };
}

export function normalizeActionSafety(value: unknown): ActionSafetyDeclaration | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  const classificationRaw = String(row.classification || '').trim().toLowerCase();
  const classification = classificationRaw === 'danger' ? 'danger' : classificationRaw === 'safe' ? 'safe' : '';
  if (!classification) return undefined;
  return {
    classification,
    requiresConfirm: row.requiresConfirm === true || row.requires_confirm === true,
    confirmMessage: String(row.confirmMessage || row.confirm_message || '').trim(),
    reasonCode: String(row.reasonCode || row.reason_code || '').trim(),
  };
}

export function contractActionConfirmationPrompt(action: ActionPromptDeclaration): {
  actionLabel: string;
  message: string;
} | null {
  const message = resolveActionConfirmationMessage({
    advisoryRequired: action.requiresConfirmation === true,
    advisoryMessage: String(action.confirmationMessage ?? action.hint ?? ''),
    safetyRequired: action.actionSafety?.requiresConfirm === true,
    safetyMessage: action.actionSafety?.confirmMessage ?? '',
    safetyFallback: '该操作执行后将立即生效，请确认是否继续。',
  });
  if (message === undefined) throw contractGapError({
    kind: 'contract_defect', missing: 'action.presentation.warning_message',
    requiredDeclarationLayer: 'P0/P1: action confirmation declaration',
  }, 'Action confirmation requires a declared non-empty message');
  return message === null ? null : { actionLabel: String(action.label || '操作'), message };
}

export function normalizeRequiredParams(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => String(item || '').trim())
    .filter(Boolean);
}

export async function collectActionParams(
  action: ActionPromptDeclaration,
  onFailure: (reason: 'missing_reason' | 'missing_contract' | 'unsupported_params') => void,
  requestReason?: (presentation: ReasonPresentation) => Promise<string | null>,
): Promise<Record<string, unknown> | null> {
  const required = action.requiredParams ?? [];
  if (required.some(item => item !== 'reason')) {
    onFailure('unsupported_params');
    return null;
  }
  const mandatory = action.requiresReason || required.includes('reason');
  if (!mandatory && !action.optionalReason) return {};
  const presentation = action.reasonPresentation;
  if (!requestReason || !presentation || !presentation.title || !presentation.label || !presentation.help
    || !presentation.submitLabel || !presentation.cancelLabel) {
    onFailure('missing_contract');
    return null;
  }
  const requestedReason = await requestReason(mandatory ? presentation : { ...presentation, optional: true });
  if (requestedReason === null) return null;
  if (requestedReason === null) return null;
  const reason = String(requestedReason).trim();
  if (reason) return { reason };
  if (!mandatory) return {};
  onFailure('missing_reason');
  return null;
}
