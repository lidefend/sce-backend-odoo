import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ApiError } from '../src/api/client';
import { queryBatchResult } from '../src/api/data';
import { useActionViewBatchResultRuntime } from '../src/app/action_runtime/useActionViewBatchResultRuntime';
import {
  readBatchFailureExport, readBatchFailurePage, readBatchReceipt, resolveBatchResultPolicy,
} from '../src/app/runtime/actionViewBatchResultProtocol';

const schema = JSON.parse(readFileSync('docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json', 'utf8'));
const props = schema.$defs.batchFailureResultPolicy.properties;
const constants = (entries: Record<string, { const?: unknown }>) => Object.fromEntries(
  Object.entries(entries).flatMap(([key, entry]) => 'const' in entry ? [[key, entry.const]] : []),
);
const declaration = {
  ...constants(props), retention_seconds: 86400,
  query: { ...constants(props.query.properties), page_size_default: 1, page_size_max: 200,
    row: constants(props.query.properties.row.properties) },
  export: constants(props.export.properties),
};
const policy = resolveBatchResultPolicy({ batch_failure_results: declaration })!;
const batchId = 'a'.repeat(32);
const request = { model: 'x.document', ids: [7, 5, 9], context: { current_project_id: 31, allowed_company_ids: [10] } };
const write = { ...request, action: 'archive' };
const wire = { batch_id: batchId, model: write.model, action: write.action, succeeded: 1, failed: 2,
  idempotent_replay: false, expires_at: '2030-01-01T00:00:00Z' };
const receipt = readBatchReceipt(wire, write)!;
const hidden = { id: null, reason_code: 'BATCH_ROW_UNAVAILABLE', retryable: false };
const conflict = { id: 9, reason_code: 'CONFLICT', retryable: true, message: '记录已更新。' };
const first = { batch_id: batchId, total: 2, failures: [hidden], next_cursor: 'next:opaque' };
const second = { ...first, failures: [conflict], next_cursor: null };
const csv = { batch_id: batchId, file: { file_name: 'batch-failed.csv', content_b64: 'YWJj', count: 2 } };

test('resolves only the declared snapshot protocol and checks receipt identity and counts', () => {
  assert.deepEqual(policy, { limit: 1 });
  assert.equal(resolveBatchResultPolicy({}), null);
  assert.equal(resolveBatchResultPolicy({ batch_failure_results: { ...declaration, export: { operation: 'read' } } }), null);
  assert.equal(receipt.batchId, batchId);
  for (const wrong of [{ failed: 3 }, { action: 'activate' }, { expires_at: 'unknown' }, { idempotent_replay: 'false' }]) {
    assert.equal(readBatchReceipt({ ...wire, ...wrong }, write), null);
  }
});

test('validates redaction, ordering, cross-batch results and export receipts', () => {
  assert.deepEqual(readBatchFailurePage(first, receipt, request.ids, 0, 1, -1)?.rows, [{ id: null, message: '记录不可用' }]);
  assert.deepEqual(readBatchFailurePage(second, receipt, request.ids, 1, 1, -1)?.rows, [{ id: 9, message: conflict.message }]);
  assert.equal(readBatchFailurePage({ ...first, failures: [{ ...hidden, message: 'private' }] }, receipt, request.ids, 0, 1, -1), null);
  assert.equal(readBatchFailurePage({ ...second, failures: [{ ...conflict, id: 6 }] }, receipt, request.ids, 1, 1, -1), null);
  assert.equal(readBatchFailurePage(second, receipt, request.ids, 1, 1, 2), null);
  assert.equal(readBatchFailurePage({ ...first, batch_id: 'b'.repeat(32) }, receipt, request.ids, 0, 1, -1), null);
  assert.equal(readBatchFailureExport({ ...csv, file: { ...csv.file, count: 1 } }, receipt), null);
  assert.equal(readBatchFailureExport({ ...csv, file: { ...csv.file, file_name: '../secrets.csv' } }, receipt), null);
});

function harness(reply?: typeof queryBatchResult) {
  const requests: Parameters<typeof queryBatchResult>[0][] = [];
  const downloads: unknown[][] = [];
  const controller = useActionViewBatchResultRuntime({
    query: async input => {
      requests.push(input);
      if (reply) return reply(input);
      return input.op === 'export_csv' ? csv : input.cursor ? second : first;
    },
    download: (...args) => { downloads.push(args); },
  });
  controller.retain({ request, receipt, policy, ownsOperation: () => true });
  return { ...controller, requests, downloads };
}

test('retains the exact original query scope and walks opaque cursors in both directions', async () => {
  const fixture = harness();
  const opening = fixture.open();
  assert.equal(fixture.open(), undefined);
  await opening;
  await fixture.nextPage();
  assert.equal(fixture.state.value?.page?.rows[0].id, 9);
  await fixture.previousPage();
  assert.equal(fixture.state.value?.page?.rows[0].id, null);
  await fixture.exportCsv();
  assert.deepEqual(fixture.requests, [
    { model: request.model, batchId, context: request.context, op: 'read', limit: 1, cursor: undefined },
    { model: request.model, batchId, context: request.context, op: 'read', limit: 1, cursor: 'next:opaque' },
    { model: request.model, batchId, context: request.context, op: 'read', limit: 1, cursor: undefined },
    { model: request.model, batchId, context: request.context, op: 'export_csv' },
  ]);
  assert.deepEqual(fixture.downloads, [['batch-failed.csv', 'text/csv', 'YWJj']]);
});

test('an unavailable snapshot clears the rows and a displaced export cannot download', async () => {
  let resolveExport: ((value: typeof csv) => void) | undefined;
  const fixture = harness(async input => {
    if (input.op === 'export_csv') return new Promise(resolve => { resolveExport = resolve; });
    if (input.cursor) throw new ApiError('hidden', 404, undefined, { reasonCode: 'BATCH_RESULT_UNAVAILABLE' });
    return first;
  });
  await fixture.open();
  const exported = fixture.exportCsv();
  fixture.close();
  resolveExport?.(csv);
  await exported;
  assert.deepEqual(fixture.downloads, []);
  await fixture.open();
  await fixture.nextPage();
  assert.equal(fixture.state.value?.page, null);
  assert.equal(fixture.state.value?.unavailable, true);
  assert.equal(fixture.retry(), undefined);
  fixture.reset();
  assert.equal(fixture.available.value, false);
});
