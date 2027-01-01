import assert from 'node:assert/strict';
import {
  relationCreateMode,
  relationSearchLabel,
  relationSearchColumnsFromContract,
  relationSearchText,
  relationSearchRowsFromRecords,
  relationEntry,
  relationInlineCreate,
  relationModel,
  relationOptionFromRow,
  relationOptionsLimit,
  relationOptionsFromRecords,
  relationOptionsSearchLimit,
  relationOptionsWithSelectedFallback,
} from '../src/pages/contractForm/relationDescriptor';
import { parseMany2oneDisplay } from '../src/pages/contractForm/fieldUtils';
import { useRelationRuntime } from '../src/pages/contractForm/useRelationRuntime';
import { nativeNodeFieldDescriptor } from '../src/pages/contractForm/nativeLayoutUtils';
import { resolveContractV2FormFieldMap } from '../src/app/contracts/v2/store';
import { isContractGapError } from '../src/app/contract/contractGap';
import type { ContractGapError } from '../src/app/contract/contractGap';

assert.deepEqual(relationSearchColumnsFromContract({ columns: [
  { name: 'active', label: '启用', type: 'boolean' },
  { name: 'company_id', label: '公司', type: 'many2one' },
] }).map(column => column.type), ['boolean', 'many2one']);

// Behaviour lock for relation-entry option-volume consumption.
//
// Contract rule: `relation_entry.options_limit` / `options_search_limit` are
// declared by the backend assembler (page_assembler._build_relation_entry_for_field)
// and the frontend only projects/consumes them. The projection (`relationEntry`)
// must carry the declared values verbatim so the consumers stop with a
// ContractGapError when the declaration is missing. This test does NOT accept a
// string/constant appearing in the source as proof of correctness: it asserts the
// projected value equals the declaration and that a removed declaration is
// detected by the fail-closed stop.
//
// Baseline must be green first (declaration present → declared value consumed);
// only then do the removal cases prove the injection (a dropped declaration) is
// actually detected.

const titles = [{name: 'subject', label: '名称'}];
const matching = relationSearchRowsFromRecords(['HT-甲', 'HT-乙'].map((name, index) => ({
  id: index + 711, name, subject:'材料采购', display_name:'材料采购（' + name + ' / 北区）',
})), titles);
assert.deepEqual(matching.map(row => relationSearchText(row, 'subject', titles)), ['材料采购（HT-甲）','材料采购（HT-乙）']);
assert.equal(relationSearchText(matching[0], 'subject', [...titles, {name:'name',label:'编号'}]), '材料采购');
assert.equal(relationSearchText({...matching[0], label:'材料采购'}, 'subject', titles), '材料采购');
const contextRow = { ...matching[0], values: { ...matching[0].values, project:[21, '材料'], prefix:'材料' } };
assert.equal(relationSearchText(contextRow, 'project', titles), '材料');
assert.equal(relationSearchText(contextRow, 'prefix', titles), '材料');
assert.equal(relationSearchLabel([34, '林青']), '林青');
assert.equal(relationSearchLabel({id: 34, display_name: '林青'}), '林青');
for (const input of [[34], [34, 56], {id: 34}, 34]) {
  assert.equal(relationSearchLabel(input), '');
  assert.throws(() => relationSearchRowsFromRecords([{id: 76, person: input}], [{name:'person', label:'姓名'}]));
}
assert.equal(relationSearchRowsFromRecords([{id:76, person:[34, '林青']}], [{name:'person', label:'姓名'}])[0].label, '林青');

function descriptorWith(relationEntryShape: Record<string, unknown> | undefined) {
  return {
    name: 'project_id',
    type: 'many2one',
    relation: 'project.project',
    ...(relationEntryShape ? { relationEntry: relationEntryShape } : {}),
  } as never;
}

// Keys the options-volume consumers read off the projected relation entry.
// Kept explicit so the hand-maintained projection cannot silently drop one again.
const REQUIRED_PROJECTED_KEYS = ['options_limit', 'options_search_limit'] as const;

let checked = 0;

// ---- Baseline (declaration present, non-default values so a frontend fallback
// constant cannot masquerade as the declaration). -----------------------------
const DECLARED_LIMIT = 33;
const DECLARED_SEARCH_LIMIT = 17;
const baselineDescriptor = descriptorWith({
  model: 'project.project',
  can_read: true,
  options_limit: DECLARED_LIMIT,
  options_search_limit: DECLARED_SEARCH_LIMIT,
});

const baselineEntry = relationEntry(baselineDescriptor);
assert.ok(baselineEntry, 'baseline: a declared relation entry must project to a non-null entry');
assert.equal(relationModel(baselineDescriptor), 'project.project', 'matching relation target declarations must resolve once');
for (const key of REQUIRED_PROJECTED_KEYS) {
  assert.ok(
    Object.prototype.hasOwnProperty.call(baselineEntry as Record<string, unknown>, key),
    `baseline: projection must carry the consumed declaration key ${key}`,
  );
}
assert.equal(
  relationOptionsLimit(baselineEntry as Record<string, unknown>),
  DECLARED_LIMIT,
  'baseline: options_limit must equal the declared value, not a frontend constant',
);
assert.equal(
  relationOptionsSearchLimit(baselineEntry as Record<string, unknown>),
  DECLARED_SEARCH_LIMIT,
  'baseline: options_search_limit must equal the declared value, not a frontend constant',
);
checked += 1;

const conflictingTargetDescriptor = descriptorWith({
  model: 'res.partner',
  can_read: true,
  options_limit: DECLARED_LIMIT,
  options_search_limit: DECLARED_SEARCH_LIMIT,
});
let conflictingTargetError: unknown;
try {
  relationModel(conflictingTargetDescriptor);
} catch (error) {
  conflictingTargetError = error;
}
assert.ok(
  isContractGapError(conflictingTargetError),
  'conflicting relation target declarations must stop with ContractGapError',
);
assert.equal(
  (conflictingTargetError as ContractGapError).defect.missing,
  'field.project_id.relation_model_consistency',
  'the stop must name the conflicting relation target identity',
);
checked += 1;

const relationEntryContract = {
  model: 'res.partner',
  can_read: true,
  can_create: true,
  create_mode: 'quick',
  options_limit: DECLARED_LIMIT,
  options_search_limit: DECLARED_SEARCH_LIMIT,
  inline_create: {
    enabled: true,
    create_on_no_match: true,
    name_field: 'name',
    match: 'exact_label',
  },
};
const store = {
  widgetsByFieldCode: new Map([
    ['owner_id', {
      widgetId: 'field.owner_id',
      widgetType: 'many2one',
      fieldCode: 'owner_id',
      label: '负责人',
      semanticType: 'relation',
      componentConfig: {
        fieldType: 'many2one',
        relation: 'res.partner',
        relationEntry: relationEntryContract,
        widgetOptions: { color_field: 'color' },
      },
      fieldDescriptor: {
        fieldCode: 'owner_id',
        label: '负责人',
        fieldType: 'many2one',
        widgetType: 'many2one',
        semanticType: 'relation',
        relation: 'res.partner',
        relationEntry: relationEntryContract,
        widgetOptions: { color_field: 'color' },
      },
    }],
  ]),
} as never;
const storeField = resolveContractV2FormFieldMap(store).owner_id;
const storeEntry = relationEntry(storeField);
assert.ok(storeEntry, 'store projection: canonical relationEntry must survive the Store field map');
assert.equal(storeEntry.canRead, true, 'store projection: canRead must survive');
assert.equal(storeEntry.canCreate, true, 'store projection: canCreate must survive');
assert.equal(relationOptionsLimit(storeEntry as Record<string, unknown>), DECLARED_LIMIT);
assert.equal(relationOptionsSearchLimit(storeEntry as Record<string, unknown>), DECLARED_SEARCH_LIMIT);
assert.equal(relationCreateMode(storeField), 'quick', 'store projection: quick create must remain available');
assert.equal(relationInlineCreate(storeField).enabled, true, 'store projection: inline create must remain available');
for (const [inlineCreate, missing] of [
  [{ enabled: true, create_on_no_match: true, name_field: '', match: 'single_contains_or_exact' }, 'inlineCreate.nameField'],
  [{ enabled: true, create_on_no_match: true, name_field: 'name', match: '' }, 'inlineCreate.match'],
] as const) {
  assert.throws(
    () => relationEntry(descriptorWith({
      model: 'project.project',
      can_read: true,
      can_create: true,
      create_mode: 'quick',
      options_limit: DECLARED_LIMIT,
      options_search_limit: DECLARED_SEARCH_LIMIT,
      inline_create: inlineCreate,
    })),
    (error: unknown) => isContractGapError(error) && error.defect.missing.includes(missing),
    `enabled inline create must stop when ${missing} is not declared`,
  );
}
assert.doesNotThrow(
  () => relationEntry(descriptorWith({
    model: 'project.project',
    can_read: true,
    can_create: false,
    create_mode: 'disabled',
    inline_create: { enabled: false, create_on_no_match: false, name_field: '', match: '' },
  })),
  'a disabled inline-create declaration may omit create-time fields without being treated as a gap',
);
assert.deepEqual(
  relationOptionsWithSelectedFallback([]),
  [],
  'store projection: selected IDs without authoritative labels must not synthesize a #id label',
);
const missingRelationLabel = (() => {
  try {
    relationOptionFromRow({ id: 42 }, descriptorWith({ model: 'project.project', can_read: true }));
  } catch (error) {
    return error;
  }
  return null;
})();
assert.ok(isContractGapError(missingRelationLabel), 'relation rows without an authoritative label must stop');
assert.equal(
  (missingRelationLabel as ContractGapError).defect.missing,
  'relation_option.42.label',
  'the stop must name the missing relation display label',
);
assert.equal(parseMany2oneDisplay(42), null, 'a bare many2one identity has no display label');
assert.equal(parseMany2oneDisplay([42, '']), null, 'an empty many2one display label is not a business label');
const relationRuntime = useRelationRuntime();
await assert.rejects(
  relationRuntime.queryRelationOptions({
    fieldName: 'project_id',
    keyword: '',
    relation: 'project.project',
    canRead: true,
    currentValue: null,
    optionsLimit: DECLARED_LIMIT,
    optionsSearchLimit: DECLARED_SEARCH_LIMIT,
    fetchOptions: async () => relationOptionsFromRecords(
      [{ id: 42 }],
      descriptorWith({ model: 'project.project', can_read: true }),
    ),
    isDeniedError: () => false,
  }),
  { name: 'ContractGapError' },
  'candidate loading must surface a missing relation label instead of swallowing the contract defect',
);
assert.equal(
  Object.prototype.hasOwnProperty.call(storeField as object, 'relation_entry'),
  false,
  'store projection: the canonical map must not emit a duplicate snake_case relation entry',
);
checked += 1;

// Native form nodes retain producer-side snake_case evidence. The boundary
// adapter must normalize that evidence once, so a complete wire contract is not
// misreported as a missing canonical relationEntry.
const nativeDescriptor = nativeNodeFieldDescriptor({
  name: 'project_id',
  fieldDescriptor: {
    fieldCode: 'project_id',
    label: 'project_id',
    fieldType: 'many2one',
    relation: 'project.project',
    relationEntry: {
      model: 'project.project',
      can_read: true,
      options_limit: DECLARED_LIMIT,
      options_search_limit: DECLARED_SEARCH_LIMIT,
    },
  },
} as never, undefined, (name) => name);
const nativeEntry = relationEntry(nativeDescriptor);
assert.ok(nativeEntry, 'native adapter: fieldDescriptor must normalize to canonical relationEntry');
assert.equal(
  relationOptionsLimit(nativeEntry as Record<string, unknown>),
  DECLARED_LIMIT,
  'native adapter: options_limit must survive normalization',
);
assert.equal(
  Object.prototype.hasOwnProperty.call(nativeDescriptor as object, 'relation_entry'),
  false,
  'native adapter: the canonical descriptor boundary must not retain a duplicate snake_case carrier',
);
checked += 1;

// ---- Removed declaration must be detected (fail-closed), not backfilled. ----
function expectStop(
  label: string,
  entry: Record<string, unknown> | null,
  run: (entry: Record<string, unknown> | null) => number,
  missing: string,
) {
  let thrown: unknown;
  try {
    run(entry);
  } catch (error) {
    thrown = error;
  }
  assert.ok(
    isContractGapError(thrown),
    `${label}: a missing declaration must stop with ContractGapError, got ${String(thrown)}`,
  );
  assert.equal(
    (thrown as ContractGapError).defect.missing,
    missing,
    `${label}: the stop must name the missing declaration path`,
  );
  assert.equal(
    (thrown as ContractGapError).defect.kind,
    'contract_defect',
    `${label}: the stop must be reported as a contract defect`,
  );
  assert.ok(
    String((thrown as ContractGapError).defect.requiredDeclarationLayer || '').includes('page_assembler'),
    `${label}: the stop must point back to the declaration layer that owns relation_entry`,
  );
  checked += 1;
}

// Case A: relation_entry present but the option-volume declarations absent.
const droppedDescriptor = descriptorWith({ model: 'project.project', can_read: true });
const droppedEntry = relationEntry(droppedDescriptor) as Record<string, unknown>;
assert.ok(droppedEntry, 'dependency injection: the projection itself must still be non-null');
expectStop('dropped options_limit', droppedEntry, relationOptionsLimit, 'relation_entry.options_limit');
expectStop('dropped options_search_limit', droppedEntry, relationOptionsSearchLimit, 'relation_entry.options_search_limit');

// Case B: illegal declaration (below the legal minimum) must also stop, not clamp.
const illegalDescriptor = descriptorWith({ model: 'project.project', can_read: true, options_limit: 0, options_search_limit: -5 });
const illegalEntry = relationEntry(illegalDescriptor) as Record<string, unknown>;
expectStop('illegal options_limit', illegalEntry, relationOptionsLimit, 'relation_entry.options_limit');
expectStop('illegal options_search_limit', illegalEntry, relationOptionsSearchLimit, 'relation_entry.options_search_limit');

// Case C: no relation entry at all must still stop (never a guessed default).
expectStop('absent relation_entry', relationEntry(descriptorWith(undefined)), relationOptionsLimit, 'relation_entry.options_limit');

const displayEntry = (field: string) => descriptorWith({ model: 'x.item', can_read: true, display_field: field });
assert.deepEqual(relationOptionFromRow({ id: 71, name: 'C-01', display_name: '材料采购（C-01）' }, displayEntry('display_name')),
  { id: 71, label: '材料采购（C-01）' });
assert.deepEqual(relationOptionFromRow({ id: 72, owner_id: [17, '王明'] }, displayEntry('owner_id')),
  { id: 72, label: '王明' });
assert.deepEqual(relationOptionFromRow({ id: 73, owner_id: [17, '王明'], display_name: '王明（研发）' }, displayEntry('display_name')),
  { id: 73, label: '王明（研发）' });
assert.throws(() => relationOptionFromRow({ id: 74, owner_id: [17, false] }, displayEntry('owner_id')), isContractGapError);
assert.deepEqual(relationOptionFromRow({ id: 75, name: '原始名称', display_name: '附加信息' }, displayEntry('name')),
  { id: 75, label: '原始名称' });
checked += 5;

for (const switchContext of [undefined, {}, { enabled: false }]) {
  const descriptor = descriptorWith({ model: 'project.project', can_read: true, switch_context: switchContext });
  assert.deepEqual(relationOptionFromRow({ id: 42, display_name: 'Project A' }, descriptor),
    { id: 42, label: 'Project A' });
  checked += 1;
}
assert.throws(
  () => relationEntry(descriptorWith({
    model: 'project.project', can_read: true,
    switch_context: { enabled: true, code_field: 'legacy_context', default_clear_fields: ['owner_id'] },
  })),
  (error: unknown) => isContractGapError(error)
    && error.defect.failureClass === 'contract_mismatch'
    && error.defect.missing === 'field.project_id.relationEntry.switch_context',
);
checked += 1;

console.log(`[relation_entry_option_limits_test] PASS cases=${checked} declared=${DECLARED_LIMIT}/${DECLARED_SEARCH_LIMIT}`);
