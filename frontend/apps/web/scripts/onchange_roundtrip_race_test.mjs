import assert from 'node:assert/strict';
import fs from 'node:fs';
import { setImmediate } from 'node:timers';
import path from 'node:path';
import vm from 'node:vm';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript');

const FORM_DIR = path.resolve(new URL('../src/pages/contractForm', import.meta.url).pathname);

// Loads the real form modules so the roundtrip under test is the shipped one.
// Only the two API modules are faked: the onchange transport is driven by hand
// so response ordering is decided by the test, not by the network.
function createModuleLoader(onchangeTransport, dataTransport) {
  const cache = new Map();
  const fakes = new Map([
    [path.join(FORM_DIR, '../../api/onchange.ts'), { triggerOnchange: onchangeTransport }],
    [path.join(FORM_DIR, '../../app/runtime/contractFormDataRuntime.ts'), dataTransport],
  ]);
  function resolveFile(base) {
    for (const candidate of [`${base}.ts`, `${base}.tsx`, base]) {
      if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) return candidate;
    }
    return null;
  }
  function load(base) {
    const file = resolveFile(base);
    if (!file) throw new Error(`unresolved module: ${base}`);
    if (fakes.has(file)) return fakes.get(file);
    if (cache.has(file)) return cache.get(file).exports;
    const js = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText;
    const module = { exports: {} };
    cache.set(file, module);
    const factory = vm.runInThisContext(
      `(function(exports, require, module, __filename, __dirname, import_meta){${js}})`,
      { filename: file },
    );
    factory(
      module.exports,
      (spec) => (spec.startsWith('.') ? load(path.resolve(path.dirname(file), spec)) : require(spec)),
      module,
      file,
      path.dirname(file),
      { env: {} },
    );
    return module.exports;
  }
  return { load };
}

function makeContext(requests) {
  const timer = { current: null };
  const fields = {
    a: { name: 'a', ttype: 'char' },
    x: { name: 'x', ttype: 'char' },
    y: { name: 'y', ttype: 'char' },
  };
  const context = {
    formFields: { value: fields },
    model: { value: 'x.document' },
    recordId: { value: 1 },
    rights: { value: { write: true } },
    formData: {},
    originalValues: { value: {} },
    submissionFeedback: { value: null },
    relationKeywords: {},
    invalidatedRelationKeywords: {},
    clearedDynamicRelationFields: {},
    relationQueryTimers: {},
    relationOptions: { value: {} },
    validationErrors: { value: [] },
    validationFieldErrors: { value: {} },
    onchangeModifiersPatch: { value: {} },
    onchangeWarnings: { value: [] },
    onchangeLinePatches: { value: [] },
    applyingOnchangePatch: { value: false },
    changedFieldSet: new Set(),
    dirtyFieldSet: new Set(),
    getOnchangeTimer: () => timer.current,
    setOnchangeTimer: (value) => { timer.current = value; },
    contractV2ActionRules: {
      value: ['a', 'x', 'y'].map((name) => ({
        source_widget_id: `field.${name}`, trigger_type: 'change', dispatch_mode: 'server_onchange',
      })),
    },
    layoutNodes: {
      value: ['a', 'x', 'y'].map((name) => ({ kind: 'field', name, readonly: false })),
    },
    nativeStatusbar: { value: {} },
    route: { query: {} },
    clearDynamicRelationDependents: () => {},
    openRelationCreateForm: async () => ({}),
    openRelationSearchDialog: async () => ({}),
    openRelationRecordForm: async () => ({}),
    relationOptionsForField: () => [],
    queryRelationOptions: async () => [],
    setRelationKeyword: () => {},
    mergeRelationOptions: () => {},
    relationKeyword: () => '',
    quickCreateRelation: async () => ({}),
    relationUiLabel: (_descriptor, _key, fallback) => fallback || '',
    relationModel: () => 'x.document',
    relationIds: () => [],
    upsertRelationOption: () => {},
    buildOne2manyCommandValue: () => [],
    one2manyFieldRows: () => [],
    initOne2manyRows: () => {},
    applyOnchangeLinePatches: () => {},
    isWritableFieldVisible: () => true,
    canonicalFieldWritable: () => true,
  };
  context.__requests = requests;
  return context;
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
async function waitForRequest(requests, index) {
  for (let attempt = 0; attempt < 60 && requests.length <= index; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.ok(requests.length > index, `roundtrip ${index + 1} was never issued`);
  return requests[index];
}

let checks = 0;
function check(label) { checks += 1; console.log(`  ok ${label}`); }

// A response computed for an earlier draft must not overwrite the newer one.
{
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const context = makeContext(requests);
  const form = useRecordFormState(context);

  form.setTextField('a', 'first');
  const first = await waitForRequest(requests, 0);
  form.setTextField('a', 'second');
  const second = await waitForRequest(requests, 1);

  second.resolve({ patch: { x: 'from-second' } });
  await settle();
  assert.equal(context.formData.x, 'from-second', 'the newest roundtrip must apply');

  first.resolve({ patch: { x: 'from-first' } });
  await settle();
  await settle();
  assert.equal(context.formData.x, 'from-second', 'a superseded roundtrip overwrote the newer draft');
  check('superseded roundtrip cannot overwrite the newer draft');
}

// A field the user moved after the request was sent keeps the local value.
{
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const context = makeContext(requests);
  const form = useRecordFormState(context);

  form.setTextField('a', 'drive-x');
  const first = await waitForRequest(requests, 0);
  form.setTextField('x', 'typed-by-user');
  first.resolve({ patch: { x: 'computed-by-server' } });
  await settle();
  await settle();
  assert.equal(context.formData.x, 'typed-by-user', 'the roundtrip overwrote input made after the request');
  check('local input after the request is not overwritten');
}

// A response for another record must not land on the record now on screen.
{
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const context = makeContext(requests);
  const form = useRecordFormState(context);

  form.setTextField('a', 'drive-x');
  const first = await waitForRequest(requests, 0);
  context.recordId.value = 999;
  first.resolve({ patch: { x: 'from-other-record' } });
  await settle();
  await settle();
  assert.equal(context.formData.x, undefined, 'a response for another record was applied');
  check('a response for another record is not applied');
}

// Control: an unchanged draft still receives the server result.
{
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const context = makeContext(requests);
  const form = useRecordFormState(context);

  form.setTextField('a', 'drive-x');
  const first = await waitForRequest(requests, 0);
  first.resolve({ patch: { x: 'computed-by-server' }, warnings: [{ message: 'notice' }] });
  await settle();
  await settle();
  assert.equal(context.formData.x, 'computed-by-server', 'a current roundtrip must still apply');
  assert.equal(context.onchangeWarnings.value[0]?.message, 'notice');
  check('a current roundtrip still applies');
}

// Another Scene can own the same record without owning the old draft's result.
{
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const context = makeContext(requests);
  let scene = 'entry.first';
  context.onchangeSurfaceIdentity = () => scene;
  const form = useRecordFormState(context);
  form.setTextField('a', 'same-record');
  const first = await waitForRequest(requests, 0);
  scene = 'entry.second';
  first.resolve({
    patch: { x: 'former-scene' },
    modifiers_patch: { y: { readonly: true } },
    line_patches: [{ field: 'lines', row_id: 3, patch: { qty: 1 } }],
    warnings: [{ message: 'former-scene warning' }],
  });
  await settle();
  assert.equal(context.formData.x, undefined);
  assert.deepEqual(context.onchangeModifiersPatch.value, {});
  assert.deepEqual(context.onchangeLinePatches.value, []);
  assert.deepEqual(context.onchangeWarnings.value, []);
  check('same record on a different Scene rejects the entire previous response');
}

function roundtripFixture() {
  const requests = [];
  const { load } = createModuleLoader(
    (params) => new Promise((resolve, reject) => requests.push({ params, resolve, reject })),
    { createContractFormRecord: async () => ({}), writeContractFormRecord: async () => ({}) },
  );
  const { useRecordFormState } = load(path.join(FORM_DIR, 'useRecordFormState'));
  const { beginContextTransition } = load(path.join(FORM_DIR, '../../app/contextEpoch'));
  const context = makeContext(requests);
  return { requests, context, form: useRecordFormState(context), beginContextTransition };
}

{
  const { requests, context, form } = roundtripFixture();
  form.setTextField('a', 'first trigger');
  const first = await waitForRequest(requests, 0);
  const joined = form.runOnchangeRoundtrip();
  assert.equal(requests.length, 1, 'the same draft must join an already-issued request');
  form.setTextField('y', 'second trigger');
  const latest = form.runOnchangeRoundtrip();
  const second = await waitForRequest(requests, 1);
  assert.deepEqual(second.params.changed_fields, ['a', 'y']);
  second.resolve({ patch: { x: 'both triggers' } });
  assert.equal(await latest, true);
  first.reject(new Error('late failure'));
  assert.equal(await joined, false);
  assert.equal(context.formData.x, 'both triggers');
  assert.deepEqual(context.validationErrors.value, []);
  assert.equal(form.hasPendingOnchange(), false);
  assert.equal(context.getOnchangeTimer(), null);
  check('flush joins identical work and sends unresolved trigger fields with a newer draft');
}

{
  const { requests, context, form, beginContextTransition } = roundtripFixture();
  form.setTextField('a', 'first company');
  const pending = form.runOnchangeRoundtrip();
  const request = await waitForRequest(requests, 0);
  beginContextTransition();
  request.reject(new Error('former-company failure'));
  assert.equal(await pending, false);
  assert.deepEqual(context.validationErrors.value, []);
  check('an epoch change hides old error feedback even on the same record');
}

{
  const { requests, context, form } = roundtripFixture();
  form.setTextField('a', 'caller before reload');
  const pending = form.runOnchangeRoundtrip();
  const request = await waitForRequest(requests, 0);
  form.resetOnchange();
  request.resolve({ patch: { x: 'before reload' }, warnings: [{ message: 'obsolete' }] });
  assert.equal(await pending, false);
  assert.equal(form.hasPendingOnchange(), false);
  assert.equal(context.formData.x, undefined);
  assert.deepEqual(context.onchangeWarnings.value, []);
  check('same-record authoritative reload invalidates previous work and clears the queue');
}

{
  const { requests, context, form } = roundtripFixture();
  let surface = 'entry.retained';
  context.onchangeSurfaceIdentity = () => surface;
  form.adoptOnchangeSurface(surface);
  form.setTextField('a', 'retained draft');
  const old = form.runOnchangeRoundtrip();
  const first = await waitForRequest(requests, 0);
  surface = null;
  form.adoptOnchangeSurface(surface);
  first.resolve({ patch: { x: 'while inactive' } });
  assert.equal(await old, false);
  assert.equal(context.formData.x, undefined);
  surface = 'entry.retained';
  form.adoptOnchangeSurface(surface);
  const second = await waitForRequest(requests, 1);
  assert.deepEqual(second.params.changed_fields, ['a']);
  const current = form.runOnchangeRoundtrip();
  second.resolve({ patch: { x: 'after return' } });
  assert.equal(await current, true);
  assert.equal(context.formData.x, 'after return');
  check('reactivating a retained form reissues its unresolved draft without applying the old response');
}

{
  const { requests, context, form } = roundtripFixture();
  context.originalValues.value = { a: 'baseline' };
  context.formData.a = 'baseline';
  form.setTextField('a', 'change');
  const pending = form.runOnchangeRoundtrip();
  const first = await waitForRequest(requests, 0);
  first.resolve({ patch: { x: 'derived from change' } });
  assert.equal(await pending, true);
  form.setTextField('a', 'baseline');
  const settling = form.runOnchangeRoundtrip();
  const second = await waitForRequest(requests, 1);
  assert.deepEqual(second.params.changed_fields, ['a']);
  assert.equal(second.params.values.a, 'baseline');
  assert.equal(context.dirtyFieldSet.has('a'), false);
  second.resolve({ patch: { x: 'derived from baseline' } });
  assert.equal(await settling, true);
  assert.equal(context.formData.x, 'derived from baseline');
  check('restoring a settled source value recomputes its dependents without dirtying the source');
}

{
  const { requests, context, form } = roundtripFixture();
  context.contractV2ActionRules.value = context.contractV2ActionRules.value.filter(rule => rule.source_widget_id !== 'field.y');
  form.setTextField('a', 'trigger');
  const pending = form.runOnchangeRoundtrip();
  const first = await waitForRequest(requests, 0);
  form.setTextField('y', 'non-trigger draft change');
  first.resolve({
    patch: { x: 'obsolete result' }, modifiers_patch: { x: { readonly: true } },
    line_patches: [{ field: 'lines', row_id: 7, patch: { qty: 3 } }], warnings: [{ message: 'obsolete' }],
  });
  assert.equal(await pending, false);
  assert.equal(context.formData.x, undefined);
  assert.deepEqual(context.onchangeModifiersPatch.value, {});
  assert.deepEqual(context.onchangeLinePatches.value, []);
  assert.deepEqual(context.onchangeWarnings.value, []);
  const next = await waitForRequest(requests, 1);
  assert.deepEqual(next.params.changed_fields, ['a']);
  assert.equal(next.params.values.y, 'non-trigger draft change');
  next.resolve({ patch: { x: 'current result' } });
  await settle();
  assert.equal(context.formData.x, 'current result');
  check('non-trigger input supersedes every output of an earlier draft and retains its legitimate trigger');
}

{
  const { requests, context, form } = roundtripFixture();
  let childPending = false;
  context.childInteractionsPending = () => childPending;
  form.setTextField('a', 'parent trigger');
  const pending = form.runOnchangeRoundtrip();
  const first = await waitForRequest(requests, 0);
  childPending = true;
  first.resolve({ patch: { x: 'obsolete while a line is computing' }, warnings: [{ message: 'obsolete' }] });
  assert.equal(await pending, false);
  assert.equal(context.formData.x, undefined);
  assert.deepEqual(context.onchangeWarnings.value, []);
  assert.equal(await form.runOnchangeRoundtrip(), false);
  assert.equal(requests.length, 1);
  childPending = false;
  form.queueOnchange();
  const second = await waitForRequest(requests, 1);
  const joined = form.runOnchangeRoundtrip();
  assert.deepEqual(second.params.changed_fields, ['a']);
  second.resolve({ patch: { x: 'derived after the child settled' } });
  assert.equal(await joined, true);
  assert.equal(context.formData.x, 'derived after the child settled');
  check('child work pauses a competing parent response and preserves its trigger for settlement');
}

{
  const { requests, context, form } = roundtripFixture();
  context.recordId.value = null;
  Object.assign(context.formData, { a: 'declared default', x: 'readonly default', y: 'plain default' });
  context.canonicalFieldWritable = (name) => name !== 'x';
  context.contractV2ActionRules.value = context.contractV2ActionRules.value.filter(
    (rule) => rule.source_widget_id !== 'field.y',
  );

  const initialization = form.initializeOnchangeFromDefaults(['a', 'x', 'y']);
  const first = await waitForRequest(requests, 0);
  assert.deepEqual(first.params.changed_fields, ['a']);
  assert.equal(context.dirtyFieldSet.size, 0);
  first.resolve({});
  assert.equal(await initialization, true);

  let finished = false;
  const noTriggers = form.initializeOnchangeFromDefaults(['x', 'y']).then((result) => {
    finished = true;
    return result;
  });
  await settle();
  assert.equal(finished, true);
  assert.equal(await noTriggers, true);
  assert.equal(requests.length, 1);
  check('create defaults trigger only declared writable onchange fields without dirtying the draft');
}

{
  const { requests, context, form } = roundtripFixture();
  context.recordId.value = null;
  context.formData.a = 'baseline';
  context.originalValues.value = { a: 'baseline' };
  assert.equal(form.applyCreateInitializationOnchange({
    patch: { x: 'initial server result' },
    modifiers_patch: { x: { readonly: true } },
    warnings: [{ message: 'initial warning' }],
    applied_fields: [],
  }, ['a']), true);
  assert.equal(requests.length, 0);
  assert.equal(context.dirtyFieldSet.size, 0);
  assert.equal(context.formData.x, 'initial server result');
  assert.deepEqual(context.onchangeModifiersPatch.value, { x: { readonly: true } });
  assert.deepEqual(context.onchangeWarnings.value, [{ message: 'initial warning' }]);

  form.setTextField('a', 'edit');
  form.setTextField('a', 'baseline');
  const later = form.runOnchangeRoundtrip();
  const request = await waitForRequest(requests, 0);
  assert.deepEqual(request.params.changed_fields, ['a']);
  assert.equal(request.params.values.a, 'baseline');
  request.resolve({ patch: { x: 'later server result' } });
  assert.equal(await later, true);
  assert.equal(context.formData.x, 'later server result');
  check('prepared initialization applies native outputs once and preserves later authorized onchange');
}

console.log(`[onchange_roundtrip_race] PASS checks=${checks}`);
