/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, type Ref } from 'vue';
import { contractGapError } from '../contract/contractGap';
import {
  resolveContractV2ActionRules,
  resolveContractV2SurfacePolicies,
} from '../contracts/v2/store';
import { resolveDeclaredSurfaceBudget } from '../runtime/actionViewSurfacePolicyBudget';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';
import type { ActionPresentation } from './useActionViewActionGroupingRuntime';

type Dict = Record<string, unknown>;

type ContractActionButton = {
  key: string;
  label: string;
  enabled?: boolean;
  hint?: string;
  selection?: 'none' | 'single' | 'multi';
  level?: string;
  visibleProfiles?: string[];
  kind?: string;
  actionId?: number | null;
  contractActionId?: string;
  backendIdentity?: string;
  sourceWidgetId?: string;
  sourceChannel?: string;
  executionScope?: string;
  methodName?: string;
  model?: string;
  target?: string;
  url?: string;
  context?: Dict;
  domainRaw?: string;
  mutation?: Dict;
  refreshPolicy?: Dict;
};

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
  strictContractMode: Ref<boolean>;
  toContractActionButton: (row: Dict, dedup: Set<string>) => ContractActionButton | null;
  resolveContractActionPresentation: (options: {
    strictContractMode: boolean;
    actionSurface: Dict;
    contractActionGroupsRaw: ContractActionGroupRaw[];
    allButtons: ContractActionButton[];
    actionPrimaryBudget: number;
    pageText: (key: string, fallback: string) => string;
  }) => ActionPresentation;
  pageText: (key: string, fallback: string) => string;
};

function resolveV2RefreshPolicy(refreshMode: string): Dict | undefined {
  const mode = String(refreshMode || '').trim().toLowerCase();
  if (mode === 'none') return undefined;
  if (mode === 'full') {
    return {
      on_success: ['scene_projection', 'workbench_projection'],
      mode: 'full',
      scope: 'page',
    };
  }
  return {
    on_success: ['scene_projection'],
    mode: mode || 'partial',
    scope: 'page',
  };
}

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
    const isOpen = intent === 'ui.contract';
    const sourceChannel = String(action.sourceChannel || '').trim();
    const declaredSelection = action.selection;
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
      kind: isOpen ? 'open' : String(button.type || 'object'),
      level: 'toolbar',
      target,
      payload: isOpen
        ? target
        : {
            method: button.name || key,
            type: button.type || 'object',
          },
      refresh_policy: resolveV2RefreshPolicy(action.refreshMode),
      target_model: String(target.model || '').trim(),
      selection: declaredSelection || (action.executionScope === 'recordset' ? 'multi' : 'none'),
      execution_scope: action.executionScope,
      unified_page_contract_v2_action_id: action.actionId,
      unified_page_contract_v2_backend_identity: action.backendIdentity,
      unified_page_contract_v2_source_widget_id: action.sourceWidgetId,
      unified_page_contract_v2_source_channel: sourceChannel,
      unified_page_contract_v2_refresh_mode: action.refreshMode,
    });
  }
  return normalized;
}

export function resolveLoadedActionPrimaryBudget(store: ContractV2NormalizedStore | null): number {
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
  const genericContractActionButtons = computed<ContractActionButton[]>(() => (
    contractActionButtons.value.filter(
      (action) => action.sourceChannel !== 'native_tree_toolbar_action',
    )
  ));

  const actionPrimaryBudget = computed(() => {
    return resolveLoadedActionPrimaryBudget(options.actionContract.value);
  });

  const contractActionPresentation = computed(() => {
    return options.resolveContractActionPresentation({
      strictContractMode: options.strictContractMode.value,
      actionSurface: {},
      contractActionGroupsRaw: [],
      allButtons: genericContractActionButtons.value,
      actionPrimaryBudget: actionPrimaryBudget.value,
      pageText: options.pageText,
    });
  });

  const contractPrimaryActions = computed<ContractActionButton[]>(() => {
    return (contractActionPresentation.value.primaryActions || []) as ContractActionButton[];
  });

  const contractOverflowActionGroups = computed<ActionGroup[]>(() => {
    return (contractActionPresentation.value.overflowActionGroups || []) as ActionGroup[];
  });

  const contractActionCount = computed(() => contractActionButtons.value.length);

  return {
    contractActionButtons,
    contractActionCount,
    collectionToolbarActions,
    contractPrimaryActions,
    contractOverflowActionGroups,
  };
}
