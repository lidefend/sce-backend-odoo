// Read the exact native form facts captured by the existing browser probes.
export function captureNativeForm(data) {
  if (!data || data.pageInfo?.viewType !== 'form' || data.workflowContract
      || !Array.isArray(data.actionContract?.actionRuleList)
      || !Array.isArray(data.statusContract?.buttonStatus)) return null;
  const layoutContract = data.layoutContract || {};
  const queue = [...(layoutContract.containerTree || [])];
  let statusbar = null;
  while (queue.length && !statusbar) {
    const node = queue.shift();
    const attrs = node.attributes || {};
    if ((attrs.widget || node.widget || node.fieldInfo?.widget) === 'statusbar') {
      statusbar = {
        field: String(node.name || node.fieldCode || attrs.name || node.fieldInfo?.name || ''),
        readonly: [true, '1', 1, 'True'].includes(attrs.readonly ?? node.readonly ?? node.fieldInfo?.readonly),
      };
    } else if (Array.isArray(node.children)) {
      queue.push(...node.children);
    }
  }
  return {
    layoutContract,
    statusbar,
    mainData: data.dataContract?.mainData || {},
    actionRules: data.actionContract.actionRuleList,
    buttonStatus: data.statusContract.buttonStatus,
    globalStatus: data.statusContract.globalStatus || {},
    pageInfo: data.pageInfo,
  };
}

export function visibleNativeObjectActions(contract, methods) {
  const actions = [];
  for (const rule of contract.actionRules) {
    const method = rule.nativeIdentity?.type === 'object' && rule.nativeIdentity?.authoritative
      ? rule.button?.name : '';
    if (!method || !rule.backendIdentity || !methods.includes(method)) continue;
    const states = contract.buttonStatus.filter((status) => status.backendIdentity === rule.backendIdentity);
    if (states.length !== 1 || states[0].visible !== true) continue;
    const [status] = states;
    actions.push({
      key: method,
      method,
      label: String(rule.label || rule.actionLabel || ''),
      enabled: rule.allowed === true && rule.enabled === true && rule.disabled === false
        && rule.entitlementEvaluated === true && rule.authorizationAllowed !== false
        && rule.businessAvailable !== false && status.disabled === false,
      reasonCode: String(status.reasonCode || rule.reasonCode || ''),
      blockedMessage: String(status.reasonMessage || rule.reasonMessage || ''),
    });
  }
  return actions;
}
