import { intentRequest } from '../../api/intents';
import { saveActionViewSearchFavorite } from './actionViewDataRuntime';
import {
  settleSavedSearchDeletion,
  settleSavedSearchSubmission,
  type SavedSearchDeleteAction,
} from './savedSearchSubmission';

type ReadRef<T> = { readonly value: T };

type SavedFilterChip = {
  key?: string;
  deleteAction?: SavedSearchDeleteAction | null;
};

type FavoriteCapabilities = {
  favoriteSaveEnabled?: boolean;
  favoriteSharedEnabled?: boolean;
};

type FavoritePayload = { name: string; isDefault?: boolean; isShared?: boolean };

export function useActionViewFavoriteRuntime(options: {
  actionId: ReadRef<number>;
  resolvedModelRef: ReadRef<string>;
  model: ReadRef<string>;
  sortValue: ReadRef<string>;
  customSearchCapabilities: ReadRef<FavoriteCapabilities>;
  contractSavedFilterChips: ReadRef<SavedFilterChip[]>;
  captureRefresh: () => (deletedKey?: string) => Promise<void>;
  resolveEffectiveFilterDomain: () => unknown[];
  resolveEffectiveRequestContext: () => Record<string, unknown>;
}) {
  async function handleDeleteFavorite(id: number) {
    const chip = options.contractSavedFilterChips.value.find((row) => row?.deleteAction?.params.filter_id === id);
    const action = chip?.deleteAction;
    if (!action) return { deleted: false, message: '当前页面未允许删除此收藏，请刷新后重试。' };
    const refresh = options.captureRefresh();
    return settleSavedSearchDeletion(async () => {
      const result = await intentRequest<{ deleted: boolean; id: number }>({ intent: action.intent, params: action.params });
      if (result.deleted !== true || result.id !== id) throw new Error('SAVED_SEARCH_DELETE_OUTCOME_MISMATCH');
    }, () => refresh(chip?.key));
  }

  async function handleSaveFavorite(payload: FavoritePayload) {
    const targetModel = String(options.resolvedModelRef.value || options.model.value || '').trim();
    const name = String(payload.name || '').trim();
    if (!targetModel || !name || !options.customSearchCapabilities.value.favoriteSaveEnabled) return { saved: false, message: '当前页面不允许保存收藏' };
    const refresh = options.captureRefresh();
    return settleSavedSearchSubmission(() => saveActionViewSearchFavorite({
      model: targetModel,
      name,
      domain: options.resolveEffectiveFilterDomain(),
      context: options.resolveEffectiveRequestContext(),
      order: options.sortValue.value,
      action_id: options.actionId.value,
      is_default: payload.isDefault === true,
      is_shared: payload.isShared === true && options.customSearchCapabilities.value.favoriteSharedEnabled === true,
    }), () => refresh());
  }

  return { handleDeleteFavorite, handleSaveFavorite };
}
