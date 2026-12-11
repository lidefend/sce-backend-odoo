import { readActionPromptDeclaration, type ActionPromptDeclaration } from '../contract/actionPrompt';
import type { ProjectionRefreshPolicy } from '../sceneActionProtocol';

type Dict = Record<string, unknown>;

type ContractActionSelection = 'none' | 'single' | 'multi';

type MutationContract = {
  type?: string;
  model?: string;
  operation?: string;
  payload_schema?: { required?: string[] };
  [key: string]: unknown;
};
export type ContractActionButton = ActionPromptDeclaration & {
  key: string;
  label: string;
  presentationTier?: string;
  presentationPriority?: number;
  kind: string;
  level: string;
  actionId: number | null;
  contractActionId?: string;
  backendIdentity?: string;
  sourceWidgetId?: string;
  sourceChannel?: string;
  executionScope?: string;
  nativeButton: boolean;
  serverActionId?: number;
  serverActionXmlId?: string;
  methodName: string;
  model: string;
  target: string;
  url: string;
  selection: ContractActionSelection;
  visibleProfiles: string[];
  context: Record<string, unknown>;
  domainRaw: string;
  entryTarget?: Dict;
  sceneKey?: string;
  enabled: boolean;
  authorityEnabled: boolean;
  hint: string;
  mutation?: MutationContract;
  refreshPolicy?: ProjectionRefreshPolicy;
};

type UseActionViewContractActionButtonRuntimeOptions = {
  selectedIds: { value: number[] };
  resolvedModelRef: { value: string };
  modelRef: { value: string };
  pageText: (key: string, fallback: string) => string;
  isActionViewNumericToken: (value: unknown) => boolean;
  hasActionViewNoiseMarker: (key: unknown, label: unknown, name: unknown, xmlId: unknown) => boolean;
  normalizeSceneActionProtocol: (row: unknown) => { mutation?: MutationContract; refresh_policy?: ProjectionRefreshPolicy } | null;
  parseContractContextRaw: (value: unknown) => Dict;
  normalizeActionKind: (value: unknown) => string;
  toPositiveInt: (value: unknown) => number | null;
  detectObjectMethodFromActionKey: (key: string, methodName: string) => string;
};

export function useActionViewContractActionButtonRuntime(options: UseActionViewContractActionButtonRuntimeOptions) {
  function toContractActionButton(
    row: Dict,
    dedup: Set<string>,
  ): ContractActionButton | null {
    const key = String(row.key || '').trim();
    if (!key || dedup.has(key)) return null;
    const rawLabel = String(row.label || key).trim();
    if (!rawLabel || options.isActionViewNumericToken(key) || options.isActionViewNumericToken(rawLabel)) return null;
    if (options.hasActionViewNoiseMarker(key, rawLabel, row.name, row.xml_id)) return null;
    dedup.add(key);

    const protocol = options.normalizeSceneActionProtocol(row);
    const targetPayload = options.parseContractContextRaw(row.target);
    const legacyPayload = options.parseContractContextRaw(row.payload);
    const nativeButton = row.native_button === true;
    const payload = nativeButton ? legacyPayload : (Object.keys(targetPayload).length ? targetPayload : legacyPayload);
    const entryTarget = options.parseContractContextRaw(payload.entry_target || payload.entryTarget);

    const explicitKind = options.normalizeActionKind(row.kind);
    const hasOpenTarget = Boolean(
      options.toPositiveInt(payload.action_id)
      || options.toPositiveInt(payload.ref)
      || String(payload.url || payload.route || '').trim(),
    );
    const kind = protocol?.mutation
      ? 'mutation'
      : !nativeButton && hasOpenTarget
        ? 'open'
        : explicitKind;
    const actionId = options.toPositiveInt(payload.action_id) ?? options.toPositiveInt(payload.ref);
    const methodName = nativeButton
      ? String(payload.method || '').trim()
      : options.detectObjectMethodFromActionKey(key, String(payload.method || '').trim());
    const level = String(row.level || '').trim().toLowerCase();
    const selectionRaw = String(row.selection || 'none').toLowerCase();
    const selection: ContractActionSelection =
      selectionRaw === 'single' || selectionRaw === 'multi' ? selectionRaw : 'none';
    const visibleProfiles = Array.isArray(row.visibleProfiles)
      ? (row.visibleProfiles as unknown[])
        .map((item) => String(item || '').trim().toLowerCase())
        .filter(Boolean)
      : [];
    const selectedCount = options.selectedIds.value.length;
    const enabledBySelection =
      selection == 'none' ? true : selection === 'single' ? selectedCount === 1 : selectedCount > 0;
    const authorityAllowed = row.enabled !== false && (!nativeButton || row.native_authorized === true);
    const enabled = authorityAllowed && enabledBySelection;
    const hint = !authorityAllowed
      ? String(row.reason_message || options.pageText('action_not_available', '当前契约未授予此操作'))
      : enabledBySelection ? '' : selection === 'single'
        ? options.pageText('hint_select_single_record', '请选择 1 条记录')
        : options.pageText('hint_select_record_first', '请先选择记录');
    return {
      ...readActionPromptDeclaration(row),
      key,
      label: rawLabel,
      presentationTier: String(
        (row.presentation && typeof row.presentation === 'object'
          ? (row.presentation as Dict).tier
          : '') || '',
      ).trim().toLowerCase() || undefined,
      presentationPriority: Number.isFinite(Number(row.presentation_priority))
        ? Number(row.presentation_priority)
        : undefined,
      kind,
      level,
      actionId,
      contractActionId: String(row.unified_page_contract_v2_action_id || '').trim(),
      backendIdentity: String(row.unified_page_contract_v2_backend_identity || '').trim(),
      sourceWidgetId: String(row.unified_page_contract_v2_source_widget_id || '').trim(),
      sourceChannel: String(row.unified_page_contract_v2_source_channel || '').trim(),
      executionScope: String(row.execution_scope || ''),
      nativeButton,
      methodName,
      serverActionId: options.toPositiveInt(payload.server_action_id) || undefined,
      serverActionXmlId: String(payload.xml_id || '').trim() || undefined,
      model: String(row.target_model || row.model || protocol?.mutation?.model || options.resolvedModelRef.value || options.modelRef.value || '').trim(),
      target: String(payload.target || '').trim(),
      url: String(payload.url || payload.route || '').trim(),
      selection,
      visibleProfiles,
      context: {
        ...options.parseContractContextRaw(targetPayload.context ?? targetPayload.context_raw ?? targetPayload.contextRaw),
        ...options.parseContractContextRaw(payload.context ?? payload.context_raw),
      },
      domainRaw: String(payload.domain_raw || '').trim(),
      entryTarget: Object.keys(entryTarget).length ? entryTarget : undefined,
      sceneKey: String(payload.scene_key || payload.sceneKey || entryTarget.scene_key || '').trim() || undefined,
      enabled,
      authorityEnabled: authorityAllowed,
      hint,
      mutation: protocol?.mutation,
      refreshPolicy: protocol?.refresh_policy,
    };
  }

  return {
    toContractActionButton,
  };
}
