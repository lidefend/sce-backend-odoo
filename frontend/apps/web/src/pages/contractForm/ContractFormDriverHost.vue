<template>
  <ScErrorState
    v-if="error || !renderModel"
    class="sc-form-driver-error"
    data-contract-form-driver-error
    title="暂时无法打开表单"
    description="请重新加载页面。如果仍无法打开，请联系管理员。"
    :data-render-error="error || 'CANONICAL_FORM_RENDER_MODEL_MISSING'"
  />
  <section
    v-else
    class="sc-form-driver-host"
    :data-contract-form-driver="renderKit"
    :data-contract-form-driver-source="driverConfig?.resolutionSource || 'safe-default'"
    :data-contract-form-driver-reason="driverConfig?.reasonCode || ''"
    :data-source-contract-sha="renderModel.identity.sourceContractSha256"
    :data-render-model-fields="String(fieldCount)"
    :data-render-model-actions="String(renderModel.actionBar.length)"
    :data-contract-adapt-mode="renderModel.responsive.adaptMode"
    :data-contract-density="sceneDensity"
    :data-contract-layout-columns="String(contractLayoutColumns)"
  >
    <SceneUiProvider :kit="renderKit" fallback-kit="sc-native" :density="sceneDensity" :data-driver-override="allowUserOverride ? 'enabled' : 'closed'">
      <TaskFormPattern v-if="renderModel.identity.presentationMode === 'task'" :render-profile="renderModel.identity.mode">
      <ObjectTaskPage
        v-if="!preserveAuthoritativeBusinessSections"
        :summary-nodes="floorplan.summaryNodes"
        :decision-input-nodes="floorplan.decisionInputNodes"
        :task-nodes="floorplan.taskNodes"
        :core-input-nodes="floorplan.coreInputNodes"
        :condition-input-nodes="floorplan.conditionInputNodes"
        :pre-execution-input-nodes="floorplan.preExecutionInputNodes"
        :pre-execution-input-title="floorplan.preExecutionInputTitle"
        :supplementary-input-nodes="floorplan.supplementaryInputNodes"
        :post-relation-input-nodes="floorplan.postRelationInputNodes"
        :post-relation-input-title="floorplan.postRelationInputTitle"
        :context-nodes="floorplan.contextNodes"
        :overflow-context-nodes="floorplan.overflowContextNodes"
        :risk-nodes="floorplan.riskNodes"
        :audit-nodes="floorplan.auditNodes"
        :audit-events="auditEvents"
        :has-audit="floorplan.auditDeclared"
        :relation-nodes="floorplan.relationNodes"
        :business-section-nodes="embeddedBusinessSectionNodes"
        :subordinate-nodes="floorplanSubordinateNodes"
        :decision-mode="true"
        :region-titles="floorplan.regionTitles"
        :relation-adapter="relationAdapter"
        :has-collaboration="hasCollaboration"
        :audit-authorized="auditAuthorized"
        :section-surfaces="renderedSurfaces"
        :collaboration-title="collaborationTitle"
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      >
        <template v-if="hasCollaboration" #collaboration>
          <NativeCollaborationPanel
            v-if="collaborationPanelVisible"
            v-bind="collaborationPanelProps"
            :show-audit-timeline="false"
            v-on="collaborationPanelListeners"
          />
          <ScInlineState v-else class="canonical-form-activity-empty" state="empty" label="暂无活动记录" />
        </template>
        <template v-if="showProductActions && !actionsInHeader" #actions>
          <nav class="canonical-product-edit-actions" aria-label="表单业务动作" data-canonical-action-bar>
            <SceneButton
              v-if="localSaveAction"
              tier="primary"
              :disabled="Boolean(busy)"
              :loading="localSaveState.loading"
              :loading-label="`${localSaveAction.label}处理中`"
              :data-action-loading="localSaveState.loading || undefined"
              data-action-ref="form.save"
              data-action-tier="primary"
              data-action-enabled="true"
              @activate="emit('save')"
            >{{ localSaveAction.label }}</SceneButton>
            <CanonicalActionBar
              v-else
              :direct-actions="floorplan.directActions"
              :overflow-actions="floorplan.overflowActions"
              :effective-primary-key="floorplan.effectivePrimaryKey"
              @action-ref="emit('action-ref', $event)"
            />
          </nav>
        </template>
      </ObjectTaskPage>
      <CanonicalNativeFormSurface
        v-else
        :native-bridge="nativeBridge"
        :section-links="workspaceSectionLinks"
        :render-mode="renderModel.identity.mode"
        :relation-adapter="relationAdapter"
        :show-collaboration-panel="collaborationPanelVisible"
        :audit-visible="panelAuditVisible"
        :audit-declared="panelAuditDeclared"
        :collaboration-panel-props="collaborationPanelProps"
        :collaboration-panel-listeners="collaborationPanelListeners"
        :visible-actions="visibleActions"
        :direct-actions="directActions"
        :overflow-actions="overflowActions"
        :effective-primary-key="floorplan.effectivePrimaryKey"
        :actions-in-header="actionsInHeader"
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
        @action-ref="emit('action-ref', $event)"
        @native-action="emit('native-action', $event)"
      />
      </TaskFormPattern>
      <WorkspaceFormPattern v-else :render-profile="renderModel.identity.mode">
      <CanonicalNativeFormSurface
        :native-bridge="nativeBridge"
        :section-links="workspaceSectionLinks"
        :render-mode="renderModel.identity.mode"
        :relation-adapter="relationAdapter"
        :show-collaboration-panel="collaborationPanelVisible"
        :audit-visible="panelAuditVisible"
        :audit-declared="panelAuditDeclared"
        :collaboration-panel-props="collaborationPanelProps"
        :collaboration-panel-listeners="collaborationPanelListeners"
        :visible-actions="visibleActions"
        :direct-actions="directActions"
        :overflow-actions="overflowActions"
        :effective-primary-key="floorplan.effectivePrimaryKey"
        :actions-in-header="actionsInHeader"
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
        @action-ref="emit('action-ref', $event)"
        @native-action="emit('native-action', $event)"
      />
      </WorkspaceFormPattern>
    </SceneUiProvider>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { layoutGridUnits } from '../../components/template/layoutSpan';
import { SceneButton, SceneUiProvider, type SceneUiKitId } from '@sc/ui/form';
import type { ContractV2ActionRule, ContractV2FormStructureSurface } from '../../app/contracts/v2/types';
import type { CanonicalAuditEvent, CanonicalFormNode, CanonicalFormRenderModel } from '../../app/presentation/canonicalFormRenderModel';
import { composeCanonicalFormFloorplan, type CanonicalFormFloorplan } from '../../app/presentation/canonicalFormFloorplan';
import ScErrorState from '../../components/design-system/ScErrorState.vue';
import ScInlineState from '../../components/design-system/ScInlineState.vue';
import type { FormSectionFieldActionPayload, FormSectionFieldChange } from '../../components/template/formSection.types';
import type { RelationFieldAdapter } from '../../components/template/relationField.types';
import { buildCanonicalNativeFormBridge } from './canonicalNativeFormBridge';
import CanonicalActionBar from './CanonicalActionBar.vue';
import type {
  NativeCollaborationPanelListeners,
  NativeCollaborationPanelProps,
} from './NativeCollaborationPanel.vue';
import { resolveProfessionalAuditEvents } from './professionalAuditModel';
import ObjectTaskPage from './ObjectTaskPage.vue';
import CanonicalNativeFormSurface from './CanonicalNativeFormSurface.vue';
import TaskFormPattern from '../../components/product-page-patterns/TaskFormPattern.vue';
import WorkspaceFormPattern from '../../components/product-page-patterns/WorkspaceFormPattern.vue';
import { canonicalNodeHasContent, type CanonicalRelationProjection } from './canonicalFormRenderer';
import { resolveActionInteractionState, useActionExecutionIdentity } from './actionInteractionState';
import {
  declaredAuditAuthorized,
  declaredCollaborationSurface,
  isCollaborationSurfaceKind,
} from './contractRuntimeVm';
import {
  authoritativeNativeBusinessSections,
  contractSurfaceNavigationItems,
  shouldPreserveAuthoritativeBusinessSections,
} from './nativeSectionNavigation';

const props = defineProps<{
  renderModel: CanonicalFormRenderModel | null;
  error?: string;
  driverConfig?: {
    activeKit: SceneUiKitId;
    allowedKits: SceneUiKitId[];
    allowUserOverride: boolean;
    showUserDriverChooser?: boolean;
    resolutionSource: string;
    reasonCode: string;
  };
  relationAdapter?: RelationFieldAdapter;
  showCollaborationPanel?: boolean;
  /**
   * Declared page regions from `formStructureContract.surfaces`.
   *
   * `undefined` means the contract cannot declare regions, which is the only
   * case allowed to fall back to the legacy runtime predicate.  An empty array
   * is a declaration: this page publishes no surface at all.
   */
  surfaces?: ContractV2FormStructureSurface[];
  /** A dispatch context has no collaboration of its own: no panel, no titled section. */
  suppressCollaboration?: boolean;
  collaborationPanelProps?: NativeCollaborationPanelProps;
  collaborationPanelListeners?: NativeCollaborationPanelListeners;
  busy?: boolean;
  actionsInHeader?: boolean;
  claimedStatusbarNodeIdentity?: string;
  claimedStatusbarFieldCode?: string;
}>();
const emit = defineEmits<{
  'driver-change': [kit: SceneUiKitId];
  'field-change': [payload: FormSectionFieldChange];
  'field-action': [payload: FormSectionFieldActionPayload];
  'action-ref': [action: ContractV2ActionRule];
  'native-action': [payload: Record<string, unknown>];
  save: [];
}>();

function countFields(nodes: CanonicalFormNode[]): number {
  return nodes.reduce((total, node) => total + node.fields.filter((field) => field.visible).length + countFields(node.children), 0);
}

const fieldCount = computed(() => props.renderModel
  ? countFields([...props.renderModel.zones.primary, ...props.renderModel.zones.subordinate])
  : 0);
// The delivery face states the information density a terminal receives
// (``standard`` / ``compact``); mapping that to the UI kit's visual density is
// the front end's own decision.
const sceneDensity = computed<'compact' | 'cozy'>(() => {
  const density = String(props.renderModel?.responsive.layoutHints.deliveryDensity || '').trim().toLowerCase();
  return density === 'compact' ? 'compact' : 'cozy';
});
// How many columns the renderer lays out with is the front end's own grid
// authority (see layoutSpan.ts); the delivery contract must not declare it.
const contractLayoutColumns = computed(() => Math.max(1, layoutGridUnits()));
const activeKit = computed<SceneUiKitId>(() => props.driverConfig?.activeKit || 'tdesign-modern');
const emptyFloorplan: CanonicalFormFloorplan = {
    summaryNodes: [], decisionInputNodes: [], taskNodes: [], coreInputNodes: [], conditionInputNodes: [], preExecutionInputNodes: [], preExecutionInputTitle: '', supplementaryInputNodes: [],
    postRelationInputNodes: [], postRelationInputTitle: '',
    contextNodes: [], overflowContextNodes: [], riskNodes: [], auditNodes: [], auditDeclared: false,
  relationNodes: [], subordinateNodes: [], blockedActions: [], directActions: [], overflowActions: [],
  effectivePrimaryKey: '', decisionMode: false,
  regionTitles: {
    summary: '', decisionInput: '', coreInput: '', conditionInput: '',
    context: '', risk: '', relation: '', subordinate: '',
  },
};
function containsExplicitNode(nodes: CanonicalFormNode[]): boolean {
  return nodes.some((node) => Boolean(node.nativePresentation.nodeComponent) || containsExplicitNode(node.children));
}
const preserveAuthoritativeBusinessSections = computed(() => Boolean(
  props.renderModel
  && (props.renderModel.identity.bodyStructureAuthority === 'containerTree'
    || containsExplicitNode([...props.renderModel.zones.primary, ...props.renderModel.zones.subordinate])
    || shouldPreserveAuthoritativeBusinessSections(
    props.renderModel.identity.presentationMode,
    [...props.renderModel.zones.primary, ...props.renderModel.zones.subordinate],
  )),
));
const embeddedBusinessSectionNodes = computed(() => {
  if (!props.renderModel || preserveAuthoritativeBusinessSections.value) return [];
  return authoritativeNativeBusinessSections([
    ...props.renderModel.zones.primary,
    ...props.renderModel.zones.subordinate,
  ]).map(({ node }) => node).filter(canonicalNodeHasContent);
});
const floorplanModel = computed<CanonicalFormRenderModel | null>(() => {
  const model = props.renderModel;
  if (!model || !embeddedBusinessSectionNodes.value.length) return model;
  const embeddedIds = new Set(embeddedBusinessSectionNodes.value.map((node) => node.nodeId));
  function withoutEmbeddedSections(nodes: CanonicalFormNode[]): CanonicalFormNode[] {
    return nodes.flatMap((node) => {
      if (embeddedIds.has(node.nodeId)) return [];
      const projected = { ...node, children: withoutEmbeddedSections(node.children) };
      return canonicalNodeHasContent(projected) ? [projected] : [];
    });
  }
  return {
    ...model,
    zones: {
      primary: withoutEmbeddedSections(model.zones.primary),
      subordinate: withoutEmbeddedSections(model.zones.subordinate),
    },
  };
});
const floorplan = computed(() => floorplanModel.value ? composeCanonicalFormFloorplan(floorplanModel.value, {
  claimedStatusbarNodeIdentity: props.claimedStatusbarNodeIdentity || '',
  claimedStatusbarFieldCode: props.claimedStatusbarFieldCode || '',
}) : emptyFloorplan);
const productWriteMode = computed(() => Boolean(
  floorplan.value.decisionMode && props.renderModel && props.renderModel.identity.mode !== 'readonly',
));
const visibleActions = computed(() => props.renderModel?.actionBar.filter((action) => action.visible) || []);
const localSaveAction = computed(() => (
  productWriteMode.value
    ? visibleActions.value.find((action) => action.actionRef.actionId === 'form.save' && action.enabled) || null
    : null
));
const actionExecutionIdentity = useActionExecutionIdentity();
const localSaveState = computed(() => localSaveAction.value
  ? resolveActionInteractionState(localSaveAction.value, actionExecutionIdentity.value)
  : { disabled: true, loading: false });
const showProductActions = computed(() => Boolean(
  localSaveAction.value || productWriteMode.value
  || floorplan.value.directActions.length || floorplan.value.overflowActions.length,
));
const renderKit = computed<SceneUiKitId>(() => floorplan.value.decisionMode ? 'tdesign-modern' : activeKit.value);
const allowedKits = computed<SceneUiKitId[]>(() => (
  props.driverConfig?.allowedKits?.length ? props.driverConfig.allowedKits : ['tdesign-modern', 'sc-native']
));
const allowUserOverride = computed(() => (
  !floorplan.value.decisionMode
  && props.driverConfig?.showUserDriverChooser === true
  && props.driverConfig?.allowUserOverride === true
  && allowedKits.value.length > 1
));
const directActions = computed(() => visibleActions.value.filter((action) => ['primary', 'secondary'].includes(action.tier)));
const overflowActions = computed(() => visibleActions.value.filter((action) => ['overflow', 'configuration'].includes(action.tier)));
const auditEvents = computed<CanonicalAuditEvent[]>(() => resolveProfessionalAuditEvents(props.collaborationPanelProps?.timeline || []));
// A page region is visible when the contract declares it, and a role-gated
// sub-region additionally needs an explicit `allow`.  Runtime data (a
// non-empty timeline) is never the authority.
const collaborationSurface = computed(() => declaredCollaborationSurface(props.surfaces));
const auditAuthorized = computed(() => declaredAuditAuthorized(props.surfaces));
const panelAuditVisible = computed(() => auditAuthorized.value);
const panelAuditDeclared = computed(() => auditAuthorized.value);
// The declaration is the only authority for the region identity: the label and
// the title come from the contract, so the renderer has no fallback wording.
const collaborationTitle = computed(() => collaborationSurface.value?.title || '');
// A region renders because the contract declares it, never because runtime data
// or a capability prop happens to be set.  A contract that declares no surface
// declares no region.
const hasCollaboration = computed(() => (
  props.suppressCollaboration ? false : Boolean(collaborationSurface.value)
));
const collaborationPanelVisible = computed(() => hasCollaboration.value);
// Only surfaces that actually render become navigation entries, so a
// suppressed region never leaves a dead entry pointing at nothing.
const renderedSurfaces = computed(() => (props.surfaces || []).filter((surface) => (
  surface.contentKind === 'collaboration-panel' ? hasCollaboration.value : true
)));
const nativeBridgeModel = computed<CanonicalFormRenderModel | null>(() => {
  const model = props.renderModel;
  if (!model || model.identity.mode !== 'create' || preserveAuthoritativeBusinessSections.value) return model;
  return {
    ...model,
    zones: {
      primary: floorplan.value.taskNodes,
      subordinate: floorplan.value.subordinateNodes,
    },
  };
});
const nativeBridge = computed(() => nativeBridgeModel.value
  ? buildCanonicalNativeFormBridge(
    nativeBridgeModel.value,
    props.relationAdapter as CanonicalRelationProjection,
    props.claimedStatusbarNodeIdentity || '',
    props.claimedStatusbarFieldCode || '',
    actionExecutionIdentity.value,
  )
  : null);
const floorplanSubordinateNodes = computed(() => floorplan.value.subordinateNodes
  .filter((node) => !isCollaborationSurfaceKind(node.kind))
  .filter(canonicalNodeHasContent));
const workspaceSectionLinks = computed(() => [
  ...(nativeBridge.value?.sectionLinks || []),
  ...contractSurfaceNavigationItems(renderedSurfaces.value),
]);

</script>

<style scoped>
.sc-form-driver-error {
  margin: var(--sc-product-space-4);
}
.canonical-product-edit-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
}
@media (max-width: 560px) {
  .canonical-product-edit-actions { flex-wrap: nowrap; width: 100%; }
  .canonical-product-edit-actions :deep(button[data-action-tier='primary']) { flex: 1 1 auto; }
}
.sc-form-driver-host {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
.canonical-form-action-icon { inline-size: 1em; text-align: center; }
.canonical-form-blocking-notice {
  padding: 12px 16px;
  border: 1px solid var(--sc-app-warning-border);
  border-radius: 10px;
  background: var(--sc-app-warning-bg);
  color: var(--sc-app-warning-text);
}
.canonical-form-activity-empty { margin: 0; }
.canonical-form-action-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 24px;
  background: transparent;
}
.canonical-form-action {
  min-height: 36px;
  padding: 0 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
  background: var(--sc-app-panel);
  color: var(--sc-app-text-primary);
  cursor: pointer;
}
.canonical-form-action--primary {
  border-color: var(--sc-semantic-surface-interactive);
  background: var(--sc-semantic-surface-interactive);
  color: var(--sc-semantic-text-on-interactive);
}
.canonical-form-action.is-danger { color: var(--sc-app-danger-text); }
.canonical-form-action:disabled { cursor: not-allowed; opacity: 0.55; }
.canonical-form-action-overflow { position: relative; }
.canonical-form-action-overflow > summary { cursor: pointer; color: var(--sc-app-text-primary); }
.canonical-form-action-overflow-panel {
  position: absolute;
  z-index: 20;
  right: 0;
  display: grid;
  gap: 6px;
  min-width: 240px;
  padding: 10px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
  background: var(--sc-app-panel);
  box-shadow: var(--sc-app-shadow-popover);
}
</style>
