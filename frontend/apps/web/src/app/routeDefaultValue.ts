export function normalizeRouteDefault(value: unknown) {
  const raw = Array.isArray(value) ? value[value.length - 1] : value;
  if (typeof raw !== 'string') return raw;
  const normalized = raw.trim();
  if (!normalized) return '';
  if (normalized === 'true') return true;
  if (normalized === 'false') return false;
  if (/^-?\d+(\.\d+)?$/.test(normalized)) return Number(normalized);
  return normalized;
}

export function readRouteCreateDefaults(query: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(query)
    .filter(([key]) => /^default_[a-zA-Z_][a-zA-Z_0-9]*$/.test(key) && !key.endsWith('_label'))
    .map(([key, value]) => [key, normalizeRouteDefault(value)]));
}
