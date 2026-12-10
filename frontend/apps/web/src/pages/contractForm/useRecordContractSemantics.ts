/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, nextTick, type ComputedRef, type Ref } from 'vue';
import {
  resolveContractV2FieldDescriptorMap,
  resolveContractV2FieldGroups,
  resolveContractV2FormFieldMap,
  resolveContractV2RequiredFieldCodes,
  resolveContractV2VisibleFieldCodes,
  type ContractV2NormalizedStore,
} from '../../app/contracts/v2';
import type { BusinessFieldError } from '../../app/businessValidationError';
import { ErrorCodes } from '../../app/error_codes';
import {
  normalizeContractFieldSemantics,
  normalizeSemanticFieldGroups,
  resolveFieldSemanticMeta,
  semanticFieldNamesBySurfaceRole,
  type FieldSemanticMeta,
  type SemanticFieldGroup,
} from './nativeLayoutUtils';
import {
  buildSceneValidationPanel,
  sceneValidationErrorPrefix,
} from './sceneValidation';

export function useRecordContractSemantics(context: {
  v2ContractStore: Ref<ContractV2NormalizedStore | null>;
  renderProfile: ComputedRef<string>;
  validationErrors: Ref<string[]>;
  validationFieldErrors: Ref<Record<string, BusinessFieldError>>;
  intentConfirmationRef: Ref<{ confirm: (input: { actionLabel: string; message: string }) => Promise<boolean> } | null>;
  formConflict: Ref<boolean>;
  layoutNodes: () => Array<{ kind: string; name: string; label: string }>;
  reload: () => Promise<unknown>;
  focusValidationError: (
    target: string | { key?: string; sourceOccurrenceKey?: string },
    fields: Array<{ kind: string; name: string; label: string }>,
  ) => Promise<'focused' | 'summary' | 'no-form'>;
}) {
  const semanticFieldGroups = computed<Record<string, SemanticFieldGroup>>(() => {
    return normalizeSemanticFieldGroups(resolveContractV2FieldGroups(context.v2ContractStore.value), undefined);
  });
  const fieldDescriptors = computed(() => resolveContractV2FieldDescriptorMap(context.v2ContractStore.value));
  const formFields = computed(() => resolveContractV2FormFieldMap(context.v2ContractStore.value));
  const contractFieldSemantics = computed<Record<string, FieldSemanticMeta>>(() => normalizeContractFieldSemantics(
    Object.fromEntries(Object.entries(fieldDescriptors.value).map(([fieldCode, row]) => [fieldCode, {
      semantic_type: row.semanticType,
      surface_role: row.surfaceRole,
      technical: row.technical,
    }])),
  ));
  const fieldSemanticMeta = (name: string) => resolveFieldSemanticMeta(
    name,
    contractFieldSemantics.value,
    formFields.value[name],
  );
  const coreFieldNames = computed(() => semanticFieldNamesBySurfaceRole(
    formFields.value, contractFieldSemantics.value, semanticFieldGroups.value, 'core',
  ));
  const advancedFieldNames = computed(() => semanticFieldNamesBySurfaceRole(
    formFields.value, contractFieldSemantics.value, semanticFieldGroups.value, 'advanced',
  ));
  const hasAdvancedFields = computed(() => advancedFieldNames.value.length > 0);
  const policyRequiredFields = computed(() => resolveContractV2RequiredFieldCodes(
    context.v2ContractStore.value,
    context.renderProfile.value,
  ));
  const validationRequiredFields = computed(() => policyRequiredFields.value);
  const sceneValidationRequiredFields = computed(() => policyRequiredFields.value);
  const sceneValidationRequiredErrorPrefix = sceneValidationErrorPrefix(ErrorCodes.SCENE_VALIDATION_REQUIRED);
  const sceneValidationPanel = computed(() => buildSceneValidationPanel({
    enabled: true,
    validationErrors: context.validationErrors.value,
    errorCode: ErrorCodes.SCENE_VALIDATION_REQUIRED,
    suggestedAction: '',
  }));
  const nonSceneValidationErrors = computed(() => context.validationErrors.value.filter(
    (item) => !String(item || '').trim().startsWith(sceneValidationRequiredErrorPrefix),
  ));
  const focusValidationError = (target: string | { key?: string; sourceOccurrenceKey?: string }) =>
    context.focusValidationError(target, context.layoutNodes());
  // Errors are tried in the order they were produced. The first one the page can
  // send the user to is focused; when none of them has a correction position the
  // focus layer keeps the form-level summary, so no error is dropped and no
  // unrelated field is highlighted.
  const focusFirstValidationError = async () => {
    await nextTick();
    const entries = Object.entries(context.validationFieldErrors.value);
    if (entries.length) {
      for (const entry of entries) {
        const result = await focusValidationError({ key: entry[0], sourceOccurrenceKey: entry[1]?.sourceOccurrenceKey });
        if (result === 'focused') return;
      }
      return;
    }
    if (nonSceneValidationErrors.value.length || context.validationErrors.value.length) {
      await focusValidationError('');
    }
  };
  const reloadLatestRecord = async () => {
    const confirmed = await context.intentConfirmationRef.value?.confirm({
      actionLabel: '加载最新数据', message: '加载最新数据会放弃当前页面尚未保存的修改，是否继续？',
    });
    if (!confirmed) return;
    context.formConflict.value = false;
    await context.reload();
  };
  const contractVisibleFields = computed(() => resolveContractV2VisibleFieldCodes(context.v2ContractStore.value));
  return {
    advancedFieldNames,
    contractVisibleFields,
    coreFieldNames,
    fieldSemanticMeta,
    focusFirstValidationError,
    focusValidationError,
    hasAdvancedFields,
    nonSceneValidationErrors,
    policyRequiredFields,
    reloadLatestRecord,
    sceneValidationPanel,
    sceneValidationRequiredFields,
    validationRequiredFields,
  };
}
