import { nativeRelationContextReference } from '@sc/schema';
import type { ContractV2Container, ContractV2NormalizedStore } from '../../app/contracts/v2';

export function relationCandidateKey(field: string, widgetId?: string): string {
  return widgetId ? `occurrence:${widgetId}` : field;
}

export function resolveNativeRelationField(
  store: ContractV2NormalizedStore, field: string, widgetId: string,
): ContractV2Container | undefined {
  const matches: ContractV2Container[] = [];
  function walk(nodes: ContractV2Container[]) {
    for (const node of nodes) {
      if (node.type === 'field') {
        if (node.widgetId === widgetId && (node.fieldCode || node.name) === field) matches.push(node);
      } else walk(node.children);
    }
  }
  walk(store.snapshot.layoutContract.containerTree);
  return matches.length === 1 ? matches[0] : undefined;
}

export function resolveWebRelationContext(
  node: ContractV2Container | undefined, field: string, model: string, recordId: number, descriptorContext: unknown,
) {
  const source = node?.fieldInfo?.relationContext;
  if (source !== undefined) {
    const identity = node?.nativeIdentity;
    if (!identity?.authoritative || identity.kind !== 'field' || identity.name !== field
      || identity.model !== model || identity.viewType !== 'form' || !identity.viewId || !identity.nativeLocator) return null;
    return nativeRelationContextReference(source, field, {
      model, id: recordId, viewId: identity.viewId, locator: identity.nativeLocator,
    });
  }
  const context = node?.attributes?.context ?? node?.fieldInfo?.context ?? node?.context ?? descriptorContext;
  if (context === undefined || context === null || context === '' || context === '{}'
    || (typeof context === 'object' && !Array.isArray(context) && !Object.keys(context).length)) return undefined;
  return null;
}
