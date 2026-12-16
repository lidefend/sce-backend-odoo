import assert from 'node:assert/strict';
import test from 'node:test';

import { collectCreateInitTrace } from './frontend_create_init_performance_trace.mjs';

const body = Buffer.from(JSON.stringify({
  data: {
    layoutContract: { containerTree: [{ widgetList: [
      { fieldCode: 'amount', fieldDescriptor: {} },
      { fieldCode: 'amount', fieldDescriptor: {} },
    ] }] },
    createInitialization: {
      values: { amount: 'private example never retained' },
      onchange: { unified_page_patch_v2: { statusPatch: { widgetStatus: [] } } },
    },
  },
}));
const browser = {
  marks: { jsonParsed: 322, decodeStart: 323, decodeEnd: 330, storeStart: 331, storeEnd: 335,
    fieldsStart: 340, fieldsEnd: 343, onchangeStart: 344, onchangeEnd: 345, vueUpdated: 350 },
  clockOrigin: 1000,
  clicked: 200,
  amountUsable: 360,
  traceId: 'fixture-correlation',
};
const driver = { startEpoch: 1180, readyEpoch: 1362, clocksAligned: true, clockExchangeMs: 0.4 };
const response = {
  finished: async () => null,
  headers: () => ({ 'x-trace-id': 'fixture-correlation', 'server-timing': 'perf06_b03;dur=2.75' }),
  status: () => 200,
  body: async () => body,
};
const request = {
  response: async () => response,
  headers: () => ({ 'x-trace-id': 'fixture-correlation' }),
  timing: () => ({ startTime: 1210, requestStart: 0, responseStart: 100, responseEnd: 110 }),
  sizes: async () => ({ responseBodySize: 120 }),
};
const requests = [{ request, intent: 'ui.contract.v2', initialization: true }];

test('collects disjoint correlated frontend phases and aggregate payload facts', async () => {
  const result = await collectCreateInitTrace({ evaluate: async () => browser }, driver, requests);
  assert.deepEqual(Object.values(result.phases).map(phase => phase.ms), [20, 10, 100, 10, 2, 7, 4, 3, 1, 10, 2]);
  assert.equal(result.trace.correlated, true);
  assert.equal(result.server_timing_ms.perf06_b03, 2.75);
  assert.equal(result.request_count, 1);
  assert.equal(result.default_get_request_count, 0);
  assert.equal(result.onchange_request_count, 0);
  assert.equal(result.payload.encoded_body_bytes, 120);
  assert.equal(result.payload.decoded_body_bytes, body.length);
  assert.equal(result.payload.field_count, 1);
  assert.equal(result.payload.widget_count, 2);
  assert.equal(result.payload.patch_compact_json_bytes, 35);
  assert.doesNotMatch(JSON.stringify(result), /private example never retained/);
});

test('reports unavailable clock or trace facts without fabricating phase durations', async () => {
  const result = await collectCreateInitTrace(
    { evaluate: async () => ({ ...browser, traceId: 'other request' }) }, { ...driver, clocksAligned: false }, requests,
  );
  assert.equal(result.trace.correlated, false);
  assert.deepEqual(result.phases.F01, { ms: null, reason: 'driver_browser_clock_domain_unavailable' });
  assert.deepEqual(result.phases.F05, { ms: null, reason: 'trace_not_correlated' });
  assert.deepEqual(result.phases.F11, { ms: null, reason: 'driver_browser_clock_domain_unavailable' });
});

test('driver confirmation before the observed frame is explicit', async () => {
  const result = await collectCreateInitTrace(
    { evaluate: async () => browser }, { ...driver, readyEpoch: 1359 }, requests,
  );
  assert.deepEqual(result.phases.F10, { ms: 10 });
  assert.deepEqual(result.phases.F11, { ms: null, reason: 'driver_confirmed_before_observed_usable_frame' });
});
