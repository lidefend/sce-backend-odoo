/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, ref, type ComputedRef } from 'vue';
import { resolveContractV2FormFieldMap } from '../../app/contracts/v2';
import { sceneValidationValue } from './sceneValidation';
import { resolveContractV2MainData, resolveContractV2ModifierValues } from '../../app/contracts/v2/store';
import { businessRowErrorKey } from '../../app/businessValidationError';
import { routeAuthorityEntries } from '../../app/routeAuthority';
import type { FormSectionFieldChange } from '../../components/template/formSection.types';
import type { RelationFieldAdapter, RelationFieldColumn, RelationFieldRow } from '../../components/template/relationField.types';
import type { NativeFormLayoutNode } from '../../components/template/NativeFormTreeRenderer.vue';
import type { ContractAction } from './types';
import { resolveNativeContractActionState, isUnifiedSubmitAction, isUnifiedSubmitMethod, resolveAuthorizedWindowActionTarget, resolveContractActionForNativeOccurrence } from './contractActionPresentation';
import { resolveContractFormReadContext } from './contractRuntimeVm';
import { fieldType } from './fieldUtils';
import { one2manyTagIds } from './one2manyUtils';
import { runOne2manyTagAutosave } from './useOne2manyRuntime';

type PresentationDependencies = Record<string, any> & {
  contractSaveAction: ComputedRef<ContractAction | null>;
};

/** Owns authoritative action presentation and field interaction adapters. */
export function useRecordActionPresentation(dependencies: PresentationDependencies) {
  const autosaveTagsPending = ref(false);
  const { ErrorCodes, activeChatterLabel, activeChatterMode, activityAssigneeId, activityDeadline, activityNote, activitySummary, activityUpdatingIds, addOne2manyRow, advancedExpanded, attachmentError, attachmentUploading, buildContractFormActions, busy, busyActionIdentity, canOpenRelationRecordForm, changedFieldGroupDraft, chatterDraft, chatterError, chatterPosting, chatterTimeline, closeNativeChatterComposer, closeRelationCandidatePanel, collaborationUserChoices, collaborationUserOptions, collaborationUserQuery, collaborationUsersLoading, collectContractV2ButtonStatusById, collectSceneValidationPrecheckErrorsFromRules, commitMany2oneInline, contract, dispatchTemplateFieldChange, effectiveFieldSize, effectiveGroupVisible, fieldGroupBase, fieldGroupDraft, fieldInputType, fieldMoveTargetDraft, fieldOrderDraft, fieldOrderPreviewActive, fieldVisibilityDraft, focusProductFormValidationError, formConflict, formData, formLayoutColumnsDraft, inputFieldValue, intentConfirmationRef, isContractFieldOrderEditable, isMissingRequiredValue, isIntakeCreateMode, isQuickIntakeMode, isOne2manyHydrating, layoutContainsType, loadCollaborationUsers, lowCodeFormLayoutBase, many2oneValue, markFieldChanged, messageAttachmentFiles, model, nativeFormDesignFieldKeys, nativeFormDesignFieldLabels, nativeLayoutVisibilityRevision, onNativeAttachmentSelected, onchangeModifiersPatch, one2manyCanCreate, one2manyCanInlineEdit, one2manyCanUnlink, one2manyColumnDisplayValue, one2manyColumnInputValue, one2manyColumnInputType, one2manyColumnQueryScope, one2manyColumns, one2manyCreateLabel, one2manyRemovalLabels, one2manyRowErrors, one2manyRowHints, one2manyRowLabel, one2manyRowStateLabel, one2manySummary, openNativeAttachment, openNativeChatterAction, openRelationCreateForm, pendingNativeAttachments, policyContext, queryMany2oneInline, recordId, relationCreateMode, relationIds, relationInlineCreate, relationKeyword, relationOptionsForField, relationUiLabel, reload, rememberFormConfigFieldLabel, removeMentionUser, removeMessageAttachment, removeOne2manyRow, removePendingNativeAttachment, removedOne2manyRows, renderProfile, replyNativeChatter, replyTarget, resolveContractFormFieldLabels, resolveContractV2ActionRules, resolveContractV2RuntimeContract, resolveInputPlaceholder, resolvePrimaryCreateFooterAction, resolveSelectPlaceholder, restoreOne2manyRow, rights, route, runAction, selectMentionUser, selectMessageAttachment, selectedMentionUsers, selectedRelationOptions, sendNativeChatter, session, setBooleanField, setMany2oneField, setOne2manyRowField, setRelationIds, setRelationKeyword, setRelationMultiField, setSelectionField, setTextField, showHud, showOne2manyErrors, toDateInputValue, toDatetimeInputValue, updateNativeActivity, useRecordCollaborationPresentation, useRecordContractSemantics, useRecordFormFieldSchemas, useRecordFormLayout, v2ContractStore, validationErrors, validationFieldErrors, visibleOne2manyRows } = dependencies;
  const chatterTimelineHasMore = dependencies.chatterTimelineHasMore;
  const chatterTimelineLoading = dependencies.chatterTimelineLoading;
  const loadMoreNativeChatterTimeline = dependencies.loadMoreNativeChatterTimeline;
  const activeTimelineScope = dependencies.activeTimelineScope;
  const timelineScopeCounts = dependencies.timelineScopeCounts;
  const selectTimelineScope = dependencies.selectTimelineScope;
  const followers = dependencies.followers;
  const followerCount = dependencies.followerCount;
  const isFollowing = dependencies.isFollowing;
  const canFollow = dependencies.canFollow;
  const canUnfollow = dependencies.canUnfollow;
  const followersLoading = dependencies.followersLoading;
  const followerError = dependencies.followerError;
  const updateNativeFollower = dependencies.updateNativeFollower;
  const attachmentDeletingIds = dependencies.attachmentDeletingIds;
  const deleteNativeAttachment = dependencies.deleteNativeAttachment;
  const messageDeletingIds = dependencies.messageDeletingIds;
  const deleteNativeMessage = dependencies.deleteNativeMessage;
  const setTechnicalCompanionTextField = dependencies.setTechnicalCompanionTextField;
  const resolvedModifierValues = dependencies.resolvedModifierValues;
  const formFields = computed(() => resolveContractV2FormFieldMap(v2ContractStore.value));
  const contractSaveLabel = computed(() => String(dependencies.contractSaveAction.value?.label || '').trim());

  const contractActions = computed<ContractAction[]>(() => {
    const v2ButtonStatus = collectContractV2ButtonStatusById(v2ContractStore.value);
    return buildContractFormActions({
      model: model.value,
      recordId: recordId.value,
      renderProfile: renderProfile.value,
      v2ButtonStatus,
      v2ActionRuleList: resolveContractV2ActionRules(v2ContractStore.value) as Array<Record<string, unknown>>,
      // The executable-adapter list must resolve a declared visibility
      // modifier from the same authoritative union the renderer uses: the
      // contract's modifier dependency closure plus the live form values.
      // Resolving it against live form values alone drops the adapter exactly
      // when the declared state makes the action visible again.
      values: resolvedModifierValues?.()
        ?? resolveContractV2ModifierValues(v2ContractStore.value, dependencies.modifierValues?.() ?? formData as Record<string, unknown>),
      resolveActionReference: (requested) => resolveAuthorizedWindowActionTarget(
        routeAuthorityEntries(session.routeAuthority),
        requested,
        {
          query: route.query as Record<string, unknown>,
          companyId: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || null,
          selectedRecordId: Number(session.recordContext?.selected?.id || 0) || null,
        },
      ),
    }).map((action: ContractAction) => route.query.preview_token
      ? { ...action, enabled: false, canExecuteAfterSave: false, hint: '未发布配置预览不执行业务动作' } : action);
  });

  const headerActions = computed(() => contractActions.value.filter((item) => item.level === 'header' || item.level === 'toolbar'));
  const bodyActions = computed(() => contractActions.value.filter((item) => item.level !== 'header' && item.level !== 'toolbar'));

  const contractFieldLabels = computed<Record<string, string>>(() => resolveContractFormFieldLabels(contract.value, v2ContractStore.value?.snapshot));

  function contractFieldLabel(name: string) {
    return contractFieldLabels.value[String(name || '').trim()] || '';
  }
  const {
    activeChatterAction,
    messageAction,
    activeActivityAction,
    nativeAttachmentMaxBytes,
    nativeAttachmentAcceptedTypes,
    nativeAttachmentUploadEnabled,
    nativeFollowerContract,
    nativeChatterActions,
    nativeAttachments,
    nativeCollaborationPanelProps,
    nativeCollaborationPanelListeners,
    resolveNativeAttachmentLabel,
  } = useRecordCollaborationPresentation({
    v2ContractStore, recordId, model, renderProfile, busy,
    saveLabel: contractSaveLabel,
    configurationPreview: computed(() => Boolean(route.query.preview_token)),
    activeChatterMode, activeChatterLabel, chatterDraft, replyTarget, activitySummary, activityDeadline, activityNote,
    collaborationUserQuery, collaborationUserOptions, collaborationUserChoices, collaborationUsersLoading,
    selectedMentionUsers, activityAssigneeId, chatterPosting, chatterError, chatterTimeline, activeTimelineScope, timelineScopeCounts,
    chatterUnavailable: dependencies.chatterUnavailable,
    chatterTimelineHasMore, chatterTimelineLoading, activityUpdatingIds,
    followers, followerCount, isFollowing, canFollow, canUnfollow, followersLoading, followerError,
    attachmentError, attachmentUploading, attachmentDeletingIds, messageDeletingIds, pendingNativeAttachments, messageAttachmentFiles, onNativeAttachmentSelected,
    closeNativeChatterComposer, loadCollaborationUsers, openNativeChatterAction, openNativeAttachment, deleteNativeAttachment, deleteNativeMessage,
    removeMentionUser, removeMessageAttachment, removePendingNativeAttachment, selectMentionUser, selectMessageAttachment, sendNativeChatter, replyNativeChatter, updateNativeActivity,
    loadMoreNativeChatterTimeline, selectTimelineScope, updateNativeFollower,
  });

  const hasNativeChatterNode = computed(() => nativeLayoutContainsType(nativeFormLayoutNodes.value, 'chatter'));

  function nativeLayoutContainsType(nodes: NativeFormLayoutNode[], type: string): boolean {
    return layoutContainsType(nodes as Array<Record<string, unknown>>, type);
  }

  function contractActionFromNativeRow(row: Record<string, unknown>): ContractAction | null {
    return resolveContractActionForNativeOccurrence(contractActions.value, row);
  }

  const resolveNativeActionState = (row: Record<string, unknown>) =>
    resolveNativeContractActionState(
      contractActionFromNativeRow(row),
      busy.value,
      String(busyActionIdentity?.value || ''),
    );

  const primarySubmitAction = computed<ContractAction | null>(() => {
    if (isIntakeCreateMode.value) return null;
    if (!model.value) return null;
    if (!recordId.value) return null;
    const runtime = resolveContractV2RuntimeContract(v2ContractStore.value);
    if (String(runtime.interactionMode || '').trim() === 'wizard') {
      const wizardAction = contractActions.value.find((action) => (
        action.level === 'footer'
        && action.presentationTier === 'primary'
        && action.enabled
      ));
      if (wizardAction) return wizardAction;
    }
    const visibleAction = headerActions.value.find((action) => isUnifiedSubmitAction(action));
    return visibleAction || null;
  });

  const primaryCreateFooterAction = computed<ContractAction | null>(() => {
    if (isIntakeCreateMode.value) return null;
    if (!model.value || recordId.value) return null;
    if (primarySubmitAction.value) return null;
    return resolvePrimaryCreateFooterAction({
      actions: contractActions.value,
    });
  });

  async function runNativeLayoutAction(row: Record<string, unknown>) {
    const action = contractActionFromNativeRow(row);
    if (!action) return;
    await runAction(action);
  }

  const {
    advancedFieldNames, contractVisibleFields, coreFieldNames, fieldSemanticMeta, focusFirstValidationError,
    focusValidationError, hasAdvancedFields, nonSceneValidationErrors, policyRequiredFields, reloadLatestRecord,
    sceneValidationPanel, sceneValidationRequiredFields, validationRequiredFields,
  } = useRecordContractSemantics({
    v2ContractStore, renderProfile, validationErrors, validationFieldErrors,
    intentConfirmationRef, formConflict,
    layoutNodes: () => layoutNodes.value,
    reload: () => reload(),
    focusValidationError: focusProductFormValidationError,
  });

  const {
    baseNativeFormLayoutNodes, currentNativeFieldOrder, ensureFieldOrderDraftStartsFromCurrentLayout,
    evaluateNativeActionVisibility, evaluateNativeModifierValue, fieldModifierMap, formDataFieldNames, isFieldVisible,
    isNativeFieldVisible, isNativeLayoutNodeVisible, isWritableFieldVisible,
    nativeFormLayoutNodes, nativeFormRootColumns, nativeGroupCount, nativeNotebookPageCount, nativeStatusbar, nativeStatusbarNodeIdentity,
    nativeVisibleFieldNames, nativeVisibleSectionTitles, rawNativeFormLayoutNodes, resolveNativeButtonLabel,
    runtimeFieldStates, runtimeNativeFormLayoutNodes, runtimeOccurrenceState, runtimeState, setStatusbarValue, showNativeDefaultSectionTitle, useNativeFormTree,
  } = useRecordFormLayout({
    v2ContractStore, contractVisibleFields, onchangeModifiersPatch, formData,
    modifierValues: dependencies.modifierValues, resolvedModifierValues: dependencies.resolvedModifierValues,
    isQuickIntakeMode, contractFieldLabel, fieldSemanticMeta, showHud, advancedExpanded,
    coreFieldNames, advancedFieldNames, renderProfile, recordId, isContractFieldOrderEditable,
    fieldOrderDraft, fieldOrderPreviewActive, changedFieldGroupDraft, fieldMoveTargetDraft,
    fieldGroupBase, fieldGroupDraft, effectiveGroupVisible, lowCodeFormLayoutBase,
    nativeLayoutVisibilityRevision, nativeFormDesignFieldKeys, nativeFormDesignFieldLabels,
    formLayoutColumnsDraft, fieldVisibilityDraft, contractActionFromNativeRow, policyContext, rights,
    markFieldChanged, layoutNodes: () => layoutNodes.value,
  });

  const { layoutNodes, nativeFieldSchemasForNodes, nativeRequiredEditableFieldNames } = useRecordFormFieldSchemas({
    contract, v2ContractStore, nativeFormLayoutNodes, isNativeFieldVisible, isNativeLayoutNodeVisible,
    runtimeState, recordId, rights, contractFieldLabel, isContractFieldOrderEditable, effectiveFieldSize,
    rememberFormConfigFieldLabel, fieldOrderPreviewActive, fieldOrderDraft, formData, isFieldVisible,
    contractVisibleFields, coreFieldNames, advancedFieldNames, evaluatePolicyContext: policyContext,
    runtimeFieldStates, validationErrors, validationFieldErrors, model,
    relationOptionsForField, relationCreateMode, relationInlineCreate, relationKeyword, canQuickCreateRelation: dependencies.canQuickCreateRelation,
    canOpenRelationRecordForm, relationUiLabel, inputFieldValue, many2oneValue,
    toDateInputValue, toDatetimeInputValue, evaluateNativeModifierValue, runtimeOccurrenceState,
  });

  function collectSceneValidationPrecheckErrors(fieldLabels: Record<string, string>): string[] {
    const mainData = resolveContractV2MainData(v2ContractStore.value);
    return collectSceneValidationPrecheckErrorsFromRules({
      requiredFields: sceneValidationRequiredFields.value,
      fieldLabels,
      isFieldVisible,
      fieldValue: (field) => sceneValidationValue(formData, mainData, field),
      isMissingValue: isMissingRequiredValue,
      // The precheck must judge with the same type awareness as save-time
      // required validation, otherwise an unchecked boolean is blocked while an
      // empty relation slips through. The contract is the only type authority.
      fieldType: (field) => fieldType(formFields.value[field]),
      errorCode: ErrorCodes.SCENE_VALIDATION_REQUIRED,
    });
  }

  function onTemplateFieldChange(payload: FormSectionFieldChange) {
    // The occurrence identity travels with the event from the emitting control
    // all the way to the draft mutation, so a read-only position cannot borrow
    // the writability of a sibling position of the same field.
    const occurrenceKey = String(payload.occurrenceKey || '').trim();
    if (payload.nativeTaxTotals && payload.widget === 'account-tax-totals-field') {
      setTextField(payload.name, payload.nativeTaxTotals, occurrenceKey);
      return;
    }
    if (payload.technicalCompanion) {
      setTechnicalCompanionTextField(payload.name, String(payload.value ?? ''));
      return;
    }
    if (String(payload.type || '').trim().toLowerCase() === 'many2one' && payload.action === 'query') {
      queryMany2oneInline(payload.name, payload.descriptor, String(payload.value ?? ''), occurrenceKey);
      return;
    }
    if (String(payload.type || '').trim().toLowerCase() === 'many2one' && payload.action === 'commit') {
      void commitMany2oneInline(payload.name, payload.descriptor, String(payload.value ?? ''), occurrenceKey);
      return;
    }
    dispatchTemplateFieldChange(payload, {
      onBoolean: (name, value, key) => setBooleanField(name, value, key),
      onSelection: (name, value, key) => setSelectionField(name, value, key),
      onMany2one: (name, descriptor, value, key) => setMany2oneField(name, descriptor, value, key),
      onText: (name, value, key) => setTextField(name, value, key),
    });
    const filenameField = String(
      payload.descriptor?.filename || formFields.value[payload.name]?.filename || '',
    ).trim();
    if (String(payload.type || '').trim().toLowerCase() === 'binary' && filenameField && payload.fileName) {
      setTechnicalCompanionTextField(filenameField, payload.fileName);
    }
  }

  const relationFieldAdapter = computed<RelationFieldAdapter>(() => ({
    busy: busy.value || autosaveTagsPending.value,
    showOne2manyErrors: showOne2manyErrors.value,
    currentModel: model.value,
    currentRecordId: recordId.value,
    relationModelOf: (fieldName: string) => {
      const descriptor = formFields.value[fieldName]?.descriptor;
      return String((descriptor as { relation?: string } | undefined)?.relation || '');
    },
    relationKeyword,
    setRelationKeyword,
    closeRelationCandidatePanel,
    relationIds,
    selectedRelationOptions,
    relationCandidateStatus: dependencies.relationCandidateStatus,
    relationOptionsForField,
    setRelationMultiField,
    setRelationIds,
    relationCreateMode: (fieldName: string, occurrenceKey?: string) => {
      const mode = relationCreateMode(formFields.value[fieldName]);
      return mode === 'quick' && !dependencies.canQuickCreateRelation(fieldName, occurrenceKey) ? 'none' : mode;
    },
    relationInlineCreate: (fieldName: string, occurrenceKey?: string) => {
      const inline = relationInlineCreate(formFields.value[fieldName]);
      return !inline.enabled || dependencies.canQuickCreateRelation(fieldName, occurrenceKey) ? inline : { ...inline, enabled: false };
    },
    relationCreateLabel: (fieldName: string) => {
      const descriptor = formFields.value[fieldName];
      const mode = relationCreateMode(descriptor);
      if (mode === 'page' || mode === 'dialog') return relationUiLabel(descriptor, 'create_and_edit');
      if (mode === 'quick') return relationUiLabel(descriptor, 'quick_create');
      return '';
    },
    relationInlineCreateLabel: (fieldName: string, occurrenceKey?: string) => {
      const descriptor = formFields.value[fieldName];
      const template = relationUiLabel(descriptor, 'inline_create');
      const label = relationKeyword(fieldName, occurrenceKey).trim();
      return template.includes('%s') ? template.replace('%s', label) : template || label;
    },
    canOpenRelationRecord: (fieldName: string) => canOpenRelationRecordForm(fieldName, formFields.value[fieldName]),
    relationOpenLabel: (fieldName: string) => relationUiLabel(formFields.value[fieldName], 'open_existing', '维护当前项'),
    relationSearchLabel: (fieldName: string) => relationUiLabel(formFields.value[fieldName], 'search_more'),
    canInlineCreateRelation: (fieldName: string, occurrenceKey?: string) =>
      Boolean(relationKeyword(fieldName, occurrenceKey).trim() && dependencies.canQuickCreateRelation(fieldName, occurrenceKey)),
    openRelationCreate: (fieldName: string, occurrenceKey?: string) => {
      const descriptor = formFields.value[fieldName];
      if (!descriptor) return;
      void openRelationCreateForm(fieldName, descriptor, { occurrenceKey });
    },
    quickCreateRelationMany: (fieldName: string, keyword: string, occurrenceKey?: string) =>
      dependencies.quickCreateMany2manyTag(fieldName, { keyword, occurrenceKey }),
    one2manyCanCreate,
    one2manyCanInlineEdit,
    one2manyCanUnlink,
    one2manyCanOpenRow: (fieldName: string, row: RelationFieldRow) => {
      const recordId = dependencies.one2manyRowRecordId(row);
      return recordId > 0 && dependencies.canOpenRelationRecord(
        fieldName,
        recordId,
        dependencies.effectiveFieldDescriptor(fieldName),
      );
    },
    openOne2manyRow: (fieldName: string, row: RelationFieldRow) => {
      const recordId = dependencies.one2manyRowRecordId(row);
      if (recordId <= 0 || !dependencies.canOpenRelationRecord(
        fieldName,
        recordId,
        dependencies.effectiveFieldDescriptor(fieldName),
      )) return;
      void dependencies.openRelationRecord(
        fieldName,
        recordId,
        dependencies.effectiveFieldDescriptor(fieldName),
      );
    },
    one2manyCreateLabel,
    one2manyRemovalLabels,
    addOne2manyRow: (fieldName: string, createControlKey?: string) => {
      if (!one2manyCanCreate(fieldName)) return;
      addOne2manyRow(fieldName, createControlKey);
    },
    one2manySummary,
    isOne2manyHydrating,
    visibleOne2manyRows,
    one2manyRowStateLabel,
    prepareOne2manyColumns: (fieldName: string) => dependencies.ensureRelationFieldDescriptors?.(fieldName),
    one2manyColumns,
    one2manyVisibleColumns: dependencies.one2manyVisibleColumns,
    one2manyEffectiveColumn: dependencies.one2manyEffectiveColumn,
    one2manyColumnQueryScope,
    queryOne2manyColumnOptions: dependencies.queryOne2manyColumnOptions,
    relationRuntimeGeneration: dependencies.relationRuntimeGeneration,
    setOne2manyRowField: (fieldName: string, rowKey: string, column: RelationFieldColumn, value: unknown) => {
      if (!one2manyCanInlineEdit(fieldName)) return;
      if (autosaveTagsPending.value) return;
      delete validationFieldErrors.value[businessRowErrorKey(fieldName, rowKey, column.name)];
      if (!Object.keys(validationFieldErrors.value).length) validationErrors.value = [];
      const selectedRow = () => (visibleOne2manyRows(fieldName) as RelationFieldRow[]).find(row => row.key === rowKey);
      const row = selectedRow();
      if (!row || column.readonly) return;
      const tagChange = column.widget === 'autosave_many2many_tags';
      const columns = one2manyColumns(fieldName) as RelationFieldColumn[];
      const watchedFields = new Set(columns.flatMap(tagColumn => {
        const carrier = tagColumn.widgetSemantics;
        return carrier?.kind === 'autosave_relation_tags' && Array.isArray(carrier.watch_fields)
          && one2manyTagIds(row.values[tagColumn.name]).length
          ? carrier.watch_fields.filter((item): item is string => typeof item === 'string') : [];
      }));
      if (!tagChange && !watchedFields.size) {
        void setOne2manyRowField(fieldName, rowKey, column, value);
        return;
      }
      const watchValues = () => JSON.stringify([...watchedFields].map(name => {
        const value = selectedRow()?.values[name];
        return columns.find(candidate => candidate.name === name)?.ttype === 'many2one' && Array.isArray(value)
          ? value[0] : value;
      }));
      const before = watchValues();
      const previous = row.values[column.name];
      const rowId = row.id;
      const ownsRequest = dependencies.captureRelationRequest(`autosave-tags:${fieldName}:${rowKey}:${column.name}`);
      autosaveTagsPending.value = true;
      void runOne2manyTagAutosave({
        update: () => setOne2manyRowField(fieldName, rowKey, column, value),
        ownsDraft: () => {
          // Native onchange replaces the row object while preserving its identity.
          const current = selectedRow();
          return ownsRequest() && Boolean(current && current.id === rowId);
        },
        needsSave: () => tagChange || before !== watchValues(),
        save: dependencies.saveNativeTags,
        restore: () => setOne2manyRowField(fieldName, rowKey, column, previous),
        onError: () => { validationErrors.value = ['标签未能保存，请重试。']; },
      }).finally(() => { autosaveTagsPending.value = false; });
    },
    removeOne2manyRow: (fieldName: string, rowKey: string) => {
      if (!one2manyCanUnlink(fieldName)) return;
      removeOne2manyRow(fieldName, rowKey);
    },
    one2manyRowErrors,
    one2manyCellError: dependencies.one2manyCellError,
    one2manyRowHints,
    removedOne2manyRows,
    restoreOne2manyRow,
    one2manyRowLabel,
    selectPlaceholder: resolveSelectPlaceholder,
    one2manyColumnInputType,
    one2manyColumnInputValue,
    one2manyColumnDisplayValue,
    readContext: resolveContractFormReadContext(v2ContractStore.value),
    inputFieldValue,
    fieldInputType,
    inputPlaceholder: resolveInputPlaceholder,
    setTextField,
  }));


  return {
    contractActions,
    headerActions,
    bodyActions,
    contractFieldLabels,
    contractFieldLabel,
    activeChatterAction,
    messageAction,
    activeActivityAction,
    nativeAttachmentMaxBytes,
    nativeAttachmentAcceptedTypes,
    nativeAttachmentUploadEnabled,
    nativeFollowerContract,
    nativeChatterActions,
    nativeAttachments,
    nativeCollaborationPanelProps,
    nativeCollaborationPanelListeners,
    resolveNativeAttachmentLabel,
    hasNativeChatterNode,
    nativeLayoutContainsType,
    contractActionFromNativeRow,
    resolveNativeActionState,
    isUnifiedSubmitMethod,
    isUnifiedSubmitAction,
    primarySubmitAction,
    primaryCreateFooterAction,
    runNativeLayoutAction,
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
    baseNativeFormLayoutNodes,
    currentNativeFieldOrder,
    ensureFieldOrderDraftStartsFromCurrentLayout,
    evaluateNativeActionVisibility,
    evaluateNativeModifierValue,
    fieldModifierMap,
    formDataFieldNames,
    isFieldVisible,
    isNativeFieldVisible,
    isNativeLayoutNodeVisible,
    isWritableFieldVisible,
    nativeFormLayoutNodes,
    nativeFormRootColumns,
    nativeGroupCount,
    nativeNotebookPageCount,
    nativeStatusbar,
    nativeStatusbarNodeIdentity,
    nativeVisibleFieldNames,
    nativeVisibleSectionTitles,
    rawNativeFormLayoutNodes,
    resolveNativeButtonLabel,
    runtimeFieldStates,
    runtimeNativeFormLayoutNodes,
    runtimeState,
    setStatusbarValue,
    showNativeDefaultSectionTitle,
    useNativeFormTree,
    layoutNodes,
    nativeFieldSchemasForNodes,
    nativeRequiredEditableFieldNames,
    collectSceneValidationPrecheckErrors,
    onTemplateFieldChange,
    relationFieldAdapter,
  };
}
