import { computed, type Ref } from 'vue';
import { materializeRowTargetValue } from '../../../../../packages/schema/src/recordEntryWire';
import { contractGapError } from '../contract/contractGap';
import { pickContractNavQuery } from '../navigationContext';
import { readWorkspaceContext } from '../workspaceContext';
import { buildEntryTargetRouteTarget } from '../routeQuery';
import { decodeFormalRecordEntry, resolveRecordOpenTarget } from '../runtime/recordEntryContract';
import { resolveRowClickPushState } from '../runtime/actionViewNavigationApplyRuntime';
import { declaredActionAuthorityDenial } from '../contracts/v2/actionRuleAuthority';
import {
  resolveContractV2ActionRules,
} from '../contracts/v2/store';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';

type Dict = Record<string, unknown>;

/**
 * Row-level placement is declared by the owning contract as
 * `sourceWidgetId === 'page.row'`; it is the only row-activation identity.
 *
 * Row identity must never be inferred from `targetScope`: the backend
 * `normalize_target_scope` intentionally collapses native placement
 * (header / toolbar / smart / row) into the closed V2 target-scope vocabulary,
 * so header actions also carry `targetScope: 'page'`.  The legacy `row_click`
 * trigger is likewise rewritten to `click` by `normalize_trigger_type` before
 * the contract is decoded, so it can never appear on a decoded action rule.
 */
export const ROW_PLACEMENT_WIDGET_ID = 'page.row';

export function isRowPlacementAction(action: unknown): boolean {
  if (!action || typeof action !== 'object') return false;
  return String((action as Dict).sourceWidgetId || '').trim() === ROW_PLACEMENT_WIDGET_ID;
}

export function isRowNavigationAction(action: unknown): boolean {
  if (!isRowPlacementAction(action)) return false;
  const row = action as Dict;
  const intent = String(row.intent || '').trim().toLowerCase();
  if (['open', 'open_scene', 'url'].includes(intent)) return true;
  if (String(row.actionKey || row.actionId || '').trim() === 'open_form' || String(row.actionId || '').trim() === 'action.open_form') {
    return true;
  }
  const target = row.target && typeof row.target === 'object' && !Array.isArray(row.target)
    ? row.target as Dict
    : {};
  return Boolean(
    target.record_entry
    || target.entry_target
    || target.scene_key
    || target.route
    || target.url
  );
}

type UseActionViewNavigationRuntimeOptions = {
  routeQueryMap: Ref<Record<string, unknown>>;
  showHud: Ref<boolean>;
  menuId: Ref<number | null>;
  actionId: Ref<number | null>;
  sceneKey: Ref<string>;
  actionContract: Ref<ContractV2NormalizedStore | null>;
  canEditRecord: Ref<boolean>;
  collectionSemantic?: Ref<string>;
  resolvedModelRef: Ref<string>;
  modelRef: Ref<string>;
  routerPush: (target: unknown) => Promise<unknown>;
};

export function useActionViewNavigationRuntime(options: UseActionViewNavigationRuntimeOptions) {
  function resolveWorkspaceContextQuery() {
    return readWorkspaceContext(options.routeQueryMap.value);
  }

  function resolveCarryQuery(extra?: Record<string, unknown>) {
    const sceneKey = String(options.sceneKey.value || '').trim();
    return {
      ...pickContractNavQuery(options.routeQueryMap.value, extra),
      ...(sceneKey ? { scene_key: sceneKey } : {}),
      ...resolveWorkspaceContextQuery(),
    };
  }

  function resolveWorkbenchQuery(
    reason: string,
    payload?: { public?: Record<string, unknown>; diag?: Record<string, unknown> },
  ) {
    return {
      reason,
      ...resolveWorkspaceContextQuery(),
      ...(payload?.public || {}),
      ...(options.showHud.value
        ? {
            menu_id: options.menuId.value || undefined,
            action_id: options.actionId.value || undefined,
            ...(payload?.diag || {}),
          }
        : {}),
    };
  }

  function routeQueryValue(value: unknown): string | number | undefined {
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    const text = String(value ?? '').trim();
    return text || undefined;
  }

  function buildContractRowClickTarget(rowAction: Dict, row: Dict) {
    const rawTarget = rowAction.target && typeof rowAction.target === 'object' ? rowAction.target as Dict : {};
    const target = materializeRowTargetValue(rawTarget, row) as Dict;
    const carryQuery = resolveCarryQuery();
    const currentSceneKey = String(options.sceneKey.value || '').trim();
    const entryTarget = target.entry_target && typeof target.entry_target === 'object'
      ? target.entry_target as Dict
      : null;
    const explicitSceneKey = String(
      entryTarget?.scene_key
      || target.scene_key
      || target.sceneKey
      || '',
    ).trim();
    const declaredSceneKey = explicitSceneKey || currentSceneKey;
    const targetQuery = target.query && typeof target.query === 'object' && !Array.isArray(target.query)
      ? materializeRowTargetValue(target.query as Dict, row) as Dict
      : {};
    const query = {
      ...carryQuery,
      ...targetQuery,
      menu_id: options.menuId.value || undefined,
      action_id: options.actionId.value || undefined,
      scene_key: currentSceneKey || undefined,
      entry_intent: routeQueryValue(target.entry_intent || target.entryIntent),
      record_id: routeQueryValue(target.record_id || target.recordId),
    };
    const formalEntry = decodeFormalRecordEntry(target.record_entry);
    const hasLegacyRecordCarrier = !formalEntry && [
      target.open_intent, target.openIntent, target.intent, target.entry_intent, target.entryIntent,
      target.model_write_authority, target.modelWriteAuthority, target.model_write,
      target.model, target.record_id, target.recordId,
    ].some((value) => value !== undefined && value !== null && String(value).trim() !== '');
    const recordEntry = formalEntry
      ? {
          ...formalEntry,
          actionId: formalEntry.actionId || options.actionId.value || undefined,
          menuId: formalEntry.menuId || options.menuId.value || undefined,
          sceneKey: declaredSceneKey,
          carryQuery: query,
        }
      : null;
    if (recordEntry) {
      const resolved = resolveRecordOpenTarget(recordEntry);
      if (resolved) return resolved;
    }
    const normalizedEntryTarget = entryTarget
      ? entryTarget
      : (explicitSceneKey
        ? {
            type: 'scene',
            scene_key: explicitSceneKey,
            route: target.route,
          }
        : null);
    if (normalizedEntryTarget) {
      return buildEntryTargetRouteTarget(normalizedEntryTarget, {
        query,
        menuId: options.menuId.value,
        actionId: options.actionId.value,
        keepSceneRoute: false,
      });
    }
    if (target.route) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'actionContract.actionRuleList.page.row.target.scene_key',
        requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
      }, '集合行打开动作声明了路径但缺少已生效场景身份');
    }
    if (hasLegacyRecordCarrier) {
      throw contractGapError({
        kind: 'contract_defect',
        missing: 'actionContract.actionRuleList.page.row.target.record_entry',
        requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
      }, '集合行打开动作使用了旧记录载体，缺少完整记录入口声明');
    }
    return null;
  }

  function resolveRowOpenAction() {
    const store = options.actionContract.value;
    if (!store) return undefined;
    const v2ViewType = String(store.snapshot.pageInfo.viewType || '').trim().toLowerCase();
    if (!['list', 'tree', 'kanban', 'calendar', 'hierarchy', 'activity'].includes(v2ViewType)) return undefined;
    const rows = resolveContractV2ActionRules(store);
    const rowAction = rows.find((action) => isRowNavigationAction(action));
    if (!rowAction || rowAction.allowed === false
      || rowAction.enabled === false || rowAction.disabled === true
      || declaredActionAuthorityDenial(rowAction)) return undefined;
    const status = store.buttonStatusById.get(`btn.${rowAction.actionId}`)
      ?? store.buttonStatusById.get(rowAction.actionId);
    if (status?.visible === false || status?.disabled === true) return undefined;
    return rowAction as unknown as Dict;
  }

  const rowOpenAction = computed(resolveRowOpenAction);

  function handleRowClick(row: Dict) {
    const rowAction = rowOpenAction.value;
    if (!rowAction) return;
    const contractTarget = buildContractRowClickTarget(rowAction, row);
    if (contractTarget) {
      const rowClickState = resolveRowClickPushState({ routeTarget: contractTarget });
      if (rowClickState.shouldNavigate) void options.routerPush(rowClickState.target);
      return;
    }
    const payload = (rowAction.payload && typeof rowAction.payload === 'object' ? rowAction.payload : {}) as Dict;
    const viewMode = String(payload.view_mode || '').trim();
    if (viewMode && viewMode !== 'form') return;
    throw contractGapError({
      kind: 'contract_defect',
      missing: `actionContract.actionRuleList.${String(rowAction.actionId || 'page.row')}.target.record_entry`,
      requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
    }, '原生集合行打开动作缺少完整记录入口声明');
  }

  return {
    resolveWorkspaceContextQuery,
    resolveCarryQuery,
    resolveWorkbenchQuery,
    handleRowClick,
    rowOpenAvailable: computed(() => Boolean(rowOpenAction.value)),
  };
}
