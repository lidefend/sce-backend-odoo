import type {
  ContractV2Dictionary,
  ContractV2FormStructureContract,
  ContractV2NormalizedStore,
  ContractV2SourceContext,
} from './types';

export function asDict(value: unknown): ContractV2Dictionary {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as ContractV2Dictionary : {};
}

export function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function asText(value: unknown): string {
  return String(value || '').trim();
}

export function resolveContractV2FormStructureContract(
  store: ContractV2NormalizedStore | null,
): ContractV2FormStructureContract | null {
  return store?.snapshot.formStructureContract || null;
}

/**
 * A gated sub-region renders only on an explicit `allow`.  Every other state
 * (`deny`, `pending`, `coming_soon`) keeps it hidden, and a missing
 * authorization is hidden too.
 */
export function contractV2SurfaceAuthorizationAllows(
  authorization: { state?: string } | undefined | null,
): boolean {
  return String(authorization?.state || '').trim().toLowerCase() === 'allow';
}

export function resolveContractV2SourceContext(store: ContractV2NormalizedStore | null): ContractV2SourceContext {
  if (!store) return {};
  const dataMeta = asDict(store.snapshot.dataContract.dataMeta);
  const source = asDict(dataMeta.sourceContext);
  if (!Object.keys(source).length) return {};
  const context = asDict(source.context);
  const domain = asList(source.domain);
  const contextRaw = asText(source.contextRaw);
  const domainRaw = asText(source.domainRaw);
  const renderProfileRaw = asText(source.renderProfile).toLowerCase();
  const renderProfile = renderProfileRaw === 'create' || renderProfileRaw === 'edit' || renderProfileRaw === 'readonly'
    ? renderProfileRaw
    : '';
  return {
    ...(source.formViewId !== undefined ? { formViewId: source.formViewId as number } : {}),
    ...(Object.keys(context).length ? { context } : {}),
    ...(domain.length ? { domain } : {}),
    ...(contextRaw ? { contextRaw } : {}),
    ...(domainRaw ? { domainRaw } : {}),
    ...(renderProfile ? { renderProfile } : {}),
  };
}
