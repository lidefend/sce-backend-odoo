import type { PageBreadcrumb, PageIdentityInput } from './pageIdentity';
import { productIdentityText } from './pageIdentity';
export { resolveRoutePageIdentity } from './pageIdentityRoute';

type BusinessMetadata = Record<string, unknown> | null | undefined;

function actionName(action: BusinessMetadata): string {
  return String(action?.ui_title || action?.scene_title || action?.menu_title || action?.name || '').trim();
}

function formPrimaryFields(contract: BusinessMetadata): unknown[] {
  const dataContract = contract?.dataContract as Record<string, unknown> | undefined;
  const dataMeta = dataContract?.dataMeta as Record<string, unknown> | undefined;
  const identity = dataMeta?.recordIdentity as { source?: string; titleField?: string } | undefined;
  if (identity?.source === 'native_model_rec_name') return [identity.titleField].filter(Boolean);
  const views = contract?.views && typeof contract.views === 'object' ? contract.views as Record<string, unknown> : {};
  const form = views.form && typeof views.form === 'object' ? views.form as Record<string, unknown> : {};
  const profile = form.profile && typeof form.profile === 'object' ? form.profile as Record<string, unknown> : {};
  const primaryFields = Array.isArray(profile.primary_fields) ? profile.primary_fields : [];
  return [profile.title_field, ...primaryFields].filter(Boolean);
}

function primaryRecordName(contract: BusinessMetadata, formData: Record<string, unknown>): string {
  const fieldNames = formPrimaryFields(contract);
  for (const fieldName of Array.from(new Set(fieldNames))) {
    const normalizedFieldName = String(fieldName || '').trim();
    if (!normalizedFieldName || normalizedFieldName === 'display_name') continue;
    const value = formData[normalizedFieldName];
    if (Array.isArray(value)) {
      const relationLabel = String(value.length > 1 ? value[1] : value[0] || '').trim();
      if (relationLabel) return relationLabel;
      continue;
    }
    if (value === false || value === null || value === undefined || typeof value === 'object') continue;
    const label = String(value).replace(/\s+/g, ' ').trim();
    if (label) return label;
  }
  return '';
}

export function buildContractFormPageIdentity(input: {
  action: BusinessMetadata;
  authoritativeActionName?: unknown;
  declaredFormTitle?: unknown;
  breadcrumbs?: PageBreadcrumb[];
  contract: BusinessMetadata;
  formData: Record<string, unknown>;
  recordData?: Record<string, unknown>;
  isCreate: boolean;
  isEdit: boolean;
  menuName?: unknown;
  modelName?: unknown;
  recordMissing: boolean;
  renderError: boolean;
  status: string;
}): PageIdentityInput {
  const head = input.contract?.head && typeof input.contract.head === 'object'
    ? input.contract.head as Record<string, unknown>
    : {};
  const modelLabel = head.model_label || input.action?.model_label;
  const businessName = head.title || actionName(input.action);
  const identityName = input.isCreate
    ? input.authoritativeActionName || modelLabel || businessName
    : businessName;
  // A create form opened from a button can have a declared navigation title
  // without a published menu or model label. Use that title as written.
  const formTitle = input.isCreate && !productIdentityText(identityName) && !productIdentityText(input.menuName)
    ? productIdentityText(input.declaredFormTitle)
    : '';
  // Identity may be absent from body controls but present in the authorized
  // record snapshot. Keep it out of the writable draft; current edits win.
  const identityRecord = input.isCreate ? input.formData : { ...input.recordData, ...input.formData };
  const recordName = primaryRecordName(input.contract, identityRecord);
  return {
    kind: formTitle ? 'page' : input.isCreate ? 'create' : input.isEdit ? 'edit' : 'detail',
    actionName: formTitle || identityName,
    menuName: input.menuName,
    modelName: input.modelName,
    modelLabel,
    record: identityRecord,
    recordDisplayName: recordName,
    primaryFieldNames: formPrimaryFields(input.contract),
    subtitle: recordName ? businessName || input.menuName : '',
    breadcrumbs: input.breadcrumbs,
    state: input.recordMissing ? 'not-found' : input.status === 'loading' ? 'loading' : input.status === 'error' || input.renderError ? 'error' : '',
  };
}

export function buildRecordPageIdentity(input: {
  action: BusinessMetadata;
  breadcrumbs?: PageBreadcrumb[];
  menuName?: unknown;
  modelName?: unknown;
  record: Record<string, unknown> | null;
  recordDisplayName?: unknown;
  status: string;
}): PageIdentityInput {
  return {
    kind: input.status === 'editing' || input.status === 'saving' ? 'edit' : 'detail',
    actionName: actionName(input.action),
    menuName: input.menuName,
    modelName: input.modelName,
    modelLabel: input.action?.model_label,
    record: input.record,
    recordDisplayName: input.recordDisplayName,
    subtitle: input.status === 'editing' ? '正在编辑' : actionName(input.action),
    breadcrumbs: input.breadcrumbs,
    state: input.status === 'loading' || input.status === 'idle' ? 'loading' : input.status === 'empty' ? 'not-found' : input.status === 'error' ? 'error' : '',
  };
}

export function buildActionPageIdentity(input: {
  action: BusinessMetadata;
  actionContractTitle?: unknown;
  breadcrumbs?: PageBreadcrumb[];
  menuName?: unknown;
  modelName?: unknown;
  sceneLabel?: unknown;
  status: string;
  subtitle?: unknown;
}): PageIdentityInput {
  return {
    kind: 'list',
    actionName: [
      input.actionContractTitle,
      input.sceneLabel,
      actionName(input.action),
    ].map(productIdentityText).find(Boolean) || '',
    menuName: input.menuName,
    modelName: input.modelName,
    modelLabel: input.action?.model_label,
    subtitle: input.subtitle,
    breadcrumbs: input.breadcrumbs,
    state: input.status === 'ok' ? '' : input.status === 'empty' ? 'empty' : input.status === 'error' ? 'error' : 'loading',
  };
}
