import assert from 'node:assert/strict';
import { decorateFormFavoriteField } from '../src/components/template/formSection.adapter';
import contractV2Schema from '../../../../docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json';
import { decodeContractV2Snapshot } from '../src/app/contracts/v2/schema';
import {
  collectContractV2ButtonStatusById, createContractV2Store,
  resolveContractV2ActionRules, resolveContractV2EffectiveFormCapabilities, resolveContractV2FieldDescriptorMap,
  resolveContractV2MainData, resolveContractV2ModifierValues,
} from '../src/app/contracts/v2/store';
import { resolveDeclaredModifierFieldValue } from '../src/app/modifierEngine';
import type { ContractV2FormStructureRoleName, ContractV2Snapshot } from '../src/app/contracts/v2/types';
import {
  CONTRACT_V2_FORM_STRUCTURE_ROLES,
  canonicalRoleForFormStructureRole,
} from '../src/app/contracts/v2/formStructureRoles';
import {
  formStructureFieldSemanticOrder,
  presentContractV2Form,
} from '../src/app/presentation/contractFormPresenter';
import {
  authoritativeSectionTitle,
  composeCanonicalFormFloorplan,
  projectRelationNode,
  suppressRepeatedTitles,
} from '../src/app/presentation/canonicalFormFloorplan';
import { buildContractFormActions } from '../src/pages/contractForm/contractActionPresentation';
import { applyCanonicalFormValidation } from '../src/pages/contractForm/canonicalFormRenderState';
import {
  BusinessErrorCodes,
  createBusinessErrorTarget,
  createBusinessFieldError,
  errorOwnsField,
  indexBusinessFieldErrors,
  type BusinessFieldError,
} from '../src/app/businessValidationError';
import {
  canonicalFieldToFormSection,
  canonicalFieldHasPresentableValue,
  canonicalNodeHasContent,
  canonicalSectionFields,
  visibleCanonicalChildren,
} from '../src/pages/contractForm/canonicalFormRenderer';
import {
  collectCanonicalFormActions,
  resolveCanonicalFormActionExecution,
  validateCanonicalFormActionExecutors,
} from '../src/pages/contractForm/canonicalFormActionExecutor';
import {
  MANY2ONE_CREATE_OPTION,
  MANY2ONE_OPEN_RECORD_OPTION,
  MANY2ONE_SEARCH_MORE_OPTION,
  type ContractAction,
} from '../src/pages/contractForm/types';
import { contractActionConfirmationPrompt } from '../src/pages/contractForm/actionContract';
import { canonicalFormActionIconClass } from '../src/pages/contractForm/canonicalFormActionIcon';
import {
  buildCanonicalNativeFormBridge,
} from '../src/pages/contractForm/canonicalNativeFormBridge';
import { normalizeContractFieldValue } from '../src/pages/contractForm/valueUtils';
import { relationCreateMode } from '../src/pages/contractForm/relationDescriptor';
import { resolveContractFormExitPresentation } from '../src/pages/contractForm/contractFormExitPresentation';
import {
  resolveWorkflowActionAvailability,
  workflowActionRowForMethod,
} from '../src/app/contracts/v2/workflowActionAvailability';
import {
  normalizeNativeFormStatusbar,
  normalizeWorkflowActionRows,
  normalizeWorkflowPhaseStatusbar,
  selectNativeStatusbarOccurrence,
} from '../src/pages/contractForm/workflowContract';
import {
  buildContractFormActions,
  resolveContractActionForNativeOccurrence,
} from '../src/pages/contractForm/contractActionPresentation';
import {
  executeRecordFormReturn,
  resolveRelationCreateDialogCancelMessage,
  resolveRelationCreateDialogMessage,
} from '../src/pages/contractForm/useCreatedRecordNavigationRuntime';
import {
  resolveRelationCreateDialogEvent,
  settleRelationCreateDialog,
  type RelationCreateDialogState,
} from '../src/pages/contractForm/relationCreateDialogRuntime';
import {
  formatMonetaryDisplayValue,
  formatMonetaryInputValue,
  monetaryInputStep,
  normalizeMonetaryDigits,
  presentDeclaredBusinessValue,
  resolveCurrencyDisplayLabel,
} from '../src/app/presentation/businessValuePresentation';
import { useRelationRuntime } from '../src/pages/contractForm/useRelationRuntime';
import { collectUnifiedPageContractV2FieldWidgets } from '../src/app/contracts/unifiedPageContractV2';
import { computed, reactive, ref } from 'vue';
import { useRecordFormProgress } from '../src/pages/contractForm/useRecordFormProgress';
import {
  nativeNodeFieldDescriptor,
  nativeNodeWidget,
  nativeNodeWidgetSemantics,
} from '../src/pages/contractForm/nativeLayoutUtils';

const relationRuntime = useRelationRuntime();

assert.equal(formStructureFieldSemanticOrder({
  slots: [{
    slot: 'configured_form', title: 'Form', role: 'task', groups: [
      { name: 'facts', title: 'Facts', role: 'context', fieldRefs: ['project_id', 'date'] },
      { name: 'lines', title: 'Lines', role: 'context', fieldRefs: ['line_ids'] },
      { name: 'supplement', title: 'Supplement', role: 'context', fieldRefs: ['note', 'attachment_ids'] },
    ],
  }],
} as ContractV2Snapshot['formStructureContract'], 'line_ids'), 2,
'semantic order must preserve group and field order within one configured slot');
assert.equal(formStructureFieldSemanticOrder({
  slots: [{
    slot: 'configured_form', title: 'Form', role: 'task', groups: [
      { name: 'facts', title: 'Facts', role: 'context', fieldRefs: ['project_id'] },
    ],
  }],
} as ContractV2Snapshot['formStructureContract'], 'undeclared_field'), undefined,
'semantic order must not invent authority for undeclared fields');
relationRuntime.relationSearchDialog.open = true;
relationRuntime.relationSearchDialog.fieldName = 'project_id';
relationRuntime.relationSearchDialog.keyword = '唯一项目';
relationRuntime.relationSearchDialog.rows = [{ id: 41, label: '唯一项目', values: {} }];
let selectedExactRelationId = 0;
await relationRuntime.createRelationFromSearchDialog({
  resolveDescriptor: () => ({ type: 'many2one', relation: 'project.project' } as never),
  resolveMode: () => 'quick',
  quickCreate: async () => { selectedExactRelationId = 41; return true; },
  readValidationErrors: () => [],
  clearValidationErrors: () => {},
  openCreateForm: async () => { throw new Error('exact option must not open create form'); },
});
assert.equal(selectedExactRelationId, 41, 'quick creation delegates matching to the atomic operation even when results show an exact label');

relationRuntime.relationSearchDialog.open = true;
relationRuntime.relationSearchDialog.fieldName = 'project_id';
relationRuntime.relationSearchDialog.keyword = '新项目';
relationRuntime.relationSearchDialog.rows = [];
let openedCreateField = '';
let openedCreateModel = '';
await relationRuntime.createRelationFromSearchDialog({
  resolveDescriptor: () => ({ type: 'many2one', relation: 'project.project' } as never),
  resolveMode: () => 'dialog',
  quickCreate: async () => { throw new Error('dialog mode must not quick-create'); },
  readValidationErrors: () => [],
  clearValidationErrors: () => {},
  openCreateForm: async (fieldName, descriptor) => {
    openedCreateField = fieldName;
    openedCreateModel = String(descriptor?.relation || '');
  },
});
assert.equal(openedCreateField, 'project_id');
assert.equal(openedCreateModel, 'project.project', 'dialog creation must resolve the current canonical field descriptor');
assert.equal(relationRuntime.relationSearchDialog.open, false, 'dialog creation temporarily hides the preserved search surface');

assert.deepEqual(normalizeMonetaryDigits([16, 2]), [16, 2]);
assert.equal(normalizeMonetaryDigits([16, -1]), undefined);
assert.equal(normalizeMonetaryDigits([2, 3]), undefined);
assert.equal(resolveCurrencyDisplayLabel([7, 'USD']), 'USD');
assert.equal(resolveCurrencyDisplayLabel({ id: 7, symbol: '€', name: 'EUR' }), 'EUR');
assert.equal(monetaryInputStep([16, 2]), '0.01');
assert.equal(monetaryInputStep(undefined), 'any');
assert.equal(formatMonetaryInputValue(50, undefined), '50');
assert.equal(formatMonetaryDisplayValue(1234.5, [16, 2], 'USD', 'en-US'), '$1,234.50');
assert.equal(formatMonetaryDisplayValue(50, undefined, 'CNY'), '50 CNY');
assert.throws(() => monetaryInputStep([16, 25]), { name: 'ContractGapError' });
assert.equal(formatMonetaryDisplayValue(1234.5, [16, 1], '元', 'en-US'), '1,234.5 元');
assert.equal(formatMonetaryDisplayValue('', [16, 2], 'USD', 'en-US'), '--');
assert.equal(formatMonetaryDisplayValue('', [16, 2], 'USD', 'en-US', '尚未生成'), '尚未生成');
assert.equal(normalizeContractFieldValue({
  name: 'amount', value: '12.345', descriptor: { type: 'monetary', digits: [16, 2] } as never,
  originalValue: 0, buildOne2manyValue: () => [],
}), 12.35);

assert.equal(relationCreateMode({
  relation: 'project.project',
  relationEntry: {
    can_read: true,
    can_create: false,
    create_mode: 'page',
    action_id: 91,
  },
} as never), 'none', 'a readonly page entry must not be projected as a create capability');
assert.equal(relationCreateMode({
  relation: 'project.project',
  relationEntry: {
    can_read: true,
    can_create: true,
    create_mode: 'page',
    scene_key: 'entry.project_create',
  },
} as never), 'page', 'a backend-authorized page create entry must remain available');
assert.equal(relationCreateMode({
  relation: 'project.project',
  relationEntry: {
    can_read: true,
    can_create: true,
    create_mode: 'dialog',
    scene_key: 'entry.project_create',
  },
} as never), 'dialog', 'a backend-authorized dialog create entry must remain in-page');
assert.equal(relationCreateMode({
  relation: 'sc.dictionary',
  relationEntry: {
    can_read: true,
    can_create: true,
    default_vals: { type: 'doc_type' },
  },
} as never), 'none', 'a model name or default values cannot invent a quick-create mode');

assert.equal(relationCreateMode({
  relation: 'project.project',
  relationEntry: { can_read: true, can_create: true, create_mode: 'dialog', action_id: 91, menu_id: 12 },
} as never), 'none', 'native action and menu identifiers are not a create Scene');

for (const scenario of [
  { managed: false, decisionMode: false, label: '返回', semanticIdentity: 'return-list' },
  { managed: false, decisionMode: true, label: '返回', semanticIdentity: 'return-list' },
  { managed: true, decisionMode: false, label: '取消', semanticIdentity: 'cancel-edit' },
  { managed: true, decisionMode: true, label: '取消', semanticIdentity: 'cancel-edit' },
] as const) {
  assert.deepEqual(
    resolveContractFormExitPresentation(scenario.managed),
    { label: scenario.label, semanticIdentity: scenario.semanticIdentity },
    `container exit presentation must stay unique when decisionMode=${scenario.decisionMode}`,
  );
}

assert.deepEqual(resolveRelationCreateDialogMessage({
  query: {
    relation_create_mode: 'dialog',
    relation_dialog_nonce: 'dialog-nonce-1234',
    relation_return_field: 'project_id',
    relation_return_model: 'payment.request',
  },
  createdId: 123,
  relationModel: 'project.project',
  label: '新建项目',
}), {
  type: 'sc.relation_record_created.v1',
  nonce: 'dialog-nonce-1234',
  fieldName: 'project_id',
  parentModel: 'payment.request',
  relationModel: 'project.project',
  id: 123,
  label: '新建项目',
}, 'dialog creation must emit a scoped record identity without navigating the parent');

const relationDialogQuery = {
  relation_create_mode: 'dialog',
  relation_dialog_nonce: 'dialog-nonce-1234',
  relation_return_field: 'project_id',
  relation_return_model: 'payment.request',
};
const relationDialogCancelMessage = resolveRelationCreateDialogCancelMessage({
  query: relationDialogQuery,
  relationModel: 'project.project',
});
assert.deepEqual(relationDialogCancelMessage, {
  type: 'sc.relation_record_cancelled.v1',
  nonce: 'dialog-nonce-1234',
  fieldName: 'project_id',
  parentModel: 'payment.request',
  relationModel: 'project.project',
}, 'managed relation forms must emit a scoped cancel message instead of navigating');
let managedCancelPosts = 0;
let managedHistoryBacks = 0;
assert.equal(await executeRecordFormReturn({
  query: relationDialogQuery,
  relationModel: 'project.project',
  embedded: true,
  postCancel: () => { managedCancelPosts += 1; },
  navigateBack: () => { managedHistoryBacks += 1; },
}), 'dialog_cancel');
assert.equal(managedCancelPosts, 1);
assert.equal(managedHistoryBacks, 0, 'managed dialog cancel must never traverse browser history');
let independentHistoryBacks = 0;
assert.equal(resolveRelationCreateDialogCancelMessage({
  query: {},
  relationModel: 'project.project',
}), null, 'independent relation forms must keep their normal page navigation behavior');
assert.equal(await executeRecordFormReturn({
  query: {},
  relationModel: 'project.project',
  embedded: false,
  postCancel: () => { throw new Error('independent form must not post a dialog cancel'); },
  navigateBack: () => { independentHistoryBacks += 1; },
}), 'history');
assert.equal(independentHistoryBacks, 1, 'independent form must retain its normal history return');

const openRelationDialog = (): RelationCreateDialogState => ({
  open: true,
  title: '新建项目',
  src: 'http://127.0.0.1:18081/f/project.project/new',
  nonce: 'dialog-nonce-1234',
  fieldName: 'project_id',
  parentModel: 'payment.request',
  relationModel: 'project.project',
  restoreSearchOnCancel: true,
});
const expectedOrigin = 'http://127.0.0.1:18081';
assert.deepEqual(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(),
  eventOrigin: expectedOrigin,
  expectedOrigin,
  sourceMatches: true,
  payload: relationDialogCancelMessage,
}), { kind: 'cancelled' }, 'a fully scoped cancel message must be accepted');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: 'https://example.invalid', expectedOrigin, sourceMatches: true, payload: relationDialogCancelMessage,
}), null, 'a cancel message from the wrong origin must fail closed');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: expectedOrigin, expectedOrigin, sourceMatches: false, payload: relationDialogCancelMessage,
}), null, 'a cancel message from a stale iframe source must fail closed');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: expectedOrigin, expectedOrigin, sourceMatches: true,
  payload: { ...relationDialogCancelMessage, nonce: 'wrong-nonce-1234' },
}), null, 'a cancel message with the wrong nonce must fail closed');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: expectedOrigin, expectedOrigin, sourceMatches: true,
  payload: { ...relationDialogCancelMessage, parentModel: 'other.parent' },
}), null, 'a cancel message with the wrong parent model must fail closed');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: expectedOrigin, expectedOrigin, sourceMatches: true,
  payload: { ...relationDialogCancelMessage, fieldName: 'other_field' },
}), null, 'a cancel message with the wrong parent field must fail closed');
assert.equal(resolveRelationCreateDialogEvent({
  dialog: openRelationDialog(), eventOrigin: expectedOrigin, expectedOrigin, sourceMatches: true,
  payload: { ...relationDialogCancelMessage, relationModel: 'other.model' },
}), null, 'a cancel message with the wrong relation model must fail closed');

const cancelDialog = openRelationDialog();
const preservedSearch = { open: false, keyword: 'S69', rows: [7, 9], selectedId: 9 };
const preservedParentFields = { project_id: false, partner_id: 42, amount: 37.25 };
const preservedParentUrl = '/f/payment.request/new?menu_id=358&action_id=689';
let restoredSearchCount = 0;
assert.equal(settleRelationCreateDialog({
  dialog: cancelDialog,
  kind: 'cancelled',
  restoreSearch: () => { preservedSearch.open = true; restoredSearchCount += 1; },
  closeSearch: () => { throw new Error('cancel must not discard search state'); },
}), true, 'cancel must close only the create dialog and restore its search context');
assert.deepEqual(preservedSearch, { open: true, keyword: 'S69', rows: [7, 9], selectedId: 9 });
assert.deepEqual(preservedParentFields, { project_id: false, partner_id: 42, amount: 37.25 });
assert.equal(preservedParentUrl, '/f/payment.request/new?menu_id=358&action_id=689');
assert.equal(settleRelationCreateDialog({
  dialog: cancelDialog,
  kind: 'cancelled',
  restoreSearch: () => { restoredSearchCount += 1; },
  closeSearch: () => {},
}), false, 'duplicate cancel messages must be idempotent');
assert.equal(restoredSearchCount, 1);

const successDialog = openRelationDialog();
let backfillCount = 0;
let closeSearchCount = 0;
const successEvent = resolveRelationCreateDialogEvent({
  dialog: successDialog,
  eventOrigin: expectedOrigin,
  expectedOrigin,
  sourceMatches: true,
  payload: {
    type: 'sc.relation_record_created.v1',
    nonce: successDialog.nonce,
    fieldName: successDialog.fieldName,
    parentModel: successDialog.parentModel,
    relationModel: successDialog.relationModel,
    id: 123,
    label: '新建项目',
  },
});
assert.equal(successEvent?.kind, 'created');
assert.equal(settleRelationCreateDialog({
  dialog: successDialog,
  kind: 'created',
  restoreSearch: () => {},
  closeSearch: () => { closeSearchCount += 1; },
  onCreated: () => { backfillCount += 1; },
}), true, 'success must backfill once and close both dialog layers');
assert.equal(settleRelationCreateDialog({
  dialog: successDialog,
  kind: 'created',
  restoreSearch: () => {},
  closeSearch: () => { closeSearchCount += 1; },
  onCreated: () => { backfillCount += 1; },
}), false, 'duplicate success messages must be idempotent');
assert.equal(backfillCount, 1);
assert.equal(closeSearchCount, 1);

function snapshot(): ContractV2Snapshot {
  return {
    pageInfo: {
      pageId: 'page.x.document.form', sceneKey: 'x.document.form', pageName: 'Document',
      model: 'x.document', viewType: 'form', layoutType: 'form', renderMode: 'governed',
      contractVersion: '2.7.0', clientType: 'web_pc',
    },
    layoutContract: {
      pageId: 'page.x.document.form', layoutType: 'form', adaptMode: 'pc',
      layoutHints: { mobileColumns: 1 },
      containerTree: [{
        containerId: 'section.identity', containerType: 'group', type: 'group', title: 'Identity', span: 24, columns: 2,
        children: [{
          containerId: 'field.name', containerType: 'field', type: 'field', name: 'name', title: '', span: 12,
          label: 'Name', nolabel: true,
          children: [], widgetList: [{
            widgetId: 'field.name', widgetType: 'input', fieldCode: 'name', label: 'Name', span: 12,
            semanticType: 'text', capabilities: [], componentConfig: { fieldType: 'char' },
            fieldDescriptor: {
              schemaVersion: '1.0.0', fieldCode: 'name', label: 'Name', fieldType: 'char',
              widgetType: 'input', semanticType: 'text',
            },
            ownerContainerId: 'field.name',
          }],
        }, {
          containerId: 'field.state', containerType: 'field', type: 'field', name: 'state', title: '', span: 12,
          children: [], widgetList: [{
            widgetId: 'field.state', widgetType: 'select', fieldCode: 'state', label: 'State', span: 12,
            semanticType: 'status', capabilities: [], componentConfig: {
              fieldType: 'selection', selection: [['draft', 'Draft'], ['done', 'Done']],
            },
            fieldDescriptor: {
              schemaVersion: '1.0.0', fieldCode: 'state', label: 'State', fieldType: 'selection',
              widgetType: 'select', semanticType: 'status',
              selection: [['draft', 'Draft'], ['done', 'Done']],
            },
            ownerContainerId: 'field.state',
          }],
        }, {
          containerId: 'native.notebook', containerType: 'notebook', type: 'notebook', title: 'Related', span: 24, columns: 1,
          zone: 'detail_zone',
          sourceAuthority: { projection_only: true, no_business_fact_authority: true },
          children: [{
            containerId: 'field.line_ids', containerType: 'field', type: 'field', name: 'line_ids', title: '', span: 24,
            nolabel: true,
            children: [], widgetList: [{
              widgetId: 'field.line_ids', widgetType: 'table', fieldCode: 'line_ids', label: 'Lines', span: 24,
              semanticType: 'detail_collection', capabilities: [], componentConfig: { fieldType: 'one2many' },
              fieldDescriptor: {
                schemaVersion: '1.0.0', fieldCode: 'line_ids', label: 'Lines', fieldType: 'one2many',
                widgetType: 'table', semanticType: 'detail_collection', relation: 'x.line',
              },
              ownerContainerId: 'field.line_ids',
            }],
          }], widgetList: [],
        }],
        widgetList: [],
      }, {
        containerId: 'native.attachment', containerType: 'attachment', type: 'attachment', title: 'Attachments', span: 24,
        zone: 'attachment_zone',
        sourceAuthority: { projection_only: true, no_business_fact_authority: true }, children: [], widgetList: [],
      }, {
        containerId: 'native.chatter', containerType: 'chatter', type: 'chatter', title: 'Activity', span: 24,
        zone: 'collaboration_zone',
        sourceAuthority: { projection_only: true, no_business_fact_authority: true }, children: [], widgetList: [],
      }],
    },
    actionContract: {
      actionRuleList: [{
        actionId: 'action.submit', backendIdentity: 'button:object:action_submit', triggerType: 'click',
        sourceWidgetId: 'page.root', targetIds: [], dispatchMode: 'serverBlocking', targetScope: 'page',
        refreshMode: 'full', actionKey: 'action_submit', label: 'Submit', allowed: true, enabled: true,
        disabled: false, entitlementEvaluated: true,
        visibleProfiles: ['edit', 'readonly'], presentation: { tier: 'primary', icon: 'fa-check' },
        actionSafety: { level: 'danger', requiresConfirmation: true },
      }], dependencyGraph: { 'action.submit': ['field.name'] },
    },
    statusContract: {
      globalStatus: {
        pageVisible: true,
        pageAuth: 'edit',
        reasonCode: '',
        modelRights: { read: true, write: true, create: true, unlink: true, duplicate: true },
        recordRights: { read: true, write: true, create: true, unlink: true, duplicate: true },
        viewCapabilities: { read: true, write: true, create: true, unlink: true, duplicate: true },
        entryCapabilities: { read: true, write: true, create: true, unlink: true, duplicate: true },
        effectiveRecordCapabilities: { read: true, write: true, create: true, unlink: true, duplicate: true },
        effectiveRenderProfile: 'edit',
      },
      widgetStatus: [
        { widgetId: 'field.name', visible: true, readonly: false, required: true, disabled: false },
        { widgetId: 'field.state', visible: false, readonly: true, required: false, disabled: true, reasonCode: 'STATE_CONTEXT_ONLY' },
        { widgetId: 'field.line_ids', visible: true, readonly: true, required: false, disabled: false },
      ],
      buttonStatus: [{ btnId: 'action.submit', visible: true, disabled: false }],
      containerStatus: [], selectorStatus: [],
    },
    dataContract: {
      mainData: { name: 'D-001', state: 'draft', line_ids: [7] }, tableRows: {}, relationRows: {},
      dictData: {}, pagination: {}, dataSource: {}, dataMeta: {},
    },
    runtimeContract: {
      patchStrategy: 'full', cachePolicy: 'snapshot', optimistic: false, lazyContainer: [],
      virtualization: {}, retryPolicy: {},
    },
    meta: {
      etag: 'e', snapshotId: 's', traceId: 't', requestId: 'r', sourceType: 'ui.contract',
      lifecycle: {
        lifecycleVersion: '1', stage: 'sealed',
        definition: { schemaId: 'v2', schemaVersion: '2', schemaSha256: 'schema', contractVersion: '2', normativeStatus: 'active' },
        generation: { generator: 'test', generatorVersion: '1', sourceType: 'test', sourceSha256: 'source' },
        runtime: { requestId: 'r', traceId: 't', clientType: 'web_pc', traceSource: 'test' },
        integrity: { algorithm: 'sha256', contractSha256: 'contract-sha' }, authority: {},
      },
    },
  };
}

function collectFields(nodes: ReturnType<typeof presentContractV2Form>['zones']['primary']) {
  return nodes.flatMap((node): typeof node.fields => [...node.fields, ...collectFields(node.children)]);
}

function findNativeFieldNode(
  nodes: ReturnType<typeof buildCanonicalNativeFormBridge>['primaryNodes'],
  name: string,
): ReturnType<typeof buildCanonicalNativeFormBridge>['primaryNodes'][number] | undefined {
  for (const node of nodes) {
    if (node.type === 'field' && node.name === name) return node;
    const nested = findNativeFieldNode(node.children || [], name);
    if (nested) return nested;
  }
  return undefined;
}

function collectTexts(nodes: ReturnType<typeof presentContractV2Form>['zones']['primary']): string[] {
  return nodes.flatMap((node) => [node.text, ...collectTexts(node.children)]).filter(Boolean);
}

function collectTitles(nodes: ReturnType<typeof presentContractV2Form>['zones']['primary']): string[] {
  return nodes.flatMap((node) => [node.title, ...collectTitles(node.children)]).filter(Boolean);
}

function nativeButtonIdentity(name: string, nativeLocator: string, occurrenceIndex: number, fill: string) {
  return {
    schemaVersion: '1.0.0',
    model: 'x.document',
    viewType: 'form',
    viewId: 801,
    viewXmlId: 'x.document_form',
    viewContentHash: fill.repeat(64),
    viewStructureKey: `struct.v1.${fill.repeat(24)}`,
    crossEnvironmentStable: true,
    kind: 'button',
    name,
    nativeLocator,
    occurrenceIndex,
    sourcePosition: occurrenceIndex,
    occurrenceKey: `occ.v1.${fill.repeat(24)}`,
    authoritative: true,
    sourceAuthority: {
      kind: 'ir.ui.view',
      projectionOnly: true,
      noBusinessFactAuthority: true,
    },
  };
}

const source = snapshot();
const before = JSON.stringify(source);
const store = createContractV2Store(decodeContractV2Snapshot(source));
assert.deepEqual(
  Object.fromEntries(Object.entries(resolveContractV2FieldDescriptorMap(store)).map(([fieldCode, descriptor]) => [
    fieldCode,
    [descriptor.fieldType, descriptor.semanticType],
  ])),
  {
    name: ['char', 'text'],
    state: ['selection', 'status'],
    line_ids: ['one2many', 'detail_collection'],
  },
  'the normalized base fixture must expose complete canonical field semantics',
);

// The page used to carry its own `applyWorkflowAvailability` / `shouldShowWorkflowAction`
// pair beside the presenter's decision.  No consumer ever read them, and the visibility
// helper answered `true` for a known transition whenever `availableActions` was present
// but unreadable, so a carrier it could not parse still produced a workflow control.
// The authority is `resolveWorkflowActionAvailability`, asserted here directly and,
// end to end, through `presentContractV2Form` below.
const submitIdentity = { actionKey: 'action_submit', methodName: 'action_submit' };
const duplicateWorkflowRows = {
  availableActions: [
    { key: 'submit', method: 'action_submit', enabled: true },
    { key: 'submit-alternate', method: 'action_submit', enabled: true },
  ],
};
assert.equal(
  workflowActionRowForMethod(duplicateWorkflowRows, 'action_submit'),
  null,
  'multiple rows claiming one executable method must fail closed instead of selecting the first row',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { availableActions: [{ key: 'submit', method: 'action_submit', enabled: 'yes' }] },
    submitIdentity,
  ).kind,
  'error',
  'a non-boolean enabled value must not grant executable authority',
);
assert.equal(
  normalizeWorkflowActionRows({
    availableActions: [{ key: 'submit', method: 'action_submit', enabled: 'yes' }],
  }, 'x.document').length,
  0,
  'invalid workflow rows must not be projected into executable contract actions',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { availableActions: [{ key: 'submit', method: 'action_submit', target: [], enabled: true }] },
    submitIdentity,
  ).kind,
  'error',
  'a malformed row that claims the requested action must fail that action closed',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { availableActions: [{ key: 'submit', method: 'action_submit', enabled: false, reason_code: 'WAIT' }] },
    submitIdentity,
  ).enabled,
  false,
  'a valid disabled row must retain the existing fail-closed behavior',
);
assert.equal(
  resolveWorkflowActionAvailability(
    {
      availableActions: [
        'isolated malformed row',
        { key: 'submit', method: 'action_submit', enabled: true },
      ],
    },
    submitIdentity,
  ).enabled,
  true,
  'an unidentifiable malformed row must not disable an unrelated valid action',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { availableActions: ['isolated malformed row'] },
    { actionKey: 'action_preview', methodName: 'action_preview' },
  ).kind,
  'unmanaged',
  'an unrelated non-workflow action must remain outside workflow authority',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { actions: [{ key: 'reactivate', method: 'action_reopen' }], availableActions: [] },
    { actionKey: 'reactivate', methodName: 'action_reopen' },
  ).enabled,
  false,
  'a declared managed transition must fail closed when the contract serves no row for it',
);

// The deleted visibility helper answered `true` here: a known transition over a carrier
// it could not read still rendered a control.  The single authority reports an error,
// without inferring authority from a method-name registry.
assert.equal(
  resolveWorkflowActionAvailability({ availableActions: 'unreadable' }, submitIdentity).kind,
  'error',
  'a known transition over an unreadable carrier must never resolve to an allowed action',
);
assert.equal(
  resolveWorkflowActionAvailability(
    { availableActions: 'unreadable' },
    { methodName: 'action_not_a_registered_transition' },
  ).kind,
  'error',
  'unreadable workflow authority must fail closed without guessing method names',
);

const legalSameLabelRows = {
  availableActions: [
    { key: 'submit', label: 'Continue', method: 'action_submit', enabled: true },
    { key: 'approve', label: 'Continue', method: 'action_approve', enabled: true },
  ],
};
assert.equal(workflowActionRowForMethod(legalSameLabelRows, 'action_submit')?.key, 'submit');
assert.equal(
  workflowActionRowForMethod(legalSameLabelRows, 'action_approve')?.key,
  'approve',
  'the same display label on distinct action identities must remain legal',
);

const unrelatedMalformedClaim = {
  availableActions: [
    { key: 'approve', target: [], enabled: true },
    { key: 'submit', method: 'action_submit', enabled: true },
  ],
};
assert.equal(
  resolveWorkflowActionAvailability(unrelatedMalformedClaim, submitIdentity).enabled,
  true,
  'a malformed row claimed by a different action must remain isolated',
);

const malformedCarrierSnapshot = snapshot();
malformedCarrierSnapshot.actionContract.actionRuleList[0].button = {
  type: 'object', name: 'action_submit',
};
malformedCarrierSnapshot.workflowContract = { availableActions: { submit: true } };
assert.equal(
  presentContractV2Form(
    createContractV2Store(decodeContractV2Snapshot(malformedCarrierSnapshot)),
    'edit',
  ).actionBar[0].enabled,
  false,
  'a malformed authoritative carrier must not leave a known transition executable',
);

const canonicalDuplicateWorkflowSnapshot = snapshot();
canonicalDuplicateWorkflowSnapshot.actionContract.actionRuleList[0].button = {
  type: 'object', name: 'action_submit',
};
canonicalDuplicateWorkflowSnapshot.workflowContract = duplicateWorkflowRows;
const canonicalDuplicateWorkflowAction = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(canonicalDuplicateWorkflowSnapshot)),
  'edit',
).actionBar[0];
assert.equal(
  canonicalDuplicateWorkflowAction.enabled,
  false,
  'canonical form actions must consume the workflow authority decision before becoming executable',
);
assert.equal(canonicalDuplicateWorkflowAction.reasonCode, 'WORKFLOW_ACTION_IDENTITY_AMBIGUOUS');

const nativeMonetarySnapshot = snapshot();
nativeMonetarySnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'field.amount', containerType: 'field', type: 'field', name: 'amount', title: '', span: 12,
  children: [], widgetList: [{
    widgetId: 'field.amount', widgetType: 'input', fieldCode: 'amount', label: 'Amount', span: 12,
    semanticType: 'money', capabilities: [], componentConfig: { fieldType: 'monetary' },
    fieldDescriptor: {
      schemaVersion: '1.0.0',
      fieldCode: 'amount',
      label: 'Amount',
      fieldType: 'monetary',
      widgetType: 'input',
      semanticType: 'money',
      currencyField: 'currency_id',
    },
    ownerContainerId: 'field.amount',
  }],
});
nativeMonetarySnapshot.statusContract.widgetStatus.push({
  widgetId: 'field.amount', visible: true, readonly: false, required: true, disabled: false,
});
nativeMonetarySnapshot.dataContract.mainData.amount = 50;
nativeMonetarySnapshot.dataContract.mainData.currency_id = [6, 'CNY'];
const nativeMonetaryField = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(nativeMonetarySnapshot)),
  'edit',
  { amount: 50, currency_id: 6 },
).zones.primary).find((field) => field.fieldCode === 'amount');
assert.deepEqual(nativeMonetaryField?.componentConfig.currencyValue, [6, 'CNY']);
const nativeMonetarySchema = canonicalFieldToFormSection(nativeMonetaryField!);
assert.equal(nativeMonetarySchema.currencyField, 'currency_id');
assert.equal(nativeMonetarySchema.currencyLabel, 'CNY');

const floatMonetarySnapshot = structuredClone(nativeMonetarySnapshot);
const floatMonetaryWidget = floatMonetarySnapshot.layoutContract.containerTree[0].children
  .find((node) => node.containerId === 'field.amount')!.widgetList[0];
floatMonetaryWidget.widgetType = 'input';
floatMonetaryWidget.componentConfig = { fieldType: 'float', nativeWidget: 'monetary' };
floatMonetaryWidget.fieldDescriptor = {
  ...floatMonetaryWidget.fieldDescriptor,
  fieldType: 'float',
  widgetType: 'monetary',
  help: '金额采用合同币种',
  uiUsage: 'fact',
  changeDefault: true,
  searchable: true,
  sortable: false,
  store: true,
  translate: true,
  trim: true,
  size: 32,
  related: ['currency_id'],
};
const floatMonetaryField = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(floatMonetarySnapshot)),
  'edit',
  { amount: 50, currency_id: 6 },
).zones.primary).find((field) => field.fieldCode === 'amount');
assert.deepEqual(
  floatMonetaryField?.componentConfig.currencyValue,
  [6, 'CNY'],
  'money semantics must carry the currency value even when Odoo stores the amount as float',
);
const floatMonetarySchema = canonicalFieldToFormSection(floatMonetaryField!);
assert.equal(floatMonetarySchema.type, 'monetary');
assert.equal(floatMonetarySchema.currencyField, 'currency_id');
assert.equal(floatMonetarySchema.currencyLabel, 'CNY');
assert.equal(floatMonetarySchema.helpText, '金额采用合同币种');
assert.equal(floatMonetaryField?.fieldDescriptor.uiUsage, 'fact');
assert.equal(floatMonetarySchema.maxLength, 32);
assert.equal(floatMonetaryField?.fieldDescriptor.changeDefault, true);
assert.equal(floatMonetaryField?.fieldDescriptor.searchable, true);
assert.equal(floatMonetaryField?.fieldDescriptor.sortable, false);
assert.equal(floatMonetaryField?.fieldDescriptor.store, true);
assert.equal(floatMonetaryField?.fieldDescriptor.translate, true);
assert.equal(floatMonetaryField?.fieldDescriptor.trim, true);
assert.deepEqual(floatMonetaryField?.fieldDescriptor.related, ['currency_id']);

// A form draft keeps a selected record as a plain id (record hydration stores
// the bare id and the relation runtime publishes the display name on a separate
// channel) and `false` once the field is cleared. Selecting a record on a field
// the record never had must project that draft id instead of discarding it for
// want of a contract relation to read a display name from.
function projectRelationDraft(runtimeValues: Record<string, unknown> | undefined, contractPartner?: unknown) {
  const draft = snapshot();
  draft.layoutContract.containerTree[0].children.push({
    containerId: 'field.partner_id', containerType: 'field', type: 'field', name: 'partner_id', title: '', span: 12,
    children: [], widgetList: [{
      widgetId: 'field.partner_id', widgetType: 'relation', fieldCode: 'partner_id', label: '客户', span: 12,
      semanticType: 'relation', capabilities: [], componentConfig: { fieldType: 'many2one' },
      fieldDescriptor: {
        schemaVersion: '1.0.0',
        fieldCode: 'partner_id',
        label: '客户',
        fieldType: 'many2one',
        widgetType: 'relation',
        semanticType: 'relation',
        relation: 'res.partner',
      },
      ownerContainerId: 'field.partner_id',
    }],
  });
  draft.statusContract.widgetStatus.push({
    widgetId: 'field.partner_id', visible: true, readonly: false, required: false, disabled: false,
  });
  if (contractPartner !== undefined) draft.dataContract.mainData.partner_id = contractPartner;
  const field = collectFields(presentContractV2Form(
    createContractV2Store(decodeContractV2Snapshot(draft)),
    'edit',
    runtimeValues,
  ).zones.primary).find((candidate) => candidate.fieldCode === 'partner_id');
  return { field, schema: field ? canonicalFieldToFormSection(field) : undefined };
}
const selectedOnEmptyRecord = projectRelationDraft({ partner_id: 6390 });
assert.deepEqual(
  selectedOnEmptyRecord.field?.value,
  { id: 6390, displayName: '', model: 'res.partner' },
  'a draft record id must project as a selected relation even when the record had none',
);
assert.equal(
  selectedOnEmptyRecord.schema?.inputValue,
  6390,
  'the projected relation must reach the field control as the selected value',
);
assert.deepEqual(
  projectRelationDraft({ partner_id: 6390 }, [7, '既有客户']).field?.value,
  { id: 6390, displayName: '', model: 'res.partner' },
  'a draft record id must replace the contract relation it supersedes',
);
assert.deepEqual(
  projectRelationDraft({ partner_id: 7 }, [7, '既有客户']).field?.value,
  { id: 7, displayName: '既有客户', model: 'res.partner' },
  'a hydrated draft id must keep the contract display name',
);
assert.equal(
  projectRelationDraft({ partner_id: false }, [7, '既有客户']).field?.value,
  null,
  'a cleared draft must not fall back to the contract relation it replaced',
);
assert.deepEqual(
  projectRelationDraft(undefined, [7, '既有客户']).field?.value,
  { id: 7, displayName: '既有客户', model: 'res.partner' },
  'without a draft key the contract relation stays authoritative',
);
assert.deepEqual(
  projectRelationDraft({ partner_id: [9, '成对客户'] }).field?.value,
  { id: 9, displayName: '成对客户', model: 'res.partner' },
  'an Odoo-shaped draft value must keep projecting its own pair',
);

const dateRangeStartField = {
  ...nativeMonetaryField!,
  widgetId: 'field.date_start', fieldCode: 'date_start', fieldType: 'date', widgetType: 'date',
  value: '2026-09-01', label: '安排的日期',
  componentConfig: { nativeWidget: 'daterange' },
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'date_start', label: '安排的日期', fieldType: 'date',
    widgetType: 'daterange', semanticType: 'date',
    temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
    widgetOptions: { kind: 'date_range', start_field: 'date_start', end_field: 'date' },
  },
};
const dateRangeEndField = {
  ...dateRangeStartField,
  widgetId: 'field.date', fieldCode: 'date', widgetType: 'date', value: '2026-09-30', label: '结束日期',
  componentConfig: { widget: 'date' },
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'date', label: '结束日期', fieldType: 'date',
    widgetType: 'date', semanticType: 'date',
    temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
  },
};
const dateRangeSchema = canonicalFieldToFormSection(
  dateRangeStartField,
  undefined,
  (fieldCode) => fieldCode === 'date' ? dateRangeEndField : undefined,
);
assert.equal(dateRangeSchema.dateRangeEndField, 'date');
assert.equal(dateRangeSchema.dateRangeEndInputValue, '2026-09-30');
const dateRangeSchemaWithoutVisibleEndField = canonicalFieldToFormSection({
  ...dateRangeStartField,
  componentConfig: { ...dateRangeStartField.componentConfig, dateRangeEndValue: '2026-10-15' },
});
assert.equal(dateRangeSchemaWithoutVisibleEndField.dateRangeEndInputValue, '2026-10-15');
const readonlyEmptySchema = canonicalFieldToFormSection({
  ...dateRangeStartField,
  widgetId: 'field.funding_baseline_id',
  fieldCode: 'funding_baseline_id',
  fieldType: 'many2one',
  widgetType: 'many2one',
  value: null,
  readonly: true,
  componentConfig: {},
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'funding_baseline_id', label: '安排的日期',
    fieldType: 'many2one', widgetType: 'many2one', semanticType: 'relation',
    relation: 'x.contract', widgetOptions: { readonly_empty_text: '提交审批时生成' },
  },
});
assert.equal(
  readonlyEmptySchema.readonlyEmptyText,
  '提交审批时生成',
  'canonical field projection must preserve authoritative readonly empty semantics',
);
// 主从关系明细集合的每页记录数是契约声明事实（relation_entry.page_size）。
// canonical/task 形态与 native 形态必须消费同一个声明：有声明就原样透出，
// 没有声明就保持未声明（渲染层据此停机回声明层），绝不补前端默认值。
const declaredOne2manySchema = canonicalFieldToFormSection({
  ...dateRangeStartField,
  widgetId: 'field.outflow_line_ids',
  fieldCode: 'outflow_line_ids',
  fieldType: 'one2many',
  widgetType: 'one2many',
  value: [],
  componentConfig: {},
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'outflow_line_ids', label: '明细',
    fieldType: 'one2many', widgetType: 'one2many', semanticType: 'detail_collection',
    relation: 'payment.request.line',
    relationEntry: { page_size: 20, options_limit: 80, options_search_limit: 40 },
  },
});
assert.equal(
  declaredOne2manySchema.one2manyPageSize,
  20,
  'the canonical renderer must project the declared one2many page size, not drop it',
);
const componentDeclaredOne2manySchema = canonicalFieldToFormSection({
  ...dateRangeStartField,
  widgetId: 'field.outflow_line_ids',
  fieldCode: 'outflow_line_ids',
  fieldType: 'one2many',
  widgetType: 'one2many',
  value: [],
  componentConfig: {
    fieldType: 'one2many',
    relation: 'payment.request.line',
    relationEntry: { page_size: 25, options_limit: 80, options_search_limit: 40 },
  },
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'outflow_line_ids', label: '明细',
    fieldType: 'one2many', widgetType: 'one2many', semanticType: 'detail_collection',
    relation: 'payment.request.line',
  },
});
assert.equal(
  componentDeclaredOne2manySchema.one2manyPageSize,
  undefined,
  'componentConfig.relationEntry must not supply a second page-size authority',
);
const undeclaredOne2manySchema = canonicalFieldToFormSection({
  ...dateRangeStartField,
  widgetId: 'field.outflow_line_ids',
  fieldCode: 'outflow_line_ids',
  fieldType: 'one2many',
  widgetType: 'one2many',
  value: [],
  componentConfig: {},
  fieldDescriptor: {
    schemaVersion: '1.0.0', fieldCode: 'outflow_line_ids', label: '明细',
    fieldType: 'one2many', widgetType: 'one2many', semanticType: 'detail_collection',
    relation: 'payment.request.line',
  },
});
assert.equal(
  undeclaredOne2manySchema.one2manyPageSize,
  undefined,
  'an undeclared one2many page size must stay undeclared so the renderer stops instead of defaulting',
);
const nativeDateRangeNode = {
  type: 'field', name: 'date_start', widget: 'date',
  fieldDescriptor: {
    fieldCode: 'date_start',
    widgetType: 'daterange',
    widgetOptions: { kind: 'date_range', start_field: 'date_start', end_field: 'date' },
  },
};
assert.equal(nativeNodeWidget(nativeDateRangeNode), 'daterange');
assert.deepEqual(nativeNodeWidgetSemantics(nativeDateRangeNode), {
  kind: 'date_range', start_field: 'date_start', end_field: 'date',
});
assert.deepEqual(
  nativeNodeWidgetSemantics(
    { type: 'field', name: 'funding_baseline_id' },
    { widgetOptions: { readonly_empty_text: '提交审批时生成' } },
  ),
  { readonly_empty_text: '提交审批时生成' },
  'a native field node must inherit missing semantics from its same-identity strict widget',
);
assert.deepEqual(
  nativeNodeWidgetSemantics(
    {
      type: 'field',
      name: 'funding_baseline_id',
      fieldDescriptor: {
        fieldCode: 'funding_baseline_id',
        widgetOptions: { readonly_empty_text: '节点声明' },
      },
    },
    { widgetOptions: { readonly_empty_text: '严格组件回退' } },
  ),
  { readonly_empty_text: '节点声明' },
  'an occurrence-level fieldDescriptor declaration must win over the strict-widget fallback',
);
assert.equal(nativeNodeWidget({
  type: 'field', name: 'date_start', widget: 'date',
  attributes: { widget: 'daterange' },
  fieldDescriptor: {
    fieldCode: 'date_start',
    widgetType: 'daterange',
    widgetOptions: { kind: 'date_range', end_field: 'date' },
  },
}), 'daterange');
const nestedOne2manyRows = reactive({ responsibility_ids: [{ isNew: true, dirty: true, removed: false }] });
const nestedProgress = useRecordFormProgress({
  layoutNodes: () => [],
  canonicalFormFields: computed(() => ({ responsibility_ids: { type: 'one2many' } })),
  formData: reactive<Record<string, unknown>>({ responsibility_ids: [] }),
  originalValues: ref<Record<string, unknown>>({ responsibility_ids: [] }),
  fieldType: (descriptor) => String(descriptor?.type || ''),
  one2manyFieldRows: (name) => nestedOne2manyRows[name as keyof typeof nestedOne2manyRows] || [],
  isFieldWritable: () => true,
  isFieldVisible: () => true,
  isIntakeCreateMode: computed(() => false),
  nativeStatusbar: () => ({}),
  comparableFieldValue: (_name, value) => JSON.stringify(value),
});
assert.equal(nestedProgress.hasChanges.value, true, 'nested one2many drafts must make the whole record form dirty');
nestedOne2manyRows.responsibility_ids.splice(0);
assert.equal(nestedProgress.hasChanges.value, false, 'removing a new one2many draft row must restore the clean form state');

const unsupportedFutureVersion = snapshot();
unsupportedFutureVersion.pageInfo.contractVersion = '2.8.0';
assert.throws(
  () => decodeContractV2Snapshot(unsupportedFutureVersion),
  /must be a negotiated 2\.7 version/,
  'an unadvertised future minor must fail closed instead of using the 2.7 decoder',
);
assert.deepEqual(
  collectUnifiedPageContractV2FieldWidgets(snapshot()).map((widget) => widget.fieldCode),
  ['name', 'state', 'line_ids'],
  'the previous client collector must remain able to consume the new children-only 2.2 payload',
);

function governedFormStructure(role: ContractV2FormStructureRoleName) {
  return {
    source: 'ui.contract.v2.form_structure_contract' as const,
    structureVersion: '1.1' as const,
    model: 'x.document',
    viewType: 'form' as const,
    mode: 'business_task_form',
    presentationMode: 'task' as const,
    structureSource: 'business_orchestration' as const,
    structureAuthority: 'task_sections' as const,
    objectProfile: {
      model: 'x.document', kind: 'business_form' as const, factAuthority: 'business_object_model_and_view',
    },
    navigation: { title: 'Document' },
    slots: [{ slot: 'governed', title: 'Governed', role, fieldRefs: ['name'] }],
    fieldRoles: { name: { role, slot: 'governed', group: 'governed' } },
    sourceAuthority: {
      kind: 'unified_page_contract_v2' as const,
      runtime_carrier: 'ui.contract.v2.form_structure_contract' as const,
      projection_only: true as const,
      no_business_fact_authority: true as const,
      governed_form_structure: true as const,
      governance_source: { source: 'business_view_orchestration', ownerLayer: 'smart_core' },
    },
  };
}

for (const role of CONTRACT_V2_FORM_STRUCTURE_ROLES) {
  const roleSnapshot = snapshot();
  roleSnapshot.formStructureContract = governedFormStructure(role);
  roleSnapshot.layoutContract.containerTree[0].children[0].formStructureRole = {
    role, slot: 'governed', group: 'governed',
  };
  roleSnapshot.layoutContract.containerTree[0].children[0].widgetList[0].formStructureRole = {
    role, slot: 'governed', group: 'governed',
  };
  const decoded = decodeContractV2Snapshot(roleSnapshot);
  const projected = collectFields(presentContractV2Form(createContractV2Store(decoded), 'readonly').zones.primary)
    .find((field) => field.fieldCode === 'name');
  assert.equal(
    projected?.semanticRole,
    canonicalRoleForFormStructureRole(role),
    `form structure role ${role} must survive decoder/store/presenter projection`,
  );
}

// Native authority never splits customer-style collections or assigns new slots,
// in readonly, edit, or create mode. The old empty-slots contract remains invalid.
for (const mode of ['readonly', 'edit', 'create'] as const) {
  const nativeSnapshot = snapshot();
  nativeSnapshot.formStructureContract = {
    ...governedFormStructure('context'),
    structureSource: 'native_view', structureAuthority: 'container_tree', slots: [], fieldRoles: {},
  };
  const model = presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(nativeSnapshot)), mode);
  assert.equal(model.identity.bodyStructureAuthority, 'containerTree');
  const original = structuredClone(model.zones);
  const nativePlan = composeCanonicalFormFloorplan(model);
  assert.strictEqual(nativePlan.taskNodes, model.zones.primary);
  assert.deepEqual(nativePlan.taskNodes, original.primary);
  assert.strictEqual(nativePlan.subordinateNodes, model.zones.subordinate);
  assert.deepEqual(nativePlan.relationNodes, []);
  const competing = structuredClone(nativeSnapshot);
  competing.formStructureContract!.slots = governedFormStructure('context').slots;
  assert.throws(() => decodeContractV2Snapshot(competing), /structureAuthority=container_tree forbids/);
  const emptyLegacy = structuredClone(nativeSnapshot);
  emptyLegacy.formStructureContract!.structureAuthority = 'native_form_slots';
  assert.throws(() => decodeContractV2Snapshot(emptyLegacy), /at least one slot/);
}

const governancePresentationSnapshot = snapshot();
governancePresentationSnapshot.formStructureContract = {
  ...governedFormStructure('context'),
  sourceAuthority: {
    ...governedFormStructure('context').sourceAuthority,
    governance_source: {
      ...governedFormStructure('context').sourceAuthority.governance_source,
      formStructureAuthority: 'native_authority',
      formPresentationMode: 'task',
    },
  },
};
assert.equal(
  decodeContractV2Snapshot(governancePresentationSnapshot)
    .formStructureContract?.sourceAuthority.governance_source.formPresentationMode,
  'task',
  'governance presentation mode must survive the formal decoder',
);
const invalidGovernancePresentationSnapshot = structuredClone(governancePresentationSnapshot) as ContractV2Snapshot;
if (invalidGovernancePresentationSnapshot.formStructureContract) {
  (invalidGovernancePresentationSnapshot.formStructureContract.sourceAuthority.governance_source as unknown as Record<string, unknown>)
    .formPresentationMode = 'dialog';
}
assert.throws(
  () => decodeContractV2Snapshot(invalidGovernancePresentationSnapshot),
  /formPresentationMode.*must equal task or workspace/,
);

const schemaFormStructureRoles = (
  contractV2Schema.$defs.formStructureRoleName.enum as string[]
);
assert.deepEqual(
  [...CONTRACT_V2_FORM_STRUCTURE_ROLES].sort(),
  [...schemaFormStructureRoles].sort(),
  'TypeScript and JSON Schema canonical form-structure role vocabularies must remain identical',
);

const invalidRoleSnapshot = snapshot() as ContractV2Snapshot & { formStructureContract?: Record<string, unknown> };
invalidRoleSnapshot.formStructureContract = governedFormStructure('context') as unknown as Record<string, unknown>;
((invalidRoleSnapshot.formStructureContract.fieldRoles as Record<string, Record<string, unknown>>).name).role = 'invented_role';
assert.throws(() => decodeContractV2Snapshot(invalidRoleSnapshot), /unsupported form structure role invented_role/);

const unknownStructureFieldSnapshot = snapshot() as ContractV2Snapshot & { formStructureContract?: Record<string, unknown> };
unknownStructureFieldSnapshot.formStructureContract = {
  ...governedFormStructure('context'), presentationColor: 'red',
};
assert.throws(() => decodeContractV2Snapshot(unknownStructureFieldSnapshot), /presentationColor is not allowed/);

const missingStructureAuthoritySnapshot = snapshot() as ContractV2Snapshot & { formStructureContract?: Record<string, unknown> };
missingStructureAuthoritySnapshot.formStructureContract = governedFormStructure('context') as unknown as Record<string, unknown>;
delete missingStructureAuthoritySnapshot.formStructureContract.sourceAuthority;
assert.throws(() => decodeContractV2Snapshot(missingStructureAuthoritySnapshot), /sourceAuthority.*must be an object/);

const missingPresentationModeSnapshot = snapshot() as ContractV2Snapshot & { formStructureContract?: Record<string, unknown> };
missingPresentationModeSnapshot.formStructureContract = governedFormStructure('context') as unknown as Record<string, unknown>;
delete missingPresentationModeSnapshot.formStructureContract.presentationMode;
assert.throws(
  () => decodeContractV2Snapshot(missingPresentationModeSnapshot),
  /presentationMode.*must equal task or workspace/,
  'form shape authority must be explicit rather than inferred from the legacy mode label',
);

const legacyStructureSnapshot = snapshot() as ContractV2Snapshot & { formStructureContract?: Record<string, unknown> };
legacyStructureSnapshot.formStructureContract = governedFormStructure('context') as unknown as Record<string, unknown>;
legacyStructureSnapshot.formStructureContract.structureVersion = '1.0';
delete legacyStructureSnapshot.formStructureContract.presentationMode;
assert.equal(
  decodeContractV2Snapshot(legacyStructureSnapshot).formStructureContract?.presentationMode,
  'workspace',
  'a deployed 1.0 structure must take the explicit conservative workspace compatibility path',
);

const decoderBypassSnapshot = snapshot();
decoderBypassSnapshot.formStructureContract = governedFormStructure('context');
const decodedBypassStore = createContractV2Store(decodeContractV2Snapshot(decoderBypassSnapshot));
const invalidBypassStore = {
  ...decodedBypassStore,
  snapshot: {
    ...decodedBypassStore.snapshot,
    formStructureContract: { ...decodedBypassStore.snapshot.formStructureContract!, presentationMode: undefined },
  },
} as unknown as typeof decodedBypassStore;
assert.throws(
  () => presentContractV2Form(invalidBypassStore, 'edit'),
  /CANONICAL_FORM_PRESENTATION_MODE_MISSING/,
  'a store constructed outside the decoder must not silently default a missing presentation authority',
);

const structurePresentationSnapshot = snapshot();
structurePresentationSnapshot.formStructureContract = {
  ...governedFormStructure('context'),
  navigation: { title: 'Authoritative task title' },
  fieldLabels: { name: 'Contract name' },
  fieldRoles: {
    name: { role: 'context', slot: 'governed', group: 'identity' },
    state: { role: 'context', slot: 'governed', group: 'identity' },
  },
  slots: [{
    slot: 'governed', title: 'Governed', role: 'context', readonly: true, fieldRefs: ['name', 'state'],
    groups: [{
      name: 'identity', title: 'Contract identity', role: 'context', fieldRefs: ['name', 'state'],
      fieldLabels: { state: 'Contract status' }, columns: 2,
    }],
  }],
};
structurePresentationSnapshot.layoutContract.containerTree[0].formStructureRole = {
  role: 'risk', slot: 'governed', group: 'identity',
};
// The projection resolves the formal group column authority onto the container
// itself (``_apply_form_structure_columns_to_tree``); the presenter must
// present that resolved declaration instead of re-resolving the structure
// contract, so the fixture declares it exactly as the projection emits it.
structurePresentationSnapshot.layoutContract.containerTree[0].columns = 2;
structurePresentationSnapshot.layoutContract.containerTree[0].span = 16;
structurePresentationSnapshot.layoutContract.containerTree[0].styleToken = 'surface.task.identity';
Object.assign(structurePresentationSnapshot.layoutContract.containerTree[0], {
  displayLabel: 'Identity display', semanticTitle: 'Identity semantic', semanticAnchor: 'identity-anchor',
  filename: 'attachment_name', badge: { field: 'state' }, options: { collapsible: true },
  class: 'native-identity', fieldSize: 'large', size: 'lg',
});
structurePresentationSnapshot.statusContract.widgetStatus[0].placeholder = 'Contract placeholder';
const structurePresentationModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(structurePresentationSnapshot)),
  'edit',
);
assert.equal(
  structurePresentationModel.shell.title,
  'Authoritative task title',
  'the formal form-structure navigation title must reach the canonical shell',
);
const structurePresentationFields = collectFields(structurePresentationModel.zones.primary);
assert.equal(
  structurePresentationFields.find((field) => field.fieldCode === 'name')?.label,
  'Contract name',
  'top-level form-structure field labels must override layout widget display labels',
);
assert.equal(
  structurePresentationFields.find((field) => field.fieldCode === 'state')?.label,
  'Contract status',
  'group-scoped form-structure field labels must reach their canonical fields',
);
assert.equal(
  structurePresentationModel.zones.primary[0].title,
  'Contract identity',
  'the matching formal group title must override the repeated native container title',
);
assert.equal(
  structurePresentationModel.zones.primary[0].columns,
  2,
  'the projection-resolved container column authority must reach the canonical node',
);

for (const invalidColumns of [undefined, 0, 5, 7, 25]) {
  const invalidGrid = snapshot();
  (invalidGrid.layoutContract.containerTree[0] as Record<string, unknown>).columns = invalidColumns;
  assert.throws(() => decodeContractV2Snapshot(invalidGrid), /columns/, 'missing or nonintegral grid tracks stop decoding');
}
for (const invalidColumns of [5, 25]) {
  const invalidStructure = structuredClone(structurePresentationSnapshot);
  (invalidStructure.formStructureContract as unknown as Record<string, unknown>).columns = invalidColumns;
  assert.throws(() => decodeContractV2Snapshot(invalidStructure), /columns/, 'formal structure columns obey the same coordinate domain');
}

const declaredColumnsSnapshot = snapshot();
declaredColumnsSnapshot.layoutContract.containerTree[0].columns = 4;
assert.equal(
  presentContractV2Form(createContractV2Store(declaredColumnsSnapshot), 'edit').zones.primary[0].columns,
  4,
  'a declared container column count must reach the canonical node unchanged: the presenter adds no minimum and no clamp of its own',
);
assert.equal(
  structurePresentationModel.zones.primary[0].semanticRole,
  'context',
  'the formal group role must override a stale duplicated layout role carrier',
);
assert.equal(
  structurePresentationFields.find((field) => field.fieldCode === 'name')?.readonly,
  true,
  'a readonly formal slot must remain readonly even when widget status permits editing',
);
assert.deepEqual(
  {
    role: structurePresentationFields.find((field) => field.fieldCode === 'name')?.semanticRole,
    slot: structurePresentationFields.find((field) => field.fieldCode === 'name')?.semanticSlot,
    group: structurePresentationFields.find((field) => field.fieldCode === 'name')?.semanticGroup,
  },
  { role: 'context', slot: 'governed', group: 'identity' },
  'top-level fieldRoles must be the semantic identity authority consumed by the presenter',
);
assert.equal(
  structurePresentationFields.find((field) => field.fieldCode === 'name')?.placeholder,
  'Contract placeholder',
  'widget status placeholder authority must reach the canonical field',
);
assert.equal(
  canonicalFieldToFormSection(structurePresentationFields.find((field) => field.fieldCode === 'name')!).inputPlaceholder,
  'Contract placeholder',
  'canonical placeholder authority must reach the professional field adapter',
);
assert.deepEqual(
  {
    version: structurePresentationFields.find((field) => field.fieldCode === 'name')?.componentResolution.contractVersion,
    rendererVersion: structurePresentationFields.find((field) => field.fieldCode === 'name')?.componentResolution.rendererVersion,
    supportedContractVersion: structurePresentationFields.find((field) => field.fieldCode === 'name')?.componentResolution.supportedContractVersion,
    pageContractVersion: structurePresentationFields.find((field) => field.fieldCode === 'name')?.pageContractVersion,
  },
  {
    version: '2.7.0',
    rendererVersion: '1.0.0',
    supportedContractVersion: '>=2.0.0 <2.8.0',
    pageContractVersion: '2.7.0',
  },
  'semantic implementation, renderer version and page Contract V2 version must reach the presentation model',
);

assert.deepEqual(
  {
    span: structurePresentationModel.zones.primary[0].span,
    styleToken: structurePresentationModel.zones.primary[0].styleToken,
  },
  { span: 16, styleToken: 'surface.task.identity' },
  'container geometry and style-token identities must survive canonical projection',
);
assert.equal(
  structurePresentationModel.zones.primary[0].span,
  16,
  'the canonical node span must remain available to the professional layout adapter',
);
const structureNativeNode = buildCanonicalNativeFormBridge(structurePresentationModel).primaryNodes[0];
assert.deepEqual(
  {
    displayLabel: structureNativeNode.displayLabel,
    semanticTitle: structureNativeNode.semanticTitle,
    semanticAnchor: structureNativeNode.semanticAnchor,
    filename: structureNativeNode.filename,
    badge: structureNativeNode.badge,
    options: structureNativeNode.options,
    class: structureNativeNode.class,
    fieldSize: structureNativeNode.fieldSize,
    size: structureNativeNode.size,
  },
  {
    displayLabel: 'Identity display', semanticTitle: 'Identity semantic', semanticAnchor: 'identity-anchor',
    filename: 'attachment_name', badge: { field: 'state' }, options: { collapsible: true },
    class: 'native-identity', fieldSize: 'large', size: 'lg',
  },
  'formal native presentation metadata must survive decoder, presenter, and the professional native bridge',
);
const nativeFieldProjectionSnapshot = snapshot();
Object.assign(nativeFieldProjectionSnapshot.layoutContract.containerTree[0].children[0], {
  filename: 'name_filename', domain: [['active', '=', true]], context: { source: 'contract' },
  options: { no_create: true }, class: 'contract-field-wide', fieldSize: 'large', size: 'lg', col: 2,
  fields: ['name'],
});
const nativeFieldNode = buildCanonicalNativeFormBridge(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(nativeFieldProjectionSnapshot)), 'edit',
)).primaryNodes[0].children?.[0];
assert.deepEqual(
  {
    name: nativeFieldNode?.name, filename: nativeFieldNode?.filename, domain: nativeFieldNode?.domain,
    context: nativeFieldNode?.context, options: nativeFieldNode?.options, class: nativeFieldNode?.class,
    attributeClass: nativeFieldNode?.attributes?.class, fieldSize: nativeFieldNode?.fieldSize,
    size: nativeFieldNode?.size, col: nativeFieldNode?.col, fields: nativeFieldNode?.fields,
  },
  {
    name: 'name', filename: 'name_filename', domain: [['active', '=', true]], context: { source: 'contract' },
    options: { no_create: true }, class: 'contract-field-wide', attributeClass: 'contract-field-wide',
    fieldSize: 'large', size: 'lg', col: 2, fields: ['name'],
  },
  'field containers must keep their formal native metadata through the professional native bridge',
);
const invalidNativeFieldsSnapshot = snapshot();
(invalidNativeFieldsSnapshot.layoutContract.containerTree[0].children[0] as unknown as Record<string, unknown>).fields = 'name';
assert.throws(
  () => decodeContractV2Snapshot(invalidNativeFieldsSnapshot),
  /layoutContract\.containerTree\[0\]\.children\[0\]\.fields must be an array/,
  'native field membership must remain strict instead of silently discarding an invalid carrier',
);
const invalidBooleanAuthoritySnapshot = snapshot();
(invalidBooleanAuthoritySnapshot.actionContract.actionRuleList[0] as unknown as Record<string, unknown>).allowed = 'true';
(invalidBooleanAuthoritySnapshot.statusContract.widgetStatus[0] as unknown as Record<string, unknown>).readonly = 0;
(invalidBooleanAuthoritySnapshot.layoutContract.containerTree[0] as unknown as Record<string, unknown>).visible = 'true';
assert.throws(
  () => decodeContractV2Snapshot(invalidBooleanAuthoritySnapshot),
  (error: unknown) => {
    const message = String(error);
    return message.includes('actionContract.actionRuleList[0].allowed must be a boolean')
      && message.includes('statusContract.widgetStatus[0].readonly must be a boolean')
      && message.includes('layoutContract.containerTree[0].visible must be a boolean');
  },
  'invalid visual and permission booleans must fail closed across layout, action, and status contracts',
);
const invalidObjectAuthoritySnapshot = snapshot();
(invalidObjectAuthoritySnapshot.layoutContract.containerTree[0] as unknown as Record<string, unknown>).attributes = [];
(invalidObjectAuthoritySnapshot.actionContract.actionRuleList[0] as unknown as Record<string, unknown>).target = 'record';
(invalidObjectAuthoritySnapshot.statusContract.globalStatus as unknown as Record<string, unknown>).modelRights = 'write';
(invalidObjectAuthoritySnapshot.dataContract.tableRows as unknown as Record<string, unknown>).lines = {};
(invalidObjectAuthoritySnapshot.dataContract.dataSource as unknown as Record<string, unknown>).primary = [];
assert.throws(
  () => decodeContractV2Snapshot(invalidObjectAuthoritySnapshot),
  (error: unknown) => {
    const message = String(error);
    return message.includes('layoutContract.containerTree[0].attributes must be an object')
      && message.includes('actionContract.actionRuleList[0].target must be an object')
      && message.includes('statusContract.globalStatus.modelRights must be an object')
      && message.includes('dataContract.tableRows.lines must be an array')
      && message.includes('dataContract.dataSource.primary must be an object');
  },
  'invalid object and row-map carriers must fail closed instead of becoming empty authority',
);
const invalidWidgetAuthoritySnapshot = snapshot();
const invalidWidget = invalidWidgetAuthoritySnapshot.layoutContract.containerTree[0].children[0]
  .widgetList[0] as unknown as Record<string, unknown>;
invalidWidget.widgetType = 'char';
invalidWidget.fieldType = 'char';
invalidWidget.occurrenceIndex = '1';
assert.throws(
  () => decodeContractV2Snapshot(invalidWidgetAuthoritySnapshot),
  (error: unknown) => {
    const message = String(error);
    return message.includes('unsupported widget type char')
      && message.includes('fieldType is not allowed')
      && message.includes('occurrenceIndex must be a positive integer');
  },
  'widget projection must accept only the formal schema vocabulary and typed occurrence identity',
);
const invalidEnvelopeSnapshot = snapshot() as unknown as Record<string, unknown>;
invalidEnvelopeSnapshot.parallelLayout = {};
const invalidRuntime = invalidEnvelopeSnapshot.runtimeContract as Record<string, unknown>;
invalidRuntime.lazyContainer = 'section.identity';
invalidRuntime.hydration = [];
invalidRuntime.patchOperations = ['replace', 'replace'];
invalidRuntime.aiEnvelope = { mode: 'execute', executable: true, allowed: 'yes', capabilities: ['summarize', 'summarize'] };
assert.throws(
  () => decodeContractV2Snapshot(invalidEnvelopeSnapshot),
  (error: unknown) => {
    const message = String(error);
    return message.includes('$.parallelLayout is not allowed')
      && message.includes('runtimeContract.lazyContainer must be an array')
      && message.includes('runtimeContract.hydration must be an object')
      && message.includes('runtimeContract.patchOperations[1] duplicates replace')
      && message.includes('runtimeContract.aiEnvelope.mode must equal suggestion')
      && message.includes('runtimeContract.aiEnvelope.executable must not be true')
      && message.includes('runtimeContract.aiEnvelope.allowed must be a boolean')
      && message.includes('runtimeContract.aiEnvelope.capabilities[1] duplicates summarize');
  },
  'the V2 envelope and runtime policy must reject undeclared or malformed parallel authority',
);
const deliveredSnapshot = snapshot();
deliveredSnapshot.pageInfo.deliveryProfile = 'full';
deliveredSnapshot.runtimeContract.deliveryProfile = 'full';
deliveredSnapshot.meta.deliveryTrim = {
  clientType: 'web_pc', deliveryProfile: 'full', compact: false,
  limits: { containers: null, widgets: null, actions: null },
  original: { containers: 2, widgets: 3, actions: 1 },
  delivered: { containers: 2, widgets: 3, actions: 1 },
  omitted: { containers: 0, widgets: 0, actions: 0 },
};
assert.equal(decodeContractV2Snapshot(deliveredSnapshot).meta.deliveryTrim?.deliveryProfile, 'full');
const mismatchedDeliverySnapshot = structuredClone(deliveredSnapshot);
mismatchedDeliverySnapshot.runtimeContract.deliveryProfile = 'mobile_compact';
assert.throws(
  () => decodeContractV2Snapshot(mismatchedDeliverySnapshot),
  /delivery profile identities must match/,
  'client delivery identity must remain consistent across page, runtime, and trim evidence',
);
const invalidActionCollectionsSnapshot = snapshot();
const invalidActionCollections = (
  invalidActionCollectionsSnapshot.actionContract.actionRuleList[0] as unknown as Record<string, unknown>
);
invalidActionCollections.targetIds = ['page.root', 'page.root'];
invalidActionCollections.visibleProfiles = 'edit';
invalidActionCollections.presentationPriority = '100';
assert.throws(
  () => decodeContractV2Snapshot(invalidActionCollectionsSnapshot),
  (error: unknown) => {
    const message = String(error);
    return message.includes('targetIds[1] duplicates page.root')
      && message.includes('visibleProfiles must be an array')
      && message.includes('presentationPriority must be an integer');
  },
  'action target, profile, and priority authority must remain strictly typed and unambiguous',
);
const nativeStaticConstraintSnapshot = snapshot();
nativeStaticConstraintSnapshot.layoutContract.containerTree[0].children[0].readonly = true;
nativeStaticConstraintSnapshot.layoutContract.containerTree[0].children[0].required = true;
nativeStaticConstraintSnapshot.layoutContract.containerTree[0].children[1].invisible = true;
const nativeStaticConstraintFields = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(nativeStaticConstraintSnapshot)), 'edit',
).zones.primary[0].children.flatMap((node) => node.fields);
assert.deepEqual(
  {
    nameReadonly: nativeStaticConstraintFields.find((field) => field.fieldCode === 'name')?.readonly,
    nameRequired: nativeStaticConstraintFields.find((field) => field.fieldCode === 'name')?.required,
    stateVisible: nativeStaticConstraintFields.find((field) => field.fieldCode === 'state')?.visible,
  },
  { nameReadonly: true, nameRequired: true, stateVisible: false },
  'explicit static native constraints must not be revived by permissive runtime status',
);
// The native Python comparison marker survives contract decoding and presentation.
for (const [actual, expected] of [[[7], true], [[7, 8], false], [['7'], false]] as const) {
  const typed = snapshot();
  typed.layoutContract.containerTree[0].children[0].readonly = {
    kind: 'field_compare', semantics: 'python', field: 'line_ids', operator: '==', value: [7],
  };
  const fields = presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(typed)), 'edit',
    { line_ids: actual }).zones.primary[0].children.flatMap((node) => node.fields);
  assert.equal(fields.find((field) => field.fieldCode === 'name')?.readonly, expected,
    'native Python comparison preserves complete typed lists through the canonical presenter');
}
const unknownComparisonSnapshot = snapshot();
unknownComparisonSnapshot.layoutContract.containerTree[0].children[0].readonly = {
  kind: 'field_compare', semantics: 'unknown', field: 'line_ids', operator: '==', value: [7],
};
assert.throws(() => presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(unknownComparisonSnapshot)), 'edit'),
  { name: 'ContractGapError' }, 'unknown comparison semantics must stop canonical presentation');
console.log('[canonical_form_presenter] typed native comparison cases PASS count=4');
// Context is a declared namespace: missing key uses its declared default;
// absent namespace is a contract defect and editable values cannot forge it.
const contextTruthy = { kind: 'value_truthy', semantics: 'python',
  value_expr: { kind: 'context_get', key: 'lock', default: true } };
for (const [context, expected] of [[{}, true], [{ lock: false }, false], [{ lock: null }, false], [{ lock: [] }, false]] as const) {
  const candidate = snapshot();
  candidate.dataContract.dataMeta.sourceContext = { context };
  candidate.dataContract.mainData['$native.context'] = { lock: !expected };
  candidate.layoutContract.containerTree[0].children[0].readonly = contextTruthy;
  const store = createContractV2Store(decodeContractV2Snapshot(candidate));
  const live = { '$native.context': { lock: !expected } };
  const fields = presentContractV2Form(store, 'edit', live).zones.primary[0].children.flatMap((node) => node.fields);
  assert.equal(fields.find((field) => field.fieldCode === 'name')?.readonly, expected);
  assert.deepEqual(resolveContractV2ModifierValues(store, live)['$native.context'], context);
  assert.deepEqual(resolveDeclaredModifierFieldValue(resolveContractV2ModifierValues(store), live, '$native.context'), context);
}
const missingContextSnapshot = snapshot();
missingContextSnapshot.dataContract.mainData['$native.context'] = { lock: false };
missingContextSnapshot.layoutContract.containerTree[0].children[0].readonly = contextTruthy;
assert.throws(() => presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(missingContextSnapshot)), 'edit'),
  { name: 'ContractGapError' }, 'a default argument must not conceal a missing context namespace');
const contextAction = snapshot();
contextAction.actionContract.actionRuleList[0].invisible = { kind: 'value_truthy', semantics: 'python',
  value_expr: { kind: 'context_get', key: 'hide', default: false } };
contextAction.statusContract.buttonStatus[0].visible = false;
contextAction.statusContract.buttonStatus[0].reasonCode = 'ACTION_NOT_VISIBLE_IN_STATE';
for (const [hide, expectedCount] of [[false, 1], [true, 0]] as const) {
  contextAction.dataContract.dataMeta.sourceContext = { context: { hide } };
  const shown = presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(contextAction)), 'edit',
    { '$native.context': { hide: !hide } });
  assert.equal(shown.actionBar.length, expectedCount, 'context dependency readiness and action renderer share the binding');
}
console.log('[canonical_form_presenter] native context binding cases PASS count=7');
const resolvedModifierValues = new Proxy<Record<string, unknown>>(Object.freeze({ state: 'draft' }), {
  ownKeys() {
    throw new Error('resolved modifier values must not be merged a second time');
  },
});
assert.doesNotThrow(
  () => presentContractV2Form(store, 'edit', undefined, { resolvedModifierValues }),
  'presenter consumes one already-resolved modifier value set',
);
const nativeDynamicConstraintSnapshot = snapshot();
nativeDynamicConstraintSnapshot.layoutContract.containerTree[0].children[0].readonly = {
  kind: 'field_compare', field: 'state', operator: '=', value: 'approved',
};
nativeDynamicConstraintSnapshot.layoutContract.containerTree[0].children[0].required = {
  kind: 'field_truthy', field: 'needs_name',
};
nativeDynamicConstraintSnapshot.layoutContract.containerTree[0].children[1].invisible = {
  kind: 'field_compare', field: 'state', operator: '=', value: 'approved',
};
const nativeDynamicFields = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(nativeDynamicConstraintSnapshot)),
  'edit',
  { state: 'approved', needs_name: true },
).zones.primary[0].children.flatMap((node) => node.fields);
assert.deepEqual(
  {
    nameReadonly: nativeDynamicFields.find((field) => field.fieldCode === 'name')?.readonly,
    nameRequired: nativeDynamicFields.find((field) => field.fieldCode === 'name')?.required,
    stateVisible: nativeDynamicFields.find((field) => field.fieldCode === 'state')?.visible,
  },
  { nameReadonly: true, nameRequired: true, stateVisible: false },
  'native modifier ASTs must consume current form values through the shared modifier engine',
);

const fieldAuthSnapshot = snapshot();
fieldAuthSnapshot.statusContract.widgetStatus[0].auth = 'read';
fieldAuthSnapshot.statusContract.widgetStatus[0].readonly = false;
const fieldAuthName = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(fieldAuthSnapshot)),
  'edit',
).zones.primary).find((field) => field.fieldCode === 'name')!;
assert.equal(fieldAuthName.auth, 'read', 'field-level auth must survive canonical projection');
assert.equal(fieldAuthName.readonly, true, 'field-level read authority must not become editable through page authority');
assert.equal(
  canonicalFieldToFormSection(fieldAuthName).auth,
  'read',
  'field auth must reach the professional component adapter and semantic DOM carrier',
);

const stricterFieldStatusSnapshot = snapshot();
const stricterNameWidget = stricterFieldStatusSnapshot.layoutContract.containerTree[0].children[0].widgetList[0];
Object.assign(stricterNameWidget.fieldDescriptor!, { invisible: false, readonly: false, required: false });
const stricterNameStatus = stricterFieldStatusSnapshot.statusContract.widgetStatus
  .find((status) => status.widgetId === 'field.name')!;
Object.assign(stricterNameStatus, { visible: false, readonly: true, required: true });
const stricterFieldStatus = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(stricterFieldStatusSnapshot)),
  'edit',
).zones.primary).find((field) => field.fieldCode === 'name')!;
assert.deepEqual(
  {
    visible: stricterFieldStatus.visible,
    readonly: stricterFieldStatus.readonly,
    required: stricterFieldStatus.required,
  },
  { visible: false, readonly: true, required: true },
  'effective widget status may be stricter than the static field descriptor',
);

for (const [key, descriptorValue, statusValue] of [
  ['invisible', true, true],
  ['readonly', true, false],
  ['required', true, false],
] as const) {
  const inconsistent = snapshot();
  const widget = inconsistent.layoutContract.containerTree[0].children[0].widgetList[0];
  const status = inconsistent.statusContract.widgetStatus.find((row) => row.widgetId === 'field.name')!;
  Object.assign(widget.fieldDescriptor!, { [key]: descriptorValue });
  if (key === 'invisible') status.visible = statusValue;
  else status[key] = statusValue;
  assert.throws(
    () => presentContractV2Form(
      createContractV2Store(decodeContractV2Snapshot(inconsistent)),
      'edit',
    ),
    new RegExp(`field\\.name\\.status_consistency\\.${key}`),
    `effective widget status cannot relax descriptor ${key}`,
  );
}

const widgetIdentitySnapshot = snapshot();
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].widgetType = 'radio';
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].fieldDescriptor!.widgetType = 'radio';
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].nativeLocator = '/form/sheet/group/field[1]';
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].occurrenceIndex = 1;
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].nativeIdentity = {
  schemaVersion: '1.0.0',
  model: 'x.document',
  viewType: 'form',
  viewId: 801,
  viewXmlId: 'x.document_form',
  viewContentHash: '1'.repeat(64),
  viewStructureKey: `struct.v1.${'2'.repeat(24)}`,
  crossEnvironmentStable: true,
  kind: 'field',
  name: 'name',
  nativeLocator: '/form/sheet/group/field[1]',
  occurrenceIndex: 1,
  sourcePosition: 7,
  occurrenceKey: `occ.v1.${'3'.repeat(24)}`,
  authoritative: true,
  sourceAuthority: {
    kind: 'ir.ui.view',
    projectionOnly: true,
    noBusinessFactAuthority: true,
  },
};
widgetIdentitySnapshot.layoutContract.containerTree[0].children[0].widgetList[0].sourcePosition = 7;
const widgetIdentityField = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(widgetIdentitySnapshot)),
  'edit',
).zones.primary).find((field) => field.fieldCode === 'name')!;
assert.deepEqual(
  {
    widget: canonicalFieldToFormSection(widgetIdentityField).widget,
    nativeLocator: canonicalFieldToFormSection(widgetIdentityField).nativeLocator,
    occurrenceIndex: canonicalFieldToFormSection(widgetIdentityField).occurrenceIndex,
    sourcePosition: canonicalFieldToFormSection(widgetIdentityField).sourcePosition,
  },
  {
    widget: 'radio', nativeLocator: '/form/sheet/group/field[1]', occurrenceIndex: 1, sourcePosition: 7,
  },
  'widget kind and native occurrence identity must reach the professional field adapter',
);

const selectorReadonlySnapshot = snapshot();
selectorReadonlySnapshot.statusContract.selectorStatus = [{
  selector: 'field.*', readonly: true, reasonCode: 'ROLE_READONLY',
}];
const selectorReadonlyFields = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(selectorReadonlySnapshot)),
  'edit',
).zones.primary);
assert.equal(
  selectorReadonlyFields.find((field) => field.fieldCode === 'name')?.readonly,
  true,
  'selector readonly authority must reach every matching canonical field',
);
assert.equal(
  selectorReadonlyFields.find((field) => field.fieldCode === 'name')?.reasonCode,
  'ROLE_READONLY',
  'selector denial reason must survive canonical projection',
);

const selectorHiddenSnapshot = snapshot();
selectorHiddenSnapshot.statusContract.selectorStatus = [{
  selector: 'section.identity', visible: false, reasonCode: 'SECTION_HIDDEN',
}];
const selectorHiddenModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(selectorHiddenSnapshot)),
  'edit',
);
assert.equal(selectorHiddenModel.zones.primary[0].visible, false, 'selector visibility must govern matching containers');
assert.equal(
  collectFields(selectorHiddenModel.zones.primary)[0]?.visible,
  false,
  'a selector-hidden container must hide its descendant fields',
);

const legacyChildCarrierSnapshot = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
legacyChildCarrierSnapshot.layoutContract.containerTree[0].tabs = [];
assert.throws(() => decodeContractV2Snapshot(legacyChildCarrierSnapshot), /tabs is not allowed/);

const invalidChildrenSnapshot = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
invalidChildrenSnapshot.layoutContract.containerTree[0].children = 'not-an-array';
assert.throws(() => decodeContractV2Snapshot(invalidChildrenSnapshot), /children must be an array/);

const unknownOwnerSnapshot = snapshot();
unknownOwnerSnapshot.layoutContract.containerTree[0].children[0].widgetList[0].ownerContainerId = 'missing.owner';
assert.throws(() => decodeContractV2Snapshot(unknownOwnerSnapshot), /references unknown owner missing.owner/);

const duplicateWidgetSnapshot = snapshot();
duplicateWidgetSnapshot.layoutContract.containerTree[0].children[1].widgetList.push({
  ...duplicateWidgetSnapshot.layoutContract.containerTree[0].children[0].widgetList[0],
  ownerContainerId: 'field.state',
});
assert.throws(() => decodeContractV2Snapshot(duplicateWidgetSnapshot), /duplicate widget identity field.name/);
assert.deepEqual(resolveContractV2EffectiveFormCapabilities(store), {
  read: true, write: true, create: true, unlink: true, duplicate: true,
});
assert.equal(store.snapshot.statusContract.globalStatus.effectiveRenderProfile, 'edit');
const descriptorSelectionSnapshot = snapshot();
const descriptorSelectionWidget = descriptorSelectionSnapshot.layoutContract.containerTree[0].children[1].widgetList[0];
delete descriptorSelectionWidget.componentConfig.selection;
descriptorSelectionWidget.fieldDescriptor = {
  schemaVersion: '1.0.0',
  fieldCode: 'state',
  label: 'State',
  fieldType: 'selection',
  widgetType: 'select',
  semanticType: 'status',
  selection: [['draft', 'Draft'], ['done', 'Done']],
};
assert.deepEqual(
  resolveContractV2FieldDescriptorMap(createContractV2Store(descriptorSelectionSnapshot)).state?.selection,
  [['draft', 'Draft'], ['done', 'Done']],
  'native fieldDescriptor selection must remain available to statusbar rendering',
);
descriptorSelectionSnapshot.statusContract.widgetStatus.find((status) => status.widgetId === 'field.state')!.visible = true;
const descriptorSelectionModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(descriptorSelectionSnapshot)),
  'edit',
);
const descriptorSelectionField = collectFields(descriptorSelectionModel.zones.primary)
  .find((field) => field.fieldCode === 'state')!;
assert.deepEqual(
  canonicalFieldToFormSection(descriptorSelectionField).selectionOptions,
  [{ value: 'draft', label: 'Draft' }, { value: 'done', label: 'Done' }],
  'canonical form controls must consume selection projected by fieldDescriptor',
);
assert.deepEqual(
  canonicalFieldToFormSection({
    ...descriptorSelectionField,
    componentConfig: {
      ...descriptorSelectionField.componentConfig,
      selection: [['draft', '']],
    },
  }).selectionOptions,
  [{ value: 'draft', label: 'Draft' }, { value: 'done', label: 'Done' }],
  'componentConfig selection is transport-only and cannot override or invalidate the canonical descriptor selection',
);
assert.throws(
  () => canonicalFieldToFormSection({
    ...descriptorSelectionField,
    componentConfig: { fieldType: 'selection' },
    fieldDescriptor: { type: 'selection' },
  }),
  { name: 'ContractGapError' },
  'a selection field without a valid selection declaration must stop before rendering an empty control',
);
const descriptorWidgetOptionsSnapshot = snapshot();
const relationScopeSnapshot = snapshot();
const relationScopeWidget = relationScopeSnapshot.layoutContract.containerTree[0].children[0].widgetList[0];
relationScopeWidget.fieldDescriptor = {
  schemaVersion: '1.0.0', fieldCode: 'name', label: 'Name',
  fieldType: 'many2one', widgetType: 'many2one', semanticType: 'relation',
  relation: 'x.source',
  domain: "[('project_id', '=', project_id), ('state', '=', 'confirmed')]",
  context: { active_test: false },
};
const declaredRelationScope = resolveContractV2FieldDescriptorMap(createContractV2Store(relationScopeSnapshot)).name;
assert.equal(declaredRelationScope.domain, relationScopeWidget.fieldDescriptor.domain,
  'field descriptor query restrictions must survive store projection without component overrides');
assert.deepEqual(declaredRelationScope.context, { active_test: false },
  'declared relation context must survive store projection');
relationScopeWidget.componentConfig.domain = [];
relationScopeWidget.componentConfig.context = {};
const overriddenRelationScope = resolveContractV2FieldDescriptorMap(createContractV2Store(relationScopeSnapshot)).name;
assert.equal(
  overriddenRelationScope.domain,
  relationScopeWidget.fieldDescriptor.domain,
  'componentConfig domain is transport-only and cannot override the canonical descriptor',
);
assert.deepEqual(
  overriddenRelationScope.context,
  relationScopeWidget.fieldDescriptor.context,
  'componentConfig context is transport-only and cannot override the canonical descriptor',
);
console.log('[canonical_form_presenter] relation descriptor domain/context projection PASS count=4');
descriptorWidgetOptionsSnapshot.layoutContract.containerTree[0].children[0].widgetList[0].fieldDescriptor!.widgetOptions = {
  no_create: true,
  no_quick_create: true,
};
assert.deepEqual(
  resolveContractV2FieldDescriptorMap(createContractV2Store(descriptorWidgetOptionsSnapshot)).name?.widgetOptions,
  { no_create: true, no_quick_create: true },
  'canonical widget options must remain structured and available to field rendering',
);
const model = presentContractV2Form(store, 'edit');
assert.deepEqual(model.responsive, {
  adaptMode: 'pc',
  layoutHints: { mobileColumns: 1 },
}, 'canonical responsive authority must preserve the delivered adapt mode and layout hints');
const hiddenActionSnapshot = snapshot();
hiddenActionSnapshot.actionContract.actionRuleList[0].invisible = true;
assert.deepEqual(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(hiddenActionSnapshot)), 'edit').actionBar,
  [],
  'an explicitly hidden action definition must not be revived by a visible button status',
);
const conditionalActionSnapshot = snapshot();
conditionalActionSnapshot.dataContract.mainData.blocked = false;
conditionalActionSnapshot.actionContract.actionRuleList[0].invisible = {
  kind: 'field_compare', field: 'state', operator: '=', value: 'approved',
};
conditionalActionSnapshot.actionContract.actionRuleList[0].modifiers = {
  disabled: { kind: 'field_truthy', field: 'blocked' },
};
const conditionalActionStore = createContractV2Store(decodeContractV2Snapshot(conditionalActionSnapshot));
assert.equal(
  presentContractV2Form(conditionalActionStore, 'edit').actionBar.length,
  1,
  'a conditional action must remain visible while its formal invisible AST evaluates false',
);
assert.equal(
  presentContractV2Form(conditionalActionStore, 'edit', { state: 'approved' }).actionBar.length,
  0,
  'the action invisible AST must react to current form values without a model-specific branch',
);
assert.equal(
  presentContractV2Form(conditionalActionStore, 'edit', { blocked: true }).actionBar[0]?.enabled,
  false,
  'the action disabled AST must constrain an otherwise enabled action',
);
const actionReasonSnapshot = snapshot();
actionReasonSnapshot.actionContract.actionRuleList[0].enabled = false;
actionReasonSnapshot.actionContract.actionRuleList[0].disabled = true;
actionReasonSnapshot.actionContract.actionRuleList[0].reasonCode = 'WORKFLOW_BLOCKED';
actionReasonSnapshot.statusContract.buttonStatus[0].reasonCode = '';
assert.equal(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(actionReasonSnapshot)), 'edit')
    .actionBar[0]?.reasonCode,
  'WORKFLOW_BLOCKED',
  'the formal action denial reason must survive when status does not provide a more specific reason',
);
actionReasonSnapshot.actionContract.actionRuleList[0].reasonMessage = '先补齐办理依据';
assert.equal(presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(actionReasonSnapshot)), 'edit').actionBar[0]?.reasonMessage, '先补齐办理依据');
actionReasonSnapshot.statusContract.buttonStatus[0].reasonCode = 'PAYMENT_EXECUTION_BASIS_MISSING';
assert.equal(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(actionReasonSnapshot)), 'edit').actionBar[0]?.reasonMessage,
  '先补齐办理依据',
  'a status reason code without a status message must retain the action-authored user message',
);
actionReasonSnapshot.statusContract.buttonStatus[0].reasonCode = 'ACL_DENIED';
actionReasonSnapshot.statusContract.buttonStatus[0].reasonMessage = '当前角色不可办理';
assert.equal(presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(actionReasonSnapshot)), 'edit').actionBar[0]?.reasonMessage, '当前角色不可办理');
for (const value of [42, { message: 'wrong' }]) {
  const invalid = snapshot();
  (invalid.actionContract.actionRuleList[0] as Record<string, unknown>).reasonMessage = value;
  assert.throws(() => decodeContractV2Snapshot(invalid));
}
const unpairedMessage = snapshot();
unpairedMessage.statusContract.buttonStatus[0].reasonMessage = '没有对应拒绝代码';
unpairedMessage.statusContract.buttonStatus[0].reasonCode = '';
assert.throws(() => decodeContractV2Snapshot(unpairedMessage));
assert.equal(JSON.stringify(source), before, 'presenter must not mutate normalized input');
assert.equal(model.identity.sourceContractSha256, 'contract-sha');
assert.deepEqual(
  model.zones.subordinate.map((node) => node.kind), ['attachment', 'chatter'],
  'only the declared collaboration/attachment zones are subordinate; the legacy projection-only marker on the notebook must not promote it',
);
assert.deepEqual(model.zones.primary.map((node) => node.kind), ['group']);
const fields = collectFields([...model.zones.primary, ...model.zones.subordinate]);
assert.deepEqual(fields.map((field) => field.fieldCode), ['name', 'state', 'line_ids']);
assert.equal(fields.find((field) => field.fieldCode === 'name')?.required, true);
assert.equal(fields.find((field) => field.fieldCode === 'name')?.hideLabel, true);
assert.equal(fields.find((field) => field.fieldCode === 'name')?.componentResolution.renderer, 'ProfessionalBaseFieldControl');
assert.equal(fields.find((field) => field.fieldCode === 'name')?.presentationMode, 'workspace');
assert.equal(fields.find((field) => field.fieldCode === 'name')?.renderProfile, 'edit');
assert.equal(fields.find((field) => field.fieldCode === 'line_ids')?.componentResolution.renderer, 'ProfessionalDetailCollectionControl');
assert.equal(fields.find((field) => field.fieldCode === 'line_ids')?.hideLabel, true);
assert.equal(fields.find((field) => field.fieldCode === 'state')?.hideLabel, false);
assert.equal(canonicalFieldToFormSection(fields.find((field) => field.fieldCode === 'name')!).hideLabel, true);
assert.equal(fields.find((field) => field.fieldCode === 'state')?.visible, false);
assert.equal(model.actionBar[0]?.actionRef, store.snapshot.actionContract.actionRuleList[0]);
assert.deepEqual(model.actionBar[0]?.actionRef, source.actionContract.actionRuleList[0]);
assert.equal(model.actionBar[0]?.enabled, true);
assert.equal(model.actionBar[0]?.icon, 'fa-check');
assert.equal(canonicalFormActionIconClass(model.actionBar[0]?.icon || ''), 'check');
assert.equal(canonicalFormActionIconClass('fa fa-check'), 'check');
assert.equal(canonicalFormActionIconClass('fa-check injected-class'), '');
assert.equal(canonicalFormActionIconClass('oi-check'), '');
assert.deepEqual(presentContractV2Form(store, 'create').actionBar, []);

const runtimeScopedActionSnapshot = structuredClone(snapshot());
runtimeScopedActionSnapshot.actionContract.actionRuleList.push({
  actionId: 'action.form_configuration_apply', backendIdentity: 'contract_action:form_configuration_apply',
  triggerType: 'click', sourceWidgetId: 'mode.form_field_configuration', targetIds: [],
  dispatchMode: 'server', targetScope: 'runtime', refreshMode: 'partial',
  actionKey: 'form_configuration_apply', label: 'Apply configuration',
  allowed: true, enabled: true, disabled: false, entitlementEvaluated: true,
  visibleProfiles: ['edit'], presentation: { tier: 'configuration' },
});
runtimeScopedActionSnapshot.statusContract.buttonStatus.push({
  btnId: 'action.form_configuration_apply', visible: true, disabled: false,
});
const runtimeScopedActionModel = presentContractV2Form(
  createContractV2Store(runtimeScopedActionSnapshot),
  'edit',
);
assert.deepEqual(
  runtimeScopedActionModel.actionBar.map((action) => action.key),
  ['action_submit'],
  'a mode-local runtime action must never be promoted into the product action bar',
);
assert.deepEqual(
  collectCanonicalFormActions(runtimeScopedActionModel).map((action) => action.key),
  ['action_submit'],
  'a runtime orchestration action must not enter product executor validation',
);

const bodyActionSnapshot = structuredClone(snapshot());
bodyActionSnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'button.action_open_lines', containerType: 'button', type: 'button', title: 'Open Lines', span: 24,
  action: { actionId: 'action.open_lines', backendIdentity: 'window_action:91' },
  children: [], widgetList: [],
});
bodyActionSnapshot.actionContract.actionRuleList.push({
  actionId: 'action.open_lines', backendIdentity: 'window_action:91', triggerType: 'click',
  sourceWidgetId: 'button.action_open_lines', targetIds: [], dispatchMode: 'clientRoute', targetScope: 'page',
  refreshMode: 'none', actionKey: 'open_lines', label: 'Open Lines', allowed: true, enabled: true,
  disabled: false, entitlementEvaluated: true,
  visibleProfiles: ['edit', 'readonly'], presentation: { tier: 'overflow' },
});
bodyActionSnapshot.statusContract.buttonStatus.push({ btnId: 'action.open_lines', visible: true, disabled: false });
const bodyActionModel = presentContractV2Form(createContractV2Store(bodyActionSnapshot), 'readonly');
const bodyActionNode = bodyActionModel.zones.primary[0].children.find((node) => node.nodeId === 'button.action_open_lines');
assert.equal(bodyActionNode?.action?.actionRef.backendIdentity, 'window_action:91');
assert.equal(canonicalNodeHasContent(bodyActionNode!), true);
assert.deepEqual(bodyActionModel.actionBar.map((action) => action.key), ['action_submit']);
const nativeBridge = buildCanonicalNativeFormBridge(bodyActionModel);
assert.deepEqual(
  decorateFormFavoriteField([
    {
      key: 'field.is_favorite', name: 'is_favorite', label: 'Favorite', type: 'boolean', widget: 'boolean_favorite',
      required: false, readonly: false, inputValue: false,
    },
    {
      key: 'field.name', name: 'name', label: 'Name', type: 'char', required: true, readonly: true,
      inputValue: 'Canonical record title',
    },
  ]),
  [{
    key: 'field.name', name: 'name', label: 'Name', type: 'char', required: true, readonly: true,
    inputValue: 'Canonical record title',
    favoriteToggle: {
      occurrenceKey: 'field.is_favorite', name: 'is_favorite', label: 'Favorite', active: false, readonly: false, descriptor: undefined,
    },
  }],
  'canonical native title projection must decorate the textual title with favorite state instead of rendering the boolean as H1',
);
assert.deepEqual(
  decorateFormFavoriteField([
    {
      key: 'field.is_favorite', name: 'is_favorite', label: 'Favorite', type: 'boolean', widget: 'checkbox',
      required: false, readonly: false, inputValue: false,
    },
    {
      key: 'field.name', name: 'name', label: 'Name', type: 'char', required: true, readonly: true,
      inputValue: 'Canonical record title',
    },
  ]),
  [
    {
      key: 'field.is_favorite', name: 'is_favorite', label: 'Favorite', type: 'boolean', widget: 'checkbox',
      required: false, readonly: false, inputValue: false,
    },
    {
      key: 'field.name', name: 'name', label: 'Name', type: 'char', required: true, readonly: true,
      inputValue: 'Canonical record title',
    },
  ],
  'a field name alone cannot become favorite behavior without the declared boolean_favorite widget',
);
assert.deepEqual(
  decorateFormFavoriteField([
    {
      key: 'field.is_favorite', name: 'is_favorite', label: 'Favorite', type: 'boolean', widget: 'boolean_favorite',
      required: false, readonly: false, inputValue: false,
    },
    {
      key: 'field.title', name: 'title', label: 'Title', type: 'char', required: true, readonly: true,
      inputValue: 'Declared title',
    },
    {
      key: 'field.name', name: 'name', label: 'Name', type: 'char', required: true, readonly: true,
      inputValue: 'Secondary name',
    },
  ]).map((field) => [field.name, Boolean(field.favoriteToggle)]),
  [['title', true], ['name', false]],
  'favorite state must follow the first declared textual title instead of the literal field name name',
);
assert.deepEqual(
  nativeBridge.subordinateNodes.map((node) => node.type),
  ['container'],
  'canonical native bridge must keep the declared attachment structure while collaboration stays in its governed panel',
);
const notebookPage = nativeBridge.primaryNodes[0].children
  .find((node) => node.type === 'notebook')?.children?.[0];
assert.equal(notebookPage?.type, 'page', 'a native notebook without explicit pages must retain its children in a stable default page');
assert.deepEqual(
  nativeBridge.fieldSchemasForNodes(notebookPage?.children || []).map((field) => [field.key, field.name]),
  [['field.line_ids', 'line_ids']],
  'canonical widget occurrence identity and record field name must remain separate through the native renderer bridge',
);
const bridgedBodyAction = nativeBridge.primaryNodes[0].children?.find((node) => node.type === 'button');
assert.equal(
  nativeBridge.actionForPayload(bridgedBodyAction?.action || {})?.backendIdentity,
  'window_action:91',
  'body action execution must resolve through the same canonical backend identity after native structure rendering',
);
assert.deepEqual(
  nativeBridge.actionStateForNode(bridgedBodyAction || {} as never),
  { disabled: false, title: '' },
  'canonical button status must remain authoritative when the native renderer asks for interaction state',
);

const duplicateBodyActionSnapshot = structuredClone(bodyActionSnapshot);
duplicateBodyActionSnapshot.layoutContract.containerTree[0].children.push(structuredClone(
  duplicateBodyActionSnapshot.layoutContract.containerTree[0].children.at(-1)!,
));
const duplicateBodyActionBridge = buildCanonicalNativeFormBridge(
  presentContractV2Form(createContractV2Store(duplicateBodyActionSnapshot), 'readonly'),
);
assert.equal(
  duplicateBodyActionBridge.primaryNodes[0].children?.filter((node) => node.type === 'button' && node.visible).length,
  1,
  'the canonical native bridge must render one visible body occurrence for one backend action identity',
);

const nativeOccurrenceActionSnapshot = structuredClone(snapshot());
nativeOccurrenceActionSnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'button.native.submit', containerType: 'button', type: 'button', title: 'Submit Native', span: 24,
  action: {
    nativeIdentity: nativeButtonIdentity(
      'action_submit',
      '/form[1]/header[1]/button[3]',
      1,
      '7',
    ),
  },
  children: [], widgetList: [],
});
nativeOccurrenceActionSnapshot.actionContract.actionRuleList[0].nativeIdentity = nativeButtonIdentity(
  'action_submit',
  '/form[1]/header[1]/button[3]',
  1,
  '7',
);
nativeOccurrenceActionSnapshot.actionContract.actionRuleList[0].sourceWidgetId = 'button.native.submit';
nativeOccurrenceActionSnapshot.actionContract.actionRuleList[0].targetScope = 'record';
nativeOccurrenceActionSnapshot.actionContract.actionRuleList[0].backendIdentity = 'native_button:object:action_submit:/form[1]/header[1]/button[3]:1';
nativeOccurrenceActionSnapshot.actionContract.primaryResolution = {
  policy: 'single_effective_primary_per_record_state',
  winner: 'native_button:action:338:/form[1]/header[1]/button[1]:1',
  demoted: [{
    actionId: 'action.action_sc_submit',
    backendIdentity: 'native_button:object:action_submit:/form[1]/header[1]/button[3]:1',
    previousTier: 'primary',
    effectiveTier: 'secondary',
  }],
};
const nativeOccurrenceModel = presentContractV2Form(createContractV2Store(nativeOccurrenceActionSnapshot), 'edit');
assert.deepEqual(
  nativeOccurrenceModel.actionBar.map((action) => action.key),
  ['action_submit'],
  'a distinct backend-demoted header button must remain in the product header as a secondary action',
);
assert.equal(
  nativeOccurrenceModel.zones.primary[0].children.find((node) => node.nodeId === 'button.native.submit')?.action?.actionRef.backendIdentity,
  'native_button:object:action_submit:/form[1]/header[1]/button[3]:1',
  'native occurrence identity must resolve to the canonical action rule carrying the public header locator',
);
assert.equal(
  buildCanonicalNativeFormBridge(nativeOccurrenceModel).primaryNodes[0].children?.find((node) => node.type === 'button')?.visible,
  false,
  'an action already promoted to the canonical header must not remain visible as a duplicate native body occurrence',
);
const multiStatusModel = structuredClone(nativeOccurrenceModel);
const primaryStatusNode = multiStatusModel.zones.primary[0].children.find((node) => node.nodeId === 'field.state');
assert.ok(primaryStatusNode, 'the fixture must expose its primary state node');
primaryStatusNode.visible = true;
primaryStatusNode.attributes = { ...primaryStatusNode.attributes, widget: 'statusbar' };
primaryStatusNode.fields[0].visible = true;
const secondaryStatusNode = structuredClone(primaryStatusNode);
secondaryStatusNode.nodeId = 'field.secondary_state';
secondaryStatusNode.attributes = { ...secondaryStatusNode.attributes, name: 'secondary_state', widget: 'statusbar' };
secondaryStatusNode.fields[0].fieldCode = 'secondary_state';
secondaryStatusNode.fields[0].widgetId = 'field.secondary_state';
multiStatusModel.zones.primary[0].children.push(secondaryStatusNode);

const nativeVisibilityModel = structuredClone(multiStatusModel);
nativeVisibilityModel.identity.bodyStructureAuthority = 'containerTree';
const nativeVisibilityBridge = buildCanonicalNativeFormBridge(nativeVisibilityModel);
const semanticHiddenNode = {
  type: 'field', name: 'field_fixture', visible: true,
  attributes: { surfaceRole: 'hidden', technical: true },
};
assert.equal(nativeVisibilityBridge.nodeVisible(semanticHiddenNode), true,
  'native semantic metadata must not hide a field explicitly visible in normalized status');
assert.equal(nativeVisibilityBridge.nodeVisible({ ...semanticHiddenNode, visible: false }), false,
  'native hidden status must remain authoritative');
const compatibilityVisibilityModel = structuredClone(nativeVisibilityModel);
compatibilityVisibilityModel.identity.bodyStructureAuthority = 'compatibility';
assert.equal(buildCanonicalNativeFormBridge(compatibilityVisibilityModel).nodeVisible(semanticHiddenNode), false,
  'unmigrated compatibility consumers retain their semantic hiding behavior');
const descriptorTechnicalModel = structuredClone(compatibilityVisibilityModel);
const descriptorTechnicalField = collectFields([
  ...descriptorTechnicalModel.zones.primary,
  ...descriptorTechnicalModel.zones.subordinate,
])[0]!;
descriptorTechnicalField.fieldDescriptor = {
  ...descriptorTechnicalField.fieldDescriptor,
  technical: true,
  surfaceRole: 'fact',
};
descriptorTechnicalField.componentConfig = {
  ...descriptorTechnicalField.componentConfig,
  technical: false,
  surfaceRole: 'hidden',
};
const descriptorTechnicalBridge = buildCanonicalNativeFormBridge(descriptorTechnicalModel);
const descriptorTechnicalNode = findNativeFieldNode(
  descriptorTechnicalBridge.primaryNodes,
  descriptorTechnicalField.fieldCode,
);
assert.ok(descriptorTechnicalNode, 'descriptor technical field must project to a native node');
assert.deepEqual(
  {
    technical: descriptorTechnicalNode.attributes?.technical,
    surfaceRole: descriptorTechnicalNode.attributes?.surfaceRole,
    visible: descriptorTechnicalBridge.nodeVisible(descriptorTechnicalNode),
  },
  { technical: true, surfaceRole: 'fact', visible: false },
  'native bridge semantic metadata comes from fieldDescriptor, not componentConfig',
);
const descriptorSurfaceModel = structuredClone(compatibilityVisibilityModel);
const descriptorSurfaceField = collectFields([
  ...descriptorSurfaceModel.zones.primary,
  ...descriptorSurfaceModel.zones.subordinate,
])[0]!;
descriptorSurfaceField.fieldDescriptor = {
  ...descriptorSurfaceField.fieldDescriptor,
  technical: false,
  surfaceRole: 'hidden',
};
descriptorSurfaceField.componentConfig = {
  ...descriptorSurfaceField.componentConfig,
  technical: true,
  surfaceRole: 'fact',
};
const descriptorSurfaceBridge = buildCanonicalNativeFormBridge(descriptorSurfaceModel);
const descriptorSurfaceNode = findNativeFieldNode(
  descriptorSurfaceBridge.primaryNodes,
  descriptorSurfaceField.fieldCode,
);
assert.ok(descriptorSurfaceNode, 'descriptor surface role must project to a native node');
assert.deepEqual(
  {
    technical: descriptorSurfaceNode.attributes?.technical,
    surfaceRole: descriptorSurfaceNode.attributes?.surfaceRole,
    visible: descriptorSurfaceBridge.nodeVisible(descriptorSurfaceNode),
  },
  { technical: false, surfaceRole: 'hidden', visible: false },
  'componentConfig cannot override descriptor technical or surface semantics',
);
const conflictingFieldInfoDescriptor = nativeNodeFieldDescriptor({
  name: 'partner_id',
  fieldDescriptor: {
    fieldCode: 'partner_id',
    label: 'Declared partner',
    fieldType: 'many2one',
    relation: 'res.partner',
    readonly: false,
    required: true,
  },
  fieldInfo: {
    name: 'partner_id',
    type: 'char',
    relation: 'res.users',
    readonly: true,
    required: false,
  },
} as never, undefined, (name) => name);
assert.deepEqual(
  {
    name: conflictingFieldInfoDescriptor?.name,
    label: conflictingFieldInfoDescriptor?.string,
    type: conflictingFieldInfoDescriptor?.type,
    relation: conflictingFieldInfoDescriptor?.relation,
    readonly: conflictingFieldInfoDescriptor?.readonly,
    required: conflictingFieldInfoDescriptor?.required,
  },
  {
    name: 'partner_id',
    label: 'Declared partner',
    type: 'many2one',
    relation: 'res.partner',
    readonly: false,
    required: true,
  },
  'native layout field semantics come from fieldDescriptor, not conflicting fieldInfo',
);
assert.equal(
  nativeNodeFieldDescriptor({
    name: 'legacy_only',
    fieldInfo: {
      name: 'legacy_only',
      type: 'char',
      relation: 'res.partner',
    },
  } as never, undefined, (name) => name),
  undefined,
  'fieldInfo without a fieldDescriptor must remain an explicit contract gap',
);
const nativeClaimedVisibilityBridge = buildCanonicalNativeFormBridge(nativeVisibilityModel, undefined, '', 'field_fixture');
assert.equal(nativeClaimedVisibilityBridge.nodeVisible(semanticHiddenNode), false,
  'native statusbar ownership still prevents duplicate body rendering');

const unclaimedStatusBridge = buildCanonicalNativeFormBridge(multiStatusModel);
const isStatusbarNode = (node: { widget?: string; attributes?: Record<string, unknown> }) => (
  String(node.widget || node.attributes?.widget || '') === 'statusbar'
);
const unclaimedStatusNodes = unclaimedStatusBridge.primaryNodes[0].children?.filter(isStatusbarNode) || [];
assert.equal(unclaimedStatusNodes.length, 2);
assert.ok(
  unclaimedStatusNodes.every((node) => unclaimedStatusBridge.nodeVisible(node)),
  'statusbar widgets must remain in the body when the product header did not claim an exact node',
);

const claimedStatusBridge = buildCanonicalNativeFormBridge(multiStatusModel, undefined, 'field.state');
const claimedStatusNodes = claimedStatusBridge.primaryNodes[0].children?.filter(isStatusbarNode) || [];
assert.equal(
  claimedStatusBridge.nodeVisible(claimedStatusNodes.find((node) => node.name === 'state')!),
  false,
  'only the exact statusbar node claimed by the product header may be removed from the body',
);
assert.equal(
  claimedStatusBridge.nodeVisible(claimedStatusNodes.find((node) => node.name === 'secondary_state')!),
  true,
  'a different status field must remain visible when the header claims the primary status node',
);

const readonlyStatusModel = structuredClone(multiStatusModel);
readonlyStatusModel.identity.mode = 'readonly';
const readonlyClaimBridge = buildCanonicalNativeFormBridge(readonlyStatusModel, undefined, 'field.state');
const readonlyClaimedNode = readonlyClaimBridge.primaryNodes[0].children?.find((node) => node.name === 'state');
assert.equal(
  readonlyClaimBridge.nodeVisible(readonlyClaimedNode!),
  false,
  'an exact readonly status claim must also prevent one duplicate body occurrence',
);
const claimedStatusFloorplan = composeCanonicalFormFloorplan(readonlyStatusModel, {
  claimedStatusbarNodeIdentity: 'field.state',
});
assert.equal(
  collectFields([
    ...claimedStatusFloorplan.summaryNodes,
    ...claimedStatusFloorplan.taskNodes,
    ...claimedStatusFloorplan.riskNodes,
    ...claimedStatusFloorplan.contextNodes,
    ...claimedStatusFloorplan.overflowContextNodes,
    ...claimedStatusFloorplan.relationNodes,
  ]).some((field) => field.widgetId === 'field.state'),
  false,
  'the task Floorplan must honor the same exact statusbar claim as the native bridge',
);
assert.equal(
  collectFields(claimedStatusFloorplan.taskNodes).some((field) => field.widgetId === 'field.secondary_state'),
  true,
  'an unclaimed status field must remain in the task Floorplan',
);
const repeatedStatusFactModel = structuredClone(readonlyStatusModel);
const repeatedStateNode = structuredClone(primaryStatusNode);
repeatedStateNode.nodeId = 'section.projected_state';
repeatedStateNode.attributes = { ...repeatedStateNode.attributes, widget: '' };
repeatedStateNode.fields[0].widgetId = 'field.state.projected';
repeatedStatusFactModel.zones.primary.push(repeatedStateNode);
const fieldClaimedStatusBridge = buildCanonicalNativeFormBridge(
  repeatedStatusFactModel,
  undefined,
  'field.state',
  'state',
);
const fieldClaimedStatusNodes = [
  ...fieldClaimedStatusBridge.primaryNodes,
  ...fieldClaimedStatusBridge.primaryNodes.flatMap((node) => node.children || []),
];
assert.equal(
  fieldClaimedStatusNodes
    .filter((node) => node.name === 'state')
    .every((node) => !fieldClaimedStatusBridge.nodeVisible(node)),
  true,
  'a product-header workflow status claim must suppress every body occurrence of that same field',
);
assert.equal(
  fieldClaimedStatusNodes
    .filter((node) => node.name === 'secondary_state')
    .every((node) => fieldClaimedStatusBridge.nodeVisible(node)),
  true,
  'a product-header workflow status claim must not suppress another status field',
);
const fieldClaimedStatusFloorplan = composeCanonicalFormFloorplan(repeatedStatusFactModel, {
  claimedStatusbarNodeIdentity: 'field.state',
  claimedStatusbarFieldCode: 'state',
});
assert.equal(
  collectFields([
    ...fieldClaimedStatusFloorplan.summaryNodes,
    ...fieldClaimedStatusFloorplan.taskNodes,
    ...fieldClaimedStatusFloorplan.contextNodes,
    ...fieldClaimedStatusFloorplan.overflowContextNodes,
  ]).some((field) => field.fieldCode === 'state'),
  false,
  'a header-owned workflow field must not reappear through a second business-section projection',
);
assert.equal(
  collectFields(fieldClaimedStatusFloorplan.taskNodes).some((field) => field.fieldCode === 'secondary_state'),
  true,
  'claiming one workflow field must not hide a different status field',
);
assert.deepEqual(presentContractV2Form(store, 'edit'), model, 'presenter must be deterministic');

const editFloorplan = composeCanonicalFormFloorplan(model);
assert.deepEqual(editFloorplan.taskNodes.map((node) => node.nodeId), ['section.identity']);
assert.deepEqual(editFloorplan.contextNodes, []);
assert.deepEqual(
  editFloorplan.subordinateNodes.map((node) => node.nodeId),
  model.zones.subordinate.map((node) => node.nodeId),
  'floorplan composition must preserve subordinate node identity and order',
);
const readonlyFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(store, 'readonly'));
assert.deepEqual(
  readonlyFloorplan.taskNodes.map((node) => node.nodeId),
  ['section.identity'],
  'readonly pages must keep the canonical primary content in the main canvas',
);
assert.deepEqual(readonlyFloorplan.contextNodes, []);

const semanticReadonlySnapshot = snapshot();
semanticReadonlySnapshot.formStructureContract = governedFormStructure('context');
semanticReadonlySnapshot.formStructureContract.slots = [{
  slot: 'identity', title: 'Identity', role: 'context',
  groups: [{ name: 'identity', title: 'Identity', role: 'summary', fieldRefs: ['name', 'state'] }],
}];
semanticReadonlySnapshot.formStructureContract.fieldRoles = {
  name: { role: 'summary', slot: 'identity', group: 'identity' },
  state: { role: 'risk', slot: 'identity', group: 'identity' },
};
semanticReadonlySnapshot.layoutContract.containerTree[0].children[0].formStructureRole = {
  role: 'summary', slot: 'identity', group: 'identity',
};
semanticReadonlySnapshot.layoutContract.containerTree[0].children[1].widgetList[0].formStructureRole = {
  role: 'risk', slot: 'identity', group: 'identity',
};
semanticReadonlySnapshot.statusContract.widgetStatus[1] = {
  widgetId: 'field.state', visible: true, readonly: true, required: false, disabled: false,
};
const reactiveStructureStore = ref(createContractV2Store(semanticReadonlySnapshot));
const reactiveStructureBefore = collectFields(presentContractV2Form(
  reactiveStructureStore.value,
  'readonly',
).zones.primary)
  .find((field) => field.fieldCode === 'name');
assert.equal(reactiveStructureBefore?.label, 'Name');
const reactiveStructureContract = reactiveStructureStore.value.snapshot.formStructureContract!;
reactiveStructureContract.fieldLabels = {
  ...(reactiveStructureContract.fieldLabels || {}),
  name: 'Reactive name',
};
const reactiveStructureAfter = collectFields(presentContractV2Form(
  reactiveStructureStore.value,
  'readonly',
).zones.primary)
  .find((field) => field.fieldCode === 'name');
assert.equal(
  reactiveStructureAfter?.label,
  'Reactive name',
  'in-place form-structure label edits invalidate the semantic index',
);
const semanticReadonlyFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(semanticReadonlySnapshot),
  'readonly',
));
assert.deepEqual(
  collectFields(semanticReadonlyFloorplan.summaryNodes).map((field) => [field.fieldCode, field.semanticRole]),
  [['name', 'summary']],
  'readonly summary must be projected mechanically from the normalized field-node formStructureRole',
);
assert.deepEqual(
  collectFields(semanticReadonlyFloorplan.riskNodes).map((field) => [field.fieldCode, field.semanticRole]),
  [],
  'a risk role without feedback scope or action authority must not manufacture an alert',
);
assert.deepEqual(semanticReadonlyFloorplan.taskNodes, []);
assert.deepEqual(
  collectFields(semanticReadonlyFloorplan.contextNodes).map((field) => [field.fieldCode, field.semanticRole]),
  [['state', 'risk']],
  'an unscoped risk fact remains in its declared business section',
);
const semanticEditModel = presentContractV2Form(createContractV2Store(semanticReadonlySnapshot), 'edit');
const semanticEditNameNode = semanticEditModel.zones.primary[0].children.find((node) => (
  node.fields.some((field) => field.fieldCode === 'name')
));
assert.ok(semanticEditNameNode, 'semantic edit fixture must expose the editable name node');
const semanticEditNameField = semanticEditNameNode.fields.find((field) => field.fieldCode === 'name')!;
const relationMappedField = canonicalFieldToFormSection({
  ...semanticEditNameField,
  widgetId: 'field.project_id',
  fieldCode: 'project_id',
  fieldType: 'many2one',
  value: null,
  required: true,
  fieldDescriptor: {
    schemaVersion: '1.0.0',
    fieldCode: 'project_id',
    label: 'Project',
    fieldType: 'many2one',
    widgetType: 'many2one',
    semanticType: 'relation',
    relation: 'project.project',
    relationEntry: {
      can_read: true,
      can_open: true,
      can_create: true,
      create_mode: 'page',
      action_id: 91,
      menu_id: 12,
      inline_create: { enabled: true, create_on_no_match: true, name_field: 'name' },
    },
  },
}, {
  relationKeyword: () => '演示项目',
  relationOptionsForField: (name, occurrence) => {
    assert.equal(name, 'project_id');
    assert.equal(occurrence, 'field.project_id');
    return [{ id: 7, label: '演示项目' }];
  },
  selectedRelationOptions: () => [],
  relationCreateMode: () => 'page',
  relationInlineCreate: () => ({ enabled: true, createOnNoMatch: true, nameField: 'name' }),
  relationCreateLabel: () => '新增并编辑',
  relationInlineCreateLabel: () => '快速创建“演示项目”',
  canOpenRelationRecord: () => true,
  relationOpenLabel: () => '维护当前项',
  relationSearchLabel: () => '搜索更多',
});
assert.equal(relationMappedField.many2oneTextValue, undefined,
  'a transient search keyword is never projected as the selected relation display text');
assert.equal(relationMappedField.relationQueryKeyword, '演示项目',
  'the search keyword keeps its own projection channel');
assert.deepEqual(relationMappedField.relationOptions, [{ value: 7, label: '演示项目' }]);
assert.equal(relationMappedField.required, true, 'required many2one authority must survive canonical projection');
assert.equal(relationMappedField.relationCreateMode, 'page');
assert.equal(relationMappedField.many2oneCreateToken, MANY2ONE_CREATE_OPTION);
assert.equal(relationMappedField.many2oneSearchToken, MANY2ONE_SEARCH_MORE_OPTION);
assert.equal(relationMappedField.many2oneOpenToken, MANY2ONE_OPEN_RECORD_OPTION);
assert.equal(relationMappedField.many2oneCreateLabel, '新增并编辑');
assert.equal(relationMappedField.many2oneOpenLabel, '维护当前项');
assert.equal(relationMappedField.many2oneSearchLabel, '搜索更多');
assert.deepEqual(relationMappedField.relationInlineCreate, {
  enabled: true, createOnNoMatch: true, nameField: 'name',
});
semanticEditNameNode.fields.push({
  ...semanticEditNameField,
  widgetId: 'field.amount',
  fieldCode: 'amount',
  label: 'Amount',
  value: 50,
  fieldType: 'monetary',
  semanticType: 'money',
  semanticRole: 'summary',
});
semanticEditNameNode.fields.push({
  ...semanticEditNameField,
  widgetId: 'field.line_ids.primary',
  fieldCode: 'line_ids_primary',
  label: 'Lines',
  value: [],
  fieldType: 'one2many',
  semanticType: 'detail_collection',
  required: false,
  semanticRole: 'relation',
  semanticSlot: 'lines',
  semanticGroup: 'lines',
  semanticOrder: 1,
});
semanticEditNameNode.fields.push({
  ...semanticEditNameField,
  widgetId: 'field.note',
  fieldCode: 'note',
  label: 'Note',
  value: null,
  required: false,
  semanticRole: 'context',
  semanticSlot: 'supplement',
  semanticGroup: 'notes',
  semanticOrder: 2,
});
const semanticEditFloorplan = composeCanonicalFormFloorplan(semanticEditModel);
assert.equal(semanticEditFloorplan.decisionMode, true, 'semantic create/edit forms must enter the Product Floorplan');
assert.equal(
  authoritativeSectionTitle([{ title: 'Declared identity region' } as never]),
  'Declared identity region',
  'task region titles must reuse a single authoritative node title',
);
assert.equal(
  authoritativeSectionTitle([{ title: 'First declared region' }, { title: 'Second declared region' }] as never),
  '',
  'task region titles must remain empty when the region contains conflicting declarations',
);
const nativeAuthoritySnapshot = snapshot();
nativeAuthoritySnapshot.formStructureContract = governedFormStructure('context');
nativeAuthoritySnapshot.formStructureContract!.mode = 'native_structured_form';
nativeAuthoritySnapshot.formStructureContract!.presentationMode = 'workspace';
nativeAuthoritySnapshot.formStructureContract!.structureAuthority = 'native_form_slots';
nativeAuthoritySnapshot.layoutContract.containerTree[0].children[0].formStructureRole = {
  role: 'context', slot: 'governed', group: 'governed',
};
assert.equal(
  composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(nativeAuthoritySnapshot), 'readonly',
  )).decisionMode,
  false,
  'native authority must fail closed even when layout nodes carry semantic roles',
);
const explicitTaskSnapshot = snapshot();
explicitTaskSnapshot.formStructureContract = governedFormStructure('context');
explicitTaskSnapshot.formStructureContract!.mode = 'native_structured_form';
explicitTaskSnapshot.formStructureContract!.presentationMode = 'task';
assert.equal(
  composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(explicitTaskSnapshot), 'edit',
  )).decisionMode,
  true,
  'the explicit task form shape must win even when the legacy mode label is native',
);
const explicitWorkspaceSnapshot = snapshot();
explicitWorkspaceSnapshot.formStructureContract = governedFormStructure('context');
explicitWorkspaceSnapshot.formStructureContract!.presentationMode = 'workspace';
assert.equal(
  composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(explicitWorkspaceSnapshot), 'edit',
  )).decisionMode,
  false,
  'the explicit workspace form shape must win even when semantic roles are present',
);
for (const renderMode of ['create', 'edit', 'readonly'] as const) {
  assert.equal(
    presentContractV2Form(createContractV2Store(explicitTaskSnapshot), renderMode).identity.presentationMode,
    'task',
    `task shape must remain explicit for ${renderMode}`,
  );
  assert.equal(
    composeCanonicalFormFloorplan(presentContractV2Form(
      createContractV2Store(explicitTaskSnapshot), renderMode,
    )).decisionMode,
    true,
    `task shape must enter the task Floorplan for ${renderMode}`,
  );
  assert.equal(
    composeCanonicalFormFloorplan(presentContractV2Form(
      createContractV2Store(explicitWorkspaceSnapshot), renderMode,
    )).decisionMode,
    false,
    `workspace shape must stay out of the task Floorplan for ${renderMode}`,
  );
}
assert.equal(
  semanticEditFloorplan.preExecutionInputTitle,
  '',
  'a later-stage section must not render a platform-authored business title without contract authority',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.summaryNodes).map((field) => field.fieldCode),
  [],
  'editable summary fields must stay in the editing canvas instead of duplicating as readonly facts',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.decisionInputNodes).map((field) => field.fieldCode),
  ['amount'],
  'an editable monetary summary must remain editable while moving into the early decision region',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.riskNodes).map((field) => field.fieldCode),
  [],
  'readonly risk authority needs explicit feedback scope before entering an alert',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.coreInputNodes).map((field) => field.fieldCode),
  [],
  'declared business placement must not be overridden merely because a field is required',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.supplementaryInputNodes).map((field) => field.fieldCode),
  ['name'],
  'declared editable fields before the relation keep their contract position without a required/optional split',
);
assert.deepEqual(
  collectFields(semanticEditFloorplan.postRelationInputNodes).map((field) => field.fieldCode),
  ['note'],
  'the authoritative slot order must keep later supplementary fields after the detail collection',
);
assert.deepEqual(
  collectFields([
    ...semanticEditFloorplan.summaryNodes,
    ...semanticEditFloorplan.decisionInputNodes,
    ...semanticEditFloorplan.taskNodes,
    ...semanticEditFloorplan.riskNodes,
    ...semanticEditFloorplan.coreInputNodes,
    ...semanticEditFloorplan.conditionInputNodes,
    ...semanticEditFloorplan.preExecutionInputNodes,
    ...semanticEditFloorplan.supplementaryInputNodes,
    ...semanticEditFloorplan.postRelationInputNodes,
    ...semanticEditFloorplan.contextNodes,
    ...semanticEditFloorplan.overflowContextNodes,
  ]).map((field) => field.fieldCode),
  ['amount', 'name', 'note', 'state'],
  'create/edit Product Floorplan regions must not duplicate a field identity',
);

const businessFactSnapshot = structuredClone(semanticReadonlySnapshot);
businessFactSnapshot.formStructureContract!.fieldRoles.name = {
  role: 'context', slot: 'identity', group: 'identity',
};
const businessFactModel = presentContractV2Form(createContractV2Store(businessFactSnapshot), 'edit');
const businessFactField = collectFields(businessFactModel.zones.primary).find((field) => field.fieldCode === 'name');
assert.deepEqual(
  [businessFactField?.semanticRole, businessFactField?.semanticSlot, businessFactField?.semanticGroup],
  ['context', 'identity', 'identity'],
  'canonical context authority must survive Canonical projection as product context metadata',
);
const mixedSemanticTextModel = presentContractV2Form(createContractV2Store(semanticReadonlySnapshot), 'readonly');
const mixedSemanticTextRoot = mixedSemanticTextModel.zones.primary[0];
mixedSemanticTextRoot.text = 'unassigned native guidance';
const taskProjectionChild = mixedSemanticTextRoot.children.find((node) => node.semanticRole === 'summary')!;
taskProjectionChild.semanticRole = 'task';
taskProjectionChild.fields = taskProjectionChild.fields.map((field) => ({ ...field, semanticRole: 'task' }));
const mixedSemanticTextFloorplan = composeCanonicalFormFloorplan(mixedSemanticTextModel);
assert.deepEqual(
  collectTexts([...mixedSemanticTextFloorplan.taskNodes, ...mixedSemanticTextFloorplan.riskNodes]),
  [],
  'unassigned native text must not duplicate across semantic Floorplan projections',
);
const mixedRoleModel = presentContractV2Form(createContractV2Store(semanticReadonlySnapshot), 'readonly');
const mixedRoleParent = mixedRoleModel.zones.primary[0].children.find((node) => node.semanticRole === 'summary');
assert.ok(mixedRoleParent, 'semantic summary parent is required for mixed-role projection coverage');
const mixedRoleChild = structuredClone(mixedRoleParent);
mixedRoleChild.nodeId = `${mixedRoleParent.nodeId}.audit-override`;
mixedRoleChild.semanticRole = 'audit';
mixedRoleChild.fields = mixedRoleChild.fields.map((field) => ({
  ...field,
  widgetId: `${field.widgetId}.audit-override`,
  semanticRole: 'audit',
}));
mixedRoleChild.children = [];
mixedRoleParent.children.push(mixedRoleChild);
const mixedRoleFloorplan = composeCanonicalFormFloorplan(mixedRoleModel);
assert.equal(
  collectFields(mixedRoleFloorplan.summaryNodes).some((field) => field.widgetId.endsWith('.audit-override')),
  false,
  'a parent role must not absorb a descendant semantic override',
);
assert.equal(
  collectFields(mixedRoleFloorplan.auditNodes).some((field) => field.widgetId.endsWith('.audit-override')),
  true,
  'a descendant semantic override must project into its declared Floorplan region',
);
const repeatedSummaryModel = presentContractV2Form(createContractV2Store(semanticReadonlySnapshot), 'readonly');
const repeatedSummaryRoot = structuredClone(repeatedSummaryModel.zones.primary[0]);
repeatedSummaryRoot.nodeId = `${repeatedSummaryRoot.nodeId}.repeated-occurrence`;
repeatedSummaryModel.zones.primary.push(repeatedSummaryRoot);
assert.deepEqual(
  collectFields(composeCanonicalFormFloorplan(repeatedSummaryModel).summaryNodes).map((field) => field.fieldCode),
  ['name'],
  'product summary must project one fact per canonical field even when the native layout repeats an occurrence',
);
const repeatedTitleBase = {
  nodeId: 'section.shared', title: 'Shared semantic heading',
  semanticRole: 'summary', semanticSlot: 'shared-slot', semanticGroup: 'shared-group',
  children: [],
} as never;
assert.deepEqual(
  suppressRepeatedTitles([
    repeatedTitleBase,
    { ...repeatedTitleBase, nodeId: 'section.shared.repeated' },
  ], new Set()).map((node) => node.title),
  ['Shared semantic heading', ''],
  'the same declared semantic occurrence may suppress its repeated title',
);
assert.deepEqual(
  suppressRepeatedTitles([
    repeatedTitleBase,
    { ...repeatedTitleBase, nodeId: 'section.other', semanticGroup: 'different-group' },
  ], new Set()).map((node) => node.title),
  ['Shared semantic heading', 'Shared semantic heading'],
  'same title text must not collapse distinct declared semantic groups',
);
const relationTitleField = {
  label: 'Relationship lines', fieldType: 'one2many', semanticRole: 'relation',
  semanticSlot: 'lines', semanticGroup: 'lines', visible: true, readonly: false,
  disabled: false, value: [], hideLabel: false,
  fieldDescriptor: { widgetType: 'one2many', relation: 'x.line' },
} as never;
const relationTitleNode = {
  nodeId: 'section.relation-lines', kind: 'group', title: 'Relationship lines',
  semanticRole: 'relation', semanticSlot: 'lines', semanticGroup: 'lines',
  fields: [relationTitleField], children: [], visible: true,
} as never;
assert.equal(
  projectRelationNode(relationTitleNode).title,
  '',
  'matching declared semantic identities may fold the relation container title',
);
assert.equal(
  projectRelationNode({
    ...relationTitleNode,
    semanticGroup: 'different-group',
  }).title,
  'Relationship lines',
  'same label text must not fold a relation title from a different semantic group',
);
assert.equal(
  projectRelationNode({
    ...relationTitleNode,
    semanticRole: '', semanticSlot: '', semanticGroup: '',
  }).title,
  'Relationship lines',
  'unresolved relation title identity stays visible',
);

const semanticContextSnapshot = structuredClone(semanticReadonlySnapshot);
function addContextGroup(groupId: string, fieldCodes: string[]) {
  const children = fieldCodes.map((fieldCode) => ({
    containerId: `field.${fieldCode}`, containerType: 'field', type: 'field', name: fieldCode, title: '', span: 12,
    children: [], widgetList: [{
      widgetId: `field.${fieldCode}`, widgetType: 'input', fieldCode, label: fieldCode, span: 12,
      semanticType: 'readable_value', capabilities: [], componentConfig: { fieldType: 'char' },
      fieldDescriptor: {
        schemaVersion: '1.0.0', fieldCode, label: fieldCode, fieldType: 'char',
        widgetType: 'input', semanticType: 'readable_value',
      },
      ownerContainerId: `field.${fieldCode}`,
    }],
  }));
  semanticContextSnapshot.layoutContract.containerTree.splice(-2, 0, {
    containerId: groupId, containerType: 'group', type: 'group', title: groupId, span: 24, columns: 2,
    children, widgetList: [],
  });
  fieldCodes.forEach((fieldCode) => {
    semanticContextSnapshot.statusContract.widgetStatus.push({
      widgetId: `field.${fieldCode}`, visible: true, readonly: true, required: false, disabled: false,
    });
    semanticContextSnapshot.dataContract.mainData[fieldCode] = fieldCode;
  });
}
for (let index = 1; index <= 23; index += 1) addContextGroup(`context.group.${index}`, [`context_${index}`]);
addContextGroup('context.group.boundary', ['context_24', 'context_25']);
addContextGroup('context.group.trailing', ['context_26']);
addContextGroup('governed.audit.section', [
  'approval_fact', 'decision_note', 'source_reference', 'source_timestamp',
]);
semanticContextSnapshot.layoutContract.containerTree
  .find((node) => node.containerId === 'context.group.trailing')!
  .children[0].widgetList[0].formStructureRole = { role: 'relation' };
semanticContextSnapshot.layoutContract.containerTree
  .find((node) => node.containerId === 'governed.audit.section')!
  .formStructureRole = { role: 'audit' };
const semanticContextModel = presentContractV2Form(createContractV2Store(semanticContextSnapshot), 'readonly');
const semanticLineNode = [...semanticContextModel.zones.primary, ...semanticContextModel.zones.subordinate]
  .flatMap(function flatten(
    node: (typeof semanticContextModel.zones.primary)[number],
  ): (typeof semanticContextModel.zones.primary)[number][] {
    return [node, ...node.children.flatMap(flatten)];
  })
  .find((node) => node.fields.some((field) => field.fieldCode === 'line_ids'));
assert.ok(semanticLineNode, 'semantic context fixture must expose its detail collection node');
const semanticLineField = semanticLineNode.fields.find((field) => field.fieldCode === 'line_ids');
assert.ok(semanticLineField, 'semantic context fixture must expose its detail collection field');
semanticLineNode.title = semanticLineField.label || '';
semanticLineNode.semanticRole = 'relation';
semanticLineNode.semanticSlot = 'lines';
semanticLineNode.semanticGroup = 'lines';
semanticLineField.semanticRole = 'relation';
semanticLineField.semanticSlot = 'lines';
semanticLineField.semanticGroup = 'lines';
const semanticContextFloorplan = composeCanonicalFormFloorplan(semanticContextModel);
assert.equal(
  collectTitles(semanticContextFloorplan.relationNodes).includes(semanticLineNode.title),
  false,
  'a relation container title identical to its sole collection label must yield to the collection heading',
);
assert.deepEqual(
  collectFields(semanticContextFloorplan.contextNodes).map((field) => field.fieldCode),
  ['state', ...Array.from({ length: 25 }, (_, index) => `context_${index + 1}`)],
  'declared business context must not be demoted by an arbitrary fact-count threshold',
);
assert.deepEqual(
  collectFields(semanticContextFloorplan.overflowContextNodes).map((field) => field.fieldCode),
  [],
  'the task floorplan must not manufacture a generic overflow business section',
);
const partiallyPopulatedContextModel = structuredClone(semanticContextModel);
const emptyContextField = collectFields(partiallyPopulatedContextModel.zones.primary)
  .find((field) => field.fieldCode === 'context_1');
assert.ok(emptyContextField, 'partial readonly context coverage requires a canonical context field');
emptyContextField.value = '';
const partiallyPopulatedContextFloorplan = composeCanonicalFormFloorplan(partiallyPopulatedContextModel);
assert.deepEqual(
  collectFields(partiallyPopulatedContextFloorplan.contextNodes).map((field) => field.fieldCode),
  ['state', ...Array.from({ length: 25 }, (_, index) => `context_${index + 1}`)],
  'empty readonly values keep their declared group identity without demoting later facts',
);
assert.deepEqual(
  collectFields(partiallyPopulatedContextFloorplan.overflowContextNodes).map((field) => field.fieldCode),
  [],
  'empty readonly values must not create a generic overflow section',
);
assert.deepEqual(
  collectFields(semanticContextFloorplan.relationNodes).map((field) => field.fieldCode),
  ['line_ids', 'context_26'],
  'relation-capable canonical facts must form an independent relation region',
);
assert.equal(
  collectFields(semanticContextFloorplan.relationNodes).find((field) => field.fieldCode === 'line_ids')?.hideLabel,
  false,
  'the floorplan relation region must restore the authoritative field label after removing its native notebook title',
);
assert.deepEqual(
  collectFields(semanticContextFloorplan.auditNodes).map((field) => field.fieldCode),
  ['approval_fact', 'decision_note', 'source_reference', 'source_timestamp'],
  'a generic declared audit section must enter the audit region as a complete canonical block',
);
assert.equal(
  collectFields([...semanticContextFloorplan.contextNodes, ...semanticContextFloorplan.overflowContextNodes])
    .some((field) => ['approval_fact', 'decision_note', 'source_reference', 'source_timestamp'].includes(field.fieldCode)),
  false,
  'audit-section fields must not leak into ordinary context regions',
);
assert.deepEqual(
  semanticContextFloorplan.subordinateNodes.map((node) => node.kind),
  ['attachment', 'chatter'],
  'audit classification must not absorb relation, attachment, or chatter zones',
);
assert.equal(
  collectFields(semanticContextFloorplan.relationNodes).some((relationField) => (
    collectFields(semanticContextFloorplan.subordinateNodes)
      .some((subordinateField) => subordinateField.widgetId === relationField.widgetId)
  )),
  false,
  'relation and subordinate regions must not duplicate canonical widget identities',
);
const semanticAtomicFields = collectFields([
  ...semanticContextFloorplan.summaryNodes,
  ...semanticContextFloorplan.taskNodes,
  ...semanticContextFloorplan.riskNodes,
  ...semanticContextFloorplan.contextNodes,
  ...semanticContextFloorplan.overflowContextNodes,
  ...semanticContextFloorplan.auditNodes,
  ...semanticContextFloorplan.relationNodes,
  ...semanticContextFloorplan.subordinateNodes,
]);
assert.deepEqual(
  new Set(semanticAtomicFields.map((field) => field.widgetId)).size,
  semanticAtomicFields.length,
  'floorplan regions must not duplicate canonical widget identities',
);
assert.deepEqual(
  new Set(semanticAtomicFields.map((field) => field.widgetId)),
  new Set(collectFields([...semanticContextModel.zones.primary, ...semanticContextModel.zones.subordinate])
    .map((field) => field.widgetId)),
  'floorplan organization must preserve 100% of canonical atomic fields',
);

const createFloorplanSnapshot = snapshot();
createFloorplanSnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'field.empty_context', containerType: 'field', type: 'field', name: 'empty_context', title: '', span: 12,
  children: [], widgetList: [{
    widgetId: 'field.empty_context', widgetType: 'input', fieldCode: 'empty_context', label: 'Empty context', span: 12,
    semanticType: 'readable_value', capabilities: [], componentConfig: { fieldType: 'char' },
    fieldDescriptor: {
      schemaVersion: '1.0.0', fieldCode: 'empty_context', label: 'Empty context',
      fieldType: 'char', widgetType: 'input', semanticType: 'readable_value',
    },
    ownerContainerId: 'field.empty_context',
  }],
});
createFloorplanSnapshot.statusContract.widgetStatus.push({
  widgetId: 'field.empty_context', visible: true, readonly: true, required: false, disabled: false,
});
createFloorplanSnapshot.dataContract.mainData.empty_context = false;
createFloorplanSnapshot.actionContract.actionRuleList = [{
  ...createFloorplanSnapshot.actionContract.actionRuleList[0],
  actionId: 'form.save', backendIdentity: 'contract_action:form.save', actionKey: 'form.save',
  visibleProfiles: ['create', 'edit'], presentation: { tier: 'secondary' },
}];
createFloorplanSnapshot.statusContract.buttonStatus = [{ btnId: 'form.save', visible: true, disabled: false }];
const createFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(createFloorplanSnapshot),
  'create',
));
assert.equal(
  collectFields(createFloorplan.taskNodes).some((field) => field.fieldCode === 'empty_context'),
  false,
  'create floorplan must not reserve a control for an empty readonly fact',
);
assert.equal(createFloorplan.effectivePrimaryKey, 'form.save', 'create save must occupy the effective primary slot');
assert.deepEqual(createFloorplan.directActions.map((action) => action.key), ['form.save']);
assert.deepEqual(createFloorplan.overflowActions, []);

const editWorkflowSnapshot = structuredClone(createFloorplanSnapshot);
editWorkflowSnapshot.actionContract.actionRuleList.push({
  ...editWorkflowSnapshot.actionContract.actionRuleList[0],
  actionId: 'action.confirm_fact', backendIdentity: 'button:object:action_confirm_fact', actionKey: 'action.confirm_fact',
  presentation: { tier: 'secondary' },
});
editWorkflowSnapshot.statusContract.buttonStatus.push({
  btnId: 'action.confirm_fact', visible: true, disabled: false,
});
const editWorkflowFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(editWorkflowSnapshot),
  'edit',
));
assert.deepEqual(
  editWorkflowFloorplan.directActions.map((action) => action.key),
  ['form.save'],
  'an edit task keeps the first enabled secondary action directly available',
);
assert.deepEqual(
  editWorkflowFloorplan.overflowActions.map((action) => action.key),
  ['action.confirm_fact'],
  'an edit task must retain additional contract-enabled business actions in overflow',
);

const unresolvedCreateIdentitySnapshot = structuredClone(createFloorplanSnapshot);
unresolvedCreateIdentitySnapshot.dataContract.dataMeta.recordIdentity = {
  source: 'native_model_rec_name',
  titleField: 'name',
};
unresolvedCreateIdentitySnapshot.dataContract.mainData.name = 'New';
unresolvedCreateIdentitySnapshot.statusContract.widgetStatus = unresolvedCreateIdentitySnapshot.statusContract.widgetStatus
  .map((status) => status.widgetId === 'field.name' ? { ...status, readonly: true, required: false } : status);
assert.equal(
  collectFields(composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(unresolvedCreateIdentitySnapshot),
    'create',
  )).taskNodes).some((field) => field.fieldCode === 'name'),
  false,
  'create floorplan must not expose an unresolved platform identity placeholder',
);
const nonTitleFieldSnapshot = structuredClone(unresolvedCreateIdentitySnapshot);
nonTitleFieldSnapshot.dataContract.dataMeta.recordIdentity = {
  source: 'native_model_rec_name',
  titleField: 'code',
};
assert.equal(
  collectFields(composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(nonTitleFieldSnapshot),
    'create',
  )).taskNodes).some((field) => field.fieldCode === 'name'),
  true,
  'a field named name must remain visible when the contract declares a different record-title field',
);

const createBackendPrimarySnapshot = structuredClone(createFloorplanSnapshot);
createBackendPrimarySnapshot.actionContract.actionRuleList.push({
  ...createBackendPrimarySnapshot.actionContract.actionRuleList[0],
  actionId: 'action.submit', backendIdentity: 'button:object:action_submit', actionKey: 'action.submit',
  presentation: { tier: 'primary' },
}, {
  ...createBackendPrimarySnapshot.actionContract.actionRuleList[0],
  actionId: 'action.navigation', backendIdentity: 'window_action:91', actionKey: 'action.navigation',
  presentation: { tier: 'overflow' },
});
createBackendPrimarySnapshot.statusContract.buttonStatus.push({
  btnId: 'action.submit', visible: true, disabled: false,
}, {
  btnId: 'action.navigation', visible: true, disabled: false,
});
const createBackendPrimaryModel = presentContractV2Form(
  createContractV2Store(createBackendPrimarySnapshot),
  'create',
);
assert.deepEqual(
  createBackendPrimaryModel.actionBar.map((action) => action.key),
  ['form.save', 'action.submit', 'action.navigation'],
  'iteration one must preserve the cb6e276 canonical form action collection and order',
);
const createBackendPrimaryFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(createBackendPrimarySnapshot),
  'create',
));
assert.equal(
  createBackendPrimaryFloorplan.effectivePrimaryKey,
  'action.submit',
  'an enabled backend primary must always outrank the platform create-save fallback',
);
assert.deepEqual(createBackendPrimaryFloorplan.directActions.map((action) => action.key), ['action.submit', 'form.save']);
assert.deepEqual(createBackendPrimaryFloorplan.overflowActions.map((action) => action.key), ['action.navigation']);

const createBlockedPrimarySnapshot = structuredClone(createBackendPrimarySnapshot);
createBlockedPrimarySnapshot.statusContract.buttonStatus = [
  { btnId: 'form.save', visible: true, disabled: false },
  { btnId: 'action.submit', visible: true, disabled: true, reasonCode: 'ACTION_NOT_AVAILABLE_IN_STATE' },
  { btnId: 'action.navigation', visible: true, disabled: false },
];
const createBlockedPrimaryFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(createBlockedPrimarySnapshot),
  'create',
));
assert.equal(
  createBlockedPrimaryFloorplan.effectivePrimaryKey,
  '',
  'a disabled backend primary must block create-save promotion instead of failing open',
);
assert.deepEqual(createBlockedPrimaryFloorplan.directActions.map((action) => action.key), ['form.save']);
assert.deepEqual(createBlockedPrimaryFloorplan.blockedActions.map((action) => action.key), ['action.submit']);
assert.deepEqual(
  createBlockedPrimaryFloorplan.overflowActions.map((action) => action.key),
  ['action.navigation'],
  'blocked primary handling must not remove any other cb6e276 action',
);

const contextRailSnapshot = snapshot();
contextRailSnapshot.layoutContract.containerTree.splice(1, 0, {
  containerId: 'section.context', containerType: 'group', type: 'group', title: 'Context', span: 24, columns: 1,
  children: [{
    containerId: 'field.reference', containerType: 'field', type: 'field', name: 'reference', title: '', span: 24,
    children: [], widgetList: [{
      widgetId: 'field.reference', widgetType: 'input', fieldCode: 'reference', label: 'Reference', span: 24,
      semanticType: 'readable_value', capabilities: [], componentConfig: { fieldType: 'char' },
      fieldDescriptor: {
        schemaVersion: '1.0.0', fieldCode: 'reference', label: 'Reference',
        fieldType: 'char', widgetType: 'input', semanticType: 'readable_value',
      },
      ownerContainerId: 'field.reference',
    }],
  }], widgetList: [],
});
contextRailSnapshot.statusContract.widgetStatus.push({
  widgetId: 'field.reference', visible: true, readonly: true, required: false, disabled: false,
});
contextRailSnapshot.dataContract.mainData.reference = 'REF-001';
const contextRailModel = presentContractV2Form(createContractV2Store(contextRailSnapshot), 'edit');
const contextRailFloorplan = composeCanonicalFormFloorplan(contextRailModel);
assert.deepEqual(contextRailFloorplan.taskNodes.map((node) => node.nodeId), ['section.identity']);
assert.deepEqual(contextRailFloorplan.contextNodes.map((node) => node.nodeId), ['section.context']);
assert.deepEqual(
  collectFields([...contextRailFloorplan.taskNodes, ...contextRailFloorplan.contextNodes]).map((field) => field.widgetId),
  collectFields(contextRailModel.zones.primary).map((field) => field.widgetId),
  'floorplan lanes must preserve the exact canonical field identity set and order within each lane',
);

const runtimeValueModel = presentContractV2Form(store, 'edit', { name: 'D-002' });
assert.equal(
  collectFields(runtimeValueModel.zones.primary).find((field) => field.fieldCode === 'name')?.value,
  'D-002',
  'runtime edits must update the ephemeral render model without changing normalized authority',
);

const relationSnapshot = snapshot();
relationSnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'field.project_id', containerType: 'field', type: 'field', name: 'project_id', title: '', span: 12,
  children: [], widgetList: [{
    widgetId: 'field.project_id', widgetType: 'select', fieldCode: 'project_id', label: 'Project', span: 12,
    semanticType: 'relation', capabilities: [],
    componentConfig: { relation: 'project.project', fieldType: 'many2one' },
    fieldDescriptor: {
      schemaVersion: '1.0.0',
      fieldCode: 'project_id',
      label: 'Project',
      fieldType: 'many2one',
      widgetType: 'select',
      semanticType: 'relation',
      relation: 'project.project',
    },
    ownerContainerId: 'field.project_id',
  }],
});
relationSnapshot.statusContract.widgetStatus.push({
  widgetId: 'field.project_id', visible: true, readonly: true, required: false, disabled: false,
});
relationSnapshot.dataContract.mainData.project_id = [852, 'Road Project'];
const relationModel = presentContractV2Form(createContractV2Store(relationSnapshot), 'readonly', { project_id: 852 });
const relationField = collectFields(relationModel.zones.primary).find((field) => field.fieldCode === 'project_id')!;
assert.deepEqual(
  relationField.value,
  { id: 852, displayName: 'Road Project', model: 'project.project' },
  'runtime scalar relation ids must retain the normalized business display identity',
);
const renderedRelation = canonicalFieldToFormSection(relationField);
assert.deepEqual(
  {
    value: renderedRelation.value,
    relationValue: renderedRelation.relationValue,
    inputValue: renderedRelation.inputValue,
    text: renderedRelation.many2oneTextValue,
  },
  {
    value: 'Road Project',
    relationValue: { id: 852, displayName: 'Road Project', model: 'project.project' },
    inputValue: 852,
    text: 'Road Project',
  },
  'all drivers must receive the same relation display name instead of a naked database id',
);
assert.equal(
  presentDeclaredBusinessValue({
    field: { name: 'project_id', type: 'many2one' },
    value: renderedRelation.relationValue,
  }).text,
  'Road Project',
  'readonly presentation must retain the relation identity separately from its display text',
);

const conflictingRelationSnapshot = snapshot();
conflictingRelationSnapshot.layoutContract.containerTree[0].children.push({
  containerId: 'field.conflicting_project_id',
  containerType: 'field',
  type: 'field',
  name: 'conflicting_project_id',
  title: '',
  span: 12,
  children: [],
  widgetList: [{
    widgetId: 'field.conflicting_project_id',
    widgetType: 'select',
    fieldCode: 'conflicting_project_id',
    label: 'Conflicting project',
    span: 12,
    semanticType: 'relation',
    capabilities: [],
    componentConfig: { relation: 'res.partner', fieldType: 'many2one' },
    fieldDescriptor: {
      schemaVersion: '1.0.0',
      fieldCode: 'conflicting_project_id',
      label: 'Conflicting project',
      fieldType: 'many2one',
      widgetType: 'select',
      semanticType: 'relation',
      relation: 'project.project',
    },
    ownerContainerId: 'field.conflicting_project_id',
  }],
});
conflictingRelationSnapshot.statusContract.widgetStatus.push({
  widgetId: 'field.conflicting_project_id',
  visible: true,
  readonly: false,
  required: false,
  disabled: false,
});
conflictingRelationSnapshot.dataContract.mainData.conflicting_project_id = [111, 'Descriptor project'];
const conflictingRelationField = collectFields(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(conflictingRelationSnapshot)),
  'edit',
).zones.primary).find((field) => field.fieldCode === 'conflicting_project_id');
assert.equal(
  conflictingRelationField?.value.model,
  'project.project',
  'componentConfig relation aliases must not override or branch the canonical field descriptor target',
);

const missingDescriptorRelationSnapshot = structuredClone(relationSnapshot);
delete missingDescriptorRelationSnapshot.layoutContract.containerTree[0].children
  .find((node) => node.containerId === 'field.project_id')!.widgetList[0].fieldDescriptor!.relation;
assert.throws(
  () => presentContractV2Form(
    createContractV2Store(missingDescriptorRelationSnapshot),
    'edit',
  ),
  /field\.project_id\.relation/,
  'canonical presentation must not recover a relation target from componentConfig',
);

const emptySnapshot = snapshot();
emptySnapshot.dataContract.mainData.name = false;
const emptyName = collectFields(presentContractV2Form(createContractV2Store(emptySnapshot), 'readonly').zones.primary)
  .find((field) => field.fieldCode === 'name');
assert.equal(emptyName?.value, null, 'non-boolean Odoo false values must normalize to one empty display fact');

const duplicateTitleSnapshot = snapshot();
const duplicateTitleNotebook = duplicateTitleSnapshot.layoutContract.containerTree[0].children[2];
duplicateTitleNotebook.title = 'Related';
duplicateTitleNotebook.children[0].title = 'Related';
const duplicateTitleModel = presentContractV2Form(createContractV2Store(duplicateTitleSnapshot), 'readonly');
assert.equal(
  duplicateTitleModel.zones.primary[0].children[2].children[0].title,
  '',
  'a nested node must not repeat the same visual title as its parent',
);

const readonlyModel = presentContractV2Form(store, 'readonly');
assert.equal(
  collectFields(readonlyModel.zones.primary).find((field) => field.fieldCode === 'name')?.readonly,
  true,
  'readonly route mode must remain authoritative even when the widget status is editable',
);

const rowActionSnapshot = snapshot();
rowActionSnapshot.actionContract.actionRuleList.push({
  ...rowActionSnapshot.actionContract.actionRuleList[0],
  actionId: 'action.open_form', backendIdentity: 'button:object:open_form', actionKey: 'open_form',
  sourceWidgetId: 'page.row', targetScope: 'runtime', presentation: { tier: 'secondary' },
});
rowActionSnapshot.statusContract.buttonStatus.push({ btnId: 'action.open_form', visible: true, disabled: false });
assert.deepEqual(
  presentContractV2Form(createContractV2Store(rowActionSnapshot), 'readonly').actionBar.map((action) => action.key),
  ['action_submit'],
  'row/runtime actions must remain normalized evidence and must not become form action-bar controls',
);

const readOnlyPrincipal = snapshot();
readOnlyPrincipal.statusContract.globalStatus.pageAuth = 'read';
const readOnlyPrincipalModel = presentContractV2Form(createContractV2Store(readOnlyPrincipal), 'edit');
assert.equal(
  collectFields(readOnlyPrincipalModel.zones.primary).find((field) => field.fieldCode === 'name')?.readonly,
  true,
  'page read authority must not become editable through the requested route mode',
);

const unresolvedWidgetStatus = snapshot();
unresolvedWidgetStatus.statusContract.widgetStatus = unresolvedWidgetStatus.statusContract.widgetStatus
  .filter((status) => status.widgetId !== 'field.name');
const unresolvedField = collectFields(
  presentContractV2Form(createContractV2Store(unresolvedWidgetStatus), 'edit').zones.primary,
).find((field) => field.fieldCode === 'name');
assert.deepEqual(
  { visible: unresolvedField?.visible, readonly: unresolvedField?.readonly, disabled: unresolvedField?.disabled, reasonCode: unresolvedField?.reasonCode },
  { visible: false, readonly: true, disabled: true, reasonCode: 'WIDGET_STATUS_UNRESOLVED' },
  'a field without normalized status authority must fail closed',
);

const hiddenContainer = snapshot();
hiddenContainer.statusContract.containerStatus = [{ containerId: 'section.identity', visible: false, disabled: false }];
const hiddenContainerFields = collectFields(presentContractV2Form(createContractV2Store(hiddenContainer), 'edit').zones.primary);
assert.equal(
  hiddenContainerFields.find((field) => field.fieldCode === 'name')?.visible,
  false,
  'container visibility must constrain descendant fields',
);


const conditionalContainer = snapshot();
conditionalContainer.layoutContract.containerTree[0].modifiers = {
  invisible: {kind: 'field_compare', field: 'draft_category', operator: '!=', value: 'fund'},
};
conditionalContainer.statusContract.containerStatus = [{
  containerId: 'section.identity', visible: false, disabled: false, reasonCode: 'NATIVE_MODIFIER_INVISIBLE',
}];
const conditionalStore = createContractV2Store(conditionalContainer);
for (const [category, expected] of [['salary', false], ['fund', true], ['salary', false]] as const) {
  const presented = presentContractV2Form(conditionalStore, 'create', {draft_category: category});
  assert.equal(collectFields(presented.zones.primary).find(field => field.fieldCode === 'name')?.visible, expected);
  const bridge = buildCanonicalNativeFormBridge(presented);
  assert.equal(bridge.nodeVisible(bridge.primaryNodes[0]), expected, 'actual canonical bridge tracks the draft group');
}
for (const denial of ['authority', 'disabled', 'static', 'missing', 'unresolved', 'widget'] as const) {
  const blocked = structuredClone(conditionalContainer);
  const status = blocked.statusContract.containerStatus[0];
  if (denial === 'authority') status.reasonCode = 'POLICY_HIDDEN';
  if (denial === 'disabled') status.disabled = true;
  if (denial === 'static') blocked.layoutContract.containerTree[0].visible = false;
  if (denial === 'unresolved') {status.reasonCode = 'NATIVE_MODIFIER_UNRESOLVED'; status.disabled = true;}
  if (denial === 'widget') {
    const field = blocked.statusContract.widgetStatus.find(row => row.widgetId === 'field.name')!;
    field.visible = false; field.auth = 'none';
  }
  if (denial === 'missing') {
    assert.throws(() => presentContractV2Form(createContractV2Store(blocked), 'create', {}), { name: 'ContractGapError' });
    continue;
  }
  const presented = presentContractV2Form(createContractV2Store(blocked), 'create', {draft_category: 'fund'});
  assert.equal(collectFields(presented.zones.primary).find(field => field.fieldCode === 'name')?.visible, false, denial);
}

const disabledContainer = snapshot();
disabledContainer.statusContract.containerStatus = [{ containerId: 'section.identity', visible: true, disabled: true }];
const disabledContainerField = collectFields(
  presentContractV2Form(createContractV2Store(disabledContainer), 'edit').zones.primary,
).find((field) => field.fieldCode === 'name');
assert.deepEqual(
  { readonly: disabledContainerField?.readonly, disabled: disabledContainerField?.disabled },
  { readonly: true, disabled: true },
  'container disabled state must constrain descendant fields',
);

const productionNativeChildren = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
const nativeChild = productionNativeChildren.layoutContract.containerTree[0].children[0] as Record<string, unknown>;
nativeChild.widgetId = 'field.name';
delete nativeChild.containerId;
delete nativeChild.containerType;
delete nativeChild.title;
const normalizedNativeChild = decodeContractV2Snapshot(productionNativeChildren).layoutContract.containerTree[0].children[0];
assert.equal(normalizedNativeChild.containerId, 'field.name');
assert.equal(normalizedNativeChild.containerType, 'field');
assert.equal(normalizedNativeChild.title, '', 'native identity must not become a visible title');
assert.equal(normalizedNativeChild.span, 12);

// A layout node without a declared span is a declaration gap, not a full-row
// default.  The decoder fails closed instead of fabricating ``24`` so the
// missing declaration is visible and closed at the declaration layer.
const spanlessRoot = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
delete spanlessRoot.layoutContract.containerTree[0].span;
assert.throws(
  () => decodeContractV2Snapshot(spanlessRoot),
  /containerTree\[0\]\.span must be an integer between 1 and 24/,
  'a layout root without a declared span must stop',
);
const spanlessChild = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
delete (spanlessChild.layoutContract.containerTree[0].children[0] as Record<string, unknown>).span;
assert.throws(
  () => decodeContractV2Snapshot(spanlessChild),
  /containerTree\[0\]\.children\[0\]\.span must be an integer between 1 and 24/,
  'a layout child without a declared span must stop',
);

const anonymousNativeContainer = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
const anonymousGroup = anonymousNativeContainer.layoutContract.containerTree[0].children[0] as Record<string, unknown>;
anonymousGroup.containerId = 'container.native.0.children.0';
((anonymousGroup.widgetList as Array<Record<string, unknown>>)[0]).ownerContainerId = 'container.native.0.children.0';
anonymousGroup.containerType = 'group';
anonymousGroup.type = 'group';
delete anonymousGroup.title;
delete anonymousGroup.label;
delete anonymousGroup.string;
anonymousGroup.name = 'native_internal_group';
assert.equal(
  decodeContractV2Snapshot(anonymousNativeContainer).layoutContract.containerTree[0].children[0].title,
  '',
  'anonymous native container identity must remain non-visual',
);

const anonymousNativeRoot = snapshot();
anonymousNativeRoot.layoutContract.containerTree[0].title = '';
assert.equal(
  decodeContractV2Snapshot(anonymousNativeRoot).layoutContract.containerTree[0].title,
  '',
  'anonymous native root container must support an explicitly empty display title',
);

const mixedNativeContent = snapshot();
mixedNativeContent.layoutContract.containerTree[0].children.splice(1, 0, {
  containerId: 'text.native.identity.separator',
  containerType: 'text',
  type: 'text',
  title: '',
  text: '· 状态',
  span: 24,
  children: [],
  widgetList: [],
});
mixedNativeContent.statusContract.containerStatus.push({
  containerId: 'text.native.identity.separator', visible: true, disabled: false,
});
const mixedNativeModel = presentContractV2Form(createContractV2Store(mixedNativeContent), 'edit');
assert.deepEqual(
  mixedNativeModel.zones.primary[0].children.map((node) => [node.kind, node.text]),
  [['field', ''], ['text', '· 状态'], ['field', ''], ['notebook', '']],
  'canonical presenter must preserve mixed native field/text order',
);

const aggregatedNativeChildren = snapshot();
aggregatedNativeChildren.layoutContract.containerTree[0].children[0].widgetList = [];
const aggregatedFields = collectFields(presentContractV2Form(createContractV2Store(aggregatedNativeChildren), 'edit').zones.primary);
assert.deepEqual(
  aggregatedFields.map((field) => field.fieldCode),
  ['state', 'line_ids'],
  'normalized store must not synthesize a missing widget from a native field node',
);

const duplicateAcrossRoots = snapshot();
duplicateAcrossRoots.layoutContract.containerTree.splice(1, 0, {
  containerId: 'legacy.identity.mirror', containerType: 'group', type: 'group', title: 'Legacy mirror', span: 24,
  children: [], widgetList: [{
    widgetId: 'field.name', widgetType: 'input', fieldCode: 'name', label: 'Name', span: 12,
    semanticType: 'text', capabilities: [], componentConfig: { fieldType: 'char' },
    ownerContainerId: 'legacy.identity.mirror',
  }],
});
assert.throws(
  () => decodeContractV2Snapshot(duplicateAcrossRoots),
  /duplicate widget identity field.name/,
  'the decoder must reject duplicate widget ownership instead of relying on presenter de-duplication',
);

const duplicateOccurrences = snapshot();
const duplicateRoot = duplicateOccurrences.layoutContract.containerTree[0];
const duplicateBaseWidget = duplicateRoot.children[0].widgetList[0];
const duplicateIdentity = (index: number, locator: string) => ({
  schemaVersion: '1.0.0' as const,
  model: 'x.document',
  viewType: 'form',
  viewId: 801,
  viewXmlId: 'x.document_form',
  viewContentHash: '4'.repeat(64),
  viewStructureKey: `struct.v1.${'5'.repeat(24)}`,
  crossEnvironmentStable: true,
  kind: 'field' as const,
  name: 'name',
  nativeLocator: locator,
  occurrenceIndex: index,
  sourcePosition: index,
  occurrenceKey: `occ.v1.${String(index).padStart(24, '6')}`,
  authoritative: true,
  sourceAuthority: {
    kind: 'ir.ui.view' as const,
    projectionOnly: true as const,
    noBusinessFactAuthority: true as const,
  },
});
duplicateRoot.widgetList = [];
duplicateRoot.children = [
  {
    ...duplicateRoot.children[0],
    containerId: 'field.name.occ.first',
    fieldCode: 'name',
    widgetId: 'field.name.occ.first',
    nativeLocator: 'form/field[name=name][1]',
    occurrenceIndex: 1,
    sourcePosition: 1,
    nativeIdentity: duplicateIdentity(1, 'form/field[name=name][1]'),
    widgetList: [{
      ...duplicateBaseWidget,
      widgetId: 'field.name.occ.first',
      ownerContainerId: 'field.name.occ.first',
      nativeLocator: 'form/field[name=name][1]',
      occurrenceIndex: 1,
      sourcePosition: 1,
      nativeIdentity: duplicateIdentity(1, 'form/field[name=name][1]'),
      fieldDescriptor: {
        schemaVersion: '1.0.0',
        fieldCode: 'name',
        label: 'Name',
        fieldType: 'char',
        widgetType: 'input',
        semanticType: 'text',
      },
      componentConfig: {
        ...duplicateBaseWidget.componentConfig,
        native_locator: 'form/field[name=name][1]',
        occurrence_index: 1,
        source_position: 1,
      },
    }],
  },
  {
    ...duplicateRoot.children[0],
    containerId: 'field.name.occ.second',
    fieldCode: 'name',
    widgetId: 'field.name.occ.second',
    nativeLocator: 'form/field[name=name][2]',
    occurrenceIndex: 2,
    sourcePosition: 2,
    nativeIdentity: duplicateIdentity(2, 'form/field[name=name][2]'),
    widgetList: [{
      ...duplicateBaseWidget,
      widgetId: 'field.name.occ.second',
      ownerContainerId: 'field.name.occ.second',
      nativeLocator: 'form/field[name=name][2]',
      occurrenceIndex: 2,
      sourcePosition: 2,
      nativeIdentity: duplicateIdentity(2, 'form/field[name=name][2]'),
      fieldDescriptor: {
        schemaVersion: '1.0.0',
        fieldCode: 'name',
        label: 'Name',
        fieldType: 'char',
        widgetType: 'input',
        semanticType: 'text',
      },
      componentConfig: {
        ...duplicateBaseWidget.componentConfig,
        native_locator: 'form/field[name=name][2]',
        occurrence_index: 2,
        source_position: 2,
      },
    }],
  },
];
duplicateOccurrences.statusContract.widgetStatus = [
  { widgetId: 'field.name.occ.first', visible: true, readonly: true, required: false, disabled: false, auth: 'read' },
  { widgetId: 'field.name.occ.second', visible: true, readonly: false, required: true, disabled: false, auth: 'edit' },
];
const decodedDuplicateOccurrences = decodeContractV2Snapshot(duplicateOccurrences);
const duplicateOccurrenceStore = createContractV2Store(decodedDuplicateOccurrences);
assert.equal(duplicateOccurrenceStore.widgetsByFieldCodeAll.get('name')?.length, 2);
const duplicateOccurrenceFields = collectFields(
  presentContractV2Form(duplicateOccurrenceStore, 'edit').zones.primary,
);
assert.deepEqual(
  duplicateOccurrenceFields.map((field) => [field.widgetId, field.readonly, field.required]),
  [
    ['field.name.occ.first', true, false],
    ['field.name.occ.second', false, true],
  ],
  'canonical form must preserve same-field occurrences and their independent status',
);
const readonlyTaskDuplicateOccurrences = structuredClone(duplicateOccurrences);
readonlyTaskDuplicateOccurrences.formStructureContract = governedFormStructure('context');
const readonlyTaskDuplicateFloorplan = composeCanonicalFormFloorplan(presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(readonlyTaskDuplicateOccurrences)),
  'readonly',
));
assert.deepEqual(
  collectFields([
    ...readonlyTaskDuplicateFloorplan.summaryNodes,
    ...readonlyTaskDuplicateFloorplan.taskNodes,
    ...readonlyTaskDuplicateFloorplan.contextNodes,
    ...readonlyTaskDuplicateFloorplan.overflowContextNodes,
  ]).filter((field) => field.fieldCode === 'name').map((field) => field.widgetId),
  ['field.name.occ.second'],
  'readonly task Floorplans must show one strongest occurrence for a repeated business fact',
);
const equivalentCreateOccurrences = structuredClone(duplicateOccurrences);
equivalentCreateOccurrences.statusContract.widgetStatus = [
  { widgetId: 'field.name.occ.first', visible: true, readonly: false, required: true, disabled: false, auth: 'edit' },
  { widgetId: 'field.name.occ.second', visible: true, readonly: false, required: true, disabled: false, auth: 'edit' },
];
assert.deepEqual(
  collectFields(composeCanonicalFormFloorplan(presentContractV2Form(
    createContractV2Store(decodeContractV2Snapshot(equivalentCreateOccurrences)),
    'create',
  )).taskNodes).map((field) => field.widgetId),
  ['field.name.occ.second'],
  'create floorplan must merge equivalent occurrences while preserving the retained canonical identity',
);

const duplicateOccurrenceStatus = snapshot();
const duplicateStatusRoot = duplicateOccurrenceStatus.layoutContract.containerTree[0];
duplicateStatusRoot.widgetList = [];
duplicateStatusRoot.children = [
  { ...duplicateStatusRoot.children[0], widgetId: 'field.name.occ.same', nativeLocator: 'form/field[name=name][1]', occurrenceIndex: 1, sourcePosition: 1, widgetList: [] },
  { ...duplicateStatusRoot.children[0], widgetId: 'field.name.occ.same', nativeLocator: 'form/field[name=name][2]', occurrenceIndex: 2, sourcePosition: 2, widgetList: [] },
];
duplicateOccurrenceStatus.statusContract.widgetStatus = [
  { widgetId: 'field.name.occ.same', visible: true, readonly: false, required: false, disabled: false },
];
assert.throws(() => decodeContractV2Snapshot(duplicateOccurrenceStatus), /duplicate form occurrence widgetId/);

const missingOccurrenceStatus = snapshot();
const missingStatusRoot = missingOccurrenceStatus.layoutContract.containerTree[0];
missingStatusRoot.widgetList = [];
missingStatusRoot.children = [{ ...missingStatusRoot.children[0], widgetId: 'field.name.occ.missing', nativeLocator: 'form/field[name=name]', occurrenceIndex: 1, sourcePosition: 1, widgetList: [] }];
missingOccurrenceStatus.statusContract.widgetStatus = [];
assert.throws(() => decodeContractV2Snapshot(missingOccurrenceStatus), /requires exactly one status/);

const orphanOccurrenceStatus = snapshot();
orphanOccurrenceStatus.statusContract.widgetStatus.push({ widgetId: 'field.name.occ.orphan', visible: true, readonly: false, required: false, disabled: false });
assert.throws(() => decodeContractV2Snapshot(orphanOccurrenceStatus), /orphan form widget status/);

const renderedName = canonicalFieldToFormSection(fields.find((field) => field.fieldCode === 'name')!);
assert.deepEqual(
  { key: renderedName.key, name: renderedName.name, value: renderedName.value, readonly: renderedName.readonly },
  { key: 'field.name', name: 'name', value: 'D-001', readonly: false },
  'renderer mapping must preserve canonical widget identity and state without native layout input',
);
const readonlyEmptyRelation = {
  ...fields.find((field) => field.fieldCode === 'name')!,
  fieldCode: 'ledger_line_ids',
  fieldType: 'one2many',
  readonly: true,
};
const emptyRelationProjection = {
  visibleOne2manyRows: () => [],
};
assert.equal(
  canonicalFieldHasPresentableValue(readonlyEmptyRelation, emptyRelationProjection),
  false,
  'empty readonly relations must not consume formal task-page space',
);
assert.equal(
  canonicalFieldHasPresentableValue({ ...readonlyEmptyRelation, readonly: false }, emptyRelationProjection),
  true,
  'editable empty relations remain visible so users can add business detail',
);
assert.equal(
  canonicalFieldHasPresentableValue({ ...readonlyEmptyRelation, fieldType: 'many2many' }, emptyRelationProjection),
  true,
  'many2many components remain visible because attachment and selector actions own their empty presentation',
);
assert.equal(
  canonicalFieldHasPresentableValue(readonlyEmptyRelation, {
    ...emptyRelationProjection,
    visibleOne2manyRows: () => [{ key: 'ledger:1', values: { amount: 100 } }],
  }),
  true,
  'readonly relations with business rows remain visible',
);
assert.equal(canonicalNodeHasContent(model.zones.subordinate.find((node) => node.kind === 'chatter')!), true);
assert.deepEqual(
  canonicalSectionFields(model.zones.primary[0]).map((field) => field.fieldCode),
  [],
  'a parent must not hoist fields out of native child-node order',
);
assert.equal(
  visibleCanonicalChildren(model.zones.primary[0]).some((node) => node.kind === 'field'),
  true,
  'leaf field nodes must remain in native child-node order',
);

const invalidNativeChild = snapshot() as ContractV2Snapshot & { layoutContract: { containerTree: Array<Record<string, unknown>> } };
invalidNativeChild.layoutContract.containerTree[0].children = [{ children: [], widgetList: [] }];
assert.throws(() => decodeContractV2Snapshot(invalidNativeChild), /requires a stable native identity/);

const invalidExplicitSpan = snapshot();
invalidExplicitSpan.layoutContract.containerTree[0].span = 0;
assert.throws(() => decodeContractV2Snapshot(invalidExplicitSpan), /span must be an integer between 1 and 24/);

const missingIdentity = snapshot();
delete missingIdentity.actionContract.actionRuleList[0].backendIdentity;
assert.throws(() => presentContractV2Form(createContractV2Store(missingIdentity), 'edit'), /ACTION_REFERENCE_MISSING/);

const missingEntitlement = snapshot();
delete missingEntitlement.actionContract.actionRuleList[0].entitlementEvaluated;
assert.deepEqual(
  presentContractV2Form(createContractV2Store(missingEntitlement), 'edit').actionBar,
  [],
  'an action without explicit entitlement authority must not enter the canonical action bar',
);

const missingCanonicalButtonStatus = snapshot();
missingCanonicalButtonStatus.statusContract.buttonStatus = [];
assert.deepEqual(
  presentContractV2Form(createContractV2Store(missingCanonicalButtonStatus), 'edit').actionBar,
  [],
  'an action without a matching explicit button status must not enter the canonical action bar',
);

const ambiguousCanonicalIdentity = snapshot();
ambiguousCanonicalIdentity.actionContract.actionRuleList.push({
  ...ambiguousCanonicalIdentity.actionContract.actionRuleList[0],
  actionId: 'action.submit.alias', actionKey: 'action_submit_alias',
});
ambiguousCanonicalIdentity.statusContract.buttonStatus.push({
  btnId: 'action.submit.alias', visible: true, disabled: false,
});
assert.deepEqual(
  presentContractV2Form(createContractV2Store(ambiguousCanonicalIdentity), 'edit').actionBar,
  [],
  'an ambiguous backend identity must fail closed before canonical action placement',
);

const mismatchedCanonicalStatus = snapshot();
mismatchedCanonicalStatus.statusContract.buttonStatus[0].backendIdentity = 'button:object:another_action';
assert.deepEqual(
  presentContractV2Form(createContractV2Store(mismatchedCanonicalStatus), 'edit').actionBar,
  [],
  'a mismatched status identity must fail closed before canonical action placement',
);

const mergedWinnerStatusByIdentity = snapshot();
mergedWinnerStatusByIdentity.actionContract.actionRuleList[0].actionId = 'action.runtime_submit_winner';
mergedWinnerStatusByIdentity.actionContract.actionRuleList[0].actionKey = 'runtime_submit_winner';
mergedWinnerStatusByIdentity.statusContract.buttonStatus = [{
  btnId: 'btn.native_submit_occurrence',
  backendIdentity: 'button:object:action_submit',
  visible: true,
  disabled: false,
}];
assert.deepEqual(
  presentContractV2Form(createContractV2Store(mergedWinnerStatusByIdentity), 'edit').actionBar.map((action) => action.key),
  ['runtime_submit_winner'],
  'a merged action winner must join authoritative status by backend identity, not an incidental source key',
);

const ambiguousStatusIdentity = structuredClone(mergedWinnerStatusByIdentity);
ambiguousStatusIdentity.statusContract.buttonStatus.push({
  btnId: 'btn.duplicate_submit_status',
  backendIdentity: 'button:object:action_submit',
  visible: true,
  disabled: false,
});
assert.deepEqual(
  presentContractV2Form(createContractV2Store(ambiguousStatusIdentity), 'edit').actionBar,
  [],
  'duplicate status rows for one backend identity must fail closed',
);

const disabledSecondaryPrimary = snapshot();
disabledSecondaryPrimary.actionContract.actionRuleList.push({
  ...disabledSecondaryPrimary.actionContract.actionRuleList[0],
  actionId: 'action.blocked', backendIdentity: 'button:object:action_blocked', actionKey: 'action_blocked',
  enabled: true, disabled: false,
});
disabledSecondaryPrimary.statusContract.buttonStatus.push({
  btnId: 'btn.action_blocked', visible: true, disabled: true, reasonCode: 'ACTION_NOT_AVAILABLE_IN_STATE',
});
const disabledSecondaryPrimaryModel = presentContractV2Form(
  createContractV2Store(disabledSecondaryPrimary),
  'edit',
);
assert.equal(
  disabledSecondaryPrimaryModel.actionBar.filter((action) => action.visible && action.enabled && action.tier === 'primary').length,
  1,
  'a visible disabled primary must not compete with the one effective primary action',
);
assert.deepEqual(
  disabledSecondaryPrimaryModel.actionBar.find((action) => action.key === 'action_blocked'),
  {
    key: 'action_blocked', label: 'Submit', tier: 'primary', visible: true, enabled: false,
    icon: 'fa-check',
    reasonCode: 'ACTION_NOT_AVAILABLE_IN_STATE', visibleProfiles: ['edit', 'readonly'],
    safety: { level: 'danger', requiresConfirmation: true },
    actionRef: disabledSecondaryPrimary.actionContract.actionRuleList[1],
  },
  'disabled action evidence must remain visible and fail closed',
);
assert.deepEqual(
  composeCanonicalFormFloorplan(disabledSecondaryPrimaryModel).blockedActions.map((action) => action.key),
  ['action_blocked'],
  'a blocked canonical primary must remain explicit floorplan evidence',
);

const duplicatePrimary = snapshot();
duplicatePrimary.actionContract.actionRuleList.push({
  ...duplicatePrimary.actionContract.actionRuleList[0],
  actionId: 'action.other', backendIdentity: 'button:object:action_other', actionKey: 'action_other',
});
duplicatePrimary.statusContract.buttonStatus.push({ btnId: 'action.other', visible: true, disabled: false });
assert.throws(() => presentContractV2Form(createContractV2Store(duplicatePrimary), 'edit'), /MULTIPLE_PRIMARY_ACTIONS/);

const resolvedDuplicateSubmit = snapshot();
resolvedDuplicateSubmit.actionContract.actionRuleList[0] = {
  ...resolvedDuplicateSubmit.actionContract.actionRuleList[0],
  actionId: 'action.native_submit',
  actionKey: 'native_submit',
  backendIdentity: 'native_button:object:action_submit:/form[1]/header[1]/button[1]:1',
  sourceWidgetId: 'page.header',
  button: { name: 'action_submit', type: 'object' },
  presentationPriority: 100,
};
resolvedDuplicateSubmit.actionContract.actionRuleList.push({
  ...resolvedDuplicateSubmit.actionContract.actionRuleList[0],
  actionId: 'action.weak_submit',
  actionKey: 'weak_submit',
  backendIdentity: 'button:object:action_submit',
  sourceWidgetId: 'page.root',
  presentationPriority: 250,
  presentation: { tier: 'secondary' },
});
resolvedDuplicateSubmit.actionContract.primaryResolution = {
  policy: 'single_effective_primary_per_record_state',
  winner: 'native_button:object:action_submit:/form[1]/header[1]/button[1]:1',
  demoted: [{
    actionId: 'action.weak_submit',
    backendIdentity: 'button:object:action_submit',
    previousTier: 'primary',
    effectiveTier: 'secondary',
  }],
};
resolvedDuplicateSubmit.statusContract.buttonStatus = [
  {
    btnId: 'btn.native_submit', visible: true, disabled: false,
    backendIdentity: 'native_button:object:action_submit:/form[1]/header[1]/button[1]:1',
  },
  {
    btnId: 'btn.weak_submit', visible: true, disabled: false,
    backendIdentity: 'button:object:action_submit',
  },
];
const decodedResolvedDuplicateSubmit = decodeContractV2Snapshot(resolvedDuplicateSubmit);
assert.equal(
  collectContractV2ButtonStatusById(createContractV2Store(decodedResolvedDuplicateSubmit))['btn.native_submit']?.backendIdentity,
  'native_button:object:action_submit:/form[1]/header[1]/button[1]:1',
  'button status projection must preserve the backend identity used by the unified action executor',
);
assert.deepEqual(
  decodedResolvedDuplicateSubmit.actionContract.primaryResolution,
  resolvedDuplicateSubmit.actionContract.primaryResolution,
  'the normalized store must retain the backend primary-action verdict',
);
assert.deepEqual(
  presentContractV2Form(createContractV2Store(decodedResolvedDuplicateSubmit), 'readonly')
    .actionBar.map((action) => action.actionRef.actionId),
  ['action.native_submit'],
  'a backend-demoted duplicate must not become a second product action',
);

const prioritizedDuplicateAction = snapshot();
prioritizedDuplicateAction.actionContract.actionRuleList[0] = {
  ...prioritizedDuplicateAction.actionContract.actionRuleList[0],
  actionId: 'action.native_cancel', actionKey: 'native_cancel',
  backendIdentity: 'native_button:object:action_cancel:/form/header/button[1]:1',
  sourceWidgetId: 'page.header', button: { name: 'action_cancel', type: 'object' },
  presentationPriority: 100, presentationAuthority: 'native_contract',
  presentation: { tier: 'overflow' },
};
prioritizedDuplicateAction.actionContract.actionRuleList.push({
  ...prioritizedDuplicateAction.actionContract.actionRuleList[0],
  actionId: 'action.product_cancel', actionKey: 'product_cancel',
  backendIdentity: 'button:object:action_cancel', sourceWidgetId: 'page.root',
  presentationPriority: 250, presentationAuthority: 'product_contract',
  presentation: { tier: 'secondary' },
});
prioritizedDuplicateAction.statusContract.buttonStatus = [
  { btnId: 'action.native_cancel', visible: true, disabled: false },
  { btnId: 'action.product_cancel', visible: true, disabled: false },
];
assert.deepEqual(
  presentContractV2Form(createContractV2Store(prioritizedDuplicateAction), 'readonly')
    .actionBar.map((action) => action.actionRef.actionId),
  ['action.product_cancel'],
  'the highest backend presentation priority must own one duplicated execution identity',
);

const normalizedAction = snapshot().actionContract.actionRuleList[0];
assert.deepEqual(
  contractActionConfirmationPrompt({
    key: 'action_submit', label: 'Submit', hint: '',
    actionSafety: {
      classification: 'danger', requiresConfirm: true,
      confirmMessage: 'Submit this document?', reasonCode: 'NATIVE_BUTTON_DANGEROUS_ACTION',
    },
  } as never),
  { actionLabel: 'Submit', message: 'Submit this document?' },
  'native confirm message must reach the confirmation interaction unchanged',
);
assert.equal(
  contractActionConfirmationPrompt({
    key: 'action_help', label: 'Help', hint: 'Descriptive help only',
  } as never),
  null,
  'button help must never manufacture a confirmation prompt',
);
assert.deepEqual(
  contractActionConfirmationPrompt({
    key: 'action_submit', label: '提交审批',
    hint: '收款账户尚未完整，付款执行前必须补齐。',
    requiresConfirmation: true,
  } as never),
  {
    actionLabel: '提交审批',
    message: '收款账户尚未完整，付款执行前必须补齐。',
  },
  'an authoritative action advisory must appear when the user starts that action',
);
for (const hint of ['', '   ']) assert.throws(
  () => contractActionConfirmationPrompt({
    key: 'action_submit', label: '提交审批', hint, requiresConfirmation: true,
  } as never),
  { name: 'ContractGapError' },
  'declared confirmation without its message stops instead of silently executing',
);
assert.throws(() => contractActionConfirmationPrompt({
  label: 'Danger', requiresConfirmation: true, hint: '',
  actionSafety: { classification: 'danger', requiresConfirm: true, confirmMessage: 'Existing safety' },
} as never), { name: 'ContractGapError' }, 'danger cannot hide a missing advisory declaration');
const readonlySaveSnapshot = snapshot();
readonlySaveSnapshot.actionContract.actionRuleList = [{
  ...readonlySaveSnapshot.actionContract.actionRuleList[0],
  actionId: 'form.save', backendIdentity: 'contract_action:form.save',
  visibleProfiles: ['create', 'edit', 'readonly'],
}];
readonlySaveSnapshot.statusContract.buttonStatus = [{ btnId: 'form.save', visible: true, disabled: false }];
assert.deepEqual(
  presentContractV2Form(createContractV2Store(readonlySaveSnapshot), 'readonly').actionBar,
  [],
  'iteration one must retain the cb6e276 readonly save suppression behavior',
);
assert.equal(
  presentContractV2Form(createContractV2Store(readonlySaveSnapshot), 'edit').actionBar[0]?.visible,
  true,
  'the same normalized save action remains available in edit mode',
);

const contractAction = {
  key: 'action_submit', backendIdentity: 'button:object:action_submit', label: 'Submit', kind: 'object',
  level: 'header', selection: 'none', actionId: null, methodName: 'action_submit', targetModel: 'x.document',
  context: {}, domainRaw: '', target: '', url: '', enabled: true, hint: '', intent: '', semantic: '',
  sourceWidgetId: 'page.root', clientMode: '', visibleProfiles: ['edit', 'readonly'], requiredParams: [], requiresReason: false,
} satisfies ContractAction;
const occurrenceIdentity = {
  type: 'object', name: 'action_submit', native_locator: '/form/header/button[1]', occurrence_index: 1,
};
const occurrenceAction = {
  ...contractAction,
  authorityActionId: 'action.submit',
  nativeIdentity: occurrenceIdentity,
};
const mergedWinner = {
  ...snapshot().actionContract.actionRuleList[0],
  actionId: 'action.product_submit',
  actionKey: 'product_action_submit',
  button: { name: 'action_submit', type: 'object' },
  nativeIdentity: occurrenceIdentity,
};
const mergedWinnerStatus = {
  btnId: 'native_action_submit', visible: true, disabled: false,
  backendIdentity: 'button:object:action_submit',
};
const runtimeActions = buildContractFormActions({
  model: 'x.document', recordId: 7, renderProfile: 'edit', sceneReadyActions: [],
  v2ButtonStatus: { native_action_submit: mergedWinnerStatus },
  v2ActionRuleList: [mergedWinner],
});
const advisoryActions = buildContractFormActions({
  model: 'x.document', recordId: 7, renderProfile: 'edit', sceneReadyActions: [],
  v2ButtonStatus: { native_action_submit: mergedWinnerStatus },
  v2ActionRuleList: [{ ...mergedWinner, presentation: { ...mergedWinner.presentation,
    requires_confirmation: true, warning_message: '声明的复核提醒，可继续。' } }],
});
assert.equal(advisoryActions.length, 1);
assert.deepEqual(contractActionConfirmationPrompt(advisoryActions[0]), {
  actionLabel: advisoryActions[0].label, message: '声明的复核提醒，可继续。',
}, 'formal presentation warning reaches the existing action confirmation unchanged');
assert.equal(advisoryActions[0].enabled, runtimeActions[0].enabled, 'advisory cannot grant or deny action authority');
const canonicalAdvisoryExecution = resolveCanonicalFormActionExecution(mergedWinner, advisoryActions);
assert.equal(canonicalAdvisoryExecution.kind, 'contract-action');
if (canonicalAdvisoryExecution.kind === 'contract-action') assert.deepEqual(
  contractActionConfirmationPrompt(canonicalAdvisoryExecution.action),
  contractActionConfirmationPrompt(advisoryActions[0]), 'canonical exact reference consumes the same advisory');

assert.deepEqual(
  runtimeActions.map((action) => action.authorityActionId),
  ['action.product_submit'],
  'runtime action projection must join merged winners to status by backend identity',
);
assert.deepEqual(
  runtimeActions[0]?.nativeIdentity,
  occurrenceIdentity,
  'runtime action projection must retain the authoritative native occurrence for exact executor matching',
);
assert.deepEqual(
  buildContractFormActions({
    model: 'x.document', recordId: 7, renderProfile: 'edit', sceneReadyActions: [],
    v2ButtonStatus: {
      first: mergedWinnerStatus,
      second: { ...mergedWinnerStatus, btnId: 'duplicate_action_submit' },
    },
    v2ActionRuleList: [mergedWinner],
  }),
  [],
  'ambiguous status authority for one backend identity must fail closed',
);
assert.equal(
  resolveContractActionForNativeOccurrence([occurrenceAction], {
    action: { backendIdentity: 'button:object:action_submit' },
  }),
  occurrenceAction,
  'native rendering must resolve the already-authorized action by exact backend identity',
);
assert.equal(
  resolveContractActionForNativeOccurrence([occurrenceAction, { ...occurrenceAction }], {
    action: { backendIdentity: 'button:object:action_submit' },
  }),
  null,
  'ambiguous backend identity must fail closed',
);
assert.equal(
  resolveContractActionForNativeOccurrence([occurrenceAction], {
    action: { actionId: 'action.submit' },
  }),
  occurrenceAction,
  'native rendering may resolve the exact normalized action identity',
);
assert.equal(
  resolveContractActionForNativeOccurrence([occurrenceAction], {
    action: { nativeIdentity: occurrenceIdentity },
  }),
  occurrenceAction,
  'native rendering may resolve the exact effective-view occurrence identity',
);
assert.equal(
  resolveContractActionForNativeOccurrence([occurrenceAction], {
    action: { name: 'action_submit', label: 'Submit' },
  }),
  null,
  'method names and labels must never reconstruct executable authority',
);
assert.deepEqual(
  resolveCanonicalFormActionExecution(
    { ...normalizedAction, actionId: 'form.save', backendIdentity: 'contract_action:form.save' },
    [],
  ),
  { kind: 'save' },
  'standard normalized form.save must use the existing unified save executor',
);
assert.deepEqual(
  resolveCanonicalFormActionExecution(normalizedAction, [contractAction]),
  { kind: 'contract-action', action: contractAction },
  'business actions must resolve only by their normalized backend identity',
);
assert.deepEqual(
  resolveCanonicalFormActionExecution(normalizedAction, []),
  { kind: 'error', reasonCode: 'CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING' },
  'an unmapped normalized action must fail closed',
);
assert.deepEqual(
  resolveCanonicalFormActionExecution(normalizedAction, [contractAction, { ...contractAction }]),
  { kind: 'error', reasonCode: 'CANONICAL_FORM_ACTION_REFERENCE_AMBIGUOUS' },
  'a duplicated normalized backend identity must fail closed',
);
const secondOccurrenceIdentity = {
  ...occurrenceIdentity,
  native_locator: '/form/header/button[2]',
  occurrence_index: 2,
};
assert.deepEqual(
  resolveCanonicalFormActionExecution(
    { ...normalizedAction, nativeIdentity: occurrenceIdentity },
    [
      occurrenceAction,
      { ...occurrenceAction, nativeIdentity: secondOccurrenceIdentity },
    ],
  ),
  { kind: 'contract-action', action: occurrenceAction },
  'an authoritative native occurrence must disambiguate buttons sharing one backend identity',
);
assert.equal(
  resolveContractActionForNativeOccurrence(
    [occurrenceAction, { ...occurrenceAction, nativeIdentity: secondOccurrenceIdentity }],
    {
      action: {
        backendIdentity: 'button:object:action_submit',
        nativeIdentity: occurrenceIdentity,
      },
    },
  ),
  occurrenceAction,
  'native presentation and canonical execution must share the same occurrence-aware identity match',
);
assert.equal(
  validateCanonicalFormActionExecutors([
    { visible: true, enabled: true, actionRef: { ...normalizedAction, actionId: 'form.save', backendIdentity: 'contract_action:form.save' } },
    { visible: true, enabled: false, actionRef: { ...normalizedAction, enabled: true, disabled: false, backendIdentity: 'button:object:unmapped_disabled' } },
  ], []),
  null,
  'save and visible disabled actions keep the canonical page usable without inventing an executor',
);
assert.deepEqual(
  validateCanonicalFormActionExecutors([{ visible: true, enabled: true, actionRef: normalizedAction }], []),
  {
    reasonCode: 'CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING',
    actionId: 'action.submit',
    backendIdentity: 'button:object:action_submit',
  },
  'an executable action without an exact unified executor adapter must block canonical cutover',
);

assert.deepEqual(
  collectCanonicalFormActions(bodyActionModel).map((action) => action.actionRef.backendIdentity),
  ['button:object:action_submit', 'window_action:91'],
  'body-node actions must join actionBar actions in exact executor validation',
);
assert.deepEqual(
  validateCanonicalFormActionExecutors(collectCanonicalFormActions(bodyActionModel), [contractAction]),
  {
    reasonCode: 'CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING',
    actionId: 'action.open_lines',
    backendIdentity: 'window_action:91',
  },
  'an executable body-node action without an adapter must fail closed',
);

// A validation error names the business field it belongs to; the presenter maps
// it onto the position it may correct. Field identity is never recovered from
// the message text, so the label-collision case below keeps working by stating
// `state` explicitly.
const fieldError = (fieldCode: string, message: string): BusinessFieldError => createBusinessFieldError({
  code: BusinessErrorCodes.REQUIRED_VALUE_MISSING,
  message,
  target: createBusinessErrorTarget({ model: model.identity.model, recordId: null, fieldCode }),
})!;
{
  const sourceField = collectFields(model.zones.primary).find(field => field.fieldCode === 'name');
  assert.ok(sourceField);
  const reference = { ...sourceField, fieldType: 'many2one_reference', value: 24, readonly: true,
    fieldDescriptor: { ...sourceField.fieldDescriptor, fieldType: 'many2one_reference', semanticType: 'reference', referenceModelField: 'source_model' } };
  const source = { ...model, zones: { primary: [{ ...model.zones.primary[0], fields: [reference] }], subordinate: [] } };
  const rendered = applyCanonicalFormValidation(source, {}, {}, new Map([['name', { value: 24, text: 'project.project #24' }]]));
  assert.equal(canonicalFieldToFormSection(rendered.zones.primary[0].fields[0]).readonlyDisplayText, 'project.project #24');
  const replaced = applyCanonicalFormValidation(source, {}, {}, new Map([['name', { value: 72, text: 'old.model #72' }]]));
  const schema = canonicalFieldToFormSection(replaced.zones.primary[0].fields[0]);
  assert.equal(schema.readonlyDisplayText, '#24（缺少目标模型）');
  assert.equal(schema.value, 24);
}

const validationProjection = applyCanonicalFormValidation(model, indexBusinessFieldErrors([fieldError('name', 'Name 为必填项')]));
const validationField = collectFields(validationProjection.zones.primary).find((field) => field.fieldCode === 'name');
assert.equal(validationField?.invalid, true, 'canonical validation must mark the matching field invalid');
assert.equal(validationField?.errorText, 'Name 为必填项', 'canonical validation must retain the authoritative error text');
const renderedValidationField = canonicalFieldToFormSection(validationField!);
assert.equal(renderedValidationField.invalid, true, 'canonical field validation must reach the rendered control');
assert.equal(renderedValidationField.errorText, 'Name 为必填项', 'rendered validation must retain its accessible description');
const unrelatedValidationField = collectFields(validationProjection.zones.primary).find((field) => field.fieldCode === 'state');
assert.equal(unrelatedValidationField?.invalid, false, 'canonical validation must not mark unrelated fields invalid');
const labelCollisionProjection = applyCanonicalFormValidation(model, indexBusinessFieldErrors([fieldError('state', 'Name 与 State 的组合提示')]));
assert.equal(
  collectFields(labelCollisionProjection.zones.primary).find((field) => field.fieldCode === 'name')?.invalid,
  false,
  'canonical validation must never infer field identity from a label substring',
);
// `state` is an invisible, disabled context field in this contract. The error
// keeps its explicit business identity, but it is not projected onto a position
// the user can neither see nor correct; the form-level summary carries it.
assert.equal(
  collectFields(labelCollisionProjection.zones.primary).find((field) => field.fieldCode === 'state')?.invalid,
  false,
  'canonical validation must not project an error onto a position the user cannot see',
);
const labelCollisionError = fieldError('state', 'Name 与 State 的组合提示');
assert.equal(
  errorOwnsField(labelCollisionError, { model: model.identity.model, recordId: null, fieldCode: 'state' }),
  true,
  'the error still owns the field it names even when the page renders no position for it',
);
const visibleStateSnapshot = snapshot();
visibleStateSnapshot.statusContract.widgetStatus[1] = {
  widgetId: 'field.state', visible: true, readonly: true, required: false, disabled: false,
};
const visibleStateProjection = applyCanonicalFormValidation(
  presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(visibleStateSnapshot)), 'edit'),
  indexBusinessFieldErrors([labelCollisionError]),
);
assert.equal(
  collectFields(visibleStateProjection.zones.primary).find((field) => field.fieldCode === 'state')?.invalid,
  true,
  'canonical validation must project an explicit field identity even when labels overlap',
);
assert.equal(
  collectFields(visibleStateProjection.zones.primary).find((field) => field.fieldCode === 'name')?.invalid,
  false,
  'the overlapping label must not steal the error from the field it names',
);

assert.deepEqual(normalizeNativeFormStatusbar({
  recordId: 0,
  formView: { statusbar: { field: 'state', states: [{ value: 'draft', label: '草稿' }] } },
  fields: {}, formData: { state: 'draft' }, mainData: {}, fieldReadonly: () => false, readonly: false,
  fallback: { visible: false, field: '', current: '', states: [], reachedValues: [], readonly: true },
}), {
  visible: false, field: 'state', current: '', states: [{ value: 'draft', label: '草稿' }], reachedValues: [], readonly: true,
}, 'create forms must retain the native statusbar claim without rendering a business status');

console.log('[canonical_form_presenter_test] PASS presentation assertions');

// Container and navigation consume the same readonly display projection.
const emptySectionModel = structuredClone(bodyActionModel);
const sourceField = structuredClone(collectFields(emptySectionModel.zones.primary)[0]);
sourceField.value = null; sourceField.readonly = true; sourceField.visible = true;
sourceField.fieldType = 'char'; sourceField.fieldCode = 'generic_source'; sourceField.widgetId = 'generic.source';
const sourceSection = { ...emptySectionModel.zones.primary[0], nodeId: 'generic.source.group', kind: 'group',
  title: 'Source facts', text: '', visible: true, action: null, nativeWidget: '',
  attributes: { 'data-sc-anchor': 'generic-source' }, fields: [sourceField], children: [] };
const notePage = { ...sourceSection, nodeId: 'notes', kind: 'page', title: 'Notes', attributes: {}, fields: [], children: [] };
const attachmentPage = { ...notePage, nodeId: 'attachments', title: 'Attachments' };
emptySectionModel.zones.primary = [sourceSection, { ...notePage, nodeId: 'tabs', kind: 'notebook', children: [notePage, attachmentPage] }];
emptySectionModel.zones.subordinate = [];
const emptySectionBridge = buildCanonicalNativeFormBridge(emptySectionModel);
assert.equal(emptySectionBridge.nodeVisible(emptySectionBridge.primaryNodes[0]), true, 'declared visible empty readonly section retained');
assert.equal(emptySectionBridge.sectionLinks.some((item) => item.label === 'Source facts'), true, 'declared visible section navigation retained');
assert.equal(emptySectionBridge.nodeVisible(emptySectionBridge.primaryNodes[1]), true, 'notebook retained');
assert.equal(emptySectionBridge.primaryNodes[1].children?.length, 2, 'notes and attachments retained');
assert.equal(sourceSection.visible, true, 'projection does not mutate authoritative model');
for (const value of ['SOURCE-001', 0, false]) {
  sourceField.value = value;
  sourceField.fieldType = typeof value === 'boolean' ? 'boolean' : typeof value === 'number' ? 'float' : 'char';
  const populated = buildCanonicalNativeFormBridge(emptySectionModel);
  assert.equal(populated.nodeVisible(populated.primaryNodes[0]), true, 'populated/zero/false fact retained');
  assert.equal(populated.sectionLinks.some((item) => item.label === 'Source facts'), true);
}
sourceField.value = null; sourceField.fieldType = 'char';
const actionable = buildCanonicalNativeFormBridge(emptySectionModel, undefined, '', '');
assert.equal(actionable.nodeVisible(actionable.primaryNodes[0]), true, 'empty fact with authorized action retained');
// Native XML emits child field nodes, not only fields attached to a group.
sourceSection.fields = [];
sourceSection.children = [{ ...sourceSection, nodeId: 'generic.source.field', kind: 'field', title: '', attributes: {}, fields: [sourceField], children: [] }];
sourceField.visible = false;
const hiddenSource = buildCanonicalNativeFormBridge(emptySectionModel);
assert.equal(hiddenSource.nodeVisible(hiddenSource.primaryNodes[0].children![0]), false, 'upstream hidden occurrence is not revived');
sourceField.visible = true;
const childEmpty = buildCanonicalNativeFormBridge(emptySectionModel);
assert.equal(childEmpty.nodeVisible(childEmpty.primaryNodes[0]), true, 'nested visible empty field retains its parent section');
assert.equal(childEmpty.sectionLinks.some((item) => item.label === 'Source facts'), true);
sourceField.value = 'NATIVE-SOURCE';
assert.equal(buildCanonicalNativeFormBridge(emptySectionModel).nodeVisible(childEmpty.primaryNodes[0]), true, 'declared visibility does not depend on value changes');
const childPopulated = buildCanonicalNativeFormBridge(emptySectionModel);
assert.equal(childPopulated.nodeVisible(childPopulated.primaryNodes[0]), true, 'nested populated field retains its parent');
assert.equal(childPopulated.sectionLinks.some((item) => item.label === 'Source facts'), true);
emptySectionModel.identity.mode = 'create';
assert.equal(buildCanonicalNativeFormBridge(emptySectionModel).primaryNodes[0].visible, true, 'create controls retained');
console.log('[canonical_form_presenter] readonly empty/populated section and navigation: 10 cases passed');

// Complete declarations govern arbitrary business methods without name inference.
const declaredPause = { actions: [{ key: 'pause', method: 'transition_42' }], availableActions: [] };
assert.equal(resolveWorkflowActionAvailability(declaredPause, { methodName: 'transition_42' }).enabled, false);
assert.equal(resolveWorkflowActionAvailability(declaredPause, { methodName: 'action_submit' }).kind, 'unmanaged');
assert.equal(resolveWorkflowActionAvailability({ actions: declaredPause.actions }, { methodName: 'transition_42' }).kind, 'error');
assert.equal(resolveWorkflowActionAvailability({ ...declaredPause, actions: 'broken' }, { methodName: 'transition_42' }).kind, 'error');
assert.equal(resolveWorkflowActionAvailability({ ...declaredPause, actions: [...declaredPause.actions, ...declaredPause.actions] }, { methodName: 'transition_42' }).reasonCode, 'WORKFLOW_ACTION_IDENTITY_AMBIGUOUS');
assert.equal(resolveWorkflowActionAvailability({ availableActions: [{ key: 'submit', method: 'different_method', enabled: true }] }, { actionKey: 'submit', methodName: 'action_submit' }).kind, 'unmanaged');
assert.equal(resolveWorkflowActionAvailability({ availableActions: [{ key: 'submit', method: 'action_submit', target: { method: 'different_method' }, enabled: true }] }, submitIdentity).kind, 'error');
assert.equal(resolveWorkflowActionAvailability({ actions: [], availableActions: [{ key: 'submit', method: 'action_submit', enabled: true }] }, submitIdentity).kind, 'error');
assert.equal(resolveWorkflowActionAvailability({ ...declaredPause, availableActions: [{ key: 'pause', method: 'transition_42', enabled: true }] }, { methodName: 'transition_42' }).enabled, true);
const nativeOccurrences = [
  { key: 'native:first', method: 'ordinary', backendIdentity: 'native:first', nativeOccurrence: true },
  { key: 'native:second', method: 'ordinary', backendIdentity: 'native:second', nativeOccurrence: true },
];
const projectedNativeWorkflow = {
  actions: nativeOccurrences,
  availableActions: nativeOccurrences.map((row, index) => ({ ...row, enabled: index === 0 })),
};
assert.equal(resolveWorkflowActionAvailability(projectedNativeWorkflow,
  { methodName: 'ordinary', backendIdentity: 'native:first' }).enabled, true);
assert.equal(resolveWorkflowActionAvailability(projectedNativeWorkflow,
  { methodName: 'ordinary', backendIdentity: 'native:second' }).enabled, false);
assert.equal(resolveWorkflowActionAvailability(projectedNativeWorkflow,
  { methodName: 'ordinary', backendIdentity: 'native:other' }).kind, 'unmanaged');
assert.deepEqual(normalizeWorkflowActionRows(projectedNativeWorkflow, 'demo.record'), [],
  'projected workflow action references are already rendered by the native action contract');
const saveDraftWorkflow = {
  actions: [{ key: 'save_draft', method: null, kind: 'save', intent: 'data.write' }],
  availableActions: [{
    key: 'save_draft',
    method: null,
    kind: 'save',
    intent: 'data.write',
    enabled: true,
    target: { model: 'payment.request', id: 7, method: null },
  }],
};
assert.equal(
  resolveWorkflowActionAvailability(saveDraftWorkflow, { actionKey: 'save_draft' }).kind,
  'managed',
  'save actions may declare method=null without becoming an invalid contract',
);
const unavailableDeclaredSnapshot = snapshot();
unavailableDeclaredSnapshot.actionContract.actionRuleList[0].button = { type: 'object', name: 'transition_42' };
unavailableDeclaredSnapshot.workflowContract = declaredPause;
assert.equal(presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(unavailableDeclaredSnapshot)), 'edit').actionBar[0].enabled, false,
  'the shared presenter must disable a declared unavailable method regardless of its name');
const explainedUnavailableSnapshot = structuredClone(unavailableDeclaredSnapshot);
explainedUnavailableSnapshot.workflowContract = {
  ...declaredPause,
  availableActions: [{
    key: 'pause',
    method: 'transition_42',
    enabled: false,
    reason_code: 'PROJECT_TERMINAL_BLOCKED',
    blocked_message: '存在未完结来源类型，暂不能关闭项目。',
    target: { model: 'project.project', id: 7, method: 'transition_42' },
  }],
};
const explainedUnavailable = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(explainedUnavailableSnapshot)), 'edit',
).actionBar[0];
assert.equal(explainedUnavailable.enabled, false);
assert.equal(explainedUnavailable.reasonCode, 'PROJECT_TERMINAL_BLOCKED');
assert.equal(
  explainedUnavailable.reasonMessage,
  '存在未完结来源类型，暂不能关闭项目。',
  'workflow-disabled actions must retain the backend user-facing reason',
);
console.log('[canonical_form_presenter] complete declaration identity cases PASS count=10');

// Optional replay of an existing browser capture through the shared presenter.
// This does not create fixtures or claim runtime/browser behavior.
if (process.env.SC_CANONICAL_CAPTURE) {
  const { readFileSync } = await import('node:fs');
  const captured = JSON.parse(readFileSync(process.env.SC_CANONICAL_CAPTURE, 'utf8'));
  const expected = (process.env.SC_CANONICAL_CAPTURE_FIELDS || '').split(',').map((value) => value.trim()).filter(Boolean);
  assert.ok(expected.length, 'capture replay requires non-zero expected fields');
  type CapturedResponse = { contract?: { data?: { pageInfo?: { model?: string } } } };
  const response = (captured.contractResponses as CapturedResponse[]).find((row) => row.contract?.data?.pageInfo?.model === process.env.SC_CANONICAL_CAPTURE_MODEL);
  assert.ok(response, 'requested captured model exists');
  const model = presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(response.contract!.data)), 'create');
  const floorplan = composeCanonicalFormFloorplan(model);
  type CaptureNode = { fields: Array<{ visible?: boolean }>; children: CaptureNode[] };
  const fieldsIn = (nodes: CaptureNode[]): Array<{ visible?: boolean }> => {
    return nodes.flatMap((node) => [...node.fields.filter((field) => field.visible), ...fieldsIn(node.children)]);
  };
  const visibleFields = Object.entries(floorplan).filter(([key, value]) => key.endsWith('Nodes') && Array.isArray(value))
    .flatMap(([, nodes]) => fieldsIn(nodes as CaptureNode[]));
  for (const code of expected) {
    assert.ok(visibleFields.some((field) => field.fieldCode === code && !field.readonly && !field.disabled), `captured editable field retained: ${code}`);
  }
  console.log(`CAPTURE_FIELDS_PASS model=${model.identity.model} count=${expected.length}`);
}

const declarationOnlyWorkflow = { availabilityScope: 'declaration_only', actions: [{ key: 'submit', method: 'action_submit' }] };
assert.equal(resolveWorkflowActionAvailability(declarationOnlyWorkflow, { methodName: 'action_submit' }).kind, 'unmanaged');
assert.equal(resolveWorkflowActionAvailability({ ...declarationOnlyWorkflow, record_id: 7 }, { methodName: 'action_submit' }).kind, 'error');
assert.equal(resolveWorkflowActionAvailability({ actions: declarationOnlyWorkflow.actions }, { methodName: 'action_submit' }).kind, 'error');
console.log('[declaration-only-workflow] PASS cases=3');

const projectWorkflowStatus = normalizeWorkflowPhaseStatusbar({
  statusbar: {
    field: 'lifecycle_state',
    current: 'in_progress',
    readonly: true,
    source: 'workflowContract',
    states: [
      { value: 'draft', label: '草稿' },
      { value: 'in_progress', label: '执行中' },
      { value: 'paused', label: '已暂停' },
    ],
  },
});
assert.equal(projectWorkflowStatus.field, 'lifecycle_state');
assert.equal(projectWorkflowStatus.current, 'in_progress');
assert.equal(projectWorkflowStatus.states.length, 3);
assert.equal(projectWorkflowStatus.readonly, true);
assert.deepEqual(projectWorkflowStatus.reachedValues, [], 'selection order must not be presented as transition history');
const statusbarOccurrences = [
  { field: 'stage_id', nodeIdentity: 'field.stage_id' },
  { field: 'sc_state', nodeIdentity: 'field.sc_state' },
  { field: 'personal_stage_type_id', nodeIdentity: 'field.personal_stage_type_id' },
];
assert.deepEqual(
  selectNativeStatusbarOccurrence(statusbarOccurrences, 'sc_state'),
  { field: 'sc_state', nodeIdentity: 'field.sc_state' },
  'a workflow phase claims the exact matching native statusbar occurrence among multiple statusbars',
);
assert.equal(
  selectNativeStatusbarOccurrence(statusbarOccurrences, 'missing_state'),
  undefined,
  'a workflow phase must not claim an unrelated statusbar occurrence',
);
assert.equal(
  selectNativeStatusbarOccurrence(statusbarOccurrences)?.field,
  'stage_id',
  'legacy native statusbar presentation still selects the first declared occurrence',
);
assert.throws(
  () => normalizeWorkflowPhaseStatusbar({
    statusbar: {
      current: 'in_progress',
      readonly: true,
      source: 'workflowContract',
      states: [{ value: 'in_progress', label: '执行中' }],
    },
  }),
  /workflowContract\.statusbar field must be a non-empty string/,
  'workflow status must not invent a synthetic phase field',
);
assert.throws(
  () => normalizeWorkflowPhaseStatusbar({
    statusbar: {
      field: 'lifecycle_state',
      current: 'missing',
      readonly: true,
      source: 'workflowContract',
      states: [{ value: 'draft', label: '草稿' }],
    },
  }),
  /current missing is not listed in states/,
  'workflow status must fail closed when current is not a declared state',
);
console.log('[workflow-statusbar] PASS cases=6');

// Optional replay of the BE-CLOSE-01 authenticated API handoff. The sample is
// generated by the backend entry, never by this presentation test.
const workflowSamplePath = process.env.SC_WORKFLOW_CONTRACT_SAMPLE;
if (workflowSamplePath) {
  const { readFileSync } = await import('node:fs');
  const sample = JSON.parse(readFileSync(workflowSamplePath, 'utf8')) as {
    create_catalog_samples?: Array<{ contract?: Record<string, unknown> }>;
    persisted_record_samples?: Array<{ contract?: Record<string, unknown> }>;
    action_execution_readbacks?: Array<{ after?: Record<string, unknown> }>;
  };
  let checked = 0;
  for (const item of sample.create_catalog_samples || []) {
    const contract = item.contract || {};
    assert.equal(contract.availabilityScope, 'declaration_only');
    assert.equal(Object.prototype.hasOwnProperty.call(contract, 'record_id'), false);
    assert.equal(Object.prototype.hasOwnProperty.call(contract, 'availableActions'), false);
    const keys = new Set<string>();
    for (const raw of (contract.actions as Array<Record<string, unknown>> | undefined) || []) {
      const key = String(raw.key || '').trim();
      assert.ok(key && !keys.has(key), 'create catalog action keys must be unique');
      keys.add(key);
      if (raw.kind === 'save') assert.equal(raw.method, null);
      else assert.ok(String(raw.method || '').trim());
    }
    checked += 1;
  }
  for (const item of sample.persisted_record_samples || []) {
    const contract = item.contract || {};
    const statusbar = (contract.statusbar || {}) as Record<string, unknown>;
    assert.equal(contract.availabilityScope, 'record');
    assert.equal(statusbar.field, contract.stateField);
    assert.equal(statusbar.current, contract.rawState);
    assert.ok((statusbar.states as Array<Record<string, unknown>> | undefined)?.some(
      (state) => state.value === contract.rawState,
    ));
    const rows = (contract.availableActions as Array<Record<string, unknown>> | undefined) || [];
    assert.equal(new Set(rows.map((row) => String(row.key || ''))).size, rows.length);
    for (const row of rows) {
      const availability = resolveWorkflowActionAvailability(contract, {
        actionKey: row.key,
        methodName: row.method,
        backendIdentity: row.key,
      });
      assert.equal(
        availability.kind,
        'managed',
        `workflow availability must resolve ${String(contract.model)}:${String(row.key)}`,
      );
      if (row.enabled === false) {
        assert.ok(String(row.reason_code || '').trim());
        assert.ok(String(row.blocked_message || '').trim());
      }
    }
    checked += 1;
  }
  for (const item of sample.action_execution_readbacks || []) {
    const after = (item.after?.contract || {}) as Record<string, unknown>;
    assert.equal(after.availabilityScope, 'record');
    assert.equal((after.statusbar as Record<string, unknown>).field, after.stateField);
    checked += 1;
  }
  assert.ok(checked > 0, 'workflow sample replay requires non-zero contracts');
  console.log(`[workflow-contract-sample] PASS contracts=${checked}`);
}

// ---------------------------------------------------------------------------
// Declared action-rule authority (authorizationAllowed / businessAvailable)
// must be consumed, not merely decoded.  The negative case is proven against a
// baseline that is known to render the action enabled, so the injected deny is
// what flips the verdict.
// ---------------------------------------------------------------------------
function declaredSnapshot(extra: Record<string, unknown>) {
  const candidate = snapshot();
  candidate.actionContract.actionRuleList[0] = {
    ...candidate.actionContract.actionRuleList[0],
    ...extra,
  };
  return candidate;
}

const declaredBaseline = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(declaredSnapshot({}))), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.ok(declaredBaseline, 'declared-authority baseline must reach the action bar');
assert.equal(declaredBaseline?.enabled, true, 'declared-authority baseline: the action is enabled');
assert.equal(declaredBaseline?.reasonCode, '', 'declared-authority baseline: no denial reason');

const decodedDeclared = decodeContractV2Snapshot(declaredSnapshot({
  authorizationAllowed: true, businessAvailable: false,
})).actionContract.actionRuleList[0];
assert.equal(decodedDeclared.authorizationAllowed, true, 'a declared actor authorization must survive decoding');
assert.equal(decodedDeclared.businessAvailable, false, 'a declared business availability must survive decoding');
const decodedAbsent = decodeContractV2Snapshot(declaredSnapshot({})).actionContract.actionRuleList[0];
assert.equal(
  Object.prototype.hasOwnProperty.call(decodedAbsent, 'authorizationAllowed'), false,
  'an absent actor authorization must not be materialised',
);
assert.equal(
  Object.prototype.hasOwnProperty.call(decodedAbsent, 'businessAvailable'), false,
  'an absent business availability must not be materialised',
);

const businessDenied = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(declaredSnapshot({
    authorizationAllowed: true, businessAvailable: false,
  }))), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.equal(businessDenied?.enabled, false, 'an injected business unavailability must disable the action');
assert.equal(businessDenied?.actionRef.authorizationAllowed, true,
  'business unavailability must not be rewritten as actor denial');
assert.equal(businessDenied?.reasonCode, 'ACTION_NOT_BUSINESS_AVAILABLE', 'the business denial must be named');

const explainedStateDeniedSnapshot = declaredSnapshot({
  authorizationAllowed: true,
  businessAvailable: false,
  allowed: false,
  enabled: false,
  disabled: true,
  reasonCode: 'STATE_NOT_APPROVED',
  reasonMessage: '来源类型必须处于已批准状态。',
  visible: {
    attrs: {
      invisible: { kind: 'field_compare', field: 'state', operator: '!=', value: 'approved' },
    },
  },
});
explainedStateDeniedSnapshot.statusContract.buttonStatus[0].visible = true;
explainedStateDeniedSnapshot.statusContract.buttonStatus[0].disabled = true;
explainedStateDeniedSnapshot.statusContract.buttonStatus[0].reasonCode = 'STATE_NOT_APPROVED';
explainedStateDeniedSnapshot.statusContract.buttonStatus[0].reasonMessage = '来源类型必须处于已批准状态。';
explainedStateDeniedSnapshot.statusContract.buttonStatus[0].visibilityExplanation = 'business_state';
const explainedStateDenied = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(explainedStateDeniedSnapshot)), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.equal(
  explainedStateDenied?.visible,
  true,
  'an explicit authorized business-state denial must remain visible despite the source modifier',
);
assert.equal(explainedStateDenied?.enabled, false, 'the explained business-state denial must remain disabled');
assert.equal(
  explainedStateDenied?.reasonMessage,
  '来源类型必须处于已批准状态。',
  'the explained business-state denial must keep its user-facing reason',
);

const unprovenStateDeniedSnapshot = structuredClone(explainedStateDeniedSnapshot);
delete unprovenStateDeniedSnapshot.statusContract.buttonStatus[0].visibilityExplanation;
const unprovenStateDenied = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(unprovenStateDeniedSnapshot)), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.equal(
  unprovenStateDenied?.visible,
  true,
  'explicit authorized business unavailability must remain visible even when the native modifier hides the source button',
);
assert.equal(
  unprovenStateDenied?.enabled,
  false,
  'explicit authorized business unavailability remains disabled',
);
assert.equal(
  unprovenStateDenied?.reasonMessage,
  '来源类型必须处于已批准状态。',
  'explicit business unavailability retains the backend reason',
);

const invalidVisibilityExplanationSnapshot = structuredClone(explainedStateDeniedSnapshot);
(invalidVisibilityExplanationSnapshot.statusContract.buttonStatus[0] as unknown as Record<string, unknown>)
  .visibilityExplanation = 'native_modifier';
assert.throws(
  () => decodeContractV2Snapshot(invalidVisibilityExplanationSnapshot),
  /visibilityExplanation must equal business_state/,
  'visibility explanation must use the declared contract vocabulary',
);

const actorDenied = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(declaredSnapshot({ authorizationAllowed: false }))), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.equal(actorDenied, undefined, 'an unauthorized action must be hidden');

const declaredAllowed = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(declaredSnapshot({ authorizationAllowed: true, businessAvailable: true }))), 'edit',
).actionBar.find((action) => action.key === 'action_submit');
assert.equal(declaredAllowed?.enabled, true, 'a declared allow must not block the action');

console.log('[canonical_form_presenter] declared action authority cases PASS count=13');

// The ContractFormPage presenter carries the same declared authority, and must not
// drop it while re-projecting the rule row it consumes.
function legacyRows(extra: Record<string, unknown>): ContractAction[] {
  return buildContractFormActions({
    model: 'x.document',
    recordId: 1845,
    renderProfile: 'edit',
    sceneReadyActions: [],
    v2ButtonStatus: { 'btn.declared.submit': { visible: true, disabled: false } },
    v2ActionRuleList: [{
      actionKey: 'declared.submit', actionId: 9001, backendIdentity: 'btn.declared.submit', label: 'Submit',
      level: 'header', sourceWidgetId: 'page.header', targetScope: 'header', entitlementEvaluated: true,
      allowed: true, enabled: true, disabled: false, visible_profiles: ['edit'],
      target: { type: 'object' }, button: { type: 'object', name: 'declared_submit' },
      payload: { method: 'declared_submit' },
      ...extra,
    }],
  });
}

assert.equal(legacyRows({}).length, 1, 'legacy fixture must produce exactly one action');
assert.equal(legacyRows({})[0].enabled, true, 'legacy baseline: the action is enabled');
assert.equal(legacyRows({})[0].authorizationAllowed, true, 'legacy baseline: authorization is allowed');
const legacyBusinessDenied = legacyRows({ businessAvailable: false })[0];
assert.equal(legacyBusinessDenied.enabled, false, 'legacy: an injected business denial must disable the action');
assert.equal(legacyBusinessDenied.authorizationAllowed, true, 'legacy: business denial must not be rewritten as actor denial');
assert.equal(legacyBusinessDenied.hint, 'ACTION_NOT_BUSINESS_AVAILABLE', 'legacy: the business denial must be named');
assert.deepEqual(legacyRows({ authorizationAllowed: false }), [], 'legacy: an unauthorized action must be hidden');

console.log('[canonical_form_presenter] legacy declared action authority cases PASS count=7');

// ---------------------------------------------------------------------------
// A state-derived button status must not permanently freeze declared
// visibility.  The backend assembles the status once, against the record fields
// it knew at contract-fetch time; for a workspace/create form whose declared
// modifier depends on a still-empty field it can only state visible=false.  The
// renderer recomputes the declared modifier against live form values instead.
// The deferral is bounded: it requires a state-derived reason, a declared
// modifier and a resolvable dependency, and it never overrides authority.
// ---------------------------------------------------------------------------
function stateDependentNativeHeaderSnapshot() {
  const candidate = snapshot();
  candidate.actionContract.actionRuleList[0] = {
    ...candidate.actionContract.actionRuleList[0],
    actionId: 'action.action_project_borrow_company',
    actionKey: 'action_project_borrow_company',
    label: '项目借公司款',
    backendIdentity: 'native_button:object:action_project_borrow_company:/form[1]/header[1]/button[1]:1',
    sourceWidgetId: 'page.header',
    sourceChannel: 'native_form_header',
    button: { name: 'action_project_borrow_company', type: 'object' },
    nativeIdentity: nativeButtonIdentity(
      'action_project_borrow_company',
      '/form[1]/header[1]/button[1]',
      1,
      '9',
    ),
    visible: {
      attrs: {
        invisible: { kind: 'not', expr: { kind: 'field_truthy', field: 'project_id' } },
      },
    },
    visibleProfiles: ['create', 'edit', 'readonly'],
    entitlementEvaluated: true,
    allowed: true,
    enabled: true,
    disabled: false,
  };
  candidate.statusContract.buttonStatus = [{
    btnId: 'btn.action_project_borrow_company',
    visible: false,
    disabled: false,
    reasonCode: 'ACTION_NOT_VISIBLE_IN_STATE',
  }];
  return candidate;
}

function presentStateDependentNativeHeader(
  values: Record<string, unknown>,
  patch: Record<string, unknown> = {},
  statusPatch: Record<string, unknown> = {},
) {
  const candidate = stateDependentNativeHeaderSnapshot();
  candidate.actionContract.actionRuleList[0] = { ...candidate.actionContract.actionRuleList[0], ...patch };
  candidate.statusContract.buttonStatus = [{ ...candidate.statusContract.buttonStatus[0], ...statusPatch }];
  return presentContractV2Form(createContractV2Store(decodeContractV2Snapshot(candidate)), 'create', values);
}

const stateDependentBaseline = presentStateDependentNativeHeader({ project_id: '' });
assert.deepEqual(
  stateDependentBaseline.actionBar.map((action) => action.key), [],
  'baseline: a declared "not project_id" button stays hidden while the dependency is empty',
);

const stateDependentResolved = presentStateDependentNativeHeader({ project_id: 12 });
assert.deepEqual(
  stateDependentResolved.actionBar.map((action) => action.key), ['action_project_borrow_company'],
  'a frozen state-derived hide must be recomputed from the declared modifier and live values',
);
assert.equal(stateDependentResolved.actionBar[0]?.visible, true, 'the recomputed button is visible');
assert.equal(stateDependentResolved.actionBar[0]?.enabled, true, 'the recomputed button stays enabled');
assert.equal(
  stateDependentResolved.actionBar[0]?.reasonCode, '',
  'a state-derived status reason must not leak onto a recomputed visible button',
);

assert.throws(
  () => presentStateDependentNativeHeader({}), { name: 'ContractGapError' },
  'an unresolvable declared dependency must expose the contract defect',
);

assert.deepEqual(
  presentStateDependentNativeHeader({ project_id: 12 }, {}, { reasonCode: 'ACTION_NOT_ALLOWED' })
    .actionBar.map((action) => action.key), [],
  'an authority reason must keep blocking even when the declared modifier resolves visible',
);

assert.deepEqual(
  presentStateDependentNativeHeader({ project_id: 12 }, { entitlementEvaluated: false })
    .actionBar.map((action) => action.key), [],
  'a state-derived status must not substitute for missing entitlement authority',
);

console.log('[canonical_form_presenter] state-derived action visibility cases PASS count=5');

// ---------------------------------------------------------------------------
// A declared field-to-field comparison (`field_compare.value_field`) is part of
// the modifier vocabulary the producer publishes and registers as a runtime
// dependency.  The renderer, the container layout and the executable-adapter
// list must resolve it from one authoritative value union, so a state-hidden
// layout button neither renders nor loses the adapter it needs once the
// declared state reveals it again.
// ---------------------------------------------------------------------------
const STAGE_GAP_BACKEND_IDENTITY = 'native_button:action:556:/form[1]/sheet[1]/div[1]/div[2]/div[1]/div[2]/button[1]:1';

function stageGapLayoutButtonSnapshot(mainDataPatch: Record<string, unknown>) {
  const candidate = snapshot();
  // The minimal base rule is completed to the shape a published contract
  // always carries, so the adapter-coverage gate runs against a representative
  // model instead of an artifact of the fixture.
  candidate.actionContract.actionRuleList[0] = {
    ...candidate.actionContract.actionRuleList[0],
    actionId: 'action.action_submit',
    button: { name: 'action_submit', type: 'object' },
  };
  candidate.layoutContract.containerTree[0].children.push({
    containerId: 'button.stage_gap',
    containerType: 'button',
    type: 'button',
    title: '',
    span: 24,
    action: { backendIdentity: STAGE_GAP_BACKEND_IDENTITY },
    children: [],
    widgetList: [],
  });
  candidate.actionContract.actionRuleList.push({
    actionId: 'action.id.556.2',
    actionKey: 'id.556.2',
    label: '去补齐资料',
    intent: 'execute_button',
    triggerType: 'click',
    sourceWidgetId: 'id.556.native.0.children.0.children.1.children.0.children.1.children.0',
    targetIds: [],
    dispatchMode: 'server',
    targetScope: 'page',
    refreshMode: 'partial',
    sourceChannel: 'native_form_layout_button',
    presentationAuthority: 'native_contract',
    button: { name: '556', type: 'action' },
    target: { action_ref: '556', view_type: 'tree' },
    nativeIdentity: nativeButtonIdentity(
      '556',
      '/form[1]/sheet[1]/div[1]/div[2]/div[1]/div[2]/button[1]',
      1,
      '8',
    ),
    presentation: { tier: 'overflow' },
    visibleProfiles: ['create', 'edit', 'readonly'],
    visible: {
      attrs: {
        invisible: {
          kind: 'any',
          exprs: [
            { kind: 'field_compare', field: 'lifecycle_state', operator: '!=', value: 'draft' },
            {
              kind: 'field_compare', field: 'sc_stage_required_done',
              operator: '==', value_field: 'sc_stage_required_total',
            },
          ],
        },
      },
    },
    entitlementEvaluated: true,
    allowed: true,
    enabled: true,
    disabled: false,
    backendIdentity: STAGE_GAP_BACKEND_IDENTITY,
  });
  candidate.statusContract.buttonStatus.push({
    btnId: 'btn.id.556.2',
    backendIdentity: STAGE_GAP_BACKEND_IDENTITY,
    visible: false,
    disabled: false,
    reasonCode: 'ACTION_NOT_VISIBLE_IN_STATE',
  });
  // A published contract binds every button status to its declared identity.
  candidate.statusContract.buttonStatus[0] = {
    ...candidate.statusContract.buttonStatus[0],
    backendIdentity: 'button:object:action_submit',
  };
  candidate.dataContract.mainData = {
    ...candidate.dataContract.mainData,
    lifecycle_state: 'draft',
    sc_stage_required_done: 2,
    sc_stage_required_total: 3,
    ...mainDataPatch,
  };
  return candidate;
}

function stageGapModel(mainDataPatch: Record<string, unknown>, liveValues: Record<string, unknown>) {
  const store = createContractV2Store(decodeContractV2Snapshot(stageGapLayoutButtonSnapshot(mainDataPatch)));
  const model = presentContractV2Form(store, 'edit', liveValues, { recordPersisted: true });
  return { store, model };
}

function stageGapAdapters(store: ReturnType<typeof createContractV2Store>, values: Record<string, unknown>) {
  // The unfiltered list is what the renderer's adapter-coverage gate consumes.
  return buildContractFormActions({
    model: 'x.document',
    recordId: 7,
    renderProfile: 'edit',
    sceneReadyActions: [],
    v2ButtonStatus: collectContractV2ButtonStatusById(store),
    v2ActionRuleList: resolveContractV2ActionRules(store) as unknown as Array<Record<string, unknown>>,
    values,
  });
}

function stageGapAdapterCount(store: ReturnType<typeof createContractV2Store>, values: Record<string, unknown>) {
  return stageGapAdapters(store, values)
    .filter((entry) => entry.backendIdentity === STAGE_GAP_BACKEND_IDENTITY).length;
}

// Live form values carry only the rendered form fields; the declared
// dependency fields live in the contract's mainData snapshot.
const stageGapLiveValues = { name: 'D-001' };

// Negative control first: while the requirement counters stay open the declared
// comparison resolves visible, so the button renders and the adapter exists.
const stageGapOpen = stageGapModel({}, stageGapLiveValues);
const stageGapOpenActions = collectCanonicalFormActions(stageGapOpen.model)
  .filter((action) => action.actionRef.actionId === 'action.id.556.2');
assert.equal(
  stageGapOpenActions.length, 1,
  'a declared field-to-field comparison that stays open must still render its button',
);
assert.deepEqual(
  [stageGapOpenActions[0].visible, stageGapOpenActions[0].enabled], [true, true],
  'the open state must present a visible, executable layout button',
);

// The adapter list resolves the declaration from the same union the renderer
// uses, so the rendered visible set stays exactly covered.
const stageGapSharedValues = resolveContractV2ModifierValues(stageGapOpen.store, stageGapLiveValues);
assert.equal(
  stageGapSharedValues.sc_stage_required_total, 3,
  'the shared modifier value union must include the declared dependency closure',
);
const stageGapSharedAdapters = stageGapAdapters(stageGapOpen.store, stageGapSharedValues);
assert.equal(
  stageGapSharedAdapters.filter((entry) => entry.backendIdentity === STAGE_GAP_BACKEND_IDENTITY).length, 1,
  'the shared value union must keep the adapter for a declaration that is visible in state',
);
assert.equal(
  validateCanonicalFormActionExecutors(
    collectCanonicalFormActions(stageGapOpen.model), stageGapSharedAdapters,
  ), null,
  'a state-visible declared action must never be reported as adapter-missing',
);

// Live form values alone do not carry that closure: resolving the declaration
// against them drops the adapter while the renderer still shows the button,
// which is exactly the drift the shared union removes.
assert.equal(
  stageGapAdapterCount(stageGapOpen.store, stageGapLiveValues), 0,
  'live form values alone cannot resolve the contract modifier dependency closure',
);

// Closed state: the counters are complete, so the declared comparison must hide
// the button and a hidden action requires no execution adapter.
const stageGapClosed = stageGapModel({ sc_stage_required_done: 3 }, stageGapLiveValues);
const stageGapClosedActions = collectCanonicalFormActions(stageGapClosed.model)
  .filter((action) => action.actionRef.actionId === 'action.id.556.2');
assert.deepEqual(
  stageGapClosedActions, [],
  'a completed requirement comparison (field-to-field) must hide the layout button',
);
assert.equal(
  validateCanonicalFormActionExecutors(
    collectCanonicalFormActions(stageGapClosed.model),
    stageGapAdapters(stageGapClosed.store, resolveContractV2ModifierValues(stageGapClosed.store, stageGapLiveValues)),
  ),
  null,
  'a state-hidden declared action must not be reported as adapter-missing',
);

// The declared value domain is answered by one rule for every consumer: a live
// entry the form owns but that carries no value must not shadow the contract
// snapshot the declaration depends on, and the native layout resolver must
// answer exactly like the presenter's shared union.
const stageGapUndefinedLive = { ...stageGapLiveValues, sc_stage_required_done: undefined };
const stageGapUnionWithUndefinedLive = resolveContractV2ModifierValues(
  stageGapOpen.store, stageGapUndefinedLive,
);
assert.equal(
  stageGapUnionWithUndefinedLive.sc_stage_required_done, 2,
  'an owned-but-undefined live entry cannot shadow the contract snapshot a declaration depends on',
);
assert.equal(
  resolveDeclaredModifierFieldValue(
    resolveContractV2MainData(stageGapOpen.store), stageGapUndefinedLive, 'sc_stage_required_done',
  ), 2,
  'the native layout resolver must apply the same value-domain rule as the contract presenter',
);

console.log('[canonical_form_presenter] declared field-to-field action visibility cases PASS count=7');

// A state-revealed primary must not become a second effective primary: the
// contract's fetch-time primary resolution stays dominant (the workspace case
// ships a save action alongside a state-dependent business primary).
const stateDerivedPrimarySnapshot = stateDependentNativeHeaderSnapshot();
const stateDerivedSaveBase = { ...stateDerivedPrimarySnapshot.actionContract.actionRuleList[0] };
delete stateDerivedSaveBase.nativeIdentity;
stateDerivedPrimarySnapshot.actionContract.actionRuleList.push({
  ...stateDerivedSaveBase,
  actionId: 'form.save',
  actionKey: 'form.save',
  label: '保存草稿',
  backendIdentity: 'contract_action:form.save',
  sourceChannel: 'platform_form_action',
  sourceWidgetId: 'page.root',
  triggerType: 'submit',
  targetScope: 'page',
  button: {},
  visible: {},
  presentation: { tier: 'primary' },
  entitlementEvaluated: true,
  allowed: true,
  enabled: true,
  disabled: false,
});
stateDerivedPrimarySnapshot.statusContract.buttonStatus.push({
  btnId: 'form.save',
  visible: true,
  disabled: false,
});
const stateDerivedPrimaryModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(stateDerivedPrimarySnapshot)),
  'create',
  { project_id: 12 },
);
assert.deepEqual(
  stateDerivedPrimaryModel.actionBar.map((action) => `${action.key}:${action.tier}:${action.visible}`),
  ['action_project_borrow_company:secondary:true', 'form.save:primary:true'],
  'a state-revealed action must stay a secondary entry while the contract primary remains single',
);
assert.deepEqual(
  presentStateDependentNativeHeader({ project_id: 12 }).actionBar.map((action) => action.tier),
  ['primary'],
  'a state-revealed action keeps its declared tier when it is the only visible primary',
);
console.log('[canonical_form_presenter] state-derived primary resolution cases PASS count=2');

// ---------------------------------------------------------------------------
// A declared record action must not be presented as executable before its record
// exists.  The renderer keeps the declaration visible, disables it and names the
// persistence precondition; once the record is persisted the same declaration
// becomes executable.  The executable adapter must agree item-for-item with the
// rendered set, otherwise the form renders a button no adapter can execute
// (the CANONICAL_FORM_ACTION_EXECUTION_ADAPTER_MISSING regression).
// ---------------------------------------------------------------------------
const unpersistedRecordModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(stateDependentNativeHeaderSnapshot())),
  'create',
  { project_id: 12 },
  { recordPersisted: false },
);
assert.deepEqual(
  unpersistedRecordModel.actionBar.filter((entry) => entry.visible).map((entry) => entry.key),
  ['action_project_borrow_company'],
  'an unpersisted record keeps a declared record action visible',
);
assert.equal(unpersistedRecordModel.actionBar[0]?.enabled, false, 'an unpersisted record action is not executable yet');
assert.equal(
  unpersistedRecordModel.actionBar[0]?.reasonCode, 'ACTION_REQUIRES_SAVED_RECORD',
  'the unpersisted gate must name the persistence precondition, not a workflow denial',
);

const wizardFooterSnapshot = stateDependentNativeHeaderSnapshot();
wizardFooterSnapshot.runtimeContract.interactionMode = 'wizard';
wizardFooterSnapshot.actionContract.actionRuleList[0] = {
  ...wizardFooterSnapshot.actionContract.actionRuleList[0],
  presentation: { tier: 'primary', region: 'footer' },
};
const wizardFooterModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(wizardFooterSnapshot)),
  'create',
  { project_id: 12 },
  { recordPersisted: false },
);
assert.deepEqual(
  wizardFooterModel.actionBar.map((entry) => entry.key),
  ['action_project_borrow_company'],
  'a wizard footer primary action remains present before its transient record exists',
);
assert.equal(
  wizardFooterModel.actionBar[0]?.enabled,
  true,
  'a wizard footer primary action is executable through the declared save-before-execute path',
);
assert.equal(
  wizardFooterModel.actionBar[0]?.reasonCode,
  '',
  'the normal create-form persistence gate must not disable the wizard footer action',
);

const persistedRecordModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(stateDependentNativeHeaderSnapshot())),
  'create',
  { project_id: 12 },
  { recordPersisted: true },
);
assert.equal(
  persistedRecordModel.actionBar[0]?.enabled, true,
  'a persisted record makes the declared action executable again',
);

{
  const store = createContractV2Store(decodeContractV2Snapshot(stateDependentNativeHeaderSnapshot()));
  const values = { project_id: 12 };
  const model = presentContractV2Form(store, 'create', values, { recordPersisted: false });
  const adapters = buildContractFormActions({
    contract: null,
    model: 'sc.current.account.workspace',
    recordId: 0,
    renderProfile: 'create',
    sceneReadyActions: [],
    v2ButtonStatus: collectContractV2ButtonStatusById(store),
    v2ActionRuleList: resolveContractV2ActionRules(store) as unknown as Array<Record<string, unknown>>,
    policyContext: {} as never,
    values,
  }).filter((entry) => entry.level === 'header');
  assert.deepEqual(
    adapters.map((entry) => entry.key).sort(),
    model.actionBar.filter((entry) => entry.visible).map((entry) => entry.key).sort(),
    'the executable adapter set must cover exactly the rendered visible set',
  );
  assert.equal(adapters[0]?.enabled, false);
  assert.equal(adapters[0]?.requiresSavedRecord, true);
}
console.log('[canonical_form_presenter] record-persistence action gating cases PASS count=4');

const recordlessNavigationSnapshot = stateDependentNativeHeaderSnapshot();
recordlessNavigationSnapshot.actionContract.actionRuleList[0] = {
  ...recordlessNavigationSnapshot.actionContract.actionRuleList[0],
  backendIdentity: 'native_button:action:965:/form[1]/sheet[1]/group[1]/button[1]:1',
  executionScope: 'navigation',
  button: { name: '965', type: 'action' },
  target: {
    action_id: 965,
    action_ref: '965',
    model: 'res.company',
    view_type: 'tree',
    entry_target: { type: 'scene', scene_key: 'enterprise.company' },
  },
};
recordlessNavigationSnapshot.statusContract.buttonStatus[0] = {
  ...recordlessNavigationSnapshot.statusContract.buttonStatus[0],
  backendIdentity: 'native_button:action:965:/form[1]/sheet[1]/group[1]/button[1]:1',
};
const recordlessNavigationModel = presentContractV2Form(
  createContractV2Store(decodeContractV2Snapshot(recordlessNavigationSnapshot)),
  'create',
  { project_id: 12 },
  { recordPersisted: false },
);
assert.equal(
  recordlessNavigationModel.actionBar[0]?.enabled,
  true,
  'a native type=action navigation button does not require a source record',
);
assert.notEqual(
  recordlessNavigationModel.actionBar[0]?.reasonCode,
  'ACTION_REQUIRES_SAVED_RECORD',
  'record persistence is the wrong precondition for a navigation action',
);

for (const [value, expected] of [[[7, 'A'], true], [8, false], [false, false]] as const) {
  const candidate = snapshot();
  candidate.dataContract.dataMeta.nativeModifierFieldTypes = { partner_id: 'many2one' };
  candidate.dataContract.mainData.partner_id = [7, 'Snapshot'];
  candidate.dataContract.mainData['$native.fieldTypes'] = { partner_id: 'char' };
  candidate.layoutContract.containerTree[0].children[0].readonly = {
    kind: 'field_compare', semantics: 'python', field: 'partner_id', operator: '==', value: 7,
  };
  const store = createContractV2Store(decodeContractV2Snapshot(candidate));
  const live = { partner_id: value, '$native.fieldTypes': { partner_id: 'char' } };
  const values = resolveContractV2ModifierValues(store, live);
  assert.deepEqual(values['$native.fieldTypes'], { partner_id: 'many2one' });
  assert.deepEqual(resolveDeclaredModifierFieldValue(values, live, '$native.fieldTypes'), { partner_id: 'many2one' });
  const fields = presentContractV2Form(store, 'edit', live).zones.primary[0].children.flatMap(node => node.fields);
  assert.equal(fields.find(field => field.fieldCode === 'name')?.readonly, expected);
}
console.log('[canonical_form_presenter] authoritative native relation types PASS');

const { useOne2manyRuntime } = await import('../src/pages/contractForm/useOne2manyRuntime');
const liveCollectionSnapshot = snapshot();
liveCollectionSnapshot.dataContract.mainData.line_ids = [42];
liveCollectionSnapshot.dataContract.dataMeta.nativeModifierFieldTypes = { line_ids: 'one2many' };
const collectionCondition = { kind: 'field_truthy', field: 'line_ids' };
liveCollectionSnapshot.layoutContract.containerTree[0].children[0].readonly = collectionCondition;
liveCollectionSnapshot.actionContract.actionRuleList[0]!.modifiers = { invisible: collectionCondition };
const liveCollectionStore = createContractV2Store(decodeContractV2Snapshot(liveCollectionSnapshot));
const collectionDraft = { name: 'Unchanged draft', line_ids: [[0, 0, { name: 'New' }]] };
const liveRows = useOne2manyRuntime({ model: () => 'x.document', recordId: () => 7,
  originalValues: () => ({ line_ids: [42] }), parentValues: () => resolveContractV2ModifierValues(liveCollectionStore, collectionDraft),
  onchangeLinePatches: () => [], resolveColumns: () => [{ name: 'name', label: 'Name', ttype: 'char' }],
  resolvePrimaryColumn: () => 'name', resolveRelationOptions: () => [], markFieldChanged: () => {},
});
const presentLiveRows = () => presentContractV2Form(liveCollectionStore, 'edit', collectionDraft, {
  recordPersisted: true,
  resolvedModifierValues: liveRows.projectModifierValues(resolveContractV2ModifierValues(liveCollectionStore, collectionDraft)),
});
liveRows.initRows('line_ids', [42]);
assert.equal(presentLiveRows().actionBar.length, 0);
assert.equal(presentLiveRows().zones.primary[0].children[0].fields.find(field => field.fieldCode === 'name')?.readonly, true);
liveRows.removeRow('line_ids', 'o2m_id_42');
assert.equal(presentLiveRows().actionBar.length, 1);
assert.equal(presentLiveRows().zones.primary[0].children[0].fields.find(field => field.fieldCode === 'name')?.readonly, false);
await liveRows.addRow('line_ids');
assert.equal(presentLiveRows().actionBar.length, 1, 'new rows do not invent persisted IDs');
liveRows.restoreRow('line_ids', 'o2m_id_42');
assert.equal(presentLiveRows().actionBar.length, 0);
assert.deepEqual(collectionDraft.line_ids, [[0, 0, { name: 'New' }]], 'evaluation never overwrites raw draft commands');
assert.equal(presentLiveRows().zones.primary[0].children[0].fields.find(field => field.fieldCode === 'name')?.value, 'Unchanged draft');
assert.equal((liveRows.buildCommandValue('line_ids', 'write') as unknown[][]).some(command => command[0] === 0), true);
liveRows.clearRows();
assert.throws(presentLiveRows, { name: 'ContractGapError' }, 'cleared ownership cannot reuse stale collection IDs');
console.log('root canonical fields/actions share live collection projection: passed');

const createRelationSnapshot = snapshot();
const createSource = [[0, 0, { name: 'Default child' }]];
createRelationSnapshot.dataContract.mainData.line_ids = createSource;
createRelationSnapshot.dataContract.dataMeta.nativeModifierFieldTypes = { line_ids: 'one2many' };
createRelationSnapshot.dataContract.dataMeta.nativeModifierRelationSnapshots = {
  line_ids: { sourceValue: createSource, persistedIds: [] },
};
createRelationSnapshot.layoutContract.containerTree[0].children[0].readonly = { kind: 'field_truthy', field: 'line_ids' };
const createRelationStore = createContractV2Store(decodeContractV2Snapshot(createRelationSnapshot));
const createBound = presentContractV2Form(createRelationStore, 'edit');
assert.equal(createBound.zones.primary[0].children[0].fields.find(field => field.fieldCode === 'name')?.readonly, false);
assert.throws(() => presentContractV2Form(createRelationStore, 'edit', { line_ids: [[0, 0, { name: 'Changed' }]],
  '$native.relationSnapshots': { line_ids: { sourceValue: [[0, 0, { name: 'Changed' }]], persistedIds: [] } },
}), { name: 'ContractGapError' }, 'changed commands cannot reuse or forge server snapshot identity');
assert.deepEqual(createRelationStore.snapshot.dataContract.mainData.line_ids, createSource);
console.log('native create relation snapshot binding: passed');

const nestedWidgetSnapshot: ContractV2Snapshot = structuredClone(snapshot());
nestedWidgetSnapshot.pageInfo.contractVersion = '2.7.0';
const nestedContainer = nestedWidgetSnapshot.layoutContract.containerTree[0];
const sourceAuthority = {
  kind: 'ir.ui.view' as const,
  projectionOnly: true as const,
  noBusinessFactAuthority: true as const,
};
const containerLocator = '//form/sheet/group[1]';
const containerIdentity = {
  schemaVersion: '1.0.0' as const,
  model: nestedWidgetSnapshot.pageInfo.model,
  viewType: 'form',
  viewId: 801,
  viewXmlId: 'demo.nested_widget_form',
  viewContentHash: 'a'.repeat(64),
  viewStructureKey: `struct.v1.${'b'.repeat(24)}`,
  crossEnvironmentStable: true,
  kind: 'container' as const,
  name: nestedContainer.containerId,
  nativeLocator: containerLocator,
  occurrenceIndex: 1,
  sourcePosition: 0,
  occurrenceKey: `occ.v1.${'c'.repeat(24)}`,
  authoritative: true,
  sourceAuthority,
};
nestedContainer.nativeLocator = containerLocator;
nestedContainer.occurrenceIndex = 1;
nestedContainer.nativeIdentity = containerIdentity;
const widgetLocator = '//form/sheet/group[1]/field[@name="name"]';
const fieldIdentity = {
  ...containerIdentity,
  kind: 'field' as const,
  name: 'name',
  nativeLocator: widgetLocator,
  occurrenceKey: `occ.v1.${'d'.repeat(24)}`,
};
const nestedWidget = {
  widgetId: 'field.name.direct',
  widgetType: 'input',
  fieldCode: 'name',
  label: 'Name',
  span: 12,
  semanticType: 'text',
  capabilities: [],
  componentConfig: { fieldType: 'char' },
  ownerContainerId: nestedContainer.containerId,
  nativeLocator: widgetLocator,
  occurrenceIndex: 1,
  nativeIdentity: fieldIdentity,
};
nestedContainer.widgetList = [nestedWidget];
nestedWidget.nativeLocator = widgetLocator;
nestedWidget.occurrenceIndex = 1;
nestedWidget.nativeIdentity = fieldIdentity;
assert.doesNotThrow(
  () => decodeContractV2Snapshot(nestedWidgetSnapshot),
  'a direct field widget under a container may carry its own field occurrence identity',
);

const fieldOwnerSnapshot: ContractV2Snapshot = structuredClone(snapshot());
fieldOwnerSnapshot.pageInfo.contractVersion = '2.7.0';
const fieldOwnerNode = fieldOwnerSnapshot.layoutContract.containerTree[0].children[0];
fieldOwnerNode.nativeLocator = widgetLocator;
fieldOwnerNode.occurrenceIndex = 1;
fieldOwnerNode.nativeIdentity = fieldIdentity;
fieldOwnerNode.widgetList[0].nativeLocator = widgetLocator;
fieldOwnerNode.widgetList[0].occurrenceIndex = 1;
fieldOwnerNode.widgetList[0].nativeIdentity = {
  ...fieldIdentity,
  occurrenceKey: `occ.v1.${'e'.repeat(24)}`,
};
assert.throws(
  () => decodeContractV2Snapshot(fieldOwnerSnapshot),
  /must match the owning field occurrence/,
  'a field-owned widget still has to match its owning field occurrence',
);
console.log('nested container and owning field widget identity separation: passed');

// A fresh api.data read can supply a relation absent from the page snapshot.
const hydratedRelation = canonicalFieldToFormSection({
  ...relationField, value: { id: 852, displayName: '', model: 'project.project' },
}, {
  relationKeyword: () => 'uncommitted search',
  relationOptionsForField: () => [],
  selectedRelationOptions: () => [{ id: 999, label: 'Wrong record' }, { id: 852, label: 'Readback Project' }],
  relationCreateMode: () => 'none',
  relationInlineCreate: () => ({ enabled: false, createOnNoMatch: false, nameField: '' }),
  relationCreateLabel: () => '', relationInlineCreateLabel: () => '',
  canOpenRelationRecord: () => false, relationOpenLabel: () => '', relationSearchLabel: () => '',
});
assert.equal(presentDeclaredBusinessValue({
  field: { name: 'project_id', type: 'many2one' }, value: hydratedRelation.relationValue,
}).text, 'Readback Project');
assert.equal(hydratedRelation.inputValue, 852);
console.log('[canonical_form_presenter_test] PASS hydrated relation label cases=1');
