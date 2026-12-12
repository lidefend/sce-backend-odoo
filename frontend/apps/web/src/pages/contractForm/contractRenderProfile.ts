export type ContractRenderProfile = 'create' | 'edit' | 'readonly';

export function contractLoadProfileOptions(profile: ContractRenderProfile): {
  renderProfile: ContractRenderProfile;
} {
  return { renderProfile: profile };
}

export function resolveRequestedContractRenderProfile(input: {
  routeName: unknown;
  recordId: number | null;
  requestedProfile?: unknown;
}): ContractRenderProfile {
  const routeName = String(input.routeName || '').trim();
  if (input.recordId && (input.requestedProfile === 'edit' || input.requestedProfile === 'readonly')) {
    return input.requestedProfile;
  }
  if (routeName === 'record') return 'readonly';
  if (routeName === 'model-form' || routeName === 'page') return input.recordId ? 'edit' : 'create';
  return input.recordId ? 'edit' : 'create';
}

export function resolveEffectiveContractRenderProfile(input: {
  backendProfile?: unknown;
  normalizedReady: boolean;
  requestedProfile: ContractRenderProfile;
}): ContractRenderProfile {
  const backendProfile = String(input.backendProfile || '').trim().toLowerCase();
  if (backendProfile === 'readonly' || backendProfile === 'edit' || backendProfile === 'create') {
    return backendProfile;
  }
  return input.normalizedReady ? 'readonly' : input.requestedProfile;
}
