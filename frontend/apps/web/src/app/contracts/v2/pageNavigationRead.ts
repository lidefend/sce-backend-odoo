import type { RouteLocationNormalized } from 'vue-router';
import { currentContextEpoch, isCurrentContextEpoch } from '../../contextEpoch';
import { loadSceneContractV2, type ContractV2LoadOptions, type ContractV2LoadResult } from './client';
import { normalizeScenePageViewType, resolveScenePageKey } from './pageEntry';

type SceneRoute = Pick<RouteLocationNormalized, 'meta' | 'params' | 'query'>;

const navigationReads = new WeakMap<SceneRoute['meta'], {
  epoch: number;
  result: Promise<ContractV2LoadResult>;
}>();

export function sceneNavigationOptions(query: SceneRoute['query']): ContractV2LoadOptions {
  function text(key: string): string | undefined {
    const value = query[key];
    return String(Array.isArray(value) ? value[0] ?? '' : value ?? '').trim() || undefined;
  }
  return {
    recordId: Number(text('record_id')) || undefined,
    renderProfile: text('render_profile') as ContractV2LoadOptions['renderProfile'],
    viewType: normalizeScenePageViewType(query.view_mode) || undefined,
    contextRaw: text('context_raw'),
    previewToken: text('preview_token'),
    previewRoleKey: text('preview_role_key'),
  };
}

export function startSceneNavigationRead(route: SceneRoute): void {
  const sceneKey = resolveScenePageKey(route.params.sceneKey);
  if (!sceneKey) return;
  const epoch = currentContextEpoch();
  const result = loadSceneContractV2(sceneKey, sceneNavigationOptions(route.query));
  // Keep the original rejection for the committed page, which owns error presentation.
  void result.catch(() => {});
  // Vue Router creates a new meta object for each navigation, including revisits.
  navigationReads.set(route.meta, { epoch, result });
}

export function takeSceneNavigationRead(meta: SceneRoute['meta']): Promise<ContractV2LoadResult> | undefined {
  const read = navigationReads.get(meta);
  navigationReads.delete(meta);
  if (read && isCurrentContextEpoch(read.epoch)) return read.result;
}
