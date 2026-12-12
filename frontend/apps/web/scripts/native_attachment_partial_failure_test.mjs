import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { createRequire } from 'node:module';
import test from 'node:test';
import { build } from 'esbuild';

const require = createRequire(import.meta.url);
const output = await build({
  stdin: {
    contents: `export { createRenderer, ref } from 'vue';
      export { useNativeAttachmentRuntime } from './src/pages/contractForm/useNativeAttachmentRuntime';
      export { attachmentUploadOwnsParentLink, createNativeAttachmentUpload } from './src/pages/contractForm/nativeAttachmentUpload';
      export { createNativeAttachmentDelete } from './src/pages/contractForm/nativeAttachmentDelete';
      export { attachmentParentScope, createNativeAttachmentVersions } from './src/pages/contractForm/nativeAttachmentVersion';
      export { ApiError } from './src/api/client';
      export { beginContextTransition } from './src/app/contextEpoch';`,
    resolveDir: 'frontend/apps/web',
  },
  bundle: true, write: false, platform: 'node', format: 'esm', define: { 'import.meta.env': '{}' },
  alias: { vue: require.resolve('vue/dist/vue.runtime.esm-bundler.js') },
  plugins: [{
    name: 'attachment-gateway-fixture',
    setup(builder) {
      builder.onResolve({ filter: /^\.\.\/\.\.\/api\/(chatter|files)$/ }, ({ path }) => ({
        path: path.split('/').at(-1), namespace: 'attachment-fixture',
      }));
      builder.onLoad({ filter: /.*/, namespace: 'attachment-fixture' }, ({ path }) => ({
        contents: (path === 'files' ? ['fileToBase64', 'uploadFile'] : ['deleteChatterAttachment'])
          .map((name) => `export function ${name}(input) { return globalThis.__attachmentGateway.${name}(input); }`)
          .join('\n'),
      }));
    },
  }],
});
const { createRenderer, ref, useNativeAttachmentRuntime, attachmentUploadOwnsParentLink, createNativeAttachmentUpload, createNativeAttachmentDelete,
  attachmentParentScope, createNativeAttachmentVersions, ApiError, beginContextTransition } = await import(
  'data:text/javascript;base64,' + Buffer.from(output.outputFiles[0].text).toString('base64')
);
const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} });
const completedUpload = ({ model, res_id, name }) => ({ id: 121, model, res_id, name });

test('attachment parent-link ownership comes from the declared upload field', () => {
  const linked = { intent: 'file.upload', receipt_field: 'parent_record', effect: 'parent_link', field: 'attachment_ids' };
  assert.equal(attachmentUploadOwnsParentLink(linked, 'attachment_ids'), true);
  assert.equal(attachmentUploadOwnsParentLink(linked, 'document_attachment_ids'), false);
  assert.equal(attachmentUploadOwnsParentLink(
    { intent: 'file.upload', receipt_field: 'parent_record', effect: 'attachment_only' },
    'attachment_ids',
  ), false);
  assert.throws(() => attachmentUploadOwnsParentLink({ ...linked, field: 'document_attachment_ids' }, 'document_attachment_ids'),
    /附件上传协议无效/);
});
const attachmentEntry = {
  id: 13, type: 'attachment', attachment: { id: 13, can_delete: true, delete_intent: 'chatter.attachment.delete' },
};
const basicDelete = {
  intent: 'chatter.attachment.delete', effect: 'parent_link', receipt_field: 'parent_record',
  reference_conflict_reason_code: 'ATTACHMENT_IN_USE', relation_scope: 'native_parent_attachment_relations',
};
const versionedDelete = {
  ...basicDelete, effect: 'versioned_parent_link', version_check: {
    token_field: '_sc_record_version', request_param: 'if_match', scope: 'same_as_record_read',
    conflict_reason_code: 'RECORD_VERSION_CONFLICT',
    receipt: {
      version_field: 'record_version', version_required: true, fields_param: 'return_fields', fields_required: true,
      record_field: 'record', status_field: 'record_status', available_status: 'available', unavailable_status: 'unavailable',
      field_results: {
        response_field: 'field_results', mapping: 'return_fields_order', included_when_record_status: 'available',
        status_field: 'status', available_status: 'available', omitted_status: 'omitted', reason_field: 'reason',
        reasons: { unavailable: 'field_identity_or_read_access_unavailable', not_projected: 'readable_field_missing_from_projection' },
      },
    },
  },
};
const deleteTarget = { intent: 'chatter.attachment.delete', model: 'x.document', res_id: 7, attachment_id: 13 };
const confirmedDeletion = effect => ({ result: { attachment_id: 13, deleted: true }, parent_record: { effect } });

function runtime(t, {
  failUpload = () => false,
  failEncode = () => false,
  acceptedTypes = () => ['text/plain'],
  initialRecordId = 0,
  deleteDeclaration = () => basicDelete,
} = {}) {
  const calls = [];
  const deletes = [];
  const errors = [];
  const refreshes = [];
  const dismissed = [];
  const surface = ref('initial-page');
  const recordId = ref(initialRecordId);
  const active = ref(true);
  const allowed = ref(true);
  const saveOwnsQueue = ref(true);
  let viewerClosures = 0;
  const handlers = {
    encode: async (file) => {
      if (failEncode(file.name)) throw new Error('cannot read file');
      return { data: file.name, mimetype: file.type };
    },
    upload: async (input) => {
      if (failUpload(input.name)) throw new Error('upload rejected');
      return completedUpload(input);
    },
    delete: async () => confirmedDeletion('parent_link'),
    refresh: async () => undefined,
    open: async () => undefined,
  };
  globalThis.__attachmentGateway = {
    fileToBase64: (file) => handlers.encode(file),
    uploadFile: (input) => { calls.push(input); return handlers.upload(input); },
    deleteChatterAttachment: (input) => { deletes.push(input); return handlers.delete(input); },
  };
  let state;
  const app = renderer.createApp({
    setup() {
      state = useNativeAttachmentRuntime({
        model: () => 'x.document', recordId: () => recordId.value,
        active: () => active.value, surfaceIdentity: () => `${surface.value}:${recordId.value}`,
        maxBytes: () => 100, acceptedTypes, canUpload: () => allowed.value,
        canDelete: () => allowed.value,
        prepareDelete: createNativeAttachmentDelete({
          declaration: deleteDeclaration,
          readContext: () => ({}),
          surface: () => surface.value,
        }),
        uploadAttachment: async (input, owns) => {
          if (!owns()) return null;
          const receipt = await globalThis.__attachmentGateway.uploadFile(input);
          if (receipt.model !== input.model || receipt.res_id !== input.res_id) throw new Error('附件上传回执与目标记录不一致');
          return receipt;
        },
        refreshTimeline: async (id, model) => { refreshes.push([id, model, 'timeline']); },
        resolveLabel: (_key, fallback) => fallback,
        refreshRecord: async (id, model, ownsOperation) => {
          refreshes.push([id, model]);
          await handlers.refresh(ownsOperation);
        },
        dismissConfirmation: (owner) => dismissed.push(owner),
        viewerRef: ref({
          open: (target, name) => handlers.open(target, name),
          close: () => { viewerClosures += 1; },
        }),
        onPendingUploadFailed: (message) => errors.push(message),
      });
      return () => null;
    },
  });
  app.mount({});
  t.after(() => { app.unmount(); delete globalThis.__attachmentGateway; });
  return {
    state, handlers, calls, deletes, errors, refreshes, dismissed,
    surface, recordId, active, allowed, saveOwnsQueue,
    viewerClosures: () => viewerClosures,
    add: (name, type = 'text/plain', size = 1) => state.onAttachmentSelected({ name, type, size }),
    flush: (id) => state.uploadPendingAttachments(id, () => saveOwnsQueue.value),
  };
}

test('upload selection consumes declared MIME types and byte limits', async (t) => {
  const r = runtime(t, { acceptedTypes: () => ['text/plain', 'image/*'] });
  await r.add('evidence.txt');
  await r.add('photo.png', 'image/png');
  await r.add('archive.zip', 'application/zip');
  assert.equal(r.state.error.value, '文件类型不允许');
  await r.add('oversized.txt', 'text/plain', 101);
  assert.equal(r.state.error.value, '文件过大');
  assert.deepEqual(Array.from(r.state.pendingAttachments.value, p => p.name), ['evidence.txt', 'photo.png']);
  assert.equal(r.calls.length, 0);
});

test('partial failure retries only failed and unattempted files on the same record', async (t) => {
  let reject = true;
  const r = runtime(t, { failUpload: name => reject && name === 'second' });
  for (const name of ['first', 'second', 'third']) await r.add(name);
  assert.equal(await r.flush(91), false);
  assert.deepEqual(r.calls.map(p => p.name), ['first', 'second']);
  assert.deepEqual(Array.from(r.state.pendingAttachments.value, p => p.name), ['second', 'third']);
  assert.equal(r.errors.length, 1);
  assert.equal(r.state.uploading.value, false);
  reject = false;
  assert.equal(await r.flush(91), true);
  assert.deepEqual(r.calls.map(p => p.name), ['first', 'second', 'second', 'third']);
  assert.ok(r.calls.every(p => p.model === 'x.document' && p.res_id === 91));
  assert.equal(r.state.pendingAttachments.value.length, 0);
  assert.deepEqual(r.refreshes, [], 'the created record will load after navigation');
});

test('file conversion failure retains the remaining queue without replaying confirmed upload', async (t) => {
  const r = runtime(t, { failEncode: name => name === 'second' });
  await r.add('first'); await r.add('second');
  assert.equal(await r.flush(91), false);
  assert.deepEqual(r.calls.map(p => p.name), ['first']);
  assert.deepEqual(Array.from(r.state.pendingAttachments.value, p => p.name), ['second']);
});

test('first upload failure removes no file', async (t) => {
  const r = runtime(t, { failUpload: () => true });
  await r.add('first'); await r.add('second');
  assert.equal(await r.flush(91), false);
  assert.deepEqual(Array.from(r.state.pendingAttachments.value, p => p.name), ['first', 'second']);
});

test('conversion from the former record cannot dispatch a write or release the current upload', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const beforeNavigation = Promise.withResolvers();
  const currentUpload = Promise.withResolvers();
  r.handlers.encode = ({ name }) => name === 'old' ? beforeNavigation.promise : currentUpload.promise;
  const former = r.add('old');
  r.recordId.value = 8;
  const current = r.add('current');
  beforeNavigation.resolve({ data: 'old', mimetype: 'text/plain' });
  await former;
  assert.deepEqual(r.calls, []);
  assert.equal(r.state.uploading.value, true);
  currentUpload.resolve({ data: 'current', mimetype: 'text/plain' });
  await current;
  assert.deepEqual(r.calls.map(({ res_id }) => res_id), [8]);
  assert.deepEqual(r.refreshes, [[8, 'x.document']]);
  assert.equal(r.state.uploading.value, false);
});

test('the current upload declaration is required after file conversion', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const encoding = Promise.withResolvers();
  r.handlers.encode = () => encoding.promise;
  const pending = r.add('attachment');
  r.allowed.value = false;
  encoding.resolve({ data: 'data', mimetype: 'text/plain' });
  await pending;
  assert.deepEqual(r.calls, []);
  assert.match(r.state.error.value, /未授权/);
});

test('a late upload receipt cannot refresh the next menu on the same record', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const received = Promise.withResolvers();
  const started = Promise.withResolvers();
  r.handlers.upload = (input) => { started.resolve(input); return received.promise; };
  const oldUpload = r.add('old');
  const input = await started.promise;
  r.surface.value = 'same-record-other-menu';
  received.resolve(completedUpload(input));
  await oldUpload;
  assert.deepEqual(r.refreshes, []);
});

test('a canceled delete prompt receives its owner token and cannot dispatch a late approval', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const prompt = Promise.withResolvers();
  let triggerOwner;
  const deletion = r.state.deleteAttachment(attachmentEntry, (owner) => {
    triggerOwner = owner;
    return prompt.promise;
  });
  r.surface.value = 'next-scene';
  assert.deepEqual(r.dismissed, [triggerOwner]);
  prompt.resolve(true);
  await deletion;
  assert.deepEqual(r.deletes, []);
});

test('a stale delete rejection cannot clear a newer lock for the same attachment', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const oldDelete = Promise.withResolvers();
  const oldStarted = Promise.withResolvers();
  const currentDelete = Promise.withResolvers();
  const currentStarted = Promise.withResolvers();
  r.handlers.delete = () => { oldStarted.resolve(); return oldDelete.promise; };
  const former = r.state.deleteAttachment(attachmentEntry, async () => true);
  await oldStarted.promise;
  r.surface.value = 'next-scene';
  r.handlers.delete = () => { currentStarted.resolve(); return currentDelete.promise; };
  const current = r.state.deleteAttachment(attachmentEntry, async () => true);
  await currentStarted.promise;
  oldDelete.reject(new Error('obsolete delete error'));
  await former;
  assert.deepEqual(r.state.deletingIds.value, [13]);
  assert.equal(r.state.error.value, '');
  currentDelete.resolve(confirmedDeletion('parent_link'));
  await current;
  assert.deepEqual(r.state.deletingIds.value, []);
  assert.deepEqual(r.refreshes, [[7, 'x.document']]);
});

test('an attachment-only delete updates the timeline without reloading the form', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  r.handlers.delete = async () => confirmedDeletion('attachment_only');
  await r.state.deleteAttachment(attachmentEntry, async () => true);
  assert.deepEqual(r.refreshes, [[7, 'x.document', 'timeline']]);
});

test('delete refuses an absent policy before confirmation and checks authority again after confirmation', async (t) => {
  let policy;
  const r = runtime(t, { initialRecordId: 7, deleteDeclaration: () => policy });
  await r.state.deleteAttachment(attachmentEntry, () => assert.fail('should stop before confirmation'));
  assert.match(r.state.error.value, /缺少有效的附件删除协议/);
  policy = basicDelete;
  await r.state.deleteAttachment(attachmentEntry, async () => { policy = versionedDelete; return true; });
  assert.equal(r.deletes.length, 0);
});

test('versioned delete uses a fresh parent token in the read scope, checks the receipt and never retries a conflict', async () => {
  const reads = [];
  const writes = [];
  const context = { allowed_company_ids: [10], current_project_id: 17 };
  let version = 'row:one';
  let conflict = false;
  const prepare = createNativeAttachmentDelete({
    declaration: () => versionedDelete, readContext: () => context, surface: () => 'readonly-form',
    read: async input => { reads.push(input); return { records: [{ id: 7, _sc_record_version: version }] }; },
    write: async input => {
      writes.push(input);
      if (conflict) {
        version = 'row:outside';
        throw new ApiError('changed', 409, undefined, { reasonCode: 'RECORD_VERSION_CONFLICT' });
      }
      version = 'row:two';
      return { ...confirmedDeletion('versioned_parent_link'), parent_record: {
        effect: 'versioned_parent_link', record_version: version, record_status: 'available', record: { id: 7 },
        field_results: [{ status: 'available' }],
      } };
    },
  });
  const execute = () => prepare(deleteTarget)(() => true);
  assert.deepEqual(await execute(), { effect: 'versioned_parent_link' });
  assert.deepEqual(reads[0], { model: 'x.document', ids: [7], fields: ['id', '_sc_record_version'], context });
  assert.deepEqual(writes[0], { ...deleteTarget, context, if_match: 'row:one', return_fields: ['id'] });
  conflict = true;
  await assert.rejects(execute(), /已重新读取/);
  assert.equal(reads.length, 2);
  assert.equal(writes.length, 2);
  assert.equal(writes[1].if_match, 'row:two');
});

test('versioned delete checks malformed linked receipts and accepts direct deletion without a revision update', async () => {
  let receipt = confirmedDeletion('attachment_only');
  const prepare = createNativeAttachmentDelete({
    declaration: () => versionedDelete, readContext: () => ({}), surface: () => 'form',
    read: async () => ({ records: [{ id: 7, _sc_record_version: 'row:one' }] }),
    write: async () => receipt,
  });
  const execute = () => prepare(deleteTarget)(() => true);
  assert.deepEqual(await execute(), { effect: 'attachment_only' });
  receipt = confirmedDeletion('versioned_parent_link');
  assert.match((await execute()).warning, /父记录回执/);
  receipt = { ...receipt, result: { attachment_id: 12, deleted: true } };
  await assert.rejects(execute(), /结果待核对/);
});

test('versioned delete cannot dispatch if attachment authority is lost during the version read', async () => {
  const reading = Promise.withResolvers();
  let allowed = true;
  const prepare = createNativeAttachmentDelete({
    declaration: () => versionedDelete, readContext: () => ({}), surface: () => 'form',
    read: () => reading.promise,
    write: () => assert.fail('a revoked attachment must not be deleted'),
  });
  const deleting = prepare(deleteTarget)(() => true, () => allowed);
  allowed = false;
  reading.resolve({ records: [{ id: 7, _sc_record_version: 'row:one' }] });
  assert.equal(await deleting, null);
});

test('an issued preview closes when its record changes and its late error stays hidden', async (t) => {
  const r = runtime(t, { initialRecordId: 7 });
  const preview = Promise.withResolvers();
  r.handlers.open = () => preview.promise;
  const reading = r.state.openAttachment({ id: 13, can_download: true, download_intent: 'file.download' });
  r.recordId.value = 8;
  assert.equal(r.viewerClosures(), 1);
  preview.reject(new Error('obsolete preview error'));
  await reading;
  assert.equal(r.state.error.value, '');
});

test('leaving a create surface stops remaining writes and keeps the new form queue intact', async (t) => {
  const r = runtime(t);
  const started = Promise.withResolvers();
  const response = Promise.withResolvers();
  r.handlers.upload = (input) => { started.resolve(input); return response.promise; };
  await r.add('first');
  await r.add('second');
  const batch = r.flush(91);
  const first = await started.promise;
  beginContextTransition();
  await r.add('new company attachment');
  response.resolve(completedUpload(first));
  assert.equal(await batch, false);
  assert.deepEqual(r.calls.map(({ name }) => name), ['first']);
  assert.deepEqual(r.state.pendingAttachments.value.map(({ name }) => name), ['new company attachment']);
  assert.deepEqual(r.errors, []);
});

test('the pending queue cannot be redirected to a different created record on retry', async (t) => {
  let rejected = true;
  const r = runtime(t, { failUpload: (name) => rejected && name === 'second' });
  await r.add('first');
  await r.add('second');
  assert.equal(await r.flush(91), false);
  rejected = false;
  assert.equal(await r.flush(92), false);
  assert.deepEqual(r.calls.map(({ res_id }) => res_id), [91, 91]);
  assert.equal(await r.flush(91), true);
  assert.deepEqual(r.calls.map(({ res_id }) => res_id), [91, 91, 91]);
});

test('a replaced save cannot stage its queued upload after encoding', async (t) => {
  const r = runtime(t);
  const encoding = Promise.withResolvers();
  r.handlers.encode = () => encoding.promise;
  await r.add('first');
  const batch = r.flush(91);
  r.saveOwnsQueue.value = false;
  encoding.resolve({ data: 'data', mimetype: 'text/plain' });
  assert.equal(await batch, false);
  assert.deepEqual(r.calls, []);
  assert.deepEqual(r.state.pendingAttachments.value.map(({ name }) => name), ['first']);
  assert.equal(r.state.uploading.value, false);
});

test('a wrong-record upload receipt never confirms the queue or refreshes the form', async (t) => {
  const r = runtime(t);
  r.handlers.upload = (input) => ({ ...completedUpload(input), res_id: 92 });
  await r.add('first');
  assert.equal(await r.flush(91), false);
  assert.deepEqual(r.state.pendingAttachments.value.map(({ name }) => name), ['first']);
  assert.deepEqual(r.refreshes, []);
  assert.match(r.errors[0], /回执与目标记录不一致/);
});

test('a retained draft retires a confirmed upload without replaying it when reactivated', async (t) => {
  const r = runtime(t);
  const started = Promise.withResolvers();
  const response = Promise.withResolvers();
  r.handlers.upload = (input) => { started.resolve(input); return response.promise; };
  await r.add('first');
  await r.add('second');
  const batch = r.flush(91);
  const first = await started.promise;
  r.active.value = false;
  r.active.value = true;
  assert.equal(await r.flush(91), false, 'no replay while the original write is outstanding');
  response.resolve(completedUpload(first));
  assert.equal(await batch, false);
  assert.deepEqual(r.state.pendingAttachments.value.map(({ name }) => name), ['second']);
  r.handlers.upload = completedUpload;
  assert.equal(await r.flush(91), true);
  assert.deepEqual(r.calls.map(({ name }) => name), ['first', 'second']);
});


test('versioned attachment reads the parent, chains receipts and rereads once after a conflict', async () => {
  const reads = [];
  const writes = [];
  const created = [];
  const scope = { current_project_id: 17, allowed_company_ids: [10] };
  let version = 1;
  const upload = createNativeAttachmentUpload({
    declaration: () => ({ intent: 'file.upload', effect: 'versioned_parent_link', field: 'attachment_ids',
      receipt_field: 'parent_record', version_policy: 'recordVersionPolicy' }),
    recordPolicy: () => ({ tokenField: '_sc_record_version', conflictReasonCode: 'RECORD_VERSION_CONFLICT' }),
    readContext: () => scope,
    surface: () => 'form',
    read: async request => {
      reads.push(request);
      return { records: [{ id: 11, _sc_record_version: `row:${version}` }] };
    },
    write: async request => {
      writes.push(request);
      if (request.if_match !== `row:${version}`) {
        throw new ApiError('changed', 409, undefined, { reasonCode: 'RECORD_VERSION_CONFLICT' });
      }
      version += 1;
      created.push(request.name);
      return { id: version, model: request.model, res_id: request.res_id, name: request.name,
        parent_record: { effect: 'versioned_parent_link', record_version: `row:${version}`, record_status: 'available',
          record: { id: request.res_id }, field_results: [{ status: 'available' }] } };
    },
  });
  const send = name => upload({ model: 'x.document', res_id: 11, name, mimetype: 'text/plain', data: 'QQ==' }, () => true);
  assert.equal((await send('first')).id, 2);
  assert.equal((await send('second')).id, 3);
  assert.deepEqual(writes.map(call => call.if_match), ['row:1', 'row:2']);
  assert.equal(reads.length, 1);
  version = 8;
  await assert.rejects(send('third'), /已重新读取版本/);
  assert.equal(reads.length, 2);
  assert.equal(writes.length, 3);
  assert.deepEqual(created, ['first', 'second']);
  await send('third');
  assert.equal(writes[3].if_match, 'row:8');
  assert.deepEqual(created, ['first', 'second', 'third']);
  for (const request of [...reads, ...writes]) assert.deepEqual(request.context, scope);
  assert.deepEqual(writes[0].return_fields, ['id']);
});

test('attachment-only selection refreshes the timeline and needs no parent version request', async (t) => {
  const r = runtime(t, { initialRecordId: 11 });
  r.handlers.upload = async request => ({ ...completedUpload(request), effect: 'attachment_only' });
  await r.add('attachment');
  assert.deepEqual(r.refreshes, [[11, 'x.document', 'timeline']]);

  const upload = createNativeAttachmentUpload({
    declaration: () => ({ intent: 'file.upload', effect: 'attachment_only', receipt_field: 'parent_record' }),
    recordPolicy: () => assert.fail('attachment-only upload must not consult the parent write policy'),
    readContext: () => ({}),
    surface: () => 'form',
    read: async () => assert.fail('attachment-only upload must not read the parent version'),
    write: async request => {
      assert.equal(Object.hasOwn(request, 'if_match'), false);
      assert.equal(Object.hasOwn(request, 'return_fields'), false);
      return { ...completedUpload(request), parent_record: { effect: 'attachment_only' } };
    },
  });
  const result = await upload({ model: 'x.document', res_id: 11, name: 'ordinary', mimetype: 'text/plain', data: 'QQ==' }, () => true);
  assert.equal(result.effect, 'attachment_only');
});

test('upload and delete chain the same parent revision without rereading or bumping a direct deletion', async () => {
  const reads = [];
  const writes = [];
  const versions = createNativeAttachmentVersions();
  const scope = { current_project_id: 17, allowed_company_ids: [10] };
  const options = { versions, readContext: () => scope, surface: () => 'form' };
  let version = 1;
  const read = async request => {
    reads.push(request);
    return { records: [{ id: 7, _sc_record_version: `row:${version}` }] };
  };
  const linked = () => ({ effect: 'versioned_parent_link', record_version: `row:${++version}`,
    record_status: 'available', record: { id: 7 }, field_results: [{ status: 'available' }] });
  const upload = createNativeAttachmentUpload({
    ...options, read,
    declaration: () => ({ intent: 'file.upload', effect: 'versioned_parent_link', field: 'attachment_ids',
      receipt_field: 'parent_record', version_policy: 'recordVersionPolicy' }),
    recordPolicy: () => ({ tokenField: '_sc_record_version', conflictReasonCode: 'RECORD_VERSION_CONFLICT' }),
    write: async request => {
      writes.push(request.if_match);
      return { ...completedUpload(request), parent_record: linked() };
    },
  });
  let direct = false;
  const prepare = createNativeAttachmentDelete({
    ...options, read, declaration: () => versionedDelete,
    write: async request => {
      writes.push(request.if_match);
      return { ...confirmedDeletion(direct ? 'attachment_only' : 'versioned_parent_link'),
        parent_record: direct ? { effect: 'attachment_only' } : linked() };
    },
  });
  const file = { model: deleteTarget.model, res_id: deleteTarget.res_id, name: 'document.txt', mimetype: 'text/plain', data: 'QQ==' };
  const send = () => upload(file, () => true);
  const remove = () => prepare(deleteTarget)(() => true);
  await send();
  await remove();
  direct = true;
  assert.deepEqual(await remove(), { effect: 'attachment_only' });
  await send();
  assert.deepEqual(writes, ['row:1', 'row:2', 'row:3', 'row:3']);
  assert.equal(reads.length, 1);

  version = 8;
  versions.observeRecord(attachmentParentScope(options), deleteTarget, { token: 'row:8', field: '_sc_record_version' });
  await send();
  assert.equal(writes.at(-1), 'row:8', 'a newly confirmed form save replaces the former attachment baseline');
  assert.equal(reads.length, 1);

  scope.current_project_id = 18;
  await send();
  assert.equal(reads.length, 2, 'a project change requires a separate authoritative read');
  assert.equal(reads[1].context.current_project_id, 18);
});

test('a concurrent delete cannot dispatch while the same parent upload owns the write', async () => {
  const versions = createNativeAttachmentVersions();
  const options = { versions, readContext: () => ({}), surface: () => 'form' };
  const submitted = Promise.withResolvers();
  const receipt = Promise.withResolvers();
  const upload = createNativeAttachmentUpload({
    ...options, declaration: () => ({ intent: 'file.upload', effect: 'attachment_only', receipt_field: 'parent_record' }),
    recordPolicy: () => null,
    write: request => { submitted.resolve(request); return receipt.promise; },
  });
  let deletes = 0;
  const prepare = createNativeAttachmentDelete({
    ...options, declaration: () => basicDelete, write: async () => { deletes += 1; return confirmedDeletion('parent_link'); },
  });
  const uploading = upload({ ...deleteTarget, name: 'document.txt', mimetype: 'text/plain', data: 'QQ==' }, () => true);
  const request = await submitted.promise;
  await assert.rejects(prepare(deleteTarget)(() => true), /正在更新附件/);
  assert.equal(deletes, 0);
  receipt.resolve({ ...completedUpload(request), parent_record: { effect: 'attachment_only' } });
  await uploading;
  await prepare(deleteTarget)(() => true);
  assert.equal(deletes, 1);
});

test('a form baseline invalidation cannot publish a late attachment revision', async () => {
  const versions = createNativeAttachmentVersions();
  const options = { readContext: () => ({}), surface: () => 'form' };
  const scope = attachmentParentScope(options);
  const operation = versions.begin(scope, deleteTarget);
  versions.observeRecord(scope, deleteTarget, { field: '_sc_record_version', token: 'row:form' });
  operation.remember('_sc_record_version', 'row:stale');
  operation.release();
  const next = versions.begin(scope, deleteTarget);
  const read = async () => ({ records: [{ id: 7, _sc_record_version: 'row:latest' }] });
  assert.equal(await next.readVersion(read, '_sc_record_version', () => true, 'invalid'), 'row:latest');
  next.release();
});
