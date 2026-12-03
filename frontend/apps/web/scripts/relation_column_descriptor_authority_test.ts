import assert from 'node:assert/strict';
import { selectOne2manySubview } from '../src/pages/contractForm/one2manyUtils';
import { useRecordRelationshipNavigation } from '../src/pages/contractForm/useRecordRelationshipNavigation';
import { relationEntry } from '../src/pages/contractForm/relationDescriptor';

// Relation columns come from the embedded native subview authorized by the
// backend projection. A declared-unreadable relation must fail closed before
// consuming a subview or issuing relation-model I/O; a readable relation with
// no embedded field authority must expose a contract gap.

type Case = {
  label: string;
  relationEntryShape?: Record<string, unknown>;
  expectNativeLookups: number;
};

const nativeSubview = {
  fields: {
    line_note: { name: 'line_note', string: '备注', type: 'char' },
  },
  tree: {
    columns: ['line_note'],
  },
};

const cases: Case[] = [
  {
    label: 'declared readable',
    relationEntryShape: { model: 'payment.request.line', can_read: true, can_open: true },
    expectNativeLookups: 1,
  },
  {
    label: 'declared unreadable',
    relationEntryShape: { model: 'payment.request.line', can_read: false, can_open: true, reason_code: 'RELATION_READ_FORBIDDEN' },
    expectNativeLookups: 0,
  },
  { label: 'relation entry absent', relationEntryShape: undefined, expectNativeLookups: 0 },
];

let checked = 0;
for (const testCase of cases) {
  const descriptors: Record<string, unknown> = {
    payment_request_line_ids: {
      name: 'payment_request_line_ids',
      type: 'one2many',
      relation: 'payment.request.line',
      ...(testCase.relationEntryShape ? { relationEntry: testCase.relationEntryShape } : {}),
    },
  };
  const relationModelFetches: string[] = [];
  let nativeLookups = 0;
  const navigation = useRecordRelationshipNavigation({
    one2manyRelationModel: (name: string) => String(descriptors[name]?.relation || ''),
    effectiveFieldDescriptor: (name: string) => descriptors[name],
    relationEntry,
    nativeFieldSubview: () => {
      nativeLookups += 1;
      return nativeSubview;
    },
    selectOne2manySubview,
    loadModelContractV2: async (model: string, options: unknown) => {
      relationModelFetches.push(`${model}:${JSON.stringify(options)}`);
      throw new Error('relation model I/O is not allowed for embedded column authority');
    },
  });

  await navigation.ensureRelationFieldDescriptors('payment_request_line_ids');

  assert.equal(
    nativeLookups,
    testCase.expectNativeLookups,
    `${testCase.label}: expected ${testCase.expectNativeLookups} native subview lookup(s), got ${nativeLookups}`,
  );
  assert.deepEqual(relationModelFetches, [], `${testCase.label}: embedded column authority must not request a relation model contract`);
  checked += 1;
}

const missingSubviewNavigation = useRecordRelationshipNavigation({
  one2manyRelationModel: () => 'payment.request.line',
  effectiveFieldDescriptor: () => ({
    type: 'one2many',
    relation: 'payment.request.line',
    relationEntry: { can_read: true },
  }),
  relationEntry,
  nativeFieldSubview: () => null,
  selectOne2manySubview,
});
await assert.rejects(
  missingSubviewNavigation.ensureRelationFieldDescriptors('payment_request_line_ids'),
  (error: Error & { name?: string; defect?: { missing?: string } }) => error.name === 'ContractGapError'
    && error.defect?.missing === 'subview.payment_request_line_ids.fields',
  'a readable relation without an embedded native field surface must fail closed',
);

// Regression case: the exact acceptance defect (settlement detail opened by
// fixture_role_pm) declared payment.request / payment.request.line unreadable
// on the readonly one2many panel. Neither relation may reach native or model
// contract consumption.
const settlementFields: Record<string, Record<string, unknown>> = {
  payment_request_ids: {
    name: 'payment_request_ids', type: 'one2many', relation: 'payment.request',
    relationEntry: { model: 'payment.request', can_read: false, reason_code: 'RELATION_READ_FORBIDDEN' },
  },
  payment_request_line_ids: {
    name: 'payment_request_line_ids', type: 'one2many', relation: 'payment.request.line',
    relationEntry: { model: 'payment.request.line', can_read: false, reason_code: 'RELATION_READ_FORBIDDEN' },
  },
};
const settlementNativeLookups: string[] = [];
const settlementModelFetches: string[] = [];
const settlementNavigation = useRecordRelationshipNavigation({
  one2manyRelationModel: (name: string) => String(settlementFields[name]?.relation || ''),
  effectiveFieldDescriptor: (name: string) => settlementFields[name],
  relationEntry,
  nativeFieldSubview: (name: string) => {
    settlementNativeLookups.push(name);
    return nativeSubview;
  },
  selectOne2manySubview,
  loadModelContractV2: async (model: string) => {
    settlementModelFetches.push(model);
    throw new Error('relation model I/O is not allowed for denied relations');
  },
});
for (const fieldName of Object.keys(settlementFields)) {
  await settlementNavigation.ensureRelationFieldDescriptors(fieldName);
}
assert.deepEqual(
  settlementNativeLookups,
  [],
  'PM settlement panel declared both payment relations unreadable and must not consume native subviews',
);
assert.deepEqual(
  settlementModelFetches,
  [],
  'PM settlement panel declared both payment relations unreadable and must issue no relation contract request',
);

console.log(`[relation_column_descriptor_authority_test] PASS cases=${checked} regression_io=0`);
