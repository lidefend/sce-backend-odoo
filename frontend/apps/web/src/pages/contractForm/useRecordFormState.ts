import { isContractGapError } from '../../app/contract/contractGap';
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { ComputedRef, Ref } from 'vue';
import type { FieldDescriptor } from '@sc/schema';
import { createContextRequestOwner, type ContextRequestTicket } from '../../app/contextEpoch';
import type { ExecuteRelationQuickCreate } from './relationQuickCreate';
import { triggerOnchange } from '../../api/onchange';
import { fieldRequiresServerOnchange } from './contractActionRules';
import { fieldType, normalizeRelationIds, sanitizeUiErrorMessage } from './fieldUtils';
import { normalizeComparable, normalizeContractFieldValue } from './valueUtils';
import { buildOnchangeRequestPayload, normalizeOnchangeFieldPatch, normalizeOnchangeResponse, type NormalizedOnchangeResponse } from './onchangeNormalization';
import { shouldWriteFieldValue } from './saveRecordHelpers';
import { buildFormRequestContext } from './formRequestContext';
import { buildOnchangeDraftSnapshot, matchesOnchangeDraft } from './onchangeRoundtripIdentity';
import {
  relationCandidateKey, relationEntry, relationInlineCreate,
} from './relationDescriptor';
import {
  resolveProfessionalMany2oneQueryKey, resolveProfessionalMany2oneSearchInput,
} from '../../components/professional-fields/professionalRelationFieldModel';
import { MANY2ONE_CREATE_OPTION, MANY2ONE_OPEN_RECORD_OPTION, MANY2ONE_SEARCH_MORE_OPTION, type LayoutNode, type RelationOption } from './types';
import type { BusinessFieldError } from '../../app/businessValidationError';
import type { FieldOccurrenceDecision } from './fieldOccurrenceWritability';

export function useRecordFormState(context: {
  requestOnchange?: typeof triggerOnchange;
  executeRelationQuickCreate?: ExecuteRelationQuickCreate;
  canQuickCreateRelation?: (field: string, occurrenceKey: string) => boolean;
  resolveOnchangeViewId?: () => unknown;
  resolveOnchangeContext?: () => Record<string, unknown>;
  applyOnchangeWidgetStatus?: (rows: NormalizedOnchangeResponse['widgetStatus']) => void;
  resetOnchangeWidgetStatus?: () => void;
  onchangeSurfaceIdentity?: () => string | null;
  childInteractionsPending?: () => boolean;
  formFields:ComputedRef<Record<string,FieldDescriptor>>; model:ComputedRef<string>; recordId:ComputedRef<number|null>;
  formData:Record<string,unknown>; originalValues:Ref<Record<string,unknown>>;
  relationKeywords:Record<string,string>; invalidatedRelationKeywords:Record<string,string>;
  clearedDynamicRelationFields:Record<string,boolean>;
  relationOptions:Ref<Record<string,RelationOption[]>>; validationErrors:Ref<string[]>; validationFieldErrors:Ref<Record<string,BusinessFieldError>>;
  onchangeModifiersPatch:Ref<Record<string,Record<string,unknown>>>; onchangeWarnings:Ref<any[]>; onchangeLinePatches:Ref<any[]>;
  applyingOnchangePatch:Ref<boolean>; changedFieldSet:Set<string>; dirtyFieldSet:Set<string>;
  getOnchangeTimer:()=>ReturnType<typeof setTimeout>|null; setOnchangeTimer:(timer:ReturnType<typeof setTimeout>|null)=>void;
  contractV2ActionRules:ComputedRef<any[]>; layoutNodes:ComputedRef<LayoutNode[]>; nativeStatusbar:ComputedRef<any>;
  route:any;
  clearDynamicRelationDependents:(name:string)=>void;
  openRelationCreateForm:(name:string,descriptor?:FieldDescriptor,options?:{occurrenceKey?:string})=>Promise<unknown>; openRelationSearchDialog:(name:string,occurrenceKey?:string)=>Promise<unknown>;
  openRelationRecordForm:(name:string,descriptor?:FieldDescriptor)=>Promise<unknown>; relationOptionsForField:(name:string,occurrenceKey?:string)=>RelationOption[];
  queryRelationOptions:(name:string,keyword:string,occurrenceKey?:string)=>Promise<RelationOption[]>;
  setRelationKeyword:(name:string,keyword:string,occurrenceKey?:string)=>void;
  mergeRelationOptions:(name:string,options:RelationOption[])=>void;
  relationKeyword:(name:string,occurrenceKey?:string)=>string; quickCreateRelation:(name:string,descriptor:FieldDescriptor|undefined,label:string,options?:{occurrenceKey?:string;ownsOperation?:()=>boolean})=>Promise<boolean>;
  relationUiLabel:(descriptor:FieldDescriptor|undefined,key:string,fallback?:string)=>string; relationModel:(name:string)=>string;
  relationIds:(name:string)=>number[]; upsertRelationOption:(name:string,option:RelationOption|null)=>void;
  buildOne2manyCommandValue:(name:string,mode:'write'|'onchange')=>unknown; one2manyFieldRows:(name:string)=>any[];
  initOne2manyRows:(name:string,value:unknown)=>void; prepareOne2manyOnchange:(name:string,value:unknown)=>(()=>void); applyOnchangeLinePatches:(patches:any[])=>void;
  isWritableFieldVisible:(name:string)=>boolean;
  canonicalFieldWritable?:(name:string)=>boolean|undefined;
  fieldOccurrenceDecision?:(name:string,occurrenceKey:string)=>FieldOccurrenceDecision;
  pendingInlineCreateFields?: Ref<string[]>;
  feedbackPresence?: Ref<Set<string>>;
  onFeedbackDraftChanged?:(name:string)=>void;
  captureRelationRequest?:(key:string)=>()=>boolean;
}) {
  const inputFieldValue=(name:string)=>{const raw=context.formData[name];return raw===false||raw===null||raw===undefined?'':String(raw);};
  const comparableFieldValue=(name:string,value:unknown)=>{const type=fieldType(context.formFields.value[name]);
    if(type==='many2many')return JSON.stringify(normalizeRelationIds(value).sort((a,b)=>a-b));
    if(type==='one2many')return JSON.stringify(context.one2manyFieldRows(name).map(row=>({id:row.id||0,isNew:row.isNew,removed:row.removed,dirty:row.dirty,dirtyFields:row.dirtyFields||[],values:row.values||{}})));
    return normalizeComparable(value);};
  const noteFeedbackDraftChange=(name:string)=>{const key=String(name||'').trim();if(!key)return;
    if(context.feedbackPresence&&!context.feedbackPresence.value.has(key)){const next=new Set(context.feedbackPresence.value);next.add(key);context.feedbackPresence.value=next;}
    context.onFeedbackDraftChanged?.(key);};
  // A keyed edit is judged by its own occurrence. An identity the contract
  // cannot resolve is refused outright: searching for a writable same-name
  // position is the exact bypass this guard exists to close.
  const isFieldWritable=(name:string,occurrenceKey?:string)=>{const key=String(occurrenceKey??'').trim();if(key)return context.fieldOccurrenceDecision?.(name,key)==='writable';const canonical=context.canonicalFieldWritable?.(name);if(typeof canonical==='boolean')return canonical;const node=context.layoutNodes.value.find(item=>item.kind==='field'&&item.name===name);if(node)return !node.readonly;return Boolean(context.nativeStatusbar.value.field===name&&!context.nativeStatusbar.value.readonly);};
  const normalizeFieldValue=(name:string,value:unknown)=>normalizeContractFieldValue({name,value,descriptor:context.formFields.value[name],originalValue:context.originalValues.value[name],buildOne2manyValue:context.buildOne2manyCommandValue});
  const onchangeViewId = () => context.resolveOnchangeViewId
    ? context.resolveOnchangeViewId() : context.route.query.view_id ?? context.route.query.viewId;
  const canRunOnchange = () => Boolean(context.model.value) && context.onchangeSurfaceIdentity?.() !== null;
  const canDispatchOnchange = () => canRunOnchange() && !context.childInteractionsPending?.();
  const onchangeRequests = createContextRequestOwner(() => ({
    model: context.model.value,
    recordId: context.recordId.value,
    viewId: String(onchangeViewId() ?? ''),
    surface: context.onchangeSurfaceIdentity?.(),
  }));
  let activeOnchange: {
    ticket: ContextRequestTicket;
    draft: Record<string, string>;
    fields: string[];
    initializing: boolean;
    result: Promise<boolean>;
  } | undefined;
  let initializingOnchange = false;
  let lastOnchangeSurface: string | null = null;
  const settledOnchangeFields = new Set<string>();

  function cancelOnchangeTimer() {
    const timer = context.getOnchangeTimer();
    if (timer === null) return;
    clearTimeout(timer);
    context.setOnchangeTimer(null);
  }

  function queueOnchange() {
    cancelOnchangeTimer();
    if (!canDispatchOnchange() || !context.changedFieldSet.size) return;
    const identity = onchangeRequests.currentIdentityKey();
    context.setOnchangeTimer(setTimeout(() => {
      context.setOnchangeTimer(null);
      if (identity === onchangeRequests.currentIdentityKey()) void runOnchangeRoundtrip();
    }, 300));
  }

  function invalidateOnchangeRequests() {
    cancelOnchangeTimer();
    onchangeRequests.invalidate();
    activeOnchange = undefined;
  }

  function resetOnchange() {
    invalidateOnchangeRequests();
    context.changedFieldSet.clear();
    settledOnchangeFields.clear();
    context.onchangeWarnings.value = [];
    context.onchangeLinePatches.value = [];
    context.onchangeModifiersPatch.value = {};
    context.resetOnchangeWidgetStatus?.();
  }

  function adoptOnchangeSurface(surface: string | null) {
    if (surface === null) {
      invalidateOnchangeRequests();
      return;
    }
    if (lastOnchangeSurface !== null && lastOnchangeSurface !== surface) resetOnchange();
    lastOnchangeSurface = surface;
    queueOnchange();
  }

  function captureOnchangeSurface() {
    const ticket = onchangeRequests.begin('draft-restore');
    return () => canRunOnchange() && onchangeRequests.isCurrent(ticket);
  }

  function markFieldChanged(name: string) {
    const key = String(name || '').trim();
    if (!key || context.applyingOnchangePatch.value) return;
    noteFeedbackDraftChange(key);
    delete context.validationFieldErrors.value[key];
    if (!Object.keys(context.validationFieldErrors.value).length) context.validationErrors.value = [];
    context.dirtyFieldSet.add(key);
    if (fieldRequiresServerOnchange(context.contractV2ActionRules.value, key)) context.changedFieldSet.add(key);
    if (context.changedFieldSet.size) queueOnchange();
  }

  // A repeated baseline value is clean. If an earlier onchange already applied
  // from the edited value, restoring the baseline must recompute its dependents.
  function syncFieldDirty(name: string) {
    const key = String(name || '').trim();
    if (!key || context.applyingOnchangePatch.value) return;
    if (comparableFieldValue(key, context.formData[key]) !== comparableFieldValue(key, context.originalValues.value[key])) {
      markFieldChanged(key);
      return;
    }
    const wasDirty = context.dirtyFieldSet.delete(key);
    const wasChanged = context.changedFieldSet.delete(key);
    if (!wasDirty && !wasChanged) return;
    noteFeedbackDraftChange(key);
    if (wasDirty && settledOnchangeFields.has(key) && fieldRequiresServerOnchange(context.contractV2ActionRules.value, key)) {
      context.changedFieldSet.add(key);
    }
    queueOnchange();
  }
  const setBooleanField = (name: string, checked: boolean, occurrenceKey?: string) => {
    if (!isFieldWritable(name, occurrenceKey)) return;
    context.formData[name] = checked;
    syncFieldDirty(name);
  };
  function applyMany2oneSelection(name: string, value: number | false, label?: string, occurrenceKey?: string) {
    if (occurrenceKey) delete context.relationKeywords[relationCandidateKey(name, occurrenceKey)];
    const relationChanged = comparableFieldValue(name, context.formData[name]) !== comparableFieldValue(name, value);
    const pendingCreate = pendingInlineCreates.has(name);
    if (pendingCreate) forgetPendingInlineCreate(name);
    context.formData[name] = value;
    if (label !== undefined) context.relationKeywords[name] = label;
    if (relationChanged) context.clearDynamicRelationDependents(name);
    if (relationChanged || pendingCreate) syncFieldDirty(name);
  }

  function setMany2oneOption(name: string, option: RelationOption, occurrenceKey?: string) {
    if (!isFieldWritable(name, occurrenceKey)) return;
    context.mergeRelationOptions(name, [option]);
    applyMany2oneSelection(name, option.id, option.label, occurrenceKey);
  }

  function setMany2oneField(name: string, descriptor: FieldDescriptor | undefined, value: string, occurrenceKey?: string) {
    const normalized = String(value || '').trim();
    if (normalized === MANY2ONE_OPEN_RECORD_OPTION) {
      void context.openRelationRecordForm(name, descriptor);
      return;
    }
    if (!isFieldWritable(name, occurrenceKey)) return;
    if (normalized === MANY2ONE_CREATE_OPTION) {
      void context.openRelationCreateForm(name, descriptor, { occurrenceKey });
      return;
    }
    if (normalized === MANY2ONE_SEARCH_MORE_OPTION) {
      void context.openRelationSearchDialog(name, occurrenceKey);
      return;
    }
    const id = Math.trunc(Number(normalized));
    if (!Number.isSafeInteger(id) || id <= 0) {
      applyMany2oneSelection(name, false, '', occurrenceKey);
      return;
    }
    const option = context.relationOptionsForField(name, occurrenceKey).find((candidate) => candidate.id === id);
    if (option) setMany2oneOption(name, option, occurrenceKey);
    else applyMany2oneSelection(name, id, undefined, occurrenceKey);
  }
  // The search keyword is the controlled value of the official Select's input, so
  // the text the user typed must be stored exactly as typed: normalizing it here
  // would delete the character in flight (typing ``FE Project`` would degrade to
  // ``FEProject``). Only the request/comparison key is normalized.
  const queryMany2oneInline=(name:string,_descriptor:FieldDescriptor|undefined,value:string,occurrenceKey?:string)=>{
    if(!isFieldWritable(name,occurrenceKey))return;
    const typedKeyword=resolveProfessionalMany2oneSearchInput(value);
    const keyword=resolveProfessionalMany2oneQueryKey(value);
    if(keyword&&context.clearedDynamicRelationFields[name]){delete context.clearedDynamicRelationFields[name];delete context.invalidatedRelationKeywords[name];}
    if(!occurrenceKey&&keyword&&context.invalidatedRelationKeywords[name]===keyword&&!context.formData[name]){context.relationKeywords[name]='';return;}
    if(keyword&&context.invalidatedRelationKeywords[name]&&context.invalidatedRelationKeywords[name]!==keyword)delete context.invalidatedRelationKeywords[name];
    if (!keyword && !occurrenceKey) {
      context.relationKeywords[name] = typedKeyword;
      void context.queryRelationOptions(name, '');
      return;
    }
    context.setRelationKeyword(name,typedKeyword,occurrenceKey);
  };
  // A search keyword is never a create request. Only the explicit create
  // action stages an intent, bound to this record and reset by the authoritative draft lifecycle.
  // A staged create intent records the keyword to create and the relation value
  // it was staged from. It never rewrites the relation value: pretending the
  // relation was cleared would fire an empty-association onchange and would
  // make the search keyword look like a saved field value.
  const pendingInlineCreates = new Map<string, {
    keyword: string; recordKey: string; stagedValue: string; occurrenceKey?: string;
  }>();
  const relationValueSnapshot = (name: string) => String(context.formData[name] ?? '');
  const syncPendingInlineCreateFields = () => {
    if (context.pendingInlineCreateFields) context.pendingInlineCreateFields.value = [...pendingInlineCreates.keys()];
  };
  const forgetPendingInlineCreate = (name: string) => {
    pendingInlineCreates.delete(name);
    syncPendingInlineCreateFields();
  };
  const resetPendingInlineRelationCreates = () => {
    pendingInlineCreates.clear();
    syncPendingInlineCreateFields();
  };
  const relationRecordKey = () => `${context.model.value}:${context.recordId.value ?? 'new'}`;
  const commitMany2oneInline = async (name: string, descriptor: FieldDescriptor | undefined, value: string, occurrenceKey?: string) => {
    if (!isFieldWritable(name, occurrenceKey)) return;
    const keyword = String(value || '').trim();
    const inline = relationInlineCreate(descriptor);
    if (!keyword || !inline.enabled || !inline.createOnNoMatch || relationEntry(descriptor)?.canCreate !== true) return;
    if (context.canQuickCreateRelation && (!occurrenceKey || !context.canQuickCreateRelation(name, occurrenceKey))) {
      context.validationErrors.value = ['当前字段位置未授权快速创建。'];
      return;
    }
    pendingInlineCreates.set(name, { keyword, recordKey: relationRecordKey(), stagedValue: relationValueSnapshot(name), occurrenceKey: String(occurrenceKey ?? '').trim() || undefined });
    syncPendingInlineCreateFields();
    context.relationKeywords[relationCandidateKey(name, occurrenceKey)] = keyword;
    markFieldChanged(name);
  };
  const resolvePendingInlineRelationCreates = async (ownsSave: () => boolean = () => true) => {
    const issues: string[] = [];
    for (const [name, pending] of pendingInlineCreates) {
      if (!ownsSave()) break;
      // The intent is bound to one record and one starting relation value. Any
      // other relation write (select, clear, lifecycle navigation, reload)
      // invalidates it instead of being read as "the relation is empty".
      if (pending.recordKey !== relationRecordKey()
        || pending.stagedValue !== relationValueSnapshot(name)
        || !context.dirtyFieldSet.has(name)) {
        forgetPendingInlineCreate(name);
        continue;
      }
      const descriptor = context.formFields.value[name];
      const inline = relationInlineCreate(descriptor);
      if (!isFieldWritable(name, pending.occurrenceKey) || !inline.enabled || !inline.createOnNoMatch || relationEntry(descriptor)?.canCreate !== true) {
        issues.push(context.relationUiLabel(descriptor, 'missing_create_entry', '当前字段不允许创建关联记录'));
        continue;
      }
      const before = context.validationErrors.value.slice();
      const ownsPending = () => ownsSave() && pendingInlineCreates.get(name) === pending
        && pending.recordKey === relationRecordKey() && pending.stagedValue === relationValueSnapshot(name)
        && isFieldWritable(name, pending.occurrenceKey);
      const applied = await context.quickCreateRelation(name, descriptor, pending.keyword,
        { occurrenceKey: pending.occurrenceKey, ownsOperation: ownsPending });
      if (applied) forgetPendingInlineCreate(name);
      else if (ownsPending()) {
        const errors = context.validationErrors.value;
        issues.push(...(errors.join('\n') !== before.join('\n') && errors.length ? errors
          : [context.relationUiLabel(descriptor, 'inline_create_failed', '保存时创建失败')]));
        context.validationErrors.value = before;
      } else if (ownsSave()) issues.push('关联字段在保存期间发生变化，请核对后重试。');

    }
    return Array.from(new Set(issues)).slice(0, 5);
  };
  function setRelationIds(name: string, ids: number[], occurrenceKey?: string) {
    if (!isFieldWritable(name, occurrenceKey)) return;
    const members = new Set(ids.map(Number).filter(id => Number.isFinite(id) && id > 0).map(Math.trunc));
    if (occurrenceKey) {
      const options = context.relationOptionsForField(name, occurrenceKey).filter(option => members.has(option.id));
      if (options.length) context.mergeRelationOptions(name, options);
    }
    context.formData[name] = [...members];
    syncFieldDirty(name);
  }
  const quickCreateMany2manyTag = async (name: string, options: { keyword: string; occurrenceKey?: string }) => {
    const label = options.keyword.trim();
    const key = options.occurrenceKey;
    if (!label || !key || !isFieldWritable(name, key) || !Array.isArray(context.formData[name])) return;
    const descriptor = context.formFields.value[name];
    const baseline = comparableFieldValue(name, context.formData[name]);
    const owns = () => {
      const keyword = context.relationKeyword(name, key).trim();
      return isFieldWritable(name, key) && (!keyword || label === keyword)
        && comparableFieldValue(name, context.formData[name]) === baseline;
    };
    try {
      const option = await context.executeRelationQuickCreate?.(name, key, label, owns);
      if (!option || !owns()) return;
      context.upsertRelationOption(name, option);
      setRelationIds(name, [...context.relationIds(name), option.id], key);
      delete context.relationKeywords[relationCandidateKey(name, key)];
    } catch (error) {
      if (owns()) context.validationErrors.value = [sanitizeUiErrorMessage(error instanceof Error ? error.message : error,
        context.relationUiLabel(descriptor, 'quick_create_failed', '快速创建失败'))];
    }
  };
  const setSelectionField=(name:string,value:string,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;context.formData[name]=value||false;syncFieldDirty(name);};
  const setRelationMultiField=(name:string,target:HTMLSelectElement)=>setRelationIds(name,Array.from(target.selectedOptions).map(item=>Number(item.value)));
  const setTextField=(name:string,value:string|Record<string,unknown>,occurrenceKey?:string)=>{if(!isFieldWritable(name,occurrenceKey))return;context.formData[name]=value;syncFieldDirty(name);};
  const setTechnicalCompanionTextField=(name:string,value:string)=>{const descriptor=context.formFields.value[name];if(descriptor?.readonly===true)return;context.formData[name]=value;syncFieldDirty(name);};
  const buildOnchangeValues=()=>buildOnchangeRequestPayload({fields:context.formFields.value,formData:context.formData,originalValues:context.originalValues.value,recordId:context.recordId.value,buildOne2manyValue:context.buildOne2manyCommandValue});
  const hasPendingOnchange = () => context.changedFieldSet.size > 0;
  const onchangeDraftFields = () => Object.keys(context.formFields.value);
  const comparableDraftValue = (name: string) => comparableFieldValue(name, context.formData[name]);
  const ownsOnchangeDraft = (ticket: ContextRequestTicket, draft: Record<string, string>) => (
    canDispatchOnchange() && onchangeRequests.isCurrent(ticket) && matchesOnchangeDraft(draft, onchangeDraftFields(), comparableDraftValue)
  );

  function initializeOnchangeFromDefaults(fields: Iterable<string>): Promise<boolean> {
    const rules = context.contractV2ActionRules.value;
    for (const name of fields) {
      if (fieldRequiresServerOnchange(rules, name) && isFieldWritable(name)) {
        context.changedFieldSet.add(name);
      }
    }
    initializingOnchange = true;
    try {
      return runOnchangeRoundtrip();
    } finally {
      initializingOnchange = false;
    }
  }

  function runOnchangeRoundtrip(): Promise<boolean> {
    cancelOnchangeTimer();
    if (!canDispatchOnchange()) return Promise.resolve(false);
    if (!hasPendingOnchange()) return Promise.resolve(true);
    const values = buildOnchangeValues();
    const changed: string[] = [];
    for (const name of context.changedFieldSet) {
      if (Object.prototype.hasOwnProperty.call(values, name) && values[name] !== undefined) changed.push(name);
      else context.changedFieldSet.delete(name);
    }
    if (!changed.length) return Promise.resolve(true);
    const initializing = initializingOnchange;
    const pending = activeOnchange;
    if (pending && pending.initializing === initializing && ownsOnchangeDraft(pending.ticket, pending.draft)
      && changed.length === pending.fields.length
      && changed.every((name, index) => name === pending.fields[index])) {
      return pending.result;
    }

    const ticket = onchangeRequests.begin('onchange');
    const draft = buildOnchangeDraftSnapshot(onchangeDraftFields(), comparableDraftValue);
    const result = applyOnchangeRoundtrip(ticket, draft, values, { changed, initializing }).finally(() => {
      if (activeOnchange?.ticket === ticket) activeOnchange = undefined;
    });
    activeOnchange = { ticket, draft, fields: changed, initializing, result };
    return result;
  }

  async function applyOnchangeRoundtrip(
    ticket: ContextRequestTicket, draft: Record<string, string>, values: Record<string, unknown>,
    roundtrip: { changed: string[]; initializing: boolean },
  ): Promise<boolean> {
    try {
      const response = await (context.requestOnchange || triggerOnchange)({
        model: context.model.value,
        res_id: context.recordId.value,
        view_id: onchangeViewId(),
        values,
        // Odoo initializes a new record's native defaults with no changed fields.
        changed_fields: roundtrip.initializing ? [] : roundtrip.changed,
        context: context.resolveOnchangeContext?.() ?? buildFormRequestContext(context.route.query),
        includeV2Patch: true,
      });
      // Patches, row deltas, modifiers and warnings all describe the same input draft.
      if (!ownsOnchangeDraft(ticket, draft)) return false;
      return commitOnchangeResponse(normalizeOnchangeResponse(response), roundtrip.changed);
    } catch (error) {
      if (ownsOnchangeDraft(ticket, draft)) {
        context.validationErrors.value = [isContractGapError(error) ? error.message
          : sanitizeUiErrorMessage(error instanceof Error ? error.message : error, '字段联动失败，请稍后重试')];
      }
      return false;
    }
  }

  function commitOnchangeResponse(
    { patch, modifiersPatch, linePatches, warnings, widgetStatus }: NormalizedOnchangeResponse,
    changed: string[],
  ): boolean {
    const commits: Array<() => void> = [];
    const feedbackChanged: string[] = [];
    Object.entries(patch).forEach(([name, value]) => {
      if (!(name in context.formFields.value)) return;
      const node = context.layoutNodes.value.find(item => item.kind === 'field' && item.name === name);
      const normalized = normalizeOnchangeFieldPatch({ descriptor: context.formFields.value[name],
        readonly: Boolean(node?.readonly || context.formFields.value[name]?.readonly), value });
      const commitRows = normalized.kind === 'x2many' && normalized.fieldType === 'one2many'
        ? context.prepareOne2manyOnchange(name, value) : undefined;
      commits.push(() => {
        commitRows?.();
        context.formData[name] = normalized.value;
        if (normalized.kind === 'many2one') {
          context.upsertRelationOption(name, normalized.option);
          context.relationKeywords[name] = normalized.keyword || '';
        }
      });
      feedbackChanged.push(name);
    });
    context.applyingOnchangePatch.value = true;
    try {
      commits.forEach(commit => commit());
      context.onchangeWarnings.value = warnings;
      context.onchangeLinePatches.value = linePatches;
      if (Object.keys(modifiersPatch).length) context.onchangeModifiersPatch.value = { ...context.onchangeModifiersPatch.value, ...modifiersPatch };
      if (widgetStatus.length) context.applyOnchangeWidgetStatus?.(widgetStatus);
      if (linePatches.length) context.applyOnchangeLinePatches(linePatches);
    } finally { context.applyingOnchangePatch.value = false; }
    changed.forEach((name) => {
      context.changedFieldSet.delete(name);
      settledOnchangeFields.add(name);
    });
    feedbackChanged.forEach(noteFeedbackDraftChange);
    if (hasPendingOnchange()) return false;
    cancelOnchangeTimer();
    return true;
  }

  function applyCreateInitializationOnchange(
    response: Parameters<typeof normalizeOnchangeResponse>[0], changedFields: string[],
  ): boolean {
    return commitOnchangeResponse(normalizeOnchangeResponse(response), changedFields);
  }

  const collectWritableValues=()=>{const values=context.layoutNodes.value.filter(node=>node.kind==='field'&&!node.readonly&&context.isWritableFieldVisible(node.name)).reduce<Record<string,unknown>>((output,node)=>{const value=normalizeFieldValue(node.name,context.formData[node.name]);const type=fieldType(node.descriptor);if((type==='many2many'||type==='one2many')&&Array.isArray(value)&&!value.length)return output;if(!shouldWriteFieldValue({recordId:context.recordId.value,dirty:context.dirtyFieldSet.has(node.name),value,descriptor:node.descriptor}))return output;output[node.name]=value;return output;},{});
    // A binary field's companion name is projected by the binary descriptor,
    // not necessarily by a separate writable layout occurrence. Persist the
    // uploaded filename with the binary value so the server can dispatch the
    // file by its real extension after a create request.
    for (const name of Object.keys(values)) {
      const descriptor = context.formFields.value[name];
      if (!descriptor || fieldType(descriptor) !== 'binary') continue;
      const filenameField = String((descriptor as Record<string, unknown>).filename || '').trim();
      if (!filenameField) continue;
      const filename = normalizeFieldValue(filenameField, context.formData[filenameField]);
      if (filename) values[filenameField] = filename;
    }
    // Native forms legitimately use invisible companion fields (for example a
    // Binary field's `filename`) and onchange-updated technical values.  If the
    // UI explicitly changed such a field, persist it even though it has no
    // visible layout node; the native model/ACL remains the write authority.
    for (const name of context.dirtyFieldSet) {
      if (name in values) continue;
      const descriptor = context.formFields.value[name];
      if (!descriptor) continue;
      // Formal forms have no legacy layout nodes. Their live canonical
      // occurrence verdict owns editability after an onchange transition.
      const writable = context.canonicalFieldWritable?.(name) ?? (descriptor.readonly !== true);
      if (!writable) continue;
      const value = normalizeFieldValue(name, context.formData[name]);
      if (shouldWriteFieldValue({recordId:context.recordId.value,dirty:true,value,descriptor})) values[name] = value;
    }
    const status=context.nativeStatusbar.value.field;if(context.recordId.value&&status&&context.dirtyFieldSet.has(status)&&!context.nativeStatusbar.value.readonly&&status in context.formFields.value&&!(status in values))values[status]=normalizeFieldValue(status,context.formData[status]);return values;};
  return {initializeOnchangeFromDefaults, applyCreateInitializationOnchange, runOnchangeRoundtrip, hasPendingOnchange, queueOnchange, resetOnchange, adoptOnchangeSurface, captureOnchangeSurface, collectWritableValues,commitMany2oneInline,comparableFieldValue,inputFieldValue,isFieldWritable,markFieldChanged,normalizeFieldValue,queryMany2oneInline,quickCreateMany2manyTag,resetPendingInlineRelationCreates,resolvePendingInlineRelationCreates,setBooleanField,setMany2oneField,setMany2oneOption,setRelationIds,setRelationMultiField,setSelectionField,setTechnicalCompanionTextField,setTextField};
}
