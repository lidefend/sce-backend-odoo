/** Resolve the Scene identity from the canonical route shape, not one query convention. */
export function resolveSceneRouteKey(options: {
  params?: Record<string, unknown> | null;
  meta?: Record<string, unknown> | null;
  query?: Record<string, unknown> | null;
}): string {
  const params = options.params || {};
  const meta = options.meta || {};
  const query = options.query || {};
  const candidates = [
    params.sceneKey,
    params.scene_key,
    meta.sceneKey,
    meta.scene_key,
    query.scene_key,
    query.scene,
  ];
  for (const candidate of candidates) {
    const raw = String(candidate || '');
    const queryIndex = raw.indexOf('?');
    const value = (queryIndex >= 0 ? raw.slice(0, queryIndex) : raw).trim();
    if (value) return value;
  }
  return '';
}

export function matchesRoleHomeScenePath(route: string | null, sceneKey: string): boolean {
  const path = route?.split(/[?#]/, 1)[0];
  const match = path?.match(/^\/s\/([^/]+)$/);
  return Boolean(match && match[1] === encodeURIComponent(sceneKey));
}
