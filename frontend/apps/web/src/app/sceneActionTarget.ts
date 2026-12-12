import type { NavNode } from '@sc/schema';
import { findActionMeta, findMenuNode } from './menu';
import type { SceneTarget } from './resolvers/sceneRegistry';

export interface ResolvedSceneActionTarget {
  actionId: number;
  menuId?: number;
  sceneKey?: string;
}

export interface SceneActionTargetContext {
  sceneKey?: string;
  menuTree?: NavNode[];
  sceneActionHints?: Record<string, { actionId?: number; menuId?: number }>;
  isSceneContractNav?: boolean;
  routePath?: string;
  routeQuery?: Record<string, unknown>;
  includeSceneHint?: boolean;
  includeSceneNodeFallback?: boolean;
  includeRouteQueryFallback?: boolean;
}

export interface SceneHandlingEntryTargetContext extends SceneActionTargetContext {
  internalAction?: SceneTarget | null;
}

function positiveInteger(value: unknown): number {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : 0;
}

function routePathOnly(value: unknown): string {
  const route = String(value || '').trim();
  const queryIndex = route.indexOf('?');
  return queryIndex >= 0 ? route.slice(0, queryIndex) : route;
}

function findActionNodeByMenuXmlid(nodes: NavNode[], menuXmlid: string): NavNode | null {
  const wanted = String(menuXmlid || '').trim();
  if (!wanted) return null;
  const walk = (items: NavNode[]): NavNode | null => {
    for (const node of items) {
      const xmlid = String((node as NavNode & { xmlid?: string }).xmlid || node.meta?.menu_xmlid || '').trim();
      if (xmlid === wanted) return node;
      if (node.children?.length) {
        const found = walk(node.children);
        if (found) return found;
      }
    }
    return null;
  };
  return walk(nodes);
}

export function findActionNodeBySceneKey(nodes: NavNode[], sceneKey: string): NavNode | null {
  const wanted = String(sceneKey || '').trim();
  if (!wanted) return null;
  const walk = (items: NavNode[]): NavNode | null => {
    for (const node of items) {
      const nodeSceneKey = String(
        (node as NavNode & { scene_key?: string; sceneKey?: string }).scene_key
          || (node as NavNode & { scene_key?: string; sceneKey?: string }).sceneKey
          || node.meta?.scene_key
          || '',
      ).trim();
      if (nodeSceneKey === wanted && node.meta?.action_id) return node;
      if (node.children?.length) {
        const found = walk(node.children);
        if (found) return found;
      }
    }
    return null;
  };
  return walk(nodes);
}

function findActionNodeByActionXmlid(nodes: NavNode[], actionXmlid: string): NavNode | null {
  const wanted = String(actionXmlid || '').trim();
  if (!wanted) return null;
  const walk = (items: NavNode[]): NavNode | null => {
    for (const node of items) {
      const nodeActionXmlid = String(
        (node as NavNode & { action_xmlid?: string; actionXmlid?: string }).action_xmlid
          || (node as NavNode & { action_xmlid?: string; actionXmlid?: string }).actionXmlid
          || node.meta?.action_xmlid
          || '',
      ).trim();
      if (nodeActionXmlid === wanted && node.meta?.action_id) return node;
      if (node.children?.length) {
        const found = walk(node.children);
        if (found) return found;
      }
    }
    return null;
  };
  return walk(nodes);
}

function findActionNodeByModel(nodes: NavNode[], model: string): NavNode | null {
  const wanted = String(model || '').trim();
  if (!wanted) return null;
  const walk = (items: NavNode[]): NavNode | null => {
    for (const node of items) {
      if (node.meta?.model === wanted && node.meta?.action_id) return node;
      if (node.children?.length) {
        const found = walk(node.children);
        if (found) return found;
      }
    }
    return null;
  };
  return walk(nodes);
}

function findActionNodeByActionId(nodes: NavNode[], actionId: number): NavNode | null {
  if (actionId <= 0) return null;
  const walk = (items: NavNode[]): NavNode | null => {
    for (const node of items) {
      if (positiveInteger(node.meta?.action_id) === actionId) return node;
      if (node.children?.length) {
        const found = walk(node.children);
        if (found) return found;
      }
    }
    return null;
  };
  return walk(nodes);
}

function nodeSceneKey(node: NavNode | null | undefined): string {
  if (!node) return '';
  const extended = node as NavNode & {
    scene_key?: string;
    sceneKey?: string;
    entry_target?: { scene_key?: string };
  };
  return String(
    extended.entry_target?.scene_key
      || extended.scene_key
      || extended.sceneKey
      || node.meta?.scene_key
      || node.meta?.sceneKey
      || '',
  ).trim();
}

function withSceneKey(
  target: ResolvedSceneActionTarget,
  sceneKey: string,
): ResolvedSceneActionTarget {
  const key = String(sceneKey || '').trim();
  return key ? { ...target, sceneKey: key } : target;
}

export function resolveSceneActionTarget(
  target: SceneTarget,
  context: SceneActionTargetContext = {},
): ResolvedSceneActionTarget | null {
  const menuTree = Array.isArray(context.menuTree) ? context.menuTree : [];
  const sceneKey = String(context.sceneKey || '').trim();
  const isSceneContractNav = Boolean(context.isSceneContractNav);
  const actionIsResolvable = (actionId: number) => actionId > 0
    && (!menuTree.length || Boolean(findActionMeta(menuTree, actionId)) || isSceneContractNav);

  // An entry's own declaration is authoritative. A parent scene capability hint
  // is only a default for a target that does not identify its own action.
  const explicitActionId = positiveInteger(target.action_id);
  if (explicitActionId > 0) {
    const targetRoute = String(target.route || '').trim();
    const explicitMenuId = positiveInteger(target.menu_id);
    const explicitNode = (
      explicitMenuId > 0 ? findMenuNode(menuTree, explicitMenuId) : null
    ) || findActionNodeByActionId(menuTree, explicitActionId);
    const explicitSceneKey = (
      nodeSceneKey(explicitNode) || String(target.scene_key || '').trim()
    );
    if (sceneKey && routePathOnly(targetRoute) === `/p/${sceneKey}`) {
      return withSceneKey(
        { actionId: explicitActionId, menuId: positiveInteger(target.menu_id) || undefined },
        explicitSceneKey || sceneKey,
      );
    }
    if (actionIsResolvable(explicitActionId)) {
      return withSceneKey(
        { actionId: explicitActionId, menuId: positiveInteger(target.menu_id) || undefined },
        explicitSceneKey,
      );
    }
  }

  const targetMenuId = positiveInteger(target.menu_id);
  if (targetMenuId > 0) {
    const menuNode = findMenuNode(menuTree, targetMenuId);
    const actionId = positiveInteger(menuNode?.meta?.action_id);
    if (actionId > 0) {
      return withSceneKey(
        { actionId, menuId: positiveInteger(menuNode?.menu_id || menuNode?.id || targetMenuId) || undefined },
        nodeSceneKey(menuNode) || String(target.scene_key || '').trim(),
      );
    }
  }

  const menuXmlid = String(target.menu_xmlid || '').trim();
  if (menuXmlid) {
    const menuNode = findActionNodeByMenuXmlid(menuTree, menuXmlid);
    const actionId = positiveInteger(menuNode?.meta?.action_id);
    if (actionId > 0) {
      return withSceneKey(
        { actionId, menuId: positiveInteger(menuNode?.menu_id || menuNode?.id || targetMenuId) || undefined },
        nodeSceneKey(menuNode) || String(target.scene_key || '').trim(),
      );
    }
  }

  const actionXmlid = String(target.action_xmlid || '').trim();
  if (actionXmlid) {
    const actionNode = findActionNodeByActionXmlid(menuTree, actionXmlid);
    const actionId = positiveInteger(actionNode?.meta?.action_id);
    if (actionId > 0) {
      return withSceneKey(
        { actionId, menuId: positiveInteger(actionNode?.menu_id || actionNode?.id || targetMenuId) || undefined },
        nodeSceneKey(actionNode) || String(target.scene_key || '').trim(),
      );
    }
  }

  const model = String(target.model || '').trim();
  if (model) {
    const modelNode = findActionNodeByModel(menuTree, model);
    const actionId = positiveInteger(modelNode?.meta?.action_id);
    if (actionId > 0) {
      return withSceneKey(
        { actionId, menuId: positiveInteger(modelNode?.menu_id || modelNode?.id || targetMenuId) || undefined },
        nodeSceneKey(modelNode) || String(target.scene_key || '').trim(),
      );
    }
  }

  if (context.includeSceneNodeFallback !== false && sceneKey) {
    const sceneNode = findActionNodeBySceneKey(menuTree, sceneKey);
    const actionId = positiveInteger(sceneNode?.meta?.action_id);
    if (actionId > 0) {
      return withSceneKey(
        { actionId, menuId: positiveInteger(sceneNode?.menu_id || sceneNode?.id) || undefined },
        nodeSceneKey(sceneNode) || sceneKey,
      );
    }
  }

  if (context.includeSceneHint !== false && sceneKey) {
    const hinted = context.sceneActionHints?.[sceneKey];
    const hintedActionId = positiveInteger(hinted?.actionId);
    if (actionIsResolvable(hintedActionId)) {
      return {
        actionId: hintedActionId,
        menuId: positiveInteger(hinted?.menuId) || targetMenuId || undefined,
      };
    }
  }

  if (context.includeRouteQueryFallback !== false) {
    const routeActionId = positiveInteger(context.routeQuery?.action_id);
    if (routeActionId > 0) {
      return withSceneKey(
        {
          actionId: routeActionId,
          menuId: positiveInteger(context.routeQuery?.menu_id) || undefined,
        },
        String(context.routeQuery?.scene_key || context.routeQuery?.scene || '').trim(),
      );
    }
  }

  return null;
}

export function resolveSceneHandlingEntryTarget(
  target: SceneTarget,
  context: SceneHandlingEntryTargetContext = {},
): ResolvedSceneActionTarget | null {
  const explicitTarget = resolveSceneActionTarget(target, {
    ...context,
    includeSceneHint: false,
    includeSceneNodeFallback: false,
    includeRouteQueryFallback: false,
  });
  if (explicitTarget) return explicitTarget;

  const internalActionId = positiveInteger(context.internalAction?.action_id);
  if (internalActionId > 0) {
    return {
      actionId: internalActionId,
      menuId: positiveInteger(context.internalAction?.menu_id) || undefined,
      ...(String(context.internalAction?.scene_key || '').trim()
        ? { sceneKey: String(context.internalAction?.scene_key || '').trim() }
        : {}),
    };
  }

  return resolveSceneActionTarget(target, {
    ...context,
    includeSceneHint: true,
    includeSceneNodeFallback: true,
    includeRouteQueryFallback: true,
  });
}
