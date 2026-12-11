import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  commitMany2oneSelection, hasRelationCandidateAuthority, readMany2oneIdentity, relationCandidateParams,
  type RelationCandidateField,
} from '../src/pages/contract/relationCandidates';
import { buildMobilePersistence, captureRecordPersistence } from '../src/pages/contract/recordPersistence';

const field: RelationCandidateField = {
  fieldCode: 'partner_id', relationModel: 'res.partner',
  relationEntry: { field: 'partner_id', relation_model: 'res.partner', model: 'res.partner', can_read: true,
    order: 'name asc', options_limit: 80, options_search_limit: 40, display_field: 'name', domain: [['active', '=', true]] },
  relationContext: { res_partner_search_mode: 'customer' },
  descriptorDomain: [['is_company', '=', true]], domainExpression: undefined,
  runtimeDomain: [['company_id', '=', 10]],
};
const scope = { context: { allowed_company_ids: [10] }, current_project_id: 42 };
const choice = (id: number) => new Set([id]);
const labels = new Map([[17, '已关联客户'], [19, '新客户']]);

test('reads many-to-one candidates with the declared model, scope, filters and canonical search vocabulary', () => {
  const params = relationCandidateParams(field, scope, () => undefined, '客户', 40);
  assert.deepEqual(params, {
    ...scope, context: { allowed_company_ids: [10], res_partner_search_mode: 'customer' },
    op: 'list', model: 'res.partner', fields: ['id', 'display_name', 'name'],
    limit: 40, offset: 40, order: 'name asc', search_term: '客户',
    domain: [['active', '=', true], ['is_company', '=', true], ['company_id', '=', 10]],
  });
  assert.equal(relationCandidateParams(field, scope, () => undefined, '', 0).limit, 80);
});

test('denies a mismatched or unreadable candidate binding before transport', () => {
  for (const override of [{ can_read: false }, { field: 'company_id' }, { relation_model: 'res.users' },
    { model: 'res.users' }, { switch_context: { enabled: true } }]) {
    const invalid = { ...field, relationEntry: { ...field.relationEntry, ...override } };
    assert.equal(hasRelationCandidateAuthority(invalid), false);
    assert.throws(() => relationCandidateParams(invalid, scope, () => undefined, '', 0), /候选契约/);
  }
});

test('rejects raw project form context instead of discarding its customer filter', () => {
  const rawContext = { ...field, relationContext: "{'res_partner_search_mode': 'customer'}" };
  assert.throws(() => relationCandidateParams(rawContext, scope, () => undefined, '', 0), /结构化字段上下文/);
});

test('consumes native read tuples and numeric defaults without coercing strings or inventing a missing baseline', () => {
  assert.equal(readMany2oneIdentity([17, '已关联客户']), 17);
  assert.equal(readMany2oneIdentity(17), 17);
  assert.equal(readMany2oneIdentity(false), false);
  for (const bad of [undefined, '17', [17], [17, {}], {}, 0, -1]) {
    assert.equal(readMany2oneIdentity(bad), null);
  }
});

test('explicit selection changes only the ID and permits clearing solely when optional', () => {
  assert.deepEqual(commitMany2oneSelection(17, choice(17), new Map(), true), { changed: false });
  assert.deepEqual(commitMany2oneSelection([17, '原标签'], choice(19), labels, true),
    { changed: true, value: [19, '新客户'] });
  assert.deepEqual(commitMany2oneSelection(17, new Set(), labels, false), { changed: true, value: false });
  assert.equal(commitMany2oneSelection(17, new Set(), labels, true), null);
  assert.equal(commitMany2oneSelection(17, new Set([17, 19]), labels, false), null);
  assert.equal(commitMany2oneSelection(17, choice(21), labels, false), null);
  assert.equal(commitMany2oneSelection(undefined, choice(19), labels, false), null);
});

test('persistence sends a record ID or false and skips a label-only change', () => {
  const baseline = captureRecordPersistence({ ...scope, op: 'read', model: 'project.project', ids: [7],
    fields: ['id', 'partner_id'] }, {}, { id: 7, partner_id: [17, '原标签'] });
  const fields = new Map([['partner_id', 'many2one']]);
  const save = (partner_id: unknown) => buildMobilePersistence(baseline, 'write', 'project.project', 7,
    { id: 7, partner_id }, fields, {});
  assert.equal(save([17, '新标签']), null);
  assert.deepEqual(save([19, '新客户'])?.vals, { partner_id: 19 });
  assert.deepEqual(save(false)?.vals, { partner_id: false });
  assert.throws(() => save(['19', '新客户']), /缺少有效的记录身份/);
});

test('create preserves a numeric default and skips writing an untouched empty value', () => {
  const fields = new Map([['partner_id', 'many2one']]);
  const params = { ...scope, op: 'default_get', model: 'project.project', fields: ['id', 'partner_id'] };
  const save = (initial: unknown, partner_id: unknown) => buildMobilePersistence(
    captureRecordPersistence(params, {}, { partner_id: initial }), 'create', 'project.project', 0, { partner_id }, fields, {});
  assert.deepEqual(save(17, 17)?.vals, { partner_id: 17 });
  assert.deepEqual(save(17, false)?.vals, { partner_id: false });
  assert.deepEqual(save(false, false)?.vals, {});
});
