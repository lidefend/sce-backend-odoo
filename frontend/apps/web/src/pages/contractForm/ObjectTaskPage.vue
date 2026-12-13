<template>
  <article
    class="object-task-page"
    :class="{
      'object-task-page--with-context': contextNodes.length,
      'object-task-page--context-only': contextNodes.length && !taskNodes.length,
      'object-task-page--decision': decisionMode,
    }"
    data-object-task-page
    data-canonical-form-zones
  >
    <FormSectionNavigation
      v-if="!detailComposition?.adopted.value && sectionLinks.length > 1"
      :items="sectionLinks"
      root-selector="[data-object-task-page]"
    />
    <ScCard
      v-if="summaryNodes.length"
      class="object-task-page__summary"
      :aria-label="regionTitle('summary') || undefined"
      data-floorplan-region="summary"
      data-form-section-target="floorplan:summary"
      data-section-content-kind="semantic-section"
      data-section-source-identity="floorplan:summary"
      :data-section-title="regionTitle('summary') || undefined"
      data-canonical-zone="primary"
      :bordered="true"
      appearance="summary"
    >
      <div class="object-task-page__summary-grid">
        <CanonicalFormNodeRenderer
          v-for="node in summaryNodes"
          :key="node.nodeId"
          :node="node"
          :relation-adapter="relationAdapter"
          prefer-readonly-facts
          @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
        />
      </div>
    </ScCard>
    <ScCard
      v-if="decisionInputNodes.length"
      class="object-task-page__decision-input"
      :aria-label="regionTitle('decisionInput') || undefined"
      data-floorplan-region="decision-input"
      data-form-section-target="floorplan:decision-input"
      data-section-content-kind="semantic-section"
      data-section-source-identity="floorplan:decision-input"
      :data-section-title="regionTitle('decisionInput') || undefined"
      :title="regionTitle('decisionInput')"
      data-canonical-zone="primary"
      :bordered="true"
      appearance="task-section"
    >
      <CanonicalFormNodeRenderer
        v-for="node in decisionInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </ScCard>
    <div
      v-if="decisionMode && (taskNodes.length || $slots.actions)"
      class="object-task-page__current-task"
      data-floorplan-region="current-task"
      data-form-feedback-scope="page"
    >
      <ScInlineState v-if="taskNodes.length" class="object-task-page__feedback" state="info" density="compact" data-feedback-kind="page-guidance">
        <div class="object-task-page__current-task-copy">
          <CanonicalFormNodeRenderer
            v-for="node in taskNodes"
            :key="node.nodeId"
            :node="node"
            :relation-adapter="relationAdapter"
            prefer-readonly-facts
            density="compact-task"
            hide-governed-section-heading
            @field-change="emit('field-change', $event)"
            @field-action="emit('field-action', $event)"
          />
        </div>
      </ScInlineState>
      <template v-if="$slots.actions">
        <div class="object-task-page__current-task-actions" data-floorplan-region="action-bar" data-mobile-action-surface>
          <slot name="actions" />
        </div>
      </template>
    </div>
    <ScCard
      v-if="coreInputNodes.length"
      class="object-task-page__core-input"
      :aria-label="regionTitle('coreInput') || undefined"
      data-floorplan-region="core-input"
      data-form-section-target="floorplan:core-input"
      data-section-content-kind="semantic-section"
      data-section-source-identity="floorplan:core-input"
      :data-section-title="regionTitle('coreInput') || undefined"
      :title="regionTitle('coreInput')"
      data-canonical-zone="primary"
      :bordered="true"
      appearance="task-section"
    >
      <CanonicalFormNodeRenderer
        v-for="node in coreInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        hide-governed-section-heading
        @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
      />
    </ScCard>
    <ScCard
      v-if="conditionInputNodes.length"
      class="object-task-page__condition-input"
      :aria-label="regionTitle('conditionInput') || undefined"
      data-floorplan-region="condition-input"
      :data-section-title="regionTitle('conditionInput') || undefined"
      data-canonical-zone="primary"
      :title="regionTitle('conditionInput')"
      :bordered="true"
      appearance="task-section"
    >
      <CanonicalFormNodeRenderer
        v-for="node in conditionInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
      />
    </ScCard>
    <ScCard
      v-if="preExecutionInputTitle && preExecutionInputNodes.length"
      class="object-task-page__pre-execution-input"
      :aria-label="preExecutionInputTitle"
      data-floorplan-region="pre-execution-input"
      :data-section-title="preExecutionInputTitle"
      data-canonical-zone="primary"
      :title="preExecutionInputTitle"
      :bordered="true"
      appearance="task-section"
    >
      <CanonicalFormNodeRenderer
        v-for="node in preExecutionInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
      />
    </ScCard>
    <slot v-if="!decisionMode" name="blocking" />
    <section
      v-if="!decisionMode && riskNodes.length"
      class="object-task-page__risk"
      :aria-label="regionTitle('risk') || undefined"
      data-floorplan-region="risk"
      data-canonical-zone="primary"
    >
      <CanonicalFormNodeRenderer
        v-for="node in riskNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
      />
    </section>
    <div class="object-task-page__body">
      <main class="object-task-page__canvas" data-floorplan-region="task-canvas" data-canonical-zone="primary">
        <template v-if="!decisionMode">
          <CanonicalFormNodeRenderer
            v-for="node in taskNodes"
            :key="node.nodeId"
            :node="node"
            :relation-adapter="relationAdapter"
            prefer-readonly-facts
            @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
          />
        </template>
      </main>
      <ScCard
        v-if="contextNodes.length"
        class="object-task-page__context"
        :aria-label="regionTitle('context') || undefined"
        data-floorplan-region="business-context"
        :data-form-section-target="contextSectionLinks.length ? undefined : 'floorplan:business-context'"
        :data-section-content-kind="contextSectionLinks.length ? undefined : 'semantic-section'"
        :data-section-source-identity="contextSectionLinks.length ? undefined : 'floorplan:business-context'"
        :data-section-title="contextSectionLinks.length ? undefined : (regionTitle('context') || undefined)"
        :title="contextSectionLinks.length ? '' : regionTitle('context')"
        :data-contract-classification-gap="contextHasUnclassifiedFields ? 'unclassified-readonly-fields' : undefined"
        data-canonical-zone="primary"
        :bordered="true"
        appearance="context"
      >
        <CanonicalFormNodeRenderer
          v-for="node in contextNodes"
          :key="node.nodeId"
          :node="node"
          :relation-adapter="relationAdapter"
          prefer-readonly-facts
          @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
        />
      </ScCard>
    </div>
    <section
      v-if="supplementaryInputNodes.length"
      class="object-task-page__supplementary-input"
      data-floorplan-region="supplementary-input"
      data-supplementary-presentation="direct"
      :data-contract-classification-gap="supplementaryHasUnclassifiedFields ? 'unclassified-editable-fields' : undefined"
    >
      <CanonicalFormNodeRenderer
        v-for="node in supplementaryInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </section>
    <section
      v-if="businessSectionNodes.length"
      class="object-task-page__business-sections"
      data-floorplan-region="business-sections"
      data-canonical-zone="primary"
    >
      <CanonicalFormNodeRenderer
        v-for="node in businessSectionNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </section>
    <section
      v-if="presentableRelationNodes.length"
      class="object-task-page__relation"
      role="region"
      :aria-label="regionTitle('relation') || undefined"
      data-floorplan-region="relation"
      :data-section-title="regionTitle('relation') || undefined"
      data-canonical-zone="primary"
    >
      <CanonicalFormNodeRenderer
        v-for="node in presentableRelationNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </section>
    <ScCard
      v-if="postRelationInputNodes.length"
      class="object-task-page__post-relation-input"
      :aria-label="postRelationInputTitle || undefined"
      data-floorplan-region="post-relation-input"
      :data-form-section-target="postRelationSectionLinks.length ? undefined : (postRelationInputTitle ? 'floorplan:post-relation-input' : undefined)"
      :data-section-content-kind="postRelationSectionLinks.length || !postRelationInputTitle ? undefined : 'semantic-section'"
      :data-section-source-identity="postRelationSectionLinks.length || !postRelationInputTitle ? undefined : 'floorplan:post-relation-input'"
      :data-section-title="postRelationSectionLinks.length ? undefined : (postRelationInputTitle || undefined)"
      :title="postRelationSectionLinks.length ? '' : postRelationInputTitle"
      data-canonical-zone="primary"
      :bordered="true"
      appearance="context"
    >
      <CanonicalFormNodeRenderer
        v-for="node in postRelationInputNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </ScCard>
    <section
      v-if="overflowContextNodes.length"
      class="object-task-page__overflow-context"
      data-floorplan-region="overflow-context"
      data-contract-classification-gap="unclassified-readonly-fields"
    >
      <CanonicalFormNodeRenderer
        v-for="node in overflowContextNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
        @field-action="emit('field-action', $event)"
      />
    </section>
    <section
      v-if="subordinateNodes.length"
      class="object-task-page__subordinate"
      :aria-label="regionTitle('subordinate') || undefined"
      data-floorplan-region="subordinate"
      data-form-section-target="floorplan:subordinate"
      data-section-content-kind="semantic-section"
      data-section-source-identity="floorplan:subordinate"
      :data-section-title="regionTitle('subordinate') || undefined"
      data-canonical-zone="subordinate"
    >
      <CanonicalFormNodeRenderer
        v-for="node in subordinateNodes"
        :key="node.nodeId"
        :node="node"
        :relation-adapter="relationAdapter"
        prefer-readonly-facts
        @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
      />
    </section>
    <section
      v-if="hasCollaboration"
      class="object-task-page__activity"
      :aria-label="activityTitle || undefined"
      data-floorplan-region="activity"
      data-form-section-target="surface:activity"
      data-section-content-kind="collaboration-panel"
      data-section-source-identity="collaboration-panel"
      :data-section-title="activityTitle"
      data-canonical-zone="subordinate"
    ><slot name="collaboration" /></section>
    <section v-if="auditRegionVisible" class="object-task-page__audit" data-floorplan-region="audit">
      <ProfessionalAuditTimeline :events="auditEvents" :declared="hasAudit" :fallback-available="auditNodes.length > 0">
        <div data-audit-content>
        <CanonicalFormNodeRenderer
          v-for="node in auditNodes"
          :key="node.nodeId"
          :node="node"
          :relation-adapter="relationAdapter"
          prefer-readonly-facts
          @field-change="emit('field-change', $event)"
          @field-action="emit('field-action', $event)"
        />
        </div>
      </ProfessionalAuditTimeline>
    </section>
    <footer v-if="!decisionMode && $slots.actions" class="object-task-page__actions" data-floorplan-region="action-bar">
      <slot name="actions" />
    </footer>
  </article>
</template>

<script setup lang="ts">
import { useOptionalStandardDetailComposition } from './standardDetailCompositionRuntime';
import { computed } from 'vue';
import type { CanonicalAuditEvent, CanonicalFormNode } from '../../app/presentation/canonicalFormRenderModel';
import type { CanonicalFormRegionTitles } from '../../app/presentation/canonicalFormFloorplan';
import type { FormSectionFieldActionPayload, FormSectionFieldChange } from '../../components/template/formSection.types';
import type { RelationFieldAdapter } from '../../components/template/relationField.types';
import CanonicalFormNodeRenderer from './CanonicalFormNodeRenderer.vue';
import ProfessionalAuditTimeline from './ProfessionalAuditTimeline.vue';
import FormSectionNavigation from './FormSectionNavigation.vue';
import ScCard from '../../components/design-system/ScCard.vue';
import ScInlineState from '../../components/design-system/ScInlineState.vue';
import { canonicalFieldHasPresentableValue, canonicalNodeHasPresentableContent } from './canonicalFormRenderer';
import {
  contractSurfaceNavigationItems,
  relationshipCollectionNavigationItems,
  governedFormStructureSectionNavigationItems,
  type WorkspaceSectionNavigationItem,
} from './nativeSectionNavigation';
import type { ContractV2FormStructureSurface } from '../../app/contracts/v2/types';

const detailComposition = useOptionalStandardDetailComposition();

const props = defineProps<{
  summaryNodes: CanonicalFormNode[];
  decisionInputNodes: CanonicalFormNode[];
  taskNodes: CanonicalFormNode[];
  coreInputNodes: CanonicalFormNode[];
  conditionInputNodes: CanonicalFormNode[];
  preExecutionInputNodes: CanonicalFormNode[];
  preExecutionInputTitle?: string;
  supplementaryInputNodes: CanonicalFormNode[];
  postRelationInputNodes: CanonicalFormNode[];
  postRelationInputTitle?: string;
  contextNodes: CanonicalFormNode[];
  overflowContextNodes: CanonicalFormNode[];
  riskNodes: CanonicalFormNode[];
  auditNodes: CanonicalFormNode[];
  auditEvents: CanonicalAuditEvent[];
  relationNodes: CanonicalFormNode[];
  businessSectionNodes: CanonicalFormNode[];
  subordinateNodes: CanonicalFormNode[];
  relationAdapter?: RelationFieldAdapter;
  hasCollaboration?: boolean;
  hasAudit?: boolean;
  /**
   * Declared surfaces from `formStructureContract.surfaces`.  `undefined`
   * keeps the legacy runtime-data behaviour; a declared list is authoritative.
   */
  sectionSurfaces?: ContractV2FormStructureSurface[];
  auditAuthorized?: boolean;
  collaborationTitle?: string;
  decisionMode?: boolean;
  regionTitles?: CanonicalFormRegionTitles;
}>();
const emit = defineEmits<{ 'field-change': [payload: FormSectionFieldChange]; 'field-action': [payload: FormSectionFieldActionPayload] }>();
const presentableRelationNodes = computed(() => props.relationNodes.filter((node) => (
  canonicalNodeHasPresentableContent(node, props.relationAdapter)
)));
const coreSectionLinks = computed(() => governedFormStructureSectionNavigationItems(props.coreInputNodes));
const supplementarySectionLinks = computed(() => governedFormStructureSectionNavigationItems(props.supplementaryInputNodes));
const contextSectionLinks = computed(() => governedFormStructureSectionNavigationItems(props.contextNodes));
const relationSectionLinks = computed(() => governedFormStructureSectionNavigationItems(presentableRelationNodes.value));
const businessSectionLinks = computed(() => governedFormStructureSectionNavigationItems(props.businessSectionNodes));
const postRelationSectionLinks = computed(() => governedFormStructureSectionNavigationItems(props.postRelationInputNodes));

// A region is declared by the contract, not by the data that happens to be
// loaded: an authorized audit region renders its own empty state, and an
// unauthorized one stays hidden even when events exist.
// The declared surfaces are the only authority: a region renders because the
// contract declares it, and its label comes from that declaration.  Runtime
// data (a non-empty audit timeline) never decides visibility.
const auditRegionVisible = computed(() => props.auditAuthorized === true);
const activityTitle = computed(() => props.collaborationTitle || '');
const regionTitle = (key: keyof CanonicalFormRegionTitles) => props.regionTitles?.[key] || '';
const surfaceSectionLinks = computed<WorkspaceSectionNavigationItem[]>(() => (
  contractSurfaceNavigationItems(props.sectionSurfaces || [])
));

function hasUnclassifiedFields(nodes: CanonicalFormNode[]): boolean {
  return nodes.some(function visit(node): boolean {
    return node.fields.some((field) => field.visible && (!field.semanticSlot || !field.semanticGroup))
      || node.children.some(visit);
  });
}
const contextHasUnclassifiedFields = computed(() => hasUnclassifiedFields(props.contextNodes));
const supplementaryHasUnclassifiedFields = computed(() => hasUnclassifiedFields(props.supplementaryInputNodes));

function uniqueSectionLinks(items: WorkspaceSectionNavigationItem[]): WorkspaceSectionNavigationItem[] {
  const seen = new Set<string>();
  return items.filter((item) => {
    if (seen.has(item.key)) return false;
    seen.add(item.key);
    return true;
  });
}
function floorplanSection(
  key: string,
  label: string,
  role: WorkspaceSectionNavigationItem['role'],
): WorkspaceSectionNavigationItem {
  const sourceIdentity = `floorplan:${key}`;
  return {
    key: sourceIdentity,
    label,
    selector: `[data-form-section-target="${sourceIdentity}"]`,
    role,
    contentKind: 'semantic-section',
    sourceType: 'surface',
    sourceIdentity,
  };
}
const sectionLinks = computed(() => uniqueSectionLinks([
  props.summaryNodes.length && regionTitle('summary')
    ? floorplanSection('summary', regionTitle('summary'), 'summary') : null,
  props.decisionInputNodes.length && regionTitle('decisionInput')
    ? floorplanSection('decision-input', regionTitle('decisionInput'), 'summary') : null,
  ...coreSectionLinks.value,
  props.coreInputNodes.length && !coreSectionLinks.value.length && regionTitle('coreInput')
    ? floorplanSection('core-input', regionTitle('coreInput'), 'task') : null,
  ...contextSectionLinks.value,
  props.contextNodes.length && !contextSectionLinks.value.length && regionTitle('context')
    ? floorplanSection('business-context', regionTitle('context'), 'context') : null,
  ...supplementarySectionLinks.value,
  ...businessSectionLinks.value,
  ...relationSectionLinks.value,
  ...relationshipCollectionNavigationItems(
    presentableRelationNodes.value,
    (field) => canonicalFieldHasPresentableValue(field, props.relationAdapter),
  ),
  ...postRelationSectionLinks.value,
  props.postRelationInputNodes.length && !postRelationSectionLinks.value.length && props.postRelationInputTitle
    ? floorplanSection('post-relation-input', props.postRelationInputTitle || '补充信息', 'context')
    : null,
  props.subordinateNodes.length && regionTitle('subordinate')
    ? floorplanSection('subordinate', regionTitle('subordinate'), 'context') : null,
  ...surfaceSectionLinks.value,
].filter((item): item is WorkspaceSectionNavigationItem => Boolean(item))));

</script>

<style scoped>
.object-task-page {
  display: grid;
  grid-auto-rows: max-content;
  align-content: start;
  gap: 12px;
  min-width: 0;
}
.object-task-page [data-section-title],
.object-task-page [data-form-section-target] {
  scroll-margin-top: calc(var(--sc-form-command-bar-height, 72px) + 52px);
}
.object-task-page__body {
  display: grid;
  grid-auto-rows: max-content;
  align-content: start;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-width: 0;
}
.object-task-page--with-context .object-task-page__body {
  grid-template-columns: minmax(0, 2fr) minmax(280px, 1fr);
  align-items: start;
}
.object-task-page--context-only .object-task-page__body {
  grid-template-columns: minmax(0, 1fr);
}
.object-task-page--context-only .object-task-page__canvas {
  display: none;
}
.object-task-page--decision .object-task-page__body {
  grid-template-columns: minmax(0, 1fr);
}
.object-task-page--decision .object-task-page__canvas {
  display: none;
}
.object-task-page__canvas,
.object-task-page__context,
.object-task-page__summary,
.object-task-page__decision-input,
.object-task-page__current-task,
.object-task-page__core-input,
.object-task-page__condition-input,
.object-task-page__pre-execution-input,
.object-task-page__supplementary-input,
.object-task-page__risk,
.object-task-page__audit,
.object-task-page__overflow-context,
.object-task-page__relation,
.object-task-page__business-sections,
.object-task-page__activity,
.object-task-page__subordinate {
  min-width: 0;
}
.object-task-page__business-sections {
  display: grid;
  gap: 12px;
}
.object-task-page__summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
}
.object-task-page__summary {
  border: 0;
  background: var(--sc-app-subtle-bg);
}
.object-task-page__relation {
  padding-top: 10px;
  border-top: 1px solid var(--sc-app-border);
}
.object-task-page__context {
  border: 0;
  border-top: 1px solid var(--sc-app-border);
  border-radius: 0;
  box-shadow: none;
}
.object-task-page__summary-grid :deep(.canonical-form-node) {
  grid-column: auto;
  height: auto;
  margin-top: 0;
  padding: 10px 14px;
  border: 0;
  border-right: 1px solid var(--sc-app-border);
  border-radius: 0;
  background: transparent;
}
.object-task-page__summary-grid :deep([data-value-emphasis='monetary']) {
  grid-column: span 2;
  background: var(--sc-app-panel);
}
.object-task-page__summary-grid :deep([data-value-emphasis='monetary'] .readonly-value),
.object-task-page__summary-grid :deep([data-value-emphasis='monetary'] .contract-readonly-value) {
  font: var(--sc-font-title-large);

  font-variant-numeric: tabular-nums;
}
.object-task-page__summary-grid :deep(.canonical-form-node:last-child) { border-right:0; }
.object-task-page__summary-grid > :deep(.canonical-form-node:nth-child(4n)) { border-right: 0; }
.object-task-page__summary-grid > :deep(.canonical-form-node:nth-child(n + 5)) { border-top: 1px solid var(--sc-app-border); }
.object-task-page__current-task {
  min-width: 0;
  display: grid;
  gap: 8px;
}
.object-task-page__current-task-copy {
  display: grid;
  grid-auto-rows: max-content;
  align-content: start;
  gap: 6px;
}
.object-task-page__blocked-action { font-weight: 500; }
.object-task-page__current-task-actions { min-width: max-content; }
.object-task-page__risk {
  padding: 12px 14px;
  border: 1px solid var(--sc-app-warning-border);
  border-radius: var(--sc-product-radius-panel);
  background: var(--sc-app-warning-bg);
}
.object-task-page__core-input,
.object-task-page__condition-input,
.object-task-page__pre-execution-input {
  overflow: hidden;
}
.object-task-page__condition-input {
  border-color: var(--sc-app-warning-border);
}
.object-task-page__pre-execution-input {
  border-color: var(--sc-app-info-border);
}
.object-task-page__supplementary-input {
  padding: 2px 0;
  border-block: 1px solid var(--sc-app-border);
  background: transparent;
}
.object-task-page__audit {
  padding: 12px 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: var(--sc-product-radius-panel);
  background: var(--sc-app-panel);
}
.object-task-page__overflow-context {
  padding: 2px 0;
  border-bottom: 1px solid var(--sc-app-border);
  background: transparent;
}
.object-task-page__audit > summary { cursor: pointer; font-weight: 600; }
.object-task-page__audit:not([open]) [data-audit-content] { display: none; }
.object-task-page__audit-events {
  display: grid;
  gap: 10px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.object-task-page__audit-event {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 16px;
  padding: 12px;
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
}
.object-task-page__audit-event [data-audit-result] { color: var(--sc-app-success-text); }
.object-task-page__audit-event [data-audit-actor],
.object-task-page__audit-event time,
.object-task-page__audit-event p { color: var(--sc-app-text-secondary); }
.object-task-page__audit-event p { grid-column: 1 / -1; margin: 4px 0 0; }
.object-task-page__context {
  min-width: 0;
}
.object-task-page__subordinate {
  padding-top: 16px;
  border-top: 1px solid var(--sc-app-border);
}
.object-task-page__activity {
  padding: 14px 16px;
  border: 1px solid var(--sc-app-border);
  border-radius: var(--sc-product-radius-panel);
  background: var(--sc-app-panel);
}
.object-task-page__actions {
  position: sticky;
  z-index: 10;
  bottom: 0;
  min-width: 0;
  border-top: 1px solid var(--sc-app-border);
  background: color-mix(in srgb, var(--sc-app-panel) 94%, transparent);
  backdrop-filter: blur(8px);
}
@media (max-width: 960px) {
  .object-task-page__summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .object-task-page__summary-grid :deep(.canonical-form-node:nth-child(2n)) { border-right:0; }
  .object-task-page__summary-grid :deep(.canonical-form-node:nth-child(n + 3)) { border-top:1px solid var(--sc-app-border); }
  .object-task-page__current-task-actions { min-width: 0; }
  .object-task-page--with-context .object-task-page__body {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 560px) {
  .object-task-page--decision {
    padding-bottom: calc(72px + env(safe-area-inset-bottom, 0px));
  }
  .object-task-page__summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    padding: 10px;
  }
  .object-task-page__summary-grid :deep(.canonical-form-node) {
    order: 1;
    padding: 10px;
    overflow-wrap: anywhere;
  }
  .object-task-page__summary-grid :deep([data-value-emphasis='monetary']) {
    order: -1;
    grid-column: 1 / -1;
  }
  .object-task-page__current-task-actions {
    position: fixed;
    z-index: 40;
    right: 0;
    bottom: 0;
    left: 0;
    min-width: 0;
    padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px));
    border-top: 1px solid var(--sc-app-border);
    background: color-mix(in srgb, var(--sc-app-panel) 96%, transparent);
    box-shadow: var(--sc-app-shadow-popover);
    backdrop-filter: blur(10px);
  }
}
</style>
