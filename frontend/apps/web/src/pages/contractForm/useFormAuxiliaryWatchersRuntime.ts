import { watch, type Ref } from 'vue';

export function useFormAuxiliaryWatchersRuntime(params: {
  autosaveSource: () => unknown[] | null;
  chatterLoading: () => boolean;
  collaborationReady: () => boolean;
  isActive: () => boolean;
  isIntake: () => boolean;
  loadNativeChatterTimeline: () => Promise<void>;
  modelName: () => string;
  nativeChatterAutoLoadKey: Ref<string>;
  persistIntakeAutosave: () => void;
  primaryReady: () => boolean;
  recordId: () => number | null;
}) {
  watch(
    () => params.autosaveSource(),
    (source) => {
      if (source) params.persistIntakeAutosave();
    },
    { deep: true },
  );

  watch(
    () => ({
      model: params.modelName(),
      recordId: params.recordId(),
      collaborationReady: params.collaborationReady(),
      intakeMode: params.isIntake(),
      primaryReady: params.primaryReady(),
    }),
    (state) => {
      if (!params.isActive()) return;
      if (state.intakeMode || !state.model || !state.recordId || !state.collaborationReady || !state.primaryReady) return;
      const key = `${state.model}:${state.recordId}`;
      if (params.nativeChatterAutoLoadKey.value === key || params.chatterLoading()) return;
      params.nativeChatterAutoLoadKey.value = key;
      void params.loadNativeChatterTimeline();
    },
    { immediate: true, flush: 'post' },
  );
}
