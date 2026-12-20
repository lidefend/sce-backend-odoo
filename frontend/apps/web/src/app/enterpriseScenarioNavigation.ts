import type { CanonicalNavigationNode } from '@sc/schema';
import type { BusinessScenario, ScenarioBusinessCenter } from '../composables/useScenarioActivation';
import { matchesRoleHomeScenePath } from './sceneEntryContract';

type EnterpriseSceneGroup = {
  center: Pick<ScenarioBusinessCenter, 'key' | 'name' | 'sequence'>;
  scenarios: Array<Pick<BusinessScenario, 'scene_key' | 'name' | 'scenario_sequence'>>;
};

const businessRootKey = 'root:scenario_navigation';

function displayNode(
  key: string,
  label: string,
  order: number,
  parentChain: CanonicalNavigationNode['parentChain'],
  disabledReason: string | null = null,
): CanonicalNavigationNode {
  return {
    key, label, order, parentChain,
    menuId: null, actionId: null, route: null, icon: null, children: [],
    authority: { state: 'container', source: 'enterprise.scenario.catalog', key },
    state: disabledReason ? 'disabled' : 'container', disabledReason,
    source: { key, meta: disabledReason ? { badge_label: '待授权' } : { default_expanded: key === businessRootKey } },
  };
}

const parentsOf = (node: CanonicalNavigationNode) => [
  ...node.parentChain, { key: node.key, menuId: node.menuId, label: node.label },
];

/** Presentation-only: catalog names never become menu/action identities or routes. */
export function addEnterpriseScenesToBusinessSidebar(
  navigation: CanonicalNavigationNode[], groups: EnterpriseSceneGroup[],
): CanonicalNavigationNode[] {
  if (!groups.length) return navigation;
  const existingRoot = navigation.find(node => node.key === businessRootKey);
  const root = existingRoot ?? displayNode(businessRootKey, '业务场景', 0, []);
  const existingCenters = new Map(root.children.map(node => [node.key, node]));
  const centers = groups.map(({ center, scenarios }) => {
    const centerKey = `group:${center.key}`;
    const existingCenter = existingCenters.get(centerKey);
    existingCenters.delete(centerKey);
    const centerNode = existingCenter ?? displayNode(centerKey, center.name, center.sequence, parentsOf(root));
    const remainingEntries = new Set(centerNode.children);
    const sceneNodes = scenarios.map(scene => {
      const sceneKey = `group:scenario.${center.key}.${scene.scene_key}`;
      const match = [...remainingEntries].find(node => node.key === sceneKey
        || node.source.scene_key === scene.scene_key
        || node.source.meta?.scene_key === scene.scene_key
        || (node.actionId === null && matchesRoleHomeScenePath(node.route, scene.scene_key)));
      if (match) {
        remainingEntries.delete(match);
        return match;
      }
      return displayNode(sceneKey, scene.name, scene.scenario_sequence, parentsOf(centerNode),
        '企业已启用此场景，当前账号尚无办理入口');
    });
    return { ...centerNode, children: [...sceneNodes, ...remainingEntries] };
  });
  const combined = { ...root, children: [...centers, ...existingCenters.values()] };
  return existingRoot
    ? navigation.map(node => node === existingRoot ? combined : node)
    : [combined, ...navigation];
}
