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

function indexAuthorizedScenes(navigation: CanonicalNavigationNode[]) {
  const scenes = new Set<string>();
  const roleHomes = new Set<string>();
  const menus = new Set<string>();

  function walk(nodes: CanonicalNavigationNode[], parentKey = '', enclosingScene = '') {
    for (const node of nodes) {
      if (node.state === 'disabled') continue;
      const prefix = `group:scenario.${parentKey.slice('group:'.length)}.`;
      const groupScene = parentKey.startsWith('group:') && node.key.startsWith(prefix)
        ? node.key.slice(prefix.length) : enclosingScene;
      if (node.state === 'enabled' && node.authority.state === 'allowed') {
        const sceneKey = node.source.scene_key || node.source.meta?.scene_key;
        if (groupScene) scenes.add(groupScene);
        if (sceneKey) scenes.add(sceneKey);
        const menuXmlid = node.source.meta?.menu_xmlid || node.source.xmlid || node.source.xml_id;
        if (typeof menuXmlid === 'string') menus.add(menuXmlid);
        const roleHome = node.actionId === null ? roleHomeScenePathSegment(node.route) : undefined;
        if (roleHome) roleHomes.add(roleHome);
      }
      walk(node.children, node.key, groupScene);
    }
  }

  walk(navigation);
  return (scene: SidebarScenario) => scenes.has(scene.scene_key)
    || roleHomes.has(encodeURIComponent(scene.scene_key))
    || scene.menus.some(menu => menu.effective_enabled && menus.has(menu.menu_xmlid));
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
  const hasAuthorizedEntry = indexAuthorizedScenes(navigation);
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
    const missing = sidebarScenarios.filter(scene => !hasAuthorizedEntry(scene));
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
