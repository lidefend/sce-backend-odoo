/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, type Ref } from 'vue';
import { contractGapError } from '../contract/contractGap';
import { evaluateNativeModifierValue, resolveDeclaredModifierFieldValue } from '../modifierEngine';
import {
  resolveContractV2ActionRules,
  resolveContractV2SurfacePolicies,
} from '../contracts/v2/store';
import { resolveDeclaredSurfaceBudget } from '../runtime/actionViewSurfacePolicyBudget';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';
import { projectionRefreshPolicyForMode } from '../projectionRefreshRuntime';
import type { ContractActionButton } from './useActionViewContractActionButtonRuntime';
import type { ActionPresentation } from './useActionViewActionGroupingRuntime';

type Dict = Record<string, unknown>;

type ContractActionGroupRaw = {
  key?: string;
  label?: string;
  actions?: Array<Record<string, unknown>>;
};

type ActionGroup = {
  key: string;
  label: string;
  actions: ContractActionButton[];
};

type UseActionViewActionPresentationRuntimeOptions = {
  actionContract: Ref<ContractV2NormalizedStore | null>;
  toContractActionButton: (row: Dict, dedup: Set<string>) => ContractActionButton | null;
  resolveContractActionPresentation: (options: {
    contractActionGroupsRaw: ContractActionGroupRaw[];
    allButtons: ContractActionButton[];
    primaryTierBudget: number;
    pageText: (key: string, fallback: string) => string;
  }) => ActionPresentation;
  pageText: (key: string, fallback: string) => string;
};

export function normalizeV2ActionRows(store: ContractV2NormalizedStore | null): Array<Record<string, unknown>> {
  const rows = resolveContractV2ActionRules(store);
  const normalized: Array<Record<string, unknown>> = [];
  for (const action of rows) {
    if (!action || typeof action !== 'object') continue;
    // An unauthorized or not-allowed action must not be projected as a
    // clickable toolbar entry.  In particular the denied `list.create` rule
    // (entry authorizes creation, but the current principal does not) would
    // otherwise surface as a clickable 项目立项 quick action.
    if (action.allowed === false || action.authorizationAllowed === false) continue;
    const actionId = String(action.actionId || '').trim();
    const actionKey = String(action.actionKey || '').trim();
    // The list toolbar owns `action.list.create` exclusively.  Projecting it
    // again as a quick action would expose a second 新建 entry whose click
    // destination (source-list menu) differs from the dedicated button.
    if (actionId === 'action.list.create' || actionKey === 'list.create') continue;
    const key = actionKey || actionId;
    if (!key) continue;
    const intent = String(action.intent || '').trim();
    const target = action.target && typeof action.target === 'object' && !Array.isArray(action.target) ? action.target : {};
    const button = action.button && typeof action.button === 'object' && !Array.isArray(action.button) ? action.button : {};
    const executionScope = String(action.executionScope || '').trim();
    const isOpen = intent === 'ui.contract' || executionScope === 'navigation';
    const sourceChannel = String(action.sourceChannel || '').trim();
    const declaredSelection = action.selection;
    const rowButton = sourceChannel === 'native_tree_row_action' && action.executionScope === 'record'
      && button.type === 'object';
    if (sourceChannel === 'native_tree_row_action' && !rowButton) continue;
    const report = intent === 'file.download';
    if (report && (declaredSelection !== 'multi' || executionScope !== 'recordset' || action.authorizationAllowed !== true
      || action.entitlementEvaluated !== true || action.allowed !== true || action.enabled !== true || action.disabled !== false)) continue;
    const nativeButton = rowButton || !report && !isOpen && (intent === 'execute_button' || sourceChannel === 'native_tree_toolbar_action');
    if (sourceChannel === 'native_tree_toolbar_action' && !declaredSelection) {
      throw contractGapError(
        {
          kind: 'contract_defect',
          missing: 'actionContract.actionRuleList[].selection',
          requiredDeclarationLayer: 'P0:native tree toolbar action projection',
        },
        '原生树工具栏动作缺少选择范围声明：前端不猜测动作作用于哪些记录',
      );
    }
    normalized.push({
      key,
      label: String(action.label || key).trim() || key,
      intent,
      native_button: nativeButton,
      native_authorized: action.allowed === true && action.enabled === true && action.disabled === false
        && action.entitlementEvaluated === true && action.businessAvailable !== false,
      enabled: action.enabled !== false && action.disabled !== true && action.businessAvailable !== false,
      reason_message: action.reasonMessage || action.reasonCode,
      kind: report ? 'report' : isOpen ? 'open' : String(button.type || ''),
      action_safety: action.actionSafety,
      required_params: action.required_params,
      requires_reason: action.requires_reason,
      level: rowButton ? 'row' : 'toolbar',
      target,
      payload: isOpen
        ? target
        : {
            method: button.name,
            type: button.type,
            server_action_id: button.server_action_id ?? button.serverActionId,
            xml_id: button.xml_id ?? button.xmlId,
            context: button.context ?? button.context_raw ?? button.contextRaw,
          },
      refresh_policy: action.refreshPolicy ?? projectionRefreshPolicyForMode(action.refreshMode),
      target_model: String(target.model || '').trim(),
      selection: declaredSelection || (action.executionScope === 'recordset' ? 'multi' : 'none'),
      execution_scope: executionScope,
      unified_page_contract_v2_action_id: action.actionId,
      unified_page_contract_v2_backend_identity: action.backendIdentity,
      unified_page_contract_v2_source_widget_id: action.sourceWidgetId,
      unified_page_contract_v2_source_channel: sourceChannel,
      unified_page_contract_v2_refresh_mode: action.refreshMode,
      presentation: action.presentation,
      presentation_priority: action.presentationPriority,
    });
  }
  return normalized;
}

export function resolveLoadedPrimaryTierBudget(store: ContractV2NormalizedStore | null): number {
  if (!store) return 0;
  return resolveDeclaredSurfaceBudget(
    resolveContractV2SurfacePolicies(store),
    'actions_primary_max',
  );
}

export function useActionViewActionPresentationRuntime(options: UseActionViewActionPresentationRuntimeOptions) {
  const contractActionButtons = computed<ContractActionButton[]>(() => {
    const contract = options.actionContract.value;
    const merged = normalizeV2ActionRows(contract);
    const dedup = new Set<string>();
    return merged
      .map((row) => options.toContractActionButton(row, dedup))
      .filter((item): item is ContractActionButton => Boolean(item));
  });
  const collectionToolbarActions = computed<ContractActionButton[]>(() => (
    contractActionButtons.value.filter(
      (action) => action.sourceChannel === 'native_tree_toolbar_action',
    )
  ));
  const rowRules = computed(() => new Map(resolveContractV2ActionRules(options.actionContract.value)
    .filter(rule => rule.sourceChannel === 'native_tree_row_action')
    .map(rule => [rule.actionId, rule])));
  const collectionRowActions = computed(() => contractActionButtons.value
    .filter(action => action.level === 'row' && action.authorityEnabled && action.contractActionId
      && action.backendIdentity && action.sourceWidgetId && action.methodName));
  function resolveCollectionRowActions(row: Dict) {
    const meta = options.actionContract.value?.snapshot.dataContract.dataMeta;
    return collectionRowActions.value.filter(action => {
      const rule = rowRules.value.get(action.contractActionId || '');
      const visibility: unknown = rule?.visible;
      if (!rule || visibility === false) return false;
      const visible = rule.visible ?? {};
      const attrs = visible.attrs && typeof visible.attrs === 'object' ? visible.attrs as Dict : {};
      if (Array.isArray(visible.domain) && visible.domain.length) return false;
      if (Array.isArray(visible.states) && visible.states.length && !visible.states.includes(row.state)) return false;
      try {
        return !evaluateNativeModifierValue(
          rule.invisible ?? rule.modifiers?.invisible ?? attrs.invisible,
          field => {
            if (field === '$native.fieldTypes') return meta?.nativeModifierFieldTypes;
            if (field === '$native.context') return meta?.sourceContext?.context;
            return resolveDeclaredModifierFieldValue(row, null, field);
          },
        );
      } catch {
        return false;
      }
    });
  }
  const genericContractActionButtons = computed<ContractActionButton[]>(() => (
    contractActionButtons.value.filter(
      (action) => action.level !== 'row' && action.sourceChannel !== 'native_tree_toolbar_action',
    )
  ));

  const primaryTierBudget = computed(() => {
    return resolveLoadedPrimaryTierBudget(options.actionContract.value);
  });

  const contractActionPresentation = computed(() => {
    return options.resolveContractActionPresentation({
      contractActionGroupsRaw: [],
      allButtons: genericContractActionButtons.value,
      primaryTierBudget: primaryTierBudget.value,
      pageText: options.pageText,
    });
  });

  const contractPrimaryTierActions = computed<ContractActionButton[]>(() => {
    return (contractActionPresentation.value.primaryTierActions || []) as ContractActionButton[];
  });

  const contractOverflowActionGroups = computed<ActionGroup[]>(() => {
    return (contractActionPresentation.value.overflowActionGroups || []) as ActionGroup[];
  });

  const contractActionCount = computed(() => contractActionButtons.value.length);

  return {
    contractActionButtons,
    contractActionCount,
    collectionToolbarActions,
    collectionRowActions,
    resolveCollectionRowActions,
    contractPrimaryTierActions,
    contractOverflowActionGroups,
  };
}
