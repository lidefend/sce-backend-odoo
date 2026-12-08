import type { LocationQueryRaw } from 'vue-router';

const SCENE_BOUND_ROUTE_NAMES = new Set(['action', 'record', 'model-form']);

function text(value: unknown): string {
  if (Array.isArray(value)) return String(value[0] ?? '').trim();
  return String(value ?? '').trim();
}

/**
 * Preserve an already-authorized Scene identity across internal route hops.
 *
 * This is a continuity guard, not a Scene resolver: it never derives a key from
 * a model, menu, action or target. It only carries the Scene identity of the
 * current governed route into Action and record routes that would otherwise
 * deliver a new Contract V2 request without its admission binding.
 */
export function preserveSceneIdentityQuery(options: {
  routeName: unknown;
  query: LocationQueryRaw;
  currentSceneKey: unknown;
}): LocationQueryRaw | null {
  if (!SCENE_BOUND_ROUTE_NAMES.has(String(options.routeName || ''))) return null;
  const query = options.query || {};
  if (text(query.scene_key) || text(query.sceneKey) || text(query.scene)) return null;
  const sceneKey = text(options.currentSceneKey);
  return sceneKey ? { ...query, scene_key: sceneKey } : null;
}
