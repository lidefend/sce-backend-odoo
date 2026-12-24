/* eslint-disable prefer-const */
import { computed, type ComputedRef, type Ref } from 'vue';
import { contractGapError } from '../../app/contract/contractGap';
import type { FieldDescriptor } from '@sc/schema';
import {
  collectContractV2FieldContainerStatusByCode,
  resolveContractV2FormFieldMap,
  resolveContractV2ValueSource,
  type ContractV2NormalizedStore,
} from '../../app/contracts/v2';
import type { NativeFormLayoutNode } from '../../components/template/NativeFormTreeRenderer.vue';
import type { FormSectionFieldSchema } from '../../components/template/formSection.types';
import { createFormSectionFieldSchemaBuilder } from '../../components/template/formSection.adapter';
import { resolveInputPlaceholder } from '../../components/template/placeholder.mapper';
import { mapDescriptorSelectionOptions, mapRelationOptions } from '../../components/template/option.mapper';
import {
  applyReadonlyFieldValues, buildLegacyLayoutNodes, buildNativeFieldSchemas, nativeFieldPresentation,
  isStaticTruthyModifier,
  nativeNodeFieldDescriptor as nativeNodeFieldDescriptorFromNode,
  type NativeLayoutLikeNode,
} from './nativeLayoutUtils';
import { selectFieldErrorsForTarget, type BusinessFieldError } from '../../app/businessValidationError';
import { fieldType } from './fieldUtils';
// 主从关系（one2many）每页记录数是契约声明事实（relation_entry.page_size），
// 由 relationDescriptor 原样投影，渲染层严格消费，前端不再自造默认值。
import { relationEntry } from './relationDescriptor';
import type { LayoutNode, LowCodeFieldSize, RelationOption } from './types';

export function resolveRecordFormFieldWidget(descriptor: FieldDescriptor): string {
  const canonical = String(descriptor.widgetType || '').trim().toLowerCase();
  if (canonical) return canonical;
  return String((descriptor as Record<string, unknown>).widget || '').trim().toLowerCase();
}

export function resolveRecordFormFieldWidgetSemantics(
  descriptor: FieldDescriptor,
): Record<string, unknown> {
  const value = (descriptor as Record<string, unknown>).widgetOptions;
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

export function useRecordFormFieldSchemas(context: {
  contract: Ref<unknown>; v2ContractStore: Ref<ContractV2NormalizedStore|null>;
  nativeFormLayoutNodes: ComputedRef<NativeFormLayoutNode[]>; isNativeFieldVisible:(name:string,node?:NativeFormLayoutNode)=>boolean;
  isNativeLayoutNodeVisible:(node:NativeFormLayoutNode)=>boolean; runtimeState:(name:string)=>{readonly:boolean;required:boolean};
  recordId:ComputedRef<number|null>; rights:ComputedRef<{create:boolean;write:boolean}>;
  contractFieldLabel:(name:string)=>string; isContractFieldOrderEditable:ComputedRef<boolean>;
  effectiveFieldSize:(name:string)=>LowCodeFieldSize; rememberFormConfigFieldLabel:(name:string,label:string)=>void;
  fieldOrderPreviewActive:Ref<boolean>; fieldOrderDraft:Ref<string[]>; formData:Record<string,unknown>;
  isFieldVisible:(name:string)=>boolean; contractVisibleFields:ComputedRef<string[]>; coreFieldNames:ComputedRef<string[]>;
  advancedFieldNames:ComputedRef<string[]>; evaluatePolicyContext:ComputedRef<unknown>;
  runtimeFieldStates:ComputedRef<Record<string,{invisible:boolean;readonly:boolean;required:boolean}>>;
  validationErrors:Ref<string[]>;
  validationFieldErrors:Ref<Record<string,BusinessFieldError>>; model:ComputedRef<string>;
  canQuickCreateRelation?:(name:string,key:string|undefined)=>boolean;
  relationOptionsForField:(name:string,occurrenceKey?:string)=>RelationOption[]; relationCreateMode:(descriptor?:FieldDescriptor)=>'none'|'quick'|'page'|'dialog';
  relationInlineCreate:(descriptor?:FieldDescriptor)=>{enabled:boolean;createOnNoMatch:boolean;nameField:string;match?:string};
  relationKeyword:(name:string,occurrenceKey?:string)=>string; canOpenRelationRecordForm:(name:string,descriptor?:FieldDescriptor)=>boolean;
  relationUiLabel:(descriptor:FieldDescriptor|undefined,key:string,fallback?:string)=>string;
  inputFieldValue:(name:string)=>string; many2oneValue:(name:string)=>string;
  toDateInputValue:(value:unknown)=>string; toDatetimeInputValue:(value:unknown)=>string;
  evaluateNativeModifierValue:(value:unknown)=>boolean;
  runtimeOccurrenceState:(node:NativeFormLayoutNode)=>Record<string,unknown>;
}) {
  const formFields = computed(() => resolveContractV2FormFieldMap(context.v2ContractStore.value) as Record<string, FieldDescriptor>);
  const nativeNodeFieldDescriptor=(node:NativeFormLayoutNode,fallback?:FieldDescriptor)=>nativeNodeFieldDescriptorFromNode(node as NativeLayoutLikeNode,fallback,context.contractFieldLabel);
  const nativeLayoutNodeToFieldNode=(node:NativeFormLayoutNode,index:number):LayoutNode|null=>{
    const name=String(node?.name||'').trim(); if(!name||!context.isNativeFieldVisible(name,node))return null;
    const source=node as Record<string,unknown>; const widgetId=String(source.widgetId||'').trim();
    const strictWidget=context.v2ContractStore.value?.widgetsById.get(widgetId);
    const strictDescriptor=strictWidget?.fieldDescriptor as FieldDescriptor|undefined;
    const nativeLocator=String(source.nativeLocator||'').trim();
    const occurrenceIndex=Number(source.occurrenceIndex||0);
    const isOccurrence=Boolean(nativeLocator&&Number.isInteger(occurrenceIndex)&&occurrenceIndex>0);
    const descriptor=nativeNodeFieldDescriptor(node,strictDescriptor||formFields.value[name]);
    if(!descriptor||isOccurrence&&!strictDescriptor)return null;
    const state=context.runtimeOccurrenceState(node);
    // Dynamic modifiers arrive as formal AST objects and must be evaluated by
    // runtimeState. Treating the object itself as truthy makes every conditional
    // readonly/required expression permanent.
    const nativeReadonly=isStaticTruthyModifier(source.readonly);
    const nativeRequired=isStaticTruthyModifier(source.required);
    const presentation=nativeFieldPresentation({node:source,descriptor,resolveFieldLabel:context.contractFieldLabel,
      editable:context.isContractFieldOrderEditable.value,effectiveFieldSize:context.effectiveFieldSize});
    context.rememberFormConfigFieldLabel(name,presentation.label);
    return {key:widgetId||`native_field_${name}_${index}`,kind:'field',name,label:presentation.label,
      readonly:Boolean(nativeReadonly||descriptor.readonly||state.readonly||(context.recordId.value?!context.rights.value.write:!context.rights.value.create)),
      required:Boolean(nativeRequired||state.required||descriptor.required),widget:resolveRecordFormFieldWidget(descriptor),
      widgetSemantics:resolveRecordFormFieldWidgetSemantics(descriptor),span:presentation.span,descriptor};
  };
  const v2FieldValue=(name:string)=>{const key=String(name||'').trim();if(!key||!context.v2ContractStore.value?.widgetsByFieldCode.has(key))return{found:false,value:undefined};
    const source=resolveContractV2ValueSource(context.v2ContractStore.value).values;if(!Object.prototype.hasOwnProperty.call(source,key))return{found:false,value:undefined};return{found:true,value:source[key]};};
  let buildSectionFieldSchemas:(fields:LayoutNode[])=>FormSectionFieldSchema[];
  const nativeFieldSchemasForNodes=(nodes:NativeFormLayoutNode[])=>buildNativeFieldSchemas({
    nodes:nodes as NativeLayoutLikeNode[],
    mapNode:(node,index)=>nativeLayoutNodeToFieldNode(node as NativeFormLayoutNode,index),
    buildSchemas:buildSectionFieldSchemas,
    applyReadonlyValues:(schemas)=>applyReadonlyFieldValues(schemas,v2FieldValue,context.formData).map((field)=>{
      const type=String(field.type||'').trim().toLowerCase();
      if (field.readonly && type==='binary') {
        const filenameField=String((field.descriptor as Record<string,unknown>|undefined)?.filename||'').trim();
        const filename=filenameField?String(context.formData[filenameField]||'').trim():'';
        if (filename) return {...field,value:filename};
      }
      if (!field.readonly || type!=='many2one') return field;
      const label=String(context.relationKeyword(field.name)||'').trim();
      const id=Number(context.formData[field.name]||0);
      if (!label||!Number.isFinite(id)||id<=0) return field;
      return {...field,value:[Math.trunc(id),label]};
    }),
    orderActive:context.isContractFieldOrderEditable.value&&context.fieldOrderPreviewActive.value,
    fieldOrder:context.fieldOrderDraft.value,
  });
  const layoutNodes=computed<LayoutNode[]>(()=>{
    // Track every formData value so native field schemas rebuild when a value
    // changes (e.g. a many2one selection must reflect its label in the input;
    // otherwise the rendered control keeps the stale pre-change value).
    void Object.keys(context.formData).map((key)=>context.formData[key]);
    const pageClass = String(context.v2ContractStore.value?.snapshot?.pageComposition?.class || '').trim();
    if (pageClass === 'formal') {
      // Formal pages render from the native container tree; legacy layout nodes
      // must not produce a second visible field projection.
      return [];
    }
    return buildLegacyLayoutNodes({fields:formFields.value,order:[],containerStatus:collectContractV2FieldContainerStatusByCode(context.v2ContractStore.value),visibleFields:context.contractVisibleFields.value,fallbackFieldNames:[...context.coreFieldNames.value,...context.advancedFieldNames.value],readonly:context.recordId.value?!context.rights.value.write:!context.rights.value.create,resolveFieldLabel:context.contractFieldLabel,evaluatePolicy:(_name,descriptor)=>({visible:true,required:Boolean(descriptor?.required),readonly:Boolean(descriptor?.readonly)}),runtimeState:(name)=>context.runtimeFieldStates.value[name]||{invisible:false,readonly:false,required:false}});
  });
  buildSectionFieldSchemas=createFormSectionFieldSchemaBuilder({
    resolveFieldType:(descriptor)=>fieldType(descriptor)||'char',resolveRequired:(field)=>Boolean((field as LayoutNode).required || (field as LayoutNode).descriptor?.required),
    resolveSpan:(field)=>(field as LayoutNode).span,
    resolveRawValue:(name)=>context.formData[name],resolveMany2oneValue:(name)=>{
      // Resolve the many2one input value directly from the reactive formData
      // instead of the relation-hooks closure, which can capture a stale
      // formData reference and keep the rendered control's value frozen.
      const raw=context.formData[name];
      if (raw==null||raw===false) return '';
      if (Array.isArray(raw)) return raw.length?String(raw[0]):'';
      if (typeof raw==='object') return String((raw as {id?:unknown}).id??'');
      return String(raw);
    },
    normalizeDateInputValue:context.toDateInputValue,normalizeDatetimeInputValue:context.toDatetimeInputValue,
    resolveTextInputValue:context.inputFieldValue,resolveInputPlaceholder,
    resolveHelpText:(field)=>String((field.descriptor as Record<string,unknown>|undefined)?.help||'').trim(),
    // A field error is presented from the business ownership the rule reported.
    // It is never recovered by looking for the field label inside a message.
    resolveErrorText:(field)=>selectFieldErrorsForTarget(context.validationFieldErrors.value,{model:context.model.value,recordId:context.recordId.value,fieldCode:(field as LayoutNode).name})[0]?.message||'',
    resolveSelectionOptions:mapDescriptorSelectionOptions,resolveRelationOptions:(name,key)=>mapRelationOptions(context.relationOptionsForField(name,key)),
    resolveOne2manyPageSize:(_name,descriptor)=>relationEntry(descriptor)?.pageSize,
    resolveRelationCreateMode:(name,descriptor,key)=>{
      const mode = context.relationCreateMode(descriptor);
      return mode === 'quick' && context.canQuickCreateRelation?.(name,key) !== true ? 'none' : mode;
    },
    resolveRelationInlineCreate:(name,descriptor,key)=>{
      const inline = context.relationInlineCreate(descriptor);
      return !inline.enabled || context.canQuickCreateRelation?.(name,key) === true ? inline : {...inline, enabled:false};
    },
    resolveRelationTextValue:context.relationKeyword,
    resolveRelationQueryKeyword:context.relationKeyword,
    resolveCanOpenRelationRecord:context.canOpenRelationRecordForm,
    resolveRelationRecordOpenLabel:(_name,descriptor)=>context.relationUiLabel(descriptor,'open_existing','维护当前项'),
    resolveRelationSearchLabel:(_name,descriptor)=>context.relationUiLabel(descriptor,'search_more'),
    resolveRelationCreateLabel:(_name,descriptor)=>{const mode=context.relationCreateMode(descriptor);return mode==='page'||mode==='dialog'?context.relationUiLabel(descriptor,'create_and_edit'):mode==='quick'?context.relationUiLabel(descriptor,'quick_create'):'';},
    resolveRelationInlineCreateLabel:(_name,descriptor,keyword)=>{const template=context.relationUiLabel(descriptor,'inline_create');const label=String(keyword||'').trim();return template.includes('%s')?template.replace('%s',label):template||label;},
    many2oneCreateToken:'__create__',many2oneSearchToken:'__search_more__',many2oneOpenToken:'__open_record__',
  });
  // Use the same occurrence projection as the rendered controls. A flattened
  // descriptor cannot decide whether a particular position is editable.
  function nativeRequiredEditableFieldNames(): string[] | null {
    if (!context.nativeFormLayoutNodes.value.length) return null;
    const names = new Set<string>();
    const visit = (nodes: NativeFormLayoutNode[]) => {
      nodes.forEach((node, index) => {
        if (!context.isNativeLayoutNodeVisible(node)) return;
        const kind = String(node.type || node.containerType || '').toLowerCase();
        if (kind === 'field') {
          const name = String(node.name || '').trim();
          if (name && !context.isNativeFieldVisible(name, node)) return;
          const field = nativeLayoutNodeToFieldNode(node, index);
          if (!field) throw contractGapError({ kind: 'contract_defect',
            missing: `native_field.${name || '(unnamed)'}.fieldDescriptor`,
            requiredDeclarationLayer: 'P0:smart_core:page_assembler',
          }, '原生字段校验声明缺失，无法确认必填校验范围');
          if (field.required && !field.readonly) names.add(field.name);
          return; // A relation's subview belongs to child validation.
        }
        for (const key of ['children', 'pages', 'tabs', 'nodes', 'items']) {
          const children = (node as Record<string, unknown>)[key];
          if (Array.isArray(children)) visit(children as NativeFormLayoutNode[]);
        }
      });
    };
    visit(context.nativeFormLayoutNodes.value);
    return [...names];
  }
  return { layoutNodes, nativeFieldSchemasForNodes, nativeRequiredEditableFieldNames };
}
