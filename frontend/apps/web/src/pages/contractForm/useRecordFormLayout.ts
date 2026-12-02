/* eslint-disable @typescript-eslint/no-explicit-any */
import { computed, watch, type ComputedRef, type Ref } from 'vue';
import type { ContractV2NormalizedStore } from '../../app/contracts/v2';
import type { NativeFormLayoutNode } from '../../components/template/NativeFormTreeRenderer.vue';
import { buildRuntimeFieldStates } from '../../app/modifierEngine';
import { contractGapError } from '../../app/contract/contractGap';
import { resolveNativeContainerStateDerivedStatus } from '../../app/presentation/actionRuleDerivation';
import { resolveOccurrenceAuthVerdict } from '../../app/contract/contractAuthLevel';
import {
  collectContractV2FieldStatusByCode, resolveContractV2ContainerTree, resolveContractV2FormFieldMap, resolveContractV2MainData, resolveContractV2ModifierValues, resolveContractV2WorkflowContract,
} from '../../app/contracts/v2';
import {
  applyNativeFieldOrderPreview as applyNativeFieldOrderPreviewFromTree,
  collectFormDataFieldNames, collectNativeFavoriteFieldNames, collectNativeFormDesignFields,
  collectNativeVisibleFieldNames, collectNativeVisibleFieldOrder, collectNativeVisibleSectionTitles,
  countNativeNodesByType, evaluateNativeModifierValue as evaluateNativeModifierValueWithResolver,
  filterVisibleNativeLayoutNodes as filterVisibleNativeLayoutNodesFromTree,
  isNativeActionVisible, isNativeFieldVisible as isNativeFieldVisibleFromNativeLayout,
  isNativeLayoutNodeVisible as isNativeLayoutNodeVisibleFromNativeLayout,
  normalizeContractV2ContainersForNativeForm as normalizeContractV2ContainersForNativeFormFromTree,
  resolveDeclaredModifierFieldValue,
  resolveNativeButtonLabel as resolveNativeButtonLabelFromNode, resolveNativeFormRootColumns,
  resolveNativeOccurrenceBehavior, resolveStatusFieldSuppression, nativeModifierValue,
  type NativeLayoutLikeNode, type FieldSemanticMeta,
} from './nativeLayoutUtils';
import {
  normalizeNativeFormStatusbar,
  normalizeWorkflowPhaseStatusbar,
  resolveStatusbarSelectionValue,
  selectNativeStatusbarOccurrence,
} from './workflowContract';
import type { NativeStatusbarVm } from './types';
import {
  fieldGroupTitleMatches, isReadableFieldGroupTitle, layoutHasReadableFieldGroups,
  mergeLowCodeLayoutWithRuntimeGroupShells, normalizeFieldGroupTitle,
} from './formConfigHelpers';

export function useRecordFormLayout(context: {
  v2ContractStore: Ref<ContractV2NormalizedStore | null>;
  contractVisibleFields: ComputedRef<string[]>; onchangeModifiersPatch: Ref<Record<string, Record<string, unknown>>>;
  modifierValues?: () => Record<string, unknown>;
  resolvedModifierValues?: () => Record<string, unknown>;
  formData: Record<string, unknown>; isQuickIntakeMode: ComputedRef<boolean>;
  contractFieldLabel: (name: string) => string; fieldSemanticMeta: (name: string) => FieldSemanticMeta;
  showHud: ComputedRef<boolean>; advancedExpanded: Ref<boolean>; coreFieldNames: ComputedRef<string[]>;
  advancedFieldNames: ComputedRef<string[]>; renderProfile: ComputedRef<string>; recordId: ComputedRef<number | null>;
  isContractFieldOrderEditable: ComputedRef<boolean>; fieldOrderDraft: Ref<string[]>; fieldOrderPreviewActive: Ref<boolean>;
  changedFieldGroupDraft: () => Record<string, string>; fieldMoveTargetDraft: Record<string, string>;
  fieldGroupBase: Ref<Record<string, string>>; fieldGroupDraft: Record<string, string>;
  effectiveGroupVisible: (title: string) => boolean; lowCodeFormLayoutBase: Ref<NativeLayoutLikeNode[]>;
  nativeLayoutVisibilityRevision: Ref<number>; nativeFormDesignFieldKeys: Ref<string[]>;
  nativeFormDesignFieldLabels: Ref<Record<string, string>>; formLayoutColumnsDraft: Ref<1|2|3>;
  fieldVisibilityDraft: Record<string, boolean>; contractActionFromNativeRow: (row: Record<string, unknown>) => unknown;
  policyContext: ComputedRef<any>; rights: ComputedRef<{create:boolean;write:boolean}>;
  markFieldChanged: (name: string) => void;
  layoutNodes: () => Array<{kind:string;name:string}>;
}) {
  const nativeNodeIdentity = (node: NativeFormLayoutNode | undefined) => {
    if (!node) return '';
    const source = node as Record<string, unknown>;
    const attrs = source.attributes && typeof source.attributes === 'object' && !Array.isArray(source.attributes)
      ? source.attributes as Record<string, unknown> : {};
    return String(
      source.containerId || source.nodeId || source.widgetId || source.nativeLocator
      || attrs.canonicalNodeId || attrs.nativeLocator || '',
    ).trim();
  };
  const formFields = computed(() => resolveContractV2FormFieldMap(context.v2ContractStore.value));
  const fieldModifierMap = computed<Record<string, Record<string, unknown>>>(() => {
    const output: Record<string, Record<string, unknown>> = {};
    const fromStore = collectContractV2FieldStatusByCode(context.v2ContractStore.value);
    Object.entries(fromStore).forEach(([name, status]) => {
      output[name] = { ...(output[name] || {}), ...(status.visible === false ? { invisible: true } : {}),
        ...(status.readonly === true || status.disabled === true ? { readonly: true } : {}),
        ...(status.required === true ? { required: true } : {}) };
    });
    return output;
  });
  const runtimeFieldStates = computed(() => {
    const contractNames = Array.from(context.v2ContractStore.value?.widgetsByFieldCode.keys() || []);
    return buildRuntimeFieldStates({
      fieldNames: Array.from(new Set([...Object.keys(formFields.value), ...contractNames])),
      fieldModifiers: fieldModifierMap.value, modifierPatch: context.onchangeModifiersPatch.value,
      values: context.formData,
    });
  });
  const runtimeState = (name: string) => runtimeFieldStates.value[name] || { invisible:false, readonly:false, required:false };
  /**
   * The contract publishes the authoritative verdict for every declared node:
   * fields on `statusContract.widgetStatus` (keyed by widgetId), declared action
   * buttons on `statusContract.buttonStatus` (keyed by the occurrence-bound
   * `backendIdentity`), and structural containers on
   * `statusContract.containerStatus` (keyed by containerId).  The renderer must
   * consume that verdict; it must not fail closed on a node the contract has
   * already decided, otherwise a visible declared action disappears from the
   * product surface just because the node carries no widgetId.
   */
  const runtimeOccurrenceState = (node: NativeFormLayoutNode) => {
    const source = node as Record<string, unknown>;
    const widgetId = String(source.widgetId || '').trim();
    const nativeLocator = String(source.nativeLocator || '').trim();
    const occurrenceIndex = Number(source.occurrenceIndex || 0);
    const isOccurrence = Boolean(nativeLocator && Number.isInteger(occurrenceIndex) && occurrenceIndex > 0);
    if (!isOccurrence) return runtimeState(String(node.name || '').trim());
    const store = context.v2ContractStore.value;
    const action = source.action && typeof source.action === 'object' && !Array.isArray(source.action)
      ? source.action as Record<string, unknown> : {};
    const attributes = source.attributes && typeof source.attributes === 'object' && !Array.isArray(source.attributes)
      ? source.attributes as Record<string, unknown> : {};
    const backendIdentity = String(
      action.backendIdentity || action.backend_identity
      || source.backendIdentity || source.backend_identity
      || attributes.backendIdentity || attributes.backend_identity || '',
    ).trim();
    const containerId = String(source.containerId || source.container_id || '').trim();
    const widgetStatus = widgetId ? store?.widgetStatusById.get(widgetId) : undefined;
    const buttonStatus = !widgetStatus && backendIdentity
      ? store?.buttonStatusByBackendIdentity.get(backendIdentity) : undefined;
    const containerStatus = !widgetStatus && !buttonStatus && containerId
      ? store?.containerStatusById.get(containerId) : undefined;
    const status = widgetStatus || buttonStatus || containerStatus;
    if (!status) return { invisible:true, visible:false, readonly:true, required:true, disabled:true, reasonCode:'V2_OCCURRENCE_STATUS_MISSING' };
    const name = String(node.name || '').trim();
    const runtimePatch = context.onchangeModifiersPatch.value[name] || {};
    const liveSource = { ...source, modifiers: { ...((source.modifiers as Record<string, unknown>) || {}), ...runtimePatch } };
    const live = resolveNativeOccurrenceBehavior(liveSource, evaluateNativeModifierValue);
    const reasonCode = String(status.reasonCode || '').trim();
    const unresolved = /UNRESOLVED|UNSUPPORTED|INVALID|MISSING/.test(reasonCode);
    // Field-level authority (auth/readonly/required) exists only on a field
    // widget verdict.  A button or container verdict carries none, so it must
    // not be read as one: doing so would turn a declared visible action into a
    // disabled/required field state.
    const declaredAuthority = Boolean(widgetStatus);
    // T5: consume the declared auth enum (none/read/edit/admin) on the real
    // occurrence path; admin implies edit.  A missing/illegal level is a
    // contract gap that fails closed instead of silently becoming readonly.
    const authority = resolveOccurrenceAuthVerdict({
      hasWidgetVerdict: declaredAuthority,
      auth: widgetStatus?.auth,
      statusDisabled: status.disabled === true,
      unresolved,
    });
    const blocked = authority.blocked;
    // Only a structural container's resolved native predicate is draft state.
    // Widget auth, disabled/unknown verdicts and static visibility stay binding.
    const liveContainerVisibility = resolveNativeContainerStateDerivedStatus(
      String(source.type || source.containerType || '').trim().toLowerCase(),
      nativeModifierValue(liveSource, 'invisible'), containerStatus,
      context.resolvedModifierValues?.()
        ?? resolveContractV2ModifierValues(store, context.modifierValues?.() ?? context.formData),
    );
    const invisible = blocked ? true : Boolean(live.invisible
      || (status.visible === false && !liveContainerVisibility));
    return { invisible, visible:!invisible,
      readonly:Boolean(live.readonly||(declaredAuthority && widgetStatus?.readonly)||authority.readonly||blocked),
      required:Boolean(live.required||(declaredAuthority && widgetStatus?.required)||blocked),
      disabled:Boolean(authority.readonly||blocked), reasonCode };
  };
  const isFieldVisible = (name: string) => {
    if (nativeStatusbar.value.field === String(name || '').trim()) return false;
    const semantic = context.fieldSemanticMeta(name);
    if ((semantic.technical || semantic.semantic_type === 'technical') && !context.showHud.value) return false;
    if (semantic.surface_role === 'hidden' && !context.showHud.value) return false;
    if (runtimeState(name).invisible) return false;
    if (context.contractVisibleFields.value.length && !context.contractVisibleFields.value.includes(name)) return false;
    if (semantic.surface_role === 'core') return true;
    if (semantic.surface_role === 'advanced') return context.advancedExpanded.value;
    const core = context.coreFieldNames.value; const advanced = context.advancedFieldNames.value;
    if (!core.length && !advanced.length) return true;
    if (core.includes(name)) return true;
    if (advanced.includes(name)) return context.advancedExpanded.value;
    if (!core.length) return true;
    return context.renderProfile.value !== 'create';
  };
  const filterVisibleNativeLayoutNodes = (nodes: NativeFormLayoutNode[]) => filterVisibleNativeLayoutNodesFromTree({
    nodes, isNodeVisible: isNativeLayoutNodeVisible, groupVisibilityEditable: context.isContractFieldOrderEditable.value,
    normalizeGroupTitle: normalizeFieldGroupTitle, isGroupVisible: context.effectiveGroupVisible,
    // Formal rendering prunes emptied containers; the designer canvas keeps
    // empty groups as drop targets, so pruning is disabled while editing.
    pruneEmptyContainers: !context.isContractFieldOrderEditable.value,
  });
  const applyNativeFieldOrderPreview = (nodes: NativeFormLayoutNode[]) => applyNativeFieldOrderPreviewFromTree({
    nodes, fieldOrder: context.fieldOrderDraft.value, movedGroups: context.changedFieldGroupDraft(),
    moveTargetDraft: context.fieldMoveTargetDraft, normalizeGroupTitle: normalizeFieldGroupTitle,
    isReadableGroupTitle: isReadableFieldGroupTitle, groupTitleMatches: fieldGroupTitleMatches,
    baseGroupTitleForField: (name) => context.fieldGroupBase.value[name] || context.fieldGroupDraft[name] || '',
  });
  const runtimeNativeFormLayoutNodes = () => {
    const storeContainers = resolveContractV2ContainerTree(context.v2ContractStore.value);
    return storeContainers.length
      ? normalizeContractV2ContainersForNativeFormFromTree(storeContainers as unknown as NativeLayoutLikeNode[]) as NativeFormLayoutNode[]
      : [];
  };
  const rawNativeFormLayoutNodes = computed<NativeFormLayoutNode[]>(() => {
    if (context.isContractFieldOrderEditable.value && layoutHasReadableFieldGroups(context.lowCodeFormLayoutBase.value)) {
      return mergeLowCodeLayoutWithRuntimeGroupShells(context.lowCodeFormLayoutBase.value, runtimeNativeFormLayoutNodes()) as NativeFormLayoutNode[];
    }
    return runtimeNativeFormLayoutNodes();
  });
  const baseNativeFormLayoutNodes = computed(() => { void context.nativeLayoutVisibilityRevision.value; return filterVisibleNativeLayoutNodes(rawNativeFormLayoutNodes.value); });
  const nativeFormLayoutNodes = computed(() => context.isContractFieldOrderEditable.value
    && context.fieldOrderPreviewActive.value && context.fieldOrderDraft.value.length
    ? applyNativeFieldOrderPreview(baseNativeFormLayoutNodes.value) : baseNativeFormLayoutNodes.value);
  const useNativeFormTree = computed(() => nativeFormLayoutNodes.value.length > 0);
  const nativeFormRootColumns = computed<1|2|3>(() => context.isContractFieldOrderEditable.value
    ? context.formLayoutColumnsDraft.value : resolveNativeFormRootColumns(nativeFormLayoutNodes.value as NativeLayoutLikeNode[]));
  watch(baseNativeFormLayoutNodes, (nodes) => {
    const {keys,labels}=collectNativeFormDesignFields(nodes as NativeLayoutLikeNode[]);
    context.nativeFormDesignFieldKeys.value=keys; context.nativeFormDesignFieldLabels.value=labels;
  }, {immediate:true});
  const nativeNotebookPageCount=computed(()=>countNativeNodesByType(nativeFormLayoutNodes.value as NativeLayoutLikeNode[],'page'));
  const nativeGroupCount=computed(()=>countNativeNodesByType(nativeFormLayoutNodes.value as NativeLayoutLikeNode[],'group'));
  const nativeVisibleSectionTitles=computed(()=>collectNativeVisibleSectionTitles(nativeFormLayoutNodes.value as NativeLayoutLikeNode[]));
  const nativeVisibleFieldNames=computed(()=>collectNativeVisibleFieldNames(nativeFormLayoutNodes.value as NativeLayoutLikeNode[],(name,node)=>isNativeFieldVisible(name,node as NativeFormLayoutNode)));
  const showNativeDefaultSectionTitle=computed(()=>useNativeFormTree.value&&nativeVisibleFieldNames.value.size>0&&!nativeVisibleSectionTitles.value.length);
  const resolveNativeButtonLabel=(node:NativeFormLayoutNode)=>resolveNativeButtonLabelFromNode(node as NativeLayoutLikeNode,(field)=>context.formData[field]);
  const nativeFavoriteFieldNames=computed(()=>{const names=new Set<string>();collectNativeFavoriteFieldNames(rawNativeFormLayoutNodes.value,names);return names;});
  type CanonicalNativeStatusbar={field:string;states:Array<{value:string;label:string}>;nodeIdentity:string;node:NativeFormLayoutNode|null};
  const canonicalNativeStatusbars=computed<CanonicalNativeStatusbar[]>(()=>{
    const queue=[...(resolveContractV2ContainerTree(context.v2ContractStore.value) as NativeFormLayoutNode[])];
    const occurrences:CanonicalNativeStatusbar[]=[];
    while(queue.length){
      const node=queue.shift() as NativeFormLayoutNode;
      const source=node as Record<string,unknown>;
      const attrs=source.attributes&&typeof source.attributes==='object'&&!Array.isArray(source.attributes)
        ? source.attributes as Record<string,unknown>:{};
      const fieldInfo=source.fieldInfo&&typeof source.fieldInfo==='object'&&!Array.isArray(source.fieldInfo)
        ? source.fieldInfo as Record<string,unknown>:{};
      const field=String(source.name||source.fieldCode||attrs.name||fieldInfo.name||'').trim();
      if(field&&String(attrs.widget||source.widget||fieldInfo.widget||'').trim()==='statusbar'){
        const visible=String(attrs.statusbar_visible||source.statusbarVisible||source.statusbar_visible||fieldInfo.statusbar_visible||'')
          .split(',').map(item=>item.trim()).filter(Boolean);
        const descriptor=formFields.value[field];
        const selection=Array.isArray(descriptor?.selection)
          ? descriptor.selection
          : Array.isArray(fieldInfo.selection) ? fieldInfo.selection as Array<[string,string]> : [];
        const states=(visible.length?visible:selection.map(item=>String(item[0]??'')))
          .map(value=>{const match=selection.find(item=>String(item[0]??'')===value);return {value,label:String(match?.[1]??value)};});
        occurrences.push({field,states,nodeIdentity:nativeNodeIdentity(node),node});
      }
      for(const key of ['children','pages','tabs','nodes','items'] as const){
        const children=source[key];if(Array.isArray(children))queue.push(...children as NativeFormLayoutNode[]);
      }
    }
    if(!occurrences.length){
      const fallback=Object.entries(formFields.value).find(([,descriptor])=>String(descriptor.widget||'').trim()==='statusbar');
      if(fallback){
        const [field,descriptor]=fallback;
        const selection=Array.isArray(descriptor.selection)?descriptor.selection:[];
        occurrences.push({field,states:selection.map(item=>({value:String(item[0]??''),label:String(item[1]??item[0]??'')})),nodeIdentity:'',node:null});
      }
    }
    return occurrences;
  });
  const nativeStatusbar=computed<NativeStatusbarVm>(()=>{
    const main=resolveContractV2MainData(context.v2ContractStore.value);
    const workflow=resolveContractV2WorkflowContract(context.v2ContractStore.value);
    const workflowProjection=normalizeWorkflowPhaseStatusbar(workflow);
    const workflowSelected=selectNativeStatusbarOccurrence(
      canonicalNativeStatusbars.value,
      workflowProjection.visible?workflowProjection.field:'',
    );
    if(workflowProjection.visible&&canonicalNativeStatusbars.value.length&&!workflowSelected){
      throw contractGapError({
        kind:'contract_defect',
        missing:'workflowContract.statusbar.field',
        requiredDeclarationLayer:'P1:smart_construction_core:workflow_contract_service',
      },'workflowContract.statusbar.field conflicts with the native statusbar occurrence');
    }
    const selected=(workflowProjection.visible?workflowSelected:selectNativeStatusbarOccurrence(canonicalNativeStatusbars.value))
      ||{field:'',states:[] as Array<{value:string;label:string}>,nodeIdentity:'',node:null};
    const occurrence=selected.node?runtimeOccurrenceState(selected.node):null;
    if(workflowProjection.visible){
      return occurrence?.invisible?{...workflowProjection,visible:false,readonly:true}:workflowProjection;
    }
    const workflowStatus=workflow.statusbar&&typeof workflow.statusbar==='object'&&!Array.isArray(workflow.statusbar)
      ? workflow.statusbar as Record<string,unknown>:{};
    const workflowReadonly=workflowStatus.field===selected.field&&workflowStatus.readonly===true;
    const status=normalizeNativeFormStatusbar({recordId:context.recordId.value,formView:{statusbar:selected},
      fields:formFields.value,formData:context.formData,mainData:main,
      fieldReadonly:(field)=>occurrence?occurrence.readonly:runtimeState(field).readonly,
      readonly:workflowReadonly||context.renderProfile.value==='readonly'||(context.recordId.value?!context.rights.value.write:!context.rights.value.create),
      fallback:{visible:false,field:'',current:'',states:[],reachedValues:[],readonly:true}});
    return occurrence?.invisible?{...status,visible:false,readonly:true}:status;
  });
  const setStatusbarValue=(value:string)=>{const field=nativeStatusbar.value.field;if(!field||nativeStatusbar.value.readonly)return;
    context.formData[field]=resolveStatusbarSelectionValue(formFields.value[field],value);context.markFieldChanged(field);};
  const nativeStatusbarNodeIdentity=computed(()=>nativeStatusbar.value.field
    ?selectNativeStatusbarOccurrence(canonicalNativeStatusbars.value,nativeStatusbar.value.field)?.nodeIdentity||''
    :'');
  const modifierMainData=()=>context.resolvedModifierValues?.()
    ?? resolveContractV2ModifierValues(context.v2ContractStore.value,context.modifierValues?.() ?? context.formData);
  const evaluateNativeModifierValue=(value:unknown)=>evaluateNativeModifierValueWithResolver(
    value,
    (field)=>resolveDeclaredModifierFieldValue(modifierMainData(),null,field),
  );
  const evaluateNativeActionVisibility=(row:Record<string,unknown>)=>isNativeActionVisible({row,currentState:String(context.formData.state||'').trim(),evaluateModifier:evaluateNativeModifierValue,resolveAction:context.contractActionFromNativeRow});
  function isNativeLayoutNodeVisible(node:NativeFormLayoutNode){const source=node as Record<string,unknown>;if(String(source.nativeLocator||'').trim()&&runtimeOccurrenceState(node).invisible===true)return false;const nodeType=String(source.type||'').trim().toLowerCase();const fieldName=String(source.name||'').trim();if(nodeType==='field'&&fieldName){const semantic=context.fieldSemanticMeta(fieldName);if((semantic.surface_role==='hidden'||semantic.technical)&&!context.showHud.value){return false;}}return isNativeLayoutNodeVisibleFromNativeLayout({node,editable:context.isContractFieldOrderEditable.value,evaluateModifier:evaluateNativeModifierValue,normalizeGroupTitle:normalizeFieldGroupTitle,isGroupVisible:context.effectiveGroupVisible,isFieldVisibleInDraft:(name)=>Object.prototype.hasOwnProperty.call(context.fieldVisibilityDraft,name)?context.fieldVisibilityDraft[name]:undefined,resolveAction:context.contractActionFromNativeRow});}
  function isNativeFieldVisible(name:string,node?:NativeFormLayoutNode){const statusField=resolveStatusFieldSuppression({hasNode:Boolean(node),nodeIdentity:nativeNodeIdentity(node),statusbarNodeIdentity:nativeStatusbarNodeIdentity.value,statusbarField:nativeStatusbar.value.field});return isNativeFieldVisibleFromNativeLayout({name,node,statusField,showHud:context.showHud.value,renderProfile:context.renderProfile.value,isNodeVisible:(item)=>isNativeLayoutNodeVisible(item as NativeFormLayoutNode),resolveDescriptor:(field,item)=>item?(item as any).descriptor||formFields.value[field]:formFields.value[field],resolveFieldLabel:context.contractFieldLabel,semantic:context.fieldSemanticMeta,runtimeState:(field)=>node?runtimeOccurrenceState(node):runtimeState(field),evaluatePolicy:(_field,descriptor)=>({visible:true,required:Boolean(descriptor?.required),readonly:Boolean(descriptor?.readonly)})});}
  const isWritableFieldVisible=(name:string)=>useNativeFormTree.value?nativeVisibleFieldNames.value.has(String(name||'').trim()):isFieldVisible(name);
  const currentNativeFieldOrder=()=>collectNativeVisibleFieldOrder(nativeFormLayoutNodes.value as NativeLayoutLikeNode[],(name,node)=>isNativeFieldVisible(name,node as NativeFormLayoutNode));
  const ensureFieldOrderDraftStartsFromCurrentLayout=()=>{if(!useNativeFormTree.value||context.fieldOrderPreviewActive.value)return;const current=currentNativeFieldOrder();if(!current.length)return;const known=new Set(current);context.fieldOrderDraft.value=[...current,...context.fieldOrderDraft.value.filter(name=>name&&!known.has(name))];};
  const formDataFieldNames=()=>{const main=resolveContractV2MainData(context.v2ContractStore.value);return collectFormDataFieldNames({fields:formFields.value,rawNativeLayoutNodes:rawNativeFormLayoutNodes.value as NativeLayoutLikeNode[],layoutFieldNames:context.layoutNodes().filter(node=>node.kind==='field').map(node=>node.name),visibleFields:context.contractVisibleFields.value,statusField:nativeStatusbar.value.field,mainData:main});};
  return {baseNativeFormLayoutNodes,currentNativeFieldOrder,ensureFieldOrderDraftStartsFromCurrentLayout,evaluateNativeActionVisibility,evaluateNativeModifierValue,fieldModifierMap,formDataFieldNames,isFieldVisible,isNativeFavoriteField:(name:string)=>nativeFavoriteFieldNames.value.has(String(name||'').trim()),isNativeFieldVisible,isNativeLayoutNodeVisible,isWritableFieldVisible,nativeFormLayoutNodes,nativeFormRootColumns,nativeGroupCount,nativeNotebookPageCount,nativeStatusbar,nativeStatusbarNodeIdentity,nativeVisibleFieldNames,nativeVisibleSectionTitles,rawNativeFormLayoutNodes,resolveNativeButtonLabel,runtimeFieldStates,runtimeNativeFormLayoutNodes,runtimeOccurrenceState,runtimeState,setStatusbarValue,showNativeDefaultSectionTitle,useNativeFormTree};
}
