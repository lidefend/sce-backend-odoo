import type { CanonicalNavigationNode } from '@sc/schema';
import type {
  BusinessScenario,
  ScenarioBusinessCenter,
  ScenarioCenterPlacement,
  ScenarioMenu,
} from '../composables/useScenarioActivation';
import { businessNavigationRootKey } from './canonicalNavigation';
import { roleHomeScenePathSegment } from './sceneEntryContract';

type SidebarScenario = Pick<BusinessScenario, 'scene_key' | 'name' | 'scenario_sequence'> & {
  menus: ScenarioMenu[];
  released_menu_count: number;
};
export type EnterpriseSceneGroup = {
  center: Pick<ScenarioBusinessCenter, 'key' | 'name' | 'sequence'>;
  scenarios: Array<{
    row: Pick<BusinessScenario, 'scene_key' | 'name' | 'scenario_sequence'>;
    placement: Pick<ScenarioCenterPlacement, 'menus' | 'released_menu_count'>;
  }>;
};

const pending = {
  authorization: { label: '待授权', reason: '企业已有生效菜单，当前账号尚无办理入口' },
  inactive: { label: '暂无生效菜单', reason: '请在业务场景配置中检查该场景的菜单启用状态' },
  unknown: { label: '暂无办理入口', reason: '当前账号没有可办理的入口，菜单生效情况尚未确认' },
};

function displayNode(
  key: string,
  label: string,
  order: number,
  parentChain: CanonicalNavigationNode['parentChain'],
  status?: typeof pending.authorization,
): CanonicalNavigationNode {
  return {
    key, label, order, parentChain,
    menuId: null, actionId: null, route: null, icon: null, children: [],
    authority: { state: 'container', source: 'enterprise.scenario.catalog', key },
    state: status ? 'disabled' : 'container', disabledReason: status?.reason ?? null,
    source: { key, meta: status ? { badge_label: status.label } : { default_expanded: key === businessNavigationRootKey } },
  };
}

const parentsOf = (node: CanonicalNavigationNode) => [
  ...node.parentChain, { key: node.key, menuId: node.menuId, label: node.label },
];

const scopedIdentity = (centerKey: string, key: string) => `${centerKey}\u0000${key}`;

function indexAuthorizedScenes(navigation: CanonicalNavigationNode[], centerKeys: string[]) {
  const orderedCenters = [...new Set(centerKeys)].sort((left, right) => right.length - left.length);
  const scenes = new Set<string>();
  const roleHomes = new Set<string>();
  const menus = new Set<string>();

  const centerOf = (node: CanonicalNavigationNode, inherited: string) => {
    if (!node.key.startsWith('group:')) return inherited;
    const groupKey = node.key.slice('group:'.length);
    if (orderedCenters.includes(groupKey)) return groupKey;
    return orderedCenters.find(center => groupKey.startsWith(`scenario.${center}.`)) ?? inherited;
  };

  const sceneOf = (node: CanonicalNavigationNode, centerKey: string, inherited: string) => {
    if (!centerKey || !node.key.startsWith('group:')) return inherited;
    const groupKey = node.key.slice('group:'.length);
    const prefix = `scenario.${centerKey}.`;
    return groupKey.startsWith(prefix) ? groupKey.slice(prefix.length) : inherited;
  };

  function walk(
    nodes: CanonicalNavigationNode[],
    inheritedCenter = '',
    enclosingScene = '',
  ) {
    for (const node of nodes) {
      if (node.state === 'disabled') continue;
      const centerKey = centerOf(node, inheritedCenter);
      const groupScene = sceneOf(node, centerKey, enclosingScene);
      if (node.state === 'enabled' && node.authority.state === 'allowed') {
        const sceneKey = node.source.scene_key || node.source.meta?.scene_key;
        if (centerKey && groupScene) scenes.add(scopedIdentity(centerKey, groupScene));
        if (centerKey && sceneKey) scenes.add(scopedIdentity(centerKey, sceneKey));
        const menuXmlid = node.source.meta?.menu_xmlid || node.source.xmlid || node.source.xml_id;
        if (centerKey && typeof menuXmlid === 'string') {
          menus.add(scopedIdentity(centerKey, menuXmlid));
        }
        const roleHome = node.actionId === null ? roleHomeScenePathSegment(node.route) : undefined;
        if (centerKey && roleHome) roleHomes.add(scopedIdentity(centerKey, roleHome));
      }
      walk(node.children, centerKey, groupScene);
    }
  }

  walk(navigation);
  return (centerKey: string, scene: SidebarScenario) => scenes.has(scopedIdentity(centerKey, scene.scene_key))
    || roleHomes.has(scopedIdentity(centerKey, encodeURIComponent(scene.scene_key)))
    || scene.menus.some(menu => (
      menu.effective_enabled
      && menus.has(scopedIdentity(centerKey, menu.menu_xmlid))
    ));
}

function unavailableSceneStatus(scene: SidebarScenario) {
  if (scene.menus.some(menu => menu.effective_enabled)) return pending.authorization;
  return scene.released_menu_count === scene.menus.length ? pending.inactive : pending.unknown;
}

/** Presentation-only: catalog names never become menu/action identities or routes. */
export function addEnterpriseScenesToBusinessSidebar(
  navigation: CanonicalNavigationNode[], groups: EnterpriseSceneGroup[],
): CanonicalNavigationNode[] {
  if (!groups.length) return navigation;
  const hasAuthorizedEntry = indexAuthorizedScenes(
    navigation,
    groups.map(({ center }) => center.key),
  );
  const existingRoot = navigation.find(node => node.key === businessNavigationRootKey);
  const root = existingRoot ?? displayNode(businessNavigationRootKey, '业务场景', 0, []);
  const existingCenters = new Map(root.children.map(node => [node.key, node]));
  const centers = groups.flatMap(({ center, scenarios }) => {
    const sidebarScenarios: SidebarScenario[] = scenarios.map(({ row, placement }) => ({
      scene_key: row.scene_key,
      name: row.name,
      scenario_sequence: row.scenario_sequence,
      menus: placement.menus,
      released_menu_count: placement.released_menu_count,
    }));
    const centerKey = `group:${center.key}`;
    const existingCenter = existingCenters.get(centerKey);
    existingCenters.delete(centerKey);
    const missing = sidebarScenarios.filter(scene => !hasAuthorizedEntry(center.key, scene));
    if (!missing.length) return existingCenter ? [existingCenter] : [];

    const centerNode = existingCenter ?? displayNode(centerKey, center.name, center.sequence, parentsOf(root));
    const entries = new Map(centerNode.children.map(node => [node.key, node]));
    for (const scene of missing) {
      const key = `group:scenario.${center.key}.${scene.scene_key}`;
      const status = unavailableSceneStatus(scene);
      const entry = entries.get(key);
      entries.set(key, entry ? {
        ...entry, source: { ...entry.source, meta: { ...entry.source.meta, badge_label: status.label } },
      } : displayNode(key, scene.name, scene.scenario_sequence, parentsOf(centerNode), status));
    }
    return [{ ...centerNode, children: [...entries.values()] }];
  });
  const children = [...centers, ...existingCenters.values()];
  if (!children.length) return navigation;
  const combined = { ...root, children };
  return existingRoot
    ? navigation.map(node => node === existingRoot ? combined : node)
    : [combined, ...navigation];
}
