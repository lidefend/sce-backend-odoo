import assert from 'node:assert/strict';
import {
  buildActionViewFieldFilter,
  parseActionViewFieldFilter,
  resolveBoundActionViewFieldFilter,
  serializeActionViewFieldFilter,
} from '../src/app/runtime/actionViewFieldFilterRuntime';
import {
  buildActionViewListStatePatch,
  buildActionViewSyncedRouteQuery,
} from '../src/app/runtime/actionViewRouteRuntime';

const booleanFilter = buildActionViewFieldFilter({
  field: 'active',
  occurrenceKey: 'active@/search[1]/field[1]',
  label: '有效',
  type: 'boolean',
  operator: '=',
  value: false,
  queryMode: 'domain',
});
assert.equal(booleanFilter.domain[0][2], false);
assert.equal(parseActionViewFieldFilter(serializeActionViewFieldFilter(booleanFilter))?.value, false);
assert.equal(parseActionViewFieldFilter(serializeActionViewFieldFilter(booleanFilter))?.queryMode, 'domain');

const zeroFilter = buildActionViewFieldFilter({
  field: 'sequence',
  occurrenceKey: 'sequence@/search[1]/field[2]',
  label: '顺序',
  type: 'integer',
  operator: '=',
  value: 0,
  queryMode: 'domain',
});
assert.equal(zeroFilter.domain[0][2], 0);
assert.equal(parseActionViewFieldFilter(serializeActionViewFieldFilter(zeroFilter))?.value, 0);

const bindFilter = buildActionViewFieldFilter({
  field: 'name',
  occurrenceKey: 'name@/search[1]/field[3]',
  label: '名称',
  type: 'char',
  operator: 'ilike',
  value: "Q'4",
  queryMode: 'filter_domain',
});
const persisted = parseActionViewFieldFilter(serializeActionViewFieldFilter(bindFilter));
const nativeField = {
  occurrence_key: bindFilter.identity,
  field: 'name',
  query_mode: 'filter_domain',
  operator: 'ilike',
  filter_domain_raw: "[('line_ids', 'any', [('name', 'ilike', self)])]",
  filter_domain_requires_input: true,
};
const search = { nativeIdentity: { actionId: 12, viewId: 34 }, fields: [nativeField] };
assert.deepEqual(persisted?.domain, []);
assert.deepEqual(resolveBoundActionViewFieldFilter(persisted, search), {
  action_id: 12, view_id: 34, field: nativeField.field, occurrence_key: bindFilter.identity, value: "Q'4",
});
assert.equal(resolveBoundActionViewFieldFilter(booleanFilter, {}), null);
assert.throws(() => resolveBoundActionViewFieldFilter(persisted, { fields: [nativeField] }));
for (const invalid of [
  { ...nativeField, operator: '=' },
  { ...nativeField, occurrence_key: 'stale' },
  { ...nativeField, context_raw: "{'key': self}" },
]) {
  assert.throws(() => resolveBoundActionViewFieldFilter(persisted, { ...search, fields: [invalid] }));
}

assert.throws(
  () => buildActionViewFieldFilter({
    field: 'name',
    occurrenceKey: 'name@/search[1]/field[5]',
    label: '',
    type: 'char',
    operator: 'ilike',
    queryMode: 'domain',
    value: 'alpha',
  }),
  (error: unknown) => Boolean(error && typeof error === 'object' && (error as { name?: string }).name === 'ContractGapError'),
);
assert.throws(
  () => buildActionViewFieldFilter({
    field: 'name',
    occurrenceKey: 'name@/search[1]/field[6]',
    label: '名称',
    type: 'char',
    operator: 'ilike',
    value: 'alpha',
  }),
  (error: unknown) => Boolean(error && typeof error === 'object' && (error as { name?: string }).name === 'ContractGapError'),
);
assert.throws(
  () => buildActionViewFieldFilter({
    field: 'partner_id',
    occurrenceKey: 'partner@/search[1]/field[4]',
    label: '客户',
    type: 'many2one',
    operator: '=',
    value: Number.NaN,
    queryMode: 'domain',
  }),
  (error: unknown) => Boolean(error && typeof error === 'object' && (error as { name?: string }).name === 'ContractGapError'),
);
assert.equal(parseActionViewFieldFilter('{not-json'), null);

const queued = buildActionViewSyncedRouteQuery(
  {
    search: 'alpha',
    order: 'sequence asc, id asc',
    list_offset: '20',
    field_filter: serializeActionViewFieldFilter(zeroFilter),
  },
  {
    searchTerm: 'beta',
    sortValue: 'sequence asc, id asc',
    filterValue: 'all',
    groupSampleLimit: 3,
    groupSort: 'desc',
    collapsedGroupKeys: [],
    groupPageOffsets: {},
    groupWindowOffset: 0,
    groupQueryFingerprint: '',
    groupWindowId: '',
    groupWindowDigest: '',
    groupWindowIdentityKey: '',
    listOffset: 0,
    extra: { field_filter: serializeActionViewFieldFilter(zeroFilter) },
  },
);
assert.equal(queued.list_offset, undefined);
assert.equal(queued.field_filter, serializeActionViewFieldFilter(zeroFilter));
assert.equal(queued.search, 'beta');

const changed = buildActionViewListStatePatch({
  searchTerm: 'beta',
  sortValue: 'sequence asc, id asc',
  filterValue: 'all',
  groupSampleLimit: 3,
  groupSort: 'desc',
  collapsedGroupKeys: [],
  groupPage: '',
  activeGroupByField: '',
  groupWindowOffset: 0,
  groupQueryFingerprint: '',
  groupWindowId: '',
  groupWindowDigest: '',
  groupWindowIdentityKey: '',
  listOffset: 20,
});
assert.equal(changed.list_offset, '20');

console.log('[action_view_field_filter_runtime_test] PASS');
