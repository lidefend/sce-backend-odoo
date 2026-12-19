import assert from 'node:assert/strict';
import test from 'node:test';
import { decodeContractV2FieldDescriptor } from '../src/app/contracts/v2/fieldDescriptor';
import { decodeContractCarrierCapabilities } from '../src/app/contracts/v2/carrierCapabilities';
import { presentDeclaredBusinessValue } from '../src/app/presentation/businessValuePresentation';
import {
  consumerErrorDefect,
  contractDefectFromError,
  contractGapError,
} from '../src/app/contract/contractGap';
import { buildStatusError } from '../src/composables/useStatus';
import {
  PageOrchestrationDecodeError,
  decodePageOrchestrationContract,
  overlayPageBlockDataRows,
  resolvePageBlockData,
  resolvePageBlockCurrencyLabel,
} from '../src/app/pageOrchestration';

test('descriptor decoding and page block data preserve declared semantics', () => {
const polymorphicDescriptor = {
  schemaVersion: '1.0.0', fieldCode: 'source_id', label: 'Source',
  fieldType: 'many2one_reference', widgetType: 'many2one', semanticType: 'reference',
  referenceModelField: 'source_model',
};
const polymorphic = decodeContractV2FieldDescriptor(polymorphicDescriptor).descriptor;
assert.equal(polymorphic.referenceModelField, 'source_model');
assert.equal(polymorphic.relation, undefined);
for (const invalid of [undefined, null, '', ' ', 4, 'source.model', 'source_id']) {
  assert.throws(() => decodeContractV2FieldDescriptor({ ...polymorphicDescriptor, referenceModelField: invalid }), /FIELD_DESCRIPTOR/);
}
const selfIdentifyingReference = { ...polymorphicDescriptor, referenceModelField: undefined };
assert.equal(decodeContractV2FieldDescriptor({ ...selfIdentifyingReference, fieldType: 'reference' }).descriptor.relation, undefined);
for (const fieldType of ['many2one', 'one2many', 'many2many']) {
  const fixed = { ...selfIdentifyingReference, fieldType, widgetType: fieldType,
    semanticType: fieldType === 'many2one' ? 'relation' : fieldType === 'one2many' ? 'detail_collection' : 'relation_collection' };
  assert.throws(() => decodeContractV2FieldDescriptor(fixed), /CONDITIONAL_REQUIRED/);
  assert.equal(decodeContractV2FieldDescriptor({ ...fixed, relation: 'res.partner' }).descriptor.relation, 'res.partner');
}
assert.throws(() => decodeContractV2FieldDescriptor({ ...polymorphicDescriptor, guessedModel: 'res.partner' }), /UNKNOWN_KEY/);

const readyMoney = {
  schemaVersion: '1.0.0',
  fieldCode: 'payment.pending_amount',
  label: '待付款金额',
  fieldType: 'monetary',
  widgetType: 'monetary',
  semanticType: 'money',
  digits: [16, 2],
  currencyField: 'currency_id',
};
const readyProperties = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'task_properties',
  label: '权益',
  fieldType: 'properties',
  widgetType: 'display',
  semanticType: 'readable_value',
}).descriptor;
assert.equal(readyProperties.fieldType, 'properties');
assert.equal(readyProperties.semanticType, 'readable_value');
assert.equal(presentDeclaredBusinessValue({
  field: { name: 'task_properties', type: 'properties' },
  value: [],
}).kind, 'empty');
const pageBlockSourceAuthority = {
  kind: 'page_block_data_producer',
  authorities: ['odoo_model_fields', 'page_orchestration', 'semantic_registry'],
  projectionOnly: true,
  noFrontendDefaults: true,
  carrier: 'page-block-data.v1',
  schemaVersion: '1.0.0',
};

const ready = decodeContractV2FieldDescriptor(readyMoney);
assert.deepEqual(ready.registryResolution.widget, {
  widgetType: 'monetary',
  widgetStatus: 'ready',
  fallbackReasonCode: null,
});

assert.equal('widgetStatus' in ready.descriptor, false);
assert.equal('fallbackReasonCode' in ready.descriptor, false);

const paymentDetailCollection = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'outflow_line_ids',
  label: '付款申请明细',
  fieldType: 'one2many',
  widgetType: 'one2many',
  semanticType: 'payment_settlement_detail_collection',
  relation: 'payment.request.line',
  relationField: 'request_id',
});
assert.equal(
  paymentDetailCollection.descriptor.componentKey,
  'sc.payment.settlement_detail_collection',
);
const paymentDetailWire = { ...paymentDetailCollection.descriptor };
delete paymentDetailWire.componentKey;
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...paymentDetailCollection.descriptor,
    componentKey: 'sc.relation.table',
  }),
  /FIELD_DESCRIPTOR_UNKNOWN_KEY/,
  'backend component identity is not a Contract V2.7 descriptor field',
);

const fallback = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'project.is_favorite',
  label: '收藏',
  fieldType: 'boolean',
  widgetType: 'boolean_toggle',
  semanticType: 'boolean',
});

const nativeDateRange = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'date_start',
  label: '项目周期',
  fieldType: 'date',
  widgetType: 'daterange',
  semanticType: 'date',
  widgetOptions: { end_date_field: 'date', always_range: '1' },
  temporal: { kind: 'date', timezoneAuthority: 'not_applicable' },
});
assert.equal(nativeDateRange.descriptor.widgetType, 'daterange');
assert.deepEqual(nativeDateRange.descriptor.widgetOptions, {
  end_date_field: 'date',
  always_range: '1',
});
assert.equal(nativeDateRange.descriptor.semanticType, 'date');
assert.equal(nativeDateRange.descriptor.componentKey, 'sc.input.date');
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...nativeDateRange.descriptor,
    semanticType: 'readable_value',
  }),
  /FIELD_DESCRIPTOR_CONDITIONAL_REQUIRED/,
  'a date field cannot be downgraded to a generic readable value',
);

const carrierCapabilities = decodeContractCarrierCapabilities({
  negotiationVersion: '1.0.0',
  status: 'current',
  clientType: 'web_pc',
  compatibilityMode: 'page_block_data_v1',
  acceptedContractVersions: ['2.7.x'],
  clientContractCapabilities: ['page_block_data.v1'],
  contractVersion: '2.7.0',
  pageOrchestrationVersion: '2.1.0',
  carriers: {
    'page_block_data.v1': { schemaVersion: '1.0.0', enabled: true },
    'attachment_fact.v1': { schemaVersion: '1.0.0', enabled: false },
    'page_block_action.v1': { schemaVersion: '1.0.0', enabled: false },
  },
});
assert.equal(carrierCapabilities.carriers['page_block_data.v1'].enabled, true);
assert.equal(carrierCapabilities.carriers['attachment_fact.v1'].enabled, false);
assert.equal(carrierCapabilities.carriers['page_block_action.v1'].enabled, false);
assert.throws(
  () => decodeContractCarrierCapabilities({
    ...carrierCapabilities,
    carriers: {
      ...carrierCapabilities.carriers,
      'mystery_carrier.v1': { schemaVersion: '1.0.0', enabled: true },
    },
  }),
  /CONTRACT_CARRIER_CAPABILITIES_INVALID/,
);
assert.throws(
  () => decodeContractCarrierCapabilities({
    ...carrierCapabilities,
    carriers: {
      ...carrierCapabilities.carriers,
      'attachment_fact.v1': { schemaVersion: '1.0.0', enabled: true },
    },
  }),
  /CONTRACT_CARRIER_CAPABILITIES_INVALID:combination/,
);
assert.throws(
  () => decodeContractCarrierCapabilities({
    ...carrierCapabilities,
    negotiationVersion: '2.0.0',
  }),
  /CONTRACT_CARRIER_CAPABILITIES_INVALID:negotiationVersion/,
);
assert.throws(
  () => decodeContractCarrierCapabilities({
    ...carrierCapabilities,
    carriers: {
      ...carrierCapabilities.carriers,
      'page_block_data.v1': {
        schemaVersion: '1.0.0',
        enabled: true,
        unexpected: true,
      },
    },
  }),
  /CONTRACT_CARRIER_CAPABILITIES_INVALID:page_block_data\.v1\.unexpected/,
);
const missingClientType = { ...carrierCapabilities } as Record<string, unknown>;
delete missingClientType.clientType;
assert.throws(
  () => decodeContractCarrierCapabilities(missingClientType),
  /CONTRACT_CARRIER_CAPABILITIES_INVALID:clientType/,
);
assert.deepEqual(fallback.registryResolution.widget, {
  widgetType: 'boolean_toggle',
  widgetStatus: 'fallback',
  fallbackReasonCode: 'NATIVE_WIDGET_GENERIC_VISUAL_FALLBACK',
});

const activityCollection = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'activity_ids',
  label: '活动',
  fieldType: 'one2many',
  widgetType: 'list_activity',
  semanticType: 'activity_collection',
  relation: 'mail.activity',
  relationField: 'res_id',
  relationEntry: {
    model: 'mail.activity',
    can_create: true,
    can_open: false,
    page_size: 20,
  },
});
assert.deepEqual(activityCollection.registryResolution.widget, {
  widgetType: 'list_activity',
  widgetStatus: 'fallback',
  fallbackReasonCode: 'NATIVE_WIDGET_PLATFORM_COMPONENT_SUBSTITUTION',
});
assert.equal(activityCollection.descriptor.componentKey, 'sc.relation.activity');
assert.equal(activityCollection.descriptor.relationEntry?.page_size, 20);

const accountTypeChoice = decodeContractV2FieldDescriptor({
  schemaVersion: '1.0.0',
  fieldCode: 'account_type',
  label: '类型',
  fieldType: 'selection',
  widgetType: 'account_type_selection',
  semanticType: 'choice',
  selection: [['asset_cash', '银行和现金']],
});
assert.deepEqual(accountTypeChoice.registryResolution.widget, {
  widgetType: 'account_type_selection',
  widgetStatus: 'fallback',
  fallbackReasonCode: 'NATIVE_WIDGET_PLATFORM_COMPONENT_SUBSTITUTION',
});
assert.equal(accountTypeChoice.descriptor.componentKey, 'sc.select.remote');

const declaredGap = buildStatusError(contractGapError({
  kind: 'contract_defect',
  failureClass: 'contract_missing',
  missing: 'layoutContract.field.attachment_ids.fieldDescriptor.attachmentRole',
  requiredDeclarationLayer: 'P0:smart_core:unified_page_contract_v2_assembler',
}, 'missing attachment role'), 'fallback');
assert.equal(declaredGap.contractDefect?.failureClass, 'contract_missing');
assert.equal(declaredGap.contractDefect?.requiredDeclarationLayer, 'P0:smart_core:unified_page_contract_v2_assembler');

const decodeError = new Error('invalid contract v2 snapshot');
decodeError.name = 'ContractV2DecodeError';
(decodeError as Error & { issues: Array<{ path: string; message: string }> }).issues = [{
  path: 'layoutContract.field.activity_ids.fieldDescriptor.widgetType',
  message: 'Widget is not declared by native_widgets',
}];
const decodeMismatch = buildStatusError(decodeError, 'fallback');
assert.equal(decodeMismatch.contractDefect?.failureClass, 'contract_mismatch');
assert.equal(decodeMismatch.contractDefect?.requiredDeclarationLayer,
  'P0:smart_core/frontend:contract_v2_schema');
assert.match(decodeMismatch.contractDefect?.missing || '', /activity_ids/);
assert.deepEqual(contractDefectFromError(decodeError), decodeMismatch.contractDefect);
assert.equal(contractDefectFromError(new Error('ordinary request failure')), null);
const consumerDefect = consumerErrorDefect(new TypeError("Cannot read properties of undefined (reading 'parentNode')"), {
  stage: 'beforeUnmount hook',
  consumer: 'ContractFormPage',
  componentTrace: ['ScDialog', 'anonymous'],
});
assert.equal(consumerDefect.failureClass, 'consumer_error');
assert.equal(consumerDefect.requiredDeclarationLayer, 'P0:frontend:ContractFormPage consumer');
assert.equal(consumerDefect.consumerContext?.errorName, 'TypeError');
assert.equal(consumerDefect.consumerContext?.stage, 'beforeUnmount hook');
assert.deepEqual(consumerDefect.consumerContext?.componentTrace, ['ScDialog', 'anonymous']);
assert.match(consumerDefect.missing, /^beforeUnmount hook: Cannot read properties/);

const contextualRelation = decodeContractV2FieldDescriptor({
  ...paymentDetailWire,
  context: { default_request_id: 7 },
});
assert.deepEqual(contextualRelation.descriptor.context, { default_request_id: 7 });
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...paymentDetailWire,
    context: { default_request_id: 7 },
    contextRaw: "{'default_request_id': request_id}",
  }),
  /FIELD_DESCRIPTOR_UNKNOWN_KEY/,
  'resolved field context is declared once; native raw evidence remains outside fieldDescriptor',
);

assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, widgetType: 'domain' }),
  /FIELD_DESCRIPTOR_WIDGET_UNSUPPORTED/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, widgetType: 'mystery' }),
  /FIELD_DESCRIPTOR_WIDGET_UNKNOWN/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...readyMoney,
    unit: { kind: 'percent', code: 'percent', label: '%', unexpected: true },
  }),
  /FIELD_DESCRIPTOR_UNKNOWN_KEY/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...readyMoney,
    temporal: { kind: 'datetime', timezoneAuthority: 'user', unexpected: true },
  }),
  /FIELD_DESCRIPTOR_UNKNOWN_KEY/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...readyMoney,
    formStructureRole: { role: 'summary', slot: 'identity', group: 'main', unexpected: true },
  }),
  /FIELD_DESCRIPTOR_UNKNOWN_KEY/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, required: 'yes' }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, relationEntry: [] }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, widgetOptions: [] }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, subview: [] }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, surfaceRole: 7 }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, technical: 'false' }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({ ...readyMoney, currencyField: 7 }),
  /FIELD_DESCRIPTOR_TYPE_INVALID/,
);
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...readyMoney,
    currencyField: readyMoney.fieldCode,
  }),
  /FIELD_DESCRIPTOR_CONDITIONAL_REQUIRED/,
);
const moneyWithoutObservedCurrencyPrecision = { ...readyMoney } as Record<string, unknown>;
delete moneyWithoutObservedCurrencyPrecision.digits;
assert.equal(
  decodeContractV2FieldDescriptor(moneyWithoutObservedCurrencyPrecision).descriptor.currencyField,
  readyMoney.currencyField,
  'a monetary field may declare its native currency binding before a current currency fact exists',
);

const many2oneRelation = {
  schemaVersion: '1.0.0',
  fieldCode: 'partner_id',
  label: 'Partner',
  fieldType: 'many2one',
  widgetType: 'many2one',
  semanticType: 'relation',
  relation: 'res.partner',
};
const declaredRelationActions = decodeContractV2FieldDescriptor({
  ...many2oneRelation,
  relationActiveActions: {
    create: false,
    write: {
      kind: 'all',
      exprs: [
        {
          kind: 'field_compare',
          semantics: 'python',
          field: 'state',
          operator: '==',
          value: 'draft',
        },
        {
          kind: 'not',
          expr: { kind: 'field_truthy', field: 'locked' },
        },
      ],
      raw: "state == 'draft' and not locked",
    },
  },
}).descriptor;
assert.deepEqual(declaredRelationActions.relationActiveActions, {
  create: false,
  write: {
    kind: 'all',
    exprs: [
      {
        kind: 'field_compare',
        semantics: 'python',
        field: 'state',
        operator: '==',
        value: 'draft',
      },
      {
        kind: 'not',
        expr: { kind: 'field_truthy', field: 'locked' },
      },
    ],
    raw: "state == 'draft' and not locked",
  },
}, 'strict decoding preserves static values and the complete grouped modifier AST');
assert.deepEqual(
  decodeContractV2FieldDescriptor({
    ...many2oneRelation,
    relationActiveActions: { create: true },
  }).descriptor.relationActiveActions,
  { create: true },
  'decoding does not invent a write declaration',
);
assert.deepEqual(
  decodeContractV2FieldDescriptor({
    ...many2oneRelation,
    relationActiveActions: { write: false },
  }).descriptor.relationActiveActions,
  { write: false },
  'decoding does not invent a create declaration',
);
assert.deepEqual(
  decodeContractV2FieldDescriptor({
    schemaVersion: '1.0.0',
    fieldCode: 'tag_ids',
    label: 'Tags',
    fieldType: 'many2many',
    widgetType: 'many2many_tags',
    semanticType: 'tag_collection',
    relation: 'res.partner.category',
    relationActiveActions: { create: true, write: false },
  }).descriptor.relationActiveActions,
  { create: true, write: false },
  'many2many_tags preserves both native relation action declarations',
);
assert.deepEqual(
  decodeContractV2FieldDescriptor({
    ...many2oneRelation,
    relationActiveActions: {
      create: {
        kind: 'unsupported',
        raw: 'context.get("can_create")',
        reason: 'unsupported_expression',
      },
    },
  }).descriptor.relationActiveActions,
  {
    create: {
      kind: 'unsupported',
      raw: 'context.get("can_create")',
      reason: 'unsupported_expression',
    },
  },
  'a structurally valid unsupported expression remains declared for fail-closed evaluation',
);
for (const invalid of [
  { create: 'yes' },
  { create: { kind: 'static', value: 'true' } },
  { create: { kind: 'all', exprs: [] } },
  { create: { kind: 'field_compare', field: 'state', operator: '==', value: 'draft', value_field: 'other' } },
  { create: { kind: 'field_compare', field: 'state', operator: 'mystery', value: 'draft' } },
  { create: { kind: 'unsupported', raw: '', reason: 'unsupported_expression' } },
  { create: { kind: 'unsupported', raw: 'x', reason: 'unknown' } },
  { create: { kind: 'mystery' } },
  { unexpected: true },
]) {
  assert.throws(
    () => decodeContractV2FieldDescriptor({
      ...many2oneRelation,
      relationActiveActions: invalid,
    }),
    /FIELD_DESCRIPTOR/,
    `invalid relation action AST must be rejected: ${JSON.stringify(invalid)}`,
  );
}
assert.throws(
  () => decodeContractV2FieldDescriptor({
    ...readyMoney,
    relationActiveActions: { create: true },
  }),
  /FIELD_DESCRIPTOR_SEMANTIC_MISMATCH/,
  'relation actions are not valid on a non-relational field',
);

const pageContractSource = {
  contract_version: '2.1.0',
  schema_version: '2.1.0',
  scene_key: 'workspace.home',
  page: { key: 'workspace.home', title: '角色首页' },
  zones: [{ key: 'main', blocks: [{ key: 'metrics', block_type: 'metric', data_source: 'ds_metrics' }] }],
  block_field_descriptors: {
    'metric.value': {
      schemaVersion: '1.0.0',
      fieldCode: 'payment.pending_amount',
      label: '待付款金额',
      fieldType: 'monetary',
      widgetType: 'monetary',
      semanticType: 'money',
      digits: [16, 2],
      currencyField: 'currency_id',
    },
    'metric.active': {
      schemaVersion: '1.0.0',
      fieldCode: 'project.active',
      label: '启用',
      fieldType: 'boolean',
      widgetType: 'boolean',
      semanticType: 'boolean',
    },
    'metric.note': {
      schemaVersion: '1.0.0',
      fieldCode: 'project.note',
      label: '说明',
      fieldType: 'char',
      widgetType: 'input',
      semanticType: 'text',
    },
    'metric.currency': {
      schemaVersion: '1.0.0',
      fieldCode: 'currency_id',
      label: '币种',
      fieldType: 'many2one',
      widgetType: 'many2one',
      semanticType: 'relation',
      relation: 'res.currency',
    },
  },
  block_data_contracts: {
    ds_metrics: {
      schemaVersion: '1.0.0',
      fieldRefs: {
        value: { kind: 'descriptor', descriptorId: 'metric.value', rawValuePath: 'value' },
        currency_id: { kind: 'descriptor', descriptorId: 'metric.currency', rawValuePath: 'currency_id' },
        active: { kind: 'descriptor', descriptorId: 'metric.active', rawValuePath: 'active' },
        note: { kind: 'descriptor', descriptorId: 'metric.note', rawValuePath: 'note' },
      },
      rows: [
        { rowKey: 'money', values: { value: 0, currency_id: 7, active: false, note: '' } },
        { rowKey: 'null', values: { value: null, currency_id: 7, active: null, note: null } },
        { rowKey: 'missing', values: {} },
      ],
      context: {
        currencies: { '7': { id: 7, code: 'CNY', symbol: '¥' } },
        timezone: 'Asia/Shanghai',
      },
      sourceAuthority: pageBlockSourceAuthority,
    },
  },
};
const pageContract = decodePageOrchestrationContract(pageContractSource);
const resolved = resolvePageBlockData(pageContract, 'ds_metrics');
assert.equal(resolved[0].values.value, 0);
assert.equal(resolved[0].values.active, false);
assert.equal(resolved[0].values.note, '');
assert.equal(resolved[0].fieldDescriptors.value.semanticType, 'money');
assert.equal(resolvePageBlockCurrencyLabel(resolved[0], 'currency_id'), 'CNY');
const moneyText = presentDeclaredBusinessValue({
  field: {
    name: resolved[0].fieldDescriptors.value.fieldCode,
    type: resolved[0].fieldDescriptors.value.fieldType,
    componentKey: resolved[0].fieldDescriptors.value.componentKey,
    widget: resolved[0].fieldDescriptors.value.widgetType,
    digits: [16, 2],
    currencyLabel: resolvePageBlockCurrencyLabel(resolved[0], 'currency_id'),
  },
  value: 1234.5,
}).text;
assert.match(moneyText, /1,234\.50/);
assert.equal(resolved[1].values.value, null);
assert.equal(resolved[1].values.active, null);
assert.equal(resolved[1].values.note, null);
assert.equal(resolved[2].values.value, undefined);
assert.equal('value' in resolved[2].values, false);
const overlaid = overlayPageBlockDataRows(
  [resolved[0], resolved[2]],
  [
    { key: 'money', value: 99 },
    { key: 'missing', value: 99 },
  ],
);
assert.equal(overlaid[0].value, 0);
assert.equal(overlaid[1].value, undefined);
const reordered = overlayPageBlockDataRows(
  [resolved[0], resolved[1]],
  [
    { key: 'null', title: 'Null row', value: 9, action_key: 'wrong-null' },
    { key: 'external', title: 'External row', value: 8, action_key: 'wrong-external' },
    { key: 'money', title: 'Money row', value: 1, action_key: 'money-action' },
  ],
);
assert.equal(reordered[0].title, 'Money row');
assert.equal(reordered[0].action_key, 'money-action');
assert.equal(reordered[1].title, 'Null row');
assert.equal(reordered[1].action_key, 'wrong-null');
const unmatched = overlayPageBlockDataRows(
  [resolved[2]],
  [{ key: 'external', title: 'External row', value: 8, action_key: 'wrong-external' }],
);
assert.equal('title' in unmatched[0], false);
assert.equal('action_key' in unmatched[0], false);
assert.equal('value' in unmatched[0], false);
assert.throws(
  () => overlayPageBlockDataRows(
    [resolved[0]],
    [{ key: 'money', title: 'First' }, { key: 'money', title: 'Second' }],
  ),
  /stable rowKey matching is ambiguous/,
);

assert.equal(resolvePageBlockCurrencyLabel(
  { ...resolved[0], values: { value: 0 } },
  'currency_id',
), '');

const widgetBackedContract = decodePageOrchestrationContract({
  contract_version: '2.1.0',
  schema_version: '2.1.0',
  page: { key: 'widget-backed' },
  zones: [],
  block_field_descriptors: {
    'anchor.descriptor': readyMoney,
    'anchor.currency': {
      schemaVersion: '1.0.0',
      fieldCode: 'currency_id',
      label: '币种',
      fieldType: 'many2one',
      widgetType: 'many2one',
      semanticType: 'relation',
      relation: 'res.currency',
    },
  },
  block_data_contracts: {
    ds_widget: {
      schemaVersion: '1.0.0',
      fieldRefs: {
        value: { kind: 'widget', widgetId: 'widget.money', rawValuePath: 'value' },
        currency_id: { kind: 'descriptor', descriptorId: 'anchor.currency', rawValuePath: 'currency_id' },
      },
      rows: [{ rowKey: 'widget', values: { value: 0, currency_id: 7 } }],
      context: { currencies: { '7': { id: 7, code: 'CNY', symbol: '¥' } }, timezone: 'UTC' },
      sourceAuthority: pageBlockSourceAuthority,
    },
  },
});
const widgetResolved = resolvePageBlockData(widgetBackedContract, 'ds_widget', {
  'widget.money': {
    ...readyMoney,
    schemaVersion: '1.0.0',
  },
});
assert.equal(widgetResolved[0].values.value, 0);
assert.equal(widgetResolved[0].fieldDescriptors.value.semanticType, 'money');

assert.throws(
  () => decodePageOrchestrationContract({
    contract_version: '2.0.0',
    schema_version: '2.0.0',
    block_data_contracts: {},
  }),
  /2\.0\.0 cannot contain semantic carriers/,
);
assert.throws(
  () => decodePageOrchestrationContract({
    contract_version: '2.1.0',
    schema_version: '2.1.0',
    block_field_descriptors: {},
    block_data_contracts: {},
  }),
  (error: unknown) => error instanceof PageOrchestrationDecodeError,
);

function cloneContract<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

const missingAuthority = cloneContract(pageContractSource as Record<string, unknown>);
delete (((missingAuthority.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).sourceAuthority);
assert.throws(
  () => decodePageOrchestrationContract(missingAuthority),
  /sourceAuthority must be an object/,
);

const unknownAuthority = cloneContract(pageContractSource as Record<string, unknown>);
((unknownAuthority.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).sourceAuthority = {
  ...pageBlockSourceAuthority,
  unexpected: true,
};
assert.throws(
  () => decodePageOrchestrationContract(unknownAuthority),
  /sourceAuthority\.unexpected is not allowed/,
);

for (const [label, mutator, pattern] of [
  [
    'missing authorities',
    (authority: Record<string, unknown>) => { delete authority.authorities; },
    /authorities must exactly be/,
  ],
  [
    'wrong kind',
    (authority: Record<string, unknown>) => { authority.kind = 'test'; },
    /kind must be page_block_data_producer/,
  ],
  [
    'wrong carrier',
    (authority: Record<string, unknown>) => { authority.carrier = 'attachment-fact.v1'; },
    /carrier must be page-block-data\.v1/,
  ],
  [
    'wrong schema',
    (authority: Record<string, unknown>) => { authority.schemaVersion = '2.0.0'; },
    /schemaVersion must be 1\.0\.0/,
  ],
  [
    'frontend defaults enabled',
    (authority: Record<string, unknown>) => { authority.noFrontendDefaults = false; },
    /noFrontendDefaults must be true/,
  ],
] as const) {
  const invalidAuthority = cloneContract(pageContractSource as Record<string, unknown>);
  const authority = (((invalidAuthority.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).sourceAuthority) as Record<string, unknown>;
  mutator(authority);
  assert.throws(
    () => decodePageOrchestrationContract(invalidAuthority),
    pattern,
    label,
  );
}

const unknownFieldRef = cloneContract(pageContractSource as Record<string, unknown>);
const fieldRefs = (((unknownFieldRef.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).fieldRefs) as Record<string, Record<string, unknown>>;
fieldRefs.value.unexpected = true;
assert.throws(
  () => decodePageOrchestrationContract(unknownFieldRef),
  /fieldRefs\.value\.unexpected is not allowed/,
);

const unknownRowEnvelope = cloneContract(pageContractSource as Record<string, unknown>);
const rows = (((unknownRowEnvelope.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).rows) as Array<Record<string, unknown>>;
rows[0].unexpected = true;
assert.throws(
  () => decodePageOrchestrationContract(unknownRowEnvelope),
  /rows\[0\]\.unexpected is not allowed/,
);

const unknownContext = cloneContract(pageContractSource as Record<string, unknown>);
const context = (((unknownContext.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).context) as Record<string, unknown>;
context.unexpected = true;
assert.throws(
  () => decodePageOrchestrationContract(unknownContext),
  /context\.unexpected is not allowed/,
);

const unknownCurrency = cloneContract(pageContractSource as Record<string, unknown>);
const currencies = ((((unknownCurrency.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).context) as Record<string, unknown>).currencies as Record<string, Record<string, unknown>>;
currencies['7'].unexpected = true;
assert.throws(
  () => decodePageOrchestrationContract(unknownCurrency),
  /currencies\.7\.unexpected is not allowed/,
);

const missingCurrencyIdentity = cloneContract(pageContractSource as Record<string, unknown>);
delete (((missingCurrencyIdentity.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics).fieldRefs as Record<string, unknown>).currency_id;
const decodedMissingCurrency = decodePageOrchestrationContract(missingCurrencyIdentity);
assert.throws(
  () => resolvePageBlockData(decodedMissingCurrency, 'ds_metrics'),
  /money value requires exactly one currency descriptor/,
);

const wrongCurrencyDescriptor = cloneContract(pageContractSource as Record<string, unknown>);
const wrongCurrencyFields = wrongCurrencyDescriptor.block_field_descriptors as Record<string, Record<string, unknown>>;
wrongCurrencyFields['metric.currency'].relation = 'res.partner';
assert.throws(
  () => resolvePageBlockData(
    decodePageOrchestrationContract(wrongCurrencyDescriptor),
    'ds_metrics',
  ),
  /money value requires exactly one currency descriptor/,
);

const duplicateCurrencyDescriptor = cloneContract(pageContractSource as Record<string, unknown>);
const duplicateFields = duplicateCurrencyDescriptor.block_field_descriptors as Record<string, Record<string, unknown>>;
duplicateFields['metric.currency.duplicate'] = {
  ...duplicateFields['metric.currency'],
};
const duplicateData = (duplicateCurrencyDescriptor.block_data_contracts as Record<string, Record<string, unknown>>).ds_metrics;
(duplicateData.fieldRefs as Record<string, unknown>).currency_id_duplicate = {
  kind: 'descriptor',
  descriptorId: 'metric.currency.duplicate',
  rawValuePath: 'currency_id',
};
assert.throws(
  () => resolvePageBlockData(
    decodePageOrchestrationContract(duplicateCurrencyDescriptor),
    'ds_metrics',
  ),
  /money value requires exactly one currency descriptor/,
);

});

test('dynamic selection and section-and-note collection remain declared contract shapes', () => {
  const dynamicSelection = decodeContractV2FieldDescriptor({
    schemaVersion: '1.0.0',
    fieldCode: 'qr_code_method',
    label: '付款二维码',
    fieldType: 'selection',
    widgetType: 'select',
    semanticType: 'choice',
    selection: [],
    selectionDynamic: true,
  });
  assert.deepEqual(dynamicSelection.descriptor.selection, []);
  assert.equal(dynamicSelection.descriptor.selectionDynamic, true);
  assert.throws(
    () => decodeContractV2FieldDescriptor({
      schemaVersion: '1.0.0',
      fieldCode: 'qr_code_method',
      label: '付款二维码',
      fieldType: 'selection',
      widgetType: 'select',
      semanticType: 'choice',
      selection: [],
    }),
    /FIELD_DESCRIPTOR_CONDITIONAL_REQUIRED/,
  );
  const detailCollection = decodeContractV2FieldDescriptor({
    schemaVersion: '1.0.0',
    fieldCode: 'invoice_line_ids',
    label: '发票行',
    fieldType: 'one2many',
    widgetType: 'section_and_note_one2many',
    semanticType: 'detail_collection',
    relation: 'account.move.line',
    relationField: 'move_id',
  });
  assert.equal(detailCollection.registryResolution.widget.widgetStatus, 'fallback');
});
