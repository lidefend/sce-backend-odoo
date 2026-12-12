import assert from 'node:assert/strict';
import { test } from 'node:test';
import './browser_globals_shim.ts';
import { createPinia, setActivePinia } from 'pinia';

setActivePinia(createPinia());
const { useSessionStore } = await import('../src/stores/session.ts');
const { listRecords } = await import('../src/api/data.ts');
const { getUserViewPreference } = await import('../src/api/preferences.ts');
const { apiRequestRaw } = await import('../src/api/client.ts');
const { intentRequest } = await import('../src/api/intents.ts');
const { beginContextTransition } = await import('../src/app/contextEpoch.ts');
const session = useSessionStore();
Object.assign(session, { token: 'coalescing-test-token', sessionDb: 'sc_dev_demo', initStatus: 'ready' });

type Pending = {
  body: {
    intent?: string;
    params: { search_term?: string; offset?: number; order?: string; action_id?: number; model?: string };
  };
  headers: Headers;
  signal?: AbortSignal;
  respond: (status: number, data: unknown) => void;
  respondStream: (stream: ReadableStream<Uint8Array>) => void;
  settle: (rows: Array<{ id: number; name: string }>) => void;
  settleEnvelope: (data: unknown) => void;
  fail: (error: Error) => void;
};
const pending: Pending[] = [];
(globalThis as { fetch: unknown }).fetch = (_url: string, init: RequestInit) => new Promise((resolve, reject) => {
  const parsed = JSON.parse(String(init?.body ?? '{}'));
  pending.push({
    body: parsed,
    respondStream: stream => resolve(new Response(stream, { headers: { 'content-type': 'application/json' } })),
    headers: new Headers(init.headers),
    signal: init.signal ?? undefined,
    respond: (status, data) => resolve(new Response(JSON.stringify(data), {
      status, headers: { 'content-type': 'application/json' },
    })),
    settle: (records) => resolve(new Response(
      JSON.stringify({ ok: true, data: { records }, meta: {} }),
      { status: 200, headers: { 'content-type': 'application/json' } },
    )),
    settleEnvelope: (data) => resolve(new Response(
      JSON.stringify({ ok: true, data, meta: {} }),
      { status: 200, headers: { 'content-type': 'application/json' } },
    )),
    fail: (error) => reject(error),
  });
});

const rowsFor = (keyword: string) => [{ id: keyword.length, name: `${keyword}-record` }];
const settleAt = (index: number, keyword: string) => pending[index].settle(rowsFor(keyword));

// 1. Identical concurrent reads are coalesced: one request, one shared result.
const first = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'UM' });
const second = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'UM' });
await Promise.resolve();
assert.equal(pending.length, 1, 'identical concurrent reads must issue one request');
settleAt(0, 'UM');
const [firstResult, secondResult] = await Promise.all([first, second]);
assert.deepEqual(firstResult.records, rowsFor('UM'));
assert.deepEqual(secondResult.records, rowsFor('UM'));
pending.length = 0;

// 2. A different keyword is a different request: it must never reuse the
//    in-flight response for the previous keyword.
const keywordA = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'UM-P3' });
const keywordB = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'P1' });
await Promise.resolve();
assert.equal(pending.length, 2, 'different keywords must not be merged');
assert.equal(pending[0].body.params.search_term, 'UM-P3');
assert.equal(pending[1].body.params.search_term, 'P1');
// Settle out of order: the newer keyword answers first, the older one lands late.
settleAt(1, 'P1');
settleAt(0, 'UM-P3');
const [resultA, resultB] = await Promise.all([keywordA, keywordB]);
assert.deepEqual(resultB.records, rowsFor('P1'), 'the newer keyword keeps its own authoritative rows');
assert.deepEqual(resultA.records, rowsFor('UM-P3'), 'the late older response still answers its own caller');
pending.length = 0;

// 3. Paging and ordering change the result, so they are part of the identity.
const pageOne = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'UM' });
const pageTwo = listRecords({ model: 'res.partner', limit: 40, offset: 40, search_term: 'UM' });
const ordered = listRecords({ model: 'res.partner', limit: 40, offset: 0, order: 'name desc', search_term: 'UM' });
await Promise.resolve();
assert.equal(pending.length, 3, 'offset and order must not be merged into one request');
assert.deepEqual(pending.map((call) => call.body.params.offset), [0, 40, 0]);
assert.deepEqual(pending.map((call) => call.body.params.order), ['', '', 'name desc']);
for (let index = 0; index < pending.length; index += 1) settleAt(index, `UM-${index}`);
await Promise.all([pageOne, pageTwo, ordered]);
pending.length = 0;

// 4. A failed coalesced read does not poison the identity: the next identical
//    read issues a fresh request instead of replaying the rejected promise.
const failing = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'boom' });
await Promise.resolve();
assert.equal(pending.length, 1);
pending[0].fail(new Error('network down'));
await assert.rejects(() => failing);
const retry = listRecords({ model: 'res.partner', limit: 40, offset: 0, search_term: 'boom' });
await Promise.resolve();
assert.equal(pending.length, 2, 'a failed read must not be cached for the next caller');
settleAt(1, 'boom');
assert.deepEqual((await retry).records, rowsFor('boom'));
pending.length = 0;

// 5. Two component instances can request the same action-scoped list preference
//    while a list surface is mounting. One transport request must serve both.
const preferenceScope = {
  action_id: 940,
  model: '',
  view_type: 'list',
  preference_key: 'list_columns',
} as const;
const preferenceA = getUserViewPreference(preferenceScope, 'stored');
const preferenceB = getUserViewPreference(preferenceScope, 'stored');
await Promise.resolve();
assert.equal(pending.length, 1, 'identical concurrent preference reads must coalesce');
assert.equal(pending[0].body.intent, 'user.view.preference.get');
assert.equal(pending[0].body.params.action_id, 940);
assert.equal(pending[0].body.params.model, '');
const preferenceData = {
  projection: 'stored',
  policy_source: 'current_page_contract',
  preference: { hidden_columns: [] },
};
pending[0].settleEnvelope(preferenceData);
const [preferenceResultA, preferenceResultB] = await Promise.all([preferenceA, preferenceB]);
assert.deepEqual(preferenceResultA, preferenceData);
assert.deepEqual(preferenceResultB, preferenceData);

console.log('[intent_request_coalescing_test] PASS coalesced=1 preference_coalesced=1 distinct_keys=3 paging=2 ordering=1 retry_after_failure=1');

const intentPath = '/api/v1/intent';
const listRequest = { method: 'POST', body: JSON.stringify({ intent: 'api.data', params: { op: 'list', model: 'res.partner' } }) };

test('configuration preview identity controls read coalescing for both URL and explicit headers', async () => {
  pending.length = 0;
  const regular = apiRequestRaw(intentPath, listRequest);
  window.location.search = '?preview_token=preview-a';
  const fromUrl = apiRequestRaw(intentPath, listRequest);
  window.location.search = '';
  const fromHeader = apiRequestRaw(intentPath, { ...listRequest, headers: { 'x-configuration-preview': 'preview-a' } });
  const otherPreview = apiRequestRaw(intentPath, { ...listRequest, headers: { 'X-Configuration-Preview': 'preview-b' } });
  const requests = [regular, fromUrl, fromHeader, otherPreview];
  try {
    assert.deepEqual(pending.map(call => call.headers.get('x-configuration-preview')), [null, 'preview-a', 'preview-b']);
    pending.forEach((call, index) => settleAt(index, String(index)));
    const results = await Promise.all(requests);
    assert.deepEqual(results[1].body, results[2].body);
    assert.notDeepEqual(results[0].body, results[1].body);
    assert.notDeepEqual(results[1].body, results[3].body);
  } finally {
    pending.forEach(call => call.settleEnvelope({}));
    await Promise.allSettled(requests);
  }
});

test('reads with explicit cancellation do not borrow another caller’s signal', async () => {
  pending.length = 0;
  const controller = new AbortController();
  const cancelled = apiRequestRaw(intentPath, { ...listRequest, signal: controller.signal });
  const active = apiRequestRaw(intentPath, listRequest);
  const rejected = assert.rejects(cancelled, { reasonCode: 'REQUEST_CANCELLED', retryable: false });
  try {
    assert.equal(pending.length, 2);
    controller.abort();
    assert.equal(pending[0].signal?.aborted, true);
    assert.equal(pending[1].signal?.aborted, false);
    pending[0].fail(new Error('cancelled'));
    pending[1].settleEnvelope({ records: [] });
    await rejected;
    await active;
  } finally {
    pending[0].fail(new Error('cancelled'));
    pending.forEach(call => call.settleEnvelope({}));
    await Promise.allSettled([rejected, active]);
  }
});

test('an unauthorized reply from the previous login preserves the active login', async () => {
  pending.length = 0;
  const redirects: string[] = [];
  window.location.assign = url => { redirects.push(String(url)); };
  session.token = 'previous-token';
  session.sessionDb = 'previous-db';
  const request = apiRequestRaw(intentPath, { ...listRequest, signal: new AbortController().signal });
  const rejection = assert.rejects(request, { status: 0, reasonCode: 'REQUEST_CONTEXT_CHANGED', retryable: false });
  assert.equal(pending[0].headers.get('authorization'), 'Bearer previous-token');
  // A refreshed credential can replace the token without rotating the epoch.
  session.token = 'current-token';
  session.sessionDb = 'current-db';
  pending[0].respond(401, { ok: false, error: { code: 'SESSION_EXPIRED' } });
  await rejection;
  assert.equal(session.token, 'current-token');
  assert.equal(session.sessionDb, 'current-db');
  assert.equal(redirects.length, 0);
});

test('a late 401 also loses authority when only the business context changes', async () => {
  pending.length = 0;
  session.token = 'same-token';
  session.sessionDb = 'same-db';
  const request = apiRequestRaw(intentPath, listRequest);
  const rejection = assert.rejects(request, { status: 0, reasonCode: 'REQUEST_CONTEXT_CHANGED' });
  beginContextTransition();
  assert.equal(pending[0].signal?.aborted, true);
  pending[0].respond(401, { ok: false });
  await rejection;
  assert.equal(session.token, 'same-token');
});

test('anonymous login failures retain their own error and leave an active session alone', async () => {
  pending.length = 0;
  const redirects: string[] = [];
  window.location.assign = url => { redirects.push(String(url)); };
  session.token = 'current-token';
  const request = apiRequestRaw(intentPath, {
    method: 'POST',
    body: JSON.stringify({ intent: 'login', params: { login: 'example' } }),
  });
  const rejection = assert.rejects(request, { status: 401, message: 'Credentials rejected' });
  assert.equal(pending[0].headers.get('authorization'), null);
  pending[0].respond(401, { ok: false, error: { code: 'INVALID_CREDENTIALS', message: 'Credentials rejected' } });
  await rejection;
  assert.equal(session.token, 'current-token');
  assert.equal(redirects.length, 0);
});

test('replacing the business context aborts reads with an independent caller signal', async () => {
  pending.length = 0;
  const caller = new AbortController();
  const response = apiRequestRaw(intentPath, { ...listRequest, signal: caller.signal });
  const rejected = assert.rejects(response, { reasonCode: 'REQUEST_CONTEXT_CHANGED', retryable: false });
  try {
    beginContextTransition();
    assert.equal(pending[0].signal?.aborted, true);
    assert.equal(caller.signal.aborted, false);
  } finally {
    pending[0].fail(new Error('cancelled'));
    await Promise.allSettled([rejected]);
  }
  await rejected;
});

test('a successful receipt streamed under the previous credential is rejected', async () => {
  pending.length = 0;
  session.token = 'before-stream-change';
  const response = apiRequestRaw(intentPath, listRequest);
  const rejected = assert.rejects(response, { reasonCode: 'REQUEST_CONTEXT_CHANGED', retryable: false });
  let streamController!: ReadableStreamDefaultController<Uint8Array>;
  pending[0].respondStream(new ReadableStream({
    start(controller) { streamController = controller; },
  }));
  await Promise.resolve();
  session.token = 'after-stream-change';
  streamController.enqueue(new TextEncoder().encode('{"ok":true,"data":{"records":[{"id":7}]}}'));
  streamController.close();
  await rejected;
  assert.equal(session.token, 'after-stream-change');
});

test('a cancelled intent leaves the current trace intact', async () => {
  pending.length = 0;
  const obsolete = intentRequest({ intent: 'api.data', params: { op: 'list', model: 'res.partner' } });
  const rejected = assert.rejects(obsolete, { reasonCode: 'REQUEST_CONTEXT_CHANGED' });
  beginContextTransition();
  session.recordIntentTrace({ traceId: 'current-trace', intent: 'current-intent' });
  pending[0].settleEnvelope({ records: [] });
  await rejected;
  assert.equal(session.lastTraceId, 'current-trace');
  assert.equal(session.lastIntent, 'current-intent');
});
