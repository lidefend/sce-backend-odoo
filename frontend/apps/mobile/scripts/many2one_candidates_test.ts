import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  bindRelationPickerQuickCreate, canApplyRelationSelection, executeRelationPickerQuickCreate, commitMany2oneSelection, hasRelationCandidateAuthority, readMany2oneIdentity, relationCandidateLabelParams, relationCandidateParams,
  indexRelationPickerOccurrences, readRelationPickerSearchPage, relationPickerOccurrence, relationPickerSearchControls,
  relationPickerSearchParams, type RelationCandidateField,
} from '../src/pages/contract/relationCandidates';
import {
  emptyRelationSearchSelection, toggleRelationSearchFacet, toggleRelationSearchFilter,
} from '../../../packages/schema/src/nativeRelationSearch';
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

const parent = { model: 'project.project', id: 7, viewId: 81 };
const reference = { model: parent.model, record_id: parent.id, view_id: parent.viewId, field: field.fieldCode,
  locator: '/form[1]/sheet[1]/group[1]/field[2]' };

test('sends only the declared candidate draft binding and rejects missing or conflicting input', () => {
  const candidate = { ...field, relationContextSource: { ...reference, record_id: 0 },
    relationDraftPolicy: { candidate_query: {
      parent_field_authority: 'saved_record', dependency_status: 'requires_draft_values',
      dependency_required_code: 'RELATION_DRAFT_CONTEXT_REQUIRED', accepts_draft_values: true,
      draft_input: { carrier: 'domain', parent_field: 'project_id', target_field: 'native_project_id', operator: '=' },
    } } };
  const source = { ...parent, id: 0 };
  const params = relationCandidateParams(candidate, scope, name => name === 'project_id' ? [41, '项目'] : undefined, '', 0, source);
  assert.deepEqual(params.domain.at(-1), ['native_project_id', '=', 41]);
  assert.equal('draft_values' in params, false);
  assert.throws(() => relationCandidateParams(candidate, scope, () => undefined, '', 0, source), /先填写/);
  assert.throws(() => relationCandidateParams({ ...candidate, runtimeDomain: [['native_project_id', '=', 42]] },
    scope, () => 41, '', 0, source), /先填写/);
});

test('uses server-declared draft defaults instead of requiring a saved parent', () => {
  const raw = "[('company_id', '=', company_id)]";
  const candidate = {
    ...field,
    relationContextSource: { ...reference, record_id: 0 },
    descriptorDomain: raw,
    runtimeDomain: [],
    domainExpression: {
      version: 1, raw, dependencies: ['company_id'],
      tree: {
        kind: 'sequence',
        items: [{
          kind: 'tuple',
          items: [
            { kind: 'literal', value: 'company_id' },
            { kind: 'literal', value: '=' },
            { kind: 'field', name: 'company_id' },
          ],
        }],
      },
    },
    relationDraftPolicy: { candidate_query: {
      parent_field_authority: 'draft_record_defaults',
      dependency_status: 'independent',
      dependency_required_code: 'RELATION_DRAFT_CONTEXT_REQUIRED',
      accepts_draft_values: false,
      draft_defaults: { company_id: 9 },
    } },
  };
  const params = relationCandidateParams(
    candidate, { ...scope, context: { allowed_company_ids: [9] } },
    () => undefined, '', 0, { ...parent, id: 0 },
  );
  assert.deepEqual(params.domain.at(-1), ['company_id', '=', 9]);
});

test('indexes duplicate mobile fields by canonical occurrence and blocks aliases', () => {
  const first = { ...field, widgetId: 'customer-1', nativeOccurrence: { nativeLocator: reference.locator }, relationContextSource: reference };
  const locator = '/form[1]/sheet[1]/group[2]/field[1]';
  const second = { ...first, widgetId: 'customer-2', nativeOccurrence: { nativeLocator: locator },
    relationContextSource: { ...reference, locator } };
  assert.deepEqual([...indexRelationPickerOccurrences([first, second], parent)], [[first.widgetId, first], [second.widgetId, second]]);
  assert.equal(indexRelationPickerOccurrences([first, { ...first, widgetId: second.widgetId }], parent).size, 0);
  assert.equal(indexRelationPickerOccurrences([first, { ...second, widgetId: first.widgetId }], parent).size, 0);
  for (const invalid of [{ ...second, relationContextSource: reference }, { ...second, relationContextSource: undefined }]) {
    assert.deepEqual([...indexRelationPickerOccurrences([first, invalid], parent).keys()], [first.widgetId]);
  }
  const legacy = { ...field, widgetId: 'legacy', nativeOccurrence: {} };
  assert.equal(indexRelationPickerOccurrences([legacy], parent).get(legacy.widgetId), legacy);
  assert.equal(indexRelationPickerOccurrences([legacy, { ...legacy, widgetId: 'legacy-2' }], parent).size, 0);
});
const searchEntry = {
  search_dialog: { execution: {
    available: true, intent: 'api.data', operation: 'list', parameter: 'relation_search',
    scope: 'effective_relation_candidates', facets_result: 'relation_facets',
    filter_combination: 'or_within_group_and_across_groups', view_token: 'published-search-view',
    source: { ...reference, entry: null },
    filters: [{ id: 'preset-a', label: '客户', available: true }],
    group_by: [{ id: 'group-a', label: '地区' }],
    facets: [{ id: 'facet-a', label: '类别', available: true, select: 'one' }],
  } },
};

test('reads the final form occurrence alongside its compact widget and rejects another occurrence', () => {
  const occurrence = { type: 'field', name: field.fieldCode, widgetId: 'customer-2',
    fieldInfo: { relationContext: reference, relation_entry: searchEntry } };
  const container = { children: [{ ...occurrence, widgetId: 'customer-1' }, occurrence] };
  assert.equal(relationPickerOccurrence(container, 'customer-2', field.fieldCode), occurrence);
  assert.equal(relationPickerOccurrence(occurrence, 'customer-2', field.fieldCode), occurrence);
  assert.equal(relationPickerOccurrence(container, 'customer-2', 'other_id'), undefined);
  const candidate = { ...field, relationContextSource: reference };
  for (const boundParent of [parent, { ...parent, locator: '/form[1]/field[1]' }, { ...parent, locator: reference.locator, id: 8 }]) {
    assert.throws(() => relationPickerSearchControls(searchEntry, candidate, boundParent), /字段位置不一致/);
  }
  assert.equal(relationPickerSearchControls({}, candidate, parent), undefined);
  assert.equal(relationPickerSearchControls({ search_dialog: { execution: { available: false,
    reason_code: 'RELATION_DRAFT_CONTEXT_REQUIRED' } } }, candidate, parent)?.reasonCode, 'RELATION_DRAFT_CONTEXT_REQUIRED');
});

test('builds only the published search request and consumes the server group page and facet count', () => {
  const candidate = { ...field, relationContextSource: reference };
  const controls = relationPickerSearchControls(searchEntry, candidate, { ...parent, locator: reference.locator })!;
  let selection = toggleRelationSearchFilter(emptyRelationSearchSelection(), 'preset-a', true);
  selection = toggleRelationSearchFacet(selection, 'facet-a', 5, true, 'one');
  selection = toggleRelationSearchFacet(selection, 'facet-a', 6, true, 'one');
  selection = { ...selection, group: 'group-a', groupOffset: 2, rowOffsets: { 'server-key': 3 } };
  assert.deepEqual(relationPickerSearchParams(candidate, scope, controls, selection, '客户', 0), {
    ...scope, op: 'list', model: 'res.partner', fields: ['id', 'display_name', 'name'], limit: 40, offset: 0,
    search_term: '客户', group_offset: 2, group_page_offsets: { 'server-key': 3 },
    relation_search: { source: { ...reference, entry: null }, view_token: 'published-search-view',
      group_by: 'group-a', filters: [{ id: 'preset-a' }], facets: ['facet-a'], facet_values: { 'facet-a': [6] } },
  });
  const reply = { records: [], group_paging: { has_more: true, next_group_offset: 3, prev_group_offset: 1 },
    grouped_rows: [{ group_key: 'server-key', label: '华东', page_offset: 0, page_size: 3,
      page_has_next: true, page_clamped: true, sample_rows: [{ id: 19, name: '新客户' }] }],
    relation_facets: [{ id: 'facet-a', status: 'available', values: [{ id: 6, label: '甲类', count: 2 }] },
      { id: 'outside', status: 'available', values: [] }] };
  const { result, next } = readRelationPickerSearchPage(reply, 'name', 0, 40, true, controls);
  assert.equal(next, null);
  assert.equal(result.nextWindow, 3);
  assert.equal(result.previousWindow, 1);
  assert.deepEqual(result.groups[0].rows, [{ id: 19, label: '新客户' }]);
  assert.equal(result.groups[0].next, undefined);
  assert.match(result.groups[0].pageNotice, /调整/);
  assert.deepEqual(result.facets, [reply.relation_facets[0]]);
  assert.throws(() => readRelationPickerSearchPage({ ...reply, relation_facets: undefined }, 'name', 0, 40, true, controls), /分面结果/);
});

test('uses the published field occurrence on candidate search and does not resend field context values', () => {
  const bound = { ...field, relationContextSource: reference,
    relationContext: { allowed_company_ids: [99], res_partner_search_mode: 'customer' } };
  const params = relationCandidateParams(bound, scope, () => undefined, '客户', 40, parent);
  assert.deepEqual(params, {
    ...scope, relation_context: reference, op: 'list', model: 'res.partner', fields: ['id', 'display_name', 'name'],
    limit: 40, offset: 40, order: 'name asc', search_term: '客户',
    domain: [['active', '=', true], ['is_company', '=', true], ['company_id', '=', 10]],
  });
});

test('separately binds duplicate field occurrences and accepts the explicit zero identity for a new parent', () => {
  for (const id of [0, 7]) {
    const source = { ...reference, record_id: id, locator: '/form[1]/sheet[1]/group[2]/field[1]' };
    const params = relationCandidateParams({ ...field, relationContextSource: source }, scope, () => undefined, '', 0,
      { ...parent, id });
    assert.deepEqual(params.relation_context, source);
  }
});

test('blocks malformed, stale or cross-field occurrence references before transport', () => {
  for (const invalid of [
    null, {}, { ...reference, record_id: 0 }, { ...reference, record_id: '7' },
    { ...reference, model: 'project.task' }, { ...reference, view_id: 82 },
    { ...reference, field: 'company_id' }, { ...reference, locator: '' }, { ...reference, other: true },
  ]) {
    assert.throws(() => relationCandidateParams({ ...field, relationContextSource: invalid }, scope,
      () => undefined, '', 0, parent), /当前表单字段不一致/);
  }
  assert.throws(() => relationCandidateParams({ ...field, relationContextSource: reference }, scope, () => undefined, '', 0),
    /当前表单字段不一致/);
});

test('resolves selected labels with the same candidate reference, domain and selected identities', () => {
  const bound = relationCandidateParams({ ...field, relationContextSource: reference }, scope, () => undefined, '', 0, parent);
  const ids = [17, 19];
  assert.deepEqual(relationCandidateLabelParams(bound, scope, ids), {
    ...bound, domain: [...bound.domain, ['id', 'in', ids]], offset: 0,
  });
  const unbound = relationCandidateParams(field, scope, () => undefined, '', 0);
  assert.deepEqual(relationCandidateLabelParams(unbound, scope, ids), {
    ...scope, context: unbound.context, op: 'read', model: 'res.partner', fields: unbound.fields, ids,
  });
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


const quickSource = {
  kind: 'menu', action_id: 18, menu_id: 32, model: 'project.project', record_id: 7,
  field: field.fieldCode, occurrence_key: 'native/partner/main',
};
const quickField = {
  ...field,
  widgetAuth: 'edit',
  nativeOccurrence: { authoritative: true, occurrenceKey: 'native/partner/main' },
  relationSearchEntry: { default_from_fields: { company_id: 'company_id' } },
  relationDraftPolicy: { quick_create: {
    parent_field_authority: 'saved_record', accepts_draft_values: false, dependency_status: 'saved_parent',
    dependency_required_code: 'RELATION_DRAFT_CONTEXT_REQUIRED',
  } },
  relationQuickCreate: {
    intent: 'api.data', operation: 'relation_quick_create', model: field.relationModel, match_field: 'name',
    match: 'exact_then_single_contains', normalization: 'trim_keyword_case_insensitive_literal',
    scope: 'authorized_form_field_and_business_scope', conflict: 'RELATION_QUICK_CREATE_CONFLICT',
    retry: 'RELATION_QUICK_CREATE_RETRY', result: ['id', 'label', 'outcome'], source: quickSource,
  },
};
const quickParent = { model: 'project.project', id: 7 };

test('quick-create only binds the published current field, permissions and saved dependencies', () => {
  assert.deepEqual(bindRelationPickerQuickCreate(quickField, quickParent, () => false)?.source, quickSource);
  assert.equal(bindRelationPickerQuickCreate(quickField, quickParent, name => name === 'company_id'), null);
  assert.equal(bindRelationPickerQuickCreate(quickField, { ...quickParent, id: 8 }, () => false), null);
  assert.equal(bindRelationPickerQuickCreate({ ...quickField, widgetAuth: 'read' }, quickParent, () => false), null);
  assert.equal(bindRelationPickerQuickCreate({ ...quickField, relationDraftPolicy: {} }, quickParent, () => false), null);
  assert.equal(bindRelationPickerQuickCreate({
    ...quickField, nativeOccurrence: { ...quickField.nativeOccurrence, occurrenceKey: 'native/partner/other' },
  }, quickParent, () => false), null);
  assert.equal(bindRelationPickerQuickCreate({
    ...quickField,
    relationDraftPolicy: { quick_create: { ...quickField.relationDraftPolicy.quick_create, dependency_status: 'requires_saved_parent' } },
    relationQuickCreate: { ...quickField.relationQuickCreate, source: { ...quickSource, record_id: 0 } },
  }, { ...quickParent, id: 0 }, () => false), null);
});

test('quick-create sends one scoped request and discards late receipts', async () => {
  const binding = bindRelationPickerQuickCreate(quickField, quickParent, () => false)!;
  const scope = { company_id: 10, project_id: 17, context: { allowed_company_ids: [10] } };
  let owned = true;
  const calls: unknown[] = [];
  const result = await executeRelationPickerQuickCreate(binding, scope, '  Existing  ', () => owned, async params => {
    calls.push(params);
    return { id: 9, label: 'Existing name', outcome: 'matched' };
  });
  assert.deepEqual(result, { id: 9, label: 'Existing name', outcome: 'matched' });
  assert.deepEqual(calls, [{ ...scope, model: field.relationModel, source: quickSource, op: 'relation_quick_create', keyword: 'Existing' }]);
  assert.equal(await executeRelationPickerQuickCreate(binding, scope, 'Late', () => owned, async () => {
    owned = false;
    return { id: 12, label: 'Late', outcome: 'created' };
  }), null);
  let attempts = 0;
  await assert.rejects(executeRelationPickerQuickCreate(binding, scope, 'Conflict', () => true, async () => {
    attempts++;
    throw new Error('RELATION_QUICK_CREATE_CONFLICT');
  }), /RELATION_QUICK_CREATE_CONFLICT/);
  assert.equal(attempts, 1);
});

test('applies a selection only after the candidate request returns with current rules', () => {
  for (const multiple of [false, true]) {
    const ready = { multiple, loading: false, stale: false, field: { required: true }, selected: choice(19) };
    assert.equal(canApplyRelationSelection(ready), true);
    for (const blocked of [{ loading: true }, { creating: true }, { stale: true }]) {
      assert.equal(canApplyRelationSelection({ ...ready, ...blocked }), false);
    }
    assert.equal(canApplyRelationSelection({ ...ready, selected: new Set() }), multiple);
  }
});
