/* eslint-disable @typescript-eslint/no-unused-vars, no-extra-boolean-cast, vue/attributes-order */
<template>
  <LayoutShell
    :content-layout="recordContentLayoutMode"
    :class="['sc-page', 'sc-product-workspace-stack', { 'contract-form-native-shell': useNativeFormTree }]"
    :data-printable-form="status === 'ok' && !isConfigurationPreview && !showCurrentFormFieldConfigScope && !recordMissing && !renderErrorMessage || undefined"
    data-product-page-mode="form" data-semantic-component="ContractFormPage"
    :data-state="status"
    :data-form-model="model"
    :data-form-composition="standardFormComposition.decision.value.composition"
    :data-form-composition-reason="standardFormComposition.decision.value.reason"
    :data-detail-composition="standardDetailComposition.decision.value.composition"
    :data-detail-composition-adopted="String(standardDetailComposition.adopted.value)"
    :data-detail-composition-reason="standardDetailComposition.decision.value.reason"
    :data-form-record="recordId ? String(recordId) : 'new'"
    :data-form-action-id="String(actionId || '')"
    :data-form-menu-id="String(Number(route.query.menu_id || 0) || '')"
    :data-v2-shadow-store="String(v2ShadowStoreReady)" :data-v2-shadow-widgets="String(v2ShadowWidgetCount)"
    :data-v2-shadow-actions="String(v2ShadowActionCount)" :data-v2-shadow-button-statuses="String(v2ShadowButtonStatusCount)"
    :data-v2-shadow-field-codes="String(v2ShadowFieldCodeCount)" :data-v2-shadow-field-overlap="String(v2ShadowLegacyFieldOverlapCount)"
    :data-v2-shadow-field-missing="v2ShadowLegacyFieldMissingPreview" :data-v2-shadow-layout-source="v2ShadowLayoutSourceKind"
    :data-v2-shadow-global-source="v2ShadowGlobalSourceKind" :data-v2-shadow-source-context="v2ShadowSourceContextKind"
    :data-v2-shadow-status-fields="String(v2ShadowStatusFieldCount)" :data-v2-shadow-value-fields="String(v2ShadowValueFieldCount)"
    :data-v2-shadow-main-data-fields="String(v2ShadowMainDataFieldCount)"
    :data-v2-shadow-readonly-values="String(v2ShadowReadonlyValueCount)"
    :data-v2-shadow-value-source="v2ShadowValueSourceKind"
    :data-v2-shadow-error="v2ContractDecodeError || '-'"
  >
    <DocumentLayoutDialog v-if="layoutRequest" :request="layoutRequest" @close="layoutRequest = null" />
    <ScDialog
      v-if="dialogOnchangeWarning"
      :open="true"
      :title="dialogOnchangeWarning.title ?? ''"
      :description="dialogOnchangeWarning.message || ''"
      @close="dismissOnchangeWarning(dialogOnchangeWarning)"
    />
    <h1 v-if="initialFormLoading" class="sc-visually-hidden">{{ pageDisplayTitle }}</h1>
    <ScInlineState v-if="recordId && primarySubmitAction && route.query.create_recovery === 'upload'" state="error" label="单据已保存，附件上传未完成。请在当前单据重新选择附件后提交。" />
    <ScInlineState v-else-if="recordId && primarySubmitAction && route.query.create_recovery === 'submit'" state="error" label="单据已保存，提交未完成。请在当前单据核对后重试。" />
    <div ref="printHeading" class="form-print-heading">
      <strong>{{ pageDisplayTitle }}</strong>
      <span v-if="pageDisplaySubtitle && pageDisplaySubtitle !== pageDisplayTitle">{{ pageDisplaySubtitle }}</span>
      <span v-if="nativeStatusbar.visible">{{ nativeStatusbar.states.find(item => item.value === nativeStatusbar.current)?.label }}</span>
      <span v-if="hasChanges || !recordId">未保存草稿</span>
    </div>
    <ContractFormProductHeader
      v-if="!initialFormLoading && !recordMissing && !renderErrorMessage && status !== 'error'"
      :title="pageDisplayTitle" :subtitle="pageDisplaySubtitle" :prefer-page-title="Boolean(actionEntryHeading)" :hide-title="!isConfigurationPreview && suppressPageHeaderTitle" :show-hud="showHud"
      :model="model" :record-id-display="recordIdDisplay" :action-id="actionId" :contract-meta-line="contractMetaLine"
      :intake-mode="isIntakeCreateMode" :intake-required-summary="intakeRequiredSummary" :intake-missing-summary="intakeMissingSummary" :statusbar="nativeStatusbar"
      :status-interactive="!isConfigurationPreview && nativeStatusbar.visible && !nativeStatusbar.readonly"
      :presentation-mode="canonicalProductFloorplan?.decisionMode ? 'task' : 'workspace'"
      :mode="renderProfile" :mode-label="currentRenderProfileLabel" :dirty="hasChanges" :changed-field-count="changedFieldCount"
      :show-back="true"
      :back-label="formExitPresentation.label"
      :back-semantic-identity="formExitPresentation.semanticIdentity"
      :busy="busy || status === 'loading'" :busy-kind="busyKind" :show-return="showReturnToBusinessConfigAction" :show-draft-save="!isConfigurationPreview && !canonicalProductRendererActive && showDraftSaveAction" :draft-save-disabled="draftSaveDisabled" :draft-save-label="draftSaveButtonLabel"
      :show-primary-form-action="!isConfigurationPreview && !canonicalProductRendererActive && showPrimaryBusinessFormAction" :primary-form-action-disabled="primaryFormActionDisabled" :primary-form-action-hint="primaryFormActionHint" :submit-label="submitButtonLabel" :primary-action="primaryBusinessFormAction"
      :direct-actions="isConfigurationPreview || canonicalProductRendererActive ? [] : headerBusinessDirectActions" :overflow-actions="isConfigurationPreview || canonicalProductRendererActive ? [] : headerBusinessOverflowActions" :config-actions="isConfigurationPreview || canonicalProductRendererActive ? [] : headerConfigActionsVisible" :canonical-direct-actions="!isConfigurationPreview && canonicalProductRendererActive ? canonicalHeaderActions.direct : []" :canonical-overflow-actions="!isConfigurationPreview && canonicalProductRendererActive ? canonicalHeaderActions.overflow : []"
      :show-discard="showDiscardAction" :show-debug="showDebugActionsVisible" :contract-present="Boolean(contract)" :discard-label="formUiLabel('discard')" :reload-label="formUiLabel('reload')"
      @back="returnToPreviousPage" @set-status="setStatusbarValue" @return-workbench="returnToBusinessConfigDesigner" @save-draft="saveRecord()"
      :record-actions="recordHeaderActions" @record-action="runRecordDeleteAction"
      :show-edit="showEditRecordAction" @edit-record="editRecord"
      @run-primary="runPrimaryFormAction" @run-action="runAction" @canonical-action="runCanonicalFormAction($event.actionRef)" @canonical-save="saveRecord()" @discard="discardChanges" @copy="copyContractJson" @export="exportContractJson" @reload="reload"
    >
      <template #notice>
        <ScButton v-if="approvalEntry && approvalLink" variant="ghost"
          @click="router.push(approvalLink)">
          {{ approvalEntry.title }}
        </ScButton>
        <ScInlineState v-if="renderProfile === 'readonly' && !isConfigurationPreview && recordActionDenialMessages.length" data-record-action-denials>
          <span v-for="message in recordActionDenialMessages" :key="message">{{ message }}</span>
        </ScInlineState>
        <ScInlineState
          v-if="!isConfigurationPreview && submissionReadinessNotice"
          :state="submissionReadinessNotice.state"
          data-submission-readiness
          :data-submission-status="submissionReadinessNotice.status"
        >
          <strong>{{ submissionReadinessNotice.statusLabel }}</strong>
          <span>{{ submissionReadinessNotice.message }}</span>
          <span v-if="submissionReadinessNotice.nextStep">{{ submissionReadinessNotice.nextStep }}</span>
        </ScInlineState>
    <ScInlineState v-if="isConfigurationPreview" class="configuration-preview-banner" data-configuration-preview>
      <strong>未发布配置预览 · 不产生业务写入</strong>
      <div>{{ pageDisplayTitle }} · 入口 {{ actionId }} · 公司 {{ session.recordContext?.company_name || session.recordContext?.selected?.company_name || session.recordContext?.company_id || '待验证' }} · 视图 {{ route.query.view_id }} · {{ route.query.preview_role_key }}</div>
      <a :href="configurationDesignerUrl">返回设计器</a>
    </ScInlineState>
    <ScInlineState
      v-if="!recordId && intakeAutosavePolicy && (intakeAutosaveCandidate || intakeAutosaveNotice)"
      :state="intakeAutosaveState"
      data-intake-autosave
      :data-intake-autosave-state="intakeAutosaveCandidate ? 'recoverable' : intakeAutosaveNotice?.kind || 'idle'"
    >
      <strong>{{ intakeAutosaveCandidate ? '发现可恢复的新建输入' : '' }}</strong>
      <span>{{ intakeAutosaveCandidate ? intakeAutosaveCoverageText : intakeAutosaveNotice?.message }}</span>
      <template v-if="intakeAutosaveCandidate" #actions>
        <ScButton variant="primary" size="small" @click="restoreIntakeAutosaveDraft">恢复</ScButton>
        <ScButton variant="ghost" size="small" @click="discardIntakeAutosaveDraft">丢弃</ScButton>
      </template>
    </ScInlineState>
      </template>
    </ContractFormProductHeader>
    <ScInlineState v-if="isConfigurationPreview && (renderErrorMessage || status === 'error')" state="error" data-configuration-preview-recovery>
      <span>预览未能打开。请返回设计器重新核验或签发预览，配置草稿未因此发布。</span>
      <a :href="configurationDesignerUrl">返回设计器</a>
    </ScInlineState>
    <ProductFormLoadingSkeleton v-if="initialFormLoading" :loading-label="`正在载入${pageDisplayTitle || '表单'}`" />
    <StatusPanel v-else-if="renderErrorMessage" :title="pageDisplayTitle" :message="renderErrorMessage" :contract-defect="renderErrorDefect" variant="error" :on-retry="reload" />
    <StatusPanel v-else-if="status === 'error'" :title="pageDisplayTitle" :message="errorMessage" :error-code="loadError.status" :reason-code="loadError.reason" :trace-id="loadError.trace" :contract-defect="renderErrorDefect" variant="error" :on-retry="reload" />
    <StatusPanel v-else-if="recordMissing" :title="pageDisplayTitle" :message="submissionFeedback?.message || '该记录不存在，可能已被删除或当前链接已经失效。'" :error-code="submissionFeedback ? undefined : 404" variant="error" retry-label="返回安全页面" :on-retry="() => router.push('/')" />
    <ScCard v-else :class="['card', 'sc-product-main-surface', { 'card--flow': isIntakeCreateMode, 'card--detail': standardDetailComposition.adopted.value, 'is-refreshing': status === 'loading' }]"
      :appearance="isIntakeCreateMode || standardDetailComposition.adopted.value ? 'flow' : 'main-surface'" :bordered="!isIntakeCreateMode && !standardDetailComposition.adopted.value"
      :aria-busy="status === 'loading' || undefined" :inert="status === 'loading' || undefined" data-workspace-primary-content>
      <ContractFormActionBlocks
        v-if="!isConfigurationPreview && !canonicalProductFloorplan?.decisionMode && ((pageSectionEnabled('next_actions', true) && pageSectionTagIs('next_actions', 'section')) || (pageSectionEnabled('stat_buttons', true) && pageSectionTagIs('stat_buttons', 'div')))"
        :style="[pageSectionStyle('next_actions'), pageSectionStyle('stat_buttons')]"
        :body-actions="bodyActions"
        :busy="busy"
        :is-intake-create-mode="isIntakeCreateMode"
        :show-hud="showHud"
        :suppress-body-actions="actionPlaceholderGate.suppressBodyActions"
        :use-native-form-tree="useNativeFormTree"
        @run-action="runAction"
      />
      <section v-if="pageSectionEnabled('details_fallback', true) && pageSectionTagIs('details_fallback', 'section')" class="form-grid" :class="{ 'form-grid--designer-workspace': showCurrentFormFieldConfigScope }" :style="pageSectionStyle('details_fallback')">
        <StatusPanel
          v-if="sceneValidationPanel?.suggestedAction"
          title="表单校验失败"
          :message="sceneValidationPanel.message"
          :error-code="sceneValidationPanel.code"
          :reason-code="sceneValidationPanel.code"
          :hint="sceneValidationPanel.hint"
          :suggested-action="sceneValidationPanel.suggestedAction"
          variant="error"
        />
        <ProductFormErrorSummary
          :errors="sceneValidationPanel && !sceneValidationPanel.suggestedAction ? [sceneValidationPanel.message, ...nonSceneValidationErrors] : nonSceneValidationErrors"
          :field-errors="validationFieldErrors"
          :conflict="formConflict"
          @focus-error="focusValidationError"
          @reload-latest="reloadLatestRecord"
        />
        <p v-if="inlineOnchangeWarnings.length" class="validation-warn">
          {{ inlineOnchangeWarnings.map((item) => item.message || item.title || '').filter(Boolean).join('；') }}
        </p>
        <p v-if="submissionFeedback && !nonSceneValidationErrors.includes(submissionFeedback.message)" class="submission-feedback" :class="`submission-feedback--${submissionFeedback.kind}`"
          :role="submissionFeedback.kind === 'error' ? 'alert' : 'status'">
          {{ submissionFeedback.message }}
          <RouterLink v-if="submissionFeedback.checkCreatedRecord"
            :to="formSceneKey ? buildPagePath(formSceneKey) : '/'" target="_blank" rel="noopener">
            在新标签页核对记录
          </RouterLink>
        </p>
        <BoundFormSettingsPanel
          v-if="showCurrentFormFieldConfigScope && boundFormDesignerSnapshot"
          :key="`${boundFormDesignerSnapshot.pageInfo.model}:${boundFormDesignerSnapshot.formStructureContract?.sourceAuthority.governance_source.resolvedActionId}:${boundFormDesignerSnapshot.formStructureContract?.sourceAuthority.governance_source.resolvedViewId}:${session.recordContext?.company_id}:${session.roleSurface?.role_code}`"
          :snapshot="boundFormDesignerSnapshot"
          :role-key="String(session.roleSurface?.role_code || '')"
        />
        <CurrentFormFieldSettingsPanel
          v-else-if="showCurrentFormFieldConfigScope"
          v-model:field-search-text="formDesignerFieldSearchText"
          v-model:order-placement="selectedFormSettingsOrderPlacement"
          v-model:order-target-key="selectedFormSettingsOrderTargetKey"
          v-model:selected-field-group-title-edit="selectedFormSettingsFieldGroupTitleEdit"
          :active-tab="formSettingsActiveTab"
          :audit-busy="formConfigAuditBusy"
          :audit-result="formConfigAuditResult"
          :audit-summary="formConfigAuditSummary"
          :busy="busy"
          :field-count="currentFormDesignFieldCount"
          :filtered-field-rows="formDesignerFilteredFieldRows"
          :format-operation-summary="formatFormConfigOperationSummary"
          :format-operation-time="formatFormConfigOperationTime"
          :group-navigator-items="formDesignerGroupNavigatorItems"
          :group-options="currentFormGroupOptions"
          :has-draft-changes="hasCurrentFormFieldDraftChanges"
          :layout-columns="formLayoutColumnsDraft"
          :operation-log="formConfigOperationLog"
          :operation-status-label="formConfigOperationStatusLabel"
          :operator-name="formConfigOperatorName"
          :order-target-options="selectedFormSettingsOrderTargetOptions"
          :scope="formFieldConfigScope"
          :selected-field-group-title="selectedFormSettingsFieldGroupTitle"
          :selected-field-key="selectedFormSettingsFieldKey"
          :selected-field-row="selectedFormSettingsFieldRow"
          :selected-field-size="selectedFormSettingsFieldSize"
          :selected-group-columns="selectedFormSettingsGroupColumns"
          :selected-group-visible="selectedFormSettingsGroupVisible"
          :suggested-hidden-count="suggestedHiddenFieldRows.length"
          @audit="auditCurrentFormConfiguration"
          @clear-operation-log="clearFormConfigOperationLog"
          @hide-suggested-internal-fields="hideSuggestedInternalFields"
          @layout-columns-change="onFormLayoutColumnsChange"
          @move-selected-field="moveSelectedFormSettingsFieldToOrderTarget"
          @open-custom-field-create="openCentralCustomFieldCreate"
          @preview="previewCurrentFormConfiguration"
          @reset="resetContractFieldOrder"
          @return-to-workbench="returnToBusinessConfigDesigner"
          @save="saveContractFieldOrder"
          @select-field="selectFormDesignerField"
          @select-group="selectFormDesignerGroup"
          @selected-field-group-move-change="onSelectedFormSettingsFieldGroupMoveChange"
          @selected-field-label-change="onSelectedFormSettingsFieldLabelChange"
          @selected-field-size-change="onSelectedFormSettingsFieldSizeChange"
          @selected-field-visibility-change="onSelectedFormSettingsFieldVisibilityChange"
          @selected-group-columns-change="onSelectedFormSettingsGroupColumnsChange"
          @selected-group-title-change="onSelectedFormSettingsGroupTitleChange"
          @selected-group-visibility-change="onSelectedFormSettingsGroupVisibilityChange"
        />
        <ContractFormDriverHost :key="formRouteIdentity()" v-if="!showCurrentFormFieldConfigScope" actions-in-header :render-model="canonicalFormRenderState.model" :error="canonicalFormDriverError" :driver-config="contractFormDriverConfig" :busy="busy" :claimed-statusbar-node-identity="nativeStatusbarNodeIdentity" :claimed-statusbar-field-code="nativeStatusbar.field" :collaboration-panel-listeners="nativeCollaborationPanelListeners" :collaboration-panel-props="nativeCollaborationPanelProps" :relation-adapter="relationFieldAdapter" :show-collaboration-panel="showNativeCollaborationPanel"
          :surfaces="formStructureSurfaces"
          :suppress-collaboration="dispatchContextCollaboration"
          @driver-change="changeContractFormDriver"
          @field-change="onTemplateFieldChange"
          @field-action="onContractFieldAction"
          @action-ref="runCanonicalFormAction"
          @native-action="runNativeLayoutAction"
          @save="saveRecord()"
        />
        <ContractFormNativeCanvas v-else-if="!boundFormDesignerSnapshot"
          :button-label-resolver="resolveNativeButtonLabel"
          :collaboration-panel-listeners="nativeCollaborationPanelListeners"
          :collaboration-panel-props="nativeCollaborationPanelProps"
          :designer-mode="true"
          :dirty="hasChanges"
          :field-actions="formSettingsFieldActions"
          :field-config-editable="isContractFieldOrderEditable"
          :field-order-count="fieldOrderDraft.length"
          :field-order-dragging-key="draggingFieldKey"
          :field-order-drop-placement="dropTargetPlacement"
          :field-order-drop-target-key="dropTargetFieldKey"
          :field-order-editable="isContractFieldOrderEditable"
          :field-order-index="contractInlineFieldOrderIndex"
          :field-schemas-for-nodes="nativeFieldSchemasForNodes"
          :field-selection-mode="isContractFieldOrderEditable"
          :is-node-visible="isNativeLayoutNodeVisible"
          :layout-nodes="nativeCanvasFormLayoutNodes"
          :layout-visibility-revision="nativeLayoutVisibilityRevision"
          :mode="renderProfile"
          :native-action-handler="runNativeLayoutAction"
          :native-action-state-resolver="resolveNativeActionState"
          :relation-adapter="relationFieldAdapter"
          :root-columns="nativeFormRootColumns"
          :selected-field-key="selectedFormSettingsFieldKey"
          :selected-field-row-label="selectedFormSettingsFieldRow?.label || ''"
          :show-collaboration-panel="showNativeCollaborationPanel"
          :show-default-section-title="showNativeDefaultSectionTitle"
          :use-native-form-tree="useNativeFormTree"
          @field-action="onContractFieldAction"
          @field-add-after="onContractInlineFieldAddAfter"
          @field-change="onTemplateFieldChange"
          @field-label-change="onContractInlineFieldLabelChange"
          @field-order-drag-end="onContractInlineFieldOrderDragEnd"
          @field-order-drag-leave="onContractInlineFieldOrderDragLeave"
          @field-order-drag-over="onContractInlineFieldOrderDragOver"
          @field-order-drag-start="onContractInlineFieldOrderDragStart"
          @field-order-drop="onContractInlineFieldOrderDrop"
          @field-order-group-drop="onContractInlineFieldOrderGroupDrop"
          @field-order-move="onContractInlineFieldOrderMove"
          @field-select="onFormSettingsFieldSelect"
          @group-add-field="onContractInlineGroupAddField"
          @group-rename="onContractInlineGroupRename"
          @native-action="runNativeLayoutAction"
        />
        <ContractModeSupportPanel
          v-if="!canonicalProductRendererActive && !boundFormDesignerSnapshot"
          :active-actions="activeContractModeActions"
          :advanced-expanded="advancedExpanded"
          :busy="busy"
          :low-code-field-create-dialog="lowCodeFieldCreateDialog"
          :low-code-precheck-warnings="lowCodePrecheckWarnings"
          :mode-feedback="contractModeFeedback"
          :prompt-fields="contractPromptFields"
          :prompt-values="contractPromptValues"
          :prompt-visible="Boolean(contractPromptRule)"
          :show-advanced-toggle="hasAdvancedFields && !isIntakeCreateMode && !useNativeFormTree"
          @cancel-prompt="closeContractPromptAction"
          @close-field-create="closeInlineCustomFieldCreate"
          @field-create-label-change="setFieldCreateLabel"
          @field-create-type-change="setFieldCreateType"
          @open-mode-action="openContractModeAction"
          @prompt-value-change="setContractPromptValue($event.fieldName, $event.value)"
          @submit-field-create="submitInlineCustomFieldCreate"
          @submit-prompt="submitContractPromptAction"
          @toggle-advanced="advancedExpanded = !advancedExpanded"
        />
      </section>
      <PageFooterTemplate v-if="!canonicalProductRendererActive && isIntakeCreateMode" :hint="formUiLabel('create_hint')">
        <template #default>
          <ScButton variant="ghost" :disabled="busy" @click="cancelIntake">取消</ScButton>
          <ScButton variant="primary" :disabled="isIntakeCreateDisabled" @click="() => saveRecord()">
            {{ intakeCreateButtonLabel }}
          </ScButton>
        </template>
      </PageFooterTemplate>
      <NativeCollaborationPanel
        v-if="!canonicalProductRendererActive && showNativeCollaborationPanel && !hasNativeChatterNode && pageSectionEnabled('chatter', true) && pageSectionTagIs('chatter', 'section')"
        :style="pageSectionStyle('chatter')"
        v-bind="nativeCollaborationPanelProps"
        v-on="nativeCollaborationPanelListeners"
      />
    </ScCard>
    <DevContextPanel
      v-if="showHud && pageSectionEnabled('dev_context', true) && pageSectionTagIs('dev_context', 'div')"
      :visible="true"
      :style="pageSectionStyle('dev_context')"
      title="表单上下文"
      :entries="hudEntries"
    />
    <RelationSearchDialog
      v-if="relationSearchDialog.open"
      :busy="busy"
      :dialog="relationSearchDialog"
      @close="closeRelationSearchDialog"
      @confirm="confirmRelationSearchSelection"
      @create="createRelationFromSearchDialog"
      @keyword-change="setRelationSearchKeyword"
      @selection-change="setRelationSearchSelection"
      @active-group="selectRelationSearchGroup"
      @page="runRelationSearch"
      @group-page="setRelationSearchSelection($event); runRelationSearch()"
      @search="runRelationSearch"
      @select-row="selectRelationSearchRow"
    />
    <RelationCreateDialog
      v-if="relationCreateDialog.open"
      :dialog="relationCreateDialog"
      @close="cancelRelationCreateDialog"
      @created="completeRelationCreateDialog"
    />
    <ContractReasonDialog ref="actionReasonDialogRef" />
    <IntentConfirmationDialog ref="intentConfirmationRef" />
    <AttachmentViewer ref="attachmentViewerRef" />
  </LayoutShell>
</template>
<script setup lang="ts">
import { readSubmissionReadinessNotice } from '../../../../packages/schema/src/submissionReadinessWire';
import { buildPagePath } from '../app/contracts/v2/pageEntry';
import { resolveContractV2SourceContext, resolveContractV2SurfacePolicies } from '../app/contracts/v2/store';
import ScInlineState from '../components/design-system/ScInlineState.vue';
import DocumentLayoutDialog from './contractForm/DocumentLayoutDialog.vue';
import ScDialog from '../components/design-system/ScDialog.vue';
import { showNativeActionNotification } from '../components/design-system/scActionNotification';
import { useNativeActionFeedback, type ActionFeedbackOwner } from './contractForm/useNativeActionFeedback';
import type { ApprovalEntry } from '../api/myWork';
import { approvalStepRoute } from '../app/presentation/productMyWorkPresentation';
import { computed, defineAsyncComponent, inject, type Ref as ApprovalRef, nextTick, onErrorCaptured, onMounted, onScopeDispose, provide, reactive, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router';
import StatusPanel from '../components/StatusPanel.vue';
import ProductFormErrorSummary from '../components/product-record/ProductFormErrorSummary.vue';
import IntentConfirmationDialog from '../components/business/IntentConfirmationDialog.vue';
import ContractReasonDialog from '../components/business/ContractReasonDialog.vue';
import AttachmentViewer from '../components/attachment/AttachmentViewer.vue';
import LayoutShell from '../components/template/LayoutShell.vue';
import ProductFormLoadingSkeleton from '../components/product-record/ProductFormLoadingSkeleton.vue';
import ScButton from '../components/design-system/ScButton.vue';
import ScCard from '../components/design-system/ScCard.vue';
import { contractContentLayoutMode, resolveContentLayoutMode } from '../components/design-system/pageWidth';
import { type NativeFormLayoutNode } from '../components/template/NativeFormTreeRenderer.vue';
import PageFooterTemplate from '../components/template/PageFooter.vue';
import NativeCollaborationPanel, {
  type NativeCollaborationPanelListeners,
  type NativeCollaborationPanelProps,
} from './contractForm/NativeCollaborationPanel.vue';
import ContractFormDriverHost from './contractForm/ContractFormDriverHost.vue';
import { composeCanonicalFormFloorplan } from '../app/presentation/canonicalFormFloorplan';
import {
  collectCanonicalFormActions,
  resolveCanonicalFormActionExecution,
  validateCanonicalFormActionExecutors,
} from './contractForm/canonicalFormActionExecutor';
import { shouldShowNativeCollaborationPanel } from './contractForm/collaborationPresentation';
import { resolveContractFormExitPresentation } from './contractForm/contractFormExitPresentation';
import {
  closedRelationCreateDialogState,
  settleRelationCreateDialog,
  type RelationCreateDialogState,
  type RelationCreatedDialogResult,
} from './contractForm/relationCreateDialogRuntime';
import ContractFormActionBlocks from './contractForm/ContractFormActionBlocks.vue';
import ContractFormProductHeader from './contractForm/ContractFormProductHeader.vue';
import { resolveCanonicalHeaderActionPresentation } from './contractForm/contractFormHeaderCanonicalActions';
import { resolveContractFormMetaLine } from './contractForm/contractFormMetaLine';
import type { FormSectionFieldActionPayload, FormSectionFieldSchema, FormSectionFieldChange } from '../components/template/formSection.types';
import type { RelationFieldAdapter } from '../components/template/relationField.types';
import { createFormSectionFieldSchemaBuilder } from '../components/template/formSection.adapter';
import { resolveInputPlaceholder, resolveSelectPlaceholder } from '../components/template/placeholder.mapper';
import { mapDescriptorSelectionOptions, mapRelationOptions } from '../components/template/option.mapper';
import { dispatchTemplateFieldChange } from '../components/template/fieldChange.dispatcher';
import { isHudEnabled } from '../config/debug';
import { config } from '../config';
import { intentRequest } from '../api/intents';
import { ApiError } from '../api/client';
import { contractGapError } from '../app/contract/contractGap';
import { resolveFormPersistenceAuthorityError } from './contractForm/formPersistenceAuthority';
import { currentContextEpoch, onContextEpochChange } from '../app/contextEpoch';
import { routeContextNavigationPending } from '../app/routeContextNavigation';
import type { ChatterTimelineEntry } from '../api/chatter';
import { executeButton } from '../api/executeButton';
import type { OnchangeLinePatch, OnchangeWarning } from '../api/onchange';
import type { FieldDescriptor } from '@sc/schema';
import { resolveContractV2ModifierValues } from '../app/contracts/v2/store';
import { bindNativeRowParentContext } from '../app/nativeModifierContext';
import { useSessionStore } from '../stores/session';
import { ErrorCodes } from '../app/error_codes';
import {
  detectObjectMethodFromActionKey,
  normalizeActionKind,
  parseMaybeJsonRecord,
  toPositiveInt,
} from '../app/contractRuntime';
import { resolveActionIdFromContext } from '../app/actionContext';
import { findActionMeta, findActionMetaByMenu, findMenuNode } from '../app/menu';
import { pickContractNavQuery, pickCurrentPageContractNavQuery } from '../app/navigationContext';
import { readWorkspaceContext } from '../app/workspaceContext';
import { buildRuntimeFieldStates } from '../app/modifierEngine';
import { resolveSceneValidationSuggestedAction } from '../app/sceneValidationRecoveryStrategy';
import { normalizeSceneActionProtocol } from '../app/sceneActionProtocol';
import { executeProjectionRefresh } from '../app/projectionRefreshRuntime';
import {
  createContractFormRecord,
  defaultContractFormRecord,
  listContractFormRecords,
  readContractFormRecord,
  unlinkContractFormRecord,
  writeContractFormRecord,
} from '../app/runtime/contractFormDataRuntime';
import {
  collectContractV2ButtonStatusById,
  ContractV2DecodeError,
  createContractV2Store,
  decodeContractV2Snapshot,
  resolveContractV2ContainerTree,
  resolveContractV2Collaboration,
  resolveContractV2EffectiveFormCapabilities,
  resolveContractV2RecordActionStates,
  resolveContractV2PageAccessVerdict,
  resolveContractV2GlobalStatus,
  resolveContractV2MainData,
  resolveContractV2ActionRules,
  resolveContractV2FormFieldMap,
  resolveContractV2FormStructureSurfaces,
  resolveContractV2RuntimeContract,
  loadActionContractV2,
  loadModelContractV2,
  clearContractV2Cache,
  type ContractV2NormalizedStore,
} from '../app/contracts/v2';
import type { ContractV2ActionRule } from '../app/contracts/v2/types';
import { executeSceneMutation } from '../app/sceneMutationRuntime';
import {
  BUSINESS_CONFIG_ACTION_KEYS,
  BUSINESS_CONFIG_INTENTS,
  BUSINESS_CONFIG_MODES,
  BUSINESS_CONFIG_ROUTE_FLAGS,
  FORM_FIELD_CONFIG_INTENTS,
  isBusinessConfigMode,
  isBusinessConfigRuntimeModel,
} from '../app/businessConfigBoundaries';
import {
  buildActiveContractModeActions,
  buildContractFieldActionsFromRules,
  buildFormSettingsFieldActions as buildFormSettingsFieldActionsFromRules,
  contractActionConfirmationPrompt,
  contractActionRuleClientMode,
  contractActionRuleControl,
  contractActionRuleKey,
  normalizeActionSafety,
  normalizeActionLabel,
  normalizeRequiredParams,
  resolvePrimaryCreateFooterAction,
  resolveV2ButtonStatus,
} from './contractForm/actionContract';
import { resolveContractPageAccessPolicy } from './contractForm/accessPolicy';
import {
  fieldInputType,
  fieldType,
  normalizeRelationIds,
  sanitizeUiErrorMessage,
  toDateInputValue,
  toDatetimeInputValue,
} from './contractForm/fieldUtils';
import {
  buildFormConfigFieldLabelReplacementEntries,
  buildFormFieldConfigScope,
  buildCurrentFormGroupOptions,
  buildFormDesignerGroupNavigatorItems,
  buildFormDesignerSearchableFieldRows,
  buildLowCodeApplyBaseParams,
  buildLowCodePreviewQuery,
  buildLowCodeReturnQuery,
  buildLowCodeViewOrchestration as buildLowCodeViewOrchestrationFromDraft,
  changedFieldGroupFromDrafts,
  changedFieldVisibilityFromDrafts,
  collectLowCodeLayoutFromViewOrchestration,
  collectNativeFieldStructureGroups,
  effectiveFieldGroupTitleFromDrafts,
  extractLowCodeFormFieldDraftState,
  extractLowCodeLayoutDraftState,
  filterFormDesignerFieldRows,
  formConfigOperationStatusLabel,
  fieldGroupTitleMatches,
  formatFormConfigAuditSummary,
  formatFormConfigOperationSummary as formatFormConfigOperationSummaryText,
  formatFormConfigOperationTime,
  collectNativeLayoutGroupTitles,
  fieldStructureTitle,
  inferLowCodeLayoutColumns,
  isReadableFieldGroupTitle,
  isSuggestedInternalFormField,
  layoutHasReadableFieldGroups,
  lowCodeFormSpecFromViews,
  lowCodeLayoutFieldLabelFromNodes,
  lowCodeLayoutFromFormSpec,
  lowCodeScopedContractName,
  lowCodeViewsFromContractResponse,
  mergeLowCodeLayoutWithRuntimeGroupShells,
  normalizeConfigPageLabel,
  normalizeFieldGroupTitle,
  normalizeFormConfigAuditResult,
  normalizeLowCodeContractListRows,
  contractFieldSequenceFromOrder,
  readableFallbackFieldLabel,
  routeQueryText as readRouteQueryText,
  resolveFormDesignFieldLabel,
  resolveSelectedFormSettingsFieldGroupTitle,
  type LowCodeLayoutDraftRow,
} from './contractForm/formConfigHelpers';
import { useFormConfigOperationLog } from './contractForm/useFormConfigOperationLog';
import {
  isMissingRequiredValue,
    normalizeContractFieldValue,
  normalizeComparable,
  normalizeRouteDefault,
  resolveNavigationUrl as resolveNavigationUrlFromOrigin,
} from './contractForm/valueUtils';
import {
  buildOnchangeRequestPayload,
  normalizeOnchangeFieldPatch,
  normalizeOnchangeResponse,
} from './contractForm/onchangeNormalization';
import { fieldRequiresServerOnchange } from './contractForm/contractActionRules';
import { dictOrEmpty } from './contractForm/recordUtils';
import {
  collectFormDataFieldNames,
  collectNativeFormDesignFields,
  collectNativeVisibleFieldNames,
  collectNativeVisibleFieldOrder,
  collectNativeVisibleSectionTitles,
  countNativeNodesByType,
  evaluateNativeModifierValue as evaluateNativeModifierValueWithResolver,
  findNativeFieldNode as findNativeFieldNodeInTree,
  isNativeFieldLayoutNode,
  isStaticTruthyModifier,
  nativeModifierValue,
  nativeFieldSubview as nativeFieldSubviewFromTree,
  nativeFieldPresentation,
  nativeLayoutNodeType,
  nativeNodeFieldDescriptor as nativeNodeFieldDescriptorFromNode,
  nativeNodeWidget,
  nativeNodeWidgetSemantics,
  normalizeContractFieldSemantics,
  normalizeSemanticFieldGroups,
  isNativeActionVisible,
  resolveNativeButtonLabel as resolveNativeButtonLabelFromNode,
  resolveFieldSemanticMeta,
  resolveNativeFormRootColumns,
  semanticFieldNamesBySurfaceRole,
  buildLegacyLayoutNodes,
  applyReadonlyFieldValues,
  applyNativeFieldOrderPreview as applyNativeFieldOrderPreviewFromTree,
  normalizeContractV2ContainersForNativeForm as normalizeContractV2ContainersForNativeFormFromTree,
  shouldShowRequiredMark as shouldShowRequiredMarkFromNativeLayout,
  isNativeFieldVisible as isNativeFieldVisibleFromNativeLayout,
  isNativeLayoutNodeVisible as isNativeLayoutNodeVisibleFromNativeLayout,
  filterVisibleNativeLayoutNodes as filterVisibleNativeLayoutNodesFromTree,
  type FieldSemanticMeta,
  type NativeLayoutLikeNode,
  type SemanticFieldGroup,
} from './contractForm/nativeLayoutUtils';
import {
  formRuntimeCommandHintLabel,
  formRuntimeReasonLabel,
  formRuntimeRowStateLabel,
  one2manyCanCreateFromPolicies,
  one2manyCanInlineEditFromPolicies,
  one2manyCanUnlinkFromPolicies,
  one2manyColumnDisplayValue,
  one2manyColumnInputValue,
  one2manyColumnInputType,
  one2manyCreateLabelFromPolicies,
  one2manyColumnsFromSubview,
  one2manyDraftSummary,
  one2manyPrimaryColumnFromColumns,
  one2manyRemovalLabelsFromPolicies,
  one2manyRowLabelFromPrimary,
  one2manyRowStateLabel,
  selectOne2manySubview,
  one2manySubviewPolicies,
} from './contractForm/one2manyUtils';
import { useOne2manyRuntime } from './contractForm/useOne2manyRuntime';
import {
  dynamicRelationDomainFromDescriptor,
  relationEntry,
  dynamicDomainDependencyFields,
  hasAmbiguousRelationMatches,
  isBlockAllDomain,
  mergeRelationDomains,
  relationDomainFromDescriptor,
  relationCreateMode,
  relationInlineCreate,
  relationModel as relationModelFromDescriptor,
  relationOptionsFromRecords,
  relationOrder,
  relationReadFields,
  resolveRelationDomainDependencyValue,
  relationOptionsLimit,
  relationOptionsSearchLimit,
  relationSearchColumnsFromContract,
  relationSearchDialogContract,
  relationSearchLimit,
  relationSearchOrder,
  relationSearchReadFields,
  relationUiLabel,
  relationUiLabels,
  runtimeRelationDomainFromModifiers,
  resolveRelationQuickFillOption,
  singleContainingRelationOption,
} from './contractForm/relationDescriptor';
import { useRelationRuntime } from './contractForm/useRelationRuntime';
import {
  collectSceneValidationPrecheckErrors as collectSceneValidationPrecheckErrorsFromRules,
} from './contractForm/sceneValidation';
import {
  formUiLabelFromLabels,
  formUiLabelsFromFormView,
  renderProfileLabel,
  resolveSubmitButtonLabel,
  layoutContainsType,
} from './contractForm/uiLabels';
import { presentContractHeaderActions } from './contractForm/headerActionPresentation';
import { markCreateTiming } from '../app/performance/startupTiming';
import { buildContractFormPageIdentity } from '../app/pageIdentityAdapters';
import { resolveBusinessActivityTitle } from '../app/activityPageTitle';
import { usePageContract } from '../app/pageContract';
import { resolveRoutePageIdentity } from '../app/pageIdentityRoute';
import { usePublishedPageIdentity } from '../app/usePublishedPageIdentity';
import { findRouteAuthority } from '../app/routeAuthority';
import {
  activeChatterPlaceholder as activeChatterPlaceholderFromMode,
  activeChatterPostingLabel as activeChatterPostingLabelFromMode,
  activeChatterSubmitLabel as activeChatterSubmitLabelFromMode,
  nativeActivityFieldLabel,
  nativeAttachmentAcceptedTypes as nativeAttachmentAcceptedTypesFromContract,
  nativeAttachmentLabel,
  nativeAttachmentLabelsFromContract,
  nativeAttachmentMaxBytes as nativeAttachmentMaxBytesFromContract,
  nativeChatterActionsFromContract,
  nativeCollaborationUnavailableMessage as nativeCollaborationUnavailableMessageFromState,
  resolveNativeChatterContract,
  resolveNativeCollaborationEventsContract,
  resolveNativeCollaborationUserSearchIntent,
  resolveNativeTimelineContract,
  resolveDeclaredFormGovernance,
  isDispatchContextGovernance,
  resolveRuntimeCollaborationContract,
} from './contractForm/collaborationContract';
import {
  MANY2ONE_CREATE_OPTION,
  MANY2ONE_OPEN_RECORD_OPTION,
  MANY2ONE_SEARCH_MORE_OPTION,
  RECORD_CONTEXT_CHANGED_EVENT,
  ContractAccessPolicyError,
  type ContractAccessPolicy,
  type ContractAction,
  type FormRuntimeStateEvent,
  type LayoutNode,
  type RelationSearchRow,
} from './contractForm/types';
import { useIntakeAutosaveRuntime, type IntakeAutosaveNotice } from './contractForm/useIntakeAutosaveRuntime';
import {
  resolveIntakeAutosavePolicy,
  type IntakeAutosaveCandidate,
  type IntakeAutosaveIdentity,
} from './contractForm/intakeAutosave';
import { createStandardFormCompositionRuntime } from './contractForm/standardFormCompositionRuntime';
import { nativeActionEntryHeading } from './contractForm/nativeBusinessSection';
import { describeFormRecordActionDenials } from '../app/presentation/recordActionDenialPresentation';
import { resolveRecordDeleteDecision } from '../app/presentation/recordDeleteAction';
import { createStandardDetailCompositionRuntime } from './contractForm/standardDetailCompositionRuntime';
import { resolveStandardPageTypeFromStore, type StandardPageTypeDecision } from '../app/presentation/standardPageType';
import {
  applyIncomingFormFieldValue,
  snapshotOriginalFormValues,
  type FormRecordHydrationTarget,
  type projectFormReferenceDisplays,
} from './contractForm/recordHydration';
import { matchesRecordWriteScope, resolveRecordWritePolicy, type RecordWriteBaseline } from './contractForm/recordWriteProtocol';
import {
  useNativeAttachmentRuntime,
  refreshNativeAttachmentRecord,
  type NativeAttachmentViewerLike,
} from './contractForm/useNativeAttachmentRuntime';
import { useNativeChatterRuntime } from './contractForm/useNativeChatterRuntime';
import { attachmentUploadOwnsParentLink, createNativeAttachmentUpload, nativeFormAttachmentUpload } from './contractForm/nativeAttachmentUpload';
import { createNativeAttachmentDelete } from './contractForm/nativeAttachmentDelete';
import { attachmentParentScope, createNativeAttachmentVersions } from './contractForm/nativeAttachmentVersion';
import { canDeleteCollaborationAttachment } from './contractForm/professionalCollaborationModel';
import { useFieldOrderDragRuntime } from './contractForm/useFieldOrderDragRuntime';
import { useLowCodeFieldCreateRuntime } from './contractForm/useLowCodeFieldCreateRuntime';
import { useFormSettingsLayoutRuntime } from './contractForm/useFormSettingsLayoutRuntime';
import { useFormSettingsGroupRuntime } from './contractForm/useFormSettingsGroupRuntime';
import { useFieldOrderMutationRuntime } from './contractForm/useFieldOrderMutationRuntime';
import { useFieldVisibilityDraftRuntime } from './contractForm/useFieldVisibilityDraftRuntime';
import { useInlineFieldPolicyRuntime } from './contractForm/useInlineFieldPolicyRuntime';
import { useContractModeActionRuntime } from './contractForm/useContractModeActionRuntime';
import { provideActionExecutionIdentity } from './contractForm/actionInteractionState';
import { createRecordFieldActions, recordFieldActions } from '../app/contract/recordFieldActions';
import { relationActionOrigin, workItemActionOrigin } from './contractForm/relationActionOrigin';
import { useActionResponseNavigation } from './contractForm/useActionResponseNavigation';
import { usePrimaryFormActionRuntime } from './contractForm/usePrimaryFormActionRuntime';
import { submissionRequirementErrors } from './contractForm/submissionRequirements';
import { previewContractReport } from '../utils/filePreview';
import { useFormActionRuntime } from './contractForm/useFormActionRuntime';
import { useFormConfigSaveRuntime } from './contractForm/useFormConfigSaveRuntime';
import { applyFormRuntimeStatusEvent } from './contractForm/runtimeStateApplier';
import { useContractDebugExportRuntime } from './contractForm/useContractDebugExportRuntime';
import { useRecordContextChangeRuntime } from './contractForm/useRecordContextChangeRuntime';
import { selectAuthoritativeBusinessActionRows } from './contractForm/authoritativeBusinessActionRows';
import { isFormPageRouteOwner, useFormPageLifecycleRuntime } from './contractForm/useFormPageLifecycleRuntime';
import { useFormAuxiliaryWatchersRuntime } from './contractForm/useFormAuxiliaryWatchersRuntime';
import { useUnsavedFormGuard } from './contractForm/useUnsavedFormGuard';
import { buildContractFormActions } from './contractForm/contractActionPresentation';
import { focusProductFormValidationError } from './contractForm/formValidationFocus';
import { groupContractHeaderActions, resolvePrimaryBusinessActionState } from './contractForm/contractHeaderActionPresentation';
import { resolveFormActionPlaceholderGate } from './contractForm/formActionPlaceholderGate';
import { resolveContractFormFieldLabels } from './contractForm/formFieldLabels';
import { buildSaveRecordPayload, validateBeforeSaveRecord } from './contractForm/saveRecordHelpers';
import {
  createRecordFormReturnHandler,
  resolveRelationCreateDialogCancelMessage,
  useCreatedRecordNavigationRuntime,
} from './contractForm/useCreatedRecordNavigationRuntime';
import { useRecordCollaborationPresentation } from './contractForm/useRecordCollaborationPresentation';
import { useRecordContractSemantics } from './contractForm/useRecordContractSemantics';
import { useRecordFormLayout } from './contractForm/useRecordFormLayout';
import { useRecordFormFieldSchemas } from './contractForm/useRecordFormFieldSchemas';
import { createRelationQuickCreateRuntime, resolveRelationQuickCreate } from './contractForm/relationQuickCreate';
import { useRecordFormState } from './contractForm/useRecordFormState';
import { useDraftFeedbackEvaluation } from './contractForm/useDraftFeedbackEvaluation';
import {
  collectCanonicalFieldOccurrences, collectLayoutFieldOccurrences, createFormOccurrenceDecision,
} from './contractForm/fieldOccurrenceWritability';
import { useRecordFormProgress } from './contractForm/useRecordFormProgress';
import { useRecordFormDesigner } from './contractForm/useRecordFormDesigner';
import { useRecordRelationships } from './contractForm/useRecordRelationships';
import { useRecordPageLifecycle } from './contractForm/useRecordPageLifecycle';
import {
  resolveEffectiveContractRenderProfile,
  resolveRequestedContractRenderProfile,
} from './contractForm/contractRenderProfile';
import { useRecordActionPresentation } from './contractForm/useRecordActionPresentation';
import { useRecordFormActions } from './contractForm/useRecordFormActions';
import { resolveCanonicalFormRenderState, useContractFormComponentDriverRuntime } from './contractForm/useContractFormComponentDriverRuntime';
import { useFormNavigationActionsRuntime } from './contractForm/useFormNavigationActionsRuntime';
import { useContractV2ShadowDiagnostics } from './contractForm/useContractV2ShadowDiagnostics';
import { useContractFormPageState } from './contractForm/useContractFormPageState';
import { buildFormRequestContext } from './contractForm/formRequestContext';
import { formRouteInstanceOwnsRoute, normalizeFormRouteOwnerIdentity } from './contractForm/formRouteInstanceIdentity';
import {
  resolveContractFormRouteModel,
  resolveContractFormRouteRecordId,
} from './contractForm/contractFormRouteIdentity';
import { collectActionParams as collectActionParamsFromPlan } from './contractForm/actionExecutionPlan';
import {
  createRouteDefaultsFingerprint,
  formCreateContext as formCreateContextFromState,
  resolveCreateDefaults as resolveCreateDefaultsFromState,
} from './contractForm/createDefaults';
import {
  buildRouteContractContext,
  buildContractFormPolicyContext,
  resolveContractFormReadContext,
  resolveNativeStructureAuthority,
  resolveRuntimeRoleCode,
  type FormContractReadiness,
} from './contractForm/contractRuntimeVm';
import { useOwnedPageContractActivityKey, usePageContractBootstrap, useScenePageContractReader } from '../app/contracts/v2/pageEntry';
markCreateTiming('form_setup');
// Single-line controls cannot wrap in print. Keep only the visible display text
// for the duration of the native print dialog, including browser-initiated print.
const printHeading = ref<HTMLElement | null>(null);
const printControls = new Set<HTMLElement>();
function clearPrintValues() {
  for (const control of printControls) delete control.dataset.printValue;
  printControls.clear();
}
function preparePrintValues() {
  clearPrintValues();
  const form = printHeading.value?.closest('[data-printable-form]');
  const inputs = form?.querySelectorAll<HTMLInputElement>(
    '[data-workspace-primary-content] [data-semantic-primitive] input[type="text"]',
  );
  inputs?.forEach((input) => {
    const control = input.parentElement;
    if (!control || !input.value || !input.getClientRects().length
      || input.matches('[autocomplete~="current-password"], [autocomplete~="new-password"], [autocomplete~="one-time-code"]')
      || input.closest('[hidden], [aria-hidden="true"], [data-sensitive="true"]') || input.checkVisibility?.({ checkOpacity: true }) === false) return;
    const style = getComputedStyle(input);
    if (style.visibility !== 'visible' || style.opacity === '0'
      || (style.getPropertyValue('-webkit-text-security') || 'none') !== 'none') return;
    control.dataset.printValue = input.value;
    printControls.add(control);
  });
}
onMounted(() => {
  window.addEventListener('beforeprint', preparePrintValues);
  window.addEventListener('afterprint', clearPrintValues);
});
onScopeDispose(() => {
  if (typeof window === 'undefined') return;
  window.removeEventListener('beforeprint', preparePrintValues);
  window.removeEventListener('afterprint', clearPrintValues);
  clearPrintValues();
});

onMounted(() => markCreateTiming('form_mounted'));

const route = useRoute();
const approvalEntry = inject<ApprovalRef<ApprovalEntry | undefined>>('approvalEntry');
const refreshApprovalCount = inject<() => Promise<void>>('refreshApprovalCount');
const approvalLink = computed(() => approvalStepRoute(approvalEntry?.value, workItemActionOrigin(route.query)));
const router = useRouter();
const session = useSessionStore();
const pageContractBootstrap = usePageContractBootstrap();
const readScenePageContract = useScenePageContractReader();
const ownedActivityKey = useOwnedPageContractActivityKey(pageContractBootstrap, () => session.recordContext?.selected?.id);
const one2manyColumnDisplayValueForUser = (
  column: Parameters<typeof one2manyColumnDisplayValue>[0],
  value: unknown,
) => one2manyColumnDisplayValue(column, value, session.user?.tz || '');
const recordPageContract = usePageContract('record');
const pageSectionEnabled = recordPageContract.sectionEnabled;
const pageSectionTagIs = recordPageContract.sectionTagIs;
const pageSectionStyle = recordPageContract.sectionStyle;
const {
  actionResponseNavQuery,
  actionResponseRouteTarget,
  navigateActionResponseResult,
  navigateNotificationTarget,
} = useActionResponseNavigation({
  router,
  currentQuery: () => route.query,
  currentModel: () => String(route.params.model || v2ContractStore.value?.snapshot.pageInfo.model || ''),
  sceneKey: () => formSceneKey.value,
  notificationIdentity: () => JSON.stringify({ token: session.token, actor: session.user, context: session.recordContext }),
  showNotification: showNativeActionNotification,
});
const designerRouteQueryText = (key: string) => readRouteQueryText(route.query as Record<string, unknown>, key);
const {
  status, isComponentActive, instanceRouteIdentity, retainedRouteIdentity, renderErrorDefect, renderErrorMessage,
  recordMissing, errorMessage, loadError, validationErrors, validationFieldErrors, submissionFeedback, formConflict,
  showOne2manyErrors, busyKind, busyActionIdentity, activeContractMode, formSettingsActiveTab, contractModeFeedback,
  contract, contractMeta,
} = useContractFormPageState();
provideActionExecutionIdentity(busyActionIdentity);
const intentConfirmationRef = ref<InstanceType<typeof IntentConfirmationDialog> | null>(null);
const actionReasonDialogRef = ref<InstanceType<typeof ContractReasonDialog> | null>(null);
const initialFormLoading = computed(() => status.value === 'loading'
  && (!contract.value || retainedRouteIdentity.value !== formRouteIdentity()));
type PageStatusEvent = Extract<FormRuntimeStateEvent, { kind: 'status' }>;
const applyPageStatusEvent = (event: PageStatusEvent) => applyFormRuntimeStatusEvent({ status, errorMessage }, event);
const {
  copyContractJson,
  exportContractJson,
} = useContractDebugExportRuntime({
  actionId: () => actionId.value || 0,
  contract,
  contractMeta,
  modelName: () => model.value,
});
const {
  handleRecordContextChanged,
} = useRecordContextChangeRuntime({
  isActive: () => isComponentActive.value,
  reload: () => reload(),
});
const formContractStore = shallowRef<{
  loaded: ContractV2NormalizedStore | null;
  current: ContractV2NormalizedStore | null;
}>({ loaded: null, current: null });
const v2ContractStore = computed({
  get: () => formContractStore.value.current,
  set: (store: ContractV2NormalizedStore | null) => { formContractStore.value = { loaded: store, current: store }; },
});
const canonicalFormFields = computed(() => resolveContractV2FormFieldMap(v2ContractStore.value));
const v2ContractDecodeError = ref('');
const formSceneKey = computed(() => String(
  route.params.sceneKey
    || route.meta?.sceneKey
    || route.query.scene_key
    || route.query.scene
    || v2ContractStore.value?.snapshot.sceneEnvelope?.identity?.key
    || '',
).trim());
function formRouteIdentity() {
  const query = route.query as Record<string, unknown>;
  return [
    String(route.name || ''),
    model.value,
    String(recordId.value || ''),
    String(actionId.value || ''),
    String(menuId.value || ''),
    String(query.activity_page_id || ''),
    String(query.render_profile || ''),
    String(recordId.value ? '' : (query.view_id || query.viewId || '')),
    String(recordId.value ? '' : createRouteDefaultsFingerprint(query)),
  ].join('|');
}
function formRouteOwnerIdentity() {
  const query = route.query as Record<string, unknown>;
  return normalizeFormRouteOwnerIdentity({
    routeName: route.name,
    model: model.value,
    recordId: recordId.value ?? (route.name === 'page' ? 'new' : null),
    activityPageId: query.activity_page_id,
    actionId: query.action_id,
    menuId: query.menu_id,
    viewId: query.view_id || query.viewId,
    sceneKey: route.params.sceneKey || route.meta?.sceneKey || query.scene_key || query.scene,
  });
}
const {
  v2ShadowStoreReady, v2ShadowWidgetCount, v2ShadowActionCount, v2ShadowButtonStatusCount,
  v2ShadowFieldCodeCount, v2ShadowLegacyFieldOverlapCount, v2ShadowLegacyFieldMissingPreview,
  v2ShadowFormStructureContract, v2ShadowFormStructureSlotCount, v2ShadowLayoutSourceKind,
  v2ShadowGlobalSourceKind, v2ShadowSourceContextKind, v2ShadowStatusFieldCount,
  v2ShadowValueSourceKind, v2ShadowValueFieldCount, v2ShadowMainDataFieldCount,
  v2ShadowReadonlyValueCount,
} = useContractV2ShadowDiagnostics({
  store: v2ContractStore,
  legacyFields: () => canonicalFormFields.value,
  nativeLayoutCount: () => nativeFormLayoutNodes.value.length,
  layoutNodes: () => layoutNodes.value,
});
const originalValues = ref<Record<string, unknown>>({});
const recordWriteBaseline = shallowRef<RecordWriteBaseline | null>(null);
const formData = reactive<Record<string, unknown>>({});
const nativeRelationProjection = shallowRef<(values: Record<string, unknown>) => Record<string, unknown>>();
const resolvedModifierValues = computed(() => {
  const values = resolveContractV2ModifierValues(v2ContractStore.value, formData);
  return nativeRelationProjection.value ? nativeRelationProjection.value(values) : values;
});
const feedbackDependencyPresence = ref<Set<string>>(new Set());
let feedbackEvaluationRuntime: ReturnType<typeof useDraftFeedbackEvaluation> | undefined;
const ContractFormNativeCanvas = defineAsyncComponent(() => import('./contractForm/ContractFormNativeCanvas.vue'));
const ContractModeSupportPanel = defineAsyncComponent(() => import('./contractForm/ContractModeSupportPanel.vue'));
const DevContextPanel = defineAsyncComponent(() => import('../components/DevContextPanel.vue'));
const RelationSearchDialog = defineAsyncComponent(() => import('./contractForm/RelationSearchDialog.vue'));
const RelationCreateDialog = defineAsyncComponent(() => import('./contractForm/RelationCreateDialog.vue'));
const CurrentFormFieldSettingsPanel = defineAsyncComponent(() => import('./contractForm/CurrentFormFieldSettingsPanel.vue'));
const BoundFormSettingsPanel = defineAsyncComponent(() => import('./contractForm/BoundFormSettingsPanel.vue'));
const referenceDisplays = shallowRef<ReturnType<typeof projectFormReferenceDisplays>>();
const canonicalFormRenderState = computed(() => resolveCanonicalFormRenderState(
  v2ContractStore.value,
  v2ContractDecodeError.value,
  renderProfile.value,
  formData,
  validationFieldErrors.value,
  { model: model.value, recordId: recordId.value },
  feedbackEvaluationRuntime?.states.value,
  resolvedModifierValues.value,
  referenceDisplays.value,
));
const canonicalProductFloorplan = computed(() => canonicalFormRenderState.value.model
  ? composeCanonicalFormFloorplan(canonicalFormRenderState.value.model)
  : null);
const relationCreateDialog = reactive<RelationCreateDialogState>(closedRelationCreateDialogState());
let relationCreateFeedbackOwner: ActionFeedbackOwner | undefined;
function openRelationCreateDialog(dialog: Omit<RelationCreateDialogState, 'open'>) {
  relationCreateFeedbackOwner = actionFeedback.begin();
  Object.assign(relationCreateDialog, dialog, { open: true });
}
function settleActiveRelationCreateDialog(
  kind: 'created' | 'cancelled',
  onCreated?: () => void,
) {
  return settleRelationCreateDialog({
    dialog: relationCreateDialog,
    kind,
    restoreSearch: restoreRelationSearchDialog,
    closeSearch: closeRelationSearchDialog,
    onCreated,
  });
}
function cancelRelationCreateDialog() {
  relationCreateFeedbackOwner = undefined;
  settleActiveRelationCreateDialog('cancelled');
}
// Product routes have one rendering authority. Contract/driver failures stay in
// the canonical host and must never reactivate the legacy product pipeline.
const canonicalProductRendererActive = computed(() => !showCurrentFormFieldConfigScope.value);
const nativeLayoutVisibilityRevision = ref(0);
const recordReadRevision = ref(0);
const advancedExpanded = ref(false);
const {
  clearRelationRuntime, invalidateRelationRequests, captureRelationRequest, relationRuntimeGeneration,
  relationOptions,
  relationFieldDescriptors,
  relationKeywords,
  invalidatedRelationKeywords,
  clearedDynamicRelationFields,
  relationSearchDialog,
  relationKeyword,
  relationCandidateStatus, relationOptionsForField: relationOptionsForFieldFromRuntime,
  selectedRelationOptions: selectedRelationOptionsFromRuntime,
  scheduleRelationOptions,
  invalidateRelationCandidates,
  clearRelationFieldCandidates,
  closeRelationCandidatePanel,
  upsertRelationOption,
  mergeRelationOptions,
  closeRelationSearchDialog,
  restoreRelationSearchDialog,
  setRelationSearchKeyword,
  setRelationSearchSelection,
  selectRelationSearchGroup,
  selectRelationSearchRow,
  openRelationSearch: openRelationSearchFromRuntime,
  runRelationSearch: runRelationSearchFromRuntime,
  confirmRelationSearchSelection: confirmRelationSearchSelectionFromRuntime,
  selectRelationSearchOption: selectRelationSearchOptionFromRuntime,
  createRelationFromSearchDialog: createRelationFromSearchDialogFromRuntime,
  queryRelationOptions: queryRelationOptionsFromRuntime,
  fetchRelationOptions: fetchRelationOptionsFromRuntime,
} = useRelationRuntime();
const onchangeModifiersPatch = ref<Record<string, Record<string, unknown>>>({});
const onchangeWarnings = ref<OnchangeWarning[]>([]);
const dialogOnchangeWarning = computed(() => onchangeWarnings.value.find(item => item.type === 'dialog'));
const inlineOnchangeWarnings = computed(() => onchangeWarnings.value.filter(item => item.type !== 'dialog'));
function dismissOnchangeWarning(warning: OnchangeWarning) {
  onchangeWarnings.value = onchangeWarnings.value.filter(item => item !== warning);
}
const onchangeLinePatches = ref<OnchangeLinePatch[]>([]);
function resolveOnchangeViewId() {
  return resolveContractV2SourceContext(v2ContractStore.value).formViewId ?? route.query.view_id ?? route.query.viewId;
}
function one2manyParentDraftRequest() {
  return { model: model.value, res_id: recordId.value, view_id: resolveOnchangeViewId(),
    values: buildOnchangeRequestPayload({ fields: canonicalFormFields.value, formData,
      originalValues: originalValues.value, recordId: recordId.value, buildOne2manyValue: buildOne2manyCommandValue }) };
}
const {
  defaultsPending: one2manyDefaultsPending,
  childSettlementIssues: one2manySettlementIssues,
  settleChildChanges: settleOne2manyChanges,
  projectModifierValues: projectOne2manyModifierValues,
  rowsByField: one2manyRows,
  fieldRows: one2manyFieldRows,
  visibleRows: visibleOne2manyRows,
  removedRows: removedOne2manyRows,
  ensureRows: ensureOne2manyRows,
  clearRows: clearOne2manyRows,
  invalidatePendingRequests: invalidateOne2manyRequests,
  addRow: addOne2manyRow,
  setRowField: setOne2manyRowField,
  effectiveColumn: one2manyEffectiveColumn, visibleColumns: one2manyVisibleColumns,
  removeRow: removeOne2manyRow,
  restoreRow: restoreOne2manyRow,
  initRows: initOne2manyRows,
  prepareOnchangeRows: prepareOne2manyOnchange,
  mergeHydratedRecords: mergeHydratedOne2manyRecords,
  buildCommandValue: buildOne2manyCommandValue,
  collectValidation: collectOne2manyDraftValidation,
  rowHints: one2manyRowHints,
  applyLinePatches: applyOnchangeLinePatches,
} = useOne2manyRuntime({
  model: () => model.value,
  recordId: () => recordId.value,
  originalValues: () => originalValues.value,
  parentValues: (fieldName) => bindNativeRowParentContext(
    resolveContractV2ModifierValues(v2ContractStore.value, formData), (effectiveFieldDescriptor(fieldName) as Record<string, unknown> | undefined)?.context,
  ),
  loadDefaults: (fieldName, requestIsCurrent, createControlKey) => loadOne2manyCreateDefaults(
    fieldName, one2manyParentDraftRequest(), requestIsCurrent, createControlKey,
  ),
  loadRowChange: (fieldName, row, requestIsCurrent) => loadOne2manyRowChange(fieldName, row, one2manyParentDraftRequest(), requestIsCurrent),
  markDirty: (fieldName) => dirtyFieldSet.add(fieldName),
  captureRequest: captureRelationRequest,
  isActive: () => onchangeSurfaceIdentity() !== null,
  surfaceIdentity: formActionSurfaceIdentity,
  canCreate: (name) => one2manyCanCreate(name),
  canEdit: (name) => one2manyCanInlineEdit(name),
  canRemove: (name) => one2manyCanUnlink(name),
  createDraftIdentity: (fieldName) => ({ request: one2manyParentDraftRequest(),
    context: resolveContractFormReadContext(v2ContractStore.value), fieldContext: (effectiveFieldDescriptor(fieldName) as Record<string, unknown> | undefined)?.context }),
  createScope: () => v2ContractStore.value,
  onCreateError: (error) => applyPageStatusEvent({ kind: 'status', transaction: 'runAction', status: 'error', errorMessage: error instanceof Error ? error.message : '明细默认值加载失败' }),
  onchangeLinePatches: () => onchangeLinePatches.value as Array<Record<string, unknown>>,
  resolveColumns: (fieldName) => one2manyColumns(fieldName),
  resolveDataColumns: (fieldName) => one2manyDataColumns(fieldName),
  resolvePrimaryColumn: (fieldName) => one2manyPrimaryColumn(fieldName),
  resolveRelationOptions: (fieldName) => relationOptionsForField(fieldName),
  markFieldChanged,
});
nativeRelationProjection.value = projectOne2manyModifierValues;
const changedFieldSet = new Set<string>();
const dirtyFieldSet = new Set<string>();
const pendingInlineCreateFields = ref<string[]>([]);
let onchangeTimer: ReturnType<typeof setTimeout> | null = null;
const applyingOnchangePatch = ref(false);
const attachmentScopeOptions = {
  readContext: () => resolveContractFormReadContext(v2ContractStore.value),
  surface: formActionSurfaceIdentity,
};
const attachmentVersions = createNativeAttachmentVersions();
watch(recordWriteBaseline, (baseline) => {
  const id = recordId.value;
  const scope = attachmentParentScope(attachmentScopeOptions);
  if (!id || !matchesRecordWriteScope(baseline, {
    model: model.value, recordId: id, contextEpoch: currentContextEpoch(), actorId: session.user?.id ?? null,
    context: scope.context,
  })) {
    attachmentVersions.invalidate();
    return;
  }
  const field = recordVersionPolicy()?.tokenField;
  if (field) attachmentVersions.observeRecord(scope, { model: baseline.model, res_id: id }, { token: baseline.token, field });
});
const uploadParentAttachment = createNativeAttachmentUpload({
  ...attachmentScopeOptions,
  versions: attachmentVersions,
  declaration: () => resolveContractV2SurfacePolicies(v2ContractStore.value).attachment_upload_parent_write,
  recordPolicy: recordVersionPolicy,
});
provide(nativeFormAttachmentUpload, {
  canUpload: () => nativeAttachmentUploadEnabled.value,
  ownsParentLink: (fieldName) => attachmentUploadOwnsParentLink(
    resolveContractV2SurfacePolicies(v2ContractStore.value).attachment_upload_parent_write,
    fieldName,
  ),
  upload: uploadParentAttachment,
});
const {
  activeMode: activeChatterMode,
  activeLabel: activeChatterLabel,
  draft: chatterDraft,
  activitySummary,
  activityDeadline,
  activityNote,
  userQuery: collaborationUserQuery,
  userOptions: collaborationUserOptions,
  usersLoading: collaborationUsersLoading,
  selectedMentionUserIds,
  selectedMentionUsers,
  userChoices: collaborationUserChoices,
  activityAssigneeId,
  posting: chatterPosting,
  loading: chatterLoading,
  error: chatterError, unavailable: chatterUnavailable,
  activeTimelineScope,
  timelineScopeCounts,
  timeline: chatterTimeline,
  timelineHasMore: chatterTimelineHasMore,
  activityUpdatingIds,
  messageDeletingIds,
  messageAttachmentFiles,
  replyTarget,
  clearForRecordLoad: clearNativeChatterForRecordLoad,
  closeComposer: closeNativeChatterComposer,
  loadTimeline: loadNativeChatterTimeline,
  loadMoreTimeline: loadMoreNativeChatterTimeline,
  selectTimelineScope,
  loadUsers: loadCollaborationUsers,
  selectMentionUser,
  removeMentionUser,
  selectMessageAttachment,
  removeMessageAttachment,
  openAction: openNativeChatterAction,
  openReply: replyNativeChatter,
  send: sendNativeChatter,
  updateActivity: updateNativeActivity,
  deleteMessage: deleteNativeMessage,
  followers,
  followerCount,
  isFollowing,
  canFollow,
  canUnfollow,
  followersLoading,
  followerError,
  updateFollower: updateNativeFollower,
} = useNativeChatterRuntime({
  uploadAttachment: uploadParentAttachment,
  model: () => model.value,
  recordId: () => recordId.value,
  activeChatterAction: () => activeChatterAction.value,
  followerContract: () => nativeFollowerContract.value,
  timelineContract: () => resolveNativeTimelineContract(resolveContractV2Collaboration(v2ContractStore.value)),
  attachmentPagingDeclaration: () => resolveContractV2SurfacePolicies(v2ContractStore.value).attachment_timeline_paging,
  attachmentReadContext: () => resolveContractFormReadContext(v2ContractStore.value),
  eventsContract: () => resolveNativeCollaborationEventsContract(resolveContractV2Collaboration(v2ContractStore.value)),
  canUploadMessageAttachment: () => nativeAttachmentUploadEnabled.value,
  attachmentContract: () => nativeAttachments.value,
  userSearchIntent: () => resolveNativeCollaborationUserSearchIntent(
    resolveContractV2Collaboration(v2ContractStore.value),
  ),
  active: () => isComponentActive.value && isFormPageRouteOwner(route.name),
  surfaceIdentity: formActionSurfaceIdentity,
  dismissConfirmation: (owner) => intentConfirmationRef.value?.cancel(owner),
});
const attachmentViewerRef = ref<NativeAttachmentViewerLike | null>(null);
const chatterTimelineLoading = chatterLoading;
const {
  uploading: attachmentUploading,
  deletingIds: attachmentDeletingIds,
  error: attachmentError,
  pendingAttachments: pendingNativeAttachments,
  clearError: clearNativeAttachmentError,
  clearPendingAttachments: clearPendingNativeAttachments,
  onAttachmentSelected: onNativeAttachmentSelected,
  removePendingAttachment: removePendingNativeAttachment,
  uploadPendingAttachments: uploadPendingNativeAttachments,
  openAttachment: openNativeAttachment,
  deleteAttachment: deleteNativeAttachment,
} = useNativeAttachmentRuntime({
  uploadAttachment: uploadParentAttachment,
  prepareDelete: createNativeAttachmentDelete({
    ...attachmentScopeOptions,
    versions: attachmentVersions,
    declaration: () => resolveContractV2SurfacePolicies(v2ContractStore.value).attachment_delete_parent_write,
  }),
  canDelete: (id) => chatterTimeline.value.some(entry => entry.attachment?.id === id && canDeleteCollaborationAttachment(entry)),
  refreshTimeline: (id, targetModel) => loadNativeChatterTimeline(id, targetModel),
  model: () => model.value,
  recordId: () => recordId.value,
  active: () => isComponentActive.value && isFormPageRouteOwner(route.name)
    && formRouteInstanceOwnsRoute(instanceRouteIdentity.value, formRouteOwnerIdentity()),
  surfaceIdentity: formActionSurfaceIdentity,
  dismissConfirmation: (owner) => intentConfirmationRef.value?.cancel(owner),
  maxBytes: () => nativeAttachmentMaxBytes.value,
  acceptedTypes: () => nativeAttachmentAcceptedTypes.value,
  canUpload: () => nativeAttachmentUploadEnabled.value,
  resolveLabel: (key, fallback) => resolveNativeAttachmentLabel(key, fallback),
  refreshRecord: (resId, targetModel, ownsOperation) => refreshNativeAttachmentRecord({
    ownsOperation,
    isDirty: () => hasChanges.value,
    refreshTimeline: () => loadNativeChatterTimeline(resId, targetModel),
    refreshForm: () => reload(),
    deferFormRefresh: () => {
      submissionFeedback.value = { kind: 'warn', message: '附件已更新，当前修改已保留。办理条件将在重新加载表单后更新。' };
    },
  }),
  viewerRef: attachmentViewerRef,
  onPendingUploadFailed: (message) => {
    validationErrors.value = [message];
    submissionFeedback.value = { kind: 'error', message };
    applyPageStatusEvent({ kind: 'status', transaction: 'primaryAction', status: 'error' });
  },
});
const nativeChatterAutoLoadKey = ref('');
async function confirmAndDeleteNativeAttachment(entry: ChatterTimelineEntry) {
  const attachmentName = String(entry.attachment?.name || entry.title || '当前附件').trim() || '当前附件';
  await deleteNativeAttachment(entry, (owner) => intentConfirmationRef.value?.confirm({
    actionLabel: '删除附件',
    message: `附件“${attachmentName}”删除后无法恢复，是否继续？`,
  }, owner) ?? Promise.resolve(false));
}
async function confirmAndDeleteNativeMessage(entry: ChatterTimelineEntry) {
  const author = String(entry.message?.author_name || entry.typeLabel || '当前用户').trim() || '当前用户';
  const body = String(entry.body || entry.title || '').trim();
  const summary = body.length > 36 ? `${body.slice(0, 36)}…` : body;
  await deleteNativeMessage(entry, (owner) => intentConfirmationRef.value?.confirm({
    actionLabel: '删除消息',
    message: `${author}发布的消息“${summary || '无正文'}”删除后无法恢复，是否继续？`,
  }, owner) ?? Promise.resolve(false));
}
async function confirmAndUpdateNativeActivity(entry: ChatterTimelineEntry, action: 'done' | 'cancel') {
  if (action === 'done') {
    await updateNativeActivity(entry, action);
    return;
  }
  const activityTitle = String(entry.title || entry.body || '当前计划').trim() || '当前计划';
  const assignee = String(entry.activity?.assignee_name || '').trim();
  const target = assignee ? `计划“${activityTitle}”（负责人：${assignee}）` : `计划“${activityTitle}”`;
  await updateNativeActivity(entry, action, (owner) => intentConfirmationRef.value?.confirm({
    actionLabel: '取消计划',
    message: `${target}取消后将从待办中移除，是否继续？`,
  }, owner) ?? Promise.resolve(false));
}
const recordDeleteBusy = ref(false);
const recordDeleteDecision = computed(() => resolveRecordDeleteDecision({
  store: v2ContractStore.value,
  hasRecord: Boolean(recordId.value),
  renderProfile: renderProfile.value,
  label: formUiLabel('record_delete'),
  busy: busy.value || recordDeleteBusy.value,
  isConfigurationPreview: isConfigurationPreview.value,
}));
const recordHeaderActions = computed(() => (
  recordDeleteDecision.value.action ? [recordDeleteDecision.value.action] : []
));
// The record delete runs through the intent the contract declares for the
// operation (`api.data.unlink`); the surface never writes the ORM directly.  A
// dry run lets the backend answer with the declared policy verdict before the
// real unlink, exactly as the collection batch delete does.
async function runRecordDeleteAction() {
  const action = recordDeleteDecision.value.action;
  if (!action || !action.enabled) return;
  const targetModel = String(model.value || '').trim();
  const targetId = Number(recordId.value) || 0;
  if (!targetModel || !targetId) return;
  const recordLabel = String(pageDisplayTitle.value || targetModel).trim() || targetModel;
  const confirmed = await intentConfirmationRef.value?.confirm({
    actionLabel: action.label,
    message: `“${recordLabel}”删除后无法恢复，是否继续？`,
  });
  if (confirmed !== true) return;
  recordDeleteBusy.value = true;
  try {
    const context = buildFormRequestContext(route.query as Record<string, unknown>);
    const idempotencyKey = `record.delete:${targetModel}:${targetId}:${Date.now()}`;
    await unlinkContractFormRecord({ model: targetModel, ids: [targetId], context, idempotencyKey, dryRun: true });
    await unlinkContractFormRecord({ model: targetModel, ids: [targetId], context, idempotencyKey });
    returnToPreviousPage();
  } catch (error) {
    const message = error instanceof Error && error.message
      ? error.message
      : '删除失败，请稍后重试。';
    submissionFeedback.value = { kind: 'error', message };
  } finally {
    recordDeleteBusy.value = false;
  }
}
const model = computed(() => resolveContractFormRouteModel({
  routeName: route.name,
  routeModel: route.params.model,
  queryModel: route.query.model,
  bootstrapModel: pageContractBootstrap?.value?.model,
  contractModel: v2ContractStore.value?.snapshot.pageInfo.model,
}));
const isManagedRelationCreateDialog = computed(() => Boolean(
  resolveRelationCreateDialogCancelMessage({
    query: route.query as Record<string, unknown>,
    relationModel: model.value,
  }),
) && window.parent !== window);
const formExitPresentation = computed(() => resolveContractFormExitPresentation(
  isManagedRelationCreateDialog.value,
));
const menuId = computed(() => route.name === 'page'
  ? pageContractBootstrap?.value?.menuId || 0
  : Number(route.query.menu_id || 0) || 0);
const actionId = computed(() => {
  if (route.name === 'page') return pageContractBootstrap?.value?.actionId || null;
  const isCreateRoute = !recordId.value;
  const menuAction = findActionMetaByMenu(session.menuTree, menuId.value);
  return resolveActionIdFromContext({
    routeQuery: {
      ...(route.query as Record<string, unknown>),
      ...(pageContractBootstrap?.value?.actionId
        ? { action_id: pageContractBootstrap.value.actionId }
        : {}),
    },
    menuActionId: menuAction?.action_id,
    menuActionModel: menuAction?.model,
    currentActionId: isCreateRoute ? session.currentAction?.action_id : null,
    currentActionModel: session.currentAction?.model,
    model: model.value,
  });
});
const currentMenuTitle = computed(() => {
  const node = findMenuNode(session.menuTree, menuId.value);
  return String(node?.label || node?.name || node?.title || '').trim();
});
const recordId = computed(() => resolveContractFormRouteRecordId({
  routeRecordId: route.params.id,
  queryRecordId: route.query.record_id,
  bootstrapRecordId: pageContractBootstrap?.value?.recordId,
}));
const recordIdDisplay = computed(() => (recordId.value ? String(recordId.value) : 'new'));
feedbackEvaluationRuntime = useDraftFeedbackEvaluation({
  store: v2ContractStore,
  model: () => model.value,
  recordId: () => recordId.value,
  formData,
  presence: feedbackDependencyPresence,
  contextIdentity: () => [
    String(session.user?.id || 0),
    String(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0),
  ].join('|'),
  context: () => buildFormRequestContext(route.query as Record<string, unknown>),
  active: () => isComponentActive.value && isFormPageRouteOwner(route.name),
});
const recordContentLayoutMode = computed(() => showCurrentFormFieldConfigScope.value ? 'data-grid' : resolveContentLayoutMode({ contractContentLayout: contractContentLayoutMode(contract.value), pageKind: recordId.value ? (['model-form', 'page'].includes(String(route.name || '')) ? 'edit' : 'detail') : 'create' }));
const showHud = computed(() => isHudEnabled(route));
const requestedSurface = computed<'user' | 'native' | 'hud'>(() => {
  const raw = String(route.query.surface || '').trim().toLowerCase();
  if (raw === 'native' || raw === 'hud' || raw === 'user') return raw;
  if (showHud.value) return 'hud';
  return 'user';
});
const requestedSourceMode = computed(() => (
  requestedSurface.value === 'native' ? 'native_parser' : 'governance_pipeline'
));
const busy = computed(() => busyKind.value !== null || one2manyDefaultsPending.value);
function validateSubmissionRequirements(action: ContractAction): boolean {
  const errors = submissionRequirementErrors(action, formData, pendingNativeAttachments.value.length);
  if (!errors.length) return true;
  validationErrors.value = errors;
  submissionFeedback.value = { kind: 'error', message: errors.join('；') };
  return false;
}
function formActionSurfaceIdentity() {
  return JSON.stringify([
    model.value, recordId.value, route.fullPath, formRouteOwnerIdentity(),
    session.token, session.user?.id, session.roleSurface?.role_code, session.recordContext?.company_id,
    session.recordContext?.selected?.id, session.recordContext?.operation_strategy, session.recordContext?.request_context,
  ]);
}
const actionFeedback = useNativeActionFeedback({
  identity: formActionSurfaceIdentity,
  active: () => isComponentActive.value && isFormPageRouteOwner(route.name),
  show: showNativeActionNotification,
});
provide(recordFieldActions, createRecordFieldActions({
  identity: () => isComponentActive.value && isFormPageRouteOwner(route.name) ? formActionSurfaceIdentity() : '',
  getContext: () => {
    const snapshot = v2ContractStore.value?.snapshot;
    if (!snapshot || !recordId.value || route.query.preview_token
      || !isComponentActive.value || !isFormPageRouteOwner(route.name)) return null;
    return {
      snapshot, recordId: recordId.value,
      context: resolveContractFormReadContext(v2ContractStore.value),
      meta: {
        action_id: snapshot.sceneEnvelope?.nativeTarget?.actionId || actionId.value || undefined,
        menu_id: snapshot.sceneEnvelope?.nativeTarget?.menuId || menuId.value || undefined,
        scene_key: snapshot.sceneEnvelope?.identity?.key || formSceneKey.value || undefined,
        relation_origin: relationActionOrigin(route.query),
        work_item_origin: workItemActionOrigin(route.query),
      },
    };
  },
  confirm: (prompt, token) => intentConfirmationRef.value?.confirm(prompt, token) ?? Promise.resolve(false),
  requestReason: (prompt, token) => actionReasonDialogRef.value?.request(prompt, token) ?? Promise.resolve(null),
  dismissConfirmation: (token) => intentConfirmationRef.value?.cancel(token),
  dismissReason: (token) => actionReasonDialogRef.value?.dismiss(token),
  refresh: (policy, ownsOperation) => applyProjectionRefreshPolicy(policy, ownsOperation),
}));
const collectContractActionParams = (action: ContractAction) => collectActionParamsFromPlan(
    action,
    (failure) => applyPageStatusEvent({
      kind: 'status',
      transaction: 'runAction',
      status: 'error',
      errorMessage: failure === 'unsupported_params' ? '当前动作包含未支持的必填参数'
        : failure === 'missing_contract' ? 'OPERATION_REASON_CONTRACT_MISSING' : '请填写操作原因',
    }),
    (presentation) => actionReasonDialogRef.value?.request(presentation) ?? Promise.resolve(null),
  );
const {
  runPrimaryFormAction,
} = usePrimaryFormActionRuntime({
  validateCreateFieldsBeforeConfirmation: owns => validateCreateFieldsBeforeConfirmation(owns),
  collectActionParams: collectContractActionParams,
  beginActionFeedback: actionFeedback.begin,
  validateSubmissionRequirements,
  currentQuery: () => route.query,
  navigateCreatedRecord: (createdId, refreshPolicy, recovery, feedback) => navigateCreatedRecord({
    createdId, refreshPolicy, recovery, feedback,
    createdLabel: String(formData.display_name || formData.name || '').trim(),
  }),
  actionId: () => actionId.value || 0,
  applyProjectionRefreshPolicy: (policy, ownsOperation) => applyProjectionRefreshPolicy(policy, ownsOperation),
  busyKind,
  busyActionIdentity,
  confirmActionSafety: (action) => confirmActionSafety(action),
  completeCreatedActivity: () => completeCreatedActivity(),
  errorMessage, ensureSavedBeforeRecordAction: () => ensureSavedBeforeRecordAction(),
  modelName: () => model.value,
  navigateActionResponseResult: (result, owner) => navigateActionResponseResult(result, owner),
  primaryCreateFooterAction: () => primaryCreateFooterAction.value,
  primarySubmitAction: () => primarySubmitAction.value,
  resolveSavedRecordAction: async (id, original) => {
    if (!original.backendIdentity) return null;
    const result = await readSavedRecordContract(id);
    if (!result || result.snapshot.pageInfo.model !== model.value || result.snapshot.pageInfo.viewType !== 'form') return null;
    const savedProfile = resolveContractV2GlobalStatus(result.store)?.effectiveRenderProfile;
    if (savedProfile !== 'edit' && savedProfile !== 'readonly') return null;
    const matches = buildContractFormActions({
      model: model.value,
      recordId: id,
      renderProfile: savedProfile,
      v2ButtonStatus: collectContractV2ButtonStatusById(result.store),
      v2ActionRuleList: resolveContractV2ActionRules(result.store) as unknown as Array<Record<string, unknown>>,
      values: resolveContractV2ModifierValues(result.store),
    }).filter((candidate) => candidate.backendIdentity === original.backendIdentity);
    return matches.length === 1 ? matches[0] : null;
  },
  recordId,
  reload: () => reload(),
  routeMenuId: () => menuId.value,
  sceneKey: () => formSceneKey.value,
  saveRecord: (refreshPolicy, options) => saveRecord(refreshPolicy, options),
  status,
  submissionFeedback,
  validationErrors,
});
const layoutRequest = ref<((input: Record<string, unknown>) => Promise<unknown>) | null>(null);
watch(() => route.fullPath, () => { layoutRequest.value = null; });
const {
  runAction,
} = useFormActionRuntime({
  executeRecordButton: async (input) => {
    const result = await executeButton(input);
    if (input.meta?.work_item_origin) void refreshApprovalCount?.();
    return result;
  },
  openDocumentLayout: call => { layoutRequest.value = call; },
  printCurrentForm: () => {
    if (status.value === 'ok' && !isConfigurationPreview.value && !showCurrentFormFieldConfigScope.value) window.print();
  },
  downloadReport: async (id, record, owns) => {
    if (hasChanges.value) throw new Error('请先保存更改，再下载报表');
    return previewContractReport(v2ContractStore.value?.snapshot, id, [record], owns);
  },
  beginActionFeedback: actionFeedback.begin,
  validateSubmissionRequirements,
  actionId: () => actionId.value || 0,
  applyClientMode: (mode, toggle) => applyClientMode(mode, toggle),
  applyProjectionRefreshPolicy: (policy, ownsOperation) => applyProjectionRefreshPolicy(policy, ownsOperation),
  busyKind,
  busyActionIdentity,
  collectActionParams: collectContractActionParams,
  confirmActionSafety: (action) => confirmActionSafety(action),
  currentQuery: () => route.query,
  ensureSavedBeforeRecordAction: () => ensureSavedBeforeRecordAction(),
  invalidateRecordContractCache: clearContractV2Cache,
  errorMessage,
  executeSceneMutation: (input) => executeSceneMutation(input),
  modelName: () => model.value,
  navigateActionResponseResult: (result, owner) => navigateActionResponseResult(result, owner),
  recordId: () => recordId.value,
  reload: () => reload(),
  resolveNavigationUrl: (url) => resolveNavigationUrl(url),
  routeMenuId: () => menuId.value,
  sceneKey: () => formSceneKey.value,
  router,
  saveRecord: (refreshPolicy) => saveRecord(refreshPolicy),
  status,
  submissionFeedback,
});
const {
  navigateCreatedRecord,
} = useCreatedRecordNavigationRuntime({
  applyProjectionRefreshPolicy: (policy, ownsOperation) => applyProjectionRefreshPolicy(policy, ownsOperation),
  currentQuery: () => route.query as Record<string, unknown>,
  sceneKey: () => String(formSceneKey.value || '').trim(),
  isQuickIntakeMode: () => isQuickIntakeMode.value,
  isStandardIntakeMode: () => isStandardIntakeMode.value,
  modelName: () => model.value,
  resolveWorkspaceContextQuery: () => readWorkspaceContext(route.query as Record<string, unknown>),
  returnToIntakeList: (createdId, navigate) => returnToIntakeList(createdId, navigate),
  navigateNotificationTarget: (target, result, owner) => navigateNotificationTarget(target, result, owner),
  router,
});
const {
  cancelIntake,
  returnToIntakeList,
} = useFormNavigationActionsRuntime({
  sceneKey: () => String(route.params.sceneKey || pageContractBootstrap?.value?.sceneKey || ''),
  currentQuery: () => route.query as Record<string, unknown>,
  isIntakeCreateMode: () => isIntakeCreateMode.value,
  resolveLandingPath: (fallback) => session.resolveLandingPath(fallback),
  resolveWorkspaceContextQuery: () => readWorkspaceContext(route.query as Record<string, unknown>),
  router,
});
function recordVersionPolicy() {
  return resolveRecordWritePolicy(v2ContractStore.value?.snapshot.runtimeContract.recordVersionPolicy);
}
const isConfigurationPreview = computed(() => Boolean(route.query.preview_token));
const configurationDesignerUrl = computed(() => {
  const query: LocationQueryRaw = pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, {
    config_mode: 'form_field_configuration',
    change_set_token: route.query.designer_token,
    config_host_menu_id: route.query.config_host_menu_id,
    return_to_business_config: route.query.return_to_business_config,
  });
  return router.resolve({ path: route.path, query }).href;
});
const requestedRenderProfile = computed<'create' | 'edit' | 'readonly'>(() => (
  resolveRequestedContractRenderProfile({
    routeName: route.name,
    recordId: recordId.value,
    requestedProfile: workItemActionOrigin(route.query) ? undefined : route.query.render_profile,
  })
));
const renderProfile = computed<'create' | 'edit' | 'readonly'>(() => {
  const globalStatus = resolveContractV2GlobalStatus(v2ContractStore.value);
  return resolveEffectiveContractRenderProfile({
    backendProfile: globalStatus?.effectiveRenderProfile,
    normalizedReady: Boolean(v2ContractStore.value),
    requestedProfile: requestedRenderProfile.value,
  });
});
/**
 * This page's own responsibility, read from the effective contract: the declared
 * `pageInfo.viewType`/`layoutType` plus the effective render profile. It is the
 * single classification the compositions below consume, so a page never decides
 * from a route name, a model name or a renderer preference what it is.
 */
const contractPageType = computed<StandardPageTypeDecision>(() => resolveStandardPageTypeFromStore(
  v2ContractStore.value,
  { renderProfile: renderProfile.value },
));
/**
 * Whether this page's standard form is served by the official composition, and
 * the collected result of its generic validation. Presentation scope only: the
 * adopted sections are asked one question before a write, and their answer joins
 * the same error store the rest of the save chain uses.
 */
const standardFormComposition = createStandardFormCompositionRuntime(() => contractPageType.value);
/** Official detail composition adoption for this page; presentation scope only. */
const standardDetailComposition = createStandardDetailCompositionRuntime(() => contractPageType.value);
/**
 * The page's record authority snapshot, taken from the contract's declared
 * record action states.  Delete therefore honours both the record capability and
 * the delete policy's declared state gate, so a business document the contract
 * declares non-deletable is never treated as deletable here.  Denied operations
 * keep the reason the contract published; an undeclared page stays denied.
 */
const recordActionStates = computed(() => resolveContractV2RecordActionStates(v2ContractStore.value));
const recordActionDenialMessages = computed(() =>
  describeFormRecordActionDenials(v2ContractStore.value, recordActionStates.value));

const submissionReadinessNotice = computed(() => readSubmissionReadinessNotice(contract.value));
const formAccessBlocked = computed(() => resolveContractV2PageAccessVerdict(v2ContractStore.value).blocked);
const declaredFormCapabilities = computed(() => resolveContractV2EffectiveFormCapabilities(v2ContractStore.value));
const rights = computed(() => {
  const denied = { read: false, write: false, create: false, unlink: false, duplicate: false };
  const authoritative = declaredFormCapabilities.value;
  if (formAccessBlocked.value || !authoritative) return denied;
  const unlinkState = recordActionStates.value.find((state) => state.operation === 'unlink');
  return {
    read: authoritative.read,
    write: authoritative.write,
    create: authoritative.create,
    unlink: unlinkState ? unlinkState.allowed : authoritative.unlink,
    duplicate: authoritative.duplicate,
  };
});
const showEditRecordAction = computed(() => Boolean(recordId.value)
  && renderProfile.value === 'readonly' && rights.value.write
  && !isConfigurationPreview.value && !workItemActionOrigin(route.query));

async function editRecord() {
  if (!showEditRecordAction.value || busy.value) return;
  await router.replace({
    path: route.path,
    query: pickCurrentPageContractNavQuery(route.query as Record<string, unknown>, { render_profile: 'edit' }),
  });
}

const saveActionRequired = computed(() => (
  !isConfigurationPreview.value
  && (renderProfile.value === 'create' || renderProfile.value === 'edit')
));
const declaredSaveAction = computed(() => v2ContractStore.value
  ? contractActions.value.find((candidate) => candidate.authorityActionId === 'form.save') ?? null
  : null);
const formContractAuthorityError = computed(() => {
  if (!v2ContractStore.value || formAccessBlocked.value) return null;
  if (!declaredFormCapabilities.value) {
    return contractGapError({
      kind: 'contract_defect',
      missing: 'statusContract.globalStatus.effectiveRecordCapabilities',
      requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_status',
    }, '页面有效操作能力未声明');
  }
  if (!saveActionRequired.value) return null;
  return resolveFormPersistenceAuthorityError(declaredSaveAction.value, recordId.value ? 'write' : 'create');
});
const contractSaveAction = computed(() => formAccessBlocked.value || formContractAuthorityError.value
  ? null : declaredSaveAction.value);
const canSave = computed(() => (
  saveActionRequired.value && Boolean(contractSaveAction.value?.enabled)
));
const { driverConfig: contractFormDriverConfig, changeDriver: changeContractFormDriver } = useContractFormComponentDriverRuntime({
  actionId: () => actionId.value || 0, model: () => model.value, renderMode: () => renderProfile.value,
  featureFlag: () => session.featureFlags.scene_component_drivers_v1, previewKit: () => typeof route.query.scene_ui_kit === 'string' ? route.query.scene_ui_kit : '', isActive: () => isComponentActive.value && isFormPageRouteOwner(route.name),
});
const isQuickIntakeMode = computed(() => {
  if (recordId.value) return false;
  return String(route.query.intake_mode || '').trim().toLowerCase() === 'quick';
});
const isStandardIntakeMode = computed(() => {
  if (recordId.value) return false;
  if (isQuickIntakeMode.value) return false;
  return String(route.query.intake_mode || '').trim().toLowerCase() === 'standard';
});
const isIntakeCreateMode = computed(() => isQuickIntakeMode.value || isStandardIntakeMode.value);
// A contract may declare what its create step actually means (for example a
// transient dispatch workspace records a handling context instead of keeping a
// draft). The declared label wins over the generic create-profile wording, and a
// declared dispatch context also owns no collaboration of its own.
const declaredFormGovernance = computed(() => resolveDeclaredFormGovernance(
  resolveContractV2RuntimeContract(v2ContractStore.value),
));
const dispatchContextCollaboration = computed(() => isDispatchContextGovernance(declaredFormGovernance.value));
const showNativeCollaborationPanel = computed(() => shouldShowNativeCollaborationPanel({
  hasChatterActions: nativeChatterActions.value.length > 0,
  hasAttachments: Boolean(nativeAttachments.value),
  isIntakeCreateMode: isIntakeCreateMode.value,
  collaborationSuppressed: dispatchContextCollaboration.value,
}));
// The declared surfaces are the authority for non-field page regions.  The
// value is `undefined` for a contract that cannot declare them, which is the
// only case that may fall back to the legacy runtime predicate.
const formStructureSurfaces = computed(() => resolveContractV2FormStructureSurfaces(v2ContractStore.value));
const intakeAutosavePolicy = computed(() => resolveIntakeAutosavePolicy(
  resolveContractV2RuntimeContract(v2ContractStore.value),
));
const intakeAutosaveIdentity = computed<IntakeAutosaveIdentity>(() => ({
  tenant: config.entryBasePath || config.tenant,
  user: Number(session.user?.id || 0) || '',
  company: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || '',
  menu: menuId.value || String(route.query.menu_id || ''),
  action: actionId.value || String(route.query.action_id || ''),
  form_view: Number(v2ContractStore.value?.snapshot.dataContract.dataMeta.sourceContext?.formViewId || 0)
    || String(route.query.view_id || route.query.viewId || ''),
  entry_scope: intakeAutosavePolicy.value?.scope || '',
  form_instance: instanceRouteIdentity.value || formRouteIdentity(),
}));
const intakeAutosavePaused = ref(true);
const intakeAutosaveNotice = ref<IntakeAutosaveNotice | null>(null);
const quickRequiredReady = computed(() => {
  if (!isQuickIntakeMode.value) return true;
  return intakeRequiredReadyCount.value >= intakeRequiredFields.value.length;
});
const standardCreateReady = computed(() => {
  if (!isStandardIntakeMode.value) return true;
  return intakeRequiredReadyCount.value >= intakeRequiredFields.value.length;
});
const {
  hasChanges, hasOne2manyDraftChanges, intakeRequiredFields, intakeRequiredReadyCount,
  intakeMissingRequiredLabels, intakeRequiredSummary, intakeMissingSummary,
} = useRecordFormProgress({
  pendingInlineCreateFields,
  layoutNodes: () => layoutNodes.value,
  canonicalFormFields, formData, originalValues, fieldType,
  one2manyFieldRows,
  isFieldWritable: (name) => isFieldWritable(name),
  isFieldVisible: (name) => isFieldVisible(name),
  isIntakeCreateMode,
  nativeStatusbar: () => nativeStatusbar.value,
  comparableFieldValue: (name, value) => comparableFieldValue(name, value),
});
const writableFieldCount = computed(() =>
  layoutNodes.value.filter((node) => node.kind === 'field' && !node.readonly).length,
);
const changedFieldCount = computed(() =>
  Object.keys(formData).filter((key) => isFieldWritable(key) && (pendingInlineCreateFields.value.includes(key) || comparableFieldValue(key, formData[key]) !== comparableFieldValue(key, originalValues.value[key]))).length
    + (hasOne2manyDraftChanges() ? 1 : 0),
);
const one2manyValidation = computed(() => collectOne2manyDraftValidation());
const currentActionMeta = computed(() => findActionMetaByMenu(session.menuTree, menuId.value, actionId.value || undefined));
const currentRouteAuthority = computed(() => findRouteAuthority(session.routeAuthority, { actionId: actionId.value, menuId: menuId.value, query: route.query as Record<string, unknown>,
  companyId: Number(session.recordContext?.company_id || session.recordContext?.selected?.company_id || 0) || null, selectedRecordId: Number(session.recordContext?.selected?.id || 0) || null }));
const actionEntryHeading = computed(() => nativeActionEntryHeading(canonicalFormRenderState.value.model?.zones.primary || []));
provide('native-action-entry-page-heading', actionEntryHeading);
const pageIdentityInput = computed(() => {
  const identity = buildContractFormPageIdentity({ action: currentActionMeta.value, authoritativeActionName: currentRouteAuthority.value?.action_name, breadcrumbs: resolveRoutePageIdentity(route, session.menuTree, session.pageContracts).breadcrumbs,
  declaredFormTitle: canonicalFormRenderState.value.model?.shell.title,
  contract: contract.value, formData, recordData: resolveContractV2MainData(v2ContractStore.value), isCreate: !recordId.value, isEdit: ['model-form', 'page'].includes(String(route.name || '')), menuName: currentMenuTitle.value, modelName: model.value,
  recordMissing: recordMissing.value, renderError: Boolean(renderErrorMessage.value), status: status.value });
  return actionEntryHeading.value
    ? { ...identity, kind: 'page' as const, actionName: actionEntryHeading.value, subtitle: identity.recordDisplayName || identity.subtitle }
    : identity;
});
function publishActivityPageTitle(title: string) {
  const activityTitle = recordId.value ? title : resolveBusinessActivityTitle({
    authorityName: currentRouteAuthority.value?.action_name,
    actionTitle: currentActionMeta.value?.name,
    menuTitle: currentMenuTitle.value,
    fallback: title,
  });
  session.updateActivityPageTitle(ownedActivityKey.value, activityTitle);
  session.settleActivityPage(ownedActivityKey.value);
}
const pageIdentity = usePublishedPageIdentity(pageIdentityInput, { routeKey: () => route.fullPath,
  active: () => isComponentActive.value && isFormPageRouteOwner(route.name)
    && (route.name !== 'page' || Boolean(ownedActivityKey.value)),
  onTitle: publishActivityPageTitle,
  immediate: true,
});
const canonicalShellTitle = computed(() => actionEntryHeading.value || canonicalFormRenderState.value.model?.shell.title || '');
const pageDisplayTitle = computed(() => canonicalShellTitle.value || pageIdentity.value.title);
const pageDisplaySubtitle = computed(() => {
  const recordTitle = pageIdentity.value.title;
  if (canonicalShellTitle.value && recordTitle && canonicalShellTitle.value !== recordTitle) return recordTitle;
  return pageIdentity.value.subtitle || '';
});
const suppressPageHeaderTitle = computed(() => false);
const currentRenderProfileLabel = computed(() => renderProfileLabel(renderProfile.value));
const intakeCreateButtonLabel = computed(() => {
  return busy.value && busyKind.value === 'save'
    ? formUiLabel('saving')
    : String(contractSaveAction.value?.label || '');
});
const submitButtonLabel = computed(() => resolveSubmitButtonLabel({
  busy: busy.value,
  busyKind: busyKind.value,
  footerActionLabel: primaryCreateFooterAction.value?.label || primarySubmitAction.value?.label || '',
  hasFooterAction: Boolean(primaryCreateFooterAction.value),
  hasPrimarySubmitAction: Boolean(primarySubmitAction.value),
  recordId: recordId.value,
  saveLabel: String(contractSaveAction.value?.label || ''),
  savingLabel: formUiLabel('saving'),
}));
const primaryBusinessActionState = computed(() => resolvePrimaryBusinessActionState({
  busy: busy.value, canSave: canSave.value,
  configurationMode: showCurrentFormFieldConfigScope.value, intakeMode: isIntakeCreateMode.value,
  hasChanges: hasChanges.value, hasRecord: Boolean(recordId.value),
  primaryCreateAction: primaryCreateFooterAction.value, primarySubmitAction: primarySubmitAction.value,
  quickSubmitDisabled: isQuickSubmitDisabled.value,
}));
const canonicalHeaderActions = computed(() => resolveCanonicalHeaderActionPresentation({ floorplan: canonicalProductFloorplan.value, actions: canonicalFormRenderState.value.model?.actionBar || [], renderProfile: renderProfile.value, rendererActive: canonicalProductRendererActive.value, dirty: hasChanges.value, busy: busy.value, busyKind: busyKind.value, busyActionIdentity: busyActionIdentity.value }));
const showPrimaryBusinessFormAction = computed(() => primaryBusinessActionState.value.show);
const showDraftSaveAction = computed(() => {
  if (!showPrimaryBusinessFormAction.value || !canSave.value || primaryCreateFooterAction.value) return false;
  if (!recordId.value) return true;
  return Boolean(primarySubmitAction.value) && hasChanges.value;
});
const draftSaveButtonLabel = computed(() => {
  if (busy.value && busyKind.value === 'save') return formUiLabel('saving');
  return String(contractSaveAction.value?.label || '');
});
const showDiscardAction = computed(() => !isIntakeCreateMode.value && Boolean(recordId.value) && hasChanges.value);
const groupedHeaderActions = computed(() => groupContractHeaderActions({
  actions: headerActions.value, intakeMode: isIntakeCreateMode.value, nativeTree: useNativeFormTree.value,
  configurationMode: showCurrentFormFieldConfigScope.value,
  isSubmitAction: isUnifiedSubmitAction,
}));
const headerBusinessActionPresentation = computed(() => presentContractHeaderActions({
  direct: groupedHeaderActions.value.direct, overflow: groupedHeaderActions.value.overflow,
  excludedKeys: new Set([
    contractSaveAction.value?.key,
    primaryCreateFooterAction.value?.key,
    primarySubmitAction.value?.key,
  ].filter((key): key is string => Boolean(key))),
}));
const headerBusinessDirectActions = computed(() => headerBusinessActionPresentation.value.direct);
const headerBusinessOverflowActions = computed(() => headerBusinessActionPresentation.value.overflow);
const headerConfigActionsVisible = computed(() => groupedHeaderActions.value.configuration);
const nativeCanvasFormLayoutNodes = computed<NativeFormLayoutNode[]>(() => {
  const primaryMethod = String(
    (!recordId.value ? primaryCreateFooterAction.value : primarySubmitAction.value)?.methodName || '',
  ).trim();
  const filterNodes = (nodes: NativeFormLayoutNode[]): NativeFormLayoutNode[] => nodes.flatMap((node) => {
    if (node.type === 'header' && !showCurrentFormFieldConfigScope.value) return [];
    const actionMethod = String(node.name || node.action?.name || '').trim();
    if (primaryMethod && node.type === 'button' && actionMethod === primaryMethod) return [];
    const children = Array.isArray(node.children) ? filterNodes(node.children) : node.children;
    if (node.type === 'header' && Array.isArray(children) && !children.length) return [];
    return [{ ...node, ...(Array.isArray(children) ? { children } : {}) }];
  });
  return filterNodes(nativeFormLayoutNodes.value);
});
const contractV2ActionRules = computed(() => resolveContractV2ActionRules(v2ContractStore.value) as unknown as Array<Record<string, unknown>>);
function contractFieldActions(field: FormSectionFieldSchema) {
  return buildContractFieldActionsFromRules({
    rules: contractV2ActionRules.value,
    fieldName: field.name,
    mode: activeContractMode.value,
    visibilityDraft: fieldVisibilityDraft,
    busy: busy.value,
  });
}
function formSettingsFieldActions(field: FormSectionFieldSchema) {
  const fieldKey = String(field.name || '').trim();
  const existingRow = activeContractModeFieldRows.value.find((row) => row.fieldKey === fieldKey);
  return buildFormSettingsFieldActionsFromRules({
    fieldName: fieldKey,
    existingActions: existingRow?.actions,
    visibilityDraft: fieldVisibilityDraft,
    busy: busy.value,
  });
}
const activeContractModeActions = computed(() => {
  return buildActiveContractModeActions({
    rules: contractV2ActionRules.value,
    mode: activeContractMode.value,
    excludedKeys: [BUSINESS_CONFIG_ACTION_KEYS.currentFormFieldOrderSave],
  });
});
const {
  fieldOrderDraft, fieldOrderPreviewActive, nativeFormDesignFieldKeys, nativeFormDesignFieldLabels, formConfigFieldLabelCache,
  fieldGroupBase, fieldGroupSavedBase, fieldGroupDraft, formLayoutColumnsBase, formLayoutColumnsDraft,
  formLayoutColumnsConfigured, groupVisibilityBase, groupVisibilityDraft, groupColumnsBase, groupColumnsDraft,
  fieldSizeBase, fieldSizeDraft, formLayoutDirty, groupLayoutDirtyKeys, fieldLayoutDirtyKeys,
  fieldMoveTargetDraft, draggingFieldKey, draggingFieldLabel, dropTargetFieldKey, dropTargetPlacement,
  onFieldOrderDragStart, onFieldOrderDragOver, onFieldOrderDragLeave, onFieldOrderDragEnd, onFieldOrderWindowDragOver,
  onFieldOrderWindowDragStop, resetFieldOrderDropTarget, selectedFormSettingsFieldKey, selectedFormSettingsFieldLabel, selectedFormSettingsFieldGroupTitleDraft,
  selectedFormSettingsFieldGroupTitleEdit, formDesignerFieldSearchText, selectedFormSettingsOrderTargetKey, selectedFormSettingsOrderPlacement, isContractFieldOrderEditable,
  showReturnToBusinessConfigAction, fieldVisibilityBase, fieldVisibilityDirty, fieldVisibilityDraft, fieldVisibilityDirtyKeys,
  formConfigAuditBusy, formConfigAuditResult, formConfigOperationLog, formConfigOperatorName, appendFormConfigOperation,
  markPendingFormConfigOperations, clearFormConfigOperationLog, onFormLayoutColumnsChange, onSelectedFormSettingsGroupVisibilityChange, onSelectedFormSettingsGroupColumnsChange,
  onSelectedFormSettingsFieldSizeChange, resetContractFieldOrder, onContractInlineGroupRename, moveFieldOrder, moveSelectedFormSettingsFieldToOrderTarget,
  onSelectedFormSettingsFieldGroupMoveChange, onFieldOrderDrop, onFieldOrderGroupDrop, hideSuggestedInternalFields, onFieldVisibilityDraftChange,
  onSelectedFormSettingsFieldVisibilityChange, onContractInlineFieldLabelChange, setInlineFieldPolicy, closeContractPromptAction, contractPromptFields,
  contractPromptRule, contractPromptValues, openContractModeAction, runContractRuleAction, setContractPromptValue,
  submitContractPromptAction, lowCodeFieldCreateDialog, openCentralCustomFieldCreate, onContractInlineFieldAddAfter, onContractInlineGroupAddField,
  closeInlineCustomFieldCreate, setFieldCreateLabel, setFieldCreateType, submitInlineCustomFieldCreate, lowCodeContractLoaded,
  lowCodeContractHydrating, lowCodePrecheckWarnings, lowCodeContractList, lowCodeSelectedContractName, lowCodeFormLayoutBase,
  lowCodeLayoutDraft, saveContractFieldOrder, contractModeBaseFieldRows, activeContractModeFieldRows, currentFormDesignFieldKeys,
  currentFormOrderedFieldKeys, selectedFormSettingsOrderTargetOptions, syncFieldOrderDraftWithDesignKeys, hasFieldOrderChanges, formVisibilityDraftFieldKeys,
  hasFieldVisibilityChanges, hasFieldGroupChanges, effectiveGroupVisible, effectiveGroupColumns, effectiveFieldSize,
  hasFormLayoutChanges, hasGroupLayoutChanges, hasFieldLayoutChanges, hasCurrentFormFieldDraftChanges, formConfigFieldLabelReplacementEntries,
  formatFormConfigOperationSummary, formDesignFieldLabel, rememberFormConfigFieldLabel, suggestedHiddenFieldRows, changedFieldVisibilityDraft,
  changedFieldGroupDraft, effectiveFieldGroupTitleForDraft, auditCurrentFormConfiguration, showCurrentFormFieldConfigScope, showLowCodeTechnicalDetails,
  currentFormConfigPageLabel, formFieldConfigScope, formConfigAuditSummary, selectedFormSettingsFieldRow, nativeFieldStructureGroups,
  currentFormDesignFieldCount, currentFormGroupOptions, formDesignerGroupNavigatorItems, formDesignerFieldSearchQuery, formDesignerSearchableFieldRows,
  formDesignerFilteredFieldRows, selectedFormSettingsFieldGroupTitle, selectedFormSettingsGroupVisible, selectedFormSettingsGroupColumns, selectedFormSettingsFieldSize,
  syncLayoutDraftFromFormSpec, syncFieldDraftFromFormSpec, applyRuntimeInferredFormColumns, hydrateLowCodeDraftFromContract, refreshLowCodeFormLayoutBase,
  loadLowCodeContractList, switchLowCodeContractByName, publishSelectedLowCodeContract, rollbackSelectedLowCodeContract, buildLowCodeViewOrchestration,
  lowCodeLayoutFieldLabel, effectiveLowCodeFieldLabel,
} = useRecordFormDesigner({
  BUSINESS_CONFIG_INTENTS, BUSINESS_CONFIG_MODES, BUSINESS_CONFIG_ROUTE_FLAGS,
  FORM_FIELD_CONFIG_INTENTS, actionId, activeContractMode,
  applyClientMode: (mode: string, toggle?: boolean) => applyClientMode(mode, toggle), applyPageStatusEvent, buildCurrentFormGroupOptions,
  buildFormConfigFieldLabelReplacementEntries, buildFormDesignerGroupNavigatorItems, buildFormDesignerSearchableFieldRows,
  buildFormFieldConfigScope, buildLowCodeViewOrchestrationFromDraft, busy,
  busyKind, changedFieldGroupFromDrafts, changedFieldVisibilityFromDrafts,
  collectLowCodeLayoutFromViewOrchestration, collectNativeFieldStructureGroups, collectNativeLayoutGroupTitles,
  contract, contractActionRuleClientMode, contractActionRuleControl,
  contractActionRuleKey, contractFieldLabel: (...args: [string]) => contractFieldLabel(...args), contractFieldSequence: (fieldKey: string, fallback?: number) => contractFieldSequence(fieldKey, fallback),
  contractModeFeedback, contractV2ActionRules,
  effectiveFieldGroupTitleFromDrafts, ensureFieldOrderDraftStartsFromCurrentLayout: (...args: []) => ensureFieldOrderDraftStartsFromCurrentLayout(...args), errorMessage,
  extractLowCodeFormFieldDraftState, extractLowCodeLayoutDraftState, filterFormDesignerFieldRows,
  formSettingsActiveTab, formatFormConfigAuditSummary, formatFormConfigOperationSummaryText,
  inferLowCodeLayoutColumns, intentRequest, isBusinessConfigRuntimeModel,
  isReadableFieldGroupTitle, isSuggestedInternalFormField, layoutHasReadableFieldGroups,
  lowCodeApplyBaseParams: () => lowCodeApplyBaseParams(), lowCodeFormSpecFromViews, lowCodeLayoutFieldLabelFromNodes,
  lowCodeLayoutFromFormSpec, lowCodeScopedContractName, lowCodeViewsFromContractResponse,
  mergeLowCodeLayoutWithRuntimeGroupShells, model, nativeFormLayoutNodes: computed(() => nativeFormLayoutNodes.value),
  normalizeConfigPageLabel, normalizeContractV2ContainersForNativeFormFromTree, normalizeFieldGroupTitle,
  normalizeFormConfigAuditResult, normalizeLowCodeContractListRows, pageDisplayTitle,
  parseMaybeJsonRecord, rawNativeFormLayoutNodes: computed(() => rawNativeFormLayoutNodes.value), readableFallbackFieldLabel,
  reload: (...args: []) => reload(...args), resolveContractV2ContainerTree, resolveFormDesignFieldLabel,
  resolveSelectedFormSettingsFieldGroupTitle, route,
  routeQueryText: designerRouteQueryText, runtimeNativeFormLayoutNodes: (...args: []) => runtimeNativeFormLayoutNodes(...args), session,
  showHud, status, useContractModeActionRuntime,
  useFieldOrderDragRuntime, useFieldOrderMutationRuntime, useFieldVisibilityDraftRuntime,
  useFormConfigOperationLog, useFormConfigSaveRuntime, useFormSettingsGroupRuntime,
  useFormSettingsLayoutRuntime, useInlineFieldPolicyRuntime, useLowCodeFieldCreateRuntime,
  v2ContractStore,
});
const isQuickSubmitDisabled = computed(() => {
  if (busy.value) return true;
  if (!canSave.value) return true;
  if (isQuickIntakeMode.value) return !quickRequiredReady.value;
  return Boolean(recordId.value) && !hasChanges.value;
});
const primaryFormActionDisabled = computed(() => primaryBusinessActionState.value.disabled);
const primaryFormActionHint = computed(() => {
  if (primarySubmitAction.value && !primarySubmitAction.value.enabled) return primarySubmitAction.value.hint;
  const saveLabel = String(contractSaveAction.value?.label || '').trim();
  return primarySubmitAction.value && recordId.value && hasChanges.value && saveLabel
    ? `请先${saveLabel}，再提交审批`
    : '';
});
const primaryBusinessFormAction = computed(() => (
  !recordId.value ? primaryCreateFooterAction.value : primarySubmitAction.value
));
const draftSaveDisabled = computed(() => {
  if (busy.value) return true;
  if (!canSave.value) return true;
  return Boolean(recordId.value) && !hasChanges.value;
});
const isStandardCreateDisabled = computed(() => {
  if (busy.value) return true;
  if (!canSave.value) return true;
  if (isStandardIntakeMode.value) return !standardCreateReady.value;
  return false;
});
const isIntakeCreateDisabled = computed(() => {
  if (!isIntakeCreateMode.value) return false;
  if (isQuickIntakeMode.value) return isQuickSubmitDisabled.value;
  return isStandardCreateDisabled.value;
});
async function applyRestoredIntakeAutosave(candidate: IntakeAutosaveCandidate) {
  const ownsRestore = recordFormStateRuntime.captureOnchangeSurface();
  if (!ownsRestore()) return;
  const target = {
    formData,
    relationOptions: relationOptions.value,
    relationKeywords,
    upsertRelationOption,
    initOne2manyRows,
  };
  for (const policyField of candidate.fields) {
    if (!Object.prototype.hasOwnProperty.call(candidate.values, policyField.name)) continue;
    const descriptor = canonicalFormFields.value[policyField.name];
    if (!descriptor || !isFieldWritable(policyField.name)) continue;
    applyIncomingFormFieldValue({
      fieldName: policyField.name,
      descriptor,
      incoming: candidate.values[policyField.name],
      target,
    });
    markFieldChanged(policyField.name);
  }
  await hydrateSelectedRelationOptions();
  if (!ownsRestore()) return;
  await runOnchangeRoundtrip();
  if (ownsRestore()) nativeLayoutVisibilityRevision.value += 1;
}

const intakeAutosaveRuntime = useIntakeAutosaveRuntime({
  policy: intakeAutosavePolicy,
  identity: intakeAutosaveIdentity,
  hasRecord: recordId,
  formData,
  isActive: isComponentActive,
  isDirty: hasChanges,
  paused: intakeAutosavePaused,
  isFieldWritable: (name) => isFieldWritable(name),
  applyRestoredValues: applyRestoredIntakeAutosave,
  onNotice: (notice) => { intakeAutosaveNotice.value = notice; },
});
const {
  coverageText: intakeAutosaveCoverageText,
  candidate: intakeAutosaveCandidate,
  capture: captureIntakeAutosave,
  inspect: restoreIntakeAutosave,
  restore: restoreIntakeAutosaveDraft,
  discard: discardIntakeAutosaveDraft,
  persist: persistIntakeAutosave,
  clear: clearIntakeAutosave,
} = intakeAutosaveRuntime;
const intakeAutosaveState = computed<'info' | 'success' | 'error'>(() => {
  if (intakeAutosaveCandidate.value) return 'info';
  if (intakeAutosaveNotice.value?.kind === 'success') return 'success';
  if (intakeAutosaveNotice.value?.kind === 'error' || intakeAutosaveNotice.value?.kind === 'warn') return 'error';
  return 'info';
});
const contractMetaLine = computed(() => resolveContractFormMetaLine({
  store: v2ContractStore.value, contractMeta: contractMeta.value, rights: rights.value, renderProfile: renderProfile.value,
}));

const showDebugActions = computed(() => renderProfile.value !== 'create');
const showDebugActionsVisible = computed(() => showHud.value && showDebugActions.value);
const runtimeRoleCode = computed(() => resolveRuntimeRoleCode(session.roleSurface));
const policyContext = computed(() => buildContractFormPolicyContext({
  profile: renderProfile.value, formData: formData as Record<string, unknown>,
  session, roleSurface: session.roleSurface,
}));
const contractAccessPolicy = computed<ContractAccessPolicy>(() => {
  // Page-level access is declared by the contract's statusContract.globalStatus;
  // the page only projects that fact and never invents its own verdict.
  return resolveContractPageAccessPolicy(v2ContractStore.value);
});
const nativeStructureAuthority = computed(() => resolveNativeStructureAuthority(v2ContractStore.value));
// Record-list queries stay on the record list, and action placeholders close
// only when their actions provably have another carrier (the native tree or
// the rendered header action row).  Structure authority alone never closes an
// action entry, so the unresolved keys stay reported.
const actionPlaceholderGate = computed(() => resolveFormActionPlaceholderGate({
  useNativeFormTree: useNativeFormTree.value,
  nativeStructureAuthority: nativeStructureAuthority.value,
  headerActionKeys: [
    ...groupedHeaderActions.value.direct.map((action) => action.key),
    ...groupedHeaderActions.value.overflow.map((action) => action.key),
    ...groupedHeaderActions.value.configuration.map((action) => action.key),
    primaryCreateFooterAction.value?.key,
    primarySubmitAction.value?.key,
  ],
  workflowTransitionActionKeys: [],
  bodyActionKeys: bodyActions.value.map((action) => action.key),
}));
function bindRelationQuickCreate(field: string, widgetId: string) {
  if (onchangeSurfaceIdentity() === null) return null;
  const descriptor = relationOccurrenceDescriptor(field, widgetId);
  if (!descriptor) return null;
  const entry = relationEntry(descriptor);
  const dependencies = [...dynamicDomainDependencyFields(descriptor), ...Object.values(entry?.defaultFromFields ?? {})];
  if (dependencies.some(name => typeof name === 'string'
    && comparableFieldValue(name, formData[name]) !== comparableFieldValue(name, originalValues.value[name]))) return null;
  return resolveRelationQuickCreate(v2ContractStore.value, {
    model: model.value, recordId: recordId.value, field, widgetId, target: relationModelFromDescriptor(descriptor),
  });
}
const executeRelationQuickCreate = createRelationQuickCreateRuntime({
  bind: bindRelationQuickCreate,
  readScope: () => resolveContractFormReadContext(v2ContractStore.value),
  capture: captureRelationRequest,
});
const {
  relationIds, selectedRelationOptions, many2oneValue, relationOptionsForField, hydrateSelectedRelationOptions,
  loadOne2manyCreateDefaults, loadOne2manyRowChange, one2manyRelationModel, one2manyRelationFieldDescriptor, nativeNodeFieldDescriptor, findNativeFieldNode, effectiveFieldDescriptor,
  nativeFieldSubview, one2manyColumns, one2manyDataColumns, one2manyPolicies, one2manyCanCreate, one2manyCanInlineEdit, one2manyCanUnlink, one2manyRowRecordId,
  one2manyCreateLabel, one2manyRemovalLabels, one2manyPrimaryColumn, one2manyRowLabel, one2manySummary, hydrateOne2manyRows,
  prepareVisibleOne2manyHydration, hydrateVisibleOne2manyRows, isOne2manyHydrating, one2manyRowErrors, one2manyCellError, one2manyColumnQueryScope, queryOne2manyColumnOptions, setRelationKeyword, relationModel,
  formUiLabels, formUiLabel, dynamicDomainFromDescriptor, resolveDynamicDomainDependencyValue, clearDynamicRelationDependents,
  relationDomain, runtimeRelationDomain, mergedRelationDomain, queryRelationOptions,
  onRelationDialogDocumentKeydown, openRelationSearchDialog, relationOccurrenceDescriptor, runRelationSearch,
  confirmRelationSearchSelection, selectRelationSearchOption, createRelationFromSearchDialog,
  ensureRelationFieldDescriptors, openRelationCreateForm, currentRelationRecordId, canOpenRelationRecord, canOpenRelationRecordForm, openRelationRecord, openRelationRecordForm,
  quickCreateRelation,
} = useRecordRelationships({
  captureRelationRequest, relationRuntimeGeneration, bindRelationQuickCreate, executeRelationQuickCreate,
  ApiError, actionId, clearedDynamicRelationFields,
  closeRelationSearchDialog, confirmRelationSearchSelectionFromRuntime, contract,
  contractFieldLabel: (...args: [string]) => contractFieldLabel(...args),
  dynamicDomainDependencyFields, dynamicRelationDomainFromDescriptor, ensureOne2manyRows,
  fetchRelationOptionsFromRuntime, fieldOccurrenceDecision: (field, widgetId) => fieldOccurrenceDecision(field, widgetId),
  fieldModifierMap: computed(() => fieldModifierMap.value),
  fieldType, findNativeFieldNodeInTree,
  formData, formUiLabelFromLabels, formUiLabelsFromFormView,
  invalidatedRelationKeywords,
  isWritableFieldVisible: (...args: [string]) => isWritableFieldVisible(...args),
  listContractFormRecords,
  menuId, mergeHydratedOne2manyRecords, mergeRelationDomains,
  mergeRelationOptions, model, nativeFieldSubviewFromTree,
  nativeFormLayoutNodes: computed(() => nativeFormLayoutNodes.value), nativeNodeFieldDescriptorFromNode, normalizeFieldValue: (...args: [string, unknown]) => normalizeFieldValue(...args),
  normalizeRelationIds,
  onchangeModifiersPatch, one2manyCanCreateFromPolicies, one2manyCanInlineEditFromPolicies, one2manyCanUnlinkFromPolicies, one2manyColumnsFromSubview,
  one2manyCreateLabelFromPolicies, one2manyDraftSummary, one2manyFieldRows,
  one2manyPrimaryColumnFromColumns, one2manyRemovalLabelsFromPolicies, one2manyRowLabelFromPrimary, one2manySubviewPolicies,
  one2manyValidation, openRelationSearchFromRuntime, pickContractNavQuery,
  createRelationFromSearchDialogFromRuntime,
  openRelationCreateDialog,
  queryRelationOptionsFromRuntime, rawNativeFormLayoutNodes: computed(() => rawNativeFormLayoutNodes.value), readContractFormRecord,
  recordId, relationCreateMode, relationDomainFromDescriptor,
  relationEntry, relationFieldDescriptors, relationInlineCreate,
  relationKeyword, relationKeywords, relationModelFromDescriptor,
  relationOptions, relationOptionsForFieldFromRuntime, relationOptionsFromRecords,
  relationOrder, relationReadFields, resolveRelationDomainDependencyValue, renderProfile,
  relationSearchColumnsFromContract, relationSearchDialog, relationSearchDialogContract,
  relationOptionsLimit, relationOptionsSearchLimit,
  relationSearchLimit, relationSearchOrder, relationSearchReadFields,
  relationUiLabel, relationUiLabels,
  route, router,
  runRelationSearchFromRuntime, runtimeRelationDomainFromModifiers, sanitizeUiErrorMessage,
  selectOne2manySubview, selectRelationSearchOptionFromRuntime, selectedRelationOptionsFromRuntime,
  setMany2oneOption, scheduleRelationOptions, invalidateRelationCandidates, clearRelationFieldCandidates, v2ContractStore, validationErrors,
});
async function completeRelationCreateDialog(result: RelationCreatedDialogResult) {
  const owner = relationCreateFeedbackOwner;
  relationCreateFeedbackOwner = undefined;
  const { occurrenceKey, ownsSelection } = relationCreateDialog;
  const canBackfill = (ownsSelection?.() ?? true)
    && (!occurrenceKey || fieldOccurrenceDecision(result.fieldName, occurrenceKey) === 'writable');
  const completed = settleActiveRelationCreateDialog('created', () => {
    if (canBackfill) setMany2oneOption(result.fieldName, { id: result.id, label: result.label }, occurrenceKey);
    else if (owner?.owns()) validationErrors.value = ['关联条件已变化，已创建的记录未自动填入。'];
  });
  if (completed && result.notification) await owner?.publishNotification(result.notification);
}
const {
  contractActions, headerActions, bodyActions, contractFieldLabels,
  contractFieldLabel, activeChatterAction, messageAction, activeActivityAction, nativeAttachmentMaxBytes, nativeAttachmentAcceptedTypes, nativeAttachmentUploadEnabled, nativeChatterActions, nativeAttachments, nativeFollowerContract,
  nativeCollaborationPanelProps, nativeCollaborationPanelListeners, resolveNativeAttachmentLabel, hasNativeChatterNode, nativeLayoutContainsType,
  contractActionFromNativeRow, resolveNativeActionState, isUnifiedSubmitMethod, isUnifiedSubmitAction,
  primarySubmitAction, primaryCreateFooterAction, runNativeLayoutAction, advancedFieldNames, contractVisibleFields,
  coreFieldNames, fieldSemanticMeta, focusFirstValidationError, focusValidationError, hasAdvancedFields,
  nonSceneValidationErrors, policyRequiredFields, reloadLatestRecord, sceneValidationPanel,
  sceneValidationRequiredFields, validationRequiredFields, baseNativeFormLayoutNodes, currentNativeFieldOrder, ensureFieldOrderDraftStartsFromCurrentLayout,
  evaluateNativeActionVisibility, evaluateNativeModifierValue, fieldModifierMap, formDataFieldNames, isFieldVisible,
  isNativeFieldVisible, isNativeLayoutNodeVisible, isWritableFieldVisible, nativeFormLayoutNodes,
  nativeFormRootColumns, nativeGroupCount, nativeNotebookPageCount, nativeStatusbar, nativeStatusbarNodeIdentity, nativeVisibleFieldNames,
  nativeVisibleSectionTitles, rawNativeFormLayoutNodes, resolveNativeButtonLabel, runtimeFieldStates, runtimeNativeFormLayoutNodes,
  runtimeState, setStatusbarValue, showNativeDefaultSectionTitle, useNativeFormTree, layoutNodes,
  nativeFieldSchemasForNodes, nativeRequiredEditableFieldNames, collectSceneValidationPrecheckErrors, onTemplateFieldChange, relationFieldAdapter,
} = useRecordActionPresentation({
  resolvedModifierValues: () => resolvedModifierValues.value, contractSaveAction,
  beginActionFeedback: actionFeedback.begin,
  ErrorCodes, actionId, activeChatterLabel,
  activeChatterMode, activityAssigneeId, activityDeadline,
  activityNote, activitySummary, activityUpdatingIds,
  addOne2manyRow, advancedExpanded, applyPageStatusEvent,
  attachmentError, attachmentUploading, attachmentDeletingIds,
  messageDeletingIds,
  buildContractFormActions, busy, busyKind, busyActionIdentity,
  canOpenRelationRecordForm, changedFieldGroupDraft, chatterDraft, replyTarget,
  chatterError, chatterPosting, chatterTimeline, chatterTimelineHasMore, chatterTimelineLoading, chatterUnavailable,
  activeTimelineScope, timelineScopeCounts, selectTimelineScope,
  followers, followerCount, isFollowing, canFollow, canUnfollow, followersLoading, followerError, updateNativeFollower,
  closeNativeChatterComposer, collaborationUserChoices, collaborationUserOptions,
  collaborationUserQuery, collaborationUsersLoading, collectContractV2ButtonStatusById,
  canQuickCreateRelation: (field: string, key: string | undefined) => Boolean(key && bindRelationQuickCreate(field, key)),
  collectSceneValidationPrecheckErrorsFromRules, commitMany2oneInline: (...args: Parameters<typeof commitMany2oneInline>) => commitMany2oneInline(...args),
  confirmActionSafety: (action: ContractAction) => confirmActionSafety(action), contract, detectObjectMethodFromActionKey,
  dispatchTemplateFieldChange, effectiveFieldSize, effectiveGroupVisible,
  ensureSavedBeforeRecordAction: () => ensureSavedBeforeRecordAction(), executeButton, fieldGroupBase,
  fieldGroupDraft, fieldInputType, fieldMoveTargetDraft,
  fieldOrderDraft, fieldOrderPreviewActive, fieldVisibilityDraft,
  relationCandidateStatus, closeRelationCandidatePanel, focusProductFormValidationError, formConflict,
  formData, formLayoutColumnsDraft, inputFieldValue,
  intentConfirmationRef, isContractFieldOrderEditable, isMissingRequiredValue,
  isIntakeCreateMode, isQuickIntakeMode,
  layoutContainsType, loadCollaborationUsers, loadMoreNativeChatterTimeline, lowCodeFormLayoutBase,
  many2oneValue, markFieldChanged, messageAttachmentFiles, model,
  nativeFormDesignFieldKeys, nativeFormDesignFieldLabels, nativeLayoutVisibilityRevision,
  navigateActionResponseResult, normalizeActionKind, normalizeActionSafety,
  normalizeRequiredParams,
  onNativeAttachmentSelected, onchangeModifiersPatch, one2manyCanCreate, one2manyCanInlineEdit, one2manyCanUnlink,
  one2manyRowRecordId, canOpenRelationRecord, openRelationRecord, effectiveFieldDescriptor,
  one2manyEffectiveColumn, one2manyVisibleColumns,
  one2manyColumnDisplayValue: one2manyColumnDisplayValueForUser, one2manyColumnInputValue, one2manyColumnInputType, one2manyColumns,
  one2manyCreateLabel, one2manyRemovalLabels, one2manyRowErrors, one2manyCellError, one2manyColumnQueryScope, queryOne2manyColumnOptions, one2manyRowHints,
  relationRuntimeGeneration: () => relationRuntimeGeneration.value,
  captureRelationRequest,
  saveNativeTags: () => saveRecord(undefined, { navigateAfterCreate: false }),
  ensureRelationFieldDescriptors,
  one2manyRowLabel, one2manyRowStateLabel, one2manySummary, isOne2manyHydrating,
  openNativeAttachment, deleteNativeAttachment: confirmAndDeleteNativeAttachment, deleteNativeMessage: confirmAndDeleteNativeMessage, openNativeChatterAction, replyNativeChatter, openRelationCreateForm,
  parseMaybeJsonRecord, pendingNativeAttachments, policyContext,
  queryMany2oneInline: (...args: Parameters<typeof queryMany2oneInline>) => queryMany2oneInline(...args), recordId, relationCreateMode,
  relationIds, relationInlineCreate, relationKeyword,
  relationEntry,
  relationOptionsForField, relationUiLabel, reload: (...args: Parameters<typeof reload>) => reload(...args),
  rememberFormConfigFieldLabel, removeMentionUser, removeOne2manyRow,
  removePendingNativeAttachment, removedOne2manyRows, renderProfile,
  resolveContractFormFieldLabels, resolveContractV2ActionRules, resolveContractV2RuntimeContract,
  resolveInputPlaceholder, resolvePrimaryCreateFooterAction,
  resolveSelectPlaceholder,
  restoreOne2manyRow, rights, route,
  runAction, runtimeRoleCode, removeMessageAttachment, selectMentionUser, selectMessageAttachment,
  selectedMentionUsers, selectedRelationOptions, sendNativeChatter,
  session, setBooleanField: (...args: Parameters<typeof setBooleanField>) => setBooleanField(...args), setMany2oneField: (...args: Parameters<typeof setMany2oneField>) => setMany2oneField(...args),
  setOne2manyRowField, quickCreateMany2manyTag: (...args: Parameters<typeof quickCreateMany2manyTag>) => quickCreateMany2manyTag(...args), setRelationIds: (...args: Parameters<typeof setRelationIds>) => setRelationIds(...args), setRelationKeyword,
  setRelationMultiField: (...args: Parameters<typeof setRelationMultiField>) => setRelationMultiField(...args), setSelectionField: (...args: Parameters<typeof setSelectionField>) => setSelectionField(...args), setTechnicalCompanionTextField: (...args: Parameters<typeof setTechnicalCompanionTextField>) => setTechnicalCompanionTextField(...args), setTextField: (...args: Parameters<typeof setTextField>) => setTextField(...args),
  showHud, showOne2manyErrors,
  toDateInputValue, toDatetimeInputValue, toPositiveInt,
  updateNativeActivity: confirmAndUpdateNativeActivity, useRecordCollaborationPresentation, useRecordContractSemantics,
  useRecordFormFieldSchemas, useRecordFormLayout, v2ContractStore,
  validationErrors, validationFieldErrors, visibleOne2manyRows,
});
// Cutover is allowed only when every executable canonical action has one exact
// adapter into the existing unified executor. Disabled actions remain visible
// with their server reason and do not require an execution adapter.
const canonicalActionExecutionError = computed(() => {
  const model = canonicalFormRenderState.value.model;
  if (!model) return '';
  const failure = validateCanonicalFormActionExecutors(collectCanonicalFormActions(model), contractActions.value);
  return failure ? `${failure.reasonCode}:${failure.actionId}:${failure.backendIdentity}` : '';
});
const canonicalFormDriverError = computed(() => (
  canonicalFormRenderState.value.error || canonicalActionExecutionError.value
));
async function runCanonicalFormAction(actionRef: ContractV2ActionRule) {
  const resolution = resolveCanonicalFormActionExecution(actionRef, contractActions.value);
  if (resolution.kind === 'error') {
    renderErrorDefect.value = null;
    renderErrorMessage.value = resolution.reasonCode;
    return;
  }
  if (resolution.kind === 'save') {
    await saveRecord();
    return;
  }
  const action = resolution.action;
  const primary = primaryBusinessFormAction.value;
  if (primary && String(primary.backendIdentity || '').trim() === String(action.backendIdentity || '').trim()) {
    await runPrimaryFormAction();
    return;
  }
  await runAction(action);
}
const contractReadiness = computed<FormContractReadiness>(() => {
  if (!v2ContractStore.value) {
    return { usable: false, issues: ['contract not loaded'], fieldCount: 0, layoutFieldCount: 0, visibleCandidateCount: 0 };
  }
  const fieldCount = Object.keys(canonicalFormFields.value).length;
  const layoutFieldCount = layoutNodes.value.filter((node) => node.kind === 'field').length;
  const viewType = v2ContractStore.value.snapshot.pageInfo.viewType;
  return {
    usable: viewType === 'form' && fieldCount > 0,
    issues: viewType === 'form' && fieldCount > 0 ? [] : ['canonical form contract is incomplete'],
    fieldCount,
    layoutFieldCount,
    visibleCandidateCount: layoutFieldCount,
  };
});
let recordFormStateRuntime: ReturnType<typeof useRecordFormState>;
function markFieldChanged(name: string) { recordFormStateRuntime.markFieldChanged(name); }
function setMany2oneOption(...args: Parameters<typeof recordFormStateRuntime.setMany2oneOption>) {
  recordFormStateRuntime.setMany2oneOption(...args);
}
function runOnchangeRoundtrip() { return recordFormStateRuntime.runOnchangeRoundtrip(); }
function inputFieldValue(name: string) { return recordFormStateRuntime.inputFieldValue(name); }
const canonicalFieldOccurrences = computed(() => collectCanonicalFieldOccurrences(canonicalFormRenderState.value.model));
const layoutFieldOccurrences = computed(() => collectLayoutFieldOccurrences(layoutNodes.value));
// Keyed edits are decided by the emitting occurrence alone, using the contract
// occurrences first and the rendered positions second. The name-only aggregate
// below stays for callers that have no occurrence identity (native companions,
// relation hooks that read a field as a whole).
const fieldOccurrenceSources = computed(() => ({
  canonical: canonicalFieldOccurrences.value,
  layout: layoutFieldOccurrences.value,
}));
const fieldOccurrenceDecision = createFormOccurrenceDecision(() => fieldOccurrenceSources.value);
function canonicalFieldWritable(name: string): boolean | undefined {
  const model = canonicalFormRenderState.value.model;
  if (!model) return undefined;
  const matches: Array<{ visible: boolean; readonly: boolean; disabled: boolean }> = [];
  function collect(nodes: typeof model.zones.primary) {
    nodes.forEach((node) => {
      node.fields.forEach((field) => {
        if (field.fieldCode === name) matches.push(field);
      });
      collect(node.children);
    });
  }
  collect([...model.zones.primary, ...model.zones.subordinate]);
  if (!matches.length) return undefined;
  // Visibility controls presentation, not whether an authoritative companion
  // field may accept a draft value from its visible public control (for
  // example the hidden end field of a native date range).  Dirty-field
  // collection remains explicit and backend ACL/model rules stay authoritative.
  return matches.some((field) => !field.readonly && !field.disabled);
}
const onchangeSurfaceIdentity = () => isComponentActive.value && !routeContextNavigationPending.value
  && Boolean(v2ContractStore.value) && isFormPageRouteOwner(route.name)
  && formRouteInstanceOwnsRoute(instanceRouteIdentity.value, formRouteOwnerIdentity())
  ? formActionSurfaceIdentity() : null;
recordFormStateRuntime = useRecordFormState({
  resolveOnchangeViewId,
  resolveOnchangeContext: () => {
    const store = v2ContractStore.value;
    const target = store?.snapshot.sceneEnvelope?.nativeTarget;
    return {
      ...resolveContractFormReadContext(store),
      ...(target?.actionId ? { active_action_id: target.actionId } : {}),
      ...(target?.menuId ? { active_menu_id: target.menuId } : {}),
    };
  },
  applyOnchangeWidgetStatus: (rows) => {
    const { loaded, current } = formContractStore.value;
    if (!current) return;
    const updates = rows.filter(({ widgetId }) => current.widgetsById.has(widgetId) && current.widgetStatusById.has(widgetId));
    if (!updates.length) return;
    const widgetStatusById = new Map(current.widgetStatusById);
    for (const row of updates) widgetStatusById.set(row.widgetId, { ...widgetStatusById.get(row.widgetId), ...row });
    const statusContract = {
      ...current.snapshot.statusContract,
      widgetStatus: Array.from(widgetStatusById.values()),
    };
    formContractStore.value = { loaded, current: { ...current, widgetStatusById, snapshot: { ...current.snapshot, statusContract } } };
  },
  resetOnchangeWidgetStatus: () => {
    const { loaded, current } = formContractStore.value;
    if (loaded !== current) formContractStore.value = { loaded, current: loaded };
  },
  onchangeSurfaceIdentity,
  childInteractionsPending: () => one2manyDefaultsPending.value,
  pendingInlineCreateFields,
  formFields: canonicalFormFields, model, recordId, formData, originalValues, relationKeywords,
  invalidatedRelationKeywords, clearedDynamicRelationFields, relationOptions,
  validationErrors, validationFieldErrors, onchangeModifiersPatch, onchangeWarnings, onchangeLinePatches, applyingOnchangePatch,
  captureRelationRequest,
  changedFieldSet, dirtyFieldSet, getOnchangeTimer: () => onchangeTimer,
  setOnchangeTimer: (timer) => { onchangeTimer = timer; }, contractV2ActionRules, layoutNodes,
  nativeStatusbar, route, clearDynamicRelationDependents,
  openRelationCreateForm, openRelationSearchDialog, openRelationRecordForm, relationOptionsForField,
  queryRelationOptions, setRelationKeyword, mergeRelationOptions,
  executeRelationQuickCreate, canQuickCreateRelation: (field, key) => Boolean(bindRelationQuickCreate(field, key)),
  relationKeyword, quickCreateRelation, relationUiLabel, relationModel, relationIds, upsertRelationOption,
  buildOne2manyCommandValue, one2manyFieldRows, initOne2manyRows, prepareOne2manyOnchange, applyOnchangeLinePatches,
  isWritableFieldVisible,
  canonicalFieldWritable,
  fieldOccurrenceDecision,
  feedbackPresence: feedbackDependencyPresence,
  onFeedbackDraftChanged: (name) => feedbackEvaluationRuntime?.onDraftChanged(name),
});
const {
  collectWritableValues, commitMany2oneInline, comparableFieldValue, isFieldWritable,
  normalizeFieldValue, queryMany2oneInline, quickCreateMany2manyTag, resetPendingInlineRelationCreates, resolvePendingInlineRelationCreates,
  setBooleanField, setMany2oneField, setRelationIds,
  setRelationMultiField, setSelectionField, setTechnicalCompanionTextField, setTextField,
} = recordFormStateRuntime;
watch([onchangeSurfaceIdentity, () => formContractStore.value.loaded], ([surface]) => {
  invalidateOne2manyRequests();
  recordFormStateRuntime.adoptOnchangeSurface(surface);
}, { immediate: true, flush: 'sync' });
watch(one2manyDefaultsPending, (pending) => {
  if (!pending) recordFormStateRuntime.queueOnchange();
});
const releaseOnchangeContext = onContextEpochChange(() => {
  invalidateOne2manyRequests();
  recordFormStateRuntime.resetOnchange();
});
onScopeDispose(() => {
  releaseOnchangeContext();
  invalidateOne2manyRequests();
  recordFormStateRuntime.adoptOnchangeSurface(null);
});
const {
  resolveNavigationUrl, viewOrchestrationHudSummary, hudEntries, loadContract, readSavedRecordContract,
  loadRecord, installingNativeDraft, applyRecordWriteProjection, markRecordWriteUnavailable, reload, ensureFormInitialReload, preloadFormAuxiliaryData,
} = useRecordPageLifecycle({
  submissionFeedback, referenceDisplays,
  clearRelationRuntime, invalidateOne2manyRequests,
  resetPendingInlineRelationCreates,
  ApiError, ContractAccessPolicyError, ContractV2DecodeError,
  ErrorCodes, actionId, advancedExpanded,
  applyIncomingFormFieldValue, applyPageStatusEvent,
  buildRouteContractContext, changedFieldCount,
  chatterLoading, clearNativeAttachmentError,
  clearNativeChatterForRecordLoad, clearOne2manyRows, clearPendingNativeAttachments,
  closeNativeChatterComposer, contract, contractAccessPolicy,
  contractActions, contractMeta,
  contractReadiness, coreFieldNames, createContractV2Store,
  decodeContractV2Snapshot, dirtyFieldSet, fieldType,
  formContractAuthorityError, formData, formDataFieldNames,
  formRouteIdentity, feedbackDependencyPresence, hydrateSelectedRelationOptions, prepareVisibleOne2manyHydration, hydrateVisibleOne2manyRows,
  initOne2manyRows, isComponentActive, layoutNodes,
  loadActionContractV2, loadError, loadModelContractV2,
  readScenePageContract,
  markFieldChanged,
  initializeOnchangeFromDefaults: recordFormStateRuntime.initializeOnchangeFromDefaults,
  applyCreateInitializationOnchange: recordFormStateRuntime.applyCreateInitializationOnchange,
  loadNativeChatterTimeline, menuId,
  model, nativeAttachments,
  nativeChatterActions, nativeChatterAutoLoadKey, nativeLayoutVisibilityRevision,
  resetOnchange: recordFormStateRuntime.resetOnchange, onchangeWarnings, onchangeLinePatches, originalValues,
  pickContractNavQuery, defaultContractFormRecord, readContractFormRecord, recordId,
  recordIdDisplay, recordMissing, recordReadRevision, recordVersionPolicy,
  recordWriteBaseline, relationKeywords, relationOptions,
  renderErrorDefect, renderErrorMessage, renderProfile: requestedRenderProfile, requestedSourceMode,
  requestedSurface, resolveCreateDefaultsFromState,
  resolveNavigationUrlFromOrigin,
  restoreIntakeAutosave, retainedRouteIdentity, rights,
  route, router, session,
  setStatusbarValue, showHud, showOne2manyErrors,
  snapshotOriginalFormValues, status, toPositiveInt,
  upsertRelationOption, v2ContractDecodeError, v2ContractStore,
  v2ShadowActionCount, v2ShadowButtonStatusCount, v2ShadowFieldCodeCount,
  v2ShadowGlobalSourceKind, v2ShadowLayoutSourceKind, v2ShadowLegacyFieldMissingPreview,
  v2ShadowLegacyFieldOverlapCount, v2ShadowMainDataFieldCount, v2ShadowReadonlyValueCount,
  v2ShadowSourceContextKind, v2ShadowStatusFieldCount, v2ShadowStoreReady,
  v2ShadowValueFieldCount, v2ShadowValueSourceKind, v2ShadowWidgetCount,
  validationErrors, validationFieldErrors, writableFieldCount,
});
const {
  discardChanges, confirmActionSafety, ensureSavedBeforeRecordAction, applyClientMode, applyRouteConfigMode,
  onContractFieldAction, onFormSettingsFieldSelect, selectFormDesignerGroup, selectFormDesignerField, onSelectedFormSettingsGroupTitleChange,
  onSelectedFormSettingsFieldLabelChange, contractInlineFieldOrderIndex, onContractInlineFieldOrderMove, onContractInlineFieldOrderDragStart, onContractInlineFieldOrderDragOver,
  onContractInlineFieldOrderDragLeave, onContractInlineFieldOrderDrop, onContractInlineFieldOrderGroupDrop, onContractInlineFieldOrderDragEnd, lowCodeApplyBaseParams,
  contractFieldSequence, fieldGroupTitleForDraft, routeQueryText, lowCodeReturnQuery, previewLowCodeConfiguredPage,
  previewCurrentFormConfiguration, returnToBusinessConfigDesigner, applyProjectionRefreshPolicy,
  completeCreatedActivity, saveRecord: saveRecordRuntime, validateCreateFieldsBeforeConfirmation,
} = useRecordFormActions({
  ApiError, BUSINESS_CONFIG_ACTION_KEYS, BUSINESS_CONFIG_MODES,
  BUSINESS_CONFIG_ROUTE_FLAGS, RECORD_CONTEXT_CHANGED_EVENT, actionId,
  activeContractMode, activeContractModeFieldRows, appendFormConfigOperation,
  buildLowCodeApplyBaseParams, buildLowCodePreviewQuery, buildLowCodeReturnQuery,
  buildSaveRecordPayload, busy, busyKind, busyActionIdentity,
  canSave, captureIntakeAutosave, clearIntakeAutosave, closeContractPromptAction,
  collectSceneValidationPrecheckErrors, collectWritableValues,
  comparableFieldValue, contract, contractSaveAction, contractActionConfirmationPrompt, contractActionRuleKey,
  contractFieldSequenceFromOrder, contractModeFeedback, contractV2ActionRules,
  createContractFormRecord, currentFormDesignFieldKeys, currentFormOrderedFieldKeys,
  dirtyFieldSet, draggingFieldLabel, effectiveFieldGroupTitleForDraft,
  ensureFormInitialReload, executeProjectionRefresh, fieldGroupTitleMatches,
  fieldOrderDraft, fieldVisibilityBase, fieldVisibilityDirtyKeys,
  fieldVisibilityDraft, focusFirstValidationError, formConfigAuditResult,
  formConflict, formCreateContextFromState, formData, formFields: canonicalFormFields,
  formDesignFieldLabel, formDesignerGroupNavigatorItems, formRouteIdentity, formRouteOwnerIdentity,
  formSettingsActiveTab, formUiLabel, handleRecordContextChanged,
  hasChanges, hasCurrentFormFieldDraftChanges, instanceRouteIdentity,
  intentConfirmationRef, isBusinessConfigMode, isBusinessConfigRuntimeModel,
  isComponentActive, isContractFieldOrderEditable, isFormPageRouteOwner,
  isStandardIntakeMode, isWritableFieldVisible,
  layoutNodes, model, moveFieldOrder,
  navigateCreatedRecord, normalizeFieldGroupTitle, normalizeFieldValue,
  onContractInlineGroupRename, onErrorCaptured, onFieldOrderDragEnd,
  onFieldOrderDragLeave, onFieldOrderDragOver, onFieldOrderDragStart,
  onFieldOrderDrop, onFieldOrderGroupDrop, onFieldOrderWindowDragOver,
  onFieldOrderWindowDragStop, onRelationDialogDocumentKeydown, one2manyValidation,
  originalValues, parseMaybeJsonRecord, policyContext,
  recordId, recordReadRevision, recordVersionPolicy, recordWriteBaseline,
  applyRecordWriteProjection, markRecordWriteUnavailable,
  reload, rememberFormConfigFieldLabel, renderErrorDefect, renderErrorMessage,
  resolvePendingInlineRelationCreates, retainedRouteIdentity,
  route, routeQueryText: designerRouteQueryText, router, runContractRuleAction,
  sanitizeUiErrorMessage, saveContractFieldOrder,
  snapshotOriginalFormValues,
  buildFormRequestContext, selectedFormSettingsFieldGroupTitle, selectedFormSettingsFieldGroupTitleDraft,
  selectedFormSettingsFieldGroupTitleEdit, selectedFormSettingsFieldKey, selectedFormSettingsFieldLabel,
  selectedFormSettingsFieldRow, session, setInlineFieldPolicy,
  showOne2manyErrors, status, submissionFeedback,
  uploadPendingNativeAttachments, useFormPageLifecycleRuntime, v2ContractStore,
  contractPageType: () => contractPageType.value,
  nativeRequiredEditableFieldNames,
  validateAdoptedFormSections: () => standardFormComposition.validateAdoptedFields(),
  validateBeforeSaveRecord, validationErrors, validationFieldErrors,
  hasPendingOnchange: recordFormStateRuntime.hasPendingOnchange, runOnchangeRoundtrip, pendingInlineCreateFields,
  one2manySettlementIssues, settleOne2manyChanges,
  writeContractFormRecord,
});
async function saveRecord(...args: Parameters<typeof saveRecordRuntime>) {
  feedbackEvaluationRuntime?.invalidate();
  try {
    return await saveRecordRuntime(...args);
  } finally {
    feedbackEvaluationRuntime?.reset();
  }
}
const unsavedFormGuard = useUnsavedFormGuard({ dirty: () => hasChanges.value, busy,
  consumeAuthorizedNavigation: () => session.consumeActivityPageNavigationAuthorization(),
  confirmLeave: async () => intentConfirmationRef.value?.confirm({
    actionLabel: '离开页面', message: '当前修改尚未保存。离开将放弃本次修改。',
    choices: { cancel: '继续编辑', confirm: '放弃修改并离开' } }) ?? false });
// Route/actor/context ownership changes invalidate candidates, selected labels,
// child hydration and dialog work before any queued response can publish.
watch(() => [formRouteIdentity(), session.user?.id, session.roleSurface?.role_code,
  JSON.stringify(session.recordContext), isComponentActive.value], () => {
    invalidateRelationRequests();
  }, { flush: 'sync' });
watch(
  () => {
    const key = ownedActivityKey.value;
    const active = isComponentActive.value;
    // The authoritative baseline lands as a batch. Publish the actual draft
    // state once it is ready, including restored edits.
    return [key, key && active && !installingNativeDraft.value ? hasChanges.value : undefined] as const;
  },
  ([key, dirty]) => {
    if (key && dirty !== undefined) session.updateActivityPageDirty(key, dirty);
  },
  { immediate: true, flush: 'sync' },
);
const returnToPreviousPage = createRecordFormReturnHandler({
  route, router, model: () => model.value,
  authorityRoute: () => currentRouteAuthority.value?.route,
  navigateAfterConfirm: unsavedFormGuard.navigateAfterConfirm,
});
useFormAuxiliaryWatchersRuntime({
  autosaveSource: intakeAutosaveRuntime.watchSource,
  chatterLoading: () => chatterLoading.value,
  collaborationReady: () => Boolean(nativeChatterActions.value.length || nativeAttachments.value),
  isActive: () => isComponentActive.value,
  isIntake: () => isIntakeCreateMode.value,
  loadNativeChatterTimeline: () => loadNativeChatterTimeline(), modelName: () => model.value,
  nativeChatterAutoLoadKey,
  persistIntakeAutosave: () => persistIntakeAutosave(), primaryReady: () => status.value === 'ok',
  recordId: () => recordId.value,
});
watch(() => route.query.config_mode, (mode) => applyRouteConfigMode(mode), { immediate: true });
const boundFormDesignerSnapshot = computed(() => {
  const snapshot = v2ContractStore.value?.snapshot;
  return snapshot?.formStructureContract?.structureAuthority === 'container_tree' ? snapshot : null;
});
</script><style scoped src="./contractForm/ContractFormPage.css"></style>
<style scoped>
.configuration-preview-banner { border: 2px solid var(--sc-app-info-border); }
</style>
<style>
.form-print-heading { display: none; }
@media print {
  /* Print only the active form subtree, retaining native field visibility. */
  body:has(#app [data-printable-form]) :not([data-printable-form], [data-printable-form] *, :has([data-printable-form])),
  #app [data-printable-form] > :not(.form-print-heading, [data-workspace-primary-content]),
  #app [data-printable-form] :is([data-canonical-action-bar], .form-section-nav-shell,
    [data-professional-collaboration-component="panel"], .submission-feedback, .sc-table-scroll-tools,
    [data-list-query-action-bar], th .sort-indicator, [data-sensitive="true"], input[type="password"], input[autocomplete~="current-password"], input[autocomplete~="new-password"],
    input[autocomplete~="one-time-code"], button:not([role="combobox"], [role="switch"], [role="tab"], th .column-sort-btn), [role="tab"][aria-selected="false"]) {
    display: none;
  }
  html:has([data-printable-form]), body:has(#app [data-printable-form]),
  body #app:has([data-printable-form]), #app :has([data-printable-form]), #app [data-printable-form], #app [data-printable-form] > [data-workspace-primary-content] {
    position: static;
    display: block;
    height: auto;
    max-height: none;
    width: auto;
    max-width: none;
    margin: 0;
    padding: 0;
    overflow: visible;
    box-shadow: none;
    background: white;
  }
  body:has(#app [data-printable-form]) { margin: 10mm; }
  #app [data-printable-form] .form-print-heading {
    display: flex;
    flex-wrap: wrap;
    overflow-wrap: anywhere;
    align-items: baseline;
    gap: 1em;
    border-bottom: 1pt solid currentColor;
    margin-bottom: 5mm;
    padding-bottom: 3mm;
  }
  .form-print-heading strong { font-size: 16pt; }
  #app [data-printable-form] :is(div, section, article, main, fieldset) {
    overflow: visible;
    max-height: none;
    min-width: 0;
    box-shadow: none;
    overflow-wrap: anywhere;
  }
  #app [data-printable-form] textarea { field-sizing: content; height: auto; }
  /* Grid fragmentation can place the next group over a multipage collection. */
  #app [data-printable-form] :is(.form-grid, .product-page-pattern, .sc-native-contract-page, .native-form-tree, .native-container, .template-form-section-grid):not([hidden]):has([data-detail-collection-content]) {
    display: block;
    height: auto;
  }
  #app [data-printable-form] .field:not(:has([data-detail-collection-content])) { break-inside: avoid; }
  #app [data-printable-form] :is(.sc-input, .sc-select, .sc-relation-field, div:has(> input[type="text"])) {
    padding: 0;
    border: 0;
    background: none;
  }
  #app [data-printable-form] :is(input, textarea)::placeholder { color: transparent; }
  #app [data-printable-form] :is([data-print-value] > input, [data-semantic-primitive] input ~ span:has(svg)) { display: none; }
  #app [data-printable-form] [data-print-value] {
    display: block;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    line-height: 1.2;
  }
  #app [data-printable-form] [data-print-value]::before { content: attr(data-print-value); }
  #app [data-printable-form] :is([data-table-content], [data-print-value], [data-semantic-primitive]:has(input), .o2m-cell-editor) {
    height: auto;
    min-height: 0;
  }
  #app [data-printable-form] table { width: 100%; max-width: 100%; min-width: 0; table-layout: fixed; }
  /* Discard screen-only inline column widths when fitting the printed sheet. */
  #app [data-printable-form] colgroup { display: none; }
  #app [data-printable-form] :is(td, th, tfoot) {
    position: static;
    width: auto;
    min-width: 0;
    height: auto;
    font-size: 8pt;
    padding: 2pt;
    white-space: normal;
    vertical-align: top;
    overflow-wrap: anywhere;
  }
  #app [data-printable-form] table :is(input, div, span) {
    font-size: 8pt;
    max-width: 100%;
    min-width: 0;
    white-space: normal;
  }
  #app [data-printable-form] table [data-print-value] { word-break: break-all; }
  #app [data-printable-form] tfoot { display: table-row-group; }
  #app [data-printable-form] [data-detail-collection-pagination]::before { content: "当前明细页 "; }
  #app [data-printable-form] tr { break-inside: avoid; }
  #app [data-printable-form] thead { display: table-header-group; }
  #app [data-printable-form] :is(h1,h2,h3,h4) { break-after: avoid; }
}
</style>
