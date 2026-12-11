import assert from 'node:assert/strict';
import { test } from 'node:test';
import listFixture from '../../../../docs/architecture/unified_page_contract_v2/examples/list_project.json';
import { readRelationPage, resolveOptionDataSource, resolveRelationPage } from '../src/pages/contract/followupDataSource';
import { readPrimaryRecordResult, resolvePrimaryRecordPlan } from '../src/pages/contract/primaryRecordSource';

const model = 'project.project';
const pagination = { mode: 'offset', offsetParam: 'offset', nextOffsetField: 'next_offset', totalField: 'total' };
const listParams = { model, op: 'list', fields: ['name'], domain: [['active', '=', true]], limit: 2, offset: 8, need_total: true };

function contract(viewType: string, primary: unknown) {
  return { pageInfo: { model, viewType }, dataContract: { dataSource: { primary } } };
}

function remote(viewType: string, source: unknown) {
  const plan = resolvePrimaryRecordPlan(contract(viewType, source));
  assert.equal(plan.kind, 'remote');
  return plan;
}

test('primary list forwards the declared fields, domain, offset and total preference', () => {
  const plan = remote('tree', { intent: 'api.data', params: listParams, pagination });
  assert.equal(plan.params, listParams);
  assert.deepEqual(readPrimaryRecordResult(plan, { records: [{ name: 'P' }], total: 12, next_offset: 9 }, {}, 8), {
    rows: [{ name: 'P' }], total: 12, nextOffset: 9,
  });
});

test('embedded rows with a provenance provider use the contract rows', () => {
  assert.deepEqual(resolvePrimaryRecordPlan(listFixture), {
    kind: 'inline', key: 'project_rows', rows: listFixture.dataContract.tableRows.project_rows, total: 1,
  });
});

test('a keyed empty collection is valid and never selects unrelated pagination', () => {
  assert.deepEqual(resolvePrimaryRecordPlan({
    pageInfo: { model, viewType: 'tree' },
    dataContract: { tableRows: { projects: [] }, pagination: { unrelated: { total: 42 } } },
  }), { kind: 'inline', key: 'projects', rows: [], total: null });
});

test('an empty table bucket does not mask declared tree rows', () => {
  assert.deepEqual(resolvePrimaryRecordPlan({
    pageInfo: { model, viewType: 'tree' },
    dataContract: { tableRows: { table: [] }, treeData: { tree: [{ id: 2 }] } },
  }), { kind: 'inline', key: 'tree', rows: [{ id: 2 }], total: null });
});

test('a collection with neither inline rows nor a declared source exposes a gap', () => {
  assert.equal(resolvePrimaryRecordPlan({
    pageInfo: { model, viewType: 'list' }, dataContract: { mainData: {}, tableRows: {} },
  }).kind, 'gap');
});

test('malformed primary sources cannot borrow an operation, model, fields or record IDs', () => {
  for (const [viewType, params] of [
    ['list', { ...listParams, op: undefined }],
    ['list', { ...listParams, model: 'some.other' }],
    ['list', { ...listParams, fields: [] }],
    ['list', { ...listParams, op: 'unlink' }],
    ['form', { model, op: 'read', fields: ['id'], ids: [] }],
    ['form', { model, op: 'read', fields: ['id'], ids: ['3'] }],
  ] as const) {
    assert.equal(resolvePrimaryRecordPlan(contract(viewType, { intent: 'api.data', params })).kind, 'gap');
  }
  assert.equal(resolvePrimaryRecordPlan(contract('list', { intent: 'project.search', params: listParams })).kind, 'gap');
});

test('a declared read retains its record IDs and does not create a pagination cursor', () => {
  const params = { model, op: 'read', fields: ['id', 'name'], ids: [3] };
  const plan = remote('form', { query: 'api.data', params });
  assert.equal(plan.params, params);
  assert.deepEqual(readPrimaryRecordResult(plan, { records: [{ id: 3, name: 'P' }] }, {}, 0), {
    rows: [{ id: 3, name: 'P' }], total: null, nextOffset: null,
  });
});

test('default_get consumes record and preserves projected contextual defaults', () => {
  const params = { model, op: 'default_get', fields: ['name', 'partner_id'] };
  const plan = remote('form', { query: 'api.data', params });
  assert.equal(plan.params, params);
  const mainData = { partner_id: [4, 'Projected partner'] };
  assert.deepEqual(readPrimaryRecordResult(plan, { record: { name: 'Draft', partner_id: 4 } }, mainData, 0), {
    rows: [{ name: 'Draft', ...mainData }], total: null, nextOffset: null,
  });
  assert.deepEqual(readPrimaryRecordResult(plan, { record: {} }, {}, 0).rows, [{}]);
  assert.throws(() => readPrimaryRecordResult(plan, { records: [] }, {}, 0), /缺少表单默认值/);
});

test('pagination only follows a declared, advancing cursor', () => {
  const plan = remote('list', { intent: 'api.data', params: listParams, pagination });
  const rows = [{ id: 1 }, { id: 2 }];
  for (const response of [
    { records: rows, total: 50, next_offset: 8 },
    { records: rows, total: 10, next_offset: 10 },
    { records: [], total: 50, next_offset: 10 },
  ]) {
    assert.equal(readPrimaryRecordResult(plan, response, {}, 8).nextOffset, null);
  }
  const withoutPagination = remote('list', { query: 'api.data', params: listParams });
  assert.equal(readPrimaryRecordResult(withoutPagination, { records: rows, total: 50, next_offset: 10 }, {}, 8).nextOffset, null);
  assert.throws(() => readPrimaryRecordResult(plan, { records: null }, {}, 8), /缺少记录/);
});

const relatedKeys: [string, string, string] = ['widgetData', 'related_ids', 'field.related_ids'];
const relationParams = { model: 'project.task', op: 'list', fields: ['name'], limit: 2 };

test('remote options use the projected binding and preserve all declared query parameters', () => {
  const params = { ...relationParams, offset: 6, domain: [['state', '=', 'open']] };
  const source = resolveOptionDataSource({
    widgetData: { intent: 'api.data', params },
    related_ids: { intent: 'api.data', params: { ...params, offset: 0 } },
  }, relatedKeys);
  assert.equal(source?.params, params);
});

test('incomplete api.data options have no fallback intent, operation or fields', () => {
  for (const source of [
    { params: relationParams },
    { query: 'api.data', params: { ...relationParams, op: 'write' } },
    { query: 'api.data', params: { ...relationParams, op: undefined } },
    { query: 'api.data', params: { ...relationParams, fields: [] } },
  ]) {
    assert.equal(resolveOptionDataSource({ widgetData: source }, relatedKeys), null);
  }
});

test('relation page loads from the declared cursor and its declared limit', () => {
  assert.deepEqual(resolveRelationPage({
    dataSource: { widgetData: { query: 'api.data', params: relationParams } },
    pagination: { widgetData: { next_offset: 6, total: 10, limit: 9 } },
  }, relatedKeys), { intent: 'api.data', params: { ...relationParams, offset: 6 } });
});

test('relation page does not substitute the base offset, row count or a default limit', () => {
  const source = { widgetData: { query: 'api.data', params: { ...relationParams, offset: 0, limit: undefined } } };
  for (const page of [{ pageSize: 2 }, { next_offset: 4 }, { next_offset: 4, total: 4, pageSize: 2 }]) {
    assert.equal(resolveRelationPage({ dataSource: source, pagination: { widgetData: page } }, relatedKeys), null);
  }
});

test('relation response uses keyed pagination and stops when the cursor stalls or rows are empty', () => {
  const response = { pagination: { widgetData: { nextOffset: 7 } }, next_offset: 9, total: 12 };
  assert.equal(readRelationPage(response, 'widgetData', { limit: 2 }, 5, 2).next_offset, 7);
  assert.equal(readRelationPage(response, 'widgetData', { limit: 2 }, 7, 2).next_offset, null);
  assert.equal(readRelationPage(response, 'widgetData', { limit: 2 }, 5, 0).next_offset, null);
});
