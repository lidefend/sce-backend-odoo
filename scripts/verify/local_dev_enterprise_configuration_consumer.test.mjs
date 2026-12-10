import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// Exercise the probe's actual request classifier without launching a browser.
const source = fs.readFileSync(new URL('./local_dev_enterprise_configuration_consumer.mjs', import.meta.url), 'utf8');
const declarations = source.slice(source.indexOf('function intentBody('), source.indexOf('async function login('));
const {
  actionSupportsRecordForm,
  isBusinessWrite,
  initializationBackStepLimit,
} = new Function(
  `${declarations}; return { actionSupportsRecordForm, isBusinessWrite, initializationBackStepLimit };`,
)();
const request = body => ({ postData: () => JSON.stringify(body) });

test('list-only initialization entries return in no more than two back steps', () => {
  assert.equal(initializationBackStepLimit(false), 2);
});

test('list-plus-detail initialization entries receive bounded extra depth', () => {
  assert.equal(initializationBackStepLimit(true), 3);
});

test('record detail is checked only when the contract declares a form', () => {
  assert.equal(actionSupportsRecordForm(['tree', 'form']), true);
  assert.equal(actionSupportsRecordForm(['tree']), false);
  assert.equal(actionSupportsRecordForm([]), false);
  assert.equal(actionSupportsRecordForm(undefined), false);
});

for (const intent of ['scenario.activation.set', 'scenario.center.activation.set', 'user.role.assign', 'workflow.execute', 'release.publish', 'data.rollback']) {
  test(`read-only initialization blocks ${intent}`, () => {
    assert.equal(isBusinessWrite(request({ intent, params: {} })), true);
  });
}
for (const op of ['create', 'write', 'unlink']) {
  test(`read-only initialization blocks api.data ${op}`, () => {
    assert.equal(isBusinessWrite(request({ intent: 'api.data', params: { op } })), true);
  });
}
for (const body of [
  { intent: 'login' },
  { intent: 'system.init' },
  { intent: 'ui.contract.v2', params: { op: 'action_open' } },
  { intent: 'api.data', params: { op: 'read' } },
  { intent: 'api.data', params: { op: 'search_read' } },
  { intent: 'enterprise.readiness.diagnosis.get' },
  { intent: 'scenario.activation.catalog.get' },
]) {
  test(`read-only initialization permits ${body.intent} ${body.params?.op || ''}`, () => {
    assert.equal(isBusinessWrite(request(body)), false);
  });
}
