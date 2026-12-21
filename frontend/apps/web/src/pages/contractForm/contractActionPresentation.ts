import { normalizeActionSemantics } from '@sc/schema';
import type { ContractV2ButtonStatus } from '../../app/contracts/v2/types';
import { routeAuthorityContextAllowed, type RouteAuthorityEntry } from '../../app/routeAuthority';
import { detectObjectMethodFromActionKey, normalizeActionKind, parseMaybeJsonRecord, toPositiveInt } from '../../app/contractRuntime';
import { projectionRefreshPolicyForMode } from '../../app/projectionRefreshRuntime';
import { readActionPromptDeclaration } from '../../app/contract/actionPrompt';
import { normalizeSceneActionProtocol } from '../../app/sceneActionProtocol';
import { declaredActionAuthorityDenial } from '../../app/contracts/v2/actionRuleAuthority';
import {
  normalizeActionLabel,
  resolveV2ButtonStatus,
} from './actionContract';
import type { ContractAction } from './types';
import { nativeActionOccurrenceKey } from './nativeActionIdentity';
import { resolveActionExecutionShape, resolveStateDerivedStatus } from '../../app/presentation/actionRuleDerivation';
import type { ActionRuleExecutionShape } from '../../app/presentation/actionRuleDerivation';
import type { ContractV2ActionRule, ContractV2Dictionary } from '../../app/contracts/v2/types';

export type AuthorizedWindowActionTarget = {
  actionId: number;
  menuId: number;
  sceneKey?: string;
  entryTarget?: Record<string, unknown>;
};

export function resolveContractActionForNativeOccurrence(
  actions: ContractAction[],
  row: Record<string, unknown>,
): ContractAction | null {
  const nativeAction = parseMaybeJsonRecord(row.action);
  const backendIdentity = String(
    nativeAction.backendIdentity || nativeAction.backend_identity
    || row.backendIdentity || row.backend_identity || '',
  ).trim();
  const authorityActionId = String(
    nativeAction.actionId || nativeAction.action_id || row.actionId || row.action_id || '',
  ).trim();
  const occurrenceKey = nativeActionOccurrenceKey(
    nativeAction.nativeIdentity || nativeAction.native_identity
    || row.nativeIdentity || row.native_identity,
  );
  if (!backendIdentity && !authorityActionId && !occurrenceKey) return null;
  const candidates = actions.filter((candidate) => (
    (!backendIdentity || candidate.backendIdentity === backendIdentity)
    && (!authorityActionId || candidate.authorityActionId === authorityActionId)
    && (!occurrenceKey || nativeActionOccurrenceKey(candidate.nativeIdentity) === occurrenceKey)
  ));
  return candidates.length === 1 ? candidates[0] : null;
}

export function resolveAuthorizedWindowActionTarget(
  entries: RouteAuthorityEntry[],
  requested: { actionId: number | null; actionReference: string; menuId: number | null },
  context: { query: Record<string, unknown>; companyId?: number | null; selectedRecordId?: number | null },
): AuthorizedWindowActionTarget | null {
  const referenceIsNumeric = Boolean(toPositiveInt(requested.actionReference));
  const candidates = entries.filter((entry) => {
    const actionId = toPositiveInt(entry.action_id);
    const menuId = toPositiveInt(entry.menu_id) || 0;
    if (!actionId) return false;
    if (requested.actionId && actionId !== requested.actionId) return false;
    if (!referenceIsNumeric && requested.actionReference
      && String(entry.action_xmlid || '').trim() !== requested.actionReference) return false;
    if (requested.menuId && menuId !== requested.menuId) return false;
    return routeAuthorityContextAllowed(entry, context.query, context);
  });
  const pairs = new Map<string, AuthorizedWindowActionTarget>();
  candidates.forEach((entry) => {
    const actionId = toPositiveInt(entry.action_id);
    const menuId = toPositiveInt(entry.menu_id) || 0;
    const pairKey = `${menuId}:${actionId}`;
    const existing = pairs.get(pairKey);
    if (existing) return;
    const declaredEntryTarget = entry.entry_target && typeof entry.entry_target === 'object'
      && !Array.isArray(entry.entry_target)
      ? entry.entry_target
      : {};
    const entryTargetScene = String(declaredEntryTarget.scene_key || declaredEntryTarget.sceneKey || '').trim();
    const sceneKey = entryTargetScene || String(entry.scene_key || '').trim();
    pairs.set(pairKey, {
      actionId,
      menuId,
      ...(sceneKey
        ? {
          sceneKey,
          entryTarget: Object.keys(declaredEntryTarget).length
            ? declaredEntryTarget
            : { type: 'scene', scene_key: sceneKey },
        }
        : {}),
    });
  });
  return pairs.size === 1 ? [...pairs.values()][0] : null;
}

export function buildContractFormActions(params: {
  model: string;
  recordId: number;
  renderProfile: 'create' | 'edit' | 'readonly';
  v2ButtonStatus: Record<string, ContractV2ButtonStatus>;
  v2ActionRuleList: Array<Record<string, unknown>>;
  resolveActionReference?: (requested: { actionId: number | null; actionReference: string; menuId: number | null }) => AuthorizedWindowActionTarget | null;
  values?: ContractV2Dictionary;
}): ContractAction[] {
  const merged: Array<Record<string, unknown>> = [];
  (params.v2ActionRuleList || []).forEach((raw) => {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return;
      const row = raw as Record<string, unknown>;
      const triggerType = String(row.triggerType || row.trigger_type || '').trim();
      const platformPersistence = String(row.actionId || '').trim() === 'form.save'
        && String(row.sourceChannel || row.source_channel || '').trim() === 'platform_form_action';
      if (triggerType && triggerType !== 'click' && !platformPersistence) return;
      const key = String(row.actionKey || row.key || row.actionId || '').trim();
      if (!key) return;
      const target = parseMaybeJsonRecord(row.target);
      const button = parseMaybeJsonRecord(row.button);
      const clientMode = String(target.mode || target.client_mode || '').trim();
      const buttonName = String(button.name || button.method || '').trim();
      const nativeIdentity = parseMaybeJsonRecord(row.nativeIdentity || row.native_identity);
      const buttonType = String(button.type || button.buttonType || '').trim();
      const sourceWidgetId = String(row.sourceWidgetId || row.source_widget_id || '').trim();
      // Presentation and the executable adapter list must derive the execution
      // shape from the same rule, otherwise the renderer can show an action no
      // adapter can run (or drop one that can).
      const shape = resolveActionExecutionShape(row);
      merged.push({
        key,
        authorityActionId: String(row.actionId || row.action_id || '').trim(),
        backendIdentity: String(row.backendIdentity || row.backend_identity || '').trim() || undefined,
        nativeIdentity,
        actionSemantics: row.actionSemantics,
        actionSemanticsInvalid: row.actionSemanticsInvalid === true,
        label: String(row.label || key).trim() || key,
        kind: shape.kind,
        executionScope: String(row.executionScope || row.execution_scope || '').trim(),
        executionShape: shape,
        intent: String(row.intent || '').trim(),
        level: shape.level,
        selection: 'none',
        sourceWidgetId,
        targetScope: String(row.targetScope || row.target_scope || '').trim().toLowerCase(),
        target,
        target_model: String(target.model || '').trim(),
        payload: {
          method: buttonName,
          type: buttonType,
          server_action_id: button.server_action_id ?? button.serverActionId,
          xml_id: button.xml_id ?? button.xmlId,
          action_id: target.action_id,
          ref: target.ref || target.action_ref || target.xml_id || target.xmlid,
          url: target.url || target.route,
          target: target.target,
          mode: clientMode,
          client_mode: clientMode,
          domain_raw: target.domain_raw,
          context_raw: target.context_raw,
        },
        visible: row.visible,
        reasonCode: row.reasonCode,
        reasonMessage: row.reasonMessage,
        allowed: row.allowed,
        enabled: row.enabled,
        disabled: row.disabled,
        modifiers: row.modifiers,
        invisible: row.invisible,
        visible_profiles: Array.isArray(row.visibleProfiles)
          ? row.visibleProfiles
          : Array.isArray(row.visible_profiles)
            ? row.visible_profiles
          : ['create', 'edit', 'readonly'],
        required_params: row.required_params ?? row.requiredParams,
        requires_reason: row.requires_reason ?? row.requiresReason,
        presentation: row.presentation,
        presentationPriority: row.presentationPriority ?? row.presentation_priority,
        warning_message: parseMaybeJsonRecord(row.presentation).warning_message,
        action_safety: row.actionSafety ?? row.action_safety,
        refresh_policy: row.refreshPolicy ?? row.refresh_policy ?? projectionRefreshPolicyForMode(row.refreshMode),
        entitlementEvaluated: row.entitlementEvaluated ?? row.entitlement_evaluated,
        authorizationAllowed: row.authorizationAllowed ?? row.authorization_allowed,
        businessAvailable: row.businessAvailable ?? row.business_available,
      });
  });

  // Scene rows are presentation hints, never executable authority.  A V2 row
  // is the only source allowed to enter the form action bar.
  const identityCounts = new Map<string, number>();
  const actionIdCounts = new Map<string, number>();
  merged.forEach((row) => {
    const identity = String(row.backendIdentity || row.backend_identity || '').trim();
    const actionId = String(row.authorityActionId || row.actionId || row.action_id || '').trim();
    if (identity) identityCounts.set(identity, (identityCounts.get(identity) || 0) + 1);
    if (actionId) actionIdCounts.set(actionId, (actionIdCounts.get(actionId) || 0) + 1);
  });

  const dedup = new Set<string>();
  const out: ContractAction[] = [];
  for (const row of merged) {
    const authorityActionId = String(row.authorityActionId || row.actionId || row.action_id || '').trim();
    const backendIdentity = String(row.backendIdentity || row.backend_identity || '').trim();
    const sourceWidgetId = String(row.sourceWidgetId || row.source_widget_id || '').trim();
    if (!authorityActionId || !backendIdentity || !sourceWidgetId) continue;
    if (identityCounts.get(backendIdentity) !== 1 || actionIdCounts.get(authorityActionId) !== 1) continue;
    if (
      typeof row.allowed !== 'boolean'
      || typeof row.enabled !== 'boolean'
      || typeof row.disabled !== 'boolean'
      || row.entitlementEvaluated !== true
    ) continue;
    const rowLabel = normalizeActionLabel(row.label);
    const keyBase = String(row.key || row.name || rowLabel || '').trim();
    const key = dedup.has(keyBase) && rowLabel ? `${keyBase}:${rowLabel}` : keyBase;
    if (!key || dedup.has(key)) continue;
    dedup.add(key);
    const payload = parseMaybeJsonRecord(row.payload);
    const protocol = normalizeSceneActionProtocol(row);
    const targetRaw = parseMaybeJsonRecord(row.target);
    const declaredEntryTarget = parseMaybeJsonRecord(targetRaw.entry_target || targetRaw.entryTarget);
    const effectiveKind = protocol?.mutation ? 'mutation' : normalizeActionKind(row.kind);
    const presentation = parseMaybeJsonRecord(row.presentation);
    // The action contract owns presentation placement explicitly. In
    // particular, a native wizard footer must stay distinguishable from its
    // cancel/overflow siblings; targetScope describes execution impact and is
    // not a visual-region substitute.
    const level = String(
      presentation.region || row.presentationRegion || row.presentation_region || row.level || 'body',
    ).trim().toLowerCase();
    const actionReference = String(payload.ref || '').trim();
    const requestedActionId = toPositiveInt(payload.action_id)
      ?? toPositiveInt(actionReference)
      ?? toPositiveInt(row.actionId)
      ?? toPositiveInt(row.action_id);
    const requestedMenuId = toPositiveInt(targetRaw.menu_id || targetRaw.menuId);
    const hasWindowActionSelector = Boolean(requestedActionId || actionReference || requestedMenuId);
    const authorizedWindowTarget = effectiveKind === 'open' && hasWindowActionSelector && params.resolveActionReference
      ? params.resolveActionReference({ actionId: requestedActionId, actionReference, menuId: requestedMenuId })
      : null;
    const requiresAuthorizedResolution = Boolean(
      params.resolveActionReference && hasWindowActionSelector && effectiveKind === 'open',
    );
    const actionId = authorizedWindowTarget?.actionId ?? (requiresAuthorizedResolution ? null : requestedActionId);
    const menuId = authorizedWindowTarget?.menuId ?? (requiresAuthorizedResolution ? null : requestedMenuId);
    const openUrl = String(payload.url || row.url || '').trim();
    if (
      effectiveKind === 'open'
      && !actionId
      && !openUrl
      && authorityActionId !== 'form.save'
    ) continue;
    const methodName = detectObjectMethodFromActionKey(key, String(payload.method || row.method || '').trim());
    const selectionRaw = String(row.selection || 'none').trim().toLowerCase();
    const selection = selectionRaw === 'single' || selectionRaw === 'multi' ? selectionRaw : 'none';
    const visibleProfiles = (Array.isArray(row.visible_profiles) ? row.visible_profiles : ['create', 'edit'])
      .map((item) => String(item || '').trim().toLowerCase())
      .filter((item): item is 'create' | 'edit' | 'readonly' => ['create', 'edit', 'readonly'].includes(item));
    const prompts = readActionPromptDeclaration(row);
    const presentationTier = String(presentation.tier || '').trim().toLowerCase();
    const presentationPriority = toPositiveInt(
      row.presentationPriority
      ?? row.presentation_priority
      ?? presentation.priority
      ?? presentation.presentation_priority,
    ) ?? undefined;
    const presentationSemantic = String(presentation.semantic || '').trim();
    if (row.visible === false || row.invisible === true) continue;
    const declaredAuthorizationAllowed = row.authorizationAllowed === false
      ? false
      : row.authorizationAllowed === true
        ? true
        : null;
    // Contract actors without authorization do not receive a visible denial
    // action. Business-state and data-completeness denials remain visible.
    if (declaredAuthorizationAllowed === false) continue;
    const statuses = [...new Set(Object.values(params.v2ButtonStatus))];
    const identityStatuses = statuses.filter((candidate) => (
      String(candidate?.backendIdentity || '').trim() === backendIdentity
    ));
    const status = identityStatuses.length === 1
      ? identityStatuses[0]
      : identityStatuses.length > 1
        ? undefined
        : resolveV2ButtonStatus(key, params.v2ButtonStatus);
    if (!status || typeof status.visible !== 'boolean' || typeof status.disabled !== 'boolean') continue;
    if (status?.backendIdentity && status.backendIdentity !== backendIdentity) continue;
    // The button status is assembled once, against the record fields the
    // producer could see.  A *state-derived* hide is a statement about that
    // fetch-time state, so it defers to the declared modifier evaluated against
    // the live values the renderer already uses.  Authority reasons
    // (ACTION_NOT_ALLOWED, field/ACL policy, …) and unresolvable dependencies
    // keep blocking exactly as before.
    if (status.visible === false
      && !resolveStateDerivedStatus(row as unknown as ContractV2ActionRule, status, params.values || {})) continue;
    const contractAllowed = row.allowed === true;
    const contractEnabled = row.enabled === true;
    const contractDisabled = row.disabled === true;
    // Reuse the shape resolved once from the original declaration: the merged
    // row is a projection that no longer carries `button`/raw `target`, so
    // re-deriving here would silently disagree with the renderer.
    const executionShape = (row.executionShape as ActionRuleExecutionShape | undefined)
      ?? resolveActionExecutionShape(row);
    const needRecord = executionShape.requiresPersistedRecord;
    // The declared actor-authorization / business-availability deny is
    // authoritative on its own; the folded flags are only a producer shortcut.
    const declaredDenial = declaredActionAuthorityDenial(row);
    const authorizationAllowed = declaredAuthorizationAllowed === true
      || (
        declaredAuthorizationAllowed === null
        && contractAllowed
        && contractEnabled
        && !contractDisabled
        && status.disabled !== true
      );
    const requiresSavedRecord = needRecord && !params.recordId;
    const executionScope = String(row.executionScope || row.execution_scope || '').trim().toLowerCase();
    // Navigation is wholly declared by the contract: execution scope plus the
    // resolved Scene target. Missing target expression stays visible but fails
    // closed; the consumer never matches the action reference itself.
    const navigationTargetMissing = executionScope === 'navigation'
      && (
        String(declaredEntryTarget.type || '').trim() !== 'scene'
        || !String(declaredEntryTarget.scene_key || declaredEntryTarget.sceneKey || '').trim()
      );
    const qualifiesForExecution = authorizationAllowed
      && declaredDenial === ''
      && contractAllowed
      && contractEnabled
      && !contractDisabled
      && status.disabled !== true
      && !navigationTargetMissing;
    out.push({
      key,
      authorityActionId,
      backendIdentity,
      nativeIdentity: parseMaybeJsonRecord(row.nativeIdentity || row.native_identity),
      label: normalizeActionLabel(row.label, key),
      kind: effectiveKind,
      executionScope,
      level,
      selection,
      actionId,
      menuId,
      methodName,
      serverActionId: toPositiveInt(payload.server_action_id || payload.serverActionId),
      serverActionXmlId: String(payload.xml_id || payload.xmlId || '').trim(),
      // A type=action button is authorised against the current source record;
      // target.model names the window destination (often a transient wizard),
      // not the record whose Contract V2 authority is being executed.
      targetModel: effectiveKind === 'action'
        ? params.model
        : String(row.target_model || row.model || params.model || '').trim(),
      context: parseMaybeJsonRecord(payload.context_raw),
      domainRaw: String(payload.domain_raw || '').trim(),
      entryTarget: Object.keys(declaredEntryTarget).length ? declaredEntryTarget : authorizedWindowTarget?.entryTarget,
      sceneKey: String(
        targetRaw.scene_key
        || targetRaw.sceneKey
        || declaredEntryTarget.scene_key
        || authorizedWindowTarget?.sceneKey
        || row.scene_key
        || '',
      ).trim() || undefined,
      target: String(payload.target || targetRaw.target || '').trim(),
      url: openUrl,
      actionSemantics: row.actionSemanticsInvalid === true ? undefined : normalizeActionSemantics({
        actionId: authorityActionId,
        backendIdentity,
        actionSemantics: row.actionSemantics,
        intent: String(row.intent || '').trim(),
        target: targetRaw,
      }),
      enabled: qualifiesForExecution && !requiresSavedRecord,
      authorizationAllowed,
      requiresSavedRecord,
      canExecuteAfterSave: qualifiesForExecution && requiresSavedRecord,
      hint: status.disabled === true
        ? status.reasonMessage || status.reasonCode || 'disabled_by_status_contract'
        : needRecord && !params.recordId
          ? 'requires record id'
          : navigationTargetMissing
            ? 'navigation target unresolved'
          : declaredDenial
            ? String(row.reasonMessage || row.reasonCode || declaredDenial)
            : contractAllowed
              ? String(row.warning_message || '').trim()
              : String(row.reasonMessage || row.blocked_message || row.reason || row.reason_code || '').trim(),
      intent: String(row.intent || '').trim(),
      semantic: presentationSemantic,
      sourceWidgetId,
      clientMode: String(targetRaw.mode || targetRaw.client_mode || row.clientMode || row.client_mode || '').trim(),
      visibleProfiles,
      ...prompts,
      requiredParams: prompts.requiredParams ?? [],
      requiresReason: prompts.requiresReason === true || prompts.requiredParams?.includes('reason') === true,
      submissionRequirements: presentation.submission_requirements,
      presentationTier,
      presentationPriority,
      destructive: presentation.semantic === 'destructive',
      mutation: protocol?.mutation,
      refreshPolicy: protocol?.refresh_policy,
    });
  }
  const tierOrder: Record<string, number> = { primary: 0, secondary: 1, overflow: 2 };
  return out
    .map((action, index) => ({ action, index }))
    .sort((left, right) => (
      (tierOrder[left.action.presentationTier || ''] ?? 3)
        - (tierOrder[right.action.presentationTier || ''] ?? 3)
      || Number(right.action.presentationPriority || 0)
        - Number(left.action.presentationPriority || 0)
      || left.index - right.index
    ))
    .map(({ action }) => action)
    .filter((item) => (!item.visibleProfiles.length || item.visibleProfiles.includes(params.renderProfile)) && item.selection === 'none' && item.level !== 'toolbar');
}

export function isUnifiedSubmitMethod(methodName: string) {
  const method = String(methodName || '').trim();
  return method === 'action_submit'
    || method === 'action_submit_progress'
    || method === 'action_confirm'
    || method === 'button_confirm';
}

export function isUnifiedSubmitAction(action: ContractAction | null | undefined) {
  return Boolean(action && isUnifiedSubmitMethod(action.methodName));
}

/** Native occurrences borrow availability only from the resolved contract action. */
export function resolveNativeContractActionState(
  action: ContractAction | null,
  busy: boolean,
  busyActionIdentity = '',
) {
  if (!action) return {};
  const identity = String(busyActionIdentity || '').trim();
  const loading = Boolean(identity) && [
    String(action.backendIdentity || '').trim(),
    String(action.authorityActionId || '').trim(),
    String(action.key || '').trim(),
  ].filter(Boolean).includes(identity);
  return {
    disabled: busy || !action.enabled || loading,
    ...(loading ? { loading: true } : {}),
    title: action.hint || '',
  };
}
