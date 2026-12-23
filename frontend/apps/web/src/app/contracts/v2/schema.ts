import { projectNodeComponents } from '../../presentation/nodeComponentPresentation';
import { parseAnalysisGroupBy, validMetadata } from '../analysisFieldMetadata';
import {
  NODE_SEMANTICS,
  SEMANTIC_FIELD_TYPES,
  NATIVE_WIDGET_REGISTRY,
} from '../../presentation/semantic_registry.generated';
import { normalizeActionSemantics } from '@sc/schema';
import type {
  ContractV2ActionContract,
  ContractV2ActionRule,
  ContractV2ActionSelection,
  ContractV2AnalysisProfile,
  ContractV2AnalysisSourceAuthority,
  ContractV2ActivityNode,
  ContractV2ActivityNodeOccurrence,
  ContractV2ActivityProfile,
  ContractV2ActivitySourceAuthority,
  ContractV2Auth,
  ContractV2ButtonStatus,
  ContractV2AdaptMode,
  ContractV2ClientType,
  ContractV2Container,
  ContractV2CalendarProfile,
  ContractV2ContainerStatus,
  ContractV2ContainerZone,
  ContractV2DataContract,
  ContractV2DataMeta,
  ContractV2Dictionary,
  ContractV2DeliveryProfile,
  ContractV2DispatchMode,
  ContractV2FieldGroups,
  ContractV2FieldDescriptor,
  ContractV2FieldOwnership,
  ContractV2FormStructureConfiguredSection,
  ContractV2FormStructureContract,
  ContractV2FormStructureAuthority,
  ContractV2FormStructureSource,
  ContractV2FormStructureGovernanceContract,
  ContractV2FormStructureGovernanceSource,
  ContractV2FormStructureGroup,
  ContractV2FormStructureRole,
  ContractV2FormStructureRoleName,
  ContractV2FormStructureSlot,
  ContractV2FormStructureSourceAuthority,
  ContractV2FormStructureSurface,
  ContractV2FormStructureSurfaceAudit,
  ContractV2FormStructureSurfaceAuthorization,
  ContractV2GlobalStatus,
  ContractV2LayoutType,
  ContractV2LayoutContract,
  ContractV2Lifecycle,
  ContractV2ListColumnOccurrence,
  ContractV2ListProfile,
  ContractV2Meta,
  ContractV2NativeActionContract,
  ContractV2NativeActionReadinessAxis,
  ContractV2NativeActionView,
  ContractV2NativeActionViewType,
  ContractV2NativeWidgetProvenance,
  ContractV2NativeOccurrenceBehavior,
  ContractV2NativeOccurrenceIdentity,
  ContractV2NativeOccurrenceKind,
  ContractV2NoticeContract,
  ContractV2SubmissionReadinessNotice,
  ContractV2PageRenderMode,
  ContractV2PageComposition,
  ContractV2PageInfo,
  ContractV2CachePolicy,
  ContractV2CanonicalFormSemanticRole,
  ContractV2CollaborationAction,
  ContractV2CollaborationActionField,
  ContractV2CollaborationActionPayload,
  ContractV2CollaborationAttachments,
  ContractV2CollaborationChatter,
  ContractV2CollaborationChatterFeatures,
  ContractV2CollaborationContract,
  ContractV2CollaborationEvents,
  ContractV2CollaborationFileTransfer,
  ContractV2CollaborationFollowerAction,
  ContractV2CollaborationFollowers,
  ContractV2CollaborationSourceAuthority,
  ContractV2CollaborationTimeline,
  ContractV2PatchOperation,
  ContractV2PatchStrategy,
  ContractV2SelectorStatus,
  ContractV2Snapshot,
  ContractV2CreateInitialization,
  ContractV2SourceContext,
  ContractV2StatusContract,
  ContractV2RefreshMode,
  ContractV2RenderStrategy,
  ContractV2RuntimeContract,
  ContractV2SceneEnvelope,
  ContractV2TargetScope,
  ContractV2TriggerType,
  ContractV2VisibleFields,
  ContractV2ViewType,
  ContractV2Widget,
  ContractV2WidgetType,
  ContractV2WidgetStatus,
} from './types';
import { CONTRACT_V2_FORM_STRUCTURE_ROLES } from './formStructureRoles';
import {
  FieldDescriptorDecodeError,
  decodeContractV2FieldDescriptor,
} from './fieldDescriptor';
import {
  entryIntentImpliesWrite,
  normalizeRecordOpenIntent,
} from '../../runtime/recordEntryContract';

type DecodeIssue = {
  path: string;
  message: string;
};

export class ContractV2DecodeError extends Error {
  issues: DecodeIssue[];

  constructor(issues: DecodeIssue[]) {
    super(`invalid contract v2 snapshot: ${issues.map((issue) => `${issue.path} ${issue.message}`).join('; ')}`);
    this.name = 'ContractV2DecodeError';
    this.issues = issues;
  }
}

function isRecord(value: unknown): value is ContractV2Dictionary {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function asRecord(value: unknown): ContractV2Dictionary {
  return isRecord(value) ? value : {};
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function optionalBoolean(value: unknown): boolean | undefined {
  return typeof value === 'boolean' ? value : undefined;
}

function optionalBooleanField(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): boolean | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  if (typeof source[key] === 'boolean') return source[key] as boolean;
  issues.push({ path: `${path}.${key}`, message: 'must be a boolean' });
  return undefined;
}

function requiredBoolean(source: ContractV2Dictionary, key: string, path: string, issues: DecodeIssue[], fallback: boolean): boolean {
  const value = source[key];
  if (typeof value === 'boolean') return value;
  issues.push({ path: `${path}.${key}`, message: 'must be a boolean' });
  return fallback;
}

function requiredString(source: ContractV2Dictionary, key: string, path: string, issues: DecodeIssue[]): string {
  const value = asString(source[key]);
  if (!value) {
    issues.push({ path: `${path}.${key}`, message: 'is required' });
  }
  return value;
}

function requiredDisplayString(source: ContractV2Dictionary, key: string, path: string, issues: DecodeIssue[]): string {
  if (typeof source[key] !== 'string') {
    issues.push({ path: `${path}.${key}`, message: 'must be a string' });
    return '';
  }
  return asString(source[key]);
}

function optionalString(source: ContractV2Dictionary, key: string): string | undefined {
  return asString(source[key]) || undefined;
}

function optionalStringField(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): string | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  if (typeof source[key] === 'string') return source[key] as string;
  issues.push({ path: `${path}.${key}`, message: 'must be a string' });
  return undefined;
}

function optionalRecord(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): ContractV2Dictionary | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  if (isRecord(source[key])) return source[key] as ContractV2Dictionary;
  issues.push({ path: `${path}.${key}`, message: 'must be an object' });
  return undefined;
}

function optionalNullableRecord(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): ContractV2Dictionary | null | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  if (source[key] === null) return null;
  if (isRecord(source[key])) return source[key] as ContractV2Dictionary;
  issues.push({ path: `${path}.${key}`, message: 'must be an object or null' });
  return undefined;
}

function optionalRecordArray(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): ContractV2Dictionary[] | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  if (!Array.isArray(source[key])) {
    issues.push({ path: `${path}.${key}`, message: 'must be an array' });
    return undefined;
  }
  const decoded: ContractV2Dictionary[] = [];
  (source[key] as unknown[]).forEach((item, index) => {
    if (!isRecord(item)) {
      issues.push({ path: `${path}.${key}[${index}]`, message: 'must be an object' });
      return;
    }
    decoded.push(item);
  });
  return decoded;
}

function decodeClientType(value: string, path: string, issues: DecodeIssue[]): ContractV2ClientType {
  if (value === 'web_pc' || value === 'wx_mini' || value === 'harmony_h5') {
    return value;
  }
  issues.push({ path, message: `unsupported client type ${value || '<empty>'}` });
  return 'web_pc';
}

function decodeDeliveryCountRecord(
  source: ContractV2Dictionary,
  path: string,
  issues: DecodeIssue[],
  nullable: boolean,
): Record<'containers' | 'widgets' | 'actions', number | null> {
  rejectUnknownKeys(source, ['containers', 'widgets', 'actions'], path, issues);
  const output = {} as Record<'containers' | 'widgets' | 'actions', number | null>;
  (['containers', 'widgets', 'actions'] as const).forEach((key) => {
    const value = source[key];
    if (nullable && value === null) {
      output[key] = null;
    } else if (typeof value === 'number' && Number.isInteger(value) && value >= 0) {
      output[key] = value;
    } else {
      issues.push({ path: `${path}.${key}`, message: nullable ? 'must be a non-negative integer or null' : 'must be a non-negative integer' });
      output[key] = nullable ? null : 0;
    }
  });
  return output;
}

function decodeDeliveryTrim(source: ContractV2Dictionary, issues: DecodeIssue[]): NonNullable<ContractV2Meta['deliveryTrim']> {
  const limits = requiredRecord(source, 'limits', 'meta.deliveryTrim', issues);
  const original = requiredRecord(source, 'original', 'meta.deliveryTrim', issues);
  const delivered = requiredRecord(source, 'delivered', 'meta.deliveryTrim', issues);
  const omitted = requiredRecord(source, 'omitted', 'meta.deliveryTrim', issues);
  return {
    clientType: decodeClientType(requiredString(source, 'clientType', 'meta.deliveryTrim', issues), 'meta.deliveryTrim.clientType', issues),
    deliveryProfile: decodeDeliveryProfile(source.deliveryProfile, 'meta.deliveryTrim.deliveryProfile', issues) || 'full',
    compact: requiredBoolean(source, 'compact', 'meta.deliveryTrim', issues, false),
    limits: decodeDeliveryCountRecord(limits, 'meta.deliveryTrim.limits', issues, true),
    original: decodeDeliveryCountRecord(original, 'meta.deliveryTrim.original', issues, false) as Record<'containers' | 'widgets' | 'actions', number>,
    delivered: decodeDeliveryCountRecord(delivered, 'meta.deliveryTrim.delivered', issues, false) as Record<'containers' | 'widgets' | 'actions', number>,
    omitted: decodeDeliveryCountRecord(omitted, 'meta.deliveryTrim.omitted', issues, false) as Record<'containers' | 'widgets' | 'actions', number>,
  };
}

function decodeDeliveryProfile(value: unknown, path: string, issues: DecodeIssue[]): ContractV2DeliveryProfile | undefined {
  if (value === undefined) return undefined;
  if (value === 'full' || value === 'mobile_compact' || value === 'mobile_primary') return value;
  issues.push({ path, message: `unsupported delivery profile ${typeof value === 'string' ? value : '<non-string>'}` });
  return undefined;
}

function decodeViewType(value: string, path: string, issues: DecodeIssue[]): ContractV2ViewType {
  if (value === 'form' || value === 'list' || value === 'table' || value === 'kanban' || value === 'tree' || value === 'pivot' || value === 'graph' || value === 'calendar' || value === 'gantt' || value === 'hierarchy' || value === 'activity' || value === 'dashboard' || value === 'combine') {
    return value;
  }
  issues.push({ path, message: `unsupported view type ${value || '<empty>'}` });
  return 'form';
}

function decodeLayoutType(value: string, path: string, issues: DecodeIssue[]): ContractV2LayoutType {
  if (value === 'form' || value === 'table' || value === 'kanban' || value === 'tree' || value === 'pivot' || value === 'graph' || value === 'calendar' || value === 'gantt' || value === 'hierarchy' || value === 'activity' || value === 'dashboard' || value === 'combine') {
    return value;
  }
  issues.push({ path, message: `unsupported layout type ${value || '<empty>'}` });
  return 'form';
}

function decodeAdaptMode(value: string, path: string, issues: DecodeIssue[]): ContractV2AdaptMode {
  if (value === 'pc' || value === 'mobile') {
    return value;
  }
  issues.push({ path, message: `unsupported adapt mode ${value || '<empty>'}` });
  return 'pc';
}

const CONTRACT_V2_WIDGET_TYPES = new Set<ContractV2WidgetType>([
  'input', 'select', 'date', 'datetime', 'number', 'table', 'upload', 'button', 'textarea',
  'checkbox', 'radio', 'tree', 'gantt', 'relation', 'display', 'binary', 'many2many_tags',
]);

function decodeWidgetType(value: string, path: string, issues: DecodeIssue[]): ContractV2WidgetType {
  if (CONTRACT_V2_WIDGET_TYPES.has(value as ContractV2WidgetType)) return value as ContractV2WidgetType;
  issues.push({ path, message: `unsupported widget type ${value || '<empty>'}` });
  return 'display';
}

function decodeTriggerType(value: string, path: string, issues: DecodeIssue[]): ContractV2TriggerType {
  if (value === 'change' || value === 'click' || value === 'select' || value === 'refresh' || value === 'add' || value === 'delete' || value === 'confirm' || value === 'submit' || value === 'blur' || value === 'focus') {
    return value;
  }
  issues.push({ path, message: `unsupported trigger type ${value || '<empty>'}` });
  return 'click';
}

function decodeDispatchMode(value: string, path: string, issues: DecodeIssue[]): ContractV2DispatchMode {
  if (value === 'local' || value === 'server' || value === 'serverDebounced' || value === 'serverBlocking') {
    return value;
  }
  issues.push({ path, message: `unsupported dispatch mode ${value || '<empty>'}` });
  return 'local';
}

function decodeTargetScope(value: string, path: string, issues: DecodeIssue[]): ContractV2TargetScope {
  if (value === 'widget' || value === 'container' || value === 'page' || value === 'dataSource' || value === 'runtime') {
    return value;
  }
  issues.push({ path, message: `unsupported target scope ${value || '<empty>'}` });
  return 'page';
}

function decodeRefreshMode(value: string, path: string, issues: DecodeIssue[]): ContractV2RefreshMode {
  if (value === 'none' || value === 'partial' || value === 'full') {
    return value;
  }
  issues.push({ path, message: `unsupported refresh mode ${value || '<empty>'}` });
  return 'none';
}

function decodeAuth(value: string, path: string, issues: DecodeIssue[]): ContractV2Auth | undefined {
  if (!value) return undefined;
  if (value === 'none' || value === 'read' || value === 'edit' || value === 'admin') {
    return value;
  }
  issues.push({ path, message: `unsupported auth ${value}` });
  return undefined;
}

function decodePageRenderMode(value: string, path: string, issues: DecodeIssue[]): ContractV2PageRenderMode {
  if (value === 'governed') {
    return value;
  }
  issues.push({ path, message: `unsupported render mode ${value || '<empty>'}` });
  return 'governed';
}

function decodeContainerZone(
  value: string,
  path: string,
  issues: DecodeIssue[],
): ContractV2ContainerZone | undefined {
  if (!value) return undefined;
  // The contract owns the page zone; a renderer may present a zone it was
  // given but must never re-derive one from an unrelated facet.
  if (value === 'detail_zone') return value;
  if (value === 'collaboration_zone') return value;
  if (value === 'attachment_zone') return value;
  issues.push({ path, message: `unsupported container zone ${value}` });
  return undefined;
}

function decodePatchStrategy(value: string, path: string, issues: DecodeIssue[]): ContractV2PatchStrategy {
  if (value === 'incremental' || value === 'full') {
    return value;
  }
  issues.push({ path, message: `unsupported patch strategy ${value || '<empty>'}` });
  return 'incremental';
}

function decodeCachePolicy(value: string, path: string, issues: DecodeIssue[]): ContractV2CachePolicy {
  if (value === 'none' || value === 'etag' || value === 'snapshot') {
    return value;
  }
  issues.push({ path, message: `unsupported cache policy ${value || '<empty>'}` });
  return 'none';
}

function decodeRenderStrategy(value: string, path: string, issues: DecodeIssue[]): ContractV2RenderStrategy | undefined {
  if (!value) return undefined;
  if (value === 'sync' || value === 'scheduled' || value === 'virtualized') {
    return value;
  }
  issues.push({ path, message: `unsupported render strategy ${value}` });
  return undefined;
}

function decodePatchOperation(value: string, path: string, issues: DecodeIssue[]): ContractV2PatchOperation | null {
  if (value === 'replace' || value === 'merge' || value === 'append' || value === 'remove' || value === 'reorder' || value === 'invalidate') {
    return value;
  }
  issues.push({ path, message: `unsupported patch operation ${value || '<empty>'}` });
  return null;
}

function requiredRecord(source: ContractV2Dictionary, key: string, path: string, issues: DecodeIssue[]): ContractV2Dictionary {
  const value = source[key];
  if (isRecord(value)) return value;
  issues.push({ path: `${path}.${key}`, message: 'must be an object' });
  return {};
}

function requiredArray(source: ContractV2Dictionary, key: string, path: string, issues: DecodeIssue[]): unknown[] {
  const value = source[key];
  if (Array.isArray(value)) return value;
  issues.push({ path: `${path}.${key}`, message: 'must be an array' });
  return [];
}

function requiredActivityString(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): string {
  if (typeof source[key] === 'string') return source[key] as string;
  issues.push({ path: `${path}.${key}`, message: 'must be a string' });
  return '';
}

function requiredActivityNonEmptyString(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): string {
  const value = source[key];
  if (typeof value === 'string' && value.trim()) return value;
  issues.push({ path: `${path}.${key}`, message: 'must be a non-empty string' });
  return '';
}

function requiredActivityInteger(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
  minimum: number,
): number {
  const value = source[key];
  if (typeof value === 'number' && Number.isInteger(value) && value >= minimum) return value;
  issues.push({ path: `${path}.${key}`, message: `must be an integer greater than or equal to ${minimum}` });
  return minimum;
}

function rejectUnknownKeys(
  source: ContractV2Dictionary,
  allowedKeys: readonly string[],
  path: string,
  issues: DecodeIssue[],
): void {
  const allowed = new Set(allowedKeys);
  Object.keys(source).filter((key) => !allowed.has(key)).forEach((key) => {
    issues.push({ path: `${path}.${key}`, message: 'is not allowed' });
  });
}

const FORM_STRUCTURE_ROLE_SET = new Set<ContractV2FormStructureRoleName>(
  CONTRACT_V2_FORM_STRUCTURE_ROLES,
);

function decodeFormStructureRoleName(
  value: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureRoleName {
  const role = asString(value) as ContractV2FormStructureRoleName;
  if (FORM_STRUCTURE_ROLE_SET.has(role)) return role;
  issues.push({ path, message: `unsupported form structure role ${role || '<empty>'}` });
  return 'context';
}

function decodeFormStructureRole(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureRole | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['role', 'slot', 'group'], path, issues);
  return {
    role: decodeFormStructureRoleName(raw.role, `${path}.role`, issues),
    slot: requiredString(raw, 'slot', path, issues),
    group: requiredString(raw, 'group', path, issues),
  };
}

function decodeUniqueStringArray(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): string[] {
  if (!Array.isArray(raw)) {
    issues.push({ path, message: 'must be an array' });
    return [];
  }
  const rows: string[] = [];
  raw.forEach((item, index) => {
    if (typeof item !== 'string' || !item.trim()) {
      issues.push({ path: `${path}[${index}]`, message: 'must be a non-empty string' });
      return;
    }
    const value = item.trim();
    if (rows.includes(value)) {
      issues.push({ path: `${path}[${index}]`, message: `duplicates ${value}` });
      return;
    }
    rows.push(value);
  });
  return rows;
}

function decodeStringMap(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): Record<string, string> {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return {};
  }
  const out: Record<string, string> = {};
  Object.entries(raw).forEach(([key, value]) => {
    if (!key.trim() || typeof value !== 'string') {
      issues.push({ path: `${path}.${key}`, message: 'must be a string keyed by a non-empty identity' });
      return;
    }
    out[key] = value;
  });
  return out;
}

function decodeBooleanMap(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): Record<string, boolean> {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return {};
  }
  const out: Record<string, boolean> = {};
  Object.entries(raw).forEach(([key, value]) => {
    if (!key.trim() || typeof value !== 'boolean') {
      issues.push({ path: `${path}.${key}`, message: 'must be a boolean keyed by a non-empty identity' });
      return;
    }
    out[key] = value;
  });
  return out;
}

function decodePositiveIntegerMap(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): Record<string, number> {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return {};
  }
  const out: Record<string, number> = {};
  Object.entries(raw).forEach(([key, value]) => {
    if (!key.trim() || typeof value !== 'number' || !Number.isInteger(value) || value < 1) {
      issues.push({ path: `${path}.${key}`, message: 'must be a positive integer keyed by a non-empty identity' });
      return;
    }
    out[key] = value;
  });
  return out;
}

function requiredIntegerInRange(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
  fallback: number,
): number {
  const value = source[key];
  if (typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 24) return value;
  issues.push({ path: `${path}.${key}`, message: 'must be an integer between 1 and 24' });
  return fallback;
}

function decodePageInfo(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2PageInfo {
  rejectUnknownKeys(source, [
    'pageId', 'sceneKey', 'pageName', 'model', 'viewType', 'layoutType', 'renderMode', 'contractVersion', 'clientType', 'deliveryProfile',
  ], 'pageInfo', issues);
  const contractVersion = requiredString(source, 'contractVersion', 'pageInfo', issues);
  if (!/^2\.7\.\d+$/.test(contractVersion)) {
    issues.push({ path: 'pageInfo.contractVersion', message: 'must be a negotiated 2.7 version' });
  }
  return {
    pageId: requiredString(source, 'pageId', 'pageInfo', issues),
    sceneKey: requiredString(source, 'sceneKey', 'pageInfo', issues),
    pageName: requiredString(source, 'pageName', 'pageInfo', issues),
    model: requiredString(source, 'model', 'pageInfo', issues),
    viewType: decodeViewType(requiredString(source, 'viewType', 'pageInfo', issues), 'pageInfo.viewType', issues),
    layoutType: decodeLayoutType(requiredString(source, 'layoutType', 'pageInfo', issues), 'pageInfo.layoutType', issues),
    renderMode: decodePageRenderMode(requiredString(source, 'renderMode', 'pageInfo', issues), 'pageInfo.renderMode', issues),
    contractVersion,
    clientType: decodeClientType(requiredString(source, 'clientType', 'pageInfo', issues), 'pageInfo.clientType', issues),
    ...(decodeDeliveryProfile(source.deliveryProfile, 'pageInfo.deliveryProfile', issues) ? {
      deliveryProfile: source.deliveryProfile as ContractV2DeliveryProfile,
    } : {}),
  };
}

function decodeNativeOccurrenceBehavior(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2NativeOccurrenceBehavior | undefined {
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, ['domainRaw', 'contextRaw', 'optionsRaw'], path, issues);
  const values = {} as ContractV2NativeOccurrenceBehavior;
  (['domainRaw', 'contextRaw', 'optionsRaw'] as const).forEach((key) => {
    if (typeof raw[key] !== 'string') {
      issues.push({ path: `${path}.${key}`, message: 'must be a string' });
      return;
    }
    values[key] = raw[key] as string;
  });
  return values;
}

function decodeNativeOccurrenceIdentity(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
  allowedKinds: ReadonlySet<ContractV2NativeOccurrenceKind>,
): ContractV2NativeOccurrenceIdentity | undefined {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'schemaVersion', 'model', 'viewType', 'viewId', 'viewXmlId', 'viewContentHash',
    'viewStructureKey', 'crossEnvironmentStable', 'kind', 'name', 'nativeLocator',
    'occurrenceIndex', 'sourcePosition', 'occurrenceKey', 'authoritative', 'sourceAuthority',
    'nativeBehavior', 'type', 'id', 'string', 'title', 'help', 'dataHotkey', 'confirmRaw', 'special',
    'icon', 'canonicalRegion', 'projectionRegion',
  ], path, issues);
  const schemaVersion = requiredString(raw, 'schemaVersion', path, issues);
  if (schemaVersion && schemaVersion !== '1.0.0') {
    issues.push({ path: `${path}.schemaVersion`, message: 'must be 1.0.0' });
  }
  const kind = requiredString(raw, 'kind', path, issues) as ContractV2NativeOccurrenceKind;
  if (kind && !allowedKinds.has(kind)) {
    issues.push({ path: `${path}.kind`, message: `must be one of ${[...allowedKinds].join(', ')}` });
  }
  const viewId = raw.viewId;
  if (typeof viewId !== 'number' || !Number.isInteger(viewId) || viewId < 1) {
    issues.push({ path: `${path}.viewId`, message: 'must be a positive integer' });
  }
  const occurrenceIndex = raw.occurrenceIndex;
  if (typeof occurrenceIndex !== 'number' || !Number.isInteger(occurrenceIndex) || occurrenceIndex < 1) {
    issues.push({ path: `${path}.occurrenceIndex`, message: 'must be a positive integer' });
  }
  const sourcePosition = raw.sourcePosition;
  if (sourcePosition !== undefined && (
    typeof sourcePosition !== 'number' || !Number.isInteger(sourcePosition) || sourcePosition < 0
  )) {
    issues.push({ path: `${path}.sourcePosition`, message: 'must be a non-negative integer' });
  }
  const viewXmlId = raw.viewXmlId;
  if (typeof viewXmlId !== 'string') {
    issues.push({ path: `${path}.viewXmlId`, message: 'must be a string' });
  }
  const crossEnvironmentStable = requiredBoolean(raw, 'crossEnvironmentStable', path, issues, false);
  if (crossEnvironmentStable !== Boolean(asString(viewXmlId))) {
    issues.push({
      path: `${path}.crossEnvironmentStable`,
      message: 'must be true exactly when a View XMLID is declared',
    });
  }
  const viewContentHash = requiredString(raw, 'viewContentHash', path, issues);
  if (viewContentHash && !/^[0-9a-f]{64}$/.test(viewContentHash)) {
    issues.push({ path: `${path}.viewContentHash`, message: 'must be a sha256 digest' });
  }
  const viewStructureKey = requiredString(raw, 'viewStructureKey', path, issues);
  if (viewStructureKey && !/^struct\.v1\.[0-9a-f]{24}$/.test(viewStructureKey)) {
    issues.push({ path: `${path}.viewStructureKey`, message: 'must be struct.v1.<24 hex>' });
  }
  const occurrenceKey = requiredString(raw, 'occurrenceKey', path, issues);
  if (occurrenceKey && !/^occ\.v1\.[0-9a-f]{24}$/.test(occurrenceKey)) {
    issues.push({ path: `${path}.occurrenceKey`, message: 'must be occ.v1.<24 hex>' });
  }
  const sourceAuthorityRaw = requiredRecord(raw, 'sourceAuthority', path, issues);
  rejectUnknownKeys(
    sourceAuthorityRaw,
    ['kind', 'projectionOnly', 'noBusinessFactAuthority'],
    `${path}.sourceAuthority`,
    issues,
  );
  if (sourceAuthorityRaw.kind !== 'ir.ui.view') {
    issues.push({ path: `${path}.sourceAuthority.kind`, message: 'must be ir.ui.view' });
  }
  if (sourceAuthorityRaw.projectionOnly !== true) {
    issues.push({ path: `${path}.sourceAuthority.projectionOnly`, message: 'must be true' });
  }
  if (sourceAuthorityRaw.noBusinessFactAuthority !== true) {
    issues.push({ path: `${path}.sourceAuthority.noBusinessFactAuthority`, message: 'must be true' });
  }
  const nativeBehavior = decodeNativeOccurrenceBehavior(raw.nativeBehavior, `${path}.nativeBehavior`, issues);
  const evidence: Record<string, string> = {};
  (['type', 'id', 'string', 'title', 'help', 'dataHotkey', 'confirmRaw', 'special', 'icon',
    'canonicalRegion', 'projectionRegion'] as const).forEach((key) => {
    if (raw[key] === undefined) return;
    if (typeof raw[key] !== 'string') {
      issues.push({ path: `${path}.${key}`, message: 'must be a string' });
      return;
    }
    evidence[key] = raw[key] as string;
  });
  return {
    schemaVersion: '1.0.0',
    model: requiredString(raw, 'model', path, issues),
    viewType: requiredString(raw, 'viewType', path, issues),
    viewId: typeof viewId === 'number' && Number.isInteger(viewId) ? viewId : 0,
    viewXmlId: typeof viewXmlId === 'string' ? viewXmlId : '',
    viewContentHash,
    viewStructureKey,
    crossEnvironmentStable,
    kind,
    name: requiredString(raw, 'name', path, issues),
    nativeLocator: requiredString(raw, 'nativeLocator', path, issues),
    occurrenceIndex: typeof occurrenceIndex === 'number' && Number.isInteger(occurrenceIndex)
      ? occurrenceIndex
      : 0,
    ...(typeof sourcePosition === 'number' && Number.isInteger(sourcePosition)
      ? { sourcePosition }
      : {}),
    occurrenceKey,
    authoritative: requiredBoolean(raw, 'authoritative', path, issues, false),
    sourceAuthority: {
      kind: 'ir.ui.view',
      projectionOnly: true,
      noBusinessFactAuthority: true,
    },
    ...(nativeBehavior ? { nativeBehavior } : {}),
    ...(evidence.type !== undefined ? { type: evidence.type } : {}),
    ...(evidence.id !== undefined ? { id: evidence.id } : {}),
    ...(evidence.string !== undefined ? { string: evidence.string } : {}),
    ...(evidence.title !== undefined ? { title: evidence.title } : {}),
    ...(evidence.help !== undefined ? { help: evidence.help } : {}),
    ...(evidence.dataHotkey !== undefined ? { dataHotkey: evidence.dataHotkey } : {}),
    ...(evidence.confirmRaw !== undefined ? { confirmRaw: evidence.confirmRaw } : {}),
    ...(evidence.special !== undefined ? { special: evidence.special } : {}),
    ...(evidence.icon !== undefined ? { icon: evidence.icon } : {}),
    ...(evidence.canonicalRegion !== undefined ? { canonicalRegion: evidence.canonicalRegion } : {}),
    ...(evidence.projectionRegion !== undefined ? { projectionRegion: evidence.projectionRegion } : {}),
  };
}

function decodeWidgetProvenance(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2NativeWidgetProvenance | undefined {
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'nativeWidget', 'widgetSource', 'declaredWidget', 'derivedWidgetType',
    'resolvedWidgetType', 'resolutionStatus', 'reasonCode',
  ], path, issues);
  const nativeWidget = requiredDisplayString(raw, 'nativeWidget', path, issues);
  const declaredWidget = requiredDisplayString(raw, 'declaredWidget', path, issues);
  const derivedWidgetType = requiredDisplayString(raw, 'derivedWidgetType', path, issues);
  const resolvedWidgetType = requiredDisplayString(raw, 'resolvedWidgetType', path, issues);
  const reasonCode = requiredDisplayString(raw, 'reasonCode', path, issues);
  const widgetSource = requiredEnumString(
    raw,
    'widgetSource',
    ['native_explicit', 'model_metadata_derived', 'compatibility_default'] as const,
    path,
    issues,
  );
  const resolutionStatus = requiredEnumString(
    raw,
    'resolutionStatus',
    ['not_applicable', 'ready', 'fallback', 'unsupported'] as const,
    path,
    issues,
  );
  if (widgetSource === 'native_explicit' && !nativeWidget) {
    issues.push({ path: `${path}.nativeWidget`, message: 'explicit Widget source requires the native token' });
  }
  if (widgetSource !== 'native_explicit' && nativeWidget) {
    issues.push({ path: `${path}.nativeWidget`, message: 'only native_explicit source may carry a native token' });
  }
  if (widgetSource !== 'native_explicit' && resolutionStatus !== 'not_applicable') {
    issues.push({
      path: `${path}.resolutionStatus`,
      message: 'non-native Widget source must use not_applicable resolution',
    });
  }
  if (widgetSource === 'native_explicit' && resolutionStatus === 'not_applicable') {
    issues.push({
      path: `${path}.resolutionStatus`,
      message: 'explicit native Widget must publish a resolvable status',
    });
  }
  if (widgetSource === 'native_explicit' && nativeWidget) {
    const token = nativeWidget.toLowerCase();
    const registration = Object.hasOwn(NATIVE_WIDGET_REGISTRY, token)
      ? NATIVE_WIDGET_REGISTRY[token] : { status: 'unsupported', reasonCode: 'NATIVE_WIDGET_UNRECOGNIZED' };
    if (registration.status !== resolutionStatus || registration.reasonCode !== reasonCode) {
      issues.push({ path, message: 'native Widget provenance must match the consumer registry' });
    }
  }
  if (resolutionStatus === 'unsupported' && !reasonCode) {
    issues.push({ path: `${path}.reasonCode`, message: 'unsupported resolution requires a reason code' });
  }
  return {
    nativeWidget,
    widgetSource,
    declaredWidget,
    derivedWidgetType,
    resolvedWidgetType,
    resolutionStatus,
    reasonCode,
  };
}

function decodeWidget(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2Widget | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'widget must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'widgetId', 'widgetType', 'fieldCode', 'label', 'span', 'semanticType', 'capabilities',
    'componentConfig', 'fieldDescriptor', 'formStructureRole',
    'ownerContainerId', 'nativeLocator', 'occurrenceIndex', 'sourcePosition', 'nativeIdentity',
  ], path, issues);
  const componentConfig = requiredRecord(raw, 'componentConfig', path, issues);
  const fieldDescriptor = optionalRecord(raw, 'fieldDescriptor', path, issues);
  const fieldCode = requiredString(raw, 'fieldCode', path, issues);
  const widgetId = requiredString(raw, 'widgetId', path, issues);
  const widgetType = decodeWidgetType(requiredString(raw, 'widgetType', path, issues), `${path}.widgetType`, issues);
  const semanticType = requiredString(raw, 'semanticType', path, issues);
  if (semanticType && !Object.hasOwn(SEMANTIC_FIELD_TYPES, semanticType)) {
    issues.push({
      path: `${path}.semanticType`,
      message: 'field semanticType is not declared by the independent semantic specification',
    });
  }
  const widgetProvenance = decodeWidgetProvenance(
    componentConfig.widgetProvenance,
    `${path}.componentConfig.widgetProvenance`,
    issues,
  );
  if (widgetProvenance) {
    const nativeWidget = asString(componentConfig.nativeWidget);
    if (widgetProvenance.widgetSource === 'native_explicit') {
      if (!widgetProvenance.nativeWidget || nativeWidget !== widgetProvenance.nativeWidget) {
        issues.push({
          path: `${path}.componentConfig.widgetProvenance`,
          message: 'explicit native Widget provenance must match componentConfig.nativeWidget',
        });
      }
    } else if (nativeWidget) {
      issues.push({
        path: `${path}.componentConfig.nativeWidget`,
        message: 'must be absent when the Widget is not an explicit native declaration',
      });
    }
    if (widgetProvenance.resolutionStatus === 'unsupported') {
      const semanticType = asString(asRecord(fieldDescriptor).semanticType);
      if (semanticType !== 'unsupported_native_widget' || !widgetProvenance.reasonCode) {
        issues.push({
          path,
          message: 'unsupported native Widget must resolve to the fail-closed semantic and name a reason',
        });
      }
    } else if (asString(asRecord(fieldDescriptor).semanticType) === 'unsupported_native_widget') {
      issues.push({
        path,
        message: 'only an unsupported native Widget may use the fail-closed semantic',
      });
    }
  }
  const ownerContainerId = requiredString(raw, 'ownerContainerId', path, issues);
  const formStructureRole = raw.formStructureRole === undefined
    ? null
    : decodeFormStructureRole(raw.formStructureRole, `${path}.formStructureRole`, issues);
  const nativeLocator = optionalString(raw, 'nativeLocator');
  if (raw.nativeLocator !== undefined && !nativeLocator) {
    issues.push({ path: `${path}.nativeLocator`, message: 'must be a non-empty string' });
  }
  const occurrenceIndex = raw.occurrenceIndex;
  const sourcePosition = raw.sourcePosition;
  if (occurrenceIndex !== undefined && (
    typeof occurrenceIndex !== 'number' || !Number.isInteger(occurrenceIndex) || occurrenceIndex < 1
  )) issues.push({ path: `${path}.occurrenceIndex`, message: 'must be a positive integer' });
  if (sourcePosition !== undefined && (
    typeof sourcePosition !== 'number' || !Number.isInteger(sourcePosition) || sourcePosition < 0
  )) issues.push({ path: `${path}.sourcePosition`, message: 'must be a non-negative integer' });
  if (Boolean(nativeLocator) !== (occurrenceIndex !== undefined)) {
    issues.push({ path, message: 'nativeLocator and occurrenceIndex must be supplied together' });
  }
  const nativeIdentity = raw.nativeIdentity === undefined
    ? undefined
    : decodeNativeOccurrenceIdentity(
      raw.nativeIdentity,
      `${path}.nativeIdentity`,
      issues,
      new Set<ContractV2NativeOccurrenceKind>(['field']),
    );
  if (!widgetId || !fieldCode || !ownerContainerId) return null;
  return {
    widgetId,
    widgetType,
    fieldCode,
    label: requiredString(raw, 'label', path, issues),
    span: requiredIntegerInRange(raw, 'span', path, issues, 24),
    semanticType,
    capabilities: decodeUniqueStringArray(raw.capabilities, `${path}.capabilities`, issues),
    componentConfig,
    ownerContainerId,
    ...(nativeLocator ? { nativeLocator } : {}),
    ...(typeof occurrenceIndex === 'number' && Number.isInteger(occurrenceIndex) ? { occurrenceIndex } : {}),
    ...(typeof sourcePosition === 'number' && Number.isInteger(sourcePosition) ? { sourcePosition } : {}),
    ...(nativeIdentity ? { nativeIdentity } : {}),
    ...(fieldDescriptor ? { fieldDescriptor } : {}),
    ...(formStructureRole ? { formStructureRole } : {}),
  };
}

function structuralContainerText(raw: ContractV2Dictionary, key: 'containerId' | 'containerType' | 'title'): string {
  if (key === 'containerId') {
    return asString(raw.containerId || raw.widgetId || raw.name);
  }
  if (key === 'containerType') return asString(raw.containerType || raw.type);
  // Structural identity is never user-facing copy. Native nodes commonly carry
  // only `name`/`widgetId`; neither is a display title.
  if (asString(raw.type || raw.containerType).toLowerCase() === 'field') {
    return asString(raw.title);
  }
  return asString(raw.title || raw.label || raw.string);
}

function decodeContainerTemporal(
  value: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FieldDescriptor['temporal'] | undefined {
  if (!isRecord(value)) {
    issues.push({ path, message: 'temporal must be an object' });
    return undefined;
  }
  rejectUnknownKeys(value, ['kind', 'timezoneAuthority'], path, issues);
  const kind = asString(value.kind);
  const timezoneAuthority = asString(value.timezoneAuthority);
  if (kind === 'date' && timezoneAuthority === 'not_applicable') {
    return { kind, timezoneAuthority };
  }
  if (kind === 'datetime' && (timezoneAuthority === 'user' || timezoneAuthority === 'record')) {
    return { kind, timezoneAuthority };
  }
  issues.push({ path, message: 'temporal kind and timezoneAuthority are inconsistent' });
  return undefined;
}

function decodeContainer(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
  nestedNativeNode = false,
): ContractV2Container | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'container must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'containerId', 'containerType', 'type', 'name', 'string', 'label', 'nolabel', 'text', 'title',
    'displayLabel', 'semanticTitle', 'semanticAnchor', 'span', 'styleToken', 'zone', 'cols', 'columns',
    'widget', 'widgetId', 'fieldCode', 'nativeLocator', 'occurrenceIndex', 'sourcePosition', 'nativeIdentity',
    'semanticType', 'temporal', 'componentConfig', 'attributes', 'fieldInfo', 'filename', 'buttonType',
    'action', 'badge', 'modifiers', 'invisible', 'readonly', 'required', 'column_invisible',
    'domain', 'context', 'options', 'visible', 'col', 'class', 'className', 'fieldSize', 'size',
    'formStructure', 'formStructureRole', 'sourceAuthority', 'children', 'widgetList', 'fields',
  ], path, issues);
  const containerId = nestedNativeNode
    ? structuralContainerText(raw, 'containerId')
    : requiredString(raw, 'containerId', path, issues);
  const containerType = nestedNativeNode
    ? structuralContainerText(raw, 'containerType')
    : requiredString(raw, 'containerType', path, issues);
  if (nestedNativeNode && !containerId) issues.push({ path: `${path}.containerId`, message: 'requires a stable native identity' });
  if (nestedNativeNode && !containerType) issues.push({ path: `${path}.containerType`, message: 'requires a native node type' });
  if (!containerId || !containerType) return null;
  const childRows = requiredArray(raw, 'children', path, issues);
  const children = childRows
    .map((item, index) => decodeContainer(item, `${path}.children[${index}]`, issues, true))
    .filter((item): item is ContractV2Container => Boolean(item));
  const widgetRows = requiredArray(raw, 'widgetList', path, issues);
  const widgetList = widgetRows
    .map((item, index) => decodeWidget(item, `${path}.widgetList[${index}]`, issues))
    .filter((item): item is ContractV2Widget => Boolean(item));
  const ownsFieldGrid = children.some(child => child.containerType === 'field');
  const columns = raw.columns === undefined && !ownsFieldGrid
    ? undefined : requiredIntegerInRange(raw, 'columns', path, issues, 24);
  if (columns !== undefined && 24 % columns) issues.push({ path: `${path}.columns`, message: 'must exactly divide the 24-unit grid' });
  const attributes = optionalRecord(raw, 'attributes', path, issues);
  const fieldInfo = optionalRecord(raw, 'fieldInfo', path, issues);
  const temporal = raw.temporal === undefined
    ? undefined
    : decodeContainerTemporal(raw.temporal, `${path}.temporal`, issues);
  const action = optionalNullableRecord(raw, 'action', path, issues);
  const modifiers = optionalRecord(raw, 'modifiers', path, issues);
  const zone = raw.zone === undefined
    ? undefined
    : decodeContainerZone(asString(raw.zone), `${path}.zone`, issues);
  const formStructure = optionalRecord(raw, 'formStructure', path, issues);
  const formStructureRole = raw.formStructureRole === undefined
    ? null
    : decodeFormStructureRole(raw.formStructureRole, `${path}.formStructureRole`, issues);
  const sourceAuthority = optionalRecord(raw, 'sourceAuthority', path, issues);
  const nativeFields = Object.prototype.hasOwnProperty.call(raw, 'fields')
    ? decodeUniqueStringArray(raw.fields, `${path}.fields`, issues)
    : undefined;
  const nolabel = optionalBooleanField(raw, 'nolabel', path, issues);
  const visible = optionalBooleanField(raw, 'visible', path, issues);
  const componentConfig = optionalRecord(raw, 'componentConfig', path, issues);
  const badge = optionalRecord(raw, 'badge', path, issues);
  const normalizedContainerType = containerType.toLowerCase();
  const declaredSemanticType = asString(raw.semanticType);
  if (declaredSemanticType) {
    if (normalizedContainerType === 'field') {
      if (NODE_SEMANTICS.has(declaredSemanticType)) {
        issues.push({
          path: `${path}.semanticType`,
          message: 'node semanticType is not applicable to a field position',
        });
      } else if (!Object.hasOwn(SEMANTIC_FIELD_TYPES, declaredSemanticType)) {
        issues.push({
          path: `${path}.semanticType`,
          message: 'field semanticType is not declared by the independent semantic specification',
        });
      }
    } else if (Object.hasOwn(SEMANTIC_FIELD_TYPES, declaredSemanticType)) {
      issues.push({
        path: `${path}.semanticType`,
        message: 'field semanticType is not applicable to a node position',
      });
    } else if (!NODE_SEMANTICS.has(declaredSemanticType)) {
      issues.push({
        path: `${path}.semanticType`,
        message: 'node semanticType is not declared by the independent semantic specification',
      });
    }
  }
  if (normalizedContainerType === 'widget') {
    if (Object.hasOwn(raw, 'fieldCode')) {
      issues.push({ path: `${path}.fieldCode`, message: 'embedded widget nodes cannot carry a field identity' });
    }
    if (Object.hasOwn(raw, 'fieldInfo')) {
      issues.push({ path: `${path}.fieldInfo`, message: 'embedded widget nodes cannot carry field metadata' });
    }
    if (Array.isArray(raw.fields) && raw.fields.length) {
      issues.push({ path: `${path}.fields`, message: 'embedded widget nodes cannot own fields' });
    }
  }
  const fieldCode = normalizedContainerType === 'widget'
    ? ''
    : asString(raw.fieldCode || raw.name);
  const widgetId = asString(raw.widgetId);
  const nativeLocator = asString(raw.nativeLocator);
  const occurrenceIndex = typeof raw.occurrenceIndex === 'number' ? raw.occurrenceIndex : undefined;
  const sourcePosition = typeof raw.sourcePosition === 'number' ? raw.sourcePosition : undefined;
  const identityKinds = new Set<ContractV2NativeOccurrenceKind>(
    normalizedContainerType === 'field'
      ? ['field']
      : normalizedContainerType === 'widget'
        ? ['widget']
        : ['container'],
  );
  const nativeIdentity = raw.nativeIdentity === undefined
    ? undefined
    : decodeNativeOccurrenceIdentity(raw.nativeIdentity, `${path}.nativeIdentity`, issues, identityKinds);
  if (nestedNativeNode && containerType.toLowerCase() === 'field' && widgetId.includes('.occ.')) {
    if (!nativeLocator) issues.push({ path: `${path}.nativeLocator`, message: 'form field occurrence requires nativeLocator' });
    if (typeof occurrenceIndex !== 'number' || !Number.isInteger(occurrenceIndex) || occurrenceIndex < 1) {
      issues.push({ path: `${path}.occurrenceIndex`, message: 'must be a positive integer' });
    }
    if (typeof sourcePosition !== 'number' || !Number.isInteger(sourcePosition) || sourcePosition < 0) {
      issues.push({ path: `${path}.sourcePosition`, message: 'must be a non-negative integer' });
    }
  }
  return {
    containerId,
    containerType,
    type: asString(raw.type) || containerType,
    // Empty native names are an identity value, not a missing property.
    ...(typeof raw.name === 'string' ? { name: raw.name } : {}),
    ...(fieldCode ? { fieldCode } : {}),
    ...(asString(raw.string) ? { string: asString(raw.string) } : {}),
    ...(asString(raw.label) ? { label: asString(raw.label) } : {}),
    ...(nolabel !== undefined ? { nolabel } : {}),
    ...(asString(raw.text) ? { text: asString(raw.text) } : {}),
    ...(asString(raw.displayLabel) ? { displayLabel: asString(raw.displayLabel) } : {}),
    ...(asString(raw.semanticTitle) ? { semanticTitle: asString(raw.semanticTitle) } : {}),
    ...(asString(raw.semanticAnchor) ? { semanticAnchor: asString(raw.semanticAnchor) } : {}),
    title: nestedNativeNode
      ? structuralContainerText(raw, 'title')
      : requiredDisplayString(raw, 'title', path, issues),
    // Every layout node the renderer places declares its 24-unit span.  A
    // node that reaches the decoder without one is a declaration gap, not a
    // styling choice: surface it as a decode issue instead of fabricating the
    // full grid width (``24``) so the missing declaration fails closed.
    span: requiredIntegerInRange(raw, 'span', path, issues, 24),
    ...(asString(raw.styleToken) ? { styleToken: asString(raw.styleToken) } : {}),
    ...(zone ? { zone } : {}),
    ...(typeof raw.cols === 'number' && Number.isInteger(raw.cols) && raw.cols > 0 ? { cols: raw.cols } : {}),
    ...(columns !== undefined ? { columns } : {}),
    ...(asString(raw.widget) ? { widget: asString(raw.widget) } : {}),
    ...(widgetId ? { widgetId } : {}),
    ...(nativeLocator ? { nativeLocator } : {}),
    ...(Number.isInteger(occurrenceIndex) ? { occurrenceIndex } : {}),
    ...(Number.isInteger(sourcePosition) ? { sourcePosition } : {}),
    ...(nativeIdentity ? { nativeIdentity } : {}),
    ...(asString(raw.semanticType) ? { semanticType: asString(raw.semanticType) } : {}),
    ...(temporal ? { temporal } : {}),
    ...(componentConfig && Object.keys(componentConfig).length ? { componentConfig } : {}),
    ...(attributes && Object.keys(attributes).length ? { attributes } : {}),
    ...(fieldInfo && Object.keys(fieldInfo).length ? { fieldInfo } : {}),
    ...(asString(raw.filename) ? { filename: asString(raw.filename) } : {}),
    ...(badge && Object.keys(badge).length ? { badge } : {}),
    ...(asString(raw.buttonType) ? { buttonType: asString(raw.buttonType) } : {}),
    ...(action === null ? { action: null } : action && Object.keys(action).length ? { action } : {}),
    ...(modifiers && Object.keys(modifiers).length ? { modifiers } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'invisible') ? { invisible: raw.invisible } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'readonly') ? { readonly: raw.readonly } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'required') ? { required: raw.required } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'column_invisible') ? { columnInvisible: raw.column_invisible } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'domain') ? { domain: raw.domain } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'context') ? { context: raw.context } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'options') ? { options: raw.options } : {}),
    ...(visible !== undefined ? { visible } : {}),
    ...((typeof raw.col === 'number' || typeof raw.col === 'string') ? { col: raw.col } : {}),
    ...(asString(raw.class) ? { class: asString(raw.class) } : {}),
    ...(asString(raw.className) ? { className: asString(raw.className) } : {}),
    ...(asString(raw.fieldSize) ? { fieldSize: asString(raw.fieldSize) } : {}),
    ...(asString(raw.size) ? { size: asString(raw.size) } : {}),
    ...(formStructure && Object.keys(formStructure).length ? { formStructure } : {}),
    ...(formStructureRole ? { formStructureRole } : {}),
    ...(sourceAuthority && Object.keys(sourceAuthority).length ? { sourceAuthority } : {}),
    ...(nativeFields !== undefined ? { fields: nativeFields } : {}),
    children,
    widgetList,
  };
}

function decodeActivityNode(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2ActivityNode | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'activity node must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'tag', 'native_locator', 'occurrence_index', 'source_position', 'attributes', 'text', 'tail', 'children',
  ], path, issues);
  const tag = requiredActivityNonEmptyString(raw, 'tag', path, issues);
  const nativeLocator = requiredActivityNonEmptyString(raw, 'native_locator', path, issues);
  const occurrenceIndex = requiredActivityInteger(raw, 'occurrence_index', path, issues, 1);
  const sourcePosition = requiredActivityInteger(raw, 'source_position', path, issues, 0);
  const children = requiredArray(raw, 'children', path, issues)
    .map((child, index) => decodeActivityNode(child, `${path}.children[${index}]`, issues))
    .filter((child): child is ContractV2ActivityNode => Boolean(child));
  const nodeText = requiredActivityString(raw, 'text', path, issues);
  const nodeTail = requiredActivityString(raw, 'tail', path, issues);
  if (!tag || !nativeLocator) return null;
  return {
    tag,
    native_locator: nativeLocator,
    occurrence_index: occurrenceIndex,
    source_position: sourcePosition,
    attributes: requiredRecord(raw, 'attributes', path, issues),
    text: nodeText,
    tail: nodeTail,
    children,
  };
}

function decodeActivityNodeOccurrence(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2ActivityNodeOccurrence | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'activity node occurrence must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'tag', 'native_locator', 'occurrence_index', 'source_position', 'attributes', 'text', 'tail',
  ], path, issues);
  const tag = requiredActivityNonEmptyString(raw, 'tag', path, issues);
  const nativeLocator = requiredActivityNonEmptyString(raw, 'native_locator', path, issues);
  const occurrenceIndex = requiredActivityInteger(raw, 'occurrence_index', path, issues, 1);
  const sourcePosition = requiredActivityInteger(raw, 'source_position', path, issues, 0);
  const nodeText = requiredActivityString(raw, 'text', path, issues);
  const nodeTail = requiredActivityString(raw, 'tail', path, issues);
  if (!tag || !nativeLocator) return null;
  return {
    tag,
    native_locator: nativeLocator,
    occurrence_index: occurrenceIndex,
    source_position: sourcePosition,
    attributes: requiredRecord(raw, 'attributes', path, issues),
    text: nodeText,
    tail: nodeTail,
  };
}

function decodeActivitySourceAuthority(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2ActivitySourceAuthority | undefined {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'kind', 'authorities', 'projection_only', 'no_business_fact_authority', 'runtime_carrier',
  ], path, issues);
  const authorities = raw.authorities;
  const expectedAuthorities = ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'] as const;
  const validAuthorities = Array.isArray(authorities)
    && authorities.length === expectedAuthorities.length
    && authorities.every((value, index) => typeof value === 'string' && value === expectedAuthorities[index]);
  if (!validAuthorities) {
    issues.push({ path: `${path}.authorities`, message: 'must exactly match the governed native authorities' });
  }
  if (raw.kind !== 'native_activity_view_projection') {
    issues.push({ path: `${path}.kind`, message: 'must be native_activity_view_projection' });
  }
  if (raw.runtime_carrier !== 'ui.contract.v2.layoutContract.activityProfile') {
    issues.push({ path: `${path}.runtime_carrier`, message: 'must identify the activity profile runtime carrier' });
  }
  if (raw.projection_only !== true || raw.no_business_fact_authority !== true) {
    issues.push({ path, message: 'must remain projection-only without business fact authority' });
  }
  if (!validAuthorities
      || raw.kind !== 'native_activity_view_projection'
      || raw.runtime_carrier !== 'ui.contract.v2.layoutContract.activityProfile'
      || raw.projection_only !== true
      || raw.no_business_fact_authority !== true) {
    return undefined;
  }
  return {
    kind: raw.kind,
    authorities: [authorities[0], authorities[1], authorities[2]],
    projection_only: raw.projection_only,
    no_business_fact_authority: raw.no_business_fact_authority,
    runtime_carrier: raw.runtime_carrier,
  };
}

function decodeActivityProfile(raw: unknown, issues: DecodeIssue[]): ContractV2ActivityProfile | undefined {
  const path = 'layoutContract.activityProfile';
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'activityTypeSlots', 'deadlineSlots', 'assigneeSlots', 'fieldOccurrences', 'nativeAttrs',
    'nodeOccurrences', 'template', 'templateQwebPresent', 'actions', 'actionCount', 'sourceAuthority',
  ], path, issues);
  const authority = decodeActivitySourceAuthority(raw.sourceAuthority, `${path}.sourceAuthority`, issues);
  const fieldOccurrences = requiredArray(raw, 'fieldOccurrences', path, issues).map((item, index) => {
    const itemPath = `${path}.fieldOccurrences[${index}]`;
    if (!isRecord(item)) {
      issues.push({ path: itemPath, message: 'must be an object' });
      return null;
    }
    rejectUnknownKeys(item, [
      'name', 'label', 'widget', 'native_locator', 'occurrence_index', 'source_position', 'attributes',
      'text', 'tail', 'modifiers', 'decorations', 'field_type', 'currency_field', 'digits',
    ], itemPath, issues);
    const occurrenceIndex = requiredActivityInteger(item, 'occurrence_index', itemPath, issues, 1);
    const sourcePosition = requiredActivityInteger(item, 'source_position', itemPath, issues, 0);
    let digits: [] | [number, number] = [];
    if (!Array.isArray(item.digits) || (item.digits.length !== 0 && item.digits.length !== 2)) {
      issues.push({ path: `${itemPath}.digits`, message: 'must be empty or contain precision and scale' });
    } else if (item.digits.length === 2) {
      const precision = item.digits[0];
      const scale = item.digits[1];
      if (typeof precision !== 'number' || typeof scale !== 'number'
          || !Number.isInteger(precision) || !Number.isInteger(scale)
          || precision < 0 || scale < 0) {
        issues.push({ path: `${itemPath}.digits`, message: 'must contain valid precision and scale integers' });
      } else {
        digits = [precision, scale];
      }
    }
    const decorations = requiredArray(item, 'decorations', itemPath, issues).map((decoration, decorationIndex) => {
      if (isRecord(decoration)) return decoration;
      issues.push({ path: `${itemPath}.decorations[${decorationIndex}]`, message: 'must be an object' });
      return null;
    }).filter((decoration): decoration is ContractV2Dictionary => Boolean(decoration));
    const fieldText = requiredActivityString(item, 'text', itemPath, issues);
    const fieldTail = requiredActivityString(item, 'tail', itemPath, issues);
    return {
      name: requiredActivityNonEmptyString(item, 'name', itemPath, issues),
      label: requiredActivityNonEmptyString(item, 'label', itemPath, issues),
      widget: requiredActivityString(item, 'widget', itemPath, issues),
      native_locator: requiredActivityNonEmptyString(item, 'native_locator', itemPath, issues),
      occurrence_index: occurrenceIndex,
      source_position: sourcePosition,
      attributes: requiredRecord(item, 'attributes', itemPath, issues),
      text: fieldText,
      tail: fieldTail,
      modifiers: requiredActivityString(item, 'modifiers', itemPath, issues),
      decorations,
      field_type: requiredActivityString(item, 'field_type', itemPath, issues),
      currency_field: requiredActivityString(item, 'currency_field', itemPath, issues),
      digits,
    };
  }).filter((item): item is NonNullable<typeof item> => Boolean(item));
  const templateRaw = requiredRecord(raw, 'template', path, issues);
  rejectUnknownKeys(templateRaw, ['native_locator', 'occurrence_index', 'names', 'nodes'], `${path}.template`, issues);
  const templateNodes = requiredArray(templateRaw, 'nodes', `${path}.template`, issues)
    .map((item, index) => decodeActivityNode(item, `${path}.template.nodes[${index}]`, issues))
    .filter((item): item is ContractV2ActivityNode => Boolean(item));
  const templateOccurrenceIndex = requiredActivityInteger(templateRaw, 'occurrence_index', `${path}.template`, issues, 1);
  const templateNames = requiredArray(templateRaw, 'names', `${path}.template`, issues).map((item, index) => {
    if (typeof item === 'string' && item.trim()) return item;
    issues.push({ path: `${path}.template.names[${index}]`, message: 'must be a non-empty string' });
    return '';
  }).filter(Boolean);
  const actions = requiredArray(raw, 'actions', path, issues).map((item, index) => {
    if (isRecord(item)) return item;
    issues.push({ path: `${path}.actions[${index}]`, message: 'must be an object' });
    return null;
  }).filter((item): item is ContractV2Dictionary => Boolean(item));
  const actionCount = requiredActivityInteger(raw, 'actionCount', path, issues, 0);
  if (actionCount !== actions.length) issues.push({ path: `${path}.actionCount`, message: 'must equal actions length' });
  if (!authority) return undefined;
  return {
    activityTypeSlots: requiredRecord(raw, 'activityTypeSlots', path, issues),
    deadlineSlots: requiredRecord(raw, 'deadlineSlots', path, issues),
    assigneeSlots: requiredRecord(raw, 'assigneeSlots', path, issues),
    fieldOccurrences,
    nativeAttrs: requiredRecord(raw, 'nativeAttrs', path, issues),
    nodeOccurrences: requiredArray(raw, 'nodeOccurrences', path, issues)
      .map((item, index) => decodeActivityNodeOccurrence(item, `${path}.nodeOccurrences[${index}]`, issues))
      .filter((item): item is ContractV2ActivityNodeOccurrence => Boolean(item)),
    template: {
      native_locator: requiredActivityNonEmptyString(templateRaw, 'native_locator', `${path}.template`, issues),
      occurrence_index: templateOccurrenceIndex,
      names: templateNames,
      nodes: templateNodes,
    },
    templateQwebPresent: requiredBoolean(raw, 'templateQwebPresent', path, issues, false),
    actions,
    actionCount,
    sourceAuthority: authority,
  };
}

function decodeAnalysisSourceAuthority(
  raw: unknown,
  viewType: 'pivot' | 'graph',
  path: string,
  issues: DecodeIssue[],
): ContractV2AnalysisSourceAuthority | undefined {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'kind', 'authorities', 'projection_only', 'no_business_fact_authority', 'runtime_carrier',
  ], path, issues);
  const authorities = raw.authorities;
  const expectedAuthorities = ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'] as const;
  const expectedKind = viewType === 'pivot'
    ? 'native_pivot_view_projection'
    : 'native_graph_view_projection';
  const expectedCarrier = `ui.contract.v2.layoutContract.${viewType}Profile`;
  const validAuthorities = Array.isArray(authorities)
    && authorities.length === expectedAuthorities.length
    && authorities.every((value, index) => value === expectedAuthorities[index]);
  if (!validAuthorities) issues.push({ path: `${path}.authorities`, message: 'must exactly match the governed native authorities' });
  if (raw.kind !== expectedKind) issues.push({ path: `${path}.kind`, message: `must be ${expectedKind}` });
  if (raw.runtime_carrier !== expectedCarrier) issues.push({ path: `${path}.runtime_carrier`, message: `must identify the ${viewType} profile runtime carrier` });
  if (raw.projection_only !== true || raw.no_business_fact_authority !== true) {
    issues.push({ path, message: 'must remain projection-only without business fact authority' });
  }
  if (!validAuthorities || raw.kind !== expectedKind || raw.runtime_carrier !== expectedCarrier
      || raw.projection_only !== true || raw.no_business_fact_authority !== true) return undefined;
  return {
    kind: raw.kind,
    authorities: [authorities[0], authorities[1], authorities[2]],
    projection_only: true,
    no_business_fact_authority: true,
    runtime_carrier: raw.runtime_carrier,
  } as ContractV2AnalysisSourceAuthority;
}

function decodeAnalysisProfile(
  raw: unknown,
  viewType: 'pivot' | 'graph',
  issues: DecodeIssue[],
): ContractV2AnalysisProfile | undefined {
  const path = `layoutContract.${viewType}Profile`;
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  const viewSpecificKeys = viewType === 'pivot' ? [] : ['typeDefault'];
  rejectUnknownKeys(raw, ['measures', 'dimensions', 'defaults', ...viewSpecificKeys, 'sourceAuthority', 'queryRevision'], path, issues);
  const decodeRows = (key: 'measures' | 'dimensions') => requiredArray(raw, key, path, issues)
    .map((item, index) => {
      if (isRecord(item) && validMetadata(item)) return item;
      issues.push({
        path: `${path}.${key}[${index}]`,
        message: 'must declare a field name, label, type and labels for selection choices',
      });
      return null;
    })
    .filter((item): item is NonNullable<typeof item> => item !== null);
  const measures = decodeRows('measures');
  const dimensions = decodeRows('dimensions');
  const sourceAuthority = decodeAnalysisSourceAuthority(raw.sourceAuthority, viewType, `${path}.sourceAuthority`, issues);
  if (!sourceAuthority) return undefined;
  const defaults = requiredRecord(raw, 'defaults', path, issues);
  const defaultsPath = `${path}.defaults`;
  const groupKeys = viewType === 'pivot' ? ['rowGroupBy', 'columnGroupBy'] : ['groupBy'];
  const arrayKeys = viewType === 'pivot' ? [...groupKeys, 'measures'] : groupKeys;
  const booleanKeys = viewType === 'pivot' ? ['disableLinking'] : ['disableLinking', 'stacked', 'cumulated', 'cumulatedStart'];
  rejectUnknownKeys(defaults, [...arrayKeys, ...booleanKeys, 'order', ...(viewType === 'graph' ? ['measure'] : [])], defaultsPath, issues);
  const groupedFields = new Set<string>();
  for (const key of groupKeys) {
    const groupPath = `${defaultsPath}.${key}`;
    const entries = defaults[key];
    if (!Array.isArray(entries)) {
      issues.push({ path: groupPath, message: 'must be an array' });
      continue;
    }
    entries.forEach((entry, index) => {
      const group = parseAnalysisGroupBy(entry, dimensions);
      const path = `${groupPath}[${index}]`;
      if (!group) {
        issues.push({ path, message: 'must name a declared dimension with an optional supported date interval' });
      } else if (groupedFields.has(group.field)) {
        issues.push({ path, message: `duplicates dimension ${group.field}` });
      } else {
        groupedFields.add(group.field);
      }
    });
  }
  if (viewType === 'pivot') decodeUniqueStringArray(defaults.measures, `${defaultsPath}.measures`, issues);
  for (const key of booleanKeys) requiredBoolean(defaults, key, defaultsPath, issues, false);
  requiredDisplayString(defaults, 'order', defaultsPath, issues);
  if (viewType === 'graph') requiredString(defaults, 'measure', defaultsPath, issues);
  const queryRevision = requiredString(raw, 'queryRevision', path, issues);
  if (queryRevision && !/^[a-f0-9]{64}$/.test(queryRevision)) {
    issues.push({ path: `${path}.queryRevision`, message: 'must be a SHA-256 digest' });
  }
  return {
    measures,
    dimensions,
    defaults,
    queryRevision,
    ...(viewType === 'graph' ? { typeDefault: requiredString(raw, 'typeDefault', path, issues) } : {}),
    sourceAuthority,
  };
}

function decodeListColumnOccurrence(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2ListColumnOccurrence | undefined {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'occurrenceKey', 'fieldCode', 'nativeIdentity', 'label', 'widget', 'optional',
    'sum', 'modifiers', 'domainRaw', 'contextRaw', 'optionsRaw',
  ], path, issues);
  const occurrenceKey = requiredString(raw, 'occurrenceKey', path, issues);
  if (occurrenceKey && !/^occ\.v1\.[0-9a-f]{24}$/.test(occurrenceKey)) {
    issues.push({ path: `${path}.occurrenceKey`, message: 'must be occ.v1.<24 hex>' });
  }
  const nativeIdentity = decodeNativeOccurrenceIdentity(
    raw.nativeIdentity,
    `${path}.nativeIdentity`,
    issues,
    new Set<ContractV2NativeOccurrenceKind>(['column']),
  );
  if (nativeIdentity && occurrenceKey !== nativeIdentity.occurrenceKey) {
    issues.push({
      path: `${path}.occurrenceKey`,
      message: 'must equal nativeIdentity.occurrenceKey',
    });
  }
  const stringValue = (key: string): string => {
    if (typeof raw[key] !== 'string') {
      issues.push({ path: `${path}.${key}`, message: 'must be a string' });
      return '';
    }
    return raw[key] as string;
  };
  return {
    occurrenceKey,
    fieldCode: requiredString(raw, 'fieldCode', path, issues),
    nativeIdentity: nativeIdentity as ContractV2NativeOccurrenceIdentity,
    label: stringValue('label'),
    widget: stringValue('widget'),
    optional: stringValue('optional'),
    sum: stringValue('sum'),
    modifiers: requiredRecord(raw, 'modifiers', path, issues),
    domainRaw: stringValue('domainRaw'),
    contextRaw: stringValue('contextRaw'),
    optionsRaw: stringValue('optionsRaw'),
  };
}

function decodeListProfile(
  raw: unknown,
  issues: DecodeIssue[],
): ContractV2ListProfile | undefined {
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path: 'layoutContract.listProfile', message: 'must be an object' });
    return undefined;
  }
  const profile = { ...raw } as ContractV2ListProfile;
  if (raw.columnOccurrences !== undefined) {
    if (!Array.isArray(raw.columnOccurrences)) {
      issues.push({ path: 'layoutContract.listProfile.columnOccurrences', message: 'must be an array' });
      return profile;
    }
    profile.columnOccurrences = raw.columnOccurrences
      .map((item, index) => decodeListColumnOccurrence(
        item,
        `layoutContract.listProfile.columnOccurrences[${index}]`,
        issues,
      ))
      .filter((item): item is ContractV2ListColumnOccurrence => Boolean(item));
  }
  return profile;
}

function decodeCalendarProfile(
  raw: unknown,
  issues: DecodeIssue[],
): ContractV2CalendarProfile | undefined {
  const path = 'layoutContract.calendarProfile';
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'dateStart', 'dateStop', 'color', 'defaultScale', 'eventOpenPopup',
    'fieldNames', 'nativeAttrs', 'sourceAuthority',
  ], path, issues);
  const dateStart = requiredString(raw, 'dateStart', path, issues);
  const dateStop = requiredString(raw, 'dateStop', path, issues);
  const color = requiredDisplayString(raw, 'color', path, issues);
  const defaultScale = requiredDisplayString(raw, 'defaultScale', path, issues);
  if (raw.eventOpenPopup !== null && raw.eventOpenPopup !== undefined && typeof raw.eventOpenPopup !== 'boolean') {
    issues.push({ path: `${path}.eventOpenPopup`, message: 'must be boolean or null' });
  }
  const fieldNamesRaw = requiredArray(raw, 'fieldNames', path, issues);
  const fieldNames = fieldNamesRaw.map((value, index) => {
    if (typeof value !== 'string' || !value.trim()) {
      issues.push({ path: `${path}.fieldNames[${index}]`, message: 'must be a non-empty string' });
      return '';
    }
    return value;
  }).filter(Boolean);
  const nativeAttrs = requiredRecordValue(raw.nativeAttrs, `${path}.nativeAttrs`, issues);
  const sourceAuthority = requiredRecordValue(raw.sourceAuthority, `${path}.sourceAuthority`, issues);
  const authorities = sourceAuthority.authorities;
  const expectedAuthorities = ['ir.ui.view', 'ir.model.fields', 'ir.actions.act_window'];
  const validAuthorities = Array.isArray(authorities)
    && authorities.length === 3
    && authorities.every((value, index) => value === expectedAuthorities[index]);
  if (!validAuthorities
      || sourceAuthority.kind !== 'native_calendar_view_projection'
      || sourceAuthority.projection_only !== true
      || sourceAuthority.no_business_fact_authority !== true
      || sourceAuthority.runtime_carrier !== 'ui.contract.v2.layoutContract.calendarProfile') {
    issues.push({ path: `${path}.sourceAuthority`, message: 'must bind the native calendar projection authority' });
  }
  if (!dateStart || !dateStop || !validAuthorities) return undefined;
  return {
    dateStart,
    dateStop,
    color,
    defaultScale,
    eventOpenPopup: raw.eventOpenPopup === true ? true : raw.eventOpenPopup === false ? false : null,
    fieldNames,
    nativeAttrs,
    sourceAuthority: sourceAuthority as ContractV2CalendarProfile['sourceAuthority'],
  };
}

function decodeLayoutContract(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2LayoutContract {
  rejectUnknownKeys(source, [
    'pageId', 'layoutType', 'adaptMode', 'containerTree', 'layoutHints', 'listProfile', 'calendarProfile', 'activityProfile',
    'pivotProfile', 'graphProfile',
  ], 'layoutContract', issues);
  const containerTreeRaw = Array.isArray(source.containerTree) ? source.containerTree : [];
  if (!Array.isArray(source.containerTree)) {
    issues.push({ path: 'layoutContract.containerTree', message: 'must be an array' });
  }
  const containerTree = containerTreeRaw
    .map((item, index) => decodeContainer(item, `layoutContract.containerTree[${index}]`, issues))
    .filter((item): item is ContractV2Container => Boolean(item));
  const listProfile = decodeListProfile(source.listProfile, issues);
  const calendarProfile = decodeCalendarProfile(source.calendarProfile, issues);
  return {
    pageId: requiredString(source, 'pageId', 'layoutContract', issues),
    layoutType: decodeLayoutType(requiredString(source, 'layoutType', 'layoutContract', issues), 'layoutContract.layoutType', issues),
    adaptMode: decodeAdaptMode(requiredString(source, 'adaptMode', 'layoutContract', issues), 'layoutContract.adaptMode', issues),
    containerTree,
    layoutHints: requiredRecord(source, 'layoutHints', 'layoutContract', issues),
    ...(listProfile && Object.keys(listProfile).length
      ? { listProfile }
      : {}),
    ...(calendarProfile ? { calendarProfile } : {}),
    ...(source.activityProfile !== undefined
      ? { activityProfile: decodeActivityProfile(source.activityProfile, issues) }
      : {}),
    ...(source.pivotProfile !== undefined
      ? { pivotProfile: decodeAnalysisProfile(source.pivotProfile, 'pivot', issues) }
      : {}),
    ...(source.graphProfile !== undefined
      ? { graphProfile: decodeAnalysisProfile(source.graphProfile, 'graph', issues) }
      : {}),
  };
}

function decodeFormStructureGovernanceContract(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureGovernanceContract | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['id', 'name', 'status', 'priority', 'view_type', 'version_no', 'source_kind'], path, issues);
  const id = raw.id;
  const preview = raw.source_kind === 'change_set_preview';
  if (raw.source_kind !== undefined && raw.source_kind !== 'published' && !preview) {
    issues.push({ path: `${path}.source_kind`, message: 'must be published or change_set_preview' });
  }
  const status = raw.status;
  if (status !== undefined && status !== 'draft' && status !== 'published' && status !== 'preview') {
    issues.push({ path: `${path}.status`, message: 'must be draft, published, or preview' });
  }
  if (typeof id !== 'number' || !Number.isInteger(id) || id < (preview ? 0 : 1)) {
    issues.push({ path: `${path}.id`, message: 'must be a positive published ID or a non-negative preview ID' });
  }
  const decodeOptionalInteger = (key: 'priority' | 'version_no'): number | undefined => {
    if (raw[key] === undefined) return undefined;
    if (typeof raw[key] === 'number' && Number.isInteger(raw[key])) return raw[key] as number;
    issues.push({ path: `${path}.${key}`, message: 'must be an integer' });
    return undefined;
  };
  return {
    id: typeof id === 'number' && Number.isInteger(id) ? id : 0,
    name: requiredString(raw, 'name', path, issues),
    ...(preview ? { source_kind: 'change_set_preview' as const }
      : raw.source_kind === 'published' ? { source_kind: 'published' as const } : {}),
    ...(status === 'draft' || status === 'published' || status === 'preview' ? { status } : {}),
    ...(decodeOptionalInteger('priority') !== undefined ? { priority: decodeOptionalInteger('priority') } : {}),
    ...(optionalString(raw, 'view_type') ? { view_type: optionalString(raw, 'view_type') } : {}),
    ...(decodeOptionalInteger('version_no') !== undefined ? { version_no: decodeOptionalInteger('version_no') } : {}),
  };
}

function decodeFormStructureConfiguredSection(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureConfiguredSection | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['identity', 'key', 'title', 'fields'], path, issues);
  return {
    identity: requiredString(raw, 'identity', path, issues),
    key: typeof raw.key === 'string' ? raw.key : '',
    title: requiredString(raw, 'title', path, issues),
    fields: decodeUniqueStringArray(raw.fields, `${path}.fields`, issues),
  };
}

function decodeFormStructureGovernanceSource(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureGovernanceSource | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'source', 'ownerLayer', 'businessConfigContracts', 'legacyFieldPolicyOverlay',
    'formLayoutOverlay', 'formStructureAuthority', 'formPresentationMode', 'fieldNames', 'fieldLabels',
    'fieldSemanticRoles', 'sectionSemanticRoles', 'configuredSections', 'sectionTitles',
    'fieldGroups', 'hiddenFieldNames', 'formColumns', 'groupColumns', 'groupVisibility',
    'categoryId', 'categoryCode', 'targetModel',
    'resolvedViewId', 'resolvedActionId', 'structureDiagnostics', 'compatibilityDependencies',
  ], path, issues);
  const source = requiredString(raw, 'source', path, issues);
  const businessContracts = raw.businessConfigContracts === undefined
    ? undefined
    : requiredArray(raw, 'businessConfigContracts', path, issues)
      .map((item, index) => decodeFormStructureGovernanceContract(
        item, `${path}.businessConfigContracts[${index}]`, issues,
      ))
      .filter((item): item is ContractV2FormStructureGovernanceContract => Boolean(item));
  const semanticRoleMap = (
    value: unknown,
    rolePath: string,
  ): Record<string, ContractV2CanonicalFormSemanticRole> | undefined => {
    if (value === undefined) return undefined;
    if (!isRecord(value)) {
      issues.push({ path: rolePath, message: 'must be an object' });
      return undefined;
    }
    const out: Record<string, ContractV2CanonicalFormSemanticRole> = {};
    Object.entries(value).forEach(([key, role]) => {
      const decoded = decodeFormStructureRoleName(role, `${rolePath}.${key}`, issues);
      if (!['summary', 'task', 'context', 'risk', 'relation', 'activity', 'audit'].includes(decoded)) {
        issues.push({ path: `${rolePath}.${key}`, message: 'must be a canonical semantic role' });
        return;
      }
      out[key] = decoded as ContractV2CanonicalFormSemanticRole;
    });
    return out;
  };
  const fieldGroups: Record<string, string[]> | undefined = raw.fieldGroups === undefined
    ? undefined
    : (() => {
      if (!isRecord(raw.fieldGroups)) {
        issues.push({ path: `${path}.fieldGroups`, message: 'must be an object' });
        return undefined;
      }
      return Object.fromEntries(Object.entries(raw.fieldGroups).map(([key, value]) => [
        key,
        decodeUniqueStringArray(value, `${path}.fieldGroups.${key}`, issues),
      ]));
    })();
  const configuredSections = raw.configuredSections === undefined
    ? undefined
    : requiredArray(raw, 'configuredSections', path, issues)
      .map((item, index) => decodeFormStructureConfiguredSection(
        item, `${path}.configuredSections[${index}]`, issues,
      ))
      .filter((item): item is ContractV2FormStructureConfiguredSection => Boolean(item));
  const optionalBooleanField = (key: string): boolean | undefined => {
    if (raw[key] === undefined) return undefined;
    if (typeof raw[key] === 'boolean') return raw[key] as boolean;
    issues.push({ path: `${path}.${key}`, message: 'must be a boolean' });
    return undefined;
  };
  const formColumns = raw.formColumns;
  if (formColumns !== undefined && (
    typeof formColumns !== 'number' || !Number.isInteger(formColumns) || formColumns < 1
  )) issues.push({ path: `${path}.formColumns`, message: 'must be a positive integer' });
  const categoryId = raw.categoryId;
  if (categoryId !== undefined && (
    typeof categoryId !== 'number' || !Number.isInteger(categoryId) || categoryId < 1
  )) issues.push({ path: `${path}.categoryId`, message: 'must be a positive integer' });
  const legacyFieldPolicyOverlay = optionalBooleanField('legacyFieldPolicyOverlay');
  const formLayoutOverlay = optionalBooleanField('formLayoutOverlay');
  const formPresentationMode = raw.formPresentationMode;
  if (
    formPresentationMode !== undefined
    && formPresentationMode !== 'task'
    && formPresentationMode !== 'workspace'
  ) {
    issues.push({
      path: `${path}.formPresentationMode`,
      message: 'must equal task or workspace',
    });
  }
  const fieldSemanticRoles = semanticRoleMap(raw.fieldSemanticRoles, `${path}.fieldSemanticRoles`);
  const sectionSemanticRoles = semanticRoleMap(raw.sectionSemanticRoles, `${path}.sectionSemanticRoles`);
  const resolvedIdentity: { resolvedViewId?: number; resolvedActionId?: number } = {};
  for (const key of ['resolvedViewId', 'resolvedActionId'] as const) {
    if (raw[key] === undefined) continue;
    if (typeof raw[key] !== 'number' || !Number.isInteger(raw[key]) || raw[key] < 0) {
      issues.push({ path: `${path}.${key}`, message: 'must be a nonnegative integer' });
    } else resolvedIdentity[key] = raw[key];
  }
  const diagnostics = raw.structureDiagnostics === undefined ? undefined
    : requiredArray(raw, 'structureDiagnostics', path, issues).filter((row, index) => {
      if (isRecord(row)) return true;
      issues.push({ path: `${path}.structureDiagnostics[${index}]`, message: 'must be an object' });
      return false;
    }) as ContractV2Dictionary[] | undefined;
  return {
    ...resolvedIdentity,
    ...(diagnostics ? { structureDiagnostics: diagnostics } : {}),
    ...(raw.compatibilityDependencies !== undefined
      ? { compatibilityDependencies: decodeUniqueStringArray(raw.compatibilityDependencies, `${path}.compatibilityDependencies`, issues) } : {}),
    source,
    ...(optionalString(raw, 'ownerLayer') ? { ownerLayer: optionalString(raw, 'ownerLayer') } : {}),
    ...(businessContracts ? { businessConfigContracts: businessContracts } : {}),
    ...(legacyFieldPolicyOverlay !== undefined
      ? { legacyFieldPolicyOverlay }
      : {}),
    ...(formLayoutOverlay !== undefined
      ? { formLayoutOverlay }
      : {}),
    ...(optionalString(raw, 'formStructureAuthority')
      ? { formStructureAuthority: optionalString(raw, 'formStructureAuthority') }
      : {}),
    ...(formPresentationMode === 'task' || formPresentationMode === 'workspace'
      ? { formPresentationMode }
      : {}),
    ...(raw.fieldNames !== undefined
      ? { fieldNames: decodeUniqueStringArray(raw.fieldNames, `${path}.fieldNames`, issues) }
      : {}),
    ...(raw.fieldLabels !== undefined
      ? { fieldLabels: decodeStringMap(raw.fieldLabels, `${path}.fieldLabels`, issues) }
      : {}),
    ...(fieldSemanticRoles
      ? { fieldSemanticRoles }
      : {}),
    ...(sectionSemanticRoles
      ? { sectionSemanticRoles }
      : {}),
    ...(configuredSections ? { configuredSections } : {}),
    ...(raw.sectionTitles !== undefined
      ? { sectionTitles: decodeUniqueStringArray(raw.sectionTitles, `${path}.sectionTitles`, issues) }
      : {}),
    ...(fieldGroups ? { fieldGroups } : {}),
    ...(raw.hiddenFieldNames !== undefined
      ? { hiddenFieldNames: decodeUniqueStringArray(raw.hiddenFieldNames, `${path}.hiddenFieldNames`, issues) }
      : {}),
    ...(typeof formColumns === 'number' && Number.isInteger(formColumns) && formColumns > 0
      ? { formColumns }
      : {}),
    ...(raw.groupColumns !== undefined
      ? { groupColumns: decodePositiveIntegerMap(raw.groupColumns, `${path}.groupColumns`, issues) }
      : {}),
    ...(raw.groupVisibility !== undefined
      ? { groupVisibility: decodeBooleanMap(raw.groupVisibility, `${path}.groupVisibility`, issues) }
      : {}),
    ...(typeof categoryId === 'number' && Number.isInteger(categoryId) && categoryId > 0
      ? { categoryId }
      : {}),
    ...(optionalString(raw, 'categoryCode') ? { categoryCode: optionalString(raw, 'categoryCode') } : {}),
    ...(optionalString(raw, 'targetModel') ? { targetModel: optionalString(raw, 'targetModel') } : {}),
  };
}

function decodeFormStructureSourceAuthority(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSourceAuthority | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'kind', 'runtime_carrier', 'projection_only', 'no_business_fact_authority',
    'governed_form_structure', 'governance_source',
  ], path, issues);
  const expectConst = (key: string, expected: unknown) => {
    if (raw[key] !== expected) issues.push({ path: `${path}.${key}`, message: `must equal ${String(expected)}` });
  };
  expectConst('kind', 'unified_page_contract_v2');
  expectConst('runtime_carrier', 'ui.contract.v2.form_structure_contract');
  expectConst('projection_only', true);
  expectConst('no_business_fact_authority', true);
  expectConst('governed_form_structure', true);
  const governanceSource = decodeFormStructureGovernanceSource(
    raw.governance_source, `${path}.governance_source`, issues,
  );
  if (!governanceSource) return null;
  return {
    kind: 'unified_page_contract_v2',
    runtime_carrier: 'ui.contract.v2.form_structure_contract',
    projection_only: true,
    no_business_fact_authority: true,
    governed_form_structure: true,
    governance_source: governanceSource,
  };
}

function decodeFormStructureGroup(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureGroup | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['name', 'title', 'role', 'fieldRefs', 'fieldLabels', 'columns'], path, issues);
  const columns = raw.columns;
  if (columns !== undefined && (
    typeof columns !== 'number' || !Number.isInteger(columns) || columns < 1 || columns > 24 || 24 % columns !== 0
  )) issues.push({ path: `${path}.columns`, message: 'must be an integer divisor of 24' });
  return {
    name: requiredString(raw, 'name', path, issues),
    title: requiredDisplayString(raw, 'title', path, issues),
    role: decodeFormStructureRoleName(raw.role, `${path}.role`, issues),
    fieldRefs: decodeUniqueStringArray(raw.fieldRefs, `${path}.fieldRefs`, issues),
    ...(raw.fieldLabels !== undefined
      ? { fieldLabels: decodeStringMap(raw.fieldLabels, `${path}.fieldLabels`, issues) }
      : {}),
    ...(typeof columns === 'number' && Number.isInteger(columns) && columns > 0 ? { columns } : {}),
  };
}

function decodeFormStructureSlot(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSlot | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['slot', 'title', 'role', 'readonly', 'fieldRefs', 'groups'], path, issues);
  const readonly = optionalBoolean(raw.readonly);
  if (raw.readonly !== undefined && readonly === undefined) {
    issues.push({ path: `${path}.readonly`, message: 'must be a boolean' });
  }
  const groups = raw.groups === undefined
    ? undefined
    : requiredArray(raw, 'groups', path, issues)
      .map((item, index) => decodeFormStructureGroup(item, `${path}.groups[${index}]`, issues))
      .filter((item): item is ContractV2FormStructureGroup => Boolean(item));
  return {
    slot: requiredString(raw, 'slot', path, issues),
    title: requiredDisplayString(raw, 'title', path, issues),
    role: decodeFormStructureRoleName(raw.role, `${path}.role`, issues),
    ...(readonly !== undefined ? { readonly } : {}),
    ...(raw.fieldRefs !== undefined
      ? { fieldRefs: decodeUniqueStringArray(raw.fieldRefs, `${path}.fieldRefs`, issues) }
      : {}),
    ...(groups ? { groups } : {}),
  };
}

function collectLayoutFieldCodes(containers: ContractV2Container[]): Set<string> {
  const out = new Set<string>();
  const visit = (container: ContractV2Container) => {
    if ((container.type || container.containerType).toLowerCase() === 'field' && container.fieldCode) {
      out.add(container.fieldCode);
    }
    container.widgetList.forEach((widget) => out.add(widget.fieldCode));
    container.children.forEach(visit);
  };
  containers.forEach(visit);
  return out;
}

function decodeFormStructureSurfaceAuthorization(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSurfaceAuthorization | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'capability', 'state', 'reasonCode', 'reason', 'requiredRoles', 'requiredGroups',
  ], path, issues);
  const state = raw.state;
  if (state !== 'allow' && state !== 'deny' && state !== 'pending' && state !== 'coming_soon') {
    issues.push({ path: `${path}.state`, message: 'must be one of allow, deny, pending, coming_soon' });
  }
  const out: ContractV2FormStructureSurfaceAuthorization = {
    capability: requiredString(raw, 'capability', path, issues),
    state: (state === 'allow' || state === 'deny' || state === 'pending' || state === 'coming_soon')
      ? state
      : 'deny',
  };
  if (raw.reasonCode !== undefined) out.reasonCode = optionalStringField(raw, 'reasonCode', path, issues);
  if (raw.reason !== undefined) out.reason = optionalStringField(raw, 'reason', path, issues);
  if (raw.requiredRoles !== undefined) {
    out.requiredRoles = decodeUniqueStringArray(raw.requiredRoles, `${path}.requiredRoles`, issues);
  }
  if (raw.requiredGroups !== undefined) {
    out.requiredGroups = decodeUniqueStringArray(raw.requiredGroups, `${path}.requiredGroups`, issues);
  }
  return out;
}

function decodeFormStructureSurfaceAudit(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSurfaceAudit | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['title', 'contentKind', 'sourceIdentity', 'authorization'], path, issues);
  const contentKind = raw.contentKind;
  if (contentKind !== 'collaboration-panel' && contentKind !== 'audit-timeline') {
    issues.push({ path: `${path}.contentKind`, message: 'must be collaboration-panel or audit-timeline' });
    return null;
  }
  const authorization = decodeFormStructureSurfaceAuthorization(
    raw.authorization, `${path}.authorization`, issues,
  );
  if (!authorization) return null;
  return {
    title: requiredDisplayString(raw, 'title', path, issues),
    contentKind,
    sourceIdentity: requiredString(raw, 'sourceIdentity', path, issues),
    authorization,
  };
}

function decodeFormStructureSurface(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSurface | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'surface', 'title', 'role', 'contentKind', 'sourceIdentity', 'audit',
  ], path, issues);
  const contentKind = raw.contentKind;
  if (contentKind !== 'collaboration-panel' && contentKind !== 'audit-timeline') {
    issues.push({ path: `${path}.contentKind`, message: 'must be collaboration-panel or audit-timeline' });
    return null;
  }
  const out: ContractV2FormStructureSurface = {
    surface: requiredString(raw, 'surface', path, issues),
    title: requiredDisplayString(raw, 'title', path, issues),
    role: requiredString(raw, 'role', path, issues),
    contentKind,
    sourceIdentity: requiredString(raw, 'sourceIdentity', path, issues),
  };
  if (raw.audit !== undefined) {
    const audit = decodeFormStructureSurfaceAudit(raw.audit, `${path}.audit`, issues);
    if (audit) out.audit = audit;
  }
  return out;
}

function decodeFormStructureSurfaces(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureSurface[] | undefined {
  if (raw === undefined) return undefined;
  if (!Array.isArray(raw)) {
    issues.push({ path, message: 'must be an array' });
    return undefined;
  }
  const rows = raw as unknown[];
  const out: ContractV2FormStructureSurface[] = [];
  const seen = new Set<string>();
  rows.forEach((row, index) => {
    const surface = decodeFormStructureSurface(row, `${path}[${index}]`, issues);
    if (!surface) return;
    if (seen.has(surface.surface)) {
      issues.push({ path: `${path}[${index}].surface`, message: 'must be unique' });
      return;
    }
    seen.add(surface.surface);
    out.push(surface);
  });
  return out;
}

function requiredCollaborationText(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): string {
  const value = source[key];
  if (typeof value === 'string' && value.trim()) return value.trim();
  issues.push({ path: `${path}.${key}`, message: 'must be a non-empty string' });
  return '';
}

function optionalCollaborationText(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
): string | undefined {
  if (!Object.prototype.hasOwnProperty.call(source, key)) return undefined;
  const value = source[key];
  if (typeof value === 'string' && value.trim()) return value.trim();
  issues.push({ path: `${path}.${key}`, message: 'must be a non-empty string' });
  return undefined;
}

function decodeCollaborationUiLabels(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): Record<string, string> | undefined {
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  const labels: Record<string, string> = {};
  Object.entries(raw).forEach(([key, value]) => {
    if (!key.trim() || typeof value !== 'string' || !value.trim()) {
      issues.push({ path: `${path}.${key}`, message: 'must map non-empty string keys to non-empty strings' });
      return;
    }
    labels[key] = value;
  });
  return labels;
}

function decodeCollaborationActionField(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationActionField | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['name', 'label', 'type', 'required'], path, issues);
  return {
    name: requiredString(raw, 'name', path, issues),
    label: requiredCollaborationText(raw, 'label', path, issues),
    type: requiredString(raw, 'type', path, issues),
    required: requiredBoolean(raw, 'required', path, issues, false),
  };
}

function decodeCollaborationActionPayload(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationActionPayload | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'mode', 'execute_intent', 'allows_notification_recipients',
    'activity_type_xmlid', 'fields',
  ], path, issues);
  const modeRaw = requiredString(raw, 'mode', path, issues);
  const mode = modeRaw === 'message' || modeRaw === 'note' || modeRaw === 'activity' ? modeRaw : null;
  if (!mode) issues.push({ path: `${path}.mode`, message: 'must be message, note, or activity' });
  const executeIntentRaw = requiredString(raw, 'execute_intent', path, issues);
  const executeIntent = mode === 'activity'
    ? 'chatter.activity.schedule'
    : mode === 'message' || mode === 'note'
      ? 'chatter.post'
      : '';
  if (executeIntentRaw && executeIntentRaw !== executeIntent) {
    issues.push({ path: `${path}.execute_intent`, message: `must equal ${executeIntent || '<valid action intent>'}` });
  }
  const activityTypeXmlid = optionalCollaborationText(raw, 'activity_type_xmlid', path, issues);
  const allowsNotificationRecipients = optionalBooleanField(
    raw,
    'allows_notification_recipients',
    path,
    issues,
  );
  const fields = raw.fields === undefined
    ? undefined
    : requiredArray(raw, 'fields', path, issues)
      .map((item, index) => decodeCollaborationActionField(item, `${path}.fields[${index}]`, issues))
      .filter((item): item is ContractV2CollaborationActionField => Boolean(item));
  if (!mode || !executeIntentRaw) return null;
  return {
    mode,
    execute_intent: executeIntentRaw as ContractV2CollaborationActionPayload['execute_intent'],
    ...(allowsNotificationRecipients !== undefined
      ? { allows_notification_recipients: allowsNotificationRecipients }
      : {}),
    ...(activityTypeXmlid !== undefined ? { activity_type_xmlid: activityTypeXmlid } : {}),
    ...(fields ? { fields } : {}),
  };
}

function decodeCollaborationAction(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationAction | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['key', 'label', 'kind', 'level', 'selection', 'intent', 'payload'], path, issues);
  if (raw.kind !== 'chatter') issues.push({ path: `${path}.kind`, message: 'must equal chatter' });
  if (raw.level !== 'chatter') issues.push({ path: `${path}.level`, message: 'must equal chatter' });
  const selectionRaw = requiredString(raw, 'selection', path, issues);
  if (selectionRaw && !['none', 'single', 'multi'].includes(selectionRaw)) {
    issues.push({ path: `${path}.selection`, message: 'must be none, single, or multi' });
  }
  const intentRaw = requiredString(raw, 'intent', path, issues);
  const intent = intentRaw === 'message' || intentRaw === 'note' || intentRaw === 'activity' ? intentRaw : null;
  if (!intent) issues.push({ path: `${path}.intent`, message: 'must be message, note, or activity' });
  const payload = decodeCollaborationActionPayload(raw.payload, `${path}.payload`, issues);
  if (payload && intent && payload.mode !== intent) {
    issues.push({ path: `${path}.payload.mode`, message: 'must match action intent' });
  }
  if (!intent || !selectionRaw || !payload) return null;
  return {
    key: requiredString(raw, 'key', path, issues),
    label: requiredCollaborationText(raw, 'label', path, issues),
    kind: 'chatter',
    level: 'chatter',
    selection: selectionRaw as ContractV2CollaborationAction['selection'],
    intent,
    payload,
  };
}

function decodeCollaborationChatterFeatures(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationChatterFeatures | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['message', 'note', 'activity', 'follower'], path, issues);
  const follower = optionalBooleanField(raw, 'follower', path, issues);
  return {
    message: requiredBoolean(raw, 'message', path, issues, false),
    note: requiredBoolean(raw, 'note', path, issues, false),
    activity: requiredBoolean(raw, 'activity', path, issues, false),
    ...(follower !== undefined ? { follower } : {}),
  };
}

function decodeCollaborationChatter(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationChatter | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['enabled', 'label', 'fields', 'features', 'actions'], path, issues);
  const enabled = requiredBoolean(raw, 'enabled', path, issues, false);
  const label = optionalCollaborationText(raw, 'label', path, issues);
  const fields = raw.fields === undefined
    ? undefined
    : decodeUniqueStringArray(raw.fields, `${path}.fields`, issues);
  const features = raw.features === undefined
    ? undefined
    : decodeCollaborationChatterFeatures(raw.features, `${path}.features`, issues) || undefined;
  const actions = raw.actions === undefined
    ? undefined
    : requiredArray(raw, 'actions', path, issues)
      .map((item, index) => decodeCollaborationAction(item, `${path}.actions[${index}]`, issues))
      .filter((item): item is ContractV2CollaborationAction => Boolean(item));
  if (enabled) {
    if (!label) issues.push({ path: `${path}.label`, message: 'is required when enabled' });
    if (!features) issues.push({ path: `${path}.features`, message: 'is required when enabled' });
    if (!actions) issues.push({ path: `${path}.actions`, message: 'is required when enabled' });
  }
  return {
    enabled,
    ...(label !== undefined ? { label } : {}),
    ...(fields !== undefined ? { fields } : {}),
    ...(features ? { features } : {}),
    ...(actions ? { actions } : {}),
  };
}

function decodeCollaborationFileTransfer(
  raw: unknown,
  expectedIntent: 'file.upload' | 'file.download',
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationFileTransfer | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['intent', 'enabled', 'max_bytes', 'accepted_types'], path, issues);
  const intent = requiredString(raw, 'intent', path, issues);
  if (intent && intent !== expectedIntent) {
    issues.push({ path: `${path}.intent`, message: `must equal ${expectedIntent}` });
  }
  const enabled = optionalBooleanField(raw, 'enabled', path, issues);
  let maxBytes: number | undefined;
  if (raw.max_bytes !== undefined) {
    if (typeof raw.max_bytes !== 'number' || !Number.isInteger(raw.max_bytes) || raw.max_bytes <= 0) {
      issues.push({ path: `${path}.max_bytes`, message: 'must be a positive integer' });
    } else {
      maxBytes = raw.max_bytes;
    }
  }
  const acceptedTypes = raw.accepted_types === undefined
    ? undefined
    : decodeUniqueStringArray(raw.accepted_types, `${path}.accepted_types`, issues);
  if (!intent) return null;
  return {
    intent: intent as ContractV2CollaborationFileTransfer['intent'],
    ...(enabled !== undefined ? { enabled } : {}),
    ...(maxBytes !== undefined ? { max_bytes: maxBytes } : {}),
    ...(acceptedTypes !== undefined ? { accepted_types: acceptedTypes } : {}),
  };
}

function decodeCollaborationAttachments(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationAttachments | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['enabled', 'label', 'field', 'upload', 'download', 'ui_labels'], path, issues);
  const enabled = requiredBoolean(raw, 'enabled', path, issues, false);
  const label = optionalCollaborationText(raw, 'label', path, issues);
  const field = optionalCollaborationText(raw, 'field', path, issues);
  const upload = raw.upload === undefined
    ? undefined
    : decodeCollaborationFileTransfer(raw.upload, 'file.upload', `${path}.upload`, issues) || undefined;
  const download = raw.download === undefined
    ? undefined
    : decodeCollaborationFileTransfer(raw.download, 'file.download', `${path}.download`, issues) || undefined;
  const uiLabels = decodeCollaborationUiLabels(raw.ui_labels, `${path}.ui_labels`, issues);
  if (enabled) {
    if (!label) issues.push({ path: `${path}.label`, message: 'is required when enabled' });
    if (!upload) issues.push({ path: `${path}.upload`, message: 'is required when enabled' });
    if (!download) issues.push({ path: `${path}.download`, message: 'is required when enabled' });
    if (!uiLabels) issues.push({ path: `${path}.ui_labels`, message: 'is required when enabled' });
  }
  return {
    enabled,
    ...(label !== undefined ? { label } : {}),
    ...(field !== undefined ? { field } : {}),
    ...(upload ? { upload } : {}),
    ...(download ? { download } : {}),
    ...(uiLabels ? { ui_labels: uiLabels } : {}),
  };
}

function decodeCollaborationFollowerAction(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationFollowerAction | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['label', 'enabled'], path, issues);
  return {
    label: requiredCollaborationText(raw, 'label', path, issues),
    enabled: requiredBoolean(raw, 'enabled', path, issues, false),
  };
}

function decodeCollaborationFollowers(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationFollowers | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['enabled', 'label', 'list_intent', 'update_intent', 'actions'], path, issues);
  const enabled = requiredBoolean(raw, 'enabled', path, issues, false);
  const label = optionalCollaborationText(raw, 'label', path, issues);
  const listIntent = optionalStringField(raw, 'list_intent', path, issues);
  const updateIntent = optionalStringField(raw, 'update_intent', path, issues);
  if (listIntent !== undefined && listIntent !== 'chatter.followers.list') {
    issues.push({ path: `${path}.list_intent`, message: 'must equal chatter.followers.list' });
  }
  if (updateIntent !== undefined && updateIntent !== 'chatter.followers.update') {
    issues.push({ path: `${path}.update_intent`, message: 'must equal chatter.followers.update' });
  }
  const actions = raw.actions === undefined ? undefined : optionalRecord(raw, 'actions', path, issues);
  let follow: ContractV2CollaborationFollowerAction | null = null;
  let unfollow: ContractV2CollaborationFollowerAction | null = null;
  if (actions) {
    rejectUnknownKeys(actions, ['follow', 'unfollow'], `${path}.actions`, issues);
    follow = decodeCollaborationFollowerAction(actions.follow, `${path}.actions.follow`, issues);
    unfollow = decodeCollaborationFollowerAction(actions.unfollow, `${path}.actions.unfollow`, issues);
  }
  if (enabled) {
    if (!label) issues.push({ path: `${path}.label`, message: 'is required when enabled' });
    if (!follow || !unfollow) issues.push({ path: `${path}.actions`, message: 'requires follow and unfollow when enabled' });
  }
  return {
    enabled,
    ...(label !== undefined ? { label } : {}),
    ...(listIntent !== undefined ? { list_intent: listIntent as 'chatter.followers.list' } : {}),
    ...(updateIntent !== undefined ? { update_intent: updateIntent as 'chatter.followers.update' } : {}),
    ...(follow && unfollow ? { actions: { follow, unfollow } } : {}),
  };
}

function decodeCollaborationTimeline(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationTimeline | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'enabled', 'intent', 'include_audit', 'page_size', 'scopes', 'default_scope',
  ], path, issues);
  const intent = requiredString(raw, 'intent', path, issues);
  if (intent && intent !== 'chatter.timeline') issues.push({ path: `${path}.intent`, message: 'must equal chatter.timeline' });
  const pageSize = raw.page_size;
  if (typeof pageSize !== 'number' || !Number.isInteger(pageSize) || pageSize < 1 || pageSize > 120) {
    issues.push({ path: `${path}.page_size`, message: 'must be an integer between 1 and 120' });
  }
  const scopes = decodeUniqueStringArray(raw.scopes, `${path}.scopes`, issues);
  const allowedScopes = new Set(['activity', 'todo', 'attachments', 'audit']);
  scopes.forEach((scope) => {
    if (!allowedScopes.has(scope)) issues.push({ path: `${path}.scopes`, message: `unknown scope ${scope}` });
  });
  if (!scopes.length) issues.push({ path: `${path}.scopes`, message: 'must declare at least one scope' });
  const defaultScope = requiredString(raw, 'default_scope', path, issues);
  if (defaultScope && !allowedScopes.has(defaultScope)) {
    issues.push({ path: `${path}.default_scope`, message: 'must be activity, todo, attachments, or audit' });
  } else if (defaultScope && !scopes.includes(defaultScope)) {
    issues.push({ path: `${path}.default_scope`, message: 'must be included in scopes' });
  }
  return {
    enabled: requiredBoolean(raw, 'enabled', path, issues, false),
    intent: intent as 'chatter.timeline',
    include_audit: requiredBoolean(raw, 'include_audit', path, issues, false),
    page_size: typeof pageSize === 'number' ? pageSize : 0,
    scopes: scopes as ContractV2CollaborationTimeline['scopes'],
    default_scope: defaultScope as ContractV2CollaborationTimeline['default_scope'],
  };
}

function decodeCollaborationEvents(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationEvents | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'enabled', 'mode', 'intent', 'interval_ms', 'initial_cursor',
    'pause_when_hidden', 'signal_kind',
  ], path, issues);
  const mode = requiredString(raw, 'mode', path, issues);
  if (mode && mode !== 'poll') issues.push({ path: `${path}.mode`, message: 'must equal poll' });
  const intent = requiredString(raw, 'intent', path, issues);
  if (intent && intent !== 'chatter.events.poll') {
    issues.push({ path: `${path}.intent`, message: 'must equal chatter.events.poll' });
  }
  const intervalMs = raw.interval_ms;
  if (
    typeof intervalMs !== 'number'
    || !Number.isInteger(intervalMs)
    || intervalMs < 1000
    || intervalMs > 60000
  ) {
    issues.push({ path: `${path}.interval_ms`, message: 'must be an integer between 1000 and 60000' });
  }
  const initialCursor = raw.initial_cursor;
  if (
    typeof initialCursor !== 'number'
    || !Number.isInteger(initialCursor)
    || initialCursor < 0
  ) {
    issues.push({ path: `${path}.initial_cursor`, message: 'must be a non-negative integer' });
  }
  const signalKind = requiredString(raw, 'signal_kind', path, issues);
  if (signalKind && signalKind !== 'timeline_refresh') {
    issues.push({ path: `${path}.signal_kind`, message: 'must equal timeline_refresh' });
  }
  return {
    enabled: requiredBoolean(raw, 'enabled', path, issues, false),
    mode: mode as 'poll',
    intent: intent as 'chatter.events.poll',
    interval_ms: typeof intervalMs === 'number' ? intervalMs : 0,
    initial_cursor: typeof initialCursor === 'number' ? initialCursor : 0,
    pause_when_hidden: requiredBoolean(raw, 'pause_when_hidden', path, issues, false),
    signal_kind: signalKind as 'timeline_refresh',
  };
}

function decodeCollaborationSourceAuthority(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationSourceAuthority | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'kind', 'authorities', 'projection_only', 'rebuildable',
    'no_business_fact_authority', 'runtime_carrier',
  ], path, issues);
  const authorities = decodeUniqueStringArray(raw.authorities, `${path}.authorities`, issues);
  const allowedAuthorities = new Set([
    'mail.thread', 'mail.followers', 'mail.activity', 'ir.attachment', 'ir.rule', 'bus.bus',
    'extension_hook',
  ]);
  authorities.forEach((authority) => {
    if (!allowedAuthorities.has(authority)) issues.push({ path: `${path}.authorities`, message: `unknown authority ${authority}` });
  });
  if (raw.kind !== 'ui_contract_v2_collaboration_projection') {
    issues.push({ path: `${path}.kind`, message: 'must equal ui_contract_v2_collaboration_projection' });
  }
  if (raw.projection_only !== true) issues.push({ path: `${path}.projection_only`, message: 'must equal true' });
  if (raw.rebuildable !== true) issues.push({ path: `${path}.rebuildable`, message: 'must equal true' });
  if (raw.no_business_fact_authority !== true) issues.push({ path: `${path}.no_business_fact_authority`, message: 'must equal true' });
  if (raw.runtime_carrier !== 'ui.contract.v2.collaboration') {
    issues.push({ path: `${path}.runtime_carrier`, message: 'must equal ui.contract.v2.collaboration' });
  }
  return {
    kind: 'ui_contract_v2_collaboration_projection',
    authorities: authorities as ContractV2CollaborationSourceAuthority['authorities'],
    projection_only: true,
    rebuildable: true,
    no_business_fact_authority: true,
    runtime_carrier: 'ui.contract.v2.collaboration',
  };
}

function decodeCollaborationContract(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2CollaborationContract | undefined {
  if (raw === undefined) return undefined;
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'user_search_intent', 'chatter', 'attachments', 'followers', 'timeline', 'events', 'sourceAuthority',
  ], path, issues);
  const userSearchIntent = optionalStringField(raw, 'user_search_intent', path, issues);
  if (userSearchIntent !== undefined && userSearchIntent !== 'collaboration.users.search') {
    issues.push({ path: `${path}.user_search_intent`, message: 'must equal collaboration.users.search' });
  }
  const chatter = raw.chatter === undefined
    ? undefined
    : decodeCollaborationChatter(raw.chatter, `${path}.chatter`, issues) || undefined;
  const attachments = raw.attachments === undefined
    ? undefined
    : decodeCollaborationAttachments(raw.attachments, `${path}.attachments`, issues) || undefined;
  const followers = raw.followers === undefined
    ? undefined
    : decodeCollaborationFollowers(raw.followers, `${path}.followers`, issues) || undefined;
  const timeline = decodeCollaborationTimeline(raw.timeline, `${path}.timeline`, issues);
  const events = decodeCollaborationEvents(raw.events, `${path}.events`, issues);
  const sourceAuthority = decodeCollaborationSourceAuthority(raw.sourceAuthority, `${path}.sourceAuthority`, issues);
  if (!chatter?.enabled && !attachments?.enabled) {
    issues.push({ path, message: 'must enable chatter or attachments' });
  }
  if (chatter?.enabled && userSearchIntent !== 'collaboration.users.search') {
    issues.push({ path: `${path}.user_search_intent`, message: 'is required when chatter is enabled' });
  }
  if (timeline?.enabled && events?.enabled !== true) {
    issues.push({ path: `${path}.events`, message: 'must be enabled when timeline is enabled' });
  }
  if (timeline?.scopes.includes('attachments') && attachments?.enabled !== true) {
    issues.push({
      path: `${path}.timeline.scopes`,
      message: 'must not include attachments without an enabled attachments contract',
    });
  }
  if (!timeline || !events || !sourceAuthority) return undefined;
  return {
    ...(userSearchIntent === 'collaboration.users.search' ? { user_search_intent: userSearchIntent } : {}),
    ...(chatter ? { chatter } : {}),
    ...(attachments ? { attachments } : {}),
    ...(followers ? { followers } : {}),
    timeline,
    events,
    sourceAuthority,
  };
}

const FORM_STRUCTURE_SOURCES = [
  'native_view', 'business_orchestration', 'entry_semantic_surface',
] as const;
const FORM_STRUCTURE_AUTHORITIES = ['container_tree', 'native_form_slots', 'task_sections'] as const;

function decodeFormStructureSource(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2FormStructureSource {
  const value = asString(raw);
  if (!(FORM_STRUCTURE_SOURCES as readonly string[]).includes(value)) {
    issues.push({
      path: `${path}.structureSource`,
      message: `must equal one of ${FORM_STRUCTURE_SOURCES.join(' / ')}`,
    });
    return 'native_view';
  }
  return value as ContractV2FormStructureSource;
}

function decodeFormStructureAuthority(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2FormStructureAuthority {
  const value = asString(raw);
  if (!(FORM_STRUCTURE_AUTHORITIES as readonly string[]).includes(value)) {
    issues.push({
      path: `${path}.structureAuthority`,
      message: `must equal one of ${FORM_STRUCTURE_AUTHORITIES.join(' / ')}`,
    });
    // Never fabricate a container-tree claim from an undecodable authority.
    return 'task_sections';
  }
  return value as ContractV2FormStructureAuthority;
}

function decodeFormStructureContract(
  raw: unknown,
  pageInfo: ContractV2PageInfo,
  layoutContract: ContractV2LayoutContract,
  issues: DecodeIssue[],
): ContractV2FormStructureContract | undefined {
  if (raw === undefined) return undefined;
  const path = '$.formStructureContract';
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  rejectUnknownKeys(raw, [
    'source', 'structureVersion', 'model', 'viewType', 'mode', 'presentationMode',
    'structureSource', 'structureAuthority', 'columns',
    'objectProfile', 'navigation', 'sourceSectionTitles', 'fieldLabels', 'slots', 'fieldRoles', 'fieldOwnership',
    'surfaces', 'sourceAuthority',
  ], path, issues);
  if (raw.source !== 'ui.contract.v2.form_structure_contract') {
    issues.push({ path: `${path}.source`, message: 'must equal ui.contract.v2.form_structure_contract' });
  }
  const structureVersion = raw.structureVersion;
  if (structureVersion !== '1.0' && structureVersion !== '1.1') {
    issues.push({ path: `${path}.structureVersion`, message: 'must equal 1.0 or 1.1' });
  }
  const model = requiredString(raw, 'model', path, issues);
  if (model && model !== pageInfo.model) issues.push({ path: `${path}.model`, message: 'must match pageInfo.model' });
  if (raw.viewType !== 'form') issues.push({ path: `${path}.viewType`, message: 'must equal form' });
  const presentationMode = raw.presentationMode;
  if (structureVersion === '1.1' && presentationMode !== 'task' && presentationMode !== 'workspace') {
    issues.push({ path: `${path}.presentationMode`, message: 'must equal task or workspace' });
  }
  if (structureVersion === '1.0' && presentationMode !== undefined) {
    issues.push({ path: `${path}.presentationMode`, message: 'requires structureVersion 1.1' });
  }
  const columns = raw.columns;
  if (columns !== undefined && (
    typeof columns !== 'number' || !Number.isInteger(columns) || columns < 1 || columns > 24 || 24 % columns !== 0
  )) issues.push({ path: `${path}.columns`, message: 'must be an integer divisor of 24' });
  const objectProfileRaw = requiredRecord(raw, 'objectProfile', path, issues);
  rejectUnknownKeys(objectProfileRaw, ['model', 'kind', 'factAuthority'], `${path}.objectProfile`, issues);
  const objectProfileModel = requiredString(objectProfileRaw, 'model', `${path}.objectProfile`, issues);
  if (objectProfileModel && objectProfileModel !== model) {
    issues.push({ path: `${path}.objectProfile.model`, message: 'must match formStructureContract.model' });
  }
  if (objectProfileRaw.kind !== 'business_form') {
    issues.push({ path: `${path}.objectProfile.kind`, message: 'must equal business_form' });
  }
  const navigationRaw = requiredRecord(raw, 'navigation', path, issues);
  rejectUnknownKeys(navigationRaw, ['title'], `${path}.navigation`, issues);
  const slots = requiredArray(raw, 'slots', path, issues)
    .map((item, index) => decodeFormStructureSlot(item, `${path}.slots[${index}]`, issues))
    .filter((item): item is ContractV2FormStructureSlot => Boolean(item));
  const structureSource = decodeFormStructureSource(raw.structureSource, path, issues);
  const structureAuthority = decodeFormStructureAuthority(raw.structureAuthority, path, issues);
  if (!slots.length && structureAuthority !== 'container_tree') {
    issues.push({ path: `${path}.slots`, message: 'must contain at least one slot' });
  }
  if (structureAuthority === 'container_tree'
    && (slots.length || raw.columns !== undefined || Object.keys(isRecord(raw.fieldRoles) ? raw.fieldRoles : {}).length)) {
    issues.push({ path, message: 'structureAuthority=container_tree forbids independent structural slots, columns and field membership' });
  }
  const slotNames = new Set<string>();
  const groupNamesBySlot = new Map<string, Set<string>>();
  const referencedFields = new Set<string>();
  slots.forEach((slot, slotIndex) => {
    if (slotNames.has(slot.slot)) issues.push({ path: `${path}.slots[${slotIndex}].slot`, message: 'must be unique' });
    slotNames.add(slot.slot);
    const groups = new Set<string>();
    (slot.fieldRefs || []).forEach((fieldCode) => referencedFields.add(fieldCode));
    (slot.groups || []).forEach((group, groupIndex) => {
      if (groups.has(group.name)) {
        issues.push({ path: `${path}.slots[${slotIndex}].groups[${groupIndex}].name`, message: 'must be unique within slot' });
      }
      groups.add(group.name);
      group.fieldRefs.forEach((fieldCode) => referencedFields.add(fieldCode));
    });
    groupNamesBySlot.set(slot.slot, groups);
  });
  const fieldRolesRaw = requiredRecord(raw, 'fieldRoles', path, issues);
  const fieldRoles: Record<string, ContractV2FormStructureRole> = {};
  Object.entries(fieldRolesRaw).forEach(([fieldCode, roleRaw]) => {
    if (!fieldCode.trim()) {
      issues.push({ path: `${path}.fieldRoles`, message: 'contains a blank field identity' });
      return;
    }
    const role = decodeFormStructureRole(roleRaw, `${path}.fieldRoles.${fieldCode}`, issues);
    if (!role) return;
    fieldRoles[fieldCode] = role;
    if (!slotNames.has(role.slot)) {
      issues.push({ path: `${path}.fieldRoles.${fieldCode}.slot`, message: `references unknown slot ${role.slot}` });
    } else {
      const validGroups = groupNamesBySlot.get(role.slot) || new Set<string>();
      if (role.group !== role.slot && !validGroups.has(role.group)) {
        issues.push({ path: `${path}.fieldRoles.${fieldCode}.group`, message: `references unknown group ${role.group}` });
      }
    }
    if (!referencedFields.has(fieldCode)) {
      issues.push({ path: `${path}.fieldRoles.${fieldCode}`, message: 'is not referenced by a slot or group' });
    }
  });
  referencedFields.forEach((fieldCode) => {
    if (!fieldRoles[fieldCode]) issues.push({ path: `${path}.fieldRoles.${fieldCode}`, message: 'is required' });
  });
  const layoutFields = collectLayoutFieldCodes(layoutContract.containerTree);
  referencedFields.forEach((fieldCode) => {
    if (!layoutFields.has(fieldCode)) {
      issues.push({ path: `${path}.slots`, message: `references field not projected by layout: ${fieldCode}` });
    }
  });
  const sourceAuthority = decodeFormStructureSourceAuthority(
    raw.sourceAuthority, `${path}.sourceAuthority`, issues,
  );
  if (!sourceAuthority) return undefined;
  const fieldOwnership = decodeFieldOwnership(raw.fieldOwnership, issues);
  return {
    source: 'ui.contract.v2.form_structure_contract',
    structureVersion: structureVersion === '1.1' ? '1.1' : '1.0',
    model,
    viewType: 'form',
    mode: requiredString(raw, 'mode', path, issues),
    // Version 1.0 predates formal presentation authority. It is explicitly
    // normalized to the conservative workspace path; new 1.1 structures must
    // declare their authority above.
    presentationMode: structureVersion === '1.1' && presentationMode === 'task' ? 'task' : 'workspace',
    structureSource,
    structureAuthority,
    ...(typeof columns === 'number' && Number.isInteger(columns) && columns > 0 ? { columns } : {}),
    objectProfile: {
      model: objectProfileModel,
      kind: 'business_form',
      factAuthority: requiredString(objectProfileRaw, 'factAuthority', `${path}.objectProfile`, issues),
    },
    navigation: { title: requiredDisplayString(navigationRaw, 'title', `${path}.navigation`, issues) },
    ...(raw.sourceSectionTitles !== undefined
      ? { sourceSectionTitles: decodeUniqueStringArray(raw.sourceSectionTitles, `${path}.sourceSectionTitles`, issues) }
      : {}),
    ...(raw.fieldLabels !== undefined
      ? { fieldLabels: decodeStringMap(raw.fieldLabels, `${path}.fieldLabels`, issues) }
      : {}),
    slots,
    fieldRoles,
    ...(fieldOwnership ? { fieldOwnership } : {}),
    ...(() => {
      const surfaces = decodeFormStructureSurfaces(raw.surfaces, `${path}.surfaces`, issues);
      return surfaces === undefined ? {} : { surfaces };
    })(),
    sourceAuthority,
  };
}

function decodeActionSelection(
  value: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2ActionSelection | undefined {
  if (value === undefined) return undefined;
  if (value === 'none') return 'none';
  if (value === 'single') return 'single';
  if (value === 'multi') return 'multi';
  issues.push({ path, message: 'must be none, single, or multi' });
  return undefined;
}

function decodeActionRule(
  raw: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2ActionRule | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'action rule must be an object' });
    return null;
  }
  const actionId = requiredString(raw, 'actionId', path, issues);
  if (!actionId) return null;
  const target = optionalRecord(raw, 'target', path, issues);
  const button = optionalRecord(raw, 'button', path, issues);
  const visible = optionalRecord(raw, 'visible', path, issues);
  const modifiers = optionalRecord(raw, 'modifiers', path, issues);
  const presentation = optionalRecord(raw, 'presentation', path, issues);
  const actionSafety = optionalRecord(raw, 'actionSafety', path, issues);
  const refreshPolicy = optionalRecord(raw, 'refreshPolicy', path, issues);
  const requiredParamKeys = ['required_params', 'requiredParams'].filter(key => Object.prototype.hasOwnProperty.call(raw, key));
  const requiredParams = [...new Set(requiredParamKeys.flatMap(key =>
    decodeUniqueStringArray(raw[key], `${path}.${key}`, issues),
  ))];
  const requiresReason = optionalBooleanField(raw, 'requires_reason', path, issues);
  const requiresReasonAlias = optionalBooleanField(raw, 'requiresReason', path, issues);
  const submitPolicy = optionalRecord(raw, 'submitPolicy', path, issues);
  const tracePolicy = optionalRecord(raw, 'tracePolicy', path, issues);
  const sourceTrace = optionalRecordArray(raw, 'sourceTrace', path, issues);
  const permissionConstraints = optionalRecord(raw, 'permissionConstraints', path, issues);
  const nativeIdentity = raw.nativeIdentity === undefined
    ? undefined
    : decodeNativeOccurrenceIdentity(
      raw.nativeIdentity,
      `${path}.nativeIdentity`,
      issues,
      new Set<ContractV2NativeOccurrenceKind>(['button']),
    );
  const allowed = optionalBooleanField(raw, 'allowed', path, issues);
  const enabled = optionalBooleanField(raw, 'enabled', path, issues);
  const disabled = optionalBooleanField(raw, 'disabled', path, issues);
  const entitlementEvaluated = optionalBooleanField(raw, 'entitlementEvaluated', path, issues);
  const authorizationAllowed = optionalBooleanField(raw, 'authorizationAllowed', path, issues);
  const businessAvailable = optionalBooleanField(raw, 'businessAvailable', path, issues);
  const executionScope = optionalString(raw, 'executionScope');
  if (executionScope && !['record', 'recordset', 'navigation', 'context'].includes(executionScope)) {
    issues.push({ path: `${path}.executionScope`, message: 'must be record, recordset, navigation, or context' });
  }
  const selection = decodeActionSelection(raw.selection, `${path}.selection`, issues);
  const visibleProfiles = Object.prototype.hasOwnProperty.call(raw, 'visibleProfiles')
    ? decodeUniqueStringArray(raw.visibleProfiles, `${path}.visibleProfiles`, issues)
    : undefined;
  const presentationPriority = raw.presentationPriority;
  if (presentationPriority !== undefined && (
    typeof presentationPriority !== 'number' || !Number.isInteger(presentationPriority)
  )) issues.push({ path: `${path}.presentationPriority`, message: 'must be an integer' });
  const actionSemantics = normalizeActionSemantics({
    actionId, backendIdentity: optionalString(raw, 'backendIdentity'),
    actionSemantics: raw.actionSemantics, intent: optionalString(raw, 'intent'), target,
    visibleProfiles,
  });
  const reasonMessage = optionalStringField(raw, 'reasonMessage', path, issues);
  if (reasonMessage && !optionalString(raw, 'reasonCode')) issues.push({ path: `${path}.reasonMessage`, message: 'requires its declared reasonCode' });
  return {
    ...(reasonMessage !== undefined ? { reasonMessage } : {}),
    ...(executionScope ? { executionScope } : {}),
    ...(selection ? { selection } : {}),
    actionId,
    ...(actionSemantics ? { actionSemantics } : {}),
    ...(raw.actionSemantics !== undefined && !actionSemantics ? { actionSemanticsInvalid: true } : {}),
    ...(optionalString(raw, 'backendIdentity') ? { backendIdentity: optionalString(raw, 'backendIdentity') } : {}),
    ...(nativeIdentity && Object.keys(nativeIdentity).length ? { nativeIdentity } : {}),
    triggerType: decodeTriggerType(requiredString(raw, 'triggerType', path, issues), `${path}.triggerType`, issues),
    sourceWidgetId: requiredString(raw, 'sourceWidgetId', path, issues),
    targetIds: decodeUniqueStringArray(raw.targetIds, `${path}.targetIds`, issues),
    dispatchMode: decodeDispatchMode(requiredString(raw, 'dispatchMode', path, issues), `${path}.dispatchMode`, issues),
    targetScope: decodeTargetScope(requiredString(raw, 'targetScope', path, issues), `${path}.targetScope`, issues),
    refreshMode: decodeRefreshMode(requiredString(raw, 'refreshMode', path, issues), `${path}.refreshMode`, issues),
    ...(optionalString(raw, 'actionKey') ? { actionKey: optionalString(raw, 'actionKey') } : {}),
    ...(optionalString(raw, 'label') ? { label: optionalString(raw, 'label') } : {}),
    ...(optionalString(raw, 'intent') ? { intent: optionalString(raw, 'intent') } : {}),
    ...(target && Object.keys(target).length ? { target } : {}),
    ...(button && Object.keys(button).length ? { button } : {}),
    ...(visible && Object.keys(visible).length ? { visible } : {}),
    ...(modifiers && Object.keys(modifiers).length ? { modifiers } : {}),
    ...(Object.prototype.hasOwnProperty.call(raw, 'invisible') ? { invisible: raw.invisible } : {}),
    ...(allowed !== undefined ? { allowed } : {}),
    ...(enabled !== undefined ? { enabled } : {}),
    ...(disabled !== undefined ? { disabled } : {}),
    ...(visibleProfiles !== undefined ? { visibleProfiles } : {}),
    ...(presentation && Object.keys(presentation).length ? { presentation } : {}),
    ...(actionSafety && Object.keys(actionSafety).length ? { actionSafety } : {}),
    ...(refreshPolicy && Object.keys(refreshPolicy).length ? { refreshPolicy } : {}),
    ...(requiredParamKeys.length ? { required_params: requiredParams } : {}),
    ...(requiresReason !== undefined || requiresReasonAlias !== undefined
      ? { requires_reason: requiresReason === true || requiresReasonAlias === true } : {}),
    ...(submitPolicy && Object.keys(submitPolicy).length ? { submitPolicy } : {}),
    ...(tracePolicy && Object.keys(tracePolicy).length ? { tracePolicy } : {}),
    ...(sourceTrace?.length ? { sourceTrace } : {}),
    ...(optionalString(raw, 'presentationAuthority') ? { presentationAuthority: optionalString(raw, 'presentationAuthority') } : {}),
    ...(typeof presentationPriority === 'number' && Number.isInteger(presentationPriority)
      ? { presentationPriority }
      : {}),
    ...(optionalString(raw, 'sourceActionKey') ? { sourceActionKey: optionalString(raw, 'sourceActionKey') } : {}),
    ...(optionalString(raw, 'sourceChannel') ? { sourceChannel: optionalString(raw, 'sourceChannel') } : {}),
    ...(permissionConstraints && Object.keys(permissionConstraints).length ? { permissionConstraints } : {}),
    ...(optionalString(raw, 'reasonCode') ? { reasonCode: optionalString(raw, 'reasonCode') } : {}),
    ...(entitlementEvaluated !== undefined ? { entitlementEvaluated } : {}),
    ...(authorizationAllowed !== undefined ? { authorizationAllowed } : {}),
    ...(businessAvailable !== undefined ? { businessAvailable } : {}),
  };
}

export function decodeContractV2ActionRule(value: unknown): ContractV2ActionRule {
  const issues: DecodeIssue[] = [];
  const decoded = decodeActionRule(value, 'actionRule', issues);
  if (!decoded || issues.length) throw new ContractV2DecodeError(issues);
  return decoded;
}

function decodeActionContract(
  source: ContractV2Dictionary,
  issues: DecodeIssue[],
): ContractV2ActionContract {
  rejectUnknownKeys(source, [
    'actionRuleList', 'dependencyGraph', 'deletePolicy', 'surfacePolicies', 'identityPolicy', 'primaryResolution',
  ], 'actionContract', issues);
  const actionRuleListRaw = Array.isArray(source.actionRuleList) ? source.actionRuleList : [];
  if (!Array.isArray(source.actionRuleList)) {
    issues.push({ path: 'actionContract.actionRuleList', message: 'must be an array' });
  }
  const actionRuleList = actionRuleListRaw
    .map((item, index) => decodeActionRule(
      item,
      `actionContract.actionRuleList[${index}]`,
      issues,
    ))
    .filter((item): item is ContractV2ActionRule => Boolean(item));
  const dependencyGraphRaw = requiredRecord(source, 'dependencyGraph', 'actionContract', issues);
  const dependencyGraph = Object.entries(dependencyGraphRaw).reduce<Record<string, string[]>>((acc, [key, value]) => {
    acc[key] = decodeUniqueStringArray(value, `actionContract.dependencyGraph.${key}`, issues);
    return acc;
  }, {});
  const primaryResolution = optionalRecord(source, 'primaryResolution', 'actionContract', issues);
  const identityPolicy = optionalRecord(source, 'identityPolicy', 'actionContract', issues);
  const deletePolicy = optionalRecord(source, 'deletePolicy', 'actionContract', issues);
  const surfacePolicies = optionalRecord(source, 'surfacePolicies', 'actionContract', issues);
  return {
    actionRuleList,
    dependencyGraph,
    ...(primaryResolution && Object.keys(primaryResolution).length
      ? { primaryResolution }
      : {}),
    ...(identityPolicy && Object.keys(identityPolicy).length
      ? { identityPolicy }
      : {}),
    ...(deletePolicy && Object.keys(deletePolicy).length
      ? { deletePolicy }
      : {}),
    ...(surfacePolicies && Object.keys(surfacePolicies).length
      ? { surfacePolicies }
      : {}),
  };
}

function decodeRowsMap(value: unknown, path: string, issues: DecodeIssue[]): Record<string, unknown[]> {
  const rows = isRecord(value) ? value as ContractV2Dictionary : {};
  if (!isRecord(value)) issues.push({ path, message: 'must be an object' });
  return Object.entries(rows).reduce<Record<string, unknown[]>>((acc, [key, item]) => {
    if (!Array.isArray(item)) issues.push({ path: `${path}.${key}`, message: 'must be an array' });
    acc[key] = Array.isArray(item) ? item : [];
    return acc;
  }, {});
}

function decodeDataSources(value: unknown, path: string, issues: DecodeIssue[]): Record<string, ContractV2Dictionary> {
  const rows = isRecord(value) ? value as ContractV2Dictionary : {};
  if (!isRecord(value)) issues.push({ path, message: 'must be an object' });
  return Object.entries(rows).reduce<Record<string, ContractV2Dictionary>>((acc, [key, item]) => {
    if (!isRecord(item)) issues.push({ path: `${path}.${key}`, message: 'must be an object' });
    acc[key] = isRecord(item) ? item : {};
    return acc;
  }, {});
}

function decodeVisibleFields(value: unknown, path: string, issues: DecodeIssue[]): ContractV2VisibleFields | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const fields = decodeUniqueStringArray(row.fields, `${path}.fields`, issues);
  if (!fields.length) {
    if (Object.keys(row).length) {
      issues.push({ path: `${path}.fields`, message: 'must be a non-empty string array' });
    }
    return undefined;
  }
  const sourceAuthority = optionalRecord(row, 'sourceAuthority', path, issues);
  return {
    fields,
    ...(sourceAuthority && Object.keys(sourceAuthority).length ? { sourceAuthority } : {}),
  };
}

function decodeFieldGroups(value: unknown, path: string, issues: DecodeIssue[]): ContractV2FieldGroups | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path, message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const rawGroups = Array.isArray(row.groups) ? row.groups : [];
  const groups = rawGroups
    .map((item, index) => {
      if (!isRecord(item)) issues.push({ path: `${path}.groups[${index}]`, message: 'must be an object' });
      return isRecord(item) ? item : {};
    })
    .filter((item) => Object.keys(item).length > 0);
  if (!groups.length) {
    if (Object.keys(row).length) {
      issues.push({ path: `${path}.groups`, message: 'must be a non-empty object array' });
    }
    return undefined;
  }
  const sourceAuthority = optionalRecord(row, 'sourceAuthority', path, issues);
  return {
    groups,
    ...(sourceAuthority && Object.keys(sourceAuthority).length ? { sourceAuthority } : {}),
  };
}

function decodeSourceContext(value: unknown, issues: DecodeIssue[]): ContractV2SourceContext | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: 'dataContract.dataMeta.sourceContext', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const allowed = new Set(['context', 'domain', 'contextRaw', 'domainRaw', 'renderProfile', 'order', 'limit', 'formViewId']);
  Object.keys(row).filter((key) => !allowed.has(key)).forEach((key) => {
    issues.push({ path: `dataContract.dataMeta.sourceContext.${key}`, message: 'is not allowed' });
  });
  const context = optionalRecord(row, 'context', 'dataContract.dataMeta.sourceContext', issues);
  const domain = row.domain;
  if (domain !== undefined && !Array.isArray(domain)) {
    issues.push({ path: 'dataContract.dataMeta.sourceContext.domain', message: 'must be an array' });
  }
  for (const key of ['contextRaw', 'domainRaw', 'order'] as const) {
    if (row[key] !== undefined && typeof row[key] !== 'string') {
      issues.push({ path: `dataContract.dataMeta.sourceContext.${key}`, message: 'must be a string' });
    }
  }
  const renderProfile = asString(row.renderProfile);
  if (row.renderProfile !== undefined && !['create', 'edit', 'readonly'].includes(renderProfile)) {
    issues.push({ path: 'dataContract.dataMeta.sourceContext.renderProfile', message: 'must be create, edit, or readonly' });
  }
  const formViewId = row.formViewId;
  if (formViewId !== undefined && (typeof formViewId !== 'number' || !Number.isSafeInteger(formViewId) || formViewId < 1)) {
    issues.push({ path: 'dataContract.dataMeta.sourceContext.formViewId', message: 'must be a positive safe integer' });
  }
  const limit = Number(row.limit);
  if (row.limit !== undefined && (!Number.isInteger(limit) || limit < 1)) {
    issues.push({ path: 'dataContract.dataMeta.sourceContext.limit', message: 'must be a positive integer' });
  }
  return {
    ...(typeof formViewId === 'number' && Number.isSafeInteger(formViewId) && formViewId > 0 ? { formViewId } : {}),
    ...(context ? { context } : {}),
    ...(Array.isArray(domain) ? { domain } : {}),
    ...(typeof row.contextRaw === 'string' ? { contextRaw: row.contextRaw } : {}),
    ...(typeof row.domainRaw === 'string' ? { domainRaw: row.domainRaw } : {}),
    ...(['create', 'edit', 'readonly'].includes(renderProfile) ? { renderProfile: renderProfile as 'create' | 'edit' | 'readonly' } : {}),
    ...(typeof row.order === 'string' ? { order: row.order } : {}),
    ...(Number.isInteger(limit) && limit >= 1 ? { limit } : {}),
  };
}

function decodeDataMeta(value: unknown, issues: DecodeIssue[]): ContractV2DataMeta {
  const row = asRecord(value);
  if (row.recordIdentity !== undefined) {
    const identity = row.recordIdentity;
    if (!isRecord(identity) || identity.source !== 'native_model_rec_name'
      || typeof identity.titleField !== 'string' || !identity.titleField.trim()) {
      issues.push({ path: 'dataContract.dataMeta.recordIdentity', message: 'must declare a native model title field' });
    }
  }
  const businessOperationProfile = optionalRecord(row, 'businessOperationProfile', 'dataContract.dataMeta', issues);
  const sourceContext = decodeSourceContext(row.sourceContext, issues);
  if (row.nativeModifierFieldTypes !== undefined) {
    const types = row.nativeModifierFieldTypes;
    if (!isRecord(types) || Object.values(types).some(type => typeof type !== 'string' || !type.trim())) {
      issues.push({ path: 'dataContract.dataMeta.nativeModifierFieldTypes', message: 'must map fields to non-empty type strings' });
    }
  }
  if (row.nativeModifierRelationSnapshots !== undefined) {
    const snapshots = row.nativeModifierRelationSnapshots;
    if (!isRecord(snapshots) || Object.values(snapshots).some(item => !isRecord(item)
      || !Object.hasOwn(item, 'sourceValue') || !Array.isArray(item.persistedIds)
      || !item.persistedIds.every(id => typeof id === 'number' && Number.isSafeInteger(id) && id > 0))) {
      issues.push({ path: 'dataContract.dataMeta.nativeModifierRelationSnapshots', message: 'must bind source values to persisted identity arrays' });
    }
  }
  const forbiddenKeys = [
    'business_operation_profile',
    'visible_fields',
    'field_groups',
    'legacy' + 'ContractProjection',
    'legacy_contract' + '_projection',
  ];
  forbiddenKeys.forEach((key) => {
    if (Object.prototype.hasOwnProperty.call(row, key)) {
      issues.push({ path: `dataContract.dataMeta.${key}`, message: 'is not allowed in strict V2 dataMeta' });
    }
  });
  const visibleFields = decodeVisibleFields(row.visibleFields, 'dataContract.dataMeta.visibleFields', issues);
  const fieldGroups = decodeFieldGroups(row.fieldGroups, 'dataContract.dataMeta.fieldGroups', issues);
  return {
    ...row,
    ...(businessOperationProfile && Object.keys(businessOperationProfile).length ? { businessOperationProfile } : {}),
    ...(visibleFields ? { visibleFields } : {}),
    ...(fieldGroups ? { fieldGroups } : {}),
    ...(sourceContext ? { sourceContext } : {}),
  };
}

function decodeDataContract(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2DataContract {
  rejectUnknownKeys(source, [
    'mainData', 'tableRows', 'relationRows', 'treeData', 'ganttData', 'dictData', 'pagination', 'dataSource', 'dataMeta',
  ], 'dataContract', issues);
  const treeData = source.treeData === undefined ? undefined : decodeRowsMap(source.treeData, 'dataContract.treeData', issues);
  const ganttData = source.ganttData === undefined ? undefined : decodeRowsMap(source.ganttData, 'dataContract.ganttData', issues);
  return {
    mainData: requiredRecord(source, 'mainData', 'dataContract', issues),
    tableRows: decodeRowsMap(source.tableRows, 'dataContract.tableRows', issues),
    relationRows: decodeRowsMap(source.relationRows, 'dataContract.relationRows', issues),
    dictData: requiredRecord(source, 'dictData', 'dataContract', issues),
    pagination: requiredRecord(source, 'pagination', 'dataContract', issues),
    dataSource: decodeDataSources(source.dataSource, 'dataContract.dataSource', issues),
    dataMeta: decodeDataMeta(requiredRecord(source, 'dataMeta', 'dataContract', issues), issues),
    ...(treeData !== undefined ? { treeData } : {}),
    ...(ganttData !== undefined ? { ganttData } : {}),
  };
}

function decodeGlobalStatus(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2GlobalStatus {
  const path = 'statusContract.globalStatus';
  rejectUnknownKeys(source, [
    'pageVisible', 'pageAuth', 'reasonCode', 'modelRights', 'recordRights', 'viewCapabilities',
    'entryCapabilities', 'effectiveRecordCapabilities', 'recordDeniedReasons', 'effectiveRenderProfile',
    'workflowPhase', 'approvalPhase',
  ], path, issues);
  const modelRights = optionalRecord(source, 'modelRights', path, issues);
  const recordRights = optionalRecord(source, 'recordRights', path, issues);
  const viewCapabilities = optionalRecord(source, 'viewCapabilities', path, issues);
  const entryCapabilities = optionalRecord(source, 'entryCapabilities', path, issues);
  const effectiveRecordCapabilities = optionalRecord(source, 'effectiveRecordCapabilities', path, issues);
  const recordDeniedReasons = optionalRecord(source, 'recordDeniedReasons', path, issues);
  return {
    pageVisible: optionalBooleanField(source, 'pageVisible', 'statusContract.globalStatus', issues),
    ...(optionalString(source, 'pageAuth') ? { pageAuth: optionalString(source, 'pageAuth') } : {}),
    ...(optionalString(source, 'reasonCode')
      ? { reasonCode: optionalString(source, 'reasonCode') }
      : {}),
    ...(modelRights && Object.keys(modelRights).length ? { modelRights } : {}),
    ...(recordRights && Object.keys(recordRights).length ? { recordRights } : {}),
    ...(viewCapabilities && Object.keys(viewCapabilities).length ? { viewCapabilities } : {}),
    ...(entryCapabilities && Object.keys(entryCapabilities).length ? { entryCapabilities } : {}),
    ...(effectiveRecordCapabilities && Object.keys(effectiveRecordCapabilities).length ? { effectiveRecordCapabilities } : {}),
    ...(recordDeniedReasons && Object.keys(recordDeniedReasons).length ? { recordDeniedReasons } : {}),
    ...(optionalString(source, 'effectiveRenderProfile')
      ? { effectiveRenderProfile: optionalString(source, 'effectiveRenderProfile') }
      : {}),
    ...(optionalString(source, 'workflowPhase') ? { workflowPhase: optionalString(source, 'workflowPhase') } : {}),
    ...(optionalString(source, 'approvalPhase') ? { approvalPhase: optionalString(source, 'approvalPhase') } : {}),
  };
}

function decodeWidgetStatus(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2WidgetStatus | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['widgetId', 'visible', 'readonly', 'required', 'disabled', 'placeholder', 'auth', 'reasonCode'], path, issues);
  const widgetId = asString(raw.widgetId);
  if (!widgetId) {
    issues.push({ path: `${path}.widgetId`, message: 'is required' });
    return null;
  }
  const auth = decodeAuth(asString(raw.auth), `${path}.auth`, issues);
  return {
    widgetId,
    visible: optionalBooleanField(raw, 'visible', path, issues),
    readonly: optionalBooleanField(raw, 'readonly', path, issues),
    required: optionalBooleanField(raw, 'required', path, issues),
    disabled: optionalBooleanField(raw, 'disabled', path, issues),
    ...(optionalString(raw, 'placeholder') ? { placeholder: optionalString(raw, 'placeholder') } : {}),
    ...(auth ? { auth } : {}),
    ...(optionalString(raw, 'reasonCode')
      ? { reasonCode: optionalString(raw, 'reasonCode') }
      : {}),
  };
}

function decodeButtonStatus(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2ButtonStatus | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, [
    'btnId', 'backendIdentity', 'visible', 'disabled', 'reasonCode', 'reasonMessage',
    'visibilityExplanation',
  ], path, issues);
  const btnId = asString(raw.btnId);
  if (!btnId) {
    issues.push({ path: `${path}.btnId`, message: 'is required' });
    return null;
  }
  const reasonMessage = optionalStringField(raw, 'reasonMessage', path, issues);
  if (reasonMessage && !optionalString(raw, 'reasonCode')) issues.push({ path: `${path}.reasonMessage`, message: 'requires its declared reasonCode' });
  const visibilityExplanation = optionalStringField(raw, 'visibilityExplanation', path, issues);
  if (visibilityExplanation && visibilityExplanation !== 'business_state') {
    issues.push({ path: `${path}.visibilityExplanation`, message: 'must equal business_state' });
  }
  return {
    ...(reasonMessage !== undefined ? { reasonMessage } : {}),
    btnId,
    ...(asString(raw.backendIdentity) ? { backendIdentity: asString(raw.backendIdentity) } : {}),
    visible: optionalBooleanField(raw, 'visible', path, issues),
    disabled: optionalBooleanField(raw, 'disabled', path, issues),
    ...(optionalString(raw, 'reasonCode')
      ? { reasonCode: optionalString(raw, 'reasonCode') }
      : {}),
    ...(visibilityExplanation === 'business_state' ? { visibilityExplanation } : {}),
  };
}

function decodeContainerStatus(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2ContainerStatus | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['containerId', 'visible', 'disabled', 'reasonCode'], path, issues);
  const containerId = asString(raw.containerId);
  if (!containerId) {
    issues.push({ path: `${path}.containerId`, message: 'is required' });
    return null;
  }
  return {
    containerId,
    visible: optionalBooleanField(raw, 'visible', path, issues),
    disabled: optionalBooleanField(raw, 'disabled', path, issues),
    ...(optionalString(raw, 'reasonCode')
      ? { reasonCode: optionalString(raw, 'reasonCode') }
      : {}),
  };
}

function decodeSelectorStatus(raw: unknown, path: string, issues: DecodeIssue[]): ContractV2SelectorStatus | null {
  if (!isRecord(raw)) {
    issues.push({ path, message: 'must be an object' });
    return null;
  }
  rejectUnknownKeys(raw, ['selector', 'visible', 'readonly', 'required', 'disabled', 'reasonCode'], path, issues);
  const selector = asString(raw.selector);
  if (!selector) {
    issues.push({ path: `${path}.selector`, message: 'is required' });
    return null;
  }
  return {
    selector,
    visible: optionalBooleanField(raw, 'visible', path, issues),
    readonly: optionalBooleanField(raw, 'readonly', path, issues),
    required: optionalBooleanField(raw, 'required', path, issues),
    disabled: optionalBooleanField(raw, 'disabled', path, issues),
    ...(optionalString(raw, 'reasonCode')
      ? { reasonCode: optionalString(raw, 'reasonCode') }
      : {}),
  };
}

function decodeStatusContract(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2StatusContract {
  rejectUnknownKeys(source, [
    'globalStatus', 'containerStatus', 'widgetStatus', 'buttonStatus', 'selectorStatus',
  ], 'statusContract', issues);
  return {
    globalStatus: decodeGlobalStatus(requiredRecord(source, 'globalStatus', 'statusContract', issues), issues),
    widgetStatus: requiredArray(source, 'widgetStatus', 'statusContract', issues)
      .map((item, index) => decodeWidgetStatus(item, `statusContract.widgetStatus[${index}]`, issues))
      .filter((item): item is ContractV2WidgetStatus => Boolean(item)),
    buttonStatus: requiredArray(source, 'buttonStatus', 'statusContract', issues)
      .map((item, index) => decodeButtonStatus(item, `statusContract.buttonStatus[${index}]`, issues))
      .filter((item): item is ContractV2ButtonStatus => Boolean(item)),
    containerStatus: requiredArray(source, 'containerStatus', 'statusContract', issues)
      .map((item, index) => decodeContainerStatus(item, `statusContract.containerStatus[${index}]`, issues))
      .filter((item): item is ContractV2ContainerStatus => Boolean(item)),
    selectorStatus: requiredArray(source, 'selectorStatus', 'statusContract', issues)
      .map((item, index) => decodeSelectorStatus(item, `statusContract.selectorStatus[${index}]`, issues))
      .filter((item): item is ContractV2SelectorStatus => Boolean(item)),
  };
}

function validateFormOccurrenceAuthority(
  layoutContract: ContractV2LayoutContract,
  statusContract: ContractV2StatusContract,
  issues: DecodeIssue[],
): void {
  const occurrenceContainers = new Map<string, ContractV2Container>();
  const widgetsById = new Map<string, ContractV2Widget>();
  const containerIds = new Set<string>();
  const widgets: ContractV2Widget[] = [];
  const formFieldContainers: ContractV2Container[] = [];
  const walk = (rows: ContractV2Container[]) => rows.forEach((row) => {
    if (containerIds.has(row.containerId)) {
      issues.push({ path: 'layoutContract.containerTree', message: `duplicate container identity ${row.containerId}` });
    }
    containerIds.add(row.containerId);
    row.widgetList.forEach((widget) => {
      widgets.push(widget);
      if (widgetsById.has(widget.widgetId)) {
        issues.push({ path: 'layoutContract.containerTree', message: `duplicate widget identity ${widget.widgetId}` });
        return;
      }
      widgetsById.set(widget.widgetId, widget);
    });
    if (String(row.type || row.containerType).toLowerCase() === 'field') formFieldContainers.push(row);
    walk(row.children);
  });
  walk(layoutContract.containerTree);
  widgets.forEach((widget) => {
    if (!containerIds.has(widget.ownerContainerId)) {
      issues.push({
        path: 'layoutContract.containerTree',
        message: `widget ${widget.widgetId} references unknown owner ${widget.ownerContainerId}`,
      });
    }
  });
  formFieldContainers.forEach((row) => {
    if (!row.widgetId) return;
    const widget = widgetsById.get(row.widgetId);
    if (!widget) {
      issues.push({ path: 'layoutContract.containerTree', message: `field owner ${row.containerId} has no widget ${row.widgetId}` });
    } else if (widget.ownerContainerId !== row.containerId) {
      issues.push({ path: 'layoutContract.containerTree', message: `widget ${row.widgetId} is not owned by ${row.containerId}` });
    }
  });

  const fieldCodeCounts = new Map<string, number>();
  formFieldContainers.forEach((row) => {
    const fieldCode = String(row.fieldCode || '').trim();
    if (fieldCode) fieldCodeCounts.set(fieldCode, (fieldCodeCounts.get(fieldCode) || 0) + 1);
  });
  formFieldContainers.forEach((row) => {
    const fieldCode = String(row.fieldCode || '').trim();
    const isOccurrence = Boolean(row.nativeLocator)
      || Number.isInteger(row.occurrenceIndex)
      || (fieldCodeCounts.get(fieldCode) || 0) > 1;
    if (!isOccurrence) return;
    if (!row.widgetId || !row.nativeLocator || !Number.isInteger(row.occurrenceIndex)
      || Number(row.occurrenceIndex) < 1 || !Number.isInteger(row.sourcePosition)
      || Number(row.sourcePosition) < 0) {
      issues.push({ path: 'layoutContract.containerTree', message: `incomplete form occurrence identity ${fieldCode}` });
      return;
    }
    if (occurrenceContainers.has(row.widgetId)) {
      issues.push({ path: 'layoutContract.containerTree', message: `duplicate form occurrence widgetId ${row.widgetId}` });
    } else {
      occurrenceContainers.set(row.widgetId, row);
    }
    const widget = widgetsById.get(row.widgetId);
    if (!widget || !isRecord(widget.fieldDescriptor) || !Object.keys(widget.fieldDescriptor).length) {
      issues.push({ path: 'layoutContract.containerTree', message: `form occurrence ${row.widgetId} requires a strict field descriptor` });
    } else {
      const descriptorName = asString(
        widget.fieldDescriptor.fieldCode || widget.fieldDescriptor.name,
      );
      const descriptorType = asString(
        widget.fieldDescriptor.fieldType
          || widget.fieldDescriptor.ttype
          || widget.fieldDescriptor.type,
      );
      if (descriptorName !== row.fieldCode) {
        issues.push({ path: 'layoutContract.containerTree', message: `form occurrence ${row.widgetId} descriptor identity mismatch` });
      }
      if (!descriptorType) {
        issues.push({ path: 'layoutContract.containerTree', message: `form occurrence ${row.widgetId} descriptor type is required` });
      }
      const config = isRecord(widget.componentConfig) ? widget.componentConfig : {};
      const configLocator = asString(config.native_locator || config.nativeLocator);
      const configOccurrence = Number(config.occurrence_index || config.occurrenceIndex);
      const configPosition = Number(config.source_position ?? config.sourcePosition);
      if (configLocator !== row.nativeLocator || configOccurrence !== row.occurrenceIndex
        || configPosition !== row.sourcePosition) {
        issues.push({ path: 'layoutContract.containerTree', message: `form occurrence ${row.widgetId} carrier identity mismatch` });
      }
    }
  });

  const statusCounts = new Map<string, number>();
  statusContract.widgetStatus.forEach((status) => {
    if (!occurrenceContainers.has(status.widgetId)) return;
    statusCounts.set(status.widgetId, (statusCounts.get(status.widgetId) || 0) + 1);
  });
  occurrenceContainers.forEach((_container, widgetId) => {
    const count = statusCounts.get(widgetId) || 0;
    if (count !== 1) {
      issues.push({ path: 'statusContract.widgetStatus', message: `form occurrence ${widgetId} requires exactly one status; found ${count}` });
    }
    statusContract.widgetStatus.filter((status) => status.widgetId === widgetId).forEach((status) => {
      for (const key of ['visible', 'readonly', 'required', 'disabled'] as const) {
        if (typeof status[key] !== 'boolean') {
          issues.push({ path: `statusContract.widgetStatus.${widgetId}.${key}`, message: 'form occurrence status boolean is required' });
        }
      }
      if (typeof status.auth !== 'string') {
        issues.push({ path: `statusContract.widgetStatus.${widgetId}.auth`, message: 'form occurrence auth is required' });
      } else if ((status.readonly === true || status.disabled === true) && status.auth === 'edit') {
        issues.push({ path: `statusContract.widgetStatus.${widgetId}.auth`, message: 'editable auth conflicts with readonly occurrence status' });
      }
    });
  });
  statusContract.widgetStatus.forEach((status) => {
    if (!status.widgetId || widgetsById.has(status.widgetId)) return;
    issues.push({ path: 'statusContract.widgetStatus', message: `orphan form widget status ${status.widgetId}` });
  });
  statusCounts.forEach((count, widgetId) => {
    if (count > 1) issues.push({ path: 'statusContract.widgetStatus', message: `duplicate form occurrence status ${widgetId}` });
  });
}

function validateNativeOccurrenceAuthority(
  layoutContract: ContractV2LayoutContract,
  actionContract: ContractV2ActionContract,
  nativeActionContract: ContractV2NativeActionContract | undefined,
  pageInfo: ContractV2PageInfo,
  issues: DecodeIssue[],
): void {
  const occurrenceKeys = new Map<string, string>();
  let pageViewIdentity: ContractV2NativeOccurrenceIdentity | undefined;
  const canonicalViewType = (value: string) => {
    const normalized = asString(value).toLowerCase();
    return normalized === 'list' ? 'tree' : normalized;
  };
  const expectedViewType = canonicalViewType(pageInfo.viewType);
  const register = (
    identity: ContractV2NativeOccurrenceIdentity | undefined,
    path: string,
    { countAsOccurrence }: { countAsOccurrence: boolean },
  ): void => {
    if (!identity) return;
    if (canonicalViewType(identity.viewType) !== expectedViewType) {
      issues.push({ path: `${path}.viewType`, message: `must identify the active ${expectedViewType} View` });
    }
    if (identity.model !== pageInfo.model) {
      issues.push({ path: `${path}.model`, message: 'must match pageInfo.model' });
    }
    if (pageViewIdentity) {
      const fields = [
        'model', 'viewType', 'viewId', 'viewXmlId', 'viewContentHash', 'viewStructureKey',
      ] as const;
      fields.forEach((field) => {
        if (identity[field] !== pageViewIdentity?.[field]) {
          issues.push({ path: `${path}.${field}`, message: 'must match the page native View identity' });
        }
      });
    } else {
      pageViewIdentity = identity;
    }
    if (!countAsOccurrence) return;
    const prior = occurrenceKeys.get(identity.occurrenceKey);
    if (prior) {
      issues.push({
        path: `${path}.occurrenceKey`,
        message: `duplicates occurrence already declared at ${prior}`,
      });
    } else {
      occurrenceKeys.set(identity.occurrenceKey, path);
    }
  };
  const compareAttributeBehavior = (
    attributes: ContractV2Dictionary | undefined,
    identity: ContractV2NativeOccurrenceIdentity,
    path: string,
  ): void => {
    if (!attributes) return;
    const behavior = identity.nativeBehavior;
    ([
      ['domain', 'domainRaw'],
      ['context', 'contextRaw'],
      ['options', 'optionsRaw'],
    ] as const).forEach(([sourceKey, behaviorKey]) => {
      const expected = asString(attributes[sourceKey]);
      const actual = behavior ? behavior[behaviorKey] : '';
      if (expected !== actual) {
        issues.push({
          path: `${path}.nativeIdentity.nativeBehavior.${behaviorKey}`,
          message: `must preserve native ${sourceKey} evidence`,
        });
      }
    });
  };
  const rowKind = (row: ContractV2Container): ContractV2NativeOccurrenceKind => {
    const kind = asString(row.type || row.containerType).toLowerCase();
    return kind === 'field' || kind === 'widget' ? kind : 'container';
  };
  const walk = (rows: ContractV2Container[], path: string): void => {
    rows.forEach((row, index) => {
      const rowPath = `${path}[${index}]`;
      const hasNativeOccurrence = Boolean(row.nativeLocator)
        || Number.isInteger(row.occurrenceIndex)
        || Boolean(row.nativeIdentity);
      const identity = row.nativeIdentity;
      if (hasNativeOccurrence && !identity) {
        issues.push({ path: rowPath, message: 'native layout occurrence requires nativeIdentity' });
      }
      if (identity) {
        if (!row.nativeLocator || row.nativeLocator !== identity.nativeLocator) {
          issues.push({ path: `${rowPath}.nativeLocator`, message: 'must match nativeIdentity.nativeLocator' });
        }
        if (row.occurrenceIndex !== identity.occurrenceIndex) {
          issues.push({ path: `${rowPath}.occurrenceIndex`, message: 'must match nativeIdentity.occurrenceIndex' });
        }
        const expectedRowKind = rowKind(row);
        if (identity.kind !== expectedRowKind) {
          issues.push({ path: `${rowPath}.nativeIdentity.kind`, message: 'must match the native node kind' });
        }
        const rowName = asString(row.fieldCode || row.name);
        if (rowName && identity.name !== rowName) {
          issues.push({ path: `${rowPath}.nativeIdentity.name`, message: 'must match the native node identity' });
        }
        compareAttributeBehavior(row.attributes, identity, rowPath);
        register(identity, rowPath, { countAsOccurrence: true });
      }
      row.widgetList.forEach((widget, widgetIndex) => {
        const widgetPath = `${rowPath}.widgetList[${widgetIndex}]`;
        const widgetIdentity = widget.nativeIdentity;
        const widgetHasOccurrence = Boolean(widget.nativeLocator) || Number.isInteger(widget.occurrenceIndex);
        if (widgetHasOccurrence && !widgetIdentity) {
          issues.push({ path: widgetPath, message: 'native widget occurrence requires nativeIdentity' });
        }
        if (identity && rowKind(row) === 'field' && !widgetIdentity) {
          issues.push({ path: widgetPath, message: 'field occurrence carrier identity is required' });
        }
        if (
          identity
          && rowKind(row) === 'field'
          && widgetIdentity
          && widgetIdentity.occurrenceKey !== identity.occurrenceKey
        ) {
          issues.push({
            path: `${widgetPath}.nativeIdentity.occurrenceKey`,
            message: 'must match the owning field occurrence',
          });
        }
      });
      walk(row.children, `${rowPath}.children`);
    });
  };
  walk(layoutContract.containerTree, 'layoutContract.containerTree');

  const activeViewIds = new Set(
    (nativeActionContract?.viewSet.orderedViews || [])
      .filter((row) => canonicalViewType(row.viewType)
        === canonicalViewType(nativeActionContract?.viewSet.activeViewType || ''))
      .map((row) => row.viewId),
  );
  if (pageViewIdentity && activeViewIds.size && !activeViewIds.has(pageViewIdentity.viewId)) {
    issues.push({
      path: 'layoutContract.containerTree',
      message: 'native View identity must reference an Action-bound active View',
    });
  }

  (actionContract.actionRuleList || []).forEach((rule, index) => {
    const identity = rule.nativeIdentity;
    if (identity && 'occurrenceKey' in identity) {
      register(
        identity as ContractV2NativeOccurrenceIdentity,
        `actionContract.actionRuleList[${index}].nativeIdentity`,
        { countAsOccurrence: true },
      );
    }
  });

  const columns = Array.isArray(layoutContract.listProfile?.columnOccurrences)
    ? layoutContract.listProfile?.columnOccurrences || []
    : [];
  if (
    nativeActionContract
    && expectedViewType === 'tree'
    && layoutContract.listProfile
    && Array.isArray(layoutContract.listProfile.columns)
    && layoutContract.listProfile.columns.length
    && !columns.length
  ) {
    issues.push({
      path: 'layoutContract.listProfile.columnOccurrences',
      message: 'native Action list columns require occurrence identity',
    });
  }
  columns.forEach((column, index) => {
    const columnPath = `layoutContract.listProfile.columnOccurrences[${index}]`;
    const identity = column.nativeIdentity;
    if (!identity) {
      issues.push({ path: columnPath, message: 'List column occurrence requires nativeIdentity' });
      return;
    }
    if (identity.kind !== 'column') {
      issues.push({ path: `${columnPath}.nativeIdentity.kind`, message: 'must be column' });
    }
    if (identity.name !== column.fieldCode) {
      issues.push({ path: `${columnPath}.nativeIdentity.name`, message: 'must match fieldCode' });
    }
    if (identity.occurrenceKey !== column.occurrenceKey) {
      issues.push({ path: `${columnPath}.occurrenceKey`, message: 'must match nativeIdentity.occurrenceKey' });
    }
    const behavior = identity.nativeBehavior;
    if ((behavior?.domainRaw || '') !== column.domainRaw
        || (behavior?.contextRaw || '') !== column.contextRaw
        || (behavior?.optionsRaw || '') !== column.optionsRaw) {
      issues.push({
        path: `${columnPath}.nativeIdentity.nativeBehavior`,
        message: 'must preserve the List column native behavior evidence',
      });
    }
    register(identity, columnPath, { countAsOccurrence: true });
  });
}

function decodeRuntimeContract(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2RuntimeContract {
  rejectUnknownKeys(source, [
    'patchStrategy', 'cachePolicy', 'optimistic', 'lazyContainer', 'virtualization', 'retryPolicy',
    'renderStrategy', 'hydration', 'patchOperations', 'tracePolicy', 'complexityBudget', 'aiEnvelope',
    'interactionMode', 'actionTarget', 'collaboration', 'businessWorkspace', 'businessActions', 'deliveryProfile',
    'intakeAutosave', 'fieldSemantics', 'validationRules', 'governance', 'recordVersionPolicy',
  ], 'runtimeContract', issues);
  const renderStrategy = decodeRenderStrategy(asString(source.renderStrategy), 'runtimeContract.renderStrategy', issues);
  const patchOperations = source.patchOperations === undefined
    ? undefined
    : Array.isArray(source.patchOperations)
      ? source.patchOperations
      .map((item, index) => decodePatchOperation(asString(item), `runtimeContract.patchOperations[${index}]`, issues))
      .filter((item, index, rows): item is ContractV2PatchOperation => {
        if (!item) return false;
        if (rows.indexOf(item) !== index) {
          issues.push({ path: `runtimeContract.patchOperations[${index}]`, message: `duplicates ${item}` });
          return false;
        }
        return true;
      })
      : (issues.push({ path: 'runtimeContract.patchOperations', message: 'must be an array' }), []);
  const hydration = optionalRecord(source, 'hydration', 'runtimeContract', issues);
  const tracePolicy = optionalRecord(source, 'tracePolicy', 'runtimeContract', issues);
  const complexityBudget = optionalRecord(source, 'complexityBudget', 'runtimeContract', issues);
  const aiEnvelope = optionalRecord(source, 'aiEnvelope', 'runtimeContract', issues);
  if (aiEnvelope) {
    if (aiEnvelope.mode !== undefined && aiEnvelope.mode !== 'suggestion') {
      issues.push({ path: 'runtimeContract.aiEnvelope.mode', message: 'must equal suggestion' });
    }
    if (aiEnvelope.executable === true) {
      issues.push({ path: 'runtimeContract.aiEnvelope.executable', message: 'must not be true' });
    } else if (aiEnvelope.executable !== undefined && typeof aiEnvelope.executable !== 'boolean') {
      issues.push({ path: 'runtimeContract.aiEnvelope.executable', message: 'must be a boolean' });
    }
    if (aiEnvelope.allowed !== undefined && typeof aiEnvelope.allowed !== 'boolean') {
      issues.push({ path: 'runtimeContract.aiEnvelope.allowed', message: 'must be a boolean' });
    }
    if (aiEnvelope.capabilities !== undefined) {
      decodeUniqueStringArray(aiEnvelope.capabilities, 'runtimeContract.aiEnvelope.capabilities', issues);
    }
  }
  const interactionMode = optionalStringField(source, 'interactionMode', 'runtimeContract', issues);
  const actionTarget = optionalStringField(source, 'actionTarget', 'runtimeContract', issues);
  const collaboration = decodeCollaborationContract(source.collaboration, 'runtimeContract.collaboration', issues);
  const businessWorkspace = optionalRecord(source, 'businessWorkspace', 'runtimeContract', issues);
  const businessActions = optionalRecordArray(source, 'businessActions', 'runtimeContract', issues);
  const deliveryProfile = decodeDeliveryProfile(source.deliveryProfile, 'runtimeContract.deliveryProfile', issues);
  const intakeAutosave = optionalRecord(source, 'intakeAutosave', 'runtimeContract', issues);
  const fieldSemantics = optionalRecord(source, 'fieldSemantics', 'runtimeContract', issues);
  const validationRules = optionalRecordArray(source, 'validationRules', 'runtimeContract', issues);
  const governance = optionalRecord(source, 'governance', 'runtimeContract', issues);
  const recordVersionPolicy = optionalRecord(source, 'recordVersionPolicy', 'runtimeContract', issues);
  return {
    patchStrategy: decodePatchStrategy(requiredString(source, 'patchStrategy', 'runtimeContract', issues), 'runtimeContract.patchStrategy', issues),
    cachePolicy: decodeCachePolicy(requiredString(source, 'cachePolicy', 'runtimeContract', issues), 'runtimeContract.cachePolicy', issues),
    optimistic: requiredBoolean(source, 'optimistic', 'runtimeContract', issues, false),
    lazyContainer: decodeUniqueStringArray(source.lazyContainer, 'runtimeContract.lazyContainer', issues),
    virtualization: requiredRecord(source, 'virtualization', 'runtimeContract', issues),
    retryPolicy: requiredRecord(source, 'retryPolicy', 'runtimeContract', issues),
    ...(renderStrategy ? { renderStrategy } : {}),
    ...(hydration ? { hydration } : {}),
    ...(patchOperations?.length ? { patchOperations } : {}),
    ...(tracePolicy ? { tracePolicy } : {}),
    ...(complexityBudget ? { complexityBudget } : {}),
    ...(aiEnvelope ? { aiEnvelope } : {}),
    ...(interactionMode !== undefined ? { interactionMode } : {}),
    ...(actionTarget !== undefined ? { actionTarget } : {}),
    ...(collaboration ? { collaboration } : {}),
    ...(businessWorkspace ? { businessWorkspace } : {}),
    ...(businessActions ? { businessActions } : {}),
    ...(deliveryProfile ? { deliveryProfile } : {}),
    ...(intakeAutosave ? { intakeAutosave } : {}),
    ...(fieldSemantics ? { fieldSemantics } : {}),
    ...(validationRules ? { validationRules } : {}),
    ...(governance ? { governance } : {}),
    ...(recordVersionPolicy ? { recordVersionPolicy } : {}),
  };
}

function decodeLifecycleDefinition(
  definition: ContractV2Dictionary,
  issues: DecodeIssue[],
): ContractV2Lifecycle['definition'] {
  const publishedVersionRef = optionalStringField(
    definition,
    'publishedVersionRef',
    'meta.lifecycle.definition',
    issues,
  );
  return {
    schemaId: requiredString(definition, 'schemaId', 'meta.lifecycle.definition', issues),
    schemaVersion: requiredString(definition, 'schemaVersion', 'meta.lifecycle.definition', issues),
    schemaSha256: requiredString(definition, 'schemaSha256', 'meta.lifecycle.definition', issues),
    contractVersion: requiredString(definition, 'contractVersion', 'meta.lifecycle.definition', issues),
    normativeStatus: requiredString(definition, 'normativeStatus', 'meta.lifecycle.definition', issues),
    ...(publishedVersionRef === undefined ? {} : { publishedVersionRef }),
  };
}

function decodeMeta(source: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2Meta {
  rejectUnknownKeys(source, ['etag', 'snapshotId', 'traceId', 'requestId', 'sourceType', 'lifecycle', 'deliveryTrim'], 'meta', issues);
  const lifecycle = requiredRecord(source, 'lifecycle', 'meta', issues);
  const definition = requiredRecord(lifecycle, 'definition', 'meta.lifecycle', issues);
  const generation = requiredRecord(lifecycle, 'generation', 'meta.lifecycle', issues);
  const runtime = requiredRecord(lifecycle, 'runtime', 'meta.lifecycle', issues);
  const integrity = requiredRecord(lifecycle, 'integrity', 'meta.lifecycle', issues);
  const deliveryTrim = source.deliveryTrim === undefined ? undefined : requiredRecord(source, 'deliveryTrim', 'meta', issues);
  rejectUnknownKeys(lifecycle, [
    'lifecycleVersion', 'stage', 'definition', 'generation', 'runtime', 'integrity', 'authority',
  ], 'meta.lifecycle', issues);
  rejectUnknownKeys(definition, [
    'schemaId', 'schemaVersion', 'schemaSha256', 'contractVersion', 'normativeStatus', 'publishedVersionRef',
  ], 'meta.lifecycle.definition', issues);
  rejectUnknownKeys(generation, [
    'generator', 'generatorVersion', 'sourceType', 'sourceSha256',
  ], 'meta.lifecycle.generation', issues);
  rejectUnknownKeys(runtime, ['requestId', 'traceId', 'clientType', 'traceSource'], 'meta.lifecycle.runtime', issues);
  rejectUnknownKeys(integrity, ['algorithm', 'contractSha256'], 'meta.lifecycle.integrity', issues);
  if (deliveryTrim) {
    rejectUnknownKeys(deliveryTrim, ['clientType', 'deliveryProfile', 'compact', 'limits', 'original', 'delivered', 'omitted'], 'meta.deliveryTrim', issues);
  }
  return {
    etag: requiredString(source, 'etag', 'meta', issues),
    snapshotId: requiredString(source, 'snapshotId', 'meta', issues),
    traceId: requiredString(source, 'traceId', 'meta', issues),
    requestId: requiredString(source, 'requestId', 'meta', issues),
    sourceType: requiredString(source, 'sourceType', 'meta', issues),
    ...(deliveryTrim ? { deliveryTrim: decodeDeliveryTrim(deliveryTrim, issues) } : {}),
    lifecycle: {
      lifecycleVersion: requiredString(lifecycle, 'lifecycleVersion', 'meta.lifecycle', issues),
      stage: requiredString(lifecycle, 'stage', 'meta.lifecycle', issues),
      definition: decodeLifecycleDefinition(definition, issues),
      generation: {
        generator: requiredString(generation, 'generator', 'meta.lifecycle.generation', issues),
        generatorVersion: requiredString(generation, 'generatorVersion', 'meta.lifecycle.generation', issues),
        sourceType: requiredString(generation, 'sourceType', 'meta.lifecycle.generation', issues),
        sourceSha256: requiredString(generation, 'sourceSha256', 'meta.lifecycle.generation', issues),
      },
      runtime: {
        requestId: requiredString(runtime, 'requestId', 'meta.lifecycle.runtime', issues),
        traceId: requiredString(runtime, 'traceId', 'meta.lifecycle.runtime', issues),
        clientType: requiredString(runtime, 'clientType', 'meta.lifecycle.runtime', issues),
        traceSource: requiredString(runtime, 'traceSource', 'meta.lifecycle.runtime', issues),
      },
      integrity: {
        algorithm: requiredString(integrity, 'algorithm', 'meta.lifecycle.integrity', issues),
        contractSha256: requiredString(integrity, 'contractSha256', 'meta.lifecycle.integrity', issues),
      },
      authority: requiredRecord(lifecycle, 'authority', 'meta.lifecycle', issues),
    },
  };
}

function decodeSearchContract(value: unknown, issues: DecodeIssue[]): ContractV2Dictionary | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: '$.searchContract', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const allowed = new Set([
    'default_sort', 'default_order', 'mode', 'filters', 'saved_filters', 'group_by', 'fields',
    'search_panel', 'favorites', 'custom', 'ui_labels', 'defaults', 'nativeIdentity',
  ]);
  Object.keys(row).filter((key) => !allowed.has(key)).forEach((key) => {
    issues.push({ path: `$.searchContract.${key}`, message: 'is not allowed' });
  });
  const out: ContractV2Dictionary = {};
  for (const key of ['default_sort', 'default_order', 'mode'] as const) {
    if (row[key] === undefined) continue;
    if (typeof row[key] !== 'string') {
      issues.push({ path: `$.searchContract.${key}`, message: 'must be a string' });
    } else {
      out[key] = row[key];
    }
  }
  for (const key of ['filters', 'saved_filters', 'group_by', 'fields'] as const) {
    const decoded = optionalRecordArray(row, key, '$.searchContract', issues);
    if (decoded) out[key] = decoded;
  }
  for (const key of ['search_panel', 'favorites', 'custom', 'ui_labels', 'defaults', 'nativeIdentity'] as const) {
    const decoded = optionalRecord(row, key, '$.searchContract', issues);
    if (decoded) out[key] = decoded;
  }
  return out;
}

function requiredIntegerMin(
  source: ContractV2Dictionary,
  key: string,
  path: string,
  issues: DecodeIssue[],
  minimum: number,
): number {
  const value = source[key];
  if (typeof value === 'number' && Number.isInteger(value) && value >= minimum) return value;
  issues.push({ path: `${path}.${key}`, message: `must be an integer >= ${minimum}` });
  return minimum;
}

function requiredEnumString<T extends string>(
  source: ContractV2Dictionary,
  key: string,
  allowed: readonly T[],
  path: string,
  issues: DecodeIssue[],
): T {
  const value = asString(source[key]) as T;
  if (!allowed.includes(value)) {
    issues.push({ path: `${path}.${key}`, message: `must be one of ${allowed.join(', ')}` });
  }
  return value;
}

const NATIVE_ACTION_VIEW_TYPES = [
  'tree', 'kanban', 'pivot', 'graph', 'calendar', 'gantt', 'hierarchy', 'activity', 'dashboard', 'form',
] as const satisfies readonly ContractV2NativeActionViewType[];
const NATIVE_ACTION_PROJECTION_STATUSES = ['ready', 'blocked', 'unresolved'] as const;
const NATIVE_ACTION_RENDERER_STATUSES = ['ready', 'fallback', 'unsupported', 'unknown'] as const;
const NATIVE_ACTION_READINESS_STATUSES = ['ready', 'blocked', 'unresolved', 'unknown', 'not_applicable'] as const;

function decodeNativeActionReadinessAxis(
  value: unknown,
  path: string,
  issues: DecodeIssue[],
): ContractV2NativeActionReadinessAxis {
  const row = requiredRecordValue(value, path, issues);
  rejectUnknownKeys(row, ['status', 'reasonCodes'], path, issues);
  return {
    status: requiredEnumString(row, 'status', NATIVE_ACTION_READINESS_STATUSES, path, issues),
    reasonCodes: requiredUniqueStringArrayValue(row.reasonCodes, `${path}.reasonCodes`, issues),
  };
}

function requiredRecordValue(value: unknown, path: string, issues: DecodeIssue[]): ContractV2Dictionary {
  if (!isRecord(value)) {
    issues.push({ path, message: 'must be an object' });
    return {};
  }
  return value;
}

function requiredUniqueStringArrayValue(value: unknown, path: string, issues: DecodeIssue[]): string[] {
  if (!Array.isArray(value)) {
    issues.push({ path, message: 'must be an array' });
    return [];
  }
  const out = value.map((item, index) => {
    if (typeof item !== 'string' || !item.trim()) {
      issues.push({ path: `${path}[${index}]`, message: 'must be a non-empty string' });
      return '';
    }
    return item.trim();
  }).filter(Boolean);
  if (new Set(out).size !== out.length) issues.push({ path, message: 'must contain unique values' });
  return out;
}

function decodeNativeActionView(value: unknown, path: string, issues: DecodeIssue[]): ContractV2NativeActionView {
  const row = requiredRecordValue(value, path, issues);
  rejectUnknownKeys(row, [
    'viewType', 'viewId', 'viewXmlId', 'actionViewSequence', 'surfaceRole', 'selectable',
    'projectionStatus', 'rendererStatus', 'reasonCode', 'profile',
  ], path, issues);
  const viewType = requiredEnumString(row, 'viewType', NATIVE_ACTION_VIEW_TYPES, path, issues);
  if (!viewType) issues.push({ path: `${path}.viewType`, message: 'is required for an ordered Action view' });
  return {
    viewType,
    viewId: requiredIntegerMin(row, 'viewId', path, issues, 0),
    viewXmlId: requiredDisplayString(row, 'viewXmlId', path, issues),
    actionViewSequence: requiredIntegerMin(row, 'actionViewSequence', path, issues, 1),
    surfaceRole: requiredEnumString(row, 'surfaceRole', ['collection', 'record_detail'] as const, path, issues),
    selectable: requiredBoolean(row, 'selectable', path, issues, false),
    projectionStatus: requiredEnumString(row, 'projectionStatus', NATIVE_ACTION_PROJECTION_STATUSES, path, issues),
    rendererStatus: requiredEnumString(row, 'rendererStatus', NATIVE_ACTION_RENDERER_STATUSES, path, issues),
    reasonCode: requiredDisplayString(row, 'reasonCode', path, issues),
    profile: requiredString(row, 'profile', path, issues),
  };
}

function decodeNativeActionContract(value: unknown, issues: DecodeIssue[]): ContractV2NativeActionContract | undefined {
  if (value === undefined) return undefined;
  const row = requiredRecordValue(value, '$.nativeActionContract', issues);
  rejectUnknownKeys(row, [
    'schemaVersion', 'identity', 'entryRefs', 'actionScope', 'projectionAvailability', 'search',
    'viewSet', 'readiness', 'capabilities', 'sourceAuthority',
  ], '$.nativeActionContract', issues);
  const schemaVersion = requiredString(row, 'schemaVersion', '$.nativeActionContract', issues);
  if (schemaVersion !== '1.0.0') {
    issues.push({ path: '$.nativeActionContract.schemaVersion', message: 'must be 1.0.0' });
  }
  const identity = requiredRecordValue(row.identity, '$.nativeActionContract.identity', issues);
  rejectUnknownKeys(identity, ['actionType', 'actionId', 'actionXmlId', 'model'], '$.nativeActionContract.identity', issues);
  const actionType = requiredString(identity, 'actionType', '$.nativeActionContract.identity', issues);
  if (actionType !== 'ir.actions.act_window') {
    issues.push({ path: '$.nativeActionContract.identity.actionType', message: 'must be ir.actions.act_window' });
  }
  const entryRefsRaw = row.entryRefs;
  if (!Array.isArray(entryRefsRaw)) issues.push({ path: '$.nativeActionContract.entryRefs', message: 'must be an array' });
  const entryRefs = (Array.isArray(entryRefsRaw) ? entryRefsRaw : []).map((item, index) => {
    const itemPath = `$.nativeActionContract.entryRefs[${index}]`;
    const entry = requiredRecordValue(item, itemPath, issues);
    rejectUnknownKeys(entry, ['kind', 'menuId', 'menuXmlId'], itemPath, issues);
    const kind = requiredString(entry, 'kind', itemPath, issues);
    if (kind !== 'menu') issues.push({ path: `${itemPath}.kind`, message: 'must be menu' });
    return {
      kind: 'menu' as const,
      menuId: requiredIntegerMin(entry, 'menuId', itemPath, issues, 1),
      menuXmlId: requiredDisplayString(entry, 'menuXmlId', itemPath, issues),
    };
  });
  const actionScope = requiredRecordValue(row.actionScope, '$.nativeActionContract.actionScope', issues);
  rejectUnknownKeys(actionScope, ['domainRaw', 'domain', 'contextRaw', 'context', 'sourceAuthority'], '$.nativeActionContract.actionScope', issues);
  const actionScopeAuthority = requiredRecordValue(actionScope.sourceAuthority, '$.nativeActionContract.actionScope.sourceAuthority', issues);
  rejectUnknownKeys(actionScopeAuthority, ['kind'], '$.nativeActionContract.actionScope.sourceAuthority', issues);
  if (requiredString(actionScopeAuthority, 'kind', '$.nativeActionContract.actionScope.sourceAuthority', issues) !== 'ir.actions.act_window') {
    issues.push({ path: '$.nativeActionContract.actionScope.sourceAuthority.kind', message: 'must be ir.actions.act_window' });
  }
  if (!Array.isArray(actionScope.domain)) issues.push({ path: '$.nativeActionContract.actionScope.domain', message: 'must be an array' });
  const actionContext = requiredRecordValue(actionScope.context, '$.nativeActionContract.actionScope.context', issues);
  const availability = requiredRecordValue(row.projectionAvailability, '$.nativeActionContract.projectionAvailability', issues);
  rejectUnknownKeys(availability, ['status', 'reasonCode', 'authorityRef'], '$.nativeActionContract.projectionAvailability', issues);
  const availabilityStatus = requiredEnumString(availability, 'status', ['available', 'blocked', 'unresolved'] as const, '$.nativeActionContract.projectionAvailability', issues);
  const authorityRef = requiredString(availability, 'authorityRef', '$.nativeActionContract.projectionAvailability', issues);
  if (authorityRef !== 'existing_action_access_projection') {
    issues.push({ path: '$.nativeActionContract.projectionAvailability.authorityRef', message: 'must reference existing_action_access_projection' });
  }
  let search: ContractV2NativeActionContract['search'];
  if (row.search !== undefined) {
    const searchRow = requiredRecordValue(row.search, '$.nativeActionContract.search', issues);
    rejectUnknownKeys(searchRow, ['viewId', 'viewXmlId', 'authority', 'profileRef'], '$.nativeActionContract.search', issues);
    const profileRef = requiredString(searchRow, 'profileRef', '$.nativeActionContract.search', issues);
    if (profileRef !== 'searchContract') issues.push({ path: '$.nativeActionContract.search.profileRef', message: 'must be searchContract' });
    search = {
      viewId: requiredIntegerMin(searchRow, 'viewId', '$.nativeActionContract.search', issues, 1),
      viewXmlId: requiredDisplayString(searchRow, 'viewXmlId', '$.nativeActionContract.search', issues),
      authority: requiredEnumString(searchRow, 'authority', ['action_search_view', 'model_default_search_view'] as const, '$.nativeActionContract.search', issues),
      profileRef: 'searchContract',
    };
  }
  const viewSet = requiredRecordValue(row.viewSet, '$.nativeActionContract.viewSet', issues);
  rejectUnknownKeys(viewSet, ['orderAuthority', 'defaultViewType', 'activeViewType', 'orderedViews'], '$.nativeActionContract.viewSet', issues);
  const orderAuthority = requiredString(viewSet, 'orderAuthority', '$.nativeActionContract.viewSet', issues);
  if (orderAuthority !== 'ir.actions.act_window.views') {
    issues.push({ path: '$.nativeActionContract.viewSet.orderAuthority', message: 'must be ir.actions.act_window.views' });
  }
  const orderedViewsRaw = viewSet.orderedViews;
  if (!Array.isArray(orderedViewsRaw)) issues.push({ path: '$.nativeActionContract.viewSet.orderedViews', message: 'must be an array' });
  const orderedViews = (Array.isArray(orderedViewsRaw) ? orderedViewsRaw : []).map((item, index) => (
    decodeNativeActionView(item, `$.nativeActionContract.viewSet.orderedViews[${index}]`, issues)
  ));
  const readiness = requiredRecordValue(row.readiness, '$.nativeActionContract.readiness', issues);
  rejectUnknownKeys(readiness, ['backendContract', 'clientRenderer', 'businessExecution'], '$.nativeActionContract.readiness', issues);
  const capabilitiesRaw = row.capabilities;
  if (!Array.isArray(capabilitiesRaw)) issues.push({ path: '$.nativeActionContract.capabilities', message: 'must be an array' });
  const capabilities = (Array.isArray(capabilitiesRaw) ? capabilitiesRaw : []).map((item, index) => {
    const capability = asString(item);
    if (!['action_view_set.v1', 'search_identity.v1'].includes(capability)) {
      issues.push({ path: `$.nativeActionContract.capabilities[${index}]`, message: 'is not a declared capability' });
    }
    return capability as ContractV2NativeActionContract['capabilities'][number];
  });
  const sourceAuthority = requiredRecordValue(row.sourceAuthority, '$.nativeActionContract.sourceAuthority', issues);
  rejectUnknownKeys(sourceAuthority, ['kind', 'projectionOnly', 'noBusinessFactAuthority'], '$.nativeActionContract.sourceAuthority', issues);
  if (requiredString(sourceAuthority, 'kind', '$.nativeActionContract.sourceAuthority', issues) !== 'native_action_contract_projection') {
    issues.push({ path: '$.nativeActionContract.sourceAuthority.kind', message: 'must be native_action_contract_projection' });
  }
  if (!requiredBoolean(sourceAuthority, 'projectionOnly', '$.nativeActionContract.sourceAuthority', issues, false)) {
    issues.push({ path: '$.nativeActionContract.sourceAuthority.projectionOnly', message: 'must be true' });
  }
  if (!requiredBoolean(sourceAuthority, 'noBusinessFactAuthority', '$.nativeActionContract.sourceAuthority', issues, false)) {
    issues.push({ path: '$.nativeActionContract.sourceAuthority.noBusinessFactAuthority', message: 'must be true' });
  }
  return {
    schemaVersion: '1.0.0',
    identity: {
      actionType: 'ir.actions.act_window',
      actionId: requiredIntegerMin(identity, 'actionId', '$.nativeActionContract.identity', issues, 1),
      actionXmlId: requiredDisplayString(identity, 'actionXmlId', '$.nativeActionContract.identity', issues),
      model: requiredString(identity, 'model', '$.nativeActionContract.identity', issues),
    },
    entryRefs,
    actionScope: {
      domainRaw: requiredDisplayString(actionScope, 'domainRaw', '$.nativeActionContract.actionScope', issues),
      domain: Array.isArray(actionScope.domain) ? actionScope.domain : [],
      contextRaw: requiredDisplayString(actionScope, 'contextRaw', '$.nativeActionContract.actionScope', issues),
      context: actionContext,
      sourceAuthority: { kind: 'ir.actions.act_window' },
    },
    projectionAvailability: {
      status: availabilityStatus,
      reasonCode: requiredDisplayString(availability, 'reasonCode', '$.nativeActionContract.projectionAvailability', issues),
      authorityRef: 'existing_action_access_projection',
    },
    ...(search ? { search } : {}),
    viewSet: {
      orderAuthority: 'ir.actions.act_window.views',
      defaultViewType: requiredEnumString(viewSet, 'defaultViewType', NATIVE_ACTION_VIEW_TYPES, '$.nativeActionContract.viewSet', issues),
      activeViewType: requiredEnumString(viewSet, 'activeViewType', NATIVE_ACTION_VIEW_TYPES, '$.nativeActionContract.viewSet', issues),
      orderedViews,
    },
    readiness: {
      backendContract: decodeNativeActionReadinessAxis(readiness.backendContract, '$.nativeActionContract.readiness.backendContract', issues),
      clientRenderer: decodeNativeActionReadinessAxis(readiness.clientRenderer, '$.nativeActionContract.readiness.clientRenderer', issues),
      businessExecution: decodeNativeActionReadinessAxis(readiness.businessExecution, '$.nativeActionContract.readiness.businessExecution', issues),
    },
    capabilities,
    sourceAuthority: {
      kind: 'native_action_contract_projection',
      projectionOnly: true,
      noBusinessFactAuthority: true,
    },
  };
}

function validateNativeActionContract(
  contract: ContractV2NativeActionContract | undefined,
  pageInfo: ContractV2PageInfo,
  searchContract: ContractV2Dictionary | undefined,
  issues: DecodeIssue[],
): void {
  if (!contract) return;
  if (contract.identity.model !== pageInfo.model) {
    issues.push({ path: '$.nativeActionContract.identity.model', message: 'must match pageInfo.model' });
  }
  const activeView = contract.viewSet.activeViewType;
  const pageView = pageInfo.viewType === 'list' ? 'tree' : pageInfo.viewType;
  if (activeView !== pageView) {
    issues.push({ path: '$.nativeActionContract.viewSet.activeViewType', message: 'must match pageInfo.viewType' });
  }
  const types = new Set(contract.viewSet.orderedViews.map((row) => row.viewType));
  if (contract.viewSet.orderedViews.length && !types.has(contract.viewSet.defaultViewType)) {
    issues.push({ path: '$.nativeActionContract.viewSet.defaultViewType', message: 'must name an ordered view' });
  }
  if (contract.viewSet.orderedViews.length && !types.has(contract.viewSet.activeViewType)) {
    issues.push({ path: '$.nativeActionContract.viewSet.activeViewType', message: 'must name an ordered view' });
  }
  const searchIdentity = asRecord(searchContract?.nativeIdentity);
  const hasSearchIdentity = Object.keys(searchIdentity).length > 0;
  if (hasSearchIdentity && !contract.search) {
    issues.push({
      path: '$.nativeActionContract.search',
      message: 'is required when searchContract.nativeIdentity is present',
    });
  }
  if (contract.search && !hasSearchIdentity) {
    issues.push({
      path: '$.nativeActionContract.search',
      message: 'requires searchContract.nativeIdentity as its profile',
    });
  }
  if (contract.search && hasSearchIdentity && (
    Number(searchIdentity.viewId) !== contract.search.viewId
    || asString(searchIdentity.viewXmlId) !== contract.search.viewXmlId
    || asString(searchIdentity.authority) !== contract.search.authority
  )) {
    issues.push({ path: '$.nativeActionContract.search', message: 'must agree with searchContract.nativeIdentity' });
  }
}

function decodeFieldOwnership(value: unknown, issues: DecodeIssue[]): ContractV2FieldOwnership | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: '$.fieldOwnership', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const out: ContractV2FieldOwnership = {};
  for (const [fieldRef, rawEntry] of Object.entries(row)) {
    if (!isRecord(rawEntry)) {
      issues.push({ path: `$.fieldOwnership.${fieldRef}`, message: 'must be an object' });
      continue;
    }
    const entry = rawEntry as ContractV2Dictionary;
    const ownerSlotRef = asString(entry.ownerSlotRef);
    if (!ownerSlotRef) {
      issues.push({ path: `$.fieldOwnership.${fieldRef}.ownerSlotRef`, message: 'is required' });
      continue;
    }
    const decoded: ContractV2FieldOwnership[string] = { ownerSlotRef };
    const ownerGroupRef = asString(entry.ownerGroupRef);
    if (ownerGroupRef) decoded.ownerGroupRef = ownerGroupRef;
    out[fieldRef] = decoded;
  }
  return out;
}

function decodePageComposition(value: unknown, issues: DecodeIssue[]): ContractV2PageComposition | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: '$.pageComposition', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  const className = asString(row.class);
  if (!className) {
    issues.push({ path: '$.pageComposition.class', message: 'is required' });
    return undefined;
  }
  const out: ContractV2PageComposition = { class: className };
  if (row.diagnostics !== undefined) {
    if (!Array.isArray(row.diagnostics)) {
      issues.push({ path: '$.pageComposition.diagnostics', message: 'must be an array' });
    } else {
      out.diagnostics = row.diagnostics as unknown[];
    }
  }
  const schemaVersion = optionalStringField(row, 'schemaVersion', '$.pageComposition', issues);
  if (schemaVersion) out.schemaVersion = schemaVersion;
  const permissionSemanticsPreserved = optionalBooleanField(row, 'permissionSemanticsPreserved', '$.pageComposition', issues);
  if (permissionSemanticsPreserved !== undefined) out.permissionSemanticsPreserved = permissionSemanticsPreserved;
  return out;
}

function decodeSubmissionReadinessNotice(
  value: unknown,
  issues: DecodeIssue[],
): ContractV2SubmissionReadinessNotice | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: '$.noticeContract.submissionReadiness', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  rejectUnknownKeys(row, [
    'visible', 'status', 'statusLabel', 'state', 'message', 'nextStep', 'nextStepAction', 'reasonCode', 'sourceAuthority',
  ], '$.noticeContract.submissionReadiness', issues);
  const visible = optionalBooleanField(row, 'visible', '$.noticeContract.submissionReadiness', issues);
  if (visible === undefined) {
    issues.push({ path: '$.noticeContract.submissionReadiness.visible', message: 'is required' });
    return undefined;
  }
  const status = asString(row.status);
  if (!status) {
    issues.push({ path: '$.noticeContract.submissionReadiness.status', message: 'is required' });
    return undefined;
  }
  const out: ContractV2SubmissionReadinessNotice = { visible, status };
  for (const key of [
    'statusLabel', 'state', 'message', 'nextStep', 'nextStepAction', 'reasonCode', 'sourceAuthority',
  ] as const) {
    const text = optionalStringField(row, key, '$.noticeContract.submissionReadiness', issues);
    if (text) out[key] = text;
  }
  return out;
}

function decodeNoticeContract(value: unknown, issues: DecodeIssue[]): ContractV2NoticeContract | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value)) {
    issues.push({ path: '$.noticeContract', message: 'must be an object' });
    return undefined;
  }
  const row = value as ContractV2Dictionary;
  rejectUnknownKeys(row, ['submissionReadiness'], '$.noticeContract', issues);
  const out: ContractV2NoticeContract = {};
  const readiness = decodeSubmissionReadinessNotice(row.submissionReadiness, issues);
  if (readiness) out.submissionReadiness = readiness;
  return out;
}

function validateDeliveryIdentity(
  pageInfo: ContractV2PageInfo,
  runtimeContract: ContractV2RuntimeContract,
  meta: ContractV2Meta,
  issues: DecodeIssue[],
): void {
  const profiles = [pageInfo.deliveryProfile, runtimeContract.deliveryProfile, meta.deliveryTrim?.deliveryProfile];
  if (!profiles.some(Boolean)) return;
  if (profiles.some((profile) => !profile)) {
    issues.push({ path: '$.deliveryProfile', message: 'pageInfo, runtimeContract, and meta.deliveryTrim must declare one complete delivery identity' });
    return;
  }
  if (new Set(profiles).size !== 1) {
    issues.push({ path: '$.deliveryProfile', message: 'delivery profile identities must match' });
  }
  if (meta.deliveryTrim?.clientType !== pageInfo.clientType) {
    issues.push({ path: 'meta.deliveryTrim.clientType', message: 'must match pageInfo.clientType' });
  }
}

function validateDeliveryRequirements(
  pageInfo: ContractV2PageInfo,
  layoutContract: ContractV2LayoutContract,
  actionContract: ContractV2ActionContract,
  issues: DecodeIssue[],
): void {
  if (String(pageInfo.viewType || '').trim().toLowerCase() === 'kanban') {
    const profile = layoutContract.listProfile;
    if (!profile) {
      issues.push({
        path: 'layoutContract.listProfile',
        message: 'is required for a Kanban page',
      });
    } else {
      const columns = Array.isArray(profile.columns)
        ? profile.columns.map((value) => asString(value)).filter(Boolean)
        : [];
      const primaryField = asString(profile.primary_field);
      if (!columns.length) {
        issues.push({
          path: 'layoutContract.listProfile.columns',
          message: 'must declare the Kanban field set',
        });
      }
      if (!primaryField) {
        issues.push({
          path: 'layoutContract.listProfile.primary_field',
          message: 'is required for a Kanban page',
        });
      } else if (columns.length && !columns.includes(primaryField)) {
        issues.push({
          path: 'layoutContract.listProfile.primary_field',
          message: 'must be included in listProfile.columns',
        });
      } else {
        const descriptors = new Map<string, string>();
        const walk = (rows: ContractV2Container[]) => {
          rows.forEach((row) => {
            row.widgetList.forEach((widget) => {
              const descriptor = widget.fieldDescriptor;
              const name = asString(widget.fieldCode || descriptor?.fieldCode || descriptor?.name);
              const fieldType = asString(descriptor?.fieldType || descriptor?.type || descriptor?.ttype);
              if (name && fieldType) descriptors.set(name, fieldType);
            });
            walk(row.children);
          });
        };
        walk(layoutContract.containerTree);
        if (!descriptors.has(primaryField)) {
          issues.push({
            path: `layoutContract.listProfile.primary_field.${primaryField}.fieldDescriptor`,
            message: 'must resolve a declared field descriptor',
          });
        }
      }
    }
  }

  const explicitTargetKeys = ['entry_target', 'route', 'scene_key', 'sceneKey', 'url'];
  actionContract.actionRuleList.forEach((rule, index) => {
    const target = rule.target || {};
    const hasEntry = Object.prototype.hasOwnProperty.call(target, 'record_entry');
    const explicitTarget = explicitTargetKeys.some((key) => Object.prototype.hasOwnProperty.call(target, key));
    const targetViewType = asString(target.view_type || target.viewType).toLowerCase();
    const actionIdentity = asString(rule.actionKey || rule.actionId);
    const requiresEntry = rule.sourceWidgetId === 'page.row'
      && !explicitTarget
      && (targetViewType === 'form' || ['action.open_form', 'open_form'].includes(actionIdentity));
    const path = `actionContract.actionRuleList[${index}].target.record_entry`;
    if (!hasEntry) {
      if (requiresEntry) {
        issues.push({ path, message: 'is required for a native form row-open action' });
      }
      return;
    }
    const entry = target.record_entry;
    if (!isRecord(entry)) {
      issues.push({ path, message: 'must be an object' });
      return;
    }
    const model = asString(entry.model);
    if (!model) {
      issues.push({ path: `${path}.model`, message: 'is required' });
      return;
    }
    const targetModel = asString(target.model || pageInfo.model);
    if (targetModel && model !== targetModel) {
      issues.push({ path: `${path}.model`, message: 'must match the row target model' });
    }
    if (entry.record_id !== '${id}') {
      issues.push({ path: `${path}.record_id`, message: 'must publish the ${id} row placeholder' });
    }
    const intent = normalizeRecordOpenIntent(entry.entry_intent);
    if (!intent) {
      issues.push({ path: `${path}.entry_intent`, message: 'must be a declared record-open intent' });
    } else if (entryIntentImpliesWrite(intent) && typeof entry.model_write_authority !== 'boolean') {
      issues.push({
        path: `${path}.model_write_authority`,
        message: 'is required for a write-implying record-open intent',
      });
    } else if ('model_write_authority' in entry && typeof entry.model_write_authority !== 'boolean') {
      issues.push({ path: `${path}.model_write_authority`, message: 'must be a boolean' });
    }
    (['action_id', 'menu_id'] as const).forEach((key) => {
      if (key in entry && (
        typeof entry[key] !== 'number'
        || !Number.isInteger(entry[key])
        || Number(entry[key]) <= 0
      )) {
        issues.push({ path: `${path}.${key}`, message: 'must be a positive integer' });
      }
    });
  });
}

const opaqueContractValueKeys = new Set([
  'dataContract', 'dataPatch', 'dataMeta', 'mainData', 'datasets',
  'payload', 'actionPayload', 'context', 'domain', 'options', 'optionsRaw',
  'values', 'value', 'value_json', 'valueJson', 'default_vals',
]);

function rejectFrontendImplementationIdentity(
  value: unknown,
  issues: DecodeIssue[],
  path = '$',
): void {
  if (Array.isArray(value)) {
    value.forEach((item, index) => {
      if (item !== null && typeof item === 'object') {
        rejectFrontendImplementationIdentity(item, issues, `${path}[${index}]`);
      }
    });
    return;
  }
  if (!isRecord(value)) return;
  for (const key of Object.keys(value)) {
    if (key === 'componentKey' || key === 'component_key' || key === 'componentRegistry') {
      issues.push({
        path: `${path}.${key}`,
        message: 'V2.7 contracts must not publish frontend implementation identity',
      });
      continue;
    }
    const child = value[key];
    if (child !== null && typeof child === 'object' && !opaqueContractValueKeys.has(key)) {
      rejectFrontendImplementationIdentity(child, issues, `${path}.${key}`);
    }
  }
}

function decodeSceneEnvelope(
  value: unknown,
  pageInfo: ContractV2PageInfo,
  issues: DecodeIssue[],
): ContractV2SceneEnvelope | undefined {
  if (value === undefined) return undefined;
  const source = requiredRecordValue(value, '$.sceneEnvelope', issues);
  rejectUnknownKeys(source, [
    'schemaVersion', 'admission', 'identity', 'nativeTarget', 'context', 'composition',
  ], 'sceneEnvelope', issues);
  const admission = requiredRecord(source, 'admission', 'sceneEnvelope', issues);
  const identity = requiredRecord(source, 'identity', 'sceneEnvelope', issues);
  const nativeTarget = requiredRecord(source, 'nativeTarget', 'sceneEnvelope', issues);
  const context = requiredRecord(source, 'context', 'sceneEnvelope', issues);
  const composition = requiredRecord(source, 'composition', 'sceneEnvelope', issues);
  rejectUnknownKeys(admission, ['mode', 'reasonCode'], 'sceneEnvelope.admission', issues);
  rejectUnknownKeys(identity, [
    'key', 'organization', 'definitionSha256', 'sourceAuthority',
  ], 'sceneEnvelope.identity', issues);
  rejectUnknownKeys(nativeTarget, [
    'actionId', 'menuId', 'model', 'viewType', 'route',
  ], 'sceneEnvelope.nativeTarget', issues);
  rejectUnknownKeys(context, ['companyId', 'allowedCompanyIds'], 'sceneEnvelope.context', issues);
  rejectUnknownKeys(composition, ['fingerprint', 'providerRefs'], 'sceneEnvelope.composition', issues);

  const schemaVersion = requiredString(source, 'schemaVersion', 'sceneEnvelope', issues);
  if (schemaVersion && schemaVersion !== '1.0.0') {
    issues.push({ path: 'sceneEnvelope.schemaVersion', message: 'must be 1.0.0' });
  }
  const mode = requiredEnumString(
    admission, 'mode', ['scene', 'exempt'] as const, 'sceneEnvelope.admission', issues,
  );
  const organization = requiredEnumString(
    identity, 'organization', ['atomic', 'composite', 'exempt'] as const,
    'sceneEnvelope.identity', issues,
  );
  const definitionSha256 = requiredString(
    identity, 'definitionSha256', 'sceneEnvelope.identity', issues,
  );
  const fingerprint = requiredString(
    composition, 'fingerprint', 'sceneEnvelope.composition', issues,
  );
  for (const [path, digest] of [
    ['sceneEnvelope.identity.definitionSha256', definitionSha256],
    ['sceneEnvelope.composition.fingerprint', fingerprint],
  ] as const) {
    if (digest && !/^[0-9a-f]{64}$/.test(digest)) {
      issues.push({ path, message: 'must be a lowercase sha256 digest' });
    }
  }
  if (mode === 'scene' && organization === 'exempt') {
    issues.push({ path: 'sceneEnvelope.identity.organization', message: 'scene admission cannot be exempt' });
  }
  if (mode === 'exempt' && organization !== 'exempt') {
    issues.push({ path: 'sceneEnvelope.identity.organization', message: 'exempt admission must use exempt organization' });
  }

  const allowedCompanyIds = requiredArray(
    context, 'allowedCompanyIds', 'sceneEnvelope.context', issues,
  ).map((item, index) => {
    if (typeof item === 'number' && Number.isInteger(item) && item > 0) return item;
    issues.push({
      path: `sceneEnvelope.context.allowedCompanyIds[${index}]`,
      message: 'must be an integer >= 1',
    });
    return 0;
  });
  const providerRefs = requiredArray(
    composition, 'providerRefs', 'sceneEnvelope.composition', issues,
  ).map((item, index) => {
    const ref = asString(item);
    if (!ref) {
      issues.push({
        path: `sceneEnvelope.composition.providerRefs[${index}]`,
        message: 'must be a non-empty string',
      });
    }
    return ref;
  });
  const targetModel = requiredDisplayString(nativeTarget, 'model', 'sceneEnvelope.nativeTarget', issues);
  const targetViewType = requiredDisplayString(nativeTarget, 'viewType', 'sceneEnvelope.nativeTarget', issues);
  if (targetModel && pageInfo.model && targetModel !== pageInfo.model) {
    issues.push({ path: 'sceneEnvelope.nativeTarget.model', message: 'must match pageInfo.model' });
  }
  const pageViewType = pageInfo.viewType === 'list' ? 'tree' : pageInfo.viewType;
  if (targetViewType && targetViewType !== pageViewType) {
    issues.push({ path: 'sceneEnvelope.nativeTarget.viewType', message: 'must match pageInfo.viewType' });
  }
  return {
    schemaVersion: '1.0.0',
    admission: {
      mode,
      reasonCode: requiredString(admission, 'reasonCode', 'sceneEnvelope.admission', issues),
    },
    identity: {
      key: requiredString(identity, 'key', 'sceneEnvelope.identity', issues),
      organization,
      definitionSha256,
      sourceAuthority: requiredString(
        identity, 'sourceAuthority', 'sceneEnvelope.identity', issues,
      ),
    },
    nativeTarget: {
      actionId: requiredIntegerMin(nativeTarget, 'actionId', 'sceneEnvelope.nativeTarget', issues, 0),
      menuId: requiredIntegerMin(nativeTarget, 'menuId', 'sceneEnvelope.nativeTarget', issues, 0),
      model: targetModel,
      viewType: targetViewType,
      route: requiredDisplayString(nativeTarget, 'route', 'sceneEnvelope.nativeTarget', issues),
    },
    context: {
      companyId: requiredIntegerMin(context, 'companyId', 'sceneEnvelope.context', issues, 0),
      allowedCompanyIds,
    },
    composition: {
      fingerprint,
      providerRefs,
    },
  };
}

function decodeCreateInitialization(root: ContractV2Dictionary, issues: DecodeIssue[]): ContractV2CreateInitialization | undefined {
  if (!Object.prototype.hasOwnProperty.call(root, 'createInitialization')) return undefined;
  const path = '$.createInitialization';
  const initialization = requiredRecord(root, 'createInitialization', '$', issues);
  rejectUnknownKeys(initialization, ['status', 'changedFields', 'values', 'onchange'], path, issues);
  const values = requiredRecord(initialization, 'values', path, issues);
  const envelope = requiredRecord(initialization, 'onchange', path, issues);
  const data = requiredRecord(envelope, 'data', `${path}.onchange`, issues);
  const patch = requiredRecord(envelope, 'unified_page_patch_v2', `${path}.onchange`, issues);
  const statusPatch = requiredRecord(patch, 'statusPatch', `${path}.onchange.unified_page_patch_v2`, issues);
  const changedFields = initialization.changedFields;
  if (initialization.status !== 'complete' || envelope.ok !== true || data.schema_version !== 'v1'
    || !Array.isArray(changedFields) || !changedFields.every((field) => typeof field === 'string' && !!field)
    || new Set(changedFields).size !== changedFields.length
    || !isRecord(data.patch)
    || !isRecord(data.modifiers_patch) || !Object.values(data.modifiers_patch).every(isRecord)
    || !Array.isArray(data.warnings) || !data.warnings.every(isRecord)
    || !Array.isArray(data.line_patches) || !data.line_patches.every((row) => isRecord(row) && typeof row.field === 'string' && !!row.field)
    || !Array.isArray(data.applied_fields) || !data.applied_fields.every((field) => typeof field === 'string' && !!field)
    || !Array.isArray(statusPatch.widgetStatus) || !statusPatch.widgetStatus.every((row) => isRecord(row) && typeof row.widgetId === 'string' && !!row.widgetId)) {
    issues.push({ path, message: 'must carry a complete successful initialization with its native onchange result' });
    return undefined;
  }
  return {
    status: 'complete',
    changedFields,
    values,
    onchange: { ...data, unified_page_patch_v2: patch },
  };
}

export function decodeContractV2Snapshot(value: unknown): ContractV2Snapshot {
  const root = asRecord(value);
  const issues: DecodeIssue[] = [];
  rejectUnknownKeys(root, [
    'pageInfo', 'sceneEnvelope', 'layoutContract', 'statusContract', 'actionContract', 'dataContract', 'runtimeContract',
    'formStructureContract', 'searchContract', 'nativeActionContract', 'fieldOwnership', 'pageComposition', 'meta',
    'noticeContract', 'createInitialization',
  ], '$', issues);
  const pageInfo = decodePageInfo(requiredRecord(root, 'pageInfo', '$', issues), issues);
  const sceneEnvelope = decodeSceneEnvelope(root.sceneEnvelope, pageInfo, issues);
  const layoutContract = decodeLayoutContract(requiredRecord(root, 'layoutContract', '$', issues), issues);
  const statusContract = decodeStatusContract(requiredRecord(root, 'statusContract', '$', issues), issues);
  const actionContract = decodeActionContract(
    requiredRecord(root, 'actionContract', '$', issues),
    issues,
  );
  const dataContract = decodeDataContract(requiredRecord(root, 'dataContract', '$', issues), issues);
  const runtimeContract = decodeRuntimeContract(requiredRecord(root, 'runtimeContract', '$', issues), issues);
  const meta = decodeMeta(requiredRecord(root, 'meta', '$', issues), issues);
  const formStructureContract = decodeFormStructureContract(
    root.formStructureContract,
    pageInfo,
    layoutContract,
    issues,
  );
  const searchContract = decodeSearchContract(root.searchContract, issues);
  const nativeActionContract = decodeNativeActionContract(root.nativeActionContract, issues);
  const fieldOwnership = decodeFieldOwnership(root.fieldOwnership, issues);
  const pageComposition = decodePageComposition(root.pageComposition, issues);
  const noticeContract = decodeNoticeContract(root.noticeContract, issues);
  const createInitialization = decodeCreateInitialization(root, issues);
  if (createInitialization && (pageInfo.viewType !== 'form' || sceneEnvelope?.admission.mode !== 'scene')) {
    issues.push({ path: '$.createInitialization', message: 'requires an admitted Scene form' });
  }
  validateStrictFieldDescriptors(layoutContract, issues);
  validateDeliveryRequirements(pageInfo, layoutContract, actionContract, issues);
  rejectFrontendImplementationIdentity(root, issues);
  validateFormOccurrenceAuthority(layoutContract, statusContract, issues);
  validateNativeOccurrenceAuthority(
    layoutContract,
    actionContract,
    nativeActionContract,
    pageInfo,
    issues,
  );
  validateNativeActionContract(nativeActionContract, pageInfo, searchContract, issues);
  validateDeliveryIdentity(pageInfo, runtimeContract, meta, issues);
  if (!issues.length) projectNodeComponents({layoutContract, statusContract, dataContract});
  if (issues.length) {
    throw new ContractV2DecodeError(issues);
  }
  return {
    pageInfo,
    ...(sceneEnvelope ? { sceneEnvelope } : {}),
    layoutContract,
    statusContract,
    actionContract,
    dataContract,
    runtimeContract,
    meta,
    ...(formStructureContract ? { formStructureContract } : {}),
    ...(searchContract ? { searchContract } : {}),
    ...(nativeActionContract ? { nativeActionContract } : {}),
    ...(fieldOwnership ? { fieldOwnership } : {}),
    ...(pageComposition ? { pageComposition } : {}),
    ...(noticeContract ? { noticeContract } : {}),
    ...(createInitialization ? { createInitialization } : {}),
  };
}

function validateStrictFieldDescriptors(
  layoutContract: ContractV2LayoutContract,
  issues: DecodeIssue[],
): void {
  const walk = (rows: ContractV2Container[]) => {
    rows.forEach((container) => {
      container.widgetList.forEach((widget) => {
        if (widget.fieldDescriptor === undefined) return;
        try {
          widget.fieldDescriptor = decodeContractV2FieldDescriptor(
            widget.fieldDescriptor,
            `layoutContract.${widget.widgetId}.fieldDescriptor`,
          ).descriptor;
          widget.semanticType = asString(widget.fieldDescriptor.semanticType);
        } catch (error) {
          if (error instanceof FieldDescriptorDecodeError) {
            issues.push(...error.issues.map((item) => ({ path: item.path, message: item.code })));
            return;
          }
          throw error;
        }
      });
      walk(container.children);
    });
  };
  walk(layoutContract.containerTree);
}
