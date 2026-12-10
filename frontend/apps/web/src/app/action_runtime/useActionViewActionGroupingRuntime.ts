import { contractGapError } from '../contract/contractGap';

type ContractActionButton = {
  key: string;
  presentationTier?: string;
  presentationPriority?: number;
};

type ActionGroup = {
  key: string;
  label: string;
  actions: ContractActionButton[];
};

export type ActionPresentation = {
  groups: ActionGroup[];
  primaryTierActions: ContractActionButton[];
  overflowActionGroups: ActionGroup[];
};

type ContractActionGroupRaw = {
  key?: string;
  label?: string;
  actions?: Array<Record<string, unknown>>;
};

export function useActionViewActionGroupingRuntime() {
  function resolveContractActionGroups(options: {
    contractActionGroupsRaw: ContractActionGroupRaw[];
    allButtons: ContractActionButton[];
    pageText: (key: string, fallback: string) => string;
  }): ActionGroup[] {
    const all = options.allButtons;
    if (!all.length) return [];
    const map = new Map(all.map((item) => [item.key, item]));

    const grouped: ActionGroup[] = [];
    const used = new Set<string>();
    for (const row of options.contractActionGroupsRaw) {
      const groupKey = String(row?.key || '').trim();
      if (!groupKey) continue;
      const rows = Array.isArray(row?.actions) ? row.actions : [];
      const actions: ContractActionButton[] = [];
      for (const item of rows) {
        const key = String(item?.key || '').trim();
        if (!key || used.has(key)) continue;
        const resolved = map.get(key);
        if (!resolved) continue;
        used.add(key);
        actions.push(resolved);
      }
      if (actions.length) grouped.push({ key: groupKey, label: String(row?.label || groupKey), actions });
    }
    if (!grouped.length) {
      grouped.push({ key: 'flat', label: options.pageText('group_label_flat', '操作'), actions: all });
    }
    return grouped;
  }

  function resolveContractPrimaryTierActions(options: {
    allButtons: ContractActionButton[];
    primaryTierBudget: number;
  }): ContractActionButton[] {
    // Collection pages consume presentation tiers, not a singular primary-action
    // business semantic. primaryResolution remains form/record-state authority.
    const declared = options.allButtons
      .filter((action) => String(action.presentationTier || '').trim().toLowerCase() === 'primary')
      .sort((left, right) => (
        Number(right.presentationPriority || 0) - Number(left.presentationPriority || 0)
        || String(left.key).localeCompare(String(right.key))
      ));
    if (declared.length > options.primaryTierBudget) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'actionContract.actionRuleList[presentation.tier=primary]',
        requiredDeclarationLayer: 'P0:smart_core:actionContract.surfacePolicies.actions_primary_max',
      }, '声明的主呈现层级动作数量超过 actionContract.surfacePolicies.actions_primary_max');
    }
    return declared;
  }

  function resolveContractOverflowActions(options: {
    allButtons: ContractActionButton[];
    primaryTierActions: ContractActionButton[];
  }): ContractActionButton[] {
    const primaryKeys = new Set(options.primaryTierActions.map((item) => item.key));
    return options.allButtons.filter((item) => !primaryKeys.has(item.key));
  }

  function resolveContractOverflowActionGroups(options: {
    groups: ActionGroup[];
    allButtons: ContractActionButton[];
    primaryTierActions: ContractActionButton[];
    pageText: (key: string, fallback: string) => string;
  }): ActionGroup[] {
    const primaryKeys = new Set(options.primaryTierActions.map((item) => item.key));
    const actions = options.allButtons.filter((item) => !primaryKeys.has(item.key));
    if (!actions.length) return [];
    return [{
      key: 'overflow',
      label: options.pageText('group_label_more_actions', '更多操作'),
      actions,
    }];
  }

  function resolveContractActionPresentation(options: {
    contractActionGroupsRaw: ContractActionGroupRaw[];
    allButtons: ContractActionButton[];
    primaryTierBudget: number;
    pageText: (key: string, fallback: string) => string;
  }): ActionPresentation {
    const groups = resolveContractActionGroups({
      contractActionGroupsRaw: options.contractActionGroupsRaw,
      allButtons: options.allButtons,
      pageText: options.pageText,
    });
    const primaryTierActions = resolveContractPrimaryTierActions({
      allButtons: options.allButtons,
      primaryTierBudget: options.primaryTierBudget,
    });
    const overflowActionGroups = resolveContractOverflowActionGroups({
      groups,
      allButtons: options.allButtons,
      primaryTierActions,
      pageText: options.pageText,
    });

    return {
      groups,
      primaryTierActions,
      overflowActionGroups,
    };
  }

  return {
    resolveContractActionGroups,
    resolveContractPrimaryTierActions,
    resolveContractOverflowActions,
    resolveContractOverflowActionGroups,
    resolveContractActionPresentation,
  };
}
