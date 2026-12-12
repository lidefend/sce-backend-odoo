function firstText(value: unknown): string {
  const item = Array.isArray(value) ? value[0] : value;
  return String(item ?? '').trim();
}

export function resolveContractFormRouteModel(options: {
  routeName?: unknown;
  routeModel?: unknown;
  queryModel?: unknown;
  bootstrapModel?: unknown;
  contractModel?: unknown;
}): string {
  if (options.routeName === 'page') return firstText(options.bootstrapModel);
  return firstText(options.routeModel)
    || firstText(options.queryModel)
    || firstText(options.bootstrapModel)
    || firstText(options.contractModel);
}

export function resolveContractFormRouteRecordId(options: {
  routeRecordId?: unknown;
  queryRecordId?: unknown;
  bootstrapRecordId?: unknown;
}): number | null {
  const bootstrapRecordId = Number(options.bootstrapRecordId || 0);
  if (Number.isFinite(bootstrapRecordId) && bootstrapRecordId > 0) return Math.trunc(bootstrapRecordId);
  const raw = firstText(options.routeRecordId) || firstText(options.queryRecordId);
  if (!raw || raw === 'new') return null;
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}
