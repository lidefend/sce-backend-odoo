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
  primaryActions: ContractActionButton[];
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

  function resolveContractPrimaryActions(options: {
    groups: ActionGroup[];
    allButtons: ContractActionButton[];
    actionPrimaryBudget: number;
  }): ContractActionButton[] {
    const declared = options.allButtons
      .filter((action) => String(action.presentationTier || '').trim().toLowerCase() === 'primary')
      .sort((left, right) => (
        Number(right.presentationPriority || 0) - Number(left.presentationPriority || 0)
        || String(left.key).localeCompare(String(right.key))
      ));
    if (declared.length > options.actionPrimaryBudget) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'actionContract.actionRuleList[presentation.tier=primary]',
        requiredDeclarationLayer: 'P0:smart_core:contract_governance_user_surface.actions_primary_max',
      }, '声明的主动作数量超过 surface_policies.actions_primary_max');
    }
    return declared;
  }

  function resolveContractOverflowActions(options: {
    allButtons: ContractActionButton[];
    primaryActions: ContractActionButton[];
  }): ContractActionButton[] {
    const primaryKeys = new Set(options.primaryActions.map((item) => item.key));
    return options.allButtons.filter((item) => !primaryKeys.has(item.key));
  }

  function resolveContractOverflowActionGroups(options: {
    groups: ActionGroup[];
    allButtons: ContractActionButton[];
    primaryActions: ContractActionButton[];
    pageText: (key: string, fallback: string) => string;
  }): ActionGroup[] {
    const primaryKeys = new Set(options.primaryActions.map((item) => item.key));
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
    actionPrimaryBudget: number;
    pageText: (key: string, fallback: string) => string;
  }): ActionPresentation {
    const groups = resolveContractActionGroups({
      contractActionGroupsRaw: options.contractActionGroupsRaw,
      allButtons: options.allButtons,
      pageText: options.pageText,
    });
    const primaryActions = resolveContractPrimaryActions({
      groups,
      allButtons: options.allButtons,
      actionPrimaryBudget: options.actionPrimaryBudget,
    });
    const overflowActionGroups = resolveContractOverflowActionGroups({
      groups,
      allButtons: options.allButtons,
      primaryActions,
      pageText: options.pageText,
    });

    return {
      groups,
      primaryActions,
      overflowActionGroups,
    };
  }

  return {
    resolveContractActionGroups,
    resolveContractPrimaryActions,
    resolveContractOverflowActions,
    resolveContractOverflowActionGroups,
    resolveContractActionPresentation,
  };
}
