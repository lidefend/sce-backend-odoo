import { computed, type Ref } from 'vue';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import type { NativeImportCompletion, NativeImportOpenRequest, NativeImportPolicy } from './nativeImportLifecycle';
import { beginBooleanActivity } from '../contextEpoch';
import {
  COLLECTION_SCOPE,
  resolveSurfaceCapabilities,
  type CollectionCapabilities,
} from '../runtime/actionViewCollectionCapabilityRuntime';

type CollectionImportWizard = {
  open: (options: NativeImportOpenRequest) => Promise<NativeImportCompletion | null>;
};

type UseActionViewCollectionActionRuntimeOptions = {
  /** The contract's single declared action list; this surface reads its scope. */
  capabilities: Readonly<Ref<CollectionCapabilities>>;
  busy: Ref<boolean>;
  message: Ref<string>;
  importWizardRef: Readonly<Ref<CollectionImportWizard | null>>;
  text: (key: string, fallback: string) => string;
  resolveTargetModel: () => string;
  resolveImportContext: () => Record<string, unknown> | null;
  importPolicy: Readonly<Ref<NativeImportPolicy | null>>;
  captureOperation: () => () => boolean;
  reload: () => Promise<boolean>;
};

/**
 * The collection surface of a collection: the actions the contract declares with
 * the `collection` scope, which are reachable without a row selection (today:
 * import).
 *
 * This runtime routes each declared action from its declared scope and looks up
 * the executor for its declared intent. It never decides that an action exists,
 * which surface it belongs to, or whether a business rule allows it.
 */
export function useActionViewCollectionActionRuntime(
  options: UseActionViewCollectionActionRuntimeOptions,
) {
  const collectionActions = computed(() =>
    resolveSurfaceCapabilities(options.capabilities.value, COLLECTION_SCOPE, options.text).map(action =>
      action.enabled && action.executor === 'import_records' && (!options.importPolicy.value || !options.resolveImportContext())
        ? { ...action, enabled: false, hint: options.text('collection_msg_import_policy_missing', '当前列表缺少导入执行协议或结构化业务范围') }
        : action),
  );

  async function handleCollectionAction(key: string) {
    if (!key.startsWith('collection:') || options.busy.value) return;
    const ownsSurface = options.captureOperation();
    if (!ownsSurface()) return;
    const declaration = collectionActions.value.find((row) => row.key === key);
    if (!declaration?.enabled || declaration.executor !== 'import_records') {
      options.message.value = declaration?.hint
        || options.text('capability_hint_execution_unresolved', '该操作未声明执行方式，暂不可用');
      return;
    }
    const model = options.resolveTargetModel();
    if (!model) {
      options.message.value = options.text('collection_msg_missing_model', '当前场景无法确定业务对象，暂不能导入');
      return;
    }
    const policy = options.importPolicy.value;
    const context = options.resolveImportContext();
    if (!policy || !context) return;
    const ownsOperation = () => ownsSurface() && options.resolveTargetModel() === model;
    const scopedContext = canonicalIntentRequestValue(context) as Record<string, unknown>;
    const originalScope = JSON.stringify(scopedContext);
    const canRequest = () => ownsOperation()
      && JSON.stringify(canonicalIntentRequestValue(options.resolveImportContext())) === originalScope
      && collectionActions.value.some(
      (row) => row.key === key && row.intent === declaration.intent && row.executor === declaration.executor && row.enabled,
    );
    const releaseBusy = beginBooleanActivity(options.busy);
    try {
      const wizard = options.importWizardRef.value;
      if (!wizard) throw new Error('原生导入向导尚未就绪');
      const result = await wizard.open({
        model,
        context: scopedContext,
        policy,
        ownsOperation,
        canRequest,
      });
      if (!ownsOperation()) return;
      if (!result) {
        if (!canRequest()) options.message.value = options.text('collection_msg_import_authority_changed', '导入授权已变化，本次操作已结束。');
        return;
      }
      if (result.kind === 'unverified') {
        options.message.value = options.text('collection_msg_import_unverified', '服务端已返回，但导入结果无法核对，请刷新列表后检查。');
        return;
      }
      const message = result.deduplicated
        ? options.text('collection_msg_import_deduplicated', `相同导入请求已处理，共 ${result.importedCount} 条记录`)
        : options.text('collection_msg_import_done', `已导入 ${result.importedCount} 条记录`);
      options.message.value = message;
      if (!result.importedCount) return;
      let refreshed = false;
      try {
        refreshed = await options.reload();
      } catch {
        // The import has already committed.
      }
      if (ownsOperation() && !refreshed) {
        const warning = options.text('batch_msg_refresh_failed', '列表刷新失败，请重新加载列表');
        options.message.value = `${message} · ${warning}`;
      }
    } catch (error) {
      if (ownsOperation()) options.message.value = error instanceof Error ? error.message : String(error);
    } finally {
      releaseBusy();
    }
  }

  return {
    collectionActions,
    handleCollectionAction,
  };
}
