import assert from 'node:assert/strict';
import { test } from 'node:test';
import listFixture from '../../../../docs/architecture/unified_page_contract_v2/examples/list_project.json';
import {
  buildNativeCommand, commandDenialMessage, commandEntryAuthority, commandFeedbackFor, mobileCommandConfirmation,
} from '../src/pages/contract/commandAuthority';
import {
  mobileIntentTransportFailure, normalizeMobileIntentError, readMobileIntentResponse, shouldRetryMobileIntentError,
} from '../src/pages/contract/intentFailure';
import { readRelationPage, resolveOptionDataSource, resolveRelationPage } from '../src/pages/contract/followupDataSource';
import { readPrimaryRecordResult, resolvePrimaryRecordPlan } from '../src/pages/contract/primaryRecordSource';

import { isMobileRowNavigation, resolveMobileRowOpen } from '../src/pages/contract/rowNavigation';
import { hiddenLayoutContainerIds } from '../src/pages/contract/layoutVisibility';
import { readSubmissionReadinessNotice } from '../../../packages/schema/src/submissionReadinessWire';

import {
  mobileIntentEndpoint, mobileServiceUrlFromLocation, normalizeMobileServiceUrl, readMobileIntentSession, readMobileSessionTimeZone,
  rememberMobileSessionTimeZone, sameMobileIntentSession,
} from '../src/runtime/intentSession';

test('mobile requests bind the normalized service, database and credential', () => {
  const session = (baseUrl: string, db: string, token: string) => readMobileIntentSession((key) => ({
    sc_mobile_base_url: baseUrl, sc_mobile_db: db, sc_mobile_token: token,
  }[key] ?? ''));
  const current = session(' https://example.test/// ', ' db & test ', ' token ');
  assert.deepEqual(current, {
    baseUrl: 'https://example.test', dbName: 'db & test', token: 'token',
    endpoint: 'https://example.test/api/v1/intent',
  });
  assert.equal(sameMobileIntentSession(current, session('https://example.test', 'db & test', 'token')), true);
  assert.equal(sameMobileIntentSession(current, session('https://example.test', 'db & test', 'new')), false);
  assert.equal(sameMobileIntentSession(current, session('https://example.test', 'other', 'token')), false);
  assert.equal(sameMobileIntentSession(current, session('https://other.test', 'db & test', 'token')), false);
  assert.equal(sameMobileIntentSession(current, session('', 'db & test', 'token')), false);
  assert.equal(session('https://example.test', '', 'token'), null);
  assert.equal(session('https://example.test', 'db & test', ''), null);
  assert.equal(session('https://example.test?db=legacy', 'db & test', 'token'), null);
  assert.equal(mobileIntentEndpoint(normalizeMobileServiceUrl('https://example.test/entry/team/')), 'https://example.test/entry/team/api/v1/intent');

  assert.equal(mobileServiceUrlFromLocation({ origin: 'https://example.test', pathname: '/t/team/mobile/' }), 'https://example.test/t/team');
  assert.equal(mobileServiceUrlFromLocation({ origin: 'https://example.test', pathname: '/platform-admin/' }), 'https://example.test/platform-admin');
  assert.equal(mobileServiceUrlFromLocation({ origin: 'https://example.test', pathname: '/' }), '');

  rememberMobileSessionTimeZone(current, 'Asia/Shanghai');
  assert.equal(readMobileSessionTimeZone(session('https://example.test', 'db & test', 'token')), 'Asia/Shanghai');
  assert.equal(readMobileSessionTimeZone(session('https://example.test', 'db & test', 'new')), '');
  assert.equal(readMobileSessionTimeZone(session('https://example.test', 'other', 'token')), '');
  assert.equal(readMobileSessionTimeZone(session('https://other.test', 'db & test', 'token')), '');
  rememberMobileSessionTimeZone(null, '');
  assert.equal(readMobileSessionTimeZone(current), '');
});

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


const entrySnapshot = {
  pageInfo: { model },
  sceneEnvelope: { admission: { mode: 'scene' }, identity: { key: 'entry.synthetic.first' },
    nativeTarget: { model, actionId: 42, menuId: 7 } },
};
const nativeCommand = {
  actionId: 'action.confirm', backendIdentity: 'native_button:object:confirm',
  sourceWidgetId: 'page.header', sourceChannel: 'native_tree_toolbar_action', executionScope: 'recordset',
  button: { name: 'confirm', type: 'object' },
};

test('native command uses issued Action, Menu and Scene plus the declared button identity', () => {
  assert.deepEqual(buildNativeCommand(nativeCommand, entrySnapshot, { menu_id: 8, action_id: 99 }, model, 51), {
    meta: { action_id: 42, menu_id: 7, scene_key: 'entry.synthetic.first' },
    params: { model, res_id: [51], button: {
      name: 'confirm', type: 'object', action_id: 'action.confirm', backend_identity: nativeCommand.backendIdentity,
      source_widget_id: 'page.header', source_channel: 'native_tree_toolbar_action', execution_scope: 'recordset',
      server_action_id: undefined, xml_id: undefined,
    } },
  });
  assert.equal(buildNativeCommand({ ...nativeCommand, backendIdentity: '' }, entrySnapshot, {}, model, 51), null);
  assert.equal(buildNativeCommand(nativeCommand, entrySnapshot, {}, model, 0), null);
});

test('model-only commands require a declared parent entry and never use unissued route IDs', () => {
  assert.equal(commandEntryAuthority({ pageInfo: { model } }, { action_id: 42, menu_id: 7 }), null);
  const snapshot = { pageInfo: { model }, nativeActionContract: {
    identity: { model, actionId: 42 }, entryRefs: [{kind: 'menu', menuId: 7}, {kind: 'menu', menuId: 8}],
  } };
  assert.equal(commandEntryAuthority(snapshot, { menu_id: 9 }), null);
  assert.equal(commandEntryAuthority(snapshot, {}), null);
  assert.deepEqual(commandEntryAuthority(snapshot, { menu_id: 7 }), { action_id: 42, menu_id: 7 });
});

test('context server actions can execute with no record using their declared server identity', () => {
  const action = { ...nativeCommand, sourceChannel: '', executionScope: 'context',
    button: { name: 'provision', type: 'server', serverActionId: 19, xmlId: 'synthetic.server_action' } };
  const request = buildNativeCommand(action, entrySnapshot, {}, model, 0);
  assert.deepEqual(request?.params.res_id, []);
  assert.equal(request?.params.button.server_action_id, 19);
  assert.equal(request?.params.button.xml_id, 'synthetic.server_action');
});

test('command feedback follows the exact action identity on either transport outcome', () => {
  const runtimePatch = { actionFeedback: [
    { schemaVersion: '1.0.0', actionId: 'action.other', status: 'denied', message: 'other' },
    { schemaVersion: '1.0.0', actionId: 'action.confirm', status: 'denied', message: 'declared rejection' },
  ] };
  for (const carrier of [{ runtimePatch }, { details: { runtimePatch } }]) {
    assert.deepEqual(commandFeedbackFor(carrier, 'action.confirm'), { rejected: true, message: 'declared rejection' });
    assert.equal(commandFeedbackFor(carrier, 'action.unknown'), null);
  }
});


function responseFailure(status: number, data: unknown, headers?: unknown): Error {
  try {
    readMobileIntentResponse(status, data, headers);
  } catch (err) {
    assert(err instanceof Error);
    return err;
  }
  assert.fail('expected the unsuccessful response to be rejected');
}

test('an action permission denial retains the exact reason, trace and declared feedback', () => {
  const failure = responseFailure(403, {
    ok: false,
    error: {
      code: 'PERMISSION_DENIED', reason_code: 'ACTION_CONTRACT_AUTHORITY_UNAVAILABLE',
      message: '动作契约无权执行',
      details: { runtimePatch: { actionFeedback: [
        { schemaVersion: '1.0.0', actionId: 'action.confirm', status: 'denied', message: '请核对当前动作授权。' },
      ] } },
    },
  }, { 'X-Trace-Id': 'TRACE-A' });
  const feedback = commandFeedbackFor(failure, 'action.confirm');
  assert.equal(normalizeMobileIntentError(failure, '动作执行失败', feedback?.message),
    '请核对当前动作授权。（ACTION_CONTRACT_AUTHORITY_UNAVAILABLE · TRACE-A）');
  assert.equal(normalizeMobileIntentError(responseFailure(403, {})), '当前账号无权执行此操作（403）');
  assert.equal(shouldRetryMobileIntentError(failure), false);
});

test('only structured session failures prompt a login', () => {
  const business = responseFailure(200, {
    ok: false, error: { code: 'VALIDATION_ERROR', message: 'record token 校验失败，记录编号 403' },
  });
  assert.equal(normalizeMobileIntentError(business), 'record token 校验失败，记录编号 403（VALIDATION_ERROR）');
  assert.equal(normalizeMobileIntentError(new Error('record token 缺失')), 'record token 缺失');
  const auth = responseFailure(200, { ok: false, code: 'AUTH_REQUIRED', reason_code: 'TOKEN_EXPIRED', trace_id: 'TRACE-S' });
  assert.equal(normalizeMobileIntentError(auth), '登录已失效，请重新登录（TOKEN_EXPIRED · TRACE-S）');
  assert.match(normalizeMobileIntentError(responseFailure(401, {})), /登录已失效/);
});

test('transient read failures respect the explicit retry verdict and never infer it from prose', () => {
  assert.deepEqual(readMobileIntentResponse(200, { ok: true, data: { version: 3 } }), { ok: true, data: { version: 3 } });
  assert.equal(shouldRetryMobileIntentError(mobileIntentTransportFailure()), true);
  assert.equal(shouldRetryMobileIntentError(responseFailure(429, {})), true);
  assert.equal(shouldRetryMobileIntentError(responseFailure(503, { error: { retryable: false } })), false);
  assert.equal(shouldRetryMobileIntentError(responseFailure(503, {})), true);
  assert.equal(shouldRetryMobileIntentError(responseFailure(409, { message: 'network request timeout' })), false);
  assert.equal(shouldRetryMobileIntentError(new Error('网络 timeout')), false);
});


test('native confirmation retains separate safety and business messages', () => {
  const safety = { requires_confirm: true, confirm_message: '立即生效' };
  const advisory = { requires_confirmation: true, warning_message: '请核对资金提示' };
  assert.equal(mobileCommandConfirmation(safety, advisory, 'execute_button'), '立即生效\n请核对资金提示');
  assert.equal(mobileCommandConfirmation(safety, { ...advisory, warning_message: '立即生效' }, 'execute_button'), '立即生效');
  assert.equal(mobileCommandConfirmation({}, { warning_message: '仅说明' }, 'execute_button'), null);
  assert.equal(mobileCommandConfirmation({}, {}, 'record.delete'), '删除后不可恢复');
  assert.throws(() => mobileCommandConfirmation(safety, { ...advisory, warning_message: ' ' }, 'execute_button'), /缺少契约确认内容/);
  assert.throws(() => mobileCommandConfirmation({ requiresConfirm: true }, {}, 'execute_button'), /缺少契约确认内容/);
});

test('disabled action feedback uses its button status before the underlying action reason', () => {
  const action = { reasonMessage: '动作原因', reasonCode: 'ACTION_DENIED' };
  assert.equal(commandDenialMessage(action, { reasonMessage: '按钮原因' }), '按钮原因');
  assert.equal(commandDenialMessage(action, { reasonCode: 'OK' }), '动作原因');
  assert.equal(commandDenialMessage({ reasonCode: 'ACTION_DENIED' }, { reasonCode: 'OK' }), 'ACTION_DENIED');
  assert.equal(commandDenialMessage({ blocked_message: '业务阻断' }, {}), '业务阻断');
  assert.equal(commandDenialMessage({ reasonCode: 'OK' }, {}), '');
});


test('a submission notice independently projects only published display content', () => {
  const raw = { noticeContract: { submissionReadiness: {
    visible: true, status: 'blocked', state: 'info', statusLabel: '待处理',
    message: '请先补齐项目资料。', nextStep: '处理阻塞原因', nextStepAction: 'review_record',
  } } };
  assert.deepEqual(readSubmissionReadinessNotice(raw), {
    status: 'blocked', state: 'info', statusLabel: '待处理', message: '请先补齐项目资料。', nextStep: '处理阻塞原因',
  });
  raw.noticeContract.submissionReadiness.state = 'future';
  assert.equal(readSubmissionReadinessNotice(raw)?.state, 'info');
  raw.noticeContract.submissionReadiness.visible = false;
  assert.equal(readSubmissionReadinessNotice(raw), null);
  assert.equal(readSubmissionReadinessNotice({ noticeContract: { submissionReadiness: { visible: true, status: ' ' } } }), null);
});

test('flattened widgets retain their exact native owner layout visibility', () => {
  const ids = hiddenLayoutContainerIds([
    { containerId: 'main', children: [
      { containerId: 'hidden-branch', visible: false, children: [{ containerId: 'hidden-owner', visible: true }] },
      { containerId: 'visible-owner', visible: true, children: [{ containerId: 'hidden-field', visible: false }] },
    ] },
  ]);
  assert.deepEqual([...ids], ['hidden-branch', 'hidden-owner', 'hidden-field']);
  assert.equal(ids.has('main'), false);
  assert.equal(ids.has('visible-owner'), false);
});

test('mobile row activation uses the formal record entry and preserves read-only authority', () => {
  const row = { id: 9 };
  const current = { sceneKey: 'entry.fixture', contextRaw: '{"allowed_company_ids":[10]}' };
  const recordEntry = { model: 'project.project', record_id: '${id}', entry_intent: 'open',
    model_write_authority: false, action_id: 3, menu_id: 11 };
  assert.equal(isMobileRowNavigation('page.row', 'open', {}), true);
  assert.equal(isMobileRowNavigation('page.row', 'execute_button', {}), false);
  assert.equal(isMobileRowNavigation('page.header', 'open', { record_entry: recordEntry }), false);
  assert.deepEqual(resolveMobileRowOpen({ view_type: 'form', record_entry: recordEntry }, row, current), {
    kind: 'ready', target: {
      model: 'project.project', record_id: 9, action_id: 3, menu_id: 11, scene_key: current.sceneKey,
      view_type: 'form', render_profile: 'readonly', context_raw: current.contextRaw,
    },
  });
  const changed = resolveMobileRowOpen({
    scene_key: 'entry.other', record_entry: { ...recordEntry, model_write_authority: true },
  }, row, current);
  assert.equal(changed.kind, 'ready');
  if (changed.kind === 'ready') {
    assert.equal(changed.target.render_profile, 'edit');
    assert.equal(changed.target.context_raw, '');
  }
  const direct = resolveMobileRowOpen({ scene_key: 'entry.other' }, row, current);
  assert.equal(direct.kind, 'ready');
  if (direct.kind === 'ready') assert.equal(direct.target.record_id, undefined);
});

test('formal row entry rejects missing identity, invalid records and missing write authority', () => {
  const current = { sceneKey: '' };
  const row = { id: 9 };
  const entry = { model: 'project.project', record_id: '${id}', entry_intent: 'open', action_id: 3, model_write_authority: true };
  for (const target of [{}, { record_entry: { ...entry, action_id: 0 } },
    { record_entry: { ...entry, record_id: '${missing}' } },
    { record_entry: { ...entry, model_write_authority: undefined } }, { record_entry: null }]) {
    assert.equal(resolveMobileRowOpen(target, row, current).kind, 'gap');
  }
});
