import { isReferenceType } from '../../../../../packages/schema/src/referenceWire';
import { projectNodeComponents, type FeedbackEvaluationOverride } from './nodeComponentPresentation';
import { computed, type ComputedRef } from 'vue';
import { requireDeclaredLayoutColumns } from '../../components/template/layoutSpan';
import { normalizeActionSemantics } from '@sc/schema';
import { contractAuthLevelDeniesAccess, contractAuthLevelGrantsEdit, normalizeContractAuthLevel } from '../contract/contractAuthLevel';
import {
  actionRequiresPersistedRecord,
  declaredVisibilityModifier,
  resolveStateDerivedStatus,
  resolveNativeContainerStateDerivedStatus,
} from './actionRuleDerivation';
import type {
  CanonicalFormAction,
  CanonicalFormField,
  CanonicalFormNode,
  CanonicalFormRenderModel,
  CanonicalFormSemanticRole,
  CanonicalFormRenderMode,
  CanonicalFormPresentationMode,
  CanonicalRelationValue,
  CanonicalFormZoneRole,
} from './canonicalFormRenderModel';
import type {
  ContractV2ActionRule,
  ContractV2ButtonStatus,
  ContractV2Container,
  ContractV2ContainerStatus,
  ContractV2Dictionary,
  ContractV2FormStructureContract,
  ContractV2FormStructureRole,
  ContractV2NormalizedStore,
  ContractV2SelectorStatus,
  ContractV2Widget,
  ContractV2WidgetStatus,
} from '../contracts/v2/types';
import type { ContractV2FormStructureRoleName } from '../contracts/v2/types';
import { canonicalRoleForFormStructureRole } from '../contracts/v2/formStructureRoles';
import { resolveContractV2ModifierValues } from '../contracts/v2/store';
import { evaluateNativeModifierValue } from '../modifierEngine';
import { resolveContractSemanticComponent } from './professionalComponentRegistry';
import { NODE_COMPONENT_REGISTRY } from './semantic_registry.generated';
import { resolveWorkflowActionAvailability } from '../contracts/v2/workflowActionAvailability';
import { declaredActionAuthorityDenial } from '../contracts/v2/actionRuleAuthority';
import { contractGapError, requireDeclaredText } from '../contract/contractGap';

function asDict(value: unknown): ContractV2Dictionary {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as ContractV2Dictionary : {};
}

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function bool(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback;
}

function hasCurrencyDisplayLabel(value: unknown): boolean {
  if (Array.isArray(value)) return text(value[1]).length > 0;
  if (value && typeof value === 'object') {
    const row = value as ContractV2Dictionary;
    return text(row.name || row.display_name || row.symbol).length > 0;
  }
  return typeof value === 'string' && text(value).length > 0;
}

function containerModifierValue(container: ContractV2Container, key: 'invisible' | 'readonly' | 'required'): unknown {
  const attributes = asDict(container.attributes);
  const fieldInfo = asDict(container.fieldInfo);
  const attributeModifiers = asDict(attributes.modifiers);
  const fieldInfoModifiers = asDict(fieldInfo.modifiers);
  const modifiers = asDict(container.modifiers);
  if (Object.prototype.hasOwnProperty.call(modifiers, key)) return modifiers[key];
  if (Object.prototype.hasOwnProperty.call(attributeModifiers, key)) return attributeModifiers[key];
  if (Object.prototype.hasOwnProperty.call(container, key)) return container[key];
  if (Object.prototype.hasOwnProperty.call(fieldInfoModifiers, key)) return fieldInfoModifiers[key];
  if (Object.prototype.hasOwnProperty.call(fieldInfo, key)) return fieldInfo[key];
  return attributes[key];
}

function semanticRole(value: unknown): CanonicalFormSemanticRole | '' {
  const structure = asDict(value);
  const role = text(structure.role) as ContractV2FormStructureRoleName;
  return role ? canonicalRoleForFormStructureRole(role) : '';
}

function semanticIdentity(value: unknown): { role: CanonicalFormSemanticRole | ''; slot: string; group: string } {
  const structure = asDict(value);
  return {
    role: semanticRole(structure),
    slot: text(structure.slot),
    group: text(structure.group),
  };
}

function fieldSemanticIdentity(
  widget: ContractV2Widget,
  container: ContractV2Container,
  structure: ContractV2FormStructureContract | undefined,
) {
  const authoritativeIdentity = structure?.fieldRoles[widget.fieldCode];
  if (authoritativeIdentity) {
    return {
      role: canonicalRoleForFormStructureRole(authoritativeIdentity.role),
      slot: authoritativeIdentity.slot,
      group: authoritativeIdentity.group,
    };
  }
  const widgetIdentity = semanticIdentity(widget.formStructureRole);
  const containerIdentity = semanticIdentity(container.formStructureRole);
  return {
    role: widgetIdentity.role || containerIdentity.role,
    slot: widgetIdentity.slot || containerIdentity.slot,
    group: widgetIdentity.group || containerIdentity.group,
  };
}

function structureSlot(
  structure: ContractV2FormStructureContract | undefined,
  identity: Pick<ContractV2FormStructureRole, 'slot'>,
) {
  return structure?.slots.find((slot) => slot.slot === identity.slot);
}

function structureGroup(
  structure: ContractV2FormStructureContract | undefined,
  identity: Pick<ContractV2FormStructureRole, 'slot' | 'group'>,
) {
  return structureSlot(structure, identity)?.groups?.find((group) => group.name === identity.group);
}

type FormStructureIndex = {
  orderByField: ReadonlyMap<string, number>;
  labels: Readonly<Record<string, string>>;
};

const EMPTY_FORM_STRUCTURE_INDEX: FormStructureIndex = Object.freeze({
  orderByField: new Map(),
  labels: Object.freeze({}),
});
const formStructureIndexes = new WeakMap<ContractV2FormStructureContract, ComputedRef<FormStructureIndex>>();

function formStructureIndex(
  structure: ContractV2NormalizedStore['snapshot']['formStructureContract'],
): FormStructureIndex {
  if (!structure) return EMPTY_FORM_STRUCTURE_INDEX;
  const existing = formStructureIndexes.get(structure);
  if (existing) return existing.value;
  const projection = computed<FormStructureIndex>(() => {
    const orderByField = new Map<string, number>();
    const labels: Record<string, string> = { ...(structure.fieldLabels || {}) };
    let nextOrder = 0;
    const append = (values: string[] | undefined) => {
      (values || []).forEach((value) => {
        const normalized = text(value);
        if (!normalized || orderByField.has(normalized)) return;
        orderByField.set(normalized, nextOrder);
        nextOrder += 1;
      });
    };
    structure.slots.forEach((slot) => {
      append(slot.fieldRefs);
      (slot.groups || []).forEach((group) => {
        append(group.fieldRefs);
        Object.entries(group.fieldLabels || {}).forEach(([fieldCode, label]) => {
          labels[fieldCode] = label;
        });
      });
    });
    return {
      orderByField,
      labels: Object.freeze(labels),
    };
  });
  formStructureIndexes.set(structure, projection);
  return projection.value;
}

export function formStructureFieldSemanticOrder(
  structure: ContractV2FormStructureContract | undefined,
  fieldCode: string,
): number | undefined {
  if (!structure || !fieldCode) return undefined;
  return formStructureIndex(structure).orderByField.get(fieldCode);
}

function formStructureFieldLabels(
  structure: ContractV2NormalizedStore['snapshot']['formStructureContract'],
): Readonly<Record<string, string>> {
  return formStructureIndex(structure).labels;
}

// The page zone is contract output (``native_view_reuse_frontend_spec_v1.md``
// section 4.3): the backend declares ``zone`` on every layout container and has
// already resolved nesting, so this renderer only presents the zone it was
// given.  It must never re-derive a zone from a container kind or from an
// unrelated authority facet, and it declares no zone of its own.
const CONTRACT_V2_ZONE_ROLES = Object.freeze<Record<string, CanonicalFormZoneRole>>({
  detail_zone: 'primary',
  collaboration_zone: 'subordinate',
  attachment_zone: 'subordinate',
});

function declaredZoneRole(container: ContractV2Container): CanonicalFormZoneRole | null {
  return CONTRACT_V2_ZONE_ROLES[String(container.zone || '').trim().toLowerCase()] || null;
}

// The container's field-grid column count is contract output exactly like the
// zone: the projection declares it on every grid-owning container and has
// already resolved the native ``col``/``cols``/``columns`` against the official
// component grid default, so this renderer presents the number it was given
// instead of keeping a second default of its own.  A container that owns no
// field grid publishes no ``columns``; its single cell is structural, not a
// business decision.
function declaredContainerColumns(container: ContractV2Container): number | undefined {
  const ownsFieldGrid = container.children.some(child => child.containerType === 'field');
  if (container.columns === undefined && !ownsFieldGrid) return undefined;
  return requireDeclaredLayoutColumns(container.columns);
}

function relationModel(widget: ContractV2Widget): string {
  return requireDeclaredText(widget.fieldDescriptor?.relation, {
    missing: `field.${widget.fieldCode}.relation`,
    requiredDeclarationLayer: 'P0:smart_core:relation_target_projection',
  });
}

function validateDeclaredFieldStatus(
  widget: ContractV2Widget,
  status: ContractV2WidgetStatus | undefined,
) {
  if (!status) return;
  const descriptor = widget.fieldDescriptor || {};
  const conflicts = [
    descriptor.invisible === true && status.visible !== false ? 'invisible' : '',
    descriptor.readonly === true && status.readonly !== true ? 'readonly' : '',
    descriptor.required === true && status.required !== true ? 'required' : '',
  ].filter(Boolean);
  if (!conflicts.length) return;
  const missing = `field.${widget.fieldCode}.status_consistency.${conflicts.join('|')}`;
  throw contractGapError({
    kind: 'contract_defect',
    missing,
    requiredDeclarationLayer: 'P0:smart_core:field_status_projection',
  }, `字段 ${widget.fieldCode} 的有效状态放宽了字段描述符约束: ${conflicts.join(', ')} (${missing})`);
}

function relationParts(value: unknown): { id: string | number; displayName: string } | null {
  if (Array.isArray(value) && value.length) {
    return { id: value[0] as string | number, displayName: text(value[1]) };
  }
  const row = asDict(value);
  const id = row.id as string | number | undefined;
  if (id !== undefined && id !== null && text(id)) {
    return { id, displayName: text(row.display_name || row.displayName || row.label || row.name) };
  }
  return null;
}

type SelectorStatusEntry = {
  row: ContractV2SelectorStatus;
  index: number;
};
type SelectorStatusResolver = (selectors: string[]) => ContractV2SelectorStatus | null;

function createSelectorStatusResolver(store: ContractV2NormalizedStore): SelectorStatusResolver {
  const exact = new Map<string, SelectorStatusEntry>();
  const wildcard: Array<SelectorStatusEntry & { prefix: string }> = [];
  store.snapshot.statusContract.selectorStatus.forEach((row, index) => {
    const selector = text(row.selector);
    if (!selector) return;
    if (selector.endsWith('.*')) {
      wildcard.push({ row, index, prefix: selector.slice(0, -1) });
    } else if (!exact.has(selector)) {
      exact.set(selector, { row, index });
    }
  });
  return (selectors) => {
    const normalized = selectors.map(text).filter(Boolean);
    if (!normalized.length) return null;
    let matchedIndex = Number.POSITIVE_INFINITY;
    let matchedRow: ContractV2SelectorStatus | null = null;
    const consider = (entry: SelectorStatusEntry | undefined) => {
      if (!entry || entry.index >= matchedIndex) return;
      matchedIndex = entry.index;
      matchedRow = entry.row;
    };
    normalized.forEach((selector) => {
      consider(exact.get(selector));
      wildcard.forEach((entry) => {
        if (selector.startsWith(entry.prefix)) consider(entry);
      });
    });
    return matchedRow;
  };
}

function presentFieldValue(
  widget: ContractV2Widget,
  contractValue: unknown,
  runtimeValue: unknown,
  hasRuntimeValue: boolean,
  declaredRelationModel: string,
): unknown | CanonicalRelationValue {
  const fieldType = text(widget.fieldDescriptor?.fieldType).toLowerCase();
  const selected = hasRuntimeValue ? runtimeValue : contractValue;
  if (fieldType === 'many2one') {
    const runtimeRelation = relationParts(runtimeValue);
    const contractRelation = relationParts(contractValue);
    // The draft owns a selected record as a plain id: record hydration and the
    // relation runtime both keep the bare id and publish the display name on a
    // separate channel. A draft id is therefore a complete selection and must
    // not be discarded merely because the record carried no prior relation to
    // read a display name from; the contract value may only supply that name.
    const draftId = hasRuntimeValue && runtimeValue !== null && runtimeValue !== undefined
      && runtimeValue !== false && typeof runtimeValue !== 'object' && text(runtimeValue) !== ''
      ? runtimeValue as string | number
      : undefined;
    // A draft that holds no record is authoritative: it must project as cleared
    // instead of falling back to the contract value it replaced.
    if (hasRuntimeValue && !runtimeRelation && draftId === undefined) return null;
    const relation = runtimeRelation || contractRelation;
    if (!relation && draftId === undefined) return null;
    const runtimeId = draftId !== undefined ? draftId : relation.id;
    const displayName = runtimeRelation?.displayName
      || (String(runtimeId) === String(contractRelation?.id ?? '') ? contractRelation?.displayName : '')
      || '';
    return Object.freeze({ id: runtimeId, displayName, model: declaredRelationModel });
  }
  if (fieldType !== 'boolean' && (selected === false || selected === null || selected === undefined)) return null;
  if (['date', 'datetime'].includes(fieldType) && text(selected).toLowerCase() === 'false') return null;
  return selected;
}

function fieldFromWidget(
  widget: ContractV2Widget,
  container: ContractV2Container,
  status: ContractV2WidgetStatus | undefined,
  contractValues: ContractV2Dictionary,
  runtimeValues: ContractV2Dictionary | undefined,
  mode: CanonicalFormRenderMode,
  presentationMode: CanonicalFormPresentationMode,
  pageCanEdit: boolean,
  ancestorVisible: boolean,
  ancestorDisabled: boolean,
  ancestorReadonly: boolean,
  containerRequired: boolean,
  authoritativeFieldLabels: Readonly<Record<string, string>>,
  structure: ContractV2FormStructureContract | undefined,
  clientType: string,
  pageContractVersion: string,
  store: ContractV2NormalizedStore,
  resolveSelectorStatus: SelectorStatusResolver,
): CanonicalFormField {
  const statusResolved = Boolean(status);
  validateDeclaredFieldStatus(widget, status);
  const fieldType = text(widget.fieldDescriptor?.fieldType);
  const declaredRelationModel = fieldType.toLowerCase() === 'many2one' ? relationModel(widget) : '';
  const semanticType = text(widget.fieldDescriptor?.semanticType);
  const componentResolution = resolveContractSemanticComponent({
    semanticType,
    fieldType,
    pageContractVersion,
    presentationMode,
    renderProfile: mode,
  });
  const hasRuntimeValue = Boolean(runtimeValues)
    && Object.prototype.hasOwnProperty.call(runtimeValues, widget.fieldCode);
  const fieldSemantics = fieldSemanticIdentity(widget, container, structure);
  const selectorStatus = resolveSelectorStatus([
    widget.widgetId,
    widget.fieldCode,
    `field.${widget.fieldCode}`,
    fieldSemantics.slot,
    fieldSemantics.group,
  ]);
  const authoritativeRole = structure?.fieldRoles[widget.fieldCode];
  const slotReadonly = authoritativeRole
    ? structureSlot(structure, authoritativeRole)?.readonly === true
    : false;
  const fieldAuth = text(status?.auth);
  const componentConfig = { ...widget.componentConfig };
  const currencyField = text(widget.fieldDescriptor?.currencyField);
  if (semanticType === 'money' && currencyField) {
    const runtimeCurrencyValue = runtimeValues?.[currencyField];
    componentConfig.currencyValue = hasCurrencyDisplayLabel(runtimeCurrencyValue)
      ? runtimeCurrencyValue
      : contractValues[currencyField];
  }
  const widgetSemantics = widget.fieldDescriptor?.widgetOptions
    && typeof widget.fieldDescriptor.widgetOptions === 'object'
    && !Array.isArray(widget.fieldDescriptor.widgetOptions)
    ? widget.fieldDescriptor.widgetOptions as ContractV2Dictionary
    : {};
  const dateRangeEndField = text(widgetSemantics.end_field);
  if (fieldType === 'date' && dateRangeEndField) {
    const hasRuntimeEndValue = Boolean(runtimeValues)
      && Object.prototype.hasOwnProperty.call(runtimeValues, dateRangeEndField);
    componentConfig.dateRangeEndValue = hasRuntimeEndValue
      ? runtimeValues?.[dateRangeEndField]
      : contractValues[dateRangeEndField];
  }
  const semanticOrder = formStructureFieldSemanticOrder(structure, widget.fieldCode);
  return {
    widgetId: widget.widgetId,
    fieldCode: widget.fieldCode,
    widgetType: text(widget.fieldDescriptor?.widgetType),
    label: text(authoritativeFieldLabels[widget.fieldCode])
      || text(widget.fieldDescriptor?.label)
      || widget.fieldCode,
    hideLabel: container.nolabel === true,
    value: presentFieldValue(
      widget,
      contractValues[widget.fieldCode],
      runtimeValues?.[widget.fieldCode],
      hasRuntimeValue,
      declaredRelationModel,
    ),
    fieldType,
    componentKey: componentResolution.componentKey,
    componentResolution,
    pageContractVersion,
    presentationMode,
    renderProfile: mode,
    span: widget.span,
    nativeLocator: text(widget.nativeLocator),
    occurrenceIndex: widget.occurrenceIndex ?? null,
    sourcePosition: widget.sourcePosition ?? null,
    visible: ancestorVisible && container.visible !== false && container.invisible !== true
      && statusResolved && bool(status?.visible, true) && bool(selectorStatus?.visible, true),
    readonly: isReferenceType(fieldType) || mode === 'readonly' || !pageCanEdit || ancestorDisabled || ancestorReadonly
      || container.readonly === true || slotReadonly
      || (Boolean(fieldAuth) && fieldAuth !== 'edit' && fieldAuth !== 'admin')
      || selectorStatus?.readonly === true
      || !statusResolved || bool(status?.readonly, false),
    required: containerRequired || bool(status?.required, false) || selectorStatus?.required === true,
    disabled: ancestorDisabled || selectorStatus?.disabled === true || !statusResolved || bool(status?.disabled, false),
    reasonCode: text(status?.reasonCode || selectorStatus?.reasonCode)
      || (!statusResolved ? 'WIDGET_STATUS_UNRESOLVED' : ''),
    placeholder: text(status?.placeholder),
    auth: fieldAuth,
    semanticRole: fieldSemantics.role,
    semanticSlot: fieldSemantics.slot,
    semanticGroup: fieldSemantics.group,
    ...(semanticOrder !== undefined ? { semanticOrder } : {}),
    ...(Number.isInteger(widget.fieldDescriptor?.size) && Number(widget.fieldDescriptor?.size) > 0
      ? { maxLength: Number(widget.fieldDescriptor?.size) }
      : {}),
    componentConfig: Object.freeze(componentConfig),
    fieldDescriptor: Object.freeze({ ...(widget.fieldDescriptor || {}) }),
  };
}

function presentNode(
  container: ContractV2Container,
  inheritedRole: CanonicalFormZoneRole,
  index: number,
  store: ContractV2NormalizedStore,
  contractValues: ContractV2Dictionary,
  runtimeValues: ContractV2Dictionary | undefined,
  mode: CanonicalFormRenderMode,
  presentationMode: CanonicalFormPresentationMode,
  pageCanEdit: boolean,
  ancestorVisible: boolean,
  ancestorDisabled: boolean,
  ancestorReadonly: boolean,
  actionsByIdentity: ReadonlyMap<string, CanonicalFormAction>,
  actionsByNativeOccurrence: ReadonlyMap<string, CanonicalFormAction>,
  authoritativeFieldLabels: Readonly<Record<string, string>>,
  structure: ContractV2FormStructureContract | undefined,
  clientType: string,
  pageContractVersion: string,
  ancestorTitle = '',
  modifierValues?: ContractV2Dictionary,
  resolveSelectorStatus: SelectorStatusResolver = createSelectorStatusResolver(store),
): CanonicalFormNode {
  const ownRole = declaredZoneRole(container);
  const effectiveRole = ownRole ?? inheritedRole;
  const status: ContractV2ContainerStatus | undefined = store.containerStatusById.get(container.containerId);
  const nodeSemantics = semanticIdentity(container.formStructureRole);
  const selectorStatus = resolveSelectorStatus([
    container.containerId,
    text(container.name),
    text(container.fieldCode),
    nodeSemantics.slot,
    nodeSemantics.group,
  ]);
  const currentValues = modifierValues ?? resolveContractV2ModifierValues(store, runtimeValues);
  const resolveFieldValue = (field: string) => currentValues[field];
  const explicitFeedback = container.semanticType === 'feedback_message';
  const layoutInvisible = explicitFeedback ? false : evaluateNativeModifierValue(containerModifierValue(container, 'invisible'), resolveFieldValue);
  const layoutReadonly = evaluateNativeModifierValue(containerModifierValue(container, 'readonly'), resolveFieldValue);
  const layoutRequired = evaluateNativeModifierValue(containerModifierValue(container, 'required'), resolveFieldValue);
  const liveContainerVisibility = resolveNativeContainerStateDerivedStatus(
    text(container.type || container.containerType).toLowerCase(),
    containerModifierValue(container, 'invisible'), status, currentValues,
  );
  const visible = ancestorVisible && container.visible !== false && !layoutInvisible
    && (bool(status?.visible, true) || liveContainerVisibility) && bool(selectorStatus?.visible, true);
  const disabled = ancestorDisabled || bool(status?.disabled, false) || selectorStatus?.disabled === true;
  const readonly = ancestorReadonly || layoutReadonly || selectorStatus?.readonly === true;
  const widgets = (store.widgetsByOwnerContainerId.get(container.containerId) || []).map((widget) => (
    fieldFromWidget(
      widget,
      container,
      store.widgetStatusById.get(widget.widgetId),
      contractValues,
      runtimeValues,
      mode,
      presentationMode,
      pageCanEdit,
      visible,
      disabled,
      readonly,
      layoutRequired,
      authoritativeFieldLabels,
      structure,
      clientType,
      pageContractVersion,
      store,
      resolveSelectorStatus,
    )
  ));
  const nodeKind = text(container.type || container.containerType) || 'container';
  // A native field `string`/`label` labels the control; it is not a container
  // heading. Keeping those facts separate prevents duplicate field titles.
  const rawTitle = nodeKind === 'field'
    ? text(container.title)
    : text(container.title || container.label || container.string);
  const title = rawTitle && rawTitle === ancestorTitle ? '' : rawTitle;
  const nodeAction = asDict(container.action);
  const actionIdentity = text(nodeAction.backendIdentity);
  const nativeIdentity = asDict(nodeAction.nativeIdentity);
  const nativeActionKey = [
    text(nativeIdentity.kind), text(nativeIdentity.name), text(nativeIdentity.nativeLocator),
    String(Number(nativeIdentity.occurrenceIndex || 0)),
  ].join('|');
  const authoritativeNodeIdentity = nodeSemantics.slot && nodeSemantics.group
    ? { slot: nodeSemantics.slot, group: nodeSemantics.group }
    : null;
  const authoritativeGroup = authoritativeNodeIdentity
    ? structureGroup(structure, authoritativeNodeIdentity)
    : undefined;
  const authoritativeSlot = nodeSemantics.slot ? structureSlot(structure, nodeSemantics) : undefined;
  const authoritativeTitle = text(authoritativeGroup?.title || authoritativeSlot?.title);
  const authoritativeRole = authoritativeGroup?.role || authoritativeSlot?.role;
  const frontendNodeComponentKey = NODE_COMPONENT_REGISTRY[text(container.semanticType)] || '';
  return {
    nodeId: container.containerId || `${text(container.type || container.containerType) || 'node'}.${index}`,
    kind: nodeKind,
    title: authoritativeTitle || title,
    text: text(container.text),
    attributes: Object.freeze({ ...container.attributes }),
    nativePresentation: Object.freeze({
      containerId: container.containerId,
      componentKey: frontendNodeComponentKey,
      componentConfig: container.componentConfig,
      displayLabel: text(container.displayLabel),
      semanticTitle: text(container.semanticTitle),
      semanticAnchor: text(container.semanticAnchor),
      zone: text(container.zone),
      filename: text(container.filename),
      badge: Object.freeze({ ...(container.badge || {}) }),
      column_invisible: container.columnInvisible,
      domain: container.domain,
      context: container.context,
      options: container.options,
      visible: container.visible,
      col: container.col,
      class: text(container.class),
      className: text(container.className),
      fieldSize: text(container.fieldSize),
      size: text(container.size),
      formStructure: Object.freeze({ ...(container.formStructure || {}) }),
      sourceAuthority: Object.freeze({ ...(container.sourceAuthority || {}) }),
      fields: Object.freeze([...(container.fields || [])]),
    }),
    span: container.span,
    styleToken: text(container.styleToken),
    zoneRole: effectiveRole,
    columns: declaredContainerColumns(container),
    visible,
    disabled,
    reasonCode: text(status?.reasonCode || selectorStatus?.reasonCode),
    semanticRole: authoritativeRole ? canonicalRoleForFormStructureRole(authoritativeRole) : nodeSemantics.role,
    semanticSlot: nodeSemantics.slot,
    semanticGroup: nodeSemantics.group,
    action: (actionIdentity ? actionsByIdentity.get(actionIdentity) : undefined)
      || actionsByNativeOccurrence.get(nativeActionKey)
      || null,
    nativeWidget: nodeKind === 'widget' ? text(container.widget || container.name) : '',
    nativeWidgetComponent: nodeKind === 'widget'
      ? Object.freeze({
          componentKey: frontendNodeComponentKey,
          componentConfig: Object.freeze({ ...(container.componentConfig || {}) }),
          nativeWidget: text(container.widget || container.name),
        })
      : null,
    fields: widgets,
    children: container.children.map((child, childIndex) => (
      presentNode(
        child, effectiveRole, childIndex, store, contractValues, runtimeValues,
        mode, presentationMode, pageCanEdit, visible, disabled, readonly, actionsByIdentity, actionsByNativeOccurrence,
        authoritativeFieldLabels, structure, clientType,
        pageContractVersion, rawTitle || ancestorTitle, modifierValues, resolveSelectorStatus,
      )
    )),
  };
}

function actionTier(action: ContractV2ActionRule): CanonicalFormAction['tier'] {
  const tier = text(action.presentation?.tier).toLowerCase();
  if (tier === 'primary' || tier === 'secondary' || tier === 'overflow' || tier === 'configuration') return tier;
  return 'secondary';
}

function isFormActionBarAction(action: ContractV2ActionRule): boolean {
  const sourceWidgetId = text(action.sourceWidgetId);
  const targetScope = text(action.targetScope).toLowerCase();
  const nativeIdentity = asDict(action.nativeIdentity);
  const nativeLocator = text(nativeIdentity.nativeLocator || action.backendIdentity);
  return sourceWidgetId === 'page.header'
    || (sourceWidgetId === 'page.root' && ['header', 'page'].includes(targetScope))
    || /\/header(?:\[|\/|$)/.test(nativeLocator)
    || targetScope === 'footer';
}

function actionOperationIdentity(action: CanonicalFormAction): string {
  const button = asDict(action.actionRef.button);
  const buttonType = text(button.type).toLowerCase();
  const buttonName = text(button.name);
  if (buttonType && buttonName) return `button:${buttonType}:${buttonName}`;
  return `backend:${text(action.actionRef.backendIdentity)}`;
}

function retainAuthoritativeActionOccurrences(
  actions: CanonicalFormAction[],
  primaryWinnerIdentity: string,
): CanonicalFormAction[] {
  const operations = new Map<string, CanonicalFormAction[]>();
  actions.forEach((action) => {
    const identity = actionOperationIdentity(action);
    operations.set(identity, [...(operations.get(identity) || []), action]);
  });
  const retained = new Set<CanonicalFormAction>();
  operations.forEach((occurrences) => {
    const resolvedWinner = occurrences.find((action) => primaryWinnerIdentity && [
      action.actionRef.actionId, action.actionRef.backendIdentity,
    ].includes(primaryWinnerIdentity));
    const winner = resolvedWinner || occurrences.reduce((current, action) => (
      Number(action.actionRef.presentationPriority || 0)
        > Number(current.actionRef.presentationPriority || 0) ? action : current
    ));
    retained.add(winner);
  });
  return actions.filter((action) => retained.has(action));
}

function actionStatus(
  store: ContractV2NormalizedStore,
  action: ContractV2ActionRule,
  byBackendIdentity: ReadonlyMap<string, readonly ContractV2ButtonStatus[]>,
): ContractV2ButtonStatus | undefined {
  const backendIdentity = text(action.backendIdentity);
  if (backendIdentity) {
    const identityMatches = byBackendIdentity.get(backendIdentity) || [];
    if (identityMatches.length === 1) return identityMatches[0];
    if (identityMatches.length > 1) return undefined;
  }
  const actionKey = text(action.actionKey);
  const statusKey = actionKey.startsWith('btn.') ? actionKey : `btn.${actionKey}`;
  return store.buttonStatusById.get(action.actionId)
    || (actionKey ? store.buttonStatusById.get(actionKey) : undefined)
    || (actionKey ? store.buttonStatusById.get(statusKey) : undefined);
}


function presentAction(
  action: ContractV2ActionRule,
  status: ContractV2ButtonStatus | undefined,
  mode: CanonicalFormRenderMode,
  identityUnique: boolean,
  values: ContractV2Dictionary,
  workflowContract: ContractV2Dictionary,
  stateDerivedStatus: boolean,
  recordPersisted: boolean | undefined,
  wizardCreateMode: boolean,
): CanonicalFormAction {
  const profiles = (action.visibleProfiles || ['create', 'edit', 'readonly'])
    .filter((profile): profile is CanonicalFormRenderMode => ['create', 'edit', 'readonly'].includes(profile));
  const explicitAuthority = identityUnique
    && Boolean(status)
    && typeof status?.visible === 'boolean'
    && typeof status?.disabled === 'boolean'
    && action.entitlementEvaluated === true
    && typeof action.allowed === 'boolean'
    && typeof action.enabled === 'boolean'
    && typeof action.disabled === 'boolean'
    && (!status?.backendIdentity || status.backendIdentity === text(action.backendIdentity));
  const resolveFieldValue = (field: string) => values[field];
  const invisibleModifier = declaredVisibilityModifier(action);
  const disabledModifier = Object.prototype.hasOwnProperty.call(action.modifiers || {}, 'disabled')
    ? action.modifiers?.disabled
    : action.modifiers?.readonly;
  const explicitBusinessStateDenial = explicitAuthority
    && action.authorizationAllowed === true
    && action.businessAvailable === false
    && Boolean(text(action.reasonCode || action.reasonMessage));
  const definitionInvisible = !explicitBusinessStateDenial
    && evaluateNativeModifierValue(invisibleModifier, resolveFieldValue);
  const definitionDisabled = evaluateNativeModifierValue(disabledModifier, resolveFieldValue);
  // A state-derived button status is recomputed from the declared visibility
  // modifier against live form values; every other status stays authoritative.
  const statusVisibilityDenied = status?.visible === false && !stateDerivedStatus && !explicitBusinessStateDenial;
  const statusDisabledDenied = status?.disabled === true && !stateDerivedStatus;
  // A declared actor-authorization or business-availability deny is honoured
  // directly, not just through the producer's folded allowed/enabled/disabled.
  const authorizationDenied = action.authorizationAllowed === false;
  const declaredDenial = declaredActionAuthorityDenial(action);
  const declaredAuthority = declaredDenial === '';
  const allowed = declaredAuthority && explicitAuthority && action.allowed === true;
  const enabled = declaredAuthority && action.enabled === true && action.disabled !== true
    && !statusDisabledDenied && !definitionDisabled;
  if (!text(action.actionId) || !text(action.backendIdentity)) {
    throw new Error('CANONICAL_FORM_ACTION_REFERENCE_MISSING');
  }
  const presented: CanonicalFormAction = {
    key: action.actionKey || action.actionId,
    label: text(action.label || action.actionKey || action.actionId),
    icon: text(action.presentation?.icon),
    tier: actionTier(action),
    visible: explicitAuthority
      && !authorizationDenied
      && !definitionInvisible
      && profiles.includes(mode)
      && !statusVisibilityDenied
      && !(mode === 'readonly' && (action.actionSemantics || normalizeActionSemantics(action))?.kind === 'persistence'),
    enabled: allowed && enabled,
    reasonCode: text(stateDerivedStatus ? '' : status?.reasonCode || action.reasonCode) || declaredDenial
      || (!allowed || !enabled ? 'ACTION_NOT_ALLOWED' : ''),
    reasonMessage: stateDerivedStatus ? undefined : text(status?.reasonMessage || action.reasonMessage),
    visibleProfiles: profiles,
    safety: Object.freeze({ ...(action.actionSafety || {}) }),
    actionRef: action,
  };
  const button = asDict(action.button);
  const availability = resolveWorkflowActionAvailability(workflowContract, {
    actionKey: action.actionKey,
    methodName: text(button.name || button.method),
    backendIdentity: action.backendIdentity,
  });
  // The projected native workflow row mirrors the Action and Status facts.
  // On a live form those same facts already follow the current modifier values.
  const nativeOccurrence = availability.kind === 'managed' && availability.row?.nativeOccurrence === true;
  const settled = nativeOccurrence || (!presented.enabled && !['', 'OK', 'ACTION_NOT_ALLOWED'].includes(presented.reasonCode)) || availability.kind === 'unmanaged' || (availability.kind === 'managed' && availability.enabled)
    ? presented
    : {
      ...presented,
      enabled: false,
      reasonCode: availability.reasonCode || 'WORKFLOW_ACTION_NOT_AVAILABLE',
      reasonMessage: availability.kind === 'managed' && availability.row
        ? availability.message
        : '',
    };
  if (!settled.reasonMessage) delete settled.reasonMessage;
  // A declared record action cannot run before the record exists.  Presenting it
  // as enabled would promise an action no adapter can execute yet, so it stays
  // visible with an explicit reason and turns executable once the draft is saved.
  const wizardPrimaryFooter = wizardCreateMode
    && actionTier(action) === 'primary'
    && text(asDict(action.presentation).region) === 'footer';
  if (
    recordPersisted === false
    && settled.enabled
    && actionRequiresPersistedRecord(action)
    && !wizardPrimaryFooter
  ) {
    return { ...settled, enabled: false, reasonCode: 'ACTION_REQUIRES_SAVED_RECORD' };
  }
  return settled;
}

export function presentContractV2Form(
  store: ContractV2NormalizedStore,
  mode: CanonicalFormRenderMode,
  runtimeValues?: ContractV2Dictionary,
  context?: {
    recordPersisted?: boolean;
    resolvedModifierValues?: ContractV2Dictionary;
    feedbackEvaluations?: ReadonlyMap<string, FeedbackEvaluationOverride>;
  },
): CanonicalFormRenderModel {
  const recordPersisted = context?.recordPersisted;
  const snapshot = store.snapshot;
  const structure = snapshot.formStructureContract;
  if (structure && structure.presentationMode !== 'task' && structure.presentationMode !== 'workspace') {
    throw new Error('CANONICAL_FORM_PRESENTATION_MODE_MISSING');
  }
  const presentationMode: CanonicalFormPresentationMode = structure ? structure.presentationMode : 'workspace';
  const resolveSelectorStatus = createSelectorStatusResolver(store);
  const authoritativeFieldLabels = formStructureFieldLabels(structure);
  const contractValues = Object.keys(snapshot.dataContract.mainData).length
    ? snapshot.dataContract.mainData
    : store.primaryDataSource || {};
  const globalStatus = snapshot.statusContract.globalStatus;
  const pageVisible = bool(globalStatus.pageVisible, true);
  const pageAuth = text(globalStatus.pageAuth);
  const pageAuthLevel = normalizeContractAuthLevel(pageAuth);
  const pageCanEdit = mode !== 'readonly' && contractAuthLevelGrantsEdit(pageAuthLevel);
  const actionIdentityCounts = new Map<string, number>();
  const actionIdCounts = new Map<string, number>();
  const buttonStatusByBackendIdentity = new Map<string, ContractV2ButtonStatus[]>();
  snapshot.actionContract.actionRuleList.forEach((action) => {
    const identity = text(action.backendIdentity);
    const actionId = text(action.actionId);
    if (identity) actionIdentityCounts.set(identity, (actionIdentityCounts.get(identity) || 0) + 1);
    if (actionId) actionIdCounts.set(actionId, (actionIdCounts.get(actionId) || 0) + 1);
  });
  snapshot.statusContract.buttonStatus.forEach((status) => {
    const identity = text(status.backendIdentity);
    if (!identity) return;
    buttonStatusByBackendIdentity.set(identity, [
      ...(buttonStatusByBackendIdentity.get(identity) || []),
      status,
    ]);
  });
  const runtimeValuesMerged = context?.resolvedModifierValues
    ?? resolveContractV2ModifierValues(store, runtimeValues);
  const wizardCreateMode = mode === 'create'
    && text(snapshot.runtimeContract?.interactionMode) === 'wizard';
  const stateDerivedKeys = new Set<string>();
  const allActions = snapshot.actionContract.actionRuleList.map((action) => {
    const status = actionStatus(store, action, buttonStatusByBackendIdentity);
    const stateDerivedStatus = resolveStateDerivedStatus(action, status, runtimeValuesMerged);
    if (stateDerivedStatus) stateDerivedKeys.add(action.actionKey || action.actionId);
    return presentAction(
      action,
      status,
      mode,
      actionIdentityCounts.get(text(action.backendIdentity)) === 1
        && actionIdCounts.get(text(action.actionId)) === 1,
      runtimeValuesMerged,
      snapshot.workflowContract || {},
      stateDerivedStatus,
      recordPersisted,
      wizardCreateMode,
    );
  });
  const visibleActions = allActions.filter((action) => action.visible);
  const actionsByIdentity = new Map(visibleActions.map((action) => [text(action.actionRef.backendIdentity), action]));
  const actionsByNativeOccurrence = new Map(visibleActions.flatMap((action) => {
    const nativeIdentity = asDict(action.actionRef.nativeIdentity);
    const key = [
      text(nativeIdentity.kind), text(nativeIdentity.name),
      text(nativeIdentity.nativeLocator),
      String(Number(nativeIdentity.occurrenceIndex || 0)),
    ].join('|');
    return key !== '|||0' ? [[key, action] as const] : [];
  }));
  const nodes = snapshot.layoutContract.containerTree.map((container, index) => (
    presentNode(
      container, declaredZoneRole(container) ?? 'primary', index, store, contractValues, runtimeValues, mode, presentationMode, pageCanEdit,
      pageVisible, contractAuthLevelDeniesAccess(pageAuthLevel), false, actionsByIdentity, actionsByNativeOccurrence, authoritativeFieldLabels, structure,
      snapshot.pageInfo.clientType, snapshot.pageInfo.contractVersion, '', runtimeValuesMerged, resolveSelectorStatus,
    )
  ));
  const explicitNodes = projectNodeComponents(snapshot, context?.feedbackEvaluations);
  function bindExplicitNodes(node: CanonicalFormNode) {
    const presentation = explicitNodes.presentations.get(node.nodeId);
    node.nativePresentation = Object.freeze({...node.nativePresentation,
      ...(presentation ? {nodeComponent: presentation} : {}),
      feedbackContentOwned: explicitNodes.ownedContent.has(node.nodeId) && !presentation});
    if (presentation?.visibilityOwner === 'feedback_evaluation') {
      node.visible = Boolean(presentation.parentVisible) && presentation.visible;
    } else if (presentation) {
      node.visible = node.visible && presentation.visible;
    }
    node.children.forEach(bindExplicitNodes);
  }
  nodes.forEach(bindExplicitNodes);
  const actionCandidates = allActions.filter((action) => (
    action.visible
    &&
    isFormActionBarAction(action.actionRef)
  ));
  const primaryWinnerIdentity = text(asDict(snapshot.actionContract.primaryResolution).winner);
  const retainedActions = retainAuthoritativeActionOccurrences(actionCandidates, primaryWinnerIdentity);
  const contractPrimaries = retainedActions.filter((action) => (
    action.visible && action.enabled && action.tier === 'primary'
  ));
  const clientResolvedPrimaries = contractPrimaries.filter((action) => stateDerivedKeys.has(action.key));
  // Client-side state re-evaluation may reveal a state-dependent action, but it
  // may not introduce a second effective primary: the contract's fetch-time
  // primary (resolved against the state the producer could see) stays dominant
  // and the revealed action keeps its function as a secondary entry.
  const demotedKeys = new Set<string>();
  if (contractPrimaries.length > 1 && clientResolvedPrimaries.length) {
    const contractOwnedPrimaries = contractPrimaries.length - clientResolvedPrimaries.length;
    (contractOwnedPrimaries ? clientResolvedPrimaries : clientResolvedPrimaries.slice(1))
      .forEach((action) => demotedKeys.add(action.key));
  }
  const actions = demotedKeys.size
    ? retainedActions.map((action) => (demotedKeys.has(action.key) ? { ...action, tier: 'secondary' as const } : action))
    : retainedActions;
  const primaryCount = actions.filter((action) => action.visible && action.enabled && action.tier === 'primary').length;
  if (primaryCount > 1) throw new Error('CANONICAL_FORM_MULTIPLE_PRIMARY_ACTIONS');
  return {
    identity: {
      pageId: snapshot.pageInfo.pageId,
      sceneKey: snapshot.pageInfo.sceneKey,
      model: snapshot.pageInfo.model,
      viewType: snapshot.pageInfo.viewType,
      mode,
      presentationMode,
      bodyStructureAuthority: structure?.structureAuthority === 'container_tree' ? 'containerTree' : 'compatibility',
      sourceContractSha256: snapshot.meta.lifecycle.integrity.contractSha256,
      recordTitleField: text(snapshot.dataContract.dataMeta?.recordIdentity?.titleField),
    },
    shell: {
      title: text(structure?.navigation.title) || snapshot.pageInfo.pageName,
      pageVisible,
      pageAuth,
      reasonCode: text(globalStatus.reasonCode),
    },
    actionBar: actions,
    zones: {
      primary: nodes.filter((node) => node.zoneRole === 'primary'),
      subordinate: nodes.filter((node) => node.zoneRole === 'subordinate'),
    },
    responsive: {
      adaptMode: snapshot.layoutContract.adaptMode,
      layoutHints: Object.freeze({ ...snapshot.layoutContract.layoutHints }),
    },
    componentTokens: Object.freeze({}),
  };
}
