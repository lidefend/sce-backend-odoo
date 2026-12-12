import type { LocationQueryRaw, RouteLocationRaw } from 'vue-router';
import { capabilityTooltip, evaluateCapabilityPolicy, type CapabilityCatalog } from '../capabilityPolicy';
import { buildPageRouteTarget, resolveScenePageKey } from '../contracts/v2/pageEntry';
import type { PageBlockActionEvent, PageOrchestrationContract } from '../pageOrchestration';
import type { SceneTile } from '../resolvers/sceneRegistry';
import { buildEntryTargetRouteTarget } from '../routeQuery';

export const WORKBENCH_TILES_SOURCE = 'ds_section_tiles';
export const WORKBENCH_TILE_ACTION = 'open_scene';

type WorkbenchSceneTile = SceneTile & {
  allowed?: boolean;
  scene_key?: string;
  sceneKey?: string;
};

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function resolveWorkbenchTileTarget(
  tile: WorkbenchSceneTile,
  policyEnabled: boolean,
  query: LocationQueryRaw,
): RouteLocationRaw | null {
  if (!policyEnabled || tile.allowed === false) return null;

  const payload = tile.payload;
  const declaredScene = text(tile.scene_key) || text(tile.sceneKey) || text(payload?.scene_key) || text(payload?.sceneKey);
  const sceneKey = resolveScenePageKey(declaredScene);
  if (declaredScene && !sceneKey) return null;
  const record = payload?.record_entry;
  if (sceneKey && record !== undefined) {
    if (!record || typeof record !== 'object' || Array.isArray(record)) return null;
    const recordEntry = record as Record<string, unknown>;
    const rawId = recordEntry.record_id;
    const recordId = typeof rawId === 'number' ? rawId : Number(text(rawId));
    if (!text(recordEntry.model) || !Number.isSafeInteger(recordId) || recordId < 1) return null;
    return buildEntryTargetRouteTarget({ scene_key: sceneKey, record_entry: recordEntry }, { query });
  }
  if (sceneKey) return buildPageRouteTarget(sceneKey, query) as RouteLocationRaw;

  const path = text(tile.route);
  if (path.startsWith('/') && !path.startsWith('//') && !path.includes('\\')) {
    return { path, query };
  }
  return null;
}

export function projectWorkbenchTiles(
  tiles: WorkbenchSceneTile[],
  scope: {
    available: string[];
    catalog: CapabilityCatalog | null;
    query: LocationQueryRaw;
    unavailableLabel: string;
  },
) {
  const keyCounts = new Map<string, number>();
  for (const tile of tiles) {
    const key = text(tile.key);
    keyCounts.set(key, (keyCounts.get(key) || 0) + 1);
  }

  const targets = new Map<string, RouteLocationRaw>();
  const rows = tiles.map((tile, index) => {
    const key = text(tile.key);
    const unique = key !== '' && keyCounts.get(key) === 1;
    const policy = evaluateCapabilityPolicy({ source: tile, available: scope.available, catalog: scope.catalog });
    const target = unique ? resolveWorkbenchTileTarget(tile, policy.state === 'enabled', scope.query) : null;
    if (target) targets.set(key, target);

    const unavailableReason = target ? '' : (
      text(tile.reason) || capabilityTooltip(policy) || text(tile.reason_code) || scope.unavailableLabel
    );
    return {
      id: unique ? `tile:${key}` : `row:${index}`,
      key,
      icon: tile.icon,
      title: tile.title || key || `入口 ${index + 1}`,
      hint: [tile.subtitle, unavailableReason].filter(Boolean).join(' · '),
      actionable: target !== null,
      unavailableReason,
    };
  });
  return { rows, targets };
}

export function resolveWorkbenchBlockAction(
  contract: PageOrchestrationContract,
  event: PageBlockActionEvent,
): { kind: 'tile' | 'action'; key: string } | null {
  const { actionKey, blockKey, zoneKey, item } = event;
  if (!actionKey) return null;

  if (!zoneKey && !blockKey) {
    return contract.page?.global_actions?.filter((action) => action.key === actionKey).length === 1
      ? { kind: 'action', key: actionKey }
      : null;
  }

  const zones = contract.zones?.filter((zone) => zone.key === zoneKey);
  if (!zoneKey || !blockKey || zones?.length !== 1) return null;
  const blocks = zones[0].blocks?.filter((block) => block.key === blockKey);
  if (blocks?.length !== 1 || blocks[0].payload?.enabled === false) return null;
  const block = blocks[0];

  if (item && Object.keys(item).length) {
    const tileKey = text(item.tile_key);
    return actionKey === WORKBENCH_TILE_ACTION
      && block.block_type === 'entry_grid'
      && block.data_source === WORKBENCH_TILES_SOURCE
      && tileKey
      ? { kind: 'tile', key: tileKey }
      : null;
  }

  return block.actions?.filter((action) => action.key === actionKey).length === 1
    ? { kind: 'action', key: actionKey }
    : null;
}
