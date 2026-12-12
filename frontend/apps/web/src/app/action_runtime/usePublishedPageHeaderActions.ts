import { computed, ref } from 'vue';
import type { LocationQueryRaw, Router } from 'vue-router';
import { contractGapError, frontendCapabilityGap, consumerDefectFromError, type ContractConsumerDefectRef } from '../contract/contractGap';
import { resolveScenePageKey } from '../contracts/v2/pageEntry';
import type { usePageContract } from '../pageContract';
import { executePageContractAction } from '../pageContractActionRuntime';
import { decodePageActionTarget, PageOrchestrationDecodeError } from '../pageOrchestration';

type PageContract = Pick<ReturnType<typeof usePageContract>, 'contract' | 'globalActions' | 'actionTarget'>;

export function usePublishedPageHeaderActions(options: {
  pageKey: string;
  pageContract: PageContract;
  router: Router;
  onRefresh?: () => void | Promise<void>;
  isBusy?: () => boolean;
  query?: () => LocationQueryRaw;
}) {
  const { pageContract, pageKey } = options;
  const pending = ref(false);
  const headerActionBusy = computed(() => pending.value || options.isBusy?.() === true);
  const path = `page_contracts.pages.${pageKey}.page_orchestration`;
  const owner = 'P0:smart_core:page_contracts_builder';
  const projection = computed(() => {
    const actions = pageContract.globalActions.value;
    const raw = pageContract.contract.value.page_orchestration;
    const published = new Map<string, (typeof actions)[number] & { target: Record<string, unknown> }>();
    let defect: ContractConsumerDefectRef | null = null;

    if (raw && !Array.isArray(raw.page?.global_actions)) {
      defect = consumerDefectFromError(contractGapError({
        kind: 'contract_defect',
        missing: `${path}.page.global_actions`,
        requiredDeclarationLayer: owner,
      }, '页面缺少页头动作声明'));
    }

    const occurrences = new Map<string, number>();
    for (const { key } of actions) {
      occurrences.set(key, (occurrences.get(key) || 0) + 1);
    }

    for (const action of actions) {
      const targetPath = `${path}.action_schema.actions.${action.key}.target`;
      try {
        if (occurrences.get(action.key) !== 1) {
          throw contractGapError({
            kind: 'contract_defect',
            failureClass: 'contract_mismatch',
            missing: `${path}.page.global_actions[${action.key}]`,
            requiredDeclarationLayer: owner,
          }, '页头动作必须有唯一声明');
        }
        const target = pageContract.actionTarget(action.key);
        if (!Object.keys(target).length) {
          throw contractGapError({
            kind: 'contract_defect',
            missing: targetPath,
            requiredDeclarationLayer: owner,
          }, '页头动作缺少目标');
        }
        const decoded = decodePageActionTarget(target, targetPath);
        if (decoded.kind === 'route.path' && (
          typeof decoded.path !== 'string' || !decoded.path.startsWith('/') || decoded.path.startsWith('//') || decoded.path.includes('\\')
        )) {
          throw new PageOrchestrationDecodeError([{ path: `${targetPath}.path`, message: 'requires an internal route path' }]);
        }
        if (decoded.kind === 'scene.key' && !resolveScenePageKey(decoded.scene_key)) {
          throw new PageOrchestrationDecodeError([{ path: `${targetPath}.scene_key`, message: 'requires a scene identity' }]);
        }
        const supported = decoded.kind === 'route.path' || decoded.kind === 'scene.key'
          || (decoded.kind === 'page.refresh' && options.onRefresh);
        if (!supported) {
          throw frontendCapabilityGap({
            semanticType: 'page_header_action',
            missing: targetPath,
            requiredImplementationLayer: 'P0:frontend:implementation_registry',
          }, '当前页头无法处理声明的动作目标');
        }
        published.set(action.key, { ...action, target: decoded });
      } catch (error) {
        if (error instanceof PageOrchestrationDecodeError) {
          defect ??= {
            kind: 'contract_defect',
            failureClass: 'contract_mismatch',
            missing: error.issues.map((issue) => issue.path).join('、'),
            requiredDeclarationLayer: owner,
          };
        } else {
          const actionDefect = consumerDefectFromError(error);
          if (!actionDefect) throw error;
          defect ??= actionDefect;
        }
      }
    }
    return { published, defect };
  });

  const headerActions = computed(() => Array.from(projection.value.published.values(), ({ key, label }) => ({ key, label })));
  const headerActionDefect = computed(() => projection.value.defect);

  async function executeHeaderAction(key: string) {
    const action = projection.value.published.get(key);
    if (!action || headerActionBusy.value) return;
    pending.value = true;
    try {
      await executePageContractAction({
        actionKey: key,
        router: options.router,
        actionIntent: () => action.intent,
        actionTarget: () => action.target,
        query: options.query?.(),
        onRefresh: options.onRefresh,
      });
    } finally {
      pending.value = false;
    }
  }

  return { headerActions, headerActionDefect, headerActionBusy, executeHeaderAction };
}
