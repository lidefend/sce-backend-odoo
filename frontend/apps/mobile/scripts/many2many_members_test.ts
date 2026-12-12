import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fieldResultsPolicyFixture } from './record_field_results_fixture';
import { applyMemberValue, memberWriteCommands, toggleMemberSelection } from '../src/pages/contract/many2manyMembers';
import {
  hasRelationCandidateAuthority, relationCandidateParams, readRelationCandidatePage, type RelationCandidateField,
} from '../src/pages/contract/relationCandidates';
import { createRelationRequestOwner } from '../src/pages/contract/relationRowPatch';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';

function candidateField(): RelationCandidateField {
  return {
    fieldCode: 'member_ids', relationModel: 'res.users',
    relationEntry: {
      model: 'res.users', relation_model: 'res.users', field: 'member_ids', can_read: true,
      domain: [['active', '=', true]], display_field: 'name', order: 'name asc',
      options_limit: 2, options_search_limit: 1,
    },
    relationContext: { allowed_company_ids: [10], display_email: false },
    descriptorDomain: [['share', '=', false]], domainExpression: undefined,
    runtimeDomain: [['id', 'in', [1, 2, 3]]],
  };
}

const scope = { current_project_id: 42, context: { allowed_company_ids: [10], lang: 'zh_CN' } };
const fields = new Map([['name', 'char'], ['member_ids', 'many2many']]);
const memberFields = new Set(['member_ids']);
const policy = { recordVersionPolicy: {
  enabled: true, strategy: 'row_version_if_match', token_field: '_sc_record_version',
  request_param: 'if_match', request_required: true, scope: 'same_as_record_read',
  write_intent: 'api.data', write_operation: 'write', atomic_compare_and_write: true,
  conflict_reason_code: 'RECORD_VERSION_CONFLICT', reload_action: 'reload_record', conflict_message: '请重新加载',
  receipt: {
    version_field: 'record_version', version_required: true, fields_param: 'return_fields', fields_required: true,
    record_field: 'record', status_field: 'record_status', available_status: 'available', unavailable_status: 'unavailable',
    field_results: fieldResultsPolicyFixture,
  },
} };

test('queries only the field-owned model with its domain, ordering and parent read scope', () => {
  const params = relationCandidateParams(candidateField(), scope, () => undefined, '', 0);
  assert.deepEqual(params, {
    op: 'list', model: 'res.users', fields: ['id', 'display_name', 'name'],
    domain: [['active', '=', true], ['share', '=', false], ['id', 'in', [1, 2, 3]]],
    order: 'name asc', limit: 2, offset: 0, current_project_id: 42,
    context: { allowed_company_ids: [10], lang: 'zh_CN', display_email: false },
  });
  const search = relationCandidateParams(candidateField(), scope, () => undefined, '成员', 2);
  assert.equal(search.limit, 1);
  assert.equal(search.search_term, '成员');
  assert.equal(search.offset, 2);
  assert.deepEqual(search.domain, params.domain);
});

test('refuses denied or mismatched relation metadata and scope changes', () => {
  const field = candidateField();
  for (const mismatch of [
    { can_read: false }, { field: 'other_ids' }, { relation_model: 'res.partner' },
    { model: 'res.partner' }, { options_limit: '2' }, { switch_context: { enabled: true } },
  ]) {
    const invalid = { ...field, relationEntry: { ...field.relationEntry, ...mismatch } };
    assert.equal(hasRelationCandidateAuthority(invalid), false);
    assert.throws(() => relationCandidateParams(invalid, scope, () => undefined, '', 0), /候选契约/);
  }
  for (const relationContext of [
    { allowed_company_ids: [11] }, { current_project_id: 43 }, { company_id: 11 },
    "{'active_id': id}",
  ]) {
    assert.throws(() => relationCandidateParams({ ...field, relationContext }, scope, () => undefined, '', 0), /上下文/);
  }
  const noSearch = { ...field, relationEntry: { ...field.relationEntry, options_search_limit: undefined } };
  assert.throws(() => relationCandidateParams(noSearch, scope, () => undefined, '成员', 0), /分页声明/);
});

test('evaluates only the declared domain expression and refuses unresolved dependencies', () => {
  const literal = (value: unknown) => ({ kind: 'literal', value });
  const raw = "[('company_id', '=', company_id)]";
  const field = { ...candidateField(), descriptorDomain: raw, domainExpression: {
    version: 1, raw, dependencies: ['company_id'],
    tree: { kind: 'sequence', items: [{ kind: 'tuple', items: [
      literal('company_id'), literal('='), { kind: 'field', name: 'company_id' },
    ] }] },
  } };
  assert.deepEqual(relationCandidateParams(field, scope, () => 10, '', 0).domain[1], ['company_id', '=', 10]);
  assert.throws(() => relationCandidateParams(field, scope, () => undefined, '', 0), /筛选声明不可求值/);
  assert.throws(() => relationCandidateParams({ ...field, domainExpression: undefined }, scope, () => 10, '', 0), /条件声明/);
  assert.throws(() => relationCandidateParams({ ...field, runtimeDomain: "[('id','in', missing)]" }, scope, () => 10, '', 0), /条件声明/);
});

test('reads bounded candidate windows and refuses malformed rows or offsets atomically', () => {
  const records = [{ id: 2, name: '乙' }, { id: 3, display_name: '丙' }];
  assert.deepEqual(readRelationCandidatePage({ records, next_offset: 2 }, 'name', 0, 2), {
    options: [{ id: 2, label: '乙' }, { id: 3, label: '丙' }], next: 2,
  });
  assert.deepEqual(readRelationCandidatePage({ records: [], next_offset: 2 }, 'name', 2, 2), { options: [], next: null });
  assert.throws(() => readRelationCandidatePage({ records, next_offset: 1 }, 'name', 0, 2), /游标/);
  assert.throws(() => readRelationCandidatePage({ records: [records[0], records[0]], next_offset: 2 }, 'name', 0, 2), /身份或显示名称/);
  assert.throws(() => readRelationCandidatePage({ records: [{ id: 3 }], next_offset: 1 }, 'name', 0, 2), /身份或显示名称/);
});

test('search and paging never supply membership authority for records outside the visible candidate window', () => {
  const firstPage = [{ id: 2, label: '乙' }];
  const more = [{ id: 3, label: '丙' }];
  const starting = new Set([1, 101]);
  let selected = toggleMemberSelection(starting, firstPage, 2);
  selected = toggleMemberSelection(selected, more, 3);
  selected = toggleMemberSelection(selected, more, 7);
  selected = toggleMemberSelection(selected, more, 1);
  assert.deepEqual([...starting], [1, 101]);
  assert.deepEqual([...selected], [101, 2, 3]);
  assert.deepEqual(memberWriteCommands([...starting], [...selected], false), [[3, 1], [4, 2], [4, 3]]);
  assert.deepEqual(memberWriteCommands([1, 101], [101, 1], false), []);
});

test('replays native association defaults and onchange without mutating or deleting targets', () => {
  assert.deepEqual(applyMemberValue([[6, 0, [10, 40]]], []), [10, 40]);
  assert.deepEqual(applyMemberValue([[3, 40, 0], [4, 20, { id: 20, display_name: '乙' }]], [10, 40]), [10, 20]);
  assert.deepEqual(applyMemberValue([[5, 0, 0]], [10, 40]), []);
  const current = [10, 40];
  for (const invalid of [[[4, 20], [2, 40]], [[1, 40, { name: '乙' }]], [[0, 0, {}]], [[6, 0, [10, 10]]], [[4, 20, { id: 30 }]]]) {
    assert.throws(() => applyMemberValue(invalid, current), /保留草稿/);
    assert.deepEqual(current, [10, 40]);
  }
  assert.throws(() => memberWriteCommands(undefined, [3], false), /完整的记录身份/);
});

test('writes membership together with scalar changes and a same-scope versioned receipt projection', () => {
  const original = { id: 7, name: 'before', member_ids: [1, 101], _sc_record_version: 'row:before' };
  const readParams = { ...scope, op: 'read', model: 'x.record', ids: [7], fields: ['id', 'name', 'member_ids'] };
  const baseline = captureRecordPersistence(readParams, policy, original);
  const draft = { ...baseline.row, name: 'after', member_ids: [101, 2] };
  assert.throws(() => buildMobilePersistence(baseline, 'write', 'x.record', 7, draft, fields, {}), /独立变更/);
  const save = () => buildMobilePersistence(baseline, 'write', 'x.record', 7, draft, fields, {}, { memberFields });
  assert.deepEqual(save(), {
    ...scope, op: 'write', model: 'x.record', ids: [7], if_match: 'row:before',
    return_fields: ['id', 'name', 'member_ids'], vals: { name: 'after', member_ids: [[3, 1], [4, 2]] },
  });
  assert.deepEqual(save()?.vals.member_ids, [[3, 1], [4, 2]]);
  assert.deepEqual(draft.member_ids, [101, 2]);
  assert.deepEqual(baseline.row.member_ids, [1, 101]);
});

test('create submits final associations and can explicitly remove a published default', () => {
  const baseline = captureRecordPersistence({ op: 'default_get', model: 'x.record', fields: ['id', 'member_ids'] }, {}, { member_ids: [1] });
  const create = (member_ids: number[]) => buildMobilePersistence(baseline, 'create', 'x.record', 0, { member_ids }, fields, {}, { memberFields });
  assert.deepEqual(create([1])?.vals, {});
  assert.deepEqual(create([])?.vals, { member_ids: [[6, 0, []]] });
  assert.deepEqual(create([2, 3])?.vals, { member_ids: [[6, 0, [2, 3]]] });
});


test('retires candidate receipts on input changes, new queries, and lost draft ownership', () => {
  const owner = createRelationRequestOwner();
  let ownsDraft = true;
  const first = owner.begin(() => ownsDraft);
  assert.equal(first(), true);
  owner.invalidate();
  assert.equal(first(), false);
  const second = owner.begin(() => ownsDraft);
  const third = owner.begin(() => ownsDraft);
  assert.equal(second(), false);
  assert.equal(third(), true);
  ownsDraft = false;
  assert.equal(third(), false);
});
